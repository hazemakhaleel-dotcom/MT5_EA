#!/usr/bin/env python3
"""Phase 13B: Clean 6-Strategy Exit-Optimized Portfolio Validation (REAL6 & ex-CLE).

Compares Phase 12 Clean-6 Baseline (P12_CLEAN6_BASE) head-to-head against
Phase 13 Exit-Optimized Clean-6 (P13_CLEAN6_FULL, P13_CLEAN5_NO_W1, P13_CLEAN6_EX_CLE,
and strictly causal H1-reselected P13_CLEAN6_H1SYM if distinct).

Tests:
  - Continuous + 10 independent Fresh-Deposit years (2017-2026) + ex-2026
  - Vol sizing (1.0%, 1.25%, 1.5%) + DD brake (8%/4% and 6%/3% half_qty)
  - Adverse stop slippage stress (1/2/3 ticks) on 1x, VOL1.0, and VOL1.5+BRK8
  - Rolling 3y -> 1y causal walk-forward (2020-2026, trailing 3y PF>=1.05 & tr>=5)
  - 1,000-trial disjoint fresh-deposit weekly block-bootstrap Monte Carlo (full & ex-2026)

Outputs:
  research/results/loop13b_clean6_portfolio.csv
  research/results/loop13b_clean6_yearly.csv
  research/results/loop13b_clean6_montecarlo.csv
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch")
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop7a_sleeve_opt as l7a
import loop10_fresh_year_and_portfolio as l10
import loop11c_combined_upgrade as l11c
import loop12b_untried_opts as l12b
import loop13a_exit_opt_6sleeves as l13a

REAL6 = mp.DEFAULT_UNIVERSE
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
DEP_R6 = mp.real6_deposit(REAL6)
Y26_TS = Y_BOUNDS[2026][0]


def _gather_p13(promoted: dict, s1_x: dict, preps: dict, m1_map: dict,
                slist: list[str], sym_override: dict[str, list[str]] | None = None,
                drop_cle: bool = False, slip_ticks: float = 0.0) -> tuple[list[dict], dict[int, list[dict]], float]:
    cl: list[dict] = []
    yl: dict[int, list[dict]] = {y: [] for y in YEARS}
    syms_used: set[str] = set()
    for sn in slist:
        info = promoted[sn]
        cfg = info["cfg"]
        pk = info["prep_key"]
        pmap = s1_x[pk] if sn == "S1_UNI" else preps[pk]
        syms = sym_override[sn] if sym_override is not None else info["syms"]
        for s in syms:
            if drop_cle and s == "CLE":
                continue
            syms_used.add(s)
            live, _, _, fee, _ = mp.REAL6_SPECS[s]
            r = l13a.sim_one(pmap[s], m1_map[s], s, cfg, FULL_START, FULL_END, return_trades=True, slip_ticks=slip_ticks)
            for t in r["trades_log"]:
                t.update(symbol=s, live_symbol=live, strat=sn, margin_eff=r["margin_eff"], dpp_eff=r["dpp_eff"], rt_fee=fee)
            cl.extend(r["trades_log"])
            for y in YEARS:
                ry = l13a.sim_one(pmap[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=True, slip_ticks=slip_ticks)
                for t in ry["trades_log"]:
                    t.update(symbol=s, live_symbol=live, strat=sn, margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee)
                yl[y].extend(ry["trades_log"])
    dep = mp.real6_deposit(sorted(syms_used))
    return cl, yl, dep


def _gather_p12_base(preps: dict, m1_map: dict, slip_ticks: float = 0.0) -> tuple[list[dict], dict[int, list[dict]], float]:
    p12_defs = [
        ("S1_P11",    ["GCE", "SIE", "CLE", "NGE", "ZSE"], {}),
        ("S2_TRL",    ["GCE", "SIE"], {}),
        ("S3_NC",     ["GCE", "SIE", "ZSE", "ZCE"], {}),
        ("N3_P11",    ["GCE", "SIE", "CLE", "NGE"], {}),
        ("W1_NY",     ["GCE", "NGE"], {}),
        ("W3a_NC",    ["GCE", "SIE", "CLE"], dict(limit_pb_sl_frac=0.10, limit_exp_min=480)),
    ]
    cl: list[dict] = []
    yl: dict[int, list[dict]] = {y: [] for y in YEARS}
    syms_used: set[str] = set()
    for sn, syms, ex in p12_defs:
        kw = dict(ex)
        if slip_ticks > 0:
            kw["slip_stop_ticks"] = slip_ticks
        for s in syms:
            syms_used.add(s)
            _, tc = l12b.run_r6_custom(preps, m1_map, sn, s, FULL_START, FULL_END, **kw)
            cl.extend(tc)
            for y in YEARS:
                _, ty = l12b.run_r6_custom(preps, m1_map, sn, s, *Y_BOUNDS[y], **kw)
                yl[y].extend(ty)
    return cl, yl, mp.real6_deposit(sorted(syms_used))


def _mix_p12_p13(c12: list[dict], y12: dict[int, list[dict]],
                 c13: list[dict], y13: dict[int, list[dict]],
                 p13_sleeves: set[str]) -> tuple[list[dict], dict[int, list[dict]]]:
    """Replace selected P13 sleeves inside a P12 clean-6 trade log bundle."""
    p13_to_p12 = {
        "S1_UNI": "S1_P11",
        "S2_TRL": "S2_TRL",
        "S3_NC": "S3_NC",
        "N3_P11": "N3_P11",
        "W1_NY": "W1_NY",
        "W3a_LIM10": "W3a_NC",
    }
    drop_p12 = {p13_to_p12[s] for s in p13_sleeves}
    cm = [t for t in c12 if t["strat"] not in drop_p12] + [t for t in c13 if t["strat"] in p13_sleeves]
    ym = {
        y: [t for t in y12[y] if t["strat"] not in drop_p12] + [t for t in y13[y] if t["strat"] in p13_sleeves]
        for y in YEARS
    }
    return cm, ym


def _eval_and_record(group: str, label: str, cl: list[dict], yl: dict[int, list[dict]],
                     m1_map: dict, dep: float, rows: list[dict], yrows: list[dict], **v2_kw) -> dict:
    r = l12b.eval_v2(group, label, cl, yl, m1_map, dep=dep, **v2_kw)
    rows.append(r)
    yr_s = []
    for y in YEARS:
        yp = l12b.sim_portfolio_v2(yl[y], m1_map, dep, 1.0, **v2_kw)
        yrows.append({
            "portfolio": label, "year": y, "dep": dep, "trades": yp["trades"],
            "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
            "stopout": yp["stopout"], "skipped": yp["skipped"],
        })
        yr_s.append(f"{y%100:02d}:{yp['total_gain_pct']:+4.0f}%")
    pfs = f"{r['pf_full']:.2f}({r['pf_h1']:.2f}/{r['pf_h2']:.2f}/{r['pf_22_25']:.2f})"
    print(
        f"  {label:<34} dep=${dep:>7,.0f} tr={int(r['tr']):>4} | {pfs:<18} | "
        f"FY={r['fy_gain']:+6.1f}%({r['fy_avg']:+5.1f}%/y) ex26={r['ex26_fy_gain']:+6.1f}% "
        f"B/W={r['fy_bst']:+4.0f}/{r['fy_wst']:+4.0f}% DD=${r['fy_ddu']:>6,.0f}/{r['fy_ddp']:4.1f}% G={int(r['grn']):>2}/10 SO={int(r['so'])}"
    )
    print(f"      YRS: {' '.join(yr_s)}")
    return r


def _run_walkforward(promoted: dict, s1_x: dict, preps: dict, m1_map: dict,
                     slist: list[str], dep: float, label: str, **v2_kw) -> dict:
    """Rolling 3y -> 1y causal WF (2020-2026): select (sleeve, sym) w/ trailing 3y PF>=1.05 & tr>=5."""
    all_y_tr: dict[tuple[str, str, int], list[dict]] = {}
    for sn in slist:
        info = promoted[sn]
        cfg, pk = info["cfg"], info["prep_key"]
        pmap = s1_x[pk] if sn == "S1_UNI" else preps[pk]
        for s in REAL6:
            live, _, _, fee, _ = mp.REAL6_SPECS[s]
            for y in YEARS:
                ry = l13a.sim_one(pmap[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=True)
                for t in ry["trades_log"]:
                    t.update(symbol=s, live_symbol=live, strat=sn, margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee)
                all_y_tr[(sn, s, y)] = ry["trades_log"]

    wf_years = list(range(2020, 2027))
    gains, ddu, ddp, grn, srv, so_cnt = [], [], [], 0, 0, 0
    yr_s = []
    for y in wf_years:
        active_tr: list[dict] = []
        for sn in slist:
            for s in REAL6:
                hist = [t for hy in (y - 3, y - 2, y - 1) for t in all_y_tr.get((sn, s, hy), [])]
                if len(hist) < 5:
                    continue
                gp = sum(t["pnl_af"] for t in hist if t["pnl_af"] > 0)
                gl = -sum(t["pnl_af"] for t in hist if t["pnl_af"] < 0)
                pf = (gp / gl) if gl > 0 else (99.99 if gp > 0 else 0.0)
                if pf >= 1.05:
                    active_tr.extend(all_y_tr[(sn, s, y)])
        yp = l12b.sim_portfolio_v2(active_tr, m1_map, dep, 1.0, **v2_kw)
        gains.append(yp["total_gain_pct"])
        ddu.append(yp["max_dd_usd"])
        ddp.append(yp["max_dd_pct"])
        if yp["net_af"] > 0:
            grn += 1
        if yp["surv"]:
            srv += 1
        so_cnt += yp["stopout"]
        yr_s.append(f"{y%100:02d}:{yp['total_gain_pct']:+4.0f}%")
    tot = sum(gains)
    print(f"  {label:<34} 7y_WF={tot:+6.1f}%({tot/7.0:+5.1f}%/y) B/W={max(gains):+4.0f}/{min(gains):+4.0f}% "
          f"DD=${max(ddu):>6,.0f}/{max(ddp):4.1f}% G/S={grn}/7,{srv}/7 SO={so_cnt}")
    print(f"      WF : {' '.join(yr_s)}")
    return {"label": label, "tot_7y": tot, "avg_yr": tot / 7.0, "bst": max(gains), "wst": min(gains),
            "dd_usd": max(ddu), "dd_pct": max(ddp), "grn": grn, "srv": srv, "so": so_cnt}


def main():
    t0 = time.time()
    p13_json = json.loads((RES_DIR / "loop13a_promoted_configs.json").read_text())
    promoted = p13_json["promoted"]
    sym_audit = p13_json["sym_audit"]
    slist6 = ["S1_UNI", "S2_TRL", "S3_NC", "N3_P11", "W1_NY", "W3a_LIM10"]
    slist5 = ["S1_UNI", "S2_TRL", "S3_NC", "N3_P11", "W3a_LIM10"]

    print(f"Loading REAL6 frames & M1 caches for Phase 13B validation...", flush=True)
    F = l7a.build_all_frames()
    l12b.build_d1_regime_cols(F)
    m1_map = {s: mp.load_m1(s) for s in REAL6}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = l11c.build_all_preps(F, gmeta)
    s1_x = l13a.build_extra_s1_variants(F, gmeta, preps)
    for fam, df_map in [("S3", F["d1_h1"]), ("W3a", F["d1"])]:
        for s in REAL6:
            g = l12b.build_d1_gate_mask(df_map[s], F["d1"][s], "CHOP_618")
            preps[fam][s]["sig_chop"] = np.where(g, preps[fam][s]["sig"], 0).astype(np.int8)

    # Pre-gather logs
    c_p12, y_p12, dep_p12 = _gather_p12_base(preps, m1_map, 0.0)
    c_p12_2t, y_p12_2t, _ = _gather_p12_base(preps, m1_map, 2.0)

    c_p13, y_p13, dep_p13 = _gather_p13(promoted, s1_x, preps, m1_map, slist6)
    c_p13_1t, y_p13_1t, _ = _gather_p13(promoted, s1_x, preps, m1_map, slist6, slip_ticks=1.0)
    c_p13_2t, y_p13_2t, _ = _gather_p13(promoted, s1_x, preps, m1_map, slist6, slip_ticks=2.0)
    c_p13_3t, y_p13_3t, _ = _gather_p13(promoted, s1_x, preps, m1_map, slist6, slip_ticks=3.0)

    c_p13_5, y_p13_5, dep_p13_5 = _gather_p13(promoted, s1_x, preps, m1_map, slist5)
    c_excl, y_excl, dep_excl = _gather_p13(promoted, s1_x, preps, m1_map, slist6, drop_cle=True)
    c_excl_2t, y_excl_2t, _ = _gather_p13(promoted, s1_x, preps, m1_map, slist6, drop_cle=True, slip_ticks=2.0)

    # Check strictly causal H1 per-symbol re-selection (h1_pf >= 1.05 & h1_tr >= 5)
    h1_sym_map: dict[str, list[str]] = {}
    diff_h1 = False
    for sn in slist6:
        picked = [s for s in REAL6 if sym_audit[sn][s]["h1_tr"] >= 5 and sym_audit[sn][s]["h1_pf"] >= 1.05]
        h1_sym_map[sn] = picked
        if sorted(picked) != sorted(promoted[sn]["syms"]):
            diff_h1 = True
    print("H1-reselected symbols:", {k: [mp.REAL6_SPECS[s][0] for s in v] for k, v in h1_sym_map.items()})

    v10 = dict(target_risk_pct=1.0, max_margin_pct=70.0)
    v125 = dict(target_risk_pct=1.25, max_margin_pct=70.0)
    v15 = dict(target_risk_pct=1.5, max_margin_pct=70.0)
    v10_b8 = dict(target_risk_pct=1.0, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")
    v125_b8 = dict(target_risk_pct=1.25, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")
    v15_b8 = dict(target_risk_pct=1.5, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")
    v15_b6 = dict(target_risk_pct=1.5, max_margin_pct=70.0, dd_brake_pct=6.0, dd_resume_pct=3.0, brake_mode="half_qty")

    rows: list[dict] = []
    yrows: list[dict] = []

    print("\n=== 1. P12_CLEAN6_BASE (BEFORE EXIT OPT) ===")
    for lbl, kw in [("P12_CLEAN6_1X", {}), ("P12_CLEAN6_VOL10", v10), ("P12_CLEAN6_VOL15", v15), ("P12_CLEAN6_V15B8", v15_b8)]:
        _eval_and_record("P12_BASE", lbl, c_p12, y_p12, m1_map, dep_p12, rows, yrows, **kw)
    for lbl, kw in [("P12_CLEAN6_1X_SLIP2T", {}), ("P12_CLEAN6_VOL10_SLIP2T", v10), ("P12_CLEAN6_V15B8_SLIP2T", v15_b8)]:
        _eval_and_record("P12_BASE_2T", lbl, c_p12_2t, y_p12_2t, m1_map, dep_p12, rows, yrows, **kw)

    print("\n=== 2. P13_CLEAN6_FULL (AFTER EXIT OPT, REAL6 $115,080) ===")
    for lbl, kw in [
        ("P13_CLEAN6_1X", {}), ("P13_CLEAN6_VOL10", v10), ("P13_CLEAN6_VOL125", v125), ("P13_CLEAN6_VOL15", v15),
        ("P13_CLEAN6_V10B8", v10_b8), ("P13_CLEAN6_V125B8", v125_b8), ("P13_CLEAN6_V15B8", v15_b8), ("P13_CLEAN6_V15B6", v15_b6),
    ]:
        _eval_and_record("P13_FULL", lbl, c_p13, y_p13, m1_map, dep_p13, rows, yrows, **kw)

    print("\n=== 3. P13_CLEAN5_NO_W1 & P13_CLEAN6_EX_CLE ($74,380) ===")
    for lbl, kw in [("P13_CLEAN5_1X", {}), ("P13_CLEAN5_VOL10", v10), ("P13_CLEAN5_V15B8", v15_b8)]:
        _eval_and_record("P13_CLEAN5", lbl, c_p13_5, y_p13_5, m1_map, dep_p13_5, rows, yrows, **kw)
    for lbl, kw in [("P13_EX_CLE_1X", {}), ("P13_EX_CLE_VOL10", v10), ("P13_EX_CLE_V125B8", v125_b8), ("P13_EX_CLE_V15B8", v15_b8)]:
        _eval_and_record("P13_EX_CLE", lbl, c_excl, y_excl, m1_map, dep_excl, rows, yrows, **kw)
    for lbl, kw in [("P13_EX_CLE_VOL10_SLIP2T", v10), ("P13_EX_CLE_V15B8_SLIP2T", v15_b8)]:
        _eval_and_record("P13_EX_CLE_2T", lbl, c_excl_2t, y_excl_2t, m1_map, dep_excl, rows, yrows, **kw)

    if diff_h1:
        print("\n=== 4. P13_CLEAN6_H1SYM (CAUSAL H1 PER-SYMBOL RE-SELECTION) ===")
        c_h1s, y_h1s, dep_h1s = _gather_p13(promoted, s1_x, preps, m1_map, slist6, sym_override=h1_sym_map)
        for lbl, kw in [("P13_H1SYM_1X", {}), ("P13_H1SYM_VOL10", v10), ("P13_H1SYM_V15B8", v15_b8)]:
            _eval_and_record("P13_H1SYM", lbl, c_h1s, y_h1s, m1_map, dep_h1s, rows, yrows, **kw)

    print("\n=== 5. STOP SLIPPAGE STRESS (1/2/3 TICKS) ON P13_CLEAN6_FULL ===")
    for tk, ct, yt in [(1, c_p13_1t, y_p13_1t), (2, c_p13_2t, y_p13_2t), (3, c_p13_3t, y_p13_3t)]:
        for nm, kw in [("1X", {}), ("VOL10", v10), ("V15B8", v15_b8)]:
            _eval_and_record(f"P13_SLIP_{tk}T", f"P13_CLEAN6_{nm}_SLIP{tk}T", ct, yt, m1_map, dep_p13, rows, yrows, **kw)

    print("\n=== 5b. ABLATION HYBRIDS (HYBRID_S3_W1 & HYBRID_S1_S3) ===")
    c_hsw, y_hsw = _mix_p12_p13(c_p12, y_p12, c_p13, y_p13, {"S3_NC", "W1_NY"})
    c_hsw_2t, y_hsw_2t = _mix_p12_p13(c_p12_2t, y_p12_2t, c_p13_2t, y_p13_2t, {"S3_NC", "W1_NY"})
    c_hs13, y_hs13 = _mix_p12_p13(c_p12, y_p12, c_p13, y_p13, {"S1_UNI", "S3_NC"})
    c_hs13_2t, y_hs13_2t = _mix_p12_p13(c_p12_2t, y_p12_2t, c_p13_2t, y_p13_2t, {"S1_UNI", "S3_NC"})
    for lbl, kw in [
        ("HYBRID_S3_W1_1X", {}), ("HYBRID_S3_W1_VOL10", v10),
        ("HYBRID_S3_W1_VOL15", v15), ("HYBRID_S3_W1_V15B8", v15_b8),
    ]:
        _eval_and_record("P13_HYBRID", lbl, c_hsw, y_hsw, m1_map, dep_p12, rows, yrows, **kw)
    _eval_and_record("P13_HYBRID_2T", "HYBRID_S3_W1_V15B8_SLIP2T", c_hsw_2t, y_hsw_2t, m1_map, dep_p12, rows, yrows, **v15_b8)
    for lbl, kw in [
        ("HYBRID_S1_S3_1X", {}), ("HYBRID_S1_S3_VOL10", v10),
        ("HYBRID_S1_S3_VOL15", v15), ("HYBRID_S1_S3_V15B8", v15_b8),
    ]:
        _eval_and_record("P13_HYBRID", lbl, c_hs13, y_hs13, m1_map, dep_p12, rows, yrows, **kw)
    _eval_and_record("P13_HYBRID_2T", "HYBRID_S1_S3_V15B8_SLIP2T", c_hs13_2t, y_hs13_2t, m1_map, dep_p12, rows, yrows, **v15_b8)

    print("\n=== 6. ROLLING 3Y->1Y CAUSAL WALK-FORWARD (2020-2026) ===")
    wf_1x = _run_walkforward(promoted, s1_x, preps, m1_map, slist6, dep_p13, "P13_CLEAN6_WF_1X")
    wf_vb = _run_walkforward(promoted, s1_x, preps, m1_map, slist6, dep_p13, "P13_CLEAN6_WF_V15B8", **v15_b8)
    wf_ex = _run_walkforward(promoted, s1_x, preps, m1_map, slist6, dep_excl, "P13_EX_CLE_WF_V15B8", **v15_b8)

    print("\n=== 7. 1,000-TRIAL FRESH-DEPOSIT WEEKLY BLOCK-BOOTSTRAP MONTE CARLO ===")
    mc_rows = []
    mc_targets = [
        ("P12_CLEAN6_BASE_1X",       y_p12,    dep_p12,  {}),
        ("P12_CLEAN6_BASE_V15B8",    y_p12,    dep_p12,  v15_b8),
        ("P13_CLEAN6_1X",            y_p13,    dep_p13,  {}),
        ("P13_CLEAN6_VOL10",         y_p13,    dep_p13,  v10),
        ("P13_CLEAN6_V15B8",         y_p13,    dep_p13,  v15_b8),
        ("P13_CLEAN6_V15B8_SLIP2T",  y_p13_2t, dep_p13,  v15_b8),
        ("P13_EX_CLE_V15B8",         y_excl,   dep_excl, v15_b8),
        ("HYBRID_S3_W1_V15B8",       y_hsw,    dep_p12,  v15_b8),
        ("HYBRID_S1_S3_V15B8",       y_hs13,   dep_p12,  v15_b8),
    ]
    for mlbl, myl, mdep, mkw in mc_targets:
        mtl = l12b.collect_fy_accepted(myl, m1_map, mdep, **mkw)
        for win_lbl, tmin, tmax in [("2017-2026", FULL_START, FULL_END), ("ex26_17-25", FULL_START, Y26_TS)]:
            mr = l12b.monte_carlo_weekly(mtl, mdep, tmin, tmax, f"{mlbl}_{win_lbl}", 1000)
            mr["dep"] = mdep
            mc_rows.append(mr)
            print(
                f"  {mr['label']:<38} dep=${mdep:>7,.0f} | P5/P50/P95={mr['p5_ret']:+5.1f}/{mr['p50_ret']:+5.1f}/{mr['p95_ret']:+5.1f}% | "
                f"P95/P99 DD={mr['p95_dd']:4.1f}/{mr['p99_dd']:4.1f}% | P(neg)={mr['p_neg_yr']:4.1f}% P(SO)={mr['p_stopout']:4.1f}%"
            )

    # Save CSVs & mirror
    pd.DataFrame(rows).to_csv(RES_DIR / "loop13b_clean6_portfolio.csv", index=False)
    pd.DataFrame(yrows).to_csv(RES_DIR / "loop13b_clean6_yearly.csv", index=False)
    pd.DataFrame(mc_rows).to_csv(RES_DIR / "loop13b_clean6_montecarlo.csv", index=False)
    for fn in ["loop13b_clean6_portfolio.csv", "loop13b_clean6_yearly.csv", "loop13b_clean6_montecarlo.csv"]:
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)
    shutil.copy2(Path(__file__), SCRATCH / Path(__file__).name)
    print(f"\nDONE loop13b in {time.time()-t0:.1f}s (WF: {wf_1x['grn']}/7, {wf_vb['grn']}/7, {wf_ex['grn']}/7)", flush=True)


if __name__ == "__main__":
    main()
