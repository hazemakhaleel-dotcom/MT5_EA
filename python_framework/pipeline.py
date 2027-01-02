"""Swappable 6-Block Pipeline & Portfolio Runner."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .blocks.block2_weather import StandardWeather
from .blocks.block3_edges import make_edge
from .blocks.block4_trigger import StandardTrigger
from .blocks.block5_exits import StandardExitEngine
from .blocks.block6_account_brain import V24cAccountBrain
from .blocks.contracts import (
    AccountBrainConfig,
    BaseAccountBrain,
    BaseEdge,
    BaseExitEngine,
    BaseTrigger,
    BaseWeather,
    EdgeOutput,
    ExitConfig,
    PortfolioResult,
    SleeveSpec,
    SymbolProfile,
    TriggerConfig,
)


class SixBlockPipeline:
    """Runs Blocks 1 -> 5 for a single symbol/sleeve using swappable block instances."""

    def __init__(
        self,
        weather: BaseWeather | None = None,
        trigger: BaseTrigger | None = None,
        exit_engine: BaseExitEngine | None = None,
    ) -> None:
        self.weather: BaseWeather = weather or StandardWeather()
        self.trigger: BaseTrigger = trigger or StandardTrigger()
        self.exit_engine: BaseExitEngine = exit_engine or StandardExitEngine()

    def evaluate_signals(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        edge: BaseEdge,
        trigger_cfg: TriggerConfig | None = None,
        cfg_id: str | None = None,
    ) -> EdgeOutput:
        tcfg = trigger_cfg or TriggerConfig()
        df_edge = frames[edge.timeframe]
        wf = self.weather.classify(df_edge, profile)
        raw_out = edge.evaluate(frames, profile, wf)
        trig_out = self.trigger.apply(raw_out, profile, wf, tcfg)
        trig_out.metadata["cfg_id"] = cfg_id or edge.name
        return trig_out

    def run_sleeve(
        self,
        frames: dict[str, pd.DataFrame],
        m1: dict[str, np.ndarray],
        spec: SleeveSpec,
        start_ts: int,
        end_ts: int,
        start_bal: float = 15000.0,
        edge_override: BaseEdge | None = None,
    ) -> dict[str, Any]:
        edge = edge_override or make_edge(spec.edge_id, **spec.edge_params)
        trig = self.evaluate_signals(frames, spec.profile, edge, spec.trigger_cfg, cfg_id=spec.cfg_id)
        return self.exit_engine.simulate(
            triggered=trig,
            m1=m1,
            profile=spec.profile,
            exit_cfg=spec.exit_cfg,
            start_ts=start_ts,
            end_ts=end_ts,
            start_bal=start_bal,
            return_trades=True,
        )


class PortfolioRunner:
    """Runs Block 6 (swappable BaseAccountBrain) across one or more sleeves."""

    def __init__(self, brain: BaseAccountBrain | None = None) -> None:
        self.brain: BaseAccountBrain = brain or V24cAccountBrain()

    def run(
        self,
        trades: list[dict[str, Any]],
        profiles: dict[str, SymbolProfile],
        cfg: AccountBrainConfig,
        span_yrs: float,
        med_stop_map: dict[tuple[str, str], float] | None = None,
    ) -> PortfolioResult:
        return self.brain.simulate_portfolio(
            trades=trades,
            profiles=profiles,
            cfg=cfg,
            span_yrs=span_yrs,
            med_stop_map=med_stop_map,
        )
