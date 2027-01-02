"""Module C — Sideways Range Fade: D1 Keltner extremes -> SMA5 mean reversion (C_D1_KELT_S5)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..contracts import BaseEdge, EdgeOutput, SymbolProfile, WeatherFrame, WeatherMode


class SidewaysKeltnerFadeEdge(BaseEdge):
    """Fades D1 EMA20 +/- Keltner extremes during sideways chop (C_D1_KELT_S5)."""

    name = "C_D1_KELT_S5"
    timeframe = "D1"
    weather_mode = WeatherMode.CHOP_ONLY

    def __init__(self, kelt_m: float = 1.5, sl_m: float = 2.0) -> None:
        self.kelt_m = float(kelt_m)
        self.sl_m = float(sl_m)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        c = df["c"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        s5 = df["sma5"].to_numpy(dtype=np.float64)
        atr = df["atr"].to_numpy(dtype=np.float64)
        xl = np.isfinite(e20) & np.isfinite(atr) & (c <= e20 - self.kelt_m * atr)
        xs = np.isfinite(e20) & np.isfinite(atr) & (c >= e20 + self.kelt_m * atr)
        sig = np.where(xl & ~xs, 1, np.where(xs & ~xl, -1, 0)).astype(np.int8)
        s5_ok = np.isfinite(s5)
        exit_sig = np.where(
            s5_ok & (c == s5), 2,
            np.where(s5_ok & (c > s5), 1, np.where(s5_ok & (c < s5), -1, 0)),
        ).astype(np.int8)
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * atr, exit_sig=exit_sig,
        )
