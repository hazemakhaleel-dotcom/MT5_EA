#!/usr/bin/env python3
"""Part 1: Cost-to-bar-range feasibility (M1..D1) + Intraday families (M5, M15, H1) across 8 commodities."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt

BASE_DIR = rt.BASE_DIR
OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD


def hhmm_int(ts_arr: np.ndarray) -> np.ndarray:
    """Fast YYYY-MM-DD HH:MM:SS -> HH*100 + MM int array."""
    s = pd.Series(ts_arr)
    return (s.str.slice(11, 13).astype(np.int32) * 100 + s.str.slice(14, 16).astype(np.int32)).to_numpy()


def date_str(ts_arr: np.ndarray) -> np.ndarray:
    return pd.Series(ts_arr).str.slice(0, 10).to_numpy()


def build_prev_d1_map(symbol: str) -> pd.DataFrame:
    """Strictly causal prior closed D1 ATR(14) and SMA(50) keyed by trading date."""
    df = pd.read_csv(BASE_DIR / symbol / "D1.csv", usecols=["time", "high", "low", "close"])
    if symbol == "CLE":
        df = df[df["time"] >= "2020-05-01"].reset_index(drop=True)
    h = df["high"].to_numpy(np.float64)
    l = df["low"].to_numpy(np.float64)
    c = df["close"].to_numpy(np.float64)
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    atr14 = pd.Series(tr).rolling(14, min_periods=14).mean().shift(1)
    sma50 = pd.Series(c).rolling(50, min_periods=50).mean().shift(1)
    prev_c = pd.Series(c).shift(1)
    out = pd.DataFrame({
        "date": df["time"].str.slice(0, 10),
        "prev_atr": atr14,
        "prev_sma50": sma50,
        "prev_close": prev_c,
    })
    return out


def part_1a_feasibility():
    tfs = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
    print("=== PART 1A: COST (% OF MEDIAN BAR RANGE) ACROSS ALL TIMEFRAMES ===")
    print(f"(Round-turn cost = 10y empirical spread + ${RT_FEE_USD:.2f} AMP fee; M1 uses 2024-2026 sample)")
    header = f"{'SYM':<4} {'COST$':>6} | " + " | ".join(f"{tf:>6}" for tf in tfs)
    print(header)
    print("-" * len(header))
    rows = []
    for sym in SYMBOLS:
        dpp, tv, sp_usd, margin = SPECS[sym]
        cost = sp_usd + RT_FEE_USD
        vals = []
        row = {"symbol": sym, "cost_usd": round(cost, 2)}
        for tf in tfs:
            if tf == "M1":
                df = pd.read_csv(BASE_DIR / sym / "M1.csv", usecols=["time", "high", "low"])
                df = df[df["time"] >= "2024-01-01"]
            else:
                df = pd.read_csv(BASE_DIR / sym / f"{tf}.csv", usecols=["time", "high", "low"])
                if sym == "CLE":
                    df = df[df["time"] >= "2020-05-01"]
            med_rng_usd = float(np.median((df["high"].to_numpy() - df["low"].to_numpy()) * dpp))
            pct = 100.0 * cost / med_rng_usd if med_rng_usd > 0 else 999.0
            vals.append(f"{pct:5.1f}%")
            row[f"{tf}_rng_usd"] = round(med_rng_usd, 2)
            row[f"{tf}_cost_pct"] = round(pct, 1)
        rows.append(row)
        print(f"{sym:<4} {cost:>6.2f} | " + " | ".join(f"{v:>6}" for v in vals))
    pd.DataFrame(rows).to_csv(OUT_DIR / "explore_feasibility_cost_pct.csv", index=False)


def score_trades(family, sid, tf, sym, trades_pnls, trades_h1, sl_hits, dd_tuple, split_ts=""):
    margin = SPECS[sym][3]
    start_bal = 5.0 * margin
    eq_closed, peak_eq, min_eq, max_dd, blown_z, blown_m, bd, sd_date = dd_tuple

    def stats(arr):
        if not arr:
            return 0, 0, 0.0, 0.0, 0.0, 0.0
        a = np.asarray(arr, np.float64)
        w = int(np.sum(a > 0.0))
        gp = float(np.sum(a[a > 0.0]))
        gl = float(-np.sum(a[a < 0.0]))
        pf = gp / gl if gl > 0 else (99.9 if gp > 0 else 0.0)
        return len(a), w, float(np.sum(a)), gp, gl, pf

    p1 = [p for p, h in zip(trades_pnls, trades_h1) if h]
    p2 = [p for p, h in zip(trades_pnls, trades_h1) if not h]
    tr_n, w_n, net_f, gp_f, gl_f, pf_f = stats(trades_pnls)
    tr_1, _, net_1, gp_1, gl_1, pf_1 = stats(p1)
    tr_2, _, net_2, gp_2, gl_2, pf_2 = stats(p2)
    if tr_n >= 2:
        a = np.asarray(trades_pnls, np.float64)
        sdev = float(np.std(a, ddof=1))
        yrs = 6.6 if sym == "CLE" else 10.4
        sh = (float(np.mean(a)) / sdev) * math.sqrt(tr_n / yrs) if sdev > 0 else 0.0
    else:
        sh = 0.0

    return {
        "family": family, "strategy_id": sid, "tf": tf, "symbol": sym,
        "trades": tr_n, "wins": w_n,
        "win_rate_pct": round(100.0 * w_n / tr_n, 2) if tr_n else 0.0,
        "sl_hits": sl_hits,
        "net_full": round(net_f, 2), "gp_full": round(gp_f, 2), "gl_full": round(gl_f, 2),
        "pf_full": round(pf_f, 4),
        "trades_h1": tr_1, "net_h1": round(net_1, 2), "gp_h1": round(gp_1, 2), "gl_h1": round(gl_1, 2),
        "pf_h1": round(pf_1, 4),
        "trades_h2": tr_2, "net_h2": round(net_2, 2), "gp_h2": round(gp_2, 2), "gl_h2": round(gl_2, 2),
        "pf_h2": round(pf_2, 4),
        "start_bal_5x": round(start_bal, 2), "margin_usd": round(margin, 2),
        "min_eq": round(min_eq, 2), "max_dd_usd": round(max_dd, 2),
        "dd_to_5x": round(max_dd / start_bal, 4),
        "survives_zero": int(not blown_z), "survives_margin": int(not blown_m),
        "blowup_date": bd, "stopout_date": sd_date, "sharpe_ann": round(sh, 3),
    }


def load_intra(symbol: str, tf: str, d1_map: pd.DataFrame):
    df = pd.read_csv(BASE_DIR / symbol / f"{tf}.csv",
                     usecols=["time", "open", "high", "low", "close", "tick_volume", "real_volume"])
    if symbol == "CLE":
        df = df[df["time"] >= "2020-05-01"].reset_index(drop=True)
    df["date"] = df["time"].str.slice(0, 10)
    df["hhmm"] = df["time"].str.slice(11, 13).astype(np.int32) * 100 + df["time"].str.slice(14, 16).astype(np.int32)
    df = df.merge(d1_map, on="date", how="left")
    split_ts = "2023-07-01" if symbol == "CLE" else "2022-01-01"
    vol = df["real_volume"].to_numpy(np.float64)
    tvol = df["tick_volume"].to_numpy(np.float64)
    # Fallback to tick_volume only if real_volume is zero on a bar
    v_eff = np.where(vol > 0, vol, np.maximum(tvol, 0.0))

    # Precompute daily-reset session VWAP and expanding intraday std of (tp - vwap)
    h = df["high"].to_numpy(np.float64)
    l = df["low"].to_numpy(np.float64)
    c = df["close"].to_numpy(np.float64)
    tp = (h + l + c) / 3.0
    dates = df["date"].to_numpy()
    n = len(c)
    vwap = np.full(n, np.nan, np.float64)
    vstd = np.full(n, np.nan, np.float64)
    # Group day slices
    chg = np.flatnonzero(dates[1:] != dates[:-1]) + 1
    starts = np.concatenate(([0], chg))
    ends = np.concatenate((chg, [n]))
    day_slices = list(zip(starts.tolist(), ends.tolist()))

    for s, e in day_slices:
        vs = v_eff[s:e]
        tps = tp[s:e]
        cv = np.cumsum(vs)
        cpv = np.cumsum(tps * vs)
        cpv2 = np.cumsum(tps * tps * vs)
        ok = cv > 0
        vw = np.where(ok, cpv / np.where(ok, cv, 1.0), np.nan)
        var = np.where(ok, np.maximum(cpv2 / np.where(ok, cv, 1.0) - vw * vw, 0.0), np.nan)
        vwap[s:e] = vw
        vstd[s:e] = np.sqrt(var)

    # Precompute H1 indicators only when tf == "H1"
    extra = {}
    if tf == "H1":
        pc = np.empty_like(c)
        pc[0] = c[0]
        pc[1:] = c[:-1]
        tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
        extra["atr14"] = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
        hs = pd.Series(h)
        ls = pd.Series(l)
        cs = pd.Series(c)
        for L in (12, 24, 48):
            extra[f"hi_{L}"] = hs.shift(1).rolling(L, min_periods=L).max().to_numpy()
            extra[f"lo_{L}"] = ls.shift(1).rolling(L, min_periods=L).min().to_numpy()
        extra["ema20"] = cs.ewm(span=20, adjust=False).mean().to_numpy()

    return {
        "symbol": symbol, "tf": tf, "n": n,
        "times": df["time"].to_numpy(str),
        "dates": dates, "hhmm": df["hhmm"].to_numpy(np.int32),
        "open": df["open"].to_numpy(np.float64),
        "high": h, "low": l, "close": c,
        "prev_atr": df["prev_atr"].to_numpy(np.float64),
        "prev_sma50": df["prev_sma50"].to_numpy(np.float64),
        "prev_close": df["prev_close"].to_numpy(np.float64),
        "vwap": vwap, "vstd": vstd,
        "day_slices": day_slices,
        "h1_mask": (df["time"].to_numpy(str) < split_ts),
        "flat_hhmm": 1815 if symbol in ("ZSE", "ZCE") else 1830,
        "extra": extra,
    }


def run_day_trade_sim(d, d_idx_list, family, sid, trade_finder):
    """Generic EOD-flat intraday simulator: trade_finder(s, e) -> None or (d_dir, e_idx, entry_px, sl_px, tp_px, vwap_exit_flag)."""
    sym = d["symbol"]
    tf = d["tf"]
    o, h, l, c, times, h1m = d["open"], d["high"], d["low"], d["close"], d["times"], d["h1_mask"]
    vwap = d["vwap"]
    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    eq_closed = 5.0 * margin
    peak_eq = eq_closed
    min_eq = eq_closed
    max_dd = 0.0
    blown_z, blown_m = False, False
    bd, sd_date = "", ""
    pnls, h1s = [], []
    sl_hits = 0
    flat_hh = d["flat_hhmm"]
    hhmm = d["hhmm"]

    for s, e in d_idx_list:
        res = trade_finder(s, e)
        if res is None:
            continue
        ddir, e_idx, entry_px, sl_px, tp_px, exit_on_vwap = res
        if e_idx >= e:
            continue
        # Last tradable bar index before EOD flatten
        last_t = e - 1
        while last_t > e_idx and hhmm[last_t] > flat_hh:
            last_t -= 1

        stopped = False
        exit_px = c[last_t]
        exit_t = last_t

        for t in range(e_idx, last_t + 1):
            # 1) Pessimistic SL first
            if sl_px is not None:
                if ddir == 1 and l[t] <= sl_px:
                    exit_px = o[t] if o[t] < sl_px else sl_px
                    exit_t = t
                    stopped = True
                    break
                if ddir == -1 and h[t] >= sl_px:
                    exit_px = o[t] if o[t] > sl_px else sl_px
                    exit_t = t
                    stopped = True
                    break

            # 2) Intrabar MTM worst check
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

            # 3) Intrabar TP check (after SL on same bar)
            if tp_px is not None:
                if ddir == 1 and h[t] >= tp_px:
                    exit_px = o[t] if o[t] > tp_px else tp_px
                    exit_t = t
                    break
                if ddir == -1 and l[t] <= tp_px:
                    exit_px = o[t] if o[t] < tp_px else tp_px
                    exit_t = t
                    break

            # 4) Close-based VWAP mean-reversion exit -> fill next bar open
            if exit_on_vwap and np.isfinite(vwap[t]):
                if (ddir == 1 and c[t] >= vwap[t]) or (ddir == -1 and c[t] <= vwap[t]):
                    if t < last_t:
                        exit_px = o[t + 1]
                        exit_t = t + 1
                    else:
                        exit_px = c[t]
                        exit_t = t
                    break

            if t == last_t:
                exit_px = c[t]
                exit_t = t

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
            blown_z, bd = True, times[exit_t][:10]
        if not blown_m and eq_closed < margin:
            blown_m, sd_date = True, times[exit_t][:10]

        pnls.append(net)
        h1s.append(bool(h1m[e_idx]))

    return score_trades(family, sid, tf, sym, pnls, h1s, sl_hits,
                        (eq_closed, peak_eq, min_eq, max_dd, blown_z, blown_m, bd, sd_date))


def run_h1_trend_sim(d, sid, kind, p1, p2, tr_mult, us_only, eod_flat):
    sym = d["symbol"]
    o, h, l, c, times, hhmm, h1m = d["open"], d["high"], d["low"], d["close"], d["times"], d["hhmm"], d["h1_mask"]
    n = d["n"]
    atr = d["extra"]["atr14"]
    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    flat_hh = d["flat_hhmm"]

    if kind == "donchian":
        hi_e, lo_e = d["extra"][f"hi_{p1}"], d["extra"][f"lo_{p1}"]
        hi_x, lo_x = d["extra"][f"hi_{p2}"], d["extra"][f"lo_{p2}"]
    else:
        ema = d["extra"]["ema20"]
        hi_e = ema + p2 * atr
        lo_e = ema - p2 * atr
        hi_x, lo_x = ema, ema

    eq_closed = 5.0 * margin
    peak_eq = eq_closed
    min_eq = eq_closed
    max_dd = 0.0
    blown_z, blown_m = False, False
    bd, sd_date = "", ""
    pnls, h1s = [], []
    sl_hits = 0

    i = 60
    while i < n - 1:
        if us_only and not (1200 <= hhmm[i] <= 1800):
            i += 1
            continue
        if not np.isfinite(atr[i]) or atr[i] <= 0 or not np.isfinite(hi_e[i]):
            i += 1
            continue
        ddir = 0
        if c[i] > hi_e[i]:
            ddir = 1
        elif c[i] < lo_e[i]:
            ddir = -1
        if ddir == 0:
            i += 1
            continue

        e_idx = i + 1
        if eod_flat and hhmm[e_idx] >= flat_hh:
            i += 1
            continue
        entry_px = o[e_idx]
        entry_date = d["dates"][e_idx]
        sl = entry_px - ddir * tr_mult * atr[i]
        best_ext = entry_px
        stopped = False
        exit_idx = n - 1
        exit_px = c[n - 1]

        t = e_idx
        while t < n:
            if ddir == 1 and l[t] <= sl:
                exit_idx, exit_px, stopped = t, (o[t] if o[t] < sl else sl), True
                break
            if ddir == -1 and h[t] >= sl:
                exit_idx, exit_px, stopped = t, (o[t] if o[t] > sl else sl), True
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

            do_exit = False
            if kind == "donchian":
                if (ddir == 1 and np.isfinite(lo_x[t]) and c[t] < lo_x[t]) or (
                    ddir == -1 and np.isfinite(hi_x[t]) and c[t] > hi_x[t]
                ):
                    do_exit = True
            else:
                if (ddir == 1 and c[t] < hi_x[t]) or (ddir == -1 and c[t] > lo_x[t]):
                    do_exit = True

            if eod_flat and (d["dates"][t] != entry_date or hhmm[t] >= flat_hh):
                exit_idx, exit_px = t, c[t]
                break
            if t == n - 1:
                exit_idx, exit_px = t, c[t]
                break
            if do_exit:
                exit_idx, exit_px = t + 1, o[t + 1]
                break

            if np.isfinite(atr[t]):
                if ddir == 1:
                    if h[t] > best_ext:
                        best_ext = h[t]
                    cand = best_ext - tr_mult * atr[t]
                    if cand > sl:
                        sl = cand
                else:
                    if l[t] < best_ext:
                        best_ext = l[t]
                    cand = best_ext + tr_mult * atr[t]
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
        h1s.append(bool(h1m[e_idx]))
        i = exit_idx + 1 if stopped else exit_idx

    return score_trades("4_H1_TREND", sid, "H1", sym, pnls, h1s, sl_hits,
                        (eq_closed, peak_eq, min_eq, max_dd, blown_z, blown_m, bd, sd_date))


def summarize(df: pd.DataFrame, out_name: str):
    agg = []
    for (fam, sid, tf), g in df.groupby(["family", "strategy_id", "tf"], sort=False):
        tr = int(g["trades"].sum())
        wins = int(g["wins"].sum())
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        agg.append({
            "family": fam, "strategy_id": sid, "tf": tf,
            "total_trades": tr,
            "win_rate_pct": round(100.0 * wins / tr, 2) if tr else 0.0,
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
    sdf.to_csv(OUT_DIR / out_name, index=False)
    return sdf


def main():
    t0 = time.time()
    part_1a_feasibility()
    print(f"\nFeasibility done in {time.time()-t0:.1f}s\n", flush=True)

    d1_maps = {sym: build_prev_d1_map(sym) for sym in SYMBOLS}
    rows = []

    for tf in ("M5", "M15"):
        t_tf = time.time()
        min_or_bars = 2 if tf == "M5" else 1
        for sym in SYMBOLS:
            d = load_intra(sym, tf, d1_maps[sym])
            o, h, l, c, hhmm = d["open"], d["high"], d["low"], d["close"], d["hhmm"]
            patr, psma, pc_d1 = d["prev_atr"], d["prev_sma50"], d["prev_close"]
            vwap, vstd = d["vwap"], d["vstd"]
            flat_hh = d["flat_hhmm"]
            ds = d["day_slices"]

            # Family 1: ORB
            for or_s, or_e, wtag in ((1300, 1330, "1300_1330"), (1330, 1400, "1330_1400"), (1300, 1400, "1300_1400")):
                # Pre-extract OR high/low per day once
                or_cache = []
                for s, e in ds:
                    hm = hhmm[s:e]
                    om = (hm >= or_s) & (hm < or_e)
                    if om.sum() < min_or_bars:
                        or_cache.append(None)
                        continue
                    idx_or = np.flatnonzero(om) + s
                    or_hi = float(np.max(h[idx_or]))
                    or_lo = float(np.min(l[idx_or]))
                    atr_d = patr[s]
                    sma_d = psma[s]
                    pc_d = pc_d1[s]
                    if not np.isfinite(atr_d) or atr_d <= 0 or or_hi <= or_lo:
                        or_cache.append(None)
                        continue
                    # First breakout bar index in [or_e, 1630)
                    bm = (hm >= or_e) & (hm < 1630)
                    bidx = np.flatnonzero(bm) + s
                    trig = None
                    for k in bidx:
                        if c[k] > or_hi:
                            trig = (1, k, or_hi, or_lo, atr_d, sma_d, pc_d)
                            break
                        if c[k] < or_lo:
                            trig = (-1, k, or_hi, or_lo, atr_d, sma_d, pc_d)
                            break
                    or_cache.append(trig)

                for flt in ("NONE", "SMOR", "SMA50"):
                    for sl_mode in ("EDGE", "ATR05"):
                        for tp_r in (0.0, 1.5, 2.0):
                            tptag = "EOD" if tp_r == 0.0 else f"TP{tp_r:g}R"
                            sid = f"ORB_{wtag}_{flt}_{sl_mode}_{tptag}"
                            def make_orb_fn(cache, flt_m, sl_m, tp_m):
                                ds_map = {se: tr for se, tr in zip(ds, cache)}
                                def fn(s, e):
                                    tr = ds_map[(s, e)]
                                    if tr is None:
                                        return None
                                    ddir, k, or_hi, or_lo, atr_d, sma_d, pc_d = tr
                                    if k + 1 >= e or hhmm[k + 1] >= flat_hh:
                                        return None
                                    if flt_m == "SMOR" and (or_hi - or_lo) > 0.75 * atr_d:
                                        return None
                                    if flt_m == "SMA50":
                                        if not np.isfinite(sma_d) or not np.isfinite(pc_d):
                                            return None
                                        if ddir == 1 and pc_d <= sma_d:
                                            return None
                                        if ddir == -1 and pc_d >= sma_d:
                                            return None
                                    epx = o[k + 1]
                                    if sl_m == "EDGE":
                                        slp = or_lo if ddir == 1 else or_hi
                                        r_dist = ddir * (epx - slp)
                                        if r_dist <= 0:
                                            return None
                                    else:
                                        r_dist = 0.5 * atr_d
                                        slp = epx - ddir * r_dist
                                    tpp = (epx + ddir * tp_m * r_dist) if tp_m > 0 else None
                                    return (ddir, k + 1, epx, slp, tpp, False)
                                return fn
                            rows.append(run_day_trade_sim(d, ds, "1_INTRA_ORB", sid, make_orb_fn(or_cache, flt, sl_mode, tp_r)))

            # Family 2: VWAP Mean Reversion
            for sc_mode, ks in (("STD", (2.0, 2.5)), ("ATR", (0.5, 0.75))):
                for k_val in ks:
                    for sl_m in (0.5, 0.75):
                        sid = f"VWAP_{sc_mode}{k_val:g}_SL{sl_m:g}ATR"
                        def make_vwap_fn(sm, kv, slmult):
                            def fn(s, e):
                                atr_d = patr[s]
                                if not np.isfinite(atr_d) or atr_d <= 0:
                                    return None
                                hm = hhmm[s:e]
                                wm = (hm >= 1330) & (hm < 1700)
                                idxs = np.flatnonzero(wm) + s
                                for k in idxs:
                                    vw = vwap[k]
                                    if not np.isfinite(vw):
                                        continue
                                    sc = vstd[k] if sm == "STD" else atr_d
                                    if not np.isfinite(sc) or sc <= 0:
                                        continue
                                    ddir = 0
                                    if c[k] < vw - kv * sc:
                                        ddir = 1
                                    elif c[k] > vw + kv * sc:
                                        ddir = -1
                                    if ddir != 0 and k + 1 < e and hhmm[k + 1] < flat_hh:
                                        epx = o[k + 1]
                                        slp = epx - ddir * slmult * atr_d
                                        return (ddir, k + 1, epx, slp, None, True)
                                return None
                            return fn
                        rows.append(run_day_trade_sim(d, ds, "2_INTRA_VWAP", sid, make_vwap_fn(sc_mode, k_val, sl_m)))

            # Family 3: Overnight drift fade/follow at US open (M15 only)
            if tf == "M15":
                for k_val in (0.4, 0.7):
                    for mode in ("FADE", "MOM"):
                        for sl_m in (0.75, 1.0):
                            for tp_open in ((False, True) if mode == "FADE" else (False,)):
                                ttag = "_TP00" if tp_open else "_EOD"
                                sid = f"ON_{mode}_k{k_val:g}_SL{sl_m:g}{ttag}"
                                def make_on_fn(kv, md, slmult, tpo):
                                    def fn(s, e):
                                        atr_d = patr[s]
                                        if not np.isfinite(atr_d) or atr_d <= 0:
                                            return None
                                        hm = hhmm[s:e]
                                        on_idx = np.flatnonzero(hm < 1300) + s
                                        us_idx = np.flatnonzero((hm >= 1300) & (hm < 1330)) + s
                                        if len(on_idx) < 4 or len(us_idx) == 0:
                                            return None
                                        o0 = o[on_idx[0]]
                                        c_on = c[on_idx[-1]]
                                        ret = c_on - o0
                                        if abs(ret) < kv * atr_d:
                                            return None
                                        sign = 1 if ret > 0 else -1
                                        ddir = -sign if md == "FADE" else sign
                                        ei = int(us_idx[0])
                                        if hhmm[ei] >= flat_hh:
                                            return None
                                        epx = o[ei]
                                        slp = epx - ddir * slmult * atr_d
                                        tpp = o0 if (tpo and ddir * (o0 - epx) > 0) else None
                                        return (ddir, ei, epx, slp, tpp, False)
                                    return fn
                                rows.append(run_day_trade_sim(d, ds, "3_INTRA_ON", sid, make_on_fn(k_val, mode, sl_m, tp_open)))
        print(f"Completed {tf} ({len(SYMBOLS)} syms) in {time.time()-t_tf:.1f}s", flush=True)

    # Family 4: H1 Session-Filtered Volatility Breakout / Trend
    t_h1 = time.time()
    h1_cfgs = []
    for (de, dx) in ((24, 12), (48, 24)):
        for trm in (2.5, 3.0):
            for uso in (False, True):
                for ef in (False, True):
                    h1_cfgs.append((f"H1_DON_{de}_{dx}_TR{trm:g}_{'US' if uso else '24H'}_{'DAY' if ef else 'SWG'}",
                                    "donchian", de, dx, trm, uso, ef))
    for trm in (2.5, 3.0):
        for uso in (False, True):
            for ef in (False, True):
                h1_cfgs.append((f"H1_KELT20_2_TR{trm:g}_{'US' if uso else '24H'}_{'DAY' if ef else 'SWG'}",
                                "keltner", 20, 2.0, trm, uso, ef))

    for sym in SYMBOLS:
        d = load_intra(sym, "H1", d1_maps[sym])
        for sid, kind, p1, p2, trm, uso, ef in h1_cfgs:
            rows.append(run_h1_trend_sim(d, sid, kind, p1, p2, trm, uso, ef))
    print(f"Completed H1 ({len(SYMBOLS)} syms × {len(h1_cfgs)} cfgs) in {time.time()-t_h1:.1f}s", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "explore_intraday_per_symbol.csv", index=False)
    sdf = summarize(df, "explore_intraday_summary.csv")
    sdf["both_pos"] = (sdf["net_h1_usd"] > 0) & (sdf["net_h2_usd"] > 0)
    sdf["min_half_pf"] = np.minimum(sdf["pf_h1"], sdf["pf_h2"])

    print(f"\n=== PART 1B COMPLETE: {len(sdf)} intraday strategy-TF combos | both_halves_pos={int(sdf['both_pos'].sum())} ===")
    cols = ["family", "strategy_id", "tf", "total_trades", "win_rate_pct", "pf_full", "pf_h1", "pf_h2",
            "net_full_usd", "net_h1_usd", "net_h2_usd", "syms_prof_full", "syms_prof_both",
            "syms_surv_margin", "med_dd_to_5x", "avg_sharpe"]

    print("\n--- TOP 15 INTRADAY (both halves profitable, ranked by min_half_pf, syms_surv_margin, avg_sharpe) ---")
    top = sdf[sdf["both_pos"] & (sdf["total_trades"] >= 300)].sort_values(
        ["min_half_pf", "syms_surv_margin", "avg_sharpe"], ascending=False
    ).head(15)
    print(top[cols].to_string(index=False) if len(top) else "(NONE)")

    print("\n--- BEST IN EACH INTRADAY FAMILY ---")
    for fam in ("1_INTRA_ORB", "2_INTRA_VWAP", "3_INTRA_ON", "4_H1_TREND"):
        sub = sdf[sdf["family"] == fam].sort_values(
            ["both_pos", "min_half_pf", "pf_full", "net_full_usd"], ascending=False
        ).head(3)
        print(f"\n[{fam}]")
        print(sub[cols].to_string(index=False))


if __name__ == "__main__":
    main()
