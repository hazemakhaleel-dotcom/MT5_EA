# SHATrade — Block Interfaces (Single Source of Truth)

**Version:** v4.6.6 • **Updated:** December 25, 2026

## Conventions

- Function names, interfaces, configs, and DTOs here match the MQL5 headers under `SHATrade/Core/`, `SHATrade/Strategies/`, and `SHATrade/Platform/MT5/` verbatim.
- **Bucket 1 (`Core/` + `Strategies/`)** contains ZERO MT5 APIs, `<Trade/Trade.mqh>`, `Mql*` structs, MT5 enums, `File*`/`Folder*`/`PrintFormat`, `input` declarations, or `AMP_*` broker code — enforced automatically by [`tests/run_e2e_backtest.py`](tests/run_e2e_backtest.py).
- **Bucket 2 (`Platform/MT5/`)** is the sole place implementing `IPlatformAdapter`, `ILogSink`, `IStateStore`, `MT5_*` translators, `Inputs.mqh`, `Main.mq5`, and the optional `Brokers/AMPFuturesBlock.mqh`.
- Only `Execution` mutates broker orders/positions (through `Platform_*`).
- **Zero temporary struct constructor assignments** (`x = Type();`): every DTO exposes `void Reset()`.
- **Kill-switch rule:** `Exec_PlaceEntry` and `Exec_AttachOrModify` (default `risk_reducing_only=false`) reject with `RC_KILL_ACTIVE`; `Exec_ClosePosition`, `Exec_CancelOrder`, and `Exec_AttachOrModify(..., risk_reducing_only=true)` (strictly initial or tighter SL with unchanged TP and fresh live broker read) remain enabled.

## Core Ports, Reusable Decorator & Plug-and-Play Strategy Interfaces

```mermaid
classDiagram
    class IPlatformAdapter {
        <<interface>>
        +bool GetSymbolMeta(symbol, out)
        +void RefreshDynamicLevels(symbol, meta)
        +bool GetTick(symbol, out)
        +int CopyBars(symbol, tf, count, bars)
        +datetime GetBarTime(symbol, tf, shift)
        +int GetBarsSince(symbol, tf, from_time, to_time)
        +bool IsSessionOpen(symbol, out_open)
        +bool GetAccountInfo(eq, bal, mf)
        +AccountMarginMode GetAccountMode()
        +bool IsConnected()
        +bool IsTradeAllowed()
        +bool CheckMargin(sym, side, vol, price, req)
        +datetime GetServerTime()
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
        +bool LastReadOk()
        +string GetAccountIdentity()
        +void MaintainBroker(symbol_filter, magic_base, filter_magic, suppress_new_tp_mutations)
        +void ClearBrokerHalt()
        +int GetLastErrorCode()
    }

    class CPlatformAdapterDecorator {
        #IPlatformAdapter* m_inner
        #bool HasInner()
        +void SetInner(inner)
        +IPlatformAdapter* Inner()
        +void ClearInner()
    }

    class ILogSink {
        <<interface>>
        +bool Open(run_id, to_file)
        +void Close()
        +void Write(ts, run_id, event, details)
    }

    class IStateStore {
        <<interface>>
        +bool Save(key, payload)
        +bool Load(key, payload)
        +bool Remove(key)
        +bool Exists(key)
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
    IPlatformAdapter <|.. CPlatformAdapterDecorator
    CPlatformAdapterDecorator <|-- CPlatformAdapterAMP
    CPlatformAdapterDecorator o-- IPlatformAdapter : m_inner
    ILogSink <|.. CLogSinkMT5
    IStateStore <|.. CStateStoreMT5
    IStrategy <|.. CEMACrossStrategy
    IEntrySignalBlock <|.. CEntryEMACross
    IExitSignalBlock <|.. CExitEMACross
    IExitSignalBlock <|.. CExitMaxHoldBars
```

---

## Bucket 1 — Core (Platform-Neutral)

### Layer 0 — `Core/Shared/`
**Files:** `TSB.ids.mqh`, `TSB.types.mqh`, `TSB.math.mqh`, `TSB.util.mqh`, `TSB.logger.mqh`, `TSB.persistence.mqh`  
**Deps:** None

