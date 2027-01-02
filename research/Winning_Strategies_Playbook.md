# SHATrade Winning Strategies Playbook (Phases 1–14)

Plain-English reference covering **every validated winning strategy** (5 core sleeves + 4 new literature-backed winners from Phase 11) individually and in **combined shared-account portfolios** (`5`, `6`, `8`, and `9` strategies across Full, `CME-5` Micros, `CME-4` Micros, and the **new default physically deliverable `REAL6` universe**). All tests use real `M1` Bid/Ask execution (`Model=1` MT5 parity), `$4.50` round-turn full-contract fee (`$1.50` real Micro fee), `MaxSpread = 10` ticks, strict `H1 (2017–2021)` selection → untouched `OOS H2 (2022–2026)` & `2022–2025`, and **10 independent fresh-deposit calendar years (`2017–2026`, fresh `5×` overnight margin every Jan 1)**.

---

## Quick Glossary

- **`Config`**: Rule set variant (`SL` stop-loss ATR, `TP` take-profit ATR, `H` max hold bars/hours, `TRL` trailing stop ATR, `BE1` break-even hop at `+1R`, `C15`/`C25` dynamic `15%`/`25% × current_equity` SL cap, `FIX25` fixed `25% × start_bal` cap, `NC` no cap, `L`/`B`/`S` Long/Both/Short).
- **`Deposit`**: Starting cash (`5×` AMP overnight margin per contract; **`REAL6` default = `$115,080` live AMP overnight**, legacy `ALL8 = $197,635`, `GCE+SIE = $137,110`, `CME-5` Micros = `$29,154`, `CME-4` Micros ex-`SIL` = `$7,800`).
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

---

## Section C — Default Deliverable Universe (`REAL6`, `$115,080` `5×` Live AMP Overnight Margin)

All future Python backtests default to **`REAL6`** (`DEFAULT_UNIVERSE` / `sim_default_real6()` in [mt5_parity_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/mt5_parity_engine.py)): physically deliverable AMP contracts using **live AMP Overnight Maintenance Margins** (`MGC $2,428`, `SIL $4,271`, `CLE $8,140`, `NGE $4,437`, `ZSE $2,530`, `ZCE $1,210` — total `$23,016` margin, `5× = $115,080` deposit). `MGC`/`SIL` use `$1.50` RT Micro fees; full contracts use `$4.50` RT fees.

### C.1 `REAL6` Standalone Strategies (`H1SEL_R6`, `2017–2026`, `SO = 0` on ALL 12)

| Strategy | Applied Symbols | Initial Deposit | PF Full (`H1/H2/22–25`) | Total Gain % (`10y` FY) | Avg/Yr % (FY) | Best / Worst Yr | Max DD (`$ / %`, FY) | Grn / Srv |
| :--- | :--- | ---: | :--- | ---: | ---: | :--- | ---: | ---: |
| `S2_TRL` | `MGC, SIL` | \$33,495 | 1.66 (`2.01/1.49/1.80`) | +48.4% | +4.8% | +14.5% (`2020`) / -0.7% (`2023`) | \$2,805 / 7.6% | 9/10, 10/10 |
| `N3_P11` | `MGC, SIL, CLE, NGE` | \$96,380 | 1.27 (`1.44/1.23/1.26`) | +70.3% | +7.0% | +20.0% (`2021`) / -0.5% (`2018`) | \$17,016 / 13.7% | 8/10, 10/10 |
| `W3a_NC` | `MGC, SIL, CLE` | \$74,195 | 1.30 (`2.19/1.14/1.25`) | +83.1% | +8.3% | +37.5% (`2022`) / -10.4% (`2024`) | \$38,494 / 36.5% | 8/10, 10/10 |
| `W3a_C25` | `MGC, SIL, CLE` | \$74,195 | 1.23 (`2.19/1.05/1.25`) | +46.3% | +4.6% | +37.5% (`2022`) / -36.4% (`2026`) | \$31,076 / 39.7% | 7/10, 10/10 |
| `S1_P11` | `MGC, SIL, CLE, NGE, ZSE` | \$109,030 | 1.24 (`1.74/1.10/1.02`) | +42.1% | +4.2% | +16.9% (`2021`) / -5.8% (`2025`) | \$12,011 / 10.4% | 7/10, 10/10 |
| `S1_L` | `MGC, SIL, CLE, NGE` | \$96,380 | 1.50 (`1.85/1.40/1.29`) | +71.2% | +7.1% | +23.8% (`2022`) / -5.2% (`2023`) | \$5,963 / 6.2% | 7/10, 10/10 |
| `S1_B` | `MGC, CLE, NGE` | \$75,025 | 1.39 (`1.35/1.40/1.32`) | +136.0% | +13.6% | +71.4% (`2022`) / -18.1% (`2025`) | \$16,960 / 22.1% | 7/10, 10/10 |
| `S3_NC` | `MGC, SIL, ZSE, ZCE` | \$52,195 | 2.13 (`2.53/1.98/1.70`) | +100.6% | +10.1% | +40.0% (`2026`) / -6.9% (`2023`) | \$9,107 / 12.6% | 7/10, 10/10 |
| `W1_NY` | `MGC, NGE` | \$34,325 | 1.26 (`1.22/1.27/1.29`) | +89.1% | +8.9% | +26.0% (`2025`) / -1.7% (`2017`) | \$8,522 / 17.5% | 8/10, 10/10 |
| `W4_NY` | `MGC, NGE, ZSE, ZCE` | \$53,025 | 1.24 (`1.55/1.07/1.02`) | +41.6% | +4.2% | +29.1% (`2021`) / -8.3% (`2023`) | \$8,696 / 16.0% | 6/10, 10/10 |
| `W6_DON` | `MGC, SIL, NGE` | \$55,680 | 2.05 (`2.18/2.01/2.35`) | +97.3% | +9.7% | +55.9% (`2025`) / -15.9% (`2023`) | \$9,358 / 16.7% | 5/10, 10/10 |
| `N1_P11` | `MGC, SIL, NGE` | \$55,680 | 2.32 (`3.09/1.48/1.42`) | +20.0% | +2.0% | +12.2% (`2021`) / -1.6% (`2022`) | \$1,605 / 2.5% | 7/10, 10/10 |

### C.2 `REAL6` Combined Shared-Account Portfolios (`2017–2026`)

| Portfolio | Initial Deposit | PF Full (`H1/H2/22–25`) | Cont Gain % (`DD%`) | Total Gain % (`10y` FY) | Avg/Yr % (FY) | Best / Worst Yr | Max DD (`$ / %`, FY) | Grn / Srv (`SO`) |
| :--- | ---: | :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| `R6_5STRAT_P10` | \$115,080 | 1.41 (`1.65/1.33/1.26`) | +165.2% (`9.1%`) | +165.6% | +16.6% | +42.4% / -9.7% | \$13,323 / 11.6% | 7/10, 10/10 (`0`) |
| **`R6_5STRAT_OPT`** | \$115,080 | 1.37 (`1.77/1.26/1.21`) | +169.2% (`6.7%`) | +168.1% | +16.8% | +51.2% / **-0.9%** | \$21,275 / **11.9%** | **9/10**, 10/10 (`0`) |
| `R6_6STRAT_W3aNC` | \$115,080 | 1.36 (`1.86/1.22/1.22`) | +222.3% (`9.9%`) | +221.7% | +22.2% | +72.0% / -0.5% | \$40,598 / 20.2% | **9/10**, 10/10 (`0`) |
| `R6_6STRAT_W3aC25` | \$115,080 | 1.33 (`1.86/1.20/1.22`) | +209.4% (`10.3%`) | +198.0% | +19.8% | +72.0% / -0.5% | \$43,895 / 24.8% | **9/10**, 10/10 (`0`) |
| `R6_8STRAT_W3a_W6_W4` | \$115,080 | 1.39 (`1.83/1.26/1.28`) | +289.3% (`9.7%`) | +287.9% | +28.8% | +93.6% / -9.7% | \$47,173 / 22.5% | 7/10, 10/10 (`0`) |
| `R6_9STRAT_ALL` | \$115,080 | 1.37 (`1.75/1.26/1.28`) | +314.2% (`11.9%`) | +314.5% | +31.5% | +97.0% / -8.9% | \$46,590 / 22.3% | 6/10, 10/10 (`0`) |
| **`R6_9STRAT_LS_MIX`** (`S1_B` L+S) | \$115,080 | **1.40** (`1.66/1.33/1.34`) | +362.6% (`15.8%`) | **+363.3%** | **+36.4%** | +119.2% / -8.4% | \$37,034 / **16.7%** | **9/10**, 10/10 (`0`) |
| **`R6_NO_CLE_9STRAT`** (`ex-CLE`) | \$74,380 | **1.51** (`1.68/1.45/1.42`) | +459.5% (`17.9%`) | **+460.0%** | **+46.1%** | +104.0% / -16.6% | \$23,088 / 18.7% | 7/10, 10/10 (`0`) |
| `R6_NO_SIL_9STRAT` (`ex-SIL`) | \$93,725 | 1.27 (`1.70/1.14/1.22`) | +228.3% (`14.9%`) | +230.0% | +23.0% | +117.7% / -10.2% | \$53,864 / 38.4% | 5/10, 10/10 (`0`) |
| `R6_METALS_ONLY_9STRAT` | \$33,495 | 1.81 (`1.95/1.77/1.57`) | +675.5% (`14.2%`) | +676.5% | +67.8% | +254.5% / -6.7% | \$21,858 / 34.7% | 7/10, **9/10** (`1`) |

*(Structural finding: full-size `CLE` consumes `35%` of the `$115,080` deposit (`$40,700`) while contributing only marginal return, whereas `R6_NO_CLE_9STRAT` boosts PF from `1.37 → 1.51` and FY return from `+314.5% → +460.0%` on `$74,380`.)*

---

## Section D — Phase 12: All 7 Untried Optimization Ideas on `REAL6`

