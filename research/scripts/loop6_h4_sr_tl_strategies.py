#!/usr/bin/env python3
"""Phase 6 Loop 6B: Full H4-Base single-TF & MTF strategy sweep for causal S/R
(touches -> breaks -> retests -> fake-breaks), Pivot Trendlines, Rolling Envelope,
Unified Regime Touches-to-Breaks, and H4-Base Sniper ports."""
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

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
FOCUS6 = ["GCE", "SIE", "CLE", "CPE", "NGE", "PLE"]
FOCUS4 = ["GCE", "SIE", "CLE", "CPE"]


def agg_scope_yr(df: pd.DataFrame, scope: str) -> pd.DataFrame:
    out = []
    for (fam, pair, sid), g in df.groupby(["family", "pair", "strategy_id"], sort=False):
        tr = int(g["trades"].sum())
        tr_yr = float(g["tr_yr"].sum())
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        gpx, glx = float(g["gp_ex26"].sum()), float(g["gl_ex26"].sum())
        gpox, glox = float(g["gp_ox"].sum()), float(g["gl_ox"].sum())
        n_s = len(g)
        out.append({
            "scope": scope, "family": fam, "pair": pair, "strategy_id": sid,
            "trades": tr, "tr_yr": round(tr_yr, 1), "tr_yr_sym": round(tr_yr / max(n_s, 1), 1),
            "tr_h1": int(g["tr_h1"].sum()), "tr_h2": int(g["tr_h2"].sum()),
            "wr_pct": round(100.0 * int(g["wins"].sum()) / max(tr, 1), 1),
            "pf_full": round(gp / gl, 3) if gl > 0 else 0.0,
            "pf_h1": round(gp1 / gl1, 3) if gl1 > 0 else 0.0,
            "pf_h2_oos": round(gp2 / gl2, 3) if gl2 > 0 else 0.0,
            "pf_oos_22_25": round(gpox / glox, 3) if glox > 0 else 0.0,
            "pf_ex26": round(gpx / glx, 3) if glx > 0 else 0.0,
            "net_full": round(float(g["net_full"].sum()), 0),
            "net_h1": round(float(g["net_h1"].sum()), 0),
            "net_h2_oos": round(float(g["net_h2"].sum()), 0),
            "net_ex26": round(float(g["net_ex26"].sum()), 0),
            "syms_prof": int((g["net_full"] > 0).sum()),
            "syms_both": int(((g["net_h1"] > 0) & (g["net_h2"] > 0)).sum()),
            "syms_surv": int(g["surv_margin"].sum()),
            "n_syms": n_s,
        })
    return pd.DataFrame(out)


def _prev(arr: np.ndarray) -> np.ndarray:
    out = np.empty_like(arr)
    out[0] = np.nan
    out[1:] = arr[:-1]
    return out


def _fresh_h4_event(h_open_time: np.ndarray, sig: np.ndarray) -> np.ndarray:
    """Ensure an H4-bar-close event fires only once on the first LTF bar after that H4 closes."""
    is_new = np.ones(len(sig), dtype=bool)
    if len(sig) > 1:
        is_new[1:] = (h_open_time[1:] != h_open_time[:-1])
    return np.where(is_new, sig, 0).astype(np.int8)


def _run_one(rows: list, m: pd.DataFrame, sym: str, pair: str, fam: str, sid: str,
             sig: np.ndarray, exit_kind: str, sl_arr: np.ndarray, tp_arr,
             max_hold: int, min_fp: int, act_only: bool, span_yrs: float):
    r = l5.sim_mtf(m, sym, pair, fam, sid, sig, exit_kind, sl_arr, tp_arr, max_hold, min_fp, act_only)
    r["tr_yr"] = r["trades"] / span_yrs
    rows.append(r)


