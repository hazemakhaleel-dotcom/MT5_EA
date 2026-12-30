#!/usr/bin/env python3
"""Phase 15B: Optimal $10,000 & $15,000 Portfolio Construction & Stress Validation.

Uses ONLY strictly H1-selected (2017-2021: tr_h1>=8, pf_h1>=1.08) (symbol, strategy) sleeves
from the affordable pool (OVN <= $2,600, excluding illiquid J7/EJY and >$3,750 margin symbols):
  - AFF_TOP4       : MGC, M6B, ZT, ZC                 (1x OVN sum = $5,145; 4 sectors)
  - AFF_TOP5       : MGC, M6B, ZT, ZC, ZS             (1x OVN sum = $7,675; top 5 by score)
  - AFF_TOP5_LOWMG : MGC, M6B, ZT, ZC, E7             (1x OVN sum = $6,300; top 5 low-margin)
  - AFF_TOP6       : MGC, M6B, ZT, ZC, ZS, E7         (1x OVN sum = $8,830; top 6 by score)
  - AFF_ULTRA_LOW  : M6B, ZT, ZC, E7, ZF              (1x OVN sum = $5,247; OVN <= $1,600 only)
  - AFF_ALL_PASS   : MGC, M6B, ZT, ZC, ZS, E7, ZF, ZN (1x OVN sum = $12,267; all 8 affordable w/ H1 pass)
  - WITH_NG_TEST   : MGC, M6B, ZT, ZC, ZS, E7, NG     (1x OVN sum = $13,267; benchmark w/ $4,437 NG)

Also tests basket-local X1_K1D (120d vol-normalized Dual XSMOM) inside each basket so there is
zero hidden dependency on excluded symbols, and tests causal MT5-portable $10k/$12.5k/$15k risk modes:
  - 1X_RAW          : Fixed 1 contract, no caps (demonstrates raw stop-out risk)
  - 1X_MG45_O4      : Fixed 1 contract, max_margin=45%, max_per_sym=1, max_open=4, sector caps
  - 1X_MG50_O5_B8   : Fixed 1 contract, max_margin=50%, max_per_sym=1, max_open=5, sector caps, DD brake 8/4%
  - 1X_MG40_O3_RK6  : Tight $10k guard: max_margin=40%, max_open=3, max_open_risk=12%, skip_sl>6%
  - MICRO_RP15_MG45 : Micro risk parity (1.5%, M6B up to 4x, others 1x), max_margin=45%, max_open=4, brake 8/4% half
  - MICRO_RP20_MG50 : Micro risk parity (2.0%, M6B up to 4x, others 1x), max_margin=50%, max_open=5, brake 8/4% half

Outputs:
  research/results/loop19b_10k_15k_portfolios.csv
  research/results/loop19b_10k_15k_yearly.csv
  research/results/loop19b_10k_15k_montecarlo.csv
  research/results/loop19b_10k_15k_walkforward.csv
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
import loop10_fresh_year_and_portfolio as l10
import loop12b_untried_opts as l12b
import loop19a_14sym_strategy_audit as l19a

YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = l10.FULL_END_TS

BASKETS: dict[str, list[str]] = {
    "AFF_TOP4":       ["GCE", "M6B", "TUA", "ZCE"],
    "AFF_TOP5":       ["GCE", "M6B", "TUA", "ZCE", "ZSE"],
    "AFF_TOP5_LOWMG": ["GCE", "M6B", "TUA", "ZCE", "EEU"],
    "AFF_TOP6":       ["GCE", "M6B", "TUA", "ZCE", "ZSE", "EEU"],
    "AFF_ULTRA_LOW":  ["M6B", "TUA", "ZCE", "EEU", "FVA"],
    "AFF_ALL_PASS":   ["GCE", "M6B", "TUA", "ZCE", "ZSE", "EEU", "FVA", "TYA"],
    "WITH_NG_TEST":   ["GCE", "M6B", "TUA", "ZCE", "ZSE", "EEU", "NGE"],
}

SECTOR_CAP_DEFAULT = {"Rates": 1, "FX": 2, "Metals": 1, "Grains": 1, "Energy": 1}
MAX_QTY_MICRO = {"M6B": 4, "GCE": 1, "TUA": 1, "FVA": 1, "TYA": 1, "EEU": 1, "ZCE": 1, "ZSE": 1, "NGE": 1}
CORE_SLEEVES = {"S1_P11_L", "S1_P11_B", "S1_M30_B", "S2_TRL", "S3_L", "S3_S", "N3_L", "N3_B", "X4_CHOP"}

RISK_MODES: dict[str, dict] = {
    "1X_RAW": dict(),
    "1X_MG45_O4": dict(
        max_margin_pct=45.0, max_per_sym=1, max_total_open=4, max_sector_map=SECTOR_CAP_DEFAULT,
    ),
    "1X_MG50_O5_B8": dict(
        max_margin_pct=50.0, max_per_sym=1, max_total_open=5, max_sector_map=SECTOR_CAP_DEFAULT,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="pause_addons",
    ),
    "1X_MG40_O3_RK6": dict(
        max_margin_pct=40.0, max_per_sym=1, max_total_open=3, max_sector_map=SECTOR_CAP_DEFAULT,
        max_open_risk_pct=12.0, skip_if_over_risk_pct=6.0,
    ),
    "1X_MG45_O4_RK6": dict(
        max_margin_pct=45.0, max_per_sym=1, max_total_open=4, max_sector_map=SECTOR_CAP_DEFAULT,
        max_open_risk_pct=14.0, skip_if_over_risk_pct=6.0,
    ),
    "1X_MG50_O4_RK8": dict(
        max_margin_pct=50.0, max_per_sym=1, max_total_open=4, max_sector_map=SECTOR_CAP_DEFAULT,
        max_open_risk_pct=16.0, skip_if_over_risk_pct=8.0,
    ),
    "MICRO_RP15_MG45": dict(
        target_risk_pct=1.5, max_qty_map=MAX_QTY_MICRO, max_margin_pct=45.0, max_per_sym=1,
        max_total_open=4, max_sector_map=SECTOR_CAP_DEFAULT,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "MICRO_RP20_MG50": dict(
        target_risk_pct=2.0, max_qty_map=MAX_QTY_MICRO, max_margin_pct=50.0, max_per_sym=1,
        max_total_open=5, max_sector_map=SECTOR_CAP_DEFAULT,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
}


def sim_portfolio_v3(
    trades: list[dict],
    m1_map: dict,
    start_bal: float,
    span_yrs: float,
    target_risk_pct: float = 0.0,
    max_qty_map: dict | None = None,
    skip_if_over_risk_pct: float = 0.0,
    max_margin_pct: float = 0.0,
    max_per_sym: int = 0,
    max_sector_map: dict | None = None,
    max_total_open: int = 0,
    max_open_risk_pct: float = 0.0,
    dd_brake_pct: float = 0.0,
    dd_resume_pct: float = 0.0,
    brake_mode: str = "pause_addons",
    return_accepted: bool = False,
) -> dict:
    """Same causal portfolio engine as l12b.sim_portfolio_v2, plus skip_if_over_risk_pct works in 1x mode."""
    if not trades:
        r = l10.sim_shared_portfolio([], m1_map, start_bal, span_yrs)
        r["skipped"] = 0
        r["avg_qty"] = 0.0
        if return_accepted:
            r["accepted"] = []
        return r

    no_filter = (
        target_risk_pct <= 0.0 and max_margin_pct <= 0.0 and max_per_sym <= 0
        and not max_sector_map and max_total_open <= 0 and max_open_risk_pct <= 0.0
        and dd_brake_pct <= 0.0 and skip_if_over_risk_pct <= 0.0
    )
    if no_filter:
        r = l10.sim_shared_portfolio(trades, m1_map, start_bal, span_yrs)
        r["skipped"] = 0
        r["avg_qty"] = 1.0
        if return_accepted:
            r["accepted"] = list(trades)
        return r

    mq_map = max_qty_map if max_qty_map is not None else l12b.DEFAULT_MAX_QTY
    ordered = sorted(trades, key=lambda t: (t["entry_ts"], t["exit_ts"], t["strat"], t["symbol"]))

    active: list[dict] = []
    accepted: list[dict] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    brake_on = False
    skipped = 0
    qty_sum = 0

    for t in ordered:
        ets = t["entry_ts"]
        still = []
        for a in active:
            if a["exit_ts"] <= ets:
                realized_eq += a["pnl_scaled"]
                if realized_eq > peak_eq:
                    peak_eq = realized_eq
            else:
                still.append(a)
        active = still

        cur_dd_pct = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
        if dd_brake_pct > 0.0:
            if not brake_on and cur_dd_pct >= dd_brake_pct:
                brake_on = True
            elif brake_on and cur_dd_pct <= dd_resume_pct:
                brake_on = False

        if brake_on and brake_mode == "pause_addons" and t["strat"] not in CORE_SLEEVES:
            skipped += 1
            continue
        if brake_on and brake_mode == "skip_all":
            skipped += 1
            continue

        sym = t["symbol"]
        sec = mp.CAND13_SPECS[sym][5]
        if max_total_open > 0 and len(active) >= max_total_open:
            skipped += 1
            continue
        if max_per_sym > 0 and sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            skipped += 1
            continue
        if max_sector_map and sec in max_sector_map:
            if sum(1 for a in active if a["sector"] == sec) >= max_sector_map[sec]:
                skipped += 1
                continue

        risk_1 = abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"] + t["rt_fee"]
        mg_1 = t["margin_eff"]
        used_mg = sum(a["mg_scaled"] for a in active)
        open_risk = sum(a["risk_scaled"] for a in active)

        if skip_if_over_risk_pct > 0.0 and risk_1 > realized_eq * (skip_if_over_risk_pct / 100.0):
            skipped += 1
            continue

        if target_risk_pct > 0.0:
            eff_rp = target_risk_pct * (0.5 if (brake_on and brake_mode == "half_qty") else 1.0)
            budget = realized_eq * (eff_rp / 100.0)
            raw_q = int(np.floor(budget / max(risk_1, 1e-9)))
            qty = 1 if raw_q < 1 else min(mq_map.get(sym, 1), raw_q)
        else:
            qty = 1

        if max_margin_pct > 0.0 and mg_1 > 0.0:
            max_q_mg = int(np.floor(max(0.0, realized_eq * (max_margin_pct / 100.0) - used_mg) / mg_1))
            qty = min(qty, max_q_mg)
            if qty < 1:
                skipped += 1
                continue

        if max_open_risk_pct > 0.0 and risk_1 > 0.0:
            max_q_rk = int(np.floor(max(0.0, realized_eq * (max_open_risk_pct / 100.0) - open_risk) / risk_1))
            qty = min(qty, max_q_rk)
            if qty < 1:
                skipped += 1
                continue

        tc = dict(t)
        tc["pnl_af"] = t["pnl_af"] * qty
        tc["rt_fee"] = t["rt_fee"] * qty
        tc["dpp_eff"] = t["dpp_eff"] * qty
        tc["margin_eff"] = t["margin_eff"] * qty
        accepted.append(tc)
        active.append({
            "exit_ts": t["exit_ts"], "symbol": sym, "sector": sec,
            "pnl_scaled": tc["pnl_af"], "mg_scaled": tc["margin_eff"], "risk_scaled": risk_1 * qty,
        })
        qty_sum += qty

    r = l10.sim_shared_portfolio(accepted, m1_map, start_bal, span_yrs)
    r["skipped"] = skipped
    r["avg_qty"] = (qty_sum / len(accepted)) if accepted else 0.0
    if return_accepted:
        r["accepted"] = accepted
    return r


def gather_pair_logs(
    sname: str, prep: dict, m1: dict, sym: str, cfg: dict, slip_ticks: float = 0.0,
) -> tuple[list[dict], dict[int, list[dict]]]:
    user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[sym]
    rc = l19a.sim_cand13_one(prep, m1, sym, cfg, FULL_START, FULL_END, slip_ticks=slip_ticks, return_trades=True)
    cl = []
    for t in rc["trades_log"]:
        tc = dict(t)
        tc.update(symbol=sym, live_symbol=live_sym, user_label=user_lbl, strat=sname,
                  margin_eff=rc["margin_eff"], dpp_eff=rc["dpp_eff"], rt_fee=fee, sector=sector)
        cl.append(tc)
    yl: dict[int, list[dict]] = {}
    for y in YEARS:
        ry = l19a.sim_cand13_one(prep, m1, sym, cfg, *Y_BOUNDS[y], slip_ticks=slip_ticks, return_trades=True)
        yt = []
        for t in ry["trades_log"]:
            tc = dict(t)
            tc.update(symbol=sym, live_symbol=live_sym, user_label=user_lbl, strat=sname,
                      margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee, sector=sector)
            yt.append(tc)
        yl[y] = yt
    return cl, yl


def select_h1_pairs_for_basket(
    bname: str, syms: list[str], preps: dict, x1_preps: dict, m1_map: dict,
    min_h1_tr: int = 8, min_h1_pf: float = 1.08,
) -> list[tuple[str, str, str, dict, dict]]:
    """Strictly H1-only selection: pick H1-best passing variant per (symbol, family)."""
    cat_map = {sn: (pkey, fam, cfg) for sn, pkey, fam, cfg in l19a.STRAT_CATALOG}
    picked: list[tuple[str, str, str, dict, dict]] = []
    for s in syms:
        fam_best: dict[str, tuple[float, str, dict, dict]] = {}
        for sn, pkey, fam, cfg in l19a.STRAT_CATALOG:
            r = l19a.sim_cand13_one(preps[pkey][s], m1_map[s], s, cfg, FULL_START, H2_START, slip_ticks=0.0)
            if r["tr_h1"] >= min_h1_tr and r["pf_h1"] >= min_h1_pf:
                if fam not in fam_best or r["pf_h1"] > fam_best[fam][0]:
                    fam_best[fam] = (r["pf_h1"], sn, preps[pkey][s], cfg)
        # Basket-local X1_K1D
        xr = l19a.sim_cand13_one(x1_preps[s], m1_map[s], s, l19a.X1_CFG, FULL_START, H2_START, slip_ticks=0.0)
        if xr["tr_h1"] >= min_h1_tr and xr["pf_h1"] >= min_h1_pf:
            fam_best["X1"] = (xr["pf_h1"], f"X1_K1D_{bname}", x1_preps[s], l19a.X1_CFG)
        for fam, (pf1, sn, prep_s, cfg) in sorted(fam_best.items()):
            picked.append((s, sn, fam, prep_s, cfg))
    return picked


def eval_portfolio(
    label: str, bname: str, mode_name: str, dep: float, slip: float,
    c_logs: list[dict], y_logs: dict[int, list[dict]], m1_map: dict, mode_kw: dict,
) -> tuple[dict, list[dict]]:
    cp = sim_portfolio_v3(c_logs, m1_map, dep, 9.98, **mode_kw)
    yn, yg, yddu, yddp = [], [], [], []
    grn = srv = so_cnt = skips = 0
    yrows = []
    for y in YEARS:
        yp = sim_portfolio_v3(y_logs[y], m1_map, dep, 1.0, **mode_kw)
        yn.append(yp["net_af"])
        yg.append(yp["total_gain_pct"])
        yddu.append(yp["max_dd_usd"])
        yddp.append(yp["max_dd_pct"])
        skips += yp["skipped"]
        if yp["net_af"] > 0:
            grn += 1
        if yp["surv"]:
            srv += 1
        so_cnt += yp["stopout"]
        yrows.append({
            "portfolio": label, "basket": bname, "mode": mode_name, "dep": dep, "slip": slip,
            "year": y, "trades": yp["trades"], "skipped": yp["skipped"], "pf": yp["pf"],
            "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
            "peak_mg_pct": yp["peak_mg_pct"], "stopout": yp["stopout"],
        })
    bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
    du, dp = int(np.argmax(yddu)), int(np.argmax(yddp))
    fy_tot = 100.0 * sum(yn) / dep
    ex26_tot = 100.0 * sum(yn[:-1]) / dep
    rec = {
        "label": label, "basket": bname, "mode": mode_name, "dep": dep, "slip": slip,
        "tr": cp["trades"], "skipped": skips, "avg_qty": cp["avg_qty"],
        "pf_full": cp["pf"], "pf_h1": cp["pf_h1"], "pf_h2": cp["pf_h2"], "pf_22_25": cp["pf_22_25"],
        "fy_gain": fy_tot, "fy_avg": fy_tot / 9.98, "ex26_fy_gain": ex26_tot,
        "bst_pct": yg[bi], "bst_yr": YEARS[bi], "wst_pct": yg[wi], "wst_yr": YEARS[wi],
        "dd_usd": yddu[du], "dd_usd_yr": YEARS[du], "dd_pct": yddp[dp], "dd_pct_yr": YEARS[dp],
        "grn": grn, "srv": srv, "so": so_cnt,
        "c_gain": cp["total_gain_pct"], "c_dd_pct": cp["max_dd_pct"], "c_so": cp["stopout"],
        "ret_dd": (fy_tot / 9.98) / max(yddp[dp], 0.1),
    }
    return rec, yrows


def run_mc_bootstrap(
    accepted_trades: list[dict], dep: float, label: str, n_trials: int = 1000, seed: int = 42,
    exclude_2026: bool = False,
) -> dict:
    """1,000-trial disjoint weekly block-bootstrap Monte Carlo on accepted trades (exact M1-free closed-eq + margin proxy)."""
    rng = np.random.default_rng(seed)
    tr = [t for t in accepted_trades if (not exclude_2026 or t["entry_ts"] < Y26_START)]
    if not tr:
        return dict(label=label, ex26=int(exclude_2026), dep=dep, p5=0.0, p50=0.0, p95=0.0, p95_dd=0.0, p_neg=1.0, p_so=0.0)
    # Bin trades into ISO weekly blocks across 2017-2026 (or 2017-2025)
    t_wk = pd.to_datetime([t["exit_ts"] for t in tr], unit="s", utc=True).strftime("%G-%V")
    wk_pnl: dict[str, list[tuple[float, float]]] = {}
    max_yr = 2025 if exclude_2026 else 2026
    all_wks = pd.date_range("2017-01-02", f"{max_yr}-12-28", freq="7D", tz="UTC").strftime("%G-%V").unique().tolist()
    for wk in all_wks:
        wk_pnl[wk] = []
    for t, wk in zip(tr, t_wk):
        if wk in wk_pnl:
            wk_pnl[wk].append((t["pnl_af"], t["margin_eff"]))
    wk_arr_pnl = np.array([sum(p for p, _ in wk_pnl[w]) for w in all_wks], dtype=np.float64)
    wk_arr_mg = np.array([max((m for _, m in wk_pnl[w]), default=0.0) for w in all_wks], dtype=np.float64)
    n_w = len(all_wks)
    gains = np.empty(n_trials, dtype=np.float64)
    dds = np.empty(n_trials, dtype=np.float64)
    sos = 0
    for i in range(n_trials):
        idx = rng.integers(0, n_w, size=52)
        eq = dep
        peak = dep
        mdd = 0.0
        hit_so = False
        for k in idx:
            eq += wk_arr_pnl[k]
            if eq > peak:
                peak = eq
            dd = 100.0 * (peak - eq) / max(peak, 1e-9)
            if dd > mdd:
                mdd = dd
            if eq <= 0.0 or (wk_arr_mg[k] > 0.0 and eq < wk_arr_mg[k]):
                hit_so = True
        gains[i] = 100.0 * (eq - dep) / dep
        dds[i] = mdd
        if hit_so:
            sos += 1
    return {
        "label": label, "ex26": int(exclude_2026), "dep": dep,
        "p5": float(np.percentile(gains, 5)),
        "p50": float(np.percentile(gains, 50)),
        "p95": float(np.percentile(gains, 95)),
        "p95_dd": float(np.percentile(dds, 95)),
        "p_neg": float(np.mean(gains <= 0.0)),
        "p_so": float(sos / n_trials),
    }


def run_rolling_wf(
    bname: str, syms: list[str], preps: dict, x1_preps: dict, m1_map: dict,
    dep: float, mode_name: str, mode_kw: dict, slip: float = 0.0,
) -> list[dict]:
    """Strict causal rolling 3y->1y walk-forward (train 3y -> test next unseen year, 2020-2026)."""
    rows = []
    for test_yr in range(2020, 2027):
        tr_s = Y_BOUNDS[test_yr - 3][0]
        tr_e = Y_BOUNDS[test_yr][0]
        te_s, te_e = Y_BOUNDS[test_yr]
        # Select strictly on [tr_s, tr_e)
        cl_te: list[dict] = []
        n_sel = 0
        for s in syms:
            fam_best: dict[str, tuple[float, str, dict, dict]] = {}
            for sn, pkey, fam, cfg in l19a.STRAT_CATALOG:
                r = l19a.sim_cand13_one(preps[pkey][s], m1_map[s], s, cfg, tr_s, tr_e, slip_ticks=slip)
                if r["trades"] >= 5 and r["pf_full"] >= 1.08:
                    if fam not in fam_best or r["pf_full"] > fam_best[fam][0]:
                        fam_best[fam] = (r["pf_full"], sn, preps[pkey][s], cfg)
            xr = l19a.sim_cand13_one(x1_preps[s], m1_map[s], s, l19a.X1_CFG, tr_s, tr_e, slip_ticks=slip)
            if xr["trades"] >= 5 and xr["pf_full"] >= 1.08:
                fam_best["X1"] = (xr["pf_full"], f"X1_K1D_{bname}", x1_preps[s], l19a.X1_CFG)
            user_lbl, live_sym, _, _, fee, sector = mp.CAND13_SPECS[s]
            for fam, (_, sn, p_s, cfg) in fam_best.items():
                n_sel += 1
                rt = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, te_s, te_e, slip_ticks=slip, return_trades=True)
                for t in rt["trades_log"]:
                    tc = dict(t)
                    tc.update(symbol=s, live_symbol=live_sym, user_label=user_lbl, strat=sn,
                              margin_eff=rt["margin_eff"], dpp_eff=rt["dpp_eff"], rt_fee=fee, sector=sector)
                    cl_te.append(tc)
        yp = sim_portfolio_v3(cl_te, m1_map, dep, 1.0, **mode_kw)
        rows.append({
            "basket": bname, "mode": mode_name, "dep": dep, "slip": slip,
            "test_yr": test_yr, "n_sel_sleeves": n_sel, "trades": yp["trades"],
            "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_pct": yp["max_dd_pct"], "stopout": yp["stopout"], "surv": yp["surv"],
        })
    return rows


def main():
    t0 = time.time()
    use_roots = sorted({s for bl in BASKETS.values() for s in bl})
    print(f"Loading frames & M1 caches for {len(use_roots)} basket symbols: {use_roots}", flush=True)
    F = l19a.build_frames_ext(use_roots)
    m1_map = {s: mp.load_m1(s) for s in use_roots}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = l19a.build_all_strategy_preps(F, gmeta, use_roots)
    x1_by_basket = {b: l19a.build_xsmom_preps(F, gmeta, syms, lb=120, k_top=1, dual=True) for b, syms in BASKETS.items()}
    print(f"Ready in {time.time() - t0:.1f}s", flush=True)

    # 1. Strictly H1-selected sleeves per basket (print & gather 0t/1t/2t/3t trade logs)
    print("\n=== 1. STRICTLY H1-SELECTED SLEEVES PER BASKET (2017-2021: tr>=8, pf>=1.08) ===")
    basket_picked = {}
    basket_logs: dict[tuple[str, float], tuple[list[dict], dict[int, list[dict]]]] = {}
    for bname, syms in BASKETS.items():
        picked = select_h1_pairs_for_basket(bname, syms, preps, x1_by_basket[bname], m1_map)
        basket_picked[bname] = picked
        ovn_sum = sum(mp.CAND13_SPECS[s][3] for s in syms)
        desc = ", ".join(f"{mp.CAND13_SPECS[s][0]}:{sn}" for s, sn, _, _, _ in picked)
        print(f"  {bname:<15} (n_sym={len(syms)}, OVN_sum=${ovn_sum:>6,.0f}, sleeves={len(picked):>2}): {desc}")
        for slip in [0.0, 2.0]:
            cl, yl = [], {y: [] for y in YEARS}
            for s, sn, fam, p_s, cfg in picked:
                sc, sy = gather_pair_logs(sn, p_s, m1_map[s], s, cfg, slip_ticks=slip)
                cl.extend(sc)
                for y in YEARS:
                    yl[y].extend(sy[y])
            basket_logs[(bname, slip)] = (cl, yl)

    # 2. Full Basket x Risk-Mode x Deposit ($10k, $12.5k, $15k) Sweep at 0t & 2t slip
    all_rows, all_yrows = [], []
    DEPS = [10000.0, 12500.0, 15000.0]
    print("\n=== 2. PORTFOLIO SWEEP ACROSS $10k / $12.5k / $15k (0t & 2t SLIPPAGE) ===")
    for bname in BASKETS:
        c0, y0 = basket_logs[(bname, 0.0)]
        c2, y2 = basket_logs[(bname, 2.0)]
        print(f"\n--- {bname} ({len(basket_picked[bname])} H1-selected sleeves) ---")
        for mname, mkw in RISK_MODES.items():
            for dep in DEPS:
                lbl0 = f"{bname}_{mname}_{int(dep//1000)}k_0t"
                r0, yr0 = eval_portfolio(lbl0, bname, mname, dep, 0.0, c0, y0, m1_map, mkw)
                r2, yr2 = eval_portfolio(lbl0.replace("_0t", "_2t"), bname, mname, dep, 2.0, c2, y2, m1_map, mkw)
                all_rows.extend([r0, r2])
                all_yrows.extend(yr0 + yr2)
                if dep in (10000.0, 15000.0):
                    print(
                        f"  {mname:<16} ${int(dep):>6,} | 0t: PF={r0['pf_full']:.2f}({r0['pf_h1']:.2f}/{r0['pf_h2']:.2f}) "
                        f"FY={r0['fy_gain']:+6.1f}% Wst={r0['wst_pct']:+5.1f}% DD={r0['dd_pct']:4.1f}% G={r0['grn']:>2}/10 SO={r0['so']} sk={r0['skipped']:>3} "
                        f"| 2t: PF={r2['pf_full']:.2f} FY={r2['fy_gain']:+6.1f}% Wst={r2['wst_pct']:+5.1f}% DD={r2['dd_pct']:4.1f}% G={r2['grn']:>2}/10 SO={r2['so']}"
                    )

    pdf = pd.DataFrame(all_rows)
    ydf = pd.DataFrame(all_yrows)

    # 3. Auto-pick Top SO=0 Champions for $10k and $15k (ranked by 2t grn, 2t PF, ret_dd, ex-WITH_NG_TEST)
    def pick_champ(dep_val: float, top_n: int = 2) -> list[dict]:
        cand = pdf[(pdf["dep"] == dep_val) & (pdf["slip"] == 2.0) & (pdf["so"] == 0) & (pdf["basket"] != "WITH_NG_TEST")].copy()
        if cand.empty:
            cand = pdf[(pdf["dep"] == dep_val) & (pdf["slip"] == 2.0) & (pdf["basket"] != "WITH_NG_TEST")].copy()
        # Require 0t SO=0 too
        ok0 = set(pdf[(pdf["dep"] == dep_val) & (pdf["slip"] == 0.0) & (pdf["so"] == 0)]["basket"] + "|" +
                  pdf[(pdf["dep"] == dep_val) & (pdf["slip"] == 0.0) & (pdf["so"] == 0)]["mode"])
        cand["key"] = cand["basket"] + "|" + cand["mode"]
        cand = cand[cand["key"].isin(ok0)] if not cand[cand["key"].isin(ok0)].empty else cand
        cand = cand.sort_values(["grn", "wst_pct", "pf_h2", "fy_gain"], ascending=[False, False, False, False])
        return cand.head(top_n).to_dict("records")

    ch10 = pick_champ(10000.0, top_n=3)
    ch15 = pick_champ(15000.0, top_n=3)
    print("\n=== 3. TOP SO=0 CHAMPIONS AT $10k AND $15k (2t SLIPPAGE RANKED) ===")
    for tag, clist in [("$10,000", ch10), ("$15,000", ch15)]:
        print(f"  {tag}:")
        for c in clist:
            print(f"    {c['basket']:<15} {c['mode']:<16} | 2t PF={c['pf_full']:.2f}({c['pf_h1']:.2f}/{c['pf_h2']:.2f}) FY={c['fy_gain']:+6.1f}% Wst={c['wst_pct']:+5.1f}% DD={c['dd_pct']:4.1f}% G={int(c['grn'])}/10 SO={int(c['so'])}")

    # 4. Full 0t/1t/2t/3t Slippage Ladder + WF + 1,000-trial MC on 1X_MG50_O5_B8 champions + top auto-picked refs
    stress_targets = [
        ("AFF_TOP4",       "1X_MG50_O5_B8", 10000.0),
        ("AFF_TOP4",       "1X_MG50_O5_B8", 15000.0),
        ("AFF_TOP5_LOWMG", "1X_MG50_O5_B8", 12500.0),
        ("AFF_TOP5_LOWMG", "1X_MG50_O5_B8", 15000.0),
    ]
    seen = set(stress_targets)
    for c in ch10[:2] + ch15[:2]:
        k = (c["basket"], c["mode"], float(c["dep"]))
        if k not in seen:
            seen.add(k)
            stress_targets.append(k)

    # Also ensure slippage ladder 1t & 3t logs exist for those baskets
    needed_baskets = sorted({b for b, _, _ in stress_targets})
    for bname in needed_baskets:
        for slip in [1.0, 3.0]:
            if (bname, slip) not in basket_logs:
                cl, yl = [], {y: [] for y in YEARS}
                for s, sn, fam, p_s, cfg in basket_picked[bname]:
                    sc, sy = gather_pair_logs(sn, p_s, m1_map[s], s, cfg, slip_ticks=slip)
                    cl.extend(sc)
                    for y in YEARS:
                        yl[y].extend(sy[y])
                basket_logs[(bname, slip)] = (cl, yl)

    print("\n=== 4. SLIPPAGE LADDER (0t/1t/2t/3t) + YEARLY BREAKDOWN FOR CHAMPIONS ===")
    mc_rows, wf_rows = [], []
    for bname, mname, dep in stress_targets:
        mkw = RISK_MODES[mname]
        dep_tag = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
        print(f"\n  *** {bname} | {mname} | ${int(dep):,} ***")
        for slip in [0.0, 1.0, 2.0, 3.0]:
            ct, yt = basket_logs[(bname, slip)]
            lbl = f"{bname}_{mname}_{dep_tag}_{int(slip)}t"
            rec, yr = eval_portfolio(lbl, bname, mname, dep, slip, ct, yt, m1_map, mkw)
            if slip in (1.0, 3.0):
                all_rows.append(rec)
                all_yrows.extend(yr)
            ystr = " ".join(f"{x['year']%100:02d}:{x['gain_pct']:+4.0f}%" for x in yr)
            print(f"    {int(slip)}t: PF={rec['pf_full']:.2f}({rec['pf_h1']:.2f}/{rec['pf_h2']:.2f}) FY={rec['fy_gain']:+6.1f}%({rec['fy_avg']:+5.1f}%/y) ex26={rec['ex26_fy_gain']:+6.1f}% B/W={rec['bst_pct']:+4.0f}/{rec['wst_pct']:+4.0f}% DD=${rec['dd_usd']:>5,.0f}/{rec['dd_pct']:4.1f}% G={rec['grn']:>2}/10 SO={rec['so']}")
            if slip in (0.0, 2.0):
                print(f"        YRS: {ystr}")

        # 1,000-trial MC (0t & 2t, full & ex-2026)
        for slip in [0.0, 2.0]:
            ct, _ = basket_logs[(bname, slip)]
            cp_acc = sim_portfolio_v3(ct, m1_map, dep, 9.98, return_accepted=True, **mkw)
            lbl = f"{bname}_{mname}_{dep_tag}_{int(slip)}t"
            for ex26 in [False, True]:
                mr = run_mc_bootstrap(cp_acc["accepted"], dep, lbl, n_trials=1000, seed=42, exclude_2026=ex26)
                mc_rows.append(mr)
                print(f"    MC {int(slip)}t {'ex26' if ex26 else 'full'}: P5/P50/P95={mr['p5']:+5.1f}/{mr['p50']:+5.1f}/{mr['p95']:+5.1f}% P95DD={mr['p95_dd']:4.1f}% P(neg)={100*mr['p_neg']:4.1f}% P(SO)={100*mr['p_so']:4.1f}%")

        # Rolling 3y->1y Causal Walk-Forward (0t & 2t)
        for slip in [0.0, 2.0]:
            wfr = run_rolling_wf(bname, BASKETS[bname], preps, x1_by_basket[bname], m1_map, dep, mname, mkw, slip=slip)
            wf_rows.extend(wfr)
            wg = sum(1 for x in wfr if x["net_af"] > 0)
            ws = sum(1 for x in wfr if x["surv"])
            wtot = sum(x["gain_pct"] for x in wfr)
            ws_str = " ".join(f"{x['test_yr']%100:02d}:{x['gain_pct']:+4.0f}%" for x in wfr)
            print(f"    WF {int(slip)}t (2020-26): tot={wtot:+6.1f}% G={wg}/7 S={ws}/7 | {ws_str}")

    # Save all CSVs & mirror to SCRATCH
    for fn, df_out in [
        ("loop19b_10k_15k_portfolios.csv", pd.DataFrame(all_rows)),
        ("loop19b_10k_15k_yearly.csv", pd.DataFrame(all_yrows)),
        ("loop19b_10k_15k_montecarlo.csv", pd.DataFrame(mc_rows)),
        ("loop19b_10k_15k_walkforward.csv", pd.DataFrame(wf_rows)),
    ]:
        df_out.to_csv(RES_DIR / fn, index=False)
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)

    print(f"\nPhase 15B complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
