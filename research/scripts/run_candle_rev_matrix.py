#!/usr/bin/env python3
"""Run 56 independent 3-year MT5 Strategy Tester optimization jobs (1,008 backtests)."""
import csv
import os
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

WINE = "/home/antigravity/portable-wine/wine-11.23/bin/wine"
AMP_DIR = Path("/home/antigravity/.wine_mt5_11/drive_c/Program Files/AMP Global (USA) MT5 Exchange-Traded Futures Only")
OUT_CSV = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/candle_rev_3y_results.csv")

SYMBOLS = [
    ("SHAT_GCE", 10.00),
    ("SHAT_SIE", 25.00),
    ("SHAT_CLE", 10.00),
    ("SHAT_NGE", 10.00),
    ("SHAT_CPE", 12.50),
    ("SHAT_PLE",  5.00),
    ("SHAT_ZSE", 12.50),
    ("SHAT_ZCE", 12.50),
]
TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
RT_FEE_USD = 4.50
DEPOSIT = 10_000_000
FROM_DATE = "2024.01.01"
TO_DATE = "2026.12.24"
MODEL = 2  # Open prices only: verified 18/18 exact zero-diff parity vs Model=1 on SHAT_GCE H1

FIELDNAMES = [
    "symbol", "tf", "streak_n", "hold_m", "pass_id",
    "trades", "profit_mt5", "expected_payoff", "profit_factor",
    "recovery_factor", "sharpe", "equity_dd_pct", "equity_dd_usd_est",
    "tick_value", "rt_fee_usd", "net_mt5_minus_fee", "gross_est_no_spread",
    "model", "elapsed_sec",
]


def load_done_jobs():
    done = set()
    if not OUT_CSV.exists():
        return done
    counts = {}
    with OUT_CSV.open(newline="") as f:
        for r in csv.DictReader(f):
            k = (r["symbol"], r["tf"])
            counts[k] = counts.get(k, 0) + 1
    for k, c in counts.items():
        if c >= 18:
            done.add(k)
    return done


def parse_xml(xmlp: Path):
    raw = xmlp.read_bytes()
    txt = raw.decode("utf-16-le", "ignore") if b"\x00" in raw[:200] else raw.decode("utf-8", "ignore")
    root = ET.fromstring(txt)
    ns = {"s": "urn:schemas-microsoft-com:office:spreadsheet"}
    rows = root.findall(".//s:Worksheet/s:Table/s:Row", ns)
    if len(rows) < 2:
        return []
    header = [c.findtext("s:Data", default="", namespaces=ns) for c in rows[0].findall("s:Cell", ns)]
    idx = {h: i for i, h in enumerate(header)}
    out = []
    for r in rows[1:]:
        vals = [c.findtext("s:Data", default="", namespaces=ns) for c in r.findall("s:Cell", ns)]
        if len(vals) < len(header):
            continue
        out.append({
            "pass_id": int(vals[idx["Pass"]]),
            "profit_mt5": float(vals[idx["Profit"]]),
            "expected_payoff": float(vals[idx["Expected Payoff"]]),
            "profit_factor": float(vals[idx["Profit Factor"]]),
            "recovery_factor": float(vals[idx["Recovery Factor"]]),
            "sharpe": float(vals[idx["Sharpe Ratio"]]),
            "equity_dd_pct": float(vals[idx["Equity DD %"]]),
            "trades": int(vals[idx["Trades"]]),
            "streak_n": int(vals[idx["INP_CRStreakBars"]]),
            "hold_m": int(vals[idx["INP_CRHoldBars"]]),
        })
    return out


