//+------------------------------------------------------------------+
//| Execution.modify.mqh                                             |
//| Policy, retry backoff, SL/TP modify, close, cancel, & reconcile  |
//+------------------------------------------------------------------+
#ifndef EXECUTION_MODIFY_MQH
#define EXECUTION_MODIFY_MQH

#include "Execution.types.mqh"
#include "Execution.brackets.mqh"
#include "Execution.reconcile.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../State/StateManager.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Shared/TSB.logger.mqh"

static ExecPolicy g_exec_policy;

inline void Exec_RetryDelay(const int attempt, const int base_ms)
  {
   if(base_ms <= 0)
      return;
   const int mult = (attempt > 0 ? attempt : 1);
   Platform_SleepMs((uint)(base_ms * mult));
  }

inline void Exec_SetPolicy(const ExecPolicy &pol)
  {
   g_exec_policy = pol;
  }

inline int Exec_DeviationToBrokerPoints(const int dev_units,
                                        const SymbolMeta &meta,
                                        const DistanceUnitMode mode)
  {
   if(dev_units <= 0)
      return(0);
   if(meta.point <= 0.0)
      return(dev_units);
   const double unit = TSB::DistanceUnit(meta, mode);
   return(MathMax(0, (int)MathRound(((double)dev_units * unit) / meta.point)));
  }

// Verifies whether modifying (norm_sl, norm_tp) on ticket is strictly risk-reducing during Kill:
// requires a fresh live broker read, unchanged TP, protective SL side, and initial or tighter SL.
inline bool Exec_IsStrictlyRiskReducingSL(const ulong ticket,
                                          const string symbol,
                                          const double norm_sl,
                                          const double norm_tp)
  {
   if(ticket == 0 || !TSB::IsFinite(norm_sl) || norm_sl <= 0.0 || !TSB::IsFinite(norm_tp) || norm_tp < 0.0)
      return(false);
   PositionInfo live[];
   int nl = 0;
   if(!Platform_GetOpenPositionsChecked(symbol, 0, false, live, nl))
      return(false);
   bool   found    = false;
   bool   is_long  = false;
   double cur_sl   = 0.0;
   double cur_tp   = 0.0;
   string live_sym = symbol;
   for(int k = 0; k < nl; ++k)
     {
      if(live[k].ticket == ticket || TSB::PositionKey(live[k]) == ticket)
        {
         found    = true;
         is_long  = live[k].is_long;
         cur_sl   = live[k].sl;
         cur_tp   = live[k].tp;
         live_sym = (live[k].symbol != "" ? live[k].symbol : symbol);
         break;
        }
     }
   if(!found)
      return(false);
   if(MathAbs(norm_tp - cur_tp) > 1e-9)
      return(false); // Never alter TP during Kill.
   if(cur_sl <= 0.0)
     {
      MarketSnapshot kmkt;
      if(!Market_Snapshot(live_sym, kmkt) || !kmkt.data_valid)
         return(false);
      return(Exec_CheckBracketGeometry(is_long, norm_sl, 0.0, kmkt) != BRK_CHK_INVALID);
     }
   return(is_long ? (norm_sl > cur_sl + 1e-9) : (norm_sl < cur_sl - 1e-9));
  }

