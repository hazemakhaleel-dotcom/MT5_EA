#!/usr/bin/env python3
"""Phase 6 strictly causal H4 Support/Resistance zones (touches -> breaks -> retests),
Pivot Trendlines (touches, breaks, fake-breaks, retests), and zero-lag Rolling OLS Envelope.
Running directly executes the mandatory prefix-invariance causality self-test."""
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import loop5_mtf_study as l5

TF_MINUTES = l5.TF_MINUTES

H4_MERGE_COLS = [
    "close_time", "open_time", "c", "atr", "vr", "clv", "er20",
    "rsi2", "sma20", "sma50", "sma200", "ema50_up",
    "kelt2_lo", "kelt2_hi", "kelt15_lo", "kelt15_hi",
    "pvt_eq", "bo_hv", "bo_lv_fade",
    # Causal S/R columns
    "sr_touch", "sr_touch_cnt", "sr_break", "sr_break_cnt",
    "sr_fake", "sr_fake_cnt", "sr_retest",
    "sr_sup_px", "sr_res_px", "sr_sup_cnt", "sr_res_cnt",
    "sr_flip_sup_px", "sr_flip_res_px",
    # Causal Trendline & Envelope columns
    "tl_touch", "tl_touch_cnt", "tl_break", "tl_break_cnt",
    "tl_fake", "tl_retest",
    "tl_sup_val", "tl_sup_next", "tl_sup_cnt",
    "tl_res_val", "tl_res_next", "tl_res_cnt",
    "env_sup", "env_sup_next", "env_res", "env_res_next",
    "env_touch", "env_break",
]


def get_max_hold(ltf_n: str, mult_h4_bars: float) -> int:
    """Canonical bar-count horizon shared across Loop 6B and Audit (zero mismatch)."""
    h4_mins = TF_MINUTES["H4"]
    ltf_mins = TF_MINUTES[ltf_n]
    return max(1, int(round(mult_h4_bars * h4_mins / ltf_mins)))


def _is_pivot_high(h: np.ndarray, p: int, left: int, right: int) -> bool:
    v = h[p]
    if not np.isfinite(v):
        return False
    for k in range(p - left, p):
        if not np.isfinite(h[k]) or v <= h[k]:
            return False
    for k in range(p + 1, p + right + 1):
        if not np.isfinite(h[k]) or v < h[k]:
            return False
    return True


def _is_pivot_low(l: np.ndarray, p: int, left: int, right: int) -> bool:
    v = l[p]
    if not np.isfinite(v):
        return False
    for k in range(p - left, p):
        if not np.isfinite(l[k]) or v >= l[k]:
            return False
    for k in range(p + 1, p + right + 1):
        if not np.isfinite(l[k]) or v > l[k]:
            return False
    return True


