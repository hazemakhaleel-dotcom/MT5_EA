# SHATrade — Architecture v4.0 (Two-Bucket Portable Architecture & Plug-and-Play Strategies)

**Date:** December 22, 2026 • **Compiler Verified:** MetaEditor64 build 6416 (`0 errors, 0 warnings`)

## 1. Overview

SHATrade v4.0 splits the entire framework cleanly into **two strictly separated buckets** while keeping MQL5 native for MetaTrader 5 Strategy Tester and VPS compatibility:

- **Bucket 1 — Portable Framework (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 API calls, zero `<Trade/Trade.mqh>`, zero `MqlRates` / `ENUM_TIMEFRAMES` / `ENUM_ORDER_TYPE` / `MqlTradeTransaction` / `FileOpen` / `PrintFormat`, zero `input` declarations. Contains all trading logic, domain DTOs, safety gates, OMS/reconciliation, trailing, and plug-and-play `IStrategy` modules. Migrating to another language/platform requires translating syntax only — **no business-logic rewrite**.
- **Bucket 2 — Platform-Bound Shell (`SHATrade/Platform/MT5/`):** Isolates **every** MT5-specific API, EA input dialog, console/CSV log sink, enum translator, and lifecycle callback (`OnInit`, `OnTick`, `OnTimer`, `OnTradeTransaction`, `OnDeinit`). Moving to **NinjaTrader 8 (C#)**, **cTrader (C#)**, **Python**, or **IBKR** means rewriting **only Bucket 2**.

Every runtime cycle strictly enforces **exit-before-entry**: open positions and stale pending orders are managed (risk reduction) before new entries are evaluated (risk addition).

---

## 2. Two-Bucket Target Architecture

```mermaid
flowchart TB
    subgraph B1["BUCKET 1 — Portable Framework (Translate syntax only, zero platform rewrite)"]
        direction TB
        STRAT["Strategies/ (Plug-and-Play IStrategy)<br/>EMACross · Common/MaxHoldExit · Future Strategies"]
        CORE["Core/ (Strict Layered DAG, L0-L5)<br/>Shared · State · MarketPlatform · Signals Registry<br/>Risk · Execution/OMS · Portfolio · PositionManager · Kernel"]
        PORT["Core/Platform/ (Port Contract)<br/>IPlatformAdapter (28 methods) · ILogSink<br/>Bar · Timeframe · OrderKind · FillPolicy · DealDirection · TradeEvent"]
        STRAT --> CORE
        CORE --> PORT
    end

    subgraph B2["BUCKET 2 — Platform-Bound Shell (Rewrite ONLY this bucket per platform)"]
        direction LR
        MT5["Platform/MT5/ (Implemented)<br/>AdapterMT5.mqh · Inputs.mqh · Main.mqh · Main.mq5"]
        NT8["Future: Platform/NinjaTrader/ (C#)<br/>AdapterNT8.cs · NT8Strategy.cs"]
        PY["Future: Platform/Python or cTrader/<br/>AdapterBroker + Event Loop"]
    end

    PORT -. implemented by .-> MT5
    PORT -. implemented by .-> NT8
    PORT -. implemented by .-> PY
```

### Complete Bucket 1 vs. Bucket 2 Classification Table

| Bucket | Folder / File | Role | Platform Dependencies |
| :--- | :--- | :--- | :--- |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.ids.mqh` | `RC`, `HealthFlag`, `AccountMarginMode`, `RetInfo`, `TSB_MAGIC_SPAN=100` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.types.mqh` | Neutral `Bar`, `Timeframe`, `OrderKind`, `FillPolicy`, `DealDirection`, `TradeEvent`, `SymbolMeta`, `TickInfo`, `MarketSnapshot`, `EntrySignal`, `ExitAdvice`, `PositionInfo`, `OrderInfo` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.math.mqh` | Rounding, flooring, price normalization, bounded `CalcEMA`, single-pass `CalcEMAPair`, bounded `CalcATR` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.util.mqh` | `MagicBase`, `MagicFor`, `IsOwnedMagic`, `TimeframeSeconds`, pure UTC `TimeISO`, `DayKey`, string formatters | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.logger.mqh` | `ILogSink` port + `Logger_SetSink`/`Init`/`Deinit`/`Kernel_Log` (closes old sink on swap) | None (routed through `ILogSink`) |
| **Bucket 1 (Portable)** | `Core/Platform/Platform.types.mqh` | `SendRequest`, `SendResult` (`partial_fill`), `DealInfo` (`DealDirection`) | None |
| **Bucket 1 (Portable)** | `Core/Platform/PlatformContract.mqh` | `IPlatformAdapter` (28 methods) + `Platform_*` facade | None |
| **Bucket 1 (Portable)** | `Core/State/State.types.mqh`, `StateManager.mqh` | Telemetry, health bitmask, daily DD% latch (`equity <= 0` safe, monotonic rollover), strict `HF_ErrorStorm` latch, Pause/Kill | None |
| **Bucket 1 (Portable)** | `Core/MarketPlatform/Market.types.mqh`, `MarketDataPlatform.mqh` | TTL `SymbolMeta` cache, 1-min session cache (caches valid probes only), scoped per-cycle bar & account-mode cache, atomic `MarketSnapshot` | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Signals/Signals.types.mqh` | `IEntrySignalBlock`, `IExitSignalBlock` (with `Reset()`), unified `IStrategy` bundle | None |
| **Bucket 1 (Portable)** | `Core/Signals/EntrySignals.mqh`, `ExitSignals.mqh`, `StrategyRegistry.mqh` | Plug-and-play entry/exit registries + `g_strategies[]`, magic collision warnings, `Signals_RegisterStrategy`, `Signals_BindMagicBaseAll`, `Signals_ResetAll`, `Signals_ClearAll` | None |
| **Bucket 1 (Portable)** | `Core/Risk/Risk.types.mqh`, `RiskManagement.mqh` | Strict side/kind validation, directional SL/TP, `meta.point` min stop, floor sizing, fixed batch margin budget cap | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Execution/Execution.{types,retry,brackets,reconcile}.mqh`, `ExecutionOMS.mqh` | Single source of truth OMS, `TIMEOUT` pre-ticket dedup, Stop/Freeze geometry, pure reconcile diffs, non-blocking `BRK_DEFERRED` & unresolved `BRK_FAILED` binding | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Portfolio/Portfolio.types.mqh`, `Portfolio.mqh` | Global/per-symbol caps, pending order counting (`OrderInfo.side`), hedging gate, zero-copy strength/RR tie-break | None |
| **Bucket 1 (Portable)** | `Core/PositionManager/PM.{types,TradeLifecycle,ExitExecutor}.mqh`, `PositionManager.mqh` | Offline-safe exit-first waterfall, BE/trail guardrails (`pos.tp` StopLevel check), throttled deferred re-arm, shared `PM_ResetForcedBackoff`, `reverse_signals[8]` | None |
| **Bucket 1 (Portable)** | `Core/Kernel/Kernel.types.mqh`, `RuntimeKernel.mqh` | Dual gate passes, shared Kill backoff, per-cycle cache bracket, bar-gating + same-bar retry queue, `Signals_BindMagicBaseAll`/`ResetAll`, `Kernel_OnTradeEvent(TradeEvent)` | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Strategies/EMACross/EMACross.types.mqh`, `EMACrossStrategy.mqh` | Self-contained plug-and-play `CEMACrossStrategy` (`IStrategy`) + `CEntryEMACross`/`CExitEMACross`, shared `CBarDedupCache`, `CalcEMAPair`, `owned_magic`-preserving `Configure` | None |
| **Bucket 1 (Portable)** | `Strategies/Common/MaxHoldExit.mqh` | Standalone trading-bar max-hold exit plugin (`IExitSignalBlock`) | None |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/AdapterMT5.mqh` | **Sole** MT5 API, `<Trade/Trade.mqh>`, `CLogSinkMT5`, `CPlatformAdapterMT5`, `MT5_*` converters, `MT5_BuildFillCandidates`, `MT5_TranslateTradeEvent`, `PlatformMT5_Bind()` | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Inputs.mqh` | Centralized MT5 `input group` UI parameters (`ENUM_TIMEFRAMES`, `ENUM_ORDER_TYPE_FILLING`) | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mqh` | MT5 composition root tying `Inputs`, `AdapterMT5`, `RuntimeKernel`, active `Strategies/` | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mq5` | Thin MT5 EA entrypoint (`OnInit`, `OnDeinit`, `OnTick`, `OnTimer`, `OnTradeTransaction`) | MT5 / MQL5 |

> Enforced automatically on every run of [`tests/run_e2e_backtest.py`](tests/run_e2e_backtest.py): any MT5 API, series/indicator/UI/chart/network call, struct, enum, I/O call, `input` declaration, or `Platform/MT5` reference inside `Core/` or `Strategies/` fails the build immediately.

---

## 3. Strict Layering (Dependency DAG)

Every `#include` strictly targets a lower layer (or files inside the same block). `Strategies/` may include **only** `Core/Shared`, `Core/MarketPlatform`, and `Core/Signals` (never `Execution`, `Kernel`, or `Platform/`).

```mermaid
flowchart TD
    M["Bucket 2: Platform/MT5 (Main.mq5 / Main.mqh / Inputs.mqh / AdapterMT5.mqh)"]
    ST["Bucket 1: Strategies/ (EMACross, Common/MaxHoldExit)"]
    L5["Core L5: Kernel (RuntimeKernel.mqh)"]
    L4P["Core L4: Portfolio (Portfolio.mqh)"]
    L4PM["Core L4: PositionManager (Exit-First Waterfall)"]
    L3S["Core L3: Signals (Registry + IStrategy)"]
    L3R["Core L3: Risk (Validation, Floor Sizing, Margin)"]
    L3E["Core L3: Execution / OMS (Single Source of Truth)"]
    L2ST["Core L2: State (Health Bitmask, DD%, ErrorStorm, Kill)"]
    L2M["Core L2: MarketPlatform (Meta/Session/Cycle Cache, Bar Helpers)"]
    L1["Core L1: Platform (IPlatformAdapter Port + Facade)"]
    L0["Core L0: Shared (ids, types, math, util, ILogSink)"]
    BRK["MT5 Terminal / Broker Server"]

    M --> L5
    M --> ST
    M --> L1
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

## 4. Architectural Evolution (v2 → v3.1 → v3.2 → v4.0 → v4.1)

| Version | Key Improvements |
| :--- | :--- |
| **v3.1** | Strict downward DAG; centralized `Inputs.mqh`; collapsed DTOs; `TSB_MAGIC_SPAN = 100`; split connectivity vs AutoTrading; strict `HF_ErrorStorm` latch; separate `g_oms_deferred[]` registry; snapshot-fail safety; cumulative margin checks; 1-min session cache & per-bar ATR cache. |
| **v3.2** | MetaEditor64 build 6416 verified (`0 errors, 0 warnings`); fixed `#define` magic constants and 1-arg `AccountInfoDouble`; added `Test_E2E_Integration.mq5`, 22-scenario stress suite, and M1/M15/H1/H4/D1 real historical backtests; fixed `PM_RearmBrackets` reference-aliasing bug. |
| **v4.0** | **2-Bucket Portable Split:** moved Core to `Core/`, plug-and-play strategies to `Strategies/`, MT5 shell to `Platform/MT5/`. Introduced `IPlatformAdapter` (29 methods), `ILogSink`, `IStrategy`, neutral DTOs/enums, pure UTC `TSB::TimeISO`, `SendResult.partial_fill`, Bucket 1 portability gate, and E2E-23/24/25 proofs. |
| **v4.1** | **Hardening, Optimization & Simplification Pass:** trimmed `IPlatformAdapter` to 28 methods (removed unused `GetSpread`); short-circuited `PM_Step`/Kill flatten on `HF_Disconnected`/`HF_TradeDisabled`; checked `pos.tp` `StopLevel` during trailing; registered unverified `BRK_FAILED` entries (`Exec_MarkUnverifiedBracket`); enforced fixed batch margin budget in `Risk_BuildIntents`; handled `equity <= 0` DD/Kill & monotonic day rollover; fixed `SendOrder` market + `ClosePosition` `INVALID_FILL` fallback & `EXCHANGE`-only `RETURN`; added `TIMEOUT` pre-ticket dedup, same-bar retry queue, `g_strategies[]` retention + collision warning + `Signals_BindMagicBaseAll`, `reverse_signals[8]`, per-cycle bar/account-mode cache, bounded `CalcEMA`/`CalcATR` + `CalcEMAPair`, `CBarDedupCache`, pre-allocated arrays, shared `PM_ResetForcedBackoff`, MT5 31-char truncation isolated in Bucket 2; hardened Bucket 1 gate, fixed shim (`as_series`, oldest-first `CopyRates`, `PeriodSeconds`), and expanded suite to 33 E2E scenarios. |

---

## 5. Core Invariants

- **Platform port enforcement:** `Kernel_Init` returns `false` if no `IPlatformAdapter` is bound via `Platform_SetAdapter`. Core never references MT5 APIs or `AdapterMT5`.
- **Execution/OMS** is the single source of truth for scoped positions and pending orders (`symbol_filter`, `[magic_base, magic_base + TSB_MAGIC_SPAN)`).
- **Exit before Entry** on every runtime cycle (quote-dependent actions skipped cleanly on invalid snapshots).
- **Offline / disabled safety:** `HF_Disconnected` and `HF_TradeDisabled` short-circuit broker-mutating `PM_Step` and Kill-flatten actions so offline states never trip `HF_ErrorStorm` and liquidate trades on reconnect.
- **Kill switch:** allows flattening (`Exec_ClosePosition`, `Exec_CancelOrder`) with shared `PM_ResetForcedBackoff` / `PM_ExecuteForcedWithBackoff`; blocks new risk and modifications (`Exec_PlaceEntry`, `Exec_AttachOrModify`) with `RC_KILL_ACTIVE`.
- **Pause switch:** blocks new entries while Position Manager continues managing/trailing open positions.
- **Ticket-based mutations & retry dedup:** all close/modify/cancel operations target explicit tickets (NETTING and HEDGING safe); `TIMEOUT`/`CONNECTION` entry retries check broker positions/orders before resending.
- **Conservative risk sizing:** lots floored to `lot_step` using `tick_value_loss`; `margin_free <= 0` rejected; pending orders project margin via `EntrySide`; multi-signal batches share a fixed `max_margin_usage_pct` budget.
- **Trailing guardrails:** tighten-only, initial BE hop exempted from `min_move_pts`, respecting `ModifyThrottleSec`, `MaxModPerMin`, clock-jitter guard, spread cap, `StopLevel` (both new SL and existing `pos.tp`), and `FreezeLevel` (existing SL/TP).
- **Bracket gap protection:** wrong-sided SL/TP rejected immediately; `StopLevel`-blocked SL/TP exits poll loop non-blockingly into `g_oms_deferred[]`; unverified `BRK_FAILED` fills record `ticket == 0` entries bound on the next `Exec_Reconcile`. `PM_RearmBrackets` snapshots fields before OMS mutation, returns `RC_SKIPPED` while waiting (without overwriting broker SL/TP), and triggers emergency exit if deferred SL is breached or retries exhaust.
- **Safe reversals & retries:** non-reversal exits suppress same-bar re-entry and clear retries; reversals support up to 8 concurrent signals (`reverse_signals[8]`), skip unrelated entry scans when bar-blocked, check `enable_entry`/`min_strength`, and rebuild SL/TP on fresh quotes. Retryable same-bar entry signals are queued in `g_kernel_retry_signals[]` so `once_per_bar = true` never drops transient retries.
- **Real-time PnL & reconcile:** `Kernel_OnTradeEvent` records net deal PnL (`profit + swap + commission + fee`, including entry costs); EA closes stamp the position's magic and manual closes (`magic = 0`) resolve ownership via `DEAL_ENTRY_IN` / `DEAL_ENTRY_INOUT` deal history. `entries_sent` increments on `RC_OK` only.
- **Safety latches:** `HF_ErrorStorm` latches until restart or `Kernel_ResetErrorStorm()`; `HF_DailyDDReached` latches intraday (including `equity <= 0.0` against positive baseline) until monotonic server day rollover (`day_key > current_day_key`).
- **Strategy ownership & reset:** `Signals_RegisterStrategy` retains `IStrategy*` in `g_strategies[]`, warns on magic-hash collisions, binds magics, and registers entry + exit blocks; `Kernel_Init` calls `Signals_BindMagicBaseAll` and `Signals_ResetAll` (resetting owned blocks once via `IStrategy::Reset()`).

---

## 6. Unified Runtime Cycle (`Kernel_RunCycle`)

```mermaid
flowchart TD
    START(["Platform Event (OnTick / OnTimer / OnBarUpdate)"]) --> CC["Market_BeginCycleCache"]
    CC --> R["1. Exec_Reconcile (Scoped OMS vs Broker)"]
    R --> ACC["2. Refresh Account, Daily DD, Connected, TradeAllowed"]
    ACC --> MKT["3. Market_Snapshot (Meta/Session/Mode Cache, Live Levels, Latency)"]
    MKT --> TEL["State_MaybeLogTelemetry"]
    TEL --> GPA{"4. Gate Pass A: Kill Active?"}
    GPA -->|Yes| EXP{"Online & Has Exposure?"}
    EXP -->|Yes| FLATTEN["PM_ExecuteForcedWithBackoff (Shared 2s->30s)"]
    EXP -->|No| END1(["Market_EndCycleCache & Return"])
    FLATTEN --> END1
    GPA -->|No| PM["PM_Step (Skip if Offline/Disabled; Forced -> TTL -> Re-arm/Exit/Trail)"]
    PM --> GPB{"5. Gate Pass B: All Entry Gates Clear?"}
    GPB -->|No| SKIP["Log GATE_SKIP (deduped)"]
    SKIP --> END2(["Market_EndCycleCache & Return"])
    GPB -->|Yes| BG{"Bar-Blocked & No Reversal/Retry?"}
    BG -->|Yes| END2
    BG -->|No| SIG["6a. Signals_FindEntries + Merge reverse_signals[8] + Same-Bar Retries"]
    SIG --> RISK["6b. Risk_BuildIntents (Strict Side/Kind, Floor, Fixed Batch Margin)"]
    RISK --> PORT["6c. Portfolio_SelectIntents (Caps, Hedge Gate, Zero-Copy Rank)"]
    PORT --> EXEC["6d. Exec_PlaceEntry (Spread, Kill, Retry Dedup, Non-Blocking Bracket)"]
    EXEC --> REC["State_RecordExec + BRK_FAILED Error + Reconcile if Dirty"]
    REC --> END3(["Market_EndCycleCache & Return"])
```

### Gate Pass B Checks (Entry Blocking)

`Kill`, `Pause`, `HF_Disconnected`, `HF_TradeDisabled`, `HF_DataStale` / `!snap_ok || !mkt.data_valid`, `!mkt.session_open`, `HF_SpreadTooWide`, `HF_DailyDDReached`, `HF_ErrorStorm`, `HF_ReconcileMismatch`.

---

## 7. Cross-Platform Migration Guide (MT5 → NinjaTrader 8 / cTrader / Python / IBKR)

When migrating SHATrade v4.0+ to another trading platform, **copy Bucket 1 (`Core/` + `Strategies/`) and rewrite only Bucket 2 (`Platform/<Target>/`)**. Carefully address every behavioral difference below:

### 7.1 Ten Critical Migration Points to Consider

| # | Area | MT5 Behavior (Current) | What to Change on NinjaTrader 8 / cTrader / Python |
| :- | :--- | :--- | :--- |
| **1** | **Static globals → Instance classes** | MQL5 isolates each EA chart in its own process, so `static g_*` module state is safe. | **NinjaTrader 8 runs all charts/strategies in one `.NET` AppDomain** (and Python/cTrader run multi-strategy event loops). Wrap each Core module's `static` fields into an instance class (`StateManager`, `MarketDataPlatform`, `ExecutionOMS`, `PositionManager`, `RuntimeKernel`) owned per strategy instance. |
| **2** | **Synchronous `SleepMs` & fill polling** | `Execution.retry.mqh` and the 2-step bracket poll loop in `ExecutionOMS.mqh` may call `Platform_SleepMs(ms)`. | **Never block `OnBarUpdate` or `OnMarketData` in NinjaTrader** (it freezes the UI/data thread and deadlocks `OnExecutionUpdate`). Make `SleepMs` a no-op and convert retries/deferred brackets into non-blocking timer/event state machines (matching how `PM_RearmBrackets` and Kill backoff already work). |
| **3** | **Numeric `magic` & 31-char comment → String tags** | MT5 identifies ownership via `ulong magic` (`[base, base + 100)`) and truncates comments to 31 chars inside `AdapterMT5.mqh`. | NinjaTrader has **no magic numbers** — it uses string `signalName` / `order.Name`. Either maintain a small `tag ↔ ulong` lookup dictionary inside `AdapterNT8`, or generalize `magic` in Core DTOs to `string owner_tag` during the C#/Python port. |
| **4** | **Numeric `ulong ticket` → String/GUID IDs** | MT5 assigns integer tickets to orders, deals, and positions. | NinjaTrader (`Order.OrderId`, `Execution.ExecutionId`), IBKR, and crypto exchanges use string/GUID IDs (or instrument+account keys for netted positions). Map string IDs to monotonic `ulong` handles inside the adapter, or switch Core DTO IDs to `string`. |
| **5** | **Attached SL/TP vs. OCO Child Orders** | MT5 attaches SL/TP onto a position (`PositionModify`) with broker `StopLevel`/`FreezeLevel` and 2-step deferral. | **NinjaTrader 8 uses OCO-linked stop/limit child orders** (`SubmitOrderUnmanaged` + `ChangeOrder` or managed `SetStopLoss`/`SetProfitTarget`). Keep `PositionManager` unchanged; have `ModifyPosition(id, sl, tp)` call `ChangeOrder` on the linked stop/target child orders and return `stop_level_pts = 0`, `freeze_level_pts = 0` in `GetSymbolMeta`. |
| **6** | **Futures `point` vs. `tick_size` scaling** | On FX pairs `point == tick_size` (e.g., `0.00001`), while `*_pts` inputs count `point`s. | On futures (e.g., ES: `TickSize = 0.25`, `PointValue = 50`, `1 point = 4 ticks`), confusing points and ticks causes **4× sizing/stop errors**. Always set `meta.point = Instrument.MasterInstrument.TickSize` inside `AdapterNT8` (or convert all `*_pts` configs to ticks) so `RiskManagement` and `PositionManager` math stay exact. |
| **7** | **Netting vs. Hedging & Margin** | MT5 exposes `AM_Netting`, `AM_Hedging`, `AM_Exchange` and `OrderCalcMargin`. | NinjaTrader futures/equities and most crypto spot accounts are **netting (`AM_Netting`)**, so `allow_hedging_symbol` is automatically disabled by Core. Provide a conservative initial-margin-per-contract estimate in `CheckMargin` if the broker API lacks pre-trade margin queries. |
| **8** | **Series Bar Order & Timestamps** | Core expects **series order (`bars[0]` = newest, `bars[n-1]` = oldest)** and UTC epoch seconds. | NinjaTrader `Bars` indexes `[0]` as current bar (also newest-first), whereas pandas/DataFrames/REST APIs are typically oldest-first — **reverse inside `CopyBars`**. Convert exchange/broker local timestamps to UTC epoch seconds in `GetServerTime` and `CopyBars` so `TSB::TimeISO` and `TSB::DayKey` stay consistent. |
| **9** | **Language & Runtime Boundary** | MT5 Strategy Tester / MQL5 VPS require native MQL5. | **Option A (Native Speed & Strategy Tester):** Port Bucket 1 1:1 to C# (`SHATrade.Net`) for NinjaTrader 8 / cTrader. **Option B (Single Codebase Everywhere):** Port Bucket 1 to Python and connect MT5 (official `MetaTrader5` package or thin MQL5 push bridge), NinjaTrader (thin C# TCP/ZeroMQ bridge), and IBKR/cTrader/Crypto via pure Python adapters (backtesting moves out of MT5 Strategy Tester into Python). |
| **10** | **Partial Fills & Reconciliation Race** | `SendResult.partial_fill` reports partial execution; `Exec_ClosePosition` re-queries open positions to retry residual close volume. | On async/event-driven brokers, update the adapter's snapshot from `OnExecutionUpdate` / WebSocket fills before answering `GetOpenPositions` and emit `TE_DealAdded` / `TE_OrderChanged` / `TE_PositionChanged` so `Kernel_OnTradeEvent` keeps PnL and `g_oms_dirty` accurate. |

### 7.2 1:1 `IPlatformAdapter` Method Mapping (28 Methods)

| `IPlatformAdapter` Method | MT5 (`AdapterMT5.mqh`) | NinjaTrader 8 (C# Adapter) | Python / Broker REST + WS |
| :--- | :--- | :--- | :--- |
| `GetSymbolMeta` | `SymbolInfoDouble/Integer` | `Instrument.MasterInstrument` (`TickSize`, `PointValue`, `MinOrderQty`) | Exchange instruments endpoint |
| `RefreshDynamicLevels` | `SYMBOL_TRADE_STOPS_LEVEL` / `FREEZE_LEVEL` | No-op (`0`, `0`) | Exchange min-tick / filter cache |
| `GetTick` | `SymbolInfoTick` + `TERMINAL_PING_LAST` | `OnMarketData` latest bid/ask + clock latency | Best bid/ask WS stream |
| `CopyBars` / `CopyBarsAtLeast` | `CopyRates` → `Bar[]` (newest first) | `BarsArray` loop → `Bar[]` (newest first) | Historical candles REST (reversed) |
| `GetBarTime` / `GetBarsSince` | `iTime` / `iBarShift` / `Bars` | `Bars.GetTime(barsAgo)` / `GetBar(time)` | Cached bar timestamp index |
| `IsSessionOpen` | `SymbolInfoSessionTrade` (2-day check) | `SessionIterator.IsInSession(...)` | Trading-hours calendar / `true` (24/7 crypto) |
| `GetAccountInfo` | `AccountInfoDouble` (1-arg + err check) | `Account.Get(AccountItem.CashValue / NetLiquidation / BuyingPower)` | Account balances endpoint |
| `GetAccountMode` | `ACCOUNT_MARGIN_MODE` | `AM_Netting` (typical futures) | `AM_Netting` or `AM_Hedging` (broker-dependent) |
| `IsConnected` | `TERMINAL_CONNECTED` | `Connection.Connections` status | WS heartbeat / connected flag |
| `IsTradeAllowed` | `TERMINAL/MQL/ACCOUNT_TRADE_ALLOWED` | Strategy enabled + account live | API key trade permission + kill flag |
| `CheckMargin` | `OrderCalcMargin` | Initial margin × qty table | Pre-trade margin API or leverage formula |
| `GetServerTime` | `TimeTradeServer` / `TimeCurrent` | `Core.Globals.Now` (UTC) | Exchange server time / `time.time()` |
| `SendOrder` | `CTrade` (`Buy`/`Sell`/`*Limit`/`*Stop`) + `INVALID_FILL` fallback | `SubmitOrderUnmanaged` + OCO stop/target children | `POST /orders` + client order ID |
| `ModifyPosition` | `CTrade::PositionModify` | `ChangeOrder` on linked stop/target OCO orders | Modify child SL/TP orders |
| `ClosePosition` | `CTrade::PositionClose` + `INVALID_FILL` fallback | Market order opposite side / `CloseStrategy` | Reduce-only market close order |
| `CancelOrder` | `OrderSelect` + `CTrade::OrderDelete` | `CancelOrder` | `DELETE /orders/{id}` |
| `GetOpenPositions` | `PositionsTotal` / `PositionGet*` | `Account.Positions` (filtered by instrument/owner) | `GET /positions` |
| `GetOpenOrders` | `OrdersTotal` / `OrderGet*` | `Account.Orders` (working states) | `GET /orders?status=open` |
| `GetPositionOpenMagic` / `GetDealInfo` | `HistorySelectByPosition` (`IN`/`INOUT`) / `HistoryDealSelect` | `Account.Executions` (matched by `OrderId`/`Name`) | `GET /trades` / fills history |
| `ILogSink` (`Open`/`Write`/`Close`) | `PrintFormat` + `FileOpen`/`FileWrite` | `Print()` + `System.IO.StreamWriter` | Python `logging` + `csv.writer` |
| `TradeEvent` translation | `MT5_TranslateTradeEvent` (`OnTradeTransaction`) | `OnExecutionUpdate` / `OnOrderUpdate` / `OnPositionUpdate` | WS execution/order stream handler |

### 7.3 Migration Verification Checklist

1. Implement `IPlatformAdapter` + `ILogSink` for the target platform inside `Platform/<Target>/` (do **not** touch `Core/` or `Strategies/`).
2. Translate Bucket 1 files (`Core/` + `Strategies/`) line-for-line (or run them in-process via your chosen engine language).
3. Run the **in-memory mock adapter test** (equivalent of `E2E-23` using `CMockPlatformAdapter` + `CMockLogSink`) to prove full lifecycle parity with zero live broker calls.
4. Run all **33 E2E scenarios** (`E2E-1` through `E2E-33`) and the **9 CSV real-history backtests** (`tests/data/*.csv`) and confirm identical order counts, trailing behavior, and safety invariants before attaching to sim/paper trading.

---

## 8. Structured Logging Events

- **Control & Health:** `GATE_SKIP`, `KILL_ON`, `KILL_OFF`, `ERROR_STORM_RESET`, `PAUSE_TOGGLE`, `HEALTH_LATENCY_WARN`, `TELEMETRY`, `KERNEL_INIT`, `KERNEL_DEINIT`, `KERNEL_WARN`
- **Entry & OMS:** `ENTRY_SIGNAL`, `RISK_REJECT`, `PORT_APPROVE`, `ORDER_SUBMIT`, `ORDER_PARTIAL_FILL`, `ORDER_REJECT`, `BRACKET_DEFERRED`, `BRACKET_UNVERIFIED`, `RECON_MISMATCH`, `DEAL_CLOSED`
- **Position Manager:** `PM_EXIT_FORCED`, `PM_EXIT_STRATEGY`, `PM_REVERSE`, `PM_TRAIL_MOVE`, `PM_TRAIL_SKIP`, `PM_TTL_CANCEL`, `PM_REARM_BRACKETS`, `PM_EMERGENCY_EXIT`

On MT5, `CLogSinkMT5` writes to the Experts terminal and mirrors to `<MT5 Data Folder>/MQL5/Files/logs/SHATrade_<run_id>.csv` when `INP_KernelLogToFile = true`.
