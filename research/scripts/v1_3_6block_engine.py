#!/usr/bin/env python3
"""SHATrade V1.3 6-Block Blueprint Engine (Round 3 — Exact Formula Fixes & 4-Sector Quality).

Preserves the exact 6-Block architecture, strictly single-symbol causality,
strict AMP margin honesty, and zero-overlap netting safety while fixing V1.2 gaps:
  - merge_causal_close: anchor.close_time <= entry.close_time (keeps freshly closed HTF bars)
  - A_TL_H4_H1: H4 (left=2,right=2) pivot trendline -> H1 EU/US (06:00-19:59) VR>=1.2
  - A_SESS_BO_H1: Asian range fresh crossover (prev_c <= hi_a & c > hi_a), SL = 0.5*rng
  - A_NOISE_H1: Zarattini multiplicative % move bands (min_periods=7)
  - A_CTA_DON_D1: Classic CTA 55-day / 20-day Donchian w/ BE 1.0R & Chandelier trail
  - A_PVT_SW_CBOT: Single-symbol clamped-rvol P-V-T switcher on CBOT 13:00-16:00 -> 17:00
  - B_DRSI15_H1: D1 RSI2 <= 15 / >= 85 (SMA200) -> H1 turn (07:00-17:59), SL 0.75*D1_ATR
  - B_IBS_H1, B_KELT_H1, B_STRETCH_H1: All Module B snapbacks require H1 turn confirmation
  - C_D1_KELT_S5: Exact CHOP14>55 / ADX14<22 Keltner 1.5*ATR -> SMA5 exit + FP1
  - C_D1_PVT50: Loop 3 single-symbol D1 PVT_EQ |score| >= 50 -> SL 1.5 / TP 2.0 ATR
  - D_TOM: TUA turn-of-month calendar flow (LS, L5, L3)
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

import sr_tl_lib as st
import v1_6block_engine as v1
import v1_1_6block_engine as v11
import v1_2_6block_engine as v12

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


def merge_causal_close(
    entry_df: pd.DataFrame,
    anchor_df: pd.DataFrame,
    prefix: str,
    cols: list[str],
) -> pd.DataFrame:
    """Strictly causal backward asof join: anchor.close_time <= entry.close_time."""
    use_cols = list(cols)
    if "close_time" not in use_cols:
        use_cols = ["close_time"] + use_cols
    sub = (
        anchor_df[use_cols]
        .rename(columns={k: f"{prefix}{k}" for k in use_cols})
        .sort_values(f"{prefix}close_time")
        .reset_index(drop=True)
    )
    merged = pd.merge_asof(
        entry_df.sort_values("close_time").reset_index(drop=True),
        sub,
        left_on="close_time",
        right_on=f"{prefix}close_time",
        direction="backward",
    ).reset_index(drop=True)
    ok = merged[f"{prefix}close_time"].notna()
    assert bool((merged.loc[ok, f"{prefix}close_time"] <= merged.loc[ok, "close_time"]).all()), (
        f"Lookahead violation in merge_causal_close prefix={prefix}!"
    )
    return merged


def compute_d1_extras(d1: pd.DataFrame) -> pd.DataFrame:
    """Add strictly causal single-symbol D1 indicators: sma5/20, rsi2, adx14, don20/55, TOM, pvt_eq."""
    out = d1.copy()
    c = out["c"].to_numpy(dtype=np.float64)
    h = out["h"].to_numpy(dtype=np.float64)
    l = out["l"].to_numpy(dtype=np.float64)
    atr = out["atr"].to_numpy(dtype=np.float64)
    vol = out["vol"].to_numpy(dtype=np.float64)
    vr = out["vr"].to_numpy(dtype=np.float64)
    clv = out["clv"].to_numpy(dtype=np.float64)
    s200 = out["sma200"].to_numpy(dtype=np.float64)
    n = len(c)

    cs = pd.Series(c, dtype=np.float64)
    hs = pd.Series(h, dtype=np.float64)
    ls = pd.Series(l, dtype=np.float64)

    out["sma5"] = cs.rolling(5, min_periods=5).mean().to_numpy(dtype=np.float64)
    out["sma20"] = cs.rolling(20, min_periods=20).mean().to_numpy(dtype=np.float64)

    # Wilder RSI(2) with alpha=0.5, first 2 bars NaN
    dc = np.r_[0.0, np.diff(c)] if n > 0 else np.array([], dtype=np.float64)
    g2 = pd.Series(np.maximum(dc, 0.0), dtype=np.float64).ewm(alpha=0.5, adjust=False).mean().to_numpy(dtype=np.float64)
    l2 = pd.Series(np.maximum(-dc, 0.0), dtype=np.float64).ewm(alpha=0.5, adjust=False).mean().to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        rsi2 = 100.0 - 100.0 / (1.0 + g2 / np.maximum(l2, 1e-12))
    rsi2[: min(2, n)] = np.nan
    out["rsi2"] = rsi2

    # Wilder ADX(14) with alpha=1/14
    tr1 = pd.concat([(hs - ls), (hs - cs.shift(1)).abs(), (ls - cs.shift(1)).abs()], axis=1).max(axis=1)
    up_m = np.r_[0.0, np.diff(h)] if n > 0 else np.array([], dtype=np.float64)
    dn_m = np.r_[0.0, -np.diff(l)] if n > 0 else np.array([], dtype=np.float64)
    pdm = np.where((up_m > dn_m) & (up_m > 0.0), up_m, 0.0)
    mdm = np.where((dn_m > up_m) & (dn_m > 0.0), dn_m, 0.0)
    tr14 = pd.Series(tr1.to_numpy(dtype=np.float64)).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64)
    pdi = 100.0 * pd.Series(pdm).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64) / np.maximum(tr14, 1e-12)
    mdi = 100.0 * pd.Series(mdm).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64) / np.maximum(tr14, 1e-12)
    dx = 100.0 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-12)
    adx14 = pd.Series(dx).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy(dtype=np.float64).copy()
    adx14[: min(27, n)] = np.nan
    out["adx14"] = adx14

    out["don20_hi"] = hs.shift(1).rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
    out["don20_lo"] = ls.shift(1).rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)
    out["don55_hi"] = hs.shift(1).rolling(55, min_periods=55).max().to_numpy(dtype=np.float64)
    out["don55_lo"] = ls.shift(1).rolling(55, min_periods=55).min().to_numpy(dtype=np.float64)

    wd_in, rem_wd = v1._causal_month_wdays(out["open_time"])
    out["wday_in_m"] = wd_in
    out["rem_wdays"] = rem_wd

    # Loop 3 single-symbol D1 PVT_EQ composite [-100, +100]
    vw50_num = pd.Series(c * vol, dtype=np.float64).rolling(50, min_periods=50).sum()
    vw50_den = pd.Series(vol, dtype=np.float64).rolling(50, min_periods=50).sum().replace(0.0, np.nan)
    vw50 = (vw50_num / vw50_den).to_numpy(dtype=np.float64)
    er20 = ((cs - cs.shift(20)).abs() / cs.diff().abs().rolling(20, min_periods=20).sum().replace(0.0, np.nan)).to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        t_vw = np.clip((c - vw50) / np.maximum(2.0 * atr, 1e-9), -1.0, 1.0) * 0.5
        t_s2 = np.where(np.isfinite(s200), np.where(c > s200, 0.5, -0.5), 0.0)
        t_pil = np.where(
            np.isfinite(vw50) & np.isfinite(atr) & np.isfinite(s200) & np.isfinite(er20),
            np.clip((t_vw + t_s2) * np.clip(er20 / 0.30, 0.2, 1.5), -1.0, 1.0),
            np.nan,
        )
        e_rsi = (50.0 - rsi2) / 50.0
        e_clv = np.clip(np.nan_to_num(clv, nan=0.0) * np.minimum(np.nan_to_num(vr, nan=0.0), 2.0) / 1.5, -1.0, 1.0)
        e_pil = np.where(np.isfinite(rsi2), np.clip(0.6 * e_rsi + 0.4 * e_clv, -1.0, 1.0), np.nan)
    hi20 = out["don20_hi"].to_numpy(dtype=np.float64)
    lo20 = out["don20_lo"].to_numpy(dtype=np.float64)
    pdh = hs.shift(1).to_numpy(dtype=np.float64)
    pdl = ls.shift(1).to_numpy(dtype=np.float64)
    sw_l = np.isfinite(pdl) & (l < pdl) & (c > pdl) & np.isfinite(vr) & (vr >= 1.2)
    sw_s = np.isfinite(pdh) & (h > pdh) & (c < pdh) & np.isfinite(vr) & (vr >= 1.2)
    fk_l = np.isfinite(lo20) & (c < lo20) & np.isfinite(vr) & (vr <= 0.85)
    fk_s = np.isfinite(hi20) & (c > hi20) & np.isfinite(vr) & (vr <= 0.85)
    sr_pil = np.where(sw_l | fk_l, 1.0, np.where(sw_s | fk_s, -1.0, 0.0))
    out["pvt_eq"] = 100.0 * (t_pil + e_pil + sr_pil) / 3.0
    return out


def compute_zarattini_pct_bands(
    df: pd.DataFrame,
    open_hm: int = 1200,
    end_hm: int = 2000,
    lookback_days: int = 14,
    min_periods: int = 7,
    mult: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal Zarattini multiplicative % noise-area bands.

    At each bar in [open_hm, end_hm), computes mean(|close_hm / sess_open - 1.0|)
    over strictly completed prior UTC days (deque maxlen=lookback_days, flushed
    only when day_id advances), requiring len(dq) >= min_periods.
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
        if hm == open_hm and np.isfinite(o[i]) and o[i] > 0.0:
            sess_open = float(o[i])

        if open_hm <= hm < end_hm and np.isfinite(sess_open) and sess_open > 0.0 and np.isfinite(c[i]):
            dq = hist.get(hm)
            if dq is not None and len(dq) >= min_periods:
                avg_mv = float(sum(dq) / len(dq))
                anc_hi = max(sess_open, prev_day_c) if np.isfinite(prev_day_c) else sess_open
                anc_lo = min(sess_open, prev_day_c) if np.isfinite(prev_day_c) else sess_open
                ub[i] = anc_hi * (1.0 + mult * avg_mv)
                lb[i] = anc_lo * (1.0 - mult * avg_mv)
            pending_today[hm] = abs(float(c[i]) / sess_open - 1.0)

        if np.isfinite(c[i]):
            last_c_today = float(c[i])

    return ub, lb


def compute_asian_xover(
    df: pd.DataFrame,
    a_start: int = 0,
    a_end: int = 800,
    e_start: int = 1200,
    e_end: int = 1700,
    max_rng_d_atr: float = 2.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal Asian range builder + first Long/Short crossover per UTC day."""
    day_id = df["day_id"].to_numpy(dtype=np.int64)
    hhmm = df["hhmm"].to_numpy(dtype=np.int32)
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    c = df["c"].to_numpy(dtype=np.float64)
    cp = df["prev_c"].to_numpy(dtype=np.float64)
    d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
    n = len(df)

    raw = np.zeros(n, dtype=np.int8)
    rng_arr = np.full(n, np.nan, dtype=np.float64)

    cur_d = -10**18
    hi_a = -np.inf
    lo_a = np.inf
    cnt = 0
    fl = False
    fs = False

    for i in range(n):
        di = int(day_id[i])
        if di != cur_d:
            cur_d = di
            hi_a = -np.inf
            lo_a = np.inf
            cnt = 0
            fl = False
            fs = False
        hm = int(hhmm[i])
        if a_start <= hm < a_end:
            if np.isfinite(h[i]) and h[i] > hi_a:
                hi_a = float(h[i])
            if np.isfinite(l[i]) and l[i] < lo_a:
                lo_a = float(l[i])
            cnt += 1
        elif e_start <= hm < e_end and cnt >= 3 and hi_a > lo_a:
            rng = hi_a - lo_a
            rng_arr[i] = rng
            da = float(d1_atr[i]) if np.isfinite(d1_atr[i]) else np.nan
            if not np.isfinite(da) or da <= 0.0 or rng > max_rng_d_atr * da:
                continue
            if np.isfinite(cp[i]) and np.isfinite(c[i]):
                if not fl and cp[i] <= hi_a and c[i] > hi_a:
                    raw[i] = 1
                    fl = True
                elif not fs and cp[i] >= lo_a and c[i] < lo_a:
                    raw[i] = -1
                    fs = True

    return raw, rng_arr


