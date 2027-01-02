"""Template Edge — copy this file to plug a brand-new strategy into the 6-Block pipeline."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..contracts import BaseEdge, EdgeOutput, SymbolProfile, WeatherFrame, WeatherMode


class TemplateEdge(BaseEdge):
    """Minimal neutral strategy skeleton (emits flat signals by default)."""

    name = "TEMPLATE_EDGE"
    timeframe = "D1"
    weather_mode = WeatherMode.TREND_DIR_ONLY

    def __init__(self, sl_m: float = 2.0, tp_m: float = 0.0) -> None:
        self.sl_m = float(sl_m)
        self.tp_m = float(tp_m)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        n = len(df)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sig = np.zeros(n, dtype=np.int8)
        # Replace this line with your custom entry rule (+1 long, -1 short, 0 flat)
        tp_dist = (self.tp_m * atr) if self.tp_m > 0.0 else None
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * atr, tp_dist=tp_dist,
        )
