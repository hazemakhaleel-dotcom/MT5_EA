# SHATrade — Folder Structure (v3.2)

```text
SHATrade/
├─ Main/
│  ├─ Inputs.mqh                      # Centralized EA inputs (keeps library blocks input-free)
│  ├─ Main.mq5                        # Thin MT5 entrypoint & plug-and-play wiring
│  ├─ Main.mqh                        # Thin aggregator (Inputs.mqh + RuntimeKernel.mqh)
│  ├─ Profiles/                       # Optional .set presets (created when used)
│  │  └─ *.set
│  └─ README.md                       # Entrypoint overview & lifecycle routing
│
├─ Include/
│  └─ TradingBlocks/
│     ├─ Shared/                      # Layer 0: pure helpers, logger, universal DTOs
│     │  ├─ TSB.ids.mqh               # RC, HealthFlag bitmask, RetInfo, TSB_MAGIC_SPAN=100
│     │  ├─ TSB.math.mqh              # Round/Floor, NormalizePrice, CalcEMA, CalcATR
│     │  ├─ TSB.util.mqh              # MagicFor, IsOwnedMagic, TimeISO, DayKey, formatters
│     │  ├─ TSB.logger.mqh            # Terminal + optional logs/SHATrade_<run>.csv sink
│     │  └─ TSB.types.mqh             # SymbolMeta, TickInfo, MarketSnapshot, EntrySignal,
│     │                               # ExitAdvice, PositionInfo, OrderInfo
│     │
│     ├─ Adapter/                     # Layer 1: sole MQL5 / <Trade/Trade.mqh> boundary
│     │  ├─ Adapter.types.mqh         # SendRequest, SendResult, DealInfo
│     │  └─ AdapterMQL5.mqh           # Retcodes, filling, session, CTrade, BarTime/BarsSince
│     │
│     ├─ State/                       # Layer 2: telemetry, health mask, pause/kill (L0-only deps)
│     │  ├─ State.types.mqh           # StateConfig, Telemetry DTOs
│     │  └─ StateManager.mqh          # Bitmask health, DD latch, strict ErrorStorm, TELEMETRY
│     │
│     ├─ MarketPlatform/              # Layer 2: cached symbol meta, session & bar gateway
│     │  ├─ Market.types.mqh          # MarketConfig DTO
│     │  └─ MarketDataPlatform.mqh    # TTL meta cache, 1-min session cache, atomic Snapshot
│     │
│     ├─ Signals/                     # Layer 3: plug-and-play signal registries & defaults
│     │  ├─ Signals.types.mqh         # IEntrySignalBlock, IExitSignalBlock, EMACross/MaxHold configs
│     │  ├─ EntrySignals.mqh          # Entry registry + CEntryEMACross (symbol|tf bar cache)
│     │  └─ ExitSignals.mqh           # Exit registry + CExitEMACross + CExitMaxHoldBars
│     │
│     ├─ Risk/                        # Layer 3: strict validation, floor sizing, cumulative margin
│     │  ├─ Risk.types.mqh            # RiskContext, SizingDecision (rr), OrderIntent
│     │  └─ RiskManagement.mqh        # Pure Risk_BuildOrderWithMeta + margin checks
│     │
│     ├─ Execution/                   # Layer 3: OMS (scoped single source of truth)
│     │  ├─ Execution.types.mqh       # ExecPolicy, Request/Report, DeferredBracket, ReconcileReport
│     │  ├─ Execution.retry.mqh       # Retryable classification & backoff
│     │  ├─ Execution.brackets.mqh    # Exec_CheckBracketGeometry (OK/DEFER/INVALID) & Freeze
│     │  ├─ Execution.reconcile.mqh   # Pure diffs, OMS cache & separate g_oms_deferred[]
│     │  └─ ExecutionOMS.mqh          # Place/Modify (Kill-gated), Close/Cancel, Reconcile
│     │
│     ├─ Portfolio/                   # Layer 4: concurrency caps & tie-break (no CTrade dep)
│     │  ├─ Portfolio.types.mqh       # PortfolioState, PortfolioVerdict, PortfolioDecision
│     │  └─ Portfolio.mqh             # Portfolio_Evaluate & Portfolio_SelectIntents
│     │
│     ├─ PositionManager/             # Layer 4: exit-first waterfall (no direct CTrade/inputs)
│     │  ├─ PM.types.mqh              # Trail modes/skips, PMConfig, Track, Decision, StepResult
│     │  ├─ PM.TradeLifecycle.mqh     # const-track PM_ComputeNextSL, throttled Rearm, TTL cancel
│     │  ├─ PM.ExitExecutor.mqh       # Forced exits & ATR-distance reversal handoff
│     │  └─ PositionManager.mqh       # Per-bar ATR cache, per-ticket skip dedup & waterfall
│     │
│     └─ Kernel/                      # Layer 5: control plane
│        ├─ Kernel.types.mqh          # KernelConfig, KernelContext DTOs
│        └─ RuntimeKernel.mqh         # Reconcile -> Gates -> PM -> Entry -> Record loop
│
├─ Files/                             # Optional runtime folders (created when used)
│  ├─ logs/                           # Runtime CSV logs (SHATrade_<run_id>.csv, gitignored)
│  ├─ config/                         # Optional external configs
│  └─ exports/                        # Optional tester exports
│
└─ Scripts/                           # Input-free assertion-based validation scripts
   ├─ Test_Adapter_SymbolInfo.mq5
   ├─ Test_Portfolio_TieBreak.mq5
   ├─ Test_PM_Trailing.mq5
   ├─ Test_Reconcile.mq5
   └─ Test_E2E_Integration.mq5

tests/                                # Headless C++20 E2E & real-history backtest runner
├─ run_e2e_backtest.py                # Static DAG check + unit + E2E + real FX backtests
├─ mql5_shim.hpp                      # Lightweight MQL5 runtime/broker simulator
└─ data/                              # Real historical FX bars (EURUSD M1/M15/H1/H4/D1, GBPUSD/USDJPY H1)
   └─ *.csv
```

## Workspace & Include Graph

```mermaid
flowchart LR
    MAIN["Main/Main.mq5"] --> MAINH["Main/Main.mqh"]
    MAINH --> INP["Main/Inputs.mqh"]
    INP -.-> L4PM["PositionManager/PM.types.mqh"]
    MAINH --> K["Kernel (Layer 5)"]
    K --> L4["Portfolio & PositionManager (Layer 4)"]
    K --> L3["Signals, Risk & Execution (Layer 3)"]
    K --> L2["State & MarketPlatform (Layer 2)"]
    K --> L1["Adapter (Layer 1)"]
    K --> L0["Shared (Layer 0)"]

    T1["Scripts/Test_Adapter_SymbolInfo.mq5"] --> L1
    T1 --> L0
    T2["Scripts/Test_Portfolio_TieBreak.mq5"] --> L3
    T2 --> L4
    T3["Scripts/Test_PM_Trailing.mq5"] --> L4
    T4["Scripts/Test_Reconcile.mq5"] --> L3
    T4 --> L2
    T5["Scripts/Test_E2E_Integration.mq5"] --> K
```

## Optional Folders

- `Main/Profiles/`, `Files/logs/`, `Files/config/`, and `Files/exports/` are optional runtime directories (`logs/` is created on demand by `Logger_Init` when file logging is enabled).
- See [SHATrade_Architecture.md](SHATrade_Architecture.md), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), and [SHATrade/Main/README.md](SHATrade/Main/README.md) for full details.
