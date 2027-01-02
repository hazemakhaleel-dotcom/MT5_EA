# SHATrade V2.3 — Strategy Validation & Stage 3 Sign-Off Report

**Branch:** `research/v2.3-blueprint` (branched from `research/v1-6block-blueprint` at `eba895a`; **zero edits** to `SHATrade/`, `presets/`, `tests/`, `research/scripts/mt5_parity_engine.py`, `research/scripts/mt5_parity_core.cpp`, `research/scripts/libmt5parity.so`, or the Google Doc)  
**Specification:** [SHATrade Strategy Design — Live Brainstorming & Decisions](https://docs.google.com/document/d/1Rd4ushWVHh-0I_mAs_XygmO7HeuIdHobIWHE4_YTJWg/edit) (**Section 13 Locked V2.3 Plan** + **Section 13.5 V2.3a Pre-Start Clarifications**)  
**Test Window:** `2016-08-01 .. 2026-12-30` (`2016` partial warmup kept separate; `2017–2026` = `10` full independent calendar years)  
**Firewall & Causality:** Strict H1-only (`2016–2021`) selection and ranking; single-shot untouched H2 (`2022–2026`) OOS evaluation; `ZoneInfo("America/Chicago")` scheduling; absolute price / ATR-multiple signal bands (zero `%` of back-adjusted price); 100% single-symbol self-contained charts (zero cross-symbol indicator reads)

> [!CAUTION]
> **HARD STOP AT STAGE 3 — DO NOT PROMOTE TO MQL5 YET:** Per Section 13.4 Step 4, zero files under `SHATrade/`, `presets/`, or `tests/` have been modified. The locked pre-H2 portfolio **`V2_3_OFFICIAL_4SEC`** passed **9 of 11 Hard Gates** and **failed 2 Hard Gates** at the primary `\$15,000` (`2t` stop-slippage) bar: median staggered CAGR (**`8.52%` vs `>= 15.0%`**) and Fresh-Year Monte Carlo `P(Green)` (**`73.7%` full / `74.7%` ex-2026 vs `>= 75.0%`**). It is ultra-resilient (`0.0%` stop-out rate across every test, near-zero sleeve correlations, `4/4` sleeves profitable in untouched H2), but under-deploys capital under the locked `1.75%` target risk and `3%/5%` hard stop caps.

---

## 1. Executive Verdict & Locked Option 1 Portfolio

Under the pre-H2 **Option 1** lock (zero H2 peeking):

- **Official Single Portfolio:** **`V2_3_OFFICIAL_4SEC`** (`4` uncorrelated sectors, `4` two-sided self-contained sleeves, `1` sleeve per symbol, all `mod_rank = 1`):
  - **Slow Lane (OVN):** `MGC_A_TL_H4H1_B` (`GCE/10`, Metals), `ZT_A_CTA_DON55_B` (`TUA`, Rates), `M6E_B_DKELT15_B` (`M6E`, FX).
  - **Fast Lane (Day, M1-exact flat `<= 12:55 p.m. CT` / `11:55 a.m. CT` early closes):** `ZME_F3_CBOT_RTH_K10` (`ZME`, Grains/Ags) — granted an explicit pre-H2 `0.13%` C2R tolerance (`12.13%` vs `12.00%`; strict `h1_pass` remains `0` in [v2_3_step2_h1_matrix.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_h1_matrix.csv); evaluated at full `2t`/`3t` slippage).
- **Explicit Pre-H2 Exclusions:**
  - **`ZT_D_TOM_LS`** remained **excluded** strictly per the H1 Slow gate (`PF_2t = 1.148 < 1.20`, `exBest = -\$109.76 <= 0`, `t-stat = 0.510 < 0.80`).
  - **`ZSE_F1_PVT_MACRO_HUR`** was **not** run as a competing H2 portfolio (preserving single-shot OOS purity and 100% single-symbol MQL5 independence).

### 1.1 Hard Pass/Fail Gates Scorecard (`\$15,000` Primary unless noted)

| # | Hard Gate (Section 13.3) | Threshold | `\$15,000` Primary Result | `\$12,500` Floor Note | Status |
| :---: | :--- | :--- | :--- | :--- | :---: |
| 1 | Median staggered CAGR (`2t`) | `>= 15.0%` | **`8.52%`** (`0t`: `10.79%`; `2017-01` run: `9.29%`) | `10.59%` (`0t`: `12.20%`) | **FAIL** |
| 2 | 6 staggered starts within `±15%` of median CAGR (`2t`) | `6/6` in band, `0 SO` | **`6/6` in band** (`-1.82%` to `+11.20%`), **`0 SO`**, `0` emerg trips | `6/6` in band (`-3.02%` to `+10.20%`), `0 SO` | **PASS** |
| 3 | Max compounded drawdown (`2t`, 6 staggered starts) | `<= 25.0%` | **`19.74%–21.87%`** (note: `2022` multi-regime hit `26.98%`) | `20.87%–22.01%` (`2020` multi-regime hit `25.57%`) | **PASS** |
| 4 | 4 multi-regime starts (`2018/2019/2020/2022`, `2t`) | All CAGR `> 0%`, `0 SO` | **`+7.94%`, `+11.04%`, `+9.42%`, `+9.97%`**, all **`0 SO`** | `2020` was `-1.02%` (`0 SO`) | **PASS** |
| 5 | Fresh-deposit years green at `2t` (`2017–2026`) | `>= 8/10` | **`8/10`** (red: `2021 -0.16%`, `2023 -12.33%`) | **`9/10`** (red: `2023 -15.09%`) | **PASS** |
| 6 | Fresh-deposit years green at `0t` (`2017–2026`) | `>= 9/10` | **`9/10`** (red: `2023 -11.42%`) | **`9/10`** (red: `2023 -12.66%`) | **PASS** |
| 7 | Fresh-Year MC `P(Green)` (`2t`, 1,000 trials) | `>= 75.0%` | **`73.7%`** (`full_17_26`) / **`74.7%`** (`ex26_17_25`) (`0t`: `78.9%`/`79.9%`) | `69.7%` / `70.4%` (`0t`: `73.6%`/`74.0%`) | **FAIL** |
| 8 | Fresh-Year MC `P(SO)` (`0t` & `2t`, full & ex-2026) | `= 0.0%` | **`0.0%`** across all 4 `\$15k` runs | **`0.0%`** across all 4 `\$12.5k` runs | **PASS** |
| 9 | Stressed `3t` stop-slippage survival | `PF >= 1.20`, `0 SO` | **`PF 1.308`** (`H2 1.247`), `8/10` grn, **`0 SO`** | `PF 1.336` (`H2 1.328`), `9/10` grn, `0 SO` | **PASS** |
| 10 | Crisis Margin Stress (`1.25x` OVN + `2.0x` Fast Day) | `0 SO` | **`0 SO`** comp & FY (`cond_highvol` & `full_10y`; peak mg `49.0%–50.5%`) | **`0 SO`** comp & FY (peak mg `49.9%–50.8%`) | **PASS** |
| 11 | Sector cap, short activity & netting safety | Max sector `<= 50%`, `>= 2` shorting, `max_same_sym == 1` | Comp: max **`43.1%`** (Rates); FY: max **`45.7%`** (Metals); **`4/4`** actively short (`3/4` comp / `2/4` FY net `> 0`); **`max_same_sym = 1`** | Comp: max `37.8%`; FY: max `33.5%`; `max_same_sym = 1` | **PASS** |

*Hard Gates Summary:* **`9/11 PASS`, `2/11 FAIL`** (`#1` staggered CAGR `-6.48%` below gate; `#7` MC `P(Green)` `-1.3%` full / `-0.3%` ex-2026 below gate).

### 1.2 Stretch Targets (`\$15,000`, `2t`)

| Stretch Target | Threshold | Observed | Status |
| :--- | :--- | :--- | :---: |
| Median staggered CAGR | `>= 18.0%` | `8.52%` | **MISS** |
| Fresh-deposit years green | `10/10` | `8/10` (`9/10` at `0t` & `\$12.5k 2t`) | **MISS** |
| Fresh-Year MC `P(Green)` | `>= 80.0%` | `73.7%` full / `74.7%` ex-2026 (`0t`: `78.9%`/`79.9%`) | **MISS** |

### 1.3 Why CAGR Stopped at `8.52%–9.29%` (Key Diagnosis)

`V2_3_OFFICIAL_4SEC` is structurally clean (`0.0%` stop-out probability, `-0.030` to `+0.018` daily P&L correlations, all 4 sleeves positive in untouched H2), but **capital is heavily underutilized**:
- Only **`62.6 trades/yr`** (`1.02–2.01` avg contracts) vs the typical `100–180 trades/yr` target because `ZT_D_TOM_LS` was excluded and only 1 Ag Fast sleeve (`ZME_F3`) survived H1.
- Under the locked `target_risk_pct = 1.75%` and hard single-trade stop caps (`5.0%` Slow / `3.0%` Fast), rising 2022–2026 volatility (`MGC` stops up to `\$1,020`, `ZT` up to `\$958`, `ZME` up to `\$795`) dropped `avg_qty` to `1.02–1.07` in `2025–2026` and left peak margin utilization at just **`27.0%–33.0%`** in `2025–2026`.
- For reference only (different design/gates), V1.4 `TOP1_MOD` `OPT2_MS_PROG_3G_50` on `\$15k 2t` achieved `18.91%` CAGR (`22.04%` cDD, `9/10` green, `PF 1.410`), though V1.4 used a different symbol/sleeve set and progressive milestone sizing rather than V2.3's strict `1.75%` 3-Zone sizing.

---

## 2. Step 1 — AMP MT5 Data Export, Liquidity Gate & Stop/Roll Audits

Data exported via headless AMP MT5 (`ProbeSpecsV23.mq5`, `ExportV23.mq5`, compiled `0 errors, 0 warnings`) and built with `build_dataset_v23.cpp` (`outliers = 0` on all completed roots). Source CSVs: [v2_3_step1_liquidity_specs.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step1_liquidity_specs.csv), [v2_3_step1_mgc_parity.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step1_mgc_parity.csv), [v2_3_step1_atr_stops.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step1_atr_stops.csv), [v2_3_step1_tua_roll_audit.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step1_tua_roll_audit.csv).

### 2.1 Liquidity Gate & Live AMP Official Margins

| Root | Label | Sector | AMP OVN / Day Margin | MT5 Day | RT Fee | MaxSp | M1 Bars | `med_daily_rv` (H1 / H2) | `med_sp` | Gate |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | :--- | :---: | :---: |
| `GCE` | `MGC(GCE/10)` | Metals | `\$2,428` / `\$607` | `\$6,068`* | `\$1.50` | `10t` | `2,686,255` | `108,068` (`2,178` / `137,672.5`) | `1.0t` | **PASS** |
| `MGC` | `MGC` (native) | Metals | `\$2,428` / `\$607` | `\$607` | `\$1.50` | `10t` | `3,006,652` | `34,455` (`4,103` / `70,908.5`) | `1.0t` | **PASS** |
| `TUA` | `ZT` | Rates | `\$1,320` / `\$330` | `\$330` | `\$4.50` | `3t` | `2,719,324` | `337,313` (`246,154.5` / `529,847`) | `1.0t` | **PASS** |
| `ZSE` | `ZS` | Grains | `\$2,530` / `\$759` | `\$759` | `\$4.50` | `4t` | `2,340,427` | `68,753.5` (`57,666` / `77,994`) | `1.0t` | **PASS** |
| `ZLE` | `ZL` | Grains | `\$2,310` / `\$693` | `\$693` | `\$4.50` | `4t` | `2,274,921` | `40,068` (`35,892` / `45,012`) | `1.0t` | **PASS** |
| `ZWA` | `ZW` | Grains | `\$2,255` / `\$676.50` | `\$676` | `\$4.50` | `4t` | `2,108,418` | `40,610` (`39,519` / `41,511`) | `1.0t` | **PASS** |
| `ZME` | `ZM` | Grains | `\$1,705` / `\$511.50` | `\$511` | `\$4.50` | `4t` | `2,063,704` | `34,059` (`29,538` / `39,576`) | `1.0t` | **PASS** |
| `M6E` | `M6E` | FX | **`\$231` / `\$57.75`**† | `\$57` | `\$1.50` | `3t` | `3,003,886` | `15,603` (`11,541` / `20,945`) | `1.0t` | **PASS** |
| `M6A` | `M6A` | FX | **`\$193` / `\$48.25`**† | `\$48` | `\$1.50` | `3t` | `2,432,600` | `5,690.5` (`4,228` / `8,677`) | `1.0t` | **PASS** |
| `M6B` | `M6B` | FX | `\$187` / `\$46.75` | `\$46` | `\$1.50` | `3t` | `1,507,714` | `2,553` (`2,014` / `3,089`) | `1.0t` | **PASS** |
| `XC` | `XC` (mini-corn) | Grains | `\$242` / `\$72.60` | `\$72` | `\$2.00` | `4t` | `495,885` | `1,017` (`1,284` / `961.5`) | `1.0t` | **DROP** (`rv < 2,000`) |
| `XB` | `XK(XB)` (mini-soy) | Grains | `\$506` / `\$151.80` | `\$151` | `\$2.00` | `4t` | `353,322` | `1,465.5` (`1,461` / `1,468`) | `2.0t` hist / `3t` live | **DROP** (`rv < 2,000`, live `3t`) |
| `XW` | `XW` (mini-wheat) | Grains | — | — | — | — | `NO_M1_DATA` | — | `3t` live / `4t` cur | **DROP** (live `sp > 2t`) |

*\*`GCE` MT5 Day margin is for full `100 oz` `GCE`; `GCE/10` proxy uses `MGC` `10 oz` margin (`\$2,428 / \$607`).*  
*†Updated from design doc estimates (`M6E`: `\$210/\$52.50`; `M6A`: `\$145/\$36.25`) to live AMP published schedule + MT5 probe.*  
*Note:* `XB` export stopped after `2024-05-10` (23 contracts) once historical volume (`1,465.5 < 2,000`) and live `XBH27` spread (`3t`) already failed the gate.

### 2.2 Native `MGC` vs `GCE/10` Parity & `TUA` Pre-FND Roll Audit

- **Native `MGC` vs `GCE/10`:** Over `57,702` overlapping H1 bars (`2016-08-01 .. 2026-12-24`), `h1_price_diff_corr = 0.99138` (`2025+` median abs diff `2.0`, p95 `5.1`). On untouched `MGCZ26` vs `GCEZ26` M1 bars, `untouched_m1_diff_corr = 0.95238`, median abs diff **`0.1` (`1 tick`)**.
- **`TUA` Untouched Pre-FND `D_TOM_LS` Roll Audit:** All **`41/41`** quarterly Panama volume rolls fell inside `D_TOM_LS` holding windows. Across `240` trades (`2017–2026`, `1×`):
  - Continuous Panama `TUA`: `0t` **`+\$8,498.39` (`PF 1.295`)**, `2t` **`+\$7,842.14` (`PF 1.266`)**.
  - Untouched pre-FND `contracts/TUA/`: `0t` **`+\$9,061.04` (`PF 1.312`)**, `2t` **`+\$8,451.66` (`PF 1.285`)** (`+\$562.65` better at `0t`).

### 2.3 Key Stop-Dollar Percentiles (`P50 / P90`, 2016–2026 vs H1) & `2t` Cost-to-Risk

| Label | TF / Mult | All-10y `P50 / P90` | H1 `P50 / P90` | H2 `P50` | `cost_2t` | `C2R_2t` (H1) | `<= 12%`? |
| :--- | :--- | :--- | :--- | ---: | ---: | ---: | :---: |
| `MGC(GCE/10)` | `H1 / 1.5x` | `\$65.46 / \$240.82` | `\$41.60 / \$86.42` | `\$95.36` | `\$4.50` | `10.82%` | Yes |
| `MGC(GCE/10)` | `H4 / 1.5x` | `\$129.38 / \$469.95` | `\$81.48 / \$168.21` | `\$185.70` | `\$4.50` | `5.52%` | Yes |
| `ZT` (`TUA`) | `D1 / 2.0x` | `\$413.43 / \$851.67` | `\$264.04 / \$454.70` | `\$621.63` | `\$27.94` | `10.58%` | Yes |
| `ZT` (`TUA`) | `H1 / 1.5x` | `\$61.74 / \$129.04` | `\$44.68 / \$77.88` | `\$88.67` | `\$27.94` | `62.52%` | No |
| `M6E` | `H1 / 1.5x` | `\$24.71 / \$38.41` | `\$24.38 / \$36.34` | `\$25.09` | `\$5.25` | `21.53%` | No (routed Slow) |
| `M6E` | `D1 / 1.25x` | `\$96.96 / \$137.08` | `\$94.25 / \$125.87` | `\$100.74` | `\$5.25` | `5.57%` | Yes |
| `M6A` | `H1 / 1.5x` | `\$16.87 / \$25.86` | `\$16.69 / \$24.28` | `\$17.10` | `\$4.50` | `26.97%` | No (routed Slow) |
| `M6B` | `H1 / 1.5x` | `\$15.49 / \$24.34` | `\$16.00 / \$24.74` | `\$14.88` | `\$3.38` | `21.09%` | No (routed Slow) |
| `ZSE` (`ZS`) | `H1 / 1.5x` | `\$269.96 / \$500.21` | `\$219.92 / \$417.93` | `\$309.76` | `\$42.00` | `19.10%` | No |
| `ZLE` (`ZL`) | `H1 / 1.5x` | `\$200.40 / \$393.71` | `\$107.92 / \$309.84` | `\$271.39` | `\$22.50` | `20.85%` | No |
| `ZWA` (`ZW`) | `H1 / 1.5x` | `\$216.96 / \$405.79` | `\$172.00 / \$307.96` | `\$261.25` | `\$42.00` | `24.42%` | No |
| `ZME` (`ZM`) | `H1 / 1.5x` | `\$196.64 / \$341.87` | `\$163.16 / \$294.91` | `\$233.91` | `\$34.50` | `21.15%` | No (F3 trade SL=`\$284.50`, `C2R=12.13%`) |

---

## 3. Step 2 — H1-Only Selection Firewall & Phase 2B Audits

Engine: [v2_3_parity_core.cpp](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v2_3_parity_core.cpp) (`libv23parity.so`) + [v2_3_6block_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/v2_3_6block_engine.py) (`--selftest` PASS). Source CSVs: [v2_3_step2_zs_ablation_h1.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_zs_ablation_h1.csv), [v2_3_step2_h1_matrix.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_h1_matrix.csv), [v2_3_step2_frozen_selection.json](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_frozen_selection.json), [v2_3_step2_param_stability.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_param_stability.csv), [v2_3_step2_untouched_holdout.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_untouched_holdout.csv), [v2_3_step2_tail_wasde_audit.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step2_tail_wasde_audit.csv).

### 3.1 Phase 17 `ZS:P1_PVT_SWITCH_H1` 1:1 Macro Ablation (H1 Only)

| Variant | `tr_h1` | `PF 0t / 2t` | `net_h1_2t` | `grn/5` | `exBest_2t` | `t-stat` | `C2R_2t` | Strict Gate |
| :--- | :---: | :--- | ---: | :---: | ---: | ---: | ---: | :---: |
| `ZSE_F1_PVT_MACRO_RAW` | `340` | `1.269 / 1.173` | `+\$6,215.50` | `4/5` | `+\$4,545.00` | `1.036` | `18.30%` | FAIL (`C2R`) |
| `ZSE_F1_PVT_MACRO_HUR` | `289` | `1.464 / 1.358` | `+\$10,107.50` | `4/5` | `+\$8,437.00` | `1.800` | `18.30%` | FAIL (`C2R`; excluded per Option 1) |
| `ZSE_F1_PVT_SELF_RAW` | `466` | `1.100 / 1.020` | `+\$1,017.00` | `3/5` | `-\$653.50` | `0.151` | `18.30%` | FAIL (`PF, exBest, t, C2R`) |
| `ZSE_F1_PVT_SELF_HUR` | `411` | `1.220 / 1.133` | `+\$5,739.50` | `4/5` | `+\$4,069.00` | `0.903` | `19.35%` | FAIL (`PF, C2R`) |

Removing the cross-symbol `0.15` `TUA+EEU` macro factor weakened `ZS` H1 PF from `1.358` to `1.133` (with Hurricane Guard), proving the cross-symbol factor was carrying a substantial share of the old Phase 17 edge.

### 3.2 Selected vs Notable Excluded Candidates (Strict H1 Gate Audit)

| Candidate | Lane | `tr_h1` | `PF_H1 (2t)` | `grn/5` | `exBest_2t` | `t-stat` | `C2R_2t` | Disposition / Failure Reason |
| :--- | :--- | :---: | :---: | :---: | ---: | ---: | ---: | :--- |
| **`MGC_A_TL_H4H1_B`** | Slow | `160` | **`1.236`** | `3/5` | `+\$519.50` | `0.857` | `8.26%` | **LOCKED** (`h1_pass = 1`) |
| **`ZT_A_CTA_DON55_B`** | Slow | `30` | **`1.568`** | `4/5` | `+\$1,217.71` | `0.945` | `9.91%` | **LOCKED** (`h1_pass = 1`) |
| **`M6E_B_DKELT15_B`** *(untouched)* | Slow | `40` | **`1.675`** | `4/5` | `+\$866.50` | `1.413` | `6.16%` | **LOCKED** (`h1_pass = 1`) |
| **`ZME_F3_CBOT_RTH_K10`** *(untouched)* | Fast | `184` | **`1.244`** | `4/5` | `+\$2,566.50` | `1.018` | `12.13%` | **LOCKED** (Option 1 `+0.13%` C2R tolerance; strict CSV `h1_pass = 0`) |
| `ZT_D_TOM_LS` | Slow | `128` | `1.148` | `4/5` | `-\$109.76` | `0.510` | `10.56%` | **EXCLUDED** (`PF < 1.20`, `exBest <= 0`, `t < 0.80`) |
| `MGC_S2_TRL_B` | Slow | `44` | `1.512` | `2/5` | `+\$178.50` | `0.852` | `4.46%` | **EXCLUDED** (`grn = 2/5 < 3/5`) |
| `M6B_B_DKELT15_B` | Slow | `49` | `1.283` | `3/5` | `+\$317.38` | `0.757` | `4.94%` | **EXCLUDED** (`t = 0.757 < 0.80`) |
| `M6A` (4 Slow FX) | Slow | `15–63` | `0.486–0.854` | `0–2/5` | neg | neg | `4.4–13.4%` | **EXCLUDED** (negative expectancy across all 4) |
| `M6E/M6A/M6B` (6 `F2_ZARA`) | Fast | `313–479` | `0.614–0.764` | `0–1/5` | neg | neg | `16.7–24.3%` | **EXCLUDED** (failed PF & C2R; routed FX to Slow) |
| `ZSE_F3_CBOT_RTH_K10` | Fast | `173` | `1.085` | `3/5` | `+\$613.50` | `0.404` | `10.71%` | **EXCLUDED** (`PF < 1.15`, `t < 0.80`) |
| `ZLE_F3_CBOT_RTH_K10` | Fast | `174` | `0.680` | `1/5` | neg | `-1.636` | `12.20%` | **EXCLUDED** (`PF, grn, t, C2R`) |
| `ZWA_F3_CBOT_RTH_K10` | Fast | `161` | `0.571` | `2/5` | neg | `-2.710` | `13.79%` | **EXCLUDED** (`PF, grn, t, C2R`) |

### 3.3 Locked 4 Sleeves — H1 vs Single-Shot Untouched H2 (`2t`, 1-Contract Standalone)

| Sleeve | H1 (`2016–2021`) | H2 (`2022–2026`, OOS) | Full (`2016–2026`, `2t`) | `H1 med_sl` | `2017–2026` Grn Yrs (`H1 / H2`) |
| :--- | :--- | :--- | :--- | ---: | :---: |
| `MGC_A_TL_H4H1_B` | `160 tr`, `PF 1.236`, `+\$1,253.00` | **`148 tr`, `PF 1.232`, `+\$2,936.00`** | `308 tr`, `PF 1.233`, `+\$4,189.00` | `\$54.50` | `6/10` (`3/5` / `3/5`) |
| `ZT_A_CTA_DON55_B` | `30 tr`, `PF 1.568`, `+\$2,486.65` | **`34 tr`, `PF 1.667`, `+\$6,847.00`** | `64 tr`, `PF 1.637`, `+\$9,333.65` | `\$281.86` | `6/10` (`3/5` / `3/5`) |
| `M6E_B_DKELT15_B` | `40 tr`, `PF 1.675`, `+\$1,123.75` | **`37 tr`, `PF 1.101`, `+\$248.25`** | `77 tr`, `PF 1.332`, `+\$1,372.00` | `\$85.25` | `6/10` (`4/5` / `2/5`) |
| `ZME_F3_CBOT_RTH_K10` | `184 tr`, `PF 1.244`, `+\$3,872.00` | **`156 tr`, `PF 1.166`, `+\$3,148.00`** | `340 tr`, `PF 1.201`, `+\$7,020.00` | `\$284.50` | `7/10` (`4/5` / `3/5`) |

*Note:* Standalone `ZT_A_CTA_DON55_B` counts `64` trades in `v2_3_step2_param_stability.csv` (one continuous `2016–2026` simulation) vs `68` in `v2_3_step3_sleeves_yearly.csv` (`2017–2026` independent calendar-year slices where trades reset/close at each year-end). All 4 sleeves stayed **positive in untouched H2 at `2t`**.

### 3.4 `±20%` Parameter Stability & Tail/WASDE Audit

- **Parameter Neighborhood (`20` runs = `4` base + `16` `±20%` perturbations):** **`20/20`** profitable over full 10y (`PF_full_2t = 1.132–1.941`), **`19/20`** profitable in untouched H2. Only `M6E_B_DKELT15_B` at `kelt_m = 1.2` dipped in H2 (`PF 0.860`, `-\$529.50`, though full-10y remained `1.307`, `+\$1,868.25`). All 5 `ZME_F3` variants stayed profitable in both H1 and H2 (`H2 PF 1.053–1.251`, `full PF 1.143–1.211`).
- **Worst-5 Gap & `11:00 a.m. CT` WASDE Audit (`20` worst trades across 4 sleeves):**
  - **`0/20`** trades occurred inside the monthly WASDE `10:45–11:30 a.m. CT` window (`wasde_flag = 0`).
  - Worst single-trade R-multiple across the entire 10-year sample was **`-1.028R`** (`ZME` `2021-06-18` `-\$734.50` on `\$714.50` risk; `ZME` `2022-02-03` `-\$724.50` on `\$704.50` risk). Zero gap blowouts occurred. High-vol 2022–2026 initial stops (up to `\$1,019.50` `MGC`, `\$957.62` `ZT`, `\$794.50` `ZME`) are automatically filtered by Block 6's `5%/3%` single-trade stop cap at `\$15k`.
- **Untouched-Symbol Holdout Observation:** Among the 3 untouched Ags (`ZLE`, `ZWA`, `ZME`), `ZWA_F3` surged in H2 (`PF 1.341`, `5/5` H2 green) after failing H1 (`0.571`), `ZLE_F3` recovered near flat (`0.971`), and `M6E_S2_TRL_B` flipped positive in H2 (`1.334`) after failing H1 (`0.671`). All were left frozen out of `V2_3_OFFICIAL_4SEC` strictly per the H1 firewall.

---

## 4. Step 3 — Shared-Account Validation (`V2_3_OFFICIAL_4SEC`)

Source CSVs: [v2_3_step3_portfolios.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_portfolios.csv), [v2_3_step3_slippage_ladder.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_slippage_ladder.csv), [v2_3_step3_yearly.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_yearly.csv), [v2_3_step3_staggered.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_staggered.csv), [v2_3_step3_multiregime.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_multiregime.csv), [v2_3_step3_crisis_margin.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_crisis_margin.csv), [v2_3_step3_walkforward.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_walkforward.csv), [v2_3_step3_montecarlo.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_montecarlo.csv), [v2_3_step3_sectors.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_sectors.csv), [v2_3_step3_corr.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_corr.csv).

### 4.1 Slippage Ladder (`\$15k` Primary / `\$12.5k` Floor / `\$10k` Stress Only)

| Deposit | Slip | `tr_17_26` (`L / S`) | `avg_qty` | `PF Full` (`H1 / H2`) | `FY Gain` (`ex-26`) | `grn/10` | `COMP Final` (`CAGR / cDD`) | `SO` |
| ---: | :---: | :--- | :---: | :--- | :--- | :---: | :--- | :---: |
| **`\$15,000`** | `0t` | `662` (`263 / 399`) | `1.79` | `1.370` (`1.495 / 1.294`) | `+157.08%` (`+149.94%`) | `9/10` | `\$43,519.89` (`11.26% / 17.64%`) | `0` |
| **`\$15,000`** | `1t` | `628` (`255 / 373`) | `1.66` | `1.340` (`1.473 / 1.245`) | `+141.19%` (`+134.93%`) | `9/10` | `\$38,764.26` (`9.98% / 18.62%`) | `0` |
| **`\$15,000`** | **`2t`** | **`625` (`254 / 371`)** | **`1.63`** | **`1.307` (`1.437 / 1.214`)** | **`+126.60%` (`+121.21%`)** | **`8/10`** | **`\$36,387.39` (`9.29% / 19.74%`)** | **`0`** |
| **`\$15,000`** | `3t` | `597` (`233 / 364`) | `1.58` | `1.308` (`1.396 / 1.247`) | `+114.55%` (`+110.04%`) | `8/10` | `\$34,483.39` (`8.70% / 20.92%`) | `0` |
| `\$12,500` | `0t` | `654` (`260 / 394`) | `1.64` | `1.383` (`1.412 / 1.368`) | `+118.69%` (`+109.10%`) | `9/10` | `\$39,855.04` (`12.32% / 20.11%`) | `0` |
| `\$12,500` | `1t` | `587` (`227 / 360`) | `1.49` | `1.346` (`1.388 / 1.318`) | `+109.43%` (`+100.89%`) | `9/10` | `\$32,644.79` (`10.10% / 21.51%`) | `0` |
| `\$12,500` | `2t` | `613` (`237 / 376`) | `1.55` | `1.342` (`1.357 / 1.335`) | `+99.57%` (`+92.07%`) | `9/10` | `\$34,632.04` (`10.75% / 20.91%`) | `0` |
| `\$12,500` | `3t` | `563` (`220 / 343`) | `1.43` | `1.336` (`1.349 / 1.328`) | `+101.98%` (`+95.52%`) | `9/10` | `\$31,304.79` (`9.64% / 21.48%`) | `0` |
| `\$10,000` | `0t` | `632` (`247 / 385`) | `1.53` | `1.391` (`1.516 / 1.326`) | `+118.76%` (`+104.29%`) | `9/10` | `\$35,434.04` (`13.51% / 21.31%`) | `0` |
| `\$10,000` | `1t` | `578` (`226 / 352`) | `1.39` | `1.389` (`1.488 / 1.327`) | `+109.99%` (`+96.54%`) | `9/10` | `\$31,672.66` (`12.25% / 22.13%`) | `0` |
| `\$10,000` | `2t` | `619` (`241 / 378`) | `1.49` | `1.384` (`1.480 / 1.335`) | `+103.53%` (`+89.66%`) | `8/10` | `\$34,530.29` (`13.22% / 21.30%`) | `0` |
| `\$10,000` | `3t` | `563` (`224 / 339`) | `1.35` | `1.360` (`1.453 / 1.301`) | `+95.39%` (`+82.54%`) | `8/10` | `\$29,755.66` (`11.55% / 22.67%`) | `0` |

*Notes:* `max_concurrent_same_sym = 1` on `100%` of rows; `peak_mg_pct` in [v2_3_step3_portfolios.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_portfolios.csv) occasionally ticked slightly above `50.0%` (`50.3%` at `\$15k 2t`; `53.0%` at `\$12.5k 0t`) from intraday MTM equity dips on positions entered below `50.0%`. `dflat_pct` = `22.6%–33.7%`.

### 4.2 Fresh-Deposit Yearly Returns (`2016` Partial Warmup + `2017–2026`)

| Year | `\$15k, 0t` (tr / PF / DD) | `\$15k, 2t` (tr / PF / DD) | `\$12.5k, 2t` (tr / PF / DD) | `\$15k 2t` SB / DK / SO |
| :---: | :--- | :--- | :--- | :---: |
| *2016\** | `-7.22%` (`16` / `0.502` / `8.83%`) | `-8.05%` (`16` / `0.468` / `8.99%`) | `-6.03%` (`16` / `0.562` / `8.92%`) | `1 / 0 / 0` |
| **2017** | `+27.90%` (`80` / `1.991` / `5.33%`) | **`+26.35%`** (`80` / `1.902` / `5.58%`) | `+23.94%` (`76` / `1.791` / `9.12%`) | `0 / 0 / 0` |
| **2018** | `+7.28%` (`72` / `1.199` / `8.49%`) | **`+4.26%`** (`72` / `1.110` / `9.28%`) | `+0.22%` (`69` / `1.005` / `10.24%`) | `0 / 0 / 0` |
| **2019** | `+22.53%` (`77` / `1.630` / `8.73%`) | **`+20.62%`** (`77` / `1.557` / `9.42%`) | `+23.50%` (`77` / `1.558` / `10.50%`) | `1 / 0 / 0` |
| **2020** | `+30.95%` (`76` / `1.676` / `10.78%`) | **`+23.93%`** (`75` / `1.519` / `11.68%`) | `+4.09%` (`65` / `1.089` / `11.38%`) | `1 / 0 / 0` |
| **2021** | `+9.84%` (`56` / `1.313` / `11.22%`) | **`-0.16%`** (`50` / `0.994` / `12.18%`) | `+12.62%` (`48` / `1.458` / `10.78%`) | `1 / 0 / 0` |
| **2022** | `+23.91%` (`43` / `1.651` / `12.16%`) | **`+23.23%`** (`43` / `1.633` / `11.93%`) | `+11.24%` (`37` / `1.457` / `10.23%`) | `1 / 0 / 0` |
| **2023** | `-11.42%` (`49` / `0.732` / `24.16%`) | **`-12.33%`** (`49` / `0.714` / `24.72%`) | `-15.09%` (`40` / `0.459` / `18.70%`) | `1 / 0 / 0` |
| **2024** | `+28.42%` (`65` / `1.632` / `11.46%`) | **`+26.27%`** (`64` / `1.571` / `12.07%`) | `+18.90%` (`57` / `1.407` / `12.63%`) | `2 / 0 / 0` |
| **2025** | `+10.53%` (`61` / `1.221` / `12.11%`) | **`+9.04%`** (`60` / `1.185` / `12.67%`) | `+12.66%` (`70` / `1.230` / `9.32%`) | `1 / 1 / 0` |
| **2026** | `+7.14%` (`54` / `1.145` / `19.30%`) | **`+5.39%`** (`54` / `1.107` / `20.24%`) | `+7.50%` (`54` / `1.126` / `22.89%`) | `1 / 0 / 0` |

*\*Partial Aug–Dec 2016 warmup year excluded from `10`-year tallies. Emergency Kill (`-25%`) tripped `0` times in all runs.*

### 4.3 Staggered Starts, Multi-Regime Starts, Crisis Margin, Walk-Forward & Monte Carlo

- **6 Staggered Starts (`\$15k, 2t`, ending Dec 2026; median CAGR = `8.52%`, exact-day `2017-01` = `9.29%` vs rounded `10.00`-yr `9.27%`):**
  - `2016-08`: `\$34,648.05` (`8.37%`, DD `20.96%`, dev `-1.82%`) | `2016-10`: `\$34,648.05` (`8.51%`, DD `20.96%`, dev `-0.18%`) | `2017-01`: `\$36,387.39` (`9.27%`, DD `19.74%`, dev `+8.74%`) | `2017-04`: `\$33,110.89` (`8.46%`, DD `21.61%`, dev `-0.76%`) | `2017-07`: `\$32,683.11` (`8.54%`, DD `21.87%`, dev `+0.18%`) | `2017-10`: `\$34,664.51` (`9.48%`, DD `20.95%`, dev `+11.20%`). All **`6/6`** inside `±15%`, **`0 SO`**, **`0`** emergency trips.
  - At `\$15k, 0t`: median `10.79%` (`10.44%–11.24%`, DD `17.64%–20.13%`, `6/6` in band). At `\$12.5k, 2t`: median `10.59%` (`10.27%–11.67%`, DD `20.87%–22.01%`, `6/6` in band).
- **4 Multi-Regime Starts (`\$15k, 2t`):** `2018`: `\$29,838.64` (`+7.94%`, DD `22.35%`) | `2019`: `\$34,657.69` (`+11.04%`, DD `20.90%`) | `2020`: `\$28,163.00` (`+9.42%`, DD `23.59%`) | `2022`: `\$24,128.63` (`+9.97%`, DD `26.98%`). All `0 SO`. (`\$12.5k, 2t`: `2018 +9.43%`, `2019 +11.71%`, `2020 -1.02%`, `2022 +6.21%`, all `0 SO`.)
- **Crisis Margin Stress (`1.25x` OVN + `2.0x` Fast Day, `2t`):**
  - `\$15k cond_highvol`: `\$36,435.89` (`9.30%`, DD `19.71%`, peak mg `50.3%`, `0 SO` comp & FY, `1` skip).
  - `\$15k full_10y`: `\$34,923.14` (`8.84%`, DD `20.56%`, peak mg `49.0%`, `0 SO` comp & FY, `2` skips).
  - `\$12.5k cond_highvol`: `\$34,626.54` (`10.75%`, DD `20.97%`, `0 SO` comp & FY, `3` skips); `full_10y`: `\$32,179.54` (`9.94%`, DD `22.19%`, `0 SO` comp & FY, `2` skips).
- **7-Year Walk-Forward (`2020–2026`, `\$15k`):**
  - `2t`: **`4/7` green**, net **`+\$5,343.24`**, worst DD `21.27%`, `0 SO` (`2020: +3.56%`, `2021: -0.16%`, `2022: +23.23%`, `2023: -10.06%`, `2024: +16.26%`, `2025: -4.23%`, `2026: +7.03%`).
  - `0t`: **`5/7` green**, net **`+\$9,141.88`**, worst DD `20.56%`, `0 SO`.
- **1,000-Trial Fresh-Year Weekly Block-Bootstrap Monte Carlo:**

| Deposit | Slip | Window | `P(Green)` | `P(SO)` | `P05 / P50 / P95` Ret | `P50 / P95` DD |
| ---: | :---: | :--- | :---: | :---: | :--- | :--- |
| `\$15,000` | `0t` | `full_17_26` | `78.9%` | `0.0%` | `-13.94% / +15.69% / +50.74%` | `12.16% / 23.57%` |
| `\$15,000` | `0t` | `ex26_17_25` | `79.9%` | `0.0%` | `-14.65% / +14.64% / +49.97%` | `12.23% / 24.40%` |
| **`\$15,000`** | **`2t`** | **`full_17_26`** | **`73.7%`** | **`0.0%`** | **`-16.50% / +12.95% / +46.75%`** | **`12.70% / 25.51%`** |
| **`\$15,000`** | **`2t`** | **`ex26_17_25`** | **`74.7%`** | **`0.0%`** | **`-17.11% / +11.89% / +46.06%`** | **`12.79% / 25.70%`** |
| `\$12,500` | `0t` | `full_17_26` / `ex26` | `73.6%` / `74.0%` | `0.0%` | `-15.04% / +11.08% / +45.30%` | `12.61% / 23.51%` |
| `\$12,500` | `2t` | `full_17_26` / `ex26` | `69.7%` / `70.4%` | `0.0%` | `-16.53% / +8.96% / +44.07%` | `13.16% / 24.91%` |

### 4.4 Sector Shares, Long/Short Balance & Daily P&L Correlations (`\$15,000, 2t`)

| Scope | Sector | Trades (`L / S`) | `Net Long` | `Net Short` | `Net Total` | `PF` | Share |
| :--- | :--- | :--- | ---: | ---: | ---: | :---: | ---: |
| **Compounded** | Rates (`ZT`) | `62` (`20 / 42`) | `+\$2,405.71` | `+\$6,817.43` | `+\$9,223.14` | `1.628` | **`43.1%`** |
| **Compounded** | Metals (`MGC`) | `298` (`147 / 151`) | `+\$9,157.50` | `-\$2,090.00` | `+\$7,067.50` | `1.265` | **`33.0%`** |
| **Compounded** | FX (`M6E`) | `77` (`25 / 52`) | `+\$619.00` | `+\$2,140.75` | `+\$2,759.75` | `1.320` | **`12.9%`** |
| **Compounded** | Grains (`ZME`) | `188` (`62 / 126`) | `+\$1,124.00` | `+\$1,213.00` | `+\$2,337.00` | `1.119` | **`10.9%`** |
| **Fresh-Year** | Metals (`MGC`) | `297` (`146 / 151`) | `+\$10,749.00` | `-\$2,071.00` | `+\$8,678.00` | `1.346` | **`45.7%`** |
| **Fresh-Year** | Rates (`ZT`) | `59` (`19 / 40`) | `+\$2,305.29` | `+\$2,852.80` | `+\$5,158.09` | `1.415` | **`27.2%`** |
| **Fresh-Year** | FX (`M6E`) | `77` (`25 / 52`) | `+\$820.50` | `+\$2,437.25` | `+\$3,257.75` | `1.423` | **`17.2%`** |
| **Fresh-Year** | Grains (`ZME`) | `191` (`54 / 137`) | `+\$4,157.00` | `-\$2,261.00` | `+\$1,896.00` | `1.124` | **`10.0%`** |

**Daily P&L Correlation Matrix (`\$15k, 2t`):**

| | `ZM_Fast` | `MGC_Slow` | `ZT_Slow` | `M6E_Slow` |
| :--- | ---: | ---: | ---: | ---: |
| `ZM_Fast` | `1.000` | `-0.030` | `-0.015` | `-0.003` |
| `MGC_Slow` | `-0.030` | `1.000` | `0.018` | `0.018` |
| `ZT_Slow` | `-0.015` | `0.018` | `1.000` | `0.002` |
| `M6E_Slow` | `-0.003` | `0.018` | `0.002` | `1.000` |

### 4.5 Standalone Sleeve Yearly Net P&L (`2t`, Fixed `1×` Contract, [v2_3_step3_sleeves_yearly.csv](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/results/v2_3_step3_sleeves_yearly.csv))

| Year | `MGC_A_TL_H4H1_B` | `ZT_A_CTA_DON55_B` | `M6E_B_DKELT15_B` | `ZME_F3_CBOT_RTH_K10` |
| :---: | ---: | ---: | ---: | ---: |
| *2016\** | `-\$72.00` | `-\$344.99` | `\$0.00` | `-\$552.50` |
| 2017 | `+\$274.00` | `-\$156.66` | `+\$479.00` | `+\$1,906.50` |
| 2018 | `-\$62.50` | `+\$956.01` | `+\$196.25` | `-\$587.50` |
| 2019 | `+\$498.50` | `-\$527.08` | `+\$636.75` | `+\$840.50` |
| 2020 | `+\$1,198.50` | `+\$1,371.44` | `-\$257.50` | `+\$462.50` |
| 2021 | `-\$583.50` | `+\$989.81` | `+\$74.00` | `+\$1,802.50` |
| 2022 | `-\$529.50` | `+\$4,135.88` | `+\$874.25` | `+\$2,279.50` |
| 2023 | `-\$269.00` | `+\$2,531.00` | `-\$585.25` | `-\$630.50` |
| 2024 | `+\$899.50` | `+\$659.31` | `-\$48.00` | `+\$1,880.50` |
| 2025 | `+\$2,497.00` | `-\$1,531.50` | `+\$124.50` | `+\$379.50` |
| 2026 | `+\$338.00` | `-\$278.19` | `-\$117.25` | `-\$761.00` |
| **17–26 Sum** | **`+\$4,261.00`** (`6/10`) | **`+\$8,150.02`** (`6/10`) | **`+\$1,376.75`** (`6/10`) | **`+\$7,572.50`** (`7/10`) |

---

## 5. Stage 3 Sign-Off Options

Because **`V2_3_OFFICIAL_4SEC`** failed 2 of 11 Hard Gates (`8.52%` vs `15.0%` CAGR; `73.7%/74.7%` vs `75.0%` MC `P(Green)`), please choose one path before any MQL5 edits:

1. **Option A — Hold MQL5 & Run Clean V2.4 Research (Recommended if `>= 15%` CAGR is mandatory):**
   Keep `V2_3_OFFICIAL_4SEC` frozen as the clean benchmark, then design a new pre-registered V2.4 study targeting the actual bottleneck: (i) add liquid uncorrelated Fast/Slow sleeves to lift `62.6 tr/yr` toward `100–160 tr/yr` without relaxing H1 gates, and (ii) evaluate whether a higher `target_risk_pct` or dynamic risk scaling clears `15%` CAGR and `>= 75%` MC `P(Green)` while keeping `cDD <= 25%` and `0%` `P(SO)`.
2. **Option B — Accept `V2_3_OFFICIAL_4SEC` as a Conservative Live-Ready Baseline:**
   Proceed to MQL5 porting only if you explicitly waive the `15%` CAGR and `75%` MC gates in exchange for ultra-low risk (`0.0%` stop-out across every test, `~20%` cDD, near-zero sleeve correlation, expected `~8.5%–11%` CAGR).
3. **Option C — Re-Evaluate Against V1.4 (`18.91%` CAGR, `22.04%` cDD):**
   Compare V1.4's exact `TOP1_MOD` sleeves under V2.3's strict staggered-start, crisis-margin, and block-bootstrap MC harness before choosing which blueprint graduates to MQL5.
