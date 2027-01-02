#!/usr/bin/env python3
"""Phase 8B Step 4: Verify top H1-selected S2 SL/TP/Hold/Trail configs in real 10-year AMP MT5 Strategy Tester
and compare side-by-side against the calibrated Python M1 parity engine."""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import time
from pathlib import Path

ART_DIR = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804")
SCRATCH = ART_DIR / "scratch"
AMP_DIR = Path("/home/antigravity/.wine_mt5_11/drive_c/Program Files/AMP Global (USA) MT5 Exchange-Traded Futures Only")
TESTER_SET_DIR = AMP_DIR / "MQL5/Profiles/Tester"
WINE = "/home/antigravity/portable-wine/wine-11.23/bin/wine"
OUT_CSV = SCRATCH / "s2_sltp_mt5_verify.csv"

sys.path.insert(0, str(SCRATCH))
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import sr_tl_lib as st
import mt5_parity_engine as mp
from run_s2_mt5_validation import DEPOSITS_5X, RT_FEE_USD, TO_DATE, from_date_for, parse_htm_report

import numpy as np

# (label, sl_atr, tp_atr, hold, trail_mode, trail_atr_mult, max_spread_ticks, syms)
EXPERIMENTS = [
    ("BASE_SP10",   2.0, 0.0, 12, 0, 0.0, 10.0, ["GCE", "SIE"]),
    ("SL2_TP6_H6",  2.0, 6.0,  6, 0, 0.0, 10.0, ["GCE", "SIE", "PLE", "ZSE", "NGE"]),
    ("SL15_TRL10",  1.5, 0.0, 12, 3, 1.0, 10.0, ["GCE", "SIE", "PLE"]),
    ("SL35_TP6_T2", 3.5, 6.0,  6, 3, 2.0, 10.0, ["GCE", "SIE", "PLE"]),
]


def write_set(set_path: Path, sl_m: float, tp_m: float, hold: int, tmode: int, trl_m: float, max_sp: float):
    lines = [
        "INP_StrategyId=1",
        "INP_SRBEnableEntry=true",
        "INP_SRBPivotLeft=3",
        "INP_SRBPivotRight=3",
        "INP_SRBATRPeriod=14",
        "INP_SRBZoneATRMult=0.50",
        "INP_SRBMaxAgeBars=150",
        "INP_SRBMaxZones=12",
        "INP_SRBMinTouches=3",
        "INP_SRBBreakBufATR=0.25",
        "INP_SRBMinVolRatio=0.0",
        "INP_SRBDirectionMode=0",
        f"INP_SRBStopATRMult={sl_m}",
        f"INP_SRBTakeATRMult={tp_m}",
        f"INP_SRBHoldBars={hold}",
        "INP_SRBOncePerBar=true",
        "INP_KernelSymbol=",
        "INP_KernelTimeframe=0",
        "INP_KernelAssetClass=2",
        "INP_KernelDistanceUnit=2",
        "INP_KernelUseTimer=false",
        "INP_KernelTimerMs=500",
        "INP_KernelEntryOnNewBarOnly=true",
        "INP_KernelLogToFile=false",
        "INP_KernelPersistState=false",
        "INP_KernelStartPaused=false",
        "INP_KernelStartKill=false",
        "INP_KernelClearLatches=false",
        "INP_KernelMagicBase=920000",
        "INP_KernelFilterMagic=true",
        "INP_MarketDefaultBars=500",
        "INP_MarketMetaCacheSec=60",
        "INP_MarketUseSessionFilter=false",
        "INP_MarketUseEntryCutoff=false",
        "INP_MarketUseDailyBreak=false",
        "INP_MarketFlattenFriOnly=false",
        "INP_MarketFriFlatten=",
        "INP_MarketEarlyCloseDates=",
        "INP_MarketTzOffsetMin=0",
        "INP_MarketExpiryBlockDays=0",
        "INP_MarketExpiryFlattenHrs=0",
        "INP_MarketMaxStaleSec=0",
        "INP_StateLogTelemetry=false",
        "INP_StateMaxDailyDDPct=0.0",
        "INP_StateKillOnDailyDD=false",
        "INP_StateMaxTotalDDPct=0.0",
        "INP_StateKillOnTotalDD=false",
        "INP_StateErrorStormCount=5",
        "INP_ExitMaxHoldBars=0",
        "INP_RiskPerTradePct=15.0",
        "INP_MinRiskReward=0.0",
        "INP_RiskMinStopPts=0.0",
        "INP_RiskMaxMarginPct=95.0",
        "INP_RiskMaxVolumeCap=1.0",
        "INP_RiskRequireIntVol=true",
        "INP_RiskRoundTurnCost=4.50",
        "INP_PortfolioMaxConcurrent=1",
        "INP_PortfolioMaxPerSymbol=1",
        "INP_PortfolioMaxOpenRiskPct=0.0",
        "INP_PortfolioAllowHedgingSymbol=false",
        "INP_PortfolioSingleStratNet=true",
        "INP_ExecMaxDeviationPts=100",
        f"INP_ExecMaxSpreadPts={max_sp}",
        "INP_ExecPreferredFilling=1",
        "INP_ExecAutoFilling=true",
        "INP_ExecMaxRetries=3",
        "INP_ExecRetryBackoffMs=200",
        "INP_ExecFillPollMs=2000",
        "INP_ExecAllowDeferredSL=false",
        f"INP_PMTrailMode={tmode}",
        "INP_PMTriggerPriceMode=0",
        "INP_PMBETriggerR=0.0",
        "INP_PMTrailATRPeriod=14",
        f"INP_PMTrailATRMult={trl_m}",
        "INP_PMMinMovePoints=1.0",
        "INP_PMModifyThrottleSec=0",
        "INP_PMMaxModPerMin=60",
        f"INP_PMMaxSpreadForTrail={max_sp if max_sp > 0 else 0.0}",
        "INP_AMPEnable=false",
    ]
    set_path.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))


