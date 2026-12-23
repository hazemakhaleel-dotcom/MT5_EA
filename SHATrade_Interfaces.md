# SHATrade — Block Interfaces (Single Source of Truth)

**Version:** v4.0 • **Updated:** December 22, 2026

## Conventions

- Function names, interfaces, configs, and DTOs here match the MQL5 headers under `SHATrade/Core/`, `SHATrade/Strategies/`, and `SHATrade/Platform/MT5/` verbatim.
- **Bucket 1 (`Core/` + `Strategies/`)** contains ZERO MT5 APIs, `<Trade/Trade.mqh>`, `Mql*` structs, MT5 enums, `FileOpen`/`PrintFormat`, or `input` declarations — enforced automatically by [`tests/run_e2e_backtest.py`](tests/run_e2e_backtest.py).
- **Bucket 2 (`Platform/MT5/`)** is the sole place implementing `IPlatformAdapter`, `ILogSink`, `MT5_*` translators, `Inputs.mqh`, and `Main.mq5`.
- Only `Execution` mutates broker orders/positions (through `Platform_*`).
- **Zero temporary struct constructor assignments** (`x = Type();`): every DTO exposes `void Reset()`.
- **Kill-switch rule:** `Exec_PlaceEntry` and `Exec_AttachOrModify` reject with `RC_KILL_ACTIVE`; `Exec_ClosePosition` and `Exec_CancelOrder` remain enabled.

## Core Ports & Plug-and-Play Strategy Interfaces

```mermaid
classDiagram
    class IPlatformAdapter {
        <<interface>>
        +bool GetSymbolMeta(symbol, out)
        +void RefreshDynamicLevels(symbol, meta)
        +bool GetTick(symbol, out)
        +bool CopyBars(symbol, tf, count, bars)
        +bool CopyBarsAtLeast(symbol, tf, desired, min_count, bars)
        +datetime GetBarTime(symbol, tf, shift)
        +int GetBarsSince(symbol, tf, from_time, to_time)
        +bool IsSessionOpen(symbol, out_open)
        +bool GetAccountInfo(eq, bal, mf)
        +AccountMarginMode GetAccountMode()
        +bool IsConnected()
        +bool IsTradeAllowed()
        +bool CheckMargin(sym, side, vol, price, req)
        +datetime GetServerTime()
        +int GetTimeframeSeconds(tf)
        +string GetDefaultSymbol()
        +Timeframe GetDefaultTimeframe()
        +ulong GetTickCountMs()
        +void SleepMs(ms)
        +RetInfo SendOrder(req, out)
        +RetInfo ModifyPosition(ticket, sl, tp)
        +RetInfo ClosePosition(ticket, deviation_pts)
        +RetInfo CancelOrder(ticket)
        +int GetOpenPositions(sf, magic_base, filter, out)
        +int GetOpenOrders(sf, magic_base, filter, out)
        +bool GetPositionOpenMagic(pos_id, magic_out)
        +bool GetDealInfo(deal_ticket, out)
        +int GetLastErrorCode()
    }

    class ILogSink {
        <<interface>>
        +bool Open(run_id, to_file)
        +void Close()
        +void Write(ts, run_id, event, details)
    }

    class IStrategy {
        <<interface>>
        +string Name()
        +void BindMagicBase(magic_base)
        +void Reset()
        +IEntrySignalBlock* EntryBlock()
        +IExitSignalBlock* ExitBlock()
    }

    class IEntrySignalBlock {
        <<interface>>
        +string Name()
        +int RequiredBars()
        +void Reset()
        +bool Evaluate(symbol, tf, mkt, bars, out_sig)
    }

    class IExitSignalBlock {
        <<interface>>
        +string Name()
        +int RequiredBars()
        +void Reset()
        +bool Evaluate(pos, tf, mkt, bars, out_adv)
    }

    IPlatformAdapter <|.. CPlatformAdapterMT5
    ILogSink <|.. CLogSinkMT5
    IStrategy <|.. CEMACrossStrategy
    IEntrySignalBlock <|.. CEntryEMACross
    IExitSignalBlock <|.. CExitEMACross
    IExitSignalBlock <|.. CExitMaxHoldBars
```

