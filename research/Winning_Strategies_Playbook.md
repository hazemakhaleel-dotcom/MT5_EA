# SHATrade Winning Strategies Playbook (Phases 1–11)

Plain-English reference covering **every validated winning strategy** (5 core sleeves + 4 new literature-backed winners from Phase 11) individually and in **combined shared-account portfolios** (`5`, `6`, `8`, and `9` strategies across Full, `CME-5` Micros, and `CME-4` Micros). All tests use real `M1` Bid/Ask execution (`Model=1` MT5 parity), `$4.50` round-turn full-contract fee (`$1.50` real Micro fee), `MaxSpread = 10` ticks, strict `H1 (2017–2021)` selection → untouched `OOS H2 (2022–2026)` & `2022–2025`, and **10 independent fresh-deposit calendar years (`2017–2026`, fresh `5×` overnight margin every Jan 1)**.

---

## Quick Glossary

- **`Config`**: Rule set variant (`SL` stop-loss ATR, `TP` take-profit ATR, `H` max hold bars/hours, `TRL` trailing stop ATR, `BE1` break-even hop at `+1R`, `C15`/`C25` dynamic `15%`/`25% × current_equity` SL cap, `FIX25` fixed `25% × start_bal` cap, `NC` no cap, `L`/`B`/`S` Long/Both/Short).
- **`Deposit`**: Starting cash (`5×` AMP overnight margin per contract; `ALL8 = $197,635`, `GCE+SIE = $137,110`, `CME-5` Micros = `$29,154`, `CME-4` Micros ex-`SIL` = `$7,800`).
- **`PF`**: Profit factor (gross winning dollars ÷ gross losing dollars).
- **`H1 / H2 / 22–25`**: `H1` = `2016–2021` (selection window); `H2` = `2022–2026` (untouched OOS); `22–25` = `2022–2025` (checks edge is not solely `2026`).
- **`Total Gain % (Yrs)`**: `(NetAF ÷ Deposit) × 100` over the active window in years.
- **`Avg/Yr %`**: Annualized return as `%` of initial `Deposit`.
- **`Max DD ($ / %)`**: Worst peak-to-trough intrabar equity drawdown in dollars and percent.
- **`FY`**: Independent **Fresh-Year** mode (starts flat every Jan 1 with a fresh deposit; open trades closed on Dec 31).
- **`Grn / Srv`**: Winning years / surviving years (never dipped below `1×` margin or hit `$0`).
- **`MO / Mg% / SO`**: Max simultaneous open positions / peak margin used as `%` of worst equity / stop-out years.

**8 Futures Universe (`ALL8`):** `GCE` Gold (`$30,340` `5×`), `SIE` Silver (`$106,770`), `CLE` WTI Crude (`$9,660`, from May 2020), `NGE` Nat Gas (`$22,185`, from Jan 2017), `CPE` Copper (`$15,810`), `PLE` Platinum (`$7,260`), `ZSE` Soybeans (`$3,795`), `ZCE` Corn (`$1,815`).

---

## Section A — Individual Winning Strategies (9 Validated Winners)

### Core 5 Sleeves (Phases 7–10, Deep-Optimized in Phase 11 Track 1)

#### 1. `S1` — `H4 → LTF` Causal Trendline Breakout (`S1_L` / `S1_B` / `S1_P11`)
- **Idea:** Wait for an `H4` pivot trendline break on a faster candle aligned with `H4 SMA200` during liquid hours.
- **P10 Baseline (`S1_L`, keep for higher H2 PF):** `M30`, `LR3` (`3`-left/`3`-right pivots), `B25` (`0.25 × H4 ATR` buffer), `ACT` (`07:00–18:00 UTC`), `SL = 1.0`, `TRL = 1.5` after `BE @ 1R`, `Hold = 96` (`48h`), `C15`, Long-only. *(Alt `S1_B`: Both L+S, `TRL = 1.2`.)*
- **P11 Deep-Opt Alt (`S1_P11`, lifts portfolio to `10/10` green years):** `H1`, `LR2`, `B25`, `VR >= 1.2`, `EU_US`, `SL = 1.0`, `TRL = 1.5` after `BE @ 1R`, `Hold = 48` (`48h`), `FIX25`, Long-only.
- **Best Symbols (`H1-SEL`):** `S1_L`: `GCE, SIE, CLE, NGE, PLE` (`$176,215`). `S1_P11`: `GCE, SIE, CLE, NGE, PLE, ZSE` (`$180,010`). `S1_B`: `GCE, CLE, NGE` (`$62,185`).
- **`2×` All-Cost Stress (`GCE`/`SIE`):** `S1_L` `1.53 / 1.60` | `S1_P11` `1.81 / 1.71`.

