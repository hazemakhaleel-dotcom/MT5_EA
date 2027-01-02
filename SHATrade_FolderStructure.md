# SHATrade — Folder Structure (v4.5 + Swappable 6-Block Platform)

```text
SHATrade/
├─ Core/                               # === BUCKET 1: 100% PORTABLE FRAMEWORK ===
│  ├─ Shared/                          # Layer 0: neutral enums/DTOs, math, util, ports
│  │  ├─ TSB.ids.mqh                   # RC, HealthFlag (SoftBrake), SizingMode, SectorId, AssetClass
│  │  ├─ TSB.types.mqh                 # Bar, Timeframe, SymbolMeta (expiry), TickInfo (last), Snapshot
│  │  ├─ TSB.math.mqh                  # Round/Floor, DistanceUnit, NormalizePrice, CalcEMA/EMAPair/ATR
│  │  ├─ TSB.util.mqh                  # MagicFor, IsOwnedMagic, PositionKey, pure UTC TimeISO/DayKey/DOW
│  │  ├─ TSB.logger.mqh                # ILogSink interface + Kernel_Log (zero MT5 I/O)
│  │  ├─ TSB.persistence.mqh           # IStateStore port (Save/Load/Remove) + StateStore_* facade
│  │  └─ TSB.coordinator.mqh           # IAccountCoordinator port + Coord_* cross-chart exposure facade
│  │
│  ├─ Platform/                        # Layer 1: swappable platform port (no MT5 code!)
│  │  └─ PlatformContract.mqh          # Inlined Send*/DealInfo; IPlatformAdapter (27), Decorator, Facade
│  │
│  ├─ State/                           # Layer 2: telemetry, health mask, Soft Brake, pause/kill
│  │  ├─ State.types.mqh               # StateConfig (Total DD, Soft Brake -8%/-4%, TZ), Telemetry
│  │  └─ StateManager.mqh              # Bitmask health, DD/ErrorStorm/SoftBrake latches & getters
│  │
│  ├─ MarketPlatform/                  # Layer 2: cached symbol meta, session, break, expiry & bars
│  │  ├─ Market.types.mqh              # MarketConfig (6 *_min fields), HMToMin & validated ParseHHMM
│  │  └─ MarketDataPlatform.mqh        # TTL/1-min/bar[0]/bar0 caches, precomputed bounds, Snapshot
│  │
│  ├─ Signals/                         # Layer 3: plug-and-play signal & strategy registry
│  │  ├─ Signals.types.mqh             # IEntrySignalBlock, IExitSignalBlock, IStrategy
│  │  └─ SignalRegistry.mqh            # Unified entry/exit/strategy registry, BindMagicBase/Reset/Clear
│  │
│  ├─ Risk/                            # Layer 3: validation, Floor/3-Zone sizing, Soft Brake halving
│  │  ├─ Risk.types.mqh                # RiskContext (SM_Floor/SM_ThreeZone, quiet floor), SizingDecision
│  │  └─ RiskManagement.mqh            # Cached meta, LotConstraints, Zones 1-3, margin cap
│  │
│  ├─ Execution/                       # Layer 3: OMS (scoped single source of truth)
│  │  ├─ Execution.types.mqh           # ExecPolicy (DU), ExecReport (slippage), DeferredBracket
│  │  ├─ Execution.brackets.mqh        # StopLevel/FreezeLevel geometry (EntrySide/OrderKind)
│  │  ├─ Execution.reconcile.mqh       # Pure diffs, OMS cache, DeferredRev(), deferred export/restore
│  │  ├─ Execution.modify.mqh          # Policy, retry backoff, Kill-safe SL modify, close, cancel, Reconcile
│  │  ├─ Execution.recovery.mqh        # Slippage, ambiguous-send recovery, post-fill bracket & deferred legs
│  │  └─ ExecutionOMS.mqh              # Entry placement facade (includes Execution.recovery + .modify)
│  │
│  ├─ Portfolio/                       # Layer 4: concurrency, 5-cap clamp-to-fit, coordinator totals
│  │  └─ Portfolio.mqh                 # PortfolioState; open-risk, FX/Ag/margin clamp-to-fit, tie-break
│  │
│  ├─ PositionManager/                 # Layer 4: exit-first waterfall
│  │  ├─ PM.types.mqh                  # Trail modes/skips, PMTrailConfig (DU, TPM), Track, Result[8]
│  │  ├─ PM.TradeLifecycle.mqh         # const-track trailing (TPM_LastOrBidAsk, pos.tp StopLevel), Rearm
│  │  ├─ PM.ExitExecutor.mqh           # Forced exits (SessionEnd, ContractExpiry) & reversals
│  │  └─ PositionManager.mqh           # Offline/closed-session-safe waterfall, TracksRev(), RestoreTracks
│  │
│  └─ Kernel/                          # Layer 5: platform-neutral control plane
│     ├─ Kernel.types.mqh              # KernelConfig (V2.4c fields), KernelContext, AssetClassProfile
│     ├─ Kernel.stateio.mqh            # Dirty-gated state save/restore (incl. SOFT_BRAKE_ACTIVE)
│     └─ RuntimeKernel.mqh             # Heartbeat, coordinator read/publish, RunCycle, 64-deal ring
│
├─ Strategies/                         # === BUCKET 1: PLUG-AND-PLAY STRATEGIES ===
│  ├─ EMACross/
│  │  └─ EMACrossStrategy.mqh          # Inlined EMACrossConfig; 128-slot CBarDedupCache, CEMACrossStrategy
│  ├─ Common/
│  │  ├─ MaxHoldExit.mqh               # MaxHoldConfig (owned_magic), CExitMaxHoldBars (weekend-aware)
│  │  └─ CompositeStrategy.mqh         # CCompositeStrategy (AGG_PRIORITY/ALL/QUORUM, single magic)
│  └─ SixBlock/                        # 1:1 mirrored swappable 6-Block Framework (Blocks 1-5)
│     ├─ S6B.Types.mqh                 # DTOs + IS6BWeather, IS6BEdge, IS6BTrigger, IS6BExitEngine
│     ├─ S6B.Indicators.mqh            # Pure causal SMA, Wilder ATR, Chop14, Donchian, CLV, RelVol, Trendlines
│     ├─ S6B.Weather.mqh               # CS6BWeatherDefault (Traffic Light + Always-On Hurricane Guard)
│     ├─ S6B.Trigger.mqh               # CS6BTriggerDefault (closed-bar gate, weather, pullback limit)
│     ├─ S6B.ExitEngine.mqh            # CS6BExitEngineDefault (CT flat clock, edge exit, early cut, hold)
│     ├─ SixBlockStrategy.mqh          # CSixBlockStrategy (wires swappable Blocks 1-5 behind IStrategy)
│     └─ Edges/                        # Starter Block 3 Edge Toolkit + Template
│        ├─ S6B.Edge.Donchian.mqh      # Module A: A_CTA_DON55_B
│        ├─ S6B.Edge.Trendline.mqh     # Module A: A_TL_H4H1_B
│        ├─ S6B.Edge.KeltnerSnapback.mqh # Module B: B_DKELT15_B
│        ├─ S6B.Edge.RangeFade.mqh     # Module C: C_D1_KELT_S5
│        ├─ S6B.Edge.CalendarTOM.mqh   # Module D: D_TOM_LS
│        ├─ S6B.Edge.RTHOpen.mqh       # Fast F3: F3_CBOT_RTH_K10
│        └─ S6B.Edge.Template.mqh      # Blank starter template for new custom edges
│
├─ Platform/                           # === BUCKET 2: PLATFORM-BOUND SHELLS ===
│  └─ MT5/                             # Rewrite ONLY this folder for NinjaTrader / Python / etc.
│     ├─ Brokers/
│     │  └─ AMPFuturesBlock.mqh        # Optional Option A AMP block: CME preset, margin mult/floor, CQG filter
│     ├─ StrategyInputs/
│     │  ├─ EMACross.inputs.mqh        # Standalone MT5 input group for CEMACrossStrategy (10 inputs)
│     │  └─ SixBlock.inputs.mqh        # Standalone MT5 input group for CSixBlockStrategy (35 inputs)
│     ├─ AdapterMT5.mqh                # CTrade m_trade, 1-min session cache, RetReason, -1 sentinels, Log/StateStore
│     ├─ CoordinatorMT5.mqh            # CCoordinatorMT5 (6 FNV-1a hashed RAM GlobalVariables per chart)
│     ├─ Inputs.mqh                    # 145 total non-group MT5 inputs (100 shared + 10 EMA + 35 SixBlock)
│     ├─ Main.mqh                      # MT5 composition root
│     ├─ Main.mq5                      # Thin MT5 EA entrypoint (v4.50, EMA + SixBlock + Composite dispatch)
│     └─ README.md                     # MT5 lifecycle routing, AMP block toggle & strategy addition guide
│
├─ Files/                              # Optional runtime folders (created when used)
│  ├─ logs/                            # Runtime CSV logs (SHATrade_<run_id>.csv, gitignored)
│  ├─ state/                           # Atomic account-scoped state persistence (state/*.dat)
│  ├─ config/                          # Optional external configs
│  └─ exports/                         # Optional tester exports
│
└─ Scripts/                            # MT5 demo/tester-safe validation scripts (7 scripts + TestHarness.mqh)
   ├─ TestHarness.mqh
   ├─ Test_Adapter_SymbolInfo.mq5
   ├─ Test_Portfolio_TieBreak.mq5
   ├─ Test_PM_Trailing.mq5
   ├─ Test_Reconcile.mq5
   ├─ Test_E2E_Integration.mq5
   ├─ Test_v42_Safety_MultiAsset_AMP.mq5
   └─ Test_SixBlock_Architecture.mq5   # 6-Block pipeline, swappability, Composite, 3-Zone, Soft Brake, Coordinator

presets/                               # MT5 .set presets (verified against Inputs.mqh in CI)
├─ FX_Live_Safe.set                    # Paused-start FX live-safe preset
├─ AMP_CME_MES_Live.set                # Paused-start CME MES + AMP Futures preset
├─ AMP_6B_Slow_ZT_Composite.set        # V2.4c Slow Lane ZT Composite (D_TOM_LS > A_CTA_DON55_B)
├─ AMP_6B_Slow_MGC_Trendline.set       # V2.4c Slow Lane MGC H4->H1 Trendline Breakout
├─ AMP_6B_Slow_M6E_Keltner.set         # V2.4c Slow Lane M6E D1 Keltner -> H1 Snapback
└─ AMP_6B_Fast_ZME_RTHOpen.set         # V2.4c Fast Lane ZME CBOT RTH Open Continuation (flat <= 12:55 CT)

python_framework/                      # Clean portable Python 6-Block SDK (1:1 mirror of SHATrade/Strategies/SixBlock)
├─ core/                               # data_loader.py, indicators.py, parity_sim.py, cpp/v2_3_parity_core.cpp
├─ blocks/                             # contracts.py, block1..block6, block3_edges/ (6 edges + template_edge.py)
├─ validation/                         # suite.py (reusable slippage/staggered/crisis/WF/MC harness)
├─ tests/                              # test_framework.py + test_python_mql5_parity.py
└─ pipeline.py                         # SixBlockPipeline & PortfolioRunner

tools/data_pipeline/                   # AMP MT5 export scripts & C++20 dataset builders (no raw CSVs in Git)
├─ mt5_export/                         # Export*.mq5, ProbeSpecs*.mq5, ListSyms.mq5, Import_SHAT_CustomSymbols.mq5
├─ dataset_builder/                    # build_dataset*.cpp + MANIFEST*.md
└─ build_tools.sh                      # Builds dataset tools + libv23parity.so

research/                              # Consolidated Phase 1-17 & V1.0-V2.4c research scripts, CSVs & reports

tests/                                 # Headless C++20 portability, E2E & realistic backtest runner
├─ run_e2e_backtest.py                 # Static gate (62 MQL5 files) + DAG + preset parity + -Wall -Wextra runner
├─ e2e_harness.cpp                     # E2E-1..118 stress/regression scenarios + 11 realistic backtests
├─ mql5_shim.hpp                       # Realistic MQL5/broker/netting/MTM/disk simulator (real MT5 PERIOD_* values)
└─ data/                               # Deterministic offline FX OHLC CSV fixtures
```

