# MT5_EA — SHATrade v4.0 (Two-Bucket Portable Architecture)

A modular, plug-and-play trading framework organized into **two strictly separated buckets** (currently implemented in MQL5 so it runs natively inside MT5 Strategy Tester & VPS):

- **Bucket 1 — Portable (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 APIs, types, enums, file I/O, or `input` declarations. Translate syntax only when moving to another platform/language.
- **Bucket 2 — Platform-Bound (`SHATrade/Platform/MT5/`):** Isolates all MT5 APIs, `<Trade/Trade.mqh>`, logging sinks, inputs, and EA lifecycle callbacks. Rewrite **only this folder** for NinjaTrader 8, cTrader, Python, or IBKR.

## Architecture Overview

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Portable Framework (0 MT5 leaks)"]
        STRAT["Strategies/ (Plug-and-Play IStrategy)"]
        CORE["Core/ L0-L5 (Shared -> PlatformContract -> State/Market -> Signals/Risk/OMS -> Portfolio/PM -> Kernel)"]
        STRAT --> CORE
    end
    subgraph B2["Bucket 2 — Platform-Bound Shell"]
        MT5["Platform/MT5/ (AdapterMT5.mqh + Inputs.mqh + Main.mq5)"]
    end
    MT5 -. implements IPlatformAdapter & ILogSink .-> CORE
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the **Cross-Platform Migration Guide** for MT5 → NinjaTrader / Python / cTrader), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md).

### Key Safety & Modularity Invariants
- **Strict DAG + Bucket 1 Portability Gate**: zero upward/cross-block includes, zero `Platform/` includes in `Core/` or `Strategies/`, zero MT5 APIs/structs/enums/I/O/`input` inside Bucket 1 (enforced by static analysis).
- **Exit before Entry** on every runtime cycle (skipped cleanly on invalid snapshots).
- **Kill-switch semantics**: new entries and modifications reject immediately with `RC_KILL_ACTIVE`, while flattening calls (`Exec_ClosePosition`, `Exec_CancelOrder`) remain allowed; `Kernel_ClearKill` explicitly clears Kill.
- **Safety latches**: `HF_ErrorStorm` latches across `State_RecordSuccess()` until restart or `Kernel_ResetErrorStorm()`; `HF_DailyDDReached` latches until server day rollover.
- **Connectivity vs AutoTrading**: `Platform_IsConnected()` gates OMS reconciliation; both `HF_Disconnected` and `HF_TradeDisabled` short-circuit broker-mutating `PM_Step` and Kill-flatten actions so offline states never trip `HF_ErrorStorm`.
- **Multi-chart & multi-strategy isolation**: `TSB_MAGIC_SPAN = 100` (`[base, base + 100)`) isolates charts; `IStrategy::BindMagicBase()` binds hashed per-strategy magics (with hash-collision warnings in `StrategyRegistry`) so Strategy A's exit never closes Strategy B's trade.
- **Bracket, trailing & reversal safety**: wrong-sided SL/TP rejects immediately; `StopLevel`-blocked brackets defer non-blockingly to `g_oms_deferred[]` (and unverified `BRK_FAILED` fills register unresolved entries bound on the next reconcile). Trailing validates `StopLevel` for both new SL and existing `pos.tp`. `TIMEOUT`/`CONNECTION` retries verify broker positions/orders before resending. Non-reversal exits suppress same-bar opposite re-entry; reversals support up to 8 concurrent signals (`PMStepResult.reverse_signals[8]`), skip unrelated entry scans on blocked bars, and enforce `enable_entry`/`min_strength`.
- **Conservative sizing, margin & DD**: floors lots to `lot_step`, rejects `margin_free <= 0`, projects pending order margin via `EntrySide`, enforces a fixed batch `max_margin_usage_pct` budget across multi-signal batches, and computes DD/Kill even when `equity <= 0.0` (with monotonic day rollover).
- **MT5 filling fallback**: `ORDER_FILLING_RETURN` is restricted to `EXCHANGE` execution; both `SendOrder` (market + pending) and `ClosePosition` fall back cleanly across `FOK`/`IOC`/`RETURN` on `INVALID_FILL`.

## Plug-and-Play Strategy Guide (`IStrategy`)

Create a self-contained folder under `SHATrade/Strategies/<MyStrategy>/` (Bucket 1 — zero MT5 imports), implement `IStrategy` (or standalone `IEntrySignalBlock` / `IExitSignalBlock`), include it in `SHATrade/Platform/MT5/Main.mqh`, and register it inside `OnInit()`:

