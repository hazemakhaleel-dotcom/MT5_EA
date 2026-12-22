# SHATrade — Architecture v3 (Simple Plug-and-Play Building Blocks)

**Date:** December 22, 2026

## 1. Overview

SHATrade is a modular MetaTrader 5 Expert Advisor built from simple, plug-and-play building blocks arranged in a strict layered dependency DAG. A thin **Runtime Kernel** coordinates market data, signal blocks, risk sizing, portfolio filtering, execution/OMS, and post-fill position management.

Every runtime cycle strictly enforces **exit-before-entry**: open positions and stale pending orders are always managed (risk reduction) before new entries are evaluated (risk addition).

## 2. Architectural Fixes (v2 to v3)

| Area | v2 Issue | v3 Fix |
| :--- | :--- | :--- |
| **Kill-Switch Semantics** | Required Execution to reject every call under Kill while also requiring PM to flatten through Execution. | Split Execution cleanly: risk-adding/modifying (`Exec_PlaceEntry`, `Exec_AttachOrModify`) reject immediately with `RC_KILL_ACTIVE`; risk-reducing/flattening (`Exec_ClosePosition`, `Exec_CancelOrder`) remain allowed during Kill. |
| **Entry Ownership & Reversals** | Split entry routing across `Portfolio -> Execution` and `Kernel -> PM_EnqueueEntry -> Execution`; PM bypassed Risk/Portfolio on `Reverse`. | Linear entry pipeline: `EntrySignals -> Risk -> Portfolio -> Execution`. `PM_EnqueueEntry` removed. On reversal advice, PM closes and reconciles until flat (NETTING-safe; HEDGING via `INP_PortfolioAllowHedgingSymbol`), then returns `reverse_signal` to Kernel to re-enter normal gates, sizing, and portfolio limits. |
| **Strict Layered DAG** | Broker/platform APIs leaked into `PositionManager`, `MarketPlatform`, and `ExecutionOMS`. | `AdapterMQL5.mqh` is the sole file importing `<Trade/Trade.mqh>` and calling MQL5 broker/account/symbol/tick/rate/session/history APIs. `PositionManager` has zero direct `CTrade` or `PositionSelect` calls. `MarketPlatform` uses atomic `TickInfo` and TTL-cached `SymbolMeta` (with live dynamic Stop/Freeze refresh). |
| **Health Flags** | Single enum value allowed concurrent faults to overwrite one another. | `State` tracks a bitmask (`uint health_mask`) plus derived primary `HealthFlag hf`. |
| **Plug-and-Play Simplicity** | Abstract action queue and tight coupling. | Stable procedural core APIs (`Kernel_*`, `Adapter_*`, `Market_*`, `Signals_*`, `Risk_*`, `Portfolio_*`, `Exec_*`, `PM_*`, `State_*`, `TSB::*`), two minimal strategy interfaces (`IEntrySignalBlock`, `IExitSignalBlock`), unified trailing engine (`PM_ComputeNextSL` + `ENUM_PM_TrailMode`), and deterministic per-symbol PM waterfall. |

## 3. Strict Layering (Dependency DAG)

```mermaid
flowchart TD
    L6["Layer 6: Main (Main.mq5 / Main.mqh)"]
    L5K["Layer 5: Kernel (RuntimeKernel.mqh)"]
    L5L["Layer 5: Logger (Logger.mqh)"]
    L4P["Layer 4: Portfolio (Portfolio.mqh)"]
    L4PM["Layer 4: PositionManager (Exit-First Waterfall)"]
    L3S["Layer 3: Signals (IEntrySignalBlock / IExitSignalBlock)"]
    L3R["Layer 3: Risk (Directional SL/TP, Floor-to-Step Sizing)"]
    L3E["Layer 3: Execution / OMS (Single Source of Truth)"]
    L2ST["Layer 2: State (Health Bitmask, DD%, Pause/Kill)"]
    L2M["Layer 2: MarketPlatform (Cached Meta, Atomic Tick)"]
    L1["Layer 1: Adapter (Sole CTrade & MQL5 API Boundary)"]
    L0["Layer 0: Shared (Pure Math, IDs, Enums, Magic Hash)"]
    BRK["MT5 Terminal / Broker Server"]

    L6 --> L5K
    L6 --> L3S
    L5K --> L4P
    L5K --> L4PM
    L5K --> L3S
    L5K --> L3R
    L5K --> L3E
    L5K --> L2ST
    L5K --> L2M
    L5K --> L5L
    L4P --> L3E
    L4PM --> L3E
    L4PM --> L3S
    L4PM --> L2ST
    L4PM --> L2M
    L3S --> L2M
    L3R --> L1
    L3E --> L2M
    L3E --> L2ST
    L3E --> L1
    L2M --> L1
    L1 --> L0
    L2ST --> L0
    L1 --> BRK
```

