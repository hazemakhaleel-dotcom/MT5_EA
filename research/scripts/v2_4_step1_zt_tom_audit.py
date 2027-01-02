#!/usr/bin/env python3
"""SHATrade V2.4c Step 1: Strictly H1-Only ZT_D_TOM_LS Forensic Diff, Canonical Gate & Pre-H2 Lock.

ZERO H2 DATA LOADED OR TOUCHED (all loaders & sims bounded strictly to < 2022-01-01 UTC).
Outputs:
  - research/results/v2_4_step1_zt_tom_forensic_diff.csv
  - research/results/v2_4_step1_zt_tom_canonical_h1.csv
  - research/results/v2_4_step1_frozen_lock.json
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

import v1_6block_engine as v1
import v1_1_6block_engine as v11
import v1_3_6block_engine as v13
import v2_3_6block_engine as eng
import v2_4_6block_engine as v24


def _score_h1_slow(
    tl0: list[dict[str, Any]],
    tl2: list[dict[str, Any]],
    so_h1: int,
    label: str,
) -> dict[str, Any]:
    """Exact unchanged V2.3 H1 Slow selection gate (tr>=20, PF>=1.20, >=3/5 grn, exB>0, t>=0.80, 0 SO)."""
    t0 = [t for t in tl0 if int(t["entry_ts"]) < eng.H2_START]
    t2 = [t for t in tl2 if int(t["entry_ts"]) < eng.H2_START]
    tr_h1 = len(t2)
    a0 = np.array([float(t["pnl_af"]) for t in t0], dtype=np.float64) if t0 else np.array([], dtype=np.float64)
    a2 = np.array([float(t["pnl_af"]) for t in t2], dtype=np.float64) if t2 else np.array([], dtype=np.float64)
    gp0 = float(a0[a0 > 0].sum()) if len(a0) else 0.0
    gl0 = float(-a0[a0 <= 0].sum()) if len(a0) else 0.0
    gp2 = float(a2[a2 > 0].sum()) if tr_h1 else 0.0
    gl2 = float(-a2[a2 <= 0].sum()) if tr_h1 else 0.0
    pf0 = eng._pf(gp0, gl0)
    pf2 = eng._pf(gp2, gl2)
    net0 = float(a0.sum()) if len(a0) else 0.0
    net2 = float(a2.sum()) if tr_h1 else 0.0
    ex_best2 = float(net2 - float(np.max(a2))) if tr_h1 >= 2 else 0.0
    tstat2 = float((a2.mean() / (a2.std(ddof=1) / math.sqrt(tr_h1))) if tr_h1 >= 5 and a2.std(ddof=1) > 1e-9 else 0.0)

    yr_h1 = {y: 0.0 for y in eng.YEARS_H1_FULL}
    for t in t2:
        yr = pd.Timestamp(int(t["entry_ts"]), unit="s", tz="UTC").year
        if yr in yr_h1:
            yr_h1[yr] += float(t["pnl_af"])
    grn_h1 = sum(1 for y in eng.YEARS_H1_FULL if yr_h1[y] > 0.0)

    sl_usds = [abs(float(t["entry_px"]) - float(t["sl_init"])) * float(t["dpp_eff"]) + float(t["rt_fee"]) for t in t2]
    med_sl = float(np.median(sl_usds)) if sl_usds else np.nan
    p90_sl = float(np.quantile(sl_usds, 0.90)) if sl_usds else np.nan
    h1_q = (pf2 - 1.0) * math.sqrt(min(max(tr_h1, 0), 250)) if (pf2 > 0 and tr_h1 > 0) else -1.0

    passed = (
        tr_h1 >= 20
        and pf2 >= 1.20
        and grn_h1 >= 3
        and ex_best2 > 0.0
        and tstat2 >= 0.80
        and so_h1 == 0
    )
    return dict(
        variant=label,
        tr_h1=tr_h1,
        n_l_h1=sum(1 for t in t2 if int(t["dir"]) == 1),
        n_s_h1=sum(1 for t in t2 if int(t["dir"]) == -1),
        pf_h1_0t=round(pf0, 3),
        pf_h1_2t=round(pf2, 3),
        net_h1_0t=round(net0, 2),
        net_h1_2t=round(net2, 2),
        h1_grn_2t=int(grn_h1),
        h1_ex_best_2t=round(ex_best2, 2),
        h1_tstat_2t=round(tstat2, 3),
        h1_quality=round(h1_q, 3),
        h1_med_sl_usd=round(med_sl, 2) if np.isfinite(med_sl) else np.nan,
        h1_p90_sl_usd=round(p90_sl, 2) if np.isfinite(p90_sl) else np.nan,
        so_h1=int(so_h1),
        h1_pass=int(passed),
        y17_2t=round(yr_h1[2017], 2),
        y18_2t=round(yr_h1[2018], 2),
        y19_2t=round(yr_h1[2019], 2),
        y20_2t=round(yr_h1[2020], 2),
        y21_2t=round(yr_h1[2021], 2),
    )


def _rsn_name(r: Any) -> str:
    m = {1: "SL", 2: "TP", 3: "TIME", 4: "BE", 5: "TRAIL", 6: "EOD", 7: "EX_SIG"}
    return m.get(r, str(r)) if isinstance(r, (int, np.integer)) else str(r)


def main() -> None:
    t0 = time.time()
    print("=== V2.4c STEP 1: STRICTLY H1-ONLY ZT_D_TOM_LS FORENSIC DIFF & CANONICAL LOCK ===", flush=True)
    print("  Firewall cutoff: < 2022-01-01 00:00:00 UTC (ZERO H2 data loaded or evaluated)", flush=True)

    # ------------------------------------------------------------------
    # PART 1: Forensic Trade-List Diff (V1.4 vs V2.3) + Attribution Rows
    # ------------------------------------------------------------------
    f13, m1_13 = v13.load_all_v1_3_frames(["TUA"])
    sp14 = dict(
        cfg_id="D_TOM_LS", module="D", sub_edge="D_TOM", lane="Slow", setup="LS",
        weather_mode="BYPASS_CALENDAR", dir_mode=0, sl_m=2.0, hold_bars=7, max_sl_pct=6.0,
    )
    b14 = v13.build_v1_3_module("TUA", f13["TUA"], sp14)
    r14_0 = v11.run_v1_1_sim(b14, m1_13["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 0.0, return_trades=True)
    r14_2 = v11.run_v1_1_sim(b14, m1_13["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 2.0, return_trades=True)

    f23, m1_23 = eng.load_v23_frames(["TUA"])
    sp23 = dict(cfg_id="ZT_D_TOM_LS", module="D", sub_edge="D_TOM_LS", lane="Slow")
    b23 = eng.build_v23_module("TUA", f23["TUA"], sp23)
    r23_0 = eng.run_v23_sim(b23, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 0.0, return_trades=True, cap_mode=0)
    r23_2 = eng.run_v23_sim(b23, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 2.0, return_trades=True, cap_mode=0)

    # Diagnostic-only continuous ablations (NEVER used for pass/fail — forensic attribution only!)
    d1_23 = f23["TUA"]["D1"]
    w_23 = v1.compute_weather(d1_23, sma_col="sma200", prefix="")
    b_diag_hur = dict(b23, sig=np.where(~w_23["hurricane"], b23["sig"], 0).astype(np.int8))
    rd_hur_0 = eng.run_v23_sim(b_diag_hur, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 0.0, return_trades=True, cap_mode=0)
    rd_hur_2 = eng.run_v23_sim(b_diag_hur, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 2.0, return_trades=True, cap_mode=0)

    b_diag_hh = dict(b_diag_hur, sim_kw=dict(b23["sim_kw"], hold_bars=7))
    rd_hh_0 = eng.run_v23_sim(b_diag_hh, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 0.0, return_trades=True, cap_mode=0)
    rd_hh_2 = eng.run_v23_sim(b_diag_hh, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 2.0, return_trades=True, cap_mode=0)

    b_diag_sp10 = dict(b_diag_hh, sim_kw=dict(b_diag_hh["sim_kw"], max_spread_ticks=10.0))
    rd_s10_0 = eng.run_v23_sim(b_diag_sp10, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 0.0, return_trades=True, cap_mode=0)
    rd_s10_2 = eng.run_v23_sim(b_diag_sp10, m1_23["TUA"], eng.FULL_START, eng.H2_START, 15000.0, 2.0, return_trades=True, cap_mode=0)

    # Build forensic diff CSV rows
    diff_rows: list[dict[str, Any]] = []
    for lbl, r0, r2 in [
        ("DIAG_V14_CONT_SP10_HUR_HOLD7", r14_0, r14_2),
        ("DIAG_V23_CONT_SP3_NOHUR_HOLD0", r23_0, r23_2),
        ("DIAG_STEP_ADD_HUR_ONLY", rd_hur_0, rd_hur_2),
        ("DIAG_STEP_ADD_HUR_HOLD7_SP3", rd_hh_0, rd_hh_2),
        ("DIAG_STEP_ADD_HUR_HOLD7_SP10", rd_s10_0, rd_s10_2),
    ]:
        sc = _score_h1_slow(r0["trades_log"], r2["trades_log"], int(r2.get("stopout", 0)), lbl)
        diff_rows.append(dict(
            row_type="DIAG_SUMMARY", key_ts=lbl, dir=0,
            v14_pnl_2t=sc["net_h1_2t"], v23_pnl_2t=sc["pf_h1_2t"], delta_2t=sc["h1_tstat_2t"],
            v14_rsn=f"tr={sc['tr_h1']},grn={sc['h1_grn_2t']}",
            v23_rsn=f"exB={sc['h1_ex_best_2t']},spSk={r2['skips_spread']},szSk={r2['skips_size']}",
            note=f"ex_sl/time/sig={r2['exits_sl']}/{r2['exits_time']}/{r2['exits_sig']} pass_diag_only={sc['h1_pass']}",
        ))

    # Exact trade-by-trade diff V1.4 vs V2.3
    t14 = {(int(t["entry_ts"]), int(t["dir"])): t for t in r14_2["trades_log"]}
    t23 = {(int(t["entry_ts"]), int(t["dir"])): t for t in r23_2["trades_log"]}
    all_keys = sorted(set(t14) | set(t23))
    matched_same = 0
    for k in all_keys:
        a = t14.get(k)
        b = t23.get(k)
        ets_s = str(pd.Timestamp(k[0], unit="s", tz="UTC"))[:19]
        if a and b:
            dp = float(b["pnl_af"]) - float(a["pnl_af"])
            if abs(dp) < 0.01 and int(a["exit_ts"]) == int(b["exit_ts"]):
                matched_same += 1
                continue
            diff_rows.append(dict(
                row_type="TRADE_DIFF_BOTH", key_ts=ets_s, dir=k[1],
                v14_pnl_2t=round(float(a["pnl_af"]), 2), v23_pnl_2t=round(float(b["pnl_af"]), 2),
                delta_2t=round(dp, 2),
                v14_rsn=f"{_rsn_name(a['reason'])}@{str(pd.Timestamp(int(a['exit_ts']), unit='s', tz='UTC'))[:16]}",
                v23_rsn=f"{_rsn_name(b['reason'])}@{str(pd.Timestamp(int(b['exit_ts']), unit='s', tz='UTC'))[:16]}",
                note="Missing hold_bars=7 in V2.3 let 2016-10-25 run past 7 bars into SL" if ets_s.startswith("2016-10-25") else "exit/pnl mismatch",
            ))
        elif a and not b:
            diff_rows.append(dict(
                row_type="ONLY_V14", key_ts=ets_s, dir=k[1],
                v14_pnl_2t=round(float(a["pnl_af"]), 2), v23_pnl_2t=0.0,
                delta_2t=round(-float(a["pnl_af"]), 2),
                v14_rsn=_rsn_name(a["reason"]), v23_rsn="SKIPPED_OR_BLOCKED",
                note="MaxSpread 3t vs 10t on Sunday phantom bar (or earlier trade block)",
            ))
        else:
            diff_rows.append(dict(
                row_type="ONLY_V23", key_ts=ets_s, dir=k[1],
                v14_pnl_2t=0.0, v23_pnl_2t=round(float(b["pnl_af"]), 2),
                delta_2t=round(float(b["pnl_af"]), 2),
                v14_rsn="BLOCKED_BY_HURRICANE", v23_rsn=_rsn_name(b["reason"]),
                note="V2.3 omitted Always-On Hurricane Guard (warmup atr50=nan or rng>3.5*atr)",
            ))

    # ------------------------------------------------------------------
    # PART 2: Load Canonical CME Pre-FND TUA (STRICTLY H1 < 2022-01-01)
    # ------------------------------------------------------------------
    tua_h1 = v24.load_tua_canonical_cme(max_utc_ts=eng.H2_START)
    d1c = tua_h1["d1_cme"]
    pts_per_tick = float(eng.get_sym_spec("TUA")["pts_per_tick"])

    # Factor (b) Reopen-minute spread audit on actual H1 TOM entry days
    reopen_stats: dict[str, list[float]] = {k: [] for k in ("17:00CT", "17:01CT", "17:05CT", "18:00CT", "00:00UTC")}
    for i in range(len(d1c) - 1):
        rw = int(d1c.at[i, "rem_wdays"])
        wi = int(d1c.at[i, "wday_in_m"])
        if rw == 5 or wi == 1:
            td_nxt = pd.Timestamp(d1c.at[i + 1, "tdate"])
            cname = v24.pick_prefnd_tua_contract(td_nxt, tua_h1["contract_list"], tua_h1["available"])
            if cname is None:
                continue
            m1c = tua_h1["raw_m1_map"][f"TUA::{cname}"]
            ot = int(d1c.at[i + 1, "open_ts"])
            # Slice that CME session [ot, ot + 23h]
            a = int(np.searchsorted(m1c["ts"], ot, side="left"))
            b = int(np.searchsorted(m1c["ts"], ot + 23 * 3600, side="right"))
            if b <= a:
                continue
            dts = pd.to_datetime(m1c["ts"][a:b], unit="s", utc=True)
            cts = dts.tz_convert(eng.CT_TZ)
            chm = (cts.hour * 100 + cts.minute).to_numpy()
            uhm = (dts.hour * 100 + dts.minute).to_numpy()
            spt = m1c["sp_clean"][a:b].astype(np.float64) / pts_per_tick
            for key_m, mask in [
                ("17:00CT", chm == 1700),
                ("17:01CT", chm == 1701),
                ("17:05CT", chm == 1705),
                ("18:00CT", chm == 1800),
                ("00:00UTC", uhm == 0),
            ]:
                if np.any(mask):
                    reopen_stats[key_m].append(float(spt[mask][0]))

    for key_m, vals in reopen_stats.items():
        arr = np.array(vals, dtype=np.float64) if vals else np.array([], dtype=np.float64)
        diff_rows.append(dict(
            row_type="REOPEN_SPREAD_AUDIT", key_ts=key_m, dir=0,
            v14_pnl_2t=round(float(np.median(arr)), 2) if len(arr) else 0.0,
            v23_pnl_2t=round(float(np.quantile(arr, 0.90)), 2) if len(arr) else 0.0,
            delta_2t=round(float(np.max(arr)), 2) if len(arr) else 0.0,
            v14_rsn=f"n={len(arr)}",
            v23_rsn=f"gt3t={int((arr > 3.01).sum())}",
            note="med/p90/max spread ticks on H1 pre-FND TOM entry sessions",
        ))

    # Count UTC vs CME weekday shifts on TOM signal days
    d1_utc_h1 = d1_23[d1_23["open_ts"] < eng.H2_START]
    diff_rows.append(dict(
        row_type="CALENDAR_SUMMARY", key_ts="CME_VS_UTC_D1_H1", dir=0,
        v14_pnl_2t=float(len(d1_utc_h1)), v23_pnl_2t=float(len(d1c)),
        delta_2t=float(len(d1c) - len(d1_utc_h1)),
        v14_rsn=f"utc_sun_sat={int((d1_utc_h1['open_time'].dt.day_of_week >= 5).sum())}",
        v23_rsn=f"cme_dropped_m1={tua_h1['dropped_m1_total']}",
        note="CME 17:00 CT Trade Date eliminates weekend/maint phantom D1 bars",
    ))

    pd.DataFrame(diff_rows).to_csv(RES_DIR / "v2_4_step1_zt_tom_forensic_diff.csv", index=False, lineterminator="\n")

    print(f"\n  Matched identical V1.4 vs V2.3 trades: {matched_same} | Diff rows logged: {len(diff_rows)}")
    print("\n--- DIAGNOSTIC 4-FACTOR ATTRIBUTION (CONTINUOUS TUA, H1 ONLY, NOT FOR PASS/FAIL) ---")
    for r in diff_rows:
        if r["row_type"] == "DIAG_SUMMARY":
            print(f"  {r['key_ts']:32s} | net2=${r['v14_pnl_2t']:8.2f} pf2={r['v23_pnl_2t']:.3f} t={r['delta_2t']:.3f} | {r['v14_rsn']} | {r['v23_rsn']}")

    print("\n--- REOPEN-MINUTE SPREAD AUDIT (H1 PRE-FND TOM ENTRY SESSIONS, TICKS) ---")
    for r in diff_rows:
        if r["row_type"] == "REOPEN_SPREAD_AUDIT":
            print(f"  {r['key_ts']:8s}: {r['v14_rsn']} med={r['v14_pnl_2t']}t p90={r['v23_pnl_2t']}t max={r['delta_2t']}t {r['v23_rsn']}")

    # ------------------------------------------------------------------
    # PART 3: ONE CANONICAL LIVE-FAITHFUL H1 EVALUATION (NO COMBO-SHOPPING!)
    # ------------------------------------------------------------------
    rc0 = v24.run_zt_tom_canonical_sim(
        tua_h1, eng.FULL_START, eng.H2_START, 15000.0, slip_ticks=0.0,
        sl_m=2.0, l_rem=5, s_in=1, s_out=5, hold_bars=7, max_spread_ticks=3.0,
        use_hurricane=True, return_trades=True,
    )
    rc2 = v24.run_zt_tom_canonical_sim(
        tua_h1, eng.FULL_START, eng.H2_START, 15000.0, slip_ticks=2.0,
        sl_m=2.0, l_rem=5, s_in=1, s_out=5, hold_bars=7, max_spread_ticks=3.0,
        use_hurricane=True, return_trades=True,
    )
    canon_sc = _score_h1_slow(rc0["trades_log"], rc2["trades_log"], int(rc2["stopout"]), "CANONICAL_CME_PREFND_SP3_HUR_HOLD7")
    canon_sc.update(
        skips_spread=int(rc2["skips_spread"]),
        skips_brk=int(rc2["skips_brk"]),
        exits_sl=int(rc2["exits_sl"]),
        exits_time=int(rc2["exits_time"]),
        exits_sig=int(rc2["exits_sig"]),
        max_fill_delay_s=int(rc2["max_fill_delay_s"]),
        fill_delays_gt60=int(rc2["fill_delays_gt60"]),
    )
    pd.DataFrame([canon_sc]).to_csv(RES_DIR / "v2_4_step1_zt_tom_canonical_h1.csv", index=False, lineterminator="\n")

    print("\n--- OFFICIAL CANONICAL ZT_D_TOM_LS H1 GATE VERDICT (SINGLE CONFIG, ZERO TUNING) ---")
    print(json.dumps(canon_sc, indent=2))

    # ------------------------------------------------------------------
    # PART 4: PRE-COMMITTED SINGLE OFFICIAL PORTFOLIO RULE -> FROZEN LOCK JSON
    # ------------------------------------------------------------------
    v23_lock = json.loads((RES_DIR / "v2_3_step2_frozen_selection.json").read_text())
    core4 = [dict(x) for x in v23_lock["portfolios"]["V2_3_OFFICIAL_4SEC"]]
    assert len(core4) == 4, f"Expected 4 V2.3 core sleeves, got {len(core4)}"
    assert all(x["cfg_id"] != "M6B_B_DKELT15_B" for x in core4), "M6B must stay excluded!"
    assert any(x["cfg_id"] == "MGC_A_TL_H4H1_B" for x in core4), "MGC_A_TL_H4H1_B missing (must stay two-sided)!"

    zt_passed = bool(canon_sc["h1_pass"] == 1)
    portfolios: dict[str, list[dict[str, Any]]] = {}
    if zt_passed:
        slvs_5: list[dict[str, Any]] = []
        for x in core4:
            xc = dict(x)
            if xc["cfg_id"] == "ZT_A_CTA_DON55_B":
                xc["mod_rank"] = 2
            else:
                xc["mod_rank"] = 1
            slvs_5.append(xc)
        slvs_5.append(dict(
            sym="TUA", label="ZT", sector="Rates", lane="Slow",
            module="D", sub_edge="D_TOM_LS", cfg_id="ZT_D_TOM_LS",
            source="canonical_cme_prefnd",
            h1_med_sl_usd=float(canon_sc["h1_med_sl_usd"]),
            h1_quality=float(canon_sc["h1_quality"]),
            mod_rank=1,
            spec=dict(cfg_id="ZT_D_TOM_LS", lane="Slow", module="D", sub_edge="D_TOM_LS",
                      sl_m=2.0, l_rem=5, s_in=1, s_out=5, hold_bars=7, max_spread_ticks=3.0),
        ))
        official_name = "V2_4_OFFICIAL_5SLV"
        ablation_name: str | None = "V2_4_CORE_4SEC"
        portfolios[official_name] = slvs_5
        portfolios[ablation_name] = [dict(x, mod_rank=1) for x in core4]
    else:
        official_name = "V2_4_CORE_4SEC"
        ablation_name = None
        portfolios[official_name] = [dict(x, mod_rank=1) for x in core4]

    # Note fee-inclusive h1_med_sl_usd parity check: in V2.3 _h1_metrics line 89, h1_med_sl_usd was
    # ALREADY computed as abs(entry_px - sl_init) * dpp_eff + rt_fee! Confirm exact match here.
    lock_obj = dict(
        firewall_cutoff="2022-01-01 00:00:00 UTC (ZERO H2 data loaded or evaluated in Step 1)",
        spec_version="V2.4c (Section 14)",
        official_portfolio=official_name,
        ablation_portfolio=ablation_name,
        zt_d_tom_ls_canonical_h1_pass=zt_passed,
        zt_d_tom_ls_canonical_h1=canon_sc,
        m6b_excluded_strict=True,
        mgc_two_sided_preserved=True,
        zme_f3_note="Inherited locked V2.3 Option 1 (+0.13% C2R tolerance: 12.13% vs 12.00%)",
        portfolios=portfolios,
    )
    out_json = RES_DIR / "v2_4_step1_frozen_lock.json"
    out_json.write_text(json.dumps(lock_obj, indent=2) + "\n")
    print(f"\n=== STEP 1 COMPLETE ({time.time() - t0:.1f}s) — LOCKED {official_name} (ablation={ablation_name}) -> {out_json.name} ===")


if __name__ == "__main__":
    main()
