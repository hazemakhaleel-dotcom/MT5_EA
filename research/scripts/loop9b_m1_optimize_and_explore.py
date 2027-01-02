#!/usr/bin/env python3
"""Phase 9B: MT5-parity M1 optimization (S1/S3/S4) + 3 new first-principles strategies (N1/N2/N3).

Strict rules:
  - Zero look-ahead: strictly H1-ranked (2016-2021), untouched H2 (2022-2026) & 22-25 OOS.
  - Real M1 Bid/Ask execution, 4-pt OHLC SL-first, clean_median + max_spread_ticks=10.0,
    rt_fee=$4.50, exact 5x overnight margin Deposit.
  - Every table reports Total Gain % (Yrs), Avg/Yr %, and Max DD ($ / %).
  - Re-runs top H1 winners with return_trades=True for exact merged portfolio Max DD.
"""
from __future__ import annotations

import itertools
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRATCH = Path(__file__).parent
sys.path.insert(0, str(SCRATCH))
import mt5_parity_engine as mp
import loop7a_sleeve_opt as l7a
import sr_tl_lib as st

SYMBOLS = mp.SYMBOLS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"


def _prev(arr: np.ndarray) -> np.ndarray:
    out = np.full_like(arr, np.nan, dtype=np.float64)
    out[1:] = arr[:-1]
    return out


def _sess_mask(m: pd.DataFrame, sess: str) -> np.ndarray:
    if sess == "24H":
        return np.ones(len(m), dtype=bool)
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    if sess == "ACT":
        return (hhmm >= 700) & (hhmm < 1800)
    if sess == "EU_US":
        return (hhmm >= 600) & (hhmm < 2000)
    raise ValueError(sess)


def _valid_hct_mask(m: pd.DataFrame) -> np.ndarray:
    if "h_close_time" in m.columns:
        return ~pd.isna(m["h_close_time"]).to_numpy()
    return ~pd.isna(m["close_time"]).to_numpy()


def _active_span_yrs(tf_meta: dict, warmup_bars: int, valid_arr: np.ndarray | None = None) -> float:
    ts = tf_meta["ts"]
    idx0 = min(max(0, warmup_bars - 1), max(0, len(ts) - 1))
    if valid_arr is not None:
        nz = np.flatnonzero(valid_arr[idx0:])
        if len(nz) > 0:
            idx0 = idx0 + int(nz[0])
    return max(0.25, (int(ts[-1]) - int(ts[idx0])) / (365.25 * 86400.0))


def _agg_fast(rows: list[dict]) -> dict:
    dep = sum(r["start_bal"] for r in rows)
    tr = sum(r["trades"] for r in rows)
    tr_h1 = sum(r["tr_h1"] for r in rows)
    tr_h2 = sum(r["tr_h2"] for r in rows)
    net = sum(r["net_af"] for r in rows)
    net_h1 = sum(r["net_h1"] for r in rows)
    net_h2 = sum(r["net_h2"] for r in rows)
    gp = sum(r["gp_af"] for r in rows)
    gl = sum(r["gl_af"] for r in rows)
    gp1 = sum(r["gp_h1"] for r in rows)
    gl1 = sum(r["gl_h1"] for r in rows)
    gp2 = sum(r["gp_h2"] for r in rows)
    gl2 = sum(r["gl_h2"] for r in rows)
    gp25 = sum(r["gp_22_25"] for r in rows)
    gl25 = sum(r["gl_22_25"] for r in rows)
    wins = sum(r["wins"] for r in rows)
    ann_usd = sum(r["net_af"] / r["span_yrs"] for r in rows)
    span_yrs = max(r["span_yrs"] for r in rows)
    prof_n = sum(1 for r in rows if r["net_af"] > 0)
    surv_n = sum(1 for r in rows if r["surv"] == 1)
    max_sym_dd_p = max(r["eq_dd_pct"] for r in rows)
    sum_dd_u = sum(r["eq_dd_usd"] for r in rows)
    pf_h1 = mp._pf(gp1, gl1)
    pf_h2 = mp._pf(gp2, gl2)
    pf_22_25 = mp._pf(gp25, gl25)
    pf_full = mp._pf(gp, gl)
    gain_pct = 100.0 * net / dep if dep > 0 else 0.0
    avg_yr_pct = 100.0 * ann_usd / dep if dep > 0 else 0.0
    # Strict H1-only score: rewards PF_H1, profit factor depth, survival, and low drawdown (ZERO H2 peeking!)
    h1_surv_n = sum(1 for r in rows if r["net_h1"] > -0.8 * r["start_bal"])
    h1_score = (pf_h1 if tr_h1 >= 40 else 0.0) * min(1.0, tr_h1 / 120.0) * (1.0 + 0.05 * max(0, h1_surv_n - 4))
    if max_sym_dd_p > 80.0:
        h1_score *= 0.85
    # Also compute H1-only net on H1-selected symbols (PF_H1 >= 1.15)
    h1_sel_syms = [r["symbol"] for r in rows if r["pf_h1"] >= 1.15 and r["tr_h1"] >= 10]
    return {
        "dep": dep, "tr": tr, "tr_h1": tr_h1, "tr_h2": tr_h2,
        "wr_pct": 100.0 * wins / tr if tr > 0 else 0.0,
        "pf_h1": pf_h1, "pf_h2": pf_h2, "pf_22_25": pf_22_25, "pf_full": pf_full,
        "net_af": net, "net_h1": net_h1, "net_h2": net_h2,
        "span_yrs": span_yrs, "gain_pct": gain_pct, "avg_yr_pct": avg_yr_pct,
        "sum_dd_usd": sum_dd_u, "max_sym_dd_pct": max_sym_dd_p,
        "prof_n": prof_n, "surv_n": surv_n,
        "h1_score": h1_score,
        "h1_sel_syms": ",".join(h1_sel_syms),
    }


