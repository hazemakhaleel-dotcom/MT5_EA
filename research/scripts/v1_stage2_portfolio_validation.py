#!/usr/bin/env python3
"""Stage 2: Multi-Symbol Shared Portfolio Validation (Option 2 Milestone Step-Up).

Consumes ONLY the strictly H1-selected Clean-Lane-Split Symbol Profile Cards from
research/results/v1_6block_stage1_selected.csv and evaluates the combined shared
account under Block 6 AccountBrain rules across $10k, $12.5k, and $15k.

Outputs (under research/results/):
  v1_6block_stage2_portfolios.csv
  v1_6block_stage2_yearly.csv
  v1_6block_stage2_slippage.csv
  v1_6block_stage2_walkforward.csv
  v1_6block_stage2_montecarlo.csv
  v1_6block_stage2_sectors.csv
  v1_6block_stage2_corr.csv
  v1_6block_stage2_sleeves_yearly.csv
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

import v1_6block_engine as eng

DEPS = [10000.0, 12500.0, 15000.0]
SLIPS = [0.0, 1.0, 2.0, 3.0]

MODES: dict[str, dict[str, Any]] = {
    "OPT1_1X_3G": dict(
        sizing_mode="OPT1_1X", max_margin_pct=50.0, max_open_risk_pct=8.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True,
    ),
    "OPT2_MS25_R8_3G": dict(
        sizing_mode="OPT2_MS25", max_margin_pct=50.0, max_open_risk_pct=8.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True,
    ),
    "OPT2_MS25_R6_3G": dict(
        sizing_mode="OPT2_MS25", max_margin_pct=50.0, max_open_risk_pct=6.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True,
    ),
    "OPT2_MS25_R8_2G": dict(
        sizing_mode="OPT2_MS25", max_margin_pct=50.0, max_open_risk_pct=8.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=False,
    ),
    "OPT2_PROG_R8_3G": dict(
        sizing_mode="OPT2_PROG", max_margin_pct=50.0, max_open_risk_pct=8.0,
        soft_dd_pct=8.0, soft_reset_pct=4.0, hard_daily_pct=5.0, hard_total_pct=15.0,
        enable_hard_kill=True,
    ),
}


def gather_sleeve_logs(
    built_list: list[tuple[int, dict[str, Any]]],
    m1_map: dict[str, dict],
    slip: float,
) -> tuple[list[dict], list[dict], dict[int, list[dict]]]:
    """Return (cont_2016_2026_logs, cont_2017_2026_logs, fresh_year_logs_by_year)."""
    c16_logs: list[dict] = []
    c17_logs: list[dict] = []
    yr_logs: dict[int, list[dict]] = {y: [] for y in eng.YEARS_ALL}
    for rank, b in built_list:
        m1 = m1_map[b["sym"]]
        is_sec_fast = bool(b["is_dflat_cfg"] == 1 and rank > 1)
        r16 = eng.run_module_sim(b, m1, eng.FULL_START, eng.FULL_END, 15000.0, slip, return_trades=True)
        for t in r16["trades_log"]:
            t["mod_rank"] = rank
            t["is_secondary_fast"] = is_sec_fast
            c16_logs.append(t)
        r17 = eng.run_module_sim(b, m1, eng.Y_BOUNDS[2017][0], eng.FULL_END, 15000.0, slip, return_trades=True)
        for t in r17["trades_log"]:
            t["mod_rank"] = rank
            t["is_secondary_fast"] = is_sec_fast
            c17_logs.append(t)
        for y in eng.YEARS_ALL:
            a, e = eng.Y_BOUNDS[y]
            ry = eng.run_module_sim(b, m1, a, e, 15000.0, slip, return_trades=True)
            for t in ry["trades_log"]:
                t["mod_rank"] = rank
                t["is_secondary_fast"] = is_sec_fast
                yr_logs[y].append(t)
    return c16_logs, c17_logs, yr_logs


def run_fresh_year_mc(
    fy_accepted: list[dict],
    dep: float,
    years_pool: list[int],
    n_trials: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """1,000-trial fresh-year weekly block-bootstrap MC strictly on trades sized at $dep."""
    # Map every UTC calendar week in years_pool (including empty 0-PnL weeks)
    week_keys: list[tuple[int, int]] = []
    for y in years_pool:
        for w in range(1, 53):
            week_keys.append((y, w))
    wk_pnl = {k: 0.0 for k in week_keys}
    wk_mg = {k: 0.0 for k in week_keys}

    for t in fy_accepted:
        x_dt = eng.EPOCH_UTC + pd.Timedelta(seconds=int(t["exit_ts"]))
        iso = x_dt.isocalendar()
        yr, wk = int(iso.year), min(52, int(iso.week))
        if (yr, wk) in wk_pnl:
            wk_pnl[(yr, wk)] += float(t["pnl_af"])
            wk_mg[(yr, wk)] = max(wk_mg[(yr, wk)], float(t["margin_eff"]))

    pnl_vec = np.array([wk_pnl[k] for k in week_keys], dtype=np.float64)
    mg_vec = np.array([wk_mg[k] for k in week_keys], dtype=np.float64)
    n_wk = len(pnl_vec)
    rng = np.random.default_rng(seed)

    ann_rets = np.empty(n_trials, dtype=np.float64)
    max_dds = np.empty(n_trials, dtype=np.float64)
    hk15 = 0
    stopouts = 0
    for i in range(n_trials):
        idx = rng.integers(0, n_wk, size=52)
        p_path = pnl_vec[idx]
        m_path = mg_vec[idx]
        eq = dep + np.cumsum(p_path)
        pk = np.maximum.accumulate(np.r_[dep, eq])[1:]
        dd = 100.0 * (pk - eq) / np.maximum(pk, 1e-9)
        mdd = float(np.max(dd)) if len(dd) else 0.0
        ann_rets[i] = 100.0 * float(np.sum(p_path)) / dep
        max_dds[i] = mdd
        if mdd >= 15.0:
            hk15 += 1
        if bool(np.any(eq < m_path)) or bool(np.any(eq <= 0.0)):
            stopouts += 1

    return dict(
        n_weeks=n_wk,
        med_ret_pct=round(float(np.median(ann_rets)), 2),
        p5_ret_pct=round(float(np.percentile(ann_rets, 5)), 2),
        p95_ret_pct=round(float(np.percentile(ann_rets, 95)), 2),
        p_green_pct=round(100.0 * float(np.mean(ann_rets > 0.0)), 1),
        p95_dd_pct=round(float(np.percentile(max_dds, 95)), 2),
        p_hk15_pct=round(100.0 * hk15 / n_trials, 1),
        p_stopout_pct=round(100.0 * stopouts / n_trials, 1),
    )


def run_rolling_wf(
    built_list: list[tuple[int, dict[str, Any]]],
    m1_map: dict[str, dict],
    dep: float,
    mode_name: str,
    mode_kw: dict[str, Any],
    slip: float,
) -> list[dict[str, Any]]:
    """Trailing 3y -> 1y Walk-Forward (2020-2026) over Clean-Lane-Split sleeve pool."""
    item_yr: dict[tuple[int, int, float], dict[str, Any]] = {}
    for idx, (rank, b) in enumerate(built_list):
        m1 = m1_map[b["sym"]]
        for slp in (0.0, 2.0, slip):
            if (idx, 2017, slp) in item_yr:
                continue
            for y in eng.YEARS_FULL:
                a, e = eng.Y_BOUNDS[y]
                item_yr[(idx, y, slp)] = eng.run_module_sim(b, m1, a, e, 15000.0, slp, return_trades=(y >= 2020))

    rows = []
    for test_yr in range(2020, 2027):
        tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
        cand_trades: list[dict] = []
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
            rt = item_yr[(idx, test_yr, slip)]
            for t in rt["trades_log"]:
                tc = dict(t)
                tc["mod_rank"] = rank
                tc["is_secondary_fast"] = bool(b["is_dflat_cfg"] == 1 and rank > 1)
                cand_trades.append(tc)

        rp = eng.sim_v1_account_brain(cand_trades, m1_map, dep, 1.0, **mode_kw)
        rows.append(dict(
            mode=mode_name, dep=dep, slip=slip, test_yr=test_yr,
            n_sel_sleeves=len(picked), trades=int(rp["trades"]),
            pf=round(float(rp["pf"]), 3), net_af=round(float(rp["net_af"]), 2),
            gain_pct=round(float(rp["total_gain_pct"]), 2),
            max_dd_pct=round(float(rp["max_dd_pct"]), 2),
            peak_mg_pct=round(float(rp["peak_mg_pct"]), 1),
            soft_brake_trips=int(rp["soft_brake_trips"]),
            hard_total_trips=int(rp["hard_total_trips"]),
            stopout=int(rp["stopout"]),
            surv=int(rp["surv"]),
            max_concurrent_same_sym=int(rp["max_concurrent_same_sym"]),
            picked_sleeves="|".join(picked),
        ))
    return rows


def main() -> None:
    t0 = time.time()
    sel_csv = RES_DIR / "v1_6block_stage1_selected.csv"
    if not sel_csv.exists():
        raise FileNotFoundError(f"Missing {sel_csv}; run v1_stage1_solo_audit.py first!")
    df_sel = pd.read_csv(sel_csv)
    if df_sel.empty:
        raise RuntimeError("Stage 1 produced ZERO selected sleeves!")

    # Verify Option A Clean Lane Split: exactly 1 unique lane per symbol!
    lane_counts = df_sel.groupby("sym")["lane"].nunique()
    assert bool((lane_counts == 1).all()), f"Clean Lane Split violated: {lane_counts.to_dict()}"

    sel_syms = list(df_sel["sym"].unique())
    print(f"=== STAGE 2: SHATrade V1 6-Block Portfolio Validation ({len(sel_syms)} symbols, {len(df_sel)} sleeves) ===", flush=True)
    frames, m1_map = eng.load_all_v1_frames(sel_syms)

    built_list: list[tuple[int, dict[str, Any]]] = []
    for _, r in df_sel.sort_values(["sym", "mod_rank"]).iterrows():
        sp = json.loads(r["spec_json"])
        b = eng.build_module_spec(r["sym"], frames[r["sym"]], sp)
        built_list.append((int(r["mod_rank"]), b))
        print(f"  Sleeve: {b['label']:<4} {b['lane']:<4} rank={int(r['mod_rank'])} {b['module']}:{b['cfg_id']} (first_valid={b['first_valid_date']})")

    # Pre-gather sleeve logs for all slippage levels (0, 1, 2, 3 ticks)
    logs_by_slip: dict[float, tuple[list[dict], list[dict], dict[int, list[dict]]]] = {}
    for slp in SLIPS:
        logs_by_slip[slp] = gather_sleeve_logs(built_list, m1_map, slp)
    print(f"Gathered M1 sleeve trade logs for slip={SLIPS} in {time.time() - t0:.1f}s", flush=True)

    # Per-sleeve yearly PnL table (0t & 2t)
    slv_yr_rows: list[dict[str, Any]] = []
    for slp in (0.0, 2.0):
        _, _, yl = logs_by_slip[slp]
        for rank, b in built_list:
            for y in eng.YEARS_ALL:
                sub = [t for t in yl[y] if t["symbol"] == b["sym"] and t["cfg_id"] == b["cfg_id"]]
                net = sum(float(t["pnl_af"]) for t in sub)
                gp = sum(float(t["pnl_af"]) for t in sub if t["pnl_af"] > 0)
                gl = -sum(float(t["pnl_af"]) for t in sub if t["pnl_af"] <= 0)
                slv_yr_rows.append(dict(
                    slip=slp, label=b["label"], sym=b["sym"], sector=b["sector"],
                    lane=b["lane"], mod_rank=rank, module=b["module"], cfg_id=b["cfg_id"],
                    year=y, is_partial_2016=int(y == 2016), trades=len(sub),
                    net_af=round(net, 2), pf=round(eng._pf(gp, gl), 3),
                ))
    pd.DataFrame(slv_yr_rows).to_csv(RES_DIR / "v1_6block_stage2_sleeves_yearly.csv", index=False, lineterminator="\n")

    # Evaluate main portfolio matrix
    port_rows: list[dict[str, Any]] = []
    yearly_rows: list[dict[str, Any]] = []
    slip_rows: list[dict[str, Any]] = []
    mc_rows: list[dict[str, Any]] = []
    sector_rows: list[dict[str, Any]] = []
    corr_saved = False

    for dep in DEPS:
        for mname, mkw in MODES.items():
            for slp in SLIPS:
                # Slippage ladder for all modes at 0t & 2t, full 0/1/2/3t for OPT1 & OPT2 primary
                if slp in (1.0, 3.0) and mname not in ("OPT1_1X_3G", "OPT2_MS25_R8_3G", "OPT2_MS25_R8_2G"):
                    continue
                c16_logs, c17_logs, yl = logs_by_slip[slp]
                first_ts = min((int(t["entry_ts"]) for t in c16_logs), default=eng.Y_BOUNDS[2017][0])
                span16 = max(0.5, (eng.Y_BOUNDS[2026][1] - first_ts) / (365.25 * 86400.0))
                span17 = 9.98

                cp16 = eng.sim_v1_account_brain(c16_logs, m1_map, dep, span16, return_accepted=True, **mkw)
                cp17 = eng.sim_v1_account_brain(c17_logs, m1_map, dep, span17, return_accepted=True, **mkw)

                fy_acc_full: list[dict] = []
                yn_full, yg_full, yd_pct_full = [], [], []
                grn10 = srv10 = so10 = sb_tot = hd_tot = ht_tot = 0
                y16_net = y16_pct = 0.0
                y16_tr = 0
                trip_all: list[str] = []
                max_conc = max(int(cp16["max_concurrent_same_sym"]), int(cp17["max_concurrent_same_sym"]))

                for y in eng.YEARS_ALL:
                    yp = eng.sim_v1_account_brain(yl[y], m1_map, dep, 1.0, return_accepted=True, **mkw)
                    max_conc = max(max_conc, int(yp["max_concurrent_same_sym"]))
                    is_part = int(y == 2016)
                    if y == 2016:
                        y16_net = float(yp["net_af"])
                        y16_pct = float(yp["total_gain_pct"])
                        y16_tr = int(yp["trades"])
                    else:
                        fy_acc_full.extend(yp["accepted"])
                        yn_full.append(float(yp["net_af"]))
                        yg_full.append(float(yp["total_gain_pct"]))
                        yd_pct_full.append(float(yp["max_dd_pct"]))
                        if yp["net_af"] > 0.0:
                            grn10 += 1
                        if yp["surv"]:
                            srv10 += 1
                        so10 += int(yp["stopout"])
                        sb_tot += int(yp["soft_brake_trips"])
                        hd_tot += int(yp["hard_daily_trips"])
                        ht_tot += int(yp["hard_total_trips"])
                        trip_all.extend(yp["hard_trip_dates"])

                    if slp in (0.0, 2.0):
                        yearly_rows.append(dict(
                            mode=mname, dep=dep, slip=slp, year=y, is_partial_2016=is_part,
                            trades=int(yp["trades"]), skipped=int(yp["skipped"]),
                            pf=round(float(yp["pf"]), 3), net_af=round(float(yp["net_af"]), 2),
                            gain_pct=round(float(yp["total_gain_pct"]), 2),
                            max_dd_usd=round(float(yp["max_dd_usd"]), 2),
                            max_dd_pct=round(float(yp["max_dd_pct"]), 2),
                            peak_mg_pct=round(float(yp["peak_mg_pct"]), 1),
                            avg_qty=round(float(yp["avg_qty"]), 2),
                            peak_qty=int(yp["peak_qty"]),
                            soft_brake_trips=int(yp["soft_brake_trips"]),
                            hard_daily_trips=int(yp["hard_daily_trips"]),
                            hard_total_trips=int(yp["hard_total_trips"]),
                            hard_trip_dates="|".join(yp["hard_trip_dates"]),
                            stopout=int(yp["stopout"]),
                        ))

                bi, wi = int(np.argmax(yg_full)), int(np.argmin(yg_full))
                fy_tot_pct = 100.0 * sum(yn_full) / dep
                ex26_tot_pct = 100.0 * sum(yn_full[:-1]) / dep
                c16_final = dep + float(cp16["net_af"])
                c17_final = dep + float(cp17["net_af"])
                c16_cagr = 100.0 * ((max(c16_final, 1.0) / dep) ** (1.0 / span16) - 1.0) if c16_final > 0 else -100.0
                c17_cagr = 100.0 * ((max(c17_final, 1.0) / dep) ** (1.0 / span17) - 1.0) if c17_final > 0 else -100.0

                srow = dict(
                    mode=mname, dep=dep, slip=slp,
                    tr_17_26=int(cp17["trades"]), skipped_17_26=int(cp17["skipped"]),
                    avg_qty=round(float(cp17["avg_qty"]), 2), peak_qty=int(cp17["peak_qty"]),
                    dflat_pct=round(float(cp17["dflat_pct"]), 1),
                    peak_mg_pct_c17=round(float(cp17["peak_mg_pct"]), 1),
                    pf_full=round(float(cp17["pf"]), 3), pf_h1=round(float(cp17["pf_h1"]), 3),
                    pf_h2=round(float(cp17["pf_h2"]), 3), pf_22_25=round(float(cp17["pf_22_25"]), 3),
                    y2016_tr=y16_tr, y2016_net=round(y16_net, 2), y2016_pct=round(y16_pct, 2),
                    fy_gain_pct=round(fy_tot_pct, 2), fy_avg_yr_pct=round(fy_tot_pct / 10.0, 2),
                    ex26_fy_gain_pct=round(ex26_tot_pct, 2),
                    best_yr=eng.YEARS_FULL[bi], best_pct=round(yg_full[bi], 2),
                    worst_yr=eng.YEARS_FULL[wi], worst_pct=round(yg_full[wi], 2),
                    worst_dd_pct=round(max(yd_pct_full), 2),
                    grn10=grn10, srv10=srv10, so10=so10,
                    fy_sb_trips=sb_tot, fy_hd_trips=hd_tot, fy_ht_trips=ht_tot,
                    c16_span_yrs=round(span16, 2), c16_final=round(c16_final, 2),
                    c16_gain_pct=round(float(cp16["total_gain_pct"]), 2), c16_cagr_pct=round(c16_cagr, 2),
                    c16_dd_pct=round(float(cp16["max_dd_pct"]), 2), c16_so=int(cp16["stopout"]),
                    c17_final=round(c17_final, 2), c17_gain_pct=round(float(cp17["total_gain_pct"]), 2),
                    c17_cagr_pct=round(c17_cagr, 2), c17_dd_pct=round(float(cp17["max_dd_pct"]), 2),
                    c17_so=int(cp17["stopout"]),
                    c17_sb_trips=int(cp17["soft_brake_trips"]),
                    c17_hd_trips=int(cp17["hard_daily_trips"]),
                    c17_ht_trips=int(cp17["hard_total_trips"]),
                    max_concurrent_same_sym=max_conc,
                )
                slip_rows.append(srow)
                if slp in (0.0, 2.0):
                    port_rows.append(srow)

                # Fresh-year 1,000-trial MC (full 2017-2026 & ex26 2017-2025)
                if slp in (0.0, 2.0) and mname in ("OPT1_1X_3G", "OPT2_MS25_R8_3G", "OPT2_MS25_R6_3G", "OPT2_MS25_R8_2G"):
                    for wlbl, ypool in (("full_17_26", eng.YEARS_FULL), ("ex26_17_25", eng.YEARS_FULL[:-1])):
                        mc = run_fresh_year_mc(fy_acc_full, dep, ypool, n_trials=1000, seed=42)
                        mc_rows.append(dict(mode=mname, dep=dep, slip=slp, window=wlbl, **mc))

                # Sector & Symbol breakdown + Correlation Matrix
                if dep == 15000.0 and slp in (0.0, 2.0) and mname in ("OPT1_1X_3G", "OPT2_MS25_R8_3G", "OPT2_MS25_R8_2G"):
                    acc = cp17["accepted"]
                    tot_net = sum(float(t["pnl_af"]) for t in acc)
                    by_sec: dict[str, list[dict]] = {}
                    for t in acc:
                        by_sec.setdefault(t["sector"], []).append(t)
                    pos_sec_tot = sum(max(0.0, sum(float(x["pnl_af"]) for x in ts)) for ts in by_sec.values())
                    for sec, ts in sorted(by_sec.items()):
                        sn = sum(float(x["pnl_af"]) for x in ts)
                        gp = sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] > 0)
                        gl = -sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] <= 0)
                        sector_rows.append(dict(
                            mode=mname, dep=dep, slip=slp, level="sector", name=sec,
                            trades=len(ts), net_usd=round(sn, 2), pf=round(eng._pf(gp, gl), 3),
                            share_total_pct=round(100.0 * sn / tot_net, 1) if abs(tot_net) > 1e-9 else 0.0,
                            share_pos_pct=round(100.0 * max(0.0, sn) / pos_sec_tot, 1) if pos_sec_tot > 1e-9 else 0.0,
                        ))
                    by_sym: dict[str, list[dict]] = {}
                    for t in acc:
                        by_sym.setdefault(t["label"], []).append(t)
                    for lbl_s, ts in sorted(by_sym.items()):
                        sn = sum(float(x["pnl_af"]) for x in ts)
                        gp = sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] > 0)
                        gl = -sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] <= 0)
                        sector_rows.append(dict(
                            mode=mname, dep=dep, slip=slp, level="symbol", name=lbl_s,
                            trades=len(ts), net_usd=round(sn, 2), pf=round(eng._pf(gp, gl), 3),
                            share_total_pct=round(100.0 * sn / tot_net, 1) if abs(tot_net) > 1e-9 else 0.0,
                            share_pos_pct=0.0,
                        ))
                    if (not corr_saved) and mname == "OPT2_MS25_R8_3G" and slp == 0.0:
                        dm_sym: dict[str, dict[int, float]] = {}
                        for t in acc:
                            dd_k = int(t["exit_ts"]) // 86400
                            dm_sym.setdefault(t["label"], {})
                            dm_sym[t["label"]][dd_k] = dm_sym[t["label"]].get(dd_k, 0.0) + float(t["pnl_af"])
                        cdf = pd.DataFrame(dm_sym).fillna(0.0).sort_index()
                        if not cdf.empty:
                            corr_df = cdf.corr().round(3)
                            corr_df.to_csv(RES_DIR / "v1_6block_stage2_corr.csv", lineterminator="\n")
                            corr_saved = True

    if not corr_saved:
        pd.DataFrame().to_csv(RES_DIR / "v1_6block_stage2_corr.csv", lineterminator="\n")

    # Rolling 3y -> 1y Walk-Forward (2020-2026) at $10k, $12.5k, $15k for 0t & 2t
    wf_rows: list[dict[str, Any]] = []
    for dep in DEPS:
        for mname in ("OPT1_1X_3G", "OPT2_MS25_R8_3G", "OPT2_MS25_R8_2G"):
            for slp in (0.0, 2.0):
                wf_rows.extend(run_rolling_wf(built_list, m1_map, dep, mname, MODES[mname], slp))

    df_port = pd.DataFrame(port_rows)
    df_yr = pd.DataFrame(yearly_rows)
    df_slp = pd.DataFrame(slip_rows)
    df_wf = pd.DataFrame(wf_rows)
    df_mc = pd.DataFrame(mc_rows)
    df_sec = pd.DataFrame(sector_rows)

    df_port.to_csv(RES_DIR / "v1_6block_stage2_portfolios.csv", index=False, lineterminator="\n")
    df_yr.to_csv(RES_DIR / "v1_6block_stage2_yearly.csv", index=False, lineterminator="\n")
    df_slp.to_csv(RES_DIR / "v1_6block_stage2_slippage.csv", index=False, lineterminator="\n")
    df_wf.to_csv(RES_DIR / "v1_6block_stage2_walkforward.csv", index=False, lineterminator="\n")
    df_mc.to_csv(RES_DIR / "v1_6block_stage2_montecarlo.csv", index=False, lineterminator="\n")
    df_sec.to_csv(RES_DIR / "v1_6block_stage2_sectors.csv", index=False, lineterminator="\n")

    print(f"\n=== STAGE 2 PORTFOLIO SUMMARY ($15k Primary & Key Comparisons, {time.time() - t0:.1f}s) ===")
    p_cols = ["mode", "dep", "slip", "tr_17_26", "pf_full", "pf_h1", "pf_h2", "fy_gain_pct", "grn10", "so10", "worst_yr", "worst_pct", "worst_dd_pct", "c17_final", "c17_cagr_pct", "c17_dd_pct", "fy_ht_trips", "max_concurrent_same_sym"]
    print(df_port[df_port["dep"] == 15000.0][p_cols].to_string(index=False))

    print("\n--- Slippage Ladder ($15k OPT2_MS25_R8_3G & OPT1_1X_3G) ---")
    s_cols = ["mode", "slip", "tr_17_26", "pf_full", "pf_h2", "fy_gain_pct", "grn10", "so10", "c17_final", "c17_cagr_pct", "c17_dd_pct"]
    print(df_slp[(df_slp["dep"] == 15000.0) & (df_slp["mode"].isin(["OPT1_1X_3G", "OPT2_MS25_R8_3G"]))][s_cols].to_string(index=False))

    print("\n--- Sector Breakdown ($15k OPT2_MS25_R8_3G, 0t & 2t) ---")
    print(df_sec[(df_sec["mode"] == "OPT2_MS25_R8_3G") & (df_sec["level"] == "sector")].to_string(index=False))

    print("\n--- Fresh-Year 1,000-Trial MC ($15k OPT2_MS25_R8_3G) ---")
    print(df_mc[(df_mc["dep"] == 15000.0) & (df_mc["mode"] == "OPT2_MS25_R8_3G")].to_string(index=False))
    print("\nSaved all Stage 2 CSVs under research/results/v1_6block_stage2_*.csv", flush=True)


if __name__ == "__main__":
    main()
