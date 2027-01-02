"""Module D — Scheduled Calendar Flow: Treasury Turn-of-Month (D_TOM_LS)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..contracts import BaseEdge, EdgeOutput, SymbolProfile, WeatherFrame, WeatherMode


class TurnOfMonthEdge(BaseEdge):
    """Captures institutional month-end / start-of-month bond rebalancing (D_TOM_LS)."""

    name = "D_TOM_LS"
    timeframe = "D1"
    weather_mode = WeatherMode.BYPASS_CALENDAR

    def __init__(self, l_rem: int = 5, s_in: int = 1, s_out: int = 5, sl_m: float = 2.0) -> None:
        self.l_rem = int(l_rem)
        self.s_in = int(s_in)
        self.s_out = int(s_out)
        self.sl_m = float(sl_m)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        wd_in = df["wday_in_m"].to_numpy(dtype=np.int32)
        rem_wd = df["rem_wdays"].to_numpy(dtype=np.int32)
        atr = df["atr"].to_numpy(dtype=np.float64)
        sig = np.where(rem_wd == self.l_rem, 1, np.where(wd_in == self.s_in, -1, 0)).astype(np.int8)
        exit_l = (rem_wd == 0)
        exit_s = (wd_in == self.s_out)
        exit_sig = np.where(exit_l & exit_s, 2, np.where(exit_l, 1, np.where(exit_s, -1, 0))).astype(np.int8)
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * atr, exit_sig=exit_sig,
        )
