#!/usr/bin/env python3
"""Loop 3: First-principles PVT_Score [-100, +100] composite indicator, score-bucket probability curve,
strict H1-selected -> untouched OOS H2 validation, spot-checks, and final portfolio audit."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1
import explore_swing as es
import audit_all_winners as aw

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD
TICK_SIZE = {
    "GCE": 0.1, "SIE": 0.005, "CLE": 0.01, "NGE": 0.001,
    "CPE": 0.0005, "PLE": 0.1, "ZSE": 0.25, "ZCE": 0.25,
}


def compute_pvt_pillars(sym: str, tf: str, dmap: pd.DataFrame) -> dict:
    d = l1.load_tf(sym, tf, dmap)
    # Clean known corrupt NGE Dec 2016 glitch bars (open=low=close=4.683, high=8.286)
    if sym == "NGE":
        keep = d["times"] >= "2017-01-05"
        idx = np.flatnonzero(keep)
        if len(idx) > 0:
            s0 = int(idx[0])
            for k in ("times", "dates", "hhmm", "o", "h", "l", "c", "v", "atr", "vol_ratio",
                      "clv", "body_ratio", "er20", "hi20", "lo20", "ret3", "onh", "onl",
                      "pdh", "pdl", "pwh", "pwl", "prev_d1_atr", "prev_vpoc", "h1_mask"):
                d[k] = d[k][s0:]
            for fk in (1, 3, 5):
                d["fwd_atr"][fk] = d["fwd_atr"][fk][s0:]
                d["fwd_usd"][fk] = d["fwd_usd"][fk][s0:]
            d["n"] = len(d["c"])

    c, h, l, v, atr = d["c"], d["h"], d["l"], d["v"], d["atr"]
    n = d["n"]
    cs = pd.Series(c)
    vs = pd.Series(v)
    tp = (h + l + c) / 3.0
    # Volume-weighted MA(50) & SMA(200) & SMA(5) & RSI(2)
    num50 = pd.Series(tp * v).rolling(50, min_periods=50).sum()
    den50 = vs.rolling(50, min_periods=50).sum().replace(0.0, np.nan)
    vwma50 = (num50 / den50).to_numpy()
    sma5 = cs.rolling(5, min_periods=5).mean().to_numpy()
    sma200 = cs.rolling(200, min_periods=200).mean().to_numpy()
    rsi2 = rt.compute_wilder_rsi(c, 2)

    # Pillar 1: Trend & Regime T in [-1, +1]
    safe_atr = np.where(np.isfinite(atr) & (atr > 0), atr, np.nan)
    vwma_dir = np.clip((c - vwma50) / (2.0 * safe_atr), -1.0, 1.0)
    macro_dir = np.where(np.isfinite(sma200), np.where(c > sma200, 1.0, -1.0), 0.0)
    er = np.where(np.isfinite(d["er20"]), np.clip(d["er20"], 0.0, 1.0), 0.5)
    T = np.where(np.isfinite(vwma_dir) & np.isfinite(sma200),
                 np.clip((0.5 * vwma_dir + 0.5 * macro_dir) * (0.7 + 0.6 * er), -1.0, 1.0),
                 np.nan)

    # Pillar 2: Exhaustion & Volume Effort E in [-1, +1] (+1 = oversold/buyers absorbing -> bullish)
    rsi_osc = (50.0 - rsi2) / 50.0  # +1 when RSI2=0, -1 when RSI2=100
    vr = np.where(np.isfinite(d["vol_ratio"]), d["vol_ratio"], 1.0)
    vol_eff = np.clip(vr - 1.0, 0.0, 2.0) / 2.0  # 0..1
    battle = d["clv"]  # +1 bullish rejection, -1 bearish rejection
    E = np.clip(0.60 * rsi_osc + 0.40 * battle * (0.5 + 0.5 * vol_eff), -1.0, 1.0)

    # Pillar 3: Self-Fulfilling S/R Structure & Low-Vol Fake Breakout SR in [-1, +1]
    SR = np.zeros(n, dtype=np.float64)
    # Liquidity sweep of PDH/PDL (intraday/H1/H4) or PWH/PWL (H4/D1)
    if tf in ("M15", "H1", "H4"):
        hi_lv, lo_lv = d["pdh"], d["pdl"]
    else:
        hi_lv, lo_lv = d["pwh"], d["pwl"]
    up_sw = np.isfinite(hi_lv) & (h > hi_lv) & (c < hi_lv)
    dn_sw = np.isfinite(lo_lv) & (l < lo_lv) & (c > lo_lv)
    vr_ok = np.where(vr >= 1.3, 1.0, 0.55)
    SR = np.where(dn_sw & ~up_sw, 1.0 * vr_ok, np.where(up_sw & ~dn_sw, -1.0 * vr_ok, SR))

    # Add Loop 1 symmetric Price x Volume breakout law:
    # Low-vol breakout -> fade (fake!), high-vol breakout -> small confirm tilt against fade
    bo_up = np.isfinite(d["hi20"]) & (c > d["hi20"])
    bo_dn = np.isfinite(d["lo20"]) & (c < d["lo20"])
    lv_bo = np.isfinite(d["vol_ratio"]) & (d["vol_ratio"] <= 0.85)
    SR = np.where(bo_up & lv_bo, np.clip(SR - 0.8, -1.0, 1.0),
                  np.where(bo_dn & lv_bo, np.clip(SR + 0.8, -1.0, 1.0), SR))

    # Soft VPOC magnetism (on intraday/H1/H4)
    if tf in ("M15", "H1", "H4"):
        vpoc, pda = d["prev_vpoc"], d["prev_d1_atr"]
        dist = np.where(np.isfinite(vpoc) & np.isfinite(pda) & (pda > 0), (c - vpoc) / pda, 0.0)
        SR = np.clip(SR + np.clip(-0.35 * dist, -0.5, 0.5), -1.0, 1.0)

    d["T"] = T
    d["E"] = E
    d["SR"] = SR
    d["sma5"] = sma5
    d["sma200"] = sma200
    d["rsi2"] = rsi2
    d["flat_hhmm"] = 1815 if sym in ("ZSE", "ZCE") else 1830
    return d


def sim_pvt(d: dict, sid: str, wT: float, wE: float, wSR: float, th: float,
            trend_aligned: bool, exit_kind: str, sl_atr: float, return_trades: bool = False) -> dict:
    sym, tf = d["symbol"], d["tf"]
    o, h, l, c, atr, times, hhmm, h1m = (
        d["o"], d["h"], d["l"], d["c"], d["atr"], d["times"], d["hhmm"], d["h1_mask"]
    )
    T, E, SR, sma5 = d["T"], d["E"], d["SR"], d["sma5"]
    n = d["n"]
    score = 100.0 * (wT * T + wE * E + wSR * SR)
    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    start_bal = 5.0 * margin
    flat_hh = d["flat_hhmm"]

    eq = start_bal
    pk = start_bal
    mdd = 0.0
    bz, bm = False, False
    pnls, h1s, yrs = [], [], []
    tlog = [] if return_trades else None

    i = 205
    while i < n - 1:
        if tf == "M15" and not (1300 <= hhmm[i] < 1700):
            i += 1
            continue
        sc = score[i]
        if not np.isfinite(sc) or not np.isfinite(atr[i]) or atr[i] <= 0:
            i += 1
            continue
        ddir = 0
        if sc >= th:
            ddir = 1
        elif sc <= -th:
            ddir = -1
        if ddir == 0:
            i += 1
            continue
        if trend_aligned and np.isfinite(T[i]):
            if ddir == 1 and T[i] <= 0:
                i += 1
                continue
            if ddir == -1 and T[i] >= 0:
                i += 1
                continue

        e_idx = i + 1
        if tf == "M15" and (d["dates"][e_idx] != d["dates"][i] or hhmm[e_idx] >= flat_hh):
            i += 1
            continue
        epx = o[e_idx]
        atr_s = atr[i]
        sl_px = epx - ddir * sl_atr * atr_s
        tp_px = (epx + ddir * 2.0 * atr_s) if exit_kind == "TP2" else None
        max_h = 5 if exit_kind in ("FIRSTP", "TP2") else (7 if exit_kind == "SMA5" else 3)

        stopped = False
        exit_idx = n - 1
        exit_px = c[n - 1]
        reason = "EOD"
        t = e_idx
        while t < n:
            if ddir == 1 and l[t] <= sl_px:
                exit_idx, exit_px, reason, stopped = t, (o[t] if (t > e_idx and o[t] < sl_px) else sl_px), "SL", True
                break
            if ddir == -1 and h[t] >= sl_px:
                exit_idx, exit_px, reason, stopped = t, (o[t] if (t > e_idx and o[t] > sl_px) else sl_px), "SL", True
                break

            wpx = l[t] if ddir == 1 else h[t]
            weq = eq + ddir * (wpx - epx) * dpp - base_cost
            if pk - weq > mdd:
                mdd = pk - weq
            if not bz and weq <= 0:
                bz = True
            if not bm and weq < margin:
                bm = True

            if tp_px is not None:
                if ddir == 1 and h[t] >= tp_px:
                    exit_idx, exit_px, reason = t, (o[t] if (t > e_idx and o[t] > tp_px) else tp_px), "TP2"
                    break
                if ddir == -1 and l[t] <= tp_px:
                    exit_idx, exit_px, reason = t, (o[t] if (t > e_idx and o[t] < tp_px) else tp_px), "TP2"
                    break

            held = t - e_idx + 1
            do_x = False
            if exit_kind == "FIRSTP":
                if ddir * (c[t] - epx) * dpp - base_cost > 0:
                    do_x, reason = True, "FIRST_P"
                elif held >= max_h:
                    do_x, reason = True, f"MAXH_{max_h}"
            elif exit_kind == "SMA5":
                if np.isfinite(sma5[t]) and ((ddir == 1 and c[t] >= sma5[t]) or (ddir == -1 and c[t] <= sma5[t])):
                    do_x, reason = True, "SMA5"
                elif held >= max_h:
                    do_x, reason = True, f"MAXH_{max_h}"
            elif exit_kind == "FIXED3":
                if held >= 3:
                    do_x, reason = True, "HOLD_3"
            elif exit_kind == "TP2":
                if held >= max_h:
                    do_x, reason = True, f"MAXH_{max_h}"

            if tf == "M15" and (t + 1 >= n or d["dates"][t + 1] != d["dates"][e_idx] or hhmm[t] >= flat_hh):
                exit_idx, exit_px, reason = t, c[t], "EOD_DAY"
                break
            if t == n - 1:
                exit_idx, exit_px, reason = t, c[t], "EOD"
                break
            if do_x:
                exit_idx, exit_px = t + 1, o[t + 1]
                break
            t += 1

        cost = base_cost + (tv if stopped else 0.0)
        net = ddir * (exit_px - epx) * dpp - cost
        eq += net
        if eq > pk:
            pk = eq
        if pk - eq > mdd:
            mdd = pk - eq
        if not bz and eq <= 0:
            bz = True
        if not bm and eq < margin:
            bm = True

        pnls.append(net)
        h1s.append(bool(h1m[e_idx]))
        yrs.append(times[e_idx][:4])
        if return_trades:
            tlog.append({
                "symbol": sym, "tf": tf, "strategy_id": sid, "dir": ddir,
                "sig_time": times[i], "entry_time": times[e_idx], "exit_time": times[exit_idx],
                "entry_px": epx, "exit_px": exit_px, "sl_init": sl_px, "score": sc,
                "cost": cost, "net": net, "reason": reason,
            })
        i = exit_idx + 1 if stopped else exit_idx

    def st(arr):
        if not arr:
            return 0, 0, 0.0, 0.0, 0.0, 0.0
        a = np.asarray(arr, np.float64)
        gp = float(np.sum(a[a > 0]))
        gl = float(-np.sum(a[a < 0]))
        return len(a), int(np.sum(a > 0)), float(np.sum(a)), gp, gl, (gp / gl if gl > 0 else 0.0)

    tr_n, w_n, net_f, gp_f, gl_f, pf_f = st(pnls)
    tr_1, _, net_1, gp_1, gl_1, pf_1 = st([p for p, f in zip(pnls, h1s) if f])
    tr_2, _, net_2, gp_2, gl_2, pf_2 = st([p for p, f in zip(pnls, h1s) if not f])
    _, _, net_ex, gp_ex, gl_ex, pf_ex = st([p for p, y in zip(pnls, yrs) if y < "2026"])
    _, _, net_oos_ex, gp_ox, gl_ox, pf_ox = st([p for p, f, y in zip(pnls, h1s, yrs) if (not f) and (y < "2026")])
    out = {
        "strategy_id": sid, "tf": tf, "symbol": sym, "trades": tr_n, "wins": w_n,
        "wr_pct": round(100.0 * w_n / max(tr_n, 1), 2),
        "net_full": net_f, "gp_full": gp_f, "gl_full": gl_f, "pf_full": pf_f,
        "tr_h1": tr_1, "net_h1": net_1, "gp_h1": gp_1, "gl_h1": gl_1, "pf_h1": pf_1,
        "tr_h2": tr_2, "net_h2": net_2, "gp_h2": gp_2, "gl_h2": gl_2, "pf_h2": pf_2,
        "net_ex26": net_ex, "gp_ex26": gp_ex, "gl_ex26": gl_ex, "pf_ex26": pf_ex,
        "net_oos_ex26": net_oos_ex, "gp_ox": gp_ox, "gl_ox": gl_ox,
        "mdd": mdd, "surv_m": int(not bm), "surv_z": int(not bz),
    }
    if return_trades:
        out["trades_log"] = tlog
    return out


def main():
    t0 = time.time()
    dmaps = {sym: l1.load_daily_levels(sym) for sym in SYMBOLS}
    tfs = ["M15", "H1", "H4", "D1"]
    data = {}
    for tf in tfs:
        data[tf] = {sym: compute_pvt_pillars(sym, tf, dmaps[sym]) for sym in SYMBOLS}
    print(f"Computed PVT pillars across 4 TFs x 8 syms in {time.time()-t0:.1f}s", flush=True)

    # 1) Conditional Probability Curve by EQUAL-WEIGHT PVT_Score (zero tuning!)
    print("\n=== 1. CONDITIONAL PROBABILITY BY PVT_SCORE BUCKET (EQUAL WEIGHTS 1/3, 1/3, 1/3 — ZERO TUNING) ===")
    bins = [-101, -60, -40, -20, 20, 40, 60, 101]
    labels = ["<-60", "-60..-40", "-40..-20", "-20..+20", "+20..+40", "+40..+60", ">+60"]
    bucket_rows = []
    for tf in tfs:
        print(f"\n[{tf}]")
        print(f"{'BUCKET':<10} {'N':>8} | {'UP1%':>6} {'EV1_ATR':>8} | {'UP3%':>6} {'EV3_ATR':>8} | {'UP5%':>6} {'EV5_ATR':>8}")
        all_sc, all_f1, all_f3, all_f5 = [], [], [], []
        for sym in SYMBOLS:
            d = data[tf][sym]
            sc = 100.0 * (d["T"] + d["E"] + d["SR"]) / 3.0
            m = np.isfinite(sc)
            m[:205] = False
            if tf == "M15":
                m &= (d["hhmm"] >= 1300) & (d["hhmm"] < 1700)
            all_sc.append(sc[m])
            all_f1.append(d["fwd_atr"][1][m])
            all_f3.append(d["fwd_atr"][3][m])
            all_f5.append(d["fwd_atr"][5][m])
        sc_a = np.concatenate(all_sc)
        f1 = np.concatenate(all_f1)
        f3 = np.concatenate(all_f3)
        f5 = np.concatenate(all_f5)
        cats = pd.cut(sc_a, bins=bins, labels=labels)
        for lbl in labels:
            bm = (cats == lbl) & np.isfinite(f1)
            n_b = int(bm.sum())
            if n_b == 0:
                continue
            b3 = (cats == lbl) & np.isfinite(f3)
            b5 = (cats == lbl) & np.isfinite(f5)
            up1 = 100.0 * float(np.mean(f1[bm] > 0))
            e1 = float(np.mean(f1[bm]))
            up3 = 100.0 * float(np.mean(f3[b3] > 0)) if b3.sum() else 0.0
            e3 = float(np.mean(f3[b3])) if b3.sum() else 0.0
            up5 = 100.0 * float(np.mean(f5[b5] > 0)) if b5.sum() else 0.0
            e5 = float(np.mean(f5[b5])) if b5.sum() else 0.0
            print(f"{lbl:<10} {n_b:>8,} | {up1:5.1f}% {e1:+8.4f} | {up3:5.1f}% {e3:+8.4f} | {up5:5.1f}% {e5:+8.4f}")
            bucket_rows.append({"tf": tf, "bucket": lbl, "n": n_b, "up1_pct": round(up1, 2), "ev1_atr": round(e1, 4),
                                "up3_pct": round(up3, 2), "ev3_atr": round(e3, 4), "up5_pct": round(up5, 2), "ev5_atr": round(e5, 4)})
    pd.DataFrame(bucket_rows).to_csv(OUT_DIR / "loop3_pvt_buckets.csv", index=False)

    # 2) Strict Walk-Forward Grid: SELECT ON H1 ONLY -> REPORT UNTOUCHED OOS H2 & EX-2026!
    w_presets = [
        ("EQ", 0.34, 0.33, 0.33),
        ("TE", 0.40, 0.40, 0.20),
        ("ES", 0.20, 0.45, 0.35),
        ("SR", 0.20, 0.25, 0.55),
    ]
    rows = []
    for tf in tfs:
        for wname, wT, wE, wSR in w_presets:
            for th in (40.0, 50.0, 60.0):
                for tal in (False, True):
                    for ex in ("FIRSTP", "SMA5", "FIXED3", "TP2"):
                        sid = f"PVT_{wname}_th{int(th)}_{'TA' if tal else 'ALL'}_{ex}"
                        for sym in SYMBOLS:
                            rows.append(sim_pvt(data[tf][sym], sid, wT, wE, wSR, th, tal, ex, 1.5))

    df = pd.DataFrame(rows)
    agg = []
    for (tf, sid), g in df.groupby(["tf", "strategy_id"], sort=False):
        tr = int(g["trades"].sum())
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        gpx, glx = float(g["gp_ex26"].sum()), float(g["gl_ex26"].sum())
        gpox, glox = float(g["gp_ox"].sum()), float(g["gl_ox"].sum())
        agg.append({
            "tf": tf, "strategy_id": sid, "trades": tr, "tr_h1": int(g["tr_h1"].sum()), "tr_h2": int(g["tr_h2"].sum()),
            "wr_pct": round(100.0 * int(g["wins"].sum()) / max(tr, 1), 2),
            "pf_full": round(gp / gl, 3) if gl > 0 else 0.0,
            "pf_h1": round(gp1 / gl1, 3) if gl1 > 0 else 0.0,
            "pf_h2_oos": round(gp2 / gl2, 3) if gl2 > 0 else 0.0,
            "pf_oos_22_25": round(gpox / glox, 3) if glox > 0 else 0.0,
            "pf_ex26": round(gpx / glx, 3) if glx > 0 else 0.0,
            "net_full": round(float(g["net_full"].sum()), 0),
            "net_h1": round(float(g["net_h1"].sum()), 0),
            "net_h2_oos": round(float(g["net_h2"].sum()), 0),
            "net_oos_22_25": round(float(g["net_oos_ex26"].sum()), 0),
            "net_ex26": round(float(g["net_ex26"].sum()), 0),
            "syms_prof": int((g["net_full"] > 0).sum()),
            "syms_surv": int(g["surv_m"].sum()),
        })
    sdf = pd.DataFrame(agg)
    sdf.to_csv(OUT_DIR / "loop3_pvt_summary.csv", index=False)

    print("\n=== 2. STRICT H1-SELECTED -> UNTOUCHED OOS H2 VALIDATION (TOP 3 PER TF, RANKED BY H1 PF ONLY!) ===")
    cols = ["tf", "strategy_id", "tr_h1", "pf_h1", "tr_h2", "pf_h2_oos", "pf_oos_22_25", "wr_pct", "pf_full", "pf_ex26", "net_full", "net_h2_oos", "syms_prof", "syms_surv"]
    frozen = []
    for tf in tfs:
        min_h1 = 100 if tf == "D1" else 250
        sub = sdf[(sdf["tf"] == tf) & (sdf["tr_h1"] >= min_h1)].sort_values("pf_h1", ascending=False).head(3)
        print(f"\n[{tf} — Selected strictly on H1 (2017–2021)!]")
        print(sub[cols].to_string(index=False))
        if len(sub) and tf in ("D1", "H4"):
            frozen.append((tf, sub.iloc[0]["strategy_id"]))

    # 3) Deep audit + Spot-check + Portfolio check on TOP FROZEN D1 & H4 PVT_Score vs Prior Winners!
    print("\n=== 3. SPOT-CHECK & FINAL PORTFOLIO COMPARISON (FROZEN PVT_SCORE vs TOP PHASE 2-3 WINNERS) ===")
    def parse_sid(sid):
        parts = sid.split("_")
        wmap = {x[0]: x[1:] for x in w_presets}
        wT, wE, wSR = wmap[parts[1]]
        th = float(parts[2][2:])
        tal = (parts[3] == "TA")
        ex = parts[4]
        return wT, wE, wSR, th, tal, ex

    final_logs = {}
    for tf, sid in frozen:
        wT, wE, wSR, th, tal, ex = parse_sid(sid)
        logs = []
        for sym in SYMBOLS:
            logs.extend(sim_pvt(data[tf][sym], sid, wT, wE, wSR, th, tal, ex, 1.5, return_trades=True)["trades_log"])
        tdf = pd.DataFrame(logs)
        lbl = f"PVT_{tf}"
        final_logs[lbl] = tdf
        print(f"\nSpot-check [{lbl} = {sid}] (total={len(tdf)}):")
        for sym in ("GCE", "CLE"):
            dpp = SPECS[sym][0]
            for _, t in tdf[tdf["symbol"] == sym].head(3).iterrows():
                calc = t["dir"] * (t["exit_px"] - t["entry_px"]) * dpp - t["cost"]
                print(f"  {sym} d={t['dir']:+d} sc={t['score']:+5.1f} en={t['entry_time'][:10]}@{t['entry_px']:.4f} "
                      f"ex={t['exit_time'][:10]}@{t['exit_px']:.4f} rsn={t['reason']:<7} net={t['net']:>9,.2f} err={abs(calc-t['net']):.6f}")
        # Check Double-Friction, Long vs Short, and <=15%/25% SL cap
        extra = tdf["symbol"].map(lambda s: SPECS[s][1] + SPECS[s][2])
        n2 = tdf["net"] - extra
        pf2x = float(n2[n2 > 0].sum() / max(-n2[n2 < 0].sum(), 1e-9))
        lnet = float(tdf[tdf["dir"] == 1]["net"].sum())
        snet = float(tdf[tdf["dir"] == -1]["net"].sum())
        print(f"  -> 2x_cost PF={pf2x:.3f} | LONG=${lnet:,.0f} | SHORT=${snet:,.0f} | worst=${tdf['net'].min():,.0f}")
        tdf["sl_usd"] = np.abs(tdf["entry_px"] - tdf["sl_init"]) * tdf["symbol"].map(lambda s: SPECS[s][0])
        tdf["sl_pct"] = tdf["sl_usd"] / tdf["symbol"].map(lambda s: 5.0 * SPECS[s][3])
        for cap in (0.25, 0.15):
            sub_c = tdf[tdf["sl_pct"] <= cap]
            sm = 0
            for sym in SYMBOLS:
                sb, mg = 5.0 * SPECS[sym][3], SPECS[sym][3]
                eq = sb
                ok = True
                for v in sub_c[sub_c["symbol"] == sym]["net"].values:
                    eq += v
                    if eq < mg:
                        ok = False
                sm += int(ok)
            gp = float(sub_c[sub_c["net"] > 0]["net"].sum())
            gl = float(-sub_c[sub_c["net"] < 0]["net"].sum())
            print(f"  -> cap<={int(cap*100)}%: n={len(sub_c)} wr={100*(sub_c['net']>0).mean():.1f}% net=${sub_c['net'].sum():,.0f} pf={gp/max(gl,1e-9):.2f} surv_margin={sm}/8")

    # Add prior top contenders for monthly correlation + equal portfolio check
    data_rt = {s: rt.load_data(s, "D1") for s in SYMBOLS}
    specs_rt = {sp.strategy_id: sp for sp in rt.build_strategies()}
    data_sw = {(s, "D1"): es.load_swing(s, "D1") for s in SYMBOLS}
    final_logs["RSI2_L_FP_D1"] = pd.DataFrame([t for sym in SYMBOLS for t in rt.simulate(data_rt[sym], specs_rt["C_RSI2_10_SMA200_L_FIRSTP_SL1.5"], True)["trades_log"]])
    final_logs["A_N2_SMA50_D1"] = pd.DataFrame([t for sym in SYMBOLS for t in rt.simulate(data_rt[sym], specs_rt["A_N2_SMA50_L_M1_SL20"], True)["trades_log"]])
    final_logs["KELT2.5_B_D1"] = pd.DataFrame([t for sym in SYMBOLS for t in aw.run_swing_trades(data_sw, sym, "D1", "KELT2.5_SMA200_B_SMA5_SL1.5")])
    final_logs["KELT2_B_FP_D1"] = pd.DataFrame([t for sym in SYMBOLS for t in aw.run_swing_trades(data_sw, sym, "D1", "KELT2_SMA200_B_FIRSTP_SL2")])

    mser = {}
    for k, tdf in final_logs.items():
        tmp = tdf.copy()
        tmp["ym"] = tmp["entry_time"].str[:7]
        mser[k] = tmp.groupby("ym")["net"].sum()
    mdf = pd.DataFrame(mser).fillna(0.0)
    print("\n--- FINAL MONTHLY CORRELATION MATRIX ---")
    print(mdf.corr().round(2).to_string())
    print("\n--- YEAR-BY-YEAR (FROZEN PVT vs TOP WINNERS) ---")
    yser = {}
    for k, tdf in final_logs.items():
        tmp = tdf.copy()
        tmp["yr"] = tmp["entry_time"].str[:4]
        yser[k] = tmp.groupby("yr")["net"].sum().round(0)
    print(pd.DataFrame(yser).fillna(0).astype(int).to_string())
    print("\n--- PORTFOLIO CHECK ---")
    for name, cs in [
        ("PVT_D1 alone", ["PVT_D1"]),
        ("PVT_H4 alone", ["PVT_H4"]),
        ("RSI2_L_FP_D1 alone", ["RSI2_L_FP_D1"]),
        ("PVT_D1 + KELT2.5_B_D1", ["PVT_D1", "KELT2.5_B_D1"]),
        ("PVT_D1 + A_N2_SMA50_D1", ["PVT_D1", "A_N2_SMA50_D1"]),
        ("RSI2 + KELT2.5_B_D1 + A_N2_SMA50", ["RSI2_L_FP_D1", "KELT2.5_B_D1", "A_N2_SMA50_D1"]),
        ("PVT_D1 + PVT_H4 + KELT2.5_B_D1", ["PVT_D1", "PVT_H4", "KELT2.5_B_D1"]),
    ]:
        if any(c not in mdf.columns for c in cs):
            continue
        x = mdf[cs].sum(axis=1)
        tot = float(x.sum())
        cum = x.cumsum()
        pk = np.maximum.accumulate(np.maximum(0.0, cum))
        dd = float(np.max(pk - cum))
        sd = float(x.std(ddof=1))
        sh = (float(x.mean()) / sd) * np.sqrt(12.0) if sd > 0 else 0
        print(f"  {name:<34} | net=${tot:>9,.0f} | mo_DD=${dd:>7,.0f} | ret/DD={tot/max(dd,1):5.2f} | mo_Sh={sh:4.2f} | pos_mo={100*(x>0).mean():4.1f}%")
    print(f"\n=== LOOP 3 COMPLETE in {time.time()-t0:.1f}s ===")


if __name__ == "__main__":
    main()
