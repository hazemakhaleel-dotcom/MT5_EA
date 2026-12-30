#!/usr/bin/env python3
"""Phase 16B: Strictly H1-Causal 10/10 Green Portfolio Validation at $10k-$15k.

Consumes Phase 16A strategy definitions (loop20a_rates_fx_and_tight_h1.py),
applies pre-registered strictly H1-causal selection tiers (zero H2 peeking),
adds atomic paired-spread execution + small-account risk-parity sizing +
Carver bucket balancing in sim_portfolio_v4, and stress-tests across:
  - $10,000 / $12,500 / $15,000 fresh-deposit calendar years (2017-2026)
  - Full AMP Overnight Maintenance Margins (never relying on intraday discounts)
  - 0t / 1t / 2t / 3t stop slippage ladder
  - Strict causal rolling 3y->1y walk-forward (2020-2026, 7 unseen years)
  - 1,000-trial disjoint weekly block-bootstrap Monte Carlo (full & ex-2026)
  - Daily P&L correlation matrix across selected sleeves & sectors

Outputs (6 CSVs under research/results/):
  loop20b_portfolios.csv
  loop20b_yearly.csv
  loop20b_slippage_ladder.csv
  loop20b_walkforward.csv
  loop20b_montecarlo.csv
  loop20b_corr_matrix.csv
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

AFF8 = l20a.AFF8
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = l10.FULL_END_TS
DEPS = [10000.0, 12500.0, 15000.0]

BASKETS: dict[str, list[str]] = {
    "B1_TOP5_LOWMG":    ["GCE", "M6B", "TUA", "ZCE", "EEU"],
    "B2_TOP6_LOWSL":    ["GCE", "M6B", "TUA", "ZCE", "EEU", "ZSE"],
    "B3_RATES_FX_GOLD": ["GCE", "M6B", "TUA", "FVA", "EEU"],
    "B4_AFF8_ALL":      ["GCE", "M6B", "TUA", "FVA", "TYA", "EEU", "ZCE", "ZSE"],
    "B5_CORE4":         ["GCE", "M6B", "TUA", "EEU"],
}

# Pre-registered H1 selection tiers: (min_tr, min_pf0, min_pf2, min_grn, ex_best_mode, ex_best_thr, max_med_sl)
TIERS: dict[str, dict] = {
    "T_STRICT_450": dict(min_tr=15, min_pf0=1.15, min_pf2=1.05, min_grn=3, ex_best_net_pos=True,  ex_best_pf_min=0.0,  max_sl=450.0),
    "T_STRICT_600": dict(min_tr=15, min_pf0=1.15, min_pf2=1.05, min_grn=3, ex_best_net_pos=True,  ex_best_pf_min=0.0,  max_sl=600.0),
    "T_BAL_600":    dict(min_tr=15, min_pf0=1.15, min_pf2=1.05, min_grn=3, ex_best_net_pos=False, ex_best_pf_min=0.95, max_sl=600.0),
    "T_WIDE_850":   dict(min_tr=15, min_pf0=1.12, min_pf2=1.03, min_grn=3, ex_best_net_pos=False, ex_best_pf_min=0.90, max_sl=850.0),
}

MAX_QTY_SMALL   = {"M6B": 6, "GCE": 2, "TUA": 2, "FVA": 2, "EEU": 2, "ZCE": 1, "ZSE": 1, "TYA": 1}
MAX_QTY_CONSERV = {"M6B": 4, "GCE": 1, "TUA": 1, "FVA": 1, "EEU": 1, "ZCE": 1, "ZSE": 1, "TYA": 1}
MAX_PER_SYM_2   = {"M6B": 3, "GCE": 2, "TUA": 2, "FVA": 2, "EEU": 2, "ZCE": 1, "ZSE": 1, "TYA": 1}
SECTOR_CAP_V4   = {"Rates": 2, "FX": 2, "Metals": 2, "Grains": 1, "Spread": 2}
BUCKET_CAP_BAL  = {"Trend_BO": 2, "MR_Chop": 2, "Cal_Sess_Sprd": 3}

CORE_FAMS = {"S1", "S2", "S3_L", "S3_S", "N3", "W1", "X4"}

FAM_BUCKET: dict[str, str] = {
    "S1": "Trend_BO", "S2": "Trend_BO", "N3": "Trend_BO", "W1": "Trend_BO",
    "X1": "Trend_BO", "FX1_LON": "Trend_BO", "M1_TSMOM": "Trend_BO", "M2_DON": "Trend_BO",
    "S3_L": "MR_Chop", "S3_S": "MR_Chop", "W3a_L": "MR_Chop", "W3a_S": "MR_Chop", "X4": "MR_Chop",
    "R1_TOM": "Cal_Sess_Sprd", "R2_OVN": "Cal_Sess_Sprd", "R2_OPR": "Cal_Sess_Sprd",
    "FX2_FIX": "Cal_Sess_Sprd", "R3_SPREAD": "Cal_Sess_Sprd",
}

RISK_MODES: dict[str, dict] = {
    "M1_1X_MG50_RK5": dict(
        target_risk_pct=0.0, max_margin_pct=50.0, max_per_sym_map=MAX_PER_SYM_2,
        max_total_open=6, max_sector_map=SECTOR_CAP_V4,
        skip_if_over_risk_pct=5.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="pause_addons",
    ),
    "M2_RP15_MG50_RK45": dict(
        target_risk_pct=1.5, max_qty_map=MAX_QTY_SMALL, max_margin_pct=50.0, max_per_sym_map=MAX_PER_SYM_2,
        max_total_open=6, max_sector_map=SECTOR_CAP_V4,
        max_open_risk_pct=12.0, skip_if_over_risk_pct=4.5,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M3_RP20_MG55_RK50": dict(
        target_risk_pct=2.0, max_qty_map=MAX_QTY_SMALL, max_margin_pct=55.0, max_per_sym_map=MAX_PER_SYM_2,
        max_total_open=6, max_sector_map=SECTOR_CAP_V4,
        max_open_risk_pct=14.0, skip_if_over_risk_pct=5.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M4_RP15_CONSERV_MG45": dict(
        target_risk_pct=1.5, max_qty_map=MAX_QTY_CONSERV, max_margin_pct=45.0, max_per_sym_map=MAX_PER_SYM_2,
        max_total_open=5, max_sector_map=SECTOR_CAP_V4,
        max_open_risk_pct=10.0, skip_if_over_risk_pct=4.0,
        dd_brake_pct=6.0, dd_resume_pct=3.0, brake_mode="half_qty",
    ),
    "M5_BKT_BAL_RP15": dict(
        target_risk_pct=1.5, max_qty_map=MAX_QTY_SMALL, max_margin_pct=50.0, max_per_sym_map=MAX_PER_SYM_2,
        max_total_open=7, max_sector_map=SECTOR_CAP_V4, max_bucket_map=BUCKET_CAP_BAL,
        max_open_risk_pct=12.0, skip_if_over_risk_pct=4.5,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M6_BKT_BAL_RP20_B6": dict(
        target_risk_pct=2.0, max_qty_map=MAX_QTY_SMALL, max_margin_pct=55.0, max_per_sym_map=MAX_PER_SYM_2,
        max_total_open=7, max_sector_map=SECTOR_CAP_V4, max_bucket_map=BUCKET_CAP_BAL,
        max_open_risk_pct=14.0, skip_if_over_risk_pct=5.0,
        dd_brake_pct=6.0, dd_resume_pct=3.0, brake_mode="half_qty",
    ),
}


def sim_portfolio_v4(
    trades: list[dict],
    m1_map: dict,
    start_bal: float,
    span_yrs: float,
    target_risk_pct: float = 0.0,
    max_qty_map: dict | None = None,
    skip_if_over_risk_pct: float = 0.0,
    max_margin_pct: float = 0.0,
    max_per_sym: int = 0,
    max_per_sym_map: dict | None = None,
    max_sector_map: dict | None = None,
    max_bucket_map: dict | None = None,
    max_total_open: int = 0,
    max_open_risk_pct: float = 0.0,
    dd_brake_pct: float = 0.0,
    dd_resume_pct: float = 0.0,
    brake_mode: str = "pause_addons",
    return_accepted: bool = False,
) -> dict:
    """Causal portfolio simulator supporting atomic paired spreads, per-sym caps, and bucket caps."""
    if not trades:
        r = l10.sim_shared_portfolio([], m1_map, start_bal, span_yrs)
        r["skipped"] = 0
        r["avg_qty"] = 0.0
        if return_accepted:
            r["accepted"] = []
        return r

    # Group atomic events: unlinked single trades stay single; paired trades with same pair_key group together
    groups_map: dict[str, list[dict]] = {}
    events: list[list[dict]] = []
    for t in sorted(trades, key=lambda x: (x["entry_ts"], x["exit_ts"], x["strat"], x["symbol"])):
        pk = t.get("pair_key", "")
        if pk:
            if pk not in groups_map:
                grp: list[dict] = []
                groups_map[pk] = grp
                events.append(grp)
            groups_map[pk].append(t)
        else:
            events.append([t])
    events.sort(key=lambda g: (min(x["entry_ts"] for x in g), max(x["exit_ts"] for x in g), g[0]["strat"]))

    mq_map = max_qty_map if max_qty_map is not None else MAX_QTY_CONSERV
    active_legs: list[dict] = []    # for exact realized equity & margin release on leg close
    active_slots: list[dict] = []   # one slot per accepted single or atomic pair
    accepted: list[dict] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    brake_on = False
    skipped = 0
    qty_sum = 0
    n_acc_events = 0

    for grp in events:
        ets = min(x["entry_ts"] for x in grp)
        # Release closed legs accurately
        still_legs = []
        for a in active_legs:
            if a["exit_ts"] <= ets:
                realized_eq += a["pnl_scaled"]
                if realized_eq > peak_eq:
                    peak_eq = realized_eq
            else:
                still_legs.append(a)
        active_legs = still_legs
        active_slots = [sl for sl in active_slots if sl["exit_ts"] > ets]

        cur_dd_pct = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
        if dd_brake_pct > 0.0:
            if not brake_on and cur_dd_pct >= dd_brake_pct:
                brake_on = True
            elif brake_on and cur_dd_pct <= dd_resume_pct:
                brake_on = False

        t0 = grp[0]
        fam = t0.get("family", "")
        bkt = FAM_BUCKET.get(fam, "Trend_BO")
        is_pair = len(grp) > 1 or bool(t0.get("pair_key", ""))
        sec = "Spread" if is_pair else mp.CAND13_SPECS[t0["symbol"]][5]

        if brake_on and brake_mode == "pause_addons" and fam not in CORE_FAMS:
            skipped += 1
            continue
        if brake_on and brake_mode == "skip_all":
            skipped += 1
            continue

        if max_total_open > 0 and len(active_slots) >= max_total_open:
            skipped += 1
            continue

        if not is_pair:
            sym = t0["symbol"]
            sym_cap = max_per_sym_map.get(sym, max_per_sym) if max_per_sym_map else max_per_sym
            if sym_cap > 0 and sum(1 for sl in active_slots if (not sl["is_pair"]) and sl["symbol"] == sym) >= sym_cap:
                skipped += 1
                continue

        if max_sector_map and sec in max_sector_map:
            if sum(1 for sl in active_slots if sl["sector"] == sec) >= max_sector_map[sec]:
                skipped += 1
                continue
        if max_bucket_map and bkt in max_bucket_map:
            if sum(1 for sl in active_slots if sl["bucket"] == bkt) >= max_bucket_map[bkt]:
                skipped += 1
                continue

        risk_1 = sum(abs(x["entry_px"] - x["sl_init"]) * x["dpp_eff"] + x["rt_fee"] for x in grp)
        mg_1 = sum(x["margin_eff"] for x in grp)
        used_mg = sum(a["mg_scaled"] for a in active_legs)
        open_risk = sum(a["risk_scaled"] for a in active_legs)

        if skip_if_over_risk_pct > 0.0 and risk_1 > realized_eq * (skip_if_over_risk_pct / 100.0):
            skipped += 1
            continue

        if target_risk_pct > 0.0:
            eff_rp = target_risk_pct * (0.5 if (brake_on and brake_mode == "half_qty") else 1.0)
            budget = realized_eq * (eff_rp / 100.0)
            raw_q = int(np.floor(budget / max(risk_1, 1e-9)))
            cap_q = min(mq_map.get(x["symbol"], 1) for x in grp)
            qty = 1 if raw_q < 1 else min(cap_q, raw_q)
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

        max_exit = max(x["exit_ts"] for x in grp)
        for x in grp:
            r_leg = abs(x["entry_px"] - x["sl_init"]) * x["dpp_eff"] + x["rt_fee"]
            tc = dict(x)
            tc["pnl_af"] = x["pnl_af"] * qty
            tc["rt_fee"] = x["rt_fee"] * qty
            tc["dpp_eff"] = x["dpp_eff"] * qty
            tc["margin_eff"] = x["margin_eff"] * qty
            accepted.append(tc)
            active_legs.append({
                "exit_ts": x["exit_ts"], "pnl_scaled": tc["pnl_af"],
                "mg_scaled": tc["margin_eff"], "risk_scaled": r_leg * qty,
            })
        active_slots.append({
            "exit_ts": max_exit, "symbol": t0["symbol"], "sector": sec, "bucket": bkt, "is_pair": is_pair,
        })
        qty_sum += qty
        n_acc_events += 1

    r = l10.sim_shared_portfolio(accepted, m1_map, start_bal, span_yrs)
    r["skipped"] = skipped
    r["avg_qty"] = (qty_sum / n_acc_events) if n_acc_events else 0.0
    if return_accepted:
        r["accepted"] = accepted
    return r


def _gather_single_logs(
    sname: str, fam: str, prep: dict, m1: dict, sym: str, cfg: dict, slip: float,
) -> tuple[list[dict], dict[int, list[dict]]]:
    user_lbl, live_sym, _, _, fee, sector = mp.CAND13_SPECS[sym]
    rc = l19a.sim_cand13_one(prep, m1, sym, cfg, FULL_START, FULL_END, slip_ticks=slip, return_trades=True)
    cl = []
    for t in rc["trades_log"]:
        tc = dict(t)
        tc.update(symbol=sym, live_symbol=live_sym, user_label=user_lbl, strat=sname, family=fam,
                  margin_eff=rc["margin_eff"], dpp_eff=rc["dpp_eff"], rt_fee=fee, sector=sector, pair_key="")
        cl.append(tc)
    yl: dict[int, list[dict]] = {}
    for y in YEARS:
        ry = l19a.sim_cand13_one(prep, m1, sym, cfg, *Y_BOUNDS[y], slip_ticks=slip, return_trades=True)
        yt = []
        for t in ry["trades_log"]:
            tc = dict(t)
            tc.update(symbol=sym, live_symbol=live_sym, user_label=user_lbl, strat=sname, family=fam,
                      margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee, sector=sector, pair_key="")
            yt.append(tc)
        yl[y] = yt
    return cl, yl


def _gather_pair_atomic_logs(
    pname: str, pdef: dict, m1_map: dict, slip: float,
) -> tuple[list[dict], dict[int, list[dict]]]:
    sa, sb = pdef["leg_a"], pdef["leg_b"]
    cfg = pdef["cfg"]
    la_lbl, la_live, _, _, fee_a, _ = mp.CAND13_SPECS[sa]
    lb_lbl, lb_live, _, _, fee_b, _ = mp.CAND13_SPECS[sb]

    def _run_slice(t0: int, t1: int, tag_pfx: str) -> list[dict]:
        ra = l19a.sim_cand13_one(pdef["prep_a"], m1_map[sa], sa, cfg, t0, t1, slip_ticks=slip, return_trades=True)
        rb = l19a.sim_cand13_one(pdef["prep_b"], m1_map[sb], sb, cfg, t0, t1, slip_ticks=slip, return_trades=True)
        def _dk(ts: int) -> str:
            return pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d")
        mb = {}
        for tb in rb["trades_log"]:
            dk = _dk(tb["entry_ts"])
            if dk not in mb:
                mb[dk] = tb
        out = []
        for ta in ra["trades_log"]:
            dk = _dk(ta["entry_ts"])
            if dk in mb:
                tb = mb.pop(dk)
                pk = f"{tag_pfx}|{pname}|{dk}"
                tca = dict(ta)
                tca.update(symbol=sa, live_symbol=la_live, user_label=la_lbl, strat=pname, family="R3_SPREAD",
                           margin_eff=ra["margin_eff"], dpp_eff=ra["dpp_eff"], rt_fee=fee_a, sector="Spread", pair_key=pk)
                tcb = dict(tb)
                tcb.update(symbol=sb, live_symbol=lb_live, user_label=lb_lbl, strat=pname, family="R3_SPREAD",
                           margin_eff=rb["margin_eff"], dpp_eff=rb["dpp_eff"], rt_fee=fee_b, sector="Spread", pair_key=pk)
                out.extend([tca, tcb])
        return out

    cl = _run_slice(FULL_START, FULL_END, "F")
    yl = {y: _run_slice(*Y_BOUNDS[y], f"Y{y}") for y in YEARS}
    return cl, yl


def select_from_h1_matrix(
    df_h1: pd.DataFrame, syms: list[str], tier_name: str,
) -> list[dict]:
    """Strictly H1-causal selection from loop20a matrix: at most 1 best H1 variant per (root, family)."""
    t = TIERS[tier_name]
    sym_set = set(syms)
    keep_rows = []
    for _, r in df_h1.iterrows():
        if r["is_pair"] == 1:
            sa, sb = r["root"].split("_")
            if sa not in sym_set or sb not in sym_set:
                continue
        else:
            if r["root"] not in sym_set:
                continue
        if r["tr_h1"] < t["min_tr"] or r["pf_h1_0t"] < t["min_pf0"] or r["pf_h1_2t"] < t["min_pf2"]:
            continue
        if r["h1_green_yrs"] < t["min_grn"] or r["med_sl_h1_usd"] > t["max_sl"]:
            continue
        if t["ex_best_net_pos"] and r["h1_ex_best_net"] <= 0.0:
            continue
        if (not t["ex_best_net_pos"]) and r["h1_ex_best_pf"] < t["ex_best_pf_min"]:
            continue
        keep_rows.append(r.to_dict())
    if not keep_rows:
        return []
    sub = pd.DataFrame(keep_rows).sort_values("h1_score", ascending=False)
    sub = sub.drop_duplicates(subset=["root", "family"], keep="first")
    return sub.to_dict("records")


def eval_portfolio_v4(
    label: str, bname: str, tname: str, mname: str, dep: float, slip: float,
    c_logs: list[dict], y_logs: dict[int, list[dict]], m1_map: dict, mode_kw: dict,
) -> tuple[dict, list[dict]]:
    cp = sim_portfolio_v4(c_logs, m1_map, dep, 9.98, **mode_kw)
    yn, yg, yddu, yddp = [], [], [], []
    grn = srv = so_cnt = skips = h1_grn = 0
    yrows = []
    for y in YEARS:
        yp = sim_portfolio_v4(y_logs[y], m1_map, dep, 1.0, **mode_kw)
        yn.append(yp["net_af"])
        yg.append(yp["total_gain_pct"])
        yddu.append(yp["max_dd_usd"])
        yddp.append(yp["max_dd_pct"])
        skips += yp["skipped"]
        if yp["net_af"] > 0.0:
            grn += 1
            if y <= 2021:
                h1_grn += 1
        if yp["surv"]:
            srv += 1
        so_cnt += yp["stopout"]
        yrows.append({
            "portfolio": label, "basket": bname, "tier": tname, "mode": mname, "dep": dep, "slip": slip,
            "year": y, "trades": yp["trades"], "skipped": yp["skipped"], "pf": yp["pf"],
            "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
            "peak_mg_pct": yp["peak_mg_pct"], "stopout": yp["stopout"],
        })
    bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
    du, dp = int(np.argmax(yddu)), int(np.argmax(yddp))
    fy_tot = 100.0 * sum(yn) / dep
    ex26_tot = 100.0 * sum(yn[:-1]) / dep
    h2_grn = grn - h1_grn
    rec = {
        "label": label, "basket": bname, "tier": tname, "mode": mname, "dep": dep, "slip": slip,
        "tr": cp["trades"], "skipped": skips, "avg_qty": cp["avg_qty"],
        "pf_full": cp["pf"], "pf_h1": cp["pf_h1"], "pf_h2": cp["pf_h2"], "pf_22_25": cp["pf_22_25"],
        "fy_gain": fy_tot, "fy_avg": fy_tot / 9.98, "ex26_fy_gain": ex26_tot,
        "bst_pct": yg[bi], "bst_yr": YEARS[bi], "wst_pct": yg[wi], "wst_yr": YEARS[wi],
        "dd_usd": yddu[du], "dd_usd_yr": YEARS[du], "dd_pct": yddp[dp], "dd_pct_yr": YEARS[dp],
        "grn": grn, "h1_grn": h1_grn, "h2_grn": h2_grn, "srv": srv, "so": so_cnt,
        "c_gain": cp["total_gain_pct"], "c_dd_pct": cp["max_dd_pct"], "c_so": cp["stopout"],
        "ret_dd": (fy_tot / 9.98) / max(yddp[dp], 0.1),
    }
    return rec, yrows


def run_rolling_wf_v4(
    bname: str, syms: list[str], tname: str, max_sl: float,
    preps: dict, catalog: list, spread_defs: dict, m1_map: dict,
    dep: float, mname: str, mode_kw: dict, slip: float = 0.0,
) -> list[dict]:
    """Strict causal rolling 3y->1y walk-forward (train [Y-3, Y) -> test unseen Y, 2020-2026)."""
    rows = []
    sym_set = set(syms)
    for test_yr in range(2020, 2027):
        tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
        tr_s = Y_BOUNDS[tr_yrs[0]][0]
        tr_e = Y_BOUNDS[test_yr][0]
        te_s, te_e = Y_BOUNDS[test_yr]
        cl_te: list[dict] = []
        n_sel = 0

        # Single-symbol candidates
        for s in syms:
            fam_best: dict[str, tuple[float, str, dict, dict]] = {}
            user_lbl, live_sym, _, _, fee, sector = mp.CAND13_SPECS[s]
            for sn, pkey, fam, cfg in catalog:
                p_s = preps[pkey][s]
                r0 = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, tr_s, tr_e, slip_ticks=0.0, return_trades=True)
                if r0["trades"] < 9 or r0["pf_full"] < 1.12:
                    continue
                sl_tr = [abs(t["entry_px"] - t["sl_init"]) * r0["dpp_eff"] + fee for t in r0["trades_log"]]
                if (np.median(sl_tr) if sl_tr else 1e9) > max_sl:
                    continue
                r2 = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, tr_s, tr_e, slip_ticks=2.0)
                if r2["pf_full"] < 1.02:
                    continue
                yg = sum(1 for ty in tr_yrs if l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, *Y_BOUNDS[ty], slip_ticks=0.0)["net_af"] > 0.0)
                if yg < 2:
                    continue
                sc = r2["pf_full"] * min(1.5, np.sqrt(r0["trades"] / 15.0)) * (0.6 + 0.1 * yg)
                if fam not in fam_best or sc > fam_best[fam][0]:
                    fam_best[fam] = (sc, sn, p_s, cfg)
            for fam, (_, sn, p_s, cfg) in fam_best.items():
                n_sel += 1
                rt = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, te_s, te_e, slip_ticks=slip, return_trades=True)
                for t in rt["trades_log"]:
                    tc = dict(t)
                    tc.update(symbol=s, live_symbol=live_sym, user_label=user_lbl, strat=sn, family=fam,
                              margin_eff=rt["margin_eff"], dpp_eff=rt["dpp_eff"], rt_fee=fee, sector=sector, pair_key="")
                    cl_te.append(tc)

        # Spread pairs inside basket
        pair_best: dict[str, tuple[float, str, dict]] = {}
        for pname, pdef in spread_defs.items():
            sa, sb = pdef["leg_a"], pdef["leg_b"]
            if sa not in sym_set or sb not in sym_set:
                continue
            cfg = pdef["cfg"]
            la_lbl, _, _, _, fee_a, _ = mp.CAND13_SPECS[sa]
            lb_lbl, _, _, _, fee_b, _ = mp.CAND13_SPECS[sb]

            def _pair_slice(a: int, b: int, slp: float) -> list[tuple[int, float, float]]:
                ra = l19a.sim_cand13_one(pdef["prep_a"], m1_map[sa], sa, cfg, a, b, slip_ticks=slp, return_trades=True)
                rb = l19a.sim_cand13_one(pdef["prep_b"], m1_map[sb], sb, cfg, a, b, slip_ticks=slp, return_trades=True)
                return l20a._match_pair_trades(ra["trades_log"], ra["dpp_eff"], fee_a, rb["trades_log"], rb["dpp_eff"], fee_b)

            p0 = _pair_slice(tr_s, tr_e, 0.0)
            if len(p0) < 9 or l20a._pf_from_pnls([x[1] for x in p0]) < 1.12:
                continue
            if float(np.median([x[2] for x in p0])) > max_sl:
                continue
            p2 = _pair_slice(tr_s, tr_e, 2.0)
            pf2 = l20a._pf_from_pnls([x[1] for x in p2])
            if pf2 < 1.02:
                continue
            yg = sum(1 for ty in tr_yrs if sum(x[1] for x in _pair_slice(*Y_BOUNDS[ty], 0.0)) > 0.0)
            if yg < 2:
                continue
            sc = pf2 * min(1.5, np.sqrt(len(p0) / 15.0)) * (0.6 + 0.1 * yg)
            pk_root = f"{sa}_{sb}"
            if pk_root not in pair_best or sc > pair_best[pk_root][0]:
                pair_best[pk_root] = (sc, pname, pdef)

        for _, (_, pname, pdef) in pair_best.items():
            n_sel += 1
            sa, sb = pdef["leg_a"], pdef["leg_b"]
            cfg = pdef["cfg"]
            la_lbl, la_live, _, _, fee_a, _ = mp.CAND13_SPECS[sa]
            lb_lbl, lb_live, _, _, fee_b, _ = mp.CAND13_SPECS[sb]
            ra = l19a.sim_cand13_one(pdef["prep_a"], m1_map[sa], sa, cfg, te_s, te_e, slip_ticks=slip, return_trades=True)
            rb = l19a.sim_cand13_one(pdef["prep_b"], m1_map[sb], sb, cfg, te_s, te_e, slip_ticks=slip, return_trades=True)
            def _dk(ts: int) -> str:
                return pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d")
            mb = {}
            for tb in rb["trades_log"]:
                dk = _dk(tb["entry_ts"])
                if dk not in mb:
                    mb[dk] = tb
            for ta in ra["trades_log"]:
                dk = _dk(ta["entry_ts"])
                if dk in mb:
                    tb = mb.pop(dk)
                    pk = f"WF{test_yr}|{pname}|{dk}"
                    tca = dict(ta)
                    tca.update(symbol=sa, live_symbol=la_live, user_label=la_lbl, strat=pname, family="R3_SPREAD",
                               margin_eff=ra["margin_eff"], dpp_eff=ra["dpp_eff"], rt_fee=fee_a, sector="Spread", pair_key=pk)
                    tcb = dict(tb)
                    tcb.update(symbol=sb, live_symbol=lb_live, user_label=lb_lbl, strat=pname, family="R3_SPREAD",
                               margin_eff=rb["margin_eff"], dpp_eff=rb["dpp_eff"], rt_fee=fee_b, sector="Spread", pair_key=pk)
                    cl_te.extend([tca, tcb])

        yp = sim_portfolio_v4(cl_te, m1_map, dep, 1.0, **mode_kw)
        rows.append({
            "basket": bname, "tier": tname, "mode": mname, "dep": dep, "slip": slip,
            "test_yr": test_yr, "n_sel_sleeves": n_sel, "trades": yp["trades"],
            "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_pct": yp["max_dd_pct"], "stopout": yp["stopout"], "surv": yp["surv"],
        })
    return rows


def main():
    t0 = time.time()
    mat_path = RES_DIR / "loop20a_all_sleeves_matrix.csv"
    if not mat_path.exists():
        raise FileNotFoundError(f"Run loop20a first: {mat_path}")
    df_mat = pd.read_csv(mat_path)

    print(f"Building AFF8 frames & loading M1 caches for Phase 16B...", flush=True)
    F = l19a.build_frames_ext(AFF8)
    m1_map = {s: mp.load_m1(s) for s in AFF8}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps, catalog, spread_defs = l20a.build_phase16_preps_and_catalog(F, gmeta, AFF8)
    cat_map = {sn: (pkey, fam, cfg) for sn, pkey, fam, cfg in catalog}
    print(f"Ready in {time.time() - t0:.1f}s", flush=True)

    # Pre-gather trade logs for any sleeve appearing in ANY (basket, tier) selection
    selected_map: dict[tuple[str, str], list[dict]] = {}
    unique_items: dict[str, dict] = {}
    print("\n=== 1. STRICTLY H1-SELECTED SLEEVE SETS (ZERO H2 PEEKING) ===")
    for bname, syms in BASKETS.items():
        for tname in TIERS:
            sel = select_from_h1_matrix(df_mat, syms, tname)
            selected_map[(bname, tname)] = sel
            desc = ", ".join(f"{r['label']}:{r['strat']}" for r in sel)
            print(f"  {bname:<16} | {tname:<12} | n={len(sel):>2}: {desc}")
            for r in sel:
                uid = f"{r['is_pair']}|{r['root']}|{r['strat']}"
                unique_items[uid] = r

    # Cache 0t & 2t logs for all unique selected items (add 1t & 3t later for champions)
    item_logs: dict[tuple[str, float], tuple[list[dict], dict[int, list[dict]]]] = {}

    def ensure_logs(uid: str, r: dict, slip: float) -> tuple[list[dict], dict[int, list[dict]]]:
        key = (uid, slip)
        if key not in item_logs:
            if r["is_pair"] == 1:
                sa, sb = r["root"].split("_")
                ptag = [pt for a, b, pt in l20a.SPREAD_PAIRS if a == sa and b == sb][0]
                pname = f"{r['strat']}_{ptag}"
                item_logs[key] = _gather_pair_atomic_logs(pname, spread_defs[pname], m1_map, slip)
            else:
                pkey, fam, cfg = cat_map[r["strat"]]
                item_logs[key] = _gather_single_logs(r["strat"], fam, preps[pkey][r["root"]], m1_map[r["root"]], r["root"], cfg, slip)
        return item_logs[key]

    print(f"\nCaching 0t & 2t logs for {len(unique_items)} unique selected sleeves...", flush=True)
    for uid, r in unique_items.items():
        ensure_logs(uid, r, 0.0)
        ensure_logs(uid, r, 2.0)

    def combine_logs(sel: list[dict], slip: float) -> tuple[list[dict], dict[int, list[dict]]]:
        cl: list[dict] = []
        yl: dict[int, list[dict]] = {y: [] for y in YEARS}
        for r in sel:
            uid = f"{r['is_pair']}|{r['root']}|{r['strat']}"
            sc, sy = ensure_logs(uid, r, slip)
            cl.extend(sc)
            for y in YEARS:
                yl[y].extend(sy[y])
        return cl, yl

    # 2. Full Sweep: Basket x Tier x Risk Mode x Deposit ($10k / $12.5k / $15k) at 0t & 2t
    all_rows, all_yrows = [], []
    print("\n=== 2. PORTFOLIO SWEEP ($10k / $12.5k / $15k; 0t & 2t SLIPPAGE) ===")
    for bname in BASKETS:
        for tname in TIERS:
            sel = selected_map[(bname, tname)]
            if not sel:
                continue
            c0, y0 = combine_logs(sel, 0.0)
            c2, y2 = combine_logs(sel, 2.0)
            for mname, mkw in RISK_MODES.items():
                for dep in DEPS:
                    dep_tag = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
                    lbl0 = f"{bname}_{tname}_{mname}_{dep_tag}_0t"
                    r0, yr0 = eval_portfolio_v4(lbl0, bname, tname, mname, dep, 0.0, c0, y0, m1_map, mkw)
                    r2, yr2 = eval_portfolio_v4(lbl0.replace("_0t", "_2t"), bname, tname, mname, dep, 2.0, c2, y2, m1_map, mkw)
                    all_rows.extend([r0, r2])
                    all_yrows.extend(yr0 + yr2)

    pdf = pd.DataFrame(all_rows)
    ydf = pd.DataFrame(all_yrows)

    # Print top candidates ranked STRICTLY by SO==0, H1 green, H1 PF_2t (no H2 peeking!)
    # Then separately inspect their untouched H2 & 10/10 outcomes.
    def _show_top(dep_val: float, top_n: int = 12):
        sub0 = pdf[(pdf["dep"] == dep_val) & (pdf["slip"] == 0.0) & (pdf["so"] == 0)].copy()
        sub2 = pdf[(pdf["dep"] == dep_val) & (pdf["slip"] == 2.0) & (pdf["so"] == 0)].copy()
        kcols = ["basket", "tier", "mode"]
        m = sub0.merge(sub2[kcols + ["pf_full", "pf_h1", "pf_h2", "fy_gain", "wst_pct", "dd_pct", "grn", "so"]],
                       on=kcols, suffixes=("_0t", "_2t"))
        if m.empty:
            print(f"  No SO=0 configs at ${int(dep_val):,}")
            return pd.DataFrame()
        # Causal rank: H1 green, H1 PF 2t, low DD_0t
        m_causal = m.sort_values(["h1_grn", "pf_h1_2t", "pf_full_2t"], ascending=[False, False, False])
        print(f"\n--- ${int(dep_val):,} TOP CAUSAL-RANKED (SO=0 at 0t & 2t; sorted by H1_grn, H1_PF_2t) ---")
        for _, x in m_causal.head(top_n).iterrows():
            print(
                f"  {x['basket']:<16} {x['tier']:<12} {x['mode']:<20} | "
                f"0t: G={int(x['grn_0t']):>2}/10(H1={int(x['h1_grn'])}) FY={x['fy_gain_0t']:+6.1f}% Wst={x['wst_pct_0t']:+5.1f}% DD={x['dd_pct_0t']:4.1f}% PF={x['pf_full_0t']:.2f}({x['pf_h1_0t']:.2f}/{x['pf_h2_0t']:.2f}) | "
                f"2t: G={int(x['grn_2t']):>2}/10 FY={x['fy_gain_2t']:+6.1f}% Wst={x['wst_pct_2t']:+5.1f}% DD={x['dd_pct_2t']:4.1f}% PF={x['pf_full_2t']:.2f}"
            )
        # Also report honest max green achieved across ALL SO=0 configs (diagnostic only)
        best10 = m.sort_values(["grn_2t", "grn_0t", "wst_pct_2t", "pf_h2_2t"], ascending=[False, False, False, False]).head(5)
        print(f"  [Diagnostic: Highest G_2t among SO=0 at ${int(dep_val):,}]")
        for _, x in best10.iterrows():
            print(
                f"    {x['basket']:<16} {x['tier']:<12} {x['mode']:<20} | "
                f"0t: G={int(x['grn_0t']):>2}/10 FY={x['fy_gain_0t']:+6.1f}% Wst={x['wst_pct_0t']:+5.1f}% DD={x['dd_pct_0t']:4.1f}% H2={x['pf_h2_0t']:.2f} | "
                f"2t: G={int(x['grn_2t']):>2}/10 FY={x['fy_gain_2t']:+6.1f}% Wst={x['wst_pct_2t']:+5.1f}% DD={x['dd_pct_2t']:4.1f}% H2={x['pf_h2_2t']:.2f}"
            )
        return m

    m_by_dep = {}
    for d in DEPS:
        m_by_dep[d] = _show_top(d, top_n=10)

    # 3. Build stress target list: top 2 causal-ranked + top 2 highest G_2t/G_0t diagnostic at $15k, $12.5k, $10k
    stress_keys: list[tuple[str, str, str, float]] = []
    seen = set()
    for d in [15000.0, 12500.0, 10000.0]:
        m = m_by_dep[d]
        if m.empty:
            continue
        mc_top = m.sort_values(["h1_grn", "pf_h1_2t", "pf_full_2t"], ascending=[False, False, False]).head(2)
        mg_top = m.sort_values(["grn_2t", "grn_0t", "wst_pct_2t", "pf_h2_2t"], ascending=[False, False, False, False]).head(2)
        for df_t in [mc_top, mg_top]:
            for _, x in df_t.iterrows():
                k = (x["basket"], x["tier"], x["mode"], d)
                if k not in seen:
                    seen.add(k)
                    stress_keys.append(k)

    # Ensure 1t & 3t logs exist for stress targets
    slip_rows, mc_rows, wf_rows = [], [], []
    print("\n=== 3. SLIPPAGE LADDER (0t/1t/2t/3t) + YEARLY + MC + ROLLING 3Y->1Y WF ===")
    for bname, tname, mname, dep in stress_keys:
        sel = selected_map[(bname, tname)]
        mkw = RISK_MODES[mname]
        dep_tag = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
        print(f"\n  *** {bname} | {tname} | {mname} | ${int(dep):,} (n_sleeves={len(sel)}) ***")
        for slip in [0.0, 1.0, 2.0, 3.0]:
            ct, yt = combine_logs(sel, slip)
            lbl = f"{bname}_{tname}_{mname}_{dep_tag}_{int(slip)}t"
            rec, yr = eval_portfolio_v4(lbl, bname, tname, mname, dep, slip, ct, yt, m1_map, mkw)
            slip_rows.append(rec)
            if slip in (1.0, 3.0):
                all_yrows.extend(yr)
            ystr = " ".join(f"{x['year']%100:02d}:{x['gain_pct']:+4.0f}%" for x in yr)
            print(
                f"    {int(slip)}t: PF={rec['pf_full']:.2f}({rec['pf_h1']:.2f}/{rec['pf_h2']:.2f}) "
                f"FY={rec['fy_gain']:+6.1f}%({rec['fy_avg']:+5.1f}%/y) ex26={rec['ex26_fy_gain']:+6.1f}% "
                f"B/W={rec['bst_pct']:+4.0f}/{rec['wst_pct']:+4.0f}% DD=${rec['dd_usd']:>5,.0f}/{rec['dd_pct']:4.1f}% "
                f"G={rec['grn']:>2}/10 SO={rec['so']}"
            )
            if slip in (0.0, 2.0):
                print(f"        YRS: {ystr}")

        # 1,000-trial MC (0t & 2t, full & ex-2026)
        for slip in [0.0, 2.0]:
            ct, _ = combine_logs(sel, slip)
            cp_acc = sim_portfolio_v4(ct, m1_map, dep, 9.98, return_accepted=True, **mkw)
            lbl = f"{bname}_{tname}_{mname}_{dep_tag}_{int(slip)}t"
            for ex26 in [False, True]:
                mr = l19b.run_mc_bootstrap(cp_acc["accepted"], dep, lbl, n_trials=1000, seed=42, exclude_2026=ex26)
                mr.update(basket=bname, tier=tname, mode=mname, slip=slip)
                mc_rows.append(mr)
                print(f"    MC {int(slip)}t {'ex26' if ex26 else 'full'}: P5/P50/P95={mr['p5']:+5.1f}/{mr['p50']:+5.1f}/{mr['p95']:+5.1f}% P95DD={mr['p95_dd']:4.1f}% P(neg)={100*mr['p_neg']:4.1f}% P(SO)={100*mr['p_so']:4.1f}%")

        # Rolling 3y->1y WF (0t & 2t)
        max_sl = TIERS[tname]["max_sl"]
        for slip in [0.0, 2.0]:
            wfr = run_rolling_wf_v4(bname, BASKETS[bname], tname, max_sl, preps, catalog, spread_defs, m1_map, dep, mname, mkw, slip=slip)
            wf_rows.extend(wfr)
            wg = sum(1 for x in wfr if x["net_af"] > 0.0)
            ws = sum(1 for x in wfr if x["surv"])
            wtot = sum(x["gain_pct"] for x in wfr)
            ws_str = " ".join(f"{x['test_yr']%100:02d}:{x['gain_pct']:+4.0f}%" for x in wfr)
            print(f"    WF {int(slip)}t (20-26): tot={wtot:+6.1f}% G={wg}/7 S={ws}/7 | {ws_str}")

    # 4. Daily P&L correlation matrix for the highest-ranked $15k candidate
    corr_df = pd.DataFrame()
    if stress_keys:
        b0, t0_n, m0_n, d0 = stress_keys[0]
        sel0 = selected_map[(b0, t0_n)]
        s_map: dict[str, pd.Series] = {}
        for r in sel0:
            uid = f"{r['is_pair']}|{r['root']}|{r['strat']}"
            sc, _ = ensure_logs(uid, r, 0.0)
            if not sc:
                continue
            dt_s = pd.to_datetime([x["exit_ts"] for x in sc], unit="s", utc=True).floor("D")
            s_pnl = pd.Series([x["pnl_af"] for x in sc], index=dt_s).groupby(level=0).sum()
            s_map[f"{r['label']}:{r['strat']}"] = s_pnl
        if s_map:
            corr_df = pd.DataFrame(s_map).fillna(0.0).corr()

    # Save all 6 CSVs & mirror to SCRATCH
    outputs = [
        ("loop20b_portfolios.csv", pdf),
        ("loop20b_yearly.csv", pd.DataFrame(all_yrows)),
        ("loop20b_slippage_ladder.csv", pd.DataFrame(slip_rows)),
        ("loop20b_walkforward.csv", pd.DataFrame(wf_rows)),
        ("loop20b_montecarlo.csv", pd.DataFrame(mc_rows)),
        ("loop20b_corr_matrix.csv", corr_df.reset_index().rename(columns={"index": "sleeve"})),
    ]
    for fn, df_out in outputs:
        df_out.to_csv(RES_DIR / fn, index=False)
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)

    # Check if 10/10 green was achieved at $15k / $12.5k / $10k
    g10 = pdf[(pdf["grn"] == 10) & (pdf["so"] == 0) & (pdf["pf_h2"] >= 1.15)]
    print(f"\n=== 4. 10/10 GREEN CHECK (grn==10, so==0, pf_h2>=1.15) ===")
    print(f"Total rows meeting 10/10 + SO=0 + pf_h2>=1.15: {len(g10)} (0t={int((g10['slip']==0).sum())}, 2t={int((g10['slip']==2).sum())})")
    if not g10.empty:
        print(g10[["basket", "tier", "mode", "dep", "slip", "fy_gain", "wst_pct", "dd_pct", "pf_h1", "pf_h2", "grn", "so"]].head(20).to_string(index=False))

    print(f"\nPhase 16B complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
