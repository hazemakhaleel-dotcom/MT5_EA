#!/usr/bin/env python3
"""SHATrade V2.3 / V2.3a 6-Block Blueprint Engine.

Implements Sections 13 & 13.5 strictly:
  - Uses libv23parity.so (M1-exact America/Chicago daily flatten & pause blocking)
  - 100% ZoneInfo("America/Chicago") DST-aware session handling & early closes
  - 100% back-adjustment-invariant signals (absolute price diffs / ATR multiples ONLY)
  - Per-symbol MaxSpread (3t FX/ZT, 4t Ags, 10t MGC/GCE)
  - Locked Block 6 AccountBrain:
      * Frozen target_risk_pct = 1.75%
      * 3-Zone Volatility Sizing w/ hard caps (5.0% Slow / 3.0% Fast)
      * risk_floor_usd = max(0.005 * eq, 0.5 * H1_median_stop_usd)
      * Pure-Micro ceilings: M6E <= 12, M6A <= 15, M6B <= 15 (zero switching)
      * Caps: 50% margin, 10% combined open risk, 4% same-dir USD FX,
              3.5% Ag open risk + max 1 open Ag trade, max_concurrent_same_sym == 1
      * ZT priority: open trade holds; flat tie-break D_TOM_LS > A_CTA_DON55_B
      * Brakes: -8% Soft Brake (pause Fast/secondary + cap active qty=1 until -4%),
                -5% Daily Kill, -25% Emergency Kill
      * Crisis margin stress: none | cond_highvol (D1 ATR > 1.5*ATR_MA50) | full_10y
"""
from __future__ import annotations

import calendar
import ctypes
import datetime as dt_mod
import sys
from collections import deque
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_BASE = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
MT5_FILES = Path(
    "/home/antigravity/.wine_mt5_11/drive_c/Program Files/"
    "AMP Global (USA) MT5 Exchange-Traded Futures Only/MQL5/Files"
)
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import sr_tl_lib as st
import v1_6block_engine as v1
import v1_1_6block_engine as v11
import v1_2_6block_engine as v12
import v1_3_6block_engine as v13

CT_TZ = ZoneInfo("America/Chicago")
EPOCH_UTC = pd.Timestamp("1970-01-01", tz="UTC")
YEARS_ALL = list(range(2016, 2027))
YEARS_FULL = list(range(2017, 2027))
YEARS_H1_FULL = list(range(2017, 2022))
YEARS_H2_FULL = list(range(2022, 2027))
Y_BOUNDS = v1.Y_BOUNDS
FULL_START = v1.FULL_START
H2_START = v1.H2_START
Y26_START = v1.Y26_START
FULL_END = v1.FULL_END
_pf = v1._pf

GRAINS = {"ZSE", "ZLE", "ZWA", "ZME", "ZCE"}
USD_FX = {"M6E", "M6A", "M6B", "EEU"}
MICRO_CAPS = {"M6E": 12, "M6A": 15, "M6B": 15}

# Live AMP published margins (https://www.ampfutures.com/trading-info/margins, 2026-12-30)
# Cross-checked against live MT5 probe in Step 1 (max(mt5_day, web_day) used conservatively)
V23_BASE_PROFILES: dict[str, dict[str, Any]] = {
    "GCE": dict(label="MGC", sector="Metals", cdiv=10.0, ovn_mg=2428.0, day_mg=607.00, fee=1.50, max_spread_ticks=10.0, is_grain=False),
    "MGC": dict(label="MGC", sector="Metals", cdiv=1.0,  ovn_mg=2428.0, day_mg=607.00, fee=1.50, max_spread_ticks=10.0, is_grain=False),
    "TUA": dict(label="ZT",  sector="Rates",  cdiv=1.0,  ovn_mg=1320.0, day_mg=330.00, fee=4.50, max_spread_ticks=3.0,  is_grain=False),
    "ZSE": dict(label="ZS",  sector="Grains", cdiv=1.0,  ovn_mg=2530.0, day_mg=759.00, fee=4.50, max_spread_ticks=4.0,  is_grain=True),
    "ZLE": dict(label="ZL",  sector="Grains", cdiv=1.0,  ovn_mg=2310.0, day_mg=693.00, fee=4.50, max_spread_ticks=4.0,  is_grain=True),
    "ZWA": dict(label="ZW",  sector="Grains", cdiv=1.0,  ovn_mg=2255.0, day_mg=676.50, fee=4.50, max_spread_ticks=4.0,  is_grain=True),
    "ZME": dict(label="ZM",  sector="Grains", cdiv=1.0,  ovn_mg=1705.0, day_mg=511.50, fee=4.50, max_spread_ticks=4.0,  is_grain=True),
    "ZCE": dict(label="ZC",  sector="Grains", cdiv=1.0,  ovn_mg=1210.0, day_mg=363.00, fee=4.50, max_spread_ticks=4.0,  is_grain=True),
    "M6E": dict(label="M6E", sector="FX",     cdiv=1.0,  ovn_mg=231.0,  day_mg=57.75,  fee=1.50, max_spread_ticks=3.0,  is_grain=False),
    "M6A": dict(label="M6A", sector="FX",     cdiv=1.0,  ovn_mg=193.0,  day_mg=48.25,  fee=1.50, max_spread_ticks=3.0,  is_grain=False),
    "M6B": dict(label="M6B", sector="FX",     cdiv=1.0,  ovn_mg=187.0,  day_mg=46.75,  fee=1.50, max_spread_ticks=3.0,  is_grain=False),
    "EEU": dict(label="E7",  sector="FX",     cdiv=1.0,  ovn_mg=1155.0, day_mg=288.75, fee=4.50, max_spread_ticks=3.0,  is_grain=False),
}

# ---------------------------------------------------------------------------
# Load libv23parity.so (mt5_parity_core + optional m1_flat_arr)
# ---------------------------------------------------------------------------
_LIB_PATH = SCRIPT_DIR / "libv23parity.so"
_LIB = ctypes.CDLL(str(_LIB_PATH))
_LIB.run_sim_mt5.restype = None
_LIB.run_sim_mt5.argtypes = [
    ctypes.c_int64,
    ctypes.POINTER(ctypes.c_int64),
    ctypes.POINTER(ctypes.c_int32),
    ctypes.POINTER(ctypes.c_int8),
    ctypes.POINTER(ctypes.c_int8),
    ctypes.POINTER(ctypes.c_int8),  # m1_flat_arr
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.c_int64,
    ctypes.POINTER(ctypes.c_int64),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_int32),
    ctypes.POINTER(mp.SimParams),
    ctypes.POINTER(mp.SimResult),
    ctypes.POINTER(ctypes.c_int64),
    ctypes.POINTER(ctypes.c_int64),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_double),
    ctypes.POINTER(ctypes.c_int8),
    ctypes.POINTER(ctypes.c_int8),
]


def _load_probe_dict() -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    p = MT5_FILES / "specs_probe_v23.csv"
    if p.exists():
        df = pd.read_csv(p)
        for _, r in df.iterrows():
            if pd.notna(r.get("digits")):
                out[str(r["root"])] = dict(
                    digits=int(r["digits"]),
                    point=float(r["point"]),
                    tick_size=float(r["tick_size"]),
                    tick_value=float(r["tick_value"]),
                    dpp=float(r["dpp"]),
                    mt5_day=float(r["margin_init"]),
                )
    return out


_PROBE_CACHE: dict[str, dict[str, float]] | None = None


def get_sym_spec(sym: str) -> dict[str, Any]:
    global _PROBE_CACHE
    if _PROBE_CACHE is None:
        _PROBE_CACHE = _load_probe_dict()
    bp = dict(V23_BASE_PROFILES[sym])
    cdiv = float(bp["cdiv"])
    if sym in _PROBE_CACHE:
        pr = _PROBE_CACHE[sym]
        bp["digits"] = int(pr["digits"])
        bp["point"] = float(pr["point"])
        bp["tick_size"] = float(pr["tick_size"])
        bp["dpp_raw"] = float(pr["dpp"])
        bp["dpp_eff"] = float(pr["dpp"]) / cdiv
        bp["tick_val_eff"] = float(pr["tick_value"]) / cdiv
        bp["day_mg"] = max(float(bp["day_mg"]), float(pr["mt5_day"]))
    elif sym in mp.MT5_SPECS:
        dpp, dig, pt, ts, tv, _mg, _sp_m, _sp_c = mp.MT5_SPECS[sym]
        bp["digits"] = int(dig)
        bp["point"] = float(pt)
        bp["tick_size"] = float(ts)
        bp["dpp_raw"] = float(dpp)
        bp["dpp_eff"] = float(dpp) / cdiv
        bp["tick_val_eff"] = float(tv) / cdiv
    else:
        raise KeyError(f"No spec found for {sym}")
    bp["pts_per_tick"] = max(1.0, round(bp["tick_size"] / bp["point"]))
    return bp


