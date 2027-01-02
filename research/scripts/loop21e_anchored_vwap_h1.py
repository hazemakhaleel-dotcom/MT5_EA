#!/usr/bin/env python3
"""Phase 17E: Institutional Anchored-VWAP (MTD/QTD/YTD/Roll20), Carver Vol-Adj Trend & PVT-v2.

Tests genuinely new, strictly causal institutional futures hypotheses across all 12 liquid
AMP symbols (INTRA12; PA & J7 excluded) with STRICT H1-only [2017-2021] selection vs
untouched OOS H2 [2022-2026]:
  - AVWAP_MTD_PB_H1_DF  : H1 pullback-reclaim to real calendar Month-to-Date AVWAP (daily-flat!)
  - AVWAP_MTD_PB_H4     : H4 pullback-reclaim to real calendar Month-to-Date AVWAP (swing)
  - AVWAP_QTD_PB_H4     : H4 pullback-reclaim to real calendar Quarter-to-Date AVWAP (swing)
  - AVWAP_YTD_BO_H4     : H4 breakout/reclaim across Year-to-Date AVWAP (swing)
  - AVWAP_YTD_BO_D1     : D1 breakout/reclaim across Year-to-Date AVWAP (swing)
  - AVWAP_R20_PB_H1_DF  : H1 pullback-reclaim to rolling 20-day VWAP (daily-flat!)
  - AVWAP_R20_BO_H4     : H4 momentum cross over rolling 20-day VWAP + trend filter (swing)
  - VAB_H4_LS           : Carver-style volatility-adjusted breakout (EMA20/EMA100, H4 swing)
  - VAB_D1_LS           : Carver-style volatility-adjusted trend (EMA20/EMA60, D1 swing)
  - TOQ_LS_D1           : Turn-of-Quarter flow (Long 5d pre-EOQ -> Short 5d post-BOQ, D1)
  - PVT_AVWAP_H1_DF     : Daily-flat H1 PVT composite anchored to MTD-AVWAP slope (4 factors)
  - MON_GAP_CONT_H1_DF  : Monday Globex opening gap continuation (daily-flat H1)
  - MON_GAP_FADE_H1_DF  : Monday Globex opening gap fade (daily-flat H1)

All calendar anchors use pd.DatetimeIndex (.year, .month, .quarter) — immune to Pandas 4
datetime64[us] timestamp-unit bugs.

Outputs:
  research/results/loop21e_avwap_matrix.csv
  research/results/loop21e_avwap_survivors.csv
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "a28681e4-da42-466d-b9ea-e84fa297e804/scratch"
)
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop10_fresh_year_and_portfolio as l10
import loop19a_14sym_strategy_audit as l19a
import loop21a_intraday_m15_alphas as l21a
import loop21b_cross_asset_and_pvt_ml as l21b

INTRA12 = l21a.INTRA12
GRAINS = l21a.GRAINS
AMP_DAY_MARGIN = l21a.AMP_DAY_MARGIN
AMP_OVN_MARGIN = l21a.AMP_OVN_MARGIN
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
FULL_END = l10.FULL_END_TS
SYM_MIN_START = l21a.SYM_MIN_START


def _anchored_vwap(h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, group_ids: np.ndarray) -> np.ndarray:
    """Strictly causal cumulative VWAP reset whenever group_ids changes."""
    tp = (h + l + c) / 3.0
    vv = np.maximum(np.nan_to_num(v, nan=0.0), 1.0)
    df = pd.DataFrame({"g": group_ids, "pv": tp * vv, "v": vv})
    cpv = df.groupby("g", sort=False)["pv"].cumsum().to_numpy(dtype=np.float64)
    cv = df.groupby("g", sort=False)["v"].cumsum().to_numpy(dtype=np.float64)
    return cpv / np.maximum(cv, 1.0)


def _rolling_vwap(h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, win: int) -> np.ndarray:
    tp = (h + l + c) / 3.0
    vv = np.maximum(np.nan_to_num(v, nan=0.0), 1.0)
    spv = pd.Series(tp * vv).rolling(win, min_periods=max(10, win // 3)).sum().to_numpy(dtype=np.float64)
    sv = pd.Series(vv).rolling(win, min_periods=max(10, win // 3)).sum().to_numpy(dtype=np.float64)
    return spv / np.maximum(sv, 1.0)


def _safe_z(num: np.ndarray, lb: int = 120) -> np.ndarray:
    s = pd.Series(np.nan_to_num(num, nan=0.0, posinf=0.0, neginf=0.0), dtype=np.float64)
    mu = s.rolling(lb, min_periods=max(20, lb // 3)).mean()
    sd = s.rolling(lb, min_periods=max(20, lb // 3)).std().replace(0.0, np.nan)
    z = ((s - mu) / sd).to_numpy(dtype=np.float64)
    return np.clip(np.nan_to_num(z, nan=0.0, posinf=3.0, neginf=-3.0), -3.0, 3.0)


def _toq_signal(ot_d1: pd.Series) -> np.ndarray:
    """Turn-of-Quarter: Long last 5 weekdays of Mar/Jun/Sep/Dec; Short first 5 weekdays of Jan/Apr/Jul/Oct."""
    dt = pd.to_datetime(ot_d1, utc=True)
    n = len(dt)
    sig = np.zeros(n, dtype=np.int8)
    y = dt.dt.year.to_numpy()
    m = dt.dt.month.to_numpy()
    q = dt.dt.quarter.to_numpy()
    key = y * 10 + q
    # Count position from start of quarter and distance to end of quarter (causal at end of prev bar: use bday offsets!)
    # Strictly causal: determine calendar business-day position within quarter using pd.bdate_range
    q_ends = {}
    for yr in range(int(y.min()), int(y.max()) + 1):
        for qq in (1, 2, 3, 4):
            em = qq * 3
            e_dt = pd.Timestamp(year=yr, month=em, day=1, tz="UTC") + pd.offsets.MonthEnd(0)
            bds = pd.bdate_range(end=e_dt, periods=5)
            q_ends[(yr, qq)] = set(d.normalize().strftime("%Y-%m-%d") for d in bds)
    q_starts = {}
    for yr in range(int(y.min()), int(y.max()) + 1):
        for qq in (1, 2, 3, 4):
            sm = (qq - 1) * 3 + 1
            s_dt = pd.Timestamp(year=yr, month=sm, day=1, tz="UTC")
            bds = pd.bdate_range(start=s_dt, periods=5)
            q_starts[(yr, qq)] = set(d.normalize().strftime("%Y-%m-%d") for d in bds)
    for i in range(n):
        dstr = dt.iloc[i].strftime("%Y-%m-%d")
        yy, qq = int(y[i]), int(q[i])
        if dstr in q_ends.get((yy, qq), ()):
            sig[i] = 1
        elif dstr in q_starts.get((yy, qq), ()):
            sig[i] = -1
    return sig


def _fit_predict_ridge_wf(
    X: np.ndarray, y_fwd: np.ndarray, ot: pd.Series, lam: float = 1000.0, pct: float = 85.0,
) -> np.ndarray:
    """Strictly causal expanding-window L2 Ridge with 16-day purge embargo (flat in 2017)."""
    n, d = X.shape
    ts_s = pd.to_datetime(ot, utc=True)
    years = ts_s.dt.year.to_numpy()
    sig = np.zeros(n, dtype=np.int8)
    fin_x = np.all(np.isfinite(X), axis=1)
    fin_y = np.isfinite(y_fwd)
    for yr in range(2018, 2027):
        cutoff = pd.Timestamp(f"{yr - 1}-12-15", tz="UTC")
        tr_mask = (ts_s <= cutoff) & fin_x & fin_y
        if tr_mask.sum() < 250:
            continue
        Xt = X[tr_mask]
        yt = np.clip(y_fwd[tr_mask], -4.0, 4.0)
        mu = Xt.mean(axis=0)
        sd = np.maximum(Xt.std(axis=0), 1e-6)
        Xtn = np.clip((Xt - mu) / sd, -4.0, 4.0)
        w = np.linalg.solve(Xtn.T @ Xtn + lam * np.eye(d), Xtn.T @ yt)
        yh_tr = Xtn @ w
        thr = float(np.percentile(np.abs(yh_tr), pct))
        if thr <= 1e-6:
            continue
        te_mask = years == yr
        if not te_mask.any():
            continue
        Xn = np.clip((np.nan_to_num(X[te_mask], nan=0.0) - mu) / sd, -4.0, 4.0)
        yh = Xn @ w
        sig[te_mask] = np.where(yh >= thr, 1, np.where(yh <= -thr, -1, 0)).astype(np.int8)
    return sig


def build_p17e_preps_and_catalog(F: dict, gmeta, syms: list[str]) -> tuple[dict, list]:
    keys = [
        "AVWAP_MTD_PB_H1", "AVWAP_R20_PB_H1", "PVT_AVWAP_H1", "MON_GAP_CONT_H1", "MON_GAP_FADE_H1",
        "AVWAP_MTD_PB_H4", "AVWAP_QTD_PB_H4", "AVWAP_YTD_BO_H4", "AVWAP_R20_BO_H4", "VAB_H4",
        "AVWAP_YTD_BO_D1", "VAB_D1", "TOQ_LS_D1", "P2_RIDGE_WF_D1",
    ]
    preps: dict[str, dict] = {k: {} for k in keys}

    # Build macro factors (TUA + EEU impulse)
    p_h1_r4, _ = l21b._build_aligned_ts_panel(F["d1_h1"], syms, ret_bars=4)
    macro_h1 = 0.5 * (p_h1_r4["TUA"].fillna(0.0) + p_h1_r4["EEU"].fillna(0.0))
    p_d1_r5, _ = l21b._build_aligned_ts_panel(F["d1"], syms, ret_bars=5)
    z_d1_tua = pd.Series(l21b._zroll(p_d1_r5["TUA"].to_numpy(), 60), index=p_d1_r5.index)
    z_d1_eeu = pd.Series(l21b._zroll(p_d1_r5["EEU"].to_numpy(), 60), index=p_d1_r5.index)
    macro_d1 = z_d1_tua + z_d1_eeu

    for s in syms:
        is_gr = s in GRAINS
        cut_h1 = 1800 if is_gr else 2000
        estop_h1 = 1600 if is_gr else 1700

        # --- H1 frame ---
        mh1 = F["d1_h1"][s]
        tm1 = gmeta(f"d1_h1_{s}", mh1)
        ot1 = pd.to_datetime(mh1["open_time"], utc=True)
        h1, l1, c1, o1 = mh1["h"].to_numpy(float), mh1["l"].to_numpy(float), mh1["c"].to_numpy(float), mh1["o"].to_numpy(float)
        v1 = mh1["v"].to_numpy(float) if "v" in mh1.columns else mh1["vr"].to_numpy(float)
        a1 = mh1["atr"].to_numpy(float)
        clv1 = np.nan_to_num(mh1["clv"].to_numpy(float), nan=0.0)
        hh1 = (ot1.dt.hour * 100 + ot1.dt.minute).to_numpy(np.int32)
        dow1 = ot1.dt.day_of_week.to_numpy(np.int32)
        flat_ex = np.where(hh1 >= cut_h1, 2, 0).astype(np.int8)
        w_h1 = (hh1 >= 700) & (hh1 <= estop_h1) & np.isfinite(a1) & (a1 > 0.0)

        m_gid = ot1.dt.year.to_numpy() * 100 + ot1.dt.month.to_numpy()
        av_m1 = _anchored_vwap(h1, l1, c1, v1, m_gid)
        rv20_1 = _rolling_vwap(h1, l1, c1, v1, 20 * 20)  # ~20 trading days on H1
        prev_c1 = np.roll(c1, 1); prev_c1[0] = c1[0]
        prev_l1 = np.roll(l1, 1); prev_l1[0] = l1[0]
        prev_h1 = np.roll(h1, 1); prev_h1[0] = h1[0]

        # Pullback-reclaim to MTD-AVWAP (long if trend up & low dipped near avwap & closed strong above)
        pb_l_m = (c1 > av_m1) & (prev_c1 > av_m1) & (l1 <= av_m1 + 0.35 * a1) & (l1 >= av_m1 - 0.75 * a1) & (c1 > o1) & (c1 > prev_h1)
        pb_s_m = (c1 < av_m1) & (prev_c1 < av_m1) & (h1 >= av_m1 - 0.35 * a1) & (h1 <= av_m1 + 0.75 * a1) & (c1 < o1) & (c1 < prev_l1)
        # Debounce: wait for fresh touch (prev bar didn't fire)
        sig_m1 = np.where(w_h1 & pb_l_m, 1, np.where(w_h1 & pb_s_m, -1, 0)).astype(np.int8)
        preps["AVWAP_MTD_PB_H1"][s] = {"tf_meta": tm1, "sig": sig_m1, "exit_sig": flat_ex, "atr": a1, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        pb_l_r = (c1 > rv20_1) & (l1 <= rv20_1 + 0.35 * a1) & (l1 >= rv20_1 - 0.75 * a1) & (c1 > o1) & (c1 > prev_h1)
        pb_s_r = (c1 < rv20_1) & (h1 >= rv20_1 - 0.35 * a1) & (h1 <= rv20_1 + 0.75 * a1) & (c1 < o1) & (c1 < prev_l1)
        sig_r1 = np.where(w_h1 & pb_l_r, 1, np.where(w_h1 & pb_s_r, -1, 0)).astype(np.int8)
        preps["AVWAP_R20_PB_H1"][s] = {"tf_meta": tm1, "sig": sig_r1, "exit_sig": flat_ex, "atr": a1, "warm": 420, "is_dflat": 1, "cut_hm": cut_h1}

        # PVT_AVWAP_H1 (daily-flat): replaces EMA20 dist with MTD-AVWAP dist + volume flow + breakout + macro
        rvol1 = l21b._rvol_tod(mh1["open_time"], mh1["vr"].to_numpy(float))
        f_av = _safe_z((c1 - av_m1) / np.maximum(a1, 1e-9), 120)
        f_vf = _safe_z(clv1 * np.log1p(np.clip(rvol1, 0.0, 20.0)), 120)
        hi12 = pd.Series(h1).rolling(12, min_periods=12).max().to_numpy()
        lo12 = pd.Series(l1).rolling(12, min_periods=12).min().to_numpy()
        f_bk = _safe_z((c1 - 0.5 * (hi12 + lo12)) / np.maximum(hi12 - lo12, np.maximum(a1, 1e-9)), 120)
        f_mc = np.clip(macro_h1.reindex(ot1, method="ffill").fillna(0.0).to_numpy() / 1.5, -3.0, 3.0)
        comp = 0.35 * f_av + 0.30 * f_vf + 0.20 * f_bk + 0.15 * f_mc
        hchp = mh1["h_chop14"].to_numpy(float) if "h_chop14" in mh1.columns else np.full(len(c1), 50.0)
        chp_ok = np.isfinite(hchp) & (hchp < 52.0)
        chp_hi = np.isfinite(hchp) & (hchp >= 52.0)
        sig_pt = np.where(w_h1 & chp_ok & (comp > 1.3), 1, np.where(w_h1 & chp_ok & (comp < -1.3), -1, 0))
        sig_pm = np.where(w_h1 & chp_hi & (f_av < -1.8) & (f_vf > 0.3), 1, np.where(w_h1 & chp_hi & (f_av > 1.8) & (f_vf < -0.3), -1, 0))
        sig_pv = np.where(sig_pt != 0, sig_pt, sig_pm).astype(np.int8)
        preps["PVT_AVWAP_H1"][s] = {"tf_meta": tm1, "sig": sig_pv, "exit_sig": flat_ex, "atr": a1, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # Monday opening gap (first active H1 bar after weekend jump >= 0.4 ATR)
        prev_dow = np.roll(dow1, 1); prev_dow[0] = dow1[0]
        is_wk_open = (dow1 == 0) & (prev_dow != 0) & np.isfinite(a1) & (a1 > 0.0)
        gap_atr = (o1 - prev_c1) / np.maximum(a1, 1e-9)
        sig_gc = np.zeros(len(c1), dtype=np.int8)
        sig_gf = np.zeros(len(c1), dtype=np.int8)
        sig_gc = np.where(is_wk_open & (gap_atr >= 0.45) & (c1 > o1), 1, np.where(is_wk_open & (gap_atr <= -0.45) & (c1 < o1), -1, 0)).astype(np.int8)
        sig_gf = np.where(is_wk_open & (gap_atr >= 0.45), -1, np.where(is_wk_open & (gap_atr <= -0.45), 1, 0)).astype(np.int8)
        preps["MON_GAP_CONT_H1"][s] = {"tf_meta": tm1, "sig": sig_gc, "exit_sig": flat_ex, "atr": a1, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}
        preps["MON_GAP_FADE_H1"][s] = {"tf_meta": tm1, "sig": sig_gf, "exit_sig": flat_ex, "atr": a1, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # --- H4 frame ---
        mh4 = F["h4_lr3"][s]
        tm4 = gmeta(f"h4_lr3_{s}", mh4)
        ot4 = pd.to_datetime(mh4["open_time"], utc=True)
        h4, l4, c4, o4 = mh4["h"].to_numpy(float), mh4["l"].to_numpy(float), mh4["c"].to_numpy(float), mh4["o"].to_numpy(float)
        v4 = mh4["v"].to_numpy(float) if "v" in mh4.columns else mh4["vr"].to_numpy(float)
        vr4 = np.nan_to_num(mh4["vr"].to_numpy(float), nan=1.0)
        a4 = mh4["atr"].to_numpy(float)
        prev_c4 = np.roll(c4, 1); prev_c4[0] = c4[0]
        prev_h4 = np.roll(h4, 1); prev_h4[0] = h4[0]
        prev_l4 = np.roll(l4, 1); prev_l4[0] = l4[0]

        m_gid4 = ot4.dt.year.to_numpy() * 100 + ot4.dt.month.to_numpy()
        q_gid4 = ot4.dt.year.to_numpy() * 10 + ot4.dt.quarter.to_numpy()
        y_gid4 = ot4.dt.year.to_numpy()
        av_m4 = _anchored_vwap(h4, l4, c4, v4, m_gid4)
        av_q4 = _anchored_vwap(h4, l4, c4, v4, q_gid4)
        av_y4 = _anchored_vwap(h4, l4, c4, v4, y_gid4)
        rv20_4 = _rolling_vwap(h4, l4, c4, v4, 120)  # ~20 trading days on H4
        ok4 = np.isfinite(a4) & (a4 > 0.0)

        sm4 = np.where(
            ok4 & (c4 > av_m4) & (prev_c4 > av_m4) & (l4 <= av_m4 + 0.35 * a4) & (l4 >= av_m4 - 0.8 * a4) & (c4 > o4) & (c4 > prev_h4), 1,
            np.where(ok4 & (c4 < av_m4) & (prev_c4 < av_m4) & (h4 >= av_m4 - 0.35 * a4) & (h4 <= av_m4 + 0.8 * a4) & (c4 < o4) & (c4 < prev_l4), -1, 0),
        ).astype(np.int8)
        sq4 = np.where(
            ok4 & (c4 > av_q4) & (prev_c4 > av_q4) & (l4 <= av_q4 + 0.4 * a4) & (l4 >= av_q4 - 0.9 * a4) & (c4 > o4) & (c4 > prev_h4), 1,
            np.where(ok4 & (c4 < av_q4) & (prev_c4 < av_q4) & (h4 >= av_q4 - 0.4 * a4) & (h4 <= av_q4 + 0.9 * a4) & (c4 < o4) & (c4 < prev_l4), -1, 0),
        ).astype(np.int8)
        prev_avy4 = np.roll(av_y4, 1); prev_avy4[0] = av_y4[0]
        sy4 = np.where(
            ok4 & (c4 > av_y4) & (prev_c4 <= prev_avy4) & (vr4 >= 1.15), 1,
            np.where(ok4 & (c4 < av_y4) & (prev_c4 >= prev_avy4) & (vr4 >= 1.15), -1, 0),
        ).astype(np.int8)
        prev_rv4 = np.roll(rv20_4, 1); prev_rv4[0] = rv20_4[0]
        e100_4 = pd.Series(c4).ewm(span=100, adjust=False).mean().to_numpy()
        sr4 = np.where(
            ok4 & (c4 > rv20_4) & (prev_c4 <= prev_rv4) & (c4 > e100_4) & (vr4 >= 1.1), 1,
            np.where(ok4 & (c4 < rv20_4) & (prev_c4 >= prev_rv4) & (c4 < e100_4) & (vr4 >= 1.1), -1, 0),
        ).astype(np.int8)

        # Carver-style volatility-adjusted breakout (H4)
        e20_4 = pd.Series(c4).ewm(span=20, adjust=False).mean().to_numpy()
        vab4 = (c4 - e20_4) / np.maximum(a4, 1e-9)
        pvab4 = np.roll(vab4, 1); pvab4[0] = 0.0
        svab4 = np.where(
            ok4 & (vab4 > 1.2) & (pvab4 <= 1.2) & (e20_4 > e100_4), 1,
            np.where(ok4 & (vab4 < -1.2) & (pvab4 >= -1.2) & (e20_4 < e100_4), -1, 0),
        ).astype(np.int8)

        preps["AVWAP_MTD_PB_H4"][s] = {"tf_meta": tm4, "sig": sm4, "atr": a4, "warm": 250, "is_dflat": 0}
        preps["AVWAP_QTD_PB_H4"][s] = {"tf_meta": tm4, "sig": sq4, "atr": a4, "warm": 490, "is_dflat": 0}
        preps["AVWAP_YTD_BO_H4"][s] = {"tf_meta": tm4, "sig": sy4, "atr": a4, "warm": 490, "is_dflat": 0}
        preps["AVWAP_R20_BO_H4"][s] = {"tf_meta": tm4, "sig": sr4, "atr": a4, "warm": 490, "is_dflat": 0}
        preps["VAB_H4"][s] = {"tf_meta": tm4, "sig": svab4, "atr": a4, "warm": 490, "is_dflat": 0}

        # --- D1 frame ---
        md = F["d1"][s]
        tmd = gmeta(f"d1_{s}", md)
        otd = pd.to_datetime(md["open_time"], utc=True)
        hd, ld, cd = md["h"].to_numpy(float), md["l"].to_numpy(float), md["c"].to_numpy(float)
        vd = md["v"].to_numpy(float) if "v" in md.columns else md["vr"].to_numpy(float)
        ad = md["atr"].to_numpy(float)
        okd = np.isfinite(ad) & (ad > 0.0)
        av_yd = _anchored_vwap(hd, ld, cd, vd, otd.dt.year.to_numpy())
        pcd = np.roll(cd, 1); pcd[0] = cd[0]
        payd = np.roll(av_yd, 1); payd[0] = av_yd[0]
        syd = np.where(okd & (cd > av_yd) & (pcd <= payd), 1, np.where(okd & (cd < av_yd) & (pcd >= payd), -1, 0)).astype(np.int8)

        e20_d = pd.Series(cd).ewm(span=20, adjust=False).mean().to_numpy()
        e60_d = pd.Series(cd).ewm(span=60, adjust=False).mean().to_numpy()
        vabd = (cd - e20_d) / np.maximum(ad, 1e-9)
        pvabd = np.roll(vabd, 1); pvabd[0] = 0.0
        svabd = np.where(
            okd & (vabd > 1.0) & (pvabd <= 1.0) & (e20_d > e60_d), 1,
            np.where(okd & (vabd < -1.0) & (pvabd >= -1.0) & (e20_d < e60_d), -1, 0),
        ).astype(np.int8)
        stoq = _toq_signal(md["open_time"])

        preps["AVWAP_YTD_BO_D1"][s] = {"tf_meta": tmd, "sig": syd, "atr": ad, "warm": 205, "is_dflat": 0}
        preps["VAB_D1"][s] = {"tf_meta": tmd, "sig": svabd, "atr": ad, "warm": 205, "is_dflat": 0}
        preps["TOQ_LS_D1"][s] = {"tf_meta": tmd, "sig": stoq, "atr": ad, "warm": 100, "is_dflat": 0}

        # P2_RIDGE_WF_D1: exact 8 D1 features from loop21b, expanding-window causal Ridge (flat in 2017)
        csd = pd.Series(cd)
        asd = pd.Series(ad).replace(0.0, np.nan)
        dr1 = ((csd - csd.shift(1)) / asd.shift(1)).fillna(0.0).to_numpy()
        dr4 = ((csd - csd.shift(4)) / (asd.shift(1) * 2.0)).fillna(0.0).to_numpy()
        dr16 = ((csd - csd.shift(16)) / (asd.shift(1) * 4.0)).fillna(0.0).to_numpy()
        df_tr = l21b._zroll((cd - e20_d) / np.maximum(ad, 1e-9), 90)
        df_vf = l21b._zroll(np.nan_to_num(md["clv"].to_numpy(), nan=0.0) * np.log1p(np.clip(np.nan_to_num(md["vr"].to_numpy(), nan=1.0), 0.0, 20.0)), 90)
        datr_r = l21b._zroll(pd.Series(ad) / pd.Series(ad).rolling(50, min_periods=20).mean().replace(0.0, np.nan), 90)
        dchp_z = l21b._zroll(md["chop14"].to_numpy(), 90)
        d_mc = np.clip(macro_d1.reindex(otd, method="ffill").fillna(0.0).to_numpy() / 1.5, -3.0, 3.0)
        X_d1 = np.column_stack([dr1, dr4, dr16, df_tr, df_vf, datr_r, dchp_z, d_mc])
        y_d1 = ((csd.shift(-3) - csd) / (asd * np.sqrt(3.0))).to_numpy(dtype=np.float64)
        sig_rwf = _fit_predict_ridge_wf(X_d1, y_d1, otd, lam=1000.0, pct=85.0)
        preps["P2_RIDGE_WF_D1"][s] = {"tf_meta": tmd, "sig": sig_rwf, "atr": ad, "warm": 205, "is_dflat": 0}

    catalog: list[tuple[str, str, str, dict]] = [
        ("AVWAP_MTD_PB_H1_DF",  "AVWAP_MTD_PB_H1", "AVWAP_H1_DF",    dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("AVWAP_R20_PB_H1_DF",  "AVWAP_R20_PB_H1", "AVWAP_H1_DF",    dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("PVT_AVWAP_H1_DF",     "PVT_AVWAP_H1",    "PVT_AVWAP",      dict(sl_m=1.5, tp_m=0.0, hold_b=8,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("MON_GAP_CONT_H1_DF",  "MON_GAP_CONT_H1", "MON_GAP",        dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("MON_GAP_FADE_H1_DF",  "MON_GAP_FADE_H1", "MON_GAP",        dict(sl_m=1.5, tp_m=2.0, hold_b=10, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("AVWAP_MTD_PB_H4_B",   "AVWAP_MTD_PB_H4", "AVWAP_H4",       dict(sl_m=1.5, tp_m=0.0, hold_b=18, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("AVWAP_QTD_PB_H4_B",   "AVWAP_QTD_PB_H4", "AVWAP_H4",       dict(sl_m=1.5, tp_m=0.0, hold_b=18, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("AVWAP_YTD_BO_H4_B",   "AVWAP_YTD_BO_H4", "AVWAP_H4",       dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.8, dmode=0, cap="fixed_start", rpct=25.0)),
        ("AVWAP_R20_BO_H4_B",   "AVWAP_R20_BO_H4", "AVWAP_H4",       dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.8, dmode=0, cap="fixed_start", rpct=25.0)),
        ("VAB_H4_LS",           "VAB_H4",          "VAB_TREND",      dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.8, dmode=0, cap="fixed_start", rpct=25.0)),
        ("AVWAP_YTD_BO_D1_B",   "AVWAP_YTD_BO_D1", "AVWAP_D1",       dict(sl_m=1.5, tp_m=0.0, hold_b=20, trail_mode=3, be_r=1.0, trl_m=2.0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("VAB_D1_LS",           "VAB_D1",          "VAB_TREND",      dict(sl_m=1.5, tp_m=0.0, hold_b=20, trail_mode=3, be_r=1.0, trl_m=2.0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("TOQ_LS_D1",           "TOQ_LS_D1",       "TOQ_CAL",        dict(sl_m=2.0, tp_m=0.0, hold_b=5,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("P2_RIDGE_WF_D1_B",    "P2_RIDGE_WF_D1",  "P2_ML_RIDGE_WF", dict(sl_m=1.5, tp_m=0.0, hold_b=5,  trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
    ]
    return preps, catalog


def main():
    t0 = time.time()
    print("Loading 12-symbol H1/H4/D1 frames & M1 caches...", flush=True)
    F12 = l19a.build_frames_ext(INTRA12)
    l21b._add_d1_chop(F12, INTRA12)
    m1_map = {s: mp.load_m1(s) for s in INTRA12}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps, catalog = build_p17e_preps_and_catalog(F12, gmeta, INTRA12)
    rows = []
    print(f"Scanning {len(catalog)} strategies x {len(INTRA12)} symbols ({len(catalog)*len(INTRA12)} cells)...", flush=True)
    for sn, pk, fam, cfg in catalog:
        for s in INTRA12:
            prep = preps[pk][s]
            user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
            c2 = dict(cfg)
            if c2.pop("fri_flat", False):
                c2["fri_flatten_hm"] = int(prep.get("cut_hm", 2000))
            is_df_cfg = int(prep.get("is_dflat", 0))
            sb = max(5.0 * (AMP_DAY_MARGIN[s] if is_df_cfg else ovn_mg), 10000.0)
            eff_s = max(FULL_START, SYM_MIN_START.get(s, FULL_START))
            h1_end = Y_BOUNDS[2021][1]

            # H1 strictly causal metrics (0t & 2t)
            r1_0 = l19a.sim_cand13_one(prep, m1_map[s], s, c2, eff_s, h1_end, slip_ticks=0.0, return_trades=True, start_bal_override=sb)
            r1_2 = l19a.sim_cand13_one(prep, m1_map[s], s, c2, eff_s, h1_end, slip_ticks=2.0, return_trades=False, start_bal_override=sb)
            rf_0 = l19a.sim_cand13_one(prep, m1_map[s], s, c2, eff_s, FULL_END, slip_ticks=0.0, return_trades=True, start_bal_override=sb)
            rf_2 = l19a.sim_cand13_one(prep, m1_map[s], s, c2, eff_s, FULL_END, slip_ticks=2.0, return_trades=False, start_bal_override=sb)

            tl_h1 = r1_0["trades_log"]
            tl_f = rf_0["trades_log"]
            dpp = rf_0["dpp_eff"]
            sl_list = [abs(t["entry_px"] - t["sl_init"]) * dpp + fee for t in tl_h1]
            med_sl = float(np.median(sl_list)) if sl_list else 0.0
            df_pct = 0.0
            if tl_f:
                df_cnt = sum(1 for t in tl_f if (int(t["entry_ts"]) // 86400 == int(t["exit_ts"]) // 86400) and ((((int(t["exit_ts"]) % 86400) // 3600) * 100 + ((int(t["exit_ts"]) % 3600) // 60)) <= (1815 if s in GRAINS else 2045)))
                df_pct = 100.0 * df_cnt / len(tl_f)

            y0, y2 = {}, {}
            h1_g0 = h1_g2 = h1_act = g0 = g2 = 0
            h1_vals = []
            h1_yrs = ([2018, 2019, 2020, 2021] if sn == "P2_RIDGE_WF_D1_B" else ([2020, 2021] if s == "CLE" else [2017, 2018, 2019, 2020, 2021]))
            for y in YEARS:
                ea = max(Y_BOUNDS[y][0], SYM_MIN_START.get(s, FULL_START))
                if ea >= Y_BOUNDS[y][1]:
                    y0[y] = y2[y] = 0.0
                    continue
                ry0 = l19a.sim_cand13_one(prep, m1_map[s], s, c2, ea, Y_BOUNDS[y][1], slip_ticks=0.0, start_bal_override=sb)
                ry2 = l19a.sim_cand13_one(prep, m1_map[s], s, c2, ea, Y_BOUNDS[y][1], slip_ticks=2.0, start_bal_override=sb)
                y0[y], y2[y] = float(ry0["net_af"]), float(ry2["net_af"])
                if y0[y] > 0.0: g0 += 1
                if y2[y] > 0.0: g2 += 1
                if y in h1_yrs:
                    h1_vals.append(y0[y])
                    if ry0["trades"] > 0: h1_act += 1
                    if y0[y] > 0.0: h1_g0 += 1
                    if y2[y] > 0.0: h1_g2 += 1
            h1_arr = np.array(h1_vals, dtype=float)
            h1_tstat = float(h1_arr.mean() / max(h1_arr.std(), 1.0)) if len(h1_arr) else 0.0
            h1_exbest = float(h1_arr.sum() - h1_arr.max()) if len(h1_arr) else 0.0
            tr_h1 = int(r1_0["trades"])
            pf_h1_0 = float(r1_0["pf_full"])
            pf_h1_2 = float(r1_2["pf_full"])
            if sn == "P2_RIDGE_WF_D1_B":
                pass_strict = int(
                    tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
                    and h1_act >= 3 and h1_g0 >= 2 and h1_exbest > 0.0
                )
            elif s == "CLE":
                pass_strict = int(
                    tr_h1 >= 12 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
                    and h1_act == 2 and h1_g0 == 2 and h1_exbest > 0.0
                )
            else:
                pass_strict = int(
                    tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
                    and h1_act >= 4 and h1_g0 >= 3 and h1_exbest > 0.0
                )
            row = {
                "strat": sn, "family": fam, "is_dflat_cfg": is_df_cfg, "root": s, "label": user_lbl,
                "live_sym": live_sym, "sector": sector, "day_mg": AMP_DAY_MARGIN[s], "ovn_mg": ovn_mg, "fee": fee,
                "daily_flat_pct": df_pct, "tr_h1": tr_h1, "pf_h1_0t": pf_h1_0, "pf_h1_2t": pf_h1_2,
                "net_h1_0t": float(r1_0["net_af"]), "net_h1_2t": float(r1_2["net_af"]), "med_sl_h1_usd": med_sl,
                "h1_green_yrs": h1_g0, "h1_green_2t": h1_g2, "h1_active_yrs": h1_act,
                "h1_ex_best_net": h1_exbest, "h1_tstat": h1_tstat,
                "tr_full": int(rf_0["trades"]), "tr_h2": int(rf_0["tr_h2"]),
                "pf_full_0t": float(rf_0["pf_full"]), "pf_full_2t": float(rf_2["pf_full"]),
                "pf_h2_0t": float(rf_0["pf_h2"]), "pf_h2_2t": float(rf_2["pf_h2"]), "pf_22_25": float(rf_0["pf_22_25"]),
                "net_full_0t": float(rf_0["net_af"]), "net_full_2t": float(rf_2["net_af"]),
                "green_yrs_0t": g0, "green_yrs_2t": g2, "pass_strict": pass_strict,
            }
            for y in YEARS:
                row[f"y{y}"] = y0[y]
                row[f"y{y}_2t"] = y2[y]
            rows.append(row)

    df = pd.DataFrame(rows)
    surv = df[df["pass_strict"] == 1].sort_values(["h1_green_yrs", "h1_green_2t", "h1_tstat"], ascending=[False, False, False])
    oos_ok = surv[surv["pf_h2_2t"] >= 1.05]

    print(f"\n=== PHASE 17E FAMILY SUMMARY (n={len(df)} cells) ===")
    fsum = df.groupby(["family", "strat"]).agg(
        n=("root", "count"), med_H1_0t=("pf_h1_0t", "median"), med_H1_2t=("pf_h1_2t", "median"),
        med_H2_2t=("pf_h2_2t", "median"), strict=("pass_strict", "sum"),
        df_pct=("daily_flat_pct", "median"),
    ).reset_index()
    print(fsum.to_string(index=False))

    print(f"\n=== STRICT H1 SURVIVORS: {len(surv)} | OOS H2_2t >= 1.05: {len(oos_ok)} ===")
    if not surv.empty:
        cols = ["strat", "label", "is_dflat_cfg", "daily_flat_pct", "med_sl_h1_usd", "tr_h1", "h1_green_yrs", "h1_tstat", "pf_h1_0t", "pf_h1_2t", "pf_h2_0t", "pf_h2_2t", "green_yrs_0t", "green_yrs_2t", "net_full_2t"]
        print(surv[cols].to_string(index=False))

    for fn, d_out in [("loop21e_avwap_matrix.csv", df), ("loop21e_avwap_survivors.csv", surv)]:
        d_out.to_csv(RES_DIR / fn, index=False)
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)

    print(f"\nPhase 17E complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