---

## Bucket 1 — Core (Platform-Neutral)

### Layer 0 — `Core/Shared/`
**Files:** `TSB.ids.mqh`, `TSB.types.mqh`, `TSB.math.mqh`, `TSB.util.mqh`, `TSB.logger.mqh`  
**Deps:** None

```mql5
enum RC { RC_OK=0, RC_SKIPPED=1, RC_RETRYABLE=2, RC_FATAL=3, RC_KILL_ACTIVE=4 }
enum HealthFlag {
   HF_None=0, HF_SpreadTooWide=1, HF_ErrorStorm=2, HF_ReconcileMismatch=4,
   HF_DailyDDReached=8, HF_DataStale=16, HF_LatencyHigh=32,
   HF_Disconnected=64, HF_TradeDisabled=128
}
enum AccountMarginMode { AM_Netting=0, AM_Hedging=1, AM_Exchange=2 }
enum Timeframe {
   TF_CURRENT=0, TF_M1=60, TF_M5=300, TF_M15=900, TF_M30=1800,
   TF_H1=3600, TF_H4=14400, TF_D1=86400, TF_W1=604800, TF_MN1=2592000
}
enum OrderKind { OK_Market=0, OK_Limit=1, OK_Stop=2, OK_StopLimit=3 }
enum FillPolicy { FP_FOK=0, FP_IOC=1, FP_RETURN=2 }
enum DealDirection { DEAL_DIR_IN=0, DEAL_DIR_OUT=1, DEAL_DIR_INOUT=2, DEAL_DIR_OUT_BY=3 }
enum TradeEventType { TE_None=0, TE_DealAdded=1, TE_OrderChanged=2, TE_PositionChanged=3 }
enum EntrySide { ES_None=0, ES_Long=1, ES_Short=2 }
enum ExitReason {
   XR_None=0, XR_Signal=1, XR_Stop=2, XR_Time=3, XR_Reverse=4,
   XR_Kill=5, XR_DailyDD=6, XR_ErrorStorm=7, XR_SessionEnd=8, XR_BracketEmergency=9
}
#define TSB_MAGIC_BASE ((ulong)900000)
#define TSB_MAGIC_SPAN ((ulong)100)
```

**Universal DTOs (`TSB.types.mqh`, all with `Reset()`):**
- `Bar`: `time, open, high, low, close, volume, spread` (series order: `bars[0]` = newest)
- `TradeEvent`: `type, deal_ticket, order_ticket, position_id, symbol`
- `SymbolMeta`: `symbol, digits, point, tick_size, tick_value, tick_value_loss, contract_size, lot_step, min_lot, max_lot, stop_level_pts, freeze_level_pts, trading_allowed`
- `TickInfo`: `time, bid, ask, latency_ms, valid`
- `MarketSnapshot`: `symbol, time, bid, ask, spread_pts, broker_session_open, session_open, data_valid, latency_ms, account_mode, meta`
- `EntrySignal`: `symbol, side, order_kind, entry_price, sl_price, tp_price, strength_0_100, ttl_sec, strategy_tag`
- `ExitAdvice`: `exit_now, reason, reverse_side, reverse_sl_dist, reverse_tp_dist, reverse_strength, strategy_tag`
- `PositionInfo`: `ticket, symbol, is_long, volume, open_price, sl, tp, profit, swap, open_time, magic, comment, bracket_deferred, desired_sl, desired_tp, bracket_rearm_failures, last_rearm_time`
- `OrderInfo`: `ticket, symbol, side, kind, volume, price_open, sl, tp, setup_time, expiration, magic, comment`