// Position-modifying operation: rejected when Kill is active unless explicitly risk_reducing_only (initial/tighter SL).
inline RetInfo Exec_AttachOrModify(const ulong ticket,
                                   const string symbol,
                                   const double sl,
                                   const double tp,
                                   const bool risk_reducing_only = false)
  {
   if(State_IsKillActive() && !risk_reducing_only)
      return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE"));

   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));
   if(!TSB::IsFinite(sl) || sl < 0.0 || !TSB::IsFinite(tp) || tp < 0.0 || (sl <= 0.0 && tp <= 0.0))
      return(RetMake(RC_FATAL, 0, "INVALID_BRACKET_PRICE"));

   // Resolve live ticket if caller passed position_id after a netting ticket mutation.
   ulong live_ticket = ticket;
   const int cidx = Exec_FindCachedPosIndex(g_oms_positions, ticket);
   if(cidx >= 0 && g_oms_positions[cidx].ticket > 0)
     {
      live_ticket = g_oms_positions[cidx].ticket;
     }
   else
     {
      PositionInfo live_pos[];
      int nl = 0;
      if(Platform_GetOpenPositionsChecked(symbol, 0, false, live_pos, nl))
        {
         for(int k = 0; k < nl; ++k)
           {
            if(live_pos[k].ticket == ticket || TSB::PositionKey(live_pos[k]) == ticket)
              {
               live_ticket = live_pos[k].ticket;
               break;
              }
           }
        }
     }

   double norm_sl = sl;
   double norm_tp = tp;
   SymbolMeta meta;
   if(symbol != "" && Market_GetCachedMeta(symbol, Platform_GetServerTime(), meta))
     {
      if(sl > 0.0)
         norm_sl = TSB::NormalizePrice(sl, meta.tick_size, meta.digits);
      if(tp > 0.0)
         norm_tp = TSB::NormalizePrice(tp, meta.tick_size, meta.digits);
     }
   if((sl > 0.0 && norm_sl <= 0.0) || (tp > 0.0 && norm_tp <= 0.0) || (norm_sl <= 0.0 && norm_tp <= 0.0))
      return(RetMake(RC_FATAL, 0, "INVALID_BRACKET_PRICE"));

   const int max_attempts = MathMax(1, g_exec_policy.max_retries + 1);
   RetInfo last;
   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      if(State_IsKillActive())
        {
         if(!risk_reducing_only)
            return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE"));
         if(!Exec_IsStrictlyRiskReducingSL(live_ticket, symbol, norm_sl, norm_tp))
            return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_NON_REDUCING"));
        }

      last = Platform_ModifyPosition(live_ticket, norm_sl, norm_tp);
      if(last.code == RC_OK || last.code == RC_SKIPPED)
        {
         if(last.code == RC_OK)
            Exec_MarkDirty();
         return(last);
        }
      if(last.code != RC_RETRYABLE || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
     }
   return(last);
  }

