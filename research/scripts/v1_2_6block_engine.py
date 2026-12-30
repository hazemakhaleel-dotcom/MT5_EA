#!/usr/bin/env python3
"""SHATrade V1.2 6-Block Blueprint Engine (Round 2 — Exact Formula Fixes).

Preserves the exact 6-Block architecture, strictly single-symbol causality,
strict AMP margin honesty, and zero-overlap netting safety while applying Round 2 fixes:
  - A_NOISE_H1: Full NY 12:00-19:00 / LON 07:00-15:00 Zarattini cross-over bands
  - A_TL_H4_H1: H4 (left=2,right=2) pivot trendline -> H1 EU/US close break (S1_P11)
  - A_SESS_BO_H1: Asian 00:00-07:59 -> NY 12:00-17:00 / LON 08:00-12:00 (D1 SMA20 vs SMA50)
  - A_PVT_SW_CBOT: Single-symbol pure P-V-T switcher on real CBOT session 13:00-16:00 (rvol_med)
  - B_KELT_H1: D1 SMA20 +/- 1.5*ATR Keltner -> H1 turn (S3)
  - Clean Module C: C_D1_KELT (SMA20/EMA20) & C_H4_KELT only (no noisy RSI2/IBS/standalone PVT fade)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import sr_tl_lib as st
import v1_6block_engine as v1
import v1_1_6block_engine as v11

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
is_trade_same_day_flat = v1.is_trade_same_day_flat
calc_daily_flat_pct = v1.calc_daily_flat_pct
sim_shared_m1_mtm = v1.sim_shared_m1_mtm
sim_v1_1_account_brain = v11.sim_v1_1_account_brain
run_v1_1_sim = v11.run_v1_1_sim
_pf = v1._pf


def compute_pvt_rvol_med(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Strictly single-symbol P-V-T using causal rolling-20 same-UTC-hour median vr."""
    c = df["c"].to_numpy(dtype=np.float64)
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    vr = df["vr"].to_numpy(dtype=np.float64)
    clv = df["clv"].to_numpy(dtype=np.float64)
    atr = df["atr"].to_numpy(dtype=np.float64)
    e20 = df["ema20"].to_numpy(dtype=np.float64)
    hhmm = df["hhmm"].to_numpy(dtype=np.int32)

    rvol = (
        pd.Series(vr, dtype=np.float64)
        .groupby(pd.Series(hhmm))
        .transform(lambda x: x / x.shift(1).rolling(20, min_periods=5).median().replace(0.0, np.nan))
        .fillna(1.0)
        .to_numpy(dtype=np.float64)
    )
    f_tr = v11._zroll((c - e20) / np.maximum(atr, 1e-9), 120)
    f_vf = v11._zroll(np.nan_to_num(clv, nan=0.0) * np.log1p(np.clip(rvol, 0.0, 20.0)), 120)
    hi12 = pd.Series(h, dtype=np.float64).rolling(12, min_periods=12).max().to_numpy(dtype=np.float64)
    lo12 = pd.Series(l, dtype=np.float64).rolling(12, min_periods=12).min().to_numpy(dtype=np.float64)
    f_bk = v11._zroll((c - 0.5 * (hi12 + lo12)) / np.maximum(hi12 - lo12, atr), 120)
    pvt_comp = 0.42 * f_tr + 0.35 * f_vf + 0.23 * f_bk
    return {"rvol_m": rvol, "f_tr": f_tr, "f_vf": f_vf, "f_bk": f_bk, "pvt_comp_m": pvt_comp}


def _one_shot_per_dir_per_day(raw_sig: np.ndarray, day_id: np.ndarray) -> np.ndarray:
    """Keep strictly the first Long and first Short signal per UTC day."""
    out = np.zeros_like(raw_sig, dtype=np.int8)
    cur_d = -10**18
    fl = False
    fs = False
    for i in range(len(raw_sig)):
        di = int(day_id[i])
        if di != cur_d:
            cur_d = di
            fl = False
            fs = False
        s = int(raw_sig[i])
        if s == 1 and not fl:
            out[i] = 1
            fl = True
        elif s == -1 and not fs:
            out[i] = -1
            fs = True
    return out


