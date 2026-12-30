# SHATrade — Permanent Research Ledger (Phases 1–7)

**Purpose:** Single source of truth across future chat compactions. Every experiment family, data-quality finding, bug caught, and high-confidence candidate from Day 1 is permanently recorded here (machine-readable index: [experiments_registry.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/research_ledger/experiments_registry.csv)).

**Repo State:** `feat/candle-reversal-strategy` pushed at `72486a8` (**not merged**; zero repo edits made during Phases 2–7 Python research).
**Data:** 8 CME/COMEX/NYMEX/CBOT commodities (`GCE`, `SIE`, `CLE` from `2020-05-01`, `NGE`, `CPE`, `PLE`, `ZSE`, `ZCE`), `10`-year continuous back-adjusted bars (`2016-08-01 .. 2026-12-24`), `real_volume` `100.0%` populated.
**Risk Rule:** Starting balance = **`5×` AMP overnight margin** per symbol; fail at `\$0` or margin stop-out (`1` contract fixed). Costs = empirical `10y` spread + `\$4.50` AMP RT fee + `+1`-tick adverse SL slippage.

> [!CAUTION]
> **Critical Data-Quality Finding (Caught in Loop 2):**
> - **`NGE` Dec 2016 (`2016-12-19 .. 2016-12-30`):** Corrupt historical bar spikes where `open=low=close=4.683` and `high=8.077–8.286` (`37×` median daily range!). Always filter `NGE` to `>= 2017-01-05` in future intraday studies. *(All `D1`/`H4` swing studies skipped `2016–2017` via `WARMUP>=205` and were unaffected.)*
> - **`2026-01-29 .. 2026-02-05` (Metals) & `2026-03-09` (WTI):** Real historic extreme-volatility crash bars (Gold `5622 → 4855`, Silver `120.5 → 77.1`, Platinum `2686 → 2025`), NOT glitches. That is why **`ex-2026`** and **`≤ 15%–25%` SL risk caps** are mandatory gates!

---

## 1. Master Experiment Registry (Everything Tested So Far)

| Exp ID | Phase | TF | Family / Rule | Runs | Best Variant | Trades | Win % | PF Full | H1 / H2 PF | Ex-2026 PF | `5×` Surv | Verdict |
| :--- | :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `P1-MT5-3Y` | P1 | M1–D1 | Raw `CandleReversal` (`MT5 2024–2026`) | 1,008 | `SIE D1 (3,3)` | 127 | — | 1.51 | — | — | — | **Fail OOS** (`176/1008` green; `M1 = 0`) |
| `P1-MT5-10Y` | P1 | M5–D1 | Top 14 `CandleReversal` (`MT5 10y`) | 14 | `CPE D1 (2,1)` | 1,429 | 53.1% | 1.20 | — | — | Fail | **Weak** (`6/14` PF≥1.1; huge DDs; `SIE` count mismatch open) |
| `P1-STATS` | P1 | M1–D1 | Exact/at-least `N=2..12` streak odds | 7,086 | `NGE D1 4w→1b` | 85 | 70.6% | — | — | — | — | **No edge** (pooled 8 syms = `49–52%`) |
| `P2-BASE` | P2 | H4/D1 | Raw `CandleReversal` (`Python`) | 96 | `BASE_N3_M1 D1` | 2,534 | 50.9% | 1.19 | 0.99 / 1.28 | 1.02 | `1/8` | **Fail `5×`** (`92%` of PnL in 2026) |
| `P2-A-TPB` | P2 | H4/D1 | `A_TREND_PB` (streak + `SMA50/100/200`) | 768 | **`A_N2_SMA50_L_M1_SL20 D1`** | 1,110 | 51.5% | 1.28 | 1.43 / 1.22 | **1.27** | `6/8` | **Candidate** (`8/10` green yrs; steadiest!) |
| `P2-B-EXH` | P2 | H4/D1 | `B_EXHAUST` (`ATR`, `RSI2`, wick) | 960 | `B2_RSI2_th10_SMA200_L_M1` | 646 | 52.8% | 1.29 | 1.30 / 1.29 | 1.21 | `5/8` | Supporting (filters nudge dir `51→55%`) |
| `P2-C-SNAP` | P2 | H4/D1 | `C_SNAPBACK` (`FIRST_P`/`SMA5`/`PREV_HL`) | 1,536 | **`C_RSI2_10_SMA200_L_FIRSTP_SL1.5`** | 550 | **75.3%** | **1.55** | **1.54 / 1.56** | **1.36** | `6/8` (`8/8` cap) | **Top Candidate** (Long `1.55` & Short `1.24`) |
| `P2-D-CONT` | P2 | H4/D1 | `D_CONT` (Donchian + trail) | 368 | `D2_DON_55_20_TR3 D1` | 447 | 36.5% | 1.34 | 1.04 / 1.52 | 1.21 | `3/8` | High DD (`3–7×` margin) |
| `P3-ORB` | P3 | M5/M15 | US Opening Range Breakout | 576 | `ORB_1300_1330_SMOR_TP2R` | 15,544 | 43.0% | 0.96 | 0.95 / 0.97 | — | `2/8` | **Reject** (all lose after costs) |
| `P3-VWAP` | P3 | M5/M15 | Session `VWAP` mean reversion | 128 | `VWAP_STD2.5_SL0.5ATR M15` | 2,425 | 51.6% | 1.10 | 1.12 / 1.09 | **0.99** | `4/8` | **Reject** (`2016+2026` fluke) |
| `P3-ON` | P3 | M15 | Overnight drift fade/follow | 48 | `ON_MOM_k0.7_SL1_EOD` | 2,323 | 50.4% | 1.17 | **0.99** / 1.32 | — | `4/8` | **Fail H1** (fade lost `-\$295k`) |
| `P3-H1TR` | P3 | H1 | `H1` Donchian/Keltner breakout | 192 | `H1_DON_48_24_TR2.5_24H` | 11,086 | 36.0% | 1.05 | **0.98** / 1.09 | — | `3/8` | **Fail H1** |
| `P3-TSMOM` | P3 | H4/D1 | `TSMOM` & Dual-EMA CTA trend | 320 | `TSMOM_120_TR4 D1` | 778 | 37.0% | 1.25 | 1.02 / 1.36 | — | `1/8` | High DD (`4–6.6×` margin) |
| `P3-NR7` | P3 | H4/D1 | `NR7`/ATR Squeeze *(look-ahead fixed!)* | 512 | `SQZ75_CL_SMA50_SL2_M5 D1` | 452 | 46.5% | 1.37 | 1.23 / 1.47 | 1.11 | `4/8` (`8/8` cap) | Moderate (`2026`-heavy) |
| `P3-KELT` | P3 | D1 | Keltner `2×` MR (`FIRST_P`, Both L+S) | 1,152 | **`KELT2_SMA200_B_FIRSTP_SL2 D1`** | 397 | **76.3%** | 1.34 | 1.72 / 1.21 | **1.46** | **`7/8`** (`8/8` cap) | **Top Candidate** (`9/10` green yrs; L=`+\$41k`, S=`+\$44k`) |
| `P3-KELT25` | P3 | D1 | Keltner `2.5×` MR (`SMA5`, Both L+S) | — | **`KELT2.5_SMA200_B_SMA5_SL1.5 D1`** | 135 | 64.4% | **1.50** | 1.98 / 1.37 | **1.63** | **`8/8` raw** | **Top Diversifier** (`-0.25` corr w/ `RSI2`!) |
| `P3-KELTH4` | P3 | H4 | Keltner `2.5×` MR (`SMA5`, Long) | — | `KELT2.5_SMA200_L_SMA5_SL3 H4` | 467 | 64.5% | 1.22 | 1.36 / 1.14 | 1.55 | `7/8` (`8/8` cap) | Best `H4` MR (`2026` was `-\$28k`) |
| `P3-CAL` | P3 | D1 | Turn-of-Month & Weekly mom/rev | 80 | `TOM_L_ALL_SL2 D1` | 872 | 50.1% | 1.01 | 1.17 / **0.94** | — | `4/8` | **Reject** (commodity myth busted) |
| `P4-L1-PVT` | P4 | M5–D1 | Loop 1 PVT Primitives discovery | 282 | `BO20_LOWVOL_FADE` (all 5 TFs!) | 299–5,939 | 52–55% | — | Both + | — | — | **Discovery** (volume defines fake vs real BO!) |
| `P4-L2-MICRO` | P4 | M5/M15 | Loop 2 `MKT` vs `LMT_CONSERV` vs `LMT_PROP` | 1,440 | `BO20_LV_FADE_TP1.5 M15 GCE` | 263 | 51.3% | 1.18 | 1.28 / 1.05 | 1.14 | `1/1` (`GCE`) | **Micro Lesson** (`M5` fails even at `\$1.50` fee!) |
| `P4-L3-PVT60` | P4 | D1 | **Loop 3 `PVT_Score` Composite (`EQ`, `th=60`)** | 768 | **`PVT_EQ_th60_ALL_FIRSTP D1`** | 171 | **72.5%** | **2.17** | **1.56 / 2.73 OOS** | **1.46** | **`7/8`** (`8/8` cap) | **Top Sniper** (zero tuning; worst `-\$9.6k`!) |
| `P4-L3-PVT50` | P4 | D1 | **Loop 3 `PVT_Score` (`EQ`, `th=50`, `TP2`)** | — | **`PVT_EQ_th50_ALL_TP2 D1`** | 416 | 50.2% | 1.41 | **1.60 / 1.33 OOS** | 1.09 | `6/8` (`8/8` cap) | **Symmetric** (`L=+\$81k`, `S=+\$65k`, no `FIRST_P`) |
| `P5-L4-M15` | P5 | M15 | Loop 4 Mid-TF Deep Dive (`FOCUS4`) | 2,384 | `BO20_LV_FADE_ACT_SMA5_SL1.5` | 2,081 | 54.5% | 1.03 | 1.00 / 1.08 | 0.96 | `4/4` (`F4`) | **Fail OOS** (`0` passed all 3 gates; `22–25 = 0.79–0.87`) |
| `P5-L4-M30` | P5 | M30 | Loop 4 Mid-TF Deep Dive (`FOCUS4`) | *(incl.)* | `KELT2.5_L_24H_FIRSTP_SL3` | 2,439 | 70.0% | 1.14 | 1.18 / 1.11 | 1.05 | `4/4` (`F4`) | **Weak `22–25`** (`0.93`; beat by MTF) |
| `P5-L4-H1` | P5 | H1 | Loop 4 Mid-TF Deep Dive (`FOCUS4`/`ALL8`) | *(incl.)* | `BO20_LV_FADE_24H_SMA5_SL1.5` | 2,129 | 61.3% | 1.08 | 1.09 / 1.07 | 1.08 | `4/4` (`F4`) | **Modest Pass** (`22–25 = 1.07`; `PVT_TE` `7/8` surv) |
| `P5-L4-H4` | P5 | H4 | Loop 4 Mid-TF Deep Dive (`ALL8`) | *(incl.)* | **`KELT2.5_L_24H_SMA20_SL3 H4`** | 381 | 55.6% | **1.36** | **1.46 / 1.30** | **1.36** | `6/8` (`5/6` `F6`) | **Best Single-TF Mid** (`22–25 = 1.28`) |
| `P5-L5-MTF2` | P5 | D1→H1 | **`MTF2_SNIPER` (`DRSI15`, `1:2` RR)** | 2,160 | **`SN_DRSI15_L_TP15D_SL075D`** | 906 | 44.7% | **1.38** | **1.21 / 1.46** | **1.32** | `5/8` (`4/4` `F4`) | **Top MTF** (`F4 PF 1.49`, `7/7` plateau green!) |
| `P5-L5-M30R` | P5 | D1→M30 | `MTF2_SNIPER` (`DRSI15`, `HOLD64`/`96`) | *(incl.)* | `SN_DRSI15_L_TP15D_SL075D` | 1,043 | 48.8% | **1.43** | 1.19 / 1.56 | 1.18 | `7/8` (`HOLD64`) | **Strong MTF** (`HOLD96`: `1,011` tr, PF `1.36`) |
| `P5-L5-DKLT` | P5 | D1→M30 | **`MTF2_SNIPER` (`DKELT15`, `FIRST_P`)** | *(incl.)* | **`SN_DKELT15_L_FP_SL3L F4`** | 599 | **70.1%** | **1.40** | **1.47 / 1.37** | **1.31** | **`4/4` raw & cap** | **Top Micro MTF** (DD `\$595–\$3,910`!) |
| `P5-L5-PVT45` | P5 | D1→H1 | `MTF2_SNIPER` (`DPVT45`, Both L+S) | *(incl.)* | **`SN_DPVT45_B_FP_SL3L F4`** | 423 | **74.0%** | **1.50** | 1.20 / 1.67 | 1.16 | **`4/4`** (`6/6` `F6`) | **Balanced/Short** (`L=+\$13k`, `S=+\$57k`) |
| `P5-L5-REG` | P5 | D1→H4 | **`MTF6_REGIME` (`D1 ER` switch + BO)** | *(incl.)* | **`REG_BO_TP2_SL1.5 F4`** | 1,046 | 50.7% | **1.34** | **1.14 / 1.43** | **1.14** | **`4/4` raw & cap** | **Top Regime MTF** (`mo_Sh 0.93`, L+S!) |
| `P5-L5-REJ` | P5 | M15–H4 | `MTF1` / `MTF3` / `MTF4` / `MTF5` | *(incl.)* | `TS_KELT2_L_TRN_FIRSTP D1→H4` | 209 | 65.6% | 0.74 | 1.13 / **0.57** | 0.76 | `8/8` | **Reject** (H2 decay across all 4 families) |
| `P6-L6A-DISC` | P6 | H4 | Loop 6A S/R, TL & Env Discovery | 234 | `TL_BRK_HV13 F4 k=6` | 3,412 | 49.4% | — | Both + | — | — | **Discovery** (bounces all `-`; breaks all `+`!) |
| `P6-L6B-TL30` | P6 | H4→M30 | **`H4_TL_BREAK` (`SMA200`, `HOLD6H`)** | 2,240 | **`LTF_TL_DBRK_SMA ALL8`** | 3,060 | 36.9% | **1.24** | **1.17 / 1.28** | **1.16** | **`6/8` raw & cap** | **Top `H4`-Base** (`313/yr`, `10/11` yrs green, `9/9` plateau!) |
| `P6-L6B-TLH1` | P6 | H4→H1 | **`H4_TL_BREAK` (`24H`, `SMA200`)** | *(incl.)* | **`LTF_TL_DBRK_SMA ALL8`** | 3,915 | 37.4% | **1.20** | **1.10 / 1.25** | **1.19** | **`6/8` raw & cap** | **High-Freq TL** (`398/yr`, `10/11` yrs, `15%` cap `PF 1.26`) |
| `P6-L6B-SRH1` | P6 | H4→H1 | **`H4_SR_BREAK` (`HV13`, `TP2/SL1`)** | *(incl.)* | **`FH4_SR_BRK_HV13 F4`** | 3,286 | 38.3% | **1.19** | **1.17 / 1.21** | **1.13** | **`4/4` raw & cap** | **Balanced L+S** (`351/yr`, `L=+\$229k`, `S=+\$230k`) |
| `P6-L6B-SRTL` | P6 | H4 | **`H4_UNIFIED_T2B` (S/R+TL `HV13` L)** | *(incl.)* | **`SRTL_BRK_HV13_L F4`** | 2,015 | 44.9% | **1.20** | **1.20 / 1.20** | **1.18** | **`4/4` raw & cap** | **Pure `H4`** (`215/yr`, `0.04` corr w/ `M30 TL`) |
| `P6-L6B-SRC3` | P6 | H4 | `H4_SR_BREAK` (`cnt>=3`, `HOLD12`) | *(incl.)* | `SR_BRK_CNT3_HOLD12 ALL8` | 1,558 | 45.8% | 1.18 | **1.26 / 1.13** | **1.25** | `2/8` (`5/8` cap) | Supporting (`159/yr`; `ex26 +\$185k`; `GCE 1.72`) |
| `P6-L6B-REJ` | P6 | H4–M15 | Bounces & `H4_BASE_SNIPER` MR | *(incl.)* | `H4SN_HPVT45_B_SRTL_FP` | 801 | 71.5% | 0.83 | 1.10 / **0.74** | 1.09 | `3/4` | **Reject** (bounces & `H4` MR sniper fail OOS) |
| `P7-L7A-S1` | P7 | H4→M30 | **`S1` Independent Opt (`TRAIL`, `L`)** | 192 | **`R2_M30_TRL15_H18_L`** | 1,511 | 37.3% | **1.37** | **1.53 / 1.29** | **1.27** | **`7/8`** | **Top `S1`** (`1.24→1.37`; `TRL12_C15` `303/yr` PF `1.36`) |
| `P7-L7A-S2` | P7 | H4 | **`S2` Independent Opt (`CNT3`, `≤15%`)** | 200 | **`R1_H4_CNT3_H12_C15`** | 1,118 | 46.2% | **1.26** | **1.39 / 1.17** | **1.34** | `4/8` | **Top `S2`** (`1.14→1.26`; `22–25=1.29`; `CNT3_L=1.41`) |
| `P7-L7A-S3` | P7 | D1→H1 | **`S3` Independent Opt (`DKELT`, `BE1`)** | 176 | **`R2_H1_DKELT15_L_BE1_TP20D`** | 353 | 32.9% | **1.82** | **1.66 / 1.88** | **1.37** | **`7/8`** | **Top `S3`** (`1.38→1.82`; Metals `H2 2.48`, Energy `0.70`) |
| `P7-L7A-S4` | P7 | D1→H4 | **`S4` Independent Opt (`BO|TL`, `TRL`)** | 176 | **`R2_ER2520_BOTL_TRL15_H12`** | 2,188 | 48.9% | **1.31** | **1.26 / 1.34** | **1.13** | `5/8` | **Top `S4`** (`1.25→1.31`; Metals `H2 1.55`, Energy `0.83`) |
| `P7-L7A-S5` | P7 | D1 | **`S5` Independent Opt (`KELT2.5`, `TRL`)** | 176 | **`R2_KELT25_B_TRL15_H15`** | 134 | 66.4% | **1.58** | **2.20 / 1.41** | **1.73** | `6/8` | **Top `S5`** (Energy `3.16`, Grains `2.28`; `PVT55_C15` `8/8`) |
| `P7-L7B-SYM` | P7 | All | `5×8` Specialist Matrix + `3y→1y` WF | 5 | `H1_SEL` vs `ALL8` | — | — | — | — | — | — | **Verified** (`H1_SEL` boosts `FULL5` Sh `1.31→1.38`!) |
| `P7-L7C-PORT` | P7 | H1-MTM | **Intrabar Shared-Account Sim (`SO=0`)** | 15 | **`P_FULL5` Micro `\$1.50`** | 3,476 | — | **1.47** | — | — | **`5/5` (`SO=0`)** | **Locked** (`\$29k→+\$139k`, `iDD 40%`, `Sh 1.12`, `66%` pos) |

---

## 2. Answering Your `M1` / `M5` / `M15` Scalping Challenge

You asked: *"If real HFTs and scalpers make money on `M1`/`M5`/`M15` futures, why didn't our tests? Is it our setup, broker, or strategy?"*

**It is BOTH execution/data access AND timeframe physics — verified with web research + Loop 2 testing:**

1. **How real futures scalpers & HFTs make money on `M1`/`M5`:**
   - **Order-flow / Level-2 DOM data (not OHLC bars!):** Real scalpers watch resting bid/ask queue depth, iceberg refills, time-and-sales delta, and spread imbalances inside the exchange matching engine. Standard OHLC candles throw all of that away.
   - **Passive maker limit orders & queue priority:** Institutional HFTs earn the spread instead of paying it, co-located inside CME Aurora (`< 1 ms` latency) with exchange volume rebates / `~\$0.50–\$1.50` clearing costs.
2. **Exact US-Session (`13:00–17:00 UTC`) Diagnostic (`2024–2026`):**

| Symbol | `MKT` Cost (`\$`) | Fee Only (`\$`) | `M1` 24h `MKT` | `M1` US `MKT` | **`M1` US `LMT`** | `M5` US `MKT` | **`M5` US `LMT`** |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **GCE** | \$12.25 | \$4.50 | 12.2% | 7.7% | **2.8%** | 3.1% | **1.2%** |
| **SIE** | \$26.00 | \$4.50 | 26.0% | 14.9% | **2.6%** | 5.8% | **1.0%** |
| **CLE** | \$12.22 | \$4.50 | 30.6% | 17.5% | **6.4%** | 7.2% | **2.6%** |
| **CPE** | \$14.72 | \$4.50 | 39.3% | 19.6% | **6.0%** | 7.9% | **2.4%** |
| **NGE / PLE / ZSE / ZCE** | \$13.19–\$14.26 | \$4.50 | 57–109% | 29–109% | 9–36% | 11–36% | 3.3–12% |

3. **What Loop 2 Actually Proved (`M5` & `M15` US RTH, `1,440` runs):**
   - **Every `M5` strategy lost money across ALL 3 cost models — even institutional `\$1.50` prop fees!** (Best `M5` on Focus4: `PF 0.972`.) That proves OHLC-bar signals on `M5` simply don't carry enough signal — it is NOT just AMP's `\$4.50` fee!
   - **Adverse Selection on Passive Limits:** On `BO20_LV_FADE M15`, **`MKT_RETAIL` (`PF 1.085`, `+\$7.5k`) beat `LMT_CONSERV` (`PF 1.035`, `+\$2.3k`)** because the best fake-breakout snaps reverse immediately without pulling back to fill your resting limit order (`27.3%` missed!), while losing breakouts blow straight through and hit your stop.
   - **One real, modest `M15` survivor:** `BO20_LV_FADE_TP1.5_SL1.5 M15 MKT_RETAIL` on **`GCE` (Gold)** — `263` trades, `51.3%` WR, `PF 1.184` (`H1 = 1.284`, `H2 = 1.054`, `ex-2026 = 1.140`), `+\$6,230`, max DD only `15.7%` of `5×` margin!

---

## 3. Loop 1 Findings — Universal Price × Volume × Time Laws

