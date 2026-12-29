# SHATrade Winning Strategies Playbook (Phases 1–10)

Plain-English reference covering **every validated winning strategy** individually and as a **combined 5-strategy shared-account portfolio**, tested with real `M1` Bid/Ask execution (`Model=1` MT5 parity), `\$4.50` round-turn full-contract fee (`\$1.50` real Micro fee), `MaxSpread = 10` ticks, strict `H1 (2016–2021)` selection → untouched `OOS H2 (2022–2026)` & `2022–2025`, and **10 independent fresh-deposit calendar years (`2017–2026`, fresh `5×` overnight margin every Jan 1)**.

---

## Quick Glossary

- **`Config`**: Rule set variant (`SL` stop-loss ATR, `TP` take-profit ATR, `H` max hold bars/hours, `TRL` trailing stop ATR, `BE1` break-even hop at `+1R`, `C15` dynamic `15% × current_equity` SL cap, `NC` no cap, `L`/`B`/`S` Long/Both/Short).
- **`Deposit`**: Starting cash (`5×` AMP overnight margin per contract; `ALL8 = \$197,635`, `GCE+SIE = \$137,110`, `CME-5` Micros = `\$29,154`, `CME-4` Micros ex-`SIL` = `\$7,800`).
- **`PF`**: Profit factor (gross winning dollars ÷ gross losing dollars).
- **`H1 / H2 / 22–25`**: `H1` = `2016–2021` (selection window); `H2` = `2022–2026` (untouched OOS); `22–25` = `2022–2025` (checks edge is not solely `2026`).
- **`Total Gain % (Yrs)`**: `(NetAF ÷ Deposit) × 100` over the active window in years.
- **`Avg/Yr %`**: Annualized return as `%` of initial `Deposit`.
- **`Max DD (\$ / %)`**: Worst peak-to-trough intrabar equity drawdown in dollars and percent.
- **`FY`**: Independent **Fresh-Year** mode (starts flat every Jan 1 with a fresh deposit; open trades closed on Dec 31).
- **`Grn / Srv`**: Winning years / surviving years (never dipped below `1×` margin or hit `\$0`).
- **`MO / Mg% / SO`**: Max simultaneous open positions / peak margin used as `%` of worst equity / stop-out years.

**8 Futures Universe (`ALL8`):** `GCE` Gold (`\$30,340` `5×`), `SIE` Silver (`\$106,770`), `CLE` WTI Crude (`\$9,660`, from May 2020), `NGE` Nat Gas (`\$22,185`, from Jan 2017), `CPE` Copper (`\$15,810`), `PLE` Platinum (`\$7,260`), `ZSE` Soybeans (`\$3,795`), `ZCE` Corn (`\$1,815`).

---

## Section A — Individual Winning Strategies

### 1. `S1` — `H4 → M30` Causal Trendline Breakout (`S1_L` / `S1_B`)
- **Idea:** Wait for an `H4` pivot trendline (3-left/3-right swing pivots) to break on a faster `M30` candle aligned with the `H4 SMA200` trend during liquid hours (`07:00–18:00 UTC`).
- **Locked Rules (`S1_L`):** `SL = 1.0 × H4 ATR`, `TP = none`, `Trail = 1.5 × H4 ATR` after `BE @ 1R`, `Hold = 96` `M30` bars (`48h`), `C15` cap, Long-only. *(Alt `S1_B`: Both L+S, `Trail = 1.2 × H4 ATR` after `BE @ 1R`.)*
- **Best Symbols (`H1-SEL`):** `S1_L`: `GCE, SIE, CLE, NGE, PLE` (`\$176,215`). `S1_B`: `GCE, CLE, NGE` (`\$62,185`).
- **Short-Side Verdict:** **Shorts HELP** (`S1_T12B` `ALL8`: `L` `8/10` grn `+93.8%` FY vs `B` `9/10` grn `+153.4%` FY, turning `2023` from `-2.5%` → `+8.5%`, though raising `DD` `7.5% → 22.6%`).
- **`2×` All-Cost Stress (`\$9.00` + extra `1×` median spread):** `GCE PF 1.57 → 1.53`, `SIE PF 1.67 → 1.60`.

