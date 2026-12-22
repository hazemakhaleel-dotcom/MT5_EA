# SHATrade — Folder Structure (v4.0 — Two-Bucket Modular Layout)

```text
SHATrade/
├─ Core/                               # === BUCKET 1: 100% PORTABLE FRAMEWORK ===
│  ├─ Shared/                          # Layer 0: neutral enums/DTOs, math, util, ILogSink
│  │  ├─ TSB.ids.mqh                   # RC, HealthFlag, AccountMarginMode, RetInfo, MAGIC_SPAN
│  │  ├─ TSB.types.mqh                 # Bar, Timeframe, OrderKind, FillPolicy, DealDirection,
│  │  │                                # TradeEvent, SymbolMeta, TickInfo, MarketSnapshot,
│  │  │                                # EntrySignal, ExitAdvice, PositionInfo, OrderInfo
│  │  ├─ TSB.math.mqh                  # Round/Floor, NormalizePrice, CalcEMA/CalcATR (Bar[])
│  │  ├─ TSB.util.mqh                  # MagicFor, IsOwnedMagic, pure UTC TimeISO, DayKey
│  │  └─ TSB.logger.mqh                # ILogSink interface + Kernel_Log (zero MT5 I/O)
│  │
│  ├─ Platform/                        # Layer 1: swappable platform port (no MT5 code!)
│  │  ├─ Platform.types.mqh            # SendRequest, SendResult (partial_fill), DealInfo
│  │  └─ PlatformContract.mqh          # IPlatformAdapter (29 methods) + Platform_* facade
│  │
│  ├─ State/                           # Layer 2: telemetry, health mask, pause/kill (L0-only)
│  │  ├─ State.types.mqh               # StateConfig, Telemetry DTOs
│  │  └─ StateManager.mqh              # Bitmask health, DD latch, ErrorStorm latch, TELEMETRY
│  │
│  ├─ MarketPlatform/                  # Layer 2: cached symbol meta, session & bar gateway
│  │  ├─ Market.types.mqh              # MarketConfig DTO
│  │  └─ MarketDataPlatform.mqh        # TTL meta cache, 1-min session cache, atomic Snapshot
│  │
│  ├─ Signals/                         # Layer 3: plug-and-play signal & strategy registries
│  │  ├─ Signals.types.mqh             # IEntrySignalBlock, IExitSignalBlock, IStrategy
│  │  ├─ EntrySignals.mqh              # Entry registry (Register, Reset, Clear, FindEntries)
│  │  ├─ ExitSignals.mqh               # Exit registry (Register, Reset, Clear, AdviseExit)
│  │  └─ StrategyRegistry.mqh          # Signals_RegisterStrategy, ResetAll, ClearAll
│  │
│  ├─ Risk/                            # Layer 3: validation, floor sizing, cumulative margin
│  │  ├─ Risk.types.mqh                # RiskContext, SizingDecision, OrderIntent
│  │  └─ RiskManagement.mqh            # Pure Risk_BuildOrderWithMeta + margin checks
│  │
│  ├─ Execution/                       # Layer 3: OMS (scoped single source of truth)
│  │  ├─ Execution.types.mqh           # ExecPolicy (FillPolicy), Request/Report, Deferred
│  │  ├─ Execution.retry.mqh           # Retry classification & backoff
│  │  ├─ Execution.brackets.mqh        # StopLevel/FreezeLevel geometry (EntrySide/OrderKind)
│  │  ├─ Execution.reconcile.mqh       # Pure diffs, OMS cache & g_oms_deferred[]
│  │  └─ ExecutionOMS.mqh              # Place/Modify (Kill-gated), Close/Cancel, Reconcile
│  │
│  ├─ Portfolio/                       # Layer 4: concurrency caps, hedge gate & tie-break
│  │  ├─ Portfolio.types.mqh           # PortfolioState, PortfolioVerdict, PortfolioDecision
│  │  └─ Portfolio.mqh                 # Portfolio_Evaluate & Portfolio_SelectIntents
│  │
│  ├─ PositionManager/                 # Layer 4: exit-first waterfall
│  │  ├─ PM.types.mqh                  # Trail modes/skips, PMConfig, Track, Decision, Result
│  │  ├─ PM.TradeLifecycle.mqh         # const-track trailing, aliasing-safe Rearm, TTL cancel
│  │  ├─ PM.ExitExecutor.mqh           # Forced exits & ATR-distance reversal (OK_Market)
│  │  └─ PositionManager.mqh           # Per-bar ATR cache, per-ticket skip dedup & waterfall
│  │
│  └─ Kernel/                          # Layer 5: platform-neutral control plane
│     ├─ Kernel.types.mqh              # KernelConfig, KernelContext (Timeframe)
│     └─ RuntimeKernel.mqh             # Reconcile->Gates->PM->Entry & Kernel_OnTradeEvent
│
├─ Strategies/                         # === BUCKET 1: PLUG-AND-PLAY STRATEGIES ===
│  ├─ EMACross/
│  │  ├─ EMACross.types.mqh            # EMACrossConfig
│  │  └─ EMACrossStrategy.mqh          # CEntryEMACross, CExitEMACross, CEMACrossStrategy
│  └─ Common/
│     └─ MaxHoldExit.mqh               # MaxHoldConfig, CExitMaxHoldBars
│
├─ Platform/                           # === BUCKET 2: PLATFORM-BOUND SHELLS ===
│  └─ MT5/                             # Rewrite ONLY this folder for NinjaTrader / Python / etc.
│     ├─ AdapterMT5.mqh                # Sole <Trade/Trade.mqh> + CLogSinkMT5 + converters
│     ├─ Inputs.mqh                    # Centralized MT5 EA input groups
│     ├─ Main.mqh                      # MT5 composition root
│     ├─ Main.mq5                      # Thin MT5 EA entrypoint (v4.00)
│     └─ README.md                     # MT5 lifecycle routing & 3-line strategy swap
│
├─ Files/                              # Optional runtime folders (created when used)
│  ├─ logs/                            # Runtime CSV logs (SHATrade_<run_id>.csv, gitignored)
│  ├─ config/                          # Optional external configs
│  └─ exports/                         # Optional tester exports
│
└─ Scripts/                            # MT5 assertion-based validation scripts
   ├─ Test_Adapter_SymbolInfo.mq5
   ├─ Test_Portfolio_TieBreak.mq5
   ├─ Test_PM_Trailing.mq5
   ├─ Test_Reconcile.mq5
   └─ Test_E2E_Integration.mq5

tests/                                 # Headless C++20 portability, E2E & backtest runner
├─ run_e2e_backtest.py                 # Bucket 1 leak gate + DAG + 5 scripts + 25 E2E + 9 BTs
├─ mql5_shim.hpp                       # Lightweight MQL5 runtime/broker simulator
└─ data/                               # Real historical FX bars (EURUSD M1/M15/H1/H4/D1, GBPUSD/USDJPY H1)
   └─ *.csv
```

## Workspace & Include Graph

```mermaid
flowchart LR
    MAIN["Platform/MT5/Main.mq5"] --> MAINH["Platform/MT5/Main.mqh"]
    MAINH --> INP["Platform/MT5/Inputs.mqh"]
    MAINH --> AMT5["Platform/MT5/AdapterMT5.mqh"]
    MAINH --> STRAT["Strategies/* (Bucket 1)"]
    MAINH --> K["Core/Kernel (Bucket 1 L5)"]
    STRAT --> CORE_S["Core/Shared, MarketPlatform, Signals"]
    AMT5 --> PORT["Core/Platform/PlatformContract (L1)"]
    K --> L4["Core/Portfolio & PositionManager (L4)"]
    K --> L3["Core/Signals, Risk & Execution (L3)"]
    K --> L2["Core/State & MarketPlatform (L2)"]
    K --> PORT
    K --> L0["Core/Shared (L0)"]
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the Cross-Platform Migration Guide), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md) for details.