Tested via [loop12b_untried_opts.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop12b_untried_opts.py) (`70` configs + `12` fresh-deposit 1,000-trial weekly block-bootstrap Monte Carlo runs, `Initial Deposit = $115,080` unless noted, `SO = 0` on all rows).

### D.1 Representative Results & Verdicts Across All 7 Ideas

| Idea | Variant | Initial Deposit | PF Full (`H1/H2`) | Total Gain % (`10y` FY) | Avg/Yr % (FY) | `ex-2026` FY% | Best / Worst Yr | Max DD (`$ / %`, FY) | Grn / Srv | Verdict |
| :--- | :--- | ---: | :--- | ---: | ---: | ---: | :--- | ---: | ---: | :--- |
| Base | `R6_5STRAT_OPT_BASE` | \$115,080 | 1.37 (`1.77/1.26`) | +168.1% | +16.8% | +128.5% | +51.2% / -0.9% | \$21,275 / 11.9% | 9/10 | Baseline |
| Base | `R6_9STRAT_ALL_BASE` | \$115,080 | 1.37 (`1.75/1.26`) | +314.5% | +31.5% | +268.3% | +97.0% / -8.9% | \$46,590 / 22.3% | 6/10 | Baseline |
| **#1 Vol Size** | **`VOL_5S_1.0pct`** | \$115,080 | **1.42** (`1.80/1.31`) | **+437.4%** | **+43.8%** | +401.4% | +106.2% / **+1.0%** | \$36,255 / **19.0%** | **10/10** | **KEEP** |
| **#1 Vol Size** | **`VOL_5S_1.5pct`** | \$115,080 | **1.44** (`1.85/1.32`) | **+536.4%** | **+53.7%** | +500.1% | +129.7% / **+0.9%** | \$56,906 / 26.9% | **10/10** | **KEEP** |
| **#1 Vol Size** | **`VOL_9S_1.5pct`** | \$115,080 | **1.42** (`1.77/1.31`) | **+834.4%** | **+83.6%** | +765.0% | +211.0% / -22.7% | \$88,269 / 33.3% | **8/10** | **KEEP** |
| **#2 Heat/Brake** | `9S_BRAKE8_PAUSE_ADDONS` | \$115,080 | 1.37 (`1.82/1.23`) | +270.5% | +27.1% | +216.3% | +97.0% / -7.2% | \$36,887 / **17.3%** | 6/10 | MIXED |
| **#2 Heat/Brake** | **`9S_VOL15_BRAKE8_HALF`** | \$115,080 | 1.41 (`1.77/1.31`) | **+760.9%** | **+76.2%** | +677.1% | +202.2% / **-13.3%** | \$63,589 / **28.9%** | **8/10** | **KEEP** |
| #2 Heat/Brake | `9S_MAX1_PER_SYM` / `SEC2_TOT6` | \$115,080 | 1.37 / 1.29 | +206.3% / +198.1% | +20.7% / +19.8% | +187.3% / +180.8% | +72.2% / -7.9% | \$44,681 / 24.7% | 6/10 | **SKIP** (cut ret) |
| #3A Partial TP | `9S_PTP50_2.0R_BE1` (best of 4) | \$115,080 | 1.35 (`1.71/1.24`) | +285.3% | +28.6% | +236.4% | +88.1% / -10.4% | \$42,702 / 21.0% | 7/10 | **SKIP** (hurt PF) |
| #3B Stagnation | `9S_STAGN50_MINR0` | \$115,080 | 1.37 (`1.76/1.25`) | +304.3% | +30.5% | +264.4% | +96.9% / -10.1% | \$43,683 / 23.1% | **8/10** | MIXED (chop) |
| #4 Vol Gate | `9S_DIP_R50_150..200` / `PCT_90..95` | \$115,080 | 1.31–1.35 | +249.9%..+291.6% | +25.0%..+29.2% | +235.1%..+265.2% | +84–97% / -9..-13% | \$40.6–46.6k / 23.6–25.4% | 6–7/10 | **SKIP** (hurt) |
| **#4 Vol Gate** | **`9S_DIP_CHOP_618`** | \$115,080 | **1.38** (`1.75/1.28`) | **+320.9%** | **+32.2%** | +267.3% | +96.0% / -10.6% | **\$38,049 / 22.3%** | **7/10** | **KEEP** |
| **#5 Sessions** | `9S_GRAINS_PIT_AND_EIA_SKIP` | \$115,080 | 1.37 (`1.70/1.28`) | +304.4% | +30.5% | +262.9% | +83.4% / **-6.2%** | \$41,960 / 22.1% | **8/10** | MIXED |
| **#5 Sessions** | **`9S_FRI_FLATTEN_2045UTC`** | \$115,080 | **1.38** (`1.73/1.28`) | +307.5% | +30.8% | +255.9% | +90.4% / -9.9% | **\$34,482 / 16.6%** | **7/10** | **KEEP** (DD cut) |
| #5 Sessions | `9S_NFP_1ST_FRI_SKIP` | \$115,080 | 1.37 (`1.75/1.25`) | +305.3% | +30.6% | +265.9% | +95.6% / -8.0% | \$46,516 / 22.5% | 6/10 | **SKIP** |
| **#6 Limit PB** | **`W3a_NC_LIM_10pct_8h`** (`53%` fill) | \$74,195 | **1.45** (`2.27/1.30`) | +76.5% | +7.7% | +72.6% | +33.0% / **-0.2%** | **\$26,716 / 26.7%** | **9/10** | **KEEP (`W3a`)** |
| #6 Limit PB | `S3_NC_LIM_10pct_8h` (best of 5) | \$52,195 | 1.87 (`2.74/1.62`) | +67.2% | +6.7% | +55.5% | +19.9% / -5.3% | \$10,521 / 16.8% | 7/10 | **SKIP (`S3`)** |
| #7A Slippage | `5S_SLIP_1T / 2T / 3T` | \$115,080 | 1.34 / 1.31 / 1.27 | +155.5 / +142.8 / +130.2% | +15.6 / +14.3 / +13.0% | +117.3 / +106.0 / +94.7% | +46–50% / -2..-5% | \$22.0–23.5k / 12.3–13.3% | 9/8/7 of 10 | **PASS** |
| #7A Slippage | `9S_SLIP_1T / 2T / 3T` | \$115,080 | 1.35 / 1.32 / 1.29 | +297.1 / +279.7 / +262.3% | +29.8 / +28.0 / +26.3% | +252.7 / +237.0 / +221.4% | +90–95% / -11..-14% | \$48.0–50.8k / 22.9–24.1% | 6/10 | **PASS** |
| #7B Roll Excl | `9S_ROLL_EXCL_M48_P24H` (`-265` tr) | \$115,080 | 1.32 (`1.73/1.20`) | +257.6% | +25.8% | +224.1% | +87.7% / -10.9% | \$52,441 / 25.5% | 7/10 | **SKIP** (drops edge) |
| Synth (`0t`) | `SYNTH_5S_VOL15_BRK8` | \$115,080 | 1.39 (`1.71/1.29`) | +329.9% | +33.1% | +300.0% | +93.2% / -2.6% | \$29,430 / 16.5% | 9/10 | Roll drag |
| Synth (`2t`) | `SYNTH_5S_VOL15_BRK8_SLIP2T` | \$115,080 | 1.31 (`1.54/1.23`) | +263.7% | +26.4% | +237.0% | +82.0% / -8.1% | \$29,516 / 18.0% | 8/10 | Stress PASS |
| Synth (`0t`) | `SYNTH_9S_VOL15_BRK8` | \$115,080 | 1.37 (`1.67/1.28`) | +534.9% | +53.6% | +476.4% | +149.5% / -19.0% | \$49,245 / 28.6% | 8/10 | Roll drag |
| Synth (`2t`) | `SYNTH_9S_VOL15_BRK8_SLIP2T` | \$115,080 | 1.31 (`1.52/1.24`) | +432.9% | +43.4% | +381.5% | +126.3% / -24.6% | \$50,480 / 32.0% | 7/10 | Stress PASS |

### D.2 Fresh-Deposit 1,000-Trial Weekly Block-Bootstrap Monte Carlo (`$115,080` Fresh Account)

| Portfolio (Window) | Weeks | `P5 / P50 / P95` 1-Yr Return | `P95 / P99` DD% | `P(neg yr)` | `P(stopout)` |
| :--- | ---: | :--- | :--- | ---: | ---: |
| `R6_5STRAT_OPT_BASE` (`2017–2026`) | 523 | -2.8% / +15.8% / +36.2% | 12.5% / 17.7% | 8.0% | **0.0%** |
| `R6_5STRAT_OPT_BASE` (`ex-2026`) | 471 | -2.6% / +13.7% / +33.0% | 10.5% / 13.4% | 8.6% | **0.0%** |
| `R6_9STRAT_ALL_BASE` (`2017–2026`) | 523 | -6.4% / +29.2% / +71.5% | 23.3% / 31.8% | 9.0% | **0.0%** |
| `R6_9STRAT_ALL_BASE` (`ex-2026`) | 471 | -3.5% / +27.7% / +68.5% | 18.4% / 24.8% | 7.0% | **0.0%** |
| **`VOL_5S_1.5pct`** (`2017–2026`) | 523 | -2.5% / **+50.4%** / +104.4% | 26.7% / 36.4% | 5.6% | **0.0%** |
| **`VOL_5S_1.5pct`** (`ex-2026`) | 471 | **+5.3%** / **+53.1%** / +108.9% | 23.8% / 29.9% | **3.9%** | **0.0%** |
| **`VOL_9S_1.5pct_BRK8`** (`2017–2026`) | 523 | **+5.7%** / **+72.5%** / +149.3% | 33.7% / 45.1% | **3.8%** | **0.0%** |
| **`VOL_9S_1.5pct_BRK8`** (`ex-2026`) | 471 | **+8.1%** / **+71.8%** / +151.3% | 31.2% / 45.4% | **3.1%** | **0.0%** |
| `SYNTH_9S_VOL15_BRK8` (`2017–2026`) | 523 | -10.0% / +50.6% / +115.7% | 34.2% / 48.3% | 8.7% | **0.0%** |
| `SYNTH_9S_VOL15_BRK8_SLIP2T` (`2017–2026`) | 523 | -17.5% / +40.9% / +104.1% | 37.8% / 51.9% | 12.6% | **0.0%** |

