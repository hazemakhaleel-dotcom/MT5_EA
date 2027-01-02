#!/usr/bin/env python3
"""Cross-language Python <-> MQL5 parity test for SHATrade 6-Block Architecture.

Compiles the real MQL5 headers (S6B.Indicators, S6B.Weather, S6B.Edge.Donchian,
S6B.Edge.RangeFade, S6B.Edge.CalendarTOM, RiskManagement SM_ThreeZone, StateManager
Soft Brake) against tests/mql5_shim.hpp, runs deterministic multi-regime bars through
BOTH Python (python_framework) and MQL5, and asserts exact 1:1 agreement!
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tests"))

from python_framework.blocks.block1_playground import get_profile
from python_framework.blocks.block2_weather import StandardWeather
from python_framework.blocks.block3_edges import DonchianBreakoutEdge, SidewaysKeltnerFadeEdge, TurnOfMonthEdge
from python_framework.blocks.block6_account_brain import compute_three_zone_qty
from python_framework.blocks.contracts import AccountBrainConfig, WeatherState
from python_framework.core.indicators import enrich_bar_frame
import run_e2e_backtest as test_runner


def build_parity_bars(n: int = 260) -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=n, freq="B", tz="UTC")
    rng = np.random.default_rng(7)
    base = np.empty(n, dtype=np.float64)
    val = 100.0
    for i in range(n):
        if i < 120:
            val += 0.12 + float(rng.normal(0.0, 0.25))
        elif i < 180:
            val += float(rng.normal(0.0, 0.35))
        elif i < 230:
            val += 0.30 + float(rng.normal(0.0, 0.20))
        else:
            val -= 0.25 + float(rng.normal(0.0, 0.25))
        base[i] = val
    o = base - 0.10
    c = base + 0.10
    h = np.maximum(o, c) + 0.45
    l = np.minimum(o, c) - 0.45
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    df = pd.DataFrame({
        "open_time": dates,
        "close_time": dates + pd.Timedelta(days=1),
        "open_ts": ((dates - epoch) // pd.Timedelta("1s")).astype(np.int64),
        "year": dates.year.astype(np.int32),
        "o": o, "h": h, "l": l, "c": c, "vol": np.full(n, 2000.0),
    })
    return enrich_bar_frame(df, is_d1=True)


def run_mql5_probe(df: pd.DataFrame, check_indices: list[int]) -> dict:
    shim = REPO_ROOT / "tests" / "mql5_shim.hpp"
    # Build minimal entry stub including real Bucket 1 MQL5 headers.
    seen = set()
    entry_code = "\n".join([
        test_runner.flatten_includes(REPO_ROOT / "SHATrade" / "Platform" / "MT5" / "AdapterMT5.mqh", seen),
        test_runner.flatten_includes(REPO_ROOT / "SHATrade" / "Core" / "State" / "StateManager.mqh", seen),
        test_runner.flatten_includes(REPO_ROOT / "SHATrade" / "Core" / "Risk" / "RiskManagement.mqh", seen),
        test_runner.flatten_includes(REPO_ROOT / "SHATrade" / "Strategies" / "SixBlock" / "SixBlockStrategy.mqh", seen),
    ])
    flat = test_runner.mql5_to_cpp(entry_code)

    bar_rows = ",\n".join(
        f"{{{int(df['open_ts'].iloc[i])}, {df['o'].iloc[i]:.8f}, {df['h'].iloc[i]:.8f}, {df['l'].iloc[i]:.8f}, {df['c'].iloc[i]:.8f}, 2000, 2000, 1}}"
        for i in range(len(df))
    )
    idx_list = ", ".join(str(i) for i in check_indices)
    harness = f"""
