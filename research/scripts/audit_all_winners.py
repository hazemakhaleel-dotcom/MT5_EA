#!/usr/bin/env python3
"""Unified durability audit, trade spot-checks, ex-2026, double friction, risk-cap, and monthly correlation matrix."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import explore_intraday as ei
import explore_swing as es

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS


def sim_vwap_with_trades(d, k_val=2.5, sl_m=0.5):
    """Exact replica of explore_intraday VWAP_STD2.5_SL0.5ATR returning trade log for audit."""
    sym = d["symbol"]
    o, h, l, c, times, hhmm, vwap, vstd, patr = (
        d["open"], d["high"], d["low"], d["close"], d["times"], d["hhmm"], d["vwap"], d["vstd"], d["prev_atr"]
    )
    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + rt.RT_FEE_USD
    flat_hh = d["flat_hhmm"]
    trades = []
    for s, e in d["day_slices"]:
        atr_d = patr[s]
        if not np.isfinite(atr_d) or atr_d <= 0:
            continue
        hm = hhmm[s:e]
        idxs = np.flatnonzero((hm >= 1330) & (hm < 1700)) + s
        found = None
        for k in idxs:
            vw, sc = vwap[k], vstd[k]
            if not np.isfinite(vw) or not np.isfinite(sc) or sc <= 0:
                continue
            ddir = 1 if c[k] < vw - k_val * sc else (-1 if c[k] > vw + k_val * sc else 0)
            if ddir != 0 and k + 1 < e and hhmm[k + 1] < flat_hh:
                found = (k, ddir, k + 1, o[k + 1], o[k + 1] - ddir * sl_m * atr_d)
                break
        if found is None:
            continue
        sig_k, ddir, e_idx, epx, slp = found
        last_t = e - 1
        while last_t > e_idx and hhmm[last_t] > flat_hh:
            last_t -= 1
        stopped = False
        exit_px, exit_t = c[last_t], last_t
        for t in range(e_idx, last_t + 1):
            if ddir == 1 and l[t] <= slp:
                exit_px, exit_t, stopped = (o[t] if o[t] < slp else slp), t, True
                break
            if ddir == -1 and h[t] >= slp:
                exit_px, exit_t, stopped = (o[t] if o[t] > slp else slp), t, True
                break
            if np.isfinite(vwap[t]) and ((ddir == 1 and c[t] >= vwap[t]) or (ddir == -1 and c[t] <= vwap[t])):
                if t < last_t:
                    exit_px, exit_t = o[t + 1], t + 1
                else:
                    exit_px, exit_t = c[t], t
                break
            if t == last_t:
                exit_px, exit_t = c[t], t
        cost = base_cost + (tv if stopped else 0.0)
        net = ddir * (exit_px - epx) * dpp - cost
        trades.append({
            "symbol": sym, "tf": "M15", "strategy_id": "VWAP_STD2.5_SL0.5ATR",
            "dir": ddir, "sig_time": times[sig_k], "entry_time": times[e_idx], "exit_time": times[exit_t],
            "entry_px": epx, "exit_px": exit_px, "sl_init": slp, "cost": cost, "net": net,
            "reason": "SL" if stopped else "VWAP/EOD",
        })
    return trades


def run_swing_trades(data_sw, sym, tf, sid):
    d = data_sw[(sym, tf)]
    c, n = d["close"], d["n"]
    atr, sma20, std20, sma50, sma200 = d["atr14"], d["sma20"], d["std20"], d["sma50"], d["sma200"]
    if sid == "KELT2.5_SMA200_L_SMA5_SL3":
        lo_b = sma20 - 2.5 * atr
        sig = np.where(np.isfinite(lo_b) & np.isfinite(sma200) & (c < lo_b) & (c > sma200), 1, 0).astype(np.int8)
        return es.sim_generic(d, "7_SWING_KELT_MR", sid, sig, "sma5", max_hold=7, sl_atr=3.0, return_trades=True)["trades_log"]
    if sid == "KELT2.5_SMA200_B_SMA5_SL1.5":
        lo_b, hi_b = sma20 - 2.5 * atr, sma20 + 2.5 * atr
        sig = np.zeros(n, np.int8)
        sig[np.isfinite(lo_b) & np.isfinite(sma200) & (c < lo_b) & (c > sma200)] = 1
        sig[np.isfinite(hi_b) & np.isfinite(sma200) & (c > hi_b) & (c < sma200)] = -1
        return es.sim_generic(d, "7_SWING_KELT_MR", sid, sig, "sma5", max_hold=7, sl_atr=1.5, return_trades=True)["trades_log"]
    if sid == "KELT2_SMA200_B_FIRSTP_SL2":
        lo_b, hi_b = sma20 - 2.0 * atr, sma20 + 2.0 * atr
        sig = np.zeros(n, np.int8)
        sig[np.isfinite(lo_b) & np.isfinite(sma200) & (c < lo_b) & (c > sma200)] = 1
        sig[np.isfinite(hi_b) & np.isfinite(sma200) & (c > hi_b) & (c < sma200)] = -1
        return es.sim_generic(d, "7_SWING_KELT_MR", sid, sig, "first_p", max_hold=5, sl_atr=2.0, return_trades=True)["trades_log"]
    if sid == "BB2_SMA200_L_FIRSTP_SL1.5":
        lo_b = sma20 - 2.0 * std20
        sig = np.where(np.isfinite(lo_b) & np.isfinite(sma200) & (c < lo_b) & (c > sma200), 1, 0).astype(np.int8)
        return es.sim_generic(d, "7_SWING_KELT_MR", sid, sig, "first_p", max_hold=5, sl_atr=1.5, return_trades=True)["trades_log"]
    if sid == "SQZ75_CL_SMA50_SL2_M5":
        code = np.where(d["sqz"] & np.isfinite(sma50), np.where(c > sma50, 1, np.where(c < sma50, -1, 0)), 0).astype(np.int8)
        return es.sim_generic(d, "6_SWING_NR7", sid, code, "fixed", max_hold=5, sl_atr=2.0, breakout_mode="close_next", return_trades=True)["trades_log"]
    raise KeyError(sid)


def metrics_of(df: pd.DataFrame):
    if len(df) == 0:
        return 0, 0.0, 0.0, 0.0
    gp = float(df[df["net"] > 0]["net"].sum())
    gl = float(-df[df["net"] < 0]["net"].sum())
    pf = gp / gl if gl > 0 else 0.0
    return len(df), 100.0 * float((df["net"] > 0).mean()), float(df["net"].sum()), pf


def main():
    d1_maps = {sym: ei.build_prev_d1_map(sym) for sym in SYMBOLS}
    data_m15 = {sym: ei.load_intra(sym, "M15", d1_maps[sym]) for sym in SYMBOLS}
    data_sw = {(sym, tf): es.load_swing(sym, tf) for sym in SYMBOLS for tf in ("D1", "H4")}
    data_rt = {sym: rt.load_data(sym, "D1") for sym in SYMBOLS}
    rt_specs = {sp.strategy_id: sp for sp in rt.build_strategies()}

    cands = [
        ("VWAP_M15", "M15", "VWAP_STD2.5_SL0.5ATR"),
        ("KELT2.5_L_H4", "H4", "KELT2.5_SMA200_L_SMA5_SL3"),
        ("KELT2.5_B_D1", "D1", "KELT2.5_SMA200_B_SMA5_SL1.5"),
        ("KELT2_B_FP_D1", "D1", "KELT2_SMA200_B_FIRSTP_SL2"),
        ("BB2_L_FP_D1", "D1", "BB2_SMA200_L_FIRSTP_SL1.5"),
        ("RSI2_L_FP_D1", "D1", "C_RSI2_10_SMA200_L_FIRSTP_SL1.5"),
        ("SQZ75_CL_D1", "D1", "SQZ75_CL_SMA50_SL2_M5"),
        ("DON55_TR3_D1", "D1", "D2_DON_55_20_TR3"),
        ("A_N2_SMA50_D1", "D1", "A_N2_SMA50_L_M1_SL20"),
    ]

    tdfs = {}
    for label, tf, sid in cands:
        logs = []
        for sym in SYMBOLS:
            if label == "VWAP_M15":
                logs.extend(sim_vwap_with_trades(data_m15[sym]))
            elif label in ("RSI2_L_FP_D1", "DON55_TR3_D1", "A_N2_SMA50_D1"):
                logs.extend(rt.simulate(data_rt[sym], rt_specs[sid], return_trades=True)["trades_log"])
            else:
                logs.extend(run_swing_trades(data_sw, sym, tf, sid))
        tdfs[label] = pd.DataFrame(logs)

    # 1) Spot-check 3 sample trades on GCE and CLE for each NEW strategy
    print("=== 1. SPOT-CHECK NEW WINNERS (ZERO LOOK-AHEAD & EXACT COST MATH) ===")
    for label in ("VWAP_M15", "KELT2.5_L_H4", "KELT2.5_B_D1", "BB2_L_FP_D1", "SQZ75_CL_D1"):
        df = tdfs[label]
        print(f"\n[{label}]")
        for sym in ("GCE", "CLE"):
            sub = df[df["symbol"] == sym].head(3)
            dpp = SPECS[sym][0]
            for _, t in sub.iterrows():
                calc = t["dir"] * (t["exit_px"] - t["entry_px"]) * dpp - t["cost"]
                err = abs(calc - t["net"])
                print(f"  {sym} d={t['dir']:+d} sig={t['sig_time'][:16]} en={t['entry_time'][:16]}@{t['entry_px']:.4f} "
                      f"ex={t['exit_time'][:16]}@{t['exit_px']:.4f} rsn={t['reason']:<8} net={t['net']:>9,.2f} err={err:.6f}")

    # 2) Master durability table: Full, H1, H2, ex-2026, 2026, Double Friction, Worst Trade, Long vs Short
    print("\n=== 2. MASTER DURABILITY AUDIT ===")
    print(f"{'LABEL':<14} {'N':>5} {'WR%':>5} {'PF':>5} {'H1_PF':>5} {'H2_PF':>5} {'NET$':>10} {'EX26$':>10} {'EX26PF':>6} {'2026$':>9} {'2X_PF':>5} {'WORST$':>9} {'L_NET$':>9} {'S_NET$':>9}")
    for label, tf, sid in cands:
        df = tdfs[label]
        split = df["symbol"].map(lambda s: "2023-07-01" if s == "CLE" else "2022-01-01")
        n, wr, net, pf = metrics_of(df)
        _, _, _, pf1 = metrics_of(df[df["entry_time"] < split])
        _, _, _, pf2 = metrics_of(df[df["entry_time"] >= split])
        _, _, ex26, ex26pf = metrics_of(df[df["entry_time"] < "2026-01-01"])
        _, _, o26, _ = metrics_of(df[df["entry_time"] >= "2026-01-01"])
        extra = df["symbol"].map(lambda s: SPECS[s][1] + SPECS[s][2])
        df2 = df.copy()
        df2["net"] = df["net"] - extra
        _, _, _, pf2x = metrics_of(df2)
        worst = float(df["net"].min())
        lnet = float(df[df["dir"] == 1]["net"].sum())
        snet = float(df[df["dir"] == -1]["net"].sum())
        print(f"{label:<14} {n:>5} {wr:5.1f} {pf:5.2f} {pf1:5.2f} {pf2:5.2f} {net:>10,.0f} {ex26:>10,.0f} {ex26pf:6.2f} {o26:>9,.0f} {pf2x:5.2f} {worst:>9,.0f} {lnet:>9,.0f} {snet:>9,.0f}")

    # 3) Year-by-year net PnL
    print("\n=== 3. YEAR-BY-YEAR NET PnL (ALL 8 SYMBOLS) ===")
    yr = {}
    for label in ("VWAP_M15", "KELT2.5_L_H4", "KELT2.5_B_D1", "KELT2_B_FP_D1", "BB2_L_FP_D1", "RSI2_L_FP_D1", "SQZ75_CL_D1", "A_N2_SMA50_D1"):
        df = tdfs[label].copy()
        df["year"] = df["entry_time"].str[:4]
        yr[label] = df.groupby("year")["net"].sum().round(0)
    ydf = pd.DataFrame(yr).fillna(0).astype(int)
    print(ydf.to_string())
    ydf.to_csv(OUT_DIR / "audit_all_yearly.csv")

    # 4) 8-symbol breakdown for top 4 new distinct winners
    print("\n=== 4. PER-SYMBOL BREAKDOWN & <=15% RISK CAP CHECK ===")
    for label in ("VWAP_M15", "KELT2.5_L_H4", "KELT2.5_B_D1", "BB2_L_FP_D1", "KELT2_B_FP_D1", "SQZ75_CL_D1"):
        df = tdfs[label].copy()
        print(f"\n[{label}]")
        for sym in SYMBOLS:
            sub = df[df["symbol"] == sym]
            sp_ts = "2023-07-01" if sym == "CLE" else "2022-01-01"
            n, wr, net, pf = metrics_of(sub)
            n1, _, net1, _ = metrics_of(sub[sub["entry_time"] < sp_ts])
            n2, _, net2, _ = metrics_of(sub[sub["entry_time"] >= sp_ts])
            sb = 5.0 * SPECS[sym][3]
            mg = SPECS[sym][3]
            eq = sb
            pk = sb
            mdd = 0.0
            sz, sm = 1, 1
            for v in sub["net"].values:
                eq += v
                if eq > pk:
                    pk = eq
                if pk - eq > mdd:
                    mdd = pk - eq
                if eq <= 0:
                    sz = 0
                if eq < mg:
                    sm = 0
            print(f"  {sym}: n={n:>4} wr={wr:5.1f}% pf={pf:4.2f} net={net:>9,.0f} (H1={net1:>8,.0f}, H2={net2:>8,.0f}) 5x={sb:>7,.0f} dd={mdd:>7,.0f} surv={sm}")
        # <=15% and <=25% SL cap summary
        df["sl_usd"] = np.abs(df["entry_px"] - df["sl_init"]) * df["symbol"].map(lambda s: SPECS[s][0])
        df["sl_pct"] = df["sl_usd"] / df["symbol"].map(lambda s: 5.0 * SPECS[s][3])
        for cap in (0.25, 0.15):
            sub = df[df["sl_pct"] <= cap]
            sz, sm = 0, 0
            for sym in SYMBOLS:
                sb, mg = 5.0 * SPECS[sym][3], SPECS[sym][3]
                eq = sb
                oz, om = True, True
                for v in sub[sub["symbol"] == sym]["net"].values:
                    eq += v
                    if eq <= 0:
                        oz = False
                    if eq < mg:
                        om = False
                sz += int(oz)
                sm += int(om)
            cn, cwr, cnet, cpf = metrics_of(sub)
            print(f"  -> cap<={int(cap*100)}%: n={cn:>4} wr={cwr:5.1f}% net={cnet:>9,.0f} pf={cpf:4.2f} surv_margin={sm}/8 (closed-eq)")

    # 5) Monthly PnL correlation matrix across orthogonal strategies
    print("\n=== 5. MONTHLY PnL CORRELATION MATRIX & PORTFOLIO CHECK ===")
    mser = {}
    pick = ["VWAP_M15", "KELT2.5_L_H4", "KELT2.5_B_D1", "RSI2_L_FP_D1", "SQZ75_CL_D1", "DON55_TR3_D1", "A_N2_SMA50_D1"]
    for label in pick:
        df = tdfs[label].copy()
        df["ym"] = df["entry_time"].str[:7]
        mser[label] = df.groupby("ym")["net"].sum()
    mdf = pd.DataFrame(mser).fillna(0.0)
    print(mdf.corr().round(2).to_string())
    mdf.corr().round(3).to_csv(OUT_DIR / "audit_monthly_corr.csv")

    print("\n--- Equal 1-contract combo portfolios (closed-month metrics, 2017-2026) ---")
    combos = [
        ("RSI2_L_FP_D1 alone", ["RSI2_L_FP_D1"]),
        ("KELT2.5_B_D1 alone", ["KELT2.5_B_D1"]),
        ("KELT2.5_L_H4 alone", ["KELT2.5_L_H4"]),
        ("VWAP_M15 alone", ["VWAP_M15"]),
        ("RSI2_D1 + VWAP_M15", ["RSI2_L_FP_D1", "VWAP_M15"]),
        ("RSI2_D1 + KELT2.5_L_H4 + VWAP_M15", ["RSI2_L_FP_D1", "KELT2.5_L_H4", "VWAP_M15"]),
        ("RSI2_D1 + DON55_D1 + VWAP_M15", ["RSI2_L_FP_D1", "DON55_TR3_D1", "VWAP_M15"]),
        ("A_N2_SMA50_D1 + KELT2.5_L_H4 + VWAP_M15", ["A_N2_SMA50_D1", "KELT2.5_L_H4", "VWAP_M15"]),
    ]
    for name, cols in combos:
        s = mdf[cols].sum(axis=1)
        tot = float(s.sum())
        cum = s.cumsum()
        pk = np.maximum.accumulate(np.maximum(0.0, cum))
        mdd = float(np.max(pk - cum))
        sd = float(s.std(ddof=1))
        sh = (float(s.mean()) / sd) * np.sqrt(12.0) if sd > 0 else 0.0
        pos_m = 100.0 * float((s > 0).mean())
        print(f"  {name:<40} | net=${tot:>10,.0f} | mo_DD=${mdd:>8,.0f} | ret/DD={tot/mdd if mdd>0 else 0:4.2f} | mo_Sharpe={sh:4.2f} | pos_mo={pos_m:4.1f}%")


if __name__ == "__main__":
    main()