def add_causal_sr_zones(
    df: pd.DataFrame,
    left: int = 3,
    right: int = 3,
    zone_atr: float = 0.50,
    max_age: int = 150,
    max_zones: int = 12,
    break_buf: float = 0.25,
    retest_win: int = 24,
) -> pd.DataFrame:
    """Single forward pass: evaluate bar t strictly against pre-existing zones,
    then register any pivot confirmed at bar t (p = t - right)."""
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    c = df["c"].to_numpy(dtype=np.float64)
    atr = df["atr"].to_numpy(dtype=np.float64)
    clv = df["clv"].to_numpy(dtype=np.float64)
    n = len(c)

    sr_touch = np.zeros(n, dtype=np.int8)
    sr_touch_cnt = np.zeros(n, dtype=np.int16)
    sr_break = np.zeros(n, dtype=np.int8)
    sr_break_cnt = np.zeros(n, dtype=np.int16)
    sr_fake = np.zeros(n, dtype=np.int8)
    sr_fake_cnt = np.zeros(n, dtype=np.int16)
    sr_retest = np.zeros(n, dtype=np.int8)
    sr_sup_px = np.full(n, np.nan, dtype=np.float64)
    sr_res_px = np.full(n, np.nan, dtype=np.float64)
    sr_sup_cnt = np.zeros(n, dtype=np.int16)
    sr_res_cnt = np.zeros(n, dtype=np.int16)
    sr_flip_sup_px = np.full(n, np.nan, dtype=np.float64)
    sr_flip_res_px = np.full(n, np.nan, dtype=np.float64)

    zones = []  # {"px", "touches", "kind" ("R"|"S"), "born_t", "last_t", "broken_dir", "broken_t"}

    for t in range(n):
        a = atr[t]
        has_atr = np.isfinite(a) and (a > 0.0)
        if t > 0 and has_atr and zones:
            c_prev = c[t - 1]
            ct = c[t]
            ht = h[t]
            lt = l[t]
            clvt = clv[t] if np.isfinite(clv[t]) else 0.0

            # 1) Nearest unbroken R above c_prev-0.35*a, nearest unbroken S below c_prev+0.35*a
            best_res = None
            best_sup = None
            best_fsup = None  # broken R (broken_dir=+1) flipped to support
            best_fres = None  # broken S (broken_dir=-1) flipped to resistance

            for z in zones:
                bd = z["broken_dir"]
                px = z["px"]
                if bd == 0:
                    if z["kind"] == "R" and px >= c_prev - 0.35 * a:
                        if best_res is None or px < best_res["px"]:
                            best_res = z
                    elif z["kind"] == "S" and px <= c_prev + 0.35 * a:
                        if best_sup is None or px > best_sup["px"]:
                            best_sup = z
                elif bd == 1 and 1 <= (t - z["broken_t"]) <= retest_win:
                    if best_fsup is None or z["broken_t"] > best_fsup["broken_t"]:
                        best_fsup = z
                elif bd == -1 and 1 <= (t - z["broken_t"]) <= retest_win:
                    if best_fres is None or z["broken_t"] > best_fres["broken_t"]:
                        best_fres = z

            # Export pre-bar active levels (known at bar t close too, after break updates below)
            if best_sup is not None:
                sr_sup_px[t] = best_sup["px"]
                sr_sup_cnt[t] = best_sup["touches"]
            if best_res is not None:
                sr_res_px[t] = best_res["px"]
                sr_res_cnt[t] = best_res["touches"]
            if best_fsup is not None:
                sr_flip_sup_px[t] = best_fsup["px"]
            if best_fres is not None:
                sr_flip_res_px[t] = best_fres["px"]

            # 2) Break checks (updates zone broken_dir for future bars!)
            brk_up = False
            brk_dn = False
            if best_res is not None:
                rpx = best_res["px"]
                if c_prev <= rpx + 0.15 * a and ct > rpx + break_buf * a:
                    sr_break[t] = 1
                    sr_break_cnt[t] = best_res["touches"]
                    best_res["broken_dir"] = 1
                    best_res["broken_t"] = t
                    brk_up = True
            if best_sup is not None:
                spx = best_sup["px"]
                if c_prev >= spx - 0.15 * a and ct < spx - break_buf * a:
                    if not brk_up:
                        sr_break[t] = -1
                        sr_break_cnt[t] = best_sup["touches"]
                    else:
                        sr_break[t] = 0
                        sr_break_cnt[t] = 0
                    best_sup["broken_dir"] = -1
                    best_sup["broken_t"] = t
                    brk_dn = True

            # 3) Liquidity sweep / fake break checks
            fk_up = (not brk_dn) and (best_sup is not None) and (lt < best_sup["px"] - 0.15 * a) and (ct > best_sup["px"] + 0.05 * a)
            fk_dn = (not brk_up) and (best_res is not None) and (ht > best_res["px"] + 0.15 * a) and (ct < best_res["px"] - 0.05 * a)
            if fk_up and not fk_dn:
                sr_fake[t] = 1
                sr_fake_cnt[t] = best_sup["touches"]
            elif fk_dn and not fk_up:
                sr_fake[t] = -1
                sr_fake_cnt[t] = best_res["touches"]

            # 4) Touch & reject checks
            tch_up = (not brk_dn) and (best_sup is not None) and (lt <= best_sup["px"] + 0.35 * a) and (ct > best_sup["px"] - 0.05 * a) and (clvt > 0.0)
            tch_dn = (not brk_up) and (best_res is not None) and (ht >= best_res["px"] - 0.35 * a) and (ct < best_res["px"] + 0.05 * a) and (clvt < 0.0)
            if tch_up and not tch_dn:
                sr_touch[t] = 1
                sr_touch_cnt[t] = best_sup["touches"]
            elif tch_dn and not tch_up:
                sr_touch[t] = -1
                sr_touch_cnt[t] = best_res["touches"]

            # 5) Role-flip retest checks (on zones broken strictly BEFORE bar t)
            rt_up = (best_fsup is not None) and (lt <= best_fsup["px"] + 0.35 * a) and (ct > best_fsup["px"]) and (clvt > 0.0)
            rt_dn = (best_fres is not None) and (ht >= best_fres["px"] - 0.35 * a) and (ct < best_fres["px"]) and (clvt < 0.0)
            if rt_up and not rt_dn:
                sr_retest[t] = 1
            elif rt_dn and not rt_up:
                sr_retest[t] = -1

            # Update broken flip exports if break happened right at bar t
            if brk_up:
                sr_flip_sup_px[t] = best_res["px"]
            if brk_dn:
                sr_flip_res_px[t] = best_sup["px"]

        # 6) Register confirmed pivot at p = t - right (strictly AFTER evaluating bar t)
        p = t - right
        if p >= left and has_atr:
            if _is_pivot_high(h, p, left, right):
                piv_px = h[p]
                match = None
                best_d = zone_atr * a
                for z in zones:
                    if z["broken_dir"] == 0 and z["kind"] == "R":
                        dist = abs(z["px"] - piv_px)
                        if dist <= best_d:
                            best_d = dist
                            match = z
                if match is not None:
                    match["px"] = 0.7 * match["px"] + 0.3 * piv_px
                    match["touches"] += 1
                    match["last_t"] = t
                else:
                    zones.append({"px": piv_px, "touches": 1, "kind": "R", "born_t": t, "last_t": t, "broken_dir": 0, "broken_t": -1})

            if _is_pivot_low(l, p, left, right):
                piv_px = l[p]
                match = None
                best_d = zone_atr * a
                for z in zones:
                    if z["broken_dir"] == 0 and z["kind"] == "S":
                        dist = abs(z["px"] - piv_px)
                        if dist <= best_d:
                            best_d = dist
                            match = z
                if match is not None:
                    match["px"] = 0.7 * match["px"] + 0.3 * piv_px
                    match["touches"] += 1
                    match["last_t"] = t
                else:
                    zones.append({"px": piv_px, "touches": 1, "kind": "S", "born_t": t, "last_t": t, "broken_dir": 0, "broken_t": -1})

        # 7) Prune stale zones & cap active list
        if zones:
            kept = []
            for z in zones:
                if z["broken_dir"] == 0:
                    if (t - z["last_t"]) <= max_age:
                        kept.append(z)
                else:
                    if (t - z["broken_t"]) <= retest_win:
                        kept.append(z)
            if len(kept) > max_zones:
                # Preserve unbroken highest-(touches, last_t) plus recent broken levels
                unb = [z for z in kept if z["broken_dir"] == 0]
                brk = [z for z in kept if z["broken_dir"] != 0]
                unb.sort(key=lambda z: (z["touches"], z["last_t"]), reverse=True)
                brk.sort(key=lambda z: z["broken_t"], reverse=True)
                kept = brk[:2] + unb[: max(2, max_zones - min(2, len(brk)))]
            zones = kept

    out = df.copy()
    out["sr_touch"] = sr_touch
    out["sr_touch_cnt"] = sr_touch_cnt
    out["sr_break"] = sr_break
    out["sr_break_cnt"] = sr_break_cnt
    out["sr_fake"] = sr_fake
    out["sr_fake_cnt"] = sr_fake_cnt
    out["sr_retest"] = sr_retest
    out["sr_sup_px"] = sr_sup_px
    out["sr_res_px"] = sr_res_px
    out["sr_sup_cnt"] = sr_sup_cnt
    out["sr_res_cnt"] = sr_res_cnt
    out["sr_flip_sup_px"] = sr_flip_sup_px
    out["sr_flip_res_px"] = sr_flip_res_px
    return out


