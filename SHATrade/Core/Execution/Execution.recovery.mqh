//+------------------------------------------------------------------+
//| Execution.recovery.mqh                                           |
//| Entry slippage, ambiguous-send recovery, & post-fill bracket     |
//+------------------------------------------------------------------+
#ifndef EXECUTION_RECOVERY_MQH
#define EXECUTION_RECOVERY_MQH

#include "Execution.modify.mqh"

inline bool Exec_TicketInList(const ulong &tickets[], const ulong ticket)
  {
   const int n = ArraySize(tickets);
   for(int i = 0; i < n; ++i)
     {
      if(tickets[i] == ticket)
         return(true);
     }
   return(false);
  }

inline void Exec_RecordEntrySlippage(const bool is_long,
                                     const double sent_expected_px,
                                     const SymbolMeta &meta,
                                     const DistanceUnitMode mode,
                                     ExecReport &report,
                                     bool &slip_recorded)
  {
   if(slip_recorded || report.price_filled <= 0.0 || sent_expected_px <= 0.0)
      return;
   const double adverse   = (is_long ? (report.price_filled - sent_expected_px) : (sent_expected_px - report.price_filled));
   const double dist_unit = TSB::DistanceUnit(meta, mode);
   report.slippage_price  = adverse;
   report.slippage_units  = (dist_unit > 0.0 ? (adverse / dist_unit) : 0.0);
   State_RecordSlippage(report.slippage_units);
   slip_recorded = true;
  }

// Checks whether a TIMEOUT/CONNECTION attempt already filled (new pos or netting scale-in) or rested.
inline bool Exec_TryRecoverAfterRetry(const ExecRequest &req,
                                      const bool is_long,
                                      const bool is_pending,
                                      const OrderKind o_kind,
                                      const bool has_bracket,
                                      const double norm_sl,
                                      const double norm_tp,
                                      const double norm_pending_px,
                                      const double tick_size,
                                      const AccountMarginMode acct_mode,
                                      const ulong &pre_tickets[],
                                      const ulong &pre_keys[],
                                      const double &pre_volumes[],
                                      const int pre_count,
                                      const ulong &pre_order_tickets[],
                                      SendResult &last_res,
                                      RetInfo &out_ret,
                                      bool &defer_bracket,
                                      bool &recovered_net_add,
                                      bool &recovery_ambiguous,
                                      const datetime send_start_time = 0)
  {
   recovery_ambiguous = false;
   if(!is_pending)
     {
      PositionInfo cur_pos[];
      int cur_cnt = 0;
      if(!Platform_GetOpenPositionsChecked(req.sig.symbol, 0, false, cur_pos, cur_cnt))
        {
         recovery_ambiguous = true;
         return(false);
        }
      int    matched_idx   = -1;
      int    matched_count = 0;
      bool   matched_net   = false;
      double matched_vol   = 0.0;
      for(int k = 0; k < cur_cnt; ++k)
        {
         if(cur_pos[k].is_long != is_long || cur_pos[k].magic != req.magic)
            continue;
         const ulong ckey = TSB::PositionKey(cur_pos[k]);
         int pre_idx = -1;
         for(int pi = 0; pi < pre_count; ++pi)
           {
            if(pre_keys[pi] == ckey || pre_tickets[pi] == cur_pos[k].ticket)
              {
               pre_idx = pi;
               break;
              }
           }
         const bool is_new_pos = (pre_idx < 0);
         const bool is_net_add = (pre_idx >= 0 && acct_mode != AM_Hedging &&
                                  (cur_pos[k].volume > pre_volumes[pre_idx] + 1e-9));
         if(!is_new_pos && !is_net_add)
            continue;
         if(is_new_pos && send_start_time > 0 && cur_pos[k].open_time > 0 &&
            cur_pos[k].open_time < (send_start_time - 60))
            continue;
         const double delta_vol = (is_net_add ? (cur_pos[k].volume - pre_volumes[pre_idx]) : cur_pos[k].volume);
         if(req.lots > 0.0 && delta_vol > req.lots + 1e-6)
            continue;
         matched_idx   = k;
         matched_net   = is_net_add;
         matched_vol   = delta_vol;
         matched_count++;
        }
      if(matched_count == 1 && matched_idx >= 0)
        {
         const ulong ckey         = TSB::PositionKey(cur_pos[matched_idx]);
         last_res.position_ticket = ckey;
         last_res.price_filled    = (matched_net ? 0.0 : cur_pos[matched_idx].open_price);
         last_res.volume_filled   = matched_vol;
         recovered_net_add        = matched_net;
         out_ret                  = RetOk("RECOVERED_AFTER_RETRY");
         if(has_bracket)
           {
            const bool missing_sl = (norm_sl > 0.0 && cur_pos[matched_idx].sl <= 0.0);
            const bool missing_tp = (norm_tp > 0.0 && cur_pos[matched_idx].tp <= 0.0);
            if(missing_sl || missing_tp)
               defer_bracket = true;
           }
         return(true);
        }
      if(matched_count > 1)
         recovery_ambiguous = true;
      return(false);
     }

   OrderInfo cur_ord[];
   int cur_cnt = 0;
   if(!Platform_GetOpenOrdersChecked(req.sig.symbol, 0, false, cur_ord, cur_cnt))
     {
      recovery_ambiguous = true;
      return(false);
     }
   const double px_tol = MathMax(1e-8, (tick_size > 0.0 ? tick_size * 0.5 : 1e-8));
   int matched_idx   = -1;
   int matched_count = 0;
   for(int k = 0; k < cur_cnt; ++k)
     {
      if(cur_ord[k].magic == req.magic &&
         cur_ord[k].side == req.sig.side &&
         cur_ord[k].kind == o_kind &&
         !Exec_TicketInList(pre_order_tickets, cur_ord[k].ticket) &&
         MathAbs(cur_ord[k].volume - req.lots) <= 1e-6 &&
         MathAbs(cur_ord[k].price_open - norm_pending_px) <= px_tol)
        {
         matched_idx = k;
         matched_count++;
        }
     }
   if(matched_count == 1 && matched_idx >= 0)
     {
      last_res.order_ticket  = cur_ord[matched_idx].ticket;
      last_res.price_filled  = cur_ord[matched_idx].price_open;
      last_res.volume_filled = cur_ord[matched_idx].volume;
      out_ret                = RetOk("ORDER_RECOVERED_AFTER_RETRY");
      return(true);
     }
   if(matched_count > 1)
      recovery_ambiguous = true;
   return(false);
  }

