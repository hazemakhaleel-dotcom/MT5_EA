# MT5_EA — SHATrade v4.6.5 (Two-Bucket Platform-Isolated, Pre-Live Hardened, Multi-Asset & AMP-Optional)

A modular, plug-and-play trading framework organized into **two strictly separated buckets** (currently implemented in MQL5 so it runs natively inside MT5 Strategy Tester & VPS), with configurable multi-asset support (Futures / Forex / Stocks) and an optional standalone broker block for **AMP Futures**:

- **Bucket 1 — Platform-Isolated (`SHATrade/Core/` + `SHATrade/Strategies/`):** Zero MT5 API calls, `<Trade/Trade.mqh>`, `ENUM_*`, file I/O, `input` declarations, or AMP broker logic. Domain types use MQL5 primitives (`datetime`, `ulong`, magic/comment identity, attached SL/TP), isolating all broker/API coupling behind `IPlatformAdapter`.
- **Bucket 2 — Platform-Bound (`SHATrade/Platform/MT5/`):** Isolates all MT5 APIs, `<Trade/Trade.mqh>`, logging sinks, atomic file state storage (`CStateStoreMT5`), inputs (`98` non-group parameters), EA lifecycle callbacks, and the optional toggleable **AMP Futures** block (`Brokers/AMPFuturesBlock.mqh`). Rewrite **only this folder** for NinjaTrader 8, cTrader, Python, or IBKR.

## Architecture Overview

```mermaid
flowchart TB
    subgraph B1["Bucket 1 — Platform-Isolated Framework (0 MT5/AMP leaks)"]
        STRAT["Strategies/ (Plug-and-Play IStrategy)"]
        CORE["Core/ L0-L5 (Shared -> PlatformContract -> State/Market -> SignalRegistry/Risk/OMS -> Portfolio/PM -> Kernel + Kernel.stateio)"]
        STRAT --> CORE
    end
    subgraph B2["Bucket 2 — Platform-Bound Shell"]
        MT5["Platform/MT5/ (AdapterMT5.mqh + CStateStoreMT5 + Inputs.mqh + Main.mq5)"]
        AMP["Platform/MT5/Brokers/AMPFuturesBlock.mqh (Optional, INP_AMPEnable)"]
        AMP -. extends CPlatformAdapterDecorator .-> MT5
    end
    MT5 -. implements IPlatformAdapter, ILogSink, IStateStore .-> CORE
```

See [SHATrade_Architecture.md](SHATrade_Architecture.md) (including the **Cross-Platform Migration Guide** for MT5 → NinjaTrader / Python / cTrader), [SHATrade_Interfaces.md](SHATrade_Interfaces.md), [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md), and [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md).

