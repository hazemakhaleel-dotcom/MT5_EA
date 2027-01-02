#!/usr/bin/env python3
"""Leak-free Python research study: Baseline + Trials A, B, C, D across 8 commodities on D1 & H4."""
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

BASE_DIR = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
OUT_DIR = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch")

# Exact verified specs: (dpp, tick_val, spread_10y_usd, margin_usd)
SPECS = {
    "GCE": (100.0,   10.0,  7.75,  6068.0),
    "SIE": (5000.0,  25.0, 21.50, 21354.0),
    "CLE": (1000.0,  10.0,  7.72,  1932.0),
    "NGE": (10000.0, 10.0,  9.42,  4437.0),
    "CPE": (25000.0, 12.5, 10.22,  3162.0),
    "PLE": (50.0,     5.0,  9.76,  1452.0),
    "ZSE": (50.0,    12.5,  8.69,   759.0),
    "ZCE": (50.0,    12.5,  9.09,   363.0),
}
SYMBOLS = list(SPECS.keys())
TIMEFRAMES = ["D1", "H4"]
RT_FEE_USD = 4.50
WARMUP = 205


@dataclass
class SymData:
    symbol: str
    tf: str
    n: int
    times: np.ndarray        # string ISO timestamps
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    col: np.ndarray          # +1 white, -1 black, 0 doji
    rl: np.ndarray           # consecutive run length
    atr14: np.ndarray
    sma5: np.ndarray
    sma50: np.ndarray
    sma100: np.ndarray
    sma200: np.ndarray
    rsi2: np.ndarray
    cum_move: dict           # N -> close[i] - open[i-N+1]
    opp_wick: np.ndarray     # upper wick if white, lower wick if black
    prev_hi: dict            # L -> max(high[i-L:i])
    prev_lo: dict            # L -> min(low[i-L:i])
    h1_mask: np.ndarray      # bool array for first-half split
    split_ts: str
    dpp: float
    tick_val: float
    spread_usd: float
    margin_usd: float
    start_bal: float


def compute_wilder_rsi(close: np.ndarray, period: int = 2) -> np.ndarray:
    n = len(close)
    rsi = np.full(n, 50.0, dtype=np.float64)
    if n <= period:
        return rsi
    diff = np.diff(close)
    gain = np.where(diff > 0.0, diff, 0.0)
    loss = np.where(diff < 0.0, -diff, 0.0)
    avg_g = np.mean(gain[:period])
    avg_l = np.mean(loss[:period])
    alpha = 1.0 / period
    for i in range(period, n - 1):
        avg_g = (1.0 - alpha) * avg_g + alpha * gain[i]
        avg_l = (1.0 - alpha) * avg_l + alpha * loss[i]
        if avg_l == 0.0:
            rsi[i + 1] = 50.0 if avg_g == 0.0 else 100.0
        else:
            rs = avg_g / avg_l
            rsi[i + 1] = 100.0 - (100.0 / (1.0 + rs))
    return rsi


