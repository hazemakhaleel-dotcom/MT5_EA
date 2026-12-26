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
static ulong      g_pm_pending_rev_key[8];
static string     g_pm_pending_rev_sym[8];
static datetime   g_pm_pending_rev_time[8];
static int        g_pm_pending_rev_ticks[8];
static ExitAdvice g_pm_pending_rev_adv[8];

inline void PM_ClearPendingReverseAt(const int idx)
  {
   if(idx < 0 || idx >= 8)
      return;
   g_pm_pending_rev_key[idx]  = 0;
   g_pm_pending_rev_sym[idx]  = "";
   g_pm_pending_rev_time[idx]  = 0;
   g_pm_pending_rev_ticks[idx] = 0;
   g_pm_pending_rev_adv[idx].Reset();
  }

inline void PM_ClearPendingReverse()
  {
   for(int i = 0; i < 8; ++i)
      PM_ClearPendingReverseAt(i);
  }

inline void PM_QueuePendingReverse(const ulong pos_key, const string sym, const datetime t, const ExitAdvice &adv)
  {
   if(pos_key == 0 || sym == "")
      return;
   int slot = -1;
   for(int i = 0; i < 8; ++i)
     {
      if(g_pm_pending_rev_key[i] == pos_key)
        {
         slot = i;
         break;
        }
      if(slot < 0 && g_pm_pending_rev_key[i] == 0)
         slot = i;
     }
   if(slot < 0)
     {
      slot = 0;
      for(int i = 1; i < 8; ++i)
        {
         if(g_pm_pending_rev_time[i] < g_pm_pending_rev_time[slot])
            slot = i;
        }
     }
   g_pm_pending_rev_key[slot]  = pos_key;
   g_pm_pending_rev_sym[slot]  = sym;
   g_pm_pending_rev_time[slot]  = t;
   g_pm_pending_rev_ticks[slot] = 0;
   g_pm_pending_rev_adv[slot]   = adv;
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
     {
      slot = 0;
      for(int i = 1; i < 16; ++i)
        {
         if(g_pm_settle_start_ms[i] < g_pm_settle_start_ms[slot])
            slot = i;
        }
     }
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

inline bool PM_EmitReverseSignal(const string sym,
                                 const ExitAdvice &adv,
                                 const MarketSnapshot &mkt,
                                 const bool allow_hedging,
                                 PMStepResult &res)
  {
   if(State_IsKillActive() || res.reverse_count >= 8 ||
      (adv.reverse_side != ES_Long && adv.reverse_side != ES_Short))
      return(false);

   MarketSnapshot rev_mkt = mkt;
   MarketSnapshot fresh_mkt;
   if(Market_Snapshot(sym, fresh_mkt) && fresh_mkt.data_valid)
      rev_mkt = fresh_mkt;

   const bool can_hedge = (rev_mkt.account_mode == AM_Hedging && allow_hedging);
   const bool flat_ok   = (can_hedge || !Exec_HasOpenPosition(sym));
   const bool quote_ok  = (rev_mkt.data_valid && TSB::IsFinite(rev_mkt.bid) && TSB::IsFinite(rev_mkt.ask) &&
                           rev_mkt.bid > 0.0 && rev_mkt.ask > 0.0 && rev_mkt.ask >= rev_mkt.bid);
   const bool dist_ok   = (TSB::IsFinite(adv.reverse_sl_dist) && adv.reverse_sl_dist > 0.0 &&
                           TSB::IsFinite(adv.reverse_tp_dist) && adv.reverse_tp_dist >= 0.0);
   if(flat_ok && quote_ok && dist_ok)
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
      res.reverse_signals[slot].magic          = adv.magic;
      res.reverse_count++;
      res.reverse_requested = true;
      return(true);
     }
   return(false);
  }

inline void PM_FlushPendingReverse(const string symbol,
                                   const MarketSnapshot &mkt,
                                   const bool allow_hedging,
                                   PMStepResult &res)
  {
   PositionInfo live[];
   const int np = Exec_GetCachedPositions(symbol, live);
   for(int s = 0; s < 8; ++s)
     {
      if(g_pm_pending_rev_key[s] == 0 || g_pm_pending_rev_sym[s] != symbol)
         continue;
      bool still_open = false;
      for(int i = 0; i < np; ++i)
        {
         if(TSB::PositionKey(live[i]) == g_pm_pending_rev_key[s] || live[i].ticket == g_pm_pending_rev_key[s])
           {
            still_open = true;
            break;
           }
        }
      g_pm_pending_rev_ticks[s]++;
      const bool rev_clk_adv = (g_pm_pending_rev_time[s] > 0 && mkt.time > g_pm_pending_rev_time[s]);
      const bool expired = ((rev_clk_adv && ((long)mkt.time - (long)g_pm_pending_rev_time[s]) > 30) ||
                            (!rev_clk_adv && g_pm_pending_rev_ticks[s] >= 30));
      if(still_open)
        {
         if(expired)
            PM_ClearPendingReverseAt(s);
         continue;
        }
      if(State_IsKillActive())
        {
         PM_ClearCloseSettlingKey(g_pm_pending_rev_key[s]);
         PM_ClearPendingReverseAt(s);
         continue;
        }
      const ExitAdvice adv = g_pm_pending_rev_adv[s];
      const bool emitted = PM_EmitReverseSignal(symbol, adv, mkt, allow_hedging, res);
      if(emitted || expired)
        {
         PM_ClearCloseSettlingKey(g_pm_pending_rev_key[s]);
         PM_ClearPendingReverseAt(s);
         if(emitted)
           {
            State_RecordExit(0.0);
            res.worked = true;
            res.exits_executed++;
           }
        }
     }
  }

