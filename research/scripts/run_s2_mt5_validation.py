#!/usr/bin/env python3
"""Run 10-year Model=1 H4 AMP MT5 Strategy Tester validation for S2 (SR_BREAK) across all 8 SHAT_* symbols."""
import csv
import html
import os
import re
import subprocess
import time
from pathlib import Path

WINE = "/home/antigravity/portable-wine/wine-11.23/bin/wine"
AMP_DIR = Path("/home/antigravity/.wine_mt5_11/drive_c/Program Files/AMP Global (USA) MT5 Exchange-Traded Futures Only")
ART_DIR = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804")
OUT_CSV = ART_DIR / "scratch/s2_mt5_validation.csv"
TESTER_SET_DIR = AMP_DIR / "MQL5/Profiles/Tester"

RT_FEE_USD = 4.50
TO_DATE = "2026.12.24"
MODEL = 1  # 1-minute OHLC

# Exact 5x AMP overnight margin Deposits per symbol
DEPOSITS_5X = {
    "SHAT_GCE": 30340,
    "SHAT_SIE": 106770,
    "SHAT_CLE": 9660,
    "SHAT_NGE": 22185,
    "SHAT_CPE": 15810,
    "SHAT_PLE": 7260,
    "SHAT_ZSE": 3795,
    "SHAT_ZCE": 1815,
}

# Python Phase 7 reference: H4_SR_CNT3_HOLD12_C15 (R1_H4_CNT3_H12_C15)
PY_REF = {
    "SHAT_GCE": {"trades": 189, "wins": 110, "net":  89887.61, "gp": 194842.50, "gl": 104954.89, "mdd": 14994.11, "surv": 1},
    "SHAT_SIE": {"trades": 194, "wins":  99, "net":  95420.29, "gp": 292901.00, "gl": 197480.71, "mdd": 32762.57, "surv": 1},
    "SHAT_CLE": {"trades":  55, "wins":  17, "net": -16812.10, "gp":  20042.26, "gl":  36854.36, "mdd": 19759.59, "surv": 0},
    "SHAT_NGE": {"trades": 202, "wins":  92, "net":   6106.73, "gp":  90649.36, "gl":  84542.63, "mdd": 22842.99, "surv": 0},
    "SHAT_CPE": {"trades": 203, "wins":  77, "net": -29127.45, "gp": 106166.56, "gl": 135294.01, "mdd": 32705.01, "surv": 0},
    "SHAT_PLE": {"trades": 131, "wins":  61, "net":  14699.08, "gp":  51870.14, "gl":  37171.06, "mdd":  5484.89, "surv": 1},
    "SHAT_ZSE": {"trades":  63, "wins":  30, "net":   3725.39, "gp":  17341.80, "gl":  13616.41, "mdd":  5568.63, "surv": 1},
    "SHAT_ZCE": {"trades":  81, "wins":  30, "net":  -4099.50, "gp":   5817.30, "gl":   9916.80, "mdd":  4099.50, "surv": 0},
}

SYMBOLS = ["SHAT_GCE", "SHAT_SIE", "SHAT_CLE", "SHAT_NGE", "SHAT_CPE", "SHAT_PLE", "SHAT_ZSE", "SHAT_ZCE"]


def from_date_for(symbol: str) -> str:
    if symbol == "SHAT_CLE":
        return "2020.05.01"
    if symbol == "SHAT_NGE":
        return "2017.01.05"
    return "2016.08.01"


def parse_num(text: str) -> float:
    cleaned = html.unescape(text).replace("\xa0", "").replace(" ", "").replace(",", "")
    m = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(m.group(0)) if m else 0.0


def parse_dd_pair(text: str) -> tuple[float, float]:
    cleaned = html.unescape(text).replace("\xa0", "").replace(" ", "")
    m = re.search(r"(-?\d+(?:\.\d+)?)\((-?\d+(?:\.\d+)?)%\)", cleaned)
    if m:
        return float(m.group(1)), float(m.group(2))
    return parse_num(text), 0.0


def parse_win_pct(text: str) -> float:
    m = re.search(r"\(([\d.]+)%\)", text)
    return float(m.group(1)) if m else 0.0


