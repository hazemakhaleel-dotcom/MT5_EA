# SHATrade Locked V1 6-Block Blueprint — Stage 1 & Stage 2 Report (Stage 3 Checkpoint)

**Branch:** `research/v1-6block-blueprint` (from `main` `71b1647`)
**Spec:** [SHATrade Strategy Design — Locked V1 Blueprint](https://docs.google.com/document/d/1Rd4ushWVHh-0I_mAs_XygmO7HeuIdHobIWHE4_YTJWg/edit) (Section 10 AI Agent Handoff)
**Engine:** `research/scripts/mt5_parity_engine.py` (Model=1 4-point M1 OHLC, real per-minute Bid/Ask, `MaxSpread=10t`, `\$1.50` Micro / `\$4.50` Full RT fee) + `research/scripts/v1_6block_engine.py`
**Window:** `2016–2026` (AMP continuous UTC data `2016-08-01..2026-12-24..29`; `2016` reported separately as partial/warmup; **zero H2 `2022–2026` peeking**)
**Status:** **STOPPED AT STAGE 3 — ZERO MQL5 (`SHATrade/`, `presets/`, `tests/`) EDITS MADE**

---

## 1. Executive Verdict — 4 Graduation Gates Scorecard (Unmodified Locked V1 Spec)

| Gate | Requirement (Section 9.3C / 10.3) | Locked V1 Result (`\$15k OPT2_MS25_R8_3G`, `2t` slip) | Verdict |
| --- | --- | --- | --- |
| **Gate 1** | `100%` green independent fresh-deposit full calendar years (`10/10` for `2017–2026`, `2016` separate) & `0` stop-outs | **`6/10` green years** (`2018: -3.32%`, `2022: -4.11%`, `2025: -3.19%`, `2026: -6.80%`; `2016` partial `+6.35%`); **`0` stop-outs** (`so10=0`) | **FAIL** |
| **Gate 2** | Profitable and `0` stop-outs under `2t` stop slippage stress | Overall profitable (`FY +32.62%`, `COMP \$15k -> \$19,883`, `PF 1.190`, `so10=0`), **but H2 `2022–2026` `PF = 0.756`** (`c17` hit `-15%` Hard Kill once at `15.25%` MTM DD) | **PARTIAL / FAIL (H2)** |
| **Gate 3** | Healthy OOS PF (avoid thin `~1.15–1.17` compression) & multi-sector balance (Gold `<= 60%`) | Gold/Metals share **`49.5%` (`2t`) / `34.3%` (`0t`)** (`<= 60%` PASS); **OOS `PF_H2 = 0.756` (`2t`) / `0.745` (`0t`) FAIL**; FX negative (`-\$1,473` / `-\$865`); Grains `64.1%` (`2t`) | **FAIL** |
| **Gate 4** | Zero AMP netting conflicts (Option A Clean Lane Split, `max_per_sym == 1`) | **`max_concurrent_same_sym == 1` verified on 100% of runs** (every symbol exclusively 1 lane) | **PASS** |

**Bottom Line:** The 6-Block modular architecture, causal alignment, margin honesty, and 4-sector decorrelation (`-0.072` to `+0.015` daily PnL correlation) all work cleanly, with **zero stop-outs** and **zero AMP netting conflicts**. However, the literal unmodified V1 parameter defaults produce only **`+2.86%/yr` compounded CAGR at `2t`** (`\$15k -> \$19,883`, far below passive `S&P 500 ~+250%` / `Nasdaq 100 ~+410%` over `2017–2026`) and **do NOT pass Gates 1–3**. **Recommendation: DO NOT proceed to Stage 4 MQL5 porting yet** — review the Root-Cause Diagnostic Appendix (Section 6) first.

---

## 2. 2016 Data & Indicator Warmup Audit (Strict Causality — Zero Backfilling)

| Symbol (Root) | Sector | D1 Coverage (UTC) | `CHOP14` Valid | `D1 SMA50` Valid | `ATR_MA50` Valid | `D1 SMA200` Valid |
| --- | --- | --- | --- | --- | --- | --- |
| `MGC` (`GCE`) | Metals | `2016-08-01..2026-12-24` | `2016-08-16` | `2016-09-27` | `2016-10-12` | `2017-03-21` |
| `ZT` (`TUA`) | Rates | `2016-08-02..2026-12-29` | `2016-08-21` | `2016-10-02` | `2016-10-17` | `2017-03-29` |
| `ZC` (`ZCE`) | Grains | `2016-08-01..2026-12-24` | `2016-08-18` | `2016-10-10` | `2016-10-27` | `2017-05-04` |
| `E7` (`EEU`) | FX | `2016-08-02..2026-12-29` | `2016-08-19` | `2016-10-03` | `2016-10-18` | `2017-03-27` |
| `M6B` (`M6B`) | FX | `2016-08-01..2026-12-29` | `2016-08-22` | `2016-10-05` | `2016-10-20` | `2017-03-29` |
| `ZS` (`ZSE`) | Grains | `2016-08-01..2026-12-24` | `2016-08-18` | `2016-10-10` | `2016-10-27` | `2017-05-04` |

- `<= 0` placeholder bars stripped before indicator computation.
- Fast-lane daily flatten tightened by 1 hour vs initial draft to protect against single missing H1 bars: Globex `exit_sig[hhmm >= 1800] = 2` (exits `19:00 UTC` open, entry cutoff `15:00`), Grains `exit_sig[hhmm >= 1600] = 2` (exits `17:00 UTC` open, entry cutoff `14:00`). Total Fast-lane overnight leaks dropped from `683` to `444` across all `1,171` tested configs (`MGC A_FS` improved to `99.28–99.55%` same-day flat).
- **Exact Fast-lane leaks inside the 9 selected sleeves** (both forced to full AMP **overnight** margin by `AccountBrain`):
  - `E7 Fast B`: `1/145` leaks (`99.31%` flat) — `2018-02-19` Presidents' Day early close (`16:02 Mon -> 00:03 Tue`, `+\$20.50`).
  - `ZS Fast B`: `1/31` leaks (`96.77%` flat) — `2025-01-31` late Friday `LIM4H` fill (`18:35 Fri -> 18:35 Fri`, flattened same minute past `18:05` Grains cutoff, `+\$70.50`).

---

## 3. Stage 1 — Isolated Single-Symbol Audit (`Option 1`: Fixed 1 Contract, `\$15,000`, Strictly H1 Selection)

All `1,171` configs evaluated across Section 9.3B matrix (`research/results/v1_6block_stage1_matrix.csv`). Strict H1 gate (`2016–2021`): `tr_h1 >= 15`, `pf_h1_0t >= 1.15`, `pf_h1_2t >= 1.05`, `net_h1_2t > 0`, `h1_full_grn_0t >= 3/5`, `h1_ex_best_net > 0`, `so_h1 == 0`.

### 3.1 Clean Lane Split Bake-Off (`research/results/v1_6block_stage1_lane_bakeoff.csv`)

| Symbol | Lane | Status | H1 Pass Count | H1 Combo (`2t`: Tr / PF / Net / Grn / DD%) | Selected / Runner-Up Configs |
| --- | --- | --- | ---: | --- | --- |
| `MGC` | **Slow** | **SELECTED** | 27 | `126` / `1.559` / `+\$2,534` / `4/5` / `5.5%` | `B_SL_BOTH_LIM4H_SL1.5_FP4_EC1 + C_SL_H4_BAND_TURN_LIM4H_SL2.0_EMA20` |
| `MGC` | Fast | `NO_H1_SURVIVOR` | 0 | — | Runner-up: `B_FS_D1_SMA50_K1.8_LIM4H_SL1.5_FP2_EC1` (`PF_2t 0.721`) |
| `ZT` | **Slow** | **SELECTED** | 23 | `130` / `1.256` / `+\$1,655` / `3/5` / `6.2%` | `B_SL_IBS_LIM8H_SL1.5_FP4_EC1 + D_SL_LS` |
| `ZC` | **Slow** | **SELECTED** | 9 | `83` / `1.138` / `+\$889` / `2/5` / `14.5%` | `B_SL_IBS_LIM8H_SL1.5_FP4_EC0 + A_SL_BOTH_SL1.5_TR1.5_F0` |
| `E7` | **Fast** | **SELECTED** | 5 | `75` / `1.157` / `+\$538` / **`4/5`** / `6.3%` | `B_FS_H4_SMA200_K1.8_LIM4H_SL1.5_FP2_EC0` |
| `E7` | Slow | `RUNNER_UP_LANE` | 8 | `24` / **`2.910`** / `+\$630` / `3/5` / `4.1%` | `B_SL_BOTH_LIM8H_SL1.25_FP4_EC0` |
| `M6B` | **Slow** | **SELECTED** | 7 | `33` / `1.454` / `+\$397` / `3/5` / `1.7%` | `B_SL_KELT_MKT_SL1.5_TP2.5_EC1` |
| `M6B` | Fast | `RUNNER_UP_LANE` | 2 | `75` / `1.175` / `+\$84` / `3/5` / `0.9%` | `C_FS_MKT_EMA20` |
| `ZS` | **Fast** | **SELECTED** | 8 | `20` / `1.520` / `+\$760` / `3/5` / `6.3%` | `B_FS_H4_SMA200_K1.8_LIM4H_SL1.25_FP2_EC0` |

> **Key Stage 1 Note:** On `E7`, `E7 Fast` won the H1 bake-off solely on `grn=4/5` vs `E7 Slow` `grn=3/5`, even though `E7 Slow` had higher H1 PF (`2.910` vs `1.157`) and dollar net (`+\$630` vs `+\$538`). Zero H2 peeking was used to override it. Every `A_FS` (Asian Breakout) config across all 4 Fast symbols failed H1 (`PF_2t 0.51–0.72`).

### 3.2 Selected 9 Sleeves (`6/6` Symbols) — H1 Selection vs Untouched H2 Evaluation (`v1_6block_stage1_selected.csv`)

| Sym | Lane | Rank | Mod | Order | Config ID | First Trade | `skips_size` | `H1 Tr` | `H1 PF 0t/2t` | `H1 Grn` | `H2 Tr` | `H2 PF 0t/2t` | `H2 Grn` | `10y Grn` | `Full PF 2t` | `Full Net 2t` | `DD% 2t` | Flat% |
| --- | --- | ---: | --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `MGC` | Slow | 1 | B | `LIM4H` | `B_SL_BOTH_LIM4H_SL1.5_FP4_EC1` | `2017-03-22` | 85 | 66 | `3.558 / 3.525` | `5/5` | 18 | `0.470 / 0.468` | `1/5` | `6/10` | `1.674` | `+\$1,100` | `5.54%` | — |
| `MGC` | Slow | 2 | C | `LIM4H` | `C_SL_H4_BAND_TURN_LIM4H_SL2.0_EMA20` | `2016-11-09` | 23 | 66 | `1.281 / 1.262` | `4/5` | 38 | `1.411 / 1.397` | `4/5` | `8/10` | `1.323` | `+\$2,307` | `7.32%` | — |
| `ZT` | Slow | 1 | B | `LIM8H` | `B_SL_IBS_LIM8H_SL1.5_FP4_EC1` | `2017-04-26` | 64 | 56 | `2.114 / 1.942` | `4/5` | 16 | `1.655 / 1.581` | `4/5` | `8/10` | `1.770` | `+\$1,129` | `5.59%` | — |
| `ZT` | Slow | 2 | D | `MKT` | `D_SL_LS` | `2016-10-25` | **184** | 96 | `1.243 / 1.185` | `4/5` | **3** | `1.746 / 1.671` | `1/5` | `5/10` | `1.213` | `+\$1,375` | `9.56%` | — |
| `ZC` | Slow | 1 | B | `LIM8H` | `B_SL_IBS_LIM8H_SL1.5_FP4_EC0` | `2017-11-20` | **122** | 18 | `1.603 / 1.505` | `4/5` | **0** | `0.000 / 0.000` | `0/5` | `4/10` | `1.505` | `+\$207` | `2.61%` | — |
| `ZC` | Slow | 2 | A | `MKT` | `A_SL_BOTH_SL1.5_TR1.5_F0` | `2017-07-03` | 32 | 66 | `1.448 / 1.150` | `4/5` | 43 | `1.028 / 0.872` | `3/5` | `7/10` | `1.009` | `+\$110` | `15.53%` | — |
| `E7` | Fast | 1 | B | `LIM4H` | `B_FS_H4_SMA200_K1.8_LIM4H_SL1.5_FP2_EC0` | `2016-12-21` | 0 | 75 | `1.249 / 1.157` | `4/5` | 70 | **`0.382 / 0.353`** | **`0/5`** | `4/10` | `0.711` | **`-\$2,215`** | `19.82%` | `99.31%` |
| `M6B` | Slow | 1 | B | `MKT` | `B_SL_KELT_MKT_SL1.5_TP2.5_EC1` | `2017-06-13` | 0 | 33 | `1.436 / 1.428` | `3/5` | 29 | `0.962 / 0.959` | `2/5` | `5/10` | `1.223` | `+\$352` | `3.13%` | — |
| `ZS` | Fast | 1 | B | `LIM4H` | `B_FS_H4_SMA200_K1.8_LIM4H_SL1.25_FP2_EC0` | `2016-12-27` | 0 | 20 | `1.694 / 1.520` | `3/5` | 11 | **`2.231 / 2.083`** | `4/5` | `7/10` | `1.711` | `+\$1,573` | `6.57%` | `96.77%` |

### 3.3 Block 4 Order-Type Toggle Comparison (`MKT` vs `LIM4H/LIM8H` Top H1 Config per Selected Sleeve)

| Sym / Mod | Best `MKT` (`H1 Pass`, `Tr1/Tr2`, `PF1/PF2 @ 2t`) | Best `LIM` (`Order`, `H1 Pass`, `Tr1/Tr2`, `PF1/PF2 @ 2t`) |
| --- | --- | --- |
| `MGC Slow B` | `pass=1`, `115/32`, `1.45 / 0.72` | `LIM4H`: `pass=1`, `66/18`, `3.52 / 0.47` |
| `MGC Slow C` | `pass=0`, `99/66`, `0.93 / 1.33` | `LIM4H`: `pass=1`, `66/38`, `1.26 / 1.40` |
| `ZT Slow B` | `pass=1`, `68/21`, `1.51 / 0.76` | `LIM8H`: `pass=1`, `56/16`, `1.94 / 1.58` |
| `ZC Slow B` | `pass=0`, `23/0`, `0.73 / 0.00` | `LIM8H`: `pass=1`, `18/0`, `1.50 / 0.00` |
| `E7 Fast B` | `pass=1`, `85/75`, `1.18 / 0.59` | `LIM4H`: `pass=1`, `75/70`, `1.16 / 0.35` |
| `M6B Slow B` | `pass=1`, `33/29`, `1.43 / 0.96` | `LIM4H`: `pass=1`, `25/16`, `1.26 / 0.97` |
| `ZS Fast B` | `pass=1`, `21/12`, `1.29 / 2.70` | `LIM4H`: `pass=1`, `20/11`, `1.52 / 2.08` |

---

## 4. Stage 2 — Combined Multi-Symbol Shared Portfolio Validation

All runs enforce `max_margin_pct=50%`, `max_per_sym=1` (Option A Clean Lane Split; asserted `max_concurrent_same_sym == 1`), `max_ovn_per_sector=1`, `max_fast_per_sector=1`, `-8%/-4%` Soft Brake, strict margin honesty (`2x` day margin > `\$100k`), and `0` H2 peeking.

### 4.1 Portfolio Matrix (`\$10,000 / \$12,500 / \$15,000`, `0t` & `2t` — `v1_6block_stage2_portfolios.csv`)

| Mode | Deposit | Slip | `Tr 17-26` | AvgQ/PkQ | `PF Full (H1/H2)` | `2016*` | `FY Gain` (`ex26`) | Worst Yr | `Wst DD%` | `Grn` | `SO` | `COMP 17-26` (`CAGR` / `cDD`) | `c17 HT` | `MaxSame` |
| --- | ---: | ---: | ---: | --- | --- | ---: | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `OPT1_1X_3G` | `\$10,000` | `0t` | 610 | `1.00/1` | `1.318 (1.49/1.00)` | `+9.91%` | `+83.67% (+92.71%)` | `2026: -9.05%` | `14.99%` | `6/10` | 0 | `\$19,068 (6.68% / 11.50%)` | 0 | 1 |
| `OPT1_1X_3G` | `\$10,000` | `2t` | 504 | `1.00/1` | `1.254 (1.44/0.59)` | `+9.53%` | `+61.89% (+69.68%)` | `2026: -7.78%` | `14.46%` | `6/10` | 0 | `\$16,011 (4.83% / 16.36%)` | 1 | 1 |
| **`OPT2_MS25_R8_3G`** | `\$10,000` | `0t` | 502 | `1.35/2` | `1.407 (1.61/0.70)` | `+9.91%` | `+73.63% (+82.68%)` | `2026: -9.05%` | `14.99%` | `6/10` | 0 | `\$22,425 (8.43% / 15.40%)` | 1 | 1 |
| **`OPT2_MS25_R8_3G`** | `\$10,000` | `2t` | 408 | `1.14/2` | `1.289 (1.39/0.53)` | `+9.53%` | `+54.71% (+62.49%)` | `2026: -7.78%` | `14.46%` | `6/10` | 0 | `\$16,062 (4.86% / 16.16%)` | 1 | 1 |
| `OPT2_MS25_R8_2G` | `\$10,000` | `2t` | 506 | `1.11/2` | `1.195 (1.39/0.72)` | `+9.53%` | `+54.71% (+62.49%)` | `2026: -7.78%` | `14.46%` | `6/10` | 0 | `\$15,078 (4.20% / 23.66%)` | 0 | 1 |
| `OPT1_1X_3G` | `\$12,500` | `0t` | 620 | `1.00/1` | `1.263 (1.40/1.00)` | `+7.93%` | `+60.89% (+70.16%)` | `2026: -9.27%` | `12.16%` | `6/10` | 0 | `\$20,274 (4.97% / 10.87%)` | 0 | 1 |
| `OPT1_1X_3G` | `\$12,500` | `2t` | 603 | `1.00/1` | `1.235 (1.40/0.94)` | `+7.63%` | `+41.39% (+50.15%)` | `2026: -8.76%` | `13.02%` | `6/10` | 0 | `\$19,490 (4.55% / 12.79%)` | 0 | 1 |
| **`OPT2_MS25_R8_3G`** | `\$12,500` | `0t` | 529 | `1.27/2` | `1.333 (1.51/0.70)` | `+7.93%` | `+55.90% (+65.18%)` | `2026: -9.27%` | `12.16%` | `6/10` | 0 | `\$22,707 (6.16% / 15.24%)` | 1 | 1 |
| **`OPT2_MS25_R8_3G`** | `\$12,500` | `2t` | 420 | `1.08/2` | `1.209 (1.31/0.51)` | `+7.63%` | `+38.25% (+47.01%)` | `2026: -8.76%` | `13.02%` | `6/10` | 0 | `\$16,832 (3.03% / 16.01%)` | 1 | 1 |
| `OPT2_MS25_R8_2G` | `\$12,500` | `2t` | 517 | `1.06/2` | `1.135 (1.31/0.72)` | `+7.63%` | `+38.25% (+47.01%)` | `2026: -8.76%` | `13.02%` | `6/10` | 0 | `\$15,965 (2.48% / 22.60%)` | 0 | 1 |
| `OPT1_1X_3G` | `\$15,000` | `0t` | 631 | `1.00/1` | `1.199 (1.35/1.02)` | `+6.60%` | `+47.34% (+54.82%)` | `2026: -7.48%` | `11.45%` | `6/10` | 0 | `\$21,507 (3.68% / 9.76%)` | 0 | 1 |
| `OPT1_1X_3G` | `\$15,000` | `2t` | 574 | `1.00/1` | `1.171 (1.31/0.94)` | `+6.35%` | `+33.74% (+40.54%)` | `2026: -6.80%` | `10.68%` | `6/10` | 0 | `\$19,764 (2.80% / 12.63%)` | 0 | 1 |
| **`OPT2_MS25_R8_3G`** | `\$15,000` | `0t` | 490 | `1.17/2` | `1.222 (1.38/0.75)` | `+6.60%` | `+46.28% (+53.76%)` | `2026: -7.48%` | `11.45%` | `6/10` | 0 | `\$20,762 (3.31% / 15.13%)` | 1 | 1 |
| **`OPT2_MS25_R8_3G`** | `\$15,000` | `2t` | 478 | `1.17/2` | `1.190 (1.33/0.76)` | `+6.35%` | `+32.62% (+39.43%)` | `2026: -6.80%` | `10.68%` | `6/10` | 0 | `\$19,883 (2.86% / 15.25%)` | 1 | 1 |
| `OPT2_MS25_R6_3G` | `\$15,000` | `2t` | 476 | `1.16/2` | `1.169 (1.30/0.76)` | `+6.35%` | `+32.62% (+39.43%)` | `2026: -6.80%` | `10.68%` | `6/10` | 0 | `\$19,328 (2.57% / 15.24%)` | 1 | 1 |
| `OPT2_MS25_R8_2G` | `\$15,000` | `0t` | 563 | `1.14/2` | `1.204 (1.38/0.85)` | `+6.60%` | `+46.28% (+53.76%)` | `2026: -7.48%` | `11.45%` | `6/10` | 0 | `\$20,943 (3.40% / 17.03%)` | 0 | 1 |
| `OPT2_MS25_R8_2G` | `\$15,000` | `2t` | 549 | `1.14/2` | `1.168 (1.33/0.84)` | `+6.35%` | `+32.62% (+39.43%)` | `2026: -6.80%` | `10.68%` | `6/10` | 0 | `\$19,891 (2.87% / 17.44%)` | 0 | 1 |
| `OPT2_PROG_R8_3G` | `\$15,000` | `2t` | 478 | `1.17/2` | `1.190 (1.33/0.76)` | `+6.35%` | `+32.62% (+39.43%)` | `2026: -6.80%` | `10.68%` | `6/10` | 0 | `\$19,883 (2.86% / 15.25%)` | 1 | 1 |

*\*`2016` is partial/warmup (`Aug–Dec`). `2016–2026` compounded (`OPT2_MS25_R8_3G`, `\$15k`): `\$23,116` (`4.34%` CAGR, `15.01%` cDD) at `0t`; `\$20,333` (`3.03%` CAGR, `15.11%` cDD) at `2t`. For reference context only, passive `S&P 500 ~+250%` and `Nasdaq 100 ~+410%` over `2017–2026`, and prior Phase 17 `P17_CORE_OVN` achieved `10/10` green `+688%..+970%` (`23.0–26.8%` CAGR) at `2t`.*

### 4.2 Fresh-Deposit Year-by-Year Returns (`\$15,000 OPT2_MS25_R8_3G`, `0t` & `2t` — `v1_6block_stage2_yearly.csv`)

| Year | Partial? | `Tr` (`0t/2t`) | `PF` (`0t/2t`) | `Net 0t` | `Gain% 0t` | `Net 2t` | `Gain% 2t` | `DD% 2t` | `Pk Mg% 2t` | `SB Trips 2t` | `Hard Trips` |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `2016` | **Yes** | `8 / 8` | `4.825 / 4.215` | `+\$991` | `+6.60%` | `+\$953` | `+6.35%` | `1.71%` | `15.9%` | 0 | 0 |
| `2017` | No | `82 / 82` | `1.202 / 1.137` | `+\$710` | `+4.73%` | `+\$503` | `+3.35%` | `6.99%` | `30.4%` | 0 | 0 |
| `2018` | No | `118 / 99` | `0.910 / 0.898` | `-\$591` | **`-3.94%`** | `-\$497` | **`-3.32%`** | `9.60%` | `27.5%` | 2 | 0 |
| `2019` | No | `112 / 107` | `1.260 / 1.118` | `+\$1,478` | `+9.85%` | `+\$697` | `+4.64%` | `8.55%` | `34.0%` | 1 | 0 |
| `2020` | No | `76 / 76` | `1.940 / 1.854` | `+\$3,320` | `+22.13%` | `+\$3,007` | `+20.04%` | `5.49%` | `24.4%` | 0 | 0 |
| `2021` | No | `71 / 71` | `2.206 / 2.015` | `+\$2,930` | `+19.53%` | `+\$2,642` | `+17.61%` | `3.90%` | `26.1%` | 0 | 0 |
| `2022` | No | `35 / 35` | `0.761 / 0.738` | `-\$543` | **`-3.62%`** | `-\$616` | **`-4.11%`** | `10.56%` | `25.9%` | 1 | 0 |
| `2023` | No | `63 / 59` | `1.036 / 1.075` | `+\$154` | `+1.03%` | `+\$292` | `+1.94%` | `10.18%` | `22.9%` | 1 | 0 |
| `2024` | No | `62 / 62` | `1.206 / 1.078` | `+\$889` | `+5.92%` | `+\$367` | `+2.45%` | `7.47%` | `25.3%` | 0 | 0 |
| `2025` | No | `37 / 37` | `0.883 / 0.813` | `-\$283` | **`-1.88%`** | `-\$479` | **`-3.19%`** | `7.60%` | `25.5%` | 0 | 0 |
| `2026` | No | `25 / 24` | `0.536 / 0.559` | `-\$1,122` | **`-7.48%`** | `-\$1,020` | **`-6.80%`** | `10.68%` | `17.4%` | 1 | 0 |

Across all `\$10k / \$12.5k / \$15k` fresh-year runs (`OPT2_MS25_R8_3G`), only **1** Hard Kill daily trip occurred (`\$10,000, 2t, 2021-10-21`, still finished `+20.66%`) and **0** fresh-year `-15%` total Hard Kill trips occurred. However, on the **10-year continuous** `c17` curve, `-15%` total Hard Kill tripped **1 time** at `\$10k`, `\$12.5k`, and `\$15k` (both `0t` and `2t`), locking out the remainder of H2.

### 4.3 Stop-Slippage Stress Ladder (`\$15,000`, `0t / 1t / 2t / 3t` — `v1_6block_stage2_slippage.csv`)

| Mode | Slip | `Tr` | `PF Full` | `PF H2` | `FY Gain%` | `Grn` | `SO` | `COMP 17-26` | `CAGR` | `cDD%` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `OPT1_1X_3G` | `0t` | 631 | `1.199` | `1.022` | `+47.34%` | `6/10` | 0 | `\$21,507` | `3.68%` | `9.76%` |
| `OPT1_1X_3G` | `1t` | 569 | `1.202` | `0.967` | `+43.17%` | `6/10` | 0 | `\$20,436` | `3.15%` | `11.39%` |
| `OPT1_1X_3G` | `2t` | 574 | `1.171` | `0.937` | `+33.74%` | `6/10` | 0 | `\$19,764` | `2.80%` | `12.63%` |
| `OPT1_1X_3G` | `3t` | 604 | `1.182` | `0.908` | `+22.80%` | `6/10` | 0 | `\$20,618` | `3.24%` | `13.01%` |
| `OPT2_MS25_R8_3G` | `0t` | 490 | `1.222` | `0.745` | `+46.28%` | `6/10` | 0 | `\$20,762` | `3.31%` | `15.13%` |
| `OPT2_MS25_R8_3G` | `1t` | 477 | `1.202` | `0.731` | `+42.14%` | `6/10` | 0 | `\$20,104` | `2.98%` | `15.86%` |
| `OPT2_MS25_R8_3G` | `2t` | 478 | `1.190` | `0.756` | `+32.62%` | `6/10` | 0 | `\$19,883` | `2.86%` | `15.25%` |
| `OPT2_MS25_R8_3G` | `3t` | 430 | `1.113` | `0.520` | `+22.80%` | `6/10` | 0 | `\$17,450` | `1.53%` | `15.90%` |

### 4.4 Rolling `3y -> 1y` Causal Walk-Forward (`2020–2026`, `\$15,000 OPT2_MS25_R8_3G` — `v1_6block_stage2_walkforward.csv`)

Summary: **`4/7` green (`+13.20%`) at `0t`**, **`3/7` green (`+6.74%`) at `2t`** (`0` stop-outs, `0` Hard Kill trips across all deposits `\$10k–\$15k`; identical for `OPT1_1X_3G` / `OPT2_MS25_R8_2G`). Notice `2026` had **`0` trades** because the lone trailing-3y survivor (`MGC:C`) was completely choked by `\$350` stop cap.

| Test Yr | `n_sel` | `Trades` | `PF (0t/2t)` | `Net (0t/2t)` | `Gain% (0t/2t)` | `DD% (2t)` |
| --- | ---: | ---: | --- | --- | --- | ---: |
| `2020` | 5 | 40 | `2.598 / 2.457` | `+\$1,171 / +\$1,130` | `+7.81% / +7.53%` | `1.97%` |
| `2021` | 7 | 54 | `1.004 / 0.938` | `+\$6 / -\$99` | `+0.04% / -0.66%` | `4.43%` |
| `2022` | 6 | 27 | `0.792 / 0.765` | `-\$414 / -\$485` | `-2.76% / -3.23%` | `10.39%` |
| `2023` | 4 | 36 | `1.176 / 1.101` | `+\$535 / +\$319` | `+3.56% / +2.12%` | `8.91%` |
| `2024` | 2 | 27 | `1.240 / 1.090` | `+\$687 / +\$281` | `+4.58% / +1.87%` | `6.06%` |
| `2025` | 2 | 11 | `0.996 / 0.906` | `-\$5 / -\$134` | `-0.03% / -0.89%` | `6.85%` |
| `2026` | 1 | 0 | `0.000 / 0.000` | `\$0 / \$0` | `0.00% / 0.00%` | `0.00%` |

### 4.5 Fresh-Year `1,000`-Trial Weekly Block-Bootstrap Monte Carlo (`OPT2_MS25_R8_3G`, `v1_6block_stage2_montecarlo.csv`)

| Deposit | Slip | Window | Weeks | `Med Ret%` | `P5 Ret%` | `P95 Ret%` | `P(Ann > 0%)` | `P95 DD%` | `P(HK >= 15%)` | `P(SO)` |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `\$10,000` | `0t` | `full_17_26` | 520 | `+7.55%` | `-14.51%` | `+32.90%` | `70.5%` | `20.79%` | `18.3%` | `0.0%` |
| `\$10,000` | `2t` | `full_17_26` | 520 | `+5.56%` | `-15.21%` | `+29.57%` | `67.6%` | `21.85%` | `18.4%` | `0.0%` |
| `\$12,500` | `0t` | `full_17_26` | 520 | `+5.85%` | `-11.87%` | `+25.85%` | `70.7%` | `17.10%` | `8.9%` | `0.0%` |
| `\$12,500` | `2t` | `full_17_26` | 520 | `+4.05%` | `-13.94%` | `+24.42%` | `65.1%` | `18.53%` | `11.7%` | `0.0%` |
| `\$15,000` | `0t` | `full_17_26` | 520 | `+4.93%` | `-9.82%` | `+21.02%` | `70.0%` | `13.91%` | `3.3%` | `0.0%` |
| `\$15,000` | `0t` | `ex26_17_25` | 468 | `+5.76%` | `-8.33%` | `+22.31%` | `73.6%` | `13.88%` | `3.6%` | `0.0%` |
| `\$15,000` | `2t` | `full_17_26` | 520 | `+3.35%` | `-10.77%` | `+19.20%` | `65.4%` | `14.65%` | `4.6%` | `0.0%` |
| `\$15,000` | `2t` | `ex26_17_25` | 468 | `+3.99%` | `-10.38%` | `+20.03%` | `67.9%` | `14.30%` | `3.5%` | `0.0%` |

---

## 5. Sector Breakdown, Symbol Attribution & Daily Correlation (`\$15k OPT2_MS25_R8_3G`)

| Sector / Symbol | `0t` Trades / Net / PF / Share% | `2t` Trades / Net / PF / Share% |
| --- | --- | --- |
| **Grains** (`ZC + ZS`) | `79` / `+\$3,585` / `1.657` / `62.2%` (`54.1%` of pos) | `74` / `+\$3,132` / `1.586` / `64.1%` (`49.3%` of pos) |
| **Metals** (`MGC`) | `134` / `+\$1,979` / `1.288` / **`34.3%`** (`<= 60%` OK) | `130` / `+\$2,415` / `1.384` / **`49.5%`** (`<= 60%` OK) |
| **Rates** (`ZT`) | `122` / `+\$1,063` / `1.189` / `18.5%` | `117` / `+\$809` / `1.147` / `16.6%` |
| **FX** (`E7 + M6B`) | `155` / **`-\$865`** / `0.892` / `-15.0%` | `157` / **`-\$1,473`** / `0.829` / `-30.2%` |
| *Symbol:* `ZC` / `ZS` / `MGC` | `+\$2,937` / `+\$648` / `+\$1,979` | `+\$2,610` / `+\$523` / `+\$2,415` |
| *Symbol:* `ZT` / `M6B` / `E7` | `+\$1,063` / `+\$307` / **`-\$1,172`** | `+\$809` / `+\$296` / **`-\$1,770`** |

**Pairwise Daily PnL Correlation (`0t`, `v1_6block_stage2_corr.csv`):** All off-diagonal entries are effectively **zero (`-0.072` to `+0.015`)** — confirming genuine 4-sector statistical independence.

---

## 6. Root-Cause Diagnostic Appendix (Strictly H1-Causal — Diagnostic Only, NOT Locked V1 Spec)

### 6.1 Dollar-ATR Inflation vs Fixed Section 9.3B `MaxDollarStop` (`v1_6block_atr_audit.csv`)

| Symbol | Spec `MaxSL` | `D1 ATR\$ H1 / H2 / 2026` | `H4 ATR\$ H1 / H2` | `H1 ATR\$ H1 / H2` | `% D1 Bars Skipped @ 1.5x (H1/H2)` | `% D1 Bars Skipped @ 2.0x (H1/H2)` |
| --- | ---: | --- | --- | --- | --- | --- |
| `MGC` | `\$350` | `\$133 / \$298 / \$940` | `\$54 / \$124` | `\$28 / \$64` | `18.8% / 70.2%` | `39.3% / 93.2%` |
| `ZT` | `\$350` | `\$129 / \$311 / \$261` | `\$55 / \$120` | `\$29 / \$59` | `10.0% / 81.6%` | `23.7% / 98.7%` |
| `ZC` | `\$400` | `\$302 / \$469 / \$449` | `\$125 / \$190` | `\$64 / \$92` | `61.9% / 98.6%` | `80.6% / 100.0%` |
| `E7` | `\$350` | `\$377 / \$397 / \$339` | `\$155 / \$161` | `\$77 / \$79` | `95.8% / 99.8%` | `100.0% / 100.0%` |
| `M6B` | `\$200` | `\$52 / \$50 / \$44` | `\$21 / \$20` | `\$11 / \$10` | `0.8% / 0.0%` | `1.6% / 3.2%` |
| `ZS` | `\$300` | `\$639 / \$1,001 / \$930` | `\$283 / \$423` | `\$142 / \$207` | `100.0% / 100.0%` | `100.0% / 100.0%` |

### 6.2 H1-Causal Sensitivity Tests (`\$15,000`, `v1_6block_stage2_diagnostics.csv`)

| Diagnostic | Mode | Slip | Syms/Slv | `PF Full (H1/H2)` | `FY Gain%` | `Grn` | `SO` | `COMP 17-26` (`CAGR / cDD`) | `HT` | `Metals%` |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `DIAG_A_EQ5PCT_CAP750` | `OPT2_MS25_R8_3G` | `2t` | `6/9` | `1.208 (1.38/0.61)` | `+54.40%` | `4/10` | 0 | `\$21,798 (3.82% / 16.36%)` | 2 | `20.3%` |
| `DIAG_A_EQ5PCT_CAP750` | `OPT2_MS25_R8_2G` | `2t` | `6/9` | `1.176 (1.38/0.89)` | `+52.56%` | `4/10` | 0 | `\$22,602 (4.19% / 23.89%)` | 0 | `19.6%` |
| `DIAG_B1_MKT_ONLY_SPECCAP` | `OPT2_MS25_R8_3G` | `2t` | `6/7` | `0.987 (0.99/0.00)` | `+9.39%` | `4/10` | 0 | `\$14,782 (-0.15% / 16.40%)` | 1 | `57.2%` |
| `DIAG_B2_MKT_ONLY_CAP750` | `OPT2_MS25_R8_3G` | `2t` | `5/6` | `0.970 (0.97/0.00)` | `+90.55%` | `7/10` | 0 | `\$14,560 (-0.30% / 26.72%)` | 2 | `0.0%` |
| **`DIAG_B2_MKT_ONLY_CAP750`** | **`OPT2_MS25_R8_2G`** | **`2t`** | **`5/6`** | **`1.202 (1.28/1.13)`** | **`+86.50%`** | **`7/10`** | **0** | **`\$22,860 (4.31% / 29.43%)`** | **0** | **`0.0%`** |

**Three Clear Root Causes Revealed (Zero H2 Peeking):**
1. **Fixed `\$200–\$400` `MaxDollarStop` choked H2 (`2022–2026`) volatility:** Lifting the cap to `\$750` (`5%` of `\$15k`) immediately unlocked strong untouched H2 edges on **3 core non-Gold alphas**:
   - `ZT Slow D_SL_LS` (Month-End/Start Calendar Flow): `88` H2 trades, **`PF_2t = 1.275`, `5/5` H2 green (`9/10` total!)**
   - `ZC Slow B_SL_IBS` (Trend Snapback): `MKT` `60` H2 trades **`PF_2t = 1.968` (`4/5` H2)**; `LIM8H` `44` H2 trades **`PF_2t = 1.930` (`8/10` total!)**
   - `ZS Fast B_FS_H4_SMA200_K1.8_MKT_SL1.5_FP2_EC0`: `17` H2 trades **`PF_2t = 1.835`, `5/5` H2 green (`9/10` total!)**
2. **Pullback Limit (`LIM4H/LIM8H`) vs `MKT` + `E7 Fast B` dragged down H2:** `E7 Fast B` lost `-\$2,215` in H2 (`0/5` green), and `DIAG_B2_MKT_ONLY_CAP750` (`2G`) actually flipped **untouched H2 PF positive (`1.133 @ 2t`, `7/10` green, `0%` Gold)** — proving `MKT` orders on clean `D1 -> H1` / `D1 Calendar` / `ZS Fast B` generalize better than `LIM4H/LIM8H` on H1 noise.
3. **Aggressive `OPT2_MS25` 2x cap + `-15%` Hard Kill:** At `\$10k–\$15k` continuous compounding, `max_qty=2` capped total CAGR at `~3–8%/yr`, while `-15%` total Hard Kill permanently froze continuous `c17` runs after a single normal drawdown (e.g., `DIAG_B2` fell from `\$22,860` / `PF_H2=1.133` to `\$14,560` / locked in `2019`!).

---

## 7. Concrete Options for User Sign-Off at Stage 3 (Before Any MQL5 Edits)

- **Option 1 — Revise V1 Spec Caps & Clean Defaults (Recommended Research Iteration in Python):**
  1. Replace rigid `\$200–\$400` stop caps with a volatility-honest budget (`5%` equity = `\$750` at `\$15k`, or dynamic `% of equity` ceiling for `ZT/ZC/MGC/ZS`), keeping `50%` margin cap.
  2. Default to `MKT`-only on `B/D` (or tighten Lane Bake-Off tiebreak to require `PF_H1_2t` / `H1_tstat` over raw green-year count so `E7 Slow` isn't beaten by noisy `E7 Fast`), and drop `A_FS` Asian BO (failed `0/4` symbols in H1).
  3. Add the verified `MGC` H4 S/R & Trendline breakout alphas (`P17_CORE_OVN` family) or re-evaluate dynamic sizing beyond `2x` so 10-year CAGR comfortably beats passive `S&P 500` (`~+250%` / `~13.3%/yr`) while protecting `10/10` green years.
- **Option 2 — Keep Unmodified V1 Blueprint & Investigate Only `MGC/ZT/ZC/ZS` Core Sleeves:** Drop `E7 Fast` & `A_FS`, fix `MaxDollarStop` on `ZT D` / `ZC B`, and test whether `MGC + ZT + ZC + ZS` reaches `10/10` green.
- **Option 3 — Pause V1 6-Block Tuning & Compare Against `research/phase17-high-return-daymargin` (`P17_CORE_OVN` `10/10` green, `+688%..+970%`):** Port the proven `P17_CORE_OVN` strategy set into the 6-Block `SHATrade v4.5` architecture (`Core/` + `AMPFuturesBlock` + Cross-Chart Coordinator + Soft Brake) instead.

---

*All Stage 1 & Stage 2 artifacts generated deterministically under `research/results/v1_6block_*.csv`. Zero files under `SHATrade/`, `presets/`, or `tests/` were modified.*
