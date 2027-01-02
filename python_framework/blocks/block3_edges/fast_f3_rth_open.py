"""Fast Lane F3 — CBOT RTH Open Continuation (08:30-09:30 CT -> 12:55 CT)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..contracts import BaseEdge, EdgeOutput, SymbolProfile, WeatherFrame, WeatherMode


class CbotRthOpenEdge(BaseEdge):
    """Continuation after a strong CBOT 08:30-09:30 CT opening impulse (F3_CBOT_RTH_K10)."""

    name = "F3_CBOT_RTH_K10"
    timeframe = "RTH_H1"
    weather_mode = WeatherMode.TREND_DIR_ONLY

    def __init__(self, k_imp: float = 1.0, sl_m: float = 1.5) -> None:
        self.k_imp = float(k_imp)
        self.sl_m = float(sl_m)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        b_idx = df["b_idx"].to_numpy(dtype=np.int64)
        o = df["o"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        patr = df["prev_atr"].to_numpy(dtype=np.float64)
        ok = (b_idx == 0) & np.isfinite(patr) & (patr > 0.0)
        imp = c - o
        sig = np.where(ok & (imp >= self.k_imp * patr), 1, np.where(ok & (imp <= -self.k_imp * patr), -1, 0)).astype(np.int8)
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * patr,
        )