**Helpers:**
- `RetInfo` builders: `RetOk(msg="OK")`, `RetMake(code, err, msg)`
- `TSB` math: `RoundToStep`, `FloorToStep`, `StepDigits`, `NormalizePrice`, `PointsToOffset`, `PriceToPoints`, `Clamp`, `CalcEMA(Bar[], period, shift)` (bounded seed window), `CalcEMAPair(Bar[], period, &ema1, &ema2)` (single-pass), `CalcATR(Bar[], period, shift)` (bounded seed window)
- `TSB` util: `MagicBase`, `MagicFor`, `IsOwnedMagic`, `TimeframeSeconds(tf)`, `TimeISO(value)` (pure UTC civil-from-days), `DayKey`, `RCToString`, `HealthMaskToString`
- Logger (`TSB.logger.mqh`): `ILogSink`, `Logger_SetSink(sink)` (closes prior sink), `Logger_ClearSink()` (deinits + clears), `Logger_SetTime(now)`, `Logger_Init(run_id, to_file)`, `Logger_Deinit()` (resets `g_log_now`), `Kernel_Log(event, details="")`

### Layer 1 — `Core/Platform/`
**Files:** `Platform.types.mqh`, `PlatformContract.mqh`  
**Deps:** `Core/Shared/`

- DTOs: `SendRequest` (`side`, `kind`, `filling`), `SendResult` (`partial_fill`), `DealInfo` (`direction`)
- Port binding: `Platform_SetAdapter(adapter)`, `Platform_ClearAdapter()`, `Platform_HasAdapter()`
- Safe `Platform_*` facade (28 methods; guards unbound adapter): `Platform_GetSymbolMeta`, `Platform_RefreshDynamicLevels`, `Platform_GetTick`, `Platform_CopyBars`, `Platform_CopyBarsAtLeast`, `Platform_GetBarTime(sym, tf, shift=0)`, `Platform_GetBarsSince`, `Platform_IsSessionOpen`, `Platform_GetAccountInfo`, `Platform_GetAccountMode`, `Platform_IsConnected`, `Platform_IsTradeAllowed`, `Platform_CheckMargin(sym, side, vol, price, &req)`, `Platform_GetServerTime`, `Platform_GetTimeframeSeconds`, `Platform_GetDefaultSymbol`, `Platform_GetDefaultTimeframe`, `Platform_GetTickCountMs`, `Platform_SleepMs`, `Platform_SendOrder`, `Platform_ModifyPosition`, `Platform_ClosePosition`, `Platform_CancelOrder`, `Platform_GetOpenPositions`, `Platform_GetOpenOrders`, `Platform_GetPositionOpenMagic`, `Platform_GetDealInfo`, `Platform_GetLastErrorCode`

### Layer 2 — `Core/State/` & `Core/MarketPlatform/`
- **State** (`State.types.mqh`, `StateManager.mqh`, L0-only): `State_Init(cfg, initial_equity=0, now=0)`, `State_IncTick`, `State_UpdateAccount` (handles `equity <= 0`, monotonic rollover), `State_AddHealth`, `State_ClearHealth`, `State_HasHealth`, `State_SetPause`, `State_SetKill`, `State_IsKillActive`, `State_RecordSuccess`, `State_ResetErrorStorm`, `State_RecordError`, `State_RecordExec` (counts `entries_sent` on `RC_OK` only), `State_RecordExit`, `State_RecordRealizedPnL`, `State_RecordReconcile`, `State_RecordLatency`, `State_MaybeLogTelemetry`, `State_Get`
- **MarketPlatform** (`Market.types.mqh`, `MarketDataPlatform.mqh`, L0+L1): `Market_BeginCycleCache`, `Market_EndCycleCache`, `Market_Configure`, `Market_ClearCache`, `Market_GetCachedMeta`, `Market_GetBrokerSessionOpen` (caches only successful probes), `Market_InCustomSessionWindow`, `Market_InitSymbol(sym, Timeframe)`, `Market_Snapshot(sym, out, now_override=0)`, `Market_GetBars(sym, Timeframe, count, Bar[])`, `Market_PeriodSeconds(Timeframe)`, `Market_BarTime`, `Market_BarsSince`