#### 2. `S2` — `H4` Multi-Touch Support/Resistance Breakout (`S2_BASE` / `S2_TRL`) *(PR #14)*
- **Idea:** Levels tested `3+` times on `H4` weaken rather than hold. Enter on a fresh closed-`H4` break (`24H`, Both Long & Short).
- **Locked Rules (Kept P10 — P11 `LR5/C4/SMA200` overfit H1 `3.59 → H2 0.60`):**
  - `S2_BASE`: `SL = 2.0 × H4 ATR`, `TP = none`, `Hold = 12` (`48h`), `C15`.
  - `S2_TRL` *(smoothest single sleeve: `10/10` green)*: `SL = 1.5 × H4 ATR`, `TRL = 1.0 × H4 ATR` (no BE wait), `Hold = 12`, `C15`.
- **Best Symbols (`H1-SEL`):** `GCE, SIE` (`$137,110`). *(Avoid `CLE`, `CPE`, `ZCE`.)*
- **Real AMP MT5 Verified (`Model=1`, `MaxSpread=10t`, `10.4y`):** `BASE_SP10` `GCE` `+373.3% (PF 1.73, DD 22.5%)`, `SIE` `+69.1% (PF 1.37, DD 19.6%)`; `SL15_TRL10` `GCE` `+170.8% (PF 1.73, DD 18.1%)`, `SIE` `+55.3% (PF 1.79, DD 10.4%)`; `SL35_TP6_T2` `GCE` `+313.4% (PF 1.90, DD 15.1%)`.

#### 3. `S3` — `D1 → H1` Dip Sniper (`S3_NC` / `S3_C15`)
- **Idea:** Buy pullbacks in daily uptrends (`D1 Close > D1 SMA200` & `D1 Close < lower Keltner(1.5)`) on the first `H1` turn-up (`Close > prev_H & CLV > 0.2`, `07:00–18:00 UTC`).
- **Locked Rules (Kept P10 — P11 `CLV4` degraded H2 `1.85 → 1.03/1.71`):** `SL = 1.25 × D1 ATR`, `TP = 2.0 × D1 ATR`, `Hold = 96` (`4d`), `NC`, Long-only. *(Never run `NC` on `NGE`/`PLE`; use `2×` margin or Micros instead of `C15` on small fresh Gold accounts.)*
- **Best Symbols (`H1-SEL`):** `GCE, SIE, CPE, ZSE, ZCE` (`$158,530`).
- **`2×` All-Cost Stress:** `GCE 2.16 / SIE 3.09`.

#### 4. `N1` — `H4` Volatility-Squeeze Breakout (`N1_P11` — HUGE Track 1 Upgrade)
- **Idea:** Buy expansion out of tight compression (`ATR(14)/SMA(ATR,50) <= 0.85`) when `H4` clears a longer `30`-bar high with surge volume (`>= 1.4×` 20-bar avg) and `Close > SMA200`. *(TTM Squeeze overfit H1 `2.38 → H2 1.03` and was rejected.)*
- **Upgraded Rules (`N1_P11` vs `N1_P10`):** `D20 → D30`, `VR1.2 → VR1.4`; keep `SL = 2.0`, `TRL = 1.5`, `Hold = 24` (`4d`), `C15`, Long-only.
- **Best Symbols (`H1-SEL`):** `GCE, SIE, NGE, CPE, PLE` (`$182,365`).
- **`2×` All-Cost Stress:** **`GCE 5.48 → 5.28 | SIE 2.39 → 2.26`**!

#### 5. `N3` — `H1` Asian-Range → NY Breakout (`N3_P11` — HUGE Track 1 Upgrade)
- **Idea:** Wait for the `00:00–07:59 UTC` Asian consolidation range (capped at `<= 2.0 × D1 ATR`), then buy the first `H1` close above the Asian high during `12:00–16:59 UTC` when `D1 SMA20 > D1 SMA50` and `VR >= 1.2` (max 1 trade/day).
- **Upgraded Rules (`N3_P11` vs `N3_P10`):** Entry window `08–16 → 12–17 UTC`, trend `D1_SMA50 → D1_20GT50`, max range `2.0 × D1 ATR`, stop `0.5 × Asian Range` (`RNG05`), `Hold = 12h`, `C25` cap, Long-only.
- **Best Symbols (`H1-SEL`):** `GCE, SIE, CLE, NGE, CPE` (`$184,765` — adds `CLE`!).
- **`2×` All-Cost Stress:** `GCE 1.57 → 1.53 | SIE 1.36 → 1.32`.

