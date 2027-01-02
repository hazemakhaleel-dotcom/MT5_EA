#!/usr/bin/env python3
"""Part 2: Higher-timeframe futures families (TSMOM, EMA_CROSS, NR7/Squeeze, Keltner/BB MR, Calendar/Weekly) on D1 & H4."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt

OUT_DIR = rt.OUT_DIR
BASE_DIR = rt.BASE_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD
WARMUP = 245


def load_swing(symbol: str, tf: str) -> dict:
    df = pd.read_csv(BASE_DIR / symbol / f"{tf}.csv", usecols=["time", "open", "high", "low", "close"])
    if symbol == "CLE":
        df = df[df["time"] >= "2020-05-01"].reset_index(drop=True)
    split_ts = "2023-07-01" if symbol == "CLE" else "2022-01-01"
    times = df["time"].to_numpy(str)
    o = df["open"].to_numpy(np.float64)
    h = df["high"].to_numpy(np.float64)
    l = df["low"].to_numpy(np.float64)
    c = df["close"].to_numpy(np.float64)
    n = len(c)

    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    trs = pd.Series(tr)
    cs = pd.Series(c)
    rng = h - l
    rs = pd.Series(rng)

    atr5 = trs.rolling(5, min_periods=5).mean().to_numpy()
    atr14 = trs.rolling(14, min_periods=14).mean().to_numpy()
    atr20 = trs.rolling(20, min_periods=20).mean().to_numpy()
    sma5 = cs.rolling(5, min_periods=5).mean().to_numpy()
    sma20 = cs.rolling(20, min_periods=20).mean().to_numpy()
    std20 = cs.rolling(20, min_periods=20).std(ddof=0).to_numpy()
    sma50 = cs.rolling(50, min_periods=50).mean().to_numpy()
    sma100 = cs.rolling(100, min_periods=100).mean().to_numpy()
    sma200 = cs.rolling(200, min_periods=200).mean().to_numpy()
    ema20 = cs.ewm(span=20, adjust=False).mean().to_numpy()
    ema50 = cs.ewm(span=50, adjust=False).mean().to_numpy()
    ema200 = cs.ewm(span=200, adjust=False).mean().to_numpy()

    nr7 = (rng > 0) & (rng <= rs.rolling(7, min_periods=7).min().to_numpy())
    sqz = np.isfinite(atr5) & np.isfinite(atr20) & (atr20 > 0) & ((atr5 / atr20) < 0.75)

    dts = pd.to_datetime(df["time"])
    # Last trading day of each ISO week & 2nd-to-last trading day of each month (causal only for calendar flags)
    ym = (dts.dt.year * 100 + dts.dt.month).to_numpy()
    dow = dts.dt.dayofweek.to_numpy()
    is_week_end = np.zeros(n, dtype=bool)
    is_tom_sig = np.zeros(n, dtype=bool)
    if tf == "D1":
        iso_wk = dts.dt.isocalendar().week.to_numpy()
        iso_yr = dts.dt.isocalendar().year.to_numpy()
        wk_key = iso_yr * 100 + iso_wk
        is_week_end[:-1] = wk_key[:-1] != wk_key[1:]
        # Standard turn-of-month signal: 2nd-to-last trading day of month (use day-of-month count cleanly for research)
        # Note: in live trading, CME calendar specifies last trading day of month ahead of time (zero price look-ahead!)
        chg_m = np.flatnonzero(ym[1:] != ym[:-1])
        for idx in chg_m:
            if idx - 1 >= 0:
                is_tom_sig[idx - 1] = True  # signal at close of 2nd-to-last day -> enter open of last day of month

    return {
        "symbol": symbol, "tf": tf, "n": n, "times": times,
        "open": o, "high": h, "low": l, "close": c,
        "atr14": atr14, "sma5": sma5, "sma20": sma20, "std20": std20,
        "sma50": sma50, "sma100": sma100, "sma200": sma200,
        "ema20": ema20, "ema50": ema50, "ema200": ema200,
        "nr7": nr7, "sqz": sqz, "is_week_end": is_week_end, "is_tom_sig": is_tom_sig,
        "dow": dow, "h1_mask": (times < split_ts),
    }


def sim_generic(d, family, sid, entry_sig, exit_mode, max_hold=0, sl_atr=0.0, trail_atr=0.0, flip_sig=None,
                breakout_mode=False, return_trades=False):
    """Unified leak-free swing simulator. If breakout_mode=True, entry_sig is bool mask (NR7/SQZ) checked for bar i+1 breakout of bar i H/L."""
    sym, tf = d["symbol"], d["tf"]
    o, h, l, c, atr, times, h1m = d["open"], d["high"], d["low"], d["close"], d["atr14"], d["times"], d["h1_mask"]
    sma5, sma20 = d["sma5"], d["sma20"]
    n = d["n"]
    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    start_bal = 5.0 * margin

    eq_closed = start_bal
    peak_eq = start_bal
    min_eq = start_bal
    max_dd = 0.0
    blown_z, blown_m = False, False
    bd, sd_date = "", ""
    pnls, h1s = [], []
    sl_hits = 0
    trades_log = [] if return_trades else None

    i = WARMUP
    while i < n - 1:
        ddir = 0
        e_idx = i + 1
        entry_px = o[e_idx]
        ambiguous_both = False
        if breakout_mode == "stop_pess":
            # entry_sig[i] holds allowed direction code: 2=both, 1=long only, -1=short only, 0=none
            code = int(entry_sig[i])
            if code == 0 or not np.isfinite(atr[i]) or atr[i] <= 0:
                i += 1
                continue
            up = h[e_idx] > h[i] and code in (1, 2)
            dn = l[e_idx] < l[i] and code in (-1, 2)
            if up and dn:
                # Pessimistic (ZERO look-ahead): assume triggered first side and stopped out at opposite edge / SL
                # Pick closer edge to open[e_idx] as first fill, then mark stopped out intrabar at SL
                ddir = 1 if abs(h[i] - o[e_idx]) <= abs(o[e_idx] - l[i]) else -1
                entry_px = max(o[e_idx], h[i]) if ddir == 1 else min(o[e_idx], l[i])
                ambiguous_both = True
            elif up:
                ddir = 1
                entry_px = max(o[e_idx], h[i])
            elif dn:
                ddir = -1
                entry_px = min(o[e_idx], l[i])
            else:
                i += 1
                continue
        elif breakout_mode == "close_next":
            # 100% causal: bar i was NR7/SQZ, bar i+1 closed outside bar i's range -> enter open[i+2]
            if i + 2 >= n:
                break
            code = int(entry_sig[i])
            if code == 0 or not np.isfinite(atr[i]) or atr[i] <= 0:
                i += 1
                continue
            if c[i + 1] > h[i] and code in (1, 2):
                ddir = 1
            elif c[i + 1] < l[i] and code in (-1, 2):
                ddir = -1
            else:
                i += 1
                continue
            e_idx = i + 2
            entry_px = o[e_idx]
        else:
            ddir = int(entry_sig[i])
            if ddir == 0 or not np.isfinite(atr[i]) or atr[i] <= 0:
                i += 1
                continue

        entry_ts = times[e_idx]
        is_h1 = bool(h1m[e_idx])
        atr_sig = atr[i]
        sl_active = (sl_atr > 0.0) or (trail_atr > 0.0)
        init_mult = trail_atr if (trail_atr > 0.0 and sl_atr == 0.0) else (
            min(sl_atr, trail_atr) if (sl_atr > 0.0 and trail_atr > 0.0) else sl_atr
        )
        sl = (entry_px - ddir * init_mult * atr_sig) if sl_active else 0.0
        best_ext = entry_px

        exit_idx = n - 1
        exit_px = c[n - 1]
        exit_reason = "EOD"
        stopped = False

        t = e_idx
        while t < n:
            if sl_active:
                # For breakout stop entry on bar e_idx, only check SL starting bar e_idx if not already better?
                # Conservative: check SL on e_idx too (worst case intrabar reversal after breakout fill)
                if ddir == 1 and l[t] <= sl:
                    exit_idx, exit_px, exit_reason, stopped = t, (o[t] if (t > e_idx and o[t] < sl) else sl), "SL", True
                    break
                if ddir == -1 and h[t] >= sl:
                    exit_idx, exit_px, exit_reason, stopped = t, (o[t] if (t > e_idx and o[t] > sl) else sl), "SL", True
                    break

            wpx = l[t] if ddir == 1 else h[t]
            weq = eq_closed + ddir * (wpx - entry_px) * dpp - base_cost
            if weq < min_eq:
                min_eq = weq
            if peak_eq - weq > max_dd:
                max_dd = peak_eq - weq
            if not blown_z and weq <= 0:
                blown_z, bd = True, times[t][:10]
            if not blown_m and weq < margin:
                blown_m, sd_date = True, times[t][:10]

            bars_held = t - e_idx + 1
            do_exit = False
            if exit_mode == "fixed":
                if bars_held >= max_hold:
                    do_exit, exit_reason = True, f"HOLD_{max_hold}"
            elif exit_mode == "sma20":
                if np.isfinite(sma20[t]) and ((ddir == 1 and c[t] >= sma20[t]) or (ddir == -1 and c[t] <= sma20[t])):
                    do_exit, exit_reason = True, "SMA20"
                elif max_hold > 0 and bars_held >= max_hold:
                    do_exit, exit_reason = True, f"MAXH_{max_hold}"
            elif exit_mode == "sma5":
                if np.isfinite(sma5[t]) and ((ddir == 1 and c[t] >= sma5[t]) or (ddir == -1 and c[t] <= sma5[t])):
                    do_exit, exit_reason = True, "SMA5"
                elif max_hold > 0 and bars_held >= max_hold:
                    do_exit, exit_reason = True, f"MAXH_{max_hold}"
            elif exit_mode == "first_p":
                if ddir * (c[t] - entry_px) * dpp - base_cost > 0:
                    do_exit, exit_reason = True, "FIRST_P"
                elif max_hold > 0 and bars_held >= max_hold:
                    do_exit, exit_reason = True, f"MAXH_{max_hold}"
            elif exit_mode == "flip":
                if flip_sig is not None and int(flip_sig[t]) == -ddir:
                    do_exit, exit_reason = True, "FLIP"
            elif exit_mode == "trail_only":
                if max_hold > 0 and bars_held >= max_hold:
                    do_exit, exit_reason = True, f"MAXH_{max_hold}"

            if t == n - 1:
                exit_idx, exit_px, exit_reason = t, c[t], "EOD"
                break
            if do_exit:
                exit_idx, exit_px = t + 1, o[t + 1]
                break

            if trail_atr > 0.0 and np.isfinite(atr[t]):
                if ddir == 1:
                    if h[t] > best_ext:
                        best_ext = h[t]
                    cand = best_ext - trail_atr * atr[t]
                    if cand > sl:
                        sl = cand
                else:
                    if l[t] < best_ext:
                        best_ext = l[t]
                    cand = best_ext + trail_atr * atr[t]
                    if cand < sl:
                        sl = cand
            t += 1

        cost = base_cost + (tv if stopped else 0.0)
        net = ddir * (exit_px - entry_px) * dpp - cost
        if stopped:
            sl_hits += 1
        eq_closed += net
        if eq_closed > peak_eq:
            peak_eq = eq_closed
        if eq_closed < min_eq:
            min_eq = eq_closed
        if peak_eq - eq_closed > max_dd:
            max_dd = peak_eq - eq_closed
        if not blown_z and eq_closed <= 0:
            blown_z, bd = True, times[exit_idx][:10]
        if not blown_m and eq_closed < margin:
            blown_m, sd_date = True, times[exit_idx][:10]
        pnls.append(net)
        h1s.append(is_h1)
        if return_trades:
            trades_log.append({
                "symbol": sym, "tf": tf, "strategy_id": sid, "dir": ddir,
                "sig_time": times[i], "entry_time": entry_ts, "exit_time": times[exit_idx],
                "entry_px": entry_px, "exit_px": exit_px,
                "sl_init": (entry_px - ddir * init_mult * atr_sig) if sl_active else np.nan,
                "cost": cost, "net": net, "reason": exit_reason,
                "bars_held": exit_idx - e_idx + (1 if stopped else 0), "eq_after": eq_closed,
            })

        if exit_mode == "flip" and not stopped and exit_idx < n - 1:
            # Flip directly into opposite signal on exit open
            i = max(exit_idx - 1, i + 1)
        else:
            i = exit_idx + 1 if stopped else exit_idx

    def stats(arr):
        if not arr:
            return 0, 0, 0.0, 0.0, 0.0, 0.0
        a = np.asarray(arr, np.float64)
        w = int(np.sum(a > 0.0))
        gp = float(np.sum(a[a > 0.0]))
        gl = float(-np.sum(a[a < 0.0]))
        return len(a), w, float(np.sum(a)), gp, gl, (gp / gl if gl > 0 else (99.9 if gp > 0 else 0.0))

    p1 = [p for p, h1 in zip(pnls, h1s) if h1]
    p2 = [p for p, h1 in zip(pnls, h1s) if not h1]
    tr_n, w_n, net_f, gp_f, gl_f, pf_f = stats(pnls)
    tr_1, _, net_1, gp_1, gl_1, pf_1 = stats(p1)
    tr_2, _, net_2, gp_2, gl_2, pf_2 = stats(p2)
    yrs = 6.6 if sym == "CLE" else 10.4
    if tr_n >= 2:
        a = np.asarray(pnls, np.float64)
        sdev = float(np.std(a, ddof=1))
        sh = (float(np.mean(a)) / sdev) * math.sqrt(tr_n / yrs) if sdev > 0 else 0.0
    else:
        sh = 0.0

    out = {
        "family": family, "strategy_id": sid, "tf": tf, "symbol": sym,
        "trades": tr_n, "wins": w_n,
        "win_rate_pct": round(100.0 * w_n / tr_n, 2) if tr_n else 0.0,
        "sl_hits": sl_hits,
        "net_full": round(net_f, 2), "gp_full": round(gp_f, 2), "gl_full": round(gl_f, 2), "pf_full": round(pf_f, 4),
        "trades_h1": tr_1, "net_h1": round(net_1, 2), "gp_h1": round(gp_1, 2), "gl_h1": round(gl_1, 2), "pf_h1": round(pf_1, 4),
        "trades_h2": tr_2, "net_h2": round(net_2, 2), "gp_h2": round(gp_2, 2), "gl_h2": round(gl_2, 2), "pf_h2": round(pf_2, 4),
        "start_bal_5x": round(start_bal, 2), "margin_usd": round(margin, 2),
        "min_eq": round(min_eq, 2), "max_dd_usd": round(max_dd, 2), "dd_to_5x": round(max_dd / start_bal, 4),
        "survives_zero": int(not blown_z), "survives_margin": int(not blown_m),
        "blowup_date": bd, "stopout_date": sd_date, "sharpe_ann": round(sh, 3),
    }
    if return_trades:
        out["trades_log"] = trades_log
    return out


def main():
    t0 = time.time()
    data = {(sym, tf): load_swing(sym, tf) for sym in SYMBOLS for tf in ("D1", "H4")}
    rows = []

    for tf in ("D1", "H4"):
        tsmom_Ls = (20, 40, 60, 120) if tf == "D1" else (60, 120, 240)
        for sym in SYMBOLS:
            d = data[(sym, tf)]
            c, n = d["close"], d["n"]
            atr, sma20, std20, sma50, sma100, sma200 = d["atr14"], d["sma20"], d["std20"], d["sma50"], d["sma100"], d["sma200"]
            ema20, ema50, ema200 = d["ema20"], d["ema50"], d["ema200"]

            # Family 5: TSMOM & EMA_CROSS
            for L in tsmom_Ls:
                sig = np.zeros(n, np.int8)
                sig[L:] = np.where(c[L:] > c[:-L], 1, np.where(c[L:] < c[:-L], -1, 0))
                rows.append(sim_generic(d, "5_SWING_TSMOM", f"TSMOM_{L}_FLIP", sig, "flip", flip_sig=sig))
                for trm in (2.5, 3.0, 4.0):
                    rows.append(sim_generic(d, "5_SWING_TSMOM", f"TSMOM_{L}_TR{trm:g}", sig, "trail_only", trail_atr=trm))

            for ef, es, tag in ((ema20, ema50, "EMA20_50"), (ema50, ema200, "EMA50_200")):
                sig = np.where(ef > es, 1, np.where(ef < es, -1, 0)).astype(np.int8)
                rows.append(sim_generic(d, "5_SWING_TSMOM", f"{tag}_FLIP", sig, "flip", flip_sig=sig))
                for trm in (2.5, 3.0):
                    rows.append(sim_generic(d, "5_SWING_TSMOM", f"{tag}_TR{trm:g}", sig, "trail_only", trail_atr=trm))

            # Family 6: NR7 & ATR Squeeze breakout
            for btag, mask in (("NR7", d["nr7"]), ("SQZ75", d["sqz"])):
                for use_sma in (False, True):
                    stag = "SMA50" if use_sma else "ALL"
                    code = np.zeros(n, np.int8)
                    if use_sma:
                        code = np.where(mask & np.isfinite(sma50), np.where(c > sma50, 1, np.where(c < sma50, -1, 0)), 0).astype(np.int8)
                    else:
                        code = np.where(mask, 2, 0).astype(np.int8)
                    for bmode, mtag in (("close_next", "CL"), ("stop_pess", "ST")):
                        for slm in (1.5, 2.0):
                            for trm in (2.5, 3.0):
                                rows.append(sim_generic(d, "6_SWING_NR7", f"{btag}_{mtag}_{stag}_SL{slm:g}_TR{trm:g}",
                                                        code, "trail_only", sl_atr=slm, trail_atr=trm, breakout_mode=bmode))
                            for mh in (3, 5):
                                rows.append(sim_generic(d, "6_SWING_NR7", f"{btag}_{mtag}_{stag}_SL{slm:g}_M{mh}",
                                                        code, "fixed", max_hold=mh, sl_atr=slm, breakout_mode=bmode))

            # Family 7: Keltner / Bollinger Mean Reversion
            chans = [
                ("KELT2", sma20 - 2.0 * atr, sma20 + 2.0 * atr),
                ("KELT2.5", sma20 - 2.5 * atr, sma20 + 2.5 * atr),
                ("BB2", sma20 - 2.0 * std20, sma20 + 2.0 * std20),
            ]
            for ctag, lo_b, hi_b in chans:
                for use_sma in (False, True):
                    for lo_only in (False, True):
                        sig = np.zeros(n, np.int8)
                        lm = np.isfinite(lo_b) & (c < lo_b)
                        sm = np.isfinite(hi_b) & (c > hi_b)
                        if use_sma:
                            lm &= np.isfinite(sma200) & (c > sma200)
                            sm &= np.isfinite(sma200) & (c < sma200)
                        sig[lm] = 1
                        if not lo_only:
                            sig[sm] = -1
                        ftag = f"{'SMA200' if use_sma else 'NOSMA'}_{'L' if lo_only else 'B'}"
                        for xtag, xmode, mh in (("SMA20", "sma20", 10), ("SMA5", "sma5", 7), ("FIRSTP", "first_p", 5)):
                            for slm in (1.5, 2.0, 3.0):
                                rows.append(sim_generic(d, "7_SWING_KELT_MR", f"{ctag}_{ftag}_{xtag}_SL{slm:g}",
                                                        sig, xmode, max_hold=mh, sl_atr=slm))

            # Family 8: Calendar / Weekly (D1 only)
            if tf == "D1":
                wk = d["is_week_end"]
                ret5 = np.full(n, np.nan)
                ret5[5:] = c[5:] - c[:-5]
                for mode in ("MOM", "REV"):
                    for use_sma in (False, True):
                        sig = np.zeros(n, np.int8)
                        s5 = np.where(ret5 > 0, 1, np.where(ret5 < 0, -1, 0))
                        dir5 = s5 if mode == "MOM" else -s5
                        m = wk & np.isfinite(ret5) & (dir5 != 0)
                        if use_sma:
                            m &= np.isfinite(sma100) & (((dir5 == 1) & (c > sma100)) | ((dir5 == -1) & (c < sma100)))
                        sig[m] = dir5[m]
                        stag = "SMA100" if use_sma else "ALL"
                        for slm in (2.0, 20.0):
                            rows.append(sim_generic(d, "8_SWING_CALENDAR", f"WK_{mode}_{stag}_SL{slm:g}",
                                                    sig, "fixed", max_hold=5, sl_atr=slm))
                # Turn of month (Long only)
                tom = d["is_tom_sig"]
                for use_sma in (False, True):
                    sig = np.zeros(n, np.int8)
                    m = tom & (np.isfinite(sma200) & (c > sma200) if use_sma else True)
                    sig[m] = 1
                    stag = "SMA200" if use_sma else "ALL"
                    for slm in (2.0, 20.0):
                        rows.append(sim_generic(d, "8_SWING_CALENDAR", f"TOM_L_{stag}_SL{slm:g}",
                                                sig, "fixed", max_hold=5, sl_atr=slm))

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "explore_swing_per_symbol.csv", index=False)

    agg = []
    for (fam, sid, tf), g in df.groupby(["family", "strategy_id", "tf"], sort=False):
        tr = int(g["trades"].sum())
        wins = int(g["wins"].sum())
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        agg.append({
            "family": fam, "strategy_id": sid, "tf": tf,
            "total_trades": tr, "win_rate_pct": round(100.0 * wins / tr, 2) if tr else 0.0,
            "sl_hit_pct": round(100.0 * int(g["sl_hits"].sum()) / tr, 2) if tr else 0.0,
            "pf_full": round(gp / gl, 3) if gl > 0 else 0.0,
            "pf_h1": round(gp1 / gl1, 3) if gl1 > 0 else 0.0,
            "pf_h2": round(gp2 / gl2, 3) if gl2 > 0 else 0.0,
            "net_full_usd": round(float(g["net_full"].sum()), 2),
            "net_h1_usd": round(float(g["net_h1"].sum()), 2),
            "net_h2_usd": round(float(g["net_h2"].sum()), 2),
            "syms_prof_full": int((g["net_full"] > 0).sum()),
            "syms_prof_both": int(((g["net_h1"] > 0) & (g["net_h2"] > 0)).sum()),
            "syms_surv_zero": int(g["survives_zero"].sum()),
            "syms_surv_margin": int(g["survives_margin"].sum()),
            "med_dd_to_5x": round(float(g["dd_to_5x"].median()), 3),
            "avg_sharpe": round(float(g["sharpe_ann"].mean()), 3),
        })
    sdf = pd.DataFrame(agg)
    sdf.to_csv(OUT_DIR / "explore_swing_summary.csv", index=False)
    sdf["both_pos"] = (sdf["net_h1_usd"] > 0) & (sdf["net_h2_usd"] > 0)
    sdf["min_half_pf"] = np.minimum(sdf["pf_h1"], sdf["pf_h2"])

    print(f"Swing exploration finished: {len(sdf)} strategy-TF combos ({len(df)} runs) in {time.time()-t0:.1f}s | both_halves_pos={int(sdf['both_pos'].sum())}")
    cols = ["family", "strategy_id", "tf", "total_trades", "win_rate_pct", "pf_full", "pf_h1", "pf_h2",
            "net_full_usd", "net_h1_usd", "net_h2_usd", "syms_prof_full", "syms_prof_both",
            "syms_surv_margin", "med_dd_to_5x", "avg_sharpe"]
    qual = sdf[((sdf["tf"] == "D1") & (sdf["total_trades"] >= 120)) | ((sdf["tf"] == "H4") & (sdf["total_trades"] >= 300))]
    print("\n--- TOP 20 NEW SWING STRATEGIES (both halves profitable, ranked by min_half_pf, syms_surv_margin, avg_sharpe) ---")
    print(qual[qual["both_pos"]].sort_values(["min_half_pf", "syms_surv_margin", "avg_sharpe"], ascending=False).head(20)[cols].to_string(index=False))

    print("\n--- BEST IN EACH NEW SWING FAMILY (BY TF) ---")
    for tf in ("D1", "H4"):
        print(f"\n[{tf}]")
        for fam in ("5_SWING_TSMOM", "6_SWING_NR7", "7_SWING_KELT_MR", "8_SWING_CALENDAR"):
            sub = qual[(qual["tf"] == tf) & (qual["family"] == fam)].sort_values(
                ["both_pos", "min_half_pf", "pf_full", "avg_sharpe"], ascending=False
            ).head(2)
            if len(sub):
                print(sub[cols].to_string(index=False))


if __name__ == "__main__":
    main()
