#!/usr/bin/env python3
"""Phase 7 Loop 7B:
1) Round-2 autonomous refinement combining winning Loop 7A ingredients per sleeve (strict H1 selection!)
2) Full 5-Sleeve x 8-Symbol Specialization Matrix (exact per-symbol edge, DD, Micro DD, 5x survival)
3) Causal H1-only Symbol Pruning test (ALL8 vs H1_SEL_105 vs H1_SEL_110 vs Asset Classes vs CME-5 Micros)
4) Rolling 3y-train -> 1y-unseen-test Walk-Forward (2019-2026) checking if adaptive symbol pruning beats ALL8."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import sr_tl_lib as st
import opt_engine as oe
import loop7a_sleeve_opt as l7a

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
MICRO_DIV = {"GCE": 10.0, "SIE": 5.0, "CLE": 10.0, "CPE": 10.0, "NGE": 10.0, "PLE": 1.0, "ZSE": 5.0, "ZCE": 5.0}
MICRO_SYM = {"GCE": "MGC", "SIE": "SIL", "CLE": "MCL", "CPE": "MHG", "NGE": "MNG", "PLE": "PLE*", "ZSE": "MZSE*", "ZCE": "MZCE*"}

ASSET_GROUPS = {
    "ALL8": SYMBOLS,
    "METALS": ["GCE", "SIE", "CPE", "PLE"],
    "ENERGY": ["CLE", "NGE"],
    "GRAINS": ["ZSE", "ZCE"],
    "CME5_MICROS": ["GCE", "SIE", "CLE", "NGE", "CPE"],
}


def _prev(arr: np.ndarray) -> np.ndarray:
    return l7a._prev(arr)


def _fresh_h4_event(h_ot: np.ndarray, sig: np.ndarray) -> np.ndarray:
    return l7a._fresh_h4_event(h_ot, sig)


def run_sleeve_cfg(F: dict, sleeve: str, sid: str, return_trades: bool = False) -> tuple:
    """Canonical runner for Round-2 variants & locked final sleeves (shared by Loop 7B & Loop 7C)."""
    rows, tlogs = [], []
    for sym in SYMBOLS:
        if sleeve == "S1_H4_TL_BREAK":
            ltf_n, lr, buf, sess, ek, slm, tpm, h4h, be_r, trl_m, cap, dmode = {
                "R1_M30_TRL15_H18":        ("M30", 3, 0.25, "ACT",   "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, None, "B"),
                "R2_M30_EUUS_TRL15_H18":   ("M30", 3, 0.25, "EU_US", "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, None, "B"),
                "R2_M30_EUUS_BE1_H12":     ("M30", 3, 0.25, "EU_US", "FIXED",      1.0, None, 12, 1.0, None, None, "B"),
                "R2_M30_TRL15_H18_C15":    ("M30", 3, 0.25, "ACT",   "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, 0.15, "B"),
                "R2_M30_EUUS_TRL15_C15":   ("M30", 3, 0.25, "EU_US", "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, 0.15, "B"),
                "R2_M30_LR5_TRL15_H18":    ("M30", 5, 0.25, "ACT",   "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, None, "B"),
                "R2_M30_TRL12_H18_C15":    ("M30", 3, 0.25, "ACT",   "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.2, 0.15, "B"),
                "R2_M30_BE1_H12_C15":      ("M30", 3, 0.25, "ACT",   "FIXED",      1.0, None, 12, 1.0, None, 0.15, "B"),
                "R2_H1_EUUS_TRL15_H18":    ("H1",  3, 0.25, "EU_US", "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, None, "B"),
                "R2_H1_EUUS_BE1_H12_C15":  ("H1",  3, 0.25, "EU_US", "FIXED",      1.0, None, 12, 1.0, None, 0.15, "B"),
                "R2_M30_TRL15_H18_L":      ("M30", 3, 0.25, "ACT",   "TRAIL_ONLY", 1.0, None, 18, 1.0, 1.5, None, "L"),
            }[sid]
            m = F[f"h4_{ltf_n.lower()}_lr{lr}"][sym]
            c = m["c"].to_numpy()
            cp = _prev(c)
            hc, hatr, hs200 = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_sma200"].to_numpy()
            tsup, tres = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
            ha_ok = np.isfinite(hatr) & (hatr > 0)
            up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + buf * hatr)
            dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - buf * hatr)
            raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
            g_u = np.isfinite(hs200) & (hc > hs200)
            g_d = np.isfinite(hs200) & (hc < hs200)
            sig = np.where(g_u & (raw == 1), 1, np.where((dmode == "B") & g_d & (raw == -1), -1, 0)).astype(np.int8)
            r = oe.sim_sleeve(m, sym, f"H4->{ltf_n}", sleeve, sid, sig, ek, slm * hatr,
                              (tpm * hatr) if tpm else None, st.get_max_hold(ltf_n, h4h),
                              1, sess, cap, be_r, (trl_m * hatr) if trl_m else None, return_trades=return_trades)

        elif sleeve == "S2_H4_SR_BREAK":
            mode, sess, ek, slm, tpm, h4h, be_r, trl_m, cap = {
                "R1_H4_CNT3_H12_C15":      ("C3_B",     "24H",   "FIXED",      2.0, None, 12, None, None, 0.15),
                "R2_H4_CNT3_L_H12_C15":    ("C3_L",     "24H",   "FIXED",      2.0, None, 12, None, None, 0.15),
                "R2_H4_CNT3_TRL15_H18":    ("C3_B",     "24H",   "TRAIL_ONLY", 1.5, None, 18, 1.0, 1.5, 0.15),
                "R2_H4_CNT3_BE1_H12_C15":  ("C3_B",     "24H",   "FIXED",      2.0, None, 12, 1.0, None, 0.15),
                "R2_H4_CNT3_SMA_H12_C15":  ("C3_SMA",   "24H",   "FIXED",      2.0, None, 12, None, None, 0.15),
                "R2_H4_SRTL_L_TRL15_H18":  ("SRTL_L",   "24H",   "TRAIL_ONLY", 1.5, None, 18, 1.0, 1.5, 0.15),
                "R2_H4_SRTL_L_TP3_C15":    ("SRTL_L",   "24H",   "TP_SL",      1.5, 3.0,  12, None, None, 0.15),
                "R2_H4_SRTL_B_TRL15_H18":  ("SRTL_B",   "24H",   "TRAIL_ONLY", 1.5, None, 18, 1.0, 1.5, 0.15),
                "R2_H1_FH4_SR_L_TRL15":    ("FH4_L",    "24H",   "TRAIL_ONLY", 1.0, None, 12, 1.0, 1.5, 0.15),
                "R2_H1_FH4_SR_SMA_TRL15":  ("FH4_SMA",  "24H",   "TRAIL_ONLY", 1.0, None, 12, 1.0, 1.5, 0.15),
            }[sid]
            if mode.startswith("FH4_"):
                m = F["h4_h1_lr3"][sym]
                pair, ltf_n, ad = "H4->H1", "H1", m["h_atr"].to_numpy()
                hot, hvr, hc, hs200 = m["h_open_time"].to_numpy(), m["h_vr"].to_numpy(), m["h_c"].to_numpy(), m["h_sma200"].to_numpy()
                fh = _fresh_h4_event(hot, np.where(np.isfinite(hvr) & (hvr >= 1.3), m["h_sr_break"].to_numpy(), 0).astype(np.int8))
                if mode == "FH4_L":
                    sig = np.where(fh == 1, 1, 0).astype(np.int8)
                else:
                    sig = np.where((np.isfinite(hs200) & (hc > hs200) & (fh == 1)) | (np.isfinite(hs200) & (hc < hs200) & (fh == -1)), fh, 0).astype(np.int8)
            else:
                m = F["h4_lr3"][sym]
                pair, ltf_n, ad = "H4", "H4", m["atr"].to_numpy()
                c4, s200, vr4 = m["c"].to_numpy(), m["sma200"].to_numpy(), m["vr"].to_numpy()
                srb, srbt, tlb = m["sr_break"].to_numpy(), m["sr_break_cnt"].to_numpy(), m["tl_break"].to_numpy()
                hv4 = np.isfinite(vr4) & (vr4 >= 1.3)
                if mode == "C3_B":
                    sig = np.where(srbt >= 3, srb, 0).astype(np.int8)
                elif mode == "C3_L":
                    sig = np.where((srbt >= 3) & (srb == 1), 1, 0).astype(np.int8)
                elif mode == "C3_SMA":
                    sig = np.where((srbt >= 3) & (((c4 > s200) & (srb == 1)) | ((c4 < s200) & (srb == -1))) & np.isfinite(s200), srb, 0).astype(np.int8)
                elif mode == "SRTL_B":
                    sig = np.where((tlb != 0) & hv4, tlb, np.where((srb != 0) & hv4, srb, 0)).astype(np.int8)
                else:
                    bt = np.where((tlb != 0) & hv4, tlb, np.where((srb != 0) & hv4, srb, 0)).astype(np.int8)
                    sig = np.where(bt == 1, 1, 0).astype(np.int8)
            r = oe.sim_sleeve(m, sym, pair, sleeve, sid, sig, ek, slm * ad,
                              (tpm * ad) if tpm else None, st.get_max_hold(ltf_n, h4h),
                              1, sess, cap, be_r, (trl_m * ad) if trl_m else None, return_trades=return_trades)

        elif sleeve == "S3_D1_DIP_SNIPER":
            ltf_n, setup, sess, ek, sl_ref, slm, tpm, hold_h, be_r, trl_m, cap = {
                "R1_H1_DKELT15_L_TP15D":      ("H1",  "DKELT15_L", "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
                "R2_H1_DKELT15_L_TP20D":      ("H1",  "DKELT15_L", "ACT", "TP_SL",      "D", 0.75, 2.00, 72, None, None, None),
                "R2_H1_DKELT15_L_BE1_TP20D":  ("H1",  "DKELT15_L", "ACT", "TP_SL",      "D", 0.75, 2.00, 72,  1.0, None, None),
                "R2_H1_DKELT15_L_TRL075D":    ("H1",  "DKELT15_L", "ACT", "TRAIL_ONLY", "D", 0.75, None, 72,  1.0, 0.75, None),
                "R2_H1_DKELT15_L_24H_TP15D":  ("H1",  "DKELT15_L", "24H", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
                "R2_H1_DKELT15_L_TP15D_C15":  ("H1",  "DKELT15_L", "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, 0.15),
                "R1_H1_OR_L_TP15D":           ("H1",  "OR_L",      "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
                "R2_H1_OR_L_TRL075D":         ("H1",  "OR_L",      "ACT", "TRAIL_ONLY", "D", 0.75, None, 72,  1.0, 0.75, None),
                "R2_H1_OR_L_TP20D_C20":       ("H1",  "OR_L",      "ACT", "TP_SL",      "D", 0.75, 2.00, 72, None, None, 0.20),
                "R2_M30_DKELT15_L_TP15D":     ("M30", "DKELT15_L", "ACT", "TP_SL",      "D", 0.75, 1.50, 48, None, None, None),
            }[sid]
            m = F[f"d1_{ltf_n.lower()}"][sym]
            bph = int(60 / st.TF_MINUTES[ltf_n])
            c, lclv, lph, latr = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy(), m["atr"].to_numpy()
            hc, hs200, hatr, hrsi, hk15 = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy(), m["h_rsi2"].to_numpy(), m["h_kelt15_lo"].to_numpy()
            h_up = np.isfinite(hs200) & (hc > hs200)
            tu = (c > lph) & np.isfinite(lclv) & (lclv > 0.2)
            if setup == "DKELT15_L":
                su = h_up & np.isfinite(hk15) & (hc < hk15)
            else:
                su = h_up & ((np.isfinite(hrsi) & (hrsi < 15)) | (np.isfinite(hk15) & (hc < hk15)))
            sig = np.where(su & tu, 1, 0).astype(np.int8)
            base_a = hatr if sl_ref == "D" else latr
            r = oe.sim_sleeve(m, sym, f"D1->{ltf_n}", sleeve, sid, sig, ek, slm * base_a,
                              (tpm * hatr) if tpm else None, hold_h * bph, 4 * bph, sess, cap,
                              be_r, (trl_m * hatr) if trl_m else None, return_trades=return_trades)

        elif sleeve == "S4_D1_REGIME_BO":
            erh, erl, trm, ek, slm, tpm, h4h, be_r, trl_m, cap = {
                "R1_ER2520_BO_TRL15_H12":      (0.25, 0.20, "BO_HV",   "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, None),
                "R1_ER2520_SRTL_TP3":          (0.25, 0.20, "SRTL_HV", "TP_SL",      1.5, 3.0,  12, None, None, None),
                "R2_ER2520_SRTL_TRL15_H12":    (0.25, 0.20, "SRTL_HV", "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, None),
                "R2_ER2520_SRTL_TRL15_H12_C15":(0.25, 0.20, "SRTL_HV", "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, 0.15),
                "R2_ER2520_SRTL_TP3_C15":      (0.25, 0.20, "SRTL_HV", "TP_SL",      1.5, 3.0,  12, None, None, 0.15),
                "R2_ER2520_BOTL_TRL15_H12":    (0.25, 0.20, "BO_OR_TL","TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, None),
                "R2_ER2520_BOTL_TRL15_C15":    (0.25, 0.20, "BO_OR_TL","TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, 0.15),
                "R2_ER2520_SRTL_BE1_TP3":      (0.25, 0.20, "SRTL_HV", "TP_SL",      1.5, 3.0,  16, 1.0, None, None),
                "R2_ER2218_SRTL_TRL15_H12":    (0.22, 0.18, "SRTL_HV", "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, None),
                "R2_ER2520_BO_TRL15_H12_C15":  (0.25, 0.20, "BO_HV",   "TRAIL_ONLY", 1.5, None, 12, 1.0, 1.5, 0.15),
            }[sid]
            m = F["d1_h4"][sym]
            c, atr, vr = m["c"].to_numpy(), m["atr"].to_numpy(), m["vr"].to_numpy()
            hc, hs200, her = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_er20"].to_numpy()
            bo_hv, bo_lv = m["bo_hv"].to_numpy(), m["bo_lv_fade"].to_numpy()
            srb, tlb = m["sr_break"].to_numpy(), m["tl_break"].to_numpy()
            hv13 = np.isfinite(vr) & (vr >= 1.3)
            sr_hv = np.where(hv13, srb, 0).astype(np.int8)
            tl_hv = np.where(hv13, tlb, 0).astype(np.int8)
            if trm == "BO_HV":
                tb = bo_hv
            elif trm == "BO_OR_TL":
                tb = np.where(bo_hv != 0, bo_hv, tl_hv)
            else:
                tb = np.where(tl_hv != 0, tl_hv, sr_hv)
            tr_reg = np.isfinite(her) & (her >= erh)
            ch_reg = np.isfinite(her) & (her < erl)
            sig = np.zeros(len(c), dtype=np.int8)
            sig[tr_reg & np.isfinite(hs200) & (hc > hs200) & (tb == 1)] = 1
            sig[tr_reg & np.isfinite(hs200) & (hc < hs200) & (tb == -1)] = -1
            sig[ch_reg & (bo_lv != 0)] = bo_lv[ch_reg & (bo_lv != 0)]
            r = oe.sim_sleeve(m, sym, "D1->H4", sleeve, sid, sig, ek, slm * atr,
                              (tpm * atr) if tpm else None, h4h, 1, "24H", cap,
                              be_r, (trl_m * atr) if trl_m else None, return_trades=return_trades)

        elif sleeve == "S5_D1_DIVERSIFIER":
            fam, p1, ek, slm, tpm, mh, be_r, cap = {
                "R1_KELT25_B_BE1_SMA5":  ("KELT", 2.5, "SMA5",   1.5, None, 15, 1.0, None),
                "R2_KELT25_B_BE1_C15":   ("KELT", 2.5, "SMA5",   1.5, None, 15, 1.0, 0.15),
                "R2_KELT25_B_TRL15_H15": ("KELT", 2.5, "SMA5",   1.5, None, 15, 1.0, None),
                "R2_PVT60_FP":           ("PVT",  60., "FIRSTP", 1.5, None, 10, None, None),
                "R2_PVT55_FP_C15":       ("PVT",  55., "FIRSTP", 1.5, None, 10, None, 0.15),
                "R2_KELT25_OR_PVT60":    ("OR",   2.5, "FIRSTP", 1.5, None, 10, None, None),
                "R2_KELT25_OR_PVT60_S5": ("OR",   2.5, "SMA5",   1.5, None, 15, 1.0, None),
            }[sid]
            df = F["d1"][sym]
            c, atr = df["c"].to_numpy(), df["atr"].to_numpy()
            pvt, s200 = df["pvt_eq"].to_numpy(), df["sma200"].to_numpy()
            k25_lo, k25_hi = df["kelt25_lo"].to_numpy(), df["kelt25_hi"].to_numpy()
            up, dn = np.isfinite(s200) & (c > s200), np.isfinite(s200) & (c < s200)
            ks = np.where(up & np.isfinite(k25_lo) & (c < k25_lo), 1, np.where(dn & np.isfinite(k25_hi) & (c > k25_hi), -1, 0)).astype(np.int8)
            if fam == "KELT":
                sig = ks
            elif fam == "PVT":
                sig = np.where(np.isfinite(pvt) & (pvt >= p1), 1, np.where(np.isfinite(pvt) & (pvt <= -p1), -1, 0)).astype(np.int8)
            else:
                ps = np.where(np.isfinite(pvt) & (pvt >= 60.0), 1, np.where(np.isfinite(pvt) & (pvt <= -60.0), -1, 0)).astype(np.int8)
                sig = np.where(ps != 0, ps, ks).astype(np.int8)
            trl_a = (1.5 * atr) if sid == "R2_KELT25_B_TRL15_H15" else None
            r = oe.sim_sleeve(df, sym, "D1", sleeve, sid, sig, ek, slm * atr,
                              (tpm * atr) if tpm else None, mh, 1, "24H", cap, be_r, trl_a, return_trades=return_trades)
        else:
            raise KeyError(sleeve)

        if return_trades:
            tlogs.extend(r.pop("trades_log"))
        rows.append(r)

    return pd.DataFrame(rows), (pd.DataFrame(tlogs) if return_trades else None)


def main():
    t0 = time.time()
    F = l7a.build_all_frames()
    print(f"Frames ready in {time.time() - t0:.1f}s", flush=True)

    r2_grid = {
        "S1_H4_TL_BREAK": [
            "R1_M30_TRL15_H18", "R2_M30_EUUS_TRL15_H18", "R2_M30_EUUS_BE1_H12",
            "R2_M30_TRL15_H18_C15", "R2_M30_EUUS_TRL15_C15", "R2_M30_LR5_TRL15_H18",
            "R2_M30_TRL12_H18_C15", "R2_M30_BE1_H12_C15", "R2_H1_EUUS_TRL15_H18",
            "R2_H1_EUUS_BE1_H12_C15", "R2_M30_TRL15_H18_L",
        ],
        "S2_H4_SR_BREAK": [
            "R1_H4_CNT3_H12_C15", "R2_H4_CNT3_L_H12_C15", "R2_H4_CNT3_TRL15_H18",
            "R2_H4_CNT3_BE1_H12_C15", "R2_H4_CNT3_SMA_H12_C15", "R2_H4_SRTL_L_TRL15_H18",
            "R2_H4_SRTL_L_TP3_C15", "R2_H4_SRTL_B_TRL15_H18", "R2_H1_FH4_SR_L_TRL15",
            "R2_H1_FH4_SR_SMA_TRL15",
        ],
        "S3_D1_DIP_SNIPER": [
            "R1_H1_DKELT15_L_TP15D", "R2_H1_DKELT15_L_TP20D", "R2_H1_DKELT15_L_BE1_TP20D",
            "R2_H1_DKELT15_L_TRL075D", "R2_H1_DKELT15_L_24H_TP15D", "R2_H1_DKELT15_L_TP15D_C15",
            "R1_H1_OR_L_TP15D", "R2_H1_OR_L_TRL075D", "R2_H1_OR_L_TP20D_C20", "R2_M30_DKELT15_L_TP15D",
        ],
        "S4_D1_REGIME_BO": [
            "R1_ER2520_BO_TRL15_H12", "R1_ER2520_SRTL_TP3", "R2_ER2520_SRTL_TRL15_H12",
            "R2_ER2520_SRTL_TRL15_H12_C15", "R2_ER2520_SRTL_TP3_C15", "R2_ER2520_BOTL_TRL15_H12",
            "R2_ER2520_BOTL_TRL15_C15", "R2_ER2520_SRTL_BE1_TP3", "R2_ER2218_SRTL_TRL15_H12",
            "R2_ER2520_BO_TRL15_H12_C15",
        ],
        "S5_D1_DIVERSIFIER": [
            "R1_KELT25_B_BE1_SMA5", "R2_KELT25_B_BE1_C15", "R2_KELT25_B_TRL15_H15",
            "R2_PVT60_FP", "R2_PVT55_FP_C15", "R2_KELT25_OR_PVT60", "R2_KELT25_OR_PVT60_S5",
        ],
    }

    lines = []
    lines.append("=== 1. ROUND-2 REFINEMENT (STRICT H1-ONLY h1_score SELECTION) ===")
    cols = ["strategy_id", "pair", "trades", "tr_yr", "tr_yr_sym", "wr_pct", "h1_score",
            "pf_h1", "pf_h2_oos", "pf_oos_22_25", "pf_ex26", "pf_full", "pf_2x",
            "net_full", "syms_prof", "syms_both", "syms_surv"]
    locked = {}
    for slv, sids in r2_grid.items():
        ps_list = [run_sleeve_cfg(F, slv, sid, False)[0] for sid in sids]
        df_ps = pd.concat(ps_list, ignore_index=True)
        sm = oe.agg_sleeve(df_ps, "ALL8").sort_values("h1_score", ascending=False)
        lines.append(f"\n[{slv}]")
        lines.append(sm[cols].to_string(index=False))
        # Lock strictly by top H1 score (require tr_h1 >= 60 for S5, >= 150 otherwise)
        min_h1 = 60 if slv == "S5_D1_DIVERSIFIER" else 150
        cand = sm[sm.tr_h1 >= min_h1]
        best_sid = str(cand.iloc[0]["strategy_id"]) if len(cand) else str(sm.iloc[0]["strategy_id"])
        locked[slv] = best_sid

    lines.append("\n=== LOCKED FINAL SLEEVES (H1-SELECTED ONLY) ===")
    for k, v in locked.items():
        lines.append(f"  {k:<20} -> {v}")

    # 2) Full 5-Sleeve x 8-Symbol Specialization Matrix
    lines.append("\n=== 2. FULL 5-SLEEVE x 8-SYMBOL SPECIALIZATION MATRIX ===")
    mat_rows = []
    locked_trades = {}
    for slv, sid in locked.items():
        df_ps, df_tr = run_sleeve_cfg(F, slv, sid, True)
        locked_trades[slv] = df_tr
        lines.append(f"\n[{slv} :: {sid}]")
        lines.append(f"  {'SYM':<4} {'MICRO':<6} {'N':>4} {'tr/yr':>5} {'H1_PF':>6} {'H2_PF':>6} {'22-25':>6} {'FULL':>6} {'2xPF':>6} {'NET$':>9} {'DD$':>8} {'uDD$':>7} {'5x':>3} {'H1OK':>4}")
        for _, r in df_ps.iterrows():
            s = r["symbol"]
            pf1 = r["gp_h1"] / max(r["gl_h1"], 1e-9)
            pf2 = r["gp_h2"] / max(r["gl_h2"], 1e-9)
            pfox = r["gp_ox"] / max(r["gl_ox"], 1e-9)
            pff = r["gp_full"] / max(r["gl_full"], 1e-9)
            pf2x = r["gp_2x"] / max(r["gl_2x"], 1e-9)
            h1ok = int(pf1 >= 1.05 and r["surv_h1"] == 1)
            lines.append(
                f"  {s:<4} {MICRO_SYM[s]:<6} {int(r['trades']):>4} {r['tr_yr']:>5.1f} {pf1:>6.2f} {pf2:>6.2f} {pfox:>6.2f} {pff:>6.2f} {pf2x:>6.2f} "
                f"{r['net_full']:>9,.0f} {r['mdd_usd']:>8,.0f} {r['mdd_usd']/MICRO_DIV[s]:>7,.0f} {int(r['surv_margin']):>3} {h1ok:>4}"
            )
            mat_rows.append({
                "sleeve": slv, "strategy_id": sid, "symbol": s, "micro": MICRO_SYM[s],
                "trades": int(r["trades"]), "tr_yr": round(r["tr_yr"], 1),
                "pf_h1": round(pf1, 3), "pf_h2_oos": round(pf2, 3), "pf_22_25": round(pfox, 3),
                "pf_full": round(pff, 3), "pf_2x": round(pf2x, 3),
                "net_full": round(r["net_full"], 0), "net_h1": round(r["net_h1"], 0), "net_h2": round(r["net_h2"], 0),
                "mdd_usd": round(r["mdd_usd"], 0), "micro_dd": round(r["mdd_usd"] / MICRO_DIV[s], 0),
                "surv_5x": int(r["surv_margin"]), "surv_h1": int(r["surv_h1"]),
            })
    mat_df = pd.DataFrame(mat_rows)
    mat_df.to_csv(OUT_DIR / "loop7b_symbol_matrix.csv", index=False)

    # 3) Causal H1-Only Symbol Filtering Test (strictly measured on UNTOUCHED OOS H2 & 2022-2025!)
    lines.append("\n=== 3. CAUSAL H1-ONLY SYMBOL FILTERING TEST (UNTOUCHED OOS H2 & 2022-2025) ===")
    for slv, sid in locked.items():
        sub = mat_df[mat_df.sleeve == slv]
        tdf = locked_trades[slv].copy()
        split = tdf["symbol"].map(lambda s: "2023-07-01" if s == "CLE" else "2022-01-01")
        tdf["is_h2"] = tdf["entry_time"] >= split
        tdf["is_225"] = tdf["is_h2"] & (tdf["entry_time"] < "2026-01-01")

        lines.append(f"\n[{slv} :: {sid}]")
        lines.append(f"  {'FILTER':<14} {'SYMS':<34} {'H2_N':>5} {'H2_PF':>6} {'H2_NET$':>10} {'22-25':>6} {'FULL_PF':>7}")
        h1_105 = sub[(sub.pf_h1 >= 1.05) & (sub.surv_h1 == 1)]["symbol"].tolist()
        h1_110 = sub[(sub.pf_h1 >= 1.10) & (sub.surv_h1 == 1)]["symbol"].tolist()
        tests = [
            ("ALL8", SYMBOLS),
            ("H1_SEL_105", h1_105),
            ("H1_SEL_110", h1_110),
            ("METALS", ASSET_GROUPS["METALS"]),
            ("ENERGY", ASSET_GROUPS["ENERGY"]),
            ("GRAINS", ASSET_GROUPS["GRAINS"]),
            ("CME5_MICROS", ASSET_GROUPS["CME5_MICROS"]),
        ]
        for fname, slist in tests:
            if not slist:
                lines.append(f"  {fname:<14} {'(none)':<34}     0   0.00          0   0.00    0.00")
                continue
            d = tdf[tdf.symbol.isin(slist)]
            h2 = d[d.is_h2]
            o225 = d[d.is_225]
            def _pf(x):
                gp, gl = x[x.net > 0].net.sum(), -x[x.net < 0].net.sum()
                return float(gp / max(gl, 1e-9)) if len(x) else 0.0
            lines.append(
                f"  {fname:<14} {','.join(slist):<34} {len(h2):>5} {_pf(h2):>6.2f} {h2.net.sum():>10,.0f} {_pf(o225):>6.2f} {_pf(d):>7.2f}"
            )

    # 4) Rolling 3y-train -> 1y-unseen-test Walk-Forward (2019..2026)
    lines.append("\n=== 4. ROLLING WALK-FORWARD (3y train -> 1y unseen test, 2019-2026): ADAPTIVE vs ALL8 ===")
    lines.append(f"  {'SLEEVE':<20} {'ALL8_N':>6} {'ALL8_PF':>7} {'ALL8_NET$':>10} | {'WF_N':>6} {'WF_PF':>6} {'WF_NET$':>10} {'DELTA_PF':>8}")
    for slv, sid in locked.items():
        tdf = locked_trades[slv].copy()
        tdf["yr"] = tdf["entry_time"].str[:4].astype(int)
        all_nets, wf_nets = [], []
        for y in range(2019, 2027):
            tr_w = tdf[(tdf.yr >= y - 3) & (tdf.yr <= y - 1)]
            te_w = tdf[tdf.yr == y]
            if len(te_w) == 0:
                continue
            all_nets.append(te_w["net"].to_numpy())
            keep_syms = []
            for s in SYMBOLS:
                ss = tr_w[tr_w.symbol == s]
                if len(ss) == 0:
                    continue
                gp, gl = ss[ss.net > 0].net.sum(), -ss[ss.net < 0].net.sum()
                if gp / max(gl, 1e-9) >= 1.05:
                    keep_syms.append(s)
            wf_te = te_w[te_w.symbol.isin(keep_syms)]
            if len(wf_te):
                wf_nets.append(wf_te["net"].to_numpy())
        aa = np.concatenate(all_nets) if all_nets else np.array([])
        ww = np.concatenate(wf_nets) if wf_nets else np.array([])
        apf = float(aa[aa > 0].sum() / max(-aa[aa < 0].sum(), 1e-9)) if len(aa) else 0.0
        wpf = float(ww[ww > 0].sum() / max(-ww[ww < 0].sum(), 1e-9)) if len(ww) else 0.0
        lines.append(
            f"  {slv:<20} {len(aa):>6} {apf:>7.2f} {aa.sum():>10,.0f} | {len(ww):>6} {wpf:>6.2f} {ww.sum():>10,.0f} {wpf - apf:>+8.2f}"
        )

    lines.append(f"\nLoop 7B complete in {time.time() - t0:.1f}s")
    txt = "\n".join(lines)
    (OUT_DIR / "loop7b_output.txt").write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
