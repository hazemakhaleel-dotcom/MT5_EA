# MT5_EA — SHATrade v3.2

A modular, plug-and-play MetaTrader 5 Expert Advisor framework organized as a **strict layered DAG** of simple, input-free building blocks.

## Architecture Overview

```mermaid
flowchart TD
    L6["Layer 6: Main (Main.mq5 / Main.mqh / Inputs.mqh)"]
    L5["Layer 5: Kernel (RuntimeKernel)"]
    L4P["Layer 4: Portfolio (Caps, Hedge, Tie-Break)"]
    L4PM["Layer 4: PositionManager (Exit-First Waterfall)"]
    L3S["Layer 3: Signals (IEntrySignalBlock / IExitSignalBlock)"]
    L3R["Layer 3: Risk (Directional SL/TP, Floor Sizing, Margin)"]
    L3E["Layer 3: Execution / OMS (Retry, Brackets, Reconcile)"]
    L2ST["Layer 2: State (Bitmask Health, DD%, ErrorStorm, Kill)"]
    L2M["Layer 2: MarketPlatform (Cached Meta/Session, Bar Helpers)"]
    L1["Layer 1: Adapter (Sole CTrade & MQL5 API Boundary)"]
    L0["Layer 0: Shared (TSB.ids / math / util / logger / types)"]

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
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), and [SHATrade/Main/README.md](SHATrade/Main/README.md) for full design invariants, diagrams, and API contracts.

### Key Safety Invariants
- **Strict downward DAG**: zero upward includes, zero cross-block peer includes, zero `*.inputs.mqh` inside `TradingBlocks/` (all EA inputs live in `SHATrade/Main/Inputs.mqh`).
- **Exit before Entry** on every runtime cycle (skipped cleanly on transient snapshot failure so stale/empty snapshots never trigger false liquidations).
- **Kill-switch semantics**: new entries and modifications (`Exec_PlaceEntry`, `Exec_AttachOrModify`) reject immediately with `RC_KILL_ACTIVE`, while flattening calls (`Exec_ClosePosition`, `Exec_CancelOrder`) remain allowed; `Kernel_ClearKill` explicitly clears Kill.
- **Safety latches**: `HF_ErrorStorm` latches strictly across `State_RecordSuccess()` until restart or `Kernel_ResetErrorStorm()`; `HF_DailyDDReached` uses start-of-day equity and latches until next server day rollover.
- **Connectivity vs AutoTrading**: `Adapter_IsTerminalConnected()` gates OMS reconciliation while `Adapter_IsTradeAllowed()` sets `HF_TradeDisabled` without breaking reconcile or spamming logs.
- **Multi-chart magic isolation**: `TSB_MAGIC_SPAN = 100` (`[base, base + 100)`) so `900000`, `900100`, `900200` never collide; `Adapter_PositionCloseByTicket` stamps the position's magic onto closing deals and `OnTradeTransaction` falls back to opening deal ownership via `DEAL_POSITION_ID` for manual closes (`magic = 0`).
- **Bracket & reversal safety**: wrong-sided SL/TP rejects immediately (`BRACKET_WRONG_SIDE`); `StopLevel`-blocked brackets defer to a separate OMS registry (no zeroed skeleton rows) with throttled re-arming and SL-breach emergency exit. Non-reversal exits suppress same-bar opposite re-entry; reversals compute fresh post-close SL/TP geometry from ATR distances and re-enter the full Risk/Portfolio pipeline.
- **Conservative sizing & margin**: `Risk_BuildOrderWithMeta` floors lots to `lot_step`, rejects `margin_free <= 0`, projects pending order margin via `BUY`/`SELL`, and deducts cumulative margin across multiple intents.
- **NETTING safety**: `allow_hedging_symbol` is always gated on `mkt.account_mode == AM_Hedging`.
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

// Inside OnInit(), before Kernel_Init(cfg):
Signals_RegisterEntry(GetPointer(g_my_entry));
```

Built-in default blocks configured and registered in `Main.mq5`:
- `CEntryEMACross` — pure `TSB::CalcEMA` / `TSB::CalcATR` crossover on closed bars (`rates[1]`, `rates[2]`), keyed per `symbol|tf`, applies its own `min_strength`.
- `CExitEMACross` — opposite crossover exit bound to `owned_magic` (emits `XR_Signal` or `XR_Reverse` with ATR distances).
- `CExitMaxHoldBars` — trading-bar exit via `Market_BarsSince` (excludes weekends/holidays, falls back to period math only if unavailable).

