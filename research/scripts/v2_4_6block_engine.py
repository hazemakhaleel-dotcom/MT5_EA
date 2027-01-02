#!/usr/bin/env python3
"""SHATrade V2.4c 6-Block Blueprint Engine (Section 14 — Hardened Portfolio-Layer & Capacity Upgrade).

Read-only reuse of v2_3_6block_engine / libv23parity.so (ZERO edits to V1.4 or V2.3 files).
Implements:
  - Canonical CME America/Chicago Trade Date (17:00 CT roll) loader for untouched pre-FND
    contracts/TUA/ M1 Bid/Ask fills paired with roll-cleaned front-month daily true-range ATR(14)
    and ATR_MA50 (zero Panama jump distortion, zero back-month warmup gaps).
  - sim_shared_m1_mtm_v24 with per-trade mtm_key isolation (raw contract MTM price space)
    while keeping AMP netting overlap checks strictly keyed on canonical symbol ("TUA").
  - Exact Section 14.2A Block 6 AccountBrain (V2.4c):
      * Frozen target_risk_pct = 2.25% (zero sweeping)
      * Fee-inclusive stop_risk_usd = sl_distance_usd + rt_fee_usd
      * Hard single-trade stop cap: 6.0% Slow / 4.0% Fast
      * Zone 1: stop_risk_usd > cap -> SKIP
      * Zone 2: 2.25% * eq < stop_risk_usd <= cap -> raw_qty = 1
      * Zone 3: ideal_qty = (eq * 0.0225) / max(stop_risk_usd, 0.75 * med_sl_usd);
                raw_qty = max(1, floor(ideal_qty + 0.5))
      * Single-position active-margin cap: max(1, floor((0.25 * eq) / active_unit_margin))
      * Pure-Micro ceilings: M6E <= 12, M6A <= 15, M6B <= 15
      * Universal Soft Brake (-8.0% DD, reset -4.0% DD): NEVER pause any sleeve;
        uniformly halve qty = max(1, floor(qty / 2)) BEFORE clamp-to-fit
      * Simultaneous 5-cap clamp-to-fit: multi-contract stop cap, 50% total margin,
        12% combined open risk, 4% same-dir USD FX, 4% Ag open risk (+ max 1 Ag open)
      * CCompositeStrategy ZT priority: open trade holds; flat tie-break
        D_TOM_LS > A_CTA_DON55_B; max_concurrent_same_sym == 1
      * -5.0% Daily Kill, -25.0% Emergency Kill
"""
from __future__ import annotations

import datetime as dt_mod
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_BASE = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
CONTRACTS_BASE = Path("/home/antigravity/market_data/amp_mt5/contracts")
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import v1_6block_engine as v1
import v2_3_6block_engine as eng

CT_TZ = eng.CT_TZ
EPOCH_UTC = eng.EPOCH_UTC
YEARS_ALL = eng.YEARS_ALL
YEARS_FULL = eng.YEARS_FULL
YEARS_H1_FULL = eng.YEARS_H1_FULL
YEARS_H2_FULL = eng.YEARS_H2_FULL
Y_BOUNDS = eng.Y_BOUNDS
FULL_START = eng.FULL_START
H2_START = eng.H2_START
Y26_START = eng.Y26_START
FULL_END = eng.FULL_END
GRAINS = eng.GRAINS
USD_FX = eng.USD_FX
MICRO_CAPS = eng.MICRO_CAPS
V23_BASE_PROFILES = eng.V23_BASE_PROFILES
get_sym_spec = eng.get_sym_spec
load_v23_frames = eng.load_v23_frames
build_v23_module = eng.build_v23_module
run_v23_sim = eng.run_v23_sim
_is_high_vol_at = eng._is_high_vol_at
_pf = eng._pf

_Q_MONTH = {"H": 3, "M": 6, "U": 9, "Z": 12}


def _parse_tua_contract(name: str) -> tuple[int, int] | None:
    if not name.startswith("TUA") or len(name) < 5:
        return None
    mo = _Q_MONTH.get(name[3], 0)
    ys = name[4:]
    if mo == 0 or not ys.isdigit():
        return None
    yr = (2010 + int(ys)) if len(ys) == 1 else (2000 + int(ys))
    return (yr, mo)


def _utc_to_cme_tdate(dt_utc: pd.Series) -> tuple[pd.Series, np.ndarray, np.ndarray]:
    """Convert UTC timestamps to CME Trade Date (17:00 CT roll), CT dow (Mon=0..Sun=6), CT hour."""
    ct = dt_utc.dt.tz_convert(CT_TZ)
    dow = ct.dt.day_of_week.to_numpy(dtype=np.int32)
    hr = ct.dt.hour.to_numpy(dtype=np.int32)
    td_naive = (
        pd.DatetimeIndex(ct.dt.tz_localize(None)).normalize()
        + pd.to_timedelta(np.where(hr >= 17, 1, 0), unit="D")
    )
    return pd.Series(td_naive, index=dt_utc.index), dow, hr


def pick_prefnd_tua_contract(
    tdate: pd.Timestamp,
    contract_list: list[tuple[int, int, str]],
    available: set[str] | None = None,
) -> str | None:
    """Universal Pre-FND Early Roll Rule: >= 7-10 bdays before FND (prev month day <= 10)."""
    y, m, d = int(tdate.year), int(tdate.month), int(tdate.day)
    for cy, cm, cname in contract_list:
        if available is not None and cname not in available:
            continue
        fnd_y, fnd_m = (cy - 1, 12) if cm == 1 else (cy, cm - 1)
        if (y, m) < (fnd_y, fnd_m) or ((y, m) == (fnd_y, fnd_m) and d <= 10):
            return cname
    return None


