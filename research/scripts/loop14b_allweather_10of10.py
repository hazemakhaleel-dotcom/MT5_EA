#!/usr/bin/env python3
"""Phase 14B: All-Weather 10/10 Consistency Audit & Portfolio Validation on REAL6 ($115,080).

Takes the strictly H1-validated discoveries from Phase 14A:
  - X1_XSMOM (Cross-Sectional Commodity Dual/LS Momentum, L=120d, H=20d, SL=3.0 ATR, 2t PF 1.48-1.52)
  - S3_SHORT (D1 Keltner +1.5 ATR Bear-Market Rip Sniper below SMA200 -> H1 turn-down, NGE/ZSE, 2t PF 1.38)
  - X4_CHOP  (High-Choppiness CHOP14>55 Two-Sided Keltner MR, NGE/ZSE, 2t PF 1.49)
  - S1_M30_B / S1_M30_S (Two-Sided / Short H4->M30 Trendline Breakout, MGC/SIL/CLE/NGE, 2t PF 1.28 / 1.17)
  - W1_NY_4S (Causal H1-passing 4-symbol W1 Zarattini: MGC, SIL, NGE, ZSE)

Runs:
  1. Pairwise daily P&L correlation matrix across all sleeves (verifies genuine diversification).
  2. Individual sleeve consistency audit (1x vs VOL1.0% risk-parity, 0t vs 2t slippage, 2017-2026).
  3. Head-to-head All-Weather portfolio frontier vs Phase 13 HYBRID_S3_W1 across:
       - 1x, VOL1.0, VOL1.25, VOL1.5, V1.25+B8, V1.5+B8
       - Equal-risk vs Carver Bucket-Balanced (Long-Breakout / Short-Bear / Market-Neutral-Chop)
       - Stop slippage stress: 0t, 1t, 2t, 3t (checking 10/10 green persistence!)
  4. Rolling 3y->1y causal walk-forward (2020-2026, 7 unseen years, SO=0 check).
  5. 1,000-trial disjoint fresh-deposit weekly block-bootstrap Monte Carlo (full & ex-2026).

Outputs:
  research/results/loop14b_corr_matrix.csv
  research/results/loop14b_sleeves_consistency.csv
  research/results/loop14b_allweather_portfolio.csv
  research/results/loop14b_allweather_yearly.csv
  research/results/loop14b_allweather_montecarlo.csv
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
import loop14a_allweather_alphas as l14a

REAL6 = mp.DEFAULT_UNIVERSE
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = l10.FULL_END_TS
DEP_R6 = mp.real6_deposit(REAL6)


def _gather_sleeve(
    sname: str,
    pmap: dict,
    m1_map: dict,
    syms: list[str],
    cfg: dict,
    slip_ticks: float = 0.0,
) -> tuple[list[dict], dict[int, list[dict]], float]:
    cl: list[dict] = []
    yl: dict[int, list[dict]] = {y: [] for y in YEARS}
    for s in syms:
        live, _, _, fee, _ = mp.REAL6_SPECS[s]
        r = l13a.sim_one(pmap[s], m1_map[s], s, cfg, FULL_START, FULL_END, return_trades=True, slip_ticks=slip_ticks)
        for t in r["trades_log"]:
            t.update(symbol=s, live_symbol=live, strat=sname, margin_eff=r["margin_eff"], dpp_eff=r["dpp_eff"], rt_fee=fee)
        cl.extend(r["trades_log"])
        for y in YEARS:
            ry = l13a.sim_one(pmap[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=True, slip_ticks=slip_ticks)
            for t in ry["trades_log"]:
                t.update(symbol=s, live_symbol=live, strat=sname, margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee)
            yl[y].extend(ry["trades_log"])
    return cl, yl, mp.real6_deposit(syms)


def _combine_logs(
    sleeve_logs: dict[str, tuple[list[dict], dict[int, list[dict]], float]],
    names: list[str],
    weights: dict[str, float] | None = None,
) -> tuple[list[dict], dict[int, list[dict]]]:
    """Merge selected sleeves; optional weights scale each trade's target-risk weight tag."""
    cl: list[dict] = []
    yl: dict[int, list[dict]] = {y: [] for y in YEARS}
    for nm in names:
        sc, sy, _ = sleeve_logs[nm]
        w = 1.0 if weights is None else float(weights.get(nm, 1.0))
        if w == 1.0:
            cl.extend(sc)
            for y in YEARS:
                yl[y].extend(sy[y])
        else:
            for t in sc:
                tc = dict(t)
                tc["w"] = w
                cl.append(tc)
            for y in YEARS:
                for t in sy[y]:
                    tc = dict(t)
                    tc["w"] = w
                    yl[y].append(tc)
    return cl, yl


