#!/usr/bin/env python3
"""Phase 11 Step 3: Combined Portfolio Upgrade Comparison (Phase 10 vs Phase 11).

Tests:
  - Exact 9x9 daily P&L correlation across Phase 10/11 Track 1 (S1, S2, S3, N1, N3)
    and qualifying Track 2 web-researched winners (W1, W3a, W4, W6).
  - Causal M1-bucketed shared-account intrabar MTM equity simulation (both Continuous
    2017-2026 and 10 independent Fresh-Deposit calendar years 2017-2026).
  - Full contracts ($197,635), CME-5 Micros ($29,154, $1.50/$4.50 fee),
    and CME-4 Micros ex-SIL ($7,800, $1.50 fee).
  - Zero look-ahead: uses exact H1-selected symbol baskets from loop10/11a/11b.
  - Also double-checks W3a standalone on C25 vs NC and checks 2x cost stress on
    N1_P11, N3_P11, and S1_P11 so every promoted strategy has a verified 2x stress PF.

Outputs:
  scratch/loop11c_upgrade_summary.csv
  scratch/loop11c_upgrade_yearly.csv
  scratch/loop11c_corr_matrix.csv
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRATCH = Path(__file__).parent
sys.path.insert(0, str(SCRATCH))
import mt5_parity_engine as mp
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import loop7a_sleeve_opt as l7a
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10
import loop11a_deep_opt_winners as l11a
import loop11b_new_web_strategies as l11b
import sr_tl_lib as st

SYMBOLS = mp.SYMBOLS
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"
CME5 = l10.CME5
CME4 = l10.CME4
MICRO_DIV = l10.MICRO_DIV


def build_all_preps(F: dict, gmeta) -> dict:
    """Build causal signal arrays for Phase 10, Phase 11 Track 1, and Track 2 winners."""
    preps = l10.build_strategy_preps(F)

    # Extra H4 lr2 frames needed for S1_P11
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    h4_lr2 = {
        s: st.add_causal_trendlines(
            st.add_causal_sr_zones(l7a._add_extra_cols(l5.build_tf_frame(s, "H4", dmaps[s])), left=2, right=2),
            left=2, right=2,
        )
        for s in SYMBOLS
    }
    h4_h1_lr2 = {
        s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(F["h1"][s], h4_lr2[s]), h4_lr2[s])
        for s in SYMBOLS
    }

    # Attach D1 sma20 and ibs to d1 / d1_h1
    for s in SYMBOLS:
        df = F["d1"][s]
        if "sma20" not in df.columns:
            df["sma20"] = pd.Series(df["c"].to_numpy(dtype=np.float64)).rolling(20, min_periods=20).mean().to_numpy()
        rng = np.maximum(df["h"].to_numpy() - df["l"].to_numpy(), mp.MT5_SPECS[s][3])
        df["ibs"] = (df["c"].to_numpy() - df["l"].to_numpy()) / rng
        m = F["d1_h1"][s]
        de = df[["close_time", "sma20", "ibs"]].rename(
            columns={"close_time": "h_close_time", "sma20": "hx_sma20", "ibs": "h_ibs"}
        )
        mg = m[["h_close_time"]].merge(de, on="h_close_time", how="left")
        m["hx_sma20"] = mg["hx_sma20"].to_numpy()
        m["h_ibs"] = mg["h_ibs"].to_numpy()

    # S1_P11: H1, LR2, B25, H4_SMA200, VR>=1.2, EU_US, SL1, H48, T15B, FIX25, L
    s1_p11 = {}
    for s in SYMBOLS:
        m = h4_h1_lr2[s]
        c = m["c"].to_numpy()
        cp = l9b._prev(c)
        hc, hatr, hs200 = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_sma200"].to_numpy()
        tsup, tres = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
        ha_ok = np.isfinite(hatr) & (hatr > 0)
        up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + 0.25 * hatr)
        dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - 0.25 * hatr)
        raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
        gu, gd = np.isfinite(hs200) & (hc > hs200), np.isfinite(hs200) & (hc < hs200)
        sig = np.where(gu & (raw == 1), 1, np.where(gd & (raw == -1), -1, 0)).astype(np.int8)
        vr = m["vr"].to_numpy(dtype=np.float64)
        sig = np.where(np.isfinite(vr) & (vr >= 1.2) & l9b._sess_mask(m, "EU_US") & l9b._valid_hct_mask(m), sig, 0).astype(np.int8)
        s1_p11[s] = {"tf_meta": gmeta(f"h4_h1_lr2_{s}", m), "sig": sig, "atr": hatr, "warm": 205}
    preps["S1_P11"] = s1_p11

    # N1_P11: H4, ATR85, D30, VR14, SMA200, SL2, H24, T15, L, C15
    n1_p11 = {}
    for s in SYMBOLS:
        m = F["h4_lr3"][s]
        h_s = pd.Series(m["h"].to_numpy(dtype=np.float64))
        c = m["c"].to_numpy(dtype=np.float64)
        atr = m["atr"].to_numpy(dtype=np.float64)
        sq = (atr / pd.Series(atr).rolling(50, min_periods=50).mean().to_numpy()) <= 0.85
        dh = h_s.shift(1).rolling(30, min_periods=30).max().to_numpy()
        vr = m["vr"].to_numpy(dtype=np.float64)
        s2 = m["sma200"].to_numpy()
        sig = np.where(sq & np.isfinite(vr) & (vr >= 1.4) & np.isfinite(s2) & (c > s2) & np.isfinite(dh) & (c > dh), 1, 0).astype(np.int8)
        n1_p11[s] = {"tf_meta": gmeta(f"h4_lr3_{s}", m), "sig": sig, "atr": atr, "warm": 490}
    preps["N1_P11"] = n1_p11

    # N3_P11: H1, A0-8, E12-17, D1_20GT50, R20, RNG05, H12, NO, L, C25
    n3_p11 = {}
    for s in SYMBOLS:
        m = F["d1_h1"][s]
        s20, s50 = m["hx_sma20"].to_numpy(), m["h_sma50"].to_numpy()
        tu = np.isfinite(s20) & np.isfinite(s50) & (s20 > s50)
        td = np.isfinite(s20) & np.isfinite(s50) & (s20 < s50)
        sig, rng_arr = l11a._build_asian_custom(m, m["h_atr"].to_numpy(), 0, 800, 1200, 1700, 2.0, 0.0, tu, td)
        vr = m["vr"].to_numpy(dtype=np.float64)
        sig = np.where(np.isfinite(vr) & (vr >= 1.2) & l9b._valid_hct_mask(m), sig, 0).astype(np.int8)
        n3_p11[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "sl_override": rng_arr, "warm": 205}
    preps["N3_P11"] = n3_p11

    # W1: H1 Zarattini Noise-Area NY 12-20, mult=1.0, D1 SMA50, SL1.5, H8, NO, L, C15
    w1_p = {}
    for s in SYMBOLS:
        m = F["d1_h1"][s]
        sig = l11b.build_zarattini_sig(m, 1200, 2000, 1.0, True)
        w1_p[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
    preps["W1"] = w1_p

    # W3a: D1 IBS<=0.15, SMA200, exit prev_h, SL1.5, H10, L, NC (and test C25!)
    w3a_p = {}
    for s in SYMBOLS:
        m = F["d1"][s]
        c, ibs, s200, ph = m["c"].to_numpy(), m["ibs"].to_numpy(), m["sma200"].to_numpy(), m["prev_h"].to_numpy()
        sig = np.where(np.isfinite(s200) & (c > s200) & np.isfinite(ibs) & (ibs <= 0.15), 1, 0).astype(np.int8)
        ex_s = np.where(np.isfinite(ph) & (c > ph), 1, 0).astype(np.int8)
        w3a_p[s] = {"tf_meta": gmeta(f"d1_{s}", m), "sig": sig, "exit_sig": ex_s, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
    preps["W3a"] = w3a_p

    # W4: H1 NY2H TH1.75 S50 SL2.0 H8 L C25
    w4_p = {}
    for s in SYMBOLS:
        m = F["d1_h1"][s]
        sig = l11b.build_session_mom_sig(m, 1200, 1400, 1.75, True)
        w4_p[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
    preps["W4"] = w4_p

    # W6: D1 Donchian 40, ER0, VR>=1.2, SL2.5, TRL3.0, H30, L, FIX25
    w6_p = {}
    for s in SYMBOLS:
        m = F["d1"][s]
        hs = pd.Series(m["h"].to_numpy())
        c, vr = m["c"].to_numpy(), m["vr"].to_numpy()
        dh = hs.shift(1).rolling(40, min_periods=40).max().to_numpy()
        sig = np.where(np.isfinite(vr) & (vr >= 1.2) & np.isfinite(dh) & (c > dh), 1, 0).astype(np.int8)
        w6_p[s] = {"tf_meta": gmeta(f"d1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
    preps["W6"] = w6_p

    return preps


# (fam, sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, dir_mode, cap_mode, risk_pct, use_rng05, h1_sel)
STRATS = {
    # Phase 10 baselines
    "S1_L":    ("S1",     1.0,  0.0, 96, 3, 1.0, 1.5, 1, "dynamic_eq",  15.0, False, ["GCE", "SIE", "CLE", "NGE", "PLE"]),
    "S1_B":    ("S1",     1.0,  0.0, 96, 3, 1.0, 1.2, 0, "dynamic_eq",  15.0, False, ["GCE", "CLE", "NGE"]),
    "S2_TRL":  ("S2",     1.5,  0.0, 12, 3, 0.0, 1.0, 0, "dynamic_eq",  15.0, False, ["GCE", "SIE"]),
    "S3_NC":   ("S3",     1.25, 2.0, 96, 0, 0.0, 0.0, 1, "none",        15.0, False, ["GCE", "SIE", "CPE", "ZSE", "ZCE"]),
    "N1_L":    ("N1",     2.0,  0.0, 24, 3, 0.0, 1.5, 1, "dynamic_eq",  15.0, False, ["GCE", "SIE", "NGE", "CPE", "PLE"]),
    "N3_L":    ("N3",     1.5,  0.0, 12, 0, 0.0, 0.0, 1, "dynamic_eq",  15.0, False, ["GCE", "SIE", "NGE", "CPE"]),
    # Phase 11 Track 1 upgrades
    "S1_P11":  ("S1_P11", 1.0,  0.0, 48, 3, 1.0, 1.5, 1, "fixed_start", 25.0, False, ["GCE", "SIE", "CLE", "NGE", "PLE", "ZSE"]),
    "N1_P11":  ("N1_P11", 2.0,  0.0, 24, 3, 0.0, 1.5, 1, "dynamic_eq",  15.0, False, ["GCE", "SIE", "NGE", "CPE", "PLE"]),
    "N3_P11":  ("N3_P11", 1.5,  0.0, 12, 0, 0.0, 0.0, 1, "dynamic_eq",  25.0, True,  ["GCE", "SIE", "CLE", "NGE", "CPE"]),
    # Phase 11 Track 2 web-researched winners (exact H1-selected symbols from loop11b)
    "W1_NY":   ("W1",     1.5,  0.0,  8, 0, 0.0, 0.0, 1, "dynamic_eq",  15.0, False, ["GCE", "NGE", "CPE"]),
    "W3a_NC":  ("W3a",    1.5,  0.0, 10, 0, 0.0, 0.0, 1, "none",        15.0, False, ["GCE", "SIE", "CLE", "CPE"]),
    "W3a_C25": ("W3a",    1.5,  0.0, 10, 0, 0.0, 0.0, 1, "dynamic_eq",  25.0, False, ["GCE", "SIE", "CLE", "CPE"]),
    "W4_NY":   ("W4",     2.0,  0.0,  8, 0, 0.0, 0.0, 1, "dynamic_eq",  25.0, False, ["GCE", "NGE", "ZSE", "ZCE"]),
    "W6_DON":  ("W6",     2.5,  0.0, 30, 3, 0.0, 3.0, 1, "fixed_start", 25.0, False, ["GCE", "SIE", "NGE", "CPE"]),
}


def run_one(preps: dict, m1_map: dict, sn: str, sym: str, start_ts: int, end_ts: int,
            contract_div: float = 1.0, rt_fee: float = mp.RT_FEE_USD) -> tuple[dict, list[dict]]:
    fam, sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, dmode, cap, rpct, use_rng05, _ = STRATS[sn]
    pd_s = preps[fam][sym]
    atr = pd_s["atr"]
    sl_arr = (0.5 * pd_s["sl_override"]) if use_rng05 else (sl_m * atr)
    r = mp.sim_mt5_parity(
        pd_s["tf_meta"], m1_map[sym], sym, pd_s["sig"], sl_arr,
        (tp_m * atr) if tp_m > 0 else None,
        hold_bars=hold_b, risk_pct=rpct, sl_cap_mode=cap,
        spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
        trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
        warmup_bars=pd_s["warm"], dir_mode=dmode,
        exit_sig_arr=pd_s.get("exit_sig"),
        start_ts=start_ts, end_ts=end_ts,
        contract_div=contract_div, rt_fee=rt_fee,
        return_trades=True,
    )
    tl = r.pop("trades_log")
    for t in tl:
        t["symbol"] = sym; t["strat"] = sn
        t["margin_eff"] = r["margin_eff"]; t["dpp_eff"] = r["dpp_eff"]; t["rt_fee"] = rt_fee
    return r, tl


def main():
    t0 = time.time()
    print("Loading frames & M1 caches...", flush=True)
    F = l7a.build_all_frames()
    m1_map = {s: mp.load_m1(s) for s in SYMBOLS}
    meta_cache: dict = {}
    def gmeta(key: str, df: pd.DataFrame) -> dict:
        if key not in meta_cache:
            meta_cache[key] = mp.prep_tf_arrays(df)
        return meta_cache[key]
    preps = build_all_preps(F, gmeta)
    print(f"Ready in {time.time() - t0:.1f}s", flush=True)

    # 1) 2x cost stress verification for S1_P11, N1_P11, N3_P11 (+ confirm W3a_NC / W3a_C25)
    print("\n=== 2x ALL-COST STRESS CHECK (GCE & SIE) ===")
    for sn in ["S1_P11", "N1_P11", "N3_P11", "W1_NY", "W3a_NC", "W3a_C25", "W4_NY", "W6_DON"]:
        parts = []
        for s in ("GCE", "SIE"):
            sp_1x = mp.MT5_SPECS[s][6] * (mp.MT5_SPECS[s][2] * mp.MT5_SPECS[s][0])
            r1, _ = run_one(preps, m1_map, sn, s, FULL_START, FULL_END, 1.0, 4.50)
            r2, _ = run_one(preps, m1_map, sn, s, FULL_START, FULL_END, 1.0, 9.00 + sp_1x)
            parts.append(f"{s}: {r1['pf_full']:.2f}->{r2['pf_full']:.2f} (DD {r2['eq_dd_pct']:.1f}%)")
        print(f"  {sn:<8}: " + " | ".join(parts))

    # 2) Full 10x10 daily P&L correlation matrix (H1-SEL trades, Full contracts)
    corr_keys = ["S1_L", "S1_P11", "S2_TRL", "S3_NC", "N1_P11", "N3_P11", "W1_NY", "W3a_NC", "W4_NY", "W6_DON"]
    d_cols = {}
    for sn in corr_keys:
        dm = {}
        for s in STRATS[sn][11]:
            _, tl = run_one(preps, m1_map, sn, s, FULL_START, FULL_END)
            for t in tl:
                day = pd.Timestamp(t["exit_ts"], unit="s", tz="UTC").floor("D")
                dm[day] = dm.get(day, 0.0) + t["pnl_af"]
        d_cols[sn] = pd.Series(dm)
    cmat = pd.DataFrame(d_cols).fillna(0.0).corr()
    cmat.to_csv(SCRATCH / "loop11c_corr_matrix.csv")
    print("\n=== DAILY P&L CORRELATION MATRIX (H1-SEL, 2017-2026) ===")
    print(cmat.round(3).to_string())

    # 3) Portfolio definitions: (name, strats, sym_allow, is_micro, rt_fee)
    p10_5 = ["S1_L", "S2_TRL", "S3_NC", "N1_L", "N3_L"]
    p10_ls = ["S1_B", "S2_TRL", "S3_NC", "N1_L", "N3_L"]
    p11_5k = ["S1_L", "S2_TRL", "S3_NC", "N1_P11", "N3_P11"]
    p11_5a = ["S1_P11", "S2_TRL", "S3_NC", "N1_P11", "N3_P11"]
    p11_6 = p11_5k + ["W3a_NC"]
    p11_7 = p11_6 + ["W6_DON"]
    p11_8 = p11_7 + ["W4_NY"]
    p11_9 = p11_8 + ["W1_NY"]
    p11_9_ls = ["S1_B", "S2_TRL", "S3_NC", "N1_P11", "N3_P11", "W3a_NC", "W6_DON", "W4_NY", "W1_NY"]
    p11_8_w1swap = ["S1_L", "S2_TRL", "S3_NC", "N1_P11", "W1_NY", "W3a_NC", "W6_DON", "W4_NY"]
    p11_8_c25 = p11_5k + ["W3a_C25", "W6_DON", "W4_NY"]

    PORTFOLIOS = [
        ("P10_P1_FULL_5STRAT",      p10_5,        SYMBOLS, False, 4.50),
        ("P10_P2_FULL_LS_MIX",      p10_ls,       SYMBOLS, False, 4.50),
        ("P11_5STRAT_KEEP_S1",      p11_5k,       SYMBOLS, False, 4.50),
        ("P11_5STRAT_ALL_OPT",      p11_5a,       SYMBOLS, False, 4.50),
        ("P11_6STRAT_PLUS_W3a",     p11_6,        SYMBOLS, False, 4.50),
        ("P11_7STRAT_W3a_W6",       p11_7,        SYMBOLS, False, 4.50),
        ("P11_8STRAT_W3a_W6_W4",    p11_8,        SYMBOLS, False, 4.50),
        ("P11_8STRAT_W3aC25_W6_W4", p11_8_c25,    SYMBOLS, False, 4.50),
        ("P11_8STRAT_W1_NO_N3",     p11_8_w1swap, SYMBOLS, False, 4.50),
        ("P11_9STRAT_ALL_NEW",      p11_9,        SYMBOLS, False, 4.50),
        ("P11_9STRAT_LS_MIX",       p11_9_ls,     SYMBOLS, False, 4.50),
        ("P10_CME5_MICRO_150",      p10_5,        CME5,    True,  1.50),
        ("P11_CME5_5STRAT_150",     p11_5k,       CME5,    True,  1.50),
        ("P11_CME5_8STRAT_150",     p11_8,        CME5,    True,  1.50),
        ("P11_CME5_9STRAT_150",     p11_9,        CME5,    True,  1.50),
        ("P11_CME5_9STRAT_450",     p11_9,        CME5,    True,  4.50),
        ("P10_CME4_MICRO_150",      p10_5,        CME4,    True,  1.50),
        ("P11_CME4_5STRAT_150",     p11_5k,       CME4,    True,  1.50),
        ("P11_CME4_8STRAT_150",     p11_8,        CME4,    True,  1.50),
        ("P11_CME4_9STRAT_150",     p11_9,        CME4,    True,  1.50),
    ]

    # Cache (sn, sym, is_micro, fee, window) trade logs so shared components run once!
    t_cache: dict = {}
    def get_trades(sn: str, sym: str, is_micro: bool, fee: float, w_key: str, s_ts: int, e_ts: int) -> list[dict]:
        k = (sn, sym, is_micro, fee, w_key)
        if k not in t_cache:
            cdiv = MICRO_DIV[sym] if is_micro else 1.0
            _, tl = run_one(preps, m1_map, sn, sym, s_ts, e_ts, cdiv, fee)
            t_cache[k] = tl
        return t_cache[k]

    sum_rows, yr_rows = [], []
    for pname, slist, sallow, is_mic, fee in PORTFOLIOS:
        dep = sum((5.0 * mp.MT5_SPECS[s][5] / (MICRO_DIV[s] if is_mic else 1.0)) for s in sallow)
        c_logs = []
        for sn in slist:
            for s in STRATS[sn][11]:
                if s in sallow:
                    c_logs.extend(get_trades(sn, s, is_mic, fee, "FULL", FULL_START, FULL_END))
        cp = l10.sim_shared_portfolio(c_logs, m1_map, dep, 9.98)

        yr_nets, yr_gains, yr_ddu, yr_ddp, yr_mo, yr_mg = [], [], [], [], [], []
        grn = srv = so_cnt = 0
        for y in YEARS:
            ys, ye = Y_BOUNDS[y]
            yl = []
            for sn in slist:
                for s in STRATS[sn][11]:
                    if s in sallow:
                        yl.extend(get_trades(sn, s, is_mic, fee, str(y), ys, ye))
            yp = l10.sim_shared_portfolio(yl, m1_map, dep, 1.0)
            yr_nets.append(yp["net_af"]); yr_gains.append(yp["total_gain_pct"])
            yr_ddu.append(yp["max_dd_usd"]); yr_ddp.append(yp["max_dd_pct"])
            yr_mo.append(yp["max_open"]); yr_mg.append(yp["peak_mg_pct"])
            if yp["net_af"] > 0: grn += 1
            if yp["surv"]: srv += 1
            so_cnt += yp["stopout"]
            yr_rows.append({
                "portfolio": pname, "year": y, "dep": dep, "trades": yp["trades"],
                "pf": yp["pf"], "net_af": yp["net_af"], "gain_pct": yp["total_gain_pct"],
                "max_dd_usd": yp["max_dd_usd"], "max_dd_pct": yp["max_dd_pct"],
                "max_open": yp["max_open"], "peak_mg_pct": yp["peak_mg_pct"], "stopout": yp["stopout"],
            })

        wi = int(np.argmax(yr_ddp))
        tot_fy_g = 100.0 * sum(yr_nets) / dep
        sum_rows.append({
            "portfolio": pname, "fee": fee, "dep": dep, "trades": cp["trades"],
            "c_pf": cp["pf"], "c_h1": cp["pf_h1"], "c_h2": cp["pf_h2"], "c_22_25": cp["pf_22_25"],
            "c_gain": cp["total_gain_pct"], "c_avg": cp["avg_yr_pct"],
            "c_ddu": cp["max_dd_usd"], "c_ddp": cp["max_dd_pct"],
            "fy_gain": tot_fy_g, "fy_avg": tot_fy_g / 9.98,
            "fy_med": float(np.median(yr_gains)), "fy_wst": min(yr_gains), "fy_bst": max(yr_gains),
            "fy_wst_ddu": yr_ddu[wi], "fy_wst_ddp": yr_ddp[wi],
            "mo": max(yr_mo), "mg_pct": max(yr_mg), "grn": grn, "srv": srv, "so": so_cnt,
        })

    sdf = pd.DataFrame(sum_rows)
    ydf = pd.DataFrame(yr_rows)
    sdf.to_csv(SCRATCH / "loop11c_upgrade_summary.csv", index=False)
    ydf.to_csv(SCRATCH / "loop11c_upgrade_yearly.csv", index=False)

    print("\n=== COMBINED PORTFOLIOS: PHASE 10 vs PHASE 11 UPGRADE (CONTINUOUS + 10 FRESH-DEPOSIT YEARS 2017-2026) ===")
    hdr = (f"{'Portfolio':<25} {'Dep($)':>8} {'Tr':>5} | {'C-PF(H1/H2/22-25)':<18} {'C-Gain%':>8} {'AvgYr':>6} {'C-DD($/%)':>15} | "
           f"{'FY-Gain%':>8} {'FY-Avg':>6} {'Wst/Bst':>13} {'WstDD($/%)':>15} {'MO/Mg%':>9} {'G/S':>5} {'SO':>2}")
    print(hdr)
    print("-" * len(hdr))
    for _, r in sdf.iterrows():
        pf_s = f"{r['c_pf']:.2f}({r['c_h1']:.2f}/{r['c_h2']:.2f}/{r['c_22_25']:.2f})"
        wb = f"{r['fy_wst']:+.0f}/{r['fy_bst']:+.0f}%"
        mm = f"{int(r['mo'])}/{r['mg_pct']:.0f}%"
        print(
            f"{r['portfolio']:<25} ${r['dep']:>7,.0f} {int(r['trades']):>5} | {pf_s:<18} {r['c_gain']:+7.1f}% {r['c_avg']:+5.1f}% "
            f"${r['c_ddu']:>6,.0f}/{r['c_ddp']:4.1f}% | {r['fy_gain']:+7.1f}% {r['fy_avg']:+5.1f}% {wb:>13} "
            f"${r['fy_wst_ddu']:>6,.0f}/{r['fy_wst_ddp']:4.1f}% {mm:>9} {int(r['grn']):>2}/{int(r['srv']):<2} {int(r['so']):>2}"
        )

    print("\n=== YEAR-BY-YEAR FRESH-DEPOSIT MATRIX (% Gain / Max DD%) ===")
    show_p = [
        "P10_P1_FULL_5STRAT", "P11_5STRAT_KEEP_S1", "P11_8STRAT_W3a_W6_W4",
        "P11_9STRAT_ALL_NEW", "P11_9STRAT_LS_MIX", "P10_CME5_MICRO_150",
        "P11_CME5_9STRAT_150", "P10_CME4_MICRO_150", "P11_CME4_9STRAT_150",
    ]
    print(f"{'Portfolio':<22} " + " ".join(f"{y:>8}" for y in YEARS))
    for p in show_p:
        sub = ydf[ydf["portfolio"] == p].set_index("year")
        cells = " ".join(f"{sub.loc[y,'gain_pct']:+4.0f}/{sub.loc[y,'max_dd_pct']:2.0f}%" for y in YEARS)
        print(f"{p:<22} {cells}")

    print(f"\nDONE loop11c in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
