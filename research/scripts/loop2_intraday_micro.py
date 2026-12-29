#!/usr/bin/env python3
"""Loop 2: Rigorous M5/M15 US-session microstructure test comparing MKT_RETAIL vs LMT_CONSERV vs LMT_PROP."""
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
SPECS = rt.SPECS
FOCUS4 = ["GCE", "SIE", "CLE", "CPE"]

TICK_SIZE = {
    "GCE": 0.1, "SIE": 0.005, "CLE": 0.01, "NGE": 0.001,
    "CPE": 0.0005, "PLE": 0.1, "ZSE": 0.25, "ZCE": 0.25,
}

# Cost models: (name, rt_fee, is_limit_mode)
COST_MODELS = [
    ("MKT_RETAIL", 4.50, False),
    ("LMT_CONSERV", 4.50, True),
    ("LMT_PROP", 1.50, True),
]


def load_l2_tf(sym: str, tf: str, dmap: pd.DataFrame) -> dict:
    d = l1.load_tf(sym, tf, dmap)
    # Add intraday VWAP & prev_vah/val
    df_extra = dmap.set_index("date")[["prev_vah", "prev_val"]]
    dates = d["dates"]
    d["prev_vah"] = np.array([df_extra.at[dt, "prev_vah"] if dt in df_extra.index else np.nan for dt in dates], dtype=np.float64)
    d["prev_val"] = np.array([df_extra.at[dt, "prev_val"] if dt in df_extra.index else np.nan for dt in dates], dtype=np.float64)

    # Expanding daily VWAP using real_volume
    tp = (d["h"] + d["l"] + d["c"]) / 3.0
    v = np.maximum(d["v"], 0.0)
    vwap = np.full(d["n"], np.nan)
    chg = np.flatnonzero(dates[1:] != dates[:-1]) + 1
    starts = np.concatenate(([0], chg))
    ends = np.concatenate((chg, [d["n"]]))
    ds = list(zip(starts.tolist(), ends.tolist()))
    for s, e in ds:
        cv = np.cumsum(v[s:e])
        cpv = np.cumsum(tp[s:e] * v[s:e])
        ok = cv > 0
        vwap[s:e] = np.where(ok, cpv / np.where(ok, cv, 1.0), np.nan)
    d["vwap"] = vwap
    d["day_slices"] = ds
    d["flat_hhmm"] = 1815 if sym in ("ZSE", "ZCE") else 1830
    return d