def compute_pvt_clamped(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Strictly single-symbol H1 P-V-T using clamped vr>=1.0 & rolling-20 same-hour median floor 1.0."""
    c = df["c"].to_numpy(dtype=np.float64)
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    vr = df["vr"].to_numpy(dtype=np.float64)
    clv = df["clv"].to_numpy(dtype=np.float64)
    atr = df["atr"].to_numpy(dtype=np.float64)
    e20 = df["ema20"].to_numpy(dtype=np.float64)
    hhmm = df["hhmm"].to_numpy(dtype=np.int32)

    v_cl = np.maximum(np.nan_to_num(vr, nan=1.0), 1.0)
    med = (
        pd.Series(v_cl, dtype=np.float64)
        .groupby(pd.Series(hhmm), sort=False)
        .transform(lambda x: x.shift(1).rolling(20, min_periods=5).median())
        .to_numpy(dtype=np.float64)
    )
    rvol = v_cl / np.maximum(np.nan_to_num(med, nan=1.0), 1.0)
    f_tr = v11._zroll((c - e20) / np.maximum(atr, 1e-9), 120)
    f_vf = v11._zroll(np.nan_to_num(clv, nan=0.0) * np.log1p(np.clip(rvol, 0.0, 20.0)), 120)
    hi12 = pd.Series(h, dtype=np.float64).rolling(12, min_periods=12).max().to_numpy(dtype=np.float64)
    lo12 = pd.Series(l, dtype=np.float64).rolling(12, min_periods=12).min().to_numpy(dtype=np.float64)
    f_bk = v11._zroll((c - 0.5 * (hi12 + lo12)) / np.maximum(hi12 - lo12, atr), 120)
    pvt_comp = 0.42 * f_tr + 0.35 * f_vf + 0.23 * f_bk
    return {"rvol_c": rvol, "f_tr": f_tr, "f_vf": f_vf, "f_bk": f_bk, "pvt_comp_c": pvt_comp}


def load_all_v1_3_frames(syms: list[str] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict]]:
    """Load and enrich D1/H4/H1 frames with V1.3 causal close<=close merges & single-symbol features."""
    use_syms = V1_SYMBOLS if syms is None else syms
    frames: dict[str, dict[str, Any]] = {}
    m1_map: dict[str, dict] = {}
    for s in use_syms:
        d1 = compute_d1_extras(v1.load_tf_frame(s, "D1"))
        h4 = v1.load_tf_frame(s, "H4")
        h1 = v1.load_tf_frame(s, "H1")

        h4_lr2_in = h4[
            ["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c",
             "vol", "spread", "bar_rng", "atr", "atr_ma50", "chop14", "sma50", "sma200",
             "ema20", "ibs", "clv"]
        ].copy()
        h4_lr2 = st.add_causal_trendlines(h4_lr2_in, left=2, right=2, break_buf=0.25)

        h4_d1 = merge_causal_close(
            h4, d1, "a_",
            ["close_time", "c", "bar_rng", "atr", "atr_ma50", "chop14", "sma20", "sma50", "sma200", "adx14"],
        )
        h1_d1 = merge_causal_close(
            h1, d1, "d1_",
            ["close_time", "c", "bar_rng", "atr", "atr_ma50", "chop14", "sma20", "sma50", "sma200", "rsi2", "ibs"],
        )
        h1_d1_h4 = merge_causal_close(
            h1_d1, h4, "h4_",
            ["close_time", "c", "bar_rng", "atr", "atr_ma50", "chop14", "sma50", "sma200"],
        )
        h1_all = merge_causal_close(
            h1_d1_h4, h4_lr2, "h4lr2_",
            ["close_time", "c", "atr", "sma200", "tl_sup_next", "tl_res_next", "tl_sup_cnt", "tl_res_cnt"],
        )

        # Zarattini multiplicative % bands (NY 12:00-19:59, LON 07:00-14:59)
        ub_ny, lb_ny = compute_zarattini_pct_bands(h1_all, open_hm=1200, end_hm=2000, lookback_days=14, min_periods=7, mult=1.0)
        ub_lon, lb_lon = compute_zarattini_pct_bands(h1_all, open_hm=700, end_hm=1500, lookback_days=14, min_periods=7, mult=1.0)
        h1_all["z_ny_ub"] = ub_ny
        h1_all["z_ny_lb"] = lb_ny
        h1_all["z_lon_ub"] = ub_lon
        h1_all["z_lon_lb"] = lb_lon

        # Asian fresh crossover signals & range SL basis
        ny_raw, ny_rng = compute_asian_xover(h1_all, a_start=0, a_end=800, e_start=1200, e_end=1700, max_rng_d_atr=2.0)
        lon_raw, lon_rng = compute_asian_xover(h1_all, a_start=0, a_end=700, e_start=700, e_end=1200, max_rng_d_atr=2.0)
        h1_all["asian_ny_raw"] = ny_raw
        h1_all["asian_ny_rng"] = ny_rng
        h1_all["asian_lon_raw"] = lon_raw
        h1_all["asian_lon_rng"] = lon_rng

        # Clamped single-symbol P-V-T factors
        pvt = compute_pvt_clamped(h1_all)
        for k, arr in pvt.items():
            h1_all[k] = arr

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


def build_v1_3_module(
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
    flat_bar_hm = 1700 if is_gr else int(prof["fast_flat_bar_hm"])
    entry_end_hm = 1600 if is_gr else int(prof["fast_entry_end_hm"])

    # --- MODULE A: TREND BREAKOUT ---
    if sub_edge == "A_TL_H4_H1":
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
        up = ha_ok & np.isfinite(tres) & (cp <= tres + 0.15 * hatr) & (c > tres + 0.25 * hatr) & np.isfinite(hs200) & (hc > hs200)
        dn = ha_ok & np.isfinite(tsup) & (cp >= tsup - 0.15 * hatr) & (c < tsup - 0.25 * hatr) & np.isfinite(hs200) & (hc < hs200)
        eu_us = (hhmm >= 600) & (hhmm < 2000) & np.isfinite(vr) & (vr >= float(spec.get("min_vr", 1.2))) & (~w_d1["hurricane"])
        sig = np.where(eu_us & up & ~dn, 1, np.where(eu_us & dn & ~up, -1, 0)).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 1.0)) * hatr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 1.5))
        trail_atr_arr = hatr
        tf_name = "H1"

    elif sub_edge == "A_SR_H4":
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

    elif sub_edge == "A_SESS_BO_H1":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w_d1 = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        s20 = df["d1_sma20"].to_numpy(dtype=np.float64)
        s50 = df["d1_sma50"].to_numpy(dtype=np.float64)
        db = np.where(np.isfinite(s20) & np.isfinite(s50), np.where(s20 > s50, 1, np.where(s20 < s50, -1, 0)), 0).astype(np.int8)
        sess = spec.get("session", "NY")
        vr = df["vr"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        if sess == "NY":
            raw_x = df["asian_ny_raw"].to_numpy(dtype=np.int8)
            rng_x = df["asian_ny_rng"].to_numpy(dtype=np.float64)
            vr_min = float(spec.get("min_vr", 1.2))
            hm_ok = (hhmm <= entry_end_hm) if is_dflat else np.ones(len(df), dtype=bool)
        else:
            raw_x = df["asian_lon_raw"].to_numpy(dtype=np.int8)
            rng_x = df["asian_lon_rng"].to_numpy(dtype=np.float64)
            vr_min = float(spec.get("min_vr", 1.1))
            hm_ok = (hhmm <= min(1200, entry_end_hm)) if is_dflat else np.ones(len(df), dtype=bool)
        sig = np.where((~w_d1["hurricane"]) & hm_ok & np.isfinite(vr) & (vr >= vr_min) & (raw_x != 0) & (raw_x == db), raw_x, 0).astype(np.int8)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = 0.5 * rng_x
        tf_name = "H1"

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
            win = (hhmm >= 1200) & (hhmm < (min(2000, entry_end_hm + 1) if is_dflat else 2000))
        else:
            ub = df["z_lon_ub"].to_numpy(dtype=np.float64)
            lb = df["z_lon_lb"].to_numpy(dtype=np.float64)
            win = (hhmm >= 700) & (hhmm < (min(1500, entry_end_hm + 1) if is_dflat else 1500))
        up = win & np.isfinite(ub) & np.isfinite(cp) & (c > ub) & (cp <= ub)
        dn = win & np.isfinite(lb) & np.isfinite(cp) & (c < lb) & (cp >= lb)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        sig = v12._one_shot_per_dir_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), day_id)
        if is_dflat:
            exit_sig = v1._apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, flat_bar_hm)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        stagn_bars = int(spec.get("stagn_bars", 4))
        stagn_min_r = float(spec.get("stagn_min_r", 0.0))
        tf_name = "H1"

    elif sub_edge == "A_CTA_DON_D1":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        lb = int(spec.get("don_lb", 55))
        dh = df[f"don{lb}_hi"].to_numpy(dtype=np.float64)
        dl = df[f"don{lb}_lo"].to_numpy(dtype=np.float64)
        raw = np.where(np.isfinite(dh) & (c > dh), 1, np.where(np.isfinite(dl) & (c < dl), -1, 0)).astype(np.int8)
        sig = v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY")
        atr = df["atr"].to_numpy(dtype=np.float64)
        sl_dist = float(spec.get("sl_m", 2.0 if lb == 55 else 1.5)) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 1.0))
        trail_atr_mult = float(spec.get("trl_m", 2.5 if lb == 55 else 1.5))
        trail_atr_arr = atr
        tf_name = "D1"

    elif sub_edge == "A_PVT_SW_CBOT":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="d1_")
        hur = w["hurricane"]
        hchp = df["d1_chop14"].to_numpy(dtype=np.float64)
        comp = df["pvt_comp_c"].to_numpy(dtype=np.float64)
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

    # --- MODULE B: MTF TREND SNAPBACK (ALL REQUIRE H1 TURN CONFIRMATION) ---
    elif sub_edge == "B_DRSI15_H1":
        df = sym_frames["H1_ALL"]
        tf_meta = sym_frames["H1_meta"]
        w = v1.compute_weather(df, sma_col="sma200", prefix="d1_")
        d1c = df["d1_c"].to_numpy(dtype=np.float64)
        d1s200 = df["d1_sma200"].to_numpy(dtype=np.float64)
        d1a = df["d1_atr"].to_numpy(dtype=np.float64)
        d1r2 = df["d1_rsi2"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        act = (hhmm >= 700) & (hhmm < 1800) & (~w["hurricane"])
        rl = act & np.isfinite(d1s200) & (d1c > d1s200) & np.isfinite(d1r2) & (d1r2 <= 15.0) & np.isfinite(ph) & (c > ph) & np.isfinite(clv) & (clv > 0.2)
        rs = act & np.isfinite(d1s200) & (d1c < d1s200) & np.isfinite(d1r2) & (d1r2 >= 85.0) & np.isfinite(pl) & (c < pl) & np.isfinite(clv) & (clv < -0.2)
        sig = v1._one_shot_per_day(np.where(rl & ~rs, 1, np.where(rs & ~rl, -1, 0)).astype(np.int8), day_id)
        sl_dist = float(spec.get("sl_m", 0.75)) * d1a
        tp_dist = float(spec.get("tp_m", 1.5)) * d1a
        tf_name = "H1"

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
        win = (hhmm >= 700) & (hhmm < 1800)
        raw = np.where(
            win & np.isfinite(d1_ibs) & (d1_ibs <= 0.15) & np.isfinite(ph) & (c > ph), 1,
            np.where(win & np.isfinite(d1_ibs) & (d1_ibs >= 0.85) & np.isfinite(pl) & (c < pl), -1, 0),
        ).astype(np.int8)
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, wmode), day_id)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        first_profit_min_hold = 4
        tf_name = "H1"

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
        win = (hhmm >= 700) & (hhmm < 1800)
        kl = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c < d1_s20 - 1.5 * d1_atr) & np.isfinite(ph) & (c > ph) & np.isfinite(clv) & (clv > 0.2)
        ks = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c > d1_s20 + 1.5 * d1_atr) & np.isfinite(pl) & (c < pl) & np.isfinite(clv) & (clv < -0.2)
        raw = np.where(win & kl, 1, np.where(win & ks, -1, 0)).astype(np.int8)
        sig = v1._one_shot_per_day(v11._apply_weather_filter(raw, w, "TREND_DIR_ONLY"), day_id)
        sl_dist = float(spec.get("sl_m", 1.25)) * d1_atr
        tp_dist = float(spec.get("tp_m", 2.5)) * d1_atr
        early_cut_bars = 24
        early_cut_r = -0.45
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

    # --- MODULE C: CLEAN SIDEWAYS RANGE FADE (CHOP14>55 / ADX14<22 & D1 PVT_EQ) ---
    elif sub_edge == "C_D1_KELT_S5":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        c = df["c"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        s5 = df["sma5"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        regime = spec.get("regime", "CHOP55")
        if regime == "ADX22":
            adx = df["adx14"].to_numpy(dtype=np.float64)
            gate = (~w["hurricane"]) & np.isfinite(adx) & (adx < 22.0)
        else:
            chp = df["chop14"].to_numpy(dtype=np.float64)
            gate = (~w["hurricane"]) & np.isfinite(chp) & (chp > 55.0)
        xl = gate & np.isfinite(e20) & np.isfinite(atr) & (c <= e20 - 1.5 * atr)
        xs = gate & np.isfinite(e20) & np.isfinite(atr) & (c >= e20 + 1.5 * atr)
        sig = np.where(xl & ~xs, 1, np.where(xs & ~xl, -1, 0)).astype(np.int8)
        exit_sig = np.where(np.isfinite(s5) & (c >= s5) & (c <= s5), 2, np.where(np.isfinite(s5) & (c >= s5), 1, np.where(np.isfinite(s5) & (c <= s5), -1, 0))).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 2.0)) * atr
        first_profit_min_hold = 1
        tf_name = "D1"

    elif sub_edge == "C_D1_PVT50":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        w = v1.compute_weather(df, sma_col="sma50", prefix="")
        pvt_eq = df["pvt_eq"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        thr = float(spec.get("pvt_thr", 50.0))
        sig = np.where(
            (~w["hurricane"]) & np.isfinite(pvt_eq) & (pvt_eq >= thr), 1,
            np.where((~w["hurricane"]) & np.isfinite(pvt_eq) & (pvt_eq <= -thr), -1, 0),
        ).astype(np.int8)
        sl_dist = float(spec.get("sl_m", 1.5)) * atr
        tp_dist = float(spec.get("tp_m", 2.0)) * atr
        tf_name = "D1"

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
        raise ValueError(f"Unsupported V1.3 sub_edge: {sub_edge}")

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
    print("Running v1_3_6block_engine selftest...", flush=True)
    test_syms = ["GCE", "TUA", "ZCE", "ZSE"]
    frames, _ = load_all_v1_3_frames(test_syms)

    for s in test_syms:
        h1 = frames[s]["H1_ALL"]
        ok_d1 = h1["d1_close_time"].notna()
        ok_lr2 = h1["h4lr2_close_time"].notna()
        assert bool((h1.loc[ok_d1, "d1_close_time"] <= h1.loc[ok_d1, "close_time"]).all()), f"{s} d1 lookahead!"
        assert bool((h1.loc[ok_lr2, "h4lr2_close_time"] <= h1.loc[ok_lr2, "close_time"]).all()), f"{s} h4lr2 lookahead!"

    cut = 2500
    h1_full = frames["GCE"]["H1_ALL"]
    base_cols = ["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c", "prev_c", "vol", "spread", "vr", "clv", "atr", "ema20", "d1_atr"]
    sub = h1_full.iloc[:cut][base_cols].copy().reset_index(drop=True)

    ub_s, lb_s = compute_zarattini_pct_bands(sub, open_hm=1200, end_hm=2000, lookback_days=14, min_periods=7, mult=1.0)
    assert np.allclose(h1_full["z_ny_ub"].to_numpy()[:cut], ub_s, equal_nan=True), "Zarattini % UB prefix fail!"
    assert np.allclose(h1_full["z_ny_lb"].to_numpy()[:cut], lb_s, equal_nan=True), "Zarattini % LB prefix fail!"

    ny_raw_s, ny_rng_s = compute_asian_xover(sub, a_start=0, a_end=800, e_start=1200, e_end=1700, max_rng_d_atr=2.0)
    assert np.array_equal(h1_full["asian_ny_raw"].to_numpy()[:cut], ny_raw_s), "Asian crossover raw prefix fail!"
    assert np.allclose(h1_full["asian_ny_rng"].to_numpy()[:cut], ny_rng_s, equal_nan=True), "Asian crossover rng prefix fail!"

    pvt_s = compute_pvt_clamped(sub)
    assert np.allclose(h1_full["pvt_comp_c"].to_numpy()[:cut], pvt_s["pvt_comp_c"], equal_nan=True), "PVT clamped prefix fail!"

    d1_raw = v1.load_tf_frame("GCE", "D1")
    d1_cut = 400
    d1_full = frames["GCE"]["D1"]
    d1_sub = compute_d1_extras(d1_raw.iloc[:d1_cut].copy().reset_index(drop=True))
    assert np.allclose(d1_full["rsi2"].to_numpy()[:d1_cut], d1_sub["rsi2"].to_numpy(), equal_nan=True), "D1 RSI2 prefix fail!"
    assert np.allclose(d1_full["adx14"].to_numpy()[:d1_cut], d1_sub["adx14"].to_numpy(), equal_nan=True), "D1 ADX14 prefix fail!"
    assert np.allclose(d1_full["pvt_eq"].to_numpy()[:d1_cut], d1_sub["pvt_eq"].to_numpy(), equal_nan=True), "D1 PVT_EQ prefix fail!"

    print(f"  [OK] close<=close alignment on {test_syms}")
    print(f"  [OK] Zarattini %, Asian crossover, clamped PVT (cut={cut}), and D1 RSI2/ADX14/PVT_EQ (cut={d1_cut}) prefix-invariance PASS")
    print("V1.3 6-BLOCK ENGINE SELFTEST OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print("Import v1_3_6block_engine or run with --selftest.")