```mql5
enum RC { RC_OK=0, RC_SKIPPED=1, RC_RETRYABLE=2, RC_FATAL=3, RC_KILL_ACTIVE=4 }
enum HealthFlag {
   HF_None=0, HF_SpreadTooWide=1, HF_ErrorStorm=2, HF_ReconcileMismatch=4,
   HF_DailyDDReached=8, HF_DataStale=16, HF_LatencyHigh=32,
   HF_Disconnected=64, HF_TradeDisabled=128,
   HF_TotalDDReached=256, HF_ContractExpiring=512, HF_StateSaveFailed=1024
}
enum RetReason {
   RR_None=0, RR_AcceptedAsync=1, RR_AmbiguousSend=2, RR_RequoteOrPrice=3,
   RR_NoChanges=4, RR_PositionClosed=5, RR_InvalidStopsOrPrice=6, RR_MarketClosed=7,
   RR_OrderNotFound=8
}
enum AssetClass { AC_Auto=0, AC_Forex=1, AC_Futures=2, AC_Stocks=3 }
enum DistanceUnitMode { DU_Auto=0, DU_Points=1, DU_Ticks=2 }
enum TriggerPriceMode { TPM_BidAsk=0, TPM_LastOrBidAsk=1 }
enum AccountMarginMode { AM_Netting=0, AM_Hedging=1, AM_Exchange=2 }
enum Timeframe {
   TF_INVALID=-1, TF_CURRENT=0, TF_M1=60, TF_M2=120, TF_M3=180, TF_M4=240,
   TF_M5=300, TF_M6=360, TF_M10=600, TF_M12=720, TF_M15=900, TF_M20=1200,
   TF_M30=1800, TF_H1=3600, TF_H2=7200, TF_H3=10800, TF_H4=14400, TF_H6=21600,
   TF_H8=28800, TF_H12=43200, TF_D1=86400, TF_W1=604800, TF_MN1=2592000
}
enum OrderKind { OK_Market=0, OK_Limit=1, OK_Stop=2, OK_StopLimit=3 }
enum FillPolicy { FP_FOK=0, FP_IOC=1, FP_RETURN=2 }
enum DealDirection { DEAL_DIR_IN=0, DEAL_DIR_OUT=1, DEAL_DIR_INOUT=2, DEAL_DIR_OUT_BY=3 }
enum TradeEventType { TE_None=0, TE_DealAdded=1, TE_OrderChanged=2, TE_PositionChanged=3 }
enum EntrySide { ES_None=0, ES_Long=1, ES_Short=2 }
enum ExitReason {
   XR_None=0, XR_Signal=1, XR_Stop=2, XR_Time=3, XR_Reverse=4,
   XR_Kill=5, XR_DailyDD=6, XR_ErrorStorm=7, XR_SessionEnd=8,
   XR_BracketEmergency=9, XR_ContractExpiry=10
}
#define TSB_MAGIC_BASE ((ulong)900000)
#define TSB_MAGIC_SPAN ((ulong)100)
```

**Universal DTOs (`TSB.types.mqh`, all with `Reset()`):**
- `Bar`: `time, open, high, low, close, volume, spread` (series order: `bars[0]` = newest)
- `TradeEvent`: `type, deal_ticket, order_ticket, position_id, symbol`
- `SymbolMeta`: `symbol, digits, point, tick_size, tick_value, tick_value_loss, contract_size, lot_step, min_lot, max_lot, stop_level_pts, freeze_level_pts, trading_allowed, expiration_time`
- `TickInfo`: `time, bid, ask, last, latency_ms, valid`
- `MarketSnapshot`: `symbol, time, bid, ask, last, spread_pts, spread_units, broker_session_open, broker_session_known, session_open, entry_window_open, flatten_window_active, contract_expiring, expiry_flatten_active, data_valid, latency_ms, account_mode, meta`
- `EntrySignal`: `symbol, side, order_kind, entry_price, sl_price, tp_price, strength_0_100, ttl_sec, magic, strategy_tag`
- `ExitAdvice`: `exit_now, reason, reverse_side, reverse_sl_dist, reverse_tp_dist, reverse_strength, strategy_tag`
- `PositionInfo`: `ticket, position_id, symbol, is_long, volume, open_price, sl, tp, profit, swap, open_time, magic, comment, bracket_deferred, desired_sl, desired_tp, bracket_rearm_failures, last_rearm_time`
- `OrderInfo`: `ticket, symbol, side, kind, volume, price_open, sl, tp, setup_time, expiration, magic, comment`