def add_causal_trendlines(
    df: pd.DataFrame,
    left: int = 3,
    right: int = 3,
    max_pivots: int = 8,
    min_sep: int = 5,
    max_age: int = 150,
    viol_atr: float = 0.25,
    break_buf: float = 0.25,
    retest_win: int = 12,
    env_win: int = 40,
) -> pd.DataFrame:
    """Single forward pass causal pivot trendlines (rising support & falling resistance)
    plus zero-lag strictly causal rolling OLS regression envelope over [t-env_win : t]."""
    h = df["h"].to_numpy(dtype=np.float64)
    l = df["l"].to_numpy(dtype=np.float64)
    c = df["c"].to_numpy(dtype=np.float64)
    atr = df["atr"].to_numpy(dtype=np.float64)
    clv = df["clv"].to_numpy(dtype=np.float64)
    n = len(c)

    tl_touch = np.zeros(n, dtype=np.int8)
    tl_touch_cnt = np.zeros(n, dtype=np.int16)
    tl_break = np.zeros(n, dtype=np.int8)
    tl_break_cnt = np.zeros(n, dtype=np.int16)
    tl_fake = np.zeros(n, dtype=np.int8)
    tl_retest = np.zeros(n, dtype=np.int8)
    tl_sup_val = np.full(n, np.nan, dtype=np.float64)
    tl_sup_next = np.full(n, np.nan, dtype=np.float64)
    tl_sup_cnt = np.zeros(n, dtype=np.int16)
    tl_res_val = np.full(n, np.nan, dtype=np.float64)
    tl_res_next = np.full(n, np.nan, dtype=np.float64)
    tl_res_cnt = np.zeros(n, dtype=np.int16)

    sw_lows = deque(maxlen=max_pivots)   # (p_idx, y)
    sw_highs = deque(maxlen=max_pivots)  # (p_idx, y)
    sup_lines = []  # {"p1", "p2", "y1", "slope", "touches", "last_touch_t", "broken_t"}
    res_lines = []

    def _clean_pair_valid(p1: int, y1: float, slope: float, p2: int, cur_t: int, is_sup: bool) -> bool:
        """Verify intermediate closes between p1+1 and cur_t-1 did not violate line."""
        for k in range(p1 + 1, cur_t):
            ak = atr[k]
            if not (np.isfinite(ak) and ak > 0.0):
                continue
            val = y1 + slope * (k - p1)
            if is_sup and c[k] < val - viol_atr * ak:
                return False
            if (not is_sup) and c[k] > val + viol_atr * ak:
                return False
        return True

    for t in range(n):
        a = atr[t]
        has_atr = np.isfinite(a) and (a > 0.0)
        if t > 0:
            a_prev = atr[t - 1]
            c_prev = c[t - 1]
            if np.isfinite(a_prev) and a_prev > 0.0:
                # Incrementally validate active lines at bar t-1
                for ln in sup_lines:
                    if ln["broken_t"] < 0:
                        v_prev = ln["y1"] + ln["slope"] * ((t - 1) - ln["p1"])
                        if c_prev < v_prev - viol_atr * a_prev:
                            ln["broken_t"] = t - 1
                for ln in res_lines:
                    if ln["broken_t"] < 0:
                        v_prev = ln["y1"] + ln["slope"] * ((t - 1) - ln["p1"])
                        if c_prev > v_prev + viol_atr * a_prev:
                            ln["broken_t"] = t - 1

            # Prune expired lines
            sup_lines = [
                ln for ln in sup_lines
                if (t - ln["p2"]) <= max_age and (ln["broken_t"] < 0 or (t - ln["broken_t"]) <= retest_win)
            ]
            res_lines = [
                ln for ln in res_lines
                if (t - ln["p2"]) <= max_age and (ln["broken_t"] < 0 or (t - ln["broken_t"]) <= retest_win)
            ]

            if has_atr:
                ct = c[t]
                ht = h[t]
                lt = l[t]
                clvt = clv[t] if np.isfinite(clv[t]) else 0.0

                # Pick best unbroken rising support TL and falling resistance TL
                best_sup = None
                for ln in sup_lines:
                    if ln["broken_t"] < 0:
                        key = (1 if ln["touches"] >= 3 else 0, ln["touches"], ln["p2"])
                        if best_sup is None or key > best_sup[0]:
                            best_sup = (key, ln)
                best_res = None
                for ln in res_lines:
                    if ln["broken_t"] < 0:
                        key = (1 if ln["touches"] >= 3 else 0, ln["touches"], ln["p2"])
                        if best_res is None or key > best_res[0]:
                            best_res = (key, ln)

                sup_ln = best_sup[1] if best_sup is not None else None
                res_ln = best_res[1] if best_res is not None else None

                sup_v = sup_ln["y1"] + sup_ln["slope"] * (t - sup_ln["p1"]) if sup_ln is not None else np.nan
                res_v = res_ln["y1"] + res_ln["slope"] * (t - res_ln["p1"]) if res_ln is not None else np.nan
                if sup_ln is not None:
                    tl_sup_val[t] = sup_v
                    tl_sup_next[t] = sup_ln["y1"] + sup_ln["slope"] * ((t + 1) - sup_ln["p1"])
                    tl_sup_cnt[t] = sup_ln["touches"]
                if res_ln is not None:
                    tl_res_val[t] = res_v
                    tl_res_next[t] = res_ln["y1"] + res_ln["slope"] * ((t + 1) - res_ln["p1"])
                    tl_res_cnt[t] = res_ln["touches"]

                # Break events (using pre-existing unbroken best lines)
                brk_up = (res_ln is not None) and (c_prev <= (res_ln["y1"] + res_ln["slope"] * ((t - 1) - res_ln["p1"])) + 0.15 * a) and (ct > res_v + break_buf * a)
                brk_dn = (sup_ln is not None) and (c_prev >= (sup_ln["y1"] + sup_ln["slope"] * ((t - 1) - sup_ln["p1"])) - 0.15 * a) and (ct < sup_v - break_buf * a)
                if brk_up and not brk_dn:
                    tl_break[t] = 1
                    tl_break_cnt[t] = res_ln["touches"]
                elif brk_dn and not brk_up:
                    tl_break[t] = -1
                    tl_break_cnt[t] = sup_ln["touches"]

                # Fake-break / sweep events
                fk_up = (not brk_dn) and (sup_ln is not None) and (lt < sup_v - 0.15 * a) and (ct > sup_v + 0.05 * a)
                fk_dn = (not brk_up) and (res_ln is not None) and (ht > res_v + 0.15 * a) and (ct < res_v - 0.05 * a)
                if fk_up and not fk_dn:
                    tl_fake[t] = 1
                elif fk_dn and not fk_up:
                    tl_fake[t] = -1

                # Touch & bounce events
                tch_up = (not brk_dn) and (sup_ln is not None) and (lt <= sup_v + 0.35 * a) and (ct > sup_v - 0.05 * a) and (clvt > 0.0)
                tch_dn = (not brk_up) and (res_ln is not None) and (ht >= res_v - 0.35 * a) and (ct < res_v + 0.05 * a) and (clvt < 0.0)
                if tch_up and not tch_dn:
                    tl_touch[t] = 1
                    tl_touch_cnt[t] = sup_ln["touches"]
                elif tch_dn and not tch_up:
                    tl_touch[t] = -1
                    tl_touch_cnt[t] = res_ln["touches"]

                # Update touch counts on ALL unbroken active lines (spacing >= 3 bars)
                for ln in sup_lines:
                    if ln["broken_t"] < 0 and (t - ln["last_touch_t"]) >= 3:
                        lv = ln["y1"] + ln["slope"] * (t - ln["p1"])
                        if lt <= lv + 0.30 * a and ct >= lv - viol_atr * a:
                            ln["touches"] += 1
                            ln["last_touch_t"] = t
                for ln in res_lines:
                    if ln["broken_t"] < 0 and (t - ln["last_touch_t"]) >= 3:
                        rv = ln["y1"] + ln["slope"] * (t - ln["p1"])
                        if ht >= rv - 0.30 * a and ct <= rv + viol_atr * a:
                            ln["touches"] += 1
                            ln["last_touch_t"] = t

                # Retest of recently broken trendlines (1 <= t - broken_t <= retest_win)
                rt_up = False
                for ln in res_lines:
                    if ln["broken_t"] >= 0 and 1 <= (t - ln["broken_t"]) <= retest_win:
                        rv = ln["y1"] + ln["slope"] * (t - ln["p1"])
                        if lt <= rv + 0.35 * a and ct > rv and clvt > 0.0:
                            rt_up = True
                            break
                rt_dn = False
                for ln in sup_lines:
                    if ln["broken_t"] >= 0 and 1 <= (t - ln["broken_t"]) <= retest_win:
                        lv = ln["y1"] + ln["slope"] * (t - ln["p1"])
                        if ht >= lv - 0.35 * a and ct < lv and clvt < 0.0:
                            rt_dn = True
                            break
                if rt_up and not rt_dn:
                    tl_retest[t] = 1
                elif rt_dn and not rt_up:
                    tl_retest[t] = -1

        # Register confirmed pivots strictly AFTER evaluating bar t
        p = t - right
        if p >= left and has_atr:
            if _is_pivot_low(l, p, left, right):
                py = l[p]
                for p1, y1 in sw_lows:
                    sep = p - p1
                    if min_sep <= sep <= max_age:
                        slope = (py - y1) / sep
                        if 0.01 * a <= slope <= 0.50 * a:
                            if _clean_pair_valid(p1, y1, slope, p, t, is_sup=True):
                                # Also count touches among intermediate lows? No, start at 2 (two anchor pivots)
                                sup_lines.append({
                                    "p1": p1, "p2": p, "y1": y1, "slope": slope,
                                    "touches": 2, "last_touch_t": p, "broken_t": -1,
                                })
                sw_lows.append((p, py))
                # Keep top 12 unbroken rising lines to stay O(1)
                if len(sup_lines) > 16:
                    unb = [ln for ln in sup_lines if ln["broken_t"] < 0]
                    brk = [ln for ln in sup_lines if ln["broken_t"] >= 0]
                    unb.sort(key=lambda ln: (ln["touches"], ln["p2"]), reverse=True)
                    brk.sort(key=lambda ln: ln["broken_t"], reverse=True)
                    sup_lines = brk[:4] + unb[:12]

            if _is_pivot_high(h, p, left, right):
                py = h[p]
                for p1, y1 in sw_highs:
                    sep = p - p1
                    if min_sep <= sep <= max_age:
                        slope = (py - y1) / sep
                        if -0.50 * a <= slope <= -0.01 * a:
                            if _clean_pair_valid(p1, y1, slope, p, t, is_sup=False):
                                res_lines.append({
                                    "p1": p1, "p2": p, "y1": y1, "slope": slope,
                                    "touches": 2, "last_touch_t": p, "broken_t": -1,
                                })
                sw_highs.append((p, py))
                if len(res_lines) > 16:
                    unb = [ln for ln in res_lines if ln["broken_t"] < 0]
                    brk = [ln for ln in res_lines if ln["broken_t"] >= 0]
                    unb.sort(key=lambda ln: (ln["touches"], ln["p2"]), reverse=True)
                    brk.sort(key=lambda ln: ln["broken_t"], reverse=True)
                    res_lines = brk[:4] + unb[:12]

    # Zero-lag strictly causal rolling OLS regression envelope over [t-env_win : t] (excludes bar t!)
    env_sup = np.full(n, np.nan, dtype=np.float64)
    env_sup_next = np.full(n, np.nan, dtype=np.float64)
    env_res = np.full(n, np.nan, dtype=np.float64)
    env_res_next = np.full(n, np.nan, dtype=np.float64)
    env_touch = np.zeros(n, dtype=np.int8)
    env_break = np.zeros(n, dtype=np.int8)

    if n > env_win:
        # Vectorized slope computation using centered x = 0 .. env_win-1
        x = np.arange(env_win, dtype=np.float64)
        xc = x - x.mean()
        den = float(np.sum(xc * xc))
        w = np.lib.stride_tricks.sliding_window_view(c, env_win)  # shape (n-env_win+1, env_win)
        lw = np.lib.stride_tricks.sliding_window_view(l, env_win)
        hw = np.lib.stride_tricks.sliding_window_view(h, env_win)
        # Window index j corresponds to indices [j .. j+env_win-1], which predicts bar t = j + env_win
        m_arr = (w[:-1] @ xc) / den  # length n - env_win
        mx = m_arr[:, None] * x[None, :]
        lo_off = np.min(lw[:-1] - mx, axis=1)
        hi_off = np.max(hw[:-1] - mx, axis=1)
        env_sup[env_win:] = lo_off + m_arr * env_win
        env_sup_next[env_win:] = lo_off + m_arr * (env_win + 1)
        env_res[env_win:] = hi_off + m_arr * env_win
        env_res_next[env_win:] = hi_off + m_arr * (env_win + 1)

        # Evaluate touch & break on bar t against strictly pre-bar envelope [t-env_win : t]
        a_ok = np.isfinite(atr) & (atr > 0.0) & np.isfinite(env_sup) & np.isfinite(env_res)
        clv_s = np.where(np.isfinite(clv), clv, 0.0)
        eb_up = a_ok & (c > env_res + break_buf * atr)
        eb_dn = a_ok & (c < env_sup - break_buf * atr)
        env_break[eb_up & ~eb_dn] = 1
        env_break[eb_dn & ~eb_up] = -1

        et_up = a_ok & ~eb_dn & (l <= env_sup + 0.30 * atr) & (c > env_sup - 0.05 * atr) & (clv_s > 0.0)
        et_dn = a_ok & ~eb_up & (h >= env_res - 0.30 * atr) & (c < env_res + 0.05 * atr) & (clv_s < 0.0)
        env_touch[et_up & ~et_dn] = 1
        env_touch[et_dn & ~et_up] = -1

    out = df.copy()
    out["tl_touch"] = tl_touch
    out["tl_touch_cnt"] = tl_touch_cnt
    out["tl_break"] = tl_break
    out["tl_break_cnt"] = tl_break_cnt
    out["tl_fake"] = tl_fake
    out["tl_retest"] = tl_retest
    out["tl_sup_val"] = tl_sup_val
    out["tl_sup_next"] = tl_sup_next
    out["tl_sup_cnt"] = tl_sup_cnt
    out["tl_res_val"] = tl_res_val
    out["tl_res_next"] = tl_res_next
    out["tl_res_cnt"] = tl_res_cnt
    out["env_sup"] = env_sup
    out["env_sup_next"] = env_sup_next
    out["env_res"] = env_res
    out["env_res_next"] = env_res_next
    out["env_touch"] = env_touch
    out["env_break"] = env_break
    return out