def run_mt5(tag: str, sym_full: str, sl_m: float, tp_m: float, hold: int, tmode: int, trl_m: float, max_sp: float):
    set_name = f"{tag}.set"
    set_p = TESTER_SET_DIR / set_name
    ini_p = AMP_DIR / f"{tag}.ini"
    htm_p = AMP_DIR / f"{tag}.htm"
    for p in (set_p, ini_p, htm_p):
        p.unlink(missing_ok=True)
    write_set(set_p, sl_m, tp_m, hold, tmode, trl_m, max_sp)
    ini_txt = (
        "[Tester]\r\n"
        "Expert=SHATrade\\Platform\\MT5\\Main.ex5\r\n"
        f"ExpertParameters={set_name}\r\n"
        f"Symbol={sym_full}\r\n"
        "Period=H4\r\n"
        "Optimization=0\r\n"
        "Model=1\r\n"
        f"FromDate={from_date_for(sym_full)}\r\n"
        f"ToDate={TO_DATE}\r\n"
        f"Deposit={DEPOSITS_5X[sym_full]}\r\n"
        "Currency=USD\r\n"
        "Leverage=1:100\r\n"
        "ExecutionMode=0\r\n"
        "Visual=0\r\n"
        "UseLocal=1\r\n"
        "UseRemote=0\r\n"
        "UseCloud=0\r\n"
        f"Report={tag}\r\n"
        "ReplaceReport=1\r\n"
        "ShutdownTerminal=1\r\n"
    )
    ini_p.write_bytes(ini_txt.encode("ascii"))

    env = os.environ.copy()
    env["DISPLAY"] = ":105"
    env["WINEPREFIX"] = "/home/antigravity/.wine_mt5_11"
    env["WINEDLLOVERRIDES"] = "mscoree,mshtml="
    env["WINEDEBUG"] = "-all"

    t0 = time.time()
    try:
        subprocess.run(
            [WINE, "terminal64.exe", "/portable", f"/config:{tag}.ini"],
            cwd=str(AMP_DIR), env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=240, check=False,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["pkill", "-f", "terminal64.exe"], check=False)
        time.sleep(2)
    elapsed = round(time.time() - t0, 1)
    m = parse_htm_report(htm_p) if htm_p.exists() else {}
    for p in AMP_DIR.glob(f"{tag}*"):
        p.unlink(missing_ok=True)
    set_p.unlink(missing_ok=True)
    return m, elapsed