**Helpers:**
- `RetInfo` (`code, last_error, reason, msg`) builders: `RetOk(msg="OK")`, `RetMake(code, err, msg)`, `RetMakeReason(code, err, reason, msg)`
- `TSB` math: `RoundToStep`, `FloorToStep`, `StepDigits`, `NormalizePrice`, `PointsToOffset`, `PriceToPoints`, `Clamp`, `DistanceUnit(meta, mode)`, `CalcEMA(Bar[], period, shift)`, `CalcEMAPair(Bar[], period, &ema1, &ema2)`, `CalcATR(Bar[], period, shift)`
- `TSB` util: `MagicBase`, `MagicFor`, `IsOwnedMagic`, `PositionKey(pos)`, `TimeframeSeconds(tf)`, `TimeISO(value)` (pure UTC), `DayKey`, `DayOfWeek(ts)` (pure UTC `0=Sun..6=Sat`), `SanitizeKey(raw)`, `ParseUlong`, `ParseLong`, `ParseDouble`, `RCToString`, `HealthMaskToString` (includes `TOTAL_DD`, `EXPIRING`, `STATE_SAVE_FAIL`)
- Logger (`TSB.logger.mqh`): `ILogSink`, `Logger_SetSink`, `Logger_ClearSink`, `Logger_SetTime`, `Logger_Init`, `Logger_Deinit`, `Kernel_Log`
- Persistence (`TSB.persistence.mqh`): `IStateStore` (`Save`, `Load`, `Remove`, `Exists`), `StateStore_Set`, `StateStore_Clear`, `StateStore_HasStore`, `StateStore_Save`, `StateStore_Load`, `StateStore_Remove`, `StateStore_Exists`, `StateStore_MakeKey(symbol, magic_base)`, `StateStore_MakeKey(symbol, magic_base, account_id)`, `StateStore_MakeKey(symbol, magic_base, account_id, instance_id)`, `TSB_FNV1a(text)`

### Layer 1 — `Core/Platform/`
**Files:** `PlatformContract.mqh` (inlines `SendRequest`, `SendResult`, `DealInfo`)  
**Deps:** `Core/Shared/`

- DTOs: `SendRequest` (`side`, `kind`, `filling`), `SendResult` (`partial_fill`, `bracket_deferred`, `accepted_async`, `has_resting_remainder`), `DealInfo` (`direction`)
- Port & decorator: `IPlatformAdapter` (30 methods, `int CopyBars`, `LastReadOk()`, `GetAccountIdentity()`, `MaintainBroker()`, `ClearBrokerHalt()`), `CPlatformAdapterDecorator`, `Platform_SetAdapter`, `Platform_ClearAdapter`, `Platform_HasAdapter`
- Safe `Platform_*` facade: all 30 port methods plus `Platform_CopyBarsAtLeast` (wraps `CopyBars`) and `Platform_GetTimeframeSeconds` (resolves `TF_CURRENT` via `GetDefaultTimeframe` + `TSB::TimeframeSeconds`)

### Layer 2 — `Core/State/` & `Core/MarketPlatform/`
- **State** (`State.types.mqh`, `StateManager.mqh`, L0-only):
  - `StateConfig`: `log_telemetry, telemetry_interval_sec, max_daily_dd_pct, kill_on_daily_dd, max_total_dd_pct, kill_on_total_dd, day_rollover_offset_min, error_storm_count, latency_warn_ms`
  - `Telemetry`: `ticks_processed, entries_sent, exits_sent, cum_pnl, day_start_equity, peak_equity, current_equity, daily_dd_pct, total_dd_pct, cum_slippage_units, slippage_fills, current_day_key, consecutive_errors, total_errors, reconcile_mismatches, health_mask, paused, kill_active, pause_reason, kill_reason, last_tick_latency_ms, last_update_time, last_telemetry_log_time`
  - Functions: `State_PersistRev`, `State_HealthMask`, `State_IsPaused`, `State_KillReason`, `State_CurrentEquity`, `State_PeakEquity`, `State_DayKey`, `State_Init`, `State_RestorePersisted`, `State_IncTick`, `State_UpdateAccount`, `State_ResetTotalDD`, `State_RecordSlippage`, `State_AddHealth`, `State_ClearHealth`, `State_HasHealth`, `State_SetPause`, `State_SetKill`, `State_IsKillActive`, `State_RecordSuccess`, `State_ResetErrorStorm`, `State_RecordError`, `State_RecordExec`, `State_RecordExit`, `State_RecordRealizedPnL`, `State_RecordReconcile`, `State_RecordLatency`, `State_MaybeLogTelemetry` (`tdd`, `avg_slip`), `State_Get`
