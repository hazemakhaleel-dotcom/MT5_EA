#!/usr/bin/env python3
"""Phase 17B: Tracks 2 & 3 — Cross-Asset Lead-Lag, PVT Composite, H1-Trained Ridge ML, & Daily-Flat H1 Breakouts.

Runs on synchronized H1 (d1_h1), H4 (h4_lr3), and D1 frames across all 12 liquid AMP symbols
(PA excluded, illiquid J7/EJY excluded):
  INTRA12 = [GCE, SIE, PLE, CLE, NGE, ZCE, ZSE, TUA, FVA, TYA, EEU, M6B]

Tracks:
  - C1_MACRO (Rates TUA + FX EEU macro impulse predicting Metals/FX/Rates; H1 daily-flat & D1 swing)
  - C2_LEADLAG (Intraday H1 leader-follower catch-up & overreaction fade; daily-flat)
  - C3_BREADTH_TREND (Sector breadth-confirmed D1 15d Donchian swing)
  - P1_PVT (4-factor standardized Price+Volume+Time+Macro composite; H1 daily-flat & H4 swing)
  - P2_ML_RIDGE (Strictly H1-trained L2 Ridge Regression w/ 16-day purge embargo <=2021-12-15!)
  - DFLAT_CORE (Daily-flat versions of N3_L, W1_L, S1_P11_L qualifying for 4x lower AMP Day Margins!)

Outputs:
  research/results/loop21b_cross_pvt_matrix.csv
  research/results/loop21b_cross_pvt_survivors.csv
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
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10
import loop11a_deep_opt_winners as l11a
import loop11b_new_web_strategies as l11b
import loop19a_14sym_strategy_audit as l19a
import loop21a_intraday_m15_alphas as l21a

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

LL_PAIRS: list[tuple[str, str]] = [
    ("SIE", "GCE"), ("TYA", "TUA"), ("TYA", "FVA"),
    ("EEU", "M6B"), ("M6B", "EEU"), ("ZSE", "ZCE"),
    ("CLE", "NGE"), ("GCE", "PLE"),
]
MACRO_SYMS = ["GCE", "SIE", "PLE", "TUA", "FVA", "EEU", "M6B"]
SECTOR_GROUPS: dict[str, list[str]] = {
    "Metals": ["GCE", "SIE", "PLE"],
    "Energy": ["CLE", "NGE"],
    "Grains": ["ZCE", "ZSE"],
    "Rates":  ["TUA", "FVA", "TYA"],
    "FX":     ["EEU", "M6B"],
}


def _zroll(arr: np.ndarray, lb: int = 120) -> np.ndarray:
    s = pd.Series(arr, dtype=np.float64)
    mu = s.rolling(lb, min_periods=max(20, lb // 3)).mean()
    sd = s.rolling(lb, min_periods=max(20, lb // 3)).std().replace(0.0, np.nan)
    z = ((s - mu) / sd).to_numpy(dtype=np.float64)
    return np.clip(np.nan_to_num(z, nan=0.0, posinf=3.0, neginf=-3.0), -3.0, 3.0)


def _rvol_tod(ot: pd.Series, vr: np.ndarray) -> np.ndarray:
    hm = (pd.to_datetime(ot, utc=True).dt.hour * 100 + pd.to_datetime(ot, utc=True).dt.minute).to_numpy()
    df = pd.DataFrame({"hm": hm, "v": np.maximum(np.nan_to_num(vr, nan=1.0), 1.0)})
    med = df.groupby("hm", sort=False)["v"].transform(lambda x: x.shift(1).rolling(20, min_periods=5).median()).to_numpy()
    return df["v"].to_numpy() / np.maximum(med, 1.0)


def _build_aligned_ts_panel(frames: dict[str, pd.DataFrame], syms: list[str], ret_bars: int = 1) -> tuple[pd.DataFrame, dict[str, pd.Series]]:
    """Build strictly shift-invariant ATR-normalized return panel indexed by UTC open_time."""
    ret_map: dict[str, pd.Series] = {}
    idx_map: dict[str, pd.Series] = {}
    for s in syms:
        df = frames[s]
        ot = pd.to_datetime(df["open_time"], utc=True)
        c = pd.Series(df["c"].to_numpy(dtype=np.float64), index=ot)
        a = pd.Series(df["atr"].to_numpy(dtype=np.float64), index=ot)
        c = c[~c.index.duplicated(keep="last")]
        a = a[~a.index.duplicated(keep="last")]
        r = (c - c.shift(ret_bars)) / (a.shift(1).replace(0.0, np.nan) * np.sqrt(ret_bars))
        ret_map[s] = r
        idx_map[s] = ot
    return pd.DataFrame(ret_map).sort_index(), idx_map


def _add_d1_chop(F: dict, syms: list[str]) -> None:
    """Attach strictly causal prior D1 chop14 onto d1_h1 if absent."""
    for s in syms:
        md = F["d1"][s]
        m = F["d1_h1"][s]
        if "h_chop14" not in m.columns:
            de = md[["close_time", "chop14"]].rename(columns={"close_time": "h_close_time", "chop14": "h_chop14"})
            mg = m[["h_close_time"]].merge(de, on="h_close_time", how="left")
            m["h_chop14"] = mg["h_chop14"].to_numpy(dtype=np.float64)


def _fit_predict_ridge_h1(
    X: np.ndarray, y_fwd: np.ndarray, ot: pd.Series, lam: float = 1000.0, pct: float = 85.0,
) -> tuple[np.ndarray, float]:
    """Fit closed-form L2 Ridge strictly on H1 (<= 2021-12-15 purge embargo) & predict full series."""
    n, d = X.shape
    ts_s = pd.to_datetime(ot, utc=True)
    tr_mask = (
        (ts_s >= pd.Timestamp("2017-01-01", tz="UTC"))
        & (ts_s <= pd.Timestamp("2021-12-15", tz="UTC"))
        & np.all(np.isfinite(X), axis=1)
        & np.isfinite(y_fwd)
    )
    if tr_mask.sum() < 150:
        return np.zeros(n, dtype=np.int8), 0.0
    Xt = X[tr_mask]
    yt = np.clip(y_fwd[tr_mask], -4.0, 4.0)
    mu = Xt.mean(axis=0)
    sd = np.maximum(Xt.std(axis=0), 1e-6)
    Xtn = np.clip((Xt - mu) / sd, -4.0, 4.0)
    w = np.linalg.solve(Xtn.T @ Xtn + lam * np.eye(d), Xtn.T @ yt)
    yh_tr = Xtn @ w
    thr = float(np.percentile(np.abs(yh_tr), pct))
    if thr <= 1e-6:
        return np.zeros(n, dtype=np.int8), 0.0
    Xn = np.clip((np.nan_to_num(X, nan=0.0) - mu) / sd, -4.0, 4.0)
    yh = Xn @ w
    sig = np.where(yh >= thr, 1, np.where(yh <= -thr, -1, 0)).astype(np.int8)
    return sig, thr


def build_p17b_preps_and_catalog(
    F: dict, gmeta, syms: list[str],
) -> tuple[dict[str, dict], list[tuple[str, str, str, dict]]]:
    _add_d1_chop(F, syms)
    keys = [
        "C1_MACRO_H1", "C1_MACRO_D1",
        "C2_LL_CONT", "C2_LL_FADE",
        "C3_BREADTH_D1",
        "P1_PVT_TREND_H1", "P1_PVT_SWITCH_H1", "P1_PVT_SWING_H4",
        "P2_RIDGE_H1", "P2_RIDGE_D1",
        "N3_DFLAT", "W1_DFLAT", "S1_P11_DFLAT",
    ]
    preps: dict[str, dict] = {k: {} for k in keys}

    # Aligned shift-invariant panels
    p_h1_r1, idx_h1 = _build_aligned_ts_panel(F["d1_h1"], syms, ret_bars=1)
    p_h1_r3, _ = _build_aligned_ts_panel(F["d1_h1"], syms, ret_bars=3)
    p_h1_r4, _ = _build_aligned_ts_panel(F["d1_h1"], syms, ret_bars=4)
    p_h1_r6, _ = _build_aligned_ts_panel(F["d1_h1"], syms, ret_bars=6)
    p_h4_r6, idx_h4 = _build_aligned_ts_panel(F["h4_lr3"], syms, ret_bars=6)
    p_d1_r5, idx_d1 = _build_aligned_ts_panel(F["d1"], syms, ret_bars=5)

    # Macro scores (strictly lagged/completed bar, aligned by open_time!)
    z_h1_tua = pd.Series(_zroll(p_h1_r6["TUA"].to_numpy(), 120), index=p_h1_r6.index)
    z_h1_eeu = pd.Series(_zroll(p_h1_r6["EEU"].to_numpy(), 120), index=p_h1_r6.index)
    macro_h1 = z_h1_tua + z_h1_eeu

    z_h4_tua = pd.Series(_zroll(p_h4_r6["TUA"].to_numpy(), 60), index=p_h4_r6.index)
    z_h4_eeu = pd.Series(_zroll(p_h4_r6["EEU"].to_numpy(), 60), index=p_h4_r6.index)
    macro_h4 = z_h4_tua + z_h4_eeu

    z_d1_tua = pd.Series(_zroll(p_d1_r5["TUA"].to_numpy(), 60), index=p_d1_r5.index)
    z_d1_eeu = pd.Series(_zroll(p_d1_r5["EEU"].to_numpy(), 60), index=p_d1_r5.index)
    macro_d1 = z_d1_tua + z_d1_eeu

    # Sector breadth D1 (fraction of symbols in sector with close > sma50)
    above_s50 = {}
    for s in syms:
        df = F["d1"][s]
        ot = pd.to_datetime(df["open_time"], utc=True)
        ab = (df["c"].to_numpy() > df["sma50"].to_numpy()).astype(np.float64)
        ab[~np.isfinite(df["sma50"].to_numpy())] = np.nan
        sr = pd.Series(ab, index=ot)
        above_s50[s] = sr[~sr.index.duplicated(keep="last")]
    df_ab50 = pd.DataFrame(above_s50).sort_index()

    # Map follower -> leader for C2_LEADLAG (keep first leader in LL_PAIRS per follower, wait test all pairs!)
    leader_for: dict[str, str] = {}
    for ldr, flw in LL_PAIRS:
        if flw not in leader_for:
            leader_for[flw] = ldr

    for s in syms:
        is_gr = s in GRAINS
        cut_h1 = 1700 if is_gr else 1900  # exits at 18:00 (Grains) / 20:00 UTC (Globex) <= cutoff!
        estop_h1 = 1600 if is_gr else 1700

        m = F["d1_h1"][s]
        tm = gmeta(f"d1_h1_{s}", m)
        ot_h1 = pd.to_datetime(m["open_time"], utc=True)
        hhmm = m["hhmm"].to_numpy(dtype=np.int32)
        c = m["c"].to_numpy(dtype=np.float64)
        h = m["h"].to_numpy(dtype=np.float64)
        l = m["l"].to_numpy(dtype=np.float64)
        atr = m["atr"].to_numpy(dtype=np.float64)
        vr = m["vr"].to_numpy(dtype=np.float64)
        clv = m["clv"].to_numpy(dtype=np.float64)
        hc = m["h_c"].to_numpy(dtype=np.float64)
        hs50 = m["h_sma50"].to_numpy(dtype=np.float64)
        hchp = m["h_chop14"].to_numpy(dtype=np.float64)
        vh = l9b._valid_hct_mask(m) & np.isfinite(atr) & (atr > 0.0)
        flat_ex = np.where(hhmm >= cut_h1, 2, 0).astype(np.int8)
        w_h1 = vh & (hhmm >= (1300 if is_gr else 700)) & (hhmm <= estop_h1)

        # C1_MACRO_H1 (daily flat)
        mac_h1_s = macro_h1.reindex(ot_h1, method="ffill").fillna(0.0).to_numpy(dtype=np.float64)
        r3_s = p_h1_r3[s].reindex(ot_h1).fillna(0.0).to_numpy(dtype=np.float64)
        if s in MACRO_SYMS:
            sig_c1h = np.where(
                w_h1 & (mac_h1_s > 1.5) & (r3_s > 0.0), 1,
                np.where(w_h1 & (mac_h1_s < -1.5) & (r3_s < 0.0), -1, 0),
            ).astype(np.int8)
        else:
            sig_c1h = np.zeros(len(c), dtype=np.int8)
        preps["C1_MACRO_H1"][s] = {"tf_meta": tm, "sig": sig_c1h, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # C2_LEADLAG (daily flat)
        if s in leader_for:
            ldr = leader_for[s]
            dl4 = (p_h1_r4[ldr] - p_h1_r4[s]).reindex(ot_h1, method="ffill").fillna(0.0).to_numpy(dtype=np.float64)
            sig_llc = np.where(w_h1 & (dl4 > 1.0), 1, np.where(w_h1 & (dl4 < -1.0), -1, 0)).astype(np.int8)
            sig_llf = np.where(w_h1 & (dl4 > 2.0), -1, np.where(w_h1 & (dl4 < -2.0), 1, 0)).astype(np.int8)
        else:
            sig_llc = np.zeros(len(c), dtype=np.int8)
            sig_llf = np.zeros(len(c), dtype=np.int8)
        preps["C2_LL_CONT"][s] = {"tf_meta": tm, "sig": sig_llc, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}
        preps["C2_LL_FADE"][s] = {"tf_meta": tm, "sig": sig_llf, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # P1_PVT H1 (daily flat)
        cs = pd.Series(c)
        e20 = cs.ewm(span=20, adjust=False).mean().to_numpy()
        rvol = _rvol_tod(m["open_time"], vr)
        f_tr = _zroll((c - e20) / np.maximum(atr, 1e-9), 120)
        f_vf = _zroll(np.nan_to_num(clv, nan=0.0) * np.log1p(np.clip(rvol, 0.0, 20.0)), 120)
        hi12 = pd.Series(h).rolling(12, min_periods=12).max().to_numpy()
        lo12 = pd.Series(l).rolling(12, min_periods=12).min().to_numpy()
        mid12 = 0.5 * (hi12 + lo12)
        f_bk = _zroll((c - mid12) / np.maximum(hi12 - lo12, atr), 120)
        f_mc = np.clip(mac_h1_s / 1.5, -3.0, 3.0)
        comp = 0.35 * f_tr + 0.30 * f_vf + 0.20 * f_bk + 0.15 * f_mc
        chp_ok = np.isfinite(hchp) & (hchp < 52.0)
        chp_hi = np.isfinite(hchp) & (hchp >= 52.0)
        sig_pt = np.where(w_h1 & chp_ok & (comp > 1.3), 1, np.where(w_h1 & chp_ok & (comp < -1.3), -1, 0)).astype(np.int8)
        sig_pmr = np.where(w_h1 & chp_hi & (f_tr < -1.8) & (f_vf > 0.3), 1, np.where(w_h1 & chp_hi & (f_tr > 1.8) & (f_vf < -0.3), -1, 0)).astype(np.int8)
        sig_psw = np.where(sig_pt != 0, sig_pt, sig_pmr).astype(np.int8)
        preps["P1_PVT_TREND_H1"][s] = {"tf_meta": tm, "sig": sig_pt, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}
        preps["P1_PVT_SWITCH_H1"][s] = {"tf_meta": tm, "sig": sig_psw, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # P2_RIDGE_H1 (strictly H1-trained w/ 16-day purge embargo <=2021-12-15!)
        r1 = p_h1_r1[s].reindex(ot_h1).fillna(0.0).to_numpy()
        r4 = p_h1_r4[s].reindex(ot_h1).fillna(0.0).to_numpy()
        r16 = ((cs - cs.shift(16)) / (pd.Series(atr).shift(1).replace(0.0, np.nan) * 4.0)).fillna(0.0).to_numpy()
        atr_rat = _zroll(pd.Series(atr) / pd.Series(atr).rolling(48, min_periods=20).mean().replace(0.0, np.nan), 120)
        chp_z = _zroll(hchp, 120)
        X_h1 = np.column_stack([r1, r4, r16, f_tr, f_vf, atr_rat, chp_z, f_mc])
        y_h1 = ((cs.shift(-6) - cs) / (pd.Series(atr).replace(0.0, np.nan) * np.sqrt(6.0))).to_numpy(dtype=np.float64)
        raw_rh1, _ = _fit_predict_ridge_h1(X_h1, y_h1, ot_h1, lam=1000.0, pct=85.0)
        sig_rh1 = np.where(w_h1, raw_rh1, 0).astype(np.int8)
        preps["P2_RIDGE_H1"][s] = {"tf_meta": tm, "sig": sig_rh1, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # DFLAT versions of proven H1 breakout sleeves (N3_L, W1_L, S1_P11_L)
        s20 = m["hx_sma20"].to_numpy(dtype=np.float64)
        tu = np.isfinite(s20) & np.isfinite(hs50) & (s20 > hs50)
        td = np.isfinite(s20) & np.isfinite(hs50) & (s20 < hs50)
        sn3, rng_arr = l11a._build_asian_custom(m, m["h_atr"].to_numpy(), 0, 800, 1200, min(1700, estop_h1), 2.0, 0.0, tu, td)
        sn3 = np.where(np.isfinite(vr) & (vr >= 1.2) & vh & (hhmm <= estop_h1), sn3, 0).astype(np.int8)
        preps["N3_DFLAT"][s] = {"tf_meta": tm, "sig": sn3, "exit_sig": flat_ex, "atr": atr, "sl_override": rng_arr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        sw1 = l11b.build_zarattini_sig(m, 1200, min(1900, estop_h1 + 100), 1.0, True)
        sw1 = np.where(hhmm <= estop_h1, sw1, 0).astype(np.int8)
        preps["W1_DFLAT"][s] = {"tf_meta": tm, "sig": sw1, "exit_sig": flat_ex, "atr": atr, "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        m_s1 = F["h4_h1_lr2"][s]
        hh1 = m_s1["hhmm"].to_numpy(dtype=np.int32)
        ss1 = l19a._build_s1_sig(m_s1, 1.2, "EU_US")
        ss1 = np.where(hh1 <= estop_h1, ss1, 0).astype(np.int8)
        ex_s1 = np.where(hh1 >= cut_h1, 2, 0).astype(np.int8)
        preps["S1_P11_DFLAT"][s] = {"tf_meta": gmeta(f"h4_h1_lr2_{s}", m_s1), "sig": ss1, "exit_sig": ex_s1, "atr": m_s1["h_atr"].to_numpy(dtype=np.float64), "warm": 205, "is_dflat": 1, "cut_hm": cut_h1}

        # --- H4 Swing: P1_PVT_SWING_H4 ---
        mh4 = F["h4_lr3"][s]
        ot4 = pd.to_datetime(mh4["open_time"], utc=True)
        c4 = mh4["c"].to_numpy(dtype=np.float64)
        a4 = mh4["atr"].to_numpy(dtype=np.float64)
        e4 = pd.Series(c4).ewm(span=20, adjust=False).mean().to_numpy()
        f4_tr = _zroll((c4 - e4) / np.maximum(a4, 1e-9), 90)
        f4_vf = _zroll(np.nan_to_num(mh4["clv"].to_numpy(), nan=0.0) * np.log1p(np.clip(np.nan_to_num(mh4["vr"].to_numpy(), nan=1.0), 0.0, 20.0)), 90)
        h4_hi = pd.Series(mh4["h"].to_numpy()).rolling(12, min_periods=12).max().to_numpy()
        h4_lo = pd.Series(mh4["l"].to_numpy()).rolling(12, min_periods=12).min().to_numpy()
        f4_bk = _zroll((c4 - 0.5 * (h4_hi + h4_lo)) / np.maximum(h4_hi - h4_lo, a4), 90)
        f4_mc = np.clip(macro_h4.reindex(ot4, method="ffill").fillna(0.0).to_numpy() / 1.5, -3.0, 3.0)
        comp4 = 0.35 * f4_tr + 0.30 * f4_vf + 0.20 * f4_bk + 0.15 * f4_mc
        sig_p4 = np.where(comp4 > 1.3, 1, np.where(comp4 < -1.3, -1, 0)).astype(np.int8)
        preps["P1_PVT_SWING_H4"][s] = {"tf_meta": gmeta(f"h4_lr3_{s}", mh4), "sig": sig_p4, "atr": a4, "warm": 490, "is_dflat": 0}

        # --- D1 Swing: C1_MACRO_D1, C3_BREADTH_D1, P2_RIDGE_D1 ---
        md = F["d1"][s]
        tmd = gmeta(f"d1_{s}", md)
        otd = pd.to_datetime(md["open_time"], utc=True)
        cd = md["c"].to_numpy(dtype=np.float64)
        ad = md["atr"].to_numpy(dtype=np.float64)
        macd = macro_d1.reindex(otd, method="ffill").fillna(0.0).to_numpy()
        rd5 = p_d1_r5[s].reindex(otd).fillna(0.0).to_numpy()
        sig_c1d = np.where((macd > 1.5) & (rd5 > 0.0), 1, np.where((macd < -1.5) & (rd5 < 0.0), -1, 0)).astype(np.int8)
        preps["C1_MACRO_D1"][s] = {"tf_meta": tmd, "sig": sig_c1d, "atr": ad, "warm": 205, "is_dflat": 0}

        sec_nm = mp.CAND13_SPECS[s][5]
        sec_cols = [x for x in SECTOR_GROUPS[sec_nm] if x in df_ab50.columns]
        br = df_ab50[sec_cols].mean(axis=1).reindex(otd, method="ffill").fillna(0.5).to_numpy()
        dh15 = pd.Series(md["h"].to_numpy()).shift(1).rolling(15, min_periods=15).max().to_numpy()
        dl15 = pd.Series(md["l"].to_numpy()).shift(1).rolling(15, min_periods=15).min().to_numpy()
        sig_c3 = np.where((br >= 0.66) & (cd > dh15), 1, np.where((br <= 0.34) & (cd < dl15), -1, 0)).astype(np.int8)
        preps["C3_BREADTH_D1"][s] = {"tf_meta": tmd, "sig": sig_c3, "atr": ad, "warm": 205, "is_dflat": 0}

        # P2_RIDGE_D1 (strictly H1-trained w/ 16-day purge embargo <=2021-12-15!)
        csd = pd.Series(cd)
        asd = pd.Series(ad).replace(0.0, np.nan)
        dr1 = ((csd - csd.shift(1)) / asd.shift(1)).fillna(0.0).to_numpy()
        dr4 = ((csd - csd.shift(4)) / (asd.shift(1) * 2.0)).fillna(0.0).to_numpy()
        dr16 = ((csd - csd.shift(16)) / (asd.shift(1) * 4.0)).fillna(0.0).to_numpy()
        de20 = csd.ewm(span=20, adjust=False).mean().to_numpy()
        df_tr = _zroll((cd - de20) / np.maximum(ad, 1e-9), 90)
        df_vf = _zroll(np.nan_to_num(md["clv"].to_numpy(), nan=0.0) * np.log1p(np.clip(np.nan_to_num(md["vr"].to_numpy(), nan=1.0), 0.0, 20.0)), 90)
        datr_r = _zroll(pd.Series(ad) / pd.Series(ad).rolling(50, min_periods=20).mean().replace(0.0, np.nan), 90)
        dchp_z = _zroll(md["chop14"].to_numpy(), 90)
        d_mc = np.clip(macd / 1.5, -3.0, 3.0)
        X_d1 = np.column_stack([dr1, dr4, dr16, df_tr, df_vf, datr_r, dchp_z, d_mc])
        y_d1 = ((csd.shift(-3) - csd) / (asd * np.sqrt(3.0))).to_numpy(dtype=np.float64)
        sig_rd1, _ = _fit_predict_ridge_h1(X_d1, y_d1, otd, lam=1000.0, pct=85.0)
        preps["P2_RIDGE_D1"][s] = {"tf_meta": tmd, "sig": sig_rd1, "atr": ad, "warm": 205, "is_dflat": 0}

    catalog: list[tuple[str, str, str, dict]] = [
        ("C1_MACRO_H1_B",   "C1_MACRO_H1",     "C1_MACRO",    dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("C1_MACRO_H1_L",   "C1_MACRO_H1",     "C1_MACRO",    dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("C1_MACRO_D1_B",   "C1_MACRO_D1",     "C1_MACRO",    dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("C2_LL_CONT_B",    "C2_LL_CONT",      "C2_LEADLAG",  dict(sl_m=1.5, tp_m=2.5, hold_b=6,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("C2_LL_FADE_B",    "C2_LL_FADE",      "C2_LEADLAG",  dict(sl_m=1.5, tp_m=2.0, hold_b=6,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("C3_BREADTH_D1_B", "C3_BREADTH_D1",   "C3_BREADTH",  dict(sl_m=1.5, tp_m=0.0, hold_b=20, trail_mode=3, be_r=0.8, trl_m=1.2, dmode=0, cap="fixed_start", rpct=25.0)),
        ("P1_PVT_TREND_H1", "P1_PVT_TREND_H1", "P1_PVT",      dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("P1_PVT_SWITCH_H1","P1_PVT_SWITCH_H1","P1_PVT",      dict(sl_m=1.5, tp_m=0.0, hold_b=8,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("P1_PVT_SWING_H4", "P1_PVT_SWING_H4", "P1_PVT",      dict(sl_m=1.5, tp_m=0.0, hold_b=18, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("P2_RIDGE_H1_B",   "P2_RIDGE_H1",     "P2_ML_RIDGE", dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("P2_RIDGE_D1_B",   "P2_RIDGE_D1",     "P2_ML_RIDGE", dict(sl_m=1.5, tp_m=0.0, hold_b=5,  trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("N3_L_DFLAT",      "N3_DFLAT",        "N3_DF",       dict(sl_m=0.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=25.0, use_rng=True, fri_flat=True)),
        ("W1_L_DFLAT",      "W1_DFLAT",        "W1_DF",       dict(sl_m=1.5, tp_m=0.0, hold_b=8,  trail_mode=0, dmode=1, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0, fri_flat=True)),
        ("S1_P11_L_DFLAT",  "S1_P11_DFLAT",    "S1_DF",       dict(sl_m=1.0, tp_m=0.0, hold_b=12, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0, fri_flat=True)),
    ]
    return preps, catalog


def eval_p17b_cell(sname: str, fam: str, s: str, prep: dict, m1: dict, cfg: dict) -> dict:
    user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
    is_df = int(prep.get("is_dflat", 0))
    day_mg = AMP_DAY_MARGIN[s]
    h1_start = max(FULL_START, SYM_MIN_START.get(s, FULL_START))

    def _run(a: int, b: int, slp: float, ret: bool = False):
        eff_a = max(a, SYM_MIN_START.get(s, FULL_START))
        if eff_a >= b:
            return {"trades": 0, "tr_h1": 0, "tr_h2": 0, "pf_full": 0.0, "pf_h1": 0.0, "pf_h2": 0.0,
                    "pf_22_25": 0.0, "net_af": 0.0, "dpp_eff": 0.0, "margin_eff": ovn_mg, "trades_log": []}
        c2 = dict(cfg)
        if c2.pop("fri_flat", False):
            c2["fri_flatten_hm"] = int(prep.get("cut_hm", 1900))
        sb = max(5.0 * (day_mg if is_df else ovn_mg), 10000.0)
        return l19a.sim_cand13_one(prep, m1, s, c2, eff_a, b, slip_ticks=slp, return_trades=ret, start_bal_override=sb)

    h1_0 = _run(h1_start, H2_START, 0.0, True)
    h1_2 = _run(h1_start, H2_START, 2.0, False)
    r0 = _run(FULL_START, FULL_END, 0.0, True)
    r2 = _run(FULL_START, FULL_END, 2.0, False)

    sl_h1 = [abs(t["entry_px"] - t["sl_init"]) * h1_0["dpp_eff"] + fee for t in h1_0["trades_log"]]
    med_sl_h1 = float(np.median(sl_h1)) if sl_h1 else 0.0
    dflat_pct = 100.0 * l21a.daily_flat_fraction(r0["trades_log"], s)

    y_net_0, y_net_2, y_cnt_0 = {}, {}, {}
    grn0 = grn2 = 0
    for y in YEARS:
        ry0 = _run(*Y_BOUNDS[y], 0.0, False)
        ry2 = _run(*Y_BOUNDS[y], 2.0, False)
        y_net_0[y], y_net_2[y], y_cnt_0[y] = float(ry0["net_af"]), float(ry2["net_af"]), int(ry0["trades"])
        if y_net_0[y] > 0.0: grn0 += 1
        if y_net_2[y] > 0.0: grn2 += 1

    h1_yrs = [2020, 2021] if s == "CLE" else [2017, 2018, 2019, 2020, 2021]
    h1_vals = np.array([y_net_0[y] for y in h1_yrs], dtype=np.float64)
    h1_grn0 = int(sum(1 for y in h1_yrs if y_net_0[y] > 0.0))
    h1_grn2 = int(sum(1 for y in h1_yrs if y_net_2[y] > 0.0))
    h1_act = int(sum(1 for y in h1_yrs if y_cnt_0[y] > 0))
    best_y = max(h1_yrs, key=lambda y: y_net_0[y])
    ex_best_net = float(sum(y_net_0[y] for y in h1_yrs if y != best_y))
    h1_tstat = float(h1_vals.mean() / max(h1_vals.std(), 1.0))

    tr_h1 = int(h1_0["trades"])
    pf_h1_0 = float(h1_0["pf_full"])
    pf_h1_2 = float(h1_2["pf_full"])
    if s == "CLE":
        pass_strict = int(tr_h1 >= 12 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05 and h1_act == 2 and h1_grn0 == 2 and ex_best_net > 0.0)
    else:
        pass_strict = int(tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05 and h1_act >= 4 and h1_grn0 >= 3 and ex_best_net > 0.0)

    is_new = int(fam not in {"N3_DF", "W1_DF", "S1_DF"})
    row = {
        "source": "P17B_CPVT", "is_new_alpha": is_new, "is_dflat_cfg": is_df,
        "strat": sname, "family": fam, "root": s, "label": user_lbl, "live_sym": live_sym, "sector": sector,
        "day_mg": day_mg, "ovn_mg": ovn_mg, "fee": fee, "daily_flat_pct": dflat_pct,
        "tr_h1": tr_h1, "pf_h1_0t": pf_h1_0, "pf_h1_2t": pf_h1_2,
        "net_h1_0t": float(h1_0["net_af"]), "net_h1_2t": float(h1_2["net_af"]),
        "med_sl_h1_usd": med_sl_h1, "h1_green_yrs": h1_grn0, "h1_green_2t": h1_grn2,
        "h1_active_yrs": h1_act, "h1_ex_best_net": ex_best_net, "h1_tstat": h1_tstat,
        "tr_full": int(r0["trades"]), "tr_h2": int(r0["tr_h2"]),
        "pf_full_0t": float(r0["pf_full"]), "pf_full_2t": float(r2["pf_full"]),
        "pf_h2_0t": float(r0["pf_h2"]), "pf_h2_2t": float(r2["pf_h2"]),
        "pf_22_25": float(r0["pf_22_25"]),
        "net_full_0t": float(r0["net_af"]), "net_full_2t": float(r2["net_af"]),
        "green_yrs_0t": grn0, "green_yrs_2t": grn2, "pass_strict": pass_strict,
    }
    for y in YEARS:
        row[f"y{y}"] = y_net_0[y]
        row[f"y{y}_2t"] = y_net_2[y]
    return row


def main():
    t0 = time.time()
    print(f"Building INTRA12 frames & M1 caches for Phase 17B...", flush=True)
    F = l19a.build_frames_ext(INTRA12)
    m1_map = {s: mp.load_m1(s) for s in INTRA12}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps, catalog = build_p17b_preps_and_catalog(F, gmeta, INTRA12)
    print(f"Built {len(catalog)} strategies x {len(INTRA12)} symbols in {time.time() - t0:.1f}s", flush=True)

    rows = []
    for idx, (sname, pkey, fam, cfg) in enumerate(catalog, 1):
        for s in INTRA12:
            rows.append(eval_p17b_cell(sname, fam, s, preps[pkey][s], m1_map[s], cfg))
        print(f"  Evaluated {idx}/{len(catalog)}: {sname} ({time.time() - t0:.1f}s)", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "loop21b_cross_pvt_matrix.csv", index=False)
    shutil.copy2(RES_DIR / "loop21b_cross_pvt_matrix.csv", SCRATCH / "loop21b_cross_pvt_matrix.csv")

    surv = df[df["pass_strict"] == 1].sort_values(["is_new_alpha", "h1_green_yrs", "h1_tstat"], ascending=[False, False, False]).copy()
    surv.to_csv(RES_DIR / "loop21b_cross_pvt_survivors.csv", index=False)
    shutil.copy2(RES_DIR / "loop21b_cross_pvt_survivors.csv", SCRATCH / "loop21b_cross_pvt_survivors.csv")

    print("\n=== 1. PHASE 17B H1->H2 OOS PERSISTENCE BY FAMILY ===")
    for fam, g in df.groupby("family"):
        sr = g[g["pass_strict"] == 1]
        ok = int((sr["pf_h2_2t"] >= 1.05).sum()) if not sr.empty else 0
        print(f"  {fam:<13} tot={len(g):>2} | strict_H1={len(sr):>2} | OOS_H2_2t>=1.05={ok:>2} | med_H1={g['pf_h1_0t'].median():.2f} med_H2={g['pf_h2_0t'].median():.2f} med_flat={g['daily_flat_pct'].median():.1f}%")

    print(f"\n=== 2. STRICT H1 SURVIVORS ({len(surv)} cells; * = new alpha) ===")
    for _, r in surv.iterrows():
        mk = "*" if r["is_new_alpha"] == 1 else " "
        ys = " ".join(f"{r[f'y{y}']:>+5.0f}" for y in YEARS)
        print(
            f" {mk} {r['label']:<4}:{r['strat']:<17} TR1={int(r['tr_h1']):>3} H1={r['pf_h1_0t']:.2f}/{r['pf_h1_2t']:.2f} "
            f"H2={r['pf_h2_0t']:.2f}/{r['pf_h2_2t']:.2f} SL=${r['med_sl_h1_usd']:>4.0f} FL={r['daily_flat_pct']:5.1f}% "
            f"G10={int(r['green_yrs_0t']):>2}/10 | {ys}"
        )

    new_surv = surv[surv["is_new_alpha"] == 1]
    n_new_oos = int((new_surv["pf_h2_2t"] >= 1.05).sum()) if not new_surv.empty else 0
    print(f"\nPhase 17B complete in {time.time() - t0:.1f}s | total_strict={len(surv)} | NEW_strict={len(new_surv)} | NEW_OOS_H2_2t>=1.05={n_new_oos}")


if __name__ == "__main__":
    main()
