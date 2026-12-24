//+------------------------------------------------------------------+
//| PM.ExitExecutor.mqh                                              |
//| Forced exits and strategy exit/reversal handoff (via Execution)  |
//+------------------------------------------------------------------+
#ifndef PM_EXITEXECUTOR_MQH
#define PM_EXITEXECUTOR_MQH

#include "PM.types.mqh"
#include "../Execution/Execution.types.mqh"
#include "../Execution/Execution.reconcile.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../State/StateManager.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.logger.mqh"

static ulong      g_pm_settle_keys[16];
static ulong      g_pm_settle_start_ms[16];
static ulong      g_pm_settle_win_ms[16];
static ulong      g_pm_pending_rev_key  = 0;
static string     g_pm_pending_rev_sym  = "";
static datetime   g_pm_pending_rev_time = 0;
static ExitAdvice g_pm_pending_rev_adv;

inline void PM_ClearPendingReverse()
  {
   g_pm_pending_rev_key  = 0;
   g_pm_pending_rev_sym  = "";
   g_pm_pending_rev_time = 0;
   g_pm_pending_rev_adv.Reset();
  }

inline void PM_ClearCloseSettling()
  {
   for(int i = 0; i < 16; ++i)
     {
      g_pm_settle_keys[i]     = 0;
      g_pm_settle_start_ms[i] = 0;
      g_pm_settle_win_ms[i]   = 0;
     }
   PM_ClearPendingReverse();
  }

inline bool PM_IsCloseSettling(const ulong pos_key, const ulong now_ms)
  {
   if(pos_key == 0 || now_ms == 0)
      return(false);
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_settle_keys[i] == pos_key)
        {
         if(now_ms >= g_pm_settle_start_ms[i] &&
            (now_ms - g_pm_settle_start_ms[i]) < g_pm_settle_win_ms[i])
            return(true);
         g_pm_settle_keys[i] = 0;
         return(false);
        }
     }
   return(false);
  }

inline void PM_MarkCloseSettling(const ulong pos_key, const ulong now_ms, const ulong win_ms)
  {
   if(pos_key == 0 || now_ms == 0 || win_ms == 0)
      return;
   int slot = -1;
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_settle_keys[i] == pos_key)
        {
         slot = i;
         break;
        }
      if(slot < 0 && g_pm_settle_keys[i] == 0)
         slot = i;
     }
   if(slot < 0)
      slot = 0;
   g_pm_settle_keys[slot]     = pos_key;
   g_pm_settle_start_ms[slot] = now_ms;
   g_pm_settle_win_ms[slot]   = win_ms;
  }

inline void PM_ClearCloseSettlingKey(const ulong pos_key)
  {
   if(pos_key == 0)
      return;
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_settle_keys[i] == pos_key)
        {
         g_pm_settle_keys[i]     = 0;
         g_pm_settle_start_ms[i] = 0;
         g_pm_settle_win_ms[i]   = 0;
        }
     }
  }

inline void PM_EmitReverseSignal(const string sym,
                                 const ExitAdvice &adv,
                                 const MarketSnapshot &mkt,
                                 const bool allow_hedging,
                                 PMStepResult &res)
  {
   if(State_IsKillActive() || res.reverse_count >= 8 ||
      (adv.reverse_side != ES_Long && adv.reverse_side != ES_Short))
      return;

   MarketSnapshot rev_mkt = mkt;
   MarketSnapshot fresh_mkt;
   if(Market_Snapshot(sym, fresh_mkt) && fresh_mkt.data_valid)
      rev_mkt = fresh_mkt;

   const bool can_hedge = (rev_mkt.account_mode == AM_Hedging && allow_hedging);
   const bool flat_ok   = (can_hedge || !Exec_HasOpenPosition(sym));
   if(flat_ok && adv.reverse_sl_dist > 0.0)
     {
      const bool   rev_long = (adv.reverse_side == ES_Long);
      const double entry_px = TSB::NormalizePrice(
         rev_long ? rev_mkt.ask : rev_mkt.bid, rev_mkt.meta.tick_size, rev_mkt.meta.digits);
      const double sl_px = TSB::NormalizePrice(
         rev_long ? (entry_px - adv.reverse_sl_dist) : (entry_px + adv.reverse_sl_dist),
         rev_mkt.meta.tick_size, rev_mkt.meta.digits);
      const double tp_px = (adv.reverse_tp_dist > 0.0
         ? TSB::NormalizePrice(
              rev_long ? (entry_px + adv.reverse_tp_dist) : (entry_px - adv.reverse_tp_dist),
              rev_mkt.meta.tick_size, rev_mkt.meta.digits)
         : 0.0);

      const int slot = res.reverse_count;
      res.reverse_signals[slot].Reset();
      res.reverse_signals[slot].symbol         = sym;
      res.reverse_signals[slot].side           = adv.reverse_side;
      res.reverse_signals[slot].order_kind     = OK_Market;
      res.reverse_signals[slot].entry_price    = entry_px;
      res.reverse_signals[slot].sl_price       = sl_px;
      res.reverse_signals[slot].tp_price       = tp_px;
      res.reverse_signals[slot].strength_0_100 = (adv.reverse_strength > 0 ? adv.reverse_strength : 70);
      res.reverse_signals[slot].strategy_tag   = (adv.strategy_tag != "" ? adv.strategy_tag : "REVERSE");
      res.reverse_count++;
      res.reverse_requested = true;
     }
  }