def _run_one(tf_meta, m1, sym, sig, sl_d, tp_d, hold_bars, trail_mode, be_r, trl_m, trl_atr, cap_mode, dir_mode, warm, act_span, ret_tr=False):
    r = mp.sim_mt5_parity(
        tf_meta, m1, sym, sig, sl_d, tp_d,
        hold_bars=hold_bars, risk_pct=15.0, sl_cap_mode=cap_mode,
        spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trail_mode, be_trig_r=be_r, be_buf_ticks=1.0,
        trail_atr_mult=trl_m, trail_atr_arr=trl_atr,
        warmup_bars=warm, dir_mode=dir_mode, return_trades=ret_tr,
    )
    # Recover exact gp/gl buckets via quick re-computation? Wait: sim_mt5_parity doesn't expose gp/gl directly.
    # Let's compute exact gp/gl approximation from ret_tr=True when needed, OR add a tiny helper reading sim_result.
    r["span_yrs"] = act_span
    r["tr_yr"] = r["trades"] / act_span
    r["total_gain_pct"] = 100.0 * r["net_af"] / r["start_bal"]
    r["avg_yr_pct"] = r["total_gain_pct"] / act_span
    return r


def _exact_pf_from_rows(rows: list[dict]) -> tuple[float, float, float, float]:
    """Compute weighted portfolio PF buckets from exact per-symbol pf & net (or exact gp/gl if present)."""
    def _bucket(net_k, pf_k):
        gp_t = gl_t = 0.0
        for r in rows:
            n_val = r[net_k]
            pf = r[pf_k]
            if pf >= 99.0 and n_val > 0:
                gp_t += n_val
            elif pf == 0.0:
                if n_val < 0:
                    gl_t += -n_val
            elif abs(pf - 1.0) > 1e-6:
                gl = n_val / (pf - 1.0)
                if gl > 0:
                    gp_t += pf * gl
                    gl_t += gl
        return mp._pf(gp_t, gl_t)
    return _bucket("net_h1", "pf_h1"), _bucket("net_h2", "pf_h2"), _bucket("net_22_25", "pf_22_25"), _bucket("net_af", "pf_full")


def _port_dd_from_logs(dep: float, tlogs: list[dict]) -> tuple[float, float, float, float, float, float, float]:
    if not tlogs:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    ev = sorted(tlogs, key=lambda x: (x["exit_ts"], x["entry_ts"]))
    eq = pk = dep
    mdd_u = mdd_p = 0.0
    H2_TS, Y26_TS = 1640995200, 1767225600
    gp = gl = gp1 = gl1 = gp2 = gl2 = gp25 = gl25 = 0.0
    wins = 0
    for t in ev:
        p = t["pnl_af"]
        eq += p
        if eq > pk:
            pk = eq
        du = pk - eq
        dp = (100.0 * du / pk) if pk > 0 else 0.0
        if du > mdd_u:
            mdd_u = du
        if dp > mdd_p:
            mdd_p = dp
        if p > 0:
            wins += 1; gp += p
            if t["entry_ts"] < H2_TS: gp1 += p
            else:
                gp2 += p
                if t["entry_ts"] < Y26_TS: gp25 += p
        else:
            ap = -p; gl += ap
            if t["entry_ts"] < H2_TS: gl1 += ap
            else:
                gl2 += ap
                if t["entry_ts"] < Y26_TS: gl25 += ap
    return mdd_u, mdd_p, 100.0 * wins / len(ev), mp._pf(gp1, gl1), mp._pf(gp2, gl2), mp._pf(gp25, gl25), mp._pf(gp, gl)