// Risk-reducing operation: ALWAYS allowed even when Kill is active; tracks pos_key across netting ticket mutations.
inline RetInfo Exec_ClosePosition(const ulong ticket,
                                  const string symbol,
                                  const int deviation_pts = -1)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));

   ulong  live_ticket   = ticket;
   ulong  pos_key       = ticket;
   bool   orig_is_long  = false;
   bool   has_orig_side = false;
   double prev_vol      = 0.0;
   PositionInfo pre_pos[];
   int npre = 0;
   if(Platform_GetOpenPositionsChecked(symbol, 0, false, pre_pos, npre))
     {
      for(int k = 0; k < npre; ++k)
        {
         if(pre_pos[k].ticket == ticket || TSB::PositionKey(pre_pos[k]) == ticket)
           {
            live_ticket   = pre_pos[k].ticket;
            pos_key       = TSB::PositionKey(pre_pos[k]);
            orig_is_long  = pre_pos[k].is_long;
            prev_vol      = pre_pos[k].volume;
            has_orig_side = true;
            break;
           }
        }
     }
   if(!has_orig_side)
     {
      const int cidx = Exec_FindCachedPosIndex(g_oms_positions, ticket);
      if(cidx >= 0)
        {
         live_ticket   = g_oms_positions[cidx].ticket;
         pos_key       = TSB::PositionKey(g_oms_positions[cidx]);
         orig_is_long  = g_oms_positions[cidx].is_long;
         prev_vol      = g_oms_positions[cidx].volume;
         has_orig_side = true;
        }
     }

   int dev = (deviation_pts >= 0 ? deviation_pts : g_exec_policy.deviation_pts);
   if(deviation_pts < 0 && symbol != "")
     {
      SymbolMeta close_meta;
      if(Market_GetCachedMeta(symbol, Platform_GetServerTime(), close_meta))
         dev = Exec_DeviationToBrokerPoints(dev, close_meta, g_exec_policy.distance_unit);
     }
   const int max_attempts = MathMax(1, g_exec_policy.max_retries + 1);
   RetInfo last;

   bool had_retryable_close = false;
   PositionInfo rem[];
   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      last = Platform_ClosePosition(live_ticket, dev);
      if(last.code == RC_OK)
        {
         Exec_MarkDirty();
         // Bounded short poll for synchronous OrderSend settlement visibility before retrying partial remainder.
         bool   still_open     = false;
         bool   settle_disconn = false;
         double rem_vol        = 0.0;
         const ulong poll_window_ms = (g_exec_policy.fill_poll_ms > 0
                                       ? MathMin((ulong)2000, (ulong)g_exec_policy.fill_poll_ms)
                                       : 0);
         const int max_polls = (poll_window_ms > 0 ? MathMax(2, (int)((poll_window_ms + 99) / 100) + 1) : 1);
         const ulong origin_ms = Platform_GetTickCountMs();

         for(int sp = 0; sp < max_polls; ++sp)
           {
            int nr = 0;
            if(!Platform_IsConnected() || !Platform_GetOpenPositionsChecked(symbol, 0, false, rem, nr))
              {
               settle_disconn = true;
               break;
              }
            still_open = false;
            rem_vol    = 0.0;
            for(int k = 0; k < nr; ++k)
              {
               if((rem[k].ticket == live_ticket || TSB::PositionKey(rem[k]) == pos_key) &&
                  (!has_orig_side || rem[k].is_long == orig_is_long))
                 {
                  still_open  = true;
                  live_ticket = rem[k].ticket;
                  rem_vol     = rem[k].volume;
                  break;
                 }
              }
            if(!still_open)
              {
               if(!Platform_IsConnected())
                 {
                  settle_disconn = true;
                  break;
                 }
               return(last);
              }
            if(sp + 1 >= max_polls || poll_window_ms == 0)
               break;
            const ulong elapsed = Platform_GetTickCountMs() - origin_ms;
            if(elapsed >= poll_window_ms)
               break;
            const uint step_ms = (uint)MathMin((ulong)(elapsed < 300 ? 50 : 100), poll_window_ms - elapsed);
            if(step_ms > 0)
               Platform_SleepMs(step_ms);
           }

         if(settle_disconn)
           {
            had_retryable_close = true;
            last = RetMake(RC_RETRYABLE, 0, "CLOSE_DISCONNECTED");
            if(attempt >= max_attempts)
               return(last);
            Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
            continue;
           }

         // Only re-submit immediately on a confirmed partial volume reduction; never double-close an in-flight fill.
         const bool partial_decreased = (prev_vol > 0.0 && rem_vol > 0.0 && rem_vol < prev_vol - 1e-9);
         if(!partial_decreased)
            return(RetMake(RC_RETRYABLE, 0, "CLOSE_SETTLEMENT_PENDING"));
         prev_vol = rem_vol;

         had_retryable_close = true;
         last = RetMake(RC_RETRYABLE, 0, "PARTIAL_CLOSE_REMAINING");
         if(attempt >= max_attempts)
            return(RetMake(RC_FATAL, 0, "PARTIAL_CLOSE_INCOMPLETE"));
         Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
         continue;
        }
      if(last.code == RC_SKIPPED)
        {
         if(had_retryable_close && last.reason == RR_PositionClosed)
           {
            Exec_MarkDirty();
            return(RetOk("CLOSE_RECOVERED"));
           }
         return(last);
        }
      if(last.code == RC_RETRYABLE && last.reason == RR_AmbiguousSend)
        {
         Exec_MarkDirty();
         const ulong amb_ms    = (g_exec_policy.fill_poll_ms > 0 ? MathMin((ulong)2000, (ulong)g_exec_policy.fill_poll_ms) : 0);
         const int   amb_polls = (amb_ms > 0 ? MathMax(2, (int)((amb_ms + 99) / 100) + 1) : 1);
         const ulong amb_t0    = Platform_GetTickCountMs();
         for(int ap = 0; ap < amb_polls; ++ap)
           {
            int nr = 0;
            if(Platform_IsConnected() && Platform_GetOpenPositionsChecked(symbol, 0, false, rem, nr))
              {
               bool found = false;
               for(int k = 0; k < nr; ++k)
                 {
                  if((rem[k].ticket == live_ticket || TSB::PositionKey(rem[k]) == pos_key) &&
                     (!has_orig_side || rem[k].is_long == orig_is_long))
                    {
                     found = true;
                     break;
                    }
                 }
               if(!found && Platform_IsConnected())
                  return(RetOk("CLOSE_RECOVERED"));
              }
            if(ap + 1 >= amb_polls || amb_ms == 0)
               break;
            const ulong el = Platform_GetTickCountMs() - amb_t0;
            if(el >= amb_ms)
               break;
            const uint st = (uint)MathMin((ulong)(el < 300 ? 50 : 100), amb_ms - el);
            if(st > 0)
               Platform_SleepMs(st);
           }
         break;
        }
      if(last.code == RC_RETRYABLE)
         had_retryable_close = true;
      if(last.code != RC_RETRYABLE || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
     }
   return(last);
  }