def load_tua_canonical_cme(max_utc_ts: int | None = None) -> dict[str, Any]:
    """Load untouched pre-FND contracts/TUA/ M1 fills + roll-cleaned front-month CME D1 frame.

    When max_utc_ts == H2_START (Step 1), skips contracts expiring after 2022-06 and
    filters every M1 row strictly to dt < max_utc_ts so ZERO H2 data is ever loaded.
    """
    prof = get_sym_spec("TUA")
    tdir = CONTRACTS_BASE / "TUA"
    rsched_path = DATA_BASE / "TUA" / "roll_schedule.csv"
    if not tdir.exists():
        raise FileNotFoundError(f"Missing untouched TUA contracts dir: {tdir}")
    if not rsched_path.exists():
        raise FileNotFoundError(f"Missing TUA roll schedule: {rsched_path}")

    max_dt_utc = pd.Timestamp(int(max_utc_ts), unit="s", tz="UTC") if max_utc_ts is not None else None
    max_ym: tuple[int, int] | None = None
    if max_dt_utc is not None:
        # Include front quarter + next quarter buffer without loading far H2 contracts
        cut_plus = max_dt_utc + pd.DateOffset(months=6)
        max_ym = (int(cut_plus.year), int(cut_plus.month))

    contract_list: list[tuple[int, int, str]] = []
    for sub in sorted(tdir.iterdir()):
        if not sub.is_dir():
            continue
        parsed = _parse_tua_contract(sub.name)
        if parsed is None:
            continue
        yr, mo = parsed
        if max_ym is not None and (yr, mo) > max_ym:
            continue
        if (sub / "M1.csv").exists():
            contract_list.append((yr, mo, sub.name))
    contract_list.sort()

    # Load roll schedule & map roll UTC timestamp -> CME Trade Date
    rs = pd.read_csv(rsched_path)
    rs["roll_dt"] = pd.to_datetime(rs["roll_time"], utc=True)
    if max_dt_utc is not None:
        rs = rs[rs["roll_dt"] < max_dt_utc].copy()
    rs = rs.sort_values("roll_dt").reset_index(drop=True)
    if not rs.empty:
        r_td, _, _ = _utc_to_cme_tdate(rs["roll_dt"])
        rs["roll_tdate"] = r_td.to_numpy()
    roll_pairs = [(pd.Timestamp(r["roll_tdate"]), str(r["from_contract"]), str(r["to_contract"])) for _, r in rs.iterrows()]

    raw_m1_map: dict[str, dict[str, np.ndarray]] = {}
    per_c_d1: dict[str, pd.DataFrame] = {}
    valid_c_rows: list[tuple[int, int, str]] = []
    dropped_m1_total = 0
    kept_m1_total = 0

    for yr, mo, cname in contract_list:
        p = tdir / cname / "M1.csv"
        df = pd.read_csv(p, usecols=["time", "open", "high", "low", "close", "spread", "real_volume"])
        o = df["open"].to_numpy(dtype=np.float64)
        h = df["high"].to_numpy(dtype=np.float64)
        l = df["low"].to_numpy(dtype=np.float64)
        c = df["close"].to_numpy(dtype=np.float64)
        ok = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
        df = df.loc[ok].copy()
        if df.empty:
            continue
        dt = pd.to_datetime(df["time"], utc=True)
        if max_dt_utc is not None:
            m_cut = dt < max_dt_utc
            df = df.loc[m_cut].copy()
            dt = dt.loc[m_cut]
        if df.empty:
            continue

        tdate_s, dow, hr = _utc_to_cme_tdate(dt)
        # Valid CME Globex Rates session hours (drops Sat, Sun<17CT, Fri>=17CT, 16:00-16:59CT maint)
        valid = ((dow == 6) & (hr >= 17)) | ((dow >= 0) & (dow <= 3) & (hr != 16)) | ((dow == 4) & (hr < 16))
        dropped_m1_total += int((~valid).sum())
        kept_m1_total += int(valid.sum())
        df = df.loc[valid].copy()
        if df.empty:
            continue
        dt = dt.loc[valid]
        tdate_s = tdate_s.loc[valid]
        ct = dt.dt.tz_convert(CT_TZ)
        ct_hm = (ct.dt.hour * 100 + ct.dt.minute).to_numpy(dtype=np.int32)
        ts = ((dt - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)

        order = np.argsort(ts, kind="mergesort")
        ts = ts[order]
        o_a = df["open"].to_numpy(dtype=np.float64)[order]
        h_a = df["high"].to_numpy(dtype=np.float64)[order]
        l_a = df["low"].to_numpy(dtype=np.float64)[order]
        c_a = df["close"].to_numpy(dtype=np.float64)[order]
        spr = df["spread"].to_numpy(dtype=np.int32)[order]
        rv = df["real_volume"].to_numpy(dtype=np.float64)[order]
        td_a = tdate_s.to_numpy()[order]
        hm_a = ct_hm[order]
        if len(ts) > 1:
            keep = np.r_[ts[:-1] != ts[1:], True]
            ts, o_a, h_a, l_a, c_a, spr, rv, td_a, hm_a = (
                ts[keep], o_a[keep], h_a[keep], l_a[keep], c_a[keep],
                spr[keep], rv[keep], td_a[keep], hm_a[keep],
            )
        pos = spr[spr > 0]
        med_sp = int(np.median(pos)) if len(pos) else int(round(prof["pts_per_tick"]))
        sp_clean = np.where(spr > 0, spr, med_sp).astype(np.int32)

        raw_m1_map[f"TUA::{cname}"] = dict(
            ts=np.ascontiguousarray(ts, dtype=np.int64),
            o=np.ascontiguousarray(o_a, dtype=np.float64),
            h=np.ascontiguousarray(h_a, dtype=np.float64),
            l=np.ascontiguousarray(l_a, dtype=np.float64),
            c=np.ascontiguousarray(c_a, dtype=np.float64),
            sp_clean=np.ascontiguousarray(sp_clean, dtype=np.int32),
            med_sp_pts=med_sp,
        )

        # Group by CME Trade Date to build same-contract D1 & same-contract True Range
        gdf = pd.DataFrame({
            "tdate": td_a, "ts": ts, "o": o_a, "h": h_a, "l": l_a, "c": c_a,
            "rv": rv, "sp": spr, "hm": hm_a,
        })
        d1c = gdf.groupby("tdate", sort=True).agg(
            open_ts=("ts", "first"),
            last_ts=("ts", "last"),
            o=("o", "first"),
            h=("h", "max"),
            l=("l", "min"),
            c=("c", "last"),
            rv=("rv", "sum"),
            n_m1=("o", "count"),
            first_sp=("sp", "first"),
            first_hm=("hm", "first"),
        ).reset_index()
        # Drop closed-holiday 1-tick heartbeat days
        d1c = d1c[d1c["n_m1"] >= 5].reset_index(drop=True)
        if d1c.empty:
            continue
        pc = d1c["c"].shift(1)
        tr = np.maximum(
            d1c["h"] - d1c["l"],
            np.maximum((d1c["h"] - pc).abs(), (d1c["l"] - pc).abs()),
        ).to_numpy(dtype=np.float64).copy()
        tr[0] = float(d1c.at[0, "h"] - d1c.at[0, "l"])
        d1c["tr"] = tr
        d1c["bar_rng"] = (d1c["h"] - d1c["l"]).to_numpy(dtype=np.float64)
        d1c["contract"] = cname
        per_c_d1[cname] = d1c.set_index("tdate")
        valid_c_rows.append((yr, mo, cname))

    avail_set = set(per_c_d1.keys())

    # Assemble union of valid CME Trade Dates
    all_tdates = sorted(set().union(*[set(df_c.index) for df_c in per_c_d1.values()]))

    def _front_on(td: pd.Timestamp) -> str | None:
        cur = roll_pairs[0][1] if roll_pairs else None
        for rtd, _fc, tc in roll_pairs:
            if rtd <= td:
                cur = tc
            else:
                break
        if cur is not None and cur in per_c_d1 and td in per_c_d1[cur].index:
            return cur
        # Fallback: highest-volume contract trading on td
        best_c = None
        best_rv = -1.0
        for cname, df_c in per_c_d1.items():
            if td in df_c.index:
                rv_v = float(df_c.at[td, "rv"])
                if rv_v > best_rv:
                    best_rv = rv_v
                    best_c = cname
        return best_c

    rows_d1 = []
    for td in all_tdates:
        td_ts = pd.Timestamp(td)
        if td_ts.day_of_week >= 5:
            continue
        fc = _front_on(td_ts)
        if fc is None:
            continue
        r = per_c_d1[fc].loc[td]
        rows_d1.append(dict(
            tdate=td_ts,
            front_contract=fc,
            open_ts=int(r["open_ts"]),
            last_ts=int(r["last_ts"]),
            o=float(r["o"]),
            h=float(r["h"]),
            l=float(r["l"]),
            c=float(r["c"]),
            tr=float(r["tr"]),
            bar_rng=float(r["bar_rng"]),
            rv=float(r["rv"]),
            n_m1=int(r["n_m1"]),
            first_sp=int(r["first_sp"]),
            first_hm=int(r["first_hm"]),
        ))

    d1_cme = pd.DataFrame(rows_d1).sort_values("tdate").reset_index(drop=True)
    n = len(d1_cme)
    d1_cme["open_time"] = pd.to_datetime(d1_cme["open_ts"], unit="s", utc=True)
    d1_cme["close_time"] = pd.to_datetime(d1_cme["last_ts"] + 60, unit="s", utc=True)

    # Wilder ATR(14) & ATR_MA50 on roll-cleaned same-contract front-month True Ranges!
    tr_s = pd.Series(d1_cme["tr"].to_numpy(dtype=np.float64))
    atr = tr_s.ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64).copy()
    atr[: min(13, n)] = np.nan
    atr_ma50 = pd.Series(atr).rolling(50, min_periods=50).mean().to_numpy(dtype=np.float64)
    bar_rng = d1_cme["bar_rng"].to_numpy(dtype=np.float64)

    valid_storm = (
        np.isfinite(atr) & (atr > 0.0)
        & np.isfinite(atr_ma50) & (atr_ma50 > 0.0)
    )
    hurricane = (
        (~valid_storm)
        | (atr > 2.5 * atr_ma50)
        | (bar_rng > 3.5 * atr)
    )
    d1_cme["atr"] = atr
    d1_cme["atr_ma50"] = atr_ma50
    d1_cme["hurricane"] = hurricane

    # Gregorian weekday index & remaining weekdays based on CME Trade Date (NOT UTC open_time!)
    wd_in, rem_wd = v1._causal_month_wdays(pd.to_datetime(d1_cme["tdate"], utc=True))
    d1_cme["wday_in_m"] = wd_in
    d1_cme["rem_wdays"] = rem_wd

    tf_meta = dict(
        open_ts=np.ascontiguousarray(d1_cme["open_ts"].to_numpy(dtype=np.int64)),
        year=np.ascontiguousarray(d1_cme["tdate"].dt.year.to_numpy(dtype=np.int32)),
    )

    return dict(
        d1_cme=d1_cme,
        tf_meta=tf_meta,
        raw_m1_map=raw_m1_map,
        per_c_d1=per_c_d1,
        contract_list=valid_c_rows,
        available=avail_set,
        roll_pairs=roll_pairs,
        kept_m1_total=kept_m1_total,
        dropped_m1_total=dropped_m1_total,
    )