- **MarketPlatform** (`Market.types.mqh`, `MarketDataPlatform.mqh`, L0+L1):
  - `MarketConfig`: `default_bars, meta_cache_sec, distance_unit, use_session_filter, session_start_min, session_end_min, use_entry_cutoff, entry_cutoff_min, use_daily_break, daily_break_start_min, daily_break_end_min, flatten_friday_only, friday_flatten_min, session_tz_offset_min, expiry_block_days, expiry_flatten_hours, max_stale_sec`
  - Functions: `Market_HMToMin`, `Market_IsAllDigits`, `Market_ParseHHMM(hhmm, fallback_min, allow_24=false)`, `Market_BeginCycleCache`, `Market_EndCycleCache`, `Market_Configure` (precomputes schedule bounds), `Market_ClearCache`, `Market_GetCachedMeta`, `Market_GetBrokerSessionOpen`, `Market_AdjustedTime`, `Market_MinuteOfDay`, `Market_InMinuteRange`, `Market_InCustomSessionWindow`, `Market_InDailyBreak`, `Market_EvalSchedule`, `Market_EvalExpiry`, `Market_InitSymbol`, `Market_Snapshot`, `Market_BarTime` (cycle-cached `bar0`, ordered before `Market_GetBars`), `Market_GetBars` (cross-tick `bar[0]` incremental refresh), `Market_PeriodSeconds`, `Market_BarsSince`

### Layer 3 — `Core/Signals/`, `Core/Risk/`, `Core/Execution/`
- **Signals** (`Signals.types.mqh`, `SignalRegistry.mqh`): `IEntrySignalBlock`, `IExitSignalBlock`, `IStrategy`, `Signals_RegisterEntry`, `Signals_RegisterExit`, `Signals_RegisterStrategy`, `Signals_ClearEntries`, `Signals_ClearExits`, `Signals_BindMagicBaseAll`, `Signals_ResetAll`, `Signals_ClearAll`, `Signals_FindEntries`, `Signals_AdviseExit`
- **Risk** (`Risk.types.mqh`, `RiskManagement.mqh`, L0+L1+L2 `MarketDataPlatform.mqh`):
  - `RiskContext`: adds `distance_unit, max_volume_cap, require_integer_volume, round_turn_cost_per_lot`
  - `SizingDecision`: adds `risk_amount`
  - Functions: `Risk_Bootstrap` (with optional `equity_override`/`margin_free_override`), `Risk_ResolveLotConstraints`, `Risk_CalcStopRiskAmount`, `Risk_CheckMarginVerified`, `Risk_BuildOrderWithMeta`, `Risk_BuildOrder` (uses `Market_GetCachedMeta`), `Risk_BuildIntents` (base & `retry_signals[]` overload; dead `bool &any_retryable` overload removed), `Risk_CalcPositionRiskAmount`, `Risk_CalcOrderRiskAmount`
- **Execution / OMS** (`Execution.types.mqh`, `Execution.brackets.mqh`, `Execution.reconcile.mqh`, `Execution.modify.mqh`, `Execution.recovery.mqh`, `ExecutionOMS.mqh`):
  - `ExecPolicy`: adds `distance_unit, allow_deferred_sl` (default `false`), `allow_naked_entry` (default `false`), `non_blocking_poll` (`Reset()` default `false`; live MT5 `INP_ExecNonBlockingPoll = true`)
  - `ExecReport`: adds `expected_price, slippage_price, slippage_units, recovery_ambiguous`
  - Key helpers: `Exec_DeferredRev`, `Exec_RetryDelay`, `Exec_DeviationToBrokerPoints`, `Exec_GetDeferredBrackets`, `Exec_RestoreDeferredBrackets`, `Exec_FindDeferredIndex`, `Exec_IsBracketSatisfied`, `Exec_RecordAsyncOrder`, `Exec_ReconcileAsyncOrders`, `Exec_RecordEntrySlippage`, `Exec_TryRecoverAfterRetry`, `Exec_PollAmbiguousRecovery`, `Exec_PollPostFillAndBracket`, `Exec_ResolveDeferredLegs`, `Exec_IsStrictlyRiskReducingSL`, `Exec_PlaceEntry`, `Exec_AttachOrModify`, `Exec_ClosePosition` (NETTING `PositionKey`-safe), `Exec_CancelOrder`, `Exec_Reconcile` (flat fast-path)

