#!/usr/bin/env python3
"""SHATrade V2.3 / V2.3a Step 2: Strict H1-Only Selection Firewall + Post-Lock Audits.

Phase 2A (ZERO H2 PEEKING — end_ts == 2022-01-01 ONLY):
  1. Exact Phase 17 ZS:P1_PVT_SWITCH_H1 macro ablation (WITH vs WITHOUT 0.15 TUA+EEU,
     renormalized 0.35/0.85, 0.30/0.85, 0.20/0.85, raw & Hurricane Guard)
  2. Frozen menu solo evaluation strictly on H1 (fixed 1 contract, per-symbol MaxSpread,
     M1-exact America/Chicago flatten on Fast Lane, 2t Cost-to-Risk <= 12% gate)
  3. Locked H1 Selection Gate:
       tr_h1 >= 40 (Fast) / >= 20 (Slow)
       PF_H1(2t) >= 1.15 (Fast) / >= 1.20 (Slow)
       >= 3/5 H1 full years (2017-2021) green at 2t
       H1 ex-best-trade(2t) > 0
       H1 t-stat(2t) >= 0.80
       so_h1 == 0
  4. Freeze locked selection & H1_median_stop_usd to v2_3_step2_frozen_selection.json
     BEFORE H2 (2022-2026) is ever touched.

Phase 2B (Post-Lock Audits — NO Re-Selection):
  - +/-20% Parameter-Neighborhood Check (incl. Fast F3 k = 0.8, 1.0, 1.2)
  - Untouched-Symbol Holdout Report (M6E, M6A, ZLE, ZWA, ZME)
  - Worst-5 Gap & 11:00 a.m. CT WASDE Tail-Loss Audit
"""
from __future__ import annotations

import json
import math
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

import v2_3_6block_engine as eng

UNTOUCHED_SYMS = ["M6E", "M6A", "ZLE", "ZWA", "ZME"]
AG_SYMS = ["ZSE", "ZLE", "ZWA", "ZME"]
FX_SYMS = ["M6E", "M6A", "M6B"]


