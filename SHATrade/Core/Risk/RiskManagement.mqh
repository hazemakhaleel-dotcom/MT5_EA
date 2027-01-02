//+------------------------------------------------------------------+
//| RiskManagement.mqh                                               |
//| Directional SL/TP validation, floor-to-step sizing, margin cap   |
//+------------------------------------------------------------------+
#ifndef RISKMANAGEMENT_MQH
#define RISKMANAGEMENT_MQH

#include "Risk.types.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Shared/TSB.logger.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"

inline void Risk_ResolveLotConstraints(const SymbolMeta &meta,
                                       const RiskContext &rc,
                                       double &step,
                                       double &min_lot)
  {
   step    = (meta.lot_step > 0.0 ? meta.lot_step : 0.01);
   min_lot = (meta.min_lot > 0.0 ? meta.min_lot : step);
   if(rc.require_integer_volume)
     {
      step    = MathMax(step, 1.0);
      min_lot = MathMax(min_lot, 1.0);
     }
  }

inline void Risk_Bootstrap(RiskContext &ctx,
                           const double risk_pct,
                           const double min_rr,
                           const double min_stop_pts,
                           const double max_margin_pct,
                           const DistanceUnitMode distance_unit = DU_Auto,
                           const double max_volume_cap = 0.0,
                           const bool require_integer_volume = false,
                           const double round_turn_cost_per_lot = 0.0,
                           const double equity_override = -1.0,
                           const double margin_free_override = -1.0)
  {
   ctx.risk_per_trade          = risk_pct;
   ctx.min_rr                  = min_rr;
   ctx.min_stop_pts            = min_stop_pts;
   ctx.max_margin_usage_pct    = max_margin_pct;
   ctx.distance_unit           = distance_unit;
   ctx.max_volume_cap          = max_volume_cap;
   ctx.require_integer_volume  = require_integer_volume;
   ctx.round_turn_cost_per_lot = round_turn_cost_per_lot;

   if(equity_override >= 0.0 && margin_free_override >= 0.0)
     {
      ctx.equity      = equity_override;
      ctx.margin_free = margin_free_override;
      return;
     }

   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   if(Platform_GetAccountInfo(equity, balance, margin_free))
     {
      ctx.equity      = equity;
      ctx.margin_free = margin_free;
     }
  }

// Pure, unit-testable order validation and sizing using supplied SymbolMeta.
inline bool Risk_CalcStopRiskPerLot(const double stop_dist,
                                    const SymbolMeta &meta,
                                    const double rt_cost_per_lot,
                                    double &out_risk_per_lot,
                                    double &out_tick_val)
  {
   out_risk_per_lot = 0.0;
   out_tick_val     = 0.0;
   if(!TSB::IsFinite(stop_dist) || stop_dist <= 0.0 || !TSB::IsFinite(rt_cost_per_lot) || rt_cost_per_lot < 0.0)
      return(false);
   const double tick_size = (TSB::IsFinite(meta.tick_size) && meta.tick_size > 0.0 ? meta.tick_size : meta.point);
   const double tick_val  = (TSB::IsFinite(meta.tick_value_loss) && meta.tick_value_loss > 0.0 ? meta.tick_value_loss : meta.tick_value);
   if(!TSB::IsFinite(tick_size) || tick_size <= 0.0 || !TSB::IsFinite(tick_val) || tick_val <= 0.0)
      return(false);
   const double rpl = ((stop_dist / tick_size) * tick_val) + rt_cost_per_lot;
   if(!TSB::IsFinite(rpl) || rpl <= 0.0)
      return(false);
   out_risk_per_lot = rpl;
   out_tick_val     = tick_val;
   return(true);
  }