def sim_micro(d: dict, sid: str, fam: str, sig_arr: np.ndarray,
              sl_atr_mult: float, tp_atr_mult: float, max_hold_bars: int,
              cost_model: tuple, limit_offset_atr: float = 0.0,
              limit_wait_bars: int = 3, max_per_day: int = 2,
              target_array: np.ndarray = None,
              custom_limit_px: np.ndarray = None,
              return_ex26: bool = True) -> dict:
    """Strict causal intraday simulator with conservative passive-limit through-fills."""
    cm_name, rt_fee, is_lmt = cost_model
    sym, tf = d["symbol"], d["tf"]
    o, h, l, c, atr, times, hhmm, h1m = (
        d["o"], d["h"], d["l"], d["c"], d["atr"], d["times"], d["hhmm"], d["h1_mask"]
    )
    flat_hh = d["flat_hhmm"]
    dpp, tv, sp_usd, margin = SPECS[sym]
    tsz = TICK_SIZE[sym]
    start_bal = 5.0 * margin

    eq = start_bal
    pk = start_bal
    min_eq = start_bal
    mdd = 0.0
    bz, bm = False, False
    pnls, h1s, yrs = [], [], []
    filled_cnt = 0
    signal_cnt = 0
    sl_hits = 0

    for s, e in d["day_slices"]:
        hm = hhmm[s:e]
        last_t = e - 1
        while last_t > s and hhmm[last_t] > flat_hh:
            last_t -= 1
        day_trades = 0
        i = s
        while i < last_t and day_trades < max_per_day:
            if not (1300 <= hhmm[i] < 1715):
                i += 1
                continue
            ddir = int(sig_arr[i])
            if ddir == 0 or not np.isfinite(atr[i]) or atr[i] <= 0:
                i += 1
                continue
            signal_cnt += 1
            atr_sig = atr[i]

            # Entry phase
            filled = False
            e_idx = i + 1
            entry_px = o[e_idx]
            if not is_lmt:
                filled = True
                entry_px = o[e_idx]
            else:
                if custom_limit_px is not None and np.isfinite(custom_limit_px[i]):
                    lmt_px = custom_limit_px[i]
                else:
                    lmt_px = c[i] - ddir * limit_offset_atr * atr_sig
                # Only rest valid passive order (not already marketable)
                w_end = min(i + limit_wait_bars, last_t - 1)
                for wk in range(i + 1, w_end + 1):
                    # Strict THROUGH-FILL (by 1 full tick) for realism: zero fake touch fills!
                    if ddir == 1 and l[wk] <= lmt_px - tsz:
                        filled = True
                        e_idx = wk
                        entry_px = min(o[wk], lmt_px)
                        break
                    if ddir == -1 and h[wk] >= lmt_px + tsz:
                        filled = True
                        e_idx = wk
                        entry_px = max(o[wk], lmt_px)
                        break
                if not filled:
                    i = w_end + 1
                    continue

            filled_cnt += 1
            day_trades += 1
            sl_px = entry_px - ddir * sl_atr_mult * atr_sig if sl_atr_mult > 0 else None
            if target_array is not None and np.isfinite(target_array[i]) and ddir * (target_array[i] - entry_px) > 0:
                tp_px = target_array[i]
            elif tp_atr_mult > 0:
                tp_px = entry_px + ddir * tp_atr_mult * atr_sig
            else:
                tp_px = None

            end_t = min(e_idx + max_hold_bars - 1, last_t) if max_hold_bars > 0 else last_t
            exit_px = c[end_t]
            exit_t = end_t
            exit_kind = "EOD"

            for t in range(e_idx, end_t + 1):
                # 1) SL ALWAYS checked FIRST (even on limit-fill bar — pessimistic!)
                if sl_px is not None:
                    if ddir == 1 and l[t] <= sl_px:
                        exit_px = o[t] if (t > e_idx and o[t] < sl_px) else sl_px
                        exit_t, exit_kind = t, "SL"
                        break
                    if ddir == -1 and h[t] >= sl_px:
                        exit_px = o[t] if (t > e_idx and o[t] > sl_px) else sl_px
                        exit_t, exit_kind = t, "SL"
                        break

                # MTM check
                wpx = l[t] if ddir == 1 else h[t]
                weq = eq + ddir * (wpx - entry_px) * dpp - (rt_fee if is_lmt else (sp_usd + rt_fee))
                if weq < min_eq:
                    min_eq = weq
                if pk - weq > mdd:
                    mdd = pk - weq
                if not bz and weq <= 0:
                    bz = True
                if not bm and weq < margin:
                    bm = True

                # 2) TP check (strict through-fill by 1 tick for passive limit TP!)
                if tp_px is not None:
                    if is_lmt:
                        if ddir == 1 and h[t] >= tp_px + tsz:
                            exit_px, exit_t, exit_kind = tp_px, t, "TP_LMT"
                            break
                        if ddir == -1 and l[t] <= tp_px - tsz:
                            exit_px, exit_t, exit_kind = tp_px, t, "TP_LMT"
                            break
                    else:
                        if ddir == 1 and h[t] >= tp_px:
                            exit_px, exit_t, exit_kind = (o[t] if (t > e_idx and o[t] > tp_px) else tp_px), t, "TP_MKT"
                            break
                        if ddir == -1 and l[t] <= tp_px:
                            exit_px, exit_t, exit_kind = (o[t] if (t > e_idx and o[t] < tp_px) else tp_px), t, "TP_MKT"
                            break

                if t == end_t:
                    exit_px, exit_t, exit_kind = c[t], t, "TIME"

            # Realistic execution cost per leg
            if is_lmt:
                if exit_kind == "TP_LMT":
                    cost = rt_fee                         # limit entry + limit TP = 0 spread!
                elif exit_kind == "SL":
                    cost = rt_fee + sp_usd + tv           # limit entry (0) + market SL (full spread + 1 tick slip)
                else:
                    cost = rt_fee + 0.5 * sp_usd          # limit entry (0) + time/EOD market close (half-spread)
            else:
                cost = rt_fee + sp_usd + (tv if exit_kind == "SL" else 0.0)

            if exit_kind == "SL":
                sl_hits += 1
            net = ddir * (exit_px - entry_px) * dpp - cost
            eq += net
            if eq > pk:
                pk = eq
            if eq < min_eq:
                min_eq = eq
            if pk - eq > mdd:
                mdd = pk - eq
            if not bz and eq <= 0:
                bz = True
            if not bm and eq < margin:
                bm = True
            pnls.append(net)
            h1s.append(bool(h1m[e_idx]))
            yrs.append(times[e_idx][:4])
            i = exit_t + 1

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

    return {
        "family": fam, "strategy_id": sid, "tf": tf, "cost_model": cm_name, "symbol": sym,
        "signals": signal_cnt, "trades": tr_n, "fill_pct": round(100.0 * filled_cnt / max(signal_cnt, 1), 1),
        "wins": w_n, "win_rate_pct": round(100.0 * w_n / tr_n, 2) if tr_n else 0.0,
        "sl_hits": sl_hits,
        "net_full": round(net_f, 2), "gp_full": round(gp_f, 2), "gl_full": round(gl_f, 2), "pf_full": round(pf_f, 4),
        "net_h1": round(net_1, 2), "gp_h1": round(gp_1, 2), "gl_h1": round(gl_1, 2), "pf_h1": round(pf_1, 4),
        "net_h2": round(net_2, 2), "gp_h2": round(gp_2, 2), "gl_h2": round(gl_2, 2), "pf_h2": round(pf_2, 4),
        "net_ex26": round(net_ex, 2), "gp_ex26": round(gp_ex, 2), "gl_ex26": round(gl_ex, 2), "pf_ex26": round(pf_ex, 4),
        "max_dd_usd": round(mdd, 2), "dd_to_5x": round(mdd / start_bal, 3),
        "surv_margin": int(not bm), "surv_zero": int(not bz),
    }


