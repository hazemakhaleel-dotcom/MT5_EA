//+------------------------------------------------------------------+
//| ExecutionOMS.mqh                                                 |
//| Single source of truth for broker order placement, modify, close |
//+------------------------------------------------------------------+
#ifndef EXECUTIONOMS_MQH
#define EXECUTIONOMS_MQH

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
                                      bool &recovered_net_add)
  {
   if(!is_pending)
     {
      PositionInfo cur_pos[];
      const int cur_cnt = Platform_GetOpenPositions(req.sig.symbol, 0, false, cur_pos);
      if(!Platform_LastReadOk())
         return(false);
      for(int k = 0; k < cur_cnt; ++k)
        {
         if(cur_pos[k].is_long != is_long)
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
         const bool is_new_pos = (pre_idx < 0 && cur_pos[k].magic == req.magic);
         const bool is_net_add = (pre_idx >= 0 && acct_mode != AM_Hedging &&
                                  cur_pos[k].magic == req.magic &&
                                  (cur_pos[k].volume > pre_volumes[pre_idx] + 1e-9));
         if(is_new_pos || is_net_add)
           {
            last_res.position_ticket = ckey;
            last_res.price_filled    = (is_net_add ? 0.0 : cur_pos[k].open_price);
            last_res.volume_filled   = (is_net_add ? (cur_pos[k].volume - pre_volumes[pre_idx]) : cur_pos[k].volume);
            recovered_net_add        = is_net_add;
            out_ret                  = RetOk("RECOVERED_AFTER_RETRY");
            if(has_bracket)
              {
               const bool missing_sl = (norm_sl > 0.0 && cur_pos[k].sl <= 0.0);
               const bool missing_tp = (norm_tp > 0.0 && cur_pos[k].tp <= 0.0);
               if(missing_sl || missing_tp)
                  defer_bracket = true;
              }
            return(true);
           }
        }
      return(false);
     }

   OrderInfo cur_ord[];
   const int cur_cnt = Platform_GetOpenOrders(req.sig.symbol, 0, false, cur_ord);
   if(!Platform_LastReadOk())
      return(false);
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
                                       bool &recovered_net_add)
  {
   const int polls = MathMax(1, MathMin(6, max_polls));
   for(int p = 1; p <= polls; ++p)
     {
      Exec_RetryDelay(p, pol.retry_backoff_ms);
      if(Exec_TryRecoverAfterRetry(req, is_long, is_pending, o_kind, has_bracket,
                                   norm_sl, norm_tp, norm_pending_px, tick_size, acct_mode,
                                   pre_tickets, pre_keys, pre_volumes, pre_count,
                                   pre_order_tickets, last_res, out_ret,
                                   defer_bracket, recovered_net_add))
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
   ulong  pos_key      = report.position_ticket;
   bool   pos_verified = false;
   double matched_sl   = 0.0;
   double matched_tp   = 0.0;
   const ulong start_ms = Platform_GetTickCountMs();
   const ulong poll_ms  = (pol.fill_poll_ms > 0 ? (ulong)pol.fill_poll_ms : 0);
   bool attached = !has_bracket;

   for(int p = 0; p < 10; ++p)
     {
      PositionInfo open_pos[];
      const int found = Platform_GetOpenPositions(req.sig.symbol, 0, false, open_pos);
      if(!Platform_LastReadOk())
        {
         if(poll_ms == 0 || (Platform_GetTickCountMs() - start_ms) >= poll_ms)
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
               open_pos[k].is_long == is_long)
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
            if((open_pos[k].ticket == report.order_ticket || TSB::PositionKey(open_pos[k]) == report.order_ticket) &&
               open_pos[k].is_long == is_long)
              {
               matched_idx = k;
               break;
              }
           }
        }
      if(matched_idx < 0)
        {
         for(int k = 0; k < found; ++k)
           {
            if(open_pos[k].magic == req.magic &&
               open_pos[k].is_long == is_long &&
               !Exec_TicketInList(pre_tickets, open_pos[k].ticket) &&
               !Exec_TicketInList(pre_keys, TSB::PositionKey(open_pos[k])))
              {
               matched_idx = k;
               break;
              }
           }
        }
      if(matched_idx < 0 && mkt.account_mode != AM_Hedging && found == 1 &&
         open_pos[0].magic == req.magic &&
         open_pos[0].is_long == is_long &&
         (recovered_net_add ||
          (!Exec_TicketInList(pre_tickets, open_pos[0].ticket) &&
           !Exec_TicketInList(pre_keys, TSB::PositionKey(open_pos[0])))))
         matched_idx = 0;

      if(matched_idx >= 0)
        {
         pos_ticket   = open_pos[matched_idx].ticket;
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
         if(Market_Snapshot(req.sig.symbol, post_mkt) &&
            Exec_CheckBracketGeometry(is_long, norm_sl, norm_tp, post_mkt) == BRK_CHK_OK)
           {
            const double eff_sl = (norm_sl > 0.0 ? norm_sl : matched_sl);
            const double eff_tp = (norm_tp > 0.0 ? norm_tp : matched_tp);
            const RetInfo mod = Platform_ModifyPosition(pos_ticket, eff_sl, eff_tp);
            if(mod.code == RC_OK)
              {
               attached = true;
               break;
              }
            if(mod.code != RC_RETRYABLE)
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

      if(poll_ms == 0 || (Platform_GetTickCountMs() - start_ms) >= poll_ms)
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
      Exec_MarkBracketDeferred(pos_key, req.sig.symbol, norm_sl, norm_tp, matched_sl, matched_tp);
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

// Risk-adding operation: ALWAYS rejected immediately when Kill is active.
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
      report.ret = RetMake(RC_SKIPPED, 0, "SPREAD_TOO_WIDE");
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

   // Snapshot existing broker positions before sending (HEDGING & NETTING scale-in dedup).
   PositionInfo pre_open[];
   const int pre_count = Platform_GetOpenPositions(req.sig.symbol, 0, false, pre_open);
   if(!Platform_LastReadOk())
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
      const int pre_ord_count = Platform_GetOpenOrders(req.sig.symbol, 0, false, pre_ord);
      if(!Platform_LastReadOk())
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

      // P0-01: Ambiguous send (TIMEOUT=10012, CONNECTION=10031, or 0) must NEVER re-submit a 2nd risk-adding order.
      // Poll broker state for delayed visibility; if still unconfirmed, exit with unknown_outcome=true.
      if(report.raw_retcode == 10012 || report.raw_retcode == 10031 || report.raw_retcode == 0)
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
         report.unknown_outcome = true;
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
      Kernel_Log("ORDER_PARTIAL_FILL", StringFormat("sym=%s req=%.2f filled=%.2f",
                 req.sig.symbol, req.lots, report.volume_filled));

   if(is_pending || (!has_bracket && !last_res.bracket_deferred))
     {
      report.bracket_status = BRK_NONE;
      return(report);
     }

   if(!defer_bracket && !last_res.bracket_deferred)
     {
      report.bracket_status = BRK_OK;
      return(report);
     }

   Exec_PollPostFillAndBracket(pol, req, is_long, has_bracket, norm_sl, norm_tp,
                               sent_expected_px, recovered_net_add, mkt,
                               pre_tickets, pre_keys, report, slip_recorded);
   return(report);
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
   const int nl = Platform_GetOpenPositions(symbol, 0, false, live);
   if(!Platform_LastReadOk())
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
         if(!Exec_IsStrictlyRiskReducingSL(ticket, symbol, norm_sl, norm_tp))
            return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_NON_REDUCING"));
        }

      last = Platform_ModifyPosition(ticket, norm_sl, norm_tp);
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
   PositionInfo pre_pos[];
   const int npre = Platform_GetOpenPositions(symbol, 0, false, pre_pos);
   if(Platform_LastReadOk())
     {
      for(int k = 0; k < npre; ++k)
        {
         if(pre_pos[k].ticket == ticket || TSB::PositionKey(pre_pos[k]) == ticket)
           {
            live_ticket   = pre_pos[k].ticket;
            pos_key       = TSB::PositionKey(pre_pos[k]);
            orig_is_long  = pre_pos[k].is_long;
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
         // P0/P1-6: Poll up to fill_poll_ms stability window for async close settlement before declaring partial close.
         bool   still_open     = false;
         bool   settle_disconn = false;
         double last_rem_vol   = -1.0;
         const ulong base_window_ms = (g_exec_policy.fill_poll_ms > 0 ? (ulong)g_exec_policy.fill_poll_ms : 0);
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
            const int nr = Platform_GetOpenPositions(symbol, 0, false, rem);
            if(!Platform_LastReadOk())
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
            const ulong total_elapsed  = now_ms - settle_origin_ms;
            const ulong stable_elapsed = now_ms - stable_start_ms;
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
            if(attempt >= max_attempts)
               return(last);
            Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
            continue;
           }

         had_retryable_close = true;
         last = RetMake(RC_RETRYABLE, 0, "PARTIAL_CLOSE_REMAINING");
         if(attempt >= max_attempts)
            return(RetMake(RC_FATAL, 0, "PARTIAL_CLOSE_INCOMPLETE"));
         Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
         continue;
        }
      if(last.code == RC_SKIPPED)
        {
         // P1-19: If a prior close attempt timed out/retried and position is now gone, treat as recovered OK.
         if(had_retryable_close && last.msg == "POSITION_ALREADY_CLOSED")
           {
            Exec_MarkDirty();
            return(RetOk("CLOSE_RECOVERED"));
           }
         return(last);
        }
      if(last.code == RC_RETRYABLE)
         had_retryable_close = true;
      if(last.code != RC_RETRYABLE || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, g_exec_policy.retry_backoff_ms);
     }
   return(last);
  }

// Risk-reducing operation: ALWAYS allowed even when Kill is active.
inline RetInfo Exec_CancelOrder(const ulong ticket)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_ORDER_TICKET"));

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
   Platform_GetOpenPositions(symbol_filter, magic_base, filter_magic, broker_pos);
   const bool pos_read_ok = Platform_LastReadOk();
   OrderInfo broker_ord[];
   Platform_GetOpenOrders(symbol_filter, magic_base, filter_magic, broker_ord);
   const bool ord_read_ok = Platform_LastReadOk();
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

   if(ArraySize(broker_pos) == 0 && ArraySize(broker_ord) == 0 &&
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

#endif // EXECUTIONOMS_MQH
