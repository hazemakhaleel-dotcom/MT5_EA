# SHATrade — Architecture v4.5 (Two-Bucket Portable, Pre-Live Hardened, Optimized, Multi-Asset & AMP-Optional)

**Date:** December 25, 2026 • **Compiler Verified:** MetaEditor64 build 6416 (7/7 `.mq5` targets, `0 errors, 0 warnings`)

## 1. Overview

SHATrade v4.5 builds on the strict **two-bucket modular split** with pre-live hardening, hot-path optimizations, and lean consolidation: `46` MQL5 files, dirty-gated account-scoped state I/O in `Core/Kernel/Kernel.stateio.mqh` with `HF_StateSaveFailed` gating and legacy key migration, platform-neutral `RetReason` classification (incl. `RR_SpreadTooWide`, zero `.msg ==` checks in Core), `-1` read error sentinels on `IPlatformAdapter` (`27` methods incl. `GetAccountIdentity()`), a 1-minute `AdapterMT5::IsSessionOpen` cache, cross-tick `bar[0]` incremental `Market_GetBars` cache, cached `SymbolMeta` in `Risk_BuildOrder` (L3 → L2), live-safe defaults across `109` non-group inputs (`INP_StrategyId` + `StrategyInputs/EMACross.inputs.mqh` + `StrategyInputs/SRBreak.inputs.mqh`, `INP_KernelClearLatches`, `6` `"HH:MM"` Market strings + `INP_MarketEarlyCloseDates`, `7` AMP inputs) verified against `presets/*.set`, duplicate-chart `GlobalVariable` lock, flat `Exec_Reconcile` fast-path, reusable `CTrade m_trade`, Option A native-SL/TP `AMPFuturesBlock.mqh`, and capped 128-slot dedup caches:

