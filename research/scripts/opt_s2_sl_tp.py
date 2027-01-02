#!/usr/bin/env python3
"""Phase 8B Step 3: Optimize SL, TP, Hold, Break-Even, PM_TRAIL_ATR, Risk Cap & Direction for S2 (SRBreak)
using the calibrated MT5-parity M1 OHLC engine (strict H1 2016-2021 selection, untouched H2 2022-2026 OOS)."""
from __future__ import annotations

import csv
import math
import sys
import time
from pathlib import Path

import numpy as np

ART_DIR = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804")
SCRATCH = ART_DIR / "scratch"
sys.path.insert(0, str(SCRATCH))

import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import sr_tl_lib as st
import mt5_parity_engine as mp

OUT_CSV = SCRATCH / "opt_s2_sl_tp_results.csv"
SYMBOLS = mp.SYMBOLS


def h1_score(pf_h1: float, tr_h1: int) -> float:
    if tr_h1 < 25 or pf_h1 <= 0.0:
        return -999.0
    return (min(pf_h1, 4.0) - 1.0) * math.sqrt(tr_h1)


def run_cfg(data, sym, cfg, cap_mode="dynamic_eq", risk_pct=15.0, dir_mode=0, max_sp=10.0, sp_mode="clean_median"):
    sl_m, tp_m, hold, tmode, be_r, be_buf, trl_m = cfg
    tf_meta, m1, sig, atr = data[sym]
    tp_arr = (tp_m * atr) if tp_m > 0.0 else None
    tatr = atr if (tmode == 3 and trl_m > 0.0) else None
    return mp.sim_mt5_parity(
        tf_meta, m1, sym, sig, sl_m * atr, tp_arr,
        hold_bars=hold, risk_pct=risk_pct, sl_cap_mode=cap_mode,
        spread_mode=sp_mode, max_spread_ticks=max_sp,
        trail_mode=tmode, be_trig_r=be_r, be_buf_ticks=be_buf,
        trail_atr_mult=trl_m, trail_atr_arr=tatr,
        warmup_bars=490, dir_mode=dir_mode,
    )


def agg_syms(res_list):
    tr = sum(r["trades"] for r in res_list)
    tr1 = sum(r["tr_h1"] for r in res_list)
    tr2 = sum(r["tr_h2"] for r in res_list)
    wins = sum(r["trades"] * r["wr_pct"] / 100.0 for r in res_list)
    net = sum(r["net_af"] for r in res_list)
    net1 = sum(r["net_h1"] for r in res_list)
    net2 = sum(r["net_h2"] for r in res_list)
    net22 = sum(r["net_22_25"] for r in res_list)
    # Approximate weighted PF via net & per-sym gp/gl isn't stored in summary dict; use helper
    prof_syms = sum(1 for r in res_list if r["net_af"] > 0)
    surv_syms = sum(1 for r in res_list if r["surv"] == 1)
    avg_pf1 = sum(min(r["pf_h1"], 4.0) * r["tr_h1"] for r in res_list) / tr1 if tr1 > 0 else 0.0
    avg_pf2 = sum(min(r["pf_h2"], 4.0) * r["tr_h2"] for r in res_list) / tr2 if tr2 > 0 else 0.0
    avg_pf = sum(min(r["pf_full"], 4.0) * r["trades"] for r in res_list) / tr if tr > 0 else 0.0
    avg_dd = sum(r["eq_dd_pct"] for r in res_list) / len(res_list)
    return {
        "trades": tr, "tr_h1": tr1, "tr_h2": tr2,
        "wr_pct": 100.0 * wins / tr if tr > 0 else 0.0,
        "net_af": net, "net_h1": net1, "net_h2": net2, "net_22_25": net22,
        "pf_h1_w": avg_pf1, "pf_h2_w": avg_pf2, "pf_full_w": avg_pf,
        "avg_dd_pct": avg_dd, "prof_syms": prof_syms, "surv_syms": surv_syms,
        "h1_score": h1_score(avg_pf1, tr1),
    }


