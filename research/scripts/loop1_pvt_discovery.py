#!/usr/bin/env python3
"""Loop 1: First-principles Price x Volume x Time primitive discovery across 8 commodities (M5, M15, H1, H4, D1)."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt

BASE_DIR = rt.BASE_DIR
OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD


def load_daily_levels(symbol: str) -> pd.DataFrame:
    """Build strictly prior-day PDH, PDL, prev_d1_atr, and prior-day VPOC (from H1 bars)."""
    d1 = pd.read_csv(BASE_DIR / symbol / "D1.csv", usecols=["time", "high", "low", "close"])
    if symbol == "CLE":
        d1 = d1[d1["time"] >= "2020-05-01"].reset_index(drop=True)
    d1["date"] = d1["time"].str.slice(0, 10)
    h = d1["high"].to_numpy(np.float64)
    l = d1["low"].to_numpy(np.float64)
    c = d1["close"].to_numpy(np.float64)
    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    d1["prev_d1_atr"] = pd.Series(tr).rolling(14, min_periods=14).mean().shift(1)
    d1["pdh"] = d1["high"].shift(1)
    d1["pdl"] = d1["low"].shift(1)

    # Prior-week high/low strictly from prior ISO week
    dts = pd.to_datetime(d1["date"])
    yw = (dts.dt.isocalendar().year.astype(int) * 100 + dts.dt.isocalendar().week.astype(int)).to_numpy()
    d1["yw"] = yw
    wk = d1.groupby("yw", as_index=False).agg(wh=("high", "max"), wl=("low", "min")).sort_values("yw")
    wk["pwh"] = wk["wh"].shift(1)
    wk["pwl"] = wk["wl"].shift(1)
    d1 = d1.merge(wk[["yw", "pwh", "pwl"]], on="yw", how="left")

    # Compute each day's VPOC and VAH/VAL (70% value area) from H1 bars in 0.15*prev_d1_atr bins, then shift(1)
    h1 = pd.read_csv(BASE_DIR / symbol / "H1.csv", usecols=["time", "high", "low", "close", "real_volume"])
    if symbol == "CLE":
        h1 = h1[h1["time"] >= "2020-05-01"].reset_index(drop=True)
    h1["date"] = h1["time"].str.slice(0, 10)
    h1 = h1.merge(d1[["date", "prev_d1_atr"]], on="date", how="left")
    tp = ((h1["high"] + h1["low"] + h1["close"]) / 3.0).to_numpy(np.float64)
    vol = np.maximum(h1["real_volume"].to_numpy(np.float64), 0.0)
    patr = h1["prev_d1_atr"].to_numpy(np.float64)
    dates_h1 = h1["date"].to_numpy()

    chg = np.flatnonzero(dates_h1[1:] != dates_h1[:-1]) + 1
    starts = np.concatenate(([0], chg))
    ends = np.concatenate((chg, [len(tp)]))
    vpoc_map = {}
    vah_map = {}
    val_map = {}
    for s, e in zip(starts, ends):
        dt = dates_h1[s]
        a = patr[s]
        if not np.isfinite(a) or a <= 0:
            continue
        vs = vol[s:e]
        tot_v = float(vs.sum())
        if tot_v <= 0:
            continue
        tps = tp[s:e]
        bsize = max(0.15 * a, 1e-6)
        pmin = float(tps.min())
        bins = np.floor((tps - pmin) / bsize).astype(np.int64)
        max_b = int(bins.max())
        if max_b > 2000:
            continue
        hist = np.bincount(bins, weights=vs, minlength=max_b + 1)
        poc_i = int(np.argmax(hist))
        # Expand value area around POC until >= 70% volume
        lo_i = hi_i = poc_i
        cum = hist[poc_i]
        target = 0.70 * tot_v
        while cum < target and (lo_i > 0 or hi_i < max_b):
            lv = hist[lo_i - 1] if lo_i > 0 else -1.0
            hv = hist[hi_i + 1] if hi_i < max_b else -1.0
            if hv >= lv:
                hi_i += 1
                cum += hv
            else:
                lo_i -= 1
                cum += lv
        vpoc_map[dt] = pmin + (poc_i + 0.5) * bsize
        val_map[dt] = pmin + lo_i * bsize
        vah_map[dt] = pmin + (hi_i + 1) * bsize

    d1["vpoc_raw"] = d1["date"].map(vpoc_map)
    d1["vah_raw"] = d1["date"].map(vah_map)
    d1["val_raw"] = d1["date"].map(val_map)
    d1["prev_vpoc"] = d1["vpoc_raw"].shift(1)
    d1["prev_vah"] = d1["vah_raw"].shift(1)
    d1["prev_val"] = d1["val_raw"].shift(1)
    return d1[["date", "pdh", "pdl", "pwh", "pwl", "prev_d1_atr", "prev_vpoc", "prev_vah", "prev_val"]]


def load_tf(symbol: str, tf: str, dmap: pd.DataFrame) -> dict:
    df = pd.read_csv(BASE_DIR / symbol / f"{tf}.csv",
                     usecols=["time", "open", "high", "low", "close", "real_volume"])
    if symbol == "CLE":
        df = df[df["time"] >= "2020-05-01"].reset_index(drop=True)
    df["date"] = df["time"].str.slice(0, 10)
    df["hhmm"] = (df["time"].str.slice(11, 13).astype(np.int32) * 100 +
                  df["time"].str.slice(14, 16).astype(np.int32))
    df = df.merge(dmap, on="date", how="left")
    split_ts = "2023-07-01" if symbol == "CLE" else "2022-01-01"

    o = df["open"].to_numpy(np.float64)
    h = df["high"].to_numpy(np.float64)
    l = df["low"].to_numpy(np.float64)
    c = df["close"].to_numpy(np.float64)
    v = np.maximum(df["real_volume"].to_numpy(np.float64), 0.0)
    hhmm = df["hhmm"].to_numpy(np.int32)
    dates = df["date"].to_numpy()
    times = df["time"].to_numpy(str)
    n = len(c)

    pc = np.empty_like(c)
    pc[0] = c[0]
    pc[1:] = c[:-1]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    atr14 = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
    med_v20 = pd.Series(v).shift(1).rolling(20, min_periods=20).median().to_numpy()
    vol_ratio = np.where((med_v20 > 0) & np.isfinite(med_v20), v / np.where(med_v20 > 0, med_v20, 1.0), np.nan)

    rng = h - l
    clv = np.where(rng > 1e-12, ((c - l) - (h - c)) / np.where(rng > 1e-12, rng, 1.0), 0.0)
    body_ratio = np.where(rng > 1e-12, np.abs(c - o) / np.where(rng > 1e-12, rng, 1.0), 0.0)

    # Kaufman Efficiency Ratio ER(20)
    cs = pd.Series(c)
    net_chg20 = (cs - cs.shift(20)).abs()
    sum_abs20 = cs.diff().abs().rolling(20, min_periods=20).sum()
    er20 = (net_chg20 / sum_abs20.replace(0.0, np.nan)).to_numpy()

    # Prior 20-bar high/low
    hi20 = pd.Series(h).shift(1).rolling(20, min_periods=20).max().to_numpy()
    lo20 = pd.Series(l).shift(1).rolling(20, min_periods=20).min().to_numpy()

    # Prior 3-bar direction
    ret3 = np.full(n, np.nan)
    ret3[3:] = c[3:] - c[:-3]

    # Overnight High/Low (00:00..12:59 UTC) strictly for intraday M5/M15
    onh = np.full(n, np.nan)
    onl = np.full(n, np.nan)
    if tf in ("M5", "M15"):
        chg = np.flatnonzero(dates[1:] != dates[:-1]) + 1
        starts = np.concatenate(([0], chg))
        ends = np.concatenate((chg, [n]))
        for s, e in zip(starts, ends):
            om = hhmm[s:e] < 1300
            if om.sum() >= 2:
                idx = np.flatnonzero(om) + s
                onh[s:e] = float(np.max(h[idx]))
                onl[s:e] = float(np.min(l[idx]))

    # Forward returns strictly causal (entry = open[i+1], exit = close[i+k])
    flat_hh = 1815 if symbol in ("ZSE", "ZCE") else 1830
    fwd_atr = {}
    fwd_usd = {}
    dpp = SPECS[symbol][0]
    for k in (1, 3, 5):
        fa = np.full(n, np.nan)
        fu = np.full(n, np.nan)
        valid = np.isfinite(atr14[:n - k]) & (atr14[:n - k] > 0)
        if tf in ("M5", "M15"):
            same_day = (dates[:n - k] == dates[k:]) & (hhmm[k:] <= flat_hh)
            valid &= same_day
        diff = c[k:] - o[1:n - k + 1]
        fa[:n - k] = np.where(valid, diff / np.where(valid, atr14[:n - k], 1.0), np.nan)
        fu[:n - k] = np.where(valid, diff * dpp, np.nan)
        fwd_atr[k] = fa
        fwd_usd[k] = fu

    return {
        "symbol": symbol, "tf": tf, "n": n, "times": times, "dates": dates, "hhmm": hhmm,
        "o": o, "h": h, "l": l, "c": c, "v": v, "atr": atr14, "vol_ratio": vol_ratio,
        "clv": clv, "body_ratio": body_ratio, "er20": er20, "hi20": hi20, "lo20": lo20,
        "ret3": ret3, "onh": onh, "onl": onl,
        "pdh": df["pdh"].to_numpy(np.float64), "pdl": df["pdl"].to_numpy(np.float64),
        "pwh": df["pwh"].to_numpy(np.float64), "pwl": df["pwl"].to_numpy(np.float64),
        "prev_d1_atr": df["prev_d1_atr"].to_numpy(np.float64),
        "prev_vpoc": df["prev_vpoc"].to_numpy(np.float64),
        "h1_mask": (times < split_ts),
        "fwd_atr": fwd_atr, "fwd_usd": fwd_usd,
    }


def eval_feature(d: dict, sig_dir: np.ndarray, fname: str, tf_scope_mask: np.ndarray, rows: list):
    """Evaluate directional signal sig_dir in {-1, 0, +1} across k in {1,3,5}, split H1/H2."""
    sym, tf = d["symbol"], d["tf"]
    sp_usd = SPECS[sym][2]
    cost_mkt = sp_usd + RT_FEE_USD
    cost_lmt = RT_FEE_USD
    h1m = d["h1_mask"]
    m = tf_scope_mask & (sig_dir != 0)
    for k in (1, 3, 5):
        fa = d["fwd_atr"][k]
        fu = d["fwd_usd"][k]
        ok = m & np.isfinite(fa) & np.isfinite(fu)
        if ok.sum() == 0:
            continue
        sgn = sig_dir[ok].astype(np.float64)
        ra = sgn * fa[ok]
        ru = sgn * fu[ok]
        is_h1 = h1m[ok]
        rows.append({
            "tf": tf, "feature": fname, "k": k, "symbol": sym,
            "n_all": int(ok.sum()), "n_h1": int(is_h1.sum()), "n_h2": int((~is_h1).sum()),
            "hit_sum": int(np.sum(ra > 0)),
            "ra_sum": float(np.sum(ra)), "ra_h1_sum": float(np.sum(ra[is_h1])), "ra_h2_sum": float(np.sum(ra[~is_h1])),
            "ru_sum": float(np.sum(ru)), "ru_h1_sum": float(np.sum(ru[is_h1])), "ru_h2_sum": float(np.sum(ru[~is_h1])),
            "cost_mkt_sum": float(ok.sum() * cost_mkt), "cost_lmt_sum": float(ok.sum() * cost_lmt),
        })


def main():
    t0 = time.time()
    dmaps = {sym: load_daily_levels(sym) for sym in SYMBOLS}
    print(f"Built daily PDH/PDL/PWH/PWL/VPOC maps in {time.time()-t0:.1f}s", flush=True)

    rows = []
    tfs = ["M5", "M15", "H1", "H4", "D1"]
    pair_cache = {}

    for tf in tfs:
        t_tf = time.time()
        for sym in SYMBOLS:
            d = load_tf(sym, tf, dmaps[sym])
            h, l, c, o, atr, vr, clv, br, er = d["h"], d["l"], d["c"], d["o"], d["atr"], d["vol_ratio"], d["clv"], d["body_ratio"], d["er20"]
            if tf in ("M5", "M15"):
                scope = (d["hhmm"] >= 1300) & (d["hhmm"] < 1700)
            else:
                scope = np.ones(d["n"], dtype=bool)
            scope[:205] = False

            # 1) Liquidity sweeps of PDH/PDL, ONH/ONL, PWH/PWL
            def sweep_sig(hi_lv, lo_lv, min_vr=0.0):
                up_trap = np.isfinite(hi_lv) & (h > hi_lv) & (c < hi_lv)
                dn_trap = np.isfinite(lo_lv) & (l < lo_lv) & (c > lo_lv)
                s = np.where(dn_trap & ~up_trap, 1, np.where(up_trap & ~dn_trap, -1, 0)).astype(np.int8)
                if min_vr > 0:
                    s = np.where(np.isfinite(vr) & (vr >= min_vr), s, 0).astype(np.int8)
                return s

            if tf in ("M5", "M15"):
                eval_feature(d, sweep_sig(d["onh"], d["onl"]), "SWEEP_ONHL", scope, rows)
                eval_feature(d, sweep_sig(d["onh"], d["onl"], 1.5), "SWEEP_ONHL_VR1.5", scope, rows)
            if tf in ("M5", "M15", "H1", "H4"):
                eval_feature(d, sweep_sig(d["pdh"], d["pdl"]), "SWEEP_PDHL", scope, rows)
                eval_feature(d, sweep_sig(d["pdh"], d["pdl"], 1.5), "SWEEP_PDHL_VR1.5", scope, rows)
            if tf in ("H1", "H4", "D1"):
                eval_feature(d, sweep_sig(d["pwh"], d["pwl"]), "SWEEP_PWHL", scope, rows)
                eval_feature(d, sweep_sig(d["pwh"], d["pwl"], 1.5), "SWEEP_PWHL_VR1.5", scope, rows)

            # 2) Wyckoff Effort-vs-Result (Absorption / Stopping Volume)
            ret3 = d["ret3"]
            abs_bull = np.isfinite(vr) & (vr >= 2.0) & (br <= 0.35) & (clv >= 0.3) & (ret3 < 0)
            abs_bear = np.isfinite(vr) & (vr >= 2.0) & (br <= 0.35) & (clv <= -0.3) & (ret3 > 0)
            s_abs = np.where(abs_bull, 1, np.where(abs_bear, -1, 0)).astype(np.int8)
            eval_feature(d, s_abs, "WYCKOFF_ABSORB_REV", scope, rows)

            # 3) Volume Climax Blow-Off (test continuation sign; negative fwd = reversal!)
            rng = h - l
            clim_up = np.isfinite(vr) & (vr >= 2.5) & np.isfinite(atr) & (rng >= 1.8 * atr) & (clv >= 0.5)
            clim_dn = np.isfinite(vr) & (vr >= 2.5) & np.isfinite(atr) & (rng >= 1.8 * atr) & (clv <= -0.5)
            s_clim = np.where(clim_up, 1, np.where(clim_dn, -1, 0)).astype(np.int8)
            eval_feature(d, s_clim, "VOL_CLIMAX_CONT", scope, rows)
            eval_feature(d, (-s_clim).astype(np.int8), "VOL_CLIMAX_FADE", scope, rows)

            # 4) Volume-Confirmed Breakout vs Low-Volume Breakout (20-bar channel)
            bo_up = np.isfinite(d["hi20"]) & (c > d["hi20"])
            bo_dn = np.isfinite(d["lo20"]) & (c < d["lo20"])
            bo_raw = np.where(bo_up, 1, np.where(bo_dn, -1, 0)).astype(np.int8)
            eval_feature(d, np.where(np.isfinite(vr) & (vr >= 1.5), bo_raw, 0).astype(np.int8), "BO20_HIGHVOL_CONT", scope, rows)
            eval_feature(d, np.where(np.isfinite(vr) & (vr <= 0.8), bo_raw, 0).astype(np.int8), "BO20_LOWVOL_CONT", scope, rows)
            eval_feature(d, np.where(np.isfinite(vr) & (vr <= 0.8), -bo_raw, 0).astype(np.int8), "BO20_LOWVOL_FADE", scope, rows)

            # 5) VPOC Magnetism (revert toward prior-day VPOC when stretched >= 1.0 * prev_d1_atr)
            vpoc, pda = d["prev_vpoc"], d["prev_d1_atr"]
            if tf in ("M5", "M15", "H1", "H4"):
                dist = c - vpoc
                ok_v = np.isfinite(vpoc) & np.isfinite(pda) & (pda > 0)
                s_vpoc = np.where(ok_v & (dist <= -1.0 * pda), 1, np.where(ok_v & (dist >= 1.0 * pda), -1, 0)).astype(np.int8)
                eval_feature(d, s_vpoc, "VPOC_MAGNET_1ATR", scope, rows)

            # 6) Regime-conditioned breakout (ER20 trending vs choppy)
            eval_feature(d, np.where(np.isfinite(er) & (er >= 0.30), bo_raw, 0).astype(np.int8), "BO20_TREND_ER30_CONT", scope, rows)
            eval_feature(d, np.where(np.isfinite(er) & (er <= 0.15), -bo_raw, 0).astype(np.int8), "BO20_CHOP_ER15_FADE", scope, rows)

            # Cache normalized 1-bar & 5-bar returns for cross-asset lead-lag
            if tf in ("M5", "M15", "H1", "D1") and sym in ("GCE", "SIE", "PLE", "CLE", "NGE", "ZSE", "ZCE"):
                ret1 = np.full(d["n"], np.nan)
                ret1[1:] = (c[1:] - c[:-1]) / np.where(atr[1:] > 0, atr[1:], np.nan)
                ret5 = np.full(d["n"], np.nan)
                ret5[5:] = (c[5:] - c[:-5]) / np.where(atr[5:] > 0, atr[5:], np.nan)
                pair_cache[(tf, sym)] = pd.DataFrame({
                    "time": d["times"], "r1": ret1, "r5": ret5, "scope": scope,
                    "h1": d["h1_mask"], "fa1": d["fwd_atr"][1], "fa3": d["fwd_atr"][3], "fa5": d["fwd_atr"][5],
                    "fu1": d["fwd_usd"][1], "fu3": d["fwd_usd"][3], "fu5": d["fwd_usd"][5],
                })
        print(f"Loop 1 TF {tf} done in {time.time()-t_tf:.1f}s", flush=True)

    # 7) Cross-Asset Lead-Lag & Spread Divergence
    pairs = [("GCE", "SIE"), ("GCE", "PLE"), ("ZSE", "ZCE"), ("CLE", "NGE")]
    for tf in ("M5", "M15", "H1", "D1"):
        for lead, foll in pairs:
            df_l = pair_cache[(tf, lead)][["time", "r1", "r5"]].rename(columns={"r1": "r1_l", "r5": "r5_l"})
            df_f = pair_cache[(tf, foll)].rename(columns={"r1": "r1_f", "r5": "r5_f"})
            m = df_f.merge(df_l, on="time", how="inner")
            sp_usd = SPECS[foll][2]
            # Leader shock -> Follower catch-up (same direction as leader)
            s_lead = np.where(m["r1_l"].abs() >= 1.5, np.sign(m["r1_l"]), 0).astype(np.int8)
            # Spread z-score divergence -> Follower mean-reversion toward leader
            spr = m["r5_l"] - m["r5_f"]
            mu = spr.rolling(100, min_periods=50).mean().shift(1)
            sd = spr.rolling(100, min_periods=50).std().shift(1)
            z = ((spr - mu) / sd.replace(0.0, np.nan)).to_numpy()
            s_spr = np.where(np.isfinite(z) & (z >= 2.0), 1, np.where(np.isfinite(z) & (z <= -2.0), -1, 0)).astype(np.int8)
            for fname, sarr in [(f"LEAD_{lead}->{foll}_CATCHUP", s_lead), (f"DIV5_{lead}-{foll}_REVERT", s_spr)]:
                for k in (1, 3, 5):
                    fa = m[f"fa{k}"].to_numpy()
                    fu = m[f"fu{k}"].to_numpy()
                    ok = m["scope"].to_numpy() & (sarr != 0) & np.isfinite(fa) & np.isfinite(fu)
                    if ok.sum() == 0:
                        continue
                    ra = sarr[ok] * fa[ok]
                    ru = sarr[ok] * fu[ok]
                    is_h1 = m["h1"].to_numpy()[ok]
                    rows.append({
                        "tf": tf, "feature": fname, "k": k, "symbol": foll,
                        "n_all": int(ok.sum()), "n_h1": int(is_h1.sum()), "n_h2": int((~is_h1).sum()),
                        "hit_sum": int(np.sum(ra > 0)),
                        "ra_sum": float(np.sum(ra)), "ra_h1_sum": float(np.sum(ra[is_h1])), "ra_h2_sum": float(np.sum(ra[~is_h1])),
                        "ru_sum": float(np.sum(ru)), "ru_h1_sum": float(np.sum(ru[is_h1])), "ru_h2_sum": float(np.sum(ru[~is_h1])),
                        "cost_mkt_sum": float(ok.sum() * (sp_usd + RT_FEE_USD)), "cost_lmt_sum": float(ok.sum() * RT_FEE_USD),
                    })

    df = pd.DataFrame(rows)
    agg = df.groupby(["tf", "feature", "k"], as_index=False).sum(numeric_only=True)
    agg["hit_pct"] = (100.0 * agg["hit_sum"] / agg["n_all"]).round(2)
    agg["ev_atr"] = (agg["ra_sum"] / agg["n_all"]).round(4)
    agg["ev_atr_h1"] = (agg["ra_h1_sum"] / np.maximum(agg["n_h1"], 1)).round(4)
    agg["ev_atr_h2"] = (agg["ra_h2_sum"] / np.maximum(agg["n_h2"], 1)).round(4)
    agg["ev_usd"] = (agg["ru_sum"] / agg["n_all"]).round(2)
    agg["net_mkt_usd"] = ((agg["ru_sum"] - agg["cost_mkt_sum"]) / agg["n_all"]).round(2)
    agg["net_lmt_usd"] = ((agg["ru_sum"] - agg["cost_lmt_sum"]) / agg["n_all"]).round(2)
    agg["both_h_pos_raw"] = (agg["ev_atr_h1"] > 0) & (agg["ev_atr_h2"] > 0)
    agg.to_csv(OUT_DIR / "loop1_pvt_features.csv", index=False)

    print(f"\n=== LOOP 1 COMPLETE: {len(agg)} feature-TF-horizon rows in {time.time()-t0:.1f}s ===")
    cols = ["tf", "feature", "k", "n_all", "hit_pct", "ev_atr", "ev_atr_h1", "ev_atr_h2", "ev_usd", "net_mkt_usd", "net_lmt_usd"]

    print("\n--- TOP 25 PRIMITIVES (positive raw expectancy in BOTH H1 & H2, ranked by net_lmt_usd > 0 then ev_atr) ---")
    b = agg[agg["both_h_pos_raw"] & (agg["n_all"] >= 100)].sort_values(["net_mkt_usd", "ev_atr"], ascending=False)
    print(f"Count with BOTH H1&H2 positive & n>=100: {len(b)} | net_mkt>0: {int((b['net_mkt_usd']>0).sum())} | net_lmt>0: {int((b['net_lmt_usd']>0).sum())}")
    print(b.head(25)[cols].to_string(index=False))

    print("\n--- BEST ON M5 / M15 (BOTH H1&H2 positive raw, ranked by ev_atr) ---")
    mi = agg[agg["tf"].isin(["M5", "M15"]) & agg["both_h_pos_raw"] & (agg["n_all"] >= 200)].sort_values("ev_atr", ascending=False).head(15)
    print(mi[cols].to_string(index=False))

    print("\n--- BEST ON H4 / D1 (BOTH H1&H2 positive raw, ranked by ev_atr) ---")
    hd = agg[agg["tf"].isin(["H4", "D1"]) & agg["both_h_pos_raw"] & (agg["n_all"] >= 80)].sort_values("ev_atr", ascending=False).head(15)
    print(hd[cols].to_string(index=False))


if __name__ == "__main__":
    main()