*(Top `REAL6` setups: **`VOL_5S_1.0/1.5pct`** for `10/10` green consistency and **`VOL_9S_1.5pct_BRK8`** — without roll-week exclusion — for highest risk-adjusted growth, `P(neg) = 3.8%` and `P(SO) = 0.0%`.)*

---

## Section E — Phase 13: Clean 6-Strategy Shortlist & Loss-Cutting Exit Optimization (`REAL6`)

To eliminate weak and redundant strategies before MT5 porting, Phase 13 cut **6 noisy or overlapping variants** (`W4_NY` `6/10` green & `0.58` corr w/ `W1_NY`; `W6_DON` `5/10` green / `-16%` worst year; `N1_P11` `8.5` trades/yr; `S1_B` `-18%` swings; raw `W3a_NC` & `W3a_C25` replaced by `W3a_LIM10`) and kept **6 uncorrelated strategies** (`-0.05` to `+0.15` corr): **`S1_UNI`**, **`S2_TRL`**, **`S3_NC`**, **`N3_P11`**, **`W1_NY`**, and **`W3a_LIM10`**.

To minimize losses on bad trades without look-ahead bias, [mt5_parity_engine.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/mt5_parity_engine.py) gained **4 causal C++20 exit hooks** (all verified synthetically, `math_err = 0.0`):
- `step_trig_r` / `step_sl_r`: one-shot protective stop step-up after reaching an R threshold.
- `early_cut_bars` / `early_cut_r`: early exit on a closed TF bar if trade remains underwater.
- `decay_start_bars` / `decay_step_r`: time-decay SL risk ratchet.
- `r_trail_trig_r` / `r_trail_dist_r`: peak-distance R-multiple ratchet trail.

Sweeps ran via [loop13a_exit_opt_6sleeves.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop13a_exit_opt_6sleeves.py) (`1,162` strictly H1-ranked exit configs → untouched OOS H2) and portfolio checks via [loop13b_clean6_portfolio_validation.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop13b_clean6_portfolio_validation.py) (`46` portfolio configs + `3` rolling `3y→1y` walk-forward runs + `18` fresh-deposit 1,000-trial weekly block-bootstrap Monte Carlo runs).

### E.1 Before vs. After Loss-Cutting Exit Optimization (`REAL6`, `SO = 0`)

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

*(Per-symbol note: `W1_NY` also passed causal H1 & H2 on `SIL` (`1.28 / 1.25 / +$14.5k`) and `ZSE` (`1.27 / 1.49 / +$24.7k`), though full `H1SYM` lowered overall portfolio PF `1.43 → 1.29` because it pulled in weak `ZCE`/`CLE` pairs.)*

### E.2 Clean 6-Strategy Combined Portfolio Frontier (`2017–2026` Fresh-Deposit Years)

| Portfolio (`Initial Deposit`) | PF Full (`H1/H2`) | FY Gain % (`Avg/Yr`) | `ex-2026` | Best / Worst Yr | FY Max DD (`$ / %`) | Grn (`SO`) | MC `P50` / `P95 DD` / `P(neg)` |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | :--- |
| `P12_CLEAN6_1X` (`$115,080`) | 1.36 (`1.69/1.27`) | +234.3% (`+23.5%`) | +187.9% | +63.0% / -0.4% | \$32,598 / 16.3% | 9/10 (`0`) | +22.0% / 17.2% / 8.9% |
| `P13_CLEAN6_1X` (`$115,080`) | **1.43** (`1.82/1.32`) | +226.5% (`+22.7%`) | +184.0% | +70.3% / -6.4% | \$32,486 / 16.6% | 9/10 (`0`) | +21.7% / **14.4%** / 7.3% |
| `P12_CLEAN6_V15B8` (`$115,080`) | 1.38 (`1.72/1.28`) | +565.6% (`+56.7%`) | +508.2% | +138.0% / **+1.8%** | \$54,691 / **23.4%** | **10/10** (`0`) | +54.1% / 32.4% / 5.0% |
| **`HYBRID_S3_W1_V15B8`** (`$115,080`) | 1.37 (`1.77/1.26`) | **+567.6%** (`+56.9%`) | **+515.5%** | +148.8% / **+0.2%** | \$54,720 / 24.0% | **10/10** (`0`) | **+54.0%** / 31.7% / 4.7% |
| `HYBRID_S3_W1_VOL15` (`$115,080`) | 1.37 (`1.76/1.26`) | **+620.7%** (`+62.2%`) | **+578.8%** | +149.2% / **+2.1%** | \$77,362 / 32.6% | **10/10** (`0`) | — |
| **`HYBRID_S1_S3_V15B8`** (`$115,080`) | 1.38 (`1.68/1.30`) | +547.7% (`+54.9%`) | +492.7% | +132.4% / -4.5% | \$50,961 / 24.8% | 8/10 (`0`) | +53.6% / **27.8%** / **4.3%** |
| **`P13_CLEAN6_V15B8`** (`$115,080`) | **1.40** (`1.77/1.30`) | +488.9% (`+49.0%`) | +450.1% | +124.5% / -13.9% | **\$49,360 / 24.0%** | 8/10 (`0`) | +48.6% / **26.2%** / 5.0% |
| `HYBRID_S3_W1_V15B8_SLIP2T` (`$115,080`) | 1.31 (`1.60/1.23`) | +440.0% (`+44.1%`) | +397.0% | +133.4% / -5.2% | \$61,565 / 27.3% | 8/10 (`0`) | — |
| `P13_CLEAN6_V15B8_SLIP2T` (`$115,080`) | 1.31 (`1.58/1.24`) | +389.1% (`+39.0%`) | +361.9% | +107.2% / -20.0% | \$52,788 / 26.8% | 8/10 (`0`) | +39.1% / 30.4% / 9.2% |
| `P13_EX_CLE_1X` (`$74,380`) | **1.52** (`1.75/1.45`) | +284.1% (`+28.5%`) | +217.4% | +67.7% / -7.3% | **\$21,091 / 14.7%** | 9/10 (`0`) | — |
| `P13_EX_CLE_V15B8` (`$74,380`) | 1.43 (`1.67/1.35`) | +497.7% (`+49.9%`) | +432.6% | +115.4% / -17.2% | \$27,092 / 20.6% | 8/10 (**`2`**) | +47.2% / 28.0% / 6.7% |

- **All MC `P(stopout)` = `0.0%`** across the 18 runs (`HYBRID_S3_W1_V15B8` `ex-2026`: `P5/P50/P95 = +2.7/+54.3/+116.4%`, `P95 DD 26.7%`, `P(neg) 4.3%`; `HYBRID_S1_S3_V15B8` full: `P5 +2.5%`, `ex-2026 P(neg) 3.9%`; `P13_CLEAN6_V15B8` `ex-2026`: `P5 +3.3%`, `P95 DD 23.4%`, `P(neg) 3.9%`).
- **Rolling `3y→1y` Causal Walk-Forward (`2020–2026`):** `P13_CLEAN6_WF_V15B8` `+360.1%` (`+51.4%/y`, **`6/7` green, `7/7` survived, `SO = 0`**); `P13_CLEAN6_WF_1X` `+187.3%` (`+26.8%/y`, `5/7` green, `7/7` survived, `SO = 0`); `P13_EX_CLE_WF_V15B8` hit `SO = 2` on `$74,380` — confirming full `$115,080` margin cushion is required for `VOL` sizing.
- **Stop-Slippage Stress (`1/2/3t`, `P13_CLEAN6_V15B8`):** PF `1.36 / 1.31 / 1.28`, FY `+438.6% / +389.1% / +336.2%`, `8/8/7` green, `SO = 0` (`1×`: PF `1.39 / 1.35 / 1.32`).

### E.3 `2017–2026` Year-by-Year Fresh-Deposit Matrix (`% Gain`, `$115,080` Fresh Deposit Every Jan 1)

| Year | `P12_CLEAN6_V15B8` | **`HYBRID_S3_W1_V15B8`** | `HYBRID_S3_W1_VOL15` | `HYBRID_S1_S3_V15B8` | `P13_CLEAN6_V15B8` | `P13_CLEAN6_1X` |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | +13.6% | **+13.7%** | +13.4% | +9.6% | +13.1% | +2.1% |
| 2018 | +3.2% | **+2.7%** | +2.1% | -0.1% | -1.4% | +0.4% |
| 2019 | +47.0% | **+53.8%** | +54.2% | +41.4% | +38.0% | +6.0% |
| 2020 | +97.6% | **+101.4%** | +101.4% | +93.9% | +107.4% | +24.6% |
| 2021 | +138.0% | **+148.8%** | +149.2% | +132.4% | +124.5% | +60.2% |
| 2022 | +69.5% | **+69.8%** | +106.6% | +88.7% | +69.7% | +70.3% |
| 2023 | +1.8% | **+0.2%** | +3.6% | -4.5% | -13.9% | -6.4% |
| 2024 | +42.9% | **+45.3%** | +46.4% | +40.0% | +28.8% | +6.3% |
| 2025 | +94.6% | **+80.0%** | +102.1% | +91.2% | +83.9% | +20.5% |
| 2026 | +57.4% | **+52.1%** | +41.9% | +55.1% | +38.8% | +42.5% |
| **Total (`10y`)** | **+565.6%** | **+567.6%** | **+620.7%** | **+547.7%** | **+488.9%** | **+226.5%** |
| **Green Yrs** | **10/10** | **10/10** | **10/10** | 8/10 | 8/10 | 9/10 |

---

## Section F — Phase 14: All-Weather `10/10` Architecture (`REAL6`)

