# MT5_EA — SHATrade v4.5 (Two-Bucket Portable, Hardened, Multi-Asset & AMP-Optional)

A modular, plug-and-play trading framework organized into **two strictly separated buckets** (currently implemented in MQL5 so it runs natively inside MT5 Strategy Tester & VPS), with configurable multi-asset support (Futures / Forex / Stocks) and an optional standalone broker block for **AMP Futures**:

- **Bucket 1 — Portable (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 APIs, types, enums, file I/O, `input` declarations, or AMP broker logic. Translate syntax only when moving to another platform/language.
- **Bucket 2 — Platform-Bound (`SHATrade/Platform/MT5/`):** Isolates all MT5 APIs, `<Trade/Trade.mqh>`, logging sinks, atomic file state storage (`CStateStoreMT5`), inputs (`109` non-group parameters: `INP_StrategyId` selector + `StrategyInputs/EMACross.inputs.mqh` + `StrategyInputs/SRBreak.inputs.mqh`, live-safe defaults + `presets/*.set`), EA lifecycle callbacks + duplicate-chart `GlobalVariable` lock, and the optional toggleable **AMP Futures** block (`Brokers/AMPFuturesBlock.mqh`, 182 LOC). Rewrite **only this folder** for NinjaTrader 8, cTrader, Python, or IBKR.

## Architecture Overview

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Portable Framework (0 MT5/AMP leaks)"]
        STRAT["Strategies/ (Plug-and-Play IStrategy)"]
        CORE["Core/ L0-L5 (Shared -> PlatformContract -> State/Market -> SignalRegistry/Risk/OMS -> Portfolio/PM -> Kernel + Kernel.stateio)"]
        STRAT --> CORE
    end
    subgraph B2["Bucket 2 — Platform-Bound Shell"]
        MT5["Platform/MT5/ (AdapterMT5.mqh + CStateStoreMT5 + Inputs.mqh + Main.mq5)"]
        AMP["Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional, INP_AMPEnable)"]
        AMP -. extends CPlatformAdapterDecorator .-> MT5
    end
    MT5 -. implements IPlatformAdapter, ILogSink, IStateStore .-> CORE
```

Start with **[SHATrade_Guide.md](SHATrade_Guide.md)** for a plain-English user & architect guide with diagrams. For full technical specs, see [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the **Cross-Platform Migration Guide** for MT5 → NinjaTrader / Python / cTrader), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md), and [SHATrade_BacktestData.md](SHATrade_BacktestData.md) (downloaded AMP futures dataset & decisions log).

### Key Safety, Optimization, Multi-Asset & Modularity Invariants
- **Strict DAG + Bucket 1 Portability Gate**: zero upward/cross-block includes, zero `Platform/` includes in `Core/` or `Strategies/`, zero MT5 APIs/structs/enums/I/O/`input`/AMP references inside Bucket 1 (enforced across all **46 MQL5 files**), plus automated preset parity against `Inputs.mqh`.
- **Lean, platform-neutral contracts**: `IPlatformAdapter` (27 methods, incl. `GetAccountIdentity()` and `-1` error sentinels on `CopyBars`/`GetOpenPositions`/`GetOpenOrders` wrapped by `*Checked` helpers) + reusable `CPlatformAdapterDecorator`; platform-neutral `RetReason` enum on `RetInfo`; dirty-gated account-scoped persistence in `Kernel.stateio.mqh` driven by revision counters (`State_PersistRev`, `PM_TracksRev`, `Exec_DeferredRev`) with `HF_StateSaveFailed` gating and legacy key migration; 1-min `AdapterMT5::IsSessionOpen` cache; cross-tick `bar[0]` incremental `Market_GetBars` cache + per-cycle `bar0` timestamp cache; cached `SymbolMeta` in `Risk_BuildOrder` (L3 → L2); precomputed `*_min` schedule bounds + validated `Market_ParseHHMM`; zero-copy `State_*` getters; flat `Exec_Reconcile` fast-path; reusable `CTrade m_trade` member + `SYMBOL_FILLING_MODE` bitmask filtering; typed zero-allocation dedup caches (capped at 128 slots).
- **Exit before Entry** on every runtime cycle (skipped cleanly on invalid snapshots; strategy exits remain active even while a deferred bracket waits on `StopLevel`).
- **Crash-safe, account-scoped state persistence (`IStateStore` / `CStateStoreMT5`)**: atomically saves (`state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`) keyed by `symbol + magic_base + account_identity` (auto-migrating legacy 2-arg keys) and restores `day_start_equity`, `peak_equity`, latched `HF_DailyDDReached`/`HF_TotalDDReached`/`HF_ErrorStorm`, `kill_active`/`paused` (loaded before `start_paused`/`start_kill` input overrides so real safety latches are never clobbered), `PMPositionTrack[]`, `DeferredBracket[]`, and `FLATTEN_LATCH` across restarts (automatically disabled under `MQL_TESTER`). Corrupt state files latch `STATE_CORRUPT_QUARANTINED` Kill and require explicit `clear_quarantine=true`.
- **Peak-equity Total DD & Portfolio Open Risk % cap**: `HF_TotalDDReached` latches across day rollovers until `Kernel_ResetTotalDD()` (with `kill_on_total_dd = true` live-safe default); daily DD rollovers align to `session_tz_offset_min`. `portfolio_max_open_risk_pct` (live-safe default `2.0%`) sums loss-side stop risk across open positions and pending orders (positions at break-even or better contribute `0.0`; any open position or pending order without a stop blocks new entries with `UNBOUNDED_OPEN_RISK`).
- **Realized entry slippage telemetry**: logs expected vs. filled price (`slippage_price`, `slippage_units`) on every market entry (including async `TRADE_RETCODE_PLACED` fills), skips bogus slippage on recovered netting adds, and tracks cumulative slippage / fill count in `Telemetry`.
- **Minute-precise `"HH:MM"` schedules & Live-Safe Presets**: `109` non-group inputs with live-safe defaults (`INP_KernelStartPaused = true`, `INP_KernelClearLatches = false`, `INP_ExecAllowDeferredSL = false`, `INP_StateMaxDailyDDPct = 3.0`, `INP_StateMaxTotalDDPct = 8.0`, `INP_RiskPerTradePct = 0.5`, `INP_PortfolioMaxOpenRiskPct = 2.0`), plus ready-to-load `presets/FX_Live_Safe.set`, `presets/AMP_CME_MES_Live.set`, and `presets/AMP_Futures_SRBreak_H4.set`. Supports Globex overnight sessions (`17:00 → 15:45`), separate entry cutoff vs. hard flatten time (validated by `Market_IsCutoffConfigValid`), daily exchange maintenance break (`16:00–17:00`), holiday early-close CSV overrides (`INP_MarketEarlyCloseDates`), server-to-exchange timezone offset (`session_tz_offset_min`), and optional Friday-only weekend flatten (`flatten_friday_only`).
- **Configurable multi-asset engine**: `AssetClass` (`AC_Auto`, `AC_Forex`, `AC_Futures`, `AC_Stocks`), `DistanceUnitMode` (`DU_Auto`, `DU_Points`, `DU_Ticks`), `TriggerPriceMode` (`TPM_BidAsk`, `TPM_LastOrBidAsk`) with `5x` spread `tick.last` sanity band, contract expiration guard (`HF_ContractExpiring`, `XR_ContractExpiry`), whole-contract sizing (`require_integer_volume`), hard `max_volume_cap`, round-turn exchange/clearing cost in R:R & risk (`round_turn_cost_per_lot`), live-tick `SL_CROSSED_LIVE` / `ENTRY_PRICE_STALE` sizing guard, and `enforce_single_strategy_netting`.
- **Optional standalone AMP Futures block (`Brokers/AMPFuturesBlock.mqh`, 182 LOC)**: disabled by default (`INP_AMPEnable = false`, zero overhead). Inherits `CPlatformAdapterDecorator` (overriding only 2 methods: `CheckMargin` and `GetDealInfo` — native MT5 SL/TP only, zero shadow-OMS state), applies the AMP intraday margin cutoff preset (`15:30` entry cutoff / `15:45` flatten / `16:00–17:00` CME break, preserving explicit non-zero user expiry overrides and `-1` opt-out), margin safety multiplier & per-contract floor, expiry guards, and CQG `AMP_IsSyncCorrectionDeal` filtering.
- **Kill-switch, offline, latch recovery & bracket safety**: `RC_KILL_ACTIVE` blocks risk additions/non-reducing modifications while allowing flattening and strictly risk-reducing initial/tighter SL moves; one-shot `INP_KernelClearLatches = true` clears latched Kill/Total DD/Error Storm/Quarantine halts and pauses with `OPERATOR_RESET_ACK` until cleared; duplicate-chart `GlobalVariable` lock rejects accidental second live instances; closed-session (gated on `broker_session_known`) & offline states suppress Kill/`HF_ErrorStorm` broker spam; `Exec_ClosePosition` and `Exec_AttachOrModify` track `PositionKey` across NETTING partial-close ticket mutations; ambiguous `RR_AmbiguousSend` timeouts never re-submit duplicate risk-adding orders (polling broker state and persisting unverified brackets on `unknown_outcome`); `INVALID_FILL` falls back across supported `SYMBOL_FILLING_MODE` bitmask candidates (`RETURN` restricted to pending orders or `EXCHANGE` execution).

## Plug-and-Play Strategy Guide (`IStrategy`)

Create a self-contained folder under `SHATrade/Strategies/<MyStrategy>/` (Bucket 1 — zero MT5 imports), implement `IStrategy` (or standalone `IEntrySignalBlock` / `IExitSignalBlock`), include it in `SHATrade/Platform/MT5/Main.mqh`, and register it inside `OnInit()`:

```mql5
class CMyStrategy : public IStrategy
  {
public:
   string             Name()                      { return("MY_STRAT"); }
   void               BindMagicBase(const ulong b){ /* bind entry/exit magic */ }
   void               Reset()                     { /* called auto by Kernel_Init */ }
   IEntrySignalBlock *EntryBlock()                { return(GetPointer(m_entry)); }
   IExitSignalBlock  *ExitBlock()                 { return(GetPointer(m_exit)); }
  };

CMyStrategy g_my_strategy;
// Inside OnInit():
Signals_RegisterStrategy(GetPointer(g_my_strategy), TSB::MagicBase(cfg.magic_base));
```

Built-in strategies (Bucket 1):
- `Strategies/EMACross/EMACrossStrategy.mqh` — `CEMACrossStrategy` (`EMACrossConfig` inlined; `CEntryEMACross` + `CExitEMACross`, shared `EMACross_EvalCross` with single-pass `TSB::CalcEMAPair`/`CalcATR` on `Bar[]`, `take_atr_mult == 0.0` TP-disable support, and typed zero-alloc 128-slot `CBarDedupCache`).
- `Strategies/SRBreak/SRBreakStrategy.mqh` — `CSRBreakStrategy` (`SRBreakConfig`/`SRZone` inlined; causal multi-touch `H4` S/R breakout matching Python `R1_H4_CNT3_H12_C15`, optional 20-bar volume ratio filter, weekend-aware bar-count exit, and 128-slot `CSRBreakBarCache`).
- `Strategies/Common/MaxHoldExit.mqh` — `CExitMaxHoldBars` (trading-bar exit via `Market_BarsSince`, magic-ownership scoped, excludes 48h weekend spans in wall-clock fallback).

## Building in MetaEditor 5

1. Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Experts/SHATrade/` (all includes are relative).
2. Open `SHATrade/Platform/MT5/Main.mq5` in MetaEditor 5 (verified on build 6416 across all 7 `.mq5` targets: `0 errors, 0 warnings`) and press **F7** (Compile).
3. Attach `Main.ex5` to a chart (load `presets/FX_Live_Safe.set`, `presets/AMP_CME_MES_Live.set`, or `presets/AMP_Futures_SRBreak_H4.set`; starts paused by default) or run it in the **Strategy Tester** (disk persistence is auto-disabled under `MQL_TESTER`).
4. Input parameters live in `SHATrade/Platform/MT5/Inputs.mqh` (`109` non-group inputs, including `INP_StrategyId`, `StrategyInputs/EMACross.inputs.mqh`, `StrategyInputs/SRBreak.inputs.mqh`, `INP_KernelClearLatches`, `"HH:MM"` schedule strings, `INP_MarketEarlyCloseDates`, and the optional `Broker: AMP Futures (Optional)` group).

## Running Validation Scripts

Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Scripts/SHATrade/`, compile, and drag any script in `Scripts/` onto a demo/tester chart (all scripts enforce `RequireSafeTestEnv` to refuse execution on live accounts):
- `Test_Adapter_SymbolInfo.mq5` — `IPlatformAdapter`/MT5 binding, `Bar[]`, `MT5_To/FromTimeframe`, `TSB::PriceToPoints`, `CalcEMA`/`CalcEMAPair`, pure UTC `TSB::TimeISO`, magic isolation (`34` checks).
- `Test_Portfolio_TieBreak.mq5` — `OrderKind` validation, `DU_Points` stop check, floor sizing, margin checks via `EntrySide`, pending-order directional hedging, tie-break (`23` checks).
- `Test_PM_Trailing.mq5` — BE hop, trailing modes, throttle/rate-limit, `StopLevel` (SL + existing `pos.tp`), `FreezeLevel`, `PM_RearmBrackets` (`25` checks).
- `Test_Reconcile.mq5` — reconcile diffs, deferred brackets, netting ticket mutation, multi-position `BRK_FAILED` binding, `HF_ErrorStorm` latch, Daily DD, Kill-switch gating (`26` checks).
- `Test_E2E_Integration.mq5` — broker-safe 9-scenario integration test via `CEMACrossStrategy` and `Signals_RegisterStrategy` (`22` checks).
- `Test_v42_Safety_MultiAsset_AMP.mq5` — demo/tester-safe verification of `CStateStoreMT5`, `HF_TotalDDReached`/`Kernel_ResetTotalDD`, pending `UNBOUNDED_OPEN_RISK`, `enforce_single_strategy_netting`, Globex `*_min` schedules/breaks/cutoff-wrap/expiry, `Market_ParseHHMM`, futures integer sizing + RT-cost R:R, `AMP_ApplyConfig` expiry override preservation, zero-copy `State_*` getters, and Option A AMP helpers (`21` checks).

## Headless Portability, E2E Stress & Realistic Backtest Suite

```bash
python3 tests/run_e2e_backtest.py
```

Runs:
1. Strict DAG + **Hardened Bucket 1 Portability Static Gate** + **Preset Parity Gate** across all **46 MQL5 files** and `presets/*.set` (blocks MT5 broker, series, indicator, symbol/history/book, UI, network, object, timer, enum, all `File*`/`Folder*` I/O, `input`, and `AMP_*` leaks inside `Core/` or `Strategies/`).
2. All **6 `.mq5` validation scripts** compiled under `-Wall -Wextra` against `tests/mql5_shim.hpp` (`151/151` assertions passing).
3. **118 E2E Kernel stress, regression, persistence, optimization, futures, AMP & portability scenarios** in `tests/e2e_harness.cpp` (`E2E-1..118`; `337` total assertions across all 7 binaries with exact minimum check-count gate and per-fixture golden regression bands across all 11 backtests):
   - **E2E-23..25:** Non-MT5 mock adapter swap, custom `IStrategy` hot-swap, and multi-strategy coexistence.
   - **E2E-26..33:** Offline PM short-circuit, `pos.tp` StopLevel, `BRK_FAILED` binding, fixed batch margin budget, `equity <= 0` DD/Kill, `INVALID_FILL` fallback, same-bar retry queue, and `TIMEOUT` dedup.
   - **E2E-34..36:** Crash/restart persistence (`CMockStateStore` + atomic `CStateStoreMT5`), peak-equity Total DD + open-risk % cap (`BE = 0`), and realized entry slippage telemetry.
   - **E2E-37..39:** Minute-precise `*_min` Globex sessions/cutoff/break/TZ/Friday-only flatten, multi-asset `AssetClass`/`DU_Ticks`/integer sizing/RT-cost R:R/cap, contract expiry guard, `tick.last` + `TPM_LastOrBidAsk`, and single-strategy netting guard.
   - **E2E-40..45:** Option A AMP Futures block OFF vs. ON preset/margin mult+floor, native SL/TP lifecycle, CQG sync-correction & balance deal filtering, CME `MES` 15:45 flatten sim, and adversarial hardening.
   - **E2E-46..55:** Realistic & adversarial regressions (NETTING partial-close ticket mutation, HEDGING 2-pos `BRK_FAILED` isolation, Option A AMP native SL/TP fill + `DEAL_FEE`, persisted Total DD Kill across `start_kill` toggle, TP-only profit deferral without emergency close, multi-strategy partial retry without double-entry, async `PLACED` fill poll + cutoff wrap + TZ-aligned Daily DD + `MARKET` no-`RETURN`, closed-session Kill quiet + pending `UNBOUNDED_OPEN_RISK` + deferred exit pass-through + 64-deal ring dedup, MTM unrealized DD Kill + intraday→maintenance margin jump, and multi-symbol `MES`+`MNQ` risk cap + real-disk atomic `.dat`/`.tmp` recovery & CSV logger flush).
   - **E2E-56..118:** Optimization, pre-live hardening, fresh-eyes review (`REV-01..28`), audit regressions & `SRBreakStrategy` (dirty-gated account-scoped `Kernel.stateio.mqh` + legacy migration + `DEFAULT->real` reload + `HF_StateSaveFailed`; 1-min `IsSessionOpen` cache; cross-tick `bar[0]` incremental `Market_GetBars` cache; `-1` read sentinel preservation across OMS/PM/Execution; ambiguous `RR_AmbiguousSend` single-submit (incl. `retcode=0`) + delayed-fill recovery; no double-close flip; `PLACED` skip-modify & post-fill `ORDER_SUBMIT`; `allow_deferred_sl=false` guard; Kill risk-reducing SL-only attach/tighten; `INP_KernelClearLatches` one-shot latch/Daily-DD reset & `OPERATOR_RESET_ACK`; 64-bit-safe duplicate-chart `GlobalVariable` lock; tick-fail schedule/expiry evaluation, Globex 17:00 rollover & holiday early-close reopen; `Exec_CancelOrder` fail-closed on read failure; 300s unresolved deferred escalation; `RR_SpreadTooWide`; AMP `-1` expiry opt-out; zero-equity bar-slot guard; NaN/Inf guards; `MaxHoldExit` weekend subtraction; `EMACross` `tp==0`; retry cooldown/SL-cross drop; reversal margin refresh; atomic strategy registration; `STATE_CORRUPT_QUARANTINED` explicit `clear_quarantine` enforcement; Option 1B `INP_StrategyId` selector dispatch / invalid-ID rejection; and `E2E-118` causal multi-touch `SRBreakStrategy`, weekend hold exit, Option 1B validation, and `EURUSD_H4` smoke test).
4. **11 realistic 4-tick OHLC (`O -> L/H -> H/L -> C`) + Netting + MTM + Stop-Slippage backtests**:
   - **9 deterministic offline FX backtests** across 5 timeframes (`M1`, `M1* CHAOS+RESTART`, `M15`, `H1`, `H1 BE+Reverse`, `H4`, `D1`, `GBPUSD H1`, `USDJPY H1`) using deterministic offline OHLC fixtures in `tests/data/*.csv`.
   - **2 CME Globex `MES` M15 Option A AMP Native SL/TP backtests** (`MES M15 AMP NativeSLTP` & `MES M15 AMP CHAOS+RESTART` with `PM_TRAIL_ATR`, real-disk persistence, intraday→maintenance margin jump, CQG sync deals, and contract expiry).
   - **Totals:** `55,744` bars processed, `996` trades executed, `1,302` trail/SL edits, `0` break/expiry breaches, `0` orphan orders, `0` errors (with golden regression bands enforced across all 11 backtests).