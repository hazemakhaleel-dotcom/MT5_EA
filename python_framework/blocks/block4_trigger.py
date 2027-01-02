"""Block 4 — The Trigger: weather gating, direction mask, dedup & order type."""
from __future__ import annotations

import numpy as np

from .contracts import (
    BaseTrigger,
    EdgeOutput,
    OrderKind,
    SymbolProfile,
    TriggerConfig,
    WeatherFrame,
    WeatherMode,
    WeatherState,
)


def _one_shot_per_day(sig: np.ndarray, day_ids: np.ndarray, per_dir: bool = False) -> np.ndarray:
    out = np.zeros_like(sig)
    seen: set[tuple[int, int]] = set()
    for i in range(len(sig)):
        s = int(sig[i])
        if s == 0:
            continue
        key = (int(day_ids[i]), s if per_dir else 0)
        if key not in seen:
            seen.add(key)
            out[i] = s
    return out


class StandardTrigger(BaseTrigger):
    """Closed-candle trigger matching MQL5 CS6BTriggerDefault."""

    def apply(
        self,
        edge_out: EdgeOutput,
        profile: SymbolProfile,
        weather: WeatherFrame,
        cfg: TriggerConfig,
    ) -> EdgeOutput:
        sig = np.array(edge_out.sig, dtype=np.int8, copy=True)
        wm = edge_out.weather_mode

        if cfg.respect_hurricane and wm != WeatherMode.NONE:
            sig = np.where(weather.hurricane, 0, sig).astype(np.int8)

        if cfg.respect_weather:
            if wm == WeatherMode.TREND_DIR_ONLY:
                ok_l = (weather.state == int(WeatherState.TREND_UP))
                ok_s = (weather.state == int(WeatherState.TREND_DOWN))
                sig = np.where((sig == 1) & ok_l, 1, np.where((sig == -1) & ok_s, -1, 0)).astype(np.int8)
            elif wm == WeatherMode.CHOP_ONLY:
                ok_c = (weather.state == int(WeatherState.CALM_BOX))
                sig = np.where(ok_c, sig, 0).astype(np.int8)
            # BYPASS_CALENDAR, HURRICANE_ONLY, NONE allow directional flow once hurricane check passed

        dir_mask = profile.allowed_dirs if cfg.allowed_dirs_override is None else cfg.allowed_dirs_override
        if dir_mask == 1:
            sig = np.where(sig == 1, 1, 0).astype(np.int8)
        elif dir_mask == -1:
            sig = np.where(sig == -1, -1, 0).astype(np.int8)

        if (cfg.one_shot_per_day or cfg.one_shot_per_dir_per_day) and "ct_day_id" in edge_out.df.columns:
            day_ids = edge_out.df["ct_day_id"].to_numpy(dtype=np.int64)
            sig = _one_shot_per_day(sig, day_ids, per_dir=cfg.one_shot_per_dir_per_day)

        is_lim = (cfg.order_kind == OrderKind.PULLBACK_LIMIT)
        meta = dict(edge_out.metadata)
        meta["order_kind"] = cfg.order_kind.value
        meta["limit_pb_sl_frac"] = float(cfg.limit_pb_sl_frac) if is_lim else 0.0
        meta["limit_exp_min"] = int(cfg.limit_exp_min) if is_lim else 0

        return EdgeOutput(
            name=edge_out.name,
            timeframe=edge_out.timeframe,
            weather_mode=edge_out.weather_mode,
            df=edge_out.df,
            sig=sig,
            sl_dist=edge_out.sl_dist,
            exit_sig=edge_out.exit_sig,
            tp_dist=edge_out.tp_dist,
            trail_atr=edge_out.trail_atr,
            metadata=meta,
        )
