# MT5_EA — SHATrade v4.2 (Two-Bucket Portable, Multi-Asset & AMP-Optional)

A modular, plug-and-play trading framework organized into **two strictly separated buckets** (currently implemented in MQL5 so it runs natively inside MT5 Strategy Tester & VPS), with configurable multi-asset support (Futures / Forex / Stocks) and an optional standalone broker block for **AMP Futures**:

- **Bucket 1 — Portable (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 APIs, types, enums, file I/O, `input` declarations, or AMP broker logic. Translate syntax only when moving to another platform/language.
- **Bucket 2 — Platform-Bound (`SHATrade/Platform/MT5/`):** Isolates all MT5 APIs, `<Trade/Trade.mqh>`, logging sinks, atomic file state storage (`CStateStoreMT5`), inputs, EA lifecycle callbacks, and the optional toggleable **AMP Futures** block (`Brokers/AMPFuturesBlock.mqh`). Rewrite **only this folder** for NinjaTrader 8, cTrader, Python, or IBKR.

## Architecture Overview

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Portable Framework (0 MT5/AMP leaks)"]
        STRAT["Strategies/ (Plug-and-Play IStrategy)"]
        CORE["Core/ L0-L5 (Shared -> PlatformContract -> State/Market -> Signals/Risk/OMS -> Portfolio/PM -> Kernel)"]
        STRAT --> CORE
    end
    subgraph B2["Bucket 2 — Platform-Bound Shell"]
        MT5["Platform/MT5/ (AdapterMT5.mqh + CStateStoreMT5 + Inputs.mqh + Main.mq5)"]
        AMP["Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional, INP_AMPEnable)"]
        AMP -. wraps IPlatformAdapter .-> MT5
    end
    MT5 -. implements IPlatformAdapter, ILogSink, IStateStore .-> CORE
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the **Cross-Platform Migration Guide** for MT5 → NinjaTrader / Python / cTrader), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md).