## Workspace & Include Graph

```mermaid
flowchart LR
    MAIN["Platform/MT5/Main.mq5"] --> MAINH["Platform/MT5/Main.mqh"]
    MAINH --> INP["Platform/MT5/Inputs.mqh"]
    MAINH --> AMT5["Platform/MT5/AdapterMT5.mqh"]
    MAINH --> CMT5["Platform/MT5/CoordinatorMT5.mqh"]
    MAINH --> AMP["Platform/MT5/Brokers/AMPFuturesBlock.mqh"]
    MAINH --> STRAT["Strategies/* (EMACross, SixBlock, Common)"]
    MAINH --> K["Core/Kernel (RuntimeKernel + Kernel.stateio, L5)"]
    STRAT --> CORE_S["Core/Shared, MarketPlatform, Signals"]
    AMT5 --> PORT["Core/Platform + Core/Shared/TSB.persistence"]
    CMT5 --> COORD["Core/Shared/TSB.coordinator"]
    AMP --> PORT
    AMP --> KTYPES["Core/Kernel/Kernel.types"]
    K --> L4["Core/Portfolio & PositionManager (L4)"]
    K --> L3["Core/Signals, Risk & Execution (L3)"]
    L3 -. Risk cached meta .-> L2
    K --> L2["Core/State & MarketPlatform (L2)"]
    K --> PORT
    K --> COORD
    K --> L0["Core/Shared (L0)"]
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [python_framework/README.md](python_framework/README.md), [tools/data_pipeline/README.md](tools/data_pipeline/README.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md) for details.
