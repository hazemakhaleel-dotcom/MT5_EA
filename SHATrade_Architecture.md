# SHATrade — Architecture v3.2 (Strict DAG, Simple Plug-and-Play Blocks)

**Date:** December 22, 2026 • **Compiler Verified:** MetaEditor64 build 6416 (`0 errors, 0 warnings`)

## 1. Overview

SHATrade is a modular MetaTrader 5 Expert Advisor built from simple, input-free, plug-and-play building blocks arranged in a **strict layered dependency DAG**. A thin **Runtime Kernel** coordinates reconciliation, market snapshots, bar-gated entry scanning, risk sizing, portfolio filtering, execution/OMS, and post-fill position management.

Every runtime cycle strictly enforces **exit-before-entry**: open positions and stale pending orders are always managed (risk reduction) before new entries are evaluated (risk addition).

## 2. Architectural Evolution (v2 → v3 → v3.1)

| Area | v3 Issue | v3.1 Fix |
| :--- | :--- | :--- |
| **Strict Layered DAG** | `Logger` lived in Layer 5 (forcing L3/L4 upward includes and pulling `<Trade/Trade.mqh>` into pure tests); `StateManager` included L3 `*.types.mqh`; `PositionManager` included `Portfolio.inputs.mqh` and `State.inputs.mqh`. | Moved logger to `Shared/TSB.logger.mqh` (zero `Adapter` dependency, writes to `logs/`). Moved universal DTOs to `Shared/TSB.types.mqh`. `StateManager` accepts primitives (`RetInfo`, `int mismatches, bool healed`, `double pnl`) and depends **only** on Layer 0 `Shared`. Zero upward or cross-block peer includes anywhere in `TradingBlocks/`. |
| **Centralized Inputs** | Nine `*.inputs.mqh` files coupled library headers to read-only global `input`s and polluted test scripts with EA input dialogs. | All EA inputs consolidated in `SHATrade/Main/Inputs.mqh` (starting with `Kernel & Runtime`). Library blocks accept plain `*Config` structs. |
| **Collapsed DTOs** | `BrokerPosition` → `PositionSnapshot` → `PositionContext`, `BrokerOrder` → `OrderSnapshot`, `EntrySignal` → `OrderCandidate` copied identical fields. | Collapsed to single `PositionInfo`, `OrderInfo`, and `EntrySignal` DTOs in `Shared/TSB.types.mqh`. Every DTO has `void Reset()` (no temporary struct constructor rvalues). |
| **Magic Isolation** | `TSB_MAGIC_MASK = 0x00FFFFFF` claimed 16.7M magics, colliding across multi-chart EAs (`900000` vs `901000`). | Tight `TSB_MAGIC_SPAN = 100` (`[base, base + 100)`); `Adapter_PositionCloseByTicket` stamps position magic on closing deals; `OnTradeTransaction` checks opening deal magic via `DEAL_POSITION_ID` when `DEAL_MAGIC == 0`. |
| **Connectivity vs AutoTrading** | `Adapter_IsConnected` conflated network status with trade permissions, breaking reconcile and spamming logs when AutoTrading was toggled off. | Split `Adapter_IsTerminalConnected()` (gates reconcile) from `Adapter_IsTradeAllowed()` (sets `HF_TradeDisabled`). |
| **ErrorStorm & Kill Latches** | `State_RecordSuccess()` silently cleared `HF_ErrorStorm`; no `Kernel_ClearKill()` or `Kernel_ResetErrorStorm()`. | `HF_ErrorStorm` latches strictly until restart or `Kernel_ResetErrorStorm()`. `Kernel_ClearKill()` logs `KILL_OFF` and resets Kill backoff. |
| **Brackets & Reversals** | Wrong-sided SL/TP opened unprotected market positions; `StopLevel` waits burned retries & tripped `ErrorStorm`; `Exec_MarkBracketDeferred` inserted zeroed skeletons; `INP_ExitAllowReverse=false` still reversed same-bar; reversal SL/TP used stale pre-close prices. | `Exec_CheckBracketGeometry` rejects `BRK_CHK_INVALID` (`dist <= 0`), defers `BRK_CHK_DEFER`; deferred brackets live in a separate `g_oms_deferred[]` registry with NETTING-safe clearing and throttled re-arming (`RC_SKIPPED` while waiting); non-reversal exits suppress same-bar entry; reversals compute fresh SL/TP from ATR distances. |
| **Runtime Cadence & Scope** | Full pipeline ran on every tick + 500ms timer (double-counting `ticks_processed`, recomputing EMA/ATR/sessions). | `OnTimer` does not increment `ticks_processed`; 1-min broker session cache; per-bar ATR cache; closed-bar EMA non-cross/non-exit cache; `entry_on_new_bar_only` gating; `Exec_SetScope(sym, magic_base, filter_magic)` scopes single-chart instances cleanly. |
| **Snapshot Failure & Margin** | Failed `Market_Snapshot` invoked `PM_Step` with `session_open=false` (false liquidation risk); `margin_free <= 0` bypassed margin checks; multi-intent cycles double-spent margin. | `PM_Step` skipped on `!snap_ok || !mkt.data_valid`; `INP_PMFlattenOnSessionEnd` requires `mkt.broker_session_open && !mkt.session_open`; `margin_free <= 0` rejects; pending orders project margin via `BUY`/`SELL`; `Risk_BuildIntents` deducts cumulative margin. |
| **Simplicity** | Fake single-threaded `PM_AcquireLock`/`PM_ReleaseLock`, unused fields, dead compatibility overloads. | Removed fake lock, dead flags (`HF_TradeContextBusy`, `HF_SlippageExcessive`), dead wrappers, and unused params. |

