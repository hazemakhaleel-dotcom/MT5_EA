//+------------------------------------------------------------------+
//| RuntimeKernel.mqh                                                |
//| Control plane: Reconcile -> Gates -> PM -> Entries -> Record     |
//+------------------------------------------------------------------+
#ifndef RUNTIMEKERNEL_MQH
#define RUNTIMEKERNEL_MQH

#include "Kernel.types.mqh"
#include "Kernel.inputs.mqh"
#include "Logger.mqh"
#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Adapter/AdapterMQL5.mqh"
#include "../State/StateManager.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Signals/EntrySignals.mqh"
#include "../Signals/ExitSignals.mqh"
#include "../Risk/RiskManagement.mqh"
#include "../Portfolio/Portfolio.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../PositionManager/PositionManager.mqh"

static KernelContext g_kernel_ctx;

inline string Kernel_ResolveSymbol()
  {
   return(INP_KernelSymbol != "" ? INP_KernelSymbol : Adapter_ChartSymbol());
  }

inline ENUM_TIMEFRAMES Kernel_ResolveTF()
  {
   if(INP_KernelTimeframe != PERIOD_CURRENT)
      return(INP_KernelTimeframe);
   if(INP_MarketDefaultTF != PERIOD_CURRENT)
      return(INP_MarketDefaultTF);
   return(Adapter_ChartPeriod());
  }

inline ulong Kernel_MagicBase()
  {
   return(TSB::MagicBase(INP_KernelMagicBase));
  }

inline ExecPolicy Kernel_BuildExecPolicy()
  {
   ExecPolicy pol;
   pol.deviation_pts    = INP_ExecMaxDeviationPts;
   pol.max_spread_pts   = INP_ExecMaxSpreadPts;
   pol.filling          = INP_ExecPreferredFilling;
   pol.auto_filling     = INP_ExecAutoFilling;
   pol.max_retries      = INP_ExecMaxRetries;
   pol.retry_backoff_ms = INP_ExecRetryBackoffMs;
   pol.fill_poll_ms     = INP_ExecFillPollMs;
   return(pol);
  }

inline void Kernel_TriggerKill(const string reason)
  {
   State_SetKill(true, reason);
   Kernel_Log("KILL_ON", StringFormat("reason=%s", reason));
   PM_ForceExit("", XR_Kill, reason);
   ReconcileReport rep;
   Exec_Reconcile(rep, Kernel_MagicBase(), INP_KernelFilterMagic);
  }

inline void Kernel_TogglePause(const bool paused, const string reason)
  {
   State_SetPause(paused, reason);
   Kernel_Log("PAUSE_TOGGLE", StringFormat("paused=%d reason=%s", (paused ? 1 : 0), reason));
  }

inline bool Kernel_Init()
  {
   const datetime now = Adapter_TradeServerTime();
   const ulong seed   = (now > 0 ? (ulong)now : Adapter_GetTickCountMs());
   const string run_id = StringFormat("R%llu", seed);

   Logger_Init(run_id, INP_KernelLogToFile);

   g_kernel_ctx = KernelContext();
   g_kernel_ctx.symbol    = Kernel_ResolveSymbol();
   g_kernel_ctx.timeframe = Kernel_ResolveTF();
   g_kernel_ctx.run_id    = run_id;
   g_kernel_ctx.now       = now;

   Market_ClearCache();
   Exec_ClearCache();
   Exec_SetMagicFilter(Kernel_MagicBase(), INP_KernelFilterMagic);
   PM_ClearState();

   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   Adapter_AccountInfo(equity, balance, margin_free);
   State_Init(equity, now);

   if(INP_KernelStartPaused)
      State_SetPause(true, "INPUT_START_PAUSED");
   if(INP_KernelStartKill)
      State_SetKill(true, "INPUT_START_KILL");

   if(!Market_InitSymbol(g_kernel_ctx.symbol, g_kernel_ctx.timeframe))
      Kernel_Log("KERNEL_WARN", StringFormat("sym=%s msg=PRELOAD_INCOMPLETE", g_kernel_ctx.symbol));

   ReconcileReport rep;
   Exec_Reconcile(rep, Kernel_MagicBase(), INP_KernelFilterMagic);

   g_kernel_ctx.initialized = true;
   Kernel_Log("KERNEL_INIT", StringFormat("sym=%s tf=%d entry_blocks=%d exit_blocks=%d equity=%.2f magic_base=%llu",
              g_kernel_ctx.symbol, (int)g_kernel_ctx.timeframe,
              Signals_EntryBlockCount(), Signals_ExitBlockCount(),
              equity, Kernel_MagicBase()));
   return(true);
  }