### Layer 3 — `Core/Signals/`, `Core/Risk/`, `Core/Execution/`
- **Signals** (`Signals.types.mqh`, `EntrySignals.mqh`, `ExitSignals.mqh`, `StrategyRegistry.mqh`):
  - Interfaces: `IEntrySignalBlock`, `IExitSignalBlock` (both with `Reset()`), `IStrategy`
  - Entry: `Signals_RegisterEntry`, `Signals_ResetEntries`, `Signals_ClearEntries`, `Signals_EntryBlockCount`, `Signals_FindEntries`
  - Exit: `Signals_RegisterExit`, `Signals_ResetExits`, `Signals_ClearExits`, `Signals_ExitBlockCount`, `Signals_AdviseExit`
  - Strategy: `Signals_RegisterStrategy(strategy, magic_base=TSB_MAGIC_BASE)` (retains `g_strategies[]`, warns on magic collision), `Signals_BindMagicBaseAll(magic_base)`, `Signals_ResetAll()` (resets owned blocks once via `IStrategy::Reset()`), `Signals_ClearAll()`
- **Risk** (`Risk.types.mqh`, `RiskManagement.mqh`, L0+L1): `Risk_Bootstrap`, `Risk_BuildOrderWithMeta`, `Risk_BuildOrder(rc, sig, &margin_used, margin_budget_override=-1.0)`, `Risk_BuildIntents` (validates `OrderKind`, checks margin via `EntrySide`, fixed batch margin budget)
- **Execution / OMS** (`Execution.types.mqh`, `Execution.retry.mqh`, `Execution.brackets.mqh`, `Execution.reconcile.mqh`, `ExecutionOMS.mqh`):
  - `DeferredBracket`: adds `magic`, `is_long` for unresolved (`ticket == 0`) `BRK_FAILED` binding
  - `Exec_IsPendingOrderKind(kind)`, `Exec_ResolveOrderKind(sig)`, `Exec_ValidatePendingOrder(side, kind, price, sl, tp, mkt)`
  - `Exec_CheckBracketGeometry`, `Exec_CanAttachBracket`, `Exec_ValidateModifyFreeze`, `Exec_IsRetryable`, `Exec_RetryDelay`
  - `Exec_SetScope`, `Exec_ClearCache`, `Exec_MarkDirty`, `Exec_IsDirty`, `Exec_FindUnresolvedDeferredIndex`, `Exec_ReconcileDiff`, `Exec_ReconcileOrdersDiff`, `Exec_GetCachedPositions`, `Exec_GetCachedOrders`, `Exec_PositionCount`, `Exec_OrderCount`, `Exec_HasOpenPosition`, `Exec_HasOpenExposure`, `Exec_HasCachedTicket`, `Exec_MarkBracketDeferred`, `Exec_MarkUnverifiedBracket`, `Exec_UpdateBracketRearmState`
  - `Exec_SetPolicy`, `Exec_PlaceEntry` (`TIMEOUT` pre-ticket dedup, NETTING `is_long` guard, non-blocking `BRK_DEFERRED`), `Exec_AttachOrModify` (uses cached meta), `Exec_ClosePosition`, `Exec_CancelOrder`, `Exec_Reconcile`