// Polls broker state after an ambiguous send (TIMEOUT/CONNECTION/0) without ever re-sending a 2nd order.
inline bool Exec_PollAmbiguousRecovery(const ExecPolicy &pol,
                                       const int max_polls,
                                       const ExecRequest &req,
                                       const bool is_long,
                                       const bool is_pending,
                                       const OrderKind o_kind,
                                       const bool has_bracket,
                                       const double norm_sl,
                                       const double norm_tp,
                                       const double norm_pending_px,
                                       const double tick_size,
                                       const AccountMarginMode acct_mode,
                                       const ulong &pre_tickets[],
                                       const ulong &pre_keys[],
                                       const double &pre_volumes[],
                                       const int pre_count,
                                       const ulong &pre_order_tickets[],
                                       SendResult &last_res,
                                       RetInfo &out_ret,
                                       bool &defer_bracket,
                                       bool &recovered_net_add,
                                       const datetime send_start_time = 0)
  {
   const int polls = (pol.non_blocking_poll ? 1 : MathMax(1, MathMin(6, max_polls)));
   for(int p = 1; p <= polls; ++p)
     {
      Exec_RetryDelay(p, pol.retry_backoff_ms, pol.non_blocking_poll);
      bool rec_ambig = false;
      if(Exec_TryRecoverAfterRetry(req, is_long, is_pending, o_kind, has_bracket,
                                   norm_sl, norm_tp, norm_pending_px, tick_size, acct_mode,
                                   pre_tickets, pre_keys, pre_volumes, pre_count,
                                   pre_order_tickets, last_res, out_ret,
                                   defer_bracket, recovered_net_add, rec_ambig, send_start_time))
         return(true);
     }
   return(false);
  }

