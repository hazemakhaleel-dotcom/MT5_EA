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

inline void Exec_RetryDelay(const int attempt, const int base_ms, const bool non_blocking = false)
  {
   if(non_blocking || base_ms <= 0)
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
   bool   found   = false;
   bool   is_long = false;
   double cur_sl  = 0.0;
   double cur_tp  = 0.0;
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

   double norm_sl = sl;
   double norm_tp = tp;
   SymbolMeta meta;
   bool have_meta = (symbol != "" && Market_GetCachedMeta(symbol, Platform_GetServerTime(), meta));
   if(!have_meta && symbol != "")
     {
      MarketSnapshot snap_m;
      if(Market_Snapshot(symbol, snap_m) && snap_m.meta.point > 0.0)
        {
         meta      = snap_m.meta;
         have_meta = true;
        }
     }
   if(have_meta)
     {
      if(sl > 0.0)
         norm_sl = TSB::NormalizePrice(sl, meta.tick_size, meta.digits);
      if(tp > 0.0)
         norm_tp = TSB::NormalizePrice(tp, meta.tick_size, meta.digits);
     }
   else if(symbol != "")
     {
      return(RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "META_UNAVAILABLE_FOR_NORM"));
     }
   if((sl > 0.0 && norm_sl <= 0.0) || (tp > 0.0 && norm_tp <= 0.0) || (norm_sl <= 0.0 && norm_tp <= 0.0))
      return(RetMake(RC_FATAL, 0, "INVALID_BRACKET_PRICE"));

   ulong live_ticket = ticket;
   if(g_exec_filter_magic || symbol != "")
     {
      // Fast path: verify ownership against OMS cache first to avoid full unfiltered broker scan on every trail modify.
      bool verified_owner = false;
      const int cidx = (!g_oms_dirty ? Exec_FindCachedPosIndex(g_oms_positions, ticket, symbol) : -1);
      if(cidx >= 0)
        {
         if((g_exec_filter_magic && g_exec_magic_base > 0 && !TSB::IsOwnedMagic(g_oms_positions[cidx].magic, g_exec_magic_base)) ||
            (symbol != "" && g_oms_positions[cidx].symbol != symbol))
            return(RetMake(RC_FATAL, 0, "OWNERSHIP_OR_SYMBOL_MISMATCH"));
         live_ticket    = g_oms_positions[cidx].ticket;
         verified_owner = true;
        }
      if(!verified_owner)
        {
         PositionInfo own_chk[];
         int nchk = 0;
         const bool own_ok = Platform_GetOpenPositionsChecked("", 0, false, own_chk, nchk);
         if(!own_ok || nchk < 0)
            return(RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "OWNERSHIP_CHECK_READ_FAILED"));
         bool found_live = false;
         for(int k = 0; k < nchk; ++k)
           {
            if(own_chk[k].ticket == ticket || TSB::PositionKey(own_chk[k]) == ticket)
              {
               found_live = true;
               if((g_exec_filter_magic && g_exec_magic_base > 0 && !TSB::IsOwnedMagic(own_chk[k].magic, g_exec_magic_base)) ||
                  (symbol != "" && own_chk[k].symbol != symbol))
                  return(RetMake(RC_FATAL, 0, "OWNERSHIP_OR_SYMBOL_MISMATCH"));
               live_ticket = own_chk[k].ticket;
               break;
              }
           }
         if(!found_live)
            return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POSITION_NOT_FOUND"));
        }
     }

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
      if(last.code != RC_RETRYABLE || g_exec_policy.non_blocking_poll || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms, g_exec_policy.non_blocking_poll);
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
   PositionInfo pre_pos[];
   int npre = 0;
   const bool pre_read_ok = Platform_GetOpenPositionsChecked(symbol, 0, false, pre_pos, npre);
   if(pre_read_ok)
     {
      for(int k = 0; k < npre; ++k)
        {
         if(pre_pos[k].ticket == ticket || TSB::PositionKey(pre_pos[k]) == ticket)
           {
            if((g_exec_filter_magic && g_exec_magic_base > 0 && !TSB::IsOwnedMagic(pre_pos[k].magic, g_exec_magic_base)) ||
               (symbol != "" && pre_pos[k].symbol != symbol))
               return(RetMake(RC_FATAL, 0, "OWNERSHIP_OR_SYMBOL_MISMATCH"));
            live_ticket   = pre_pos[k].ticket;
            pos_key       = TSB::PositionKey(pre_pos[k]);
            orig_is_long  = pre_pos[k].is_long;
            has_orig_side = true;
            break;
           }
        }
      if(!has_orig_side && (symbol != "" || g_exec_filter_magic))
        {
         // P1-EX5: Ticket absent from symbol-filtered view; scan unfiltered to reject wrong-symbol or foreign-magic close.
         PositionInfo all_pos[];
         int nall = 0;
         const bool all_ok = Platform_GetOpenPositionsChecked("", 0, false, all_pos, nall);
         if(!all_ok)
            return(RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "OWNERSHIP_CHECK_READ_FAILED"));
         for(int k = 0; k < nall; ++k)
           {
            if(all_pos[k].ticket == ticket || TSB::PositionKey(all_pos[k]) == ticket)
              {
               if((g_exec_filter_magic && g_exec_magic_base > 0 && !TSB::IsOwnedMagic(all_pos[k].magic, g_exec_magic_base)) ||
                  (symbol != "" && all_pos[k].symbol != symbol))
                  return(RetMake(RC_FATAL, 0, "OWNERSHIP_OR_SYMBOL_MISMATCH"));
               live_ticket   = all_pos[k].ticket;
               pos_key       = TSB::PositionKey(all_pos[k]);
               orig_is_long  = all_pos[k].is_long;
               has_orig_side = true;
               break;
              }
           }
         if(!has_orig_side)
            return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POSITION_ALREADY_CLOSED"));
        }
     }
   else if(g_exec_filter_magic || symbol != "")
     {
      const int cidx_err = (!g_oms_dirty ? Exec_FindCachedPosIndex(g_oms_positions, ticket) : -1);
      if(cidx_err < 0 ||
         (g_exec_filter_magic && g_exec_magic_base > 0 && !TSB::IsOwnedMagic(g_oms_positions[cidx_err].magic, g_exec_magic_base)) ||
         (symbol != "" && g_oms_positions[cidx_err].symbol != symbol))
         return(RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "OWNERSHIP_CHECK_READ_FAILED"));
     }
   if(!has_orig_side)
     {
      const int cidx = Exec_FindCachedPosIndex(g_oms_positions, ticket);
      if(cidx >= 0)
        {
         if((g_exec_filter_magic && g_exec_magic_base > 0 && !TSB::IsOwnedMagic(g_oms_positions[cidx].magic, g_exec_magic_base)) ||
            (symbol != "" && g_oms_positions[cidx].symbol != symbol))
            return(RetMake(RC_FATAL, 0, "OWNERSHIP_OR_SYMBOL_MISMATCH"));
         live_ticket   = g_oms_positions[cidx].ticket;
         pos_key       = TSB::PositionKey(g_oms_positions[cidx]);
         orig_is_long  = g_oms_positions[cidx].is_long;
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
   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      last = Platform_ClosePosition(live_ticket, dev);
      if(last.code == RC_OK)
        {
         Exec_MarkDirty();
         // P0/P1-6 + P2-02: In non-blocking mode do 1 immediate probe (0ms sleep) and yield CLOSE_SETTLING_ASYNC;
         // in synchronous mode poll up to fill_poll_ms stability window before declaring partial close.
         bool   still_open     = false;
         bool   settle_disconn = false;
         double last_rem_vol   = -1.0;
         const ulong base_window_ms = (g_exec_policy.non_blocking_poll
                                       ? 0
                                       : (g_exec_policy.fill_poll_ms > 0 ? (ulong)g_exec_policy.fill_poll_ms : 0));
         const ulong hard_cap_ms    = (base_window_ms > 0
                                       ? MathMin((ulong)20000, MathMax(base_window_ms * 2, (ulong)10000))
                                       : 0);
         const int max_settle_polls = (hard_cap_ms > 0
                                       ? MathMax(4, MathMin(401, (int)((hard_cap_ms + 49) / 50) + 1))
                                       : 1);
         const ulong settle_origin_ms = Platform_GetTickCountMs();
         ulong       stable_start_ms  = settle_origin_ms;
         PositionInfo rem[];
         for(int sp = 0; sp < max_settle_polls; ++sp)
           {
            if(!Platform_IsConnected())
              {
               settle_disconn = true;
               break;
              }
            int nr = 0;
            const bool rem_ok = Platform_GetOpenPositionsChecked(symbol, 0, false, rem, nr);
            if(!rem_ok)
              {
               settle_disconn = true;
               break;
              }
            still_open = false;
            double rem_vol = 0.0;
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
            const ulong now_ms = Platform_GetTickCountMs();
            if(last_rem_vol > 0.0 && MathAbs(rem_vol - last_rem_vol) > 1e-9)
               stable_start_ms = now_ms; // Volume actively changing (close or scale-in): extend stability window.
            last_rem_vol = rem_vol;
            if(sp + 1 >= max_settle_polls || base_window_ms == 0)
               break;
            const ulong total_elapsed  = (now_ms >= settle_origin_ms ? (now_ms - settle_origin_ms) : 0);
            const ulong stable_elapsed = (now_ms >= stable_start_ms ? (now_ms - stable_start_ms) : 0);
            if(total_elapsed >= hard_cap_ms || stable_elapsed >= base_window_ms)
               break;
            const ulong rem_total  = hard_cap_ms - total_elapsed;
            const ulong rem_stable = base_window_ms - stable_elapsed;
            const ulong rem_ms     = MathMin(rem_total, rem_stable);
            const ulong raw_step   = (total_elapsed < 500 ? (ulong)50 : (ulong)100);
            const uint  step_ms    = (uint)MathMin(raw_step, rem_ms);
            if(step_ms > 0)
               Platform_SleepMs(step_ms);
           }
         if(settle_disconn)
           {
            had_retryable_close = true;
            last = RetMake(RC_RETRYABLE, 0, "CLOSE_DISCONNECTED");
            if(g_exec_policy.non_blocking_poll || attempt >= max_attempts)
               return(last);
            Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms, g_exec_policy.non_blocking_poll);
            continue;
           }

         if(g_exec_policy.non_blocking_poll)
            return(RetMakeReason(RC_RETRYABLE, 0, RR_AcceptedAsync, "CLOSE_SETTLING_ASYNC"));

         had_retryable_close = true;
         last = RetMake(RC_RETRYABLE, 0, "PARTIAL_CLOSE_REMAINING");
         if(attempt >= max_attempts)
            return(RetMake(RC_FATAL, 0, "PARTIAL_CLOSE_INCOMPLETE"));
         Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms, g_exec_policy.non_blocking_poll);
         continue;
        }
      if(last.code == RC_SKIPPED)
        {
         // P1-19: If a prior close attempt timed out/retried and position is now gone, treat as recovered OK.
         if(had_retryable_close && last.reason == RR_PositionClosed)
           {
            Exec_MarkDirty();
            return(RetOk("CLOSE_RECOVERED"));
           }
         return(last);
        }
      if(last.code == RC_RETRYABLE)
         had_retryable_close = true;
      if(last.code != RC_RETRYABLE || g_exec_policy.non_blocking_poll || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms, g_exec_policy.non_blocking_poll);
     }
   return(last);
  }

