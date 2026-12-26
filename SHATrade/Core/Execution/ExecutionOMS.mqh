//+------------------------------------------------------------------+
//| ExecutionOMS.mqh                                                 |
//| Entry placement facade (includes Execution.modify + .recovery)   |
//+------------------------------------------------------------------+
#ifndef EXECUTIONOMS_MQH
#define EXECUTIONOMS_MQH

#include "Execution.recovery.mqh"

inline bool Exec_IsPendingOrderKind(const OrderKind kind)
  {
   return(kind == OK_Limit || kind == OK_Stop);
  }

inline OrderKind Exec_ResolveOrderKind(const EntrySignal &sig)
  {
   if(Exec_IsPendingOrderKind(sig.order_kind))
      return(sig.order_kind);
   return(OK_Market);
  }

// Risk-adding operation: ALWAYS rejected immediately when Kill is active.
inline ExecReport Exec_PlaceEntry(const ExecPolicy &pol, const ExecRequest &req)
  {
   ExecReport report;

   if(State_IsKillActive())
     {
      report.ret = RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=KILL_ACTIVE", req.sig.symbol));
      return(report);
     }

   if(req.sig.symbol == "" || (req.sig.side != ES_Long && req.sig.side != ES_Short))
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_SIDE_OR_SYMBOL");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_SIDE_OR_SYMBOL", req.sig.symbol));
      return(report);
     }

   if(!TSB::IsFinite(req.lots) || req.lots <= 0.0)
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_VOLUME");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_VOLUME", req.sig.symbol));
      return(report);
     }
   if(!TSB::IsFinite(req.sl) || req.sl < 0.0 || !TSB::IsFinite(req.tp) || req.tp < 0.0)
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_BRACKET_PRICE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_BRACKET_PRICE", req.sig.symbol));
      return(report);
     }
   if(req.expiration > 0)
     {
      const datetime exp_now = Platform_GetServerTime();
      if(exp_now > 0 && req.expiration <= exp_now)
        {
         report.ret = RetMake(RC_FATAL, 0, "INVALID_EXPIRATION");
         Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_EXPIRATION", req.sig.symbol));
         return(report);
        }
     }

   MarketSnapshot mkt;
   if(!Market_Snapshot(req.sig.symbol, mkt) || !mkt.data_valid)
     {
      report.ret = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "SNAPSHOT_UNAVAILABLE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=SNAPSHOT_UNAVAILABLE", req.sig.symbol));
      return(report);
     }

   if((mkt.meta.min_lot > 0.0 && req.lots < mkt.meta.min_lot - 1e-9) ||
      (mkt.meta.max_lot > 0.0 && req.lots > mkt.meta.max_lot + 1e-9))
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_VOLUME");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_VOLUME lots=%.4f min=%.4f max=%.4f",
                 req.sig.symbol, req.lots, mkt.meta.min_lot, mkt.meta.max_lot));
      return(report);
     }

   if(pol.max_spread_pts > 0.0 && mkt.spread_units > pol.max_spread_pts)
     {
      report.ret = RetMake(RC_SKIPPED, 0, "SPREAD_TOO_WIDE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=SPREAD spread=%.2f max=%.2f",
                 req.sig.symbol, mkt.spread_units, pol.max_spread_pts));
      return(report);
     }

   switch(req.sig.order_kind)
     {
      case OK_Market:
      case OK_Limit:
      case OK_Stop:
         break;
      default:
         report.ret = RetMake(RC_FATAL, 0, "UNSUPPORTED_ORDER_TYPE");
         Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=UNSUPPORTED_ORDER_TYPE kind=%d",
                    req.sig.symbol, (int)req.sig.order_kind));
         return(report);
     }
   const bool      is_long         = (req.sig.side == ES_Long);
   const OrderKind o_kind          = Exec_ResolveOrderKind(req.sig);
   const bool      is_pending      = Exec_IsPendingOrderKind(o_kind);
   if(is_pending && (!TSB::IsFinite(req.price) || req.price <= 0.0))
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_PENDING_PRICE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_PENDING_PRICE", req.sig.symbol));
      return(report);
     }
   const double    norm_sl         = (req.sl > 0.0 ? TSB::NormalizePrice(req.sl, mkt.meta.tick_size, mkt.meta.digits) : 0.0);
   const double    norm_tp         = (req.tp > 0.0 ? TSB::NormalizePrice(req.tp, mkt.meta.tick_size, mkt.meta.digits) : 0.0);
   const double    norm_pending_px = (is_pending ? TSB::NormalizePrice(req.price, mkt.meta.tick_size, mkt.meta.digits) : 0.0);

   if(is_pending && !Exec_ValidatePendingOrder(req.sig.side, o_kind, norm_pending_px, norm_sl, norm_tp, mkt))
     {
      report.ret = RetMake(RC_SKIPPED, 0, "PENDING_STOP_LEVEL_INVALID");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=PENDING_STOP_LEVEL price=%.5f",
                 req.sig.symbol, norm_pending_px));
      return(report);
     }

   if(norm_sl <= 0.0 && !pol.allow_naked_entry)
     {
      report.ret = RetMake(RC_SKIPPED, 0, "NAKED_ENTRY_REJECTED");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=NAKED_ENTRY_REJECTED", req.sig.symbol));
      return(report);
     }

   const bool has_bracket = (norm_sl > 0.0 || norm_tp > 0.0);
   bool defer_bracket = false;
   bool defer_sl      = false;
   bool defer_tp      = false;
   if(!is_pending && has_bracket)
     {
      const BracketCheckResult bchk = Exec_CheckBracketGeometry(is_long, norm_sl, norm_tp, mkt);
      if(bchk == BRK_CHK_INVALID)
        {
         report.ret = RetMake(RC_SKIPPED, 0, "BRACKET_WRONG_SIDE");
         Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=BRACKET_WRONG_SIDE sl=%.5f tp=%.5f",
                    req.sig.symbol, norm_sl, norm_tp));
         return(report);
        }
      if(bchk == BRK_CHK_DEFER)
        {
         defer_bracket = true;
         if(!Exec_ResolveDeferredLegs(is_long, norm_sl, norm_tp, mkt, pol.allow_deferred_sl, defer_sl, defer_tp))
           {
            report.ret = RetMake(RC_SKIPPED, 0, "BRACKET_SL_DEFER_DISABLED");
            Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=BRACKET_SL_DEFER_DISABLED sl=%.5f",
                       req.sig.symbol, norm_sl));
            return(report);
           }
        }
     }

   // Snapshot existing broker positions before sending (HEDGING & NETTING scale-in dedup).
   PositionInfo pre_open[];
   int pre_count = 0;
   if(!Platform_GetOpenPositionsChecked(req.sig.symbol, 0, false, pre_open, pre_count))
     {
      report.ret = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "PRE_POS_READ_FAILED");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=PRE_POS_READ_FAILED", req.sig.symbol));
      return(report);
     }

   // P0-2: Block entries on netting accounts when foreign-magic exposure exists on the symbol
   // so EA volume cannot merge into an aggregate position invisible to magic-filtered Kill/PM.
   if(mkt.account_mode != AM_Hedging && g_exec_filter_magic)
     {
      for(int k = 0; k < pre_count; ++k)
        {
         if(!TSB::IsOwnedMagic(pre_open[k].magic, g_exec_magic_base))
           {
            report.ret = RetMake(RC_SKIPPED, 0, "FOREIGN_NETTING_EXPOSURE");
            Kernel_Log("KERNEL_WARN", StringFormat("sym=%s msg=FOREIGN_NETTING_EXPOSURE foreign_magic=%llu",
                       req.sig.symbol, pre_open[k].magic));
            return(report);
           }
        }
     }
   ulong  pre_tickets[];
   ulong  pre_keys[];
   double pre_volumes[];
   ArrayResize(pre_tickets, pre_count);
   ArrayResize(pre_keys, pre_count);
   ArrayResize(pre_volumes, pre_count);
   for(int k = 0; k < pre_count; ++k)
     {
      pre_tickets[k] = pre_open[k].ticket;
      pre_keys[k]    = TSB::PositionKey(pre_open[k]);
      pre_volumes[k] = pre_open[k].volume;
     }

   ulong pre_order_tickets[];
   if(is_pending)
     {
      OrderInfo pre_ord[];
      int pre_ord_count = 0;
      if(!Platform_GetOpenOrdersChecked(req.sig.symbol, 0, false, pre_ord, pre_ord_count))
        {
         report.ret = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "PRE_ORD_READ_FAILED");
         Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=PRE_ORD_READ_FAILED", req.sig.symbol));
         return(report);
        }
      ArrayResize(pre_order_tickets, pre_ord_count);
      for(int k = 0; k < pre_ord_count; ++k)
         pre_order_tickets[k] = pre_ord[k].ticket;
     }

   const int max_attempts = MathMax(1, pol.max_retries + 1);
   report.volume_requested = req.lots;
   SendResult last_res;
   double sent_expected_px   = 0.0;
   bool   recovered_net_add  = false;
   bool   had_ambiguous_send = false;

   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      if(State_IsKillActive())
        {
         report.ret = RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE");
         Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=KILL_ACTIVE attempt=%d", req.sig.symbol, attempt));
         return(report);
        }

      report.attempts = attempt;
      SendRequest send;
      send.symbol       = req.sig.symbol;
      send.side         = req.sig.side;
      send.kind         = o_kind;
      send.volume       = req.lots;
      send.price        = is_pending
                          ? norm_pending_px
                          : TSB::NormalizePrice(is_long ? mkt.ask : mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
      double eff_send_sl = (defer_sl ? 0.0 : norm_sl);
      double eff_send_tp = (defer_tp ? 0.0 : norm_tp);
      if(!is_pending && mkt.account_mode != AM_Hedging)
        {
         // V463-20 / V464-05: Preserve existing netting position SL/TP unconditionally on opposite-side
         // partial reduction (vol < open volume keeps original direction open), and on deferred same-side scale-in.
         for(int pe = 0; pe < pre_count; ++pe)
           {
            if(pre_open[pe].is_long != is_long && (req.lots + 1e-9) < pre_open[pe].volume)
              {
               eff_send_sl = pre_open[pe].sl;
               eff_send_tp = pre_open[pe].tp;
               break;
              }
            if(pre_open[pe].is_long == is_long)
              {
               if(eff_send_sl <= 0.0 && pre_open[pe].sl > 0.0)
                  eff_send_sl = pre_open[pe].sl;
               else if(!defer_sl && eff_send_sl > 0.0 && pre_open[pe].sl > 0.0)
                 {
                  if(is_long && pre_open[pe].sl > eff_send_sl)
                     eff_send_sl = pre_open[pe].sl;
                  else if(!is_long && pre_open[pe].sl < eff_send_sl)
                     eff_send_sl = pre_open[pe].sl;
                 }
               if(eff_send_tp <= 0.0 && pre_open[pe].tp > 0.0)
                  eff_send_tp = pre_open[pe].tp;
              }
           }
        }
      send.sl           = eff_send_sl;
      send.tp           = eff_send_tp;
      send.deviation    = Exec_DeviationToBrokerPoints(pol.deviation_pts, mkt.meta, pol.distance_unit);
      send.magic        = req.magic;
      send.comment      = req.comment;
      send.filling      = pol.filling;
      send.auto_filling = pol.auto_filling;
      send.expiration   = req.expiration;
      sent_expected_px  = send.price;

      last_res.Reset();
      report.ret = Platform_SendOrder(send, last_res);
      report.raw_retcode = report.ret.last_error;

      if(report.ret.code == RC_OK || report.ret.code != RC_RETRYABLE)
         break;

      // P0-01: Ambiguous send (timeout/connection/unknown) must NEVER re-submit a 2nd risk-adding order.
      // Poll broker state for delayed visibility; if still unconfirmed, exit with unknown_outcome=true.
      const bool is_ambiguous_send = (report.ret.reason == RR_AmbiguousSend ||
                                      (report.ret.reason == RR_None && report.raw_retcode == 0));
      if(is_ambiguous_send)
        {
         had_ambiguous_send = true;
         if(Exec_PollAmbiguousRecovery(pol, max_attempts - attempt + 1, req, is_long, is_pending,
                                       o_kind, has_bracket, norm_sl, norm_tp, norm_pending_px,
                                       mkt.meta.tick_size, mkt.account_mode,
                                       pre_tickets, pre_keys, pre_volumes, pre_count,
                                       pre_order_tickets, last_res, report.ret,
                                       defer_bracket, recovered_net_add, mkt.time))
            had_ambiguous_send = false;
         break;
        }

      // P2-02: In non-blocking mode allow 1 fresh-quote retry on requote/price-changed;
      // yield other retryable rejections (and repeated requotes) to Kernel_QueueRetrySignal without 0ms spin.
      if(pol.non_blocking_poll &&
         (report.ret.reason != RR_RequoteOrPrice || attempt >= 2))
         break;

      // Definitive retryable rejection (e.g. REQUOTE/PRICE_CHANGED/BUSY): delay & check defensively before retry.
      Exec_RetryDelay(attempt, pol.retry_backoff_ms, pol.non_blocking_poll);

      bool rec_ambig = false;
      if(Exec_TryRecoverAfterRetry(req, is_long, is_pending, o_kind, has_bracket,
                                   norm_sl, norm_tp, norm_pending_px, mkt.meta.tick_size,
                                   mkt.account_mode,
                                   pre_tickets, pre_keys, pre_volumes, pre_count,
                                   pre_order_tickets, last_res, report.ret,
                                   defer_bracket, recovered_net_add, rec_ambig, mkt.time))
        {
         break;
        }
      // V466-13: Never resend a 2nd risk-adding order when retry recovery read failed or matched >1 candidates.
      if(rec_ambig)
        {
         had_ambiguous_send = true;
         break;
        }

      if(attempt >= max_attempts)
         break;

      if(!Market_Snapshot(req.sig.symbol, mkt) || !mkt.data_valid)
         break;
      if(pol.max_spread_pts > 0.0 && mkt.spread_units > pol.max_spread_pts)
        {
         report.ret = RetMake(RC_SKIPPED, 0, "SPREAD_TOO_WIDE_RETRY");
         break;
        }
      if(is_pending)
        {
         if(!Exec_ValidatePendingOrder(req.sig.side, o_kind, norm_pending_px, norm_sl, norm_tp, mkt))
           {
            report.ret = RetMake(RC_SKIPPED, 0, "PENDING_STOP_LEVEL_RETRY");
            break;
           }
        }
      else if(has_bracket)
        {
         const BracketCheckResult rchk = Exec_CheckBracketGeometry(is_long, norm_sl, norm_tp, mkt);
         if(rchk == BRK_CHK_INVALID)
           {
            report.ret = RetMake(RC_SKIPPED, 0, "BRACKET_WRONG_SIDE_RETRY");
            break;
           }
         defer_bracket = (rchk == BRK_CHK_DEFER);
         defer_sl      = false;
         defer_tp      = false;
         if(defer_bracket && !Exec_ResolveDeferredLegs(is_long, norm_sl, norm_tp, mkt, pol.allow_deferred_sl, defer_sl, defer_tp))
           {
            report.ret = RetMake(RC_SKIPPED, 0, "BRACKET_SL_DEFER_DISABLED_RETRY");
            break;
           }
        }
     }

   report.deal_ticket     = last_res.deal_ticket;
   report.order_ticket    = last_res.order_ticket;
   report.position_ticket = last_res.position_ticket;
   report.expected_price  = sent_expected_px;
   report.price_filled    = last_res.price_filled;
   report.volume_filled   = last_res.volume_filled;

   if(report.ret.code != RC_OK)
     {
      if(had_ambiguous_send)
        {
         report.unknown_outcome = true;
         Exec_MarkDirty();
         if(!is_pending && has_bracket)
            Exec_MarkUnverifiedBracket(req.sig.symbol, req.magic, is_long, norm_sl, norm_tp);
         else if(is_pending)
            Exec_RecordAsyncOrder(last_res.order_ticket, req.sig.symbol, req.magic, is_long, req.lots);
        }
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s rc=%s err=%d attempts=%d unk=%d msg=%s",
                 req.sig.symbol, TSB::RCToString(report.ret.code), report.ret.last_error,
                 report.attempts, (report.unknown_outcome ? 1 : 0), report.ret.msg));
      return(report);
     }

   bool slip_recorded = false;
   if(!is_pending && !recovered_net_add)
      Exec_RecordEntrySlippage(is_long, sent_expected_px, mkt.meta, pol.distance_unit, report, slip_recorded);

   Exec_MarkDirty();
   const double logged_vol = (report.volume_filled > 0.0 ? report.volume_filled : req.lots);
   Kernel_Log("ORDER_SUBMIT", StringFormat("sym=%s side=%s lots=%.2f exp=%.5f price=%.5f slip=%.2f order=%llu deal=%llu pos=%llu partial=%d",
              req.sig.symbol, (is_long ? "LONG" : "SHORT"), logged_vol,
              report.expected_price, report.price_filled, report.slippage_units,
              report.order_ticket, report.deal_ticket, report.position_ticket,
              (last_res.partial_fill ? 1 : 0)));

   report.partial_fill = last_res.partial_fill;
   if(last_res.partial_fill)
     {
      const double rem_vol = MathMax(0.0, req.lots - report.volume_filled);
      if(rem_vol > 1e-9 && (is_pending || pol.filling == FP_RETURN || last_res.has_resting_remainder))
        {
         double pre_same_vol = 0.0;
         double pre_opp_vol  = 0.0;
         // V466-07: Filter pre_open[] by the exact (symbol, magic) scope used by Exec_ReconcileAsyncOrders.
         for(int pe = 0; pe < pre_count; ++pe)
           {
            if(pre_open[pe].symbol != req.sig.symbol)
               continue;
            if(mkt.account_mode == AM_Hedging && req.magic > 0 && pre_open[pe].magic != req.magic)
               continue;
            if(pre_open[pe].is_long == is_long)
               pre_same_vol += pre_open[pe].volume;
            else
               pre_opp_vol += pre_open[pe].volume;
           }
         double target_vol = 0.0;
         bool   target_red = false;
         if(!is_pending)
           {
            if(mkt.account_mode != AM_Hedging && pre_opp_vol > 1e-9)
              {
               const double net_after = pre_same_vol - pre_opp_vol + req.lots;
               if(net_after > 1e-6)
                  target_vol = net_after; // Netting flip to same side
               else
                 {
                  target_red = true;
                  target_vol = MathMax(0.0, -net_after); // Netting partial reduction or exact close (0.0)
                 }
              }
            else
               target_vol = pre_same_vol + req.lots;
           }
         const ulong rec_magic = (mkt.account_mode != AM_Hedging ? 0 : req.magic);
         Exec_RecordAsyncOrder(report.order_ticket, req.sig.symbol, rec_magic, is_long, rem_vol, target_vol, target_red);
        }
      Kernel_Log("ORDER_PARTIAL_FILL", StringFormat("sym=%s req=%.2f filled=%.2f",
                 req.sig.symbol, req.lots, report.volume_filled));
     }

   bool is_netting_partial_red = false;
   bool netting_partial_had_sl = false;
   if(!is_pending && mkt.account_mode != AM_Hedging)
     {
      for(int pe = 0; pe < pre_count; ++pe)
        {
         if(pre_open[pe].is_long != is_long && (req.lots + 1e-9) < pre_open[pe].volume)
           {
            is_netting_partial_red = true;
            netting_partial_had_sl = (pre_open[pe].sl > 0.0);
            break;
           }
        }
     }
   const bool unverified_async = (last_res.accepted_async &&
                                  (report.position_ticket == 0 || report.volume_filled <= 0.0));
   if(is_pending || is_netting_partial_red || (!has_bracket && !last_res.bracket_deferred && !unverified_async))
     {
      report.bracket_status = (is_netting_partial_red && netting_partial_had_sl ? BRK_OK : BRK_NONE);
      return(report);
     }
   if(!defer_bracket && !last_res.bracket_deferred && !unverified_async)
     {
      report.bracket_status = BRK_OK;
      return(report);
     }

   Exec_PollPostFillAndBracket(pol, req, is_long, has_bracket, norm_sl, norm_tp,
                               sent_expected_px, recovered_net_add, mkt,
                               pre_tickets, pre_keys, report, slip_recorded);
   return(report);
  }

#endif // EXECUTIONOMS_MQH