def run_h4_standalone(h4_frames: dict) -> list:
    rows = []
    pair = "H4"
    mh6 = st.get_max_hold("H4", 6)
    mh12 = st.get_max_hold("H4", 12)

    for sym in SYMBOLS:
        df = h4_frames[sym].copy()
        # Self-columns so sim_mtf works uniformly on H4 standalone
        df["h_close_time"] = df["close_time"]
        df["h_sma20"] = df["sma20"]
        span_yrs = max(1.0, (df["open_time"].iloc[-1] - df["open_time"].iloc[205]).days / 365.25)

        c, atr, vr, er = df["c"].to_numpy(), df["atr"].to_numpy(), df["vr"].to_numpy(), df["er20"].to_numpy()
        s200 = df["sma200"].to_numpy()
        rsi2 = df["rsi2"].to_numpy()
        k15_lo, k15_hi = df["kelt15_lo"].to_numpy(), df["kelt15_hi"].to_numpy()
        sr_t, sr_tc = df["sr_touch"].to_numpy(), df["sr_touch_cnt"].to_numpy()
        sr_b, sr_bc = df["sr_break"].to_numpy(), df["sr_break_cnt"].to_numpy()
        sr_f, sr_r = df["sr_fake"].to_numpy(), df["sr_retest"].to_numpy()
        tl_t, tl_tc = df["tl_touch"].to_numpy(), df["tl_touch_cnt"].to_numpy()
        tl_b, tl_bc = df["tl_break"].to_numpy(), df["tl_break_cnt"].to_numpy()
        tl_f, tl_r = df["tl_fake"].to_numpy(), df["tl_retest"].to_numpy()
        env_t, env_b = df["env_touch"].to_numpy(), df["env_break"].to_numpy()
        bo_hv = df["bo_hv"].to_numpy()

        up = np.isfinite(s200) & (c > s200)
        dn = np.isfinite(s200) & (c < s200)
        hv13 = np.isfinite(vr) & (vr >= 1.3)
        er25 = np.isfinite(er) & (er >= 0.25)
        er_ch = np.isfinite(er) & (er < 0.22)

        def trend_align(sig):
            out = np.zeros_like(sig)
            out[up & (sig == 1)] = 1
            out[dn & (sig == -1)] = -1
            return out

        def _exits(fam, base_id, sig, is_brk=False):
            _run_one(rows, df, sym, pair, fam, f"{base_id}_TP2_SL1.5_H6", sig, "TP_SL", 1.5 * atr, 2.0 * atr, mh6, 1, False, span_yrs)
            _run_one(rows, df, sym, pair, fam, f"{base_id}_TP3_SL1.5_H12", sig, "TP_SL", 1.5 * atr, 3.0 * atr, mh12, 1, False, span_yrs)
            _run_one(rows, df, sym, pair, fam, f"{base_id}_TP2_SL1_H6", sig, "TP_SL", 1.0 * atr, 2.0 * atr, mh6, 1, False, span_yrs)
            if is_brk:
                _run_one(rows, df, sym, pair, fam, f"{base_id}_HOLD6_SL1.5", sig, "FIXED", 1.5 * atr, None, mh6, 1, False, span_yrs)
                _run_one(rows, df, sym, pair, fam, f"{base_id}_HOLD12_SL2", sig, "FIXED", 2.0 * atr, None, mh12, 1, False, span_yrs)
            else:
                _run_one(rows, df, sym, pair, fam, f"{base_id}_FP_SL2_H6", sig, "FIRSTP", 2.0 * atr, None, mh6, 1, False, span_yrs)
                _run_one(rows, df, sym, pair, fam, f"{base_id}_HSMA20_SL2", sig, "HSMA20", 2.0 * atr, None, mh12, 1, False, span_yrs)

        # 1) H4_SR_BOUNCE
        _exits("H4_SR_BOUNCE", "SR_TCH_ALL", sr_t, False)
        _exits("H4_SR_BOUNCE", "SR_TCH_CNT2", np.where(sr_tc >= 2, sr_t, 0).astype(np.int8), False)
        _exits("H4_SR_BOUNCE", "SR_TCH_SMA200", trend_align(sr_t), False)
        _exits("H4_SR_BOUNCE", "SR_TCH_CHOP", np.where(er_ch, sr_t, 0).astype(np.int8), False)

        # 2) H4_SR_BREAK (touches -> breaks, retest, fake)
        _exits("H4_SR_BREAK", "SR_BRK_ALL", sr_b, True)
        _exits("H4_SR_BREAK", "SR_BRK_CNT2", np.where(sr_bc >= 2, sr_b, 0).astype(np.int8), True)
        _exits("H4_SR_BREAK", "SR_BRK_CNT3", np.where(sr_bc >= 3, sr_b, 0).astype(np.int8), True)
        _exits("H4_SR_BREAK", "SR_BRK_HV13", np.where(hv13, sr_b, 0).astype(np.int8), True)
        _exits("H4_SR_BREAK", "SR_BRK_ER25", np.where(er25, sr_b, 0).astype(np.int8), True)
        _exits("H4_SR_BREAK", "SR_BRK_SMA200", trend_align(sr_b), True)
        _exits("H4_SR_BREAK", "SR_RETEST", sr_r, False)
        _exits("H4_SR_BREAK", "SR_FAKE", sr_f, False)

        # 3) H4_TL_BOUNCE
        _exits("H4_TL_BOUNCE", "TL_TCH_ALL", tl_t, False)
        _exits("H4_TL_BOUNCE", "TL_TCH_SMA200", trend_align(tl_t), False)
        _exits("H4_TL_BOUNCE", "ENV_TCH_ALL", env_t, False)

        # 4) H4_TL_BREAK
        _exits("H4_TL_BREAK", "TL_BRK_ALL", tl_b, True)
        _exits("H4_TL_BREAK", "TL_BRK_HV13", np.where(hv13, tl_b, 0).astype(np.int8), True)
        _exits("H4_TL_BREAK", "TL_BRK_CNT3", np.where(tl_bc >= 3, tl_b, 0).astype(np.int8), True)
        _exits("H4_TL_BREAK", "TL_BRK_SMA200", trend_align(tl_b), True)
        _exits("H4_TL_BREAK", "TL_RETEST", tl_r, False)
        _exits("H4_TL_BREAK", "TL_FAKE", tl_f, False)
        _exits("H4_TL_BREAK", "ENV_BRK_ALL", env_b, True)
        _exits("H4_TL_BREAK", "ENV_BRK_HV13", np.where(hv13, env_b, 0).astype(np.int8), True)

        # 5) H4_UNIFIED_T2B (Regime switch + confluence)
        u_sig = np.zeros(len(c), dtype=np.int8)
        brk_combo = np.where((sr_b != 0) & (hv13 | (sr_bc >= 2)), sr_b, np.where((tl_b != 0) & hv13, tl_b, bo_hv))
        fk_combo = np.where(sr_f != 0, sr_f, np.where(tl_f != 0, tl_f, np.where((sr_t != 0) & (sr_tc <= 2), sr_t, 0)))
        u_sig[er25 & (brk_combo != 0)] = brk_combo[er25 & (brk_combo != 0)]
        u_sig[er_ch & (fk_combo != 0)] = fk_combo[er_ch & (fk_combo != 0)]
        _exits("H4_UNIFIED_T2B", "UNI_REG_T2B", u_sig, True)

        # Pure break combo (SR_BRK_HV13 OR TL_BRK_HV13)
        bt_sig = np.where((tl_b != 0) & hv13, tl_b, np.where((sr_b != 0) & hv13, sr_b, 0)).astype(np.int8)
        _exits("H4_UNIFIED_T2B", "SRTL_BRK_HV13", bt_sig, True)
        bt_sma = trend_align(np.where(tl_b != 0, tl_b, sr_b).astype(np.int8))
        _exits("H4_UNIFIED_T2B", "SRTL_BRK_SMA200", bt_sma, True)
        # Long-only high-vol S/R+TL break
        _exits("H4_UNIFIED_T2B", "SRTL_BRK_HV13_L", np.where(bt_sig == 1, 1, 0).astype(np.int8), True)

        # Confluence: S/R or TL touch + RSI2<20/>80 or Keltner 1.5
        conf_l = ((sr_t == 1) | (tl_t == 1)) & (up) & ((np.isfinite(rsi2) & (rsi2 < 20)) | (np.isfinite(k15_lo) & (c < k15_lo)))
        conf_s = ((sr_t == -1) | (tl_t == -1)) & (dn) & ((np.isfinite(rsi2) & (rsi2 > 80)) | (np.isfinite(k15_hi) & (c > k15_hi)))
        csig = np.zeros(len(c), dtype=np.int8)
        csig[conf_l] = 1
        csig[conf_s] = -1
        _exits("H4_UNIFIED_T2B", "CONF_TCH_EXH_B", csig, False)
        _exits("H4_UNIFIED_T2B", "CONF_TCH_EXH_L", np.where(csig == 1, 1, 0).astype(np.int8), False)

    return rows


