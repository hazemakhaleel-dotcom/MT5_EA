# Headless Backtest Historical Fixtures

This directory holds OHLCV CSV fixtures used by `tests/run_e2e_backtest.py` for deterministic headless regression testing of the SHATrade execution, OMS, trailing, and AMP resting-TP pipeline.

## Format & Assumptions
- **Columns:** `timestamp,open,high,low,close,volume` (UTC Unix timestamps).
- **Purpose:** Plumbing, lifecycle, chaos-restart, and regression-band verification—not live strategy profitability certification.
- **Provenance:** Synthetic/exported historical bar snapshots committed for offline reproducibility (see git commits `967f665` and `4d8ada1`); all rows pass strict OHLCV geometry validation. The two `MES` M15 AMP backtests (`AMP+RestingTP` and `AMP CHAOS+RESTART`) are generated deterministically at runtime by `GenerateCMEGlobexMESBars` in `tests/run_e2e_backtest.py`.
