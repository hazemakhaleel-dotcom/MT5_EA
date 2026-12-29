# SHATrade — Folder Structure (v4.5 — Two-Bucket Multi-Asset Layout)

```text
SHATrade/
├─ Core/                               # === BUCKET 1: 100% PORTABLE FRAMEWORK ===
│  ├─ Shared/                          # Layer 0: neutral enums/DTOs, math, util, ILogSink, IStateStore
│  │  ├─ TSB.ids.mqh                   # RC, HealthFlag (TotalDD, Expiring), AssetClass, DistanceUnit, TPM
│  │  ├─ TSB.types.mqh                 # Bar, Timeframe, SymbolMeta (expiry), TickInfo (last), Snapshot
│  │  ├─ TSB.math.mqh                  # Round/Floor, DistanceUnit, NormalizePrice, CalcEMA/EMAPair/ATR
│  │  ├─ TSB.util.mqh                  # MagicFor, IsOwnedMagic, PositionKey, pure UTC TimeISO/DayKey/DOW
│  │  ├─ TSB.logger.mqh                # ILogSink interface + Kernel_Log (zero MT5 I/O)
│  │  └─ TSB.persistence.mqh           # IStateStore port (Save/Load/Remove) + StateStore_* facade
│  │
│  ├─ Platform/                        # Layer 1: swappable platform port (no MT5 code!)
│  │  └─ PlatformContract.mqh          # Inlined Send*/DealInfo; IPlatformAdapter (27), Decorator, Facade
│  │
│  ├─ State/                           # Layer 2: telemetry, health mask, pause/kill (L0-only)
│  │  ├─ State.types.mqh               # StateConfig (Total DD, TZ rollover), Telemetry (peak, tdd, slip)
│  │  └─ StateManager.mqh              # Bitmask health, DD/ErrorStorm latches, PersistRev & zero-copy getters
│  │
│  ├─ MarketPlatform/                  # Layer 2: cached symbol meta, session, break, expiry & bars
│  │  ├─ Market.types.mqh              # MarketConfig (6 *_min fields), HMToMin & validated ParseHHMM
│  │  └─ MarketDataPlatform.mqh        # TTL/1-min/bar[0]/bar0 caches, precomputed bounds, Snapshot
│  │
│  ├─ Signals/                         # Layer 3: plug-and-play signal & strategy registry
│  │  ├─ Signals.types.mqh             # IEntrySignalBlock, IExitSignalBlock, IStrategy
│  │  └─ SignalRegistry.mqh            # Unified entry/exit/strategy registry, BindMagicBase/Reset/Clear
│  │
│  ├─ Risk/                            # Layer 3: validation, floor/int sizing, RT cost, margin cap (L0-L2)
│  │  ├─ Risk.types.mqh                # RiskContext (DU, max cap, int vol, RT cost), SizingDecision
│  │  └─ RiskManagement.mqh            # Cached meta (L3->L2), LotConstraints, BuildOrderWithMeta, margin
│  │
│  ├─ Execution/                       # Layer 3: OMS (scoped single source of truth)
│  │  ├─ Execution.types.mqh           # ExecPolicy (DU), ExecReport (slippage), DeferredBracket
│  │  ├─ Execution.brackets.mqh        # StopLevel/FreezeLevel geometry (EntrySide/OrderKind)
│  │  ├─ Execution.reconcile.mqh       # Pure diffs, OMS cache, DeferredRev(), deferred export/restore
│  │  ├─ Execution.modify.mqh          # Policy, retry backoff, Kill-safe SL modify, close, cancel, Reconcile
│  │  ├─ Execution.recovery.mqh        # Slippage, ambiguous-send recovery, post-fill bracket & deferred legs
│  │  └─ ExecutionOMS.mqh              # Entry placement facade (includes Execution.recovery + .modify)
│  │
│  ├─ Portfolio/                       # Layer 4: concurrency/open-risk caps, netting & tie-break
│  │  └─ Portfolio.mqh                 # Inlined PortfolioState; open-risk, pending-SL, single-strat netting
│  │
│  ├─ PositionManager/                 # Layer 4: exit-first waterfall
│  │  ├─ PM.types.mqh                  # Trail modes/skips, PMTrailConfig (DU, TPM), Track, Result[8]
│  │  ├─ PM.TradeLifecycle.mqh         # const-track trailing (TPM_LastOrBidAsk, pos.tp StopLevel), Rearm
│  │  ├─ PM.ExitExecutor.mqh           # Forced exits (SessionEnd, ContractExpiry) & reversals
│  │  └─ PositionManager.mqh           # Offline/closed-session-safe waterfall, TracksRev(), RestoreTracks
│  │
│  └─ Kernel/                          # Layer 5: platform-neutral control plane
│     ├─ Kernel.types.mqh              # KernelConfig, KernelContext, Kernel_ApplyAssetClassProfile
│     ├─ Kernel.stateio.mqh            # Dirty-gated account-scoped state save/restore + legacy migration
│     └─ RuntimeKernel.mqh             # Thin Save/Load wrappers, zero-copy gates, RunCycle, 64-deal ring
│
├─ Strategies/                         # === BUCKET 1: PLUG-AND-PLAY STRATEGIES ===
│  ├─ EMACross/
│  │  └─ EMACrossStrategy.mqh          # Inlined EMACrossConfig; 128-slot CBarDedupCache, CEMACrossStrategy
│  ├─ SRBreak/
│  │  └─ SRBreakStrategy.mqh           # Inlined SRBreakConfig/SRZone; 128-slot CSRBreakBarCache, CSRBreakStrategy
│  └─ Common/
│     └─ MaxHoldExit.mqh               # MaxHoldConfig (owned_magic), CExitMaxHoldBars (weekend-aware)
│
├─ Platform/                           # === BUCKET 2: PLATFORM-BOUND SHELLS ===
│  └─ MT5/                             # Rewrite ONLY this folder for NinjaTrader / Python / etc.
│     ├─ Brokers/
│     │  └─ AMPFuturesBlock.mqh        # Optional Option A AMP block: CME preset, margin mult/floor, CQG deal filter
│     ├─ StrategyInputs/
│     │  ├─ EMACross.inputs.mqh        # Standalone MT5 input group for CEMACrossStrategy
│     │  └─ SRBreak.inputs.mqh         # Standalone MT5 input group for CSRBreakStrategy
│     ├─ AdapterMT5.mqh                # Reusable CTrade m_trade, 1-min session cache, RetReason, -1 sentinels, CLogSink, CStateStore
│     ├─ Inputs.mqh                    # 109 MT5 inputs (ENUM_StrategyId selector, StrategyInputs/*, live-safe defaults, 6 "HH:MM" + 7 AMP)
│     ├─ Main.mqh                      # MT5 composition root
│     ├─ Main.mq5                      # Thin MT5 EA entrypoint (v4.50, active-strategy dispatch, ValidateInputs, chart lock, latch reset)
│     └─ README.md                     # MT5 lifecycle routing, AMP block toggle & strategy addition guide
│
├─ Files/                              # Optional runtime folders (created when used)
│  ├─ logs/                            # Runtime CSV logs (SHATrade_<run_id>.csv, gitignored)
│  ├─ state/                           # Atomic account-scoped state persistence (shatrade_<sym>_<magic>_<acct>.dat)
│  ├─ config/                          # Optional external configs
│  └─ exports/                         # Optional tester exports
│
└─ Scripts/                            # MT5 demo/tester-safe validation scripts (6 scripts + TestHarness.mqh)
   ├─ TestHarness.mqh
   ├─ Test_Adapter_SymbolInfo.mq5
   ├─ Test_Portfolio_TieBreak.mq5
   ├─ Test_PM_Trailing.mq5
   ├─ Test_Reconcile.mq5
   ├─ Test_E2E_Integration.mq5
   └─ Test_v42_Safety_MultiAsset_AMP.mq5

presets/                               # Live-safe MT5 .set presets (verified against Inputs.mqh in CI)
├─ FX_Live_Safe.set                    # Paused-start FX live-safe preset
├─ AMP_CME_MES_Live.set                # Paused-start CME MES + AMP Futures preset (incl. CME holiday early-close dates)
└─ AMP_Futures_SRBreak_H4.set          # Paused-start H4 S/R Break swing preset (R1_H4_CNT3_H12_C15, AMP intraday flatten off)

tests/                                 # Headless C++20 portability, E2E & realistic backtest runner
├─ run_e2e_backtest.py                 # Static gate (46 MQL5 files) + DAG + preset parity + -Wall -Wextra runner
├─ e2e_harness.cpp                     # E2E stress/regression scenarios + 11 realistic backtests
├─ mql5_shim.hpp                       # Realistic MQL5/broker/netting/MTM/disk simulator (real MT5 PERIOD_* values)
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
    MAINH --> K["Core/Kernel (RuntimeKernel + Kernel.stateio, L5)"]
    STRAT --> CORE_S["Core/Shared, MarketPlatform, Signals"]
    AMT5 --> PORT["Core/Platform + Core/Shared/TSB.persistence"]
    AMP --> PORT
    AMP --> KTYPES["Core/Kernel/Kernel.types"]
    K --> L4["Core/Portfolio & PositionManager (L4)"]
    K --> L3["Core/Signals, Risk & Execution (L3)"]
    L3 -. Risk cached meta .-> L2
    K --> L2["Core/State & MarketPlatform (L2)"]
    K --> PORT
    K --> L0["Core/Shared (L0)"]
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the Cross-Platform Migration Guide), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md) for details.