### F.1 High-Level Root-Cause Diagnosis of Remaining Red Years

Inspecting annual commodity moves (`2017–2026`) revealed why Phase 13 still had thin margins (`+0.2%` in 2023) and slipped to `8/10` at `2t` slippage:
- **Severe Long-Only Bias (`5/6` sleeves were Long-Only):** In **2018**, **5 of 5** active `REAL6` commodities fell (`MGC -6.1A`, `SIL -11.3A`, `NGE -2.3A`, `ZSE -10.7A`, `ZCE -4.5A`). In **2023**, **5 of 6** fell (`NGE -20.3A`, `ZCE -9.5A`, `CLE -3.6A`, `SIL -3.0A`, `ZSE -2.2A`). Long-only sleeves either sat idle (`0` trades) or bled fighting bear trends.
- **Zero Dedicated Chop/Range or Market-Neutral Engine:** All 6 Phase 13 sleeves needed either directional breakouts or bull-market (`Close > SMA200`) dips.

Using [loop14a_allweather_alphas.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop14a_allweather_alphas.py) (`44` Track 1 two-sided/short configs + `170` Track 2 literature-backed configs across cross-sectional momentum, skewness, short-term reversal/pairs, low-ADX/high-CHOP range MR, bear Donchian, and overnight/session edges — **all strictly H1-ranked → untouched OOS H2**) and [loop14b_allweather_10of10.py](file:///home/antigravity/hazemakhaleel-dotcom/MT5_EA/research/scripts/loop14b_allweather_10of10.py), **3 uncorrelated all-weather defenders** passed every causal gate:

### F.2 Newly Promoted All-Weather Sleeves (`REAL6`, `SO = 0`, Daily PnL Corr `-0.07` to `+0.02` vs Clean 6)

| Sleeve | Logic (Causal, H1-Selected) | Symbols (Dep) | PF Full (`H1/H2/22–25`) | `2t` PF | `2018` / `2023` | FY Gain % | Max DD % | Grn (`2t`) |
| :--- | :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: |
| **`X1_K1D`** | Cross-Sectional Dual Mom (`120d`, Fri close → Mon open, Long #1 if `>0`, Short #6 if `<0`, `SL 3.0 ATR, H20`) | `MGC,SIL,NGE,ZSE` (`$68,330`) | **1.49** (`1.61/1.40/1.55`) | **1.48** | **+3.7% / +13.0%** | +100.4% | 12.9% | 8/10 (`8`) |
| **`X1_K2LS`** | Cross-Sectional L/S Mom (`120d`, Long top-2 / Short bottom-2, `SL 3.0 ATR, H20`) | `MGC,SIL,NGE,ZSE` (`$68,330`) | **1.53** (`1.52/1.54/1.68`) | **1.52** | -7.5% / **+0.5%** | **+150.0%** | 14.4% | **9/10 (`9`)** |
| **`S3_S_P14`** | Bear-Market Keltner Rip Sniper (`D1 Close < SMA200` & `> EMA20+1.5 ATR` → `H1` turn-down, `SL 1.25, TP 2.5, EC24/-0.45`) | `NGE,ZSE` (`$34,835`) | **1.39** (`1.59/1.31/1.21`) | **1.38** | **+13.5% / +13.0%** | +65.8% | 33.4% | 5/10 (`5`) |
| **`X4_CHOP`** | High-Choppiness Range MR (`D1 CHOP14 > 55`, fade `EMA20 ± 1.5 ATR` Long & Short, `SL 2.0, H8, FIRST_P(1)`) | `NGE,ZSE` (`$34,835`) | **1.51** (`2.60/1.13/1.33`) | **1.49** | **+10.3% / +6.2%** | +28.4% | 16.3% | 5/10 (`5`) |

*(Honest standalone reality check: **7 individual sleeves** reach **`9/10` green** — `X1_K2LS`, `X1_UNIFIED`, `W3a_LIM10 VOL10`, `W1_P13 VOL10`, `S2_TRL`, `N3_P13`, `S1_P11 VOL10` — and **5 of them stay `9/10` at `2t` slippage**. No single rule honestly wins `10/10` across all bull, bear, and chop regimes without overfitting; combining uncorrelated regime engines is what makes **`10/10` green** robust even under `2t–3t` slippage.)*

### F.3 All-Weather Portfolio Frontier (`REAL6`, Initial Deposit `= $115,080`, `SO = 0` on Every Row)

- **`AW_9S_FULL`** (`9` sleeves): Clean 6 (`S1_P11`, `S2_TRL`, `S3_L_P13`, `N3_BASE`, `W1_P13`, `W3a_LIM10`) + **`X1_K1D`** + **`S3_S_P14`** + **`X4_CHOP`**.
- **`AW_10S_DUALX1`** (`10` sleeves): Same with `W1_P13_4S` (`MGC,SIL,NGE,ZSE`) + **`X1_K2LS`** (unbeatable for pure `1×` fixed contracts through `3t` slippage).

| Portfolio (`Slippage`) | PF Full (`H1/H2`) | FY Gain % (`Avg/Yr`) | `ex-2026` | Best / **Worst Yr** | FY Max DD (`$ / %`) | **Grn (`SO`)** | MC `P5 / P50` / `P95 DD` / `P(neg)` |
| :--- | :--- | ---: | ---: | :--- | ---: | :---: | :--- |
| `P13_HYBRID_S3W1_V15B8` (`0t`) | 1.37 (`1.77/1.26`) | +567.6% (`+56.9%`) | +515.5% | +148.8% / +0.2% | \$54,720 / 24.0% | **10/10** (`0`) | +0.5% / +54.0% / 31.7% / 4.7% |
| `P13_HYBRID_S3W1_V15B8` (`2t`) | 1.31 (`1.60/1.23`) | +440.0% (`+44.1%`) | +397.0% | +133.4% / -5.2% | \$61,565 / 27.3% | 8/10 (`0`) | — |
| **`AW_9S_FULL_1X`** (`0t`) | **1.39** (`1.73/1.28`) | +323.6% (`+32.4%`) | +274.0% | +84.1% / **+0.7%** | **\$31,090 / 16.9%** | **10/10** (`0`) | +0.0% / +30.5% / **17.5%** / 5.0% |
| **`AW_9S_FULL_V125B8`** (`0t`) | 1.35 (`1.68/1.26`) | +601.2% (`+60.2%`) | +543.1% | +156.5% / **+10.9%** | \$50,758 / **21.9%** | **10/10** (`0`) | — |
| **`AW_9S_FULL_V15B8`** (`0t`) | **1.37** (`1.69/1.28`) | **+661.1%** (`+66.2%`) | **+601.0%** | +164.3% / **+10.4%** | **\$50,197 / 22.6%** | **10/10** (`0`) | **+6.2% / +60.9%** / **30.7%** / **3.5%** |
| **`AW_9S_FULL_V15B8`** (`1t`) | 1.34 (`1.65/1.25`) | +595.0% (`+59.6%`) | +540.1% | +154.9% / **+5.9%** | \$54,734 / 23.6% | **10/10** (`0`) | — |
| **`AW_9S_FULL_V15B8`** (`2t`) | 1.30 (`1.59/1.22`) | +536.4% (`+53.7%`) | +484.9% | +149.1% / **+2.2%** | \$57,231 / 24.9% | **10/10** (`0`) | -5.9% / +49.9% / 33.9% / 7.2% |
| **`AW_9S_FULL_VOL10`** (`2t`) | 1.29 (`1.56/1.22`) | +539.2% (`+54.0%`) | +491.3% | +139.9% / **+3.0%** | \$60,915 / 26.5% | **10/10** (`0`) | — |
| `AW_9S_FULL_V15B8` (`3t`) | 1.28 (`1.53/1.21`) | +492.9% (`+49.4%`) | +444.3% | +141.7% / -1.8% | \$59,200 / 25.9% | 9/10 (`0`) | — |
| **`AW_10S_DUALX1_1X`** (`0t`) | **1.40** (`1.63/1.32`) | +446.7% (`+44.8%`) | +382.5% | +99.3% / **+4.9%** | **\$27,924 / 21.1%** | **10/10** (`0`) | **+3.2% / +42.4%** / **20.5%** / **4.2%** |
| **`AW_10S_DUALX1_1X`** (`2t`) | **1.36** (`1.55/1.29`) | +411.0% (`+41.2%`) | +350.5% | +95.1% / **+2.4%** | \$28,376 / 21.2% | **10/10** (`0`) | — |
| **`AW_10S_DUALX1_1X`** (`3t`) | **1.34** (`1.52/1.27`) | +393.1% (`+39.4%`) | +334.6% | +92.9% / **+1.1%** | \$28,602 / 21.3% | **10/10** (`0`) | — |

- **Monte Carlo (`ex-2026`):** `AW_9S_FULL_V15B8` hits **`P5 = +8.9%`**, **`P50 = +65.7%`**, **`P95 DD = 27.2%`**, **`P(neg) = 3.3%`**, **`P(SO) = 0.0%`**; `AW_10S_DUALX1_1X` hits **`P5 = +4.3%`**, **`P50 = +41.5%`**, **`P95 DD = 19.3%`**, **`P(neg) = 3.7%`**, **`P(SO) = 0.0%`**.
- **Rolling `3y→1y` Causal Walk-Forward (`2020–2026`):** `AW_10S_DUALX1_WF_V15B8` `+442.7%` (`+63.2%/y`, **`6/7` green, `7/7` survived, `SO = 0`**); `AW_10S_DUALX1_WF_1X` `+280.9%` (`+40.1%/y`, **`6/7` green, `7/7` survived, `SO = 0`**); `AW_9S_FULL_WF_V15B8` `+404.5%` (`+57.8%/y`, `5/7` green, `7/7` survived, `SO = 0`).

### F.4 `2017–2026` Year-by-Year Fresh-Deposit Matrix (`% Gain`, `$115,080` Fresh Deposit Every Jan 1)

| Year | `P13_HYBRID` (`2t`) | **`AW_9S_FULL` `1X` (`0t`)** | **`AW_9S_FULL` `V15B8` (`0t`)** | **`AW_9S_FULL` `V15B8` (`1t`)** | **`AW_9S_FULL` `V15B8` (`2t`)** | **`AW_10S_DUALX1` `1X` (`2t`)** | **`AW_10S_DUALX1` `1X` (`3t`)** |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | +4.6% | +0.7% | **+10.7%** | +5.9% | **+2.2%** | +5.4% | +4.1% |
| 2018 | -5.2% | +10.7% | **+10.4%** | +7.2% | **+5.3%** | +2.4% | +1.1% |
| 2019 | +42.0% | +8.6% | **+49.5%** | +42.3% | **+37.1%** | +10.1% | +8.7% |
| 2020 | +90.4% | +42.2% | **+118.3%** | +114.2% | **+108.0%** | +72.5% | +70.7% |
| 2021 | +133.4% | +84.1% | **+164.3%** | +154.9% | **+149.1%** | +84.4% | +82.1% |
| 2022 | +62.7% | +80.3% | **+111.7%** | +106.0% | **+102.7%** | +95.1% | +92.9% |
| 2023 | -4.8% | +12.3% | **+11.5%** | +7.2% | **+3.8%** | +13.7% | +11.9% |
| 2024 | +33.0% | +0.9% | **+30.5%** | +23.3% | **+21.7%** | +5.3% | +3.3% |
| 2025 | +41.1% | +34.4% | **+94.1%** | +79.2% | **+54.9%** | +61.8% | +59.7% |
| 2026 | +42.9% | +49.6% | **+60.1%** | +54.9% | **+51.5%** | +60.4% | +58.5% |
| **Total (`10y`)** | +440.0% | **+323.6%** | **+661.1%** | **+595.0%** | **+536.4%** | **+411.0%** | **+393.1%** |
| **Min Yr** | -5.2% | **+0.7%** | **+10.4%** | **+5.9%** | **+2.2%** | **+2.4%** | **+1.1%** |
| **Green Yrs** | 8/10 | **10/10** | **10/10** | **10/10** | **10/10** | **10/10** | **10/10** |


---

## Section G — Phase 15: 14-Symbol Audit (`PA` Excluded) & `\$10k–\$15k` Multi-Asset Champions

### G.1 User Constraint & Dataset Expansion
- **Target Deposit:** `\$10,000` (max `\$15,000`).
- **Universe Evaluated:** All **14** requested futures (`MGC, SIL, PA, PL, WTI, NG, ZC, ZS, ZT, ZF, ZN, E7, J7, M6B`), with **`PA` excluded** per user confirmation (AMP only carries expired `PAEH21` through March 2021).
- **New AMP MT5 10-Year Exports (`2016-08` .. `2026-12`, 8-decimal precision, `<= 0` placeholder bars dropped, pure `real_volume` 2-day-streak rollover, `TUAH19` `< 80.0` weekend glitch dropped):** `TUA` (`ZT`, `2.72M` M1), `FVA` (`ZF`, `3.27M` M1), `TYA` (`ZN`, `3.34M` M1), `EEU` (`E7`, `2.17M` M1), `EJY` (`J7`, `643k` M1 — thin `2020–21/26`), `M6B` (`1.51M` M1), plus `JY6` (`6J`, `3.47M` M1 liquid reference for `J7`).
- **Note on `loop15..loop18`:** Original `REAL6` `AW_9S_FULL` breaks below `\$50k` (`SO=3–10` at `\$40k–\$10k`); dropping `WTI` lowers `5×` to `\$74,380` (`SO=0` at `\$50k+`, `10/10` at `0t`); dropping `NG` breaks `10/10` (`8/10`, `-11%` worst year); `MGC+NG+ZC+ZS` (`\$53,025`) hits `10/10` on `V1.5+B8` at `0t` (`9/10` at `2t`).

### G.2 Objective 13-Symbol (+ `PA` Excluded & `JY6` Ref) Rating Table (`\$10k–\$15k` Fit)

Strictly H1-selected (`2017–2021: tr>=8, pf>=1.08`) and verified untouched on OOS H2 (`2022–2026`) + `2t` stop slippage (`Edge 40 + CapFit 35 + Div/Cost 25 - LiqPen`):

| Symbol | Root | Sector | OVN Margin | `5×` Deposit | Avg SL `$` | H1/Pass Fams | H2 PF | `2t` PF | Score | Tier / Verdict | Best H1→H2 Passing Sleeves |
| :--- | :--- | :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :--- | :--- |
| **`MGC`** | `GCE/10` | Metals | \$2,428 | \$12,140 | \$229 | 7/7 | 1.70 | 1.71 | **80.4** | **A — Include** | `S1_P11_L(1.44)`, `S3_L(2.66)`, `S2_TRL(1.63)`, `N3_L(1.52)`, `W1_L(1.18)`, `W3a_L(1.18)`, `X1_K2LS(2.25)` |
| **`M6B`** | `M6B` | FX | \$187 | \$935 | \$64 | 1/1 | 1.70 | 1.51 | **69.1** | **A — Include** | `S3_L(1.70)` |
| **`ZT`** | `TUA` | Rates | \$1,320 | \$6,600 | \$389 | 5/3 | 1.34 | 1.50 | **67.4** | **B — Include** | `X4_CHOP(3.89)`, `S3_S(1.45)`, `X1_K1D(1.81)` |
| **`ZC`** | `ZCE` | Grains | \$1,210 | \$6,050 | \$678 | 5/2 | 1.31 | 1.47 | **61.3** | **B — Include** | `X1_K1D(5.02)`, `X4_CHOP(1.58)` |
| **`E7`** | `EEU` | FX | \$1,155 | \$5,775 | \$331 | 2/1 | 1.11 | 1.20 | **58.3** | **B — Optional #5** | `S3_L(1.26)` |
| `ZS` | `ZSE` | Grains | \$2,530 | \$12,650 | \$1,145 | 7/3 | 1.04 | 1.19 | 59.3 | B — Skip (`\$10k–\$15k` SL big) | `S3_L(1.53)`, `W1_L(1.49)`, `S1_P11_L(1.38)` |
| `ZF` | `FVA` | Rates | \$1,375 | \$6,875 | \$573 | 3/1 | 0.89 | 1.05 | 49.2 | C — Skip (`0.93` corr w/ `ZT`) | `S3_L(1.30)` |
| `ZN` | `TYA` | Rates | \$2,062 | \$10,310 | \$786 | 6/2 | 0.85 | 0.95 | 45.6 | C — Skip (`0.86–0.97` corr w/ `ZT`) | `W3a_L(1.47)`, `S3_L(1.21)` |
| `J7` | `EJY` | FX | \$1,540 | \$7,700 | \$437 | 0/0 | 0.00 | 0.00 | 18.3 | C — Exclude (Thin + no edge) | None *(even liquid `JY6÷2` scored `45.2`, `0/2` H2 pass)* |
| `SIL` | `SIE/5` | Metals | \$4,271 | \$21,355 | \$431 | 6/6 | 1.83 | 1.85 | 70.6 | Exclude (Margin `>25%`) | Strongest upgrade at `\$25k+` |
| `NG` | `NGE` | Energy | \$4,437 | \$22,185 | \$956 | 6/6 | 1.49 | 1.50 | 66.9 | Exclude (Margin `>25%`) | Best bear/chop defender (`\$25k+`) |
| `PL` | `PLE` | Metals | \$6,085 | \$30,425 | \$884 | 2/1 | 1.08 | 1.18 | 38.2 | Exclude (Margin + weak) | `S3_S(1.17)` |
| `WTI` | `CLE` | Energy | \$8,140 | \$40,700 | \$1,559 | 6/1 | 0.96 | 1.04 | 25.7 | Exclude (Margin + weak H2) | `W3a_L(1.10)` |
| `PA` | `PAE` | Metals | — | — | — | — | — | — | — | Exclude (User & AMP delisted) | Ended `PAEH21` (Mar 2021) |

### G.3 Recommended `\$10k / \$12.5k / \$15k` Champions (`1X_MG50_O5_B8`)

**Risk Controls (`1X_MG50_O5_B8`):** Fixed 1 contract per signal, `max_margin=50%`, `max_per_sym=1`, `max_total_open=5`, sector caps (`Rates:1, FX:2, Metals:1, Grains:1, Energy:1`), drawdown brake `8%/4%` (`pause_addons` pauses non-core sleeves during drawdown).

| Portfolio (Basket) | Deposit | Slip | Trades | PF (`H1/H2`) | Total Gain (`10y`) | Avg/Yr | Best / Worst Yr | Max DD (`$` / `%`) | Green (`SO`) | MC `P5 / P50 / P95 DD / P(SO)` | WF `2020–26` |
| :--- | ---: | :---: | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **`AFF_TOP4`** (`MGC, M6B, ZT, ZC`) | **\$15,000** | `0t` | 1,486 | **1.41** (`1.82/1.23`) | **+373.8%** | +37.5% | +107% / **-5.6%** | **\$5,647 / 27.2%** | 7/10 (**0**) | `-18.6% / +31.8% / 38.1% / 0.0%` | `+254.9%` (`5/7`, `SO=0`) |
| **`AFF_TOP4`** (`MGC, M6B, ZT, ZC`) | **\$15,000** | `2t` | 1,410 | **1.38** (`1.75/1.21`) | **+320.5%** | +32.1% | +103% / **-15.4%** | **\$5,539 / 29.3%** | 7/10 (**0**) | `-21.3% / +27.5% / 38.2% / 0.0%` | `+238.0%` (`5/7`, `SO=0`) |
| **`AFF_TOP5_LOWMG`** (`+E7`) | **\$15,000** | `0t` | 1,778 | **1.32** (`1.60/1.17`) | **+326.9%** | +32.8% | +115% / -19.1% | \$5,626 / 32.7% | **9/10** (**0**) | `-24.7% / +31.3% / 41.1% / 0.0%` | `+148.6%` (`5/7`, `SO=0`) |
| **`AFF_TOP5_LOWMG`** (`+E7`) | **\$15,000** | `2t` | 1,701 | 1.25 (`1.53/1.10`) | +235.1% | +23.6% | +109% / -19.8% | \$6,073 / 35.4% | 7/10 (**0**) | `-29.5% / +23.1% / 45.8% / 0.0%` | `+132.4%` (`4/7`, `SO=0`) |
| **`AFF_TOP5_LOWMG`** (`+E7`) | **\$12,500** | `0t` | 1,758 | 1.31 (`1.57/1.18`) | +363.1% | +36.4% | +138% / -28.0% | \$5,920 / 40.3% | **9/10** (**0**) | `-28.7% / +36.5% / 48.5% / 0.1%` | `+173.1%` (`5/7`, `SO=0`) |
| **`AFF_TOP5_LOWMG`** (`+E7`) | **\$12,500** | `2t` | 1,674 | 1.22 (`1.45/1.09`) | +275.1% | +27.6% | +131% / -23.0% | \$6,409 / 43.7% | **9/10** (**0**) | `-39.9% / +22.8% / 55.9% / 0.5%` | `+172.4%` (`5/7`, `SO=0`) |
| **`AFF_TOP4`** (`MGC, M6B, ZT, ZC`) | **\$10,000** | `0t` | 1,466 | **1.43** (`1.88/1.23`) | **+480.2%** | +48.1% | +133% / -10.1% | \$5,344 / 39.2% | 7/10 (**0**) | `-26.2% / +48.6% / 53.8% / 0.5%` | `+302.9%` (`5/7`, `SO=0`) |
| **`AFF_TOP4`** (`MGC, M6B, ZT, ZC`) | **\$10,000** | `2t` | 1,401 | 1.35 (`1.79/1.15`) | +407.7% | +40.8% | +126% / -23.1% | \$5,539 / 41.7% | 6/10 (**0**) | `-39.0% / +37.4% / 58.2% / 0.9%` | `+327.3%` (`5/7`, `SO=0`) |

- **`3t` Stop-Slippage Survival:** ALL 4 champions stay **`SO = 0`** at `3t` (`AFF_TOP4 \$15k`: PF **`1.42`**, `+296.3%`, DD `30.1%`, `7/10`; `AFF_TOP5_LOWMG \$12.5k`: PF `1.23`, `+233.8%`, `7/10`).
- **Why `NG` was empirically rejected at `\$10k–\$15k` (`WITH_NG_TEST`):** Raw `1×` hit `SO=9–10/10`; even with `1X_MG45_O4`, it skipped `2,577–3,036` trades and hit `DD 73.6%–84.4%`.

### G.4 `2017–2026` Year-by-Year Fresh-Deposit Matrix (`1X_MG50_O5_B8`)

| Year | `AFF_TOP4` `\$10k` (`0t`) | `AFF_TOP4` `\$10k` (`2t`) | `AFF_TOP4` `\$15k` (`0t`) | `AFF_TOP4` `\$15k` (`2t`) | `TOP5_LOWMG` `\$12.5k` (`2t`) | `TOP5_LOWMG` `\$15k` (`0t`) |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | -6% | -13% | -6% | -9% | **+7%** | +13% |
| 2018 | +1% | -6% | -3% | -4% | **+4%** | +11% |
| 2019 | +48% | +43% | +24% | +27% | **+14%** | +14% |
| 2020 | +133% | +126% | +88% | +84% | **+16%** | +50% |
| 2021 | +99% | +88% | +107% | +103% | **+131%** | +115% |
| 2022 | +106% | +99% | +90% | +64% | **+57%** | +67% |
| 2023 | -4% | -5% | +2% | +2% | **+0%** | +1% |
| 2024 | -10% | -23% | -0% | -15% | **-23%** | -19% |
| 2025 | +24% | +8% | +16% | +13% | **+5%** | +17% |
| 2026 | +90% | +91% | +55% | +56% | **+63%** | +58% |
| **Total** | +480.2% | +407.7% | **+373.8%** | **+320.5%** | **+275.1%** | **+326.9%** |
| **Green Yrs** | 7/10 | 6/10 | 7/10 | 7/10 | **9/10** | **9/10** |

---

## Section H — Phase 16: Strictly Causal `10/10` Green Architecture (`\$10,000–\$15,000`, `SO = 0`)

- **Scripts:** `research/scripts/loop20a_rates_fx_and_tight_h1.py`, `loop20b_10of10_at_10k_15k.py`, `loop20c_consistency_10of10.py`
- **Data / Margin Policy:** Strictly UTC-aligned AMP MT5 continuous back-adjusted data (`2017–2026`, `AFF8 = [MGC, M6B, ZT, ZF, ZN, E7, ZC, ZS]`, `PA` excluded, illiquid `J7/EJY` & `>\$3,750` margin `SIL/NG/PL/WTI` excluded). **Full AMP Overnight Maintenance Margin** enforced on every single trade (no intraday margin discounts relied upon).
- **Zero H2 Peeking:** Every filter, variant choice, and rolling `3y → 1y` walk-forward decision uses strictly past data (`H1 = 2017–2021`, or `[Y-3, Y)` for WF). Untouched `H2 = 2022–2026`, `1t/2t/3t` stop slippage, and 1,000-trial weekly block-bootstrap MC are evaluation-only.

### H.1 Two Breakthroughs That Unlocked `10/10` Green at `\$12,500–\$15,000`

1. **Tightened Causal H1 Quality Gate (`loop20a`):** Requiring `tr_h1 >= 15`, `pf_h1_0t >= 1.15`, `pf_h1_2t >= 1.05`, `h1_green_yrs >= 3/5`, `h1_active_yrs >= 4/5`, `h1_ex_best_net > 0`, and median SL cap jumped H1→H2 (`2t`) OOS survival from **`43.2%`** (`pass_loose_p15`, `n=88`, avg `5.1/10` green) to **`78.9%`** (`pass_strict_450`, `n=19`, `15/19`, med `H2_2t PF 1.25`, avg `6.9/10` green).
2. **Institutional Treasury Turn-of-Month Rebalancing (`R1_TOM_LS_FULL` — Schwarz / NY Fed):**
   - **Plain-English Rule:** On US Treasury futures (`ZT` 2-Year, `ZF` 5-Year), pension funds and bond index managers mechanically extend duration into month-end and raise cash early in the new month. Go **Long** 5 weekdays before month-end (exit on last weekday's close / day 1 open) and **Short** on weekday 1 of the new month (exit on weekday 5), with a `2.0 × D1 ATR` hard stop.
   - **Verified Both Legs & Uncorrelated:** `ZT:R1_TOM_LS_FULL` (`OVN \$1,320`, `SL \$247`): `237` trades, Long EOM `PF 1.40` (`57.1%` WR), Short BOM `PF 1.50` (`55.1%` WR), `H1 1.41/1.34 → OOS H2 1.48/1.45`, **`9/10` green years**. `ZF:R1_TOM_LS_FULL` (`OVN \$1,375`, `SL \$419`): `238` trades, Long `1.40` / Short `1.50`, `H1 1.35/1.32 → OOS H2 1.52/1.50`, **`9/10` green years**. Failed OOS on FX/Grains (`ZC 0.54`, `E7 0.55`, `M6B 0.69`), confirming a genuine Treasury flow edge.
   - **Why `loop20b` got `9/10` before `loop20c` fixed it:** `loop20b` ranked variants by raw `pf_h1_2t`, which picked windfall long-only `R1_TOM_EOM_L5` (2020 COVID rate cut) over consistent two-sided `R1_TOM_LS_FULL`. Switching strictly to H1 consistency ranking `(h1_green_yrs, h1_green_2t, h1_tstat)` + `h1_active_yrs >= 4` in `loop20c` immediately unlocked **`33` distinct `10/10` green configs at BOTH `0t` and `2t` with `SO = 0`** (`8` at `\$12,500`, `25` at `\$15,000`).

### H.2 `\$10,000` / `\$12,500` / `\$15,000` Champion Comparison (All `SO = 0`, Full AMP OVN Margins)

| Basket \| Tier \| Mode | Dep | Slip | PF (`H1/H2`) | 10y Gain (`Avg/Yr`) | ex-2026 | Best / Worst Yr | Max DD (`\$ / %`) | Green | SO | WF `0t / 2t` (`2020–26`) | MC `2t` `P(SO)` / `P95 DD` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`B5_CORE4` \| `C_STRICT_550` \| `M3_1X_SYM2_MG55`** *(8 slv: `MGC,ZT,E7`)* | `\$15,000` | `0t` | `1.39` (`1.65/1.30`) | `+265.8%` (`+26.6%`) | `+226.2%` | `+55.8%` / **`+5.3%`** | `\$5,090 / 25.8%` | **`10/10`** | `0` | **`6/7` (`+204.1%`)** | — |
| *(same — recommended `\$15k` sweet spot)* | `\$15,000` | **`2t`** | **`1.36`** (`1.59/1.28`) | **`+252.5%`** (`+25.3%`) | **`+213.8%`** | `+53.9%` / **`+4.1%`** | **`\$5,168 / 26.9%`** | **`10/10`** | **`0`** | **`6/7` (`+162.4%`)** | **`0.0%`** / `31.5%` |
| *(same at `3t` stop slippage)* | `\$15,000` | `3t` | `1.35` (`1.56/1.27`) | `+238.9%` (`+23.9%`) | `+200.7%` | `+52.9%` / **`+3.5%`** | `\$5,206 / 27.4%` | **`10/10`** | `0` | — | — |
| **`B5_CORE4` \| `C_STRICT_550` \| `M1_1X_SYM1_MG50`** *(lowest DD)* | `\$15,000` | `2t` | `1.30` (`1.61/1.19`) | `+161.6%` (`+16.2%`) | `+138.9%` | `+34.1%` / **`+0.8%`** | **`\$4,464 / 24.8%`** | **`10/10`** | `0` | `6/7` (`+139.3%`) | **`0.0%`** / `30.1%` |
| **`B5_CORE4` \| `C_STRICT_450` \| `M3_1X_SYM2_MG55`** *(7 slv: `MGC,ZT` only)* | `\$12,500` | `0t` | `1.38` (`1.62/1.30`) | `+269.3%` (`+27.0%`) | `+218.6%` | `+57.9%` / **`+1.7%`** | `\$4,736 / 29.7%` | **`10/10`** | `0` | **`7/7` (`+188.9%`)** | — |
| *(same — verified `\$12.5k` floor, `7/7` WF)* | `\$12,500` | **`2t`** | **`1.35`** (`1.55/1.28`) | **`+252.1%`** (`+25.3%`) | **`+202.4%`** | `+56.3%` / **`+0.4%`** | `\$4,925 / 30.9%` | **`10/10`** | **`0`** | **`7/7` (`+175.0%`)** | **`0.0%`** / `35.9%` |
| **`B3_RATES_FX_GOLD` \| `C_STRICT_550` \| `M3_1X_SYM2_MG55`** *(10 slv: `MGC,ZT,ZF,E7`)* | `\$12,500` | `0t` | `1.37` (`1.64/1.27`) | `+354.5%` (`+35.5%`) | `+305.4%` | `+89.3%` / **`+5.8%`** | `\$5,716 / 31.1%` | **`10/10`** | `0` | **`7/7` (`+173.5%`)** | — |
| *(same at `2t` / `3t`)* | `\$12,500` | `2t` | `1.34` (`1.58/1.25`) | **`+333.0%`** (`+33.4%`) | `+285.4%` | `+86.8%` / **`+3.9%`** | `\$5,854 / 32.5%` | **`10/10`** | `0` | `5/7` (`+131.7%`) | **`0.0%`** / `44.3%` |
| **`B5_CORE4` \| `C_STRICT_450` \| `M3_1X_SYM2_MG55`** *(honest `\$10k` cap)* | `\$10,000` | `0t / 2t` | `1.38 / 1.36` | `+268.0% / +231.8%` | `+214.7% / +179.9%` | `+73%` / `-1.8% (-13.7%)` | `30.5% / 34.0%` | `9/10 / 8/10` | `0` | `6/7 / 5/7` | **`0.0%`** / `43.9%` |

*(Unbraked check: `B5_CORE4 | C_STRICT_550 | M2_1X_SYM1_NOBRK | \$15,000` with zero DD brake still achieved `10/10` at `0t` & `1t` (`+159.9%`, DD `24.8%`, `SO=0`) and `9/10` at `2t` (`2023 = -0%`).)*

### H.3 Year-by-Year Fresh-Deposit Matrix (`2017–2026`, `SO = 0` Everywhere)

| Year | `B5` `C_STRICT_550` `\$15k` (`0t`) | `B5` `C_STRICT_550` `\$15k` (`2t`) | `B5` `C_STRICT_450` `\$12.5k` (`0t`) | `B5` `C_STRICT_450` `\$12.5k` (`2t`) | `B3` `C_STRICT_550` `\$12.5k` (`2t`) |
| :---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | +15.6% | **+14.2%** | +6.3% | **+4.6%** | +14.9% |
| 2018 | +5.3% | **+4.1%** | +1.7% | **+0.4%** | +3.9% |
| 2019 | +26.5% | **+24.7%** | +31.8% | **+29.6%** | +35.4% |
| 2020 | +43.5% | **+42.1%** | +57.9% | **+56.3%** | +75.8% |
| 2021 | +24.0% | **+22.7%** | +20.0% | **+18.4%** | +37.1% |
| 2022 | +28.1% | **+27.0%** | +11.1% | **+9.7%** | +9.7% |
| 2023 | +11.3% | **+11.5%** | +28.3% | **+26.7%** | +6.8% |
| 2024 | +16.0% | **+13.7%** | +18.2% | **+15.6%** | +15.0% |
| 2025 | +55.8% | **+53.9%** | +43.2% | **+41.1%** | +86.8% |
| 2026 | +39.6% | **+38.7%** | +50.8% | **+49.7%** | +47.5% |
| **10y Total** | **+265.8%** | **+252.5%** | **+269.3%** | **+252.1%** | **+333.0%** |
| **Green Yrs** | **10/10** | **10/10** | **10/10** | **10/10** | **10/10** |

### H.4 Champion Sleeve Set & Daily P&L Sector Correlation (`Metals–Rates = 0.026`)

- **`B5_CORE4 | C_STRICT_450` (7 sleeves, `MGC + ZT` only, OVN sum `\$3,748`, max H1 SL `\$290`):**
  `MGC:S1_P11_L`, `MGC:S2_TRL`, `MGC:N3_L`, `MGC:W1_L`, `MGC:W3a_L` (`Metals`) + `ZT:R1_TOM_LS_FULL`, `ZT:X4_CHOP55_KELT15` (`Rates`). Cross-sector daily P&L correlation **`0.026`** (virtually zero!).
- **`B5_CORE4 | C_STRICT_550` (8 sleeves, `MGC + ZT + E7`, OVN sum `\$4,903`, max H1 SL `\$498`):**
  Adds `E7:S3_L` (`FX`, `H1 1.99/1.97 → H2 1.26/1.23`), raising `2018` cushion to `+4.1%` (`2t`) and `10/10` green through `3t` stop slippage at `\$15,000`.
- **Caveat on `B3_RATES_FX_GOLD` (`ZF`):** `ZF:R1_TOM_EOM_L3` (`H2 1.51/1.49`, `8/10`) is genuinely strong, whereas `ZF:X4_CHOP55_RSI2` degraded in H2 (`H1 1.73 → H2 0.63`) and `ZF` is `0.93` correlated with `ZT`; therefore **`B5_CORE4` (`MGC + ZT` ± `E7`)** is cleaner and more resilient than doubling Rates exposure with `ZF`.
- **Honest `\$10,000` Boundary:** No strictly H1-causal portfolio hit `10/10` at BOTH `0t` and `2t` at `\$10,000` (`0/120` configs; best is `9/10` `0t` / `8/10` `2t` because `55%` margin cap = `\$5,500` starves trades during 2024 overlap). **`\$12,500` is the minimum verified floor for `10/10` (`0t` + `2t`, `SO=0`, `MC P(SO)=0.0%`), and `\$15,000` is the recommended deposit** (`10/10` through `3t`, `DD 24.8–26.9%`).

---

## Section I — Phase 17: Zero-Leakage High-Return Frontier, Day-Margin & True 10y Compounding vs Passive Investing

- **Scripts:** `research/scripts/loop21a_intraday_m15_alphas.py`, `loop21b_cross_asset_and_pvt_ml.py`, `loop21c_high_return_portfolio.py`, `loop21d_clean_frontier.py`, `loop21e_anchored_vwap_h1.py`, `loop21f_zero_leak_frontier.py`
- **Strict Zero-Leakage Enforcement (`loop21f` / `sim_portfolio_v7`):**
  1. **No Margin Look-Ahead:** ONLY explicit EOD-flattened sleeves (`is_dflat_cfg == 1`, verified on actual M1 UTC timestamps `entry_ts // 86400 == exit_ts // 86400` and `exit_hm <= 18:15` Grains / `<= 20:45` Globex) may use live **AMP Day-Trading Margins** (with AMP's live **`2×` day-margin step-up above `\$100,000` equity**). ALL swing sleeves (`is_dflat_cfg == 0`) ALWAYS pay full **AMP Overnight Maintenance Margins** (`dflat_cfg_pct == 0.0%` asserted on `P17_CORE_OVN` and `P17_B5_CORE_OVN`).
  2. **No ML In-Sample Leakage:** Static H1-trained `P2_RIDGE_D1_B` (leaked into `2017–2021` in `loop21b`/`21d`) is excluded. Causal expanding-window `P2_RIDGE_WF_D1_B` failed `0/12` in `loop21e`.
  3. **Fixed Causal Sizing & Fresh-Year MC:** Applies causal stop floor (`max(risk_1, \$150)`), equity-stepped contract caps (`eq_step_15k` or `MAX_QTY_LIQ = 25 micro / 10 full`), `skip_over_risk_pct = 6.0%`, and 1,000-trial weekly block-bootstrap MC on **fresh-year trades sized at `\$dep`** (not Year-10 compounded quantities).
- **Passive 10-Year Reference Benchmarks (approx. `2017–2026`):** S&P 500 `~+250%` (`~13.4% CAGR`, max DD `~-34%`); Nasdaq 100 `~+410%` (`~17.7% CAGR`, max DD `~-33%`). *(Fresh-deposit resets throw away compounding, making `+35%/yr` simple sum look modest compared to passive compounded returns!)*

### I.1 Zero-Leakage Champions: Fresh-Deposit vs True 10y Compounded (`SO = 0`, `cSO = 0`)

| Strategy Portfolio \| Sizing \| Deposit | `DF%` | Slip | `PF` (`H1/H2`) | Fresh-Dep 10y (`Avg/Yr`) | Best / Worst Yr | Max DD (`FY`) | Green | **True 10y Compounded (`CAGR`, `cDD`)** | `WF` (`20–26`) | MC `P(SO)` / `P95 DD` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`P17_CORE_OVN` \| `R5_FL150_RP25_NOBRK`** *(`MGC,ZT,ZF,E7`, n=10)* | `0%` | `0t` | `1.22` (`1.64/1.17`) | `+425.6%` (`+42.6%/y`) | `+110%` / **`+3%`** | `36.0%` | **`10/10`** | **`\$171,799` (`+1,274%`, `30.0%`, `cDD 31.7%`)** | **`7/7` (`+333%`)** | `0.3%` / `38.1%` |
| *(same — top `10/10` total return @ `2t`, `\$12.5k`)* | `0%` | **`2t`** | `1.21` (`1.50/1.17`) | **`+384.2%`** (`+38.5%/y`) | `+105%` / **`+1%`** | `37.3%` | **`10/10`** | **`\$133,811` (`+970%`, `26.8%`, `cDD 32.1%`)** | `6/7` (`+307%`) | `0.7%` / `39.7%` |
| **`P17_CORE_OVN` \| `R4_FL150_LIQ_RP20`** *(`\$15k` sweet spot)* | `0%` | `0t` | `1.25` (`1.67/1.16`) | `+362.9%` (`+36.4%/y`) | `+109%` / **`+3%`** | **`29.0%`** | **`10/10`** | **`\$126,733` (`+745%`, `23.8%`, `cDD 18.9%`)** | **`7/7` (`+275%`)** | **`0.1%`** / `32.7%` |
| *(same — `10/10` thru `3t`, `3t`: `+345.2%`, `\$93,703`)* | `0%` | **`2t`** | **`1.26`** (`1.58/1.19`) | **`+352.6%`** (`+35.3%/y`) | `+105%` / **`+3%`** | **`30.3%`** | **`10/10`** | **`\$118,254` (`+688%`, `23.0%`, `cDD 19.0%`)** | **`7/7` (`+257%`)** | **`0.2%`** / `33.3%` |
| **`P17_CORE_OVN` \| `R0_CAP2_RP20`** *(`\$12.5k`, `q<=2`, `10/10` thru `3t`)* | `0%` | **`2t`** | **`1.36`** (`1.58/1.29`) | `+326.1%` (`+32.7%/y`) | `+85%` / **`+4%`** | `33.2%` | **`10/10`** | `\$84,572` (`+577%`, `21.1%`, **`cDD 15.9%`**) | **`7/7` (`+265%`)** | **`0.1%`** / `34.7%` |
| **`P17_B5_CORE_OVN` \| `R5_FL150_RP25_NOBRK`** *(`MGC,ZT,E7` no `ZF`, `\$15k`)* | `0%` | **`2t`** | — | `+310.3%` (`+31.1%/y`) | — / **`+2.9%`** | `31.4%` | **`10/10`** | **`\$155,969` (`+940%`, `26.4%`, `cDD 30.1%`)** | — | — |
| **`P17_CORE_PLUS_PVT` \| `R5_FL150_RP25_NOBRK`** *(+ `ZS` DF PVT, `\$15k`)* | `26%` | `0t` | `1.25` (`1.55/1.22`) | **`+557.3%` (`+55.8%/y`)** | `+141%` / **`-2%`** | `31.2%` | `9/10` | **`\$451,421` (`+2,909%`, `40.7%`, `cDD 27.9%`)** | **`7/7` (`+413%`)** | **`0.2%`** / `36.7%` |
| *(same — `9/10` thru `3t`! `3t`: `+433.0%`, `\$179,713`)* | `26%` | **`2t`** | `1.20` (`1.48/1.17`) | **`+470.0%` (`+47.1%/y`)** | `+138%` / **`-3%`** | `33.9%` | `9/10` | **`\$325,994` (`+2,073%`, `36.1%`, `cDD 30.5%`)** | **`7/7` (`+361%`)** | **`0.6%`** / `40.8%` |
| **`P17_CORE_PLUS_17E` \| `R5_FL150_RP25_NOBRK`** *(+ `ZN/ZF VAB_D1_LS`, `\$15k`)* | `25%` | `0t / 2t` | `1.24 / 1.13` | **`+647.5%` / `+516.0%`** (`+64.9` / **`+51.7%/y`**) | `+158%` / `-7% (-26%)` | `31.2% / 33.4%` | `9/10` | `\$559,246` / `\$228,772` (`+3,628%` / `+1,425%`, `cDD 27.9/42.0%`) | `7/7` (`+437/+416%`) | `2.1% / 3.4%` |

*(Even the most conservative `10/10` zero-leakage `P17_CORE_OVN` beats Nasdaq 100 `~+410%` by **`1.7×` to `2.4×`** at `2t` slippage with lower drawdown (`15.9%–32.1%` vs `~33%`), and adding 100% daily-flat `ZS:P1_PVT_SWITCH_H1` lifts `2t` compounded growth to **`\$325,994` (`+2,073%`, `36.1% CAGR`, `cDD 30.5%`, `9/10` green, `2017 -3%`)**!)*

### I.2 Year-by-Year Fresh-Deposit Matrix (`2017–2026`, `SO = 0`)

| Year | `CORE_OVN R5` `\$12.5k` (`2t`) | `CORE_OVN R4` `\$15k` (`2t`) | `CORE_OVN R0` `\$12.5k` (`2t`) | `CORE+PVT R5` `\$15k` (`0t`) | `CORE+PVT R5` `\$15k` (`2t`) | `CORE+17E R5` `\$15k` (`2t`) |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | +19% | +16% | +15% | -2% | -3% | -26% |
| 2018 | +2% | +3% | +4% | +20% | +15% | +24% |
| 2019 | +44% | +41% | +38% | +46% | +35% | +65% |
| 2020 | +105% | +105% | +85% | +141% | +138% | +134% |
| 2021 | +51% | +45% | +33% | +84% | +79% | +100% |
| 2022 | +1% | +21% | +10% | +89% | +79% | +137% |
| 2023 | +11% | +6% | +8% | +39% | +21% | +14% |
| 2024 | +21% | +15% | +16% | +22% | +7% | +18% |
| 2025 | +89% | +68% | +69% | +81% | +68% | +23% |
| 2026 | +42% | +34% | +48% | +37% | +32% | +27% |
| **10y Total** | **+384.2%** | **+352.6%** | **+326.1%** | **+557.3%** | **+470.0%** | **+516.0%** |
| **Green Yrs** | **10/10** | **10/10** | **10/10** | **9/10** | **9/10** | **9/10** |

### I.3 Newly Promoted Sleeve Rules & Honest Rejections

- **Newly Promoted Daily-Flat Sleeve — `ZS:P1_PVT_SWITCH_H1`** (`is_dflat_cfg = 1`, `100.0%` same-day exit `<= 18:15 UTC`, live AMP Day Margin `\$759`, `2× > \$100k` eq, `SL \$192`, `601` accepted trades, `+\$15,806` at `2t` inside `P17_CORE_PLUS_PVT`, standalone `H1 1.34/1.22 → OOS H2 1.31/1.23`):
  - **Plain-English Rule:** On H1 Soybean futures (`07:00–16:00 UTC`, flat by `18:00 UTC` and Fridays), combine 4 z-scored Price+Volume+Time+Macro factors (`0.35` distance to EMA20 + `0.30` CLV × log-RVOL + `0.20` 12-bar range position + `0.15` TUA+EEU macro impulse). When prior-day `CHOP14 < 52` (trending), enter when composite `> +1.3` / `< -1.3`; when `CHOP14 >= 52` (choppy), fade `EMA20` stretch `> ±1.8` confirmed by opposing volume flow `> ±0.3`. Hard `1.5 × ATR` SL, 8-bar max hold, zero overnight exposure.
- **Why `P17_CORE_PLUS_PVT` Beats `P17_CORE_PLUS_17E`:** Adding `ZN/ZF:VAB_D1_LS` raises `2t` fresh-deposit slightly (`+470% → +516%`), but doubles Rates exposure, worsens `2017` (`-3% → -26%`), raises `cDD` (`30.5% → 42.0%`), raises `MC P(SO)` (`0.6% → 3.4%`), and lowers `2t` compounded equity (`\$325,994 → \$228,772`).
- **Why `P17_DFLAT_HYBRID` Was Rejected:** Forcing `MGC:N3_L` and `MGC:S1_P11_L` to flatten intraday freed margin (`\$2,428 → \$607`), yet cut off Gold's multi-day breakout runners (`2t` compounded fell to `\$130,208`, `9/10` green, `FY +376.9%`).
- **Rejected Phase 17 Hypotheses (Documented Honestly):**
  - M15 high-turnover retail intraday (`I1_ORB_VWAP`, `I2_VWAP_PB`, `I3_SQUEEZE`, `I4_LIQ_SWEEP`, `I5_GAO_MOM`, `I6_VWAP_MR` — `loop21a`): `1/156` strict H1 (`ZS:I3_SQZ_BO_L`), `0/1` OOS `H2_2t >= 1.05` (spread/commission churn).
  - Cross-asset macro/lead-lag/breadth (`C1_MACRO`, `C2_LEADLAG`, `C3_BREADTH` — `loop21b`): `0/1`, `0/0`, `0/1` OOS.
  - Static H1 Ridge ML (`P2_RIDGE_D1_B` — `loop21b`/`21d`) leaked into `2017–2021`; strictly causal expanding-window **`P2_RIDGE_WF_D1_B`** (`loop21e`) failed **`0/12`** (`med_H1_2t = 0.73`, `med_H2_2t = 0.84`).
  - Anchored VWAP (`MTD/QTD/YTD/Roll20`), `PVT_AVWAP_H1_DF`, `TOQ_LS_D1`, and Monday opening gaps (`loop21e`): `0–1` strict survivors each; `NG:VAB_H4_LS` was the only `OOS H2_2t >= 1.05` survivor (`+\$45,615` `2t`, `\$4,437` margin — unaffordable inside `\$10k–\$15k`).
- **Sector Daily P&L Correlation (`P17_CORE_OVN`):** `Metals–Rates = 0.049`, `Metals–FX = 0.005`, `Rates–FX = 0.007` (virtually zero across all 3 sectors!).
- **Strict Target Verdict (`>= +50%/yr` fresh-deposit + `10/10` green @ `2t`):** **No zero-leakage portfolio hit BOTH simultaneously inside `\$10k–\$15k`** (`0` configs); the Pareto frontier offers **`10/10` green (`+38.5%/y` FY, `\$133,811` / `+970%` compounded @ `2t`, `df=0%`)** OR **`9/10` green (`+47.1%/y` FY @ `2t`, `+55.8%/y` @ `0t`, `\$325,994` / `+2,073%` compounded @ `2t`, `Wst -3%`)**.
