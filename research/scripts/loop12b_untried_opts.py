#!/usr/bin/env python3
"""Phase 12B: Test all 7 Untried Optimization Ideas on Default REAL6 Universe.

Default REAL6 (physically deliverable, live AMP Overnight Maintenance Margins, 5x = $115,080):
  MGC (div=10, ovn=$2,428, $1.50), SIL (div=5, ovn=$4,271, $1.50),
  CLE (div=1,  ovn=$8,140, $4.50), NGE (div=1, ovn=$4,437, $4.50),
  ZSE (div=1,  ovn=$2,530, $4.50), ZCE (div=1, ovn=$1,210, $4.50).

7 Ideas Tested (strict zero look-ahead; Continuous + 10 Fresh-Deposit Years 2017-2026):
  1. Volatility-targeted dynamic contract sizing (MGC 1..10, SIL 1..5, full 1..3)
  2. Portfolio heat, per-symbol/sector overlap caps & equity-curve DD brake
  3. Partial profit-taking (50% @ +R) + early stagnation exit (50% hold time)
  4. Blow-off volatility regime gate (causal D1 ATR ratio/percentile & Choppiness 14)
  5. Sector-specific sessions (Chicago Grains pit, EIA Wed/Thu skip), Friday 20:45 flatten, NFP blackout
  6. Limit-order pullback entries on mean-reversion sleeves (W3a_NC, W3a_C25, S3_NC)
  7. Execution stress & robustness (1/2/3-tick stop slippage, real roll-week exclusion,
     ex-2026 9-yr report, 1,000-trial weekly block-bootstrap Monte Carlo)

Outputs:
  research/results/loop12b_untried_opts_summary.csv
  research/results/loop12b_montecarlo.csv
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch")
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop7a_sleeve_opt as l7a
import loop10_fresh_year_and_portfolio as l10
import loop11c_combined_upgrade as l11c

REAL6 = mp.DEFAULT_UNIVERSE
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"
DEP_R6 = mp.real6_deposit(REAL6)
TOTAL_OVN_MG = sum(mp.REAL6_SPECS[s][2] for s in REAL6)

SECTOR_MAP = {
    "GCE": "Metals", "SIE": "Metals",
    "CLE": "Energy", "NGE": "Energy",
    "ZSE": "Grains", "ZCE": "Grains",
}
DEFAULT_MAX_QTY = {"GCE": 10, "SIE": 5, "CLE": 3, "NGE": 3, "ZSE": 3, "ZCE": 3}
CORE_STRATS = {"S1_P11", "S1_L", "S1_B", "S2_TRL", "S3_NC", "N1_P11", "N3_P11"}


def sim_portfolio_v2(
    trades: list[dict],
    m1_map: dict,
    start_bal: float,
    span_yrs: float,
    target_risk_pct: float = 0.0,
    max_qty_map: dict | None = None,
    skip_if_over_risk_pct: float = 0.0,
    max_margin_pct: float = 0.0,
    max_per_sym: int = 0,
    max_sector_map: dict | None = None,
    max_total_open: int = 0,
    max_open_risk_pct: float = 0.0,
    dd_brake_pct: float = 0.0,
    dd_resume_pct: float = 0.0,
    brake_mode: str = "pause_addons",
    return_accepted: bool = False,
) -> dict:
    """Chronological causal portfolio filter + dynamic sizing feeding exact M1-bucketed MTM."""
    if not trades:
        r = l10.sim_shared_portfolio([], m1_map, start_bal, span_yrs)
        r["skipped"] = 0
        r["avg_qty"] = 0.0
        if return_accepted:
            r["accepted"] = []
        return r

    no_v2 = (
        target_risk_pct <= 0.0 and max_margin_pct <= 0.0 and max_per_sym <= 0
        and not max_sector_map and max_total_open <= 0 and max_open_risk_pct <= 0.0
        and dd_brake_pct <= 0.0
    )
    if no_v2:
        r = l10.sim_shared_portfolio(trades, m1_map, start_bal, span_yrs)
        r["skipped"] = 0
        r["avg_qty"] = 1.0
        if return_accepted:
            r["accepted"] = list(trades)
        return r

    mq_map = max_qty_map if max_qty_map is not None else DEFAULT_MAX_QTY
    ordered = sorted(trades, key=lambda t: (t["entry_ts"], t["exit_ts"], t["strat"], t["symbol"]))

    active: list[dict] = []
    accepted: list[dict] = []
    realized_eq = float(start_bal)
    peak_eq = float(start_bal)
    brake_on = False
    skipped = 0
    qty_sum = 0

    for t in ordered:
        ets = t["entry_ts"]
        # Settle strictly closed prior trades first (causal)
        still = []
        for a in active:
            if a["exit_ts"] <= ets:
                realized_eq += a["pnl_scaled"]
                if realized_eq > peak_eq:
                    peak_eq = realized_eq
            else:
                still.append(a)
        active = still

        cur_dd_pct = 100.0 * (peak_eq - realized_eq) / peak_eq if peak_eq > 0 else 0.0
        if dd_brake_pct > 0.0:
            if not brake_on and cur_dd_pct >= dd_brake_pct:
                brake_on = True
            elif brake_on and cur_dd_pct <= dd_resume_pct:
                brake_on = False

        if brake_on and brake_mode == "pause_addons" and t["strat"] not in CORE_STRATS:
            skipped += 1
            continue
        if brake_on and brake_mode == "skip_all":
            skipped += 1
            continue

        sym = t["symbol"]
        sec = SECTOR_MAP[sym]
        if max_total_open > 0 and len(active) >= max_total_open:
            skipped += 1
            continue
        if max_per_sym > 0 and sum(1 for a in active if a["symbol"] == sym) >= max_per_sym:
            skipped += 1
            continue
        if max_sector_map and sec in max_sector_map:
            if sum(1 for a in active if a["sector"] == sec) >= max_sector_map[sec]:
                skipped += 1
                continue

        risk_1 = abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"] + t["rt_fee"]
        mg_1 = t["margin_eff"]
        used_mg = sum(a["mg_scaled"] for a in active)
        open_risk = sum(a["risk_scaled"] for a in active)

        if target_risk_pct > 0.0:
            eff_rp = target_risk_pct * (0.5 if (brake_on and brake_mode == "half_qty") else 1.0)
            budget = realized_eq * (eff_rp / 100.0)
            raw_q = int(np.floor(budget / max(risk_1, 1e-9)))
            if raw_q < 1:
                if skip_if_over_risk_pct > 0.0 and risk_1 > realized_eq * (skip_if_over_risk_pct / 100.0):
                    skipped += 1
                    continue
                qty = 1
            else:
                qty = min(mq_map.get(sym, 1), raw_q)
        else:
            qty = 1

        if max_margin_pct > 0.0 and mg_1 > 0.0:
            max_q_mg = int(np.floor(max(0.0, realized_eq * (max_margin_pct / 100.0) - used_mg) / mg_1))
            qty = min(qty, max_q_mg)
            if qty < 1:
                skipped += 1
                continue

        if max_open_risk_pct > 0.0 and risk_1 > 0.0:
            max_q_rk = int(np.floor(max(0.0, realized_eq * (max_open_risk_pct / 100.0) - open_risk) / risk_1))
            qty = min(qty, max_q_rk)
            if qty < 1:
                skipped += 1
                continue

        tc = dict(t)
        tc["pnl_af"] = t["pnl_af"] * qty
        tc["rt_fee"] = t["rt_fee"] * qty
        tc["dpp_eff"] = t["dpp_eff"] * qty
        tc["margin_eff"] = t["margin_eff"] * qty
        accepted.append(tc)
        active.append({
            "exit_ts": t["exit_ts"], "symbol": sym, "sector": sec,
            "pnl_scaled": tc["pnl_af"], "mg_scaled": tc["margin_eff"], "risk_scaled": risk_1 * qty,
        })
        qty_sum += qty

    r = l10.sim_shared_portfolio(accepted, m1_map, start_bal, span_yrs)
    r["skipped"] = skipped
    r["avg_qty"] = (qty_sum / len(accepted)) if accepted else 0.0
    if return_accepted:
        r["accepted"] = accepted
    return r


def eval_v2(
    idea: str, label: str, c_logs: list[dict], y_logs: dict[int, list[dict]],
    m1_map: dict, dep: float = DEP_R6, **v2_kw,
) -> dict:
    cp = sim_portfolio_v2(c_logs, m1_map, dep, 9.98, **v2_kw)
    yn, yg, yddu, yddp, ylbl = [], [], [], [], []
    grn = srv = so_cnt = skips = 0
    qty_w = []
    for y in YEARS:
        yp = sim_portfolio_v2(y_logs[y], m1_map, dep, 1.0, **v2_kw)
        yn.append(yp["net_af"])
        yg.append(yp["total_gain_pct"])
        yddu.append(yp["max_dd_usd"])
        yddp.append(yp["max_dd_pct"])
        ylbl.append(y)
        skips += yp["skipped"]
        if yp["trades"] > 0:
            qty_w.append(yp["avg_qty"])
        if yp["net_af"] > 0:
            grn += 1
        if yp["surv"]:
            srv += 1
        so_cnt += yp["stopout"]
    bi, wi = int(np.argmax(yg)), int(np.argmin(yg))
    du, dp = int(np.argmax(yddu)), int(np.argmax(yddp))
    fy_tot = 100.0 * sum(yn) / dep
    ex26_tot = 100.0 * sum(yn[:-1]) / dep
    return {
        "idea": idea, "variant": label, "dep": dep,
        "tr": cp["trades"], "skipped": skips, "avg_qty": float(np.mean(qty_w)) if qty_w else 0.0,
        "pf_h1": cp["pf_h1"], "pf_h2": cp["pf_h2"], "pf_22_25": cp["pf_22_25"], "pf_full": cp["pf"],
        "c_gain": cp["total_gain_pct"], "c_avg": cp["avg_yr_pct"], "c_ddu": cp["max_dd_usd"], "c_ddp": cp["max_dd_pct"],
        "fy_gain": fy_tot, "fy_avg": fy_tot / 9.98, "ex26_fy_gain": ex26_tot, "ex26_fy_avg": ex26_tot / 9.0,
        "fy_bst": yg[bi], "fy_bst_yr": ylbl[bi], "fy_wst": yg[wi], "fy_wst_yr": ylbl[wi],
        "fy_ddu": yddu[du], "fy_ddu_yr": ylbl[du], "fy_ddp": yddp[dp], "fy_ddp_yr": ylbl[dp],
        "grn": grn, "srv": srv, "so": so_cnt,
        "ret_dd": (fy_tot / 9.98) / max(yddp[dp], 0.1),
    }


def _print_row(r: dict):
    pfs = f"{r['pf_full']:.2f}({r['pf_h1']:.2f}/{r['pf_h2']:.2f}/{r['pf_22_25']:.2f})"
    bw = f"{r['fy_bst']:+.0f}/{r['fy_wst']:+.0f}%"
    print(
        f"  {r['variant']:<34} tr={int(r['tr']):>4} q={r['avg_qty']:3.1f} | {pfs:<18} | "
        f"C={r['c_gain']:+6.1f}% DD={r['c_ddp']:4.1f}% | FY={r['fy_gain']:+6.1f}%({r['fy_avg']:+5.1f}%/y) "
        f"ex26={r['ex26_fy_gain']:+6.1f}% {bw:>11} FYDD=${r['fy_ddu']:>7,.0f}/{r['fy_ddp']:4.1f}% G/S={int(r['grn']):>2}/{int(r['srv']):<2} SO={int(r['so'])}"
    )


def build_d1_regime_cols(F: dict):
    """Attach strictly causal D1 atr_r50, atr_pct252, and chop14 to d1 and via h_close_time to intraday."""
    for s in REAL6:
        df = F["d1"][s]
        h = pd.Series(df["h"].to_numpy(dtype=np.float64))
        l = pd.Series(df["l"].to_numpy(dtype=np.float64))
        c = pd.Series(df["c"].to_numpy(dtype=np.float64))
        atr = pd.Series(df["atr"].to_numpy(dtype=np.float64))
        df["atr_r50"] = (atr / atr.rolling(50, min_periods=50).mean()).to_numpy()
        df["atr_pct252"] = atr.rolling(252, min_periods=120).rank(pct=True).to_numpy()
        tr1 = pd.concat([(h - l), (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
        rng14 = h.rolling(14, min_periods=14).max() - l.rolling(14, min_periods=14).min()
        df["chop14"] = (100.0 * np.log10(tr1.rolling(14, min_periods=14).sum() / np.maximum(rng14, 1e-12)) / np.log10(14.0)).to_numpy()


def load_roll_ts(sym: str) -> np.ndarray:
    p = mp.DATA_BASE / sym / "roll_schedule.csv"
    df = pd.read_csv(p)
    ts = pd.to_datetime(df["roll_time"], utc=True).astype("datetime64[s, UTC]").astype("int64").to_numpy(dtype=np.int64)
    assert len(ts) > 0 and ts.min() > 1_400_000_000 and ts.max() < 2_000_000_000, f"Bad roll_ts for {sym}: {ts[:3]}"
    return ts


def build_d1_gate_mask(tf_df: pd.DataFrame, d1_df: pd.DataFrame, mode: str) -> np.ndarray:
    """Strictly causal boolean mask aligned to tf_df."""
    if len(tf_df) == len(d1_df) and "h_close_time" not in tf_df.columns:
        r50 = d1_df["atr_r50"].to_numpy()
        pct = d1_df["atr_pct252"].to_numpy()
        chp = d1_df["chop14"].to_numpy()
    elif "h_close_time" in tf_df.columns:
        dsub = d1_df[["close_time", "atr_r50", "atr_pct252", "chop14"]].rename(columns={"close_time": "h_close_time"})
        mg = tf_df[["h_close_time"]].merge(dsub, on="h_close_time", how="left")
        r50 = mg["atr_r50"].to_numpy()
        pct = mg["atr_pct252"].to_numpy()
        chp = mg["chop14"].to_numpy()
    else:
        # H4 frames (e.g. h4_lr3 for S2_TRL / N1_P11): strictly causal D1 close_time <= H4 open_time
        dsub = d1_df[["close_time", "atr_r50", "atr_pct252", "chop14"]].sort_values("close_time")
        tf_ord = tf_df[["open_time"]].reset_index().rename(columns={"index": "_orig_idx"}).sort_values("open_time")
        mg = pd.merge_asof(tf_ord, dsub, left_on="open_time", right_on="close_time", direction="backward")
        mg = mg.sort_values("_orig_idx")
        r50 = mg["atr_r50"].to_numpy()
        pct = mg["atr_pct252"].to_numpy()
        chp = mg["chop14"].to_numpy()
    if mode == "R50_150":
        return np.isfinite(r50) & (r50 <= 1.50)
    if mode == "R50_175":
        return np.isfinite(r50) & (r50 <= 1.75)
    if mode == "R50_200":
        return np.isfinite(r50) & (r50 <= 2.00)
    if mode == "PCT_90":
        return np.isfinite(pct) & (pct < 0.90)
    if mode == "PCT_95":
        return np.isfinite(pct) & (pct < 0.95)
    if mode == "CHOP_618":
        return np.isfinite(chp) & (chp < 61.8)
    raise ValueError(mode)


def run_r6_custom(preps: dict, m1_map: dict, sn: str, sym: str, start_ts: int, end_ts: int,
                  sig_override: np.ndarray | None = None, **extra) -> tuple[dict, list[dict]]:
    fam, sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, dmode, cap, rpct, use_rng05, _ = l11c.STRATS[sn]
    pd_s = preps[fam][sym]
    atr = pd_s["atr"]
    sig = pd_s["sig"] if sig_override is None else sig_override
    sl_arr = (0.5 * pd_s["sl_override"]) if use_rng05 else (sl_m * atr)
    kw = dict(
        hold_bars=hold_b, risk_pct=rpct, sl_cap_mode=cap,
        spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
        trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
        warmup_bars=pd_s["warm"], dir_mode=dmode,
        exit_sig_arr=pd_s.get("exit_sig"),
        start_ts=start_ts, end_ts=end_ts,
        return_trades=True,
    )
    kw.update(extra)
    r = mp.sim_default_real6(
        pd_s["tf_meta"], m1_map[sym], sym, sig, sl_arr,
        (tp_m * atr) if tp_m > 0 else None, **kw,
    )
    tl = r.pop("trades_log")
    live_sym, _, _, fee, _ = mp.REAL6_SPECS[sym]
    for t in tl:
        t["symbol"] = sym
        t["live_symbol"] = live_sym
        t["strat"] = sn
        t["margin_eff"] = r["margin_eff"]
        t["dpp_eff"] = r["dpp_eff"]
        t["rt_fee"] = kw.get("rt_fee", fee)
    return r, tl


def monte_carlo_weekly(trades: list[dict], start_bal: float, min_ts: int, max_ts: int, label: str, n_trials: int = 1000) -> dict:
    """1,000-trial seeded weekly block-bootstrap MC of 1-year fresh-deposit outcomes."""
    rng = np.random.default_rng(42)
    wk_start = (min_ts // (7 * 86400))
    wk_end = (max_ts // (7 * 86400))
    n_wks = wk_end - wk_start + 1
    wk_pnl = np.zeros(n_wks, dtype=np.float64)
    for t in trades:
        if min_ts <= t["exit_ts"] < max_ts:
            wi = int(t["exit_ts"] // (7 * 86400) - wk_start)
            if 0 <= wi < n_wks:
                wk_pnl[wi] += t["pnl_af"]
    idx = rng.integers(0, n_wks, size=(n_trials, 52))
    paths = wk_pnl[idx]
    ann_ret = 100.0 * paths.sum(axis=1) / start_bal
    eq_paths = start_bal + np.cumsum(paths, axis=1)
    eq_full = np.concatenate([np.full((n_trials, 1), start_bal), eq_paths], axis=1)
    peaks = np.maximum.accumulate(eq_full, axis=1)
    dds = 100.0 * (peaks - eq_full) / np.maximum(peaks, 1e-9)
    max_dd = dds.max(axis=1)
    min_eq = eq_full.min(axis=1)
    return {
        "label": label, "n_weeks": n_wks, "n_trials": n_trials,
        "p5_ret": float(np.percentile(ann_ret, 5)),
        "p50_ret": float(np.percentile(ann_ret, 50)),
        "p95_ret": float(np.percentile(ann_ret, 95)),
        "p95_dd": float(np.percentile(max_dd, 95)),
        "p99_dd": float(np.percentile(max_dd, 99)),
        "p_neg_yr": float(100.0 * np.mean(ann_ret < 0.0)),
        "p_stopout": float(100.0 * np.mean(min_eq < TOTAL_OVN_MG)),
    }


def main():
    t0 = time.time()
    print(f"Loading frames, D1 regime features, roll schedules & M1 caches for REAL6={REAL6} (dep=${DEP_R6:,.0f})...", flush=True)
    F = l7a.build_all_frames()
    build_d1_regime_cols(F)
    m1_map = {s: mp.load_m1(s) for s in REAL6}
    roll_map = {s: load_roll_ts(s) for s in REAL6}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = l11c.build_all_preps(F, gmeta)
    # Build matching TF DataFrame lookup so Idea #4/#5/#7B masks match tf_meta row-for-row
    dmaps_tmp = {s: __import__("loop1_pvt_discovery").load_daily_levels(s) for s in REAL6}
    import loop5_mtf_study as l5
    import sr_tl_lib as st
    h4_lr2 = {s: st.add_causal_trendlines(st.add_causal_sr_zones(l7a._add_extra_cols(l5.build_tf_frame(s, "H4", dmaps_tmp[s])), left=2, right=2), left=2, right=2) for s in REAL6}
    h4_h1_lr2 = {s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(F["h1"][s], h4_lr2[s]), h4_lr2[s]) for s in REAL6}
    fam_df_map = {
        "S1_P11": h4_h1_lr2,
        "S1_L":   F["h4_m30_lr3"],
        "S1_B":   F["h4_m30_lr3"],
        "S2_TRL": F["h4_lr3"],
        "S3_NC":  F["d1_h1"],
        "N1_P11": F["h4_lr3"],
        "N3_P11": F["d1_h1"],
        "W1_NY":  F["d1_h1"],
        "W3a_NC": F["d1"],
        "W3a_C25": F["d1"],
        "W4_NY":  F["d1_h1"],
        "W6_DON": F["d1"],
    }
    print(f"Ready in {time.time() - t0:.1f}s", flush=True)

    p5_list = ["S1_P11", "S2_TRL", "S3_NC", "N1_P11", "N3_P11"]
    p9_list = p5_list + ["W3a_NC", "W6_DON", "W4_NY", "W1_NY"]

    # Helper to gather full + yearly logs for a strategy list under optional per-(sn,sym) overrides
    def gather_logs(slist: list[str], extra_fn=None, sig_fn=None) -> tuple[list[dict], dict[int, list[dict]]]:
        c_logs: list[dict] = []
        y_logs: dict[int, list[dict]] = {y: [] for y in YEARS}
        for sn in slist:
            for s in l11c.STRATS[sn][11]:
                if s not in REAL6:
                    continue
                ex = extra_fn(sn, s) if extra_fn else {}
                sg = sig_fn(sn, s) if sig_fn else None
                _, cl = run_r6_custom(preps, m1_map, sn, s, FULL_START, FULL_END, sig_override=sg, **ex)
                c_logs.extend(cl)
                for y in YEARS:
                    _, yl = run_r6_custom(preps, m1_map, sn, s, *Y_BOUNDS[y], sig_override=sg, **ex)
                    y_logs[y].extend(yl)
        return c_logs, y_logs

    # Baseline trade logs (cached)
    c5, y5 = gather_logs(p5_list)
    c9, y9 = gather_logs(p9_list)

    # Exact parity check: sim_portfolio_v2 (disabled) == l10.sim_shared_portfolio
    ref_p9 = l10.sim_shared_portfolio(c9, m1_map, DEP_R6, 9.98)
    chk_p9 = sim_portfolio_v2(c9, m1_map, DEP_R6, 9.98)
    assert abs(ref_p9["net_af"] - chk_p9["net_af"]) < 1e-6 and abs(ref_p9["max_dd_pct"] - chk_p9["max_dd_pct"]) < 1e-6, "v2 parity fail!"
    print("PARITY CHECK OK: sim_portfolio_v2 matches l10.sim_shared_portfolio to <1e-6\n", flush=True)

    rows: list[dict] = []

    b5 = eval_v2("BASE", "R6_5STRAT_OPT_BASE", c5, y5, m1_map)
    b9 = eval_v2("BASE", "R6_9STRAT_ALL_BASE", c9, y9, m1_map)
    rows.extend([b5, b9])
    print("=== BASELINES (REAL6, $115,080 5x OVN) ===")
    _print_row(b5); _print_row(b9)

    # ── IDEA 1: Volatility-Targeted Dynamic Sizing ────────────────────────────
    print("\n=== IDEA 1: VOLATILITY-TARGETED DYNAMIC SIZING (MGC<=10, SIL<=5, FULL<=3, MG<=70%) ===")
    for lbl, cl, yl in [("5S", c5, y5), ("9S", c9, y9)]:
        for rp in (1.0, 1.5, 2.0, 2.5):
            r = eval_v2("IDEA1_VOL_SIZE", f"VOL_{lbl}_{rp:.1f}pct", cl, yl, m1_map,
                        target_risk_pct=rp, max_margin_pct=70.0)
            rows.append(r); _print_row(r)
        r_sk = eval_v2("IDEA1_VOL_SIZE", f"VOL_{lbl}_1.5pct_SKIP5", cl, yl, m1_map,
                       target_risk_pct=1.5, max_margin_pct=70.0, skip_if_over_risk_pct=5.0)
        rows.append(r_sk); _print_row(r_sk)

    # ── IDEA 2: Portfolio Heat, Overlap Caps & Equity-Curve Brake ─────────────
    print("\n=== IDEA 2: PORTFOLIO HEAT, OVERLAP CAPS & EQUITY-CURVE DD BRAKE ===")
    heat_cfgs = [
        ("9S_MAX1_PER_SYM",         dict(max_per_sym=1)),
        ("9S_MAX2_PER_SYM",         dict(max_per_sym=2)),
        ("9S_SEC2_TOT6",            dict(max_sector_map={"Metals": 2, "Energy": 2, "Grains": 2}, max_total_open=6)),
        ("9S_OPEN_RISK_8PCT",       dict(max_open_risk_pct=8.0)),
        ("9S_OPEN_RISK_12PCT",      dict(max_open_risk_pct=12.0)),
        ("9S_BRAKE8_PAUSE_ADDONS",  dict(dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="pause_addons")),
        ("9S_VOL15_BRAKE8_HALF",    dict(target_risk_pct=1.5, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")),
        ("5S_MAX2_PER_SYM",         dict(max_per_sym=2)),
    ]
    for hlbl, hkw in heat_cfgs:
        cl, yl = (c5, y5) if hlbl.startswith("5S") else (c9, y9)
        r = eval_v2("IDEA2_HEAT_CAP", hlbl, cl, yl, m1_map, **hkw)
        rows.append(r); _print_row(r)

    # ── IDEA 3: Partial Profit-Taking (50%) & Stagnation Exit ─────────────────
    print("\n=== IDEA 3A: PARTIAL PROFIT-TAKING (50% @ +R) ON R6_9STRAT_ALL ===")
    ptp_targets = {"S1_P11", "S2_TRL", "N3_P11", "W1_NY", "W6_DON", "N1_P11"}
    for pr, pbe in [(1.0, 1), (1.5, 0), (1.5, 1), (2.0, 1)]:
        cl, yl = gather_logs(p9_list, extra_fn=lambda sn, s, pr=pr, pbe=pbe: (
            dict(partial_tp_r=pr, partial_frac=0.5, partial_be=pbe) if sn in ptp_targets else {}
        ))
        r = eval_v2("IDEA3A_PARTIAL_TP", f"9S_PTP50_{pr:.1f}R_BE{pbe}", cl, yl, m1_map)
        rows.append(r); _print_row(r)

    print("\n=== IDEA 3B: EARLY STAGNATION EXIT (50% HOLD TIME) ON R6_9STRAT_ALL ===")
    stg_map = {"N3_P11": 6, "W1_NY": 4, "W4_NY": 4, "S1_P11": 24, "S2_TRL": 6}
    for mr in (0.0, 0.25):
        cl, yl = gather_logs(p9_list, extra_fn=lambda sn, s, mr=mr: (
            dict(stagn_bars=stg_map[sn], stagn_min_r=mr) if sn in stg_map else {}
        ))
        r = eval_v2("IDEA3B_STAGN", f"9S_STAGN50_MINR{int(mr*100)}", cl, yl, m1_map)
        rows.append(r); _print_row(r)

    # ── IDEA 4: Blow-Off Volatility Regime Gate (Causal D1 ATR / Chop) ────────
    print("\n=== IDEA 4: BLOW-OFF VOLATILITY REGIME GATE (DIP BUYERS + ALL 9) ===")
    for mode in ("R50_150", "R50_175", "R50_200", "PCT_90", "PCT_95", "CHOP_618"):
        # Dip-buyers only (W3a_NC + S3_NC) inside 9S
        def _sig_dip(sn, s, m=mode):
            if sn not in ("W3a_NC", "S3_NC"):
                return None
            fam = l11c.STRATS[sn][0]
            base_s = preps[fam][s]["sig"]
            g = build_d1_gate_mask(fam_df_map[sn][s], F["d1"][s], m)
            return np.where(g, base_s, 0).astype(np.int8)
        cl, yl = gather_logs(p9_list, sig_fn=_sig_dip)
        r = eval_v2("IDEA4_VOL_GATE", f"9S_DIP_{mode}", cl, yl, m1_map)
        rows.append(r); _print_row(r)

    for mode in ("R50_175", "PCT_95"):
        def _sig_all(sn, s, m=mode):
            fam = l11c.STRATS[sn][0]
            base_s = preps[fam][s]["sig"]
            g = build_d1_gate_mask(fam_df_map[sn][s], F["d1"][s], m)
            return np.where(g, base_s, 0).astype(np.int8)
        cl, yl = gather_logs(p9_list, sig_fn=_sig_all)
        r = eval_v2("IDEA4_VOL_GATE", f"9S_ALL_{mode}", cl, yl, m1_map)
        rows.append(r); _print_row(r)

    # ── IDEA 5: Sector Sessions, EIA Skip, Friday 20:45 Flatten, NFP Blackout ─
    print("\n=== IDEA 5: SECTOR SESSIONS, EIA SKIP, FRIDAY FLATTEN & NFP BLACKOUT ===")
    def _sig_sector_eia(sn, s):
        fam = l11c.STRATS[sn][0]
        df = fam_df_map[sn][s]
        base_s = preps[fam][s]["sig"]
        if "hhmm" not in df.columns:
            return None
        ot = pd.to_datetime(df["open_time"], utc=True)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        dow = ot.dt.dayofweek.to_numpy()
        keep = np.ones(len(base_s), dtype=bool)
        if s in ("ZSE", "ZCE") and sn in ("S1_P11", "S3_NC", "W4_NY"):
            keep &= (hhmm >= 1300) & (hhmm < 1800)
        if s == "CLE" and sn in ("S1_P11", "N3_P11", "W1_NY", "W4_NY"):
            keep &= ~((dow == 2) & (hhmm >= 1400) & (hhmm < 1600))
        if s == "NGE" and sn in ("S1_P11", "N3_P11", "W1_NY", "W4_NY"):
            keep &= ~((dow == 3) & (hhmm >= 1400) & (hhmm < 1600))
        return np.where(keep, base_s, 0).astype(np.int8)

    cl5a, yl5a = gather_logs(p9_list, sig_fn=_sig_sector_eia)
    r5a = eval_v2("IDEA5_SESS_MACRO", "9S_GRAINS_PIT_AND_EIA_SKIP", cl5a, yl5a, m1_map)
    rows.append(r5a); _print_row(r5a)

    fri_set = {"N3_P11", "W1_NY", "W4_NY", "S1_P11", "S2_TRL"}
    cl5b, yl5b = gather_logs(p9_list, extra_fn=lambda sn, s: dict(fri_flatten_hm=2045) if sn in fri_set else {})
    r5b = eval_v2("IDEA5_SESS_MACRO", "9S_FRI_FLATTEN_2045UTC", cl5b, yl5b, m1_map)
    rows.append(r5b); _print_row(r5b)

    def _sig_nfp(sn, s):
        if sn not in ("N3_P11", "W1_NY", "W4_NY"):
            return None
        fam = l11c.STRATS[sn][0]
        df = fam_df_map[sn][s]
        base_s = preps[fam][s]["sig"]
        ot = pd.to_datetime(df["open_time"], utc=True)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        nfp = (ot.dt.dayofweek.to_numpy() == 4) & (ot.dt.day.to_numpy() <= 7) & (hhmm >= 1200) & (hhmm < 1400)
        return np.where(~nfp, base_s, 0).astype(np.int8)

    cl5c, yl5c = gather_logs(p9_list, sig_fn=_sig_nfp)
    r5c = eval_v2("IDEA5_SESS_MACRO", "9S_NFP_1ST_FRI_SKIP", cl5c, yl5c, m1_map)
    rows.append(r5c); _print_row(r5c)

    # ── IDEA 6: Limit-Order Pullback Entries (W3a_NC, W3a_C25, S3_NC) ─────────
    print("\n=== IDEA 6: LIMIT-ORDER PULLBACK ENTRIES ON MEAN REVERSION (REAL6) ===")
    for sn in ("W3a_NC", "W3a_C25", "S3_NC"):
        syms = [s for s in l11c.STRATS[sn][11] if s in REAL6]
        dep_s = mp.real6_deposit(syms)
        cl0 = [t for s in syms for t in run_r6_custom(preps, m1_map, sn, s, FULL_START, FULL_END)[1]]
        yl0 = {y: [t for s in syms for t in run_r6_custom(preps, m1_map, sn, s, *Y_BOUNDS[y])[1]] for y in YEARS}
        rb = eval_v2("IDEA6_LIMIT_PB", f"{sn}_MARKET_BASE", cl0, yl0, m1_map, dep=dep_s)
        rows.append(rb); _print_row(rb)
        base_tr = rb["tr"]
        for frac, expm in [(0.10, 480), (0.15, 480), (0.25, 480), (0.25, 1440), (0.35, 1440)]:
            cl = [t for s in syms for t in run_r6_custom(preps, m1_map, sn, s, FULL_START, FULL_END,
                                                         limit_pb_sl_frac=frac, limit_exp_min=expm)[1]]
            yl = {y: [t for s in syms for t in run_r6_custom(preps, m1_map, sn, s, *Y_BOUNDS[y],
                                                             limit_pb_sl_frac=frac, limit_exp_min=expm)[1]] for y in YEARS}
            rl = eval_v2("IDEA6_LIMIT_PB", f"{sn}_LIM_{int(frac*100)}pct_{expm//60}h", cl, yl, m1_map, dep=dep_s)
            fill_pct = 100.0 * rl["tr"] / max(base_tr, 1)
            rows.append(rl)
            print(f"  {rl['variant']:<34} fill={fill_pct:4.0f}% tr={int(rl['tr']):>3} | PF={rl['pf_full']:.2f}({rl['pf_h1']:.2f}/{rl['pf_h2']:.2f}) | "
                  f"FY={rl['fy_gain']:+6.1f}%({rl['fy_avg']:+5.1f}%/y) DD=${rl['fy_ddu']:>6,.0f}/{rl['fy_ddp']:4.1f}% G/S={int(rl['grn'])}/{int(rl['srv'])}")

    # ── IDEA 7: Stop Slippage Stress, Roll-Week Exclusion & Ex-2026 ───────────
    print("\n=== IDEA 7A/7B: STOP SLIPPAGE STRESS (1/2/3t) & ROLL-WEEK EXCLUSION ===")
    for slp in (1.0, 2.0, 3.0):
        cl_s5, yl_s5 = gather_logs(p5_list, extra_fn=lambda sn, s, slp=slp: dict(slip_stop_ticks=slp))
        r5s = eval_v2("IDEA7A_SLIPPAGE", f"5S_SLIP_{int(slp)}T", cl_s5, yl_s5, m1_map)
        rows.append(r5s); _print_row(r5s)
        cl_s9, yl_s9 = gather_logs(p9_list, extra_fn=lambda sn, s, slp=slp: dict(slip_stop_ticks=slp))
        r9s = eval_v2("IDEA7A_SLIPPAGE", f"9S_SLIP_{int(slp)}T", cl_s9, yl_s9, m1_map)
        rows.append(r9s); _print_row(r9s)

    def _sig_roll_excl(sn, s):
        fam = l11c.STRATS[sn][0]
        base_s = preps[fam][s]["sig"]
        tf_ts = preps[fam][s]["tf_meta"]["ts"]
        rts = roll_map[s]
        keep = np.ones(len(base_s), dtype=bool)
        for rt in rts:
            keep &= ~((tf_ts >= rt - 48 * 3600) & (tf_ts <= rt + 24 * 3600))
        return np.where(keep, base_s, 0).astype(np.int8)

    cl_rx, yl_rx = gather_logs(p9_list, sig_fn=_sig_roll_excl)
    r_rx = eval_v2("IDEA7B_ROLL_EXCL", "9S_ROLL_EXCL_M48_P24H", cl_rx, yl_rx, m1_map)
    assert r_rx["tr"] < b9["tr"], f"Roll exclusion did not drop trades: {r_rx['tr']} vs {b9['tr']}"
    rows.append(r_rx); _print_row(r_rx)
    print(f"    (roll-week exclusion removed {int(b9['tr'] - r_rx['tr'])} trades)")

    # ── SYNTHESIS: Clean Combined Best-of-7 Candidates (vs 0t and 2t slippage) ─
    print("\n=== SYNTHESIS: CLEAN COMBINED REAL6 PORTFOLIOS (0t & 2t SLIPPAGE) ===")
    def _sig_synth(sn, s):
        sg = _sig_roll_excl(sn, s)
        if sn in ("W3a_NC", "S3_NC"):
            g = build_d1_gate_mask(fam_df_map[sn][s], F["d1"][s], "CHOP_618")
            sg = np.where(g, sg, 0).astype(np.int8)
        return sg

    cl_sy5, yl_sy5 = gather_logs(
        p5_list,
        extra_fn=lambda sn, s: dict(fri_flatten_hm=2045) if sn in fri_set else {},
        sig_fn=_sig_roll_excl,
    )
    cl_sy5_2t, yl_sy5_2t = gather_logs(
        p5_list,
        extra_fn=lambda sn, s: dict(fri_flatten_hm=2045, slip_stop_ticks=2.0) if sn in fri_set else dict(slip_stop_ticks=2.0),
        sig_fn=_sig_roll_excl,
    )
    cl_sy9, yl_sy9 = gather_logs(
        p9_list,
        extra_fn=lambda sn, s: dict(fri_flatten_hm=2045) if sn in fri_set else {},
        sig_fn=_sig_synth,
    )
    cl_sy9_2t, yl_sy9_2t = gather_logs(
        p9_list,
        extra_fn=lambda sn, s: dict(fri_flatten_hm=2045, slip_stop_ticks=2.0) if sn in fri_set else dict(slip_stop_ticks=2.0),
        sig_fn=_sig_synth,
    )
    vol15_brk8 = dict(target_risk_pct=1.5, max_margin_pct=70.0, dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty")
    vol15_or12 = dict(target_risk_pct=1.5, max_margin_pct=70.0, max_open_risk_pct=12.0, max_per_sym=2)
    synth_defs = [
        ("SYNTH_5S_CLEAN_1X",          cl_sy5,    yl_sy5,    dict()),
        ("SYNTH_5S_VOL15_BRK8",        cl_sy5,    yl_sy5,    vol15_brk8),
        ("SYNTH_5S_VOL15_BRK8_SLIP2T", cl_sy5_2t, yl_sy5_2t, vol15_brk8),
        ("SYNTH_9S_CLEAN_1X",          cl_sy9,    yl_sy9,    dict()),
        ("SYNTH_9S_VOL15_BRK8",        cl_sy9,    yl_sy9,    vol15_brk8),
        ("SYNTH_9S_VOL15_BRK8_SLIP2T", cl_sy9_2t, yl_sy9_2t, vol15_brk8),
        ("SYNTH_9S_VOL15_OR12",        cl_sy9,    yl_sy9,    vol15_or12),
        ("SYNTH_9S_VOL15_OR12_SLIP2T", cl_sy9_2t, yl_sy9_2t, vol15_or12),
    ]
    for slbl, cls, yls, skw in synth_defs:
        r = eval_v2("SYNTHESIS", slbl, cls, yls, m1_map, **skw)
        rows.append(r); _print_row(r)

    # ── IDEA 7D: 1,000-Trial Weekly Block-Bootstrap Monte Carlo (Fresh-Deposit) ─
    print("\n=== IDEA 7D: 1,000-TRIAL WEEKLY BLOCK-BOOTSTRAP MONTE CARLO (FRESH $115K, FULL & EX-2026) ===")
    mc_rows = []
    y26_ts = Y_BOUNDS[2026][0]
    mc_targets = [
        ("R6_5STRAT_OPT_BASE",          collect_fy_accepted(y5, m1_map, DEP_R6)),
        ("R6_9STRAT_ALL_BASE",          collect_fy_accepted(y9, m1_map, DEP_R6)),
        ("VOL_5S_1.5pct",               collect_fy_accepted(y5, m1_map, DEP_R6, target_risk_pct=1.5, max_margin_pct=70.0)),
        ("VOL_9S_1.5pct_BRK8",          collect_fy_accepted(y9, m1_map, DEP_R6, **vol15_brk8)),
        ("SYNTH_9S_VOL15_BRK8",         collect_fy_accepted(yl_sy9, m1_map, DEP_R6, **vol15_brk8)),
        ("SYNTH_9S_VOL15_BRK8_SLIP2T",  collect_fy_accepted(yl_sy9_2t, m1_map, DEP_R6, **vol15_brk8)),
    ]
    for mlbl, mtl in mc_targets:
        for win_lbl, tmin, tmax in [("2017-2026", FULL_START, FULL_END), ("ex26_17-25", FULL_START, y26_ts)]:
            mr = monte_carlo_weekly(mtl, DEP_R6, tmin, tmax, f"{mlbl}_{win_lbl}", 1000)
            mc_rows.append(mr)
            print(f"  {mr['label']:<38} wks={mr['n_weeks']:>3} | P5/P50/P95={mr['p5_ret']:+5.1f}/{mr['p50_ret']:+5.1f}/{mr['p95_ret']:+5.1f}% | "
                  f"P95/P99 DD={mr['p95_dd']:4.1f}/{mr['p99_dd']:4.1f}% | P(neg)={mr['p_neg_yr']:4.1f}% P(SO)={mr['p_stopout']:4.1f}%")

    # Save CSVs & mirror to scratch
    pd.DataFrame(rows).to_csv(RES_DIR / "loop12b_untried_opts_summary.csv", index=False)
    pd.DataFrame(mc_rows).to_csv(RES_DIR / "loop12b_montecarlo.csv", index=False)
    for fn in ["loop12b_untried_opts_summary.csv", "loop12b_montecarlo.csv"]:
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)
    shutil.copy2(Path(__file__), SCRATCH / Path(__file__).name)
    print(f"\nDONE loop12b in {time.time() - t0:.1f}s", flush=True)


def collect_fy_accepted(y_logs: dict[int, list[dict]], m1_map: dict, dep: float, **v2_kw) -> list[dict]:
    """Collect disjoint fresh-deposit yearly accepted trades sized for a fresh account."""
    out: list[dict] = []
    for y in YEARS:
        out.extend(sim_portfolio_v2(y_logs[y], m1_map, dep, 1.0, return_accepted=True, **v2_kw)["accepted"])
    return out


if __name__ == "__main__":
    main()
