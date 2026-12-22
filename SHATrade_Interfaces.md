# SHATrade — Block Interfaces (Single Source of Truth)

**Version:** v3.2 • **Updated:** December 22, 2026

## Conventions

- Function names, configs, and DTOs here match the MQL5 headers under `SHATrade/Include/TradingBlocks/` verbatim.
- Only `AdapterMQL5.mqh` includes `<Trade/Trade.mqh>` or calls MQL5 broker, account, symbol, tick, rate, bar, session, or history APIs.
- Only `Execution` mutates broker orders/positions (through `Adapter`).
- **Zero `*.inputs.mqh` inside `TradingBlocks/`**: all user inputs live in `SHATrade/Main/Inputs.mqh`.
- **Zero temporary struct constructor assignments** (`x = Type();`): every DTO exposes `void Reset()`.
- **Kill-switch rule:** `Exec_PlaceEntry` and `Exec_AttachOrModify` reject with `RC_KILL_ACTIVE`; `Exec_ClosePosition` and `Exec_CancelOrder` remain enabled.
- **Reversals** are returned from `PM` to `Kernel` as `EntrySignal` built from ATR distances against fresh post-close Bid/Ask and re-enter the normal `Entry gates -> Risk -> Portfolio -> Execution` pipeline.

## Plug-and-Play Signal Interfaces

```mermaid
classDiagram
    class IEntrySignalBlock {
        <<interface>>
        +string Name()
        +int RequiredBars()
        +bool Evaluate(symbol, tf, mkt, rates, out_sig)
    }

    class IExitSignalBlock {
        <<interface>>
        +string Name()
        +int RequiredBars()
        +bool Evaluate(pos, tf, mkt, rates, out_adv)
    }

    class CEntryEMACross {
        +void Configure(cfg)
        +void ResetDedup()
        +string Name()
        +int RequiredBars()
        +bool Evaluate(symbol, tf, mkt, rates, out_sig)
    }

    class CExitEMACross {
        +void Configure(cfg)
        +void ResetCache()
        +string Name()
        +int RequiredBars()
        +bool Evaluate(pos, tf, mkt, rates, out_adv)
    }

    class CExitMaxHoldBars {
        +void Configure(cfg)
        +string Name()
        +int RequiredBars()
        +bool Evaluate(pos, tf, mkt, rates, out_adv)
    }

    IEntrySignalBlock <|.. CEntryEMACross
    IExitSignalBlock <|.. CExitEMACross
    IExitSignalBlock <|.. CExitMaxHoldBars
```

## DTO Dataflow Across Blocks

```mermaid
flowchart LR
    META["SymbolMeta + TickInfo"] --> MKT["MarketSnapshot + MqlRates"]
    MKT --> SIG["EntrySignal"]
    SIG --> INTENT["OrderIntent (sig + SizingDecision.rr)"]
    INTENT --> REQ["ExecRequest"]
    REQ --> REP["ExecReport"]
    REP --> TEL["Telemetry (State)"]
    REP --> POS["PositionInfo / OrderInfo"]
    POS --> ADV["ExitAdvice (ATR dists)"]
    ADV -->|XR_Reverse| SIG
    ADV -->|Close| REP
```

---

## Layer 0 — Shared

**Files:** `Shared/TSB.ids.mqh`, `Shared/TSB.math.mqh`, `Shared/TSB.util.mqh`, `Shared/TSB.logger.mqh`, `Shared/TSB.types.mqh`  
**Deps:** None (zero `Adapter` / `<Trade/Trade.mqh>` dependency)

```mql5
enum RC { RC_OK=0, RC_SKIPPED=1, RC_RETRYABLE=2, RC_FATAL=3, RC_KILL_ACTIVE=4 }

enum HealthFlag {
   HF_None=0, HF_SpreadTooWide=1, HF_ErrorStorm=2, HF_ReconcileMismatch=4,
   HF_DailyDDReached=8, HF_DataStale=16, HF_LatencyHigh=32,
   HF_Disconnected=64, HF_TradeDisabled=128
}

enum AccountMarginMode { AM_Netting=0, AM_Hedging=1, AM_Exchange=2 }
enum EntrySide { ES_None=0, ES_Long=1, ES_Short=2 }
enum ExitReason {
   XR_None=0, XR_Signal=1, XR_Stop=2, XR_Time=3, XR_Reverse=4,
   XR_Kill=5, XR_DailyDD=6, XR_ErrorStorm=7, XR_SessionEnd=8, XR_BracketEmergency=9
}

struct RetInfo { RC code; int last_error; string msg; void Reset(); }
#define TSB_MAGIC_BASE ((ulong)900000)
#define TSB_MAGIC_SPAN ((ulong)100)
```

