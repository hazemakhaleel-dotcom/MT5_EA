"""Reusable V2.4c validation harness for any 6-Block portfolio."""
from __future__ import annotations

import datetime as dt_mod
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd

from ..blocks.contracts import AccountBrainConfig, PortfolioResult, SymbolProfile
from ..core.data_loader import EPOCH_UTC
from ..pipeline import PortfolioRunner


def _ts_utc(y: int, m: int, d: int) -> int:
    return int((pd.Timestamp(dt_mod.datetime(y, m, d), tz="UTC") - EPOCH_UTC) // pd.Timedelta("1s"))


def compute_med_stop_map(trades: list[dict[str, Any]], end_ts: int | None = None, start_ts: int | None = None) -> dict[tuple[str, str], float]:
    """Compute fee-inclusive median stop dollar risk per (symbol, cfg_id) inside a window."""
    buckets: dict[tuple[str, str], list[float]] = {}
    for t in trades:
        ets = int(t["entry_ts"])
        if start_ts is not None and ets < start_ts:
            continue
        if end_ts is not None and ets >= end_ts:
            continue
        rk = abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"])
        if rk > 0 and np.isfinite(rk):
            key = (str(t["symbol"]), str(t.get("cfg_id", t.get("sub_edge", ""))))
            buckets.setdefault(key, []).append(rk)
    return {k: float(np.median(v)) for k, v in buckets.items() if v}


def run_fresh_year_mc(
    yearly_trades: dict[int, list[dict[str, Any]]],
    profiles: dict[str, SymbolProfile],
    cfg: AccountBrainConfig,
    years: list[int],
    n_trials: int = 1000,
    seed: int = 42,
    med_stop_map: dict[tuple[str, str], float] | None = None,
    runner: PortfolioRunner | None = None,
) -> dict[str, Any]:
    """Weekly block-bootstrap Fresh-Year Monte Carlo (1000 trials)."""
    pr = runner or PortfolioRunner()
    rng = np.random.default_rng(seed)
    weekly_pnl: list[np.ndarray] = []
    for y in years:
        y_res = pr.run(yearly_trades.get(y, []), profiles, cfg, span_yrs=1.0, med_stop_map=med_stop_map)
        weeks = np.zeros(52, dtype=np.float64)
        for tr in y_res.accepted_trades:
            dt = pd.Timestamp(int(tr["exit_ts"]), unit="s", tz="UTC")
            wk = min(51, max(0, int(dt.dayofyear - 1) // 7))
            weeks[wk] += float(tr["pnl_scaled"])
        weekly_pnl.append(weeks)

    if not weekly_pnl:
        return {"p_green": 0.0, "p_so": 0.0, "p50_ret_pct": 0.0, "n_trials": 0}
    mat = np.vstack(weekly_pnl)
    n_yrs = mat.shape[0]
    green = 0
    so = 0
    rets = np.empty(n_trials, dtype=np.float64)
    for i in range(n_trials):
        eq = float(cfg.start_bal)
        min_eq = eq
        for w in range(52):
            eq += float(mat[int(rng.integers(0, n_yrs)), w])
            if eq < min_eq:
                min_eq = eq
        rets[i] = 100.0 * (eq - cfg.start_bal) / cfg.start_bal
        if eq > cfg.start_bal:
            green += 1
        if min_eq <= 0.0:
            so += 1
    return {
        "n_trials": int(n_trials),
        "p_green": round(100.0 * green / n_trials, 2),
        "p_so": round(100.0 * so / n_trials, 2),
        "p50_ret_pct": round(float(np.median(rets)), 2),
        "p05_ret_pct": round(float(np.percentile(rets, 5)), 2),
    }


def run_validation_suite(
    trades_by_slip: dict[int, list[dict[str, Any]]],
    profiles: dict[str, SymbolProfile],
    base_cfg: AccountBrainConfig,
    h2_start_ts: int | None = None,
    runner: PortfolioRunner | None = None,
) -> dict[str, Any]:
    """Run core V2.4c checks (0t-3t ladder, 6 staggered starts, crisis stress, fresh-year, MC)."""
    pr = runner or PortfolioRunner()
    h2_cut = h2_start_ts if h2_start_ts is not None else _ts_utc(2022, 1, 1)
    t2 = trades_by_slip[2]
    med_h1 = compute_med_stop_map(t2, end_ts=h2_cut)

    full_end = max((int(t["exit_ts"]) for t in t2), default=_ts_utc(2026, 12, 31))
    full_start = _ts_utc(2017, 1, 1)
    span_full = max(0.5, (full_end - full_start) / (365.25 * 86400.0))

    slip_rows: list[dict[str, Any]] = []
    for slip, tlist in sorted(trades_by_slip.items()):
        sub = [t for t in tlist if int(t["entry_ts"]) >= full_start]
        r = pr.run(sub, profiles, base_cfg, span_yrs=span_full, med_stop_map=med_h1)
        slip_rows.append({"slip_ticks": slip, "trades": r.trades, "net_pnl": round(r.net_pnl, 2), "pf": round(r.pf, 3), "cagr_pct": round(r.cagr_pct, 2), "max_dd_pct": round(r.max_dd_pct, 2), "stopout": r.stopout})

    stagger_dates = [(2016, 8, 1), (2016, 11, 1), (2017, 1, 1), (2017, 4, 1), (2017, 7, 1), (2017, 10, 1)]
    stagger_rows: list[dict[str, Any]] = []
    for y, m, d in stagger_dates:
        s_ts = _ts_utc(y, m, d)
        sub = [t for t in t2 if int(t["entry_ts"]) >= s_ts]
        syrs = max(0.5, (full_end - s_ts) / (365.25 * 86400.0))
        r = pr.run(sub, profiles, base_cfg, span_yrs=syrs, med_stop_map=med_h1)
        stagger_rows.append({"start": f"{y:04d}-{m:02d}-{d:02d}", "cagr_pct": round(r.cagr_pct, 2), "max_dd_pct": round(r.max_dd_pct, 2), "stopout": r.stopout})

    crisis_cond_cfg = replace(base_cfg, crisis_mode="cond_highvol")
    crisis_cond_res: PortfolioResult = pr.run([t for t in t2 if int(t["entry_ts"]) >= full_start], profiles, crisis_cond_cfg, span_yrs=span_full, med_stop_map=med_h1)
    crisis_cfg = replace(base_cfg, crisis_mode="full_10y")
    crisis_res: PortfolioResult = pr.run([t for t in t2 if int(t["entry_ts"]) >= full_start], profiles, crisis_cfg, span_yrs=span_full, med_stop_map=med_h1)

    years = sorted({int(pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year) for t in t2 if int(pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year) >= 2017})
    yearly_trades = {y: [t for t in t2 if int(pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year) == y] for y in years}
    fy_rows = []
    for y in years:
        ry = pr.run(yearly_trades[y], profiles, base_cfg, span_yrs=1.0, med_stop_map=med_h1)
        fy_rows.append({"year": y, "net_pnl": round(ry.net_pnl, 2), "ret_pct": round(100.0 * ry.net_pnl / base_cfg.start_bal, 2), "green": ry.net_pnl > 0, "stopout": ry.stopout})

    mc_full = run_fresh_year_mc(yearly_trades, profiles, base_cfg, years, med_stop_map=med_h1, runner=pr)
    return {
        "slippage_ladder": slip_rows,
        "staggered": stagger_rows,
        "crisis_cond_highvol": {"net_pnl": round(crisis_cond_res.net_pnl, 2), "max_dd_pct": round(crisis_cond_res.max_dd_pct, 2), "peak_margin_pct": round(crisis_cond_res.peak_margin_pct, 2), "stopout": crisis_cond_res.stopout},
        "crisis_full_10y": {"net_pnl": round(crisis_res.net_pnl, 2), "max_dd_pct": round(crisis_res.max_dd_pct, 2), "peak_margin_pct": round(crisis_res.peak_margin_pct, 2), "stopout": crisis_res.stopout},
        "fresh_year": fy_rows,
        "mc_full": mc_full,
        "med_h1_stop_usd": med_h1,
    }
