#!/usr/bin/env python3
"""SHATrade V2.4c Step 2: Full Shared-Account Validation Suite.

Consumes ONLY research/results/v2_4_step1_frozen_lock.json under locked V2.4c Block 6 rules:
  - Frozen target_risk_pct = 2.25%, fee-inclusive stop_risk_usd = sl_dist + rt_fee
  - Hard single-trade stop cap: 6.0% Slow / 4.0% Fast
  - Symbol-native floor: 0.75 * med_sl_usd (H1 med_sl static; trailing 3y training-window med_sl inside WF!)
  - Zone 3 nearest-integer rounding: max(1, floor(ideal + 0.5))
  - Single-position active-margin cap: 25% of equity (OrderCalcMargin parity incl. crisis multipliers)
  - Pure-Micro ceilings: M6E <= 12, M6A <= 15, M6B <= 15
  - Universal Soft Brake (-8.0% DD, reset -4.0% DD): NEVER pause any sleeve; qty = max(1, qty // 2)
  - Simultaneous 5-cap clamp-to-fit: multi-contract stop cap, 50% margin, 12% open risk,
    4% same-dir USD FX, 4% Ag open risk (+ max 1 Ag open), max_concurrent_same_sym == 1
  - CCompositeStrategy ZT priority: open holds; flat tie-break D_TOM_LS > A_CTA_DON55_B
  - -5.0% Daily Kill, -25.0% Emergency Kill
  - Identical V2.3 Fresh-Year weekly block-bootstrap MC harness (run_fresh_year_mc_v23)

Outputs (under research/results/):
  v2_4_step2_portfolios.csv, v2_4_step2_slippage_ladder.csv,
  v2_4_step2_yearly.csv, v2_4_step2_sleeves_yearly.csv,
  v2_4_step2_sectors.csv, v2_4_step2_corr.csv,
  v2_4_step2_staggered.csv, v2_4_step2_multiregime.csv,
  v2_4_step2_crisis_margin.csv, v2_4_step2_walkforward.csv,
  v2_4_step2_montecarlo.csv, v2_4_step2_zt_tom_stability_tail.csv (if qualified)
"""
from __future__ import annotations

import json
import math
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

import v2_3_6block_engine as eng
import v2_3_step2_h1_selection as s23_2
import v2_3_step3_portfolio as s23_3
import v2_4_6block_engine as v24

DEPS = [15000.0, 12500.0, 10000.0]
SLIPS = [0.0, 1.0, 2.0, 3.0]
STAGGER_STARTS = s23_3.STAGGER_STARTS
REGIME_STARTS = s23_3.REGIME_STARTS
_ts_utc = s23_3._ts_utc
_sector_rows = s23_3._sector_rows
run_fresh_year_mc_v23 = s23_3.run_fresh_year_mc_v23


def _cagr(fin: float, dep: float, span: float) -> float:
    if fin <= 0.0:
        return -100.0
    return 100.0 * ((max(fin, 1.0) / dep) ** (1.0 / max(span, 0.25)) - 1.0)