**Universal DTOs (`Shared/TSB.types.mqh`, all with `Reset()`):**
- `SymbolMeta`: `symbol, digits, point, tick_size, tick_value, tick_value_loss, contract_size, lot_step, min_lot, max_lot, stop_level_pts, freeze_level_pts, filling_modes, exec_mode, trade_mode, trading_allowed`
- `TickInfo`: `time, bid, ask, latency_ms, valid`
- `MarketSnapshot`: `symbol, time, bid, ask, spread_pts, broker_session_open, session_open, data_valid, latency_ms, account_mode, meta`
- `EntrySignal`: `symbol, side, order_type, entry_price, sl_price, tp_price, strength_0_100, ttl_sec, strategy_tag`
- `ExitAdvice`: `exit_now, reason, reverse_side, reverse_sl_dist, reverse_tp_dist, reverse_strength, strategy_tag`
- `PositionInfo`: `ticket, symbol, is_long, volume, open_price, sl, tp, profit, swap, open_time, magic, comment, bracket_deferred, desired_sl, desired_tp, bracket_rearm_failures, last_rearm_time`
- `OrderInfo`: `ticket, symbol, type, volume, price_open, sl, tp, setup_time, expiration, magic, comment`

| Helper / Namespace | Signature |
| :--- | :--- |
| `RetInfo` builders | `RetOk(msg="OK")`, `RetMake(code, err, msg)` |
| `TSB` math | `RoundToStep(v, step)`, `FloorToStep(v, step)`, `StepDigits(step)`, `NormalizePrice(p, tick_size, digits)`, `PointsToOffset(pts, point, add)`, `PriceToPoints(from, to, point)`, `Clamp(v, lo, hi)`, `CalcEMA(rates[], period, shift)`, `CalcATR(rates[], period, shift)` |
| `TSB` utility | `MagicBase(override_base=0)`, `MagicFor(tag, base=TSB_MAGIC_BASE)`, `IsOwnedMagic(magic, base=TSB_MAGIC_BASE)`, `TimeISO(value)`, `DayKey(value)`, `RCToString(code)`, `HealthMaskToString(mask)` |
| Logger (`TSB.logger.mqh`) | `Logger_SetTime(now)`, `Logger_Init(run_id, to_file)`, `Logger_Deinit()`, `Kernel_Log(event, details="")` (writes `logs/SHATrade_<run_id>.csv`) |

---

## Layer 1 — Adapter (MQL5 Wrappers)

**Files:** `Adapter/Adapter.types.mqh`, `Adapter/AdapterMQL5.mqh`  
**Deps:** `Shared`, `<Trade/Trade.mqh>`

DTOs (`Adapter.types.mqh`): `SendRequest`, `SendResult`, `DealInfo` (all with `Reset()`).

| Category | Signatures |
| :--- | :--- |
| Classification & Filling | `Adapter_ClassifyRetcode(retcode)`, `Adapter_ResolveFilling(symbol, preferred, auto_fallback)` |
| Market & Account | `Adapter_SymbolMeta(symbol, &out)`, `Adapter_RefreshDynamicLevels(symbol, &meta)`, `Adapter_PingMs()`, `Adapter_Tick(symbol, &out)`, `Adapter_CopyRates(symbol, tf, count, &rates[])`, `Adapter_CopyRatesAtLeast(symbol, tf, desired, min_count, &rates[])`, `Adapter_BarTime(symbol, tf, shift=0)`, `Adapter_BarsSince(symbol, tf, from_time, to_time)`, `Adapter_Spread(symbol, &out_points)`, `Adapter_SessionOpen(symbol, &out_open)`, `Adapter_AccountInfo(&equity, &balance, &margin_free)`, `Adapter_AccountMode()`, `Adapter_IsTerminalConnected()`, `Adapter_IsTradeAllowed()`, `Adapter_CheckMargin(symbol, type, volume, price, &margin_required)` |
| Time & Chart | `Adapter_TradeServerTime()`, `Adapter_PeriodSeconds(tf)`, `Adapter_ChartSymbol()`, `Adapter_ChartPeriod()`, `Adapter_GetTickCountMs()`, `Adapter_SleepMs(ms)` |
| Broker Operations | `Adapter_Send(req, &out)`, `Adapter_PositionModifyByTicket(ticket, sl, tp)`, `Adapter_PositionCloseByTicket(ticket, deviation_pts)` (stamps position magic), `Adapter_OrderCancel(ticket)` (`OrderSelect` guard) |
| Queries & History | `Adapter_GetOpenPositions(symbol_filter, magic_base, filter_magic, &out[])`, `Adapter_GetOpenOrders(symbol_filter, magic_base, filter_magic, &out[])`, `Adapter_GetPositionOpenMagic(position_id, &magic_out)`, `Adapter_GetDealInfo(deal_ticket, &out)`, `Adapter_LastError()` |

