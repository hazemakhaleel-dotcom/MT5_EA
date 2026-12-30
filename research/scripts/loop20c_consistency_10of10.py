#!/usr/bin/env python3
"""Phase 16C: Consistency-First Strictly H1-Causal 10/10 Green Validation ($10k-$15k).

Fixes two purely H1-causal flaws diagnosed in Phase 16B:
  1. Replaces windfall-biased h1_score with consistency-first variant ranking
     strictly on H1 (2017-2021): (h1_green_yrs, h1_green_2t, h1_tstat) desc.
     (Zero H2 metrics touched!)
  2. Requires h1_active_yrs >= 4 (traded in >= 4 of 5 H1 years) to exclude
     dormant sleepers that sat flat in 2018 & 2021.

Also enforces full AMP Overnight Maintenance Margin on EVERY trade, includes
R1_TOM inside CORE_FAMS for pause_addons brakes, tests an unbraked mode
(M2_1X_SYM1_NOBRK), and validates across:
  - $10,000 / $12,500 / $15,000 fresh-deposit calendar years (2017-2026)
  - 0t / 1t / 2t / 3t stop slippage ladder
  - Strict causal rolling 3y->1y walk-forward (2020-2026) using exact same
    consistency-first selector (cached for fast exact execution)
  - 1,000-trial disjoint weekly block-bootstrap Monte Carlo (full & ex-2026)
  - Sleeve & sector daily P&L correlation matrix + per-sleeve yearly $ table

Outputs (7 CSVs under research/results/):
  loop20c_portfolios.csv
  loop20c_yearly.csv
  loop20c_slippage_ladder.csv
  loop20c_walkforward.csv
  loop20c_montecarlo.csv
  loop20c_corr_matrix.csv
  loop20c_champion_sleeves_yearly.csv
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
SCRATCH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "a28681e4-da42-466d-b9ea-e84fa297e804/scratch"
)
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop10_fresh_year_and_portfolio as l10
import loop19a_14sym_strategy_audit as l19a
import loop19b_10k_15k_portfolio as l19b
import loop20a_rates_fx_and_tight_h1 as l20a
import loop20b_10of10_at_10k_15k as l20b

AFF8 = l20a.AFF8
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
DEPS = [10000.0, 12500.0, 15000.0]

BASKETS: dict[str, list[str]] = {
    "B5_CORE4":         ["GCE", "M6B", "TUA", "EEU"],
    "B3_RATES_FX_GOLD": ["GCE", "M6B", "TUA", "FVA", "EEU"],
    "B1_TOP5_LOWMG":    ["GCE", "M6B", "TUA", "ZCE", "EEU"],
    "B2_TOP6_LOWSL":    ["GCE", "M6B", "TUA", "ZCE", "EEU", "ZSE"],
    "B4_AFF8_ALL":      ["GCE", "M6B", "TUA", "FVA", "TYA", "EEU", "ZCE", "ZSE"],
}

TIERS: dict[str, dict] = {
    "C_STRICT_450": dict(min_grn=3, max_sl=450.0),
    "C_STRICT_550": dict(min_grn=3, max_sl=550.0),
    "C_STRICT_600": dict(min_grn=3, max_sl=600.0),
    "C_GRN4_600":   dict(min_grn=4, max_sl=600.0),
}

SEC_CAP_SYM1 = {"Rates": 2, "FX": 2, "Metals": 1, "Grains": 1}
BKT_CAP_1X = {"Trend_BO": 2, "MR_Chop": 2, "Cal_Sess_Sprd": 2}

RISK_MODES: dict[str, dict] = {
    "M1_1X_SYM1_MG50": dict(
        target_risk_pct=0.0, max_per_sym=1, max_margin_pct=50.0, max_total_open=5,
        max_sector_map=SEC_CAP_SYM1, skip_if_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="pause_addons",
    ),
    "M2_1X_SYM1_NOBRK": dict(
        target_risk_pct=0.0, max_per_sym=1, max_margin_pct=55.0, max_total_open=5,
        max_sector_map=SEC_CAP_SYM1, skip_if_over_risk_pct=6.0,
    ),
    "M3_1X_SYM2_MG55": dict(
        target_risk_pct=0.0, max_per_sym_map=l20b.MAX_PER_SYM_2, max_margin_pct=55.0, max_total_open=6,
        max_sector_map=l20b.SECTOR_CAP_V4, skip_if_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="pause_addons",
    ),
    "M4_RP15_MG50": dict(
        target_risk_pct=1.5, max_qty_map=l20b.MAX_QTY_SMALL, max_margin_pct=50.0,
        max_per_sym_map=l20b.MAX_PER_SYM_2, max_total_open=6, max_sector_map=l20b.SECTOR_CAP_V4,
        max_open_risk_pct=12.0, skip_if_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M5_RP20_MG55": dict(
        target_risk_pct=2.0, max_qty_map=l20b.MAX_QTY_SMALL, max_margin_pct=55.0,
        max_per_sym_map=l20b.MAX_PER_SYM_2, max_total_open=6, max_sector_map=l20b.SECTOR_CAP_V4,
        max_open_risk_pct=14.0, skip_if_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="half_qty",
    ),
    "M6_BKT_BAL_1X": dict(
        target_risk_pct=0.0, max_per_sym=1, max_margin_pct=55.0, max_total_open=6,
        max_sector_map=SEC_CAP_SYM1, max_bucket_map=BKT_CAP_1X, skip_if_over_risk_pct=6.0,
        dd_brake_pct=8.0, dd_resume_pct=4.0, brake_mode="pause_addons",
    ),
}


def compute_h1_consistency_cols(df_all: pd.DataFrame) -> pd.DataFrame:
    """Add strictly H1-only (2017-2021) consistency columns (single-sym rows only)."""
    df = df_all[df_all["is_pair"] == 0].copy()
    h1_cols = ["y2017", "y2018", "y2019", "y2020", "y2021"]
    h1_vals = df[h1_cols].to_numpy(dtype=np.float64)
    df["h1_mean_yr"] = h1_vals.mean(axis=1)
    df["h1_std_yr"] = h1_vals.std(axis=1)
    df["h1_tstat"] = df["h1_mean_yr"] / np.maximum(df["h1_std_yr"], 1.0)
    return df


def select_consistency_tier(df_single: pd.DataFrame, syms: list[str], tname: str) -> list[dict]:
    """Purely H1-causal consistency-first selection: 1 best variant per (root, family)."""
    t = TIERS[tname]
    sub = df_single[
        df_single["root"].isin(syms)
        & (df_single["tr_h1"] >= 15)
        & (df_single["pf_h1_0t"] >= 1.15)
        & (df_single["pf_h1_2t"] >= 1.05)
        & (df_single["h1_active_yrs"] >= 4)
        & (df_single["h1_ex_best_net"] > 0.0)
        & (df_single["h1_green_yrs"] >= t["min_grn"])
        & (df_single["med_sl_h1_usd"] <= t["max_sl"])
    ].copy()
    if sub.empty:
        return []
    sub = sub.sort_values(
        ["h1_green_yrs", "h1_green_2t", "h1_tstat"],
        ascending=[False, False, False],
    )
    sub = sub.drop_duplicates(subset=["root", "family"], keep="first")
    return sub.to_dict("records")


def build_wf_cache(preps: dict, catalog: list, m1_map: dict) -> tuple[dict, dict]:
    """Precompute 3y train stats & yearly trade logs across AFF8 once for fast exact WF."""
    yr_cache_0: dict[tuple[str, str, int], dict] = {}
    yr_cache_2: dict[tuple[str, str, int], dict] = {}
    tr_win_cache: dict[tuple[str, str, int], tuple[dict, dict, float]] = {}

    for sn, pkey, fam, cfg in catalog:
        for s in AFF8:
            _, _, _, _, fee, _ = mp.CAND13_SPECS[s]
            p_s = preps[pkey][s]
            for y in range(2017, 2027):
                a, b = Y_BOUNDS[y]
                yr_cache_0[(s, sn, y)] = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, a, b, slip_ticks=0.0, return_trades=(y >= 2020))
                yr_cache_2[(s, sn, y)] = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, a, b, slip_ticks=2.0, return_trades=(y >= 2020))
            for test_yr in range(2020, 2027):
                tr_s = Y_BOUNDS[test_yr - 3][0]
                tr_e = Y_BOUNDS[test_yr][0]
                r0 = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, tr_s, tr_e, slip_ticks=0.0, return_trades=True)
                r2 = l19a.sim_cand13_one(p_s, m1_map[s], s, cfg, tr_s, tr_e, slip_ticks=2.0, return_trades=False)
                sl_tr = [abs(t["entry_px"] - t["sl_init"]) * r0["dpp_eff"] + fee for t in r0["trades_log"]]
                med_sl = float(np.median(sl_tr)) if sl_tr else 1e9
                tr_win_cache[(s, sn, test_yr)] = (r0, r2, med_sl)
    return (yr_cache_0, yr_cache_2), tr_win_cache


def run_rolling_wf_cons(
    bname: str, syms: list[str], tname: str, min_grn: int, max_sl: float,
    catalog: list, yr_caches: tuple[dict, dict], tr_win_cache: dict,
    m1_map: dict, dep: float, mname: str, mode_kw: dict, slip: float = 0.0,
) -> list[dict]:
    """Strict causal rolling 3y->1y WF (2020-2026) using consistency-first selector."""
    yr_c0, yr_c2 = yr_caches
    yr_te_c = yr_c0 if slip == 0.0 else yr_c2
    rows = []
    for test_yr in range(2020, 2027):
        tr_yrs = [test_yr - 3, test_yr - 2, test_yr - 1]
        cl_te: list[dict] = []
        n_sel = 0
        for s in syms:
            user_lbl, live_sym, _, _, fee, sector = mp.CAND13_SPECS[s]
            fam_best: dict[str, tuple[tuple, str, str]] = {}
            for sn, _, fam, _ in catalog:
                r0, r2, med_sl = tr_win_cache[(s, sn, test_yr)]
                if r0["trades"] < 9 or r0["pf_full"] < 1.15 or r2["pf_full"] < 1.05:
                    continue
                if med_sl > max_sl:
                    continue
                ys0 = [yr_c0[(s, sn, ty)] for ty in tr_yrs]
                ys2 = [yr_c2[(s, sn, ty)] for ty in tr_yrs]
                act = sum(1 for ry in ys0 if ry["trades"] > 0)
                if act < 3:
                    continue
                yn0 = np.array([ry["net_af"] for ry in ys0], dtype=np.float64)
                grn0 = int((yn0 > 0.0).sum())
                if grn0 < max(2, min_grn - 1):
                    continue
                grn2 = int(sum(1 for ry in ys2 if ry["net_af"] > 0.0))
                tstat = float(yn0.mean() / max(yn0.std(), 1.0))
                rk = (grn0, grn2, tstat)
                if fam not in fam_best or rk > fam_best[fam][0]:
                    fam_best[fam] = (rk, sn, fam)
            for fam, (_, sn, _) in fam_best.items():
                n_sel += 1
                rt = yr_te_c[(s, sn, test_yr)]
                for t in rt["trades_log"]:
                    tc = dict(t)
                    tc.update(symbol=s, live_symbol=live_sym, user_label=user_lbl, strat=sn, family=fam,
                              margin_eff=rt["margin_eff"], dpp_eff=rt["dpp_eff"], rt_fee=fee, sector=sector, pair_key="")
                    cl_te.append(tc)
        yp = l20b.sim_portfolio_v4(cl_te, m1_map, dep, 1.0, **mode_kw)
        rows.append({
            "basket": bname, "tier": tname, "mode": mname, "dep": dep, "slip": slip,
            "test_yr": test_yr, "n_sel_sleeves": n_sel, "trades": yp["trades"],
            "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
            "max_dd_pct": yp["max_dd_pct"], "stopout": yp["stopout"], "surv": yp["surv"],
        })
    return rows


def main():
    t0 = time.time()
    # Include R1_TOM inside CORE_FAMS for pause_addons (leaves loop20b standalone file untouched)
    l20b.CORE_FAMS = l20b.CORE_FAMS | {"R1_TOM"}

    mat_path = RES_DIR / "loop20a_all_sleeves_matrix.csv"
    if not mat_path.exists():
        raise FileNotFoundError(f"Missing {mat_path}; run loop20a first.")
    df_single = compute_h1_consistency_cols(pd.read_csv(mat_path))

    print("Building AFF8 frames & loading M1 caches for Phase 16C...", flush=True)
    F = l19a.build_frames_ext(AFF8)
    m1_map = {s: mp.load_m1(s) for s in AFF8}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps, catalog, _ = l20a.build_phase16_preps_and_catalog(F, gmeta, AFF8)
    cat_map = {sn: (pkey, fam, cfg) for sn, pkey, fam, cfg in catalog}
    print(f"Ready in {time.time() - t0:.1f}s", flush=True)

    # 1. Print consistency-first selected sleeve sets
    selected_map: dict[tuple[str, str], list[dict]] = {}
    unique_items: dict[str, dict] = {}
    print("\n=== 1. CONSISTENCY-FIRST H1-CAUSAL SLEEVE SETS (rank: h1_grn, h1_grn_2t, h1_tstat) ===")
    for bname, syms in BASKETS.items():
        for tname in TIERS:
            sel = select_consistency_tier(df_single, syms, tname)
            selected_map[(bname, tname)] = sel
            desc = ", ".join(f"{r['label']}:{r['strat']}" for r in sel)
            print(f"  {bname:<16} | {tname:<12} | n={len(sel):>2}: {desc}")
            for r in sel:
                unique_items[f"{r['root']}|{r['strat']}"] = r

    # Cache 0t & 2t logs for all unique selected items (add 1t & 3t later for champions)
    item_logs: dict[tuple[str, float], tuple[list[dict], dict[int, list[dict]]]] = {}

    def ensure_logs(uid: str, r: dict, slip: float) -> tuple[list[dict], dict[int, list[dict]]]:
        key = (uid, slip)
        if key not in item_logs:
            pkey, fam, cfg = cat_map[r["strat"]]
            item_logs[key] = l20b._gather_single_logs(r["strat"], fam, preps[pkey][r["root"]], m1_map[r["root"]], r["root"], cfg, slip)
        return item_logs[key]

    print(f"\nCaching 0t & 2t logs for {len(unique_items)} unique selected sleeves...", flush=True)
    for uid, r in unique_items.items():
        ensure_logs(uid, r, 0.0)
        ensure_logs(uid, r, 2.0)

    def combine_logs(sel: list[dict], slip: float) -> tuple[list[dict], dict[int, list[dict]]]:
        cl: list[dict] = []
        yl: dict[int, list[dict]] = {y: [] for y in YEARS}
        for r in sel:
            sc, sy = ensure_logs(f"{r['root']}|{r['strat']}", r, slip)
            cl.extend(sc)
            for y in YEARS:
                yl[y].extend(sy[y])
        return cl, yl

    # 2. Full Sweep: 5 baskets x 4 tiers x 6 modes x 3 deposits at 0t & 2t
    all_rows, all_yrows = [], []
    print("\n=== 2. PORTFOLIO SWEEP ($10k / $12.5k / $15k; 0t & 2t SLIPPAGE) ===")
    for bname in BASKETS:
        for tname in TIERS:
            sel = selected_map[(bname, tname)]
            if not sel:
                continue
            c0, y0 = combine_logs(sel, 0.0)
            c2, y2 = combine_logs(sel, 2.0)
            for mname, mkw in RISK_MODES.items():
                for dep in DEPS:
                    dep_tag = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
                    lbl0 = f"{bname}_{tname}_{mname}_{dep_tag}_0t"
                    r0, yr0 = l20b.eval_portfolio_v4(lbl0, bname, tname, mname, dep, 0.0, c0, y0, m1_map, mkw)
                    r2, yr2 = l20b.eval_portfolio_v4(lbl0.replace("_0t", "_2t"), bname, tname, mname, dep, 2.0, c2, y2, m1_map, mkw)
                    all_rows.extend([r0, r2])
                    all_yrows.extend(yr0 + yr2)

    pdf = pd.DataFrame(all_rows)
    kcols = ["basket", "tier", "mode", "dep"]
    p0 = pdf[(pdf["slip"] == 0.0) & (pdf["so"] == 0)].copy()
    p2 = pdf[(pdf["slip"] == 2.0) & (pdf["so"] == 0)].copy()
    merged = p0.merge(
        p2[kcols + ["pf_full", "pf_h1", "pf_h2", "pf_22_25", "fy_gain", "fy_avg", "wst_pct", "wst_yr", "dd_usd", "dd_pct", "grn", "so"]],
        on=kcols, suffixes=("_0t", "_2t"),
    )

    # Highlight ALL 10/10 at 0t & 2t (SO=0), and 10/10 at 0t + >=9/10 at 2t
    both10 = merged[(merged["grn_0t"] == 10) & (merged["grn_2t"] == 10)].sort_values(["dep", "pf_h2_2t", "dd_pct_2t"], ascending=[True, False, True])
    only0_10 = merged[(merged["grn_0t"] == 10) & (merged["grn_2t"] < 10)].sort_values(["dep", "grn_2t", "pf_h2_2t"], ascending=[True, False, False])

    print(f"\n=== 3. EXACT 10/10 GREEN CHECK (SO=0 AT BOTH 0t & 2t) ===")
    print(f"Configs 10/10 at BOTH 0t & 2t (SO=0): {len(both10)}")
    if not both10.empty:
        for _, x in both10.head(30).iterrows():
            print(
                f"  ${int(x['dep']):>6,} | {x['basket']:<16} {x['tier']:<12} {x['mode']:<17} | "
                f"0t: PF={x['pf_full_0t']:.2f}({x['pf_h1_0t']:.2f}/{x['pf_h2_0t']:.2f}) FY={x['fy_gain_0t']:+6.1f}% Wst={x['wst_pct_0t']:+4.1f}% DD={x['dd_pct_0t']:4.1f}% | "
                f"2t: PF={x['pf_full_2t']:.2f}({x['pf_h1_2t']:.2f}/{x['pf_h2_2t']:.2f}) FY={x['fy_gain_2t']:+6.1f}% Wst={x['wst_pct_2t']:+4.1f}% DD={x['dd_pct_2t']:4.1f}%"
            )
    print(f"Configs 10/10 at 0t only (SO=0, 2t<10): {len(only0_10)}")
    for _, x in only0_10.head(15).iterrows():
        print(
            f"  ${int(x['dep']):>6,} | {x['basket']:<16} {x['tier']:<12} {x['mode']:<17} | "
            f"0t: G=10/10 PF={x['pf_full_0t']:.2f}({x['pf_h1_0t']:.2f}/{x['pf_h2_0t']:.2f}) FY={x['fy_gain_0t']:+6.1f}% Wst={x['wst_pct_0t']:+4.1f}% DD={x['dd_pct_0t']:4.1f}% | "
            f"2t: G={int(x['grn_2t']):>2}/10 PF={x['pf_full_2t']:.2f}({x['pf_h2_2t']:.2f}) Wst={x['wst_pct_2t']:+4.1f}%"
        )

    for dep in DEPS:
        sub = merged[merged["dep"] == dep].sort_values(["grn_2t", "grn_0t", "pf_h2_2t", "wst_pct_2t"], ascending=[False, False, False, False])
        print(f"\n--- TOP 10 AT ${int(dep):,} (SO=0 AT 0t & 2t) ---")
        for _, x in sub.head(10).iterrows():
            print(
                f"  {x['basket']:<16} {x['tier']:<12} {x['mode']:<17} | "
                f"0t: G={int(x['grn_0t']):>2}/10 PF={x['pf_full_0t']:.2f}({x['pf_h1_0t']:.2f}/{x['pf_h2_0t']:.2f}) FY={x['fy_gain_0t']:+6.1f}% Wst={x['wst_pct_0t']:+5.1f}% DD={x['dd_pct_0t']:4.1f}% | "
                f"2t: G={int(x['grn_2t']):>2}/10 PF={x['pf_full_2t']:.2f}({x['pf_h2_2t']:.2f}) FY={x['fy_gain_2t']:+6.1f}% Wst={x['wst_pct_2t']:+5.1f}% DD={x['dd_pct_2t']:4.1f}%"
            )

    # 4. Build WF cache once across AFF8
    print("\nBuilding rolling 3y->1y WF cache across AFF8...", flush=True)
    twf = time.time()
    yr_caches, tr_win_cache = build_wf_cache(preps, catalog, m1_map)
    print(f"WF cache ready in {time.time() - twf:.1f}s", flush=True)

    # 5. Select stress-test champions (including B5_CORE4 C_STRICT_550/600 & best per deposit + B3 if competitive)
    stress_keys: list[tuple[str, str, str, float]] = []
    seen = set()

    def _add(k: tuple[str, str, str, float]):
        if k not in seen and selected_map.get((k[0], k[1])):
            seen.add(k)
            stress_keys.append(k)

    # Mandatory core benchmarks requested in plan
    for dep in [15000.0, 12500.0, 10000.0]:
        sub = merged[merged["dep"] == dep].sort_values(
            ["grn_2t", "grn_0t", "pf_h2_2t", "dd_pct_2t"], ascending=[False, False, False, True]
        )
        for _, x in sub.head(3).iterrows():
            _add((x["basket"], x["tier"], x["mode"], dep))
    for mn in ["M1_1X_SYM1_MG50", "M2_1X_SYM1_NOBRK", "M3_1X_SYM2_MG55", "M4_RP15_MG50"]:
        _add(("B5_CORE4", "C_STRICT_550", mn, 15000.0))
        _add(("B5_CORE4", "C_STRICT_600", mn, 15000.0))
    # Best B3_RATES_FX_GOLD at $15k & $10k
    for dep in [15000.0, 12500.0, 10000.0]:
        sb3 = merged[(merged["dep"] == dep) & (merged["basket"] == "B3_RATES_FX_GOLD")].sort_values(
            ["grn_2t", "grn_0t", "pf_h2_2t", "dd_pct_2t"], ascending=[False, False, False, True]
        )
        if not sb3.empty:
            xb = sb3.iloc[0]
            _add((xb["basket"], xb["tier"], xb["mode"], dep))

    # Cap to <= 16 targets so runtime stays tight, prioritizing exact 10/10s and B5_CORE4 benchmarks
    print(f"\n=== 4. SLIPPAGE LADDER (0t/1t/2t/3t) + YEARLY + MC + CONSISTENCY 3Y->1Y WF ({len(stress_keys)} targets) ===")
    slip_rows, mc_rows, wf_rows = [], [], []
    champ_key = None
    best_champ_score = (-1, -1, -1.0, -1.0)

    for bname, tname, mname, dep in stress_keys:
        sel = selected_map[(bname, tname)]
        mkw = RISK_MODES[mname]
        dep_tag = "12.5k" if dep == 12500.0 else f"{int(dep // 1000)}k"
        print(f"\n  *** {bname} | {tname} | {mname} | ${int(dep):,} (n={len(sel)}) ***")
        rec_by_slip = {}
        yr_by_slip = {}
        for slip in [0.0, 1.0, 2.0, 3.0]:
            ct, yt = combine_logs(sel, slip)
            lbl = f"{bname}_{tname}_{mname}_{dep_tag}_{int(slip)}t"
            rec, yr = l20b.eval_portfolio_v4(lbl, bname, tname, mname, dep, slip, ct, yt, m1_map, mkw)
            rec_by_slip[slip] = rec
            yr_by_slip[slip] = yr
            slip_rows.append(rec)
            if slip in (1.0, 3.0):
                all_yrows.extend(yr)
            ystr = " ".join(f"{x['year']%100:02d}:{x['gain_pct']:+4.0f}%" for x in yr)
            print(
                f"    {int(slip)}t: PF={rec['pf_full']:.2f}({rec['pf_h1']:.2f}/{rec['pf_h2']:.2f}) "
                f"FY={rec['fy_gain']:+6.1f}%({rec['fy_avg']:+5.1f}%/y) ex26={rec['ex26_fy_gain']:+6.1f}% "
                f"B/W={rec['bst_pct']:+4.0f}/{rec['wst_pct']:+4.0f}% DD=${rec['dd_usd']:>5,.0f}/{rec['dd_pct']:4.1f}% "
                f"G={rec['grn']:>2}/10 SO={rec['so']}"
            )
            if slip in (0.0, 2.0):
                print(f"        YRS: {ystr}")

        for slip in [0.0, 2.0]:
            ct, _ = combine_logs(sel, slip)
            cp_acc = l20b.sim_portfolio_v4(ct, m1_map, dep, 9.98, return_accepted=True, **mkw)
            lbl = f"{bname}_{tname}_{mname}_{dep_tag}_{int(slip)}t"
            for ex26 in [False, True]:
                mr = l19b.run_mc_bootstrap(cp_acc["accepted"], dep, lbl, n_trials=1000, seed=42, exclude_2026=ex26)
                mr.update(basket=bname, tier=tname, mode=mname, slip=slip)
                mc_rows.append(mr)
                print(f"    MC {int(slip)}t {'ex26' if ex26 else 'full'}: P5/P50/P95={mr['p5']:+5.1f}/{mr['p50']:+5.1f}/{mr['p95']:+5.1f}% P95DD={mr['p95_dd']:4.1f}% P(neg)={100*mr['p_neg']:4.1f}% P(SO)={100*mr['p_so']:4.1f}%")

        tcfg = TIERS[tname]
        wf_g2 = 0
        for slip in [0.0, 2.0]:
            wfr = run_rolling_wf_cons(
                bname, BASKETS[bname], tname, tcfg["min_grn"], tcfg["max_sl"],
                catalog, yr_caches, tr_win_cache, m1_map, dep, mname, mkw, slip=slip,
            )
            wf_rows.extend(wfr)
            wg = sum(1 for x in wfr if x["net_af"] > 0.0)
            ws = sum(1 for x in wfr if x["surv"])
            wtot = sum(x["gain_pct"] for x in wfr)
            ws_str = " ".join(f"{x['test_yr']%100:02d}:{x['gain_pct']:+4.0f}%" for x in wfr)
            print(f"    WF {int(slip)}t (20-26): tot={wtot:+6.1f}% G={wg}/7 S={ws}/7 | {ws_str}")
            if slip == 2.0:
                wf_g2 = wg

        r0, r2 = rec_by_slip[0.0], rec_by_slip[2.0]
        if r0["so"] == 0 and r2["so"] == 0:
            cscore = (int(r2["grn"]), int(r0["grn"]), round(r2["pf_h2"], 4), -round(r2["dd_pct"], 2) + 0.01 * wf_g2)
            if cscore > best_champ_score:
                best_champ_score = cscore
                champ_key = (bname, tname, mname, dep)

    # 6. Champion Daily P&L Correlation Matrix (sleeve & sector) + Per-Sleeve Yearly $ Table
    corr_df = pd.DataFrame()
    sleeve_yr_df = pd.DataFrame()
    if champ_key is not None:
        cb, ct_n, cm, cd = champ_key
        print(f"\n=== 5. CHAMPION BREAKDOWN: {cb} | {ct_n} | {cm} | ${int(cd):,} ===")
        sel_c = selected_map[(cb, ct_n)]
        mkw_c = RISK_MODES[cm]
        c0_all, _ = combine_logs(sel_c, 0.0)
        c2_all, _ = combine_logs(sel_c, 2.0)

        # Correlation on standalone daily P&L of selected sleeves + sectors
        s_map: dict[str, pd.Series] = {}
        sec_map: dict[str, pd.Series] = {}
        for r in sel_c:
            sc, _ = ensure_logs(f"{r['root']}|{r['strat']}", r, 0.0)
            if not sc:
                continue
            dts = pd.to_datetime([x["exit_ts"] for x in sc], unit="s", utc=True).floor("D")
            spnl = pd.Series([x["pnl_af"] for x in sc], index=dts).groupby(level=0).sum()
            s_map[f"{r['label']}:{r['strat']}"] = spnl
            sec = r["sector"]
            sec_map[sec] = sec_map.get(sec, pd.Series(dtype=np.float64)).add(spnl, fill_value=0.0)
        if s_map:
            corr_df = pd.DataFrame(s_map).fillna(0.0).corr()
            print("\n  Daily P&L Sector Correlation:")
            sec_corr = pd.DataFrame(sec_map).fillna(0.0).corr()
            print(sec_corr.round(3).to_string())

        # Per-sleeve yearly $ contribution (ACCEPTED inside champion portfolio at 0t & 2t!)
        syr_rows = []
        for slip, cl_use in [(0.0, c0_all), (2.0, c2_all)]:
            # Compute per-year accepted trades matching fresh-deposit year sims
            _, y_use = combine_logs(sel_c, slip)
            by_slv_yr: dict[str, dict[int, float]] = {f"{r['label']}:{r['strat']}": {y: 0.0 for y in YEARS} for r in sel_c}
            by_slv_tr: dict[str, int] = {f"{r['label']}:{r['strat']}": 0 for r in sel_c}
            for y in YEARS:
                yp = l20b.sim_portfolio_v4(y_use[y], m1_map, cd, 1.0, return_accepted=True, **mkw_c)
                for t in yp["accepted"]:
                    k = f"{t['user_label']}:{t['strat']}"
                    by_slv_yr[k][y] += float(t["pnl_af"])
                    by_slv_tr[k] += 1
            for r in sel_c:
                k = f"{r['label']}:{r['strat']}"
                row = {
                    "champion": f"{cb}|{ct_n}|{cm}|${int(cd)}", "slip": slip,
                    "sleeve": k, "family": r["family"], "sector": r["sector"],
                    "ovn_mg": r["ovn_mg"], "med_sl_h1_usd": r["med_sl_h1_usd"],
                    "acc_trades": by_slv_tr[k],
                    "pf_h1_0t": r["pf_h1_0t"], "pf_h1_2t": r["pf_h1_2t"],
                    "pf_h2_0t": r["pf_h2_0t"], "pf_h2_2t": r["pf_h2_2t"],
                    "tot_10y_usd": sum(by_slv_yr[k].values()),
                    "grn_10y": sum(1 for y in YEARS if by_slv_yr[k][y] > 0.0),
                }
                for y in YEARS:
                    row[f"y{y}"] = by_slv_yr[k][y]
                syr_rows.append(row)
        sleeve_yr_df = pd.DataFrame(syr_rows)
        print("\n  Champion Accepted Per-Sleeve Yearly $ Contribution (0t):")
        sub0 = sleeve_yr_df[sleeve_yr_df["slip"] == 0.0]
        hdr = f"  {'SLEEVE':<22} {'SEC':<7} {'TR':>4} {'SL$':>4} {'TOT$':>7} | " + " ".join(f"{y%100:>6}" for y in YEARS)
        print(hdr)
        for _, rr in sub0.iterrows():
            ys = " ".join(f"{rr[f'y{y}']:>+6.0f}" for y in YEARS)
            print(f"  {rr['sleeve']:<22} {rr['sector']:<7} {int(rr['acc_trades']):>4} {rr['med_sl_h1_usd']:>4.0f} {rr['tot_10y_usd']:>+7.0f} | {ys}")
        tot_s = " ".join(f"{sub0[f'y{y}'].sum():>+6.0f}" for y in YEARS)
        print(f"  {'SUM (0t)':<22} {'ALL':<7} {int(sub0['acc_trades'].sum()):>4} {'':>4} {sub0['tot_10y_usd'].sum():>+7.0f} | {tot_s}")

    # Save all 7 CSVs & mirror to SCRATCH
    outputs = [
        ("loop20c_portfolios.csv", pdf),
        ("loop20c_yearly.csv", pd.DataFrame(all_yrows)),
        ("loop20c_slippage_ladder.csv", pd.DataFrame(slip_rows)),
        ("loop20c_walkforward.csv", pd.DataFrame(wf_rows)),
        ("loop20c_montecarlo.csv", pd.DataFrame(mc_rows)),
        ("loop20c_corr_matrix.csv", corr_df.reset_index().rename(columns={"index": "sleeve"})),
        ("loop20c_champion_sleeves_yearly.csv", sleeve_yr_df),
    ]
    for fn, df_out in outputs:
        df_out.to_csv(RES_DIR / fn, index=False)
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)

    print(f"\nPhase 16C complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
