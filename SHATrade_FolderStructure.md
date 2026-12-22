# SHATrade — Folder Structure

```text
SHATrade/
├─ Main/
│  ├─ Main.mq5                        # Thin MT5 entrypoint & block registration
│  ├─ Main.mqh                        # Ordered layer-by-layer header aggregator
│  ├─ Profiles/                       # Optional .set presets (created when used)
│  │  └─ *.set
│  └─ README.md                       # Entrypoint overview & lifecycle routing
│
├─ Include/
│  └─ TradingBlocks/
│     ├─ Shared/                      # Layer 0: pure math, IDs, enums, utils
│     │  ├─ TSB.ids.mqh               # RC, HealthFlag bitmask, RetInfo, magic constants
│     │  ├─ TSB.math.mqh              # Floor/Round/Ceil, NormalizePrice, CalcEMA, CalcATR
│     │  └─ TSB.util.mqh              # MagicFor, IsOwnedMagic, TimeISO, DayKey, formatters
│     │
│     ├─ Adapter/                     # Layer 1: sole MQL5 / <Trade/Trade.mqh> boundary
│     │  ├─ Adapter.types.mqh         # SymbolMeta, TickInfo, SendRequest/Result, Broker DTOs
│     │  └─ AdapterMQL5.mqh           # Retcode taxonomy, filling resolution, session, CTrade
│     │
│     ├─ State/                       # Layer 2: telemetry, health mask, pause/kill
│     │  ├─ State.types.mqh           # Telemetry DTO
│     │  ├─ State.inputs.mqh          # Daily DD, error-storm, latency thresholds
│     │  └─ StateManager.mqh          # Bitmask health flags, daily baseline, pause/kill
│     │
│     ├─ MarketPlatform/              # Layer 2: cached symbol meta & atomic tick view
│     │  ├─ Market.types.mqh          # MarketSnapshot DTO
│     │  ├─ Market.inputs.mqh         # Cache TTL, optional session hours, staleness
│     │  └─ MarketDataPlatform.mqh    # Adapter-backed snapshot & rates gateway
│     │
│     ├─ Signals/                     # Layer 3: plug-and-play signal registries & defaults
│     │  ├─ Signals.types.mqh         # IEntrySignalBlock, IExitSignalBlock, DTOs
│     │  ├─ Entry.inputs.mqh          # EMA cross & ATR bracket parameters
│     │  ├─ Exit.inputs.mqh           # Exit cross, reverse toggle, max hold bars
│     │  ├─ EntrySignals.mqh          # Entry registry + CEntryEMACross
│     │  └─ ExitSignals.mqh           # Exit registry + CExitEMACross + CExitMaxHoldBars
│     │
│     ├─ Risk/                        # Layer 3: directional validation & sizing
│     │  ├─ Risk.types.mqh            # RiskContext, OrderCandidate, SizingDecision, OrderIntent
│     │  ├─ Risk.inputs.mqh           # Risk %, min RR, min stop, max margin usage
│     │  └─ RiskManagement.mqh        # Pure Risk_BuildOrderWithMeta + margin check
│     │
│     ├─ Execution/                   # Layer 3: OMS (single source of truth)
│     │  ├─ Execution.types.mqh       # ExecPolicy, Request/Report, Snapshots, ReconcileReport
│     │  ├─ Execution.inputs.mqh      # Deviation, spread cap, filling, retry, fill poll
│     │  ├─ Execution.retry.mqh       # Retryable/fatal classification & backoff
│     │  ├─ Execution.brackets.mqh    # StopLevel / FreezeLevel geometry checks
│     │  ├─ Execution.reconcile.mqh   # Pure position/order diff + OMS cache
│     │  └─ ExecutionOMS.mqh          # Place/Modify (Kill-gated), Close/Cancel, Reconcile
│     │
│     ├─ Portfolio/                   # Layer 4: concurrency caps & confidence tie-break
│     │  ├─ Portfolio.types.mqh       # PortfolioState, PortfolioVerdict, PortfolioDecision
│     │  ├─ Portfolio.inputs.mqh      # MaxConcurrent, MaxPerSymbol, AllowHedgingSymbol
│     │  └─ Portfolio.mqh             # Portfolio_Evaluate & Portfolio_SelectIntents
│     │
│     ├─ PositionManager/             # Layer 4: exit-first open-trade coordinator (no CTrade)
│     │  ├─ PM.types.mqh              # ENUM_PM_TrailMode/Skip, Track, Decision, StepResult
│     │  ├─ PM.inputs.mqh             # BE, Fixed/ATR/Pct trail, throttle, MaxBracketRetries
│     │  ├─ PM.TradeLifecycle.mqh     # Pure PM_ComputeNextSL, RearmBrackets, CancelStaleOrders
│     │  ├─ PM.ExitExecutor.mqh       # Forced exits & strategy exit/reverse handoff
│     │  └─ PositionManager.mqh       # Symbol re-entrancy lock & deterministic waterfall
│     │
│     └─ Kernel/                      # Layer 5: control plane & structured logger
│        ├─ Logger.mqh                # Terminal + optional CSV breadcrumb sink
│        ├─ Kernel.types.mqh          # KernelContext DTO
│        ├─ Kernel.inputs.mqh         # Symbol, TF, timer cadence, logging, initial pause/kill
│        └─ RuntimeKernel.mqh         # Reconcile -> Gates -> PM -> Entry -> Record loop
│
├─ Files/                             # Optional runtime folders (created when used)
│  ├─ logs/                           # Runtime CSV logs (gitignored)
│  ├─ config/                         # Optional external configs
│  └─ exports/                        # Optional tester exports
│
└─ Scripts/                           # Assertion-based validation scripts
   ├─ Test_Adapter_SymbolInfo.mq5
   ├─ Test_Portfolio_TieBreak.mq5
   ├─ Test_PM_Trailing.mq5
   └─ Test_Reconcile.mq5
```

## Workspace & Include Graph

```mermaid
flowchart LR
    MAIN["Main/Main.mq5"] --> MAINH["Main/Main.mqh"]
    MAINH --> K["Kernel (Layer 5)"]
    MAINH --> L4["Portfolio & PositionManager (Layer 4)"]
    MAINH --> L3["Signals, Risk & Execution (Layer 3)"]
    MAINH --> L2["State & MarketPlatform (Layer 2)"]
    MAINH --> L1["Adapter (Layer 1)"]
    MAINH --> L0["Shared (Layer 0)"]

    T1["Scripts/Test_Adapter_SymbolInfo.mq5"] --> L1
    T1 --> L0
    T2["Scripts/Test_Portfolio_TieBreak.mq5"] --> L3
    T2 --> L4
    T3["Scripts/Test_PM_Trailing.mq5"] --> L4
    T4["Scripts/Test_Reconcile.mq5"] --> L3
    T4 --> L2
```

## Optional Folders

- `Main/Profiles/`, `Files/logs/`, `Files/config/`, and `Files/exports/` are optional runtime directories and are not pre-created in Git.
- See [SHATrade_Architecture.md](SHATrade_Architecture.md), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), and [SHATrade/Main/README.md](SHATrade/Main/README.md) for full details.