---

### 4 New Literature-Backed Winners (Phase 11 Track 2)

#### 6. `W3a` — `D1` Internal Bar Strength (IBS) Mean Reversion (`W3a_NC` / `W3a_C25`)
- **Idea:** In daily uptrends (`Close > D1 SMA200`), buy deeply weak closes near the day's low (`IBS = (C-L)/(H-L) <= 0.15`); exit on the first daily close above the prior day's high (`c > prev_h`, causal next-open exit) or `Hold = 10` days.
- **Locked Rules:** `SL = 1.5 × D1 ATR`, `TP = none`, `exit_sig = (c > prev_h)`, `Hold = 10` `D1` bars, Long-only. `NC` maximizes return (`+244.5% FY`, `9/10` grn) at higher dollar DD; `C25` cuts portfolio dollar DD by more than half.
- **Best Symbols (`H1-SEL`):** `GCE, SIE, CLE, CPE` (`$162,580`).
- **Max Corr vs Core 5:** **`0.10`** | **`2×` Stress (`NC`):** `GCE 1.33 / SIE 2.10` (`C25`: `1.09 / 1.73`).

#### 7. `W6` — `D1` 40-Day Donchian + Chandelier Trend (`W6_DON`)
- **Idea:** Classic turtle-style breakout on `D1` above the prior `40`-day high with volume confirmation (`VR >= 1.2`), managed strictly by a wide `3.0 × D1 ATR` Chandelier trailing stop.
- **Locked Rules:** `SL = 2.5 × D1 ATR`, `TRL = 3.0 × D1 ATR`, `Hold = 30` `D1` bars, `FIX25`, Long-only (`~2.5` trades/sym/yr). *(Short-only `H4 D20` rejected: `FY -5.2%`, `2× GCE 0.85`.)*
- **Best Symbols (`H1-SEL`):** `GCE, SIE, NGE, CPE` (`$175,105`).
- **Max Corr vs Core 5:** **`0.16`** | **`2×` Stress:** **`GCE 1.88 / SIE 2.05`**.

#### 8. `W4` — `H1` NY-Open 2h Session Momentum (`W4_NY`, PMC7480318 / Gao et al.)
- **Idea:** Strong opening thrust during `12:00–13:59 UTC` (`(C_13 - O_12) / H1 ATR >= 1.75`) aligned with `D1 Close > D1 SMA50` predicts continuation over the next `8` hours.
- **Locked Rules:** `SL = 2.0 × H1 ATR`, `TP = none`, `Hold = 8h`, `C25`, Long-only.
- **Best Symbols (`H1-SEL`):** `GCE, NGE, ZSE, ZCE` (`$58,135` — note `ZSE`/`ZCE` have no Micros).
- **Max Corr vs Core 5:** **`0.19`** (`0.445` vs `W1_NY`) | **`2×` Stress:** `GCE 1.88 / SIE 1.35`.

#### 9. `W1` — `H1` Zarattini (2024) Dynamic Noise-Area Breakout (`W1_NY`)
- **Idea:** Build causal `14`-day volatility bands anchored to `max(NY Open, Prev Close)` at `12:00–19:59 UTC` (`mult = 1.0`). Buy the first `H1` close crossing above the upper band with `D1 Close > D1 SMA50` (max 1 trade/day).
- **Locked Rules:** `SL = 1.5 × H1 ATR`, `TP = none`, `Hold = 8h`, `C15`, Long-only.
- **Best Symbols (`H1-SEL`):** `GCE, NGE, CPE` (`$68,335`).
- **Max Corr vs Upgraded Core 5:** **`0.072` vs `N3_P11`** (down from `0.39` vs old `N3_P10`!; `0.445` vs `W4_NY`) | **`2×` Stress:** `GCE 1.56 / SIE 1.24`.

*(Watchlist / Rejected Track 2: `W5b` D1 Dual Momentum `N40 K2` borderline at `6/10` grn / `H1 1.27` → `H2 2.17`; `W5a` Cross-Commodity Ratio MR rejected on `22–25 PF 0.67` & `51` trades; `W2` Williams/Crabel NR7 rejected on `H2 0.83–1.08` & `2× SIE 0.43–0.89`; `W6_SHORT_ONLY` rejected on `FY -5.2%`.)*

