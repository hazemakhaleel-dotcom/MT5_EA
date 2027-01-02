# SHATrade Python Research Suite

This folder archives the complete Python & compiled C++20 backtesting suite, historical experiment CSVs, research ledger, winning-strategies playbook, and V1.0–V2.4c 6-Block validation reports behind the SHATrade futures strategies.

> **Building a new strategy?** Use the clean, reusable, swappable 6-Block SDK in [`python_framework/`](../python_framework/README.md) instead of duplicating scripts in `research/`.

## Folder Layout

```text
research/
├── README.md                        # This guide
├── Winning_Strategies_Playbook.md   # Clean rules & test results (Phases 1-17)
├── SHATrade_Research_Ledger.md      # Full chronological log (Phases 1-17)
├── V1_6Block_Stage1_Stage2_Report.md # V1.0 6-Block Stage 1 & 2 validation
├── V1_4_6Block_Validation_Report.md # V1.4 6-Block graduation audit
├── V2_3_Validation_Report.md        # V2.3/V2.3a Stage 3 validation report
├── V2_4_Validation_Report.md        # V2.4c Stage 3 validation report
├── scripts/                         # All Python engines, loops (Phase 1-17 & V1-V2.4c)
│   ├── mt5_parity_engine.py         # C++20 M1 Model=1 Bid/Ask parity simulator (REAL6 default)
│   ├── sr_tl_lib.py                 # Causal S/R zones, pivot trendlines & MTF merge
│   ├── loop7a_sleeve_opt.py         # Frame builders & Phase 7 sleeve optimization
│   ├── loop9a_m1_all_sleeves.py     # Phase 9A M1 audit of S1..S5
│   ├── loop9b_m1_optimize_and_explore.py  # Phase 9B optimization + N1/N2/N3 discovery
│   ├── loop10_fresh_year_and_portfolio.py # Phase 10 fresh-year resets & shared-account sims
│   ├── loop11a_deep_opt_winners.py  # Phase 11 Track 1 deep opt of S1/S2/S3/N1/N3
│   ├── loop11b_new_web_strategies.py # Phase 11 Track 2 web-researched W1..W6 scan
│   ├── loop11c_combined_upgrade.py  # Phase 11 upgraded combined portfolios & 10x10 corr
│   ├── loop12a_real6_baseline.py    # Phase 12A REAL6 default universe baseline
│   ├── loop12b_untried_opts.py      # Phase 12B 7 untried optimization ideas on REAL6
│   ├── loop13a_exit_opt_6sleeves.py # Phase 13A loss-cutting exit optimization on 6 keepers
│   ├── loop13b_clean6_portfolio_validation.py # Phase 13B clean-6 portfolio, WF & MC validation
│   ├── loop14a_allweather_alphas.py # Phase 14A two-sided/short & 6 new all-weather families
│   ├── loop14b_allweather_10of10.py # Phase 14B 10/10 all-weather portfolio, 0-3t slip, WF & MC
│   ├── v1_6block_engine.py          # V1.0-V1.4 6-Block Blueprint engines & audits
│   ├── v2_3_6block_engine.py        # V2.3/V2.3a engine + v2_3_parity_core.cpp
│   ├── v2_4_6block_engine.py        # V2.4c engine, TOM canonical audit & portfolio suite
│   └── ...                          # Phases 1-8 scripts, loop15-21f & MT5 validation helpers
└── results/                         # All CSV/JSON outputs (Phase 1-17 & V1.0-V2.4c)
```

## Default Backtest Universe (`REAL6` — Physically Deliverable AMP Futures)

All future Python backtests default to `DEFAULT_UNIVERSE` / `sim_default_real6()` in `research/scripts/mt5_parity_engine.py`, using live **AMP Futures Overnight Maintenance Margins** (`5×` deposit = `$115,080` total) and real round-turn fees (`$1.50` Micros / `$4.50` Full):

| Data Root | Live AMP Symbol | Contract Size | Physical Delivery? | Overnight Margin | `5×` Initial Deposit | RT Fee |
| :--- | :--- | :--- | :-: | ---: | ---: | ---: |
| `GCE` | **`MGC`** (Micro Gold) | `10 oz` (`1/10`) | Yes (COMEX) | `$2,428` | `$12,140` | `$1.50` |
| `SIE` | **`SIL`** (Micro Silver) | `1,000 oz` (`1/5`) | Yes (COMEX) | `$4,271` | `$21,355` | `$1.50` |
| `CLE` | **`CLE`** (Full WTI Crude) | `1,000 bbl` | Yes (NYMEX) | `$8,140` | `$40,700` | `$4.50` |
| `NGE` | **`NGE`** (Full Nat Gas) | `10,000 MMBtu` | Yes (NYMEX) | `$4,437` | `$22,185` | `$4.50` |
| `ZSE` | **`ZSE`** (Full Soybeans) | `5,000 bu` | Yes (CBOT) | `$2,530` | `$12,650` | `$4.50` |
| `ZCE` | **`ZCE`** (Full Corn) | `5,000 bu` | Yes (CBOT) | `$1,210` | `$6,050` | `$4.50` |
| **Total** | **`REAL6` (`6` contracts)** | — | **6/6 Physical** | **`$23,016`** | **`$115,080`** | — |

