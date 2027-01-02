#!/usr/bin/env python3
"""SHATrade Locked V1 6-Block Blueprint Engine (Research Python Implementation).

Implements Sections 9 & 10 of the Locked V1 Blueprint strictly on top of
research/scripts/mt5_parity_engine.py with zero H2 leakage, strict closed-bar
anchor alignment (htf.close_time <= ltf.open_time), strict AMP margin honesty,
Pandas-4-safe UTC timedeltas, and zero AMP netting overlaps.
"""
from __future__ import annotations

import calendar
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_BASE = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import sr_tl_lib as st

# ---------------------------------------------------------------------------
# Block 1 — The Playground (Approved 6-Symbol Physical-Delivery Universe)
# ---------------------------------------------------------------------------
V1_SYMBOLS = ["GCE", "TUA", "ZCE", "EEU", "M6B", "ZSE"]
GRAINS = {"ZCE", "ZSE"}

SYMBOL_PROFILES: dict[str, dict[str, Any]] = {
    "GCE": dict(
        label="MGC", live_sym="MGC", sector="Metals",
        cdiv=10.0, ovn_mg=2428.0, day_mg=607.00, fee=1.50, max_sl_usd=350.0,
        lanes=("Slow", "Fast"),
        fast_cut_hm=2000, fast_flat_bar_hm=1800, fast_entry_end_hm=1500, fri_hm=2000,
    ),
    "TUA": dict(
        label="ZT", live_sym="TUA", sector="Rates",
        cdiv=1.0, ovn_mg=1320.0, day_mg=330.00, fee=4.50, max_sl_usd=350.0,
        lanes=("Slow",),
        fast_cut_hm=2000, fast_flat_bar_hm=1800, fast_entry_end_hm=1500, fri_hm=2000,
    ),
    "ZCE": dict(
        label="ZC", live_sym="ZCE", sector="Grains",
        cdiv=1.0, ovn_mg=1210.0, day_mg=363.00, fee=4.50, max_sl_usd=400.0,
        lanes=("Slow",),
        fast_cut_hm=1800, fast_flat_bar_hm=1600, fast_entry_end_hm=1400, fri_hm=1745,
    ),
    "EEU": dict(
        label="E7", live_sym="EEU", sector="FX",
        cdiv=1.0, ovn_mg=1155.0, day_mg=288.75, fee=4.50, max_sl_usd=350.0,
        lanes=("Slow", "Fast"),
        fast_cut_hm=2000, fast_flat_bar_hm=1800, fast_entry_end_hm=1500, fri_hm=2000,
    ),
    "M6B": dict(
        label="M6B", live_sym="M6B", sector="FX",
        cdiv=1.0, ovn_mg=187.0, day_mg=46.75, fee=1.50, max_sl_usd=200.0,
        lanes=("Slow", "Fast"),
        fast_cut_hm=2000, fast_flat_bar_hm=1800, fast_entry_end_hm=1500, fri_hm=2000,
    ),
    "ZSE": dict(
        label="ZS", live_sym="ZSE", sector="Grains",
        cdiv=1.0, ovn_mg=2530.0, day_mg=759.00, fee=4.50, max_sl_usd=300.0,
        lanes=("Fast",),
        fast_cut_hm=1800, fast_flat_bar_hm=1600, fast_entry_end_hm=1400, fri_hm=1745,
    ),
}

TF_MINUTES = {"H1": 60, "H4": 240, "D1": 1440}
MAX_SPREAD_TICKS = 10.0

YEARS_ALL = list(range(2016, 2027))
YEARS_FULL = list(range(2017, 2027))
YEARS_H1_FULL = list(range(2017, 2022))
YEARS_H2_FULL = list(range(2022, 2027))
EPOCH_UTC = pd.Timestamp("1970-01-01", tz="UTC")