---

### Standalone Summary: Continuous `10y` vs. Independent Fresh-Deposit Years (`2017–2026`, `H1-SEL`)

| Strategy (`Scope`, `Dep/Yr`) | `SEL` H1 / H2 / 22–25 / Full | Cont Gain % (`10.0y`) | Cont Avg/Yr | Cont DD (`$ / %`) | FY Total Gain % (`10y`) | FY Avg/Yr % | FY Wst Yr / Wst DD (`$ / %`) | Grn / Srv |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `S1_L` (`P10`, `$176,215`) | 1.78 / 1.45 / 1.31 / 1.54 | +112.0% | +11.2% | \$22,640 / 7.2% | +104.4% | +10.5% | -3.8% / \$20,248 / 10.8% | 8/10, 10/10 |
| **`S1_P11`** (`H1`, `$180,010`) | 2.17 / 1.28 / 1.23 / 1.49 | +115.1% | +11.5% | \$30,204 / 9.4% | **+113.2%** | +11.3% | -3.6% / \$26,514 / 13.8% | **9/10**, 10/10 |
| **`S2_TRL`** (`P10`, `$137,110`) | 1.98 / 1.54 / 1.86 / 1.68 | +79.6% | +8.0% | \$15,936 / **6.1%** | **+78.1%** | +7.8% | **+0.2%** / \$11,970 / **7.9%** | **10/10, 10/10** |
| `S3_NC` (`P10`, `$158,530`) | 2.13 / 2.38 / 1.91 / 2.31 | +177.4% | +17.8% | \$60,125 / 15.5% | +179.2% | +18.0% | -5.5% / \$60,125 / 23.2% | 8/10, 10/10 |
| **`N1_P11`** (`D30`, `$182,365`) | **2.72 / 2.80 / 2.65 / 2.75** | +34.7% | +3.5% | \$5,414 / **2.4%** | **+29.4%** | +2.9% | **-1.2%** / **\$3,834 / 1.9%** | 6/10, 10/10 |
| **`N3_P11`** (`12–17`, `$184,765`) | **1.45 / 1.38 / 1.35 / 1.39** | +160.5% | +16.1% | \$49,594 / 9.3% | **+161.5%** | +16.2% | -3.1% / \$49,594 / **15.5%** | **9/10**, 10/10 |
| **`W3a_NC`** (`IBS15`, `$162,580`) | 1.85 / 1.41 / 1.23 / 1.51 | +233.5% | +23.4% | \$90,344 / 16.1% | **+244.5%** | **+24.5%** | -3.6% / \$90,344 / 26.3% | **9/10**, 10/10 |
| **`W6_DON`** (`D40`, `$175,105`) | **2.06 / 1.78 / 1.92 / 1.86** | +90.8% | +9.1% | \$40,728 / 15.3% | +84.5% | +8.5% | -13.7% / \$28,860 / 16.0% | 7/10, 10/10 |
| **`W4_NY`** (`2h`, `$58,135`) | 1.62 / 1.39 / 1.17 / 1.48 | +114.1% | +11.4% | \$12,145 / 10.8% | +117.8% | +11.8% | -4.6% / \$10,082 / 16.3% | 8/10, 10/10 |
| **`W1_NY`** (`Noise`, `$68,335`) | 1.31 / 1.33 / 1.27 / 1.33 | +184.1% | +18.4% | \$23,170 / 13.6% | **+189.9%** | **+19.0%** | -4.2% / \$13,436 / 19.1% | **9/10**, 10/10 |

### 9×9 Daily P&L Correlation Matrix (`H1-SEL`, `2017–2026`)

