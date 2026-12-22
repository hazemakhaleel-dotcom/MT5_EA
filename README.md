# MT5_EA — SHATrade v3

A modular, plug-and-play MetaTrader 5 Expert Advisor framework organized as a strict layered DAG of simple building blocks.

## Architecture Overview

```text
Layer 6  Main             Main.mq5 / Main.mqh (MT5 hooks & block wiring)
            |
Layer 5  Kernel           RuntimeKernel (loop, dual gates, OnTradeTransaction)
                          Logger (terminal + optional CSV breadcrumbs)
            |
Layer 4  Portfolio        Exposure caps & confidence tie-breaking
         PositionManager  Exit-first waterfall (Forced -> TTL -> Rearm -> Exit/Reverse -> BE/Trail)
            |
Layer 3  Signals          IEntrySignalBlock / IExitSignalBlock plug-in registries
         Risk             Directional SL/TP check, floor-to-step sizing, margin check
         Execution (OMS)  Single source of truth, retries, two-step brackets, reconcile
            |
Layer 2  State            Bitmask HealthFlag, daily DD%, error-storm, pause/kill
         MarketPlatform   Cached SymbolMeta, atomic TickInfo, session view
            |
Layer 1  Adapter          Sole <Trade/Trade.mqh> & MQL5 broker/account/symbol boundary
            |
Layer 0  Shared           Pure math (Floor/Round/EMA/ATR), IDs, enums, magic hashes
```

See [SHATrade_Architecture.txt](SHATrade_Architecture.txt) and [SHATrade_Interfaces.txt](SHATrade_Interfaces.txt) for full design invariants and API contracts.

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