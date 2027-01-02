#!/usr/bin/env python3
"""V1.1 Stage 1: Isolated Single-Symbol Audit (Fixed 1x, Dynamic Stop Budget, Strictly H1).

Tests all 6 approved physical-delivery symbols (MGC, ZT, ZC, E7, M6B, ZS) across
the V1.1 reusable Modules A/B/C/D (Market orders only, zero pullback-limit overfitting,
strictly single-symbol causal indicators). ALL selections and Clean Lane Split
assignments are strictly H1 (2016-2021) ONLY with zero H2 (2022-2026) peeking.

Outputs:
  research/results/v1_1_stage1_matrix.csv
  research/results/v1_1_stage1_lane_bakeoff.csv
  research/results/v1_1_stage1_selected.csv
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

import v1_1_6block_engine as eng

START_BAL = 15000.0
MAX_SL_PCT_SLOW = 6.0
MAX_SL_PCT_FAST = 5.0


def build_v1_1_specs(sym: str) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    lanes = eng.SYMBOL_PROFILES[sym]["lanes"]

    if "Slow" in lanes:
        msl = MAX_SL_PCT_SLOW
        # Module A Slow: S/R break, TL break, Donchian, Zarattini Noise, Session BO
        for wm in ("TREND_DIR_ONLY", "BYPASS_CALENDAR"):
            for dm, dl in ((0, "B"), (1, "L"), (2, "S")):
                specs.append(dict(
                    cfg_id=f"A_SR_H4_{wm[:3]}_{dl}", module="A", sub_edge="A_SR_H4", lane="Slow",
                    weather_mode=wm, dir_mode=dm, sl_m=1.5, be_r=0.0, trl_m=1.0, hold_bars=12, max_sl_pct=msl,
                ))
        for anc in ("H4_SMA200", "D1_SMA200"):
            for dm, dl in ((0, "B"), (1, "L"), (2, "S")):
                specs.append(dict(
                    cfg_id=f"A_TL_H4_{anc[:2]}_{dl}", module="A", sub_edge="A_TL_H4", lane="Slow",
                    anchor=anc, weather_mode="TREND_DIR_ONLY", dir_mode=dm, sl_m=1.0, be_r=1.0, trl_m=1.5, hold_bars=48, max_sl_pct=msl,
                ))
        for dm, dl in ((0, "B"), (1, "L")):
            specs.append(dict(
                cfg_id=f"A_DON_H4_{dl}", module="A", sub_edge="A_DON_H4", lane="Slow",
                weather_mode="TREND_DIR_ONLY", dir_mode=dm, sl_m=1.5, be_r=1.0, trl_m=1.5, hold_bars=24, max_sl_pct=msl,
            ))
            specs.append(dict(
                cfg_id=f"A_DON_D1_{dl}", module="A", sub_edge="A_DON_D1", lane="Slow",
                weather_mode="TREND_DIR_ONLY", dir_mode=dm, sl_m=1.5, be_r=1.0, trl_m=1.5, hold_bars=15, max_sl_pct=msl,
            ))
        for sess in ("NY", "LON"):
            for dm, dl in ((0, "B"), (1, "L")):
                specs.append(dict(
                    cfg_id=f"A_NOISE_SL_{sess}_{dl}", module="A", sub_edge="A_NOISE_H1", lane="Slow",
                    session=sess, weather_mode="TREND_DIR_ONLY", dir_mode=dm, sl_m=1.5,
                    stagn_bars=4, stagn_min_r=0.0, hold_bars=10, max_sl_pct=msl,
                ))
                specs.append(dict(
                    cfg_id=f"A_SESS_SL_{sess}_{dl}", module="A", sub_edge="A_SESS_BO_H1", lane="Slow",
                    session=sess, weather_mode="TREND_DIR_ONLY", dir_mode=dm, min_vr=1.1, hold_bars=12, max_sl_pct=msl,
                ))

        # Module B Slow: Keltner H1 turn, IBS D1, IBS H1 turn
        for wm in ("TREND_DIR_ONLY", "TREND_CHOP52"):
            for dm, dl in ((0, "B"), (1, "L"), (2, "S")):
                specs.append(dict(
                    cfg_id=f"B_KELT_H1_{wm[6:10]}_{dl}", module="B", sub_edge="B_KELT_H1", lane="Slow",
                    weather_mode=wm, dir_mode=dm, sl_m=1.25, tp_m=2.5, early_cut=True, hold_bars=96, max_sl_pct=msl,
                ))
                specs.append(dict(
                    cfg_id=f"B_IBS_H1_{wm[6:10]}_{dl}", module="B", sub_edge="B_IBS_H1", lane="Slow",
                    weather_mode=wm, dir_mode=dm, sl_m=1.25, tp_mode="FP4", hold_bars=96, max_sl_pct=msl,
                ))
        for tp_m in ("PHL", "FP1"):
            for dm, dl in ((0, "B"), (1, "L")):
                specs.append(dict(
                    cfg_id=f"B_IBS_D1_{tp_m}_{dl}", module="B", sub_edge="B_IBS_D1", lane="Slow",
                    weather_mode="TREND_DIR_ONLY", dir_mode=dm, sl_m=1.5, tp_mode=tp_m, hold_bars=10, max_sl_pct=msl,
                ))

        # Module C Slow: Sideways Range Fade (D1 CHOP14 > 55, Both L+S)
        for sub_e in ("C_D1_KELT", "C_D1_RSI2", "C_D1_IBS"):
            for tp_m in ("FP1", "EMA20"):
                specs.append(dict(
                    cfg_id=f"{sub_e}_{tp_m}", module="C", sub_edge=sub_e, lane="Slow",
                    weather_mode="CHOP_BOX55", dir_mode=0, sl_m=2.0, tp_mode=tp_m, hold_bars=8, max_sl_pct=msl,
                ))
        for tp_m in ("EMA20", "FP1"):
            specs.append(dict(
                cfg_id=f"C_H4_KELT_{tp_m}", module="C", sub_edge="C_H4_KELT", lane="Slow",
                weather_mode="CHOP_BOX55", dir_mode=0, sl_m=2.0, tp_mode=tp_m, hold_bars=48, max_sl_pct=msl,
            ))

        # Module D Slow: Calendar Turn-of-Month (Rates primary, also safe to test on others? Restrict TOM to TUA per spec!)
        if sym == "TUA":
            for setup in ("LS", "L5", "L3"):
                specs.append(dict(
                    cfg_id=f"D_TOM_{setup}", module="D", sub_edge="D_TOM", lane="Slow",
                    setup=setup, weather_mode="BYPASS_CALENDAR", dir_mode=0, sl_m=2.0, hold_bars=7, max_sl_pct=msl,
                ))

    if "Fast" in lanes:
        msl = MAX_SL_PCT_FAST
        # Module A Fast (intraday-flat): Noise-Area, Session BO, single-symbol P-V-T switch
        for sess in ("NY", "LON"):
            for dm, dl in ((0, "B"), (1, "L")):
                specs.append(dict(
                    cfg_id=f"A_NOISE_FS_{sess}_{dl}", module="A", sub_edge="A_NOISE_H1", lane="Fast",
                    session=sess, weather_mode="TREND_DIR_ONLY", dir_mode=dm, sl_m=1.5,
                    stagn_bars=4, stagn_min_r=0.0, hold_bars=8, fri_flat=True, max_sl_pct=msl,
                ))
                specs.append(dict(
                    cfg_id=f"A_SESS_FS_{sess}_{dl}", module="A", sub_edge="A_SESS_BO_H1", lane="Fast",
                    session=sess, weather_mode="TREND_DIR_ONLY", dir_mode=dm, min_vr=1.1,
                    hold_bars=8, fri_flat=True, max_sl_pct=msl,
                ))
        for thr in (1.2, 1.3):
            for dm, dl in ((0, "B"), (1, "L")):
                specs.append(dict(
                    cfg_id=f"A_PVT_SW_FS_T{thr}_{dl}", module="A", sub_edge="A_PVT_SWITCH_H1", lane="Fast",
                    pvt_thr=thr, weather_mode="BYPASS_CALENDAR", dir_mode=dm, sl_m=1.5,
                    hold_bars=8, fri_flat=True, max_sl_pct=msl,
                ))

        # Module B Fast: H1 stretch snapback
        for anc in ("H4_SMA200", "D1_SMA50"):
            for tp_m in ("FP2", "TP2.0"):
                specs.append(dict(
                    cfg_id=f"B_STR_FS_{anc[:2]}_{tp_m}", module="B", sub_edge="B_STRETCH_H1", lane="Fast",
                    anchor=anc, stretch=1.8, weather_mode="TREND_CHOP52", dir_mode=0,
                    sl_m=1.5, tp_mode=tp_m, hold_bars=8, fri_flat=True, max_sl_pct=msl,
                ))

        # Module C Fast: Single-symbol P-V-T chop fade
        for tp_m in ("FP2", "EMA20"):
            specs.append(dict(
                cfg_id=f"C_PVT_FD_FS_{tp_m}", module="C", sub_edge="C_PVT_FADE_H1", lane="Fast",
                weather_mode="CHOP_BOX55", dir_mode=0, sl_m=1.5, tp_mode=tp_m,
                hold_bars=8, fri_flat=True, max_sl_pct=msl,
            ))

        # Module D Fast: FX Clock / Session Reversal (E7 & M6B)
        if sym in ("EEU", "M6B"):
            specs.append(dict(
                cfg_id="D_FX_WCYCLE_FS", module="D", sub_edge="D_FX_WCYCLE", lane="Fast",
                weather_mode="BYPASS_CALENDAR", dir_mode=0, sl_m=2.0, hold_bars=7, fri_flat=True, max_sl_pct=msl,
            ))
            specs.append(dict(
                cfg_id="D_FX_CONDFADE_FS", module="D", sub_edge="D_FX_CONDFADE", lane="Fast",
                weather_mode="BYPASS_CALENDAR", dir_mode=0, sl_m=2.0, hold_bars=7, fri_flat=True, max_sl_pct=msl,
            ))
    return specs


def _tstat(vals: list[float]) -> float:
    if len(vals) < 3:
        return 0.0
    arr = np.asarray(vals, dtype=np.float64)
    sd = float(np.std(arr, ddof=1))
    return float(np.mean(arr) / (sd / np.sqrt(len(arr)))) if sd > 1e-12 else 0.0


def evaluate_one(built: dict[str, Any], m1: dict) -> dict[str, Any]:
    r0 = eng.run_v1_1_sim(built, m1, eng.FULL_START, eng.FULL_END, START_BAL, 0.0, return_trades=True)
    r2 = eng.run_v1_1_sim(built, m1, eng.FULL_START, eng.FULL_END, START_BAL, 2.0, return_trades=True)
    r2_h1 = eng.run_v1_1_sim(built, m1, eng.FULL_START, eng.H2_START, START_BAL, 2.0, return_trades=True)

    tl0 = r0["trades_log"]
    tl2_h1 = r2_h1["trades_log"]
    dflat_pct = eng.calc_daily_flat_pct(tl0) if built["is_dflat_cfg"] else 0.0
    ovn_leaks = sum(1 for t in tl0 if not eng.is_trade_same_day_flat(t)) if built["is_dflat_cfg"] else 0
    h1_tstat_2t = _tstat([t["pnl_af"] for t in tl2_h1])
    dd_h1_usd_2t = float(r2_h1["eq_dd_usd"])

    yr0: dict[int, float] = {}
    yr2: dict[int, float] = {}
    so_h1 = so_h2 = 0
    for y in eng.YEARS_ALL:
        a, b = eng.Y_BOUNDS[y]
        ry0 = eng.run_v1_1_sim(built, m1, a, b, START_BAL, 0.0)
        ry2 = eng.run_v1_1_sim(built, m1, a, b, START_BAL, 2.0)
        yr0[y] = float(ry0["net_af"])
        yr2[y] = float(ry2["net_af"])
        if y <= 2021:
            so_h1 += int(ry0["surv"] == 0 or ry2["surv"] == 0)
        else:
            so_h2 += int(ry0["surv"] == 0 or ry2["surv"] == 0)

    h1_grn0 = sum(1 for y in eng.YEARS_H1_FULL if yr0[y] > 0.0)
    h1_grn2 = sum(1 for y in eng.YEARS_H1_FULL if yr2[y] > 0.0)
    h2_grn0 = sum(1 for y in eng.YEARS_H2_FULL if yr0[y] > 0.0)
    h2_grn2 = sum(1 for y in eng.YEARS_H2_FULL if yr2[y] > 0.0)
    h1_vals2 = [yr2[y] for y in range(2016, 2022)]
    h1_ex_best_2t = sum(h1_vals2) - max(0.0, max(h1_vals2))

    min_tr = 25 if built["lane"] == "Fast" else 15
    h1_pass = (
        int(r0["tr_h1"]) >= min_tr
        and float(r0["pf_h1"]) >= 1.25
        and float(r2["pf_h1"]) >= 1.18
        and float(r2["net_h1"]) > 0.0
        and h1_grn2 >= 3
        and h1_ex_best_2t > 0.0
        and h1_tstat_2t >= 1.0
        and so_h1 == 0
    )
    h1_quality = (
        min(float(r2["pf_h1"]), 3.0) * 1.5
        + h1_tstat_2t
        + h1_grn2
        + 0.4 * (float(r2["net_h1"]) / max(dd_h1_usd_2t, 200.0))
    )

    return dict(
        sym=built["sym"], label=built["label"], sector=built["sector"],
        lane=built["lane"], tf_name=built["tf_name"], module=built["module"],
        sub_edge=built["sub_edge"], weather_mode=built["weather_mode"],
        dir_mode=built["dir_mode"], cfg_id=built["cfg_id"],
        is_dflat_cfg=built["is_dflat_cfg"],
        daily_flat_pct=round(dflat_pct, 2), fast_ovn_leaks=ovn_leaks,
        trades=int(r0["trades"]), tr_h1=int(r0["tr_h1"]), tr_h2=int(r0["tr_h2"]),
        skips_size=int(r0["skips_size"]),
        # Strictly H1 metrics
        pf_h1_0t=round(float(r0["pf_h1"]), 3), pf_h1_2t=round(float(r2["pf_h1"]), 3),
        net_h1_0t=round(float(r0["net_h1"]), 2), net_h1_2t=round(float(r2["net_h1"]), 2),
        dd_h1_usd_2t=round(dd_h1_usd_2t, 2),
        h1_full_grn_0t=h1_grn0, h1_full_grn_2t=h1_grn2,
        h1_ex_best_2t=round(h1_ex_best_2t, 2), h1_tstat_2t=round(h1_tstat_2t, 3),
        h1_quality=round(h1_quality, 3), so_h1=so_h1, h1_pass=int(h1_pass),
        # Evaluation-only H2 & Full metrics
        y2016_net_2t=round(yr2[2016], 2),
        pf_h2_0t=round(float(r0["pf_h2"]), 3), pf_h2_2t=round(float(r2["pf_h2"]), 3),
        net_h2_0t=round(float(r0["net_h2"]), 2), net_h2_2t=round(float(r2["net_h2"]), 2),
        pf_22_25_2t=round(float(r2["pf_22_25"]), 3),
        pf_full_0t=round(float(r0["pf_full"]), 3), pf_full_2t=round(float(r2["pf_full"]), 3),
        net_full_0t=round(float(r0["net_af"]), 2), net_full_2t=round(float(r2["net_af"]), 2),
        eq_dd_pct_2t=round(float(r2["eq_dd_pct"]), 2),
        h2_full_grn_0t=h2_grn0, h2_full_grn_2t=h2_grn2,
        full10_grn_0t=h1_grn0 + h2_grn0, full10_grn_2t=h1_grn2 + h2_grn2,
        so_h2=so_h2,
    )


def main() -> None:
    t0 = time.time()
    print("=== V1.1 STAGE 1: Solo Symbol Audit (Fixed 1x, Dynamic Stop, MKT-Only, Strictly H1) ===", flush=True)
    frames, m1_map = eng.load_all_v1_1_frames(eng.V1_SYMBOLS)
    print(f"Loaded & enriched frames for {eng.V1_SYMBOLS} in {time.time() - t0:.1f}s", flush=True)

    rows: list[dict[str, Any]] = []
    built_map: dict[tuple[str, str], dict[str, Any]] = {}
    for sym in eng.V1_SYMBOLS:
        ts = time.time()
        specs = build_v1_1_specs(sym)
        m1 = m1_map[sym]
        n_pass = 0
        for sp in specs:
            b = eng.build_v1_1_module(sym, frames[sym], sp)
            built_map[(sym, sp["cfg_id"])] = b
            rec = evaluate_one(b, m1)
            rec["spec_json"] = json.dumps(sp, sort_keys=True)
            rows.append(rec)
            n_pass += int(rec["h1_pass"])
        print(f"  {eng.SYMBOL_PROFILES[sym]['label']:<4} ({sym}): {len(specs):>3} configs | {n_pass:>3} H1-pass | {time.time() - ts:.1f}s", flush=True)

    df_all = pd.DataFrame(rows)
    df_all.to_csv(RES_DIR / "v1_1_stage1_matrix.csv", index=False, lineterminator="\n")

    # Strictly H1 Clean Lane Split Selection (up to 3 non-redundant sub_edges per symbol/lane)
    bake_rows: list[dict[str, Any]] = []
    sel_rows: list[dict[str, Any]] = []

    print("\n--- Strictly H1 (2016-2021) Clean Lane Split Bake-Off ---")
    for sym in eng.V1_SYMBOLS:
        lbl = eng.SYMBOL_PROFILES[sym]["label"]
        sub_sym = df_all[df_all["sym"] == sym]
        lane_combos: dict[str, dict[str, Any]] = {}

        for lane in eng.SYMBOL_PROFILES[sym]["lanes"]:
            sub_l = sub_sym[(sub_sym["lane"] == lane) & (sub_sym["h1_pass"] == 1)].copy()
            if sub_l.empty:
                sub_ru = sub_sym[sub_sym["lane"] == lane].sort_values("h1_quality", ascending=False)
                if not sub_ru.empty:
                    ru = sub_ru.iloc[0]
                    bake_rows.append(dict(
                        sym=sym, label=lbl, lane=lane, status="NO_H1_SURVIVOR", n_h1_pass=0,
                        picked_mods="", h1_combo_tr=0, h1_combo_pf_2t=0.0, h1_combo_net_2t=0.0,
                        h1_combo_grn_2t=0, h1_combo_dd_pct_2t=0.0, selected_lane=0,
                        runner_up_cfg=ru["cfg_id"], runner_up_pf_h1_2t=ru["pf_h1_2t"],
                        runner_up_grn_h1_2t=int(ru["h1_full_grn_2t"]), runner_up_tr_h1=int(ru["tr_h1"]),
                    ))
                continue

            sub_l = sub_l.sort_values("h1_quality", ascending=False)
            top_sub = sub_l.drop_duplicates(subset=["sub_edge"], keep="first").head(3)

            c_logs: list[dict] = []
            y_logs: dict[int, list[dict]] = {y: [] for y in eng.YEARS_H1_FULL}
            for rank, (_, r) in enumerate(top_sub.iterrows(), start=1):
                b = built_map[(sym, r["cfg_id"])]
                rh1 = eng.run_v1_1_sim(b, m1_map[sym], eng.FULL_START, eng.H2_START, START_BAL, 2.0, return_trades=True)
                for t in rh1["trades_log"]:
                    t["mod_rank"] = rank
                    c_logs.append(t)
                for y in eng.YEARS_H1_FULL:
                    ya, yb = eng.Y_BOUNDS[y]
                    ry = eng.run_v1_1_sim(b, m1_map[sym], ya, yb, START_BAL, 2.0, return_trades=True)
                    for t in ry["trades_log"]:
                        t["mod_rank"] = rank
                        y_logs[y].append(t)

            ch1 = eng.sim_v1_1_account_brain(c_logs, m1_map, START_BAL, 5.4, sizing_mode="OPT1_1X", enable_hard_kill=False, soft_dd_pct=0.0, max_open_risk_pct=50.0)
            grn_y = sum(1 for y in eng.YEARS_H1_FULL if eng.sim_v1_1_account_brain(y_logs[y], m1_map, START_BAL, 1.0, sizing_mode="OPT1_1X", enable_hard_kill=False, soft_dd_pct=0.0, max_open_risk_pct=50.0)["net_af"] > 0.0)
            ret_dd = float(ch1["net_af"]) / max(float(ch1["max_dd_usd"]), 200.0)
            picked_str = "+".join(f"{r['module']}:{r['cfg_id']}" for _, r in top_sub.iterrows())
            lane_combos[lane] = dict(
                top_df=top_sub, n_h1_pass=len(sub_l), picked_mods=picked_str,
                h1_combo_tr=int(ch1["trades"]), h1_combo_pf_2t=round(float(ch1["pf"]), 3),
                h1_combo_net_2t=round(float(ch1["net_af"]), 2), h1_combo_grn_2t=grn_y,
                h1_combo_dd_pct_2t=round(float(ch1["max_dd_pct"]), 2),
                sort_key=(int(ch1["pf"] >= 1.25), grn_y, round(ret_dd, 3), float(ch1["pf"]), float(ch1["net_af"])),
            )

        if not lane_combos:
            print(f"  {lbl:<4} ({sym}): NO H1 SURVIVOR")
            continue

        win_lane = max(lane_combos.keys(), key=lambda ln: lane_combos[ln]["sort_key"])
        for ln, lc in lane_combos.items():
            is_win = int(ln == win_lane)
            bake_rows.append(dict(
                sym=sym, label=lbl, lane=ln, status=("SELECTED" if is_win else "RUNNER_UP_LANE"),
                n_h1_pass=lc["n_h1_pass"], picked_mods=lc["picked_mods"],
                h1_combo_tr=lc["h1_combo_tr"], h1_combo_pf_2t=lc["h1_combo_pf_2t"],
                h1_combo_net_2t=lc["h1_combo_net_2t"], h1_combo_grn_2t=lc["h1_combo_grn_2t"],
                h1_combo_dd_pct_2t=lc["h1_combo_dd_pct_2t"], selected_lane=is_win,
                runner_up_cfg="", runner_up_pf_h1_2t=np.nan, runner_up_grn_h1_2t=0, runner_up_tr_h1=0,
            ))
            tag = "WIN " if is_win else "lose"
            print(f"  {lbl:<4} {ln:<4} [{tag}] pass={lc['n_h1_pass']:>2} | H1_2t tr={lc['h1_combo_tr']:>3} pf={lc['h1_combo_pf_2t']:.3f} net=${lc['h1_combo_net_2t']:>7,.0f} grn={lc['h1_combo_grn_2t']}/5 dd={lc['h1_combo_dd_pct_2t']:.1f}% | {lc['picked_mods']}")

        for rank, (_, r) in enumerate(lane_combos[win_lane]["top_df"].iterrows(), start=1):
            rd = r.to_dict()
            rd["mod_rank"] = rank
            sel_rows.append(rd)

    df_bake = pd.DataFrame(bake_rows)
    df_sel = pd.DataFrame(sel_rows)
    df_bake.to_csv(RES_DIR / "v1_1_stage1_lane_bakeoff.csv", index=False, lineterminator="\n")
    df_sel.to_csv(RES_DIR / "v1_1_stage1_selected.csv", index=False, lineterminator="\n")

    print(f"\n=== V1.1 STAGE 1 COMPLETE ({time.time() - t0:.1f}s) | Selected: {df_sel['sym'].nunique() if not df_sel.empty else 0}/6 syms, {len(df_sel)} sleeves ===")
    if not df_sel.empty:
        cols = ["label", "lane", "mod_rank", "module", "sub_edge", "cfg_id", "tr_h1", "pf_h1_2t", "h1_full_grn_2t", "h1_tstat_2t", "tr_h2", "pf_h2_2t", "h2_full_grn_2t", "full10_grn_2t", "net_full_2t", "eq_dd_pct_2t", "daily_flat_pct"]
        print(df_sel[cols].to_string(index=False))


if __name__ == "__main__":
    main()