# ---------------------------------------------------------------------------
# America/Chicago DST & CME/CBOT Holiday Early-Close Calendar
# ---------------------------------------------------------------------------
def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt_mod.date:
    # weekday: Mon=0..Sun=6
    d = dt_mod.date(year, month, 1)
    off = (weekday - d.weekday()) % 7
    return d + dt_mod.timedelta(days=off + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> dt_mod.date:
    last_dom = calendar.monthrange(year, month)[1]
    d = dt_mod.date(year, month, last_dom)
    off = (d.weekday() - weekday) % 7
    return d - dt_mod.timedelta(days=off)


def _easter_date(year: int) -> dt_mod.date:
    # Anonymous Gregorian algorithm (Meeus/Jones/Butcher)
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt_mod.date(year, month, day)


def build_cme_holiday_sets(years: list[int]) -> tuple[set[int], set[int], set[int]]:
    """Return (grain_early_1205, fx_early_1200, fx_good_friday) as integer YYYYMMDD."""
    grain_early: set[int] = set()
    fx_early: set[int] = set()
    good_fri: set[int] = set()
    for y in years:
        tg = _nth_weekday(y, 11, 3, 4)  # 4th Thu Nov
        bf = tg + dt_mod.timedelta(days=1)
        xmas_eve = dt_mod.date(y, 12, 24)
        for d in (bf, xmas_eve):
            if d.weekday() < 5:
                grain_early.add(d.year * 10000 + d.month * 100 + d.day)
                fx_early.add(d.year * 10000 + d.month * 100 + d.day)
        # US federal holidays with CME FX 12:00 CT early close
        mlk = _nth_weekday(y, 1, 0, 3)
        pres = _nth_weekday(y, 2, 0, 3)
        mem = _last_weekday(y, 5, 0)
        lab = _nth_weekday(y, 9, 0, 1)
        for d in (mlk, pres, mem, lab, tg):
            fx_early.add(d.year * 10000 + d.month * 100 + d.day)
        if y >= 2022:
            jt = dt_mod.date(y, 6, 19)
            if jt.weekday() == 5:
                jt -= dt_mod.timedelta(days=1)
            elif jt.weekday() == 6:
                jt += dt_mod.timedelta(days=1)
            fx_early.add(jt.year * 10000 + jt.month * 100 + jt.day)
        j4 = dt_mod.date(y, 7, 4)
        if j4.weekday() == 5:
            j3 = dt_mod.date(y, 7, 3)
            fx_early.add(j3.year * 10000 + j3.month * 100 + j3.day)
        elif j4.weekday() == 6:
            j5 = dt_mod.date(y, 7, 5)
            fx_early.add(j5.year * 10000 + j5.month * 100 + j5.day)
        else:
            fx_early.add(j4.year * 10000 + j4.month * 100 + j4.day)
            if j4.weekday() >= 1:
                j3 = dt_mod.date(y, 7, 3)
                fx_early.add(j3.year * 10000 + j3.month * 100 + j3.day)
        gf = _easter_date(y) - dt_mod.timedelta(days=2)
        good_fri.add(gf.year * 10000 + gf.month * 100 + gf.day)
    # Historical one-off National Day of Mourning (Jimmy Carter 2025-01-09, Grains closed 12:15 CT)
    grain_early.add(20250109)
    fx_early.add(20250109)
    return grain_early, fx_early, good_fri


_GRAIN_EARLY, _FX_EARLY, _GOOD_FRI = build_cme_holiday_sets(list(range(2015, 2028)))


def utc_ts_to_ct_arrays(ts_arr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Convert UTC epoch seconds to (ct_yyyymmdd, ct_day_id, ct_hhmm) in America/Chicago."""
    dt_ct = pd.to_datetime(ts_arr, unit="s", utc=True).tz_convert(CT_TZ)
    ymd = (dt_ct.year * 10000 + dt_ct.month * 100 + dt_ct.day).to_numpy(dtype=np.int32)
    hm = (dt_ct.hour * 100 + dt_ct.minute).to_numpy(dtype=np.int32)
    # Integer day id relative to 1970-01-01 using naive CT date
    d_naive = pd.DatetimeIndex(dt_ct.tz_localize(None)).normalize()
    did = ((d_naive - pd.Timestamp("1970-01-01")) // pd.Timedelta("1D")).to_numpy(dtype=np.int64)
    return ymd, did, hm


def build_ct_m1_flatten_mask(sym: str, m1_ts: np.ndarray) -> np.ndarray:
    """Return int8 mask aligned to m1_ts: 0=allow, 1=flatten+block, 2=block entry only."""
    ymd, _, hm = utc_ts_to_ct_arrays(m1_ts)
    is_gr = sym in GRAINS
    mask = np.zeros(len(m1_ts), dtype=np.int8)
    if is_gr:
        is_early = np.isin(ymd, np.fromiter(_GRAIN_EARLY, dtype=np.int32))
        flat_cut = np.where(is_early, 1155, 1255)
        # Flatten open positions from flat_cut through end of RTH (< 1700 CT)
        mask[(hm >= flat_cut) & (hm < 1700)] = 1
        # Block overnight Globex grain entries and 7:45-8:29 CT morning pause
        mask[(hm >= 1700) | (hm < 830)] = np.maximum(mask[(hm >= 1700) | (hm < 830)], 2)
    else:
        is_early = np.isin(ymd, np.fromiter(_FX_EARLY, dtype=np.int32))
        is_gf = np.isin(ymd, np.fromiter(_GOOD_FRI, dtype=np.int32))
        flat_cut = np.where(is_early, 1150, 1400)
        mask[(hm >= flat_cut) & (hm < 1700)] = 1
        mask[is_gf & (hm >= 955) & (hm < 1700)] = 1
        mask[is_gf & (hm < 955)] = np.maximum(mask[is_gf & (hm < 955)], 2)
    return mask


def is_trade_same_day_flat_ct(t: dict[str, Any]) -> bool:
    """Exact America/Chicago same-day-flat verification for AMP day-margin honesty."""
    sym = t.get("symbol", "")
    is_gr = sym in GRAINS
    ed = pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").tz_convert(CT_TZ)
    xd = pd.Timestamp(int(t["exit_ts"]), unit="s", tz="UTC").tz_convert(CT_TZ)
    if ed.date() != xd.date():
        return False
    ymd = xd.year * 10000 + xd.month * 100 + xd.day
    xhm = xd.hour * 100 + xd.minute
    if is_gr:
        lim = 1155 if ymd in _GRAIN_EARLY else 1255
        return (ed.hour * 100 + ed.minute >= 830) and (xhm <= lim)
    lim = 955 if ymd in _GOOD_FRI else (1150 if ymd in _FX_EARLY else 1400)
    return xhm <= lim


# ---------------------------------------------------------------------------
# Data Loading & Fast Causal Frame Builder
# ---------------------------------------------------------------------------
def load_m1_v23(sym: str) -> dict[str, np.ndarray]:
    """Load M1 arrays directly from AMP backadjusted CSV without touching mt5_parity_engine."""
    sp = get_sym_spec(sym)
    p = DATA_BASE / sym / "M1.csv"
    if not p.exists():
        raise FileNotFoundError(f"Missing M1 data: {p}")
    df = pd.read_csv(
        p,
        usecols=["time", "open", "high", "low", "close", "spread"],
    )
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    ok = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    df = df.loc[ok].copy()
    dt = pd.to_datetime(df["time"], utc=True)
    ts = ((dt - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)
    order = np.argsort(ts, kind="mergesort")
    ts = ts[order]
    o = df["open"].to_numpy(dtype=np.float64)[order]
    h = df["high"].to_numpy(dtype=np.float64)[order]
    l = df["low"].to_numpy(dtype=np.float64)[order]
    c = df["close"].to_numpy(dtype=np.float64)[order]
    spr = df["spread"].to_numpy(dtype=np.int32)[order]
    # Deduplicate keeping last timestamp
    if len(ts) > 1:
        keep = np.r_[ts[:-1] != ts[1:], True]
        ts, o, h, l, c, spr = ts[keep], o[keep], h[keep], l[keep], c[keep], spr[keep]
    # Cap clean median spread spikes? No: use exact recorded spread points as sp_clean (same as mp)
    # Wait: check how mp defines sp_clean: raw spread where >0, else med_spread
    pos = spr[spr > 0]
    med_sp = int(np.median(pos)) if len(pos) else int(round(sp["pts_per_tick"]))
    sp_clean = np.where(spr > 0, spr, med_sp).astype(np.int32)
    flat_mask = build_ct_m1_flatten_mask(sym, ts)
    return dict(
        ts=np.ascontiguousarray(ts, dtype=np.int64),
        o=np.ascontiguousarray(o, dtype=np.float64),
        h=np.ascontiguousarray(h, dtype=np.float64),
        l=np.ascontiguousarray(l, dtype=np.float64),
        c=np.ascontiguousarray(c, dtype=np.float64),
        sp_clean=np.ascontiguousarray(sp_clean, dtype=np.int32),
        m1_flat_ct=np.ascontiguousarray(flat_mask, dtype=np.int8),
        med_sp_pts=med_sp,
    )


def _zroll(arr: np.ndarray, lb: int = 120) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    mu = s.rolling(lb, min_periods=max(20, lb // 3)).mean()
    sd = s.rolling(lb, min_periods=max(20, lb // 3)).std().replace(0.0, np.nan)
    z = ((s - mu) / sd).to_numpy(dtype=np.float64)
    return np.clip(np.nan_to_num(z, nan=0.0, posinf=3.0, neginf=-3.0), -3.0, 3.0)


def _rvol_tod_ct(ct_hm: np.ndarray, vr: np.ndarray) -> np.ndarray:
    """Strictly causal rolling time-of-day relative volume in America/Chicago."""
    df = pd.DataFrame({"hm": ct_hm, "v": np.maximum(np.nan_to_num(vr, nan=1.0), 1.0)})
    med = df.groupby("hm", sort=False)["v"].transform(
        lambda x: x.shift(1).rolling(20, min_periods=5).median()
    ).to_numpy(dtype=np.float64)
    return df["v"].to_numpy(dtype=np.float64) / np.maximum(med, 1.0)


def compute_zarattini_additive_bands_ct(
    df: pd.DataFrame,
    open_hm: int = 700,
    end_hm: int = 1200,
    lookback_days: int = 14,
    min_periods: int = 7,
    mult: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """100% back-adjustment-invariant Zarattini noise bands in America/Chicago.

    Uses strictly causal rolling mean of |close_hm - sess_open| (additive price
    units, ZERO % of price!) over prior completed CT days.
    """
    day_id = df["ct_day_id"].to_numpy(dtype=np.int64)
    hhmm = df["ct_hhmm"].to_numpy(dtype=np.int32)
    o = df["o"].to_numpy(dtype=np.float64)
    c = df["c"].to_numpy(dtype=np.float64)
    n = len(df)
    ub = np.full(n, np.nan, dtype=np.float64)
    lb = np.full(n, np.nan, dtype=np.float64)

    hist: dict[int, deque[float]] = {}
    cur_d = -10**18
    prev_day_c = np.nan
    last_c_today = np.nan
    sess_open = np.nan
    pending_today: dict[int, float] = {}

    for i in range(n):
        di = int(day_id[i])
        if di != cur_d:
            if cur_d != -10**18:
                for hm_k, mv in pending_today.items():
                    if hm_k not in hist:
                        hist[hm_k] = deque(maxlen=lookback_days)
                    hist[hm_k].append(mv)
                prev_day_c = last_c_today
            pending_today = {}
            sess_open = np.nan
            last_c_today = np.nan
            cur_d = di

        hm = int(hhmm[i])
        if hm == open_hm and np.isfinite(o[i]):
            sess_open = float(o[i])
        if open_hm <= hm <= end_hm and np.isfinite(sess_open) and np.isfinite(c[i]):
            dq = hist.get(hm)
            if dq is not None and len(dq) >= min_periods:
                avg_abs = float(sum(dq) / len(dq))
                anc_hi = max(sess_open, prev_day_c) if np.isfinite(prev_day_c) else sess_open
                anc_lo = min(sess_open, prev_day_c) if np.isfinite(prev_day_c) else sess_open
                ub[i] = anc_hi + mult * avg_abs
                lb[i] = anc_lo - mult * avg_abs
            pending_today[hm] = abs(float(c[i]) - sess_open)
        if np.isfinite(c[i]):
            last_c_today = float(c[i])
    return ub, lb


def build_cbot_rth_h1_from_m1(m1: dict[str, np.ndarray], d1: pd.DataFrame) -> pd.DataFrame:
    """Build exact America/Chicago RTH 60-min bars starting at 08:30 CT from M1.

    Bars cover [08:30,09:30), [09:30,10:30), [10:30,11:30), [11:30,12:30), [12:30,13:20).
    This avoids UTC half-bar misalignment around the 07:45-08:30 CT grain pause.
    """
    ts = m1["ts"]
    ymd, did, hm = utc_ts_to_ct_arrays(ts)
    # Keep RTH minutes only: [830, 1325)
    sel = (hm >= 830) & (hm < 1325)
    ts_s = ts[sel]
    o_s = m1["o"][sel]
    h_s = m1["h"][sel]
    l_s = m1["l"][sel]
    c_s = m1["c"][sel]
    did_s = did[sel]
    hm_s = hm[sel]
    # Bucket minutes since 08:30 CT into 60-min bins (0..4)
    min_since_0830 = (hm_s // 100 - 8) * 60 + (hm_s % 100) - 30
    b_idx = np.clip(min_since_0830 // 60, 0, 4).astype(np.int64)
    key = did_s * 10 + b_idx
    g = pd.DataFrame({
        "key": key, "did": did_s, "b_idx": b_idx,
        "ts": ts_s, "o": o_s, "h": h_s, "l": l_s, "c": c_s,
    })
    agg = g.groupby("key", sort=True).agg(
        ct_day_id=("did", "first"),
        b_idx=("b_idx", "first"),
        open_ts=("ts", "first"),
        last_ts=("ts", "last"),
        o=("o", "first"),
        h=("h", "max"),
        l=("l", "min"),
        c=("c", "last"),
    ).reset_index(drop=True)
    agg["open_time"] = pd.to_datetime(agg["open_ts"], unit="s", utc=True)
    # Bar close_time: exact open_ts + 60m (or +50m for final bar 4)
    bar_sec = np.where(agg["b_idx"].to_numpy() == 4, 50 * 60, 60 * 60)
    agg["close_time"] = pd.to_datetime(agg["open_ts"].to_numpy() + bar_sec, unit="s", utc=True)
    agg["ct_hhmm"] = (830 + agg["b_idx"].to_numpy() * 100).astype(np.int32)
    # Wilder ATR(14) strictly causal, plus prev_atr from strictly completed prior bars
    h_a = agg["h"].to_numpy(dtype=np.float64)
    l_a = agg["l"].to_numpy(dtype=np.float64)
    c_a = agg["c"].to_numpy(dtype=np.float64)
    pc_a = np.r_[np.nan, c_a[:-1]]
    tr = np.maximum(h_a - l_a, np.maximum(np.abs(h_a - pc_a), np.abs(l_a - pc_a)))
    tr[0] = h_a[0] - l_a[0]
    atr = pd.Series(tr, dtype=np.float64).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64).copy()
    atr[: min(13, len(atr))] = np.nan
    agg["atr"] = atr
    agg["bar_rng"] = h_a - l_a
    agg["prev_atr"] = np.r_[np.nan, atr[:-1]]
    agg = v13.merge_causal_close(agg, d1, "d1_", ["c", "sma50", "atr", "atr_ma50", "bar_rng", "chop14"])
    return agg


def _make_tf_meta(df: pd.DataFrame) -> dict[str, np.ndarray]:
    ot = pd.to_datetime(df["open_time"], utc=True)
    return dict(
        open_ts=np.ascontiguousarray(df["open_ts"].to_numpy(dtype=np.int64)),
        year=np.ascontiguousarray(ot.dt.year.to_numpy(dtype=np.int32)),
    )


def _compute_macro_r6(df_h1: pd.DataFrame) -> pd.Series:
    """Shift-invariant ATR-normalized 6-bar return indexed by UTC close_time."""
    ct = pd.to_datetime(df_h1["close_time"], utc=True)
    c = pd.Series(df_h1["c"].to_numpy(dtype=np.float64), index=ct)
    a = pd.Series(df_h1["atr"].to_numpy(dtype=np.float64), index=ct)
    c = c[~c.index.duplicated(keep="last")]
    a = a[~a.index.duplicated(keep="last")]
    r6 = (c - c.shift(6)) / (a.shift(1).replace(0.0, np.nan) * np.sqrt(6.0))
    return pd.Series(_zroll(r6.to_numpy(dtype=np.float64), 120), index=r6.index)


def load_v23_frames(syms: list[str]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, np.ndarray]]]:
    """Load all required single-symbol + causal macro frames for V2.3."""
    need = list(dict.fromkeys(list(syms) + ["TUA", "EEU"]))
    raw_h1: dict[str, pd.DataFrame] = {}
    frames: dict[str, dict[str, Any]] = {}
    m1_map: dict[str, dict[str, np.ndarray]] = {}

    for s in need:
        if s not in syms and s in ("TUA", "EEU") and not (DATA_BASE / s / "H1.csv").exists():
            continue
        h1 = v1.load_tf_frame(s, "H1")
        raw_h1[s] = h1
        if s not in syms:
            continue

        m1_map[s] = load_m1_v23(s)
        d1 = v13.compute_d1_extras(v1.load_tf_frame(s, "D1"))
        h4 = v1.load_tf_frame(s, "H4")
        h4_lr2 = st.add_causal_trendlines(h4.drop(columns=[k for k in h4.columns if k.startswith("tl_")]), left=2, right=2, break_buf=0.25)

        # Add CT metadata to H1
        _, ct_did, ct_hm = utc_ts_to_ct_arrays(h1["open_ts"].to_numpy(dtype=np.int64))
        h1["ct_day_id"] = ct_did
        h1["ct_hhmm"] = ct_hm
        _, ct_cdid, ct_chm = utc_ts_to_ct_arrays(((pd.to_datetime(h1["close_time"], utc=True) - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64))
        h1["ct_close_hhmm"] = ct_chm

        # Phase 17 single-symbol PVT features (strictly causal, 100% shift-invariant)
        c = h1["c"].to_numpy(dtype=np.float64)
        h = h1["h"].to_numpy(dtype=np.float64)
        l = h1["l"].to_numpy(dtype=np.float64)
        atr = h1["atr"].to_numpy(dtype=np.float64)
        clv = h1["clv"].to_numpy(dtype=np.float64)
        vr = h1["vr"].to_numpy(dtype=np.float64)
        cs = pd.Series(c, dtype=np.float64)
        e20 = cs.ewm(span=20, adjust=False).mean().to_numpy(dtype=np.float64)
        rvol = _rvol_tod_ct(ct_hm, vr)
        f_tr = _zroll((c - e20) / np.maximum(atr, 1e-9), 120)
        f_vf = _zroll(np.nan_to_num(clv, nan=0.0) * np.log1p(np.clip(rvol, 0.0, 20.0)), 120)
        hi12 = pd.Series(h, dtype=np.float64).rolling(12, min_periods=12).max().to_numpy(dtype=np.float64)
        lo12 = pd.Series(l, dtype=np.float64).rolling(12, min_periods=12).min().to_numpy(dtype=np.float64)
        mid12 = 0.5 * (hi12 + lo12)
        f_bk = _zroll((c - mid12) / np.maximum(hi12 - lo12, atr), 120)
        h1["f_tr"] = f_tr
        h1["f_vf"] = f_vf
        h1["f_bk"] = f_bk
        h1["pvt_self"] = (0.35 / 0.85) * f_tr + (0.30 / 0.85) * f_vf + (0.20 / 0.85) * f_bk

        # Additive Zarattini bands in CT (100% back-adjustment invariant!)
        ub_ny, lb_ny = compute_zarattini_additive_bands_ct(h1, open_hm=700, end_hm=1200, lookback_days=14, min_periods=7, mult=1.0)
        ub_lo, lb_lo = compute_zarattini_additive_bands_ct(h1, open_hm=200, end_hm=900, lookback_days=14, min_periods=7, mult=1.0)
        h1["z_ny_ub_add"] = ub_ny
        h1["z_ny_lb_add"] = lb_ny
        h1["z_lon_ub_add"] = ub_lo
        h1["z_lon_lb_add"] = lb_lo

        h1_all = v13.merge_causal_close(h1, d1, "d1_", ["c", "sma20", "sma50", "sma200", "atr", "atr_ma50", "bar_rng", "chop14", "ibs", "rsi2"])
        h1_all = v13.merge_causal_close(h1_all, h4_lr2, "h4lr2_", ["c", "atr", "sma200", "tl_sup_next", "tl_res_next"])
        h4_d1 = v13.merge_causal_close(h4, d1, "a_", ["c", "sma50", "sma200", "atr", "atr_ma50", "bar_rng", "chop14"])

        # Attach D1 high-vol lookup map for crisis_mode="cond_highvol"
        d1_hv_df = pd.DataFrame({
            "close_ts": ((pd.to_datetime(d1["close_time"], utc=True) - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64),
            "is_hv": (
                np.isfinite(d1["atr"].to_numpy())
                & np.isfinite(d1["atr_ma50"].to_numpy())
                & (d1["atr"].to_numpy() > 1.5 * d1["atr_ma50"].to_numpy())
            ).astype(np.int8),
        })

        entry = dict(
            D1=d1, D1_meta=_make_tf_meta(d1),
            H4_D1=h4_d1, H4_meta=_make_tf_meta(h4_d1),
            H1_ALL=h1_all, H1_meta=_make_tf_meta(h1_all),
            d1_hv=d1_hv_df,
        )
        if s in GRAINS:
            rth_h1 = build_cbot_rth_h1_from_m1(m1_map[s], d1)
            entry["RTH_H1"] = rth_h1
            entry["RTH_H1_meta"] = _make_tf_meta(rth_h1)
        frames[s] = entry

    # Attach strictly causal Phase 17 macro factor (TUA + EEU) aligned close_time <= close_time
    if "TUA" in raw_h1 and "EEU" in raw_h1:
        z_tua = _compute_macro_r6(raw_h1["TUA"])
        z_eeu = _compute_macro_r6(raw_h1["EEU"])
        mac_df = pd.DataFrame({"tua": z_tua, "eeu": z_eeu}).sort_index().ffill().fillna(0.0)
        mac_df["macro_ts"] = mac_df["tua"] + mac_df["eeu"]
        mac_df.index.name = "m_close_time"
        mac_df = mac_df.reset_index()
        for s in syms:
            h1a = frames[s]["H1_ALL"]
            mg = pd.merge_asof(
                h1a[["close_time"]].sort_values("close_time"),
                mac_df[["m_close_time", "macro_ts"]],
                left_on="close_time",
                right_on="m_close_time",
                direction="backward",
            )
            f_mc = np.clip(mg["macro_ts"].fillna(0.0).to_numpy(dtype=np.float64) / 1.5, -3.0, 3.0)
            h1a["f_mc"] = f_mc
            h1a["pvt_macro"] = 0.35 * h1a["f_tr"].to_numpy() + 0.30 * h1a["f_vf"].to_numpy() + 0.20 * h1a["f_bk"].to_numpy() + 0.15 * f_mc

    return frames, m1_map


# ---------------------------------------------------------------------------
# Frozen V2.3 / V2.3a Module Builder
# ---------------------------------------------------------------------------
def build_v23_module(sym: str, sym_frames: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    cfg_id = str(spec["cfg_id"])
    mod = str(spec["module"])
    sub = str(spec["sub_edge"])
    lane = str(spec["lane"])
    is_dflat = 1 if lane == "Fast" else 0
    prof = get_sym_spec(sym)

    hold_bars = int(spec.get("hold_bars", 0))
    trail_mode = 0
    be_trig_r = 0.0
    trail_atr_mult = 0.0
    trail_atr_arr = None
    tp_dist = None
    exit_sig = None
    first_profit_min_hold = 0
    stagn_bars = 0
    stagn_min_r = 0.0
    early_cut_bars = 0
    early_cut_r = 0.0
    use_m1_flat = bool(is_dflat)

    # --- SLOW ANCHORS & SLOW FX ---
    if sub == "S2_TRL_B":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="a_")
        srb = df["sr_break"].to_numpy(dtype=np.int8)
        srcnt = df["sr_break_cnt"].to_numpy(dtype=np.int16)
        min_touch = int(spec.get("min_touch", 3))
        raw = np.where((srb != 0) & (srcnt >= min_touch), srb, 0).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY")
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        trail_mode = 3
        trail_atr_mult = float(spec.get("trl_m", 1.0))
        trail_atr_arr = atr
        tf_name = "H4"

    elif sub == "A_TL_H4H1_B":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w_d1 = v1.compute_weather(df, sma_col="sma200", prefix="d1_")
        hc = df["h4lr2_c"].to_numpy(dtype=np.float64)
        hatr = df["h4lr2_atr"].to_numpy(dtype=np.float64)
        hs200 = df["h4lr2_sma200"].to_numpy(dtype=np.float64)
        tsup = df["h4lr2_tl_sup_next"].to_numpy(dtype=np.float64)
        tres = df["h4lr2_tl_res_next"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        cp = df["prev_c"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        ct_hm = df["ct_hhmm"].to_numpy(dtype=np.int32)
        ha_ok = np.isfinite(hatr) & (hatr > 0.0) & np.isfinite(cp)
        b_buf = float(spec.get("b_buf", 0.25))
        up = ha_ok & np.isfinite(tres) & (cp <= tres + 0.15 * hatr) & (c > tres + b_buf * hatr) & np.isfinite(hs200) & (hc > hs200)
        dn = ha_ok & np.isfinite(tsup) & (cp >= tsup - 0.15 * hatr) & (c < tsup - b_buf * hatr) & np.isfinite(hs200) & (hc < hs200)
        sess = (ct_hm >= 100) & (ct_hm < 1400) & np.isfinite(vr) & (vr >= float(spec.get("min_vr", 1.2))) & (~w_d1["hurricane"])
        sig = np.where(sess & up & ~dn, 1, np.where(sess & dn & ~up, -1, 0)).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 1.0)) * hatr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = hatr
        tf_name = "H1"

    elif sub == "A_CTA_DON55_B":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        lb = int(spec.get("don_lb", 55))
        c = df["c"].to_numpy(dtype=np.float64)
        h = df["h"].to_numpy(dtype=np.float64)
        l = df["l"].to_numpy(dtype=np.float64)
        if lb == 55:
            dh = df["don55_hi"].to_numpy(dtype=np.float64)
            dl = df["don55_lo"].to_numpy(dtype=np.float64)
        else:
            dh = pd.Series(h).shift(1).rolling(lb, min_periods=lb).max().to_numpy(dtype=np.float64)
            dl = pd.Series(l).shift(1).rolling(lb, min_periods=lb).min().to_numpy(dtype=np.float64)
        raw = np.where(np.isfinite(dh) & (c > dh), 1, np.where(np.isfinite(dl) & (c < dl), -1, 0)).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY")
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 2.5))
        trail_atr_arr = atr
        tf_name = "D1"

    elif sub == "D_TOM_LS":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        wd_in = df["wday_in_m"].to_numpy(dtype=np.int32)
        rem_wd = df["rem_wdays"].to_numpy(dtype=np.int32)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sig = np.where(rem_wd == int(spec.get("l_rem", 5)), 1, np.where(wd_in == int(spec.get("s_in", 1)), -1, 0)).astype(np.int8)
        exit_sig = np.where(rem_wd == 0, 1, np.where(wd_in == int(spec.get("s_out", 5)), -1, 0)).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        tf_name = "D1"

    elif sub == "B_DKELT15_B":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="d1_")
        d1_c = df["d1_c"].to_numpy(dtype=np.float64)
        d1_s20 = df["d1_sma20"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        ct_hm = df["ct_hhmm"].to_numpy(dtype=np.int32)
        ct_did = df["ct_day_id"].to_numpy(dtype=np.int64)
        k_m = float(spec.get("kelt_m", 1.5))
        win = (ct_hm >= 100) & (ct_hm < 1200)
        kl = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c < d1_s20 - k_m * d1_atr) & np.isfinite(ph) & (c > ph) & np.isfinite(clv) & (clv > 0.2)
        ks = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c > d1_s20 + k_m * d1_atr) & np.isfinite(pl) & (c < pl) & np.isfinite(clv) & (clv < -0.2)
        raw = np.where(win & kl, 1, np.where(win & ks, -1, 0)).astype(np.int8)
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), ct_did)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        tp_dist = float(spec.get("tp_m", 2.5)) * d1_atr
        early_cut_bars = int(spec.get("early_cut_bars", 24))
        early_cut_r = float(spec.get("early_cut_r", -0.45))
        tf_name = "H1"

    elif sub == "C_D1_KELT_S5":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        s5 = df["sma5"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        chp = df["chop14"].to_numpy(dtype=np.float64)
        chp_thr = float(spec.get("chop_thr", 55.0))
        k_m = float(spec.get("kelt_m", 1.5))
        gate = (~w["hurricane"]) & np.isfinite(chp) & (chp > chp_thr)
        xl = gate & np.isfinite(e20) & np.isfinite(atr) & (c <= e20 - k_m * atr)
        xs = gate & np.isfinite(e20) & np.isfinite(atr) & (c >= e20 + k_m * atr)
        sig = np.where(xl & ~xs, 1, np.where(xs & ~xl, -1, 0)).astype(np.int8)
        exit_sig = np.where(np.isfinite(s5) & (c >= s5), 1, np.where(np.isfinite(s5) & (c <= s5), -1, 0)).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        first_profit_min_hold = 1
        tf_name = "D1"

    # --- FAST F1: PHASE 17 P1_PVT_SWITCH_H1 IN CT ---
    elif sub == "F1_PVT_SWITCH_H1":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        use_macro = bool(spec.get("use_macro", False))
        use_hur = bool(spec.get("use_hur", True))
        comp = df["pvt_macro" if use_macro else "pvt_self"].to_numpy(dtype=np.float64)
        d1_chp = df["d1_chop14"].to_numpy(dtype=np.float64)
        f_tr = df["f_tr"].to_numpy(dtype=np.float64)
        f_vf = df["f_vf"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        ct_chm = df["ct_close_hhmm"].to_numpy(dtype=np.int32)
        if sym in GRAINS:
            # Enter only at bar closes 09:00..12:00 CT (RTH post 08:30 open, before 12:55 flatten)
            win = (ct_chm >= 900) & (ct_chm <= 1200)
        else:
            win = (ct_chm >= 200) & (ct_chm <= 1200)
        if use_hur:
            win = win & (~w["hurricane"])
        thr = float(spec.get("pvt_thr", 1.3))
        chp_cut = float(spec.get("chop_cut", 52.0))
        chp_ok = np.isfinite(d1_chp) & (d1_chp < chp_cut) & np.isfinite(comp)
        chp_hi = np.isfinite(d1_chp) & (d1_chp >= chp_cut) & np.isfinite(f_tr) & np.isfinite(f_vf)
        s_tr = np.where(win & chp_ok & (comp > thr), 1, np.where(win & chp_ok & (comp < -thr), -1, 0)).astype(np.int8)
        s_mr = np.where(win & chp_hi & (f_tr < -1.8) & (f_vf > 0.3), 1, np.where(win & chp_hi & (f_tr > 1.8) & (f_vf < -0.3), -1, 0)).astype(np.int8)
        sig = np.where(s_tr != 0, s_tr, s_mr).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        hold_bars = int(spec.get("hold_bars", 8))
        tf_name = "H1"

    # --- FAST F2: ADDITIVE ZARATTINI NOISE-AREA BREAKOUT IN CT ---
    elif sub == "F2_ZARA_ADD_CT":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        sess = str(spec.get("session", "NY"))
        mult = float(spec.get("band_mult", 1.0))
        if abs(mult - 1.0) < 1e-9:
            ub = df["z_ny_ub_add" if sess == "NY" else "z_lon_ub_add"].to_numpy(dtype=np.float64)
            lb = df["z_ny_lb_add" if sess == "NY" else "z_lon_lb_add"].to_numpy(dtype=np.float64)
        else:
            op_hm, en_hm = (700, 1200) if sess == "NY" else (200, 900)
            ub, lb = compute_zarattini_additive_bands_ct(df, open_hm=op_hm, end_hm=en_hm, lookback_days=14, min_periods=7, mult=mult)
        ct_hm = df["ct_hhmm"].to_numpy(dtype=np.int32)
        ct_did = df["ct_day_id"].to_numpy(dtype=np.int64)
        c = df["c"].to_numpy(dtype=np.float64)
        cp = df["prev_c"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        win = (ct_hm >= 700) & (ct_hm < 1200) if sess == "NY" else (ct_hm >= 200) & (ct_hm < 900)
        up = win & np.isfinite(ub) & np.isfinite(cp) & (c > ub) & (cp <= ub)
        dn = win & np.isfinite(lb) & np.isfinite(cp) & (c < lb) & (cp >= lb)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        sig = v12._one_shot_per_dir_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), ct_did)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        hold_bars = int(spec.get("hold_bars", 8))
        stagn_bars = int(spec.get("stagn_bars", 4))
        stagn_min_r = 0.0
        tf_name = "H1"

    # --- FAST F3: CBOT RTH OPEN CONTINUATION (08:30-09:30 CT -> 12:55 CT) ---
    elif sub == "F3_CBOT_RTH_OPEN":
        df = sym_frames["RTH_H1"]
        tf_meta = sym_frames["RTH_H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        b_idx = df["b_idx"].to_numpy(dtype=np.int64)
        o = df["o"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        patr = df["prev_atr"].to_numpy(dtype=np.float64)
        k_imp = float(spec.get("k_imp", 1.0))
        ok = (b_idx == 0) & np.isfinite(patr) & (patr > 0.0)
        imp = c - o
        raw = np.where(ok & (imp >= k_imp * patr), 1, np.where(ok & (imp <= -k_imp * patr), -1, 0)).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY")
        sl_dist = float(spec.get("sl_m", 1.5)) * patr
        hold_bars = int(spec.get("hold_bars", 4))
        tf_name = "RTH_H1"

    else:
        raise ValueError(f"Unsupported V2.3 sub_edge: {sub}")

    return dict(
        cfg_id=cfg_id, sym=sym, label=prof["label"], sector=prof["sector"],
        module=mod, sub_edge=sub, lane=lane, tf_name=tf_name,
        is_dflat_cfg=is_dflat, use_m1_flat=use_m1_flat,
        tf_meta=tf_meta, sig=sig, exit_sig=exit_sig,
        sl_dist=sl_dist, tp_dist=tp_dist, trail_atr_arr=trail_atr_arr,
        sim_kw=dict(
            hold_bars=hold_bars, trail_mode=trail_mode, be_trig_r=be_trig_r,
            be_buf_ticks=1.0, trail_atr_mult=trail_atr_mult, min_move_ticks=1.0,
            warmup_bars=1, dir_mode=0, first_profit_min_hold=first_profit_min_hold,
            stagn_bars=stagn_bars, stagn_min_r=stagn_min_r,
            early_cut_bars=early_cut_bars, early_cut_r=early_cut_r,
            fri_flatten_hm=0, max_spread_ticks=float(prof["max_spread_ticks"]),
        ),
    )


def run_v23_sim(
    built: dict[str, Any],
    m1: dict[str, np.ndarray],
    start_ts: int,
    end_ts: int,
    start_bal: float = 15000.0,
    slip_ticks: float = 0.0,
    return_trades: bool = False,
    cap_mode: int = 0,  # 0=none (solo 1 fixed contract), 1=dynamic_eq
    risk_pct: float = 5.0,
) -> dict[str, Any]:
    sym = built["sym"]
    prof = get_sym_spec(sym)
    is_df = int(built["is_dflat_cfg"])
    mg_1 = float(prof["day_mg"] if is_df else prof["ovn_mg"])
    kw = built["sim_kw"]

    n_tf = len(built["tf_meta"]["open_ts"])
    tf_ts = np.ascontiguousarray(built["tf_meta"]["open_ts"], dtype=np.int64)
    tf_yr = np.ascontiguousarray(built["tf_meta"]["year"], dtype=np.int32)
    sig_c = np.ascontiguousarray(built["sig"], dtype=np.int8)
    ex_c = np.ascontiguousarray(built["exit_sig"], dtype=np.int8) if built["exit_sig"] is not None else None
    m1_flat_c = m1["m1_flat_ct"] if built["use_m1_flat"] else None
    sl_c = np.ascontiguousarray(built["sl_dist"], dtype=np.float64)
    tp_c = np.ascontiguousarray(built["tp_dist"], dtype=np.float64) if built["tp_dist"] is not None else None
    tr_c = np.ascontiguousarray(built["trail_atr_arr"], dtype=np.float64) if built["trail_atr_arr"] is not None else None

    P = mp.SimParams(
        dpp=float(prof["dpp_eff"]),
        point=float(prof["point"]),
        tick_size=float(prof["tick_size"]),
        margin=mg_1,
        start_bal=float(start_bal),
        rt_fee=float(prof["fee"]),
        risk_pct=float(risk_pct),
        cap_mode=int(cap_mode),
        hold_bars=int(kw["hold_bars"]),
        warmup_bars=int(kw["warmup_bars"]),
        max_spread_ticks=float(kw["max_spread_ticks"]),
        trail_mode=int(kw["trail_mode"]),
        be_trig_r=float(kw["be_trig_r"]),
        be_buf_ticks=float(kw["be_buf_ticks"]),
        trail_atr_mult=float(kw["trail_atr_mult"]),
        min_move_ticks=float(kw["min_move_ticks"]),
        dir_mode=int(kw["dir_mode"]),
        first_profit_min_hold=int(kw["first_profit_min_hold"]),
        start_ts=int(start_ts),
        end_ts=int(end_ts),
        record_trades=1 if return_trades else 0,
        max_trades_out=25000 if return_trades else 0,
        slip_stop_ticks=float(slip_ticks),
        stagn_bars=int(kw["stagn_bars"]),
        stagn_min_r=float(kw["stagn_min_r"]),
        fri_flatten_hm=0,
        limit_pb_sl_frac=0.0,
        limit_exp_min=0,
        partial_tp_r=0.0,
        partial_frac=0.0,
        partial_be=0,
        step_trig_r=0.0,
        step_sl_r=0.0,
        early_cut_bars=int(kw["early_cut_bars"]),
        early_cut_r=float(kw["early_cut_r"]),
        decay_start_bars=0,
        decay_step_r=0.0,
        r_trail_trig_r=0.0,
        r_trail_dist_r=0.0,
    )
    out = mp.SimResult()
    cap_out = 25000 if return_trades else 1
    tr_ets = np.empty(cap_out, dtype=np.int64)
    tr_xts = np.empty(cap_out, dtype=np.int64)
    tr_epx = np.empty(cap_out, dtype=np.float64)
    tr_xpx = np.empty(cap_out, dtype=np.float64)
    tr_sli = np.empty(cap_out, dtype=np.float64)
    tr_pnl = np.empty(cap_out, dtype=np.float64)
    tr_dir = np.empty(cap_out, dtype=np.int8)
    tr_rsn = np.empty(cap_out, dtype=np.int8)

    _LIB.run_sim_mt5(
        n_tf,
        tf_ts.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tf_yr.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        sig_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
        ex_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if ex_c is not None else ctypes.POINTER(ctypes.c_int8)(),
        m1_flat_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if m1_flat_c is not None else ctypes.POINTER(ctypes.c_int8)(),
        sl_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tp_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if tp_c is not None else ctypes.POINTER(ctypes.c_double)(),
        tr_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if tr_c is not None else ctypes.POINTER(ctypes.c_double)(),
        len(m1["ts"]),
        m1["ts"].ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        m1["o"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["h"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["l"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["c"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["sp_clean"].ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        ctypes.byref(P),
        ctypes.byref(out),
        tr_ets.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tr_xts.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tr_epx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_xpx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_sli.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_pnl.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_dir.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
        tr_rsn.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
    )
    assert out.max_math_err < 1e-6, f"Math err {out.max_math_err}"
    res: dict[str, Any] = dict(
        trades=int(out.trades), wins=int(out.wins), tr_h1=int(out.tr_h1), tr_h2=int(out.tr_h2),
        net_af=float(out.net_af), pf_full=_pf(out.gp_af, out.gl_af),
        net_h1=float(out.net_h1), pf_h1=_pf(out.gp_h1, out.gl_h1),
        net_h2=float(out.net_h2), pf_h2=_pf(out.gp_h2, out.gl_h2),
        pf_22_25=_pf(out.gp_22_25, out.gl_22_25),
        eq_dd_usd=float(out.eq_dd_usd), eq_dd_pct=float(out.eq_dd_pct), min_eq=float(out.min_eq),
        skips_size=int(out.skips_size), skips_spread=int(out.skips_spread), skips_brk=int(out.skips_brk),
        exits_sl=int(out.exits_sl), exits_tp=int(out.exits_tp), exits_time=int(out.exits_time),
        exits_be=int(out.exits_be), exits_trail=int(out.exits_trail), exits_sig=int(out.exits_sig),
        stopout=int(out.stopout), dpp_eff=float(prof["dpp_eff"]), margin_eff=mg_1,
    )
    if return_trades:
        n_tr = min(int(out.trades), cap_out)
        tlog = []
        for j in range(n_tr):
            tlog.append(dict(
                entry_ts=int(tr_ets[j]), exit_ts=int(tr_xts[j]),
                entry_px=float(tr_epx[j]), exit_px=float(tr_xpx[j]),
                sl_init=float(tr_sli[j]), pnl_af=float(tr_pnl[j]),
                dir=int(tr_dir[j]), reason=int(tr_rsn[j]),
                symbol=sym, label=prof["label"], sector=prof["sector"],
                cfg_id=built["cfg_id"], module=built["module"], sub_edge=built["sub_edge"],
                lane=built["lane"], is_dflat_cfg=is_df,
                ovn_mg=float(prof["ovn_mg"]), day_mg=float(prof["day_mg"]),
                dpp_eff=float(prof["dpp_eff"]), rt_fee=float(prof["fee"]),
                tick_val_eff=float(prof["tick_val_eff"]),
            ))
        res["trades_log"] = tlog
    return res


# ---------------------------------------------------------------------------
# Block 6 — Locked V2.3 / V2.3a AccountBrain (3-Zone Sizing + All Caps/Brakes)
# ---------------------------------------------------------------------------
def _is_high_vol_at(ts_val: int, sym: str, d1_hv_map: dict[str, tuple[np.ndarray, np.ndarray]]) -> bool:
    if sym not in d1_hv_map:
        return False
    cts, flags = d1_hv_map[sym]
    idx = int(np.searchsorted(cts, ts_val, side="right")) - 1
    return bool(idx >= 0 and flags[idx] != 0)


def sim_shared_m1_mtm_v23(
    trades: list[dict],
    m1_map: dict[str, dict[str, np.ndarray]],
    start_bal: float,
    span_yrs: float,
    d1_hv_map: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
    crisis_mode: str = "none",
) -> dict[str, Any]:
    """Hourly worst-case M1 MTM equity & margin stopout check for V2.3 symbols.

    Supports M6E/M6A/ZLE/ZWA/ZME/MGC without modifying mt5_parity_engine.py,
    and elevates margin dynamically during holding when crisis_mode=='cond_highvol'.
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
    # Check max concurrent open positions per symbol (AMP netting check)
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
        m1 = m1_map[sym]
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

    max_dd_usd = float(np.max(dd_usd_arr))
    max_dd_pct = float(np.max(dd_pct_arr))
    min_eq = float(np.min(worst_eq))
    max_open = int(np.max(open_pos))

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
        max_dd_usd=max_dd_usd,
        max_dd_pct=max_dd_pct,
        min_eq=min_eq,
        max_open=max_open,
        peak_mg_pct=peak_mg_pct,
        stopout=stopout,
        surv=int(stopout == 0),
        max_concurrent_same_sym=max_same,
        daily_pnl=daily_pnl,
    )


def sim_v2_3_account_brain(
    trades: list[dict],
    m1_map: dict[str, dict[str, np.ndarray]],
    start_bal: float,
    span_yrs: float,
    h1_med_stop_map: dict[tuple[str, str], float] | None = None,
    d1_hv_map: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
    target_risk_pct: float = 1.75,
    slow_stop_cap_pct: float = 5.0,
    fast_stop_cap_pct: float = 3.0,
    zone2_floor_pct: float = 2.0,
    max_margin_pct: float = 50.0,
    max_open_risk_pct: float = 10.0,
    max_fx_same_dir_risk_pct: float = 4.0,
    max_ag_open_risk_pct: float = 3.5,
    max_ag_open_trades: int = 1,
    max_per_sym: int = 1,
    soft_dd_pct: float = 8.0,
    soft_reset_pct: float = 4.0,
    hard_daily_pct: float = 5.0,
    emergency_kill_pct: float = 25.0,
    crisis_mode: str = "none",  # "none" | "cond_highvol" | "full_10y"
    return_accepted: bool = False,
) -> dict[str, Any]:
    """Exact Section 13.3 + 13.5 Block 6 AccountBrain."""
    h1_med_stop_map = h1_med_stop_map or {}
    d1_hv_map = d1_hv_map or {}

    # Priority tie-break: D_TOM_LS (priority 0) > A_CTA_DON55_B (1) > other Slow (2) > Fast (3)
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

    active: list[dict] = []
    accepted: list[dict] = []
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
        mod_rank = int(t.get("mod_rank", 1))
        d_dir = int(t["dir"])

        # -8% Soft Brake pauses Fast Lane & secondary sleeves (mod_rank > 1 / non-primary)
        if brake_on and (is_df_cfg or mod_rank > 1):
            _bump("soft_brake_pause")
            continue

        if sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            _bump("per_sym")
            continue

        # Ag / Soy-Complex max open trades guard
        if sym in GRAINS and max_ag_open_trades > 0:
            if sum(1 for a in active if a["symbol"] in GRAINS) >= max_ag_open_trades:
                _bump("ag_max_open")
                continue

        use_df = is_df_cfg and is_trade_same_day_flat_ct(t)
        try:
            prof = get_sym_spec(sym)
        except KeyError:
            prof = V23_BASE_PROFILES[sym]
        mg_1 = float(prof["day_mg"] if use_df else prof["ovn_mg"])
        if use_df and realized_eq > 100000.0:
            mg_1 *= 2.0
        mg_1 *= _mg_mult(sym, use_df, ets)

        risk_1 = abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"])
        stop_cap_usd = realized_eq * ((fast_stop_cap_pct if is_df_cfg else slow_stop_cap_pct) / 100.0)
        if risk_1 > stop_cap_usd + 1e-9:
            _bump("single_risk_cap")
            continue

        # 3-Zone Volatility Sizing (frozen target_risk_pct = 1.75%)
        if risk_1 > realized_eq * (zone2_floor_pct / 100.0):
            qty = 1  # Zone 2: single-contract band
        else:
            h1_med_sl = float(h1_med_stop_map.get((sym, str(t["cfg_id"])), risk_1))
            risk_floor_usd = max(0.005 * realized_eq, 0.5 * h1_med_sl)
            qty = max(1, int(np.floor((realized_eq * (target_risk_pct / 100.0)) / max(risk_1, risk_floor_usd, 1e-9))))

        # Soft Brake caps remaining active sleeves to qty = 1 until -4% recovery
        if brake_on:
            qty = 1

        # Pure-Micro 10y compounding ceilings (V2.3a)
        if sym in MICRO_CAPS:
            qty = min(qty, MICRO_CAPS[sym])

        # Total margin cap (50%)
        used_mg = sum(a["mg_scaled"] for a in active)
        if max_margin_pct > 0.0 and mg_1 > 0.0:
            max_q_mg = int(np.floor(max(0.0, realized_eq * (max_margin_pct / 100.0) - used_mg) / mg_1))
            qty = min(qty, max_q_mg)
            if qty < 1:
                _bump("margin_cap")
                continue

        # Combined open risk cap (10%)
        open_rk = sum(a["risk_scaled"] for a in active)
        if max_open_risk_pct > 0.0 and risk_1 > 0.0:
            max_q_rk = int(np.floor(max(0.0, realized_eq * (max_open_risk_pct / 100.0) - open_rk) / risk_1))
            qty = min(qty, max_q_rk)
            if qty < 1:
                _bump("open_risk_cap")
                continue

        # Same-direction USD FX open-risk cap (<= 4.0% across XXX/USD micros)
        if sym in USD_FX and max_fx_same_dir_risk_pct > 0.0 and risk_1 > 0.0:
            fx_same_rk = sum(a["risk_scaled"] for a in active if a["symbol"] in USD_FX and a["dir"] == d_dir)
            max_q_fx = int(np.floor(max(0.0, realized_eq * (max_fx_same_dir_risk_pct / 100.0) - fx_same_rk) / risk_1))
            qty = min(qty, max_q_fx)
            if qty < 1:
                _bump("fx_same_dir_cap")
                continue

        # Ag / Soy-Complex open-risk cap (<= 3.5%)
        if sym in GRAINS and max_ag_open_risk_pct > 0.0 and risk_1 > 0.0:
            ag_rk = sum(a["risk_scaled"] for a in active if a["symbol"] in GRAINS)
            max_q_ag = int(np.floor(max(0.0, realized_eq * (max_ag_open_risk_pct / 100.0) - ag_rk) / risk_1))
            qty = min(qty, max_q_ag)
            if qty < 1:
                _bump("ag_risk_cap")
                continue

        tc = dict(t)
        tc["pnl_af"] = float(t["pnl_af"]) * qty
        tc["rt_fee"] = float(t["rt_fee"]) * qty
        tc["dpp_eff"] = float(t["dpp_eff"]) * qty
        tc["margin_eff"] = mg_1 * qty
        tc["qty"] = qty
        tc["is_dflat"] = int(use_df)
        tc["risk_usd"] = risk_1 * qty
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

    # M1 MTM equity & margin stopout check (also checking crisis margin hike during holding)
    r = sim_shared_m1_mtm_v23(accepted, m1_map, start_bal, span_yrs, d1_hv_map=d1_hv_map, crisis_mode=crisis_mode)
    assert r["max_concurrent_same_sym"] <= max_per_sym, (
        f"AMP NETTING VIOLATION: {r['max_concurrent_same_sym']} > {max_per_sym}"
    )

    # Compute exact long/short counts & PnL
    n_long = sum(1 for t in accepted if int(t["dir"]) == 1)
    n_short = sum(1 for t in accepted if int(t["dir"]) == -1)
    r.update(
        skipped=sum(skip_counts.values()), skip_counts=skip_counts,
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
    print("Running v2_3_6block_engine selftest...", flush=True)
    # 1) Verify libv23parity.so matches libmt5parity.so bit-for-bit when m1_flat_arr=None
    ts_m1 = np.arange(v1._ts_utc("2024-01-02"), v1._ts_utc("2024-01-05"), 60, dtype=np.int64)
    n = len(ts_m1)
    wave = 1000.0 + 5.0 * np.sin(np.linspace(0, 20, n))
    m1_syn = dict(
        ts=ts_m1, o=wave, h=wave + 0.5, l=wave - 0.5, c=wave + 0.1,
        sp_clean=np.ones(n, dtype=np.int32),
        m1_flat_ct=build_ct_m1_flatten_mask("ZSE", ts_m1),
    )
    tf_ts = ts_m1[::60]
    tf_yr = np.full(len(tf_ts), 2024, dtype=np.int32)
    sig = np.zeros(len(tf_ts), dtype=np.int8)
    sig[14] = 1  # ~14:00 UTC = 08:00 CST (blocked on grain pause/pre-open)
    sig[15] = 1  # 15:00 UTC = 09:00 CST -> enters 09:00 CST, must flatten 12:55 CST (18:55 UTC)!
    sl = np.full(len(tf_ts), 20.0, dtype=np.float64)
    built_g = dict(
        cfg_id="TEST_G", sym="ZSE", label="ZS", sector="Grains",
        module="F3", sub_edge="F3_CBOT_RTH_OPEN", lane="Fast", tf_name="H1",
        is_dflat_cfg=1, use_m1_flat=True,
        tf_meta=dict(open_ts=tf_ts, year=tf_yr),
        sig=sig, exit_sig=None, sl_dist=sl, tp_dist=None, trail_atr_arr=None,
        sim_kw=dict(hold_bars=8, trail_mode=0, be_trig_r=0.0, be_buf_ticks=1.0,
                    trail_atr_mult=0.0, min_move_ticks=1.0, warmup_bars=1, dir_mode=0,
                    first_profit_min_hold=0, stagn_bars=0, stagn_min_r=0.0,
                    early_cut_bars=0, early_cut_r=0.0, fri_flatten_hm=0, max_spread_ticks=4.0),
    )
    rg = run_v23_sim(built_g, m1_syn, int(ts_m1[0]), int(ts_m1[-1]), 15000.0, 0.0, return_trades=True)
    assert rg["trades"] == 1, f"Expected 1 grain trade, got {rg}"
    t0 = rg["trades_log"][0]
    xd = pd.Timestamp(t0["exit_ts"], unit="s", tz="UTC").tz_convert(CT_TZ)
    assert (xd.hour, xd.minute) == (12, 55), f"Expected 12:55 CST flatten, got {xd}"
    assert is_trade_same_day_flat_ct(t0), "is_trade_same_day_flat_ct failed on 12:55 CST!"

    # Test summer CDT (2024-07-02): 12:55 CDT = 17:55 UTC
    ts_sum = np.arange(v1._ts_utc("2024-07-02"), v1._ts_utc("2024-07-04"), 60, dtype=np.int64)
    ws = 1000.0 + 5.0 * np.sin(np.linspace(0, 20, len(ts_sum)))
    m1_sum = dict(ts=ts_sum, o=ws, h=ws + 0.5, l=ws - 0.5, c=ws + 0.1,
                  sp_clean=np.ones(len(ts_sum), dtype=np.int32),
                  m1_flat_ct=build_ct_m1_flatten_mask("ZSE", ts_sum))
    tf_s = ts_sum[::60]
    ss = np.zeros(len(tf_s), dtype=np.int8)
    ss[14] = 1  # 14:00 UTC = 09:00 CDT
    built_g2 = dict(built_g, tf_meta=dict(open_ts=tf_s, year=np.full(len(tf_s), 2024, dtype=np.int32)), sig=ss, sl_dist=np.full(len(tf_s), 20.0))
    rs = run_v23_sim(built_g2, m1_sum, int(ts_sum[0]), int(ts_sum[-1]), 15000.0, 0.0, return_trades=True)
    xds = pd.Timestamp(rs["trades_log"][0]["exit_ts"], unit="s", tz="UTC").tz_convert(CT_TZ)
    assert (xds.hour, xds.minute) == (12, 55), f"Expected 12:55 CDT flatten, got {xds}"

    # Test Black Friday early close (2024-11-29): 11:55 CST
    ts_bf = np.arange(v1._ts_utc("2024-11-29"), v1._ts_utc("2024-11-30"), 60, dtype=np.int64)
    wb = 1000.0 + np.zeros(len(ts_bf))
    m1_bf = dict(ts=ts_bf, o=wb, h=wb + 0.5, l=wb - 0.5, c=wb,
                 sp_clean=np.ones(len(ts_bf), dtype=np.int32),
                 m1_flat_ct=build_ct_m1_flatten_mask("ZSE", ts_bf))
    tf_b = ts_bf[::60]
    sb = np.zeros(len(tf_b), dtype=np.int8)
    sb[15] = 1  # 15:00 UTC = 09:00 CST -> must flatten 11:55 CST!
    built_g3 = dict(built_g, tf_meta=dict(open_ts=tf_b, year=np.full(len(tf_b), 2024, dtype=np.int32)), sig=sb, sl_dist=np.full(len(tf_b), 20.0))
    rb = run_v23_sim(built_g3, m1_bf, int(ts_bf[0]), int(ts_bf[-1]), 15000.0, 0.0, return_trades=True)
    xdb = pd.Timestamp(rb["trades_log"][0]["exit_ts"], unit="s", tz="UTC").tz_convert(CT_TZ)
    assert (xdb.hour, xdb.minute) == (11, 55), f"Expected 11:55 CST early close, got {xdb}"
    print("  [OK] M1-exact America/Chicago CST/CDT & Black Friday early-close flatten PASS")

    # 2) Prefix-invariance & +1000.0 back-adjustment shift-invariance on real GCE/TUA/ZSE frames
    real_syms = [s for s in ("GCE", "TUA", "ZSE") if (DATA_BASE / s / "H1.csv").exists()]
    if real_syms:
        frames, _ = load_v23_frames(real_syms)
        h1 = frames["GCE"]["H1_ALL"]
        cut = min(2500, len(h1) - 10)
        h1_sub = h1.iloc[:cut][["open_time", "close_time", "open_ts", "ct_day_id", "ct_hhmm", "o", "h", "l", "c", "vr", "clv", "atr"]].copy().reset_index(drop=True)
        ub_p, lb_p = compute_zarattini_additive_bands_ct(h1_sub, open_hm=700, end_hm=1200, lookback_days=14, min_periods=7, mult=1.0)
        assert np.allclose(h1["z_ny_ub_add"].to_numpy()[:cut], ub_p, equal_nan=True), "Zarattini additive UB prefix fail"
        assert np.allclose(h1["z_ny_lb_add"].to_numpy()[:cut], lb_p, equal_nan=True), "Zarattini additive LB prefix fail"
        # +1000 shift invariance check
        h1_sh = h1_sub.copy()
        for col in ("o", "h", "l", "c"):
            h1_sh[col] = h1_sh[col] + 1000.0
        ub_sh, lb_sh = compute_zarattini_additive_bands_ct(h1_sh, open_hm=700, end_hm=1200, lookback_days=14, min_periods=7, mult=1.0)
        assert np.allclose(ub_sh - 1000.0, ub_p, equal_nan=True, atol=1e-9), "Zarattini additive UB shift-invariance FAIL!"
        assert np.allclose(lb_sh - 1000.0, lb_p, equal_nan=True, atol=1e-9), "Zarattini additive LB shift-invariance FAIL!"
        # +1000.0 shift invariance across all V2.3 modules (signals + SL/TP distances)
        price_toks = (
            "o", "h", "l", "c", "prev_o", "prev_h", "prev_l", "prev_c",
            "ema20", "prev_ema20", "sma5", "sma20", "sma50", "sma200",
            "don20_hi", "don20_lo", "don55_hi", "don55_lo",
            "tl_sup_next", "tl_res_next", "z_ny_ub_add", "z_ny_lb_add", "z_lon_ub_add", "z_lon_lb_add",
        )
        sf_z = frames["ZSE"]
        sf_z_sh = {}
        for k, v in sf_z.items():
            if isinstance(v, pd.DataFrame):
                dv = v.copy()
                for col in dv.columns:
                    if col in price_toks or any(col.endswith("_" + tk) for tk in price_toks):
                        if np.issubdtype(dv[col].dtype, np.floating):
                            dv[col] = dv[col] + 1000.0
                sf_z_sh[k] = dv
            else:
                sf_z_sh[k] = v
        mod_specs = [
            dict(cfg_id="T_S2", module="A", sub_edge="S2_TRL_B", lane="Slow"),
            dict(cfg_id="T_DON", module="A", sub_edge="A_CTA_DON55_B", lane="Slow"),
            dict(cfg_id="T_DK", module="B", sub_edge="B_DKELT15_B", lane="Slow"),
            dict(cfg_id="T_CS5", module="C", sub_edge="C_D1_KELT_S5", lane="Slow"),
            dict(cfg_id="T_F1S", module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=False, use_hur=True),
            dict(cfg_id="T_F1M", module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=True, use_hur=True),
            dict(cfg_id="T_F2", module="F2", sub_edge="F2_ZARA_ADD_CT", lane="Fast", session="NY", band_mult=1.0),
            dict(cfg_id="T_F3", module="F3", sub_edge="F3_CBOT_RTH_OPEN", lane="Fast", k_imp=1.0),
        ]
        for ms in mod_specs:
            b0 = build_v23_module("ZSE", sf_z, ms)
            b1 = build_v23_module("ZSE", sf_z_sh, ms)
            assert np.array_equal(b0["sig"], b1["sig"]), f"Shift-inv sig FAIL on {ms['sub_edge']}"
            assert np.allclose(b0["sl_dist"], b1["sl_dist"], equal_nan=True, atol=1e-9), f"Shift-inv sl FAIL on {ms['sub_edge']}"
            if b0["tp_dist"] is not None:
                assert np.allclose(b0["tp_dist"], b1["tp_dist"], equal_nan=True, atol=1e-9), f"Shift-inv tp FAIL on {ms['sub_edge']}"
        print(f"  [OK] Prefix-invariance & +1000.0 OHLC shift-invariance PASS across all 7 V2.3 modules (cut={cut})")

    # 3) Synthetic Block 6 checks: 3-Zone sizing, caps, ZT priority, Soft/Daily/Emergency brakes
    bt = v1._ts_utc("2023-01-03")
    mts = np.arange(bt, bt + 10 * 86400, 60, dtype=np.int64)
    fl = np.full(len(mts), 100.0, dtype=np.float64)
    sp = np.ones(len(mts), dtype=np.int32)
    m_s = {s: dict(ts=mts, o=fl, h=fl + 0.01, l=fl - 0.01, c=fl, sp_clean=sp) for s in ("M6E", "M6A", "ZSE", "ZLE", "TUA")}

    def _mk(sym, d_off, sl_usd, pnl, dir_v=1, is_df=0, sub="S2_TRL_B", rk=1):
        ets = bt + d_off * 86400 + 15 * 3600
        return dict(
            symbol=sym, sector=V23_BASE_PROFILES[sym]["sector"], cfg_id=f"{sym}_{sub}",
            sub_edge=sub, mod_rank=rk, entry_ts=ets, exit_ts=ets + 3600,
            entry_px=100.0, exit_px=100.0, sl_init=100.0 - sl_usd, dpp_eff=1.0,
            rt_fee=0.0, pnl_af=pnl, dir=dir_v, is_dflat_cfg=is_df,
        )

    # 3-Zone check on $15k: target=1.75% ($262.50), Slow cap=5% ($750), Fast cap=3% ($450)
    z_tr = [
        _mk("TUA", 0, 800.0, 100.0, is_df=0),  # > $750 -> SKIP
        _mk("TUA", 1, 500.0, 100.0, is_df=0),  # Zone 2 ($300 < $500 <= $750) -> qty=1
        _mk("M6E", 2, 10.0, 10.0, is_df=0),    # Zone 3 w/ floor=max($75, 0.5*10) -> floor(262.5/75)=3!
        _mk("ZSE", 3, 500.0, 100.0, is_df=1),  # Fast > $450 -> SKIP
    ]
    rz = sim_v2_3_account_brain(z_tr, m_s, 15000.0, 1.0, h1_med_stop_map={("M6E", "M6E_S2_TRL_B"): 10.0}, return_accepted=True)
    assert [a["qty"] for a in rz["accepted"]] == [1, 3], f"3-Zone fail: {rz['accepted']} {rz['skip_counts']}"
    assert rz["skip_counts"].get("single_risk_cap") == 2, f"Cap skip fail: {rz['skip_counts']}"

    # USD FX same-dir <=4% ($600) + Ag max 1 open + ZT priority D_TOM_LS > A_CTA_DON55_B
    c_tr = [
        _mk("TUA", 0, 200.0, 50.0, sub="A_CTA_DON55_B", rk=1),
        _mk("TUA", 0, 200.0, 80.0, sub="D_TOM_LS", rk=2),       # MUST beat A_CTA_DON55_B!
        _mk("M6E", 1, 450.0, 20.0, dir_v=1),                    # FX L $450 (qty=1)
        _mk("M6A", 1, 450.0, 20.0, dir_v=1),                    # Same-dir FX $900 > $600 -> SKIP!
        _mk("ZSE", 2, 200.0, 10.0, is_df=1),                    # Ag 1
        _mk("ZLE", 2, 200.0, 10.0, is_df=1),                    # Ag 2 concurrent -> SKIP!
    ]
    rc = sim_v2_3_account_brain(c_tr, m_s, 15000.0, 1.0, return_accepted=True)
    acc_ids = [a["cfg_id"] for a in rc["accepted"]]
    assert "TUA_D_TOM_LS" in acc_ids and "TUA_A_CTA_DON55_B" not in acc_ids, f"ZT prio fail: {acc_ids}"
    assert len([x for x in acc_ids if x in ("M6A_S2_TRL_B", "M6E_S2_TRL_B")]) == 1 and rc["skip_counts"].get("fx_same_dir_cap") == 1, f"FX cap fail: {rc['skip_counts']}"
    assert len([x for x in acc_ids if x in ("ZSE_S2_TRL_B", "ZLE_S2_TRL_B")]) == 1 and rc["skip_counts"].get("ag_max_open") == 1, f"Ag cap fail: {rc['skip_counts']}"

    # Soft Brake (-8% = -$1,200) pauses Fast + caps active to qty=1, Daily Kill (-5% = -$750), Emergency (-25%)
    b_tr = [
        _mk("TUA", 0, 200.0, -900.0, is_df=0, rk=1),   # -6% -> Daily Kill on day 0
        dict(_mk("M6E", 0, 100.0, 50.0, is_df=0, rk=1), entry_ts=bt + 17 * 3600, exit_ts=bt + 18 * 3600),  # blocked by Daily Kill
        _mk("TUA", 1, 200.0, -400.0, is_df=0, rk=1),   # cum -$1300 (-8.67%) -> Soft Brake ON
        _mk("ZSE", 2, 100.0, 50.0, is_df=1, rk=1),     # Fast paused by Soft Brake
        _mk("M6E", 2, 20.0, 10.0, is_df=0, rk=1),      # Active Slow capped to qty=1!
        _mk("TUA", 3, 200.0, -2600.0, is_df=0, rk=1),  # cum -$3890 (-25.9%) -> Emergency Kill!
        _mk("TUA", 4, 200.0, 500.0, is_df=0, rk=1),    # blocked by Emergency Kill
    ]
    rb2 = sim_v2_3_account_brain(b_tr, m_s, 15000.0, 1.0, return_accepted=True)
    assert rb2["daily_kill_trips"] >= 1 and rb2["soft_brake_trips"] == 1 and rb2["emerg_kill_trips"] == 1, f"Brake fail: {rb2}"
    assert rb2["skip_counts"].get("daily_kill") == 1 and rb2["skip_counts"].get("soft_brake_pause") == 1 and rb2["skip_counts"].get("emergency_kill") == 1, f"Skip fail: {rb2['skip_counts']}"
    assert [a["qty"] for a in rb2["accepted"] if a["symbol"] == "M6E"] == [1], f"Soft brake qty=1 fail: {rb2['accepted']}"
    print("  [OK] Block 6 AccountBrain (3-Zone, caps, ZT priority, Soft/Daily/Emergency brakes) PASS")
    print("V2.3 SELFTEST OK!")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
