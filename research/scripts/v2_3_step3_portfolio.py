#!/usr/bin/env python3
"""SHATrade V2.3 / V2.3a Step 3: Single-Shot Untouched H2 Shared-Account Validation.

Consumes ONLY research/results/v2_3_step2_frozen_selection.json under locked Block 6 rules:
  - Frozen target_risk_pct = 1.75%, 3-Zone Volatility Sizing
  - Hard single-trade stop cap: 5.0% Slow / 3.0% Fast
  - Pure-Micro ceilings: M6E <= 12, M6A <= 15, M6B <= 15 (zero switching)
  - Caps: 50% margin, 10% combined open risk, 4% same-dir USD FX,
          3.5% Ag open risk + max 1 open Ag trade, max_concurrent_same_sym == 1
  - ZT priority: open holds; flat tie-break D_TOM_LS > A_CTA_DON55_B
  - Brakes: -8% Soft Brake (pause Fast/secondary + qty=1 until -4%),
            -5% Daily Kill, -25% Emergency Kill

Outputs (under research/results/):
  v2_3_step3_portfolios.csv, v2_3_step3_slippage_ladder.csv,
  v2_3_step3_yearly.csv, v2_3_step3_sleeves_yearly.csv,
  v2_3_step3_sectors.csv, v2_3_step3_corr.csv,
  v2_3_step3_staggered.csv, v2_3_step3_multiregime.csv,
  v2_3_step3_crisis_margin.csv, v2_3_step3_walkforward.csv,
  v2_3_step3_montecarlo.csv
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

import v2_3_6block_engine as eng

DEPS = [15000.0, 12500.0, 10000.0]
SLIPS = [0.0, 1.0, 2.0, 3.0]
STAGGER_STARTS = [
    ("2016-08-01", "2016-08"),
    ("2016-10-01", "2016-10"),
    ("2017-01-01", "2017-01"),
    ("2017-04-01", "2017-04"),
    ("2017-07-01", "2017-07"),
    ("2017-10-01", "2017-10"),
]
REGIME_STARTS = [
    ("2018-01-01", "2018"),
    ("2019-01-01", "2019"),
    ("2020-01-01", "2020"),
    ("2022-01-01", "2022"),
]


def _ts_utc(s: str) -> int:
    return int((pd.Timestamp(s, tz="UTC") - eng.EPOCH_UTC) // pd.Timedelta("1s"))


def run_fresh_year_mc_v23(
    fy_accepted: list[dict],
    dep: float,
    years_pool: list[int],
    n_trials: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """1,000-trial weekly block-bootstrap MC on disjoint fresh-deposit $dep years."""
    week_keys = [(y, w) for y in years_pool for w in range(1, 53)]
    wk_pnl = {k: 0.0 for k in week_keys}
    wk_sym_mg: dict[tuple[int, int], dict[str, float]] = {k: {} for k in week_keys}
    wk_min_eq_drop = {k: 0.0 for k in week_keys}

    for t in fy_accepted:
        x_dt = eng.EPOCH_UTC + pd.Timedelta(seconds=int(t["exit_ts"]))
        iso = x_dt.isocalendar()
        k = (int(iso.year), min(52, int(iso.week)))
        if k in wk_pnl:
            pnl = float(t["pnl_af"])
            wk_pnl[k] += pnl
            sym_k = str(t["symbol"])
            wk_sym_mg[k][sym_k] = max(wk_sym_mg[k].get(sym_k, 0.0), float(t["margin_eff"]))
            if pnl < 0.0:
                wk_min_eq_drop[k] += pnl

    pnl_arr = np.array([wk_pnl[k] for k in week_keys], dtype=np.float64)
    mg_arr = np.array([sum(wk_sym_mg[k].values()) for k in week_keys], dtype=np.float64)
    drp_arr = np.array([wk_min_eq_drop[k] for k in week_keys], dtype=np.float64)
    n_wks = len(week_keys)
    if n_wks < 10:
        return dict(p_green_pct=0.0, p_so_pct=0.0, p05_ret_pct=0.0, p50_ret_pct=0.0, p95_ret_pct=0.0, p50_dd_pct=0.0, p95_dd_pct=0.0)

    # 4-week block bootstrap (13 blocks x 4 weeks = 52 weeks per synthetic year)
    rng = np.random.default_rng(seed)
    blk = 4
    n_blk = 13
    rets = np.empty(n_trials, dtype=np.float64)
    dds = np.empty(n_trials, dtype=np.float64)
    sos = 0

    for i in range(n_trials):
        starts = rng.integers(0, n_wks, size=n_blk)
        idx = np.concatenate([(np.arange(blk) + s) % n_wks for s in starts])
        p_seq = pnl_arr[idx]
        m_seq = mg_arr[idx]
        d_seq = drp_arr[idx]
        eq_seq = dep + np.cumsum(p_seq)
        worst_seq = eq_seq - p_seq + d_seq  # intrablock trough conservative check
        worst_eq = np.minimum(eq_seq, worst_seq)
        pk = np.maximum.accumulate(np.maximum(dep, eq_seq))
        dd_pct = 100.0 * np.max((pk - worst_eq) / np.maximum(pk, 1e-9))
        if np.any((m_seq > 0.0) & (worst_eq < m_seq)) or float(np.min(eq_seq)) <= 0.0:
            sos += 1
        rets[i] = 100.0 * float(np.sum(p_seq)) / dep
        dds[i] = float(dd_pct)

    return dict(
        p_green_pct=round(100.0 * float(np.mean(rets > 0.0)), 2),
        p_so_pct=round(100.0 * sos / n_trials, 2),
        p05_ret_pct=round(float(np.quantile(rets, 0.05)), 2),
        p50_ret_pct=round(float(np.quantile(rets, 0.50)), 2),
        p95_ret_pct=round(float(np.quantile(rets, 0.95)), 2),
        p50_dd_pct=round(float(np.quantile(dds, 0.50)), 2),
        p95_dd_pct=round(float(np.quantile(dds, 0.95)), 2),
    )


def _sector_rows(pname: str, dep: float, slip: float, scope: str, acc: list[dict]) -> list[dict[str, Any]]:
    rows = []
    tot_net = sum(float(t["pnl_af"]) for t in acc)
    by_sec: dict[str, list[dict]] = {}
    for t in acc:
        by_sec.setdefault(str(t["sector"]), []).append(t)
    pos_tot = sum(max(0.0, sum(float(x["pnl_af"]) for x in ts)) for ts in by_sec.values())
    for sec, ts in sorted(by_sec.items()):
        sn = sum(float(x["pnl_af"]) for x in ts)
        gp = sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] > 0)
        gl = -sum(float(x["pnl_af"]) for x in ts if x["pnl_af"] <= 0)
        ls = [x for x in ts if int(x["dir"]) == 1]
        ss = [x for x in ts if int(x["dir"]) == -1]
        rows.append(dict(
            portfolio=pname, dep=dep, slip=slip, scope=scope, sector=sec,
            trades=len(ts), n_long=len(ls), n_short=len(ss),
            net_long=round(sum(float(x["pnl_af"]) for x in ls), 2),
            net_short=round(sum(float(x["pnl_af"]) for x in ss), 2),
            net_usd=round(sn, 2), pf=round(eng._pf(gp, gl), 3),
            share_total_pct=round(100.0 * sn / tot_net, 1) if abs(tot_net) > 1e-9 else 0.0,
            share_pos_pct=round(100.0 * max(0.0, sn) / pos_tot, 1) if pos_tot > 1e-9 else 0.0,
        ))
    return rows


def main() -> None:
    t0 = time.time()
    f_path = RES_DIR / "v2_3_step2_frozen_selection.json"
    if not f_path.exists():
        raise FileNotFoundError(f"Missing frozen Step 2 selection: {f_path}")
    frozen = json.loads(f_path.read_text())
    portfolios: dict[str, list[dict[str, Any]]] = frozen["portfolios"]
    if not portfolios:
        raise RuntimeError("No frozen portfolios in Step 2 selection JSON!")

    all_slv_dicts = list({(x["sym"], x["cfg_id"]): x for sl in portfolios.values() for x in sl}.values())
    used_syms = sorted(list({x["sym"] for x in all_slv_dicts}))
    print(f"=== V2.3 STEP 3: Shared-Account Validation | portfolios={list(portfolios.keys())} | syms={used_syms} ===", flush=True)
    frames, m1_map = eng.load_v23_frames(used_syms)

    # D1 high-vol lookup map for crisis_mode="cond_highvol"
    d1_hv_map = {
        s: (
            frames[s]["d1_hv"]["close_ts"].to_numpy(dtype=np.int64),
            frames[s]["d1_hv"]["is_hv"].to_numpy(dtype=np.int8),
        )
        for s in used_syms
    }

    # Build modules & H1 median stop dollar map (frozen from Step 2!)
    built_map: dict[tuple[str, str], dict[str, Any]] = {}
    h1_med_stop_map: dict[tuple[str, str], float] = {}
    for x in all_slv_dicts:
        k = (x["sym"], x["cfg_id"])
        built_map[k] = eng.build_v23_module(x["sym"], frames[x["sym"]], x["spec"])
        h1_med_stop_map[k] = float(x["h1_med_sl_usd"])

    # Cache single-contract trade logs per (sym, cfg_id, slip) for continuous + fresh years + staggered starts
    def _gather(slv_cfg: dict[str, Any], slip: float) -> dict[str, Any]:
        k = (slv_cfg["sym"], slv_cfg["cfg_id"])
        b = built_map[k]
        m1 = m1_map[slv_cfg["sym"]]
        rk = int(slv_cfg.get("mod_rank", 1))
        # Full 2016-2026 run (slice by entry_ts for staggered/regime starts!)
        r_full = eng.run_v23_sim(b, m1, eng.FULL_START, eng.FULL_END, 15000.0, slip, return_trades=True, cap_mode=0)
        full_log = [dict(t, mod_rank=rk) for t in r_full["trades_log"]]
        # Fresh independent yearly runs (clean year boundaries, matching V1.4)
        yr_logs: dict[int, list[dict]] = {}
        for y in eng.YEARS_ALL:
            a, e = eng.Y_BOUNDS[y]
            ry = eng.run_v23_sim(b, m1, a, e, 15000.0, slip, return_trades=True, cap_mode=0)
            yr_logs[y] = [dict(t, mod_rank=rk) for t in ry["trades_log"]]
        return dict(full=full_log, yearly=yr_logs)

    cache: dict[tuple[str, str, float], dict[str, Any]] = {}
    for x in all_slv_dicts:
        for slp in SLIPS:
            cache[(x["sym"], x["cfg_id"], slp)] = _gather(x, slp)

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

    def _cagr(fin: float, dep: float, span: float) -> float:
        if fin <= 0.0:
            return -100.0
        return 100.0 * ((max(fin, 1.0) / dep) ** (1.0 / max(span, 0.25)) - 1.0)

    port_rows, slip_rows, yr_rows, sec_rows, mc_rows = [], [], [], [], []
    stag_rows, reg_rows, crisis_rows, wf_rows, slv_yr_rows = [], [], [], [], []
    corr_saved = False

    # Sleeve standalone yearly breakdown (0t & 2t)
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
    pd.DataFrame(slv_yr_rows).to_csv(RES_DIR / "v2_3_step3_sleeves_yearly.csv", index=False, lineterminator="\n")

    for pname, slvs in portfolios.items():
        # Verify Clean Lane Split (no symbol in both Slow & Fast)
        sym_lanes: dict[str, set[str]] = {}
        for x in slvs:
            sym_lanes.setdefault(x["sym"], set()).add(x["lane"])
        for sym_k, lset in sym_lanes.items():
            assert len(lset) == 1, f"Clean Lane Split violated on {sym_k}: {lset}"

        for dep in DEPS:
            for slp in SLIPS:
                c17, yl = _combine(slvs, slp, start_ts=eng.Y_BOUNDS[2017][0])
                cp17 = eng.sim_v2_3_account_brain(
                    c17, m1_map, dep, 9.98,
                    h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                    return_accepted=True,
                )
                fy_acc, yn, yg, yd = [], [], [], []
                grn10 = so10 = sb_tot = dk_tot = ek_tot = 0
                y16_pct = 0.0
                max_conc = int(cp17["max_concurrent_same_sym"])

                for y in eng.YEARS_ALL:
                    yp = eng.sim_v2_3_account_brain(
                        yl[y], m1_map, dep, 1.0,
                        h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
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
                    if slp in (0.0, 2.0) and dep in (15000.0, 12500.0):
                        yr_rows.append(dict(
                            portfolio=pname, dep=dep, slip=slp, year=y,
                            is_partial_2016=int(y == 2016), trades=int(yp["trades"]),
                            n_long=int(yp["n_long"]), n_short=int(yp["n_short"]),
                            pf=round(float(yp["pf"]), 3), net_af=round(float(yp["net_af"]), 2),
                            gain_pct=round(float(yp["total_gain_pct"]), 2),
                            max_dd_pct=round(float(yp["max_dd_pct"]), 2),
                            peak_mg_pct=round(float(yp["peak_mg_pct"]), 1),
                            avg_qty=round(float(yp["avg_qty"]), 2),
                            soft_brake_trips=int(yp["soft_brake_trips"]),
                            daily_kill_trips=int(yp["daily_kill_trips"]),
                            emerg_kill_trips=int(yp["emerg_kill_trips"]),
                            stopout=int(yp["stopout"]),
                        ))

                bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
                c17_fin = dep + float(cp17["net_af"])
                c17_cagr = _cagr(c17_fin, dep, 9.98)
                s_row = dict(
                    portfolio=pname, dep=dep, slip=slp,
                    tr_17_26=int(cp17["trades"]), tr_per_yr=round(int(cp17["trades"]) / 9.98, 1),
                    n_long=int(cp17["n_long"]), n_short=int(cp17["n_short"]),
                    avg_qty=round(float(cp17["avg_qty"]), 2), peak_qty=int(cp17["peak_qty"]),
                    dflat_pct=round(float(cp17["dflat_pct"]), 1),
                    peak_mg_pct=round(float(cp17["peak_mg_pct"]), 1),
                    pf_full=round(float(cp17["pf"]), 3), pf_h1=round(float(cp17["pf_h1"]), 3),
                    pf_h2=round(float(yp_h2 := cp17["pf_h2"]), 3), pf_22_25=round(float(cp17["pf_22_25"]), 3),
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
                        mc = run_fresh_year_mc_v23(fy_acc, dep, ypool, n_trials=1000, seed=42)
                        mc_rows.append(dict(portfolio=pname, dep=dep, slip=slp, window=wlbl, **mc))

                    if (not corr_saved) and dep == 15000.0 and slp == 2.0:
                        dm_lbl: dict[str, dict[int, float]] = {}
                        for t in cp17["accepted"]:
                            dk = int(t["exit_ts"]) // 86400
                            lbl = f"{t['label']}_{t['lane']}"
                            dm_lbl.setdefault(lbl, {})
                            dm_lbl[lbl][dk] = dm_lbl[lbl].get(dk, 0.0) + float(t["pnl_af"])
                        cdf = pd.DataFrame(dm_lbl).fillna(0.0).sort_index()
                        if not cdf.empty:
                            cdf.corr().round(3).to_csv(RES_DIR / "v2_3_step3_corr.csv", lineterminator="\n")
                            corr_saved = True

        # 6 Staggered Same-Window Starts (Aug 2016 .. Oct 2017 -> Dec 2026)
        for dep in (15000.0, 12500.0):
            for slp in (0.0, 2.0):
                tmp_st = []
                for sdate, slbl in STAGGER_STARTS:
                    st_ts = _ts_utc(sdate)
                    span = max(0.5, (eng.FULL_END - st_ts) / (365.25 * 86400.0))
                    c_st, _ = _combine(slvs, slp, start_ts=st_ts)
                    rp = eng.sim_v2_3_account_brain(c_st, m1_map, dep, span, h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map)
                    fin = dep + float(rp["net_af"])
                    cagr = _cagr(fin, dep, span)
                    tmp_st.append(dict(
                        portfolio=pname, dep=dep, slip=slp, start_label=slbl, start_date=sdate,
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
                rp = eng.sim_v2_3_account_brain(c_rg, m1_map, dep, span, h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map)
                fin = dep + float(rp["net_af"])
                reg_rows.append(dict(
                    portfolio=pname, dep=dep, slip=2.0, start_label=slbl, start_date=sdate,
                    span_yrs=round(span, 2), trades=int(rp["trades"]), pf=round(float(rp["pf"]), 3),
                    final_eq=round(fin, 2), cagr_pct=round(_cagr(fin, dep, span), 2),
                    max_dd_pct=round(float(rp["max_dd_pct"]), 2), stopout=int(rp["stopout"]),
                ))

        # Crisis Margin Stress (1.25x OVN + 2.0x Fast Day): cond_highvol AND full_10y
        for dep in (15000.0, 12500.0):
            c17_2, yl_2 = _combine(slvs, 2.0, start_ts=eng.Y_BOUNDS[2017][0])
            for cmode in ("cond_highvol", "full_10y"):
                cp = eng.sim_v2_3_account_brain(
                    c17_2, m1_map, dep, 9.98,
                    h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                    crisis_mode=cmode,
                )
                so_fy = 0
                pk_mg_fy = 0.0
                for y in eng.YEARS_FULL:
                    yp = eng.sim_v2_3_account_brain(
                        yl_2[y], m1_map, dep, 1.0,
                        h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map,
                        crisis_mode=cmode,
                    )
                    so_fy += int(yp["stopout"])
                    pk_mg_fy = max(pk_mg_fy, float(yp["peak_mg_pct"]))
                fin = dep + float(cp["net_af"])
                crisis_rows.append(dict(
                    portfolio=pname, dep=dep, slip=2.0, crisis_mode=cmode,
                    trades=int(cp["trades"]), pf=round(float(cp["pf"]), 3),
                    c17_final=round(fin, 2), c17_cagr_pct=round(_cagr(fin, dep, 9.98), 2),
                    c17_dd_pct=round(float(cp["max_dd_pct"]), 2),
                    c17_peak_mg_pct=round(float(cp["peak_mg_pct"]), 1),
                    c17_so=int(cp["stopout"]), fy_so_total=so_fy, fy_peak_mg_pct=round(pk_mg_fy, 1),
                    margin_cap_skips=int(cp["skip_counts"].get("margin_cap", 0)),
                ))

        # 7-Year Walk-Forward (2020-2026): trailing 3y causal check -> 1y OOS
        for slp in (0.0, 2.0):
            for test_yr in range(2020, 2027):
                tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
                oos_tr: list[dict] = []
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
                    n_picked += 1
                    oos_tr.extend(es[test_yr])
                rp = eng.sim_v2_3_account_brain(oos_tr, m1_map, 15000.0, 1.0, h1_med_stop_map=h1_med_stop_map, d1_hv_map=d1_hv_map)
                wf_rows.append(dict(
                    portfolio=pname, dep=15000.0, slip=slp, test_yr=test_yr,
                    n_sel_sleeves=n_picked, trades=int(rp["trades"]),
                    pf=round(float(rp["pf"]), 3), net_af=round(float(rp["net_af"]), 2),
                    gain_pct=round(float(rp["total_gain_pct"]), 2),
                    max_dd_pct=round(float(rp["max_dd_pct"]), 2), stopout=int(rp["stopout"]),
                ))

    if not corr_saved:
        pd.DataFrame().to_csv(RES_DIR / "v2_3_step3_corr.csv", lineterminator="\n")

    df_p = pd.DataFrame(port_rows)
    df_sl = pd.DataFrame(slip_rows)
    df_y = pd.DataFrame(yr_rows)
    df_sec = pd.DataFrame(sec_rows)
    df_st = pd.DataFrame(stag_rows)
    df_rg = pd.DataFrame(reg_rows)
    df_cr = pd.DataFrame(crisis_rows)
    df_wf = pd.DataFrame(wf_rows)
    df_mc = pd.DataFrame(mc_rows)

    df_p.to_csv(RES_DIR / "v2_3_step3_portfolios.csv", index=False, lineterminator="\n")
    df_sl.to_csv(RES_DIR / "v2_3_step3_slippage_ladder.csv", index=False, lineterminator="\n")
    df_y.to_csv(RES_DIR / "v2_3_step3_yearly.csv", index=False, lineterminator="\n")
    df_sec.to_csv(RES_DIR / "v2_3_step3_sectors.csv", index=False, lineterminator="\n")
    df_st.to_csv(RES_DIR / "v2_3_step3_staggered.csv", index=False, lineterminator="\n")
    df_rg.to_csv(RES_DIR / "v2_3_step3_multiregime.csv", index=False, lineterminator="\n")
    df_cr.to_csv(RES_DIR / "v2_3_step3_crisis_margin.csv", index=False, lineterminator="\n")
    df_wf.to_csv(RES_DIR / "v2_3_step3_walkforward.csv", index=False, lineterminator="\n")
    df_mc.to_csv(RES_DIR / "v2_3_step3_montecarlo.csv", index=False, lineterminator="\n")

    print(f"\n=== V2.3 STEP 3 SUMMARY ({time.time() - t0:.1f}s) — SLIPPAGE LADDER ($15k/$12.5k/$10k) ===")
    cols = ["portfolio", "dep", "slip", "tr_17_26", "tr_per_yr", "n_long", "n_short", "pf_full", "pf_h1", "pf_h2", "fy_gain_pct", "grn10", "so10", "c17_final", "c17_cagr_pct", "c17_dd_pct", "c17_so", "max_concurrent_same_sym"]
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
    for pn in portfolios:
        s = df_wf[(df_wf["portfolio"] == pn) & (df_wf["slip"] == 2.0)]
        print(f"  {pn}: grn={(s['net_af']>0).sum()}/{len(s)} sum=${s['net_af'].sum():,.0f} | " + " ".join(f"{int(r.test_yr)}:{r.gain_pct:+.1f}%" for _, r in s.iterrows()))


if __name__ == "__main__":
    main()