def _eval_grid_cfg(fam: str, cfg_id: str, cfg_spec: tuple, prep_by_sym: dict, m1_map: dict, ret_tr: bool = False) -> tuple[dict, list[dict], list[dict]]:
    rows = []
    tlogs = []
    sl_m, tp_m, hold_b, tname, trl_mode, be_r, trl_m, dmode, cap = cfg_spec
    for sym in SYMBOLS:
        pd_s = prep_by_sym[sym]
        tf_meta = pd_s["tf_meta"]
        sig = pd_s["sig"]
        atr = pd_s["atr"]
        sl_d = sl_m * atr
        tp_d = (tp_m * atr) if tp_m > 0 else None
        trl_atr = atr if trl_mode == 3 else None
        r = mp.sim_mt5_parity(
            tf_meta, m1_map[sym], sym, sig, sl_d, tp_d,
            hold_bars=hold_b, risk_pct=15.0, sl_cap_mode=cap,
            spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
            trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
            trail_atr_mult=trl_m, trail_atr_arr=trl_atr,
            warmup_bars=pd_s["warm"], dir_mode=dmode, return_trades=ret_tr,
        )
        if ret_tr:
            tlogs.extend(r.pop("trades_log"))
        r["span_yrs"] = pd_s["span_yrs"]
        r["total_gain_pct"] = 100.0 * r["net_af"] / r["start_bal"]
        r["avg_yr_pct"] = r["total_gain_pct"] / pd_s["span_yrs"]
        rows.append(r)

    dep = sum(r["start_bal"] for r in rows)
    net = sum(r["net_af"] for r in rows)
    tr = sum(r["trades"] for r in rows)
    tr_h1 = sum(r["tr_h1"] for r in rows)
    tr_h2 = sum(r["tr_h2"] for r in rows)
    wr = sum(r["wr_pct"] * r["trades"] for r in rows) / tr if tr > 0 else 0.0
    ann_usd = sum(r["net_af"] / r["span_yrs"] for r in rows)
    span_yrs = max(r["span_yrs"] for r in rows)
    pf_h1, pf_h2, pf_22_25, pf_full = _exact_pf_from_rows(rows)
    if ret_tr:
        dd_u, dd_p, wr, pf_h1, pf_h2, pf_22_25, pf_full = _port_dd_from_logs(dep, tlogs)
    else:
        dd_u = sum(r["eq_dd_usd"] for r in rows)
        dd_p = max(r["eq_dd_pct"] for r in rows)
    gain_pct = 100.0 * net / dep if dep > 0 else 0.0
    avg_yr_pct = 100.0 * ann_usd / dep if dep > 0 else 0.0
    prof_n = sum(1 for r in rows if r["net_af"] > 0)
    surv_n = sum(1 for r in rows if r["surv"] == 1)
    h1_prof_n = sum(1 for r in rows if r["net_h1"] > 0)
    h1_sel = [r["symbol"] for r in rows if r["pf_h1"] >= 1.15 and r["tr_h1"] >= 10]
    h1_net = sum(r["net_h1"] for r in rows)
    h1_score = pf_h1 if tr_h1 >= 40 else 0.0
    rec = {
        "family": fam, "config": cfg_id, "dep": dep, "tr": tr, "tr_h1": tr_h1, "tr_h2": tr_h2,
        "wr_pct": wr, "pf_h1": pf_h1, "pf_h2": pf_h2, "pf_22_25": pf_22_25, "pf_full": pf_full,
        "net_h1": h1_net, "net_af": net, "span_yrs": span_yrs,
        "gain_pct": gain_pct, "avg_yr_pct": avg_yr_pct,
        "dd_usd": dd_u, "dd_pct": dd_p, "prof_n": prof_n, "surv_n": surv_n,
        "h1_prof_n": h1_prof_n, "h1_score": h1_score, "h1_sel_syms": ",".join(h1_sel),
        "exact_port_dd": int(ret_tr),
    }
    return rec, rows, tlogs


def _eval_h1_sel_exact(cfg_spec: tuple, prep_by_sym: dict, m1_map: dict, h1_sel_syms: list[str]) -> dict | None:
    if not h1_sel_syms:
        return None
    sl_m, tp_m, hold_b, tname, trl_mode, be_r, trl_m, dmode, cap = cfg_spec
    rows, tlogs = [], []
    for sym in h1_sel_syms:
        pd_s = prep_by_sym[sym]
        r = mp.sim_mt5_parity(
            pd_s["tf_meta"], m1_map[sym], sym, pd_s["sig"], sl_m * pd_s["atr"],
            (tp_m * pd_s["atr"]) if tp_m > 0 else None,
            hold_bars=hold_b, risk_pct=15.0, sl_cap_mode=cap,
            spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
            trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
            trail_atr_mult=trl_m, trail_atr_arr=(pd_s["atr"] if trl_mode == 3 else None),
            warmup_bars=pd_s["warm"], dir_mode=dmode, return_trades=True,
        )
        tlogs.extend(r.pop("trades_log"))
        r["span_yrs"] = pd_s["span_yrs"]
        rows.append(r)
    dep = sum(r["start_bal"] for r in rows)
    net = sum(r["net_af"] for r in rows)
    ann_usd = sum(r["net_af"] / r["span_yrs"] for r in rows)
    dd_u, dd_p, wr, pf_h1, pf_h2, pf_22_25, pf_full = _port_dd_from_logs(dep, tlogs)
    return {
        "syms": ",".join(h1_sel_syms), "dep": dep, "tr": sum(r["trades"] for r in rows),
        "wr": wr, "pf_h1": pf_h1, "pf_h2": pf_h2, "pf_22_25": pf_22_25, "pf_full": pf_full,
        "net": net, "span_yrs": max(r["span_yrs"] for r in rows),
        "gain_pct": 100.0 * net / dep, "avg_yr_pct": 100.0 * ann_usd / dep,
        "dd_usd": dd_u, "dd_pct": dd_p,
        "prof_n": sum(1 for r in rows if r["net_af"] > 0),
        "surv_n": sum(1 for r in rows if r["surv"] == 1),
    }


