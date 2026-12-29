#!/usr/bin/env python3
"""Phase 11 Track 1: Deep parameter/structure/filter/cap optimization of Phase-10 winners
(S1, S2, S3, N1, N3) using M1 MT5-parity engine (clean_median, max_sp=10t, $4.50 RT fee).

Strict zero look-ahead:
  - Stage 1 & Stage 2 ranked strictly on H1 (2017-2021) ALL8 PF (min tr_h1 >= 40).
  - Top 3 H1 finalists per family are evaluated on untouched H2 (2022-2026), 22-25 OOS,
    AND 10 independent Fresh-Deposit Years (2017-2026) via loop10.sim_shared_portfolio.
  - Compares directly against Phase 10 baselines.
"""
from __future__ import annotations

import itertools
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
import sr_tl_lib as st

SYMBOLS = mp.SYMBOLS
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"

CAP_SPECS = {
    "C15":   ("dynamic_eq", 15.0),
    "C25":   ("dynamic_eq", 25.0),
    "FIX25": ("fixed_start", 25.0),
    "FIX30": ("fixed_start", 30.0),
    "NC":    ("none", 15.0),
}


def _eval_fast_all8(fam: str, cid: str, preps_s: dict, exit_cfg: tuple, m1_map: dict,
                    dir_mode: int = 1, cap_name: str = "C15",
                    start_ts: int = FULL_START, end_ts: int = FULL_END) -> tuple[dict, list[dict]]:
    sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, use_sl_arr = exit_cfg
    cap_mode, risk_pct = CAP_SPECS[cap_name]
    rows = []
    for sym in SYMBOLS:
        pd_s = preps_s[sym]
        atr = pd_s["atr"]
        sl_arr = (pd_s["sl_override"] if (use_sl_arr == "RNG1") else
                  (0.5 * pd_s["sl_override"] if use_sl_arr == "RNG05" else sl_m * atr))
        tp_arr = (tp_m * atr) if tp_m > 0 else None
        r = mp.sim_mt5_parity(
            pd_s["tf_meta"], m1_map[sym], sym, pd_s["sig"], sl_arr, tp_arr,
            hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
            spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
            trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
            trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
            warmup_bars=pd_s["warm"], dir_mode=dir_mode,
            start_ts=start_ts, end_ts=end_ts,
        )
        r["span_yrs"] = pd_s["span_yrs"]
        rows.append(r)
    dep = sum(r["start_bal"] for r in rows)
    net = sum(r["net_af"] for r in rows)
    tr = sum(r["trades"] for r in rows)
    tr_h1 = sum(r["tr_h1"] for r in rows)
    pf_h1, pf_h2, pf_22_25, pf_full = l9b._exact_pf_from_rows(rows)
    h1_sel = [r["symbol"] for r in rows if r["pf_h1"] >= 1.15 and r["tr_h1"] >= 10]
    h1_score = pf_h1 if tr_h1 >= 40 else 0.0
    rec = {
        "family": fam, "config": cid, "cap": cap_name, "dir": dir_mode,
        "dep": dep, "tr": tr, "tr_h1": tr_h1,
        "wr_pct": (sum(r["wr_pct"] * r["trades"] for r in rows) / tr) if tr > 0 else 0.0,
        "pf_h1": pf_h1, "pf_h2": pf_h2, "pf_22_25": pf_22_25, "pf_full": pf_full,
        "net_h1": sum(r["net_h1"] for r in rows), "net_af": net,
        "gain_pct": 100.0 * net / dep if dep > 0 else 0.0,
        "avg_yr_pct": 100.0 * sum(r["net_af"] / max(r["span_yrs"], 0.1) for r in rows) / dep if dep > 0 else 0.0,
        "max_sym_dd_pct": max(r["eq_dd_pct"] for r in rows),
        "prof_n": sum(1 for r in rows if r["net_af"] > 0),
        "surv_n": sum(1 for r in rows if r["surv"] == 1),
        "h1_score": h1_score,
        "h1_sel_syms": ",".join(h1_sel),
    }
    return rec, rows