```mql5
class CMyStrategy : public IStrategy
  {
public:
   string             Name()                      { return("MY_STRAT"); }
   void               BindMagicBase(const ulong b){ /* bind entry/exit magic */ }
   void               Reset()                     { /* called auto by Kernel_Init */ }
   IEntrySignalBlock *EntryBlock()                { return(GetPointer(m_entry)); }
   IExitSignalBlock  *ExitBlock()                 { return(GetPointer(m_exit)); }
  };

CMyStrategy g_my_strategy;
// Inside OnInit():
Signals_RegisterStrategy(GetPointer(g_my_strategy), TSB::MagicBase(cfg.magic_base));
```

Built-in strategies (Bucket 1):
- `Strategies/EMACross/EMACrossStrategy.mqh` — `CEMACrossStrategy` (`CEntryEMACross` + `CExitEMACross`, pure single-pass `TSB::CalcEMAPair`/`CalcATR` on `Bar[]`, shared `CBarDedupCache`).
- `Strategies/Common/MaxHoldExit.mqh` — `CExitMaxHoldBars` (trading-bar exit via `Market_BarsSince`, excludes weekend gaps).

## Building in MetaEditor 5

1. Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Experts/SHATrade/` (all includes are relative).
2. Open `SHATrade/Platform/MT5/Main.mq5` in MetaEditor 5 (verified on build 6416, `0 errors, 0 warnings`) and press **F7** (Compile).
3. Attach `Main.ex5` to a chart or run it in the **Strategy Tester**.
4. Input parameters live in `SHATrade/Platform/MT5/Inputs.mqh`.

## Running Validation Scripts

Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Scripts/SHATrade/`, compile, and drag any script in `Scripts/` onto a chart:
- `Test_Adapter_SymbolInfo.mq5` — `IPlatformAdapter`/MT5 binding, `Bar[]`, `MT5_To/FromTimeframe`, `TSB::PriceToPoints`, `CalcEMA`/`CalcEMAPair`, pure UTC `TSB::TimeISO`, magic isolation.
- `Test_Portfolio_TieBreak.mq5` — `OrderKind` validation, floor sizing, margin checks via `EntrySide`, `OrderInfo.side`, tie-break.
- `Test_PM_Trailing.mq5` — BE hop, trailing modes, throttle/rate-limit, `StopLevel` (SL + existing `pos.tp`), `FreezeLevel`, `PM_RearmBrackets`.
- `Test_Reconcile.mq5` — reconcile diffs, deferred brackets, `HF_ErrorStorm` latch, Daily DD, Kill-switch gating.
- `Test_E2E_Integration.mq5` — broker-safe 9-scenario integration test via `CEMACrossStrategy` and `Signals_RegisterStrategy`.

## Headless Portability, E2E Stress & Real-History Backtest Suite

```bash
python3 tests/run_e2e_backtest.py
```

Runs:
1. Strict DAG + **Hardened Bucket 1 Portability Static Gate** (blocks MT5 broker, series, indicator, UI, network, object, enum, I/O, or `input` leaks inside `Core/` or `Strategies/`).
2. All 5 `.mq5` validation scripts against `tests/mql5_shim.hpp` (with faithful oldest-first `CopyRates` + `as_series` indexing and chart-aware `PeriodSeconds`).
3. **33 E2E Kernel stress, regression & portability scenarios** (E2E-1..33), covering fault/chaos/recovery, P0/P1 regression proofs (offline PM short-circuit, `pos.tp` StopLevel, `BRK_FAILED` binding, fixed batch margin budget, `equity <= 0` DD/Kill, market+close `INVALID_FILL` fallback, same-bar retry queue, `TIMEOUT` dedup), plus:
   - **E2E-23:** Full Core lifecycle running on a swapped non-MT5 in-memory `CMockPlatformAdapter` + `CMockLogSink` (0 MT5 API calls).
   - **E2E-24:** Plug-and-play custom `IStrategy` hot-swap with automatic `Reset()` on `Kernel_Init`.
   - **E2E-25:** Multi-strategy coexistence (strength priority, isolated magics, exit ownership isolation).
4. **9 real historical FX backtests** across 5 timeframes (`M1`, `M1* CHAOS+RESTART`, `M15`, `H1`, `H1 BE+Reverse`, `H4`, `D1`, `GBPUSD H1`, `USDJPY H1`) using `tests/data/*.csv`.