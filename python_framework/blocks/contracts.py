"""Swappable contracts (ABCs & DTOs) for all 6 SHATrade blocks.

Each block sits behind a minimal abstract base class so its internal logic can be
replaced freely without changing the rest of the 6-block pipeline.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any

import numpy as np
import pandas as pd


class Lane(str, Enum):
    SLOW = "Slow"
    FAST = "Fast"


class Sector(str, Enum):
    METALS = "Metals"
    RATES = "Rates"
    FX = "FX"
    GRAINS = "Grains"
    ENERGY = "Energy"
    OTHER = "Other"


class WeatherState(IntEnum):
    INVALID = 0
    TREND_UP = 1
    TREND_DOWN = 2
    CALM_BOX = 3
    NEUTRAL_BUF = 4
    HURRICANE = 5


class WeatherMode(str, Enum):
    TREND_DIR_ONLY = "TREND_DIR_ONLY"
    CHOP_ONLY = "CHOP_ONLY"
    BYPASS_CALENDAR = "BYPASS_CALENDAR"
    HURRICANE_ONLY = "HURRICANE_ONLY"
    NONE = "NONE"


class OrderKind(str, Enum):
    MARKET = "MARKET"
    PULLBACK_LIMIT = "PULLBACK_LIMIT"


@dataclass
class SymbolProfile:
    """Block 1 — The Playground (symbol specs, lane, hours, margins & limits)."""

    symbol: str
    label: str
    sector: Sector
    lane: Lane = Lane.SLOW
    digits: int = 2
    point: float = 0.01
    tick_size: float = 0.01
    tick_value: float = 10.0
    dpp_eff: float = 100.0
    ovn_margin_usd: float = 2000.0
    day_margin_usd: float = 500.0
    rt_fee_usd: float = 4.50
    max_spread_ticks: float = 4.0
    allowed_dirs: int = 0  # 0=Both, 1=LongOnly, -1=ShortOnly
    usd_fx_dir: int = 0    # +1 when Long aligns with Short USD (e.g., M6E/M6A/M6B)
    micro_ceiling: int = 10**9
    is_grain: bool = False
    session_start_hm: int = 0
    session_end_hm: int = 2400
    fast_flatten_hm: int = 1400
    anchor_sma_col: str = "sma200"
    anchor_prefix: str = ""
    chop_trend_max: float = 52.0
    chop_side_min: float = 55.0
    storm_atr_mult: float = 2.5
    storm_bar_mult: float = 3.5

    @property
    def pts_per_tick(self) -> float:
        return max(1.0, round(self.tick_size / self.point)) if self.point > 0 else 1.0

    @property
    def is_day_flat(self) -> bool:
        return self.lane == Lane.FAST

    @property
    def unit_margin_usd(self) -> float:
        return self.day_margin_usd if self.is_day_flat else self.ovn_margin_usd


@dataclass
class WeatherFrame:
    """Block 2 output — per-bar regime classification aligned to edge bars."""

    state: np.ndarray        # WeatherState int8 values
    dir_bias: np.ndarray     # +1 up, -1 down, 0 neutral
    hurricane: np.ndarray    # bool mask (True = extreme volatility / shock)


@dataclass
class EdgeOutput:
    """Block 3 output (and Block 4 refined output) — raw directional setup + stops."""

    name: str
    timeframe: str
    weather_mode: WeatherMode
    df: pd.DataFrame
    sig: np.ndarray                 # int8: +1 long, -1 short, 0 none
    sl_dist: np.ndarray             # float64 stop distance in price units
    exit_sig: np.ndarray | None = None
    tp_dist: np.ndarray | None = None
    trail_atr: np.ndarray | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TriggerConfig:
    """Block 4 configuration — entry timing, order kind, and dedup rules."""

    order_kind: OrderKind = OrderKind.MARKET
    one_shot_per_day: bool = False
    one_shot_per_dir_per_day: bool = False
    limit_pb_sl_frac: float = 0.0
    limit_exp_min: int = 0
    allowed_dirs_override: int | None = None
    respect_weather: bool = True
    respect_hurricane: bool = True


@dataclass
class ExitConfig:
    """Block 5 configuration — stop, target, trail, early cut, and clock exits."""

    hold_bars: int = 0
    trail_mode: int = 0          # 0=none, 3=ATR trail
    be_trig_r: float = 0.0
    be_buf_ticks: float = 1.0
    trail_atr_mult: float = 0.0
    min_move_ticks: float = 1.0
    first_profit_min_hold: int = 0
    stagn_bars: int = 0
    stagn_min_r: float = 0.0
    early_cut_bars: int = 0
    early_cut_r: float = 0.0
    fri_flatten_hm: int = 0
    use_m1_ct_flatten: bool = False
    slip_stop_ticks: float = 0.0


@dataclass
class AccountBrainConfig:
    """Block 6 configuration — V2.4c portfolio risk, sizing, margin & brake rules."""

    start_bal: float = 15000.0
    target_risk_pct: float = 2.25
    slow_stop_cap_pct: float = 6.0
    fast_stop_cap_pct: float = 4.0
    risk_floor_mult: float = 0.75
    round_nearest_integer: bool = True
    pos_margin_cap_pct: float = 25.0
    max_margin_pct: float = 50.0
    max_open_risk_pct: float = 12.0
    max_fx_same_dir_risk_pct: float = 4.0
    max_ag_open_risk_pct: float = 4.0
    max_ag_open_trades: int = 1
    max_per_sym: int = 1
    soft_dd_pct: float = 8.0
    soft_reset_pct: float = 4.0
    hard_daily_pct: float = 5.0
    emergency_kill_pct: float = 25.0
    crisis_mode: str = "none"  # "none" | "cond_highvol" | "full_10y"
    priority_order: dict[str, int] = field(default_factory=lambda: {"D_TOM_LS": 0, "A_CTA_DON55_B": 1})


@dataclass
class SleeveSpec:
    """Pairs one symbol profile with one edge id and optional per-block overrides."""

    cfg_id: str
    profile: SymbolProfile
    edge_id: str
    edge_params: dict[str, Any] = field(default_factory=dict)
    trigger_cfg: TriggerConfig = field(default_factory=TriggerConfig)
    exit_cfg: ExitConfig = field(default_factory=ExitConfig)


@dataclass
class PortfolioResult:
    """Standardized output of Block 6 portfolio simulation."""

    start_bal: float
    end_eq: float
    net_pnl: float
    cagr_pct: float
    pf: float
    trades: int
    wins: int
    max_dd_usd: float
    max_dd_pct: float
    min_eq: float
    stopout: int
    soft_brake_trips: int
    daily_kill_trips: int
    emerg_trips: int
    clamped_trades: int
    skip_counts: dict[str, int]
    accepted_trades: list[dict[str, Any]]
    peak_margin_pct: float = 0.0
    avg_qty: float = 0.0


class BaseWeather(ABC):
    """Block 2 swappable contract: classify market regime from closed anchor data."""

    @abstractmethod
    def classify(self, df: pd.DataFrame, profile: SymbolProfile) -> WeatherFrame:
        raise NotImplementedError


class BaseEdge(ABC):
    """Block 3 swappable contract: produce raw directional setup + stop distance."""

    name: str = "BASE_EDGE"
    timeframe: str = "D1"
    weather_mode: WeatherMode = WeatherMode.TREND_DIR_ONLY

    @abstractmethod
    def evaluate(
        self,
        frames: dict[str, pd.DataFrame],
        profile: SymbolProfile,
        weather: WeatherFrame,
    ) -> EdgeOutput:
        raise NotImplementedError


class BaseTrigger(ABC):
    """Block 4 swappable contract: filter, confirm, dedup & pick order type."""

    @abstractmethod
    def apply(
        self,
        edge_out: EdgeOutput,
        profile: SymbolProfile,
        weather: WeatherFrame,
        cfg: TriggerConfig,
    ) -> EdgeOutput:
        raise NotImplementedError


class BaseExitEngine(ABC):
    """Block 5 swappable contract: build exit plan & simulate via M1 parity engine."""

    @abstractmethod
    def simulate(
        self,
        triggered: EdgeOutput,
        m1: dict[str, np.ndarray],
        profile: SymbolProfile,
        exit_cfg: ExitConfig,
        start_ts: int,
        end_ts: int,
        start_bal: float = 15000.0,
        return_trades: bool = True,
    ) -> dict[str, Any]:
        raise NotImplementedError


class BaseAccountBrain(ABC):
    """Block 6 swappable contract: size, gate, coordinate & simulate portfolio."""

    @abstractmethod
    def simulate_portfolio(
        self,
        trades: list[dict[str, Any]],
        profiles: dict[str, SymbolProfile],
        cfg: AccountBrainConfig,
        span_yrs: float,
        med_stop_map: dict[tuple[str, str], float] | None = None,
    ) -> PortfolioResult:
        raise NotImplementedError