## 3. Strict Layering (Dependency DAG)

Every `#include` inside `SHATrade/Include/TradingBlocks/` strictly targets a lower layer (or files inside the same block), enforced automatically by static analysis.

```mermaid
flowchart TD
    L6["Layer 6: Main (Main.mq5 / Main.mqh / Inputs.mqh)"]
    L5["Layer 5: Kernel (RuntimeKernel.mqh)"]
    L4P["Layer 4: Portfolio (Portfolio.mqh)"]
    L4PM["Layer 4: PositionManager (Exit-First Waterfall)"]
    L3S["Layer 3: Signals (IEntrySignalBlock / IExitSignalBlock)"]
    L3R["Layer 3: Risk (Validation, Floor Sizing, Margin)"]
    L3E["Layer 3: Execution / OMS (Single Source of Truth)"]
    L2ST["Layer 2: State (Health Bitmask, DD%, ErrorStorm, Kill)"]
    L2M["Layer 2: MarketPlatform (Meta/Session Cache, Bar Helpers)"]
    L1["Layer 1: Adapter (Sole CTrade & MQL5 API Boundary)"]
    L0["Layer 0: Shared (ids, math, util, logger, types)"]
    BRK["MT5 Terminal / Broker Server"]

    L6 --> L5
    L6 -.-> L4PM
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
    L1 --> BRK
```

| Layer | Block | Responsibility |
| :--- | :--- | :--- |
| **Layer 0** | `Shared` | Pure math, IDs, `HealthFlag` bitmask, `TSB_MAGIC_SPAN=100`, `TSB.logger.mqh` (`logs/*.csv`), collapsed DTOs (`TSB.types.mqh`) |
| **Layer 1** | `Adapter` | Sole `<Trade/Trade.mqh>` and MQL5 API wrapper (split connectivity/trade-allowed, magic-stamped closes, `OrderSelect` cancel guard) |
| **Layer 2** | `State` | Bitmask health flags, daily DD% equity baseline & latch, strict `HF_ErrorStorm` latch, periodic `TELEMETRY`, pause/kill |
| **Layer 2** | `MarketPlatform` | TTL-cached `SymbolMeta` (clock-skew safe + dynamic Stop/Freeze refresh), 1-min session cache, atomic `TickInfo`, `BarTime`/`BarsSince` |
| **Layer 3** | `Signals` | `IEntrySignalBlock` / `IExitSignalBlock` registries, config-driven built-ins with `owned_magic` binding and bar caching |
| **Layer 3** | `Risk` | Strict `(order_type, side)` check, directional SL/TP, `meta.point` min stop, floor-to-step sizing, cumulative margin check |
| **Layer 3** | `Execution (OMS)` | Scoped single source of truth, `Exec_CheckBracketGeometry`, separate `g_oms_deferred[]`, HEDGING pre-ticket match, retry, reconcile |
| **Layer 4** | `Portfolio` | Global & per-symbol caps, pending order counting (`BUY_STOP_LIMIT` aware), NETTING-safe hedging policy, `strength` + `rr` tie-break |
| **Layer 4** | `PositionManager` | Exit-first waterfall, per-bar ATR cache, per-ticket trail-skip dedup, BE `min_move_pts` exemption, throttled re-arm |
| **Layer 5** | `Kernel` | Dual gate passes, Kill retry backoff, bar-gating, `OnTradeTransaction` PnL routing, `Kernel_ClearKill` / `Kernel_ResetErrorStorm` |
| **Layer 6** | `Main` | Centralized `Inputs.mqh`, thin `Main.mqh` / `Main.mq5` wiring & plugin registration |