def _zt_tom_metrics(tl0: list[dict], tl2: list[dict], label: str) -> dict[str, Any]:
    def _seg(tl: list[dict], lo: int, hi: int) -> tuple[int, float, float, int]:
        sub = [t for t in tl if lo <= int(t["entry_ts"]) < hi]
        if not sub:
            return 0, 0.0, 0.0, 0
        arr = np.array([float(t["pnl_af"]) for t in sub], dtype=np.float64)
        gp = float(arr[arr > 0].sum())
        gl = float(-arr[arr <= 0].sum())
        yr_d: dict[int, float] = {}
        for t in sub:
            y = pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year
            if y >= 2017:
                yr_d[y] = yr_d.get(y, 0.0) + float(t["pnl_af"])
        return len(sub), eng._pf(gp, gl), float(arr.sum()), sum(1 for v in yr_d.values() if v > 0.0)

    tr1, pf1_0, net1_0, _ = _seg(tl0, eng.FULL_START, eng.H2_START)
    tr1_2, pf1_2, net1_2, grn1 = _seg(tl2, eng.FULL_START, eng.H2_START)
    tr2, pf2_0, net2_0, _ = _seg(tl0, eng.H2_START, eng.FULL_END)
    tr2_2, pf2_2, net2_2, grn2 = _seg(tl2, eng.H2_START, eng.FULL_END)
    _, pf25_2, _, _ = _seg(tl2, eng.H2_START, eng.Y26_START)
    trf, pff_2, netf_2, grnf = _seg(tl2, eng.FULL_START, eng.FULL_END)
    return dict(
        row_type="STABILITY", perturb=label,
        tr_h1=tr1_2, pf_h1_0t=round(pf1_0, 3), pf_h1_2t=round(pf1_2, 3), net_h1_2t=round(net1_2, 2), h1_grn_2t=grn1,
        tr_h2=tr2_2, pf_h2_0t=round(pf2_0, 3), pf_h2_2t=round(pf2_2, 3), net_h2_2t=round(net2_2, 2),
        pf_22_25_2t=round(pf25_2, 3), h2_grn_2t=grn2,
        tr_full=trf, pf_full_2t=round(pff_2, 3), net_full_2t=round(netf_2, 2),
        n_l_full=sum(1 for t in tl2 if int(t["dir"]) == 1),
        n_s_full=sum(1 for t in tl2 if int(t["dir"]) == -1),
        full10_grn_2t=grnf,
    )


