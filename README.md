# MT5_EA — SHATrade v4.5 + Swappable 6-Block Platform

A modular, plug-and-play trading framework organized into **two strictly separated buckets** in MQL5 alongside a **1:1 mirrored Python 6-Block SDK (`python_framework/`)**, **AMP/CQG data-prep tools (`tools/data_pipeline/`)**, and **consolidated research history (`research/`)**:

- **Bucket 1 — Portable (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 APIs, types, enums, file I/O, `input` declarations, or AMP broker logic. Translate syntax only when moving to another platform/language.
- **Bucket 2 — Platform-Bound (`SHATrade/Platform/MT5/`):** Isolates all MT5 APIs, `<Trade/Trade.mqh>`, logging sinks, atomic file state storage (`CStateStoreMT5`), cross-chart exposure coordinator (`CCoordinatorMT5` using FNV-1a hashed RAM `GlobalVariables`), inputs (`145` non-group parameters: `100` shared + `10` `EMACross` + `35` `SixBlock`, defaulting to safe v4.5 behavior + 6 `presets/*.set`), EA lifecycle callbacks + duplicate-chart lock, and the optional toggleable **AMP Futures** block (`Brokers/AMPFuturesBlock.mqh`).
- **Python Research & Validation (`python_framework/`):** Portable 6-Block SDK with swappable ABCs for all 6 blocks, auto-compiling C++20 `libv23parity.so`, 6 built-in edges + `TemplateEdge`, reusable `validation/suite.py`, and bar-by-bar cross-language parity tests against the real MQL5 headers.
- **Data Pipeline (`tools/data_pipeline/`):** AMP MT5 history export/probe scripts (`mt5_export/`) and C++20 dataset builders (`dataset_builder/`) with `build_tools.sh`. Raw `17 GB` market CSVs and compiled binaries are excluded from Git.

## Architecture Overview

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Portable Framework (0 MT5/AMP leaks)"]
        STRAT["Strategies/ (EMACross, SixBlock Blocks 1-5, Common/MaxHoldExit & CompositeStrategy)"]
        CORE["Core/ L0-L5 (Shared incl. IAccountCoordinator -> PlatformContract -> State/Market -> Signals/Risk/OMS -> Portfolio/PM -> Kernel)"]
        STRAT --> CORE
    end
    subgraph B2["Bucket 2 — Platform-Bound Shell"]
        MT5["Platform/MT5/ (AdapterMT5 + CoordinatorMT5 + CStateStoreMT5 + Inputs + Main.mq5)"]
        AMP["Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional, INP_AMPEnable)"]
        AMP -. extends CPlatformAdapterDecorator .-> MT5
    end
    subgraph PY["Python Research SDK (1:1 Mirror)"]
        PYF["python_framework/ (Blocks 1-6 + libv23parity.so + validation/suite.py)"]
    end
    MT5 -. implements IPlatformAdapter, ILogSink, IStateStore, IAccountCoordinator .-> CORE
    PYF -. bar-by-bar parity test .-> STRAT
```

Start with **[SHATrade_Guide.md](SHATrade_Guide.md)** for a plain-English user & architect guide with diagrams. For full technical specs, see [SHATrade_Architecture.md](SHATrade_Architecture.md), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md), [python_framework/README.md](python_framework/README.md), [tools/data_pipeline/README.md](tools/data_pipeline/README.md), [research/README.md](research/README.md), and [SHATrade_BacktestData.md](SHATrade_BacktestData.md).

### Key Safety, 6-Block, Multi-Asset & Modularity Invariants
- **Strict DAG + Bucket 1 Portability Gate**: zero upward/cross-block includes, zero `Platform/` includes in `Core/` or `Strategies/`, zero MT5 APIs/structs/enums/I/O/`input`/AMP references inside Bucket 1 (enforced across all **62 MQL5 files**), plus automated preset parity across all **6 `presets/*.set`** files and `SHATrade_Guide.md` sync.
- **Swappable 6-Block Framework (`Strategies/SixBlock/` ↔ `python_framework/`)**: Every block sits behind a clean swappable interface (`IS6BWeather`, `IS6BEdge`, `IS6BTrigger`, `IS6BExitEngine`, `IAccountCoordinator` in MQL5; matching ABCs in Python) so the internal logic inside **any** block can evolve independently without rewriting the pipeline. Ships 6 starter edges (`A_CTA_DON55_B`, `A_TL_H4H1_B`, `B_DKELT15_B`, `C_D1_KELT_S5`, `D_TOM_LS`, `F3_CBOT_RTH_K10`) + `TemplateEdge`.
- **Netting-Safe Multi-Sleeve Combiner (`Strategies/Common/CompositeStrategy.mqh`)**: `CCompositeStrategy : IStrategy` supports `AGG_PRIORITY` (open trade holds; flat tie-break favors child 0), `AGG_ALL`, and `AGG_QUORUM` under a single magic number (`EXIT_ACTIVE_CHILD` / `EXIT_ANY`).
- **Opt-In V2.4c Block 6 Core Upgrades (Default-Off for 100% v4.5 Backward Compatibility)**:
  - **3-Zone Volatility Sizing (`SM_ThreeZone`)**: Zone 1 skip over single-trade cap, Zone 2 single contract, Zone 3 quiet-bar floor + optional nearest-integer rounding + single-pos margin cap.
  - **Soft Drawdown Brake (`HF_SoftBrakeActive`)**: `-8%` trigger / `-4%` recovery hysteresis persisted in `state/*.dat` (`SOFT_BRAKE_ACTIVE=0/1`), halving contract sizes uniformly (`max(1, floor(qty/2))`).
  - **Simultaneous 5-Cap Clamp-to-Fit & Cross-Chart Coordinator**: `TSB.coordinator.mqh` (`IAccountCoordinator`) + `CoordinatorMT5.mqh` (FNV-1a hashed `<= 25`-char RAM `GlobalVariables` refreshed on every cycle heartbeat and post-entry reconcile) feed `Portfolio_SelectIntents` to clamp quantity down across single-trade risk, total margin, combined open risk, same-direction USD FX risk, and Ag risk/count caps.
- **Preserved v4.5 Hardening**: Exit-before-Entry cycle order, crash-safe account-scoped persistence (`IStateStore` / `CStateStoreMT5`), `HF_TotalDDReached` & `HF_DailyDDReached`, realized entry slippage telemetry, `"HH:MM"` Globex/holiday/expiry schedules, optional Option A `AMPFuturesBlock.mqh`, Kill-switch risk-reducing SL moves, `INP_KernelClearLatches`, duplicate-chart lock, and `INVALID_FILL` fallback.

## Building in MetaEditor 5

1. Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Experts/SHATrade/` (all includes are relative).
2. Compile `SHATrade/Platform/MT5/Main.mq5` and the 7 scripts under `SHATrade/Scripts/` (**8 `.mq5` targets total**) in MetaEditor64 (**F7**).
3. Attach `Main.ex5` to a chart and load one of the 6 starter presets (`presets/FX_Live_Safe.set`, `presets/AMP_CME_MES_Live.set`, `presets/AMP_6B_Slow_ZT_Composite.set`, `presets/AMP_6B_Slow_MGC_Trendline.set`, `presets/AMP_6B_Slow_M6E_Keltner.set`, `presets/AMP_6B_Fast_ZME_RTHOpen.set`). All presets start paused (`INP_KernelStartPaused = true`).

## Verification & Research Commands

```bash
# 1. Full MQL5 static gate, 7 unit scripts, E2E-1..118 & 11 golden backtests
python3 tests/run_e2e_backtest.py

# 2. Portable Python 6-Block SDK self-test & cross-language Python <-> MQL5 parity test
python3 python_framework/tests/test_framework.py
python3 python_framework/tests/test_python_mql5_parity.py

# 3. Consolidated research engines self-tests
python3 research/scripts/mt5_parity_engine.py --selftest
python3 research/scripts/v2_3_6block_engine.py --selftest
python3 research/scripts/v2_4_6block_engine.py --selftest

# 4. Build C++20 dataset tools & libv23parity.so
bash tools/data_pipeline/build_tools.sh
```

## Validation Scripts (`SHATrade/Scripts/`)
All 7 scripts enforce `RequireSafeTestEnv` (refuse live accounts):
- `Test_Adapter_SymbolInfo.mq5` — adapter binding, `Bar[]`, math/time utils, magic isolation (`34` checks).
- `Test_Portfolio_TieBreak.mq5` — order validation, floor sizing, hedging, tie-break (`23` checks).
- `Test_PM_Trailing.mq5` — BE hop, trailing modes, StopLevel/FreezeLevel, re-arm (`25` checks).
- `Test_Reconcile.mq5` — reconcile diffs, deferred brackets, ErrorStorm, Daily DD, Kill (`26` checks).
- `Test_E2E_Integration.mq5` — 9-scenario integration test via `CEMACrossStrategy` (`22` checks).
- `Test_v42_Safety_MultiAsset_AMP.mq5` — persistence, Total DD, Globex schedules, futures sizing, AMP decorator (`21` checks).
- `Test_SixBlock_Architecture.mq5` — 6-Block built-in edges, mock block swapping across Weather/Edge/Trigger/Exit, `CCompositeStrategy` priority tie-break, 3-Zone sizing, Soft Brake hysteresis, `CoordinatorMT5`, and 5-cap clamp-to-fit.