def main():
    py_data = {}
    for sym in ("GCE", "SIE", "PLE", "ZSE", "NGE"):
        m1 = mp.load_m1(sym)
        dm = l1.load_daily_levels(sym)
        h4 = st.add_causal_sr_zones(l5.build_tf_frame(sym, "H4", dm), left=3, right=3)
        tf_meta = mp.prep_tf_arrays(h4)
        sig = np.where((h4["sr_break"].to_numpy() != 0) & (h4["sr_break_cnt"].to_numpy() >= 3), h4["sr_break"].to_numpy(), 0).astype(np.int8)
        atr = h4["atr"].to_numpy(dtype=np.float64)
        py_data[sym] = (tf_meta, m1, sig, atr)

    rows = []
    print("=== REAL AMP MT5 VERIFICATION (Model=1, H4, MaxSpread=10t) vs UPGRADED PYTHON M1 PARITY ===")
    print(f"{'CFG':<12} {'SYM':<4} {'TIME':>5} | {'TR':>3} ({'Py':>3}) | {'WR%':>5} ({'Py':>5}) | {'PF':>5} ({'Py':>5}) | {'NetAF':>10} ({'Py':>10}) | {'DD%':>5} ({'Py':>5})")
    print("-" * 108)
    for lbl, sl_m, tp_m, hold, tmode, trl_m, max_sp, syms in EXPERIMENTS:
        for sym in syms:
            sym_full = f"SHAT_{sym}"
            tag = f"s2v_{lbl}_{sym}"
            m, elapsed = run_mt5(tag, sym_full, sl_m, tp_m, hold, tmode, trl_m, max_sp)
            if not m:
                print(f"{lbl:<12} {sym:<4} FAIL ({elapsed}s)")
                continue
            tf_meta, m1, sig, atr = py_data[sym]
            pr = mp.sim_mt5_parity(
                tf_meta, m1, sym, sig, sl_m * atr, (tp_m * atr) if tp_m > 0 else None,
                hold_bars=hold, risk_pct=15.0, sl_cap_mode="dynamic_eq",
                spread_mode="clean_median", max_spread_ticks=max_sp,
                trail_mode=tmode, be_trig_r=0.0, be_buf_ticks=0.0,
                trail_atr_mult=trl_m, trail_atr_arr=atr if (tmode == 3 and trl_m > 0) else None,
                warmup_bars=490,
            )
            tr = m["trades"]
            net_af = round(m["profit_mt5"] - tr * RT_FEE_USD, 2)
            row = {
                "cfg": lbl, "sym": sym, "sl_atr": sl_m, "tp_atr": tp_m, "hold": hold,
                "trail_mode": tmode, "trail_atr": trl_m, "max_sp": max_sp,
                "mt5_tr": tr, "mt5_wr": round(m["win_rate_pct"], 2), "mt5_pf": round(m["profit_factor"], 3),
                "mt5_net_af": net_af, "mt5_dd_usd": round(m["equity_dd_usd"], 2), "mt5_dd_pct": round(m["equity_dd_pct"], 2),
                "py_tr": pr["trades"], "py_wr": round(pr["wr_pct"], 2), "py_pf": round(pr["pf_full"], 3),
                "py_net_af": round(pr["net_af"], 2), "py_dd_pct": round(pr["eq_dd_pct"], 2),
                "py_h1_pf": round(pr["pf_h1"], 3), "py_h2_pf": round(pr["pf_h2"], 3),
                "elapsed_s": elapsed,
            }
            rows.append(row)
            print(
                f"{lbl:<12} {sym:<4} {elapsed:5.1f} | {tr:>3} ({pr['trades']:>3}) | "
                f"{m['win_rate_pct']:5.1f} ({pr['wr_pct']:5.1f}) | {m['profit_factor']:5.2f} ({pr['pf_full']:5.2f}) | "
                f"${net_af:>9,.0f} (${pr['net_af']:>9,.0f}) | {m['equity_dd_pct']:5.1f} ({pr['eq_dd_pct']:5.1f})",
                flush=True,
            )

    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"=== SAVED -> {OUT_CSV} ===")


if __name__ == "__main__":
    main()