// Risk-reducing operation: ALWAYS allowed even when Kill is active.
inline RetInfo Exec_CancelOrder(const ulong ticket)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_ORDER_TICKET"));

   if(g_exec_filter_magic && g_exec_magic_base > 0)
     {
      bool ord_verified = false;
      if(!g_oms_dirty)
        {
         for(int c = 0; c < ArraySize(g_oms_orders); ++c)
           {
            if(g_oms_orders[c].ticket == ticket)
              {
               if(!TSB::IsOwnedMagic(g_oms_orders[c].magic, g_exec_magic_base))
                  return(RetMake(RC_FATAL, 0, "ORDER_OWNERSHIP_MISMATCH"));
               ord_verified = true;
               break;
              }
           }
        }
      if(!ord_verified)
        {
         OrderInfo chk_ord[];
         int no = 0;
         const bool ord_ok = Platform_GetOpenOrdersChecked("", 0, false, chk_ord, no);
         if(!ord_ok)
            return(RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "ORDER_OWNERSHIP_CHECK_READ_FAILED"));
         bool found_ord = false;
         for(int k = 0; k < no; ++k)
           {
            if(chk_ord[k].ticket == ticket)
              {
               if(!TSB::IsOwnedMagic(chk_ord[k].magic, g_exec_magic_base))
                  return(RetMake(RC_FATAL, 0, "ORDER_OWNERSHIP_MISMATCH"));
               found_ord = true;
               break;
              }
           }
         if(!found_ord)
            return(RetMakeReason(RC_SKIPPED, 0, RR_OrderNotFound, "ORDER_NOT_FOUND"));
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
      if(last.code != RC_RETRYABLE || g_exec_policy.non_blocking_poll || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms, g_exec_policy.non_blocking_poll);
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
      out.clean_sync     = false;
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
   int n_bpos = 0;
   const bool pos_read_ok = Platform_GetOpenPositionsChecked(symbol_filter, magic_base, filter_magic, broker_pos, n_bpos);
   OrderInfo broker_ord[];
   int n_bord = 0;
   const bool ord_read_ok = Platform_GetOpenOrdersChecked(symbol_filter, magic_base, filter_magic, broker_ord, n_bord);
   if(!pos_read_ok || !ord_read_ok)
     {
      out.open_positions = ArraySize(g_oms_positions);
      out.open_orders    = ArraySize(g_oms_orders);
      out.error_count    = 1;
      out.healed         = false;
      out.clean_sync     = false;
      out.notes          = "BROKER_READ_FAILED_CACHE_PRESERVED";
      State_RecordReconcile(out.mismatches, out.healed);
      Kernel_Log("RECON_MISMATCH", out.notes);
      return(false);
     }

   if(ArraySize(broker_pos) == 0 && ArraySize(broker_ord) == 0 &&
      ArraySize(g_oms_positions) == 0 && ArraySize(g_oms_orders) == 0 &&
      ArraySize(g_oms_deferred) == 0 && ArraySize(g_oms_async_orders) == 0)
     {
      g_oms_dirty    = false;
      out.healed     = true;
      out.clean_sync = true;
      out.notes      = "pos=0 ord=0 adopted=0 purged=0 synced=0";
      State_RecordReconcile(0, true);
      return(true);
     }

   const bool was_dirty = g_oms_dirty;
   Exec_ReconcileDiff(g_oms_positions, broker_pos, out, symbol_filter, magic_base, filter_magic, true);
   Exec_ReconcileOrdersDiff(g_oms_orders, broker_ord, out);
   const int async_expired = Exec_ReconcileAsyncOrders(broker_ord, broker_pos, symbol_filter, magic_base, filter_magic, true);
   if(async_expired > 0)
     {
      out.mismatches += async_expired;
      out.healed     = false;
      out.clean_sync = false;
      State_AddHealth(HF_ReconcileMismatch);
      State_RecordError(RetMake(RC_FATAL, 0, "ASYNC_LEDGER_EXPIRED"));
     }
   out.notes = StringFormat("pos=%d ord=%d adopted=%d purged=%d synced=%d unres=%d",
                            out.open_positions, out.open_orders,
                            out.adopted, out.purged, out.sltp_synced, Exec_UnresolvedDeferredCount());
   g_oms_dirty = false;

   // V464-06: Fail closed into Kill if a live unbracketed unresolved deferred entry hit the hard ceiling.
   if(out.unresolved_expired)
     {
      State_AddHealth(HF_ReconcileMismatch);
      State_SetKill(true, "DEFER_UNRESOLVED_EXPIRED");
     }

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