### 2. `S2` — `H4` Multi-Touch Support/Resistance Breakout (`S2_BASE` / `S2_TRL`) *(Implemented in PR #14)*
- **Idea:** Levels tested `3+` times on `H4` weaken rather than hold. Enter on a fresh closed-`H4` break of a `3+`-touch causal S/R zone (Both Long & Short, `24H`).
- **Locked Rules:**
  - `S2_BASE`: `SL = 2.0 × H4 ATR`, `TP = none`, `Hold = 12` `H4` bars (`48h`), `C15` cap.
  - `S2_TRL` *(smoothest fresh-year curve)*: `SL = 1.5 × H4 ATR`, `TP = none`, `Trail = 1.0 × H4 ATR` (no BE wait), `Hold = 12`, `C15` cap.
- **Best Symbols (`H1-SEL`):** `GCE, SIE` (`\$137,110`). *(Avoid `CLE`, `CPE`, `ZCE`.)*
- **Short-Side Verdict:** **Shorts STRONGLY HELP** on `GCE+SIE` (`S` alone `8/10` grn `+39.4%` FY, `2018 +0.4%`, `2021 +15.1%`, `2022 +3.4%`, `2023 +3.0%` → lifted `B` to **`10/10` green years**!).
- **Real AMP MT5 Verified (`Model=1`, `MaxSpread=10t`, `10.4y`):**
  - `BASE_SP10` `GCE`: `203` tr, `58.1%` WR, `PF 1.73`, `+\$113,246`, **`+373.3% (10.4y)`, `+35.9%/yr`**, `Max DD \$34,020 (22.46%)`.
  - `BASE_SP10` `SIE`: `182` tr, `50.0%` WR, `PF 1.37`, `+\$73,756`, **`+69.1% (10.4y)`, `+6.6%/yr`**, `Max DD \$40,825 (19.64%)`.
  - `SL15_TRL10` `GCE`: `219` tr, `48.4%` WR, `PF 1.73`, `+\$51,814`, **`+170.8% (10.4y)`, `+16.4%/yr`**, `Max DD \$17,800 (18.14%)`.
  - `SL15_TRL10` `SIE`: `191` tr, `46.1%` WR, **`PF 1.79`**, `+\$59,040`, **`+55.3% (10.4y)`, `+5.3%/yr`**, `Max DD \$19,375 (10.41%)`.
  - `SL35_TP6_T2` `GCE`: `214` tr, `51.9%` WR, **`PF 1.90`**, `+\$95,097`, **`+313.4% (10.4y)`, `+30.2%/yr`**, `Max DD \$18,680 (15.05%)`.

### 3. `S3` — `D1 → H1` Dip Sniper (`S3_NC` / `S3_C15`)
- **Idea:** Mean reversion in strong daily uptrends. Wait for `D1 Close > D1 SMA200` AND `D1 Close < lower Keltner(1.5)`, then buy the first `H1` turn-up (`Close > prev_H & CLV > 0.2`) during `07:00–18:00 UTC`.
- **Locked Rules (`S3_NC`):** `SL = 1.25 × D1 ATR`, `TP = 2.0 × D1 ATR`, `Hold = 96` `H1` bars (`4` days), no cap (`NC`), Long-only. *(Warning: `S3_C15` freezes on fresh `\$30,340` Gold accounts in `2024–2026` — use `2×` margin buffer or Micros instead.)*
- **Best Symbols (`H1-SEL`):** `GCE, SIE, CPE, ZSE, ZCE` (`\$158,530`). *(Do NOT run `NC` on `NGE`/`PLE` — standalone DD `92–105%`!)*
- **`2×` All-Cost Stress:** `GCE PF 2.18 → 2.16`, `SIE PF 3.12 → 3.09`.

