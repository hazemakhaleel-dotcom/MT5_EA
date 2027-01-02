#!/usr/bin/env python3
"""Phase 17D: Fixed Risk-Parity Frontier, Daily-Flat PVT & H1-Causal Ridge ML Portfolio.

Fixes 3 engineering bugs diagnosed in loop21c:
  1. Tiny-stop oversizing bug: loop21c dropped MAX_QTY_SMALL, so MGC:N3_L (SL~$35)
     scaled to 6-25 contracts and lost -$7,325 at 2t, destroying the 10/10 core.
     Fix: apply causal SL floor (eff_risk = max(risk_1, sl_floor_usd)) and compare
     fixed cap=2 vs equity-proportional cap vs full liquidity cap.
  2. drop_duplicates collision: loop21c dropped ZS:P1_PVT_SWITCH_H1 (100% daily-flat,
     $759 DM, SL=$192, H1 1.34/1.22 -> H2 1.31/1.23) behind non-flat P1_PVT_SWING_H4.
     Fix: separate daily-flat (is_dflat_cfg==1) from swing families strictly causally.
  3. MC scaling bug: loop21c fed 10y compounded trades (q=25) into fresh-deposit MC.
     Fix: feed the 10 fresh-year accepted trade logs (sized at $dep) into MC.

Broker-Faithful Margin Enforcement:
  - Actual M1 entry/exit UTC timestamps checked on every trade.
  - Same-day close <= 18:15 (Grains) / <= 20:45 (Globex) uses AMP_DAY_MARGIN.
  - Overnight trades ALWAYS pay full AMP_OVN_MARGIN.
  - AMP 2x day-margin step-up enforced when realized_eq > $100,000.

Outputs (under research/results/):
  loop21d_portfolios.csv
  loop21d_yearly.csv
  loop21d_slippage_ladder.csv
  loop21d_montecarlo.csv
  loop21d_walkforward.csv
  loop21d_champion_sleeves_yearly.csv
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
import loop20b_10of10_at_10k_15k as l20b
import loop20c_consistency_10of10 as l20c
import loop21a_intraday_m15_alphas as l21a
import loop21b_cross_asset_and_pvt_ml as l21b
import loop21c_high_return_portfolio as l21c

INTRA12 = l21a.INTRA12
GRAINS = l21a.GRAINS
AMP_DAY_MARGIN = l21a.AMP_DAY_MARGIN
AMP_OVN_MARGIN = l21a.AMP_OVN_MARGIN
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
DEPS = [10000.0, 12500.0, 15000.0]

MAX_QTY_LIQ = l21c.MAX_QTY_LIQ
MAX_QTY_SMALL = l20b.MAX_QTY_SMALL
SECTOR_CAP = {"Metals": 2, "Rates": 2, "FX": 2, "Grains": 1, "Energy": 1}
CORE_FAMS = {"S1", "S2", "S3_L", "S3_S", "N3", "W1", "X4", "R1_TOM", "P1_PVT", "P2_ML_RIDGE"}

SIZING_MODES: dict[str, dict] = {
    "M0_CAP2_RP20": dict(
        target_risk_pct=2.0, sl_floor=0.0, cap_mode="fixed_small",
        max_margin_pct=55.0, max_open_risk_pct=14.0, skip_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M1_FL150_RP15": dict(
        target_risk_pct=1.5, sl_floor=150.0, cap_mode="eq_step_15k",
        max_margin_pct=55.0, max_open_risk_pct=14.0, skip_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M2_FL150_RP20": dict(
        target_risk_pct=2.0, sl_floor=150.0, cap_mode="eq_step_15k",
        max_margin_pct=55.0, max_open_risk_pct=16.0, skip_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M3_FL150_RP25": dict(
        target_risk_pct=2.5, sl_floor=150.0, cap_mode="eq_step_15k",
        max_margin_pct=60.0, max_open_risk_pct=18.0, skip_over_risk_pct=6.0,
        dd_brake_pct=10.0, dd_resume_pct=5.0, brake_mode="half_qty",
    ),
    "M4_FL200_RP30": dict(
        target_risk_pct=3.0, sl_floor=200.0, cap_mode="eq_step_12k5",
        max_margin_pct=60.0, max_open_risk_pct=20.0, skip_over_risk_pct=6.0,
        dd_brake_pct=10.0, dd_resume_pct=5.0, brake_mode="half_qty",
    ),
    "M5_FL150_LIQ_RP20": dict(
        target_risk_pct=2.0, sl_floor=150.0, cap_mode="liq",
        max_margin_pct=60.0, max_open_risk_pct=18.0, skip_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
}


def _max_qty_for_sym(sym: str, eq: float, cap_mode: str) -> int:
    liq = MAX_QTY_LIQ.get(sym, 10)
    if cap_mode == "fixed_small":
        return MAX_QTY_SMALL.get(sym, 1)
    if cap_mode == "eq_step_15k":
        base = MAX_QTY_SMALL.get(sym, 1)
        mult = max(1, int(np.floor(max(eq, 1.0) / 15000.0)))
        return min(liq, base * mult)
    if cap_mode == "eq_step_12k5":
        base = MAX_QTY_SMALL.get(sym, 1)
        mult = max(1, int(np.floor(max(eq, 1.0) / 12500.0)))
        return min(liq, base * mult)
    return liq


def sim_portfolio_v6(
    trades: list[dict],
    m1_map: dict,
    start_bal: float,
    span_yrs: float,
    target_risk_pct: float = 2.0,
    sl_floor: float = 150.0,
    cap_mode: str = "eq_step_15k",
    max_margin_pct: float = 55.0,
    max_open_risk_pct: float = 16.0,
    skip_over_risk_pct: float = 6.0,
    max_total_open: int = 8,
    max_sector_map: dict | None = None,
    dd_brake_pct: float = 0.0,
    dd_resume_pct: float = 0.0,
    brake_mode: str = "half_qty",
    return_accepted: bool = False,
    allow_day_margin: bool = True,
) -> dict:
    """Broker-faithful mixed margin simulator with SL-floor risk parity & equity-scaled caps."""
    if not trades:
        r = l10.sim_shared_portfolio([], m1_map, start_bal, span_yrs)
        r.update(skipped=0, avg_qty=0.0, peak_qty=0, dflat_share_pct=0.0)
        if return_accepted:
            r["accepted"] = []
        return r

    sec_map = SECTOR_CAP if max_sector_map is None else max_sector_map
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

        if brake_on and brake_mode == "pause_addons" and t.get("family", "") not in CORE_FAMS:
            skipped += 1
            continue

        if max_total_open > 0 and len(active) >= max_total_open:
            skipped += 1
            continue
        sym = t["symbol"]
        sec = mp.CAND13_SPECS[sym][5]
        per_sym_cap = l20b.MAX_PER_SYM_2.get(sym, 1)
        if sum(1 for a in active if a["symbol"] == sym) >= per_sym_cap:
            skipped += 1
            continue
        if sec_map and sec in sec_map and sum(1 for a in active if a["sector"] == sec) >= sec_map[sec]:
            skipped += 1
            continue

        is_df = l21c._is_trade_daily_flat(t)
        use_df = allow_day_margin and is_df
        mg_1 = AMP_DAY_MARGIN[sym] if use_df else AMP_OVN_MARGIN[sym]
        if use_df and realized_eq > 100000.0:
            mg_1 *= 2.0

        risk_1 = abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"] + t["rt_fee"]
        if skip_over_risk_pct > 0.0 and risk_1 > realized_eq * (skip_over_risk_pct / 100.0):
            skipped += 1
            continue

        used_mg = sum(a["mg_scaled"] for a in active)
        open_risk = sum(a["risk_scaled"] for a in active)

        eff_rp = target_risk_pct * (0.5 if (brake_on and brake_mode == "half_qty") else 1.0)
        budget = realized_eq * (eff_rp / 100.0)
        denom = max(risk_1, sl_floor, 1e-9)
        raw_q = int(np.floor(budget / denom))
        cap_q = _max_qty_for_sym(sym, realized_eq, cap_mode)
        qty = 1 if raw_q < 1 else min(cap_q, raw_q)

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
        tc["is_dflat"] = int(use_df)
        accepted.append(tc)
        active.append({
            "exit_ts": t["exit_ts"], "symbol": sym, "sector": sec,
            "pnl_scaled": tc["pnl_af"], "mg_scaled": tc["margin_eff"], "risk_scaled": risk_1 * qty,
        })
        qty_sum += qty
        if qty > peak_qty:
            peak_qty = qty
        if use_df:
            dflat_cnt += 1

    r = l10.sim_shared_portfolio(accepted, m1_map, start_bal, span_yrs)
    r["skipped"] = skipped
    r["avg_qty"] = (qty_sum / len(accepted)) if accepted else 0.0
    r["peak_qty"] = peak_qty
    r["dflat_share_pct"] = (100.0 * dflat_cnt / len(accepted)) if accepted else 0.0
    if return_accepted:
        r["accepted"] = accepted
    return r


def eval_v6(
    label: str, mname: str, rmode: str, dep: float, slip: float,
    c_logs: list[dict], y_logs: dict[int, list[dict]], m1_map: dict, mode_kw: dict,
    return_fy_accepted: bool = False,
) -> tuple[dict, list[dict], list[dict]]:
    cp = sim_portfolio_v6(c_logs, m1_map, dep, 9.98, **mode_kw)
    yn, yg, yddu, yddp = [], [], [], []
    grn = srv = so_cnt = skips = 0
    yrows = []
    fy_acc = []
    for y in YEARS:
        yp = sim_portfolio_v6(y_logs[y], m1_map, dep, 1.0, return_accepted=return_fy_accepted, **mode_kw)
        if return_fy_accepted:
            fy_acc.extend(yp["accepted"])
        yn.append(yp["net_af"])
        yg.append(yp["total_gain_pct"])
        yddu.append(yp["max_dd_usd"])
        yddp.append(yp["max_dd_pct"])
        skips += yp["skipped"]
        if yp["net_af"] > 0.0:
            grn += 1
        if yp["surv"]:
            srv += 1
        so_cnt += yp["stopout"]
        yrows.append({
            "portfolio": label, "mix": mname, "mode": rmode, "dep": dep, "slip": slip,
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
        "label": label, "mix": mname, "mode": rmode, "dep": dep, "slip": slip,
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
    return rec, yrows, fy_acc


def run_rolling_wf_v6(
    mix_name: str, pool_items: list[dict], preps_all: dict, m1_map: dict,
    dep: float, rmode: str, mode_kw: dict, slip: float = 0.0,
) -> list[dict]:
    """Causal rolling 3y->1y WF (2020-2026) over pool_items using consistency-first selector."""
    item_yr: dict[tuple[int, int, float], dict] = {}
    for i, it in enumerate(pool_items):
        src, s, sn = it["source"], it["root"], it["strat"]
        prep, cfg = preps_all[(src, sn)][s], it["cfg"]
        _, _, _, ovn_mg, _, _ = mp.CAND13_SPECS[s]
        c2 = dict(cfg)
        if c2.pop("fri_flat", False):
            c2["fri_flatten_hm"] = int(prep.get("cut_hm", 2015))
        sb = max(5.0 * (AMP_DAY_MARGIN[s] if prep.get("is_dflat", 0) else ovn_mg), 10000.0)
        for slp in (0.0, 2.0):
            for y in YEARS:
                eff_a = max(Y_BOUNDS[y][0], l21a.SYM_MIN_START.get(s, FULL_START))
                if eff_a >= Y_BOUNDS[y][1]:
                    item_yr[(i, y, slp)] = {"trades": 0, "net_af": 0.0, "trades_log": [], "dpp_eff": 0.0}
                else:
                    item_yr[(i, y, slp)] = l19a.sim_cand13_one(
                        prep, m1_map[s], s, c2, eff_a, Y_BOUNDS[y][1],
                        slip_ticks=slp, return_trades=(y >= 2020), start_bal_override=sb,
                    )
    rows = []
    for test_yr in range(2020, 2027):
        tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
        cl_te: list[dict] = []
        n_sel = 0
        for i, it in enumerate(pool_items):
            s, sn, fam = it["root"], it["strat"], it["family"]
            user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
            ys0 = [item_yr[(i, ty, 0.0)] for ty in tr_yrs]
            ys2 = [item_yr[(i, ty, 2.0)] for ty in tr_yrs]
            if sum(r["trades"] for r in ys0) < 9 or any(r["trades"] == 0 for r in ys0):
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
        yp = sim_portfolio_v6(cl_te, m1_map, dep, 1.0, **mode_kw)
        rows.append({
            "mix": mix_name, "mode": rmode, "dep": dep, "slip": slip,
            "test_yr": test_yr, "n_sel_sleeves": n_sel, "trades": yp["trades"],
            "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_pct": yp["max_dd_pct"], "stopout": yp["stopout"], "surv": yp["surv"],
        })
    return rows


def main():
    t0 = time.time()
    print("Loading Phase 16 / 17B frames & M1 caches...", flush=True)
    AFF8 = l20a.AFF8
    F12 = l19a.build_frames_ext(INTRA12)
    m1_map = {s: mp.load_m1(s) for s in INTRA12}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    p16_preps, p16_cat, _ = l20a.build_phase16_preps_and_catalog(F12, gmeta, AFF8)
    p17b_preps, p17b_cat = l21b.build_p17b_preps_and_catalog(F12, gmeta, INTRA12)

    preps_all: dict[tuple[str, str], dict] = {}
    cfg_all: dict[tuple[str, str], tuple[str, dict]] = {}
    for sn, pk, fam, cfg in p16_cat:
        preps_all[("P16", sn)] = p16_preps[pk]
        cfg_all[("P16", sn)] = (fam, cfg)
    for sn, pk, fam, cfg in p17b_cat:
        preps_all[("P17B_CPVT", sn)] = p17b_preps[pk]
        cfg_all[("P17B_CPVT", sn)] = (fam, cfg)

    # Strictly H1-causal Phase 16 selections (ZERO H2 peeking!)
    df16 = l20c.compute_h1_consistency_cols(pd.read_csv(RES_DIR / "loop20a_all_sleeves_matrix.csv"))
    b5_core = l20c.select_consistency_tier(df16, ["GCE", "M6B", "TUA", "EEU"], "C_STRICT_550")
    b3_core = l20c.select_consistency_tier(df16, ["GCE", "M6B", "TUA", "FVA", "EEU"], "C_STRICT_550")
    for grp in (b5_core, b3_core):
        for r in grp:
            r["source"] = "P16"
            r["family"], r["cfg"] = cfg_all[("P16", r["strat"])]

    # Strictly H1-causal Phase 17B selections: separate daily-flat from swing & enforce affordability!
    df17b = pd.read_csv(RES_DIR / "loop21b_cross_pvt_survivors.csv")
    df17b = df17b.sort_values(["h1_green_yrs", "h1_green_2t", "h1_tstat"], ascending=[False, False, False])

    def _pick(mask_df: pd.DataFrame) -> list[dict]:
        out = []
        d = mask_df.drop_duplicates(subset=["root", "family"], keep="first")
        for _, r in d.iterrows():
            rd = r.to_dict()
            rd["source"] = "P17B_CPVT"
            rd["family"], rd["cfg"] = cfg_all[("P17B_CPVT", rd["strat"])]
            out.append(rd)
        return out

    # Daily-flat PVT/new alphas passing strict H1 + day_mg <= 1000 + SL <= 600
    pvt_df = _pick(df17b[
        (df17b["is_new_alpha"] == 1) & (df17b["is_dflat_cfg"] == 1)
        & (df17b["day_mg"] <= 1000.0) & (df17b["med_sl_h1_usd"] <= 600.0)
        & (df17b["h1_green_yrs"] >= 3)
    ])
    # Affordable Ridge ML passing strict H1 + ovn_mg <= 2600 + SL <= 600 + h1_green_yrs >= 3
    ridge_aff = _pick(df17b[
        (df17b["family"] == "P2_ML_RIDGE")
        & (df17b["ovn_mg"] <= 2600.0) & (df17b["med_sl_h1_usd"] <= 600.0)
        & (df17b["h1_green_yrs"] >= 3)
    ])
    # All affordable new H1-passing (daily-flat uses day_mg<=1000, swing uses ovn_mg<=2600)
    ridge_b5 = [r for r in ridge_aff if r["root"] in {"GCE", "M6B", "TUA", "EEU"}]

    MIXES: dict[str, list[dict]] = {
        "B3_CORE10":          list(b3_core),
        "B3_PLUS_PVT_DF":     list(b3_core) + pvt_df,
        "B3_PLUS_RIDGE":      list(b3_core) + ridge_aff,
        "B3_PLUS_PVT_RIDGE":  list(b3_core) + pvt_df + ridge_aff,
        "B5_PLUS_PVT_RIDGE":  list(b5_core) + pvt_df + ridge_b5,
    }

    print(f"\n=== 1. CLEAN H1-CAUSAL MIXES (READY IN {time.time() - t0:.1f}s) ===")
    unique_items: dict[str, dict] = {}
    for mn, items in MIXES.items():
        print(f"  {mn:<20} (n={len(items):>2}): " + ", ".join(f"{r['label']}:{r['strat']}" for r in items))
        for r in items:
            unique_items[f"{r['source']}|{r['root']}|{r['strat']}"] = r

    item_logs: dict[tuple[str, float], tuple[list[dict], dict[int, list[dict]]]] = {}

    def ensure_logs(r: dict, slip: float):
        uid = f"{r['source']}|{r['root']}|{r['strat']}"
        k = (uid, slip)
        if k not in item_logs:
            item_logs[k] = l21c.gather_item_logs(r, preps_all, m1_map, slip)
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

    all_rows, all_yrows = [], []
    print("\n=== 2. CLEAN FRONTIER SWEEP (5 MIXES x 6 MODES x $10k/$12.5k/$15k; 0t & 2t) ===")
    for mn, items in MIXES.items():
        c0, y0 = combine(items, 0.0)
        c2, y2 = combine(items, 2.0)
        print(f"\n--- {mn} (n={len(items)}) ---")
        for rm, rkw in SIZING_MODES.items():
            for dep in DEPS:
                dt = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
                lbl0 = f"{mn}_{rm}_{dt}_0t"
                r0, yr0, _ = eval_v6(lbl0, mn, rm, dep, 0.0, c0, y0, m1_map, rkw)
                r2, yr2, _ = eval_v6(lbl0.replace("_0t", "_2t"), mn, rm, dep, 2.0, c2, y2, m1_map, rkw)
                all_rows.extend([r0, r2])
                all_yrows.extend(yr0 + yr2)
                print(
                    f"  {rm:<18} ${int(dep):>6,} | 0t: G={r0['grn']:>2}/10 FY={r0['fy_gain']:+6.1f}%({r0['fy_avg']:+4.1f}%/y) Wst={r0['wst_pct']:+5.1f}% DD={r0['dd_pct']:4.1f}% C=${r0['c_final_usd']:>9,.0f}({r0['c_gain']:+6.0f}%,{r0['c_cagr']:4.1f}%c,cDD={r0['c_dd_pct']:4.1f}%) SO={r0['so']} "
                    f"| 2t: G={r2['grn']:>2}/10 FY={r2['fy_gain']:+6.1f}%({r2['fy_avg']:+4.1f}%/y) Wst={r2['wst_pct']:+5.1f}% C=${r2['c_final_usd']:>9,.0f}({r2['c_gain']:+6.0f}%,{r2['c_cagr']:4.1f}%c) SO={r2['so']}"
                )

    pdf = pd.DataFrame(all_rows)
    p0 = pdf[(pdf["slip"] == 0.0) & (pdf["so"] == 0)].copy()
    p2 = pdf[(pdf["slip"] == 2.0) & (pdf["so"] == 0)].copy()
    m = p0.merge(
        p2[["mix", "mode", "dep", "grn", "fy_gain", "fy_avg", "wst_pct", "dd_pct", "pf_h2", "c_gain", "c_final_usd", "c_cagr", "c_dd_pct", "so"]],
        on=["mix", "mode", "dep"], suffixes=("_0t", "_2t"),
    )

    g10 = m[(m["grn_0t"] == 10) & (m["grn_2t"] == 10)].sort_values(["fy_avg_2t", "c_gain_2t"], ascending=[False, False])
    hits50 = g10[g10["fy_avg_2t"] >= 50.0]
    print(f"\n=== 3A. 10/10 GREEN @ 0t & 2t (SO=0): {len(g10)} configs | >=50%/yr @ 2t: {len(hits50)} configs ===")
    for _, x in g10.head(15).iterrows():
        print(
            f"  ${int(x['dep']):>6,} | {x['mix']:<18} {x['mode']:<18} | "
            f"0t: {x['fy_avg_0t']:+4.1f}%/y ({x['fy_gain_0t']:+6.1f}%) Wst={x['wst_pct_0t']:+4.1f}% C=${x['c_final_usd_0t']:>10,.0f}({x['c_gain_0t']:+7.0f}%,cDD={x['c_dd_pct_0t']:4.1f}%) | "
            f"2t: {x['fy_avg_2t']:+4.1f}%/y ({x['fy_gain_2t']:+6.1f}%) Wst={x['wst_pct_2t']:+4.1f}% C=${x['c_final_usd_2t']:>10,.0f}({x['c_gain_2t']:+7.0f}%,{x['c_cagr_2t']:4.1f}%c,cDD={x['c_dd_pct_2t']:4.1f}%)"
        )

    print("\n=== 3B. TOP 10 BY TRUE 10Y COMPOUNDED GAIN @ 2t (SO=0, ANY GREEN COUNT) ===")
    for _, x in m.sort_values("c_gain_2t", ascending=False).head(10).iterrows():
        print(
            f"  ${int(x['dep']):>6,} | {x['mix']:<18} {x['mode']:<18} | G={int(x['grn_0t'])}/{int(x['grn_2t'])} "
            f"| 0t: FY={x['fy_avg_0t']:+4.1f}%/y C=${x['c_final_usd_0t']:>10,.0f}({x['c_gain_0t']:+7.0f}%,{x['c_cagr_0t']:4.1f}%c,cDD={x['c_dd_pct_0t']:4.1f}%) "
            f"| 2t: FY={x['fy_avg_2t']:+4.1f}%/y Wst={x['wst_pct_2t']:+5.1f}% C=${x['c_final_usd_2t']:>10,.0f}({x['c_gain_2t']:+7.0f}%,{x['c_cagr_2t']:4.1f}%c,cDD={x['c_dd_pct_2t']:4.1f}%)"
        )

    # Pick stress-test targets: top 5 from 10/10 green + top 3 overall by compounded 2t gain + best >=9/10 high-FY
    stress_keys: list[tuple[str, str, float]] = []
    seen = set()

    def _add(k):
        if k not in seen:
            seen.add(k)
            stress_keys.append(k)

    for _, x in g10.head(5).iterrows():
        _add((x["mix"], x["mode"], float(x["dep"])))
    for _, x in m[(m["grn_2t"] >= 9)].sort_values("fy_avg_2t", ascending=False).head(3).iterrows():
        _add((x["mix"], x["mode"], float(x["dep"])))
    for _, x in m.sort_values("c_gain_2t", ascending=False).head(2).iterrows():
        _add((x["mix"], x["mode"], float(x["dep"])))

    print(f"\n=== 4. STRESS TESTS: SLIPPAGE 0-3t + FIXED FRESH-YR MC + WF ({len(stress_keys)} targets) ===")
    slip_rows, mc_rows, wf_rows = [], [], []
    champ_key = None
    best_score = (-1, -1.0, -1.0)

    for mn, rm, dep in stress_keys:
        items = MIXES[mn]
        rkw = SIZING_MODES[rm]
        dt = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
        print(f"\n  *** {mn} | {rm} | ${int(dep):,} (n={len(items)}) ***")
        r_by_s = {}
        fy_acc_by_s = {}
        for slp in [0.0, 1.0, 2.0, 3.0]:
            ct, yt = combine(items, slp)
            lbl = f"{mn}_{rm}_{dt}_{int(slp)}t"
            rec, yr, fy_acc = eval_v6(lbl, mn, rm, dep, slp, ct, yt, m1_map, rkw, return_fy_accepted=(slp in (0.0, 2.0)))
            r_by_s[slp] = rec
            fy_acc_by_s[slp] = fy_acc
            slip_rows.append(rec)
            if slp in (1.0, 3.0):
                all_yrows.extend(yr)
            ystr = " ".join(f"{x['year']%100:02d}:{x['gain_pct']:+4.0f}%" for x in yr)
            print(
                f"    {int(slp)}t: PF={rec['pf_full']:.2f}({rec['pf_h1']:.2f}/{rec['pf_h2']:.2f}) "
                f"FY={rec['fy_gain']:+6.1f}%({rec['fy_avg']:+5.1f}%/y) ex26={rec['ex26_fy_gain']:+6.1f}% "
                f"B/W={rec['bst_pct']:+4.0f}/{rec['wst_pct']:+4.0f}% DD={rec['dd_pct']:4.1f}% "
                f"G={rec['grn']:>2}/10 SO={rec['so']} q={rec['avg_qty']:.1f}/{rec['peak_qty']} df={rec['dflat_pct']:4.0f}% "
                f"| COMP: ${rec['c_final_usd']:>10,.0f}({rec['c_gain']:+7.0f}%,{rec['c_cagr']:4.1f}%c,cDD={rec['c_dd_pct']:.1f}%,cSO={rec['c_so']})"
            )
            if slp in (0.0, 2.0):
                print(f"        YRS: {ystr}")

        mc_pso_2t = 1.0
        for slp in [0.0, 2.0]:
            lbl = f"{mn}_{rm}_{dt}_{int(slp)}t"
            for ex26 in [False, True]:
                mr = l19b.run_mc_bootstrap(fy_acc_by_s[slp], dep, lbl, n_trials=1000, seed=42, exclude_2026=ex26)
                mr.update(mix=mn, mode=rm, slip=slp)
                mc_rows.append(mr)
                print(f"    MC(FY) {int(slp)}t {'ex26' if ex26 else 'full'}: P5/P50/P95={mr['p5']:+5.1f}/{mr['p50']:+5.1f}/{mr['p95']:+5.1f}% P95DD={mr['p95_dd']:4.1f}% P(neg)={100*mr['p_neg']:4.1f}% P(SO)={100*mr['p_so']:4.1f}%")
                if slp == 2.0 and not ex26:
                    mc_pso_2t = mr["p_so"]

        for slp in [0.0, 2.0]:
            wfr = run_rolling_wf_v6(mn, items, preps_all, m1_map, dep, rm, rkw, slip=slp)
            wf_rows.extend(wfr)
            wg = sum(1 for x in wfr if x["net_af"] > 0.0)
            ws = sum(1 for x in wfr if x["surv"])
            wtot = sum(x["gain_pct"] for x in wfr)
            ws_str = " ".join(f"{x['test_yr']%100:02d}:{x['gain_pct']:+4.0f}%" for x in wfr)
            print(f"    WF {int(slp)}t (20-26): tot={wtot:+6.1f}% G={wg}/7 S={ws}/7 | {ws_str}")

        r0, r2 = r_by_s[0.0], r_by_s[2.0]
        if r0["so"] == 0 and r2["so"] == 0:
            sc = (1 if (r0["grn"] == 10 and r2["grn"] == 10 and mc_pso_2t <= 0.01) else 0, r2["fy_avg"], r2["c_gain"])
            if sc > best_score:
                best_score = sc
                champ_key = (mn, rm, dep)

    syr_df = pd.DataFrame()
    if champ_key is not None:
        cmn, crm, cd = champ_key
        print(f"\n=== 5. CHAMPION SLEEVE BREAKDOWN: {cmn} | {crm} | ${int(cd):,} ===")
        items_c = MIXES[cmn]
        rkw_c = SIZING_MODES[crm]
        syr_rows = []
        for slp in [0.0, 2.0]:
            _, y_use = combine(items_c, slp)
            by_sy = {f"{r['label']}:{r['strat']}": {y: 0.0 for y in YEARS} for r in items_c}
            by_tr = {f"{r['label']}:{r['strat']}": 0 for r in items_c}
            for y in YEARS:
                yp = sim_portfolio_v6(y_use[y], m1_map, cd, 1.0, return_accepted=True, **rkw_c)
                for t in yp["accepted"]:
                    k = f"{t['user_label']}:{t['strat']}"
                    by_sy[k][y] += float(t["pnl_af"])
                    by_tr[k] += 1
            for r in items_c:
                k = f"{r['label']}:{r['strat']}"
                row = {"champion": f"{cmn}|{crm}|${int(cd)}", "slip": slp, "sleeve": k, "family": r["family"],
                       "sector": r["sector"], "acc_trades": by_tr[k], "tot_10y_usd": sum(by_sy[k].values()),
                       "grn_10y": sum(1 for y in YEARS if by_sy[k][y] > 0.0)}
                for y in YEARS:
                    row[f"y{y}"] = by_sy[k][y]
                syr_rows.append(row)
        syr_df = pd.DataFrame(syr_rows)
        for _, rr in syr_df[syr_df["slip"] == 2.0].iterrows():
            ys = " ".join(f"{rr[f'y{y}']:>+6.0f}" for y in YEARS)
            print(f"    {rr['sleeve']:<24} {rr['sector']:<7} TR={int(rr['acc_trades']):>4} TOT={rr['tot_10y_usd']:>+7.0f} | {ys}")

    print("\nPassive 10y reference benchmarks (approx. 2017-2026): S&P 500 ~+250% (~13.4% CAGR, DD ~-34%), Nasdaq 100 ~+410% (~17.7% CAGR, DD ~-33%)")

    for fn, df_out in [
        ("loop21d_portfolios.csv", pdf),
        ("loop21d_yearly.csv", pd.DataFrame(all_yrows)),
        ("loop21d_slippage_ladder.csv", pd.DataFrame(slip_rows)),
        ("loop21d_montecarlo.csv", pd.DataFrame(mc_rows)),
        ("loop21d_walkforward.csv", pd.DataFrame(wf_rows)),
        ("loop21d_champion_sleeves_yearly.csv", syr_df),
    ]:
        df_out.to_csv(RES_DIR / fn, index=False)
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)

    print(f"\nPhase 17D complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
