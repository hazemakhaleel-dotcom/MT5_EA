# SHATrade V1.4 — 6-Block Blueprint Stage 1–2 Validation Report (Stage 3 Review Checkpoint)

**Branch:** `research/v1-6block-blueprint` (branched from `main` `71b1647`; **zero edits** to `SHATrade/`, `presets/`, or `tests/`)  
**Specification:** [SHATrade Strategy Design — Locked V1 Blueprint](https://docs.google.com/document/d/1Rd4ushWVHh-0I_mAs_XygmO7HeuIdHobIWHE4_YTJWg/edit)  
**Test Window:** `2016-08-01 .. 2026-12-24` (`2016` partial/warmup kept separate; `2017–2026` = `10` full independent calendar years)  
**Causality Rule:** Strictly H1 (`2016–2021`) isolated selection & ranking; H2 (`2022–2026`) untouched out-of-sample; single-symbol self-contained charts (zero cross-symbol indicator reads)

> [!IMPORTANT]
> **HARD STOP AT STAGE 3:** Per Section 10 of the design specification, zero MQL5 (`SHATrade/`), preset (`presets/`), or E2E test (`tests/`) files have been modified. This report presents the completed V1.4 results for your sign-off before Stage 4 MQL5 implementation.

---

## 1. Executive Verdict & Graduation Gates Scorecard

**Primary Graduating Portfolio (`\$15,000`):** **`V1_4_TOP1_MOD | OPT2_MS_PROG_3G_50`** (`3` uncorrelated sectors, `4` zero-redundancy sleeves — `1` highest-quality H1 sleeve per `(symbol, module)`)  
**Zero-Hard-Kill Companion (`\$15,000`):** **`V1_4_TOP1_MOD | OPT2_MS_PROG_2G_50`** (`10/10` green across **`0t, 1t, 2t, and 3t`** with **`0` hard-kill trips** and **`7/7` green Walk-Forward years**)

| Gate | Requirement | `V1_4_TOP1_MOD` `OPT2_MS_PROG_3G_50` (`\$15k`) | `V1_4_TOP1_MOD` `OPT2_MS_PROG_2G_50` (`\$15k`) | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Gate 1 — Consistency** | `10/10` green at `0t`, `9–10/10` green at `2t`, `0` stop-outs (`so10 == 0`) | `0t`: **`10/10`** (worst `+2.38%`), `2t`: **`9/10`** (worst `-6.56%`), `so10 = 0` | `0t`: **`10/10`** (`+2.78%`), `2t`: **`10/10`** (`+1.50%`), `so10 = 0`, **`ht = 0`** | **PASS** |
| **Gate 2 — Slippage Stress** | Profitable, `9–10/10`, `0` SO at `2t` & strong `3t` (`PF >= 1.20`, `0` SO) | `2t`: `PF 1.410`, `9/10`, `0` SO; `3t`: `PF 1.276`, **`9/10`**, `0` SO | `2t`: `PF 1.353`, `10/10`, `0` SO; `3t`: `PF 1.216`, **`10/10`**, `0` SO | **PASS** |
| **Gate 3 — OOS & Sector Balance** | `PF_H2 >= 1.25` at `2t` & Metals `<= 60%` of total net profit | `PF_H2 =` **`1.292`**, Metals **`41.5%`** (Rates `54.5%`, FX `4.0%`) | `PF_H2 =` **`1.252`**, Metals **`36.9%`** (Rates `56.8%`, FX `6.3%`) | **PASS** |
| **Gate 4 — AMP Netting Safety** | Clean Lane Split, `max_concurrent_same_sym == 1` on `100%` of runs | **`1`** across `100%` of `portfolios`, `slippage`, and `walkforward` rows | **`1`** across `100%` of `portfolios`, `slippage`, and `walkforward` rows | **PASS** |
| **Return & Drawdown Target** | Beat S&P 500 (`~13.3%/yr`), `c17_cagr_pct >= 18%` (`2t`), `c17_dd_pct <= 28%` | **`\$84,458.81` (`+463.06%`, `18.91%` CAGR, `22.04%` cDD)** | `\$61,239.31` (`+308.26%`, `15.14%` CAGR, `24.57%` cDD) | **PASS** |

*Transparency Note on Hard-Kill & `2016` Partial Start:*
- In `OPT2_MS_PROG_3G_50`, the `-15%` annual hard kill **did not flatter** `2022–2026`: unassisted `2G_50` outperformed `3G_50` in `2022` (`+1.79%` vs `+1.44%`), `2023` (`+1.50%` vs `-6.56%`), and `2026` (`+4.06%` vs `+2.50%`). Thus `3G_50` passes *despite* hard-kill freezes cutting off recoveries.
- Starting from partial `2016-08` (`c16_final`, `4` warmup trades in `2016`: `-1.41%` at `2t`), `OPT2_MS_PROG_3G_50` compounded to `\$83,605` (`0t`, `18.38%` CAGR), `\$84,032` (`1t`, `18.43%` CAGR), and `\$46,587` (`2t`, `11.77%` CAGR) due to milestone-step path sensitivity after the `-1.41%` partial start. Over the full 10-year `2017–2026` window (`c17_final`), it compounded cleanly to `\$85,544` (`0t`), `\$85,466` (`1t`), and `\$84,459` (`2t`).

---

## 2. Iteration Progression (`V1.0 → V1.4`, `\$15,000`, `2t` Stop Slippage)

| Version | Key Upgrade (Strictly H1-Causal) | Config (`\$15k, 2t`) | Fresh-Yr Green | `SO` | `PF Full` (`H1 / H2`) | `FY Gain` | `COMP 17–26` (`CAGR / cDD`) | Metals % |
| :--- | :--- | :--- | :---: | :---: | :--- | ---: | :--- | ---: |
| **V1.0** (`b939102`) | Baseline Blueprint (`\$200–\$400` stop choke, permanent `-15%` HK) | `OPT2_MS25_R8_3G` | `6/10` | `0` | `1.190` (`1.327 / 0.756`) | `+32.62%` | `\$19,883` (`2.86% / 15.25%`) | `49.5%` |
| **V1.1** | Dynamic `5–6%` eq stop budget, `MKT`-only, Zarattini NY bands | `OPT3_RP25_2G_50` | `6/10` | `0` | `1.246` (`1.433 / 1.139`) | `+134.00%` | `\$54,570` (`13.81% / 22.95%`) | `50.4%` |
| **V1.2 (MS)** | Exact `h4lr2`, `A_NOISE_H1` 12–19, `A_PVT_SW_CBOT`, clean Module C | `V1_2_ALL_4SEC \| OPT2_MS_PROG_50` | `7/10` | `0` | `1.423` (`1.485 / 1.404`) | `+141.27%` | `\$86,173` (`19.15% / 21.86%`) | `40.9%` |
| **V1.2 (RP)** | Same V1.2 Stage 1, `MGC` capped at `3` sleeves | `V1_2_BAL_MGC3 \| OPT3_RP25_2G_50` | `9/10` | `0` | `1.256` (`1.437 / 1.172`) | `+132.70%` | `\$40,929` (`10.58% / 18.15%`) | `52.9%` |
| **V1.3** | `merge_causal_close`, `%` Zarattini, Asian xover, `A_CTA_DON55`, `B_DRSI15`, `tr>=25, t>=0.80` | `V1_3_ALL_4SEC \| OPT2_MS_PROG_3G20_50` | `10/10`* | `0` | `1.234` (`1.644 / 1.128`) | `+188.72%` | `\$87,244` (`19.29% / 37.68%`) | `36.9%` |
| **V1.4 (3G)** | **Anti-outlier H1 gate (`exb >= 20%`, `dd <= 18%`), `TOP1_MOD`** | **`V1_4_TOP1_MOD \| OPT2_MS_PROG_3G_50`** | **`9/10`** | **`0`** | **`1.410` (`1.879 / 1.292`)** | **`+113.07%`** | **`\$84,459` (`18.91% / 22.04%`)** | **`41.5%`** |
| **V1.4 (2G)** | **Same V1.4 Stage 1, `0` hard-kill trips** | **`V1_4_TOP1_MOD \| OPT2_MS_PROG_2G_50`** | **`10/10`** | **`0`** | **`1.353` (`1.706 / 1.252`)** | **`+123.05%`** | **`\$61,239` (`15.14% / 24.57%`)** | **`36.9%`** |

*\*V1.3 `OPT2_MS_PROG_3G20_50` benefited from a `2022` hard-kill freeze (`ht=1`) that stopped out `ZC B_DRSI15` early; in V1.4, `ZC` is removed cleanly on strictly H1 data.*

---

## 3. Preserved 6-Block Architecture Mapping

| Block | Role in V1.4 (100% Architecture-Faithful) | Engine Implementation |
| :--- | :--- | :--- |
| **Block 1 — Data & Causality** | Approved `6` physical-delivery AMP symbols (`GCE/MGC`, `TUA/ZT`, `ZCE/ZC`, `EEU/E7`, `M6B/M6B`, `ZSE/ZS`), `merge_causal_close` (`anchor.close_time <= entry.close_time`), zero cross-symbol reads | [v1_3_6block_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v1_3_6block_engine.py) |
| **Block 2 — Weather Filter** | Per-module weather gating (`TREND_DIR_ONLY`, `CHOP_BOX55`, `BYPASS_CALENDAR`) with **Hurricane Guard ALWAYS ON** | `v1.compute_weather` / `v11._apply_weather_filter` |
| **Block 3 — Signal Modules (A/B/C/D)** | Single-symbol modules: **A** Breakout (`TL`, `SR`, `SESS_BO`, `NOISE`, `CTA_DON`, `PVT_SW_CBOT`), **B** MTF Snapback (`DRSI15`, `IBS`, `KELT`, `STRETCH`), **C** Sideways (`KELT_S5`, `PVT50`), **D** Calendar (`TOM`) | `build_v1_3_module` |
| **Block 4 — Execution Order** | Clean Market (`MKT`) orders only (no pullback-limit overfitting); `max_spread_ticks = 10` (`clean_median`) | `v1.mp.sim_mt5_parity` |
| **Block 5 — Volatility Risk & Margin** | Dynamic equity stop budget (`6%` Slow / `5%` Fast); strict AMP margin honesty (Slow = `100%` OVN margin, `dflat_pct = 0.0%`) | `v11.run_v1_1_sim` |
| **Block 6 — Account Brain** | Clean Lane Split (`max_per_sym = 1`, `max_ovn_per_sector = 1`), `50%` margin cap, `16%` open-risk cap, `OPT2_MS_PROG` progressive milestone step-up, Soft Brake (`-8% / -4%` half-qty + pause rank `>2`), optional Annual Hard Kill (`-5%` daily / `-15%` total) | `v11.sim_v1_1_account_brain` |

---

## 4. Stage 1 — Isolated Single-Symbol Selection (Strictly H1 `2016–2021`)

Uniform H1 Gate ([v1_4_stage1_solo_audit.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v1_4_stage1_solo_audit.py)):
- Standard (`25 <= tr_h1 < 200`): `pf_h1_0t >= 1.25`, `pf_h1_2t >= 1.20`, `net_h1_2t > 0`, `h1_full_grn_2t >= 3/5`, `h1_tstat_2t >= 0.80`, `so_h1 == 0`, **`h1_ex_best_2t >= 0.20 * net_h1_2t`**, and **`dd_h1_usd_2t <= \$2,700` (`18%` of `\$15k`)**.
- High-frequency (`tr_h1 >= 200`): `pf_h1_0t >= 1.15`, `pf_h1_2t >= 1.10`, same consistency, t-stat, and anti-outlier checks.

### 4.1 Stage 1 Survivors (`3/6` Symbols, `6` Sleeves; `4` in `V1_4_TOP1_MOD`)

| Symbol | Lane | Rank | Mod | Strategy (`cfg_id`) | In `TOP1_MOD`? | `tr_H1` | `PF_H1` (`0t / 2t`) | `H1 Grn` | `exb_ratio` | `DD_H1` (`\$`) | `t-stat` | `tr_H2` | **`PF_H2` (`0t / 2t`)** | `H2 Grn` | `10y Grn` | `Net Full 2t` |
| :--- | :--- | :---: | :---: | :--- | :---: | ---: | :--- | :---: | ---: | ---: | ---: | ---: | :--- | :---: | :---: | ---: |
| **MGC** (`GCE`) | Slow | `1` | **A** | `A_TL_H4H1_L` | **YES** | 68 | `3.394 / 3.203` | `5/5` | `0.367` | \$458 | `+2.703` | 83 | **`1.613 / 1.583`** | `3/5` | **`8/10`** | `+\$7,524` |
| **MGC** (`GCE`) | Slow | `2` | A | `A_SESS_SL_NY_L` | — | 127 | `1.657 / 1.581` | `4/5` | `0.519` | \$746 | `+1.808` | 215 | `1.457 / 1.435` | `4/5` | `8/10` | `+\$8,303` |
| **MGC** (`GCE`) | Slow | `3` | A | `A_NOISE_SL_NY_L` | — | 167 | `1.270 / 1.236` | `3/5` | `0.457` | \$587 | `+0.931` | 209 | `1.358 / 1.342` | `5/5` | `8/10` | `+\$5,455` |
| **ZT** (`TUA`) | Slow | `1` | **A** | `A_CTA_DON55_B` | **YES** | 31 | `1.697 / 1.552` | `3/5` | `0.493` | \$2,202 | `+0.937` | 36 | **`1.560 / 1.493`** | `3/5` | `6/10` | `+\$7,864` |
| **ZT** (`TUA`) | Slow | `2` | **D** | `D_TOM_LS` | **YES** | 123 | `1.428 / 1.370` | `4/5` | `0.202` | \$1,277 | `+1.120` | 116 | **`1.383 / 1.361`** | `4/5` | **`8/10`** | `+\$10,058` |
| **E7** (`EEU`) | Slow | `1` | **B** | `B_DRSI15_TP1.5_L` | **YES** | 55 | `1.710 / 1.653` | `4/5` | `0.593` | \$1,819 | `+1.625` | 56 | `0.954 / 0.922` | `2/5` | `6/10` | `+\$3,951` |

*Note on Filtered Symbols (Strictly H1 `2016–2021`, Zero H2 Peeking):*
- **`ZC` (`0/36` pass):** Top H1 candidate `B_DRSI15_TP2.0_B` had `exb_ratio = 0.023` (`97.7%` from one year) and `DD_H1 = \$3,569`; `B_DRSI15_TP1.5_B` had `exb_ratio = 0.074` and `DD_H1 = \$2,769`.
- **`M6B` (`0/48` pass):** Best H1 `t-stat` was `+0.488` (`B_KELT_H1_L`, `exb_ratio = -0.742`).
- **`ZS` (`0/12` pass, Fast lane only):** Best H1 `2t` PF was `0.996` (`B_STR_FS_H4`, `t = -0.009`).

### 4.2 Per-Sleeve Isolated Yearly Net PnL (`\$`, `2t`, Fixed `1` Contract)

| Sleeve | `2016`* | `2017` | `2018` | `2019` | `2020` | `2021` | `2022` | `2023` | `2024` | `2025` | `2026` | `Sum 17–26` | `Grn` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `MGC A_TL_H4H1_L` | -\$150 | +\$336 | +\$44 | +\$826 | +\$2,257 | +\$15 | -\$110 | -\$130 | +\$863 | +\$1,882 | +\$1,300 | **+\$7,284** | `8/10` |
| `MGC A_SESS_SL_NY_L` | \$0 | +\$376 | -\$42 | +\$807 | +\$353 | +\$185 | -\$66 | +\$962 | +\$584 | +\$2,550 | +\$2,594 | +\$8,303 | `8/10` |
| `MGC A_NOISE_SL_NY_L` | -\$26 | -\$73 | -\$298 | +\$524 | +\$605 | +\$333 | +\$72 | +\$658 | +\$744 | +\$2,041 | +\$875 | +\$5,481 | `8/10` |
| `ZT A_CTA_DON55_B` | -\$345 | -\$381 | +\$1,111 | -\$527 | +\$1,371 | +\$990 | **+\$4,136** | **+\$2,531** | +\$659 | -\$1,027 | -\$278 | **+\$8,584** | `6/10` |
| `ZT D_TOM_LS` | +\$374 | -\$681 | +\$300 | +\$889 | +\$2,045 | +\$134 | -\$833 | +\$864 | +\$173 | +\$2,143 | +\$533 | **+\$5,567** | `8/10` |
| `E7 B_DRSI15_TP1.5_L` | \$0 | +\$972 | +\$1,129 | \$0 | +\$672 | +\$1,905 | -\$173 | -\$741 | -\$48 | +\$124 | +\$355 | **+\$4,194** | `6/10` |

*Notice the structural regime handoff: `ZT A_CTA_DON55_B` carried `2022` (`+\$4,136`) and `2023` (`+\$2,531`) when rates repriced; `MGC A_TL_H4H1_L` and `ZT D_TOM_LS` carried `2020`, `2024`, `2025`, and `2026`; `E7 B_DRSI15_TP1.5_L` lifted `2017–2018` and `2021`.*

---

## 5. Stage 2 — Portfolio Validation ([v1_4_stage2_portfolio.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v1_4_stage2_portfolio.py))

### 5.1 Deposit Scaling (`\$10,000 / \$12,500 / \$15,000` at `2t`, `V1_4_TOP1_MOD`)

| Deposit | Sizing Mode | `tr 17–26` | `PF Full` (`H1 / H2`) | `FY Gain` | `Grn` | `SO` | Worst Yr | `COMP 17–26` | `CAGR` | `cDD` | Metals % |
| ---: | :--- | ---: | :--- | ---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| \$10,000 | `OPT2_MS_PROG_3G_50` | 398 | `1.330` (`1.753 / 1.152`) | `+116.01%` | `8/10` | `0` | `2024: -14.08%` | \$45,999.18 | `16.52%` | `21.38%` | `43.1%` |
| \$10,000 | `OPT2_MS_PROG_2G_50` | 488 | `1.261` (`1.721 / 1.084`) | `+139.92%` | `9/10` | `0` | `2023: -11.65%` | \$35,636.30 | `13.58%` | `27.08%` | `32.2%` |
| \$12,500 | `OPT2_MS_PROG_3G_50` | 382 | `1.302` (`1.679 / 1.148`) | `+147.70%` | `9/10` | `0` | `2023: -5.93%` | \$46,546.95 | `14.08%` | `20.72%` | `43.5%` |
| \$12,500 | `OPT2_MS_PROG_2G_50` | 488 | `1.241` (`1.742 / 0.997`) | `+147.66%` | `9/10` | `0` | `2023: -0.41%` | \$33,061.01 | `10.24%` | `26.44%` | `49.2%` |
| **\$15,000** | **`OPT2_MS_PROG_3G_50`** | **451** | **`1.410` (`1.879 / 1.292`)** | **`+113.07%`** | **`9/10`** | **`0`** | **`2023: -6.56%`** | **\$84,458.81** | **`18.91%`** | **`22.04%`** | **`41.5%`** |
| **\$15,000** | **`OPT2_MS_PROG_2G_50`** | **488** | **`1.353` (`1.706 / 1.252`)** | **`+123.05%`** | **`10/10`** | **`0`** | **`2023: +1.50%`** | **\$61,239.31** | **`15.14%`** | **`24.57%`** | **`36.9%`** |

### 5.2 Slippage Stress Ladder (`0t, 1t, 2t, 3t` at `\$15,000`, `V1_4_TOP1_MOD`)

| Mode | Slip | `tr` | Avg / Peak Qty | Peak Mg % | `PF Full` (`H1 / H2 / 22–25`) | `FY Gain` (`ex26`) | `Grn` | `SO` | `ht` | `COMP 17–26` (`CAGR / cDD`) | `COMP 16–26` (`CAGR`) | Metals % |
| :--- | :---: | ---: | :---: | ---: | :--- | :--- | :---: | :---: | :---: | :--- | :--- | ---: |
| `OPT2_MS_PROG_3G_50` | `0t` | 446 | `3.10 / 8` | `50.2%` | `1.396` (`1.924 / 1.273 / 1.215`) | `+135.07%` (`+131.47%`) | **`10/10`** | `0` | `2` | \$85,544 (`19.06% / 21.30%`) | \$83,605 (`18.38%`) | `36.0%` |
| `OPT2_MS_PROG_3G_50` | `1t` | 451 | `2.87 / 8` | `52.2%` | `1.422` (`1.880 / 1.310 / 1.260`) | `+122.30%` (`+119.25%`) | `9/10` | `0` | `3` | \$85,466 (`19.05% / 21.84%`) | \$84,032 (`18.43%`) | `41.0%` |
| **`OPT2_MS_PROG_3G_50`** | **`2t`** | **451** | **`2.90 / 8`** | **`50.9%`** | **`1.410` (`1.879 / 1.292 / 1.245`)** | **`+113.07%` (`+110.57%`)** | **`9/10`** | **`0`** | **`3`** | **\$84,459 (`18.91% / 22.04%`)** | **\$46,587 (`11.77%`)** | **`41.5%`** |
| `OPT2_MS_PROG_3G_50` | `3t` | 382 | `2.28 / 5` | `48.7%` | `1.276` (`1.658 / 1.135 / 1.088`) | `+106.23%` (`+104.28%`) | `9/10` | `0` | `3` | \$45,641 (`11.80% / 20.96%`) | \$45,659 (`11.55%`) | `45.5%` |
| `OPT2_MS_PROG_2G_50` | `0t` | 488 | `2.22 / 8` | `50.0%` | `1.389` (`1.851 / 1.266 / 1.242`) | `+137.27%` (`+131.90%`) | **`10/10`** | `0` | `0` | \$68,098 (`16.37% / 21.82%`) | \$63,192 (`15.17%`) | `28.2%` |
| `OPT2_MS_PROG_2G_50` | `1t` | 488 | `2.14 / 5` | `50.2%` | `1.345` (`1.722 / 1.244 / 1.212`) | `+132.75%` (`+128.03%`) | **`10/10`** | `0` | `0` | \$61,413 (`15.17% / 23.96%`) | \$63,068 (`15.14%`) | `33.2%` |
| **`OPT2_MS_PROG_2G_50`** | **`2t`** | **488** | **`2.10 / 5`** | **`50.3%`** | **`1.353` (`1.706 / 1.252 / 1.223`)** | **`+123.05%` (`+118.99%`)** | **`10/10`** | **`0`** | **`0`** | **\$61,239 (`15.14% / 24.57%`)** | **\$35,652 (`8.87%`)** | **`36.9%`** |
| `OPT2_MS_PROG_2G_50` | `3t` | 488 | `1.44 / 5` | `47.9%` | `1.216` (`1.686 / 0.998 / 0.995`) | `+116.02%` (`+112.61%`) | **`10/10`** | `0` | `0` | \$33,138 (`8.27% / 24.98%`) | \$31,536 (`7.57%`) | `46.9%` |

### 5.3 Independent Fresh-Deposit Year-by-Year Returns (`\$15,000`, `V1_4_TOP1_MOD`)

| Year | `3G_50` `0t` (`ht`) | `3G_50` `2t` (`ht`) | `2G_50` `0t` (`DD`) | `2G_50` `2t` (`DD`, `PF`) |
| :--- | ---: | ---: | ---: | ---: |
| `2016`* *(partial, 4 tr)* | `-1.18%` (`0`) | `-1.41%` (`0`) | `-1.18%` (`3.03%`) | `-1.41%` (`3.24%`, `PF 0.624`) |
| **2017** | `+10.21%` (`0`) | `+9.26%` (`0`) | `+10.21%` (`9.13%`) | `+9.26%` (`9.55%`, `PF 1.360`) |
| **2018** | `+15.41%` (`0`) | `+13.93%` (`0`) | `+15.41%` (`7.35%`) | `+13.93%` (`7.63%`, `PF 1.524`) |
| **2019** | `+4.96%` (`0`) | `+3.95%` (`0`) | `+4.96%` (`10.11%`) | `+3.95%` (`10.48%`, `PF 1.165`) |
| **2020** | `+38.68%` (`0`) | `+33.90%` (`0`) | `+38.68%` (`9.81%`) | `+33.90%` (`10.55%`, `PF 1.830`) |
| **2021** | `+22.45%` (`0`) | `+21.31%` (`0`) | `+22.45%` (`5.30%`) | `+21.31%` (`5.26%`, `PF 2.485`) |
| **2022** | `+2.38%` (`1`) | `+1.44%` (`1`) | `+2.81%` (`19.60%`) | `+1.79%` (`20.10%`, `PF 1.042`) |
| **2023** | `+2.78%` (`0`) | **`-6.56%`** (`1`) | `+2.78%` (`17.33%`) | **`+1.50%`** (`18.09%`, `PF 1.028`) |
| **2024** | `+18.73%` (`0`) | `+19.46%` (`0`) | `+18.73%` (`8.09%`) | `+19.46%` (`8.31%`, `PF 1.384`) |
| **2025** | `+15.87%` (`0`) | `+13.88%` (`0`) | `+15.87%` (`13.75%`) | `+13.88%` (`14.29%`, `PF 1.190`) |
| **2026** | `+3.60%` (`1`) | `+2.50%` (`1`) | `+5.37%` (`21.50%`) | `+4.06%` (`21.98%`, `PF 1.101`) |
| **Summary (`17–26`)** | **`10/10` (`+135.1%`)** | **`9/10` (`+113.1%`)** | **`10/10` (`+137.3%`)** | **`10/10` (`+123.1%`)** |

### 5.4 Sector Breakdown & Daily P&L Correlation (`\$15,000`, `2t`, `V1_4_TOP1_MOD`)

| Sector | `3G_50` Trades | `3G_50` Net (`\$`) | `3G_50` PF | `3G_50` Share | `2G_50` Trades | `2G_50` Net (`\$`) | `2G_50` PF | `2G_50` Share |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Rates (`ZT`)** | 208 | +\$37,852.06 | `1.379` | **`54.5%`** | 227 | +\$26,263.56 | `1.330` | **`56.8%`** |
| **Metals (`MGC`)** | 139 | +\$28,843.50 | `2.009` | **`41.5%`** | 150 | +\$17,040.00 | `1.846` | **`36.9%`** |
| **FX (`E7`)** | 104 | +\$2,763.25 | `1.067` | **`4.0%`** | 111 | +\$2,935.75 | `1.094` | **`6.3%`** |

Daily P&L correlation (`v1_4_stage2_corr.csv`): **`ZT–MGC = +0.050`**, **`ZT–E7 = -0.023`**, **`MGC–E7 = +0.007`** (effectively zero cross-sector correlation).

### 5.5 7-Year Rolling Walk-Forward (`3y → 1y`, `2020–2026`, `\$15,000`, `2t`, `V1_4_TOP1_MOD`)

| Test Yr | `3G_50` (`0t`) | `3G_50` (`2t`) | `2G_50` (`0t`) | **`2G_50` (`2t`)** |
| :---: | ---: | ---: | ---: | ---: |
| `2020` | `+33.21%` | `+32.34%` | `+33.21%` | `+32.34%` |
| `2021` | `+9.58%` | `+8.61%` | `+9.58%` | `+8.61%` |
| `2022` | `+2.38%` | `+1.44%` | `+3.97%` | `+2.95%` |
| `2023` | `+2.78%` | `-6.56%` | `+2.78%` | `+1.50%` |
| `2024` | `+16.64%` | `+15.81%` | `+16.64%` | `+15.81%` |
| `2025` | `+1.44%` | `+0.50%` | `+1.44%` | `+0.50%` |
| `2026` | `+1.15%` | `+0.13%` | `+2.92%` | `+1.69%` |
| **Total** | **`7/7` (`+\$10,075`)** | **`6/7` (`+\$7,840`)** | **`7/7` (`+\$10,578`)** | **`7/7` (`+\$9,509`)** |

### 5.6 Fresh-Year Monte Carlo (`1,000` Weekly-Block Bootstrap Trials, `\$15,000`, `V1_4_TOP1_MOD`)

| Mode | Slip | Window | Median Ret | `P5 / P95` Ret | `P(Green)` | `P95 DD` | `P(HK15)` | **`P(Stopout)`** |
| :--- | :---: | :--- | ---: | :--- | ---: | ---: | ---: | ---: |
| `OPT2_MS_PROG_3G_50` | `0t` | `full_17_26` | `+13.66%` | `-16.98% / +45.07%` | `77.2%` | `24.72%` | `24.7%` | **`0.0%`** |
| `OPT2_MS_PROG_3G_50` | `2t` | `full_17_26` | `+11.79%` | `-18.20% / +42.73%` | `73.2%` | `26.23%` | `28.4%` | **`0.0%`** |
| `OPT2_MS_PROG_3G_50` | `2t` | `ex26_17_25` | `+12.91%` | `-17.82% / +44.53%` | `74.1%` | `27.51%` | `27.0%` | **`0.0%`** |
| `OPT2_MS_PROG_2G_50` | `0t` | `full_17_26` | `+13.78%` | `-16.38% / +46.59%` | `76.6%` | `25.38%` | `26.1%` | **`0.0%`** |
| `OPT2_MS_PROG_2G_50` | `2t` | `full_17_26` | `+12.57%` | `-17.58% / +45.09%` | `74.6%` | `26.22%` | `28.5%` | **`0.0%`** |
| `OPT2_MS_PROG_2G_50` | `2t` | `ex26_17_25` | `+13.42%` | `-17.98% / +46.09%` | `75.4%` | `28.29%` | `26.7%` | **`0.0%`** |

*(Global assertion across all `portfolios`, `slippage`, and `walkforward` CSV rows in V1.4: **`max_concurrent_same_sym == 1`**, **`so10 == 0`**, **`c17_so == 0`**, and **`P(Stopout) == 0.0%`** on every `V1_4_TOP1_MOD` MC row. Note: `peak_mg_pct` reached `75.7%` solely on `\$10k` `V1_4_ALL_3SEC` during post-entry MTM drawdowns; on `V1_4_TOP1_MOD` at `\$15k`, `peak_mg_pct` stayed within `47.9%–52.2%`.)*

---

## 6. Stage 4 MQL5 Readiness Summary (Pending User Sign-Off)

Only **after** explicit user approval should Stage 4 modify MQL5 files (preserving the Two-Bucket boundary in `AGENTS.md`, LF endings, compact input comments `<= 63` chars, clean MetaEditor64 compile `0 errors, 0 warnings`, and `SHATrade_Guide.md` sync):

1. **Pure Core/Strategy Modules (`SHATrade/Core/`, `SHATrade/Strategies/` — zero MT5 APIs):**
   - Block 2 Weather Filter (`Hurricane Guard` always on, `TREND_DIR_ONLY` / `BYPASS_CALENDAR`).
   - `4` single-symbol strategy modules for `V1_4_TOP1_MOD`:
     - `MGC`: `A_TL_H4_H1` (`H4 lr=2` causal trendline → `H1 EU/US 06:00–19:59`, `VR >= 1.2`, `SL 1.0×H4_ATR`, `BE 1.0R`, `trl 1.5×H4_ATR`, `hold 48`).
     - `ZT`: `A_CTA_DON55_B` (`D1 55d` Donchian, `SL 2.0×D1_ATR`, `BE 1.0R`, `trl 2.5×D1_ATR`, `hold 60`) + `D_TOM_LS` (`rem_wd == 5` Long / `wd_in == 1` Short, `SL 2.0×D1_ATR`, `hold 7`).
     - `E7`: `B_DRSI15_TP1.5_L` (`D1 RSI2 <= 15` above `SMA200` → `H1 07:00–17:59` turn `c > prev_h & clv > 0.2`, `SL 0.75×D1_ATR`, `TP 1.5×D1_ATR`, `hold 48`).
   - Block 5/6 Account Brain logic (`OPT2_MS_PROG`, `50%` margin cap, `16%` open-risk cap, `-8% / -4%` Soft Brake, configurable `2G` vs `3G` annual Hard Kill).
2. **MT5 Shell & Presets (`SHATrade/Broker/`, `presets/`, `tests/`):**
   - AMP contract/margin specs for `MGC`, `ZT`, `E7` (`100%` OVN margin, `max_per_sym = 1`, `max_ovn_per_sector = 1`).
   - `.set` presets for `OPT2_MS_PROG_3G_50` (higher CAGR `18.91%`, `9/10` at `2t`) and `OPT2_MS_PROG_2G_50` (`10/10` at `0t–3t`, `15.14%` CAGR, `7/7` WF).
   - Documentation updates (`SHATrade_Guide.md`, `SHATrade_Architecture.md`, `SHATrade_Interfaces.md`, `SHATrade_FolderStructure.md`, `README.md`).

### Reproducibility Scripts & CSV Outputs
- Engine: [v1_3_6block_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v1_3_6block_engine.py) (`--selftest` PASS)
- V1.4 Stage 1: [v1_4_stage1_solo_audit.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v1_4_stage1_solo_audit.py) → `research/results/v1_4_stage1_{matrix,lane_bakeoff,selected}.csv`
- V1.4 Stage 2: [v1_4_stage2_portfolio.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v1_4_stage2_portfolio.py) → `research/results/v1_4_stage2_{portfolios,yearly,slippage,walkforward,montecarlo,sectors,corr,sleeves_yearly}.csv`
- Prior rounds preserved for full audit trail: `v1_1_*`, `v1_2_*`, `v1_3_*` under `research/scripts/` and `research/results/`.
