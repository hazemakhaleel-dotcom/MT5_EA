#!/usr/bin/env python3
"""Phase 16A: Rates/FX Institutional Alphas + Tight Causal H1 Gate Audit on AFF8.

Evaluates Group A (existing proven families + tightened exits / both-sides) and
Group B (literature-backed Rates, FX, Gold, Trend & Market-Neutral Spreads) across
the 8 affordable active AMP symbols from the user's approved 13-symbol pool:
  AFF8 = [GCE(MGC), M6B, TUA(ZT), FVA(ZF), TYA(ZN), EEU(E7), ZCE(ZC), ZSE(ZS)]

Strictly causal H1 selection:
  - Runs dedicated H1-only sim [2017-01-01, 2022-01-01) at 0t and 2t slippage so no
    boundary trade can leak 2022 PnL into H1 metrics.
  - Also runs full 10y [2017-01-01, 2027-01-01) and 10 fresh yearly slices (0t & 2t)
    solely for untouched OOS H2 (2022-2026) and 2022-2025 auditing.
  - For R3_SPREAD market-neutral pairs, evaluates true combined paired trade PnL
    (Leg A + Leg B matched by entry date) in addition to per-leg logs.

Outputs:
  research/results/loop20a_all_sleeves_matrix.csv
  research/results/loop20a_h1_survivors_yearly.csv
  research/results/loop20a_family_oos_persistence.csv
"""
from __future__ import annotations

import calendar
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
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10
import loop11a_deep_opt_winners as l11a
import loop11b_new_web_strategies as l11b
import loop19a_14sym_strategy_audit as l19a

AFF8 = ["GCE", "M6B", "TUA", "FVA", "TYA", "EEU", "ZCE", "ZSE"]
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = l10.FULL_END_TS

SPREAD_PAIRS: list[tuple[str, str, str]] = [
    ("TUA", "FVA", "2s5s"),
    ("TUA", "TYA", "2s10s"),
    ("EEU", "M6B", "EURGBP"),
    ("ZSE", "ZCE", "SOYCORN"),
]


