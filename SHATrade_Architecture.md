# SHATrade — Architecture v4.6.7 (Two-Bucket Platform-Isolated, Pre-Live Hardened, Optimized, Multi-Asset & AMP-Optional)

**Date:** December 25, 2026 • **Compiler Baseline:** MetaEditor64 build 6417 locally verified at v3.2 (7/7 `.mq5` targets, `0 errors, 0 warnings`); v4.6.7 native MetaEditor64 verification required before live capital (see `SECURITY.md`)

## 1. Overview

SHATrade v4.6.7 builds on the strict **two-bucket modular split** (with P0 AMP resting-TP lifecycle binding, read-only getters + explicit `MaintainBroker`, `RetReason` platform-neutral retcodes, safe live defaults, and `presets/`) with targeted hot-path optimizations and structural simplifications: folding 3 single-consumer `.types.mqh` headers into their sole parents (`43` MQL5 files), extracting dirty-gated state I/O into `Core/Kernel/Kernel.stateio.mqh` keyed by revision counters (`State_PersistRev`, `PM_TracksRev`, `Exec_DeferredRev`), adding a 1-minute `AdapterMT5::IsSessionOpen` cache + lazy `AMP::CanMutateSymbol`, switching `Market_GetBars` to a cross-tick `bar[0]` incremental cache, caching `SymbolMeta` in `Risk_BuildOrder` (L3 → L2), collapsing 12 Market + 16 AMP inputs into 6 `"HH:MM"` Market strings + 8 AMP inputs (`105` → `98` non-group inputs including `INP_InstanceId` and nonce-gated operator recovery inputs) with bounds-validated `Market_ParseHHMM`, adding a flat `Exec_Reconcile` fast-path and reusable `CTrade m_trade`, and upgrading `CBarDedupCache` to zero-allocation typed parallel arrays:

