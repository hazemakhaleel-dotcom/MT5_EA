#!/usr/bin/env python3
"""Phase 5 Loop 4: Focused middle-timeframe study (M15, M30, H1, H4) across ALL8, FOCUS6, FOCUS4.
Strict H1-only selection -> untouched OOS H2 & OOS 2022-2025 validation."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1
import loop3_pvt_composite as l3

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
FOCUS6 = ["GCE", "SIE", "CLE", "CPE", "NGE", "PLE"]
FOCUS4 = ["GCE", "SIE", "CLE", "CPE"]
SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD
WARMUP = 205


def load_mid_tf(sym: str, tf: str, dmap: pd.DataFrame) -> dict:
    """Reuse Loop 3 causal pillar builder (cleans NGE >= 2017-01-05 & CLE >= 2020-05-01)."""
    d = l3.compute_pvt_pillars(sym, tf, dmap)
    cs = pd.Series(d["c"])
    d["sma20"] = cs.rolling(20, min_periods=20).mean().to_numpy()
    return d


def sim_mid(d: dict, fam: str, sid: str, sig_arr: np.ndarray,
            exit_kind: str, sl_atr: float = 1.5, tp_atr: float = 0.0,
            trail_atr: float = 0.0, max_hold: int = 5, act_only: bool = False) -> dict:
    sym, tf = d["symbol"], d["tf"]
    o, h, l, c, atr, times, hhmm, h1m = (
        d["o"], d["h"], d["l"], d["c"], d["atr"], d["times"], d["hhmm"], d["h1_mask"]
    )
    sma5, sma20 = d["sma5"], d["sma20"]
    n = d["n"]
    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    start_bal = 5.0 * margin

    eq = start_bal
    pk = start_bal
    mdd = 0.0
    bz, bm = False, False
    pnls, h1s, yrs = [], [], []
    sl_hits = 0

    i = WARMUP
    while i < n - 1:
        if act_only and not (700 <= hhmm[i] < 1800):
            i += 1
            continue
        ddir = int(sig_arr[i])
        if ddir == 0 or not np.isfinite(atr[i]) or atr[i] <= 0:
            i += 1
            continue

        e_idx = i + 1
        epx = o[e_idx]
        atr_s = atr[i]
        init_sl_m = trail_atr if (trail_atr > 0 and sl_atr == 0) else (
            min(sl_atr, trail_atr) if (sl_atr > 0 and trail_atr > 0) else sl_atr
        )
        sl_active = init_sl_m > 0
        sl_px = (epx - ddir * init_sl_m * atr_s) if sl_active else 0.0
        tp_px = (epx + ddir * tp_atr * atr_s) if tp_atr > 0 else None
        best_ext = epx

        stopped = False
        exit_idx = n - 1
        exit_px = c[n - 1]
        t = e_idx
        while t < n:
            if sl_active:
                if ddir == 1 and l[t] <= sl_px:
                    exit_idx, exit_px, stopped = t, (o[t] if (t > e_idx and o[t] < sl_px) else sl_px), True
                    break
                if ddir == -1 and h[t] >= sl_px:
                    exit_idx, exit_px, stopped = t, (o[t] if (t > e_idx and o[t] > sl_px) else sl_px), True
                    break

            wpx = l[t] if ddir == 1 else h[t]
            weq = eq + ddir * (wpx - epx) * dpp - base_cost
            if pk - weq > mdd:
                mdd = pk - weq
            if not bz and weq <= 0:
                bz = True
            if not bm and weq < margin:
                bm = True

            if tp_px is not None:
                if ddir == 1 and h[t] >= tp_px:
                    exit_idx, exit_px = t, (o[t] if (t > e_idx and o[t] > tp_px) else tp_px)
                    break
                if ddir == -1 and l[t] <= tp_px:
                    exit_idx, exit_px = t, (o[t] if (t > e_idx and o[t] < tp_px) else tp_px)
                    break

            held = t - e_idx + 1
            do_x = False
            if exit_kind == "FIRSTP":
                if ddir * (c[t] - epx) * dpp - base_cost > 0 or held >= max_hold:
                    do_x = True
            elif exit_kind == "SMA5":
                if (np.isfinite(sma5[t]) and ((ddir == 1 and c[t] >= sma5[t]) or (ddir == -1 and c[t] <= sma5[t]))) or held >= max_hold:
                    do_x = True
            elif exit_kind == "SMA20":
                if (np.isfinite(sma20[t]) and ((ddir == 1 and c[t] >= sma20[t]) or (ddir == -1 and c[t] <= sma20[t]))) or held >= max_hold:
                    do_x = True
            elif exit_kind == "FIXED":
                if held >= max_hold:
                    do_x = True
            elif exit_kind == "TP_SL":
                if max_hold > 0 and held >= max_hold:
                    do_x = True
            elif exit_kind == "TRAIL":
                if max_hold > 0 and held >= max_hold:
                    do_x = True

            if t == n - 1:
                exit_idx, exit_px = t, c[t]
                break
            if do_x:
                exit_idx, exit_px = t + 1, o[t + 1]
                break

            if trail_atr > 0 and np.isfinite(atr[t]):
                if ddir == 1:
                    if h[t] > best_ext:
                        best_ext = h[t]
                    cand = best_ext - trail_atr * atr[t]
                    if cand > sl_px:
                        sl_px = cand
                else:
                    if l[t] < best_ext:
                        best_ext = l[t]
                    cand = best_ext + trail_atr * atr[t]
                    if cand < sl_px:
                        sl_px = cand
            t += 1

        cost = base_cost + (tv if stopped else 0.0)
        if stopped:
            sl_hits += 1
        net = ddir * (exit_px - epx) * dpp - cost
        eq += net
        if eq > pk:
            pk = eq
        if pk - eq > mdd:
            mdd = pk - eq
        if not bz and eq <= 0:
            bz = True
        if not bm and eq < margin:
            bm = True

        pnls.append(net)
        h1s.append(bool(h1m[e_idx]))
        yrs.append(times[e_idx][:4])
        i = exit_idx + 1 if stopped else exit_idx

    def st(arr):
        if not arr:
            return 0, 0, 0.0, 0.0, 0.0, 0.0
        a = np.asarray(arr, np.float64)
        gp = float(np.sum(a[a > 0]))
        gl = float(-np.sum(a[a < 0]))
        return len(a), int(np.sum(a > 0)), float(np.sum(a)), gp, gl, (gp / gl if gl > 0 else 0.0)

    tr_n, w_n, net_f, gp_f, gl_f, pf_f = st(pnls)
    tr_1, _, net_1, gp_1, gl_1, pf_1 = st([p for p, f in zip(pnls, h1s) if f])
    tr_2, _, net_2, gp_2, gl_2, pf_2 = st([p for p, f in zip(pnls, h1s) if not f])
    _, _, net_ex, gp_ex, gl_ex, pf_ex = st([p for p, y in zip(pnls, yrs) if y < "2026"])
    _, _, net_ox, gp_ox, gl_ox, pf_ox = st([p for p, f, y in zip(pnls, h1s, yrs) if (not f) and (y < "2026")])
    return {
        "family": fam, "strategy_id": sid, "tf": tf, "symbol": sym,
        "trades": tr_n, "wins": w_n, "sl_hits": sl_hits,
        "net_full": net_f, "gp_full": gp_f, "gl_full": gl_f,
        "tr_h1": tr_1, "net_h1": net_1, "gp_h1": gp_1, "gl_h1": gl_1,
        "tr_h2": tr_2, "net_h2": net_2, "gp_h2": gp_2, "gl_h2": gl_2,
        "net_ex26": net_ex, "gp_ex26": gp_ex, "gl_ex26": gl_ex,
        "net_oos_22_25": net_ox, "gp_ox": gp_ox, "gl_ox": gl_ox,
        "mdd_usd": mdd, "dd_to_5x": mdd / start_bal,
        "surv_margin": int(not bm), "surv_zero": int(not bz),
    }


def agg_scope(df: pd.DataFrame, scope: str) -> pd.DataFrame:
    out = []
    for (fam, sid, tf), g in df.groupby(["family", "strategy_id", "tf"], sort=False):
        tr = int(g["trades"].sum())
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        gpx, glx = float(g["gp_ex26"].sum()), float(g["gl_ex26"].sum())
        gpox, glox = float(g["gp_ox"].sum()), float(g["gl_ox"].sum())
        out.append({
            "scope": scope, "family": fam, "strategy_id": sid, "tf": tf,
            "trades": tr, "tr_h1": int(g["tr_h1"].sum()), "tr_h2": int(g["tr_h2"].sum()),
            "wr_pct": round(100.0 * int(g["wins"].sum()) / max(tr, 1), 1),
            "pf_full": round(gp / gl, 3) if gl > 0 else 0.0,
            "pf_h1": round(gp1 / gl1, 3) if gl1 > 0 else 0.0,
            "pf_h2_oos": round(gp2 / gl2, 3) if gl2 > 0 else 0.0,
            "pf_oos_22_25": round(gpox / glox, 3) if glox > 0 else 0.0,
            "pf_ex26": round(gpx / glx, 3) if glx > 0 else 0.0,
            "net_full": round(float(g["net_full"].sum()), 0),
            "net_h1": round(float(g["net_h1"].sum()), 0),
            "net_h2_oos": round(float(g["net_h2"].sum()), 0),
            "net_ex26": round(float(g["net_ex26"].sum()), 0),
            "syms_prof": int((g["net_full"] > 0).sum()),
            "syms_both": int(((g["net_h1"] > 0) & (g["net_h2"] > 0)).sum()),
            "syms_surv": int(g["surv_margin"].sum()),
            "n_syms": len(g),
        })
    return pd.DataFrame(out)


def main():
    t0 = time.time()
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    rows = []

    for tf in ("M15", "M30", "H1", "H4"):
        t_tf = time.time()
        syms_tf = FOCUS4 if tf == "M15" else SYMBOLS
        for sym in syms_tf:
            d = load_mid_tf(sym, tf, dmaps[sym])
            c, h, l, atr, vr = d["c"], d["h"], d["l"], d["atr"], d["vol_ratio"]
            rsi2, sma20, sma200 = d["rsi2"], d["sma20"], d["sma200"]
            T, E, SR = d["T"], d["E"], d["SR"]
            n = d["n"]
            sessions = [(False, "24H")] if tf == "H4" else [(False, "24H"), (True, "ACT")]

            # 1) L4_RSI2 (M30, H1, H4)
            if tf in ("M30", "H1", "H4"):
                for lo_only, dtag in ((True, "L"), (False, "B")):
                    sig = np.zeros(n, np.int8)
                    lm = np.isfinite(sma200) & (c > sma200) & (rsi2 < 10.0)
                    sm = np.isfinite(sma200) & (c < sma200) & (rsi2 > 90.0)
                    sig[lm] = 1
                    if not lo_only:
                        sig[sm] = -1
                    for act, stag in sessions:
                        rows.append(sim_mid(d, "L4_RSI2", f"RSI2_10_{dtag}_{stag}_FIRSTP_SL1.5", sig, "FIRSTP", 1.5, 0.0, 0.0, 5, act))
                        rows.append(sim_mid(d, "L4_RSI2", f"RSI2_10_{dtag}_{stag}_SMA5_SL1.5", sig, "SMA5", 1.5, 0.0, 0.0, 7, act))
                        rows.append(sim_mid(d, "L4_RSI2", f"RSI2_10_{dtag}_{stag}_TP2_SL1.5", sig, "TP_SL", 1.5, 2.0, 0.0, 6, act))

            # 2) L4_KELT (M30, H1, H4)
            if tf in ("M30", "H1", "H4"):
                for k_val in (2.0, 2.5):
                    lo_b = sma20 - k_val * atr
                    hi_b = sma20 + k_val * atr
                    for lo_only, dtag in ((True, "L"), (False, "B")):
                        sig = np.zeros(n, np.int8)
                        lm = np.isfinite(lo_b) & np.isfinite(sma200) & (c < lo_b) & (c > sma200)
                        sm = np.isfinite(hi_b) & np.isfinite(sma200) & (c > hi_b) & (c < sma200)
                        sig[lm] = 1
                        if not lo_only:
                            sig[sm] = -1
                        for act, stag in sessions:
                            for slm in (1.5, 3.0):
                                rows.append(sim_mid(d, "L4_KELT", f"KELT{k_val:g}_{dtag}_{stag}_SMA5_SL{slm:g}", sig, "SMA5", slm, 0.0, 0.0, 7, act))
                                rows.append(sim_mid(d, "L4_KELT", f"KELT{k_val:g}_{dtag}_{stag}_FIRSTP_SL{slm:g}", sig, "FIRSTP", slm, 0.0, 0.0, 5, act))
                            rows.append(sim_mid(d, "L4_KELT", f"KELT{k_val:g}_{dtag}_{stag}_SMA20_SL3", sig, "SMA20", 3.0, 0.0, 0.0, 12, act))

            # 3) L4_VOL_BO (M15, M30, H1, H4)
            bo_up = np.isfinite(d["hi20"]) & (c > d["hi20"])
            bo_dn = np.isfinite(d["lo20"]) & (c < d["lo20"])
            bo_raw = np.where(bo_up, 1, np.where(bo_dn, -1, 0)).astype(np.int8)
            s_lv = np.where(np.isfinite(vr) & (vr <= 0.80), -bo_raw, 0).astype(np.int8)
            s_hv = np.where(np.isfinite(vr) & (vr >= 1.50), bo_raw, 0).astype(np.int8)
            for act, stag in sessions:
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_LV_FADE_{stag}_TP1.5_SL1.5", s_lv, "TP_SL", 1.5, 1.5, 0.0, 6, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_LV_FADE_{stag}_TP2_SL1.5", s_lv, "TP_SL", 1.5, 2.0, 0.0, 8, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_LV_FADE_{stag}_SMA5_SL1.5", s_lv, "SMA5", 1.5, 0.0, 0.0, 7, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_LV_FADE_{stag}_HOLD3_SL2", s_lv, "FIXED", 2.0, 0.0, 0.0, 3, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_LV_FADE_{stag}_HOLD5_SL2", s_lv, "FIXED", 2.0, 0.0, 0.0, 5, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_HV_CONT_{stag}_TR2.5", s_hv, "TRAIL", 2.5, 0.0, 2.5, 24, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_HV_CONT_{stag}_TR3", s_hv, "TRAIL", 3.0, 0.0, 3.0, 30, act))
                rows.append(sim_mid(d, "L4_VOL_BO", f"BO20_HV_CONT_{stag}_TP2.5_SL1.5", s_hv, "TP_SL", 1.5, 2.5, 0.0, 10, act))

            # 4) L4_SWEEP (M30, H1, H4)
            if tf in ("M30", "H1", "H4"):
                lvls = [("PDHL", d["pdh"], d["pdl"])] if tf == "M30" else [("PDHL", d["pdh"], d["pdl"]), ("PWHL", d["pwh"], d["pwl"])]
                for ltag, hi_lv, lo_lv in lvls:
                    ut = np.isfinite(hi_lv) & (h > hi_lv) & (c < hi_lv)
                    dt = np.isfinite(lo_lv) & (l < lo_lv) & (c > lo_lv)
                    s_sw = np.where(np.isfinite(vr) & (vr >= 1.3),
                                    np.where(dt & ~ut, 1, np.where(ut & ~dt, -1, 0)), 0).astype(np.int8)
                    for act, stag in sessions:
                        rows.append(sim_mid(d, "L4_SWEEP", f"SW_{ltag}_{stag}_TP2_SL1.5", s_sw, "TP_SL", 1.5, 2.0, 0.0, 8, act))
                        rows.append(sim_mid(d, "L4_SWEEP", f"SW_{ltag}_{stag}_FIRSTP_SL1.5", s_sw, "FIRSTP", 1.5, 0.0, 0.0, 5, act))
                        rows.append(sim_mid(d, "L4_SWEEP", f"SW_{ltag}_{stag}_HOLD5_SL2", s_sw, "FIXED", 2.0, 0.0, 0.0, 5, act))

            # 5) L4_PVT (M30, H1)
            if tf in ("M30", "H1"):
                for wname, wT, wE, wSR in (("EQ", 0.34, 0.33, 0.33), ("TE", 0.40, 0.40, 0.20)):
                    sc = 100.0 * (wT * T + wE * E + wSR * SR)
                    for th in (50.0, 60.0):
                        for ta, ttag in ((False, "ALL"), (True, "TA")):
                            sig = np.where(np.isfinite(sc) & (sc >= th), 1, np.where(np.isfinite(sc) & (sc <= -th), -1, 0)).astype(np.int8)
                            if ta:
                                sig = np.where((sig == 1) & (T > 0), 1, np.where((sig == -1) & (T < 0), -1, 0)).astype(np.int8)
                            for act, stag in sessions:
                                rows.append(sim_mid(d, "L4_PVT", f"PVT_{wname}_th{int(th)}_{ttag}_{stag}_TP2", sig, "TP_SL", 1.5, 2.0, 0.0, 6, act))
                                rows.append(sim_mid(d, "L4_PVT", f"PVT_{wname}_th{int(th)}_{ttag}_{stag}_FIRSTP", sig, "FIRSTP", 1.5, 0.0, 0.0, 5, act))
                                rows.append(sim_mid(d, "L4_PVT", f"PVT_{wname}_th{int(th)}_{ttag}_{stag}_SMA5", sig, "SMA5", 1.5, 0.0, 0.0, 7, act))

        print(f"Loop 4 TF {tf} done in {time.time()-t_tf:.1f}s", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "loop4_mid_tf_per_symbol.csv", index=False)

    s_parts = [agg_scope(df, "ALL8"),
               agg_scope(df[df["symbol"].isin(FOCUS6)], "FOCUS6"),
               agg_scope(df[df["symbol"].isin(FOCUS4)], "FOCUS4")]
    sdf = pd.concat(s_parts, ignore_index=True)
    sdf.to_csv(OUT_DIR / "loop4_mid_tf_summary.csv", index=False)

    cols = ["tf", "scope", "family", "strategy_id", "tr_h1", "pf_h1", "tr_h2", "pf_h2_oos", "pf_oos_22_25",
            "wr_pct", "pf_full", "pf_ex26", "net_full", "syms_prof", "syms_both", "syms_surv", "n_syms"]
    print(f"\n=== LOOP 4 COMPLETE in {time.time()-t0:.1f}s | {len(df)} runs ===")
    print("\n--- STRICT H1-SELECTED -> UNTOUCHED OOS H2 (TOP 3 PER TF, FOCUS4 & ALL8) ---")
    for tf in ("M15", "M30", "H1", "H4"):
        scopes = ("FOCUS4",) if tf == "M15" else ("ALL8", "FOCUS6", "FOCUS4")
        for sc in scopes:
            min_h1 = 150 if tf == "H4" else 200
            sub = sdf[(sdf["tf"] == tf) & (sdf["scope"] == sc) & (sdf["tr_h1"] >= min_h1)].sort_values("pf_h1", ascending=False).head(3)
            print(f"\n[{tf} | {sc}]")
            print(sub[cols].to_string(index=False))

    print("\n--- BEST BOTH-HALVES & OOS-EX26 SURVIVORS (pf_h1>=1.05 & pf_h2_oos>=1.05 & pf_oos_22_25>=1.05) ---")
    win = sdf[(sdf["pf_h1"] >= 1.05) & (sdf["pf_h2_oos"] >= 1.05) & (sdf["pf_oos_22_25"] >= 1.05) & (sdf["tr_h1"] >= 100)]
    print(f"Count passing all 3 OOS gates: {len(win)}")
    print(win.sort_values(["tf", "pf_oos_22_25", "pf_full"], ascending=[True, False, False]).groupby(["tf", "scope"]).head(3)[cols].to_string(index=False))


if __name__ == "__main__":
    main()
