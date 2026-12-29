#!/usr/bin/env python3
"""Select top promising 3-year candidates and run full 10-year (Model=1) MT5 validation."""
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
IN_3Y_CSV = ART_DIR / "scratch/candle_rev_3y_results.csv"
OUT_10Y_CSV = ART_DIR / "scratch/candle_rev_10y_validation.csv"
BASE_SET = AMP_DIR / "MQL5/Profiles/Tester/CandleRev_Single_3_1.set"
TESTER_SET_DIR = AMP_DIR / "MQL5/Profiles/Tester"

RT_FEE_USD = 4.50
DEPOSIT = 10_000_000
TO_DATE = "2026.12.24"
MODEL = 1  # 1-minute OHLC for final 10-year validation
MAX_CANDIDATES = int(os.environ.get("MAX_CANDIDATES", "13"))

# Verified empirical M1 bar spread averages (USD/contract) from continuous_backadjusted/*/M1.csv
# Note: MT5 Strategy Tester already applies bar spread to profit_mt5; never double-subtract.
AVG_SPREAD_USD_10Y = {
    "SHAT_GCE": 7.75,
    "SHAT_SIE": 21.50,
    "SHAT_CLE": 7.72,
    "SHAT_NGE": 9.42,
    "SHAT_CPE": 10.22,
    "SHAT_PLE": 9.76,
    "SHAT_ZSE": 8.69,
    "SHAT_ZCE": 9.09,
}
AVG_SPREAD_USD_3Y = {
    "SHAT_GCE": 8.60,
    "SHAT_SIE": 23.07,
    "SHAT_CLE": 8.32,
    "SHAT_NGE": 9.16,
    "SHAT_CPE": 9.75,
    "SHAT_PLE": 9.69,
    "SHAT_ZSE": 8.62,
    "SHAT_ZCE": 8.99,
}


def from_date_for(symbol: str) -> str:
    return "2020.05.01" if symbol == "SHAT_CLE" else "2016.08.01"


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

    # Map label text -> adjacent cell text across report table rows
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

    # Specific MT5 summary labels (keep multiple aliases safe)
    def get_label(*names):
        for n in names:
            if n in pairs:
                return pairs[n]
        return ""

    dd_usd, dd_pct = parse_dd_pair(get_label("Equity Drawdown Maximal"))
    bal_dd_usd, bal_dd_pct = parse_dd_pair(get_label("Balance Drawdown Maximal"))
    prof_trades_raw = get_label("Profit Trades (% of total)")

    # Extract history quality if available
    hist_q = get_label("History Quality")
    bars_str = get_label("Bars")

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
        "bars": int(parse_num(bars_str)),
        "history_quality": hist_q,
    }


def select_candidates() -> list[dict]:
    """Pick up to MAX_CANDIDATES diverse top 3y candidates (trades >= 30, net after fee > 0)."""
    with IN_3Y_CSV.open(newline="") as f:
        rows = list(csv.DictReader(f))

    def score(r):
        # Balanced quality ranking: recovery_factor * sqrt(min(trades, 2000)/100) + pf bonus
        rf = float(r["recovery_factor"])
        pf = float(r["profit_factor"])
        sh = float(r["sharpe"])
        return (rf, pf, sh, float(r["net_mt5_minus_fee"]))

    eligible = [
        r for r in rows
        if int(r["trades"]) >= 30 and float(r["net_mt5_minus_fee"]) > 0.0
    ]
    # First take the single best (streak_n, hold_m) per (symbol, tf)
    best_per_cell = {}
    for r in eligible:
        k = (r["symbol"], r["tf"])
        if k not in best_per_cell or float(r["net_mt5_minus_fee"]) > float(best_per_cell[k]["net_mt5_minus_fee"]):
            best_per_cell[k] = r

    ranked = sorted(best_per_cell.values(), key=score, reverse=True)

    # Ensure symbol diversity first (top 1 per symbol), then fill remaining slots by net_mt5_minus_fee / score
    chosen = []
    seen_sym = set()
    seen_key = set()
    # First pass: best cell for each distinct symbol by net_mt5_minus_fee so every winning commodity is tested
    by_net = sorted(best_per_cell.values(), key=lambda r: float(r["net_mt5_minus_fee"]), reverse=True)
    for r in by_net:
        if r["symbol"] not in seen_sym:
            chosen.append(r)
            seen_sym.add(r["symbol"])
            seen_key.add((r["symbol"], r["tf"], r["streak_n"], r["hold_m"]))
            if len(chosen) >= MAX_CANDIDATES:
                return chosen

    # Second pass: fill remaining slots prioritizing strong risk-adjusted intraday/swing setups
    by_quality = sorted(
        best_per_cell.values(),
        key=lambda r: (
            1 if float(r["recovery_factor"]) >= 1.2 else 0,
            float(r["sharpe"]),
            float(r["recovery_factor"]),
            float(r["net_mt5_minus_fee"]),
        ),
        reverse=True,
    )
    for r in by_quality:
        k = (r["symbol"], r["tf"], r["streak_n"], r["hold_m"])
        if k not in seen_key:
            chosen.append(r)
            seen_key.add(k)
            if len(chosen) >= MAX_CANDIDATES:
                break

    # Explicit 14th candidate: SHAT_ZSE D1 (5,3) had 25 trades in 3y (PF 2.33, +$8,787.50 after fee)
    for r in rows:
        k = (r["symbol"], r["tf"], r["streak_n"], r["hold_m"])
        if k == ("SHAT_ZSE", "D1", "5", "3") and k not in seen_key:
            chosen.append(r)
            seen_key.add(k)
            break

    # Final check: sort chosen by 3y net_mt5_minus_fee desc for readability
    chosen.sort(key=lambda r: float(r["net_mt5_minus_fee"]), reverse=True)
    return chosen


