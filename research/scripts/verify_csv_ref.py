#!/usr/bin/env python3
"""Independent Python reference verifier for CandleReversal pure candle test."""
import csv
import sys
from pathlib import Path

BASE = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
SPECS = {
    "GCE": (0.1, 10.00, 0.0),
    "SIE": (0.005, 25.00, 0.0),
    "CLE": (0.01, 10.00, 50.0),
    "NGE": (0.001, 10.00, 0.0),
    "CPE": (0.0005, 12.50, 0.0),
    "PLE": (0.1, 5.00, 0.0),
    "ZSE": (0.25, 12.50, 0.0),
    "ZCE": (0.25, 12.50, 0.0),
}


def eval_streak(bars, idx, n):
    # bars[idx] is current bar opening; closed bars are idx-1 .. idx-n
    if idx < n:
        return 0
    all_w = True
    all_b = True
    for k in range(1, n + 1):
        _, o, _, _, c = bars[idx - k]
        if c > o:
            all_b = False
        elif c < o:
            all_w = False
        else:
            return 0
        if not all_w and not all_b:
            return 0
    return -1 if all_w else (1 if all_b else 0)


def sim(root, tf, n_streak, m_hold, start_dt="2024-01-01 00:00:00", end_dt="2026-12-24 23:59:59", imm_reentry=True):
    tsz, tval, shift = SPECS[root]
    dpp = tval / tsz
    bars = []
    with open(BASE / root / f"{tf}.csv") as f:
        r = csv.DictReader(f)
        for row in r:
            if row["time"] > end_dt:
                break
            bars.append((row["time"], float(row["open"]) + shift, float(row["high"]) + shift,
                         float(row["low"]) + shift, float(row["close"]) + shift))
    pos = None  # (side, entry_idx, entry_px)
    trades = 0
    wins = 0
    gross_win = 0.0
    gross_loss = 0.0
    pnl = 0.0
    for i, (t, o, h, l, c) in enumerate(bars):
        if t < start_dt:
            continue
        if pos is not None:
            side, entry_i, entry_px = pos
            if (i - entry_i) >= m_hold:
                trade_pnl = (o - entry_px) * side * dpp
                pnl += trade_pnl
                trades += 1
                if trade_pnl > 0:
                    wins += 1
                    gross_win += trade_pnl
                elif trade_pnl < 0:
                    gross_loss += -trade_pnl
                pos = None
                if imm_reentry:
                    sig = eval_streak(bars, i, n_streak)
                    if sig != 0:
                        pos = (sig, i, o)
                continue
        else:
            sig = eval_streak(bars, i, n_streak)
            if sig != 0:
                pos = (sig, i, o)
    # Force close open position at end of test (last bar close)
    if pos is not None:
        side, entry_i, entry_px = pos
        _, _, _, _, last_c = bars[-1]
        trade_pnl = (last_c - entry_px) * side * dpp
        pnl += trade_pnl
        trades += 1
        if trade_pnl > 0:
            wins += 1
            gross_win += trade_pnl
        elif trade_pnl < 0:
            gross_loss += -trade_pnl
    pf = gross_win / gross_loss if gross_loss > 0 else 99.99
    wr = 100.0 * wins / trades if trades > 0 else 0.0
    return trades, pnl, wr, pf


if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "GCE"
    tf = sys.argv[2] if len(sys.argv) > 2 else "H1"
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    m = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    tr, pnl, wr, pf = sim(root, tf, n, m)
    print(f"PY_REF {root} {tf} N={n} M={m}: trades={tr} net={pnl:.2f} wr={wr:.2f}% pf={pf:.2f}")