def build_asian_range_sig(m: pd.DataFrame, tf_name: str, htf_trend_col: str, use_vr: bool) -> np.ndarray:
    """Strictly causal Asian range (00:00-07:59 UTC) breakout during London/NY (08:00-15:59 UTC)."""
    ot = pd.to_datetime(m["open_time"], utc=True)
    days = ot.dt.floor("D")
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    h = m["h"].to_numpy(dtype=np.float64)
    l = m["l"].to_numpy(dtype=np.float64)
    c = m["c"].to_numpy(dtype=np.float64)
    cp = _prev(c)
    vr = m["vr"].to_numpy(dtype=np.float64)
    tr_up = np.isfinite(m[htf_trend_col].to_numpy(dtype=np.float64)) & (m["h_c"].to_numpy(dtype=np.float64) > m[htf_trend_col].to_numpy(dtype=np.float64))
    tr_dn = np.isfinite(m[htf_trend_col].to_numpy(dtype=np.float64)) & (m["h_c"].to_numpy(dtype=np.float64) < m[htf_trend_col].to_numpy(dtype=np.float64))

    day_vals = days.to_numpy()
    n = len(c)
    sig = np.zeros(n, dtype=np.int8)
    cur_day = None
    hi_a = -np.inf
    lo_a = np.inf
    asia_cnt = 0
    fired_l = False
    fired_s = False

    for i in range(n):
        dv = day_vals[i]
        if dv != cur_day:
            cur_day = dv
            hi_a = -np.inf
            lo_a = np.inf
            asia_cnt = 0
            fired_l = False
            fired_s = False
        t_hm = int(hhmm[i])
        if 0 <= t_hm < 800:
            if h[i] > hi_a: hi_a = h[i]
            if l[i] < lo_a: lo_a = l[i]
            asia_cnt += 1
        elif 800 <= t_hm < 1600 and asia_cnt >= (3 if tf_name == "H1" else 6) and hi_a > lo_a:
            vr_ok = (not use_vr) or (np.isfinite(vr[i]) and vr[i] >= 1.2)
            if vr_ok and np.isfinite(cp[i]):
                if not fired_l and tr_up[i] and cp[i] <= hi_a and c[i] > hi_a:
                    sig[i] = 1
                    fired_l = True
                elif not fired_s and tr_dn[i] and cp[i] >= lo_a and c[i] < lo_a:
                    sig[i] = -1
                    fired_s = True
    return sig