inline SizingDecision Risk_BuildOrderWithMeta(const RiskContext &rc,
                                              const EntrySignal &sig,
                                              const SymbolMeta &meta,
                                              const bool apply_soft_brake = true)
  {
   SizingDecision decision;
   decision.ret = RetMake(RC_SKIPPED, 0, "INIT");

   if(sig.symbol == "" || (sig.side != ES_Long && sig.side != ES_Short))
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "INVALID_SYMBOL_OR_SIDE");
      return(decision);
     }

   // Validate supported platform-neutral order kinds.
   switch(sig.order_kind)
     {
      case OK_Market:
      case OK_Limit:
      case OK_Stop:
         break;
      default:
         decision.ret = RetMake(RC_SKIPPED, 0, "UNSUPPORTED_ORDER_TYPE");
         return(decision);
     }

   if(!TSB::IsFinite(rc.equity) || rc.equity <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "NO_EQUITY");
      return(decision);
     }

   if(!TSB::IsFinite(rc.risk_per_trade) || rc.risk_per_trade <= 0.0 || rc.risk_per_trade > 100.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "INVALID_RISK_PCT");
      return(decision);
     }

   if(!meta.trading_allowed)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "TRADING_DISABLED");
      return(decision);
     }

   if(!TSB::IsFinite(meta.point) || meta.point <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "INVALID_POINT");
      return(decision);
     }

   if(!TSB::IsFinite(sig.entry_price) || !TSB::IsFinite(sig.sl_price) ||
      !TSB::IsFinite(sig.tp_price) || sig.tp_price < 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "STOP_INVALID");
      return(decision);
     }

   const double tick_size = (TSB::IsFinite(meta.tick_size) && meta.tick_size > 0.0 ? meta.tick_size : meta.point);
   const double entry = TSB::NormalizePrice(sig.entry_price, tick_size, meta.digits);
   const double sl    = TSB::NormalizePrice(sig.sl_price, tick_size, meta.digits);
   const double tp    = (sig.tp_price > 0.0 ? TSB::NormalizePrice(sig.tp_price, tick_size, meta.digits) : 0.0);

   decision.sl_price = sl;
   decision.tp_price = tp;

   if(entry <= 0.0 || sl <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "STOP_INVALID");
      return(decision);
     }

   // Enforce directional SL/TP geometry so inverted brackets are always rejected.
   if(sig.side == ES_Long)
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

   if(!TSB::IsFinite(rc.min_stop_pts) || rc.min_stop_pts < 0.0 ||
      !TSB::IsFinite(rc.min_rr) || rc.min_rr < 0.0 ||
      !TSB::IsFinite(rc.max_volume_cap) || rc.max_volume_cap < 0.0 ||
      !TSB::IsFinite(rc.max_single_trade_risk_pct) || rc.max_single_trade_risk_pct < 0.0 ||
      rc.max_single_trade_risk_pct > 100.0 ||
      !TSB::IsFinite(rc.quiet_bar_risk_floor_usd) || rc.quiet_bar_risk_floor_usd < 0.0 ||
      !TSB::IsFinite(rc.max_pos_margin_pct) || rc.max_pos_margin_pct < 0.0 ||
      rc.max_pos_margin_pct > 100.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "RISK_NON_FINITE");
      return(decision);
     }
   // Compare minimum stop distance in active user distance units (points vs ticks).
   const double dist_unit     = TSB::DistanceUnit(meta, rc.distance_unit);
   const double min_stop_dist = rc.min_stop_pts * dist_unit;
   if(rc.min_stop_pts > 0.0 && (stop_distance + 1e-12) < min_stop_dist)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "STOP_TOO_TIGHT");
      return(decision);
     }

   if(!TSB::IsFinite(rc.round_turn_cost_per_lot) || rc.round_turn_cost_per_lot < 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "RISK_NON_FINITE");
      return(decision);
     }
   const double rt_cost = rc.round_turn_cost_per_lot;
   double risk_per_lot = 0.0, tick_val = 0.0;
   if(!Risk_CalcStopRiskPerLot(stop_distance, meta, rt_cost, risk_per_lot, tick_val))
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "RISK_ZERO");
      return(decision);
     }
   const double ticks_to_stop = stop_distance / tick_size;

   if(tp > 0.0)
     {
      if(rt_cost > 0.0)
        {
         const double reward_per_lot = ((MathAbs(tp - entry) / tick_size) * tick_val) - rt_cost;
         decision.rr = (risk_per_lot > 0.0 ? (reward_per_lot / risk_per_lot) : 0.0);
        }
      else
        {
         decision.rr = MathAbs(tp - entry) / stop_distance;
        }
     }

   if(rc.min_rr > 0.0)
     {
      if(tp <= 0.0)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "NO_TP");
         return(decision);
        }
      if((decision.rr + 1e-12) < rc.min_rr)
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "RR_TOO_LOW");
         return(decision);
        }
     }

   const double capital_at_risk = rc.equity * (rc.risk_per_trade * 0.01);

   if(risk_per_lot <= 0.0 || capital_at_risk <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "RISK_ZERO");
      return(decision);
     }

   const double raw_lots = capital_at_risk / risk_per_lot;
   double step = 0.0, min_lot = 0.0;
   Risk_ResolveLotConstraints(meta, rc, step, min_lot);
   double max_lot = (meta.max_lot > 0.0 ? meta.max_lot : raw_lots);
   if(rc.max_volume_cap > 0.0 && rc.max_volume_cap < max_lot)
      max_lot = rc.max_volume_cap;

   decision.risk_per_lot = risk_per_lot;
   double sized_lots = 0.0;
   if(rc.sizing_mode == SM_ThreeZone)
     {
      const double cap_usd = (rc.max_single_trade_risk_pct > 0.0
                              ? rc.equity * (rc.max_single_trade_risk_pct * 0.01)
                              : 0.0);
      // Zone 1: single-contract stop risk exceeds hard single-trade cap -> skip.
      if(cap_usd > 0.0 && (min_lot * risk_per_lot) > (cap_usd + 1e-9))
        {
         decision.ret = RetMake(RC_SKIPPED, 0, "STOP_OVER_CAP");
         return(decision);
        }
      // Zone 2: between target risk and cap -> single minimum contract.
      if((min_lot * risk_per_lot) > capital_at_risk)
        {
         sized_lots = min_lot;
        }
      else
        {
         // Zone 3: quiet-bar floor + optional nearest-integer rounding.
         const double eff_rpl = (rc.quiet_bar_risk_floor_usd > risk_per_lot
                                 ? rc.quiet_bar_risk_floor_usd
                                 : risk_per_lot);
         const double ideal   = capital_at_risk / eff_rpl;
         if(rc.round_nearest_integer)
            sized_lots = MathMax(min_lot, MathFloor((ideal / step) + 0.5) * step);
         else
            sized_lots = MathMax(min_lot, TSB::FloorToStep(ideal, step));
        }
      if(sized_lots > max_lot)
         sized_lots = TSB::FloorToStep(max_lot, step);
      // Universal Soft Brake: halve size (never drop below min_lot).
      if(apply_soft_brake && rc.soft_brake_active && sized_lots > min_lot)
         sized_lots = MathMax(min_lot, TSB::FloorToStep(sized_lots * 0.5, step));
      // Multi-contract single-trade stop cap invariant.
      if(cap_usd > 0.0)
        {
         while(sized_lots > (min_lot + 1e-12) && (sized_lots * risk_per_lot) > (cap_usd + 1e-9))
            sized_lots -= step;
        }
     }
   else
     {
      // Default v4.5 SM_Floor: floor to step so actual dollar risk never exceeds risk %.
      sized_lots = TSB::FloorToStep(raw_lots, step);
      if(sized_lots > max_lot)
         sized_lots = TSB::FloorToStep(max_lot, step);
     }

   if(!TSB::IsFinite(sized_lots) || !TSB::IsFinite(risk_per_lot) || !TSB::IsFinite(ticks_to_stop))
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "RISK_NON_FINITE");
      return(decision);
     }

   if((sized_lots + 1e-12) < min_lot || sized_lots <= 0.0)
     {
      decision.ret = RetMake(RC_SKIPPED, 0, "SIZE_BELOW_MIN");
      return(decision);
     }
   decision.lots        = NormalizeDouble(sized_lots, TSB::StepDigits(step));
   decision.risk_amount = decision.lots * risk_per_lot;
   decision.ret         = RetOk("OK");
   return(decision);
  }

