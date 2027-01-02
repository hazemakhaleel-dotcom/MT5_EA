#!/usr/bin/env python3
"""Phase 11 Track 2: 6 literature-backed new commodity futures strategy families (W1..W6)
tested on the M1 MT5-parity engine (clean_median, max_sp=10t, $4.50 RT fee).

Families:
  W1: Zarattini (2024) Dynamic Noise-Area Intraday Momentum (M30 & H1)
  W2: Larry Williams Volatility Breakout (Open + k * PrevDayRange) + Crabel NR4/NR7/ID (H1)
  W3: Internal Bar Strength (IBS) Mean Reversion (D1, D1->H1, Weekly W1->D1)
  W4: Intraday Session-Momentum Predictability (PMC7480318 / Gao et al., H1)
  W5: Cross-Commodity Lead-Lag Ratio MR (GCE/SIE/PLE/CPE, CLE/NGE) & D1 Dual Momentum
  W6: Multi-Period Donchian + Chandelier Trend Breakdown (H4 & D1, testing bear-market Shorts!)

Strict rules: H1-only (2017-2021) ranking, untouched H2 (2022-2026) & 22-25 OOS,
Fresh-Deposit 2017-2026 (10 separate 1-yr accounts), 2x cost stress on GCE/SIE,
and daily P&L correlation against Phase 10's S1/S2/S3/N1/N3.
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
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import loop7a_sleeve_opt as l7a
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10

SYMBOLS = mp.SYMBOLS
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"

CAP_SPECS = {"C15": ("dynamic_eq", 15.0), "C25": ("dynamic_eq", 25.0), "FIX25": ("fixed_start", 25.0), "NC": ("none", 15.0)}


def _eval_fast(fam: str, cid: str, preps_s: dict, exit_cfg: tuple, m1_map: dict,
               dir_mode: int, cap_name: str) -> dict:
    sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, fp_hold, use_rng = exit_cfg
    cap_mode, risk_pct = CAP_SPECS[cap_name]
    rows = []
    for sym in SYMBOLS:
        if sym not in preps_s:
            continue
        pd_s = preps_s[sym]
        atr = pd_s["atr"]
        sl_arr = (0.5 * pd_s["rng_override"]) if use_rng else (sl_m * atr)
        r = mp.sim_mt5_parity(
            pd_s["tf_meta"], m1_map[sym], sym, pd_s["sig"], sl_arr,
            (tp_m * atr) if tp_m > 0 else None,
            hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
            spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
            trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
            trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
            warmup_bars=pd_s["warm"], dir_mode=dir_mode,
            exit_sig_arr=pd_s.get("exit_sig"), first_profit_min_hold=fp_hold,
            start_ts=FULL_START, end_ts=FULL_END,
        )
        rows.append(r)
    dep = sum(r["start_bal"] for r in rows)
    net = sum(r["net_af"] for r in rows)
    tr = sum(r["trades"] for r in rows)
    tr_h1 = sum(r["tr_h1"] for r in rows)
    pf_h1, pf_h2, pf_22_25, pf_full = l9b._exact_pf_from_rows(rows)
    h1_sel = [r["symbol"] for r in rows if r["pf_h1"] >= 1.15 and r["tr_h1"] >= 8]
    return {
        "family": fam, "config": cid, "cap": cap_name, "dir": dir_mode, "dep": dep,
        "tr": tr, "tr_h1": tr_h1,
        "wr_pct": (sum(r["wr_pct"] * r["trades"] for r in rows) / tr) if tr > 0 else 0.0,
        "pf_h1": pf_h1, "pf_h2": pf_h2, "pf_22_25": pf_22_25, "pf_full": pf_full,
        "net_h1": sum(r["net_h1"] for r in rows), "net_af": net,
        "gain_pct": 100.0 * net / dep if dep > 0 else 0.0,
        "avg_yr_pct": 100.0 * net / (dep * 9.98) if dep > 0 else 0.0,
        "max_sym_dd_pct": max(r["eq_dd_pct"] for r in rows) if rows else 0.0,
        "prof_n": sum(1 for r in rows if r["net_af"] > 0),
        "surv_n": sum(1 for r in rows if r["surv"] == 1),
        "h1_score": pf_h1 if tr_h1 >= 30 else 0.0,
        "h1_sel_syms": ",".join(h1_sel),
    }


def _audit_winner(fam: str, cid: str, preps_s: dict, exit_cfg: tuple, m1_map: dict,
                  dir_mode: int, cap_name: str, h1_sel_syms: list[str], p10_daily: pd.DataFrame) -> dict:
    sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, fp_hold, use_rng = exit_cfg
    cap_mode, risk_pct = CAP_SPECS[cap_name]
    syms_all = [s for s in SYMBOLS if s in preps_s]
    out = {"family": fam, "config": cid, "cap": cap_name, "dir": dir_mode, "h1_sel": ",".join(h1_sel_syms)}
    daily_all: dict = {}

    for sc_lbl, syms in [("all8", syms_all), ("sel", h1_sel_syms)]:
        if not syms:
            continue
        dep = sum(5.0 * mp.MT5_SPECS[s][5] for s in syms)
        c_logs = []
        for s in syms:
            pd_s = preps_s[s]
            atr = pd_s["atr"]
            sl_arr = (0.5 * pd_s["rng_override"]) if use_rng else (sl_m * atr)
            r = mp.sim_mt5_parity(
                pd_s["tf_meta"], m1_map[s], s, pd_s["sig"], sl_arr,
                (tp_m * atr) if tp_m > 0 else None,
                hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
                spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
                trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
                trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
                warmup_bars=pd_s["warm"], dir_mode=dir_mode,
                exit_sig_arr=pd_s.get("exit_sig"), first_profit_min_hold=fp_hold,
                start_ts=FULL_START, end_ts=FULL_END, return_trades=True,
            )
            tl = r.pop("trades_log")
            for t in tl:
                t["symbol"] = s; t["margin_eff"] = r["margin_eff"]; t["dpp_eff"] = r["dpp_eff"]; t["rt_fee"] = mp.RT_FEE_USD
                if sc_lbl == "all8":
                    day = pd.Timestamp(t["exit_ts"], unit="s", tz="UTC").floor("D")
                    daily_all[day] = daily_all.get(day, 0.0) + t["pnl_af"]
            c_logs.extend(tl)
        cp = l10.sim_shared_portfolio(c_logs, m1_map, dep, 9.98)

        yr_nets, yr_gains, yr_ddu, yr_ddp, grn, srv = [], [], [], [], 0, 0
        yg_map = {}
        for y in YEARS:
            ys, ye = Y_BOUNDS[y]
            yl = []
            for s in syms:
                pd_s = preps_s[s]
                atr = pd_s["atr"]
                sl_arr = (0.5 * pd_s["rng_override"]) if use_rng else (sl_m * atr)
                ry = mp.sim_mt5_parity(
                    pd_s["tf_meta"], m1_map[s], s, pd_s["sig"], sl_arr,
                    (tp_m * atr) if tp_m > 0 else None,
                    hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
                    spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
                    trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
                    trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
                    warmup_bars=pd_s["warm"], dir_mode=dir_mode,
                    exit_sig_arr=pd_s.get("exit_sig"), first_profit_min_hold=fp_hold,
                    start_ts=ys, end_ts=ye, return_trades=True,
                )
                tl = ry.pop("trades_log")
                for t in tl:
                    t["symbol"] = s; t["margin_eff"] = ry["margin_eff"]; t["dpp_eff"] = ry["dpp_eff"]; t["rt_fee"] = mp.RT_FEE_USD
                yl.extend(tl)
            yp = l10.sim_shared_portfolio(yl, m1_map, dep, 1.0)
            yr_nets.append(yp["net_af"]); yr_gains.append(yp["total_gain_pct"])
            yr_ddu.append(yp["max_dd_usd"]); yr_ddp.append(yp["max_dd_pct"])
            yg_map[y] = yp["total_gain_pct"]
            if yp["net_af"] > 0: grn += 1
            if yp["surv"]: srv += 1
        wi = int(np.argmax(yr_ddp))
        tot_fy_g = 100.0 * sum(yr_nets) / dep
        out[f"{sc_lbl}_dep"] = dep
        out[f"{sc_lbl}_tr"] = cp["trades"]
        out[f"{sc_lbl}_wr"] = cp["wr_pct"]
        out[f"{sc_lbl}_h1"] = cp["pf_h1"]
        out[f"{sc_lbl}_h2"] = cp["pf_h2"]
        out[f"{sc_lbl}_22_25"] = cp["pf_22_25"]
        out[f"{sc_lbl}_pf"] = cp["pf"]
        out[f"{sc_lbl}_c_gain"] = cp["total_gain_pct"]
        out[f"{sc_lbl}_c_avg"] = cp["avg_yr_pct"]
        out[f"{sc_lbl}_c_ddu"] = cp["max_dd_usd"]
        out[f"{sc_lbl}_c_ddp"] = cp["max_dd_pct"]
        out[f"{sc_lbl}_fy_gain"] = tot_fy_g
        out[f"{sc_lbl}_fy_avg"] = tot_fy_g / 9.98
        out[f"{sc_lbl}_fy_wst"] = min(yr_gains)
        out[f"{sc_lbl}_fy_ddu"] = yr_ddu[wi]
        out[f"{sc_lbl}_fy_ddp"] = yr_ddp[wi]
        out[f"{sc_lbl}_fy_grn"] = grn
        out[f"{sc_lbl}_fy_srv"] = srv
        if sc_lbl == "all8":
            out["y18"], out["y21"], out["y22"], out["y23"] = yg_map[2018], yg_map[2021], yg_map[2022], yg_map[2023]

    # Max correlation vs Phase-10 daily P&L series
    if daily_all:
        s_new = pd.Series(daily_all)
        j = p10_daily.join(s_new.rename("NEW"), how="outer").fillna(0.0)
        corrs = j.corr()["NEW"].drop("NEW")
        out["max_abs_corr"] = float(corrs.abs().max())
        out["corr_str"] = ",".join(f"{k}:{v:+.2f}" for k, v in corrs.items())
    else:
        out["max_abs_corr"] = 0.0
        out["corr_str"] = ""

    # 2x all-cost stress on GCE & SIE (if present)
    st_parts = []
    for s in ("GCE", "SIE"):
        if s not in preps_s:
            continue
        pd_s = preps_s[s]
        sp_1x = mp.MT5_SPECS[s][6] * (mp.MT5_SPECS[s][2] * mp.MT5_SPECS[s][0])
        r2 = mp.sim_mt5_parity(
            pd_s["tf_meta"], m1_map[s], s, pd_s["sig"],
            (0.5 * pd_s["rng_override"]) if use_rng else (sl_m * pd_s["atr"]),
            (tp_m * pd_s["atr"]) if tp_m > 0 else None,
            hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
            spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
            trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
            trail_atr_mult=trl_m, trail_atr_arr=(pd_s["atr"] if trl_mode == 3 else None),
            warmup_bars=pd_s["warm"], dir_mode=dir_mode,
            exit_sig_arr=pd_s.get("exit_sig"), first_profit_min_hold=fp_hold,
            start_ts=FULL_START, end_ts=FULL_END, rt_fee=9.0 + sp_1x,
        )
        st_parts.append(f"{s}:{r2['pf_full']:.2f}")
    out["stress_2x"] = " ".join(st_parts)
    return out


def build_zarattini_sig(m: pd.DataFrame, open_hm: int, end_hm: int, mult: float, use_d1_sma50: bool) -> np.ndarray:
    """Causal 14-day rolling Noise-Area bands anchored to max/min(SessionOpen, PrevSessionClose)."""
    ot = pd.to_datetime(m["open_time"], utc=True)
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    c = m["c"].to_numpy(dtype=np.float64)
    o = m["o"].to_numpy(dtype=np.float64)
    dates = ot.dt.floor("D")
    n = len(c)
    df = pd.DataFrame({"d": dates, "hm": hhmm, "o": o, "c": c})
    # Session open & prev close strictly causal (completed prior day's last bar)
    day_last = df.groupby("d")["c"].last().shift(1)
    prev_c = df["d"].map(day_last).to_numpy(dtype=np.float64)
    sess_rows = df[df["hm"] == open_hm].groupby("d")["o"].first()
    sess_o = df["d"].map(sess_rows).to_numpy(dtype=np.float64)
    # Only valid from open_hm onward within the day
    in_sess = (hhmm >= open_hm) & (hhmm < end_hm) & np.isfinite(sess_o) & (sess_o > 0)
    abs_mv = np.where(in_sess, np.abs(c / np.where(sess_o > 0, sess_o, np.nan) - 1.0), np.nan)
    df["abs_mv"] = abs_mv
    # Causal 14-day rolling mean of abs_mv at the exact same hhmm (shifted by 1 day!)
    sigma = df.groupby("hm")["abs_mv"].transform(lambda s: s.shift(1).rolling(14, min_periods=7).mean()).to_numpy(dtype=np.float64)
    anc_hi = np.where(np.isfinite(prev_c), np.maximum(sess_o, prev_c), sess_o)
    anc_lo = np.where(np.isfinite(prev_c), np.minimum(sess_o, prev_c), sess_o)
    ub = anc_hi * (1.0 + mult * sigma)
    lb = anc_lo * (1.0 - mult * sigma)
    cp = l9b._prev(c)
    raw_u = in_sess & np.isfinite(ub) & np.isfinite(cp) & (c > ub) & (cp <= ub)
    raw_d = in_sess & np.isfinite(lb) & np.isfinite(cp) & (c < lb) & (cp >= lb)
    if use_d1_sma50 and "h_sma50" in m.columns:
        hc, hs50 = m["h_c"].to_numpy(), m["h_sma50"].to_numpy()
        raw_u &= np.isfinite(hs50) & (hc > hs50)
        raw_d &= np.isfinite(hs50) & (hc < hs50)
    sig = np.zeros(n, dtype=np.int8)
    dvals = dates.to_numpy()
    cur_d = None; fl = False; fs = False
    for i in range(n):
        dv = dvals[i]
        if dv != cur_d:
            cur_d = dv; fl = False; fs = False
        if not fl and raw_u[i]:
            sig[i] = 1; fl = True
        elif not fs and raw_d[i]:
            sig[i] = -1; fs = True
    return sig


def build_williams_sig(m: pd.DataFrame, d_feat: pd.DataFrame, k: float, gate: str, trend: str) -> tuple[np.ndarray, np.ndarray]:
    """Larry Williams Open + k * PrevDayRange breakout with optional Crabel NR4/NR7/ID."""
    ot = pd.to_datetime(m["open_time"], utc=True)
    days = ot.dt.floor("D")
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    c = m["c"].to_numpy(dtype=np.float64)
    o = m["o"].to_numpy(dtype=np.float64)
    cp = l9b._prev(c)
    # Map strictly previous completed D1 bar via day index
    d_idx = pd.to_datetime(d_feat["open_time"], utc=True).dt.floor("D")
    ddf = pd.DataFrame({
        "d": d_idx,
        "prev_rng": pd.Series(d_feat["h"].to_numpy() - d_feat["l"].to_numpy()).shift(1).to_numpy(),
        "prev_h": pd.Series(d_feat["h"].to_numpy()).shift(1).to_numpy(),
        "prev_l": pd.Series(d_feat["l"].to_numpy()).shift(1).to_numpy(),
        "pp_h": pd.Series(d_feat["h"].to_numpy()).shift(2).to_numpy(),
        "pp_l": pd.Series(d_feat["l"].to_numpy()).shift(2).to_numpy(),
        "r_min4": pd.Series(d_feat["h"].to_numpy() - d_feat["l"].to_numpy()).shift(1).rolling(4, min_periods=4).min().to_numpy(),
        "r_min7": pd.Series(d_feat["h"].to_numpy() - d_feat["l"].to_numpy()).shift(1).rolling(7, min_periods=7).min().to_numpy(),
    })
    ddf["is_nr4"] = ddf["prev_rng"] <= ddf["r_min4"] + 1e-12
    ddf["is_nr7"] = ddf["prev_rng"] <= ddf["r_min7"] + 1e-12
    ddf["is_id"] = (ddf["prev_h"] <= ddf["pp_h"]) & (ddf["prev_l"] >= ddf["pp_l"])
    ddf = ddf.drop_duplicates("d", keep="last").set_index("d")
    prng = days.map(ddf["prev_rng"]).to_numpy(dtype=np.float64)
    if gate == "ALL":
        gok = np.isfinite(prng) & (prng > 0)
    elif gate == "NR4":
        gok = days.map(ddf["is_nr4"]).fillna(False).to_numpy(dtype=bool)
    elif gate == "NR7":
        gok = days.map(ddf["is_nr7"]).fillna(False).to_numpy(dtype=bool)
    else:
        gok = days.map(ddf["is_id"]).fillna(False).to_numpy(dtype=bool)

    day_open = pd.DataFrame({"d": days, "o": o}).groupby("d")["o"].transform("first").to_numpy(dtype=np.float64)
    ub = day_open + k * prng
    lb = day_open - k * prng
    in_w = (hhmm >= 700) & (hhmm < 1800) & gok & np.isfinite(cp)
    ru = in_w & (c > ub) & (cp <= ub)
    rd = in_w & (c < lb) & (cp >= lb)
    if trend == "D1_SMA50":
        hc, hs = m["h_c"].to_numpy(), m["h_sma50"].to_numpy()
        ru &= np.isfinite(hs) & (hc > hs); rd &= np.isfinite(hs) & (hc < hs)
    elif trend == "D1_SMA200":
        hc, hs = m["h_c"].to_numpy(), m["h_sma200"].to_numpy()
        ru &= np.isfinite(hs) & (hc > hs); rd &= np.isfinite(hs) & (hc < hs)
    sig = np.zeros(len(c), dtype=np.int8)
    dvals = days.to_numpy()
    cur_d = None; fl = False; fs = False
    for i in range(len(c)):
        dv = dvals[i]
        if dv != cur_d:
            cur_d = dv; fl = False; fs = False
        if not fl and ru[i]:
            sig[i] = 1; fl = True
        elif not fs and rd[i]:
            sig[i] = -1; fs = True
    return sig, prng


def build_session_mom_sig(m: pd.DataFrame, e_start: int, e_end: int, th_atr: float, use_sma50: bool) -> np.ndarray:
    """PMC7480318 / Gao et al. intraday momentum: early session impulse predicts continuation."""
    ot = pd.to_datetime(m["open_time"], utc=True)
    days = ot.dt.floor("D")
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    o = m["o"].to_numpy(dtype=np.float64)
    c = m["c"].to_numpy(dtype=np.float64)
    atr = m["atr"].to_numpy(dtype=np.float64)
    dvals = days.to_numpy()
    sig = np.zeros(len(c), dtype=np.int8)
    cur_d = None; s_open = np.nan
    hc = m["h_c"].to_numpy() if "h_c" in m.columns else c
    hs50 = m["h_sma50"].to_numpy() if "h_sma50" in m.columns else np.full(len(c), np.nan)
    for i in range(len(c)):
        dv = dvals[i]
        if dv != cur_d:
            cur_d = dv; s_open = np.nan
        hm = int(hhmm[i])
        if hm == e_start:
            s_open = o[i]
        if hm == e_end - 100 and np.isfinite(s_open) and np.isfinite(atr[i]) and atr[i] > 0:
            imp = (c[i] - s_open) / atr[i]
            if imp >= th_atr:
                if (not use_sma50) or (np.isfinite(hs50[i]) and hc[i] > hs50[i]):
                    sig[i] = 1
            elif imp <= -th_atr:
                if (not use_sma50) or (np.isfinite(hs50[i]) and hc[i] < hs50[i]):
                    sig[i] = -1
    return sig


def build_p10_daily_pnl(F: dict, m1_map: dict) -> pd.DataFrame:
    preps = l10.build_strategy_preps(F)
    d_cols = {}
    for sn in ["S1_L", "S2_TRL", "S3_NC", "N1_L", "N3_L"]:
        dmap = {}
        for s in l10.STRAT_DEFS[sn][9]:
            _, tl = l10.run_strat_sym(preps, m1_map, sn, s, FULL_START, FULL_END)
            for t in tl:
                day = pd.Timestamp(t["exit_ts"], unit="s", tz="UTC").floor("D")
                dmap[day] = dmap.get(day, 0.0) + t["pnl_af"]
        d_cols[sn] = pd.Series(dmap)
    return pd.DataFrame(d_cols).fillna(0.0)


def _print_family_summary(title: str, winners: list[dict]):
    print(f"\n=== {title} (H1-RANKED TOP {len(winners)}, CONTINUOUS + FRESH-DEPOSIT 2017-2026) ===")
    hdr = (f"{'Config':<40} {'Cap':<5} {'D':<1} | {'ALL8 H1/H2/22-25/Full':<23} {'Gain%':>7} {'AvgYr':>6} "
           f"{'FY%':>7} {'FYDD($/%)':>15} {'G/S':>5} | {'SEL H1/H2/Full':<15} {'S-FY%':>7} {'Corr':>5} {'2xStress':<14}")
    print(hdr)
    print("-" * len(hdr))
    for r in winners:
        dl = "L" if r["dir"] == 1 else ("S" if r["dir"] == 2 else "B")
        a_pf = f"{r['all8_h1']:.2f}/{r['all8_h2']:.2f}/{r['all8_22_25']:.2f}/{r['all8_pf']:.2f}"
        s_pf = f"{r.get('sel_h1',0):.2f}/{r.get('sel_h2',0):.2f}/{r.get('sel_pf',0):.2f}" if r.get("sel_dep") else "(none)"
        s_fy = f"{r.get('sel_fy_gain',0):+6.1f}%" if r.get("sel_dep") else "   n/a"
        print(
            f"{r['config']:<40} {r['cap']:<5} {dl:<1} | {a_pf:<23} {r['all8_c_gain']:+6.1f}% {r['all8_c_avg']:+5.1f}% "
            f"{r['all8_fy_gain']:+6.1f}% ${r['all8_fy_ddu']:>6,.0f}/{r['all8_fy_ddp']:4.1f}% {int(r['all8_fy_grn']):>2}/{int(r['all8_fy_srv']):<2} | "
            f"{s_pf:<15} {s_fy:>7} {r['max_abs_corr']:5.2f} {r['stress_2x']:<14}"
        )


def main():
    t0 = time.time()
    print("Loading frames, M1 caches & Phase-10 daily P&L baseline...", flush=True)
    F = l7a.build_all_frames()
    m1_map = {s: mp.load_m1(s) for s in SYMBOLS}
    p10_daily = build_p10_daily_pnl(F, m1_map)

    meta_cache: dict = {}
    def gmeta(key: str, df: pd.DataFrame) -> dict:
        if key not in meta_cache:
            meta_cache[key] = mp.prep_tf_arrays(df)
        return meta_cache[key]

    # Attach d1 ibs to d1_h1 & d1_m30
    for s in SYMBOLS:
        df = F["d1"][s]
        rng = np.maximum(df["h"].to_numpy() - df["l"].to_numpy(), mp.MT5_SPECS[s][3])
        df["ibs"] = (df["c"].to_numpy() - df["l"].to_numpy()) / rng
        m = F["d1_h1"][s]
        de = df[["close_time", "ibs"]].rename(columns={"close_time": "h_close_time", "ibs": "h_ibs"})
        m["h_ibs"] = m[["h_close_time"]].merge(de, on="h_close_time", how="left")["h_ibs"].to_numpy()

    all_recs: list[dict] = []
    all_audits: list[dict] = []

    # ── W1: Zarattini (2024) Dynamic Noise-Area Intraday Momentum ─────────────
    t1 = time.time()
    w1_res = []
    for tf, (ohm, ehm, slbl), mult, use_s50, dm, cap_n, (elbl, ex) in itertools.product(
        ["M30", "H1"], [(700, 1700, "LON"), (1200, 2000, "NY")], [0.8, 1.0, 1.25], [False, True], [1, 0], ["C15", "C25"],
        [("SL15_H8h_NO", (1.5, 0.0, 8, 0, 0.0, 0.0, 0, False)), ("SL15_H8h_T15B", (1.5, 0.0, 8, 3, 1.0, 1.5, 0, False))]
    ):
        bph = 2 if tf == "M30" else 1
        ex_b = (ex[0], ex[1], ex[2] * bph, ex[3], ex[4], ex[5], 0, False)
        dk = f"d1_{tf.lower()}"
        preps_s = {}
        for s in SYMBOLS:
            m = F[dk][s]
            sig = build_zarattini_sig(m, ohm, ehm, mult, use_s50)
            preps_s[s] = {"tf_meta": gmeta(f"{dk}_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        cid = f"W1_{tf}_{slbl}_M{int(mult*100)}_{'S50' if use_s50 else 'NS'}_{elbl}"
        rec = _eval_fast("W1_ZARATTINI", cid, preps_s, ex_b, m1_map, dm, cap_n)
        w1_res.append((rec, preps_s, ex_b, dm, cap_n)); all_recs.append(rec)
    w1_res.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w1_aud = [_audit_winner("W1_ZARATTINI", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x], p10_daily)
              for r, ps, ex, dm, cn in w1_res[:4]]
    all_audits.extend(w1_aud); _print_family_summary("W1 — ZARATTINI NOISE-AREA INTRADAY MOMENTUM", w1_aud)
    print(f"  (W1 done in {time.time() - t1:.1f}s)", flush=True)

    # ── W2: Larry Williams Volatility Breakout + Crabel NR4/NR7/ID ────────────
    t2 = time.time()
    w2_res = []
    for k_val, gate, trd in itertools.product([0.4, 0.5, 0.65, 0.8], ["ALL", "NR4", "NR7", "ID"], ["NONE", "D1_SMA50", "D1_SMA200"]):
        preps_s = {}
        for s in SYMBOLS:
            m = F["d1_h1"][s]
            sig, prng = build_williams_sig(m, F["d1"][s], k_val, gate, trd)
            preps_s[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "rng_override": prng, "warm": 205}
        for dm, cap_n, (elbl, ex) in itertools.product(
            [1, 0], ["C15", "C25"],
            [("SL15_H16_NO", (1.5, 0.0, 16, 0, 0.0, 0.0, 0, False)),
             ("SL15_H16_T15B", (1.5, 0.0, 16, 3, 1.0, 1.5, 0, False)),
             ("RNG05_H24_NO", (1.5, 0.0, 24, 0, 0.0, 0.0, 0, True))]
        ):
            cid = f"W2_K{int(k_val*100)}_{gate}_{trd}_{elbl}"
            rec = _eval_fast("W2_WILLIAMS", cid, preps_s, ex, m1_map, dm, cap_n)
            w2_res.append((rec, preps_s, ex, dm, cap_n)); all_recs.append(rec)
    w2_res.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w2_aud = [_audit_winner("W2_WILLIAMS", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x], p10_daily)
              for r, ps, ex, dm, cn in w2_res[:4]]
    all_audits.extend(w2_aud); _print_family_summary("W2 — LARRY WILLIAMS VOL BO + CRABEL NR4/7/ID", w2_aud)
    print(f"  (W2 done in {time.time() - t2:.1f}s)", flush=True)

    # ── W3: Internal Bar Strength (IBS) Mean Reversion (D1, D1->H1, W1->D1) ──
    t3 = time.time()
    w3_res = []
    # W3a: D1 IBS
    for trd, ith, ex_kind, slm, mh, dm, cap_n in itertools.product(
        ["SMA200", "SMA50"], [0.15, 0.20, 0.25], ["IBS75", "PREV_H"], [1.5, 2.0], [5, 10], [1, 0], ["C25", "NC"]
    ):
        preps_s = {}
        for s in SYMBOLS:
            m = F["d1"][s]
            c, ibs = m["c"].to_numpy(), m["ibs"].to_numpy()
            tr_a = m["sma200"].to_numpy() if trd == "SMA200" else m["sma50"].to_numpy()
            su = np.isfinite(tr_a) & (c > tr_a) & np.isfinite(ibs) & (ibs <= ith)
            sd = np.isfinite(tr_a) & (c < tr_a) & np.isfinite(ibs) & (ibs >= (1.0 - ith))
            sig = np.where(su, 1, np.where(sd, -1, 0)).astype(np.int8)
            if ex_kind == "IBS75":
                el, es = np.isfinite(ibs) & (ibs >= 0.75), np.isfinite(ibs) & (ibs <= 0.25)
            else:
                ph, pl = m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
                el, es = np.isfinite(ph) & (c > ph), np.isfinite(pl) & (c < pl)
            ex_s = np.where(el & es, 2, np.where(el, 1, np.where(es, -1, 0))).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"d1_{s}", m), "sig": sig, "exit_sig": ex_s, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        ex = (slm, 0.0, mh, 0, 0.0, 0.0, 0, False)
        cid = f"W3a_D1_{trd}_I{int(ith*100)}_{ex_kind}_SL{slm}_H{mh}"
        rec = _eval_fast("W3_IBS", cid, preps_s, ex, m1_map, dm, cap_n)
        w3_res.append((rec, preps_s, ex, dm, cap_n)); all_recs.append(rec)

    # W3b: D1->H1 IBS Dip Sniper
    for ith, slm, tpm, mh, cap_n in itertools.product([0.15, 0.20], [0.75, 1.25], [1.5, 2.0], [72, 96], ["C25", "NC"]):
        preps_s = {}
        for s in SYMBOLS:
            m = F["d1_h1"][s]
            c, clv, ph = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy()
            hc, hs200, hibs = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_ibs"].to_numpy()
            sig = np.where(np.isfinite(hs200) & (hc > hs200) & np.isfinite(hibs) & (hibs <= ith) &
                           (c > ph) & np.isfinite(clv) & (clv > 0.2) & l9b._sess_mask(m, "ACT") & l9b._valid_hct_mask(m), 1, 0).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["h_atr"].to_numpy(dtype=np.float64), "warm": 205}
        ex = (slm, tpm, mh, 0, 0.0, 0.0, 0, False)
        cid = f"W3b_D1H1_I{int(ith*100)}_SL{slm}_TP{tpm}_H{mh}"
        rec = _eval_fast("W3_IBS", cid, preps_s, ex, m1_map, 1, cap_n)
        w3_res.append((rec, preps_s, ex, 1, cap_n)); all_recs.append(rec)

    # W3c: Weekly W1->D1 causal MR (completed Mon-Fri week merged to D1 strictly after week ends!)
    for w_mode, slm, mh, cap_n in itertools.product(["W_IBS20", "W_IBS30", "2DN_WK"], [1.5, 2.0], [5, 10], ["C25", "NC"]):
        preps_s = {}
        for s in SYMBOLS:
            m = F["d1"][s]
            ot = pd.to_datetime(m["open_time"], utc=True)
            wk = ot.dt.to_period("W-FRI")
            wdf = pd.DataFrame({"wk": wk, "o": m["o"].to_numpy(), "h": m["h"].to_numpy(), "l": m["l"].to_numpy(), "c": m["c"].to_numpy()})
            wa = wdf.groupby("wk").agg(wo=("o", "first"), wh=("h", "max"), wl=("l", "min"), wc=("c", "last"))
            wa["w_sma20"] = wa["wc"].rolling(20, min_periods=20).mean()
            wa["w_ibs"] = (wa["wc"] - wa["wl"]) / np.maximum(wa["wh"] - wa["wl"], mp.MT5_SPECS[s][3])
            wa["w_dn"] = wa["wc"] < wa["wo"]
            wa["w_2dn"] = wa["w_dn"] & wa["w_dn"].shift(1).fillna(False)
            # Shift by 1 completed week so Monday D1 only sees prior finished week!
            ws = wa.shift(1)
            w_c = wk.map(ws["wc"]).to_numpy(); w_s20 = wk.map(ws["w_sma20"]).to_numpy()
            w_ibs = wk.map(ws["w_ibs"]).to_numpy(); w_2dn = wk.map(ws["w_2dn"]).fillna(False).to_numpy(dtype=bool)
            # Fire only on the first trading day of each new week
            is_first = (wk != wk.shift(1)).to_numpy()
            if w_mode == "W_IBS20":
                cond = np.isfinite(w_ibs) & (w_ibs <= 0.20)
            elif w_mode == "W_IBS30":
                cond = np.isfinite(w_ibs) & (w_ibs <= 0.30)
            else:
                cond = w_2dn
            sig = np.where(is_first & np.isfinite(w_s20) & (w_c > w_s20) & cond, 1, 0).astype(np.int8)
            c, ph = m["c"].to_numpy(), m["prev_h"].to_numpy()
            ex_s = np.where(np.isfinite(ph) & (c > ph), 1, 0).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"d1_{s}", m), "sig": sig, "exit_sig": ex_s, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        ex = (slm, 0.0, mh, 0, 0.0, 0.0, 0, False)
        cid = f"W3c_W1D1_{w_mode}_SL{slm}_H{mh}"
        rec = _eval_fast("W3_IBS", cid, preps_s, ex, m1_map, 1, cap_n)
        w3_res.append((rec, preps_s, ex, 1, cap_n)); all_recs.append(rec)

    w3_res.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w3_aud = [_audit_winner("W3_IBS", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x], p10_daily)
              for r, ps, ex, dm, cn in w3_res[:4]]
    all_audits.extend(w3_aud); _print_family_summary("W3 — IBS MEAN REVERSION (D1 / D1->H1 / W1->D1)", w3_aud)
    print(f"  (W3 done in {time.time() - t3:.1f}s)", flush=True)

    # ── W4: Intraday Session-Momentum Predictability (PMC7480318 / Gao) ──────
    t4 = time.time()
    w4_res = []
    for (es, ee, slbl), th, use_s50, dm, cap_n, (slm, mh) in itertools.product(
        [(700, 1000, "LON3H"), (1200, 1400, "NY2H")], [0.75, 1.25, 1.75], [False, True], [1, 0, 2], ["C15", "C25"], [(1.5, 6), (2.0, 8)]
    ):
        preps_s = {}
        for s in SYMBOLS:
            m = F["d1_h1"][s]
            sig = build_session_mom_sig(m, es, ee, th, use_s50)
            preps_s[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        ex = (slm, 0.0, mh, 0, 0.0, 0.0, 0, False)
        cid = f"W4_{slbl}_TH{int(th*100)}_{'S50' if use_s50 else 'NS'}_SL{slm}_H{mh}"
        rec = _eval_fast("W4_SESS_MOM", cid, preps_s, ex, m1_map, dm, cap_n)
        w4_res.append((rec, preps_s, ex, dm, cap_n)); all_recs.append(rec)
    w4_res.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w4_aud = [_audit_winner("W4_SESS_MOM", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x], p10_daily)
              for r, ps, ex, dm, cn in w4_res[:4]]
    all_audits.extend(w4_aud); _print_family_summary("W4 — INTRADAY SESSION MOMENTUM (PMC7480318)", w4_aud)
    print(f"  (W4 done in {time.time() - t4:.1f}s)", flush=True)

    # ── W5: Cross-Commodity Ratio MR (W5a) & D1 Dual Momentum (W5b) ──────────
    t5 = time.time()
    w5_res = []
    # W5a: Metals/Energy log-ratio z-score MR (strictly backward merge_asof on close_time)
    pairs = [("GCE", "SIE"), ("GCE", "PLE"), ("GCE", "CPE"), ("CLE", "NGE")]
    for tf_k, z_lb, z_th, trd_filt, cap_n in itertools.product(["h4_lr3", "d1"], [20, 50], [1.5, 2.0], [True, False], ["C25", "NC"]):
        preps_s = {}
        for lead, lag in pairs:
            ml = F[tf_k][lead][["close_time", "c"]].sort_values("close_time").rename(columns={"c": "lead_c"})
            mg = F[tf_k][lag].sort_values("close_time")
            merged = pd.merge_asof(mg, ml, on="close_time", direction="backward")
            lr = np.log(merged["lead_c"].to_numpy() / np.maximum(merged["c"].to_numpy(), 1e-9))
            lr_s = pd.Series(lr)
            z = ((lr_s - lr_s.rolling(z_lb, min_periods=z_lb).mean()) / lr_s.rolling(z_lb, min_periods=z_lb).std()).to_numpy()
            s200 = merged["sma200"].to_numpy()
            c_l = merged["c"].to_numpy()
            tu = (not trd_filt) | (np.isfinite(s200) & (c_l > s200))
            td = (not trd_filt) | (np.isfinite(s200) & (c_l < s200))
            sig = np.where(tu & np.isfinite(z) & (z >= z_th), 1, np.where(td & np.isfinite(z) & (z <= -z_th), -1, 0)).astype(np.int8)
            el = np.isfinite(z) & (z <= 0.0)
            es = np.isfinite(z) & (z >= 0.0)
            ex_s = np.where(el & es, 2, np.where(el, 1, np.where(es, -1, 0))).astype(np.int8)
            # Only one pair per laggard symbol (SIE, PLE, CPE, NGE)
            preps_s[lag] = {"tf_meta": gmeta(f"{tf_k}_{lag}", merged), "sig": sig, "exit_sig": ex_s, "atr": merged["atr"].to_numpy(dtype=np.float64), "warm": 490 if tf_k == "h4_lr3" else 205}
        mh = 24 if tf_k == "h4_lr3" else 15
        ex = (2.0, 3.0, mh, 0, 0.0, 0.0, 0, False)
        cid = f"W5a_RATIO_{'H4' if tf_k=='h4_lr3' else 'D1'}_Z{z_lb}_T{int(z_th*10)}_{'TR' if trd_filt else 'NT'}"
        rec = _eval_fast("W5_XCOMM", cid, preps_s, ex, m1_map, 0, cap_n)
        w5_res.append((rec, preps_s, ex, 0, cap_n)); all_recs.append(rec)

    # W5b: D1 Cross-Sectional Dual Momentum (rank vol-adj N-day return across all 8 commodities)
    d1_close = pd.DataFrame({s: pd.Series(F["d1"][s]["c"].to_numpy(), index=pd.to_datetime(F["d1"][s]["open_time"], utc=True).dt.floor("D")) for s in SYMBOLS}).sort_index().ffill()
    d1_atr_df = pd.DataFrame({s: pd.Series(F["d1"][s]["atr"].to_numpy(), index=pd.to_datetime(F["d1"][s]["open_time"], utc=True).dt.floor("D")) for s in SYMBOLS}).sort_index().ffill()
    for lb_n, top_k, dm, cap_n in itertools.product([20, 40, 60], [2, 3], [1, 0], ["C25", "NC"]):
        mom_score = (d1_close - d1_close.shift(lb_n)) / np.maximum(d1_atr_df * np.sqrt(lb_n), 1e-9)
        rk_hi = mom_score.rank(axis=1, ascending=False)
        rk_lo = mom_score.rank(axis=1, ascending=True)
        preps_s = {}
        for s in SYMBOLS:
            m = F["d1"][s]
            di = pd.to_datetime(m["open_time"], utc=True).dt.floor("D")
            rh = di.map(rk_hi[s]).to_numpy(); rl = di.map(rk_lo[s]).to_numpy()
            c, s50 = m["c"].to_numpy(), m["sma50"].to_numpy()
            sig = np.where(np.isfinite(rh) & (rh <= top_k) & np.isfinite(s50) & (c > s50), 1,
                           np.where(np.isfinite(rl) & (rl <= top_k) & np.isfinite(s50) & (c < s50), -1, 0)).astype(np.int8)
            el = np.isfinite(rh) & (rh > top_k + 1)
            es = np.isfinite(rl) & (rl > top_k + 1)
            ex_s = np.where(el & es, 2, np.where(el, 1, np.where(es, -1, 0))).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"d1_{s}", m), "sig": sig, "exit_sig": ex_s, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        ex = (2.0, 0.0, 30, 3, 0.0, 2.5, 0, False)
        cid = f"W5b_DUALMOM_N{lb_n}_K{top_k}"
        rec = _eval_fast("W5_XCOMM", cid, preps_s, ex, m1_map, dm, cap_n)
        w5_res.append((rec, preps_s, ex, dm, cap_n)); all_recs.append(rec)
    w5_res.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w5_aud = [_audit_winner("W5_XCOMM", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x], p10_daily)
              for r, ps, ex, dm, cn in w5_res[:4]]
    all_audits.extend(w5_aud); _print_family_summary("W5 — CROSS-COMMODITY RATIO MR & DUAL MOMENTUM", w5_aud)
    print(f"  (W5 done in {time.time() - t5:.1f}s)", flush=True)

    # ── W6: Multi-Period Donchian + Chandelier Trend Breakdown (testing Shorts!) ─
    t6 = time.time()
    w6_res = []
    w6_shorts = []
    for tf, don_n, er_th, vr_th, (slm, trlm, mh), dm, cap_n in itertools.product(
        ["H4", "D1"], [20, 40, 55], [0.0, 0.20, 0.25], [0.0, 1.2],
        [(2.0, 2.5, 24), (2.5, 3.0, 48)], [0, 1, 2], ["C25", "FIX25"]
    ):
        fk = "h4_lr3" if tf == "H4" else "d1"
        mh_eff = mh if tf == "H4" else (15 if mh == 24 else 30)
        preps_s = {}
        for s in SYMBOLS:
            m = F[fk][s]
            hs, ls = pd.Series(m["h"].to_numpy()), pd.Series(m["l"].to_numpy())
            c, er, vr = m["c"].to_numpy(), m["er20"].to_numpy(), m["vr"].to_numpy()
            dh = hs.shift(1).rolling(don_n, min_periods=don_n).max().to_numpy()
            dl = ls.shift(1).rolling(don_n, min_periods=don_n).min().to_numpy()
            eok = True if er_th <= 0 else (np.isfinite(er) & (er >= er_th))
            vok = True if vr_th <= 0 else (np.isfinite(vr) & (vr >= vr_th))
            sig = np.where(eok & vok & np.isfinite(dh) & (c > dh), 1,
                           np.where(eok & vok & np.isfinite(dl) & (c < dl), -1, 0)).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"{fk}_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 490 if tf == "H4" else 205}
        ex = (slm, 0.0, mh_eff, 3, 0.0, trlm, 0, False)
        cid = f"W6_{tf}_D{don_n}_ER{int(er_th*100)}_VR{int(vr_th*10)}_SL{slm}_T{trlm}"
        rec = _eval_fast("W6_DON_CHAND", cid, preps_s, ex, m1_map, dm, cap_n)
        w6_res.append((rec, preps_s, ex, dm, cap_n)); all_recs.append(rec)
        if dm == 2:
            w6_shorts.append((rec, preps_s, ex, dm, cap_n))
    w6_res.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w6_shorts.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    w6_aud = [_audit_winner("W6_DON_CHAND", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x], p10_daily)
              for r, ps, ex, dm, cn in w6_res[:4]]
    all_audits.extend(w6_aud); _print_family_summary("W6 — DONCHIAN + CHANDELIER TREND (H4 & D1)", w6_aud)
    # Dedicated Short-Only bear-year check
    if w6_shorts:
        rs, pss, exs, dms, cns = w6_shorts[0]
        sa = _audit_winner("W6_SHORT_ONLY", rs["config"], pss, exs, m1_map, dms, cns, [x for x in rs["h1_sel_syms"].split(",") if x], p10_daily)
        all_audits.append(sa)
        print(f"  >> BEST W6 SHORT-ONLY: {sa['config']} ({sa['cap']}) ALL8 H1/H2/Full={sa['all8_h1']:.2f}/{sa['all8_h2']:.2f}/{sa['all8_pf']:.2f} "
              f"FY={sa['all8_fy_gain']:+.1f}% DD={sa['all8_fy_ddp']:.1f}% | 2018={sa['y18']:+.1f}% 2021={sa['y21']:+.1f}% 2022={sa['y22']:+.1f}% 2023={sa['y23']:+.1f}%")
    print(f"  (W6 done in {time.time() - t6:.1f}s)", flush=True)

    pd.DataFrame(all_recs).to_csv(SCRATCH / "loop11b_new_web_results.csv", index=False)
    pd.DataFrame(all_audits).to_csv(SCRATCH / "loop11b_audited_winners.csv", index=False)
    print(f"\nDONE Track 2 (loop11b): {len(all_recs)} configs + {len(all_audits)} full/FY/corr/2x audits in {time.time() - t0:.1f}s total.", flush=True)


if __name__ == "__main__":
    main()