### 4. `N1` — `H4` Volatility-Squeeze Breakout (`N1_L`)
- **Idea:** Buy expansion out of quiet compression (`ATR(14) / SMA(ATR(14), 50) <= 0.85`) when `H4` breaks above the prior `20`-bar high with volume `>= 1.2×` 20-bar avg and `Close > SMA200`.
- **Locked Rules:** `SL = 2.0 × H4 ATR`, `TP = none`, `Trail = 1.5 × H4 ATR` (no BE wait), `Hold = 24` `H4` bars (`4` days), `C15` cap, Long-only.
- **Best Symbols (`H1-SEL`):** `GCE, SIE, NGE, CPE, PLE` (`\$182,365`).
- **Short-Side Verdict:** **Keep Long-only** (`N1_S` `ALL8`: `PF 0.67`, `-13.6%` FY).
- **`2×` All-Cost Stress:** `GCE PF 3.13 → 3.04`, `SIE PF 1.79 → 1.70`.

### 5. `N3` — `H1` Asian-Range → London/NY Breakout (`N3_L`)
- **Idea:** Commodities with 24h Asian liquidity accumulate overnight (`00:00–07:59 UTC`). Buy the first `H1` close above the Asian high during `08:00–15:59 UTC` when `D1 Close > D1 SMA50` and `volume >= 1.2×` 20-bar avg (max 1 trade/day).
- **Locked Rules:** `SL = 1.5 × H1 ATR`, `TP = none`, `Hold = 12` `H1` bars (`12h`), `C15` cap, Long-only.
- **Best Symbols (`H1-SEL`):** `GCE, SIE, NGE, CPE` (`\$175,105`). *(Fails on grains `ZSE`/`ZCE` `-82%` and `CLE`/`PLE`.)*
- **Short-Side Verdict:** **Keep Long-only** (`N3_S` `ALL8`: `PF 0.97`, `50.9%` DD, `2/10` grn).
- **`2×` All-Cost Stress:** `GCE PF 1.40 → 1.36`, `SIE PF 1.40 → 1.35`.

### Standalone Summary: Continuous `10y` vs. Fresh Deposit Every Year (`2017–2026`, `M1` Parity)

| Strategy (`Scope`, `Dep/Yr`) | Cont Gain % (`10.0y`) | Cont Avg/Yr | Cont Max DD (`\$` / %) | FY Total Gain % (`10y`) | FY Avg/Yr % | Med / Wst / Bst Yr | Wst Yr DD (`\$` / %) | Grn / Srv |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: |
| `S1_L` (`H1-SEL`, `\$176,215`) | +112.0% | +11.2% | \$22,640 / 7.2% | **+104.4%** | +10.5% | +11.0% / -3.8% / +26.3% | \$20,248 / 10.8% | 8/10, **10/10** |
| `S1_B` (`ALL8`, `\$197,635`) | +154.3% | +15.5% | \$47,492 / 22.6% | **+153.4%** | +15.4% | +12.3% / -20.2% / +79.6% | \$41,541 / 21.0% | **9/10**, **10/10** |
| `S2_BASE` (`H1-SEL`, `\$137,110`) | +131.6% | +13.2% | \$43,407 / 13.1% | +130.4% | +13.1% | +7.0% / -4.1% / +37.5% | \$32,590 / 20.4% | 7/10, **10/10** |
| **`S2_TRL` (`H1-SEL`, `\$137,110`)** | +79.6% | +8.0% | \$15,936 / **6.1%** | **+78.1%** | +7.8% | +6.7% / **+0.2%** / +19.4% | \$11,970 / **7.9%** | **10/10, 10/10** |
| `S3_NC` (`H1-SEL`, `\$158,530`) | +177.4% | +17.8% | \$60,125 / 15.5% | **+179.2%** | +18.0% | +9.3% / -5.5% / +95.9% | \$60,125 / 23.2% | 8/10, **10/10** |
| `S3_C15` (`GCE`, `\$30,340`) | +74.0% | +7.4% | \$16,908 / 35.7% | **-7.1%** | -0.7% | +0.0% / -24.9% / +32.2% | \$11,656 / 38.4% | 3/10, 10/10 |
| `N1_L` (`H1-SEL`, `\$182,365`) | +33.2% | +3.3% | \$17,595 / 8.0% | +23.0% | +2.3% | +0.3% / -3.3% / +13.0% | \$7,533 / **4.1%** | 6/10, **10/10** |
| **`N3_L` (`H1-SEL`, `\$175,105`)** | +164.3% | +16.5% | \$44,698 / 9.5% | **+160.3%** | +16.1% | +11.3% / -5.3% / +62.1% | \$51,711 / 20.9% | **9/10**, **10/10** |

