#!/usr/bin/env python3
"""Phase 6 Loop 6A: Pure causal S/R (touches -> breaks -> retests -> fake-breaks),
Pivot Trendlines, and Rolling OLS Envelope forward-return statistical discovery on H4."""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import sr_tl_lib as st

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
FOCUS4 = ["GCE", "SIE", "CLE", "CPE"]
SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD


def eval_signals(frames: dict, feat_name: str, sig_fn, horizons=(1, 3, 6), scopes=("ALL8", "FOCUS4")) -> list:
    out = []
    for k in horizons:
        by_sym = {}
        for sym in SYMBOLS:
            df = frames[sym]
            o = df["o"].to_numpy()
            h1m = df["h1_mask"].to_numpy()
            yrs_str = df["time_str"].str[:4].to_numpy()
            n = len(o)
            sig = sig_fn(df)
            dpp, _, sp_usd, _ = SPECS[sym]
            base_cost = sp_usd + RT_FEE_USD
            span_yrs = max(1.0, (df["open_time"].iloc[-1] - df["open_time"].iloc[205]).days / 365.25)

            # Strictly tradable forward return: enter o[i+1], exit o[i+1+k]
            valid = np.zeros(n, dtype=bool)
            valid[205 : n - 1 - k] = True
            idx = np.flatnonzero(valid & (sig != 0))
            if len(idx) == 0:
                by_sym[sym] = (np.array([]), np.array([]), np.array([], dtype=bool), np.array([]), span_yrs)
                continue
            d_arr = sig[idx].astype(np.float64)
            net_arr = d_arr * (o[idx + 1 + k] - o[idx + 1]) * dpp - base_cost
            hit_arr = (d_arr * (o[idx + 1 + k] - o[idx + 1]) > 0.0)
            h1_arr = h1m[idx + 1]
            yr_arr = yrs_str[idx + 1]
            by_sym[sym] = (net_arr, hit_arr, h1_arr, yr_arr, span_yrs)

        for scope in scopes:
            syms = SYMBOLS if scope == "ALL8" else FOCUS4
            nets = np.concatenate([by_sym[s][0] for s in syms]) if syms else np.array([])
            if len(nets) == 0:
                continue
            hits = np.concatenate([by_sym[s][1] for s in syms])
            h1s = np.concatenate([by_sym[s][2] for s in syms])
            yrs = np.concatenate([by_sym[s][3] for s in syms])
            tr_yr = sum(len(by_sym[s][0]) / by_sym[s][4] for s in syms)

            n1 = nets[h1s]
            n2 = nets[~h1s]
            n225 = nets[(~h1s) & (yrs < "2026")]
            m_all = float(np.mean(nets))
            m_h1 = float(np.mean(n1)) if len(n1) > 0 else np.nan
            m_h2 = float(np.mean(n2)) if len(n2) > 0 else np.nan
            m_225 = float(np.mean(n225)) if len(n225) > 0 else np.nan
            all_pos = int(np.isfinite(m_h1) and np.isfinite(m_h2) and np.isfinite(m_225) and m_h1 > 0 and m_h2 > 0 and m_225 > 0)
            both_pos = int(np.isfinite(m_h1) and np.isfinite(m_h2) and m_h1 > 0 and m_h2 > 0)
            out.append({
                "feature": feat_name, "scope": scope, "k": k,
                "n": int(len(nets)), "tr_yr": round(tr_yr, 1),
                "hit_pct": round(100.0 * float(np.mean(hits)), 2),
                "mean_usd": round(m_all, 1),
                "h1_usd": round(m_h1, 1) if np.isfinite(m_h1) else 0.0,
                "h2_usd": round(m_h2, 1) if np.isfinite(m_h2) else 0.0,
                "o225_usd": round(m_225, 1) if np.isfinite(m_225) else 0.0,
                "both_pos": both_pos, "all3_pos": all_pos,
            })
    return out


def _trend_filter(df: pd.DataFrame, sig: np.ndarray) -> np.ndarray:
    c = df["c"].to_numpy()
    s200 = df["sma200"].to_numpy()
    ok = np.isfinite(s200)
    out = np.zeros_like(sig)
    out[ok & (sig == 1) & (c > s200)] = 1
    out[ok & (sig == -1) & (c < s200)] = -1
    return out


