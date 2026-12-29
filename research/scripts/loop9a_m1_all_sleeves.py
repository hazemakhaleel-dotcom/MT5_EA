#!/usr/bin/env python3
"""Phase 9A: Full MT5-parity M1 audit of all 5 Phase-7 sleeves (S1..S5) across all 8 symbols.

Uses mt5_parity_engine.py (C++20 M1 Model=1 Bid/Ask, 4-pt OHLC SL-first,
clean_median + max_spread_ticks=10.0, rt_fee=$4.50, exact 5x margin deposit).
Outputs: scratch/loop9a_m1_all_sleeves.csv + printed summary tables with
Total Gain % (Yrs), Avg/Yr %, and Max DD ($ / %).
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRATCH = Path(__file__).parent
sys.path.insert(0, str(SCRATCH))
import mt5_parity_engine as mp
import loop7a_sleeve_opt as l7a
import opt_engine as oe
import sr_tl_lib as st

SYMBOLS = mp.SYMBOLS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"


def _prev(arr: np.ndarray) -> np.ndarray:
    out = np.full_like(arr, np.nan, dtype=np.float64)
    out[1:] = arr[:-1]
    return out


def _fresh_h4_event(h_ot: np.ndarray, sig: np.ndarray) -> np.ndarray:
    out = np.zeros(len(sig), dtype=np.int8)
    for i in range(1, len(sig)):
        if h_ot[i] != h_ot[i - 1] and sig[i] != 0:
            out[i] = sig[i]
    return out


def _sess_mask(m: pd.DataFrame, sess: str) -> np.ndarray:
    if sess == "24H":
        return np.ones(len(m), dtype=bool)
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    if sess == "ACT":
        return (hhmm >= 700) & (hhmm < 1800)
    if sess == "EU_US":
        return (hhmm >= 600) & (hhmm < 2000)
    raise ValueError(sess)


def _valid_hct_mask(m: pd.DataFrame) -> np.ndarray:
    if "h_close_time" in m.columns:
        return ~pd.isna(m["h_close_time"]).to_numpy()
    return ~pd.isna(m["close_time"]).to_numpy()


def _active_span_yrs(tf_meta: dict, warmup_bars: int, valid_arr: np.ndarray | None = None) -> float:
    ts = tf_meta["ts"]
    idx0 = min(max(0, warmup_bars - 1), max(0, len(ts) - 1))
    if valid_arr is not None:
        nz = np.flatnonzero(valid_arr[idx0:])
        if len(nz) > 0:
            idx0 = idx0 + int(nz[0])
    return max(0.25, (int(ts[-1]) - int(ts[idx0])) / (365.25 * 86400.0))


def _portfolio_stats(sub: pd.DataFrame, tlogs: list[dict]) -> dict:
    dep = float(sub["start_bal"].sum())
    net = float(sub["net_af"].sum())
    tr = int(sub["trades"].sum())
    if tr == 0 or dep <= 0:
        return dict(dep=dep, tr=0, wr=0.0, pf=0.0, pf_h1=0.0, pf_h2=0.0, pf_22_25=0.0,
                    net=0.0, span_yrs=0.0, gain_pct=0.0, avg_yr_pct=0.0, dd_usd=0.0, dd_pct=0.0, surv_n=0, prof_n=0)

    # Exact closed-trade merged equity curve for the basket
    if tlogs:
        ev = sorted(tlogs, key=lambda x: (x["exit_ts"], x["entry_ts"]))
        eq = dep
        pk = dep
        mdd_u = 0.0
        mdd_p = 0.0
        for t in ev:
            eq += t["pnl_af"]
            if eq > pk:
                pk = eq
            du = pk - eq
            dp = (100.0 * du / pk) if pk > 0 else 0.0
            if du > mdd_u:
                mdd_u = du
            if dp > mdd_p:
                mdd_p = dp
        gp = sum(t["pnl_af"] for t in ev if t["pnl_af"] > 0)
        gl = sum(-t["pnl_af"] for t in ev if t["pnl_af"] <= 0)
        wins = sum(1 for t in ev if t["pnl_af"] > 0)
        H2_TS = 1640995200
        Y26_TS = 1767225600
        gp1 = sum(t["pnl_af"] for t in ev if t["entry_ts"] < H2_TS and t["pnl_af"] > 0)
        gl1 = sum(-t["pnl_af"] for t in ev if t["entry_ts"] < H2_TS and t["pnl_af"] <= 0)
        gp2 = sum(t["pnl_af"] for t in ev if t["entry_ts"] >= H2_TS and t["pnl_af"] > 0)
        gl2 = sum(-t["pnl_af"] for t in ev if t["entry_ts"] >= H2_TS and t["pnl_af"] <= 0)
        gp25 = sum(t["pnl_af"] for t in ev if H2_TS <= t["entry_ts"] < Y26_TS and t["pnl_af"] > 0)
        gl25 = sum(-t["pnl_af"] for t in ev if H2_TS <= t["entry_ts"] < Y26_TS and t["pnl_af"] <= 0)
        wr = 100.0 * wins / len(ev)
        pf = mp._pf(gp, gl)
        pf_h1 = mp._pf(gp1, gl1)
        pf_h2 = mp._pf(gp2, gl2)
        pf_22_25 = mp._pf(gp25, gl25)
    else:
        mdd_u = float(sub["eq_dd_usd"].sum())
        mdd_p = float(sub["eq_dd_pct"].max())
        wr = pf = pf_h1 = pf_h2 = pf_22_25 = 0.0

    # Annualized return accounts for CLE (6.3y) and NGE (9.6y) shorter histories
    ann_usd = float((sub["net_af"] / sub["span_yrs"]).sum())
    span_yrs = float(sub["span_yrs"].max())
    gain_pct = 100.0 * net / dep
    avg_yr_pct = 100.0 * ann_usd / dep
    return dict(
        dep=dep, tr=tr, wr=wr, pf=pf, pf_h1=pf_h1, pf_h2=pf_h2, pf_22_25=pf_22_25,
        net=net, span_yrs=span_yrs, gain_pct=gain_pct, avg_yr_pct=avg_yr_pct,
        dd_usd=mdd_u, dd_pct=mdd_p, surv_n=int(sub["surv"].sum()), prof_n=int((sub["net_af"] > 0).sum()),
    )


def run_cfg(F: dict, m1_map: dict, tf_meta_cache: dict, sleeve: str, sid: str) -> tuple[list[dict], dict[str, list[dict]]]:
    rows = []
    sym_logs: dict[str, list[dict]] = {}

    for sym in SYMBOLS:
        m1 = m1_map[sym]
        exit_sig = None
        fp_hold = 0
        be_r = 0.0
        trl_mode = 0
        trl_mult = 0.0
        trl_atr = None
        tp_d = None
        dir_mode = 0
        cap_mode = "dynamic_eq"
        risk_pct = 15.0
        warm = 490
        valid_mask = None

        if sleeve == "S1_H4_TL_BREAK":
            ltf_n, lr, buf, sess, slm, h4h, be_r, trl_m, cap, dmode = {
                "R2_M30_TRL15_H18_L":    ("M30", 3, 0.25, "ACT",   1.0, 18, 1.0, 1.5, "none",       1),
                "R2_M30_TRL12_H18_C15":  ("M30", 3, 0.25, "ACT",   1.0, 18, 1.0, 1.2, "dynamic_eq", 0),
                "R2_M30_EUUS_TRL15_C15": ("M30", 3, 0.25, "EU_US", 1.0, 18, 1.0, 1.5, "dynamic_eq", 0),
            }[sid]
            m = F[f"h4_{ltf_n.lower()}_lr{lr}"][sym]
            key = (f"h4_{ltf_n.lower()}_lr{lr}", sym)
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
            sig = np.where(g_u & (raw == 1), 1, np.where(g_d & (raw == -1), -1, 0)).astype(np.int8)
            sig = np.where(_sess_mask(m, sess) & _valid_hct_mask(m), sig, 0).astype(np.int8)
            sl_d = slm * hatr
            hold_bars = st.get_max_hold(ltf_n, h4h)
            trl_mode = 3
            trl_mult = trl_m
            trl_atr = hatr
            cap_mode = cap
            dir_mode = dmode
            warm = 205
            valid_mask = np.isfinite(hs200)

        elif sleeve == "S2_H4_SR_BREAK":
            slm, tpm, h4h, trl_mode, trl_mult = {
                "BASE_SP10":   (2.0, 0.0, 12, 0, 0.0),
                "SL2_TP6_H6":  (2.0, 6.0,  6, 0, 0.0),
                "SL15_TRL10":  (1.5, 0.0, 12, 3, 1.0),
                "SL35_TP6_T2": (3.5, 6.0,  6, 3, 2.0),
            }[sid]
            m = F["h4_lr3"][sym]
            key = ("h4_lr3", sym)
            srb, srbt = m["sr_break"].to_numpy(), m["sr_break_cnt"].to_numpy()
            atr = m["atr"].to_numpy(dtype=np.float64)
            sig = np.where((srb != 0) & (srbt >= 3), srb, 0).astype(np.int8)
            sl_d = slm * atr
            tp_d = (tpm * atr) if tpm > 0 else None
            hold_bars = h4h
            trl_atr = atr if trl_mode == 3 else None
            be_r = 0.0
            cap_mode = "dynamic_eq"
            warm = 490

        elif sleeve == "S3_D1_DIP_SNIPER":
            ltf_n, setup, sess, slm, tpm, hold_h, be_r, trl_m, cap = {
                "R2_H1_DKELT15_L_BE1_TP20D": ("H1", "DKELT15_L", "ACT", 0.75, 2.00, 72, 1.0, 0.0,  "none"),
                "R2_H1_DKELT15_L_TP20D":     ("H1", "DKELT15_L", "ACT", 0.75, 2.00, 72, 0.0, 0.0,  "none"),
                "R2_H1_DKELT15_L_TRL075D":   ("H1", "DKELT15_L", "ACT", 0.75, 0.00, 72, 1.0, 0.75, "none"),
                "R1_H1_OR_L_TP15D":          ("H1", "OR_L",      "ACT", 0.75, 1.50, 48, 0.0, 0.0,  "none"),
                "R2_H1_DKELT15_L_TP20D_C15": ("H1", "DKELT15_L", "ACT", 0.75, 2.00, 72, 0.0, 0.0,  "dynamic_eq"),
            }[sid]
            m = F[f"d1_{ltf_n.lower()}"][sym]
            key = (f"d1_{ltf_n.lower()}", sym)
            bph = int(60 / st.TF_MINUTES[ltf_n])
            c, lclv, lph = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy()
            hc, hs200, hatr, hrsi, hk15 = (
                m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy(),
                m["h_rsi2"].to_numpy(), m["h_kelt15_lo"].to_numpy(),
            )
            h_up = np.isfinite(hs200) & (hc > hs200)
            tu = (c > lph) & np.isfinite(lclv) & (lclv > 0.2)
            if setup == "DKELT15_L":
                su = h_up & np.isfinite(hk15) & (hc < hk15)
            else:
                su = h_up & ((np.isfinite(hrsi) & (hrsi < 15)) | (np.isfinite(hk15) & (hc < hk15)))
            sig = np.where(su & tu & _sess_mask(m, sess) & _valid_hct_mask(m), 1, 0).astype(np.int8)
            sl_d = slm * hatr
            tp_d = (tpm * hatr) if tpm > 0 else None
            hold_bars = hold_h * bph
            if trl_m > 0:
                trl_mode = 3
                trl_mult = trl_m
                trl_atr = hatr
            elif be_r > 0:
                trl_mode = 1
            cap_mode = cap
            warm = 205
            valid_mask = np.isfinite(hs200)

        elif sleeve == "S4_D1_REGIME_BO":
            erh, erl, trm, slm, tpm, h4h, be_r, trl_m, cap = {
                "R2_ER2520_BOTL_TRL15_H12": ("BO_OR_TL", 0.20, 0.25, 1.5, 0.0, 12, 1.0, 1.5, "none")[2],
            } if False else {
                "R2_ER2520_BOTL_TRL15_H12": (0.25, 0.20, "BO_OR_TL", 1.5, 0.0, 12, 1.0, 1.5, "none"),
                "R1_ER2520_BO_TRL15_H12":   (0.25, 0.20, "BO_HV",    1.5, 0.0, 12, 1.0, 1.5, "none"),
                "R1_ER2520_SRTL_TP3":       (0.25, 0.20, "SRTL_HV",  1.5, 3.0, 12, 0.0, 0.0, "none"),
                "R2_ER2520_BOTL_TRL15_C15": (0.25, 0.20, "BO_OR_TL", 1.5, 0.0, 12, 1.0, 1.5, "dynamic_eq"),
            }[sid]
            m = F["d1_h4"][sym]
            key = ("d1_h4", sym)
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
            sig = np.where(_valid_hct_mask(m), sig, 0).astype(np.int8)
            sl_d = slm * atr
            tp_d = (tpm * atr) if tpm > 0 else None
            hold_bars = h4h
            if trl_m > 0:
                trl_mode = 3
                trl_mult = trl_m
                trl_atr = atr
            cap_mode = cap
            warm = 490
            valid_mask = np.isfinite(hs200)

        elif sleeve == "S5_D1_DIVERSIFIER":
            fam, p1, ek, slm, mh, be_r, trl_m, cap = {
                "R2_KELT25_B_TRL15_H15": ("KELT", 2.5, "SMA5",   1.5, 15, 1.0, 1.5, "none"),
                "R1_KELT25_B_BE1_SMA5":  ("KELT", 2.5, "SMA5",   1.5, 15, 1.0, 0.0, "none"),
                "R2_PVT55_FP_C15":       ("PVT",  55., "FIRSTP", 1.5, 10, 0.0, 0.0, "dynamic_eq"),
            }[sid]
            m = F["d1"][sym]
            key = ("d1", sym)
            c, atr = m["c"].to_numpy(), m["atr"].to_numpy()
            pvt, s200 = m["pvt_eq"].to_numpy(), m["sma200"].to_numpy()
            sma5 = m["sma5"].to_numpy()
            k25_lo, k25_hi = m["kelt25_lo"].to_numpy(), m["kelt25_hi"].to_numpy()
            up, dn = np.isfinite(s200) & (c > s200), np.isfinite(s200) & (c < s200)
            if fam == "KELT":
                sig = np.where(up & np.isfinite(k25_lo) & (c < k25_lo), 1,
                               np.where(dn & np.isfinite(k25_hi) & (c > k25_hi), -1, 0)).astype(np.int8)
            else:
                sig = np.where(np.isfinite(pvt) & (pvt >= p1), 1,
                               np.where(np.isfinite(pvt) & (pvt <= -p1), -1, 0)).astype(np.int8)
            if ek == "SMA5":
                ex_l = np.isfinite(sma5) & (c >= sma5)
                ex_s = np.isfinite(sma5) & (c <= sma5)
                exit_sig = np.where(ex_l & ex_s, 2, np.where(ex_l, 1, np.where(ex_s, -1, 0))).astype(np.int8)
            elif ek == "FIRSTP":
                fp_hold = 1
            sl_d = slm * atr
            hold_bars = mh
            if trl_m > 0:
                trl_mode = 3
                trl_mult = trl_m
                trl_atr = atr
            elif be_r > 0:
                trl_mode = 1
            cap_mode = cap
            warm = 205
            valid_mask = np.isfinite(s200)
        else:
            raise KeyError(sleeve)

        if key not in tf_meta_cache:
            tf_meta_cache[key] = mp.prep_tf_arrays(m)
        tf_meta = tf_meta_cache[key]

        r = mp.sim_mt5_parity(
            tf_meta, m1, sym, sig, sl_d, tp_d,
            hold_bars=hold_bars, risk_pct=risk_pct, sl_cap_mode=cap_mode,
            spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
            trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
            trail_atr_mult=trl_mult, trail_atr_arr=trl_atr,
            warmup_bars=warm, dir_mode=dir_mode,
            exit_sig_arr=exit_sig, first_profit_min_hold=fp_hold,
            return_trades=True,
        )
        tlog = r.pop("trades_log")
        act_span = _active_span_yrs(tf_meta, warm, valid_mask)
        r["span_yrs"] = act_span
        r["tr_yr"] = r["trades"] / act_span
        r["total_gain_pct"] = 100.0 * r["net_af"] / r["start_bal"]
        r["avg_yr_pct"] = r["total_gain_pct"] / act_span
        r["sleeve"] = sleeve
        r["config"] = sid
        rows.append(r)
        sym_logs[sym] = tlog

    return rows, sym_logs


def main():
    t0 = time.time()
    print("Loading frames & M1 caches...", flush=True)
    F = l7a.build_all_frames()
    m1_map = {s: mp.load_m1(s) for s in SYMBOLS}
    tf_meta_cache: dict = {}
    print(f"Loaded in {time.time() - t0:.1f}s", flush=True)

    configs = [
        ("S1_H4_TL_BREAK", "R2_M30_TRL15_H18_L"),
        ("S1_H4_TL_BREAK", "R2_M30_TRL12_H18_C15"),
        ("S1_H4_TL_BREAK", "R2_M30_EUUS_TRL15_C15"),
        ("S2_H4_SR_BREAK", "BASE_SP10"),
        ("S2_H4_SR_BREAK", "SL2_TP6_H6"),
        ("S2_H4_SR_BREAK", "SL15_TRL10"),
        ("S2_H4_SR_BREAK", "SL35_TP6_T2"),
        ("S3_D1_DIP_SNIPER", "R2_H1_DKELT15_L_BE1_TP20D"),
        ("S3_D1_DIP_SNIPER", "R2_H1_DKELT15_L_TP20D"),
        ("S3_D1_DIP_SNIPER", "R2_H1_DKELT15_L_TRL075D"),
        ("S3_D1_DIP_SNIPER", "R1_H1_OR_L_TP15D"),
        ("S3_D1_DIP_SNIPER", "R2_H1_DKELT15_L_TP20D_C15"),
        ("S4_D1_REGIME_BO", "R2_ER2520_BOTL_TRL15_H12"),
        ("S4_D1_REGIME_BO", "R1_ER2520_BO_TRL15_H12"),
        ("S4_D1_REGIME_BO", "R1_ER2520_SRTL_TP3"),
        ("S4_D1_REGIME_BO", "R2_ER2520_BOTL_TRL15_C15"),
        ("S5_D1_DIVERSIFIER", "R2_KELT25_B_TRL15_H15"),
        ("S5_D1_DIVERSIFIER", "R1_KELT25_B_BE1_SMA5"),
        ("S5_D1_DIVERSIFIER", "R2_PVT55_FP_C15"),
    ]

    all_rows = []
    all_logs = {}
    t1 = time.time()
    for sleeve, sid in configs:
        rows, sym_logs = run_cfg(F, m1_map, tf_meta_cache, sleeve, sid)
        all_rows.extend(rows)
        all_logs[(sleeve, sid)] = sym_logs
    df = pd.DataFrame(all_rows)
    out_csv = SCRATCH / "loop9a_m1_all_sleeves.csv"
    df.to_csv(out_csv, index=False)
    print(f"Simulated {len(configs)} configs x 8 symbols = {len(df)} runs in {time.time() - t1:.1f}s -> {out_csv}\n", flush=True)

    print("=== PHASE 9A: ALL-8 PORTFOLIO SUMMARY (M1 MT5-PARITY, SP_CLEAN, MAX_SP=10t, $4.50 RT FEE) ===")
    hdr = f"{'Sleeve':<17} {'Config':<26} | {'Dep':>8} | {'Tr':>4} {'WR%':>5} | {'H1':>5} {'H2':>5} {'22-25':>5} {'Full':>5} | {'NetAF':>10} | {'Gain%(Yrs)':>14} | {'Avg/Yr':>7} | {'MaxDD($/%)':>16} | {'P/S':>5}"
    print(hdr)
    print("-" * len(hdr))
    for sleeve, sid in configs:
        sub = df[(df["sleeve"] == sleeve) & (df["config"] == sid)]
        logs = [t for s in SYMBOLS for t in all_logs[(sleeve, sid)][s]]
        p = _portfolio_stats(sub, logs)
        print(
            f"{sleeve:<17} {sid:<26} | ${p['dep']:>7,.0f} | {p['tr']:>4} {p['wr']:5.1f} | "
            f"{p['pf_h1']:5.2f} {p['pf_h2']:5.2f} {p['pf_22_25']:5.2f} {p['pf']:5.2f} | "
            f"${p['net']:>9,.0f} | {p['gain_pct']:+6.1f}%({p['span_yrs']:4.1f}y) | {p['avg_yr_pct']:+6.1f}% | "
            f"${p['dd_usd']:>7,.0f}/{p['dd_pct']:4.1f}% | {p['prof_n']}/{p['surv_n']}"
        )

    print("\n=== PHASE 9A: H1-SELECTED BASKET (ONLY SYMBOLS WITH H1 PF >= 1.15, CAUSAL) ===")
    print(hdr + " | Syms")
    print("-" * (len(hdr) + 18))
    for sleeve, sid in configs:
        sub = df[(df["sleeve"] == sleeve) & (df["config"] == sid) & (df["pf_h1"] >= 1.15)]
        syms = list(sub["symbol"])
        if not syms:
            print(f"{sleeve:<17} {sid:<26} | (none passed H1 PF>=1.15)")
            continue
        logs = [t for s in syms for t in all_logs[(sleeve, sid)][s]]
        p = _portfolio_stats(sub, logs)
        print(
            f"{sleeve:<17} {sid:<26} | ${p['dep']:>7,.0f} | {p['tr']:>4} {p['wr']:5.1f} | "
            f"{p['pf_h1']:5.2f} {p['pf_h2']:5.2f} {p['pf_22_25']:5.2f} {p['pf']:5.2f} | "
            f"${p['net']:>9,.0f} | {p['gain_pct']:+6.1f}%({p['span_yrs']:4.1f}y) | {p['avg_yr_pct']:+6.1f}% | "
            f"${p['dd_usd']:>7,.0f}/{p['dd_pct']:4.1f}% | {p['prof_n']}/{p['surv_n']} | {','.join(syms)}"
        )

    print("\n=== TOP STRONG (SLEEVE, SYMBOL) PAIRS (H1>=1.20, H2>=1.20, Full>=1.35, EqDD<=35%, Surv=1) ===")
    strong = df[
        (df["pf_h1"] >= 1.20) & (df["pf_h2"] >= 1.20) & (df["pf_full"] >= 1.35) &
        (df["eq_dd_pct"] <= 35.0) & (df["surv"] == 1) & (df["trades"] >= 15)
    ].sort_values(["pf_h1", "pf_full"], ascending=False)
    shdr = f"{'Sleeve':<17} {'Config':<26} {'Sym':<4} | {'Dep':>8} | {'Tr':>3} {'WR%':>5} | {'H1':>5} {'H2':>5} {'22-25':>5} {'Full':>5} | {'NetAF':>9} | {'Gain%(Yrs)':>14} | {'Avg/Yr':>7} | {'MaxDD($/%)':>16}"
    print(shdr)
    print("-" * len(shdr))
    for _, r in strong.head(35).iterrows():
        print(
            f"{r['sleeve']:<17} {r['config']:<26} {r['symbol']:<4} | ${r['start_bal']:>7,.0f} | "
            f"{int(r['trades']):>3} {r['wr_pct']:5.1f} | {r['pf_h1']:5.2f} {r['pf_h2']:5.2f} {r['pf_22_25']:5.2f} {r['pf_full']:5.2f} | "
            f"${r['net_af']:>8,.0f} | {r['total_gain_pct']:+6.1f}%({r['span_yrs']:4.1f}y) | {r['avg_yr_pct']:+6.1f}% | "
            f"${r['eq_dd_usd']:>7,.0f}/{r['eq_dd_pct']:4.1f}%"
        )

    print("\n=== PER-SYMBOL DETAIL: TOP 1 CONFIG PER SLEEVE (RANKED BY H1 PF ON ALL8) ===")
    for sleeve in ["S1_H4_TL_BREAK", "S2_H4_SR_BREAK", "S3_D1_DIP_SNIPER", "S4_D1_REGIME_BO", "S5_D1_DIVERSIFIER"]:
        sub_s = df[df["sleeve"] == sleeve]
        best_sid = None
        best_h1 = -1.0
        for sid in sub_s["config"].unique():
            ss = sub_s[sub_s["config"] == sid]
            logs = [t for s in SYMBOLS for t in all_logs[(sleeve, sid)][s]]
            p = _portfolio_stats(ss, logs)
            if p["pf_h1"] > best_h1:
                best_h1 = p["pf_h1"]
                best_sid = sid
        print(f"\n-- {sleeve} / {best_sid} --")
        ss = sub_s[sub_s["config"] == best_sid]
        for _, r in ss.iterrows():
            print(
                f"  {r['symbol']:<4} Dep=${r['start_bal']:>7,.0f} | Tr={int(r['trades']):>3} WR={r['wr_pct']:4.1f}% | "
                f"H1={r['pf_h1']:4.2f} H2={r['pf_h2']:4.2f} 22-25={r['pf_22_25']:4.2f} Full={r['pf_full']:4.2f} | "
                f"NetAF=${r['net_af']:>8,.0f} | Gain={r['total_gain_pct']:+6.1f}%({r['span_yrs']:.1f}y) Avg/Yr={r['avg_yr_pct']:+5.1f}% | "
                f"DD=${r['eq_dd_usd']:>7,.0f}/{r['eq_dd_pct']:4.1f}% | SZ={int(r['skips_size'])} SP={int(r['skips_spread'])} Surv={int(r['surv'])}"
            )


if __name__ == "__main__":
    main()