def _ts_utc(date_str: str) -> int:
    return int((pd.Timestamp(date_str, tz="UTC") - EPOCH_UTC) // pd.Timedelta("1s"))


Y_BOUNDS: dict[int, tuple[int, int]] = {
    y: (_ts_utc(f"{y}-01-01"), _ts_utc(f"{y + 1}-01-01")) for y in YEARS_ALL
}
FULL_START = Y_BOUNDS[2016][0]
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = Y_BOUNDS[2026][1]

# Weather state codes
W_INVALID = 0
W_SUNNY_UP = 1
W_STORMY_DOWN = 2
W_CALM_BOX = 3
W_NEUTRAL_BUF = 4
W_HURRICANE = 5


def utc_day_id_from_series(dt: pd.Series) -> np.ndarray:
    """Pandas-4-safe integer UTC day id (days since 1970-01-01 UTC)."""
    return ((dt - EPOCH_UTC) // pd.Timedelta("1D")).to_numpy(dtype=np.int64)


def utc_epoch_s_from_series(dt: pd.Series) -> np.ndarray:
    """Pandas-4-safe integer UTC epoch seconds."""
    return ((dt - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)


def ts_to_iso_date(ts_val: int | None) -> str:
    if ts_val is None or ts_val <= 0:
        return ""
    return (EPOCH_UTC + pd.Timedelta(seconds=int(ts_val))).strftime("%Y-%m-%d")


def compute_tf_indicators(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Compute strictly causal indicators on cleaned OHLCV DataFrame."""
    d = df.copy()
    o = d["o"].to_numpy(dtype=np.float64)
    h = d["h"].to_numpy(dtype=np.float64)
    l = d["l"].to_numpy(dtype=np.float64)
    c = d["c"].to_numpy(dtype=np.float64)
    vol = d["vol"].to_numpy(dtype=np.float64)
    n = len(d)

    prev_c = np.full(n, np.nan, dtype=np.float64)
    prev_h = np.full(n, np.nan, dtype=np.float64)
    prev_l = np.full(n, np.nan, dtype=np.float64)
    if n > 1:
        prev_c[1:] = c[:-1]
        prev_h[1:] = h[:-1]
        prev_l[1:] = l[:-1]

    bar_rng = h - l
    tr = np.where(
        np.isfinite(prev_c),
        np.maximum(bar_rng, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c))),
        bar_rng,
    )
    atr_s = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean()
    atr = atr_s.to_numpy(dtype=np.float64).copy()
    atr[: min(13, n)] = np.nan

    atr_ma50 = pd.Series(atr).rolling(50, min_periods=50).mean().to_numpy(dtype=np.float64)

    tr_sum14 = pd.Series(tr).rolling(14, min_periods=14).sum().to_numpy(dtype=np.float64)
    hi14 = pd.Series(h).rolling(14, min_periods=14).max().to_numpy(dtype=np.float64)
    lo14 = pd.Series(l).rolling(14, min_periods=14).min().to_numpy(dtype=np.float64)
    hl14 = hi14 - lo14
    with np.errstate(divide="ignore", invalid="ignore"):
        chop14 = np.where(
            np.isfinite(tr_sum14) & np.isfinite(hl14) & (hl14 > 1e-12) & (tr_sum14 > 0.0),
            100.0 * np.log10(tr_sum14 / hl14) / np.log10(14.0),
            np.nan,
        )

    c_s = pd.Series(c)
    sma50 = c_s.rolling(50, min_periods=50).mean().to_numpy(dtype=np.float64)
    sma200 = c_s.rolling(200, min_periods=200).mean().to_numpy(dtype=np.float64)
    ema20 = c_s.ewm(span=20, adjust=False).mean().to_numpy(dtype=np.float64).copy()
    ema20[: min(19, n)] = np.nan

    vol_ma20 = pd.Series(vol).shift(1).rolling(20, min_periods=20).mean().to_numpy(dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        vr = np.where(np.isfinite(vol_ma20) & (vol_ma20 > 0.0), vol / vol_ma20, np.nan)

    with np.errstate(divide="ignore", invalid="ignore"):
        clv = np.where(bar_rng > 1e-12, (2.0 * c - h - l) / bar_rng, 0.0)
        ibs = np.where(bar_rng > 1e-12, (c - l) / bar_rng, 0.5)

    d["prev_o"] = np.r_[np.nan, o[:-1]] if n > 0 else np.array([], dtype=np.float64)
    d["prev_h"] = prev_h
    d["prev_l"] = prev_l
    d["prev_c"] = prev_c
    d["bar_rng"] = bar_rng
    d["tr"] = tr
    d["atr"] = atr
    d["atr_ma50"] = atr_ma50
    d["chop14"] = chop14
    d["sma50"] = sma50
    d["sma200"] = sma200
    d["ema20"] = ema20
    d["prev_ema20"] = np.r_[np.nan, ema20[:-1]] if n > 0 else np.array([], dtype=np.float64)
    d["prev_atr"] = np.r_[np.nan, atr[:-1]] if n > 0 else np.array([], dtype=np.float64)
    d["vr"] = vr
    d["clv"] = clv
    d["ibs"] = ibs

    if tf == "H4":
        d = st.add_causal_sr_zones(d, left=3, right=3, break_buf=0.25)
        d = st.add_causal_trendlines(d, left=3, right=3, break_buf=0.25)
    return d


def load_tf_frame(sym: str, tf: str) -> pd.DataFrame:
    """Load CSV, strip <= 0 placeholder bars, add UTC metadata and strictly causal indicators."""
    csv_p = DATA_BASE / sym / f"{tf}.csv"
    if not csv_p.exists():
        raise FileNotFoundError(f"Missing dataset: {csv_p}")
    raw = pd.read_csv(
        csv_p,
        usecols=["time", "open", "high", "low", "close", "tick_volume", "real_volume", "spread"],
    )
    o = raw["open"].to_numpy(dtype=np.float64)
    h = raw["high"].to_numpy(dtype=np.float64)
    l = raw["low"].to_numpy(dtype=np.float64)
    c = raw["close"].to_numpy(dtype=np.float64)
    ok = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    raw = raw.loc[ok].copy()

    ot = pd.to_datetime(raw["time"], utc=True)
    raw["open_time"] = ot
    raw = raw.sort_values("open_time").drop_duplicates(subset=["open_time"], keep="last").reset_index(drop=True)
    ot = raw["open_time"]
    ct = ot + pd.Timedelta(minutes=TF_MINUTES[tf])

    rv = raw["real_volume"].to_numpy(dtype=np.float64)
    tv = raw["tick_volume"].to_numpy(dtype=np.float64)
    vol = rv if (rv > 0).sum() > 0.5 * len(raw) else tv

    df = pd.DataFrame({
        "open_time": ot,
        "close_time": ct,
        "open_ts": utc_epoch_s_from_series(ot),
        "day_id": utc_day_id_from_series(ot),
        "hhmm": (ot.dt.hour * 100 + ot.dt.minute).to_numpy(dtype=np.int32),
        "o": raw["open"].to_numpy(dtype=np.float64),
        "h": raw["high"].to_numpy(dtype=np.float64),
        "l": raw["low"].to_numpy(dtype=np.float64),
        "c": raw["close"].to_numpy(dtype=np.float64),
        "vol": vol,
        "spread": raw["spread"].to_numpy(dtype=np.int32),
    })
    return compute_tf_indicators(df, tf)


def merge_anchor_to_entry(
    entry_df: pd.DataFrame,
    anchor_df: pd.DataFrame,
    prefix: str = "a_",
    extra_cols: list[str] | None = None,
) -> pd.DataFrame:
    """Strictly causal backward asof join: anchor.close_time <= entry.open_time."""
    base_cols = [
        "close_time", "open_time", "c", "bar_rng", "atr", "atr_ma50",
        "chop14", "sma50", "sma200", "ema20", "ibs",
    ]
    cols = base_cols + ([c for c in extra_cols if c not in base_cols] if extra_cols else [])
    a_sub = anchor_df[cols].rename(columns={col: f"{prefix}{col}" for col in cols})
    merged = pd.merge_asof(
        entry_df.sort_values("open_time").reset_index(drop=True),
        a_sub.sort_values(f"{prefix}close_time").reset_index(drop=True),
        left_on="open_time",
        right_on=f"{prefix}close_time",
        direction="backward",
    )
    ok = merged[f"{prefix}close_time"].notna()
    assert bool((merged.loc[ok, f"{prefix}close_time"] <= merged.loc[ok, "open_time"]).all()), (
        f"HTF LOOKAHEAD DETECTED on prefix={prefix}!"
    )
    return merged


def load_all_v1_frames(syms: list[str] | None = None) -> tuple[dict[str, dict[str, pd.DataFrame]], dict[str, dict]]:
    """Load D1, H4, H1 frames plus aligned anchor joins and M1 caches for V1 universe."""
    use_syms = V1_SYMBOLS if syms is None else syms
    frames: dict[str, dict[str, pd.DataFrame]] = {}
    m1_map: dict[str, dict] = {}
    for s in use_syms:
        d1 = load_tf_frame(s, "D1")
        h4 = load_tf_frame(s, "H4")
        h1 = load_tf_frame(s, "H1")
        h4_d1 = merge_anchor_to_entry(h4, d1, prefix="a_")
        h1_d1 = merge_anchor_to_entry(h1, d1, prefix="d1_")
        h1_d1_h4 = merge_anchor_to_entry(h1_d1, h4, prefix="h4_")
        frames[s] = {
            "D1": d1,
            "H4": h4,
            "H1": h1,
            "H4_D1": h4_d1,
            "H1_D1_H4": h1_d1_h4,
            "D1_meta": mp.prep_tf_arrays(d1),
            "H4_meta": mp.prep_tf_arrays(h4_d1),
            "H1_meta": mp.prep_tf_arrays(h1_d1_h4),
        }
        m1_map[s] = mp.load_m1(s)
    return frames, m1_map


# ---------------------------------------------------------------------------
# Block 2 — The Weather Report (Closed Anchor Bar)
# ---------------------------------------------------------------------------
def compute_weather(
    df: pd.DataFrame,
    sma_col: str = "sma200",
    prefix: str = "a_",
    chop_trend_max: float = 52.0,
    chop_side_min: float = 55.0,
) -> dict[str, np.ndarray]:
    """Classify each bar strictly from closed anchor indicators + bar shock check."""
    a_c = df[f"{prefix}c"].to_numpy(dtype=np.float64)
    a_sma = df[f"{prefix}{sma_col}"].to_numpy(dtype=np.float64)
    a_chop = df[f"{prefix}chop14"].to_numpy(dtype=np.float64)
    a_atr = df[f"{prefix}atr"].to_numpy(dtype=np.float64)
    a_atr50 = df[f"{prefix}atr_ma50"].to_numpy(dtype=np.float64)
    a_rng = df[f"{prefix}bar_rng"].to_numpy(dtype=np.float64)

    e_atr = df["atr"].to_numpy(dtype=np.float64)
    e_rng = df["bar_rng"].to_numpy(dtype=np.float64)

    dir_bias = np.where(
        np.isfinite(a_c) & np.isfinite(a_sma),
        np.where(a_c > a_sma, 1, np.where(a_c < a_sma, -1, 0)),
        0,
    ).astype(np.int8)

    valid_storm = (
        np.isfinite(a_atr) & (a_atr > 0.0)
        & np.isfinite(a_atr50) & (a_atr50 > 0.0)
        & np.isfinite(e_atr) & (e_atr > 0.0)
    )
    shock = (
        (~valid_storm)
        | (a_atr > 2.5 * a_atr50)
        | (a_rng > 3.5 * a_atr)
        | (e_rng > 3.5 * e_atr)
    )
    hurricane = shock.astype(bool)

    state = np.full(len(df), W_INVALID, dtype=np.int8)
    chop_ok = np.isfinite(a_chop)
    is_calm = chop_ok & (a_chop > chop_side_min)
    is_trend = chop_ok & (a_chop < chop_trend_max)
    is_buf = chop_ok & (~is_calm) & (~is_trend)

    state = np.where(is_buf, W_NEUTRAL_BUF, state)
    state = np.where(is_calm, W_CALM_BOX, state)
    state = np.where(is_trend & (dir_bias == 1), W_SUNNY_UP, state)
    state = np.where(is_trend & (dir_bias == -1), W_STORMY_DOWN, state)
    state = np.where(hurricane, W_HURRICANE, state)

    return {
        "dir_bias": dir_bias,
        "hurricane": hurricane,
        "state": state.astype(np.int8),
        "valid_storm": valid_storm,
    }


def _first_valid_ts(open_ts: np.ndarray, mask: np.ndarray) -> int | None:
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return None
    return int(open_ts[int(idx[0])])


def _one_shot_per_day(sig: np.ndarray, day_id: np.ndarray) -> np.ndarray:
    """Keep strictly the first non-zero signal per UTC day_id."""
    out = np.zeros_like(sig, dtype=np.int8)
    last_day = -10**18
    for i in range(len(sig)):
        s = int(sig[i])
        if s != 0 and int(day_id[i]) != last_day:
            out[i] = s
            last_day = int(day_id[i])
    return out


def _causal_month_wdays(open_times: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal Gregorian weekday index & remaining weekdays in month."""
    dt = pd.to_datetime(open_times, utc=True)
    years = dt.dt.year.to_numpy()
    months = dt.dt.month.to_numpy()
    days = dt.dt.day.to_numpy()
    n = len(years)
    wday_in_m = np.zeros(n, dtype=np.int32)
    rem_wdays = np.zeros(n, dtype=np.int32)
    cache: dict[tuple[int, int], list[int]] = {}
    for i in range(n):
        ym = (int(years[i]), int(months[i]))
        if ym not in cache:
            nd = calendar.monthrange(ym[0], ym[1])[1]
            cache[ym] = [1 if calendar.weekday(ym[0], ym[1], d) < 5 else 0 for d in range(1, nd + 1)]
        is_wd = cache[ym]
        d = int(days[i])
        wday_in_m[i] = sum(is_wd[:d])
        rem_wdays[i] = sum(is_wd[d:])
    return wday_in_m, rem_wdays


def _compute_causal_asian_range(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-UTC-day Asian Range from H1 bars 00:00..07:00 (00:00–07:59 UTC, >=4 bars)."""
    day_id = df["day_id"].to_numpy(dtype=np.int64)
    hhmm = df["hhmm"].to_numpy(dtype=np.int32)
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    n = len(df)
    asia_hi = np.full(n, np.nan, dtype=np.float64)
    asia_lo = np.full(n, np.nan, dtype=np.float64)
    asia_cnt = np.zeros(n, dtype=np.int32)

    cur_d = -10**18
    ahi = -1e300
    alo = 1e300
    cnt = 0
    for i in range(n):
        di = int(day_id[i])
        if di != cur_d:
            cur_d = di
            ahi = -1e300
            alo = 1e300
            cnt = 0
        hm = int(hhmm[i])
        if hm <= 700:
            if np.isfinite(h[i]) and np.isfinite(l[i]):
                if h[i] > ahi:
                    ahi = float(h[i])
                if l[i] < alo:
                    alo = float(l[i])
                cnt += 1
        elif cnt >= 4:
            asia_hi[i] = ahi
            asia_lo[i] = alo
            asia_cnt[i] = cnt
    return asia_hi, asia_lo, asia_cnt


def _apply_fast_daily_flatten(exit_sig: np.ndarray, hhmm: np.ndarray, flat_bar_hm: int) -> np.ndarray:
    """Force daily-flat exit signal >= flat_bar_hm so exit executes at next H1 open <= cutoff."""
    out = exit_sig.copy()
    out[hhmm >= int(flat_bar_hm)] = 2
    return out


# ---------------------------------------------------------------------------
# Blocks 3 & 4 — Edge Modules A / B / C / D + Order Triggers
# ---------------------------------------------------------------------------
def build_module_spec(
    sym: str,
    sym_frames: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    """Build causal signal, exit_sig, SL/TP/trail arrays and sim kwargs for one config."""
    prof = SYMBOL_PROFILES[sym]
    mod = spec["module"]       # "A", "B", "C", "D"
    lane = spec["lane"]        # "Slow", "Fast"
    cfg_id = spec["cfg_id"]
    is_dflat = 1 if lane == "Fast" else 0
    order_type = spec.get("order", "MKT")
    lim_frac = 0.10 if order_type in ("LIM4H", "LIM8H") else 0.0
    lim_exp = 240 if order_type == "LIM4H" else (480 if order_type == "LIM8H" else 0)
    fri_hm = int(prof["fri_hm"]) if spec.get("fri_flat", is_dflat == 1) else 0

    exit_sig: np.ndarray | None = None
    tp_dist: np.ndarray | None = None
    trail_atr_arr: np.ndarray | None = None
    trail_mode = 0
    be_trig_r = 0.0
    trail_atr_mult = 0.0
    first_profit_min_hold = 0
    stagn_bars = 0
    stagn_min_r = 0.0
    hold_bars = int(spec["hold_bars"])
    dir_mode = int(spec.get("dir_mode", 0))

    if mod == "A" and lane == "Slow":
        df = sym_frames["H4_D1"]
        tf_meta = sym_frames["H4_meta"]
        w = compute_weather(df, sma_col="sma200", prefix="a_")
        state = w["state"]
        vr = df["vr"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        srb = df["sr_break"].to_numpy(dtype=np.int8)
        srcnt = df["sr_break_cnt"].to_numpy(dtype=np.int16)
        tlb = df["tl_break"].to_numpy(dtype=np.int8)
        hv = np.isfinite(vr) & (vr >= 1.2)
        sr_ok = (srb != 0) & (srcnt >= 3)
        tl_ok = (tlb != 0)
        kind = spec["setup"]  # SR | TL | BOTH
        raw_dir = np.zeros(len(df), dtype=np.int8)
        if kind == "SR":
            raw_dir = np.where(sr_ok, srb, 0).astype(np.int8)
        elif kind == "TL":
            raw_dir = np.where(tl_ok, tlb, 0).astype(np.int8)
        else:
            raw_dir = np.where(sr_ok, srb, np.where(tl_ok, tlb, 0)).astype(np.int8)

        sig = np.where(
            hv & (state == W_SUNNY_UP) & (raw_dir == 1), 1,
            np.where(hv & (state == W_STORMY_DOWN) & (raw_dir == -1), -1, 0),
        ).astype(np.int8)
        valid_mask = np.isfinite(df["a_sma200"].to_numpy()) & np.isfinite(df["a_chop14"].to_numpy()) & np.isfinite(atr) & hv
        sl_dist = float(spec["sl_m"]) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 0.75))
        trail_atr_mult = float(spec["trl_m"])
        trail_atr_arr = atr
        tf_name = "H4"

    elif mod == "A" and lane == "Fast":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        anc = spec["anchor"]  # D1_SMA50 | H4_SMA200
        if anc == "D1_SMA50":
            w = compute_weather(df, sma_col="sma50", prefix="d1_")
            valid_anc = np.isfinite(df["d1_sma50"].to_numpy()) & np.isfinite(df["d1_chop14"].to_numpy())
        else:
            w = compute_weather(df, sma_col="sma200", prefix="h4_")
            valid_anc = np.isfinite(df["h4_sma200"].to_numpy()) & np.isfinite(df["h4_chop14"].to_numpy())
        state = w["state"]
        asia_hi, asia_lo, asia_cnt = _compute_causal_asian_range(df)
        asia_rng = asia_hi - asia_lo
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)

        rng_ok = (asia_cnt >= 4) & np.isfinite(asia_rng) & (asia_rng > 0.0) & np.isfinite(d1_atr) & (asia_rng <= 2.0 * d1_atr)
        win_ok = (hhmm >= 800) & (hhmm <= int(prof["fast_entry_end_hm"]))
        hv = np.isfinite(vr) & (vr >= 1.2)
        raw = np.where(
            rng_ok & win_ok & hv & (state == W_SUNNY_UP) & (c > asia_hi), 1,
            np.where(rng_ok & win_ok & hv & (state == W_STORMY_DOWN) & (c < asia_lo), -1, 0),
        ).astype(np.int8)
        sig = _one_shot_per_day(raw, day_id)
        exit_sig = _apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, int(prof["fast_flat_bar_hm"]))
        valid_mask = valid_anc & np.isfinite(d1_atr) & np.isfinite(atr) & hv
        if spec["sl_kind"] == "RNG":
            sl_dist = float(spec["sl_m"]) * asia_rng
        else:
            sl_dist = float(spec["sl_m"]) * atr
        trail_mode = 3
        be_trig_r = float(spec.get("be_r", 0.75))
        trail_atr_mult = float(spec["trl_m"])
        trail_atr_arr = atr
        tf_name = "H1"

    elif mod == "B" and lane == "Slow":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = compute_weather(df, sma_col="sma200", prefix="d1_")
        state = w["state"]
        d1_c = df["d1_c"].to_numpy(dtype=np.float64)
        d1_e20 = df["d1_ema20"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        d1_ibs = df["d1_ibs"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        prev_h = df["prev_h"].to_numpy(dtype=np.float64)
        prev_l = df["prev_l"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)

        kelt_l = np.isfinite(d1_e20) & np.isfinite(d1_atr) & (d1_c < d1_e20 - 1.5 * d1_atr)
        kelt_s = np.isfinite(d1_e20) & np.isfinite(d1_atr) & (d1_c > d1_e20 + 1.5 * d1_atr)
        ibs_l = np.isfinite(d1_ibs) & (d1_ibs <= 0.15)
        ibs_s = np.isfinite(d1_ibs) & (d1_ibs >= 0.85)
        setup = spec["setup"]  # KELT | IBS | BOTH
        if setup == "KELT":
            st_l, st_s = kelt_l, kelt_s
        elif setup == "IBS":
            st_l, st_s = ibs_l, ibs_s
        else:
            st_l, st_s = (kelt_l | ibs_l), (kelt_s | ibs_s)

        win_ok = (hhmm >= 700) & (hhmm <= 1800)
        turn_l = np.isfinite(prev_h) & (c > prev_h)
        turn_s = np.isfinite(prev_l) & (c < prev_l)
        raw = np.where(
            win_ok & (state == W_SUNNY_UP) & st_l & turn_l, 1,
            np.where(win_ok & (state == W_STORMY_DOWN) & st_s & turn_s, -1, 0),
        ).astype(np.int8)
        sig = _one_shot_per_day(raw, day_id)
        valid_mask = np.isfinite(df["d1_sma200"].to_numpy()) & np.isfinite(df["d1_chop14"].to_numpy()) & np.isfinite(d1_e20) & np.isfinite(d1_atr)
        sl_dist = float(spec["sl_m"]) * d1_atr
        if spec["tp_mode"] == "FP4":
            first_profit_min_hold = 4
        else:
            tp_dist = float(spec["tp_m"]) * d1_atr
        if spec.get("early_cut", False):
            stagn_bars = hold_bars // 2
            stagn_min_r = -0.45
        tf_name = "H1"

    elif mod == "B" and lane == "Fast":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        anc = spec["anchor"]  # D1_SMA50 | H4_SMA200
        if anc == "D1_SMA50":
            w = compute_weather(df, sma_col="sma50", prefix="d1_")
            valid_anc = np.isfinite(df["d1_sma50"].to_numpy()) & np.isfinite(df["d1_chop14"].to_numpy())
        else:
            w = compute_weather(df, sma_col="sma200", prefix="h4_")
            valid_anc = np.isfinite(df["h4_sma200"].to_numpy()) & np.isfinite(df["h4_chop14"].to_numpy())
        state = w["state"]
        c = df["c"].to_numpy(dtype=np.float64)
        pc = df["prev_c"].to_numpy(dtype=np.float64)
        pe20 = df["prev_ema20"].to_numpy(dtype=np.float64)
        patr = df["prev_atr"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        prev_h = df["prev_h"].to_numpy(dtype=np.float64)
        prev_l = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)

        k_str = float(spec["stretch"])
        st_l = np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc <= pe20 - k_str * patr)
        st_s = np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc >= pe20 + k_str * patr)
        v_ok = np.isfinite(vr) & (vr >= 1.0)
        turn_l = np.isfinite(prev_h) & (c > prev_h) & (clv > 0.0) & v_ok
        turn_s = np.isfinite(prev_l) & (c < prev_l) & (clv < 0.0) & v_ok
        win_ok = (hhmm >= 700) & (hhmm <= int(prof["fast_entry_end_hm"]))
        raw = np.where(
            win_ok & (state == W_SUNNY_UP) & st_l & turn_l, 1,
            np.where(win_ok & (state == W_STORMY_DOWN) & st_s & turn_s, -1, 0),
        ).astype(np.int8)
        sig = _one_shot_per_day(raw, day_id)
        exit_sig = _apply_fast_daily_flatten(np.zeros(len(df), dtype=np.int8), hhmm, int(prof["fast_flat_bar_hm"]))
        valid_mask = valid_anc & np.isfinite(pe20) & np.isfinite(atr) & v_ok
        sl_dist = float(spec["sl_m"]) * atr
        if spec["tp_mode"] == "FP2":
            first_profit_min_hold = 2
        else:
            tp_dist = float(spec["tp_m"]) * atr
        if spec.get("early_cut", False):
            stagn_bars = hold_bars // 2
            stagn_min_r = -0.45
        tf_name = "H1"

    elif mod == "C" and lane == "Slow":
        tf_name = spec["tf"]  # D1 | H4
        if tf_name == "D1":
            df = sym_frames["D1"]
            tf_meta = sym_frames["D1_meta"]
            w = compute_weather(df, sma_col="sma50", prefix="")
            valid_anc = np.isfinite(df["chop14"].to_numpy()) & np.isfinite(df["ema20"].to_numpy()) & np.isfinite(df["atr"].to_numpy())
        else:
            df = sym_frames["H4_D1"]
            tf_meta = sym_frames["H4_meta"]
            w = compute_weather(df, sma_col="sma50", prefix="a_")
            valid_anc = np.isfinite(df["a_chop14"].to_numpy()) & np.isfinite(df["ema20"].to_numpy()) & np.isfinite(df["atr"].to_numpy())
        state = w["state"]
        c = df["c"].to_numpy(dtype=np.float64)
        o = df["o"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        pc = df["prev_c"].to_numpy(dtype=np.float64)
        pe20 = df["prev_ema20"].to_numpy(dtype=np.float64)
        patr = df["prev_atr"].to_numpy(dtype=np.float64)
        prev_h = df["prev_h"].to_numpy(dtype=np.float64)
        prev_l = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)

        if spec["entry"] == "TURN":
            st_l = np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc < pe20 - 1.5 * patr) & ((c > prev_h) | (c > o))
            st_s = np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc > pe20 + 1.5 * patr) & ((c < prev_l) | (c < o))
        else:  # BAND_TURN
            st_l = np.isfinite(e20) & np.isfinite(atr) & (c < e20 - 1.5 * atr) & (clv > 0.0)
            st_s = np.isfinite(e20) & np.isfinite(atr) & (c > e20 + 1.5 * atr) & (clv < 0.0)

        sig = np.where(
            (state == W_CALM_BOX) & st_l, 1,
            np.where((state == W_CALM_BOX) & st_s, -1, 0),
        ).astype(np.int8)
        sl_dist = float(spec["sl_m"]) * atr
        tp_mode = spec["tp_mode"]
        if tp_mode == "EMA20":
            exit_sig = np.where(np.isfinite(e20) & (c >= e20), 1, np.where(np.isfinite(e20) & (c <= e20), -1, 0)).astype(np.int8)
        elif tp_mode == "FP1":
            first_profit_min_hold = 1
        else:
            tp_dist = 1.5 * atr
        valid_mask = valid_anc

    elif mod == "C" and lane == "Fast":
        df = sym_frames["H1_D1_H4"]
        tf_meta = sym_frames["H1_meta"]
        w = compute_weather(df, sma_col="sma50", prefix="d1_")
        state = w["state"]
        c = df["c"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        pc = df["prev_c"].to_numpy(dtype=np.float64)
        pe20 = df["prev_ema20"].to_numpy(dtype=np.float64)
        patr = df["prev_atr"].to_numpy(dtype=np.float64)
        prev_h = df["prev_h"].to_numpy(dtype=np.float64)
        prev_l = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)

        v_ok = np.isfinite(vr) & (vr >= 1.0)
        st_l = np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc < pe20 - 1.8 * patr) & (c > prev_h) & (clv > 0.0) & v_ok
        st_s = np.isfinite(pc) & np.isfinite(pe20) & np.isfinite(patr) & (pc > pe20 + 1.8 * patr) & (c < prev_l) & (clv < 0.0) & v_ok
        win_ok = (hhmm >= 700) & (hhmm <= int(prof["fast_entry_end_hm"]))
        raw = np.where(
            win_ok & (state == W_CALM_BOX) & st_l, 1,
            np.where(win_ok & (state == W_CALM_BOX) & st_s, -1, 0),
        ).astype(np.int8)
        sig = _one_shot_per_day(raw, day_id)

        tp_mode = spec["tp_mode"]
        ex = np.zeros(len(df), dtype=np.int8)
        if tp_mode == "EMA20":
            ex = np.where(np.isfinite(e20) & (c >= e20), 1, np.where(np.isfinite(e20) & (c <= e20), -1, 0)).astype(np.int8)
        elif tp_mode == "FP2":
            first_profit_min_hold = 2
        else:
            tp_dist = 1.5 * atr
        exit_sig = _apply_fast_daily_flatten(ex, hhmm, int(prof["fast_flat_bar_hm"]))
        sl_dist = float(spec["sl_m"]) * atr
        valid_mask = np.isfinite(df["d1_chop14"].to_numpy()) & np.isfinite(pe20) & np.isfinite(atr) & v_ok
        tf_name = "H1"

    elif mod == "D" and lane == "Slow":
        df = sym_frames["D1"]
        tf_meta = sym_frames["D1_meta"]
        # Obey_Weather = No, Hurricane Guard STRICTLY ON for entries only
        w = compute_weather(df, sma_col="sma200", prefix="")
        hurricane = w["hurricane"]
        atr = df["atr"].to_numpy(dtype=np.float64)
        wd_in, rem_wd = _causal_month_wdays(df["open_time"])
        kind = spec["setup"]  # LS | L5 | S5
        if kind == "LS":
            raw_sig = np.where(rem_wd == 5, 1, np.where(wd_in == 1, -1, 0)).astype(np.int8)
            exit_sig = np.where(rem_wd == 0, 1, np.where(wd_in == 5, -1, 0)).astype(np.int8)
        elif kind == "L5":
            raw_sig = np.where(rem_wd == 5, 1, 0).astype(np.int8)
            exit_sig = np.where(rem_wd == 0, 1, 0).astype(np.int8)
        else:  # S5
            raw_sig = np.where(wd_in == 1, -1, 0).astype(np.int8)
            exit_sig = np.where(wd_in == 5, -1, 0).astype(np.int8)
        sig = np.where(~hurricane, raw_sig, 0).astype(np.int8)
        sl_dist = float(spec["sl_m"]) * atr
        valid_mask = w["valid_storm"] & np.isfinite(atr)
        tf_name = "D1"

    else:
        raise ValueError(f"Unsupported module/lane: {mod}/{lane}")

    open_ts = df["open_ts"].to_numpy(dtype=np.int64)
    first_val = _first_valid_ts(open_ts, valid_mask)
    return {
        "cfg_id": cfg_id,
        "sym": sym,
        "label": prof["label"],
        "sector": prof["sector"],
        "module": mod,
        "lane": lane,
        "tf_name": tf_name,
        "order": order_type,
        "is_dflat_cfg": is_dflat,
        "tf_meta": tf_meta,
        "sig": sig,
        "exit_sig": exit_sig,
        "sl_dist": sl_dist,
        "tp_dist": tp_dist,
        "trail_atr_arr": trail_atr_arr,
        "first_valid_ts": first_val,
        "first_valid_date": ts_to_iso_date(first_val),
        "sim_kw": dict(
            hold_bars=hold_bars,
            trail_mode=trail_mode,
            be_trig_r=be_trig_r,
            be_buf_ticks=1.0,
            trail_atr_mult=trail_atr_mult,
            min_move_ticks=1.0,
            warmup_bars=1,
            dir_mode=dir_mode,
            first_profit_min_hold=first_profit_min_hold,
            stagn_bars=stagn_bars,
            stagn_min_r=stagn_min_r,
            fri_flatten_hm=fri_hm,
            limit_pb_sl_frac=lim_frac,
            limit_exp_min=lim_exp,
            spread_mode="clean_median",
            max_spread_ticks=MAX_SPREAD_TICKS,
        ),
    }


# ---------------------------------------------------------------------------
# Block 5 — Execution Wrapper (Fixed Dollar Stop Budget Cap)
# ---------------------------------------------------------------------------
def run_module_sim(
    built: dict[str, Any],
    m1: dict,
    start_ts: int,
    end_ts: int,
    start_bal: float = 15000.0,
    slip_ticks: float = 0.0,
    return_trades: bool = False,
) -> dict[str, Any]:
    sym = built["sym"]
    prof = SYMBOL_PROFILES[sym]
    is_df = int(built["is_dflat_cfg"])
    mg_1 = float(prof["day_mg"] if is_df else prof["ovn_mg"])
    risk_pct = 100.0 * float(prof["max_sl_usd"]) / float(start_bal)
    kw = dict(built["sim_kw"])
    kw.update(
        contract_div=float(prof["cdiv"]),
        margin_override=mg_1,
        rt_fee=float(prof["fee"]),
        start_bal=float(start_bal),
        sl_cap_mode="fixed_start",
        risk_pct=risk_pct,
        start_ts=int(start_ts),
        end_ts=int(end_ts),
        slip_stop_ticks=float(slip_ticks),
        return_trades=return_trades,
    )
    res = mp.sim_mt5_parity(
        built["tf_meta"], m1, sym,
        built["sig"], built["sl_dist"], built["tp_dist"],
        trail_atr_arr=built["trail_atr_arr"],
        exit_sig_arr=built["exit_sig"],
        **kw,
    )
    if return_trades:
        enriched = []
        for t in res["trades_log"]:
            tc = dict(t)
            tc.update(
                symbol=sym,
                label=prof["label"],
                live_symbol=prof["live_sym"],
                sector=prof["sector"],
                cfg_id=built["cfg_id"],
                module=built["module"],
                lane=built["lane"],
                is_dflat_cfg=is_df,
                ovn_mg=float(prof["ovn_mg"]),
                day_mg=float(prof["day_mg"]),
                margin_eff=mg_1,
                dpp_eff=float(res["dpp_eff"]),
                rt_fee=float(prof["fee"]),
                max_sl_usd=float(prof["max_sl_usd"]),
            )
            enriched.append(tc)
        res["trades_log"] = enriched
    return res


def is_trade_same_day_flat(t: dict) -> bool:
    """Strictly verify on actual M1 UTC entry/exit timestamps that trade closed same day before cutoff."""
    ets = int(t["entry_ts"])
    xts = int(t["exit_ts"])
    if ets // 86400 != xts // 86400:
        return False
    hm = ((xts % 86400) // 3600) * 100 + ((xts % 3600) // 60)
    cutoff = 1805 if t["symbol"] in GRAINS else 2045
    return hm <= cutoff


def calc_daily_flat_pct(trades: list[dict]) -> float:
    if not trades:
        return 100.0
    ok = sum(1 for t in trades if is_trade_same_day_flat(t))
    return 100.0 * ok / len(trades)


# ---------------------------------------------------------------------------
# Block 6 — Shared Account Brain & M1-Bucketed Worst-Case MTM Simulator
# ---------------------------------------------------------------------------
def max_concurrent_per_symbol(trades: list[dict]) -> int:
    """Exact half-open [entry_ts, exit_ts) interval overlap sweep per symbol."""
    by_sym: dict[str, list[tuple[int, int]]] = {}
    for t in trades:
        sym = t["symbol"]
        by_sym.setdefault(sym, []).append((int(t["entry_ts"]), 1))
        by_sym[sym].append((int(t["exit_ts"]), -1))
    peak = 0
    for evs in by_sym.values():
        evs.sort(key=lambda x: (x[0], x[1]))  # -1 exits before +1 entries at same ts
        cur = 0
        for _, delta in evs:
            cur += delta
            if cur > peak:
                peak = cur
    return peak


def _pf(gp: float, gl: float) -> float:
    if gl > 0.0:
        return gp / gl
    return 99.99 if gp > 0.0 else 0.0


def sim_shared_m1_mtm(
    trades: list[dict],
    m1_map: dict[str, dict],
    start_bal: float,
    span_yrs: float,
) -> dict[str, Any]:
    """Exact M1-bucketed hourly worst-case intrabar MTM simulator."""
    max_same = max_concurrent_per_symbol(trades)
    if not trades:
        return dict(
            trades=0, wr_pct=0.0, pf=0.0, pf_h1=0.0, pf_h2=0.0, pf_22_25=0.0,
            net_af=0.0, start_bal=start_bal, span_yrs=span_yrs,
            total_gain_pct=0.0, avg_yr_pct=0.0,
            max_dd_usd=0.0, max_dd_pct=0.0, min_eq=start_bal,
            max_open=0, peak_mg_pct=0.0, stopout=0, surv=1,
            max_concurrent_same_sym=0,
            daily_pnl=pd.Series(dtype=np.float64),
        )

    assert all(t["entry_ts"] <= t["exit_ts"] for t in trades), "Inverted trade timestamps!"

    h_min = min(int(t["entry_ts"]) for t in trades) // 3600 * 3600
    h_max = max(int(t["exit_ts"]) for t in trades) // 3600 * 3600
    n_hrs = (h_max - h_min) // 3600 + 1

    closed_delta = np.zeros(n_hrs, dtype=np.float64)
    open_float = np.zeros(n_hrs, dtype=np.float64)
    open_pos = np.zeros(n_hrs, dtype=np.int32)
    used_margin = np.zeros(n_hrs, dtype=np.float64)

    gp = gl = gp1 = gl1 = gp2 = gl2 = gp25 = gl25 = 0.0
    wins = 0
    daily_map: dict[int, float] = {}

    for t in trades:
        sym = t["symbol"]
        m1 = m1_map[sym]
        ts_arr = m1["ts"]
        pt = mp.MT5_SPECS[sym][2]
        d = int(t["dir"])
        e_ts = int(t["entry_ts"])
        x_ts = int(t["exit_ts"])
        epx = float(t["entry_px"])
        pnl = float(t["pnl_af"])
        dpp_eff = float(t["dpp_eff"])
        mg_eff = float(t["margin_eff"])
        fee = float(t["rt_fee"])

        x_day = x_ts // 86400
        daily_map[x_day] = daily_map.get(x_day, 0.0) + pnl

        if pnl > 0.0:
            wins += 1
            gp += pnl
            if e_ts < H2_START:
                gp1 += pnl
            else:
                gp2 += pnl
                if e_ts < Y26_START:
                    gp25 += pnl
        else:
            ap = -pnl
            gl += ap
            if e_ts < H2_START:
                gl1 += ap
            else:
                gl2 += ap
                if e_ts < Y26_START:
                    gl25 += ap

        x_hi = (x_ts // 3600 * 3600 - h_min) // 3600
        closed_delta[x_hi] += pnl

        a = int(np.searchsorted(ts_arr, e_ts, side="left"))
        b = int(np.searchsorted(ts_arr, x_ts, side="right"))
        if b > a:
            ts_sl = ts_arr[a:b]
            adv = m1["l"][a:b] if d == 1 else (m1["h"][a:b] + m1["sp_clean"][a:b] * pt)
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

    eq_for_mg = np.maximum(1.0, worst_eq)
    peak_mg_pct = float(np.max(100.0 * used_margin / eq_for_mg))
    stopout = int(np.any((used_margin > 0.0) & (worst_eq < used_margin)))
    net_af = gp - gl
    gain_pct = 100.0 * net_af / start_bal if start_bal > 0 else 0.0
    avg_yr = gain_pct / span_yrs if span_yrs > 0 else 0.0

    ds_idx = sorted(daily_map.keys())
    daily_pnl = pd.Series([daily_map[k] for k in ds_idx], index=ds_idx, dtype=np.float64)

    return dict(
        trades=len(trades),
        wr_pct=100.0 * wins / len(trades),
        pf=_pf(gp, gl),
        pf_h1=_pf(gp1, gl1),
        pf_h2=_pf(gp2, gl2),
        pf_22_25=_pf(gp25, gl25),
        net_af=net_af,
        start_bal=start_bal,
        span_yrs=span_yrs,
        total_gain_pct=gain_pct,
        avg_yr_pct=avg_yr,
        max_dd_usd=max_dd_usd,
        max_dd_pct=max_dd_pct,
        min_eq=min_eq,
        max_open=max_open,
        peak_mg_pct=peak_mg_pct,
        stopout=stopout,
        surv=int(stopout == 0),
        max_concurrent_same_sym=max_same,
        daily_pnl=daily_pnl,
    )


def sim_v1_account_brain(
    trades: list[dict],
    m1_map: dict[str, dict],
    start_bal: float,
    span_yrs: float,
    sizing_mode: str = "OPT2_MS25",
    max_margin_pct: float = 50.0,
    max_open_risk_pct: float = 8.0,
    max_per_sym: int = 1,
    max_ovn_per_sector: int = 1,
    max_fast_per_sector: int = 1,
    soft_dd_pct: float = 8.0,
    soft_reset_pct: float = 4.0,
    hard_daily_pct: float = 5.0,
    hard_total_pct: float = 15.0,
    enable_hard_kill: bool = True,
    milestone_mult: float = 1.25,
    milestone_syms: set[str] | None = None,
    return_accepted: bool = False,
) -> dict[str, Any]:
    """Block 6 Shared Account Brain simulator."""
    ms_syms = set(V1_SYMBOLS) if milestone_syms is None else set(milestone_syms)
    ordered = sorted(
        trades,
        key=lambda x: (int(x["entry_ts"]), int(x["exit_ts"]), int(x.get("mod_rank", 1)), x["symbol"], x["cfg_id"]),
    )

    active: list[dict] = []
    accepted: list[dict] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    day_start_eq = float(start_bal)
    last_day: int | None = None

    brake_on = False
    soft_brake_trips = 0
    hard_daily_trips = 0
    hard_total_trips = 0
    hard_total_locked = False
    hard_daily_locked_day: int | None = None
    hard_trip_dates: list[str] = []

    skip_counts: dict[str, int] = {}

    def _bump(k: str) -> None:
        skip_counts[k] = skip_counts.get(k, 0) + 1

    def _close_up_to(ts_limit: int) -> None:
        nonlocal active, realized_eq, peak_eq, day_start_eq, last_day
        nonlocal brake_on, soft_brake_trips, hard_daily_trips, hard_total_trips
        nonlocal hard_total_locked, hard_daily_locked_day
        to_close = [a for a in active if a["exit_ts"] <= ts_limit]
        if not to_close:
            return
        to_close.sort(key=lambda a: a["exit_ts"])
        active = [a for a in active if a["exit_ts"] > ts_limit]
        for a in to_close:
            cd = a["exit_ts"] // 86400
            if last_day is None or cd > last_day:
                day_start_eq = realized_eq
                last_day = cd
            realized_eq += a["pnl_scaled"]
            if realized_eq > peak_eq:
                peak_eq = realized_eq
            t_dd = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
            d_dd = 100.0 * max(0.0, day_start_eq - realized_eq) / day_start_eq if day_start_eq > 0 else 0.0
            if soft_dd_pct > 0.0:
                if not brake_on and t_dd >= soft_dd_pct:
                    brake_on = True
                    soft_brake_trips += 1
                elif brake_on and t_dd <= soft_reset_pct:
                    brake_on = False
            if enable_hard_kill:
                if not hard_total_locked and t_dd >= hard_total_pct:
                    hard_total_locked = True
                    hard_total_trips += 1
                    hard_trip_dates.append(f"TOTAL:{ts_to_iso_date(a['exit_ts'])}")
                if hard_daily_locked_day != cd and d_dd >= hard_daily_pct:
                    hard_daily_locked_day = cd
                    hard_daily_trips += 1
                    hard_trip_dates.append(f"DAILY:{ts_to_iso_date(a['exit_ts'])}")

    qty_sum = 0
    peak_qty = 0
    dflat_cnt = 0

    for t in ordered:
        ets = int(t["entry_ts"])
        _close_up_to(ets)
        cur_day = ets // 86400
        if last_day is None or cur_day > last_day:
            day_start_eq = realized_eq
            last_day = cur_day

        t_dd = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
        d_dd = 100.0 * max(0.0, day_start_eq - realized_eq) / day_start_eq if day_start_eq > 0 else 0.0

        if soft_dd_pct > 0.0:
            if not brake_on and t_dd >= soft_dd_pct:
                brake_on = True
                soft_brake_trips += 1
            elif brake_on and t_dd <= soft_reset_pct:
                brake_on = False

        if enable_hard_kill:
            if hard_total_locked or t_dd >= hard_total_pct:
                if not hard_total_locked:
                    hard_total_locked = True
                    hard_total_trips += 1
                    hard_trip_dates.append(f"TOTAL:{ts_to_iso_date(ets)}")
                _bump("hard_total")
                continue
            if hard_daily_locked_day == cur_day or d_dd >= hard_daily_pct:
                if hard_daily_locked_day != cur_day:
                    hard_daily_locked_day = cur_day
                    hard_daily_trips += 1
                    hard_trip_dates.append(f"DAILY:{ts_to_iso_date(ets)}")
                _bump("hard_daily")
                continue

        sym = t["symbol"]
        sec = t.get("sector", SYMBOL_PROFILES[sym]["sector"])
        is_df_cfg = bool(t.get("is_dflat_cfg", 0))
        mod_rank = int(t.get("mod_rank", 1))
        is_sec_fast = bool(t.get("is_secondary_fast", False))

        if brake_on and (mod_rank > 1 or (is_df_cfg and is_sec_fast)):
            _bump("soft_brake_pause")
            continue

        if sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            _bump("per_sym")
            continue

        if not is_df_cfg:
            if sum(1 for a in active if (not a["is_df_cfg"]) and a["sector"] == sec) >= max_ovn_per_sector:
                _bump("ovn_sector")
                continue
        else:
            if max_fast_per_sector > 0 and sum(1 for a in active if a["is_df_cfg"] and a["sector"] == sec) >= max_fast_per_sector:
                _bump("fast_sector")
                continue

        # Strict margin honesty: Day margin ONLY if explicit Fast config AND verified actual M1 same-day exit
        use_df = is_df_cfg and is_trade_same_day_flat(t)
        prof = SYMBOL_PROFILES[sym]
        mg_1 = float(prof["day_mg"] if use_df else prof["ovn_mg"])
        if use_df and realized_eq > 100000.0:
            mg_1 *= 2.0

        risk_1 = abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"])
        used_mg = sum(a["mg_scaled"] for a in active)
        open_risk = sum(a["risk_scaled"] for a in active)

        if sizing_mode == "OPT1_1X":
            qty = 1
        elif sizing_mode == "OPT2_MS25":
            if (realized_eq >= milestone_mult * start_bal) and (not brake_on) and (sym in ms_syms):
                qty = 2
            else:
                qty = 1
        elif sizing_mode == "OPT2_PROG":
            if (realized_eq >= milestone_mult * start_bal) and (not brake_on) and (sym in ms_syms):
                qty = min(4, 2 + int((realized_eq - milestone_mult * start_bal) / (0.50 * start_bal)))
            else:
                qty = 1
        else:
            raise ValueError(f"Unknown sizing_mode: {sizing_mode}")

        if max_margin_pct > 0.0 and mg_1 > 0.0:
            max_q_mg = int(np.floor(max(0.0, realized_eq * (max_margin_pct / 100.0) - used_mg) / mg_1))
            qty = min(qty, max_q_mg)
            if qty < 1:
                _bump("margin_cap")
                continue

        if max_open_risk_pct > 0.0 and risk_1 > 0.0:
            max_q_rk = int(np.floor(max(0.0, realized_eq * (max_open_risk_pct / 100.0) - open_risk) / risk_1))
            qty = min(qty, max_q_rk)
            if qty < 1:
                _bump("open_risk_cap")
                continue

        tc = dict(t)
        tc["pnl_af"] = float(t["pnl_af"]) * qty
        tc["rt_fee"] = float(t["rt_fee"]) * qty
        tc["dpp_eff"] = float(t["dpp_eff"]) * qty
        tc["margin_eff"] = mg_1 * qty
        tc["qty"] = qty
        tc["is_dflat"] = int(use_df)
        tc["risk_usd"] = risk_1 * qty
        accepted.append(tc)

        active.append(dict(
            exit_ts=int(t["exit_ts"]),
            symbol=sym,
            sector=sec,
            is_df_cfg=is_df_cfg,
            pnl_scaled=tc["pnl_af"],
            mg_scaled=tc["margin_eff"],
            risk_scaled=tc["risk_usd"],
        ))
        qty_sum += qty
        if qty > peak_qty:
            peak_qty = qty
        if use_df:
            dflat_cnt += 1

    # Flush remaining active trades for trip-count completeness
    if active:
        _close_up_to(10**18)

    r = sim_shared_m1_mtm(accepted, m1_map, start_bal, span_yrs)
    assert r["max_concurrent_same_sym"] <= max_per_sym, (
        f"AMP NETTING VIOLATION: max_concurrent_same_sym={r['max_concurrent_same_sym']} > {max_per_sym}"
    )
    r.update(
        skipped=sum(skip_counts.values()),
        skip_counts=skip_counts,
        avg_qty=(qty_sum / len(accepted)) if accepted else 0.0,
        peak_qty=peak_qty,
        dflat_pct=(100.0 * dflat_cnt / len(accepted)) if accepted else 0.0,
        soft_brake_trips=soft_brake_trips,
        hard_daily_trips=hard_daily_trips,
        hard_total_trips=hard_total_trips,
        hard_trip_dates=hard_trip_dates,
    )
    if return_accepted:
        r["accepted"] = accepted
    return r


# ---------------------------------------------------------------------------
# Self-Test (Prefix-Invariance Causality, Margin Honesty, 3-Gear DD, Overlap)
# ---------------------------------------------------------------------------
def selftest() -> None:
    print("Running v1_6block_engine selftest...", flush=True)
    # 1) Real-data Weather Report & anchor-merge prefix-invariance causality test (GCE)
    d1_full = load_tf_frame("GCE", "D1")
    h4_full = load_tf_frame("GCE", "H4")
    h4_d1_full = merge_anchor_to_entry(h4_full, d1_full, prefix="a_")
    w_full = compute_weather(h4_d1_full, sma_col="sma200", prefix="a_")

    cut_h4 = 600
    cut_ts = h4_full.iloc[cut_h4 - 1]["close_time"]
    d1_sub = compute_tf_indicators(d1_full[d1_full["close_time"] <= cut_ts][["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c", "vol", "spread"]].reset_index(drop=True), "D1")
    h4_sub = compute_tf_indicators(h4_full.iloc[:cut_h4][["open_time", "close_time", "open_ts", "day_id", "hhmm", "o", "h", "l", "c", "vol", "spread"]].reset_index(drop=True), "H4")
    h4_d1_sub = merge_anchor_to_entry(h4_sub, d1_sub, prefix="a_")
    w_sub = compute_weather(h4_d1_sub, sma_col="sma200", prefix="a_")
    assert np.array_equal(w_full["state"][:cut_h4], w_sub["state"]), "Weather state prefix-invariance FAILED!"
    assert np.array_equal(w_full["dir_bias"][:cut_h4], w_sub["dir_bias"]), "Weather dir_bias prefix-invariance FAILED!"
    assert np.array_equal(w_full["hurricane"][:cut_h4], w_sub["hurricane"]), "Weather hurricane prefix-invariance FAILED!"

    # Also test D1 SMA200 not backfilled in 2016
    assert d1_full["sma200"].iloc[:199].isna().all(), "D1 SMA200 backfilled!"
    assert np.isfinite(d1_full["sma200"].iloc[199]), "D1 SMA200 missing at index 199!"
    print(f"  [OK] Prefix-invariance causality (GCE H4_D1 cut={cut_h4}) & D1 SMA200 first valid: {ts_to_iso_date(int(d1_full['open_ts'].iloc[199]))}")

    # 2) Synthetic AccountBrain tests: overlap=0, margin cap, 2x day margin > $100k, Soft Brake, Hard Kill
    base_ts = _ts_utc("2022-03-01")
    m1_ts = np.arange(base_ts, base_ts + 20 * 86400, 60, dtype=np.int64)
    flat = np.full(len(m1_ts), 100.0, dtype=np.float64)
    sp = np.ones(len(m1_ts), dtype=np.int32)
    m1_syn = {s: {"ts": m1_ts, "o": flat, "h": flat + 0.1, "l": flat - 0.1, "c": flat, "sp_clean": sp} for s in ["GCE", "M6B", "TUA", "ZCE"]}

    def _mk_t(sym, day_off, h_in, h_out, pnl, is_df=0, mod_rank=1, sl_d=2.0, dpp=10.0, cfg_id="T"):
        ets = base_ts + day_off * 86400 + h_in * 3600
        xts = base_ts + day_off * 86400 + h_out * 3600
        return dict(
            symbol=sym, sector=SYMBOL_PROFILES[sym]["sector"], cfg_id=cfg_id,
            entry_ts=ets, exit_ts=xts, entry_px=100.0, exit_px=100.0,
            sl_init=100.0 - sl_d, dpp_eff=dpp, rt_fee=1.50,
            pnl_af=pnl, dir=1, is_dflat_cfg=is_df, mod_rank=mod_rank,
        )

    # 2a) Overlap blocking (same symbol)
    t_ov = [_mk_t("GCE", 0, 8, 12, 50.0, cfg_id="A"), _mk_t("GCE", 0, 10, 14, 50.0, cfg_id="B")]
    r_ov = sim_v1_account_brain(t_ov, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X")
    assert r_ov["trades"] == 1 and r_ov["max_concurrent_same_sym"] == 1, f"Overlap test failed: {r_ov}"

    # 2b) Soft Brake (-8% / -4%) pauses mod_rank=2 and resumes once recovered to <= -4%
    t_sb = [
        _mk_t("M6B", 0, 8, 10, -850.0, mod_rank=1, sl_d=0.01, dpp=6250.0),   # DD = 8.5% -> brake ON
        _mk_t("M6B", 1, 8, 10, 100.0, mod_rank=2, sl_d=0.01, dpp=6250.0),    # paused!
        _mk_t("M6B", 2, 8, 10, 500.0, mod_rank=1, sl_d=0.01, dpp=6250.0),    # DD = 3.5% -> brake OFF
        _mk_t("M6B", 3, 8, 10, 100.0, mod_rank=2, sl_d=0.01, dpp=6250.0),    # allowed!
    ]
    r_sb = sim_v1_account_brain(t_sb, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X", enable_hard_kill=False)
    assert r_sb["trades"] == 3 and r_sb["soft_brake_trips"] == 1 and r_sb["skip_counts"].get("soft_brake_pause", 0) == 1, f"Soft brake fail: {r_sb}"

    # 2c) Hard Kill (-5% daily) blocks rest of day, allows next day; (-15% total) locks permanently
    t_hk = [
        _mk_t("M6B", 0, 8, 10, -520.0, sl_d=0.01, dpp=6250.0),   # -5.2% daily -> daily lock
        _mk_t("M6B", 0, 11, 13, 100.0, sl_d=0.01, dpp=6250.0),   # blocked same day
        _mk_t("M6B", 1, 8, 10, -1050.0, sl_d=0.01, dpp=6250.0),  # total DD = 15.7% -> total lock
        _mk_t("M6B", 2, 8, 10, 500.0, sl_d=0.01, dpp=6250.0),    # blocked permanently
    ]
    r_hk = sim_v1_account_brain(t_hk, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X", enable_hard_kill=True)
    assert r_hk["trades"] == 2 and r_hk["hard_daily_trips"] == 2 and r_hk["hard_total_trips"] == 1, f"Hard kill fail: {r_hk}"
    assert r_hk["hard_trip_dates"] == ["DAILY:2022-03-01", "TOTAL:2022-03-02", "DAILY:2022-03-02"], f"Trip dates fail: {r_hk['hard_trip_dates']}"

    # 2d) Margin honesty: Fast trade exiting after cutoff (21:00) MUST pay OVN margin, NOT day margin
    t_late = [_mk_t("GCE", 0, 8, 21, 10.0, is_df=1, sl_d=2.0, dpp=10.0)]
    r_late = sim_v1_account_brain(t_late, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X", return_accepted=True)
    assert r_late["accepted"][0]["is_dflat"] == 0 and abs(r_late["accepted"][0]["margin_eff"] - 2428.0) < 1e-9

    # 2e) AMP 2x day-margin step-up above $100k equity
    t_100k = [_mk_t("GCE", 0, 8, 18, 10.0, is_df=1, sl_d=2.0, dpp=10.0)]
    r_100k = sim_v1_account_brain(t_100k, m1_syn, 110000.0, 1.0, sizing_mode="OPT1_1X", return_accepted=True)
    assert r_100k["accepted"][0]["is_dflat"] == 1 and abs(r_100k["accepted"][0]["margin_eff"] - 2.0 * 607.0) < 1e-9

    # 2f) Milestone Step-Up (OPT2_MS25): 1x before +25%, 2x after +25%
    t_ms = [
        _mk_t("M6B", 0, 8, 10, 2600.0, sl_d=0.01, dpp=6250.0),  # eq -> 12,600 (+26%)
        _mk_t("M6B", 1, 8, 10, 50.0, sl_d=0.01, dpp=6250.0),    # must scale to 2x!
    ]
    r_ms = sim_v1_account_brain(t_ms, m1_syn, 10000.0, 1.0, sizing_mode="OPT2_MS25", return_accepted=True)
    assert r_ms["accepted"][0]["qty"] == 1 and r_ms["accepted"][1]["qty"] == 2, f"MS25 fail: {r_ms['accepted']}"

    # 2g) 50% margin cap blocks 3rd overnight trade when margin > 50% equity
    t_mg = [
        _mk_t("GCE", 0, 8, 16, 0.0, is_df=0, sl_d=2.0, dpp=10.0),   # OVN $2,428 (24.3%)
        _mk_t("TUA", 0, 9, 16, 0.0, is_df=0, sl_d=0.05, dpp=2000.0), # OVN $1,320 (cum 37.5%)
        _mk_t("ZCE", 0, 10, 16, 0.0, is_df=0, sl_d=2.0, dpp=50.0),   # OVN $1,210 (cum 49.6%)
    ]
    # Add 4th sector check: M6B ($187) would push to 51.45% > 50% -> MUST skip!
    t_mg.append(_mk_t("M6B", 0, 11, 16, 0.0, is_df=0, sl_d=0.01, dpp=6250.0))
    r_mg = sim_v1_account_brain(t_mg, m1_syn, 10000.0, 1.0, sizing_mode="OPT1_1X", max_margin_pct=50.0, max_open_risk_pct=50.0)
    assert r_mg["trades"] == 3 and r_mg["skip_counts"].get("margin_cap", 0) == 1, f"Margin cap fail: {r_mg}"

    print("  [OK] AccountBrain overlap=0, Soft Brake (-8/-4), Hard Kill (-5/-15), late-exit OVN margin, 2x >$100k step-up, MS25, and 50% margin cap PASS")
    print("V1 6-BLOCK ENGINE SELFTEST OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print("Import v1_6block_engine or run with --selftest.")