## Data Prerequisites

Market data (`~1.1 GB` binary `M1` caches and raw CSVs) is **not** committed to Git. Follow [SHATrade_BacktestData.md](../SHATrade_BacktestData.md) for downloading the 8 back-adjusted AMP futures continuous series (`GCE, SIE, CLE, NGE, CPE, PLE, ZSE, ZCE`; `CLE >= 2020-05-01` with `+50.0` additive shift, `NGE >= 2017-01-05`) under `/home/antigravity/market_data/amp_mt5/continuous_backadjusted/<SYM>/`.

## Quick Start

Requires Python 3.12+ (`numpy`, `pandas`) and `g++` (C++20).

```bash
# Optional environment overrides for portability:
export SHATRADE_SCRATCH="$PWD/research/scripts"
export SHATRADE_M1_CACHE="$PWD/research/scripts/m1_cache"

# 1. Compile C++20 kernel & run unit/parity self-test (passes REAL6, Phase-12/13 hooks & GCE baseline):
python3 research/scripts/mt5_parity_engine.py --selftest

# 2. Audit all 5 Phase-7 sleeves on M1 Bid/Ask parity:
python3 research/scripts/loop9a_m1_all_sleeves.py

# 3. Run Phase 9B optimization + N1/N2/N3 exploration:
python3 research/scripts/loop9b_m1_optimize_and_explore.py

# 4. Run Phase 10 independent fresh-deposit yearly resets + shared-account portfolios:
python3 research/scripts/loop10_fresh_year_and_portfolio.py

# 5. Run Phase 11 deep optimization, 6 new web-researched families & portfolio upgrades:
python3 research/scripts/loop11a_deep_opt_winners.py
python3 research/scripts/loop11b_new_web_strategies.py
python3 research/scripts/loop11c_combined_upgrade.py

# 6. Run Phase 12 REAL6 default baseline & all 7 untried optimization ideas:
python3 research/scripts/loop12a_real6_baseline.py
python3 research/scripts/loop12b_untried_opts.py

# 7. Run Phase 13 loss-cutting exit optimization & clean 6-strategy portfolio validation:
python3 research/scripts/loop13a_exit_opt_6sleeves.py
python3 research/scripts/loop13b_clean6_portfolio_validation.py

# 8. Run Phase 14 all-weather bear/chop/cross-sectional alphas & 10/10 portfolio validation:
python3 research/scripts/loop14a_allweather_alphas.py
python3 research/scripts/loop14b_allweather_10of10.py

# 9. Run REAL6 deposit-survival stress tests ($10k-$115k, ex-WTI, ex-NG, 4-symbol subset):
python3 research/scripts/loop15_deposit_survival.py
python3 research/scripts/loop16_noWTI_deposit_survival.py
python3 research/scripts/loop17_noWTI_noNGE_deposit_survival.py
python3 research/scripts/loop17b_noNGE_only_deposit_survival.py
python3 research/scripts/loop18_MGC_NG_ZC_ZS_deposit_survival.py

# 10. Run Phase 15 13-symbol (+JY6 ref, PA excluded) strategy audit & $10k-$15k portfolio validation:
python3 research/scripts/loop19a_14sym_strategy_audit.py
python3 research/scripts/loop19b_10k_15k_portfolio.py

# 11. Run Phase 16 Rates/FX alphas (R1_TOM) & consistency-first 10/10 green validation ($10k-$15k):
python3 research/scripts/loop20a_rates_fx_and_tight_h1.py
python3 research/scripts/loop20b_10of10_at_10k_15k.py
python3 research/scripts/loop20c_consistency_10of10.py

# 12. Run Phase 17 M15 churn audit, PVT/cross-asset/AVWAP/Ridge-WF, & zero-leakage compounding frontier:
python3 research/scripts/loop21a_intraday_m15_alphas.py
python3 research/scripts/loop21b_cross_asset_and_pvt_ml.py
python3 research/scripts/loop21c_high_return_portfolio.py
python3 research/scripts/loop21d_clean_frontier.py
python3 research/scripts/loop21e_anchored_vwap_h1.py
python3 research/scripts/loop21f_zero_leak_frontier.py
```

Note: Compiled `*.so`, `*.npz`, `m1_cache/`, and generated `mt5_parity_core.cpp` artifacts are excluded via `.gitignore`.
