//+------------------------------------------------------------------+
//| ExecutionOMS.mqh                                                 |
//| Single source of truth for broker order placement, modify, close |
//+------------------------------------------------------------------+
#ifndef EXECUTIONOMS_MQH
#define EXECUTIONOMS_MQH

#include "Execution.types.mqh"
#include "Execution.inputs.mqh"
#include "Execution.retry.mqh"
#include "Execution.brackets.mqh"
#include "Execution.reconcile.mqh"
#include "../Adapter/AdapterMQL5.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../State/StateManager.mqh"
#include "../Kernel/Logger.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.util.mqh"

inline bool Exec_IsPendingOrderType(const ENUM_ORDER_TYPE type)
  {
   return(type == ORDER_TYPE_BUY_LIMIT ||
          type == ORDER_TYPE_SELL_LIMIT ||
          type == ORDER_TYPE_BUY_STOP ||
          type == ORDER_TYPE_SELL_STOP);
  }

inline ENUM_ORDER_TYPE Exec_ResolveOrderType(const OrderCandidate &cand)
  {
   if(Exec_IsPendingOrderType(cand.order_type))
      return(cand.order_type);
   return(cand.side == ES_Long ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
  }

// Risk-adding operation: ALWAYS rejected immediately when Kill is active.
inline ExecReport Exec_PlaceEntry(const ExecPolicy &pol, const ExecRequest &req)
  {
   ExecReport report;

   if(State_IsKillActive())
     {
      report.ret = RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=KILL_ACTIVE", req.cand.symbol));
      return(report);
     }

   if(req.cand.symbol == "" || (req.cand.side != ES_Long && req.cand.side != ES_Short))
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_SIDE_OR_SYMBOL");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_SIDE_OR_SYMBOL", req.cand.symbol));
      return(report);
     }

   if(req.lots <= 0.0)
     {
      report.ret = RetMake(RC_FATAL, 0, "INVALID_VOLUME");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=INVALID_VOLUME", req.cand.symbol));
      return(report);
     }

   MarketSnapshot mkt;
   if(!Market_Snapshot(req.cand.symbol, mkt) || !mkt.data_valid)
     {
      report.ret = RetMake(RC_RETRYABLE, Adapter_LastError(), "SNAPSHOT_UNAVAILABLE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=SNAPSHOT_UNAVAILABLE", req.cand.symbol));
      return(report);
     }

   if(pol.max_spread_pts > 0.0 && mkt.spread_pts > pol.max_spread_pts)
     {
      report.ret = RetMake(RC_SKIPPED, 0, "SPREAD_TOO_WIDE");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=SPREAD spread=%.1f max=%.1f",
                 req.cand.symbol, mkt.spread_pts, pol.max_spread_pts));
      return(report);
     }

   const bool is_long           = (req.cand.side == ES_Long);
   const ENUM_ORDER_TYPE o_type = Exec_ResolveOrderType(req.cand);
   const bool is_pending        = Exec_IsPendingOrderType(o_type);
   const double norm_sl         = (req.sl > 0.0 ? TSB::NormalizePrice(req.sl, mkt.meta.tick_size, mkt.meta.digits) : 0.0);
   const double norm_tp         = (req.tp > 0.0 ? TSB::NormalizePrice(req.tp, mkt.meta.tick_size, mkt.meta.digits) : 0.0);
   const double norm_pending_px = (is_pending ? TSB::NormalizePrice(req.price, mkt.meta.tick_size, mkt.meta.digits) : 0.0);

   if(is_pending && !Exec_ValidatePendingOrder(o_type, norm_pending_px, norm_sl, norm_tp, mkt))
     {
      report.ret = RetMake(RC_SKIPPED, 0, "PENDING_STOP_LEVEL_INVALID");
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=PENDING_STOP_LEVEL price=%.5f",
                 req.cand.symbol, norm_pending_px));
      return(report);
     }

   const bool has_bracket = (norm_sl > 0.0 || norm_tp > 0.0);
   bool defer_bracket     = (!is_pending && has_bracket && !Exec_CanAttachBracket(is_long, norm_sl, norm_tp, mkt));

   const int max_attempts = MathMax(1, pol.max_retries + 1);
   SendResult last_res;

   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      if(State_IsKillActive())
        {
         report.ret = RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE");
         Kernel_Log("ORDER_REJECT", StringFormat("sym=%s reason=KILL_ACTIVE attempt=%d", req.cand.symbol, attempt));
         return(report);
        }

      report.attempts = attempt;
      SendRequest send;
      send.symbol       = req.cand.symbol;
      send.type         = o_type;
      send.volume       = req.lots;
      send.price        = is_pending
                          ? norm_pending_px
                          : TSB::NormalizePrice(is_long ? mkt.ask : mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
      send.sl           = (defer_bracket ? 0.0 : norm_sl);
      send.tp           = (defer_bracket ? 0.0 : norm_tp);
      send.deviation    = pol.deviation_pts;
      send.magic        = req.magic;
      send.comment      = StringSubstr(req.comment, 0, 31);
      send.filling      = pol.filling;
      send.auto_filling = pol.auto_filling;
      send.expiration   = req.expiration;

      last_res = SendResult();
      report.ret = Adapter_Send(send, last_res);

      if(report.ret.code == RC_OK)
         break;

      if(!Exec_IsRetryable(report.ret.code) || attempt >= max_attempts)
         break;

      Exec_RetryDelay(attempt, pol.retry_backoff_ms);
      if(!Market_Snapshot(req.cand.symbol, mkt) || !mkt.data_valid)
         break;
      if(pol.max_spread_pts > 0.0 && mkt.spread_pts > pol.max_spread_pts)
        {
         report.ret = RetMake(RC_SKIPPED, 0, "SPREAD_TOO_WIDE_RETRY");
         break;
        }
      defer_bracket = (!is_pending && has_bracket && !Exec_CanAttachBracket(is_long, norm_sl, norm_tp, mkt));
     }

   report.deal_ticket     = last_res.deal_ticket;
   report.order_ticket    = last_res.order_ticket;
   report.position_ticket = last_res.position_ticket;
   report.price_filled    = last_res.price_filled;
   report.volume_filled   = last_res.volume_filled;

   if(report.ret.code != RC_OK)
     {
      Kernel_Log("ORDER_REJECT", StringFormat("sym=%s rc=%s err=%d attempts=%d msg=%s",
                 req.cand.symbol, TSB::RCToString(report.ret.code), report.ret.last_error,
                 report.attempts, report.ret.msg));
      return(report);
     }

   Exec_MarkDirty();
   const double logged_vol = (report.volume_filled > 0.0 ? report.volume_filled : req.lots);
   Kernel_Log("ORDER_SUBMIT", StringFormat("sym=%s side=%s lots=%.2f price=%.5f order=%llu deal=%llu pos=%llu partial=%d",
              req.cand.symbol, (is_long ? "LONG" : "SHORT"), logged_vol,
              report.price_filled, report.order_ticket, report.deal_ticket, report.position_ticket,
              (last_res.raw_retcode == TRADE_RETCODE_DONE_PARTIAL ? 1 : 0)));

   if(last_res.raw_retcode == TRADE_RETCODE_DONE_PARTIAL)
      Kernel_Log("ORDER_PARTIAL_FILL", StringFormat("sym=%s req=%.2f filled=%.2f",
                 req.cand.symbol, req.lots, report.volume_filled));

   if(is_pending || !has_bracket)
     {
      report.bracket_status = BRK_NONE;
      return(report);
     }

   if(!defer_bracket)
     {
      report.bracket_status = BRK_OK;
      return(report);
     }

   // Two-step bracket attach: verify live broker position ticket before attaching or deferring.
   ulong pos_ticket   = report.position_ticket;
   bool  pos_verified = false;
   const ulong start_ms = Adapter_GetTickCountMs();
   const ulong poll_ms  = (pol.fill_poll_ms > 0 ? (ulong)pol.fill_poll_ms : 0);
   bool attached = false;

   for(int p = 0; p < 10; ++p)
     {
      BrokerPosition open_pos[];
      const int found = Adapter_GetOpenPositions(req.cand.symbol, req.magic, false, open_pos);
      ulong matched = 0;

      if(pos_ticket > 0)
        {
         for(int k = 0; k < found; ++k)
           {
            if(open_pos[k].ticket == pos_ticket)
              {
               matched = open_pos[k].ticket;
               break;
              }
           }
        }
      if(matched == 0)
        {
         for(int k = 0; k < found; ++k)
           {
            if(open_pos[k].magic == req.magic)
              {
               matched = open_pos[k].ticket;
               break;
              }
           }
        }
      if(matched == 0 && mkt.account_mode == AM_Netting && found == 1)
         matched = open_pos[0].ticket;

      if(matched > 0)
        {
         pos_ticket   = matched;
         pos_verified = true;
         MarketSnapshot post_mkt;
         if(Market_Snapshot(req.cand.symbol, post_mkt) &&
            Exec_CanAttachBracket(is_long, norm_sl, norm_tp, post_mkt))
           {
            const RetInfo mod = Adapter_PositionModifyByTicket(pos_ticket, norm_sl, norm_tp);
            if(mod.code == RC_OK)
              {
               attached = true;
               break;
              }
           }
        }

      if(poll_ms == 0 || (Adapter_GetTickCountMs() - start_ms) >= poll_ms)
         break;
      Adapter_SleepMs(200);
     }

   report.position_ticket = (pos_verified ? pos_ticket : 0);
   if(attached)
     {
      report.bracket_status = BRK_OK;
     }
   else if(pos_verified)
     {
      report.bracket_status = BRK_DEFERRED;
      Exec_MarkBracketDeferred(pos_ticket, req.cand.symbol, norm_sl, norm_tp);
      Kernel_Log("BRACKET_DEFERRED", StringFormat("sym=%s ticket=%llu sl=%.5f tp=%.5f",
                 req.cand.symbol, pos_ticket, norm_sl, norm_tp));
     }
   else
     {
      report.bracket_status = BRK_FAILED;
      Kernel_Log("BRACKET_UNVERIFIED", StringFormat("sym=%s order=%llu deal=%llu sl=%.5f tp=%.5f",
                 req.cand.symbol, report.order_ticket, report.deal_ticket, norm_sl, norm_tp));
     }

   return(report);
  }