## 4. Core Invariants

- **Execution/OMS** is the single source of truth for scoped positions and pending orders (`symbol_filter`, `[magic_base, magic_base + TSB_MAGIC_SPAN)`).
- **Exit before Entry** on every runtime cycle (skipped cleanly on invalid snapshots).
- **Kill switch:** allows flattening (`Exec_ClosePosition`, `Exec_CancelOrder`) with retry backoff and blocks new risk and modifications (`Exec_PlaceEntry`, `Exec_AttachOrModify`).
- **Pause switch:** blocks new entries while Position Manager continues managing open trades.
- **Ticket-based mutations:** all broker close/modify/cancel operations target explicit tickets (NETTING and HEDGING safe).
- **Conservative risk sizing:** lots floored to `lot_step` using `tick_value_loss`; `margin_free <= 0` rejected; pending orders project margin via `BUY`/`SELL`; cumulative margin deducted across intents.
- **Trailing guardrails:** tighten-only, initial BE hop exempted from `min_move_pts`, respecting `ModifyThrottleSec`, `MaxModPerMin`, spread cap, `StopLevel` (new SL), and `FreezeLevel` (existing SL/TP).
- **Bracket gap protection:** wrong-sided SL/TP rejected immediately; `StopLevel`-blocked SL/TP deferred in `g_oms_deferred[]`; PM re-arms throttled without tripping `HF_ErrorStorm`, and immediately closes if deferred SL is breached.
- **Safe reversals:** non-reversal exits suppress same-bar re-entry; reversals close and reconcile first, rebuild SL/TP from ATR distances on fresh quotes, and re-enter Kernel gates, Risk, Portfolio, and Execution.
- **Real-time PnL & reconcile:** `OnTradeTransaction` records net deal PnL (`profit + swap + commission + fee`, including entry costs); EA closes stamp the position's magic and manual closes (`magic = 0`) resolve ownership via `DEAL_POSITION_ID`.
- **Safety latches:** `HF_ErrorStorm` stays latched until restart or `Kernel_ResetErrorStorm()`; `HF_DailyDDReached` stays latched intraday until server day rollover.

## 5. Unified Runtime Cycle (`Kernel_RunCycle`)

```mermaid
flowchart TD
    START(["OnTick / OnTimer"]) --> R["1. Exec_Reconcile (Scoped OMS vs Broker)"]
    R --> ACC["2. Refresh Account, Daily DD, Connected, TradeAllowed"]
    ACC --> MKT["3. Market_Snapshot (Meta/Session Cache, Live Levels, Latency)"]
    MKT --> TEL["State_MaybeLogTelemetry"]
    TEL --> GPA{"4. Gate Pass A: Kill Active?"}
    GPA -->|Yes| EXP{"Has Open Exposure & Backoff Elapsed?"}
    EXP -->|Yes| FLATTEN["PM_ForceExit + Exec_Reconcile + Backoff"]
    EXP -->|No| END1(["End Cycle"])
    FLATTEN --> END1
    GPA -->|No| SNAP{"snap_ok && mkt.data_valid?"}
    SNAP -->|Yes| PM["PM_Step (Exit-First Waterfall)"]
    SNAP -->|No| GPB
    PM --> GPB{"5. Gate Pass B: All Entry Gates Clear?"}
    GPB -->|No| SKIP["Log GATE_SKIP (deduped)"]
    SKIP --> END2(["End Cycle"])
    GPB -->|Yes| BG{"Same-Bar Exit / Bar-Gated?"}
    BG -->|Yes| END2
    BG -->|No| SIG["6a. Signals_FindEntries + Merge reverse_signal"]
    SIG --> RISK["6b. Risk_BuildIntents (Strict Side, Floor, Cumulative Margin)"]
    RISK --> PORT["6c. Portfolio_SelectIntents (Caps, AM_Hedging Gate, Rank)"]
    PORT --> EXEC["6d. Exec_PlaceEntry (Spread, Kill, Wrong-Side, Retry, Bracket)"]
    EXEC --> REC["State_RecordExec + Reconcile if Dirty"]
    REC --> END3(["End Cycle"])
```