### Layer 4 — `Core/Portfolio/` & `Core/PositionManager/`
- **Portfolio** (`Portfolio.mqh`, inlines `PortfolioState`):
  - `PortfolioState`: `open_positions, max_concurrent, max_per_symbol, allow_hedging_symbol, account_equity, open_risk_amount, max_total_open_risk_pct, enforce_single_strategy_netting`
  - Functions: `Portfolio_CountSymbolExposure`, `Portfolio_HasOppositeExposure`, `Portfolio_HasDifferentMagicOnSymbol`, `Portfolio_SelectIntents`
- **PositionManager** (`PM.types.mqh`, `PM.TradeLifecycle.mqh`, `PM.ExitExecutor.mqh`, `PositionManager.mqh`):
  - `PMTrailConfig`: adds `distance_unit, trigger_price_mode`
  - Helpers: `PM_TracksRev`, `PM_ExportTracks`, `PM_RestoreTracks`, `PM_ResetForcedBackoff`, `PM_ExecuteForcedWithBackoff`, `PM_Step` (uses zero-copy `State_IsKillActive`/`State_KillReason`; `XR_SessionEnd`, `XR_ContractExpiry`, TP-dropped-in-profit-safe `PM_RearmBrackets` / `PM_ConfirmBracketViaReconcile`, strategy-exit pass-through during deferred re-arm)

### Layer 5 — `Core/Kernel/`
- **Kernel** (`Kernel.types.mqh`, `Kernel.stateio.mqh`, `RuntimeKernel.mqh`):
  - `KernelConfig`: `asset_class, distance_unit, persist_state, max_volume_cap, require_integer_volume, round_turn_cost_per_lot, portfolio_max_open_risk_pct, enforce_single_strategy_netting` (plus core sub-configs); `Kernel_ApplyAssetClassProfile` lives in `Kernel.types.mqh`
  - `Kernel.stateio.mqh`: `Kernel_ResetStateSaveCache`, `Kernel_StateSerializeCount`, `Kernel_SafePersistText`, `Kernel_BuildStateCorePayload`, `Kernel_CommitSavedRevs`, `Kernel_ArchiveCorruptState`, `Kernel_HasRecoveryNonce`, `Kernel_SaveStateImpl` (revision-gated + `State_PeakEquity()` throttle), `Kernel_LoadStateImpl`
  - `RuntimeKernel.mqh`: `Kernel_SaveState`, `Kernel_LoadState` (thin wrappers), `Kernel_ResetTotalDD`, `Kernel_CommitRecoveryNonce`, `Kernel_MagicBase`, `Kernel_MergeSignal`, `Kernel_QueueRetrySignal`, `Kernel_Init`, `Kernel_Deinit`, `Kernel_RunCycle`, `Kernel_RunCycleBody` (zero-copy `State_*` getters), `Kernel_Tick`, `Kernel_Timer`, `Kernel_OnTradeEvent` (256-deal ring dedup), `Kernel_TriggerKill`, `Kernel_ClearKill`, `Kernel_ResetErrorStorm`, `Kernel_TogglePause`

---

## Bucket 1 — Strategies (Plug-and-Play)

- `Strategies/EMACross/EMACrossStrategy.mqh`: inlined `EMACrossConfig`; typed zero-alloc `CBarDedupCache` (parallel `m_syms[]`/`m_tfs[]`/`m_dirs[]`/`m_bars[]`), `EMACross_EvalCross`, `CEntryEMACross`, `CExitEMACross`, `CEMACrossStrategy`
- `Strategies/Common/MaxHoldExit.mqh`: `MaxHoldConfig`, `CExitMaxHoldBars`

