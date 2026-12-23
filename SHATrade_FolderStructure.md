# SHATrade — Folder Structure (v4.2 — Two-Bucket Multi-Asset Layout)

```text
SHATrade/
├─ Core/                               # === BUCKET 1: 100% PORTABLE FRAMEWORK ===
│  ├─ Shared/                          # Layer 0: neutral enums/DTOs, math, util, ILogSink, IStateStore
│  │  ├─ TSB.ids.mqh                   # RC, HealthFlag (TotalDD, Expiring), AssetClass, DistanceUnit, TPM
│  │  ├─ TSB.types.mqh                 # Bar, Timeframe, SymbolMeta (expiry), TickInfo (last), Snapshot
│  │  ├─ TSB.math.mqh                  # Round/Floor, DistanceUnit, NormalizePrice, CalcEMA/EMAPair/ATR
│  │  ├─ TSB.util.mqh                  # MagicFor, IsOwnedMagic, pure UTC TimeISO/DayKey/DayOfWeek, SanitizeKey
│  │  ├─ TSB.logger.mqh                # ILogSink interface + Kernel_Log (zero MT5 I/O)
│  │  └─ TSB.persistence.mqh           # IStateStore port (Save/Load/Remove) + StateStore_* facade
│  │
│  ├─ Platform/                        # Layer 1: swappable platform port (no MT5 code!)
│  │  ├─ Platform.types.mqh            # SendRequest, SendResult (partial_fill), DealInfo
│  │  └─ PlatformContract.mqh          # IPlatformAdapter (28 methods) + Platform_* facade
│  │
│  ├─ State/                           # Layer 2: telemetry, health mask, pause/kill (L0-only)
│  │  ├─ State.types.mqh               # StateConfig (Total DD), Telemetry (peak, tdd, slippage)
│  │  └─ StateManager.mqh              # Bitmask health, DD/TotalDD/ErrorStorm latch, Restore, Slippage
│  │
│  ├─ MarketPlatform/                  # Layer 2: cached symbol meta, session, break, expiry & bars
│  │  ├─ Market.types.mqh              # MarketConfig (HH:MM, cutoff, break, TZ, Fri flatten, expiry)
│  │  └─ MarketDataPlatform.mqh        # TTL/session/cycle caches, EvalSchedule, EvalExpiry, Snapshot
│  │
│  ├─ Signals/                         # Layer 3: plug-and-play signal & strategy registries
│  │  ├─ Signals.types.mqh             # IEntrySignalBlock, IExitSignalBlock, IStrategy
│  │  ├─ EntrySignals.mqh              # Entry registry (Register, Reset, Clear, FindEntries)
│  │  ├─ ExitSignals.mqh               # Exit registry (Register, Reset, Clear, AdviseExit)
│  │  └─ StrategyRegistry.mqh          # g_strategies[], BindMagicBaseAll, RegisterStrategy, ResetAll
│  │
│  ├─ Risk/                            # Layer 3: validation, floor/int sizing, RT cost, margin cap
│  │  ├─ Risk.types.mqh                # RiskContext (DU, max cap, int vol, RT cost), SizingDecision
│  │  └─ RiskManagement.mqh            # Risk_BuildOrderWithMeta, CalcPosition/OrderRiskAmount, batch margin
│  │
│  ├─ Execution/                       # Layer 3: OMS (scoped single source of truth)
│  │  ├─ Execution.types.mqh           # ExecPolicy (DU), ExecReport (slippage), DeferredBracket
│  │  ├─ Execution.retry.mqh           # Retry classification & backoff
│  │  ├─ Execution.brackets.mqh        # StopLevel/FreezeLevel geometry (EntrySide/OrderKind)
│  │  ├─ Execution.reconcile.mqh       # Pure diffs, OMS cache, deferred export/restore, BRK_FAILED bind
│  │  └─ ExecutionOMS.mqh              # Place/Modify (Kill-gated), deviation conv, slippage, TIMEOUT dedup
│  │
│  ├─ Portfolio/                       # Layer 4: concurrency/open-risk caps, netting & tie-break
│  │  ├─ Portfolio.types.mqh           # PortfolioState (open_risk_amount, single-strat netting)
│  │  └─ Portfolio.mqh                 # Portfolio_Evaluate, HasDifferentMagicOnSymbol, SelectIntents
│  │
│  ├─ PositionManager/                 # Layer 4: exit-first waterfall
│  │  ├─ PM.types.mqh                  # Trail modes/skips, PMTrailConfig (DU, TPM), Track, Result[8]
│  │  ├─ PM.TradeLifecycle.mqh         # const-track trailing (TPM_LastOrBidAsk, pos.tp StopLevel), Rearm
│  │  ├─ PM.ExitExecutor.mqh           # Forced exits (SessionEnd, ContractExpiry) & reversals
│  │  └─ PositionManager.mqh           # Offline-safe waterfall, Export/RestoreTracks, forced backoff
│  │
│  └─ Kernel/                          # Layer 5: platform-neutral control plane
│     ├─ Kernel.types.mqh              # KernelConfig (AssetClass, DU, persist, caps), KernelContext
│     └─ RuntimeKernel.mqh             # AssetClass profile, Save/LoadState, ResetTotalDD, RunCycle
│
├─ Strategies/                         # === BUCKET 1: PLUG-AND-PLAY STRATEGIES ===
│  ├─ EMACross/
│  │  ├─ EMACross.types.mqh            # EMACrossConfig
│  │  └─ EMACrossStrategy.mqh          # CBarDedupCache, CEntry/ExitEMACross, CEMACrossStrategy
│  └─ Common/
│     └─ MaxHoldExit.mqh               # MaxHoldConfig, CExitMaxHoldBars
│
├─ Platform/                           # === BUCKET 2: PLATFORM-BOUND SHELLS ===
│  └─ MT5/                             # Rewrite ONLY this folder for NinjaTrader / Python / etc.
│     ├─ Brokers/
│     │  └─ AMPFuturesBlock.mqh        # Optional standalone AMP Futures preset & Limit TP decorator
│     ├─ AdapterMT5.mqh                # Sole <Trade/Trade.mqh>, CLogSinkMT5, atomic CStateStoreMT5
│     ├─ Inputs.mqh                    # Centralized MT5 EA input groups (incl. optional AMP group)
│     ├─ Main.mqh                      # MT5 composition root
│     ├─ Main.mq5                      # Thin MT5 EA entrypoint (v4.20)
│     └─ README.md                     # MT5 lifecycle routing, AMP block toggle & strategy swap
│
├─ Files/                              # Optional runtime folders (created when used)
│  ├─ logs/                            # Runtime CSV logs (SHATrade_<run_id>.csv, gitignored)
│  ├─ state/                           # Atomic state persistence (shatrade_<sym>_<magic>.dat)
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
├─ run_e2e_backtest.py                 # Bucket 1 gate (44 files) + DAG + 5 scripts + 42 E2E + 9 BTs
├─ mql5_shim.hpp                       # Lightweight MQL5 runtime/file/broker simulator
└─ data/                               # Real historical FX bars (EURUSD M1/M15/H1/H4/D1, GBPUSD/USDJPY H1)
   └─ *.csv
```

## Workspace & Include Graph

```mermaid
flowchart LR
    MAIN["Platform/MT5/Main.mq5"] --> MAINH["Platform/MT5/Main.mqh"]
    MAINH --> INP["Platform/MT5/Inputs.mqh"]
    MAINH --> AMT5["Platform/MT5/AdapterMT5.mqh"]
    MAINH --> AMP["Platform/MT5/Brokers/AMPFuturesBlock.mqh"]
    MAINH --> STRAT["Strategies/* (Bucket 1)"]
    MAINH --> K["Core/Kernel (Bucket 1 L5)"]
    STRAT --> CORE_S["Core/Shared, MarketPlatform, Signals"]
    AMT5 --> PORT["Core/Platform + Core/Shared/TSB.persistence"]
    AMP --> PORT
    K --> L4["Core/Portfolio & PositionManager (L4)"]
    K --> L3["Core/Signals, Risk & Execution (L3)"]
    K --> L2["Core/State & MarketPlatform (L2)"]
    K --> PORT
    K --> L0["Core/Shared (L0)"]
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the Cross-Platform Migration Guide), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md) for details.
