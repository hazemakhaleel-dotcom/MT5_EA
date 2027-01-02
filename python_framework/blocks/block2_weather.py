"""Block 2 — The Weather Report: default Traffic Light + Always-On Hurricane Guard."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .contracts import BaseWeather, SymbolProfile, WeatherFrame, WeatherState


class StandardWeather(BaseWeather):
    """Traffic Light classifier aligned 1:1 with MQL5 CS6BWeatherDefault."""

    def __init__(
        self,
        sma_col: str | None = None,
        prefix: str | None = None,
        chop_trend_max: float | None = None,
        chop_side_min: float | None = None,
        storm_atr_mult: float | None = None,
        storm_bar_mult: float | None = None,
    ) -> None:
        self.sma_col = sma_col
        self.prefix = prefix
        self.chop_trend_max = chop_trend_max
        self.chop_side_min = chop_side_min
        self.storm_atr_mult = storm_atr_mult
        self.storm_bar_mult = storm_bar_mult

    def classify(self, df: pd.DataFrame, profile: SymbolProfile) -> WeatherFrame:
        pfx = profile.anchor_prefix if self.prefix is None else self.prefix
        scol = profile.anchor_sma_col if self.sma_col is None else self.sma_col
        # Fall back to unprefixed columns when anchor frame is already D1 itself
        if pfx and f"{pfx}c" not in df.columns:
            pfx = ""
        ct_max = profile.chop_trend_max if self.chop_trend_max is None else self.chop_trend_max
        cs_min = profile.chop_side_min if self.chop_side_min is None else self.chop_side_min
        s_atr_m = profile.storm_atr_mult if self.storm_atr_mult is None else self.storm_atr_mult
        s_bar_m = profile.storm_bar_mult if self.storm_bar_mult is None else self.storm_bar_mult

        a_c = df[f"{pfx}c"].to_numpy(dtype=np.float64)
        a_sma = df[f"{pfx}{scol}"].to_numpy(dtype=np.float64)
        a_chop = df[f"{pfx}chop14"].to_numpy(dtype=np.float64)
        a_atr = df[f"{pfx}atr"].to_numpy(dtype=np.float64)
        a_atr50 = df[f"{pfx}atr_ma50"].to_numpy(dtype=np.float64)
        a_rng = df[f"{pfx}bar_rng"].to_numpy(dtype=np.float64)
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
        hurricane = (
            (~valid_storm)
            | (a_atr > s_atr_m * a_atr50)
            | (a_rng > s_bar_m * a_atr)
            | (e_rng > s_bar_m * e_atr)
        ).astype(bool)

        state = np.full(len(df), int(WeatherState.INVALID), dtype=np.int8)
        chop_ok = np.isfinite(a_chop)
        is_calm = chop_ok & (a_chop > cs_min)
        is_trend = chop_ok & (a_chop < ct_max)
        is_buf = chop_ok & (~is_calm) & (~is_trend)

        state = np.where(is_buf, int(WeatherState.NEUTRAL_BUF), state)
        state = np.where(is_calm, int(WeatherState.CALM_BOX), state)
        state = np.where(is_trend & (dir_bias == 1), int(WeatherState.TREND_UP), state)
        state = np.where(is_trend & (dir_bias == -1), int(WeatherState.TREND_DOWN), state)
        state = np.where(hurricane, int(WeatherState.HURRICANE), state)
        return WeatherFrame(state=state, dir_bias=dir_bias, hurricane=hurricane)
