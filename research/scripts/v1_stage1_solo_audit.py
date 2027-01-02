#!/usr/bin/env python3
"""Stage 1: Isolated Single-Symbol Audit (Option 1 Fixed 1 Contract, Strictly H1 Selection).

Tests all 6 approved physical-delivery symbols (MGC, ZT, ZC, E7, M6B, ZS) across
the Section 9.3B candidate lanes, Modules A/B/C/D, and Market vs Timed Pullback
Limit toggles. All selections and Slow-vs-Fast lane assignments are strictly
causal on H1 (2016-2021) with zero H2 (2022-2026) peeking.

Outputs:
  research/results/v1_6block_stage1_matrix.csv
  research/results/v1_6block_stage1_lane_bakeoff.csv
  research/results/v1_6block_stage1_selected.csv
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import v1_6block_engine as eng

START_BAL = 15000.0


def build_candidate_specs(sym: str) -> list[dict[str, Any]]:
    """Build Section 9.3B candidate specs (locked defaults & spec toggles only)."""
    specs: list[dict[str, Any]] = []

    if sym == "GCE":
        # Slow: A, B, C  |  Fast: A, B
        specs.extend(_specs_a_slow())
        specs.extend(_specs_b_slow())
        specs.extend(_specs_c_slow())
        specs.extend(_specs_a_fast())
        specs.extend(_specs_b_fast())
    elif sym == "TUA":
        # Slow: D, C, B
        specs.extend(_specs_d_slow())
        specs.extend(_specs_c_slow())
        specs.extend(_specs_b_slow())
    elif sym == "ZCE":
        # Slow: C, A, B
        specs.extend(_specs_c_slow())
        specs.extend(_specs_a_slow())
        specs.extend(_specs_b_slow())
    elif sym == "EEU":
        # Slow: B, C  |  Fast: A, B
        specs.extend(_specs_b_slow())
        specs.extend(_specs_c_slow())
        specs.extend(_specs_a_fast())
        specs.extend(_specs_b_fast())
    elif sym == "M6B":
        # Slow: B, C  |  Fast: A, C
        specs.extend(_specs_b_slow())
        specs.extend(_specs_c_slow())
        specs.extend(_specs_a_fast())
        specs.extend(_specs_c_fast())
    elif sym == "ZSE":
        # Fast ONLY: A, B, C
        specs.extend(_specs_a_fast())
        specs.extend(_specs_b_fast())
        specs.extend(_specs_c_fast())
    return specs


def _specs_a_slow() -> list[dict[str, Any]]:
    out = []
    for setup in ("SR", "TL", "BOTH"):
        for sl_m in (1.25, 1.5):
            for trl_m in (1.25, 1.5):
                for fri in (False, True):
                    cid = f"A_SL_{setup}_SL{sl_m}_TR{trl_m}_F{int(fri)}"
                    out.append(dict(
                        cfg_id=cid, module="A", lane="Slow", setup=setup,
                        order="MKT", sl_m=sl_m, be_r=0.75, trl_m=trl_m,
                        hold_bars=12, fri_flat=fri,
                    ))
    return out


def _specs_a_fast() -> list[dict[str, Any]]:
    out = []
    for anc in ("D1_SMA50", "H4_SMA200"):
        for sl_kind, sl_m in (("ATR", 1.25), ("RNG", 0.50)):
            cid = f"A_FS_{anc}_{sl_kind}{sl_m}"
            out.append(dict(
                cfg_id=cid, module="A", lane="Fast", anchor=anc,
                order="MKT", sl_kind=sl_kind, sl_m=sl_m, be_r=0.75,
                trl_m=1.25, hold_bars=10, fri_flat=True,
            ))
    return out


def _specs_b_slow() -> list[dict[str, Any]]:
    out = []
    for setup in ("KELT", "IBS", "BOTH"):
        for order in ("MKT", "LIM4H", "LIM8H"):
            for sl_m in (1.25, 1.5):
                for tp_mode, tp_m in (("TP", 2.0), ("TP", 2.5), ("FP4", 0.0)):
                    for ec in (False, True):
                        tp_lbl = "FP4" if tp_mode == "FP4" else f"TP{tp_m}"
                        cid = f"B_SL_{setup}_{order}_SL{sl_m}_{tp_lbl}_EC{int(ec)}"
                        out.append(dict(
                            cfg_id=cid, module="B", lane="Slow", setup=setup,
                            order=order, sl_m=sl_m, tp_mode=tp_mode, tp_m=tp_m,
                            early_cut=ec, hold_bars=96, fri_flat=False,
                        ))
    return out


def _specs_b_fast() -> list[dict[str, Any]]:
    out = []
    for anc in ("D1_SMA50", "H4_SMA200"):
        for stretch in (1.5, 1.8):
            for order in ("MKT", "LIM4H"):
                for sl_m in (1.25, 1.5):
                    for tp_mode, tp_m in (("TP", 2.0), ("FP2", 0.0)):
                        for ec in (False, True):
                            tp_lbl = "FP2" if tp_mode == "FP2" else f"TP{tp_m}"
                            cid = f"B_FS_{anc}_K{stretch}_{order}_SL{sl_m}_{tp_lbl}_EC{int(ec)}"
                            out.append(dict(
                                cfg_id=cid, module="B", lane="Fast", anchor=anc,
                                stretch=stretch, order=order, sl_m=sl_m,
                                tp_mode=tp_mode, tp_m=tp_m, early_cut=ec,
                                hold_bars=8, fri_flat=True,
                            ))
    return out


def _specs_c_slow() -> list[dict[str, Any]]:
    out = []
    for tf_name, hb in (("D1", 8), ("H4", 48)):
        for entry in ("TURN", "BAND_TURN"):
            for order in ("MKT", "LIM4H", "LIM8H"):
                for sl_m in (1.5, 2.0):
                    for tp_mode in ("EMA20", "FP1", "TP1.5"):
                        cid = f"C_SL_{tf_name}_{entry}_{order}_SL{sl_m}_{tp_mode}"
                        out.append(dict(
                            cfg_id=cid, module="C", lane="Slow", tf=tf_name,
                            entry=entry, order=order, sl_m=sl_m, tp_mode=tp_mode,
                            hold_bars=hb, fri_flat=False,
                        ))
    return out


def _specs_c_fast() -> list[dict[str, Any]]:
    out = []
    for order in ("MKT", "LIM4H"):
        for tp_mode in ("EMA20", "FP2", "TP1.5"):
            cid = f"C_FS_{order}_{tp_mode}"
            out.append(dict(
                cfg_id=cid, module="C", lane="Fast", order=order,
                sl_m=1.5, tp_mode=tp_mode, hold_bars=8, fri_flat=True,
            ))
    return out


def _specs_d_slow() -> list[dict[str, Any]]:
    return [
        dict(cfg_id=f"D_SL_{setup}", module="D", lane="Slow", setup=setup, order="MKT", sl_m=2.0, hold_bars=7, fri_flat=False)
        for setup in ("LS", "L5", "S5")
    ]


def _tstat(vals: list[float]) -> float:
    if len(vals) < 3:
        return 0.0
    arr = np.asarray(vals, dtype=np.float64)
    sd = float(np.std(arr, ddof=1))
    if sd <= 1e-12:
        return 0.0
    return float(np.mean(arr) / (sd / np.sqrt(len(arr))))


def evaluate_one(built: dict[str, Any], m1: dict) -> dict[str, Any]:
    r0 = eng.run_module_sim(built, m1, eng.FULL_START, eng.FULL_END, START_BAL, 0.0, return_trades=True)
    r2 = eng.run_module_sim(built, m1, eng.FULL_START, eng.FULL_END, START_BAL, 2.0, return_trades=True)

    tl0 = r0["trades_log"]
    tl2 = r2["trades_log"]
    first_tr_ts = int(tl0[0]["entry_ts"]) if tl0 else 0
    dflat_pct = eng.calc_daily_flat_pct(tl0) if built["is_dflat_cfg"] else 0.0
    ovn_leaks = sum(1 for t in tl0 if not eng.is_trade_same_day_flat(t)) if built["is_dflat_cfg"] else 0

    h1_pnls_2t = [t["pnl_af"] for t in tl2 if t["entry_ts"] < eng.H2_START]
    h1_tstat_2t = _tstat(h1_pnls_2t)

    # Fresh-deposit calendar years 2016..2026 (0t & 2t)
    yr_net0: dict[int, float] = {}
    yr_net2: dict[int, float] = {}
    yr_tr0: dict[int, int] = {}
    so_h1 = 0
    so_h2 = 0
    for y in eng.YEARS_ALL:
        a, b = eng.Y_BOUNDS[y]
        ry0 = eng.run_module_sim(built, m1, a, b, START_BAL, 0.0, return_trades=False)
        ry2 = eng.run_module_sim(built, m1, a, b, START_BAL, 2.0, return_trades=False)
        yr_net0[y] = float(ry0["net_af"])
        yr_net2[y] = float(ry2["net_af"])
        yr_tr0[y] = int(ry0["trades"])
        if y <= 2021:
            if ry0["surv"] == 0 or ry2["surv"] == 0:
                so_h1 += 1
        else:
            if ry0["surv"] == 0 or ry2["surv"] == 0:
                so_h2 += 1

    h1_full_grn0 = sum(1 for y in eng.YEARS_H1_FULL if yr_net0[y] > 0.0)
    h1_full_grn2 = sum(1 for y in eng.YEARS_H1_FULL if yr_net2[y] > 0.0)
    h1_active_yrs = sum(1 for y in eng.YEARS_H1_FULL if yr_tr0[y] > 0)
    h2_full_grn0 = sum(1 for y in eng.YEARS_H2_FULL if yr_net0[y] > 0.0)
    h2_full_grn2 = sum(1 for y in eng.YEARS_H2_FULL if yr_net2[y] > 0.0)
    full10_grn0 = h1_full_grn0 + h2_full_grn0
    full10_grn2 = h1_full_grn2 + h2_full_grn2

    h1_vals0 = [yr_net0[y] for y in range(2016, 2022)]
    h1_ex_best_net = sum(h1_vals0) - max(0.0, max(h1_vals0))

    h1_pass = (
        int(r0["tr_h1"]) >= 15
        and float(r0["pf_h1"]) >= 1.15
        and float(r2["pf_h1"]) >= 1.05
        and float(r2["net_h1"]) > 0.0
        and h1_full_grn0 >= 3
        and h1_ex_best_net > 0.0
        and so_h1 == 0
    )

    return dict(
        sym=built["sym"],
        label=built["label"],
        sector=built["sector"],
        lane=built["lane"],
        tf_name=built["tf_name"],
        module=built["module"],
        order=built["order"],
        cfg_id=built["cfg_id"],
        is_dflat_cfg=built["is_dflat_cfg"],
        first_valid_date=built["first_valid_date"],
        first_trade_date=eng.ts_to_iso_date(first_tr_ts),
        daily_flat_pct=round(dflat_pct, 2),
        fast_ovn_leaks=ovn_leaks,
        # Counts & skips
        trades=int(r0["trades"]),
        tr_yr=round(float(r0["tr_yr"]), 2),
        tr_h1=int(r0["tr_h1"]),
        tr_h2=int(r0["tr_h2"]),
        skips_size=int(r0["skips_size"]),
        skips_spread=int(r0["skips_spread"]),
        skips_brk=int(r0["skips_brk"]),
        wr_pct=round(float(r0["wr_pct"]), 1),
        # Strictly H1 selection metrics
        pf_h1_0t=round(float(r0["pf_h1"]), 3),
        pf_h1_2t=round(float(r2["pf_h1"]), 3),
        net_h1_0t=round(float(r0["net_h1"]), 2),
        net_h1_2t=round(float(r2["net_h1"]), 2),
        h1_full_grn_0t=h1_full_grn0,
        h1_full_grn_2t=h1_full_grn2,
        h1_active_yrs=h1_active_yrs,
        h1_ex_best_net=round(h1_ex_best_net, 2),
        h1_tstat_2t=round(h1_tstat_2t, 3),
        so_h1=so_h1,
        h1_pass=int(h1_pass),
        # Evaluation-only H2 & Full metrics (NEVER used in selection!)
        y2016_net_0t=round(yr_net0[2016], 2),
        y2016_tr=yr_tr0[2016],
        pf_h2_0t=round(float(r0["pf_h2"]), 3),
        pf_h2_2t=round(float(r2["pf_h2"]), 3),
        net_h2_0t=round(float(r0["net_h2"]), 2),
        net_h2_2t=round(float(r2["net_h2"]), 2),
        pf_22_25_0t=round(float(r0["pf_22_25"]), 3),
        pf_22_25_2t=round(float(r2["pf_22_25"]), 3),
        pf_full_0t=round(float(r0["pf_full"]), 3),
        pf_full_2t=round(float(r2["pf_full"]), 3),
        net_full_0t=round(float(r0["net_af"]), 2),
        net_full_2t=round(float(r2["net_af"]), 2),
        eq_dd_usd_0t=round(float(r0["eq_dd_usd"]), 2),
        eq_dd_pct_0t=round(float(r0["eq_dd_pct"]), 2),
        eq_dd_pct_2t=round(float(r2["eq_dd_pct"]), 2),
        h2_full_grn_0t=h2_full_grn0,
        h2_full_grn_2t=h2_full_grn2,
        full10_grn_0t=full10_grn0,
        full10_grn_2t=full10_grn2,
        so_h2=so_h2,
    )


def _h1_sort_key(row: pd.Series) -> tuple:
    return (
        int(row["h1_full_grn_0t"]),
        int(row["h1_full_grn_2t"]),
        round(float(row["h1_tstat_2t"]), 3),
        float(row["pf_h1_2t"]),
        float(row["net_h1_2t"]),
    )


def main() -> None:
    t0 = time.time()
    print("=== STAGE 1: SHATrade V1 6-Block Solo Symbol Audit (2016-2026, Option 1 Fixed 1x) ===", flush=True)
    frames, m1_map = eng.load_all_v1_frames(eng.V1_SYMBOLS)
    print(f"Loaded D1/H4/H1 frames & M1 caches for {eng.V1_SYMBOLS} in {time.time() - t0:.1f}s", flush=True)

    # Print exact warmup audit table
    print("\n--- 2016 Data & Indicator Warmup Audit ---")
    for s in eng.V1_SYMBOLS:
        d1 = frames[s]["D1"]
        first_d1 = eng.ts_to_iso_date(int(d1["open_ts"].iloc[0]))
        last_d1 = eng.ts_to_iso_date(int(d1["open_ts"].iloc[-1]))
        f_s50 = eng.ts_to_iso_date(eng._first_valid_ts(d1["open_ts"].to_numpy(), np.isfinite(d1["sma50"].to_numpy())))
        f_s200 = eng.ts_to_iso_date(eng._first_valid_ts(d1["open_ts"].to_numpy(), np.isfinite(d1["sma200"].to_numpy())))
        f_chp = eng.ts_to_iso_date(eng._first_valid_ts(d1["open_ts"].to_numpy(), np.isfinite(d1["chop14"].to_numpy())))
        f_a50 = eng.ts_to_iso_date(eng._first_valid_ts(d1["open_ts"].to_numpy(), np.isfinite(d1["atr_ma50"].to_numpy())))
        print(f"  {eng.SYMBOL_PROFILES[s]['label']:<4} ({s}): D1 {first_d1}..{last_d1} | CHOP14={f_chp} SMA50={f_s50} ATR_MA50={f_a50} SMA200={f_s200}")

    rows: list[dict[str, Any]] = []
    built_map: dict[tuple[str, str], dict[str, Any]] = {}
    spec_map: dict[tuple[str, str], dict[str, Any]] = {}

    for sym in eng.V1_SYMBOLS:
        tsym = time.time()
        specs = build_candidate_specs(sym)
        m1 = m1_map[sym]
        sym_pass = 0
        for sp in specs:
            built = eng.build_module_spec(sym, frames[sym], sp)
            built_map[(sym, sp["cfg_id"])] = built
            spec_map[(sym, sp["cfg_id"])] = sp
            rec = evaluate_one(built, m1)
            rec["spec_json"] = json.dumps(sp, sort_keys=True)
            rows.append(rec)
            sym_pass += int(rec["h1_pass"])
        print(f"  Evaluated {eng.SYMBOL_PROFILES[sym]['label']:<4} ({sym}): {len(specs):>3} configs | {sym_pass:>3} H1-pass | {time.time() - tsym:.1f}s", flush=True)

    df_all = pd.DataFrame(rows)
    out_matrix = RES_DIR / "v1_6block_stage1_matrix.csv"
    df_all.to_csv(out_matrix, index=False, lineterminator="\n")
    print(f"\nSaved full Stage 1 matrix ({len(df_all)} rows) -> {out_matrix}", flush=True)

    # Check Fast-lane daily_flat_pct integrity
    df_fast = df_all[(df_all["lane"] == "Fast") & (df_all["trades"] > 0)]
    min_df_pct = float(df_fast["daily_flat_pct"].min()) if not df_fast.empty else 100.0
    total_ovn_leaks = int(df_fast["fast_ovn_leaks"].sum()) if not df_fast.empty else 0
    print(f"Fast-Lane M1 Same-Day Flat Check: min={min_df_pct:.2f}% | total_ovn_leaks={total_ovn_leaks}", flush=True)
    if total_ovn_leaks > 0:
        bad_f = df_fast[df_fast["fast_ovn_leaks"] > 0][["label", "cfg_id", "trades", "daily_flat_pct", "fast_ovn_leaks"]].head(10)
        print("  [WARN] Fast-lane overnight leaks detected:\n" + bad_f.to_string(index=False), flush=True)

    # Strictly H1 Selection: best passing config per (sym, lane, module), then top 1-2 modules per (sym, lane)
    bakeoff_rows: list[dict[str, Any]] = []
    selected_rows: list[dict[str, Any]] = []

    print("\n--- Strictly H1 (2016-2021) Selection & Slow-vs-Fast Clean Lane Split ---")
    for sym in eng.V1_SYMBOLS:
        lbl = eng.SYMBOL_PROFILES[sym]["label"]
        sub_sym = df_all[df_all["sym"] == sym]
        lane_combos: dict[str, dict[str, Any]] = {}

        for lane in eng.SYMBOL_PROFILES[sym]["lanes"]:
            sub_l = sub_sym[(sub_sym["lane"] == lane) & (sub_sym["h1_pass"] == 1)].copy()
            if sub_l.empty:
                # Track best runner-up purely for diagnostics
                sub_ru = sub_sym[sub_sym["lane"] == lane].copy()
                if not sub_ru.empty:
                    sub_ru["_k"] = sub_ru.apply(_h1_sort_key, axis=1)
                    ru = sub_ru.sort_values("_k", ascending=False).iloc[0]
                    bakeoff_rows.append(dict(
                        sym=sym, label=lbl, lane=lane, status="NO_H1_SURVIVOR", n_h1_pass=0,
                        picked_mods="", h1_combo_tr=0, h1_combo_pf_2t=0.0, h1_combo_net_2t=0.0,
                        h1_combo_grn_2t=0, h1_combo_dd_pct_2t=0.0, selected_lane=0,
                        runner_up_cfg=ru["cfg_id"], runner_up_pf_h1_0t=ru["pf_h1_0t"],
                        runner_up_pf_h1_2t=ru["pf_h1_2t"], runner_up_net_h1_2t=ru["net_h1_2t"],
                        runner_up_tr_h1=int(ru["tr_h1"]), runner_up_skips_sz=int(ru["skips_size"]),
                    ))
                continue

            sub_l["_k"] = sub_l.apply(_h1_sort_key, axis=1)
            sub_l = sub_l.sort_values("_k", ascending=False)
            top_per_mod = sub_l.drop_duplicates(subset=["module"], keep="first").head(2)

            # Simulate H1-only combo (max_per_sym=1, OPT1_1X, 2t slip) strictly on H1 [2016..2022)
            combo_h1_logs: list[dict] = []
            yr_logs: dict[int, list[dict]] = {y: [] for y in eng.YEARS_H1_FULL}
            for rank, (_, r) in enumerate(top_per_mod.iterrows(), start=1):
                b = built_map[(sym, r["cfg_id"])]
                res_h1 = eng.run_module_sim(b, m1_map[sym], eng.FULL_START, eng.H2_START, START_BAL, 2.0, return_trades=True)
                for t in res_h1["trades_log"]:
                    t["mod_rank"] = rank
                    combo_h1_logs.append(t)
                for y in eng.YEARS_H1_FULL:
                    ya, yb = eng.Y_BOUNDS[y]
                    ry = eng.run_module_sim(b, m1_map[sym], ya, yb, START_BAL, 2.0, return_trades=True)
                    for t in ry["trades_log"]:
                        t["mod_rank"] = rank
                        yr_logs[y].append(t)

            ch1 = eng.sim_v1_account_brain(
                combo_h1_logs, m1_map, START_BAL, 5.4,
                sizing_mode="OPT1_1X", enable_hard_kill=False, soft_dd_pct=0.0,
            )
            grn_y = 0
            for y in eng.YEARS_H1_FULL:
                yc = eng.sim_v1_account_brain(
                    yr_logs[y], m1_map, START_BAL, 1.0,
                    sizing_mode="OPT1_1X", enable_hard_kill=False, soft_dd_pct=0.0,
                )
                if yc["net_af"] > 0.0:
                    grn_y += 1

            picked_str = "+".join(f"{r['module']}:{r['cfg_id']}" for _, r in top_per_mod.iterrows())
            lane_combos[lane] = dict(
                top_df=top_per_mod,
                n_h1_pass=len(sub_l),
                picked_mods=picked_str,
                h1_combo_tr=int(ch1["trades"]),
                h1_combo_pf_2t=round(float(ch1["pf"]), 3),
                h1_combo_net_2t=round(float(ch1["net_af"]), 2),
                h1_combo_grn_2t=grn_y,
                h1_combo_dd_pct_2t=round(float(ch1["max_dd_pct"]), 2),
                sort_key=(grn_y, float(ch1["net_af"]), float(ch1["pf"])),
            )

        if not lane_combos:
            print(f"  {lbl:<4} ({sym}): NO H1 SURVIVOR in any lane.")
            continue

        win_lane = max(lane_combos.keys(), key=lambda ln: lane_combos[ln]["sort_key"])
        for ln, lc in lane_combos.items():
            is_win = int(ln == win_lane)
            bakeoff_rows.append(dict(
                sym=sym, label=lbl, lane=ln, status=("SELECTED" if is_win else "RUNNER_UP_LANE"),
                n_h1_pass=lc["n_h1_pass"], picked_mods=lc["picked_mods"],
                h1_combo_tr=lc["h1_combo_tr"], h1_combo_pf_2t=lc["h1_combo_pf_2t"],
                h1_combo_net_2t=lc["h1_combo_net_2t"], h1_combo_grn_2t=lc["h1_combo_grn_2t"],
                h1_combo_dd_pct_2t=lc["h1_combo_dd_pct_2t"], selected_lane=is_win,
                runner_up_cfg="", runner_up_pf_h1_0t=np.nan, runner_up_pf_h1_2t=np.nan,
                runner_up_net_h1_2t=np.nan, runner_up_tr_h1=0, runner_up_skips_sz=0,
            ))
            tag = "WIN " if is_win else "lose"
            print(
                f"  {lbl:<4} {ln:<4} [{tag}] H1-pass={lc['n_h1_pass']:>3} | "
                f"H1_2t tr={lc['h1_combo_tr']:>3} pf={lc['h1_combo_pf_2t']:.3f} net=${lc['h1_combo_net_2t']:>8,.0f} "
                f"grn={lc['h1_combo_grn_2t']}/5 dd={lc['h1_combo_dd_pct_2t']:.1f}% | {lc['picked_mods']}"
            )

        win_top = lane_combos[win_lane]["top_df"]
        for rank, (_, r) in enumerate(win_top.iterrows(), start=1):
            rd = r.drop(labels=["_k"]).to_dict()
            rd["mod_rank"] = rank
            selected_rows.append(rd)

    df_bake = pd.DataFrame(bakeoff_rows)
    df_sel = pd.DataFrame(selected_rows)
    out_bake = RES_DIR / "v1_6block_stage1_lane_bakeoff.csv"
    out_sel = RES_DIR / "v1_6block_stage1_selected.csv"
    df_bake.to_csv(out_bake, index=False, lineterminator="\n")
    df_sel.to_csv(out_sel, index=False, lineterminator="\n")

    n_sel_syms = df_sel["sym"].nunique() if not df_sel.empty else 0
    print(f"\n=== STAGE 1 COMPLETE ({time.time() - t0:.1f}s) | Selected Symbols: {n_sel_syms}/6 | Sleeves: {len(df_sel)} ===")
    if not df_sel.empty:
        cols = ["label", "lane", "mod_rank", "module", "order", "cfg_id", "first_trade_date",
                "tr_h1", "pf_h1_0t", "pf_h1_2t", "h1_full_grn_0t",
                "tr_h2", "pf_h2_0t", "pf_h2_2t", "h2_full_grn_0t", "full10_grn_0t", "pf_full_2t", "net_full_2t", "eq_dd_pct_2t", "daily_flat_pct"]
        print(df_sel[cols].to_string(index=False))
    print(f"\nSaved:\n  {out_matrix}\n  {out_bake}\n  {out_sel}", flush=True)


if __name__ == "__main__":
    main()
