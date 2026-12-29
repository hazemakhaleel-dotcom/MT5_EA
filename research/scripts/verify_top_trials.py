#!/usr/bin/env python3
"""Audit Step 2: spot-check trades, 8-symbol breakdown, year-by-year PnL, L vs S, cost stress, and risk-cap sensitivity."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import research_trials as rt

OUT_DIR = rt.OUT_DIR


def find_spec(sid: str) -> rt.StratSpec:
    for sp in rt.build_strategies():
        if sp.strategy_id == sid:
            return sp
    raise KeyError(sid)


def main():
    data = {(sym, tf): rt.load_data(sym, tf) for sym in rt.SYMBOLS for tf in rt.TIMEFRAMES}

    focus = [
        ("C_RSI2_10_SMA200_L_FIRSTP_SL1.5", "D1"),
        ("C_RSI2_10_SMA200_B_FIRSTP_SL1.5", "D1"),
        ("C_ATRS_N2_k1.5_SMA200_L_FIRSTP_SL2", "D1"),
        ("C_ATRS_N2_k1.5_SMA200_B_FIRSTP_SL2", "D1"),
        ("A_N2_SMA50_L_M1_SL20", "D1"),
        ("D2_DON_55_20_TR3", "D1"),
        ("D1_CONT_N3_k1.5_SMA100_TR3", "H4"),
    ]

    # 1) Spot-check 5 sample trades on GCE and CLE for zero look-ahead and exact math
    print("=== 1. TRADE SPOT-CHECK (zero look-ahead & exact cost math) ===")
    sp_chk = find_spec("C_ATRS_N2_k1.5_SMA200_B_FIRSTP_SL2")
    for sym in ("GCE", "CLE"):
        sd = data[(sym, "D1")]
        res = rt.simulate(sd, sp_chk, return_trades=True)
        tr = res["trades_log"]
        print(f"\n{sym} D1 {sp_chk.strategy_id} (dpp={sd.dpp}, cost={sd.spread_usd + rt.RT_FEE_USD:.2f}, total={len(tr)}):")
        for t in tr[:5]:
            calc_net = t["dir"] * (t["exit_px"] - t["entry_px"]) * sd.dpp - t["cost"]
            diff = abs(calc_net - t["net"])
            print(
                f"  dir={t['dir']:+d} sig={t['sig_time'][:10]} en={t['entry_time'][:10]}@{t['entry_px']:.4f} "
                f"ex={t['exit_time'][:10]}@{t['exit_px']:.4f} held={t['bars_held']} rsn={t['reason']:<7} "
                f"cost={t['cost']:.2f} net={t['net']:>9,.2f} err={diff:.6f}"
            )

    # 2) Full 8-symbol breakdown for top 4 + Baseline reference
    print("\n=== 2. FULL 8-SYMBOL BREAKDOWN ===")
    all_trades = {}
    for sid, tf in focus:
        sp = find_spec(sid)
        rows = []
        tlogs = []
        for sym in rt.SYMBOLS:
            res = rt.simulate(data[(sym, tf)], sp, return_trades=True)
            tlogs.extend(res["trades_log"])
            rows.append({k: res[k] for k in [
                "symbol", "trades", "win_rate_pct", "pf_full", "net_full", "net_h1", "net_h2",
                "start_bal_5x", "margin_usd", "max_dd_usd", "dd_to_5x",
                "survives_zero", "survives_margin", "blowup_date", "stopout_date", "sl_hits"
            ]})
        all_trades[(sid, tf)] = pd.DataFrame(tlogs)
        rdf = pd.DataFrame(rows)
        print(f"\n[{sid} | {tf}]")
        print(rdf.to_string(index=False))

    # 3) Exit reason breakdown + Avg win vs Avg loss + Long vs Short split
    print("\n=== 3. WIN/LOSS ANATOMY, EXIT REASONS & LONG vs SHORT ===")
    for sid, tf in focus[:5]:
        tdf = all_trades[(sid, tf)]
        wins = tdf[tdf["net"] > 0]["net"]
        losses = tdf[tdf["net"] <= 0]["net"]
        payoff = (wins.mean() / abs(losses.mean())) if len(losses) and losses.mean() != 0 else 0
        print(f"\n[{sid} | {tf}] n={len(tdf)} wr={100*len(wins)/len(tdf):.2f}% "
              f"avg_win=${wins.mean():,.2f} med_win=${wins.median():,.2f} "
              f"avg_loss=${losses.mean():,.2f} worst=${losses.min():,.2f} W/L={payoff:.2f}")
        print("  Exits:", tdf.groupby("reason")["net"].agg(["count", "mean", "sum"]).round(1).to_dict("index"))
        for dval, dlbl in [(1, "LONG"), (-1, "SHORT")]:
            sub = tdf[tdf["dir"] == dval]
            if len(sub):
                gp = sub[sub["net"] > 0]["net"].sum()
                gl = -sub[sub["net"] < 0]["net"].sum()
                pf = gp / gl if gl > 0 else 0
                print(f"  {dlbl:<5}: n={len(sub):>4} wr={100*(sub['net']>0).mean():5.1f}% net=${sub['net'].sum():>10,.0f} pf={pf:.2f}")

    # 4) Year-by-year net PnL (2017..2026) across all 8 symbols
    print("\n=== 4. YEAR-BY-YEAR NET PnL (ALL 8 SYMBOLS COMBINED) ===")
    yr_table = {}
    for sid, tf in focus:
        tdf = all_trades[(sid, tf)].copy()
        tdf["year"] = tdf["entry_time"].str[:4]
        yr_table[f"{sid[:22]}_{tf}"] = tdf.groupby("year")["net"].sum().round(0)
    ydf = pd.DataFrame(yr_table).fillna(0).astype(int)
    print(ydf.to_string())
    ydf.to_csv(OUT_DIR / "research_top_yearly.csv")

    # 5) 2x friction stress test (add 1x extra spread + 1x extra RT fee + 1 tick slippage per trade)
    print("\n=== 5. STRESS TEST (EXTRA 1-TICK + 1x SPREAD PER TRADE) ===")
    for sid, tf in focus[:5]:
        tdf = all_trades[(sid, tf)].copy()
        extra = tdf["symbol"].map(lambda s: rt.SPECS[s][1] + rt.SPECS[s][2])
        net_s = tdf["net"] - extra
        gp = net_s[net_s > 0].sum()
        gl = -net_s[net_s < 0].sum()
        wr = 100.0 * (net_s > 0).mean()
        h1 = net_s[tdf["entry_time"] < tdf["symbol"].map(lambda s: "2023-07-01" if s == "CLE" else "2022-01-01")].sum()
        h2 = net_s.sum() - h1
        print(f"  {sid:<34} {tf}: wr={wr:5.2f}% net=${net_s.sum():>10,.0f} (H1=${h1:>9,.0f}, H2=${h2:>9,.0f}) pf={gp/gl:.3f}")

    # 6) Risk-cap sensitivity: skip trades where initial SL dollar risk > X% of 5x starting balance
    print("\n=== 6. 5x-MARGIN RISK-CAP SENSITIVITY (skip trade if init SL > cap% of 5x start bal) ===")
    for sid, tf in [
        ("C_RSI2_10_SMA200_L_FIRSTP_SL1.5", "D1"),
        ("C_ATRS_N2_k1.5_SMA200_B_FIRSTP_SL2", "D1"),
        ("C_ATRS_N2_k1.5_SMA200_L_FIRSTP_SL2", "D1"),
        ("C_RSI2_10_SMA200_B_FIRSTP_SL1.5", "D1"),
    ]:
        tdf = all_trades[(sid, tf)].copy()
        tdf["sl_usd"] = np.abs(tdf["entry_px"] - tdf["sl_init"]) * tdf["symbol"].map(lambda s: rt.SPECS[s][0])
        tdf["start_5x"] = tdf["symbol"].map(lambda s: 5.0 * rt.SPECS[s][3])
        tdf["sl_pct_5x"] = tdf["sl_usd"] / tdf["start_5x"]
        print(f"\n[{sid}]")
        for cap in (9.99, 0.50, 0.35, 0.25, 0.15):
            sub = tdf[tdf["sl_pct_5x"] <= cap]
            surv_z, surv_m, tot_net, gp_t, gl_t = 0, 0, 0.0, 0.0, 0.0
            for sym in rt.SYMBOLS:
                s_tr = sub[sub["symbol"] == sym]
                sb = 5.0 * rt.SPECS[sym][3]
                mg = rt.SPECS[sym][3]
                eq = sb
                ok_z, ok_m = True, True
                for v in s_tr["net"].values:
                    eq += v
                    if eq <= 0:
                        ok_z = False
                    if eq < mg:
                        ok_m = False
                surv_z += int(ok_z)
                surv_m += int(ok_m)
                tot_net += s_tr["net"].sum()
                gp_t += s_tr[s_tr["net"] > 0]["net"].sum()
                gl_t += -s_tr[s_tr["net"] < 0]["net"].sum()
            lbl = "NO_CAP" if cap > 1 else f"<={int(cap*100)}%"
            pf = gp_t / gl_t if gl_t > 0 else 0
            wr = 100.0 * (sub["net"] > 0).mean() if len(sub) else 0
            print(f"  cap={lbl:<6}: n={len(sub):>4} wr={wr:5.1f}% net=${tot_net:>10,.0f} pf={pf:.3f} surv_zero={surv_z}/8 surv_margin={surv_m}/8 (closed-eq)")

    # 7) Save detailed per-symbol CSV for focus strategies
    all_rows = []
    for sid, tf in focus:
        sp = find_spec(sid)
        for sym in rt.SYMBOLS:
            all_rows.append(rt.simulate(data[(sym, tf)], sp))
    pd.DataFrame(all_rows).to_csv(OUT_DIR / "research_focus_per_symbol.csv", index=False)


if __name__ == "__main__":
    main()