def load_data(symbol: str, tf: str) -> SymData:
    df = pd.read_csv(BASE_DIR / symbol / f"{tf}.csv", usecols=["time", "open", "high", "low", "close"])
    if symbol == "CLE":
        df = df[df["time"] >= "2020-05-01"].reset_index(drop=True)
    split_ts = "2023-07-01" if symbol == "CLE" else "2022-01-01"

    times = df["time"].to_numpy(dtype=str)
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    n = len(c)

    col = np.sign(c - o).astype(np.int8)
    rl = np.zeros(n, dtype=np.int32)
    for i in range(n):
        if col[i] != 0:
            rl[i] = rl[i - 1] + 1 if i > 0 and col[i - 1] == col[i] else 1

    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = c[0]
    prev_c[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr14 = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()

    cs = pd.Series(c)
    sma5 = cs.rolling(5, min_periods=5).mean().to_numpy()
    sma50 = cs.rolling(50, min_periods=50).mean().to_numpy()
    sma100 = cs.rolling(100, min_periods=100).mean().to_numpy()
    sma200 = cs.rolling(200, min_periods=200).mean().to_numpy()
    rsi2 = compute_wilder_rsi(c, 2)

    cum_move = {}
    for k in (2, 3, 4):
        arr = np.full(n, np.nan, dtype=np.float64)
        if n >= k:
            arr[k - 1:] = c[k - 1:] - o[:n - k + 1]
        cum_move[k] = arr

    rng = np.maximum(h - l, 1e-12)
    opp_wick = np.where(col == 1, (h - c) / rng, np.where(col == -1, (c - l) / rng, 0.0))

    hs = pd.Series(h)
    ls = pd.Series(l)
    prev_hi = {}
    prev_lo = {}
    for L in (10, 20, 40, 55):
        prev_hi[L] = hs.shift(1).rolling(L, min_periods=L).max().to_numpy()
        prev_lo[L] = ls.shift(1).rolling(L, min_periods=L).min().to_numpy()

    dpp, tick_val, spread_usd, margin_usd = SPECS[symbol]
    return SymData(
        symbol=symbol, tf=tf, n=n, times=times,
        open=o, high=h, low=l, close=c, col=col, rl=rl,
        atr14=atr14, sma5=sma5, sma50=sma50, sma100=sma100, sma200=sma200,
        rsi2=rsi2, cum_move=cum_move, opp_wick=opp_wick,
        prev_hi=prev_hi, prev_lo=prev_lo,
        h1_mask=(times < split_ts), split_ts=split_ts,
        dpp=dpp, tick_val=tick_val, spread_usd=spread_usd,
        margin_usd=margin_usd, start_bal=5.0 * margin_usd,
    )


def get_sma(sd: SymData, period: int) -> Optional[np.ndarray]:
    if period == 50:
        return sd.sma50
    if period == 100:
        return sd.sma100
    if period == 200:
        return sd.sma200
    return None


@dataclass
class StratSpec:
    family: str
    strategy_id: str
    entry_kind: str        # streak_rev, rsi2, streak_cont, donchian
    exit_kind: str         # fixed, prev_hl, sma5, first_profit, donchian, trail_only
    n_streak: int = 0
    exact_streak: bool = True
    sma_period: int = 0
    atr_stretch: float = 0.0
    wick_min: float = 0.0
    rsi_th: float = 0.0
    don_entry: int = 0
    don_exit: int = 0
    long_only: bool = False
    hold_m: int = 0
    sl_atr: float = 0.0        # 0 = none
    trail_atr: float = 0.0     # >0 = Chandelier trailing stop
    immediate_reentry: bool = False


def build_signals(sd: SymData, sp: StratSpec) -> np.ndarray:
    """Return int8 array sig[i] in {-1, 0, +1} strictly from closed bar i data."""
    n = sd.n
    sig = np.zeros(n, dtype=np.int8)
    valid = np.isfinite(sd.atr14) & (sd.atr14 > 0.0)
    if sp.sma_period > 0:
        sma = get_sma(sd, sp.sma_period)
        valid &= np.isfinite(sma)
    else:
        sma = None

    if sp.entry_kind == "streak_rev":
        st = (sd.rl == sp.n_streak) if sp.exact_streak else (sd.rl >= sp.n_streak)
        long_m = valid & (sd.col == -1) & st
        short_m = valid & (sd.col == 1) & st
        if sma is not None:
            long_m &= (sd.close > sma)
            short_m &= (sd.close < sma)
        if sp.atr_stretch > 0.0:
            cm = np.abs(sd.cum_move[sp.n_streak])
            stretch_ok = np.isfinite(cm) & (cm >= sp.atr_stretch * sd.atr14)
            long_m &= stretch_ok
            short_m &= stretch_ok
        if sp.wick_min > 0.0:
            w_ok = sd.opp_wick >= sp.wick_min
            long_m &= w_ok
            short_m &= w_ok
        sig[long_m] = 1
        if not sp.long_only:
            sig[short_m] = -1

    elif sp.entry_kind == "rsi2":
        long_m = valid & (sd.rsi2 < sp.rsi_th)
        short_m = valid & (sd.rsi2 > (100.0 - sp.rsi_th))
        if sma is not None:
            long_m &= (sd.close > sma)
            short_m &= (sd.close < sma)
        sig[long_m] = 1
        if not sp.long_only:
            sig[short_m] = -1

    elif sp.entry_kind == "streak_cont":
        st = (sd.rl == sp.n_streak) if sp.exact_streak else (sd.rl >= sp.n_streak)
        long_m = valid & (sd.col == 1) & st
        short_m = valid & (sd.col == -1) & st
        if sma is not None:
            long_m &= (sd.close > sma)
            short_m &= (sd.close < sma)
        if sp.atr_stretch > 0.0:
            cm = np.abs(sd.cum_move[sp.n_streak])
            stretch_ok = np.isfinite(cm) & (cm >= sp.atr_stretch * sd.atr14)
            long_m &= stretch_ok
            short_m &= stretch_ok
        sig[long_m] = 1
        if not sp.long_only:
            sig[short_m] = -1

    elif sp.entry_kind == "donchian":
        hi_prev = sd.prev_hi[sp.don_entry]
        lo_prev = sd.prev_lo[sp.don_entry]
        long_m = valid & np.isfinite(hi_prev) & (sd.close > hi_prev)
        short_m = valid & np.isfinite(lo_prev) & (sd.close < lo_prev)
        if sma is not None:
            long_m &= (sd.close > sma)
            short_m &= (sd.close < sma)
        sig[long_m] = 1
        if not sp.long_only:
            sig[short_m] = -1

    sig[:WARMUP] = 0
    sig[n - 1] = 0
    return sig


def simulate(sd: SymData, sp: StratSpec, return_trades: bool = False) -> dict:
    sig = build_signals(sd, sp)
    n = sd.n
    o = sd.open
    h = sd.high
    l = sd.low
    c = sd.close
    atr = sd.atr14
    sma5 = sd.sma5
    col = sd.col
    times = sd.times
    dpp = sd.dpp
    tick_val = sd.tick_val
    base_cost = sd.spread_usd + RT_FEE_USD
    margin = sd.margin_usd
    start_bal = sd.start_bal

    don_hi_x = sd.prev_hi[sp.don_exit] if sp.exit_kind == "donchian" else None
    don_lo_x = sd.prev_lo[sp.don_exit] if sp.exit_kind == "donchian" else None

    eq_closed = start_bal
    peak_eq = start_bal
    min_eq = start_bal
    max_dd = 0.0
    blown_zero = False
    blowup_date = ""
    margin_stopout = False
    stopout_date = ""

    pnls_full = []
    pnls_h1 = []
    pnls_h2 = []
    opp_next1_hits = 0
    opp_next1_cnt = 0
    trades_log = [] if return_trades else None
    sl_hits = 0

    i = WARMUP
    while i < n - 1:
        d = int(sig[i])
        if d == 0:
            i += 1
            continue

        # Pure next-1-bar opposite-color check (comparable to earlier coin-flip tables)
        if i + 1 < n:
            opp_next1_cnt += 1
            if col[i + 1] == d:  # for rev strategies d = -col[i]; for cont d = +col[i]
                opp_next1_hits += 1

        e_idx = i + 1
        entry_px = o[e_idx]
        entry_ts = times[e_idx]
        is_h1 = bool(sd.h1_mask[e_idx])
        atr_sig = atr[i]

        sl_active = (sp.sl_atr > 0.0) or (sp.trail_atr > 0.0)
        init_mult = sp.trail_atr if (sp.trail_atr > 0.0 and sp.sl_atr == 0.0) else (
            min(sp.sl_atr, sp.trail_atr) if (sp.sl_atr > 0.0 and sp.trail_atr > 0.0) else sp.sl_atr
        )
        sl = (entry_px - d * init_mult * atr_sig) if sl_active else 0.0
        best_ext = entry_px

        exit_idx = n - 1
        exit_px = c[n - 1]
        exit_reason = "EOD"
        stopped = False

        t = e_idx
        while t < n:
            # 1) Intrabar SL check FIRST (uses sl set strictly before bar t opened)
            if sl_active:
                if d == 1 and l[t] <= sl:
                    exit_idx = t
                    exit_px = o[t] if o[t] < sl else sl
                    exit_reason = "SL"
                    stopped = True
                elif d == -1 and h[t] >= sl:
                    exit_idx = t
                    exit_px = o[t] if o[t] > sl else sl
                    exit_reason = "SL"
                    stopped = True

            if stopped:
                cost = base_cost + tick_val  # +1 tick adverse slippage on SL
                net = d * (exit_px - entry_px) * dpp - cost
                worst_eq = eq_closed + net
                if worst_eq < min_eq:
                    min_eq = worst_eq
                if peak_eq - worst_eq > max_dd:
                    max_dd = peak_eq - worst_eq
                if not blown_zero and worst_eq <= 0.0:
                    blown_zero = True
                    blowup_date = times[t][:10]
                if not margin_stopout and worst_eq < margin:
                    margin_stopout = True
                    stopout_date = times[t][:10]
                sl_hits += 1
                break

            # 2) Intrabar mark-to-market worst equity on open bar t
            worst_px = l[t] if d == 1 else h[t]
            worst_eq = eq_closed + d * (worst_px - entry_px) * dpp - base_cost
            if worst_eq < min_eq:
                min_eq = worst_eq
            if peak_eq - worst_eq > max_dd:
                max_dd = peak_eq - worst_eq
            if not blown_zero and worst_eq <= 0.0:
                blown_zero = True
                blowup_date = times[t][:10]
            if not margin_stopout and worst_eq < margin:
                margin_stopout = True
                stopout_date = times[t][:10]

            # 3) Evaluate bar-close exit rule at close of bar t
            bars_held = t - e_idx + 1
            do_exit = False
            if sp.exit_kind == "fixed":
                if bars_held >= sp.hold_m:
                    do_exit = True
                    exit_reason = f"HOLD_{sp.hold_m}"
            elif sp.exit_kind == "prev_hl":
                if (d == 1 and c[t] > h[t - 1]) or (d == -1 and c[t] < l[t - 1]):
                    do_exit = True
                    exit_reason = "PREV_HL"
                elif bars_held >= sp.hold_m:
                    do_exit = True
                    exit_reason = f"MAXH_{sp.hold_m}"
            elif sp.exit_kind == "sma5":
                if np.isfinite(sma5[t]) and ((d == 1 and c[t] > sma5[t]) or (d == -1 and c[t] < sma5[t])):
                    do_exit = True
                    exit_reason = "SMA5"
                elif bars_held >= sp.hold_m:
                    do_exit = True
                    exit_reason = f"MAXH_{sp.hold_m}"
            elif sp.exit_kind == "first_profit":
                if d * (c[t] - entry_px) * dpp - base_cost > 0.0:
                    do_exit = True
                    exit_reason = "FIRST_P"
                elif bars_held >= sp.hold_m:
                    do_exit = True
                    exit_reason = f"MAXH_{sp.hold_m}"
            elif sp.exit_kind == "donchian":
                if d == 1 and np.isfinite(don_lo_x[t]) and c[t] < don_lo_x[t]:
                    do_exit = True
                    exit_reason = "DON_X"
                elif d == -1 and np.isfinite(don_hi_x[t]) and c[t] > don_hi_x[t]:
                    do_exit = True
                    exit_reason = "DON_X"
            elif sp.exit_kind == "trail_only":
                if sp.hold_m > 0 and bars_held >= sp.hold_m:
                    do_exit = True
                    exit_reason = f"MAXH_{sp.hold_m}"

            if t == n - 1:
                exit_idx = t
                exit_px = c[t]
                exit_reason = "EOD"
                break

            if do_exit:
                exit_idx = t + 1
                exit_px = o[t + 1]
                break

            # 4) Update Chandelier trailing stop strictly AFTER bar t closes (active from t+1)
            if sp.trail_atr > 0.0 and np.isfinite(atr[t]):
                if d == 1:
                    if h[t] > best_ext:
                        best_ext = h[t]
                    cand_sl = best_ext - sp.trail_atr * atr[t]
                    if cand_sl > sl:
                        sl = cand_sl
                else:
                    if l[t] < best_ext:
                        best_ext = l[t]
                    cand_sl = best_ext + sp.trail_atr * atr[t]
                    if cand_sl < sl:
                        sl = cand_sl

            t += 1

        if not stopped:
            cost = base_cost
            net = d * (exit_px - entry_px) * dpp - cost

        eq_closed += net
        if eq_closed > peak_eq:
            peak_eq = eq_closed
        if peak_eq - eq_closed > max_dd:
            max_dd = peak_eq - eq_closed
        if eq_closed < min_eq:
            min_eq = eq_closed
        if not blown_zero and eq_closed <= 0.0:
            blown_zero = True
            blowup_date = times[exit_idx][:10]
        if not margin_stopout and eq_closed < margin:
            margin_stopout = True
            stopout_date = times[exit_idx][:10]

        pnls_full.append(net)
        if is_h1:
            pnls_h1.append(net)
        else:
            pnls_h2.append(net)

        if return_trades:
            trades_log.append({
                "symbol": sd.symbol, "tf": sd.tf, "strategy_id": sp.strategy_id,
                "dir": d, "sig_time": times[i], "entry_time": entry_ts,
                "exit_time": times[exit_idx], "entry_px": entry_px,
                "exit_px": exit_px, "sl_init": (entry_px - d * init_mult * atr_sig) if sl_active else np.nan,
                "atr_sig": atr_sig, "cost": cost, "net": net, "reason": exit_reason,
                "bars_held": exit_idx - e_idx + (1 if stopped else 0),
                "eq_after": eq_closed,
            })

        # Next signal bar index
        if stopped:
            i = exit_idx + 1
        elif sp.immediate_reentry:
            # Exit filled at open[exit_idx]; bar exit_idx-1 just closed -> re-check it
            i = max(exit_idx - 1, i + 1)
        else:
            i = exit_idx

    def stats(arr):
        if not arr:
            return 0, 0, 0.0, 0.0, 0.0, 0.0
        a = np.asarray(arr, dtype=np.float64)
        wins = int(np.sum(a > 0.0))
        gp = float(np.sum(a[a > 0.0]))
        gl = float(-np.sum(a[a < 0.0]))
        pf = (gp / gl) if gl > 0.0 else (99.9 if gp > 0.0 else 0.0)
        return len(a), wins, float(np.sum(a)), gp, gl, pf

    tr_n, w_n, net_f, gp_f, gl_f, pf_f = stats(pnls_full)
    tr_1, w_1, net_1, gp_1, gl_1, pf_1 = stats(pnls_h1)
    tr_2, w_2, net_2, gp_2, gl_2, pf_2 = stats(pnls_h2)

    if tr_n >= 2:
        arr = np.asarray(pnls_full, dtype=np.float64)
        sd_pnl = float(np.std(arr, ddof=1))
        years = 6.6 if sd.symbol == "CLE" else 10.4
        tpy = tr_n / years
        sharpe = (float(np.mean(arr)) / sd_pnl) * math.sqrt(tpy) if sd_pnl > 0 else 0.0
    else:
        sharpe = 0.0

    out = {
        "family": sp.family,
        "strategy_id": sp.strategy_id,
        "tf": sd.tf,
        "symbol": sd.symbol,
        "trades": tr_n,
        "wins": w_n,
        "win_rate_pct": round(100.0 * w_n / tr_n, 2) if tr_n else 0.0,
        "opp_next1_cnt": opp_next1_cnt,
        "opp_next1_hits": opp_next1_hits,
        "sl_hits": sl_hits,
        "net_full": round(net_f, 2),
        "gp_full": round(gp_f, 2),
        "gl_full": round(gl_f, 2),
        "pf_full": round(pf_f, 4),
        "trades_h1": tr_1,
        "net_h1": round(net_1, 2),
        "gp_h1": round(gp_1, 2),
        "gl_h1": round(gl_1, 2),
        "pf_h1": round(pf_1, 4),
        "trades_h2": tr_2,
        "net_h2": round(net_2, 2),
        "gp_h2": round(gp_2, 2),
        "gl_h2": round(gl_2, 2),
        "pf_h2": round(pf_2, 4),
        "start_bal_5x": round(start_bal, 2),
        "margin_usd": round(margin, 2),
        "min_eq": round(min_eq, 2),
        "max_dd_usd": round(max_dd, 2),
        "dd_to_5x": round(max_dd / start_bal, 4) if start_bal > 0 else 99.0,
        "survives_zero": int(not blown_zero),
        "survives_margin": int(not margin_stopout),
        "blowup_date": blowup_date,
        "stopout_date": stopout_date,
        "sharpe_ann": round(sharpe, 3),
    }
    if return_trades:
        out["trades_log"] = trades_log
    return out


def build_strategies() -> list[StratSpec]:
    s = []
    # 0. BASELINE: Raw CandleReversal
    for N in (2, 3, 4):
        for M in (1, 2):
            s.append(StratSpec("0_BASELINE", f"BASE_N{N}_M{M}", "streak_rev", "fixed",
                               n_streak=N, hold_m=M, sl_atr=20.0, immediate_reentry=True))

    # A. TREND_PULLBACK
    for N in (2, 3):
        for sma in (50, 100, 200):
            for lo in (False, True):
                dtag = "L" if lo else "B"
                for M in (1, 2, 3):
                    s.append(StratSpec("A_TREND_PB", f"A_N{N}_SMA{sma}_{dtag}_M{M}_SL20",
                                       "streak_rev", "fixed", n_streak=N, sma_period=sma,
                                       long_only=lo, hold_m=M, sl_atr=20.0))
                s.append(StratSpec("A_TREND_PB", f"A_N{N}_SMA{sma}_{dtag}_M2_SL2",
                                   "streak_rev", "fixed", n_streak=N, sma_period=sma,
                                   long_only=lo, hold_m=2, sl_atr=2.0))

    # B1. ATR Stretch Exhaustion
    for N in (2, 3):
        for k in (1.5, 2.0):
            for sma in (0, 100, 200):
                stag = f"SMA{sma}" if sma else "NOSMA"
                for M in (1, 2):
                    s.append(StratSpec("B_EXHAUST", f"B1_ATR_N{N}_k{k}_{stag}_M{M}_SL20",
                                       "streak_rev", "fixed", n_streak=N, atr_stretch=k,
                                       sma_period=sma, hold_m=M, sl_atr=20.0))
                s.append(StratSpec("B_EXHAUST", f"B1_ATR_N{N}_k{k}_{stag}_M2_SL2",
                                   "streak_rev", "fixed", n_streak=N, atr_stretch=k,
                                   sma_period=sma, hold_m=2, sl_atr=2.0))

    # B2. RSI(2) with SMA(200)
    for th in (5, 10):
        for lo in (False, True):
            dtag = "L" if lo else "B"
            for M in (1, 2, 3):
                s.append(StratSpec("B_EXHAUST", f"B2_RSI2_th{th}_SMA200_{dtag}_M{M}_SL20",
                                   "rsi2", "fixed", rsi_th=float(th), sma_period=200,
                                   long_only=lo, hold_m=M, sl_atr=20.0))

    # B3. Rejection Wick
    for N in (2, 3):
        for sma in (0, 100):
            stag = f"SMA{sma}" if sma else "NOSMA"
            for M in (1, 2):
                s.append(StratSpec("B_EXHAUST", f"B3_WICK40_N{N}_{stag}_M{M}_SL20",
                                   "streak_rev", "fixed", n_streak=N, wick_min=0.40,
                                   sma_period=sma, hold_m=M, sl_atr=20.0))

    # C. SNAPBACK_SL
    c_entries = [
        ("PB_N2_SMA200_B", dict(entry_kind="streak_rev", n_streak=2, sma_period=200, long_only=False)),
        ("PB_N2_SMA200_L", dict(entry_kind="streak_rev", n_streak=2, sma_period=200, long_only=True)),
        ("PB_N3_SMA200_B", dict(entry_kind="streak_rev", n_streak=3, sma_period=200, long_only=False)),
        ("PB_N3_SMA200_L", dict(entry_kind="streak_rev", n_streak=3, sma_period=200, long_only=True)),
        ("RSI2_10_SMA200_B", dict(entry_kind="rsi2", rsi_th=10.0, sma_period=200, long_only=False)),
        ("RSI2_10_SMA200_L", dict(entry_kind="rsi2", rsi_th=10.0, sma_period=200, long_only=True)),
        ("ATRS_N2_k1.5_SMA200_B", dict(entry_kind="streak_rev", n_streak=2, atr_stretch=1.5, sma_period=200, long_only=False)),
        ("ATRS_N2_k1.5_SMA200_L", dict(entry_kind="streak_rev", n_streak=2, atr_stretch=1.5, sma_period=200, long_only=True)),
    ]
    c_exits = [
        ("PREVHL", "prev_hl", 5),
        ("SMA5", "sma5", 7),
        ("FIRSTP", "first_profit", 5),
    ]
    for ename, ecfg in c_entries:
        for xname, xkind, maxh in c_exits:
            for slm in (1.5, 2.0, 3.0, 20.0):
                sltag = f"SL{slm:g}"
                s.append(StratSpec("C_SNAPBACK", f"C_{ename}_{xname}_{sltag}",
                                   exit_kind=xkind, hold_m=maxh, sl_atr=slm, **ecfg))

    # D. TREND_CONT
    # D1: Streak continuation with ATR stretch + SMA trend
    for N in (2, 3):
        for sma in (50, 100):
            s.append(StratSpec("D_CONT", f"D1_CONT_N{N}_k1.5_SMA{sma}_M5_SL20",
                               "streak_cont", "fixed", n_streak=N, atr_stretch=1.5,
                               sma_period=sma, hold_m=5, sl_atr=20.0))
            for trm in (2.5, 3.0):
                s.append(StratSpec("D_CONT", f"D1_CONT_N{N}_k1.5_SMA{sma}_TR{trm:g}",
                                   "streak_cont", "trail_only", n_streak=N, atr_stretch=1.5,
                                   sma_period=sma, hold_m=0, trail_atr=trm))

    # D2: Donchian breakout (classic futures trend following)
    for (de, dx) in ((20, 10), (40, 20), (55, 20)):
        s.append(StratSpec("D_CONT", f"D2_DON_{de}_{dx}_NOSL",
                           "donchian", "donchian", don_entry=de, don_exit=dx, sl_atr=0.0))
        for slm in (2.0, 3.0):
            s.append(StratSpec("D_CONT", f"D2_DON_{de}_{dx}_SL{slm:g}",
                               "donchian", "donchian", don_entry=de, don_exit=dx, sl_atr=slm))
            s.append(StratSpec("D_CONT", f"D2_DON_{de}_{dx}_TR{slm:g}",
                               "donchian", "donchian", don_entry=de, don_exit=dx, trail_atr=slm))
    return s


def main():
    t0 = time.time()
    data = {}
    for sym in SYMBOLS:
        for tf in TIMEFRAMES:
            data[(sym, tf)] = load_data(sym, tf)
    strats = build_strategies()
    print(f"Loaded {len(data)} series, {len(strats)} strategies ({len(data)*len(strats)} runs) in {time.time()-t0:.1f}s", flush=True)

    rows = []
    t1 = time.time()
    for tf in TIMEFRAMES:
        for sp in strats:
            for sym in SYMBOLS:
                rows.append(simulate(data[(sym, tf)], sp))
    print(f"Simulated {len(rows)} runs in {time.time()-t1:.1f}s", flush=True)

    df = pd.DataFrame(rows)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_DIR / "research_trials_per_symbol.csv", index=False)

    # Aggregate across all 8 symbols per (family, strategy_id, tf)
    agg_rows = []
    for (fam, sid, tf), g in df.groupby(["family", "strategy_id", "tf"], sort=False):
        tr = int(g["trades"].sum())
        wins = int(g["wins"].sum())
        gp = float(g["gp_full"].sum())
        gl = float(g["gl_full"].sum())
        gp1 = float(g["gp_h1"].sum())
        gl1 = float(g["gl_h1"].sum())
        gp2 = float(g["gp_h2"].sum())
        gl2 = float(g["gl_h2"].sum())
        opp_c = int(g["opp_next1_cnt"].sum())
        opp_h = int(g["opp_next1_hits"].sum())
        agg_rows.append({
            "family": fam,
            "strategy_id": sid,
            "tf": tf,
            "total_trades": tr,
            "win_rate_pct": round(100.0 * wins / tr, 2) if tr else 0.0,
            "next1_dir_pct": round(100.0 * opp_h / opp_c, 2) if opp_c else 0.0,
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
            "max_dd_to_5x": round(float(g["dd_to_5x"].max()), 3),
            "avg_sharpe": round(float(g["sharpe_ann"].mean()), 3),
        })
    sdf = pd.DataFrame(agg_rows)
    sdf.to_csv(OUT_DIR / "research_trials_summary.csv", index=False)

    # Filter minimum sample size
    min_tr_mask = ((sdf["tf"] == "D1") & (sdf["total_trades"] >= 120)) | ((sdf["tf"] == "H4") & (sdf["total_trades"] >= 300))
    qual = sdf[min_tr_mask].copy()
    qual["both_halves_pos"] = (qual["net_h1_usd"] > 0) & (qual["net_h2_usd"] > 0)
    qual["min_half_pf"] = np.minimum(qual["pf_h1"], qual["pf_h2"])

    print(f"\n=== QUALIFIED STRATEGIES: {len(qual)} / {len(sdf)} | both_halves_pos={int(qual['both_halves_pos'].sum())} ===")
    cols = ["family", "strategy_id", "tf", "total_trades", "win_rate_pct", "next1_dir_pct",
            "pf_full", "pf_h1", "pf_h2", "net_full_usd", "net_h1_usd", "net_h2_usd",
            "syms_prof_full", "syms_prof_both", "syms_surv_zero", "syms_surv_margin", "med_dd_to_5x", "avg_sharpe"]

    print("\n--- TOP 20 OVERALL (both halves profitable, ranked by min_half_pf, syms_surv_margin, syms_prof_both, avg_sharpe) ---")
    top = qual[qual["both_halves_pos"]].sort_values(
        ["min_half_pf", "syms_surv_margin", "syms_prof_both", "avg_sharpe"], ascending=False
    ).head(20)
    print(top[cols].to_string(index=False))

    print("\n--- BEST IN EACH FAMILY (BY TF) ---")
    for tf in TIMEFRAMES:
        print(f"\n[{tf}]")
        for fam in ["0_BASELINE", "A_TREND_PB", "B_EXHAUST", "C_SNAPBACK", "D_CONT"]:
            sub = qual[(qual["tf"] == tf) & (qual["family"] == fam)].sort_values(
                ["both_halves_pos", "min_half_pf", "pf_full", "avg_sharpe"], ascending=False
            ).head(2)
            if len(sub):
                print(sub[cols].to_string(index=False))

    print("\n--- HIGHEST WIN-RATE STRATEGIES (both_halves_pos & win_rate_pct >= 60%, sorted by win_rate_pct) ---")
    hi_wr = qual[qual["both_halves_pos"] & (qual["win_rate_pct"] >= 60.0)].sort_values(
        ["win_rate_pct", "min_half_pf"], ascending=False
    ).head(15)
    print(hi_wr[cols].to_string(index=False))

    print("\n--- HIGHEST 5x-MARGIN SURVIVAL (both_halves_pos, sorted by syms_surv_margin, min_half_pf) ---")
    hi_sv = qual[qual["both_halves_pos"]].sort_values(
        ["syms_surv_margin", "syms_surv_zero", "min_half_pf", "avg_sharpe"], ascending=False
    ).head(15)
    print(hi_sv[cols].to_string(index=False))


if __name__ == "__main__":
    main()