def load_all_v1_2_frames(syms: list[str] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict]]:
    """Load and enrich D1/H4/H1 frames with V1.2 strictly causal single-symbol indicators."""
    use_syms = V1_SYMBOLS if syms is None else syms
    frames: dict[str, dict[str, Any]] = {}
    m1_map: dict[str, dict] = {}
    for s in use_syms:
        d1 = v1.load_tf_frame(s, "D1")
        h4 = v1.load_tf_frame(s, "H4")
        h1 = v1.load_tf_frame(s, "H1")

        # D1 enrichment: sma20, don20, month weekdays
        d1["sma20"] = pd.Series(d1["c"]).rolling(20, min_periods=20).mean().to_numpy(dtype=np.float64)
        d1["don20_hi"] = pd.Series(d1["h"]).shift(1).rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
        d1["don20_lo"] = pd.Series(d1["l"]).shift(1).rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)
        wd_in, rem_wd = v1._causal_month_wdays(d1["open_time"])
        d1["wday_in_m"] = wd_in
        d1["rem_wdays"] = rem_wd

        # H4 (left=3) merged with D1 for A_SR_H4 / A_DON_H4 / C_H4_KELT
        h4_d1 = v1.merge_anchor_to_entry(h4, d1, prefix="a_", extra_cols=["sma20"])
        h4_d1["don40_hi"] = pd.Series(h4_d1["h"]).shift(1).rolling(40, min_periods=40).max().to_numpy(dtype=np.float64)
        h4_d1["don40_lo"] = pd.Series(h4_d1["l"]).shift(1).rolling(40, min_periods=40).min().to_numpy(dtype=np.float64)

        # H4 (left=2, right=2) causal trendlines merged onto H1 for A_TL_H4_H1 (S1_P11)
        h4_raw_lr2 = h4[["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c", "vol", "spread", "bar_rng", "atr", "atr_ma50", "chop14", "sma50", "sma200", "ema20", "ibs", "clv"]].copy()
        h4_lr2 = st.add_causal_trendlines(h4_raw_lr2, left=2, right=2, break_buf=0.25)

        h1_d1 = v1.merge_anchor_to_entry(h1, d1, prefix="d1_", extra_cols=["sma20"])
        h1_d1_h4 = v1.merge_anchor_to_entry(h1_d1, h4, prefix="h4_")
        h1_all = v1.merge_anchor_to_entry(
            h1_d1_h4, h4_lr2, prefix="h4lr2_",
            extra_cols=["tl_sup_next", "tl_res_next", "tl_sup_cnt", "tl_res_cnt"],
        )

        # Full-session Zarattini dynamic noise bands (NY 12:00-19:00, LON 07:00-15:00)
        ub_ny, lb_ny = v11.compute_zarattini_bands(h1_all, open_hm=1200, end_hm=1900, lookback_days=14, mult=1.0)
        ub_lon, lb_lon = v11.compute_zarattini_bands(h1_all, open_hm=700, end_hm=1500, lookback_days=14, mult=1.0)
        h1_all["z_ny_ub"] = ub_ny
        h1_all["z_ny_lb"] = lb_ny
        h1_all["z_lon_ub"] = ub_lon
        h1_all["z_lon_lb"] = lb_lon

        # Single-symbol P-V-T factors with rolling-20 same-hour median rvol
        pvt = compute_pvt_rvol_med(h1_all)
        for k, arr in pvt.items():
            h1_all[k] = arr

        # Causal Asian range (00:00-07:59 UTC)
        ahi, alo, acnt = v1._compute_causal_asian_range(h1_all)
        h1_all["asia_hi"] = ahi
        h1_all["asia_lo"] = alo
        h1_all["asia_cnt"] = acnt

        frames[s] = {
            "D1": d1,
            "H4_D1": h4_d1,
            "H1_ALL": h1_all,
            "D1_meta": v1.mp.prep_tf_arrays(d1),
            "H4_meta": v1.mp.prep_tf_arrays(h4_d1),
            "H1_meta": v1.mp.prep_tf_arrays(h1_all),
        }
        m1_map[s] = v1.mp.load_m1(s)
    return frames, m1_map


