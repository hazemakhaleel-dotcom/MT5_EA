#!/usr/bin/env python3
"""Phase 15A: 13-Symbol x Strategy Compatibility, Correlation & $10k-$15k Rating Audit.

Evaluates all 13 active AMP Futures symbols (PA excluded per user & AMP unavailability):
  - Existing 7 commodities: GCE(MGC/10), SIE(SIL/5), PLE(PL), CLE(WTI), NGE(NG), ZCE(ZC), ZSE(ZS)
  - Newly exported 6 financials: TUA(ZT 2Y), FVA(ZF 5Y), TYA(ZN 10Y), EEU(E7), EJY(J7), M6B(M6B)
  - Plus JY6 (6J/2) liquid reference diagnostic for thin EJY (J7)

Strictly causal: ranks/selects sleeves ONLY on H1 (2017-2021), audits untouched on OOS H2 (2022-2026),
2022-2025, 10 independent Fresh-Deposit calendar years, 2-tick stop slippage, and standalone $10k/$15k SO checks.

Outputs:
  research/results/loop19a_13sym_strat_matrix.csv
  research/results/loop19a_symbol_ratings.csv
  research/results/loop19a_symbol_corr.csv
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
import research_trials as rt
import loop1_pvt_discovery as l1
import loop3_pvt_composite as l3
import loop5_mtf_study as l5
import loop7a_sleeve_opt as l7a
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10
import loop11a_deep_opt_winners as l11a
import loop11b_new_web_strategies as l11b
import loop12b_untried_opts as l12b
import sr_tl_lib as st

CAND13 = list(mp.CAND13_UNIVERSE)
ALL_ROOTS = CAND13 + ["JY6"]
AFF9 = [s for s in CAND13 if mp.CAND13_SPECS[s][3] <= 2600.0]  # M6B,E7,ZC,ZT,ZF,J7,ZN,MGC,ZS
AFF9_6J = [("JY6" if s == "EJY" else s) for s in AFF9]

YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"


def register_extended_specs():
    """Populate rt.SPECS, l3.TICK_SIZE, l12b.SECTOR_MAP, l12b.DEFAULT_MAX_QTY for all 14 roots."""
    for s in ALL_ROOTS:
        dpp, _, pt, tick_sz, tick_val, _, med_sp_pts, _ = mp.MT5_SPECS[s]
        _, _, _, ovn_mg, _, sector = mp.CAND13_SPECS[s]
        med_sp_usd = med_sp_pts * pt * dpp
        if s not in rt.SPECS:
            rt.SPECS[s] = (dpp, tick_val, med_sp_usd, ovn_mg)
        if s not in l3.TICK_SIZE:
            l3.TICK_SIZE[s] = tick_sz
        l12b.SECTOR_MAP[s] = sector
        if s not in l12b.DEFAULT_MAX_QTY:
            l12b.DEFAULT_MAX_QTY[s] = 4 if s == "M6B" else 1


def build_frames_ext(syms: list[str] | None = None) -> dict:
    """Build strictly causal D1/H4/H1/M30 & MTF merged frames for any list of roots."""
    register_extended_specs()
    use = ALL_ROOTS if syms is None else syms
    dmaps = {s: l1.load_daily_levels(s) for s in use}
    d1 = {s: l7a._add_extra_cols(l5.build_tf_frame(s, "D1", dmaps[s])) for s in use}
    h4_base = {s: l7a._add_extra_cols(l5.build_tf_frame(s, "H4", dmaps[s])) for s in use}
    h4_lr2 = {s: st.add_causal_trendlines(st.add_causal_sr_zones(h4_base[s], left=2, right=2), left=2, right=2) for s in use}
    h4_lr3 = {s: st.add_causal_trendlines(st.add_causal_sr_zones(h4_base[s], left=3, right=3), left=3, right=3) for s in use}
    h1 = {s: l7a._add_extra_cols(l5.build_tf_frame(s, "H1", dmaps[s])) for s in use}
    m30 = {s: l7a._add_extra_cols(l5.build_tf_frame(s, "M30", dmaps[s])) for s in use}

    # Add causal D1 regime cols (sma20, ibs, chop14, ema20, sma5, adx14, atr_r50, atr_pct252)
    for s in use:
        df = d1[s]
        h = df["h"].to_numpy(dtype=np.float64)
        l = df["l"].to_numpy(dtype=np.float64)
        c = df["c"].to_numpy(dtype=np.float64)
        hs, ls, cs = pd.Series(h), pd.Series(l), pd.Series(c)
        atr = pd.Series(df["atr"].to_numpy(dtype=np.float64))
        tick_sz = mp.MT5_SPECS[s][3]
        df["sma20"] = cs.rolling(20, min_periods=20).mean().to_numpy()
        df["sma5"] = cs.rolling(5, min_periods=5).mean().to_numpy()
        df["ema20"] = cs.ewm(span=20, adjust=False).mean().to_numpy()
        df["ibs"] = (c - l) / np.maximum(h - l, tick_sz)
        df["atr_r50"] = (atr / atr.rolling(50, min_periods=50).mean()).to_numpy()
        df["atr_pct252"] = atr.rolling(252, min_periods=120).rank(pct=True).to_numpy()
        tr1 = pd.concat([(hs - ls), (hs - cs.shift(1)).abs(), (ls - cs.shift(1)).abs()], axis=1).max(axis=1)
        rng14 = hs.rolling(14, min_periods=14).max() - ls.rolling(14, min_periods=14).min()
        df["chop14"] = (100.0 * np.log10(tr1.rolling(14, min_periods=14).sum() / np.maximum(rng14, 1e-12)) / np.log10(14.0)).to_numpy()
        up_m = np.r_[0.0, np.diff(h)]
        dn_m = np.r_[0.0, -np.diff(l)]
        pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0)
        mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
        tr_np = tr1.to_numpy()
        tr14 = pd.Series(tr_np).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy()
        pdi = 100.0 * pd.Series(pdm).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy() / np.maximum(tr14, 1e-12)
        mdi = 100.0 * pd.Series(mdm).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy() / np.maximum(tr14, 1e-12)
        dx = 100.0 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-12)
        df["adx14"] = pd.Series(dx).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy()

    d1_h1 = {s: l5.merge_htf_to_ltf(h1[s], d1[s]) for s in use}
    for s in use:
        df = d1[s]
        m = d1_h1[s]
        de = df[["close_time", "sma20", "ibs"]].rename(columns={"close_time": "h_close_time", "sma20": "hx_sma20", "ibs": "h_ibs"})
        mg = m[["h_close_time"]].merge(de, on="h_close_time", how="left")
        m["hx_sma20"] = mg["hx_sma20"].to_numpy()
        m["h_ibs"] = mg["h_ibs"].to_numpy()

    h4_h1_lr2 = {s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(h1[s], h4_lr2[s]), h4_lr2[s]) for s in use}
    h4_m30_lr3 = {s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(m30[s], h4_lr3[s]), h4_lr3[s]) for s in use}
    return {
        "d1": d1, "h4_lr2": h4_lr2, "h4_lr3": h4_lr3,
        "h1": h1, "m30": m30,
        "d1_h1": d1_h1, "h4_h1_lr2": h4_h1_lr2, "h4_m30_lr3": h4_m30_lr3,
    }


def _build_s1_sig(m: pd.DataFrame, vr_min: float = 0.0, sess: str = "ACT") -> np.ndarray:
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
    mask = l9b._sess_mask(m, sess) & l9b._valid_hct_mask(m)
    if vr_min > 0.0:
        vr = m["vr"].to_numpy(dtype=np.float64)
        mask &= np.isfinite(vr) & (vr >= vr_min)
    return np.where(mask, sig, 0).astype(np.int8)


def build_xsmom_preps(F: dict, gmeta, basket: list[str], lb: int = 120, k_top: int = 1, dual: bool = True) -> dict:
    """Cross-sectional L-day vol-normalized momentum on any basket of >=4 symbols."""
    d1_dates, d1_close, d1_atr = {}, {}, {}
    for s in basket:
        df = F["d1"][s]
        dt = pd.to_datetime(df["open_time"], utc=True).dt.strftime("%Y-%m-%d")
        c = pd.Series(df["c"].to_numpy(dtype=np.float64), index=dt)
        a = pd.Series(df["atr"].to_numpy(dtype=np.float64), index=dt)
        c = c[~c.index.duplicated(keep="last")]
        a = a[~a.index.duplicated(keep="last")]
        d1_dates[s] = dt.to_numpy()
        d1_close[s] = c
        d1_atr[s] = a
    panel_c = pd.DataFrame(d1_close).sort_index()
    panel_a = pd.DataFrame(d1_atr).sort_index()
    dow = pd.to_datetime(panel_c.index).dayofweek.to_numpy()
    score = (panel_c - panel_c.shift(lb)) / (panel_a * np.sqrt(lb))
    sig_df = pd.DataFrame(0, index=panel_c.index, columns=basket, dtype=np.int8)
    for i in range(lb + 5, len(panel_c)):
        if dow[i] != 4:
            continue
        row = score.iloc[i].dropna()
        if len(row) < min(4, len(basket)):
            continue
        ranked = row.sort_values()
        shorts = ranked.index[:k_top]
        longs = ranked.index[-k_top:]
        for sym in longs:
            if (not dual) or (row[sym] > 0.0):
                sig_df.iat[i, basket.index(sym)] = 1
        for sym in shorts:
            if (not dual) or (row[sym] < 0.0):
                sig_df.iat[i, basket.index(sym)] = -1
    pm = {}
    for s in basket:
        df = F["d1"][s]
        sv = sig_df[s].reindex(d1_dates[s]).fillna(0).to_numpy(dtype=np.int8)
        pm[s] = {"tf_meta": gmeta(f"d1_{s}", df), "sig": sv, "atr": df["atr"].to_numpy(dtype=np.float64), "warm": 260}
    return pm


def build_all_strategy_preps(F: dict, gmeta, syms: list[str] | None = None) -> dict[str, dict]:
    use = ALL_ROOTS if syms is None else syms
    p: dict[str, dict] = {k: {} for k in ["S1_P11", "S1_M30", "S2", "S3_BS", "N3", "W1", "W3a_BS", "X4_CHOP"]}
    for s in use:
        # S1_P11 (H4->H1 LR2 VR>=1.2 EU_US)
        m1 = F["h4_h1_lr2"][s]
        p["S1_P11"][s] = {"tf_meta": gmeta(f"h4_h1_lr2_{s}", m1), "sig": _build_s1_sig(m1, 1.2, "EU_US"),
                          "atr": m1["h_atr"].to_numpy(dtype=np.float64), "warm": 205}
        # S1_M30 (H4->M30 LR3 ACT)
        m1b = F["h4_m30_lr3"][s]
        p["S1_M30"][s] = {"tf_meta": gmeta(f"h4_m30_lr3_{s}", m1b), "sig": _build_s1_sig(m1b, 0.0, "ACT"),
                          "atr": m1b["h_atr"].to_numpy(dtype=np.float64), "warm": 490}
        # S2 (H4 LR3 SR break >= 3 touches)
        m2 = F["h4_lr3"][s]
        srb, srbt = m2["sr_break"].to_numpy(), m2["sr_break_cnt"].to_numpy()
        p["S2"][s] = {"tf_meta": gmeta(f"h4_lr3_{s}", m2), "sig": np.where((srb != 0) & (srbt >= 3), srb, 0).astype(np.int8),
                      "atr": m2["atr"].to_numpy(dtype=np.float64), "warm": 490}
        # S3 two-sided (D1 Keltner +-1.5 ATR -> H1 turn)
        m3 = F["d1_h1"][s]
        c3, lclv, lph, lpl = m3["c"].to_numpy(), m3["clv"].to_numpy(), m3["prev_h"].to_numpy(), m3["prev_l"].to_numpy()
        hc3, hs200, hatr3 = m3["h_c"].to_numpy(), m3["h_sma200"].to_numpy(), m3["h_atr"].to_numpy()
        klo, khi = m3["h_kelt15_lo"].to_numpy(), m3["h_kelt15_hi"].to_numpy()
        vh = l9b._sess_mask(m3, "ACT") & l9b._valid_hct_mask(m3)
        lc = vh & np.isfinite(hs200) & (hc3 > hs200) & np.isfinite(klo) & (hc3 < klo) & (c3 > lph) & np.isfinite(lclv) & (lclv > 0.2)
        sc = vh & np.isfinite(hs200) & (hc3 < hs200) & np.isfinite(khi) & (hc3 > khi) & (c3 < lpl) & np.isfinite(lclv) & (lclv < -0.2)
        p["S3_BS"][s] = {"tf_meta": gmeta(f"d1_h1_{s}", m3), "sig": np.where(lc & ~sc, 1, np.where(sc & ~lc, -1, 0)).astype(np.int8),
                         "atr": hatr3, "warm": 205}
        # N3 (H1 Asian 00-08 -> NY 12-17, D1 SMA20 vs SMA50, R=2.0, VR>=1.2)
        s20, s50 = m3["hx_sma20"].to_numpy(), m3["h_sma50"].to_numpy()
        tu = np.isfinite(s20) & np.isfinite(s50) & (s20 > s50)
        td = np.isfinite(s20) & np.isfinite(s50) & (s20 < s50)
        sn3, rng_arr = l11a._build_asian_custom(m3, m3["h_atr"].to_numpy(), 0, 800, 1200, 1700, 2.0, 0.0, tu, td)
        vr3 = m3["vr"].to_numpy(dtype=np.float64)
        sn3 = np.where(np.isfinite(vr3) & (vr3 >= 1.2) & l9b._valid_hct_mask(m3), sn3, 0).astype(np.int8)
        p["N3"][s] = {"tf_meta": gmeta(f"d1_h1_{s}", m3), "sig": sn3, "atr": m3["atr"].to_numpy(dtype=np.float64),
                      "sl_override": rng_arr, "warm": 205}
        # W1 (H1 Zarattini NY 12-20, mult=1.0, D1 SMA50)
        p["W1"][s] = {"tf_meta": gmeta(f"d1_h1_{s}", m3), "sig": l11b.build_zarattini_sig(m3, 1200, 2000, 1.0, True),
                      "atr": m3["atr"].to_numpy(dtype=np.float64), "warm": 205}
        # W3a two-sided (D1 IBS <= 0.15 above SMA200 / IBS >= 0.85 below SMA200)
        md = F["d1"][s]
        cd, ibs, d200, dph, dpl = md["c"].to_numpy(), md["ibs"].to_numpy(), md["sma200"].to_numpy(), md["prev_h"].to_numpy(), md["prev_l"].to_numpy()
        wl = np.isfinite(d200) & (cd > d200) & np.isfinite(ibs) & (ibs <= 0.15)
        ws = np.isfinite(d200) & (cd < d200) & np.isfinite(ibs) & (ibs >= 0.85)
        el = np.isfinite(dph) & (cd > dph)
        es = np.isfinite(dpl) & (cd < dpl)
        p["W3a_BS"][s] = {"tf_meta": gmeta(f"d1_{s}", md),
                          "sig": np.where(wl & ~ws, 1, np.where(ws & ~wl, -1, 0)).astype(np.int8),
                          "exit_sig": np.where(el & es, 2, np.where(el, 1, np.where(es, -1, 0))).astype(np.int8),
                          "atr": md["atr"].to_numpy(dtype=np.float64), "warm": 205}
        # X4_CHOP (D1 CHOP14>55, Keltner +-1.5 ATR around EMA20, exit SMA5)
        e20, s5, chp, atrd = md["ema20"].to_numpy(), md["sma5"].to_numpy(), md["chop14"].to_numpy(), md["atr"].to_numpy(dtype=np.float64)
        g = np.isfinite(chp) & (chp > 55.0)
        xl = g & np.isfinite(e20) & np.isfinite(atrd) & (cd <= e20 - 1.5 * atrd)
        xs = g & np.isfinite(e20) & np.isfinite(atrd) & (cd >= e20 + 1.5 * atrd)
        xel, xes = (cd >= s5), (cd <= s5)
        p["X4_CHOP"][s] = {"tf_meta": gmeta(f"d1_{s}", md),
                           "sig": np.where(xl & ~xs, 1, np.where(xs & ~xl, -1, 0)).astype(np.int8),
                           "exit_sig": np.where(xel & xes, 2, np.where(xel, 1, np.where(xes, -1, 0))).astype(np.int8),
                           "atr": atrd, "warm": 205}
    return p


# (prep_key, family_group, cfg) — note dir_mode: 0=Both, 1=Long, 2=Short (NEVER -1!)
STRAT_CATALOG: list[tuple[str, str, str, dict]] = [
    ("S1_P11_L", "S1_P11", "S1",    dict(sl_m=1.0,  tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0)),
    ("S1_P11_B", "S1_P11", "S1",    dict(sl_m=1.0,  tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
    ("S1_M30_B", "S1_M30", "S1",    dict(sl_m=1.0,  tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="dynamic_eq",  rpct=15.0)),
    ("S2_TRL",   "S2",     "S2",    dict(sl_m=1.5,  tp_m=0.0, hold_b=12, trail_mode=3, be_r=0.0, trl_m=1.0, dmode=0, cap="dynamic_eq",  rpct=15.0)),
    ("S3_L",     "S3_BS",  "S3_L",  dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=1, cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
    ("S3_S",     "S3_BS",  "S3_S",  dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=2, cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
    ("N3_L",     "N3",     "N3",    dict(sl_m=0.5,  tp_m=0.0, hold_b=12, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=25.0, use_rng=True)),
    ("N3_B",     "N3",     "N3",    dict(sl_m=0.5,  tp_m=0.0, hold_b=12, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=25.0, use_rng=True)),
    ("W1_L",     "W1",     "W1",    dict(sl_m=1.5,  tp_m=0.0, hold_b=10, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
    ("W1_B",     "W1",     "W1",    dict(sl_m=1.5,  tp_m=0.0, hold_b=10, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
    ("W3a_L",    "W3a_BS", "W3a_L", dict(sl_m=1.5,  tp_m=0.0, hold_b=10, trail_mode=0, dmode=1, cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
    ("W3a_S",    "W3a_BS", "W3a_S", dict(sl_m=1.5,  tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
    ("X4_CHOP",  "X4_CHOP","X4",    dict(sl_m=2.0,  tp_m=0.0, hold_b=8,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
]
X1_CFG = dict(sl_m=3.0, tp_m=0.0, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)


def sim_cand13_one(prep: dict, m1: dict, sym: str, cfg: dict, start_ts: int, end_ts: int,
                   slip_ticks: float = 0.0, return_trades: bool = False,
                   start_bal_override: float | None = None) -> dict:
    atr = prep["atr"]
    sig = prep["sig"]
    sl_arr = (cfg["sl_m"] * prep["sl_override"]) if cfg.get("use_rng") else (cfg["sl_m"] * atr)
    tp_arr = (cfg["tp_m"] * atr) if cfg.get("tp_m", 0.0) > 0.0 else None
    trl_mode = int(cfg.get("trail_mode", 0))
    return mp.sim_cand13(
        prep["tf_meta"], m1, sym, sig, sl_arr, tp_arr,
        hold_bars=int(cfg["hold_b"]),
        risk_pct=float(cfg.get("rpct", 15.0)),
        sl_cap_mode=cfg.get("cap", "dynamic_eq"),
        spread_mode=SP_MODE,
        max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trl_mode,
        be_trig_r=float(cfg.get("be_r", 0.0)),
        be_buf_ticks=1.0,
        trail_atr_mult=float(cfg.get("trl_m", 0.0)),
        trail_atr_arr=(atr if trl_mode == 3 else None),
        warmup_bars=int(prep["warm"]),
        dir_mode=int(cfg.get("dmode", 0)),
        exit_sig_arr=prep.get("exit_sig"),
        first_profit_min_hold=int(cfg.get("first_profit_min_hold", 0)),
        start_ts=start_ts,
        end_ts=end_ts,
        slip_stop_ticks=slip_ticks,
        stagn_bars=int(cfg.get("stagn_bars", 0)),
        stagn_min_r=float(cfg.get("stagn_min_r", 0.0)),
        fri_flatten_hm=int(cfg.get("fri_flatten_hm", 0)),
        limit_pb_sl_frac=float(cfg.get("limit_pb_sl_frac", 0.0)),
        limit_exp_min=int(cfg.get("limit_exp_min", 0)),
        early_cut_bars=int(cfg.get("early_cut_bars", 0)),
        early_cut_r=float(cfg.get("early_cut_r", 0.0)),
        start_bal_override=start_bal_override,
        return_trades=return_trades,
    )


def eval_cell(sname: str, fam: str, s: str, prep: dict, m1: dict, cfg: dict) -> dict:
    user_lbl, live_sym, cdiv, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
    r0 = sim_cand13_one(prep, m1, s, cfg, FULL_START, FULL_END, slip_ticks=0.0, return_trades=True)
    r2 = sim_cand13_one(prep, m1, s, cfg, FULL_START, FULL_END, slip_ticks=2.0, return_trades=False)
    tl = r0["trades_log"]
    sl_usds = [abs(t["entry_px"] - t["sl_init"]) * r0["dpp_eff"] for t in tl]
    med_sl = float(np.median(sl_usds)) if sl_usds else 0.0
    p90_sl = float(np.percentile(sl_usds, 90)) if sl_usds else 0.0

    # Yearly resets: native 5x OVN (for fair edge green-years) + $10k/$15k stop-out checks
    grn0 = grn2 = so10 = so15 = sk10 = sk15 = 0
    y_net: dict[int, float] = {}
    for y in YEARS:
        a, b = Y_BOUNDS[y]
        ry0 = sim_cand13_one(prep, m1, s, cfg, a, b, slip_ticks=0.0)
        ry2 = sim_cand13_one(prep, m1, s, cfg, a, b, slip_ticks=2.0)
        y_net[y] = ry0["net_af"]
        if ry0["net_af"] > 0:
            grn0 += 1
        if ry2["net_af"] > 0:
            grn2 += 1
        r10 = sim_cand13_one(prep, m1, s, cfg, a, b, slip_ticks=0.0, start_bal_override=10000.0)
        r15 = sim_cand13_one(prep, m1, s, cfg, a, b, slip_ticks=0.0, start_bal_override=15000.0)
        so10 += int(r10["surv"] == 0)
        so15 += int(r15["surv"] == 0)
        sk10 += int(r10["skips_size"] + r10["skips_margin"])
        sk15 += int(r15["skips_size"] + r15["skips_margin"])

    h1_pass = (r0["tr_h1"] >= 8 and r0["pf_h1"] >= 1.08)
    all_pass = (h1_pass and r0["pf_h2"] >= 1.05 and r2["pf_full"] >= 1.05)
    return {
        "strat": sname, "family": fam, "root": s, "label": user_lbl, "live_sym": live_sym,
        "sector": sector, "ovn_mg": ovn_mg, "fee": fee,
        "tr_full": r0["trades"], "tr_h1": r0["tr_h1"], "tr_h2": r0["tr_h2"],
        "pf_h1": r0["pf_h1"], "pf_h2": r0["pf_h2"], "pf_22_25": r0["pf_22_25"],
        "pf_full": r0["pf_full"], "pf_2t": r2["pf_full"], "pf_h2_2t": r2["pf_h2"],
        "net_af": r0["net_af"], "net_2t": r2["net_af"],
        "med_sl_usd": med_sl, "p90_sl_usd": p90_sl, "max_dd_usd_1x": r0["eq_dd_usd"],
        "green_yrs_0t": grn0, "green_yrs_2t": grn2,
        "so_10k_1x": so10, "so_15k_1x": so15,
        "skip_10k": sk10, "skip_15k": sk15,
        "ret_2018_usd": y_net[2018], "ret_2022_usd": y_net[2022], "ret_2023_usd": y_net[2023],
        "h1_pass": int(h1_pass), "h1_h2_2t_pass": int(all_pass),
    }


def main():
    t0 = time.time()
    print("Loading frames & M1 caches for ALL 14 roots (13 active + JY6 ref)...", flush=True)
    F = build_frames_ext(ALL_ROOTS)
    m1_map = {s: mp.load_m1(s) for s in ALL_ROOTS}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = build_all_strategy_preps(F, gmeta, ALL_ROOTS)
    x1_aff9_k1d = build_xsmom_preps(F, gmeta, AFF9, lb=120, k_top=1, dual=True)
    x1_aff9_k2ls = build_xsmom_preps(F, gmeta, AFF9, lb=120, k_top=2, dual=False)
    x1_c13_k1d = build_xsmom_preps(F, gmeta, CAND13, lb=120, k_top=1, dual=True)
    x1_c13_k2ls = build_xsmom_preps(F, gmeta, CAND13, lb=120, k_top=2, dual=False)
    x1_aff9_6j_k1d = build_xsmom_preps(F, gmeta, AFF9_6J, lb=120, k_top=1, dual=True)
    print(f"Preps built in {time.time() - t0:.1f}s", flush=True)

    # 1. Daily ATR-normalized return correlation matrix across 13 active symbols (+ JY6 ref)
    ret_map = {}
    for s in ALL_ROOTS:
        df = F["d1"][s]
        dt = pd.to_datetime(df["open_time"], utc=True).dt.strftime("%Y-%m-%d")
        c = pd.Series(df["c"].to_numpy(dtype=np.float64), index=dt)
        a = pd.Series(df["atr"].to_numpy(dtype=np.float64), index=dt)
        c = c[~c.index.duplicated(keep="last")]
        a = a[~a.index.duplicated(keep="last")]
        ret_map[mp.CAND13_SPECS[s][0]] = (c.diff() / a.shift(1).replace(0.0, np.nan))
    ret_df = pd.DataFrame(ret_map).loc["2017-01-01":"2026-12-31"]
    corr_df = ret_df.corr()
    corr_df.to_csv(RES_DIR / "loop19a_symbol_corr.csv")
    shutil.copy2(RES_DIR / "loop19a_symbol_corr.csv", SCRATCH / "loop19a_symbol_corr.csv")
    print("\n=== 1. DAILY ATR-NORMALIZED RETURN CORRELATION (13 ACTIVE + J7_6JREF) ===")
    print(corr_df.round(2).to_string())

    # 2. Evaluate all (symbol, strategy) cells
    rows: list[dict] = []
    for sname, pkey, fam, cfg in STRAT_CATALOG:
        for s in ALL_ROOTS:
            rows.append(eval_cell(sname, fam, s, preps[pkey][s], m1_map[s], cfg))
    # Cross-sectional X1_K1D / X1_K2LS on AFF9 (9 affordable symbols) and CAND13 (all 13)
    for sname, xpm, symlist in [
        ("X1_K1D_AFF9",  x1_aff9_k1d,  AFF9),
        ("X1_K2LS_AFF9", x1_aff9_k2ls, AFF9),
        ("X1_K1D_C13",   x1_c13_k1d,   CAND13),
        ("X1_K2LS_C13",  x1_c13_k2ls,  CAND13),
    ]:
        for s in symlist:
            rows.append(eval_cell(sname, "X1", s, xpm[s], m1_map[s], X1_CFG))
    # Also evaluate JY6 inside AFF9_6J X1_K1D
    rows.append(eval_cell("X1_K1D_AFF9_6J", "X1", "JY6", x1_aff9_6j_k1d["JY6"], m1_map["JY6"], X1_CFG))

    mdf = pd.DataFrame(rows)
    mdf.to_csv(RES_DIR / "loop19a_13sym_strat_matrix.csv", index=False)
    shutil.copy2(RES_DIR / "loop19a_13sym_strat_matrix.csv", SCRATCH / "loop19a_13sym_strat_matrix.csv")

    # 3. Print compact per-symbol strategy matrix (H1->H2 OOS PF & 2t PF)
    print("\n=== 2. SYMBOL x STRATEGY PF MATRIX (pf_h1/pf_h2 [2t], * = H1+H2+2t PASS) ===")
    show_strats = [x[0] for x in STRAT_CATALOG] + ["X1_K1D_AFF9", "X1_K2LS_AFF9"]
    for s in ALL_ROOTS:
        lbl = mp.CAND13_SPECS[s][0]
        sub = mdf[mdf["root"] == s].set_index("strat")
        hits = []
        for sn in show_strats:
            if sn == "X1_K1D_AFF9" and s == "JY6" and "X1_K1D_AFF9_6J" in sub.index:
                sn = "X1_K1D_AFF9_6J"
            if sn not in sub.index:
                continue
            r = sub.loc[sn]
            if r["h1_pass"] or r["tr_full"] >= 15 and r["pf_full"] >= 1.15:
                mark = "*" if r["h1_h2_2t_pass"] else ("+" if r["h1_pass"] else " ")
                hits.append(f"{sn}:{r['pf_h1']:.2f}/{r['pf_h2']:.2f}({r['pf_2t']:.2f}){mark}[{int(r['green_yrs_0t'])}/10]")
        print(f"  {lbl:<8} ({s:<3}, OVN=${mp.CAND13_SPECS[s][3]:>5,.0f}): " + (" | ".join(hits) if hits else "(none)"))

    # 4. Objective 0-100 Symbol Rating & Tier Assignment
    c13_labels = [mp.CAND13_SPECS[s][0] for s in CAND13]
    rating_rows = []
    for s in ALL_ROOTS:
        lbl, live_sym, cdiv, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
        dpp_eff = mp.MT5_SPECS[s][0] / cdiv
        med_sp_usd = mp.MT5_SPECS[s][6] * mp.MT5_SPECS[s][2] * dpp_eff
        d1_df = F["d1"][s]
        d1_2017 = d1_df[pd.to_datetime(d1_df["open_time"], utc=True) >= "2017-01-01"]
        med_d1_atr_usd = float(np.nanmedian(d1_2017["atr"].to_numpy(dtype=np.float64)) * dpp_eff)
        fric_pct = 100.0 * (med_sp_usd + fee) / max(med_d1_atr_usd, 1e-9)

        # Subset excluding duplicate C13 X1 variants for clean family scoring
        sub = mdf[(mdf["root"] == s) & (~mdf["strat"].isin(["X1_K1D_C13", "X1_K2LS_C13"]))].copy()
        # Pick best H1-passing variant per distinct family (S1, S2, S3_L, S3_S, N3, W1, W3a_L, W3a_S, X4, X1)
        h1_p = sub[sub["h1_pass"] == 1].sort_values("pf_h1", ascending=False)
        best_per_fam = h1_p.drop_duplicates(subset=["family"], keep="first")
        n_h1_fams = len(best_per_fam)
        pass_fams = best_per_fam[best_per_fam["h1_h2_2t_pass"] == 1]
        n_pass_fams = len(pass_fams)

        mean_h2_pf = float(best_per_fam["pf_h2"].clip(0.0, 3.0).mean()) if n_h1_fams > 0 else 0.0
        mean_2t_pf = float(best_per_fam["pf_2t"].clip(0.0, 3.0).mean()) if n_h1_fams > 0 else 0.0
        mean_grn = float(best_per_fam["green_yrs_0t"].mean()) if n_h1_fams > 0 else 0.0
        avg_med_sl = float(best_per_fam["med_sl_usd"].mean()) if n_h1_fams > 0 else (1.5 * med_d1_atr_usd)
        avg_p90_sl = float(best_per_fam["p90_sl_usd"].mean()) if n_h1_fams > 0 else (2.5 * med_d1_atr_usd)
        tot_net_pass = float(pass_fams["net_af"].sum()) if n_pass_fams > 0 else 0.0
        sum_18 = float(best_per_fam["ret_2018_usd"].sum()) if n_h1_fams > 0 else 0.0
        sum_22 = float(best_per_fam["ret_2022_usd"].sum()) if n_h1_fams > 0 else 0.0
        sum_23 = float(best_per_fam["ret_2023_usd"].sum()) if n_h1_fams > 0 else 0.0
        so10_rate = float((best_per_fam["so_10k_1x"] == 0).mean()) if n_h1_fams > 0 else 0.0
        so15_rate = float((best_per_fam["so_15k_1x"] == 0).mean()) if n_h1_fams > 0 else 0.0

        # Edge Score (40 pts)
        sc_pass = min(20.0, n_pass_fams * 4.5)
        sc_pf = min(12.0, max(0.0, (mean_h2_pf - 0.85) * 16.0))
        sc_grn = min(8.0, max(0.0, (mean_grn - 3.0) * 1.6))
        edge_pts = sc_pass + sc_pf + sc_grn

        # Capital Fit $10k-$15k (35 pts)
        mg_pct15 = 100.0 * ovn_mg / 15000.0
        sc_mg = max(0.0, 15.0 * (1.0 - max(0.0, mg_pct15 - 2.0) / 35.0))
        if ovn_mg > 3750.0:
            sc_mg = max(0.0, sc_mg - 8.0)  # hard >25% margin penalty
        sl_pct10 = 100.0 * avg_med_sl / 10000.0
        sc_sl = max(0.0, 10.0 * (1.0 - max(0.0, sl_pct10 - 1.5) / 10.0))
        sc_so = 5.0 * so10_rate + 5.0 * so15_rate
        cap_pts = sc_mg + sc_sl + sc_so

        # Diversification & Cost Quality (25 pts)
        other_cols = [c for c in c13_labels if c != lbl and c in corr_df.columns and c != "J7_6JREF"]
        avg_abs_corr = float(corr_df.loc[lbl, other_cols].abs().mean()) if lbl in corr_df.index else 0.5
        sc_div = min(10.0, max(0.0, 10.0 * (1.0 - (avg_abs_corr - 0.05) / 0.45)))
        sc_fric = min(8.0, max(0.0, 8.0 * (1.0 - (fric_pct - 0.5) / 8.0)))
        bear_pos = int(sum_18 > 0) + int(sum_22 > 0) + int(sum_23 > 0)
        sc_bear = 7.0 * (bear_pos / 3.0)
        div_pts = sc_div + sc_fric + sc_bear

        liq_pen = -10.0 if s == "EJY" else 0.0
        total_score = max(0.0, min(100.0, edge_pts + cap_pts + div_pts + liq_pen))

        if s == "JY6":
            tier = "REF_6J"
        elif ovn_mg > 3750.0:
            tier = "Exclude (Margin)"
        elif total_score >= 68.0:
            tier = "A"
        elif total_score >= 54.0:
            tier = "B"
        else:
            tier = "C"

        pass_names = ",".join(f"{r['strat']}({r['pf_h2']:.2f})" for _, r in pass_fams.iterrows())
        rating_rows.append({
            "root": s, "label": lbl, "live_sym": live_sym, "sector": sector,
            "ovn_margin": ovn_mg, "dep_5x": 5.0 * ovn_mg, "mg_pct_15k": mg_pct15, "fee_rt": fee,
            "med_sp_usd": med_sp_usd, "med_d1_atr_usd": med_d1_atr_usd, "fric_pct_atr": fric_pct,
            "avg_abs_corr": avg_abs_corr,
            "n_h1_fams": n_h1_fams, "n_pass_fams": n_pass_fams,
            "mean_h2_pf": mean_h2_pf, "mean_2t_pf": mean_2t_pf, "mean_grn": mean_grn,
            "avg_med_sl_usd": avg_med_sl, "avg_p90_sl_usd": avg_p90_sl,
            "so10_clean_rate": so10_rate, "so15_clean_rate": so15_rate,
            "tot_net_pass": tot_net_pass,
            "sum_18": sum_18, "sum_22": sum_22, "sum_23": sum_23,
            "edge_pts": edge_pts, "cap_pts": cap_pts, "div_pts": div_pts, "liq_pen": liq_pen,
            "score": total_score, "tier": tier,
            "passing_strats": pass_names,
        })

    rdf = pd.DataFrame(rating_rows).sort_values(["tier", "score"], ascending=[True, False])
    # Better display sort: active A/B/C/Exclude by score desc, then REF_6J
    rdf["is_ref"] = (rdf["root"] == "JY6").astype(int)
    rdf = rdf.sort_values(["is_ref", "score"], ascending=[True, False]).drop(columns=["is_ref"])
    rdf.to_csv(RES_DIR / "loop19a_symbol_ratings.csv", index=False)
    shutil.copy2(RES_DIR / "loop19a_symbol_ratings.csv", SCRATCH / "loop19a_symbol_ratings.csv")

    print("\n=== 3. OBJECTIVE 13-SYMBOL (+ JY6 REF) RATING TABLE FOR $10k-$15k DEPOSIT ===")
    hdr = f"{'LBL':<8} {'SEC':<6} {'OVN$':>6} {'5x$':>7} {'Fric%':>5} {'Corr':>4} {'SL$':>6} {'H1/P':>5} {'H2PF':>4} {'2tPF':>4} {'Grn':>4} {'E/C/D/L':>15} {'SCORE':>5} {'TIER':<16} PASSING (H2 PF)"
    print(hdr)
    print("-" * len(hdr))
    for _, r in rdf.iterrows():
        ecdl = f"{r['edge_pts']:4.1f}/{r['cap_pts']:4.1f}/{r['div_pts']:4.1f}/{r['liq_pen']:+3.0f}"
        print(
            f"{r['label']:<8} {r['sector']:<6} {r['ovn_margin']:>6,.0f} {r['dep_5x']:>7,.0f} "
            f"{r['fric_pct_atr']:5.2f} {r['avg_abs_corr']:4.2f} {r['avg_med_sl_usd']:>6,.0f} "
            f"{int(r['n_h1_fams']):>2}/{int(r['n_pass_fams']):<2} {r['mean_h2_pf']:4.2f} {r['mean_2t_pf']:4.2f} "
            f"{r['mean_grn']:4.1f} {ecdl:>15} {r['score']:5.1f} {r['tier']:<16} {r['passing_strats']}"
        )

    print(f"\nPhase 15A complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
