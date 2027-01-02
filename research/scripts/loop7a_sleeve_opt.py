#!/usr/bin/env python3
"""Phase 7 Loop 7A: Independent optimization of 5 uncorrelated strategy sleeves across ALL 8 symbols.
Selection uses STRICTLY H1-only score (zero H2 peeking!)."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import sr_tl_lib as st
import opt_engine as oe

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS


def _prev(arr: np.ndarray) -> np.ndarray:
    out = np.empty_like(arr)
    out[0] = np.nan
    out[1:] = arr[:-1]
    return out


def _fresh_h4_event(h_open_time: np.ndarray, sig: np.ndarray) -> np.ndarray:
    is_new = np.ones(len(sig), dtype=bool)
    if len(sig) > 1:
        is_new[1:] = (h_open_time[1:] != h_open_time[:-1])
    return np.where(is_new, sig, 0).astype(np.int8)


def _add_extra_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    atr = df["atr"].to_numpy(dtype=np.float64)
    atr_ma50 = pd.Series(atr).rolling(50, min_periods=25).mean().to_numpy()
    df["atr_ratio"] = np.where(np.isfinite(atr_ma50) & (atr_ma50 > 0), atr / atr_ma50, 1.0)
    sma20 = df["sma20"].to_numpy(dtype=np.float64)
    df["kelt25_lo"] = sma20 - 2.5 * atr
    df["kelt25_hi"] = sma20 + 2.5 * atr
    # Consecutive down/up candle streak length for A_N2_SMA50
    o = df["o"].to_numpy(dtype=np.float64)
    c = df["c"].to_numpy(dtype=np.float64)
    col = np.sign(c - o).astype(np.int8)
    rl = np.zeros(len(c), dtype=np.int16)
    for k in range(len(c)):
        if col[k] != 0:
            rl[k] = rl[k - 1] + 1 if (k > 0 and col[k - 1] == col[k]) else 1
    df["col"] = col
    df["rl"] = rl
    return df


def build_all_frames():
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    d1 = {s: _add_extra_cols(l5.build_tf_frame(s, "D1", dmaps[s])) for s in SYMBOLS}
    h4_base = {s: _add_extra_cols(l5.build_tf_frame(s, "H4", dmaps[s])) for s in SYMBOLS}
    h4_lr3 = {s: st.add_causal_trendlines(st.add_causal_sr_zones(h4_base[s], left=3, right=3), left=3, right=3) for s in SYMBOLS}
    h4_lr5 = {s: st.add_causal_trendlines(st.add_causal_sr_zones(h4_base[s], left=5, right=5), left=5, right=5) for s in SYMBOLS}
    h1 = {s: _add_extra_cols(l5.build_tf_frame(s, "H1", dmaps[s])) for s in SYMBOLS}
    m30 = {s: _add_extra_cols(l5.build_tf_frame(s, "M30", dmaps[s])) for s in SYMBOLS}

    # Add h_atr_ratio to H4 frames for merge_h4_sr_tl_to_ltf convenience via extra dict merge
    merged_h4_m30_lr3 = {s: _attach_h_atrr(st.merge_h4_sr_tl_to_ltf(m30[s], h4_lr3[s]), h4_lr3[s]) for s in SYMBOLS}
    merged_h4_m30_lr5 = {s: _attach_h_atrr(st.merge_h4_sr_tl_to_ltf(m30[s], h4_lr5[s]), h4_lr5[s]) for s in SYMBOLS}
    merged_h4_h1_lr3 = {s: _attach_h_atrr(st.merge_h4_sr_tl_to_ltf(h1[s], h4_lr3[s]), h4_lr3[s]) for s in SYMBOLS}
    merged_h4_h1_lr5 = {s: _attach_h_atrr(st.merge_h4_sr_tl_to_ltf(h1[s], h4_lr5[s]), h4_lr5[s]) for s in SYMBOLS}
    merged_d1_h1 = {s: l5.merge_htf_to_ltf(h1[s], d1[s]) for s in SYMBOLS}
    merged_d1_m30 = {s: l5.merge_htf_to_ltf(m30[s], d1[s]) for s in SYMBOLS}
    merged_d1_h4 = {s: _attach_h4_srtl_to_d1h4(l5.merge_htf_to_ltf(h4_lr3[s], d1[s]), h4_lr3[s]) for s in SYMBOLS}

    return {
        "d1": d1, "h4_lr3": h4_lr3, "h4_lr5": h4_lr5, "h1": h1, "m30": m30,
        "h4_m30_lr3": merged_h4_m30_lr3, "h4_m30_lr5": merged_h4_m30_lr5,
        "h4_h1_lr3": merged_h4_h1_lr3, "h4_h1_lr5": merged_h4_h1_lr5,
        "d1_h1": merged_d1_h1, "d1_m30": merged_d1_m30, "d1_h4": merged_d1_h4,
    }


def _attach_h_atrr(merged: pd.DataFrame, h4_df: pd.DataFrame) -> pd.DataFrame:
    aux = h4_df[["close_time", "atr_ratio"]].rename(columns={"close_time": "h_close_time", "atr_ratio": "h_atr_ratio"})
    return merged.merge(aux, on="h_close_time", how="left")


def _attach_h4_srtl_to_d1h4(merged: pd.DataFrame, h4_df: pd.DataFrame) -> pd.DataFrame:
    cols = ["sr_break", "sr_break_cnt", "tl_break", "vr"]
    for col in cols:
        merged[col] = h4_df[col].to_numpy()
    return merged


def run_s1_tl_break(F: dict) -> list:
    slv = "S1_H4_TL_BREAK"
    rows = []
    # (sid, ltf_n, lr, buf, gate, sess, exit_kind, slm, tpm, hold_h4, be_r, trail_m, cap)
    cfgs = [
        ("BASE_M30_LR3_SMA_H6",        "M30", 3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_BUF20_SMA_H6",       "M30", 3, 0.20, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_BUF35_SMA_H6",       "M30", 3, 0.35, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR5_SMA_H6",             "M30", 5, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_EMA50_H6",           "M30", 3, 0.25, "EMA50",     "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_SMA_ER15_H6",        "M30", 3, 0.25, "SMA_ER15",  "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_SMA_ATRC_H6",        "M30", 3, 0.25, "SMA_ATRC",  "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_SMA_EUUS_H6",        "M30", 3, 0.25, "SMA",       "EU_US", "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_SMA_24H_H6",         "M30", 3, 0.25, "SMA",       "24H",   "FIXED",  1.00, None,  6, None, None, None),
        ("M30_LR3_SMA_H8",             "M30", 3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None,  8, None, None, None),
        ("M30_LR3_SMA_H12",            "M30", 3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None, 12, None, None, None),
        ("M30_LR3_SMA_BE1_H12",        "M30", 3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None, 12,  1.0, None, None),
        ("M30_LR3_SMA_TRL15_H18",      "M30", 3, 0.25, "SMA",       "ACT",   "TRAIL_ONLY", 1.00, None, 18, 1.0, 1.5, None),
        ("M30_LR3_SMA_TP2_SL1",        "M30", 3, 0.25, "SMA",       "ACT",   "TP_SL",  1.00, 2.00, 12, None, None, None),
        ("M30_LR3_SMA_TP3_SL1",        "M30", 3, 0.25, "SMA",       "ACT",   "TP_SL",  1.00, 3.00, 18, None, None, None),
        ("M30_LR3_SMA_H6_C20",         "M30", 3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, 0.20),
        ("M30_LR3_SMA_H6_C15",         "M30", 3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, 0.15),
        ("H1_LR3_SMA_24H_H6",          "H1",  3, 0.25, "SMA",       "24H",   "FIXED",  1.00, None,  6, None, None, None),
        ("H1_LR3_SMA_EUUS_H6",         "H1",  3, 0.25, "SMA",       "EU_US", "FIXED",  1.00, None,  6, None, None, None),
        ("H1_LR3_SMA_ACT_H6",          "H1",  3, 0.25, "SMA",       "ACT",   "FIXED",  1.00, None,  6, None, None, None),
        ("H1_LR5_SMA_24H_H6",          "H1",  5, 0.25, "SMA",       "24H",   "FIXED",  1.00, None,  6, None, None, None),
        ("H1_LR3_SMA_24H_BE1_H12",     "H1",  3, 0.25, "SMA",       "24H",   "FIXED",  1.00, None, 12,  1.0, None, None),
        ("H1_LR3_SMA_24H_TRL15_H18",   "H1",  3, 0.25, "SMA",       "24H",   "TRAIL_ONLY", 1.00, None, 18, 1.0, 1.5, None),
        ("H1_LR3_SMA_24H_H6_C15",      "H1",  3, 0.25, "SMA",       "24H",   "FIXED",  1.00, None,  6, None, None, 0.15),
    ]
    for sym in SYMBOLS:
        for sid, ltf_n, lr, buf, gate, sess, ek, slm, tpm, h4h, be_r, trl_m, cap in cfgs:
            key = f"h4_{ltf_n.lower()}_lr{lr}"
            m = F[key][sym]
            c = m["c"].to_numpy()
            cp = _prev(c)
            hc, hatr, hs200 = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_sma200"].to_numpy()
            hema, her, hatrr = m["h_ema50_up"].to_numpy(), m["h_er20"].to_numpy(), m["h_atr_ratio"].to_numpy()
            tsup, tres = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
            ha_ok = np.isfinite(hatr) & (hatr > 0)
            up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + buf * hatr)
            dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - buf * hatr)
            raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
            if gate == "SMA":
                g_u = np.isfinite(hs200) & (hc > hs200)
                g_d = np.isfinite(hs200) & (hc < hs200)
            elif gate == "EMA50":
                g_u, g_d = (hema == 1), (hema == -1)
            elif gate == "SMA_ER15":
                g_u = np.isfinite(hs200) & (hc > hs200) & np.isfinite(her) & (her >= 0.15)
                g_d = np.isfinite(hs200) & (hc < hs200) & np.isfinite(her) & (her >= 0.15)
            elif gate == "SMA_ATRC":
                g_u = np.isfinite(hs200) & (hc > hs200) & (hatrr <= 1.6)
                g_d = np.isfinite(hs200) & (hc < hs200) & (hatrr <= 1.6)
            else:
                raise KeyError(gate)
            sig = np.where((g_u & (raw == 1)) | (g_d & (raw == -1)), raw, 0).astype(np.int8)
            tp_a = (tpm * hatr) if tpm is not None else None
            tr_a = (trl_m * hatr) if trl_m is not None else None
            rows.append(oe.sim_sleeve(m, sym, f"H4->{ltf_n}", slv, sid, sig, ek, slm * hatr, tp_a,
                                      st.get_max_hold(ltf_n, h4h), 1, sess, cap, be_r, tr_a))
    return rows


def run_s2_sr_break(F: dict) -> list:
    slv = "S2_H4_SR_BREAK"
    rows = []
    # (sid, mode, sess, ek, slm, tpm, h4h, be_r, trl_m, cap)
    cfgs = [
        ("BASE_H1_FH4_SR_HV13_TP2",    "FH4_SR_HV",   "24H",   "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H1_FH4_SR_HV13_L_TP2",       "FH4_SR_HV_L", "24H",   "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H1_FH4_SR_HV13_SMA_TP2",     "FH4_SR_HV_S", "24H",   "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H1_FH4_SR_HV13_ACT_TP2",     "FH4_SR_HV",   "ACT",   "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H1_FH4_SR_HV13_EUUS_TP2",    "FH4_SR_HV",   "EU_US", "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H1_FH4_SR_HV13_TP3_SL1.5",   "FH4_SR_HV",   "24H",   "TP_SL",      1.5, 3.0, 18, None, None, None),
        ("H1_FH4_SR_HV13_BE1_TP3",     "FH4_SR_HV",   "24H",   "TP_SL",      1.0, 3.0, 18,  1.0, None, None),
        ("H1_FH4_SR_HV13_TRL15_H12",   "FH4_SR_HV",   "24H",   "TRAIL_ONLY", 1.0, None, 12, 1.0, 1.5, None),
        ("H1_FH4_SR_HV13_HOLD6",       "FH4_SR_HV",   "24H",   "FIXED",      1.0, None,  6, None, None, None),
        ("H1_FH4_SR_HV13_TP2_C15",     "FH4_SR_HV",   "24H",   "TP_SL",      1.0, 2.0, 12, None, None, 0.15),
        ("H1_LTF_SR_DBRK_HV_TP2",      "DBRK_HV",     "24H",   "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H1_LTF_SR_DBRK_HV_EUUS",     "DBRK_HV",     "EU_US", "TP_SL",      1.0, 2.0, 12, None, None, None),
        ("H4_SR_HV13_TP2_SL1",         "H4_SR_HV",    "24H",   "TP_SL",      1.0, 2.0,  6, None, None, None),
        ("H4_SR_HV13_TP3_SL1.5",       "H4_SR_HV",    "24H",   "TP_SL",      1.5, 3.0, 12, None, None, None),
        ("H4_SR_HV13_BE1_TP3",         "H4_SR_HV",    "24H",   "TP_SL",      1.0, 3.0, 12,  1.0, None, None),
        ("H4_SR_HV13_TRL15_H12",       "H4_SR_HV",    "24H",   "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, None),
        ("H4_SR_HV13_HOLD6",           "H4_SR_HV",    "24H",   "FIXED",      1.0, None,  6, None, None, None),
        ("H4_SR_HV13_TP2_C15",         "H4_SR_HV",    "24H",   "TP_SL",      1.0, 2.0,  6, None, None, 0.15),
        ("H4_SRTL_HV13_B_TP3",         "H4_SRTL_B",   "24H",   "TP_SL",      1.5, 3.0, 12, None, None, None),
        ("H4_SRTL_HV13_L_TP3",         "H4_SRTL_L",   "24H",   "TP_SL",      1.5, 3.0, 12, None, None, None),
        ("H4_SRTL_HV13_L_BE1_TP3",     "H4_SRTL_L",   "24H",   "TP_SL",      1.5, 3.0, 18,  1.0, None, None),
        ("H4_SRTL_HV13_L_C15",         "H4_SRTL_L",   "24H",   "TP_SL",      1.5, 3.0, 12, None, None, 0.15),
        ("H4_SR_CNT2_HV_HOLD12",       "H4_SR_C2HV",  "24H",   "FIXED",      1.5, None, 12, None, None, None),
        ("H4_SR_CNT3_HOLD12_SL2",      "H4_SR_C3",    "24H",   "FIXED",      2.0, None, 12, None, None, None),
        ("H4_SR_CNT3_HOLD12_C15",      "H4_SR_C3",    "24H",   "FIXED",      2.0, None, 12, None, None, 0.15),
    ]
    for sym in SYMBOLS:
        mh1 = F["h4_h1_lr3"][sym]
        h4 = F["h4_lr3"][sym]
        # Precompute H1 signals
        hot, hvr, hc, hs200 = mh1["h_open_time"].to_numpy(), mh1["h_vr"].to_numpy(), mh1["h_c"].to_numpy(), mh1["h_sma200"].to_numpy()
        hatr = mh1["h_atr"].to_numpy()
        hsrb = mh1["h_sr_break"].to_numpy()
        fh_sr_hv = _fresh_h4_event(hot, np.where(np.isfinite(hvr) & (hvr >= 1.3), hsrb, 0).astype(np.int8))
        c1, vr1 = mh1["c"].to_numpy(), mh1["vr"].to_numpy()
        cp1 = _prev(c1)
        hsr_res, hsr_sup = mh1["h_sr_res_px"].to_numpy(), mh1["h_sr_sup_px"].to_numpy()
        ha1 = np.isfinite(hatr) & (hatr > 0)
        dbrk_u = ha1 & np.isfinite(hsr_res) & np.isfinite(cp1) & (cp1 <= hsr_res + 0.15 * hatr) & (c1 > hsr_res + 0.25 * hatr)
        dbrk_d = ha1 & np.isfinite(hsr_sup) & np.isfinite(cp1) & (cp1 >= hsr_sup - 0.15 * hatr) & (c1 < hsr_sup - 0.25 * hatr)
        dbrk_hv = np.where(np.isfinite(vr1) & (vr1 >= 1.3), np.where(dbrk_u & ~dbrk_d, 1, np.where(dbrk_d & ~dbrk_u, -1, 0)), 0).astype(np.int8)

        # Precompute H4 signals
        a4, vr4 = h4["atr"].to_numpy(), h4["vr"].to_numpy()
        srb4, srbt4, tlb4 = h4["sr_break"].to_numpy(), h4["sr_break_cnt"].to_numpy(), h4["tl_break"].to_numpy()
        hv4 = np.isfinite(vr4) & (vr4 >= 1.3)
        h4_sr_hv = np.where(hv4, srb4, 0).astype(np.int8)
        h4_srtl = np.where((tlb4 != 0) & hv4, tlb4, np.where((srb4 != 0) & hv4, srb4, 0)).astype(np.int8)

        for sid, mode, sess, ek, slm, tpm, h4h, be_r, trl_m, cap in cfgs:
            if mode.startswith("FH4_") or mode == "DBRK_HV":
                m, pair, ltf_n, ad = mh1, "H4->H1", "H1", hatr
                if mode == "FH4_SR_HV":
                    sig = fh_sr_hv
                elif mode == "FH4_SR_HV_L":
                    sig = np.where(fh_sr_hv == 1, 1, 0).astype(np.int8)
                elif mode == "FH4_SR_HV_S":
                    sig = np.where((np.isfinite(hs200) & (hc > hs200) & (fh_sr_hv == 1)) | (np.isfinite(hs200) & (hc < hs200) & (fh_sr_hv == -1)), fh_sr_hv, 0).astype(np.int8)
                else:
                    sig = dbrk_hv
            else:
                m, pair, ltf_n, ad = h4, "H4", "H4", a4
                if mode == "H4_SR_HV":
                    sig = h4_sr_hv
                elif mode == "H4_SRTL_B":
                    sig = h4_srtl
                elif mode == "H4_SRTL_L":
                    sig = np.where(h4_srtl == 1, 1, 0).astype(np.int8)
                elif mode == "H4_SR_C2HV":
                    sig = np.where(hv4 & (srbt4 >= 2), srb4, 0).astype(np.int8)
                elif mode == "H4_SR_C3":
                    sig = np.where(srbt4 >= 3, srb4, 0).astype(np.int8)
                else:
                    raise KeyError(mode)
            tp_a = (tpm * ad) if tpm is not None else None
            tr_a = (trl_m * ad) if trl_m is not None else None
            rows.append(oe.sim_sleeve(m, sym, pair, slv, sid, sig, ek, slm * ad, tp_a,
                                      st.get_max_hold(ltf_n, h4h), 1, sess, cap, be_r, tr_a))
    return rows


def run_s3_d1_dip(F: dict) -> list:
    slv = "S3_D1_DIP_SNIPER"
    rows = []
    # (sid, ltf_n, setup, clv_th, sess, ek, sl_ref, slm, tpm, hold_h, be_r, trl_m, cap)
    cfgs = [
        ("BASE_H1_DRSI15_L_TP15D",      "H1",  "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DRSI20_L_TP15D",           "H1",  "DRSI20_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DKELT15_L_TP15D",          "H1",  "DKELT15_L", 0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DRSI_OR_KELT_L_TP15D",     "H1",  "OR_L",      0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DRSI15_B_TP15D",           "H1",  "DRSI15_B",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DRSI15_L_CLV0_TP15D",      "H1",  "DRSI15_L",  0.0, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DRSI15_L_24H_TP15D",       "H1",  "DRSI15_L",  0.2, "24H", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("H1_DRSI15_L_TP20D",           "H1",  "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 2.00, 48, None, None, None),
        ("H1_DRSI15_L_BE1_TP20D",       "H1",  "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 2.00, 72,  1.0, None, None),
        ("H1_DRSI15_L_TRL075D_H72",     "H1",  "DRSI15_L",  0.2, "ACT", "TRAIL_ONLY", "D", 0.75, None, 72,  1.0, 0.75, None),
        ("H1_DRSI15_L_FP_SL3L",         "H1",  "DRSI15_L",  0.2, "ACT", "FIRSTP",     "L", 3.00, None, 48, None, None, None),
        ("H1_DRSI15_L_TP15D_C20",       "H1",  "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, 0.20),
        ("H1_DRSI15_L_TP15D_C15",       "H1",  "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, 0.15),
        ("H1_OR_L_TP20D_C15",           "H1",  "OR_L",      0.2, "ACT", "TP_SL",      "D", 0.75, 2.00, 48, None, None, 0.15),
        ("H1_OR_L_BE1_TP20D",           "H1",  "OR_L",      0.2, "ACT", "TP_SL",      "D", 0.75, 2.00, 72,  1.0, None, None),
        ("M30_DRSI15_L_TP15D",          "M30", "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("M30_DKELT15_L_FP_SL3L",       "M30", "DKELT15_L", 0.2, "ACT", "FIRSTP",     "L", 3.00, None, 48, None, None, None),
        ("M30_OR_L_TP15D",              "M30", "OR_L",      0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
        ("M30_OR_L_FP_SL3L",            "M30", "OR_L",      0.2, "ACT", "FIRSTP",     "L", 3.00, None, 48, None, None, None),
        ("M30_DRSI15_L_TP15D_C15",      "M30", "DRSI15_L",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, 0.15),
        ("M30_DRSI15_B_TP15D_C15",      "M30", "DRSI15_B",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, 0.15),
        ("H1_DRSI15_B_TP15D_C15",       "H1",  "DRSI15_B",  0.2, "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, 0.15),
    ]
    for sym in SYMBOLS:
        for sid, ltf_n, setup, clv_th, sess, ek, sl_ref, slm, tpm, hold_h, be_r, trl_m, cap in cfgs:
            m = F[f"d1_{ltf_n.lower()}"][sym]
            bph = int(60 / st.TF_MINUTES[ltf_n])
            mh = hold_h * bph
            min_fp = 4 * bph
            c, lclv, lph, lpl = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
            latr = m["atr"].to_numpy()
            hc, hs200, hatr, hrsi = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy(), m["h_rsi2"].to_numpy()
            hk15_lo, hk15_hi = m["h_kelt15_lo"].to_numpy(), m["h_kelt15_hi"].to_numpy()
            h_up = np.isfinite(hs200) & (hc > hs200)
            h_dn = np.isfinite(hs200) & (hc < hs200)
            tu = (c > lph) & np.isfinite(lclv) & (lclv > clv_th)
            td = (c < lpl) & np.isfinite(lclv) & (lclv < -clv_th)
            if setup == "DRSI15_L":
                su, sd = h_up & np.isfinite(hrsi) & (hrsi < 15), np.zeros(len(c), bool)
            elif setup == "DRSI20_L":
                su, sd = h_up & np.isfinite(hrsi) & (hrsi < 20), np.zeros(len(c), bool)
            elif setup == "DKELT15_L":
                su, sd = h_up & np.isfinite(hk15_lo) & (hc < hk15_lo), np.zeros(len(c), bool)
            elif setup == "OR_L":
                su, sd = h_up & ((np.isfinite(hrsi) & (hrsi < 15)) | (np.isfinite(hk15_lo) & (hc < hk15_lo))), np.zeros(len(c), bool)
            elif setup == "DRSI15_B":
                su, sd = h_up & np.isfinite(hrsi) & (hrsi < 15), h_dn & np.isfinite(hrsi) & (hrsi > 85)
            else:
                raise KeyError(setup)
            sig = np.where(su & tu, 1, np.where(sd & td, -1, 0)).astype(np.int8)
            base_a = hatr if sl_ref == "D" else latr
            tp_a = (tpm * hatr) if tpm is not None else None
            tr_a = (trl_m * hatr) if trl_m is not None else None
            rows.append(oe.sim_sleeve(m, sym, f"D1->{ltf_n}", slv, sid, sig, ek, slm * base_a, tp_a,
                                      mh, min_fp, sess, cap, be_r, tr_a))
    return rows


def run_s4_d1_regime(F: dict) -> list:
    slv = "S4_D1_REGIME_BO"
    rows = []
    # (sid, er_hi, er_lo, tr_mode, ch_mode, ek, slm, tpm, h4h, be_r, trl_m, cap)
    cfgs = [
        ("BASE_ER2520_BO_TP2",         0.25, 0.20, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2818_BO_TP2",              0.28, 0.18, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2218_BO_TP2",              0.22, 0.18, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2520_BO_TP2.5",            0.25, 0.20, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.5, 10, None, None, None),
        ("ER2520_BO_TP3",              0.25, 0.20, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 3.0, 12, None, None, None),
        ("ER2520_BO_BE1_TP2.5",        0.25, 0.20, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.5, 12,  1.0, None, None),
        ("ER2520_BO_TRL15_H12",        0.25, 0.20, "BO_HV",     "BO_LV",    "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, None),
        ("ER2520_BO_FIRSTP",           0.25, 0.20, "BO_HV",     "BO_LV",    "FIRSTP",     1.5, None,  6, None, None, None),
        ("ER2520_BO_TP2_C20",          0.25, 0.20, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, 0.20),
        ("ER2520_BO_TP2_C15",          0.25, 0.20, "BO_HV",     "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, 0.15),
        ("ER2520_BO_OR_SR_TP2",        0.25, 0.20, "BO_OR_SR",  "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2520_BO_OR_TL_TP2",        0.25, 0.20, "BO_OR_TL",  "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2520_SRTL_TP2",            0.25, 0.20, "SRTL_HV",   "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2520_SRTL_TP3",            0.25, 0.20, "SRTL_HV",   "BO_LV",    "TP_SL",      1.5, 3.0, 12, None, None, None),
        ("ER2520_SRTL_BE1_TP2.5",      0.25, 0.20, "SRTL_HV",   "BO_LV",    "TP_SL",      1.5, 2.5, 12,  1.0, None, None),
        ("ER2520_BO_LVKELT_TP2",       0.25, 0.20, "BO_HV",     "LV_KELT2", "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2520_BO_OR_TL_LVK_TP2",    0.25, 0.20, "BO_OR_TL",  "LV_KELT2", "TP_SL",      1.5, 2.0,  6, None, None, None),
        ("ER2520_BO_OR_SR_TP2_C15",    0.25, 0.20, "BO_OR_SR",  "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, 0.15),
        ("ER2520_BO_OR_TL_TP2_C15",    0.25, 0.20, "BO_OR_TL",  "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, 0.15),
        ("ER2520_SRTL_TP2_C15",        0.25, 0.20, "SRTL_HV",   "BO_LV",    "TP_SL",      1.5, 2.0,  6, None, None, 0.15),
        ("ER2520_BO_TRL15_H12_C15",    0.25, 0.20, "BO_HV",     "BO_LV",    "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, 0.15),
        ("ER2218_BO_OR_TL_TP2.5_C15",  0.22, 0.18, "BO_OR_TL",  "BO_LV",    "TP_SL",      1.5, 2.5, 10, None, None, 0.15),
    ]
    for sym in SYMBOLS:
        m = F["d1_h4"][sym]
        c, atr, vr = m["c"].to_numpy(), m["atr"].to_numpy(), m["vr"].to_numpy()
        hc, hs200, her = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_er20"].to_numpy()
        bo_hv, bo_lv = m["bo_hv"].to_numpy(), m["bo_lv_fade"].to_numpy()
        srb, tlb = m["sr_break"].to_numpy(), m["tl_break"].to_numpy()
        lk2_lo, lk2_hi = m["kelt2_lo"].to_numpy(), m["kelt2_hi"].to_numpy()
        hv13 = np.isfinite(vr) & (vr >= 1.3)
        htf_up = np.isfinite(hs200) & (hc > hs200)
        htf_dn = np.isfinite(hs200) & (hc < hs200)
        sr_hv = np.where(hv13, srb, 0).astype(np.int8)
        tl_hv = np.where(hv13, tlb, 0).astype(np.int8)

        for sid, erh, erl, trm, chm, ek, slm, tpm, h4h, be_r, trl_m, cap in cfgs:
            tr_reg = np.isfinite(her) & (her >= erh)
            ch_reg = np.isfinite(her) & (her < erl)
            if trm == "BO_HV":
                tb = bo_hv
            elif trm == "BO_OR_SR":
                tb = np.where(bo_hv != 0, bo_hv, sr_hv)
            elif trm == "BO_OR_TL":
                tb = np.where(bo_hv != 0, bo_hv, tl_hv)
            else:
                tb = np.where(tl_hv != 0, tl_hv, sr_hv)

            sig = np.zeros(len(c), dtype=np.int8)
            sig[tr_reg & htf_up & (tb == 1)] = 1
            sig[tr_reg & htf_dn & (tb == -1)] = -1
            if chm == "BO_LV":
                sig[ch_reg & (bo_lv != 0)] = bo_lv[ch_reg & (bo_lv != 0)]
            else:
                k_sig = np.where(np.isfinite(lk2_lo) & (c < lk2_lo), 1, np.where(np.isfinite(lk2_hi) & (c > lk2_hi), -1, 0)).astype(np.int8)
                cb = np.where(bo_lv != 0, bo_lv, k_sig)
                sig[ch_reg & (cb != 0)] = cb[ch_reg & (cb != 0)]

            tp_a = (tpm * atr) if tpm is not None else None
            tr_a = (trl_m * atr) if trl_m is not None else None
            rows.append(oe.sim_sleeve(m, sym, "D1->H4", slv, sid, sig, ek, slm * atr, tp_a,
                                      h4h, 1, "24H", cap, be_r, tr_a))
    return rows


def run_s5_d1_div(F: dict) -> list:
    slv = "S5_D1_DIVERSIFIER"
    rows = []
    # (sid, family, p1, ek, slm, tpm, mh, be_r, cap)
    cfgs = [
        ("BASE_PVT60_FP",          "PVT",   60.0, "FIRSTP", 1.5, None, 10, None, None),
        ("PVT60_FP_C15",           "PVT",   60.0, "FIRSTP", 1.5, None, 10, None, 0.15),
        ("PVT55_FP",               "PVT",   55.0, "FIRSTP", 1.5, None, 10, None, None),
        ("PVT55_TP2",              "PVT",   55.0, "TP_SL",  1.5, 2.0,  10, None, None),
        ("PVT50_FP",               "PVT",   50.0, "FIRSTP", 1.5, None, 10, None, None),
        ("PVT50_TP2",              "PVT",   50.0, "TP_SL",  1.5, 2.0,  10, None, None),
        ("PVT50_TP2_C15",          "PVT",   50.0, "TP_SL",  1.5, 2.0,  10, None, 0.15),
        ("PVT50_BE1_TP2.5",        "PVT",   50.0, "TP_SL",  1.5, 2.5,  15,  1.0, None),
        ("PVT55_BE1_TP2.5",        "PVT",   55.0, "TP_SL",  1.5, 2.5,  15,  1.0, None),
        ("BASE_KELT25_B_SMA5",     "KELT",   2.5, "SMA5",   1.5, None, 15, None, None),
        ("KELT25_B_SMA5_SL2",      "KELT",   2.5, "SMA5",   2.0, None, 15, None, None),
        ("KELT25_B_FP_SL1.5",      "KELT",   2.5, "FIRSTP", 1.5, None, 10, None, None),
        ("KELT25_B_BE1_SMA5",      "KELT",   2.5, "SMA5",   1.5, None, 15,  1.0, None),
        ("KELT25_B_SMA5_C15",      "KELT",   2.5, "SMA5",   1.5, None, 15, None, 0.15),
        ("KELT20_B_FP_SL2",        "KELT",   2.0, "FIRSTP", 2.0, None, 10, None, None),
        ("KELT20_B_FP_SL2_C15",    "KELT",   2.0, "FIRSTP", 2.0, None, 10, None, 0.15),
        ("KELT20_B_SMA5_SL1.5",    "KELT",   2.0, "SMA5",   1.5, None, 15, None, None),
        ("KELT20_B_BE1_SMA5",      "KELT",   2.0, "SMA5",   2.0, None, 15,  1.0, None),
        ("A_N2_SMA50_SL2_H1",      "A_N2",   2.0, "FIXED",  2.0, None,  1, None, None),
        ("A_N2_SMA50_SL1.5_H1",    "A_N2",   2.0, "FIXED",  1.5, None,  1, None, None),
        ("A_N2_SMA50_SL2_FP",      "A_N2",   2.0, "FIRSTP", 2.0, None,  5, None, None),
        ("A_N2_SMA50_SL1.5_H1_C15","A_N2",   2.0, "FIXED",  1.5, None,  1, None, 0.15),
    ]
    for sym in SYMBOLS:
        df = F["d1"][sym]
        c, atr = df["c"].to_numpy(), df["atr"].to_numpy()
        pvt, s50, s200 = df["pvt_eq"].to_numpy(), df["sma50"].to_numpy(), df["sma200"].to_numpy()
        k20_lo, k20_hi = df["kelt2_lo"].to_numpy(), df["kelt2_hi"].to_numpy()
        k25_lo, k25_hi = df["kelt25_lo"].to_numpy(), df["kelt25_hi"].to_numpy()
        col, rl = df["col"].to_numpy(), df["rl"].to_numpy()
        up = np.isfinite(s200) & (c > s200)
        dn = np.isfinite(s200) & (c < s200)

        for sid, fam, p1, ek, slm, tpm, mh, be_r, cap in cfgs:
            if fam == "PVT":
                sig = np.where(np.isfinite(pvt) & (pvt >= p1), 1, np.where(np.isfinite(pvt) & (pvt <= -p1), -1, 0)).astype(np.int8)
            elif fam == "KELT":
                lo = k25_lo if p1 == 2.5 else k20_lo
                hi = k25_hi if p1 == 2.5 else k20_hi
                sig = np.where(up & np.isfinite(lo) & (c < lo), 1, np.where(dn & np.isfinite(hi) & (c > hi), -1, 0)).astype(np.int8)
            else:
                sig = np.where(np.isfinite(s50) & (c > s50) & (col == -1) & (rl == 2), 1, 0).astype(np.int8)
            tp_a = (tpm * atr) if tpm is not None else None
            rows.append(oe.sim_sleeve(df, sym, "D1", slv, sid, sig, ek, slm * atr, tp_a, mh, 1, "24H", cap, be_r, None))
    return rows


def main():
    t0 = time.time()
    F = build_all_frames()
    print(f"Loaded & built all frames (D1/H4-LR3/H4-LR5/H1/M30 + merges) in {time.time() - t0:.1f}s", flush=True)

    all_rows = []
    for name, fn in [
        ("S1_H4_TL_BREAK", run_s1_tl_break),
        ("S2_H4_SR_BREAK", run_s2_sr_break),
        ("S3_D1_DIP_SNIPER", run_s3_d1_dip),
        ("S4_D1_REGIME_BO", run_s4_d1_regime),
        ("S5_D1_DIVERSIFIER", run_s5_d1_div),
    ]:
        ts = time.time()
        rr = fn(F)
        all_rows.extend(rr)
        print(f"Loop 7A {name:<20} done in {time.time() - ts:.1f}s ({len(rr)} sym-runs)", flush=True)

    ps = pd.DataFrame(all_rows)
    ps.to_csv(OUT_DIR / "loop7a_per_symbol.csv", index=False)
    summ = oe.agg_sleeve(ps, "ALL8")
    summ.to_csv(OUT_DIR / "loop7a_sleeve_opt_summary.csv", index=False)

    cols = ["strategy_id", "pair", "trades", "tr_yr", "tr_yr_sym", "wr_pct", "h1_score",
            "pf_h1", "pf_h2_oos", "pf_oos_22_25", "pf_ex26", "pf_full", "pf_2x",
            "net_full", "syms_prof", "syms_both", "syms_surv"]
    lines = [f"=== LOOP 7A COMPLETE in {time.time() - t0:.1f}s | {len(ps)} sym-runs | {len(summ)} variants (ALL8) ==="]
    lines.append("Selection rule: STRICTLY H1-only h1_score (zero H2 peeking!). Baselines shown alongside top 5 H1-ranked:")

    for slv in ("S1_H4_TL_BREAK", "S2_H4_SR_BREAK", "S3_D1_DIP_SNIPER", "S4_D1_REGIME_BO", "S5_D1_DIVERSIFIER"):
        sub = summ[summ.sleeve == slv].copy()
        base = sub[sub.strategy_id.str.startswith("BASE_")]
        top = sub.sort_values("h1_score", ascending=False).head(6)
        show = pd.concat([base, top]).drop_duplicates(subset=["strategy_id"])
        lines.append(f"\n[{slv}] ({len(sub)} variants)")
        lines.append(show[cols].to_string(index=False))

    txt = "\n".join(lines)
    (OUT_DIR / "loop7a_output.txt").write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