> Note: `StateManager.mqh` includes only pure `*.types.mqh` headers from `Execution` and `Signals` (never implementation headers) to keep the include graph acyclic. `Logger.mqh` depends only on `Shared` and `Adapter`.

| Layer | Block | Responsibility |
| :--- | :--- | :--- |
| **Layer 0** | `Shared` | Pure math (`FloorToStep`, `NormalizePrice`, `CalcEMA`, `CalcATR`), IDs, enums, magic hashes, formatting |
| **Layer 1** | `Adapter` | Sole `<Trade/Trade.mqh>` and MQL5 broker/account/symbol/tick/rate/session/history wrapper |
| **Layer 2** | `State` | Bitmask health flags, daily DD% equity baseline & latch, error-storm latch, pause/kill flags |
| **Layer 2** | `MarketPlatform` | TTL-cached `SymbolMeta` (live Stop/Freeze refresh), atomic `TickInfo`, broker + custom session window |
| **Layer 3** | `Signals` | `IEntrySignalBlock` / `IExitSignalBlock` registries + built-in pure-bar plugins |
| **Layer 3** | `Risk` | Directional SL/TP validation, `meta.point` min stop, floor-to-step sizing, margin check |
| **Layer 3** | `Execution (OMS)` | Single source of truth, retry/backoff, Stop/Freeze geometry, two-step brackets, reconcile |
| **Layer 4** | `Portfolio` | Global concurrency cap, per-symbol cap, pending order counting, hedging policy, confidence tie-break |
| **Layer 4** | `PositionManager` | Per-symbol re-entrancy lock & exit-first waterfall (zero direct `CTrade` calls) |
| **Layer 5** | `Kernel` | Dual gate passes, loop orchestration, `OnTradeTransaction` PnL routing, structured `Logger` |
| **Layer 6** | `Main` | Thin MT5 entrypoint (`OnInit`, `OnDeinit`, `OnTick`, `OnTimer`, `OnTradeTransaction`) & default wiring |

## 4. Core Invariants

- **Execution/OMS** is the single source of truth for positions and pending orders.
- **Exit before Entry** on every runtime cycle.
- **Kill switch:** allows flattening (`Exec_ClosePosition`, `Exec_CancelOrder`) and blocks new risk and modifications (`Exec_PlaceEntry`, `Exec_AttachOrModify`).
- **Pause switch:** blocks new entries while Position Manager continues managing open trades.
- **Magic isolation:** manages only trades in `[TSB_MAGIC_BASE, TSB_MAGIC_BASE + TSB_MAGIC_MASK]` when `INP_KernelFilterMagic` is enabled (propagated to PM and `Exec_Reconcile` via `Exec_SetMagicFilter`).
- **Ticket-based mutations:** all broker close/modify/cancel operations target explicit tickets (NETTING and HEDGING safe).
- **Conservative risk sizing:** lots are floored to `lot_step` using `tick_value_loss` so actual risk never exceeds the configured percentage.
- **Trailing guardrails:** tighten-only, respecting `MinMovePts`, `ModifyThrottleSec`, `MaxModPerMin`, spread cap, `StopLevel`, and `FreezeLevel` (strict `1e-6 * point` epsilon).
- **Bracket gap protection:** defers SL/TP when `StopLevel` blocks immediate attach; PM re-arms post-fill and escalates to emergency close after max retries.
- **Safe reversals:** close and reconcile first, then flow back through Kernel entry gates, Risk, Portfolio, and Execution (deduplicated against same-bar entries).
- **Real-time PnL & reconcile:** `OnTradeTransaction` records net deal PnL (`profit + swap + commission + fee`, including entry costs); every cycle reconciles broker state (skipping cache purge if disconnected).
- **Safety latches:** `HF_ErrorStorm` latches until EA restart/manual reset; `HF_DailyDDReached` uses start-of-day equity and latches until the next server day rollover.

