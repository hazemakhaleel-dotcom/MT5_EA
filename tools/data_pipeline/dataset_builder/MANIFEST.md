# AMP Global (USA) MT5 — 8-Commodity 10-Year Dataset (Option 2 Layout)

Exported directly from `AMPGlobalUSA-Demo` (UTC+0 timestamps, real exchange volume in `real_volume`).

## Folder Layout

- `contracts/<ROOT>/<CONTRACT>/{M1,M5,M15,M30,H1,H4,D1}.csv` — **100% untouched individual futures contracts** (use for exact execution, SL/TP, margin, and per-contract backtesting).
- `continuous_backadjusted/<ROOT>/{M1,M5,M15,M30,H1,H4,D1}.csv` + `roll_schedule.csv` — **volume-rolled Panama back-adjusted continuous series** (use for indicator warm-up across contract rolls and fast multi-year screening; `M1.csv` includes the `contract` column and `roll_schedule.csv` logs every roll timestamp and price adjustment).
- `amp_native_continuous/{GCE,CLE,ZSE}/{M1..D1}.csv` — AMP's own server-provided `@GCE`, `@CLE`, and `@ZSE` continuous feeds for reference.

## Dataset Summary

| Root | Commodity | Contracts | Date Range (UTC) | Cont M1 Bars | Cont M15 Bars | Cont H1 Bars | Cont D1 Bars | Rolls |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| **GCE** | Gold (COMEX Globex) | 62 | 2016-08-01 .. 2026-12-24 | 2686255 | 213460 | 58160 | 3247 | 50 |
| **SIE** | Silver (COMEX Globex) | 53 | 2016-08-01 .. 2026-12-24 | 2794967 | 217192 | 57920 | 3242 | 49 |
| **CLE** | WTI Crude Oil (NYMEX Globex) | 122 | 2016-08-01 .. 2026-12-24 | 3392895 | 244385 | 62118 | 3303 | 108 |
| **NGE** | Natural Gas (NYMEX Globex) | 122 | 2016-08-01 .. 2026-12-24 | 2750964 | 229874 | 60694 | 3282 | 110 |
| **CPE** | Copper (COMEX Globex) | 53 | 2016-08-01 .. 2026-12-24 | 3334558 | 244252 | 62231 | 3293 | 49 |
| **PLE** | Platinum (NYMEX Globex) | 42 | 2016-08-02 .. 2026-12-24 | 2661080 | 229865 | 60379 | 3291 | 39 |
| **ZSE** | Soybeans (CBOT Globex) | 73 | 2016-08-01 .. 2026-12-24 | 2340427 | 186222 | 50140 | 2774 | 57 |
| **ZCE** | Corn (CBOT Globex) | 52 | 2016-08-01 .. 2026-12-24 | 2081844 | 184565 | 50002 | 2748 | 42 |