def parse_htm_report(htm_path: Path) -> dict:
    raw = htm_path.read_bytes()
    txt = raw.decode("utf-16-le", "ignore") if b"\x00" in raw[:200] else raw.decode("utf-8", "ignore")

    pairs = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", txt, flags=re.S | re.I):
        cells = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", td))).strip()
            for td in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S | re.I)
        ]
        for i in range(len(cells) - 1):
            label = cells[i].rstrip(":").strip()
            if label and label not in pairs:
                pairs[label] = cells[i + 1]

    def get_label(*names):
        for n in names:
            if n in pairs:
                return pairs[n]
        return ""

    dd_usd, dd_pct = parse_dd_pair(get_label("Equity Drawdown Maximal"))
    bal_dd_usd, bal_dd_pct = parse_dd_pair(get_label("Balance Drawdown Maximal"))
    prof_trades_raw = get_label("Profit Trades (% of total)")

    return {
        "trades": int(parse_num(get_label("Total Trades"))),
        "profit_mt5": parse_num(get_label("Total Net Profit")),
        "gross_profit": parse_num(get_label("Gross Profit")),
        "gross_loss": parse_num(get_label("Gross Loss")),
        "profit_factor": parse_num(get_label("Profit Factor")),
        "expected_payoff": parse_num(get_label("Expected Payoff")),
        "recovery_factor": parse_num(get_label("Recovery Factor")),
        "sharpe": parse_num(get_label("Sharpe Ratio")),
        "win_rate_pct": parse_win_pct(prof_trades_raw),
        "equity_dd_usd": dd_usd,
        "equity_dd_pct": dd_pct,
        "balance_dd_usd": bal_dd_usd,
        "balance_dd_pct": bal_dd_pct,
        "bars": int(parse_num(get_label("Bars"))),
        "history_quality": get_label("History Quality"),
    }


def write_s2_set(set_path: Path):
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
        "INP_SRBStopATRMult=2.0",
        "INP_SRBTakeATRMult=0.0",
        "INP_SRBHoldBars=12",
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
        "INP_ExecMaxSpreadPts=0.0",
        "INP_ExecPreferredFilling=1",
        "INP_ExecAutoFilling=true",
        "INP_ExecMaxRetries=3",
        "INP_ExecRetryBackoffMs=200",
        "INP_ExecFillPollMs=2000",
        "INP_ExecAllowDeferredSL=false",
        "INP_PMTrailMode=0",
        "INP_PMTriggerPriceMode=0",
        "INP_PMBETriggerR=0.0",
        "INP_AMPEnable=false",
    ]
    set_path.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))


