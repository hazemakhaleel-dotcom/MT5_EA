#!/usr/bin/env python3
"""Phase 7 enhanced strictly causal sleeve simulator with session gates,
pre-entry SL risk cap, zero-look-ahead BE_LOCK & trailing stops, exact 2x-cost stress,
and H1-only selection scoring (zero H2 peeking).
Running directly executes the mandatory synthetic unit self-test."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt

SPECS = rt.SPECS
RT_FEE_USD = rt.RT_FEE_USD
SYMBOLS = rt.SYMBOLS


def _sess_ok(hhmm_val: int, sess: str) -> bool:
    if sess == "24H":
        return True
    if sess == "ACT":
        return 700 <= hhmm_val < 1800
    if sess == "EU_US":
        return 600 <= hhmm_val < 2000
    if sess == "US":
        return 1200 <= hhmm_val < 1800
    raise ValueError(f"Unknown session: {sess}")


def sim_sleeve(
    m: pd.DataFrame,
    sym: str,
    pair: str,
    sleeve: str,
    sid: str,
    sig_arr: np.ndarray,
    exit_kind: str,
    sl_dist_arr: np.ndarray,
    tp_dist_arr,
    max_hold: int,
    min_hold_fp: int = 1,
    sess: str = "24H",
    sl_cap_pct=None,
    be_trig_r=None,
    trail_dist_arr=None,
    start_idx: int = 205,
    return_trades: bool = False,
) -> dict:
    o = m["o"].to_numpy(dtype=np.float64)
    h = m["h"].to_numpy(dtype=np.float64)
    l = m["l"].to_numpy(dtype=np.float64)
    c = m["c"].to_numpy(dtype=np.float64)
    sma5 = m["sma5"].to_numpy(dtype=np.float64) if "sma5" in m.columns else np.full(len(c), np.nan)
    hsma20 = m["h_sma20"].to_numpy(dtype=np.float64) if "h_sma20" in m.columns else (
        m["sma20"].to_numpy(dtype=np.float64) if "sma20" in m.columns else np.full(len(c), np.nan)
    )
    hhmm = m["hhmm"].to_numpy(dtype=np.int32)
    times = m["time_str"].to_numpy()
    ct = m["close_time"].to_numpy()
    hct = m["h_close_time"].to_numpy() if "h_close_time" in m.columns else ct
    h1m = m["h1_mask"].to_numpy(dtype=bool)
    n = len(c)

    if n > start_idx + 1 and "open_time" in m.columns:
        span_yrs = max(1.0, (m["open_time"].iloc[-1] - m["open_time"].iloc[start_idx]).days / 365.25)
    else:
        span_yrs = 1.0

    dpp, tv, sp_usd, margin = SPECS[sym]
    base_cost = sp_usd + RT_FEE_USD
    start_bal = 5.0 * margin
    cap_usd = (sl_cap_pct * start_bal) if (sl_cap_pct is not None) else None

    eq = start_bal
    pk = start_bal
    mdd = 0.0
    bz, bm, bm_h1 = False, False, False

    pnls, pnls2, h1s, yrs = [], [], [], []
    tlog = [] if return_trades else None

    i = start_idx
    while i < n - 1:
        if sess != "24H" and not _sess_ok(int(hhmm[i]), sess):
            i += 1
            continue
        ddir = int(sig_arr[i])
        if ddir == 0:
            i += 1
            continue
        sl_dist = float(sl_dist_arr[i])
        if not np.isfinite(sl_dist) or sl_dist <= 0.0:
            i += 1
            continue
        if cap_usd is not None and (sl_dist * dpp > cap_usd):
            i += 1
            continue
        if pd.isna(hct[i]):
            i += 1
            continue

        tp_dist = float(tp_dist_arr[i]) if tp_dist_arr is not None else np.nan
        e_idx = i + 1
        epx = o[e_idx]
        cur_sl = epx - ddir * sl_dist
        sl_init = cur_sl
        tp_px = (epx + ddir * tp_dist) if (np.isfinite(tp_dist) and tp_dist > 0.0) else None
        be_px = epx + ddir * (base_cost / dpp)
        best_fav = epx
        sl_stage = 0  # 0=SL, 1=BE, 2=TRAIL
        is_h1_trade = bool(h1m[e_idx])

        stopped = False
        exit_idx = n - 1
        exit_px = c[n - 1]
        reason = "EOD"

        t = e_idx
        while t < n:
            # 1) Check current active SL FIRST (strictly pessimistic intrabar order)
            if ddir == 1 and l[t] <= cur_sl:
                exit_idx = t
                exit_px = o[t] if (t > e_idx and o[t] < cur_sl) else cur_sl
                reason = "SL" if sl_stage == 0 else ("BE" if sl_stage == 1 else "TRAIL")
                stopped = True
                break
            if ddir == -1 and h[t] >= cur_sl:
                exit_idx = t
                exit_px = o[t] if (t > e_idx and o[t] > cur_sl) else cur_sl
                reason = "SL" if sl_stage == 0 else ("BE" if sl_stage == 1 else "TRAIL")
                stopped = True
                break

            # 2) Track worst intrabar equity
            wpx = l[t] if ddir == 1 else h[t]
            weq = eq + ddir * (wpx - epx) * dpp - base_cost
            if pk - weq > mdd:
                mdd = pk - weq
            if not bz and weq <= 0.0:
                bz = True
            if not bm and weq < margin:
                bm = True
            if is_h1_trade and not bm_h1 and weq < margin:
                bm_h1 = True

            # 3) Check TP
            if tp_px is not None:
                if ddir == 1 and h[t] >= tp_px:
                    exit_idx = t
                    exit_px = o[t] if (t > e_idx and o[t] > tp_px) else tp_px
                    reason = "TP"
                    break
                if ddir == -1 and l[t] <= tp_px:
                    exit_idx = t
                    exit_px = o[t] if (t > e_idx and o[t] < tp_px) else tp_px
                    reason = "TP"
                    break

            # 4) Check exit_kind & max_hold
            held = t - e_idx + 1
            do_x = False
            if exit_kind == "FIRSTP":
                if held >= min_hold_fp and (ddir * (c[t] - epx) * dpp - base_cost > 0.0):
                    do_x, reason = True, "FIRST_P"
                elif held >= max_hold:
                    do_x, reason = True, f"MAXH_{max_hold}"
            elif exit_kind == "SMA5":
                if np.isfinite(sma5[t]) and ((ddir == 1 and c[t] >= sma5[t]) or (ddir == -1 and c[t] <= sma5[t])):
                    do_x, reason = True, "SMA5"
                elif held >= max_hold:
                    do_x, reason = True, f"MAXH_{max_hold}"
            elif exit_kind == "HSMA20":
                if np.isfinite(hsma20[t]) and ((ddir == 1 and c[t] >= hsma20[t]) or (ddir == -1 and c[t] <= hsma20[t])):
                    do_x, reason = True, "HSMA20"
                elif held >= max_hold:
                    do_x, reason = True, f"MAXH_{max_hold}"
            elif exit_kind in ("TP_SL", "FIXED", "TRAIL_ONLY"):
                if held >= max_hold:
                    do_x, reason = True, f"HOLD_{max_hold}"

            if t == n - 1:
                exit_idx, exit_px, reason = t, c[t], "EOD"
                break
            if do_x:
                exit_idx, exit_px = t + 1, o[t + 1]
                break

            # 5) STRICTLY CAUSAL post-close BE_LOCK & TRAIL update (takes effect ONLY on bar t+1!)
            if be_trig_r is not None or trail_dist_arr is not None:
                if ddir == 1:
                    if h[t] > best_fav:
                        best_fav = h[t]
                else:
                    if l[t] < best_fav:
                        best_fav = l[t]
                fav_move = ddir * (best_fav - epx)
                be_hit = (be_trig_r is None) or (fav_move >= be_trig_r * sl_dist)
                if be_trig_r is not None and be_hit:
                    if (ddir == 1 and be_px > cur_sl) or (ddir == -1 and be_px < cur_sl):
                        cur_sl = be_px
                        if sl_stage < 1:
                            sl_stage = 1
                if trail_dist_arr is not None and be_hit:
                    td = float(trail_dist_arr[t])
                    if np.isfinite(td) and td > 0.0:
                        cand = best_fav - ddir * td
                        if (ddir == 1 and cand > cur_sl) or (ddir == -1 and cand < cur_sl):
                            cur_sl = cand
                            sl_stage = 2

            t += 1

        cost = base_cost + (tv if stopped else 0.0)
        net = ddir * (exit_px - epx) * dpp - cost
        net2 = net - cost  # exact 2x all costs (spread + fee + SL slip)
        eq += net
        if eq > pk:
            pk = eq
        if pk - eq > mdd:
            mdd = pk - eq
        if not bz and eq <= 0.0:
            bz = True
        if not bm and eq < margin:
            bm = True
        if is_h1_trade and not bm_h1 and eq < margin:
            bm_h1 = True

        pnls.append(net)
        pnls2.append(net2)
        h1s.append(is_h1_trade)
        yrs.append(str(times[e_idx])[:4])
        if return_trades:
            tlog.append({
                "symbol": sym, "sleeve": sleeve, "pair": pair, "strategy_id": sid, "dir": ddir,
                "htf_close": str(hct[i])[:19], "ltf_close": str(ct[i])[:19],
                "entry_time": str(times[e_idx]), "exit_time": str(times[exit_idx]),
                "entry_px": epx, "exit_px": exit_px, "sl_init": sl_init,
                "cost": cost, "net": net, "net_2x": net2, "reason": reason,
            })
        i = exit_idx + 1 if stopped else exit_idx

    def _st(arr):
        if not arr:
            return 0, 0, 0.0, 0.0, 0.0
        a = np.asarray(arr, dtype=np.float64)
        return len(a), int(np.sum(a > 0.0)), float(np.sum(a)), float(np.sum(a[a > 0.0])), float(-np.sum(a[a < 0.0]))

    tr_n, w_n, net_f, gp_f, gl_f = _st(pnls)
    _, _, _, gp_2, gl_2 = _st(pnls2)
    tr_1, _, net_1, gp_1, gl_1 = _st([p for p, f in zip(pnls, h1s) if f])
    tr_2, _, net_2, gp_2h, gl_2h = _st([p for p, f in zip(pnls, h1s) if not f])
    _, _, net_ex, gp_ex, gl_ex = _st([p for p, y in zip(pnls, yrs) if y < "2026"])
    _, _, net_ox, gp_ox, gl_ox = _st([p for p, f, y in zip(pnls, h1s, yrs) if (not f) and (y < "2026")])

    out = {
        "sleeve": sleeve, "pair": pair, "strategy_id": sid, "symbol": sym,
        "trades": tr_n, "wins": w_n, "tr_yr": tr_n / span_yrs,
        "net_full": net_f, "gp_full": gp_f, "gl_full": gl_f,
        "gp_2x": gp_2, "gl_2x": gl_2,
        "tr_h1": tr_1, "net_h1": net_1, "gp_h1": gp_1, "gl_h1": gl_1,
        "tr_h2": tr_2, "net_h2": net_2, "gp_h2": gp_2h, "gl_h2": gl_2h,
        "net_ex26": net_ex, "gp_ex26": gp_ex, "gl_ex26": gl_ex,
        "net_oos_22_25": net_ox, "gp_ox": gp_ox, "gl_ox": gl_ox,
        "mdd_usd": mdd, "surv_margin": int(not bm), "surv_h1": int(not bm_h1), "surv_zero": int(not bz),
    }
    if return_trades:
        out["trades_log"] = tlog
    return out


def agg_sleeve(df: pd.DataFrame, scope: str = "ALL8") -> pd.DataFrame:
    out = []
    for (slv, pair, sid), g in df.groupby(["sleeve", "pair", "strategy_id"], sort=False):
        tr = int(g["trades"].sum())
        tr_yr = float(g["tr_yr"].sum())
        n_s = len(g)
        gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
        gp2x, gl2x = float(g["gp_2x"].sum()), float(g["gl_2x"].sum())
        gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
        gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
        gpx, glx = float(g["gp_ex26"].sum()), float(g["gl_ex26"].sum())
        gpox, glox = float(g["gp_ox"].sum()), float(g["gl_ox"].sum())

        pf_h1 = (gp1 / gl1) if gl1 > 0 else 0.0
        syms_h1_prof = int((g["net_h1"] > 0).sum())
        syms_h1_surv = int(g["surv_h1"].sum())
        h1_score = pf_h1 * (0.5 + 0.5 * syms_h1_prof / max(n_s, 1)) * (0.5 + 0.5 * syms_h1_surv / max(n_s, 1))

        out.append({
            "scope": scope, "sleeve": slv, "pair": pair, "strategy_id": sid,
            "trades": tr, "tr_yr": round(tr_yr, 1), "tr_yr_sym": round(tr_yr / max(n_s, 1), 1),
            "tr_h1": int(g["tr_h1"].sum()), "tr_h2": int(g["tr_h2"].sum()),
            "wr_pct": round(100.0 * int(g["wins"].sum()) / max(tr, 1), 1),
            "h1_score": round(h1_score, 3),
            "pf_h1": round(pf_h1, 3),
            "pf_h2_oos": round(gp2 / gl2, 3) if gl2 > 0 else 0.0,
            "pf_oos_22_25": round(gpox / glox, 3) if glox > 0 else 0.0,
            "pf_ex26": round(gpx / glx, 3) if glx > 0 else 0.0,
            "pf_full": round(gp / gl, 3) if gl > 0 else 0.0,
            "pf_2x": round(gp2x / gl2x, 3) if gl2x > 0 else 0.0,
            "net_full": round(float(g["net_full"].sum()), 0),
            "net_h1": round(float(g["net_h1"].sum()), 0),
            "net_h2_oos": round(float(g["net_h2"].sum()), 0),
            "net_ex26": round(float(g["net_ex26"].sum()), 0),
            "syms_h1_prof": syms_h1_prof,
            "syms_prof": int((g["net_full"] > 0).sum()),
            "syms_both": int(((g["net_h1"] > 0) & (g["net_h2"] > 0)).sum()),
            "syms_surv": int(g["surv_margin"].sum()),
            "n_syms": n_s,
        })
    return pd.DataFrame(out)


def _self_test():
    # Build synthetic GCE bar series: test SL-before-BE, BE activation on t+1, TRAIL tightening, and sl_cap
    ts = pd.date_range("2020-01-01", periods=10, freq="h")
    df = pd.DataFrame({
        "open_time": ts, "close_time": ts + pd.Timedelta(hours=1),
        "time_str": [x.strftime("%Y-%m-%d %H:%M:%S") for x in ts],
        "hhmm": [1000] * 10, "h1_mask": [True] * 10,
        "o": [100.0, 100.0, 105.0, 102.0, 100.0, 100.0, 110.0, 112.0, 108.0, 108.0],
        "h": [100.0, 120.0, 106.0, 103.0, 100.0, 115.0, 120.0, 113.0, 109.0, 109.0],
        "l": [100.0,  89.0, 104.0, 101.0, 100.0,  99.0, 109.0, 105.0, 107.0, 107.0],
        "c": [100.0, 102.0, 105.0, 102.0, 100.0, 110.0, 111.0, 106.0, 108.0, 108.0],
    })
    sig = np.zeros(10, dtype=np.int8)
    sig[0] = 1
    sl_d = np.full(10, 10.0)  # GCE dpp=100 -> $1,000 SL

    # Test (a): bar 1 hits BOTH h=120 (>= +1R BE trigger) AND l=89 (<= SL 90) -> MUST stop at SL 90 first!
    r1 = sim_sleeve(df, "GCE", "H1", "T", "t1", sig, "FIXED", sl_d, None, 5, be_trig_r=1.0, start_idx=0, return_trades=True)
    t1 = r1["trades_log"][0]
    assert t1["reason"] == "SL" and abs(t1["exit_px"] - 90.0) < 1e-9, f"FAIL (a): {t1}"

    # Test (b): signal at bar 4 -> entry at bar 5 o=100, h=115 (+1.5R, l=99>90) arms BE=100.1225 AND TRAIL=115-5=110;
    # bar 6 o=110 l=109 <= 110 -> stops at 110.0 as TRAIL!
    sig2 = np.zeros(10, dtype=np.int8)
    sig2[4] = 1
    r2 = sim_sleeve(df, "GCE", "H1", "T", "t2", sig2, "FIXED", sl_d, None, 5, be_trig_r=1.0,
                    trail_dist_arr=np.full(10, 5.0), start_idx=0, return_trades=True)
    t2 = r2["trades_log"][0]
    assert t2["reason"] == "TRAIL" and abs(t2["exit_px"] - 110.0) < 1e-9, f"FAIL (b): {t2}"

    # Test (c): BE_LOCK only -> bar 7 l=99 would hit BE=100.1225 if lowered; test l=100.0 stops as BE!
    df_be = df.copy()
    df_be.loc[6, "l"] = 100.0
    r3 = sim_sleeve(df_be, "GCE", "H1", "T", "t3", sig2, "FIXED", sl_d, None, 5, be_trig_r=1.0, start_idx=0, return_trades=True)
    t3 = r3["trades_log"][0]
    exp_be = 100.0 + (SPECS["GCE"][2] + RT_FEE_USD) / SPECS["GCE"][0]
    assert t3["reason"] == "BE" and abs(t3["exit_px"] - exp_be) < 1e-9, f"FAIL (c): {t3}"

    # Test (d): sl_cap_pct skips oversized SL (GCE 5x=$30,340, 10%=$3,034; sl_d=50 -> $5,000 > $3,034!)
    r4 = sim_sleeve(df, "GCE", "H1", "T", "t4", sig, "FIXED", np.full(10, 50.0), None, 5, sl_cap_pct=0.10, start_idx=0)
    assert r4["trades"] == 0, f"FAIL (d): expected 0 trades, got {r4['trades']}"

    # Test (e): exact math err == 0.0 across all synthetic trades
    for rr in (r1, r2, r3):
        for t in rr["trades_log"]:
            err = abs(t["dir"] * (t["exit_px"] - t["entry_px"]) * SPECS["GCE"][0] - t["cost"] - t["net"])
            assert err == 0.0, f"FAIL (e) math err={err}"

    print("OPT_ENGINE SELF-TEST PASS (SL-before-BE, causal TRAIL, BE lock, sl_cap_pct, max_math_err=0.00000000)")


if __name__ == "__main__":
    _self_test()
