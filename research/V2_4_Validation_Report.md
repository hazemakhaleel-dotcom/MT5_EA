# SHATrade V2.4c — Strategy Validation & Stage 3 Sign-Off Report

**Branch:** `research/v2.4-blueprint` (branched from `research/v2.3-blueprint` at `6722b01`; **zero edits** to `SHATrade/`, `presets/`, `tests/`, `research/scripts/mt5_parity_engine.py`, `research/scripts/mt5_parity_core.cpp`, `research/scripts/libmt5parity.so`, V1.4/V2.3 files, or the Google Doc)  
**Specification:** [SHATrade Strategy Design — Live Brainstorming & Decisions](https://docs.google.com/document/d/1Rd4ushWVHh-0I_mAs_XygmO7HeuIdHobIWHE4_YTJWg/edit) (**Section 14 Locked V2.4c Plan** — Three-Round Hardened Portfolio-Layer & Capacity Upgrade)  
**Test Window:** `2016-08-01 .. 2026-12-30` (`2016` partial warmup kept separate; `2017–2026` = `10` full independent calendar years)  
**Firewall & Causality:** Step 1 `ZT_D_TOM_LS` forensic audit & canonical H1 gate ran strictly `< 2022-01-01 UTC` (`0` H2 bars loaded); locked pre-H2 to [v2_4_step1_frozen_lock.json](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step1_frozen_lock.json) before Step 2 evaluated H2; `ZoneInfo("America/Chicago")` CME Trade Date (`17:00 CT` roll); zero parameter tuning; all **11 V2.3 Hard Pass/Fail Gates** and **3 Stretch Targets** unchanged

> [!CAUTION]
> **HARD STOP AT STAGE 3 — DO NOT PROMOTE TO MQL5 YET:** Zero files under `SHATrade/`, `presets/`, or `tests/` have been modified. The single pre-H2 locked official portfolio **`V2_4_OFFICIAL_5SLV`** (`4` sectors / `4` symbols / `5` sleeves) **surged dramatically** in fresh-year profitability (`+256.03%`, `9/10` green), Monte Carlo `P(Green)` (**`84.5%` full / `87.8%` ex-2026**, beating the `80%` Stretch Target), and zero-leakage Walk-Forward (`5/7`, **`+\$23,881`** vs V2.3's `+\$5,343`). However, it scored **`9/11` Hard Gates PASS and `2/11` FAIL** at `\$15,000`: **Gate #1** staggered median CAGR **`10.87%` vs `>= 15.0%`** and **Gate #9** stressed `3t` PF **`1.197` vs `>= 1.200`** (missed by `-0.003`).

---

## 1. Executive Verdict & Complete Unchanged Scorecard

### 1.1 Pre-H2 Locked Official Portfolio (`V2_4_OFFICIAL_5SLV`)

Because canonical live-faithful **`ZT_D_TOM_LS`** **PASSED** the unchanged V2.3 H1 Slow gate strictly on H1 (`2016–2021`) — `116` trades, `PF_2t = 1.439`, **`5/5` green H1 years**, `exBest = +\$1,912.41`, `t-stat = 1.213`, `0 SO` — the pre-committed rule locked:

- **Official Graduation Portfolio:** **`V2_4_OFFICIAL_5SLV`** (`4` sectors, `4` symbols, `5` two-sided self-contained sleeves):
  - **Slow (OVN):** `MGC_A_TL_H4H1_B` (Metals, two-sided `Both L+S`), **`ZT_D_TOM_LS`** (`mod_rank = 1`, canonical CME Trade Date + untouched pre-FND `contracts/TUA/` + roll-cleaned front-month ATR/Hurricane) + `ZT_A_CTA_DON55_B` (`mod_rank = 2`; `CCompositeStrategy` priority: open trade holds, flat tie-break `D_TOM_LS > A_CTA_DON55_B`, `max_concurrent_same_sym == 1`), `M6E_B_DKELT15_B` (FX).
  - **Fast (Day, flat `<= 12:55 p.m. CT` / `11:55 a.m. CT` early closes):** `ZME_F3_CBOT_RTH_K10` (Grains; inherited Option 1 `+0.13%` C2R tolerance).
- **Explicit Exclusions Preserved:** `M6B_B_DKELT15_B` strictly excluded (`H1 t-stat 0.757 < 0.80`); `MGC_A_TL_H4H1_B` strictly two-sided (zero H2 short-leg pruning).
- **Block 6 Ablation Row Only:** `V2_4_CORE_4SEC` (exact 4 V2.3 sleeves + 4 V2.4c Block 6 fixes; not eligible as official pick).

### 1.2 Unchanged 11 Hard Pass/Fail Gates (`\$15,000` Primary unless noted)

| # | Hard Gate (Unchanged V2.3 Bar) | Threshold | `V2_4_OFFICIAL_5SLV` (`\$15k`) | `V2.3` Baseline | `\$12.5k` Floor Note | Status |
| :---: | :--- | :--- | :--- | :--- | :--- | :---: |
| 1 | Median staggered CAGR (`2t`) | `>= 15.0%` | **`10.87%`** (`0t`: `12.91%`; `2017-01`: `11.80%`) | `8.52%` (FAIL) | `11.23%` (`0t`: `12.36%`) | **FAIL** |
| 2 | 6 staggered starts in `±15%` (`2t`), `0 SO` | `6/6`, `0 SO` | **`6/6`** (`-9.38%` to `+8.37%`), **`0 SO`**, `0` EK | `6/6` (PASS) | `6/6` (`-3.07%` to `+4.14%`), `0 SO` | **PASS** |
| 3 | Max compounded DD (`2t`, 6 staggered) | `<= 25.0%` | **`23.28%–23.99%`** (multi-reg `2020`: `26.51%`, `2022`: `25.80%`) | `19.74%–21.87%` (PASS) | `23.69%–24.63%` (`2020–22`: `25.8–26.7%`) | **PASS** |
| 4 | 4 multi-regime starts (`2018/19/20/22`, `2t`) | `> 0%`, `0 SO` | **`+9.91%`, `+12.10%`, `+8.28%`, `+7.79%`**, `0 SO` | All `+`, `0 SO` (PASS) | `+8.45%, +8.76%, +9.48%, +3.17%`, `0 SO` | **PASS** |
| 5 | Fresh-deposit years green at `2t` (`17–26`) | `>= 8/10` | **`9/10`** (red: `2026 -12.95%`, `EK=1`) | `8/10` (PASS) | `8/10` (red: `2023`, `2026`) | **PASS** |
| 6 | Fresh-deposit years green at `0t` (`17–26`) | `>= 9/10` | **`9/10`** (red: `2026 -5.31%`, `EK=1`) | `9/10` (PASS) | `8/10` (red: `2023`, `2026`) | **PASS** |
| 7 | Fresh-Year MC `P(Green)` (`2t`, 1,000 trials) | `>= 75.0%` | **`84.5%`** (`full_17_26`) / **`87.8%`** (`ex26_17_25`) | `73.7%/74.7%` (FAIL) | `75.5%` / `79.5%` | **PASS** |
| 8 | Fresh-Year MC `P(SO)` (`0t` & `2t`) | `= 0.0%` | **`0.0%`** across all 4 `\$15k` runs | `0.0%` (PASS) | `0.0%` across all 4 `\$12.5k` runs | **PASS** |
| 9 | Stressed `3t` stop-slippage survival | `PF >= 1.20`, `0 SO` | **`PF 1.197`** (`H2 1.135`), `9/10` grn, `0 SO` | `1.308` (PASS) | `PF 1.203`, `8/10`, `0 SO` | **FAIL** |
| 10 | Crisis Margin (`1.25x` OVN + `2.0x` Fast) | `0 SO` | **`0 SO`** comp & FY (`cond_highvol` & `full_10y`) | `0 SO` (PASS) | `0 SO` comp & FY (peak mg `45.8%`) | **PASS** |
| 11 | Sector `<= 50%`, `>= 2` short, netting `= 1` | Pass all | Comp max **`37.6%`** (Grains), FY max **`47.9%`** (Rates)*, `4/4` shorting (`3/4` net `> 0`), **`max_same = 1`** | Comp `43.1%`, FY `45.7%` (PASS) | Comp max `39.4%`, FY max `43.5%`, `max_same = 1` | **PASS** |

*\*At `\$15k, 0t` fresh-year, Rates was `50.1%` (`0.1%` over `50%`); at primary `\$15k, 2t`, Rates was `47.9%` FY and `35.6%` compounded.*

### 1.3 Stretch Targets (`\$15,000`, `2t`)

| Stretch Target | Threshold | `V2_4_OFFICIAL_5SLV` | Status |
| :--- | :--- | :--- | :---: |
| Median staggered CAGR | `>= 18.0%` | `10.87%` | **MISS** |
| Fresh-deposit years green | `10/10` | `9/10` (`V2_4_CORE_4SEC` hit `10/10` at `0t`) | **MISS** |
| Fresh-Year MC `P(Green)` | `>= 80.0%` | **`84.5%` full / `87.8%` ex-2026** | **HIT** |

### 1.4 V2.3 vs V2.4c Side-by-Side (Isolating Block 6 Fixes vs `ZT_D_TOM_LS`)

| Portfolio (`\$15,000, 2t`) | `tr/yr` | `avg_q` / `max_q` | `PF Full` (`H1 / H2`) | `FY Gain` (`grn/10`) | `COMP Final` (`CAGR / cDD`) | Staggered Med | `MC P(Green)` (`full/ex26`) | `WF 7y` (`sum`) | `3t PF` | `c17 EK` |
| :--- | :---: | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `V2_3_OFFICIAL_4SEC` | `62.6` | `1.63 / 3` | **`1.307`** (`1.437 / 1.214`) | `+126.60%` (`8/10`) | `\$36,387` (`9.29% / 19.74%`) | `8.52%` | `73.7% / 74.7%` | `4/7` (`+\$5,343`) | **`1.308`** | `0` |
| `V2_4_CORE_4SEC` *(ablation)* | `56.2` | `1.76 / 8` | `1.237` (`1.338 / 1.123`) | `+164.15%` (`8/10`) | `\$31,832` (`7.83% / 25.14%`) | `7.51%` | `77.0% / 79.2%` | `6/7` (`+\$14,412`) | `1.215` | **`1`** |
| **`V2_4_OFFICIAL_5SLV`** *(official)* | **`92.9`** | **`1.93 / 11`** | `1.216` (`1.356 / 1.149`) | **`+256.03%` (`9/10`)** | **`\$45,667` (`11.80% / 23.31%`)** | **`10.87%`** | **`84.5% / 87.8%`** | **`5/7` (`+\$23,881`)** | `1.197` | **`0`** |

**Critical Insight:** The 4 Block 6 fixes alone (`V2_4_CORE_4SEC`) lifted fresh-year returns (`+164.15%`) and MC `P(Green)` (`77.0%/79.2%`), **but** tripped the `-25%` Emergency Kill in `2023`/`2026` on compounded runs, dragging `c17_cagr_pct` down to `7.83%`. Adding bug-fixed canonical **`ZT_D_TOM_LS`** (`V2_4_OFFICIAL_5SLV`) prevented Emergency Kill trips completely (`c17_ek_trips = 0`), lifted trades/yr from `62.6` → `92.9`, doubled fresh-year return (`+256.03%`), quadrupled Walk-Forward profit (`+\$23,881`), and drove MC `P(Green)` to **`84.5%` / `87.8%`**. Why did `COMP` (`+\$30,667`) lag `FY` (`+\$38,405`)? After compounding to `\$46,689` by end-2022 (`+48.9%` in `2022`), all 5 sleeves drew down together in `2023` (`-\$6,588`, `-14.1%` at `avg_q = 1.92`) and `2026` (`-\$3,137`, `-6.4%` at `avg_q = 1.74`), showing that **portfolio-level PF (`1.216` at `2t`, `1.197` at `3t`)** — not margin or risk caps (`skip_counts = {'per_sym': 72}`, `0` clamp-to-fit skips) — is now the binding constraint on compounding above `12%` CAGR.

---

## 2. Step 1 — H1-Only `ZT_D_TOM_LS` Forensic Diff & Canonical Gate Verdict

Source files: [v2_4_step1_zt_tom_forensic_diff.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step1_zt_tom_forensic_diff.csv), [v2_4_step1_zt_tom_canonical_h1.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step1_frozen_lock.json), [v2_4_6block_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v2_4_6block_engine.py). **Strictly `< 2022-01-01 UTC` (`0` H2 bars loaded).**

### 2.1 Exact Penny Attribution: V1.4 (`+\$3,181.27`) vs V2.3 (`+\$1,502.92`)

| Forensic Step (Diagnostic Only — Continuous `TUA`, H1) | `tr_h1` | `PF_2t` | `Net_2t` | `Delta vs Prev` | `t-stat` | `exBest_2t` | Exact Root Cause |
| :--- | :---: | :---: | ---: | ---: | ---: | ---: | :--- |
| `V2.3` (`SP3`, no Hur, `hold=0`) | `128` | `1.148` | `+\$1,502.92` | — | `0.510` | `-\$109.76` | Baseline V2.3 port (`1` spread skip) |
| `+ Always-On Hurricane Guard` | `123` | `1.261` | `+\$2,368.70` | **`+\$865.78`** | `0.828` | `+\$756.01` | Removed `5` unguarded 2016/2019 trades |
| `+ hold_bars = 7` | `123` | `1.333` | `+\$2,931.27` | **`+\$562.57`** | `1.026` | `+\$1,318.59` | Fixed `2016-10-25` running past 7 bars into SL |
| `+ MaxSpread 10t vs 3t` | `123` | `1.372` | `+\$3,181.27` | **`+\$250.00`** | `1.120` | `+\$1,568.59` | `3t` skipped `2019-08-25` Sunday phantom bar, re-entered `08-26` (`-\$293.56` vs `-\$43.56`) |

*Exact reconciliation:* `\$1,502.92 + \$865.78 + \$562.57 + \$250.00 = \$3,181.27` (`121` identical matched trades; `\$7.81` difference vs V1.4 CSV `\$3,173.46` came solely from `end_ts = H2_START` EOD-closing the Dec 2021 trade vs running into Jan 2022).

### 2.2 Calendar & Reopen-Minute Spread Audit (H1 Pre-FND `contracts/TUA/`)

- **UTC vs CME `17:00 CT` Trade Date (H1):** UTC `D1.csv` had `1,742` rows including **`335` Saturday/Sunday phantom bars**; CME `17:00 CT` Trade Date yielded **`1,395`** clean Mon–Fri sessions (`1,898` stray weekend/maintenance M1 ticks dropped across `22` H1 contracts; `0` missing pre-FND entry days).
- **Pre-FND TOM Entry Reopen Spreads (`H1`, ticks):** **`0` entries `> 3t`** across every clock mark:
  - `17:00 CT`: `n=112`, `med=1.0t`, `p90=1.0t`, `max=2.0t` (`gt3t=0`)
  - `17:01 CT`: `n=80`, `med=1.0t`, `p90=1.0t`, `max=2.0t` (`gt3t=0`)
  - `17:05 CT`: `n=48`, `med=1.0t`, `p90=1.0t`, `max=2.0t` (`gt3t=0`)
  - `18:00 CT`: `n=37`, `med=1.0t`, `p90=1.0t`, `max=2.0t` (`gt3t=0`)
  - `00:00 UTC`: `n=48`, `med=1.0t`, `p90=1.0t`, `max=2.0t` (`gt3t=0`)

### 2.3 Official Canonical `ZT_D_TOM_LS` H1 Gate Verdict & Post-Lock H2 Stability

Single canonical config (zero tuning): CME `17:00 CT` Trade Date, `MaxSpread = 3t`, untouched pre-FND `contracts/TUA/` M1 Bid/Ask fills, roll-cleaned front-month daily TR `ATR(14)` / `ATR_MA50` + Always-On Hurricane Guard, `SL 2.0x / hold 7`.

- **H1 (`2016–2021`, pre-H2 lock):** `tr=116` (`61L/55S`), `PF_0t = 1.481`, **`PF_2t = 1.439`**, `net_2t = +\$3,571.97`, **`5/5` green** (`2017:+\$12.31, 2018:+\$154.40, 2019:+\$408.76, 2020:+\$2,732.44, 2021:+\$268.19`), `exBest = +\$1,912.41`, `t-stat = 1.213`, `0 SO`, `skips_spread = 0`, `skips_brk = 0`, `h1_med_sl_usd = \$313.88` (`P90 = \$551.38`). Four H1 pre-FND thin reopen fills occurred `11–70 min` after front open (`TUAZ7 +\$87.69`, `TUAH8 -\$177.94`, `TUAM8 +\$56.44`, `TUAZ21 +\$136.12`; `0` additional delayed fills in H2!).
- **Single-Shot Untouched H2 (`2022–2026`, `2t`, [v2_4_step2_zt_tom_stability_tail.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_zt_tom_stability_tail.csv)):** `BASE` achieved **`114 tr`, `PF_2t = 1.331`, `+\$6,471.38` (`3/5` grn)** -> **Full 10y: `230 tr`, `PF_2t = 1.363`, `+\$10,043.35` (`8/10` grn)**.
- **`±20%` Stability (`5/5` profitable H1, H2, and Full 10y):** `sl_m=1.6` (`H1 1.405 / H2 1.235 / Full 1.283`), `sl_m=2.4` (`1.394 / 1.337 / 1.354`), `l_rem=4` (`1.388 / 1.517 / 1.474`), `l_rem=6` (`1.484 / 1.319 / 1.370`).
- **Worst-5 Tail Trades:** R-multiples `-0.686R` to `-1.022R` (zero gap blowouts; SVB-week `2023-03-26` `\$2,215.44` stop and `2023-05-01` `\$1,285.75` stop are filtered automatically by the `6%` Slow cap on `\$15k`).

---

## 3. Step 2 — Full Shared-Account Validation (`V2_4_OFFICIAL_5SLV`)

Source CSVs: [v2_4_step2_portfolios.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_portfolios.csv), [v2_4_step2_slippage_ladder.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_slippage_ladder.csv), [v2_4_step2_yearly.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_yearly.csv), [v2_4_step2_sleeves_yearly.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_sleeves_yearly.csv), [v2_4_step2_staggered.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_staggered.csv), [v2_4_step2_multiregime.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_multiregime.csv), [v2_4_step2_crisis_margin.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_crisis_margin.csv), [v2_4_step2_walkforward.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_walkforward.csv), [v2_4_step2_montecarlo.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_montecarlo.csv), [v2_4_step2_sectors.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_sectors.csv), [v2_4_step2_corr.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_corr.csv).

### 3.1 Slippage Ladder (`V2_4_OFFICIAL_5SLV`, `\$15k` / `\$12.5k` / `\$10k`)

| Deposit | Slip | `tr_17_26` (`L / S`) | `avg_q / max_q` | `PF Full` (`H1 / H2`) | `FY Gain` (`ex-26`) | `grn/10` | `COMP Final` (`CAGR / cDD`) | `EK / SO` |
| ---: | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :---: |
| **`\$15,000`** | `0t` | `927` (`399 / 528`) | `2.26 / 12` | `1.268` (`1.495 / 1.158`) | `+287.49%` (`+292.79%`) | `9/10` | `\$58,182.30` (`14.55% / 20.71%`) | `0 / 0` |
| **`\$15,000`** | `1t` | `927` (`399 / 528`) | `2.12 / 11` | `1.277` (`1.480 / 1.178`) | `+275.78%` (`+282.31%`) | `9/10` | `\$57,691.29` (`14.45% / 21.63%`) | `0 / 0` |
| **`\$15,000`** | **`2t`** | **`927` (`399 / 528`)** | **`1.93 / 11`** | **`1.216` (`1.356 / 1.149`)** | **`+256.03%` (`+268.98%`)** | **`9/10`** | **`\$45,667.03` (`11.80% / 23.31%`)** | **`0 / 0`** |
| **`\$15,000`** | **`3t`** | `927` (`399 / 528`) | `1.87 / 10` | **`1.197`** (`1.325 / 1.135`) | `+243.39%` (`+257.50%`) | `9/10` | `\$42,914.65` (`11.11% / 23.81%`) | `0 / 0` |
| `\$12,500` | `0t` | `926` (`398 / 528`) | `1.89 / 11` | `1.241` (`1.456 / 1.151`) | `+191.59%` (`+197.65%`) | `8/10` | `\$45,888.02` (`13.92% / 22.61%`) | `0 / 0` |
| `\$12,500` | `1t` | `925` (`398 / 527`) | `1.86 / 10` | `1.227` (`1.434 / 1.138`) | `+181.78%` (`+189.14%`) | `8/10` | `\$43,715.15` (`13.37% / 23.37%`) | `0 / 0` |
| `\$12,500` | `2t` | `925` (`398 / 527`) | `1.62 / 9` | `1.204` (`1.405 / 1.103`) | `+166.55%` (`+175.21%`) | `8/10` | `\$37,486.65` (`11.63% / 23.94%`) | `0 / 0` |
| `\$12,500` | `3t` | `925` (`398 / 527`) | `1.52 / 8` | `1.203` (`1.384 / 1.104`) | `+155.63%` (`+165.60%`) | `8/10` | `\$36,111.71` (`11.22% / 24.84%`) | `0 / 0` |
| `\$10,000` | `0t` | `924` (`397 / 527`) | `1.82 / 12` | `1.247` (`1.531 / 1.132`) | `+214.82%` (`+224.82%`) | `8/10` | `\$43,183.84` (`15.79% / 22.91%`) | `0 / 0` |
| `\$10,000` | `2t` | `923` (`396 / 527`) | `1.51 / 10` | `1.216` (`1.355 / 1.148`) | `+197.23%` (`+210.46%`) | `8/10` | `\$34,830.65` (`13.32% / 24.56%`) | `0 / 0` |
| `\$10,000` | `3t` | `671` (`277 / 394`) | `1.43 / 7` | `1.248` (`1.335 / 1.156`) | `+193.90%` (`+202.22%`) | `8/10` | `\$28,156.09` (`10.93% / 25.73%`) | `1 / 0` |

*`max_concurrent_same_sym = 1` across `100%` of rows; `peak_mg_pct = 36.0%–43.4%` (`<= 50.0%` everywhere); `clamped_trades = 0` on `5SLV` (`25%` pos-mg cap & `2.25%` risk target never saturated the `50%` total margin or `12%` open-risk caps).*

### 3.2 Fresh-Deposit Yearly vs Compounded Path (`V2_4_OFFICIAL_5SLV`, `\$15,000, 2t`)

| Year | `FY \$15k, 0t` | `FY \$15k, 2t` (tr / PF / DD / SB-DK-EK) | `COMP \$15k, 2t` (`ret` / `end_eq` / `avg_q`) | `FY \$12.5k, 2t` |
| :---: | ---: | :--- | :--- | ---: |
| *2016\** | `-5.85%` | `-6.46%` (`17` / `0.431` / `7.00%` / `0-0-0`) | — | `-7.76%` |
| **2017** | `+42.82%` | **`+32.68%`** (`95` / `1.944` / `10.66%` / `1-0-0`) | `+32.7%` (`\$19,903` / `1.44`) | `+35.60%` |
| **2018** | `+7.25%` | **`+5.35%`** (`88` / `1.111` / `10.67%` / `2-0-0`) | `-4.6%` (`\$18,996` / `1.09`) | `+7.54%` |
| **2019** | `+30.68%` | **`+30.06%`** (`97` / `1.528` / `8.91%` / `0-1-0`) | `+33.8%` (`\$25,408` / `2.40`) | `+25.56%` |
| **2020** | `+24.91%` | **`+23.17%`** (`97` / `1.360` / `14.11%` / `2-1-0`) | `+11.8%` (`\$28,397` / `2.04`) | `+26.65%` |
| **2021** | `+32.79%` | **`+31.67%`** (`95` / `1.708` / `11.41%` / `1-0-0`) | `+10.4%` (`\$31,350` / `1.38`) | `+23.83%` |
| **2022** | `+78.08%` | **`+76.29%`** (`85` / `1.956` / `6.19%` / `0-0-0`) | `+48.9%` (`\$46,689` / `2.52`) | `+22.94%` |
| **2023** | `+11.52%` | **`+10.56%`** (`75` / `1.173` / `21.93%` / `1-0-0`) | `-14.1%` (`\$40,101` / `1.92`) | `-12.21%` |
| **2024** | `+38.93%` | **`+36.79%`** (`89` / `1.458` / `13.20%` / `2-1-0`) | `+12.3%` (`\$45,017` / `1.72`) | `+30.67%` |
| **2025** | `+25.82%` | **`+22.40%`** (`93` / `1.295` / `14.91%` / `2-2-0`) | `+8.4%` (`\$48,804` / `3.05`) | `+14.64%` |
| **2026** | `-5.31%` | **`-12.95%`** (`68` / `0.793` / `30.57%` / `3-0-1`) | `-6.4%` (`\$45,667` / `1.74`) | `-8.66%` |

*\*Partial Aug–Dec 2016 warmup year excluded from `10`-year tallies. Note `COMP` column uses `entry_ts` calendar year.*

### 3.3 Staggered, Multi-Regime, Crisis Stress, Zero-Leakage Walk-Forward & MC

- **6 Staggered Starts (`\$15k, 2t`, ending Dec 2026; median CAGR = `10.87%`):**
  - `2016-08`: `\$45,693.60` (`11.29%`, DD `23.28%`, dev `+3.86%`) | `2016-10`: `\$45,693.60` (`11.48%`, DD `23.28%`, dev `+5.61%`) | `2017-01`: `\$45,667.03` (`11.78%`, DD `23.31%`, dev `+8.37%`) | `2017-04`: `\$37,489.03` (`9.85%`, DD `23.99%`, dev `-9.38%`) | `2017-07`: `\$37,300.56` (`10.06%`, DD `23.91%`, dev `-7.45%`) | `2017-10`: `\$37,629.21` (`10.45%`, DD `23.93%`, dev `-3.86%`). All **`6/6`** inside `±15%`, `0 SO`, `0 EK`. (`0t`: med `12.91%`, `5/6` in band — `2017-04` `-18.33%`.)
- **4 Multi-Regime Starts (`\$15k, 2t`):** `2018`: `\$35,112.84` (`+9.91%`, DD `24.55%`) | `2019`: `\$37,401.58` (`+12.10%`, DD `23.99%`) | `2020`: `\$26,173.19` (`+8.28%`, DD `26.51%`) | `2022`: `\$21,828.44` (`+7.79%`, DD `25.80%`). All `0 SO`.
- **Crisis Margin Stress (`1.25x` OVN + `2.0x` Fast Day, active-margin `OrderCalcMargin` parity, `2t`):**
  - `\$15k cond_highvol`: `\$45,928.84` (`11.87%`, DD `23.30%`, peak mg `43.3%`, `0 SO` comp & FY).
  - `\$15k full_10y`: `\$46,039.13` (`11.89%`, DD `22.79%`, peak mg `43.9%` comp / `44.9%` FY, `0 SO` comp & FY).
  - `\$12.5k`: `cond_highvol` `\$37,889.09` (`11.75%`, `0 SO`); `full_10y` `\$38,886.03` (`12.04%`, `0 SO`).
- **7-Year Rolling Walk-Forward (`2020–2026`, `\$15k`, trailing `3y` `med_sl` — zero future leakage):**
  - `2t`: **`5/7` green**, net **`+\$23,880.94`** (`2020: +20.72%`, `2021: +30.66%`, `2022: +76.29%`, `2023: +12.24%`, `2024: +27.89%`, `2025: -3.75%`, `2026: -4.83%`, `0 SO`).
  - `0t`: **`6/7` green**, net **`+\$26,145.05`**.
- **1,000-Trial Fresh-Year Weekly Block-Bootstrap MC (`V2.3` identical harness, `seed=42`):**
  - `\$15k, 2t`: **`full_17_26` `P(Green) = 84.5%`**, `P(SO) = 0.0%`, `P05/P50/P95 = -11.82% / +25.40% / +70.46%`, `P50/P95 DD = 13.54% / 28.19%`.
  - `\$15k, 2t`: **`ex26_17_25` `P(Green) = 87.8%`**, `P(SO) = 0.0%`, `P05/P50/P95 = -10.65% / +30.06% / +68.06%`, `P50/P95 DD = 13.07% / 25.02%`.
  - `\$15k, 0t`: `full_17_26` `88.1%` / `ex26_17_25` `89.7%` (`P(SO) = 0.0%`).
  - `\$12.5k, 2t`: `full_17_26` `75.5%` / `ex26_17_25` `79.5%` (`P(SO) = 0.0%`).

### 3.4 Sector Shares, Long/Short Balance & Daily Correlations (`\$15k, 2t`)

| Scope | Sector | Trades (`L / S`) | `Net Long` | `Net Short` | `Net Total` | `PF` | Share |
| :--- | :--- | :--- | ---: | ---: | ---: | :---: | ---: |
| **Compounded** | Grains (`ZME`) | `335` (`127 / 208`) | `+\$6,896.00` | `+\$4,646.50` | `+\$11,542.50` | `1.241` | **`37.6%`** |
| **Compounded** | Rates (`ZT_D+A`) | `217` (`100 / 117`) | `+\$1,692.72` | `+\$9,231.30` | `+\$10,924.02` | `1.299` | **`35.6%`** |
| **Compounded** | FX (`M6E`) | `77` (`25 / 52`) | `+\$232.75` | `+\$5,197.25` | `+\$5,430.00` | `1.250` | **`17.7%`** |
| **Compounded** | Metals (`MGC`) | `298` (`147 / 151`) | `+\$3,380.50` | `-\$610.00` | `+\$2,770.50` | `1.077` | **`9.0%`** |
| **Fresh-Year** | Rates (`ZT_D+A`) | `211` (`97 / 114`) | `+\$6,357.05` | `+\$12,029.56` | `+\$18,386.61` | `1.641` | **`47.9%`** |
| **Fresh-Year** | Grains (`ZME`) | `306` (`110 / 196`) | `+\$6,659.00` | `+\$2,768.50` | `+\$9,427.50` | `1.295` | **`24.5%`** |
| **Fresh-Year** | FX (`M6E`) | `78` (`25 / 53`) | `+\$892.00` | `+\$5,744.25` | `+\$6,636.25` | `1.500` | **`17.3%`** |
| **Fresh-Year** | Metals (`MGC`) | `287` (`146 / 141`) | `+\$6,024.50` | `-\$2,070.00` | `+\$3,954.50` | `1.228` | **`10.3%`** |

**Daily P&L Correlation Matrix (`\$15k, 2t`, distinct `ZT_D_Slow` vs `ZT_A_Slow`):**

| | `ZT_D_Slow` | `ZM_F3_Fast` | `MGC_A_Slow` | `M6E_B_Slow` | `ZT_A_Slow` |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `ZT_D_Slow` | `1.000` | `-0.006` | `-0.012` | `0.026` | `-0.001` |
| `ZM_F3_Fast` | `-0.006` | `1.000` | `-0.056` | `0.014` | `-0.017` |
| `MGC_A_Slow` | `-0.012` | `-0.056` | `1.000` | `0.030` | `0.012` |
| `M6E_B_Slow` | `0.026` | `0.014` | `0.030` | `1.000` | `-0.000` |
| `ZT_A_Slow` | `-0.001` | `-0.017` | `0.012` | `-0.000` | `1.000` |

### 3.5 Standalone Sleeve Yearly Net P&L (`2t`, Fixed `1×` Contract, [v2_4_step2_sleeves_yearly.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_4_step2_sleeves_yearly.csv))

| Year | `MGC_A_TL_H4H1_B` | `ZT_A_CTA_DON55_B` | `ZT_D_TOM_LS` *(canon)* | `M6E_B_DKELT15_B` | `ZME_F3_CBOT_RTH_K10` |
| :---: | ---: | ---: | ---: | ---: | ---: |
| *2016\** | `-\$72.00` | `-\$344.99` | `-\$4.13` | `\$0.00` | `-\$552.50` |
| 2017 | `+\$274.00` | `-\$156.66` | `+\$12.31` | `+\$479.00` | `+\$1,906.50` |
| 2018 | `-\$62.50` | `+\$956.01` | `+\$170.00` | `+\$196.25` | `-\$587.50` |
| 2019 | `+\$498.50` | `-\$527.08` | `+\$400.95` | `+\$636.75` | `+\$840.50` |
| 2020 | `+\$1,198.50` | `+\$1,371.44` | `+\$2,732.44` | `-\$257.50` | `+\$462.50` |
| 2021 | `-\$583.50` | `+\$989.81` | `+\$268.19` | `+\$74.00` | `+\$1,802.50` |
| 2022 | `-\$529.50` | `+\$4,135.88` | `+\$3,048.25` | `+\$874.25` | `+\$2,279.50` |
| 2023 | `-\$269.00` | `+\$2,531.00` | `-\$408.19` | `-\$585.25` | `-\$630.50` |
| 2024 | `+\$899.50` | `+\$659.31` | `-\$72.25` | `-\$48.00` | `+\$1,880.50` |
| 2025 | `+\$2,497.00` | `-\$1,531.50` | `+\$2,788.31` | `+\$124.50` | `+\$379.50` |
| 2026 | `+\$338.00` | `-\$278.19` | `+\$982.44` | `-\$117.25` | `-\$761.00` |
| **17–26 Sum** | **`+\$4,261.00`** (`6/10`) | **`+\$8,150.02`** (`6/10`) | **`+\$9,922.45`** (`8/10`) | **`+\$1,376.75`** (`6/10`) | **`+\$7,572.50`** (`7/10`) |

---

## 4. Stage 3 Sign-Off Checkpoint — Decision Options

`V2_4_OFFICIAL_5SLV` is a **major leap** over V2.3 (`FY +256.03%`, `9/10` green, **MC `84.5%/87.8%`**, **WF `+\$23,881`**, `0.0%` P(SO), `-0.056..+0.030` corr, `ZT_D_TOM_LS` `8/10` green & `PF_full 1.363`), but missed **2 unchanged Hard Gates**: `#1` staggered CAGR (`10.87%` vs `15.0%`) and `#9` `3t` PF (`1.197` vs `1.200`). Please choose:

1. **Option 1 — Port `V2_4_OFFICIAL_5SLV` to MQL5 (Explicit Waiver of `#1` and `-0.003` `#9`):**
   Accept `~10.9%–11.8%` live-expected compounded CAGR (`~23–24%` cDD, `~25%/yr` median fresh-year MC return, `0%` P(SO), `92.9 tr/yr`, 100% live-faithful pre-FND `ZT_D_TOM_LS` + 4 V2.4c Block 6 upgrades).
2. **Option 2 — Hold MQL5 & Run One Final Targeted Alpha/PF Study (`V2.5`):**
   Do NOT tweak Block 6 further (it is already at `0` skips and `23.3%–24.0%` staggered cDD). Instead, either add a genuinely higher-PF uncorrelated sleeve (e.g., evaluate whether a new H1-passing Energy/Equity-Index/Rates micro or V1.4's `A_TL_H4H1_L` / `A_SESS_SL_NY_L` / `A_NOISE_SL_NY_L` clears strict V2.3 H1 + untouched H2 gates) to push portfolio PF from `1.216` → `>= 1.35` (which clears BOTH `3t PF >= 1.20` and `>= 15%` CAGR at `<= 25%` DD).
3. **Option 3 — Benchmark V1.4 (`18.91%` CAGR) Inside This Exact V2.4c Harness First:**
   Run V1.4's `TOP1_MOD` sleeves through V2.4c's exact staggered-start, crisis-margin, zero-leakage WF, and block-bootstrap MC tests for a direct apples-to-apples graduation decision.