## 5. Unified Runtime Cycle (`Kernel_RunCycle`)

```mermaid
flowchart TD
    START(["OnTick / OnTimer"]) --> R["1. Exec_Reconcile (OMS vs Broker)"]
    R --> ACC["2. Refresh Account, Daily DD & Connection"]
    ACC --> MKT["3. Market_Snapshot (Atomic Tick, Live Levels, Latency)"]
    MKT --> GPA{"4. Gate Pass A: Kill Active?"}
    GPA -->|Yes| FLATTEN["PM_ForceExit All Positions & Pending Orders"]
    FLATTEN --> R2["Exec_Reconcile"]
    R2 --> END1(["End Cycle"])
    GPA -->|No| PM["PM_Step (Exit-First Waterfall)"]
    PM --> GPB{"5. Gate Pass B: All Entry Gates Clear?"}
    GPB -->|No| SKIP["Log GATE_SKIP (deduped)"]
    SKIP --> END2(["End Cycle"])
    GPB -->|Yes| SIG["6a. Signals_FindEntries + Merge reverse_signal"]
    SIG --> RISK["6b. Risk_BuildIntents (Direction, Floor, Margin)"]
    RISK --> PORT["6c. Portfolio_SelectIntents (Caps, Hedge, Rank)"]
    PORT --> EXEC["6d. Exec_PlaceEntry (Spread, Kill, Retry, Bracket)"]
    EXEC --> REC["State_RecordExec + Reconcile if Dirty"]
    REC --> END3(["End Cycle"])
```

### Gate Pass B Checks (Entry Blocking)

`Kill`, `Pause`, `HF_Disconnected`, `HF_DataStale` / `!mkt.data_valid`, `!mkt.session_open`, `HF_SpreadTooWide`, `HF_DailyDDReached`, `HF_ErrorStorm`, `HF_ReconcileMismatch`.

## 6. Position Manager Waterfall & Safe Reversal Flow

```mermaid
flowchart TD
    IN(["PM_Step(symbol)"]) --> LOCK["Acquire Per-Symbol Lock"]
    LOCK --> F{"1. Forced Exit? (Kill / SessionEnd / ErrorStorm / DailyDD)"}
    F -->|Yes| FEX["PM_ExecuteForcedExit + Exec_Reconcile"]
    FEX --> REL["Release Lock"]
    F -->|No| TTL["2. PM_CancelStaleOrders (Pending TTL)"]
    TTL --> LOOP["For Each Cached Position"]
    LOOP --> DEF{"3. bracket_deferred?"}
    DEF -->|Yes| REARM["PM_RearmBrackets (RC_SKIPPED verified via OMS)"]
    REARM -->|Exhausted N Fails| EMERG["Emergency Exec_ClosePosition"]
    REARM -->|Attached / Pending| REC1["Exec_Reconcile"]
    EMERG --> REC1
    DEF -->|No| EXIT{"4. Signals_AdviseExit -> exit_now?"}
    EXIT -->|Yes| CLOSE["Exec_ClosePosition + Exec_Reconcile"]
    CLOSE --> REV{"XR_Reverse & Flat/Hedge OK?"}
    REV -->|Yes| HANDOFF["Return reverse_signal to Kernel"]
    REV -->|No| NEXT["Next Position"]
    HANDOFF --> NEXT
    EXIT -->|No| TRAIL["5. PM_ComputeNextSL (BE / Fixed / ATR / Pct)"]
    TRAIL -->|should_modify| MOD["Exec_AttachOrModify + PM_RecordModify + Exec_Reconcile"]
    TRAIL -->|skip| SKIPLOG["Log PM_TRAIL_SKIP (deduped)"]
    MOD --> NEXT
    SKIPLOG --> NEXT
    REC1 --> NEXT
    NEXT --> REL
```

## 7. Kill-Switch Split & Two-Step Bracket Protection