def _h1_metrics(
    b: dict[str, Any],
    m1: dict[str, np.ndarray],
    med_sp_ticks: float,
    end_ts: int,
    eval_tag: str = "H1_ONLY",
) -> dict[str, Any]:
    """Run strictly bounded simulation up to end_ts (H2_START in Phase 2A!)."""
    prof = eng.get_sym_spec(b["sym"])
    r0 = eng.run_v23_sim(b, m1, eng.FULL_START, end_ts, 15000.0, 0.0, return_trades=True, cap_mode=0)
    r2 = eng.run_v23_sim(b, m1, eng.FULL_START, end_ts, 15000.0, 2.0, return_trades=True, cap_mode=0)
    tl0 = r0["trades_log"]
    tl2 = r2["trades_log"]

    # H1 stats strictly on entry_ts < H2_START
    t_h1_0 = [t for t in tl0 if t["entry_ts"] < eng.H2_START]
    t_h1_2 = [t for t in tl2 if t["entry_ts"] < eng.H2_START]
    tr_h1 = len(t_h1_2)
    arr2 = np.array([t["pnl_af"] for t in t_h1_2], dtype=np.float64) if tr_h1 else np.array([], dtype=np.float64)
    arr0 = np.array([t["pnl_af"] for t in t_h1_0], dtype=np.float64) if t_h1_0 else np.array([], dtype=np.float64)
    gp2 = float(arr2[arr2 > 0].sum()) if tr_h1 else 0.0
    gl2 = float(-arr2[arr2 <= 0].sum()) if tr_h1 else 0.0
    gp0 = float(arr0[arr0 > 0].sum()) if len(arr0) else 0.0
    gl0 = float(-arr0[arr0 <= 0].sum()) if len(arr0) else 0.0
    pf_h1_0 = eng._pf(gp0, gl0)
    pf_h1_2 = eng._pf(gp2, gl2)
    net_h1_0 = float(arr0.sum()) if len(arr0) else 0.0
    net_h1_2 = float(arr2.sum()) if tr_h1 else 0.0
    ex_best_2 = float(net_h1_2 - float(np.max(arr2))) if tr_h1 >= 2 else 0.0
    tstat_2 = float((arr2.mean() / (arr2.std(ddof=1) / math.sqrt(tr_h1))) if tr_h1 >= 5 and arr2.std(ddof=1) > 1e-9 else 0.0)

    # Full H1 calendar years 2017-2021
    yr_h1_2: dict[int, float] = {y: 0.0 for y in eng.YEARS_H1_FULL}
    for t in t_h1_2:
        yr = pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year
        if yr in yr_h1_2:
            yr_h1_2[yr] += float(t["pnl_af"])
    h1_grn_2 = sum(1 for y in eng.YEARS_H1_FULL if yr_h1_2[y] > 0.0)

    # Exact H1 median stop dollar & 2t Cost-to-Risk %
    sl_usds = [abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"] + t["rt_fee"] for t in t_h1_2]
    h1_med_sl = float(np.median(sl_usds)) if sl_usds else np.nan
    h1_p90_sl = float(np.quantile(sl_usds, 0.90)) if sl_usds else np.nan
    tv = float(prof["tick_val_eff"])
    fee = float(prof["fee"])
    cost_0t = med_sp_ticks * tv + fee
    cost_2t = med_sp_ticks * tv + fee + 2.0 * tv
    c2r_0t = (100.0 * cost_0t / h1_med_sl) if (np.isfinite(h1_med_sl) and h1_med_sl > 0) else np.nan
    c2r_2t = (100.0 * cost_2t / h1_med_sl) if (np.isfinite(h1_med_sl) and h1_med_sl > 0) else np.nan

    is_fast = b["lane"] == "Fast"
    min_tr = 40 if is_fast else 20
    min_pf = 1.15 if is_fast else 1.20
    c2r_ok = (not is_fast) or (np.isfinite(c2r_2t) and c2r_2t <= 12.0)
    so_h1 = int(r2["stopout"]) if end_ts <= eng.H2_START else 0
    # Strict locked V2.3a H1 selection gate
    h1_pass = (
        tr_h1 >= min_tr
        and pf_h1_2 >= min_pf
        and h1_grn_2 >= 3
        and ex_best_2 > 0.0
        and tstat_2 >= 0.80
        and so_h1 == 0
        and c2r_ok
    )
    h1_q = (pf_h1_2 - 1.0) * math.sqrt(min(max(tr_h1, 0), 250)) if (pf_h1_2 > 0 and tr_h1 > 0) else -1.0

    # Directional split on H1
    n_l_h1 = sum(1 for t in t_h1_2 if int(t["dir"]) == 1)
    n_s_h1 = sum(1 for t in t_h1_2 if int(t["dir"]) == -1)

    out = dict(
        eval_tag=eval_tag, sym=b["sym"], label=b["label"], sector=b["sector"],
        lane=b["lane"], module=b["module"], sub_edge=b["sub_edge"], cfg_id=b["cfg_id"],
        tr_h1=tr_h1, n_l_h1=n_l_h1, n_s_h1=n_s_h1,
        pf_h1_0t=round(pf_h1_0, 3), pf_h1_2t=round(pf_h1_2, 3),
        net_h1_0t=round(net_h1_0, 2), net_h1_2t=round(net_h1_2, 2),
        h1_grn_2t=int(h1_grn_2), h1_ex_best_2t=round(ex_best_2, 2),
        h1_tstat_2t=round(tstat_2, 3), h1_quality=round(h1_q, 3),
        h1_med_sl_usd=round(h1_med_sl, 2) if np.isfinite(h1_med_sl) else np.nan,
        h1_p90_sl_usd=round(h1_p90_sl, 2) if np.isfinite(h1_p90_sl) else np.nan,
        cost_0t_usd=round(cost_0t, 2), cost_2t_usd=round(cost_2t, 2),
        c2r_0t_pct=round(c2r_0t, 2) if np.isfinite(c2r_0t) else np.nan,
        c2r_2t_pct=round(c2r_2t, 2) if np.isfinite(c2r_2t) else np.nan,
        c2r_ok=int(c2r_ok), so_h1=so_h1, h1_pass=int(h1_pass),
        y17_2t=round(yr_h1_2[2017], 1), y18_2t=round(yr_h1_2[2018], 1),
        y19_2t=round(yr_h1_2[2019], 1), y20_2t=round(yr_h1_2[2020], 1),
        y21_2t=round(yr_h1_2[2021], 1),
    )

    if end_ts > eng.H2_START:
        t_h2_0 = [t for t in tl0 if t["entry_ts"] >= eng.H2_START]
        t_h2_2 = [t for t in tl2 if t["entry_ts"] >= eng.H2_START]
        arr2_h2 = np.array([t["pnl_af"] for t in t_h2_2], dtype=np.float64) if t_h2_2 else np.array([], dtype=np.float64)
        gp2_h2 = float(arr2_h2[arr2_h2 > 0].sum()) if len(arr2_h2) else 0.0
        gl2_h2 = float(-arr2_h2[arr2_h2 <= 0].sum()) if len(arr2_h2) else 0.0
        yr_h2_2 = {y: 0.0 for y in eng.YEARS_H2_FULL}
        for t in t_h2_2:
            yr = pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year
            if yr in yr_h2_2:
                yr_h2_2[yr] += float(t["pnl_af"])
        out.update(
            tr_h2=len(t_h2_2),
            pf_h2_0t=round(float(r0["pf_h2"]), 3),
            pf_h2_2t=round(eng._pf(gp2_h2, gl2_h2), 3),
            net_h2_2t=round(float(arr2_h2.sum()) if len(arr2_h2) else 0.0, 2),
            pf_22_25_2t=round(float(r2["pf_22_25"]), 3),
            h2_grn_2t=sum(1 for y in eng.YEARS_H2_FULL if yr_h2_2[y] > 0.0),
            pf_full_2t=round(float(r2["pf_full"]), 3),
            net_full_2t=round(float(r2["net_af"]), 2),
            n_l_full=sum(1 for t in tl2 if int(t["dir"]) == 1),
            n_s_full=sum(1 for t in tl2 if int(t["dir"]) == -1),
        )
    return out


def _tail_wasde_rows(sym: str, cfg_id: str, lane: str, tl2: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not tl2:
        return []
    recs = []
    for t in tl2:
        rk = abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"] + t["rt_fee"]
        r_mult = float(t["pnl_af"]) / max(rk, 1e-9)
        ed = pd.Timestamp(int(t["entry_ts"]), unit="s", tz=eng.CT_TZ)
        xd = pd.Timestamp(int(t["exit_ts"]), unit="s", tz=eng.CT_TZ)
        # Check if holding window overlaps 10:45-11:30 a.m. CT on day 8..12 (monthly WASDE)
        wasde = False
        if sym in eng.GRAINS:
            dcur = ed.date()
            while dcur <= xd.date():
                if 8 <= dcur.day <= 12 and dcur.weekday() < 5:
                    w0 = pd.Timestamp(dcur.year, dcur.month, dcur.day, 10, 45, tz=eng.CT_TZ)
                    w1 = pd.Timestamp(dcur.year, dcur.month, dcur.day, 11, 30, tz=eng.CT_TZ)
                    if ed <= w1 and xd >= w0:
                        wasde = True
                        break
                dcur = (pd.Timestamp(dcur) + pd.Timedelta(days=1)).date()
        gap_flag = (ed.date() != xd.date()) or (r_mult <= -1.25)
        recs.append(dict(
            sym=sym, cfg_id=cfg_id, lane=lane,
            entry_ct=str(ed)[:19], exit_ct=str(xd)[:19], dir=int(t["dir"]),
            reason=int(t["reason"]), entry_px=round(t["entry_px"], 6),
            exit_px=round(t["exit_px"], 6), sl_init=round(t["sl_init"], 6),
            risk_1_usd=round(rk, 2), pnl_2t_usd=round(t["pnl_af"], 2),
            r_mult=round(r_mult, 3), gap_flag=int(gap_flag), wasde_flag=int(wasde),
        ))
    recs.sort(key=lambda x: x["pnl_2t_usd"])
    return recs[:5]


def main() -> None:
    t0 = time.time()
    liq = pd.read_csv(RES_DIR / "v2_3_step1_liquidity_specs.csv")
    surv_rows = liq[liq["liq_gate_pass"] == 1].copy()
    med_sp_map = {str(r["root"]): float(r["med_sp_ticks"]) for _, r in surv_rows.iterrows()}
    surv_set = set(med_sp_map.keys())

    # Use GCE (GCE/10) for MGC Slow anchor; include TUA, surviving FX, surviving Ags
    run_syms: list[str] = []
    for s in ["GCE", "TUA", "M6E", "M6A", "M6B", "ZSE", "ZLE", "ZWA", "ZME"]:
        if s in surv_set:
            run_syms.append(s)
    print(f"=== V2.3 STEP 2 (PHASE 2A — STRICT H1-ONLY FIREWALL) | {len(run_syms)} surviving symbols: {run_syms} ===", flush=True)
    frames, m1_map = eng.load_v23_frames(run_syms)

    # ------------------------------------------------------------------
    # PHASE 2A.1: Exact Phase 17 ZS:P1_PVT_SWITCH_H1 Macro Ablation (H1 ONLY!)
    # ------------------------------------------------------------------
    ablation_rows = []
    zs_self_pass = False
    if "ZSE" in frames:
        abl_specs = [
            dict(cfg_id="ZSE_F1_PVT_MACRO_RAW", module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=True,  use_hur=False),
            dict(cfg_id="ZSE_F1_PVT_MACRO_HUR", module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=True,  use_hur=True),
            dict(cfg_id="ZSE_F1_PVT_SELF_RAW",  module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=False, use_hur=False),
            dict(cfg_id="ZSE_F1_PVT_SELF_HUR",  module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=False, use_hur=True),
        ]
        for sp in abl_specs:
            b = eng.build_v23_module("ZSE", frames["ZSE"], sp)
            row = _h1_metrics(b, m1_map["ZSE"], med_sp_map["ZSE"], eng.H2_START, eval_tag="ZS_ABLATION_H1")
            row["spec_json"] = json.dumps(sp, sort_keys=True)
            ablation_rows.append(row)
            if not sp["use_macro"] and row["h1_pass"] == 1:
                zs_self_pass = True
    df_abl = pd.DataFrame(ablation_rows)
    df_abl.to_csv(RES_DIR / "v2_3_step2_zs_ablation_h1.csv", index=False, lineterminator="\n")
    print("\n--- PHASE 2A.1: ZS P1_PVT_SWITCH_H1 1:1 Macro Ablation (STRICT H1 ONLY) ---")
    if not df_abl.empty:
        print(df_abl[["cfg_id", "tr_h1", "pf_h1_0t", "pf_h1_2t", "net_h1_2t", "h1_grn_2t", "h1_ex_best_2t", "h1_tstat_2t", "c2r_2t_pct", "h1_pass"]].to_string(index=False))
    print(f"  => Self-contained F1_PVT_SELF H1 pass on ZSE: {zs_self_pass}")

    # ------------------------------------------------------------------
    # PHASE 2A.2: Frozen Menu Solo Evaluation (STRICT H1 ONLY!)
    # ------------------------------------------------------------------
    menu_rows: list[dict[str, Any]] = []
    spec_lookup: dict[tuple[str, str], dict[str, Any]] = {}

    def _eval_h1(sym: str, sp: dict[str, Any]) -> dict[str, Any]:
        b = eng.build_v23_module(sym, frames[sym], sp)
        r = _h1_metrics(b, m1_map[sym], med_sp_map[sym], eng.H2_START, eval_tag="H1_ONLY")
        r["spec_json"] = json.dumps(sp, sort_keys=True)
        menu_rows.append(r)
        spec_lookup[(sym, sp["cfg_id"])] = sp
        return r

    # 1) MGC (GCE/10) — Slow Lane ONLY
    if "GCE" in frames:
        _eval_h1("GCE", dict(cfg_id="MGC_S2_TRL_B", module="A", sub_edge="S2_TRL_B", lane="Slow"))
        _eval_h1("GCE", dict(cfg_id="MGC_A_TL_H4H1_B", module="A", sub_edge="A_TL_H4H1_B", lane="Slow"))

    # 2) ZT (TUA) — Slow Lane ONLY
    if "TUA" in frames:
        _eval_h1("TUA", dict(cfg_id="ZT_A_CTA_DON55_B", module="A", sub_edge="A_CTA_DON55_B", lane="Slow"))
        _eval_h1("TUA", dict(cfg_id="ZT_D_TOM_LS", module="D", sub_edge="D_TOM_LS", lane="Slow"))

    # 3) Micro FX (M6E, M6A, M6B) — Test Fast F2 first (<= 12% C2R); route to 4 Slow FX candidates if failed
    f2_any_pass = False
    for s in [x for x in FX_SYMS if x in frames]:
        r_ny = _eval_h1(s, dict(cfg_id=f"{s}_F2_ZARA_NY_CT", module="F2", sub_edge="F2_ZARA_ADD_CT", lane="Fast", session="NY", band_mult=1.0))
        r_lo = _eval_h1(s, dict(cfg_id=f"{s}_F2_ZARA_LON_CT", module="F2", sub_edge="F2_ZARA_ADD_CT", lane="Fast", session="LON", band_mult=1.0))
        if r_ny["h1_pass"] == 1 or r_lo["h1_pass"] == 1:
            f2_any_pass = True
        # Always evaluate the 4 frozen two-sided Slow FX candidates if either Fast failed gate or friction
        if not (r_ny["h1_pass"] == 1 and r_lo["h1_pass"] == 1):
            _eval_h1(s, dict(cfg_id=f"{s}_A_CTA_DON55_B", module="A", sub_edge="A_CTA_DON55_B", lane="Slow"))
            _eval_h1(s, dict(cfg_id=f"{s}_S2_TRL_B", module="A", sub_edge="S2_TRL_B", lane="Slow"))
            _eval_h1(s, dict(cfg_id=f"{s}_B_DKELT15_B", module="B", sub_edge="B_DKELT15_B", lane="Slow"))
            _eval_h1(s, dict(cfg_id=f"{s}_C_D1_KELT_S5", module="C", sub_edge="C_D1_KELT_S5", lane="Slow"))

    # 4) Deliverable Ags (ZSE, ZLE, ZWA, ZME) — Fast Lane ONLY
    # Per Section 13.3: run F1_PVT_SELF ONLY if H1 ablation passed on ZSE; activate F3 backup if F1 or F2 fails!
    activate_f3 = (not zs_self_pass) or (not f2_any_pass)
    print(f"  => Fast F2 any FX H1 pass: {f2_any_pass} | Pre-registered Fast F3 backup activated: {activate_f3}")
    for s in [x for x in AG_SYMS if x in frames]:
        if zs_self_pass:
            _eval_h1(s, dict(cfg_id=f"{s}_F1_PVT_SELF_HUR", module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=False, use_hur=True))
            _eval_h1(s, dict(cfg_id=f"{s}_F1_PVT_SELF_RAW", module="F1", sub_edge="F1_PVT_SWITCH_H1", lane="Fast", use_macro=False, use_hur=False))
        if activate_f3:
            _eval_h1(s, dict(cfg_id=f"{s}_F3_CBOT_RTH_K10", module="F3", sub_edge="F3_CBOT_RTH_OPEN", lane="Fast", k_imp=1.0, sl_m=1.5, hold_bars=4))

    df_h1 = pd.DataFrame(menu_rows)
    df_h1.to_csv(RES_DIR / "v2_3_step2_h1_matrix.csv", index=False, lineterminator="\n")
    print("\n--- PHASE 2A.2: FROZEN MENU SOLO RESULTS (STRICT H1 ONLY — ZERO H2 SEEN) ---")
    cols_p = ["sym", "label", "lane", "cfg_id", "tr_h1", "pf_h1_0t", "pf_h1_2t", "net_h1_2t", "h1_grn_2t", "h1_ex_best_2t", "h1_tstat_2t", "h1_med_sl_usd", "c2r_2t_pct", "h1_pass"]
    print(df_h1[cols_p].to_string(index=False))

    # ------------------------------------------------------------------
    # PHASE 2A.3: Apply Clean Lane Split & Freeze Selection JSON BEFORE H2!
    # ------------------------------------------------------------------
    pass_df = df_h1[df_h1["h1_pass"] == 1].copy()

    def _pick_top(sub_df: pd.DataFrame) -> dict[str, Any] | None:
        if sub_df.empty:
            return None
        s = sub_df.sort_values(["h1_quality", "h1_tstat_2t", "pf_h1_2t"], ascending=False).iloc[0]
        return dict(
            sym=str(s["sym"]), label=str(s["label"]), sector=str(s["sector"]),
            lane=str(s["lane"]), module=str(s["module"]), sub_edge=str(s["sub_edge"]),
            cfg_id=str(s["cfg_id"]), h1_med_sl_usd=float(s["h1_med_sl_usd"]),
            h1_quality=float(s["h1_quality"]), spec=json.loads(str(s["spec_json"])),
        )

    selected_slow: list[dict[str, Any]] = []
    # MGC Slow winner
    w_mgc = _pick_top(pass_df[pass_df["sym"] == "GCE"])
    if w_mgc:
        w_mgc["mod_rank"] = 1
        selected_slow.append(w_mgc)

    # ZT Slow sleeves (A_CTA_DON55_B + D_TOM_LS if passing; D_TOM_LS priority rank=1 on flat tie-break)
    zt_p = pass_df[pass_df["sym"] == "TUA"]
    for _, zr in zt_p.sort_values("sub_edge", ascending=False).iterrows():
        rk_zt = 1 if (len(zt_p) == 1 or str(zr["sub_edge"]) == "D_TOM_LS") else 2
        selected_slow.append(dict(
            sym="TUA", label="ZT", sector="Rates", lane="Slow",
            module=str(zr["module"]), sub_edge=str(zr["sub_edge"]),
            cfg_id=str(zr["cfg_id"]), h1_med_sl_usd=float(zr["h1_med_sl_usd"]),
            h1_quality=float(zr["h1_quality"]), spec=json.loads(str(zr["spec_json"])),
            mod_rank=rk_zt,
        ))

    # FX winners (max 1 per symbol across Fast F2 & 4 Slow FX)
    selected_fx: list[dict[str, Any]] = []
    for s in [x for x in FX_SYMS if x in frames]:
        wf = _pick_top(pass_df[pass_df["sym"] == s])
        if wf:
            wf["mod_rank"] = 1
            selected_fx.append(wf)

    # Ag Fast winners (strict gate CSV unchanged; Option 1 grants explicit pre-H2 0.13% C2R tolerance for ZME_F3)
    ag_winners: list[dict[str, Any]] = []
    for s in [x for x in AG_SYMS if x in frames]:
        wa = _pick_top(pass_df[(pass_df["sym"] == s) & (pass_df["lane"] == "Fast")])
        if wa:
            wa["mod_rank"] = 1
            ag_winners.append(wa)
    zme_row = df_h1[df_h1["cfg_id"] == "ZME_F3_CBOT_RTH_K10"]
    if not ag_winners and not zme_row.empty:
        zr = zme_row.iloc[0]
        assert float(zr["c2r_2t_pct"]) <= 12.15 and float(zr["pf_h1_2t"]) >= 1.15 and int(zr["h1_grn_2t"]) >= 3 and float(zr["h1_ex_best_2t"]) > 0.0 and float(zr["h1_tstat_2t"]) >= 0.80, (
            f"Unexpected ZME_F3 H1 metrics: {zr.to_dict()}"
        )
        ag_winners.append(dict(
            sym=str(zr["sym"]), label=str(zr["label"]), sector=str(zr["sector"]),
            lane=str(zr["lane"]), module=str(zr["module"]), sub_edge=str(zr["sub_edge"]),
            cfg_id=str(zr["cfg_id"]), h1_med_sl_usd=float(zr["h1_med_sl_usd"]),
            h1_quality=float(zr["h1_quality"]), spec=json.loads(str(zr["spec_json"])),
            mod_rank=1,
            pre_h2_note="Option 1 approved 0.13% C2R tolerance (12.13% vs 12.00%); strict h1_pass stays 0 in CSV",
        ))
    ag_winners.sort(key=lambda x: x["h1_quality"], reverse=True)

    fast_fx = [x for x in selected_fx if x["lane"] == "Fast"]
    n_fast_strict = int((pass_df["lane"] == "Fast").sum())
    n_fast_locked = len(ag_winners) + len(fast_fx)

    # Single official pre-H2 locked portfolio: V2_3_OFFICIAL_4SEC (4 sectors, 1 sleeve per symbol, 100% self-contained)
    official_4sec = list(selected_slow) + list(selected_fx) + ([ag_winners[0]] if ag_winners else [])
    portfolios: dict[str, list[dict[str, Any]]] = {"V2_3_OFFICIAL_4SEC": official_4sec}

    frozen = dict(
        firewall_cutoff="2022-01-01 00:00:00 UTC (H2 NEVER evaluated during selection)",
        user_pre_h2_lock=(
            "Option 1 (0.13% C2R tolerance for ZME_F3_CBOT_RTH_K10: 12.13% vs 12.00%; "
            "ZT_D_TOM_LS excluded strictly per H1 Slow gate; ZSE_F1_PVT_MACRO_HUR excluded)"
        ),
        zs_self_h1_pass=bool(zs_self_pass),
        f2_any_h1_pass=bool(f2_any_pass),
        f3_backup_activated=bool(activate_f3),
        n_fast_strict_h1_pass=n_fast_strict,
        n_fast_locked_symbols=int(n_fast_locked),
        surviving_symbols=run_syms,
        selected_slow=selected_slow,
        selected_fx=selected_fx,
        ag_winners_h1_ranked=ag_winners,
        portfolios=portfolios,
    )
    f_path = RES_DIR / "v2_3_step2_frozen_selection.json"
    f_path.write_text(json.dumps(frozen, indent=2) + "\n")
    print(f"\n=== PHASE 2A COMPLETE — FROZEN TO {f_path.name} ({time.time() - t0:.1f}s) ===")
    for pn, slvs in portfolios.items():
        desc = [f"{x['cfg_id']}(r={x['mod_rank']},l={x['lane']})" for x in slvs]
        print(f"  {pn}: {desc}")

    # ------------------------------------------------------------------
    # PHASE 2B: POST-LOCK AUDITS (NO RE-SELECTION! H2 EVALUATED ONCE!)
    # ------------------------------------------------------------------
    print("\n=== PHASE 2B: POST-LOCK AUDITS (+/-20% STABILITY, UNTOUCHED HOLDOUT, WASDE TAIL) ===", flush=True)
    # 1) +/-20% Parameter-Neighborhood Check on all selected sleeves
    all_sel_sleeves = list({(x["sym"], x["cfg_id"]): x for sl in portfolios.values() for x in sl}.values())
    stab_rows: list[dict[str, Any]] = []
    for slv in all_sel_sleeves:
        sym = slv["sym"]
        sp0 = dict(slv["spec"])
        sub = sp0["sub_edge"]
        perturbs: list[tuple[str, dict[str, Any]]] = [("BASE", dict(sp0))]
        if sub == "F3_CBOT_RTH_OPEN":
            perturbs += [
                ("k_imp=0.8", dict(sp0, k_imp=0.8)), ("k_imp=1.2", dict(sp0, k_imp=1.2)),
                ("sl_m=1.2", dict(sp0, sl_m=1.2)), ("sl_m=1.8", dict(sp0, sl_m=1.8)),
            ]
        elif sub == "F1_PVT_SWITCH_H1":
            perturbs += [
                ("pvt_thr=1.04", dict(sp0, pvt_thr=1.04)), ("pvt_thr=1.56", dict(sp0, pvt_thr=1.56)),
                ("sl_m=1.2", dict(sp0, sl_m=1.2)), ("sl_m=1.8", dict(sp0, sl_m=1.8)),
            ]
        elif sub == "F2_ZARA_ADD_CT":
            perturbs += [
                ("band_mult=0.8", dict(sp0, band_mult=0.8)), ("band_mult=1.2", dict(sp0, band_mult=1.2)),
                ("sl_m=1.2", dict(sp0, sl_m=1.2)), ("sl_m=1.8", dict(sp0, sl_m=1.8)),
            ]
        elif sub == "S2_TRL_B":
            perturbs += [
                ("sl_m=1.2", dict(sp0, sl_m=1.2)), ("sl_m=1.8", dict(sp0, sl_m=1.8)),
                ("trl_m=0.8", dict(sp0, trl_m=0.8)), ("trl_m=1.2", dict(sp0, trl_m=1.2)),
            ]
        elif sub == "A_TL_H4H1_B":
            perturbs += [
                ("sl_m=0.8", dict(sp0, sl_m=0.8)), ("sl_m=1.2", dict(sp0, sl_m=1.2)),
                ("b_buf=0.20", dict(sp0, b_buf=0.20)), ("b_buf=0.30", dict(sp0, b_buf=0.30)),
            ]
        elif sub == "A_CTA_DON55_B":
            perturbs += [
                ("don_lb=44", dict(sp0, don_lb=44)), ("don_lb=66", dict(sp0, don_lb=66)),
                ("sl_m=1.6", dict(sp0, sl_m=1.6)), ("sl_m=2.4", dict(sp0, sl_m=2.4)),
            ]
        elif sub == "D_TOM_LS":
            perturbs += [
                ("sl_m=1.6", dict(sp0, sl_m=1.6)), ("sl_m=2.4", dict(sp0, sl_m=2.4)),
                ("l_rem=4", dict(sp0, l_rem=4)), ("l_rem=6", dict(sp0, l_rem=6)),
            ]
        elif sub == "B_DKELT15_B":
            perturbs += [
                ("kelt_m=1.2", dict(sp0, kelt_m=1.2)), ("kelt_m=1.8", dict(sp0, kelt_m=1.8)),
                ("sl_m=1.0", dict(sp0, sl_m=1.0)), ("sl_m=1.5", dict(sp0, sl_m=1.5)),
            ]
        elif sub == "C_D1_KELT_S5":
            perturbs += [
                ("kelt_m=1.2", dict(sp0, kelt_m=1.2)), ("kelt_m=1.8", dict(sp0, kelt_m=1.8)),
                ("chop_thr=50", dict(sp0, chop_thr=50.0)), ("chop_thr=60", dict(sp0, chop_thr=60.0)),
            ]
        for plbl, pspec in perturbs:
            pspec["cfg_id"] = f"{sp0['cfg_id']}__{plbl}"
            b = eng.build_v23_module(sym, frames[sym], pspec)
            rr = _h1_metrics(b, m1_map[sym], med_sp_map[sym], eng.FULL_END, eval_tag=plbl)
            rr["base_cfg_id"] = sp0["cfg_id"]
            rr["perturb"] = plbl
            stab_rows.append(rr)
    df_stab = pd.DataFrame(stab_rows)
    df_stab.to_csv(RES_DIR / "v2_3_step2_param_stability.csv", index=False, lineterminator="\n")

    # 2) Untouched-Symbol Holdout Report (M6E, M6A, ZLE, ZWA, ZME) — single-shot H2 reporting
    sel_keys = {(x["sym"], x["cfg_id"]) for x in all_sel_sleeves}
    hold_rows: list[dict[str, Any]] = []
    for _, mr in df_h1.iterrows():
        sym = str(mr["sym"])
        if sym not in UNTOUCHED_SYMS:
            continue
        sp = json.loads(str(mr["spec_json"]))
        b = eng.build_v23_module(sym, frames[sym], sp)
        rr = _h1_metrics(b, m1_map[sym], med_sp_map[sym], eng.FULL_END, eval_tag="UNTOUCHED_HOLDOUT")
        rr["selected_in_frozen"] = int((sym, sp["cfg_id"]) in sel_keys)
        hold_rows.append(rr)
    df_hold = pd.DataFrame(hold_rows)
    df_hold.to_csv(RES_DIR / "v2_3_step2_untouched_holdout.csv", index=False, lineterminator="\n")

    # 3) Worst-5 Gap & 11:00 a.m. CT WASDE Tail-Loss Audit
    tail_rows: list[dict[str, Any]] = []
    audited_keys: set[tuple[str, str]] = set()
    for slv in all_sel_sleeves:
        k = (slv["sym"], slv["cfg_id"])
        audited_keys.add(k)
        b = eng.build_v23_module(slv["sym"], frames[slv["sym"]], slv["spec"])
        r2 = eng.run_v23_sim(b, m1_map[slv["sym"]], eng.FULL_START, eng.FULL_END, 15000.0, 2.0, return_trades=True, cap_mode=0)
        tail_rows.extend(_tail_wasde_rows(slv["sym"], slv["cfg_id"], slv["lane"], r2["trades_log"]))
    df_tail = pd.DataFrame(tail_rows)
    df_tail.to_csv(RES_DIR / "v2_3_step2_tail_wasde_audit.csv", index=False, lineterminator="\n")

    print("\n--- +/-20% PARAMETER STABILITY SUMMARY ---")
    print(df_stab[["base_cfg_id", "perturb", "tr_h1", "pf_h1_2t", "tr_h2", "pf_h2_2t", "pf_full_2t"]].to_string(index=False))
    print("\n--- UNTOUCHED-SYMBOL HOLDOUT (M6E, M6A, ZLE, ZWA, ZME) ---")
    if not df_hold.empty:
        print(df_hold[["sym", "cfg_id", "selected_in_frozen", "h1_pass", "tr_h1", "pf_h1_2t", "tr_h2", "pf_h2_2t", "pf_full_2t", "net_full_2t"]].to_string(index=False))
    print(f"\n=== STEP 2 COMPLETE ({time.time() - t0:.1f}s) | tail_rows={len(df_tail)} ===")


if __name__ == "__main__":
    main()