- **Bucket 1 — Platform-Isolated Framework (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 API calls, zero `<Trade/Trade.mqh>`, zero `MqlRates` / `ENUM_TIMEFRAMES` / `ENUM_ORDER_TYPE` / `MqlTradeTransaction` / `File*` / `Folder*` / `PrintFormat`, zero `input` declarations, and zero AMP broker references. Contains all trading logic, domain DTOs, safety gates, OMS/reconciliation, trailing, and plug-and-play `IStrategy` modules, strictly isolated behind `IPlatformAdapter` (30 methods), `ILogSink`, and `IStateStore` (4 methods).
- **Bucket 2 — Platform-Bound Shell (`SHATrade/Platform/MT5/`):** Isolates **every** MT5-specific API, EA input dialog, console/CSV log sink, atomic file persistence store (`CStateStoreMT5`), enum translator, lifecycle callback (`OnInit`, `OnTick`, `OnTimer`, `OnTradeTransaction`, `OnDeinit`), and the optional toggleable **AMP Futures** decorator/preset (`Brokers/AMPFuturesBlock.mqh`). Moving to **NinjaTrader 8 (C#)**, **cTrader (C#)**, **Python**, or **IBKR** means rewriting **only Bucket 2**.

Every runtime cycle strictly enforces **exit-before-entry**: open positions and stale pending orders are managed (risk reduction) before new entries are evaluated (risk addition).

---

## 2. Two-Bucket Target Architecture

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Platform-Isolated Framework (0 MT5/AMP API leaks)"]
        direction TB
        STRAT["Strategies/ (Plug-and-Play IStrategy)<br/>EMACross · Common/MaxHoldExit · Future Strategies"]
        CORE["Core/ (Strict Layered DAG, L0-L5)<br/>Shared (incl. IStateStore) · State · MarketPlatform · SignalRegistry<br/>Risk · Execution/OMS · Portfolio · PositionManager · Kernel + Kernel.stateio"]
        PORT["Core/Platform/ (Port Contract)<br/>IPlatformAdapter (30 methods) · CPlatformAdapterDecorator · ILogSink · IStateStore (4 methods)<br/>Bar · Timeframe · OrderKind · FillPolicy · DealDirection · TradeEvent"]
        STRAT --> CORE
        CORE --> PORT
    end

    subgraph B2["Bucket 2 — Platform-Bound Shell (Rewrite ONLY this bucket per platform)"]
        direction LR
        MT5["Platform/MT5/ (Implemented)<br/>AdapterMT5.mqh + CStateStoreMT5 · Inputs.mqh · Main.mqh · Main.mq5"]
        AMP["Platform/MT5/Brokers/<br/>AMPFuturesBlock.mqh (Optional, INP_AMPEnable)"]
        NT8["Future: Platform/NinjaTrader/ (C#)<br/>AdapterNT8.cs · NT8Strategy.cs"]
        PY["Future: Platform/Python or cTrader/<br/>AdapterBroker + Event Loop"]
        AMP -. extends CPlatformAdapterDecorator .-> MT5
    end

    PORT -. implemented by .-> MT5
    PORT -. implemented by .-> NT8
    PORT -. implemented by .-> PY
```

### Complete Bucket 1 vs. Bucket 2 Classification Table

| Bucket | Folder / File | Role | Platform Dependencies |
| :--- | :--- | :--- | :--- |
| **Bucket 1 (Platform-Isolated)** | `Core/Shared/TSB.ids.mqh` | `RC`, `HealthFlag` (incl. `HF_TotalDDReached`, `HF_ContractExpiring`), `AssetClass`, `DistanceUnitMode`, `TriggerPriceMode`, `AccountMarginMode`, `RetInfo`, `TSB_MAGIC_SPAN=100` | None |
| **Bucket 1 (Platform-Isolated)** | `Core/Shared/TSB.types.mqh` | Neutral `Bar`, `Timeframe`, `OrderKind`, `FillPolicy`, `DealDirection`, `TradeEvent`, `SymbolMeta` (`expiration_time`), `TickInfo` (`last`), `MarketSnapshot` (schedule/expiry/`last`/`spread_units`), `EntrySignal`, `ExitAdvice` (`XR_ContractExpiry`), `PositionInfo`, `OrderInfo` | None |
| **Bucket 1 (Platform-Isolated)** | `Core/Shared/TSB.math.mqh` | Rounding, flooring, price normalization, `DistanceUnit(meta, mode)`, bounded `CalcEMA`, single-pass `CalcEMAPair`, bounded `CalcATR` | None |
| **Bucket 1 (Platform-Isolated)** | `Core/Shared/TSB.util.mqh` | `MagicBase`, `MagicFor`, `IsOwnedMagic`, `PositionKey`, `TimeframeSeconds`, pure UTC `TimeISO`, `DayKey`, `DayOfWeek`, `SanitizeKey`, string formatters | None |
| **Bucket 1 (Platform-Isolated)** | `Core/Shared/TSB.logger.mqh` | `ILogSink` port + `Logger_SetSink`/`Init`/`Deinit`/`Kernel_Log` (closes old sink on swap) | None (routed through `ILogSink`) |
| **Bucket 1 (Platform-Isolated)** | `Core/Shared/TSB.persistence.mqh` | `IStateStore` port (`Save`, `Load`, `Remove`, `Exists`) + `StateStore_*` facade + `StateStore_MakeKey` | None (routed through `IStateStore`) |
| **Bucket 1 (Platform-Isolated)** | `Core/Platform/PlatformContract.mqh` | Inlined `SendRequest`, `SendResult` (`partial_fill`, `bracket_deferred`, `accepted_async`, `has_resting_remainder`), `DealInfo` (`DealDirection`); `IPlatformAdapter` (30 methods, `int CopyBars`, `LastReadOk()`, `GetAccountIdentity()`, `MaintainBroker()`, `ClearBrokerHalt()`), `CPlatformAdapterDecorator`, + `Platform_*` facade | None |
| **Bucket 1 (Platform-Isolated)** | `Core/State/State.types.mqh`, `StateManager.mqh` | Telemetry (`peak_equity`, `total_dd_pct`, `cum_slippage_units`, `slippage_fills`), health bitmask, TZ-aligned `State_DayKey`, daily/total DD% + `HF_ErrorStorm` latches, `State_PersistRev()` + zero-copy getters (`State_HealthMask`, `State_IsPaused`, `State_IsKillActive`, `State_KillReason`, `State_CurrentEquity`, `State_PeakEquity`) | None |
| **Bucket 1 (Platform-Isolated)** | `Core/MarketPlatform/Market.types.mqh`, `MarketDataPlatform.mqh` | 6 `*_min` schedule fields + `Market_HMToMin` / bounds-checked `Market_ParseHHMM`; precomputed schedule bounds; TTL `SymbolMeta` cache, 1-min session cache, cross-tick `bar[0]` incremental `Market_GetBars` cache + cycle `bar0` time cache (`Market_BarTime` ordered before `Market_GetBars`), `Market_EvalSchedule`, `Market_EvalExpiry`, atomic `MarketSnapshot` | None (via `Platform_*`) |
| **Bucket 1 (Platform-Isolated)** | `Core/Signals/Signals.types.mqh`, `SignalRegistry.mqh` | Unified `IEntrySignalBlock`, `IExitSignalBlock`, `IStrategy` + single consolidated entry/exit/strategy registry (`Signals_Register*`, `Signals_BindMagicBaseAll`, `Signals_ResetAll`, `Signals_ClearAll`, `Signals_FindEntries`, `Signals_AdviseExit`) | None |
| **Bucket 1 (Platform-Isolated)** | `Core/Risk/Risk.types.mqh`, `RiskManagement.mqh` | Strict side/kind validation, directional SL/TP, `DistanceUnit` min stop, RT-cost R:R & `risk_per_lot`, shared `Risk_ResolveLotConstraints` & `Risk_CalcStopRiskAmount`, cached `Market_GetCachedMeta` in `Risk_BuildOrder` (L3 → L2), integer volume / `max_volume_cap`, floor sizing, fixed batch margin budget, single active `Risk_BuildIntents` retry-signal overload | None (via `Platform_*`, `MarketDataPlatform`) |
| **Bucket 1 (Platform-Isolated)** | `Core/Execution/Execution.{types,brackets,reconcile,modify,recovery}.mqh`, `ExecutionOMS.mqh` | Single source of truth OMS, `Exec_DeferredRev()`, flat `Exec_Reconcile` fast-path, extracted `Exec_RecordEntrySlippage` / `Exec_TryRecoverAfterRetry` / `Exec_PollPostFillAndBracket`, inline `Exec_RetryDelay`, `spread_units` & `Exec_DeviationToBrokerPoints`, `PositionKey`-safe `Exec_ClosePosition`, Stop/Freeze geometry, pure reconcile diffs, naked-only `BRK_FAILED` binding | None (via `Platform_*`) |
| **Bucket 1 (Platform-Isolated)** | `Core/Portfolio/Portfolio.mqh` | Inlined `PortfolioState`; global/per-symbol caps, total open risk % cap (`UNBOUNDED_OPEN_RISK` on open positions AND pending orders), pending order counting (`OrderInfo.side`), hedging gate, single-strategy netting guard (`Portfolio_HasDifferentMagicOnSymbol`), zero-copy strength/RR tie-break | None |
| **Bucket 1 (Platform-Isolated)** | `Core/PositionManager/PM.{types,TradeLifecycle,ExitExecutor}.mqh`, `PositionManager.mqh` | Offline & closed-session-safe exit-first waterfall (`XR_SessionEnd`, `XR_ContractExpiry`), `PM_TracksRev()`, zero-copy `State_IsKillActive`/`State_KillReason`, `TriggerPriceMode` (`TPM_BidAsk`/`TPM_LastOrBidAsk`), `DistanceUnit` trailing (`pos.tp` StopLevel check), `PM_ExportTracks`/`PM_RestoreTracks`, TP-dropped-in-profit-safe `PM_RearmBrackets`, strategy-exit pass-through, shared forced backoff, `reverse_signals[8]` | None |
| **Bucket 1 (Platform-Isolated)** | `Core/Kernel/Kernel.types.mqh`, `Kernel.stateio.mqh`, `RuntimeKernel.mqh` | `Kernel_ApplyAssetClassProfile`; extracted dirty-gated `Kernel.stateio.mqh` (`Kernel_SaveStateImpl`, `Kernel_LoadStateImpl`, `Kernel_ResetStateSaveCache`, `Kernel_StateSerializeCount`); dual gate passes using zero-copy `State_*` getters, open-risk summation, closed-session-aware Kill backoff, per-cycle cache bracket, bar-gating + risk/exec retry queue, 256-deal ring dedup in `Kernel_OnTradeEvent(TradeEvent)` | None (via `Platform_*`, `IStateStore`) |
| **Bucket 1 (Platform-Isolated)** | `Strategies/EMACross/EMACrossStrategy.mqh` | Inlined `EMACrossConfig`; plug-and-play `CEMACrossStrategy` (`IStrategy`) + `CEntryEMACross`/`CExitEMACross`, shared `EMACross_EvalCross`, typed zero-alloc `CBarDedupCache` parallel arrays, `CalcEMAPair`, `owned_magic`-preserving `Configure` | None |
| **Bucket 1 (Platform-Isolated)** | `Strategies/Common/MaxHoldExit.mqh` | Standalone trading-bar max-hold exit plugin (`IExitSignalBlock`) | None |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/AdapterMT5.mqh` | **Sole** MT5 API, `<Trade/Trade.mqh>`, reusable `CTrade m_trade`, 1-min `IsSessionOpen` cache + `ResetCaches()`, single `SYMBOL_TRADE_EXEMODE` read via `MT5_ResolveFillingWithMode`, empty-list early returns in `GetOpenPositions`/`GetOpenOrders`, `CLogSinkMT5`, atomic `CStateStoreMT5`, `CPlatformAdapterMT5` (30 interface methods), `MT5_*` converters, `PlatformMT5_Bind()` | MT5 / MQL5 |
| **Bucket 2 (Optional Broker)** | `Platform/MT5/Brokers/AMPFuturesBlock.mqh` | Standalone toggleable AMP Futures block (`INP_AMPEnable`, default `false`): extends `CPlatformAdapterDecorator` (10 overrides), `*_min` config fields, preserves explicit non-zero user expiry overrides, extracted `FindPositionByKey` & `MakeTPDeferred`, lazy `CanMutateSymbol` in `MaintainBroker`, margin safety mult & floor, resting opposite Limit TP, `AMP_IsSyncCorrectionDeal` | Pure decorator over `CPlatformAdapterDecorator` + `KernelConfig` |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Inputs.mqh` | Centralized MT5 `input group` UI parameters (`98` non-group inputs, down from `105`: `6` `"HH:MM"` Market strings + `8` AMP inputs + 4 nonce-gated recovery inputs; all comments `<= 63` chars) | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mqh` | MT5 composition root tying `Inputs`, `AdapterMT5`, `RuntimeKernel`, optional `AMPFuturesBlock`, and active `Strategies/` | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mq5` | Thin MT5 EA entrypoint (`v4.67`; parses `"HH:MM"` strings via `Market_ParseHHMM`; auto-disables `persist_state` under `MQL_TESTER`; conditional AMP preset/binding + orphan TP sweep when disabled; delegates asset profile to `Kernel_Init`) | MT5 / MQL5 |

> Enforced automatically on every run of [`tests/run_e2e_backtest.py`](tests/run_e2e_backtest.py): any MT5 API, series/indicator/symbol/history/book/UI/chart/network/timer call, struct, enum, `File*`/`Folder*` I/O call, `input` declaration, `Platform/MT5`, or `AMP_*` reference inside `Core/` or `Strategies/` fails the build immediately.

---

## 3. Strict Layering (Dependency DAG)

Every `#include` strictly targets a lower layer (or files inside the same block). `Strategies/` may include **only** `Core/Shared`, `Core/MarketPlatform`, and `Core/Signals` (never `Execution`, `Kernel`, or `Platform/`).

```mermaid
flowchart TD
    M["Bucket 2: Platform/MT5 (Main.mq5 / Main.mqh / Inputs.mqh / AdapterMT5.mqh)"]
    AMP["Bucket 2: Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional)"]
    ST["Bucket 1: Strategies/ (EMACross, Common/MaxHoldExit)"]
    L5["Core L5: Kernel (RuntimeKernel.mqh + Kernel.stateio.mqh)"]
    L4P["Core L4: Portfolio (Portfolio.mqh)"]
    L4PM["Core L4: PositionManager (Exit-First Waterfall)"]
    L3S["Core L3: Signals (SignalRegistry.mqh + IStrategy)"]
    L3R["Core L3: Risk (Validation, Floor Sizing, Margin)"]
    L3E["Core L3: Execution / OMS (Single Source of Truth)"]
    L2ST["Core L2: State (Health Bitmask, Daily/Total DD%, Slippage, Kill)"]
    L2M["Core L2: MarketPlatform (Meta/Session/Break/Expiry/Bar0 Cache)"]
    L1["Core L1: Platform (IPlatformAdapter + CPlatformAdapterDecorator + Facade)"]
    L0["Core L0: Shared (ids, types, math, util, ILogSink, IStateStore)"]
    BRK["MT5 Terminal / Broker Server"]

    M --> AMP
    M --> L5
    M --> ST
    M --> L1
    AMP --> L5
    AMP --> L1
    ST --> L3S
    ST --> L2M
    ST --> L0
    L5 --> L4P
    L5 --> L4PM
    L5 --> L3S
    L5 --> L3R
    L5 --> L3E
    L5 --> L2ST
    L5 --> L2M
    L5 --> L1
    L5 --> L0
    L4P --> L3R
    L4P --> L0
    L4PM --> L3E
    L4PM --> L3S
    L4PM --> L2ST
    L4PM --> L2M
    L4PM --> L0
    L3S --> L2M
    L3S --> L0
    L3R --> L2M
    L3R --> L1
    L3R --> L0
    L3E --> L2M
    L3E --> L2ST
    L3E --> L1
    L3E --> L0
    L2M --> L1
    L2M --> L0
    L2ST --> L0
    L1 --> L0
    M --> BRK
```

---

## 4. Architectural Evolution (v3.1 → v4.6.7)

| Version | Key Improvements |
| :--- | :--- |
| **v3.1** | Strict downward DAG; centralized `Inputs.mqh`; collapsed DTOs; `TSB_MAGIC_SPAN = 100`; split connectivity vs AutoTrading; strict `HF_ErrorStorm` latch; separate `g_oms_deferred[]` registry; snapshot-fail safety; cumulative margin checks; 1-min session cache & per-bar ATR cache. |
| **v3.2** | MetaEditor64 build 6417 verified (`0 errors, 0 warnings`); fixed `#define` magic constants and 1-arg `AccountInfoDouble`; added `Test_E2E_Integration.mq5`, 22-scenario stress suite, and M1/M15/H1/H4/D1 real historical backtests; fixed `PM_RearmBrackets` reference-aliasing bug. |
| **v4.0** | **2-Bucket Portable Split:** moved Core to `Core/`, plug-and-play strategies to `Strategies/`, MT5 shell to `Platform/MT5/`. Introduced `IPlatformAdapter` (29 methods), `ILogSink`, `IStrategy`, neutral DTOs/enums, pure UTC `TSB::TimeISO`, `SendResult.partial_fill`, Bucket 1 portability gate, and E2E-23/24/25 proofs. |
| **v4.1** | **Hardening, Optimization & Simplification Pass:** trimmed `IPlatformAdapter` to 28 methods; offline PM/Kill short-circuit; `pos.tp` StopLevel check; `BRK_FAILED` unresolved binding; fixed batch margin budget; `equity <= 0` DD/Kill & monotonic rollover; `INVALID_FILL` fallback; `TIMEOUT` pre-ticket dedup; same-bar retry queue; `g_strategies[]` retention & collision warning; `reverse_signals[8]`; per-cycle cache; bounded `CalcEMA`/`CalcATR` + `CalcEMAPair`; `CBarDedupCache`; 33 E2E scenarios + GitHub Actions CI. |
| **v4.2** | **Universal Live Safety, Multi-Asset Futures Support & Optional AMP Block:** added `IStateStore` (`TSB.persistence.mqh` + atomic `CStateStoreMT5`), persistent peak-equity `HF_TotalDDReached` + `Kernel_ResetTotalDD`, Portfolio total open-risk % cap (`BE = 0`), realized entry slippage telemetry, `HH:MM` Globex sessions / separate entry cutoff / daily maintenance break / TZ offset / Friday-only flatten; configurable `AssetClass`, `DistanceUnitMode`, `TriggerPriceMode` + `tick.last`, contract expiry block/flatten, integer contract sizing, `max_volume_cap`, `round_turn_cost_per_lot` R:R/risk, single-strategy netting guard; standalone toggleable `Platform/MT5/Brokers/AMPFuturesBlock.mqh`; expanded suite to 45 E2E scenarios + 9 MTF backtests. |
| **v4.3** | **Simplification, Deep Adversarial Fixes & Realistic E2E/Backtest Hardening:** trimmed `IPlatformAdapter` to 26 methods (`int CopyBars`) + added `CPlatformAdapterDecorator`; merged `EntrySignals`/`ExitSignals`/`StrategyRegistry` into `SignalRegistry.mqh`; removed `Execution.retry.mqh` and dead symbols; fixed 4 P0s, 6 P1s, and 8 P2s; upgraded simulator & backtests to 4-tick OHLC + true netting + MTM + stop slippage + Limit TP fills + real-disk I/O; added `Test_v42_Safety_MultiAsset_AMP.mq5`, **55 E2E scenarios**, and **11 backtests** (9 FX + 2 CME `MES`/AMP). |
| **v4.4** | **Hot-Path Optimization, Simplification & Review Hardening:** folded `Platform.types.mqh`, `Portfolio.types.mqh`, and `EMACross.types.mqh` into their sole parents (`42` → `40` MQL5 files); extracted dirty-gated `Core/Kernel/Kernel.stateio.mqh` keyed by `State_PersistRev()`, `PM_TracksRev()`, and `Exec_DeferredRev()` (`0` steady-state serializations, `END=1` trailer + throttled rev sync); added 1-min `AdapterMT5::IsSessionOpen` cache + lazy `AMP::CanMutateSymbol`; added cross-tick `bar[0]` incremental `Market_GetBars` cache + cycle `bar0` time cache (reordered `Market_BarTime` ahead of `Market_GetBars`, non-zero caching only, full-reload refresh); added downward L3 → L2 `RiskManagement.mqh` → `MarketDataPlatform.mqh` edge for cached `SymbolMeta` + removed dead `Risk_BuildIntents(..., bool)` overload; added precomputed `*_min` schedule bounds + bounds-validated `Market_ParseHHMM` (rejecting `"24:00"` when `allow_24=false`, `"25:00"`, `"12:60"`, overflow, and interior spaces); collapsed inputs `105` → `91` (`6` `"HH:MM"` Market strings + `8` AMP inputs); preserved explicit non-zero user expiry overrides in `AMP_ApplyConfig`; added zero-copy `State_*` getters, flat `Exec_Reconcile` fast-path (with `out.notes`), reusable `CTrade m_trade` + single `SYMBOL_TRADE_EXEMODE` read + empty-list fast returns + `IsStopped()` guards + `bracket_deferred` on missing `position_ticket`, typed zero-alloc `CBarDedupCache`, deduplicated OMS (`Exec_RecordEntrySlippage`, `Exec_TryRecoverAfterRetry` w/ magic guard, `Exec_PollPostFillAndBracket` preserving existing leg, `Exec_ClosePosition` flip guard) and AMP (`FindPositionByKey`, `MakeTPDeferred`, magic + not-profit-side + vanished-TP guards); per-symbol forced-exit backoff, stale-tick session/expiry flatten, closed-session TTL cancel suppression, pure TP-only deferral clear, and transient `equity==0 && balance>0` guard; expanded suite to **61 E2E scenarios** (`E2E-56..61`) and **150 script assertions**. |
| **v4.6.0–v4.6.4** | **Live-Safety, Async-Settlement & Multi-Instance Hardening:** added `ORDER_TIME_DAY` resting TP expiry & rollover re-arm, `allow_deferred_sl=false` default, `non_blocking_poll=true`, `FULL` reduce-only enforcement, `INP_InstanceId` multi-chart key isolation, `HF_StateSaveFailed` & corrupt-state quarantine, `AMP_TP_*.dat` persistence & disabled-mode orphan sweeps, `INP_KernelClearKillOnStart`/`INP_KernelResetTotalDDOnStart` operator recovery flags, and expanded suite to **159 E2E scenarios**. |
| **v4.6.5** | **Full Adversarial Audit Remediation & Fail-Closed Lifecycle Hardening:** nonce-gated one-shot operator recovery (`INP_KernelRecoveryNonce` + quarantine guard); stable chart-ID state keys across timeframe switches (`ChartID()`); whitelist-only `AMP_IsCancelConfirmed` (`RR_OrderNotFound=8`) & `TRADE_RETCODE_ORDER_CHANGED` retryable classification; fail-closed `MarketSnapshot.broker_session_known` & `DAY_START_EQ`/`PEAK_EQ` state-load validation; opposite-mode & cross-magic netting `Exec_ReconcileAsyncOrders` (`target_pos_vol`/`target_is_reduction`); `KernelConfig::ResetSafe()` `TotalDD` + `ErrorStorm` reset parity; `entry_order_ticket` isolation for unresolved `AMP` `pos_key==0` entries & `CRC=`+`END=1` fail-closed `AMP_TP_*.dat` integrity; orphan-only `AMP_Unbind` on `REASON_CLOSE`/`REASON_ACCOUNT`/`REASON_INITFAILED` preserving live resting TPs; `OnDeinit` logger-safe teardown ordering (`AMP_Unbind` → `Kernel_Deinit` → `PlatformMT5_Unbind`); per-instance disambiguated `run_id` logs; disabled-sweep 5s cooldown; preset & stderr/warning CI gates; expanded suite to **164 E2E scenarios** (`382` total checks, `98/98` `ResetEnv()` parity). |
| **v4.6.6** | **24-Issue Deep-Audit Remediation & Lifecycle Hardening (`V466-01..V466-24`):** exhaustive `OnDeinit` `REASON_*` sweep matrix (full cancel only on `REMOVE`/`CHARTCLOSE`/`PROGRAM`, orphan-only otherwise); continuous disabled-mode orphan sweep (`live_parent_tp_count`) & `ValidateInputs` latch preservation; canonical `pos.ticket` forwarding in `AMP::ClosePosition` & confirm-before-wipe in `AMP::ModifyPosition(tp<=0)`; `AMP` `async_unconfirmed` flag distinguishing async reject re-arm from same-day manual cancel, 120s unresolved expiry halt, `LoadTPState` symbol/magic/numeric validation, and `RC_SKIPPED` reverse-watch at all 3 sweep sites; `Exec_ReconcileAsyncOrders` volume-target-first ordering, deal-history terminal resolution (`ASYNC_ORDER_RESOLVED_HISTORY`), `ASYNC=` state persistence & cap-16 fail-closed; `Exec_TryRecoverAfterRetry` `recovery_ambiguous` fail-closed guard; per-entity `PM_ConfirmBracketViaReconcile` isolation & strict same-field `Exec_FindDeferredIndex` (8 callers fixed); tighter manual-SL enforcement when `sl_at_defer<=0`; earliest-boundary strategy tag/magic/strength clamping; 16-nonce `REC_NONCES` history + post-reset commit + `_quarantine` corrupt-state archiving; `TSB::ParseDouble` strict finite parser; `acc_ok` gate before `g_kernel_last_entry_bar`; `suppress_new_tp_mutations` honest contract; `ReconcileReport::Reset()` `healed=false`; `ResetSafe()` `max_total_dd_pct=8.0`; `n > ArraySize(out)` Checked-getter guard; expanded suite to **183 E2E scenarios** (`401` total checks, `98/98` `ResetEnv()` parity). |
| **v4.6.7** | **12-Issue Post-v4.6.6 Audit Remediation & Repo-Wide Consolidation (`V467-01..V467-12` + Stage 4b/5 hardening):** `PM_RearmBrackets` unified frozen-clock fuse with monotonic `last_rearm_ms` & zero-ms breakout; `PM_ComputeNextSL`/`PM_ExecuteForcedWithBackoff` bounded clock-rollback guards; `PM_FlushPendingReverse` tick expiry fallback; `Exec_ReconcileAsyncOrders` explicit scope, fail-closed `filter_magic && magic_base==0`, resting-order tick fix & `Exec_AsyncMagicMatches` dedup; `Exec_PruneDeferred` exact `>=` boundary, `DEFER_TABLE_FULL` fail-closed error/health, slot-reuse timer preservation & `failures` cap at `1000`; `SignalRegistry` owned-exit `pos.magic==0` guard & `Portfolio` `max_risk_usd` finiteness gate; `AMPFuturesBlock` fail-closed halt retention across all 3 halt sites, disabled-mode `HALT=1` clearance on `ClearKillOnStart`/`ClearReverseSuspectHalt`, `!m_reverse_suspect_halt` volume-mismatch gate, frozen-clock monotonic backoff/sweep/120s-TTL/grace-window & 30-tick `AMPReverseWatch` expiry, `ModifyPosition` `RR_PositionClosed`/`SL_OK_TP_FAIL`/`RR_AcceptedAsync` preservation, `ClosePosition` contradiction log & `CLOSED_TP_ORPHAN_PENDING`, and `LoadPersistedTicketsReadOnly` schema parity; `Kernel_CommitRecoveryNonce` `bool` propagation, `g_kernel_nonce_rev` + `HF_StateSaveFailed` save retry, and `Kernel_PeakWriteThrottled`/`State_MaybeLogTelemetry` backward-clock guards; expanded suite to **199 E2E scenarios** (`417` total checks, `98/98` `ResetEnv()` parity). |

---

## 5. Core Invariants

- **Platform port enforcement:** `Kernel_Init` returns `false` if no `IPlatformAdapter` is bound via `Platform_SetAdapter`. Core never references MT5 APIs, `AdapterMT5`, or `AMPFuturesBlock`.
- **Execution/OMS** is the single source of truth for scoped positions and pending orders (`symbol_filter`, `[magic_base, magic_base + TSB_MAGIC_SPAN)`). `Exec_Reconcile` short-circuits cleanly when both broker and cached position/order/deferred lists are empty and immediately adopts new broker state. `Exec_ClosePosition` matches residuals by `PositionKey` so NETTING partial-close ticket mutations retry cleanly to flat.
- **Exit before Entry** on every runtime cycle (quote-dependent actions skipped cleanly on invalid snapshots; strategy exits still evaluate when a deferred bracket is waiting on `StopLevel`).
- **Dirty-gated atomic restart persistence (`Kernel.stateio.mqh`):** `Kernel_SaveState()` checks revision counters (`State_PersistRev`, `PM_TracksRev`, `Exec_DeferredRev`) plus throttled `State_PeakEquity()` delta before touching `State_Get` or building payloads (`0` serializations on unchanged ticks). Writes go atomically via `IStateStore` (`state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`), auto-disabled under `MQL_TESTER`. `Kernel_Init` loads persisted state **before** applying `start_paused`/`start_kill` input overrides so real safety latches (`TOTAL_DD_REACHED`, `ERROR_STORM`) survive restarts.
- **StopLevel vs. DistanceUnit:** user-facing spread, deviation, min-stop, BE buffer, and trail distances use `TSB::DistanceUnit(meta, mode)` (`DU_Auto` resolves to `tick_size` when `tick_size > point * 1.0001`, e.g. CME `ES`/`MES`). Broker-level `StopLevel`/`FreezeLevel` stay strictly in `meta.point`, and `Exec_DeviationToBrokerPoints` converts slippage deviation back to broker points.
- **AMP resting Limit TP safety:** `CPlatformAdapterAMP` inherits `CPlatformAdapterDecorator`, routes every inner call through `m_inner` (never `Platform_*`), preserves explicit non-zero user expiry overrides, and evaluates `CanMutateSymbol` lazily only when dedup/mismatch/orphan mutations are needed. If placing the resting opposite Limit TP fails after a market entry already filled, `MakeTPDeferred` returns `RC_OK` with `msg="OK_AMP_TP_DEFERRED"` so OMS never retries and double-enters.
- **Offline, closed-session & Kill safety:** `HF_Disconnected`, `HF_TradeDisabled`, and explicitly closed broker sessions suppress broker-mutating Kill/`HF_ErrorStorm` close/cancel spam. Kill blocks new risk and non-reducing modifications (`RC_KILL_ACTIVE`) while allowing flattening and strictly risk-reducing initial/tighter SL modifications (unchanged TP); Pause blocks new entries while PM keeps managing open positions.
- **Conservative risk sizing & open-risk cap:** lots floored to `lot_step` (or `MathMax(step, 1.0)` when `require_integer_volume`), capped by `max_volume_cap`, with `round_turn_cost_per_lot` folded into both risk and net R:R. Portfolio total open-risk % sums loss-side SL risk across open positions and pending orders (`BE` or profitable stop = `0.0`; any stop-less open position or pending order blocks new entries with `UNBOUNDED_OPEN_RISK`).
- **Bracket gap, reversal & retry safety:** wrong-sided SL/TP rejected immediately; `StopLevel`-blocked SL/TP defers non-blockingly into `g_oms_deferred[]`; unresolved `BRK_FAILED` entries bind only to newly opened naked positions; TP-dropped-in-profit deferrals clear cleanly without false `PM_EMERGENCY_EXIT`; ambiguous `TIMEOUT`/`CONNECTION`/`0` sends never resend (they poll broker state via `Exec_PollAmbiguousRecovery` with exact pending price+volume matching and exit with `unknown_outcome=true` if unconfirmed); non-reversal exits suppress same-bar re-entry; reversals support up to 8 signals; same-bar retry queue preserves transient risk & exec retries without double-entering already-submitted peer strategies.
- **Real-time PnL & slippage telemetry:** `Kernel_OnTradeEvent` deduplicates via a 256-entry ring buffer, records net deal PnL (`profit + swap + commission + fee`), and logs `price`/`comm`/`fee` on `DEAL_CLOSED`; `Exec_PlaceEntry` verifies async `PLACED` fills, skips bogus slippage on recovered net-adds, logs realized market slippage via `Exec_RecordEntrySlippage`, and accumulates `slippage_fills` / `cum_slippage_units`.

---

## 6. Unified Runtime Cycle (`Kernel_RunCycle`)

```mermaid
flowchart TD
    START(["Platform Event (OnTick / OnTimer / OnBarUpdate)"]) --> CC["Market_BeginCycleCache"]
    CC --> R["1. Exec_Reconcile (Flat Fast-Path / Scoped OMS vs Broker)"]
    R --> ACC["2. Refresh Account, TZ-Aligned Daily/Total DD, Connected, TradeAllowed"]
    ACC --> MKT["3. Market_Snapshot (Meta/1-Min Session/Precomputed Schedule/Expiry/Bar0 Cache)"]
    MKT --> TEL["State_MaybeLogTelemetry (incl. tdd & avg_slip)"]
    TEL --> GPA{"4. Gate Pass A: State_IsKillActive()?"}
    GPA -->|Yes| EXP{"Online, Session Open & Has Exposure?"}
    EXP -->|Yes| FLATTEN["PM_ExecuteForcedWithBackoff (Shared 2s->30s)"]
    EXP -->|No| END1(["Market_EndCycleCache + Dirty-Gated Kernel_SaveState & Return"])
    FLATTEN --> END1
    GPA -->|No| PM["PM_Step (Forced -> TTL -> Re-arm + Strategy Exit -> Trail)"]
    PM --> GPB{"5. Gate Pass B: All Entry Gates Clear?"}
    GPB -->|No| SKIP["Log GATE_SKIP (deduped)"]
    SKIP --> END2(["Market_EndCycleCache + Dirty-Gated Kernel_SaveState & Return"])
    GPB -->|Yes| BG{"Bar-Blocked & No Reversal/Retry?"}
    BG -->|Yes| END2
    BG -->|No| SIG["6a. Signals_FindEntries (Latch Bar) + Merge reverse_signals[8] + Retry Queue"]
    SIG --> RISK["6b. Risk_BuildIntents (Cached Meta, DistanceUnit, Integer Vol, RT-Cost R:R, Fixed Batch Margin)"]
    RISK --> PORT["6c. Portfolio_SelectIntents (Caps, Open Risk % + Pending SL Check, Single-Strat Netting, Rank)"]
    PORT --> EXEC["6d. Exec_PlaceEntry (Spread Units, Async Fill Poll, Slippage Helper, Retry Dedup, Bracket)"]
    EXEC --> REC["State_RecordExec + BRK_FAILED Error + Reconcile if Dirty"]
    REC --> END3(["Market_EndCycleCache + Dirty-Gated Kernel_SaveState & Return"])
```

### Gate Pass B Checks (Entry Blocking)

`KILL_ACTIVE`, `PAUSED`, `DISCONNECTED`, `TRADE_DISABLED`, `DATA_STALE` / `!snap_ok || !mkt.data_valid`, `SESSION_CLOSED`, `ENTRY_CUTOFF`, `CONTRACT_EXPIRING`, `SPREAD_TOO_WIDE`, `DAILY_DD_REACHED`, `TOTAL_DD_REACHED`, `ERROR_STORM`, `RECON_MISMATCH`.

---

## 7. Cross-Platform Migration Guide (MT5 → NinjaTrader 8 / cTrader / Python / IBKR)

When adapting SHATrade v4.6.7+ to another trading platform, **isolate platform/broker APIs in Bucket 2 (`Platform/<Target>/`) and adapt Bucket 1's MQL5-shaped primitives (`datetime`, `ulong`, magic/comment identity, attached SL/TP) to the target runtime**.

### 7.1 Key Migration Points to Consider

| # | Area | MT5 Behavior (Current) | What to Change on NinjaTrader 8 / cTrader / Python |
| :- | :--- | :--- | :--- |
| **1** | **Static globals → Instance classes** | MQL5 isolates each EA chart in its own process, so `static g_*` module state is safe. | Wrap each Core module's `static` fields into an instance class owned per strategy instance in shared `.NET` / Python runtimes. |
| **2** | **Non-blocking `SleepMs` & fill polling** | `Execution.{modify,recovery}.mqh` honor `ExecPolicy.non_blocking_poll` (live default `INP_ExecNonBlockingPoll = true`): `Exec_RetryDelay`, `Exec_PollAmbiguousRecovery`, `Exec_PollPostFillAndBracket`, and `Exec_ClosePosition` run 0-sleep single probes and defer adoption/settlement (`BRK_FAILED` / `CLOSE_SETTLING_ASYNC`) to `OnTimer` `Exec_Reconcile` + `PM_RearmBrackets`. | Keep `non_blocking_poll = true` for event-driven platforms (cTrader/NinjaTrader) and implement `SleepMs` as a no-op. |
| **3** | **Numeric `magic` & 31-char comment → String tags** | MT5 uses `ulong magic` and truncates comments to 31 chars in `AdapterMT5.mqh`. | Map `string owner_tag ↔ ulong` inside the adapter, or generalize `magic` to `string`. |
| **4** | **Numeric `ulong ticket` → String/GUID IDs** | MT5 assigns integer tickets. | Map broker string/GUID IDs to monotonic `ulong` handles inside the adapter, or switch DTO IDs to `string`. |
| **5** | **Attached SL/TP vs. OCO Child Orders** | MT5 attaches SL/TP onto a position (`PositionModify`); `CPlatformAdapterAMP` (extending `CPlatformAdapterDecorator`) demonstrates the resting-Limit-TP pattern. | Use OCO child stop/target orders inside the target adapter; return `stop_level_pts = 0`, `freeze_level_pts = 0`. |
| **6** | **Futures `point` vs. `tick_size` & `tick.last`** | v4.6.7 supports `DU_Auto` / `DU_Ticks`, `AC_Futures`, `require_integer_volume`, `round_turn_cost_per_lot`, `SYMBOL_EXPIRATION_TIME`, `real_volume`, and `tick.last` + `TPM_LastOrBidAsk` natively. | Populate `meta.tick_size`, `meta.expiration_time`, `bar.volume` (`real_volume`), and `tick.last` accurately in the target adapter (timestamps converted to UTC). |
| **7** | **State persistence (`IStateStore`)** | `CStateStoreMT5` writes atomically to `MQL5/Files/state/<key>.dat` (called only when `Kernel.stateio.mqh` rev counters or `peak_equity` delta demand it). | Implement `IStateStore` with atomic temp-file rename (`os.replace` in Python, `File.Replace` in C#) or SQLite/Redis. |
| **8** | **Broker-specific quirks (AMP pattern)** | AMP margin cutoff, safety mult/floor, resting Limit TP, and CQG sync deals live exclusively in `Brokers/AMPFuturesBlock.mqh` via `CPlatformAdapterDecorator`. | Add sibling broker decorators under `Platform/<Target>/Brokers/` without modifying `Core/` or `Strategies/`. |
| **9** | **Series bar order & timestamps** | Core expects `bars[0]` = newest and UTC epoch seconds. `Market_GetBars` calls `CopyBars(sym, tf, 1, live)` on intrabar updates. | Reverse oldest-first REST/DataFrame bars inside `int CopyBars(...)` and convert timestamps to UTC. |
| **10** | **Partial fills & reconciliation race** | `SendResult.partial_fill` and `SendResult.bracket_deferred` report partial/async fills; `Exec_ClosePosition` tracks `PositionKey` across ticket mutations. | Update adapter snapshot from execution callbacks before answering `GetOpenPositions` and emit `TradeEvent`. |

### 7.2 Migration Verification Checklist

1. Implement `IPlatformAdapter` (30 methods), `ILogSink`, and `IStateStore` (4 methods) inside `Platform/<Target>/` (do **not** touch `Core/` or `Strategies/`).
2. Translate Bucket 1 files (`Core/` + `Strategies/`) line-for-line.
3. Run the in-memory mock adapter, state-store, and cache tests (`E2E-23`, `E2E-34`, `E2E-55`, `E2E-56`, `E2E-57`, `E2E-58`).
4. Run all **199 E2E scenarios** (`E2E-1` through `E2E-199`, `417` checks, plus 98/98 `ResetEnv()` name+value parity) and all **11 realistic backtests** (9 CSV FX + 2 CME `MES`/AMP) and confirm identical order counts, trailing behavior, and safety invariants before attaching to sim/paper trading.

---

## 8. Structured Logging Events

- **Control, State & Health:** `GATE_SKIP`, `KILL_ON`, `KILL_OFF`, `ERROR_STORM_RESET`, `TOTAL_DD_RESET`, `STATE_RESTORED`, `PAUSE_TOGGLE`, `HEALTH_LATENCY_WARN`, `TELEMETRY` (`tdd`, `avg_slip`), `KERNEL_INIT`, `KERNEL_DEINIT`, `KERNEL_WARN`
- **Entry & OMS:** `ENTRY_SIGNAL`, `RISK_REJECT`, `PORT_APPROVE` (`open_risk`), `ORDER_SUBMIT` (`exp`, `price`, `slip`), `ORDER_PARTIAL_FILL`, `ORDER_REJECT`, `BRACKET_DEFERRED`, `BRACKET_UNVERIFIED`, `RECON_MISMATCH`, `DEAL_CLOSED` (`price`, `comm`, `fee`), `AMP_TP_RESYNC_FAIL`
- **Position Manager:** `PM_EXIT_FORCED`, `PM_EXIT_STRATEGY`, `PM_REVERSE`, `PM_TRAIL_MOVE`, `PM_TRAIL_SKIP`, `PM_TTL_CANCEL`, `PM_REARM_BRACKETS`, `PM_EMERGENCY_EXIT`

On MT5, `CLogSinkMT5` writes to the Experts terminal and mirrors to `<MT5 Data Folder>/MQL5/Files/logs/SHATrade_<run_id>.csv` when `INP_KernelLogToFile = true`.

## 9. Operational Constraints & Fail-Closed Semantics

- **Session-Unknown Policy (`MarketDataPlatform` & `AMP`)**: When broker session metadata is unavailable (`!broker_session_known`), new entries and AMP mutations (`CanMutateSymbol`) **fail closed** (blocked), while protective/emergency exits remain **fail-open** when `!broker_session_known` so risk reduction is never deadlocked by missing schedule metadata.
- **Residual MT5 / AMP Resting-TP TOCTOU Window**: Because MT5 has no native OCO between a netting position and a separate resting limit TP order, a narrow millisecond TOCTOU window exists on asynchronous stop-out. SHATrade bounds this via synchronous pre-close cancel, post-send parent recheck, and `m_reverse_suspect_halt` emergency Kill (cleared explicitly by `Kernel_ClearKill()` -> `Platform_ClearBrokerHalt()`).
- **Withdrawal-Induced Total Drawdown**: `StateManager` tracks peak equity (`peak_equity`) without broker cashflow history; a non-trading withdrawal can latch `HF_TotalDDReached` (`STATE_WITHDRAWAL_DD_SUSPECT` when `entries_sent == 0 && exits_sent == 0`), recoverable via `INP_KernelResetTotalDDOnStart = true` with a non-empty unique `INP_KernelRecoveryNonce` (one-shot) or `Kernel_ResetTotalDD()`.

### Dual-Ledger & Accepted Platform/External Residual Risks (v4.6.7)
- **AMP Resting-TP Non-OCO TOCTOU (`V464-10`)**: MT5 netting accounts lack exchange-side OCO linking between a position and a separate resting limit order. Mitigated by synchronous pre-close cancel, post-send parent recheck, `m_reverse_watch` 15s window, and `m_reverse_suspect_halt` emergency Kill (recoverable via `INP_KernelClearKillOnStart = true` with a non-empty unique `INP_KernelRecoveryNonce`, or `Kernel_ClearKill()`).
- **AMP Session-Close / Weekend Orphan Timing (`V464-12`)**: Orphan resting TP cancellation cannot execute while the exchange session is closed; `m_was_mutable` tracks session-reopen edges so `MaintainBroker` sweeps orphans immediately on reopen.
- **Single-Threaded Ambient Execution State (`V464-23`)**: `g_exec_*` caches and `LastReadOk()` assume MT5's single-threaded per-EA event loop; concurrent multi-chart deployments on the same symbol+timeframe must assign distinct `INP_KernelMagicBase` (spaced `>= 100`) and distinct `INP_InstanceId` (or rely on auto `ChartID()`).
- **Native Windows `MetaEditor64` Compilation Gate (`V464-28`)**: Linux CI verifies C++20 compilation, static portability/DAG gates, `98/98` `ResetEnv()` name+value parity, and `417/417` assertions; native Windows `MetaEditor64` compilation (`.github/workflows/ci.yml` / `scripts/compile_mql5.ps1`) remains a mandatory external pre-live gate.
- **Same-Day Manual TP Cancellation Policy (`V464-30`)**: If a tracked resting TP disappears on the same server day it was placed, SHATrade treats it as an intentional manual trader cancel (`AMP_TP_MANUAL_CANCEL_DETECTED`) and does not re-arm; overnight `ORDER_TIME_DAY` expiry (next server day) auto-re-arms.
