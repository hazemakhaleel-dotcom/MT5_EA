//+------------------------------------------------------------------+
//| RiskManagement.mqh                                               |
//| Directional SL/TP validation, floor-to-step sizing, margin cap   |
//+------------------------------------------------------------------+
#ifndef RISKMANAGEMENT_MQH
#define RISKMANAGEMENT_MQH

#include "Risk.types.mqh"
#include "Risk.inputs.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Adapter/AdapterMQL5.mqh"
#include "../Kernel/Logger.mqh"

inline void Risk_Bootstrap(RiskContext &ctx)
  {
   ctx.risk_per_trade       = INP_RiskPerTradePct;
   ctx.min_rr               = INP_MinRiskReward;
   ctx.min_stop_pts         = INP_RiskMinStopPts;
   ctx.max_margin_usage_pct = INP_RiskMaxMarginPct;

   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   if(Adapter_AccountInfo(equity, balance, margin_free))
     {
      ctx.equity      = equity;
      ctx.margin_free = margin_free;
     }
  }

// Pure, unit-testable order validation and sizing using supplied SymbolMeta.
inline SizingDecision Risk_BuildOrderWithMeta(const RiskContext &rc,
                                              const OrderCandidate &c,
                                              const SymbolMeta &meta)
  {
   SizingDecision decision;
   decision.ret = RetMake(RC_SKIPPED, 0, "INIT");

   if(c.symbol == "" || (c.side != ES_Long && c.side != ES_Short))
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "INVALID_SYMBOL_OR_SIDE");
      return(decision);
     }

   // Validate pending order direction matches declared side.
   if((c.order_type == ORDER_TYPE_BUY_LIMIT || c.order_type == ORDER_TYPE_BUY_STOP) && c.side != ES_Long)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "ORDER_TYPE_SIDE_MISMATCH");
      return(decision);
     }
   if((c.order_type == ORDER_TYPE_SELL_LIMIT || c.order_type == ORDER_TYPE_SELL_STOP) && c.side != ES_Short)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "ORDER_TYPE_SIDE_MISMATCH");
      return(decision);
     }

   if(rc.equity <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "NO_EQUITY");
      return(decision);
     }

   if(rc.risk_per_trade <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "INVALID_RISK_PCT");
      return(decision);
     }

   if(!meta.trading_allowed)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "TRADING_DISABLED");
      return(decision);
     }

   if(meta.point <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "INVALID_POINT");
      return(decision);
     }

   const double tick_size = (meta.tick_size > 0.0 ? meta.tick_size : meta.point);
   const double entry = TSB::NormalizePrice(c.entry_price, tick_size, meta.digits);
   const double sl    = TSB::NormalizePrice(c.sl_price, tick_size, meta.digits);
   const double tp    = (c.tp_price > 0.0 ? TSB::NormalizePrice(c.tp_price, tick_size, meta.digits) : 0.0);

   decision.sl_price = sl;
   decision.tp_price = tp;

   if(entry <= 0.0 || sl <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "STOP_INVALID");
      return(decision);
     }

   // Enforce directional SL/TP geometry so inverted brackets are always rejected.
   if(c.side == ES_Long)
     {
      if(sl >= entry)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "SL_WRONG_SIDE");
         return(decision);
        }
      if(tp > 0.0 && tp <= entry)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "TP_WRONG_SIDE");
         return(decision);
        }
     }
   else
     {
      if(sl <= entry)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "SL_WRONG_SIDE");
         return(decision);
        }
      if(tp > 0.0 && tp >= entry)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "TP_WRONG_SIDE");
         return(decision);
        }
     }

   const double stop_distance = MathAbs(entry - sl);
   if(stop_distance <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "STOP_INVALID");
      return(decision);
     }

   // Compare minimum stop distance in meta.point units (never tick_size).
   const double min_stop_dist = rc.min_stop_pts * meta.point;
   if(rc.min_stop_pts > 0.0 && (stop_distance + 1e-12) < min_stop_dist)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "STOP_TOO_TIGHT");
      return(decision);
     }

   if(rc.min_rr > 0.0)
     {
      if(tp <= 0.0)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "NO_TP");
         return(decision);
        }
      const double rr = MathAbs(tp - entry) / stop_distance;
      decision.risk_r = rr;
      if((rr + 1e-12) < rc.min_rr)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "RR_TOO_LOW");
         return(decision);
        }
     }
   else if(tp > 0.0)
     {
      decision.risk_r = MathAbs(tp - entry) / stop_distance;
     }

   const double tick_val        = (meta.tick_value_loss > 0.0 ? meta.tick_value_loss : meta.tick_value);
   const double capital_at_risk = rc.equity * (rc.risk_per_trade * 0.01);
   const double ticks_to_stop   = stop_distance / tick_size;
   const double risk_per_lot    = ticks_to_stop * tick_val;

   if(risk_per_lot <= 0.0 || capital_at_risk <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "RISK_ZERO");
      return(decision);
     }

   const double raw_lots = capital_at_risk / risk_per_lot;
   const double step     = (meta.lot_step > 0.0 ? meta.lot_step : 0.01);
   const double min_lot  = (meta.min_lot > 0.0 ? meta.min_lot : step);
   const double max_lot  = (meta.max_lot > 0.0 ? meta.max_lot : raw_lots);

   // Floor to lot_step so actual dollar risk never exceeds the configured risk %.
   double floored = TSB::FloorToStep(raw_lots, step);
   if(floored > max_lot)
      floored = TSB::FloorToStep(max_lot, step);

   if((floored + 1e-12) < min_lot)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "SIZE_BELOW_MIN");
      return(decision);
     }

   decision.lots = NormalizeDouble(floored, TSB::StepDigits(step));
   decision.ret  = RetOk("OK");
   return(decision);
  }