inline void PM_FlushPendingReverse(const string symbol,
                                   const MarketSnapshot &mkt,
                                   const bool allow_hedging,
                                   PMStepResult &res)
  {
   if(g_pm_pending_rev_key == 0 || g_pm_pending_rev_sym != symbol)
      return;
   PositionInfo live[];
   const int np = Exec_GetCachedPositions(symbol, live);
   for(int i = 0; i < np; ++i)
     {
      if(TSB::PositionKey(live[i]) == g_pm_pending_rev_key || live[i].ticket == g_pm_pending_rev_key)
        {
         if(g_pm_pending_rev_time > 0 && mkt.time > 0 && ((long)mkt.time - (long)g_pm_pending_rev_time) > 30)
            PM_ClearPendingReverse();
         return; // Still settling
        }
     }
   const ExitAdvice adv = g_pm_pending_rev_adv;
   PM_ClearCloseSettlingKey(g_pm_pending_rev_key);
   PM_ClearPendingReverse();
   State_RecordExit(0.0);
   res.worked = true;
   res.exits_executed++;
   PM_EmitReverseSignal(symbol, adv, mkt, allow_hedging, res);
  }

inline RetInfo PM_ExecuteForcedExit(const string symbol,
                                    const ExitReason reason,
                                    const string note)
  {
   if(reason == XR_None)
      return(RetMake(RC_SKIPPED, 0, "NO_REASON"));

   if(!Platform_IsConnected())
      return(RetMake(RC_RETRYABLE, 0, "FORCED_EXIT_DISCONNECTED"));

   // P1-EX7: Always reconcile live broker state before forced exit so external/newly-filled positions are never missed.
   ReconcileReport pre_rep;
   if(!Exec_Reconcile(pre_rep))
      return(RetMake(RC_RETRYABLE, 0, "FORCED_EXIT_RECON_FAILED"));

   bool any_action = false;
   RetInfo first_err = RetOk("FORCED_EXIT");

   // Cancel pending orders first so nothing fills during flatten.
   OrderInfo orders[];
   const int no = Exec_GetCachedOrders(symbol, orders);
   for(int i = 0; i < no; ++i)
     {
      RetInfo cr = Exec_CancelOrder(orders[i].ticket);
      any_action = true;
      if(cr.code != RC_OK && cr.code != RC_SKIPPED)
        {
         State_RecordError(cr);
         if(first_err.code == RC_OK)
            first_err = cr;
        }
     }

   PositionInfo positions[];
   const int np = Exec_GetCachedPositions(symbol, positions);
   for(int i = 0; i < np; ++i)
     {
      RetInfo clr = Exec_ClosePosition(positions[i].ticket, positions[i].symbol);
      any_action = true;
      if(clr.code == RC_OK)
        {
         State_RecordExit(0.0);
         Kernel_Log("PM_EXIT_FORCED", StringFormat("sym=%s ticket=%llu reason=%d note=%s",
                    positions[i].symbol, positions[i].ticket, (int)reason, note));
        }
      else if(clr.code != RC_SKIPPED)
        {
         if(clr.msg != "CLOSE_SETTLING_ASYNC")
            State_RecordError(clr);
         if(first_err.code == RC_OK)
            first_err = clr;
        }
     }

   if(any_action)
     {
      ReconcileReport rep;
      Exec_Reconcile(rep);
     }

   return(first_err);
  }

// Closes via Execution and hands reversal signal back to Kernel with fresh post-close SL/TP geometry.
inline RetInfo PM_ProcessStrategyExit(const PositionInfo &pos,
                                      const ExitAdvice &adv,
                                      const MarketSnapshot &mkt,
                                      const bool allow_hedging,
                                      PMStepResult &res)
  {
   const ulong pos_key = TSB::PositionKey(pos);
   const ulong now_ms  = Platform_GetTickCountMs();
   if(PM_IsCloseSettling(pos_key, now_ms))
      return(RetMake(RC_SKIPPED, 0, "CLOSE_SETTLING_WAIT"));

   RetInfo close_ret = Exec_ClosePosition(pos.ticket, pos.symbol);
   if(close_ret.code != RC_OK)
     {
      if(close_ret.msg == "CLOSE_SETTLING_ASYNC")
        {
         const ulong settle_win = (ulong)MathMax(1000, g_exec_policy.fill_poll_ms);
         PM_MarkCloseSettling(pos_key, now_ms, settle_win);
         if(adv.reason == XR_Reverse)
           {
            g_pm_pending_rev_key  = pos_key;
            g_pm_pending_rev_sym  = pos.symbol;
            g_pm_pending_rev_time = mkt.time;
            g_pm_pending_rev_adv  = adv;
           }
        }
      else if(close_ret.code != RC_SKIPPED)
         State_RecordError(close_ret);
      return(close_ret);
     }
   PM_ClearCloseSettlingKey(pos_key);

   res.worked = true;
   res.exits_executed++;
   State_RecordExit(0.0);

   ReconcileReport rep;
   Exec_Reconcile(rep);

   if(adv.reason == XR_Reverse)
     {
      Kernel_Log("PM_REVERSE", StringFormat("sym=%s closed=%llu rev_side=%d tag=%s",
                 pos.symbol, pos.ticket, (int)adv.reverse_side, adv.strategy_tag));

      PM_EmitReverseSignal(pos.symbol, adv, mkt, allow_hedging, res);
     }
   else
     {
      Kernel_Log("PM_EXIT_STRATEGY", StringFormat("sym=%s closed=%llu reason=%d tag=%s",
                 pos.symbol, pos.ticket, (int)adv.reason, adv.strategy_tag));
     }

   return(close_ret);
  }

#endif // PM_EXITEXECUTOR_MQH