- **Bucket 1 — Portable Framework (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 API calls, zero `<Trade/Trade.mqh>`, zero `MqlRates` / `ENUM_TIMEFRAMES` / `ENUM_ORDER_TYPE` / `MqlTradeTransaction` / `File*` / `Folder*` / `PrintFormat`, zero `input` declarations, and zero AMP broker references. Contains all trading logic, domain DTOs, safety gates, OMS/reconciliation, trailing, and plug-and-play `IStrategy` modules. Migrating to another language/platform requires translating syntax only — **no business-logic rewrite**.
- **Bucket 2 — Platform-Bound Shell (`SHATrade/Platform/MT5/`):** Isolates **every** MT5-specific API, EA input dialog, console/CSV log sink, atomic file persistence store (`CStateStoreMT5`), enum translator, lifecycle callback (`OnInit`, `OnTick`, `OnTimer`, `OnTradeTransaction`, `OnDeinit`), and the optional toggleable **AMP Futures** decorator/preset (`Brokers/AMPFuturesBlock.mqh`). Moving to **NinjaTrader 8 (C#)**, **cTrader (C#)**, **Python**, or **IBKR** means rewriting **only Bucket 2**.

Every runtime cycle strictly enforces **exit-before-entry**: open positions and stale pending orders are managed (risk reduction) before new entries are evaluated (risk addition).

---

## 2. Two-Bucket Target Architecture

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Portable Framework (Translate syntax only, zero platform/broker rewrite)"]
        direction TB
        STRAT["Strategies/ (Plug-and-Play IStrategy)<br/>EMACross · SRBreak · Common/MaxHoldExit · Future Strategies"]
        CORE["Core/ (Strict Layered DAG, L0-L5)<br/>Shared (incl. IStateStore) · State · MarketPlatform · SignalRegistry<br/>Risk · Execution/OMS · Portfolio · PositionManager · Kernel + Kernel.stateio"]
        PORT["Core/Platform/ (Port Contract)<br/>IPlatformAdapter (27 methods) · CPlatformAdapterDecorator · ILogSink · IStateStore<br/>Bar · Timeframe · OrderKind · FillPolicy · DealDirection · TradeEvent · RetReason"]
        STRAT --> CORE
        CORE --> PORT
    end

    subgraph B2["Bucket 2 — Platform-Bound Shell (Rewrite ONLY this bucket per platform)"]
        direction LR
        MT5["Platform/MT5/ (Implemented)<br/>AdapterMT5.mqh + CStateStoreMT5 · Inputs.mqh · Main.mqh · Main.mq5"]
        AMP["Platform/MT5/Brokers/<br/>AMPFuturesBlock.mqh (Optional Option A)"]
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
| **Bucket 1 (Portable)** | `Core/Shared/TSB.ids.mqh` | `RC`, `RetReason` (`RR_None`..`RR_NoMoney`), `HealthFlag` (incl. `HF_TotalDDReached`, `HF_ContractExpiring`, `HF_StateSaveFailed`), `AssetClass`, `DistanceUnitMode`, `TriggerPriceMode`, `AccountMarginMode`, `RetInfo` (`RetMakeReason`), `TSB_MAGIC_SPAN=100` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.types.mqh` | Neutral `Bar`, `Timeframe`, `OrderKind`, `FillPolicy`, `DealDirection`, `TradeEvent`, `SymbolMeta` (`expiration_time`), `TickInfo` (`last`), `MarketSnapshot` (`broker_session_known=false` default, schedule/expiry/`last`/`spread_units`), `EntrySignal`, `ExitAdvice` (`XR_ContractExpiry`), `PositionInfo` (`naked_audited`), `OrderInfo` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.math.mqh` | Rounding, flooring, price normalization, `DistanceUnit(meta, mode)`, shared `CalcEMARun` / `CalcEMA` / `CalcEMAPair`, bounded `CalcATR` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.util.mqh` | `MagicBase`, `MagicFor`, `IsOwnedMagic`, `PositionKey`, `TimeframeSeconds`, pure UTC `TimeISO`, `DayKey`, `DayOfWeek`, collision-hashed `SanitizeKey`, string formatters (`SAVE_FAIL`) | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.logger.mqh` | `ILogSink` port + `Logger_SetSink`/`Init`/`Deinit`/`Kernel_Log` (closes old sink on swap) | None (routed through `ILogSink`) |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.persistence.mqh` | `IStateStore` port (`Save`, `Load`, `Remove`) + `StateStore_*` facade + account-aware `StateStore_MakeKey(symbol, magic_base, account_id="")` | None (routed through `IStateStore`) |
| **Bucket 1 (Portable)** | `Core/Platform/PlatformContract.mqh` | Inlined `SendRequest`, `SendResult` (`partial_fill`, `bracket_deferred`), `DealInfo` (`DealDirection`); `IPlatformAdapter` (27 methods incl. `GetAccountIdentity()`, `-1` error sentinels on `CopyBars`/`GetOpenPositions`/`GetOpenOrders`), `CPlatformAdapterDecorator`, + `Platform_*` & `*Checked` facade | None |
| **Bucket 1 (Portable)** | `Core/State/State.types.mqh`, `StateManager.mqh` | Telemetry (`peak_equity`, `total_dd_pct`, `cum_slippage_units`, `slippage_fills`), health bitmask, TZ-aligned `State_DayKey`, daily/total DD% (`STATE_WITHDRAWAL_DD_SUSPECT`) + `HF_ErrorStorm` latches, `State_PersistRev()` + zero-copy getters | None |
| **Bucket 1 (Portable)** | `Core/MarketPlatform/Market.types.mqh`, `MarketDataPlatform.mqh` | 6 `*_min` schedule fields + `Market_HMToMin` / `Market_ParseHHMM` / `Market_IsCutoffConfigValid`; precomputed schedule bounds; TTL `SymbolMeta` cache, 1-min session cache, cross-tick `bar[0]` incremental `Market_GetBars` cache + cycle `bar0` time cache, `Market_EvalSchedule` (`now <= 0` fail-safe), `Market_EvalExpiry`, atomic `MarketSnapshot` | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Signals/Signals.types.mqh`, `SignalRegistry.mqh` | Unified `IEntrySignalBlock`, `IExitSignalBlock`, `IStrategy` + single consolidated entry/exit/strategy registry (`TSB_MAX_SIGNAL_BLOCKS = 32`, symbol-mismatch guard) | None |
| **Bucket 1 (Portable)** | `Core/Risk/Risk.types.mqh`, `RiskManagement.mqh` | Strict side/kind validation, directional SL/TP, live-tick `SL_CROSSED_LIVE`/`ENTRY_PRICE_STALE`/worse-of-live sizing on `OK_Market`, `DistanceUnit` min stop, RT-cost R:R & `risk_per_lot`, cached `Market_GetCachedMeta` (L3 → L2), integer volume / `max_volume_cap`, floor sizing, bounded fixed batch margin budget | None (via `Platform_*`, `MarketDataPlatform`) |
| **Bucket 1 (Portable)** | `Core/Execution/Execution.{types,brackets,reconcile,modify,recovery}.mqh`, `ExecutionOMS.mqh` | Single source of truth OMS, `Exec_DeferredRev()`, flat `Exec_Reconcile` fast-path, `RetReason`-based ambiguous recovery (`Exec_PollAmbiguousRecovery`), netting partial-reduction/scale-in SL/TP preservation, `Exec_AttachOrModify` live-ticket & Kill risk-reducing SL guard, `Exec_CancelOrder` foreign-magic guard, `PositionKey`-safe `Exec_ClosePosition`, NaN-safe Stop/Freeze geometry (`check_tp` flag), naked-only `BRK_FAILED` binding | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Portfolio/Portfolio.mqh` | Inlined `PortfolioState`; global/per-symbol caps, total open risk % cap (`UNBOUNDED_OPEN_RISK` on open positions AND pending orders), pending order counting (`OrderInfo.side`), hedging gate, single-strategy netting guard, clamped strength/finite RR tie-break | None |
| **Bucket 1 (Portable)** | `Core/PositionManager/PM.{types,TradeLifecycle,ExitExecutor}.mqh`, `PositionManager.mqh` | Offline & closed-session-safe (`broker_session_known`) exit-first waterfall (`XR_SessionEnd`, `XR_ContractExpiry`), `PM_TracksRev()`, `TriggerPriceMode` (`TPM_BidAsk`/`TPM_LastOrBidAsk` with `5x` spread `last` sanity band), non-widening `PM_RearmBrackets`, `check_tp=false` SL trailing, `PositionInfo.naked_audited` audit dedup, `PM_ExportTracks`/`PM_RestoreTracks` validation, best-effort forced exit, `reverse_signals[8]` | None |
| **Bucket 1 (Portable)** | `Core/Kernel/Kernel.types.mqh`, `Kernel.stateio.mqh`, `RuntimeKernel.mqh` | `Kernel_ApplyAssetClassProfile`; account-scoped dirty-gated `Kernel.stateio.mqh` (`Kernel_StateKey`, legacy migration, `HF_StateSaveFailed`, CRC quarantine); dual gate passes (`!acc_ok` + `HF_StateSaveFailed` before bar-dedup), explicit `clear_quarantine` on `Kernel_ClearKill`, open-risk summation, closed-session-aware Kill backoff, 64-deal ring dedup in `Kernel_OnTradeEvent(TradeEvent)` | None (via `Platform_*`, `IStateStore`) |
| **Bucket 1 (Portable)** | `Strategies/EMACross/EMACrossStrategy.mqh` | Inlined `EMACrossConfig`; plug-and-play `CEMACrossStrategy` (`IStrategy`) + `CEntryEMACross`/`CExitEMACross`, shared `EMACross_EvalCross`, capped 128-slot `CBarDedupCache`, `take_atr_mult == 0.0` TP-disable, `CalcEMAPair`, finite/crossed-quote guards | None |
| **Bucket 1 (Portable)** | `Strategies/SRBreak/SRBreakStrategy.mqh` | Inlined `SRBreakConfig`/`SRZone`; causal multi-touch `H4` S/R breakout (`CSRBreakStrategy`, `CEntrySRBreak`, `CExitSRBreak`, `SRBreak_EvalSignal`), 128-slot `CSRBreakBarCache`, optional 20-bar volume ratio filter, weekend-aware bar-count exit | None |
| **Bucket 1 (Portable)** | `Strategies/Common/MaxHoldExit.mqh` | Standalone trading-bar max-hold exit plugin (`IExitSignalBlock`, magic-scoped, 48h weekend subtraction in wall-clock fallback) | None |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/AdapterMT5.mqh` | **Sole** MT5 API, `<Trade/Trade.mqh>`, reusable `CTrade m_trade`, 1-min `IsSessionOpen` cache + `ResetCaches()`, `SYMBOL_FILLING_MODE` bitmask filtering, `SYMBOL_TRADE_MODE_*` guards, 2-attempt snapshot retry with `-1` sentinel, `MT5_ClassifyReason`, `GetAccountIdentity()`, `CLogSinkMT5`, atomic `CStateStoreMT5`, `PlatformMT5_Bind()`/`Unbind()` | MT5 / MQL5 |
| **Bucket 2 (Optional Broker)** | `Platform/MT5/Brokers/AMPFuturesBlock.mqh` | Standalone toggleable Option A AMP Futures block (`INP_AMPEnable`, default `false`): extends `CPlatformAdapterDecorator` (2 overrides: `CheckMargin` + `GetDealInfo`), native MT5 SL/TP only, `AMP_ApplyConfig` CME Globex preset (preserving explicit non-zero user expiry overrides), margin safety mult & floor, `AMP_IsSyncCorrectionDeal` | Pure decorator over `CPlatformAdapterDecorator` + `KernelConfig` |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Inputs.mqh`, `StrategyInputs/*.inputs.mqh` | Centralized MT5 `input group` UI parameters (`109` non-group inputs with live-safe defaults: top `ENUM_StrategyId`/`INP_StrategyId` selector + per-strategy `EMACross.inputs.mqh` & `SRBreak.inputs.mqh`, `Shared Exit Signals`, `INP_KernelClearLatches`, `6` `"HH:MM"` Market strings + `INP_MarketEarlyCloseDates`, `7` AMP inputs; all comments `<= 63` chars) | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mqh` | MT5 composition root tying `Inputs`, `AdapterMT5`, `RuntimeKernel`, optional `AMPFuturesBlock`, and active `Strategies/` | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mq5` | Thin MT5 EA entrypoint (`v4.50`; NaN-safe `ValidateInputs` (with `ValidateActiveStrategyInputs` / `RegisterActiveStrategy` Option 1B dispatch) + `Market_IsCutoffConfigValid`; parses `"HH:MM"` strings via `Market_ParseHHMM`; auto-disables `persist_state` under `MQL_TESTER`; conditional AMP preset/binding; delegates asset profile to `Kernel_Init`; calls `PlatformMT5_Unbind()` on error/`OnDeinit`) | MT5 / MQL5 |

> Enforced automatically on every run of [`tests/run_e2e_backtest.py`](tests/run_e2e_backtest.py): any MT5 API, series/indicator/symbol/history/book/UI/chart/network/timer call, struct, enum, `File*`/`Folder*` I/O call, `input` declaration, `Platform/MT5`, or `AMP_*` reference inside `Core/` or `Strategies/` — or any key mismatch in `presets/*.set` — fails the build immediately.

---

## 3. Strict Layering (Dependency DAG)

Every `#include` strictly targets a lower layer (or files inside the same block). `Strategies/` may include **only** `Core/Shared`, `Core/MarketPlatform`, and `Core/Signals` (never `Execution`, `Kernel`, or `Platform/`).

```mermaid
flowchart TD
    M["Bucket 2: Platform/MT5 (Main.mq5 / Main.mqh / Inputs.mqh / AdapterMT5.mqh)"]
    AMP["Bucket 2: Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional)"]
    ST["Bucket 1: Strategies/ (EMACross, SRBreak, Common/MaxHoldExit)"]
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
    AMP --> L2ST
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

## 4. Architectural Evolution (v3.1 → v4.5)

| Version | Key Improvements |
| :--- | :--- |
| **v3.1** | Strict downward DAG; centralized `Inputs.mqh`; collapsed DTOs; `TSB_MAGIC_SPAN = 100`; split connectivity vs AutoTrading; strict `HF_ErrorStorm` latch; separate `g_oms_deferred[]` registry; snapshot-fail safety; cumulative margin checks; 1-min session cache & per-bar ATR cache. |
| **v3.2** | MetaEditor64 build 6416 verified (`0 errors, 0 warnings`); fixed `#define` magic constants and 1-arg `AccountInfoDouble`; added `Test_E2E_Integration.mq5`, 22-scenario stress suite, and M1/M15/H1/H4/D1 real historical backtests; fixed `PM_RearmBrackets` reference-aliasing bug. |
| **v4.0** | **2-Bucket Portable Split:** moved Core to `Core/`, plug-and-play strategies to `Strategies/`, MT5 shell to `Platform/MT5/`. Introduced `IPlatformAdapter` (29 methods), `ILogSink`, `IStrategy`, neutral DTOs/enums, pure UTC `TSB::TimeISO`, `SendResult.partial_fill`, Bucket 1 portability gate, and E2E-23/24/25 proofs. |
| **v4.1** | **Hardening, Optimization & Simplification Pass:** trimmed `IPlatformAdapter` to 28 methods; offline PM/Kill short-circuit; `pos.tp` StopLevel check; `BRK_FAILED` unresolved binding; fixed batch margin budget; `equity <= 0` DD/Kill & monotonic rollover; `INVALID_FILL` fallback; `TIMEOUT` pre-ticket dedup; same-bar retry queue; `g_strategies[]` retention & collision warning; `reverse_signals[8]`; per-cycle cache; bounded `CalcEMA`/`CalcATR` + `CalcEMAPair`; `CBarDedupCache`; 33 E2E scenarios + GitHub Actions CI. |
| **v4.2** | **Universal Live Safety, Multi-Asset Futures Support & Optional AMP Block:** added `IStateStore` (`TSB.persistence.mqh` + atomic `CStateStoreMT5`), persistent peak-equity `HF_TotalDDReached` + `Kernel_ResetTotalDD`, Portfolio total open-risk % cap (`BE = 0`), realized entry slippage telemetry, `HH:MM` Globex sessions / separate entry cutoff / daily maintenance break / TZ offset / Friday-only flatten; configurable `AssetClass`, `DistanceUnitMode`, `TriggerPriceMode` + `tick.last`, contract expiry block/flatten, integer contract sizing, `max_volume_cap`, `round_turn_cost_per_lot` R:R/risk, single-strategy netting guard; standalone toggleable `Platform/MT5/Brokers/AMPFuturesBlock.mqh`; expanded suite to 45 E2E scenarios + 9 MTF backtests. |
| **v4.3** | **Simplification, Deep Adversarial Fixes & Realistic E2E/Backtest Hardening:** trimmed `IPlatformAdapter` to 26 methods (`int CopyBars`) + added `CPlatformAdapterDecorator`; merged `EntrySignals`/`ExitSignals`/`StrategyRegistry` into `SignalRegistry.mqh`; removed `Execution.retry.mqh` and dead symbols; fixed 4 P0s, 6 P1s, and 8 P2s; upgraded simulator & backtests to 4-tick OHLC + true netting + MTM + stop slippage + Limit TP fills + real-disk I/O; added `Test_v42_Safety_MultiAsset_AMP.mq5`, **55 E2E scenarios**, and **11 backtests** (9 FX + 2 CME `MES`/AMP). |
| **v4.4** | **Hot-Path Optimization, Simplification & Review Hardening:** folded `Platform.types.mqh`, `Portfolio.types.mqh`, and `EMACross.types.mqh` into their sole parents (`42` → `40` MQL5 files); extracted dirty-gated `Core/Kernel/Kernel.stateio.mqh` keyed by `State_PersistRev()`, `PM_TracksRev()`, and `Exec_DeferredRev()` (`0` steady-state serializations, `END=1` trailer + throttled rev sync); added 1-min `AdapterMT5::IsSessionOpen` cache + lazy `AMP::CanMutateSymbol`; added cross-tick `bar[0]` incremental `Market_GetBars` cache + cycle `bar0` time cache (reordered `Market_BarTime` ahead of `Market_GetBars`, non-zero caching only, full-reload refresh); added downward L3 → L2 `RiskManagement.mqh` → `MarketDataPlatform.mqh` edge for cached `SymbolMeta` + removed dead `Risk_BuildIntents(..., bool)` overload; added precomputed `*_min` schedule bounds + bounds-validated `Market_ParseHHMM` (rejecting `"24:00"` when `allow_24=false`, `"25:00"`, `"12:60"`, overflow, and interior spaces); collapsed inputs `105` → `91` (`6` `"HH:MM"` Market strings + `8` AMP inputs); preserved explicit non-zero user expiry overrides in `AMP_ApplyConfig`; added zero-copy `State_*` getters, flat `Exec_Reconcile` fast-path (with `out.notes`), reusable `CTrade m_trade` + single `SYMBOL_TRADE_EXEMODE` read + empty-list fast returns + `IsStopped()` guards + `bracket_deferred` on missing `position_ticket`, typed zero-alloc `CBarDedupCache`, deduplicated OMS (`Exec_RecordEntrySlippage`, `Exec_TryRecoverAfterRetry` w/ magic guard, `Exec_PollPostFillAndBracket` preserving existing leg, `Exec_ClosePosition` flip guard) and AMP (`FindPositionByKey`, `MakeTPDeferred`, magic + not-profit-side + vanished-TP guards); per-symbol forced-exit backoff, stale-tick session/expiry flatten, closed-session TTL cancel suppression, pure TP-only deferral clear, and transient `equity==0 && balance>0` guard; expanded suite to **61 E2E scenarios** (`E2E-56..61`) and **149 script assertions**. |

---

## 5. Core Invariants

- **Platform port enforcement:** `Kernel_Init` returns `false` if no `IPlatformAdapter` is bound via `Platform_SetAdapter`. Core never references MT5 APIs, `AdapterMT5`, or `AMPFuturesBlock`.
- **Execution/OMS** is the single source of truth for scoped positions and pending orders (`symbol_filter`, `[magic_base, magic_base + TSB_MAGIC_SPAN)`). `Exec_Reconcile` short-circuits cleanly when both broker and cached position/order/deferred lists are empty and immediately adopts new broker state. `Exec_ClosePosition` matches residuals by `PositionKey` so NETTING partial-close ticket mutations retry cleanly to flat.
- **Exit before Entry** on every runtime cycle (quote-dependent actions skipped cleanly on invalid snapshots; strategy exits still evaluate when a deferred bracket is waiting on `StopLevel`).
- **Dirty-gated, account-scoped atomic restart persistence (`Kernel.stateio.mqh`):** `Kernel_SaveState()` checks revision counters (`State_PersistRev`, `PM_TracksRev`, `Exec_DeferredRev`) plus throttled `State_PeakEquity()` delta before building payloads (`0` serializations on unchanged ticks). Keys are account-scoped via `Kernel_StateKey` (`symbol + magic_base + Platform_GetAccountIdentity()`), with 1-step automatic migration from legacy 2-arg keys. Save failures set `HF_StateSaveFailed` (blocking new entries in Gate Pass B until save succeeds). Corrupt state files latch `STATE_CORRUPT_QUARANTINED` Kill and require explicit `Kernel_ClearKill(..., true)`. Auto-disabled under `MQL_TESTER`.
- **StopLevel vs. DistanceUnit:** user-facing spread, deviation, min-stop, BE buffer, and trail distances use `TSB::DistanceUnit(meta, mode)` (`DU_Auto` resolves to `tick_size` when `tick_size > point * 1.0001`, e.g. CME `ES`/`MES`). Broker-level `StopLevel`/`FreezeLevel` stay strictly in `meta.point`, and `Exec_DeviationToBrokerPoints` converts slippage deviation back to broker points.
- **Option A AMP Futures safety (`AMPFuturesBlock.mqh`):** `CPlatformAdapterAMP` inherits `CPlatformAdapterDecorator`, overrides only `CheckMargin` (safety multiplier + per-contract floor) and `GetDealInfo` (filtering CQG `AMP_IsSyncCorrectionDeal` rows), and passes all order/position SL/TP natively to MT5 without shadow-OMS state or `StateManager` coupling. `AMP_ApplyConfig` configures CME Globex schedules (`15:30` cutoff / `15:45` flatten / `16:00–17:00` break) while preserving explicit non-zero user expiry overrides.
- **Offline, closed-session & Kill safety:** `HF_Disconnected`, `HF_TradeDisabled`, and explicitly closed broker sessions (`broker_session_known && !broker_session_open`) suppress broker-mutating Kill/`HF_ErrorStorm` close/cancel spam. Kill blocks new risk and non-reducing modifications (`RC_KILL_ACTIVE`) while allowing flattening and strictly risk-reducing initial/tighter SL modifications (unchanged TP); Pause blocks new entries while PM keeps managing open positions.
- **Conservative risk sizing & open-risk cap:** lots floored to `lot_step` (or `MathMax(step, 1.0)` when `require_integer_volume`), capped by `max_volume_cap`, with `round_turn_cost_per_lot` folded into both risk and net R:R, and `OK_Market` live-tick `SL_CROSSED_LIVE`/`ENTRY_PRICE_STALE`/worse-of-live sizing. Portfolio total open-risk % sums loss-side SL risk across open positions and pending orders (`BE` or profitable stop = `0.0`; any stop-less open position or pending order blocks new entries with `UNBOUNDED_OPEN_RISK`).
- **Bracket gap, reversal & retry safety:** wrong-sided SL/TP rejected immediately; `StopLevel`-blocked SL/TP defers non-blockingly into `g_oms_deferred[]` when `allow_deferred_sl = true` (rejected when live-safe default `false`); unresolved `BRK_FAILED` entries bind only to newly opened naked positions; TP-dropped-in-profit deferrals clear cleanly without false `PM_EMERGENCY_EXIT`; ambiguous `RR_AmbiguousSend` sends never resend (they poll broker state via `Exec_PollAmbiguousRecovery` with exact pending price+volume matching, exit with `unknown_outcome=true` if unconfirmed, and persist an unverified bracket); non-reversal exits suppress same-bar re-entry; reversals support up to 8 signals; same-bar retry queue preserves transient risk & exec retries without double-entering already-submitted peer strategies.
- **Real-time PnL & slippage telemetry:** `Kernel_OnTradeEvent` deduplicates via a 64-entry ring buffer, records net deal PnL (`profit + swap + commission + fee`), and logs `price`/`comm`/`fee` on `DEAL_CLOSED`; `Exec_PlaceEntry` verifies async `PLACED` fills, skips bogus slippage on recovered net-adds, logs realized market slippage via `Exec_RecordEntrySlippage`, and accumulates `slippage_fills` / `cum_slippage_units`.

---

## 6. Unified Runtime Cycle (`Kernel_RunCycle`)

```mermaid
flowchart TD
    START(["Platform Event (OnTick / OnTimer / OnBarUpdate)"]) --> CC["Market_BeginCycleCache"]
    CC --> R["1. Exec_Reconcile (Flat Fast-Path / -1 Read Guard / Scoped OMS vs Broker)"]
    R --> ACC["2. Refresh Account, TZ-Aligned Daily/Total DD, Connected, TradeAllowed"]
    ACC --> MKT["3. Market_Snapshot (Meta/1-Min Session/Precomputed Schedule/Expiry/Bar0 Cache)"]
    MKT --> TEL["State_MaybeLogTelemetry (incl. tdd & avg_slip)"]
    TEL --> GPA{"4. Gate Pass A: State_IsKillActive()?"}
    GPA -->|Yes| EXP{"Online, Session Known/Open & Has Exposure?"}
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
    SIG --> RISK["6b. Risk_BuildIntents (Cached Meta, Live-Tick Guard, DistanceUnit, Integer Vol, RT-Cost R:R, Fixed Batch Margin)"]
    RISK --> PORT["6c. Portfolio_SelectIntents (Caps, Open Risk % + Pending SL Check, Single-Strat Netting, Rank)"]
    PORT --> EXEC["6d. Exec_PlaceEntry (Spread Units, RetReason Recovery, Netting SL/TP Preserve, Slippage Helper, Bracket)"]
    EXEC --> REC["State_RecordExec + BRK_FAILED Error + Reconcile if Dirty"]
    REC --> END3(["Market_EndCycleCache + Dirty-Gated Kernel_SaveState & Return"])
```

### Gate Pass B Checks (Entry Blocking)

`KILL_ACTIVE`, `PAUSED`, `DISCONNECTED`, `TRADE_DISABLED`, `ACCOUNT_INFO_UNAVAILABLE`, `DATA_STALE` / `!snap_ok || !mkt.data_valid`, `SESSION_CLOSED`, `ENTRY_CUTOFF`, `CONTRACT_EXPIRING`, `SPREAD_TOO_WIDE`, `DAILY_DD_REACHED`, `TOTAL_DD_REACHED`, `ERROR_STORM`, `RECON_MISMATCH`, `STATE_SAVE_FAILED`.

### 6.1 Multi-Strategy Selection (Option 1B), Future Parent Combiner & Standalone Binaries

- **Option 1B (Active Now — Single `.ex5`):** `Main.mq5` exposes a top `ENUM_StrategyId` / `INP_StrategyId` dropdown in `Inputs.mqh`. Each strategy's MT5 parameters live in an isolated Bucket-2 header (`Platform/MT5/StrategyInputs/<Name>.inputs.mqh`, starting with `EMACross.inputs.mqh`). `ValidateActiveStrategyInputs` and `RegisterActiveStrategy` validate, configure, and register **only** the selected strategy (`0%` tick overhead from inactive strategies in live trading or Strategy Tester).
- **Future Parent Combiner (`CCompositeStrategy : IStrategy`, Bucket 1 `Strategies/Common/CompositeStrategy.mqh`):** Wraps multiple standalone child `IStrategy*` blocks behind a single `IStrategy` and single magic number (Futures/Netting-safe, **zero** changes to `Core/`). Planned rules:
  - `AggEntryMode`: `AGG_ALL` (unanimous), `AGG_QUORUM` (`K`-of-`N`), `AGG_WEIGHTED` (signed strength score vs. threshold with `is_required` children), `AGG_FILTER_TRIGGER` (bias filter + primary trigger).
  - `signal_ttl_bars`: optional bar memory (`0` = exact same bar, `1..N` = impulse alignment window).
  - `AggBracketMode`: `BRK_PRIMARY` (default), `BRK_CONSERVATIVE` (widest SL / nearest TP), `BRK_PARENT_ATR`.
  - `AggExitMode`: `EXIT_ANY` (safest default), `EXIT_PRIMARY`, `EXIT_MAJORITY` (all child exits scoped to the parent's single `owned_magic`).
- **Future Standalone Single-Strategy `.ex5` Binaries:** Because Bucket-1 strategies are `input`-free and Bucket-2 inputs live in `StrategyInputs/<Name>.inputs.mqh`, any winning strategy can later be compiled into its own `.ex5` via a thin launcher including only the shared framework inputs + that strategy's `.inputs.mqh` (hiding all other strategies completely from the binary and MT5 Inputs dialog).

---

## 7. Cross-Platform Migration Guide (MT5 → NinjaTrader 8 / cTrader / Python / IBKR)

When migrating SHATrade v4.5+ to another trading platform, **copy Bucket 1 (`Core/` + `Strategies/`) and rewrite only Bucket 2 (`Platform/<Target>/`)**.

### 7.1 Key Migration Points to Consider

| # | Area | MT5 Behavior (Current) | What to Change on NinjaTrader 8 / cTrader / Python |
| :- | :--- | :--- | :--- |
| **1** | **Static globals → Instance classes** | MQL5 isolates each EA chart in its own process, so `static g_*` module state is safe. | Wrap each Core module's `static` fields into an instance class owned per strategy instance in shared `.NET` / Python runtimes. |
| **2** | **Retry backoff & fill polling (`SleepMs`)** | `Execution.{modify,recovery}.mqh` use bounded `Exec_RetryDelay`, `Exec_PollAmbiguousRecovery`, and `Exec_PollPostFillAndBracket` capped by `fill_poll_ms` (`<= 2000ms` close settle), respecting `max_retries` and falling back to `BRK_FAILED` / `Exec_Reconcile` + `PM_RearmBrackets`. | On single-threaded event-driven platforms (cTrader/NinjaTrader), implement `SleepMs` as a no-op or short bounded yield and set `fill_poll_ms = 0` so polling defers cleanly to timer/execution callbacks. |
| **3** | **Numeric `magic` & 31-char comment → String tags** | MT5 uses `ulong magic` and truncates comments to 31 chars in `AdapterMT5.mqh`. | Map `string owner_tag ↔ ulong` inside the adapter, or generalize `magic` to `string`. |
| **4** | **Numeric `ulong ticket` → String/GUID IDs** | MT5 assigns integer tickets. | Map broker string/GUID IDs to monotonic `ulong` handles inside the adapter, or switch DTO IDs to `string`. |
| **5** | **Attached SL/TP vs. OCO Child Orders** | MT5 attaches native SL/TP onto positions (`PositionModify`); Option A `AMPFuturesBlock.mqh` passes native SL/TP through cleanly. | Use native OCO bracket orders inside the target adapter; return `stop_level_pts = 0`, `freeze_level_pts = 0`. |
| **6** | **Futures `point` vs. `tick_size` & `tick.last`** | v4.5 supports `DU_Auto` / `DU_Ticks`, `AC_Futures`, `require_integer_volume`, `round_turn_cost_per_lot`, `SYMBOL_EXPIRATION_TIME`, `real_volume`, and `tick.last` + `TPM_LastOrBidAsk` (with `5x` spread sanity band) natively. | Populate `meta.tick_size`, `meta.expiration_time`, `bar.volume` (`real_volume`), and `tick.last` accurately in the target adapter (timestamps converted to UTC). |
| **7** | **State persistence (`IStateStore`)** | `CStateStoreMT5` writes atomically to `MQL5/Files/state/<key>.dat` keyed by account identity (`GetAccountIdentity()`), called only when `Kernel.stateio.mqh` rev counters or `peak_equity` delta demand it. | Implement `IStateStore` with atomic temp-file rename (`os.replace` in Python, `File.Replace` in C#) or SQLite/Redis, and return a stable broker/account ID from `GetAccountIdentity()`. |
| **8** | **Broker-specific quirks (AMP pattern)** | AMP CME schedule preset, margin safety mult/floor, and CQG sync-deal filtering live exclusively in `Brokers/AMPFuturesBlock.mqh` via `CPlatformAdapterDecorator`. | Add sibling broker decorators under `Platform/<Target>/Brokers/` without modifying `Core/` or `Strategies/`. |
| **9** | **Series bar order & timestamps** | Core expects `bars[0]` = newest and UTC epoch seconds. `Market_GetBars` calls `CopyBars(sym, tf, 1, live)` on intrabar updates; read errors return `-1`. | Reverse oldest-first REST/DataFrame bars inside `int CopyBars(...)`, convert timestamps to UTC, and return `-1` on read failures. |
| **10** | **Partial fills & reconciliation race** | `SendResult.partial_fill` and `SendResult.bracket_deferred` report partial/async fills; `Exec_ClosePosition` & `Exec_AttachOrModify` resolve `PositionKey` across netting ticket mutations; broker error classification uses platform-neutral `RetReason`. | Update adapter snapshot from execution callbacks before answering `GetOpenPositions`, map broker errors to `RetReason`, and emit `TradeEvent`. |

### 7.2 Migration Verification Checklist

1. Implement `IPlatformAdapter` (27 methods incl. `GetAccountIdentity()` and `-1` error sentinels), `ILogSink`, and `IStateStore` inside `Platform/<Target>/` (do **not** touch `Core/` or `Strategies/`).
2. Translate Bucket 1 files (`Core/` + `Strategies/`) line-for-line.
3. Run the in-memory mock adapter, state-store, and cache tests (`E2E-23`, `E2E-34`, `E2E-55`, `E2E-56`, `E2E-57`, `E2E-58`, `E2E-104`, `E2E-105`).
4. Run the full E2E scenario suite and all **11 realistic backtests** (9 CSV FX + 2 CME `MES`/AMP) and confirm identical order counts, trailing behavior, and safety invariants before attaching to sim/paper trading.

---

## 8. Structured Logging Events

- **Control, State & Health:** `GATE_SKIP`, `KILL_ON`, `KILL_OFF`, `ERROR_STORM_RESET`, `TOTAL_DD_RESET`, `STATE_RESTORED`, `STATE_WITHDRAWAL_DD_SUSPECT`, `PAUSE_TOGGLE`, `HEALTH_LATENCY_WARN`, `TELEMETRY` (`tdd`, `avg_slip`), `KERNEL_INIT`, `KERNEL_DEINIT`, `KERNEL_WARN`
- **Entry & OMS:** `ENTRY_SIGNAL`, `SIGNAL_SYMBOL_MISMATCH`, `RISK_REJECT`, `PORT_APPROVE` (`open_risk`), `ORDER_SUBMIT` (`exp`, `price`, `slip`), `ORDER_PARTIAL_FILL`, `ORDER_REJECT`, `BRACKET_DEFERRED`, `BRACKET_UNVERIFIED`, `RECON_MISMATCH`, `DEAL_CLOSED` (`price`, `comm`, `fee`)
- **Position Manager:** `PM_EXIT_FORCED`, `PM_FORCED_EXIT_RECON_WARN`, `PM_EXIT_STRATEGY`, `PM_REVERSE`, `PM_TRAIL_MOVE`, `PM_TRAIL_SKIP`, `PM_TTL_CANCEL`, `PM_REARM_BRACKETS`, `PM_EMERGENCY_EXIT`, `NAKED_POSITION_AUDIT`

On MT5, `CLogSinkMT5` writes to the Experts terminal and mirrors to `<MT5 Data Folder>/MQL5/Files/logs/SHATrade_<run_id>.csv` when `INP_KernelLogToFile = true`.
