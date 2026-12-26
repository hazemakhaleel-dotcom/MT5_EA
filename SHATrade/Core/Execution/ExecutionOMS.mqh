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

   MarketSnapshot mkt;
   if(!Market_Snapshot(req.sig.symbol, mkt) || !mkt.data_valid)
     {
      report.ret = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "SNAPSHOT_UNAVAILABLE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=SNAPSHOT_UNAVAILABLE", req.sig.symbol));
      return(report);
     }

   if(pol.max_spread_pts > 0.0 && mkt.spread_units > pol.max_spread_pts)
     {
      report.ret = RetMakeReason(RC_SKIPPED, 0, RR_SpreadTooWide, "SPREAD_TOO_WIDE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=SPREAD spread=%.2f max=%.2f",
                 req.sig.symbol, mkt.spread_units, pol.max_spread_pts));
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

   // Snapshot existing broker positions before sending (HEDGING & NETTING scale-in/reduction protection).
   PositionInfo pre_open[];
   int pre_count = 0;
   if(!Platform_GetOpenPositionsChecked(req.sig.symbol, 0, false, pre_open, pre_count))
     {
      report.ret = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "PRE_POS_READ_FAILED");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=PRE_POS_READ_FAILED", req.sig.symbol));
      return(report);
     }

   // Block entries on netting accounts when foreign-magic exposure exists on the symbol
   // so EA volume cannot merge into an aggregate position invisible to magic-filtered Kill/PM.
   int net_existing_idx = -1;
   if(mkt.account_mode != AM_Hedging)
     {
      for(int k = 0; k < pre_count; ++k)
        {
         if(g_exec_filter_magic && !TSB::IsOwnedMagic(pre_open[k].magic, g_exec_magic_base))
           {
            report.ret = RetMake(RC_SKIPPED, 0, "FOREIGN_NETTING_EXPOSURE");
            Kernel_Log("KERNEL_WARN", StringFormat("sym=%s msg=FOREIGN_NETTING_EXPOSURE foreign_magic=%llu",
                       req.sig.symbol, pre_open[k].magic));
            return(report);
           }
         if(net_existing_idx < 0)
            net_existing_idx = k;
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
      send.sl           = (defer_sl ? 0.0 : norm_sl);
      send.tp           = (defer_tp ? 0.0 : norm_tp);

      // Netting SL/TP preservation: never let a partial reduction or scale-in wipe an existing position's SL/TP.
      if(!is_pending && mkt.account_mode != AM_Hedging && net_existing_idx >= 0)
        {
         const PositionInfo ex = pre_open[net_existing_idx];
         if(ex.is_long != is_long && req.lots < ex.volume - 1e-9)
           {
            send.sl = ex.sl;
            send.tp = ex.tp;
           }
         else if(ex.is_long == is_long)
           {
            if(ex.sl > 0.0)
              {
               if(send.sl <= 0.0)
                  send.sl = ex.sl;
               else
                  send.sl = (is_long ? MathMax(ex.sl, send.sl) : MathMin(ex.sl, send.sl));
              }
            if(send.tp <= 0.0 && ex.tp > 0.0)
               send.tp = ex.tp;
           }
        }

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

      if(report.ret.code == RC_OK)
         break;

      // Ambiguous send (TIMEOUT/CONNECTION/0): NEVER re-submit a 2nd risk-adding order.
      // Poll broker state for delayed visibility; if still unconfirmed, exit with unknown_outcome=true.
      if(report.ret.reason == RR_AmbiguousSend)
        {
         had_ambiguous_send = true;
         if(Exec_PollAmbiguousRecovery(pol, max_attempts - attempt + 1, req, is_long, is_pending,
                                       o_kind, has_bracket, norm_sl, norm_tp, norm_pending_px,
                                       mkt.meta.tick_size, mkt.account_mode,
                                       pre_tickets, pre_keys, pre_volumes, pre_count,
                                       pre_order_tickets, last_res, report.ret,
                                       defer_bracket, recovered_net_add))
            had_ambiguous_send = false;
         break;
        }

      if(report.ret.code != RC_RETRYABLE)
         break;

      // Definitive retryable rejection (e.g. REQUOTE/PRICE_CHANGED/BUSY): delay & check defensively before retry.
      Exec_RetryDelay(attempt, pol.retry_backoff_ms);

      if(Exec_TryRecoverAfterRetry(req, is_long, is_pending, o_kind, has_bracket,
                                   norm_sl, norm_tp, norm_pending_px, mkt.meta.tick_size,
                                   mkt.account_mode,
                                   pre_tickets, pre_keys, pre_volumes, pre_count,
                                   pre_order_tickets, last_res, report.ret,
                                   defer_bracket, recovered_net_add))
        {
         break;
        }

      if(attempt >= max_attempts)
         break;

      if(!Market_Snapshot(req.sig.symbol, mkt) || !mkt.data_valid)
         break;
      if(pol.max_spread_pts > 0.0 && mkt.spread_units > pol.max_spread_pts)
        {
         report.ret = RetMakeReason(RC_SKIPPED, 0, RR_SpreadTooWide, "SPREAD_TOO_WIDE_RETRY");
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
   report.partial_fill = last_res.partial_fill;

   if(is_pending || (!has_bracket && !last_res.bracket_deferred))
     {
      report.bracket_status = BRK_NONE;
     }
   else if(!defer_bracket && !last_res.bracket_deferred)
     {
      report.bracket_status = BRK_OK;
     }
   else
     {
      Exec_PollPostFillAndBracket(pol, req, is_long, has_bracket, norm_sl, norm_tp,
                                  sent_expected_px, recovered_net_add, mkt,
                                  pre_tickets, pre_keys, pre_volumes, pre_count, report, slip_recorded);
     }

   const double logged_vol = (report.volume_filled > 0.0 ? report.volume_filled : req.lots);
   Kernel_Log("ORDER_SUBMIT", StringFormat("sym=%s side=%s lots=%.2f exp=%.5f price=%.5f slip=%.2f order=%llu deal=%llu pos=%llu partial=%d",
              req.sig.symbol, (is_long ? "LONG" : "SHORT"), logged_vol,
              report.expected_price, report.price_filled, report.slippage_units,
              report.order_ticket, report.deal_ticket, report.position_ticket,
              (last_res.partial_fill ? 1 : 0)));
   if(last_res.partial_fill)
      Kernel_Log("ORDER_PARTIAL_FILL", StringFormat("sym=%s req=%.2f filled=%.2f",
                 req.sig.symbol, req.lots, report.volume_filled));
   return(report);
  }

#endif // EXECUTIONOMS_MQH
