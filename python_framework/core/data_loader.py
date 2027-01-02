"""Portable AMP MT5 CSV data loader with SHATRADE_DATA_DIR override and CT calendars."""
from __future__ import annotations

import calendar
import datetime as dt_mod
import hashlib
import os
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .indicators import calc_causal_trendlines, enrich_bar_frame

CT_TZ = ZoneInfo("America/Chicago")
EPOCH_UTC = pd.Timestamp("1970-01-01", tz="UTC")
GRAINS = {"ZSE", "ZLE", "ZWA", "ZME", "ZCE", "XC", "XB", "XW"}


def resolve_data_dir() -> Path:
    """Resolve AMP dataset root without hardcoded single-user assumptions."""
    env = os.environ.get("SHATRADE_DATA_DIR")
    if env:
        return Path(env).expanduser()
    for cand in (
        Path("/home/antigravity/market_data/amp_mt5"),
        Path.home() / "market_data" / "amp_mt5",
    ):
        if cand.exists():
            return cand
    return Path.home() / "market_data" / "amp_mt5"


def resolve_cache_dir() -> Path:
    env = os.environ.get("SHATRADE_M1_CACHE")
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parent.parent / "m1_cache"


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt_mod.date:
    d = dt_mod.date(year, month, 1)
    return d + dt_mod.timedelta(days=((weekday - d.weekday()) % 7) + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> dt_mod.date:
    d = dt_mod.date(year, month, calendar.monthrange(year, month)[1])
    return d - dt_mod.timedelta(days=(d.weekday() - weekday) % 7)


def _easter_date(year: int) -> dt_mod.date:
    a, b, c = year % 19, year // 100, year % 100
    d, e, f, g = b // 4, b % 4, (b + 8) // 25, (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt_mod.date(year, month, day)


def build_cme_holiday_sets(years: list[int]) -> tuple[set[int], set[int], set[int]]:
    """Return (grain_early_1205, fx_early_1200, fx_good_friday) as integer YYYYMMDD."""
    grain_early: set[int] = set()
    fx_early: set[int] = set()
    good_fri: set[int] = set()
    for y in years:
        tg = _nth_weekday(y, 11, 3, 4)
        bf = tg + dt_mod.timedelta(days=1)
        for d in (bf, dt_mod.date(y, 12, 24)):
            if d.weekday() < 5:
                ymd = d.year * 10000 + d.month * 100 + d.day
                grain_early.add(ymd)
                fx_early.add(ymd)
        for d in (
            _nth_weekday(y, 1, 0, 3),
            _nth_weekday(y, 2, 0, 3),
            _last_weekday(y, 5, 0),
            _nth_weekday(y, 9, 0, 1),
            tg,
        ):
            fx_early.add(d.year * 10000 + d.month * 100 + d.day)
        if y >= 2022:
            jt = dt_mod.date(y, 6, 19)
            if jt.weekday() == 5:
                jt -= dt_mod.timedelta(days=1)
            elif jt.weekday() == 6:
                jt += dt_mod.timedelta(days=1)
            fx_early.add(jt.year * 10000 + jt.month * 100 + jt.day)
        j4 = dt_mod.date(y, 7, 4)
        if j4.weekday() == 5:
            fx_early.add((j4 - dt_mod.timedelta(days=1)).year * 10000 + 703)
        elif j4.weekday() == 6:
            fx_early.add((j4 + dt_mod.timedelta(days=1)).year * 10000 + 705)
        else:
            fx_early.add(j4.year * 10000 + 704)
            if j4.weekday() >= 1:
                fx_early.add(j4.year * 10000 + 703)
        gf = _easter_date(y) - dt_mod.timedelta(days=2)
        good_fri.add(gf.year * 10000 + gf.month * 100 + gf.day)
    grain_early.add(20250109)
    fx_early.add(20250109)
    return grain_early, fx_early, good_fri


_GRAIN_EARLY, _FX_EARLY, _GOOD_FRI = build_cme_holiday_sets(list(range(2015, 2029)))


def utc_ts_to_ct_arrays(ts_arr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    dt_ct = pd.to_datetime(ts_arr, unit="s", utc=True).tz_convert(CT_TZ)
    ymd = (dt_ct.year * 10000 + dt_ct.month * 100 + dt_ct.day).to_numpy(dtype=np.int32)
    hm = (dt_ct.hour * 100 + dt_ct.minute).to_numpy(dtype=np.int32)
    d_naive = pd.DatetimeIndex(dt_ct.tz_localize(None)).normalize()
    did = ((d_naive - pd.Timestamp("1970-01-01")) // pd.Timedelta("1D")).to_numpy(dtype=np.int64)
    return ymd, did, hm


def build_ct_m1_flatten_mask(sym: str, m1_ts: np.ndarray) -> np.ndarray:
    """Return int8 mask aligned to m1_ts: 0=allow, 1=flatten+block, 2=block entry only."""
    ymd, _, hm = utc_ts_to_ct_arrays(m1_ts)
    mask = np.zeros(len(m1_ts), dtype=np.int8)
    if sym in GRAINS:
        is_early = np.isin(ymd, np.fromiter(_GRAIN_EARLY, dtype=np.int32))
        flat_cut = np.where(is_early, 1155, 1255)
        mask[(hm >= flat_cut) & (hm < 1700)] = 1
        mask[(hm >= 1700) | (hm < 830)] = np.maximum(mask[(hm >= 1700) | (hm < 830)], 2)
    else:
        is_early = np.isin(ymd, np.fromiter(_FX_EARLY, dtype=np.int32))
        is_gf = np.isin(ymd, np.fromiter(_GOOD_FRI, dtype=np.int32))
        flat_cut = np.where(is_early, 1150, 1400)
        mask[(hm >= flat_cut) & (hm < 1700)] = 1
        mask[is_gf & (hm >= 955) & (hm < 1700)] = 1
        mask[is_gf & (hm < 955)] = np.maximum(mask[is_gf & (hm < 955)], 2)
    return mask


def is_trade_same_day_flat_ct(sym: str, entry_ts: int, exit_ts: int) -> bool:
    ed = pd.Timestamp(int(entry_ts), unit="s", tz="UTC").tz_convert(CT_TZ)
    xd = pd.Timestamp(int(exit_ts), unit="s", tz="UTC").tz_convert(CT_TZ)
    if ed.date() != xd.date():
        return False
    ymd = xd.year * 10000 + xd.month * 100 + xd.day
    xhm = xd.hour * 100 + xd.minute
    if sym in GRAINS:
        lim = 1155 if ymd in _GRAIN_EARLY else 1255
        return (ed.hour * 100 + ed.minute >= 830) and (xhm <= lim)
    lim = 955 if ymd in _GOOD_FRI else (1150 if ymd in _FX_EARLY else 1400)
    return xhm <= lim


def merge_causal_close(base: pd.DataFrame, anchor: pd.DataFrame, prefix: str, cols: list[str]) -> pd.DataFrame:
    """Strictly causal merge_asof: anchor close_time <= base close_time."""
    left = base.sort_values("close_time").reset_index(drop=True)
    right = anchor[["close_time"] + [c for c in cols if c in anchor.columns]].sort_values("close_time")
    rename_map = {"close_time": f"{prefix}_ct"}
    for c in cols:
        if c in right.columns:
            rename_map[c] = f"{prefix}{c}"
    right = right.rename(columns=rename_map)
    return pd.merge_asof(left, right, left_on="close_time", right_on=f"{prefix}_ct", direction="backward")


def load_tf_frame(sym: str, tf: str, data_dir: Path | None = None) -> pd.DataFrame:
    root = data_dir or resolve_data_dir()
    p = root / "continuous_backadjusted" / sym / f"{tf}.csv"
    if not p.exists():
        raise FileNotFoundError(f"Missing {tf} data for {sym}: {p}")
    df = pd.read_csv(p)
    df = df.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c"})
    if "real_volume" in df.columns and "tick_volume" in df.columns:
        rv = df["real_volume"].to_numpy(dtype=np.float64)
        tv = df["tick_volume"].to_numpy(dtype=np.float64)
        df["vol"] = np.where(np.isfinite(rv) & (rv > 0.0), rv, tv)
    elif "real_volume" in df.columns:
        df["vol"] = df["real_volume"]
    elif "tick_volume" in df.columns:
        df["vol"] = df["tick_volume"]
    dt = pd.to_datetime(df["time"], utc=True)
    sec_map = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
    df["open_time"] = dt
    df["open_ts"] = ((dt - EPOCH_UTC) // pd.Timedelta("1s")).astype(np.int64)
    df["close_time"] = dt + pd.Timedelta(seconds=sec_map.get(tf, 3600))
    df["year"] = dt.dt.year.astype(np.int32)
    df = df.sort_values("open_ts").drop_duplicates(subset=["open_ts"], keep="last").reset_index(drop=True)
    return enrich_bar_frame(df, is_d1=(tf == "D1"))


def load_m1(sym: str, pts_per_tick: float = 1.0, data_dir: Path | None = None, use_cache: bool = True) -> dict[str, np.ndarray]:
    root = data_dir or resolve_data_dir()
    p = root / "continuous_backadjusted" / sym / "M1.csv"
    src_resolved = str(p.resolve())
    src_hash = hashlib.sha1(src_resolved.encode("utf-8")).hexdigest()[:10]
    cache_dir = resolve_cache_dir()
    cache_path = cache_dir / f"{sym}_{src_hash}_m1.npz"
    p_stat = p.stat() if p.exists() else None

    if use_cache and cache_path.exists():
        try:
            with np.load(cache_path) as z:
                cache_valid = True
                if p_stat is not None:
                    has_meta = ("_meta_mtime_ns" in z.files) and ("_meta_size" in z.files)
                    if has_meta:
                        cache_valid = (
                            int(z["_meta_mtime_ns"][0]) == int(p_stat.st_mtime_ns)
                            and int(z["_meta_size"][0]) == int(p_stat.st_size)
                        )
                    else:
                        cache_valid = cache_path.stat().st_mtime_ns >= p_stat.st_mtime_ns
                if cache_valid:
                    return {k: z[k] for k in z.files if not k.startswith("_meta_")}
        except Exception:
            pass

    if p_stat is None:
        raise FileNotFoundError(f"Missing M1 data for {sym}: {p}")
    df = pd.read_csv(p, usecols=["time", "open", "high", "low", "close", "spread"])
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    ok = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0)
    df = df.loc[ok]
    dt = pd.to_datetime(df["time"], utc=True)
    ts = ((dt - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)
    o = df["open"].to_numpy(dtype=np.float64)
    h = df["high"].to_numpy(dtype=np.float64)
    l = df["low"].to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    spr = df["spread"].to_numpy(dtype=np.int32)
    order = np.argsort(ts, kind="mergesort")
    ts, o, h, l, c, spr = ts[order], o[order], h[order], l[order], c[order], spr[order]
    if len(ts) > 1:
        keep = np.r_[ts[:-1] != ts[1:], True]
        ts, o, h, l, c, spr = ts[keep], o[keep], h[keep], l[keep], c[keep], spr[keep]
    pos = spr[spr > 0]
    med_sp = int(np.median(pos)) if len(pos) else max(1, int(round(pts_per_tick)))
    sp_clean = np.where(spr > 0, spr, med_sp).astype(np.int32)
    flat_ct = build_ct_m1_flatten_mask(sym, ts)
    out = {
        "ts": np.ascontiguousarray(ts, dtype=np.int64),
        "o": np.ascontiguousarray(o, dtype=np.float64),
        "h": np.ascontiguousarray(h, dtype=np.float64),
        "l": np.ascontiguousarray(l, dtype=np.float64),
        "c": np.ascontiguousarray(c, dtype=np.float64),
        "sp_clean": np.ascontiguousarray(sp_clean, dtype=np.int32),
        "m1_flat_ct": np.ascontiguousarray(flat_ct, dtype=np.int8),
    }
    if use_cache:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = cache_path.with_name(f".{cache_path.name}.{os.getpid()}.tmp")
        try:
            with open(tmp_path, "wb") as fh:
                np.savez(
                    fh,
                    **out,
                    _meta_mtime_ns=np.array([int(p_stat.st_mtime_ns)], dtype=np.int64),
                    _meta_size=np.array([int(p_stat.st_size)], dtype=np.int64),
                )
            os.replace(tmp_path, cache_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
    return out


def build_cbot_rth_h1_from_m1(m1: dict[str, np.ndarray], d1: pd.DataFrame) -> pd.DataFrame:
    """Build exact America/Chicago RTH 60-min bars starting at 08:30 CT from M1."""
    ts = m1["ts"]
    _, did, hm = utc_ts_to_ct_arrays(ts)
    sel = (hm >= 830) & (hm < 1325)
    min_since = (hm[sel] // 100 - 8) * 60 + (hm[sel] % 100) - 30
    b_idx = np.clip(min_since // 60, 0, 4).astype(np.int64)
    g = pd.DataFrame({
        "key": did[sel] * 10 + b_idx,
        "did": did[sel],
        "b_idx": b_idx,
        "ts": ts[sel],
        "o": m1["o"][sel],
        "h": m1["h"][sel],
        "l": m1["l"][sel],
        "c": m1["c"][sel],
    })
    agg = g.groupby("key", sort=True).agg(
        ct_day_id=("did", "first"),
        b_idx=("b_idx", "first"),
        open_ts=("ts", "first"),
        o=("o", "first"),
        h=("h", "max"),
        l=("l", "min"),
        c=("c", "last"),
    ).reset_index(drop=True)
    agg["open_time"] = pd.to_datetime(agg["open_ts"], unit="s", utc=True)
    bar_sec = np.where(agg["b_idx"].to_numpy() == 4, 50 * 60, 60 * 60)
    agg["close_time"] = pd.to_datetime(agg["open_ts"].to_numpy() + bar_sec, unit="s", utc=True)
    agg["year"] = agg["open_time"].dt.year.astype(np.int32)
    agg["ct_hhmm"] = (830 + agg["b_idx"].to_numpy() * 100).astype(np.int32)
    agg = enrich_bar_frame(agg, is_d1=False)
    return merge_causal_close(agg, d1, "d1_", ["c", "sma50", "sma200", "atr", "atr_ma50", "bar_rng", "chop14"])


def load_symbol_bundle(sym: str, pts_per_tick: float = 1.0, data_dir: Path | None = None) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """Load D1, H4, H1 (plus RTH_H1 for grains) enriched frames and M1 arrays for one symbol."""
    m1 = load_m1(sym, pts_per_tick=pts_per_tick, data_dir=data_dir)
    d1 = load_tf_frame(sym, "D1", data_dir=data_dir)
    h4 = load_tf_frame(sym, "H4", data_dir=data_dir)
    sup, res = calc_causal_trendlines(
        h4["h"].to_numpy(dtype=np.float64),
        h4["l"].to_numpy(dtype=np.float64),
        h4["c"].to_numpy(dtype=np.float64),
        h4["atr"].to_numpy(dtype=np.float64),
        left=2, right=2, break_buf=0.25,
    )
    h4["tl_sup_next"] = sup
    h4["tl_res_next"] = res
    h1 = load_tf_frame(sym, "H1", data_dir=data_dir)
    _, ct_did, ct_hm = utc_ts_to_ct_arrays(h1["open_ts"].to_numpy(dtype=np.int64))
    h1["ct_day_id"] = ct_did
    h1["ct_hhmm"] = ct_hm

    h1_all = merge_causal_close(h1, d1, "d1_", ["c", "sma20", "sma50", "sma200", "atr", "atr_ma50", "bar_rng", "chop14"])
    h1_all = merge_causal_close(h1_all, h4, "h4lr2_", ["c", "atr", "sma200", "tl_sup_next", "tl_res_next"])
    h4_d1 = merge_causal_close(h4, d1, "d1_", ["c", "sma50", "sma200", "atr", "atr_ma50", "bar_rng", "chop14"])
    frames: dict[str, Any] = {"D1": d1, "H4": h4_d1, "H1": h1_all}
    if sym in GRAINS:
        frames["RTH_H1"] = build_cbot_rth_h1_from_m1(m1, d1)
    return frames, m1