def build_v1_2_module(
    sym: str,
    sym_frames: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    prof = SYMBOL_PROFILES[sym]
    cfg_id = spec["cfg_id"]
    mod = spec["module"]
    sub_edge = spec["sub_edge"]
    lane = spec["lane"]
    is_dflat = 1 if lane == "Fast" else 0
    wmode = spec.get("weather_mode", "TREND_DIR_ONLY")
    dir_mode = int(spec.get("dir_mode", 0))
    fri_hm = int(prof["fri_hm"]) if spec.get("fri_flat", is_dflat == 1) else 0
    hold_bars = int(spec["hold_bars"])
    max_sl_pct = float(spec.get("max_sl_pct", 6.0 if lane == "Slow" else 5.0))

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

    is_gr = sym in GRAINS
    flat_bar_hm = 1700 if is_gr else int(prof["fast_flat_bar_hm"])  # Grains CBOT 17:00->18:00 (verified 100.0%)
    entry_end_hm = 1600 if is_gr else int(prof["fast_entry_end_hm"])

    # --- MODULE A: TREND BREAKOUT ---
    if sub_edge == "A_SR_H4":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="a_")
        srb = df["sr_break"].to_numpy(dtype=np.int8)
        srcnt = df["sr_break_cnt"].to_numpy(dtype=np.int16)
        raw = np.where((srb != 0) & (srcnt >= 3), srb, 0).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, wmode)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 0.0))
        trail_atr_mult = float(spec.get("trl_m", 1.0))
        trail_atr_arr = atr
        tf_name = "H4"

    elif sub_edge == "A_TL_H4_H1":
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
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)

        ha_ok = np.isfinite(hatr) & (hatr > 0.0) & np.isfinite(cp)
        up = ha_ok & np.isfinite(tres) & (cp <= tres + 0.15 * hatr) & (c > tres + 0.25 * hatr)
        dn = ha_ok & np.isfinite(tsup) & (cp >= tsup - 0.15 * hatr) & (c < tsup - 0.25 * hatr)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        hv = np.isfinite(vr) & (vr >= float(spec.get("min_vr", 1.2)))
        eu_us = (hhmm >= 700) & (hhmm <= 1900)
        db = np.where(np.isfinite(hc) & np.isfinite(hs200), np.where(hc > hs200, 1, np.where(hc < hs200, -1, 0)), 0).astype(np.int8)
        w = {"dir_bias": db, "hurricane": w_d1["hurricane"], "state": w_d1["state"]}
        sig = np.where(eu_us & hv, v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), 0).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 1.0)) * hatr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = hatr
        tf_name = "H1"

    elif sub_edge == "A_DON_D1":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        dh = df["don20_hi"].to_numpy(dtype=np.float64)
        dl = df["don20_lo"].to_numpy(dtype=np.float64)
        raw = np.where(np.isfinite(dh) & (c > dh), 1, np.where(np.isfinite(dl) & (c < dl), -1, 0)).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, wmode)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = atr
        tf_name = "D1"

    elif sub_edge == "A_NOISE_H1":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        sess = spec.get("session", "NY")
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        c = df["c"].to_numpy(dtype=np.float64)
        cp = df["prev_c"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        if sess == "NY":
            ub = df["z_ny_ub"].to_numpy(dtype=np.float64)
            lb = df["z_ny_lb"].to_numpy(dtype=np.float64)
            win = (hhmm >= 1200) & (hhmm <= (entry_end_hm if is_dflat else 1900))
        else:
            ub = df["z_lon_ub"].to_numpy(dtype=np.float64)
            lb = df["z_lon_lb"].to_numpy(dtype=np.float64)
            win = (hhmm >= 700) & (hhmm <= (min(1500, entry_end_hm) if is_dflat else 1500))
        # Clean crossover entry (matches Zarattini W1 exactly)
        up = win & np.isfinite(ub) & np.isfinite(cp) & (c > ub) & (cp <= ub)
        dn = win & np.isfinite(lb) & np.isfinite(cp) & (c < lb) & (cp >= lb)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        sig = _one_shot_per_dir_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        stagn_bars = int(spec.get("stagn_bars", 4))
        stagn_min_r = float(spec.get("stagn_min_r", 0.0))
        tf_name = "H1"

    elif sub_edge == "A_SESS_BO_H1":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w_d1 = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        d1_s20 = df["d1_sma20"].to_numpy(dtype=np.float64)
        d1_s50 = df["d1_sma50"].to_numpy(dtype=np.float64)
        db = np.where(np.isfinite(d1_s20) & np.isfinite(d1_s50), np.where(d1_s20 > d1_s50, 1, np.where(d1_s20 < d1_s50, -1, 0)), 0).astype(np.int8)
        w = {"dir_bias": db, "hurricane": w_d1["hurricane"], "state": w_d1["state"]}

        sess = spec.get("session", "NY")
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
        hv = np.isfinite(vr) & (vr >= float(spec.get("min_vr", 1.2)))
        raw = np.where(win & rng_ok & hv & (c > ahi), 1, np.where(win & rng_ok & hv & (c < alo), -1, 0)).astype(np.int8)
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = np.maximum(0.5 * arng, 0.5 * atr)
        tf_name = "H1"

    elif sub_edge == "A_PVT_SW_CBOT":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        hur = w["hurricane"]
        hchp = df["d1_chop14"].to_numpy(dtype=np.float64)
        comp = df["pvt_comp_m"].to_numpy(dtype=np.float64)
        f_tr = df["f_tr"].to_numpy(dtype=np.float64)
        f_vf = df["f_vf"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        atr = df["atr"].to_numpy(dtype=np.float64)
        if is_gr:
            win = (~hur) & (hhmm >= 1300) & (hhmm <= 1600)
        else:
            win = (~hur) & (hhmm >= 700) & (hhmm <= entry_end_hm)
        chp_ok = np.isfinite(hchp) & (hchp < 52.0) & np.isfinite(comp)
        chp_hi = np.isfinite(hchp) & (hchp >= 52.0) & np.isfinite(f_tr) & np.isfinite(f_vf)
        thr = float(spec.get("pvt_thr", 1.3))
        s_tr = np.where(win & chp_ok & (comp > thr), 1, np.where(win & chp_ok & (comp < -thr), -1, 0)).astype(np.int8)
        s_cp = np.where(win & chp_hi & (f_tr < -1.8) & (f_vf > 0.3), 1, np.where(win & chp_hi & (f_tr > 1.8) & (f_vf < -0.3), -1, 0)).astype(np.int8)
        sig = np.where(s_tr != 0, s_tr, s_cp).astype(np.int8)
        exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        tf_name = "H1"

    # --- MODULE B: TREND SNAPBACK ---
    elif sub_edge == "B_KELT_H1":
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
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        win = (hhmm >= 700) & (hhmm <= 1800)
        kl = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c < d1_s20 - 1.5 * d1_atr) & np.isfinite(ph) & (c > ph) & np.isfinite(clv) & (clv > 0.2)
        ks = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c > d1_s20 + 1.5 * d1_atr) & np.isfinite(pl) & (c < pl) & np.isfinite(clv) & (clv < -0.2)
        raw = np.where(win & kl, 1, np.where(win & ks, -1, 0)).astype(np.int8)
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), day_id)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        tp_dist = float(spec.get("tp_m", 2.5)) * d1_atr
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
        sig = v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY")
        exit_sig = np.where(np.isfinite(ph) & (c > ph), 1, np.where(np.isfinite(pl) & (c < pl), -1, 0)).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        tf_name = "D1"

    elif sub_edge == "B_IBS_H1":
        df = sym_frames["H1_ALL"]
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
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, wmode), day_id)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        first_profit_min_hold = 4
        tf_name = "H1"

    elif sub_edge == "B_STRETCH_H1":
        df = sym_frames["H1_ALL"]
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
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, "TREND_CHOP52"), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        first_profit_min_hold = 2
        tf_name = "H1"

    # --- MODULE C: CLEAN KELTNER SIDEWAYS RANGE FADE (D1 CHOP14 > 55) ---
    elif sub_edge == "C_D1_KELT":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        ma_col = spec.get("band_ma", "sma20")
        ma = df[ma_col].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        raw = np.where(
            np.isfinite(ma) & np.isfinite(atr) & (c < ma - 1.5 * atr), 1,
            np.where(np.isfinite(ma) & np.isfinite(atr) & (c > ma + 1.5 * atr), -1, 0),
        ).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, "CHOP_BOX55")
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        if spec.get("tp_mode", "FP1") == "MA":
            exit_sig = np.where(np.isfinite(ma) & (c >= ma), 1, np.where(np.isfinite(ma) & (c <= ma), -1, 0)).astype(np.int8)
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
        sig = v11._apply_weather_filter(raw, w, "CHOP_BOX55")
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        exit_sig = np.where(np.isfinite(e20) & (c >= e20), 1, np.where(np.isfinite(e20) & (c <= e20), -1, 0)).astype(np.int8)
        tf_name = "H4"

    # --- MODULE D: SCHEDULED CALENDAR FLOW (ZT TOM) ---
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
        else:
            raw = np.where(rem_wd == 3, 1, 0).astype(np.int8)
            exit_sig = np.where(wd_in == 1, 1, 0).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, "BYPASS_CALENDAR")
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        tf_name = "D1"

    else:
        raise ValueError(f"Unsupported V1.2 sub_edge: {sub_edge}")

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