def sim_shared_m1_mtm_v24(
    trades: list[dict[str, Any]],
    m1_map: dict[str, dict[str, np.ndarray]],
    start_bal: float,
    span_yrs: float,
    d1_hv_map: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
    crisis_mode: str = "none",
) -> dict[str, Any]:
    """Hourly worst-case M1 MTM equity & margin stopout check with per-trade mtm_key isolation.

    AMP netting overlap check (max_concurrent_same_sym) and crisis lookup remain keyed
    on canonical `symbol` ("TUA"), while floating M1 price lookup uses `mtm_key`
    (e.g. "TUA::TUAM22") so untouched contracts mark-to-market in raw price space.
    """
    d1_hv_map = d1_hv_map or {}
    if not trades:
        return dict(
            trades=0, wr_pct=0.0, pf=0.0, pf_h1=0.0, pf_h2=0.0, pf_22_25=0.0,
            net_af=0.0, start_bal=start_bal, span_yrs=span_yrs, total_gain_pct=0.0,
            avg_yr_pct=0.0, max_dd_usd=0.0, max_dd_pct=0.0, min_eq=start_bal,
            max_open=0, peak_mg_pct=0.0, stopout=0, surv=1,
            max_concurrent_same_sym=0, daily_pnl=pd.Series(dtype=np.float64),
        )

    sym_ev: dict[str, list[tuple[int, int]]] = {}
    for t in trades:
        e_ts, x_ts = int(t["entry_ts"]), int(t["exit_ts"])
        assert e_ts <= x_ts, "Inverted trade timestamps!"
        sym_ev.setdefault(str(t["symbol"]), []).extend([(x_ts, -1), (e_ts, 1)])
    max_same = 0
    for evs in sym_ev.values():
        evs.sort(key=lambda z: (z[0], z[1]))
        cur = 0
        for _, dv in evs:
            cur += dv
            if cur > max_same:
                max_same = cur

    h_min = min(int(t["entry_ts"]) for t in trades) // 3600 * 3600
    h_max = max(int(t["exit_ts"]) for t in trades) // 3600 * 3600
    n_hrs = (h_max - h_min) // 3600 + 1

    closed_delta = np.zeros(n_hrs, dtype=np.float64)
    open_float = np.zeros(n_hrs, dtype=np.float64)
    open_pos = np.zeros(n_hrs, dtype=np.int32)
    used_margin = np.zeros(n_hrs, dtype=np.float64)

    gp = gl = gp1 = gl1 = gp2 = gl2 = gp25 = gl25 = 0.0
    wins = 0
    daily_map: dict[int, float] = {}

    for t in trades:
        sym = str(t["symbol"])
        mkey = str(t.get("mtm_key", sym))
        m1 = m1_map[mkey]
        ts_arr = m1["ts"]
        try:
            pt = float(get_sym_spec(sym)["point"])
        except KeyError:
            pt = 0.0001
        d = int(t["dir"])
        e_ts = int(t["entry_ts"])
        x_ts = int(t["exit_ts"])
        epx = float(t["entry_px"])
        pnl = float(t["pnl_af"])
        dpp_eff = float(t["dpp_eff"])
        mg_eff = float(t["margin_eff"])
        fee = float(t["rt_fee"])
        use_df = bool(t.get("is_dflat", 0))
        ent_was_hv = _is_high_vol_at(e_ts, sym, d1_hv_map) if crisis_mode == "cond_highvol" else False
        base_mg = mg_eff / ((2.0 if use_df else 1.25) if ent_was_hv else 1.0)

        x_day = x_ts // 86400
        daily_map[x_day] = daily_map.get(x_day, 0.0) + pnl

        if pnl > 0.0:
            wins += 1
            gp += pnl
            if e_ts < H2_START:
                gp1 += pnl
            else:
                gp2 += pnl
                if e_ts < Y26_START:
                    gp25 += pnl
        else:
            ap = -pnl
            gl += ap
            if e_ts < H2_START:
                gl1 += ap
            else:
                gl2 += ap
                if e_ts < Y26_START:
                    gl25 += ap

        x_hi = (x_ts // 3600 * 3600 - h_min) // 3600
        closed_delta[x_hi] += pnl

        a = int(np.searchsorted(ts_arr, e_ts, side="left"))
        b = int(np.searchsorted(ts_arr, x_ts, side="right"))
        if b > a:
            ts_sl = ts_arr[a:b]
            adv = m1["l"][a:b] if d == 1 else (m1["h"][a:b] + m1["sp_clean"][a:b] * pt)
            fl = d * (adv - epx) * dpp_eff - fee
            h_idx = (ts_sl // 3600 * 3600 - h_min) // 3600
            if len(h_idx) == 1:
                u_idx = np.array([int(h_idx[0])], dtype=np.int64)
                min_fl = np.array([float(fl[0])], dtype=np.float64)
            else:
                starts = np.empty(len(h_idx), dtype=np.int64)
                starts[0] = 0
                chg = np.flatnonzero(h_idx[1:] != h_idx[:-1]) + 1
                n_u = 1 + len(chg)
                starts[1:n_u] = chg
                st_u = starts[:n_u]
                u_idx = h_idx[st_u]
                min_fl = np.minimum.reduceat(fl, st_u)

            if crisis_mode == "cond_highvol" and sym in d1_hv_map:
                cts, flags = d1_hv_map[sym]
                u_ts = h_min + u_idx * 3600
                hv_pos = np.searchsorted(cts, u_ts, side="right") - 1
                hv_on = np.where(hv_pos >= 0, flags[np.maximum(hv_pos, 0)] != 0, False)
                mg_vec = base_mg * np.where(hv_on, 2.0 if use_df else 1.25, 1.0)
            else:
                mg_vec = np.full(len(u_idx), mg_eff, dtype=np.float64)

            if u_idx[-1] == x_hi:
                if len(u_idx) > 1:
                    pre = u_idx[:-1]
                    open_float[pre] += min_fl[:-1]
                    open_pos[pre] += 1
                    used_margin[pre] += mg_vec[:-1]
                open_float[x_hi] += min(0.0, float(min_fl[-1]) - pnl)
                open_pos[x_hi] += 1
                used_margin[x_hi] += mg_vec[-1]
            else:
                mask = u_idx < x_hi
                ui = u_idx[mask]
                open_float[ui] += min_fl[mask]
                open_pos[ui] += 1
                used_margin[ui] += mg_vec[mask]

    closed_eq = start_bal + np.cumsum(closed_delta)
    worst_eq = closed_eq + open_float
    peak_eq = np.maximum.accumulate(np.maximum(start_bal, closed_eq))
    dd_usd_arr = peak_eq - worst_eq
    dd_pct_arr = 100.0 * dd_usd_arr / np.maximum(peak_eq, 1e-9)

    eq_for_mg = np.maximum(1.0, worst_eq)
    peak_mg_pct = float(np.max(100.0 * used_margin / eq_for_mg))
    stopout = int(np.any((used_margin > 0.0) & (worst_eq < used_margin)))
    net_af = gp - gl
    gain_pct = 100.0 * net_af / start_bal if start_bal > 0 else 0.0
    avg_yr = gain_pct / span_yrs if span_yrs > 0 else 0.0

    ds_idx = sorted(daily_map.keys())
    daily_pnl = pd.Series([daily_map[k] for k in ds_idx], index=ds_idx, dtype=np.float64)

    return dict(
        trades=len(trades),
        wr_pct=100.0 * wins / len(trades),
        pf=_pf(gp, gl),
        pf_h1=_pf(gp1, gl1),
        pf_h2=_pf(gp2, gl2),
        pf_22_25=_pf(gp25, gl25),
        net_af=net_af,
        start_bal=start_bal,
        span_yrs=span_yrs,
        total_gain_pct=gain_pct,
        avg_yr_pct=avg_yr,
        max_dd_usd=float(np.max(dd_usd_arr)),
        max_dd_pct=float(np.max(dd_pct_arr)),
        min_eq=float(np.min(worst_eq)),
        max_open=int(np.max(open_pos)),
        peak_mg_pct=peak_mg_pct,
        stopout=stopout,
        surv=int(stopout == 0),
        max_concurrent_same_sym=max_same,
        daily_pnl=daily_pnl,
    )


def run_zt_tom_canonical_sim(
    tua_canon: dict[str, Any],
    start_ts: int,
    end_ts: int,
    start_bal: float = 15000.0,
    slip_ticks: float = 0.0,
    cfg_id: str = "ZT_D_TOM_LS",
    sl_m: float = 2.0,
    l_rem: int = 5,
    s_in: int = 1,
    s_out: int = 5,
    hold_bars: int = 7,
    max_spread_ticks: float = 3.0,
    use_hurricane: bool = True,
    return_trades: bool = True,
) -> dict[str, Any]:
    """Run canonical ZT_D_TOM_LS via libv23parity.so on untouched pre-FND contracts/TUA/ M1 fills.

    Signal/ATR/Hurricane Guard come strictly from roll-cleaned front-month CME Trade Date D1
    (`d1_cme`); fills execute strictly on untouched pre-FND contracts (`>= 7-10 bdays` pre-FND).
    """
    d1 = tua_canon["d1_cme"]
    tf_meta = tua_canon["tf_meta"]
    contract_list = tua_canon["contract_list"]
    avail = tua_canon["available"]
    raw_m1_map = tua_canon["raw_m1_map"]
    prof = get_sym_spec("TUA")

    wd_in = d1["wday_in_m"].to_numpy(dtype=np.int32)
    rem_wd = d1["rem_wdays"].to_numpy(dtype=np.int32)
    atr = d1["atr"].to_numpy(dtype=np.float64)
    hur = d1["hurricane"].to_numpy(dtype=bool)
    tdates = d1["tdate"].tolist()
    n = len(d1)

    raw_sig = np.where(rem_wd == int(l_rem), 1, np.where(wd_in == int(s_in), -1, 0)).astype(np.int8)
    sig_all = np.where(~hur, raw_sig, 0).astype(np.int8) if use_hurricane else raw_sig
    exit_sig = np.where(rem_wd == 0, 1, np.where(wd_in == int(s_out), -1, 0)).astype(np.int8)
    sl_dist = float(sl_m) * atr

    # Assign each signal bar i to the pre-FND contract valid on entry day tdate[i + 1]
    assign_c: list[str | None] = [None] * n
    for i in range(n - 1):
        if sig_all[i] != 0:
            assign_c[i] = pick_prefnd_tua_contract(pd.Timestamp(tdates[i + 1]), contract_list, avail)

    active_contracts = sorted({c for c in assign_c if c is not None})
    all_trades: list[dict[str, Any]] = []
    skips_size = skips_spread = skips_brk = 0
    exits_sl = exits_tp = exits_time = exits_be = exits_trail = exits_sig = 0
    max_fill_delay_s = 0
    fill_delays_gt60 = 0

    tf_open_ts = tf_meta["open_ts"]
    for cname in active_contracts:
        mkey = f"TUA::{cname}"
        sig_c = np.where([ac == cname for ac in assign_c], sig_all, 0).astype(np.int8)
        if not np.any(sig_c != 0):
            continue
        built_c = dict(
            cfg_id=cfg_id, sym="TUA", label="ZT", sector="Rates",
            module="D", sub_edge="D_TOM_LS", lane="Slow", tf_name="D1",
            is_dflat_cfg=0, use_m1_flat=False,
            tf_meta=tf_meta, sig=sig_c, exit_sig=exit_sig,
            sl_dist=sl_dist, tp_dist=None, trail_atr_arr=None,
            sim_kw=dict(
                hold_bars=int(hold_bars), trail_mode=0, be_trig_r=0.0,
                be_buf_ticks=1.0, trail_atr_mult=0.0, min_move_ticks=1.0,
                warmup_bars=1, dir_mode=0, first_profit_min_hold=0,
                stagn_bars=0, stagn_min_r=0.0, early_cut_bars=0, early_cut_r=0.0,
                fri_flatten_hm=0, max_spread_ticks=float(max_spread_ticks),
            ),
        )
        rc = run_v23_sim(built_c, raw_m1_map[mkey], start_ts, end_ts, start_bal, slip_ticks, return_trades=True, cap_mode=0)
        skips_size += int(rc["skips_size"])
        skips_spread += int(rc["skips_spread"])
        skips_brk += int(rc["skips_brk"])
        exits_sl += int(rc["exits_sl"])
        exits_tp += int(rc["exits_tp"])
        exits_time += int(rc["exits_time"])
        exits_be += int(rc["exits_be"])
        exits_trail += int(rc["exits_trail"])
        exits_sig += int(rc["exits_sig"])
        for t in rc["trades_log"]:
            tc = dict(t)
            tc["contract"] = cname
            tc["mtm_key"] = mkey
            tc["margin_eff"] = float(prof["ovn_mg"])
            tc["is_dflat"] = 0
            # Audit fill latency relative to front-month CME session open timestamp
            pos = int(np.searchsorted(tf_open_ts, int(tc["entry_ts"]), side="right")) - 1
            if pos >= 0:
                delay = int(tc["entry_ts"]) - int(tf_open_ts[pos])
                if delay > max_fill_delay_s:
                    max_fill_delay_s = delay
                if delay > 60:
                    fill_delays_gt60 += 1
            all_trades.append(tc)

    all_trades.sort(key=lambda x: (int(x["entry_ts"]), int(x["exit_ts"])))
    for i in range(1, len(all_trades)):
        assert int(all_trades[i - 1]["exit_ts"]) <= int(all_trades[i]["entry_ts"]), (
            f"Cross-contract overlap in ZT_D_TOM_LS: {all_trades[i-1]} vs {all_trades[i]}"
        )

    span_yrs = max(0.25, (end_ts - start_ts) / (365.25 * 86400.0))
    mtm = sim_shared_m1_mtm_v24(all_trades, raw_m1_map, start_bal, span_yrs)

    gp = gl = gp1 = gl1 = gp2 = gl2 = gp25 = gl25 = 0.0
    wins = tr_h1 = tr_h2 = 0
    for t in all_trades:
        p = float(t["pnl_af"])
        e_ts = int(t["entry_ts"])
        if p > 0:
            wins += 1
            gp += p
            if e_ts < H2_START:
                gp1 += p
            else:
                gp2 += p
                if e_ts < Y26_START:
                    gp25 += p
        else:
            ap = -p
            gl += ap
            if e_ts < H2_START:
                gl1 += ap
            else:
                gl2 += ap
                if e_ts < Y26_START:
                    gl25 += ap
        if e_ts < H2_START:
            tr_h1 += 1
        else:
            tr_h2 += 1

    res: dict[str, Any] = dict(
        trades=len(all_trades), wins=wins, tr_h1=tr_h1, tr_h2=tr_h2,
        net_af=gp - gl, pf_full=_pf(gp, gl),
        net_h1=gp1 - gl1, pf_h1=_pf(gp1, gl1),
        net_h2=gp2 - gl2, pf_h2=_pf(gp2, gl2),
        pf_22_25=_pf(gp25, gl25),
        eq_dd_usd=float(mtm["max_dd_usd"]), eq_dd_pct=float(mtm["max_dd_pct"]), min_eq=float(mtm["min_eq"]),
        skips_size=skips_size, skips_spread=skips_spread, skips_brk=skips_brk,
        exits_sl=exits_sl, exits_tp=exits_tp, exits_time=exits_time,
        exits_be=exits_be, exits_trail=exits_trail, exits_sig=exits_sig,
        stopout=int(mtm["stopout"]), dpp_eff=float(prof["dpp_eff"]), margin_eff=float(prof["ovn_mg"]),
        max_fill_delay_s=max_fill_delay_s, fill_delays_gt60=fill_delays_gt60,
    )
    if return_trades:
        res["trades_log"] = all_trades
    return res


def sim_v2_4_account_brain(
    trades: list[dict[str, Any]],
    m1_map: dict[str, dict[str, np.ndarray]],
    start_bal: float,
    span_yrs: float,
    med_stop_map: dict[tuple[str, str], float] | None = None,
    d1_hv_map: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
    target_risk_pct: float = 2.25,
    slow_stop_cap_pct: float = 6.0,
    fast_stop_cap_pct: float = 4.0,
    risk_floor_mult: float = 0.75,
    pos_margin_cap_pct: float = 25.0,
    max_margin_pct: float = 50.0,
    max_open_risk_pct: float = 12.0,
    max_fx_same_dir_risk_pct: float = 4.0,
    max_ag_open_risk_pct: float = 4.0,
    max_ag_open_trades: int = 1,
    max_per_sym: int = 1,
    soft_dd_pct: float = 8.0,
    soft_reset_pct: float = 4.0,
    hard_daily_pct: float = 5.0,
    emergency_kill_pct: float = 25.0,
    crisis_mode: str = "none",  # "none" | "cond_highvol" | "full_10y"
    return_accepted: bool = False,
) -> dict[str, Any]:
    """Exact Section 14.2A (V2.4c) Block 6 AccountBrain."""
    med_stop_map = med_stop_map or {}
    d1_hv_map = d1_hv_map or {}

    # Exact CCompositeStrategy priority: D_TOM_LS (0) > A_CTA_DON55_B (1) > other Slow (2) > Fast (3)
    def _prio(t: dict[str, Any]) -> int:
        se = str(t.get("sub_edge", ""))
        if se == "D_TOM_LS":
            return 0
        if se == "A_CTA_DON55_B":
            return 1
        return 2 if int(t.get("is_dflat_cfg", 0)) == 0 else 3

    ordered = sorted(
        trades,
        key=lambda x: (int(x["entry_ts"]), _prio(x), int(x.get("mod_rank", 1)), str(x["symbol"]), str(x["cfg_id"])),
    )

    active: list[dict[str, Any]] = []
    accepted: list[dict[str, Any]] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    day_start_eq = float(start_bal)
    last_ct_day: int | None = None

    brake_on = False
    soft_brake_trips = 0
    daily_kill_trips = 0
    daily_locked_day: int | None = None
    emerg_killed = False
    emerg_trips = 0
    clamped_trades = 0
    skip_counts: dict[str, int] = {}

    def _bump(k: str) -> None:
        skip_counts[k] = skip_counts.get(k, 0) + 1

    def _ct_day(ts_val: int) -> int:
        d = pd.Timestamp(int(ts_val), unit="s", tz="UTC").tz_convert(CT_TZ)
        return d.year * 10000 + d.month * 100 + d.day

    def _mg_mult(sym: str, use_df: bool, ts_val: int) -> float:
        if crisis_mode == "full_10y":
            return 2.0 if use_df else 1.25
        if crisis_mode == "cond_highvol":
            if _is_high_vol_at(ts_val, sym, d1_hv_map):
                return 2.0 if use_df else 1.25
        return 1.0

    def _update_dd_state(cd: int) -> None:
        nonlocal brake_on, soft_brake_trips, daily_kill_trips, daily_locked_day, emerg_killed, emerg_trips
        t_dd = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
        d_dd = 100.0 * max(0.0, day_start_eq - realized_eq) / day_start_eq if day_start_eq > 0 else 0.0
        if soft_dd_pct > 0.0:
            if not brake_on and t_dd >= soft_dd_pct:
                brake_on = True
                soft_brake_trips += 1
            elif brake_on and t_dd <= soft_reset_pct:
                brake_on = False
        if hard_daily_pct > 0.0 and daily_locked_day != cd and d_dd >= hard_daily_pct:
            daily_locked_day = cd
            daily_kill_trips += 1
        if emergency_kill_pct > 0.0 and (not emerg_killed) and t_dd >= emergency_kill_pct:
            emerg_killed = True
            emerg_trips += 1

    def _close_up_to(ts_limit: int) -> None:
        nonlocal active, realized_eq, peak_eq, day_start_eq, last_ct_day
        to_close = [a for a in active if a["exit_ts"] <= ts_limit]
        if not to_close:
            return
        to_close.sort(key=lambda a: a["exit_ts"])
        active = [a for a in active if a["exit_ts"] > ts_limit]
        for a in to_close:
            cd = _ct_day(a["exit_ts"])
            if last_ct_day is None or cd > last_ct_day:
                day_start_eq = realized_eq
                last_ct_day = cd
            realized_eq += a["pnl_scaled"]
            if realized_eq > peak_eq:
                peak_eq = realized_eq
            _update_dd_state(cd)

    qty_sum = 0
    peak_qty = 0
    dflat_cnt = 0

    for t in ordered:
        ets = int(t["entry_ts"])
        _close_up_to(ets)
        cd = _ct_day(ets)
        if last_ct_day is None or cd > last_ct_day:
            day_start_eq = realized_eq
            last_ct_day = cd
        _update_dd_state(cd)

        if emerg_killed:
            _bump("emergency_kill")
            continue
        if daily_locked_day == cd:
            _bump("daily_kill")
            continue

        sym = str(t["symbol"])
        sec = str(t.get("sector", V23_BASE_PROFILES[sym]["sector"]))
        is_df_cfg = bool(t.get("is_dflat_cfg", 0))
        d_dir = int(t["dir"])

        # Open trade holds (exact UTC CCompositeStrategy netting safety)
        if sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            _bump("per_sym")
            continue

        # Ag / Soy-Complex max open trades guard
        if sym in GRAINS and max_ag_open_trades > 0:
            if sum(1 for a in active if a["symbol"] in GRAINS) >= max_ag_open_trades:
                _bump("ag_max_open")
                continue

        use_df = is_df_cfg and eng.is_trade_same_day_flat_ct(t)
        try:
            prof = get_sym_spec(sym)
        except KeyError:
            prof = V23_BASE_PROFILES[sym]
        mg_1 = float(prof["day_mg"] if use_df else prof["ovn_mg"])
        if use_df and realized_eq > 100000.0:
            mg_1 *= 2.0
        mg_1 *= _mg_mult(sym, use_df, ets)

        # Fee-inclusive stop_risk_usd (1:1 parity with SHATrade Core Risk_CalcStopRiskPerLot)
        stop_risk_usd = abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"])
        cap_pct = fast_stop_cap_pct if is_df_cfg else slow_stop_cap_pct
        cap_usd = realized_eq * (cap_pct / 100.0)

        # Zone 1 (Too Wide): SKIP
        if stop_risk_usd > cap_usd + 1e-9:
            _bump("single_risk_cap")
            continue

        # Zone 2 / Zone 3 (frozen target_risk_pct = 2.25%, unbiased nearest-integer rounding)
        tgt_usd = realized_eq * (target_risk_pct / 100.0)
        if stop_risk_usd > tgt_usd:
            raw_qty = 1
        else:
            med_sl = float(med_stop_map.get((sym, str(t["cfg_id"])), stop_risk_usd))
            floor_usd = max(risk_floor_mult * med_sl, 1e-9)
            ideal_qty = tgt_usd / max(stop_risk_usd, floor_usd)
            raw_qty = max(1, int(np.floor(ideal_qty + 0.5)))

        # Single-position active-margin cap (matches MT5 OrderCalcMargin incl. crisis multipliers)
        max_qty_by_pos_mg = max(1, int(np.floor(((pos_margin_cap_pct / 100.0) * realized_eq) / max(mg_1, 1e-9))))
        micro_ceil = MICRO_CAPS.get(sym, 10**9)
        qty = min(raw_qty, max_qty_by_pos_mg, micro_ceil)

        # Universal Soft Brake (BEFORE clamp-to-fit): NEVER pause any sleeve; uniformly halve size
        if brake_on:
            qty = max(1, qty // 2)

        pre_clamp_qty = qty
        used_mg = sum(a["mg_scaled"] for a in active)
        open_rk = sum(a["risk_scaled"] for a in active)
        fx_same_rk = sum(a["risk_scaled"] for a in active if a["symbol"] in USD_FX and a["dir"] == d_dir) if sym in USD_FX else 0.0
        ag_rk = sum(a["risk_scaled"] for a in active if a["symbol"] in GRAINS) if sym in GRAINS else 0.0

        mg_lim = realized_eq * (max_margin_pct / 100.0)
        rk_lim = realized_eq * (max_open_risk_pct / 100.0)
        fx_lim = realized_eq * (max_fx_same_dir_risk_pct / 100.0)
        ag_lim = realized_eq * (max_ag_open_risk_pct / 100.0)

        # Simultaneous 5-cap clamp-to-fit
        block_reason = ""
        while qty >= 1:
            q_rk = qty * stop_risk_usd
            if q_rk > cap_usd + 1e-9:
                block_reason = "multi_single_risk_cap"
                qty -= 1
                continue
            if max_margin_pct > 0.0 and mg_1 > 0.0 and (used_mg + qty * mg_1) > mg_lim + 1e-9:
                block_reason = "margin_cap"
                qty -= 1
                continue
            if max_open_risk_pct > 0.0 and stop_risk_usd > 0.0 and (open_rk + q_rk) > rk_lim + 1e-9:
                block_reason = "open_risk_cap"
                qty -= 1
                continue
            if sym in USD_FX and max_fx_same_dir_risk_pct > 0.0 and stop_risk_usd > 0.0 and (fx_same_rk + q_rk) > fx_lim + 1e-9:
                block_reason = "fx_same_dir_cap"
                qty -= 1
                continue
            if sym in GRAINS and max_ag_open_risk_pct > 0.0 and stop_risk_usd > 0.0 and (ag_rk + q_rk) > ag_lim + 1e-9:
                block_reason = "ag_risk_cap"
                qty -= 1
                continue
            break

        if qty < 1:
            _bump(block_reason or "clamp_skip")
            continue
        if qty < pre_clamp_qty:
            clamped_trades += 1

        tc = dict(t)
        tc["pnl_af"] = float(t["pnl_af"]) * qty
        tc["rt_fee"] = float(t["rt_fee"]) * qty
        tc["dpp_eff"] = float(t["dpp_eff"]) * qty
        tc["margin_eff"] = mg_1 * qty
        tc["qty"] = qty
        tc["is_dflat"] = int(use_df)
        tc["risk_usd"] = stop_risk_usd * qty
        accepted.append(tc)

        active.append(dict(
            exit_ts=int(t["exit_ts"]), symbol=sym, sector=sec, dir=d_dir,
            is_df_cfg=is_df_cfg, pnl_scaled=tc["pnl_af"],
            mg_scaled=tc["margin_eff"], risk_scaled=tc["risk_usd"],
        ))
        qty_sum += qty
        if qty > peak_qty:
            peak_qty = qty
        if use_df:
            dflat_cnt += 1

    if active:
        _close_up_to(10**18)

    r = sim_shared_m1_mtm_v24(accepted, m1_map, start_bal, span_yrs, d1_hv_map=d1_hv_map, crisis_mode=crisis_mode)
    assert r["max_concurrent_same_sym"] <= max_per_sym, (
        f"AMP NETTING VIOLATION: {r['max_concurrent_same_sym']} > {max_per_sym}"
    )

    n_long = sum(1 for t in accepted if int(t["dir"]) == 1)
    n_short = sum(1 for t in accepted if int(t["dir"]) == -1)
    r.update(
        skipped=sum(skip_counts.values()), skip_counts=skip_counts,
        clamped_trades=clamped_trades,
        avg_qty=(qty_sum / len(accepted)) if accepted else 0.0,
        peak_qty=peak_qty,
        dflat_pct=(100.0 * dflat_cnt / len(accepted)) if accepted else 0.0,
        soft_brake_trips=soft_brake_trips,
        daily_kill_trips=daily_kill_trips,
        emerg_kill_trips=emerg_trips,
        n_long=n_long, n_short=n_short,
    )
    if return_accepted:
        r["accepted"] = accepted
    return r


def selftest() -> None:
    print("Running v2_4_6block_engine selftest...", flush=True)
    bt = v1._ts_utc("2023-01-03")
    mts = np.arange(bt, bt + 15 * 86400, 60, dtype=np.int64)
    fl = np.full(len(mts), 100.0, dtype=np.float64)
    fl_raw = np.full(len(mts), 106.5, dtype=np.float64)
    sp = np.ones(len(mts), dtype=np.int32)
    m_s: dict[str, dict[str, np.ndarray]] = {
        s: dict(ts=mts, o=fl, h=fl + 0.01, l=fl - 0.01, c=fl, sp_clean=sp)
        for s in ("GCE", "M6E", "M6A", "ZME", "TUA")
    }
    # Raw contract price space differs from shifted TUA continuous M1!
    m_s["TUA::TEST23"] = dict(ts=mts, o=fl_raw, h=fl_raw + 0.01, l=fl_raw - 0.01, c=fl_raw, sp_clean=sp)

    def _mk(sym, d_off, sl_usd, pnl, dir_v=1, is_df=0, sub="S2_TRL_B", rk=1, fee=0.0, epx=100.0, mkey=None, dur=3600):
        ets = bt + d_off * 86400 + 15 * 3600
        t = dict(
            symbol=sym, sector=V23_BASE_PROFILES[sym]["sector"], cfg_id=f"{sym}_{sub}",
            sub_edge=sub, mod_rank=rk, entry_ts=ets, exit_ts=ets + dur,
            entry_px=epx, exit_px=epx, sl_init=epx - sl_usd, dpp_eff=1.0,
            rt_fee=fee, pnl_af=pnl, dir=dir_v, is_dflat_cfg=is_df,
        )
        if mkey is not None:
            t["mtm_key"] = mkey
        return t

    # 1) Zone 1/2/3 + nearest-integer rounding + fee-inclusive stop_risk_usd + 0.75*med_sl floor + 25% pos-mg cap
    # On $15,000: tgt = $337.50 (2.25%), Slow cap = $900 (6%), Fast cap = $600 (4%)
    z_tr = [
        _mk("TUA", 0, 901.0, 100.0, is_df=0),                  # Zone 1 Slow > $900 -> SKIP
        _mk("ZME", 1, 601.0, 100.0, is_df=1),                  # Zone 1 Fast > $600 -> SKIP
        _mk("TUA", 2, 895.0, 0.0, fee=6.0, is_df=0),           # Fee-inclusive $901 > $900 -> SKIP!
        _mk("TUA", 3, 500.0, 0.0, is_df=0),                    # Zone 2 ($337.5 < $500 <= $900) -> qty=1
        _mk("TUA", 4, 225.0, 0.0, is_df=0),                    # Zone 3 ideal=337.5/225=1.50 -> nearest=2! (2*225=$450<=900, 3.00% eq)
        _mk("TUA", 5, 226.52, 0.0, is_df=0),                   # ideal=337.5/226.52=1.4899 -> nearest=1!
        _mk("GCE", 6, 50.0, 0.0, is_df=0),                     # ideal=337.5/50=6.75, but 25% pos-mg ($3,750 / $2,428) -> qty=1!
        _mk("M6E", 7, 10.0, 0.0, is_df=0),                     # floor=0.75*80=$60 -> ideal=337.5/60=5.625 -> qty=6!
    ]
    med_map = {("GCE", "GCE_S2_TRL_B"): 50.0, ("M6E", "M6E_S2_TRL_B"): 80.0, ("TUA", "TUA_S2_TRL_B"): 100.0}
    rz = sim_v2_4_account_brain(z_tr, m_s, 15000.0, 1.0, med_stop_map=med_map, return_accepted=True)
    assert [a["qty"] for a in rz["accepted"]] == [1, 2, 1, 1, 6], f"V2.4c sizing fail: {[(a['symbol'], a['qty']) for a in rz['accepted']]}"
    assert rz["skip_counts"].get("single_risk_cap") == 3, f"Fee-inclusive Zone 1 fail: {rz['skip_counts']}"

    # Verify MGC crosses 1 -> 2 at exactly $19,424 (0.25 * 19424 / 2428 = 2.000)
    r_mgc_lo = sim_v2_4_account_brain([_mk("GCE", 0, 50.0, 0.0)], m_s, 19423.0, 1.0, med_stop_map=med_map, return_accepted=True)
    r_mgc_hi = sim_v2_4_account_brain([_mk("GCE", 0, 50.0, 0.0)], m_s, 19424.0, 1.0, med_stop_map=med_map, return_accepted=True)
    assert r_mgc_lo["accepted"][0]["qty"] == 1 and r_mgc_hi["accepted"][0]["qty"] == 2, "MGC 25% pos-mg threshold fail!"

    # Verify stressed crisis margin lowers max_qty_by_pos_margin (OrderCalcMargin parity)
    r_cr_hi = sim_v2_4_account_brain([_mk("GCE", 0, 50.0, 0.0)], m_s, 19424.0, 1.0, med_stop_map=med_map, crisis_mode="full_10y", return_accepted=True)
    assert r_cr_hi["accepted"][0]["qty"] == 1, "Crisis active-margin pos-mg cap fail!"

    # 2) Verify mathematical realized-risk bound <= 3.00% for all k >= 2
    for stop_test in np.linspace(1.0, 337.5, 5000):
        ideal = 337.5 / stop_test
        k = max(1, int(np.floor(ideal + 0.5)))
        if k >= 2:
            assert (k * stop_test) / 15000.0 <= 0.0300001, f"Bound violated: k={k}, stop={stop_test}"

    # 3) Verify Universal Soft Brake (NEVER pauses Fast Lane; halves qty=max(1, qty//2)) & 5-cap clamp-to-fit
    b_tr = [
        _mk("TUA", 0, 200.0, -1300.0, is_df=0),  # -8.67% -> Soft Brake ON (also Daily Kill day 0)
        _mk("ZME", 1, 200.0, 10.0, is_df=1),     # Fast Lane MUST STILL TRADE during Soft Brake!
        _mk("M6E", 2, 10.0, 10.0, is_df=0),      # eq=13710, tgt=308.48, floor=60 -> ideal=5.14 -> raw=5 -> halved to 2!
    ]
    rb = sim_v2_4_account_brain(b_tr, m_s, 15000.0, 1.0, med_stop_map=med_map, return_accepted=True)
    assert rb["soft_brake_trips"] == 1 and rb["skip_counts"].get("soft_brake_pause", 0) == 0, f"Universal SB fail: {rb['skip_counts']}"
    assert [a["symbol"] for a in rb["accepted"]] == ["TUA", "ZME", "M6E"], f"Fast Lane paused fail: {rb['accepted']}"
    assert rb["accepted"][2]["qty"] == 2, f"SB halving fail (expected 2): {rb['accepted'][2]}"

    # Clamp-to-fit: M6E opens L $450 (qty=1), M6A wants 2x$100 ($200) -> clamped to qty=1 ($550 <= $600 4% FX cap)!
    cl_tr = [
        _mk("M6E", 0, 450.0, 20.0, dir_v=1, dur=7200),
        _mk("M6A", 0, 100.0, 20.0, dir_v=1, dur=3600),
    ]
    # Shift M6A entry 10s later so M6E is already active
    cl_tr[1]["entry_ts"] += 10
    rcl = sim_v2_4_account_brain(cl_tr, m_s, 15000.0, 1.0, med_stop_map={("M6A", "M6A_S2_TRL_B"): 100.0}, return_accepted=True)
    assert [a["qty"] for a in rcl["accepted"]] == [1, 1] and rcl["clamped_trades"] == 1, f"Clamp-to-fit fail: {rcl}"

    # 4) Verify CCompositeStrategy ZT priority (D_TOM_LS > A_CTA_DON55_B on flat tie-break; open holds) + mtm_key isolation
    p_tr = [
        _mk("TUA", 0, 200.0, 50.0, sub="A_CTA_DON55_B", rk=2, dur=7200),
        _mk("TUA", 0, 200.0, 80.0, sub="D_TOM_LS", rk=1, epx=106.5, mkey="TUA::TEST23", dur=7200),
        dict(_mk("TUA", 0, 200.0, 10.0, sub="A_CTA_DON55_B", rk=2, dur=3600), entry_ts=bt + 15 * 3600 + 3600),  # while D_TOM open -> blocked!
    ]
    rp = sim_v2_4_account_brain(p_tr, m_s, 15000.0, 1.0, return_accepted=True)
    assert len(rp["accepted"]) == 1 and rp["accepted"][0]["sub_edge"] == "D_TOM_LS", f"ZT prio fail: {rp['accepted']}"
    # If mtm_key were ignored, TUA (100.0) vs epx (106.5) would show -$13.00 phantom loss (qty=2); with mtm_key, min_eq stays >= 14999.95!
    assert rp["min_eq"] >= 14999.95, f"mtm_key isolation FAIL: min_eq={rp['min_eq']}"

    # 5) Real H1-only canonical CME loader check (strictly < H2_START)
    tc = load_tua_canonical_cme(max_utc_ts=H2_START)
    d1c = tc["d1_cme"]
    assert int((d1c["tdate"].dt.day_of_week >= 5).sum()) == 0, "Weekend CME Trade Date found!"
    assert d1c["open_time"].max() < pd.Timestamp("2022-01-01", tz="UTC"), "H2 leak in Step 1 CME loader!"
    assert d1c["atr"].notna().sum() > 1000, "Unexpectedly sparse roll-cleaned ATR!"
    print(f"  [OK] V2.4c Block 6 sizing, 25% pos-mg cap, crisis parity, <=3% bound, universal SB, clamp-to-fit, ZT prio, mtm_key PASS")
    print(f"  [OK] Canonical CME TUA H1 loader: d1={len(d1c)} bars, kept_m1={tc['kept_m1_total']}, dropped_m1={tc['dropped_m1_total']}, contracts={len(tc['contract_list'])}")
    print("V2.4c SELFTEST OK!")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