// Position-modifying operation: rejected immediately when Kill is active.
inline RetInfo Exec_AttachOrModify(const ulong ticket,
                                   const string symbol,
                                   const double sl,
                                   const double tp)
  {
   if(State_IsKillActive())
      return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE"));

   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));

   double norm_sl = sl;
   double norm_tp = tp;
   MarketSnapshot mkt;
   if(symbol != "" && Market_Snapshot(symbol, mkt))
     {
      if(sl > 0.0)
         norm_sl = TSB::NormalizePrice(sl, mkt.meta.tick_size, mkt.meta.digits);
      if(tp > 0.0)
         norm_tp = TSB::NormalizePrice(tp, mkt.meta.tick_size, mkt.meta.digits);
     }

   const int max_attempts = MathMax(1, INP_ExecMaxRetries + 1);
   RetInfo last;
   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      if(State_IsKillActive())
         return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE"));

      last = Adapter_PositionModifyByTicket(ticket, norm_sl, norm_tp);
      if(last.code == RC_OK || last.code == RC_SKIPPED)
        {
         if(last.code == RC_OK)
            Exec_MarkDirty();
         return(last);
        }
      if(!Exec_IsRetryable(last.code) || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, INP_ExecRetryBackoffMs);
     }
   return(last);
  }

