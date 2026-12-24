# Headless Backtest Historical Fixtures

This directory holds OHLCV CSV fixtures used by `tests/run_e2e_backtest.py` for deterministic headless regression testing of the SHATrade execution, OMS, trailing, and AMP resting-TP pipeline.

## Format & Assumptions
- **Columns:** `time_unix,open,high,low,close,tick_volume,spread_pts` (UTC Unix timestamps).
- **Purpose:** Plumbing, lifecycle, chaos-restart, and regression-band verification—not live strategy profitability certification.
- **Provenance:** Synthetic/exported historical bar snapshots committed for offline reproducibility (see git commits `967f665` and `4d8ada1`). A small number of rows in `EURUSD_D1.csv` contain deliberate/source OHLC geometry anomalies that exercise `LoadCSV` validation warnings.