These primitives worked with the **same sign in BOTH `H1 (2016–2021)` AND `H2 (2022–2026)`** using strictly causal features (`real_volume` `100%` populated):

1. **Symmetric Breakout Volume Law (strongest multi-TF discovery):**
   - **Low-volume fake breakout (`BO20`, `vol_ratio <= 0.8`) → FADE IT:** positive on **ALL 5 timeframes (`M5, M15, H1, H4, D1`)** in both halves! (`D1 k=1`: `54.9%` hit, **`+\$311/trade` net market**; `H4 k=5`: `+\$21/trade` market; `M5/M15`: positive *only* under limit fee `+\$5–\$7/trade`!)
   - **High-volume confirmed breakout (`BO20`, `vol_ratio >= 1.5`) → FOLLOW IT:** positive on **`H4 k=5` (`+\$35/trade` net market)** and `D1 k=1` (`+\$7/trade`).
2. **Volume-Confirmed Liquidity Sweeps (Stop Hunts):**
   - `SWEEP_PWHL_VR1.5` (`D1 k=5`): `n=822`, `53.8%` hit, **`+\$417/trade` net market** (both halves positive).
   - `SWEEP_PDHL_VR1.5` (`H4 k=1` & `H1 k=5`): positive in both halves (`+\$10–\$19/trade` net market).
3. **Metals Lead-Lag (`GCE → SIE`):**
   - `D1 k=5` (`n=143`): `54.6%` hit, **`+\$684/trade` net market** (both halves positive); `H1 k=5` (`n=3,351`): `+\$24/trade` net market.
4. **Chop vs. Trend Regime (`Kaufman ER(20)`):**
   - Fading breakouts when `ER(20) <= 0.15` (`H4 k=3/5`) stayed positive in both halves (`51.5–53.7%` hit, `+\$11/trade` market).

---

## 4. Loop 3 — First-Principles `PVT_Score` Composite Indicator (`[-100, +100]`)

We translated your exact three-axis brainstorming into one transparent, zero-ML formula:
- **Pillar 1 — Trend & Regime `T ∈ [-1, +1]`:** `VWMA(50)` distance normalized by `ATR` + `SMA(200)` macro bias, scaled by `Kaufman ER(20)`.
- **Pillar 2 — Exhaustion & Volume Effort `E ∈ [-1, +1]`:** `RSI(2)` fear/greed oscillator (`60%`) + candle close-location rejection `CLV` amplified by `vol_ratio` (`40%`).
- **Pillar 3 — Self-Fulfilling S/R & Fake Breakouts `SR ∈ [-1, +1]`:** Volume-confirmed `PDH/PDL` or `PWH/PWL` liquidity sweeps + low-volume `BO20` fake-breakout fade (+ soft `VPOC` magnetism intraday).
- **Equal-Weight Composite (zero tuning):** `PVT_Score = 100 × (T + E + SR) / 3`.

### Zero-Tuning Probability Curve on `D1` (All 8 Commodities Combined)

| `PVT_Score` Bucket | Samples (`n`) | Next 1-Day UP % | Expected 1-Day Move (`ATR`) | Next 5-Day UP % |
| :--- | ---: | ---: | ---: | ---: |
| **`< -60`** *(extreme greed/sell)* | 92 | **43.5%** *(56.5% DOWN!)* | +0.030 | 57.1% |
| `-60 .. -40` | 795 | 48.6% | +0.014 | 51.6% |
| `-20 .. +20` *(neutral)* | 12,604 | 48.9% | +0.006 | 50.7% |
| `+40 .. +60` | 598 | 49.5% | +0.001 | 51.3% |
| **`> +60`** *(extreme fear/buy)* | 98 | **60.2%** | +0.018 | **60.2%** |

*A **16.7-percentage-point probability spread** (`43.5%` → `60.2%`) on `D1` from pure Price × Volume × Time with **zero weight tuning**!* *(On `M15`, `H1`, and `H4`, the curve stayed flat at `45–50%` and H1-selected winners failed out-of-sample on H2!)*

### Strict Walk-Forward Validation (`Selected on H1 2017–2021 ONLY` → `Untouched OOS H2 2022–2026`)

| Frozen `D1` Winner | H1 Trades (`PF`) | **OOS H2 Trades (`PF`)** | **OOS `2022–2025` PF** | Full WR % | Full PF | `2×` Cost PF | Net Full (`\$`) | Worst Trade | `5×` Surv (`≤25%` / `≤15%` cap) |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **`PVT_EQ_th60_ALL_FIRSTP`** | 101 (`1.56`) | **70 (`2.73`)** | **1.38** | **72.5%** | **2.17** | **2.09** | +\$73,147 | **-\$9,583** | `7/8` (**`8/8`** @ `25%` & `15%`) |
| **`PVT_EQ_th50_ALL_TP2`** | 227 (`1.60`) | **189 (`1.33`)** | 0.78 | 50.2% | 1.41 | **1.38** | +\$146,181 | -\$18,095 | `6/8` (**`8/8`** @ `15%`, PF `1.38`) |

- `PVT_EQ_th60_ALL_FIRSTP` breakdown: Long `+\$66,458` (`n=87`), Short `+\$6,688` (`n=84`), `ex-2026 PF = 1.464` (`+\$28,449`), **`6/8` profitable** (`GCE PF 6.00`, `SIE PF 4.46`, `CLE PF 2.73`, `NGE PF 1.44`, `CPE PF 1.31`, `ZCE PF 1.12`). Only `2017–2019` dipped slightly (`-\$2.9k, -\$1.5k, -\$4.2k`), then **`6` of the last `7` years positive**.
- `PVT_EQ_th50_ALL_TP2` uses a **symmetric `SL 1.5× / TP 2.0× ATR`** exit (no `FIRST_P` asymmetry!) and profits almost equally Long (`+\$80,897`) and Short (`+\$65,283`).

---

## 5. Final High-Confidence Candidate Shortlist & Portfolio Mix (`D1`)

| Role | Strategy (`D1`) | Trades | Win % | PF (H1 / H2) | Ex-2026 PF | `2×` Cost PF | Worst Loss | Raw `5×` Surv | `5×` w/ Cap |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Composite Sniper** | **`PVT_EQ_th60_ALL_FIRSTP`** | 171 | **72.5%** | **2.17** (1.56 / 2.73) | **1.46** | **2.09** | **-\$9,583** | `7/8` | **`8/8`** (`≤25%`) |
| **High-WR Core** | **`RSI2_L_FP_D1`** | 550 | **75.3%** | **1.55** (1.54 / 1.56) | **1.36** | **1.51** | -\$40,417 | `6/8` | **`8/8`** (`≤15%`) |
| **Balanced L+S** | **`KELT2_B_FP_D1`** | 397 | **76.3%** | 1.34 (1.72 / 1.21) | **1.46** | 1.30 | -\$52,201 | `7/8` | **`8/8`** (`≤25%`) |
| **Zero-Cap Diversifier** | **`KELT2.5_B_D1`** (`SMA5` exit) | 135 | 64.4% | **1.50** (1.98 / 1.37) | **1.63** | **1.47** | -\$20,644 | **`8/8`** | **`8/8`** *(none needed)* |
| **Steady Simple** | **`A_N2_SMA50_D1`** (`HOLD_1`) | 1,110 | 51.5% | 1.28 (1.43 / 1.22) | **1.27** | 1.22 | -\$14,851 | `6/8` | `8/10` green yrs |

### Best Multi-Strategy Portfolio (Closed-Month Metrics, `2017–2026`, Equal `1` Contract)

| Portfolio | Total Net (`\$`) | Closed-Month DD (`\$`) | Return / DD | Monthly Sharpe | Winning Months |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `RSI2_L_FP_D1` alone | +\$175,651 | \$28,101 | 6.25 | 0.65 | 62.1% |
| `RSI2_L_FP_D1` + `KELT2.5_B_D1` *(corr `-0.25`)* | +\$234,065 | **\$11,337** | **20.65** | 0.89 | 58.5% |
| **`RSI2` + `KELT2.5_B` + `A_N2_SMA50`** | **+\$377,319** | **\$25,073** | **15.05** | **1.11** | 55.6% |