```mermaid
sequenceDiagram
    participant K as Kernel / PM
    participant E as ExecutionOMS
    participant S as StateManager
    participant A as AdapterMQL5 / Broker

    Note over K,A: Kill-Switch Split
    K->>E: Exec_PlaceEntry / Exec_AttachOrModify
    E->>S: State_IsKillActive() == true
    E-->>K: RC_KILL_ACTIVE (blocked immediately)
    K->>E: Exec_ClosePosition / Exec_CancelOrder
    E->>A: Close ticket / Delete order
    A-->>E: RC_OK (flattening always allowed)

    Note over K,A: Two-Step Bracket Deferral
    K->>E: Exec_PlaceEntry (SL/TP inside StopLevel)
    E->>A: Send market order (SL=0, TP=0)
    A-->>E: Filled (verified position_ticket)
    E->>E: Poll & try attach; still blocked
    E->>E: Exec_MarkBracketDeferred(ticket, sl, tp)
    E-->>K: BRK_DEFERRED
    K->>E: Next cycle: PM_RearmBrackets
    E->>A: Attach SL/TP once StopLevel allows
    A-->>E: RC_OK (deferred state cleared)
```

## 8. Plug-and-Play Extension Points

- **Custom Entry Block:** implement `IEntrySignalBlock` (`Name`, `RequiredBars`, `Evaluate`) and register in `SHATrade/Main/Main.mq5` `OnInit()` via `Signals_RegisterEntry(GetPointer(myBlock))`.
- **Custom Exit Block:** implement `IExitSignalBlock` (`Name`, `RequiredBars`, `Evaluate`) and register via `Signals_RegisterExit(GetPointer(myBlock))`.
- **Plugin Lifetime:** `Signals_ClearEntries()` and `Signals_ClearExits()` clear pointer arrays without calling `delete`; plugins should be automatic/global or caller-owned.
- **Built-in Default Blocks:**
  - `CEntryEMACross` — pure `TSB::CalcEMA` / `TSB::CalcATR` crossover on closed bars `rates[1]` and `rates[2]`.
  - `CExitEMACross` — opposite crossover exit (or `XR_Reverse` when `INP_ExitAllowReverse` is enabled).
  - `CExitMaxHoldBars` — wall-clock time-based exit after `INP_ExitMaxHoldBars`.
- **Built-in Trailing Modes (`ENUM_PM_TrailMode`):** `PM_TRAIL_NONE`, `PM_TRAIL_BE_ONLY`, `PM_TRAIL_FIXED`, `PM_TRAIL_ATR`, `PM_TRAIL_PERCENT`.

## 9. Structured Logging Events

- **Control & Health:** `GATE_SKIP`, `KILL_ON`, `KILL_OFF`, `PAUSE_TOGGLE`, `HEALTH_LATENCY_WARN`, `KERNEL_INIT`, `KERNEL_DEINIT`, `KERNEL_WARN`
- **Entry & OMS:** `ENTRY_SIGNAL`, `RISK_REJECT`, `PORT_APPROVE`, `ORDER_SUBMIT`, `ORDER_PARTIAL_FILL`, `ORDER_REJECT`, `BRACKET_DEFERRED`, `BRACKET_UNVERIFIED`, `RECON_MISMATCH`, `DEAL_CLOSED`
- **Position Manager:** `PM_EXIT_FORCED`, `PM_EXIT_STRATEGY`, `PM_REVERSE`, `PM_TRAIL_MOVE`, `PM_TRAIL_SKIP`, `PM_TTL_CANCEL`, `PM_REARM_BRACKETS`, `PM_EMERGENCY_EXIT`

## 10. Validation Scripts (`SHATrade/Scripts/`)

| Script | Coverage |
| :--- | :--- |
| `Test_Adapter_SymbolInfo.mq5` | `SymbolMeta` completeness, `Tick`, `Spread`, `AccountInfo`, `AccountMode`, `SessionOpen`, retcodes, `CopyRates` series order, `TSB::*` helpers |
| `Test_Portfolio_TieBreak.mq5` | Directional SL/TP, floor-to-step rounding, `meta.point` min stop, RR, `ES_Short`, `risk_per_trade <= 0`, order/side mismatch, hedging policy, pending order caps, tie-break |
| `Test_PM_Trailing.mq5` | BE hop, Fixed/ATR/Percent trailing, `PM_TRAIL_NONE`, tighten-only, throttle, rate limit, spread, strict `StopLevel`/`FreezeLevel` boundaries, pending order validator |
| `Test_Reconcile.mq5` | Position/order diffs, deferred bracket preservation & auto-clear, bitmask `HealthFlag`, Kill gate split (block place/modify, allow close/cancel), daily DD latch & rollover |
