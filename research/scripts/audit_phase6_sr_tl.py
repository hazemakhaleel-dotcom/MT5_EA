#!/usr/bin/env python3
"""Phase 6 Deep Audit:
1) Zero look-ahead parsed-datetime proof & exact math error=0.0 across 100% of trades
2) Full durability, 2x-cost stress, Long vs Short, worst trade, exit reasons, 5x & Micro DDs, <=25%/<=15% caps
3) Year-by-year net PnL (2016-2026)
4) Parameter plateau check on #1 Phase 6 winner (H4->M30 LTF_TL_DBRK_SMA_HOLD6H_SL1H)
5) Portfolio correlation & synergy vs Phase 5 D1/MTF ALL5 portfolio (+ total trades/yr!)."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import audit_mtf_winners as am5
import sr_tl_lib as st
import audit_all_winners as aw
import explore_swing as es

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
FOCUS4 = ["GCE", "SIE", "CLE", "CPE"]
FOCUS6 = ["GCE", "SIE", "CLE", "CPE", "NGE", "PLE"]
SPECS = rt.SPECS
MICRO_DIV = am5.MICRO_DIV
MICRO_SYM = am5.MICRO_SYM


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


def run_candidate(h4_frames: dict, ltf_cache: dict, ltf_n: str, cname: str, syms=SYMBOLS,
                  sl_mult=1.0, tp_mult=2.0, hold_h4=6, brk_buf=0.25) -> pd.DataFrame:
    pair = "H4" if ltf_n == "H4" else f"H4->{ltf_n}"
    mh = st.get_max_hold(ltf_n, hold_h4)
    act = ltf_n in ("M30", "M15")
    logs = []

    for sym in syms:
        if ltf_n == "H4":
            m = h4_frames[sym].copy()
            m["h_close_time"] = m["close_time"]
            m["h_sma20"] = m["sma20"]
            c, vr = m["c"].to_numpy(), m["vr"].to_numpy()
            atr = m["atr"].to_numpy()
            sr_b, sr_bc = m["sr_break"].to_numpy(), m["sr_break_cnt"].to_numpy()
            tl_b = m["tl_break"].to_numpy()
            hv13 = np.isfinite(vr) & (vr >= 1.3)
            lv_col = np.full(len(c), np.nan)
            if cname == "SR_BRK_CNT3_H12":
                sig = np.where(sr_bc >= 3, sr_b, 0).astype(np.int8)
                res = l5.sim_mtf(m, sym, pair, "H4_SR_BREAK", cname, sig, "FIXED", 2.0 * atr, None, st.get_max_hold("H4", 12), 1, False, True)
            elif cname == "SRTL_BRK_HV13_L":
                bt = np.where((tl_b != 0) & hv13, tl_b, np.where((sr_b != 0) & hv13, sr_b, 0)).astype(np.int8)
                sig = np.where(bt == 1, 1, 0).astype(np.int8)
                res = l5.sim_mtf(m, sym, pair, "H4_UNIFIED", cname, sig, "TP_SL", 1.5 * atr, 3.0 * atr, st.get_max_hold("H4", 12), 1, False, True)
            elif cname == "SR_BRK_HV13_TP2_SL1":
                sig = np.where(hv13, sr_b, 0).astype(np.int8)
                res = l5.sim_mtf(m, sym, pair, "H4_SR_BREAK", cname, sig, "TP_SL", 1.0 * atr, 2.0 * atr, st.get_max_hold("H4", 6), 1, False, True)
            else:
                raise KeyError(cname)
            tl_res_n = m["tl_res_next"].to_numpy()
            sr_res_n = m["sr_res_px"].to_numpy()
            for tr in res["trades_log"]:
                tr["span_tag"] = sym
            logs.extend(res["trades_log"])
        else:
            m = st.merge_h4_sr_tl_to_ltf(ltf_cache[ltf_n][sym], h4_frames[sym])
            c = m["c"].to_numpy()
            c_prev = _prev(c)
            hc, hatr, hvr = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_vr"].to_numpy()
            hs200 = m["h_sma200"].to_numpy()
            h_ot = m["h_open_time"].to_numpy()
            h_sr_b = m["h_sr_break"].to_numpy()
            h_tl_sup, h_tl_res = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
            ha_ok = np.isfinite(hatr) & (hatr > 0.0)
            htf_up = np.isfinite(hs200) & (hc > hs200)
            htf_dn = np.isfinite(hs200) & (hc < hs200)

            if cname == "LTF_TL_DBRK_SMA":
                tl_up = ha_ok & np.isfinite(h_tl_res) & np.isfinite(c_prev) & (c_prev <= h_tl_res + 0.15 * hatr) & (c > h_tl_res + brk_buf * hatr)
                tl_dn = ha_ok & np.isfinite(h_tl_sup) & np.isfinite(c_prev) & (c_prev >= h_tl_sup - 0.15 * hatr) & (c < h_tl_sup - brk_buf * hatr)
                raw = np.where(tl_up & ~tl_dn, 1, np.where(tl_dn & ~tl_up, -1, 0)).astype(np.int8)
                sig = np.where((htf_up & (raw == 1)) | (htf_dn & (raw == -1)), raw, 0).astype(np.int8)
                res = l5.sim_mtf(m, sym, pair, "H4_TL_BREAK", cname, sig, "FIXED", sl_mult * hatr, None, mh, 1, act, True)
            elif cname == "FH4_SR_BRK_HV13_TP2":
                fh_sr_hv = _fresh_h4_event(h_ot, np.where(np.isfinite(hvr) & (hvr >= 1.3), h_sr_b, 0).astype(np.int8))
                res = l5.sim_mtf(m, sym, pair, "H4_SR_BREAK", cname, fh_sr_hv, "TP_SL", 1.0 * hatr, 2.0 * hatr, st.get_max_hold(ltf_n, 12), 1, False if ltf_n == "H1" else act, True)
            else:
                raise KeyError(cname)
            logs.extend(res["trades_log"])

    return pd.DataFrame(logs)


def calc_metrics(df: pd.DataFrame, syms: list):
    split = df["symbol"].map(lambda s: "2023-07-01" if s == "CLE" else "2022-01-01")
    def m(x):
        if len(x) == 0:
            return 0, 0.0, 0.0, 0.0
        gp, gl = x[x.net > 0].net.sum(), -x[x.net < 0].net.sum()
        return len(x), 100.0 * (x.net > 0).mean(), float(x.net.sum()), float(gp / max(gl, 1e-9))
    n, wr, net, pf = m(df)
    _, _, _, pf1 = m(df[df.entry_time < split])
    _, _, _, pf2 = m(df[df.entry_time >= split])
    _, _, ex26, pfex = m(df[df.entry_time < "2026-01-01"])
    _, _, _, pf225 = m(df[(df.entry_time >= split) & (df.entry_time < "2026-01-01")])
    # Approximate exact trades/yr using 6.65 for CLE, 9.95 for NGE, 10.35 for others
    span_map = {s: (6.65 if s == "CLE" else (9.95 if s == "NGE" else 10.35)) for s in syms}
    tr_yr = sum(int((df.symbol == s).sum()) / span_map[s] for s in syms)
    return n, tr_yr, wr, net, ex26, pf, pf1, pf2, pf225, pfex


def main():
    t0 = time.time()
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    h4_base = {s: l5.build_tf_frame(s, "H4", dmaps[s]) for s in SYMBOLS}
    h4_frames = {s: st.add_causal_trendlines(st.add_causal_sr_zones(h4_base[s])) for s in SYMBOLS}
    ltf_cache = {
        "H1": {s: l5.build_tf_frame(s, "H1", dmaps[s]) for s in SYMBOLS},
        "M30": {s: l5.build_tf_frame(s, "M30", dmaps[s]) for s in SYMBOLS},
    }

    targets = [
        ("H4->M30_TL_DBRK_SMA", "M30", "LTF_TL_DBRK_SMA", SYMBOLS),
        ("H4->H1_TL_DBRK_SMA",  "H1",  "LTF_TL_DBRK_SMA", SYMBOLS),
        ("H4->H1_SR_BRK_HV13",  "H1",  "FH4_SR_BRK_HV13_TP2", FOCUS4),
        ("H4_SR_BRK_CNT3",      "H4",  "SR_BRK_CNT3_H12", SYMBOLS),
        ("H4_SRTL_BRK_HV13_L",  "H4",  "SRTL_BRK_HV13_L", FOCUS4),
        ("H4_SR_BRK_HV13",      "H4",  "SR_BRK_HV13_TP2_SL1", FOCUS4),
    ]

    lines = []
    tdfs = {}
    lines.append("=== 1. ZERO LOOK-AHEAD PARSED-DATETIME PROOF & MATH CHECK ===")
    for lbl, ltf_n, cname, syms in targets:
        df = run_candidate(h4_frames, ltf_cache, ltf_n, cname, syms)
        tdfs[lbl] = (df, syms)
        hc = pd.to_datetime(df["htf_close"])
        lc = pd.to_datetime(df["ltf_close"])
        et = pd.to_datetime(df["entry_time"])
        xt = pd.to_datetime(df["exit_time"])
        bad = int((hc > lc).sum()) + int((lc > et).sum()) + int((et > xt).sum())
        max_err = max(
            abs(t["dir"] * (t["exit_px"] - t["entry_px"]) * SPECS[t["symbol"]][0] - t["cost"] - t["net"])
            for _, t in df.iterrows()
        )
        assert bad == 0, f"LOOKAHEAD DETECTED in {lbl}: {bad}"
        assert max_err < 1e-6, f"MATH ERR in {lbl}: {max_err}"
        lines.append(f"\n[{lbl}] trades={len(df)} | bad_ts={bad} | max_math_err={max_err:.8f}")
        for sym in ("GCE", "CLE"):
            for _, t in df[df["symbol"] == sym].head(3).iterrows():
                lines.append(f"  {sym} d={t['dir']:+d} htf_c={t['htf_close']} <= ltf_c={t['ltf_close']} <= en={t['entry_time'][:16]}@{t['entry_px']:.4f} -> ex={t['exit_time'][:16]}@{t['exit_px']:.4f} {t['reason']:<7} net={t['net']:>9,.2f}")

    lines.append("\n=== 2. FULL DURABILITY, 2x-COST STRESS, RISK CAPS & MICRO-CONTRACT DDs ===")
    for lbl, ltf_n, cname, syms in targets:
        df = tdfs[lbl][0].copy()
        n, tr_yr, wr, net, ex26, pf, pf1, pf2, pf225, pfex = calc_metrics(df, syms)
        n2 = df.net - df.symbol.map(lambda s: SPECS[s][1] + SPECS[s][2])
        pf2x = float(n2[n2 > 0].sum() / max(-n2[n2 < 0].sum(), 1e-9))
        lnet = float(df[df.dir == 1].net.sum())
        snet = float(df[df.dir == -1].net.sum())
        lines.append(
            f"\n[{lbl} ({len(syms)} syms)] n={n} ({tr_yr:.1f}/yr, {tr_yr/len(syms):.1f}/yr/sym) wr={wr:.1f}% "
            f"PF={pf:.2f} (H1={pf1:.2f} | OOS_H2={pf2:.2f} | OOS_22_25={pf225:.2f} | ex26={pfex:.2f}) "
            f"2x_PF={pf2x:.2f} net=${net:,.0f} (ex26=${ex26:,.0f}) L=${lnet:,.0f} S=${snet:,.0f} worst=${df.net.min():,.0f}"
        )
        lines.append("  Exit reasons: " + str(df.groupby("reason")["net"].agg(["count", "mean", "sum"]).round(0).to_dict("index")))
        df["sl_usd"] = np.abs(df.entry_px - df.sl_init) * df.symbol.map(lambda s: SPECS[s][0])
        df["sl_pct"] = df.sl_usd / df.symbol.map(lambda s: 5.0 * SPECS[s][3])
        for sym in syms:
            sub = df[df.symbol == sym]
            gp, gl = sub[sub.net > 0].net.sum(), -sub[sub.net < 0].net.sum()
            spf = float(gp / max(gl, 1e-9))
            swr = 100.0 * (sub.net > 0).mean() if len(sub) else 0.0
            sb, mg = 5.0 * SPECS[sym][3], SPECS[sym][3]
            eq = pk = sb
            mdd = 0.0
            ok = 1
            for v in sub.net.values:
                eq += v
                pk = max(pk, eq)
                mdd = max(mdd, pk - eq)
                if eq < mg:
                    ok = 0
            lines.append(f"    {sym} ({MICRO_SYM[sym]:<5}): n={len(sub):>4} wr={swr:5.1f}% pf={spf:4.2f} net=${sub.net.sum():>9,.0f} dd=${mdd:>7,.0f} (micro_dd~${mdd/MICRO_DIV[sym]:>6,.0f}) 5x={ok}")
        for cap in (0.25, 0.15):
            sc = df[df.sl_pct <= cap]
            if len(sc) == 0:
                continue
            cgp, cgl = sc[sc.net > 0].net.sum(), -sc[sc.net < 0].net.sum()
            cpf = float(cgp / max(cgl, 1e-9))
            sm = sum(int(all(eq >= SPECS[s][3] for eq in (5 * SPECS[s][3] + sc[sc.symbol == s].net.cumsum()))) for s in syms)
            lines.append(f"  -> cap<={int(cap*100)}%: n={len(sc)} wr={100*(sc.net>0).mean():.1f}% net=${sc.net.sum():,.0f} pf={cpf:.2f} surv={sm}/{len(syms)}")

    lines.append("\n=== 3. YEAR-BY-YEAR NET PnL ($) ===")
    yr = {lbl: tdfs[lbl][0].assign(yr=tdfs[lbl][0].entry_time.str[:4]).groupby("yr")["net"].sum().round(0) for lbl in tdfs}
    lines.append(pd.DataFrame(yr).fillna(0).astype(int).to_string())

    lines.append("\n=== 4. PARAMETER PLATEAU CHECK: H4->M30 LTF_TL_DBRK_SMA (ALL8) ===")
    lines.append(f"{'L=R':>3} {'BUF':>4} {'SLxH':>4} {'HLD':>3} | {'N':>4} {'tr/yr':>5} {'WR%':>5} {'PF':>5} {'H1':>5} {'H2':>5} {'22-25':>5} {'ex26':>5} {'NET$':>9}")
    # Test pivot L=R in {2,3,5}, brk_buf in {0.15,0.25,0.40}, SL in {0.75,1.0,1.25}, HOLD in {4,6,8}
    h4_lr = {3: h4_frames}
    for lr in (2, 5):
        h4_lr[lr] = {s: st.add_causal_trendlines(st.add_causal_sr_zones(h4_base[s], left=lr, right=lr), left=lr, right=lr) for s in SYMBOLS}
    grid = [
        (2, 0.25, 1.00, 6), (5, 0.25, 1.00, 6),
        (3, 0.15, 1.00, 6), (3, 0.25, 1.00, 6), (3, 0.40, 1.00, 6),
        (3, 0.25, 0.75, 6), (3, 0.25, 1.25, 6),
        (3, 0.25, 1.00, 4), (3, 0.25, 1.00, 8),
    ]
    for lr, bf, slm, hld in grid:
        dg = run_candidate(h4_lr[lr], ltf_cache, "M30", "LTF_TL_DBRK_SMA", SYMBOLS, sl_mult=slm, hold_h4=hld, brk_buf=bf)
        n, tr_yr, wr, net, _, pf, pf1, pf2, pf225, pfex = calc_metrics(dg, SYMBOLS)
        lines.append(f"{lr:>3} {bf:>4.2f} {slm:>4.2f} {hld:>3} | {n:>4} {tr_yr:>5.1f} {wr:>5.1f} {pf:>5.2f} {pf1:>5.2f} {pf2:>5.2f} {pf225:>5.2f} {pfex:>5.2f} {net:>9,.0f}")

    lines.append("\n=== 5. CROSS-TIMEFRAME PORTFOLIO CORRELATION & SYNERGY VS PHASE 5 (2017-2026) ===")
    # Load Phase 5 D1/MTF curves (exact match to audit_mtf_winners.py)
    import loop3_pvt_composite as l3
    d1_frames = {s: l5.build_tf_frame(s, "D1", dmaps[s]) for s in SYMBOLS}
    frames5 = {"D1": d1_frames, "H4": h4_base, "H1": ltf_cache["H1"]}
    p5_rsi15 = am5.run_mtf_cfg(frames5, "D1", "H1", "DRSI15_L_TP15D", SYMBOLS)
    p5_regbo = am5.run_mtf_cfg(frames5, "D1", "H4", "REG_BO_TP2", FOCUS4)

    data_rt = {s: rt.load_data(s, "D1") for s in SYMBOLS}
    specs_rt = {sp.strategy_id: sp for sp in rt.build_strategies()}
    data_sw = {(s, "D1"): es.load_swing(s, "D1") for s in SYMBOLS}
    d1_pvt_d = {s: l3.compute_pvt_pillars(s, "D1", dmaps[s]) for s in SYMBOLS}

    port_logs = {
        "P6_M30_TL_SMA": tdfs["H4->M30_TL_DBRK_SMA"][0],
        "P6_H1_SR_HV13": tdfs["H4->H1_SR_BRK_HV13"][0],
        "P6_H4_SRTL_L":  tdfs["H4_SRTL_BRK_HV13_L"][0],
        "P6_H4_SR_C3":   tdfs["H4_SR_BRK_CNT3"][0],
        "MTF_D1H1_RSI15": p5_rsi15,
        "MTF_D1H4_REGBO": p5_regbo,
        "D1_PVT60": pd.DataFrame([t for s in SYMBOLS for t in l3.sim_pvt(d1_pvt_d[s], "PVT60", 0.34, 0.33, 0.33, 60.0, False, "FIRSTP", 1.5, True)["trades_log"]]),
        "D1_KELT25_B": pd.DataFrame([t for s in SYMBOLS for t in aw.run_swing_trades(data_sw, s, "D1", "KELT2.5_SMA200_B_SMA5_SL1.5")]),
        "D1_A_N2_SMA50": pd.DataFrame([t for s in SYMBOLS for t in rt.simulate(data_rt[s], specs_rt["A_N2_SMA50_L_M1_SL20"], True)["trades_log"]]),
    }
    mser = {k: v.assign(ym=v.entry_time.str[:7]).groupby("ym")["net"].sum() for k, v in port_logs.items()}
    mdf = pd.DataFrame(mser).fillna(0.0)
    mdf = mdf[mdf.index >= "2017-01"]
    lines.append(mdf.corr().round(2).to_string())

    def port_stats(label, cols, yr_trades):
        x = mdf[cols].sum(axis=1)
        tot = float(x.sum())
        cum = x.cumsum()
        pk = np.maximum.accumulate(np.maximum(0.0, cum))
        dd = float(np.max(pk - cum))
        sd = float(x.std(ddof=1))
        sh = (float(x.mean()) / sd) * np.sqrt(12.0) if sd > 0 else 0.0
        pos = 100.0 * float((x > 0).mean())
        return f"  {label:<44} | {yr_trades:>5.0f}/yr | net=${tot:>9,.0f} | mo_DD=${dd:>7,.0f} | ret/DD={tot/max(dd,1):>5.2f} | Sh={sh:>4.2f} | pos={pos:>5.1f}%"

    lines.append("\n--- Closed-Month Portfolio Combos (2017-2026) ---")
    lines.append(port_stats("P6_M30_TL_SMA alone (8 syms)", ["P6_M30_TL_SMA"], 312))
    lines.append(port_stats("P6_H1_SR_HV13 alone (4 syms)", ["P6_H1_SR_HV13"], 352))
    lines.append(port_stats("P6_H4_SRTL_L alone (4 syms)", ["P6_H4_SRTL_L"], 217))
    lines.append(port_stats("P6_M30_TL + P6_H1_SR_HV13", ["P6_M30_TL_SMA", "P6_H1_SR_HV13"], 664))
    lines.append(port_stats("P5 ALL5 (D1+MTF baseline)", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_PVT60", "D1_KELT25_B", "D1_A_N2_SMA50"], 350))
    lines.append(port_stats("ALL5 + P6_M30_TL_SMA", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_PVT60", "D1_KELT25_B", "D1_A_N2_SMA50", "P6_M30_TL_SMA"], 662))
    lines.append(port_stats("ALL5 + P6_M30_TL + P6_H4_SRTL_L", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_PVT60", "D1_KELT25_B", "D1_A_N2_SMA50", "P6_M30_TL_SMA", "P6_H4_SRTL_L"], 879))
    lines.append(port_stats("ALL5 + P6_M30_TL + P6_H1_SR_HV13", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_PVT60", "D1_KELT25_B", "D1_A_N2_SMA50", "P6_M30_TL_SMA", "P6_H1_SR_HV13"], 1014))

    lines.append(f"\nAudit complete in {time.time() - t0:.1f}s")
    txt = "\n".join(lines)
    (OUT_DIR / "audit_phase6_output.txt").write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