def _daily_pnl_series(trades: list[dict]) -> pd.Series:
    if not trades:
        return pd.Series(dtype=np.float64)
    days = pd.to_datetime([t["exit_ts"] for t in trades], unit="s", utc=True).normalize()
    s = pd.Series([t["pnl_af"] for t in trades], index=days, dtype=np.float64)
    return s.groupby(level=0).sum()


def _eval_and_record(
    group: str, label: str, cl: list[dict], yl: dict[int, list[dict]],
    m1_map: dict, dep: float, rows: list[dict], yrows: list[dict], **v2_kw
) -> dict:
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
        f"  {label:<36} tr={int(r['tr']):>4} | {pfs:<18} | "
        f"FY={r['fy_gain']:+6.1f}%({r['fy_avg']:+5.1f}%/y) ex26={r['ex26_fy_gain']:+6.1f}% "
        f"B/W={r['fy_bst']:+4.0f}/{r['fy_wst']:+4.0f}% DD=${r['fy_ddu']:>6,.0f}/{r['fy_ddp']:4.1f}% "
        f"G={int(r['grn']):>2}/10 SO={int(r['so'])}"
    )
    print(f"      YRS: {' '.join(yr_s)}")
    return r


def _run_wf(
    sleeve_defs: dict[str, tuple[dict, list[str], dict]],
    slist: list[str],
    m1_map: dict,
    dep: float,
    label: str,
    **v2_kw,
) -> dict:
    """Rolling 3y -> 1y causal WF (2020-2026): pick (sleeve, sym) w/ trailing 3y PF>=1.05 & tr>=5."""
    all_y: dict[tuple[str, str, int], list[dict]] = {}
    for sn in slist:
        pmap, _, cfg = sleeve_defs[sn]
        for s in REAL6:
            live, _, _, fee, _ = mp.REAL6_SPECS[s]
            for y in YEARS:
                ry = l13a.sim_one(pmap[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=True)
                for t in ry["trades_log"]:
                    t.update(symbol=s, live_symbol=live, strat=sn, margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee)
                all_y[(sn, s, y)] = ry["trades_log"]

    wf_years = list(range(2020, 2027))
    gains, ddu, ddp, grn, srv, so = [], [], [], 0, 0, 0
    yr_s = []
    for y in wf_years:
        active = []
        for sn in slist:
            for s in REAL6:
                hist = [t for hy in (y - 3, y - 2, y - 1) for t in all_y.get((sn, s, hy), [])]
                if len(hist) < 5:
                    continue
                gp = sum(t["pnl_af"] for t in hist if t["pnl_af"] > 0)
                gl = -sum(t["pnl_af"] for t in hist if t["pnl_af"] < 0)
                pf = (gp / gl) if gl > 0 else (99.99 if gp > 0 else 0.0)
                if pf >= 1.05:
                    active.extend(all_y[(sn, s, y)])
        yp = l12b.sim_portfolio_v2(active, m1_map, dep, 1.0, **v2_kw)
        gains.append(yp["total_gain_pct"])
        ddu.append(yp["max_dd_usd"])
        ddp.append(yp["max_dd_pct"])
        if yp["net_af"] > 0:
            grn += 1
        if yp["surv"]:
            srv += 1
        so += yp["stopout"]
        yr_s.append(f"{y%100:02d}:{yp['total_gain_pct']:+4.0f}%")
    tot = sum(gains)
    print(f"  {label:<36} 7y_WF={tot:+6.1f}%({tot/7.0:+5.1f}%/y) B/W={max(gains):+4.0f}/{min(gains):+4.0f}% "
          f"DD=${max(ddu):>6,.0f}/{max(ddp):4.1f}% G/S={grn}/7,{srv}/7 SO={so}")
    print(f"      WF : {' '.join(yr_s)}")
    return {"label": label, "tot_7y": tot, "avg_yr": tot / 7.0, "bst": max(gains), "wst": min(gains),
            "dd_usd": max(ddu), "dd_pct": max(ddp), "grn": grn, "srv": srv, "so": so}


def main():
    t0 = time.time()
    print("Loading REAL6 frames & M1 caches for Phase 14B all-weather 10/10 validation...", flush=True)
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
    new_p = l14a.build_new_preps(F, gmeta)
    p13 = json.loads((RES_DIR / "loop13a_promoted_configs.json").read_text())["promoted"]

    # Define ALL candidate sleeves (all strictly H1-validated -> untouched OOS H2!)
    sleeve_defs: dict[str, tuple[dict, list[str], dict]] = {
        # Phase 12/13 Clean 6
        "S1_P11":    (preps["S1_P11"],           ["GCE", "SIE", "CLE", "NGE", "ZSE"],
                      dict(sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0)),
        "S1_P13":    (s1_x["H1_LR2_VR12_EUUS"],  ["GCE", "SIE", "CLE", "NGE", "ZSE"], p13["S1_UNI"]["cfg"]),
        "S1_M30_L":  (s1_x["M30_LR3_ACT"],       ["GCE", "SIE", "CLE", "NGE"],
                      dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="dynamic_eq", rpct=15.0)),
        "S1_M30_B":  (s1_x["M30_LR3_ACT"],       ["GCE", "SIE", "CLE", "NGE"],
                      dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="dynamic_eq", rpct=15.0)),
        "S1_M30_S":  (s1_x["M30_LR3_ACT"],       ["CLE", "NGE"],
                      dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=2, cap="dynamic_eq", rpct=15.0)),
        "S2_TRL":    (preps["S2"],               ["GCE", "SIE"], p13["S2_TRL"]["cfg"]),
        "S3_L_P13":  (preps["S3"],               ["GCE", "SIE", "ZSE", "ZCE"], p13["S3_NC"]["cfg"]),
        "S3_S_P14":  (new_p["S3B_K15"],          ["NGE", "ZSE"],
                      dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=2, cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
        "N3_BASE":   (preps["N3_P11"],           ["GCE", "SIE", "CLE", "NGE"],
                      dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        "N3_P13":    (preps["N3_P11"],           ["GCE", "SIE", "CLE", "NGE"], p13["N3_P11"]["cfg"]),
        "W1_P13":    (preps["W1"],               ["GCE", "NGE"], p13["W1_NY"]["cfg"]),
        "W1_P13_4S": (preps["W1"],               ["GCE", "SIE", "NGE", "ZSE"], p13["W1_NY"]["cfg"]),
        "W3a_LIM10": (preps["W3a"],              ["GCE", "SIE", "CLE"], p13["W3a_LIM10"]["cfg"]),
        "W3a_L_MS":  (preps["W3a"],              ["GCE", "SIE"], p13["W3a_LIM10"]["cfg"]),
        "W3a_S_NGE": (new_p["W3aB_IBS15"],       ["NGE"],
                      dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
        # Phase 14A New Uncorrelated All-Weather Families (H1-selected!)
        "X1_K1D":    (new_p["X1_XSMOM_L120_K1_DUAL"], ["GCE", "SIE", "NGE", "ZSE"],
                      dict(sl_m=3.0, tp_m=0.0, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        "X1_K2LS":   (new_p["X1_XSMOM_L120_K2_LS"],   ["GCE", "SIE", "NGE", "ZSE"],
                      dict(sl_m=3.0, tp_m=0.0, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        "X1_K1LS10": (new_p["X1_XSMOM_L120_K1_LS"],   ["GCE", "SIE", "ZSE", "ZCE"],
                      dict(sl_m=2.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        "X4_CHOP":   (new_p["X4_CHOP_CHOP55_KELT15"], ["NGE", "ZSE"],
                      dict(sl_m=2.0, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
        "X2_SKEW":   (new_p["X2_SKEW_L240_K1_R5"],    REAL6,
                      dict(sl_m=2.5, tp_m=0.0, hold_b=5, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
    }

    # Gather 0t, 1t, 2t, 3t logs for every sleeve
    logs_by_slip: dict[float, dict[str, tuple[list[dict], dict[int, list[dict]], float]]] = {}
    for st_val in [0.0, 1.0, 2.0, 3.0]:
        logs_by_slip[st_val] = {
            nm: _gather_sleeve(nm, pmap, m1_map, syms, cfg, slip_ticks=st_val)
            for nm, (pmap, syms, cfg) in sleeve_defs.items()
        }
    logs0 = logs_by_slip[0.0]
    logs2 = logs_by_slip[2.0]

    # 1. Pairwise Daily P&L Correlation Matrix
    corr_names = ["S1_P11", "S1_M30_B", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_BASE", "W1_P13_4S", "W3a_LIM10", "X1_K1D", "X1_K2LS", "X4_CHOP", "X2_SKEW"]
    df_daily = pd.DataFrame({nm: _daily_pnl_series(logs0[nm][0]) for nm in corr_names}).fillna(0.0)
    corr_mat = df_daily.corr()
    print("\n=== 1. DAILY P&L CORRELATION MATRIX (ALL-WEATHER SLEEVES) ===")
    print(corr_mat.round(2).to_string())
    corr_mat.to_csv(RES_DIR / "loop14b_corr_matrix.csv")

    # 2. Individual Sleeve Consistency Audit (1x vs VOL1.0% Risk Parity, 0t vs 2t)
    print("\n=== 2. INDIVIDUAL SLEEVE CONSISTENCY AUDIT (1X vs VOL1.0% RISK PARITY, 0t vs 2t) ===")
    v10_s = dict(target_risk_pct=1.0, max_margin_pct=70.0)
    sl_rows = []
    # Also test Two-Sided Unified S3 (S3_L_P13 + S3_S_P14) and Unified X1 (X1_K1D + X1_K2LS)
    unified_extras = {
        "S3_UNIFIED_LS":  (["S3_L_P13", "S3_S_P14"], mp.real6_deposit(["GCE", "SIE", "NGE", "ZSE", "ZCE"])),
        "X1_UNIFIED":     (["X1_K1D", "X1_K2LS"],    mp.real6_deposit(["GCE", "SIE", "NGE", "ZSE"])),
        "W3a_UNIFIED_LS": (["W3a_LIM10", "W3a_S_NGE"], mp.real6_deposit(["GCE", "SIE", "CLE", "NGE"])),
    }
    audit_items = [(nm, [nm], logs0[nm][2]) for nm in sleeve_defs] + [(k, v[0], v[1]) for k, v in unified_extras.items()]
    for nm, parts, dep in audit_items:
        c0, y0 = _combine_logs(logs0, parts)
        c2, y2 = _combine_logs(logs2, parts)
        for mode_lbl, kw in [("1X", {}), ("VOL10", v10_s)]:
            r0 = l12b.eval_v2(mode_lbl, f"{nm}_{mode_lbl}", c0, y0, m1_map, dep=dep, **kw)
            r2 = l12b.eval_v2(mode_lbl, f"{nm}_{mode_lbl}_2T", c2, y2, m1_map, dep=dep, **kw)
            yr_vals = []
            for y in YEARS:
                yp = l12b.sim_portfolio_v2(y0[y], m1_map, dep, 1.0, **kw)
                yr_vals.append(yp["total_gain_pct"])
            sl_rows.append({
                "sleeve": nm, "sizing": mode_lbl, "dep": dep, "tr": r0["tr"],
                "pf_full": r0["pf_full"], "pf_h1": r0["pf_h1"], "pf_h2": r0["pf_h2"],
                "pf_2t": r2["pf_full"], "fy_gain": r0["fy_gain"], "fy_avg": r0["fy_avg"],
                "bst": r0["fy_bst"], "wst": r0["fy_wst"], "dd_pct": r0["fy_ddp"],
                "grn_0t": int(r0["grn"]), "grn_2t": int(r2["grn"]), "so": int(r0["so"]),
                **{f"y{y}": round(yr_vals[i], 1) for i, y in enumerate(YEARS)},
            })
            if mode_lbl == "VOL10" or int(r0["grn"]) >= 8:
                ys = " ".join(f"{y%100:02d}:{yr_vals[i]:+4.0f}" for i, y in enumerate(YEARS))
                print(
                    f"  {nm:<15} {mode_lbl:<5} dep=${dep:>7,.0f} PF={r0['pf_full']:.2f}({r0['pf_h1']:.2f}/{r0['pf_h2']:.2f}) "
                    f"2t={r2['pf_full']:.2f} | FY={r0['fy_gain']:+6.1f}% DD={r0['fy_ddp']:4.1f}% "
                    f"G={int(r0['grn']):>2}/10(2t:{int(r2['grn']):>2}) SO={int(r0['so'])} | {ys}"
                )
    pd.DataFrame(sl_rows).to_csv(RES_DIR / "loop14b_sleeves_consistency.csv", index=False)

    # 3. All-Weather Combined Portfolio Frontier ($115,080 REAL6)
    v10 = dict(target_risk_pct=1.0, max_margin_pct=70.0)
    v125 = dict(target_risk_pct=1.25, max_margin_pct=70.0)
    v15 = dict(target_risk_pct=1.5, max_margin_pct=70.0)
    v10_b8 = dict(target_risk_pct=1.0, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")
    v125_b8 = dict(target_risk_pct=1.25, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")
    v15_b8 = dict(target_risk_pct=1.5, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")

    # Portfolio definitions (all strictly H1-validated sleeves!)
    port_defs: dict[str, list[str]] = {
        # Phase 13 Champion Baseline (6 sleeves, 5 long-only + 1 two-sided)
        "P13_HYBRID_S3W1":   ["S1_P11", "S2_TRL", "S3_L_P13", "N3_BASE", "W1_P13", "W3a_LIM10"],
        # AW_7S_X1: Add Cross-Sectional Dual Momentum X1_K1D (100% market-neutral L/S, +3.7% in 2018, +13% in 2023)
        "AW_7S_X1D":         ["S1_P11", "S2_TRL", "S3_L_P13", "N3_BASE", "W1_P13", "W3a_LIM10", "X1_K1D"],
        # AW_7S_X1K2: Add X1_K2LS (9/10 green standalone, 2t PF 1.52)
        "AW_7S_X1K2":        ["S1_P11", "S2_TRL", "S3_L_P13", "N3_BASE", "W1_P13", "W3a_LIM10", "X1_K2LS"],
        # AW_8S_CORE: Clean 6 + X1_K1D + S3_S_P14 (true Bear Sniper: +13.5% in 2018, +13.0% in 2023!)
        "AW_8S_CORE":        ["S1_P11", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_BASE", "W1_P13", "W3a_LIM10", "X1_K1D"],
        # AW_9S_FULL: AW_8S_CORE + X4_CHOP (High-Chop Range MR: +4% in 17, +10.3% in 18, +6.2% in 23!)
        "AW_9S_FULL":        ["S1_P11", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_BASE", "W1_P13", "W3a_LIM10", "X1_K1D", "X4_CHOP"],
        # AW_9S_X1K2: Same with X1_K2LS instead of X1_K1D
        "AW_9S_X1K2":        ["S1_P11", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_BASE", "W1_P13", "W3a_LIM10", "X1_K2LS", "X4_CHOP"],
        # AW_9S_M30B_W14: Upgrade S1 -> S1_M30_B (Two-Sided M30 TL!) & W1 -> 4-symbol H1-passing W1_P13_4S!
        "AW_9S_M30B_W14":    ["S1_M30_B", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_BASE", "W1_P13_4S", "W3a_LIM10", "X1_K1D", "X4_CHOP"],
        # AW_10S_ALLWEATHER: Clean 6 (w/ W1_4S + S1_M30_L + S1_M30_S) + X1_K1D + X1_K2LS + S3_S + X4_CHOP
        "AW_10S_DUALX1":     ["S1_P11", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_BASE", "W1_P13_4S", "W3a_LIM10", "X1_K1D", "X1_K2LS", "X4_CHOP"],
        # AW_8S_LOWSLIP: Slippage-proof core (drops N3 high-freq drag? Test with & without N3!)
        "AW_8S_LOWSLIP":     ["S1_M30_B", "S2_TRL", "S3_L_P13", "S3_S_P14", "W1_P13_4S", "W3a_LIM10", "X1_K1D", "X1_K2LS", "X4_CHOP"],
        # AW_8S_P13EX: P13 tight exits (S1_P13 + N3_P13 + S3_L_P13 + W1_P13_4S) + Bear/Chop/XSMOM defenders!
        "AW_9S_P13EX":       ["S1_P13", "S2_TRL", "S3_L_P13", "S3_S_P14", "N3_P13", "W1_P13_4S", "W3a_LIM10", "X1_K1D", "X4_CHOP"],
    }

    rows: list[dict] = []
    yrows: list[dict] = []

    print("\n=== 3. ALL-WEATHER COMBINED PORTFOLIO FRONTIER ($115,080 REAL6) — 0t & 2t SLIPPAGE ===")
    for pname, slist in port_defs.items():
        c0, y0 = _combine_logs(logs0, slist)
        c2, y2 = _combine_logs(logs2, slist)
        print(f"\n--- {pname} ({len(slist)} sleeves: {','.join(slist)}) ---")
        for slbl, kw in [("1X", {}), ("VOL10", v10), ("V125B8", v125_b8), ("V15B8", v15_b8)]:
            _eval_and_record(pname, f"{pname}_{slbl}", c0, y0, m1_map, DEP_R6, rows, yrows, **kw)
        for slbl, kw in [("1X_2T", {}), ("VOL10_2T", v10), ("V15B8_2T", v15_b8)]:
            _eval_and_record(pname + "_2T", f"{pname}_{slbl}", c2, y2, m1_map, DEP_R6, rows, yrows, **kw)

    # 4. Full 1t / 2t / 3t Slippage Ladder on Top All-Weather Champions
    print("\n=== 4. FULL 1t / 2t / 3t SLIPPAGE STRESS ON TOP ALL-WEATHER CHAMPIONS ===")
    champ_names = ["AW_9S_FULL", "AW_10S_DUALX1", "AW_8S_LOWSLIP", "AW_9S_M30B_W14"]
    for pname in champ_names:
        slist = port_defs[pname]
        for tk in [1.0, 2.0, 3.0]:
            ct, yt = _combine_logs(logs_by_slip[tk], slist)
            _eval_and_record(f"SLIP_{int(tk)}T", f"{pname}_1X_SLIP{int(tk)}T", ct, yt, m1_map, DEP_R6, rows, yrows)
            _eval_and_record(f"SLIP_{int(tk)}T", f"{pname}_V15B8_SLIP{int(tk)}T", ct, yt, m1_map, DEP_R6, rows, yrows, **v15_b8)

    # 5. Rolling 3y->1y Causal Walk-Forward (2020-2026)
    print("\n=== 5. ROLLING 3Y->1Y CAUSAL WALK-FORWARD (2020-2026) ===")
    wf_res = []
    for pname in ["AW_9S_FULL", "AW_10S_DUALX1", "AW_8S_LOWSLIP"]:
        wf_res.append(_run_wf(sleeve_defs, port_defs[pname], m1_map, DEP_R6, f"{pname}_WF_1X"))
        wf_res.append(_run_wf(sleeve_defs, port_defs[pname], m1_map, DEP_R6, f"{pname}_WF_V15B8", **v15_b8))

    # 6. 1,000-Trial Fresh-Deposit Weekly Block-Bootstrap Monte Carlo (Full & ex-2026)
    print("\n=== 6. 1,000-TRIAL FRESH-DEPOSIT WEEKLY BLOCK-BOOTSTRAP MONTE CARLO ===")
    mc_rows = []
    mc_specs = [
        ("P13_HYBRID_S3W1_V15B8",      "P13_HYBRID_S3W1", 0.0, v15_b8),
        ("AW_8S_CORE_V15B8",           "AW_8S_CORE",      0.0, v15_b8),
        ("AW_9S_FULL_1X",              "AW_9S_FULL",      0.0, {}),
        ("AW_9S_FULL_V15B8",           "AW_9S_FULL",      0.0, v15_b8),
        ("AW_9S_FULL_V15B8_SLIP2T",    "AW_9S_FULL",      2.0, v15_b8),
        ("AW_10S_DUALX1_1X",           "AW_10S_DUALX1",   0.0, {}),
        ("AW_10S_DUALX1_V15B8",        "AW_10S_DUALX1",   0.0, v15_b8),
        ("AW_10S_DUALX1_V15B8_SLIP2T", "AW_10S_DUALX1",   2.0, v15_b8),
        ("AW_8S_LOWSLIP_V15B8",        "AW_8S_LOWSLIP",   0.0, v15_b8),
        ("AW_8S_LOWSLIP_V15B8_SLIP2T", "AW_8S_LOWSLIP",   2.0, v15_b8),
        ("AW_9S_M30B_W14_V15B8",       "AW_9S_M30B_W14",  0.0, v15_b8),
        ("AW_9S_M30B_W14_V15B8_SLIP2T","AW_9S_M30B_W14",  2.0, v15_b8),
    ]
    for mlbl, pname, tk, kw in mc_specs:
        _, myl = _combine_logs(logs_by_slip[tk], port_defs[pname])
        mtl = l12b.collect_fy_accepted(myl, m1_map, DEP_R6, **kw)
        for win_lbl, tmin, tmax in [("2017-2026", FULL_START, FULL_END), ("ex26_17-25", FULL_START, Y26_START)]:
            mr = l12b.monte_carlo_weekly(mtl, DEP_R6, tmin, tmax, f"{mlbl}_{win_lbl}", 1000)
            mr["dep"] = DEP_R6
            mc_rows.append(mr)
            print(
                f"  {mr['label']:<42} | P5/P50/P95={mr['p5_ret']:+5.1f}/{mr['p50_ret']:+5.1f}/{mr['p95_ret']:+5.1f}% | "
                f"P95/P99 DD={mr['p95_dd']:4.1f}/{mr['p99_dd']:4.1f}% | P(neg)={mr['p_neg_yr']:4.1f}% P(SO)={mr['p_stopout']:4.1f}%"
            )

    pd.DataFrame(rows).to_csv(RES_DIR / "loop14b_allweather_portfolio.csv", index=False)
    pd.DataFrame(yrows).to_csv(RES_DIR / "loop14b_allweather_yearly.csv", index=False)
    pd.DataFrame(mc_rows).to_csv(RES_DIR / "loop14b_allweather_montecarlo.csv", index=False)
    for fn in [
        "loop14b_corr_matrix.csv", "loop14b_sleeves_consistency.csv",
        "loop14b_allweather_portfolio.csv", "loop14b_allweather_yearly.csv", "loop14b_allweather_montecarlo.csv",
    ]:
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)
    shutil.copy2(Path(__file__), SCRATCH / Path(__file__).name)
    print(f"\nDONE loop14b in {time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