inline double Risk_CalcStopRiskAmount(const double volume,
                                      const double open_px,
                                      const double sl_px,
                                      const bool is_long,
                                      const SymbolMeta &meta,
                                      const double rt_cost_per_lot = 0.0)
  {
   if(!TSB::IsFinite(volume) || !TSB::IsFinite(open_px) || !TSB::IsFinite(sl_px) || !TSB::IsFinite(rt_cost_per_lot))
      return(-1.0);
   if(volume <= 0.0 || open_px <= 0.0 || sl_px <= 0.0)
      return(0.0);
   // SL at or past break-even carries zero initial downside stop risk.
   const bool loss_side = (is_long ? (sl_px < open_px) : (sl_px > open_px));
   if(!loss_side)
      return(0.0);
   const double stop_dist = MathAbs(open_px - sl_px);
   double risk_per_lot = 0.0, tick_val = 0.0;
   if(!Risk_CalcStopRiskPerLot(stop_dist, meta, MathMax(0.0, rt_cost_per_lot), risk_per_lot, tick_val))
      return(-1.0);
   const double risk_amt = volume * risk_per_lot;
   return(TSB::IsFinite(risk_amt) ? risk_amt : -1.0);
  }

inline double Risk_CalcPositionRiskAmount(const PositionInfo &pos,
                                          const SymbolMeta &meta,
                                          const double rt_cost_per_lot = 0.0)
  {
   const double eff_sl = (pos.sl > 0.0 ? pos.sl : (pos.bracket_deferred ? pos.desired_sl : 0.0));
   return(Risk_CalcStopRiskAmount(pos.volume, pos.open_price, eff_sl, pos.is_long, meta, rt_cost_per_lot));
  }