inline SizingDecision Risk_BuildOrder(const RiskContext &rc, const OrderCandidate &c)
  {
   SymbolMeta meta;
   if(!Adapter_SymbolMeta(c.symbol, meta))
     {
      SizingDecision fail;
      fail.ret = RetMake(RC_RETRYABLE, Adapter_LastError(), "SYMBOL_META_FAIL");
      return(fail);
     }

   SizingDecision decision = Risk_BuildOrderWithMeta(rc, c, meta);
   if(decision.ret.code != RC_OK)
      return(decision);

   if(rc.margin_free > 0.0 && rc.max_margin_usage_pct > 0.0)
     {
      const double tick_size  = (meta.tick_size > 0.0 ? meta.tick_size : meta.point);
      const double norm_entry = TSB::NormalizePrice(c.entry_price, tick_size, meta.digits);
      const double max_margin = rc.margin_free * (rc.max_margin_usage_pct * 0.01);
      double margin_req = 0.0;
      if(!Adapter_CheckMargin(c.symbol, c.order_type, decision.lots, norm_entry, margin_req))
        {
         decision.lots = 0.0;
         decision.ret  = RetMake(RC_RETRYABLE, Adapter_LastError(), "MARGIN_CHECK_FAIL");
         return(decision);
        }
      if(margin_req > max_margin && margin_req > 0.0)
        {
         const double step    = (meta.lot_step > 0.0 ? meta.lot_step : 0.01);
         const double min_lot = (meta.min_lot > 0.0 ? meta.min_lot : step);
         const double scaled  = decision.lots * (max_margin / margin_req);
         const double floored = TSB::FloorToStep(scaled, step);
         if((floored + 1e-12) < min_lot)
           {
            decision.lots = 0.0;
            decision.ret  = RetMake(RC_SKIPPED, 0, "INSUFFICIENT_MARGIN");
            return(decision);
           }
         decision.lots = NormalizeDouble(floored, TSB::StepDigits(step));
        }
     }

   return(decision);
  }

inline int Risk_BuildIntents(const RiskContext &rc,
                             const EntrySignal &signals[],
                             const ulong magic_base,
                             OrderIntent &out_intents[])
  {
   ArrayResize(out_intents, 0);
   const int n = ArraySize(signals);
   int count = 0;

   for(int i = 0; i < n; ++i)
     {
      if(signals[i].side != ES_Long && signals[i].side != ES_Short)
         continue;

      OrderCandidate cand;
      cand.symbol         = signals[i].symbol;
      cand.side           = signals[i].side;
      cand.order_type     = signals[i].order_type;
      cand.entry_price    = signals[i].entry_price_hint;
      cand.sl_price       = signals[i].sl_price_hint;
      cand.tp_price       = signals[i].tp_price_hint;
      cand.strength_0_100 = signals[i].strength_0_100;
      cand.ttl_sec        = signals[i].ttl_sec;
      cand.strategy_tag   = signals[i].strategy_tag;

      const SizingDecision sz = Risk_BuildOrder(rc, cand);
      if(sz.ret.code != RC_OK)
        {
         Kernel_Log("RISK_REJECT", StringFormat("sym=%s tag=%s reason=%s",
                    cand.symbol, cand.strategy_tag, sz.ret.msg));
         continue;
        }

      ArrayResize(out_intents, count + 1);
      out_intents[count].cand    = cand;
      out_intents[count].sizing  = sz;
      out_intents[count].magic   = TSB::MagicFor(cand.strategy_tag, magic_base);
      out_intents[count].comment = StringSubstr("SHA|" + cand.strategy_tag, 0, 31);
      count++;
     }

   return(count);
  }

#endif // RISKMANAGEMENT_MQH