// Compatibility overload resolving ticket using active magic filter.
inline RetInfo Exec_AttachOrModify(const string symbol, const double sl, const double tp)
  {
   if(State_IsKillActive())
      return(RetMake(RC_KILL_ACTIVE, 0, "REJECTED_KILL_ACTIVE"));

   BrokerPosition open_pos[];
   if(Adapter_GetOpenPositions(symbol, g_exec_magic_base, g_exec_filter_magic, open_pos) <= 0)
      return(RetMake(RC_SKIPPED, 0, "NO_POSITION"));
   return(Exec_AttachOrModify(open_pos[0].ticket, symbol, sl, tp));
  }

// Risk-reducing operation: ALWAYS allowed even when Kill is active; retries residual partial closes.
inline RetInfo Exec_ClosePosition(const ulong ticket,
                                  const string symbol,
                                  const int deviation_pts = -1)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));

   const int dev = (deviation_pts >= 0 ? deviation_pts : INP_ExecMaxDeviationPts);
   const int max_attempts = MathMax(1, INP_ExecMaxRetries + 1);
   RetInfo last;

   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      last = Adapter_PositionCloseByTicket(ticket, dev);
      if(last.code == RC_OK)
        {
         Exec_MarkDirty();
         // Verify full close (handles TRADE_RETCODE_DONE_PARTIAL residual volume).
         BrokerPosition rem[];
         const int nr = Adapter_GetOpenPositions(symbol, 0, false, rem);
         bool still_open = false;
         for(int k = 0; k < nr; ++k)
           {
            if(rem[k].ticket == ticket)
              {
               still_open = true;
               break;
              }
           }
         if(!still_open)
            return(last);

         last = RetMake(RC_RETRYABLE, 0, "PARTIAL_CLOSE_REMAINING");
         if(attempt >= max_attempts)
            return(RetMake(RC_FATAL, 0, "PARTIAL_CLOSE_INCOMPLETE"));
         Exec_RetryDelay(attempt, INP_ExecRetryBackoffMs);
         continue;
        }
      if(last.code == RC_SKIPPED)
         return(last);
      if(!Exec_IsRetryable(last.code) || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, INP_ExecRetryBackoffMs);
     }
   return(last);
  }