inline double Risk_CalcOrderRiskAmount(const OrderInfo &ord,
                                       const SymbolMeta &meta,
                                       const double rt_cost_per_lot = 0.0)
  {
   return(Risk_CalcStopRiskAmount(ord.volume, ord.price_open, ord.sl, (ord.side == ES_Long), meta, rt_cost_per_lot));
  }

inline bool Risk_CheckMarginVerified(const string symbol,
                                     const EntrySide side,
                                     const double lots,
                                     const double norm_entry,
                                     double &margin_out,
                                     SizingDecision &decision)
  {
   margin_out = 0.0;
   if(!Platform_CheckMargin(symbol, side, lots, norm_entry, margin_out))
     {
      decision.lots        = 0.0;
      decision.risk_amount = 0.0;
      decision.ret         = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "MARGIN_CHECK_FAIL");
      return(false);
     }
   if(!TSB::IsFinite(margin_out) || margin_out <= 0.0)
     {
      decision.lots        = 0.0;
      decision.risk_amount = 0.0;
      decision.ret         = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "MARGIN_INVALID");
      return(false);
     }
   return(true);
  }

inline SizingDecision Risk_BuildOrder(const RiskContext &rc,
                                      const EntrySignal &sig,
                                      double &margin_used_out,
                                      const double margin_budget_override = -1.0)
  {
   margin_used_out = 0.0;
   SymbolMeta meta;
   if(!Market_GetCachedMeta(sig.symbol, Platform_GetServerTime(), meta))
     {
      SizingDecision fail;
      fail.ret = RetMake(RC_RETRYABLE, Platform_GetLastErrorCode(), "SYMBOL_META_FAIL");
      return(fail);
     }

   const bool bad_override = (!TSB::IsFinite(margin_budget_override) ||
                              (margin_budget_override < 0.0 && MathAbs(margin_budget_override + 1.0) > 1e-9));
   if(!TSB::IsFinite(rc.max_margin_usage_pct) || rc.max_margin_usage_pct < 0.0 ||
      rc.max_margin_usage_pct > 100.0 || bad_override)
     {
      SizingDecision bad_m;
      bad_m.ret = RetMake(RC_SKIPPED, 0, "RISK_NON_FINITE");
      return(bad_m);
     }

   EntrySignal eval_sig = sig;
   if(sig.order_kind == OK_Market && (sig.side == ES_Long || sig.side == ES_Short) &&
      TSB::IsFinite(sig.entry_price) && sig.entry_price > 0.0 &&
      TSB::IsFinite(sig.sl_price) && sig.sl_price > 0.0)
     {
      TickInfo tick;
      if(Platform_GetTick(sig.symbol, tick) && tick.valid)
        {
         const double live_ref = (sig.side == ES_Long ? tick.ask : tick.bid);
         if(TSB::IsFinite(live_ref) && live_ref > 0.0)
           {
            const bool crossed_sl = (sig.side == ES_Long ? (sig.sl_price >= live_ref) : (sig.sl_price <= live_ref));
            if(crossed_sl)
              {
               SizingDecision xsl;
               xsl.ret = RetMake(RC_SKIPPED, 0, "SL_CROSSED_LIVE");
               return(xsl);
              }
            const double sig_stop = MathAbs(sig.entry_price - sig.sl_price);
            if(sig_stop > 0.0 && MathAbs(live_ref - sig.entry_price) > sig_stop)
              {
               SizingDecision stale;
               stale.ret = RetMake(RC_SKIPPED, 0, "ENTRY_PRICE_STALE");
               return(stale);
              }
            // Size off the worse of signal price and live quote so slippage cannot exceed configured risk %.
            const double live_stop = MathAbs(live_ref - sig.sl_price);
            if(live_stop > sig_stop)
               eval_sig.entry_price = live_ref;
           }
        }
     }

   SizingDecision decision = Risk_BuildOrderWithMeta(rc, eval_sig, meta, false);
   if(decision.ret.code != RC_OK)
      return(decision);
   const double tick_size  = (TSB::IsFinite(meta.tick_size) && meta.tick_size > 0.0 ? meta.tick_size : meta.point);
   const double norm_entry = TSB::NormalizePrice(eval_sig.entry_price, tick_size, meta.digits);
   double step = 0.0, min_lot = 0.0;
   Risk_ResolveLotConstraints(meta, rc, step, min_lot);

   if(rc.sizing_mode == SM_ThreeZone)
     {
      double unit_mg = 0.0;
      if(!Risk_CheckMarginVerified(sig.symbol, sig.side, min_lot, norm_entry, unit_mg, decision))
         return(decision);
      decision.unit_margin_usd = (min_lot > 0.0 ? (unit_mg / min_lot) : unit_mg);
      double q = decision.lots;
      if(rc.max_pos_margin_pct > 0.0 && decision.unit_margin_usd > 0.0)
        {
         const double pos_mg_cap = rc.equity * (rc.max_pos_margin_pct * 0.01);
         const double max_by_pm  = MathMax(min_lot, TSB::FloorToStep(pos_mg_cap / decision.unit_margin_usd, step));
         if(q > max_by_pm)
            q = max_by_pm;
        }
      if(rc.soft_brake_active && q > min_lot)
         q = MathMax(min_lot, TSB::FloorToStep(q * 0.5, step));
      if(rc.max_single_trade_risk_pct > 0.0)
        {
         const double cap_usd = rc.equity * (rc.max_single_trade_risk_pct * 0.01);
         while(q > (min_lot + 1e-12) && (q * decision.risk_per_lot) > (cap_usd + 1e-9))
            q -= step;
        }
      decision.lots        = NormalizeDouble(q, TSB::StepDigits(step));
      decision.risk_amount = decision.lots * decision.risk_per_lot;
     }

   if(rc.max_margin_usage_pct > 0.0)
     {
      if(!TSB::IsFinite(rc.margin_free) || rc.margin_free <= 0.0)
        {
         decision.lots        = 0.0;
         decision.risk_amount = 0.0;
         decision.ret         = RetMake(RC_SKIPPED, 0, "INSUFFICIENT_MARGIN");
         return(decision);
        }

      const double pct_cap    = rc.margin_free * (rc.max_margin_usage_pct * 0.01);
      const double max_margin = (margin_budget_override >= 0.0
                                 ? MathMin(margin_budget_override, pct_cap)
                                 : pct_cap);
      if(!TSB::IsFinite(max_margin) || max_margin <= 0.0)
        {
         decision.lots        = 0.0;
         decision.risk_amount = 0.0;
         decision.ret         = RetMake(RC_SKIPPED, 0, "INSUFFICIENT_MARGIN");
         return(decision);
        }
      // Margin reflects projected filled exposure by side (EntrySide), independent of pending kind.
      double margin_req = 0.0;
      if(!Risk_CheckMarginVerified(sig.symbol, sig.side, decision.lots, norm_entry, margin_req, decision))
         return(decision);
      if(decision.lots > 0.0 && decision.unit_margin_usd <= 0.0)
         decision.unit_margin_usd = margin_req / decision.lots;
      if(margin_req > max_margin)
        {
         const double orig_lots = decision.lots;
         const double scaled    = orig_lots * (max_margin / margin_req);
         const double floored   = TSB::FloorToStep(scaled, step);
         if((floored + 1e-12) < min_lot)
           {
            decision.lots        = 0.0;
            decision.risk_amount = 0.0;
            decision.ret         = RetMake(RC_SKIPPED, 0, "INSUFFICIENT_MARGIN");
            return(decision);
           }
         decision.lots = NormalizeDouble(floored, TSB::StepDigits(step));
         // P1-11: Re-verify actual broker margin at final scaled volume.
         double recheck_margin = 0.0;
         if(!Risk_CheckMarginVerified(sig.symbol, sig.side, decision.lots, norm_entry, recheck_margin, decision))
            return(decision);
         if(recheck_margin > (max_margin + 1e-6))
           {
            decision.lots        = 0.0;
            decision.risk_amount = 0.0;
            decision.ret         = RetMake(RC_SKIPPED, 0, "INSUFFICIENT_MARGIN");
            return(decision);
           }
         decision.risk_amount = (orig_lots > 0.0 ? decision.risk_amount * (decision.lots / orig_lots) : 0.0);
         margin_used_out      = recheck_margin;
        }
      else
        {
         margin_used_out = margin_req;
        }
     }
   else if(rc.compute_unit_margin && decision.unit_margin_usd <= 0.0)
     {
      double unit_mg = 0.0;
      if(!Risk_CheckMarginVerified(sig.symbol, sig.side, min_lot, norm_entry, unit_mg, decision))
         return(decision);
      decision.unit_margin_usd = (min_lot > 0.0 ? (unit_mg / min_lot) : unit_mg);
     }

   return(decision);
  }