def _eval_full_and_fy(fam: str, cid: str, preps_s: dict, exit_cfg: tuple, m1_map: dict,
                      dir_mode: int, cap_name: str, h1_sel_syms: list[str]) -> dict:
    sl_m, tp_m, hold_b, trl_mode, be_r, trl_m, use_sl_arr = exit_cfg
    cap_mode, risk_pct = CAP_SPECS[cap_name]
    out = {"family": fam, "config": cid, "cap": cap_name, "dir": dir_mode, "h1_sel": ",".join(h1_sel_syms)}

    for sc_lbl, syms in [("all8", SYMBOLS), ("sel", h1_sel_syms)]:
        if not syms:
            continue
        dep = sum(5.0 * mp.MT5_SPECS[s][5] for s in syms)
        c_logs = []
        for s in syms:
            pd_s = preps_s[s]
            atr = pd_s["atr"]
            sl_arr = (pd_s["sl_override"] if use_sl_arr == "RNG1" else
                      (0.5 * pd_s["sl_override"] if use_sl_arr == "RNG05" else sl_m * atr))
            r = mp.sim_mt5_parity(
                pd_s["tf_meta"], m1_map[s], s, pd_s["sig"], sl_arr,
                (tp_m * atr) if tp_m > 0 else None,
                hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
                spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
                trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
                trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
                warmup_bars=pd_s["warm"], dir_mode=dir_mode,
                start_ts=FULL_START, end_ts=FULL_END, return_trades=True,
            )
            tl = r.pop("trades_log")
            for t in tl:
                t["symbol"] = s; t["margin_eff"] = r["margin_eff"]
                t["dpp_eff"] = r["dpp_eff"]; t["rt_fee"] = mp.RT_FEE_USD
            c_logs.extend(tl)
        cp = l10.sim_shared_portfolio(c_logs, m1_map, dep, 9.98)

        yr_nets, yr_gains, yr_ddu, yr_ddp, grn, srv = [], [], [], [], 0, 0
        for y in YEARS:
            ys, ye = Y_BOUNDS[y]
            yl = []
            for s in syms:
                pd_s = preps_s[s]
                atr = pd_s["atr"]
                sl_arr = (pd_s["sl_override"] if use_sl_arr == "RNG1" else
                          (0.5 * pd_s["sl_override"] if use_sl_arr == "RNG05" else sl_m * atr))
                ry = mp.sim_mt5_parity(
                    pd_s["tf_meta"], m1_map[s], s, pd_s["sig"], sl_arr,
                    (tp_m * atr) if tp_m > 0 else None,
                    hold_bars=hold_b, risk_pct=risk_pct, sl_cap_mode=cap_mode,
                    spread_mode=SP_MODE, max_spread_ticks=MAX_SP_TICKS,
                    trail_mode=trl_mode, be_trig_r=be_r, be_buf_ticks=1.0,
                    trail_atr_mult=trl_m, trail_atr_arr=(atr if trl_mode == 3 else None),
                    warmup_bars=pd_s["warm"], dir_mode=dir_mode,
                    start_ts=ys, end_ts=ye, return_trades=True,
                )
                tl = ry.pop("trades_log")
                for t in tl:
                    t["symbol"] = s; t["margin_eff"] = ry["margin_eff"]
                    t["dpp_eff"] = ry["dpp_eff"]; t["rt_fee"] = mp.RT_FEE_USD
                yl.extend(tl)
            yp = l10.sim_shared_portfolio(yl, m1_map, dep, 1.0)
            yr_nets.append(yp["net_af"]); yr_gains.append(yp["total_gain_pct"])
            yr_ddu.append(yp["max_dd_usd"]); yr_ddp.append(yp["max_dd_pct"])
            if yp["net_af"] > 0: grn += 1
            if yp["surv"]: srv += 1
        wi = int(np.argmax(yr_ddp))
        tot_fy_g = 100.0 * sum(yr_nets) / dep
        out[f"{sc_lbl}_dep"] = dep
        out[f"{sc_lbl}_tr"] = cp["trades"]
        out[f"{sc_lbl}_h1"] = cp["pf_h1"]
        out[f"{sc_lbl}_h2"] = cp["pf_h2"]
        out[f"{sc_lbl}_22_25"] = cp["pf_22_25"]
        out[f"{sc_lbl}_pf"] = cp["pf"]
        out[f"{sc_lbl}_c_gain"] = cp["total_gain_pct"]
        out[f"{sc_lbl}_c_avg"] = cp["avg_yr_pct"]
        out[f"{sc_lbl}_c_ddu"] = cp["max_dd_usd"]
        out[f"{sc_lbl}_c_ddp"] = cp["max_dd_pct"]
        out[f"{sc_lbl}_fy_gain"] = tot_fy_g
        out[f"{sc_lbl}_fy_avg"] = tot_fy_g / 9.98
        out[f"{sc_lbl}_fy_wst"] = min(yr_gains)
        out[f"{sc_lbl}_fy_ddu"] = yr_ddu[wi]
        out[f"{sc_lbl}_fy_ddp"] = yr_ddp[wi]
        out[f"{sc_lbl}_fy_grn"] = grn
        out[f"{sc_lbl}_fy_srv"] = srv
    return out