def run_h4_mtf(ltf_n: str, h4_frames: dict, dmaps: dict) -> list:
    rows = []
    pair = f"H4->{ltf_n}"
    syms = FOCUS4 if ltf_n == "M15" else SYMBOLS
    act_only = ltf_n in ("M30", "M15")
    min_fp = st.get_max_hold(ltf_n, 1)  # min 4h hold before FIRST_P exit
    mh6 = st.get_max_hold(ltf_n, 6)     # 24h
    mh12 = st.get_max_hold(ltf_n, 12)   # 48h

    for sym in syms:
        ltf = l5.build_tf_frame(sym, ltf_n, dmaps[sym])
        m = st.merge_h4_sr_tl_to_ltf(ltf, h4_frames[sym])
        span_yrs = max(1.0, (m["open_time"].iloc[-1] - m["open_time"].iloc[205]).days / 365.25)

        c, h, l, atr, clv, vr = m["c"].to_numpy(), m["h"].to_numpy(), m["l"].to_numpy(), m["atr"].to_numpy(), m["clv"].to_numpy(), m["vr"].to_numpy()
        c_prev = _prev(c)
        lph, lpl = m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
        h_ot = m["h_open_time"].to_numpy()
        hc, hatr, hvr, her = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_vr"].to_numpy(), m["h_er20"].to_numpy()
        hs200, hrsi = m["h_sma200"].to_numpy(), m["h_rsi2"].to_numpy()
        hpvt = m["h_pvt_eq"].to_numpy()
        hk15_lo, hk15_hi = m["h_kelt15_lo"].to_numpy(), m["h_kelt15_hi"].to_numpy()
        hk2_lo, hk2_hi = m["h_kelt2_lo"].to_numpy(), m["h_kelt2_hi"].to_numpy()

        h_sr_t, h_sr_tc = m["h_sr_touch"].to_numpy(), m["h_sr_touch_cnt"].to_numpy()
        h_sr_b, h_sr_bc = m["h_sr_break"].to_numpy(), m["h_sr_break_cnt"].to_numpy()
        h_sr_sup, h_sr_res = m["h_sr_sup_px"].to_numpy(), m["h_sr_res_px"].to_numpy()
        h_sr_supc, h_sr_resc = m["h_sr_sup_cnt"].to_numpy(), m["h_sr_res_cnt"].to_numpy()
        h_sr_f, h_sr_r = m["h_sr_fake"].to_numpy(), m["h_sr_retest"].to_numpy()

        h_tl_t = m["h_tl_touch"].to_numpy()
        h_tl_b, h_tl_bc = m["h_tl_break"].to_numpy(), m["h_tl_break_cnt"].to_numpy()
        h_tl_sup, h_tl_res = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
        h_tl_r = m["h_tl_retest"].to_numpy()
        h_env_sup, h_env_res = m["h_env_sup_next"].to_numpy(), m["h_env_res_next"].to_numpy()

        htf_up = np.isfinite(hs200) & (hc > hs200)
        htf_dn = np.isfinite(hs200) & (hc < hs200)
        turn_up = (c > lph) & np.isfinite(clv) & (clv > 0.2)
        turn_dn = (c < lpl) & np.isfinite(clv) & (clv < -0.2)
        ha_ok = np.isfinite(hatr) & (hatr > 0.0)
        ltf_hv = np.isfinite(vr) & (vr >= 1.3)
        h_hv = np.isfinite(hvr) & (hvr >= 1.3)
        h_er25 = np.isfinite(her) & (her >= 0.25)

        def _mtf_exits(fam, sid, sig, use_h4_sl=True, act=act_only):
            if use_h4_sl:
                _run_one(rows, m, sym, pair, fam, f"{sid}_TP15H_SL075H", sig, "TP_SL", 0.75 * hatr, 1.5 * hatr, mh12, 1, act, span_yrs)
                _run_one(rows, m, sym, pair, fam, f"{sid}_TP2H_SL1H", sig, "TP_SL", 1.0 * hatr, 2.0 * hatr, mh12, 1, act, span_yrs)
                _run_one(rows, m, sym, pair, fam, f"{sid}_HOLD6H_SL1H", sig, "FIXED", 1.0 * hatr, None, mh6, 1, act, span_yrs)
            else:
                _run_one(rows, m, sym, pair, fam, f"{sid}_FP_SL3L", sig, "FIRSTP", 3.0 * atr, None, mh12, min_fp, act, span_yrs)
                _run_one(rows, m, sym, pair, fam, f"{sid}_TP2L_SL1.5L", sig, "TP_SL", 1.5 * atr, 2.0 * atr, mh6, 1, act, span_yrs)

        # 1) H4_SR_BOUNCE (LTF turn inside H4 S/R zone)
        in_sup = ha_ok & np.isfinite(h_sr_sup) & (l <= h_sr_sup + 0.35 * hatr) & (c >= h_sr_sup - 0.15 * hatr)
        in_res = ha_ok & np.isfinite(h_sr_res) & (h >= h_sr_res - 0.35 * hatr) & (c <= h_sr_res + 0.15 * hatr)
        sb = np.zeros(len(c), dtype=np.int8)
        sb[in_sup & turn_up] = 1
        sb[in_res & turn_dn] = -1
        _mtf_exits("H4_SR_BOUNCE", "LTF_SR_ZONE_TCH", sb, use_h4_sl=True)
        sb_tr = np.where((htf_up & (sb == 1)) | (htf_dn & (sb == -1)), sb, 0).astype(np.int8)
        _mtf_exits("H4_SR_BOUNCE", "LTF_SR_ZONE_SMA", sb_tr, use_h4_sl=False)

        # 2) H4_SR_BREAK (LTF direct break of H4 S/R zone + fresh H4 break!)
        sr_l_up = ha_ok & np.isfinite(h_sr_res) & np.isfinite(c_prev) & (c_prev <= h_sr_res + 0.15 * hatr) & (c > h_sr_res + 0.25 * hatr)
        sr_l_dn = ha_ok & np.isfinite(h_sr_sup) & np.isfinite(c_prev) & (c_prev >= h_sr_sup - 0.15 * hatr) & (c < h_sr_sup - 0.25 * hatr)
        srb_d = np.where(sr_l_up & ~sr_l_dn, 1, np.where(sr_l_dn & ~sr_l_up, -1, 0)).astype(np.int8)
        _mtf_exits("H4_SR_BREAK", "LTF_SR_DBRK", srb_d, use_h4_sl=True, act=False if ltf_n == "H1" else act_only)
        _mtf_exits("H4_SR_BREAK", "LTF_SR_DBRK_HV", np.where(ltf_hv, srb_d, 0).astype(np.int8), use_h4_sl=True, act=False if ltf_n == "H1" else act_only)
        srb_c2 = np.where((sr_l_up & (h_sr_resc >= 2)) & ~sr_l_dn, 1, np.where((sr_l_dn & (h_sr_supc >= 2)) & ~sr_l_up, -1, 0)).astype(np.int8)
        _mtf_exits("H4_SR_BREAK", "LTF_SR_DBRK_C2", srb_c2, use_h4_sl=True, act=False if ltf_n == "H1" else act_only)

        # 3) H4_TL_BOUNCE (LTF turn inside H4 TL zone)
        in_tls = ha_ok & np.isfinite(h_tl_sup) & (l <= h_tl_sup + 0.35 * hatr) & (c >= h_tl_sup - 0.15 * hatr)
        in_tlr = ha_ok & np.isfinite(h_tl_res) & (h >= h_tl_res - 0.35 * hatr) & (c <= h_tl_res + 0.15 * hatr)
        tb = np.zeros(len(c), dtype=np.int8)
        tb[in_tls & turn_up] = 1
        tb[in_tlr & turn_dn] = -1
        _mtf_exits("H4_TL_BOUNCE", "LTF_TL_ZONE_TCH", tb, use_h4_sl=True)

        # 4) H4_TL_BREAK (LTF direct break of H4 TL + H4 Env + fresh H4 TL_BRK_HV13)
        tl_l_up = ha_ok & np.isfinite(h_tl_res) & np.isfinite(c_prev) & (c_prev <= h_tl_res + 0.15 * hatr) & (c > h_tl_res + 0.25 * hatr)
        tl_l_dn = ha_ok & np.isfinite(h_tl_sup) & np.isfinite(c_prev) & (c_prev >= h_tl_sup - 0.15 * hatr) & (c < h_tl_sup - 0.25 * hatr)
        tlb_d = np.where(tl_l_up & ~tl_l_dn, 1, np.where(tl_l_dn & ~tl_l_up, -1, 0)).astype(np.int8)
        _mtf_exits("H4_TL_BREAK", "LTF_TL_DBRK", tlb_d, use_h4_sl=True, act=False if ltf_n == "H1" else act_only)
        _mtf_exits("H4_TL_BREAK", "LTF_TL_DBRK_HV", np.where(ltf_hv, tlb_d, 0).astype(np.int8), use_h4_sl=True, act=False if ltf_n == "H1" else act_only)
        _mtf_exits("H4_TL_BREAK", "LTF_TL_DBRK_SMA", np.where((htf_up & (tlb_d == 1)) | (htf_dn & (tlb_d == -1)), tlb_d, 0).astype(np.int8), use_h4_sl=True, act=False if ltf_n == "H1" else act_only)

        # Fresh closed-H4 high-vol TL/SR break executed on LTF (only fires once per H4 bar!)
        fh_tl_hv = _fresh_h4_event(h_ot, np.where(h_hv, h_tl_b, 0).astype(np.int8))
        fh_sr_hv = _fresh_h4_event(h_ot, np.where(h_hv, h_sr_b, 0).astype(np.int8))
        _mtf_exits("H4_TL_BREAK", "FH4_TL_BRK_HV13", fh_tl_hv, use_h4_sl=True, act=False if ltf_n == "H1" else act_only)
        _mtf_exits("H4_SR_BREAK", "FH4_SR_BRK_HV13", fh_sr_hv, use_h4_sl=True, act=False if ltf_n == "H1" else act_only)

        # 5) H4_UNIFIED_T2B (LTF direct break of H4 S/R or TL gated by H4 ER>=0.25 or SMA200)
        uni_d = np.where(tlb_d != 0, tlb_d, srb_d).astype(np.int8)
        _mtf_exits("H4_UNIFIED_T2B", "LTF_SRTL_DBRK_ER25", np.where(h_er25, uni_d, 0).astype(np.int8), use_h4_sl=True, act=False if ltf_n == "H1" else act_only)
        _mtf_exits("H4_UNIFIED_T2B", "LTF_SRTL_DBRK_SMA", np.where((htf_up & (uni_d == 1)) | (htf_dn & (uni_d == -1)), uni_d, 0).astype(np.int8), use_h4_sl=True, act=False if ltf_n == "H1" else act_only)

        # 6) H4_BASE_SNIPER (Direct Loop 5 port to H4 base, standalone + S/R/TL boosted!)
        if ltf_n in ("H1", "M30"):
            near_sup = ha_ok & ((np.isfinite(h_sr_sup) & (np.abs(hc - h_sr_sup) <= 1.0 * hatr)) | (np.isfinite(h_tl_sup) & (np.abs(hc - h_tl_sup) <= 1.0 * hatr)) | (h_sr_t == 1) | (h_tl_t == 1))
            near_res = ha_ok & ((np.isfinite(h_sr_res) & (np.abs(hc - h_sr_res) <= 1.0 * hatr)) | (np.isfinite(h_tl_res) & (np.abs(hc - h_tl_res) <= 1.0 * hatr)) | (h_sr_t == -1) | (h_tl_t == -1))

            for stag, s_up, s_dn in [
                ("HRSI15", htf_up & np.isfinite(hrsi) & (hrsi < 15), htf_dn & np.isfinite(hrsi) & (hrsi > 85)),
                ("HKELT15", htf_up & np.isfinite(hk15_lo) & (hc < hk15_lo), htf_dn & np.isfinite(hk15_hi) & (hc > hk15_hi)),
                ("HKELT20", htf_up & np.isfinite(hk2_lo) & (hc < hk2_lo), htf_dn & np.isfinite(hk2_hi) & (hc > hk2_hi)),
                ("HPVT45", np.isfinite(hpvt) & (hpvt >= 45), np.isfinite(hpvt) & (hpvt <= -45)),
            ]:
                # Long-only
                sig_l = np.where(s_up & turn_up, 1, 0).astype(np.int8)
                sig_b = np.where(s_up & turn_up, 1, np.where(s_dn & turn_dn, -1, 0)).astype(np.int8)
                sig_l_sr = np.where(s_up & near_sup & turn_up, 1, 0).astype(np.int8)
                sig_b_sr = np.where(s_up & near_sup & turn_up, 1, np.where(s_dn & near_res & turn_dn, -1, 0)).astype(np.int8)

                _run_one(rows, m, sym, pair, "H4_BASE_SNIPER", f"H4SN_{stag}_L_TP15H_SL075H", sig_l, "TP_SL", 0.75 * hatr, 1.5 * hatr, mh12, 1, True, span_yrs)
                _run_one(rows, m, sym, pair, "H4_BASE_SNIPER", f"H4SN_{stag}_L_FP_SL3L", sig_l, "FIRSTP", 3.0 * atr, None, mh12, min_fp, True, span_yrs)
                _run_one(rows, m, sym, pair, "H4_BASE_SNIPER", f"H4SN_{stag}_B_FP_SL3L", sig_b, "FIRSTP", 3.0 * atr, None, mh12, min_fp, True, span_yrs)
                _run_one(rows, m, sym, pair, "H4_BASE_SNIPER", f"H4SN_{stag}_L_SRTL_TP15H", sig_l_sr, "TP_SL", 0.75 * hatr, 1.5 * hatr, mh12, 1, True, span_yrs)
                _run_one(rows, m, sym, pair, "H4_BASE_SNIPER", f"H4SN_{stag}_B_SRTL_FP", sig_b_sr, "FIRSTP", 3.0 * atr, None, mh12, min_fp, True, span_yrs)

    return rows