### Key Safety, Optimization, Multi-Asset & Modularity Invariants
- **Strict DAG + Bucket 1 Portability Gate**: zero upward/cross-block includes, zero `Platform/` includes in `Core/` or `Strategies/`, zero MT5 APIs/structs/enums/I/O/`input`/AMP references inside Bucket 1 (enforced across all **43 MQL5 files**).
- **Lean, consolidated contracts & v4.4 hot-path optimizations**: `IPlatformAdapter` (30 methods, incl. `LastReadOk()`, `GetAccountIdentity()`, `MaintainBroker()`, `ClearBrokerHalt()`) + reusable `CPlatformAdapterDecorator`; 3 single-consumer `.types.mqh` headers folded into their sole parents (`PlatformContract.mqh`, `Portfolio.mqh`, `EMACrossStrategy.mqh`); dirty-gated persistence in `Kernel.stateio.mqh` driven by revision counters (`State_PersistRev`, `PM_TracksRev`, `Exec_DeferredRev`); 1-min `AdapterMT5::IsSessionOpen` cache + lazy `AMP::CanMutateSymbol`; cross-tick `bar[0]` incremental `Market_GetBars` cache + per-cycle `bar0` timestamp cache; cached `SymbolMeta` in `Risk_BuildOrder` (strictly downward L3 → L2 edge); precomputed `*_min` schedule bounds + validated `Market_ParseHHMM`; zero-copy `State_*` getters; flat `Exec_Reconcile` fast-path; reusable `CTrade m_trade` member + single `SYMBOL_TRADE_EXEMODE` read; typed zero-allocation `CBarDedupCache`; deduplicated OMS slippage/recovery/poll helpers and AMP `FindPositionByKey`/`MakeTPDeferred` helpers.
- **Exit before Entry** on every runtime cycle (skipped cleanly on invalid snapshots; strategy exits remain active even while a deferred bracket waits on `StopLevel`).
- **Crash-safe state persistence (`IStateStore` / `CStateStoreMT5`)**: atomically saves (`state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`) and restores `day_start_equity`, `peak_equity`, latched `HF_DailyDDReached`/`HF_TotalDDReached`/`HF_ErrorStorm`, `kill_active`/`paused` (loaded before `start_paused`/`start_kill` input overrides so real safety latches are never clobbered), `PMPositionTrack[]`, and `DeferredBracket[]` across restarts (automatically disabled under `MQL_TESTER`).
- **Peak-equity Total DD & Portfolio Open Risk % cap**: `HF_TotalDDReached` latches across day rollovers until `Kernel_ResetTotalDD()` (with optional `kill_on_total_dd`); daily DD rollovers align to `session_tz_offset_min`. Both daily and total DD track account-wide raw equity (including external cashflows/manual trades on the same account). `portfolio_max_open_risk_pct` sums loss-side stop risk across open positions and pending orders (positions at break-even or better contribute `0.0`; any open position or pending order without a stop blocks new entries with `UNBOUNDED_OPEN_RISK`).
- **Realized entry slippage telemetry**: logs expected vs. filled price (`slippage_price`, `slippage_units`) on every market entry (including async `TRADE_RETCODE_PLACED` fills verified via `SendResult.bracket_deferred`), skips bogus slippage on recovered netting adds, and tracks cumulative slippage / fill count in `Telemetry`.
- **Minute-precise `"HH:MM"` schedules**: inputs collapsed to `6` `"HH:MM"` Market strings and `8` AMP inputs (`98` total non-group inputs incl. `INP_InstanceId` and 4 nonce-gated recovery inputs, down from `105`), parsed and bounds-checked by `Market_ParseHHMM` into precomputed `*_min` fields for Globex overnight sessions (`17:00 → 15:45`), separate entry cutoff vs. hard flatten time (with misconfigured-cutoff wrap guard), daily exchange maintenance break (`16:00–17:00`), server-to-exchange timezone offset (`session_tz_offset_min`), and optional Friday-only weekend flatten (`flatten_friday_only`).
- **Configurable multi-asset engine**: `AssetClass` (`AC_Auto`, `AC_Forex`, `AC_Futures`, `AC_Stocks`), `DistanceUnitMode` (`DU_Auto`, `DU_Points`, `DU_Ticks`), `TriggerPriceMode` (`TPM_BidAsk`, `TPM_LastOrBidAsk`) using `tick.last`, contract expiration guard (`HF_ContractExpiring`, `XR_ContractExpiry`), whole-contract sizing (`require_integer_volume`), hard `max_volume_cap`, round-turn exchange/clearing cost in R:R & risk (`round_turn_cost_per_lot`), and `enforce_single_strategy_netting`.
- **Optional standalone AMP Futures block (`Brokers/AMPFuturesBlock.mqh`)**: disabled by default (`INP_AMPEnable = false`, zero overhead). Inherits `CPlatformAdapterDecorator` (overriding 10 methods), applies the AMP intraday margin cutoff preset (`15:30` entry cutoff / `15:45` flatten / `16:00–17:00` CME break, preserving explicit non-zero user expiry overrides), margin safety multiplier & per-contract floor, optional resting opposite Limit TP decorator (with duplicate-TP dedup, flipped-side cancel-only, Kill/session guards, lazy `CanMutateSymbol`, and scoped orphan pruning), expiry guards, and `AMP_IsSyncCorrectionDeal`.
- **Kill-switch, offline & bracket safety**: `RC_KILL_ACTIVE` blocks risk additions/modifications while allowing flattening; closed-session & offline states suppress Kill/`HF_ErrorStorm` broker spam; `Exec_ClosePosition` tracks `PositionKey` across NETTING partial-close ticket mutations; unresolved `BRK_FAILED` brackets bind only to newly opened positions or cached positions with `sl <= 0 && tp <= 0`; `INVALID_FILL` falls back across `FOK`/`IOC`/`RETURN` (`RETURN` restricted to pending orders or `EXCHANGE` execution).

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
- `Strategies/EMACross/EMACrossStrategy.mqh` — `CEMACrossStrategy` (`EMACrossConfig` inlined; `CEntryEMACross` + `CExitEMACross`, shared `EMACross_EvalCross` with single-pass `TSB::CalcEMAPair`/`CalcATR` on `Bar[]`, and typed zero-alloc `CBarDedupCache`).
- `Strategies/Common/MaxHoldExit.mqh` — `CExitMaxHoldBars` (trading-bar exit via `Market_BarsSince`, excludes weekend gaps).

