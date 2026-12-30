#!/usr/bin/env python3
"""Phase 5 Loop 5: Strict zero-look-ahead Multi-Timeframe (MTF) study across 6 MTF architectures.
Enforces exact bar close_time synchronization: htf_close_time <= ltf_close_time <= entry_time."""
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

TF_MINUTES = {"M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}


def build_tf_frame(sym: str, tf: str, dmap: pd.DataFrame) -> pd.DataFrame:
    d = l3.compute_pvt_pillars(sym, tf, dmap)
    ot = pd.to_datetime(d["times"])
    ct = ot + pd.Timedelta(minutes=TF_MINUTES[tf])
    c = d["c"]
    cs = pd.Series(c)
    sma20 = cs.rolling(20, min_periods=20).mean().to_numpy()
    ema50 = cs.ewm(span=50, adjust=False).mean().to_numpy()
    ema50_up = np.zeros(len(c), dtype=np.int8)
    ema50_up[3:] = np.where(ema50[3:] > ema50[:-3], 1, np.where(ema50[3:] < ema50[:-3], -1, 0))
    kelt2_lo = sma20 - 2.0 * d["atr"]
    kelt2_hi = sma20 + 2.0 * d["atr"]
    kelt15_lo = sma20 - 1.5 * d["atr"]
    kelt15_hi = sma20 + 1.5 * d["atr"]
    pvt_eq = 100.0 * (d["T"] + d["E"] + d["SR"]) / 3.0

    bo_up = np.isfinite(d["hi20"]) & (c > d["hi20"])
    bo_dn = np.isfinite(d["lo20"]) & (c < d["lo20"])
    bo_raw = np.where(bo_up, 1, np.where(bo_dn, -1, 0)).astype(np.int8)
    vr = d["vol_ratio"]
    bo_hv = np.where(np.isfinite(vr) & (vr >= 1.5), bo_raw, 0).astype(np.int8)
    bo_lv_fade = np.where(np.isfinite(vr) & (vr <= 0.8), -bo_raw, 0).astype(np.int8)

    prev_h = np.empty_like(d["h"])
    prev_h[0] = d["h"][0]
    prev_h[1:] = d["h"][:-1]
    prev_l = np.empty_like(d["l"])
    prev_l[0] = d["l"][0]
    prev_l[1:] = d["l"][:-1]

    df = pd.DataFrame({
        "open_time": ot, "close_time": ct, "time_str": d["times"],
        "hhmm": d["hhmm"], "h1_mask": d["h1_mask"],
        "o": d["o"], "h": d["h"], "l": d["l"], "c": c,
        "prev_h": prev_h, "prev_l": prev_l,
        "atr": d["atr"], "vr": vr, "clv": d["clv"], "er20": d["er20"],
        "rsi2": d["rsi2"], "sma5": d["sma5"], "sma20": sma20, "sma50": cs.rolling(50, min_periods=50).mean().to_numpy(),
        "sma200": d["sma200"], "ema50_up": ema50_up,
        "kelt2_lo": kelt2_lo, "kelt2_hi": kelt2_hi,
        "kelt15_lo": kelt15_lo, "kelt15_hi": kelt15_hi,
        "pvt_eq": pvt_eq, "bo_hv": bo_hv, "bo_lv_fade": bo_lv_fade,
        "pdh": d["pdh"], "pdl": d["pdl"], "pwh": d["pwh"], "pwl": d["pwl"],
    }).sort_values("close_time").reset_index(drop=True)
    return df


def merge_htf_to_ltf(ltf: pd.DataFrame, htf: pd.DataFrame) -> pd.DataFrame:
    """Strictly causal backward asof join on close_time (htf_close_time <= ltf_close_time)."""
    hcols = ["close_time", "open_time", "c", "atr", "rsi2", "sma20", "sma50", "sma200",
             "ema50_up", "er20", "kelt2_lo", "kelt2_hi", "kelt15_lo", "kelt15_hi",
             "pvt_eq", "bo_hv", "bo_lv_fade"]
    hs = htf[hcols].rename(columns={col: f"h_{col}" for col in hcols})
    merged = pd.merge_asof(
        ltf.sort_values("close_time"),
        hs.sort_values("h_close_time"),
        left_on="close_time",
        right_on="h_close_time",
        direction="backward",
    )
    # Hard safety assertion: zero HTF look-ahead anywhere!
    ok = merged["h_close_time"].notna()
    assert bool((merged.loc[ok, "h_close_time"] <= merged.loc[ok, "close_time"]).all()), "HTF LOOKAHEAD DETECTED!"
    return merged


def sim_mtf(m: pd.DataFrame, sym: str, pair: str, fam: str, sid: str, sig_arr: np.ndarray,
            exit_kind: str, sl_atr_arr: np.ndarray, tp_atr_arr: np.ndarray,
            max_hold: int, min_hold_fp: int = 1, act_only: bool = False,
            return_trades: bool = False) -> dict:
    o = m["o"].to_numpy()
    h = m["h"].to_numpy()
    l = m["l"].to_numpy()
    c = m["c"].to_numpy()
    sma5 = m["sma5"].to_numpy()
    hsma20 = m["h_sma20"].to_numpy()
    hhmm = m["hhmm"].to_numpy()
    times = m["time_str"].to_numpy()
    ct = m["close_time"].to_numpy()
    hct = m["h_close_time"].to_numpy()
    h1m = m["h1_mask"].to_numpy()
    n = len(c)

    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    start_bal = 5.0 * margin

    eq = start_bal
    pk = start_bal
    mdd = 0.0
    bz, bm = False, False
    pnls, h1s, yrs = [], [], []
    tlog = [] if return_trades else None

    i = 205
    while i < n - 1:
        if act_only and not (700 <= hhmm[i] < 1800):
            i += 1
            continue
        ddir = int(sig_arr[i])
        if ddir == 0:
            i += 1
            continue
        sl_dist = sl_atr_arr[i]
        if not np.isfinite(sl_dist) or sl_dist <= 0:
            i += 1
            continue
        tp_dist = tp_atr_arr[i] if tp_atr_arr is not None else np.nan
        if pd.isna(hct[i]):
            i += 1
            continue

        e_idx = i + 1
        epx = o[e_idx]
        sl_px = epx - ddir * sl_dist
        tp_px = (epx + ddir * tp_dist) if (np.isfinite(tp_dist) and tp_dist > 0) else None

        stopped = False
        exit_idx = n - 1
        exit_px = c[n - 1]
        reason = "EOD"
        t = e_idx
        while t < n:
            if ddir == 1 and l[t] <= sl_px:
                exit_idx, exit_px, reason, stopped = t, (o[t] if (t > e_idx and o[t] < sl_px) else sl_px), "SL", True
                break
            if ddir == -1 and h[t] >= sl_px:
                exit_idx, exit_px, reason, stopped = t, (o[t] if (t > e_idx and o[t] > sl_px) else sl_px), "SL", True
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
                    exit_idx, exit_px, reason = t, (o[t] if (t > e_idx and o[t] > tp_px) else tp_px), "TP"
                    break
                if ddir == -1 and l[t] <= tp_px:
                    exit_idx, exit_px, reason = t, (o[t] if (t > e_idx and o[t] < tp_px) else tp_px), "TP"
                    break

            held = t - e_idx + 1
            do_x = False
            if exit_kind == "FIRSTP":
                if held >= min_hold_fp and (ddir * (c[t] - epx) * dpp - base_cost > 0):
                    do_x, reason = True, "FIRST_P"
                elif held >= max_hold:
                    do_x, reason = True, f"MAXH_{max_hold}"
            elif exit_kind == "SMA5":
                if (np.isfinite(sma5[t]) and ((ddir == 1 and c[t] >= sma5[t]) or (ddir == -1 and c[t] <= sma5[t]))):
                    do_x, reason = True, "SMA5"
                elif held >= max_hold:
                    do_x, reason = True, f"MAXH_{max_hold}"
            elif exit_kind == "HSMA20":
                if (np.isfinite(hsma20[t]) and ((ddir == 1 and c[t] >= hsma20[t]) or (ddir == -1 and c[t] <= hsma20[t]))):
                    do_x, reason = True, "HSMA20"
                elif held >= max_hold:
                    do_x, reason = True, f"MAXH_{max_hold}"
            elif exit_kind in ("TP_SL", "FIXED"):
                if held >= max_hold:
                    do_x, reason = True, f"HOLD_{max_hold}"

            if t == n - 1:
                exit_idx, exit_px, reason = t, c[t], "EOD"
                break
            if do_x:
                exit_idx, exit_px = t + 1, o[t + 1]
                break
            t += 1

        cost = base_cost + (tv if stopped else 0.0)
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
        if return_trades:
            tlog.append({
                "symbol": sym, "pair": pair, "strategy_id": sid, "dir": ddir,
                "htf_close": str(hct[i])[:19], "ltf_close": str(ct[i])[:19],
                "entry_time": times[e_idx], "exit_time": times[exit_idx],
                "entry_px": epx, "exit_px": exit_px, "sl_init": sl_px,
                "cost": cost, "net": net, "reason": reason,
            })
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
    out = {
        "family": fam, "pair": pair, "strategy_id": sid, "symbol": sym,
        "trades": tr_n, "wins": w_n,
        "net_full": net_f, "gp_full": gp_f, "gl_full": gl_f,
        "tr_h1": tr_1, "net_h1": net_1, "gp_h1": gp_1, "gl_h1": gl_1,
        "tr_h2": tr_2, "net_h2": net_2, "gp_h2": gp_2, "gl_h2": gl_2,
        "net_ex26": net_ex, "gp_ex26": gp_ex, "gl_ex26": gl_ex,
        "net_oos_22_25": net_ox, "gp_ox": gp_ox, "gl_ox": gl_ox,
        "mdd_usd": mdd, "dd_to_5x": mdd / start_bal,
        "surv_margin": int(not bm), "surv_zero": int(not bz),
    }
    if return_trades:
        out["trades_log"] = tlog
    return out


def agg_scope(df: pd.DataFrame, scope: str) -> pd.DataFrame:
    out = []
    for (fam, pair, sid), g in df.groupby(["family", "pair", "strategy_id"], sort=False):
        tr = int(g["trades"].sum())
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        gpx, glx = float(g["gp_ex26"].sum()), float(g["gl_ex26"].sum())
        gpox, glox = float(g["gp_ox"].sum()), float(g["gl_ox"].sum())
        out.append({
            "scope": scope, "family": fam, "pair": pair, "strategy_id": sid,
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
    frames = {}
    for tf in ("D1", "H4", "H1", "M30"):
        frames[tf] = {s: build_tf_frame(s, tf, dmaps[s]) for s in SYMBOLS}
    frames["M15"] = {s: build_tf_frame(s, "M15", dmaps[s]) for s in FOCUS4}
    print(f"Loaded all TF frames in {time.time()-t0:.1f}s", flush=True)

    pairs = [
        ("D1", "H4"), ("D1", "H1"), ("D1", "M30"),
        ("H4", "H1"), ("H4", "M30"), ("H4", "M15"),
    ]
    rows = []

    for htf_n, ltf_n in pairs:
        tp = time.time()
        pair_tag = f"{htf_n}->{ltf_n}"
        syms_p = FOCUS4 if ltf_n == "M15" else SYMBOLS
        bars_per_day = int(1440 / TF_MINUTES[ltf_n])
        min_fp_bars = max(1, int(4 * 60 / TF_MINUTES[ltf_n])) if ltf_n in ("M15", "M30", "H1") else 1
        max_h_2d = min(2 * bars_per_day, 64)
        max_h_1d = min(bars_per_day, 32)
        act_flag = ltf_n in ("M15", "M30")

        for sym in syms_p:
            m = merge_htf_to_ltf(frames[ltf_n][sym], frames[htf_n][sym])
            c, l, h, atr = m["c"].to_numpy(), m["l"].to_numpy(), m["h"].to_numpy(), m["atr"].to_numpy()
            hc, hsma200, hsma50 = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_sma50"].to_numpy()
            hema_up, her = m["h_ema50_up"].to_numpy(), m["h_er20"].to_numpy()
            hatr, hrsi = m["h_atr"].to_numpy(), m["h_rsi2"].to_numpy()
            hpvt, lpv = m["h_pvt_eq"].to_numpy(), m["pvt_eq"].to_numpy()
            lrsi, lclv, lvr = m["rsi2"].to_numpy(), m["clv"].to_numpy(), m["vr"].to_numpy()
            lprev_h, lprev_l = m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
            lk2_lo, lk2_hi = m["kelt2_lo"].to_numpy(), m["kelt2_hi"].to_numpy()
            hk2_lo, hk2_hi = m["h_kelt2_lo"].to_numpy(), m["h_kelt2_hi"].to_numpy()
            hk15_lo, hk15_hi = m["h_kelt15_lo"].to_numpy(), m["h_kelt15_hi"].to_numpy()
            l_bo_hv, l_bo_lv = m["bo_hv"].to_numpy(), m["bo_lv_fade"].to_numpy()
            h_bo_hv, h_bo_lv = m["h_bo_hv"].to_numpy(), m["h_bo_lv_fade"].to_numpy()

            htf_up = np.isfinite(hsma200) & (hc > hsma200)
            htf_dn = np.isfinite(hsma200) & (hc < hsma200)
            turn_up = (c > lprev_h) & (lclv > 0.2)
            turn_dn = (c < lprev_l) & (lclv < -0.2)

            # 1) MTF1_TRIPLE_SCREEN (all pairs except H4->M15)
            if pair_tag != "H4->M15":
                for ename, cond_l, cond_s in [
                    ("RSI2", (lrsi < 10), (lrsi > 90)),
                    ("KELT2", (c < lk2_lo), (c > lk2_hi)),
                ]:
                    for lo_only, dtag in ((True, "L"), (False, "B")):
                        for use_turn, ttag in ((False, "RAW"), (True, "TRN")):
                            sl = htf_up & cond_l & (turn_up if use_turn else True)
                            ss = htf_dn & cond_s & (turn_dn if use_turn else True)
                            sig = np.zeros(len(c), np.int8)
                            sig[sl] = 1
                            if not lo_only:
                                sig[ss] = -1
                            rows.append(sim_mtf(m, sym, pair_tag, "MTF1_TRIPLE", f"TS_{ename}_{dtag}_{ttag}_FIRSTP",
                                                sig, "FIRSTP", 1.5 * atr, None, max_h_1d, 1, act_flag))
                            rows.append(sim_mtf(m, sym, pair_tag, "MTF1_TRIPLE", f"TS_{ename}_{dtag}_{ttag}_SMA5",
                                                sig, "SMA5", 1.5 * atr, None, max_h_1d, 1, act_flag))
                            rows.append(sim_mtf(m, sym, pair_tag, "MTF1_TRIPLE", f"TS_{ename}_{dtag}_{ttag}_TP2",
                                                sig, "TP_SL", 1.5 * atr, 2.0 * atr, max_h_1d, 1, act_flag))

            # 2) MTF2_SNIPER_D1 (D1->H1, D1->M30)
            if pair_tag in ("D1->H1", "D1->M30"):
                for stag, s_up, s_dn in [
                    ("DRSI15", htf_up & np.isfinite(hrsi) & (hrsi < 15), htf_dn & np.isfinite(hrsi) & (hrsi > 85)),
                    ("DKELT15", htf_up & np.isfinite(hk15_lo) & (hc < hk15_lo), htf_dn & np.isfinite(hk15_hi) & (hc > hk15_hi)),
                    ("DPVT45", np.isfinite(hpvt) & (hpvt >= 45), np.isfinite(hpvt) & (hpvt <= -45)),
                ]:
                    for lo_only, dtag in ((True, "L"), (False, "B")):
                        sig = np.zeros(len(c), np.int8)
                        sig[s_up & turn_up] = 1
                        if not lo_only:
                            sig[s_dn & turn_dn] = -1
                        rows.append(sim_mtf(m, sym, pair_tag, "MTF2_SNIPER", f"SN_{stag}_{dtag}_FP_SL3L",
                                            sig, "FIRSTP", 3.0 * atr, None, max_h_2d, min_fp_bars, True))
                        rows.append(sim_mtf(m, sym, pair_tag, "MTF2_SNIPER", f"SN_{stag}_{dtag}_TP15D_SL075D",
                                            sig, "TP_SL", 0.75 * hatr, 1.5 * hatr, max_h_2d, 1, True))
                        rows.append(sim_mtf(m, sym, pair_tag, "MTF2_SNIPER", f"SN_{stag}_{dtag}_TP3L_SL2L",
                                            sig, "TP_SL", 2.0 * atr, 3.0 * atr, max_h_1d, 1, True))

            # 3) MTF3_H4_WITH_LTF_TRIGGER (H4->M30, H4->M15)
            if pair_tag in ("H4->M30", "H4->M15"):
                for stag, s_up, s_dn in [
                    ("HKELT2_L", htf_up & np.isfinite(hk2_lo) & (hc < hk2_lo), np.zeros(len(c), bool)),
                    ("HKELT2_B", htf_up & np.isfinite(hk2_lo) & (hc < hk2_lo), htf_dn & np.isfinite(hk2_hi) & (hc > hk2_hi)),
                    ("HBO_HV", (h_bo_hv == 1), (h_bo_hv == -1)),
                    ("HBO_LVF", (h_bo_lv == 1), (h_bo_lv == -1)),
                ]:
                    sig = np.zeros(len(c), np.int8)
                    sig[s_up & turn_up] = 1
                    sig[s_dn & turn_dn] = -1
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF3_H4LTF", f"H4T_{stag}_FP_SL2L",
                                        sig, "FIRSTP", 2.0 * atr, None, max_h_1d, min_fp_bars, True))
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF3_H4LTF", f"H4T_{stag}_TP15H_SL1H",
                                        sig, "TP_SL", 1.0 * hatr, 1.5 * hatr, max_h_2d, 1, True))
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF3_H4LTF", f"H4T_{stag}_HSMA20_SL1H",
                                        sig, "HSMA20", 1.0 * hatr, None, max_h_2d, 1, True))

            # 4) MTF4_PVT_CONFLUENCE (D1->H4, D1->H1, H4->H1, H4->M30)
            if pair_tag in ("D1->H4", "D1->H1", "H4->H1", "H4->M30"):
                for hth, lth in ((25, 45), (30, 40), (35, 35)):
                    for lo_only, dtag in ((True, "L"), (False, "B")):
                        sig = np.zeros(len(c), np.int8)
                        sl = np.isfinite(hpvt) & np.isfinite(lpv) & (hpvt >= hth) & (lpv >= lth)
                        ss = np.isfinite(hpvt) & np.isfinite(lpv) & (hpvt <= -hth) & (lpv <= -lth)
                        sig[sl] = 1
                        if not lo_only:
                            sig[ss] = -1
                        rows.append(sim_mtf(m, sym, pair_tag, "MTF4_PVTC", f"PVTC_{hth}_{lth}_{dtag}_FIRSTP",
                                            sig, "FIRSTP", 1.5 * atr, None, max_h_1d, 1, act_flag))
                        rows.append(sim_mtf(m, sym, pair_tag, "MTF4_PVTC", f"PVTC_{hth}_{lth}_{dtag}_SMA5",
                                            sig, "SMA5", 1.5 * atr, None, max_h_1d, 1, act_flag))
                        rows.append(sim_mtf(m, sym, pair_tag, "MTF4_PVTC", f"PVTC_{hth}_{lth}_{dtag}_TP2",
                                            sig, "TP_SL", 1.5 * atr, 2.0 * atr, max_h_1d, 1, act_flag))

            # 5) MTF5_HTF_SR_LTF_SWEEP (D1->H1, D1->M30)
            if pair_tag in ("D1->H1", "D1->M30"):
                for lv_tag, hi_lv, lo_lv in (("PDHL", m["pdh"].to_numpy(), m["pdl"].to_numpy()),
                                             ("PWHL", m["pwh"].to_numpy(), m["pwl"].to_numpy())):
                    sw_up = np.isfinite(hi_lv) & (h > hi_lv) & (c < hi_lv) & np.isfinite(lvr) & (lvr >= 1.3)
                    sw_dn = np.isfinite(lo_lv) & (l < lo_lv) & (c > lo_lv) & np.isfinite(lvr) & (lvr >= 1.3)
                    sig = np.zeros(len(c), np.int8)
                    sig[htf_up & sw_dn] = 1
                    sig[htf_dn & sw_up] = -1
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF5_SRSW", f"SRSW_{lv_tag}_TP2_SL1.5",
                                        sig, "TP_SL", 1.5 * atr, 2.0 * atr, max_h_1d, 1, act_flag))
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF5_SRSW", f"SRSW_{lv_tag}_TP3_SL1.5",
                                        sig, "TP_SL", 1.5 * atr, 3.0 * atr, max_h_2d, 1, act_flag))
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF5_SRSW", f"SRSW_{lv_tag}_FIRSTP",
                                        sig, "FIRSTP", 1.5 * atr, None, max_h_1d, 1, act_flag))

            # 6) MTF6_REGIME_SWITCH (D1->H4, D1->H1)
            if pair_tag in ("D1->H4", "D1->H1"):
                tr_reg = np.isfinite(her) & (her >= 0.25)
                ch_reg = np.isfinite(her) & (her < 0.20)
                # Mode A: Trend -> HV BO with D1 trend; Chop -> LV BO fade both
                sig_a = np.zeros(len(c), np.int8)
                sig_a[tr_reg & htf_up & (l_bo_hv == 1)] = 1
                sig_a[tr_reg & htf_dn & (l_bo_hv == -1)] = -1
                sig_a[ch_reg & (l_bo_lv != 0)] = l_bo_lv[ch_reg & (l_bo_lv != 0)]
                # Mode B: Trend -> RSI2 pullback with D1 trend; Chop -> KELT2 fade both
                sig_b = np.zeros(len(c), np.int8)
                sig_b[tr_reg & htf_up & (lrsi < 10)] = 1
                sig_b[tr_reg & htf_dn & (lrsi > 90)] = -1
                sig_b[ch_reg & np.isfinite(lk2_lo) & (c < lk2_lo)] = 1
                sig_b[ch_reg & np.isfinite(lk2_hi) & (c > lk2_hi)] = -1
                for rtag, rsig in (("REG_BO", sig_a), ("REG_MR", sig_b)):
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF6_REGIME", f"{rtag}_TP2_SL1.5",
                                        rsig, "TP_SL", 1.5 * atr, 2.0 * atr, max_h_1d, 1, False))
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF6_REGIME", f"{rtag}_SMA5_SL1.5",
                                        rsig, "SMA5", 1.5 * atr, None, max_h_1d, 1, False))
                    rows.append(sim_mtf(m, sym, pair_tag, "MTF6_REGIME", f"{rtag}_FIRSTP_SL1.5",
                                        rsig, "FIRSTP", 1.5 * atr, None, max_h_1d, 1, False))

        print(f"Loop 5 pair {pair_tag} done in {time.time()-tp:.1f}s", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "loop5_mtf_per_symbol.csv", index=False)

    s_parts = [agg_scope(df, "ALL8"),
               agg_scope(df[df["symbol"].isin(FOCUS6)], "FOCUS6"),
               agg_scope(df[df["symbol"].isin(FOCUS4)], "FOCUS4")]
    sdf = pd.concat(s_parts, ignore_index=True)
    sdf.to_csv(OUT_DIR / "loop5_mtf_summary.csv", index=False)

    cols = ["pair", "scope", "family", "strategy_id", "tr_h1", "pf_h1", "tr_h2", "pf_h2_oos", "pf_oos_22_25",
            "wr_pct", "pf_full", "pf_ex26", "net_full", "syms_prof", "syms_both", "syms_surv", "n_syms"]
    print(f"\n=== LOOP 5 COMPLETE in {time.time()-t0:.1f}s | {len(df)} runs ===")
    print("\n--- STRICT H1-SELECTED -> UNTOUCHED OOS H2 (TOP 2 PER PAIR, ALL8 & FOCUS4) ---")
    for htf_n, ltf_n in pairs:
        ptag = f"{htf_n}->{ltf_n}"
        scopes = ("FOCUS4",) if ltf_n == "M15" else ("ALL8", "FOCUS4")
        for sc in scopes:
            min_h1 = 100 if ltf_n == "H4" else 150
            sub = sdf[(sdf["pair"] == ptag) & (sdf["scope"] == sc) & (sdf["tr_h1"] >= min_h1)].sort_values("pf_h1", ascending=False).head(2)
            if len(sub):
                print(f"\n[{ptag} | {sc}]")
                print(sub[cols].to_string(index=False))

    print("\n--- ALL MTF STRATEGIES PASSING ALL 3 GATES (pf_h1>=1.10 & pf_h2_oos>=1.10 & pf_oos_22_25>=1.05 & tr_h1>=100) ---")
    win = sdf[(sdf["pf_h1"] >= 1.10) & (sdf["pf_h2_oos"] >= 1.10) & (sdf["pf_oos_22_25"] >= 1.05) & (sdf["tr_h1"] >= 100)]
    print(f"Count passing all 3 OOS gates: {len(win)}")
    print(win.sort_values(["pf_oos_22_25", "pf_full"], ascending=False).head(25)[cols].to_string(index=False))

    print("\n--- BEST MTF PER FAMILY (ALL8, sorted by pf_h1>=1.05 then pf_oos_22_25) ---")
    a8 = sdf[(sdf["scope"] == "ALL8") & (sdf["tr_h1"] >= 100)]
    for fam in ("MTF1_TRIPLE", "MTF2_SNIPER", "MTF3_H4LTF", "MTF4_PVTC", "MTF5_SRSW", "MTF6_REGIME"):
        sub = a8[a8["family"] == fam].sort_values(["pf_h1", "pf_h2_oos"], ascending=False).head(2)
        if len(sub):
            print(f"\n[{fam}]")
            print(sub[cols].to_string(index=False))


if __name__ == "__main__":
    main()