### Why Combining Works: Near-Zero Daily P&L Correlation (`ALL8`)

| Pair | `S1` | `S2` | `S3` | `N1` | `N3` |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `S1_T15B_C15` | 1.000 | 0.020 | -0.002 | 0.187 | 0.156 |
| `S2_BASE_SP10` | 0.020 | 1.000 | 0.010 | 0.031 | 0.007 |
| `S3_TP2_H96_NC` | -0.002 | 0.010 | 1.000 | 0.031 | -0.023 |
| `N1_SQ85_C15` | 0.187 | 0.031 | 0.031 | 1.000 | 0.181 |
| `N3_ASIA_H1` | 0.156 | 0.007 | -0.023 | 0.181 | 1.000 |

---

## Section B — Combined 5-Strategy Shared-Account Portfolios (`S1+S2+S3+N1+N3`)

Every single portfolio survived **`10/10` independent fresh-deposit years (`SO = 0`)** with exact `M1`-bucketed intrabar mark-to-market equity tracking:

| Portfolio (`Fee`) | Dep/Yr (`\$`) | Cont Gain % (`10y`, PF) | Cont Avg/Yr | Cont DD (`\$` / %) | FY Total Gain % (`10y`) | FY Avg/Yr | Wst / Bst Yr | Wst Yr DD (`\$` / %) | MO / Mg% | Grn / Srv |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| **`P1_FULL_H1SEL`** (`\$4.50`) | \$197,635 | +473.6% (`1.55`) | +47.5% | \$59,532 / 8.1% | **+454.2%** | **+45.5%** | -5.1% / +129.2% | \$60,202 / **17.2%** | 9 / 44.4% | 8/10, **10/10** |
| **`P2_FULL_LS_MIX`** (`\$4.50`) | \$197,635 | +470.4% (`1.51`) | +47.1% | \$59,402 / 11.2% | **+452.6%** | **+45.3%** | -8.3% / +155.9% | \$60,306 / **16.8%** | 8 / 41.2% | **9/10**, **10/10** |
| `P3_GCE_SIE` (`\$4.50`) | \$137,110 | +577.3% (`1.68`) | +57.8% | \$55,416 / 10.5% | +554.8% | +55.6% | -7.1% / +174.6% | \$56,683 / 19.8% | 7 / 64.3% | 8/10, **10/10** |
| `P4b_GCE_2X` (`\$4.50`) | \$60,680 | +600.4% (`1.66`) | +60.2% | \$27,403 / 16.6% | +552.1% | +55.3% | -14.3% / +201.6% | \$24,049 / 28.1% | 4 / 35.6% | **9/10**, **10/10** |
| **`P5_CME5_MICRO_150`** (`\$1.50`) | \$29,154 | +446.7% (`1.58`) | +44.8% | \$9,766 / 7.4% | **+432.4%** | **+43.3%** | -5.9% / +147.5% | \$9,765 / **18.2%** | 8 / 61.5% | 8/10, **10/10** |
| `P5b_CME5_MICRO_450` (`\$4.50`) | \$29,154 | +409.1% (`1.51`) | +41.0% | \$9,786 / 11.0% | +397.1% | +39.8% | -9.3% / +144.9% | \$9,801 / 18.3% | 8 / 63.8% | 7/10, **10/10** |
| **`P6_CME4_MICRO`** (`\$1.50`) | \$7,800 | +581.7% (`1.44`) | +58.3% | \$2,720 / 16.0% | **+532.2%** | **+53.3%** | -12.2% / +158.4% | \$2,665 / 26.1% | 6 / 34.1% | **9/10**, **10/10** |
| `P7b_MGC_2X` (`\$1.50`) | \$6,068 | +581.6% (`1.63`) | +58.3% | \$2,848 / 18.3% | +533.7% | +53.5% | -15.4% / +198.9% | \$2,407 / 28.2% | 4 / 35.9% | **9/10**, **10/10** |