def run_symbol(sym: str) -> tuple[dict, float]:
    from_d = from_date_for(sym)
    deposit = DEPOSITS_5X[sym]
    tag = f"s2_mt5_{sym}"
    set_name = f"{tag}.set"
    set_p = TESTER_SET_DIR / set_name
    ini_p = AMP_DIR / f"{tag}.ini"
    htm_p = AMP_DIR / f"{tag}.htm"

    for p in (set_p, ini_p, htm_p):
        p.unlink(missing_ok=True)

    write_s2_set(set_p)
    ini_txt = (
        "[Tester]\r\n"
        "Expert=SHATrade\\Platform\\MT5\\Main.ex5\r\n"
        f"ExpertParameters={set_name}\r\n"
        f"Symbol={sym}\r\n"
        "Period=H4\r\n"
        "Optimization=0\r\n"
        f"Model={MODEL}\r\n"
        f"FromDate={from_d}\r\n"
        f"ToDate={TO_DATE}\r\n"
        f"Deposit={deposit}\r\n"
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
            cwd=str(AMP_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=240,
            check=False,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["pkill", "-x", "terminal64.exe"], check=False)
        time.sleep(2)
    elapsed = round(time.time() - t0, 1)

    metrics = parse_htm_report(htm_p) if htm_p.exists() else {}

    for p in AMP_DIR.glob(f"{tag}*"):
        p.unlink(missing_ok=True)
    set_p.unlink(missing_ok=True)
    return metrics, elapsed


def main():
    fieldnames = [
        "symbol", "from_date", "to_date", "deposit_5x",
        "mt5_trades", "mt5_wr_pct", "mt5_profit_mt5", "mt5_rt_fee_usd", "mt5_net_after_fee",
        "mt5_pf", "mt5_eq_dd_usd", "mt5_eq_dd_pct", "mt5_bars", "history_quality", "elapsed_sec",
        "py_trades", "py_wr_pct", "py_net", "py_pf", "py_mdd_usd", "py_surv",
        "trade_diff_pct", "mt5_surv",
    ]
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    rows_out = []
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        f.flush()
        for i, sym in enumerate(SYMBOLS, 1):
            m, elapsed = run_symbol(sym)
            if not m:
                print(f"[{i}/{len(SYMBOLS)}] RETRY {sym} (no htm)", flush=True)
                time.sleep(2)
                m, elapsed = run_symbol(sym)
            if not m:
                print(f"[{i}/{len(SYMBOLS)}] FAIL {sym} ({elapsed}s)", flush=True)
                continue
            ref = PY_REF[sym]
            dep = DEPOSITS_5X[sym]
            tr = m["trades"]
            fee = round(tr * RT_FEE_USD, 2)
            net_af = round(m["profit_mt5"] - fee, 2)
            py_pf = ref["gp"] / ref["gl"] if ref["gl"] > 0 else 0.0
            py_wr = 100.0 * ref["wins"] / ref["trades"] if ref["trades"] > 0 else 0.0
            tr_diff = 100.0 * (tr - ref["trades"]) / ref["trades"] if ref["trades"] > 0 else 0.0
            mt5_surv = 1 if (dep + net_af) > 0 and m["equity_dd_usd"] < dep else 0
            row = {
                "symbol": sym,
                "from_date": from_date_for(sym),
                "to_date": TO_DATE,
                "deposit_5x": dep,
                "mt5_trades": tr,
                "mt5_wr_pct": f"{m['win_rate_pct']:.2f}",
                "mt5_profit_mt5": f"{m['profit_mt5']:.2f}",
                "mt5_rt_fee_usd": f"{fee:.2f}",
                "mt5_net_after_fee": f"{net_af:.2f}",
                "mt5_pf": f"{m['profit_factor']:.3f}",
                "mt5_eq_dd_usd": f"{m['equity_dd_usd']:.2f}",
                "mt5_eq_dd_pct": f"{m['equity_dd_pct']:.2f}",
                "mt5_bars": m["bars"],
                "history_quality": m["history_quality"],
                "elapsed_sec": f"{elapsed:.1f}",
                "py_trades": ref["trades"],
                "py_wr_pct": f"{py_wr:.2f}",
                "py_net": f"{ref['net']:.2f}",
                "py_pf": f"{py_pf:.3f}",
                "py_mdd_usd": f"{ref['mdd']:.2f}",
                "py_surv": ref["surv"],
                "trade_diff_pct": f"{tr_diff:+.1f}%",
                "mt5_surv": mt5_surv,
            }
            w.writerow(row)
            f.flush()
            rows_out.append(row)
            print(
                f"[{i}/{len(SYMBOLS)}] {sym:<8} {elapsed:5.1f}s | MT5 tr={tr:>3} (Py {ref['trades']:>3}, {tr_diff:+5.1f}%) "
                f"| WR {m['win_rate_pct']:5.1f}% (Py {py_wr:5.1f}%) | PF {m['profit_factor']:5.2f} (Py {py_pf:5.2f}) "
                f"| NetAF ${net_af:>10,.2f} (Py ${ref['net']:>10,.2f}) | DD ${m['equity_dd_usd']:>8,.0f} | bars={m['bars']} q={m['history_quality']}",
                flush=True,
            )

    if rows_out:
        tot_mt5_tr = sum(int(r["mt5_trades"]) for r in rows_out)
        tot_py_tr = sum(int(r["py_trades"]) for r in rows_out)
        tot_mt5_net = sum(float(r["mt5_net_after_fee"]) for r in rows_out)
        tot_py_net = sum(float(r["py_net"]) for r in rows_out)
        print(f"=== TOTALS: MT5 tr={tot_mt5_tr} (Py {tot_py_tr}) | MT5 NetAF=${tot_mt5_net:,.2f} (Py ${tot_py_net:,.2f}) ===", flush=True)
    print(f"=== SAVED -> {OUT_CSV} ===", flush=True)


if __name__ == "__main__":
    main()