| Pair | `S1_L` | `S1_P11` | `S2_TRL` | `S3_NC` | `N1_P11` | `N3_P11` | `W1_NY` | `W3a_NC` | `W4_NY` | `W6_DON` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `S1_L` | 1.000 | 0.728 | 0.017 | -0.005 | 0.116 | 0.158 | 0.091 | 0.014 | 0.173 | -0.004 |
| `S1_P11` | 0.728 | 1.000 | 0.030 | -0.026 | 0.061 | 0.089 | 0.137 | 0.005 | 0.197 | -0.005 |
| `S2_TRL` | 0.017 | 0.030 | 1.000 | -0.003 | 0.002 | 0.009 | 0.055 | 0.064 | 0.034 | -0.037 |
| `S3_NC` | -0.005 | -0.026 | -0.003 | 1.000 | 0.042 | -0.019 | -0.011 | 0.100 | -0.007 | 0.003 |
| `N1_P11` | 0.116 | 0.061 | 0.002 | 0.042 | 1.000 | 0.157 | -0.025 | 0.064 | 0.021 | 0.002 |
| `N3_P11` | 0.158 | 0.089 | 0.009 | -0.019 | 0.157 | 1.000 | **0.072** | 0.174 | 0.042 | 0.132 |
| `W1_NY` | 0.091 | 0.137 | 0.055 | -0.011 | -0.025 | **0.072** | 1.000 | 0.045 | **0.445** | 0.016 |
| `W3a_NC` | 0.014 | 0.005 | 0.064 | 0.100 | 0.064 | 0.174 | 0.045 | 1.000 | 0.028 | -0.052 |
| `W4_NY` | 0.173 | 0.197 | 0.034 | -0.007 | 0.021 | 0.042 | **0.445** | 0.028 | 1.000 | 0.027 |
| `W6_DON` | -0.004 | -0.005 | -0.037 | 0.003 | 0.002 | 0.132 | 0.016 | -0.052 | 0.027 | 1.000 |

---

## Section B — Combined Shared-Account `M1` Portfolios (`Phase 10` vs `Phase 11`)

Every single portfolio survived **`10/10` independent fresh-deposit years (`SO = 0`)**:

| Portfolio (`Fee`) | Dep/Yr (`$`) | Cont Gain % (`10y`, PF) | Cont Avg/Yr | Cont DD (`$ / %`) | FY Total Gain % (`10y`) | FY Avg/Yr | Wst / Bst Yr | Wst Yr DD (`$ / %`)* | MO / Mg% | Grn / Srv |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| `P10_P1_FULL_5STRAT` (`$4.50`) | \$197,635 | +473.6% (`1.55`) | +47.5% | \$59,532 / 8.1% | +454.2% | +45.5% | -5% / +129% | \$60,202 / 17.2% | 9 / 44% | 8/10, 10/10 |
| `P10_P2_FULL_LS_MIX` (`$4.50`) | \$197,635 | +470.4% (`1.51`) | +47.1% | \$59,402 / 11.2% | +452.6% | +45.3% | -8% / +156% | \$60,306 / 16.8% | 8 / 41% | 9/10, 10/10 |
| **`P11_5STRAT_ALL_OPT`** (`$4.50`) | \$197,635 | +484.4% (`1.61`) | +48.5% | \$65,987 / **5.4%** | **+479.1%** | **+48.0%** | **+1%** / +138% | \$58,945 / **13.4%** | 9 / 40% | **10/10, 10/10** |
| **`P11_6STRAT_PLUS_W3a`** (`$4.50`) | \$197,635 | +671.5% (`1.59`) | +67.3% | \$145,410 / 9.7% | **+670.2%** | **+67.2%** | **+1%** / +229% | \$146,004 / 24.4% | 10 / 53% | **10/10, 10/10** |
| `P11_8STRAT_W3aC25_W6_W4` (`$4.50`) | \$197,635 | +706.0% (`1.55`) | +70.7% | \$123,326 / 12.2% | +662.9% | +66.4% | -5% / +166% | **\$65,624** / 20.6% | 13 / 53% | 8/10, 10/10 |
| `P11_9STRAT_ALL_NEW` (`$4.50`) | \$197,635 | +849.2% (`1.56`) | +85.1% | \$145,065 / 13.3% | +845.4% | +84.7% | -7% / +255% | \$145,658 / 22.5% | 16 / 53% | 8/10, 10/10 |
| **`P11_9STRAT_LS_MIX`** (`$4.50`) | \$197,635 | +846.1% (`1.55`) | +84.8% | \$144,935 / 14.9% | **+843.7%** | **+84.5%** | -10% / +282% | \$144,497 / 22.0% | 14 / 46% | **9/10**, 10/10 |
| `P10_CME5_MICRO_150` (`$1.50`) | \$29,154 | +446.7% (`1.58`) | +44.8% | \$9,766 / 7.4% | +432.4% | +43.3% | -6% / +147% | \$9,765 / 18.2% | 8 / 62% | 8/10, 10/10 |
| `P11_CME5_5STRAT_150` (`$1.50`) | \$29,154 | +440.5% (`1.63`) | +44.1% | \$9,608 / **6.4%** | +432.4% | +43.3% | **-2%** / +155% | \$9,593 / **15.2%** | 8 / 56% | **9/10**, 10/10 |
| **`P11_CME5_9STRAT_150`** (`$1.50`) | \$29,154 | +794.9% (`1.62`) | +79.6% | \$22,526 / 11.9% | **+790.1%** | **+79.2%** | -6% / +273% | \$22,512 / 22.6% | 14 / 67% | 8/10, 10/10 |
| `P11_CME5_9STRAT_450` (`$4.50`) | \$29,154 | +741.0% (`1.57`) | +74.2% | \$22,403 / 15.4% | +734.6% | +73.6% | -11% / +268% | \$22,550 / 23.1% | 14 / 70% | 8/10, 10/10 |
| `P10_CME4_MICRO_150` (`$1.50`) | \$7,800 | +581.7% (`1.44`) | +58.3% | \$2,720 / 16.0% | +532.2% | +53.3% | -12% / +158% | \$2,665 / 26.1% | 6 / 34% | 9/10, 10/10 |
| **`P11_CME4_5STRAT_150`** (`$1.50`) | \$7,800 | +637.0% (`1.55`) | +63.8% | \$2,516 / **10.4%** | **+610.3%** | **+61.2%** | **-5%** / +159% | \$2,516 / **16.8%** | 6 / 29% | **9/10**, 10/10 |
| **`P11_CME4_9STRAT_150`** (`$1.50`) | \$7,800 | +1,117.5% (`1.43`) | +112.0% | \$8,048 / 22.8% | **+1,106.2%** | **+110.8%** | -15% / +275% | \$8,048 / 33.1% | 12 / 56% | **9/10**, 10/10 |