def merge_h4_sr_tl_to_ltf(ltf: pd.DataFrame, h4: pd.DataFrame) -> pd.DataFrame:
    """Strictly causal backward asof join of closed H4 S/R & TL features onto LTF bars."""
    hs = h4[H4_MERGE_COLS].rename(columns={col: f"h_{col}" for col in H4_MERGE_COLS})
    merged = pd.merge_asof(
        ltf.sort_values("close_time"),
        hs.sort_values("h_close_time"),
        left_on="close_time",
        right_on="h_close_time",
        direction="backward",
    )
    ok = merged["h_close_time"].notna()
    assert bool((merged.loc[ok, "h_close_time"] <= merged.loc[ok, "close_time"]).all()), "H4->LTF LOOKAHEAD DETECTED!"
    return merged


def _self_test():
    import loop1_pvt_discovery as l1

    dmap = l1.load_daily_levels("GCE")
    df_full = l5.build_tf_frame("GCE", "H4", dmap)
    t0 = time.time()
    f_all = add_causal_trendlines(add_causal_sr_zones(df_full))
    dt_full = time.time() - t0

    df_5k = df_full.iloc[:5000].reset_index(drop=True)
    df_10k = df_full.iloc[:10000].reset_index(drop=True)
    r5 = add_causal_trendlines(add_causal_sr_zones(df_5k))
    r10 = add_causal_trendlines(add_causal_sr_zones(df_10k)).iloc[:5000].reset_index(drop=True)

    new_cols = [col for col in r5.columns if col.startswith(("sr_", "tl_", "env_"))]
    max_diff = 0.0
    bad_cols = []
    for col in new_cols:
        a = r5[col].to_numpy(dtype=np.float64)
        b = r10[col].to_numpy(dtype=np.float64)
        both_nan = np.isnan(a) & np.isnan(b)
        diff = np.where(both_nan, 0.0, np.abs(np.nan_to_num(a, nan=-999999.0) - np.nan_to_num(b, nan=-999999.0)))
        md = float(np.max(diff))
        if md > 0.0:
            bad_cols.append((col, md))
        max_diff = max(max_diff, md)

    if bad_cols:
        print(f"FAIL prefix invariance: {bad_cols}")
        sys.exit(1)

    print(f"CAUSALITY PREFIX-INVARIANCE PASS (max_diff={max_diff:.1f}) | {len(new_cols)} cols | GCE H4 ({len(f_all)} bars) in {dt_full:.2f}s")
    # Print non-zero event counts so we confirm features are richly populated
    for col in ("sr_touch", "sr_break", "sr_fake", "sr_retest", "tl_touch", "tl_break", "tl_fake", "tl_retest", "env_touch", "env_break"):
        nz = int((f_all[col] != 0).sum())
        pos = int((f_all[col] == 1).sum())
        neg = int((f_all[col] == -1).sum())
        print(f"  {col:<12}: total={nz:5d} (+1:{pos:4d}, -1:{neg:4d})")
    sr_ge2 = int((f_all["sr_touch_cnt"] >= 2).sum())
    sr_b_ge2 = int((f_all["sr_break_cnt"] >= 2).sum())
    tl_ge3 = int((f_all["tl_touch_cnt"] >= 3).sum())
    print(f"  counts: sr_touch(>=2)={sr_ge2}, sr_break(>=2)={sr_b_ge2}, tl_touch(>=3)={tl_ge3}")


if __name__ == "__main__":
    _self_test()