def main() -> None:
    t0 = time.time()
    lock_path = RES_DIR / "v2_4_step1_frozen_lock.json"
    if not lock_path.exists():
        raise FileNotFoundError(f"Missing Step 1 lock JSON: {lock_path}")
    lock = json.loads(lock_path.read_text())
    official_name = str(lock["official_portfolio"])
    ablation_name = lock.get("ablation_portfolio")
    zt_qualified = bool(lock["zt_d_tom_ls_canonical_h1_pass"])
    portfolios: dict[str, list[dict[str, Any]]] = lock["portfolios"]

    all_slv_dicts = list({(x["sym"], x["cfg_id"]): x for sl in portfolios.values() for x in sl}.values())
    used_syms = sorted(list({x["sym"] for x in all_slv_dicts}))
    print(
        f"=== V2.4c STEP 2: Full Validation | official={official_name} | ablation={ablation_name} | zt_tom={zt_qualified} ===",
        flush=True,
    )
    frames, m1_map = eng.load_v23_frames(used_syms)

    # Load full 2016-2026 canonical CME pre-FND TUA if ZT_D_TOM_LS qualified
    tua_canon: dict[str, Any] | None = None
    if zt_qualified:
        tua_canon = v24.load_tua_canonical_cme(max_utc_ts=None)
        for mk, mv in tua_canon["raw_m1_map"].items():
            m1_map[mk] = mv
        print(
            f"  Loaded full canonical CME TUA: d1={len(tua_canon['d1_cme'])} bars, "
            f"kept_m1={tua_canon['kept_m1_total']}, dropped_m1={tua_canon['dropped_m1_total']}, "
            f"contracts={len(tua_canon['contract_list'])}",
            flush=True,
        )

    # D1 high-vol lookup map for crisis_mode="cond_highvol" (uses roll-cleaned ATR for TUA if canonical!)
    d1_hv_map: dict[str, tuple[np.ndarray, np.ndarray]] = {
        s: (
            frames[s]["d1_hv"]["close_ts"].to_numpy(dtype=np.int64),
            frames[s]["d1_hv"]["is_hv"].to_numpy(dtype=np.int8),
        )
        for s in used_syms
    }

    # Build modules & frozen H1 fee-inclusive median stop-dollar map
    built_map: dict[tuple[str, str], dict[str, Any]] = {}
    h1_med_stop_map: dict[tuple[str, str], float] = {}
    for x in all_slv_dicts:
        k = (x["sym"], x["cfg_id"])
        h1_med_stop_map[k] = float(x["h1_med_sl_usd"])
        if x.get("source") != "canonical_cme_prefnd":
            built_map[k] = eng.build_v23_module(x["sym"], frames[x["sym"]], x["spec"])

    # Gather single-contract trade logs per (sym, cfg_id, slip)
    def _gather(slv_cfg: dict[str, Any], slip: float) -> dict[str, Any]:
        k = (slv_cfg["sym"], slv_cfg["cfg_id"])
        rk = int(slv_cfg.get("mod_rank", 1))
        if slv_cfg.get("source") == "canonical_cme_prefnd":
            assert tua_canon is not None
            r_full = v24.run_zt_tom_canonical_sim(
                tua_canon, eng.FULL_START, eng.FULL_END, 15000.0, slip_ticks=slip,
                sl_m=2.0, l_rem=5, s_in=1, s_out=5, hold_bars=7, max_spread_ticks=3.0,
                use_hurricane=True, return_trades=True,
            )
            full_log = [dict(t, mod_rank=rk) for t in r_full["trades_log"]]
            yr_logs: dict[int, list[dict]] = {}
            for y in eng.YEARS_ALL:
                a, e = eng.Y_BOUNDS[y]
                ry = v24.run_zt_tom_canonical_sim(
                    tua_canon, a, e, 15000.0, slip_ticks=slip,
                    sl_m=2.0, l_rem=5, s_in=1, s_out=5, hold_bars=7, max_spread_ticks=3.0,
                    use_hurricane=True, return_trades=True,
                )
                yr_logs[y] = [dict(t, mod_rank=rk) for t in ry["trades_log"]]
            return dict(
                full=full_log, yearly=yr_logs,
                max_fill_delay_s=int(r_full["max_fill_delay_s"]),
                fill_delays_gt60=int(r_full["fill_delays_gt60"]),
                skips_spread=int(r_full["skips_spread"]),
            )
        b = built_map[k]
        m1 = m1_map[slv_cfg["sym"]]
        r_full = eng.run_v23_sim(b, m1, eng.FULL_START, eng.FULL_END, 15000.0, slip, return_trades=True, cap_mode=0)
        full_log = [dict(t, mod_rank=rk) for t in r_full["trades_log"]]
        yr_logs = {}
        for y in eng.YEARS_ALL:
            a, e = eng.Y_BOUNDS[y]
            ry = eng.run_v23_sim(b, m1, a, e, 15000.0, slip, return_trades=True, cap_mode=0)
            yr_logs[y] = [dict(t, mod_rank=rk) for t in ry["trades_log"]]
        return dict(full=full_log, yearly=yr_logs)

    cache: dict[tuple[str, str, float], dict[str, Any]] = {}
    for x in all_slv_dicts:
        for slp in SLIPS:
            cache[(x["sym"], x["cfg_id"], slp)] = _gather(x, slp)
    if zt_qualified:
        e2_zt = cache[("TUA", "ZT_D_TOM_LS", 2.0)]
        print(
            f"  ZT_D_TOM_LS full (2t) canonical: trades={len(e2_zt['full'])}, "
            f"skips_spread={e2_zt['skips_spread']}, max_fill_delay_s={e2_zt['max_fill_delay_s']}, "
            f"fill_delays_gt60={e2_zt['fill_delays_gt60']}",
            flush=True,
        )

    def _combine(slvs: list[dict[str, Any]], slip: float, start_ts: int | None = None) -> tuple[list[dict], dict[int, list[dict]]]:
        c_list: list[dict] = []
        yl: dict[int, list[dict]] = {y: [] for y in eng.YEARS_ALL}
        for x in slvs:
            ent = cache[(x["sym"], x["cfg_id"], slip)]
            for t in ent["full"]:
                if start_ts is None or int(t["entry_ts"]) >= start_ts:
                    c_list.append(t)
            for y in eng.YEARS_ALL:
                yl[y].extend(ent["yearly"][y])
        return c_list, yl

    port_rows, slip_rows, yr_rows, sec_rows, mc_rows = [], [], [], [], []
    stag_rows, reg_rows, crisis_rows, wf_rows, slv_yr_rows = [], [], [], [], []
    corr_saved = False

    # Standalone sleeve yearly breakdown (0t & 2t)
    for slp in (0.0, 2.0):
        for x in all_slv_dicts:
            ent = cache[(x["sym"], x["cfg_id"], slp)]
            for y in eng.YEARS_ALL:
                sub = ent["yearly"][y]
                net = sum(float(t["pnl_af"]) for t in sub)
                gp = sum(float(t["pnl_af"]) for t in sub if t["pnl_af"] > 0)
                gl = -sum(float(t["pnl_af"]) for t in sub if t["pnl_af"] <= 0)
                slv_yr_rows.append(dict(
                    slip=slp, sym=x["sym"], label=x["label"], sector=x["sector"],
                    lane=x["lane"], cfg_id=x["cfg_id"], year=y, trades=len(sub),
                    n_long=sum(1 for t in sub if int(t["dir"]) == 1),
                    n_short=sum(1 for t in sub if int(t["dir"]) == -1),
                    net_af=round(net, 2), pf=round(eng._pf(gp, gl), 3),
                ))
    pd.DataFrame(slv_yr_rows).to_csv(RES_DIR / "v2_4_step2_sleeves_yearly.csv", index=False, lineterminator="\n")

    # Optional +/-20% stability & worst-5 tail audit for newly qualified ZT_D_TOM_LS
    if zt_qualified and tua_canon is not None:
        st_tail_rows: list[dict[str, Any]] = []
        perturbs = [
            ("BASE", dict(sl_m=2.0, l_rem=5)),
            ("sl_m=1.6", dict(sl_m=1.6, l_rem=5)),
            ("sl_m=2.4", dict(sl_m=2.4, l_rem=5)),
            ("l_rem=4", dict(sl_m=2.0, l_rem=4)),
            ("l_rem=6", dict(sl_m=2.0, l_rem=6)),
        ]
        base_tl2: list[dict] = []
        for plbl, pkw in perturbs:
            r0 = v24.run_zt_tom_canonical_sim(tua_canon, eng.FULL_START, eng.FULL_END, 15000.0, 0.0, **pkw, return_trades=True)
            r2 = v24.run_zt_tom_canonical_sim(tua_canon, eng.FULL_START, eng.FULL_END, 15000.0, 2.0, **pkw, return_trades=True)
            if plbl == "BASE":
                base_tl2 = r2["trades_log"]
            st_tail_rows.append(_zt_tom_metrics(r0["trades_log"], r2["trades_log"], plbl))
        for tw in s23_2._tail_wasde_rows("TUA", "ZT_D_TOM_LS", "Slow", base_tl2):
            tw["row_type"] = "TAIL_WORST5"
            st_tail_rows.append(tw)
        pd.DataFrame(st_tail_rows).to_csv(RES_DIR / "v2_4_step2_zt_tom_stability_tail.csv", index=False, lineterminator="\n")

    # Evaluate locked official portfolio first, then optional ablation row
    eval_order = [official_name] + ([ablation_name] if ablation_name else [])
    for pname in eval_order:
        slvs = portfolios[pname]
        is_off = int(pname == official_name)
        # Verify Clean Lane Split (no symbol in both Slow & Fast)
        sym_lanes: dict[str, set[str]] = {}
        for x in slvs:
            sym_lanes.setdefault(x["sym"], set()).add(x["lane"])
        for sym_k, lset in sym_lanes.items():
            assert len(lset) == 1, f"Clean Lane Split violated on {sym_k}: {lset}"

        for dep in DEPS:
            for slp in SLIPS:
                c17, yl = _combine(slvs, slp, start_ts=eng.Y_BOUNDS[2017][0])
                cp17 = v24.sim_v2_4_account_brain(
                    c17, m1_map, dep, 9.98,
                    med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                    return_accepted=True,
                )
                fy_acc, yn, yg, yd = [], [], [], []
                grn10 = so10 = sb_tot = dk_tot = ek_tot = cl_fy = 0
                y16_pct = 0.0
                max_conc = int(cp17["max_concurrent_same_sym"])

                for y in eng.YEARS_ALL:
                    yp = v24.sim_v2_4_account_brain(
                        yl[y], m1_map, dep, 1.0,
                        med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                        return_accepted=True,
                    )
                    max_conc = max(max_conc, int(yp["max_concurrent_same_sym"]))
                    if y == 2016:
                        y16_pct = float(yp["total_gain_pct"])
                    else:
                        fy_acc.extend(yp["accepted"])
                        yn.append(float(yp["net_af"]))
                        yg.append(float(yp["total_gain_pct"]))
                        yd.append(float(yp["max_dd_pct"]))
                        grn10 += int(yp["net_af"] > 0.0)
                        so10 += int(yp["stopout"])
                        sb_tot += int(yp["soft_brake_trips"])
                        dk_tot += int(yp["daily_kill_trips"])
                        ek_tot += int(yp["emerg_kill_trips"])
                        cl_fy += int(yp["clamped_trades"])
                    if slp in (0.0, 2.0) and dep in (15000.0, 12500.0):
                        yr_rows.append(dict(
                            portfolio=pname, is_official=is_off, dep=dep, slip=slp, year=y,
                            is_partial_2016=int(y == 2016), trades=int(yp["trades"]),
                            n_long=int(yp["n_long"]), n_short=int(yp["n_short"]),
                            pf=round(float(yp["pf"]), 3), net_af=round(float(yp["net_af"]), 2),
                            gain_pct=round(float(yp["total_gain_pct"]), 2),
                            max_dd_pct=round(float(yp["max_dd_pct"]), 2),
                            peak_mg_pct=round(float(yp["peak_mg_pct"]), 1),
                            avg_qty=round(float(yp["avg_qty"]), 2),
                            clamped_trades=int(yp["clamped_trades"]),
                            soft_brake_trips=int(yp["soft_brake_trips"]),
                            daily_kill_trips=int(yp["daily_kill_trips"]),
                            emerg_kill_trips=int(yp["emerg_kill_trips"]),
                            stopout=int(yp["stopout"]),
                        ))

                bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
                c17_fin = dep + float(cp17["net_af"])
                c17_cagr = _cagr(c17_fin, dep, 9.98)
                s_row = dict(
                    portfolio=pname, is_official=is_off, dep=dep, slip=slp,
                    tr_17_26=int(cp17["trades"]), tr_per_yr=round(int(cp17["trades"]) / 9.98, 1),
                    n_long=int(cp17["n_long"]), n_short=int(cp17["n_short"]),
                    avg_qty=round(float(cp17["avg_qty"]), 2), peak_qty=int(cp17["peak_qty"]),
                    clamped_trades=int(cp17["clamped_trades"]), fy_clamped_trades=cl_fy,
                    dflat_pct=round(float(cp17["dflat_pct"]), 1),
                    peak_mg_pct=round(float(cp17["peak_mg_pct"]), 1),
                    pf_full=round(float(cp17["pf"]), 3), pf_h1=round(float(cp17["pf_h1"]), 3),
                    pf_h2=round(float(cp17["pf_h2"]), 3), pf_22_25=round(float(cp17["pf_22_25"]), 3),
                    y2016_pct=round(y16_pct, 2),
                    fy_gain_pct=round(100.0 * sum(yn) / dep, 2),
                    ex26_fy_gain_pct=round(100.0 * sum(yn[:-1]) / dep, 2),
                    best_yr=eng.YEARS_FULL[bi], best_pct=round(yg[bi], 2),
                    worst_yr=eng.YEARS_FULL[wi], worst_pct=round(yg[wi], 2),
                    worst_dd_pct=round(max(yd), 2), grn10=grn10, so10=so10,
                    fy_sb_trips=sb_tot, fy_dk_trips=dk_tot, fy_ek_trips=ek_tot,
                    c17_final=round(c17_fin, 2), c17_gain_pct=round(float(cp17["total_gain_pct"]), 2),
                    c17_cagr_pct=round(c17_cagr, 2), c17_dd_pct=round(float(cp17["max_dd_pct"]), 2),
                    c17_so=int(cp17["stopout"]), c17_ek_trips=int(cp17["emerg_kill_trips"]),
                    max_concurrent_same_sym=max_conc,
                )
                slip_rows.append(s_row)
                if slp in (0.0, 2.0):
                    port_rows.append(s_row)

                if slp in (0.0, 2.0) and dep in (15000.0, 12500.0):
                    sec_rows.extend(_sector_rows(pname, dep, slp, "compounded", cp17["accepted"]))
                    sec_rows.extend(_sector_rows(pname, dep, slp, "fresh_year", fy_acc))
                    for wlbl, ypool in (("full_17_26", eng.YEARS_FULL), ("ex26_17_25", eng.YEARS_FULL[:-1])):
                        # Exact V2.3 weekly block-bootstrap MC harness (apples-to-apples Gate #7!)
                        mc = run_fresh_year_mc_v23(fy_acc, dep, ypool, n_trials=1000, seed=42)
                        mc_rows.append(dict(portfolio=pname, is_official=is_off, dep=dep, slip=slp, window=wlbl, **mc))

                    if (not corr_saved) and is_off == 1 and dep == 15000.0 and slp == 2.0:
                        dm_lbl: dict[str, dict[int, float]] = {}
                        for t in cp17["accepted"]:
                            dk = int(t["exit_ts"]) // 86400
                            # Distinct keys so ZT_A_Slow and ZT_D_Slow never collide!
                            lbl = f"{t['label']}_{t['module']}_{t['lane']}"
                            dm_lbl.setdefault(lbl, {})
                            dm_lbl[lbl][dk] = dm_lbl[lbl].get(dk, 0.0) + float(t["pnl_af"])
                        cdf = pd.DataFrame(dm_lbl).fillna(0.0).sort_index()
                        if not cdf.empty:
                            cdf.corr().round(3).to_csv(RES_DIR / "v2_4_step2_corr.csv", lineterminator="\n")
                            corr_saved = True

        # 6 Staggered Same-Window Starts (Aug 2016 .. Oct 2017 -> Dec 2026)
        for dep in (15000.0, 12500.0):
            for slp in (0.0, 2.0):
                tmp_st = []
                for sdate, slbl in STAGGER_STARTS:
                    st_ts = _ts_utc(sdate)
                    span = max(0.5, (eng.FULL_END - st_ts) / (365.25 * 86400.0))
                    c_st, _ = _combine(slvs, slp, start_ts=st_ts)
                    rp = v24.sim_v2_4_account_brain(c_st, m1_map, dep, span, med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map)
                    fin = dep + float(rp["net_af"])
                    cagr = _cagr(fin, dep, span)
                    tmp_st.append(dict(
                        portfolio=pname, is_official=is_off, dep=dep, slip=slp, start_label=slbl, start_date=sdate,
                        span_yrs=round(span, 2), trades=int(rp["trades"]), pf=round(float(rp["pf"]), 3),
                        final_eq=round(fin, 2), cagr_pct=round(cagr, 2),
                        max_dd_pct=round(float(rp["max_dd_pct"]), 2), stopout=int(rp["stopout"]),
                        emerg_trips=int(rp["emerg_kill_trips"]),
                    ))
                med_cagr = float(np.median([x["cagr_pct"] for x in tmp_st]))
                for r in tmp_st:
                    r["med_cagr_pct"] = round(med_cagr, 2)
                    r["rel_dev_pct"] = round(100.0 * (r["cagr_pct"] - med_cagr) / max(abs(med_cagr), 1e-9), 2)
                    r["within_15pct_band"] = int(0.85 * med_cagr <= r["cagr_pct"] <= 1.15 * med_cagr) if med_cagr > 0 else 0
                stag_rows.extend(tmp_st)

        # 4 Multi-Regime Entry Starts (2018, 2019, 2020, 2022 -> Dec 2026)
        for dep in (15000.0, 12500.0):
            for sdate, slbl in REGIME_STARTS:
                st_ts = _ts_utc(sdate)
                span = max(0.5, (eng.FULL_END - st_ts) / (365.25 * 86400.0))
                c_rg, _ = _combine(slvs, 2.0, start_ts=st_ts)
                rp = v24.sim_v2_4_account_brain(c_rg, m1_map, dep, span, med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map)
                fin = dep + float(rp["net_af"])
                reg_rows.append(dict(
                    portfolio=pname, is_official=is_off, dep=dep, slip=2.0, start_label=slbl, start_date=sdate,
                    span_yrs=round(span, 2), trades=int(rp["trades"]), pf=round(float(rp["pf"]), 3),
                    final_eq=round(fin, 2), cagr_pct=round(_cagr(fin, dep, span), 2),
                    max_dd_pct=round(float(rp["max_dd_pct"]), 2), stopout=int(rp["stopout"]),
                ))

        # Crisis Margin Stress (1.25x OVN + 2.0x Fast Day): cond_highvol AND full_10y
        for dep in (15000.0, 12500.0):
            c17_2, yl_2 = _combine(slvs, 2.0, start_ts=eng.Y_BOUNDS[2017][0])
            for cmode in ("cond_highvol", "full_10y"):
                cp = v24.sim_v2_4_account_brain(
                    c17_2, m1_map, dep, 9.98,
                    med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                    crisis_mode=cmode,
                )
                so_fy = 0
                pk_mg_fy = 0.0
                for y in eng.YEARS_FULL:
                    yp = v24.sim_v2_4_account_brain(
                        yl_2[y], m1_map, dep, 1.0,
                        med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                        crisis_mode=cmode,
                    )
                    so_fy += int(yp["stopout"])
                    pk_mg_fy = max(pk_mg_fy, float(yp["peak_mg_pct"]))
                fin = dep + float(cp["net_af"])
                crisis_rows.append(dict(
                    portfolio=pname, is_official=is_off, dep=dep, slip=2.0, crisis_mode=cmode,
                    trades=int(cp["trades"]), pf=round(float(cp["pf"]), 3),
                    c17_final=round(fin, 2), c17_cagr_pct=round(_cagr(fin, dep, 9.98), 2),
                    c17_dd_pct=round(float(cp["max_dd_pct"]), 2),
                    c17_peak_mg_pct=round(float(cp["peak_mg_pct"]), 1),
                    c17_so=int(cp["stopout"]), fy_so_total=so_fy, fy_peak_mg_pct=round(pk_mg_fy, 1),
                    clamped_trades=int(cp["clamped_trades"]),
                    margin_cap_skips=int(cp["skip_counts"].get("margin_cap", 0)),
                ))

        # 7-Year Rolling Walk-Forward (2020-2026) with ZERO Future med_sl Leakage!
        for slp in (0.0, 2.0):
            for test_yr in range(2020, 2027):
                tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
                oos_tr: list[dict] = []
                wf_med_map: dict[tuple[str, str], float] = {}
                n_picked = 0
                for x in slvs:
                    e0 = cache[(x["sym"], x["cfg_id"], 0.0)]["yearly"]
                    e2 = cache[(x["sym"], x["cfg_id"], 2.0)]["yearly"]
                    es = cache[(x["sym"], x["cfg_id"], slp)]["yearly"]
                    if sum(len(e0[ty]) for ty in tr_yrs) < 9 or any(len(e0[ty]) == 0 for ty in tr_yrs):
                        continue
                    n0 = np.array([sum(float(t["pnl_af"]) for t in e0[ty]) for ty in tr_yrs], dtype=np.float64)
                    n2 = np.array([sum(float(t["pnl_af"]) for t in e2[ty]) for ty in tr_yrs], dtype=np.float64)
                    if int((n0 > 0.0).sum()) < 2 or float(n0.sum()) <= 0.0 or float(n2.sum()) <= 0.0:
                        continue
                    # Compute med_sl STRICTLY from trailing 3y training window (fee-inclusive stop_risk_usd!)
                    tr_sl = [
                        abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"])
                        for ty in tr_yrs for t in e2[ty]
                    ]
                    if tr_sl:
                        wf_med_map[(x["sym"], x["cfg_id"])] = float(np.median(tr_sl))
                    n_picked += 1
                    oos_tr.extend(es[test_yr])
                rp = v24.sim_v2_4_account_brain(oos_tr, m1_map, 15000.0, 1.0, med_stop_map=wf_med_map, d1_hv_map=d1_hv_map)
                wf_rows.append(dict(
                    portfolio=pname, is_official=is_off, dep=15000.0, slip=slp, test_yr=test_yr,
                    n_sel_sleeves=n_picked, trades=int(rp["trades"]),
                    pf=round(float(rp["pf"]), 3), net_af=round(float(rp["net_af"]), 2),
                    gain_pct=round(float(rp["total_gain_pct"]), 2),
                    max_dd_pct=round(float(rp["max_dd_pct"]), 2), stopout=int(rp["stopout"]),
                ))

    if not corr_saved:
        pd.DataFrame().to_csv(RES_DIR / "v2_4_step2_corr.csv", lineterminator="\n")

    df_p = pd.DataFrame(port_rows)
    df_sl = pd.DataFrame(slip_rows)
    df_y = pd.DataFrame(yr_rows)
    df_sec = pd.DataFrame(sec_rows)
    df_st = pd.DataFrame(stag_rows)
    df_rg = pd.DataFrame(reg_rows)
    df_cr = pd.DataFrame(crisis_rows)
    df_wf = pd.DataFrame(wf_rows)
    df_mc = pd.DataFrame(mc_rows)

    df_p.to_csv(RES_DIR / "v2_4_step2_portfolios.csv", index=False, lineterminator="\n")
    df_sl.to_csv(RES_DIR / "v2_4_step2_slippage_ladder.csv", index=False, lineterminator="\n")
    df_y.to_csv(RES_DIR / "v2_4_step2_yearly.csv", index=False, lineterminator="\n")
    df_sec.to_csv(RES_DIR / "v2_4_step2_sectors.csv", index=False, lineterminator="\n")
    df_st.to_csv(RES_DIR / "v2_4_step2_staggered.csv", index=False, lineterminator="\n")
    df_rg.to_csv(RES_DIR / "v2_4_step2_multiregime.csv", index=False, lineterminator="\n")
    df_cr.to_csv(RES_DIR / "v2_4_step2_crisis_margin.csv", index=False, lineterminator="\n")
    df_wf.to_csv(RES_DIR / "v2_4_step2_walkforward.csv", index=False, lineterminator="\n")
    df_mc.to_csv(RES_DIR / "v2_4_step2_montecarlo.csv", index=False, lineterminator="\n")

    print(f"\n=== V2.4c STEP 2 SUMMARY ({time.time() - t0:.1f}s) — SLIPPAGE LADDER ($15k/$12.5k/$10k) ===")
    cols = ["portfolio", "dep", "slip", "tr_17_26", "avg_qty", "peak_qty", "pf_full", "pf_h1", "pf_h2", "fy_gain_pct", "grn10", "so10", "c17_final", "c17_cagr_pct", "c17_dd_pct", "c17_so", "max_concurrent_same_sym"]
    print(df_sl[cols].to_string(index=False))

    print("\n=== STAGGERED 6 STARTS ($15k, 2t) ===")
    print(df_st[(df_st["dep"] == 15000.0) & (df_st["slip"] == 2.0)].to_string(index=False))

    print("\n=== MULTI-REGIME 4 STARTS ($15k, 2t) ===")
    print(df_rg[df_rg["dep"] == 15000.0].to_string(index=False))

    print("\n=== CRISIS MARGIN STRESS ($15k & $12.5k, 2t) ===")
    print(df_cr.to_string(index=False))

    print("\n=== SECTORS ($15k, 2t, FRESH_YEAR & COMPOUNDED) ===")
    print(df_sec[(df_sec["dep"] == 15000.0) & (df_sec["slip"] == 2.0)].to_string(index=False))

    print("\n=== MONTE CARLO ($15k, 2t) ===")
    print(df_mc[(df_mc["dep"] == 15000.0) & (df_mc["slip"] == 2.0)].to_string(index=False))

    print("\n=== WALK-FORWARD ($15k, 2t) ===")
    for pn in eval_order:
        s = df_wf[(df_wf["portfolio"] == pn) & (df_wf["slip"] == 2.0)]
        print(f"  {pn}: grn={(s['net_af']>0).sum()}/{len(s)} sum=${s['net_af'].sum():,.0f} | " + " ".join(f"{int(r.test_yr)}:{r.gain_pct:+.1f}%" for _, r in s.iterrows()))


if __name__ == "__main__":
    main()
