#!/usr/bin/env python3
"""Phase 10: Independent Fresh-Deposit Yearly Reset (2017-2026), Short-Side Sanity,
Combined Multi-Strategy Shared-Account M1 Portfolios (Full & Micros), and Rolling 3y->1y WF.

Strict rules:
  - Uses upgraded mt5_parity_engine.py (C++20 M1 Model=1 Bid/Ask, start_ts/end_ts, contract_div).
  - Pre-warmed causal indicators from prior history; every Jan 1 starts flat with fresh 5x margin
    deposit, resetting equity/peak/cap/stopout, and closing open trades at last M1 bar < Jan 1.
  - Every table includes Total Gain % (Yrs), Avg/Yr %, and Max DD ($ / %).
  - Outputs:
      scratch/loop10_fresh_year_standalone.csv
      scratch/loop10_portfolio_summary.csv
      scratch/loop10_portfolio_yearly.csv
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRATCH = Path(__file__).parent
sys.path.insert(0, str(SCRATCH))
import mt5_parity_engine as mp
import loop7a_sleeve_opt as l7a
import loop9b_m1_optimize_and_explore as l9b

SYMBOLS = mp.SYMBOLS
YEARS = list(range(2017, 2027))
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"
CME5 = ["GCE", "SIE", "CLE", "NGE", "CPE"]
CME4 = ["GCE", "CLE", "NGE", "CPE"]
MICRO_DIV = {"GCE": 10.0, "SIE": 5.0, "CLE": 10.0, "NGE": 10.0, "CPE": 10.0}

Y_BOUNDS = {
    y: (
        int(pd.Timestamp(f"{y}-01-01", tz="UTC").timestamp()),
        int(pd.Timestamp(f"{y + 1}-01-01", tz="UTC").timestamp()),
    )
    for y in YEARS
}
FULL_START_TS = Y_BOUNDS[2017][0]
FULL_END_TS = Y_BOUNDS[2026][1]
H2_TS = 1640995200
Y26_TS = 1767225600


def _ts_yr_span(start_ts: int, end_ts: int, m1_first: int, m1_last: int) -> float:
    a = max(start_ts, m1_first)
    b = min(end_ts, m1_last)
    return max(0.01, (b - a) / (365.25 * 86400.0)) if b > a else 0.0


def build_strategy_preps(F: dict) -> dict:
    """Build causal full-direction signals & ATR arrays once per (family, symbol)."""
    meta_cache: dict = {}

    def get_meta(key: str, m: pd.DataFrame) -> dict:
        if key not in meta_cache:
            meta_cache[key] = mp.prep_tf_arrays(m)
        return meta_cache[key]

    s1_prep, s2_prep, s3_prep, n1_prep, n3_prep = {}, {}, {}, {}, {}
    for sym in SYMBOLS:
        # S1: H4->M30 causal trendline break (both L & S encoded; dir_mode selects)
        m1f = F["h4_m30_lr3"][sym]
        c = m1f["c"].to_numpy()
        cp = l9b._prev(c)
        hc, hatr, hs200 = m1f["h_c"].to_numpy(), m1f["h_atr"].to_numpy(), m1f["h_sma200"].to_numpy()
        tsup, tres = m1f["h_tl_sup_next"].to_numpy(), m1f["h_tl_res_next"].to_numpy()
        ha_ok = np.isfinite(hatr) & (hatr > 0)
        up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + 0.25 * hatr)
        dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - 0.25 * hatr)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        g_u = np.isfinite(hs200) & (hc > hs200)
        g_d = np.isfinite(hs200) & (hc < hs200)
        sig1 = np.where(g_u & (raw == 1), 1, np.where(g_d & (raw == -1), -1, 0)).astype(np.int8)
        sig1 = np.where(l9b._sess_mask(m1f, "ACT") & l9b._valid_hct_mask(m1f), sig1, 0).astype(np.int8)
        s1_prep[sym] = {"tf_meta": get_meta(f"h4_m30_lr3_{sym}", m1f), "sig": sig1, "atr": hatr, "warm": 205}

        # S2: H4 S/R break cnt>=3
        m2f = F["h4_lr3"][sym]
        srb, srbt = m2f["sr_break"].to_numpy(), m2f["sr_break_cnt"].to_numpy()
        atr2 = m2f["atr"].to_numpy(dtype=np.float64)
        sig2 = np.where((srb != 0) & (srbt >= 3), srb, 0).astype(np.int8)
        s2_prep[sym] = {"tf_meta": get_meta(f"h4_lr3_{sym}", m2f), "sig": sig2, "atr": atr2, "warm": 490}

        # S3: D1->H1 Dip Sniper DKELT15_L (Long-only)
        m3f = F["d1_h1"][sym]
        c3, lclv3, lph3 = m3f["c"].to_numpy(), m3f["clv"].to_numpy(), m3f["prev_h"].to_numpy()
        hc3, hs200_3, hatr3, hk15 = (
            m3f["h_c"].to_numpy(), m3f["h_sma200"].to_numpy(),
            m3f["h_atr"].to_numpy(), m3f["h_kelt15_lo"].to_numpy(),
        )
        sig3 = np.where(
            np.isfinite(hs200_3) & (hc3 > hs200_3) & np.isfinite(hk15) & (hc3 < hk15) &
            (c3 > lph3) & np.isfinite(lclv3) & (lclv3 > 0.2) &
            l9b._sess_mask(m3f, "ACT") & l9b._valid_hct_mask(m3f),
            1, 0,
        ).astype(np.int8)
        s3_prep[sym] = {"tf_meta": get_meta(f"d1_h1_{sym}", m3f), "sig": sig3, "atr": hatr3, "warm": 205}

        # N1: H4 Volatility Squeeze Breakout SQ85 (both L & S encoded; dir_mode selects)
        h4h = pd.Series(m2f["h"].to_numpy(dtype=np.float64))
        h4l = pd.Series(m2f["l"].to_numpy(dtype=np.float64))
        h4c = m2f["c"].to_numpy(dtype=np.float64)
        atr_s = pd.Series(atr2)
        sq = (atr2 / atr_s.rolling(50, min_periods=50).mean().to_numpy()) <= 0.85
        dh20 = h4h.shift(1).rolling(20, min_periods=20).max().to_numpy()
        dl20 = h4l.shift(1).rolling(20, min_periods=20).min().to_numpy()
        vr2 = m2f["vr"].to_numpy(dtype=np.float64)
        s200_2 = m2f["sma200"].to_numpy(dtype=np.float64)
        hv = np.isfinite(vr2) & (vr2 >= 1.2)
        upn = sq & hv & np.isfinite(s200_2) & (h4c > s200_2) & np.isfinite(dh20) & (h4c > dh20)
        dnn = sq & hv & np.isfinite(s200_2) & (h4c < s200_2) & np.isfinite(dl20) & (h4c < dl20)
        sig_n1 = np.where(upn & ~dnn, 1, np.where(dnn & ~upn, -1, 0)).astype(np.int8)
        n1_prep[sym] = {"tf_meta": get_meta(f"h4_lr3_{sym}", m2f), "sig": sig_n1, "atr": atr2, "warm": 490}

        # N3: H1 Asian-Range 00-07 -> 08-16 UTC Breakout (D1_SMA50, VR>=1.2, both L & S encoded)
        sig_n3 = l9b.build_asian_range_sig(m3f, "H1", "h_sma50", True)
        sig_n3 = np.where(l9b._valid_hct_mask(m3f), sig_n3, 0).astype(np.int8)
        n3_prep[sym] = {
            "tf_meta": get_meta(f"d1_h1_{sym}", m3f),
            "sig": sig_n3,
            "atr": m3f["atr"].to_numpy(dtype=np.float64),
            "warm": 205,
        }

    return {"S1": s1_prep, "S2": s2_prep, "S3": s3_prep, "N1": n1_prep, "N3": n3_prep}


# (fam, sl_m, tp_m, hold_b, trail_mode, be_r, trl_m, dir_mode, cap_mode, h1_sel)
STRAT_DEFS = {
    "S1_L":    ("S1", 1.0,  0.0, 96, 3, 1.0, 1.5, 1, "dynamic_eq", ["GCE", "SIE", "CLE", "NGE", "PLE"]),
    "S1_B":    ("S1", 1.0,  0.0, 96, 3, 1.0, 1.2, 0, "dynamic_eq", ["GCE", "CLE", "NGE"]),
    "S2_BASE": ("S2", 2.0,  0.0, 12, 0, 0.0, 0.0, 0, "dynamic_eq", ["GCE", "SIE"]),
    "S2_TRL":  ("S2", 1.5,  0.0, 12, 3, 0.0, 1.0, 0, "dynamic_eq", ["GCE", "SIE"]),
    "S3_NC":   ("S3", 1.25, 2.0, 96, 0, 0.0, 0.0, 1, "none",       ["GCE", "SIE", "CPE", "ZSE", "ZCE"]),
    "S3_C15":  ("S3", 1.25, 1.5, 96, 1, 1.0, 0.0, 1, "dynamic_eq", ["GCE", "SIE"]),
    "N1_L":    ("N1", 2.0,  0.0, 24, 3, 0.0, 1.5, 1, "dynamic_eq", ["GCE", "SIE", "NGE", "CPE", "PLE"]),
    "N3_L":    ("N3", 1.5,  0.0, 12, 0, 0.0, 0.0, 1, "dynamic_eq", ["GCE", "SIE", "NGE", "CPE"]),
}


def run_strat_sym(
    preps: dict,
    m1_map: dict,
    strat_name: str,
    sym: str,
    start_ts: int,
    end_ts: int,
    contract_div: float = 1.0,
    rt_fee: float = mp.RT_FEE_USD,
    dir_override: int | None = None,
    spec_override: tuple | None = None,
) -> tuple[dict, list[dict]]:
    spec = spec_override if spec_override is not None else STRAT_DEFS[strat_name]
    fam, sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, dmode, cap, _ = spec
    if dir_override is not None:
        dmode = dir_override
    pd_s = preps[fam][sym]
    atr = pd_s["atr"]
    r = mp.sim_mt5_parity(
        pd_s["tf_meta"], m1_map[sym], sym, pd_s["sig"],
        sl_m * atr, (tp_m * atr) if tp_m > 0 else None,
        hold_bars=hold_b, risk_pct=15.0, sl_cap_mode=cap,
        spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
        trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
        warmup_bars=pd_s["warm"], dir_mode=dmode,
        start_ts=start_ts, end_ts=end_ts,
        contract_div=contract_div, rt_fee=rt_fee,
        return_trades=True,
    )
    tlog = r.pop("trades_log")
    for t in tlog:
        t["symbol"] = sym
        t["strat"] = strat_name
        t["margin_eff"] = r["margin_eff"]
        t["dpp_eff"] = r["dpp_eff"]
        t["rt_fee"] = rt_fee
    return r, tlog


def sim_shared_portfolio(
    trades: list[dict],
    m1_map: dict,
    start_bal: float,
    span_yrs: float,
) -> dict:
    """Exact M1-bucketed shared-account intrabar worst-case MTM equity simulator."""
    if not trades:
        return {
            "trades": 0, "wr_pct": 0.0, "pf": 0.0, "pf_h1": 0.0, "pf_h2": 0.0, "pf_22_25": 0.0,
            "net_af": 0.0, "start_bal": start_bal, "span_yrs": span_yrs,
            "total_gain_pct": 0.0, "avg_yr_pct": 0.0,
            "max_dd_usd": 0.0, "max_dd_pct": 0.0, "min_eq": start_bal,
            "max_open": 0, "peak_mg_pct": 0.0, "stopout": 0, "surv": 1,
        }

    bad_ts = sum(1 for t in trades if t["entry_ts"] > t["exit_ts"])
    assert bad_ts == 0, f"Found {bad_ts} inverted trade timestamps!"

    h_min = min(t["entry_ts"] for t in trades) // 3600 * 3600
    h_max = max(t["exit_ts"] for t in trades) // 3600 * 3600
    n_hrs = (h_max - h_min) // 3600 + 1

    closed_delta = np.zeros(n_hrs, dtype=np.float64)
    open_float = np.zeros(n_hrs, dtype=np.float64)
    open_pos = np.zeros(n_hrs, dtype=np.int32)
    used_margin = np.zeros(n_hrs, dtype=np.float64)

    gp = gl = gp1 = gl1 = gp2 = gl2 = gp25 = gl25 = 0.0
    wins = 0

    for t in trades:
        sym = t["symbol"]
        m1 = m1_map[sym]
        ts_arr = m1["ts"]
        pt = mp.MT5_SPECS[sym][2]
        d = t["dir"]
        e_ts = t["entry_ts"]
        x_ts = t["exit_ts"]
        epx = t["entry_px"]
        pnl = t["pnl_af"]
        dpp_eff = t["dpp_eff"]
        mg_eff = t["margin_eff"]
        fee = t["rt_fee"]

        if pnl > 0.0:
            wins += 1
            gp += pnl
            if e_ts < H2_TS:
                gp1 += pnl
            else:
                gp2 += pnl
                if e_ts < Y26_TS:
                    gp25 += pnl
        else:
            ap = -pnl
            gl += ap
            if e_ts < H2_TS:
                gl1 += ap
            else:
                gl2 += ap
                if e_ts < Y26_TS:
                    gl25 += ap

        x_hi = (x_ts // 3600 * 3600 - h_min) // 3600
        closed_delta[x_hi] += pnl

        a = int(np.searchsorted(ts_arr, e_ts, side="left"))
        b = int(np.searchsorted(ts_arr, x_ts, side="right"))
        if b > a:
            ts_sl = ts_arr[a:b]
            if d == 1:
                adv = m1["l"][a:b]
            else:
                adv = m1["h"][a:b] + m1["sp_clean"][a:b] * pt
            fl = d * (adv - epx) * dpp_eff - fee
            h_idx = (ts_sl // 3600 * 3600 - h_min) // 3600
            if len(h_idx) == 1:
                ui = int(h_idx[0])
                mf = float(fl[0])
                if ui < x_hi:
                    open_float[ui] += mf
                    open_pos[ui] += 1
                    used_margin[ui] += mg_eff
                elif ui == x_hi:
                    open_float[ui] += min(0.0, mf - pnl)
                    open_pos[ui] += 1
                    used_margin[ui] += mg_eff
            else:
                starts = np.empty(len(h_idx), dtype=np.int64)
                starts[0] = 0
                chg = np.flatnonzero(h_idx[1:] != h_idx[:-1]) + 1
                n_u = 1 + len(chg)
                starts[1:n_u] = chg
                st_u = starts[:n_u]
                u_idx = h_idx[st_u]
                min_fl = np.minimum.reduceat(fl, st_u)
                if u_idx[-1] == x_hi:
                    if n_u > 1:
                        pre = u_idx[:-1]
                        open_float[pre] += min_fl[:-1]
                        open_pos[pre] += 1
                        used_margin[pre] += mg_eff
                    open_float[x_hi] += min(0.0, float(min_fl[-1]) - pnl)
                    open_pos[x_hi] += 1
                    used_margin[x_hi] += mg_eff
                else:
                    mask = u_idx < x_hi
                    ui = u_idx[mask]
                    open_float[ui] += min_fl[mask]
                    open_pos[ui] += 1
                    used_margin[ui] += mg_eff

    closed_eq = start_bal + np.cumsum(closed_delta)
    worst_eq = closed_eq + open_float
    peak_eq = np.maximum.accumulate(np.maximum(start_bal, closed_eq))
    dd_usd_arr = peak_eq - worst_eq
    dd_pct_arr = 100.0 * dd_usd_arr / np.maximum(peak_eq, 1e-9)

    max_dd_usd = float(np.max(dd_usd_arr))
    max_dd_pct = float(np.max(dd_pct_arr))
    min_eq = float(np.min(worst_eq))
    max_open = int(np.max(open_pos))
    pos_m = (open_pos > 0) & (worst_eq > 0.0)
    peak_mg_pct = float(np.max(100.0 * used_margin[pos_m] / worst_eq[pos_m])) if np.any(pos_m) else 0.0
    stopout = int(np.any(worst_eq < used_margin) or np.any(worst_eq <= 0.0))

    net_af = float(sum(t["pnl_af"] for t in trades))
    gain_pct = 100.0 * net_af / start_bal if start_bal > 0 else 0.0
    avg_yr_pct = gain_pct / span_yrs if span_yrs > 0 else 0.0

    return {
        "trades": len(trades),
        "wr_pct": 100.0 * wins / len(trades),
        "pf": mp._pf(gp, gl),
        "pf_h1": mp._pf(gp1, gl1),
        "pf_h2": mp._pf(gp2, gl2),
        "pf_22_25": mp._pf(gp25, gl25),
        "net_af": net_af,
        "start_bal": start_bal,
        "span_yrs": span_yrs,
        "total_gain_pct": gain_pct,
        "avg_yr_pct": avg_yr_pct,
        "max_dd_usd": max_dd_usd,
        "max_dd_pct": max_dd_pct,
        "min_eq": min_eq,
        "max_open": max_open,
        "peak_mg_pct": peak_mg_pct,
        "stopout": stopout,
        "surv": 1 - stopout,
    }


def main():
    t0 = time.time()
    print("Loading frames & M1 caches...", flush=True)
    F = l7a.build_all_frames()
    m1_map = {s: mp.load_m1(s) for s in SYMBOLS}
    preps = build_strategy_preps(F)
    m1_bounds = {s: (int(m1_map[s]["ts"][0]), int(m1_map[s]["ts"][-1])) for s in SYMBOLS}
    print(f"Loaded in {time.time() - t0:.1f}s", flush=True)

    # Sanity self-check: sim_shared_portfolio net_af matches C++ exact on single-symbol S2_TRL GCE
    r_chk, l_chk = run_strat_sym(preps, m1_map, "S2_TRL", "GCE", FULL_START_TS, FULL_END_TS)
    sp_chk = sim_shared_portfolio(l_chk, m1_map, r_chk["start_bal"], r_chk["span_yrs"])
    err_net = abs(sp_chk["net_af"] - r_chk["net_af"])
    assert err_net < 0.01, f"Shared portfolio net_af mismatch: {err_net}"
    print(f"SELFTEST sim_shared_portfolio GCE S2_TRL: net=${sp_chk['net_af']:,.2f} (diff=${err_net:.6f}), "
          f"M1-hr DD=${sp_chk['max_dd_usd']:,.0f}/{sp_chk['max_dd_pct']:.1f}% vs C++ DD=${r_chk['eq_dd_usd']:,.0f}/{r_chk['eq_dd_pct']:.1f}%",
          flush=True)

    # ── PART A: Standalone Continuous (2017-2026) vs Fresh-Deposit Every Year ──
    t1 = time.time()
    cont_sym_res: dict[tuple[str, str], dict] = {}
    cont_sym_logs: dict[tuple[str, str], list[dict]] = {}
    fy_sym_res: dict[tuple[str, str, int], dict] = {}
    fy_sym_logs: dict[tuple[str, str, int], list[dict]] = {}
    fy_rows = []

    for sname in STRAT_DEFS:
        for sym in SYMBOLS:
            rc, lc = run_strat_sym(preps, m1_map, sname, sym, FULL_START_TS, FULL_END_TS)
            cont_sym_res[(sname, sym)] = rc
            cont_sym_logs[(sname, sym)] = lc
            for y in YEARS:
                ys, ye = Y_BOUNDS[y]
                ry, ly = run_strat_sym(preps, m1_map, sname, sym, ys, ye)
                fy_sym_res[(sname, sym, y)] = ry
                fy_sym_logs[(sname, sym, y)] = ly
                active_y = _ts_yr_span(ys, ye, m1_bounds[sym][0], m1_bounds[sym][1]) > 0.25
                fy_rows.append({
                    "strat": sname, "symbol": sym, "year": y, "active": int(active_y),
                    "start_bal": ry["start_bal"], "span_yrs": ry["span_yrs"],
                    "trades": ry["trades"], "wr_pct": ry["wr_pct"], "pf": ry["pf_full"],
                    "net_af": ry["net_af"], "gain_pct": ry["total_gain_pct"],
                    "eq_dd_usd": ry["eq_dd_usd"], "eq_dd_pct": ry["eq_dd_pct"],
                    "min_eq": ry["min_eq"], "surv": ry["surv"],
                    "skips_size": ry["skips_size"], "skips_spread": ry["skips_spread"],
                })

    fy_df = pd.DataFrame(fy_rows)
    fy_df.to_csv(SCRATCH / "loop10_fresh_year_standalone.csv", index=False)
    print(f"Part A ran {len(fy_df)} fresh-year + {len(cont_sym_res)} continuous runs in {time.time() - t1:.1f}s\n", flush=True)

    print("=== PART A1: STANDALONE CONTINUOUS (2017-2026) vs FRESH-DEPOSIT EVERY YEAR ===")
    hdr = (f"{'Strat':<8} {'Scope':<7} | {'Dep':>8} | {'Cont Net':>10} {'Gain%(Yrs)':>13} {'Avg/Yr':>7} {'ContDD($/%)':>16} {'CS':>2} | "
           f"{'FY Tot%':>8} {'FY Avg%':>8} {'MedYr%':>7} {'WstYr%':>7} {'BstYr%':>7} {'WstYrDD($/%)':>16} {'Grn':>5} {'Srv':>5}")
    print(hdr)
    print("-" * len(hdr))

    for sname, spec in STRAT_DEFS.items():
        h1_sel = spec[9]
        for sc_name, syms in [("ALL8", SYMBOLS), ("H1-SEL", h1_sel), ("GCE", ["GCE"]), ("SIE", ["SIE"])]:
            dep = sum(5.0 * mp.MT5_SPECS[s][5] for s in syms)
            # Continuous via exact shared-account M1-bucket simulator
            c_logs = [t for s in syms for t in cont_sym_logs[(sname, s)]]
            c_span = max(_ts_yr_span(FULL_START_TS, FULL_END_TS, m1_bounds[s][0], m1_bounds[s][1]) for s in syms)
            c_res = sim_shared_portfolio(c_logs, m1_map, dep, c_span)
            c_surv = c_res["surv"] if len(syms) == 1 else sum(cont_sym_res[(sname, s)]["surv"] for s in syms)
            c_surv_s = f"{c_surv}" if len(syms) == 1 else f"{c_surv}/{len(syms)}"

            # Fresh-Year (10 independent accounts, each starting with fresh dep on Jan 1)
            yr_gains, yr_dds_u, yr_dds_p, yr_nets, yr_survs = [], [], [], [], []
            for y in YEARS:
                ys, ye = Y_BOUNDS[y]
                y_logs = [t for s in syms for t in fy_sym_logs[(sname, s, y)]]
                y_span = max(_ts_yr_span(ys, ye, m1_bounds[s][0], m1_bounds[s][1]) for s in syms)
                yr_p = sim_shared_portfolio(y_logs, m1_map, dep, y_span)
                yr_nets.append(yr_p["net_af"])
                yr_gains.append(yr_p["total_gain_pct"])
                yr_dds_u.append(yr_p["max_dd_usd"])
                yr_dds_p.append(yr_p["max_dd_pct"])
                yr_survs.append(yr_p["surv"])
            tot_fy_gain = 100.0 * sum(yr_nets) / dep
            # Average per active year (exact span sum ~ 9.98y)
            tot_span = sum(max(_ts_yr_span(Y_BOUNDS[y][0], Y_BOUNDS[y][1], m1_bounds[s][0], m1_bounds[s][1]) for s in syms) for y in YEARS)
            avg_fy_yr = tot_fy_gain / tot_span
            w_idx = int(np.argmax(yr_dds_p))
            grn = sum(1 for g in yr_gains if g > 0)
            srv = sum(yr_survs)
            print(
                f"{sname:<8} {sc_name:<7} | ${dep:>7,.0f} | ${c_res['net_af']:>9,.0f} {c_res['total_gain_pct']:+6.1f}%({c_span:4.1f}y) {c_res['avg_yr_pct']:+6.1f}% "
                f"${c_res['max_dd_usd']:>7,.0f}/{c_res['max_dd_pct']:4.1f}% {c_surv_s:>3} | "
                f"{tot_fy_gain:+7.1f}% {avg_fy_yr:+7.1f}% {np.median(yr_gains):+6.1f}% {min(yr_gains):+6.1f}% {max(yr_gains):+6.1f}% "
                f"${yr_dds_u[w_idx]:>7,.0f}/{yr_dds_p[w_idx]:4.1f}% {grn:>2}/10 {srv:>2}/10"
            )

    print("\n=== PART A2: YEAR-BY-YEAR FRESH-DEPOSIT MATRIX (% GAIN / MAX DD%) — H1-SEL BASKETS ===")
    y_hdr = f"{'Strat (H1-SEL)':<16} | " + " | ".join(f"{y:^11}" for y in YEARS)
    print(y_hdr)
    print("-" * len(y_hdr))
    for sname, spec in STRAT_DEFS.items():
        syms = spec[9]
        dep = sum(5.0 * mp.MT5_SPECS[s][5] for s in syms)
        cells = []
        for y in YEARS:
            ys, ye = Y_BOUNDS[y]
            y_logs = [t for s in syms for t in fy_sym_logs[(sname, s, y)]]
            yr_p = sim_shared_portfolio(y_logs, m1_map, dep, 1.0)
            so = "*" if yr_p["stopout"] else " "
            cells.append(f"{yr_p['total_gain_pct']:+5.0f}/{yr_p['max_dd_pct']:2.0f}%{so}")
        print(f"{sname:<16} | " + " | ".join(f"{c:>11}" for c in cells))

    print("\n=== PART A3: YEAR-BY-YEAR FRESH-DEPOSIT MATRIX (% GAIN / MAX DD%) — GCE ALONE ($30,340/yr) ===")
    print(y_hdr)
    print("-" * len(y_hdr))
    for sname in STRAT_DEFS:
        cells = []
        for y in YEARS:
            ry = fy_sym_res[(sname, "GCE", y)]
            so = "*" if ry["surv"] == 0 else " "
            cells.append(f"{ry['total_gain_pct']:+5.0f}/{ry['eq_dd_pct']:2.0f}%{so}")
        print(f"{sname:<16} | " + " | ".join(f"{c:>11}" for c in cells))

    print("\n=== PART A4: CLE ACTIVE YEARS ONLY (2021-2026, 6 FULL YEARS — NO PRE-2020 $0 AVERAGING) ===")
    for sname in ["S1_L", "S1_B", "S2_TRL", "S3_NC", "N1_L", "N3_L"]:
        cle_y = [fy_sym_res[(sname, "CLE", y)] for y in range(2021, 2027)]
        tot_g = sum(r["total_gain_pct"] for r in cle_y)
        avg_g = tot_g / 6.0
        grn = sum(1 for r in cle_y if r["net_af"] > 0)
        srv = sum(r["surv"] for r in cle_y)
        wdd = max(r["eq_dd_pct"] for r in cle_y)
        wdu = max(r["eq_dd_usd"] for r in cle_y)
        yr_str = " ".join(f"{r['total_gain_pct']:+.0f}%" for r in cle_y)
        print(f"  {sname:<8} CLE(21-26, $9,660/yr): Tot={tot_g:+6.1f}%(6.0y) Avg/Yr={avg_g:+5.1f}% Grn={grn}/6 Srv={srv}/6 WstDD=${wdu:,.0f}/{wdd:.1f}% | [{yr_str}]")

    # ── PART B: Short-Side Sanity Audit (L vs B vs S) ─────────────────────────
    print("\n=== PART B: SHORT-SIDE SANITY AUDIT (L vs B vs S — APPLES-TO-APPLES PARAMS) ===")
    b_defs = [
        ("S1_T12B", ("S1", 1.0, 0.0, 96, 3, 1.0, 1.2, 0, "dynamic_eq", [])),
        ("S2_TRL",  ("S2", 1.5, 0.0, 12, 3, 0.0, 1.0, 0, "dynamic_eq", [])),
        ("N1_SQ85", ("N1", 2.0, 0.0, 24, 3, 0.0, 1.5, 0, "dynamic_eq", [])),
        ("N3_ASIA", ("N3", 1.5, 0.0, 12, 0, 0.0, 0.0, 0, "dynamic_eq", [])),
    ]
    bhdr = (f"{'Fam':<8} {'Dir':<3} {'Scope':<7} | {'Dep':>8} | {'Tr':>4} {'PF':>5} {'Gain%(Yrs)':>13} {'Avg/Yr':>7} {'DD($/%)':>15} | "
            f"{'FY Tot%':>8} {'Grn/Srv':>7} | {'2018':>6} {'2021':>6} {'2022':>6} {'2023':>6}")
    print(bhdr)
    print("-" * len(bhdr))
    for fname, bspec in b_defs:
        for dlbl, dm in [("L", 1), ("B", 0), ("S", 2)]:
            for sc_lbl, syms in [("ALL8", SYMBOLS), ("GCE+SIE", ["GCE", "SIE"])]:
                dep = sum(5.0 * mp.MT5_SPECS[s][5] for s in syms)
                c_logs = []
                for s in syms:
                    _, lc = run_strat_sym(preps, m1_map, f"{fname}_{dlbl}", s, FULL_START_TS, FULL_END_TS, dir_override=dm, spec_override=bspec)
                    c_logs.extend(lc)
                c_p = sim_shared_portfolio(c_logs, m1_map, dep, 9.98)
                yg_map, grn, srv = {}, 0, 0
                tot_yn = 0.0
                for y in YEARS:
                    ys, ye = Y_BOUNDS[y]
                    yl = []
                    for s in syms:
                        _, ly = run_strat_sym(preps, m1_map, f"{fname}_{dlbl}", s, ys, ye, dir_override=dm, spec_override=bspec)
                        yl.extend(ly)
                    yp = sim_shared_portfolio(yl, m1_map, dep, 1.0)
                    yg_map[y] = yp["total_gain_pct"]
                    tot_yn += yp["net_af"]
                    if yp["net_af"] > 0:
                        grn += 1
                    if yp["surv"]:
                        srv += 1
                print(
                    f"{fname:<8} {dlbl:<3} {sc_lbl:<7} | ${dep:>7,.0f} | {c_p['trades']:>4} {c_p['pf']:5.2f} "
                    f"{c_p['total_gain_pct']:+6.1f}%({c_p['span_yrs']:4.1f}y) {c_p['avg_yr_pct']:+6.1f}% "
                    f"${c_p['max_dd_usd']:>6,.0f}/{c_p['max_dd_pct']:4.1f}% | {100*tot_yn/dep:+7.1f}% {grn:>2}/{srv:<2}   | "
                    f"{yg_map[2018]:+5.1f}% {yg_map[2021]:+5.1f}% {yg_map[2022]:+5.1f}% {yg_map[2023]:+5.1f}%"
                )

    # ── PART C: Combined Multi-Strategy Shared-Account M1 Portfolios ──────────
    t2 = time.time()
    # Pre-run Micro trades (continuous + fresh-year) for CME-5 at $1.50 and $4.50 fees
    micro_cont_cache: dict[tuple[str, str, float], list[dict]] = {}
    micro_fy_cache: dict[tuple[str, str, float, int], list[dict]] = {}
    needed_strats = ["S1_L", "S1_B", "S2_TRL", "S3_NC", "N1_L", "N3_L"]
    for fee in (1.50, 4.50):
        for sname in needed_strats:
            for sym in CME5:
                div = MICRO_DIV[sym]
                _, lc = run_strat_sym(preps, m1_map, sname, sym, FULL_START_TS, FULL_END_TS, contract_div=div, rt_fee=fee)
                micro_cont_cache[(sname, sym, fee)] = lc
                for y in YEARS:
                    ys, ye = Y_BOUNDS[y]
                    _, ly = run_strat_sym(preps, m1_map, sname, sym, ys, ye, contract_div=div, rt_fee=fee)
                    micro_fy_cache[(sname, sym, fee, y)] = ly

    def _legs(strat_list: list[str], allowed: list[str]) -> list[tuple[str, list[str]]]:
        return [(sn, [s for s in STRAT_DEFS[sn][9] if s in allowed]) for sn in strat_list]

    dep_all8 = sum(5.0 * mp.MT5_SPECS[s][5] for s in SYMBOLS)          # $197,635
    dep_gs = sum(5.0 * mp.MT5_SPECS[s][5] for s in ["GCE", "SIE"])     # $137,110
    dep_gce = 5.0 * mp.MT5_SPECS["GCE"][5]                             # $30,340
    dep_cme5_m = sum(5.0 * mp.MT5_SPECS[s][5] / MICRO_DIV[s] for s in CME5)  # $29,153.50
    dep_cme4_m = sum(5.0 * mp.MT5_SPECS[s][5] / MICRO_DIV[s] for s in CME4)  # $7,799.50
    dep_mgc = 5.0 * mp.MT5_SPECS["GCE"][5] / MICRO_DIV["GCE"]                # $3,034.00

    base5 = ["S1_L", "S2_TRL", "S3_NC", "N1_L", "N3_L"]
    mix5 = ["S1_B", "S2_TRL", "S3_NC", "N1_L", "N3_L"]

    port_defs = [
        ("P1_FULL_H1SEL_5STRAT", _legs(base5, SYMBOLS), dep_all8,   False, 4.50),
        ("P2_FULL_LS_MIX_5STRAT", _legs(mix5, SYMBOLS), dep_all8,   False, 4.50),
        ("P3_GCE_SIE_5STRAT",    _legs(base5, ["GCE", "SIE"]), dep_gs, False, 4.50),
        ("P4_GCE_5STRAT_1X",     _legs(base5, ["GCE"]), dep_gce,    False, 4.50),
        ("P4b_GCE_5STRAT_2X",    _legs(base5, ["GCE"]), 2 * dep_gce, False, 4.50),
        ("P5_CME5_MICRO_150",    _legs(base5, CME5),    dep_cme5_m, True,  1.50),
        ("P5b_CME5_MICRO_450",   _legs(base5, CME5),    dep_cme5_m, True,  4.50),
        ("P6_CME4_MICRO_NO_SIL", _legs(base5, CME4),    dep_cme4_m, True,  1.50),
        ("P7_MGC_5STRAT_1X",     _legs(base5, ["GCE"]), dep_mgc,    True,  1.50),
        ("P7b_MGC_5STRAT_2X",    _legs(base5, ["GCE"]), 2 * dep_mgc, True, 1.50),
    ]

    p_sum_rows = []
    p_yr_rows = []
    for pname, legs, dep, is_micro, fee in port_defs:
        c_logs = []
        for sn, syms in legs:
            for s in syms:
                c_logs.extend(micro_cont_cache[(sn, s, fee)] if is_micro else cont_sym_logs[(sn, s)])
        c_span = 9.98
        cp_res = sim_shared_portfolio(c_logs, m1_map, dep, c_span)

        yr_gains, yr_dds_u, yr_dds_p, yr_nets, yr_survs, yr_maxo, yr_pmg = [], [], [], [], [], [], []
        for y in YEARS:
            y_logs = []
            for sn, syms in legs:
                for s in syms:
                    y_logs.extend(micro_fy_cache[(sn, s, fee, y)] if is_micro else fy_sym_logs[(sn, s, y)])
            y_span = _ts_yr_span(Y_BOUNDS[y][0], Y_BOUNDS[y][1], m1_bounds["GCE"][0], m1_bounds["GCE"][1])
            yp = sim_shared_portfolio(y_logs, m1_map, dep, y_span)
            yr_gains.append(yp["total_gain_pct"])
            yr_dds_u.append(yp["max_dd_usd"])
            yr_dds_p.append(yp["max_dd_pct"])
            yr_nets.append(yp["net_af"])
            yr_survs.append(yp["surv"])
            yr_maxo.append(yp["max_open"])
            yr_pmg.append(yp["peak_mg_pct"])
            p_yr_rows.append({
                "portfolio": pname, "year": y, "deposit": dep, "span_yrs": y_span,
                "trades": yp["trades"], "wr_pct": yp["wr_pct"], "pf": yp["pf"],
                "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
                "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
                "max_open": yp["max_open"], "peak_mg_pct": yp["peak_mg_pct"],
                "stopout": yp["stopout"], "surv": yp["surv"],
            })

        tot_fy_net = sum(yr_nets)
        tot_fy_gain = 100.0 * tot_fy_net / dep
        avg_fy_yr = tot_fy_gain / 9.98
        w_idx = int(np.argmax(yr_dds_p))
        p_sum_rows.append({
            "portfolio": pname, "deposit": dep, "is_micro": int(is_micro), "fee": fee,
            "cont_tr": cp_res["trades"], "cont_wr": cp_res["wr_pct"],
            "cont_pf": cp_res["pf"], "cont_h1": cp_res["pf_h1"], "cont_h2": cp_res["pf_h2"], "cont_22_25": cp_res["pf_22_25"],
            "cont_net": cp_res["net_af"], "cont_span": cp_res["span_yrs"],
            "cont_gain_pct": cp_res["total_gain_pct"], "cont_avg_yr": cp_res["avg_yr_pct"],
            "cont_dd_usd": cp_res["max_dd_usd"], "cont_dd_pct": cp_res["max_dd_pct"],
            "cont_max_open": cp_res["max_open"], "cont_peak_mg": cp_res["peak_mg_pct"], "cont_so": cp_res["stopout"],
            "fy_tot_net": tot_fy_net, "fy_tot_gain_pct": tot_fy_gain, "fy_avg_yr": avg_fy_yr,
            "fy_med_yr": float(np.median(yr_gains)), "fy_worst_yr": min(yr_gains), "fy_best_yr": max(yr_gains),
            "fy_wst_dd_usd": yr_dds_u[w_idx], "fy_wst_dd_pct": yr_dds_p[w_idx],
            "fy_max_open": max(yr_maxo), "fy_peak_mg": max(yr_pmg),
            "fy_green_yrs": sum(1 for g in yr_gains if g > 0), "fy_surv_yrs": sum(yr_survs),
        })

    ps_df = pd.DataFrame(p_sum_rows)
    py_df = pd.DataFrame(p_yr_rows)
    ps_df.to_csv(SCRATCH / "loop10_portfolio_summary.csv", index=False)
    py_df.to_csv(SCRATCH / "loop10_portfolio_yearly.csv", index=False)
    print(f"\nPart C finished in {time.time() - t2:.1f}s\n", flush=True)

    print("=== PART C1: SHARED-ACCOUNT MULTI-STRATEGY PORTFOLIOS (CONTINUOUS 2017-2026) ===")
    ph1 = f"{'Portfolio':<22} | {'Dep':>8} | {'Tr':>4} {'WR%':>5} | {'H1':>5} {'H2':>5} {'22-25':>5} {'Full':>5} | {'NetAF':>10} | {'Gain%(Yrs)':>13} | {'Avg/Yr':>7} | {'MaxDD($/%)':>16} | {'MO':>2} {'Mg%':>5} {'SO':>2}"
    print(ph1)
    print("-" * len(ph1))
    for _, r in ps_df.iterrows():
        print(
            f"{r['portfolio']:<22} | ${r['deposit']:>7,.0f} | {int(r['cont_tr']):>4} {r['cont_wr']:5.1f} | "
            f"{r['cont_h1']:5.2f} {r['cont_h2']:5.2f} {r['cont_22_25']:5.2f} {r['cont_pf']:5.2f} | "
            f"${r['cont_net']:>9,.0f} | {r['cont_gain_pct']:+6.1f}%({r['cont_span']:4.1f}y) | {r['cont_avg_yr']:+6.1f}% | "
            f"${r['cont_dd_usd']:>7,.0f}/{r['cont_dd_pct']:4.1f}% | {int(r['cont_max_open']):>2} {r['cont_peak_mg']:5.1f} {int(r['cont_so']):>2}"
        )

    print("\n=== PART C2: SHARED-ACCOUNT MULTI-STRATEGY PORTFOLIOS (FRESH-DEPOSIT EVERY YEAR 2017-2026) ===")
    ph2 = f"{'Portfolio':<22} | {'Dep/Yr':>8} | {'TotNet':>10} | {'Gain%(10y)':>11} | {'Avg/Yr':>7} {'MedYr':>7} {'WstYr':>7} {'BstYr':>7} | {'WstYrDD($/%)':>16} | {'MO':>2} {'Mg%':>5} {'Grn':>5} {'Srv':>5}"
    print(ph2)
    print("-" * len(ph2))
    for _, r in ps_df.iterrows():
        print(
            f"{r['portfolio']:<22} | ${r['deposit']:>7,.0f} | ${r['fy_tot_net']:>9,.0f} | {r['fy_tot_gain_pct']:+9.1f}%  | "
            f"{r['fy_avg_yr']:+6.1f}% {r['fy_med_yr']:+6.1f}% {r['fy_worst_yr']:+6.1f}% {r['fy_best_yr']:+6.1f}% | "
            f"${r['fy_wst_dd_usd']:>7,.0f}/{r['fy_wst_dd_pct']:4.1f}% | {int(r['fy_max_open']):>2} {r['fy_peak_mg']:5.1f} "
            f"{int(r['fy_green_yrs']):>2}/10 {int(r['fy_surv_yrs']):>2}/10"
        )

    print("\n=== PART C3: YEAR-BY-YEAR FRESH-DEPOSIT DETAIL FOR KEY PORTFOLIOS (% GAIN / MAX DD%) ===")
    key_ports = ["P1_FULL_H1SEL_5STRAT", "P2_FULL_LS_MIX_5STRAT", "P3_GCE_SIE_5STRAT", "P4b_GCE_5STRAT_2X", "P5_CME5_MICRO_150", "P5b_CME5_MICRO_450", "P6_CME4_MICRO_NO_SIL"]
    kp_hdr = f"{'Portfolio':<22} | " + " | ".join(f"{y:^11}" for y in YEARS)
    print(kp_hdr)
    print("-" * len(kp_hdr))
    for pn in key_ports:
        sub = py_df[py_df["portfolio"] == pn].sort_values("year")
        cells = [f"{rw['gain_pct']:+5.0f}/{rw['max_dd_pct']:2.0f}%{'*' if rw['stopout'] else ' '}" for _, rw in sub.iterrows()]
        print(f"{pn:<22} | " + " | ".join(f"{c:>11}" for c in cells))

    # ── PART D: Rolling 3y -> 1y Walk-Forward Fresh-Deposit Test (2020-2026) ─
    print("\n=== PART D: ROLLING 3Y -> 1Y WALK-FORWARD FRESH-DEPOSIT TEST (2020-2026, 7 UNSEEN YEARS) ===")
    wf_years = list(range(2020, 2027))
    wf_strats = ["S1_L", "S2_TRL", "S3_NC", "N1_L", "N3_L"]
    wf_hdr = f"{'Strat':<8} {'Mode':<8} | {'AvgDep':>8} | {'TotNet':>10} | {'Gain%(7y)':>10} | {'Avg/Yr':>7} | {'WstYr%':>7} {'WstDD($/%)':>16} | {'Grn':>4} {'Srv':>4}"
    print(wf_hdr)
    print("-" * len(wf_hdr))

    wf_port_logs = {y: [] for y in wf_years}
    h1_port_logs = {y: [] for y in wf_years}
    all_port_logs = {y: [] for y in wf_years}
    wf_port_deps = []

    def _pooled_3y_pf(sname: str, sym: str, end_y: int) -> tuple[int, float]:
        gp = gl = 0.0
        tr = 0
        for ty in (end_y - 3, end_y - 2, end_y - 1):
            for t in fy_sym_logs[(sname, sym, ty)]:
                tr += 1
                if t["pnl_af"] > 0:
                    gp += t["pnl_af"]
                else:
                    gl += -t["pnl_af"]
        return tr, mp._pf(gp, gl)

    for sn in wf_strats:
        h1_sel = STRAT_DEFS[sn][9]
        for mode in ("ALL8", "H1-SEL", "WF_3Y1Y"):
            yr_nets, yr_gains, yr_ddu, yr_ddp, yr_deps, grn, srv = [], [], [], [], [], 0, 0
            for y in wf_years:
                if mode == "ALL8":
                    syms = SYMBOLS
                elif mode == "H1-SEL":
                    syms = h1_sel
                else:
                    syms = [s for s in SYMBOLS if (_pooled_3y_pf(sn, s, y)[0] >= 15 and _pooled_3y_pf(sn, s, y)[1] >= 1.15)]
                dep_y = sum(5.0 * mp.MT5_SPECS[s][5] for s in syms)
                logs_y = [t for s in syms for t in fy_sym_logs[(sn, s, y)]]
                if mode == "WF_3Y1Y":
                    wf_port_logs[y].extend(logs_y)
                elif mode == "H1-SEL":
                    h1_port_logs[y].extend(logs_y)
                else:
                    all_port_logs[y].extend(logs_y)
                yr_deps.append(dep_y)
                if dep_y <= 0:
                    yr_nets.append(0.0); yr_gains.append(0.0); yr_ddu.append(0.0); yr_ddp.append(0.0); srv += 1
                    continue
                yp = sim_shared_portfolio(logs_y, m1_map, dep_y, 1.0)
                yr_nets.append(yp["net_af"])
                yr_gains.append(yp["total_gain_pct"])
                yr_ddu.append(yp["max_dd_usd"])
                yr_ddp.append(yp["max_dd_pct"])
                if yp["net_af"] > 0:
                    grn += 1
                if yp["surv"]:
                    srv += 1
            avg_dep = float(np.mean(yr_deps))
            tot_n = sum(yr_nets)
            tot_g = 100.0 * tot_n / avg_dep if avg_dep > 0 else 0.0
            wi = int(np.argmax(yr_ddp))
            print(
                f"{sn:<8} {mode:<8} | ${avg_dep:>7,.0f} | ${tot_n:>9,.0f} | {tot_g:+8.1f}%  | {tot_g/7.0:+6.1f}% | "
                f"{min(yr_gains):+6.1f}% ${yr_ddu[wi]:>7,.0f}/{yr_ddp[wi]:4.1f}% | {grn:>1}/7  {srv:>1}/7"
            )

    # Combined 5-strat WF comparison on ALL8 $197,635 fixed base deposit
    print("-" * len(wf_hdr))
    for mlbl, lmap in [("ALL8", all_port_logs), ("H1-SEL", h1_port_logs), ("WF_3Y1Y", wf_port_logs)]:
        yr_nets, yr_gains, yr_ddu, yr_ddp, grn, srv = [], [], [], [], 0, 0
        for y in wf_years:
            yp = sim_shared_portfolio(lmap[y], m1_map, dep_all8, 1.0)
            yr_nets.append(yp["net_af"]); yr_gains.append(yp["total_gain_pct"])
            yr_ddu.append(yp["max_dd_usd"]); yr_ddp.append(yp["max_dd_pct"])
            if yp["net_af"] > 0:
                grn += 1
            if yp["surv"]:
                srv += 1
        tot_n = sum(yr_nets)
        tot_g = 100.0 * tot_n / dep_all8
        wi = int(np.argmax(yr_ddp))
        print(
            f"{'P_5STRAT':<8} {mlbl:<8} | ${dep_all8:>7,.0f} | ${tot_n:>9,.0f} | {tot_g:+8.1f}%  | {tot_g/7.0:+6.1f}% | "
            f"{min(yr_gains):+6.1f}% ${yr_ddu[wi]:>7,.0f}/{yr_ddp[wi]:4.1f}% | {grn:>1}/7  {srv:>1}/7"
        )

    print(f"\nDONE Phase 10 in {time.time() - t0:.1f}s total.", flush=True)


if __name__ == "__main__":
    main()