def run_job(sym: str, tval: float, tf: str):
    tag = f"cr_mat_{sym}_{tf}"
    ini_p = AMP_DIR / f"{tag}.ini"
    xml_p = AMP_DIR / f"{tag}.xml"
    for p in (ini_p, xml_p, AMP_DIR / f"{tag}.htm"):
        if p.exists():
            p.unlink()

    ini_txt = (
        "[Tester]\r\n"
        "Expert=SHATrade\\Platform\\MT5\\Main.ex5\r\n"
        "ExpertParameters=CandleRev_Opt.set\r\n"
        f"Symbol={sym}\r\n"
        f"Period={tf}\r\n"
        "Optimization=1\r\n"
        "OptimizationCriterion=0\r\n"
        f"Model={MODEL}\r\n"
        f"FromDate={FROM_DATE}\r\n"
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

    tmo = 240 if tf == "M1" else 150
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

    rows = parse_xml(xml_p) if xml_p.exists() else []
    for p in (ini_p, xml_p, AMP_DIR / f"{tag}.htm"):
        if p.exists():
            p.unlink()
    return rows, elapsed


def main():
    # Clean up prior benchmark temp files
    for p in AMP_DIR.glob("cr_opt_bench_*"):
        p.unlink(missing_ok=True)
    for p in AMP_DIR.glob("cr_single_verify*"):
        p.unlink(missing_ok=True)

    done = load_done_jobs()
    write_header = not OUT_CSV.exists() or OUT_CSV.stat().st_size == 0
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)

    total_jobs = len(SYMBOLS) * len(TIMEFRAMES)
    job_idx = 0
    failures = []
    t_all = time.time()
    new_done = 0
    max_new = int(os.environ.get('MAX_NEW_JOBS', '999'))

    with OUT_CSV.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if write_header:
            w.writeheader()
            f.flush()

        for sym, tval in SYMBOLS:
            for tf in TIMEFRAMES:
                job_idx += 1
                if (sym, tf) in done:
                    print(f"[{job_idx:02d}/{total_jobs}] SKIP {sym} {tf} (already complete)", flush=True)
                    continue
                if new_done >= max_new:
                    print(f"Reached MAX_NEW_JOBS={max_new}; stopping cleanly for resume.", flush=True)
                    return
                rows, elapsed = run_job(sym, tval, tf)
                if len(rows) != 18:
                    # One clean retry
                    print(f"[{job_idx:02d}/{total_jobs}] RETRY {sym} {tf} (got {len(rows)} rows in {elapsed}s)", flush=True)
                    time.sleep(2)
                    rows, elapsed = run_job(sym, tval, tf)
                if len(rows) != 18:
                    print(f"[{job_idx:02d}/{total_jobs}] FAIL {sym} {tf} (got {len(rows)} rows in {elapsed}s)", flush=True)
                    failures.append((sym, tf, len(rows)))
                    continue

                best = max(rows, key=lambda r: r["profit_mt5"])
                for r in rows:
                    rt_fee = round(r["trades"] * RT_FEE_USD, 2)
                    net_after_fee = round(r["profit_mt5"] - rt_fee, 2)
                    gross_est = round(r["profit_mt5"] + r["trades"] * tval, 2)
                    dd_est = round(DEPOSIT * (r["equity_dd_pct"] / 100.0), 2)
                    w.writerow({
                        "symbol": sym,
                        "tf": tf,
                        "streak_n": r["streak_n"],
                        "hold_m": r["hold_m"],
                        "pass_id": r["pass_id"],
                        "trades": r["trades"],
                        "profit_mt5": f"{r['profit_mt5']:.2f}",
                        "expected_payoff": f"{r['expected_payoff']:.4f}",
                        "profit_factor": f"{r['profit_factor']:.4f}",
                        "recovery_factor": f"{r['recovery_factor']:.4f}",
                        "sharpe": f"{r['sharpe']:.4f}",
                        "equity_dd_pct": f"{r['equity_dd_pct']:.4f}",
                        "equity_dd_usd_est": f"{dd_est:.2f}",
                        "tick_value": f"{tval:.2f}",
                        "rt_fee_usd": f"{rt_fee:.2f}",
                        "net_mt5_minus_fee": f"{net_after_fee:.2f}",
                        "gross_est_no_spread": f"{gross_est:.2f}",
                        "model": MODEL,
                        "elapsed_sec": f"{elapsed:.1f}",
                    })
                f.flush()
                new_done += 1
                print(
                    f"[{job_idx:02d}/{total_jobs}] OK {sym} {tf:<3} {elapsed:5.1f}s | "
                    f"best=({best['streak_n']},{best['hold_m']}) trades={best['trades']:>6} "
                    f"mt5_net={best['profit_mt5']:>11,.2f} pf={best['profit_factor']:.2f}",
                    flush=True,
                )

    total_min = (time.time() - t_all) / 60.0
    print(f"=== MATRIX DONE in {total_min:.1f} min | failures={len(failures)} {failures} ===", flush=True)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