---

## Layer 2 — State & MarketPlatform

### State
**Files:** `State/State.types.mqh`, `State/StateManager.mqh`  
**Deps:** `Shared` only (zero L3 or `Adapter` dependency)

- DTOs: `StateConfig`, `Telemetry`
- API: `State_Init(cfg, initial_equity=0, now=0)`, `State_Init(initial_equity=0, now=0)`, `State_IncTick()`, `State_UpdateAccount(equity, now)`, `State_AddHealth(flag)`, `State_ClearHealth(flag)`, `State_HasHealth(mask)`, `State_SetPause(active, reason="")`, `State_SetKill(active, reason="")`, `State_IsKillActive()`, `State_RecordSuccess()`, `State_ResetErrorStorm()`, `State_RecordError(ret)`, `State_RecordExec(ret)`, `State_RecordExit(realized_pnl=0)`, `State_RecordRealizedPnL(pnl)`, `State_RecordReconcile(mismatches, healed)`, `State_RecordLatency(latency_ms)`, `State_MaybeLogTelemetry(now)`, `State_Get(&out)`

### MarketPlatform
**Files:** `MarketPlatform/Market.types.mqh`, `MarketPlatform/MarketDataPlatform.mqh`  
**Deps:** `Shared`, `Adapter`

- DTOs: `MarketConfig`
- API: `Market_Configure(cfg)`, `Market_ClearCache()`, `Market_GetCachedMeta(symbol, now, &out)`, `Market_GetBrokerSessionOpen(symbol, now)`, `Market_InitSymbol(symbol, tf)`, `Market_Snapshot(symbol, &out)`, `Market_GetRates(symbol, tf, bars, &out[])`, `Market_PeriodSeconds(tf)`, `Market_BarTime(symbol, tf, shift=0)`, `Market_BarsSince(symbol, tf, from_time, to_time)`

---

## Layer 3 — Signals, Risk & Execution (OMS)

### Signals
**Files:** `Signals/Signals.types.mqh`, `Signals/EntrySignals.mqh`, `Signals/ExitSignals.mqh`  
**Deps:** `Shared`, `MarketPlatform`

- Config DTOs: `EMACrossConfig`, `MaxHoldConfig`
- Interfaces: `IEntrySignalBlock`, `IExitSignalBlock`
- Entry API: `Signals_RegisterEntry(block)`, `Signals_ClearEntries()`, `Signals_EntryBlockCount()`, `Signals_FindEntries(symbol, tf, mkt, &out_signals[])`
- Exit API: `Signals_RegisterExit(block)`, `Signals_ClearExits()`, `Signals_ExitBlockCount()`, `Signals_AdviseExit(pos, tf, mkt, &out)`
- Built-ins: `CEntryEMACross`, `CExitEMACross`, `CExitMaxHoldBars`

### Risk
**Files:** `Risk/Risk.types.mqh`, `Risk/RiskManagement.mqh`  
**Deps:** `Shared`, `Adapter`

- DTOs: `RiskContext`, `SizingDecision` (`ret, lots, sl_price, tp_price, rr`), `OrderIntent` (`sig, sizing, magic, comment`)
- API: `Risk_Bootstrap(&ctx, risk_pct, min_rr, min_stop_pts, max_margin_pct)`, `Risk_BuildOrderWithMeta(rc, sig, meta)`, `Risk_BuildOrder(rc, sig, &margin_used_out)`, `Risk_BuildOrder(rc, sig)`, `Risk_BuildIntents(rc, signals[], magic_base, &out_intents[], &any_retryable)`, `Risk_BuildIntents(rc, signals[], magic_base, &out_intents[])`

### Execution (OMS)
**Files:** `Execution/Execution.types.mqh`, `Execution/Execution.retry.mqh`, `Execution/Execution.brackets.mqh`, `Execution/Execution.reconcile.mqh`, `Execution/ExecutionOMS.mqh`  
**Deps:** `Shared`, `Adapter`, `MarketPlatform`, `State`

