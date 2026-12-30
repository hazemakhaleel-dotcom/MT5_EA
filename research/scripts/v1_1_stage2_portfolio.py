#!/usr/bin/env python3
"""V1.1 Stage 2: Combined Multi-Symbol Shared Portfolio Validation.

Consumes ONLY the strictly H1-selected Clean-Lane-Split Symbol Profile Cards from
research/results/v1_1_stage1_selected.csv and evaluates:
  - Compositions: V1_1_ALL_SELECTED, V1_1_CORE_BALANCED (Metals capped <= 2 sleeves)
  - Deposits: $10,000, $12,500, $15,000
  - Sizing & Risk Modes: OPT1_1X_3G, OPT2_MS_PROG_50, OPT3_RP20_SB_50,
    OPT3_RP25_SB_50, OPT3_RP25_SB_55, plus Hard-Kill reset diagnostics
  - Slippage Ladder: 0t, 1t, 2t, 3t
  - Rolling 3y->1y Walk-Forward (2020-2026)
  - 1,000-trial Fresh-Year Weekly Block-Bootstrap MC (full & ex26)
  - Sector Profit Breakdown (Gold <= 60%), Sleeve Yearly PnL, Correlation Matrix

Outputs: research/results/v1_1_stage2_{portfolios,yearly,slippage,walkforward,montecarlo,sectors,corr,sleeves_yearly}.csv
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import v1_1_6block_engine as eng
import v1_stage2_portfolio_validation as v1s2

DEPS = [10000.0, 12500.0, 15000.0]
SLIPS = [0.0, 1.0, 2.0, 3.0]

MODES: dict[str, dict[str, Any]] = {
    "OPT1_1X_3G": dict(
        sizing_mode="OPT1_1X", max_margin_pct=50.0, max_open_risk_pct=14.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True, hard_kill_reset_mode="annual",
    ),
    "OPT2_MS_PROG_50": dict(
        sizing_mode="OPT2_MS_PROG", max_margin_pct=50.0, max_open_risk_pct=14.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True, hard_kill_reset_mode="annual",
    ),
    "OPT3_RP20_SB_50": dict(
        sizing_mode="OPT3_RP20_SB", max_margin_pct=50.0, max_open_risk_pct=14.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True, hard_kill_reset_mode="annual",
    ),
    "OPT3_RP25_SB_50": dict(
        sizing_mode="OPT3_RP25_SB", max_margin_pct=50.0, max_open_risk_pct=16.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True, hard_kill_reset_mode="annual",
    ),
    "OPT3_RP25_SB_55": dict(
        sizing_mode="OPT3_RP25_SB", max_margin_pct=55.0, max_open_risk_pct=16.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True, hard_kill_reset_mode="annual",
    ),
    "OPT3_RP25_2G_50": dict(
        sizing_mode="OPT3_RP25_SB", max_margin_pct=50.0, max_open_risk_pct=16.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=False, hard_kill_reset_mode="none",
    ),
    "OPT3_RP25_HK20_50": dict(
        sizing_mode="OPT3_RP25_SB", max_margin_pct=50.0, max_open_risk_pct=16.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=20.0,
        enable_hard_kill=True, hard_kill_reset_mode="annual",
    ),
    "OPT3_RP25_PERM15_50": dict(
        sizing_mode="OPT3_RP25_SB", max_margin_pct=50.0, max_open_risk_pct=16.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True, hard_kill_reset_mode="none",
    ),
}


def gather_logs(built_list: list[tuple[int, dict[str, Any]]], m1_map: dict[str, dict], slip: float) -> tuple[list[dict], list[dict], dict[int, list[dict]]]:
    c16, c17 = [], []
    yl: dict[int, list[dict]] = {y: [] for y in eng.YEARS_ALL}
    for rank, b in built_list:
        m1 = m1_map[b["sym"]]
        r16 = eng.run_v1_1_sim(b, m1, eng.FULL_START, eng.FULL_END, 15000.0, slip, return_trades=True)
        for t in r16["trades_log"]:
            t["mod_rank"] = rank
            c16.append(t)
        r17 = eng.run_v1_1_sim(b, m1, eng.Y_BOUNDS[2017][0], eng.FULL_END, 15000.0, slip, return_trades=True)
        for t in r17["trades_log"]:
            t["mod_rank"] = rank
            c17.append(t)
        for y in eng.YEARS_ALL:
            a, e = eng.Y_BOUNDS[y]
            ry = eng.run_v1_1_sim(b, m1, a, e, 15000.0, slip, return_trades=True)
            for t in ry["trades_log"]:
                t["mod_rank"] = rank
                yl[y].append(t)
    return c16, c17, yl


def run_wf(built_list: list[tuple[int, dict[str, Any]]], m1_map: dict[str, dict], dep: float, cname: str, mname: str, mkw: dict[str, Any], slip: float) -> list[dict[str, Any]]:
    item_yr: dict[tuple[int, int, float], dict[str, Any]] = {}
    for idx, (rank, b) in enumerate(built_list):
        m1 = m1_map[b["sym"]]
        for slp in {0.0, 2.0, slip}:
            for y in eng.YEARS_FULL:
                a, e = eng.Y_BOUNDS[y]
                item_yr[(idx, y, slp)] = eng.run_v1_1_sim(b, m1, a, e, 15000.0, slp, return_trades=(y >= 2020))

    rows = []
    for test_yr in range(2020, 2027):
        tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
        c_tr: list[dict] = []
        picked: list[str] = []
        for idx, (rank, b) in enumerate(built_list):
            ys0 = [item_yr[(idx, ty, 0.0)] for ty in tr_yrs]
            ys2 = [item_yr[(idx, ty, 2.0)] for ty in tr_yrs]
            if sum(r["trades"] for r in ys0) < 9 or any(r["trades"] == 0 for r in ys0):
                continue
            n0 = np.array([r["net_af"] for r in ys0], dtype=np.float64)
            n2 = np.array([r["net_af"] for r in ys2], dtype=np.float64)
            if int((n0 > 0.0).sum()) < 2 or float(n0.sum()) <= 0.0 or float(n2.sum()) <= 0.0:
                continue
            picked.append(f"{b['label']}:{b['cfg_id']}")
            for t in item_yr[(idx, test_yr, slip)]["trades_log"]:
                tc = dict(t)
                tc["mod_rank"] = rank
                c_tr.append(tc)
        rp = eng.sim_v1_1_account_brain(c_tr, m1_map, dep, 1.0, **mkw)
        rows.append(dict(
            comp=cname, mode=mname, dep=dep, slip=slip, test_yr=test_yr,
            n_sel_sleeves=len(picked), trades=int(rp["trades"]),
            pf=round(float(rp["pf"]), 3), net_af=round(float(rp["net_af"]), 2),
            gain_pct=round(float(rp["total_gain_pct"]), 2),
            max_dd_pct=round(float(rp["max_dd_pct"]), 2),
            stopout=int(rp["stopout"]), max_concurrent_same_sym=int(rp["max_concurrent_same_sym"]),
        ))
    return rows


def main() -> None:
    t0 = time.time()
    sel_csv = RES_DIR / "v1_1_stage1_selected.csv"
    df_sel = pd.read_csv(sel_csv)
    if df_sel.empty:
        raise RuntimeError("No V1.1 Stage 1 survivors!")

    lane_counts = df_sel.groupby("sym")["lane"].nunique()
    assert bool((lane_counts == 1).all()), f"Clean Lane Split violated: {lane_counts.to_dict()}"

    sel_syms = list(df_sel["sym"].unique())
    print(f"=== V1.1 STAGE 2: Portfolio Validation ({len(sel_syms)} symbols, {len(df_sel)} sleeves) ===", flush=True)
    frames, m1_map = eng.load_all_v1_1_frames(sel_syms)

    all_built: list[tuple[int, dict[str, Any]]] = []
    for _, r in df_sel.sort_values(["sym", "mod_rank"]).iterrows():
        sp = json.loads(r["spec_json"])
        all_built.append((int(r["mod_rank"]), eng.build_v1_1_module(r["sym"], frames[r["sym"]], sp)))

    # Structural H1-blind compositions: ALL_SELECTED vs CORE_BALANCED (Metals <= 2 sleeves)
    bal_built = [(rk, b) for rk, b in all_built if not (b["sector"] == "Metals" and rk > 2)]
    COMPS: dict[str, list[tuple[int, dict[str, Any]]]] = {"V1_1_ALL_SELECTED": all_built}
    if len(bal_built) < len(all_built):
        COMPS["V1_1_CORE_BALANCED"] = bal_built

    # Pre-gather per-sleeve logs once for all slips
    slv_cache: dict[tuple[str, str, float], tuple[list[dict], list[dict], dict[int, list[dict]]]] = {}
    for rk, b in all_built:
        for slp in SLIPS:
            key = (b["sym"], b["cfg_id"], slp)
            if key not in slv_cache:
                slv_cache[key] = gather_logs([(rk, b)], m1_map, slp)

    def _combine(blist: list[tuple[int, dict[str, Any]]], slp: float) -> tuple[list[dict], list[dict], dict[int, list[dict]]]:
        c16, c17 = [], []
        yl = {y: [] for y in eng.YEARS_ALL}
        for _, b in blist:
            x16, x17, xy = slv_cache[(b["sym"], b["cfg_id"], slp)]
            c16.extend(x16)
            c17.extend(x17)
            for y in eng.YEARS_ALL:
                yl[y].extend(xy[y])
        return c16, c17, yl

    # Per-sleeve yearly PnL table
    slv_yr_rows = []
    for slp in (0.0, 2.0):
        for rk, b in all_built:
            _, _, xy = slv_cache[(b["sym"], b["cfg_id"], slp)]
            for y in eng.YEARS_ALL:
                sub = xy[y]
                net = sum(float(t["pnl_af"]) for t in sub)
                gp = sum(float(t["pnl_af"]) for t in sub if t["pnl_af"] > 0)
                gl = -sum(float(t["pnl_af"]) for t in sub if t["pnl_af"] <= 0)
                slv_yr_rows.append(dict(
                    slip=slp, label=b["label"], sym=b["sym"], sector=b["sector"], lane=b["lane"],
                    mod_rank=rk, module=b["module"], sub_edge=b["sub_edge"], cfg_id=b["cfg_id"],
                    year=y, trades=len(sub), net_af=round(net, 2), pf=round(eng._pf(gp, gl), 3),
                ))
    pd.DataFrame(slv_yr_rows).to_csv(RES_DIR / "v1_1_stage2_sleeves_yearly.csv", index=False, lineterminator="\n")

    port_rows, yr_rows, slip_rows, mc_rows, sec_rows = [], [], [], [], []
    corr_saved = False

    for cname, blist in COMPS.items():
        for dep in DEPS:
            for mname, mkw in MODES.items():
                # Keep full sweep concise: all modes at $15k + primary modes at $10k/$12.5k
                if dep < 15000.0 and mname not in ("OPT1_1X_3G", "OPT2_MS_PROG_50", "OPT3_RP20_SB_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
                    continue
                for slp in SLIPS:
                    if slp in (1.0, 3.0) and mname not in ("OPT2_MS_PROG_50", "OPT3_RP20_SB_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
                        continue
                    c16, c17, yl = _combine(blist, slp)
                    first_ts = min((int(t["entry_ts"]) for t in c16), default=eng.Y_BOUNDS[2017][0])
                    span16 = max(0.5, (eng.Y_BOUNDS[2026][1] - first_ts) / (365.25 * 86400.0))
                    cp16 = eng.sim_v1_1_account_brain(c16, m1_map, dep, span16, return_accepted=True, **mkw)
                    cp17 = eng.sim_v1_1_account_brain(c17, m1_map, dep, 9.98, return_accepted=True, **mkw)

                    fy_acc, yn, yg, yd = [], [], [], []
                    grn10 = so10 = sb_tot = ht_tot = 0
                    y16_pct = 0.0
                    max_conc = max(int(cp16["max_concurrent_same_sym"]), int(cp17["max_concurrent_same_sym"]))

                    for y in eng.YEARS_ALL:
                        yp = eng.sim_v1_1_account_brain(yl[y], m1_map, dep, 1.0, return_accepted=True, **mkw)
                        max_conc = max(max_conc, int(yp["max_concurrent_same_sym"]))
                        if y == 2016:
                            y16_pct = float(yp["total_gain_pct"])
                        else:
                            fy_acc.extend(yp["accepted"])
                            yn.append(float(yp["net_af"]))
                            yg.append(float(yp["total_gain_pct"]))
                            yd.append(float(yp["max_dd_pct"]))
                            if yp["net_af"] > 0.0:
                                grn10 += 1
                            so10 += int(yp["stopout"])
                            sb_tot += int(yp["soft_brake_trips"])
                            ht_tot += int(yp["hard_total_trips"])
                        if slp in (0.0, 2.0) and mname in ("OPT1_1X_3G", "OPT2_MS_PROG_50", "OPT3_RP20_SB_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
                            yr_rows.append(dict(
                                comp=cname, mode=mname, dep=dep, slip=slp, year=y,
                                is_partial_2016=int(y == 2016), trades=int(yp["trades"]),
                                pf=round(float(yp["pf"]), 3), net_af=round(float(yp["net_af"]), 2),
                                gain_pct=round(float(yp["total_gain_pct"]), 2),
                                max_dd_pct=round(float(yp["max_dd_pct"]), 2),
                                peak_mg_pct=round(float(yp["peak_mg_pct"]), 1),
                                avg_qty=round(float(yp["avg_qty"]), 2),
                                peak_qty=int(yp["peak_qty"]),
                                soft_brake_trips=int(yp["soft_brake_trips"]),
                                hard_total_trips=int(yp["hard_total_trips"]),
                                stopout=int(yp["stopout"]),
                            ))

                    bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
                    fy_pct = 100.0 * sum(yn) / dep
                    c17_fin = dep + float(cp17["net_af"])
                    c17_cagr = 100.0 * ((max(c17_fin, 1.0) / dep) ** (1.0 / 9.98) - 1.0) if c17_fin > 0 else -100.0
                    c16_fin = dep + float(cp16["net_af"])
                    c16_cagr = 100.0 * ((max(c16_fin, 1.0) / dep) ** (1.0 / span16) - 1.0) if c16_fin > 0 else -100.0

                    acc = cp17["accepted"]
                    tot_net = sum(float(t["pnl_af"]) for t in acc)
                    met_net = sum(float(t["pnl_af"]) for t in acc if t["sector"] == "Metals")
                    met_sh = round(100.0 * met_net / tot_net, 1) if abs(tot_net) > 1e-9 else 0.0

                    srow = dict(
                        comp=cname, mode=mname, dep=dep, slip=slp,
                        tr_17_26=int(cp17["trades"]), avg_qty=round(float(cp17["avg_qty"]), 2),
                        peak_qty=int(cp17["peak_qty"]), dflat_pct=round(float(cp17["dflat_pct"]), 1),
                        peak_mg_pct=round(float(cp17["peak_mg_pct"]), 1),
                        pf_full=round(float(cp17["pf"]), 3), pf_h1=round(float(cp17["pf_h1"]), 3),
                        pf_h2=round(float(cp17["pf_h2"]), 3), pf_22_25=round(float(cp17["pf_22_25"]), 3),
                        y2016_pct=round(y16_pct, 2), fy_gain_pct=round(fy_pct, 2),
                        ex26_fy_gain_pct=round(100.0 * sum(yn[:-1]) / dep, 2),
                        best_yr=eng.YEARS_FULL[bi], best_pct=round(yg[bi], 2),
                        worst_yr=eng.YEARS_FULL[wi], worst_pct=round(yg[wi], 2),
                        worst_dd_pct=round(max(yd), 2), grn10=grn10, so10=so10,
                        fy_sb_trips=sb_tot, fy_ht_trips=ht_tot,
                        c16_final=round(c16_fin, 2), c16_cagr_pct=round(c16_cagr, 2),
                        c16_dd_pct=round(float(cp16["max_dd_pct"]), 2),
                        c17_final=round(c17_fin, 2), c17_gain_pct=round(float(cp17["total_gain_pct"]), 2),
                        c17_cagr_pct=round(c17_cagr, 2), c17_dd_pct=round(float(cp17["max_dd_pct"]), 2),
                        c17_so=int(cp17["stopout"]), c17_ht_trips=int(cp17["hard_total_trips"]),
                        metals_share_pct=met_sh, max_concurrent_same_sym=max_conc,
                    )
                    slip_rows.append(srow)
                    if slp in (0.0, 2.0):
                        port_rows.append(srow)

                    if slp in (0.0, 2.0) and dep == 15000.0 and mname in ("OPT2_MS_PROG_50", "OPT3_RP20_SB_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
                        for wlbl, ypool in (("full_17_26", eng.YEARS_FULL), ("ex26_17_25", eng.YEARS_FULL[:-1])):
                            mc = v1s2.run_fresh_year_mc(fy_acc, dep, ypool, n_trials=1000, seed=42)
                            mc_rows.append(dict(comp=cname, mode=mname, dep=dep, slip=slp, window=wlbl, **mc))

                    if slp in (0.0, 2.0) and dep == 15000.0 and mname in ("OPT2_MS_PROG_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
                        by_sec: dict[str, list[dict]] = {}
                        for t in acc:
                            by_sec.setdefault(t["sector"], []).append(t)
                        pos_tot = sum(max(0.0, sum(float(x["pnl_af"]) for x in ts)) for ts in by_sec.values())
                        for sec, ts in sorted(by_sec.items()):
                            sn = sum(float(x["pnl_af"]) for x in ts)
                            gp = sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] > 0)
                            gl = -sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] <= 0)
                            sec_rows.append(dict(
                                comp=cname, mode=mname, slip=slp, level="sector", name=sec,
                                trades=len(ts), net_usd=round(sn, 2), pf=round(eng._pf(gp, gl), 3),
                                share_total_pct=round(100.0 * sn / tot_net, 1) if abs(tot_net) > 1e-9 else 0.0,
                                share_pos_pct=round(100.0 * max(0.0, sn) / pos_tot, 1) if pos_tot > 1e-9 else 0.0,
                            ))
                        if (not corr_saved) and cname == "V1_1_ALL_SELECTED" and mname == "OPT3_RP25_SB_50" and slp == 0.0:
                            dm_sym: dict[str, dict[int, float]] = {}
                            for t in acc:
                                dk = int(t["exit_ts"]) // 86400
                                dm_sym.setdefault(t["label"], {})
                                dm_sym[t["label"]][dk] = dm_sym[t["label"]].get(dk, 0.0) + float(t["pnl_af"])
                            cdf = pd.DataFrame(dm_sym).fillna(0.0).sort_index()
                            if not cdf.empty:
                                cdf.corr().round(3).to_csv(RES_DIR / "v1_1_stage2_corr.csv", lineterminator="\n")
                                corr_saved = True

    if not corr_saved:
        pd.DataFrame().to_csv(RES_DIR / "v1_1_stage2_corr.csv", lineterminator="\n")

    wf_rows = []
    for cname, blist in COMPS.items():
        for mname in ("OPT2_MS_PROG_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
            for slp in (0.0, 2.0):
                wf_rows.extend(run_wf(blist, m1_map, 15000.0, cname, mname, MODES[mname], slp))

    df_p = pd.DataFrame(port_rows)
    df_p.to_csv(RES_DIR / "v1_1_stage2_portfolios.csv", index=False, lineterminator="\n")
    pd.DataFrame(yr_rows).to_csv(RES_DIR / "v1_1_stage2_yearly.csv", index=False, lineterminator="\n")
    pd.DataFrame(slip_rows).to_csv(RES_DIR / "v1_1_stage2_slippage.csv", index=False, lineterminator="\n")
    pd.DataFrame(wf_rows).to_csv(RES_DIR / "v1_1_stage2_walkforward.csv", index=False, lineterminator="\n")
    pd.DataFrame(mc_rows).to_csv(RES_DIR / "v1_1_stage2_montecarlo.csv", index=False, lineterminator="\n")
    pd.DataFrame(sec_rows).to_csv(RES_DIR / "v1_1_stage2_sectors.csv", index=False, lineterminator="\n")

    print(f"\n=== V1.1 STAGE 2 SUMMARY ($15k, 0t & 2t, {time.time() - t0:.1f}s) ===")
    cols = ["comp", "mode", "slip", "tr_17_26", "pf_full", "pf_h1", "pf_h2", "fy_gain_pct", "grn10", "so10", "worst_yr", "worst_pct", "c17_final", "c17_cagr_pct", "c17_dd_pct", "metals_share_pct", "fy_ht_trips", "max_concurrent_same_sym"]
    print(df_p[df_p["dep"] == 15000.0][cols].to_string(index=False))

    print("\n--- Yearly $15k OPT3_RP25_SB_50 & OPT3_RP25_2G_50 (2t) ---")
    dy = pd.DataFrame(yr_rows)
    for cn in COMPS:
        for mn in ("OPT2_MS_PROG_50", "OPT3_RP25_SB_50", "OPT3_RP25_2G_50"):
            sub = dy[(dy["comp"] == cn) & (dy["dep"] == 15000.0) & (dy["mode"] == mn) & (dy["slip"] == 2.0)]
            vals = " | ".join(f"{int(r.year)}:{r.gain_pct:+.1f}%" for _, r in sub.iterrows())
            print(f"  {cn:<18} {mn:<16}: {vals}")


if __name__ == "__main__":
    main()