// Risk-reducing operation: ALWAYS allowed even when Kill is active; verifies ownership when filter_magic is active.
inline RetInfo Exec_CancelOrder(const ulong ticket)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_ORDER_TICKET"));

   if(g_exec_filter_magic && g_exec_magic_base > 0 && Exec_FindBrokerOrderIndex(g_oms_orders, ticket) < 0)
     {
      OrderInfo live_ord[];
      int no = 0;
      if(!Platform_GetOpenOrdersChecked("", 0, false, live_ord, no))
         return(RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "ORDER_OWNERSHIP_READ_FAILED"));
      for(int i = 0; i < no; ++i)
        {
         if(live_ord[i].ticket == ticket && !TSB::IsOwnedMagic(live_ord[i].magic, g_exec_magic_base))
            return(RetMake(RC_SKIPPED, 0, "FOREIGN_ORDER"));
        }
     }

   const int max_attempts = MathMax(1, g_exec_policy.max_retries + 1);
   RetInfo last;

   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      last = Platform_CancelOrder(ticket);
      if(last.code == RC_OK || last.code == RC_SKIPPED)
        {
         if(last.code == RC_OK)
            Exec_MarkDirty();
         return(last);
        }
      if(last.code != RC_RETRYABLE || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
     }
   return(last);
  }

inline bool Exec_Reconcile(ReconcileReport &out,
                           const string symbol_filter,
                           const ulong magic_base,
                           const bool filter_magic)
  {
   out.Reset();

   if(!Platform_IsConnected())
     {
      out.open_positions = ArraySize(g_oms_positions);
      out.open_orders    = ArraySize(g_oms_orders);
      out.error_count    = 1;
      out.healed         = false;
      out.notes          = "DISCONNECTED_CACHE_PRESERVED";
      State_RecordReconcile(out.mismatches, out.healed);
      if(!g_oms_logged_disconnect)
        {
         g_oms_logged_disconnect = true;
         Kernel_Log("RECON_MISMATCH", out.notes);
        }
      return(false);
     }
   g_oms_logged_disconnect = false;

   PositionInfo broker_pos[];
   int bp_cnt = 0;
   const bool pos_read_ok = Platform_GetOpenPositionsChecked(symbol_filter, magic_base, filter_magic, broker_pos, bp_cnt);
   OrderInfo broker_ord[];
   int bo_cnt = 0;
   const bool ord_read_ok = Platform_GetOpenOrdersChecked(symbol_filter, magic_base, filter_magic, broker_ord, bo_cnt);
   if(!pos_read_ok || !ord_read_ok)
     {
      out.open_positions = ArraySize(g_oms_positions);
      out.open_orders    = ArraySize(g_oms_orders);
      out.error_count    = 1;
      out.healed         = false;
      out.notes          = "BROKER_READ_FAILED_CACHE_PRESERVED";
      State_RecordReconcile(out.mismatches, out.healed);
      Kernel_Log("RECON_MISMATCH", out.notes);
      return(false);
     }

   if(bp_cnt == 0 && bo_cnt == 0 &&
      ArraySize(g_oms_positions) == 0 && ArraySize(g_oms_orders) == 0 &&
      ArraySize(g_oms_deferred) == 0)
     {
      g_oms_dirty = false;
      out.healed  = true;
      out.notes   = "pos=0 ord=0 adopted=0 purged=0 synced=0";
      State_RecordReconcile(0, true);
      return(true);
     }

   const bool was_dirty = g_oms_dirty;
   Exec_ReconcileDiff(g_oms_positions, broker_pos, out);
   Exec_ReconcileOrdersDiff(g_oms_orders, broker_ord, out);
   out.notes = StringFormat("pos=%d ord=%d adopted=%d purged=%d synced=%d",
                            out.open_positions, out.open_orders,
                            out.adopted, out.purged, out.sltp_synced);
   g_oms_dirty = false;

   State_RecordReconcile(out.mismatches, out.healed);
   if((!was_dirty && out.mismatches > 0) || !out.healed)
      Kernel_Log("RECON_MISMATCH", out.notes);

   return(out.healed);
  }

inline bool Exec_Reconcile(ReconcileReport &out)
  {
   return(Exec_Reconcile(out, g_exec_symbol_filter, g_exec_magic_base, g_exec_filter_magic));
  }

#endif // EXECUTION_MODIFY_MQH