### Gate Pass B Checks (Entry Blocking)

`Kill`, `Pause`, `HF_Disconnected`, `HF_TradeDisabled`, `HF_DataStale` / `!snap_ok || !mkt.data_valid`, `!mkt.session_open`, `HF_SpreadTooWide`, `HF_DailyDDReached`, `HF_ErrorStorm`, `HF_ReconcileMismatch`.

## 6. Position Manager Waterfall & Safe Reversal Flow

```mermaid
flowchart TD
    IN(["PM_Step(sym, tf, mkt, server_now, cfg)"]) --> F{"1. Forced Exit? (Kill / Custom SessionEnd / ErrorStorm)"}
    F -->|Yes & Has Exposure| FEX["PM_ExecuteForcedExit + Exec_Reconcile"]
    FEX --> RET(["Return"])
    F -->|No| TTL["2. PM_CancelStaleOrders (server_now TTL)"]
    TTL --> LOOP["For Each Cached Position"]
    LOOP --> DEF{"3. bracket_deferred?"}
    DEF -->|Yes| REARM["PM_RearmBrackets (Throttled / SL-Breach / RC_SKIPPED Wait)"]
    REARM -->|Emergency / OK| REC1["Exec_Reconcile"]
    REARM -->|Pending / Throttled| NEXT["Next Position"]
    REC1 --> NEXT
    DEF -->|No| EXIT{"4. Signals_AdviseExit -> exit_now?"}
    EXIT -->|Yes| CLOSE["Exec_ClosePosition + Exec_Reconcile"]
    CLOSE --> REV{"XR_Reverse & Flat/Hedge OK?"}
    REV -->|Yes| HANDOFF["Return reverse_signal (ATR-dist SL/TP on fresh quote)"]
    REV -->|No| NEXT
    HANDOFF --> NEXT
    EXIT -->|No| TRAIL["5. PM_ComputeNextSL (const track, BE min_move exempt)"]
    TRAIL -->|should_modify| MOD["Exec_AttachOrModify + PM_RecordModify + Exec_Reconcile"]
    TRAIL -->|skip| SKIPLOG["Log PM_TRAIL_SKIP (per-ticket dedup)"]
    MOD --> NEXT
    SKIPLOG --> NEXT
    NEXT --> RET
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
    E->>A: Close ticket (magic stamped) / OrderSelect + Delete
    A-->>E: RC_OK / RC_SKIPPED (flattening always allowed)

    Note over K,A: Two-Step Bracket Deferral (Separate Registry)
    K->>E: Exec_PlaceEntry (BRK_CHK_DEFER)
    E->>A: Snapshot pre_tickets, send market order (SL=0, TP=0)
    A-->>E: Filled (HEDGING-safe ticket match)
    E->>E: Exec_MarkBracketDeferred (g_oms_deferred[], no skeleton row)
    E-->>K: BRK_DEFERRED
    K->>E: PM_RearmBrackets (throttled; StopLevel wait returns RC_SKIPPED)
    E->>A: Attach SL/TP once StopLevel allows
    A-->>E: RC_OK (deferred entry cleared)
```

## 8. Structured Logging Events

- **Control & Health:** `GATE_SKIP`, `KILL_ON`, `KILL_OFF`, `ERROR_STORM_RESET`, `PAUSE_TOGGLE`, `HEALTH_LATENCY_WARN`, `TELEMETRY`, `KERNEL_INIT`, `KERNEL_DEINIT`, `KERNEL_WARN`
- **Entry & OMS:** `ENTRY_SIGNAL`, `RISK_REJECT`, `PORT_APPROVE`, `ORDER_SUBMIT`, `ORDER_PARTIAL_FILL`, `ORDER_REJECT`, `BRACKET_DEFERRED`, `BRACKET_UNVERIFIED`, `RECON_MISMATCH`, `DEAL_CLOSED`
- **Position Manager:** `PM_EXIT_FORCED`, `PM_EXIT_STRATEGY`, `PM_REVERSE`, `PM_TRAIL_MOVE`, `PM_TRAIL_SKIP`, `PM_TTL_CANCEL`, `PM_REARM_BRACKETS`, `PM_EMERGENCY_EXIT`

Logs mirror to `<MT5 Data Folder>/MQL5/Files/logs/SHATrade_<run_id>.csv` when `INP_KernelLogToFile = true`.