def selftest() -> None:
    print("Running v1_2_6block_engine selftest...", flush=True)
    frames, _ = load_all_v1_2_frames(["GCE", "ZSE"])
    h1_full = frames["GCE"]["H1_ALL"]
    ok_lr2 = h1_full["h4lr2_close_time"].notna()
    assert bool((h1_full.loc[ok_lr2, "h4lr2_close_time"] <= h1_full.loc[ok_lr2, "open_time"]).all()), "h4lr2 lookahead!"

    cut = 2500
    cols_base = ["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c", "vol", "spread", "vr", "clv", "atr", "ema20"]
    sub = h1_full.iloc[:cut][cols_base].copy().reset_index(drop=True)
    ub_s, lb_s = v11.compute_zarattini_bands(sub, open_hm=1200, end_hm=1900, lookback_days=14, mult=1.0)
    assert np.allclose(h1_full["z_ny_ub"].to_numpy()[:cut], ub_s, equal_nan=True), "Zarattini 12-19 UB prefix fail!"
    assert np.allclose(h1_full["z_ny_lb"].to_numpy()[:cut], lb_s, equal_nan=True), "Zarattini 12-19 LB prefix fail!"

    pvt_s = compute_pvt_rvol_med(sub)
    assert np.allclose(h1_full["pvt_comp_m"].to_numpy()[:cut], pvt_s["pvt_comp_m"], equal_nan=True), "PVT rvol_med prefix fail!"
    print(f"  [OK] h4lr2 merge alignment, Zarattini 12-19 crossover bands, & rvol_med PVT prefix-invariance PASS (cut={cut})")
    print("V1.2 6-BLOCK ENGINE SELFTEST OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print("Import v1_2_6block_engine or run with --selftest.")