---

## Bucket 2 — `Platform/MT5/` (Platform-Bound)

- **`AdapterMT5.mqh`**:
  - Converters: `MT5_ClassifyRetcode`, `MT5_ToTimeframe`, `MT5_FromTimeframe`, `MT5_ToFillPolicy`, `MT5_FromFillPolicy`, `MT5_ToOrderType`, `MT5_FromOrderType`, `MT5_ToDealDirection`, `MT5_TranslateTradeEvent`, `MT5_ResolveFillingWithMode`, `MT5_ResolveFilling`, `MT5_BuildFillCandidates` (`exec_mode` overload + wrapper; `ORDER_FILLING_RETURN` restricted to pending/`EXCHANGE`), `MT5_PingMs`
  - Implementations: `CLogSinkMT5` (`ILogSink`), `CStateStoreMT5` (`IStateStore`, atomic `.tmp` → `FileMove FILE_REWRITE` → `.dat`), `CPlatformAdapterMT5` (`IPlatformAdapter`, 30 interface methods; reusable `CTrade m_trade`, 1-min `IsSessionOpen` cache + `ResetCaches()`, empty-list early returns in `GetOpenPositions`/`GetOpenOrders`, prefers `real_volume`, sets `bracket_deferred` on async `PLACED`, exposes `expiration_time` & `tick.last`, 31-char comment truncation, `INVALID_FILL` fallback)
  - Binder: `PlatformMT5_Bind()` (calls `g_mt5_adapter.ResetCaches()` and binds `g_mt5_adapter`, `g_mt5_log_sink`, `g_mt5_state_store`)
- **`Brokers/AMPFuturesBlock.mqh`** (Optional Bucket 2 broker plugin extending `CPlatformAdapterDecorator`):
  - `AMPFuturesConfig`: `enabled=false, apply_margin_cutoff=true, entry_cutoff_min=930, flatten_min=945, cme_break_start_min=960, cme_break_end_min=1020, server_to_ct_offset_min=0, margin_safety_mult=2.0, min_margin_per_contract=0.0, use_resting_limit_tp=false, expiry_block_days=3, expiry_flatten_hours=24, magic_base=0, symbol="", instance_id="", persist_state=true`
  - Helpers: `AMP_IsCancelConfirmed(ret)`, `AMP_IsSyncCorrectionDeal(info)`, `AMP_IsTPOrderComment(comment)`, `AMP_ParseTPTicket(comment)`, `AMP_ApplyConfig(cfg, amp)` (preserves explicit non-zero user expiry overrides), `AMP_ResetDisabledSweepState()`, `AMP_SweepOrphanRestingTPsIfDisabled(magic_base)`, `AMP_RetryDisabledOrphanSweepIfPending()`
  - Decorator & binding: `CPlatformAdapterAMP : public CPlatformAdapterDecorator` (10 overrides; extracted `FindPositionByKey` & `MakeTPDeferred`, lazy `CanMutateSymbol` in `MaintainBroker`, duplicate-TP dedup, flipped-side cancel-only, Kill/session guards, `OK_AMP_TP_DEFERRED`, `AMP_TP_UPDATED`, scoped orphan pruning), `AMP_Bind(amp)`, `AMP_Unbind(magic_base = 0, cancel_resting_tps = false, only_orphans = false)`
- **`Inputs.mqh`**: Centralized MT5 `input group` UI parameters (`98` non-group inputs, down from `105`: `6` `"HH:MM"` Market strings + `8` AMP inputs + 4 nonce-gated recovery inputs; all comments `<= 63` chars), incl. `Broker: AMP Futures (Optional)`
- **`Main.mqh`**: Composition root including `Inputs`, `AdapterMT5`, `RuntimeKernel`, `Brokers/AMPFuturesBlock`, active strategies
- **`Main.mq5`**: Thin MT5 EA entrypoint (`v4.66`; parses `"HH:MM"` inputs with `Market_ParseHHMM(...)`; validates general & AMP cutoffs; disables `persist_state` under `MQL_TESTER`; conditional `AMP_ApplyConfig`/`AMP_Bind` + `AMP_SweepOrphanRestingTPsIfDisabled`, `Kernel_Init` applies `AssetClass` profile, `AMP_Unbind` on `OnDeinit`)