static string g_pm_ac_syms[];
static int    g_pm_ac_cnt[];

inline int PM_FindAsyncCancelDeferIndex(const string symbol)
  {
   const int n = ArraySize(g_pm_ac_syms);
   for(int i = 0; i < n; ++i)
     {
      if(g_pm_ac_syms[i] == symbol)
         return(i);
     }
   return(-1);
  }

inline void PM_ResetAsyncCancelDefer(const string symbol = "")
  {
   if(symbol == "")
     {
      ArrayResize(g_pm_ac_syms, 0);
      ArrayResize(g_pm_ac_cnt, 0);
      return;
     }
   const int idx = PM_FindAsyncCancelDeferIndex(symbol);
   if(idx < 0)
      return;
   const int last = ArraySize(g_pm_ac_syms) - 1;
   if(idx != last)
     {
      g_pm_ac_syms[idx] = g_pm_ac_syms[last];
      g_pm_ac_cnt[idx]  = g_pm_ac_cnt[last];
     }
   ArrayResize(g_pm_ac_syms, last);
   ArrayResize(g_pm_ac_cnt, last);
  }

inline RetInfo PM_ExecuteForcedExit(const string symbol,
                                    const ExitReason reason,
                                    const string note)
  {
   if(reason == XR_None)
      return(RetMake(RC_SKIPPED, 0, "NO_REASON"));

   if(!Platform_IsConnected())
      return(RetMake(RC_RETRYABLE, 0, "FORCED_EXIT_DISCONNECTED"));

   // P1-EX7 + v4.6.1: Reconcile live broker state before forced exit; on read failure, still attempt best-effort close of preserved cached exposure.
   RetInfo first_err = RetOk("FORCED_EXIT");
   ReconcileReport pre_rep;
   if(!Exec_Reconcile(pre_rep))
     {
      first_err = RetMake(RC_RETRYABLE, 0, "FORCED_EXIT_RECON_FAILED");
      Kernel_Log("PM_FORCED_EXIT_RECON_WARN", StringFormat("sym=%s reason=%d fallback=cached", symbol, (int)reason));
     }

   bool any_action   = false;
   bool any_settling = false;

   // Cancel pending orders first so nothing fills during flatten; defer position close at most 1 cycle on async cancel
   // (V463-14) so stuck async pending cancels can never starve closing live risk-bearing positions.
   OrderInfo orders[];
   const int no = Exec_GetCachedOrders(symbol, orders);
   bool pending_cancel_async = false;
   for(int i = 0; i < no; ++i)
     {
      RetInfo cr = Exec_CancelOrder(orders[i].ticket);
      any_action = true;
      if(cr.reason == RR_AcceptedAsync)
        {
         pending_cancel_async = true;
         any_settling = true;
         if(first_err.code == RC_OK)
            first_err = RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "CLOSE_SETTLING_ASYNC");
        }
      else if(cr.code != RC_OK && cr.code != RC_SKIPPED)
        {
         State_RecordError(cr);
         if(first_err.code == RC_OK)
            first_err = cr;
        }
     }
   const string ac_key = (symbol == "" ? "__ALL__" : symbol);
   if(pending_cancel_async)
     {
      int ac_idx = PM_FindAsyncCancelDeferIndex(ac_key);
      if(ac_idx < 0)
        {
         ac_idx = ArraySize(g_pm_ac_syms);
         ArrayResize(g_pm_ac_syms, ac_idx + 1);
         ArrayResize(g_pm_ac_cnt, ac_idx + 1);
         g_pm_ac_syms[ac_idx] = ac_key;
         g_pm_ac_cnt[ac_idx]  = 0;
        }
      g_pm_ac_cnt[ac_idx]++;
      if(g_pm_ac_cnt[ac_idx] == 1)
        {
         ReconcileReport rep_c;
         Exec_Reconcile(rep_c);
         return(RetMakeReason(RC_RETRYABLE, 0, RR_AcceptedAsync, "CLOSE_SETTLING_ASYNC"));
        }
     }
   else
     {
      PM_ResetAsyncCancelDefer(ac_key);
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
         if(clr.reason == RR_AcceptedAsync)
            any_settling = true;
         else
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

   if(any_settling && first_err.code != RC_FATAL)
      return(RetMakeReason(RC_RETRYABLE, 0, RR_AcceptedAsync, "CLOSE_SETTLING_ASYNC"));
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
      if(close_ret.reason == RR_AcceptedAsync)
        {
         const ulong settle_win = (ulong)MathMax(1000, g_exec_policy.fill_poll_ms);
         PM_MarkCloseSettling(pos_key, now_ms, settle_win);
         if(adv.reason == XR_Reverse)
           {
            ExitAdvice rev_adv = adv;
            if(rev_adv.magic == 0)
               rev_adv.magic = pos.magic;
            PM_QueuePendingReverse(pos_key, pos.symbol, mkt.time, rev_adv);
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

      ExitAdvice rev_adv = adv;
      if(rev_adv.magic == 0)
         rev_adv.magic = pos.magic;
      PM_EmitReverseSignal(pos.symbol, rev_adv, mkt, allow_hedging, res);
     }
   else
     {
      Kernel_Log("PM_EXIT_STRATEGY", StringFormat("sym=%s closed=%llu reason=%d tag=%s",
                 pos.symbol, pos.ticket, (int)adv.reason, adv.strategy_tag));
     }

   return(close_ret);
  }

#endif // PM_EXITEXECUTOR_MQH