// Two-step bracket/fill verification matching the newly opened position safely on NETTING and HEDGING.
inline void Exec_PollPostFillAndBracket(const ExecPolicy &pol,
                                        const ExecRequest &req,
                                        const bool is_long,
                                        const bool has_bracket,
                                        const double norm_sl,
                                        const double norm_tp,
                                        const double sent_expected_px,
                                        const bool recovered_net_add,
                                        const MarketSnapshot &mkt,
                                        const ulong &pre_tickets[],
                                        const ulong &pre_keys[],
                                        ExecReport &report,
                                        bool &slip_recorded)
  {
   ulong  pos_ticket   = report.position_ticket;
   ulong  pos_id       = 0;
   ulong  pos_key      = report.position_ticket;
   bool   pos_verified = false;
   double matched_sl   = 0.0;
   double matched_tp   = 0.0;
   const ulong start_ms = Platform_GetTickCountMs();
   const ulong poll_ms  = (pol.non_blocking_poll
                           ? 0
                           : (pol.fill_poll_ms > 0 ? (ulong)pol.fill_poll_ms : 0));
   bool attached = !has_bracket;

   const int max_poll_iters = (poll_ms == 0 ? 1 : (int)TSB::Clamp((double)(poll_ms / 200) + 1.0, 6.0, 25.0));
   for(int p = 0; p < max_poll_iters; ++p)
     {
      PositionInfo open_pos[];
      int found = 0;
      const bool poll_ok = Platform_GetOpenPositionsChecked(req.sig.symbol, 0, false, open_pos, found);
      if(!poll_ok)
        {
         const ulong now_ms = Platform_GetTickCountMs();
         const ulong elapsed_ms = (now_ms >= start_ms ? (now_ms - start_ms) : 0);
         if(poll_ms == 0 || elapsed_ms >= poll_ms)
            break;
         Platform_SleepMs(200);
         continue;
        }
      int matched_idx = -1;

      if(pos_ticket > 0)
        {
         for(int k = 0; k < found; ++k)
           {
            if((open_pos[k].ticket == pos_ticket || TSB::PositionKey(open_pos[k]) == pos_ticket) &&
               open_pos[k].is_long == is_long &&
               (!g_exec_filter_magic || req.magic == 0 || open_pos[k].magic == req.magic))
              {
               matched_idx = k;
               break;
              }
           }
        }
      if(matched_idx < 0 && report.order_ticket > 0)
        {
         for(int k = 0; k < found; ++k)
           {
            if(mkt.account_mode == AM_Hedging &&
               (Exec_TicketInList(pre_tickets, open_pos[k].ticket) || Exec_TicketInList(pre_keys, TSB::PositionKey(open_pos[k]))))
               continue;
            if((open_pos[k].ticket == report.order_ticket || TSB::PositionKey(open_pos[k]) == report.order_ticket) &&
               open_pos[k].is_long == is_long &&
               (!g_exec_filter_magic || req.magic == 0 || open_pos[k].magic == req.magic))
              {
               matched_idx = k;
               break;
              }
           }
        }
      if(matched_idx < 0)
        {
         int cand_idx   = -1;
         int cand_count = 0;
         for(int k = 0; k < found; ++k)
           {
            if(open_pos[k].magic == req.magic &&
               open_pos[k].is_long == is_long &&
               !Exec_TicketInList(pre_tickets, open_pos[k].ticket) &&
               !Exec_TicketInList(pre_keys, TSB::PositionKey(open_pos[k])) &&
               (req.lots <= 0.0 || open_pos[k].volume <= req.lots + 1e-6))
              {
               cand_idx = k;
               cand_count++;
              }
           }
         if(cand_count == 1)
            matched_idx = cand_idx;
        }
      if(matched_idx < 0 && mkt.account_mode != AM_Hedging && found == 1 &&
         open_pos[0].magic == req.magic &&
         open_pos[0].is_long == is_long &&
         (recovered_net_add ||
          (!Exec_TicketInList(pre_tickets, open_pos[0].ticket) &&
           !Exec_TicketInList(pre_keys, TSB::PositionKey(open_pos[0])) &&
           (req.lots <= 0.0 || open_pos[0].volume <= req.lots + 1e-6))))
         matched_idx = 0;

      if(matched_idx >= 0)
        {
         pos_ticket   = open_pos[matched_idx].ticket;
         pos_id       = open_pos[matched_idx].position_id;
         pos_key      = TSB::PositionKey(open_pos[matched_idx]);
         matched_sl   = open_pos[matched_idx].sl;
         matched_tp   = open_pos[matched_idx].tp;
         pos_verified = true;
         if(report.price_filled <= 0.0 && open_pos[matched_idx].open_price > 0.0 && !recovered_net_add)
           {
            report.price_filled = open_pos[matched_idx].open_price;
            Exec_RecordEntrySlippage(is_long, sent_expected_px, mkt.meta, pol.distance_unit, report, slip_recorded);
           }
         if(report.volume_filled <= 0.0 && open_pos[matched_idx].volume > 0.0 && !recovered_net_add)
            report.volume_filled = open_pos[matched_idx].volume;
         if(!has_bracket)
           {
            attached = true;
            break;
           }
         MarketSnapshot post_mkt;
         const bool got_pm = Market_Snapshot(req.sig.symbol, post_mkt);
         const BracketCheckResult bchk = (got_pm ? Exec_CheckBracketGeometry(is_long, norm_sl, norm_tp, post_mkt) : BRK_CHK_INVALID);
         if(got_pm && bchk == BRK_CHK_OK)
           {
            double eff_sl = (norm_sl > 0.0 ? norm_sl : matched_sl);
            // P1-EX3: Never widen an existing protective SL on netting scale-in.
            if(matched_sl > 0.0 && eff_sl > 0.0)
              {
               const bool would_widen = (is_long ? (eff_sl < matched_sl - 1e-9) : (eff_sl > matched_sl + 1e-9));
               if(would_widen)
                  eff_sl = matched_sl;
              }
            const double eff_tp = (State_IsKillActive() ? matched_tp : (norm_tp > 0.0 ? norm_tp : matched_tp));
            const RetInfo mod = Platform_ModifyPosition(pos_ticket, eff_sl, eff_tp);
            if(mod.code == RC_OK || (mod.code == RC_SKIPPED && mod.reason == RR_NoChanges))
              {
               // P1-EX4: Confirm post-fill bracket via live readback (fail-closed) before declaring attached.
               PositionInfo ver_pos[];
               int nver = 0;
               const bool ver_ok = Platform_GetOpenPositionsChecked(req.sig.symbol, 0, false, ver_pos, nver);
               bool verified = false;
               if(ver_ok)
                 {
                  for(int vk = 0; vk < nver; ++vk)
                    {
                     if(ver_pos[vk].ticket == pos_ticket || TSB::PositionKey(ver_pos[vk]) == pos_key)
                       {
                        const double ver_step = (post_mkt.meta.tick_size > 0.0 ? post_mkt.meta.tick_size
                                                 : (mkt.meta.tick_size > 0.0 ? mkt.meta.tick_size : mkt.meta.point));
                        const double ver_tol = MathMax(1e-8, ver_step * 0.5);
                        const bool sl_ok = (eff_sl <= 0.0 || (ver_pos[vk].sl > 0.0 && MathAbs(ver_pos[vk].sl - eff_sl) <= ver_tol));
                        const bool tp_ok = (eff_tp <= 0.0 || (ver_pos[vk].tp > 0.0 && MathAbs(ver_pos[vk].tp - eff_tp) <= ver_tol));
                        verified = (sl_ok && tp_ok);
                        break;
                       }
                    }
                 }
               if(verified)
                 {
                  attached = true;
                  break;
                 }
              }
            if(mod.code != RC_RETRYABLE)
               break;
           }
         else if(got_pm && bchk == BRK_CHK_DEFER && norm_sl > 0.0 && norm_tp > 0.0 &&
                 Exec_CheckBracketGeometry(is_long, norm_sl, 0.0, post_mkt) == BRK_CHK_OK)
           {
            // Attach protective SL immediately while leaving StopLevel-blocked TP deferred for PM_RearmBrackets.
            double eff_sl = norm_sl;
            if(matched_sl > 0.0)
              {
               const bool would_widen = (is_long ? (eff_sl < matched_sl - 1e-9) : (eff_sl > matched_sl + 1e-9));
               if(would_widen)
                  eff_sl = matched_sl;
              }
            const RetInfo mod_sl = Platform_ModifyPosition(pos_ticket, eff_sl, matched_tp);
            if(mod_sl.code == RC_OK || (mod_sl.code == RC_SKIPPED && mod_sl.reason == RR_NoChanges))
              {
               PositionInfo ver_sl[];
               int nver_sl = 0;
               if(Platform_GetOpenPositionsChecked(req.sig.symbol, 0, false, ver_sl, nver_sl))
                 {
                  for(int vk = 0; vk < nver_sl; ++vk)
                    {
                     if(ver_sl[vk].ticket == pos_ticket || TSB::PositionKey(ver_sl[vk]) == pos_key)
                       {
                        const double sl_step = (post_mkt.meta.tick_size > 0.0 ? post_mkt.meta.tick_size
                                                : (mkt.meta.tick_size > 0.0 ? mkt.meta.tick_size : mkt.meta.point));
                        const double sl_tol = MathMax(1e-8, sl_step * 0.5);
                        if(ver_sl[vk].sl > 0.0 && MathAbs(ver_sl[vk].sl - eff_sl) <= sl_tol)
                           matched_sl = eff_sl;
                        break;
                       }
                    }
                 }
              }
            break;
           }
         else
           {
            // Non-blocking: position is verified open; hand off immediately to PM_RearmBrackets.
            break;
           }
        }
      else
        {
         pos_verified = false;
        }

      const ulong now_ms = Platform_GetTickCountMs();
      const ulong elapsed_ms = (now_ms >= start_ms ? (now_ms - start_ms) : 0);
      if(poll_ms == 0 || elapsed_ms >= poll_ms)
         break;
      Platform_SleepMs(200);
     }

   report.position_ticket = (pos_verified ? pos_ticket : 0);
   if(attached)
     {
      report.bracket_status = (has_bracket ? BRK_OK : BRK_NONE);
     }
   else if(pos_verified)
     {
      report.bracket_status = BRK_DEFERRED;
      Exec_MarkBracketDeferred(pos_ticket, req.sig.symbol, norm_sl, norm_tp, matched_sl, matched_tp, pos_id, req.magic, is_long);
      Kernel_Log("BRACKET_DEFERRED", StringFormat("sym=%s ticket=%llu sl=%.5f tp=%.5f",
                 req.sig.symbol, pos_key, norm_sl, norm_tp));
     }
   else
     {
      report.bracket_status = BRK_FAILED;
      Exec_MarkUnverifiedBracket(req.sig.symbol, req.magic, is_long, norm_sl, norm_tp);
      Kernel_Log("BRACKET_UNVERIFIED", StringFormat("sym=%s order=%llu deal=%llu sl=%.5f tp=%.5f",
                 req.sig.symbol, report.order_ticket, report.deal_ticket, norm_sl, norm_tp));
     }
  }

// Resolves which bracket legs must be deferred on StopLevel; returns false if SL defer is disallowed.
inline bool Exec_ResolveDeferredLegs(const bool is_long,
                                     const double norm_sl,
                                     const double norm_tp,
                                     const MarketSnapshot &mkt,
                                     const bool allow_deferred_sl,
                                     bool &defer_sl,
                                     bool &defer_tp)
  {
   defer_sl = (norm_sl > 0.0 && Exec_CheckBracketGeometry(is_long, norm_sl, 0.0, mkt) != BRK_CHK_OK);
   defer_tp = (norm_tp > 0.0 && Exec_CheckBracketGeometry(is_long, 0.0, norm_tp, mkt) != BRK_CHK_OK);
   if(!defer_sl && !defer_tp)
     {
      defer_sl = (norm_sl > 0.0);
      defer_tp = (norm_tp > 0.0);
     }
   return(!(defer_sl && !allow_deferred_sl));
  }

#endif // EXECUTION_RECOVERY_MQH