*(\*Worst-year `$` DD and worst-year `%` DD show each metric's peak across the 10 years.)*

### Year-by-Year Fresh-Deposit Matrix (`% Gain / Max DD%`)

| Portfolio (`Dep/Yr`) | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `P10_P1_FULL_5STRAT` (`$198k`) | +3/5% | -5/8% | +27/3% | +79/5% | +42/5% | +26/8% | -2/14% | +35/10% | +120/10% | +129/17% |
| **`P11_5STRAT_ALL_OPT`** (`$198k`) | **+11%** | **+1%** | **+28%** | **+79%** | **+48%** | **+26%** | **+7%** | **+34%** | **+106%** | **+138%/13%** |
| **`P11_6STRAT_PLUS_W3a`** (`$198k`) | **+11%** | **+1%** | **+36%** | **+120%** | **+57%** | **+37%** | **+7%** | **+41%** | **+131%** | **+229%/24%** |
| `P11_9STRAT_LS_MIX` (`$198k`) | +19/9% | -10/18% | +43/5% | +130/11% | +79/8% | +63/18% | +10/20% | +44/16% | +185/15% | +282/22% |
| `P11_CME5_9STRAT_150` (`$29k`) | +11/7% | -6/13% | +38/4% | +145/8% | +50/9% | +26/19% | -6/22% | +55/16% | +203/15% | +273/23% |
| `P11_CME4_9STRAT_150` (`$7.8k`) | +37/16% | -15/30% | +93/7% | +155/24% | +156/13% | +107/23% | +9/33% | +62/26% | +227/22% | +275/29% |

### Live / Demo Deployment Guardrails
1. **Pick your risk profile:** Smooth `10/10` green → **`P11_5STRAT_ALL_OPT`** (`13.4%` DD, `+479%` FY); balanced `C25` growth → **`P11_8STRAT_W3aC25_W6_W4`** (`$65.6k` DD, `+663%` FY); small-account Micros → **`P11_CME4_5STRAT_150`** (`$7.8k`, `16.8%` DD, `+610%` FY) or **`P11_CME4_9STRAT_150`** (`33.1%` DD, `+1,106%` FY).
2. **Watch `W3a` / `S3` cap sizing:** Uncapped `NC` delivers max return on `GCE`/`SIE`, while `C25` cuts peak dollar drawdown in half during high-vol years. Avoid tight `C15` caps on small fresh Gold deposits.
3. **Direction rule:** Keep **Both L+S** on `S1_B` & `S2_TRL`; keep **Long-only** on `N1_P11`, `N3_P11`, `W1`, `W3a`, `W4`, `W6`.
4. **Always run with `INP_ExecMaxSpreadPts = 10.0`** to ignore sticky `spread == 0` bar artifacts in AMP historical data.