def main():
    t0 = time.time()
    dmaps = {sym: l1.load_daily_levels(sym) for sym in SYMBOLS}
    rows = []

    for tf in ("M5", "M15"):
        t_tf = time.time()
        data = {sym: load_l2_tf(sym, tf, dmaps[sym]) for sym in SYMBOLS}
        for sym in SYMBOLS:
            d = data[sym]
            h, l, c, atr, vr, clv, br = d["h"], d["l"], d["c"], d["atr"], d["vol_ratio"], d["clv"], d["body_ratio"]

            # 1) BO20_LOWVOL_FADE (Loop 1 #1 multi-TF discovery!)
            bo_up = np.isfinite(d["hi20"]) & (c > d["hi20"])
            bo_dn = np.isfinite(d["lo20"]) & (c < d["lo20"])
            bo_raw = np.where(bo_up, 1, np.where(bo_dn, -1, 0)).astype(np.int8)
            s_lv = np.where(np.isfinite(vr) & (vr <= 0.8), -bo_raw, 0).astype(np.int8)
            # 2) SWEEP_ONHL & SWEEP_PDHL (with/without vol_ratio >= 1.3)
            def sw(hi_lv, lo_lv, mvr=0.0):
                ut = np.isfinite(hi_lv) & (h > hi_lv) & (c < hi_lv)
                dt = np.isfinite(lo_lv) & (l < lo_lv) & (c > lo_lv)
                arr = np.where(dt & ~ut, 1, np.where(ut & ~dt, -1, 0)).astype(np.int8)
                if mvr > 0:
                    arr = np.where(np.isfinite(vr) & (vr >= mvr), arr, 0).astype(np.int8)
                return arr

            s_sw_on = sw(d["onh"], d["onl"], 1.3)
            s_sw_pd = sw(d["pdh"], d["pdl"], 1.3)

            # 3) VPOC Value-Area Fade (limit resting at prev_VAH/prev_VAL when approached)
            pva_h, pva_l, p_vpoc = d["prev_vah"], d["prev_val"], d["prev_vpoc"]
            s_va = np.zeros(d["n"], np.int8)
            lmt_va = np.full(d["n"], np.nan)
            near_l = np.isfinite(pva_l) & np.isfinite(atr) & (l <= pva_l + 0.5 * atr) & (c > pva_l)
            near_h = np.isfinite(pva_h) & np.isfinite(atr) & (h >= pva_h - 0.5 * atr) & (c < pva_h)
            s_va[near_l & ~near_h] = 1
            lmt_va[near_l & ~near_h] = pva_l[near_l & ~near_h]
            s_va[near_h & ~near_l] = -1
            lmt_va[near_h & ~near_l] = pva_h[near_h & ~near_l]

            # 4) Wyckoff Absorption Fade stretched from VWAP
            vw = d["vwap"]
            abs_b = np.isfinite(vr) & (vr >= 2.0) & (br <= 0.35) & (clv >= 0.3) & (d["ret3"] < 0) & np.isfinite(vw) & (c < vw)
            abs_s = np.isfinite(vr) & (vr >= 2.0) & (br <= 0.35) & (clv <= -0.3) & (d["ret3"] > 0) & np.isfinite(vw) & (c > vw)
            s_abs = np.where(abs_b, 1, np.where(abs_s, -1, 0)).astype(np.int8)

            # 5) Volume Climax Fade (from Loop 1 M15/M5 sign)
            rng = h - l
            cu = np.isfinite(vr) & (vr >= 2.5) & np.isfinite(atr) & (rng >= 1.8 * atr) & (clv >= 0.5)
            cd = np.isfinite(vr) & (vr >= 2.5) & np.isfinite(atr) & (rng >= 1.8 * atr) & (clv <= -0.5)
            s_clm = np.where(cu, -1, np.where(cd, 1, 0)).astype(np.int8)

            configs = [
                ("L2_BO_LV", "BO20_LV_FADE_TP1.5_SL1.5", s_lv, 1.5, 1.5, 6, 0.1, None, None),
                ("L2_BO_LV", "BO20_LV_FADE_TP2_SL1.5", s_lv, 1.5, 2.0, 8, 0.1, None, None),
                ("L2_BO_LV", "BO20_LV_FADE_TIME5_SL2", s_lv, 2.0, 0.0, 5, 0.1, None, None),
                ("L2_SWEEP", "SWEEP_ONHL_VR1.3_TP1.5", s_sw_on, 1.5, 1.5, 8, 0.1, None, None),
                ("L2_SWEEP", "SWEEP_PDHL_VR1.3_TP1.5", s_sw_pd, 1.5, 1.5, 8, 0.1, None, None),
                ("L2_VPOC",  "VPOC_VAHVAL_TO_POC", s_va, 1.5, 0.0, 12, 0.0, p_vpoc, lmt_va),
                ("L2_ABSORB","WYCKOFF_ABS_TO_VWAP", s_abs, 1.5, 0.0, 10, 0.1, vw, None),
                ("L2_CLIMAX","VOL_CLIMAX_FADE_TP1.5", s_clm, 1.5, 1.5, 6, 0.1, None, None),
            ]
            for fam, sid, sarr, slm, tpm, mh, loff, tarr, clmt in configs:
                for cm in COST_MODELS:
                    rows.append(sim_micro(d, sid, fam, sarr, slm, tpm, mh, cm, loff, 3, 2, tarr, clmt))

        # 6) Cross-Asset Lead-Lag (GCE -> SIE and GCE -> PLE, exact Loop 1 discovery!)
        gce_d = data["GCE"]
        gce_r1 = np.full(gce_d["n"], np.nan)
        gce_r1[1:] = (gce_d["c"][1:] - gce_d["c"][:-1]) / np.where(gce_d["atr"][1:] > 0, gce_d["atr"][1:], np.nan)
        gce_map = pd.DataFrame({"time": gce_d["times"], "r1_gce": gce_r1})
        for foll in ("SIE", "PLE"):
            fd = data[foll]
            m = pd.DataFrame({"time": fd["times"]}).merge(gce_map, on="time", how="left")
            r1g = m["r1_gce"].to_numpy()
            s_ll = np.where(np.isfinite(r1g) & (np.abs(r1g) >= 1.5), np.sign(r1g), 0).astype(np.int8)
            for tpm, mh, tag in ((1.5, 6, "TP1.5"), (0.0, 5, "TIME5")):
                sid = f"LEAD_GCE->{foll}_{tag}"
                for cm in COST_MODELS:
                    rows.append(sim_micro(fd, sid, "L2_LEADLAG", s_ll, 1.5, tpm, mh, cm, 0.1, 2, 3))

        print(f"Loop 2 TF {tf} done in {time.time()-t_tf:.1f}s", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "loop2_intraday_micro_per_symbol.csv", index=False)

    def build_summary(sub_df: pd.DataFrame, scope_tag: str) -> pd.DataFrame:
        out = []
        for (fam, sid, tf, cm), g in sub_df.groupby(["family", "strategy_id", "tf", "cost_model"], sort=False):
            tr = int(g["trades"].sum())
            gp, gl = float(g["gp_full"].sum()), float(g["gl_full"].sum())
            gp1, gl1 = float(g["gp_h1"].sum()), float(g["gl_h1"].sum())
            gp2, gl2 = float(g["gp_h2"].sum()), float(g["gl_h2"].sum())
            gpx, glx = float(g["gp_ex26"].sum()), float(g["gl_ex26"].sum())
            out.append({
                "scope": scope_tag, "family": fam, "strategy_id": sid, "tf": tf, "cost_model": cm,
                "trades": tr, "fill_pct": round(float(g["fill_pct"].mean()), 1),
                "wr_pct": round(100.0 * int(g["wins"].sum()) / max(tr, 1), 2),
                "pf_full": round(gp / gl, 3) if gl > 0 else 0.0,
                "pf_h1": round(gp1 / gl1, 3) if gl1 > 0 else 0.0,
                "pf_h2": round(gp2 / gl2, 3) if gl2 > 0 else 0.0,
                "pf_ex26": round(gpx / glx, 3) if glx > 0 else 0.0,
                "net_full": round(float(g["net_full"].sum()), 0),
                "net_h1": round(float(g["net_h1"].sum()), 0),
                "net_h2": round(float(g["net_h2"].sum()), 0),
                "syms_prof": int((g["net_full"] > 0).sum()),
                "syms_surv": int(g["surv_margin"].sum()),
                "tot_syms": len(g),
            })
        return pd.DataFrame(out)

    s_all = build_summary(df, "ALL8")
    s_f4 = build_summary(df[df["symbol"].isin(FOCUS4)], "FOCUS4")
    sdf = pd.concat([s_all, s_f4], ignore_index=True)
    sdf.to_csv(OUT_DIR / "loop2_intraday_micro_summary.csv", index=False)

    print(f"\n=== LOOP 2 COMPLETE in {time.time()-t0:.1f}s ===")
    cols = ["scope", "tf", "cost_model", "strategy_id", "trades", "fill_pct", "wr_pct",
            "pf_full", "pf_h1", "pf_h2", "pf_ex26", "net_full", "syms_prof", "syms_surv", "tot_syms"]
    for scope_t in ("FOCUS4", "ALL8"):
        sub = sdf[sdf["scope"] == scope_t].copy()
        surv = sub[(sub["net_h1"] > 0) & (sub["net_h2"] > 0) & (sub["trades"] >= 100)]
        print(f"\n--- {scope_t}: BOTH H1 & H2 POSITIVE = {len(surv)} / {len(sub)} ---")
        if len(surv):
            print(surv.sort_values(["pf_ex26", "pf_full"], ascending=False).head(20)[cols].to_string(index=False))
        else:
            print("(NONE — showing top 10 by pf_full)")
            print(sub.sort_values("pf_full", ascending=False).head(10)[cols].to_string(index=False))

    print("\n--- DIRECT COMPARISON: MKT_RETAIL vs LMT_CONSERV vs LMT_PROP (BEST 6 STRATEGIES, FOCUS4) ---")
    f4 = sdf[sdf["scope"] == "FOCUS4"]
    top_keys = f4[f4["cost_model"] == "LMT_PROP"].sort_values("pf_full", ascending=False).head(6)[["tf", "strategy_id"]]
    comp = f4.merge(top_keys, on=["tf", "strategy_id"]).sort_values(["strategy_id", "tf", "cost_model"])
    print(comp[cols].to_string(index=False))


if __name__ == "__main__":
    main()