- Enum & DTOs: `BracketStatus`, `BracketCheckResult` (`BRK_CHK_OK`, `BRK_CHK_DEFER`, `BRK_CHK_INVALID`), `ExecPolicy`, `ExecRequest`, `ExecReport`, `DeferredBracket`, `ReconcileReport`
- Retry: `Exec_IsRetryable(RC)`, `Exec_RetryDelay(attempt, base_ms)`
- Brackets: `Exec_CheckBracketGeometry(is_long, sl, tp, mkt)`, `Exec_CanAttachBracket(is_long, sl, tp, mkt)`, `Exec_ValidatePendingOrder(type, price, sl, tp, mkt)`, `Exec_ValidateModifyFreeze(is_long, current_sl, current_tp, mkt)`
- Reconcile & Cache: `Exec_SetScope(symbol_filter, magic_base, filter_magic)`, `Exec_ClearCache()`, `Exec_MarkDirty()`, `Exec_IsDirty()`, `Exec_ReconcileDiff(...)`, `Exec_ReconcileOrdersDiff(...)`, `Exec_GetCachedPositions(symbol, &out[])`, `Exec_GetCachedOrders(symbol, &out[])`, `Exec_PositionCount(symbol="")`, `Exec_OrderCount(symbol="")`, `Exec_HasOpenPosition(symbol)`, `Exec_HasOpenExposure(symbol="")`, `Exec_HasCachedTicket(ticket)`, `Exec_MarkBracketDeferred(ticket, symbol, desired_sl, desired_tp, sl_at_defer=0, tp_at_defer=0)`, `Exec_UpdateBracketRearmState(ticket, succeeded, applied_sl, applied_tp, attempt_time=0)`
- OMS API: `Exec_SetPolicy(pol)`, `Exec_PlaceEntry(pol, req)`, `Exec_AttachOrModify(ticket, symbol, sl, tp)`, `Exec_ClosePosition(ticket, symbol, deviation_pts=-1)`, `Exec_CancelOrder(ticket)`, `Exec_Reconcile(&out, symbol_filter, magic_base, filter_magic)`, `Exec_Reconcile(&out)`

---

## Layer 4 — Portfolio & Position Manager

### Portfolio
**Files:** `Portfolio/Portfolio.types.mqh`, `Portfolio/Portfolio.mqh`  
**Deps:** `Shared`, `Risk.types.mqh` (zero `Execution` / `<Trade/Trade.mqh>` dependency)

- DTOs: `PortfolioState`, `PortfolioVerdict`, `PortfolioDecision`
- API: `Portfolio_Evaluate(symbol, sig, sz, ps)`, `Portfolio_IsPendingLong(type)`, `Portfolio_SelectIntents(intents[], ps, existing[], pending[], &approved[])`

### Position Manager
**Files:** `PositionManager/PM.types.mqh`, `PositionManager/PM.TradeLifecycle.mqh`, `PositionManager/PM.ExitExecutor.mqh`, `PositionManager/PositionManager.mqh`  
**Deps:** `Shared`, `MarketPlatform`, `State`, `Signals` (`ExitSignals`), `Execution`

- Enum & DTOs: `ENUM_PM_TrailMode`, `ENUM_PM_TrailSkip`, `PMTrailConfig`, `PMConfig`, `PMPositionTrack` (with `last_skip_reason`), `PMTrailDecision` (with `is_be_move`), `PMStepResult`
- API: `PM_RecordModify(&track, now, mark_be=false)`, `PM_ComputeNextSL(pos, mkt, atr_value, cfg, const track, now)`, `PM_RearmBrackets(pos, mkt, now, max_retries, rearm_interval_sec, &emergency_closed)`, `PM_CancelStaleOrders(symbol, server_now, default_ttl_sec)`, `PM_ExecuteForcedExit(symbol, reason, note)`, `PM_ProcessStrategyExit(pos, adv, mkt, allow_hedging, &res)`, `PM_ClearState()`, `PM_Step(symbol, tf, mkt, server_now, cfg, &res)`, `PM_ForceExit(symbol, reason, note)`

---

## Layer 5 — Kernel

**Files:** `Kernel/Kernel.types.mqh`, `Kernel/RuntimeKernel.mqh`  
**Deps:** Layers 0–4

- DTOs: `KernelConfig`, `KernelContext`
- API: `Kernel_MagicBase()`, `Kernel_GetContext(&out)`, `Kernel_Init(cfg)`, `Kernel_Deinit(reason=0)`, `Kernel_RunCycle(from_timer)`, `Kernel_Tick()`, `Kernel_Timer()`, `Kernel_OnTradeTransaction(trans, request, result)`, `Kernel_TriggerKill(reason)`, `Kernel_ClearKill(reason="MANUAL")`, `Kernel_ResetErrorStorm(reason="MANUAL")`, `Kernel_TogglePause(paused, reason="")`

---

## Layer 6 — Main

**Files:** `Main/Inputs.mqh`, `Main/Main.mqh`, `Main/Main.mq5`  
**Deps:** Layer 5 (`RuntimeKernel.mqh`) + centralized user inputs