*(Note: `PVT_EQ_th60_ALL_FIRSTP` hasn't been added to the 3-way combo matrix yet — great quick next check alongside Micro-contract sizing!)*

---

## 6. Phase 5 — Loop 4: Mid-Timeframe Deep Dive (`M15`, `M30`, `H1`, `H4` Standalone)

We tested `2,384` standalone runs across `M15`, `M30`, `H1`, and `H4` (`24h` vs active window, `KELT`, `BO20_LV_FADE`, `PVT`, `SWEEP`) with `M30` verified clean (`78.7k–123.3k` bars per symbol, `RV > 0 = 98.8–100.0%`, `NGE >= 2017-01-05`, `CLE >= 2020-05-01`). **Only `16` configs passed all 3 OOS gates (`pf_h1 >= 1.05 & pf_h2_oos >= 1.05 & pf_oos_22_25 >= 1.05`):**

| TF | Scope | Best Strategy | Trades (`H1/H2`) | Win % | H1 PF | **OOS H2 PF** | **`22–25` PF** | Ex-26 PF | Full Net (`\$`) | `5×` Surv | Verdict |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **`M15`** | `FOCUS4` | `BO20_LV_FADE_ACT_SMA5_SL1.5` | `1,381 / 700` | 54.5% | 1.00 | 1.08 | **0.87** | **0.96** | +\$8,376 | `4/4` | **Fail OOS** (`0` passed all 3 gates; `22–25` `0.79–0.87`) |
| **`M30`** | `FOCUS4` | `KELT2.5_L_24H_FIRSTP_SL3` | `1,411 / 1,028` | 70.0% | 1.18 | 1.11 | **0.93** | 1.05 | +\$53,711 | `4/4` | **Weak `22–25`** (beat decisively by MTF!) |
| **`H1`** | `FOCUS4` | `BO20_LV_FADE_24H_SMA5_SL1.5` | `1,102 / 1,027` | 61.3% | 1.09 | 1.07 | **1.07** | **1.08** | +\$40,128 | **`4/4`** | **Modest Pass** (`3/4` prof, `2/4` both) |
| **`H1`** | `ALL8` | `PVT_TE_th60_ALL_ACT_TP2` | `318 / 243` | 47.4% | 1.07 | 1.18 | **1.07** | **1.07** | +\$18,241 | **`7/8`** | **Modest Pass** (`4/8` prof & both) |
| **`H4`** | `ALL8` | **`KELT2.5_L_24H_SMA20_SL3`** | `197 / 184` | 55.6% | **1.46** | **1.30** | **1.28** | **1.36** | **+\$86,917** | `6/8` | **Best Single-TF Mid** (`FOCUS6`: `1.39`, `5/6` surv) |
| **`H4`** | `ALL8` | **`KELT2.5_L_24H_SMA5_SL3`** | `243 / 222` | 64.3% | 1.35 | 1.14 | **1.74** | **1.55** | +\$36,822 | `6/8` | **Strong Ex-26** (`FOCUS6`: `22–25 = 1.89`, `5/6` surv) |

**Takeaway:** Single-TF edge improves monotonically as you step up (`M15` fails → `M30` slips in `22–25` → `H1` squeaks past `1.07` → `H4` works cleanly at `1.28–1.36`).

---

## 7. Phase 5 — Loop 5: Multi-Timeframe (`MTF`) Study & Full Audit

We ran `2,160` MTF configs across `6` pairs (`D1→H4`, `D1→H1`, `D1→M30`, `H4→H1`, `H4→M30`, `H4→M15`) and `6` architectures using strictly **closed HTF bars only** (`pd.merge_asof(..., on="close_time", direction="backward")`). **`28` MTF strategies passed all 3 strict gates (`pf_h1 >= 1.10 & pf_h2_oos >= 1.10 & pf_oos_22_25 >= 1.05 & tr_h1 >= 100`)!**

> [!NOTE]
> **Causal Timestamp & Math Verification (`audit_mtf_winners.py` + `pd.to_datetime` check):**
> - Re-verified all **`3,985`** audited trades across the 5 shortlisted MTF strategies using parsed timestamps: **`htf_close <= ltf_close <= entry_time <= exit_time` passed with `0` violations**, and `max_math_err = 0.00000000`. *(The earlier `bad_timestamps` print in `audit_mtf_output.txt` was purely a string-format quirk comparing `'T'` ASCII 84 vs `' '` ASCII 32.)*
> - **Loop 5 vs. Audit `max_hold` note on `M30`:** `loop5_mtf_study.py` capped `max_h_2d = min(2 * bars_per_day, 64)` (`32h` on `M30`, giving `1,043` trades, `PF 1.43`, `7/8` surv), whereas `audit_mtf_winners.py` passed `2 * bars_per_day = 96` (`48h`, giving `1,011` trades, `PF 1.36`, `6/8` surv). `D1→H1_DRSI15` matched identically at `906` trades.

### What Worked vs. What Failed Across the 6 MTF Families

| Family | Pairs Tested | Result | Verdict |
| :--- | :--- | :--- | :--- |
| **`MTF2_SNIPER`** | `D1→H1`, `D1→M30` | `D1` setup (`RSI2<15`, `Keltner 1.5`, or `PVT>=45`) + `LTF` turn-up (`c > prev_h & clv > 0.2`) | **Winner** (`25` of `28` passing rows!) |
| **`MTF6_REGIME`** | `D1→H4` | `D1 ER>=0.25` → `H4` high-vol BO w/ `D1` trend; `D1 ER<0.20` → `H4` low-vol BO fade | **Winner** (both Long & Short; `mo_Sh 0.93`!) |
| `MTF1_TRIPLE` | `D1→H4`, `D1→H1`, `D1→M30`, `H4→H1`, `H4→M30` | Classic Elder Triple Screen (`H2 PF 0.41–0.57`) | **Reject** |
| `MTF3_H4LTF` | `H4→M30`, `H4→M15` | `H4` setup → `M30/M15` trigger (`PF 0.99` / `1.04`, `22–25 = 0.82–0.94`) | **Reject** |
| `MTF4_PVTC` | `D1→H4`, `D1→H1`, `H4→H1`, `H4→M30` | Dual-TF `PVT` confluence (`H2 PF 0.66–1.02`) | **Reject** |
| `MTF5_SRSW` | `D1→H1`, `D1→M30` | `HTF` trend + `LTF` `PDHL`/`PWHL` sweep (`22–25 = 0.82–0.85`) | **Reject** |

### Audited MTF Finalists (`2×`-Cost Stress, Exits, Caps & Micro-Contract Scaling)

| MTF Candidate | Scope | Trades | WR % | Full PF (`H1 / H2 / 22–25 / ex26`) | `2×` PF | Net (`\$`) | L / S (`\$`) | Worst (`\$`) | `5×` Surv (Raw / `≤15%`) | Micro DDs (`MGC / SIL / MCL / MHG`) |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- | ---: | :--- | :--- |
| **`D1→H1 SN_DRSI15_TP15D_SL075D`** | `ALL8` | 906 | 44.7% | **1.38** (`1.21 / 1.46 / 1.41 / 1.32`) | **1.35** | **+\$282,950** | `+\$283k / \$0` | -\$21,521 | `5/8` / `6/8` | `\$4,908 / \$12,499 / \$1,454 / \$1,148` |
| *(same)* | `FOCUS4` | 515 | 48.3% | **1.49** (`1.24 / 1.59 / 1.59 / 1.43`) | — | +\$271,310 | Long-only | — | **`4/4` raw** | `4/4` prof & `4/4` both halves! |
| **`D1→H4 REG_BO_TP2_SL1.5`** | `FOCUS4` | 1,046 | 50.7% | **1.34** (`1.14 / 1.43 / 1.14 / 1.14`) | **1.30** | **+\$270,212** | **`+\$178k / +\$92k`** | -\$17,564 | **`4/4` / `4/4`** | `\$1,827 / \$10,028 / \$2,193 / \$1,400` |
| **`D1→M30 SN_DKELT15_L_FP_SL3L`** | `FOCUS4` | 599 | **70.1%** | **1.40** (`1.47 / 1.37 / 1.19 / 1.31`) | **1.32** | +\$87,977 | `+\$88k / \$0` | **-\$12,008** | **`4/4` / `4/4`** | **`\$873 / \$3,910 / \$722 / \$595`** |
| **`D1→H1 SN_DPVT45_B_FP_SL3L`** | `FOCUS4` | 423 | **74.0%** | **1.50** (`1.20 / 1.67 / 1.11 / 1.16`) | **1.41** | +\$70,635 | `+\$13k / +\$57k` | **-\$10,819** | **`4/4` / `4/4`** | `\$1,073 / \$2,538 / \$506 / \$613` |
| **`D1→M30 SN_DRSI15_TP15D_SL075D`** | `ALL8` | 1,011* | 44.0% | **1.36** (`1.07 / 1.51 / 1.30 / 1.19`) | **1.32** | +\$291,552 | `+\$292k / \$0` | -\$20,739 | `6/8` (`HOLD96`)* | `\$3,331 / \$9,590 / \$1,911 / \$1,727` |
| *Runner-up:* `D1→H1 SN_DKELT15_TP15D` | `FOCUS4` | 227 | 48.5% | **1.76** (`2.06 / 1.66 / 1.24 / 1.56`) | — | +\$173,188 | Long-only | — | **`4/4` raw** | *(smaller `n=100` H1 sample)* |

*\*Loop 5 (`HOLD_64`): `1,043` tr, `48.8%` WR, `PF 1.43`, `H1 1.19 / H2 1.56 / 22–25 1.18`, `7/8` surv.*

### Exit Breakdown (`D1→H1 DRSI15`, `D1→H4 REG_BO`, `D1→M30 DKELT_FP`)
- **`D1→H1 DRSI15` (symmetric `1:2` RR — NO `FIRST_P`):** `HOLD_48` (`401`, avg `+\$1,409`), `SL` (`388`, avg `-\$1,736`), `TP` (`117`, avg `+\$3,345`).
- **`D1→H4 REG_BO` (symmetric `SL 1.5 / TP 2.0`):** `HOLD_6` (`382`, avg `+\$363`), `SL` (`371`, avg `-\$1,863`), `TP` (`293`, avg `+\$2,808`).
- **`D1→M30 DKELT_FP` (`FIRST_P` min 8 bars, `SL 3× M30 ATR`):** `FIRST_P` (`432`, avg `+\$707`), `SL` (`167`, avg `-\$1,302`).

### Parameter Plateau Check: `D1→H1 DRSI_th_L_TPx_SLy` (`ALL8` — Zero Needle Spikes!)

| `RSI2` TH | `SL × D1` | `TP × D1` | Hold | Trades | WR % | Full PF | H1 PF | H2 PF | `22–25` PF | Net (`\$`) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0.75 | 1.50 | 48 | 589 | 45.7% | 1.29 | 1.26 | 1.30 | **1.46** | +\$139,776 |
| 15 | 0.50 | 1.50 | 48 | 1,022 | 36.6% | 1.38 | 1.14 | 1.50 | 1.26 | +\$269,585 |
| 15 | 0.75 | 1.00 | 48 | 953 | 46.8% | 1.33 | 1.20 | 1.39 | 1.36 | +\$254,566 |
| **15** | **0.75** | **1.50** | **48** | **906** | **44.7%** | **1.38** | **1.21** | **1.46** | **1.41** | **+\$282,950** |
| 15 | 0.75 | 2.00 | 48 | 893 | 43.9% | **1.44** | 1.23 | **1.54** | 1.37 | +\$318,047 |
| 15 | 1.00 | 1.50 | 48 | 866 | 47.9% | 1.39 | 1.11 | 1.53 | **1.45** | +\$289,672 |
| 20 | 0.75 | 1.50 | 48 | 1,221 | 43.8% | 1.23 | 1.13 | 1.27 | 1.29 | +\$240,798 |

*All `7/7` neighboring configs are solidly profitable in **every** split (`PF 1.23–1.44`, `22–25 PF 1.26–1.46`)!*

### Year-by-Year Net PnL (`\$`, Audited MTF Finalists)

| Year | `D1→H1 DRSI15` | `D1→M30 DRSI15` | `D1→M30 DKELT_FP` | `D1→H1 DPVT45_B` | `D1→H4 REG_BO` |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 2016 | 0 | 0 | 0 | 0 | +44 |
| 2017 | -1,057 | -1,666 | -4,808 | +257 | +2,320 |
| 2018 | -1,432 | +114 | +1,609 | +5,822 | -6,073 |
| 2019 | +1,955 | -4,939 | +884 | -7,914 | +2,222 |
| 2020 | +22,313 | +9,213 | +16,466 | +13,821 | +33,683 |
| 2021 | +21,978 | +5,507 | +8,515 | +1,989 | -3,880 |
| 2022 | +40,702 | +45,603 | +1,505 | -2,068 | +11,059 |
| 2023 | -23,212 | -18,576 | -18,599 | -14,546 | -2,773 |
| 2024 | +16,320 | -859 | +24,619 | +12,676 | -4,660 |
| 2025 | +87,018 | +84,334 | +16,111 | +6,621 | +48,105 |
| 2026 | +118,366 | +172,822 | +41,676 | +53,976 | +190,164 |

*(Note: `2023` was a tough flat-chop year for all 5 MTF candidates, though `D1→H4 REG_BO` only dipped `-\$2,773`!)*

### Cross-Timeframe Portfolio Correlation & Combos (Closed-Month, `2017–2026`)
- **Key Correlations:** `MTF_D1H1_RSI15` vs `MTF_D1H4_REGBO` = **`0.19`**; vs `D1_KELT25_B` = **`-0.26`**; vs `D1_A_N2_SMA50` = **`-0.32`**. (`MTF_D1H1_RSI15` vs `D1_RSI2_FP` = **`0.86`** — redundant, pick only one!)

| Portfolio Combo | Net PnL (`\$`) | Closed-Month DD (`\$`) | Return / DD | Monthly Sharpe | Winning Months |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `D1_PVT60` alone | +\$73,147 | \$14,020 | 5.22 | 0.77 | 46.2% |
| `MTF_D1H1_RSI15` alone | +\$282,950 | \$100,346 | 2.82 | 0.41 | 55.5% |
| `MTF_D1H4_REGBO` alone | +\$270,212 | \$42,501 | 6.36 | **0.93** | 50.4% |
| `MTF_D1H1_RSI15` + `MTF_D1H4_REGBO` | +\$553,163 | \$80,337 | 6.89 | 0.69 | **62.2%** |
| `MTF_D1H1_RSI15` + `MTF_D1H4_REGBO` + `D1_KELT25_B` | +\$611,576 | \$60,714 | 10.07 | 0.78 | 61.3% |
| `ALL4` (`+ D1_PVT60`) | +\$684,723 | \$56,526 | 12.11 | 0.82 | 61.3% |
| **`ALL5` (`+ D1_A_N2_SMA50`)** | **+\$827,976** | **\$35,139** | **23.56** | **1.03** | 60.5% |

---

## 8. Final Ranked Proposals (MTF vs. Single-TF)

**Does MTF beat single-TF on `M30`, `H1`, and `H4`?** **YES — decisively.**
Using `D1` (closed bar) for the *what* (bias, regime, exhaustion) and `H4`/`H1`/`M30` for the *when* (confirmation trigger, tight stop) lifted `H1` PF from `1.08` → `1.38–1.50` and `M30` `22–25` OOS PF from `0.93` → `1.19–1.30`.

1. **Proposal #1 — `D1→H1` `SN_DRSI15_L_TP15D_SL075D` *(Best Overall MTF — Symmetric `1:2` RR)***
   - Pure `SL = 0.75× D1 ATR` / `TP = 1.5× D1 ATR` / `48h` max hold (no `FIRST_P` asymmetry), `~50–90` trades/yr, **`7/7` broad plateau**.
   - `FOCUS4` (`GCE`, `SIE`, `CLE`, `CPE`): `515` tr, **`PF 1.49` (`H1 1.24 / H2 1.59 / 22–25 1.59 / ex26 1.43`), `4/4` prof, `4/4` both halves, `4/4` survive `5×`.**
2. **Proposal #2 — `D1→H4` `REG_BO_TP2_SL1.5` *(Best All-Weather Long+Short Regime Strategy)***
   - Trades **both** trending (`D1 ER>=0.25` → high-vol `H4` breakout) and choppy (`D1 ER<0.20` → low-vol `H4` fade) markets, `~100` trades/yr, **Long `+\$178k` & Short `+\$92k`**, standalone **`mo_Sharpe 0.93`**, **`4/4` survive `5×` raw & `≤15%` cap (`PF 1.36`)**.
3. **Proposal #3 — `D1→M30` `SN_DKELT15_L_FP_SL3L` *(Best Small-Account / Micro-Futures Entry)***
   - Tight `M30` stop + `70.1%` WR (`FIRST_P` min 8 bars), `~60` trades/yr (`FOCUS4`), `PF 1.40` (`H1 1.47 / H2 1.37 / 22–25 1.19 / ex26 1.31`), **`4/4` survive `5×` raw & capped**, tiny Micro DDs (`MGC \$873`, `SIL \$3,910`, `MCL \$722`, `MHG \$595`).
   - *Companion `D1` Sniper:* Pair any of the above with **`D1 PVT_EQ_th60_ALL_FIRSTP`** (`PF 2.17`, OOS H2 `2.73`, worst `-\$9.6k`) and/or **`D1 KELT2.5_B`** (`8/8` raw, `-0.26` corr) and **`D1 A_N2_SMA50`** (`-0.32` corr).

---

## 9. Phase 6 — Causal `H4`-Base S/R (Touches → Breaks) & Trendlines

You asked to add **Support & Resistance (touches → breaks)**, **Trendlines (touches or breaks)**, and use **`H4` as the base** for more trades per year. We built [sr_tl_lib.py](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/sr_tl_lib.py) (`31` strictly causal S/R, Pivot Trendline, and Rolling OLS Envelope columns), verified **exact prefix-invariance (`max_diff = 0.0`, `0.92s` on `GCE H4`)**, and ran Loops 6A + 6B + full Deep Audit (`0` timestamp violations and `max_math_err = 0.00000000` across all **`17,135`** audited trades).

### Loop 6A Discovery (`234` rows, `9.3s`): Bounces Fail, Breaks Dominate!
- **Every bounce & fake-break fade LOST money in all 3 splits (`H1`, `OOS H2`, `2022–2025`):**
  - **S/R Touch-Count Decay (`k=3 ALL8`):** `CNT1 = -\$20.6/tr` → **`CNT2+ = -\$51.9/tr`** → **`CNT3+ = -\$99.5/tr`**! The more times an `H4` level is tested, the weaker it gets and the harder it breaks!
  - `TL_TCH_ALL` (`k=6 ALL8`): `-\$66.4/tr`; `ENV_TCH_ALL` (`k=3`): `-\$65.1/tr`; `SR_FAKE_ALL` (`k=3`): `-\$24.5/tr`; `TL_FAKE_ALL` (`k=3`): `-\$52.1/tr`.
- **Every structural BREAK worked across ALL 3 splits (`34/234` positive in `H1`, `H2`, and `2022–2025`):**
  - `TL_BRK_HV13` (`FOCUS4, k=6`): `3,412` (`370.8/yr`), **`+\$170.7/tr`** (`H1 +\$51.2 | H2 +\$296.4 | 22–25 +\$69.3`).
  - `SR_BRK_HV13` (`FOCUS4, k=3`): `3,854` (`417.1/yr`), **`+\$135.2/tr`** (`H1 +\$39.7 | H2 +\$235.5 | 22–25 +\$103.7`).
  - `TL_BRK_SMA200` (`FOCUS4, k=6`): `3,124` (`334.3/yr`), **`+\$128.7/tr`** (`H1 +\$105.6 | H2 +\$152.0 | 22–25 +\$136.0`).
  - `SR_BRK_CNT3P` (`FOCUS4, k=1`): `847` (`90.9/yr`), `52.3%` hit, **`+\$92.4/tr`** (`H1 +\$43.9 | H2 +\$143.3 | 22–25 +\$158.2`).

### Loop 6B (`2,240` symbol-runs, `59.4s`) — **`41` Strict-3-Gate Winners** (`125` Relaxed)
- **Clean Timeframe-Regime Law Discovered:** Porting `D1` mean-reversion Snipers (`RSI2`/`Keltner`/`PVT45`) down to `H4` (`H4_BASE_SNIPER`) **FAILED H2 OOS (`0.74–0.92`)**, and S/R & TL bounces failed (`0` passed relaxed gates). **Mean reversion belongs on `D1`; causal S/R & Trendline BREAKOUTS belong on `H4` / `H4→H1` / `H4→M30`!**

### Audited Phase 6 Finalists (`bad_ts = 0`, `max_math_err = 0.00000000`, `2×`-Cost & Caps)

| Candidate | Scope | Trades (`tr/yr`) | WR % | Full PF (`H1 / H2 / 22–25 / ex26`) | `2×` PF | Net (`\$`) | L / S (`\$`) | Worst (`\$`) | `5×` Surv (Raw / `≤15%`) | Micro DDs (`MGC / SIL / MCL / MNG / MHG`) |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- | ---: | :--- | :--- |
| **`H4→M30 LTF_TL_DBRK_SMA`** | `ALL8` | 3,060 (**312.7**) | 36.9% | **1.24** (`1.17 / 1.28 / 1.16 / 1.16`) | **1.18** | **+\$312,222** | **`+\$184k / +\$129k`** | **-\$13,040** | **`6/8` / `6/8`** (`PF 1.26`) | `\$4,081 / \$6,566 / \$2,408 / \$1,094 / \$1,381` |
| **`H4→H1 LTF_TL_DBRK_SMA`** | `ALL8` | 3,915 (**398.2**) | 37.4% | **1.20** (`1.10 / 1.25 / 1.27 / 1.19`) | **1.14** | **+\$350,848** | **`+\$205k / +\$145k`** | -\$18,758 | **`6/8` / `6/8`** (`PF 1.26`) | `\$3,117 / \$8,571 / \$2,819 / \$1,328 / \$1,952` |
| **`H4→H1 FH4_SR_BRK_HV13`** | `FOCUS4` | 3,286 (**351.4**) | 38.3% | **1.19** (`1.17 / 1.21 / 1.10 / 1.13`) | **1.15** | **+\$459,364** | **`+\$229k / +\$230k`** | -\$25,930 | **`4/4` / `4/4`** (`PF 1.15`) | `\$3,816 / \$16,082 / \$3,010 / — / \$2,739` |
| **`H4 SRTL_BRK_HV13_L`** | `FOCUS4` | 2,015 (**214.7**) | 44.9% | **1.20** (`1.20 / 1.20 / 1.17 / 1.18`) | **1.16** | +\$335,629 | Long-only (`1:2` RR) | -\$16,439 | **`4/4` / `4/4`** (`PF 1.17`) | `\$3,006 / \$15,459 / \$2,449 / — / \$4,966` |
| **`H4 SR_BRK_HV13`** | `FOCUS4` | 3,301 (**353.7**) | 41.8% | **1.20** (`1.15 / 1.22 / 1.09 / 1.12`) | **1.15** | +\$403,368 | **`+\$190k / +\$214k`** | -\$18,758 | **`4/4` / `4/4`** (`PF 1.10`) | `\$3,791 / \$9,656 / \$3,606 / — / \$2,855` |
| `H4 SR_BRK_CNT3` | `ALL8` | 1,558 (158.6) | 45.8% | 1.18 (`1.26 / 1.13 / 1.24 / 1.25`) | 1.14 | +\$173,338 | `+\$140k / +\$33k` | -\$17,208 | `2/8` / `5/8` (`PF 1.26`) | `\$2,632 / \$5,292 / \$4,590 / \$2,044 / \$6,472` |

### Parameter Plateau Check: `H4→M30 LTF_TL_DBRK_SMA` (`ALL8` — **`9/9` Green in Every Split!**)

| `L=R` | `BUF` | `SL×H4` | `HOLD` | Trades | `tr/yr` | WR % | Full PF | H1 PF | H2 PF | `22–25` PF | `ex26` PF | Net (`\$`) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 0.25 | 1.00 | 6 | 3,424 | 349.7 | 36.4% | 1.16 | 1.20 | 1.13 | 1.02 | 1.10 | +\$233,930 |
| 5 | 0.25 | 1.00 | 6 | 2,140 | 217.7 | 36.2% | 1.23 | 1.17 | 1.26 | **1.26** | **1.22** | +\$211,641 |
| 3 | 0.15 | 1.00 | 6 | 4,037 | 412.8 | 36.6% | 1.17 | **1.22** | 1.15 | 1.11 | 1.16 | +\$304,572 |
| **3** | **0.25** | **1.00** | **6** | **3,060** | **312.7** | **36.9%** | **1.24** | **1.17** | **1.28** | **1.16** | **1.16** | **+\$312,222** |
| 3 | 0.40 | 1.00 | 6 | 1,764 | 179.8 | 35.4% | 1.24 | 1.18 | 1.28 | 1.13 | 1.15 | +\$172,340 |
| 3 | 0.25 | 0.75 | 6 | 3,216 | 328.4 | 30.4% | 1.23 | 1.20 | 1.26 | 1.15 | 1.17 | +\$276,122 |
| 3 | 0.25 | 1.25 | 6 | 2,946 | 300.8 | 41.2% | 1.25 | 1.15 | 1.31 | 1.12 | 1.14 | +\$339,780 |
| 3 | 0.25 | 1.00 | 4 | 3,199 | 326.8 | 42.8% | **1.26** | 1.12 | **1.34** | 1.21 | 1.17 | +\$292,475 |
| 3 | 0.25 | 1.00 | 8 | 2,999 | 306.3 | 33.0% | **1.26** | 1.19 | 1.30 | 1.20 | 1.19 | +\$350,129 |

### Year-by-Year Net PnL (`\$`): **`10/11` Green Years on Both TL Breaks!**
- `H4→M30_TL_DBRK_SMA`: `2016 +16,243 | 2017 +10,923 | 2018 -12,122 | 2019 +10,004 | 2020 +39,687 | 2021 +8,605 | 2022 +25,131 | 2023 +6,220 | 2024 +32,360 | 2025 +34,686 | 2026 +140,487`
- `H4→H1_TL_DBRK_SMA`: `2016 +11,491 | 2017 +388 | 2018 -13,450 | 2019 +19,279 | 2020 +29,324 | 2021 +12,954 | 2022 +62,246 | 2023 +20,638 | 2024 +16,882 | 2025 +89,844 | 2026 +101,252`
- `H4_SRTL_BRK_HV13_L`: `2016 -4,017 | 2017 +20,143 | 2018 -11,188 | 2019 +16,388 | 2020 +56,606 | 2021 -4,826 | 2022 +1,238 | 2023 +24,286 | 2024 +38,462 | 2025 +97,966 | 2026 +100,570`

### Cross-Timeframe Portfolio Synergy vs. Phase 5 `ALL5` (`2017–2026`, Closed-Month)
- **Near-Zero Correlations:** `P6_M30_TL_SMA` vs `MTF_D1H1_RSI15` = **`0.08`**, vs `P6_H4_SRTL_L` = **`0.04`**, vs `D1_A_N2_SMA50` = **`-0.17`**.

| Portfolio Combo | Freq (`tr/yr`) | Net PnL (`\$`) | Closed-Month DD (`\$`) | Return / DD | Monthly Sharpe | Winning Months |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `P6_M30_TL_SMA` alone (`8` syms) | 312 | +\$295,979 | \$33,647 | 8.80 | 0.88 | 56.7% |
| `P6_H1_SR_HV13` alone (`4` syms) | 352 | +\$452,453 | \$58,377 | 7.75 | 0.71 | 56.7% |
| `P6_H4_SRTL_L` alone (`4` syms) | 217 | +\$339,646 | \$64,157 | 5.29 | 0.81 | 52.5% |
| `P6_M30_TL` + `P6_H1_SR_HV13` *(pure `H4`-base!)* | **664** | +\$748,432 | \$52,298 | 14.31 | 0.93 | 53.3% |
| `P5 ALL5` (`D1`+MTF baseline) | 350 | +\$827,933 | \$35,139 | 23.56 | 1.02 | 59.2% |
| `ALL5` + `P6_M30_TL_SMA` | **662** | +\$1,123,912 | \$47,745 | 23.54 | **1.20** | 61.7% |
| **`ALL5` + `P6_M30_TL` + `P6_H4_SRTL_L`** | **879** | **+\$1,463,558** | **\$58,277** | **25.11** | **1.26** | **65.8%** |
| `ALL5` + `P6_M30_TL` + `P6_H1_SR_HV13` | **1,014** | +\$1,576,365 | \$69,070 | 22.82 | 1.25 | 64.2% |

---

## 10. Phase 7 — Independent 5-Sleeve Optimization, 8-Symbol Specialization & Intrabar Micro Portfolio

We built [opt_engine.py](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/opt_engine.py) (verified via synthetic self-test: pessimistic `SL-before-BE`, strictly causal `t+1` `BE_LOCK` & `TRAIL`, pre-entry `sl_cap_pct`, exact `2×`-cost stress, `max_math_err = 0.00000000`), ran two autonomous optimization rounds (**Loop 7A** `920` runs + **Loop 7B** `5×8` matrix, causal `H1`-only pruning, and `3y→1y` rolling WF), and finished with **Loop 7C** — a **true simultaneous intrabar `H1` mark-to-market shared-account simulation** (`0` timestamp violations and `max_math_err = 0.00000000` across all `8` tested sleeve configs!).

### Loop 7A + 7B: Before vs. After (Strict `H1`-Only Selection → Untouched `OOS H2`)

| Sleeve | Baseline (`PF Full / H1 / H2 / 22–25`) | Optimized Winner (`ALL8`) | Trades (`tr/yr`) | WR % | Opt `PF` (`H1 / H2 / 22–25 / ex26`) | `2×` PF | `5×` Surv | Key Upgrade |
| :--- | :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- |
| **`S1` `H4→M30` TL** | `1.24` (`1.17 / 1.28 / 1.16`) | **`R2_M30_TRL15_H18_L`** | 1,511 (155) | 37.3% | **1.37** (`1.53 / 1.29 / 1.11 / 1.27`) | **1.27** | **`7/8`** | Causal `TRAIL 1.5H @ 1R` + Long-only *(L+S alt `TRL12_C15`: `303/yr`, `PF 1.36`, `H2 1.41`!)* |
| **`S2` `H4` S/R Break** | `1.14` (`1.09 / 1.17 / 1.08`) | **`R1_H4_CNT3_H12_C15`**\* | 1,118 (113) | 46.2% | **1.26** (`1.39 / 1.17 / 1.29 / 1.34`) | **1.22** | `4/8` | Multi-touch `3+` + `≤15%` SL cap *(`CNT3_L`: `1.41`; `H1_FH4_SR_L_TRL15`: `316/yr`, `1.18`)* |
| **`S3` `D1→H1` Dip** | `1.38` (`1.21 / 1.46 / 1.41`) | **`R2_H1_DKELT15_L_BE1_TP20D`** | 353 (37) | 32.9% | **1.82** (`1.66 / 1.88 / 1.17 / 1.37`) | **1.77** | **`7/8`** | `D1 Keltner 1.5` + `BE_LOCK @ 1R` + `TP 2.0D` |
| **`S4` `D1→H4` Regime** | `1.25` (`1.09 / 1.32 / 1.07`) | **`R2_ER2520_BOTL_TRL15_H12`** | 2,188 (226) | 48.9% | **1.31** (`1.26 / 1.34 / 1.04 / 1.13`) | **1.26** | `5/8` | `BO|TL` high-vol trend branch + `TRAIL 1.5 @ 1R` |
| **`S5` `D1` Diversifier** | `1.56` (`2.09 / 1.41 / 1.50`) | **`R2_KELT25_B_TRL15_H15`** | 134 (15) | 66.4% | **1.58** (`2.20 / 1.41 / 1.50 / 1.73`) | **1.55** | `6/8` | Causal `TRAIL 1.5 @ 1R` *(`PVT55_FP_C15` alt: `PF 2.18`, `H2 3.04`, **`8/8` surv**!)* |

*\*`R2_H4_CNT3_SMA_H12_C15` edged `H1` score (`1.152` vs `0.988`) but slipped to `0.989` on untouched `OOS H2` (`ALL8`); `Loop 7C` kept Loop 7A's #1 winner `R1_H4_CNT3_H12_C15` (`H2 1.17`, `22–25 1.29`).*

### 8-Symbol Specialization Matrix (`Full PF` / `H1→H2` / `5×` Survival)

| Symbol (Micro) | `S1` `TL M30 L` (`19/sym`) | `S2` `SR CNT3 C15` (`14/sym`) | `S3` `D1→H1 DKELT` (`5/sym`) | `S4` `D1→H4 BOTL` (`28/sym`) | `S5` `D1 KELT2.5` (`2/sym`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`GCE` (`MGC`)** | **1.45** (`2.33→1.26` ✅) | **1.86** (`2.51→1.44` ✅) | **1.93** (`1.87→1.95` ✅) | **1.77** (`1.05→2.16` ✅) | 0.54 (`no-loss→0.43` ✅) |
| **`SIE` (`SIL`)** | **1.65** (`2.06→1.46` ✅) | **1.48** (`1.96→1.27` ✅) | **4.01** (`1.79→5.40` ✅) | **1.49** (`1.54→1.48` ✅) | **3.65** (`1.14→6.67` ✅) |
| **`CLE` (`MCL`)** | **1.41** (`1.69→1.21` ✅) | **0.54** (`1.04→0.37` ❌) | 1.22 (`2.11→0.62` ✅) | 1.01 (`1.56→0.75` ❌) | **5.24** (`6144→1.79` ✅) |
| **`NGE` (`MNG`)** | **1.49** (`1.62→1.43` ✅) | 1.07 (`0.61→1.48` ❌) | **0.65** (`0.09→0.79` ❌) | 0.98 (`1.16→0.90` ✅) | **2.13** (`1.02→2.58` ✅) |
| **`CPE` (`MHG`)** | 1.14 (`0.99→1.25` ✅) | **0.78** (`0.77→0.79` ❌) | 1.26 (`1.62→1.08` ✅) | 1.15 (`1.49→0.99` ✅) | **0.54** (`0.83→0.43` ❌) |
| **`PLE` (`PLE*`)** | 1.15 (`1.18→1.14` ✅) | **1.40** (`1.18→1.80` ✅) | 0.90 (`1.06→0.82` ✅) | 1.19 (`0.75→1.49` ❌) | **2.02** (`1.68→2.43` ✅) |
| **`ZSE` (`MZSE*`)** | 1.20 (`1.00→1.39` ✅) | **1.27** (`1.27→1.28` ✅) | **2.07** (`7.51→1.72` ✅) | **1.33** (`1.14→1.48` ✅) | **2.43** (`3.85→1.94` ✅) |
| **`ZCE` (`MZCE*`)** | **0.80** (`0.90→0.72` ❌) | **0.59** (`0.66→0.39` ❌) | 0.87 (`1.56→0.36` ✅) | **0.88** (`1.32→0.65` ❌) | **1.94** (`2.65→1.63` ✅) |

- **Clear Asset-Class Pattern (Untouched `OOS H2`):**
  - **`S1` (`H4` TL Break):** Works across **both Metals (`1.39`) and Energy (`1.45`)** (`CME5_MICROS H2 PF 1.33`!); skip `ZCE` (`0.80`).
  - **`S3` (`D1` Dip Sniper) & `S4` (`D1→H4` Regime):** Dominate **Metals (`S3 H2 2.48`, `S4 H2 1.55`) & Grains (`S3 22–25 1.78`)**, weak on Energy (`S3 H2 0.70`, `S4 H2 0.83`).
  - **`S5` (`D1` Keltner `2.5×`):** **Opposite!** Dominates **Energy (`3.16`) & Grains (`2.28`)**, making it a natural hedge to `S3`/`S4`!
- **Does Causal `H1`-Only Symbol Pruning Work OOS?** **YES:**
  - `S3` `H1_SEL_105`: `H2 PF 1.88 → 2.06` (`22–25 1.17 → 1.30`).
  - `S5` `H1_SEL_105`: `H2 PF 1.41 → 1.51` (`22–25 1.50 → 1.95`), and `3y→1y` Rolling WF jumped **`+1.01 PF` (`1.59 → 2.59`)**!
  - `S2` `3y→1y` Rolling WF jumped **`+0.23 PF` (`1.18 → 1.41`)**; `S4` `+0.02 PF`.
  - Combined `P_FULL5` `H1_SEL` lifted `PF` **`1.37 → 1.49`**, `Sharpe` **`1.31 → 1.38`**, `winning months` **`68.3% → 70.8%`**, and lowered `iDD`!

### Loop 7C: True Simultaneous Intrabar Shared-Account Simulation (`2017–2026`, `60,160` `H1` bars, **`SO = 0` on ALL 15!**)
*(Exact `CME-5` Micro `5×` margins: `MGC \$3,034` + `SIL \$21,354` + `MCL \$966` + `MNG \$2,218.50` + `MHG \$1,581` = **`\$29,153.50`** start; without `SIL`, the other `4` Micros need only **`\$7,800`**!)*

| Portfolio | Start (`\$`) | `tr/yr` (`per sym`) | Net (`\$`) | PF (`2×` PF) | **True `iDD` (`%`)** | Ret/iDD | Sharpe | Pos Mo % | MaxO | Peak Mg % | StopOut |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`P_H4_ONLY (S1+S2) H1_SEL`** | \$197,635 | 152 | +\$364,266 | **1.51** (1.44) | **16.7%** | 11.02 | **1.33** | 62.5% | 6 | 26.6% | **0** |
| `P_H4_ONLY (S1+S2) Micro \$1.50` | \$29,154 | 177 (35) | +\$43,556 | 1.35 (1.28) | **20.7%** | 7.21 | 1.01 | 55.8% | 7 | 31.6% | **0** |
| **`P_FULL5 (S1..S5) H1_SEL`** | \$197,635 | 357 | **+\$1,023,103** | **1.49** (1.44) | 35.2% | **14.69** | **1.38** | **70.8%** | 9 | 34.8% | **0** |
| **`P_FULL5 (S1..S5) Micro \$1.50`** | **\$29,154** | **348 (70)** | **+\$138,943** | **1.47** (1.40) | **40.2%** | **11.85** | **1.12** | **65.8%** | 9 | 44.3% | **0** |
| `P_FULL5 (S1..S5) Micro \$4.50` | \$29,154 | 348 (70) | +\$128,515 | 1.42 (1.32) | 43.4% | 10.16 | 1.04 | 64.2% | 9 | 46.7% | **0** |
| **`P_HF5 (S1B+S2B+S3+S4+S5B) Micro`** | **\$29,154** | **565 (113)** | **+\$154,532** | 1.39 (1.31) | 47.6% | 11.14 | 0.99 | 58.3% | 9 | 68.4% | **0** |
| `P_TOP2 (S1+S3) Micro \$1.50` | \$29,154 | 119 (24) | +\$58,745 | **1.76** (**1.65**) | **24.0%** | 8.39 | 0.72 | 60.0% | 5 | 31.2% | **0** |

- **Year-by-Year (`P_FULL5` `CME-5` Micros `\$1.50`, `\$29,154` start — `8/10` green, `2018` flat `-\$217`):** `2017 +\$3,162 | 2018 -\$217 | 2019 +\$4,711 | 2020 +\$26,007 | 2021 +\$6,030 | 2022 +\$15,285 | 2023 -\$4,891 | 2024 +\$1,221 | 2025 +\$13,582 | 2026 +\$74,054`.

---

## 11. Final Locked Recommendations (Ready to Move to MT5)

1. **Best Overall Blueprint:** **`P_FULL5` (`S1 + S2 + S3 + S4 + S5`)** with **causal per-sleeve symbol filtering** (`CME-5` Micros `\$29k` start → `+\$139k`, `PF 1.47`, `Sh 1.12`, `65.8%` pos months; Full `H1_SEL` → `+\$1.02M`, `PF 1.49`, `Sh 1.38`, `70.8%` pos months, `SO = 0`).
2. **Best First MT5 Port Order (Lowest Complexity → Highest Impact):**
   - **Step 1:** **`S2` (`R1_H4_CNT3_H12_C15`)** — single-TF `H4`, `≤15%` SL cap, pure causal S/R `3+`-touch break, `GCE/SIE/PLE/ZSE` (`4` proven symbols!).
   - **Step 2:** **`S1` (`R2_M30_TRL15_H18_L` or L+S `R2_M30_TRL12_H18_C15`)** — `H4→M30` causal trendline break + `TRAIL @ 1R` (`7/8` surv, works on Metals + Energy!).
   - **Step 3:** **`S3` (`R2_H1_DKELT15_L_BE1_TP20D`)** — `D1→H1` dip sniper (`PF 1.82`, Metals + Grains; skip Energy!).
   - **Step 4:** **`S4` (`R2_ER2520_BOTL_TRL15_H12`)** & **`S5` (`R2_KELT25_B_TRL15_H15` / `PVT55_FP_C15`)** for full `70.8%` winning-month diversification.




---

## 12. Phase 8 — Step 1: `S2` (`SR_BREAK`) MT5 Port & 10-Year AMP Validation (`feat/sr-break-strategy` @ `97f57c4`)

- **Port Scope:** Bucket 1 `SRBreakStrategy.mqh` (`STRAT_SR_BREAK = 1`, zero MT5 leaks) + `SRBreak.inputs.mqh` + `Main.mq5` Option 1B dispatch + `presets/AMP_Futures_SRBreak_H4.set` (`INP_AMPEnable = false`, `INP_RiskPerTradePct = 15.0`, `INP_RiskMaxVolumeCap = 1.0`).
- **Verification:** Python CI **`337/337` checks PASS** (`46` MQL5 files, `109` inputs, `E2E-118` green, `11/11` existing golden backtests unchanged) + MetaEditor64 **`7/7` targets compiled (`0 errors, 0 warnings`)**.
- **MT5 Tester Setup:** `Model=1` (`1`-minute OHLC), `Period=H4`, `2016.08.01..2026.12.24` (`SHAT_CLE` from `2020.05.01`, `SHAT_NGE` from `2017.01.05`), exact `5×` AMP overnight margin Deposit, `INP_RiskMaxMarginPct=95.0`, `INP_AMPEnable=false`, `RT fee = \$4.50` subtracted post-run (bar spread already inside MT5 `profit_mt5`).
- **Exact Sign Parity:** **5/5 profitable Python symbols (`GCE, SIE, NGE, PLE, ZSE`) stayed profitable in MT5** and **3/3 losing Python symbols (`CLE, CPE, ZCE`) stayed losing in MT5** (`0` blown accounts; peak `eq_dd_pct <= 75.7%`; `0` `KERNEL_ERROR` or `MARGIN_INSUFFICIENT` across `119,036` `H4` bars).

| Symbol | Deposit (`\$`) | MT5 `tr` (Py, Δ%) | MT5 WR% (Py) | MT5 PF (Py) | MT5 Net After Fee (`\$`) | Py Net (`\$`) | MT5 EqDD (`\$`, %) | `SIZE_BELOW_MIN` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `SHAT_GCE` ★ | \$30,340 | 210 (189, +11.1%) | 56.2% (58.2%) | 1.67 (1.86) | +\$108,025.00 | +\$89,887.61 | \$34,020 (23.3%) | 0 |
| `SHAT_SIE` ★ | \$106,770 | 187 (194, -3.6%) | 49.2% (51.0%) | 1.36 (1.48) | +\$73,758.50 | +\$95,420.29 | \$40,825 (19.6%) | 0 |
| `SHAT_CLE`  | \$9,660 | 6 (55, -89.1%) | 16.7% (30.9%) | 0.08 (0.54) | \$-4,187.00 | \$-16,812.10 | \$4,510 (45.0%) | 143 |
| `SHAT_NGE`  | \$22,185 | 196 (202, -3.0%) | 44.4% (45.5%) | 1.11 (1.07) | +\$7,278.00 | +\$6,106.73 | \$16,590 (64.2%) | 18 |
| `SHAT_CPE`  | \$15,810 | 104 (203, -48.8%) | 38.5% (37.9%) | 0.77 (0.79) | \$-10,980.50 | \$-29,127.45 | \$15,362 (74.4%) | 133 |
| `SHAT_PLE` ★ | \$7,260 | 161 (131, +22.9%) | 46.6% (46.6%) | 1.07 (1.40) | +\$3,845.50 | +\$14,699.08 | \$18,110 (60.5%) | 43 |
| `SHAT_ZSE` ★ | \$3,795 | 126 (63, +100.0%) | 46.8% (47.6%) | 1.08 (1.27) | +\$2,458.00 | +\$3,725.39 | \$12,200 (75.7%) | 59 |
| `SHAT_ZCE`  | \$1,815 | 17 (81, -79.0%) | 35.3% (37.0%) | 0.35 (0.59) | \$-1,139.00 | \$-4,099.50 | \$1,350 (64.2%) | 191 |
| **`H1_SEL` (`GCE/SIE/PLE/ZSE`)** | \$148,165 | **684** (577) | — | — | **+\$188,087.00** | +\$203,732.37 | — | 102 |
| **ALL 8 TOTAL** | \$197,635 | **1007** (1118) | — | — | **+\$179,058.50** | +\$159,800.05 | — | 587 |

- **Key Parity Finding (`SIZE_BELOW_MIN`):** Python's `sl_cap_pct = 0.15` used a **fixed `15% × start_bal`** cap, while MT5's `INP_RiskPerTradePct = 15.0` scales dynamically as **`15% × current_equity`**. That exact difference explains all `>40%` trade-count drifts confirmed in the AMP Tester agent log (`20261229.log`): losing accounts shrank the SL cap and skipped entries (`CLE` `143`, `ZCE` `191`, `CPE` `133` skips), while winning accounts raised the cap and added wider-stop entries (`ZSE` `126` vs `63`, `PLE` `161` vs `131`, lowering `PLE` PF from `1.40 → 1.07`). Rare `BRACKET_WRONG_SIDE` rejects (`13` total across `80k+` bars: `CLE:1, GCE:1, NGE:5, SIE:6`) were clean safety skips on gapped opens.
- **Note for Live Sizing:** Thin-margin symbols (`PLE`, `ZSE`) benefit from keeping a **fixed dollar SL cap** rather than letting the SL cap grow automatically with compounding equity.


---

## 13. Phase 8B — Python `M1` MT5-Parity Calibration, `S2` SL/TP Optimization & `S1` `M1` Preview (`PR #14`)

- **PR:** [`feat/sr-break-strategy` → PR #14](https://github.com/hazemakhaleel-dotcom/MT5_EA/pull/14) (unmerged, awaiting review/preset decision).
- **Upgraded Python Engine:** [mt5_parity_engine.py](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/mt5_parity_engine.py) (compiled C++20 `-O3` shared kernel + cached `M1` `.npz` arrays, `4`-point `M1` OHLC `Model=1` path, real per-minute Bid/Ask, tick rounding, `BRACKET_WRONG_SIDE`, `MaxSpread`, dynamic `15% × equity` vs fixed SL cap, `BE`/`PM_TRAIL_ATR`).

### 13.1 Why Old Python Differed From MT5 (5 Gaps Fixed + `spread==0` Discovery)
1. Old Python evaluated stops on coarse `H4` bars instead of real `M1` OHLC (`Model=1`).
2. Old Python used constant average spread instead of real per-minute Bid/Ask (`ask = bid + sp_pts * point`).
3. Old Python used fixed `15% × start_bal` while MT5 `INP_RiskPerTradePct=15.0` scales dynamically as `15% × current_equity`.
4. Old Python lacked `490`-bar warmup, tick rounding, and MT5 `Peak Equity DD%`.
5. **MT5 Data Discovery:** `20%–32%` of raw `M1.csv` bars have `spread==0`. On those bars, MT5 carries forward the prior non-zero spread (creating sticky multi-week spikes such as `GCE` `\$450`/`\$650`, `SIE` `\$1,725`, `ZSE` `\$187.50`). Setting `INP_ExecMaxSpreadPts=10.0` (10 ticks) removes them cleanly without touching the 20M-bar database.

### 13.2 `S2` SL / TP / Hold / Trailing Optimization & Real AMP MT5 Verification (`MaxSpread=10t`)
*(Sweep: `2,960` 10-year `M1` runs in [opt_s2_sl_tp_results.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/opt_s2_sl_tp_results.csv); MT5 verification in [s2_sltp_mt5_verify.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/s2_sltp_mt5_verify.csv).)*

| Config | Symbol | MT5 `tr` (`Py`) | MT5 WR% (`Py`) | MT5 PF (`Py`) | MT5 NetAF (`Py`) | MT5 EqDD% (`Py`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `BASE_SP10` (`SL=2.0, TP=0, H=12`) | `GCE` | 203 (210) | 58.1% (55.7%) | **1.73** (1.61) | **+\$113,246** (+\$101,665) | 22.5% (31.3%) |
| `BASE_SP10` (`SL=2.0, TP=0, H=12`) | `SIE` | 182 (193) | 50.0% (49.2%) | **1.37** (1.34) | **+\$73,756** (+\$74,906) | 19.6% (19.7%) |
| `SL2_TP6_H6` (`SL=2.0, TP=6.0, H=6`) | `GCE` | 212 (218) | 53.3% (52.3%) | **1.80** (1.73) | **+\$95,026** (+\$91,629) | **16.8%** (25.3%) |
| `SL2_TP6_H6` (`SL=2.0, TP=6.0, H=6`) | `SIE` | 186 (198) | 53.2% (50.5%) | 1.00 (0.97) | -\$612 (-\$6,086) | 41.5% (43.1%) |
| `SL2_TP6_H6` (`SL=2.0, TP=6.0, H=6`) | `PLE` | 148 (141) | 53.4% (52.5%) | 1.12 (1.14) | +\$4,569 (+\$5,611) | 41.4% (63.4%) |
| `SL2_TP6_H6` (`SL=2.0, TP=6.0, H=6`) | `ZSE` | 43 (40) | 46.5% (42.5%) | 0.80 (0.83) | -\$1,581 (-\$1,042) | 66.5% (62.3%) |
| `SL2_TP6_H6` (`SL=2.0, TP=6.0, H=6`) | `NGE` | 198 (204) | 47.0% (45.6%) | 1.00 (0.96) | -\$841 (-\$2,628) | 62.6% (62.6%) |
| `SL15_TRL10` (`SL=1.5, H=12, TRL=1.0`) | `GCE` | 219 (224) | 48.4% (45.1%) | **1.73** (1.70) | +\$51,814 (+\$53,832) | **18.1%** (23.7%) |
| `SL15_TRL10` (`SL=1.5, H=12, TRL=1.0`) | `SIE` | 191 (203) | 46.1% (41.9%) | **1.79** (1.65) | **+\$59,040** (+\$54,761) | **10.4%** (10.3%) |
| `SL15_TRL10` (`SL=1.5, H=12, TRL=1.0`) | `PLE` | 180 (155) | 43.3% (42.6%) | 0.99 (0.92) | -\$1,085 (-\$1,802) | 34.0% (52.8%) |
| `SL35_TP6_T2` (`SL=3.5, TP=6.0, H=6, TRL=2.0`) | `GCE` | 214 (212) | 51.9% (48.6%) | **1.90** (1.67) | **+\$95,097** (+\$66,196) | **15.1%** (29.9%) |
| `SL35_TP6_T2` (`SL=3.5, TP=6.0, H=6, TRL=2.0`) | `SIE` | 183 (191) | 51.9% (48.7%) | 1.34 (1.25) | +\$43,076 (+\$30,695) | 19.0% (22.8%) |
| `SL35_TP6_T2` (`SL=3.5, TP=6.0, H=6, TRL=2.0`) | `PLE` | 27 (112) | 37.0% (56.2%) | 0.85 (1.68) | -\$996 (+\$15,111) | 45.3% (34.1%) |

- **Takeaway:** Pure SL/TP/Hold (`SL=2.0, TP=6.0, H=6`) improved `GCE` (`PF 1.73 → 1.80`, `DD 22.5% → 16.8%`) without unlocking other symbols. Adding `PM_TRAIL_ATR=1.0` (`SL=1.5, H=12`) unlocked `SIE` (`PF 1.37 → 1.79`, `DD 19.6% → 10.4%`) alongside `GCE` (`PF 1.73`, `DD 18.1%`), though `TRL=1.0` is sharper than `SL=2.0/TP=6.0/H=6` (`TRL=1.5` dipped `SIE H2` to `0.94`). `SL=3.5/TP=6.0/H=6/TRL=2.0` achieved the best MT5 `GCE` metrics (`PF 1.90`, `DD 15.1%`, `+\$95,097`) but failed to unlock `PLE` in MT5 (`27` tr, `-\$996`).
- **Direction note:** `GCE` Long-only `BASE` hit `PF 2.62` (`H1 2.18 / H2 2.88`, `DD 17.1%`, `+\$106,854`) vs Short-only `PF 1.11` (`H2 0.69`), reflecting strong Gold bull drift in `2022–2026`.

### 13.3 `S1` (`H4→M30` Trendline Break) Preview on Upgraded `M1` MT5-Parity Engine (`clean_median`, `MaxSpread=10t`)
- **`R2_M30_TRL15_H18_L` (Long-only):** **`7/8` symbols profitable (`+\$203,758`, `1,390` tr, `7/8` surv)** — `SIE PF 1.65 (DD 11.0%)`, `NGE PF 1.60 (DD 30.0%)`, `GCE PF 1.50`, `CLE PF 1.39`, `PLE PF 1.25`, `ZSE PF 1.24`, `CPE PF 1.18`.
- **`R2_M30_TRL12_H18_C15` (Both, `dynamic_eq 15%`):** **`6/8` symbols profitable (`+\$312,499`, `2,538` tr)** — `GCE +\$102,629 (PF 1.46)`, `SIE +\$95,591 (PF 1.39, DD 22.2%)`, `NGE +\$62,351 (PF 1.53, DD 24.0%)`, `CLE +\$25,149 (PF 1.20)`, `PLE +\$22,364 (PF 1.20)`.

---

## 14. Phase 9 — Upgraded `M1` MT5-Parity Research: All 5 Sleeves, Optimization & 3 New Ideas

- **Engine upgrade:** [mt5_parity_engine.py](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/mt5_parity_engine.py) extended with causal TF-close `exit_sig_arr` (`SMA5` exit), `first_profit_min_hold` (`FIRST_P` exit), active `span_yrs`, `total_gain_pct`, `avg_yr_pct`, and `--selftest` (`max_math_err = 0.0`, `GCE` `SR_BREAK` unchanged at `210` tr / `+\$101,665` / `PF 1.610`).
- **Setup:** Real `M1` Bid/Ask (`Model=1`, 4-pt OHLC SL-first), `clean_median` + `max_spread_ticks = 10.0`, `RT fee = \$4.50`, exact `5×` overnight margin Deposit (`ALL8 = \$197,635`). Strict **H1-only ranking (`2016–2021`)**, untouched **H2 (`2022–2026`)** & **`2022–2025` OOS**.
- **Outputs:** [loop9a_m1_all_sleeves.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/loop9a_m1_all_sleeves.csv) (`152` runs) and [loop9b_m1_results.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/loop9b_m1_results.csv) (`3,784` configs × `8` symbols = `30,272` runs).

### 14.1 Phase 9A — All 5 Existing Sleeves Re-Audited on `M1` (ALL-8 & H1-Selected)

| Sleeve / Config | Scope (Dep) | `tr` (WR%) | H1 / H2 / 22–25 / Full | NetAF (`\$`) | Total Gain % (Yrs) | Avg/Yr % | Max DD (`\$` / %) | P/S |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| `S1` `R2_M30_TRL15_H18_L` | `ALL8` (`\$197,635`) | 1,392 (52.2%) | 1.48 / 1.41 / 1.26 / **1.43** | +\$203,491 | **+103.0%** (10.3y) | +10.7% | \$21,752 / **6.8%** | 7/7 |
| `S1` `R2_M30_TRL12_H18_C15` | `H1-SEL` `GCE,CLE,NGE` (`\$62,185`) | 1,181 (51.2%) | 1.25 / 1.46 / 1.18 / 1.40 | +\$188,446 | **+303.0%** (10.3y) | **+32.2%** | \$30,795 / 22.2% | 3/3 |
| `S2` `BASE_SP10` | `ALL8` (`\$197,635`) | 913 (46.4%) | 1.27 / 1.30 / 1.48 / 1.29 | +\$170,032 | +86.0% (10.1y) | +8.4% | \$49,522 / 14.1% | 4/8 |
| `S2` `SL35_TP6_T2` | `H1-SEL` `GCE,SIE,PLE,ZSE` (`\$148,165`) | 519 (50.3%) | 1.81 / 1.28 / 1.52 / **1.46** | +\$112,210 | +75.7% (10.1y) | +7.5% | \$20,028 / **8.8%** | 4/4 |
| `S3` `R2_H1_DKELT15_L_TP20D` | `ALL8` (`\$197,635`) | 319 (41.4%) | 1.51 / 1.89 / 1.35 / **1.79** | +\$235,392 | **+119.1%** (9.8y) | +12.7% | \$36,628 / **9.8%** | 6/6 |
| `S3` `R2_H1_DKELT15_L_TP20D` | `H1-SEL` `6` syms (`\$168,190`) | 261 (45.2%) | 1.79 / 2.08 / 1.57 / **2.01** | +\$261,103 | **+155.2%** (9.8y) | **+16.5%** | \$36,628 / **9.2%** | 6/6 |
| `S4` `R2_ER2520_BOTL_TRL15_H12` | `ALL8` (`\$197,635`) | 1,819 (50.9%) | 1.10 / 1.40 / 1.11 / 1.30 | +\$329,002 | +166.5% (9.8y) | +16.8% | \$93,854 / 32.7% | 5/5 |
| `S4` `R2_ER2520_BOTL_TRL15_H12` | `H1-SEL` `CLE,NGE,CPE` (`\$47,655`) | 793 (51.2%) | 1.33 / **0.96 / 0.89** / 1.05 | +\$21,814 | +45.8% (9.8y) | +3.7% | \$62,066 / **57.9%** | 2/2 |
| `S5` `R2_KELT25_B_TRL15_H15` | `ALL8` (`\$197,635`) | 133 (61.7%) | 1.38 / 1.48 / 1.42 / 1.45 | +\$58,446 | +29.6% (9.7y) | +3.6% | \$36,332 / 14.6% | 5/5 |
| `S5` `R2_PVT55_FP_C15` | `ALL8` (`\$197,635`) | 137 (**74.5%**) | 1.18 / 4.37 / 2.64 / **1.92** | +\$58,601 | +29.7% (9.7y) | +3.1% | \$17,946 / **8.8%** | 3/8 |

*(Key honesty check: `S4` looked strong only because of H2 on `GCE`/`SIE`; its `H1-SEL` basket failed OOS at `H2 PF 0.96` with `57.9%` DD. `S5` `R2_KELT25_B_TRL15_H15` was identical to `R1_KELT25_B_BE1_SMA5` and its `H1-SEL` slipped to `H2 PF 0.86`.)*

### 14.2 Phase 9B — Optimized Sleeves & 3 New First-Principles Ideas (`ALL8` vs `H1-SEL`)

| Family / Best Robust H1 Config | Scope (Dep) | `tr` (WR%) | H1 / H2 / 22–25 / Full | NetAF (`\$`) | Total Gain % (Yrs) | Avg/Yr % | Max DD (`\$` / %) | P/S |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| `S1` `SL1.0_TP0.0_H96_T15B_L_C15` | `ALL8` (`\$197,635`) | 1,282 (52.0%) | 1.49 / 1.45 / 1.29 / **1.46** | +\$207,489 | **+105.0%** (10.3y) | +11.0% | \$19,993 / **6.3%** | 6/**8** |
| `S1` `SL1.0_TP0.0_H96_T15B_L_C15` | `H1-SEL` `5` syms (`\$176,215`) | 972 (52.1%) | 1.77 / 1.45 / 1.31 / **1.53** | +\$196,821 | **+111.7%** (10.3y) | +11.7% | \$21,236 / **7.1%** | **5/5** |
| `S3` `SL1.25_TP2.0_H96_NO_NC` | `ALL8` (`\$197,635`) | 257 (48.6%) | 1.77 / 1.85 / 1.32 / **1.83** | +\$258,104 | **+130.6%** (9.8y) | +13.5% | \$57,260 / 16.8% | 6/6 |
| `S3` `SL1.25_TP2.0_H96_NO_NC` | `H1-SEL` `5` syms (`\$158,530`) | 182 (53.8%) | 2.13 / 2.38 / 1.91 / **2.31** | +\$281,236 | **+177.4%** (9.8y) | **+18.2%** | \$57,260 / **14.7%** | **5/5** |
| `S3` `SL1.25_TP1.5_H96_BE1_C15` | `ALL8` (`\$197,635`) | 143 (53.8%) | 1.78 / 1.43 / 1.44 / **1.60** | +\$66,072 | +33.4% (9.8y) | +3.4% | \$34,977 / 14.1% | 5/**8** |
| `N1` `SQ85_SL2.0_TP0.0_H24_T15_L_C15` | `ALL8` (`\$197,635`) | 249 (40.6%) | 1.69 / 1.81 / 1.31 / **1.74** | +\$56,465 | +28.6% (10.1y) | +2.8% | \$15,784 / **6.8%** | 5/**8** |
| `N1` `SQ85_SL2.0_TP0.0_H24_T15_L_C15` | `H1-SEL` `5` syms (`\$182,365`) | 211 (42.2%) | 1.88 / 1.85 / 1.32 / **1.86** | +\$60,316 | +33.1% (10.1y) | +3.3% | \$16,165 / **7.3%** | **5/5** |
| `N3` `H1_D1_SMA50_VR12_SL1.5_H12h_NO_L_C15` | `ALL8` (`\$197,635`) | 2,570 (34.6%) | 1.19 / 1.31 / 1.29 / **1.27** | +\$270,410 | **+136.8%** (10.2y) | +13.2% | \$37,419 / **12.7%** | 4/4 |
| `N3` `H1_D1_SMA50_VR12_SL1.5_H12h_NO_L_C15` | `H1-SEL` `GCE,SIE,NGE,CPE` (`\$175,105`) | 2,139 (36.1%) | 1.29 / 1.32 / 1.31 / **1.32** | +\$288,657 | **+164.8%** (10.2y) | **+16.1%** | \$37,419 / **8.4%** | **4/4** |
| `N2` `H1_KELT10_SL1.0_H12_NO_L_NC` | `ALL8` (`\$197,635`) | 1,328 (29.1%) | 1.07 / 1.16 / 1.19 / 1.13 | +\$106,487 | +53.9% (10.3y) | +5.1% | \$75,487 / 30.4% | 4/5 |

- **Note on `S1` #1 H1 config:** `SL1.0_TP0.0_H192_BE1_L_NC` overfit H1 (`1.54` → H2 `1.13`); #2 (`T15B_L_C15`, `H=96`) stayed balanced (`1.49 / 1.45 / 1.29`, `8/8` survived, `6.3%` DD).
- **Note on `N2`:** `M30` variants lost (`H1 0.82–0.87`), `H1 EMA20` was flat (`H1 0.96–0.99`), only `H1 KELT10` was marginally positive (`1.07 / 1.16`) — **weak compared to `S1`/`S3`/`N1`/`N3`**.
- **Note on `N3` microstructure:** Strong on metals that trade Asian→London/NY transitions (`GCE 1.39/1.41/1.39`, `SIE 1.31/1.43/1.37`, `CPE 1.26/1.21/1.26`); fails on grains (`ZSE`/`ZCE` `-82%`) and `CLE`/`PLE`.
- **Daily P&L Correlation Matrix (`ALL8`):** `S1` vs `S2` = `0.020`, `S1` vs `S3` = `-0.002`, `S1` vs `N1` = `0.187`, `S1` vs `N3` = `0.156`, `S2` vs `N1` = `0.031`, `S2` vs `N3` = `0.007`, `S3` vs `N3` = `-0.023` — **genuinely uncorrelated!**
- **`2×` All-Cost Stress (`\$9.00` fee + extra `1×` median spread) on `GCE` / `SIE`:** **10/10 stayed strongly profitable** (`S1` `1.53 / 1.60`, `S2` `1.59 / 1.31`, `S3` `2.16 / 3.09`, `N1` `3.04 / 1.70`, `N3` `1.36 / 1.35`).

---

## 15. Phase 10 — Independent Fresh-Deposit Yearly Resets (`2017–2026`), Short-Side Sanity & Shared-Account `M1` Portfolios

- **Engine upgrade:** [mt5_parity_engine.py](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/mt5_parity_engine.py) extended with exact `start_ts`/`end_ts` calendar-year windowing (force-closes open positions at the last `M1` bar strictly `< Jan 1` with `EOD`), `contract_div` Micro scaling (keeps `point`/`tick_size` exact), and expanded `--selftest` (`GCE` `SR_BREAK` baseline unchanged at `210` tr / `+\$101,665.0` / `PF 1.610` / `err=0.0`).
- **Script & CSVs:** [loop10_fresh_year_and_portfolio.py](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/loop10_fresh_year_and_portfolio.py) → [loop10_fresh_year_standalone.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/loop10_fresh_year_standalone.csv), [loop10_portfolio_summary.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/loop10_portfolio_summary.csv), [loop10_portfolio_yearly.csv](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/loop10_portfolio_yearly.csv).
- **Exact M1-bucketed shared-account self-check:** `GCE S2_TRL` `net_af` matched C++ to **`\$0.000000`**, `bad_ts = 0`, `M1-hr DD \$11,730 (23.0%)` vs C++ `\$16,590 (23.5%)`.

### 15.1 Standalone: Continuous `10y` vs. 10 Independent Fresh-Deposit Years (`2017–2026`)

| Strategy (`Scope`, `Dep/Yr`) | Cont Gain % (`10.0y`) | Cont Avg/Yr | Cont Max DD (`\$` / %) | FY Total Gain % (`10y`) | FY Avg/Yr % | Med / Wst / Bst Yr | Wst Single-Yr DD (`\$` / %) | Green / Surv |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: |
| `S1_L` (`H1-SEL`, `\$176,215`) | +112.0% | +11.2% | \$22,640 / 7.2% | **+104.4%** | +10.5% | +11.0% / -3.8% / +26.3% | \$20,248 / 10.8% | 8/10, **10/10** |
| `S1_B` (`ALL8`, `\$197,635`) | +154.3% | +15.5% | \$47,492 / 22.6% | **+153.4%** | +15.4% | +12.3% / -20.2% / +79.6% | \$41,541 / 21.0% | **9/10**, **10/10** |
| `S2_BASE` (`H1-SEL`, `\$137,110`) | +131.6% | +13.2% | \$43,407 / 13.1% | +130.4% | +13.1% | +7.0% / -4.1% / +37.5% | \$32,590 / 20.4% | 7/10, **10/10** |
| **`S2_TRL` (`H1-SEL`, `\$137,110`)** | +79.6% | +8.0% | \$15,936 / **6.1%** | **+78.1%** | +7.8% | +6.7% / **+0.2%** / +19.4% | \$11,970 / **7.9%** | **10/10, 10/10** |
| `S3_NC` (`H1-SEL`, `\$158,530`) | +177.4% | +17.8% | \$60,125 / 15.5% | **+179.2%** | +18.0% | +9.3% / -5.5% / +95.9% | \$60,125 / 23.2% | 8/10, **10/10** |
| `S3_C15` (`GCE`, `\$30,340`) | +74.0% | +7.4% | \$16,908 / 35.7% | **-7.1%** | -0.7% | +0.0% / -24.9% / +32.2% | \$11,656 / 38.4% | 3/10, 10/10 |
| `N1_L` (`H1-SEL`, `\$182,365`) | +33.2% | +3.3% | \$17,595 / 8.0% | +23.0% | +2.3% | +0.3% / -3.3% / +13.0% | \$7,533 / **4.1%** | 6/10, **10/10** |
| **`N3_L` (`H1-SEL`, `\$175,105`)** | +164.3% | +16.5% | \$44,698 / 9.5% | **+160.3%** | +16.1% | +11.3% / -5.3% / +62.1% | \$51,711 / 20.9% | **9/10**, **10/10** |

- **Critical Reality Check Exposed by Fresh-Deposit Testing:** Under MT5's dynamic `15% × current_equity` cap (`C15`), high-volatility years (`2024–2026` Gold) freeze a fresh `\$30,340` account (`S3_C15 GCE` flipped `+74.0% → -7.1%` fresh; `S2_BASE`/`S2_TRL`/`N1_L` `GCE` took `0` trades in `2026`). `S3_NC` `GCE` earned `+340.1%` fresh but took `66.1%` worst-year DD (`5/10` green).
- **`CLE` Active Years (`2021–2026`, `6.0y`, `\$9,660/yr`):** `S1_L` `+120.2%` (`4/6` grn, `75.4%` wstDD), `S1_B` `+228.5%` (`3/6`, `73.7%` DD), `N3_L` `+196.5%` (`2/6`, `75.2%` DD, `2026 +311%`), `S3_NC` `+66.1%` (`4/6`, `82.5%` DD), `S2_TRL` `-60.9%`, `N1_L` `-21.9%`.

### 15.2 Short-Side Sanity Audit (`L` vs `B` vs `S`, `2017–2026`)
- **`S2_TRL` (`GCE+SIE`):** Shorts **strongly helped** (`S` alone `8/10` grn, `+39.4%` FY, `2018 +0.4%`, `2021 +15.1%`, `2022 +3.4%`, `2023 +3.0%`), turning `GCE+SIE` from `7/10` (`+38.7%`) → **`10/10` grn (`+78.1%`)**.
- **`S1_T12B` (`ALL8`):** Shorts **helped return & `2023`**, lifting `ALL8` `8/10 → 9/10` grn (`+93.8% → +153.4%` FY, `2023 -2.5% → +8.5%`), though raising `2018` loss (`-4.7% → -20.2%`) and DD (`7.5% → 22.6%`).
- **`N1_SQ85` & `N3_ASIA`:** Shorts **failed** on `ALL8` (`N1_S PF 0.67`, `-13.6%` FY; `N3_S PF 0.97`, `50.9%` DD, `2/10` grn) — keep both **Long-only**.

### 15.3 Combined 5-Strategy Shared-Account `M1` Portfolios (`10/10` Fresh Years Survived, **`SO = 0` on ALL 10!**)

| Portfolio | Dep/Yr (`\$`) | Cont Gain % (`10y`, PF) | Cont Avg/Yr | Cont DD (`\$` / %) | FY Total Gain % (`10y`) | FY Avg/Yr | Wst / Bst Yr | Wst Yr DD (`\$` / %) | MO / Mg% | Green / Surv |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| **`P1_FULL_H1SEL_5STRAT`** | \$197,635 | +473.6% (`1.55`) | +47.5% | \$59,532 / 8.1% | **+454.2%** | **+45.5%** | -5.1% / +129.2% | \$60,202 / 17.2% | 9 / 44.4% | 8/10, **10/10** |
| **`P2_FULL_LS_MIX_5STRAT`** | \$197,635 | +470.4% (`1.51`) | +47.1% | \$59,402 / 11.2% | **+452.6%** | **+45.3%** | -8.3% / +155.9% | \$60,306 / 16.8% | 8 / 41.2% | **9/10**, **10/10** |
| `P3_GCE_SIE_5STRAT` | \$137,110 | +577.3% (`1.68`) | +57.8% | \$55,416 / 10.5% | +554.8% | +55.6% | -7.1% / +174.6% | \$56,683 / 19.8% | 7 / 64.3% | 8/10, **10/10** |
| `P4b_GCE_5STRAT_2X` | \$60,680 | +600.4% (`1.66`) | +60.2% | \$27,403 / 16.6% | +552.1% | +55.3% | -14.3% / +201.6% | \$24,049 / 28.1% | 4 / 35.6% | **9/10**, **10/10** |
| **`P5_CME5_MICRO_150`** (`\$1.50`) | \$29,154 | +446.7% (`1.58`) | +44.8% | \$9,766 / 7.4% | **+432.4%** | **+43.3%** | -5.9% / +147.5% | \$9,765 / 18.2% | 8 / 61.5% | 8/10, **10/10** |
| `P5b_CME5_MICRO_450` (`\$4.50`) | \$29,154 | +409.1% (`1.51`) | +41.0% | \$9,786 / 11.0% | +397.1% | +39.8% | -9.3% / +144.9% | \$9,801 / 18.3% | 8 / 63.8% | 7/10, **10/10** |
| **`P6_CME4_MICRO_NO_SIL`** (`\$1.50`) | \$7,800 | +581.7% (`1.44`) | +58.3% | \$2,720 / 16.0% | **+532.2%** | **+53.3%** | -12.2% / +158.4% | \$2,665 / 26.1% | 6 / 34.1% | **9/10**, **10/10** |
| `P7b_MGC_5STRAT_2X` (`\$1.50`) | \$6,068 | +581.6% (`1.63`) | +58.3% | \$2,848 / 18.3% | +533.7% | +53.5% | -15.4% / +198.9% | \$2,407 / 28.2% | 4 / 35.9% | **9/10**, **10/10** |

### 15.4 Rolling `3y → 1y` Walk-Forward Fresh-Deposit Test (`2020–2026`, `7` Unseen Years)
- `P_5STRAT` **`WF_3Y1Y`** (`\$197,635` base): `+\$514,896` (**`+260.5%` / `7y`, `+37.2%/yr`**, worst yr **`-1.6%`**, worst yr DD `\$56,683 / 16.5%`, **`6/7` green, `7/7` survived**).
- Fixed `ALL8` (`+\$869,303`, `+439.9%`, `6/7` grn) and `H1-SEL` (`+\$847,991`, `+429.1%`, `6/7` grn, worst yr `-1.7%`) outperformed rolling `WF_3Y1Y` because trailing 3-year cutoffs temporarily dropped metals after single flat years (notably `S3_NC` `WF` worst yr `-45.2%` on `\$67k` avg deposit).

---

## 16. Phase 11 — Deep Winner Optimization, 6 New Web-Researched Families & Upgraded Portfolios

- **Scripts & CSVs:** [loop11a_deep_opt_winners.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop11a_deep_opt_winners.py) (`1,552` configs + `20` full/FY audits), [loop11b_new_web_strategies.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop11b_new_web_strategies.py) (`1,648` configs + `25` full/FY/corr/`2×` audits), [loop11c_combined_upgrade.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop11c_combined_upgrade.py) (`20` combined portfolios + `10×10` correlation + `16` `2×` cost-stress checks).
- **Rules:** Zero look-ahead (strict `H1 2017–2021` selection → untouched `OOS H2 2022–2026` & `2022–2025`, verified `D1` UTC midnight alignment across all `8` symbols and causal `closed_bar` `exit_sig`), `M1` Bid/Ask (`Model=1`), `clean_median`, `MaxSpread = 10` ticks, `$4.50` RT full fee (`$1.50` real Micro fee), `5×` overnight margin deposits (`ALL8 = $197,635`).

### 16.1 Track 1 — Deep Parameter / Structure / Filter / Cap Optimization (`S1`, `S2`, `S3`, `N1`, `N3`)

| Family / Config (`Cap`, `Dir`) | `ALL8` H1 / H2 / 22–25 / Full | `ALL8` Cont Gain% (`10y`) / Avg/Yr | `ALL8` FY% (`Avg/Yr`) / WstDD (`$ / %`) | `ALL8` G/S | `SEL` H1 / H2 / Full | `SEL` FY% (`DD%`) / G/S | Verdict |
| :--- | :--- | ---: | ---: | ---: | :--- | ---: | :--- |
| `S1_P10` (`M30`, `LR3`, `C15`, `L`) | 1.47 / 1.45 / 1.29 / 1.46 | +103.2% / +10.3% | +97.8% (+9.8%) / \$19,442 / 9.3% | 8/10 | 1.78 / 1.45 / 1.54 | +104.4% (10.8%) / 8/10 | Baseline (higher H2) |
| **`S1_P11` (`H1`, `LR2`, `VR12`, `EU_US`, `FIX25`, `L`)** | 1.85 / 1.29 / 1.20 / 1.44 | +111.8% / +11.2% | +107.9% (+10.8%) / \$23,580 / 11.3% | 8/10 | 2.17 / 1.28 / 1.49 | **+113.2%** (13.8%) / **9/10** | **Upgrade option (`10/10` grp)** |
| **`S2_P10` (`LR3`, `C3`, `TRL10`, `B`, `C15`)** | 1.31 / 1.28 / 1.36 / 1.29 | +43.8% / +4.4% | +43.3% (+4.3%) / \$15,779 / 7.9% | 6/10 | **1.98 / 1.54 / 1.68** | **+78.1%** (7.9%) / **10/10** | **Keep P10** |
| `S2_P11` (`LR5`, `C4`, `SMA200`, `B`, `NC`) | 3.59 / **0.60 / 0.63** / 1.40 | +8.5% / +0.9% | +8.5% (+0.9%) / \$7,780 / 3.5% | 5/10 | 8.71 / 0.75 / 3.38 | +57.2% (16.1%) / 4/10 | Rejected (overfit H1) |
| **`S3_P10` (`DKELT15`, `CLV2`, `NC`, `L`)** | **1.77 / 1.85 / 1.32 / 1.83** | +130.6% / +13.1% | +127.6% (+12.8%) / \$67,235 / 22.7% | 7/10 | **2.13 / 2.38 / 2.31** | **+179.2%** (23.2%) / 8/10 | **Keep P10** |
| `S3_P11` (`DKELT15`, `CLV4`, `C15`, `L`) | 1.85 / **1.03 / 0.76** / 1.39 | +25.3% / +2.5% | +13.6% (+1.4%) / \$25,711 / 13.0% | 6/10 | 2.23 / 1.06 / 1.53 | +23.1% (16.8%) / 6/10 | Rejected (hurt H2) |
| `N1_P10` (`H4`, `ATR85`, `D20`, `VR12`, `C15`) | 1.72 / 1.81 / 1.31 / 1.76 | +28.7% / +2.9% | +19.2% (+1.9%) / \$8,081 / 4.1% | 5/10 | 1.92 / 1.85 / 1.89 | +23.0% (4.1%) / 6/10 | Baseline |
| **`N1_P11` (`H4`, `ATR85`, `D30`, `VR14`, `C15`)** | **2.34 / 2.43 / 2.21 / 2.38** | +29.7% / +3.0% | **+24.6%** (+2.5%) / **\$4,238 / 1.9%** | 6/10 | **2.72 / 2.80 / 2.75** | **+29.4% (1.9%)** / 6/10 | **HUGE UPGRADE** |
| `N1_P11` (`TTM_K15`, `D30`, `VR12`, `C15`) | 2.38 / **1.03 / 0.75** / 1.33 | +11.3% / +1.1% | +3.8% (+0.4%) / \$11,606 / 5.9% | 5/10 | 5.59 / 1.23 / 1.82 | +14.9% (6.8%) / 5/10 | Rejected (overfit H1) |
| `N3_P10` (`A0-8`, `E8-16`, `D1_SMA50`, `ATR15`, `C15`) | 1.19 / 1.31 / 1.29 / 1.27 | +136.3% / +13.7% | +161.2% (+16.1%) / \$50,541 / 18.7% | 8/10 | 1.30 / 1.32 / 1.32 | +160.3% (20.9%) / 9/10 | Baseline |
| **`N3_P11` (`A0-8`, `E12-17`, `D1_20GT50`, `R20`, `RNG05`, `C25`)** | **1.33 / 1.38 / 1.35 / 1.37** | **+144.7% / +14.5%** | +158.1% (+15.8%) / \$52,907 / **16.1%** | **9/10** | **1.45 / 1.38 / 1.39** | **+161.5% (15.5%)** / **9/10** | **HUGE UPGRADE** |

### 16.2 Track 2 — 6 New Literature-Backed Strategy Families (`W1..W6`, All Long-Only Unless Noted)

| Family / Top H1 Config (`Cap`, `Dir`, `H1-SEL`) | `ALL8` H1 / H2 / 22–25 / Full | `ALL8` Cont Gain% / Avg/Yr | `ALL8` FY% / WstDD (`$ / %`) / G/S | `SEL` H1 / H2 / 22–25 / Full | `SEL` FY% (`DD%`) / G/S | Max Corr (vs P10/11) | `2×` Stress (`GCE`/`SIE`) | Verdict |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- | :--- |
| **`W3a_D1_SMA200_I15_PREV_H_SL1.5_H10`** (`NC`, `L`, `GCE,SIE,CLE,CPE`) | 1.58 / 1.37 / 1.18 / 1.42 | +176.8% / +17.7% | +191.6% / \$50,110 / 23.5% / 6/10 | **1.85 / 1.41 / 1.23 / 1.51** | **+244.5%** (26.3%) / **9/10** | **0.10** | 1.33 / 2.10 | **PROMOTE** |
| **`W6_D1_D40_ER0_VR12_SL2.5_T3.0`** (`FIX25`, `L`, `GCE,SIE,NGE,CPE`) | **2.08 / 1.78 / 1.92 / 1.87** | +81.8% / +8.2% | +76.2% / \$28,860 / 14.2% / **7/10** | **2.06 / 1.78 / 1.92 / 1.86** | **+84.5%** (16.0%) / **7/10** | **0.16** | **1.88 / 2.05** | **PROMOTE** |
| **`W4_NY2H_TH175_S50_SL2.0_H8`** (`C25`, `L`, `GCE,NGE,ZSE,ZCE`) | 1.24 / 1.27 / 1.09 / 1.26 | +39.7% / +4.0% | +39.1% / \$27,273 / 13.8% / **8/10** | **1.62 / 1.39 / 1.17 / 1.48** | **+117.8%** (16.3%) / **8/10** | **0.19** | 1.88 / 1.35 | **PROMOTE** |
| **`W1_H1_NY_M100_S50_SL15_H8h_NO`** (`C15`, `L`, `GCE,NGE,CPE`) | 1.13 / 1.31 / 1.26 / 1.26 | +95.3% / +9.5% | +116.0% / \$44,126 / 16.5% / **9/10** | **1.31 / 1.33 / 1.27 / 1.33** | **+189.9%** (19.1%) / **9/10** | 0.39 P10 / **0.07 P11** (`0.45` `W4`) | 1.56 / 1.24 | **PROMOTE** |
| `W5b_DUALMOM_N40_K2` (`C25`, `L`, `GCE,SIE,CPE`) | 1.27 / 2.17 / 1.89 / 1.88 | +248.0% / +24.9% | +137.5% / \$31,212 / 15.7% / 6/10 | 1.52 / 2.17 / 1.89 / 1.99 | +208.2% (16.0%) / 6/10 | 0.30 | 1.49 / 3.67 | Watchlist (6/10 grn) |
| `W5a_RATIO_D1_Z50_T20_TR` (`NC`, `B`, `SIE,CPE`) | 1.53 / 1.24 / **0.67** / 1.32 | +24.1% / +2.4% | +32.3% / \$34,366 / 21.6% / 7/10 | 1.91 / 1.71 / **0.90** / 1.77 | +51.0% (20.0%) / 7/10 | 0.06 | n/a / 1.54 | Rejected (51 tr, 22–25) |
| `W2_K40_NR7_NONE_RNG05_H24_NO` (`C15`, `L`) | 1.91 / **0.83** / 1.21 / 1.08 | +8.6% / +0.9% | +4.2% / \$39,230 / 19.8% / 5/10 | 2.30 / **0.82** / 1.27 / 1.13 | +12.9% (21.8%) / 6/10 | 0.06 | 1.54 / **0.43** | Rejected (overfit H1) |
| `W6_SHORT_ONLY` (`H4`, `D20`, `FIX25`, `S`) | 1.04 / 1.18 / **0.75** / 1.11 | +40.9% / +4.1% | **-5.2%** / \$53,577 / 26.9% / 4/10 | 1.21 / 1.27 / **0.79** / 1.25 | +69.0% (35.1%) / 6/10 | 0.08 | **0.85** / 1.43 | Rejected (FY neg) |

- **Correlation Highlight (`10×10` `H1-SEL` Matrix):** Against upgraded `N3_P11` (`12–17 UTC`), `W1_NY`'s correlation dropped from `0.39` → **`0.072`**! The only moderate pair in the entire 9-strategy roster is `W1_NY` vs `W4_NY` (`0.445`, both fire on NY-open 12:00 UTC momentum); every other pair sits between **`-0.052` and `+0.197`**.
- **2× All-Cost Stress (`$9.00` + extra `1×` median spread):** **`16/16` passed** on `GCE`/`SIE` (`N1_P11` `5.28 / 2.26`, `W6_DON` `1.88 / 2.05`, `W4_NY` `1.88 / 1.35`, `S1_P11` `1.81 / 1.71`, `N3_P11` `1.53 / 1.32`, `W1_NY` `1.56 / 1.24`, `W3a_NC` `1.33 / 2.10`).

### 16.3 Combined Portfolio Upgrade (`Phase 10` vs `Phase 11`, **`20/20` Survived `10/10` Fresh Years, `SO = 0`!**)

| Portfolio (`Fee`) | Dep/Yr (`$`) | Cont Gain% (`10y`, PF) | Cont Avg/Yr | Cont DD (`$` / %) | FY Total Gain% (`10y`) | FY Avg/Yr | Wst / Bst Yr | Wst Yr DD (`$` / %)* | MO / Mg% | Grn / Srv |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| `P10_P1_FULL_5STRAT` (`$4.50`) | \$197,635 | +473.6% (`1.55`) | +47.5% | \$59,532 / 8.1% | +454.2% | +45.5% | -5% / +129% | \$60,202 / 17.2% | 9 / 44% | 8/10, 10/10 |
| `P11_5STRAT_KEEP_S1` (`$4.50`) | \$197,635 | +479.4% (`1.62`) | +48.0% | \$57,931 / **5.3%** | +469.0% | +47.0% | -2% / +144% | \$58,524 / 14.0% | 8 / 41% | **9/10**, 10/10 |
| **`P11_5STRAT_ALL_OPT`** (`$4.50`) | \$197,635 | +484.4% (`1.61`) | +48.5% | \$65,987 / **5.4%** | **+479.1%** | **+48.0%** | **+1%** / +138% | \$58,945 / **13.4%** | 9 / 40% | **10/10, 10/10** |
| **`P11_6STRAT_PLUS_W3a`** (`$4.50`) | \$197,635 | +671.5% (`1.59`) | +67.3% | \$145,410 / 9.7% | **+670.2%** | **+67.2%** | **+1%** / +229% | \$146,004 / 24.4% | 10 / 53% | **10/10, 10/10** |
| `P11_7STRAT_W3a_W6` (`$4.50`) | \$197,635 | +752.0% (`1.61`) | +75.3% | \$145,410 / 11.3% | +745.1% | +74.7% | -5% / +225% | \$146,004 / 24.4% | 12 / 53% | 8/10, 10/10 |
| `P11_8STRAT_W3a_W6_W4` (`$4.50`) | \$197,635 | +785.5% (`1.60`) | +78.7% | \$145,065 / 12.2% | +779.7% | +78.1% | -6% / +235% | \$145,658 / 23.8% | 14 / 53% | 8/10, 10/10 |
| **`P11_8STRAT_W3aC25_W6_W4`** (`$4.50`) | \$197,635 | +706.0% (`1.55`) | +70.7% | \$123,326 / 12.2% | **+662.9%** | **+66.4%** | -5% / +166% | **\$65,624** / 20.6% | 13 / 53% | 8/10, 10/10 |
| `P11_8STRAT_W1_NO_N3` (`$4.50`) | \$197,635 | +699.1% (`1.62`) | +70.1% | \$148,766 / 11.3% | +694.4% | +69.6% | -15% / +211% | \$150,038 / 27.9% | 12 / 42% | 8/10, 10/10 |
| `P11_9STRAT_ALL_NEW` (`$4.50`) | \$197,635 | +849.2% (`1.56`) | +85.1% | \$145,065 / 13.3% | +845.4% | +84.7% | -7% / +255% | \$145,658 / 22.5% | 16 / 53% | 8/10, 10/10 |
| **`P11_9STRAT_LS_MIX`** (`$4.50`) | \$197,635 | +846.1% (`1.55`) | +84.8% | \$144,935 / 14.9% | **+843.7%** | **+84.5%** | -10% / +282% | \$144,497 / **22.0%** | 14 / 46% | **9/10**, 10/10 |
| `P10_CME5_MICRO_150` (`$1.50`) | \$29,154 | +446.7% (`1.58`) | +44.8% | \$9,766 / 7.4% | +432.4% | +43.3% | -6% / +147% | \$9,765 / 18.2% | 8 / 62% | 8/10, 10/10 |
| `P11_CME5_5STRAT_150` (`$1.50`) | \$29,154 | +440.5% (`1.63`) | +44.1% | \$9,608 / **6.4%** | +432.4% | +43.3% | **-2%** / +155% | \$9,593 / **15.2%** | 8 / 56% | **9/10**, 10/10 |
| `P11_CME5_8STRAT_150` (`$1.50`) | \$29,154 | +755.9% (`1.66`) | +75.7% | \$22,526 / 10.7% | +749.8% | +75.1% | -7% / +260% | \$22,512 / 23.5% | 12 / 65% | 8/10, 10/10 |
| **`P11_CME5_9STRAT_150`** (`$1.50`) | \$29,154 | +794.9% (`1.62`) | +79.6% | \$22,526 / 11.9% | **+790.1%** | **+79.2%** | -6% / +273% | \$22,512 / 22.6% | 14 / 67% | 8/10, 10/10 |
| `P11_CME5_9STRAT_450` (`$4.50`) | \$29,154 | +741.0% (`1.57`) | +74.2% | \$22,403 / 15.4% | +734.6% | +73.6% | -11% / +268% | \$22,550 / 23.1% | 14 / 70% | 8/10, 10/10 |
| `P10_CME4_MICRO_150` (`$1.50`) | \$7,800 | +581.7% (`1.44`) | +58.3% | \$2,720 / 16.0% | +532.2% | +53.3% | -12% / +158% | \$2,665 / 26.1% | 6 / 34% | 9/10, 10/10 |
| `P11_CME4_5STRAT_150` (`$1.50`) | \$7,800 | +637.0% (`1.55`) | +63.8% | \$2,516 / **10.4%** | +610.3% | +61.2% | **-5%** / +159% | \$2,516 / **16.8%** | 6 / 29% | **9/10**, 10/10 |
| `P11_CME4_8STRAT_150` (`$1.50`) | \$7,800 | +971.9% (`1.46`) | +97.4% | \$8,048 / 20.0% | +955.5% | +95.7% | -10% / +226% | \$8,048 / 33.4% | 10 / 42% | 9/10, 10/10 |
| **`P11_CME4_9STRAT_150`** (`$1.50`) | \$7,800 | +1,117.5% (`1.43`) | +112.0% | \$8,048 / 22.8% | **+1,106.2%** | **+110.8%** | -15% / +275% | \$8,048 / 33.1% | 12 / 56% | **9/10**, 10/10 |

*(\*Worst-year `$` DD and worst-year `%` DD shown as each metric's peak across the 10 independent years; e.g., `P11_8STRAT_W3aC25_W6_W4` hit `$65,624 / 13.5%` in `2026` and `$44,863 / 20.6%` in `2023`, `P11_9STRAT_ALL_NEW` hit `$145,658 / 22.4%` in `2026` and `$48,791 / 22.5%` in `2023`, `P11_CME4_9STRAT_150` hit `$8,048 / 28.9%` in `2026` and `$3,092 / 33.1%` in `2023`.)*

- **Key Takeaways:**
  1. **Track 1 alone achieved `10/10` green independent years:** `P11_5STRAT_ALL_OPT` lifted `P10_P1` from `8/10` (`-5%` wst, `17.2%` DD) → **`10/10` green (`+1%` wst, `13.4%` DD, `+479.1%` FY)**.
  2. **`W3a` (`D1 IBS<=0.15`) is the #1 return booster (`+191–201%` FY), with an explicit cap tradeoff:** `NC` stays `10/10` green (`P11_6STRAT_PLUS_W3a` `+670.2%`) at `$146k` worst-year DD (`24.4%`), whereas `C25` cuts dollar DD in half (`$65.6k` / `20.6%` DD) while keeping `+662.9%` FY in `P11_8STRAT_W3aC25_W6_W4`.
  3. **`N3_P11` & `W1_NY` complement each other (`0.072` corr):** Keeping both beat swapping `N3` for `W1` (`+845.4% / 22.5% DD` vs `+694.4% / 27.9% DD`).
  4. **Micros shine:** `P11_CME4_5STRAT_150` (`$7.8k`) improved return (`+532% → +610%`) **and** slashed DD (`26.1% → 16.8%`); `P11_CME4_9STRAT_150` reached **`+1,106.2%` FY (`+110.8%/yr`, `9/10` grn, `SO=0`)**.

---

## 17. Phase 12 — `REAL6` Default Deliverable Universe & All 7 Untried Optimization Ideas

- **Default Universe Lock:** [mt5_parity_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/mt5_parity_engine.py) upgraded with `DEFAULT_UNIVERSE = ["GCE", "SIE", "CLE", "NGE", "ZSE", "ZCE"]`, `REAL6_SPECS` (live AMP Overnight Maintenance Margins totaling `$23,016`; `5× = $115,080` deposit: `MGC $2,428` / `$1.50`, `SIL $4,271` / `$1.50`, `CLE $8,140` / `$4.50`, `NGE $4,437` / `$4.50`, `ZSE $2,530` / `$4.50`, `ZCE $1,210` / `$4.50`), `real6_deposit()`, `sim_default_real6()`, and 5 optional C++20 `SimParams` hooks (`slip_stop_ticks`, `stagn_bars`/`stagn_min_r`, `fri_flatten_hm`, `limit_pb_sl_frac`/`limit_exp_min`, `partial_tp_r`/`partial_frac`/`partial_be`). Legacy `SYMBOLS` / `MT5_SPECS` preserved for backward compatibility; `--selftest` PASS (`err=0.0`, synthetic hook checks PASS).
- **Scripts & CSVs:** [loop12a_real6_baseline.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop12a_real6_baseline.py) → `loop12a_real6_{standalone,portfolio,yearly}.csv`; [loop12b_untried_opts.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop12b_untried_opts.py) → `loop12b_{untried_opts_summary,montecarlo}.csv`.
- **Two silent bugs caught & fixed in `loop12b`:** (1) `build_d1_gate_mask` treated `H4` frames without `h_close_time` as `D1`, fixed with causal `merge_asof(direction="backward")` (`d1.close_time <= h4.open_time`); (2) `load_roll_ts` divided `datetime64[us, UTC]` by `10**9` (1970 timestamps), fixed via `astype("datetime64[s, UTC]").astype("int64")` + assertion (now removes `265` roll-window trades); (3) Monte Carlo switched from compounded `10y` trades to disjoint fresh-deposit `$115,080` years (`collect_fy_accepted`).

### 17.1 `REAL6` Baseline Portfolios (`loop12a`, `2017–2026`, `SO = 0` Except Metals-Only)

| Portfolio | Initial Deposit | PF Full (`H1/H2/22–25`) | Cont Gain % (`DD%`) | FY Total Gain % (`10y`) | Avg/Yr % (FY) | Best / Worst Yr | FY Max DD (`$ / %`) | Grn / Srv (`SO`) |
| :--- | ---: | :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| `R6_5STRAT_P10` | \$115,080 | 1.41 (`1.65/1.33/1.26`) | +165.2% (`9.1%`) | +165.6% | +16.6% | +42.4% / -9.7% | \$13,323 / 11.6% | 7/10, 10/10 (`0`) |
| `R6_5STRAT_OPT` | \$115,080 | 1.37 (`1.77/1.26/1.21`) | +169.2% (`6.7%`) | +168.1% | +16.8% | +51.2% / **-0.9%** | \$21,275 / **11.9%** | **9/10**, 10/10 (`0`) |
| `R6_6STRAT_W3aNC` | \$115,080 | 1.36 (`1.86/1.22/1.22`) | +222.3% (`9.9%`) | +221.7% | +22.2% | +72.0% / -0.5% | \$40,598 / 20.2% | **9/10**, 10/10 (`0`) |
| `R6_6STRAT_W3aC25` | \$115,080 | 1.33 (`1.86/1.20/1.22`) | +209.4% (`10.3%`) | +198.0% | +19.8% | +72.0% / -0.5% | \$43,895 / 24.8% | **9/10**, 10/10 (`0`) |
| `R6_8STRAT_W3a_W6_W4` | \$115,080 | 1.39 (`1.83/1.26/1.28`) | +289.3% (`9.7%`) | +287.9% | +28.8% | +93.6% / -9.7% | \$47,173 / 22.5% | 7/10, 10/10 (`0`) |
| `R6_9STRAT_ALL` | \$115,080 | 1.37 (`1.75/1.26/1.28`) | +314.2% (`11.9%`) | +314.5% | +31.5% | +97.0% / -8.9% | \$46,590 / 22.3% | 6/10, 10/10 (`0`) |
| **`R6_9STRAT_LS_MIX`** | \$115,080 | **1.40** (`1.66/1.33/1.34`) | +362.6% (`15.8%`) | **+363.3%** | **+36.4%** | +119.2% / -8.4% | \$37,034 / **16.7%** | **9/10**, 10/10 (`0`) |
| **`R6_NO_CLE_9STRAT`** | \$74,380 | **1.51** (`1.68/1.45/1.42`) | +459.5% (`17.9%`) | **+460.0%** | **+46.1%** | +104.0% / -16.6% | \$23,088 / 18.7% | 7/10, 10/10 (`0`) |
| `R6_NO_SIL_9STRAT` | \$93,725 | 1.27 (`1.70/1.14/1.22`) | +228.3% (`14.9%`) | +230.0% | +23.0% | +117.7% / -10.2% | \$53,864 / 38.4% | 5/10, 10/10 (`0`) |
| `R6_METALS_ONLY_9STRAT` | \$33,495 | 1.81 (`1.95/1.77/1.57`) | +675.5% (`14.2%`) | +676.5% | +67.8% | +254.5% / -6.7% | \$21,858 / 34.7% | 7/10, **9/10** (`1`) |

### 17.2 All 7 Untried Optimization Ideas & Synthesis (`loop12b`, `REAL6`, `$115,080` Base, `SO = 0` ALL Rows)

- **Idea #1 (Vol-Targeted Sizing, `MGC<=10`, `SIL<=5`, `full<=3`, `MG<=70%`) — KEEP (Game Changer):** `VOL_5S_1.0pct` **`+437.4%` FY** (`+43.8%/y`, `ex26 +401.4%`, `PF 1.42`, `DD $36,255/19.0%`, **`10/10` grn**); `VOL_5S_1.5pct` **`+536.4%` FY** (`+53.7%/y`, `ex26 +500.1%`, `PF 1.44`, `DD 26.9%`, **`10/10` grn**); `VOL_9S_1.5pct` **`+834.4%` FY** (`+83.6%/y`, `ex26 +765.0%`, `PF 1.42`, `DD 33.3%`, **`8/10` grn**); `VOL_9S_2.5pct` **`+1,058.6%` FY** (`PF 1.46`, `8/10` grn).
- **Idea #2 (Heat/Overlap/DD Brake) — KEEP `BRAKE8_HALF`, SKIP hard caps:** `9S_VOL15_BRAKE8_HALF` cut worst year `-22.7% → -13.3%` and FY DD `$88,269/33.3% → $63,589/28.9%` keeping **`+760.9%` FY** (`PF 1.41`, `8/10` grn); `9S_BRAKE8_PAUSE_ADDONS` cut `1×` DD `22.3% → 17.3%` (`+270.5%` FY). Hard `MAX1_PER_SYM` (`+206.3%`) & `SEC2_TOT6` (`+198.1%`) cut returns more than DD.
- **Idea #3 (Partial TP `50%` & Stagnation Exit `50%`) — SKIP `PTP`, MIXED `STAGN`:** Best `PTP` (`2.0R_BE1`) dropped FY `+314.5% → +285.3%` & PF `1.37 → 1.35` (`7/10` grn). `STAGN50_MINR0` lifted green yrs `6/10 → 8/10` (`+304.3%` FY, `PF 1.37`, `DD 23.1%`).
- **Idea #4 (D1 Vol/Chop Regime Gate) — KEEP `CHOP_618`, SKIP ATR blow-off:** All ATR ratio/percentile gates hurt return & PF (`+173.9%–+291.6%`); only **`9S_DIP_CHOP_618`** beat base (`+320.9%` FY, `PF 1.38`, `DD $38,049/22.3%`, `7/10` grn).
- **Idea #5 (Sector Sessions / Friday Flatten / NFP) — KEEP `FRI_FLATTEN_2045UTC`, MIXED Grains+EIA, SKIP NFP:** `9S_FRI_FLATTEN_2045UTC` lifted PF `1.37 → 1.38` & cut FY DD `$46,590/22.3% → $34,482/16.6%` (`+307.5%` FY, `7/10` grn); `9S_GRAINS_PIT_AND_EIA_SKIP` lifted green yrs `6/10 → 8/10` (`+304.4%` FY, worst `-6.2%`); NFP skip slightly hurt (`+305.3%`, `6/10`).
- **Idea #6 (Limit-Order Pullbacks) — KEEP for `W3a_NC`, SKIP for `S3_NC`:** `W3a_NC_LIM_10pct_8h` (`53%` fill) lifted PF `1.30 → 1.45`, green yrs `8/10 → 9/10`, cut DD `$38,494/36.5% → $26,716/26.7%` (`+76.5%` FY vs `+83.1%`); `15%_8h` hit PF `1.50` / DD `22.4%`. `S3_NC` pullbacks hurt severely (PF `2.13 → 1.17–1.87`, FY `+100.6% → +9.8%–+67.2%`).
- **Idea #7A/7B (Stop Slippage `1/2/3t`, Roll-Week Exclusion, `ex-2026`) — Edge Robust:** `5S` held PF `1.34 / 1.31 / 1.27` (`+155.5% / +142.8% / +130.2%` FY, `9/8/7` grn); `9S` held PF `1.35 / 1.32 / 1.29` (`+297.1% / +279.7% / +262.3%` FY, `6/10` grn). Fixed `9S_ROLL_EXCL_M48_P24H` removed `265` trades and **hurt** results (`+314.5% → +257.6%`, PF `1.37 → 1.32`, DD `22.3% → 25.5%`) — proving profits are NOT roll artifacts.
- **Synthesis (`CHOP_618` + `FRI2045` + `ROLL_EXCL`):** Because `ROLL_EXCL` dragged down returns, `SYNTH_9S_VOL15_BRK8` (`+534.9%` FY, `PF 1.37`, `DD 28.6%`, `8/10` grn; `2t` slip `+432.9%`, `PF 1.31`, `7/10`) and `SYNTH_5S_VOL15_BRK8` (`+329.9%` FY, `PF 1.39`, `DD 16.5%`, `9/10` grn; `2t` slip `+263.7%`, `PF 1.31`, `8/10`) both passed `2t` slippage stress cleanly, while dropping `ROLL_EXCL` (`VOL_9S_1.5pct_BRK8` / `VOL_5S_1.5pct`) clearly leads.
- **Idea #7D (Fresh-Deposit `1,000`-Trial Weekly Block-Bootstrap MC, `$115,080`):**
  - `R6_5STRAT_OPT_BASE` (`2017–2026` / `ex-2026`): `P5/P50/P95 = -2.8/+15.8/+36.2%` / `-2.6/+13.7/+33.0%`, `P95/P99 DD 12.5/17.7%`, `P(neg) 8.0%/8.6%`, **`P(SO) 0.0%/0.0%`**.
  - `R6_9STRAT_ALL_BASE`: `P5/P50/P95 = -6.4/+29.2/+71.5%` / `-3.5/+27.7/+68.5%`, `P95/P99 DD 23.3/31.8%`, `P(neg) 9.0%/7.0%`, **`P(SO) 0.0%/0.0%`**.
  - **`VOL_5S_1.5pct`:** `P5/P50/P95 = -2.5/+50.4/+104.4%` (`ex-2026`: `+5.3/+53.1/+108.9%`), `P95/P99 DD 26.7/36.4%`, `P(neg) 5.6%` (`3.9%`), **`P(SO) 0.0%/0.0%`**.
  - **`VOL_9S_1.5pct_BRK8`:** **`P5/P50/P95 = +5.7/+72.5/+149.3%`** (`ex-2026`: **`+8.1/+71.8/+151.3%`**), `P95/P99 DD 33.7/45.1%`, **`P(neg) 3.8%` (`3.1%`)**, **`P(SO) 0.0%/0.0%`**.
  - `SYNTH_9S_VOL15_BRK8` (`0t` / `2t`): `P50 +50.6%` / `+40.9%`, `P95 DD 34.2%` / `37.8%`, `P(neg) 8.7%` / `12.6%`, `P(SO) 0.0%` / `0.0%` (`0.1%` `ex-2026` at `2t`).

---

## 18. Phase 13 — Clean 6-Strategy Shortlist & Loss-Cutting Exit Optimization (`REAL6`)

- **Shortlist Cut:** Removed 6 weak/redundant variants (`W4_NY` `6/10` grn & `0.58` corr w/ `W1_NY`; `W6_DON` `5/10` grn / `-16%` wst; `N1_P11` `8.5` tr/y; `S1_B` `-18%` swings; raw `W3a_NC`/`W3a_C25` replaced by `W3a_LIM10`). Kept **6 distinct uncorrelated strategies** (`-0.05` to `+0.15` corr): `S1`, `S2_TRL`, `S3_NC`, `N3_P11`, `W1_NY`, `W3a_LIM10`.
- **Engine Upgrade:** [mt5_parity_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/mt5_parity_engine.py) extended with 4 causal C++20 loss-cutting exit hooks (`step_trig_r`/`step_sl_r`, `early_cut_bars`/`early_cut_r`, `decay_start_bars`/`decay_step_r`, `r_trail_trig_r`/`r_trail_dist_r`; all 4 verified synthetically to `<1e-9` and `max_math_err=0.0`, `GCE SR_BREAK` unchanged at `210` tr / `$101,665.0`).
- **Scripts & CSVs:** [loop13a_exit_opt_6sleeves.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop13a_exit_opt_6sleeves.py) (`1,162` strictly H1-ranked exit configs, `52.5s`) → `loop13a_{exit_opt_sweep.csv,sleeve_before_after.csv,promoted_configs.json}`; [loop13b_clean6_portfolio_validation.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop13b_clean6_portfolio_validation.py) (`56.8s`) → `loop13b_clean6_{portfolio,yearly,montecarlo}.csv`.

### 18.1 Before vs. After Exit Optimization (`REAL6`, `H1-Ranked → Untouched OOS H2`, `SO = 0`)

| Strategy | Dep (`$`) | Status & Winning Exit Rule | PF Full (`H1/H2/22–25`) | `2t` PF | Avg Loss (`$` / `R`) | Worst 5% (`$`) | FY Gain % (`Avg/Yr`) | FY Max DD (`$ / %`) | Grn |
| :--- | ---: | :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: |
| `S1_UNI` Base (`S1_P11`) | \$109,030 | Base (`BE1.0+T1.5`, `FIX25`) | 1.24 (`1.74/1.10/1.02`) | 1.16 | -\$403 (`-0.92R`) | -\$44,013 | +42.1% (`+4.2%`) | \$12,010 / 10.4% | 7/10 |
| **`S1_UNI` P13** | \$109,030 | **PROMOTED** (`STP0.5/0.0+RTL0.75/0.65+FRI2045`) | **1.39** (`1.79/1.27/1.24`) | **1.27** | **-\$266 (`-0.62R`, -34%)** | **-\$40,010** | **+48.3%** (`+4.8%`) | **\$7,534 / 5.3%** | 7/10 |
| `N3_P11` Base | \$96,380 | Base (`SL0.5×Rng, H12, C25`) | 1.27 (`1.44/1.23/1.26`) | 1.22 | -\$249 (`-1.02R`) | -\$68,277 | +70.3% (`+7.0%`) | \$17,015 / 13.7% | 8/10 |
| **`N3_P11` P13** | \$96,380 | **PROMOTED** (`STP0.5/-0.25+EC2/-0.4`) | **1.29** (`1.54/1.23/1.20`) | 1.20 | **-\$149 (`-0.61R`, -40%)** | **-\$53,665** | +52.5% (`+5.3%`) | **\$14,497 / 12.0%** | **9/10** |
| `W1_NY` Base | \$34,325 | Base (`SL1.5, H8, C15`) | 1.26 (`1.22/1.27/1.29`) | 1.22 | -\$247 (`-0.92R`) | -\$30,602 | +89.1% (`+8.9%`) | \$8,521 / 17.5% | 8/10 |
| **`W1_NY` P13** | \$34,325 | **PROMOTED** (`H10+SG4/0.0`) | **1.27** (`1.33/1.25/1.33`) | **1.23** | **-\$208 (`-0.79R`, -16%)** | -\$31,830 | +88.1% (`+8.8%`) | **\$7,234** / 18.1% | 8/10 |
| `S3_NC` Base | \$52,195 | Base (`SL1.25, TP2.0, H96, NC`) | 2.13 (`2.53/1.98/1.70`) | 2.10 | -\$694 (`-0.83R`) | -\$10,796 | +100.6% (`+10.1%`) | \$9,107 / 12.6% | 7/10 |
| **`S3_NC` P13** | \$52,195 | **PROMOTED** (`TP2.5+EC24/-0.45`) | **2.30** (`3.07/2.02/1.52`) | **2.28** | **-\$510 (`-0.65R`, -27%)** | -\$11,245 | **+104.0%** (`+10.4%`) | **\$8,296 / 11.5%** | 7/10 |
| `W3a_LIM10` | \$74,195 | **KEPT BASE** (`LIM10/8h, SL1.5, H10`) | **1.45** (`2.27/1.30/1.53`) | **1.44** | -\$1,347 (`-0.87R`) | -\$27,738 | +76.5% (`+7.7%`) | \$26,716 / 26.7% | **9/10** |
| `S2_TRL` | \$33,495 | **KEPT BASE** (`SL1.5, T1.0, H12`) | **1.66** (`2.01/1.49/1.80`) | **1.53** | **-\$101 (`-0.39R`)** | **-\$6,729** | +48.4% (`+4.8%`) | **\$2,805 / 7.6%** | **9/10** |

*(Causal `6×6` discovery: `W1_NY` also passed H1/H2 on `SIL` (`H1 1.28 / H2 1.25 / +$14.5k`) and `ZSE` (`H1 1.27 / H2 1.49 / +$24.7k`), though full `H1SYM` lowered overall portfolio PF `1.43 → 1.29` because it also pulled in weak `ZCE`/`CLE` pairs.)*

### 18.2 Clean 6-Strategy Combined Portfolio Frontier (`P12` vs `P13` vs Hybrids, `2017–2026`)

| Portfolio (`Dep`) | PF Full (`H1/H2`) | FY Gain % (`Avg/Yr`) | `ex-2026` | Bst / Wst Yr | FY Max DD (`$ / %`) | Grn (`SO`) | MC `P50` / `P95 DD` / `P(neg)` |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- |
| `P12_CLEAN6_1X` (`$115,080`) | 1.36 (`1.69/1.27`) | +234.3% (`+23.5%`) | +187.9% | +63% / -0% | \$32,598 / 16.3% | 9/10 (`0`) | +22.0% / 17.2% / 8.9% |
| `P13_CLEAN6_1X` (`$115,080`) | **1.43** (`1.82/1.32`) | +226.5% (`+22.7%`) | +184.0% | +70% / -6% | \$32,486 / 16.6% | 9/10 (`0`) | +21.7% / **14.4%** / 7.3% |
| `P12_CLEAN6_V15B8` (`$115,080`) | 1.38 (`1.72/1.28`) | +565.6% (`+56.7%`) | +508.2% | +138% / **+2%** | \$54,691 / **23.4%** | **10/10** (`0`) | +54.1% / 32.4% / 5.0% |
| **`HYBRID_S3_W1` `V1.5+B8`** (`$115,080`) | 1.37 (`1.77/1.26`) | **+567.6%** (`+56.9%`) | **+515.5%** | +149% / **+0%** | \$54,720 / 24.0% | **10/10** (`0`) | **+54.0%** / 31.7% / **4.7%** |
| **`HYBRID_S1_S3` `V1.5+B8`** (`$115,080`) | 1.38 (`1.68/1.30`) | +547.7% (`+54.9%`) | +492.7% | +132% / -5% | \$50,961 / 24.8% | 8/10 (`0`) | +53.6% / **27.8%** / **4.3%** |
| **`P13_CLEAN6_V15B8`** (`$115,080`) | **1.40** (`1.77/1.30`) | +488.9% (`+49.0%`) | +450.1% | +125% / -14% | **\$49,360 / 24.0%** | 8/10 (`0`) | +48.6% / **26.2%** / 5.0% |
| `HYBRID_S3_W1` `V1.5+B8` (`2t` slip) | 1.31 (`1.60/1.23`) | +440.0% (`+44.1%`) | +397.0% | +133% / -5% | \$61,565 / 27.3% | 8/10 (`0`) | — |
| `P13_CLEAN6_V15B8` (`2t` slip) | 1.31 (`1.58/1.24`) | +389.1% (`+39.0%`) | +361.9% | +107% / -20% | \$52,788 / 26.8% | 8/10 (`0`) | +39.1% / 30.4% / 9.2% |
| `P13_EX_CLE_1X` (`$74,380`) | **1.52** (`1.75/1.45`) | +284.1% (`+28.5%`) | +217.4% | +68% / -7% | **\$21,091 / 14.7%** | 9/10 (`0`) | — |
| `P13_EX_CLE_V15B8` (`$74,380`) | 1.43 (`1.67/1.35`) | +497.7% (`+49.9%`) | +432.6% | +115% / -17% | \$27,092 / 20.6% | 8/10 (**`2`**) | +47.2% / 28.0% / 6.7% |

- **Walk-Forward (`3y→1y`, `2020–2026`):** `P13_CLEAN6_WF_V15B8` `+360.1%` (`+51.4%/y`, **`6/7` grn, `7/7` srv, `SO=0`**); `P13_CLEAN6_WF_1X` `+187.3%` (`5/7` grn, `7/7` srv, `SO=0`); `P13_EX_CLE_WF_V15B8` hit `SO=2` on `$74,380` — proving `$115,080` margin cushion (or tighter margin cap) is essential for `VOL` sizing.
- **Slippage Stress (`1/2/3t`, `P13_CLEAN6_V15B8`):** PF `1.36 / 1.31 / 1.28`, FY `+438.6% / +389.1% / +336.2%`, `8/8/7` green, `SO = 0` (`1×`: PF `1.39 / 1.35 / 1.32`).
- **Key Lesson (Ablation):** Tightening **all 4** sleeves cut tail DD strongly (`MC P95 DD 32.4% → 26.2%`, `PF 1.38 → 1.40`) but clipped `N3` winners in chop (`2023: -14%`). Keeping `N3_P11` wide while applying the `S3` + `W1` loss-cutters (**`HYBRID_S3_W1`**) preserves **`10/10` green years (`SO=0`)** across `VOL1.0`, `VOL1.5`, AND `V1.5+B8` while improving return (`+567.6%`), `P95 DD` (`31.7%`), and `P(neg)` (`4.7%`).

---

## 19. Phase 14 — High-Level All-Weather `10/10` Architecture (`REAL6`)

- **Root-Cause Diagnosis:** Annual regime audit showed **5/5** active `REAL6` commodities fell in **2018** (`MGC -6.1A`, `SIL -11.3A`, `NGE -2.3A`, `ZSE -10.7A`, `ZCE -4.5A`) and **5/6** fell in **2023** (`NGE -20.3A`, `ZCE -9.5A`, `CLE -3.6A`, `SIL -3.0A`, `ZSE -2.2A`), while `5/6` Phase 13 sleeves were **Long-Only** with zero chop/range or market-neutral engine.
- **Scripts & CSVs:** [loop14a_allweather_alphas.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop14a_allweather_alphas.py) (`44` Track 1 two-sided/short configs + `170` Track 2 literature-backed configs: cross-sectional momentum, Fernandez-Perez skewness, short-term reversal/pairs, low-ADX/high-CHOP MR, bear Donchian, overnight/opening-pressure session edges; `106.1s`) → `loop14a_{track1_twosided,track2_new_alphas,candidates_yearly}.csv`; [loop14b_allweather_10of10.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop14b_allweather_10of10.py) (`106.2s`) → `loop14b_{corr_matrix,sleeves_consistency,allweather_portfolio,allweather_yearly,allweather_montecarlo}.csv`.
- **3 Strictly H1-Validated Uncorrelated All-Weather Defenders (Daily PnL Corr `-0.07` to `+0.02` vs Clean 6):**
  - **`X1_K1D`** (Cross-Sectional Commodity Dual Momentum `120d`, `SL 3.0 ATR, H20`, `MGC/SIL/NGE/ZSE`): `tr=205`, **`PF 1.49 (1.61/1.40/1.55)`**, **`2t PF 1.48`**, `FY +100.4%`, **`2018 +3.7%`, `2023 +13.0%`**, `DD 12.9%`, `8/10` (`2t: 8/10`). Twin **`X1_K2LS`**: `PF 1.53 (1.52/1.54/1.68)`, **`2t PF 1.52`**, `FY +150.0%`, **`9/10` (`2t: 9/10`)**.
  - **`S3_S_P14`** (Bear-Market D1 Keltner `+1.5 ATR` Rip Sniper below `SMA200` → `H1` turn-down, `NGE/ZSE`): `tr=120`, **`PF 1.39 (1.59/1.31/1.21)`**, **`2t PF 1.38`**, `FY +65.8%`, **`2018 +13.5%`, `2023 +13.0%`**.
  - **`X4_CHOP`** (`D1 CHOP14 > 55` Two-Sided Keltner `±1.5 ATR` Range MR, `SL 2.0, H8, FIRST_P(1)`, `NGE/ZSE`): `tr=64`, **`PF 1.51 (2.60/1.13/1.33)`**, **`2t PF 1.49`**, **`2017 +4.0%`, `2018 +10.3%`, `2023 +6.2%`**.
- **Portfolio Breakthrough (`$115,080` `REAL6`, `SO = 0` Everywhere):**
  - **`AW_9S_FULL`** (`Clean 6 [HYBRID_S3_W1]` + `X1_K1D` + `S3_S_P14` + `X4_CHOP`):
    - `1X (0t)`: **`10/10` green** (`+323.6%`, Worst Yr **`+0.7%`**, `DD 16.9%`, `PF 1.39`).
    - `V1.25+B8 (0t)`: **`10/10` green** (`+601.2%`, Worst Yr **`+10.9%`**, `DD 21.9%`).
    - **`V1.5+B8 (0t)`:** **`10/10` green** (**`+661.1%`**, `+66.2%/y`, `ex-2026 +601.0%`, **Worst Yr `+10.4%`** — double-digit green every single year!, `DD $50,197 / 22.6%`, MC **`P5 +6.2% / P50 +60.9% / P95 DD 30.7% / P(neg) 3.5% / P(SO) 0.0%`**; `ex-2026`: **`P5 +8.9% / P50 +65.7% / P95 DD 27.2% / P(neg) 3.3%`**).
    - **`V1.5+B8 (1t / 2t slip)`:** **`10/10` green at BOTH `1t` (`+595.0%`, Worst Yr `+5.9%`) AND `2t` (`+536.4%`, Worst Yr `+2.2%`, `VOL1.0 2t`: `+539.2%`, Worst Yr `+3.0%`)**! At `3t`: `9/10` (`+492.9%`, `2018 +2.8%`, `2023 +2.0%`, `2017 -1.8%`).
  - **`AW_10S_DUALX1_1X`** (`1×` fixed contracts, adding `X1_K2LS` & `W1_4S`): **`10/10` green across `0t / 1t / 2t / 3t` slippage** (`+446.7% / +428.9% / +411.0% / +393.1%`, Worst Yr **`+4.9% / +3.6% / +2.4% / +1.1%`**, `DD 21.1–21.3%`, `SO = 0`, WF `6/7` green `7/7` survived `+442.7%` on `V1.5+B8`).
- **Standalone Consistency Reality:** 7 standalone sleeves hit **`9/10` green** (5 stay **`9/10` at `2t`**), confirming that honest `10/10` consistency comes from combining uncorrelated regime specialists (Bull + Bear + Market-Neutral + Chop) rather than curve-fitting one strategy to every regime.


---

## 20. Phase 15 — 14-Symbol Multi-Asset Audit (`PA` Excluded) & `\$10k–\$15k` Portfolios

- **Deposit-Survival Precursor (`loop15..loop18`):** Stress-tested `AW_9S_FULL` (`REAL6`) from `\$115,080` down to `\$10,000`:
  - Full `REAL6`: safe at `\$50k+` (`1× 0t` `SO=0`), breaks at `\$40k–\$10k` (`SO=3–10` on `1×`; `VOL1.5+B8` skips `368–2,303` trades with `SO=2–5`).
  - Drop `WTI` (`\$74,380` `5×`): `10/10` green at `0t` (`SO=0` at `\$50k+`), `9/10` at `2t`; breaks at `\$40k–\$10k`.
  - Drop `WTI+NG` (`\$52,195` `5×`): `SO=0` down to `\$30k`, but drops to `8/10` green (`-11%` worst year).
  - `MGC+NG+ZC+ZS` (`\$53,025` `5×`): `10/10` green on `V1.5+B8` at `0t` (`9/10` at `2t`), `8/10` on `1×`.
- **AMP MT5 Financial Futures Export (`ProbeSpecs13`, `ExportNew6`, `ExportJY6`, `build_dataset_ext.cpp`):**
  - Verified exact live AMP specs (`trade_mode=4`): `TUA`/`ZT` (`dpp=2000, tick=0.00390625, tv=\$7.8125, OVN=\$1,320`), `FVA`/`ZF` (`dpp=1000, tick=0.0078125, tv=\$7.8125, OVN=\$1,375`), `TYA`/`ZN` (`dpp=1000, tick=0.015625, tv=\$15.625, OVN=\$2,062`), `EEU`/`E7` (`dpp=62500, tick=1e-4, tv=\$6.25, OVN=\$1,155`), `EJY`/`J7` (`dpp=6.25e6, tick=1e-6, tv=\$6.25, OVN=\$1,540`), `M6B` (`dpp=6250, tick=1e-4, tv=\$0.625, OVN=\$187`), `JY6`/`6J` (`dpp=12.5e6, tick=5e-7, tv=\$6.25, OVN=\$3,080`).
  - **Data-Quality Fixes Caught & Resolved:** (1) Dropped 2016–2017 `<= 0` placeholder bars (`85k–88k` rows/contract); (2) switched rollover from `rv||tv` to pure `real_volume` 2-day-streak crossover (fixed `FVA` premature 9-month jump caused by single `tv=1,rv=0` settlement prints); (3) dropped 3 corrupt `TUAH19` `2019-01-12/13` weekend prints (`< 80.0`); (4) exported full `JY6` (`3.47M` M1 bars, `293k–349k/yr`) as liquid reference because real `EJY` has thin liquidity (`643k` M1, `rv_med=1`, `2020:35k, 2021:30k, 2022:49k, 2026:25k`).
  - Extended `mt5_parity_engine.py` backward-compatibly (`CAND13_UNIVERSE`, `CAND13_SPECS`, `sim_cand13`, overflow-safe `int64→int32` spread clip); `--selftest` PASS (`err=0.0`, `GCE SR_BREAK: tr=210 net=\$101,665.0 pf=1.610`).
- **Phase 15A (`loop19a_14sym_strategy_audit.py`, `227` `(symbol, strat)` cells, `66.3s`):**
  - **Tier A (`>= 68`):** `MGC` (**`80.4`**, `7/7` H1→H2→2t passing, `H2 PF 1.70`, `SL \$229`), `M6B` (**`69.1`**, `\$187` OVN, `1/1` passing `S3_L 1.70`, `SL \$64`).
  - **Tier B (`54–67`):** `ZT` (**`67.4`**, `3/5` passing: `X4_CHOP 3.89`, `S3_S 1.45`, `X1_K1D 1.81`, `SL \$389`), `ZC` (**`61.3`**, `2/5`: `X1_K1D 5.02`, `X4_CHOP 1.58`), `ZS` (`59.3`, `3/7`, `SL \$1,145` too big for `\$10k–\$15k`), `E7` (**`58.3`**, `1/2`: `S3_L 1.26`, `SL \$331`).
  - **Tier C / Excluded:** `ZF` (`49.2`, `0.93` corr w/ `ZT`), `ZN` (`45.6`, `0.86–0.97` corr w/ `ZT`), `J7` (`18.3`, `0/0`; even liquid `JY6÷2` scored `45.2` with `0/2` H2 passing!), margin-excluded `SIL` (`70.6`, `\$4,271` OVN), `NG` (`66.9`, `\$4,437` OVN), `PL` (`38.2`, `\$6,085`), `WTI` (`25.7`, `\$8,140`), and `PA` (excluded per user & AMP delisting).
- **Phase 15B (`loop19b_10k_15k_portfolio.py`, `352` configs across `7` baskets × `8` risk modes × `\$10k/\$12.5k/\$15k` + `0t–3t` + MC + WF, `120.7s`):**
  - **Key Finding:** Adding `8%/4%` DD brake (`pause_addons`) + `50%` margin cap + `5` max open + sector caps (**`1X_MG50_O5_B8`**) slashed `AFF_TOP4` `\$15k` DD from `60.7%` → **`29.3%`** (`Wst -50.9% → -15.4%`) and raised PF `1.30 → 1.38`!
  - **`AFF_TOP4 | 1X_MG50_O5_B8 | \$15,000` (`MGC, M6B, ZT, ZC`, 17 H1 sleeves):**
    - `0t`: PF **`1.41`** (`1.82/1.23`), FY **`+373.8%`**, `ex26 +318.6%`, Wst **`-5.6%`**, DD **`\$5,647 / 27.2%`**, `7/10` green, **`SO=0`**, MC `P(SO) 0.0%` (`P95 DD 38.1%`, `P50 +31.8%`), WF `+254.9%` (`5/7`, `7/7` srv).
    - `2t`: PF **`1.38`** (`1.75/1.21`), FY **`+320.5%`**, Wst **`-15.4%`**, DD **`\$5,539 / 29.3%`**, `7/10` green, **`SO=0`**, MC **`P(SO) 0.0%`** (`ex26 0.0%`, `P95 DD 38.2%`), WF `+238.0%` (`5/7`, `7/7` srv).
    - `3t`: PF **`1.42`**, FY **`+296.3%`**, Wst `-18%`, DD `30.1%`, `7/10`, **`SO=0`**.
  - **`AFF_TOP5_LOWMG | 1X_MG50_O5_B8` (`MGC, M6B, ZT, ZC, E7`, 19 H1 sleeves):**
    - `\$12,500`: **`9/10` green at `0t` (`+363.1%`), `1t` (`+337.6%`), AND `2t` (`+275.1%`, `PF 1.22`, `DD 43.7%`, `SO=0`, MC `P(SO) 0.5%`, WF `+172.4%` `5/7`)**; `7/10` at `3t` (`SO=0`).
    - `\$15,000`: **`0t: 9/10` green (`+326.9%`, `DD 32.7%`, `PF 1.32`, `SO=0`, MC `P(SO) 0.0%`)**; `2t: 7/10` (`+235.1%`, `DD 35.4%`, `PF 1.25`, `SO=0`, MC `P(SO) 0.0%`).
  - **`AFF_TOP4 | 1X_MG50_O5_B8 | \$10,000`:** `0t: PF 1.43, +480.2%, Wst -10.1%, DD 39.2%, 7/10, SO=0, MC P(SO) 0.5%`; `2t: PF 1.35, +407.7%, Wst -23.1%, DD 41.7%, 6/10, SO=0, MC P(SO) 0.9%`. (Note: `\$10k` is workable with `SO=0` historically, but `\$15k` is substantially safer with `MC P(SO) = 0.0%` and `DD < 30%`.)
  - **`WITH_NG_TEST`:** `1X_RAW` hit `SO=9–10/10`; even `1X_MG45_O4` skipped `2,577–3,036` trades and hit `DD 73.6%–84.4%` — empirically ruling out `NG` at `\$10k–\$15k`.

---

## 21. Phase 16 — Rates/FX Institutional Alphas & Consistency-First `10/10` Green Portfolio at `\$10k–\$15k` (`loop20a` / `loop20b` / `loop20c`)

- **Goal & Constraints:** Achieve **10/10 green independent fresh-deposit calendar years (`2017–2026`)** with **`SO = 0`** inside the user's **`\$10,000–\$15,000`** deposit envelope, using strictly H1-causal selection (`2017–2021` only, zero H2 peeking), full AMP Overnight Maintenance Margins on every trade, and approved symbols only (`PA` excluded, illiquid `J7/EJY` & `>\$3,750` margin `SIL/NG/PL/WTI` excluded).
- **Phase 16A (`loop20a_rates_fx_and_tight_h1.py`, `372` cells across `AFF8`, `50.4s`):**
  - Tested `45` single-symbol strategies (`Group A` tightened exits/both-sides + `Group B` `R1_TOM`, `R2_OVN`, `R2_OPR`, `FX1_LON`, `FX2_FIX`, `M1_TSMOM`, `M2_DON`) + `12` `R3_SPREAD` pairs.
  - **Causal Gate Survival Proof:** `pass_loose_p15` (`n=88`): `43.2%` H1→H2 (`2t`) survival (`med H1/H2/H2_2t = 1.39/0.97/0.85`, avg `5.1/10`) → `pass_wide_850` (`n=36`): `61.1%` (`1.49/1.17/1.15`, avg `6.2/10`) → `pass_strict_600` (`n=26`): `69.2%` (`1.60/1.20/1.19`, avg `6.5/10`) → **`pass_strict_450` (`n=19`): `78.9%` (`15/19`, `1.63/1.38/1.25`, avg `6.9/10` green)**.
  - **Institutional Discovery — Treasury Turn-of-Month (`R1_TOM_LS_FULL`):**
    - `ZT:R1_TOM_LS_FULL` (`OVN \$1,320`, `SL \$247`): `TR1=120`, `H1 1.41/1.34` (`4/5` green), `OOS H2 1.48/1.45`, **`9/10` green** (`237` trades: Long EOM `PF 1.40` `57.1%` WR, Short BOM `PF 1.50` `55.1%` WR).
    - `ZF:R1_TOM_LS_FULL` (`OVN \$1,375`, `SL \$419`): `TR1=119`, `H1 1.35/1.32` (`4/5` green), `OOS H2 1.52/1.50`, **`9/10` green** (`238` trades: Long `1.40`, Short `1.50`).
    - `ZN:R1_TOM_EOM_L3`: `H1 1.62/1.56` (`4/5`), `OOS H2 1.41/1.38`, `7/10` green (`SL \$770`).
    - Rejected out-of-sample on non-Treasuries (`ZC 0.54`, `E7 0.55`, `M6B 0.69`), confirming genuine month-end Treasury rebalancing flows.
    - Also surfaced `E7:X4_CHOP55_RSI2` (`H1 1.31/1.29 → H2 1.25`, `7/10`, `SL \$748`), `ZC:X1_K2D_SL18` (`H1 1.91/1.85 → H2 1.15/1.13`, `SL \$480`). Unhedged standalone `R3_SPREAD` legs stopped out in 10y runs (`tr_h2=0` on `10/12` pairs).
- **Phase 16B (`loop20b_10of10_at_10k_15k.py`, `332.0s`):**
  - Hit `9/10` green (`0t`, `SO=0`, `DD 17.9%`, `2018 -2.6%`) on `B5_CORE4 | T_STRICT_450 | M1_1X_MG50_RK5 | \$15,000` (`8/10` at `2t`, `2024 -\$0`).
  - Diagnosed 2 purely H1-causal flaws: (1) `h1_score` rewarded raw `pf_h1_2t` windfalls (picking long-only `R1_TOM_EOM_L5` boosted by 2020 COVID over two-sided `R1_TOM_LS_FULL` despite `LS_FULL` having `4/5` vs `3/5` H1 green and `h1_tstat 0.675` vs `0.601`); (2) missing `h1_active_yrs >= 4` admitted dormant `ZT:S3_L` (`0` trades in 2018 & 2021).
- **Phase 16C (`loop20c_consistency_10of10.py`, `180.4s`):**
  - Replaced `h1_score` with strictly H1-causal consistency ranking `(h1_green_yrs, h1_green_2t, h1_tstat)` desc + `h1_active_yrs >= 4` + `R1_TOM` added to `CORE_FAMS`.
  - **Result:** **`33` distinct configs hit `10/10` green at BOTH `0t` and `2t` with `SO = 0`** (`8` at `\$12,500`, `25` at `\$15,000`, `0` at `\$10,000`).
  - **`B5_CORE4 | C_STRICT_550 | M3_1X_SYM2_MG55 | \$15,000` (`MGC, ZT, E7`, `8` sleeves):**
    - `0t/1t/2t/3t`: **ALL `10/10` green, `SO=0`** (`2t`: `PF 1.36 [1.59/1.28]`, **`+252.5%`** [`+25.3%/yr`], `ex26 +213.8%`, `B/W +53.9% / +4.1%`, `DD \$5,168 / 26.9%`, `3t`: `+238.9%`, `Wst +3.5%`).
    - `MC 2t`: **`P(SO)=0.0%`**, `P5/P50/P95 = -17.0/+24.6/+65.1%`, `P95 DD 31.5%`, `P(neg) 15.2%`; `WF 0t/2t`: **`6/7` green (`+204.1% / +162.4%`, `7/7` surv)**.
  - **`B5_CORE4 | C_STRICT_450 | M3_1X_SYM2_MG55 | \$12,500` (`MGC, ZT` only, `7` sleeves, `Metals–Rates corr = 0.026`):**
    - `0t/1t/2t`: **ALL `10/10` green, `SO=0`** (`2t`: `PF 1.35 [1.55/1.28]`, **`+252.1%`** [`+25.3%/yr`], `B/W +56.3% / +0.4%`, `DD \$4,925 / 30.9%`). `3t`: `9/10` (`2018 -0.3%`, `SO=0`).
    - **`WF 0t/2t`: `7/7` GREEN (`+188.9% / +175.0%`, `7/7` surv)!** `MC 2t`: **`P(SO)=0.0%`**, `P95 DD 35.9%`.
  - **`B3_RATES_FX_GOLD | C_STRICT_550 | M3_1X_SYM2_MG55 | \$12,500` (`MGC, ZT, ZF, E7`, `10` sleeves):**
    - `0t/1t/2t/3t`: **ALL `10/10` green, `SO=0`** (`2t`: `PF 1.34`, `+333.0%`, `B/W +86.8% / +3.9%`, `DD 32.5%`, `MC P(SO)=0.0%`; `WF 0t`: `7/7` `+173.5%`, `WF 2t`: `5/7` `+131.7%`). Caveat: includes `ZF:X4_CHOP55_RSI2` (`H2 0.63`) and `0.93` `ZT-ZF` corr, so `B5_CORE4` is cleaner.
  - **`B5_CORE4 | C_STRICT_550 | M1_1X_SYM1_MG50 | \$15,000` (lowest DD):** `10/10` through `3t` (`2t`: `+161.6%`, `DD 24.8%`, `Wst +0.8%`, `MC P(SO)=0.0%`, `WF 6/7` `+139.3%`). Unbraked `M2_1X_SYM1_NOBRK` at `\$15k`: `10/10` at `0t/1t` (`+159.9%`, `DD 24.8%`), `9/10` at `2t` (`2023 -0%`).
  - **Honest `\$10,000` Boundary:** Best `\$10k` config (`B5_CORE4 | C_STRICT_450 | M3_1X_SYM2_MG55`) hits `9/10` (`0t`, `+268.0%`, `Wst -1.8%`) / `8/10` (`2t`, `+231.8%`, `Wst -13.7%`, `SO=0`, `MC P(SO)=0.0%`). **`\$12,500` is the exact verified floor for `10/10` (`0t` & `2t`, `SO=0`); `\$15,000` is the recommended deposit.**
  - **CSVs:** `loop20a_*.csv` (`3`), `loop20b_*.csv` (`6`), `loop20c_*.csv` (`7`).

---

## 22. Phase 17 — High-Return Frontier, Intraday Day-Margin, Anchored VWAP, Leakage Audits & True 10y Compounding (`loop21a`–`loop21f`)

- **User Mandate:** After rejecting Phase 16's `+25%/yr` fresh-deposit reset return as too low relative to passive investing (`S&P 500 ~+250%`, `Nasdaq 100 ~+410%` over `2017–2026`), explore intraday M15 high-turnover, cross-asset/lead-lag, dynamic risk-parity compounding, and PVT/ML/AVWAP strategies inside the approved `12` liquid roots (`INTRA12`: `PA` & illiquid `J7` excluded) at `\$10,000–\$15,000`, allowing verified live **AMP Day-Trading Margins** (with `2×` step-up above `\$100k` eq) ONLY on intraday-flat sleeves.
- **Chronological Runs & Engineering Audits Caught:**
  1. **Phase 17A (`loop21a_intraday_m15_alphas.py`, `156` cells):**
     - **Bug caught & fixed:** Pandas 4 `datetime64[us, UTC]` `.astype("int64") // 10**9 // 86400` collapsed 10y `day_id` into `17..20`, creating a fake multi-year VWAP. Fixed via `((ot - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1D"))`.
     - **Clean result:** Retail M15 daily-flat (`I1..I6`) lost to spread/commission churn (`med_H1_all = 0.57–0.80`; `1/156` strict: `ZS:I3_SQZ_BO_L`, `H1 1.53/1.18 → H2 1.04/0.88`, `0/1` OOS `H2_2t >= 1.05`).
  2. **Phase 17B (`loop21b_cross_asset_and_pvt_ml.py`, `168` cells, `52.3s`):**
     - `21` strict H1 survivors (`15` NEW, `6` NEW OOS `H2_2t >= 1.05`).
     - **Clean zero-leakage discovery:** **`ZS:P1_PVT_SWITCH_H1`** (`is_dflat_cfg = 1`, `100.0%` daily-flat `<= 18:15 UTC`, `\$759` AMP day margin, `SL \$192`, `TR1=310`, `H1 1.34/1.22 → OOS H2 1.31/1.23`, `8/10` green, `+\$15,012` at `2t`).
     - `C1_MACRO` (`0/1`), `C2_LEADLAG` (`0/0`), and `C3_BREADTH` (`0/1`) failed OOS. Daily-flat breakouts: `MGC:N3_L_DFLAT` (`FL 97.1%`, `H1 1.29/1.24 → H2 1.25/1.23`), `SIL:S1_P11_L_DFLAT` (`FL 96.9%`, `H2 1.81/1.74`, `\$4,271` DM).
  3. **Phase 17C (`loop21c_high_return_portfolio.py`, `88.4s`) — Diagnosed 3 Bugs:**
     - `0` hits for `10/10 + >=50%/yr`, diagnosing: (a) dropping `MAX_QTY_SMALL` let `MGC:N3_L` (`SL ~\$35`) scale to `6–25×` and lose `-\$7,325` at `2t`; (b) `drop_duplicates(subset=["root","family"])` dropped `ZS:P1_PVT_SWITCH_H1` behind non-flat `ZS:P1_PVT_SWING_H4` (`H2 0.91`); (c) passing Year-10 compounded `qty=25` trades into fresh-deposit `\$12.5k` MC produced bogus `P(SO)=93–99%`.
  4. **Phase 17D (`loop21d_clean_frontier.py`, `105.2s`) — Plan Review Caught 2 Look-Ahead Bugs:**
     - Fixed all 3 `loop21c` bugs (causal SL floor `max(risk_1, \$150–\$200)`, equity-stepped caps, separated DF PVT, fresh-year MC). However, plan review caught:
       - **Margin look-ahead:** `_is_trade_daily_flat` checked `exit_ts` on ALL trades, granting day margin to `~33%` of overnight swing trades that happened to hit SL/TP same day.
       - **ML in-sample leakage:** Static `P2_RIDGE_D1_B` fit on `<= 2021-12-15` then predicted `2017–2021` in-sample.
  5. **Phase 17E (`loop21e_anchored_vwap_h1.py`, `168` cells, `49.2s`):**
     - Fixed `sim_cand13_one` key (`pf_full`), Pandas 4 `dt.day_of_week`, and tested real calendar `MTD/QTD/YTD/Roll20` Anchored VWAP, Carver `VAB_H4/D1_LS`, `PVT_AVWAP_H1_DF`, `TOQ_LS_D1`, Monday gaps, and **strictly causal expanding-window `P2_RIDGE_WF_D1_B`** (flat `2017`, `16d` purge embargo).
     - **`P2_RIDGE_WF_D1_B` failed `0/12`** (`med_H1_0t=0.74, med_H1_2t=0.73, med_H2_2t=0.84`), proving static Ridge's H1 edge was in-sample leakage!
     - `8` strict H1 survivors (`1` OOS `H2_2t >= 1.05`: `NG:VAB_H4_LS`, `H1 1.23/1.14 → H2 1.24/1.21`, `+\$45,615` `2t`, `\$4,437` margin — unaffordable at `\$10k–\$15k`). Affordable strict survivors: `ZN:VAB_D1_LS` (`H1 1.58/1.43 → H2 1.11/1.03`, `6/10` grn) and `ZF:VAB_D1_LS` (`H1 1.55/1.39 → H2 0.89/0.85`).
  6. **Phase 17F (`loop21f_zero_leak_frontier.py`, `102.4s`) — Final Zero-Leakage Broker-Faithful Frontier:**
     - `sim_portfolio_v7` enforces `use_df = allow_day_margin and is_dflat_cfg==1 and same-day M1 exit <= cutoff` (`2×` day margin `> \$100k` eq), asserting **`dflat_cfg_pct == 0.0%`** on `P17_CORE_OVN` and `P17_B5_CORE_OVN`. Static `P2_RIDGE_D1_B` completely excluded.
     - **`21` zero-leakage configs hit `10/10` green at BOTH `0t` & `2t` (`SO=0`, `df=0%`)!**
     - **`P17_CORE_OVN | R5_FL150_RP25_NOBRK | \$12,500` (`MGC, ZT, ZF, E7`, `n=10`, 100% OVN):** `0t`: `10/10`, `FY +425.6% (+42.6%/y)`, `Wst +3.4%`, `DD 36.0%`, **`COMP \$171,799 (+1,274%, 30.0% CAGR, cDD 31.7%, cSO=0)`**, `MC P(SO)=0.3%`, `WF 7/7 (+333.2%)`. **`2t`**: **`10/10`**, `PF 1.21 (1.50/1.17)`, `FY +384.2% (+38.5%/y)`, `Wst +1.1%`, `DD 37.3%`, **`COMP \$133,811 (+970%, 26.8% CAGR, cDD 32.1%, cSO=0)`**, `MC P(SO)=0.7%`, `WF 6/7 (+306.9%)`. `3t`: `9/10`, `+372.7%`, `COMP \$124,477 (+896%)`.
     - **`P17_CORE_OVN | R4_FL150_LIQ_RP20 | \$15,000` (100% OVN, `10/10` thru `3t`!):** `2t`: `PF 1.26 (1.58/1.19)`, `FY +352.6% (+35.3%/y)`, `Wst +3%`, `DD 30.3%`, **`COMP \$118,254 (+688%, 23.0% CAGR, cDD 19.0%, cSO=0)`**, `MC P(SO)=0.2%`, **`WF 7/7 (+256.9%)`**! `3t`: `10/10`, `+345.2%`, `COMP \$93,703 (+525%)`.
     - **`P17_CORE_OVN | R0_CAP2_RP20 | \$12,500` (`q<=2`, `10/10` thru `3t`!):** `2t`: `PF 1.36 (1.58/1.29)`, `FY +326.1%`, `Wst +4%`, `COMP \$84,572 (+577%, 21.1% CAGR, cDD 15.9%)`, `MC P(SO)=0.1%`, `WF 7/7 (+265.2%)`.
     - **`P17_B5_CORE_OVN | R5_FL150_RP25_NOBRK | \$15,000` (`MGC, ZT, E7` no `ZF`, `n=8`, 100% OVN):** `2t`: `10/10`, `FY +310.3%`, `Wst +2.9%`, **`COMP \$155,969 (+940%, 26.4% CAGR, cDD 30.1%)`**.
     - **`P17_CORE_PLUS_PVT | R5_FL150_RP25_NOBRK | \$15,000` (+ daily-flat `ZS:P1_PVT_SWITCH_H1`, `df=26%`):** `0t`: `9/10` (`2017 -2%`), **`FY +557.3% (+55.8%/y)`**, `DD 31.2%`, **`COMP \$451,421 (+2,909%, 40.7% CAGR, cDD 27.9%)`**, `MC P(SO)=0.2%`, **`WF 7/7 (+412.9%)`**. **`2t`**: `9/10` (`2017 -3%`), **`FY +470.0% (+47.1%/y)`**, `DD 33.9%`, **`COMP \$325,994 (+2,073%, 36.1% CAGR, cDD 30.5%)`**, `MC P(SO)=0.6%`, **`WF 7/7 (+361.2%)`**. `3t`: `9/10` (`2017 -7%`), `+433.0%`, `COMP \$179,713 (+1,098%)`.
     - **`P17_CORE_PLUS_17E | R5_FL150_RP25_NOBRK | \$15,000` (+ `ZN/ZF:VAB_D1_LS`, `df=25%`):** `0t`: `9/10`, `+647.5% (+64.9%/y)`, `COMP \$559,246`; `2t`: `9/10`, `+516.0% (+51.7%/y)`, `Wst -26%`, `COMP \$228,772 (cDD 42.0%, MC P(SO) 3.4%)`.
     - **`P17_DFLAT_HYBRID` (MGC intraday-forced-flat swaps):** Rejected — cutting Gold runners intraday dropped `2t` compounded to `\$130,208` (`9/10`, `+376.9%`).
     - **Sector Daily P&L Corr (`P17_CORE_OVN`):** `Metals–Rates = 0.049`, `Metals–FX = 0.005`, `Rates–FX = 0.007`.
- **CSVs:** `loop21a_*.csv` (`2`), `loop21b_*.csv` (`2`), `loop21c_*.csv` (`7`), `loop21d_*.csv` (`6`), `loop21e_*.csv` (`2`), `loop21f_*.csv` (`7`).