Trailing policies are selected with `INP_PMTrailMode` (`PM_TRAIL_NONE`, `PM_TRAIL_BE_ONLY`, `PM_TRAIL_FIXED`, `PM_TRAIL_ATR`, `PM_TRAIL_PERCENT`).

## Building in MetaEditor 5

1. Copy or symlink `SHATrade/Main/` and `SHATrade/Include/` into `<MT5 Data Folder>/MQL5/Experts/SHATrade/` (all includes are relative to `SHATrade/`).
2. Open `Main/Main.mq5` in MetaEditor 5 (verified on build 6416, `0 errors, 0 warnings`) and press **F7** (Compile).
3. Attach `Main.ex5` to a chart or run it in the **Strategy Tester**.
4. Input parameters live in `SHATrade/Main/Inputs.mqh`, ordered logically starting with `Kernel & Runtime`.

## Running Validation Scripts

MT5 requires `OnStart()` scripts to live under `MQL5/Scripts/` (not `MQL5/Experts/`). Copy or symlink `SHATrade/Scripts/` and `SHATrade/Include/` into `<MT5 Data Folder>/MQL5/Scripts/SHATrade/`, compile, and drag onto a chart:
- `Test_Adapter_SymbolInfo.mq5` — validates symbol metadata, tick, spread, account mode, connectivity/trade-allowed split, `BarTime`/`BarsSince`, rates copy, and `TSB_MAGIC_SPAN = 100` isolation.
- `Test_Portfolio_TieBreak.mq5` — validates strict order-type/side pairing, risk sizing (flooring, SL/TP direction, RR, min stop), broker-agnostic margin checks (`_Symbol`), strength-first cumulative margin deduction, `BUY_STOP_LIMIT`, and portfolio tie-breaking.
- `Test_PM_Trailing.mq5` — validates BE hop (`min_move_pts` exemption, `be_applied`), Fixed/ATR/Percent trailing, tighten-only, throttle, rate limit, `StopLevel` vs `FreezeLevel`, `Exec_CheckBracketGeometry`, and throttled `PM_RearmBrackets` / SL-breach / TP-surpass SL-only protection.
- `Test_Reconcile.mq5` — validates dynamic-array reconcile diffs, skeleton-free deferred bracket registry, NETTING pre-existing SL/TP preservation, `1e-8` tolerance & manual override, strict `HF_ErrorStorm` latch, `DailyDD` kill escalation, and Kill-switch gating with `ULONG_MAX` sentinel tickets.
- `Test_E2E_Integration.mq5` — broker-safe 9-scenario integration test covering `Kernel_Init`/`Tick`, `once_per_bar`, reversal vs non-reversal exit, deferred brackets, stale-tick PM safety, `PositionModify` closed-ticket guard, `ErrorStorm` latch/reset, `DailyDD`→Kill recovery, mid-bar `BarsSince`, and Portfolio tie-break.

Each script prints assertion counts and ends with `PASS` or `FAIL`.

## Headless E2E & Real-History Backtest Suite

Run the self-contained C++20 verification & real historical FX backtest runner (no MT5 terminal needed):

```bash
python3 tests/run_e2e_backtest.py
```

This runs strict DAG/MQL5 static checks, compiles and executes all 5 `.mq5` test scripts against a lightweight MQL5 simulator (`tests/mql5_shim.hpp`), executes 22 end-to-end Kernel stress scenarios (including Kill, ErrorStorm latching/reset, transient `REQUOTE`/`TIMEOUT` retries, `DONE_PARTIAL` fills and partial-close retries, disconnects/AutoTrading-disabled/latency/spread gates, custom overnight session flattening & snapshot-fail safety, full deferred-bracket defer/freeze/re-arm/exhausted-retry lifecycle, Pause trailing, multi-chart magic isolation, lookback starvation immunity, failed deal-lookup dirty marking, and a 500-cycle deterministic chaos stress run), and backtests the full `RuntimeKernel` pipeline across 5 timeframes (`M1`, `M15`, `H1`, `H4`, `D1`) including an `M1` chaos+restart stress run (`tests/data/EURUSD_{M1,M15,H1,H4,D1}.csv`, `GBPUSD_H1.csv`, `USDJPY_H1.csv`).