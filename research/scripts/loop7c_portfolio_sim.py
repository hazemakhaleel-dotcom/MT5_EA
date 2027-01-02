#!/usr/bin/env python3
"""Phase 7 Loop 7C: True simultaneous intrabar shared-account equity simulator
on unified H1 timeline (2017-01 .. 2026-12), comparing ALL8 vs Causal H1-Selected
vs real CME-5 Micros (at both $1.50 real Micro fee & $4.50 conservative fee stress)."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import opt_engine as oe
import loop7a_sleeve_opt as l7a
import loop7b_symbol_specialist as l7b

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
CME5 = ["GCE", "SIE", "CLE", "NGE", "CPE"]
MICRO_DIV = l7b.MICRO_DIV
MICRO_SYM = l7b.MICRO_SYM


def assert_causal_and_math(name: str, df: pd.DataFrame):
    hc = pd.to_datetime(df["htf_close"])
    lc = pd.to_datetime(df["ltf_close"])
    et = pd.to_datetime(df["entry_time"])
    xt = pd.to_datetime(df["exit_time"])
    bad = int((hc > lc).sum()) + int((lc > et).sum()) + int((et > xt).sum())
    max_err = float(np.max(np.abs(
        df["dir"].to_numpy() * (df["exit_px"].to_numpy() - df["entry_px"].to_numpy())
        * df["symbol"].map(lambda s: SPECS[s][0]).to_numpy()
        - df["cost"].to_numpy() - df["net"].to_numpy()
    )))
    assert bad == 0, f"LOOKAHEAD in {name}: bad_ts={bad}"
    assert max_err < 1e-6, f"MATH ERR in {name}: {max_err}"
    return bad, max_err


def intrabar_sim(trades_df: pd.DataFrame, h1_map: dict, master_ts: np.ndarray,
                 syms: list, micro: bool, rt_fee_override=None, start_bal_override=None) -> dict:
    """Simultaneous worst-case mark-to-market intrabar equity across unified H1 timeline."""
    df = trades_df[(trades_df["symbol"].isin(syms)) & (trades_df["entry_time"] >= "2017-01-01")].copy()
    if len(df) == 0:
        return {"n": 0}

    n_ts = len(master_ts)
    closed_delta = np.zeros(n_ts, dtype=np.float64)
    open_float = np.zeros(n_ts, dtype=np.float64)
    open_pos = np.zeros(n_ts, dtype=np.int32)
    used_margin = np.zeros(n_ts, dtype=np.float64)

    # Pre-map each symbol's H1 array onto master_ts indices once
    sym_idx = {}
    for s in syms:
        hs = h1_map[s]
        ts = hs["ts"]
        pos = np.searchsorted(master_ts, ts)
        sym_idx[s] = (ts, pos, hs["l"], hs["h"])

    total_margin_1lot = sum(SPECS[s][3] / (MICRO_DIV[s] if micro else 1.0) for s in syms)
    start_bal = start_bal_override if start_bal_override is not None else (5.0 * total_margin_1lot)

    # Trade-level scaled net & 2x net & yearly series
    nets, nets2 = [], []
    et_arr = pd.to_datetime(df["entry_time"]).to_numpy(dtype="datetime64[ns]")
    xt_arr = pd.to_datetime(df["exit_time"]).to_numpy(dtype="datetime64[ns]")

    for row, e_ns, x_ns in zip(df.itertuples(index=False), et_arr, xt_arr):
        s = row.symbol
        div = MICRO_DIV[s] if micro else 1.0
        dpp_s = SPECS[s][0] / div
        sp_s = SPECS[s][2] / div
        tv_s = SPECS[s][1] / div
        mg_s = SPECS[s][3] / div
        fee_s = rt_fee_override if rt_fee_override is not None else (rt.RT_FEE_USD / div)
        stopped = row.reason in ("SL", "BE", "TRAIL")
        base_c = sp_s + fee_s
        cost_s = base_c + (tv_s if stopped else 0.0)
        net_s = row.dir * (row.exit_px - row.entry_px) * dpp_s - cost_s
        net2_s = net_s - cost_s
        nets.append(net_s)
        nets2.append(net2_s)

        i0 = int(np.searchsorted(master_ts, e_ns, side="left"))
        i1 = int(np.searchsorted(master_ts, x_ns, side="left"))
        if i0 >= n_ts:
            i0 = n_ts - 1
        if i1 >= n_ts:
            i1 = n_ts - 1
        if i1 < i0:
            i1 = i0
        closed_delta[i1] += net_s

        if i1 > i0:
            s_ts, s_pos, s_l, s_h = sym_idx[s]
            a0 = int(np.searchsorted(s_ts, e_ns, side="left"))
            a1 = int(np.searchsorted(s_ts, x_ns, side="left"))
            if a1 > a0:
                p_slice = s_pos[a0:a1]
                adv_px = s_l[a0:a1] if row.dir == 1 else s_h[a0:a1]
                open_float[p_slice] += row.dir * (adv_px - row.entry_px) * dpp_s - base_c
                open_pos[p_slice] += 1
                used_margin[p_slice] += mg_s

    closed_eq = start_bal + np.cumsum(closed_delta)
    worst_eq = closed_eq + open_float
    # Track intrabar peak-to-trough drawdown across worst_eq (seeded at start_bal)
    pk_arr = np.maximum.accumulate(np.maximum(start_bal, closed_eq))
    dd_arr = pk_arr - worst_eq
    max_dd = float(np.max(dd_arr))
    min_eq = float(np.min(worst_eq))
    stopout = int(np.any(worst_eq < used_margin))
    # Peak margin util (%) only where open_pos > 0 and worst_eq > 0
    pos_m = (open_pos > 0) & (worst_eq > 0)
    peak_mg_pct = float(np.max(100.0 * used_margin[pos_m] / worst_eq[pos_m])) if np.any(pos_m) else 0.0
    max_open = int(np.max(open_pos))

    nets_a = np.asarray(nets, dtype=np.float64)
    nets2_a = np.asarray(nets2, dtype=np.float64)
    tot_net = float(np.sum(nets_a))
    pf = float(np.sum(nets_a[nets_a > 0]) / max(-np.sum(nets_a[nets_a < 0]), 1e-9))
    pf2x = float(np.sum(nets2_a[nets2_a > 0]) / max(-np.sum(nets2_a[nets2_a < 0]), 1e-9))

    df_s = df[["entry_time", "exit_time", "symbol"]].copy()
    df_s["net_s"] = nets_a
    df_s["ym"] = df_s["exit_time"].str[:7]
    df_s["yr"] = df_s["exit_time"].str[:4]
    mo = df_s.groupby("ym")["net_s"].sum()
    sd = float(mo.std(ddof=1)) if len(mo) > 1 else 0.0
    sh = float((mo.mean() / sd) * np.sqrt(12.0)) if sd > 0 else 0.0
    pos_mo = 100.0 * float((mo > 0).mean()) if len(mo) else 0.0
    yr_ser = df_s.groupby("yr")["net_s"].sum().round(0)
    span_yrs = 10.0  # 2017-01 .. 2026-12

    return {
        "n": len(df), "tr_yr": len(df) / span_yrs, "tr_yr_sym": (len(df) / span_yrs) / len(syms),
        "start_bal": start_bal, "net": tot_net, "pf": pf, "pf_2x": pf2x,
        "max_dd": max_dd, "dd_pct": 100.0 * max_dd / start_bal, "min_eq": min_eq,
        "ret_dd": tot_net / max(max_dd, 1.0), "sh": sh, "pos_mo": pos_mo,
        "max_open": max_open, "peak_mg_pct": peak_mg_pct, "stopout": stopout,
        "yr_ser": yr_ser, "mo_ser": mo,
    }


def main():
    t0 = time.time()
    F = l7a.build_all_frames()
    print(f"Frames ready in {time.time() - t0:.1f}s", flush=True)

    # Locked 5 H1-selected champions (S2 uses R1_H4_CNT3_H12_C15 because R2_SMA slipped to 0.99 OOS H2!)
    # Plus S1_B & S2_B high-frequency L+S / H4->H1 alternatives for comparison
    sleeve_defs = [
        ("S1_TL_M30_L",     "S1_H4_TL_BREAK",    "R2_M30_TRL15_H18_L"),
        ("S1B_TL_M30_C15",  "S1_H4_TL_BREAK",    "R2_M30_TRL12_H18_C15"),
        ("S2_SR_C3_C15",    "S2_H4_SR_BREAK",    "R1_H4_CNT3_H12_C15"),
        ("S2B_SR_H1_L",     "S2_H4_SR_BREAK",    "R2_H1_FH4_SR_L_TRL15"),
        ("S3_D1_DKELT",     "S3_D1_DIP_SNIPER",  "R2_H1_DKELT15_L_BE1_TP20D"),
        ("S4_D1_REGBO",     "S4_D1_REGIME_BO",   "R2_ER2520_BOTL_TRL15_H12"),
        ("S5_D1_KELT25",    "S5_D1_DIVERSIFIER", "R2_KELT25_B_TRL15_H15"),
        ("S5B_D1_PVT55",    "S5_D1_DIVERSIFIER", "R2_PVT55_FP_C15"),
    ]

    tmap = {}
    ps_map = {}
    lines = ["=== 1. ZERO LOOK-AHEAD & EXACT MATH PROOF (PHASE 7 LOCKED SLEEVES) ==="]
    for tag, slv, sid in sleeve_defs:
        ps, tr = l7b.run_sleeve_cfg(F, slv, sid, True)
        bad, err = assert_causal_and_math(tag, tr)
        tr = tr.copy()
        tr["tag"] = tag
        tmap[tag] = tr
        ps_map[tag] = ps
        lines.append(f"  {tag:<16} ({sid:<26}) | trades={len(tr):>4} | bad_ts={bad} | max_math_err={err:.8f}")

    # 2) Pairwise Monthly Return Correlation Matrix (2017-2026)
    lines.append("\n=== 2. MONTHLY RETURN CORRELATION MATRIX (2017-2026, ALL8) ===")
    mser = {k: v[v.entry_time >= "2017-01-01"].assign(ym=lambda x: x.entry_time.str[:7]).groupby("ym")["net"].sum() for k, v in tmap.items()}
    mdf = pd.DataFrame(mser).fillna(0.0)
    lines.append(mdf.corr().round(2).to_string())

    # Build unified H1 timeline & per-symbol arrays (2017-01 .. 2026-12)
    h1_map = {}
    ts_parts = []
    for s in SYMBOLS:
        dfh = F["h1"][s]
        dfh = dfh[dfh["open_time"] >= "2017-01-01"].reset_index(drop=True)
        ts = dfh["open_time"].to_numpy(dtype="datetime64[ns]")
        h1_map[s] = {"ts": ts, "l": dfh["l"].to_numpy(dtype=np.float64), "h": dfh["h"].to_numpy(dtype=np.float64)}
        ts_parts.append(ts)
    master_ts = np.unique(np.concatenate(ts_parts))
    lines.append(f"\nUnified H1 intrabar timeline: {len(master_ts):,} timestamps ({pd.Timestamp(master_ts[0])} .. {pd.Timestamp(master_ts[-1])})")

    # Build per-sleeve H1-selected symbol masks (causal H1 PF >= 1.05 & surv_h1 == 1)
    def filter_h1(tags: list) -> pd.DataFrame:
        parts = []
        for tg in tags:
            ps = ps_map[tg]
            keep = ps[(ps["gp_h1"] / ps["gl_h1"].clip(lower=1e-9) >= 1.05) & (ps["surv_h1"] == 1)]["symbol"].tolist()
            parts.append(tmap[tg][tmap[tg]["symbol"].isin(keep)])
        return pd.concat(parts, ignore_index=True)

    # 3) Intrabar Shared-Account Portfolio Simulation
    lines.append("\n=== 3. TRUE INTRABAR SHARED-ACCOUNT PORTFOLIO SIMULATION (2017-2026) ===")
    lines.append(f"  {'PORTFOLIO':<38} {'START$':>8} {'tr/yr':>6} {'NET$':>10} {'PF':>5} {'2xPF':>5} {'iDD$':>8} {'iDD%':>5} {'Ret/DD':>6} {'Sh':>5} {'PosM%':>6} {'MaxO':>4} {'PkMg%':>6} {'SO':>2}")

    port_defs = [
        ("P_H4_ONLY (S1+S2) ALL8 Full",          ["S1_TL_M30_L", "S2_SR_C3_C15"], SYMBOLS, False, None, False),
        ("P_H4_ONLY (S1+S2) H1_SEL Full",        ["S1_TL_M30_L", "S2_SR_C3_C15"], SYMBOLS, False, None, True),
        ("P_H4_ONLY (S1+S2) CME5 Micro $1.50",   ["S1_TL_M30_L", "S2_SR_C3_C15"], CME5,    True,  1.50, False),
        ("P_BAL4 (S1..S4) ALL8 Full",            ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO"], SYMBOLS, False, None, False),
        ("P_BAL4 (S1..S4) H1_SEL Full",          ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO"], SYMBOLS, False, None, True),
        ("P_BAL4 (S1..S4) CME5 Micro $1.50",     ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO"], CME5,    True,  1.50, False),
        ("P_FULL5 (S1..S5) ALL8 Full",           ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO", "S5_D1_KELT25"], SYMBOLS, False, None, False),
        ("P_FULL5 (S1..S5) H1_SEL Full",         ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO", "S5_D1_KELT25"], SYMBOLS, False, None, True),
        ("P_FULL5 (S1..S5) CME5 Micro $1.50",    ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO", "S5_D1_KELT25"], CME5,    True,  1.50, False),
        ("P_FULL5 (S1..S5) CME5 Micro $4.50",    ["S1_TL_M30_L", "S2_SR_C3_C15", "S3_D1_DKELT", "S4_D1_REGBO", "S5_D1_KELT25"], CME5,    True,  4.50, False),
        ("P_HF5 (S1B+S2B+S3+S4+S5B) ALL8 Full",  ["S1B_TL_M30_C15", "S2B_SR_H1_L", "S3_D1_DKELT", "S4_D1_REGBO", "S5B_D1_PVT55"], SYMBOLS, False, None, False),
        ("P_HF5 (S1B+S2B+S3+S4+S5B) Micro $1.50",["S1B_TL_M30_C15", "S2B_SR_H1_L", "S3_D1_DKELT", "S4_D1_REGBO", "S5B_D1_PVT55"], CME5,    True,  1.50, False),
        ("P_HF5 (S1B+S2B+S3+S4+S5B) Micro $4.50",["S1B_TL_M30_C15", "S2B_SR_H1_L", "S3_D1_DKELT", "S4_D1_REGBO", "S5B_D1_PVT55"], CME5,    True,  4.50, False),
        ("P_TOP2 (S1+S3) ALL8 Full",             ["S1_TL_M30_L", "S3_D1_DKELT"], SYMBOLS, False, None, False),
        ("P_TOP2 (S1+S3) CME5 Micro $1.50",      ["S1_TL_M30_L", "S3_D1_DKELT"], CME5,    True,  1.50, False),
    ]

    yr_table = {}
    for pname, tags, syms, is_m, fee_o, use_h1f in port_defs:
        td = filter_h1(tags) if use_h1f else pd.concat([tmap[tg] for tg in tags], ignore_index=True)
        res = intrabar_sim(td, h1_map, master_ts, syms, is_m, fee_o)
        lines.append(
            f"  {pname:<38} {res['start_bal']:>8,.0f} {res['tr_yr']:>6.1f} {res['net']:>10,.0f} "
            f"{res['pf']:>5.2f} {res['pf_2x']:>5.2f} {res['max_dd']:>8,.0f} {res['dd_pct']:>4.1f}% "
            f"{res['ret_dd']:>6.2f} {res['sh']:>5.2f} {res['pos_mo']:>5.1f}% {res['max_open']:>4} {res['peak_mg_pct']:>5.1f}% {res['stopout']:>2}"
        )
        if pname in (
            "P_H4_ONLY (S1+S2) CME5 Micro $1.50",
            "P_FULL5 (S1..S5) CME5 Micro $1.50",
            "P_HF5 (S1B+S2B+S3+S4+S5B) Micro $1.50",
            "P_TOP2 (S1+S3) CME5 Micro $1.50",
        ):
            yr_table[pname] = res["yr_ser"]

    ydf = pd.DataFrame(yr_table).fillna(0).astype(int)
    ydf.to_csv(OUT_DIR / "loop7c_equity_yearly.csv")
    lines.append("\n=== 4. YEAR-BY-YEAR NET PnL ($) — CME-5 MICROS ($1.50 RT FEE, ~$29,153 START) ===")
    lines.append(ydf.to_string())

    # Exact CME-5 Micro starting capital breakdown
    lines.append("\n=== 5. CME-5 MICRO MARGIN BREAKDOWN (5x OVERNIGHT MARGIN) ===")
    tot_m = 0.0
    for s in CME5:
        mg = SPECS[s][3] / MICRO_DIV[s]
        tot_m += mg
        lines.append(f"  {MICRO_SYM[s]:<4} ({s}/{int(MICRO_DIV[s])}): overnight_margin=${mg:,.2f} | 5x=${5*mg:,.2f}")
    lines.append(f"  TOTAL 1 lot each (5 Micros): margin=${tot_m:,.2f} | 5x combined start=${5*tot_m:,.2f}")

    lines.append(f"\nLoop 7C complete in {time.time() - t0:.1f}s")
    txt = "\n".join(lines)
    (OUT_DIR / "loop7c_portfolio_output.txt").write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
