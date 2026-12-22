# SHATrade — Block Interfaces (Single Source of Truth)

**Version:** v3 • **Updated:** December 22, 2026

## Conventions

- Function names and DTOs here match the MQL5 headers under `SHATrade/Include/TradingBlocks/` verbatim.
- Only `AdapterMQL5.mqh` includes `<Trade/Trade.mqh>` or calls MQL5 broker, account, symbol, tick, rate, session, or history APIs.
- Only `Execution` mutates broker orders/positions (through `Adapter`).
- **Kill-switch rule:** `Exec_PlaceEntry` and `Exec_AttachOrModify` reject with `RC_KILL_ACTIVE`; `Exec_ClosePosition` and `Exec_CancelOrder` remain enabled.
- **Reversals** are returned from `PM` to `Kernel` as `EntrySignal` and re-enter the normal `Entry gates -> Risk -> Portfolio -> Execution` pipeline.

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
        +string Name()
        +int RequiredBars()
        +bool Evaluate(symbol, tf, mkt, rates, out_sig)
        +void ResetDedup()
    }

    class CExitEMACross {
        +string Name()
        +int RequiredBars()
        +bool Evaluate(pos, tf, mkt, rates, out_adv)
    }

    class CExitMaxHoldBars {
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
    SIG --> CAND["OrderCandidate / OrderIntent"]
    CAND --> REQ["ExecRequest"]
    REQ --> REP["ExecReport"]
    REP --> TEL["Telemetry (State)"]
    REP --> SNAP["PositionSnapshot / OrderSnapshot"]
    SNAP --> PCTX["PositionContext"]
    MKT --> PCTX
    PCTX --> ADV["ExitAdvice"]
    ADV -->|XR_Reverse| SIG
    ADV -->|Close| REP
```

---

## Layer 0 — Shared

**Files:** `Shared/TSB.ids.mqh`, `Shared/TSB.math.mqh`, `Shared/TSB.util.mqh`  
**Deps:** None (pure helpers and constants)

```mql5
enum RC { RC_OK=0, RC_SKIPPED=1, RC_RETRYABLE=2, RC_FATAL=3, RC_KILL_ACTIVE=4 }

// Bitmask health flags (concurrent faults do not overwrite each other)
enum HealthFlag {
   HF_None=0, HF_SpreadTooWide=1, HF_ErrorStorm=2, HF_TradeContextBusy=4,
   HF_ReconcileMismatch=8, HF_SlippageExcessive=16, HF_DailyDDReached=32,
   HF_DataStale=64, HF_LatencyHigh=128, HF_Disconnected=256
}

enum AccountMarginMode { AM_Netting=0, AM_Hedging=1, AM_Exchange=2 }

struct RetInfo { RC code; int last_error; string msg; }

const ulong TSB_MAGIC_BASE = 900000;
const ulong TSB_MAGIC_MASK = 0x00FFFFFF;
```

| Helper / Namespace | Signature |
| :--- | :--- |
| `RetInfo` builders | `RetInfo RetOk(const string msg="OK")`, `RetInfo RetMake(const RC code, const int err, const string msg)` |
| `TSB` math | `RoundToStep(value, step)`, `FloorToStep(value, step)`, `CeilToStep(value, step)`, `StepDigits(step)`, `NormalizePrice(price, tick_size, digits)`, `PointsToOffset(points, point, add)`, `PointsToPrice(points, point, add)`, `PriceToPoints(from, to, point)`, `Clamp(value, lo, hi)`, `CalcEMA(rates[], period, shift)`, `CalcATR(rates[], period, shift)` |
| `TSB` utility | `MagicBase(override_base=0)`, `MagicFor(strategy_tag, base=TSB_MAGIC_BASE)`, `IsOwnedMagic(magic, base=TSB_MAGIC_BASE)`, `TimeISO(value)`, `DayKey(value)`, `RCToString(code)`, `HealthMaskToString(mask)` |

---

## Layer 1 — Adapter (MQL5 Wrappers)

**Files:** `Adapter/Adapter.types.mqh`, `Adapter/AdapterMQL5.mqh`  
**Deps:** `Shared`, `<Trade/Trade.mqh>`

```mql5
struct SymbolMeta {
   string symbol; int digits; double point; double tick_size;
   double tick_value; double tick_value_loss; double tick_value_profit;
   double contract_size; double lot_step; double min_lot; double max_lot;
   int stop_level_pts; int freeze_level_pts; long filling_modes;
   ENUM_SYMBOL_TRADE_EXECUTION exec_mode;
   ENUM_SYMBOL_TRADE_MODE trade_mode; bool trading_allowed;
}

struct TickInfo {
   datetime time; ulong time_msc; double bid; double ask; double last;
   ulong latency_ms; bool valid;
}

struct SendRequest {
   string symbol; ENUM_ORDER_TYPE type; double volume; double price;
   double sl; double tp; int deviation; ulong magic; string comment;
   ENUM_ORDER_TYPE_FILLING filling; bool auto_filling; datetime expiration;
}

struct SendResult {
   RetInfo ret; ulong order_ticket; ulong deal_ticket;
   ulong position_ticket; double price_filled; double volume_filled;
   uint raw_retcode;
}

struct BrokerPosition {
   ulong ticket; string symbol; bool is_long; double volume;
   double open_price; double sl; double tp; double profit; double swap;
   datetime open_time; ulong magic; string comment;
}

struct BrokerOrder {
   ulong ticket; string symbol; ENUM_ORDER_TYPE type; double volume;
   double price_open; double sl; double tp; datetime setup_time;
   datetime expiration; ulong magic; string comment;
}

struct DealInfo {
   ulong deal_ticket; ulong order_ticket; ulong position_id; string symbol;
   ENUM_DEAL_ENTRY entry; double volume; double price; double profit;
   double swap; double commission; double fee; ulong magic; datetime time;
}
```

| Category | Signatures |
| :--- | :--- |
| Classification & Filling | `RC Adapter_ClassifyRetcode(const uint retcode)`, `ENUM_ORDER_TYPE_FILLING Adapter_ResolveFilling(const string symbol, const ENUM_ORDER_TYPE_FILLING preferred, const bool auto_fallback)` |
| Market & Account | `bool Adapter_SymbolMeta(symbol, &out)`, `void Adapter_RefreshDynamicLevels(symbol, &meta)`, `ulong Adapter_PingMs()`, `bool Adapter_Tick(symbol, &out)`, `bool Adapter_CopyRates(symbol, tf, count, &rates[])`, `bool Adapter_Spread(symbol, &out_points)`, `bool Adapter_SessionOpen(symbol, &out_open)`, `bool Adapter_AccountInfo(&equity, &balance, &margin_free)`, `AccountMarginMode Adapter_AccountMode()`, `bool Adapter_IsConnected()`, `bool Adapter_CheckMargin(symbol, type, volume, price, &margin_required)` |
| Time & Chart | `datetime Adapter_ServerTime()`, `datetime Adapter_TradeServerTime()`, `int Adapter_PeriodSeconds(tf)`, `string Adapter_ChartSymbol()`, `ENUM_TIMEFRAMES Adapter_ChartPeriod()`, `ulong Adapter_GetTickCountMs()`, `void Adapter_SleepMs(ms)` |
| Broker Operations | `RetInfo Adapter_Send(req, &out)`, `RetInfo Adapter_PositionModifyByTicket(ticket, sl, tp)`, `RetInfo Adapter_PositionModify(symbol, sl, tp)`, `RetInfo Adapter_PositionCloseByTicket(ticket, deviation_pts)`, `RetInfo Adapter_OrderCancel(ticket)` |
| Queries & Errors | `int Adapter_GetOpenPositions(symbol_filter, magic_base, filter_magic, &out[])`, `int Adapter_GetOpenOrders(symbol_filter, magic_base, filter_magic, &out[])`, `bool Adapter_ListOpenPositions(symbol, &ticket_out)`, `bool Adapter_ListOpenOrders(symbol, &ticket_out)`, `bool Adapter_GetDealInfo(deal_ticket, &out)`, `int Adapter_LastError()` |

---

## Layer 2 — State & MarketPlatform

**Files:** `State/State.types.mqh`, `State/State.inputs.mqh`, `State/StateManager.mqh`, `MarketPlatform/Market.types.mqh`, `MarketPlatform/Market.inputs.mqh`, `MarketPlatform/MarketDataPlatform.mqh`  
**Deps:** `Shared`, `Adapter` (`MarketPlatform`); `*.types.mqh` only (`State`)

### State

```mql5
struct Telemetry {
   int ticks_processed; int entries_sent; int exits_sent; double cum_pnl;
   double day_start_equity; double current_equity; double daily_dd_pct;
   long current_day_key; int consecutive_errors; int total_errors;
   int reconcile_mismatches; uint health_mask; HealthFlag hf;
   bool paused; bool kill_active; string pause_reason; string kill_reason;
   ulong last_tick_latency_ms; datetime last_update_time;
   void Reset();
}
```

- `bool State_Init(const double initial_equity=0.0, const datetime now=0)`
- `void State_IncTick()`
- `void State_UpdateAccount(const double equity, const double balance, const double margin_free, const datetime now)`
- `void State_AddHealth(const HealthFlag flag)` / `void State_ClearHealth(const HealthFlag flag)` / `bool State_HasHealth(const uint flag_mask)` / `void State_SetHealth(const HealthFlag flag)`
- `void State_SetPause(const bool active, const string reason="")` / `bool State_IsPaused()`
- `void State_SetKill(const bool active, const string reason="")` / `bool State_IsKillActive()`
- `void State_RecordExec(const ExecReport &r)` / `void State_RecordExit(const string symbol, const ExitReason reason, const double realized_pnl=0.0)` / `void State_RecordRealizedPnL(const double pnl)`
- `void State_RecordError(const RetInfo &e)` / `void State_RecordSuccess()` / `void State_RecordReconcile(const ReconcileReport &rep)` / `void State_RecordLatency(const ulong latency_ms)`
- `bool State_Get(Telemetry &out)`

### MarketPlatform

```mql5
struct MarketSnapshot {
   string symbol; datetime time; double bid; double ask; double spread_pts;
   bool session_open; bool data_valid; ulong latency_ms;
   AccountMarginMode account_mode; SymbolMeta meta;
}
```

- `void Market_ClearCache()`
- `bool Market_InitSymbol(const string symbol, const ENUM_TIMEFRAMES tf)`
- `bool Market_Snapshot(const string symbol, MarketSnapshot &out)`
- `bool Market_GetRates(const string symbol, const ENUM_TIMEFRAMES tf, const int bars, MqlRates &out[])`

---

## Layer 3 — Signals, Risk & Execution (OMS)

### Signals

**Files:** `Signals/Signals.types.mqh`, `Entry.inputs.mqh`, `Exit.inputs.mqh`, `EntrySignals.mqh`, `ExitSignals.mqh`

```mql5
enum EntrySide { ES_None=0, ES_Long=1, ES_Short=2 }

enum ExitReason {
   XR_None=0, XR_Stop, XR_TakeProfit, XR_Trailing, XR_Time, XR_Reverse,
   XR_Manual, XR_Kill, XR_DailyDD, XR_ErrorStorm, XR_SessionEnd,
   XR_BracketEmergency
}

struct EntrySignal {
   string symbol; EntrySide side; ENUM_ORDER_TYPE order_type;
   double entry_price_hint; double sl_price_hint; double tp_price_hint;
   int strength_0_100; int ttl_sec; string strategy_tag;
}

struct ExitAdvice {
   bool exit_now; ExitReason reason; double new_sl; double new_tp;
   EntrySide reverse_side; double reverse_sl_hint; double reverse_tp_hint;
   int reverse_strength; string strategy_tag;
}

struct PositionContext {
   ulong ticket; string symbol; bool is_long; double volume;
   double open_price; double sl; double tp; datetime open_time; ulong magic;
}

interface IEntrySignalBlock {
   string Name();
   int    RequiredBars();
   bool   Evaluate(const string symbol, const ENUM_TIMEFRAMES tf, const MarketSnapshot &mkt, const MqlRates &rates[], EntrySignal &out_sig);
}

interface IExitSignalBlock {
   string Name();
   int    RequiredBars();
   bool   Evaluate(const PositionContext &pos, const ENUM_TIMEFRAMES tf, const MarketSnapshot &mkt, const MqlRates &rates[], ExitAdvice &out_adv);
}
```

- Entry registry: `Signals_RegisterEntry(block)`, `Signals_ClearEntries()`, `Signals_EntryBlockCount()`, `Signals_FindEntries(symbol, tf, mkt, &out_signals[])`, `Signals_FindEntry(symbol, tf, &out_sig)`
- Exit registry: `Signals_RegisterExit(block)`, `Signals_ClearExits()`, `Signals_ExitBlockCount()`, `Signals_AdviseExit(pos, tf, mkt, &out)`
- Built-in plugins: `CEntryEMACross`, `CExitEMACross`, `CExitMaxHoldBars`

### Risk

**Files:** `Risk/Risk.types.mqh`, `Risk.inputs.mqh`, `RiskManagement.mqh`

```mql5
struct RiskContext {
   double equity; double margin_free; double risk_per_trade;
   double min_rr; double min_stop_pts; double max_margin_usage_pct;
}

struct OrderCandidate {
   string symbol; EntrySide side; ENUM_ORDER_TYPE order_type;
   double entry_price; double sl_price; double tp_price;
   int strength_0_100; int ttl_sec; string strategy_tag;
}

struct SizingDecision { RetInfo ret; double lots; double sl_price; double tp_price; double risk_r; }

struct OrderIntent { OrderCandidate cand; SizingDecision sizing; ulong magic; string comment; }
```

- `void Risk_Bootstrap(RiskContext &ctx)`
- `SizingDecision Risk_BuildOrderWithMeta(const RiskContext &rc, const OrderCandidate &c, const SymbolMeta &meta)`
- `SizingDecision Risk_BuildOrder(const RiskContext &rc, const OrderCandidate &c)`
- `int Risk_BuildIntents(const RiskContext &rc, const EntrySignal &signals[], const ulong magic_base, OrderIntent &out_intents[])`

### Execution (OMS)

**Files:** `Execution/Execution.types.mqh`, `Execution.inputs.mqh`, `Execution.retry.mqh`, `Execution.brackets.mqh`, `Execution.reconcile.mqh`, `ExecutionOMS.mqh`

```mql5
enum BracketStatus { BRK_NONE=0, BRK_OK=1, BRK_DEFERRED=2, BRK_FAILED=3 }

struct ExecPolicy {
   int deviation_pts; double max_spread_pts; ENUM_ORDER_TYPE_FILLING filling;
   bool auto_filling; int max_retries; int retry_backoff_ms; int fill_poll_ms;
}

struct ExecRequest {
   OrderCandidate cand; double lots; double price; double sl; double tp;
   ulong magic; string comment; datetime expiration;
}

struct ExecReport {
   RetInfo ret; BracketStatus bracket_status; ulong deal_ticket;
   ulong order_ticket; ulong position_ticket; double price_filled;
   double volume_filled; int attempts;
}

struct PositionSnapshot {
   ulong ticket; string symbol; bool is_long; double volume;
   double open_price; double sl; double tp; double profit; double swap;
   datetime open_time; ulong magic; string comment;
   bool bracket_deferred; double desired_sl; double desired_tp;
   int bracket_rearm_failures;
}

struct OrderSnapshot {
   ulong ticket; string symbol; ENUM_ORDER_TYPE type; double volume;
   double price_open; double sl; double tp; datetime setup_time;
   datetime expiration; ulong magic; string comment;
}

struct ReconcileReport {
   int open_positions; int open_orders; int adopted; int purged;
   int sltp_synced; int mismatches; int error_count; bool healed; string notes;
}
```

| Category | Signatures |
| :--- | :--- |
| Retry | `Exec_IsRetryable(RC)`, `Exec_IsFatal(RC)`, `Exec_RetryDelay(attempt, base_ms)` |
| Brackets | `Exec_CanAttachBracket(is_long, sl, tp, mkt)`, `Exec_ValidatePendingOrder(type, price, sl, tp, mkt)`, `Exec_ValidateModifyFreeze(is_long, current_sl, current_tp, mkt)` |
| Reconcile & Cache | `Exec_SetMagicFilter(magic_base, filter_magic)`, `Exec_ReconcileDiff(...)`, `Exec_ReconcileOrdersDiff(...)`, `Exec_GetCachedPositions(symbol, out[])`, `Exec_GetCachedOrders(symbol, out[])`, `Exec_PositionCount(symbol)`, `Exec_HasOpenPosition(symbol)`, `Exec_MarkDirty()`, `Exec_IsDirty()`, `Exec_MarkBracketDeferred(...)`, `Exec_UpdateBracketRearmState(...)`, `Exec_ClearCache()` |
| Public OMS API | `Exec_PlaceEntry(pol, req)`, `Exec_AttachOrModify(ticket, symbol, sl, tp)`, `Exec_AttachOrModify(symbol, sl, tp)`, `Exec_ClosePosition(ticket, symbol, deviation_pts=-1)`, `Exec_CancelOrder(ticket)`, `Exec_Reconcile(&out, magic_base, filter_magic)`, `Exec_Reconcile(&out)` |

---

## Layer 4 — Portfolio & Position Manager

### Portfolio

**Files:** `Portfolio/Portfolio.types.mqh`, `Portfolio.inputs.mqh`, `Portfolio.mqh`

```mql5
struct PortfolioState { int open_positions; int max_concurrent; int max_per_symbol; bool allow_hedging_symbol; }
enum PortfolioVerdict { PV_Reject=0, PV_Accept=1 }
struct PortfolioDecision { PortfolioVerdict verdict; int priority; string reason; }
```

- `PortfolioDecision Portfolio_Evaluate(const string symbol, const OrderCandidate &c, const SizingDecision &sz, const PortfolioState &ps)`
- `int Portfolio_SelectIntents(const OrderIntent &intents[], const PortfolioState &ps, const PositionSnapshot &existing[], const OrderSnapshot &pending[], OrderIntent &approved[])`
- `int Portfolio_SelectIntents(const OrderIntent &intents[], const PortfolioState &ps, const PositionSnapshot &existing[], OrderIntent &approved[])`

### Position Manager

**Files:** `PositionManager/PM.types.mqh`, `PM.inputs.mqh`, `PM.TradeLifecycle.mqh`, `PM.ExitExecutor.mqh`, `PositionManager.mqh`

```mql5
enum ENUM_PM_TrailMode { PM_TRAIL_NONE=0, PM_TRAIL_BE_ONLY=1, PM_TRAIL_FIXED=2, PM_TRAIL_ATR=3, PM_TRAIL_PERCENT=4 }

enum ENUM_PM_TrailSkip {
   PM_SKIP_NONE=0, PM_SKIP_DISABLED=1, PM_SKIP_SPREAD=2, PM_SKIP_THROTTLE=3,
   PM_SKIP_RATE_LIMIT=4, PM_SKIP_FREEZE=5, PM_SKIP_NOT_TIGHTER=6,
   PM_SKIP_MIN_MOVE=7, PM_SKIP_STOP_LEVEL=8, PM_SKIP_INVALID_DATA=9
}

struct PMTrailConfig {
   ENUM_PM_TrailMode mode; double be_trigger_r; double be_buffer_pts;
   double fixed_pts; double atr_mult; double percent; double min_move_pts;
   int modify_throttle_sec; int max_mod_per_min; double max_spread_pts;
}

struct PMPositionTrack {
   ulong ticket; double initial_risk_dist; datetime last_modify_time;
   datetime mod_window_start; int mod_count_in_window; bool be_applied;
}

struct PMTrailDecision {
   bool should_modify; double new_sl; double new_tp;
   ENUM_PM_TrailSkip skip_reason; string note;
}

struct PMStepResult {
   bool worked; int exits_executed; int cancels_executed; int rearms_executed;
   int trails_executed; bool reverse_requested; EntrySignal reverse_signal;
}
```

- `PMTrailDecision PM_ComputeNextSL(pos, mkt, atr_value, cfg, &track, now)`
- `RetInfo PM_RearmBrackets(pos, mkt, max_retries, &emergency_closed)` / `RetInfo PM_RearmBrackets(pos, mkt, max_retries)`
- `int PM_CancelStaleOrders(symbol, now, default_ttl_sec)`
- `RetInfo PM_ExecuteForcedExit(symbol, reason, note)`
- `RetInfo PM_ProcessStrategyExit(pos, adv, mkt, allow_hedging, &res)`
- `bool PM_Step(symbol, tf, mkt, &res)` / `bool PM_Step(symbol)`
- `RetInfo PM_ForceExit(symbol, reason, note)`
- `bool PM_HasOpenPosition(symbol)`

---

## Layer 5 — Kernel & Logger

**Files:** `Kernel/Logger.mqh`, `Kernel/Kernel.types.mqh`, `Kernel/Kernel.inputs.mqh`, `Kernel/RuntimeKernel.mqh`

```mql5
struct KernelContext {
   datetime now; string symbol; ENUM_TIMEFRAMES timeframe;
   bool is_session_open; double spread; string run_id; bool initialized;
}
```

- `void Logger_Init(const string run_id, const bool to_file)` / `void Logger_Deinit()` / `void Kernel_Log(const string event, const string details="")`
- `bool Kernel_Init()` / `bool Kernel_Deinit(const int reason=0)`
- `bool Kernel_Tick()` / `bool Kernel_Timer()`
- `void Kernel_OnTradeTransaction(const MqlTradeTransaction &trans, const MqlTradeRequest &request, const MqlTradeResult &result)`
- `void Kernel_TriggerKill(const string reason)` / `void Kernel_TogglePause(const bool paused, const string reason)`