### Key Safety, Multi-Asset & Modularity Invariants
- **Strict DAG + Bucket 1 Portability Gate**: zero upward/cross-block includes, zero `Platform/` includes in `Core/` or `Strategies/`, zero MT5 APIs/structs/enums/I/O/`input`/AMP references inside Bucket 1 (enforced across all 44 MQL5 files).
- **Exit before Entry** on every runtime cycle (skipped cleanly on invalid snapshots).
- **Crash-safe state persistence (`IStateStore` / `CStateStoreMT5`)**: atomically saves (`state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`) and restores `day_start_equity`, `peak_equity`, latched `HF_DailyDDReached`/`HF_TotalDDReached`/`HF_ErrorStorm`, `kill_active`/`paused`, `PMPositionTrack[]`, and `DeferredBracket[]` across restarts (automatically disabled under `MQL_TESTER`).
- **Peak-equity Total DD & Portfolio Open Risk % cap**: `HF_TotalDDReached` latches across day rollovers until `Kernel_ResetTotalDD()` (with optional `kill_on_total_dd`). `portfolio_max_open_risk_pct` sums loss-side stop risk across open positions and pending orders (positions moved to break-even or better contribute `0.0` risk).
- **Realized entry slippage telemetry**: logs expected vs. filled price (`slippage_price`, `slippage_units`) on every market entry and tracks cumulative slippage / fill count in `Telemetry`.
- **Minute-precise schedules (`HH:MM`)**: Globex overnight sessions (`17:00 → 15:45`), separate entry cutoff vs. hard flatten time, daily exchange maintenance break (`16:00–17:00`), server-to-exchange timezone offset (`session_tz_offset_min`), and optional Friday-only weekend flatten (`flatten_friday_only`).
- **Configurable multi-asset engine**: `AssetClass` (`AC_Auto`, `AC_Forex`, `AC_Futures`, `AC_Stocks`), `DistanceUnitMode` (`DU_Auto`, `DU_Points`, `DU_Ticks`), `TriggerPriceMode` (`TPM_BidAsk`, `TPM_LastOrBidAsk`) using `tick.last`, contract expiration guard (`HF_ContractExpiring`, `XR_ContractExpiry`), whole-contract sizing (`require_integer_volume`), hard `max_volume_cap`, round-turn exchange/clearing cost in R:R & risk (`round_turn_cost_per_lot`), and `enforce_single_strategy_netting`.
- **Optional standalone AMP Futures block (`Brokers/AMPFuturesBlock.mqh`)**: disabled by default (`INP_AMPEnable = false`, zero overhead). When enabled, applies the AMP intraday margin cutoff preset (`15:30` entry cutoff / `15:45` flatten / `16:00–17:00` CME break), margin safety multiplier & per-contract floor, optional resting opposite Limit TP decorator (avoids AMP MT5's Market-If-Touched TP slippage, with scoped orphan cleanup and lifecycle sync), expiry guards, and `AMP_IsSyncCorrectionDeal`.
- **Kill-switch, offline & bracket safety**: `RC_KILL_ACTIVE` blocks risk additions/modifications while allowing flattening; `HF_Disconnected`/`HF_TradeDisabled` short-circuit broker-mutating `PM_Step`/Kill flatten; `TIMEOUT`/`CONNECTION` dedup checks live broker state before retrying; `BRK_DEFERRED`/`BRK_FAILED` track naked fills safely; `StopLevel` checks both new SL and existing `pos.tp`; `INVALID_FILL` falls back across `FOK`/`IOC`/`RETURN` (`RETURN` restricted to `EXCHANGE`).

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
3. Attach `Main.ex5` to a chart or run it in the **Strategy Tester** (disk persistence is auto-disabled under `MQL_TESTER`).
4. Input parameters live in `SHATrade/Platform/MT5/Inputs.mqh` (including the optional `Broker: AMP Futures (Optional)` group).

## Running Validation Scripts

Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Scripts/SHATrade/`, compile, and drag any script in `Scripts/` onto a chart:
- `Test_Adapter_SymbolInfo.mq5` — `IPlatformAdapter`/MT5 binding, `Bar[]`, `MT5_To/FromTimeframe`, `TSB::PriceToPoints`, `CalcEMA`/`CalcEMAPair`, pure UTC `TSB::TimeISO`, magic isolation.
- `Test_Portfolio_TieBreak.mq5` — `OrderKind` validation, `DU_Points` stop check, floor sizing, margin checks via `EntrySide`, `OrderInfo.side`, tie-break.
- `Test_PM_Trailing.mq5` — BE hop, trailing modes, throttle/rate-limit, `StopLevel` (SL + existing `pos.tp`), `FreezeLevel`, `PM_RearmBrackets`.
- `Test_Reconcile.mq5` — reconcile diffs, deferred brackets, `HF_ErrorStorm` latch, Daily DD, Kill-switch gating.
- `Test_E2E_Integration.mq5` — broker-safe 9-scenario integration test via `CEMACrossStrategy` and `Signals_RegisterStrategy`.

## Headless Portability, E2E Stress & Real-History Backtest Suite

```bash
python3 tests/run_e2e_backtest.py
```

Runs:
1. Strict DAG + **Hardened Bucket 1 Portability Static Gate** across all 44 MQL5 files (blocks MT5 broker, series, indicator, UI, network, object, enum, all `File*` I/O, `input`, and `AMP_*` leaks inside `Core/` or `Strategies/`).
2. All 5 `.mq5` validation scripts against `tests/mql5_shim.hpp` (`128/128` assertions passing).
3. **45 E2E Kernel stress, regression, persistence, multi-asset futures, AMP & portability scenarios** (E2E-1..45):
   - **E2E-23..25:** Non-MT5 mock adapter swap, custom `IStrategy` hot-swap, and multi-strategy coexistence.
   - **E2E-26..33:** Offline PM short-circuit, `pos.tp` StopLevel, `BRK_FAILED` binding, fixed batch margin budget, `equity <= 0` DD/Kill, `INVALID_FILL` fallback, same-bar retry queue, and `TIMEOUT` dedup.
   - **E2E-34..36:** Crash/restart persistence (`CMockStateStore` + atomic `CStateStoreMT5`), peak-equity Total DD + open-risk % cap (`BE = 0`), and realized entry slippage telemetry.
   - **E2E-37..39:** Minute-precise `HH:MM` Globex sessions/cutoff/break/TZ/Friday-only flatten, multi-asset `AssetClass`/`DU_Ticks`/integer sizing/RT-cost R:R/cap, contract expiry guard, `tick.last` + `TPM_LastOrBidAsk`, and single-strategy netting guard.
   - **E2E-40..42:** AMP Futures block OFF vs. ON preset/margin mult+floor, resting Limit TP full lifecycle + scoped orphan prune + `AMP_IsSyncCorrectionDeal`, and end-to-end CME `MES` simulation.
   - **E2E-43..45:** Adversarial P0/P1 hardening (closed-pos AMP TP guard, netting `POSITION_IDENTIFIER` mutation & volume-drift TP sync, `ClosePosition` cancel-failure guard, `SendResult.bracket_deferred` OMS handoff, offline track preservation & zero-equity DD guard, `start_paused`/`start_kill` input unlock, `tick_val <= 0`, `24h + daily_break` cutoff, `EXCHANGE` `DEAL_PRICE` fallback, SL-safe manual defer, unbounded open-risk cap, and `Kernel_Init` asset profile).
4. **9 real historical FX backtests** across 5 timeframes (`M1`, `M1* CHAOS+RESTART`, `M15`, `H1`, `H1 BE+Reverse`, `H4`, `D1`, `GBPUSD H1`, `USDJPY H1`) using `tests/data/*.csv` (`52,928` bars, `952` trades, `1,027` trail/SL edits, `0` errors).