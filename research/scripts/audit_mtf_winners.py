#!/usr/bin/env python3
"""Deep audit of Phase 5 Loop 4 & Loop 5 winners:
1) Zero HTF look-ahead timestamp proof & cost err=0.0
2) Year-by-year, 2x-cost stress, Long vs Short, worst trade, per-symbol 5x survival, <=15%/25% SL cap
3) Parameter plateau check on D1->H1 SN_DRSI15_L_TP15D_SL075D
4) Cross-TF portfolio correlation matrix + Micro-futures sizing view."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt
import loop1_pvt_discovery as l1
import loop3_pvt_composite as l3
import loop5_mtf_study as l5
import explore_swing as es
import audit_all_winners as aw

OUT_DIR = rt.OUT_DIR
SYMBOLS = rt.SYMBOLS
FOCUS4 = ["GCE", "SIE", "CLE", "CPE"]
SPECS = rt.SPECS
# Micro contract multipliers relative to full-size contract (for capital sizing view only)
MICRO_DIV = {"GCE": 10.0, "SIE": 5.0, "CLE": 10.0, "CPE": 10.0, "NGE": 10.0, "PLE": 1.0, "ZSE": 5.0, "ZCE": 5.0}
MICRO_SYM = {"GCE": "MGC", "SIE": "SIL", "CLE": "MCL", "CPE": "MHG", "NGE": "MNG", "PLE": "PLE*", "ZSE": "MZSE*", "ZCE": "MZCE*"}


def run_mtf_cfg(frames, htf_n, ltf_n, cfg_name, syms=SYMBOLS):
    pair = f"{htf_n}->{ltf_n}"
    logs = []
    bars_per_day = int(1440 / l5.TF_MINUTES[ltf_n])
    min_fp = max(1, int(4 * 60 / l5.TF_MINUTES[ltf_n]))
    for sym in syms:
        m = l5.merge_htf_to_ltf(frames[ltf_n][sym], frames[htf_n][sym])
        c, l, h, atr = m["c"].to_numpy(), m["l"].to_numpy(), m["h"].to_numpy(), m["atr"].to_numpy()
        hc, hsma200, hatr, hrsi = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy(), m["h_rsi2"].to_numpy()
        her, hpvt = m["h_er20"].to_numpy(), m["h_pvt_eq"].to_numpy()
        hk15_lo, hk15_hi = m["h_kelt15_lo"].to_numpy(), m["h_kelt15_hi"].to_numpy()
        lclv, lph, lpl = m["clv"].to_numpy(), m["prev_h"].to_numpy(), m["prev_l"].to_numpy()
        l_bo_hv, l_bo_lv = m["bo_hv"].to_numpy(), m["bo_lv_fade"].to_numpy()
        htf_up = np.isfinite(hsma200) & (hc > hsma200)
        htf_dn = np.isfinite(hsma200) & (hc < hsma200)
        turn_up = (c > lph) & (lclv > 0.2)
        turn_dn = (c < lpl) & (lclv < -0.2)
        sig = np.zeros(len(c), np.int8)

        if cfg_name == "DRSI15_L_TP15D":
            sig[htf_up & np.isfinite(hrsi) & (hrsi < 15) & turn_up] = 1
            res = l5.sim_mtf(m, sym, pair, "MTF2", cfg_name, sig, "TP_SL", 0.75 * hatr, 1.5 * hatr, 2 * bars_per_day, 1, True, True)
        elif cfg_name == "DKELT15_L_FP":
            sig[htf_up & np.isfinite(hk15_lo) & (hc < hk15_lo) & turn_up] = 1
            res = l5.sim_mtf(m, sym, pair, "MTF2", cfg_name, sig, "FIRSTP", 3.0 * atr, None, 2 * bars_per_day, min_fp, True, True)
        elif cfg_name == "DPVT45_B_FP":
            sig[np.isfinite(hpvt) & (hpvt >= 45) & turn_up] = 1
            sig[np.isfinite(hpvt) & (hpvt <= -45) & turn_dn] = -1
            res = l5.sim_mtf(m, sym, pair, "MTF2", cfg_name, sig, "FIRSTP", 3.0 * atr, None, 2 * bars_per_day, min_fp, True, True)
        elif cfg_name == "REG_BO_TP2":
            tr_reg = np.isfinite(her) & (her >= 0.25)
            ch_reg = np.isfinite(her) & (her < 0.20)
            sig[tr_reg & htf_up & (l_bo_hv == 1)] = 1
            sig[tr_reg & htf_dn & (l_bo_hv == -1)] = -1
            sig[ch_reg & (l_bo_lv != 0)] = l_bo_lv[ch_reg & (l_bo_lv != 0)]
            res = l5.sim_mtf(m, sym, pair, "MTF6", cfg_name, sig, "TP_SL", 1.5 * atr, 2.0 * atr, bars_per_day, 1, False, True)
        else:
            raise KeyError(cfg_name)
        logs.extend(res["trades_log"])
    return pd.DataFrame(logs)


def main():
    dmaps = {s: l1.load_daily_levels(s) for s in SYMBOLS}
    frames = {tf: {s: l5.build_tf_frame(s, tf, dmaps[s]) for s in SYMBOLS} for tf in ("D1", "H4", "H1", "M30")}

    targets = [
        ("D1->H1_DRSI15", "D1", "H1", "DRSI15_L_TP15D", SYMBOLS),
        ("D1->M30_DRSI15", "D1", "M30", "DRSI15_L_TP15D", SYMBOLS),
        ("D1->M30_DKELT_FP", "D1", "M30", "DKELT15_L_FP", FOCUS4),
        ("D1->H1_DPVT45_B", "D1", "H1", "DPVT45_B_FP", FOCUS4),
        ("D1->H4_REG_BO", "D1", "H4", "REG_BO_TP2", FOCUS4),
    ]

    tdfs = {}
    print("=== 1. STRICT ZERO HTF LOOK-AHEAD & EXACT MATH SPOT-CHECKS ===")
    for lbl, htf_n, ltf_n, cname, syms in targets:
        df = run_mtf_cfg(frames, htf_n, ltf_n, cname, syms)
        tdfs[lbl] = df
        # Hard assertion across ALL trades!
        bad_ts = int((df["htf_close"] > df["ltf_close"]).sum()) + int((df["ltf_close"] > df["entry_time"]).sum())
        max_err = max(
            abs(t["dir"] * (t["exit_px"] - t["entry_px"]) * SPECS[t["symbol"]][0] - t["cost"] - t["net"])
            for _, t in df.iterrows()
        )
        print(f"\n[{lbl}] trades={len(df)} | bad_timestamps={bad_ts} | max_math_err={max_err:.8f}")
        for sym in ("GCE", "CLE"):
            for _, t in df[df["symbol"] == sym].head(3).iterrows():
                print(f"  {sym} d={t['dir']:+d} htf_c={t['htf_close']} <= ltf_c={t['ltf_close']} <= en={t['entry_time'][:16]}@{t['entry_px']:.4f} "
                      f"-> ex={t['exit_time'][:16]}@{t['exit_px']:.4f} {t['reason']:<7} net={t['net']:>9,.2f}")

    print("\n=== 2. FULL DURABILITY & 2x COST & RISK-CAP AUDIT ===")
    for lbl, htf_n, ltf_n, cname, syms in targets:
        df = tdfs[lbl].copy()
        split = df["symbol"].map(lambda s: "2023-07-01" if s == "CLE" else "2022-01-01")
        def m(x):
            gp, gl = x[x.net > 0].net.sum(), -x[x.net < 0].net.sum()
            return len(x), 100 * (x.net > 0).mean(), x.net.sum(), gp / max(gl, 1e-9)
        n, wr, net, pf = m(df)
        _, _, _, pf1 = m(df[df.entry_time < split])
        _, _, _, pf2 = m(df[df.entry_time >= split])
        _, _, ex26, pfex = m(df[df.entry_time < "2026-01-01"])
        _, _, o225, pf225 = m(df[(df.entry_time >= split) & (df.entry_time < "2026-01-01")])
        n2 = df.net - df.symbol.map(lambda s: SPECS[s][1] + SPECS[s][2])
        pf2x = n2[n2 > 0].sum() / max(-n2[n2 < 0].sum(), 1e-9)
        lnet = df[df.dir == 1].net.sum()
        snet = df[df.dir == -1].net.sum()
        print(f"\n[{lbl} ({len(syms)} syms)] n={n} wr={wr:.1f}% PF={pf:.2f} (H1={pf1:.2f} | OOS_H2={pf2:.2f} | OOS_22_25={pf225:.2f} | ex26={pfex:.2f}) "
              f"2x_PF={pf2x:.2f} net=${net:,.0f} (ex26=${ex26:,.0f}) L=${lnet:,.0f} S=${snet:,.0f} worst=${df.net.min():,.0f}")
        print("  Exit reasons:", df.groupby("reason")["net"].agg(["count", "mean", "sum"]).round(0).to_dict("index"))
        df["sl_usd"] = np.abs(df.entry_px - df.sl_init) * df.symbol.map(lambda s: SPECS[s][0])
        df["sl_pct"] = df.sl_usd / df.symbol.map(lambda s: 5.0 * SPECS[s][3])
        for sym in syms:
            sub = df[df.symbol == sym]
            _, swr, snet_s, spf = m(sub)
            sb, mg = 5.0 * SPECS[sym][3], SPECS[sym][3]
            eq = sb
            pk = sb
            mdd = 0.0
            ok = 1
            for v in sub.net.values:
                eq += v
                pk = max(pk, eq)
                mdd = max(mdd, pk - eq)
                if eq < mg:
                    ok = 0
            print(f"    {sym} ({MICRO_SYM[sym]:<5}): n={len(sub):>3} wr={swr:5.1f}% pf={spf:4.2f} net=${snet_s:>8,.0f} dd=${mdd:>7,.0f} (micro_dd~${mdd/MICRO_DIV[sym]:>6,.0f}) 5x={ok}")
        for cap in (0.25, 0.15):
            sc = df[df.sl_pct <= cap]
            _, cwr, cnet, cpf = m(sc)
            sm = sum(int(all(eq >= SPECS[s][3] for eq in (5 * SPECS[s][3] + sc[sc.symbol == s].net.cumsum()))) for s in syms)
            print(f"  -> cap<={int(cap*100)}%: n={len(sc)} wr={cwr:.1f}% net=${cnet:,.0f} pf={cpf:.2f} surv={sm}/{len(syms)}")

    # 3) Year-by-year table
    print("\n=== 3. YEAR-BY-YEAR NET PnL (MTF WINNERS) ===")
    yr = {lbl: tdfs[lbl].assign(yr=tdfs[lbl].entry_time.str[:4]).groupby("yr")["net"].sum().round(0) for lbl in tdfs}
    print(pd.DataFrame(yr).fillna(0).astype(int).to_string())

    # 4) Parameter Plateau Check on D1->H1 DRSI15_L (ALL8 — check neighbors aren't needle spikes!)
    print("\n=== 4. PARAMETER PLATEAU CHECK: D1->H1 DRSI_th_L_TPx_SLy (ALL8) ===")
    print(f"{'TH':>3} {'SLxD':>5} {'TPxD':>5} {'HOLD':>4} | {'N':>4} {'WR%':>5} {'PF':>5} {'H1_PF':>5} {'H2_PF':>5} {'22-25':>5} {'NET$':>9}")
    merged_h1 = {s: l5.merge_htf_to_ltf(frames["H1"][s], frames["D1"][s]) for s in SYMBOLS}
    for rth in (10, 15, 20):
        for slm in (0.5, 0.75, 1.0):
            for tpm in (1.0, 1.5, 2.0):
                if (rth, slm, tpm) not in [(10, 0.75, 1.5), (15, 0.5, 1.5), (15, 0.75, 1.0), (15, 0.75, 1.5),
                                           (15, 0.75, 2.0), (15, 1.0, 1.5), (20, 0.75, 1.5)]:
                    continue
                rr = []
                for s in SYMBOLS:
                    m = merged_h1[s]
                    hc, hs, hatr, hrsi = m["h_c"].to_numpy(), m["h_sma200"].to_numpy(), m["h_atr"].to_numpy(), m["h_rsi2"].to_numpy()
                    c, lclv, lph = m["c"].to_numpy(), m["clv"].to_numpy(), m["prev_h"].to_numpy()
                    sig = np.where(np.isfinite(hs) & (hc > hs) & np.isfinite(hrsi) & (hrsi < rth) & (c > lph) & (lclv > 0.2), 1, 0).astype(np.int8)
                    rr.append(l5.sim_mtf(m, s, "D1->H1", "PL", "PL", sig, "TP_SL", slm * hatr, tpm * hatr, 48, 1, True))
                g = pd.DataFrame(rr)
                pff = g.gp_full.sum() / max(g.gl_full.sum(), 1e-9)
                pf1 = g.gp_h1.sum() / max(g.gl_h1.sum(), 1e-9)
                pf2 = g.gp_h2.sum() / max(g.gl_h2.sum(), 1e-9)
                pfox = g.gp_ox.sum() / max(g.gl_ox.sum(), 1e-9)
                wr = 100 * g.wins.sum() / max(g.trades.sum(), 1)
                print(f"{rth:>3} {slm:5.2f} {tpm:5.2f} {48:>4} | {int(g.trades.sum()):>4} {wr:5.1f} {pff:5.2f} {pf1:5.2f} {pf2:5.2f} {pfox:5.2f} {g.net_full.sum():>9,.0f}")

    # 5) Cross-Timeframe Portfolio Correlation & Combo Check (MTF + Single-TF D1 winners)
    print("\n=== 5. CROSS-TIMEFRAME PORTFOLIO CORRELATION & COMBO CHECK ===")
    data_rt = {s: rt.load_data(s, "D1") for s in SYMBOLS}
    specs_rt = {sp.strategy_id: sp for sp in rt.build_strategies()}
    data_sw = {(s, "D1"): es.load_swing(s, "D1") for s in SYMBOLS}
    d1_pvt = {s: l3.compute_pvt_pillars(s, "D1", dmaps[s]) for s in SYMBOLS}

    port_logs = {
        "MTF_D1H1_RSI15": tdfs["D1->H1_DRSI15"],
        "MTF_D1H1_PVT45": tdfs["D1->H1_DPVT45_B"],
        "MTF_D1H4_REGBO": tdfs["D1->H4_REG_BO"],
        "D1_PVT60_FP": pd.DataFrame([t for s in SYMBOLS for t in l3.sim_pvt(d1_pvt[s], "PVT60", 0.34, 0.33, 0.33, 60.0, False, "FIRSTP", 1.5, True)["trades_log"]]),
        "D1_RSI2_FP": pd.DataFrame([t for s in SYMBOLS for t in rt.simulate(data_rt[s], specs_rt["C_RSI2_10_SMA200_L_FIRSTP_SL1.5"], True)["trades_log"]]),
        "D1_KELT25_B": pd.DataFrame([t for s in SYMBOLS for t in aw.run_swing_trades(data_sw, s, "D1", "KELT2.5_SMA200_B_SMA5_SL1.5")]),
        "D1_A_N2_SMA50": pd.DataFrame([t for s in SYMBOLS for t in rt.simulate(data_rt[s], specs_rt["A_N2_SMA50_L_M1_SL20"], True)["trades_log"]]),
    }
    mser = {k: v.assign(ym=v.entry_time.str[:7]).groupby("ym")["net"].sum() for k, v in port_logs.items()}
    mdf = pd.DataFrame(mser).fillna(0.0)
    print(mdf.corr().round(2).to_string())

    print("\n--- Closed-Month Portfolio Combos (2017-2026) ---")
    combos = [
        ("D1_PVT60 alone", ["D1_PVT60_FP"]),
        ("MTF_D1H1_RSI15 alone", ["MTF_D1H1_RSI15"]),
        ("MTF_D1H4_REGBO alone", ["MTF_D1H4_REGBO"]),
        ("MTF_D1H1_RSI15 + MTF_D1H4_REGBO", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO"]),
        ("MTF_D1H1_RSI15 + D1_PVT60 + D1_KELT25", ["MTF_D1H1_RSI15", "D1_PVT60_FP", "D1_KELT25_B"]),
        ("MTF_D1H1_RSI15 + MTF_D1H4_REGBO + D1_KELT25", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_KELT25_B"]),
        ("ALL4 (RSI15+REGBO+PVT60+KELT25)", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_PVT60_FP", "D1_KELT25_B"]),
        ("ALL5 (+D1_A_N2_SMA50)", ["MTF_D1H1_RSI15", "MTF_D1H4_REGBO", "D1_PVT60_FP", "D1_KELT25_B", "D1_A_N2_SMA50"]),
    ]
    for name, cs in combos:
        x = mdf[cs].sum(axis=1)
        tot = float(x.sum())
        cum = x.cumsum()
        pk = np.maximum.accumulate(np.maximum(0.0, cum))
        dd = float(np.max(pk - cum))
        sd = float(x.std(ddof=1))
        sh = (float(x.mean()) / sd) * np.sqrt(12.0) if sd > 0 else 0
        print(f"  {name:<44} | net=${tot:>10,.0f} | mo_DD=${dd:>7,.0f} | ret/DD={tot/max(dd,1):5.2f} | mo_Sh={sh:4.2f} | pos_mo={100*(x>0).mean():4.1f}%")


if __name__ == "__main__":
    main()
