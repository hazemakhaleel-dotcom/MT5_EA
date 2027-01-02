#!/usr/bin/env python3
"""Self-contained unit tests for python_framework (runs without external CSV data)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from python_framework import (
    AccountBrainConfig,
    BaseAccountBrain,
    BaseEdge,
    BaseExitEngine,
    BaseTrigger,
    BaseWeather,
    EdgeOutput,
    ExitConfig,
    Lane,
    OrderKind,
    PortfolioResult,
    PortfolioRunner,
    Sector,
    SixBlockPipeline,
    SleeveSpec,
    SymbolProfile,
    TriggerConfig,
    WeatherFrame,
    WeatherMode,
    WeatherState,
)
from python_framework.blocks.block1_playground import get_profile
from python_framework.blocks.block2_weather import StandardWeather
from python_framework.blocks.block3_edges import EDGE_REGISTRY, make_edge
from python_framework.blocks.block6_account_brain import V24cAccountBrain, compute_three_zone_qty
from python_framework.core.indicators import calc_causal_trendlines, enrich_bar_frame


def _make_synthetic_d1(n: int = 260) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=n, freq="B", tz="UTC")
    # Smooth uptrend followed by a sharp breakout
    base = 100.0 + np.linspace(0.0, 20.0, n)
    base[-10:] += np.linspace(2.0, 12.0, 10)
    o = base - 0.3
    c = base + 0.3
    h = np.maximum(o, c) + 0.8
    l = np.minimum(o, c) - 0.8
    vol = np.full(n, 5000.0)
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    df = pd.DataFrame({
        "open_time": dates,
        "close_time": dates + pd.Timedelta(days=1),
        "open_ts": ((dates - epoch) // pd.Timedelta("1s")).astype(np.int64),
        "year": dates.year.astype(np.int32),
        "o": o, "h": h, "l": l, "c": c, "vol": vol,
    })
    df = enrich_bar_frame(df, is_d1=True)
    sup, res = calc_causal_trendlines(h, l, c, df["atr"].to_numpy())
    df["tl_sup_next"] = sup
    df["tl_res_next"] = res
    df["ct_day_id"] = np.arange(n, dtype=np.int64)
    df["ct_hhmm"] = np.full(n, 900, dtype=np.int32)
    df["b_idx"] = np.zeros(n, dtype=np.int64)
    # Attach prefixed views so all edges can run on the synthetic frame
    for col in ("c", "sma20", "sma50", "sma200", "atr", "atr_ma50", "bar_rng", "chop14"):
        df[f"d1_{col}"] = df[col]
    for col in ("c", "atr", "sma200", "tl_sup_next", "tl_res_next"):
        df[f"h4lr2_{col}"] = df[col]
    return df


def _make_synthetic_m1(df_d1: pd.DataFrame) -> dict[str, np.ndarray]:
    ts = df_d1["open_ts"].to_numpy(dtype=np.int64) + 60
    o = df_d1["o"].to_numpy(dtype=np.float64)
    h = df_d1["h"].to_numpy(dtype=np.float64)
    l = df_d1["l"].to_numpy(dtype=np.float64)
    c = df_d1["c"].to_numpy(dtype=np.float64)
    sp = np.ones(len(ts), dtype=np.int32)
    mf = np.zeros(len(ts), dtype=np.int8)
    return {"ts": ts, "o": o, "h": h, "l": l, "c": c, "sp_clean": sp, "m1_flat_ct": mf}


def main() -> None:
    d1 = _make_synthetic_d1()
    m1 = _make_synthetic_m1(d1)
    frames = {"D1": d1, "H4": d1, "H1": d1, "RTH_H1": d1}
    prof = get_profile("TUA")

    # 1. Block 1 profile aliases
    assert get_profile("ZT").symbol == "TUA"
    assert get_profile("MGC", allowed_dirs=1).allowed_dirs == 1

    # 2. Block 2 StandardWeather
    w = StandardWeather().classify(d1, prof)
    assert len(w.state) == len(d1)
    assert int(w.state[-1]) == int(WeatherState.TREND_UP)
    assert not bool(w.hurricane[-1])

    # 3. All Block 3 edges in registry run cleanly
    assert len(EDGE_REGISTRY) == 7
    pipe = SixBlockPipeline()
    for eid in EDGE_REGISTRY:
        edge = make_edge(eid)
        out = pipe.evaluate_signals(frames, prof, edge)
        assert len(out.sig) == len(d1), eid
        if eid == "A_CTA_DON55_B":
            assert int((out.sig == 1).sum()) >= 5
        if eid == "D_TOM_LS":
            assert int((out.sig != 0).sum()) >= 10
        if eid == "TEMPLATE_EDGE":
            assert int((out.sig != 0).sum()) == 0

    # 4. Block 5 C++20 parity simulation end-to-end
    spec = SleeveSpec(
        cfg_id="ZT_DON", profile=prof, edge_id="A_CTA_DON55_B",
        exit_cfg=ExitConfig(trail_mode=3, be_trig_r=1.0, trail_atr_mult=2.5),
    )
    sim_res = pipe.run_sleeve(frames, m1, spec, int(m1["ts"][0]), int(m1["ts"][-1]) + 3600)
    assert "trades_log" in sim_res and sim_res["stopout"] == 0

    # 5. Block 6 V2.4c 3-Zone sizing & Soft Brake math
    cfg = AccountBrainConfig()
    q1, r1 = compute_three_zone_qty(15000.0, 950.0, 1320.0, 300.0, False, False, 100, cfg)
    assert q1 == 0 and r1 == "single_risk_cap"  # Zone 1 (> 6% of $15k = $900)
    q2, r2 = compute_three_zone_qty(15000.0, 500.0, 1320.0, 300.0, False, False, 100, cfg)
    assert q2 == 1 and r2 == ""  # Zone 2 (2.25%=$337.50 < $500 <= $900)
    q3, r3 = compute_three_zone_qty(15000.0, 100.0, 231.0, 120.0, False, False, 12, cfg)
    assert q3 == 3 and r3 == ""  # 337.5 / max(100, 90) = 3.375 -> floor(3.375 + 0.5) = 3
    q3_n, _ = compute_three_zone_qty(15000.0, 90.0, 231.0, 120.0, False, False, 12, cfg)
    assert q3_n == 4  # 337.5 / 90 = 3.75 -> floor(3.75 + 0.5) = 4
    q3_sb, _ = compute_three_zone_qty(15000.0, 90.0, 231.0, 120.0, False, True, 12, cfg)
    assert q3_sb == 2  # Soft brake halves 4 -> 2
    q3_pm, _ = compute_three_zone_qty(15000.0, 50.0, 2428.0, 50.0, False, False, 100, cfg)
    assert q3_pm == 1  # 25% pos margin cap: floor(3750/2428) = 1
    q3_mc, _ = compute_three_zone_qty(50000.0, 50.0, 231.0, 50.0, False, False, 12, cfg)
    assert q3_mc == 12  # Pure-micro ceiling enforced

    # 6. Block 6 portfolio simulation: clamp-to-fit, netting priority, Soft Brake trigger/reset
    profiles = {"TUA": get_profile("TUA"), "M6E": get_profile("M6E"), "ZME": get_profile("ZME")}
    t_base = 1704153600  # 2024-01-02 UTC
    syn_trades = [
        # Same timestamp on TUA: D_TOM_LS (priority 0) must beat A_CTA_DON55_B (priority 1)
        {"entry_ts": t_base, "exit_ts": t_base + 86400 * 3, "entry_px": 100.0, "exit_px": 100.1,
         "sl_init": 99.8, "pnl_af": 195.5, "dir": 1, "symbol": "TUA", "sub_edge": "A_CTA_DON55_B", "cfg_id": "ZT_DON", "is_dflat_cfg": 0},
        {"entry_ts": t_base, "exit_ts": t_base + 86400 * 3, "entry_px": 100.0, "exit_px": 100.2,
         "sl_init": 99.8, "pnl_af": 395.5, "dir": 1, "symbol": "TUA", "sub_edge": "D_TOM_LS", "cfg_id": "ZT_TOM", "is_dflat_cfg": 0},
        # Loss that scales to qty=3 -> -$1,500 (-9.5% DD) -> trips Soft Brake (-8%), not Emergency Kill (-25%)
        {"entry_ts": t_base + 86400 * 4, "exit_ts": t_base + 86400 * 5, "entry_px": 1.1000, "exit_px": 1.0960,
         "sl_init": 1.0920, "pnl_af": -500.0, "dir": 1, "symbol": "M6E", "sub_edge": "B_DKELT15_B", "cfg_id": "M6E_K", "is_dflat_cfg": 0},
        # Next trade enters while Soft Brake active (brake_on=True)
        {"entry_ts": t_base + 86400 * 6, "exit_ts": t_base + 86400 * 7, "entry_px": 300.0, "exit_px": 302.0,
         "sl_init": 298.0, "pnl_af": 195.5, "dir": 1, "symbol": "ZME", "sub_edge": "F3_CBOT_RTH_K10", "cfg_id": "ZME_F3", "is_dflat_cfg": 1},
    ]
    pr = PortfolioRunner().run(syn_trades, profiles, cfg, span_yrs=1.0, med_stop_map={("M6E", "M6E_K"): 150.0, ("ZME", "ZME_F3"): 200.0, ("TUA", "ZT_TOM"): 300.0})
    assert pr.trades == 3 and pr.skip_counts.get("per_sym", 0) == 1
    assert pr.accepted_trades[0]["sub_edge"] == "D_TOM_LS"
    assert pr.soft_brake_trips == 1
    assert pr.accepted_trades[2]["brake_on"] is True  # Fast lane NOT paused during Soft Brake!

    # 7. Swappability check: plug custom implementations of ALL 5 ABC blocks
    class AlwaysChopWeather(BaseWeather):
        def classify(self, df, profile):
            return WeatherFrame(
                state=np.full(len(df), int(WeatherState.CALM_BOX), dtype=np.int8),
                dir_bias=np.zeros(len(df), dtype=np.int8),
                hurricane=np.zeros(len(df), dtype=bool),
            )

    class SingleShotEdge(BaseEdge):
        name = "CUSTOM_EDGE"
        timeframe = "D1"
        weather_mode = WeatherMode.CHOP_ONLY
        def evaluate(self, frames, profile, weather):
            df = frames["D1"]
            sig = np.zeros(len(df), dtype=np.int8)
            sig[-2] = 1
            return EdgeOutput(self.name, self.timeframe, self.weather_mode, df, sig, np.full(len(df), 0.5))

    class ForceShortTrigger(BaseTrigger):
        def apply(self, edge_out, profile, weather, cfg):
            return EdgeOutput(edge_out.name, edge_out.timeframe, edge_out.weather_mode, edge_out.df, -edge_out.sig, edge_out.sl_dist)

    class DummyExit(BaseExitEngine):
        def simulate(self, triggered, m1, profile, exit_cfg, start_ts, end_ts, start_bal=15000.0, return_trades=True):
            return {"custom_dir": int(triggered.sig[-2]), "trades_log": []}

    class DummyBrain(BaseAccountBrain):
        def simulate_portfolio(self, trades, profiles, cfg, span_yrs, med_stop_map=None):
            return PortfolioResult(cfg.start_bal, cfg.start_bal, 0.0, 0.0, 0.0, 0, 0, 0.0, 0.0, cfg.start_bal, 0, 0, 0, 0, 0, {}, [])

    swap_pipe = SixBlockPipeline(weather=AlwaysChopWeather(), trigger=ForceShortTrigger(), exit_engine=DummyExit())
    swap_res = swap_pipe.run_sleeve(frames, m1, SleeveSpec("SW", prof, "TEMPLATE_EDGE"), 0, 10**10, edge_override=SingleShotEdge())
    assert swap_res["custom_dir"] == -1
    assert PortfolioRunner(brain=DummyBrain()).run([], profiles, cfg, 1.0).trades == 0

    print("PYTHON_FRAMEWORK SELFTEST PASS (all 6 blocks + swappability + V2.4c AccountBrain verified)")


if __name__ == "__main__":
    main()
