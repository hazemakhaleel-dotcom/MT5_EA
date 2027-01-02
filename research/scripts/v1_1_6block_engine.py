#!/usr/bin/env python3
"""SHATrade V1.1 6-Block Blueprint Engine (Option 1 Upgrade — Same Architecture).

Preserves the exact 6-Block architecture and AMP netting / margin-honesty invariants
from v1_6block_engine.py while upgrading:
  - Block 2: Per-module Weather filters (TREND_CHOP52, TREND_DIR_ONLY, CHOP_BOX55, BYPASS_CALENDAR)
             with Hurricane Guard ALWAYS ON for every trade.
  - Block 3: Proven single-symbol edges mapped cleanly into Modules A, B, C, D
             (S/R, TL, Donchian, Zarattini Noise-Area, Session BO, single-symbol P-V-T switch,
              Keltner/IBS snapbacks, RSI2/Kelt/IBS/P-V-T chop fades, TOM & FX clock flows).
  - Block 4: Clean Market orders (MKT) by default (no pullback-limit overfitting).
  - Block 5: Volatility-honest dynamic_eq stop budget (5%–6% equity) instead of rigid $200–$400.
  - Block 6: Progressive Milestone Step-Up (OPT2_MS_PROG) & Risk-Parity + Soft Brake
             (OPT3_RP20_SB / OPT3_RP25_SB), plus configurable Hard Kill reset mode.
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import v1_6block_engine as v1

# Re-export canonical constants & helpers
V1_SYMBOLS = v1.V1_SYMBOLS
GRAINS = v1.GRAINS
SYMBOL_PROFILES = v1.SYMBOL_PROFILES
MAX_SPREAD_TICKS = v1.MAX_SPREAD_TICKS
YEARS_ALL = v1.YEARS_ALL
YEARS_FULL = v1.YEARS_FULL
YEARS_H1_FULL = v1.YEARS_H1_FULL
YEARS_H2_FULL = v1.YEARS_H2_FULL
EPOCH_UTC = v1.EPOCH_UTC
Y_BOUNDS = v1.Y_BOUNDS
FULL_START = v1.FULL_START
H2_START = v1.H2_START
Y26_START = v1.Y26_START
FULL_END = v1.FULL_END
W_SUNNY_UP = v1.W_SUNNY_UP
W_STORMY_DOWN = v1.W_STORMY_DOWN
W_CALM_BOX = v1.W_CALM_BOX
W_HURRICANE = v1.W_HURRICANE
ts_to_iso_date = v1.ts_to_iso_date
is_trade_same_day_flat = v1.is_trade_same_day_flat
calc_daily_flat_pct = v1.calc_daily_flat_pct
sim_shared_m1_mtm = v1.sim_shared_m1_mtm
max_concurrent_per_symbol = v1.max_concurrent_per_symbol
_pf = v1._pf


# ---------------------------------------------------------------------------
# Strictly Causal Single-Symbol Indicators (V1.1 Enrichment)
# ---------------------------------------------------------------------------
def _zroll(arr: np.ndarray, win: int = 120) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    mu = s.rolling(win, min_periods=win).mean().to_numpy(dtype=np.float64)
    sd = s.rolling(win, min_periods=win).std(ddof=0).to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(np.isfinite(arr) & np.isfinite(mu) & np.isfinite(sd) & (sd > 1e-12), (arr - mu) / sd, np.nan)
    return z


def compute_zarattini_bands(
    df: pd.DataFrame,
    open_hm: int = 1200,
    end_hm: int = 1500,
    lookback_days: int = 14,
    mult: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal shift-invariant Zarattini dynamic noise-area bands.

    At each bar t in [open_hm, end_hm], uses mean(|close_hm - sess_open|) over
    the strictly prior `lookback_days` completed UTC days for that same hour `hhmm`.
    """
    day_id = df["day_id"].to_numpy(dtype=np.int64)
    hhmm = df["hhmm"].to_numpy(dtype=np.int32)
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
            # Flush strictly completed previous day into rolling history
            if cur_d != -10**18:
                for hm_k, mv in pending_today.items():
                    if hm_k not in hist:
                        hist[hm_k] = deque(maxlen=lookback_days)
                    hist[hm_k].append(mv)
                prev_day_c = last_c_today
            pending_today = {}
            sess_open = np.nan
            cur_d = di

        hm = int(hhmm[i])
        if hm == open_hm and np.isfinite(o[i]):
            sess_open = float(o[i])

        if open_hm <= hm <= end_hm and np.isfinite(sess_open) and np.isfinite(prev_day_c) and np.isfinite(c[i]):
            dq = hist.get(hm)
            if dq is not None and len(dq) >= lookback_days:
                avg_mv = float(sum(dq) / len(dq))
                ub[i] = max(sess_open, prev_day_c) + mult * avg_mv
                lb[i] = min(sess_open, prev_day_c) - mult * avg_mv
            pending_today[hm] = abs(float(c[i]) - sess_open)

        if np.isfinite(c[i]):
            last_c_today = float(c[i])

    return ub, lb


