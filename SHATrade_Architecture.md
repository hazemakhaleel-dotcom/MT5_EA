# SHATrade — Architecture v4.3 (Two-Bucket Portable, Simplified, Multi-Asset & AMP-Optional)

**Date:** December 23, 2026 • **Compiler Verified:** MetaEditor64 build 6416 (7/7 `.mq5` targets, `0 errors, 0 warnings`)

## 1. Overview

SHATrade v4.3 keeps the strict **two-bucket modular split** while simplifying redundant abstractions (`IPlatformAdapter` trimmed to 26 methods + reusable `CPlatformAdapterDecorator`, consolidated `SignalRegistry.mqh`, removed dead types/functions and `Execution.retry.mqh`), hardening critical live-trading edge cases (NETTING ticket mutation, HEDGING multi-pos `BRK_FAILED` isolation, AMP duplicate/flipped/Kill TP safety, persisted Kill preservation, TZ-aligned Daily DD, async `PLACED` fill polling, closed-session Kill suppression), and adding realistic 4-tick OHLC + MTM + CME `MES`/AMP backtesting:

- **Bucket 1 — Portable Framework (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 API calls, zero `<Trade/Trade.mqh>`, zero `MqlRates` / `ENUM_TIMEFRAMES` / `ENUM_ORDER_TYPE` / `MqlTradeTransaction` / `File*` / `Folder*` / `PrintFormat`, zero `input` declarations, and zero AMP broker references. Contains all trading logic, domain DTOs, safety gates, OMS/reconciliation, trailing, and plug-and-play `IStrategy` modules. Migrating to another language/platform requires translating syntax only — **no business-logic rewrite**.
- **Bucket 2 — Platform-Bound Shell (`SHATrade/Platform/MT5/`):** Isolates **every** MT5-specific API, EA input dialog, console/CSV log sink, atomic file persistence store (`CStateStoreMT5`), enum translator, lifecycle callback (`OnInit`, `OnTick`, `OnTimer`, `OnTradeTransaction`, `OnDeinit`), and the optional toggleable **AMP Futures** decorator/preset (`Brokers/AMPFuturesBlock.mqh`). Moving to **NinjaTrader 8 (C#)**, **cTrader (C#)**, **Python**, or **IBKR** means rewriting **only Bucket 2**.

Every runtime cycle strictly enforces **exit-before-entry**: open positions and stale pending orders are managed (risk reduction) before new entries are evaluated (risk addition).

---

## 2. Two-Bucket Target Architecture

```mermaid
flowchart TB
    subgraph B1["BUCKET 1 — Portable Framework (Translate syntax only, zero platform/broker rewrite)"]
        direction TB
        STRAT["Strategies/ (Plug-and-Play IStrategy)<br/>EMACross · Common/MaxHoldExit · Future Strategies"]
        CORE["Core/ (Strict Layered DAG, L0-L5)<br/>Shared (incl. IStateStore) · State · MarketPlatform · SignalRegistry<br/>Risk · Execution/OMS · Portfolio · PositionManager · Kernel"]
        PORT["Core/Platform/ (Port Contract)<br/>IPlatformAdapter (26 methods) · CPlatformAdapterDecorator · ILogSink · IStateStore<br/>Bar · Timeframe · OrderKind · FillPolicy · DealDirection · TradeEvent"]
        STRAT --> CORE
        CORE --> PORT
    end

    subgraph B2["BUCKET 2 — Platform-Bound Shell (Rewrite ONLY this bucket per platform)"]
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
| **Bucket 1 (Portable)** | `Core/Shared/TSB.ids.mqh` | `RC`, `HealthFlag` (incl. `HF_TotalDDReached`, `HF_ContractExpiring`), `AssetClass`, `DistanceUnitMode`, `TriggerPriceMode`, `AccountMarginMode`, `RetInfo`, `TSB_MAGIC_SPAN=100` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.types.mqh` | Neutral `Bar`, `Timeframe`, `OrderKind`, `FillPolicy`, `DealDirection`, `TradeEvent`, `SymbolMeta` (`expiration_time`), `TickInfo` (`last`), `MarketSnapshot` (schedule/expiry/`last`/`spread_units`), `EntrySignal`, `ExitAdvice` (`XR_ContractExpiry`), `PositionInfo`, `OrderInfo` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.math.mqh` | Rounding, flooring, price normalization, `DistanceUnit(meta, mode)`, bounded `CalcEMA`, single-pass `CalcEMAPair`, bounded `CalcATR` | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.util.mqh` | `MagicBase`, `MagicFor`, `IsOwnedMagic`, `PositionKey`, `TimeframeSeconds`, pure UTC `TimeISO`, `DayKey`, `DayOfWeek`, `SanitizeKey`, string formatters | None |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.logger.mqh` | `ILogSink` port + `Logger_SetSink`/`Init`/`Deinit`/`Kernel_Log` (closes old sink on swap) | None (routed through `ILogSink`) |
| **Bucket 1 (Portable)** | `Core/Shared/TSB.persistence.mqh` | `IStateStore` port (`Save`, `Load`, `Remove`) + `StateStore_*` facade + `StateStore_MakeKey` | None (routed through `IStateStore`) |
| **Bucket 1 (Portable)** | `Core/Platform/Platform.types.mqh` | `SendRequest`, `SendResult` (`partial_fill`, `bracket_deferred`), `DealInfo` (`DealDirection`) | None |
| **Bucket 1 (Portable)** | `Core/Platform/PlatformContract.mqh` | `IPlatformAdapter` (26 methods, `int CopyBars`), `CPlatformAdapterDecorator` base class, + `Platform_*` facade (incl. `Platform_CopyBarsAtLeast` & `Platform_GetTimeframeSeconds` helpers) | None |
| **Bucket 1 (Portable)** | `Core/State/State.types.mqh`, `StateManager.mqh` | Telemetry (`peak_equity`, `total_dd_pct`, `cum_slippage_units`, `slippage_fills`), health bitmask, TZ-aligned `State_DayKey` (`day_rollover_offset_min`), daily DD% + persistent peak-equity total DD% latch, strict `HF_ErrorStorm` latch, Pause/Kill, `State_RestorePersisted`, `State_ResetTotalDD`, `State_RecordSlippage` | None |
| **Bucket 1 (Portable)** | `Core/MarketPlatform/Market.types.mqh`, `MarketDataPlatform.mqh` | TTL `SymbolMeta` cache, 1-min session cache, cycle bar/mode cache, `Market_HMToMin`, `HH:MM` overnight sessions, entry cutoff (with wrap guard), daily break, TZ offset, Friday-only flatten, expiry guard (`Market_EvalSchedule`, `Market_EvalExpiry`), atomic `MarketSnapshot` | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Signals/Signals.types.mqh`, `SignalRegistry.mqh` | Unified `IEntrySignalBlock`, `IExitSignalBlock`, `IStrategy` + single consolidated entry/exit/strategy registry (`Signals_Register*`, `Signals_BindMagicBaseAll`, `Signals_ResetAll`, `Signals_ClearAll`, `Signals_FindEntries`, `Signals_AdviseExit`) | None |
| **Bucket 1 (Portable)** | `Core/Risk/Risk.types.mqh`, `RiskManagement.mqh` | Strict side/kind validation, directional SL/TP, `DistanceUnit` min stop, RT-cost R:R & `risk_per_lot`, shared `Risk_CalcStopRiskAmount`, integer volume / `max_volume_cap`, floor sizing, fixed batch margin budget, `Risk_BuildIntents` retry-signal output overload | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Execution/Execution.{types,brackets,reconcile}.mqh`, `ExecutionOMS.mqh` | Single source of truth OMS, inline `Exec_RetryDelay`, `spread_units` & `Exec_DeviationToBrokerPoints`, entry slippage telemetry + async `PLACED` fill poll, `TIMEOUT` pre-ticket dedup, `PositionKey`-safe `Exec_ClosePosition` across NETTING ticket mutation, Stop/Freeze geometry, pure reconcile diffs, deferred export/restore, naked-only `BRK_FAILED` binding | None (via `Platform_*`) |
| **Bucket 1 (Portable)** | `Core/Portfolio/Portfolio.types.mqh`, `Portfolio.mqh` | Global/per-symbol caps, total open risk % cap (enforcing `UNBOUNDED_OPEN_RISK` on open positions AND pending orders), pending order counting (`OrderInfo.side`), hedging gate, single-strategy netting guard (`Portfolio_HasDifferentMagicOnSymbol`), zero-copy strength/RR tie-break | None |
| **Bucket 1 (Portable)** | `Core/PositionManager/PM.{types,TradeLifecycle,ExitExecutor}.mqh`, `PositionManager.mqh` | Offline & closed-session-safe exit-first waterfall (`XR_SessionEnd`, `XR_ContractExpiry`), `TriggerPriceMode` (`TPM_BidAsk`/`TPM_LastOrBidAsk`), `DistanceUnit` trailing (`pos.tp` StopLevel check), `PM_ExportTracks`/`PM_RestoreTracks`, TP-dropped-in-profit-safe `PM_RearmBrackets`, strategy-exit pass-through during deferred re-arm, shared forced backoff, `reverse_signals[8]` | None |
| **Bucket 1 (Portable)** | `Core/Kernel/Kernel.types.mqh`, `RuntimeKernel.mqh` | `Kernel_ApplyAssetClassProfile` (syncs `day_rollover_offset_min`), `Kernel_SaveState`/`Kernel_LoadState` (loaded before `start_paused`/`start_kill` overrides)/`Kernel_ResetTotalDD`, dual gate passes, open-risk summation, closed-session-aware Kill backoff, per-cycle cache bracket, bar-gating + risk/exec retry queue, 16-deal ring dedup in `Kernel_OnTradeEvent(TradeEvent)` | None (via `Platform_*`, `IStateStore`) |
| **Bucket 1 (Portable)** | `Strategies/EMACross/EMACross.types.mqh`, `EMACrossStrategy.mqh` | Self-contained plug-and-play `CEMACrossStrategy` (`IStrategy`) + `CEntryEMACross`/`CExitEMACross`, shared `EMACross_EvalCross`, `CBarDedupCache`, `CalcEMAPair`, `owned_magic`-preserving `Configure` | None |
| **Bucket 1 (Portable)** | `Strategies/Common/MaxHoldExit.mqh` | Standalone trading-bar max-hold exit plugin (`IExitSignalBlock`) | None |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/AdapterMT5.mqh` | **Sole** MT5 API, `<Trade/Trade.mqh>`, `CLogSinkMT5`, atomic `CStateStoreMT5`, `CPlatformAdapterMT5` (26 methods; prefers `real_volume` over `tick_volume`; sets `bracket_deferred` on async `PLACED`; restricts `ORDER_FILLING_RETURN` fallback to pending/`EXCHANGE`), `MT5_*` converters, `MT5_BuildFillCandidates`, `MT5_TranslateTradeEvent`, `PlatformMT5_Bind()` | MT5 / MQL5 |
| **Bucket 2 (Optional Broker)** | `Platform/MT5/Brokers/AMPFuturesBlock.mqh` | Standalone toggleable AMP Futures block (`INP_AMPEnable`, default `false`): extends `CPlatformAdapterDecorator` (overrides only 7 methods), intraday margin cutoff preset (`15:30`/`15:45`/`16:00–17:00`), margin safety mult & floor, resting opposite Limit TP with duplicate dedup, flipped-side cancel-only, Kill/session guards, scoped orphan pruning, `AMP_IsSyncCorrectionDeal` | Pure decorator over `CPlatformAdapterDecorator` + `KernelConfig` |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Inputs.mqh` | Centralized MT5 `input group` UI parameters (`INP_PMMinMovePoints` as `double`; all comments `<= 63` chars) | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mqh` | MT5 composition root tying `Inputs`, `AdapterMT5`, `RuntimeKernel`, optional `AMPFuturesBlock`, and active `Strategies/` | MT5 / MQL5 |
| **Bucket 2 (MT5-Bound)** | `Platform/MT5/Main.mq5` | Thin MT5 EA entrypoint (`v4.30`; auto-disables `persist_state` under `MQL_TESTER`; conditional AMP preset/binding; delegates asset profile to `Kernel_Init`) | MT5 / MQL5 |

> Enforced automatically on every run of [`tests/run_e2e_backtest.py`](tests/run_e2e_backtest.py): any MT5 API, series/indicator/symbol/history/book/UI/chart/network/timer call, struct, enum, `File*`/`Folder*` I/O call, `input` declaration, `Platform/MT5`, or `AMP_*` reference inside `Core/` or `Strategies/` fails the build immediately.

---

## 3. Strict Layering (Dependency DAG)

Every `#include` strictly targets a lower layer (or files inside the same block). `Strategies/` may include **only** `Core/Shared`, `Core/MarketPlatform`, and `Core/Signals` (never `Execution`, `Kernel`, or `Platform/`).

```mermaid
flowchart TD
    M["Bucket 2: Platform/MT5 (Main.mq5 / Main.mqh / Inputs.mqh / AdapterMT5.mqh)"]
    AMP["Bucket 2: Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional)"]
    ST["Bucket 1: Strategies/ (EMACross, Common/MaxHoldExit)"]
    L5["Core L5: Kernel (RuntimeKernel.mqh)"]
    L4P["Core L4: Portfolio (Portfolio.mqh)"]
    L4PM["Core L4: PositionManager (Exit-First Waterfall)"]
    L3S["Core L3: Signals (SignalRegistry.mqh + IStrategy)"]
    L3R["Core L3: Risk (Validation, Floor Sizing, Margin)"]
    L3E["Core L3: Execution / OMS (Single Source of Truth)"]
    L2ST["Core L2: State (Health Bitmask, Daily/Total DD%, Slippage, Kill)"]
    L2M["Core L2: MarketPlatform (Meta/Session/Break/Expiry/Cycle Cache)"]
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

## 4. Architectural Evolution (v3.1 → v4.3)

| Version | Key Improvements |
| :--- | :--- |
| **v3.1** | Strict downward DAG; centralized `Inputs.mqh`; collapsed DTOs; `TSB_MAGIC_SPAN = 100`; split connectivity vs AutoTrading; strict `HF_ErrorStorm` latch; separate `g_oms_deferred[]` registry; snapshot-fail safety; cumulative margin checks; 1-min session cache & per-bar ATR cache. |
| **v3.2** | MetaEditor64 build 6416 verified (`0 errors, 0 warnings`); fixed `#define` magic constants and 1-arg `AccountInfoDouble`; added `Test_E2E_Integration.mq5`, 22-scenario stress suite, and M1/M15/H1/H4/D1 real historical backtests; fixed `PM_RearmBrackets` reference-aliasing bug. |
| **v4.0** | **2-Bucket Portable Split:** moved Core to `Core/`, plug-and-play strategies to `Strategies/`, MT5 shell to `Platform/MT5/`. Introduced `IPlatformAdapter` (29 methods), `ILogSink`, `IStrategy`, neutral DTOs/enums, pure UTC `TSB::TimeISO`, `SendResult.partial_fill`, Bucket 1 portability gate, and E2E-23/24/25 proofs. |
| **v4.1** | **Hardening, Optimization & Simplification Pass:** trimmed `IPlatformAdapter` to 28 methods; offline PM/Kill short-circuit; `pos.tp` StopLevel check; `BRK_FAILED` unresolved binding; fixed batch margin budget; `equity <= 0` DD/Kill & monotonic rollover; `INVALID_FILL` fallback; `TIMEOUT` pre-ticket dedup; same-bar retry queue; `g_strategies[]` retention & collision warning; `reverse_signals[8]`; per-cycle cache; bounded `CalcEMA`/`CalcATR` + `CalcEMAPair`; `CBarDedupCache`; 33 E2E scenarios + GitHub Actions CI. |
| **v4.2** | **Universal Live Safety, Multi-Asset Futures Support & Optional AMP Block:** added `IStateStore` (`TSB.persistence.mqh` + atomic `CStateStoreMT5`), persistent peak-equity `HF_TotalDDReached` + `Kernel_ResetTotalDD`, Portfolio total open-risk % cap (`BE = 0`), realized entry slippage telemetry, `HH:MM` Globex sessions / separate entry cutoff / daily maintenance break / TZ offset / Friday-only flatten; configurable `AssetClass`, `DistanceUnitMode`, `TriggerPriceMode` + `tick.last`, contract expiry block/flatten, integer contract sizing, `max_volume_cap`, `round_turn_cost_per_lot` R:R/risk, single-strategy netting guard; standalone toggleable `Platform/MT5/Brokers/AMPFuturesBlock.mqh`; expanded suite to 45 E2E scenarios + 9 MTF backtests. |
| **v4.3** | **Simplification, Deep Adversarial Fixes & Realistic E2E/Backtest Hardening:** trimmed `IPlatformAdapter` to 26 methods (`int CopyBars`) + added `CPlatformAdapterDecorator` (removing ~160 LOC of AMP pass-through stubs); merged `EntrySignals`/`ExitSignals`/`StrategyRegistry` into `SignalRegistry.mqh`; removed `Execution.retry.mqh` and dead `Portfolio`/`State`/`PM`/`Kernel` symbols; fixed 4 P0s (`Exec_ClosePosition` NETTING ticket mutation, HEDGING multi-pos `BRK_FAILED` stealing, AMP duplicate/flipped/Kill TP safety, `Kernel_Init` load-before-input latch preservation), 6 P1s (TP-only profit defer without false emergency close, multi-strategy partial retry without double-entry, async `PLACED` fill verification, cutoff wrap guard + TZ-aligned Daily DD, closed-session Kill/`HF_ErrorStorm` suppression, pending-order `UNBOUNDED_OPEN_RISK`), and 8 P2s (`EXCHANGE`-only `RETURN`, `real_volume` preference, recovered net-add slippage skip, `=` preservation in persisted text, 16-deal ring dedup, `INP_PMMinMovePoints` as `double`, strategy-exit pass-through during deferred re-arm); upgraded simulator & backtests to 4-tick OHLC + true netting + MTM + stop slippage + Limit TP fills + real-disk I/O; added `Test_v42_Safety_MultiAsset_AMP.mq5`, **55 E2E scenarios**, and **11 backtests** (9 FX + 2 CME `MES`/AMP). |

---

## 5. Core Invariants

- **Platform port enforcement:** `Kernel_Init` returns `false` if no `IPlatformAdapter` is bound via `Platform_SetAdapter`. Core never references MT5 APIs, `AdapterMT5`, or `AMPFuturesBlock`.
- **Execution/OMS** is the single source of truth for scoped positions and pending orders (`symbol_filter`, `[magic_base, magic_base + TSB_MAGIC_SPAN)`). `Exec_ClosePosition` matches residuals by `PositionKey` so NETTING partial-close ticket mutations retry cleanly to flat.
- **Exit before Entry** on every runtime cycle (quote-dependent actions skipped cleanly on invalid snapshots; strategy exits still evaluate when a deferred bracket is waiting on `StopLevel`).
- **Atomic restart persistence:** `Kernel_SaveState()` writes only on payload change via `IStateStore` (`state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`). Disabled automatically under `MQL_TESTER`. `Kernel_Init` loads persisted state **before** applying `start_paused`/`start_kill` input overrides so real safety latches (`TOTAL_DD_REACHED`, `ERROR_STORM`) survive restarts. Next-day rollover (aligned to `day_rollover_offset_min`) clears `HF_DailyDDReached` while preserving `peak_equity`, `HF_TotalDDReached`, `HF_ErrorStorm`, `kill_active`, `paused`, `PMPositionTrack[]`, and `DeferredBracket[]`.
- **StopLevel vs. DistanceUnit:** user-facing spread, deviation, min-stop, BE buffer, and trail distances use `TSB::DistanceUnit(meta, mode)` (`DU_Auto` resolves to `tick_size` when `tick_size > point * 1.0001`, e.g. CME `ES`/`MES`). Broker-level `StopLevel`/`FreezeLevel` stay strictly in `meta.point`, and `Exec_DeviationToBrokerPoints` converts slippage deviation back to broker points.
- **AMP resting Limit TP safety:** `CPlatformAdapterAMP` inherits `CPlatformAdapterDecorator` and routes every inner call through `m_inner` (never `Platform_*`). If placing the resting opposite Limit TP fails after a market entry already filled, `SendOrder` returns `RC_OK` with `msg="OK_AMP_TP_DEFERRED"` so OMS never retries and double-enters. `GetOpenPositions` deduplicates multiple `"AMP_TP|"` orders per position, cancels flipped-side TPs without re-placing, skips re-placing when Kill is active or the session is closed, and prunes orphans strictly inside the queried `symbol_filter` and magic scope.
- **Offline, closed-session & Kill safety:** `HF_Disconnected`, `HF_TradeDisabled`, and explicitly closed broker sessions suppress broker-mutating Kill/`HF_ErrorStorm` close/cancel spam. Kill blocks new risk/modifications (`RC_KILL_ACTIVE`) while allowing flattening; Pause blocks new entries while PM keeps managing open positions.
- **Conservative risk sizing & open-risk cap:** lots floored to `lot_step` (or `MathMax(step, 1.0)` when `require_integer_volume`), capped by `max_volume_cap`, with `round_turn_cost_per_lot` folded into both risk and net R:R. Portfolio total open-risk % sums loss-side SL risk across open positions and pending orders (`BE` or profitable stop = `0.0`; any stop-less open position or pending order blocks new entries with `UNBOUNDED_OPEN_RISK`).
- **Bracket gap, reversal & retry safety:** wrong-sided SL/TP rejected immediately; `StopLevel`-blocked SL/TP defers non-blockingly into `g_oms_deferred[]`; unresolved `BRK_FAILED` entries bind only to newly opened naked positions; TP-dropped-in-profit deferrals clear cleanly without false `PM_EMERGENCY_EXIT`; `TIMEOUT`/`CONNECTION` retries verify broker state before resending; non-reversal exits suppress same-bar re-entry; reversals support up to 8 signals; same-bar retry queue preserves transient risk & exec retries without double-entering already-submitted peer strategies.
- **Real-time PnL & slippage telemetry:** `Kernel_OnTradeEvent` deduplicates via a 16-entry ring buffer, records net deal PnL (`profit + swap + commission + fee`), and logs `price`/`comm`/`fee` on `DEAL_CLOSED`; `Exec_PlaceEntry` verifies async `PLACED` fills, skips bogus slippage on recovered net-adds, logs realized market slippage, and accumulates `slippage_fills` / `cum_slippage_units`.

---

## 6. Unified Runtime Cycle (`Kernel_RunCycle`)

```mermaid
flowchart TD
    START(["Platform Event (OnTick / OnTimer / OnBarUpdate)"]) --> CC["Market_BeginCycleCache"]
    CC --> R["1. Exec_Reconcile (Scoped OMS vs Broker)"]
    R --> ACC["2. Refresh Account, TZ-Aligned Daily/Total DD, Connected, TradeAllowed"]
    ACC --> MKT["3. Market_Snapshot (Meta/Session/Break/Expiry/Mode Cache, Last, Spread Units)"]
    MKT --> TEL["State_MaybeLogTelemetry (incl. tdd & avg_slip)"]
    TEL --> GPA{"4. Gate Pass A: Kill Active?"}
    GPA -->|Yes| EXP{"Online, Session Open & Has Exposure?"}
    EXP -->|Yes| FLATTEN["PM_ExecuteForcedWithBackoff (Shared 2s->30s)"]
    EXP -->|No| END1(["Market_EndCycleCache + Kernel_SaveState & Return"])
    FLATTEN --> END1
    GPA -->|No| PM["PM_Step (Forced: Kill/SessionEnd/ContractExpiry/ErrorStorm -> TTL -> Re-arm + Strategy Exit -> Trail)"]
    PM --> GPB{"5. Gate Pass B: All Entry Gates Clear?"}
    GPB -->|No| SKIP["Log GATE_SKIP (deduped)"]
    SKIP --> END2(["Market_EndCycleCache + Kernel_SaveState & Return"])
    GPB -->|Yes| BG{"Bar-Blocked & No Reversal/Retry?"}
    BG -->|Yes| END2
    BG -->|No| SIG["6a. Signals_FindEntries (Latch Bar) + Merge reverse_signals[8] + Retry Queue"]
    SIG --> RISK["6b. Risk_BuildIntents (DistanceUnit, Integer Vol, RT-Cost R:R, Fixed Batch Margin, Retry Queue)"]
    RISK --> PORT["6c. Portfolio_SelectIntents (Caps, Open Risk % + Pending SL Check, Single-Strat Netting, Rank)"]
    PORT --> EXEC["6d. Exec_PlaceEntry (Spread Units, Async Fill Poll, Slippage Telemetry, Retry Dedup, Bracket)"]
    EXEC --> REC["State_RecordExec + BRK_FAILED Error + Reconcile if Dirty"]
    REC --> END3(["Market_EndCycleCache + Kernel_SaveState & Return"])
```

### Gate Pass B Checks (Entry Blocking)

`KILL_ACTIVE`, `PAUSED`, `DISCONNECTED`, `TRADE_DISABLED`, `DATA_STALE` / `!snap_ok || !mkt.data_valid`, `SESSION_CLOSED`, `ENTRY_CUTOFF`, `CONTRACT_EXPIRING`, `SPREAD_TOO_WIDE`, `DAILY_DD_REACHED`, `TOTAL_DD_REACHED`, `ERROR_STORM`, `RECON_MISMATCH`.

---

## 7. Cross-Platform Migration Guide (MT5 → NinjaTrader 8 / cTrader / Python / IBKR)

When migrating SHATrade v4.3+ to another trading platform, **copy Bucket 1 (`Core/` + `Strategies/`) and rewrite only Bucket 2 (`Platform/<Target>/`)**.

### 7.1 Key Migration Points to Consider

| # | Area | MT5 Behavior (Current) | What to Change on NinjaTrader 8 / cTrader / Python |
| :- | :--- | :--- | :--- |
| **1** | **Static globals → Instance classes** | MQL5 isolates each EA chart in its own process, so `static g_*` module state is safe. | Wrap each Core module's `static` fields into an instance class owned per strategy instance in shared `.NET` / Python runtimes. |
| **2** | **Synchronous `SleepMs` & fill polling** | `ExecutionOMS.mqh` (`Exec_RetryDelay` and the 2-step fill/bracket poll loop) may call `Platform_SleepMs(ms)`. | Make `SleepMs` a no-op and convert retries/deferred brackets into non-blocking timer/event state machines. |
| **3** | **Numeric `magic` & 31-char comment → String tags** | MT5 uses `ulong magic` and truncates comments to 31 chars in `AdapterMT5.mqh`. | Map `string owner_tag ↔ ulong` inside the adapter, or generalize `magic` to `string`. |
| **4** | **Numeric `ulong ticket` → String/GUID IDs** | MT5 assigns integer tickets. | Map broker string/GUID IDs to monotonic `ulong` handles inside the adapter, or switch DTO IDs to `string`. |
| **5** | **Attached SL/TP vs. OCO Child Orders** | MT5 attaches SL/TP onto a position (`PositionModify`); `CPlatformAdapterAMP` (extending `CPlatformAdapterDecorator`) demonstrates the resting-Limit-TP pattern. | Use OCO child stop/target orders inside the target adapter; return `stop_level_pts = 0`, `freeze_level_pts = 0`. |
| **6** | **Futures `point` vs. `tick_size` & `tick.last`** | v4.3 supports `DU_Auto` / `DU_Ticks`, `AC_Futures`, `require_integer_volume`, `round_turn_cost_per_lot`, `SYMBOL_EXPIRATION_TIME`, `real_volume`, and `tick.last` + `TPM_LastOrBidAsk` natively. | Populate `meta.tick_size`, `meta.expiration_time`, `bar.volume` (`real_volume`), and `tick.last` accurately in the target adapter (timestamps converted to UTC). |
| **7** | **State persistence (`IStateStore`)** | `CStateStoreMT5` writes atomically to `MQL5/Files/state/<key>.dat`. | Implement `IStateStore` with atomic temp-file rename (`os.replace` in Python, `File.Replace` in C#) or SQLite/Redis. |
| **8** | **Broker-specific quirks (AMP pattern)** | AMP margin cutoff, safety mult/floor, resting Limit TP, and CQG sync deals live exclusively in `Brokers/AMPFuturesBlock.mqh` via `CPlatformAdapterDecorator`. | Add sibling broker decorators under `Platform/<Target>/Brokers/` without modifying `Core/` or `Strategies/`. |
| **9** | **Series bar order & timestamps** | Core expects `bars[0]` = newest and UTC epoch seconds. | Reverse oldest-first REST/DataFrame bars inside `int CopyBars(...)` and convert timestamps to UTC. |
| **10** | **Partial fills & reconciliation race** | `SendResult.partial_fill` and `SendResult.bracket_deferred` report partial/async fills; `Exec_ClosePosition` tracks `PositionKey` across ticket mutations. | Update adapter snapshot from execution callbacks before answering `GetOpenPositions` and emit `TradeEvent`. |

### 7.2 Migration Verification Checklist

1. Implement `IPlatformAdapter` (26 methods), `ILogSink`, and `IStateStore` inside `Platform/<Target>/` (do **not** touch `Core/` or `Strategies/`).
2. Translate Bucket 1 files (`Core/` + `Strategies/`) line-for-line.
3. Run the in-memory mock adapter & state-store tests (`E2E-23`, `E2E-34`, `E2E-55`).
4. Run all **55 E2E scenarios** (`E2E-1` through `E2E-55`) and all **11 realistic backtests** (9 CSV FX + 2 CME `MES`/AMP) and confirm identical order counts, trailing behavior, and safety invariants before attaching to sim/paper trading.

---

## 8. Structured Logging Events

- **Control, State & Health:** `GATE_SKIP`, `KILL_ON`, `KILL_OFF`, `ERROR_STORM_RESET`, `TOTAL_DD_RESET`, `STATE_RESTORED`, `PAUSE_TOGGLE`, `HEALTH_LATENCY_WARN`, `TELEMETRY` (`tdd`, `avg_slip`), `KERNEL_INIT`, `KERNEL_DEINIT`, `KERNEL_WARN`
- **Entry & OMS:** `ENTRY_SIGNAL`, `RISK_REJECT`, `PORT_APPROVE` (`open_risk`), `ORDER_SUBMIT` (`exp`, `price`, `slip`), `ORDER_PARTIAL_FILL`, `ORDER_REJECT`, `BRACKET_DEFERRED`, `BRACKET_UNVERIFIED`, `RECON_MISMATCH`, `DEAL_CLOSED` (`price`, `comm`, `fee`), `AMP_TP_RESYNC_FAIL`
- **Position Manager:** `PM_EXIT_FORCED`, `PM_EXIT_STRATEGY`, `PM_REVERSE`, `PM_TRAIL_MOVE`, `PM_TRAIL_SKIP`, `PM_TTL_CANCEL`, `PM_REARM_BRACKETS`, `PM_EMERGENCY_EXIT`

On MT5, `CLogSinkMT5` writes to the Experts terminal and mirrors to `<MT5 Data Folder>/MQL5/Files/logs/SHATrade_<run_id>.csv` when `INP_KernelLogToFile = true`.
