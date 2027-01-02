#!/usr/bin/env python3
"""Phase 17C: Unified Day-Margin + OVN Portfolio, Dynamic Risk-Parity & True 10y Compounding.

Combines strictly H1-causal consistency-ranked survivors (zero H2 peeking) from:
  - Phase 17A (loop21a: M15 daily-flat alphas)
  - Phase 17B (loop21b: Cross-Asset, PVT Composite, H1-trained Ridge ML, & daily-flat breakouts)
  - Phase 16  (loop20a: OVN swing MGC + ZT:R1_TOM_LS_FULL + ZT:X4 + E7:S3_L)

Broker-Faithful Margin Enforcement (sim_portfolio_v5):
  - Programmatically inspects ACTUAL M1 fill timestamps (entry_ts, exit_ts) of EVERY trade.
  - ONLY trades closing same UTC day BEFORE cutoff (18:15 Grains, 20:45 Globex) get AMP_DAY_MARGIN.
  - Any trade crossing daily close AUTOMATICALLY pays full AMP_OVN_MARGIN.
  - Enforces AMP's live 2x day-margin step-up when realized_eq > $100,000!
  - Scales contracts dynamically via risk-parity (1.5%-3.0% equity risk, liquidity caps 25 micro / 10 full).

Reports BOTH:
  - 10 independent fresh-deposit calendar years (2017-2026) at $10k / $12.5k / $15k
  - True 10-year continuous compounded growth ($10k/$12.5k/$15k -> final $) vs S&P500 / Nasdaq100

Outputs (under research/results/):
  loop21c_portfolios.csv
  loop21c_yearly.csv
  loop21c_slippage_ladder.csv
  loop21c_walkforward.csv
  loop21c_montecarlo.csv
  loop21c_corr_matrix.csv
  loop21c_champion_sleeves_yearly.csv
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
SCRATCH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "a28681e4-da42-466d-b9ea-e84fa297e804/scratch"
)
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop10_fresh_year_and_portfolio as l10
import loop19a_14sym_strategy_audit as l19a
import loop19b_10k_15k_portfolio as l19b
import loop20a_rates_fx_and_tight_h1 as l20a
import loop20c_consistency_10of10 as l20c
import loop21a_intraday_m15_alphas as l21a
import loop21b_cross_asset_and_pvt_ml as l21b

INTRA12 = l21a.INTRA12
GRAINS = l21a.GRAINS
AMP_DAY_MARGIN = l21a.AMP_DAY_MARGIN
AMP_OVN_MARGIN = l21a.AMP_OVN_MARGIN
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
SYM_MIN_START = l21a.SYM_MIN_START
DEPS = [10000.0, 12500.0, 15000.0]

MAX_QTY_LIQ: dict[str, int] = {
    "M6B": 25, "GCE": 25, "TUA": 10, "FVA": 10, "TYA": 10,
    "EEU": 10, "ZCE": 10, "ZSE": 10, "SIE": 10, "PLE": 10, "CLE": 10, "NGE": 10,
}
SECTOR_CAP_V5 = {"Metals": 3, "Rates": 2, "FX": 2, "Grains": 2, "Energy": 2}
CORE_FAMS_V5 = {"S1", "S2", "S3_L", "S3_S", "N3", "W1", "X4", "R1_TOM", "P1_PVT", "S1_DF", "N3_DF", "W1_DF", "I3_SQUEEZE"}

RISK_MODES: dict[str, dict] = {
    "RP15_MG50": dict(
        target_risk_pct=1.5, max_margin_pct=50.0, max_open_risk_pct=12.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "RP20_MG55": dict(
        target_risk_pct=2.0, max_margin_pct=55.0, max_open_risk_pct=14.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "RP25_MG55": dict(
        target_risk_pct=2.5, max_margin_pct=55.0, max_open_risk_pct=16.0,
        dd_brake_pct=10.0, dd_resume_pct=5.0, brake_mode="half_qty",
    ),
    "RP30_MG60": dict(
        target_risk_pct=3.0, max_margin_pct=60.0, max_open_risk_pct=18.0,
        dd_brake_pct=10.0, dd_resume_pct=5.0, brake_mode="half_qty",
    ),
    "RP20_NOBRK": dict(
        target_risk_pct=2.0, max_margin_pct=55.0, max_open_risk_pct=14.0,
    ),
}


def _is_trade_daily_flat(t: dict) -> bool:
    sym = t["symbol"]
    ets, xts = int(t["entry_ts"]), int(t["exit_ts"])
    if ets // 86400 != xts // 86400:
        return False
    xhm = ((xts % 86400) // 3600) * 100 + ((xts % 3600) // 60)
    cut_hm = 1815 if sym in GRAINS else 2045
    return xhm <= cut_hm


def sim_portfolio_v5(
    trades: list[dict],
    m1_map: dict,
    start_bal: float,
    span_yrs: float,
    target_risk_pct: float = 2.0,
    max_margin_pct: float = 55.0,
    max_open_risk_pct: float = 14.0,
    max_per_sym: int = 2,
    max_total_open: int = 8,
    max_sector_map: dict | None = None,
    dd_brake_pct: float = 0.0,
    dd_resume_pct: float = 0.0,
    brake_mode: str = "half_qty",
    return_accepted: bool = False,
) -> dict:
    """Broker-faithful mixed day-margin/OVN-margin dynamic risk-parity portfolio simulator."""
    if not trades:
        r = l10.sim_shared_portfolio([], m1_map, start_bal, span_yrs)
        r.update(skipped=0, avg_qty=0.0, peak_qty=0, dflat_share_pct=0.0)
        if return_accepted:
            r["accepted"] = []
        return r

    sec_map = SECTOR_CAP_V5 if max_sector_map is None else max_sector_map
    ordered = sorted(trades, key=lambda x: (x["entry_ts"], x["exit_ts"], x["strat"], x["symbol"]))

    active: list[dict] = []
    accepted: list[dict] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    brake_on = False
    skipped = 0
    qty_sum = 0
    peak_qty = 0
    dflat_cnt = 0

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

        if brake_on and brake_mode == "pause_addons" and t.get("family", "") not in CORE_FAMS_V5:
            skipped += 1
            continue

        if max_total_open > 0 and len(active) >= max_total_open:
            skipped += 1
            continue
        sym = t["symbol"]
        sec = mp.CAND13_SPECS[sym][5]
        if max_per_sym > 0 and sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            skipped += 1
            continue
        if sec_map and sec in sec_map and sum(1 for a in active if a["sector"] == sec) >= sec_map[sec]:
            skipped += 1
            continue

        # Broker-faithful margin: strictly verify actual M1 timestamps + AMP 2x step-up >$100k eq!
        is_df = _is_trade_daily_flat(t)
        mg_1 = AMP_DAY_MARGIN[sym] if is_df else AMP_OVN_MARGIN[sym]
        if is_df and realized_eq > 100000.0:
            mg_1 *= 2.0

        risk_1 = abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"] + t["rt_fee"]
        used_mg = sum(a["mg_scaled"] for a in active)
        open_risk = sum(a["risk_scaled"] for a in active)

        eff_rp = target_risk_pct * (0.5 if (brake_on and brake_mode == "half_qty") else 1.0)
        budget = realized_eq * (eff_rp / 100.0)
        raw_q = int(np.floor(budget / max(risk_1, 1e-9)))
        qty = 1 if raw_q < 1 else min(MAX_QTY_LIQ.get(sym, 10), raw_q)

        # Skip single contract if even 1 contract violates margin or open-risk caps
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
        tc["margin_eff"] = mg_1 * qty
        tc["qty"] = qty
        tc["is_dflat"] = int(is_df)
        accepted.append(tc)
        active.append({
            "exit_ts": t["exit_ts"], "symbol": sym, "sector": sec,
            "pnl_scaled": tc["pnl_af"], "mg_scaled": tc["margin_eff"], "risk_scaled": risk_1 * qty,
        })
        qty_sum += qty
        if qty > peak_qty:
            peak_qty = qty
        if is_df:
            dflat_cnt += 1

    r = l10.sim_shared_portfolio(accepted, m1_map, start_bal, span_yrs)
    r["skipped"] = skipped
    r["avg_qty"] = (qty_sum / len(accepted)) if accepted else 0.0
    r["peak_qty"] = peak_qty
    r["dflat_share_pct"] = (100.0 * dflat_cnt / len(accepted)) if accepted else 0.0
    if return_accepted:
        r["accepted"] = accepted
    return r


def gather_item_logs(item: dict, preps_all: dict, m1_map: dict, slip: float) -> tuple[list[dict], dict[int, list[dict]]]:
    src, s, sn, fam = item["source"], item["root"], item["strat"], item["family"]
    prep, cfg = preps_all[(src, sn)][s], item["cfg"]
    user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]

    def _run_one(a: int, b: int) -> list[dict]:
        eff_a = max(a, SYM_MIN_START.get(s, FULL_START))
        if eff_a >= b:
            return []
        c2 = dict(cfg)
        if c2.pop("fri_flat", False):
            c2["fri_flatten_hm"] = int(prep.get("cut_hm", 2015))
        sb = max(5.0 * (AMP_DAY_MARGIN[s] if src in ("P17A_M15",) or prep.get("is_dflat", 0) else ovn_mg), 10000.0)
        res = l19a.sim_cand13_one(prep, m1_map[s], s, c2, eff_a, b, slip_ticks=slip, return_trades=True, start_bal_override=sb)
        out = []
        for t in res["trades_log"]:
            tc = dict(t)
            tc.update(symbol=s, live_symbol=live_sym, user_label=user_lbl, strat=sn, family=fam,
                      margin_eff=ovn_mg, dpp_eff=res["dpp_eff"], rt_fee=fee, sector=sector, pair_key="")
            out.append(tc)
        return out

    return _run_one(FULL_START, FULL_END), {y: _run_one(*Y_BOUNDS[y]) for y in YEARS}


def eval_mix_mode_dep(
    label: str, mname_mix: str, rmode: str, dep: float, slip: float,
    c_logs: list[dict], y_logs: dict[int, list[dict]], m1_map: dict, mode_kw: dict,
) -> tuple[dict, list[dict]]:
    cp = sim_portfolio_v5(c_logs, m1_map, dep, 9.98, **mode_kw)
    yn, yg, yddu, yddp = [], [], [], []
    grn = srv = so_cnt = skips = 0
    yrows = []
    for y in YEARS:
        yp = sim_portfolio_v5(y_logs[y], m1_map, dep, 1.0, **mode_kw)
        yn.append(yp["net_af"])
        yg.append(yp["total_gain_pct"])
        yddu.append(yp["max_dd_usd"])
        yddp.append(yp["max_dd_pct"])
        skips += yp["skipped"]
        if yp["net_af"] > 0.0: grn += 1
        if yp["surv"]: srv += 1
        so_cnt += yp["stopout"]
        yrows.append({
            "portfolio": label, "mix": mname_mix, "mode": rmode, "dep": dep, "slip": slip,
            "year": y, "trades": yp["trades"], "skipped": yp["skipped"], "pf": yp["pf"],
            "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
            "peak_mg_pct": yp["peak_mg_pct"], "avg_qty": yp["avg_qty"],
            "dflat_pct": yp["dflat_share_pct"], "stopout": yp["stopout"],
        })
    bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
    du, dp = int(np.argmax(yddu)), int(np.argmax(yddp))
    fy_tot = 100.0 * sum(yn) / dep
    ex26_tot = 100.0 * sum(yn[:-1]) / dep
    c_final = dep + cp["net_af"]
    c_cagr = (100.0 * ((max(c_final, 1.0) / dep) ** (1.0 / 9.98) - 1.0)) if c_final > 0 else -100.0
    rec = {
        "label": label, "mix": mname_mix, "mode": rmode, "dep": dep, "slip": slip,
        "tr": cp["trades"], "skipped": skips, "avg_qty": cp["avg_qty"], "peak_qty": cp["peak_qty"],
        "dflat_pct": cp["dflat_share_pct"],
        "pf_full": cp["pf"], "pf_h1": cp["pf_h1"], "pf_h2": cp["pf_h2"], "pf_22_25": cp["pf_22_25"],
        "fy_gain": fy_tot, "fy_avg": fy_tot / 9.98, "ex26_fy_gain": ex26_tot,
        "bst_pct": yg[bi], "bst_yr": YEARS[bi], "wst_pct": yg[wi], "wst_yr": YEARS[wi],
        "dd_usd": yddu[du], "dd_usd_yr": YEARS[du], "dd_pct": yddp[dp], "dd_pct_yr": YEARS[dp],
        "grn": grn, "srv": srv, "so": so_cnt,
        "c_final_usd": c_final, "c_gain": cp["total_gain_pct"], "c_cagr": c_cagr,
        "c_dd_pct": cp["max_dd_pct"], "c_so": cp["stopout"],
    }
    return rec, yrows


def run_rolling_wf_v5(
    mix_name: str, pool_items: list[dict], preps_all: dict, m1_map: dict,
    dep: float, rmode: str, mode_kw: dict, slip: float = 0.0,
) -> list[dict]:
    """Strict causal rolling 3y->1y WF (2020-2026) over pool_items using consistency-first selector."""
    rows = []
    # Precompute yearly and 3y window results for pool items only (~12-18 sleeves -> ultra-fast!)
    item_yr: dict[tuple[int, int, float], dict] = {}
    for i, it in enumerate(pool_items):
        src, s, sn = it["source"], it["root"], it["strat"]
        prep, cfg = preps_all[(src, sn)][s], it["cfg"]
        _, _, _, ovn_mg, fee, _ = mp.CAND13_SPECS[s]
        c2 = dict(cfg)
        if c2.pop("fri_flat", False):
            c2["fri_flatten_hm"] = int(prep.get("cut_hm", 2015))
        sb = max(5.0 * (AMP_DAY_MARGIN[s] if src == "P17A_M15" or prep.get("is_dflat", 0) else ovn_mg), 10000.0)
        for slp in (0.0, 2.0):
            for y in YEARS:
                eff_a = max(Y_BOUNDS[y][0], SYM_MIN_START.get(s, FULL_START))
                if eff_a >= Y_BOUNDS[y][1]:
                    item_yr[(i, y, slp)] = {"trades": 0, "net_af": 0.0, "trades_log": [], "dpp_eff": 0.0}
                else:
                    item_yr[(i, y, slp)] = l19a.sim_cand13_one(prep, m1_map[s], s, c2, eff_a, Y_BOUNDS[y][1], slip_ticks=slp, return_trades=(y >= 2020), start_bal_override=sb)

    for test_yr in range(2020, 2027):
        tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
        cl_te: list[dict] = []
        n_sel = 0
        for i, it in enumerate(pool_items):
            s, sn, fam = it["root"], it["strat"], it["family"]
            user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
            ys0 = [item_yr[(i, ty, 0.0)] for ty in tr_yrs]
            ys2 = [item_yr[(i, ty, 2.0)] for ty in tr_yrs]
            tr_tot = sum(r["trades"] for r in ys0)
            if tr_tot < 9 or any(r["trades"] == 0 for r in ys0):
                continue
            yn0 = np.array([r["net_af"] for r in ys0], dtype=np.float64)
            yn2 = np.array([r["net_af"] for r in ys2], dtype=np.float64)
            if (yn0 > 0.0).sum() < 2 or yn0.sum() <= 0.0 or yn2.sum() <= 0.0:
                continue
            n_sel += 1
            rt = item_yr[(i, test_yr, slip)]
            for t in rt["trades_log"]:
                tc = dict(t)
                tc.update(symbol=s, live_symbol=live_sym, user_label=user_lbl, strat=sn, family=fam,
                          margin_eff=ovn_mg, dpp_eff=rt["dpp_eff"], rt_fee=fee, sector=sector, pair_key="")
                cl_te.append(tc)
        yp = sim_portfolio_v5(cl_te, m1_map, dep, 1.0, **mode_kw)
        rows.append({
            "mix": mix_name, "mode": rmode, "dep": dep, "slip": slip,
            "test_yr": test_yr, "n_sel_sleeves": n_sel, "trades": yp["trades"],
            "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_pct": yp["max_dd_pct"], "stopout": yp["stopout"], "surv": yp["surv"],
        })
    return rows


def main():
    t0 = time.time()
    print("Loading Phase 16/17A/17B frames & M1 caches...", flush=True)
    AFF8 = l20a.AFF8
    F12 = l19a.build_frames_ext(INTRA12)
    M15_12 = l21a.build_m15_frames(INTRA12)
    m1_map = {s: mp.load_m1(s) for s in INTRA12}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    p16_preps, p16_cat, _ = l20a.build_phase16_preps_and_catalog(F12, gmeta, AFF8)
    p17a_preps, p17a_cat = l21a.build_m15_preps_and_catalog(M15_12, INTRA12)
    p17b_preps, p17b_cat = l21b.build_p17b_preps_and_catalog(F12, gmeta, INTRA12)

    preps_all: dict[tuple[str, str], dict] = {}
    cfg_all: dict[tuple[str, str], tuple[str, dict]] = {}
    for sn, pk, fam, cfg in p16_cat:
        preps_all[("P16", sn)] = p16_preps[pk]
        cfg_all[("P16", sn)] = (fam, cfg)
    for sn, pk, fam, cfg in p17a_cat:
        preps_all[("P17A_M15", sn)] = p17a_preps[pk]
        cfg_all[("P17A_M15", sn)] = (fam, cfg)
    for sn, pk, fam, cfg in p17b_cat:
        preps_all[("P17B_CPVT", sn)] = p17b_preps[pk]
        cfg_all[("P17B_CPVT", sn)] = (fam, cfg)

    # Read strictly H1-passing CSVs (ZERO H2 peeking!)
    df16 = l20c.compute_h1_consistency_cols(pd.read_csv(RES_DIR / "loop20a_all_sleeves_matrix.csv"))
    p16_core = l20c.select_consistency_tier(df16, ["GCE", "M6B", "TUA", "EEU"], "C_STRICT_550")
    for r in p16_core:
        r["source"] = "P16"
        r["family"], r["cfg"] = cfg_all[("P16", r["strat"])]

    df17a = pd.read_csv(RES_DIR / "loop21a_m15_survivors.csv")
    p17a_surv = []
    for _, r in df17a.iterrows():
        rd = r.to_dict()
        rd["source"] = "P17A_M15"
        rd["family"], rd["cfg"] = cfg_all[("P17A_M15", rd["strat"])]
        p17a_surv.append(rd)

    df17b = pd.read_csv(RES_DIR / "loop21b_cross_pvt_survivors.csv")
    if not df17b.empty:
        # Rank strictly H1 consistency, max 1 variant per (root, family)
        df17b = df17b.sort_values(["h1_green_yrs", "h1_green_2t", "h1_tstat"], ascending=[False, False, False])
        df17b = df17b.drop_duplicates(subset=["root", "family"], keep="first")
    p17b_all_surv = []
    for _, r in df17b.iterrows():
        rd = r.to_dict()
        rd["source"] = "P17B_CPVT"
        rd["family"], rd["cfg"] = cfg_all[("P17B_CPVT", rd["strat"])]
        p17b_all_surv.append(rd)

    # Pre-registered 4 mixes (strictly H1-causal filter med_sl_h1_usd <= 600 for small-account mixes)
    p17b_new_sl600 = [r for r in p17b_all_surv if r["is_new_alpha"] == 1 and r["med_sl_h1_usd"] <= 600.0]
    p17b_new_df600 = [r for r in p17b_new_sl600 if r["is_dflat_cfg"] == 1]
    p17b_all_df600 = [r for r in p17b_all_surv if r["is_dflat_cfg"] == 1 and r["med_sl_h1_usd"] <= 600.0]

    MIXES: dict[str, list[dict]] = {
        "MIX_ALL_NEW_AND_CORE": p16_core + p17b_new_sl600 + p17a_surv,
        "MIX_INTRADAY_ONLY":    p17b_all_df600 + p17a_surv,
        "MIX_CORE_PLUS_NEW_DF": p16_core + p17b_new_df600 + p17a_surv,
        "MIX_CORE_ONLY_SCALED": list(p16_core),
    }

    print(f"\n=== 1. PRE-REGISTERED MIXES (READY IN {time.time() - t0:.1f}s) ===")
    unique_items: dict[str, dict] = {}
    for mn, items in MIXES.items():
        desc = ", ".join(f"{r['label']}:{r['strat']}" for r in items)
        print(f"  {mn:<22} (n={len(items):>2}): {desc}")
        for r in items:
            unique_items[f"{r['source']}|{r['root']}|{r['strat']}"] = r

    # Cache 0t & 2t logs
    item_logs: dict[tuple[str, float], tuple[list[dict], dict[int, list[dict]]]] = {}

    def ensure_logs(r: dict, slip: float):
        uid = f"{r['source']}|{r['root']}|{r['strat']}"
        k = (uid, slip)
        if k not in item_logs:
            item_logs[k] = gather_item_logs(r, preps_all, m1_map, slip)
        return item_logs[k]

    def combine(items: list[dict], slip: float):
        cl, yl = [], {y: [] for y in YEARS}
        for r in items:
            sc, sy = ensure_logs(r, slip)
            cl.extend(sc)
            for y in YEARS:
                yl[y].extend(sy[y])
        return cl, yl

    print(f"\nCaching 0t & 2t logs for {len(unique_items)} unique sleeves...", flush=True)
    for r in unique_items.values():
        ensure_logs(r, 0.0)
        ensure_logs(r, 2.0)

    # 2. Full Sweep: 4 mixes x 5 risk modes x 3 deposits at 0t & 2t
    all_rows, all_yrows = [], []
    print("\n=== 2. PORTFOLIO SWEEP (4 MIXES x 5 RISK MODES x $10k/$12.5k/$15k; 0t & 2t) ===")
    for mn, items in MIXES.items():
        c0, y0 = combine(items, 0.0)
        c2, y2 = combine(items, 2.0)
        print(f"\n--- {mn} (n={len(items)}) ---")
        for rm, rkw in RISK_MODES.items():
            for dep in DEPS:
                dt = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
                lbl0 = f"{mn}_{rm}_{dt}_0t"
                r0, yr0 = eval_mix_mode_dep(lbl0, mn, rm, dep, 0.0, c0, y0, m1_map, rkw)
                r2, yr2 = eval_mix_mode_dep(lbl0.replace("_0t", "_2t"), mn, rm, dep, 2.0, c2, y2, m1_map, rkw)
                all_rows.extend([r0, r2])
                all_yrows.extend(yr0 + yr2)
                print(
                    f"  {rm:<11} ${int(dep):>6,} | 0t: G={r0['grn']:>2}/10 FY={r0['fy_gain']:+6.1f}%({r0['fy_avg']:+5.1f}%/y) Wst={r0['wst_pct']:+5.1f}% DD={r0['dd_pct']:4.1f}% C={r0['c_gain']:+7.0f}% SO={r0['so']} df={r0['dflat_pct']:4.0f}% "
                    f"| 2t: G={r2['grn']:>2}/10 FY={r2['fy_gain']:+6.1f}%({r2['fy_avg']:+5.1f}%/y) Wst={r2['wst_pct']:+5.1f}% DD={r2['dd_pct']:4.1f}% C={r2['c_gain']:+7.0f}% SO={r2['so']}"
                )

    pdf = pd.DataFrame(all_rows)
    p0 = pdf[(pdf["slip"] == 0.0) & (pdf["so"] == 0)].copy()
    p2 = pdf[(pdf["slip"] == 2.0) & (pdf["so"] == 0)].copy()
    m = p0.merge(p2[["mix", "mode", "dep", "grn", "fy_gain", "fy_avg", "wst_pct", "dd_pct", "pf_h2", "c_gain", "c_final_usd", "c_cagr", "so"]], on=["mix", "mode", "dep"], suffixes=("_0t", "_2t"))

    hits = m[(m["grn_0t"] == 10) & (m["grn_2t"] == 10) & (m["fy_avg_2t"] >= 50.0)].sort_values(["dep", "fy_avg_2t"], ascending=[True, False])
    print(f"\n=== 3. TARGET CHECK (>=50%/yr @ 2t, 10/10 @ 0t & 2t, SO=0): {len(hits)} hits ===")
    if not hits.empty:
        for _, x in hits.iterrows():
            print(
                f"  ${int(x['dep']):>6,} | {x['mix']:<22} {x['mode']:<11} | "
                f"0t: {x['fy_avg_0t']:+5.1f}%/y ({x['fy_gain_0t']:+6.1f}%) Wst={x['wst_pct_0t']:+4.1f}% DD={x['dd_pct_0t']:4.1f}% C=${x['c_final_usd_0t']:>10,.0f} | "
                f"2t: {x['fy_avg_2t']:+5.1f}%/y ({x['fy_gain_2t']:+6.1f}%) Wst={x['wst_pct_2t']:+4.1f}% DD={x['dd_pct_2t']:4.1f}% C=${x['c_final_usd_2t']:>10,.0f} (CAGR {x['c_cagr_2t']:.1f}%)"
            )

    # 4. Select top stress-test targets (all hits up to 6 + best 2 per mix/deposit fallback)
    stress_keys: list[tuple[str, str, float]] = []
    seen = set()
    def _add(k):
        if k not in seen:
            seen.add(k)
            stress_keys.append(k)

    for _, x in hits.head(6).iterrows():
        _add((x["mix"], x["mode"], float(x["dep"])))
    for dep in [15000.0, 12500.0, 10000.0]:
        sub = m[m["dep"] == dep].sort_values(["grn_2t", "grn_0t", "fy_avg_2t"], ascending=[False, False, False])
        for _, x in sub.head(2).iterrows():
            _add((x["mix"], x["mode"], dep))

    print(f"\n=== 4. SLIPPAGE LADDER (0t/1t/2t/3t) + YEARLY + MC + WF ({len(stress_keys)} targets) ===")
    slip_rows, mc_rows, wf_rows = [], [], []
    champ_key = None
    best_cs = (-1, -1.0)

    for mn, rm, dep in stress_keys:
        items = MIXES[mn]
        rkw = RISK_MODES[rm]
        dt = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
        print(f"\n  *** {mn} | {rm} | ${int(dep):,} (n={len(items)}) ***")
        r_by_s = {}
        for slp in [0.0, 1.0, 2.0, 3.0]:
            ct, yt = combine(items, slp)
            lbl = f"{mn}_{rm}_{dt}_{int(slp)}t"
            rec, yr = eval_mix_mode_dep(lbl, mn, rm, dep, slp, ct, yt, m1_map, rkw)
            r_by_s[slp] = rec
            slip_rows.append(rec)
            if slp in (1.0, 3.0):
                all_yrows.extend(yr)
            ystr = " ".join(f"{x['year']%100:02d}:{x['gain_pct']:+4.0f}%" for x in yr)
            print(
                f"    {int(slp)}t: PF={rec['pf_full']:.2f}({rec['pf_h1']:.2f}/{rec['pf_h2']:.2f}) "
                f"FY={rec['fy_gain']:+6.1f}%({rec['fy_avg']:+5.1f}%/y) ex26={rec['ex26_fy_gain']:+6.1f}% "
                f"B/W={rec['bst_pct']:+4.0f}/{rec['wst_pct']:+4.0f}% DD={rec['dd_pct']:4.1f}% "
                f"G={rec['grn']:>2}/10 SO={rec['so']} q={rec['avg_qty']:.1f}/{rec['peak_qty']} df={rec['dflat_pct']:4.0f}% "
                f"| COMP: ${rec['c_final_usd']:>10,.0f} ({rec['c_gain']:+7.0f}%, CAGR={rec['c_cagr']:.1f}%, cDD={rec['c_dd_pct']:.1f}%, cSO={rec['c_so']})"
            )
            if slp in (0.0, 2.0):
                print(f"        YRS: {ystr}")

        mc_pso_2t = 1.0
        for slp in [0.0, 2.0]:
            ct, _ = combine(items, slp)
            cp_acc = sim_portfolio_v5(ct, m1_map, dep, 9.98, return_accepted=True, **rkw)
            lbl = f"{mn}_{rm}_{dt}_{int(slp)}t"
            for ex26 in [False, True]:
                mr = l19b.run_mc_bootstrap(cp_acc["accepted"], dep, lbl, n_trials=1000, seed=42, exclude_2026=ex26)
                mr.update(mix=mn, mode=rm, slip=slp)
                mc_rows.append(mr)
                print(f"    MC {int(slp)}t {'ex26' if ex26 else 'full'}: P5/P50/P95={mr['p5']:+5.1f}/{mr['p50']:+5.1f}/{mr['p95']:+5.1f}% P95DD={mr['p95_dd']:4.1f}% P(neg)={100*mr['p_neg']:4.1f}% P(SO)={100*mr['p_so']:4.1f}%")
                if slp == 2.0 and not ex26:
                    mc_pso_2t = mr["p_so"]

        for slp in [0.0, 2.0]:
            wfr = run_rolling_wf_v5(mn, items, preps_all, m1_map, dep, rm, rkw, slip=slp)
            wf_rows.extend(wfr)
            wg = sum(1 for x in wfr if x["net_af"] > 0.0)
            ws = sum(1 for x in wfr if x["surv"])
            wtot = sum(x["gain_pct"] for x in wfr)
            ws_str = " ".join(f"{x['test_yr']%100:02d}:{x['gain_pct']:+4.0f}%" for x in wfr)
            print(f"    WF {int(slp)}t (20-26): tot={wtot:+6.1f}% G={wg}/7 S={ws}/7 | {ws_str}")

        r0, r2 = r_by_s[0.0], r_by_s[2.0]
        if r0["so"] == 0 and r2["so"] == 0:
            sc = (1 if (r0["grn"] == 10 and r2["grn"] == 10 and mc_pso_2t <= 0.01) else 0, r2["fy_avg"] if r2["grn"] == 10 else r2["grn"] * 10.0)
            if sc > best_cs:
                best_cs = sc
                champ_key = (mn, rm, dep)

    # 5. Correlation & per-sleeve yearly contribution for top champion
    corr_df = pd.DataFrame()
    syr_df = pd.DataFrame()
    if champ_key is not None:
        cmn, crm, cd = champ_key
        print(f"\n=== 5. CHAMPION BREAKDOWN: {cmn} | {crm} | ${int(cd):,} ===")
        items_c = MIXES[cmn]
        rkw_c = RISK_MODES[crm]
        s_map, sec_map = {}, {}
        for r in items_c:
            sc, _ = ensure_logs(r, 0.0)
            if not sc: continue
            dts = pd.to_datetime([x["exit_ts"] for x in sc], unit="s", utc=True).floor("D")
            spnl = pd.Series([x["pnl_af"] for x in sc], index=dts).groupby(level=0).sum()
            s_map[f"{r['label']}:{r['strat']}"] = spnl
            sec = r["sector"]
            sec_map[sec] = sec_map.get(sec, pd.Series(dtype=np.float64)).add(spnl, fill_value=0.0)
        if s_map:
            corr_df = pd.DataFrame(s_map).fillna(0.0).corr()
            print("  Sector Daily P&L Correlation:")
            print(pd.DataFrame(sec_map).fillna(0.0).corr().round(3).to_string())

        syr_rows = []
        for slp in [0.0, 2.0]:
            _, y_use = combine(items_c, slp)
            by_sy = {f"{r['label']}:{r['strat']}": {y: 0.0 for y in YEARS} for r in items_c}
            by_tr = {f"{r['label']}:{r['strat']}": 0 for r in items_c}
            for y in YEARS:
                yp = sim_portfolio_v5(y_use[y], m1_map, cd, 1.0, return_accepted=True, **rkw_c)
                for t in yp["accepted"]:
                    k = f"{t['user_label']}:{t['strat']}"
                    by_sy[k][y] += float(t["pnl_af"])
                    by_tr[k] += 1
            for r in items_c:
                k = f"{r['label']}:{r['strat']}"
                row = {"champion": f"{cmn}|{crm}|${int(cd)}", "slip": slp, "sleeve": k, "family": r["family"],
                       "sector": r["sector"], "acc_trades": by_tr[k], "tot_10y_usd": sum(by_sy[k].values()),
                       "grn_10y": sum(1 for y in YEARS if by_sy[k][y] > 0.0)}
                for y in YEARS: row[f"y{y}"] = by_sy[k][y]
                syr_rows.append(row)
        syr_df = pd.DataFrame(syr_rows)
        sub2 = syr_df[syr_df["slip"] == 2.0]
        print("\n  Accepted Per-Sleeve Yearly $ (2t):")
        for _, rr in sub2.iterrows():
            ys = " ".join(f"{rr[f'y{y}']:>+6.0f}" for y in YEARS)
            print(f"    {rr['sleeve']:<24} {rr['sector']:<7} TR={int(rr['acc_trades']):>4} TOT={rr['tot_10y_usd']:>+7.0f} | {ys}")

    for fn, df_out in [
        ("loop21c_portfolios.csv", pdf),
        ("loop21c_yearly.csv", pd.DataFrame(all_yrows)),
        ("loop21c_slippage_ladder.csv", pd.DataFrame(slip_rows)),
        ("loop21c_walkforward.csv", pd.DataFrame(wf_rows)),
        ("loop21c_montecarlo.csv", pd.DataFrame(mc_rows)),
        ("loop21c_corr_matrix.csv", corr_df.reset_index().rename(columns={"index": "sleeve"})),
        ("loop21c_champion_sleeves_yearly.csv", syr_df),
    ]:
        df_out.to_csv(RES_DIR / fn, index=False)
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)

    print(f"\nPhase 17C complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