def main():
    t0 = time.time()
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    h4_frames = {}
    for sym in SYMBOLS:
        base = l5.build_tf_frame(sym, "H4", dmaps[sym])
        h4_frames[sym] = st.add_causal_trendlines(st.add_causal_sr_zones(base))
    print(f"Built H4 causal S/R+TL frames for 8 symbols in {time.time() - t0:.1f}s", flush=True)

    all_rows = []
    for lbl, fn in [
        ("H4", lambda: run_h4_standalone(h4_frames)),
        ("H4->H1", lambda: run_h4_mtf("H1", h4_frames, dmaps)),
        ("H4->M30", lambda: run_h4_mtf("M30", h4_frames, dmaps)),
        ("H4->M15", lambda: run_h4_mtf("M15", h4_frames, dmaps)),
    ]:
        ts = time.time()
        rr = fn()
        all_rows.extend(rr)
        print(f"Loop 6B {lbl:<8} done in {time.time() - ts:.1f}s ({len(rr)} symbol-runs)", flush=True)

    ps = pd.DataFrame(all_rows)
    ps.to_csv(OUT_DIR / "loop6_h4_sr_tl_per_symbol.csv", index=False)

    summaries = [agg_scope_yr(ps, "ALL8")]
    summaries.append(agg_scope_yr(ps[ps["symbol"].isin(FOCUS6)], "FOCUS6"))
    summaries.append(agg_scope_yr(ps[ps["symbol"].isin(FOCUS4)], "FOCUS4"))
    summ = pd.concat(summaries, ignore_index=True)
    # Remove duplicate ALL8 == FOCUS4 rows for M15
    summ = summ[~((summ["pair"] == "H4->M15") & (summ["scope"].isin(["ALL8", "FOCUS6"])))].reset_index(drop=True)
    summ.to_csv(OUT_DIR / "loop6_h4_sr_tl_summary.csv", index=False)

    cols = ["pair", "scope", "family", "strategy_id", "trades", "tr_yr", "tr_yr_sym", "pf_h1", "pf_h2_oos", "pf_oos_22_25", "wr_pct", "pf_full", "pf_ex26", "net_full", "syms_prof", "syms_both", "syms_surv", "n_syms"]
    lines = []
    lines.append(f"=== LOOP 6B COMPLETE in {time.time() - t0:.1f}s | {len(ps)} symbol-runs | {len(summ)} agg rows ===")

    lines.append("\n--- STRICT H1-SELECTED -> UNTOUCHED OOS H2 (TOP 3 PER PAIR, ALL8 & FOCUS4) ---")
    for pair in ("H4", "H4->H1", "H4->M30", "H4->M15"):
        for scope in (("FOCUS4",) if pair == "H4->M15" else ("ALL8", "FOCUS4")):
            sub = summ[(summ.pair == pair) & (summ.scope == scope) & (summ.tr_h1 >= 150)].sort_values("pf_h1", ascending=False).head(3)
            if len(sub) > 0:
                lines.append(f"\n[{pair} | {scope}]")
                lines.append(sub[cols].to_string(index=False))

    lines.append("\n--- ALL STRATEGIES PASSING STRICT 3 GATES (pf_h1>=1.10 & pf_h2_oos>=1.10 & pf_oos_22_25>=1.05 & tr_h1>=150) ---")
    pass3 = summ[(summ.pf_h1 >= 1.10) & (summ.pf_h2_oos >= 1.10) & (summ.pf_oos_22_25 >= 1.05) & (summ.tr_h1 >= 150)].sort_values(["pf_oos_22_25", "pf_full"], ascending=False)
    lines.append(f"Count passing strict 3 gates: {len(pass3)}")
    if len(pass3) > 0:
        lines.append(pass3.head(35)[cols].to_string(index=False))

    lines.append("\n--- RELAXED 3 GATES (pf_h1>=1.05 & pf_h2_oos>=1.05 & pf_oos_22_25>=1.02 & tr_h1>=150) BEST PER FAMILY ---")
    pass_rel = summ[(summ.pf_h1 >= 1.05) & (summ.pf_h2_oos >= 1.05) & (summ.pf_oos_22_25 >= 1.02) & (summ.tr_h1 >= 150)]
    lines.append(f"Count passing relaxed 3 gates: {len(pass_rel)}")
    for fam in ("H4_SR_BOUNCE", "H4_SR_BREAK", "H4_TL_BOUNCE", "H4_TL_BREAK", "H4_UNIFIED_T2B", "H4_BASE_SNIPER"):
        sub = summ[(summ.family == fam) & (summ.tr_h1 >= 150)].sort_values(["pf_oos_22_25", "pf_h1"], ascending=False).head(3)
        lines.append(f"\n[{fam}]")
        lines.append(sub[cols].to_string(index=False))

    txt = "\n".join(lines)
    (OUT_DIR / "loop6_output.txt").write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