### Layer 4 — `Core/Portfolio/` & `Core/PositionManager/`
- **Portfolio** (`Portfolio.types.mqh`, `Portfolio.mqh`): `Portfolio_Evaluate`, `Portfolio_IsPendingLong(const OrderInfo &ord)`, `Portfolio_SelectIntents` (zero-copy sort)
- **PositionManager** (`PM.types.mqh`, `PM.TradeLifecycle.mqh`, `PM.ExitExecutor.mqh`, `PositionManager.mqh`): `PMTrailDecision` (removed dead `note`), `PMStepResult` (`reverse_count`, `reverse_signals[8]`), `PM_RecordModify`, `PM_ComputeNextSL` (`pos.tp` StopLevel check, clock-jitter guard), `PM_RearmBrackets` (`0.0, 0.0` on `RC_SKIPPED`), `PM_CancelStaleOrders`, `PM_ExecuteForcedExit`, `PM_ExecuteForcedWithBackoff`, `PM_ResetForcedBackoff`, `PM_ProcessStrategyExit` (emits `OK_Market` reversal), `PM_ClearState`, `PM_Step(sym, Timeframe, mkt, now, cfg, res)` (short-circuits when disconnected/trade-disabled), `PM_ForceExit`

### Layer 5 — `Core/Kernel/`
- **Kernel** (`Kernel.types.mqh`, `RuntimeKernel.mqh`): `Kernel_MagicBase`, `Kernel_GetContext`, `Kernel_MergeSignal`, `Kernel_Init` (checks `Platform_HasAdapter()`, binds magics & calls `Signals_ResetAll()`), `Kernel_Deinit`, `Kernel_RunCycle` (brackets `Market_BeginCycleCache`/`Market_EndCycleCache`), `Kernel_RunCycleBody`, `Kernel_Tick`, `Kernel_Timer`, `Kernel_OnTradeEvent(const TradeEvent &ev)`, `Kernel_TriggerKill`, `Kernel_ClearKill`, `Kernel_ResetErrorStorm`, `Kernel_TogglePause`

---

## Bucket 1 — Strategies (Plug-and-Play)

- `Strategies/EMACross/EMACross.types.mqh`: `EMACrossConfig`
- `Strategies/EMACross/EMACrossStrategy.mqh`: `CBarDedupCache`, `CEntryEMACross`, `CExitEMACross`, `CEMACrossStrategy` (`IStrategy`; `RequiredBars() == 0` when disabled, single-pass `CalcEMAPair`, `owned_magic`-preserving `Configure`, `enable_entry`/`min_strength` checks on `XR_Reverse`)
- `Strategies/Common/MaxHoldExit.mqh`: `MaxHoldConfig`, `CExitMaxHoldBars` (`IExitSignalBlock`)

---

## Bucket 2 — `Platform/MT5/` (Platform-Bound)

- **`AdapterMT5.mqh`**:
  - Converters: `MT5_ClassifyRetcode`, `MT5_ToTimeframe`, `MT5_FromTimeframe`, `MT5_ToFillPolicy`, `MT5_FromFillPolicy`, `MT5_ToOrderType`, `MT5_FromOrderType`, `MT5_ToDealDirection`, `MT5_TranslateTradeEvent`, `MT5_ResolveFilling` (`RETURN` restricted to `EXCHANGE`), `MT5_BuildFillCandidates`, `MT5_PingMs`
  - Implementations: `CLogSinkMT5` (`ILogSink`), `CPlatformAdapterMT5` (`IPlatformAdapter`, 28 methods; 31-char comment truncation; `INVALID_FILL` fallback on market, pending & close; `DEAL_ENTRY_IN`/`INOUT` magic lookup; allows `equity <= 0`)
  - Binder: `PlatformMT5_Bind()` (binds `g_mt5_adapter` and `g_mt5_log_sink`)
- **`Inputs.mqh`**: Centralized MT5 `input group` UI parameters
- **`Main.mqh`**: Composition root including `Inputs`, `AdapterMT5`, `RuntimeKernel`, active strategies
- **`Main.mq5`**: Thin MT5 EA entrypoint (`OnInit` → `PlatformMT5_Bind()` + `Signals_RegisterStrategy` + `Kernel_Init`; `OnTradeTransaction` → `MT5_TranslateTradeEvent` → `Kernel_OnTradeEvent`)