### Year-by-Year Fresh-Deposit Matrix (`% Gain / Max DD%`)

| Portfolio (`Dep/Yr`) | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `P1_FULL_H1SEL` (`\$198k`) | +3/5% | -5/8% | +27/3% | +79/5% | +42/5% | +26/8% | -2/14% | +35/10% | +120/10% | +129/17% |
| `P2_FULL_LS_MIX` (`\$198k`) | +6/5% | -8/11% | +20/4% | +66/5% | +40/6% | +37/6% | +10/10% | +25/9% | +101/13% | +156/17% |
| `P3_GCE_SIE` (`\$137k`) | +6/4% | -7/10% | +40/3% | +106/6% | +15/7% | +13/12% | -4/17% | +50/13% | +162/12% | +175/20% |
| `P4b_GCE_2X` (`\$61k`) | +12/8% | -14/15% | +53/5% | +87/13% | +30/9% | +7/24% | +16/17% | +49/12% | +202/17% | +110/28% |
| `P5_CME5_MICRO_150` (`\$29k`) | +2/4% | -4/8% | +25/3% | +82/5% | +24/6% | +15/7% | -6/16% | +37/12% | +111/11% | +147/18% |
| `P6_CME4_MICRO` (`\$7.8k`) | +7/11% | -12/16% | +34/6% | +70/12% | +83/10% | +23/17% | +19/15% | +40/13% | +158/14% | +109/26% |

### Walk-Forward Check (`2020–2026`, `7` Unseen Fresh Years, `\$197,635` Base)
- `P_5STRAT` **`WF_3Y1Y`**: `+\$514,896` (`+260.5% / 7y`, `+37.2%/yr`, worst yr `-1.6%`, worst DD `16.5%`, `6/7` grn, `7/7` srv).
- Fixed `H1-SEL` (`+\$847,991`, `6/7` grn, worst yr `-1.7%`) and `ALL8` (`+\$869,303`, `6/7` grn) beat `WF_3Y1Y` because a 3-year cutoff temporarily drops metals after a flat year.

### Live / Demo Deployment Guardrails
1. **Avoid tight `C15` caps on small fresh Gold deposits during high-vol years:** In `2026`, `15% × \$30,340 = \$4,551` skips wide `H4`/`D1` stops. Use a `2×` margin buffer (`P4b`/`P7b`) or Micro contracts (`P5`/`P6`).
2. **Direction rule:** Keep **Both L+S** on `S1` & `S2` (genuine chop hedge); keep **Long-only** on `N1` & `N3`.
3. **Always run with `INP_ExecMaxSpreadPts = 10.0`** to ignore sticky `spread == 0` bar artifacts in AMP historical data.
4. **Recommended starting blueprint:** `P6_CME4_MICRO` (`\$7,800`: `MGC, MCL, MNG, MHG`) or `P5_CME5_MICRO_150` (`\$29,154` with `SIL`).