def main():
    t0 = time.time()
    data = {}
    for sym in SYMBOLS:
        m1 = mp.load_m1(sym)
        dm = l1.load_daily_levels(sym)
        h4 = st.add_causal_sr_zones(l5.build_tf_frame(sym, "H4", dm), left=3, right=3)
        tf_meta = mp.prep_tf_arrays(h4)
        sig = np.where((h4["sr_break"].to_numpy() != 0) & (h4["sr_break_cnt"].to_numpy() >= 3), h4["sr_break"].to_numpy(), 0).astype(np.int8)
        atr = h4["atr"].to_numpy(dtype=np.float64)
        data[sym] = (tf_meta, m1, sig, atr)
    print(f"Loaded all 8 symbols (M1 cache + H4 S/R zones) in {time.time() - t0:.1f}s\n", flush=True)

    # Spread-guard impact check on baseline
    base_cfg = (2.0, 0.0, 12, 0, 0.0, 0.0, 0.0)
    print("=== BASELINE SPREAD-GUARD CHECK (clean_median: max_sp=0 vs max_sp=10 ticks) ===")
    for sym in SYMBOLS:
        r0 = run_cfg(data, sym, base_cfg, max_sp=0.0)
        r10 = run_cfg(data, sym, base_cfg, max_sp=10.0)
        print(f"  {sym:<4} | sp=OFF: tr={r0['trades']:>3} pf={r0['pf_full']:.2f} net=${r0['net_af']:>9,.0f} dd={r0['eq_dd_pct']:5.1f}% | "
              f"sp=10t: tr={r10['trades']:>3} (skp={r10['skips_spread']:>2}) pf={r10['pf_full']:.2f} net=${r10['net_af']:>9,.0f} dd={r10['eq_dd_pct']:5.1f}%")

    # Stage A: SL x TP x Hold (clean_median, max_sp=10t, dynamic_eq 15%)
    sl_grid = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5]
    tp_grid = [0.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0]
    hold_grid = [6, 12, 18, 24, 36, 0]

    stage_a_cfgs = []
    for sl_m in sl_grid:
        for tp_m in tp_grid:
            for hold in hold_grid:
                if hold == 0 and tp_m == 0.0:
                    continue
                stage_a_cfgs.append((sl_m, tp_m, hold, 0, 0.0, 0.0, 0.0))

    print(f"\n=== STAGE A: Sweeping {len(stage_a_cfgs)} SL x TP x Hold configs x 8 symbols ===", flush=True)
    t1 = time.time()
    all_rows = []
    global_a = []
    gce_a = []
    sym_a = {s: [] for s in SYMBOLS}

    for cfg in stage_a_cfgs:
        sl_m, tp_m, hold, tmode, be_r, be_buf, trl_m = cfg
        res_list = []
        for sym in SYMBOLS:
            r = run_cfg(data, sym, cfg, max_sp=10.0)
            row = {
                "stage": "A_SLTP", "symbol": sym,
                "sl_atr": sl_m, "tp_atr": tp_m, "hold": hold,
                "trail_mode": tmode, "be_trig_r": be_r, "trail_atr": trl_m,
                "cap_mode": "dynamic_eq", "dir_mode": 0,
                "trades": r["trades"], "tr_h1": r["tr_h1"], "tr_h2": r["tr_h2"],
                "wr_pct": round(r["wr_pct"], 2),
                "pf_h1": round(r["pf_h1"], 3), "pf_h2": round(r["pf_h2"], 3),
                "pf_22_25": round(r["pf_22_25"], 3), "pf_full": round(r["pf_full"], 3),
                "net_h1": round(r["net_h1"], 2), "net_h2": round(r["net_h2"], 2),
                "net_22_25": round(r["net_22_25"], 2), "net_af": round(r["net_af"], 2),
                "eq_dd_usd": round(r["eq_dd_usd"], 2), "eq_dd_pct": round(r["eq_dd_pct"], 2),
                "ret_pct": round(r["ret_pct"], 1), "ret_dd": round(r["ret_dd"], 2),
                "surv": r["surv"], "skips_size": r["skips_size"], "skips_sp": r["skips_spread"],
                "h1_score": round(h1_score(r["pf_h1"], r["tr_h1"]), 3),
            }
            all_rows.append(row)
            res_list.append(r)
            sym_a[sym].append(row)
            if sym == "GCE":
                gce_a.append(row)
        g = agg_syms(res_list)
        g["cfg"] = cfg
        global_a.append(g)

    print(f"Stage A done in {time.time() - t1:.1f}s ({len(all_rows)} runs)", flush=True)

    # Pick top 5 global & top 5 GCE Stage A configs strictly by H1 score
    global_a.sort(key=lambda x: x["h1_score"], reverse=True)
    gce_a.sort(key=lambda x: x["h1_score"], reverse=True)

    seed_cfgs = {base_cfg}
    for x in global_a[:4]:
        seed_cfgs.add(x["cfg"])
    for x in gce_a[:4]:
        r = x
        seed_cfgs.add((r["sl_atr"], r["tp_atr"], r["hold"], 0, 0.0, 0.0, 0.0))

    # Stage B: Break-Even & PM_TRAIL_ATR sweep around seeds
    trail_opts = [
        (1, 0.75, 1.0, 0.0),
        (1, 1.0,  1.0, 0.0),
        (1, 1.5,  1.0, 0.0),
        (3, 0.0,  0.0, 1.0),
        (3, 0.0,  0.0, 1.5),
        (3, 0.0,  0.0, 2.0),
        (3, 0.0,  0.0, 2.5),
        (3, 1.0,  1.0, 1.0),
        (3, 1.0,  1.0, 1.5),
        (3, 1.0,  1.0, 2.0),
        (3, 1.0,  1.0, 2.5),
    ]
    stage_b_cfgs = []
    for (sl_m, tp_m, hold, _, _, _, _) in sorted(seed_cfgs):
        for (tm, ber, beb, trlm) in trail_opts:
            stage_b_cfgs.append((sl_m, tp_m, hold, tm, ber, beb, trlm))

    print(f"=== STAGE B: Sweeping {len(stage_b_cfgs)} BE / PM_TRAIL_ATR configs x 8 symbols ===", flush=True)
    t2 = time.time()
    global_b = []
    gce_b = []
    sym_b = {s: [] for s in SYMBOLS}
    for cfg in stage_b_cfgs:
        sl_m, tp_m, hold, tmode, be_r, be_buf, trl_m = cfg
        res_list = []
        for sym in SYMBOLS:
            r = run_cfg(data, sym, cfg, max_sp=10.0)
            row = {
                "stage": "B_TRAIL", "symbol": sym,
                "sl_atr": sl_m, "tp_atr": tp_m, "hold": hold,
                "trail_mode": tmode, "be_trig_r": be_r, "trail_atr": trl_m,
                "cap_mode": "dynamic_eq", "dir_mode": 0,
                "trades": r["trades"], "tr_h1": r["tr_h1"], "tr_h2": r["tr_h2"],
                "wr_pct": round(r["wr_pct"], 2),
                "pf_h1": round(r["pf_h1"], 3), "pf_h2": round(r["pf_h2"], 3),
                "pf_22_25": round(r["pf_22_25"], 3), "pf_full": round(r["pf_full"], 3),
                "net_h1": round(r["net_h1"], 2), "net_h2": round(r["net_h2"], 2),
                "net_22_25": round(r["net_22_25"], 2), "net_af": round(r["net_af"], 2),
                "eq_dd_usd": round(r["eq_dd_usd"], 2), "eq_dd_pct": round(r["eq_dd_pct"], 2),
                "ret_pct": round(r["ret_pct"], 1), "ret_dd": round(r["ret_dd"], 2),
                "surv": r["surv"], "skips_size": r["skips_size"], "skips_sp": r["skips_spread"],
                "h1_score": round(h1_score(r["pf_h1"], r["tr_h1"]), 3),
            }
            all_rows.append(row)
            res_list.append(r)
            sym_b[sym].append(row)
            if sym == "GCE":
                gce_b.append(row)
        g = agg_syms(res_list)
        g["cfg"] = cfg
        global_b.append(g)

    print(f"Stage B done in {time.time() - t2:.1f}s", flush=True)

    # Save full CSV
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)

    def fmt_cfg(c):
        sl_m, tp_m, hold, tm, ber, beb, trlm = c
        tstr = "NONE" if tm == 0 else (f"BE@{ber}" if tm == 1 else f"TRL{trlm}(BE@{ber})")
        return f"SL={sl_m} TP={tp_m} H={hold} {tstr}"

    # Print GCE Top 12 (Stage A + B combined, strictly H1-ranked)
    gce_all = sorted(gce_a + gce_b, key=lambda r: r["h1_score"], reverse=True)
    gce_base = next(r for r in gce_a if (r["sl_atr"], r["tp_atr"], r["hold"]) == (2.0, 0.0, 12))
    print("\n=== GCE DEDICATED TABLE (Clean M1, max_sp=10t, dynamic_eq 15%, H1-ranked!) ===")
    print(f"{'CFG':<31} | {'TR':>3} {'H1t':>3} | {'H1PF':>5} {'H2PF':>5} {'22-25':>5} {'Full':>5} | {'WR%':>5} | {'NetAF':>10} | {'DD%':>5} {'R/DD':>5} | {'H1sc':>5}")
    print("-" * 116)
    def print_row(lbl, r):
        print(f"{lbl:<31} | {r['trades']:>3} {r['tr_h1']:>3} | {r['pf_h1']:5.2f} {r['pf_h2']:5.2f} {r['pf_22_25']:5.2f} {r['pf_full']:5.2f} | "
              f"{r['wr_pct']:5.1f} | ${r['net_af']:>9,.0f} | {r['eq_dd_pct']:5.1f} {r['ret_dd']:5.2f} | {r['h1_score']:5.2f}")
    print_row("BASE: SL=2.0 TP=0.0 H=12 NONE", gce_base)
    print("-" * 116)
    for r in gce_all[:12]:
        cfg = (r["sl_atr"], r["tp_atr"], r["hold"], r["trail_mode"], r["be_trig_r"], 1.0, r["trail_atr"])
        print_row(fmt_cfg(cfg), r)

    # GCE neighbor stability check around #1 Stage A config
    best_gce_a = gce_a[0]
    print(f"\n=== GCE NEIGHBOR STABILITY AROUND #1 STAGE A ({best_gce_a['sl_atr']}, {best_gce_a['tp_atr']}, H={best_gce_a['hold']}) ===")
    for r in gce_a:
        if (abs(r["sl_atr"] - best_gce_a["sl_atr"]) <= 0.51 and
            abs(r["tp_atr"] - best_gce_a["tp_atr"]) <= 1.01 and
            r["hold"] == best_gce_a["hold"]):
            print_row(f"SL={r['sl_atr']} TP={r['tp_atr']} H={r['hold']}", r)

    # Print Global Top 10 (Stage A + B combined, strictly H1-ranked)
    global_all = sorted(global_a + global_b, key=lambda x: x["h1_score"], reverse=True)
    global_base = next(x for x in global_a if x["cfg"] == base_cfg)
    print("\n=== GLOBAL TOP 10 (ALL 8 SYMBOLS, H1-ranked!) ===")
    print(f"{'CFG':<31} | {'TR':>4} | {'PF_H1':>5} {'PF_H2':>5} {'Full':>5} | {'WR%':>5} | {'NetAF':>10} | {'AvgDD':>5} | {'Prof':>4} {'Surv':>4} | {'H1sc':>5}")
    print("-" * 112)
    def print_g(lbl, g):
        print(f"{lbl:<31} | {g['trades']:>4} | {g['pf_h1_w']:5.2f} {g['pf_h2_w']:5.2f} {g['pf_full_w']:5.2f} | "
              f"{g['wr_pct']:5.1f} | ${g['net_af']:>9,.0f} | {g['avg_dd_pct']:5.1f} | {g['prof_syms']:>2}/8 {g['surv_syms']:>2}/8 | {g['h1_score']:5.2f}")
    print_g("BASE: " + fmt_cfg(base_cfg)[0:25], global_base)
    print("-" * 112)
    for g in global_all[:10]:
        print_g(fmt_cfg(g["cfg"]), g)

    # Per-symbol unlock table (Baseline vs Best Global H1 vs Best Per-Symbol H1)
    best_global_cfg = global_all[0]["cfg"]
    print(f"\n=== PER-SYMBOL UNLOCK TABLE (BASE vs GLOBAL #1 [{fmt_cfg(best_global_cfg)}] vs BEST PER-SYM H1) ===")
    print(f"{'SYM':<4} {'VARIANT':<32} | {'TR':>3} | {'H1PF':>5} {'H2PF':>5} {'Full':>5} | {'WR%':>5} | {'NetAF':>9} | {'DD%':>5} {'R/DD':>5} {'Sv':>2}")
    print("-" * 112)
    for sym in SYMBOLS:
        rb = next(r for r in sym_a[sym] if (r["sl_atr"], r["tp_atr"], r["hold"]) == (2.0, 0.0, 12))
        rg = next(r for r in (sym_a[sym] + sym_b[sym]) if (r["sl_atr"], r["tp_atr"], r["hold"], r["trail_mode"], r["be_trig_r"], r["trail_atr"]) == (best_global_cfg[0], best_global_cfg[1], best_global_cfg[2], best_global_cfg[3], best_global_cfg[4], best_global_cfg[6]))
        rs = sorted(sym_a[sym] + sym_b[sym], key=lambda r: r["h1_score"], reverse=True)[0]
        scfg = (rs["sl_atr"], rs["tp_atr"], rs["hold"], rs["trail_mode"], rs["be_trig_r"], 1.0, rs["trail_atr"])
        for tag, r in (("BASE", rb), ("GLOB#1", rg), ("SYM#1:" + fmt_cfg(scfg), rs)):
            print(f"{sym:<4} {tag:<32} | {r['trades']:>3} | {r['pf_h1']:5.2f} {r['pf_h2']:5.2f} {r['pf_full']:5.2f} | "
                  f"{r['wr_pct']:5.1f} | ${r['net_af']:>8,.0f} | {r['eq_dd_pct']:5.1f} {r['ret_dd']:5.2f} {r['surv']:>2}")
        print("-" * 112)

    # Stage C: Risk Cap & Direction Ablation on GCE, SIE, PLE, ZSE, NGE
    print("\n=== STAGE C: RISK CAP & DIRECTION ABLATION (BASE + GLOBAL #1 + GCE #1) ===")
    gce_top_cfg = (gce_all[0]["sl_atr"], gce_all[0]["tp_atr"], gce_all[0]["hold"],
                   gce_all[0]["trail_mode"], gce_all[0]["be_trig_r"], 1.0, gce_all[0]["trail_atr"])
    ablate_cfgs = [("BASE", base_cfg), ("GLOB#1", best_global_cfg), ("GCE#1", gce_top_cfg)]
    for lbl, cfg in ablate_cfgs:
        print(f"\n  [{lbl}: {fmt_cfg(cfg)}]")
        for sym in ("GCE", "SIE", "PLE", "ZSE", "NGE"):
            for cm, rp in (("dynamic_eq", 15.0), ("fixed_start", 15.0), ("none", 100.0)):
                for dm, dlbl in ((0, "Both"), (1, "Long"), (2, "Shrt")):
                    if cm != "dynamic_eq" and dm != 0:
                        continue
                    r = run_cfg(data, sym, cfg, cap_mode=cm, risk_pct=rp, dir_mode=dm, max_sp=10.0)
                    print(f"    {sym:<4} cap={cm:<11} dir={dlbl:<4} | tr={r['trades']:>3} H1={r['pf_h1']:4.2f} H2={r['pf_h2']:4.2f} Full={r['pf_full']:4.2f} "
                          f"WR={r['wr_pct']:4.1f}% Net=${r['net_af']:>9,.0f} DD={r['eq_dd_pct']:5.1f}% R/DD={r['ret_dd']:4.2f} Sv={r['surv']}")

    print(f"\n=== SAVED FULL GRID -> {OUT_CSV} ({len(all_rows)} rows) ===")


if __name__ == "__main__":
    main()