def main():
    t0 = time.time()
    frames = {}
    for sym in SYMBOLS:
        dmap = l1.load_daily_levels(sym)
        base = l5.build_tf_frame(sym, "H4", dmap)
        frames[sym] = st.add_causal_trendlines(st.add_causal_sr_zones(base))
    print(f"Built causal H4 S/R + TL frames for 8 symbols in {time.time() - t0:.1f}s")

    # Feature bank (signal values in {-1, 0, +1})
    feats = [
        # 1) S/R Touch & Bounce (touch-count progression!)
        ("SR_TCH_ALL",      lambda d: d["sr_touch"].to_numpy()),
        ("SR_TCH_CNT1",     lambda d: np.where(d["sr_touch_cnt"].to_numpy() == 1, d["sr_touch"].to_numpy(), 0)),
        ("SR_TCH_CNT2P",    lambda d: np.where(d["sr_touch_cnt"].to_numpy() >= 2, d["sr_touch"].to_numpy(), 0)),
        ("SR_TCH_CNT3P",    lambda d: np.where(d["sr_touch_cnt"].to_numpy() >= 3, d["sr_touch"].to_numpy(), 0)),
        ("SR_TCH_SMA200",   lambda d: _trend_filter(d, d["sr_touch"].to_numpy())),
        ("SR_TCH_CHOP",     lambda d: np.where(np.isfinite(d["er20"].to_numpy()) & (d["er20"].to_numpy() < 0.22), d["sr_touch"].to_numpy(), 0)),
        ("SR_TCH_LONG",     lambda d: np.where(d["sr_touch"].to_numpy() == 1, 1, 0)),
        ("SR_TCH_SHORT",    lambda d: np.where(d["sr_touch"].to_numpy() == -1, -1, 0)),
        # 2) S/R Break (touches -> breaks!)
        ("SR_BRK_ALL",      lambda d: d["sr_break"].to_numpy()),
        ("SR_BRK_CNT1",     lambda d: np.where(d["sr_break_cnt"].to_numpy() == 1, d["sr_break"].to_numpy(), 0)),
        ("SR_BRK_CNT2P",    lambda d: np.where(d["sr_break_cnt"].to_numpy() >= 2, d["sr_break"].to_numpy(), 0)),
        ("SR_BRK_CNT3P",    lambda d: np.where(d["sr_break_cnt"].to_numpy() >= 3, d["sr_break"].to_numpy(), 0)),
        ("SR_BRK_HV13",     lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() >= 1.3), d["sr_break"].to_numpy(), 0)),
        ("SR_BRK_LV085_FD", lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() <= 0.85), -d["sr_break"].to_numpy(), 0)),
        ("SR_BRK_ER25",     lambda d: np.where(np.isfinite(d["er20"].to_numpy()) & (d["er20"].to_numpy() >= 0.25), d["sr_break"].to_numpy(), 0)),
        ("SR_BRK_SMA200",   lambda d: _trend_filter(d, d["sr_break"].to_numpy())),
        # 3) S/R Fake Break & Role-Flip Retest
        ("SR_FAKE_ALL",     lambda d: d["sr_fake"].to_numpy()),
        ("SR_FAKE_VR13",    lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() >= 1.3), d["sr_fake"].to_numpy(), 0)),
        ("SR_FAKE_CNT2P",   lambda d: np.where(d["sr_fake_cnt"].to_numpy() >= 2, d["sr_fake"].to_numpy(), 0)),
        ("SR_RETEST_ALL",   lambda d: d["sr_retest"].to_numpy()),
        ("SR_RETEST_SMA",   lambda d: _trend_filter(d, d["sr_retest"].to_numpy())),
        # 4) Pivot Trendline Touch & Bounce
        ("TL_TCH_ALL",      lambda d: d["tl_touch"].to_numpy()),
        ("TL_TCH_CNT3P",    lambda d: np.where(d["tl_touch_cnt"].to_numpy() >= 3, d["tl_touch"].to_numpy(), 0)),
        ("TL_TCH_SMA200",   lambda d: _trend_filter(d, d["tl_touch"].to_numpy())),
        ("TL_TCH_LONG",     lambda d: np.where(d["tl_touch"].to_numpy() == 1, 1, 0)),
        ("TL_TCH_SHORT",    lambda d: np.where(d["tl_touch"].to_numpy() == -1, -1, 0)),
        # 5) Pivot Trendline Break, Fake-Break & Retest
        ("TL_BRK_ALL",      lambda d: d["tl_break"].to_numpy()),
        ("TL_BRK_HV13",     lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() >= 1.3), d["tl_break"].to_numpy(), 0)),
        ("TL_BRK_LV085_FD", lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() <= 0.85), -d["tl_break"].to_numpy(), 0)),
        ("TL_BRK_CNT3P",    lambda d: np.where(d["tl_break_cnt"].to_numpy() >= 3, d["tl_break"].to_numpy(), 0)),
        ("TL_BRK_SMA200",   lambda d: _trend_filter(d, d["tl_break"].to_numpy())),
        ("TL_FAKE_ALL",     lambda d: d["tl_fake"].to_numpy()),
        ("TL_RETEST_ALL",   lambda d: d["tl_retest"].to_numpy()),
        ("TL_RETEST_SMA",   lambda d: _trend_filter(d, d["tl_retest"].to_numpy())),
        # 6) Zero-Lag Rolling Regression Envelope (W=40)
        ("ENV_TCH_ALL",     lambda d: d["env_touch"].to_numpy()),
        ("ENV_TCH_SMA200",  lambda d: _trend_filter(d, d["env_touch"].to_numpy())),
        ("ENV_BRK_ALL",     lambda d: d["env_break"].to_numpy()),
        ("ENV_BRK_HV13",    lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() >= 1.3), d["env_break"].to_numpy(), 0)),
        ("ENV_BRK_LV085_FD", lambda d: np.where(np.isfinite(d["vr"].to_numpy()) & (d["vr"].to_numpy() <= 0.85), -d["env_break"].to_numpy(), 0)),
    ]

    rows = []
    for fname, fn in feats:
        rows.extend(eval_signals(frames, fname, fn))
    res = pd.DataFrame(rows)
    res.to_csv(OUT_DIR / "loop6_sr_tl_discovery.csv", index=False)

    lines = []
    lines.append(f"=== LOOP 6A: H4 CAUSAL S/R & TRENDLINE DISCOVERY ({len(res)} rows, {time.time() - t0:.1f}s) ===")
    lines.append(f"Positive in BOTH H1 & H2: {int(res.both_pos.sum())}/{len(res)} | Positive in ALL 3 (H1, H2, 2022-2025): {int(res.all3_pos.sum())}/{len(res)}")

    lines.append("\n--- ALL FEATURES AT k=3 (ALL8) ---")
    sub_a = res[(res.scope == "ALL8") & (res.k == 3)].copy()
    lines.append(sub_a[["feature", "n", "tr_yr", "hit_pct", "mean_usd", "h1_usd", "h2_usd", "o225_usd", "all3_pos"]].to_string(index=False))

    lines.append("\n--- TOP 20 ALL-3-POSITIVE (H1>0, H2>0, 2022-2025>0) RANKED BY mean_usd ---")
    top = res[res.all3_pos == 1].sort_values("mean_usd", ascending=False).head(25)
    lines.append(top.to_string(index=False))

    lines.append("\n--- TOUCH-COUNT PROGRESSION (k=1,3,6 ALL8): Does SR/TL weaken with touches? ---")
    tc = res[(res.scope == "ALL8") & (res.feature.isin([
        "SR_TCH_CNT1", "SR_TCH_CNT2P", "SR_TCH_CNT3P",
        "SR_BRK_CNT1", "SR_BRK_CNT2P", "SR_BRK_CNT3P",
        "TL_TCH_ALL", "TL_TCH_CNT3P", "TL_BRK_ALL", "TL_BRK_CNT3P",
    ]))]
    lines.append(tc.sort_values(["feature", "k"]).to_string(index=False))

    txt = "\n".join(lines)
    (OUT_DIR / "loop6_discovery_output.txt").write_text(txt)
    print(txt)


if __name__ == "__main__":
    main()
