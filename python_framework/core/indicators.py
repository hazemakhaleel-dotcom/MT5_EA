"""Strictly causal vectorized indicators aligned 1:1 with SHATrade MQL5 S6B.Indicators.mqh."""
from __future__ import annotations

import calendar
from collections import deque

import numpy as np
import pandas as pd


def calc_sma(arr: np.ndarray, period: int) -> np.ndarray:
    """Simple moving average with strict min_periods=period."""
    return pd.Series(arr, dtype=np.float64).rolling(period, min_periods=period).mean().to_numpy(dtype=np.float64)


def calc_ema(arr: np.ndarray, period: int) -> np.ndarray:
    """Exponential moving average (alpha = 2 / (period + 1)), NaN before period-1."""
    s = pd.Series(arr, dtype=np.float64)
    out = s.ewm(span=period, adjust=False).mean().to_numpy(dtype=np.float64).copy()
    out[: max(0, min(period - 1, len(out)))] = np.nan
    return out


def calc_wilder_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
    """Wilder-smoothed ATR matching MQL5 TSB::CalcATR (SMA-seeded)."""
    n = len(c)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= period or period <= 0:
        return out
    pc = np.r_[np.nan, c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    seed = float(np.mean(tr[1 : period + 1]))
    out[period] = seed
    atr = seed
    for i in range(period + 1, n):
        atr = ((atr * (period - 1)) + float(tr[i])) / float(period)
        out[i] = atr
    return out


def calc_chop14(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 14) -> np.ndarray:
    """Dreiss Choppiness Index (0=pure trend, 100=pure sideways)."""
    n = len(c)
    if n == 0 or period <= 1:
        return np.full(n, np.nan, dtype=np.float64)
    pc = np.r_[np.nan, c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    tr_sum = pd.Series(tr, dtype=np.float64).rolling(period, min_periods=period).sum().to_numpy(dtype=np.float64)
    hh = pd.Series(h, dtype=np.float64).rolling(period, min_periods=period).max().to_numpy(dtype=np.float64)
    ll = pd.Series(l, dtype=np.float64).rolling(period, min_periods=period).min().to_numpy(dtype=np.float64)
    rng = hh - ll
    with np.errstate(divide="ignore", invalid="ignore"):
        chop = 100.0 * np.log10(np.where(rng > 0.0, tr_sum / rng, np.nan)) / np.log10(float(period))
    return np.where(np.isfinite(chop), np.clip(chop, 0.0, 100.0), np.nan)


def in_session_hm(ct_hm: np.ndarray, start_hm: int, end_hm: int) -> np.ndarray:
    """Check HHMM membership in [start_hm, end_hm), supporting overnight wrap-around."""
    hm = np.asarray(ct_hm, dtype=np.int32)
    if start_hm == end_hm:
        return np.ones(len(hm), dtype=bool)
    if start_hm < end_hm:
        return (hm >= start_hm) & (hm < end_hm)
    return (hm >= start_hm) | (hm < end_hm)


def calc_donchian(h: np.ndarray, l: np.ndarray, lookback: int = 55) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal prior-bar Donchian channel (excludes current bar)."""
    dh = pd.Series(h, dtype=np.float64).shift(1).rolling(lookback, min_periods=lookback).max().to_numpy(dtype=np.float64)
    dl = pd.Series(l, dtype=np.float64).shift(1).rolling(lookback, min_periods=lookback).min().to_numpy(dtype=np.float64)
    return dh, dl


def calc_clv(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Close Location Value in [-1, +1] (0 when high == low)."""
    rng = h - l
    return np.where(rng > 1e-12, ((c - l) - (h - c)) / rng, 0.0)


def calc_rel_vol(vol: np.ndarray, lookback: int = 20) -> np.ndarray:
    """Prior-bar average-relative volume."""
    v = pd.Series(vol, dtype=np.float64)
    base = v.shift(1).rolling(lookback, min_periods=max(5, lookback // 2)).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        rv = (v / base).to_numpy(dtype=np.float64)
    return np.where(np.isfinite(rv), rv, np.nan)


def calc_month_workdays(dates: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """Compute weekday-in-month (1-based) and remaining weekdays in month (0=last weekday)."""
    n = len(dates)
    wd_in = np.zeros(n, dtype=np.int32)
    rem_wd = np.zeros(n, dtype=np.int32)
    for i, d in enumerate(dates):
        y, m, day = int(d.year), int(d.month), int(d.day)
        last_dom = calendar.monthrange(y, m)[1]
        in_cnt = 0
        rem_cnt = 0
        for dom in range(1, last_dom + 1):
            if calendar.weekday(y, m, dom) < 5:
                if dom <= day:
                    in_cnt += 1
                else:
                    rem_cnt += 1
        wd_in[i] = in_cnt
        rem_wd[i] = rem_cnt
    return wd_in, rem_wd


def calc_causal_trendlines(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
    left: int = 2,
    right: int = 2,
    max_pivots: int = 8,
    min_sep: int = 5,
    max_age: int = 150,
    viol_atr: float = 0.25,
    break_buf: float = 0.25,
) -> tuple[np.ndarray, np.ndarray]:
    """Single-pass strictly causal pivot trendlines (rising support & falling resistance).

    Returns (tl_sup_next, tl_res_next) projected to the next bar (matching sr_tl_lib / MQL5).
    """
    n = len(c)
    tl_sup_next = np.full(n, np.nan, dtype=np.float64)
    tl_res_next = np.full(n, np.nan, dtype=np.float64)
    sw_lows: deque[tuple[int, float]] = deque(maxlen=max_pivots)
    sw_highs: deque[tuple[int, float]] = deque(maxlen=max_pivots)
    sup_lines: list[dict[str, float | int]] = []
    res_lines: list[dict[str, float | int]] = []

    def _clean(p1: int, y1: float, slope: float, cur_t: int, is_sup: bool) -> bool:
        for k in range(p1 + 1, cur_t):
            ak = atr[k]
            if not (np.isfinite(ak) and ak > 0.0):
                continue
            val = y1 + slope * (k - p1)
            if is_sup and c[k] < val - viol_atr * ak:
                return False
            if (not is_sup) and c[k] > val + viol_atr * ak:
                return False
        return True

    for t in range(n):
        p = t - right
        if p >= left:
            is_hi = True
            is_lo = True
            for k in range(p - left, p + right + 1):
                if k == p:
                    continue
                if h[k] >= h[p]:
                    is_hi = False
                if l[k] <= l[p]:
                    is_lo = False
            if is_lo and np.isfinite(l[p]):
                y2 = float(l[p])
                for p1, y1 in reversed(sw_lows):
                    if p - p1 < min_sep:
                        continue
                    slope = (y2 - y1) / float(p - p1)
                    if slope > 0.0 and _clean(p1, y1, slope, t, True):
                        sup_lines.append({"p1": p1, "y1": y1, "slope": slope, "broken_t": -1})
                        if len(sup_lines) > 12:
                            sup_lines.pop(0)
                        break
                sw_lows.append((p, y2))
            if is_hi and np.isfinite(h[p]):
                y2 = float(h[p])
                for p1, y1 in reversed(sw_highs):
                    if p - p1 < min_sep:
                        continue
                    slope = (y2 - y1) / float(p - p1)
                    if slope < 0.0 and _clean(p1, y1, slope, t, False):
                        res_lines.append({"p1": p1, "y1": y1, "slope": slope, "broken_t": -1})
                        if len(res_lines) > 12:
                            res_lines.pop(0)
                        break
                sw_highs.append((p, y2))

        at = atr[t]
        has_a = bool(np.isfinite(at) and at > 0.0)
        best_sup = np.nan
        best_res = np.nan

        kept_sup = []
        for ln in sup_lines:
            age = t - int(ln["p1"])
            if age > max_age or ln["broken_t"] >= 0:
                continue
            val = float(ln["y1"]) + float(ln["slope"]) * float(age)
            if has_a and c[t] < val - break_buf * at:
                ln["broken_t"] = t
                continue
            kept_sup.append(ln)
            val_next = float(ln["y1"]) + float(ln["slope"]) * float(age + 1)
            if np.isnan(best_sup) or val_next > best_sup:
                best_sup = val_next
        sup_lines = kept_sup

        kept_res = []
        for ln in res_lines:
            age = t - int(ln["p1"])
            if age > max_age or ln["broken_t"] >= 0:
                continue
            val = float(ln["y1"]) + float(ln["slope"]) * float(age)
            if has_a and c[t] > val + break_buf * at:
                ln["broken_t"] = t
                continue
            kept_res.append(ln)
            val_next = float(ln["y1"]) + float(ln["slope"]) * float(age + 1)
            if np.isnan(best_res) or val_next < best_res:
                best_res = val_next
        res_lines = kept_res

        tl_sup_next[t] = best_sup
        tl_res_next[t] = best_res

    return tl_sup_next, tl_res_next


def enrich_bar_frame(df: pd.DataFrame, is_d1: bool = False) -> pd.DataFrame:
    """Enrich an OHLCV DataFrame with standard strictly causal features."""
    out = df.copy()
    o = out["o"].to_numpy(dtype=np.float64)
    h = out["h"].to_numpy(dtype=np.float64)
    l = out["l"].to_numpy(dtype=np.float64)
    c = out["c"].to_numpy(dtype=np.float64)
    vol = out["vol"].to_numpy(dtype=np.float64) if "vol" in out.columns else np.ones(len(c), dtype=np.float64)

    if len(c) == 0:
        empty = np.empty(0, dtype=np.float64)
        out["prev_c"] = empty
        out["prev_h"] = empty
        out["prev_l"] = empty
    else:
        out["prev_c"] = np.r_[np.nan, c[:-1]]
        out["prev_h"] = np.r_[np.nan, h[:-1]]
        out["prev_l"] = np.r_[np.nan, l[:-1]]
    out["bar_rng"] = h - l
    out["atr"] = calc_wilder_atr(h, l, c, 14)
    out["prev_atr"] = np.empty(0, dtype=np.float64) if len(c) == 0 else np.r_[np.nan, out["atr"].to_numpy(dtype=np.float64)[:-1]]
    out["atr_ma50"] = calc_sma(out["atr"].to_numpy(dtype=np.float64), 50)
    out["sma5"] = calc_sma(c, 5)
    out["sma20"] = calc_sma(c, 20)
    out["sma50"] = calc_sma(c, 50)
    out["sma200"] = calc_sma(c, 200)
    out["ema20"] = calc_ema(c, 20)
    out["chop14"] = calc_chop14(h, l, c, 14)
    dh, dl = calc_donchian(h, l, 55)
    out["don55_hi"] = dh
    out["don55_lo"] = dl
    out["clv"] = calc_clv(h, l, c)
    out["vr"] = calc_rel_vol(vol, 20)
    out["body"] = c - o

    if is_d1 and "open_time" in out.columns:
        idx = pd.DatetimeIndex(pd.to_datetime(out["open_time"], utc=True))
        wd_in, rem_wd = calc_month_workdays(idx)
        out["wday_in_m"] = wd_in
        out["rem_wdays"] = rem_wd
    return out