inline SizingDecision Risk_BuildOrder(const RiskContext &rc, const EntrySignal &sig)
  {
   double margin_used = 0.0;
   return(Risk_BuildOrder(rc, sig, margin_used));
  }

inline int Risk_BuildIntents(const RiskContext &rc,
                             const EntrySignal &signals[],
                             const ulong magic_base,
                             OrderIntent &out_intents[],
                             EntrySignal &retry_signals[])
  {
   ArrayResize(out_intents, 0);
   ArrayResize(retry_signals, 0);
   const int n = ArraySize(signals);
   if(n <= 0)
      return(0);

   // Rank by strength_0_100 (desc), preserving input order on ties, so top signals get margin first.
   int order[];
   ArrayResize(order, n);
   for(int i = 0; i < n; ++i)
      order[i] = i;
   for(int i = 0; i < n - 1; ++i)
     {
      int best = i;
      for(int j = i + 1; j < n; ++j)
        {
         if(signals[order[j]].strength_0_100 > signals[order[best]].strength_0_100 ||
            (signals[order[j]].strength_0_100 == signals[order[best]].strength_0_100 && order[j] < order[best]))
            best = j;
        }
      if(best != i)
        {
         const int tmp = order[i];
         order[i] = order[best];
         order[best] = tmp;
        }
     }

   if(!TSB::IsFinite(rc.max_margin_usage_pct) || rc.max_margin_usage_pct < 0.0 || rc.max_margin_usage_pct > 100.0)
      return(0);
   ArrayResize(out_intents, n);
   int count     = 0;
   int retry_cnt = 0;
   RiskContext live_rc = rc;
   double remaining_budget = (rc.max_margin_usage_pct > 0.0
                              ? MathMax(0.0, rc.margin_free * (rc.max_margin_usage_pct * 0.01))
                              : -1.0);

   for(int k = 0; k < n; ++k)
     {
      const int idx = order[k];
      if(signals[idx].side != ES_Long && signals[idx].side != ES_Short)
         continue;

      double margin_used = 0.0;
      SizingDecision sz = Risk_BuildOrder(live_rc, signals[idx], margin_used, remaining_budget);
      if(sz.ret.code != RC_OK)
        {
         if(sz.ret.code == RC_RETRYABLE)
           {
            ArrayResize(retry_signals, retry_cnt + 1);
            retry_signals[retry_cnt] = signals[idx];
            retry_cnt++;
           }
         Kernel_Log("RISK_REJECT", StringFormat("sym=%s tag=%s reason=%s",
                    signals[idx].symbol, signals[idx].strategy_tag, sz.ret.msg));
         continue;
        }

      if(live_rc.max_margin_usage_pct > 0.0 && margin_used > 0.0)
        {
         live_rc.margin_free = MathMax(0.0, live_rc.margin_free - margin_used);
         remaining_budget    = MathMax(0.0, remaining_budget - margin_used);
        }

      out_intents[count].Reset();
      out_intents[count].sig     = signals[idx];
      out_intents[count].sizing  = sz;
      out_intents[count].magic   = TSB::MagicFor(signals[idx].strategy_tag, magic_base);
      out_intents[count].comment = "SHA|" + signals[idx].strategy_tag;
      count++;
     }

   ArrayResize(out_intents, count);
   return(count);
  }

inline int Risk_BuildIntents(const RiskContext &rc,
                             const EntrySignal &signals[],
                             const ulong magic_base,
                             OrderIntent &out_intents[])
  {
   EntrySignal retry_signals[];
   return(Risk_BuildIntents(rc, signals, magic_base, out_intents, retry_signals));
  }

#endif // RISKMANAGEMENT_MQH