inline bool Kernel_Deinit(const int reason = 0)
  {
   if(g_kernel_ctx.initialized)
     {
      Telemetry st;
      State_Get(st);
      Kernel_Log("KERNEL_DEINIT", StringFormat("reason=%d ticks=%d entries=%d exits=%d pnl=%.2f errors=%d",
                 reason, st.ticks_processed, st.entries_sent, st.exits_sent,
                 st.cum_pnl, st.total_errors));
     }
   g_kernel_ctx.initialized = false;
   Logger_Deinit();
   return(true);
  }

inline bool Kernel_RunCycle()
  {
   if(!g_kernel_ctx.initialized)
      return(false);

   State_IncTick();

   const string sym         = g_kernel_ctx.symbol;
   const ENUM_TIMEFRAMES tf = g_kernel_ctx.timeframe;
   const ulong magic_base   = Kernel_MagicBase();

   // 1. Reconcile broker vs OMS cache (single source of truth).
   ReconcileReport recon;
   Exec_Reconcile(recon, magic_base, INP_KernelFilterMagic);

   // 2. Refresh account metrics & connection health.
   const datetime server_now = Adapter_TradeServerTime();
   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   if(Adapter_AccountInfo(equity, balance, margin_free))
      State_UpdateAccount(equity, balance, margin_free, server_now);

   if(!Adapter_IsConnected())
      State_AddHealth(HF_Disconnected);
   else
      State_ClearHealth(HF_Disconnected);

   // 3. Snapshot market data & run tick latency probe.
   MarketSnapshot mkt;
   const bool snap_ok = Market_Snapshot(sym, mkt);
   State_RecordLatency(mkt.latency_ms);
   if(State_HasHealth((uint)HF_LatencyHigh))
      Kernel_Log("HEALTH_LATENCY_WARN", StringFormat("sym=%s latency_ms=%llu", sym, mkt.latency_ms));

   if(!snap_ok || !mkt.data_valid)
      State_AddHealth(HF_DataStale);
   else
      State_ClearHealth(HF_DataStale);

   if(snap_ok && INP_ExecMaxSpreadPts > 0.0 && mkt.spread_pts > INP_ExecMaxSpreadPts)
      State_AddHealth(HF_SpreadTooWide);
   else if(snap_ok)
      State_ClearHealth(HF_SpreadTooWide);

   g_kernel_ctx.now             = (mkt.time > 0 ? mkt.time : server_now);
   g_kernel_ctx.is_session_open = mkt.session_open;
   g_kernel_ctx.spread          = mkt.spread_pts;

   // 4. Gate Pass A (before PM): only Kill redirects to full flatten.
   Telemetry st;
   State_Get(st);
   if(st.kill_active)
     {
      PM_ForceExit("", XR_Kill, st.kill_reason);
      ReconcileReport post_kill;
      Exec_Reconcile(post_kill, magic_base, INP_KernelFilterMagic);
      return(true);
     }

   PMStepResult pm_res;
   PM_Step(sym, tf, mkt, pm_res);

   // 5. Gate Pass B (before Entry): enforce ALL gates.
   State_Get(st);
   string block_reason = "";
   if(st.kill_active)
      block_reason = "KILL_ACTIVE";
   else if(st.paused)
      block_reason = "PAUSED";
   else if(State_HasHealth((uint)HF_Disconnected))
      block_reason = "DISCONNECTED";
   else if(!snap_ok || !mkt.data_valid || State_HasHealth((uint)HF_DataStale))
      block_reason = "DATA_STALE";
   else if(!mkt.session_open)
      block_reason = "SESSION_CLOSED";
   else if(State_HasHealth((uint)HF_SpreadTooWide))
      block_reason = "SPREAD_TOO_WIDE";
   else if(State_HasHealth((uint)HF_DailyDDReached))
      block_reason = "DAILY_DD_REACHED";
   else if(State_HasHealth((uint)HF_ErrorStorm))
      block_reason = "ERROR_STORM";
   else if(State_HasHealth((uint)HF_ReconcileMismatch))
      block_reason = "RECON_MISMATCH";

   static string last_gate_reason = "";
   if(block_reason != "")
     {
      if(block_reason != last_gate_reason)
        {
         last_gate_reason = block_reason;
         Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=%s health=%s",
                    sym, block_reason, TSB::HealthMaskToString(st.health_mask)));
        }
      return(true);
     }
   last_gate_reason = "";

   // 6. Entry Pipeline: Signals -> Risk -> Portfolio -> Execution.
   EntrySignal signals[];
   int sig_count = Signals_FindEntries(sym, tf, mkt, signals);

   // Merge reversal signal without creating a duplicate same-bar entry.
   if(pm_res.reverse_requested &&
      (pm_res.reverse_signal.side == ES_Long || pm_res.reverse_signal.side == ES_Short))
     {
      int dup_idx = -1;
      for(int i = 0; i < sig_count; ++i)
        {
         if(signals[i].symbol == pm_res.reverse_signal.symbol &&
            signals[i].side == pm_res.reverse_signal.side &&
            signals[i].strategy_tag == pm_res.reverse_signal.strategy_tag)
           {
            dup_idx = i;
            break;
           }
        }
      if(dup_idx >= 0)
        {
         signals[dup_idx] = pm_res.reverse_signal;
        }
      else
        {
         ArrayResize(signals, sig_count + 1);
         signals[sig_count] = pm_res.reverse_signal;
         sig_count++;
        }
     }

   if(sig_count <= 0)
      return(true);

   for(int i = 0; i < sig_count; ++i)
     {
      Kernel_Log("ENTRY_SIGNAL", StringFormat("sym=%s side=%d strength=%d tag=%s",
                 signals[i].symbol, (int)signals[i].side,
                 signals[i].strength_0_100, signals[i].strategy_tag));
     }

   RiskContext rc;
   Risk_Bootstrap(rc);
   OrderIntent intents[];
   if(Risk_BuildIntents(rc, signals, magic_base, intents) <= 0)
      return(true);

   PositionSnapshot existing[];
   Exec_GetCachedPositions("", existing);
   OrderSnapshot pending[];
   Exec_GetCachedOrders("", pending);

   PortfolioState ps;
   ps.open_positions       = ArraySize(existing) + ArraySize(pending);
   ps.max_concurrent       = INP_PortfolioMaxConcurrent;
   ps.max_per_symbol       = INP_PortfolioMaxPerSymbol;
   ps.allow_hedging_symbol = INP_PortfolioAllowHedgingSymbol;

   OrderIntent approved[];
   const int approved_count = Portfolio_SelectIntents(intents, ps, existing, pending, approved);
   if(approved_count <= 0)
      return(true);

   const ExecPolicy pol = Kernel_BuildExecPolicy();
   for(int i = 0; i < approved_count; ++i)
     {
      ExecRequest req;
      req.cand       = approved[i].cand;
      req.lots       = approved[i].sizing.lots;
      req.price      = Exec_IsPendingOrderType(approved[i].cand.order_type)
                       ? approved[i].cand.entry_price
                       : (approved[i].cand.side == ES_Long ? mkt.ask : mkt.bid);
      req.sl         = approved[i].sizing.sl_price;
      req.tp         = approved[i].sizing.tp_price;
      req.magic      = approved[i].magic;
      req.comment    = approved[i].comment;
      req.expiration = (approved[i].cand.ttl_sec > 0 ? (mkt.time + approved[i].cand.ttl_sec) : 0);

      const ExecReport report = Exec_PlaceEntry(pol, req);
      State_RecordExec(report);
     }

   if(Exec_IsDirty())
     {
      ReconcileReport post_entry;
      Exec_Reconcile(post_entry, magic_base, INP_KernelFilterMagic);
     }

   return(true);
  }

