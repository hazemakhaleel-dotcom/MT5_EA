"""Module B — Trend Snapback: D1 Keltner stretch -> H1 turn (B_DKELT15_B)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ...core.indicators import in_session_hm
from ..contracts import BaseEdge, EdgeOutput, SymbolProfile, WeatherFrame, WeatherMode


class KeltnerSnapbackEdge(BaseEdge):
    """Buys dips / shorts pops inside an active D1 trend (B_DKELT15_B)."""

    name = "B_DKELT15_B"
    timeframe = "H1"
    weather_mode = WeatherMode.TREND_DIR_ONLY

    def __init__(self, kelt_m: float = 1.5, sl_m: float = 1.25, tp_m: float = 2.5, clv_thr: float = 0.2, start_hm: int = 100, end_hm: int = 1200) -> None:
        self.kelt_m = float(kelt_m)
        self.sl_m = float(sl_m)
        self.tp_m = float(tp_m)
        self.clv_thr = float(clv_thr)
        self.start_hm = int(start_hm)
        self.end_hm = int(end_hm)

    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        df = frames[self.timeframe]
        d1_c = df["d1_c"].to_numpy(dtype=np.float64)
        d1_s20 = df["d1_sma20"].to_numpy(dtype=np.float64)
        d1_atr = df["d1_atr"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        ct_hm = df["ct_hhmm"].to_numpy(dtype=np.int32)
        win = in_session_hm(ct_hm, self.start_hm, self.end_hm)
        kl = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c < d1_s20 - self.kelt_m * d1_atr) & np.isfinite(ph) & (c > ph) & np.isfinite(clv) & (clv > self.clv_thr)
        ks = np.isfinite(d1_s20) & np.isfinite(d1_atr) & (d1_c > d1_s20 + self.kelt_m * d1_atr) & np.isfinite(pl) & (c < pl) & np.isfinite(clv) & (clv < -self.clv_thr)
        sig = np.where(win & kl & ~ks, 1, np.where(win & ks & ~kl, -1, 0)).astype(np.int8)
        return EdgeOutput(
            name=self.name, timeframe=self.timeframe, weather_mode=self.weather_mode,
            df=df, sig=sig, sl_dist=self.sl_m * d1_atr, tp_dist=self.tp_m * d1_atr,
        )