// Risk-reducing operation: ALWAYS allowed even when Kill is active.
inline RetInfo Exec_CancelOrder(const ulong ticket)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_ORDER_TICKET"));

   const int max_attempts = MathMax(1, INP_ExecMaxRetries + 1);
   RetInfo last;

   for(int attempt = 1; attempt <= max_attempts; ++attempt)
     {
      last = Adapter_OrderCancel(ticket);
      if(last.code == RC_OK || last.code == RC_SKIPPED)
        {
         if(last.code == RC_OK)
            Exec_MarkDirty();
         return(last);
        }
      if(!Exec_IsRetryable(last.code) || attempt >= max_attempts)
         break;
      Exec_RetryDelay(attempt, INP_ExecRetryBackoffMs);
     }
   return(last);
  }

inline bool Exec_Reconcile(ReconcileReport &out,
                           const ulong magic_base,
                           const bool filter_magic)
  {
   out = ReconcileReport();

   if(!Adapter_IsConnected())
     {
      out.open_positions = ArraySize(g_oms_positions);
      out.open_orders    = ArraySize(g_oms_orders);
      out.error_count    = 1;
      out.healed         = false;
      out.notes          = "DISCONNECTED_CACHE_PRESERVED";
      State_RecordReconcile(out);
      Kernel_Log("RECON_MISMATCH", out.notes);
      return(false);
     }

   BrokerPosition raw_pos[];
   const int np = Adapter_GetOpenPositions("", magic_base, filter_magic, raw_pos);
   PositionSnapshot broker_pos[];
   ArrayResize(broker_pos, np);
   for(int i = 0; i < np; ++i)
     {
      broker_pos[i].ticket     = raw_pos[i].ticket;
      broker_pos[i].symbol     = raw_pos[i].symbol;
      broker_pos[i].is_long    = raw_pos[i].is_long;
      broker_pos[i].volume     = raw_pos[i].volume;
      broker_pos[i].open_price = raw_pos[i].open_price;
      broker_pos[i].sl         = raw_pos[i].sl;
      broker_pos[i].tp         = raw_pos[i].tp;
      broker_pos[i].profit     = raw_pos[i].profit;
      broker_pos[i].swap       = raw_pos[i].swap;
      broker_pos[i].open_time  = raw_pos[i].open_time;
      broker_pos[i].magic      = raw_pos[i].magic;
      broker_pos[i].comment    = raw_pos[i].comment;
     }

   BrokerOrder raw_ord[];
   const int no = Adapter_GetOpenOrders("", magic_base, filter_magic, raw_ord);
   OrderSnapshot broker_ord[];
   ArrayResize(broker_ord, no);
   for(int i = 0; i < no; ++i)
     {
      broker_ord[i].ticket     = raw_ord[i].ticket;
      broker_ord[i].symbol     = raw_ord[i].symbol;
      broker_ord[i].type       = raw_ord[i].type;
      broker_ord[i].volume     = raw_ord[i].volume;
      broker_ord[i].price_open = raw_ord[i].price_open;
      broker_ord[i].sl         = raw_ord[i].sl;
      broker_ord[i].tp         = raw_ord[i].tp;
      broker_ord[i].setup_time = raw_ord[i].setup_time;
      broker_ord[i].expiration = raw_ord[i].expiration;
      broker_ord[i].magic      = raw_ord[i].magic;
      broker_ord[i].comment    = raw_ord[i].comment;
     }

   Exec_ReconcileDiff(g_oms_positions, broker_pos, out);
   Exec_ReconcileOrdersDiff(g_oms_orders, broker_ord, out);
   out.notes = StringFormat("pos=%d ord=%d adopted=%d purged=%d synced=%d",
                            out.open_positions, out.open_orders,
                            out.adopted, out.purged, out.sltp_synced);
   g_oms_dirty = false;

   State_RecordReconcile(out);
   if(out.mismatches > 0)
      Kernel_Log("RECON_MISMATCH", out.notes);

   return(out.healed);
  }

// Uses the active filter configured by Kernel_Init via Exec_SetMagicFilter.
inline bool Exec_Reconcile(ReconcileReport &out)
  {
   return(Exec_Reconcile(out, g_exec_magic_base, g_exec_filter_magic));
  }

#endif // EXECUTIONOMS_MQH
