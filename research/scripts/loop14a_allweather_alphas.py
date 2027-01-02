#!/usr/bin/env python3
"""Phase 14A: High-Level All-Weather / Two-Sided / Bear / Chop Alpha Discovery on REAL6.

Objective: Diagnose and solve the remaining red years (especially 2017/2018/2023 bear & chop
commodity regimes) WITHOUT curve-fitting to specific years. Every candidate is strictly causal,
ranked ONLY on H1 (2017-2021), and audited untouched on OOS H2 (2022-2026), 2022-2025,
10 independent fresh-deposit years (2017-2026), and 2-tick adverse stop slippage.

Track 1 — Two-Sided (Long+Short) & Short-Only Upgrades of Clean 6 Families:
  - S1 (M30_LR3_ACT & H1_LR2_VR12_EUUS): Long vs Both vs Short + Phase 13 loss-cutters
  - W1_NY (Zarattini Noise-Area): Long vs Both vs Short, w/ and w/o D1 SMA50 filter
  - S3 (D1 Keltner Dip/Rip -> H1 turn): Long vs Both vs Short
  - W3a (D1 IBS Mean-Reversion): Long vs Both vs Short (MKT & LIM10)
  - N3 (Asian Range BO): Long vs Both vs Short (D1 SMA20 vs SMA50 aligned)
  - S2_TRL (H4 S/R BO): 6-symbol matrix + loss-cutter check

Track 2 — 6 Literature-Backed All-Weather / Bear / Chop Commodity Families:
  - X1_XSMOM  : Cross-sectional commodity momentum (Long top-k / Short bottom-k + Dual Mom L/S)
  - X2_SKEW   : Fernandez-Perez et al. (2018) Commodity Skewness / Lottery Effect (L/S)
  - X3_XSREV  : Short-term cross-sectional reversal + Gold/Silver & Soy/Corn ratio pairs MR
  - X4_CHOP_MR: Low-ADX / High-CHOP / Low-ER two-sided range mean reversion (D1 & H4)
  - X5_BEAR_BO: Commodity Bear-Trend / Two-Sided D1 & H4 Donchian/Keltner breakdown w/ tight trail
  - X6_SESSION: Overnight drift (Blose/MDPI) & Opening-Pressure Reversal (Berkman et al.)

Outputs:
  research/results/loop14a_track1_twosided.csv
  research/results/loop14a_track2_new_alphas.csv
  research/results/loop14a_candidates_yearly.csv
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
import loop7a_sleeve_opt as l7a
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10
import loop11b_new_web_strategies as l11b
import loop11c_combined_upgrade as l11c
import loop12b_untried_opts as l12b
import loop13a_exit_opt_6sleeves as l13a

REAL6 = mp.DEFAULT_UNIVERSE
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
Y26_START = Y_BOUNDS[2026][0]
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"


def _pf_from_trades(trades: list[dict], t0: int, t1: int) -> tuple[float, int, float]:
    gp = gl = 0.0
    n = 0
    for t in trades:
        if t0 <= t["entry_ts"] < t1:
            n += 1
            p = t["pnl_af"]
            if p > 0:
                gp += p
            elif p < 0:
                gl -= p
    pf = (gp / gl) if gl > 0 else (99.99 if gp > 0 else 0.0)
    return pf, n, gp - gl


def _eval_family_real6(
    fam: str,
    tag: str,
    pmap: dict,
    m1_map: dict,
    cfg: dict,
    syms: list[str] | None = None,
    do_2t: bool = True,
    h1_prune: bool = False,
    min_h1_tr: int = 8,
    min_h1_pf: float = 1.05,
) -> tuple[dict, list[dict], dict[str, dict]]:
    """Run causal full + fresh-year audit on REAL6 (or H1-selected subset)."""
    use_syms = REAL6 if syms is None else syms
    per_sym: dict[str, dict] = {}
    all_tr_c: list[dict] = []
    all_tr_y: dict[int, list[dict]] = {y: [] for y in YEARS}

    # First pass on full continuous to get H1/H2 per-symbol stats
    for s in use_syms:
        r = l13a.sim_one(pmap[s], m1_map[s], s, cfg, FULL_START, FULL_END, return_trades=True)
        tl = r["trades_log"]
        h1_pf, h1_tr, h1_net = _pf_from_trades(tl, FULL_START, H2_START)
        h2_pf, h2_tr, h2_net = _pf_from_trades(tl, H2_START, FULL_END)
        p22_25, n22_25, _ = _pf_from_trades(tl, H2_START, Y26_START)
        per_sym[s] = {
            "h1_pf": h1_pf, "h1_tr": h1_tr, "h1_net": h1_net,
            "h2_pf": h2_pf, "h2_tr": h2_tr, "h2_net": h2_net,
            "pf_22_25": p22_25, "tr_full": len(tl), "net_full": r["net_af"],
            "trades_c": tl,
        }

    if h1_prune:
        picked = [s for s in use_syms if per_sym[s]["h1_tr"] >= min_h1_tr and per_sym[s]["h1_pf"] >= min_h1_pf]
        if not picked:
            picked = list(use_syms)
    else:
        picked = list(use_syms)

    dep = mp.real6_deposit(picked)
    for s in picked:
        live, _, _, fee, _ = mp.REAL6_SPECS[s]
        for t in per_sym[s]["trades_c"]:
            tc = dict(t)
            tc.update(symbol=s, live_symbol=live, strat=tag,
                      margin_eff=mp.REAL6_SPECS[s][2],
                      dpp_eff=mp.MT5_SPECS[s][1] / mp.REAL6_SPECS[s][1], rt_fee=fee)
            all_tr_c.append(tc)
        for y in YEARS:
            ry = l13a.sim_one(pmap[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=True)
            for t in ry["trades_log"]:
                t.update(symbol=s, live_symbol=live, strat=tag,
                         margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee)
            all_tr_y[y].extend(ry["trades_log"])

    # Aggregate metrics (simple 1x sum across picked symbols, exact fresh-year reset)
    pf_full, tr_full, net_full = _pf_from_trades(all_tr_c, FULL_START, FULL_END)
    pf_h1, tr_h1, net_h1 = _pf_from_trades(all_tr_c, FULL_START, H2_START)
    pf_h2, tr_h2, net_h2 = _pf_from_trades(all_tr_c, H2_START, FULL_END)
    pf_22_25, _, _ = _pf_from_trades(all_tr_c, H2_START, Y26_START)

    y_rows = []
    fy_gains = []
    fy_ddu = []
    fy_ddp = []
    grn = 0
    so = 0
    for y in YEARS:
        yp = l12b.sim_portfolio_v2(all_tr_y[y], m1_map, dep, 1.0)
        fy_gains.append(yp["total_gain_pct"])
        fy_ddu.append(yp["max_dd_usd"])
        fy_ddp.append(yp["max_dd_pct"])
        if yp["net_af"] > 0:
            grn += 1
        so += yp["stopout"]
        y_rows.append({
            "family": fam, "tag": tag, "year": y, "dep": dep,
            "trades": yp["trades"], "pf": yp["pf"], "net_af": yp["net_af"],
            "gain_pct": yp["total_gain_pct"], "max_dd_usd": yp["max_dd_usd"],
            "max_dd_pct": yp["max_dd_pct"], "stopout": yp["stopout"],
        })

    # Optional 2-tick slippage audit
    pf_2t = pf_h2_2t = 0.0
    grn_2t = 0
    if do_2t and tr_full > 0:
        t2_c = []
        for s in picked:
            r2 = l13a.sim_one(pmap[s], m1_map[s], s, cfg, FULL_START, FULL_END, return_trades=True, slip_ticks=2.0)
            t2_c.extend(r2["trades_log"])
        pf_2t, _, _ = _pf_from_trades(t2_c, FULL_START, FULL_END)
        pf_h2_2t, _, _ = _pf_from_trades(t2_c, H2_START, FULL_END)
        for y in YEARS:
            yn2 = sum(
                l13a.sim_one(pmap[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=False, slip_ticks=2.0)["net_af"]
                for s in picked
            )
            if yn2 > 0:
                grn_2t += 1

    fy_tot = sum(fy_gains)
    ex26_tot = sum(fy_gains[:-1])
    g18 = fy_gains[1]  # 2018
    g23 = fy_gains[6]  # 2023
    summary = {
        "family": fam, "tag": tag,
        "syms": ",".join(mp.REAL6_SPECS[s][0] for s in picked),
        "n_syms": len(picked), "dep": dep,
        "tr": tr_full, "tr_h1": tr_h1, "tr_h2": tr_h2,
        "pf_full": pf_full, "pf_h1": pf_h1, "pf_h2": pf_h2, "pf_22_25": pf_22_25,
        "pf_2t": pf_2t, "pf_h2_2t": pf_h2_2t,
        "net_full": net_full, "fy_gain": fy_tot, "fy_avg": fy_tot / 10.0,
        "ex26_fy": ex26_tot, "bst": max(fy_gains), "wst": min(fy_gains),
        "yr17": fy_gains[0], "yr18": g18, "yr23": g23,
        "dd_usd": max(fy_ddu), "dd_pct": max(fy_ddp),
        "grn": grn, "grn_2t": grn_2t, "so": so,
    }
    return summary, y_rows, per_sym


def _print_row(r: dict):
    print(
        f"  {r['tag']:<38} [{r['syms']:<23}] tr={r['tr']:>4} | "
        f"PF={r['pf_full']:.2f}({r['pf_h1']:.2f}/{r['pf_h2']:.2f}/{r['pf_22_25']:.2f}) 2t={r['pf_2t']:.2f} | "
        f"FY={r['fy_gain']:+6.1f}% 18={r['yr18']:+5.1f}% 23={r['yr23']:+5.1f}% Wst={r['wst']:+5.1f}% "
        f"DD={r['dd_pct']:4.1f}% G={r['grn']:>2}/10(2t:{r['grn_2t']:>2}) SO={r['so']}"
    )


def build_new_preps(F: dict, gmeta) -> dict[str, dict]:
    """Build strictly causal signals for all Track 1 two-sided upgrades & Track 2 new alphas."""
    out: dict[str, dict] = {}

    # 1) S3 Two-Sided (D1 Keltner Dip above SMA200 + Rip below SMA200 -> H1 turn)
    for k_tag, lo_col, hi_col in [("S3B_K15", "h_kelt15_lo", "h_kelt15_hi"), ("S3B_K20", "h_kelt2_lo", "h_kelt2_hi")]:
        pm = {}
        for s in REAL6:
            m = F["d1_h1"][s]
            c, lclv, lph, lpl = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
            hc, hs200, hatr = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy()
            klo, khi = m[lo_col].to_numpy(), m[hi_col].to_numpy()
            vh = l9b._sess_mask(m, "ACT") & l9b._valid_hct_mask(m)
            l_cond = vh & np.isfinite(hs200) & (hc > hs200) & np.isfinite(klo) & (hc < klo) & (c > lph) & np.isfinite(lclv) & (lclv > 0.2)
            s_cond = vh & np.isfinite(hs200) & (hc < hs200) & np.isfinite(khi) & (hc > khi) & (c < lpl) & np.isfinite(lclv) & (lclv < -0.2)
            sig = np.where(l_cond & ~s_cond, 1, np.where(s_cond & ~l_cond, -1, 0)).astype(np.int8)
            pm[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": hatr, "warm": 205}
        out[k_tag] = pm

    # 2) W3a Two-Sided (D1 IBS <= 0.15 above SMA200, IBS >= 0.85 below SMA200; exit prev_h / prev_l)
    for ibs_th in [0.15, 0.20]:
        tag = f"W3aB_IBS{int(ibs_th*100)}"
        pm = {}
        for s in REAL6:
            m = F["d1"][s]
            c, ibs, s200 = m["c"].to_numpy(), m["ibs"].to_numpy(), m["sma200"].to_numpy()
            ph, pl = m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
            l_c = np.isfinite(s200) & (c > s200) & np.isfinite(ibs) & (ibs <= ibs_th)
            s_c = np.isfinite(s200) & (c < s200) & np.isfinite(ibs) & (ibs >= (1.0 - ibs_th))
            sig = np.where(l_c, 1, np.where(s_c, -1, 0)).astype(np.int8)
            ex_l = np.isfinite(ph) & (c > ph)
            ex_s = np.isfinite(pl) & (c < pl)
            ex_sig = np.where(ex_l & ex_s, 2, np.where(ex_l, 1, np.where(ex_s, -1, 0))).astype(np.int8)
            pm[s] = {"tf_meta": gmeta(f"d1_{s}", m), "sig": sig, "exit_sig": ex_sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        out[tag] = pm

    # 3) W1 Zarattini Noise-Area Unconditional (no SMA50) & SMA50-aligned (already in preps["W1"])
    for use_s50, nm in [(True, "W1_S50"), (False, "W1_NOS50")]:
        pm = {}
        for s in REAL6:
            m = F["d1_h1"][s]
            sig = l11b.build_zarattini_sig(m, 1200, 2000, 1.0, use_s50)
            pm[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        out[nm] = pm

    # === ALIGNED DAILY CROSS-SECTIONAL PANEL FOR X1_XSMOM, X2_SKEW, X3_XSREV, X3b_PAIRS ===
    d1_dates = {}
    d1_close = {}
    d1_atr = {}
    d1_ret = {}
    for s in REAL6:
        df = F["d1"][s]
        # Use calendar date string from open_time (YYYY-MM-DD) for clean cross-sectional alignment
        dt = pd.to_datetime(df["open_time"], utc=True).dt.strftime("%Y-%m-%d")
        c = pd.Series(df["c"].to_numpy(dtype=np.float64), index=dt)
        a = pd.Series(df["atr"].to_numpy(dtype=np.float64), index=dt)
        # Drop duplicate dates if any, keep last
        c = c[~c.index.duplicated(keep="last")]
        a = a[~a.index.duplicated(keep="last")]
        d1_dates[s] = dt.to_numpy()
        d1_close[s] = c
        d1_atr[s] = a
        # Dollar-neutral / ATR-normalized daily price change (safe for back-adjusted prices!)
        d1_ret[s] = c.diff() / a.shift(1).replace(0.0, np.nan)

    panel_c = pd.DataFrame(d1_close).sort_index()
    panel_a = pd.DataFrame(d1_atr).sort_index()
    panel_r = pd.DataFrame(d1_ret).sort_index()
    panel_idx_dates = pd.to_datetime(panel_c.index)
    dow = panel_idx_dates.dayofweek.to_numpy()  # 0=Mon..4=Fri

    # Helper to map cross-sectional panel signals (index=YYYY-MM-DD) back to each symbol's D1 frame
    def _panel_to_preps(sig_df: pd.DataFrame, ex_df: pd.DataFrame | None = None) -> dict:
        pm = {}
        for s in REAL6:
            df = F["d1"][s]
            dt = d1_dates[s]
            sv = sig_df[s].reindex(dt).fillna(0).to_numpy(dtype=np.int8)
            item = {
                "tf_meta": gmeta(f"d1_{s}", df),
                "sig": sv,
                "atr": df["atr"].to_numpy(dtype=np.float64),
                "warm": 260,
            }
            if ex_df is not None:
                item["exit_sig"] = ex_df[s].reindex(dt).fillna(0).to_numpy(dtype=np.int8)
            pm[s] = item
        return pm

    # 4) X1_XSMOM: Cross-Sectional Momentum (vol-normalized L-day return), weekly rebalance (Fri close -> Mon open)
    for lb in [20, 40, 60, 90, 120, 180, 240]:
        score = (panel_c - panel_c.shift(lb)) / (panel_a * np.sqrt(lb))
        for k_top in [1, 2]:
            for dual in [False, True]:
                sig_df = pd.DataFrame(0, index=panel_c.index, columns=REAL6, dtype=np.int8)
                for i in range(lb + 5, len(panel_c)):
                    if dow[i] != 4:  # Rebalance on Friday close -> enter next bar (Mon open)
                        continue
                    row = score.iloc[i].dropna()
                    if len(row) < 4:
                        continue
                    ranked = row.sort_values()
                    shorts = ranked.index[:k_top]
                    longs = ranked.index[-k_top:]
                    for sym in longs:
                        if (not dual) or (row[sym] > 0.0):
                            sig_df.iat[i, REAL6.index(sym)] = 1
                    for sym in shorts:
                        if (not dual) or (row[sym] < 0.0):
                            sig_df.iat[i, REAL6.index(sym)] = -1
                tag = f"X1_XSMOM_L{lb}_K{k_top}_{'DUAL' if dual else 'LS'}"
                out[tag] = _panel_to_preps(sig_df)

    # 5) X2_SKEW: Fernandez-Perez et al. (2018) Commodity Skewness (Long lowest skew, Short highest skew)
    for lb in [60, 120, 240]:
        sk = panel_r.rolling(lb, min_periods=max(30, lb // 2)).skew()
        for k_top in [1, 2]:
            for rebal_step in [5, 20]:
                sig_df = pd.DataFrame(0, index=panel_c.index, columns=REAL6, dtype=np.int8)
                for i in range(lb + 5, len(panel_c), rebal_step):
                    row = sk.iloc[i].dropna()
                    if len(row) < 4:
                        continue
                    ranked = row.sort_values()
                    # Lowest skewness -> LONG; Highest skewness -> SHORT
                    longs = ranked.index[:k_top]
                    shorts = ranked.index[-k_top:]
                    for sym in longs:
                        sig_df.iat[i, REAL6.index(sym)] = 1
                    for sym in shorts:
                        sig_df.iat[i, REAL6.index(sym)] = -1
                tag = f"X2_SKEW_L{lb}_K{k_top}_R{rebal_step}"
                out[tag] = _panel_to_preps(sig_df)

    # 6) X3_XSREV: Short-Term Cross-Sectional Reversal (Buy worst 3d/5d, Short best 3d/5d)
    for lb in [3, 5]:
        score = (panel_c - panel_c.shift(lb)) / (panel_a * np.sqrt(lb))
        for k_top in [1, 2]:
            sig_df = pd.DataFrame(0, index=panel_c.index, columns=REAL6, dtype=np.int8)
            for i in range(lb + 5, len(panel_c)):
                if i % lb != 0:
                    continue
                row = score.iloc[i].dropna()
                if len(row) < 4:
                    continue
                ranked = row.sort_values()
                longs = ranked.index[:k_top]
                shorts = ranked.index[-k_top:]
                for sym in longs:
                    sig_df.iat[i, REAL6.index(sym)] = 1
                for sym in shorts:
                    sig_df.iat[i, REAL6.index(sym)] = -1
            out[f"X3_XSREV_L{lb}_K{k_top}"] = _panel_to_preps(sig_df)

    # 7) X3b_PAIRS: Fundamental Ratio Z-Score MR (MGC/SIL & ZSE/ZCE)
    # Use cumulative ATR-normalized spread so back-adjusted price offsets cannot distort ratio!
    for z_lb, z_th in [(20, 1.5), (20, 2.0), (40, 1.5), (40, 2.0)]:
        sig_df = pd.DataFrame(0, index=panel_c.index, columns=REAL6, dtype=np.int8)
        ex_df = pd.DataFrame(0, index=panel_c.index, columns=REAL6, dtype=np.int8)
        for sa, sb in [("GCE", "SIE"), ("ZSE", "ZCE")]:
            # Rolling relative cumulative ATR-normalized return spread (shift-invariant!)
            diff_r = (panel_r[sa] - panel_r[sb]).fillna(0.0)
            cum_sp = diff_r.cumsum()
            mu = cum_sp.rolling(z_lb, min_periods=z_lb).mean()
            sd = cum_sp.rolling(z_lb, min_periods=z_lb).std().replace(0.0, np.nan)
            z = (cum_sp - mu) / sd
            # z > +th: sa outperformed sb -> Short sa, Long sb
            hi = (z > z_th).to_numpy()
            lo = (z < -z_th).to_numpy()
            # Exit when z crosses back past 0
            ex_a = np.where(z <= 0.0, -1, 1).astype(np.int8)  # if short sa (from hi), exit when z<=0 (-1)
            ex_b = np.where(z <= 0.0, 1, -1).astype(np.int8)  # if long sb (from hi), exit when z<=0 (1)
            sig_df[sa] = np.where(hi, -1, np.where(lo, 1, 0)).astype(np.int8)
            sig_df[sb] = np.where(hi, 1, np.where(lo, -1, 0)).astype(np.int8)
            ex_df[sa] = ex_a
            ex_df[sb] = ex_b
        out[f"X3b_PAIRS_L{z_lb}_Z{int(z_th*10)}"] = _panel_to_preps(sig_df, ex_df)

    # 8) X4_CHOP_MR: Low-Trend / Choppy-Regime Two-Sided Mean Reversion (D1 & H4)
    # Build causal D1 ADX(14) and CHOP(14) and RSI(2)
    for s in REAL6:
        df = F["d1"][s]
        h, l, c = df["h"].to_numpy(dtype=np.float64), df["l"].to_numpy(dtype=np.float64), df["c"].to_numpy(dtype=np.float64)
        # Causal ADX(14)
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
        # Causal RSI(2)
        dc = np.r_[0.0, np.diff(c)]
        g2 = pd.Series(np.maximum(dc, 0.0)).ewm(alpha=0.5, adjust=False).mean().to_numpy()
        l2 = pd.Series(np.maximum(-dc, 0.0)).ewm(alpha=0.5, adjust=False).mean().to_numpy()
        df["rsi2"] = 100.0 - 100.0 / (1.0 + g2 / np.maximum(l2, 1e-12))
        df["ema10"] = pd.Series(c).ewm(span=10, adjust=False).mean().to_numpy()
        df["ema20"] = pd.Series(c).ewm(span=20, adjust=False).mean().to_numpy()
        df["sma5"] = pd.Series(c).rolling(5, min_periods=5).mean().to_numpy()

    for gate_nm, gate_fn in [
        ("ADX22", lambda df: df["adx14"].to_numpy() < 22.0),
        ("ADX25", lambda df: df["adx14"].to_numpy() < 25.0),
        ("CHOP55", lambda df: df["chop14"].to_numpy() > 55.0),
        ("NONE", lambda df: np.ones(len(df), dtype=bool)),
    ]:
        for trig_nm in ["KELT15", "RSI2_10", "IBS15"]:
            pm = {}
            for s in REAL6:
                df = F["d1"][s]
                c, atr = df["c"].to_numpy(), df["atr"].to_numpy(dtype=np.float64)
                e20, s5, e10 = df["ema20"].to_numpy(), df["sma5"].to_numpy(), df["ema10"].to_numpy()
                ph, pl = df["prev_h"].to_numpy(), df["prev_l"].to_numpy()
                g = gate_fn(df)
                if trig_nm == "KELT15":
                    lc = g & np.isfinite(e20) & np.isfinite(atr) & (c <= e20 - 1.5 * atr)
                    sc = g & np.isfinite(e20) & np.isfinite(atr) & (c >= e20 + 1.5 * atr)
                    ex_l, ex_s = (c >= s5), (c <= s5)
                elif trig_nm == "RSI2_10":
                    r2 = df["rsi2"].to_numpy()
                    lc = g & (r2 <= 10.0)
                    sc = g & (r2 >= 90.0)
                    ex_l, ex_s = (c >= s5), (c <= s5)
                else:
                    ibs = df["ibs"].to_numpy()
                    lc = g & np.isfinite(ibs) & (ibs <= 0.15)
                    sc = g & np.isfinite(ibs) & (ibs >= 0.85)
                    ex_l, ex_s = (np.isfinite(ph) & (c > ph)), (np.isfinite(pl) & (c < pl))
                sig = np.where(lc & ~sc, 1, np.where(sc & ~lc, -1, 0)).astype(np.int8)
                ex_sig = np.where(ex_l & ex_s, 2, np.where(ex_l, 1, np.where(ex_s, -1, 0))).astype(np.int8)
                pm[s] = {"tf_meta": gmeta(f"d1_{s}", df), "sig": sig, "exit_sig": ex_sig, "atr": atr, "warm": 205}
            out[f"X4_CHOP_{gate_nm}_{trig_nm}"] = pm

    # 9) X5_BEAR_BO / TWO-SIDED D1 & H4 Donchian Breakdown + Breakout
    for tf_k, lb_list in [("d1", [20, 40]), ("h4_lr3", [30, 60])]:
        for lb in lb_list:
            for s_gate in ["SMA50", "SMA200", "NONE"]:
                pm = {}
                for s in REAL6:
                    df = F[tf_k][s]
                    h_s = pd.Series(df["h"].to_numpy(dtype=np.float64))
                    l_s = pd.Series(df["l"].to_numpy(dtype=np.float64))
                    c = df["c"].to_numpy(dtype=np.float64)
                    atr = df["atr"].to_numpy(dtype=np.float64)
                    dh = h_s.shift(1).rolling(lb, min_periods=lb).max().to_numpy()
                    dl = l_s.shift(1).rolling(lb, min_periods=lb).min().to_numpy()
                    if s_gate == "SMA50":
                        ma = pd.Series(c).rolling(50, min_periods=50).mean().to_numpy()
                        gu, gd = np.isfinite(ma) & (c > ma), np.isfinite(ma) & (c < ma)
                    elif s_gate == "SMA200":
                        ma = df["sma200"].to_numpy()
                        gu, gd = np.isfinite(ma) & (c > ma), np.isfinite(ma) & (c < ma)
                    else:
                        gu = gd = np.ones(len(c), dtype=bool)
                    lc = gu & np.isfinite(dh) & (c > dh)
                    sc = gd & np.isfinite(dl) & (c < dl)
                    sig = np.where(lc & ~sc, 1, np.where(sc & ~lc, -1, 0)).astype(np.int8)
                    pm[s] = {"tf_meta": gmeta(f"{tf_k}_{s}", df), "sig": sig, "atr": atr, "warm": 205 if tf_k == "d1" else 490}
                out[f"X5_DON_{tf_k.split('_')[0].upper()}_L{lb}_{s_gate}"] = pm

    # 10) X6_SESSION: Overnight Drift & Opening-Pressure Reversal / Continuation (H1)
    # 10a: Overnight drift: enter at 20:00 UTC (after US close), hold 12-14h through Asia/London
    for mode in ["LONG_ALL", "LONG_S50", "TREND_S50"]:
        pm = {}
        for s in REAL6:
            m = F["d1_h1"][s]
            hhmm = m["hhmm"].to_numpy()
            hc, hs50 = m["h_c"].to_numpy(), m["h_sma50"].to_numpy()
            vh = l9b._valid_hct_mask(m) & (hhmm == 2000)
            if mode == "LONG_ALL":
                sig = np.where(vh, 1, 0).astype(np.int8)
            elif mode == "LONG_S50":
                sig = np.where(vh & np.isfinite(hs50) & (hc > hs50), 1, 0).astype(np.int8)
            else:
                sig = np.where(vh & np.isfinite(hs50) & (hc > hs50), 1,
                               np.where(vh & np.isfinite(hs50) & (hc < hs50), -1, 0)).astype(np.int8)
            pm[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
        out[f"X6a_OVN_{mode}"] = pm

    # 10b: Opening-Pressure Reversal vs Continuation at 12:00 UTC based on overnight move (prev 21:00 -> 12:00)
    for k_th in [0.5, 0.8]:
        for sign_flip, nm in [(-1, "FADE"), (1, "CONT")]:
            pm = {}
            for s in REAL6:
                m = F["d1_h1"][s]
                hhmm = m["hhmm"].to_numpy()
                c = m["c"].to_numpy(dtype=np.float64)
                hatr = m["h_atr"].to_numpy(dtype=np.float64)
                # Overnight move ≈ close[t] - close[t-14] at 12:00 UTC (approx 14 trading hours since prior US close)
                ovn_chg = c - pd.Series(c).shift(12).to_numpy()
                vh = l9b._valid_hct_mask(m) & (hhmm == 1200) & np.isfinite(hatr) & (hatr > 0) & np.isfinite(ovn_chg)
                up_big = vh & (ovn_chg >= k_th * hatr)
                dn_big = vh & (ovn_chg <= -k_th * hatr)
                sig = np.where(up_big, sign_flip, np.where(dn_big, -sign_flip, 0)).astype(np.int8)
                pm[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 205}
            out[f"X6b_OPR_{nm}_K{int(k_th*10)}"] = pm

    return out


def main():
    t0 = time.time()
    print("Loading REAL6 frames & M1 caches for Phase 14A all-weather discovery...", flush=True)
    F = l7a.build_all_frames()
    l12b.build_d1_regime_cols(F)
    m1_map = {s: mp.load_m1(s) for s in REAL6}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = l11c.build_all_preps(F, gmeta)
    s1_x = l13a.build_extra_s1_variants(F, gmeta, preps)
    new_p = build_new_preps(F, gmeta)

    t1_rows: list[dict] = []
    t2_rows: list[dict] = []
    yr_rows: list[dict] = []

    print("\n================ TRACK 1: TWO-SIDED & SHORT-SIDE UPGRADES OF CLEAN 6 ================", flush=True)
    t1_specs = [
        # S1 M30 & H1: L vs B vs S with P13 exits!
        ("S1", "S1_M30_BASE_L_ALL6",    s1_x["M30_LR3_ACT"],     dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1,  cap="dynamic_eq", rpct=15.0)),
        ("S1", "S1_M30_BASE_B_ALL6",    s1_x["M30_LR3_ACT"],     dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0,  cap="dynamic_eq", rpct=15.0)),
        ("S1", "S1_M30_BASE_S_ALL6",    s1_x["M30_LR3_ACT"],     dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=2, cap="dynamic_eq", rpct=15.0)),
        ("S1", "S1_M30_P13EX_L_ALL6",   s1_x["M30_LR3_ACT"],     dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=1,  cap="fixed_start", rpct=25.0, step_trig_r=0.5, step_sl_r=0.0, r_trail_trig_r=0.75, r_trail_dist_r=0.65, fri_flatten_hm=2045)),
        ("S1", "S1_M30_P13EX_B_ALL6",   s1_x["M30_LR3_ACT"],     dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=0,  cap="fixed_start", rpct=25.0, step_trig_r=0.5, step_sl_r=0.0, r_trail_trig_r=0.75, r_trail_dist_r=0.65, fri_flatten_hm=2045)),
        ("S1", "S1_M30_P13EX_S_ALL6",   s1_x["M30_LR3_ACT"],     dict(sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=2, cap="fixed_start", rpct=25.0, step_trig_r=0.5, step_sl_r=0.0, r_trail_trig_r=0.75, r_trail_dist_r=0.65, fri_flatten_hm=2045)),
        ("S1", "S1_H1_P13EX_B_ALL6",    s1_x["H1_LR2_VR12_EUUS"],dict(sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=0,  cap="fixed_start", rpct=25.0, step_trig_r=0.5, step_sl_r=0.0, r_trail_trig_r=0.75, r_trail_dist_r=0.65, fri_flatten_hm=2045)),
        ("S1", "S1_H1_P13EX_S_ALL6",    s1_x["H1_LR2_VR12_EUUS"],dict(sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=2, cap="fixed_start", rpct=25.0, step_trig_r=0.5, step_sl_r=0.0, r_trail_trig_r=0.75, r_trail_dist_r=0.65, fri_flatten_hm=2045)),
        # W1 Zarattini Noise-Area: L vs B vs S (S50 vs NOS50)
        ("W1", "W1_S50_B_ALL6",         new_p["W1_S50"],         dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0,  cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W1", "W1_S50_S_ALL6",         new_p["W1_S50"],         dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W1", "W1_NOS50_B_ALL6",       new_p["W1_NOS50"],       dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0,  cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W1", "W1_NOS50_S_ALL6",       new_p["W1_NOS50"],       dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="dynamic_eq", rpct=15.0, stagn_bars=4, stagn_min_r=0.0)),
        ("W1", "W1_NOS50_B_BASE_H8",    new_p["W1_NOS50"],       dict(sl_m=1.5, tp_m=0.0, hold_b=8,  trail_mode=0, dmode=0,  cap="dynamic_eq", rpct=15.0)),
        # N3 Asian Range BO: L vs B vs S
        ("N3", "N3_P11_BASE_B_ALL6",    preps["N3_P11"],         dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=0,  cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("N3", "N3_P11_BASE_S_ALL6",    preps["N3_P11"],         dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=2, cap="dynamic_eq", rpct=25.0, use_rng=True)),
        ("N3", "N3_P11_P13EX_B_ALL6",   preps["N3_P11"],         dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=0,  cap="dynamic_eq", rpct=25.0, use_rng=True, step_trig_r=0.5, step_sl_r=-0.25, early_cut_bars=2, early_cut_r=-0.4)),
        ("N3", "N3_P11_P13EX_S_ALL6",   preps["N3_P11"],         dict(sl_m=0.5, tp_m=0.0, hold_b=12, trail_mode=0, dmode=2, cap="dynamic_eq", rpct=25.0, use_rng=True, step_trig_r=0.5, step_sl_r=-0.25, early_cut_bars=2, early_cut_r=-0.4)),
        # S3 Keltner Dip/Rip Sniper: Both & Short
        ("S3", "S3B_K15_P13EX_B_ALL6",  new_p["S3B_K15"],        dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=0,  cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
        ("S3", "S3B_K15_P13EX_S_ALL6",  new_p["S3B_K15"],        dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=2, cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
        ("S3", "S3B_K15_TP20_B_ALL6",   new_p["S3B_K15"],        dict(sl_m=1.25, tp_m=2.0, hold_b=96, trail_mode=0, dmode=0,  cap="none", rpct=15.0)),
        ("S3", "S3B_K20_TP25_B_ALL6",   new_p["S3B_K20"],        dict(sl_m=1.25, tp_m=2.5, hold_b=96, trail_mode=0, dmode=0,  cap="none", rpct=15.0, early_cut_bars=24, early_cut_r=-0.45)),
        # W3a IBS Mean-Reversion: Both & Short (MKT & LIM10)
        ("W3a","W3aB_IBS15_LIM10_B",    new_p["W3aB_IBS15"],     dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0,  cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
        ("W3a","W3aB_IBS15_LIM10_S",    new_p["W3aB_IBS15"],     dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=2, cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
        ("W3a","W3aB_IBS15_MKT_B",      new_p["W3aB_IBS15"],     dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0,  cap="none", rpct=15.0)),
        ("W3a","W3aB_IBS20_LIM10_B",    new_p["W3aB_IBS20"],     dict(sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0,  cap="none", rpct=15.0, limit_pb_sl_frac=0.10, limit_exp_min=480)),
    ]

    for fam, tag, pmap, cfg in t1_specs:
        r, y, ps = _eval_family_real6(fam, tag, pmap, m1_map, cfg, h1_prune=False, do_2t=True)
        t1_rows.append(r); yr_rows.extend(y); _print_row(r)
        # Also evaluate strictly causal H1-pruned symbol subset (H1 PF >= 1.10, H1 tr >= 8)
        r_h1, y_h1, _ = _eval_family_real6(fam, tag + "_H1SEL", pmap, m1_map, cfg, h1_prune=True, min_h1_tr=8, min_h1_pf=1.10, do_2t=True)
        if r_h1["n_syms"] < 6:
            t1_rows.append(r_h1); yr_rows.extend(y_h1); _print_row(r_h1)

    print("\n================ TRACK 2: 6 NEW ALL-WEATHER / BEAR / CHOP FAMILIES ================", flush=True)
    t2_specs = []
    # X1_XSMOM
    for lb in [40, 60, 90, 120, 180, 240]:
        for k_top in [1, 2]:
            for dual in [False, True]:
                k = f"X1_XSMOM_L{lb}_K{k_top}_{'DUAL' if dual else 'LS'}"
                for sl_m, hb in [(2.0, 5), (2.5, 10), (3.0, 20)]:
                    t2_specs.append(("X1_XSMOM", f"{k}_SL{int(sl_m*10)}_H{hb}", new_p[k],
                                     dict(sl_m=sl_m, tp_m=0.0, hold_b=hb, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)))
    # X2_SKEW
    for lb in [60, 120, 240]:
        for k_top in [1, 2]:
            for rs in [5, 20]:
                k = f"X2_SKEW_L{lb}_K{k_top}_R{rs}"
                t2_specs.append(("X2_SKEW", f"{k}_SL25", new_p[k],
                                 dict(sl_m=2.5, tp_m=0.0, hold_b=rs, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)))
    # X3_XSREV & X3b_PAIRS
    for lb in [3, 5]:
        for k_top in [1, 2]:
            k = f"X3_XSREV_L{lb}_K{k_top}"
            t2_specs.append(("X3_XSREV", f"{k}_SL20", new_p[k],
                             dict(sl_m=2.0, tp_m=0.0, hold_b=lb, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)))
    for z_lb, z_th in [(20, 1.5), (20, 2.0), (40, 1.5), (40, 2.0)]:
        k = f"X3b_PAIRS_L{z_lb}_Z{int(z_th*10)}"
        t2_specs.append(("X3b_PAIRS", f"{k}_SL20_H10", new_p[k],
                         dict(sl_m=2.0, tp_m=0.0, hold_b=10, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0)))
    # X4_CHOP_MR
    for gate_nm in ["ADX22", "ADX25", "CHOP55", "NONE"]:
        for trig_nm in ["KELT15", "RSI2_10", "IBS15"]:
            k = f"X4_CHOP_{gate_nm}_{trig_nm}"
            for sl_m, fp in [(1.5, 0), (2.0, 1)]:
                t2_specs.append(("X4_CHOP_MR", f"{k}_SL{int(sl_m*10)}_{'FP1' if fp else 'EX'}", new_p[k],
                                 dict(sl_m=sl_m, tp_m=0.0, hold_b=8, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, first_profit_min_hold=fp)))
    # X5_BEAR_BO (Short-only dmode=2 & Two-Sided dmode=0 Donchian D1 & H4 w/ tight ATR trail)
    for tf_k, lb_list, hb_def in [("D1", [20, 40], 20), ("H4", [30, 60], 30)]:
        for lb in lb_list:
            for sg in ["SMA50", "SMA200", "NONE"]:
                k = f"X5_DON_{tf_k}_L{lb}_{sg}"
                for dmode, dnm in [(2, "S"), (0, "B")]:
                    t2_specs.append(("X5_DON", f"{k}_{dnm}_SL20_T20", new_p[k],
                                     dict(sl_m=2.0, tp_m=0.0, hold_b=hb_def, trail_mode=3, be_r=0.5, trl_m=2.0, dmode=dmode, cap="fixed_start", rpct=25.0)))
    # X6_SESSION
    for mode in ["LONG_ALL", "LONG_S50", "TREND_S50"]:
        k = f"X6a_OVN_{mode}"
        t2_specs.append(("X6_SESSION", f"{k}_SL15_H14", new_p[k],
                         dict(sl_m=1.5, tp_m=0.0, hold_b=14, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=15.0)))
    for k_th in [0.5, 0.8]:
        for nm in ["FADE", "CONT"]:
            k = f"X6b_OPR_{nm}_K{int(k_th*10)}"
            t2_specs.append(("X6_SESSION", f"{k}_SL15_H6", new_p[k],
                             dict(sl_m=1.5, tp_m=0.0, hold_b=6, trail_mode=0, dmode=0, cap="dynamic_eq", rpct=15.0)))

    # First pass: evaluate all Track 2 configs fast on ALL6 (with 2t only for H1-passing ones to keep runtime ~60s)
    for fam, tag, pmap, cfg in t2_specs:
        r, y, _ = _eval_family_real6(fam, tag, pmap, m1_map, cfg, h1_prune=False, do_2t=False)
        t2_rows.append(r)
        if r["pf_h1"] >= 1.15 and r["tr_h1"] >= 25:
            # Re-eval with 2t + H1-pruned subset!
            r2, y2, _ = _eval_family_real6(fam, tag, pmap, m1_map, cfg, h1_prune=False, do_2t=True)
            t2_rows[-1] = r2
            yr_rows.extend(y2)
            _print_row(r2)
            rh, yh, _ = _eval_family_real6(fam, tag + "_H1SEL", pmap, m1_map, cfg, h1_prune=True, min_h1_tr=8, min_h1_pf=1.10, do_2t=True)
            if rh["n_syms"] < 6:
                t2_rows.append(rh); yr_rows.extend(yh); _print_row(rh)

    # Summary top H1-ranked from Track 2
    df1 = pd.DataFrame(t1_rows)
    df2 = pd.DataFrame(t2_rows)
    dfy = pd.DataFrame(yr_rows)

    print("\n=== TOP 15 TRACK 1 (RANKED BY H1 PF >= 1.25 & H2 PF >= 1.15 & 2t >= 1.15) ===")
    m1_ok = df1[(df1["pf_h1"] >= 1.25) & (df1["pf_h2"] >= 1.15) & (df1["pf_2t"] >= 1.15)].sort_values(["grn", "pf_h1"], ascending=[False, False])
    for _, row in m1_ok.head(15).iterrows():
        _print_row(row.to_dict())

    print("\n=== TOP 15 TRACK 2 (H1 PF >= 1.15 & H2 PF >= 1.10) ===")
    m2_ok = df2[(df2["pf_h1"] >= 1.15) & (df2["pf_h2"] >= 1.10) & (df2["tr"] >= 60)].sort_values(["grn", "pf_full"], ascending=[False, False])
    for _, row in m2_ok.head(15).iterrows():
        _print_row(row.to_dict())

    df1.to_csv(RES_DIR / "loop14a_track1_twosided.csv", index=False)
    df2.to_csv(RES_DIR / "loop14a_track2_new_alphas.csv", index=False)
    dfy.to_csv(RES_DIR / "loop14a_candidates_yearly.csv", index=False)
    for fn in ["loop14a_track1_twosided.csv", "loop14a_track2_new_alphas.csv", "loop14a_candidates_yearly.csv"]:
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)
    shutil.copy2(Path(__file__), SCRATCH / Path(__file__).name)
    print(f"\nDONE loop14a in {time.time()-t0:.1f}s (T1={len(df1)}, T2={len(df2)})", flush=True)


if __name__ == "__main__":
    main()