inline bool Kernel_Tick()
  {
   return(Kernel_RunCycle());
  }

inline bool Kernel_Timer()
  {
   return(Kernel_RunCycle());
  }

inline void Kernel_OnTradeTransaction(const MqlTradeTransaction &trans,
                                      const MqlTradeRequest &request,
                                      const MqlTradeResult &result)
  {
   if(trans.type == TRADE_TRANSACTION_DEAL_ADD && trans.deal > 0)
     {
      DealInfo info;
      if(Adapter_GetDealInfo(trans.deal, info))
        {
         if(INP_KernelFilterMagic && !TSB::IsOwnedMagic(info.magic, Kernel_MagicBase()))
            return;

         Exec_MarkDirty();
         if(info.entry == DEAL_ENTRY_IN)
           {
            const double entry_cost = info.swap + info.commission + info.fee;
            if(entry_cost != 0.0)
               State_RecordRealizedPnL(entry_cost);
           }
         else if(info.entry == DEAL_ENTRY_OUT ||
                 info.entry == DEAL_ENTRY_INOUT ||
                 info.entry == DEAL_ENTRY_OUT_BY)
           {
            const double net_pnl = info.profit + info.swap + info.commission + info.fee;
            State_RecordRealizedPnL(net_pnl);
            Kernel_Log("DEAL_CLOSED", StringFormat("sym=%s deal=%llu pos=%llu pnl=%.2f",
                       info.symbol, info.deal_ticket, info.position_id, net_pnl));
           }
        }
      return;
     }

   if(trans.type == TRADE_TRANSACTION_ORDER_ADD ||
      trans.type == TRADE_TRANSACTION_ORDER_UPDATE ||
      trans.type == TRADE_TRANSACTION_ORDER_DELETE ||
      trans.type == TRADE_TRANSACTION_POSITION)
     {
      Exec_MarkDirty();
     }
  }

#endif // RUNTIMEKERNEL_MQH