struct RawBar {{ datetime ts; double o,h,l,c; long tv,rv; int sp; }};
int main() {{
    PlatformMT5_Bind();
    static const RawBar raw[] = {{
{bar_rows}
    }};
    const int idxs[] = {{ {idx_list} }};
    const int n_chk = sizeof(idxs) / sizeof(idxs[0]);

    S6BProfile prof;
    prof.Reset();
    prof.tz_offset_min = 0;
    prof.anchor_sma_period = 50;
    prof.donchian_lookback = 55;
    prof.keltner_mult = 1.5;
    prof.sl_atr_mult = 2.0;

    CS6BWeatherDefault wblk;
    CS6BEdgeDonchian don;
    CS6BEdgeRangeFade fade;
    CS6BEdgeCalendarTOM tom;
    MarketSnapshot mkt; mkt.Reset(); mkt.data_valid = true;

    // 3-Zone sizing parity checks (M6E specs)
    SymbolMeta sm;
    sm.symbol = "M6E"; sm.digits = 5; sm.point = 0.00001; sm.tick_size = 0.0001;
    sm.tick_value = 1.25; sm.tick_value_loss = 1.25; sm.lot_step = 1.0; sm.min_lot = 1.0; sm.max_lot = 12.0; sm.trading_allowed = true;
    RiskContext rc; rc.equity = 15000.0; rc.margin_free = 15000.0; rc.risk_per_trade = 2.25;
    rc.min_rr = 0.0; rc.min_stop_pts = 0.0; rc.max_margin_usage_pct = 0.0; rc.require_integer_volume = true;
    rc.round_turn_cost_per_lot = 1.50; rc.sizing_mode = SM_ThreeZone; rc.max_single_trade_risk_pct = 6.0;
    rc.quiet_bar_risk_floor_usd = 90.0; rc.round_nearest_integer = true;
    double sls[] = {{1.0200, 1.0600, 1.0920, 1.0930}};
    int qout[4] = {{0,0,0,0}};
    for (int i = 0; i < 4; ++i) {{
        EntrySignal sig; sig.symbol = "M6E"; sig.side = ES_Long; sig.order_kind = OK_Market; sig.entry_price = 1.1000; sig.sl_price = sls[i];
        SizingDecision d = Risk_BuildOrderWithMeta(rc, sig, sm);
        qout[i] = d.ret.code == RC_OK ? (int)d.lots : 0;
    }}
    rc.soft_brake_active = true;
    EntrySignal sb_sig; sb_sig.symbol = "M6E"; sb_sig.side = ES_Long; sb_sig.order_kind = OK_Market; sb_sig.entry_price = 1.1000; sb_sig.sl_price = 1.0930;
    SizingDecision sb_d = Risk_BuildOrderWithMeta(rc, sb_sig, sm);

    // Soft brake state parity (run before JSON print so Kernel_Log never splits JSON)
    StateConfig sc; sc.max_daily_dd_pct = 0.0; sc.max_total_dd_pct = 25.0; sc.soft_brake_dd_pct = 8.0; sc.soft_brake_reset_pct = 4.0;
    State_Init(sc, 15000.0, 1704153600);
    State_UpdateAccount(13700.0, 1704153660);
    int b1 = State_IsSoftBrakeActive() ? 1 : 0;
    State_UpdateAccount(14100.0, 1704153720);
    int b2 = State_IsSoftBrakeActive() ? 1 : 0;
    State_UpdateAccount(14500.0, 1704153780);
    int b3 = State_IsSoftBrakeActive() ? 1 : 0;

    std::printf("{{\\"bars\\":[");
    for (int k = 0; k < n_chk; ++k) {{
        int t = idxs[k];
        int nb = t + 2; // bars[0]=synthetic live bar, bars[1]=chronological bar t
        MqlArray<Bar> bars;
        bars.resize(nb);
        bars[0].time = raw[t].ts + 86400;
        bars[0].open = raw[t].c; bars[0].high = raw[t].c; bars[0].low = raw[t].c; bars[0].close = raw[t].c;
        for (int j = 0; j <= t; ++j) {{
            int s = 1 + (t - j);
            bars[s].time = raw[j].ts;
            bars[s].open = raw[j].o; bars[s].high = raw[j].h;
            bars[s].low = raw[j].l; bars[s].close = raw[j].c;
            bars[s].volume = raw[j].rv; bars[s].spread = raw[j].sp;
        }}
        S6BWeatherInfo wi;
        wblk.EvaluateBars(bars, bars, prof, wi);
        S6BSetup sd, sf, st;
        don.EvaluateSetup("TUA", TF_D1, mkt, bars, prof, wi, sd);
        fade.EvaluateSetup("TUA", TF_D1, mkt, bars, prof, wi, sf);
        tom.EvaluateSetup("TUA", TF_D1, mkt, bars, prof, wi, st);
        int dir_don = sd.valid ? (sd.side == ES_Long ? 1 : -1) : 0;
        int dir_fade = sf.valid ? (sf.side == ES_Long ? 1 : -1) : 0;
        int dir_tom = st.valid ? (st.side == ES_Long ? 1 : -1) : 0;
        std::printf("%s{{\\"idx\\":%d,\\"w\\":%d,\\"h\\":%d,\\"don\\":%d,\\"fade\\":%d,\\"tom\\":%d}}",
                    k > 0 ? "," : "", t, (int)wi.state, wi.hurricane ? 1 : 0, dir_don, dir_fade, dir_tom);
    }}
    std::printf("],\\"qty\\":[%d,%d,%d,%d],\\"sb_qty\\":%d,\\"brake\\":[%d,%d,%d]}}\\n",
                qout[0], qout[1], qout[2], qout[3], sb_d.ret.code == RC_OK ? (int)sb_d.lots : 0, b1, b2, b3);
    std::fflush(stdout);
    PlatformMT5_Unbind();
    return 0;
}}
"""
    with tempfile.TemporaryDirectory(prefix="shatrade_parity_") as td:
        cpp_p = Path(td) / "parity.cpp"
        bin_p = Path(td) / "parity.bin"
        cpp_p.write_text(f'#include "{shim}"\n{flat}\n{harness}', encoding="utf-8")
        try:
            subprocess.run(
                ["g++", "-std=c++20", "-O1", "-Wall", "-Wextra",
                 "-Wno-unused-parameter", "-Wno-unused-function", "-Wno-format-security",
                 str(cpp_p), "-o", str(bin_p)],
                check=True, capture_output=True, text=True,
            )
        except subprocess.CalledProcessError as exc:
            print("g++ stdout:\n", exc.stdout, file=sys.stderr)
            print("g++ stderr:\n", exc.stderr, file=sys.stderr)
            raise
        run = subprocess.run([str(bin_p)], check=True, capture_output=True, text=True)
        lines = [ln.strip() for ln in run.stdout.splitlines() if ln.strip().startswith("{") and ln.strip().endswith("}")]
        if not lines:
            print("probe stdout:\n", run.stdout, file=sys.stderr)
            print("probe stderr:\n", run.stderr, file=sys.stderr)
            raise RuntimeError("No JSON line emitted by MQL5 parity probe")
        try:
            return json.loads(lines[-1])
        except json.JSONDecodeError:
            print("bad json line:", repr(lines[-1]), file=sys.stderr)
            print("full stdout:\n", run.stdout, file=sys.stderr)
            raise


def main() -> None:
    df = build_parity_bars(260)
    check_indices = list(range(80, len(df), 3))
    prof = get_profile("TUA", anchor_sma_col="sma50", anchor_prefix="")
    wf = StandardWeather().classify(df, prof)
    frames = {"D1": df}
    don_py = DonchianBreakoutEdge(don_lb=55, sl_m=2.0).evaluate(frames, prof, wf)
    fade_py = SidewaysKeltnerFadeEdge(kelt_m=1.5, sl_m=2.0).evaluate(frames, prof, wf)
    tom_py = TurnOfMonthEdge(l_rem=5, s_in=1, s_out=5, sl_m=2.0).evaluate(frames, prof, wf)

    mq = run_mql5_probe(df, check_indices)
    mismatches = 0
    for row in mq["bars"]:
        i = int(row["idx"])
        exp = (
            int(wf.state[i]),
            1 if bool(wf.hurricane[i]) else 0,
            int(don_py.sig[i]),
            int(fade_py.sig[i]),
            int(tom_py.sig[i]),
        )
        got = (row["w"], row["h"], row["don"], row["fade"], row["tom"])
        if exp != got:
            print(f"[PARITY MISMATCH] bar={i} py={exp} mql5={got}")
            mismatches += 1

    cfg = AccountBrainConfig()
    sl_dists = [0.0800, 0.0400, 0.0080, 0.0070]
    py_qty = [
        compute_three_zone_qty(15000.0, d / 0.0001 * 1.25 + 1.50, 231.0, 120.0, False, False, 12, cfg)[0]
        for d in sl_dists
    ]
    py_sb_qty = compute_three_zone_qty(15000.0, 0.0070 / 0.0001 * 1.25 + 1.50, 231.0, 120.0, False, True, 12, cfg)[0]
    assert mq["qty"] == py_qty, f"3-Zone qty mismatch: py={py_qty} mql5={mq['qty']}"
    assert mq["sb_qty"] == py_sb_qty, f"Soft Brake qty mismatch: py={py_sb_qty} mql5={mq['sb_qty']}"
    assert mq["brake"] == [1, 1, 0], f"Soft Brake hysteresis mismatch: {mq['brake']}"
    assert mismatches == 0, f"Found {mismatches} bar-level parity mismatches"
    print(f"PYTHON<->MQL5 PARITY PASS ({len(check_indices)} bars x 5 checks + 3-Zone sizing + Soft Brake hysteresis = 100% EXACT MATCH)")


if __name__ == "__main__":
    main()
