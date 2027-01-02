"""Module A — Trend Breakouts: Donchian 55-day & Causal H4->H1 Trendline."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ...core.indicators import in_session_hm
from ..contracts import BaseEdge, EdgeOutput, SymbolProfile, WeatherFrame, WeatherMode


class DonchianBreakoutEdge(BaseEdge):
    """Two-sided Donchian channel breakout (A_CTA_DON55_B)."""

    name = "A_CTA_DON55_B"
    timeframe = "D1"
    weather_mode = WeatherMode.TREND_DIR_ONLY

    def __init__(self, don_lb: int = 55, sl_m: float = 2.0) -> None:
        self.don_lb = int(don_lb)
        self.sl_m = float(sl_m)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        c = df["c"].to_numpy(dtype=np.float64)
        h = df["h"].to_numpy(dtype=np.float64)
        l = df["l"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        if self.don_lb == 55 and "don55_hi" in df.columns:
            dh = df["don55_hi"].to_numpy(dtype=np.float64)
            dl = df["don55_lo"].to_numpy(dtype=np.float64)
        else:
            dh = pd.Series(h, dtype=np.float64).shift(1).rolling(self.don_lb, min_periods=self.don_lb).max().to_numpy(dtype=np.float64)
            dl = pd.Series(l, dtype=np.float64).shift(1).rolling(self.don_lb, min_periods=self.don_lb).min().to_numpy(dtype=np.float64)
        sig = np.where(np.isfinite(dh) & (c > dh), 1, np.where(np.isfinite(dl) & (c < dl), -1, 0)).astype(np.int8)
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * atr, trail_atr=atr,
        )


class TrendlineBreakoutEdge(BaseEdge):
    """Two-sided causal H4 pivot trendline break confirmed on H1 (A_TL_H4H1_B)."""

    name = "A_TL_H4H1_B"
    timeframe = "H1"
    weather_mode = WeatherMode.HURRICANE_ONLY

    def __init__(self, b_buf: float = 0.25, min_vr: float = 1.2, sl_m: float = 1.0, start_hm: int = 100, end_hm: int = 1400) -> None:
        self.b_buf = float(b_buf)
        self.min_vr = float(min_vr)
        self.sl_m = float(sl_m)
        self.start_hm = int(start_hm)
        self.end_hm = int(end_hm)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        hc = df["h4lr2_c"].to_numpy(dtype=np.float64)
        hatr = df["h4lr2_atr"].to_numpy(dtype=np.float64)
        hs200 = df["h4lr2_sma200"].to_numpy(dtype=np.float64)
        tsup = df["h4lr2_tl_sup_next"].to_numpy(dtype=np.float64)
        tres = df["h4lr2_tl_res_next"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        cp = df["prev_c"].to_numpy(dtype=np.float64)
        vr = df["vr"].to_numpy(dtype=np.float64)
        ct_hm = df["ct_hhmm"].to_numpy(dtype=np.int32)
        ha_ok = np.isfinite(hatr) & (hatr > 0.0) & np.isfinite(cp)
        up = ha_ok & np.isfinite(tres) & (cp <= tres + 0.15 * hatr) & (c > tres + self.b_buf * hatr) & np.isfinite(hs200) & (hc > hs200)
        dn = ha_ok & np.isfinite(tsup) & (cp >= tsup - 0.15 * hatr) & (c < tsup - self.b_buf * hatr) & np.isfinite(hs200) & (hc < hs200)
        sess = in_session_hm(ct_hm, self.start_hm, self.end_hm) & np.isfinite(vr) & (vr >= self.min_vr)
        sig = np.where(sess & up & ~dn, 1, np.where(sess & dn & ~up, -1, 0)).astype(np.int8)
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * hatr, trail_atr=hatr,
        )