def compute_pvt_single_symbol(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Strictly single-symbol causal Price-Volume-Time factors (zero cross-symbol reads)."""
    c = df["c"].to_numpy(dtype=np.float64)
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    e20 = df["ema20"].to_numpy(dtype=np.float64)
    atr = df["atr"].to_numpy(dtype=np.float64)
    clv = df["clv"].to_numpy(dtype=np.float64)
    vol = df["vol"].to_numpy(dtype=np.float64)
    hhmm = df["hhmm"].to_numpy(dtype=np.int32)

    # Strictly causal time-of-day relative volume (prior 20 occurrences of same UTC hour)
    tod_ma = (
        pd.Series(vol, dtype=np.float64)
        .groupby(pd.Series(hhmm))
        .transform(lambda s: s.shift(1).rolling(20, min_periods=10).mean())
        .to_numpy(dtype=np.float64)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        rvol = np.where(np.isfinite(tod_ma) & (tod_ma > 0.0) & np.isfinite(vol), vol / tod_ma, np.nan)

    with np.errstate(divide="ignore", invalid="ignore"):
        raw_tr = np.where(np.isfinite(e20) & np.isfinite(atr) & (atr > 1e-12), (c - e20) / atr, np.nan)
        raw_vf = np.where(np.isfinite(clv) & np.isfinite(rvol), clv * np.log1p(np.clip(rvol, 0.0, 20.0)), np.nan)

    hi12 = pd.Series(h, dtype=np.float64).rolling(12, min_periods=12).max().to_numpy(dtype=np.float64)
    lo12 = pd.Series(l, dtype=np.float64).rolling(12, min_periods=12).min().to_numpy(dtype=np.float64)
    mid12 = 0.5 * (hi12 + lo12)
    denom_bk = np.maximum(hi12 - lo12, np.where(np.isfinite(atr), atr, 1e-12))
    with np.errstate(divide="ignore", invalid="ignore"):
        raw_bk = np.where(np.isfinite(mid12) & np.isfinite(denom_bk) & (denom_bk > 1e-12), (c - mid12) / denom_bk, np.nan)

    z_tr = _zroll(raw_tr, 120)
    z_vf = _zroll(raw_vf, 120)
    z_bk = _zroll(raw_bk, 120)
    pvt_comp = 0.40 * z_tr + 0.35 * z_vf + 0.25 * z_bk
    return {"rvol": rvol, "z_tr": z_tr, "z_vf": z_vf, "z_bk": z_bk, "pvt_comp": pvt_comp}


def enrich_v1_1_frames(frames: dict[str, dict[str, Any]]) -> None:
    """Attach V1.1 strictly causal single-symbol indicators onto loaded frames in-place."""
    for sym, sf in frames.items():
        # D1 enrichment: rsi2, don20_hi/lo
        d1 = sf["D1"]
        c = d1["c"].to_numpy(dtype=np.float64)
        h = d1["h"].to_numpy(dtype=np.float64)
        l = d1["l"].to_numpy(dtype=np.float64)
        dc = np.r_[0.0, np.diff(c)] if len(c) > 0 else np.array([], dtype=np.float64)
        g2 = pd.Series(np.maximum(dc, 0.0)).ewm(alpha=0.5, adjust=False).mean().to_numpy(dtype=np.float64)
        l2 = pd.Series(np.maximum(-dc, 0.0)).ewm(alpha=0.5, adjust=False).mean().to_numpy(dtype=np.float64)
        with np.errstate(divide="ignore", invalid="ignore"):
            rsi2 = 100.0 - 100.0 / (1.0 + g2 / np.maximum(l2, 1e-12))
        rsi2[: min(2, len(rsi2))] = np.nan
        d1["rsi2"] = rsi2
        d1["don20_hi"] = pd.Series(h).shift(1).rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
        d1["don20_lo"] = pd.Series(l).shift(1).rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)

        # H4_D1 enrichment: don40_hi/lo
        h4 = sf["H4_D1"]
        h4_h = h4["h"].to_numpy(dtype=np.float64)
        h4_l = h4["l"].to_numpy(dtype=np.float64)
        h4["don40_hi"] = pd.Series(h4_h).shift(1).rolling(40, min_periods=40).max().to_numpy(dtype=np.float64)
        h4["don40_lo"] = pd.Series(h4_l).shift(1).rolling(40, min_periods=40).min().to_numpy(dtype=np.float64)

        # H1_D1_H4 enrichment: Zarattini NY/LON bands & single-symbol P-V-T factors
        h1 = sf["H1_D1_H4"]
        ub_ny, lb_ny = compute_zarattini_bands(h1, open_hm=1200, end_hm=1500, lookback_days=14, mult=1.0)
        ub_lon, lb_lon = compute_zarattini_bands(h1, open_hm=700, end_hm=1400, lookback_days=14, mult=1.0)
        h1["z_ny_ub"] = ub_ny
        h1["z_ny_lb"] = lb_ny
        h1["z_lon_ub"] = ub_lon
        h1["z_lon_lb"] = lb_lon

        pvt = compute_pvt_single_symbol(h1)
        for k, arr in pvt.items():
            h1[k] = arr

        # Precompute Asian range (00:00–07:59 UTC) once per symbol
        ahi, alo, acnt = v1._compute_causal_asian_range(h1)
        h1["asia_hi"] = ahi
        h1["asia_lo"] = alo
        h1["asia_cnt"] = acnt

        # Precompute Gregorian month weekdays on D1
        wd_in, rem_wd = v1._causal_month_wdays(d1["open_time"])
        d1["wday_in_m"] = wd_in
        d1["rem_wdays"] = rem_wd


def load_all_v1_1_frames(syms: list[str] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict]]:
    frames, m1_map = v1.load_all_v1_frames(syms)
    enrich_v1_1_frames(frames)
    return frames, m1_map


# ---------------------------------------------------------------------------
# Blocks 2, 3, 4 — Weather Filter + 4 Reusable Single-Symbol Edge Modules
# ---------------------------------------------------------------------------
def _apply_weather_filter(
    raw_sig: np.ndarray,
    weather: dict[str, np.ndarray],
    wmode: str,
) -> np.ndarray:
    """Apply Block 2 weather gate with Hurricane Guard ALWAYS ON."""
    hur = weather["hurricane"]
    state = weather["state"]
    db = weather["dir_bias"]

    if wmode == "TREND_CHOP52":
        ok_l = (state == W_SUNNY_UP)
        ok_s = (state == W_STORMY_DOWN)
    elif wmode == "TREND_DIR_ONLY":
        ok_l = (~hur) & (db == 1)
        ok_s = (~hur) & (db == -1)
    elif wmode == "CHOP_BOX55":
        ok_l = (state == W_CALM_BOX)
        ok_s = (state == W_CALM_BOX)
    elif wmode == "BYPASS_CALENDAR":
        ok_l = ~hur
        ok_s = ~hur
    else:
        raise ValueError(f"Unknown weather_mode: {wmode}")

    return np.where(ok_l & (raw_sig == 1), 1, np.where(ok_s & (raw_sig == -1), -1, 0)).astype(np.int8)


def build_v1_1_module(
    sym: str,
    sym_frames: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    """Build causal V1.1 module signals, exits, SL/TP/trail arrays, and parity kwargs."""
    prof = SYMBOL_PROFILES[sym]
    cfg_id = spec["cfg_id"]
    mod = spec["module"]         # "A", "B", "C", "D"
    sub_edge = spec["sub_edge"]  # e.g. "A_SR_H4", "A_TL_H4", "A_NOISE_H1", "B_KELT_H1", ...
    lane = spec["lane"]          # "Slow", "Fast"
    is_dflat = 1 if lane == "Fast" else 0
    wmode = spec.get("weather_mode", "TREND_DIR_ONLY")
    dir_mode = int(spec.get("dir_mode", 0))
    fri_hm = int(prof["fri_hm"]) if spec.get("fri_flat", is_dflat == 1) else 0
    hold_bars = int(spec["hold_bars"])
    max_sl_pct = float(spec.get("max_sl_pct", 5.0))

    exit_sig: np.ndarray | None = None
    tp_dist: np.ndarray | None = None
    trail_atr_arr: np.ndarray | None = None
    trail_mode = 0
    be_trig_r = 0.0
    trail_atr_mult = 0.0
    first_profit_min_hold = 0
    stagn_bars = 0
    stagn_min_r = 0.0
    early_cut_bars = 0
    early_cut_r = 0.0

    flat_bar_hm = int(prof["fast_flat_bar_hm"])
    entry_end_hm = int(prof["fast_entry_end_hm"])

    # --- MODULE A: TREND BREAKOUT ---
    if sub_edge == "A_SR_H4":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="a_")
        srb = df["sr_break"].to_numpy(dtype=np.int8)
        srcnt = df["sr_break_cnt"].to_numpy(dtype=np.int16)
        raw = np.where((srb != 0) & (srcnt >= 3), srb, 0).astype(np.int8)
        sig = _apply_weather_filter(raw, w, wmode)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 0.0))
        trail_atr_mult = float(spec.get("trl_m", 1.0))
        trail_atr_arr = atr
        tf_name = "H4"

    elif sub_edge == "A_TL_H4":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        anc = spec.get("anchor", "H4_SMA200")
        if anc == "H4_SMA200":
            # Self-closed H4 anchor for Weather Direction + D1 storm guard
            w_d1 = v1.compute_weather(df, sma_col="sma200", prefix="a_")
            h4_c = df["c"].to_numpy(dtype=np.float64)
            h4_s200 = df["sma200"].to_numpy(dtype=np.float64)
            db = np.where(np.isfinite(h4_c) & np.isfinite(h4_s200), np.where(h4_c > h4_s200, 1, np.where(h4_c < h4_s200, -1, 0)), 0).astype(np.int8)
            w = {"dir_bias": db, "hurricane": w_d1["hurricane"], "state": w_d1["state"]}
        else:
            w = v1.compute_weather(df, sma_col="sma200", prefix="a_")
        tlb = df["tl_break"].to_numpy(dtype=np.int8)
        sig = _apply_weather_filter(tlb, w, wmode)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.0)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = atr
        tf_name = "H4"

    elif sub_edge == "A_DON_H4":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        w_d1 = v1.compute_weather(df, sma_col="sma200", prefix="a_")
        h4_c = df["c"].to_numpy(dtype=np.float64)
        h4_s200 = df["sma200"].to_numpy(dtype=np.float64)
        db = np.where(np.isfinite(h4_c) & np.isfinite(h4_s200), np.where(h4_c > h4_s200, 1, np.where(h4_c < h4_s200, -1, 0)), 0).astype(np.int8)
        w = {"dir_bias": db, "hurricane": w_d1["hurricane"], "state": w_d1["state"]}
        dh = df["don40_hi"].to_numpy(dtype=np.float64)
        dl = df["don40_lo"].to_numpy(dtype=np.float64)
        up = np.isfinite(dh) & (h4_c > dh)
        dn = np.isfinite(dl) & (h4_c < dl)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        sig = _apply_weather_filter(raw, w, wmode)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = atr
        tf_name = "H4"

    elif sub_edge == "A_DON_D1":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        dh = df["don20_hi"].to_numpy(dtype=np.float64)
        dl = df["don20_lo"].to_numpy(dtype=np.float64)
        up = np.isfinite(dh) & (c > dh)
        dn = np.isfinite(dl) & (c < dl)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        sig = _apply_weather_filter(raw, w, wmode)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = atr
        tf_name = "D1"

    elif sub_edge == "A_NOISE_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        sess = spec.get("session", "NY")  # NY | LON
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        c = df["c"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        if sess == "NY":
            ub = df["z_ny_ub"].to_numpy(dtype=np.float64)
            lb = df["z_ny_lb"].to_numpy(dtype=np.float64)
            win = (hhmm >= 1200) & (hhmm <= (entry_end_hm if is_dflat else 1900))
        else:
            ub = df["z_lon_ub"].to_numpy(dtype=np.float64)
            lb = df["z_lon_lb"].to_numpy(dtype=np.float64)
            win = (hhmm >= 700) & (hhmm <= min(1400, entry_end_hm) if is_dflat else 1500)
        up = win & np.isfinite(ub) & (c > ub)
        dn = win & np.isfinite(lb) & (c < lb)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        sig = v1._one_shot_per_day(_apply_weather_filter(raw, w, wmode), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        stagn_bars = int(spec.get("stagn_bars", 4))
        stagn_min_r = float(spec.get("stagn_min_r", 0.0))
        tf_name = "H1"

    elif sub_edge == "A_SESS_BO_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        sess = spec.get("session", "NY")  # NY | LON
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        c = df["c"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        ahi = df["asia_hi"].to_numpy(dtype=np.float64)
        alo = df["asia_lo"].to_numpy(dtype=np.float64)
        acnt = df["asia_cnt"].to_numpy(dtype=np.int32)
        arng = ahi - alo

        if sess == "NY":
            win = (hhmm >= 1200) & (hhmm <= (entry_end_hm if is_dflat else 1700))
        else:
            win = (hhmm >= 800) & (hhmm <= (min(1200, entry_end_hm) if is_dflat else 1200))
        rng_ok = (acnt >= 4) & np.isfinite(arng) & (arng > 0.0) & np.isfinite(d1_atr) & (arng <= 2.0 * d1_atr)
        hv = np.isfinite(vr) & (vr >= float(spec.get("min_vr", 1.1)))
        raw = np.where(
            win & rng_ok & hv & (c > ahi), 1,
            np.where(win & rng_ok & hv & (c < alo), -1, 0),
        ).astype(np.int8)
        sig = v1._one_shot_per_day(_apply_weather_filter(raw, w, wmode), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = np.maximum(0.5 * arng, 0.5 * atr)
        tf_name = "H1"

    elif sub_edge == "A_PVT_SWITCH_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        hur = w["hurricane"]
        d1_chp = df["d1_chop14"].to_numpy(dtype=np.float64)
        pvt_c = df["pvt_comp"].to_numpy(dtype=np.float64)
        z_tr = df["z_tr"].to_numpy(dtype=np.float64)
        z_vf = df["z_vf"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        atr = df["atr"].to_numpy(dtype=np.float64)
        win = (hhmm >= 700) & (hhmm <= entry_end_hm) & (~hur)
        tr_ok = np.isfinite(d1_chp) & (d1_chp < 52.0) & np.isfinite(pvt_c)
        cp_ok = np.isfinite(d1_chp) & (d1_chp > 55.0) & np.isfinite(z_tr) & np.isfinite(z_vf)
        thr = float(spec.get("pvt_thr", 1.3))
        s_tr = np.where(win & tr_ok & (pvt_c > thr), 1, np.where(win & tr_ok & (pvt_c < -thr), -1, 0)).astype(np.int8)
        s_cp = np.where(win & cp_ok & (z_tr < -1.8) & (z_vf > 0.3), 1, np.where(win & cp_ok & (z_tr > 1.8) & (z_vf < -0.3), -1, 0)).astype(np.int8)
        sig = np.where(s_tr != 0, s_tr, s_cp).astype(np.int8)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        tf_name = "H1"

    # --- MODULE B: TREND SNAPBACK ---
    elif sub_edge == "B_KELT_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="d1_")
        d1_c = df["d1_c"].to_numpy(dtype=np.float64)
        d1_e20 = df["d1_ema20"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        win = (hhmm >= 700) & (hhmm <= 1800)
        kl = np.isfinite(d1_e20) & np.isfinite(d1_atr) & (d1_c < d1_e20 - 1.5 * d1_atr) & np.isfinite(ph) & (c > ph) & np.isfinite(clv) & (clv > 0.2)
        ks = np.isfinite(d1_e20) & np.isfinite(d1_atr) & (d1_c > d1_e20 + 1.5 * d1_atr) & np.isfinite(pl) & (c < pl) & np.isfinite(clv) & (clv < -0.2)
        raw = np.where(win & kl, 1, np.where(win & ks, -1, 0)).astype(np.int8)
        sig = v1._one_shot_per_day(_apply_weather_filter(raw, w, wmode), day_id)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        tp_dist = float(spec.get("tp_m", 2.5)) * d1_atr
        if spec.get("early_cut", True):
            early_cut_bars = 24
            early_cut_r = -0.45
        tf_name = "H1"

    elif sub_edge == "B_IBS_D1":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        ibs = df["ibs"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        raw = np.where(np.isfinite(ibs) & (ibs <= 0.15), 1, np.where(np.isfinite(ibs) & (ibs >= 0.85), -1, 0)).astype(np.int8)
        sig = _apply_weather_filter(raw, w, wmode)
        if spec.get("tp_mode", "PHL") == "PHL":
            exit_sig = np.where(np.isfinite(ph) & (c > ph), 1, np.where(np.isfinite(pl) & (c < pl), -1, 0)).astype(np.int8)
        else:
            first_profit_min_hold = 1
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        tf_name = "D1"

    elif sub_edge == "B_IBS_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="d1_")
        d1_ibs = df["d1_ibs"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        win = (hhmm >= 700) & (hhmm <= 1800)
        raw = np.where(
            win & np.isfinite(d1_ibs) & (d1_ibs <= 0.15) & np.isfinite(ph) & (c > ph), 1,
            np.where(win & np.isfinite(d1_ibs) & (d1_ibs >= 0.85) & np.isfinite(pl) & (c < pl), -1, 0),
        ).astype(np.int8)
        sig = v1._one_shot_per_day(_apply_weather_filter(raw, w, wmode), day_id)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        if spec.get("tp_mode", "FP4") == "FP4":
            first_profit_min_hold = 4
        else:
            tp_dist = 2.5 * d1_atr
        tf_name = "H1"

    elif sub_edge == "B_STRETCH_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        anc = spec.get("anchor", "H4_SMA200")
        w = v1.compute_weather(df, sma_col=("sma200" if anc == "H4_SMA200" else "sma50"), prefix=("h4_" if anc == "H4_SMA200" else "d1_"))
        c = df["c"].to_numpy(dtype=np.float64)
        pc = df["prev_c"].to_numpy(dtype=np.float64)
        pe20 = df["prev_ema20"].to_numpy(dtype=np.float64)
        patr = df["prev_atr"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        k_str = float(spec.get("stretch", 1.8))
        v_ok = np.isfinite(vr) & (vr >= 1.0)
        win = (hhmm >= 700) & (hhmm <= entry_end_hm)
        raw = np.where(
            win & v_ok & np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc <= pe20 - k_str * patr) & (c > ph) & (clv > 0.0), 1,
            np.where(win & v_ok & np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc >= pe20 + k_str * patr) & (c < pl) & (clv < 0.0), -1, 0),
        ).astype(np.int8)
        sig = v1._one_shot_per_day(_apply_weather_filter(raw, w, wmode), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        if spec.get("tp_mode", "FP2") == "FP2":
            first_profit_min_hold = 2
        else:
            tp_dist = 2.0 * atr
        tf_name = "H1"

    # --- MODULE C: SIDEWAYS RANGE FADE (CALM_BOX: D1 CHOP14 > 55) ---
    elif sub_edge in ("C_D1_KELT", "C_D1_RSI2", "C_D1_IBS"):
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        if sub_edge == "C_D1_KELT":
            raw = np.where(np.isfinite(e20) & np.isfinite(atr) & (c < e20 - 1.5 * atr), 1, np.where(np.isfinite(e20) & np.isfinite(atr) & (c > e20 + 1.5 * atr), -1, 0)).astype(np.int8)
        elif sub_edge == "C_D1_RSI2":
            r2 = df["rsi2"].to_numpy(dtype=np.float64)
            raw = np.where(np.isfinite(r2) & (r2 <= 10.0), 1, np.where(np.isfinite(r2) & (r2 >= 90.0), -1, 0)).astype(np.int8)
        else:
            ibs = df["ibs"].to_numpy(dtype=np.float64)
            raw = np.where(np.isfinite(ibs) & (ibs <= 0.15), 1, np.where(np.isfinite(ibs) & (ibs >= 0.85), -1, 0)).astype(np.int8)
        sig = _apply_weather_filter(raw, w, "CHOP_BOX55")
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        if spec.get("tp_mode", "FP1") == "EMA20":
            exit_sig = np.where(np.isfinite(e20) & (c >= e20), 1, np.where(np.isfinite(e20) & (c <= e20), -1, 0)).astype(np.int8)
        else:
            first_profit_min_hold = 1
        tf_name = "D1"

    elif sub_edge == "C_H4_KELT":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="a_")
        c = df["c"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        raw = np.where(
            np.isfinite(e20) & np.isfinite(atr) & (c < e20 - 1.5 * atr) & (clv > 0.0), 1,
            np.where(np.isfinite(e20) & np.isfinite(atr) & (c > e20 + 1.5 * atr) & (clv < 0.0), -1, 0),
        ).astype(np.int8)
        sig = _apply_weather_filter(raw, w, "CHOP_BOX55")
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        if spec.get("tp_mode", "EMA20") == "EMA20":
            exit_sig = np.where(np.isfinite(e20) & (c >= e20), 1, np.where(np.isfinite(e20) & (c <= e20), -1, 0)).astype(np.int8)
        else:
            first_profit_min_hold = 1
        tf_name = "H4"

    elif sub_edge == "C_PVT_FADE_H1":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        z_tr = df["z_tr"].to_numpy(dtype=np.float64)
        z_vf = df["z_vf"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        win = (hhmm >= 700) & (hhmm <= entry_end_hm)
        raw = np.where(
            win & np.isfinite(z_tr) & np.isfinite(z_vf) & (z_tr < -1.8) & (z_vf > 0.3), 1,
            np.where(win & np.isfinite(z_tr) & np.isfinite(z_vf) & (z_tr > 1.8) & (z_vf < -0.3), -1, 0),
        ).astype(np.int8)
        sig = v1._one_shot_per_day(_apply_weather_filter(raw, w, "CHOP_BOX55"), day_id)
        ex = np.zeros(len(df), dtype=np.int8)
        if spec.get("tp_mode", "FP2") == "EMA20":
            ex = np.where(np.isfinite(e20) & (c >= e20), 1, np.where(np.isfinite(e20) & (c <= e20), -1, 0)).astype(np.int8)
        else:
            first_profit_min_hold = 2
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(ex, hhmm, flat_bar_hm)
        else:
            exit_sig = ex
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        tf_name = "H1"

    # --- MODULE D: SCHEDULED CALENDAR & SESSION FLOW (BYPASS TREND/CHOP, HURRICANE ON) ---
    elif sub_edge == "D_TOM":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="")
        wd_in = df["wday_in_m"].to_numpy(dtype=np.int32)
        rem_wd = df["rem_wdays"].to_numpy(dtype=np.int32)
        atr = df["atr"].to_numpy(dtype=np.float64)
        kind = spec.get("setup", "LS")
        if kind == "LS":
            raw = np.where(rem_wd == 5, 1, np.where(wd_in == 1, -1, 0)).astype(np.int8)
            exit_sig = np.where(rem_wd == 0, 1, np.where(wd_in == 5, -1, 0)).astype(np.int8)
        elif kind == "L5":
            raw = np.where(rem_wd == 5, 1, 0).astype(np.int8)
            exit_sig = np.where(rem_wd == 0, 1, 0).astype(np.int8)
        else:  # L3
            raw = np.where(rem_wd == 3, 1, 0).astype(np.int8)
            exit_sig = np.where(wd_in == 1, 1, 0).astype(np.int8)
        sig = _apply_weather_filter(raw, w, "BYPASS_CALENDAR")
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        tf_name = "D1"

    elif sub_edge in ("D_FX_WCYCLE", "D_FX_CONDFADE"):
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        c = df["c"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        if sub_edge == "D_FX_WCYCLE":
            raw = np.where(hhmm == 600, -1, np.where(hhmm == 1300, 1, 0)).astype(np.int8)
            ex = np.where(hhmm == 1200, -1, 0).astype(np.int8)
        else:
            eu_chg = c - pd.Series(c).shift(7).to_numpy(dtype=np.float64)
            ok = (hhmm == 1300) & np.isfinite(d1_atr) & (d1_atr > 0.0) & np.isfinite(eu_chg)
            raw = np.where(ok & (eu_chg >= 0.45 * d1_atr), -1, np.where(ok & (eu_chg <= -0.45 * d1_atr), 1, 0)).astype(np.int8)
            ex = np.zeros(len(df), dtype=np.int8)
        sig = _apply_weather_filter(raw, w, "BYPASS_CALENDAR")
        exit_sig = v1._apply_fast_daily_flatten(ex, hhmm, flat_bar_hm) if is_dflat else ex
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        tf_name = "H1"

    else:
        raise ValueError(f"Unsupported sub_edge: {sub_edge}")

    return dict(
        cfg_id=cfg_id,
        sym=sym,
        label=prof["label"],
        sector=prof["sector"],
        module=mod,
        sub_edge=sub_edge,
        lane=lane,
        tf_name=tf_name,
        order="MKT",
        is_dflat_cfg=is_dflat,
        weather_mode=wmode,
        dir_mode=dir_mode,
        max_sl_pct=max_sl_pct,
        tf_meta=tf_meta,
        sig=sig,
        exit_sig=exit_sig,
        sl_dist=sl_dist,
        tp_dist=tp_dist,
        trail_atr_arr=trail_atr_arr,
        sim_kw=dict(
            hold_bars=hold_bars,
            trail_mode=trail_mode,
            be_trig_r=be_trig_r,
            be_buf_ticks=1.0,
            trail_atr_mult=trail_atr_mult,
            min_move_ticks=1.0,
            warmup_bars=1,
            dir_mode=dir_mode,
            first_profit_min_hold=first_profit_min_hold,
            stagn_bars=stagn_bars,
            stagn_min_r=stagn_min_r,
            early_cut_bars=early_cut_bars,
            early_cut_r=early_cut_r,
            fri_flatten_hm=fri_hm,
            spread_mode="clean_median",
            max_spread_ticks=MAX_SPREAD_TICKS,
        ),
    )


def run_v1_1_sim(
    built: dict[str, Any],
    m1: dict,
    start_ts: int,
    end_ts: int,
    start_bal: float = 15000.0,
    slip_ticks: float = 0.0,
    return_trades: bool = False,
) -> dict[str, Any]:
    """Block 5 Execution Wrapper using volatility-honest dynamic_eq stop budget."""
    sym = built["sym"]
    prof = SYMBOL_PROFILES[sym]
    is_df = int(built["is_dflat_cfg"])
    mg_1 = float(prof["day_mg"] if is_df else prof["ovn_mg"])
    kw = dict(built["sim_kw"])
    kw.update(
        contract_div=float(prof["cdiv"]),
        margin_override=mg_1,
        rt_fee=float(prof["fee"]),
        start_bal=float(start_bal),
        sl_cap_mode="dynamic_eq",
        risk_pct=float(built["max_sl_pct"]),
        start_ts=int(start_ts),
        end_ts=int(end_ts),
        slip_stop_ticks=float(slip_ticks),
        return_trades=return_trades,
    )
    res = v1.mp.sim_mt5_parity(
        built["tf_meta"], m1, sym,
        built["sig"], built["sl_dist"], built["tp_dist"],
        trail_atr_arr=built["trail_atr_arr"],
        exit_sig_arr=built["exit_sig"],
        **kw,
    )
    if return_trades:
        enriched = []
        for t in res["trades_log"]:
            tc = dict(t)
            tc.update(
                symbol=sym,
                label=prof["label"],
                live_symbol=prof["live_sym"],
                sector=prof["sector"],
                cfg_id=built["cfg_id"],
                module=built["module"],
                sub_edge=built["sub_edge"],
                lane=built["lane"],
                is_dflat_cfg=is_df,
                ovn_mg=float(prof["ovn_mg"]),
                day_mg=float(prof["day_mg"]),
                margin_eff=mg_1,
                dpp_eff=float(res["dpp_eff"]),
                rt_fee=float(prof["fee"]),
            )
            enriched.append(tc)
        res["trades_log"] = enriched
    return res


# ---------------------------------------------------------------------------
# Block 6 — Upgraded Account Brain (OPT1 / OPT2_MS_PROG / OPT3_RP20 / OPT3_RP25)
# ---------------------------------------------------------------------------
def cap_q_for_sym(sym: str, eq: float) -> int:
    base = 2 if eq < 20000.0 else (3 if eq < 35000.0 else (5 if eq < 75000.0 else 8))
    return base * 2 if sym == "M6B" else base


def sim_v1_1_account_brain(
    trades: list[dict],
    m1_map: dict[str, dict],
    start_bal: float,
    span_yrs: float,
    sizing_mode: str = "OPT3_RP20_SB",
    max_margin_pct: float = 50.0,
    max_open_risk_pct: float = 14.0,
    skip_over_risk_pct: float = 6.0,
    max_per_sym: int = 1,
    max_ovn_per_sector: int = 1,
    max_fast_per_sector: int = 1,
    soft_dd_pct: float = 8.0,
    soft_reset_pct: float = 4.0,
    hard_daily_pct: float = 5.0,
    hard_total_pct: float = 15.0,
    enable_hard_kill: bool = True,
    hard_kill_reset_mode: str = "annual",  # "none" | "annual"
    sl_floor: float = 150.0,
    return_accepted: bool = False,
) -> dict[str, Any]:
    ordered = sorted(
        trades,
        key=lambda x: (int(x["entry_ts"]), int(x["exit_ts"]), int(x.get("mod_rank", 1)), x["symbol"], x["cfg_id"]),
    )

    active: list[dict] = []
    accepted: list[dict] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    day_start_eq = float(start_bal)
    last_day: int | None = None
    last_year: int | None = None

    brake_on = False
    soft_brake_trips = 0
    hard_daily_trips = 0
    hard_total_trips = 0
    hard_total_locked = False
    hard_daily_locked_day: int | None = None
    hard_trip_dates: list[str] = []
    skip_counts: dict[str, int] = {}

    def _bump(k: str) -> None:
        skip_counts[k] = skip_counts.get(k, 0) + 1

    def _year_of(ts_val: int) -> int:
        return int((EPOCH_UTC + pd.Timedelta(seconds=int(ts_val))).year)

    def _update_dd_state(ts_val: int, cd: int) -> None:
        nonlocal brake_on, soft_brake_trips, hard_daily_trips, hard_total_trips
        nonlocal hard_total_locked, hard_daily_locked_day
        t_dd = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
        d_dd = 100.0 * max(0.0, day_start_eq - realized_eq) / day_start_eq if day_start_eq > 0 else 0.0
        if soft_dd_pct > 0.0:
            if not brake_on and t_dd >= soft_dd_pct:
                brake_on = True
                soft_brake_trips += 1
            elif brake_on and t_dd <= soft_reset_pct:
                brake_on = False
        if enable_hard_kill:
            if not hard_total_locked and t_dd >= hard_total_pct:
                hard_total_locked = True
                hard_total_trips += 1
                hard_trip_dates.append(f"TOTAL:{ts_to_iso_date(ts_val)}")
            if hard_daily_locked_day != cd and d_dd >= hard_daily_pct:
                hard_daily_locked_day = cd
                hard_daily_trips += 1
                hard_trip_dates.append(f"DAILY:{ts_to_iso_date(ts_val)}")

    def _close_up_to(ts_limit: int) -> None:
        nonlocal active, realized_eq, peak_eq, day_start_eq, last_day, last_year, hard_total_locked
        to_close = [a for a in active if a["exit_ts"] <= ts_limit]
        if not to_close:
            return
        to_close.sort(key=lambda a: a["exit_ts"])
        active = [a for a in active if a["exit_ts"] > ts_limit]
        for a in to_close:
            cd = a["exit_ts"] // 86400
            cy = _year_of(a["exit_ts"])
            if last_year is not None and cy > last_year and hard_kill_reset_mode == "annual":
                hard_total_locked = False
                peak_eq = max(realized_eq, start_bal if realized_eq > start_bal else realized_eq)
                last_year = cy
            elif last_year is None:
                last_year = cy
            if last_day is None or cd > last_day:
                day_start_eq = realized_eq
                last_day = cd
            realized_eq += a["pnl_scaled"]
            if realized_eq > peak_eq:
                peak_eq = realized_eq
            _update_dd_state(a["exit_ts"], cd)

    qty_sum = 0
    peak_qty = 0
    dflat_cnt = 0

    for t in ordered:
        ets = int(t["entry_ts"])
        _close_up_to(ets)
        cur_day = ets // 86400
        cur_yr = _year_of(ets)
        if last_year is not None and cur_yr > last_year and hard_kill_reset_mode == "annual":
            hard_total_locked = False
            peak_eq = realized_eq
            brake_on = False
            last_year = cur_yr
        elif last_year is None:
            last_year = cur_yr
        if last_day is None or cur_day > last_day:
            day_start_eq = realized_eq
            last_day = cur_day

        _update_dd_state(ets, cur_day)
        if enable_hard_kill:
            if hard_total_locked:
                _bump("hard_total")
                continue
            if hard_daily_locked_day == cur_day:
                _bump("hard_daily")
                continue

        sym = t["symbol"]
        sec = t.get("sector", SYMBOL_PROFILES[sym]["sector"])
        is_df_cfg = bool(t.get("is_dflat_cfg", 0))
        mod_rank = int(t.get("mod_rank", 1))

        if brake_on and mod_rank > 2:
            _bump("soft_brake_pause")
            continue

        if sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            _bump("per_sym")
            continue

        if not is_df_cfg:
            if max_ovn_per_sector > 0 and sum(1 for a in active if (not a["is_df_cfg"]) and a["sector"] == sec) >= max_ovn_per_sector:
                _bump("ovn_sector")
                continue
        else:
            if max_fast_per_sector > 0 and sum(1 for a in active if a["is_df_cfg"] and a["sector"] == sec) >= max_fast_per_sector:
                _bump("fast_sector")
                continue

        use_df = is_df_cfg and is_trade_same_day_flat(t)
        prof = SYMBOL_PROFILES[sym]
        mg_1 = float(prof["day_mg"] if use_df else prof["ovn_mg"])
        if use_df and realized_eq > 100000.0:
            mg_1 *= 2.0

        risk_1 = abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"])
        if skip_over_risk_pct > 0.0 and risk_1 > realized_eq * (skip_over_risk_pct / 100.0):
            _bump("single_risk_cap")
            continue

        used_mg = sum(a["mg_scaled"] for a in active)
        open_risk = sum(a["risk_scaled"] for a in active)
        cq = cap_q_for_sym(sym, realized_eq)

        if sizing_mode == "OPT1_1X":
            qty = 1
        elif sizing_mode == "OPT2_MS_PROG":
            if realized_eq < 1.25 * start_bal:
                qty = 1
            else:
                qty = min(cq, 1 + int((realized_eq - start_bal) / (0.25 * start_bal)))
            if brake_on:
                qty = max(1, qty // 2)
        elif sizing_mode in ("OPT3_RP20_SB", "OPT3_RP25_SB", "OPT3_RP30_SB"):
            rp_map = {"OPT3_RP20_SB": 2.0, "OPT3_RP25_SB": 2.5, "OPT3_RP30_SB": 3.0}
            eff_rp = rp_map[sizing_mode] * (0.5 if brake_on else 1.0)
            budget = realized_eq * (eff_rp / 100.0)
            denom = max(risk_1, sl_floor, 1e-9)
            raw_q = int(np.floor(budget / denom))
            qty = 1 if raw_q < 1 else min(cq, raw_q)
        else:
            raise ValueError(f"Unknown sizing_mode: {sizing_mode}")

        if max_margin_pct > 0.0 and mg_1 > 0.0:
            max_q_mg = int(np.floor(max(0.0, realized_eq * (max_margin_pct / 100.0) - used_mg) / mg_1))
            qty = min(qty, max_q_mg)
            if qty < 1:
                _bump("margin_cap")
                continue

        if max_open_risk_pct > 0.0 and risk_1 > 0.0:
            max_q_rk = int(np.floor(max(0.0, realized_eq * (max_open_risk_pct / 100.0) - open_risk) / risk_1))
            qty = min(qty, max_q_rk)
            if qty < 1:
                _bump("open_risk_cap")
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
            exit_ts=int(t["exit_ts"]),
            symbol=sym,
            sector=sec,
            is_df_cfg=is_df_cfg,
            pnl_scaled=tc["pnl_af"],
            mg_scaled=tc["margin_eff"],
            risk_scaled=tc["risk_usd"],
        ))
        qty_sum += qty
        if qty > peak_qty:
            peak_qty = qty
        if use_df:
            dflat_cnt += 1

    if active:
        _close_up_to(10**18)

    r = sim_shared_m1_mtm(accepted, m1_map, start_bal, span_yrs)
    assert r["max_concurrent_same_sym"] <= max_per_sym, (
        f"AMP NETTING VIOLATION: max_concurrent_same_sym={r['max_concurrent_same_sym']} > {max_per_sym}"
    )
    r.update(
        skipped=sum(skip_counts.values()),
        skip_counts=skip_counts,
        avg_qty=(qty_sum / len(accepted)) if accepted else 0.0,
        peak_qty=peak_qty,
        dflat_pct=(100.0 * dflat_cnt / len(accepted)) if accepted else 0.0,
        soft_brake_trips=soft_brake_trips,
        hard_daily_trips=hard_daily_trips,
        hard_total_trips=hard_total_trips,
        hard_trip_dates=hard_trip_dates,
    )
    if return_accepted:
        r["accepted"] = accepted
    return r


def selftest() -> None:
    print("Running v1_1_6block_engine selftest...", flush=True)
    frames, _ = load_all_v1_1_frames(["GCE"])
    h1_full = frames["GCE"]["H1_D1_H4"]
    cut = 2500
    h1_sub = h1_full.iloc[:cut][["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c", "vol", "spread", "ema20", "atr", "clv"]].copy().reset_index(drop=True)
    ub_s, lb_s = compute_zarattini_bands(h1_sub, open_hm=1200, end_hm=1500, lookback_days=14, mult=1.0)
    assert np.allclose(h1_full["z_ny_ub"].to_numpy()[:cut], ub_s, equal_nan=True), "Zarattini UB prefix-invariance FAILED!"
    assert np.allclose(h1_full["z_ny_lb"].to_numpy()[:cut], lb_s, equal_nan=True), "Zarattini LB prefix-invariance FAILED!"

    pvt_s = compute_pvt_single_symbol(h1_sub)
    assert np.allclose(h1_full["pvt_comp"].to_numpy()[:cut], pvt_s["pvt_comp"], equal_nan=True), "PVT single-symbol prefix-invariance FAILED!"
    print(f"  [OK] Zarattini NY bands & single-symbol P-V-T prefix-invariance PASS (cut={cut}, finite_pvt={int(np.isfinite(pvt_s['pvt_comp']).sum())})")

    # Synthetic AccountBrain checks: OPT2_MS_PROG, OPT3_RP25_SB, annual reset, overlap=0
    base_ts = v1._ts_utc("2022-12-28")
    m1_ts = np.arange(base_ts, base_ts + 10 * 86400, 60, dtype=np.int64)
    flat = np.full(len(m1_ts), 100.0, dtype=np.float64)
    sp = np.ones(len(m1_ts), dtype=np.int32)
    m1_syn = {"M6B": {"ts": m1_ts, "o": flat, "h": flat + 0.1, "l": flat - 0.1, "c": flat, "sp_clean": sp}}

    def _mt(day_off, pnl, mod_rank=1):
        ets = base_ts + day_off * 86400 + 8 * 3600
        xts = ets + 3600
        return dict(
            symbol="M6B", sector="FX", cfg_id="T", entry_ts=ets, exit_ts=xts,
            entry_px=100.0, exit_px=100.0, sl_init=99.98, dpp_eff=6250.0, rt_fee=1.50,
            pnl_af=pnl, dir=1, is_dflat_cfg=0, mod_rank=mod_rank,
        )

    # Annual reset test: lock on 2022-12-29 (-16%), resume on 2023-01-01
    t_ar = [_mt(1, -1600.0), _mt(2, 100.0), _mt(5, 200.0)]
    r_perm = sim_v1_1_account_brain(t_ar, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X", hard_kill_reset_mode="none")
    r_ann = sim_v1_1_account_brain(t_ar, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X", hard_kill_reset_mode="annual")
    assert r_perm["trades"] == 1 and r_ann["trades"] == 2, f"Annual reset fail: perm={r_perm['trades']} ann={r_ann['trades']}"

    # OPT3_RP25_SB sizing check: at $10k, 2.5% = $250; risk_1 = 0.02*6250 + 1.50 = $126.5 -> denom=max(126.5,150)=150 -> floor(250/150)=1;
    # at $15k, 2.5% = $375 -> floor(375/150)=2
    r_rp15 = sim_v1_1_account_brain([_mt(0, 50.0)], m1_syn, 15000.0, 1.0, sizing_mode="OPT3_RP25_SB", return_accepted=True)
    assert r_rp15["accepted"][0]["qty"] == 2 and r_rp15["max_concurrent_same_sym"] == 1
    print("  [OK] AccountBrain OPT1/OPT3_RP25_SB, annual Hard-Kill reset, and overlap=0 PASS")
    print("V1.1 6-BLOCK ENGINE SELFTEST OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print("Import v1_1_6block_engine or run with --selftest.")