def _build_asian_custom(m: pd.DataFrame, d1_atr_arr: np.ndarray, a_start: int, a_end: int,
                        e_start: int, e_end: int, max_rng_d_atr: float, buf_h1_atr: float,
                        trend_up: np.ndarray, trend_dn: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ot = pd.to_datetime(m["open_time"], utc=True)
    # Handle overnight Asian session (e.g. 22:00-06:00 UTC) by shifting day anchor by +2h if a_start > a_end
    if a_start > a_end:
        day_vals = (ot + pd.Timedelta(hours=2)).dt.floor("D").to_numpy()
    else:
        day_vals = ot.dt.floor("D").to_numpy()
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    h = m["h"].to_numpy(dtype=np.float64)
    l = m["l"].to_numpy(dtype=np.float64)
    c = m["c"].to_numpy(dtype=np.float64)
    atr1 = m["atr"].to_numpy(dtype=np.float64)
    cp = l9b._prev(c)
    n = len(c)
    sig = np.zeros(n, dtype=np.int8)
    rng_arr = np.full(n, np.nan, dtype=np.float64)
    cur_d = None
    hi_a, lo_a, cnt = -np.inf, np.inf, 0
    fl, fs = False, False
    for i in range(n):
        dv = day_vals[i]
        if dv != cur_d:
            cur_d = dv; hi_a = -np.inf; lo_a = np.inf; cnt = 0; fl = False; fs = False
        hm = int(hhmm[i])
        in_asia = (hm >= a_start or hm < a_end) if (a_start > a_end) else (a_start <= hm < a_end)
        if in_asia:
            if h[i] > hi_a: hi_a = h[i]
            if l[i] < lo_a: lo_a = l[i]
            cnt += 1
        elif e_start <= hm < e_end and cnt >= 3 and hi_a > lo_a:
            rng = hi_a - lo_a
            rng_arr[i] = rng
            if max_rng_d_atr > 0.0:
                da = d1_atr_arr[i]
                if not np.isfinite(da) or da <= 0.0 or rng > max_rng_d_atr * da:
                    continue
            buf = buf_h1_atr * atr1[i] if np.isfinite(atr1[i]) else 0.0
            if np.isfinite(cp[i]):
                if not fl and trend_up[i] and cp[i] <= hi_a + buf and c[i] > hi_a + buf:
                    sig[i] = 1; fl = True
                elif not fs and trend_dn[i] and cp[i] >= lo_a - buf and c[i] < lo_a - buf:
                    sig[i] = -1; fs = True
    return sig, rng_arr


def _print_final_table(title: str, finals: list[dict], baseline: dict | None = None):
    print(f"\n=== {title} (CONTINUOUS + FRESH-DEPOSIT 2017-2026) ===")
    hdr = (f"{'Config':<42} {'Cap':<5} {'D':<1} | {'ALL8 H1/H2/22-25/Full':<23} {'Gain%(10y)':>10} {'Avg/Yr':>7} "
           f"{'FY%':>7} {'FYDD($/%)':>15} {'G/S':>5} | {'SEL H1/H2/Full':<15} {'SEL FY%':>7} {'SEL DD%':>7} {'G/S':>5}")
    print(hdr)
    print("-" * len(hdr))
    rows = ([baseline] if baseline else []) + finals
    for r in rows:
        dl = "L" if r["dir"] == 1 else ("S" if r["dir"] == 2 else "B")
        a_pf = f"{r['all8_h1']:.2f}/{r['all8_h2']:.2f}/{r['all8_22_25']:.2f}/{r['all8_pf']:.2f}"
        s_pf = f"{r.get('sel_h1',0):.2f}/{r.get('sel_h2',0):.2f}/{r.get('sel_pf',0):.2f}" if r.get("sel_dep") else "(none)"
        s_fy = f"{r.get('sel_fy_gain',0):+6.1f}%" if r.get("sel_dep") else "   n/a"
        s_dd = f"{r.get('sel_fy_ddp',0):5.1f}%" if r.get("sel_dep") else "  n/a"
        s_gs = f"{int(r.get('sel_fy_grn',0))}/{int(r.get('sel_fy_srv',0))}" if r.get("sel_dep") else "n/a"
        print(
            f"{r['config']:<42} {r['cap']:<5} {dl:<1} | {a_pf:<23} {r['all8_c_gain']:+9.1f}% {r['all8_c_avg']:+6.1f}% "
            f"{r['all8_fy_gain']:+6.1f}% ${r['all8_fy_ddu']:>6,.0f}/{r['all8_fy_ddp']:4.1f}% {int(r['all8_fy_grn']):>2}/{int(r['all8_fy_srv']):<2} | "
            f"{s_pf:<15} {s_fy:>7} {s_dd:>7} {s_gs:>5}"
        )


def main():
    t0 = time.time()
    print("Loading frames, lr=2 H4 overlays & M1 caches...", flush=True)
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    F = l7a.build_all_frames()
    # Add lr=2 H4 frames & merged M30/H1 overlays
    h4_lr2 = {s: st.add_causal_trendlines(st.add_causal_sr_zones(l7a._add_extra_cols(l5.build_tf_frame(s, "H4", dmaps[s])), left=2, right=2), left=2, right=2) for s in SYMBOLS}
    F["h4_lr2"] = h4_lr2
    F["h4_m30_lr2"] = {s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(F["m30"][s], h4_lr2[s]), h4_lr2[s]) for s in SYMBOLS}
    F["h4_h1_lr2"] = {s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(F["h1"][s], h4_lr2[s]), h4_lr2[s]) for s in SYMBOLS}
    m1_map = {s: mp.load_m1(s) for s in SYMBOLS}

    # Extra H4 columns (sma100, er20, atr_ratio50) & D1 extra cols (sma100, ibs)
    for k in ("h4_lr2", "h4_lr3", "h4_lr5"):
        for s in SYMBOLS:
            df = F[k][s]
            c_s = pd.Series(df["c"].to_numpy(dtype=np.float64))
            a_s = pd.Series(df["atr"].to_numpy(dtype=np.float64))
            df["sma100"] = c_s.rolling(100, min_periods=100).mean().to_numpy()
            df["atr_r50"] = (a_s / a_s.rolling(50, min_periods=50).mean()).to_numpy()
    for s in SYMBOLS:
        df = F["d1"][s]
        c_s = pd.Series(df["c"].to_numpy(dtype=np.float64))
        rng = np.maximum(df["h"].to_numpy() - df["l"].to_numpy(), mp.MT5_SPECS[s][3])
        df["sma100"] = c_s.rolling(100, min_periods=100).mean().to_numpy()
        df["ibs"] = (df["c"].to_numpy() - df["l"].to_numpy()) / rng
        df["kelt10_lo"] = c_s.ewm(span=20, adjust=False).mean().to_numpy() - 1.0 * df["atr"].to_numpy()
        df["kelt125_lo"] = c_s.ewm(span=20, adjust=False).mean().to_numpy() - 1.25 * df["atr"].to_numpy()
        df["kelt20_lo"] = c_s.ewm(span=20, adjust=False).mean().to_numpy() - 2.0 * df["atr"].to_numpy()

    # Precompute tf_meta once per (key, sym)
    meta_cache: dict = {}
    def gmeta(key: str, df: pd.DataFrame) -> dict:
        if key not in meta_cache:
            meta_cache[key] = mp.prep_tf_arrays(df)
        return meta_cache[key]

    # Attach D1 extra cols to d1_h1 & d1_m30 once
    d1_extra_cols = ["close_time", "sma100", "ibs", "kelt10_lo", "kelt125_lo", "kelt20_lo", "sma20"]
    for dk in ("d1_h1", "d1_m30"):
        for s in SYMBOLS:
            m = F[dk][s]
            de = F["d1"][s][d1_extra_cols].rename(columns={col: f"hx_{col}" for col in d1_extra_cols if col != "close_time"}).rename(columns={"close_time": "h_close_time"})
            merged = m[["h_close_time"]].merge(de, on="h_close_time", how="left")
            for col in merged.columns:
                if col != "h_close_time":
                    m[col] = merged[col].to_numpy()

    # Attach H4 sma100 & er20 to h4_m30/h1_lr{2,3,5} once
    for lr in (2, 3, 5):
        for ltf in ("m30", "h1"):
            mk = f"h4_{ltf}_lr{lr}"
            hk = f"h4_lr{lr}"
            for s in SYMBOLS:
                m = F[mk][s]
                he = F[hk][s][["close_time", "sma100", "er20"]].rename(columns={"close_time": "h_close_time", "sma100": "hx_sma100", "er20": "hx_er20"})
                merged = m[["h_close_time"]].merge(he, on="h_close_time", how="left")
                m["hx_sma100"] = merged["hx_sma100"].to_numpy()
                m["hx_er20"] = merged["hx_er20"].to_numpy()

    # Pre-cache Asian-range D1 ATR on H1
    for s in SYMBOLS:
        m = F["d1_h1"][s]
        h4m = F["h4_h1_lr3"][s][["open_time", "h_c", "h_sma200"]].rename(columns={"h_c": "h4_c", "h_sma200": "h4_s200"})
        mg = m[["open_time"]].merge(h4m, on="open_time", how="left")
        m["h4_c"] = mg["h4_c"].to_numpy()
        m["h4_s200"] = mg["h4_s200"].to_numpy()

    print(f"Frames ready in {time.time() - t0:.1f}s", flush=True)
    all_recs: list[dict] = []
    all_finals: list[dict] = []

    # ── 1) S1 DEEP OPT ────────────────────────────────────────────────────────
    t1 = time.time()
    s1_stage1 = []
    s1_prep_store = {}
    for ltf, lr, buf, trend, vf, sess in itertools.product(
        ["M30", "H1"], [2, 3, 5], [0.10, 0.25, 0.40],
        ["H4_SMA200", "H4_SMA100", "H4_SMA200_ER20"], [False, True], ["ACT", "EU_US", "US", "24H"]
    ):
        cid = f"S1_{ltf}_LR{lr}_B{int(buf*100)}_{trend}_{'VR12' if vf else 'NV'}_{sess}"
        bph = 2 if ltf == "M30" else 1
        mk = f"h4_{ltf.lower()}_lr{lr}"
        preps_s = {}
        for s in SYMBOLS:
            m = F[mk][s]
            c = m["c"].to_numpy(); cp = l9b._prev(c)
            hc, hatr = m["h_c"].to_numpy(), m["h_atr"].to_numpy()
            hs200, hs100, her = m["h_sma200"].to_numpy(), m["hx_sma100"].to_numpy(), m["hx_er20"].to_numpy()
            tsup, tres = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
            ha_ok = np.isfinite(hatr) & (hatr > 0)
            up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + buf * hatr)
            dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - buf * hatr)
            raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
            if trend == "H4_SMA200":
                gu, gd = np.isfinite(hs200) & (hc > hs200), np.isfinite(hs200) & (hc < hs200)
            elif trend == "H4_SMA100":
                gu, gd = np.isfinite(hs100) & (hc > hs100), np.isfinite(hs100) & (hc < hs100)
            else:
                er_ok = np.isfinite(her) & (her >= 0.20)
                gu, gd = er_ok & np.isfinite(hs200) & (hc > hs200), er_ok & np.isfinite(hs200) & (hc < hs200)
            sig = np.where(gu & (raw == 1), 1, np.where(gd & (raw == -1), -1, 0)).astype(np.int8)
            if vf:
                vr = m["vr"].to_numpy(dtype=np.float64)
                sig = np.where(np.isfinite(vr) & (vr >= 1.2), sig, 0).astype(np.int8)
            if sess == "US":
                hhmm = m["hhmm"].to_numpy(dtype=np.int32)
                sm = (hhmm >= 1200) & (hhmm < 1800)
            else:
                sm = l9b._sess_mask(m, sess)
            sig = np.where(sm & l9b._valid_hct_mask(m), sig, 0).astype(np.int8)
            tm = gmeta(f"{mk}_{s}", m)
            preps_s[s] = {"tf_meta": tm, "sig": sig, "atr": hatr, "warm": 205, "span_yrs": 9.98}
        ex = (1.0, 0.0, 48 * bph, 3, 1.0, 1.5, None)
        rec, _ = _eval_fast_all8("S1_DEEP", cid, preps_s, ex, m1_map, dir_mode=1, cap_name="C15")
        s1_stage1.append((rec, preps_s, bph))
        all_recs.append(rec)
    s1_stage1.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)

    # Stage 2 on top 5 structural H1 winners
    s1_s2 = []
    for base_rec, preps_s, bph in s1_stage1[:5]:
        for cap_n, dm, (elbl, ex) in itertools.product(
            ["C15", "C25", "FIX25", "NC"], [1, 0],
            [("SL1_H48_T15B", (1.0, 0.0, 48 * bph, 3, 1.0, 1.5, None)),
             ("SL1_H48_T12B", (1.0, 0.0, 48 * bph, 3, 1.0, 1.2, None)),
             ("SL15_H72_T15B", (1.5, 0.0, 72 * bph, 3, 1.0, 1.5, None))]
        ):
            cid2 = f"{base_rec['config']}_{elbl}_{'L' if dm==1 else 'B'}_{cap_n}"
            r2, _ = _eval_fast_all8("S1_S2", cid2, preps_s, ex, m1_map, dir_mode=dm, cap_name=cap_n)
            s1_s2.append((r2, preps_s, ex, dm, cap_n))
            all_recs.append(r2)
    s1_s2.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    p10_preps = l10.build_strategy_preps(F)
    s1_base = _eval_full_and_fy("S1_P10", "P10_S1_L_M30_LR3_B25_SMA200_ACT_T15B", p10_preps["S1"],
                                (1.0, 0.0, 96, 3, 1.0, 1.5, None), m1_map, 1, "C15", l10.STRAT_DEFS["S1_L"][9])
    s1_finals = [_eval_full_and_fy("S1_P11", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x])
                 for r, ps, ex, dm, cn in s1_s2[:3]]
    all_finals.extend([s1_base] + s1_finals)
    _print_final_table("TRACK 1 — S1 (H4->LTF TL BREAK)", s1_finals, s1_base)
    print(f"  (S1 done in {time.time() - t1:.1f}s)", flush=True)

    # ── 2) S2 DEEP OPT ────────────────────────────────────────────────────────
    t2 = time.time()
    s2_s1 = []
    for lr, mcnt, flt in itertools.product([2, 3, 5], [2, 3, 4], ["NONE", "VR12", "SMA200", "ER20", "ATR_LOW11"]):
        cid = f"S2_LR{lr}_C{mcnt}_{flt}"
        hk = f"h4_lr{lr}"
        preps_s = {}
        for s in SYMBOLS:
            m = F[hk][s]
            srb, srbt = m["sr_break"].to_numpy(), m["sr_break_cnt"].to_numpy()
            sig = np.where((srb != 0) & (srbt >= mcnt), srb, 0).astype(np.int8)
            if flt == "VR12":
                vr = m["vr"].to_numpy(); sig = np.where(np.isfinite(vr) & (vr >= 1.2), sig, 0).astype(np.int8)
            elif flt == "SMA200":
                c, s2 = m["c"].to_numpy(), m["sma200"].to_numpy()
                sig = np.where(np.isfinite(s2) & (((sig == 1) & (c > s2)) | ((sig == -1) & (c < s2))), sig, 0).astype(np.int8)
            elif flt == "ER20":
                er = m["er20"].to_numpy(); sig = np.where(np.isfinite(er) & (er >= 0.20), sig, 0).astype(np.int8)
            elif flt == "ATR_LOW11":
                ar = m["atr_r50"].to_numpy(); sig = np.where(np.isfinite(ar) & (ar <= 1.1), sig, 0).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"{hk}_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "warm": 490, "span_yrs": 9.98}
        rec, _ = _eval_fast_all8("S2_DEEP", cid, preps_s, (1.5, 0.0, 12, 3, 0.0, 1.0, None), m1_map, dir_mode=0, cap_name="C15")
        s2_s1.append((rec, preps_s))
        all_recs.append(rec)
    s2_s1.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)

    s2_s2 = []
    s2_exits = [
        ("BASE",   (2.0, 0.0, 12, 0, 0.0, 0.0, None)),
        ("TRL10",  (1.5, 0.0, 12, 3, 0.0, 1.0, None)),
        ("TRL12B", (1.5, 0.0, 18, 3, 1.0, 1.2, None)),
        ("TP5",    (2.0, 5.0, 12, 0, 0.0, 0.0, None)),
    ]
    for base_rec, preps_s in s2_s1[:5]:
        for cap_n, dm, (elbl, ex) in itertools.product(["C15", "C25", "FIX25", "NC"], [0, 1], s2_exits):
            cid2 = f"{base_rec['config']}_{elbl}_{'B' if dm==0 else 'L'}_{cap_n}"
            r2, _ = _eval_fast_all8("S2_S2", cid2, preps_s, ex, m1_map, dir_mode=dm, cap_name=cap_n)
            s2_s2.append((r2, preps_s, ex, dm, cap_n))
            all_recs.append(r2)
    s2_s2.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    s2_base = _eval_full_and_fy("S2_P10", "P10_S2_TRL_LR3_C3_NONE_TRL10_B_C15", p10_preps["S2"],
                                (1.5, 0.0, 12, 3, 0.0, 1.0, None), m1_map, 0, "C15", l10.STRAT_DEFS["S2_TRL"][9])
    s2_finals = [_eval_full_and_fy("S2_P11", r["config"], ps, ex, m1_map, dm, cn, [x for x in r["h1_sel_syms"].split(",") if x])
                 for r, ps, ex, dm, cn in s2_s2[:3]]
    all_finals.extend([s2_base] + s2_finals)
    _print_final_table("TRACK 1 — S2 (H4 S/R BREAK)", s2_finals, s2_base)
    print(f"  (S2 done in {time.time() - t2:.1f}s)", flush=True)

    # ── 3) S3 DEEP OPT ────────────────────────────────────────────────────────
    t3 = time.time()
    s3_s1 = []
    dip_cols = {"DKELT10": "hx_kelt10_lo", "DKELT125": "hx_kelt125_lo", "DKELT15": "h_kelt15_lo", "DKELT20": "hx_kelt20_lo"}
    for dip, ltf, trd, clv_th in itertools.product(
        ["DKELT10", "DKELT125", "DKELT15", "DKELT20", "DRSI15", "DIBS20"],
        ["H1", "M30"], ["D1_SMA200", "D1_SMA100", "D1_SMA50"], [0.0, 0.2, 0.4]
    ):
        cid = f"S3_{ltf}_{dip}_{trd}_CLV{int(clv_th*10)}"
        bph = 1 if ltf == "H1" else 2
        dk = f"d1_{ltf.lower()}"
        preps_s = {}
        for s in SYMBOLS:
            m = F[dk][s]
            c, lclv, lph = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy()
            hc, hatr = m["h_c"].to_numpy(), m["h_atr"].to_numpy()
            tr_arr = m["h_sma200"].to_numpy() if trd == "D1_SMA200" else (m["hx_sma100"].to_numpy() if trd == "D1_SMA100" else m["h_sma50"].to_numpy())
            t_ok = np.isfinite(tr_arr) & (hc > tr_arr)
            if dip in dip_cols:
                dv = m[dip_cols[dip]].to_numpy(); d_ok = np.isfinite(dv) & (hc < dv)
            elif dip == "DRSI15":
                dv = m["h_rsi2"].to_numpy(); d_ok = np.isfinite(dv) & (dv < 15.0)
            else:
                dv = m["hx_ibs"].to_numpy(); d_ok = np.isfinite(dv) & (dv <= 0.20)
            sig = np.where(t_ok & d_ok & (c > lph) & np.isfinite(lclv) & (lclv > clv_th) & l9b._sess_mask(m, "ACT") & l9b._valid_hct_mask(m), 1, 0).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"{dk}_{s}", m), "sig": sig, "atr": hatr, "warm": 205, "span_yrs": 9.98}
        rec, _ = _eval_fast_all8("S3_DEEP", cid, preps_s, (1.25, 2.0, 96 * bph, 0, 0.0, 0.0, None), m1_map, dir_mode=1, cap_name="NC")
        s3_s1.append((rec, preps_s, bph))
        all_recs.append(rec)
    s3_s1.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)

    s3_s2 = []
    for base_rec, preps_s, bph in s3_s1[:5]:
        for cap_n, (elbl, ex) in itertools.product(
            ["C15", "C25", "FIX25", "FIX30", "NC"],
            [("SL125_TP20", (1.25, 2.0, 96 * bph, 0, 0.0, 0.0, None)),
             ("SL10_TP20",  (1.0,  2.0, 96 * bph, 0, 0.0, 0.0, None)),
             ("SL125_TP25_BE1", (1.25, 2.5, 96 * bph, 1, 1.0, 0.0, None)),
             ("SL10_T075B", (1.0,  0.0, 96 * bph, 3, 1.0, 0.75, None))]
        ):
            cid2 = f"{base_rec['config']}_{elbl}_{cap_n}"
            r2, _ = _eval_fast_all8("S3_S2", cid2, preps_s, ex, m1_map, dir_mode=1, cap_name=cap_n)
            s3_s2.append((r2, preps_s, ex, cap_n))
            all_recs.append(r2)
    s3_s2.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    s3_base = _eval_full_and_fy("S3_P10", "P10_S3_NC_H1_DKELT15_SMA200_CLV2_TP20", p10_preps["S3"],
                                (1.25, 2.0, 96, 0, 0.0, 0.0, None), m1_map, 1, "NC", l10.STRAT_DEFS["S3_NC"][9])
    s3_finals = [_eval_full_and_fy("S3_P11", r["config"], ps, ex, m1_map, 1, cn, [x for x in r["h1_sel_syms"].split(",") if x])
                 for r, ps, ex, cn in s3_s2[:3]]
    all_finals.extend([s3_base] + s3_finals)
    _print_final_table("TRACK 1 — S3 (D1->LTF DIP SNIPER)", s3_finals, s3_base)
    print(f"  (S3 done in {time.time() - t3:.1f}s)", flush=True)

    # ── 4) N1 DEEP OPT (H4 & H1 SQUEEZE / TTM) ────────────────────────────────
    t4 = time.time()
    n1_s1 = []
    n1_grid = list(itertools.product(["H4"], ["ATR85", "ATR90", "ATR95", "TTM_K15", "TTM_K20"], [10, 15, 20, 30], [0.0, 1.1, 1.2, 1.4], ["SMA200", "SMA50", "NONE"]))
    n1_grid += list(itertools.product(["H1"], ["ATR85", "ATR90", "TTM_K15", "TTM_K20"], [15, 20, 30], [0.0, 1.2, 1.4], ["SMA200", "SMA50"]))
    for tf, sqk, don_n, vr_th, trd in n1_grid:
        cid = f"N1_{tf}_{sqk}_D{don_n}_VR{int(vr_th*10)}_{trd}"
        fk = "h4_lr3" if tf == "H4" else "h1"
        b_mult = 1 if tf == "H4" else 4
        preps_s = {}
        for s in SYMBOLS:
            m = F[fk][s]
            h_s = pd.Series(m["h"].to_numpy(dtype=np.float64))
            l_s = pd.Series(m["l"].to_numpy(dtype=np.float64))
            c = m["c"].to_numpy(dtype=np.float64)
            c_s = pd.Series(c)
            atr = m["atr"].to_numpy(dtype=np.float64)
            if sqk.startswith("ATR"):
                th = int(sqk[3:]) / 100.0
                sq = (atr / pd.Series(atr).rolling(50, min_periods=50).mean().to_numpy()) <= th
            else:
                km = 1.5 if sqk == "TTM_K15" else 2.0
                std20 = c_s.rolling(20, min_periods=20).std().to_numpy()
                sq = (2.0 * std20) < (km * atr)
            dh = h_s.shift(1).rolling(don_n, min_periods=don_n).max().to_numpy()
            vr = m["vr"].to_numpy(dtype=np.float64)
            vr_ok = True if vr_th <= 0 else (np.isfinite(vr) & (vr >= vr_th))
            if trd == "SMA200":
                s2 = m["sma200"].to_numpy(); t_ok = np.isfinite(s2) & (c > s2)
            elif trd == "SMA50":
                s2 = m["sma50"].to_numpy(); t_ok = np.isfinite(s2) & (c > s2)
            else:
                t_ok = True
            sig = np.where(sq & vr_ok & t_ok & np.isfinite(dh) & (c > dh), 1, 0).astype(np.int8)
            preps_s[s] = {"tf_meta": gmeta(f"{fk}_{s}", m), "sig": sig, "atr": atr, "warm": 490 if tf == "H4" else 205, "span_yrs": 9.98}
        rec, _ = _eval_fast_all8("N1_DEEP", cid, preps_s, (2.0, 0.0, 24 * b_mult, 3, 0.0, 1.5, None), m1_map, dir_mode=1, cap_name="C15")
        n1_s1.append((rec, preps_s, b_mult))
        all_recs.append(rec)
    n1_s1.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)

    n1_s2 = []
    for base_rec, preps_s, bm in n1_s1[:5]:
        for cap_n, (elbl, ex) in itertools.product(
            ["C15", "C25", "FIX25"],
            [("SL2_H24_T15", (2.0, 0.0, 24 * bm, 3, 0.0, 1.5, None)),
             ("SL15_H18_T15B", (1.5, 0.0, 18 * bm, 3, 1.0, 1.5, None)),
             ("SL15_TP4_H24", (1.5, 4.0, 24 * bm, 0, 0.0, 0.0, None))]
        ):
            cid2 = f"{base_rec['config']}_{elbl}_{cap_n}"
            r2, _ = _eval_fast_all8("N1_S2", cid2, preps_s, ex, m1_map, dir_mode=1, cap_name=cap_n)
            n1_s2.append((r2, preps_s, ex, cap_n))
            all_recs.append(r2)
    n1_s2.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    n1_base = _eval_full_and_fy("N1_P10", "P10_N1_L_H4_ATR85_D20_VR12_SMA200_C15", p10_preps["N1"],
                                (2.0, 0.0, 24, 3, 0.0, 1.5, None), m1_map, 1, "C15", l10.STRAT_DEFS["N1_L"][9])
    n1_finals = [_eval_full_and_fy("N1_P11", r["config"], ps, ex, m1_map, 1, cn, [x for x in r["h1_sel_syms"].split(",") if x])
                 for r, ps, ex, cn in n1_s2[:3]]
    all_finals.extend([n1_base] + n1_finals)
    _print_final_table("TRACK 1 — N1 (VOLATILITY SQUEEZE / TTM BREAKOUT)", n1_finals, n1_base)
    print(f"  (N1 done in {time.time() - t4:.1f}s)", flush=True)

    # ── 5) N3 DEEP OPT (H1 ASIAN RANGE BREAKOUT) ──────────────────────────────
    t5 = time.time()
    n3_s1 = []
    win_pairs = [
        ((0, 600), (700, 1400)),
        ((0, 700), (800, 1600)),
        ((0, 800), (800, 1600)),
        ((0, 800), (800, 1800)),
        ((0, 800), (1200, 1700)),
        ((2200, 600), (700, 1400)),
        ((2200, 600), (800, 1600)),
    ]
    for (a_s, a_e), (e_s, e_e) in win_pairs:
        for trd, mrng in itertools.product(["D1_SMA50", "D1_SMA20", "D1_SMA200", "H4_SMA200", "D1_20GT50"], [0.0, 1.0, 1.5, 2.0]):
            cid = f"N3_A{a_s//100}-{a_e//100}_E{e_s//100}-{e_e//100}_{trd}_R{int(mrng*10)}"
            preps_s = {}
            for s in SYMBOLS:
                m = F["d1_h1"][s]
                hc = m["h_c"].to_numpy(dtype=np.float64)
                if trd == "D1_SMA50":
                    t_r = m["h_sma50"].to_numpy(); tu, td = np.isfinite(t_r) & (hc > t_r), np.isfinite(t_r) & (hc < t_r)
                elif trd == "D1_SMA20":
                    t_r = m["hx_sma20"].to_numpy(); tu, td = np.isfinite(t_r) & (hc > t_r), np.isfinite(t_r) & (hc < t_r)
                elif trd == "D1_SMA200":
                    t_r = m["h_sma200"].to_numpy(); tu, td = np.isfinite(t_r) & (hc > t_r), np.isfinite(t_r) & (hc < t_r)
                elif trd == "H4_SMA200":
                    h4c, h4s = m["h4_c"].to_numpy(), m["h4_s200"].to_numpy()
                    tu, td = np.isfinite(h4s) & (h4c > h4s), np.isfinite(h4s) & (h4c < h4s)
                else:
                    s20, s50 = m["hx_sma20"].to_numpy(), m["h_sma50"].to_numpy()
                    tu, td = np.isfinite(s20) & np.isfinite(s50) & (s20 > s50), np.isfinite(s20) & np.isfinite(s50) & (s20 < s50)
                sig, rng_arr = _build_asian_custom(m, m["h_atr"].to_numpy(), a_s, a_e, e_s, e_e, mrng, 0.0, tu, td)
                vr = m["vr"].to_numpy(dtype=np.float64)
                sig = np.where(np.isfinite(vr) & (vr >= 1.2) & l9b._valid_hct_mask(m), sig, 0).astype(np.int8)
                preps_s[s] = {"tf_meta": gmeta(f"d1_h1_{s}", m), "sig": sig, "atr": m["atr"].to_numpy(dtype=np.float64), "sl_override": rng_arr, "warm": 205, "span_yrs": 9.98}
            rec, _ = _eval_fast_all8("N3_DEEP", cid, preps_s, (1.5, 0.0, 12, 0, 0.0, 0.0, None), m1_map, dir_mode=1, cap_name="C15")
            n3_s1.append((rec, preps_s))
            all_recs.append(rec)
    n3_s1.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)

    # Stage 2 on top 5: test buf_atr=[0, 0.15, 0.25]? Actually sl_kind x hold_h x trail x cap (120 configs)
    n3_s2 = []
    n3_exits = [
        ("ATR15_H12_NO", (1.5, 0.0, 12, 0, 0.0, 0.0, None)),
        ("ATR20_H16_NO", (2.0, 0.0, 16, 0, 0.0, 0.0, None)),
        ("ATR15_H8_BE1", (1.5, 0.0,  8, 1, 1.0, 0.0, None)),
        ("ATR15_H16_T15B", (1.5, 0.0, 16, 3, 1.0, 1.5, None)),
        ("RNG05_H12_NO", (1.5, 0.0, 12, 0, 0.0, 0.0, "RNG05")),
        ("RNG10_H12_NO", (1.5, 0.0, 12, 0, 0.0, 0.0, "RNG1")),
    ]
    for base_rec, preps_s in n3_s1[:5]:
        for cap_n, (elbl, ex) in itertools.product(["C15", "C25", "FIX25"], n3_exits):
            cid2 = f"{base_rec['config']}_{elbl}_{cap_n}"
            r2, _ = _eval_fast_all8("N3_S2", cid2, preps_s, ex, m1_map, dir_mode=1, cap_name=cap_n)
            n3_s2.append((r2, preps_s, ex, cap_n))
            all_recs.append(r2)
    n3_s2.sort(key=lambda x: (x[0]["h1_score"], x[0]["net_h1"]), reverse=True)
    n3_base = _eval_full_and_fy("N3_P10", "P10_N3_L_A0-8_E8-16_D1SMA50_R0_ATR15_H12", p10_preps["N3"],
                                (1.5, 0.0, 12, 0, 0.0, 0.0, None), m1_map, 1, "C15", l10.STRAT_DEFS["N3_L"][9])
    n3_finals = [_eval_full_and_fy("N3_P11", r["config"], ps, ex, m1_map, 1, cn, [x for x in r["h1_sel_syms"].split(",") if x])
                 for r, ps, ex, cn in n3_s2[:3]]
    all_finals.extend([n3_base] + n3_finals)
    _print_final_table("TRACK 1 — N3 (H1 ASIAN-RANGE BREAKOUT)", n3_finals, n3_base)
    print(f"  (N3 done in {time.time() - t5:.1f}s)", flush=True)

    pd.DataFrame(all_recs).to_csv(SCRATCH / "loop11a_deep_opt_results.csv", index=False)
    pd.DataFrame(all_finals).to_csv(SCRATCH / "loop11a_finals_fy.csv", index=False)
    print(f"\nDONE Track 1 (loop11a): {len(all_recs)} grid configs + {len(all_finals)} full/FY audits in {time.time() - t0:.1f}s total.", flush=True)


if __name__ == "__main__":
    main()
