# MT5_EA — SHATrade v3

A modular, plug-and-play MetaTrader 5 Expert Advisor framework organized as a strict layered DAG of simple building blocks.

## Architecture Overview

```mermaid
flowchart TD
    L6["Layer 6: Main (Main.mq5 / Main.mqh)"]
    L5["Layer 5: Kernel (RuntimeKernel & Logger)"]
    L4P["Layer 4: Portfolio (Caps, Hedge, Tie-Break)"]
    L4PM["Layer 4: PositionManager (Exit-First Waterfall)"]
    L3S["Layer 3: Signals (IEntrySignalBlock / IExitSignalBlock)"]
    L3R["Layer 3: Risk (Directional SL/TP, Floor Sizing)"]
    L3E["Layer 3: Execution / OMS (Retry, Brackets, Reconcile)"]
    L2ST["Layer 2: State (Bitmask Health, DD%, Pause/Kill)"]
    L2M["Layer 2: MarketPlatform (Cached Meta, Atomic Tick)"]
    L1["Layer 1: Adapter (Sole CTrade & MQL5 API Boundary)"]
    L0["Layer 0: Shared (Pure Math, IDs, Enums, Magic Hash)"]

    L6 --> L5
    L5 --> L4P
    L5 --> L4PM
    L5 --> L3S
    L5 --> L3R
    L5 --> L3E
    L4P --> L3E
    L4PM --> L3E
    L4PM --> L3S
    L3S --> L2M
    L3R --> L1
    L3E --> L2M
    L3E --> L2ST
    L3E --> L1
    L2M --> L1
    L1 --> L0
    L2ST --> L0
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), and [SHATrade/Main/README.md](SHATrade/Main/README.md) for full design invariants, diagrams, and API contracts.

### Key Safety Invariants
- **Exit before Entry** on every runtime cycle.
- **Kill-switch semantics**: new entries and modifications (`Exec_PlaceEntry`, `Exec_AttachOrModify`) reject immediately with `RC_KILL_ACTIVE`, while flattening calls (`Exec_ClosePosition`, `Exec_CancelOrder`) are always allowed.
- **Safety latches**: `HF_ErrorStorm` latches until EA restart/manual reset; `HF_DailyDDReached` uses start-of-day equity and latches until the next server day rollover.
- **Reversal safety**: Position Manager closes and reconciles first, then returns `reverse_signal` to Kernel so reversals pass through Entry gates, Risk sizing, and Portfolio limits (deduplicated against same-bar entry signals).
- **Broker isolation**: only `AdapterMQL5.mqh` talks to `<Trade/Trade.mqh>` or MQL5 platform APIs; magic filtering isolates SHATrade trades from manual positions and other EAs.
- **Conservative sizing**: `Risk_BuildOrderWithMeta` floors lots to `lot_step` and validates SL/TP direction and margin.
- **Plugin lifetime**: `Signals_ClearEntries()` and `Signals_ClearExits()` only clear pointer lists and do not `delete` objects — plugins should be automatic/global or caller-owned.

## Plug-and-Play Guide

Implement `IEntrySignalBlock` (or `IExitSignalBlock`) and register it inside `OnInit()` in `SHATrade/Main/Main.mq5`:

```mql5
class CMyEntry : public IEntrySignalBlock
  {
public:
   string Name()         { return("MyEntry"); }
   int    RequiredBars() { return(50); }
   bool   Evaluate(const string symbol,
                   const ENUM_TIMEFRAMES tf,
                   const MarketSnapshot &mkt,
                   const MqlRates &rates[],
                   EntrySignal &out_sig)
     {
      out_sig.Reset();
      // Inspect closed bars rates[1], rates[2], ...
      return(false);
     }
  };

CMyEntry g_my_entry;

// Inside OnInit(), before Kernel_Init():
Signals_RegisterEntry(GetPointer(g_my_entry));
```

Built-in default blocks registered in `Main.mq5`:
- `CEntryEMACross` — pure `TSB::CalcEMA` / `TSB::CalcATR` crossover on closed bars (`rates[1]`, `rates[2]`).
- `CExitEMACross` — exits on opposite crossover (optionally emits `XR_Reverse`).
- `CExitMaxHoldBars` — time-based exit after `INP_ExitMaxHoldBars`.

Trailing policies are selected with `INP_PMTrailMode` (`PM_TRAIL_NONE`, `PM_TRAIL_BE_ONLY`, `PM_TRAIL_FIXED`, `PM_TRAIL_ATR`, `PM_TRAIL_PERCENT`).

## Building in MetaEditor 5

1. Copy or symlink the `SHATrade/` folder into `<MT5 Data Folder>/MQL5/Experts/SHATrade` (or place `Include/TradingBlocks` under `MQL5/Include` and adjust relative paths if desired — by default all includes are relative to `SHATrade/`).
2. Open `SHATrade/Main/Main.mq5` in MetaEditor 5 (build 5260+) and press **F7** (Compile).
3. Attach `Main.ex5` to a chart or run it in the **Strategy Tester**.
4. Input parameters are grouped by block (`Kernel & Runtime`, `Market Data & Session`, `State & Safety Limits`, `Entry Signals (EMA Cross)`, `Exit Signals`, `Risk Management`, `Portfolio Constraints`, `Execution / OMS`, `Position Manager & Trailing`).

## Running Validation Scripts

Compile and run each script under `SHATrade/Scripts/` in MetaTrader 5 (drag onto a chart):
- `Test_Adapter_SymbolInfo.mq5` — validates symbol metadata, tick, spread, account mode, and rates copy.
- `Test_Portfolio_TieBreak.mq5` — validates risk sizing (flooring, SL/TP direction, RR, min stop) and portfolio confidence tie-breaking.
- `Test_PM_Trailing.mq5` — validates BE hop, Fixed/ATR/Percent trailing, tighten-only, throttle, rate limit, StopLevel, FreezeLevel, and spread skips.
- `Test_Reconcile.mq5` — validates position/order reconciliation diffs, deferred bracket preservation, bitmask health flags, and Kill-switch gating.

Each script prints assertion counts and ends with `PASS` or `FAIL`.