def run_family(fam_name: str, prep_by_sym: dict, cfg_list: list[tuple[str, tuple]], m1_map: dict, top_k: int = 8) -> tuple[list[dict], list[tuple]]:
    t0 = time.time()
    recs = []
    for cid, spec in cfg_list:
        rec, _, _ = _eval_grid_cfg(fam_name, cid, spec, prep_by_sym, m1_map, ret_tr=False)
        recs.append((rec, spec))
    recs.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)

    # Re-evaluate top K with exact merged portfolio DD & exact H1/H2/22-25 PF
    top_exact = []
    spec_map = {}
    for rec, spec in recs[:top_k]:
        ex_rec, rows, _ = _eval_grid_cfg(fam_name, rec["config"], spec, prep_by_sym, m1_map, ret_tr=True)
        h1_syms = [s for s in ex_rec["h1_sel_syms"].split(",") if s]
        ex_sel = _eval_h1_sel_exact(spec, prep_by_sym, m1_map, h1_syms)
        top_exact.append((ex_rec, rows, ex_sel, spec))
        spec_map[ex_rec["config"]] = spec

    print(f"\n=== {fam_name}: {len(cfg_list)} configs x 8 syms in {time.time() - t0:.1f}s (H1-RANKED TOP {len(top_exact)}, EXACT PORT DD) ===")
    hdr = f"{'Config':<32} | {'Dep':>8} | {'Tr':>4} {'WR%':>5} | {'H1':>5} {'H2':>5} {'22-25':>5} {'Full':>5} | {'NetAF':>10} | {'Gain%(Yrs)':>14} | {'Avg/Yr':>7} | {'PortDD($/%)':>16} | {'P/S':>3}"
    print(hdr)
    print("-" * len(hdr))
    for r, _, _, _ in top_exact:
        print(
            f"{r['config']:<32} | ${r['dep']:>7,.0f} | {r['tr']:>4} {r['wr_pct']:5.1f} | "
            f"{r['pf_h1']:5.2f} {r['pf_h2']:5.2f} {r['pf_22_25']:5.2f} {r['pf_full']:5.2f} | "
            f"${r['net_af']:>9,.0f} | {r['gain_pct']:+6.1f}%({r['span_yrs']:4.1f}y) | {r['avg_yr_pct']:+6.1f}% | "
            f"${r['dd_usd']:>7,.0f}/{r['dd_pct']:4.1f}% | {r['prof_n']}/{r['surv_n']}"
        )

    best_r, best_rows, best_sel, _ = top_exact[0]
    if best_sel:
        print(f"  >> #1 H1-SEL ({best_sel['syms']}): Dep=${best_sel['dep']:,.0f} Tr={best_sel['tr']} WR={best_sel['wr']:.1f}% | "
              f"H1={best_sel['pf_h1']:.2f} H2={best_sel['pf_h2']:.2f} 22-25={best_sel['pf_22_25']:.2f} Full={best_sel['pf_full']:.2f} | "
              f"NetAF=${best_sel['net']:,.0f} | Gain={best_sel['gain_pct']:+.1f}%({best_sel['span_yrs']:.1f}y) Avg/Yr={best_sel['avg_yr_pct']:+.1f}% | "
              f"PortDD=${best_sel['dd_usd']:,.0f}/{best_sel['dd_pct']:.1f}% | P/S={best_sel['prof_n']}/{best_sel['surv_n']}")
    print(f"  >> #1 ({best_r['config']}) PER-SYMBOL:")
    for sr in best_rows:
        print(
            f"     {sr['symbol']:<4} Dep=${sr['start_bal']:>7,.0f} Tr={sr['trades']:>3} WR={sr['wr_pct']:4.1f}% | "
            f"H1={sr['pf_h1']:4.2f} H2={sr['pf_h2']:4.2f} 22-25={sr['pf_22_25']:4.2f} Full={sr['pf_full']:4.2f} | "
            f"Net=${sr['net_af']:>8,.0f} Gain={sr['total_gain_pct']:+6.1f}%({sr['span_yrs']:.1f}y) Avg/Yr={sr['avg_yr_pct']:+5.1f}% | "
            f"DD=${sr['eq_dd_usd']:>7,.0f}/{sr['eq_dd_pct']:4.1f}% Surv={sr['surv']}"
        )

    out_rows = [r for r, _ in recs]
    # Replace top_k rows with exact portfolio DD rows
    ex_by_cfg = {r["config"]: r for r, _, _, _ in top_exact}
    for i, rw in enumerate(out_rows):
        if rw["config"] in ex_by_cfg:
            out_rows[i] = ex_by_cfg[rw["config"]]
    return out_rows, top_exact


