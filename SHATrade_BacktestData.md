# SHATrade — Backtest Data Inventory & Decisions Log

**Last Updated:** December 27, 2026 • **Data Source:** `AMPGlobalUSA-Demo` (`AMP Global (USA) MT5 Exchange-Traded Futures Only`, build `6416`)

This file tracks all downloaded futures market data, tradeable MT5 Custom Symbols (`SHAT_*`), broker specs discovered on AMP MT5, and every data/testing architecture decision made so far.

---

## 1. Environment & Broker Facts (Verified Live on `AMPGlobalUSA-Demo`)

| Item | Verified Value | Notes |
| :--- | :--- | :--- |
| **Terminal** | `AMP Global (USA) MT5 Exchange-Traded Futures Only` (x64 build `6416`) | Installed under Wine 11.23 (`/portable`) |
| **Demo Server & Account** | `AMPGlobalUSA-Demo` • Account `1624274` (Netting, USD) | Auto-login saved locally in Wine `Config/accounts.dat` (never committed) |
| **Server Clock Timezone** | **UTC+0 (GMT)** (`srv_minus_gmt_min = 0`) | CME daily break `22:00–23:00 UTC`; set `INP_AMPServerToCTOffsetMin = -360` (US winter CST) or `-300` (US summer CDT) |
| **AMP `@*` Native Continuous Symbols** | View-only (`SYMBOL_TRADE_MODE_DISABLED`) | Cannot execute trades directly in MT5 Strategy Tester; solved via `SHAT_*` Custom Symbols below |
| **Real Tick History Depth on AMP** | Back to **2020** (`@GCE`: `230k–575k`/day, `@CLE`: `359k–542k`/day, active contracts: `52k–420k`/day) | Used for **Stage 2** real-tick validation (`Model=2`) on winning strategy candidates |
| **Local Dataset Path (Outside Git)** | `/home/antigravity/market_data/amp_mt5/` (`~8.0 GB` total) | Kept outside the GitHub repo to keep git fast and lean |
| **Cloud Backup (Private Google Drive)** | [`SHATrade_BacktestData_AMP_2026-12`](https://drive.google.com/drive/folders/1trgjtecqn5p5DnMIoHFX72zmmXCqiWYT) (`~1.37 GB` compressed) | 5 `.tar.gz` archives + `SHA256SUMS.txt` + `MANIFEST.md` (owner-only private folder) |

---

## 2. Two-Stage Backtesting Workflow

```mermaid
flowchart LR
    RAW["AMP MT5 Raw M1 Contracts (579 contracts, 8 commodities)"] --> OPT2["Dual Dataset in /home/antigravity/market_data/amp_mt5/"]
    OPT2 --> ST1["Stage 1 - Option A: Fast Screening (MT5 Custom Symbols SHAT_*, 10y M1 OHLC)"]
    ST1 -->|"Promising Strategy Candidate"| ST2["Stage 2 - Option B: High-Fidelity Validation (Real AMP Contracts + roll_schedule.csv + Real Ticks Model=2)"]
    ST2 --> LIVE["AMP Demo Soak Test -> Live"]
```

- **Stage 1 (Active Now — Option A):** Run fast 10-year (WTI: 6.6-year) Strategy Tester screening inside AMP MT5 using the 8 tradeable **`SHAT_*`** Custom Symbols (`Model=1: 1 minute OHLC`).
- **Stage 2 (For Successful Candidates — Option B):** Validate winning strategies contract-by-contract against **untouched real AMP contracts** (`contracts/<ROOT>/<CONTRACT>/` or directly on AMP's server) strictly within each contract's active front-month window from `roll_schedule.csv`, using **`Model=2` (Every tick based on real ticks)** to verify real spreads, intra-minute SL/TP order, slippage, and rollover exit costs.

---

## 3. Local Disk Dataset Inventory (`/home/antigravity/market_data/amp_mt5/`)

### Folder Structure
- **`contracts/<ROOT>/<CONTRACT>/{M1,M5,M15,M30,H1,H4,D1}.csv`** (`5.0 GB`) — **100% untouched individual futures contracts** (real exchange prices, UTC+0 timestamps, LF line endings, `real_volume` preserved).
- **`continuous_backadjusted/<ROOT>/{M1,M5,M15,M30,H1,H4,D1}.csv` + `roll_schedule.csv`** (`2.2 GB`) — **volume-rolled Panama additive back-adjusted series** (anchored to current front-month prices; `M1.csv` includes the `contract` column and `roll_schedule.csv` logs every roll timestamp, from/to contract, and price spread).
- **`amp_native_continuous/{GCE,CLE,ZSE}/{M1..D1}.csv`** (`738 MB`) — AMP's server-provided `@GCE`, `@CLE`, and `@ZSE` feeds (`2016-01 .. 2026-12`) for reference comparison.
- **`build_dataset.cpp` / `build_dataset`** & **`Import_SHAT_CustomSymbols.mq5`** — reusable C++20 dataset builder and MQL5 Custom Symbol importer.

### Downloaded Commodities (8 Active — All 7 Timeframes: `M1`, `M5`, `M15`, `M30`, `H1`, `H4`, `D1`)

| Root | Commodity | Exchange | Individual Contracts | Date Range (UTC) | Cont M1 Bars | Cont M15 Bars | Cont H1 Bars | Cont D1 Bars | Volume Rolls |
| :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| **GCE** | Gold | COMEX | 62 | `2016-08-01 .. 2026-12-24` | 2,686,255 | 213,460 | 58,160 | 3,247 | 50 |
| **SIE** | Silver | COMEX | 53 | `2016-08-01 .. 2026-12-24` | 2,794,967 | 217,192 | 57,920 | 3,242 | 49 |
| **CLE** | WTI Crude Oil | NYMEX | 122 | `2016-08-01 .. 2026-12-24` | 3,392,895 | 244,385 | 62,118 | 3,303 | 108 |
| **NGE** | Natural Gas | NYMEX | 122 | `2016-08-01 .. 2026-12-24` | 2,750,964 | 229,874 | 60,694 | 3,282 | 110 |
| **CPE** | Copper | COMEX | 53 | `2016-08-01 .. 2026-12-24` | 3,334,558 | 244,252 | 62,231 | 3,293 | 49 |
| **PLE** | Platinum | NYMEX | 42 | `2016-08-02 .. 2026-12-24` | 2,661,080 | 229,865 | 60,379 | 3,291 | 39 |
| **ZSE** | Soybeans | CBOT | 73 | `2016-08-01 .. 2026-12-24` | 2,340,427 | 186,222 | 50,140 | 2,774 | 57 |
| **ZCE** | Corn | CBOT | 52 | `2016-08-01 .. 2026-12-24` | 2,081,844 | 184,565 | 50,002 | 2,748 | 42 |

### Google Drive Backup & Restore (`SHATrade_BacktestData_AMP_2026-12`)

The complete `~8.0 GB` dataset is backed up as compressed `.tar.gz` archives (`~1.37 GB` total) in private Google Drive folder [`SHATrade_BacktestData_AMP_2026-12`](https://drive.google.com/drive/folders/1trgjtecqn5p5DnMIoHFX72zmmXCqiWYT) (folder ID `1trgjtecqn5p5DnMIoHFX72zmmXCqiWYT`):

| File | Size | Contents | Drive File ID | SHA-256 |
| :--- | ---: | :--- | :--- | :--- |
| `amp_mt5_continuous_backadjusted.tar.gz` | `390.7 MB` | `continuous_backadjusted/` (all 8 roots, M1..D1 + `roll_schedule.csv`) | `16xDybY9gDL7_p6uJ6m3Gd0qNLHFHzgVu` | `10495c1d411198dc7410d90c3ac8201e8853b05cd280b6d63f2e2cc0f03a0670` |
| `amp_mt5_contracts_energy.tar.gz` | `374.5 MB` | `contracts/{CLE,NGE}/` (244 untouched individual contracts) | `153aMK7sgOyhEfa3xocVurnLoiPx1pMRI` | `5e9d166266a100eadcec551fc4bef61359e1ccfa32bf4aea194f6a37d1937885` |
| `amp_mt5_contracts_metals.tar.gz` | `315.7 MB` | `contracts/{GCE,SIE,CPE,PLE}/` (210 untouched individual contracts) | `1nlgrI4lKS6isfG-ZhlqZL_3HrLLhn9FS` | `eb79f3a7527b3b0aa199369f7d34454948b52176d414717e9d47aaa60ac1f54c` |
| `amp_mt5_contracts_grains.tar.gz` | `147.8 MB` | `contracts/{ZSE,ZCE}/` (125 untouched individual contracts) | `1pNRyolQmoN9DpGSjaCcH2XxvYUSUjGKW` | `903266a378842031594b12517133272735ce33b402d7cf85371c5c2773538c69` |
| `amp_mt5_native_and_tools.tar.gz` | `143.1 MB` | `amp_native_continuous/{GCE,CLE,ZSE}/`, `build_dataset.cpp`, `Import_SHAT_CustomSymbols.mq5`, `MANIFEST.md` | `12LQru9xJ7uuWF_vgOgaQoiZQJ1VboDq5` | `2570f68dad03726b89e23ef7ea31efc21db2fbd2c8596398d5c1dbbec76bd23d` |
| `SHA256SUMS.txt` | `497 B` | Checksum file for verifying all 5 archives | `10nSFvK9r37fcpmZaSZObaGGKt0sy_ucf` | — |
| `MANIFEST.md` | `1.9 KB` | Dataset build summary | `1aA5yuZZONydB3eXMcNRDzgAmXP96KVX1` | — |

To restore onto any machine after downloading all files into a directory:
```bash
sha256sum -c SHA256SUMS.txt
mkdir -p /home/antigravity/market_data/amp_mt5
for f in amp_mt5_*.tar.gz; do tar -xzf "$f" -C /home/antigravity/market_data/amp_mt5; done
```

---

## 4. MT5 Strategy Tester Custom Symbols (Option A — Installed in AMP MT5)

All 8 custom symbols live under the **`SHATrade`** custom symbol group in AMP MT5 (`SYMBOL_TRADE_MODE_FULL`, `SYMBOL_EXPIRATION_TIME = 0`, `stop_level = 0`, `freeze_level = 0`, `EXCHANGE` execution, `FOK|IOC` filling, whole contracts `1..100000`). **Sessions:** All 8 symbols are explicitly set to 24×7 trade/quote sessions (`00:00–24:00` Sun–Sat, also built into `Import_SHAT_CustomSymbols.mq5`) so Strategy Tester never inherits live holiday/DST session closures from the cloned template contract — exchange breaks, weekends, and holidays are already naturally absent from the historical M1 bar data. MT5 automatically builds `M5` through `MN1` from the imported M1 bars.

| MT5 Custom Symbol | Cloned Template | Digits / Tick Size | Tick Value | Margin (Init) | Imported M1 Bars | Verified D1 Bars | Date Range (UTC) | Price Range | Display Shift |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- | :--- | ---: |
| **`SHAT_GCE`** | `GCEG27` | `1` / `0.1` | `$10.00` | `$6,068` | 2,686,255 | 3,247 | `2016-08-01 .. 2026-12-24` | `1941.1 .. 5782.1` | `+0.0` |
| **`SHAT_SIE`** | `SIEH27` | `3` / `0.005` | `$25.00` | `$21,354` | 2,794,967 | 3,242 | `2016-08-01 .. 2026-12-24` | `19.950 .. 124.840` | `+0.0` |
| **`SHAT_CLE`** | `CLEG27` | `2` / `0.01` | `$10.00` | `$1,932` | 2,244,997 | 2,082 | `2020-05-01 .. 2026-12-24` | `18.32 .. 153.24` | **`+50.0`** |
| **`SHAT_NGE`** | `NGEG27` | `3` / `0.001` | `$10.00` | `$4,437` | 2,750,964 | 3,282 | `2016-08-01 .. 2026-12-24` | `2.379 .. 13.853` | `+0.0` |
| **`SHAT_CPE`** | `CPEH27` | `4` / `0.0005` | `$12.50` | `$3,162` | 3,334,558 | 3,293 | `2016-08-01 .. 2026-12-24` | `2.9665 .. 7.0455` | `+0.0` |
| **`SHAT_PLE`** | `PLEF27` | `1` / `0.1` | `$5.00` | `$1,452` | 2,661,080 | 3,291 | `2016-08-02 .. 2026-12-24` | `765.3 .. 2969.6` | `+0.0` |
| **`SHAT_ZSE`** | `ZSEH27` | `2` / `0.25` | `$12.50` | `$759` | 2,340,427 | 2,774 | `2016-08-01 .. 2026-12-24` | `468.25 .. 1590.25` | `+0.0` |
| **`SHAT_ZCE`** | `ZCEH27` | `2` / `0.25` | `$12.50` | `$363` | 2,081,844 | 2,748 | `2016-08-01 .. 2026-12-24` | `261.50 .. 848.50` | `+0.0` |

> **Important note on `SHAT_CLE` (`+$50.0` constant shift):** Avoid using `%`-of-price trailing (`PM_TRAIL_PERCENT`) on `SHAT_CLE`, because adding a constant `+$50.0` changes percentage price scale while keeping **tick size, ATR, EMA crossovers, fixed-tick stops, and dollar PnL 100% exact**.

### Verified MT5 Strategy Tester Smoke Runs (`Main.ex5`, EMA21/55 Sample, H1, `$100,000` Deposit, `Model=1`)

| Symbol | Test Window | Bars / Ticks | History Quality | Trades | Framework Errors | Elapsed |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| `SHAT_GCE` | `2016.08.01 .. 2026.12.24` (10.4y) | `58,021` / `10,128,581` | `93%` | `422` | **`0`** | `16.3s` |
| `SHAT_CLE` | `2020.05.01 .. 2026.12.24` (6.6y) | `39,263` / `8,478,054` | `99%` | `315` | **`0`** | `13.9s` |

---

## 5. Decisions Log & Rationale

| ID | Date | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| **BD-01** | 2026-12-27 | **Use `AMPGlobalUSA-Demo` as primary futures data source** | Free AMP MT5 demo provides 10+ years of real CME/COMEX/NYMEX/CBOT M1 history (`real_volume`) plus real ticks back to 2020. |
| **BD-02** | 2026-12-27 | **Focus on 8 commodities (`GCE`, `SIE`, `CLE`, `NGE`, `CPE`, `PLE`, `ZSE`, `ZCE`)** | User selected metals, energy (including WTI `CLE`), and grains. |
| **BD-03** | 2026-12-27 | **Delete Palladium (`PAE`)** | AMP stopped listing Palladium contracts after `PAEH21` (March 2021, 0 active contracts), making it unusable for current trading/validation. |
| **BD-04** | 2026-12-27 | **Store dual Option 2 layout (`contracts/` + `continuous_backadjusted/` + `roll_schedule.csv`)** | Naive unadjusted stitching creates massive phantom roll gaps (e.g., `NGE` `+13.0%` on Nov 20, 2026 and `-10.2%` on Dec 22, 2026; `CLE` `-4.5%` on Sep 18, 2026). Keeping untouched individual contracts preserves exact execution prices while back-adjusted series + roll schedule enable clean indicator warm-up. |
| **BD-05** | 2026-12-27 | **Keep CSV dataset outside Git; back up compressed archives to private Google Drive** | `~8.0 GB` of market data exceeds GitHub's `100 MB`/file limit (`M1.csv` files are `133–242 MB`) and would bloat clones/CI. Compressed `.tar.gz` archives (`~1.37 GB`) are stored in private Google Drive (`SHATrade_BacktestData_AMP_2026-12`), while this lightweight Markdown inventory + SHA-256 checksums live in Git. |
| **BD-06** | 2026-12-27 | **Use M1 bars for 10-year storage; reserve Real Ticks (`Model=2`) for Stage 2** | 10 years of real ticks across 8 commodities would require `~500 GB–1 TB` (exceeding VM disk). M1 OHLC (`Model=1`) is fast and reliable for M15/H1/H4/D1 bar-close screening; AMP MT5 `Model=2` real ticks validate final winners directly from AMP's server cache. |
| **BD-07** | 2026-12-27 | **Adopt Option A (`SHAT_*` Custom Symbols) now; defer Option B (real-contract batch runner) to successful candidates** | Option A allows 1-click multi-year screening in MT5 Strategy Tester immediately; Option B provides final zero-stitching real-tick verification only for strategies that pass Option A. |
| **BD-08** | 2026-12-27 | **Start `SHAT_CLE` (WTI) from `2020-05-01` with a constant `+$50.0` display shift** | Excludes the April 2020 negative-oil crash, and compensates for `-$53` of cumulative 2021–2026 WTI backwardation that pushed May 2020–Jan 2021 additive back-adjusted lows down to `-$31.68` (MT5 rejects prices `<= 0`). The constant `+$50.0` shift keeps prices positive (`18.32 .. 153.24`) with zero impact on ticks, ATR, EMA signals, or dollar PnL. |
| **BD-09** | 2026-12-27 | **Calibrate AMP server offset to UTC+0 (`-360` CST / `-300` CDT)** | Verified live on `AMPGlobalUSA-Demo` (`srv_minus_gmt_min = 0`, CME daily break `22:00–23:00 UTC`), updated in `presets/AMP_CME_MES_Live.set` (PR #12). |

---

## 6. Known Caveats & Refresh Notes

- **Contract size & account equity:** The 8 `SHAT_*` symbols clone full-size contracts (`GCE` `$6,068` margin, `SIE` `$21,354` margin, `NGE` `$4,437` margin). Use a test deposit appropriate for the contract (e.g., `$100,000` for full-size metals/energy, or switch to micro contracts like `MGC`/`SIL`/`MCL`/`MNG` for smaller live accounts).
- **AMP intraday margin cutoff on non-Equity commodities:** CME metals/energy/grains have different holiday halt times than Equity Index futures (`presets/AMP_CME_MES_Live.set` is calibrated for CME Equity Index `MES`/`ES`/`MNQ`). When moving a commodity strategy to live trading, verify its specific CME/NYMEX/COMEX/CBOT session and holiday halt schedule.
- **Re-importing custom symbols:** To rebuild `SHAT_*` symbols after adding newer bars, re-run `/home/antigravity/market_data/amp_mt5/build_dataset` and `/home/antigravity/market_data/amp_mt5/Import_SHAT_CustomSymbols.mq5` inside AMP MT5.
