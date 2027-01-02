#!/usr/bin/env python3
"""Phase 12A: REAL6 Default Deliverable Universe Baseline (2017-2026).

Default realistic physically-deliverable AMP universe (live AMP Overnight Maintenance Margins):
  - MGC (Micro Gold,   div=10, ovn=$2,428, 5x=$12,140, fee=$1.50)
  - SIL (Micro Silver, div=5,  ovn=$4,271, 5x=$21,355, fee=$1.50)
  - CLE (Full WTI,     div=1,  ovn=$8,140, 5x=$40,700, fee=$4.50)
  - NGE (Full Nat Gas, div=1,  ovn=$4,437, 5x=$22,185, fee=$4.50)
  - ZSE (Full Soybean, div=1,  ovn=$2,530, 5x=$12,650, fee=$4.50)
  - ZCE (Full Corn,    div=1,  ovn=$1,210, 5x=$6,050,  fee=$4.50)
  Total 5x deposit = $115,080.00.

Evaluates:
  1. Standalone Continuous + 10 Fresh-Deposit Years (H1SEL_R6 and ALL_R6).
  2. Per-symbol breakdown inside R6_5STRAT_OPT and R6_9STRAT_ALL.
  3. 10 combined shared-account M1-bucketed intrabar MTM portfolios.

Outputs:
  research/results/loop12a_real6_standalone.csv
  research/results/loop12a_real6_portfolio.csv
  research/results/loop12a_real6_yearly.csv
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
SCRATCH = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch")
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop7a_sleeve_opt as l7a
import loop10_fresh_year_and_portfolio as l10
import loop11c_combined_upgrade as l11c

REAL6 = mp.DEFAULT_UNIVERSE
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"


def run_r6(preps: dict, m1_map: dict, sn: str, sym: str, start_ts: int, end_ts: int, **extra) -> tuple[dict, list[dict]]:
    fam, sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, dmode, cap, rpct, use_rng05, _ = l11c.STRATS[sn]
    pd_s = preps[fam][sym]
    atr = pd_s["atr"]
    sl_arr = (0.5 * pd_s["sl_override"]) if use_rng05 else (sl_m * atr)
    kw = dict(
        hold_bars=hold_b, risk_pct=rpct, sl_cap_mode=cap,
        spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
        trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
        warmup_bars=pd_s["warm"], dir_mode=dmode,
        exit_sig_arr=pd_s.get("exit_sig"),
        start_ts=start_ts, end_ts=end_ts,
        return_trades=True,
    )
    kw.update(extra)
    r = mp.sim_default_real6(
        pd_s["tf_meta"], m1_map[sym], sym, pd_s["sig"], sl_arr,
        (tp_m * atr) if tp_m > 0 else None, **kw,
    )
    tl = r.pop("trades_log")
    live_sym, _, ovn_mg, fee, _ = mp.REAL6_SPECS[sym]
    for t in tl:
        t["symbol"] = sym
        t["live_symbol"] = live_sym
        t["strat"] = sn
        t["margin_eff"] = r["margin_eff"]
        t["dpp_eff"] = r["dpp_eff"]
        t["rt_fee"] = kw.get("rt_fee", fee)
    return r, tl


def eval_trade_bundle(c_logs: list[dict], y_logs: dict[int, list[dict]], m1_map: dict, dep: float) -> tuple[dict, list[dict]]:
    cp = l10.sim_shared_portfolio(c_logs, m1_map, dep, 9.98)
    yn, yg, yddu, yddp, ylbl, ymo, ymg = [], [], [], [], [], [], []
    grn = srv = so_cnt = 0
    yr_rows = []
    for y in YEARS:
        yp = l10.sim_shared_portfolio(y_logs[y], m1_map, dep, 1.0)
        yn.append(yp["net_af"])
        yg.append(yp["total_gain_pct"])
        yddu.append(yp["max_dd_usd"])
        yddp.append(yp["max_dd_pct"])
        ylbl.append(y)
        ymo.append(yp["max_open"])
        ymg.append(yp["peak_mg_pct"])
        if yp["net_af"] > 0:
            grn += 1
        if yp["surv"]:
            srv += 1
        so_cnt += yp["stopout"]
        yr_rows.append({
            "year": y, "dep": dep, "trades": yp["trades"], "pf": yp["pf"],
            "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
            "max_open": yp["max_open"], "peak_mg_pct": yp["peak_mg_pct"], "stopout": yp["stopout"],
        })
    bi = int(np.argmax(yg))
    wi = int(np.argmin(yg))
    du = int(np.argmax(yddu))
    dp = int(np.argmax(yddp))
    fy_tot = 100.0 * sum(yn) / dep if dep > 0 else 0.0
    summary = {
        "dep": dep, "tr": cp["trades"], "tr_yr": cp["trades"] / 9.98, "wr_pct": cp["wr_pct"],
        "pf_h1": cp["pf_h1"], "pf_h2": cp["pf_h2"], "pf_22_25": cp["pf_22_25"], "pf_full": cp["pf"],
        "c_gain": cp["total_gain_pct"], "c_avg": cp["avg_yr_pct"],
        "c_ddu": cp["max_dd_usd"], "c_ddp": cp["max_dd_pct"],
        "fy_gain": fy_tot, "fy_avg": fy_tot / 9.98, "fy_med": float(np.median(yg)),
        "fy_bst": yg[bi], "fy_bst_yr": ylbl[bi], "fy_wst": yg[wi], "fy_wst_yr": ylbl[wi],
        "fy_ddu": yddu[du], "fy_ddu_yr": ylbl[du], "fy_ddp": yddp[dp], "fy_ddp_yr": ylbl[dp],
        "mo": max(ymo), "mg_pct": max(ymg), "grn": grn, "srv": srv, "so": so_cnt,
    }
    return summary, yr_rows


def main():
    t0 = time.time()
    print(f"Loading frames & M1 caches for REAL6={REAL6} (5x ovn dep=${mp.real6_deposit():,.0f})...", flush=True)
    F = l7a.build_all_frames()
    m1_map = {s: mp.load_m1(s) for s in REAL6}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = l11c.build_all_preps(F, gmeta)
    print(f"Ready in {time.time() - t0:.1f}s", flush=True)

    # Cache (sn, sym, w_key) trade logs
    t_cache: dict = {}

    def get_tl(sn: str, sym: str, w_key: str, s_ts: int, e_ts: int) -> list[dict]:
        k = (sn, sym, w_key)
        if k not in t_cache:
            _, tl = run_r6(preps, m1_map, sn, sym, s_ts, e_ts)
            t_cache[k] = tl
        return t_cache[k]

    # 1) Standalone on REAL6 (H1SEL_R6 and ALL_R6)
    strat_list = ["S2_TRL", "N3_P11", "W3a_NC", "W3a_C25", "S1_P11", "S1_L", "S1_B", "S3_NC", "W1_NY", "W4_NY", "W6_DON", "N1_P11"]
    s_rows = []
    for sn in strat_list:
        h1_r6 = [s for s in l11c.STRATS[sn][11] if s in REAL6]
        for scope, syms in [("H1SEL_R6", h1_r6), ("ALL_R6", REAL6)]:
            dep = mp.real6_deposit(syms)
            c_logs = [t for s in syms for t in get_tl(sn, s, "FULL", FULL_START, FULL_END)]
            y_logs = {y: [t for s in syms for t in get_tl(sn, s, str(y), *Y_BOUNDS[y])] for y in YEARS}
            sm, _ = eval_trade_bundle(c_logs, y_logs, m1_map, dep)
            row = {"strategy": sn, "scope": scope, "syms_live": ",".join(mp.REAL6_SPECS[s][0] for s in syms)}
            row.update(sm)
            s_rows.append(row)
    sdf = pd.DataFrame(s_rows)
    sdf.to_csv(RES_DIR / "loop12a_real6_standalone.csv", index=False)

    print("\n=== REAL6 STANDALONE BASELINE (10 FRESH-DEPOSIT YEARS 2017-2026, REAL AMP OVERNIGHT MARGINS) ===")
    hdr = (f"{'Strategy':<9} {'Scope':<8} {'LiveSyms':<24} {'Dep($)':>8} {'Tr/y':>4} {'WR%':>5} {'PF(H1/H2/22-25)':<17} | "
           f"{'C-Gain%':>7} {'C-DD%':>5} | {'FY-Gain%':>8} {'AvgYr':>6} {'Best(Yr)':>12} {'Worst(Yr)':>12} {'FY-DD($/%)':>15} {'G/S':>5}")
    print(hdr)
    print("-" * len(hdr))
    for _, r in sdf[sdf["scope"] == "H1SEL_R6"].iterrows():
        pfs = f"{r['pf_full']:.2f}({r['pf_h1']:.2f}/{r['pf_h2']:.2f}/{r['pf_22_25']:.2f})"
        bst = f"{r['fy_bst']:+.0f}%({int(r['fy_bst_yr'])})"
        wst = f"{r['fy_wst']:+.0f}%({int(r['fy_wst_yr'])})"
        print(
            f"{r['strategy']:<9} {r['scope']:<8} {r['syms_live']:<24} ${r['dep']:>7,.0f} {r['tr_yr']:4.0f} {r['wr_pct']:4.1f}% {pfs:<17} | "
            f"{r['c_gain']:+6.1f}% {r['c_ddp']:4.1f}% | {r['fy_gain']:+7.1f}% {r['fy_avg']:+5.1f}% {bst:>12} {wst:>12} "
            f"${r['fy_ddu']:>6,.0f}/{r['fy_ddp']:4.1f}% {int(r['grn']):>2}/{int(r['srv']):<2}"
        )

    # 2) Combined shared-account portfolios on REAL6
    p10_5 = ["S1_L", "S2_TRL", "S3_NC", "N1_L", "N3_L"]
    p11_5 = ["S1_P11", "S2_TRL", "S3_NC", "N1_P11", "N3_P11"]
    p11_6n = p11_5 + ["W3a_NC"]
    p11_6c = p11_5 + ["W3a_C25"]
    p11_8 = p11_6n + ["W6_DON", "W4_NY"]
    p11_9 = p11_8 + ["W1_NY"]
    p11_9ls = ["S1_B", "S2_TRL", "S3_NC", "N1_P11", "N3_P11", "W3a_NC", "W6_DON", "W4_NY", "W1_NY"]

    PORTFOLIOS = [
        ("R6_5STRAT_P10",         p10_5,   REAL6),
        ("R6_5STRAT_OPT",         p11_5,   REAL6),
        ("R6_6STRAT_W3aNC",       p11_6n,  REAL6),
        ("R6_6STRAT_W3aC25",      p11_6c,  REAL6),
        ("R6_8STRAT_W3a_W6_W4",   p11_8,   REAL6),
        ("R6_9STRAT_ALL",         p11_9,   REAL6),
        ("R6_9STRAT_LS_MIX",      p11_9ls, REAL6),
        ("R6_NO_CLE_9STRAT",      p11_9,   [s for s in REAL6 if s != "CLE"]),
        ("R6_NO_SIL_9STRAT",      p11_9,   [s for s in REAL6 if s != "SIE"]),
        ("R6_METALS_ONLY_9STRAT", p11_9,   ["GCE", "SIE"]),
    ]

    p_rows, y_all = [], []
    for pname, slist, sallow in PORTFOLIOS:
        dep = mp.real6_deposit(sallow)
        c_logs = [t for sn in slist for s in l11c.STRATS[sn][11] if s in sallow for t in get_tl(sn, s, "FULL", FULL_START, FULL_END)]
        y_logs = {
            y: [t for sn in slist for s in l11c.STRATS[sn][11] if s in sallow for t in get_tl(sn, s, str(y), *Y_BOUNDS[y])]
            for y in YEARS
        }
        sm, yrs = eval_trade_bundle(c_logs, y_logs, m1_map, dep)
        row = {"portfolio": pname, "syms_live": ",".join(mp.REAL6_SPECS[s][0] for s in sallow)}
        row.update(sm)
        p_rows.append(row)
        for yr in yrs:
            yr["portfolio"] = pname
            y_all.append(yr)

    pdf = pd.DataFrame(p_rows)
    ydf = pd.DataFrame(y_all)
    pdf.to_csv(RES_DIR / "loop12a_real6_portfolio.csv", index=False)
    ydf.to_csv(RES_DIR / "loop12a_real6_yearly.csv", index=False)

    print("\n=== REAL6 COMBINED SHARED-ACCOUNT PORTFOLIOS (CONTINUOUS + 10 FRESH-DEPOSIT YEARS 2017-2026) ===")
    phdr = (f"{'Portfolio':<22} {'Dep($)':>8} {'Tr':>5} {'PF(H1/H2/22-25)':<17} | {'C-Gain%':>7} {'AvgYr':>6} {'C-DD($/%)':>15} | "
            f"{'FY-Gain%':>8} {'FY-Avg':>6} {'Best/Worst':>13} {'FY-DD($/%)':>15} {'MO/Mg%':>8} {'G/S':>5} {'SO':>2}")
    print(phdr)
    print("-" * len(phdr))
    for _, r in pdf.iterrows():
        pfs = f"{r['pf_full']:.2f}({r['pf_h1']:.2f}/{r['pf_h2']:.2f}/{r['pf_22_25']:.2f})"
        bw = f"{r['fy_bst']:+.0f}/{r['fy_wst']:+.0f}%"
        mm = f"{int(r['mo'])}/{r['mg_pct']:.0f}%"
        print(
            f"{r['portfolio']:<22} ${r['dep']:>7,.0f} {int(r['tr']):>5} {pfs:<17} | {r['c_gain']:+6.1f}% {r['c_avg']:+5.1f}% "
            f"${r['c_ddu']:>6,.0f}/{r['c_ddp']:4.1f}% | {r['fy_gain']:+7.1f}% {r['fy_avg']:+5.1f}% {bw:>13} "
            f"${r['fy_ddu']:>6,.0f}/{r['fy_ddp']:4.1f}% {mm:>8} {int(r['grn']):>2}/{int(r['srv']):<2} {int(r['so']):>2}"
        )

    # 3) Per-symbol contribution breakdown inside R6_5STRAT_OPT & R6_9STRAT_ALL
    print("\n=== PER-SYMBOL CONTRIBUTION ON REAL6 (FY 2017-2026) ===")
    for lbl, slist in [("R6_5STRAT_OPT", p11_5), ("R6_9STRAT_ALL", p11_9)]:
        print(f"  -- {lbl} --")
        for s in REAL6:
            dep_s = mp.real6_deposit([s])
            cl = [t for sn in slist if s in l11c.STRATS[sn][11] for t in get_tl(sn, s, "FULL", FULL_START, FULL_END)]
            yl = {y: [t for sn in slist if s in l11c.STRATS[sn][11] for t in get_tl(sn, s, str(y), *Y_BOUNDS[y])] for y in YEARS}
            sm, _ = eval_trade_bundle(cl, yl, m1_map, dep_s)
            live = mp.REAL6_SPECS[s][0]
            print(f"    {live:<3} (dep=${dep_s:>6,.0f}): tr={int(sm['tr']):>4} pf={sm['pf_full']:.2f} FY={sm['fy_gain']:+6.1f}% ({sm['fy_avg']:+5.1f}%/y) DD=${sm['fy_ddu']:>6,.0f}/{sm['fy_ddp']:4.1f}% G/S={int(sm['grn'])}/{int(sm['srv'])} net=${dep_s*sm['fy_gain']/100:+,.0f}")

    # 4) Year-by-year matrix
    print("\n=== YEAR-BY-YEAR FRESH-DEPOSIT MATRIX (% Gain / Max DD%) ===")
    print(f"{'Portfolio':<22} " + " ".join(f"{y:>8}" for y in YEARS))
    for p in ["R6_5STRAT_P10", "R6_5STRAT_OPT", "R6_6STRAT_W3aNC", "R6_6STRAT_W3aC25", "R6_9STRAT_ALL", "R6_9STRAT_LS_MIX", "R6_NO_CLE_9STRAT"]:
        sub = ydf[ydf["portfolio"] == p].set_index("year")
        cells = " ".join(f"{sub.loc[y,'gain_pct']:+4.0f}/{sub.loc[y,'max_dd_pct']:2.0f}%" for y in YEARS)
        print(f"{p:<22} {cells}")

    # Mirror outputs to scratch
    for fn in ["loop12a_real6_standalone.csv", "loop12a_real6_portfolio.csv", "loop12a_real6_yearly.csv"]:
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)
    shutil.copy2(Path(__file__), SCRATCH / Path(__file__).name)
    print(f"\nDONE loop12a in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