def main():
    t0 = time.time()
    print("Loading frames & M1 caches...", flush=True)
    F = l7a.build_all_frames()
    m1_map = {s: mp.load_m1(s) for s in SYMBOLS}
    tf_meta_cache: dict = {}

    def get_meta(key: str, m: pd.DataFrame) -> dict:
        if key not in tf_meta_cache:
            tf_meta_cache[key] = mp.prep_tf_arrays(m)
        return tf_meta_cache[key]

    print(f"Loaded in {time.time() - t0:.1f}s", flush=True)
    all_csv_rows: list[dict] = []

    # ── 1) S1_H4_TL_BREAK Optimization (ACT session, focused grid) ─────────────
    prep_s1 = {}
    for sym in SYMBOLS:
        m = F["h4_m30_lr3"][sym]
        c = m["c"].to_numpy()
        cp = _prev(c)
        hc, hatr, hs200 = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_sma200"].to_numpy()
        tsup, tres = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
        ha_ok = np.isfinite(hatr) & (hatr > 0)
        up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + 0.25 * hatr)
        dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - 0.25 * hatr)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        g_u = np.isfinite(hs200) & (hc > hs200)
        g_d = np.isfinite(hs200) & (hc < hs200)
        sig = np.where(g_u & (raw == 1), 1, np.where(g_d & (raw == -1), -1, 0)).astype(np.int8)
        sig = np.where(_sess_mask(m, "ACT") & _valid_hct_mask(m), sig, 0).astype(np.int8)
        tm = get_meta(f"h4_m30_lr3_{sym}", m)
        prep_s1[sym] = {"tf_meta": tm, "sig": sig, "atr": hatr, "warm": 205, "span_yrs": _active_span_yrs(tm, 205, np.isfinite(hs200))}

    s1_trails = [
        ("NO", 0, 0.0, 0.0),
        ("BE1", 1, 1.0, 0.0),
        ("T10B", 3, 1.0, 1.0),
        ("T12B", 3, 1.0, 1.2),
        ("T15B", 3, 1.0, 1.5),
        ("T15", 3, 0.0, 1.5),
    ]
    s1_cfgs = []
    for slm, tpm, hb, (tn, tm, br, trlm), dmode, cap in itertools.product(
        [0.75, 1.0, 1.5, 2.0], [0.0, 3.0, 4.5, 6.0], [96, 144, 192], s1_trails, [1, 0], ["dynamic_eq", "none"]
    ):
        dstr = "L" if dmode == 1 else "B"
        cstr = "C15" if cap == "dynamic_eq" else "NC"
        cid = f"SL{slm}_TP{tpm}_H{hb}_{tn}_{dstr}_{cstr}"
        s1_cfgs.append((cid, (slm, tpm, hb, tn, tm, br, trlm, dmode, cap)))
    r_s1, _ = run_family("S1_OPT_M30", prep_s1, s1_cfgs, m1_map, top_k=8)
    all_csv_rows.extend(r_s1)

    # ── 2) S3_D1_DIP_SNIPER Optimization (D1->H1, DKELT15_L, Long, ACT) ───────
    prep_s3 = {}
    for sym in SYMBOLS:
        m = F["d1_h1"][sym]
        c, lclv, lph = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy()
        hc, hs200, hatr, hk15 = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy(), m["h_kelt15_lo"].to_numpy()
        sig = np.where(np.isfinite(hs200) & (hc > hs200) & np.isfinite(hk15) & (hc < hk15) &
                       (c > lph) & np.isfinite(lclv) & (lclv > 0.2) & _sess_mask(m, "ACT") & _valid_hct_mask(m), 1, 0).astype(np.int8)
        tm = get_meta(f"d1_h1_{sym}", m)
        prep_s3[sym] = {"tf_meta": tm, "sig": sig, "atr": hatr, "warm": 205, "span_yrs": _active_span_yrs(tm, 205, np.isfinite(hs200))}

    s3_trails = [
        ("NO", 0, 0.0, 0.0),
        ("BE1", 1, 1.0, 0.0),
        ("T075B", 3, 1.0, 0.75),
        ("T10", 3, 0.0, 1.0),
    ]
    s3_cfgs = []
    for slm, tpm, hb, (tn, tm, br, trlm), cap in itertools.product(
        [0.5, 0.75, 1.0, 1.25], [0.0, 1.5, 2.0, 2.5, 3.0], [48, 72, 96], s3_trails, ["none", "dynamic_eq"]
    ):
        cstr = "C15" if cap == "dynamic_eq" else "NC"
        cid = f"SL{slm}_TP{tpm}_H{hb}_{tn}_{cstr}"
        s3_cfgs.append((cid, (slm, tpm, hb, tn, tm, br, trlm, 1, cap)))
    r_s3, _ = run_family("S3_OPT_H1", prep_s3, s3_cfgs, m1_map, top_k=8)
    all_csv_rows.extend(r_s3)

    # ── 3) S4_D1_REGIME_BO Optimization (D1->H4, BO_OR_TL & BO_HV) ────────────
    for tr_kind in ("BO_OR_TL", "BO_HV"):
        prep_s4 = {}
        for sym in SYMBOLS:
            m = F["d1_h4"][sym]
            c, atr, vr = m["c"].to_numpy(), m["atr"].to_numpy(), m["vr"].to_numpy()
            hc, hs200, her = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_er20"].to_numpy()
            bo_hv, bo_lv = m["bo_hv"].to_numpy(), m["bo_lv_fade"].to_numpy()
            tlb = m["tl_break"].to_numpy()
            tl_hv = np.where(np.isfinite(vr) & (vr >= 1.3), tlb, 0).astype(np.int8)
            tb = np.where(bo_hv != 0, bo_hv, tl_hv) if tr_kind == "BO_OR_TL" else bo_hv
            tr_reg = np.isfinite(her) & (her >= 0.25)
            ch_reg = np.isfinite(her) & (her < 0.20)
            sig = np.zeros(len(c), dtype=np.int8)
            sig[tr_reg & np.isfinite(hs200) & (hc > hs200) & (tb == 1)] = 1
            sig[tr_reg & np.isfinite(hs200) & (hc < hs200) & (tb == -1)] = -1
            sig[ch_reg & (bo_lv != 0)] = bo_lv[ch_reg & (bo_lv != 0)]
            sig = np.where(_valid_hct_mask(m), sig, 0).astype(np.int8)
            tm = get_meta(f"d1_h4_{sym}", m)
            prep_s4[sym] = {"tf_meta": tm, "sig": sig, "atr": atr, "warm": 490, "span_yrs": _active_span_yrs(tm, 490, np.isfinite(hs200))}

        s4_trails = [
            ("NO", 0, 0.0, 0.0),
            ("BE1", 1, 1.0, 0.0),
            ("T10", 3, 0.0, 1.0),
            ("T15B", 3, 1.0, 1.5),
            ("T20B", 3, 1.0, 2.0),
        ]
        s4_cfgs = []
        for slm, tpm, hb, (tn, tm, br, trlm), cap in itertools.product(
            [1.0, 1.5, 2.0], [0.0, 3.0, 4.5, 6.0], [12, 18], s4_trails, ["none", "dynamic_eq"]
        ):
            cstr = "C15" if cap == "dynamic_eq" else "NC"
            cid = f"{tr_kind}_SL{slm}_TP{tpm}_H{hb}_{tn}_{cstr}"
            s4_cfgs.append((cid, (slm, tpm, hb, tn, tm, br, trlm, 0, cap)))
        r_s4, _ = run_family(f"S4_OPT_{tr_kind}", prep_s4, s4_cfgs, m1_map, top_k=6)
        all_csv_rows.extend(r_s4)

    # ── 4) N1: H4 Volatility-Squeeze Breakout ─────────────────────────────────
    for sq_th in (0.80, 0.85, 0.90):
        prep_n1 = {}
        for sym in SYMBOLS:
            m = F["h4_lr3"][sym]
            h = pd.Series(m["h"].to_numpy(dtype=np.float64))
            l = pd.Series(m["l"].to_numpy(dtype=np.float64))
            c = m["c"].to_numpy(dtype=np.float64)
            atr_s = pd.Series(m["atr"].to_numpy(dtype=np.float64))
            atr_sma50 = atr_s.rolling(50, min_periods=50).mean().to_numpy()
            sq = (atr_s.to_numpy() / atr_sma50) <= sq_th
            don_h20 = h.shift(1).rolling(20, min_periods=20).max().to_numpy()
            don_l20 = l.shift(1).rolling(20, min_periods=20).min().to_numpy()
            vr = m["vr"].to_numpy(dtype=np.float64)
            s200 = m["sma200"].to_numpy(dtype=np.float64)
            hv = np.isfinite(vr) & (vr >= 1.2)
            up = sq & hv & np.isfinite(s200) & (c > s200) & np.isfinite(don_h20) & (c > don_h20)
            dn = sq & hv & np.isfinite(s200) & (c < s200) & np.isfinite(don_l20) & (c < don_l20)
            sig = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
            tm = get_meta(f"h4_lr3_{sym}", m)
            prep_n1[sym] = {"tf_meta": tm, "sig": sig, "atr": atr_s.to_numpy(), "warm": 490, "span_yrs": _active_span_yrs(tm, 490, np.isfinite(s200))}
        n1_cfgs = []
        for slm, tpm, hb, (tn, tm, br, trlm), dmode, cap in itertools.product(
            [1.5, 2.0], [0.0, 3.0, 4.5], [12, 18, 24], [("NO", 0, 0.0, 0.0), ("T15B", 3, 1.0, 1.5), ("T15", 3, 0.0, 1.5)], [0, 1], ["dynamic_eq", "none"]
        ):
            cid = f"SQ{int(sq_th*100)}_SL{slm}_TP{tpm}_H{hb}_{tn}_{'L' if dmode==1 else 'B'}_{'C15' if cap=='dynamic_eq' else 'NC'}"
            n1_cfgs.append((cid, (slm, tpm, hb, tn, tm, br, trlm, dmode, cap)))
        r_n1, _ = run_family(f"N1_H4_SQUEEZE_{int(sq_th*100)}", prep_n1, n1_cfgs, m1_map, top_k=5)
        all_csv_rows.extend(r_n1)

    # ── 5) N2: H4->H1 & H4->M30 Trend Pullback Reclaim ────────────────────────
    for ltf_n in ("H1", "M30"):
        b_mult = 4 if ltf_n == "H1" else 8
        for pb_kind in ("EMA20", "KELT10"):
            prep_n2 = {}
            for sym in SYMBOLS:
                m = F[f"h4_{ltf_n.lower()}_lr3"][sym]
                c_s = pd.Series(m["c"].to_numpy(dtype=np.float64))
                l_arr = m["l"].to_numpy(dtype=np.float64)
                h_arr = m["h"].to_numpy(dtype=np.float64)
                c = c_s.to_numpy()
                ph, pl = m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
                clv, latr = m["clv"].to_numpy(), m["atr"].to_numpy()
                hc, hatr, hs200 = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_sma200"].to_numpy()
                # Attach h_er20 from h4_lr3
                h4_er = F["h4_lr3"][sym][["close_time", "er20"]].rename(columns={"close_time": "h_close_time", "er20": "h_er20"})
                her = m[["h_close_time"]].merge(h4_er, on="h_close_time", how="left")["h_er20"].to_numpy()
                ema20 = c_s.ewm(span=20, adjust=False).mean().to_numpy()
                if pb_kind == "EMA20":
                    pb_l = pd.Series(l_arr <= ema20).shift(1).rolling(3, min_periods=1).max().to_numpy() > 0
                    pb_s = pd.Series(h_arr >= ema20).shift(1).rolling(3, min_periods=1).max().to_numpy() > 0
                else:
                    pb_l = pd.Series(l_arr <= (ema20 - 1.0 * latr)).shift(1).rolling(3, min_periods=1).max().to_numpy() > 0
                    pb_s = pd.Series(h_arr >= (ema20 + 1.0 * latr)).shift(1).rolling(3, min_periods=1).max().to_numpy() > 0
                tr_ok = np.isfinite(her) & (her >= 0.25)
                up = tr_ok & np.isfinite(hs200) & (hc > hs200) & pb_l & (c > ph) & np.isfinite(clv) & (clv > 0.25)
                dn = tr_ok & np.isfinite(hs200) & (hc < hs200) & pb_s & (c < pl) & np.isfinite(clv) & (clv < -0.25)
                sig = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
                sig = np.where(_sess_mask(m, "ACT") & _valid_hct_mask(m), sig, 0).astype(np.int8)
                tm = get_meta(f"h4_{ltf_n.lower()}_lr3_{sym}", m)
                prep_n2[sym] = {"tf_meta": tm, "sig": sig, "atr": hatr, "warm": 205, "span_yrs": _active_span_yrs(tm, 205, np.isfinite(hs200))}
            n2_cfgs = []
            for slm, tpm, h4h, (tn, tm, br, trlm), dmode, cap in itertools.product(
                [1.0, 1.5], [0.0, 3.0], [12, 18], [("NO", 0, 0.0, 0.0), ("T15B", 3, 1.0, 1.5)], [1, 0], ["dynamic_eq", "none"]
            ):
                hb = h4h * b_mult
                cid = f"{ltf_n}_{pb_kind}_SL{slm}_TP{tpm}_H{h4h}_{tn}_{'L' if dmode==1 else 'B'}_{'C15' if cap=='dynamic_eq' else 'NC'}"
                n2_cfgs.append((cid, (slm, tpm, hb, tn, tm, br, trlm, dmode, cap)))
            r_n2, _ = run_family(f"N2_PULLBACK_{ltf_n}_{pb_kind}", prep_n2, n2_cfgs, m1_map, top_k=5)
            all_csv_rows.extend(r_n2)

    # ── 6) N3: Asian-Range (00-07 UTC) -> London/NY (08-16 UTC) Breakout ──────
    for tf_n in ("H1", "M30"):
        bph = 1 if tf_n == "H1" else 2
        for filt_name, h_key, col in [("D1_SMA50", f"d1_{tf_n.lower()}", "h_sma50"), ("H4_SMA200", f"h4_{tf_n.lower()}_lr3", "h_sma200")]:
            for use_vr in (True, False):
                prep_n3 = {}
                for sym in SYMBOLS:
                    m = F[h_key][sym]
                    sig = build_asian_range_sig(m, tf_n, col, use_vr)
                    sig = np.where(_valid_hct_mask(m), sig, 0).astype(np.int8)
                    tm = get_meta(f"{h_key}_{sym}", m)
                    prep_n3[sym] = {"tf_meta": tm, "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205,
                                    "span_yrs": _active_span_yrs(tm, 205, np.isfinite(m[col].to_numpy(dtype=np.float64)))}
                n3_cfgs = []
                for slm, tpm, h_hrs, (tn, tm, br, trlm), dmode, cap in itertools.product(
                    [1.5, 2.5], [0.0, 2.5, 4.0], [8, 12], [("NO", 0, 0.0, 0.0), ("T15B", 3, 1.0, 1.5)], [0, 1], ["dynamic_eq", "none"]
                ):
                    hb = h_hrs * bph
                    vr_tag = "VR12" if use_vr else "NOVR"
                    cid = f"{tf_n}_{filt_name}_{vr_tag}_SL{slm}_TP{tpm}_H{h_hrs}h_{tn}_{'L' if dmode==1 else 'B'}_{'C15' if cap=='dynamic_eq' else 'NC'}"
                    n3_cfgs.append((cid, (slm, tpm, hb, tn, tm, br, trlm, dmode, cap)))
                r_n3, _ = run_family(f"N3_ASIA_{tf_n}_{filt_name}_{'VR12' if use_vr else 'NOVR'}", prep_n3, n3_cfgs, m1_map, top_k=4)
                all_csv_rows.extend(r_n3)

    out_df = pd.DataFrame(all_csv_rows)
    out_csv = SCRATCH / "loop9b_m1_results.csv"
    out_df.to_csv(out_csv, index=False)
    print(f"\nDONE Phase 9B: {len(out_df)} configs evaluated -> {out_csv} in {time.time() - t0:.1f}s total.", flush=True)


if __name__ == "__main__":
    main()