## Building in MetaEditor 5

1. Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Experts/SHATrade/` (all includes are relative).
2. Open `SHATrade/Platform/MT5/Main.mq5` in MetaEditor 5 (last locally verified on build 6416 at v3.2 across all 7 `.mq5` targets: `0 errors, 0 warnings`; v4.6.5 requires native MetaEditor64 verification before live deployment; CI runs C++ harness + awaits GitHub Actions `mql5-compile`) and press **F7** (Compile).
3. Attach `Main.ex5` to a chart or run it in the **Strategy Tester** (disk persistence is auto-disabled under `MQL_TESTER`).
4. Input parameters live in `SHATrade/Platform/MT5/Inputs.mqh` (`98` non-group inputs, including `"HH:MM"` schedule strings, one-shot operator recovery inputs, and the optional `Broker: AMP Futures (Optional)` group).

## Running Validation Scripts

Copy or symlink `SHATrade/` into `<MT5 Data Folder>/MQL5/Scripts/SHATrade/`, compile, and drag any script in `Scripts/` onto a chart:
- `Test_Adapter_SymbolInfo.mq5` — `IPlatformAdapter`/MT5 binding, `Bar[]`, `MT5_To/FromTimeframe`, `TSB::PriceToPoints`, `CalcEMA`/`CalcEMAPair`, pure UTC `TSB::TimeISO`, magic isolation (`34` checks).
- `Test_Portfolio_TieBreak.mq5` — `OrderKind` validation, `DU_Points` stop check, floor sizing, margin checks via `EntrySide`, pending-order directional hedging, tie-break (`23` checks).
- `Test_PM_Trailing.mq5` — BE hop, trailing modes, throttle/rate-limit, `StopLevel` (SL + existing `pos.tp`), `FreezeLevel`, `PM_RearmBrackets` (`25` checks).
- `Test_Reconcile.mq5` — reconcile diffs, deferred brackets, netting ticket mutation, multi-position `BRK_FAILED` binding, `HF_ErrorStorm` latch, Daily DD, Kill-switch gating (`26` checks).
- `Test_E2E_Integration.mq5` — broker-safe 9-scenario integration test via `CEMACrossStrategy` and `Signals_RegisterStrategy` (`22` checks).
- `Test_v42_Safety_MultiAsset_AMP.mq5` — live-chart-safe verification of `CStateStoreMT5`, `HF_TotalDDReached`/`Kernel_ResetTotalDD`, pending `UNBOUNDED_OPEN_RISK`, `enforce_single_strategy_netting`, Globex `*_min` schedules/breaks/cutoff-wrap/expiry, `Market_ParseHHMM`, futures integer sizing + RT-cost R:R, `AMP_ApplyConfig` expiry override preservation, zero-copy `State_*` getters, and AMP helpers (`20` checks).

## Headless Portability, E2E Stress & Realistic Backtest Suite

```bash
python3 tests/run_e2e_backtest.py
```

Runs:
1. Strict DAG + **Hardened Bucket 1 Portability Static Gate** across all **43 MQL5 files** (blocks MT5 broker, series, indicator, symbol/history/book, UI, network, object, timer, enum, all `File*`/`Folder*` I/O, `input`, and `AMP_*` leaks inside `Core/` or `Strategies/`).
2. All **6 `.mq5` validation scripts** against `tests/mql5_shim.hpp` (`150/150` assertions passing).
3. **164 E2E Kernel stress, regression, persistence, optimization, futures, AMP & platform-isolation scenarios** (E2E-1..164; `382` total assertions across all 7 binaries with exact zero-slack minimum check-count gate, 98/98 `ResetEnv()` name+value parity gate, and Net/PF-floored golden regression bands across all 11 backtests — note: FX fixtures are unoptimized strategy stress tests validating OMS/trail/DD resilience rather than alpha; live presets in `presets/`, security policy in `SECURITY.md`, release notes in `CHANGELOG.md`, MIT `LICENSE`):
   - **E2E-23..25:** Non-MT5 mock adapter swap, custom `IStrategy` hot-swap, and multi-strategy coexistence.
   - **E2E-26..33:** Offline PM short-circuit, `pos.tp` StopLevel, `BRK_FAILED` binding, fixed batch margin budget, `equity <= 0` DD/Kill, `INVALID_FILL` fallback, same-bar retry queue, and `TIMEOUT` dedup.
   - **E2E-34..36:** Crash/restart persistence (`CMockStateStore` + atomic `CStateStoreMT5`), peak-equity Total DD + open-risk % cap (`BE = 0`), and realized entry slippage telemetry.
   - **E2E-37..39:** Minute-precise `*_min` Globex sessions/cutoff/break/TZ/Friday-only flatten, multi-asset `AssetClass`/`DU_Ticks`/integer sizing/RT-cost R:R/cap, contract expiry guard, `tick.last` + `TPM_LastOrBidAsk`, and single-strategy netting guard.
   - **E2E-40..45:** AMP Futures block OFF vs. ON preset/margin mult+floor, resting Limit TP full lifecycle + scoped orphan prune + `AMP_IsSyncCorrectionDeal`, CME `MES` sim, and v4.2 adversarial hardening.
   - **E2E-46..55:** v4.3 realistic & adversarial regressions (NETTING partial-close ticket mutation, HEDGING 2-pos `BRK_FAILED` isolation, AMP duplicate/flipped-side/Kill TP & partial/full Limit TP fill + `DEAL_FEE`, persisted Total DD Kill across `start_kill` toggle, AMP TP-only profit deferral without emergency close, multi-strategy partial retry without double-entry, async `PLACED` fill poll + cutoff wrap + TZ-aligned Daily DD + `MARKET` no-`RETURN`, closed-session Kill quiet + pending `UNBOUNDED_OPEN_RISK` + deferred exit pass-through + 256-deal ring dedup, MTM unrealized DD Kill + intraday→maintenance margin jump, and multi-symbol `MES`+`MNQ` risk cap + real-disk atomic `.dat`/`.tmp` recovery & CSV logger flush).
   - **E2E-56..61:** v4.4 optimization, simplification & review-hardening regressions (dirty-gated `Kernel.stateio.mqh` with `0` serializations over 50 steady ticks + BE/peak/defer/DD persist; 1-min `IsSessionOpen` cache & lazy `AMP::CanMutateSymbol`; cross-tick `bar[0]` incremental `Market_GetBars` cache `<250` bars vs `3,500` + new-bar reload exit; cached `Risk_BuildOrder` meta + `Market_ParseHHMM` bounds validation + zero-copy `State_*` getters + flat `Exec_Reconcile` fast-path + reusable `CTrade m_trade`; `"HH:MM"` input wiring + `AMP_ApplyConfig` expiry override + typed `CBarDedupCache` slot isolation + OMS slippage & AMP `MakeTPDeferred`/`FindPositionByKey` helpers; review fixes for `Market_ParseHHMM` overflow/space rejection, `Market_BarTime`/`Market_GetBars` reload, `IsStopped()` guards, AMP magic/not-profit-side/vanished-TP guards, `END=1` trailer + rev sync, stale-tick session/expiry flatten, closed-session TTL cancel suppression, per-symbol forced-exit backoff, TP-only deferral clear, `Exec_ClosePosition` flip guard, flat `ReconcileReport.notes`, and transient `equity==0 && balance>0` guard).
4. **11 realistic 4-tick OHLC (`O -> L/H -> H/L -> C`) + Netting + MTM + Stop-Slippage backtests**:
   - **9 deterministic offline FX backtests** across 5 timeframes (`M1`, `M1* CHAOS+RESTART`, `M15`, `H1`, `H1 BE+Reverse`, `H4`, `D1`, `GBPUSD H1`, `USDJPY H1`) using deterministic offline OHLC fixtures in `tests/data/*.csv`.
   - **2 CME Globex `MES` M15 AMP + Resting Limit TP backtests** (`MES M15 AMP+RestingTP` & `MES M15 AMP CHAOS+RESTART` with real-disk persistence, intraday→maintenance margin jump, CQG sync deals, partial Limit TP fills, and contract expiry).
   - **Totals:** `55,705` bars processed, `1,014` trades executed, `1,239` trail/SL edits, `37` resting Limit TP fills, `0` break/expiry breaches, `0` orphan TP orders, `0` errors (with golden MES regression band enforced).
## Operational Risk Boundaries & Pre-Live Checklist

- **Core `Reset()` vs. `Inputs.mqh` / `presets/*.set`**: Core struct `Reset()` defaults (`KernelConfig`, `StateConfig`) are intentionally permissive for programmatic unit tests; live deployments MUST use `SHATrade/Platform/MT5/Inputs.mqh` (which defaults `INP_KernelStartPaused = true`) and the provided `presets/*.set` files.
- **Residual MT5 / AMP Resting-TP TOCTOU Risk**: On MT5 netting futures accounts with `INP_AMPUseRestingLimitTP = true`, MT5 lacks native exchange-side OCO linking between a position and a separate resting limit order. If the parent closes in the millisecond window before `MaintainBroker` / `OnTradeTransaction` cancels the resting limit TP, it can fill and open an opposite position (mitigated by pre-close cancel, post-send recheck, and `m_reverse_suspect_halt` emergency Kill, cleared via `Kernel_ClearKill()`). **Demo Drill:** Before live capital on AMP/CQG, verify `OnInit`/`OnDeinit` TP sweep, simulated stop-out + orphan TP cancel, and `Kernel_ClearKill()` recovery on a paper account.
- **Account Withdrawals & Total DD Latch**: Large withdrawals without trading can trigger `HF_TotalDDReached` (logged with `STATE_WITHDRAWAL_DD_SUSPECT` when `entries_sent == 0 && exits_sent == 0`); after confirming a non-trading cashflow drop, reset via `INP_KernelResetTotalDDOnStart = true` with a non-empty unique `INP_KernelRecoveryNonce` (one-shot) or `Kernel_ResetTotalDD()`.
- **Accepted Platform & External Residual Risks (Dual Ledger)**: See `SECURITY.md` and `SHATrade_Architecture.md` for the full dual ledger covering AMP resting-TP TOCTOU (`V464-10`), weekend-break orphan timing (`V464-12`), ambient execution-module state (`V464-23`), the Windows `MetaEditor64` native CI compilation gate (`V464-28`), and same-day manual-cancel non-re-arm policy (`V464-30`).
- **See `SECURITY.md`** for vulnerability reporting, native MetaEditor64 compile verification requirements, and multi-chart `INP_InstanceId` isolation.
