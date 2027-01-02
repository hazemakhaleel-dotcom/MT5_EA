#!/usr/bin/env python3
"""Strictly H1-Causal Root-Cause Diagnostics (Appendix Only — Not Locked V1 Spec).

Quantifies two structural hypotheses surfaced by Stage 1:
  1. Dollar-ATR inflation (H1 vs H2 vs 2026) vs fixed Section 9.3B MaxDollarStop caps.
  2. Diag A (EQ5PCT_CAP_750): Same Stage 1 H1 selection + Stage 2 $15k OPT2_MS25_R8_3G
     when MaxDollarStop = $750 (5% of $15k) across all symbols.
  3. Diag B1 (MKT_ONLY_SPECCAP) & Diag B2 (MKT_ONLY_CAP750): Restrict H1 selection to
     order == 'MKT' only (Block 4 Option A vs Option B) under spec caps and $750 cap.

Zero H2 (2022-2026) peeking in selection! Clearly labeled diagnostic sensitivity.

Outputs:
  research/results/v1_6block_atr_audit.csv
  research/results/v1_6block_stage2_diagnostics.csv
  research/results/v1_6block_stage2_diag_sleeves.csv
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
import v1_stage1_solo_audit as s1
import v1_stage2_portfolio_validation as s2

START_BAL = 15000.0


def run_atr_audit(frames: dict[str, dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for sym in eng.V1_SYMBOLS:
        p = eng.SYMBOL_PROFILES[sym]
        dpp_eff = eng.mp.MT5_SPECS[sym][0] / p["cdiv"]
        cap = float(p["max_sl_usd"])
        d1 = frames[sym]["D1"]
        h4 = frames[sym]["H4"]
        h1 = frames[sym]["H1"]

        def _med(df: pd.DataFrame, a: int, b: int) -> float:
            sub = df[(df["open_ts"] >= a) & (df["open_ts"] < b)]["atr"].dropna()
            return float(sub.median() * dpp_eff) if not sub.empty else 0.0

        def _skip_pct(df: pd.DataFrame, a: int, b: int, mult: float) -> float:
            sub = df[(df["open_ts"] >= a) & (df["open_ts"] < b)]["atr"].dropna() * dpp_eff
            return round(100.0 * float((sub * mult > cap).mean()), 1) if not sub.empty else 0.0

        rows.append(dict(
            sym=sym, label=p["label"], sector=p["sector"], max_sl_usd=cap,
            d1_atr_h1_usd=round(_med(d1, eng.Y_BOUNDS[2017][0], eng.H2_START), 1),
            d1_atr_h2_usd=round(_med(d1, eng.H2_START, eng.FULL_END), 1),
            d1_atr_2026_usd=round(_med(d1, eng.Y26_START, eng.FULL_END), 1),
            h4_atr_h1_usd=round(_med(h4, eng.Y_BOUNDS[2017][0], eng.H2_START), 1),
            h4_atr_h2_usd=round(_med(h4, eng.H2_START, eng.FULL_END), 1),
            h1_atr_h1_usd=round(_med(h1, eng.Y_BOUNDS[2017][0], eng.H2_START), 1),
            h1_atr_h2_usd=round(_med(h1, eng.H2_START, eng.FULL_END), 1),
            d1_15x_skip_h1_pct=_skip_pct(d1, eng.Y_BOUNDS[2017][0], eng.H2_START, 1.5),
            d1_15x_skip_h2_pct=_skip_pct(d1, eng.H2_START, eng.FULL_END, 1.5),
            d1_20x_skip_h1_pct=_skip_pct(d1, eng.Y_BOUNDS[2017][0], eng.H2_START, 2.0),
            d1_20x_skip_h2_pct=_skip_pct(d1, eng.H2_START, eng.FULL_END, 2.0),
        ))
    return pd.DataFrame(rows)


def run_one_diag(
    diag_name: str,
    frames: dict[str, dict[str, Any]],
    m1_map: dict[str, dict],
    cap_override: float | None,
    mkt_only: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    orig_caps = {s: eng.SYMBOL_PROFILES[s]["max_sl_usd"] for s in eng.V1_SYMBOLS}
    try:
        if cap_override is not None:
            for s in eng.V1_SYMBOLS:
                eng.SYMBOL_PROFILES[s]["max_sl_usd"] = float(cap_override)

        # Stage 1 H1 selection (zero H2 peeking!)
        sel_built: list[tuple[int, dict[str, Any]]] = []
        sel_rows: list[dict[str, Any]] = []
        for sym in eng.V1_SYMBOLS:
            specs = [sp for sp in s1.build_candidate_specs(sym) if (not mkt_only or sp.get("order", "MKT") == "MKT")]
            m1 = m1_map[sym]
            recs = []
            bmap: dict[str, dict[str, Any]] = {}
            for sp in specs:
                b = eng.build_module_spec(sym, frames[sym], sp)
                bmap[sp["cfg_id"]] = b
                r = s1.evaluate_one(b, m1)
                if r["h1_pass"] == 1:
                    recs.append(r)
            if not recs:
                continue
            df_p = pd.DataFrame(recs)
            lane_combos: dict[str, dict[str, Any]] = {}
            for lane in eng.SYMBOL_PROFILES[sym]["lanes"]:
                sub_l = df_p[df_p["lane"] == lane].copy()
                if sub_l.empty:
                    continue
                sub_l["_k"] = sub_l.apply(s1._h1_sort_key, axis=1)
                top_m = sub_l.sort_values("_k", ascending=False).drop_duplicates(subset=["module"], keep="first").head(2)
                c_logs: list[dict] = []
                y_logs: dict[int, list[dict]] = {y: [] for y in eng.YEARS_H1_FULL}
                for rank, (_, row) in enumerate(top_m.iterrows(), start=1):
                    b = bmap[row["cfg_id"]]
                    rh1 = eng.run_module_sim(b, m1, eng.FULL_START, eng.H2_START, START_BAL, 2.0, return_trades=True)
                    for t in rh1["trades_log"]:
                        t["mod_rank"] = rank
                        c_logs.append(t)
                    for y in eng.YEARS_H1_FULL:
                        ya, yb = eng.Y_BOUNDS[y]
                        ry = eng.run_module_sim(b, m1, ya, yb, START_BAL, 2.0, return_trades=True)
                        for t in ry["trades_log"]:
                            t["mod_rank"] = rank
                            y_logs[y].append(t)
                ch1 = eng.sim_v1_account_brain(c_logs, m1_map, START_BAL, 5.4, sizing_mode="OPT1_1X", enable_hard_kill=False, soft_dd_pct=0.0)
                gy = sum(1 for y in eng.YEARS_H1_FULL if eng.sim_v1_account_brain(y_logs[y], m1_map, START_BAL, 1.0, sizing_mode="OPT1_1X", enable_hard_kill=False, soft_dd_pct=0.0)["net_af"] > 0.0)
                lane_combos[lane] = dict(top=top_m, sort_key=(gy, float(ch1["net_af"]), float(ch1["pf"])))
            if not lane_combos:
                continue
            win_lane = max(lane_combos.keys(), key=lambda ln: lane_combos[ln]["sort_key"])
            for rank, (_, row) in enumerate(lane_combos[win_lane]["top"].iterrows(), start=1):
                b = bmap[row["cfg_id"]]
                sel_built.append((rank, b))
                sel_rows.append(dict(
                    diag=diag_name, label=b["label"], lane=b["lane"], mod_rank=rank,
                    module=b["module"], order=b["order"], cfg_id=b["cfg_id"],
                    tr_h1=int(row["tr_h1"]), tr_h2=int(row["tr_h2"]), skips_size=int(row["skips_size"]),
                    pf_h1_2t=row["pf_h1_2t"], pf_h2_2t=row["pf_h2_2t"],
                    h1_full_grn_0t=int(row["h1_full_grn_0t"]), h2_full_grn_0t=int(row["h2_full_grn_0t"]),
                    full10_grn_0t=int(row["full10_grn_0t"]),
                ))

        # Stage 2 portfolio validation at $15k (OPT2_MS25_R8_3G & 2G, 0t & 2t)
        diag_rows: list[dict[str, Any]] = []
        n_syms = len({b["sym"] for _, b in sel_built})
        if sel_built:
            for slp in (0.0, 2.0):
                _, c17_logs, yl = s2.gather_sleeve_logs(sel_built, m1_map, slp)
                for mname in ("OPT2_MS25_R8_3G", "OPT2_MS25_R8_2G"):
                    mkw = s2.MODES[mname]
                    cp17 = eng.sim_v1_account_brain(c17_logs, m1_map, START_BAL, 9.98, return_accepted=True, **mkw)
                    yn, yg = [], []
                    grn10 = so10 = ht_tot = 0
                    for y in eng.YEARS_FULL:
                        yp = eng.sim_v1_account_brain(yl[y], m1_map, START_BAL, 1.0, **mkw)
                        yn.append(float(yp["net_af"]))
                        yg.append(float(yp["total_gain_pct"]))
                        if yp["net_af"] > 0.0:
                            grn10 += 1
                        so10 += int(yp["stopout"])
                        ht_tot += int(yp["hard_total_trips"])
                    fy_tot_pct = 100.0 * sum(yn) / START_BAL
                    c17_final = START_BAL + float(cp17["net_af"])
                    c17_cagr = 100.0 * ((max(c17_final, 1.0) / START_BAL) ** (1.0 / 9.98) - 1.0) if c17_final > 0 else -100.0
                    # Gold/Metals share
                    acc = cp17["accepted"]
                    tot_net = sum(float(t["pnl_af"]) for t in acc)
                    met_net = sum(float(t["pnl_af"]) for t in acc if t["sector"] == "Metals")
                    met_sh = round(100.0 * met_net / tot_net, 1) if abs(tot_net) > 1e-9 else 0.0
                    diag_rows.append(dict(
                        diag=diag_name, mode=mname, dep=START_BAL, slip=slp,
                        n_syms=n_syms, n_sleeves=len(sel_built),
                        tr_17_26=int(cp17["trades"]), pf_full=round(float(cp17["pf"]), 3),
                        pf_h1=round(float(cp17["pf_h1"]), 3), pf_h2=round(float(cp17["pf_h2"]), 3),
                        fy_gain_pct=round(fy_tot_pct, 2), grn10=grn10, so10=so10,
                        worst_yr=eng.YEARS_FULL[int(np.argmin(yg))], worst_pct=round(min(yg), 2),
                        c17_final=round(c17_final, 2), c17_cagr_pct=round(c17_cagr, 2),
                        c17_dd_pct=round(float(cp17["max_dd_pct"]), 2), fy_ht_trips=ht_tot,
                        metals_share_pct=met_sh,
                        max_concurrent_same_sym=int(cp17["max_concurrent_same_sym"]),
                    ))
        return diag_rows, sel_rows
    finally:
        for s, v in orig_caps.items():
            eng.SYMBOL_PROFILES[s]["max_sl_usd"] = v


def main() -> None:
    t0 = time.time()
    print("=== STAGE 2 DIAGNOSTICS (Strictly H1-Causal Appendix) ===", flush=True)
    frames, m1_map = eng.load_all_v1_frames(eng.V1_SYMBOLS)

    df_atr = run_atr_audit(frames)
    df_atr.to_csv(RES_DIR / "v1_6block_atr_audit.csv", index=False, lineterminator="\n")
    print("\n--- Dollar-ATR Inflation vs Section 9.3B MaxDollarStop ---")
    print(df_atr.to_string(index=False))

    all_diag: list[dict[str, Any]] = []
    all_slv: list[dict[str, Any]] = []
    configs = [
        ("DIAG_A_EQ5PCT_CAP750", 750.0, False),
        ("DIAG_B1_MKT_ONLY_SPECCAP", None, True),
        ("DIAG_B2_MKT_ONLY_CAP750", 750.0, True),
    ]
    for dname, cap_ov, mkt_only in configs:
        td = time.time()
        drows, srows = run_one_diag(dname, frames, m1_map, cap_ov, mkt_only)
        all_diag.extend(drows)
        all_slv.extend(srows)
        print(f"\nCompleted {dname} in {time.time() - td:.1f}s ({len(srows)} sleeves)", flush=True)

    df_d = pd.DataFrame(all_diag)
    df_s = pd.DataFrame(all_slv)
    df_d.to_csv(RES_DIR / "v1_6block_stage2_diagnostics.csv", index=False, lineterminator="\n")
    df_s.to_csv(RES_DIR / "v1_6block_stage2_diag_sleeves.csv", index=False, lineterminator="\n")

    print(f"\n=== DIAGNOSTICS SUMMARY ({time.time() - t0:.1f}s) ===")
    if not df_d.empty:
        print(df_d.to_string(index=False))
    print("\n--- Diagnostic Selected Sleeves ---")
    if not df_s.empty:
        print(df_s.to_string(index=False))


if __name__ == "__main__":
    main()