def write_custom_set(set_path: Path, streak_n: int, hold_m: int):
    lines = BASE_SET.read_text(encoding="ascii").splitlines()
    out = []
    for ln in lines:
        if ln.startswith("INP_CRStreakBars="):
            out.append(f"INP_CRStreakBars={streak_n}")
        elif ln.startswith("INP_CRHoldBars="):
            out.append(f"INP_CRHoldBars={hold_m}")
        else:
            out.append(ln)
    set_path.write_bytes(("\r\n".join(out) + "\r\n").encode("ascii"))


def run_single(cand: dict) -> tuple[dict, float]:
    sym = cand["symbol"]
    tf = cand["tf"]
    n = int(cand["streak_n"])
    m = int(cand["hold_m"])
    from_d = from_date_for(sym)
    tag = f"cr_10y_{sym}_{tf}_{n}_{m}"
    set_name = f"{tag}.set"
    set_p = TESTER_SET_DIR / set_name
    ini_p = AMP_DIR / f"{tag}.ini"
    htm_p = AMP_DIR / f"{tag}.htm"

    for p in (set_p, ini_p, htm_p):
        p.unlink(missing_ok=True)

    write_custom_set(set_p, n, m)
    ini_txt = (
        "[Tester]\r\n"
        "Expert=SHATrade\\Platform\\MT5\\Main.ex5\r\n"
        f"ExpertParameters={set_name}\r\n"
        f"Symbol={sym}\r\n"
        f"Period={tf}\r\n"
        "Optimization=0\r\n"
        f"Model={MODEL}\r\n"
        f"FromDate={from_d}\r\n"
        f"ToDate={TO_DATE}\r\n"
        f"Deposit={DEPOSIT}\r\n"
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

    tmo = 300 if tf in ("M1", "M5") else 180
    t0 = time.time()
    try:
        subprocess.run(
            [WINE, "terminal64.exe", "/portable", f"/config:{tag}.ini"],
            cwd=str(AMP_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=tmo,
            check=False,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(["pkill", "-x", "terminal64.exe"], check=False)
        time.sleep(2)
    elapsed = round(time.time() - t0, 1)

    metrics = parse_htm_report(htm_p) if htm_p.exists() else {}

    # Clean up temp files inside AMP_DIR (including any generated .png charts)
    for p in AMP_DIR.glob(f"{tag}*"):
        p.unlink(missing_ok=True)
    set_p.unlink(missing_ok=True)
    return metrics, elapsed


def main():
    candidates = select_candidates()
    print(f"Selected {len(candidates)} candidates for 10y Model={MODEL} validation:", flush=True)
    for i, c in enumerate(candidates, 1):
        print(
            f"  {i:02d}. {c['symbol']} {c['tf']:<3} ({c['streak_n']},{c['hold_m']}) | "
            f"3y trades={c['trades']} mt5_net={float(c['profit_mt5']):,.2f} "
            f"net_after_fee={float(c['net_mt5_minus_fee']):,.2f} pf={c['profit_factor']} rf={c['recovery_factor']}",
            flush=True,
        )

    fieldnames = [
        "symbol", "tf", "streak_n", "hold_m", "from_date", "to_date", "model",
        "y3_trades", "y3_profit_mt5", "y3_net_after_fee", "y3_pf", "y3_rf", "y3_sharpe", "y3_dd_usd_est",
        "y10_trades", "y10_win_rate_pct", "y10_profit_mt5", "y10_gross_profit", "y10_gross_loss",
        "y10_pf", "y10_expected_payoff", "y10_rf", "y10_sharpe",
        "y10_equity_dd_usd", "y10_equity_dd_pct", "y10_balance_dd_usd",
        "tick_value", "y10_rt_fee_usd", "y10_net_after_fee", "y10_gross_est_no_spread",
        "y10_bars", "history_quality", "elapsed_sec",
    ]

    OUT_10Y_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_10Y_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        f.flush()

        for i, c in enumerate(candidates, 1):
            m, elapsed = run_single(c)
            if not m or m.get("trades", 0) == 0:
                print(f"[{i:02d}/{len(candidates)}] RETRY {c['symbol']} {c['tf']} ({c['streak_n']},{c['hold_m']})", flush=True)
                time.sleep(2)
                m, elapsed = run_single(c)
            if not m:
                print(f"[{i:02d}/{len(candidates)}] FAIL {c['symbol']} {c['tf']} ({c['streak_n']},{c['hold_m']}) {elapsed}s", flush=True)
                continue

            tval = float(c["tick_value"])
            trades = m["trades"]
            rt_fee = round(trades * RT_FEE_USD, 2)
            net_after_fee = round(m["profit_mt5"] - rt_fee, 2)
            gross_est = round(m["profit_mt5"] + trades * AVG_SPREAD_USD_10Y[c["symbol"]], 2)

            w.writerow({
                "symbol": c["symbol"],
                "tf": c["tf"],
                "streak_n": c["streak_n"],
                "hold_m": c["hold_m"],
                "from_date": from_date_for(c["symbol"]),
                "to_date": TO_DATE,
                "model": MODEL,
                "y3_trades": c["trades"],
                "y3_profit_mt5": c["profit_mt5"],
                "y3_net_after_fee": c["net_mt5_minus_fee"],
                "y3_pf": c["profit_factor"],
                "y3_rf": c["recovery_factor"],
                "y3_sharpe": c["sharpe"],
                "y3_dd_usd_est": c["equity_dd_usd_est"],
                "y10_trades": trades,
                "y10_win_rate_pct": f"{m['win_rate_pct']:.2f}",
                "y10_profit_mt5": f"{m['profit_mt5']:.2f}",
                "y10_gross_profit": f"{m['gross_profit']:.2f}",
                "y10_gross_loss": f"{m['gross_loss']:.2f}",
                "y10_pf": f"{m['profit_factor']:.4f}",
                "y10_expected_payoff": f"{m['expected_payoff']:.4f}",
                "y10_rf": f"{m['recovery_factor']:.4f}",
                "y10_sharpe": f"{m['sharpe']:.4f}",
                "y10_equity_dd_usd": f"{m['equity_dd_usd']:.2f}",
                "y10_equity_dd_pct": f"{m['equity_dd_pct']:.4f}",
                "y10_balance_dd_usd": f"{m['balance_dd_usd']:.2f}",
                "tick_value": f"{tval:.2f}",
                "y10_rt_fee_usd": f"{rt_fee:.2f}",
                "y10_net_after_fee": f"{net_after_fee:.2f}",
                "y10_gross_est_no_spread": f"{gross_est:.2f}",
                "y10_bars": m["bars"],
                "history_quality": m["history_quality"],
                "elapsed_sec": f"{elapsed:.1f}",
            })
            f.flush()
            print(
                f"[{i:02d}/{len(candidates)}] OK {c['symbol']} {c['tf']:<3} ({c['streak_n']},{c['hold_m']}) "
                f"{elapsed:5.1f}s | 10y trades={trades:>5} wr={m['win_rate_pct']:5.2f}% "
                f"mt5_net={m['profit_mt5']:>11,.2f} after_fee={net_after_fee:>11,.2f} "
                f"pf={m['profit_factor']:.2f} dd=${m['equity_dd_usd']:,.0f}",
                flush=True,
            )

    print(f"=== 10Y VALIDATION DONE -> {OUT_10Y_CSV} ===", flush=True)


if __name__ == "__main__":
    main()
