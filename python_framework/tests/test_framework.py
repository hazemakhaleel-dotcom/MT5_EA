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

    # 8. PR #15 review regressions
    import os
    import tempfile
    from dataclasses import replace
    from python_framework.blocks.block4_trigger import StandardTrigger
    from python_framework.core.data_loader import load_m1, load_tf_frame

    # 8a. pos_margin_cap_pct=0.0 disables cap; invalid equity/risk rejected
    cfg_nopm = replace(cfg, pos_margin_cap_pct=0.0)
    q_nopm, _ = compute_three_zone_qty(15000.0, 50.0, 10000.0, 50.0, False, False, 100, cfg_nopm)
    assert q_nopm == 7, f"Expected 7 when pos_margin_cap_pct=0.0, got {q_nopm}"
    q_bad_eq, r_bad_eq = compute_three_zone_qty(0.0, 50.0, 231.0, 50.0, False, False, 12, cfg)
    q_bad_rk, r_bad_rk = compute_three_zone_qty(15000.0, -5.0, 231.0, 50.0, False, False, 12, cfg)
    assert q_bad_eq == 0 and r_bad_eq == "invalid_risk"
    assert q_bad_rk == 0 and r_bad_rk == "invalid_risk"

    # 8b. crisis_mode='cond_highvol' scales margin only on high_vol=True; invalid crisis_mode raises
    cfg_hv = replace(cfg, crisis_mode="cond_highvol", max_margin_pct=20.0)  # $3000 max margin
    hv_trades = [
        {"entry_ts": t_base, "exit_ts": t_base + 86400 * 3, "entry_px": 100.0, "exit_px": 100.1,
         "sl_init": 99.8, "pnl_af": 100.0, "dir": 1, "symbol": "TUA", "sub_edge": "A_CTA_DON55_B",
         "cfg_id": "ZT_DON", "is_dflat_cfg": 0, "high_vol": False},
        {"entry_ts": t_base + 86400 * 5, "exit_ts": t_base + 86400 * 8, "entry_px": 100.0, "exit_px": 100.1,
         "sl_init": 99.8, "pnl_af": 100.0, "dir": 1, "symbol": "TUA", "sub_edge": "A_CTA_DON55_B",
         "cfg_id": "ZT_DON", "is_dflat_cfg": 0, "high_vol": True},
    ]
    pr_hv = V24cAccountBrain().simulate_portfolio(hv_trades, profiles, cfg_hv, span_yrs=1.0)
    # Normal TUA ovn margin = $1320 (<= $3000); cond_highvol scales 1.25x = $1650 -> qty=1 still fits
    # Verify exact margin scaled only on trade 2!
    assert abs(pr_hv.accepted_trades[0]["mg_scaled"] - 1320.0) < 1e-6
    assert abs(pr_hv.accepted_trades[1]["mg_scaled"] - 1650.0) < 1e-6
    try:
        V24cAccountBrain().simulate_portfolio([], profiles, replace(cfg, crisis_mode="bogus"), span_yrs=1.0)
        raise AssertionError("Expected ValueError for invalid crisis_mode")
    except ValueError:
        pass

    # 8c. OrderKind.MARKET strips limit_pb_sl_frac / limit_exp_min
    trig_out = StandardTrigger().apply(
        EdgeOutput("E", "D1", WeatherMode.NONE, d1, np.zeros(len(d1), dtype=np.int8), np.full(len(d1), 1.0)),
        prof,
        w,
        TriggerConfig(order_kind=OrderKind.MARKET, limit_pb_sl_frac=0.5, limit_exp_min=60),
    )
    assert trig_out.metadata["limit_pb_sl_frac"] == 0.0 and trig_out.metadata["limit_exp_min"] == 0

    # 8d. load_m1 cache invalidation on modified source + load_tf_frame real_volume==0 fallback
    with tempfile.TemporaryDirectory(prefix="shat_dl_") as td:
        tmp_data = Path(td) / "data"
        sym_dir = tmp_data / "continuous_backadjusted" / "TESTSYM"
        sym_dir.mkdir(parents=True)
        m1_csv = sym_dir / "M1.csv"
        m1_csv.write_text("time,open,high,low,close,spread\n2024-01-02 00:00:00,10,11,9,10.5,1\n", encoding="utf-8")
        d1_csv = sym_dir / "D1.csv"
        d1_csv.write_text(
            "time,open,high,low,close,tick_volume,real_volume\n"
            "2024-01-02 00:00:00,10,11,9,10.5,42,0\n"
            "2024-01-03 00:00:00,10.5,11.5,9.5,11,50,123\n",
            encoding="utf-8",
        )
        old_cache = os.environ.get("SHATRADE_M1_CACHE")
        os.environ["SHATRADE_M1_CACHE"] = str(Path(td) / "cache")
        try:
            a1 = load_m1("TESTSYM", data_dir=tmp_data, use_cache=True)
            assert abs(float(a1["c"][0]) - 10.5) < 1e-9
            m1_csv.write_text("time,open,high,low,close,spread\n2024-01-02 00:00:00,10,11,9,12.25,1\n", encoding="utf-8")
            a2 = load_m1("TESTSYM", data_dir=tmp_data, use_cache=True)
            assert abs(float(a2["c"][0]) - 12.25) < 1e-9
            tf_df = load_tf_frame("TESTSYM", "D1", data_dir=tmp_data)
            assert abs(float(tf_df["vol"].iloc[0]) - 42.0) < 1e-9
            assert abs(float(tf_df["vol"].iloc[1]) - 123.0) < 1e-9
        finally:
            if old_cache is None:
                os.environ.pop("SHATRADE_M1_CACHE", None)
            else:
                os.environ["SHATRADE_M1_CACHE"] = old_cache

    print("PR15_REGRESSIONS PASS (pos_margin_cap=0, invalid_risk, cond_highvol, MARKET limit guard, cache & vol fallback)")

    # 9. PR #15 Pass-2 review regressions
    from python_framework.blocks.block3_edges.module_a_breakout import TrendlineBreakoutEdge
    from python_framework.blocks.block3_edges.module_b_snapback import KeltnerSnapbackEdge
    from python_framework.blocks.block3_edges.module_c_range_fade import SidewaysKeltnerFadeEdge
    from python_framework.blocks.block3_edges.module_d_calendar import TurnOfMonthEdge
    from python_framework.core.indicators import in_session_hm
    from python_framework.core.parity_sim import SimParams, run_m1_parity_sim

    # 9a. RangeFade emits exit_sig == 2 on exact c == sma5 (exits both long and short)
    rf_df = d1.copy()
    s5_val = float(rf_df["sma5"].iloc[-1])
    rf_df.loc[rf_df.index[-1], "c"] = s5_val
    rf_out = SidewaysKeltnerFadeEdge().evaluate({"D1": rf_df}, prof, w)
    assert int(rf_out.exit_sig[-1]) == 2, f"Expected exit_sig==2 on c==sma5, got {rf_out.exit_sig[-1]}"

    # 9b. TurnOfMonth emits exit_sig == 2 when long and short exits collide on same bar
    tom_df = d1.copy()
    tom_df.loc[tom_df.index[-1], "rem_wdays"] = 0
    tom_df.loc[tom_df.index[-1], "wday_in_m"] = 5
    tom_out = TurnOfMonthEdge(s_out=5).evaluate({"D1": tom_df}, prof, w)
    assert int(tom_out.exit_sig[-1]) == 2, f"Expected exit_sig==2 on TOM collision, got {tom_out.exit_sig[-1]}"

    # 9c. in_session_hm overnight wrap-around inside TrendlineBreakoutEdge & KeltnerSnapbackEdge
    hm_arr = np.array([1759, 1800, 2359, 0, 1359, 1400], dtype=np.int32)
    assert in_session_hm(hm_arr, 1800, 1400).tolist() == [False, True, True, True, True, False]
    assert in_session_hm(hm_arr, 100, 100).all()

    ov_df = d1.iloc[:4].copy().reset_index(drop=True)
    ov_df["ct_hhmm"] = np.array([2200, 900, 1500, 1800], dtype=np.int32)
    ov_df["vr"] = np.full(4, 2.0)
    ov_df["h4lr2_atr"] = np.full(4, 1.0)
    ov_df["h4lr2_sma200"] = np.full(4, 90.0)
    ov_df["h4lr2_c"] = np.full(4, 100.0)
    ov_df["h4lr2_tl_res_next"] = np.full(4, 99.0)
    ov_df["h4lr2_tl_sup_next"] = np.full(4, 80.0)
    ov_df["prev_c"] = np.full(4, 99.0)
    ov_df["c"] = np.full(4, 100.0)
    tl_ov = TrendlineBreakoutEdge(start_hm=1800, end_hm=1400).evaluate({"H1": ov_df}, prof, w)
    assert tl_ov.sig.tolist() == [1, 1, 0, 1], f"Unexpected TL overnight sigs: {tl_ov.sig.tolist()}"

    ov_df["d1_sma20"] = np.full(4, 100.0)
    ov_df["d1_atr"] = np.full(4, 1.0)
    ov_df["d1_c"] = np.full(4, 97.0)
    ov_df["prev_h"] = np.full(4, 99.0)
    ov_df["prev_l"] = np.full(4, 95.0)
    ov_df["clv"] = np.full(4, 0.5)
    ks_ov = KeltnerSnapbackEdge(start_hm=1800, end_hm=1400).evaluate({"H1": ov_df}, prof, w)
    assert ks_ov.sig.tolist() == [1, 1, 0, 1], f"Unexpected Keltner overnight sigs: {ks_ov.sig.tolist()}"

    # 9d. slow_stop_cap_pct=0.0 / fast_stop_cap_pct=0.0 disables stop cap (matches MQL5)
    cfg_nocap = replace(cfg, slow_stop_cap_pct=0.0, fast_stop_cap_pct=0.0)
    q_nc, r_nc = compute_three_zone_qty(15000.0, 2000.0, 1320.0, 300.0, False, False, 100, cfg_nocap)
    assert q_nc == 1 and r_nc == "", f"Expected qty=1 when slow_stop_cap_pct=0.0, got {q_nc}, {r_nc}"
    pr_nc = V24cAccountBrain().simulate_portfolio(
        [{"entry_ts": t_base, "exit_ts": t_base + 86400, "entry_px": 100.0, "exit_px": 100.1,
          "sl_init": 99.5, "pnl_af": 100.0, "dir": 1, "symbol": "TUA", "sub_edge": "A_CTA_DON55_B",
          "cfg_id": "ZT_DON", "is_dflat_cfg": 0}],
        profiles, cfg_nocap, span_yrs=1.0,
    )
    assert pr_nc.trades == 1, f"Expected trade accepted with slow_stop_cap_pct=0.0, got {pr_nc.skip_counts}"

    # 9e. enrich_bar_frame handles empty OHLCV DataFrame without ValueError
    empty_df = pd.DataFrame(columns=["open_time", "close_time", "open_ts", "year", "o", "h", "l", "c", "vol"])
    enriched_empty = enrich_bar_frame(empty_df, is_d1=True)
    assert len(enriched_empty) == 0 and "prev_c" in enriched_empty.columns and "chop14" in enriched_empty.columns

    # 9f. run_m1_parity_sim rejects mismatched lengths and does not mutate caller SimParams
    sp_base = SimParams(
        dpp=prof.dpp_eff, point=prof.point, tick_size=prof.tick_size, margin=prof.unit_margin_usd,
        start_bal=15000.0, rt_fee=prof.rt_fee_usd, risk_pct=5.0, cap_mode=0, hold_bars=0,
        warmup_bars=1, max_spread_ticks=10.0, record_trades=0, max_trades_out=0,
    )
    try:
        run_m1_parity_sim(
            d1["open_ts"].to_numpy(dtype=np.int64),
            d1["year"].to_numpy(dtype=np.int32),
            np.zeros(len(d1) - 1, dtype=np.int8),
            np.ones(len(d1), dtype=np.float64),
            m1, sp_base, return_trades=True,
        )
        raise AssertionError("Expected ValueError for mismatched TF lengths")
    except ValueError:
        pass
    try:
        bad_m1 = dict(m1)
        bad_m1["o"] = m1["o"][:-1]
        run_m1_parity_sim(
            d1["open_ts"].to_numpy(dtype=np.int64),
            d1["year"].to_numpy(dtype=np.int32),
            np.zeros(len(d1), dtype=np.int8),
            np.ones(len(d1), dtype=np.float64),
            bad_m1, sp_base, return_trades=True,
        )
        raise AssertionError("Expected ValueError for mismatched M1 lengths")
    except ValueError:
        pass
    run_m1_parity_sim(
        d1["open_ts"].to_numpy(dtype=np.int64),
        d1["year"].to_numpy(dtype=np.int32),
        np.zeros(len(d1), dtype=np.int8),
        np.ones(len(d1), dtype=np.float64),
        m1, sp_base, return_trades=True, max_trades_out=100,
    )
    assert sp_base.record_trades == 0 and sp_base.max_trades_out == 0, "SimParams mutated in place!"

    print("PR15_PASS2_REGRESSIONS PASS (exit_sig=2, overnight wrap, cap=0 disable, empty frame, parity_sim checks)")


if __name__ == "__main__":
    main()