def _causal_month_wdays(open_times: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Compute strictly causal (wday_in_m, rem_wdays) from each bar's UTC calendar date.

    wday_in_m: 1-based count of Mon-Fri weekdays from day 1 through this date inclusive.
    rem_wdays: count of Mon-Fri weekdays strictly after this date in the same calendar month.
    Uses only the Gregorian calendar (no future row peeking).
    """
    dt = pd.to_datetime(open_times, utc=True)
    years = dt.dt.year.to_numpy()
    months = dt.dt.month.to_numpy()
    days = dt.dt.day.to_numpy()
    n = len(years)
    wday_in_m = np.zeros(n, dtype=np.int32)
    rem_wdays = np.zeros(n, dtype=np.int32)
    cache: dict[tuple[int, int], list[int]] = {}
    for i in range(n):
        ym = (int(years[i]), int(months[i]))
        if ym not in cache:
            nd = calendar.monthrange(ym[0], ym[1])[1]
            # 1 for Mon-Fri else 0
            is_wd = [1 if calendar.weekday(ym[0], ym[1], d) < 5 else 0 for d in range(1, nd + 1)]
            cache[ym] = is_wd
        is_wd = cache[ym]
        d = int(days[i])
        wday_in_m[i] = sum(is_wd[:d])
        rem_wdays[i] = sum(is_wd[d:])
    return wday_in_m, rem_wdays


def _build_aligned_d1_panel(F: dict, syms: list[str]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, np.ndarray]]:
    d1_dates, d1_close, d1_atr, d1_ret = {}, {}, {}, {}
    for s in syms:
        df = F["d1"][s]
        dt = pd.to_datetime(df["open_time"], utc=True).dt.strftime("%Y-%m-%d")
        c = pd.Series(df["c"].to_numpy(dtype=np.float64), index=dt)
        a = pd.Series(df["atr"].to_numpy(dtype=np.float64), index=dt)
        c = c[~c.index.duplicated(keep="last")]
        a = a[~a.index.duplicated(keep="last")]
        d1_dates[s] = dt.to_numpy()
        d1_close[s] = c
        d1_atr[s] = a
        # Shift-invariant ATR-normalized daily change (safe on Panama back-adjusted prices)
        d1_ret[s] = c.diff() / a.shift(1).replace(0.0, np.nan)
    panel_c = pd.DataFrame(d1_close).sort_index()
    panel_a = pd.DataFrame(d1_atr).sort_index()
    panel_r = pd.DataFrame(d1_ret).sort_index()
    return panel_c, panel_a, panel_r, d1_dates


def _ensure_d1_indicators(F: dict, syms: list[str]) -> None:
    """Verify required causal D1 columns exist and add missing ones (e.g. rsi2/adx14)."""
    for s in syms:
        df = F["d1"][s]
        c = df["c"].to_numpy(dtype=np.float64)
        h = df["h"].to_numpy(dtype=np.float64)
        l = df["l"].to_numpy(dtype=np.float64)
        if "rsi2" not in df.columns:
            dc = np.r_[0.0, np.diff(c)]
            g2 = pd.Series(np.maximum(dc, 0.0)).ewm(alpha=0.5, adjust=False).mean().to_numpy()
            l2 = pd.Series(np.maximum(-dc, 0.0)).ewm(alpha=0.5, adjust=False).mean().to_numpy()
            df["rsi2"] = 100.0 - 100.0 / (1.0 + g2 / np.maximum(l2, 1e-12))
        if "adx14" not in df.columns:
            up_m = np.r_[0.0, np.diff(h)]
            dn_m = np.r_[0.0, -np.diff(l)]
            pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0)
            mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
            tr = np.r_[h[0] - l[0], np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))]
            tr14 = pd.Series(tr).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy()
            pdi = 100.0 * pd.Series(pdm).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy() / np.maximum(tr14, 1e-12)
            mdi = 100.0 * pd.Series(mdm).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy() / np.maximum(tr14, 1e-12)
            dx = 100.0 * np.abs(pdi - mdi) / np.maximum(pdi + mdi, 1e-12)
            df["adx14"] = pd.Series(dx).ewm(alpha=1.0 / 14.0, adjust=False).mean().to_numpy()
        for col in ["chop14", "ema20", "sma5", "sma50", "sma200", "ibs", "prev_h", "prev_l"]:
            if col not in df.columns:
                raise RuntimeError(f"Missing expected D1 column {col} for {s}")


def build_phase16_preps_and_catalog(
    F: dict, gmeta, syms: list[str]
) -> tuple[dict[str, dict], list[tuple[str, str, str, dict]], dict[str, dict]]:
    """Build all Group A + Group B strategy preps, catalog, and spread pair metadata."""
    _ensure_d1_indicators(F, syms)
    base = l19a.build_all_strategy_preps(F, gmeta, syms)
    preps: dict[str, dict] = {}
    preps.update(base)

    # Extra Group A preps: X4 variants
    for k in ["X4_ADX22_KELT15", "X4_CHOP55_RSI2", "X4_ADX22_RSI2", "X4_CHOP55_IBS15"]:
        preps[k] = {}
    for s in syms:
        md = F["d1"][s]
        cd = md["c"].to_numpy(dtype=np.float64)
        atrd = md["atr"].to_numpy(dtype=np.float64)
        e20 = md["ema20"].to_numpy(dtype=np.float64)
        s5 = md["sma5"].to_numpy(dtype=np.float64)
        chp = md["chop14"].to_numpy(dtype=np.float64)
        adx = md["adx14"].to_numpy(dtype=np.float64)
        r2 = md["rsi2"].to_numpy(dtype=np.float64)
        ibs = md["ibs"].to_numpy(dtype=np.float64)
        dph = md["prev_h"].to_numpy(dtype=np.float64)
        dpl = md["prev_l"].to_numpy(dtype=np.float64)
        tm = gmeta(f"d1_{s}", md)

        g_chp = np.isfinite(chp) & (chp > 55.0)
        g_adx = np.isfinite(adx) & (adx < 22.0)
        ex_s5 = np.where((cd >= s5) & (cd <= s5), 2, np.where(cd >= s5, 1, np.where(cd <= s5, -1, 0))).astype(np.int8)
        el_ibs = np.isfinite(dph) & (cd > dph)
        es_ibs = np.isfinite(dpl) & (cd < dpl)
        ex_ibs = np.where(el_ibs & es_ibs, 2, np.where(el_ibs, 1, np.where(es_ibs, -1, 0))).astype(np.int8)

        # ADX22 + KELT15
        xl = g_adx & np.isfinite(e20) & np.isfinite(atrd) & (cd <= e20 - 1.5 * atrd)
        xs = g_adx & np.isfinite(e20) & np.isfinite(atrd) & (cd >= e20 + 1.5 * atrd)
        preps["X4_ADX22_KELT15"][s] = {
            "tf_meta": tm, "sig": np.where(xl & ~xs, 1, np.where(xs & ~xl, -1, 0)).astype(np.int8),
            "exit_sig": ex_s5, "atr": atrd, "warm": 205,
        }
        # CHOP55 + RSI2
        rl = g_chp & np.isfinite(r2) & (r2 <= 10.0)
        rs = g_chp & np.isfinite(r2) & (r2 >= 90.0)
        preps["X4_CHOP55_RSI2"][s] = {
            "tf_meta": tm, "sig": np.where(rl & ~rs, 1, np.where(rs & ~rl, -1, 0)).astype(np.int8),
            "exit_sig": ex_s5, "atr": atrd, "warm": 205,
        }
        # ADX22 + RSI2
        rl2 = g_adx & np.isfinite(r2) & (r2 <= 10.0)
        rs2 = g_adx & np.isfinite(r2) & (r2 >= 90.0)
        preps["X4_ADX22_RSI2"][s] = {
            "tf_meta": tm, "sig": np.where(rl2 & ~rs2, 1, np.where(rs2 & ~rl2, -1, 0)).astype(np.int8),
            "exit_sig": ex_s5, "atr": atrd, "warm": 205,
        }
        # CHOP55 + IBS15
        il = g_chp & np.isfinite(ibs) & (ibs <= 0.15)
        is_ = g_chp & np.isfinite(ibs) & (ibs >= 0.85)
        preps["X4_CHOP55_IBS15"][s] = {
            "tf_meta": tm, "sig": np.where(il & ~is_, 1, np.where(is_ & ~il, -1, 0)).astype(np.int8),
            "exit_sig": ex_ibs, "atr": atrd, "warm": 205,
        }

    # X1 Cross-Sectional Dual Momentum on AFF8
    preps["X1_LB120_K1"] = l19a.build_xsmom_preps(F, gmeta, syms, lb=120, k_top=1, dual=True)
    preps["X1_LB60_K2"] = l19a.build_xsmom_preps(F, gmeta, syms, lb=60, k_top=2, dual=True)

    # === Group B: New Institutional Rates, FX, Gold & Trend Alphas ===
    new_keys = [
        "R1_TOM_EOM_L5", "R1_TOM_EOM_L3", "R1_TOM_LS_FULL",
        "R2_OVN_LONG", "R2_OVN_TREND", "R2_EU_DRIFT_L", "R2_OPR_FADE",
        "FX1_LON_BO", "FX1_W1_LON",
        "FX2_EU_SHORT", "FX2_US_LONG", "FX2_W_CYCLE", "FX2_COND_FADE",
        "M1_TSMOM_20", "M1_TSMOM_60", "M1_TSMOM_120",
        "M2_DON_H4_40", "M2_DON_D1_20",
    ]
    for k in new_keys:
        preps[k] = {}

    for s in syms:
        # --- R1_TOM (D1 calendar-based, strictly causal) ---
        md = F["d1"][s]
        tmd = gmeta(f"d1_{s}", md)
        atrd = md["atr"].to_numpy(dtype=np.float64)
        wd_in, rem_wd = _causal_month_wdays(md["open_time"])
        # L5: enter when rem_wdays == 5 (last ~5 weekdays), exit at rem_wdays == 0 (next open = day 1 of new month)
        sig_l5 = np.where(rem_wd == 5, 1, 0).astype(np.int8)
        ex_l5 = np.where(rem_wd == 0, 1, 0).astype(np.int8)
        preps["R1_TOM_EOM_L5"][s] = {"tf_meta": tmd, "sig": sig_l5, "exit_sig": ex_l5, "atr": atrd, "warm": 30}
        # L3: enter rem_wdays == 3, exit wday_in_m == 1
        sig_l3 = np.where(rem_wd == 3, 1, 0).astype(np.int8)
        ex_l3 = np.where(wd_in == 1, 1, 0).astype(np.int8)
        preps["R1_TOM_EOM_L3"][s] = {"tf_meta": tmd, "sig": sig_l3, "exit_sig": ex_l3, "atr": atrd, "warm": 30}
        # LS_FULL: Long rem==5 (exit rem==0), Short wd_in==1 (exit wd_in==5)
        sig_ls = np.where(rem_wd == 5, 1, np.where(wd_in == 1, -1, 0)).astype(np.int8)
        ex_ls = np.where(rem_wd == 0, 1, np.where(wd_in == 5, -1, 0)).astype(np.int8)
        preps["R1_TOM_LS_FULL"][s] = {"tf_meta": tmd, "sig": sig_ls, "exit_sig": ex_ls, "atr": atrd, "warm": 30}

        # --- H1 Session Alphas (R2_OVN, FX1_LON, FX2_FIX) ---
        m3 = F["d1_h1"][s]
        tm3 = gmeta(f"d1_h1_{s}", m3)
        hhmm = m3["hhmm"].to_numpy(dtype=np.int32)
        c3 = m3["c"].to_numpy(dtype=np.float64)
        atr_h1 = m3["atr"].to_numpy(dtype=np.float64)
        hatr3 = m3["h_atr"].to_numpy(dtype=np.float64)
        hc3 = m3["h_c"].to_numpy(dtype=np.float64)
        hs50 = m3["h_sma50"].to_numpy(dtype=np.float64)
        vh = l9b._valid_hct_mask(m3)

        # R2_OVN: enter at 2000 (21:00 UTC), exit at 1100 (12:00 UTC)
        ex_11 = np.where(hhmm == 1100, 2, 0).astype(np.int8)
        preps["R2_OVN_LONG"][s] = {
            "tf_meta": tm3, "sig": np.where(vh & (hhmm == 2000), 1, 0).astype(np.int8),
            "exit_sig": ex_11, "atr": atr_h1, "warm": 205,
        }
        sig_ovt = np.where(
            vh & (hhmm == 2000) & np.isfinite(hs50) & (hc3 > hs50), 1,
            np.where(vh & (hhmm == 2000) & np.isfinite(hs50) & (hc3 < hs50), -1, 0),
        ).astype(np.int8)
        preps["R2_OVN_TREND"][s] = {"tf_meta": tm3, "sig": sig_ovt, "exit_sig": ex_11, "atr": atr_h1, "warm": 205}
        # R2_EU_DRIFT_L: enter 0300 (04:00 UTC), exit 0800 (09:00 UTC)
        ex_08 = np.where(hhmm == 800, 2, 0).astype(np.int8)
        preps["R2_EU_DRIFT_L"][s] = {
            "tf_meta": tm3, "sig": np.where(vh & (hhmm == 300), 1, 0).astype(np.int8),
            "exit_sig": ex_08, "atr": atr_h1, "warm": 205,
        }
        # R2_OPR_FADE: at 1200 UTC fade 12h overnight move >= 0.6 * D1_ATR, exit 1900 UTC
        ovn_chg = c3 - pd.Series(c3).shift(12).to_numpy()
        ok_op = vh & (hhmm == 1200) & np.isfinite(hatr3) & (hatr3 > 0) & np.isfinite(ovn_chg)
        sig_opr = np.where(ok_op & (ovn_chg >= 0.6 * hatr3), -1, np.where(ok_op & (ovn_chg <= -0.6 * hatr3), 1, 0)).astype(np.int8)
        ex_19 = np.where(hhmm == 1900, 2, 0).astype(np.int8)
        preps["R2_OPR_FADE"][s] = {"tf_meta": tm3, "sig": sig_opr, "exit_sig": ex_19, "atr": atr_h1, "warm": 205}

        # FX1_LON: Asian range 00-07 -> London BO 07-12, exit 1900 UTC
        s20 = m3["hx_sma20"].to_numpy(dtype=np.float64)
        tu = np.isfinite(s20) & np.isfinite(hs50) & (s20 > hs50)
        td = np.isfinite(s20) & np.isfinite(hs50) & (s20 < hs50)
        slon, rng_lon = l11a._build_asian_custom(m3, hatr3, 0, 700, 700, 1200, 2.0, 0.0, tu, td)
        vr3 = m3["vr"].to_numpy(dtype=np.float64)
        slon = np.where(np.isfinite(vr3) & (vr3 >= 1.1) & vh, slon, 0).astype(np.int8)
        preps["FX1_LON_BO"][s] = {
            "tf_meta": tm3, "sig": slon, "exit_sig": ex_19, "atr": atr_h1, "sl_override": rng_lon, "warm": 205,
        }
        # FX1_W1_LON: London Zarattini BO 0700-1500 UTC
        preps["FX1_W1_LON"][s] = {
            "tf_meta": tm3, "sig": l11b.build_zarattini_sig(m3, 700, 1500, 1.0, True),
            "atr": atr_h1, "warm": 205,
        }

        # FX2_FIX: Local-session W-pattern & post-London reversal
        ex_12 = np.where(hhmm == 1200, 2, 0).astype(np.int8)
        preps["FX2_EU_SHORT"][s] = {
            "tf_meta": tm3, "sig": np.where(vh & (hhmm == 600), -1, 0).astype(np.int8),
            "exit_sig": ex_12, "atr": atr_h1, "warm": 205,
        }
        preps["FX2_US_LONG"][s] = {
            "tf_meta": tm3, "sig": np.where(vh & (hhmm == 1300), 1, 0).astype(np.int8),
            "exit_sig": ex_19, "atr": atr_h1, "warm": 205,
        }
        sig_wc = np.where(vh & (hhmm == 600), -1, np.where(vh & (hhmm == 1300), 1, 0)).astype(np.int8)
        ex_wc = np.where(hhmm == 1200, -1, np.where(hhmm == 1900, 1, 0)).astype(np.int8)
        preps["FX2_W_CYCLE"][s] = {"tf_meta": tm3, "sig": sig_wc, "exit_sig": ex_wc, "atr": atr_h1, "warm": 205}
        eu_chg = c3 - pd.Series(c3).shift(7).to_numpy()
        ok_cf = vh & (hhmm == 1300) & np.isfinite(hatr3) & (hatr3 > 0) & np.isfinite(eu_chg)
        sig_cf = np.where(ok_cf & (eu_chg >= 0.45 * hatr3), -1, np.where(ok_cf & (eu_chg <= -0.45 * hatr3), 1, 0)).astype(np.int8)
        preps["FX2_COND_FADE"][s] = {"tf_meta": tm3, "sig": sig_cf, "exit_sig": ex_19, "atr": atr_h1, "warm": 205}

        # --- M1_TSMOM (D1 weekly Friday rebalance, ATR-normalized shift-invariant) ---
        cd_s = pd.Series(md["c"].to_numpy(dtype=np.float64))
        at_s = pd.Series(atrd)
        dow_d = pd.to_datetime(md["open_time"], utc=True).dt.dayofweek.to_numpy()
        for lb in [20, 60, 120]:
            z_mom = ((cd_s - cd_s.shift(lb)) / (at_s * np.sqrt(lb)).replace(0.0, np.nan)).to_numpy()
            sv = np.where(
                (dow_d == 4) & np.isfinite(z_mom) & (z_mom > 0.25), 1,
                np.where((dow_d == 4) & np.isfinite(z_mom) & (z_mom < -0.25), -1, 0),
            ).astype(np.int8)
            preps[f"M1_TSMOM_{lb}"][s] = {"tf_meta": tmd, "sig": sv, "atr": atrd, "warm": max(205, lb + 10)}

        # --- M2_DON (Two-sided H4 & D1 Donchian BO w/ ATR trail) ---
        mh4 = F["h4_lr3"][s]
        h4_h = pd.Series(mh4["h"].to_numpy(dtype=np.float64))
        h4_l = pd.Series(mh4["l"].to_numpy(dtype=np.float64))
        h4_c = mh4["c"].to_numpy(dtype=np.float64)
        h4_s200 = mh4["sma200"].to_numpy(dtype=np.float64)
        dh4 = h4_h.shift(1).rolling(40, min_periods=40).max().to_numpy()
        dl4 = h4_l.shift(1).rolling(40, min_periods=40).min().to_numpy()
        l4 = np.isfinite(h4_s200) & (h4_c > h4_s200) & np.isfinite(dh4) & (h4_c > dh4)
        s4 = np.isfinite(h4_s200) & (h4_c < h4_s200) & np.isfinite(dl4) & (h4_c < dl4)
        preps["M2_DON_H4_40"][s] = {
            "tf_meta": gmeta(f"h4_lr3_{s}", mh4),
            "sig": np.where(l4 & ~s4, 1, np.where(s4 & ~l4, -1, 0)).astype(np.int8),
            "atr": mh4["atr"].to_numpy(dtype=np.float64), "warm": 490,
        }
        dh_d = pd.Series(md["h"].to_numpy(dtype=np.float64)).shift(1).rolling(20, min_periods=20).max().to_numpy()
        dl_d = pd.Series(md["l"].to_numpy(dtype=np.float64)).shift(1).rolling(20, min_periods=20).min().to_numpy()
        d_s50 = md["sma50"].to_numpy(dtype=np.float64)
        cd_np = md["c"].to_numpy(dtype=np.float64)
        ld = np.isfinite(d_s50) & (cd_np > d_s50) & np.isfinite(dh_d) & (cd_np > dh_d)
        sd = np.isfinite(d_s50) & (cd_np < d_s50) & np.isfinite(dl_d) & (cd_np < dl_d)
        preps["M2_DON_D1_20"][s] = {
            "tf_meta": tmd,
            "sig": np.where(ld & ~sd, 1, np.where(sd & ~ld, -1, 0)).astype(np.int8),
            "atr": atrd, "warm": 205,
        }

    # --- R3_SPREAD (Market-Neutral Fundamental Pairs, Shift-Invariant Cumulative ATR-Return Spread) ---
    panel_c, panel_a, panel_r, d1_dates = _build_aligned_d1_panel(F, syms)
    spread_defs: dict[str, dict] = {}
    for sa, sb, ptag in SPREAD_PAIRS:
        if sa not in syms or sb not in syms:
            continue
        diff_r = (panel_r[sa] - panel_r[sb]).fillna(0.0)
        cum_sp = diff_r.cumsum()
        # Only emit signals on dates where BOTH legs have valid bars
        both_ok = panel_c[sa].notna() & panel_c[sb].notna()

        for vname, mode, z_lb, z_th, sl_m, hold_b in [
            ("R3_PAIR_MR20", "MR", 20, 1.5, 2.0, 10),
            ("R3_PAIR_MR40", "MR", 40, 1.8, 2.0, 15),
            ("R3_PAIR_MOM20", "MOM", 20, 1.0, 1.8, 10),
        ]:
            if mode == "MR":
                mu = cum_sp.rolling(z_lb, min_periods=z_lb).mean()
                sd = cum_sp.rolling(z_lb, min_periods=z_lb).std().replace(0.0, np.nan)
                z = (cum_sp - mu) / sd
                hi = (both_ok & (z > z_th)).to_numpy()
                lo = (both_ok & (z < -z_th)).to_numpy()
                # MR: z > +th -> Short A / Long B; exit when z crosses back past 0
                sig_a = np.where(hi, -1, np.where(lo, 1, 0)).astype(np.int8)
                sig_b = (-sig_a).astype(np.int8)
                ex_a = np.where(z <= 0.0, -1, 1).astype(np.int8)
                ex_b = np.where(z <= 0.0, 1, -1).astype(np.int8)
            else:
                chg = cum_sp - cum_sp.shift(z_lb)
                sd = chg.rolling(60, min_periods=30).std().replace(0.0, np.nan)
                zm = chg / sd
                hi = (both_ok & (zm > z_th)).to_numpy()
                lo = (both_ok & (zm < -z_th)).to_numpy()
                # MOM: positive spread mom -> Long A / Short B; exit when zm crosses 0
                sig_a = np.where(hi, 1, np.where(lo, -1, 0)).astype(np.int8)
                sig_b = (-sig_a).astype(np.int8)
                ex_a = np.where(zm <= 0.0, 1, -1).astype(np.int8)
                ex_b = np.where(zm <= 0.0, -1, 1).astype(np.int8)

            df_sa = pd.Series(sig_a, index=panel_c.index)
            df_sb = pd.Series(sig_b, index=panel_c.index)
            df_ea = pd.Series(ex_a, index=panel_c.index)
            df_eb = pd.Series(ex_b, index=panel_c.index)
            pname = f"{vname}_{ptag}"
            spread_defs[pname] = {
                "pair_tag": ptag, "variant": vname, "leg_a": sa, "leg_b": sb,
                "cfg": dict(sl_m=sl_m, tp_m=0.0, hold_b=hold_b, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0),
                "prep_a": {
                    "tf_meta": gmeta(f"d1_{sa}", F["d1"][sa]),
                    "sig": df_sa.reindex(d1_dates[sa]).fillna(0).to_numpy(dtype=np.int8),
                    "exit_sig": df_ea.reindex(d1_dates[sa]).fillna(0).to_numpy(dtype=np.int8),
                    "atr": F["d1"][sa]["atr"].to_numpy(dtype=np.float64), "warm": 205,
                },
                "prep_b": {
                    "tf_meta": gmeta(f"d1_{sb}", F["d1"][sb]),
                    "sig": df_sb.reindex(d1_dates[sb]).fillna(0).to_numpy(dtype=np.int8),
                    "exit_sig": df_eb.reindex(d1_dates[sb]).fillna(0).to_numpy(dtype=np.int8),
                    "atr": F["d1"][sb]["atr"].to_numpy(dtype=np.float64), "warm": 205,
                },
            }

    # Single-symbol catalog: (strat_name, prep_key, family, cfg)
    catalog: list[tuple[str, str, str, dict]] = [
        # --- Group A ---
        ("S1_P11_L", "S1_P11", "S1", dict(sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0)),
        ("S1_P11_B", "S1_P11", "S1", dict(sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("S1_P11_S", "S1_P11", "S1", dict(sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=2, cap="fixed_start", rpct=25.0)),
        ("S1_M30_B", "S1_M30", "S1", dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="dynamic_eq", rpct=15.0)),
        ("S2_TRL",   "S2",     "S2", dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=0.0, trl_m=1.0, dmode=0, cap="dynamic_eq", rpct=15.0)),
        ("S2_TRL_L", "S2",     "S2", dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=0.0, trl_m=1.0, dmode=1, cap="dynamic_eq", rpct=15.0)),
        ("S2_TRL_S", "S2",     "S2", dict(sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=0.0, trl_m=1.0, dmode=2, cap="dynamic_eq", rpct=15.0)),
        ("S3_L",     "S3_BS",  "S3_L", dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=1, cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
        ("S3_S",     "S3_BS",  "S3_S", dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=2, cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
        ("N3_L",     "N3",     "N3", dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("N3_B",     "N3",     "N3", dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("N3_S",     "N3",     "N3", dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=2, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("W1_L",     "W1",     "W1", dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W1_B",     "W1",     "W1", dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W1_S",     "W1",     "W1", dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W3a_L",    "W3a_BS", "W3a_L", dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=1, cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
        ("W3a_S",    "W3a_BS", "W3a_S", dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
        ("X4_CHOP55_KELT15", "X4_CHOP",         "X4", dict(sl_m=2.0, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
        ("X4_ADX22_KELT15",  "X4_ADX22_KELT15", "X4", dict(sl_m=2.0, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
        ("X4_CHOP55_RSI2",   "X4_CHOP55_RSI2",  "X4", dict(sl_m=2.0, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
        ("X4_ADX22_RSI2",    "X4_ADX22_RSI2",   "X4", dict(sl_m=2.0, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
        ("X4_CHOP55_IBS15",  "X4_CHOP55_IBS15", "X4", dict(sl_m=2.0, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=1)),
        ("X1_K1D_SL30", "X1_LB120_K1", "X1", dict(sl_m=3.0, tp_m=0.0, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("X1_K1D_SL18", "X1_LB120_K1", "X1", dict(sl_m=1.8, tp_m=0.0, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, early_cut_bars=5, early_cut_r=-0.50)),
        ("X1_K2D_SL18", "X1_LB60_K2",  "X1", dict(sl_m=1.8, tp_m=0.0, hold_b=15, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, early_cut_bars=5, early_cut_r=-0.50)),
        # --- Group B ---
        ("R1_TOM_EOM_L5",  "R1_TOM_EOM_L5",  "R1_TOM", dict(sl_m=2.0, tp_m=0.0, hold_b=7, trail_mode=0, dmode=1, cap="fixed_start", rpct=25.0)),
        ("R1_TOM_EOM_L3",  "R1_TOM_EOM_L3",  "R1_TOM", dict(sl_m=2.0, tp_m=0.0, hold_b=6, trail_mode=0, dmode=1, cap="fixed_start", rpct=25.0)),
        ("R1_TOM_LS_FULL", "R1_TOM_LS_FULL", "R1_TOM", dict(sl_m=2.0, tp_m=0.0, hold_b=7, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("R2_OVN_LONG",    "R2_OVN_LONG",    "R2_OVN", dict(sl_m=2.5, tp_m=0.0, hold_b=16, trail_mode=0, dmode=1, cap="fixed_start", rpct=25.0)),
        ("R2_OVN_TREND",   "R2_OVN_TREND",   "R2_OVN", dict(sl_m=2.5, tp_m=0.0, hold_b=16, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("R2_EU_DRIFT_L",  "R2_EU_DRIFT_L",  "R2_OVN", dict(sl_m=2.0, tp_m=0.0, hold_b=6,  trail_mode=0, dmode=1, cap="fixed_start", rpct=25.0)),
        ("R2_OPR_FADE",    "R2_OPR_FADE",    "R2_OPR", dict(sl_m=2.0, tp_m=0.0, hold_b=8,  trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("FX1_LON_BO_B",   "FX1_LON_BO",     "FX1_LON", dict(sl_m=0.5, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("FX1_LON_BO_L",   "FX1_LON_BO",     "FX1_LON", dict(sl_m=0.5, tp_m=0.0, hold_b=8, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("FX1_W1_LON_B",   "FX1_W1_LON",     "FX1_LON", dict(sl_m=1.5, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("FX1_W1_LON_L",   "FX1_W1_LON",     "FX1_LON", dict(sl_m=1.5, tp_m=0.0, hold_b=8, trail_mode=0, dmode=1, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("FX2_EU_SHORT",   "FX2_EU_SHORT",   "FX2_FIX", dict(sl_m=2.5, tp_m=0.0, hold_b=7, trail_mode=0, dmode=2, cap="fixed_start", rpct=25.0)),
        ("FX2_US_LONG",    "FX2_US_LONG",    "FX2_FIX", dict(sl_m=2.5, tp_m=0.0, hold_b=7, trail_mode=0, dmode=1, cap="fixed_start", rpct=25.0)),
        ("FX2_W_CYCLE",    "FX2_W_CYCLE",    "FX2_FIX", dict(sl_m=2.5, tp_m=0.0, hold_b=7, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("FX2_COND_FADE",  "FX2_COND_FADE",  "FX2_FIX", dict(sl_m=2.5, tp_m=0.0, hold_b=7, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)),
        ("M1_TSMOM_20",    "M1_TSMOM_20",    "M1_TSMOM", dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("M1_TSMOM_60",    "M1_TSMOM_60",    "M1_TSMOM", dict(sl_m=1.8, tp_m=0.0, hold_b=20, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("M1_TSMOM_120",   "M1_TSMOM_120",   "M1_TSMOM", dict(sl_m=2.0, tp_m=0.0, hold_b=20, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("M2_DON_H4_40",   "M2_DON_H4_40",   "M2_DON",   dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
        ("M2_DON_D1_20",   "M2_DON_D1_20",   "M2_DON",   dict(sl_m=1.5, tp_m=0.0, hold_b=15, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0)),
    ]
    return preps, catalog, spread_defs


def _pf_from_pnls(pnls: list[float]) -> float:
    if not pnls:
        return 0.0
    gp = sum(x for x in pnls if x > 0.0)
    gl = -sum(x for x in pnls if x < 0.0)
    if gl <= 1e-12:
        return 99.0 if gp > 0.0 else 0.0
    return gp / gl


def _compute_h1_stats(y_pnls_0: dict[int, list[float]], y_pnls_2: dict[int, list[float]]) -> dict:
    h1_yrs = [2017, 2018, 2019, 2020, 2021]
    yn0 = {y: sum(y_pnls_0[y]) for y in h1_yrs}
    yn2 = {y: sum(y_pnls_2[y]) for y in h1_yrs}
    h1_grn0 = sum(1 for y in h1_yrs if yn0[y] > 0.0)
    h1_grn2 = sum(1 for y in h1_yrs if yn2[y] > 0.0)
    h1_act = sum(1 for y in h1_yrs if len(y_pnls_0[y]) > 0)
    best_y = max(h1_yrs, key=lambda y: yn0[y])
    ex_best_net = sum(yn0[y] for y in h1_yrs if y != best_y)
    ex_best_pnls = [p for y in h1_yrs if y != best_y for p in y_pnls_0[y]]
    ex_best_pf = _pf_from_pnls(ex_best_pnls)
    return {
        "h1_green_yrs": h1_grn0, "h1_green_2t": h1_grn2, "h1_active_yrs": h1_act,
        "h1_ex_best_net": ex_best_net, "h1_ex_best_pf": ex_best_pf, "h1_best_yr": best_y,
    }


def eval_single_cell(sname: str, fam: str, grp: str, s: str, prep: dict, m1: dict, cfg: dict) -> dict:
    user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
    # Dedicated H1-only simulation (no boundary trade leakage into H2!)
    h1_0 = l19a.sim_cand13_one(prep, m1, s, cfg, FULL_START, H2_START, slip_ticks=0.0, return_trades=True)
    h1_2 = l19a.sim_cand13_one(prep, m1, s, cfg, FULL_START, H2_START, slip_ticks=2.0, return_trades=False)
    sl_h1 = [abs(t["entry_px"] - t["sl_init"]) * h1_0["dpp_eff"] + fee for t in h1_0["trades_log"]]
    med_sl_h1 = float(np.median(sl_h1)) if sl_h1 else 0.0
    p90_sl_h1 = float(np.percentile(sl_h1, 90)) if sl_h1 else 0.0

    # Full 10y for untouched OOS H2/22-25 + fresh yearly slices (0t & 2t)
    r0 = l19a.sim_cand13_one(prep, m1, s, cfg, FULL_START, FULL_END, slip_ticks=0.0, return_trades=False)
    r2 = l19a.sim_cand13_one(prep, m1, s, cfg, FULL_START, FULL_END, slip_ticks=2.0, return_trades=False)

    y_pnls_0: dict[int, list[float]] = {}
    y_pnls_2: dict[int, list[float]] = {}
    y_net_0: dict[int, float] = {}
    y_net_2: dict[int, float] = {}
    grn0 = grn2 = 0
    for y in YEARS:
        a, b = Y_BOUNDS[y]
        ry0 = l19a.sim_cand13_one(prep, m1, s, cfg, a, b, slip_ticks=0.0, return_trades=True)
        ry2 = l19a.sim_cand13_one(prep, m1, s, cfg, a, b, slip_ticks=2.0, return_trades=True)
        y_pnls_0[y] = [float(t["pnl_af"]) for t in ry0["trades_log"]]
        y_pnls_2[y] = [float(t["pnl_af"]) for t in ry2["trades_log"]]
        y_net_0[y] = float(ry0["net_af"])
        y_net_2[y] = float(ry2["net_af"])
        if y_net_0[y] > 0.0:
            grn0 += 1
        if y_net_2[y] > 0.0:
            grn2 += 1

    hs = _compute_h1_stats(y_pnls_0, y_pnls_2)
    tr_h1 = int(h1_0["trades"])
    pf_h1_0 = float(h1_0["pf_full"])
    pf_h1_2 = float(h1_2["pf_full"])
    h1_score = pf_h1_2 * min(1.5, np.sqrt(max(tr_h1, 0) / 25.0)) * (0.6 + 0.1 * hs["h1_green_yrs"])

    row = {
        "strat": sname, "family": fam, "group": grp, "is_pair": 0,
        "root": s, "label": user_lbl, "live_sym": live_sym, "sector": sector,
        "ovn_mg": ovn_mg, "fee": fee,
        "tr_h1": tr_h1, "pf_h1_0t": pf_h1_0, "pf_h1_2t": pf_h1_2,
        "net_h1_0t": float(h1_0["net_af"]), "net_h1_2t": float(h1_2["net_af"]),
        "med_sl_h1_usd": med_sl_h1, "p90_sl_h1_usd": p90_sl_h1,
        "h1_green_yrs": hs["h1_green_yrs"], "h1_green_2t": hs["h1_green_2t"],
        "h1_active_yrs": hs["h1_active_yrs"],
        "h1_ex_best_net": hs["h1_ex_best_net"], "h1_ex_best_pf": hs["h1_ex_best_pf"],
        "h1_score": float(h1_score),
        "tr_full": int(r0["trades"]), "tr_h2": int(r0["tr_h2"]),
        "pf_full_0t": float(r0["pf_full"]), "pf_full_2t": float(r2["pf_full"]),
        "pf_h2_0t": float(r0["pf_h2"]), "pf_h2_2t": float(r2["pf_h2"]),
        "pf_22_25": float(r0["pf_22_25"]),
        "net_full_0t": float(r0["net_af"]), "net_full_2t": float(r2["net_af"]),
        "green_yrs_0t": grn0, "green_yrs_2t": grn2,
    }
    for y in YEARS:
        row[f"y{y}"] = y_net_0[y]
        row[f"y{y}_2t"] = y_net_2[y]
    # Pre-registered gate flags
    row["pass_loose_p15"] = int(tr_h1 >= 8 and pf_h1_0 >= 1.08)
    row["pass_strict_450"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_net"] > 0.0 and med_sl_h1 <= 450.0
    )
    row["pass_strict_600"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_net"] > 0.0 and med_sl_h1 <= 600.0
    )
    row["pass_strict_650"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_net"] > 0.0 and med_sl_h1 <= 650.0
    )
    row["pass_bal_600"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_pf"] >= 0.95 and med_sl_h1 <= 600.0
    )
    row["pass_wide_850"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.12 and pf_h1_2 >= 1.03
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_pf"] >= 0.90 and med_sl_h1 <= 850.0
    )
    return row


def _match_pair_trades(
    tl_a: list[dict], dpp_a: float, fee_a: float,
    tl_b: list[dict], dpp_b: float, fee_b: float,
) -> list[tuple[int, float, float]]:
    """Pair leg A & leg B trades by UTC entry date -> list of (entry_ts, paired_pnl_af, combined_sl_usd)."""
    def _dkey(ts: int) -> str:
        return pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d")
    map_b: dict[str, dict] = {}
    for tb in tl_b:
        dk = _dkey(tb["entry_ts"])
        if dk not in map_b:
            map_b[dk] = tb
    pairs: list[tuple[int, float, float]] = []
    for ta in tl_a:
        dk = _dkey(ta["entry_ts"])
        if dk in map_b:
            tb = map_b.pop(dk)
            pnl = float(ta["pnl_af"]) + float(tb["pnl_af"])
            sl_u = abs(ta["entry_px"] - ta["sl_init"]) * dpp_a + fee_a + abs(tb["entry_px"] - tb["sl_init"]) * dpp_b + fee_b
            pairs.append((int(ta["entry_ts"]), pnl, sl_u))
    return pairs


def eval_spread_pair(pname: str, pdef: dict, m1_map: dict) -> dict:
    sa, sb = pdef["leg_a"], pdef["leg_b"]
    cfg = pdef["cfg"]
    la_lbl, _, _, mg_a, fee_a, _ = mp.CAND13_SPECS[sa]
    lb_lbl, _, _, mg_b, fee_b, _ = mp.CAND13_SPECS[sb]

    def _run_paired(t0: int, t1: int, slip: float) -> list[tuple[int, float, float]]:
        ra = l19a.sim_cand13_one(pdef["prep_a"], m1_map[sa], sa, cfg, t0, t1, slip_ticks=slip, return_trades=True)
        rb = l19a.sim_cand13_one(pdef["prep_b"], m1_map[sb], sb, cfg, t0, t1, slip_ticks=slip, return_trades=True)
        return _match_pair_trades(ra["trades_log"], ra["dpp_eff"], fee_a, rb["trades_log"], rb["dpp_eff"], fee_b)

    h1_0 = _run_paired(FULL_START, H2_START, 0.0)
    h1_2 = _run_paired(FULL_START, H2_START, 2.0)
    full_0 = _run_paired(FULL_START, FULL_END, 0.0)
    full_2 = _run_paired(FULL_START, FULL_END, 2.0)
    h2_0 = [x for x in full_0 if x[0] >= H2_START]
    h2_2 = [x for x in full_2 if x[0] >= H2_START]
    h2_22_25 = [x for x in full_0 if H2_START <= x[0] < Y26_START]

    y_pnls_0: dict[int, list[float]] = {}
    y_pnls_2: dict[int, list[float]] = {}
    y_net_0: dict[int, float] = {}
    y_net_2: dict[int, float] = {}
    grn0 = grn2 = 0
    for y in YEARS:
        a, b = Y_BOUNDS[y]
        p0 = _run_paired(a, b, 0.0)
        p2 = _run_paired(a, b, 2.0)
        y_pnls_0[y] = [x[1] for x in p0]
        y_pnls_2[y] = [x[1] for x in p2]
        y_net_0[y] = sum(y_pnls_0[y])
        y_net_2[y] = sum(y_pnls_2[y])
        if y_net_0[y] > 0.0:
            grn0 += 1
        if y_net_2[y] > 0.0:
            grn2 += 1

    hs = _compute_h1_stats(y_pnls_0, y_pnls_2)
    sl_h1 = [x[2] for x in h1_0]
    med_sl_h1 = float(np.median(sl_h1)) if sl_h1 else 0.0
    p90_sl_h1 = float(np.percentile(sl_h1, 90)) if sl_h1 else 0.0
    tr_h1 = len(h1_0)
    pf_h1_0 = _pf_from_pnls([x[1] for x in h1_0])
    pf_h1_2 = _pf_from_pnls([x[1] for x in h1_2])
    h1_score = pf_h1_2 * min(1.5, np.sqrt(max(tr_h1, 0) / 25.0)) * (0.6 + 0.1 * hs["h1_green_yrs"])

    row = {
        "strat": pdef["variant"], "family": "R3_SPREAD", "group": "B", "is_pair": 1,
        "root": f"{sa}_{sb}", "label": f"{la_lbl}_{lb_lbl}", "live_sym": f"{la_lbl}/{lb_lbl}", "sector": "Spread",
        "ovn_mg": mg_a + mg_b, "fee": fee_a + fee_b,
        "tr_h1": tr_h1, "pf_h1_0t": pf_h1_0, "pf_h1_2t": pf_h1_2,
        "net_h1_0t": sum(x[1] for x in h1_0), "net_h1_2t": sum(x[1] for x in h1_2),
        "med_sl_h1_usd": med_sl_h1, "p90_sl_h1_usd": p90_sl_h1,
        "h1_green_yrs": hs["h1_green_yrs"], "h1_green_2t": hs["h1_green_2t"],
        "h1_active_yrs": hs["h1_active_yrs"],
        "h1_ex_best_net": hs["h1_ex_best_net"], "h1_ex_best_pf": hs["h1_ex_best_pf"],
        "h1_score": float(h1_score),
        "tr_full": len(full_0), "tr_h2": len(h2_0),
        "pf_full_0t": _pf_from_pnls([x[1] for x in full_0]),
        "pf_full_2t": _pf_from_pnls([x[1] for x in full_2]),
        "pf_h2_0t": _pf_from_pnls([x[1] for x in h2_0]),
        "pf_h2_2t": _pf_from_pnls([x[1] for x in h2_2]),
        "pf_22_25": _pf_from_pnls([x[1] for x in h2_22_25]),
        "net_full_0t": sum(x[1] for x in full_0), "net_full_2t": sum(x[1] for x in full_2),
        "green_yrs_0t": grn0, "green_yrs_2t": grn2,
    }
    for y in YEARS:
        row[f"y{y}"] = y_net_0[y]
        row[f"y{y}_2t"] = y_net_2[y]
    row["pass_loose_p15"] = int(tr_h1 >= 8 and pf_h1_0 >= 1.08)
    row["pass_strict_450"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_net"] > 0.0 and med_sl_h1 <= 450.0
    )
    row["pass_strict_600"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_net"] > 0.0 and med_sl_h1 <= 600.0
    )
    row["pass_strict_650"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_net"] > 0.0 and med_sl_h1 <= 650.0
    )
    row["pass_bal_600"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_pf"] >= 0.95 and med_sl_h1 <= 600.0
    )
    row["pass_wide_850"] = int(
        tr_h1 >= 15 and pf_h1_0 >= 1.12 and pf_h1_2 >= 1.03
        and hs["h1_green_yrs"] >= 3 and hs["h1_ex_best_pf"] >= 0.90 and med_sl_h1 <= 850.0
    )
    return row


def main():
    t0 = time.time()
    print(f"Building frames & loading M1 caches for AFF8: {AFF8}", flush=True)
    F = l19a.build_frames_ext(AFF8)
    m1_map = {s: mp.load_m1(s) for s in AFF8}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps, catalog, spread_defs = build_phase16_preps_and_catalog(F, gmeta, AFF8)
    print(f"Built {len(catalog)} single-sym strategies + {len(spread_defs)} spread pairs in {time.time() - t0:.1f}s", flush=True)

    rows: list[dict] = []
    # Single-symbol strategies
    for idx, (sname, pkey, fam, cfg) in enumerate(catalog, 1):
        grp = "A" if fam in {"S1", "S2", "S3_L", "S3_S", "N3", "W1", "W3a_L", "W3a_S", "X4", "X1"} else "B"
        for s in AFF8:
            r = eval_single_cell(sname, fam, grp, s, preps[pkey][s], m1_map[s], cfg)
            rows.append(r)
        if idx % 10 == 0 or idx == len(catalog):
            print(f"  Evaluated {idx}/{len(catalog)} single strategies ({time.time() - t0:.1f}s)", flush=True)

    # Spread pairs
    for pname, pdef in spread_defs.items():
        rows.append(eval_spread_pair(pname, pdef, m1_map))
    print(f"Evaluated {len(spread_defs)} spread pairs. Total cells={len(rows)} ({time.time() - t0:.1f}s)", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "loop20a_all_sleeves_matrix.csv", index=False)
    shutil.copy2(RES_DIR / "loop20a_all_sleeves_matrix.csv", SCRATCH / "loop20a_all_sleeves_matrix.csv")

    # 1. Print H1->H2 OOS persistence comparing loose P15 gate vs tightened gates
    print("\n=== 1. H1->H2 OOS PERSISTENCE BY GATE & FAMILY ===")
    fam_rows = []
    for gate_col in ["pass_loose_p15", "pass_wide_850", "pass_bal_600", "pass_strict_650", "pass_strict_600", "pass_strict_450"]:
        sub = df[df[gate_col] == 1]
        if sub.empty:
            fam_rows.append({"gate": gate_col, "family": "ALL", "n_h1": 0, "n_h2_gt105": 0, "n_h2_2t_gt105": 0,
                             "surv_rate_pct": 0.0, "med_pf_h1": 0.0, "med_pf_h2": 0.0, "med_pf_h2_2t": 0.0, "mean_grn": 0.0})
            continue
        ok_h2 = int((sub["pf_h2_0t"] >= 1.05).sum())
        ok_h2_2t = int((sub["pf_h2_2t"] >= 1.05).sum())
        rec = {
            "gate": gate_col, "family": "ALL", "n_h1": len(sub),
            "n_h2_gt105": ok_h2, "n_h2_2t_gt105": ok_h2_2t,
            "surv_rate_pct": 100.0 * ok_h2_2t / len(sub),
            "med_pf_h1": float(sub["pf_h1_0t"].median()),
            "med_pf_h2": float(sub["pf_h2_0t"].median()),
            "med_pf_h2_2t": float(sub["pf_h2_2t"].median()),
            "mean_grn": float(sub["green_yrs_0t"].mean()),
        }
        fam_rows.append(rec)
        print(f"  {gate_col:<17} n={len(sub):>3} | H2>=1.05={ok_h2:>2}/{len(sub):<2} | H2_2t>=1.05={ok_h2_2t:>2}/{len(sub):<2} ({rec['surv_rate_pct']:5.1f}%) | med H1/H2/H2_2t={rec['med_pf_h1']:.2f}/{rec['med_pf_h2']:.2f}/{rec['med_pf_h2_2t']:.2f} | avgG={rec['mean_grn']:.1f}")

    for fam, g in df[df["pass_strict_650"] == 1].groupby("family"):
        ok_h2 = int((g["pf_h2_0t"] >= 1.05).sum())
        ok_h2_2t = int((g["pf_h2_2t"] >= 1.05).sum())
        fam_rows.append({
            "gate": "pass_strict_650", "family": fam, "n_h1": len(g),
            "n_h2_gt105": ok_h2, "n_h2_2t_gt105": ok_h2_2t,
            "surv_rate_pct": 100.0 * ok_h2_2t / len(g),
            "med_pf_h1": float(g["pf_h1_0t"].median()),
            "med_pf_h2": float(g["pf_h2_0t"].median()),
            "med_pf_h2_2t": float(g["pf_h2_2t"].median()),
            "mean_grn": float(g["green_yrs_0t"].mean()),
        })
    fdf = pd.DataFrame(fam_rows)
    fdf.to_csv(RES_DIR / "loop20a_family_oos_persistence.csv", index=False)
    shutil.copy2(RES_DIR / "loop20a_family_oos_persistence.csv", SCRATCH / "loop20a_family_oos_persistence.csv")

    # 2. Save & print ALL strict-650 H1 survivors (with yearly 2017-2026 $)
    surv = df[df["pass_strict_650"] == 1].sort_values(["group", "label", "h1_score"], ascending=[True, True, False]).copy()
    surv.to_csv(RES_DIR / "loop20a_h1_survivors_yearly.csv", index=False)
    shutil.copy2(RES_DIR / "loop20a_h1_survivors_yearly.csv", SCRATCH / "loop20a_h1_survivors_yearly.csv")

    print(f"\n=== 2. ALL STRICT-650 H1 SURVIVORS ({len(surv)} cells; sorted by group, label, h1_score) ===")
    hdr = f"{'G':1s} {'LBL:STRAT':<25} {'FAM':<8} {'TR1':>3} {'H1_0':>4} {'H1_2':>4} {'H2_0':>4} {'H2_2':>4} {'SL$':>4} {'G10':>3} | " + " ".join(f"{y%100:>6}" for y in YEARS)
    print(hdr)
    print("-" * len(hdr))
    for _, r in surv.iterrows():
        ys = " ".join(f"{r[f'y{y}']:>+6.0f}" for y in YEARS)
        nm = f"{r['label']}:{r['strat']}"
        print(f"{r['group']} {nm:<25} {r['family']:<8} {int(r['tr_h1']):>3} {r['pf_h1_0t']:>4.2f} {r['pf_h1_2t']:>4.2f} {r['pf_h2_0t']:>4.2f} {r['pf_h2_2t']:>4.2f} {r['med_sl_h1_usd']:>4.0f} {int(r['green_yrs_0t']):>3} | {ys}")

    # 3. Group B standalone summary (even borderline H1>=1.05 & tr>=15 to inspect new alpha behavior)
    print("\n=== 3. GROUP B (NEW RATES/FX/GOLD/TREND/SPREAD) BEST H1 CELLS (tr_h1>=15, pf_h1_2t>=1.00) ===")
    gb = df[(df["group"] == "B") & (df["tr_h1"] >= 15) & (df["pf_h1_2t"] >= 1.00)].sort_values(["family", "h1_score"], ascending=[True, False])
    print(f"Total Group B cells with tr_h1>=15 & pf_h1_2t>=1.00: {len(gb)}")
    for _, r in gb.head(40).iterrows():
        nm = f"{r['label']}:{r['strat']}"
        flag = "*" if r["pass_strict_650"] == 1 else " "
        print(f" {flag} {nm:<27} {r['family']:<9} TR1={int(r['tr_h1']):>3} H1={r['pf_h1_0t']:.2f}/{r['pf_h1_2t']:.2f} H2={r['pf_h2_0t']:.2f}/{r['pf_h2_2t']:.2f} SL=${r['med_sl_h1_usd']:>4.0f} H1G={int(r['h1_green_yrs'])}/5 G10={int(r['green_yrs_0t']):>2}/10 exB=${r['h1_ex_best_net']:>+6.0f}")

    # Count distinct Group B (label, family) winners passing strict_650 AND OOS H2_2t >= 1.05
    gb_pass = df[(df["group"] == "B") & (df["pass_strict_650"] == 1) & (df["pf_h2_2t"] >= 1.05)]
    print(f"\nGroup B cells passing STRICT_650 AND OOS H2_2t>=1.05: {len(gb_pass)} (unique sym-fam: {len(gb_pass.drop_duplicates(['label','family']))})")
    gb_wide = df[(df["group"] == "B") & (df["pass_wide_850"] == 1) & (df["pf_h2_2t"] >= 1.05)]
    print(f"Group B cells passing WIDE_850   AND OOS H2_2t>=1.05: {len(gb_wide)} (unique sym-fam: {len(gb_wide.drop_duplicates(['label','family']))})")
    print(f"\nPhase 16A complete in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
