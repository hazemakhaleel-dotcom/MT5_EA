#!/usr/bin/env python3
"""SHATrade V2.3 Step 1: Liquidity Gate, Live Spec Verification, MGC Parity,
ATR Stop-Dollar / Cost-to-Risk Audit, and TUA Untouched Pre-FND Roll Audit.

Outputs (under research/results/):
  v2_3_step1_liquidity_specs.csv
  v2_3_step1_mgc_parity.csv
  v2_3_step1_atr_stops.csv
  v2_3_step1_tua_roll_audit.csv
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
AMP_BASE = Path("/home/antigravity/market_data/amp_mt5")
CONT_BASE = AMP_BASE / "continuous_backadjusted"
CONTRACTS_BASE = AMP_BASE / "contracts"
MT5_FILES = Path(
    "/home/antigravity/.wine_mt5_11/drive_c/Program Files/"
    "AMP Global (USA) MT5 Exchange-Traded Futures Only/MQL5/Files"
)

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import v1_6block_engine as v1

# Verified against https://www.ampfutures.com/trading-info/margins on 2026-12-30
# Format: (label, sector, ovn_mg_web, day_mg_web, rt_fee, max_spread_ticks, cdiv, doc_note)
V23_WEB_SPECS: dict[str, tuple[str, str, float, float, float, int, float, str]] = {
    "GCE": ("MGC(GCE/10)", "Metals", 2428.00, 607.00, 1.50, 10, 10.0, "GCE/10 proxy for MGC"),
    "MGC": ("MGC",         "Metals", 2428.00, 607.00, 1.50, 10,  1.0, "Native AMP MGC"),
    "TUA": ("ZT",          "Rates",  1320.00, 330.00, 4.50,  3,  1.0, "ZT 2Y Note"),
    "ZSE": ("ZS",          "Grains", 2530.00, 759.00, 4.50,  4,  1.0, "Soybeans"),
    "ZLE": ("ZL",          "Grains", 2310.00, 693.00, 4.50,  4,  1.0, "Soybean Oil"),
    "ZWA": ("ZW",          "Grains", 2255.00, 676.50, 4.50,  4,  1.0, "Chicago SRW Wheat"),
    "ZME": ("ZM",          "Grains", 1705.00, 511.50, 4.50,  4,  1.0, "Soybean Meal"),
    "ZCE": ("ZC",          "Grains", 1210.00, 363.00, 4.50,  4,  1.0, "Corn (ref)"),
    "M6E": ("M6E",         "FX",      231.00,  57.75, 1.50,  3,  1.0, "Live AMP $231/$57.75 (doc $210/$52.50)"),
    "M6A": ("M6A",         "FX",      193.00,  48.25, 1.50,  3,  1.0, "Live AMP $193/$48.25 (doc $145/$36.25)"),
    "M6B": ("M6B",         "FX",      187.00,  46.75, 1.50,  3,  1.0, "Micro GBP/USD"),
    "XC":  ("XC",          "Grains",  242.00,  72.60, 2.00,  4,  1.0, "Mini-Corn probe"),
    "XB":  ("XK(XB)",      "Grains",  506.00, 151.80, 2.00,  4,  1.0, "Mini-Soybean probe (XK absent)"),
    "XW":  ("XW",          "Grains",  451.00, 135.30, 2.00,  4,  1.0, "Mini-Wheat probe"),
}

AUDIT_ORDER = ["GCE", "MGC", "TUA", "ZSE", "ZLE", "ZWA", "ZME", "M6E", "M6A", "M6B", "XC", "XB", "XW"]
H2_CUT = pd.Timestamp("2022-01-01", tz="UTC")


def load_probe_specs() -> pd.DataFrame:
    p = MT5_FILES / "specs_probe_v23.csv"
    if not p.exists():
        raise FileNotFoundError(f"Missing live MT5 probe: {p}")
    df = pd.read_csv(p)
    df = df[df["digits"].notna()].copy()
    return df.set_index("root")


def load_m1_stats(root: str, pts_per_tick: float) -> dict[str, Any]:
    m1_p = CONT_BASE / root / "M1.csv"
    if not m1_p.exists():
        return dict(exists=False)
    df = pd.read_csv(m1_p, usecols=["time", "real_volume", "spread"])
    if df.empty:
        return dict(exists=False)
    dt = pd.to_datetime(df["time"], utc=True)
    # Daily real volume in UTC trading date
    d_rv = df.assign(day=dt.dt.floor("D")).groupby("day")["real_volume"].sum()
    d_rv_h1 = d_rv[d_rv.index < H2_CUT]
    d_rv_h2 = d_rv[d_rv.index >= H2_CUT]

    sp_t = df["spread"].to_numpy(dtype=np.float64) / max(pts_per_tick, 1e-12)
    sp_t = sp_t[np.isfinite(sp_t) & (sp_t >= 0.0)]
    h1_mask = (dt < H2_CUT).to_numpy()
    h2_mask = ~h1_mask
    sp_all = df["spread"].to_numpy(dtype=np.float64) / max(pts_per_tick, 1e-12)
    sp_h1 = sp_all[h1_mask & np.isfinite(sp_all) & (sp_all >= 0.0)]
    sp_h2 = sp_all[h2_mask & np.isfinite(sp_all) & (sp_all >= 0.0)]

    # Contract & roll counts
    cdir = CONTRACTS_BASE / root
    n_contracts = sum(1 for x in cdir.iterdir() if x.is_dir()) if cdir.exists() else 0
    rsched = CONT_BASE / root / "roll_schedule.csv"
    n_rolls = max(0, sum(1 for _ in rsched.open()) - 1) if rsched.exists() else 0

    return dict(
        exists=True,
        start_dt=str(dt.iloc[0])[:10],
        end_dt=str(dt.iloc[-1])[:10],
        m1_bars=int(len(df)),
        n_contracts=int(n_contracts),
        n_rolls=int(n_rolls),
        med_daily_rv=float(d_rv.median()) if len(d_rv) else 0.0,
        med_daily_rv_h1=float(d_rv_h1.median()) if len(d_rv_h1) else 0.0,
        med_daily_rv_h2=float(d_rv_h2.median()) if len(d_rv_h2) else 0.0,
        p10_daily_rv=float(d_rv.quantile(0.10)) if len(d_rv) else 0.0,
        med_sp_ticks=float(np.median(sp_t)) if len(sp_t) else np.nan,
        p90_sp_ticks=float(np.quantile(sp_t, 0.90)) if len(sp_t) else np.nan,
        med_sp_ticks_h1=float(np.median(sp_h1)) if len(sp_h1) else np.nan,
        med_sp_ticks_h2=float(np.median(sp_h2)) if len(sp_h2) else np.nan,
    )


def calc_wilder_atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    pc = np.r_[np.nan, c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    atr = pd.Series(tr, dtype=np.float64).ewm(alpha=1.0 / period, adjust=False).mean().to_numpy(dtype=np.float64).copy()
    atr[: min(period - 1, len(atr))] = np.nan
    return atr


def run_mgc_parity(probe: pd.DataFrame) -> pd.DataFrame:
    mgc_p = CONT_BASE / "MGC" / "H1.csv"
    gce_p = CONT_BASE / "GCE" / "H1.csv"
    mgc_m1_p = CONT_BASE / "MGC" / "M1.csv"
    gce_m1_p = CONT_BASE / "GCE" / "M1.csv"
    if not (mgc_p.exists() and gce_p.exists()):
        return pd.DataFrame([dict(status="MISSING_DATA")])

    # H1 bar-by-bar comparison (shift-invariant returns + close level diff)
    m = pd.read_csv(mgc_p, usecols=["time", "close", "real_volume", "spread"])
    g = pd.read_csv(gce_p, usecols=["time", "close", "real_volume", "spread"])
    m["dt"] = pd.to_datetime(m["time"], utc=True)
    g["dt"] = pd.to_datetime(g["time"], utc=True)
    jn = m.merge(g, on="dt", suffixes=("_mgc", "_gce")).sort_values("dt")
    jn["rm"] = jn["close_mgc"].diff()
    jn["rg"] = jn["close_gce"].diff()
    v = jn["rm"].notna() & jn["rg"].notna()
    corr_diff = float(jn.loc[v, "rm"].corr(jn.loc[v, "rg"]))
    # Compare raw percentage changes on back-adjusted last segment (2025+)
    jn25 = jn[jn["dt"] >= pd.Timestamp("2025-01-01", tz="UTC")]
    diff_px = (jn["close_mgc"] - jn["close_gce"]).abs()
    diff_25 = (jn25["close_mgc"] - jn25["close_gce"]).abs() if len(jn25) else diff_px

    # Also compare untouched recent front-month MGCG27 vs GCEG27 if both exist
    raw_corr = np.nan
    raw_med_abs = np.nan
    m_m1 = pd.read_csv(mgc_m1_p, usecols=["time", "real_volume", "spread"])
    g_m1 = pd.read_csv(gce_m1_p, usecols=["time", "real_volume", "spread"])
    m_dt = pd.to_datetime(m_m1["time"], utc=True)
    g_dt = pd.to_datetime(g_m1["time"], utc=True)
    m_rv = float(m_m1.assign(d=m_dt.dt.floor("D")).groupby("d")["real_volume"].sum().median())
    g_rv = float(g_m1.assign(d=g_dt.dt.floor("D")).groupby("d")["real_volume"].sum().median())
    m_ppt = round(float(probe.loc["MGC", "tick_size"]) / float(probe.loc["MGC", "point"]))
    g_ppt = round(float(probe.loc["GCE", "tick_size"]) / float(probe.loc["GCE", "point"])) if "GCE" in probe.index else 1
    m_sp = float(np.median(m_m1["spread"].to_numpy() / m_ppt))
    g_sp = float(np.median(g_m1["spread"].to_numpy() / g_ppt))

    # M1 untouched active contract parity (last 2026 overlap)
    c_mgc = sorted((CONTRACTS_BASE / "MGC").glob("MGC*26"))
    c_gce = sorted((CONTRACTS_BASE / "GCE").glob("GCE*26"))
    raw_sym_pair = ""
    if c_mgc and c_gce:
        mp_d = c_mgc[-1] / "M1.csv"
        gp_d = (CONTRACTS_BASE / "GCE" / c_mgc[-1].name.replace("MGC", "GCE") / "M1.csv")
        if mp_d.exists() and gp_d.exists():
            raw_sym_pair = f"{c_mgc[-1].name} vs {gp_d.parent.name}"
            rm = pd.read_csv(mp_d, usecols=["time", "close"])
            rg = pd.read_csv(gp_d, usecols=["time", "close"])
            rj = rm.merge(rg, on="time", suffixes=("_m", "_g"))
            if len(rj) > 100:
                raw_med_abs = float((rj["close_m"] - rj["close_g"]).abs().median())
                raw_corr = float(rj["close_m"].diff().corr(rj["close_g"].diff()))

    return pd.DataFrame([dict(
        overlap_h1_bars=int(len(jn)),
        overlap_start=str(jn["dt"].iloc[0])[:10],
        overlap_end=str(jn["dt"].iloc[-1])[:10],
        mgc_med_daily_rv=round(m_rv, 1),
        gce_med_daily_rv=round(g_rv, 1),
        mgc_med_sp_ticks=round(m_sp, 2),
        gce_med_sp_ticks=round(g_sp, 2),
        mgc_liq_gate_pass=int(m_rv >= 2000.0 and m_sp <= 2.0),
        h1_price_diff_corr=round(corr_diff, 5),
        h1_med_abs_diff_all=round(float(diff_px.median()), 3),
        h1_p95_abs_diff_all=round(float(diff_px.quantile(0.95)), 3),
        h1_med_abs_diff_2025p=round(float(diff_25.median()), 3),
        h1_p95_abs_diff_2025p=round(float(diff_25.quantile(0.95)), 3),
        untouched_pair=raw_sym_pair,
        untouched_m1_diff_corr=round(raw_corr, 5) if np.isfinite(raw_corr) else np.nan,
        untouched_m1_med_abs_diff=round(raw_med_abs, 3) if np.isfinite(raw_med_abs) else np.nan,
    )])


def run_tua_roll_audit(probe: pd.DataFrame) -> pd.DataFrame:
    """Compare continuous Panama TUA D_TOM_LS vs untouched pre-FND contracts/TUA/ files."""
    rsched = pd.read_csv(CONT_BASE / "TUA" / "roll_schedule.csv")
    d1_cont = pd.read_csv(CONT_BASE / "TUA" / "D1.csv")
    d1_cont["dt"] = pd.to_datetime(d1_cont["time"], utc=True)
    d1_cont = d1_cont.sort_values("dt").reset_index(drop=True)
    d1_cont["atr"] = calc_wilder_atr(d1_cont, 14)
    wd_in, rem_wd = v1._causal_month_wdays(d1_cont["dt"])
    d1_cont["wd_in"] = wd_in
    d1_cont["rem_wd"] = rem_wd
    d1_cont["day"] = d1_cont["dt"].dt.strftime("%Y-%m-%d")

    # Map roll dates to (rem_wd, wd_in)
    day_to_wd = dict(zip(d1_cont["day"], zip(d1_cont["wd_in"], d1_cont["rem_wd"])))
    in_tom_cnt = 0
    roll_details = []
    for _, rr in rsched.iterrows():
        rd = str(rr["roll_time"])[:10]
        wi, rw = day_to_wd.get(rd, (-1, -1))
        in_long = (0 <= rw <= 5)
        in_short = (1 <= wi <= 5)
        in_tom = in_long or in_short
        if in_tom:
            in_tom_cnt += 1
        roll_details.append((rd, rr["from_contract"], rr["to_contract"], float(rr["price_diff"]), wi, rw, in_tom))

    # Build map of untouched individual TUA contract D1 frames
    tdir = CONTRACTS_BASE / "TUA"
    raw_d1_map: dict[str, pd.DataFrame] = {}
    contract_list: list[tuple[int, int, str]] = []
    m_num = {"H": 3, "M": 6, "U": 9, "Z": 12}
    for sub in sorted(tdir.iterdir()):
        if not sub.is_dir() or not sub.name.startswith("TUA"):
            continue
        p = sub / "D1.csv"
        if not p.exists():
            continue
        rest = sub.name[3:]
        mo = m_num.get(rest[0], 0)
        ys = rest[1:]
        yr = (2010 + int(ys)) if len(ys) == 1 else (2000 + int(ys))
        if mo == 0:
            continue
        cdf = pd.read_csv(p)
        if cdf.empty:
            continue
        cdf["dt"] = pd.to_datetime(cdf["time"], utc=True)
        cdf = cdf.sort_values("dt").reset_index(drop=True)
        cdf["day"] = cdf["dt"].dt.strftime("%Y-%m-%d")
        cdf["atr"] = calc_wilder_atr(cdf, 14)
        raw_d1_map[sub.name] = cdf.set_index("day")
        contract_list.append((yr, mo, sub.name))
    contract_list.sort()

    def pick_prefnd_contract(dt_ts: pd.Timestamp) -> str | None:
        # Universal Pre-FND Early Roll Rule:
        # Roll >= 7-10 business days before FND (ahead of rem_wd == 5 in Feb/May/Aug/Nov).
        # Specifically: for any month m, if m in {2,5,8,11} and day >= 12 -> use next quarter!
        # Or simpler: require delivery month >= current month + 2 if day >= 10, else >= current month + 1.
        y, m, d = dt_ts.year, dt_ts.month, dt_ts.day
        target_ym = (y, m)
        for cy, cm, cname in contract_list:
            # First Notice Day is last bday of previous month (cm-1).
            # Lead time requirement: avoid delivery month cm once we're in cm-1 past day 10 (well before rem_wd==5!).
            fnd_y, fnd_m = (cy - 1, 12) if cm == 1 else (cy, cm - 1)
            if (y, m) < (fnd_y, fnd_m) or ((y, m) == (fnd_y, fnd_m) and d <= 10):
                if cname in raw_d1_map:
                    return cname
        return None

    # D1 spec
    dpp = 2000.0
    tick_sz = float(probe.loc["TUA", "tick_size"])
    tick_val = float(probe.loc["TUA", "tick_value"])
    fee = 4.50
    med_sp_px = tick_sz  # 1 tick verified

    def run_d_tom_ls(use_untouched: bool) -> list[dict[str, Any]]:
        trades: list[dict[str, Any]] = []
        n = len(d1_cont)
        i = 20
        while i < n - 1:
            rw = int(d1_cont.at[i, "rem_wd"])
            wi = int(d1_cont.at[i, "wd_in"])
            d_dir = 1 if rw == 5 else (-1 if wi == 1 else 0)
            if d_dir == 0:
                i += 1
                continue
            entry_dt = d1_cont.at[i + 1, "dt"]
            if entry_dt < pd.Timestamp("2017-01-01", tz="UTC") or entry_dt >= pd.Timestamp("2027-01-01", tz="UTC"):
                i += 1
                continue
            # Exit signal is checked at close of bar where rem_wd==0 (for L) or wd_in==5 (for S)
            sig_day = d1_cont.at[i, "day"]
            ent_day = d1_cont.at[i + 1, "day"]

            # Select contract upfront before entry (never rolls mid-trade!)
            cname = "CONT_TUA"
            cdf = None
            if use_untouched:
                cname = pick_prefnd_contract(entry_dt)
                if cname is None or ent_day not in raw_d1_map[cname].index:
                    i += 1
                    continue
                cdf = raw_d1_map[cname]
                # Use prior day ATR on the exact same contract if available, else continuous ATR
                atr_val = float(cdf.at[sig_day, "atr"]) if (sig_day in cdf.index and np.isfinite(cdf.at[sig_day, "atr"])) else float(d1_cont.at[i, "atr"])
                ent_o = float(cdf.at[ent_day, "open"])
            else:
                atr_val = float(d1_cont.at[i, "atr"])
                ent_o = float(d1_cont.at[i + 1, "open"])

            if not np.isfinite(atr_val) or atr_val <= 0.0:
                i += 1
                continue
            entry_px = ent_o + (med_sp_px if d_dir == 1 else 0.0)
            sl_dist = 2.0 * atr_val
            sl_px = round((entry_px - d_dir * sl_dist) / tick_sz) * tick_sz

            # Walk forward day by day checking SL then scheduled exit (next bar open after rem_wd==0 / wd_in==5)
            j = i + 1
            exit_day = d1_cont.at[j, "day"]
            exit_px = entry_px
            reason = "EOD"
            while j < n:
                day_j = d1_cont.at[j, "day"]
                if use_untouched:
                    if day_j not in cdf.index:
                        j += 1
                        continue
                    row_o = float(cdf.at[day_j, "open"])
                    row_h = float(cdf.at[day_j, "high"])
                    row_l = float(cdf.at[day_j, "low"])
                    row_c = float(cdf.at[day_j, "close"])
                else:
                    row_o = float(d1_cont.at[j, "open"])
                    row_h = float(d1_cont.at[j, "high"])
                    row_l = float(d1_cont.at[j, "low"])
                    row_c = float(d1_cont.at[j, "close"])

                # Intrabar SL check
                if (d_dir == 1 and row_l <= sl_px) or (d_dir == -1 and row_h + med_sp_px >= sl_px):
                    exit_day = day_j
                    exit_px = min(row_o, sl_px) if d_dir == 1 else max(row_o + med_sp_px, sl_px)
                    reason = "SL"
                    break
                # Scheduled close at open of bar j+1 if bar j closes on target day
                rw_j = int(d1_cont.at[j, "rem_wd"])
                wi_j = int(d1_cont.at[j, "wd_in"])
                if ((d_dir == 1 and rw_j == 0) or (d_dir == -1 and wi_j == 5)) and (j + 1 < n):
                    nxt_day = d1_cont.at[j + 1, "day"]
                    if use_untouched and nxt_day in cdf.index:
                        exit_day = nxt_day
                        exit_px = float(cdf.at[nxt_day, "open"]) + (0.0 if d_dir == 1 else med_sp_px)
                    elif not use_untouched:
                        exit_day = nxt_day
                        exit_px = float(d1_cont.at[j + 1, "open"]) + (0.0 if d_dir == 1 else med_sp_px)
                    else:
                        exit_day = day_j
                        exit_px = row_c + (0.0 if d_dir == 1 else med_sp_px)
                    reason = "CAL"
                    break
                j += 1

            pnl_0t = d_dir * (exit_px - entry_px) * dpp - fee
            slip_2t = (2.0 * tick_val) if reason == "SL" else 0.0
            # Also report stressed 2t RT cost for comparison clarity
            pnl_2t_all = pnl_0t - 2.0 * tick_val
            trades.append(dict(
                ent_day=ent_day, exit_day=exit_day, dir=d_dir, contract=cname,
                reason=reason, pnl_0t=pnl_0t, pnl_2t_sl=pnl_0t - slip_2t, pnl_2t_all=pnl_2t_all,
            ))
            i = max(i + 1, j)
        return trades

    t_cont = run_d_tom_ls(False)
    t_raw = run_d_tom_ls(True)
    tc_map = {(t["ent_day"], t["dir"]): t for t in t_cont}
    tr_map = {(t["ent_day"], t["dir"]): t for t in t_raw}
    keys = sorted(set(tc_map) | set(tr_map))

    def _stats(tlist: list[dict[str, Any]], col: str) -> tuple[float, float]:
        arr = np.array([t[col] for t in tlist], dtype=np.float64)
        gp = float(arr[arr > 0].sum())
        gl = float(-arr[arr <= 0].sum())
        return round(float(arr.sum()), 2), round(gp / gl if gl > 1e-9 else (99.0 if gp > 0 else 0.0), 3)

    c_net0, c_pf0 = _stats(t_cont, "pnl_0t")
    c_net2, c_pf2 = _stats(t_cont, "pnl_2t_sl")
    r_net0, r_pf0 = _stats(t_raw, "pnl_0t")
    r_net2, r_pf2 = _stats(t_raw, "pnl_2t_sl")

    rows = []
    # Summary row first
    rows.append(dict(
        row_type="SUMMARY",
        roll_date=f"{in_tom_cnt}/{len(roll_details)}_rolls_in_TOM",
        from_contract="CONT_TUA",
        to_contract="UNTOUCHED_PREFND",
        price_diff=round(r_net0 - c_net0, 2),
        wd_in=len(t_cont),
        rem_wd=len(t_raw),
        in_tom_window=in_tom_cnt,
        cont_net_0t=c_net0,
        cont_pf_0t=c_pf0,
        cont_net_2t=c_net2,
        cont_pf_2t=c_pf2,
        raw_net_0t=r_net0,
        raw_pf_0t=r_pf0,
        raw_net_2t=r_net2,
        raw_pf_2t=r_pf2,
        delta_net_0t=round(r_net0 - c_net0, 2),
        notes="SUMMARY_COMPARISON_2017_2026_1X",
    ))

    # Log every quarterly roll collision
    for rd, fc, tc, pdiff, wi, rw, in_t in roll_details:
        if in_t:
            rows.append(dict(
                row_type="ROLL_IN_TOM",
                roll_date=rd, from_contract=fc, to_contract=tc, price_diff=round(pdiff, 8),
                wd_in=wi, rem_wd=rw, in_tom_window=1,
                cont_net_0t=np.nan, cont_pf_0t=np.nan, cont_net_2t=np.nan, cont_pf_2t=np.nan,
                raw_net_0t=np.nan, raw_pf_0t=np.nan, raw_net_2t=np.nan, raw_pf_2t=np.nan,
                delta_net_0t=np.nan, notes="Panama roll inside D_TOM_LS holding window",
            ))

    # Log paired trade comparisons where delta != 0 or roll month
    for k in keys:
        a = tc_map.get(k)
        b = tr_map.get(k)
        if a and b:
            d0 = b["pnl_0t"] - a["pnl_0t"]
            if abs(d0) >= 0.01 or k[0][5:7] in ("02", "05", "08", "11", "03", "06", "09", "12"):
                rows.append(dict(
                    row_type="TRADE_CMP",
                    roll_date=k[0], from_contract="CONT_TUA", to_contract=b["contract"],
                    price_diff=round(d0, 2), wd_in=k[1], rem_wd=0,
                    in_tom_window=int(k[0][5:7] in ("02", "05", "08", "11")),
                    cont_net_0t=round(a["pnl_0t"], 2), cont_pf_0t=np.nan,
                    cont_net_2t=round(a["pnl_2t_sl"], 2), cont_pf_2t=np.nan,
                    raw_net_0t=round(b["pnl_0t"], 2), raw_pf_0t=np.nan,
                    raw_net_2t=round(b["pnl_2t_sl"], 2), raw_pf_2t=np.nan,
                    delta_net_0t=round(d0, 2),
                    notes=f"cont_rsn={a['reason']} raw_rsn={b['reason']} exit={b['exit_day']}",
                ))

    return pd.DataFrame(rows)


def main() -> None:
    probe = load_probe_specs()
    liq_rows = []
    stop_rows = []
    surviving: list[str] = []

    for root in AUDIT_ORDER:
        lbl, sec, ovn_web, day_web, fee, max_sp, cdiv, note = V23_WEB_SPECS[root]
        pr_key = root if root in probe.index else ("MGC" if root == "GCE" and "MGC" in probe.index else None)
        if pr_key is None:
            liq_rows.append(dict(root=root, label=lbl, sector=sec, status="NO_MT5_PROBE"))
            continue
        pr = probe.loc[pr_key]
        digits = int(pr["digits"])
        point = float(pr["point"])
        tick_sz = float(pr["tick_size"])
        tick_val_raw = float(pr["tick_value"])
        dpp_raw = float(pr["dpp"])
        # For GCE/10 proxy, divide tick_value and dpp by 10.0 to reflect MGC sizing
        tick_val_eff = tick_val_raw / (cdiv if root == "GCE" and pr_key == "GCE" else 1.0)
        dpp_eff = dpp_raw / (cdiv if root == "GCE" and pr_key == "GCE" else 1.0)
        mt5_day = float(pr["margin_init"])
        eff_day = max(mt5_day, day_web)
        pts_per_tick = max(1.0, round(tick_sz / point)) if point > 0 else 1.0

        st = load_m1_stats(root, pts_per_tick)
        if not st["exists"]:
            liq_rows.append(dict(root=root, label=lbl, sector=sec, status="NO_M1_DATA", note=note))
            continue

        # Mini-grain quick gate: if exported >= 2021 only, judge on available window
        liq_pass = (st["med_daily_rv"] >= 2000.0) and (st["med_sp_ticks"] <= 2.0)
        liq_rows.append(dict(
            root=root, label=lbl, sector=sec, probe_sym=str(pr["sym"]),
            digits=digits, point=point, tick_size=tick_sz,
            pts_per_tick=int(pts_per_tick), tick_val_eff=round(tick_val_eff, 4),
            dpp_eff=round(dpp_eff, 4), amp_ovn_mg=ovn_web, amp_day_mg=day_web,
            mt5_day_mg=mt5_day, eff_day_mg=eff_day, rt_fee=fee, max_spread_ticks=max_sp,
            start_dt=st["start_dt"], end_dt=st["end_dt"], m1_bars=st["m1_bars"],
            n_contracts=st["n_contracts"], n_rolls=st["n_rolls"],
            med_daily_rv=round(st["med_daily_rv"], 1),
            med_daily_rv_h1=round(st["med_daily_rv_h1"], 1),
            med_daily_rv_h2=round(st["med_daily_rv_h2"], 1),
            p10_daily_rv=round(st["p10_daily_rv"], 1),
            med_sp_ticks=round(st["med_sp_ticks"], 3),
            p90_sp_ticks=round(st["p90_sp_ticks"], 3),
            med_sp_ticks_h1=round(st["med_sp_ticks_h1"], 3),
            med_sp_ticks_h2=round(st["med_sp_ticks_h2"], 3),
            liq_gate_pass=int(liq_pass),
            note=note,
        ))
        if liq_pass:
            surviving.append(root)

        # ATR Stop-Dollar & 2t Cost-to-Risk % audit across H1, H4, D1
        for tf, mult in (("H1", 1.5), ("H4", 1.5), ("D1", 1.25), ("D1", 2.0)):
            csv_p = CONT_BASE / root / f"{tf}.csv"
            if not csv_p.exists():
                continue
            df = pd.read_csv(csv_p, usecols=["time", "high", "low", "close"])
            df["dt"] = pd.to_datetime(df["time"], utc=True)
            df = df.sort_values("dt").reset_index(drop=True)
            atr = calc_wilder_atr(df, 14)
            stop_usd = mult * atr * dpp_eff
            ok = np.isfinite(stop_usd) & (stop_usd > 0)
            s_all = stop_usd[ok & (df["dt"] >= pd.Timestamp("2016-01-01", tz="UTC")).to_numpy()]
            s_h1 = stop_usd[ok & (df["dt"] < H2_CUT).to_numpy()]
            s_h2 = stop_usd[ok & (df["dt"] >= H2_CUT).to_numpy()]
            p50_all = float(np.median(s_all)) if len(s_all) else np.nan
            p90_all = float(np.quantile(s_all, 0.90)) if len(s_all) else np.nan
            p50_h1 = float(np.median(s_h1)) if len(s_h1) else np.nan
            p90_h1 = float(np.quantile(s_h1, 0.90)) if len(s_h1) else np.nan
            p50_h2 = float(np.median(s_h2)) if len(s_h2) else np.nan
            # V2.3a locked numerator: 2t stressed RT cost = 1x med spread + RT fee + 2t stop slip
            med_sp_usd = st["med_sp_ticks"] * tick_val_eff
            cost_0t = med_sp_usd + fee
            cost_2t = med_sp_usd + fee + 2.0 * tick_val_eff
            c2r_0t_h1 = 100.0 * cost_0t / p50_h1 if np.isfinite(p50_h1) and p50_h1 > 0 else np.nan
            c2r_2t_h1 = 100.0 * cost_2t / p50_h1 if np.isfinite(p50_h1) and p50_h1 > 0 else np.nan
            c2r_2t_all = 100.0 * cost_2t / p50_all if np.isfinite(p50_all) and p50_all > 0 else np.nan
            stop_rows.append(dict(
                root=root, label=lbl, sector=sec, liq_gate_pass=int(liq_pass),
                tf=tf, sl_atr_mult=mult,
                stop_p50_all=round(p50_all, 2), stop_p90_all=round(p90_all, 2),
                stop_p50_h1=round(p50_h1, 2), stop_p90_h1=round(p90_h1, 2),
                stop_p50_h2=round(p50_h2, 2),
                med_sp_usd=round(med_sp_usd, 2), rt_fee=fee,
                cost_0t_usd=round(cost_0t, 2), cost_2t_usd=round(cost_2t, 2),
                c2r_0t_h1_pct=round(c2r_0t_h1, 2),
                c2r_2t_h1_pct=round(c2r_2t_h1, 2),
                c2r_2t_all_pct=round(c2r_2t_all, 2),
                c2r_2t_le12_h1=int(np.isfinite(c2r_2t_h1) and c2r_2t_h1 <= 12.0),
            ))

    df_liq = pd.DataFrame(liq_rows)
    df_stop = pd.DataFrame(stop_rows)
    df_mgc = run_mgc_parity(probe)
    df_tua = run_tua_roll_audit(probe)

    df_liq.to_csv(RES_DIR / "v2_3_step1_liquidity_specs.csv", index=False, lineterminator="\n")
    df_stop.to_csv(RES_DIR / "v2_3_step1_atr_stops.csv", index=False, lineterminator="\n")
    df_mgc.to_csv(RES_DIR / "v2_3_step1_mgc_parity.csv", index=False, lineterminator="\n")
    df_tua.to_csv(RES_DIR / "v2_3_step1_tua_roll_audit.csv", index=False, lineterminator="\n")

    print("=== STEP 1: LIQUIDITY & SPECS ===")
    cols_l = ["root", "label", "probe_sym", "pts_per_tick", "tick_val_eff", "amp_ovn_mg", "amp_day_mg", "mt5_day_mg", "start_dt", "end_dt", "med_daily_rv", "med_sp_ticks", "liq_gate_pass"]
    print(df_liq[[c for c in cols_l if c in df_liq.columns]].to_string(index=False))

    print("\n=== STEP 1: NATIVE MGC vs GCE/10 PARITY ===")
    print(df_mgc.to_string(index=False))

    print("\n=== STEP 1: H1 1.5x ATR STOP DOLLARS & 2t COST-TO-RISK ===")
    h1s = df_stop[df_stop["tf"] == "H1"]
    print(h1s[["root", "label", "liq_gate_pass", "stop_p50_h1", "stop_p90_h1", "stop_p50_all", "cost_0t_usd", "cost_2t_usd", "c2r_0t_h1_pct", "c2r_2t_h1_pct", "c2r_2t_le12_h1"]].to_string(index=False))

    print("\n=== STEP 1: D1 2.0x ATR STOP DOLLARS ===")
    d1s = df_stop[(df_stop["tf"] == "D1") & (df_stop["sl_atr_mult"] == 2.0)]
    print(d1s[["root", "label", "stop_p50_h1", "stop_p90_h1", "stop_p50_all", "c2r_2t_h1_pct", "c2r_2t_le12_h1"]].to_string(index=False))

    print("\n=== STEP 1: TUA UNTOUCHED PRE-FND ROLL AUDIT ===")
    print(df_tua.head(15).to_string(index=False))


if __name__ == "__main__":
    main()
