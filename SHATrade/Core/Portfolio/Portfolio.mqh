//+------------------------------------------------------------------+
//| Portfolio.mqh                                                    |
//| Exposure constraints, concurrency caps, hedging & tie-breaker    |
//+------------------------------------------------------------------+
#ifndef PORTFOLIO_MQH
#define PORTFOLIO_MQH

#include "../Risk/Risk.types.mqh"
#include "../Shared/TSB.types.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.logger.mqh"

struct PortfolioState
  {
   int      open_positions;
   int      max_concurrent;
   int      max_per_symbol;
   bool     allow_hedging_symbol;
   double   account_equity;
   double   open_risk_amount;
   double   max_total_open_risk_pct;
   bool     enforce_single_strategy_netting;
   SectorId sector;
   int      usd_fx_dir;
   bool     clamp_to_fit;
   double   max_total_margin_pct;
   double   max_single_trade_risk_pct;
   double   max_usd_fx_risk_pct;
   double   max_ag_risk_pct;
   int      max_ag_open_count;
   double   coord_margin_usd;
   double   coord_open_risk_usd;
   double   coord_usd_fx_long_risk_usd;
   double   coord_usd_fx_short_risk_usd;
   double   coord_ag_open_risk_usd;
   int      coord_ag_open_count;
   double   lot_step;
   double   min_lot;

   PortfolioState()
     {
      Reset();
     }

   void Reset()
     {
      open_positions                  = 0;
      max_concurrent                  = 1;
      max_per_symbol                  = 1;
      allow_hedging_symbol            = false;
      account_equity                  = 0.0;
      open_risk_amount                = 0.0;
      max_total_open_risk_pct         = 0.0;
      enforce_single_strategy_netting = false;
      sector                          = SEC_Other;
      usd_fx_dir                      = 0;
      clamp_to_fit                    = false;
      max_total_margin_pct            = 0.0;
      max_single_trade_risk_pct       = 0.0;
      max_usd_fx_risk_pct             = 0.0;
      max_ag_risk_pct                 = 0.0;
      max_ag_open_count               = 0;
      coord_margin_usd                = 0.0;
      coord_open_risk_usd             = 0.0;
      coord_usd_fx_long_risk_usd      = 0.0;
      coord_usd_fx_short_risk_usd     = 0.0;
      coord_ag_open_risk_usd          = 0.0;
      coord_ag_open_count             = 0;
      lot_step                        = 1.0;
      min_lot                         = 1.0;
     }
  };

inline int Portfolio_CountSymbolExposure(const string symbol,
                                         const PositionInfo &existing[],
                                         const OrderInfo &pending[],
                                         const OrderIntent &approved[],
                                         const int approved_count)
  {
   int count = 0;
   const int ne = ArraySize(existing);
   for(int i = 0; i < ne; ++i)
     {
      if(existing[i].symbol == symbol)
         count++;
     }
   const int np = ArraySize(pending);
   for(int i = 0; i < np; ++i)
     {
      if(pending[i].symbol == symbol)
         count++;
     }
   for(int i = 0; i < approved_count; ++i)
     {
      if(approved[i].sig.symbol == symbol)
         count++;
     }
   return(count);
  }

inline bool Portfolio_HasOppositeExposure(const string symbol,
                                          const EntrySide side,
                                          const PositionInfo &existing[],
                                          const OrderInfo &pending[],
                                          const OrderIntent &approved[],
                                          const int approved_count)
  {
   const bool want_long = (side == ES_Long);
   const int ne = ArraySize(existing);
   for(int i = 0; i < ne; ++i)
     {
      if(existing[i].symbol == symbol && existing[i].is_long != want_long)
         return(true);
     }
   const int np = ArraySize(pending);
   for(int i = 0; i < np; ++i)
     {
      if(pending[i].symbol == symbol && (pending[i].side == ES_Long) != want_long)
         return(true);
     }
   for(int i = 0; i < approved_count; ++i)
     {
      if(approved[i].sig.symbol == symbol && approved[i].sig.side != side)
         return(true);
     }
   return(false);
  }

inline bool Portfolio_HasDifferentMagicOnSymbol(const string symbol,
                                                const ulong magic,
                                                const PositionInfo &existing[],
                                                const OrderInfo &pending[],
                                                const OrderIntent &approved[],
                                                const int approved_count)
  {
   const int ne = ArraySize(existing);
   for(int i = 0; i < ne; ++i)
     {
      if(existing[i].symbol == symbol && existing[i].magic != magic)
         return(true);
     }
   const int np = ArraySize(pending);
   for(int i = 0; i < np; ++i)
     {
      if(pending[i].symbol == symbol && pending[i].magic != magic)
         return(true);
     }
   for(int i = 0; i < approved_count; ++i)
     {
      if(approved[i].sig.symbol == symbol && approved[i].magic != magic)
         return(true);
     }
   return(false);
  }

// Ranks valid intents by strength (desc), then rr (desc), enforcing caps, open risk, and hedging/netting policy.
inline int Portfolio_SelectIntents(const OrderIntent &intents[],
                                   const PortfolioState &ps,
                                   const PositionInfo &existing[],
                                   const OrderInfo &pending[],
                                   OrderIntent &approved[])
  {
   ArrayResize(approved, 0);
   const int n = ArraySize(intents);
   if(n <= 0)
      return(0);

   int order[];
   ArrayResize(order, n);
   for(int i = 0; i < n; ++i)
      order[i] = i;

   // Simple stable selection sort (tiny intent lists) without copying OrderIntent structs.
   for(int i = 0; i < n - 1; ++i)
     {
      int best = i;
      for(int j = i + 1; j < n; ++j)
        {
         const int    sj = (int)TSB::Clamp((double)intents[order[j]].sig.strength_0_100, 0.0, 100.0);
         const int    sb = (int)TSB::Clamp((double)intents[order[best]].sig.strength_0_100, 0.0, 100.0);
         const double rj = (TSB::IsFinite(intents[order[j]].sizing.rr) ? intents[order[j]].sizing.rr : 0.0);
         const double rb = (TSB::IsFinite(intents[order[best]].sizing.rr) ? intents[order[best]].sizing.rr : 0.0);
         bool better = false;
         if(sj > sb)
            better = true;
         else if(sj == sb && rj > rb + 1e-12)
            better = true;
         else if(sj == sb && MathAbs(rj - rb) <= 1e-12 && order[j] < order[best])
            better = true;

         if(better)
            best = j;
        }
      if(best != i)
        {
         const int tmp = order[i];
         order[i] = order[best];
         order[best] = tmp;
        }
     }

   const int    total_existing = ArraySize(existing) + ArraySize(pending);
   const int    base_open      = MathMax(ps.open_positions, total_existing);
   if(!TSB::IsFinite(ps.max_total_open_risk_pct) || ps.max_total_open_risk_pct < 0.0 ||
      !TSB::IsFinite(ps.max_total_margin_pct) || ps.max_total_margin_pct < 0.0 ||
      !TSB::IsFinite(ps.max_single_trade_risk_pct) || ps.max_single_trade_risk_pct < 0.0 ||
      !TSB::IsFinite(ps.max_usd_fx_risk_pct) || ps.max_usd_fx_risk_pct < 0.0 ||
      !TSB::IsFinite(ps.max_ag_risk_pct) || ps.max_ag_risk_pct < 0.0)
     {
      Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=0 pruned=%d reason=RISK_CAP_NON_FINITE", n, n));
      return(0);
     }
   const bool risk_cap_on   = (ps.max_total_open_risk_pct > 0.0);
   const bool any_eq_cap_on = (risk_cap_on ||
                               ps.max_total_margin_pct > 0.0 ||
                               ps.max_single_trade_risk_pct > 0.0 ||
                               ps.max_usd_fx_risk_pct > 0.0 ||
                               ps.max_ag_risk_pct > 0.0);
   if(any_eq_cap_on && (!TSB::IsFinite(ps.account_equity) || ps.account_equity <= 0.0))
     {
      Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=0 pruned=%d reason=NO_EQUITY_FOR_RISK_CAP", n, n));
      return(0);
     }
   if(risk_cap_on)
     {
      if(!TSB::IsFinite(ps.open_risk_amount) || ps.open_risk_amount < 0.0)
        {
         Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=0 pruned=%d reason=NO_EQUITY_FOR_RISK_CAP", n, n));
         return(0);
        }
      const int ne = ArraySize(existing);
      for(int i = 0; i < ne; ++i)
        {
         const double eff_sl = (existing[i].sl > 0.0
                                ? existing[i].sl
                                : (existing[i].bracket_deferred ? existing[i].desired_sl : 0.0));
         if(!TSB::IsFinite(eff_sl) || eff_sl <= 0.0)
           {
            Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=0 pruned=%d reason=UNBOUNDED_OPEN_RISK", n, n));
            return(0);
           }
        }
      const int np = ArraySize(pending);
      for(int i = 0; i < np; ++i)
        {
         if(!TSB::IsFinite(pending[i].sl) || pending[i].sl <= 0.0)
           {
            Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=0 pruned=%d reason=UNBOUNDED_OPEN_RISK", n, n));
            return(0);
           }
        }
     }
   const double max_risk_usd   = (risk_cap_on ? (ps.account_equity * (ps.max_total_open_risk_pct * 0.01)) : 0.0);
   const double max_margin_usd = (ps.max_total_margin_pct > 0.0 ? (ps.account_equity * (ps.max_total_margin_pct * 0.01)) : 0.0);
   const double max_single_usd = (ps.max_single_trade_risk_pct > 0.0 ? (ps.account_equity * (ps.max_single_trade_risk_pct * 0.01)) : 0.0);
   const double max_fx_usd     = (ps.max_usd_fx_risk_pct > 0.0 ? (ps.account_equity * (ps.max_usd_fx_risk_pct * 0.01)) : 0.0);
   const double max_ag_usd     = (ps.max_ag_risk_pct > 0.0 ? (ps.account_equity * (ps.max_ag_risk_pct * 0.01)) : 0.0);
   double running_risk         = MathMax(0.0, ps.open_risk_amount) + MathMax(0.0, ps.coord_open_risk_usd);
   double running_margin       = MathMax(0.0, ps.coord_margin_usd);
   double running_fx_long      = MathMax(0.0, ps.coord_usd_fx_long_risk_usd);
   double running_fx_short     = MathMax(0.0, ps.coord_usd_fx_short_risk_usd);
   double running_ag_risk      = MathMax(0.0, ps.coord_ag_open_risk_usd);
   int    running_ag_cnt       = MathMax(0, ps.coord_ag_open_count);

   ArrayResize(approved, n);
   int approved_count = 0;
   int pruned_count   = 0;

   for(int k = 0; k < n; ++k)
     {
      const int idx = order[k];
      if((ps.max_concurrent > 0 && (base_open + approved_count) >= ps.max_concurrent) ||
         intents[idx].sizing.ret.code != RC_OK ||
         !TSB::IsFinite(intents[idx].sizing.lots) || intents[idx].sizing.lots <= 0.0 ||
         !TSB::IsFinite(intents[idx].sizing.risk_amount) || intents[idx].sizing.risk_amount < 0.0 ||
         (intents[idx].sig.side != ES_Long && intents[idx].sig.side != ES_Short))
        {
         pruned_count++;
         continue;
        }

      if(ps.enforce_single_strategy_netting && !ps.allow_hedging_symbol &&
         Portfolio_HasDifferentMagicOnSymbol(intents[idx].sig.symbol,
                                             intents[idx].magic,
                                             existing,
                                             pending,
                                             approved,
                                             approved_count))
        {
         pruned_count++;
         continue;
        }

      if(!ps.allow_hedging_symbol &&
         Portfolio_HasOppositeExposure(intents[idx].sig.symbol,
                                       intents[idx].sig.side,
                                       existing,
                                       pending,
                                       approved,
                                       approved_count))
        {
         pruned_count++;
         continue;
        }

      if(ps.max_per_symbol > 0)
        {
         const int sym_open = Portfolio_CountSymbolExposure(intents[idx].sig.symbol,
                                                            existing,
                                                            pending,
                                                            approved,
                                                            approved_count);
         if(sym_open >= ps.max_per_symbol)
           {
            pruned_count++;
            continue;
           }
        }

      if(ps.sector == SEC_Grains && ps.max_ag_open_count > 0 && running_ag_cnt >= ps.max_ag_open_count)
        {
         pruned_count++;
         continue;
        }

      OrderIntent cand = intents[idx];
      if(risk_cap_on)
        {
         const double isl = cand.sizing.sl_price;
         const double iep = cand.sig.entry_price;
         const bool wrong_side_sl = (TSB::IsFinite(iep) && iep > 0.0 &&
                                     ((cand.sig.side == ES_Long && isl >= iep) ||
                                      (cand.sig.side == ES_Short && isl <= iep)));
         if(!TSB::IsFinite(isl) || isl <= 0.0 || !TSB::IsFinite(iep) || wrong_side_sl || cand.sizing.risk_amount <= 0.0)
           {
            Kernel_Log("PORTFOLIO_SKIP", StringFormat("sym=%s reason=UNPROTECTED_INTENT_SL", cand.sig.symbol));
            pruned_count++;
            continue;
           }
        }

      const double rpl     = (cand.sizing.risk_per_lot > 0.0
                              ? cand.sizing.risk_per_lot
                              : (cand.sizing.lots > 0.0 ? cand.sizing.risk_amount / cand.sizing.lots : 0.0));
      const double umg     = MathMax(0.0, cand.sizing.unit_margin_usd);
      const int    fx_sign = (ps.usd_fx_dir != 0
                              ? (cand.sig.side == ES_Long ? ps.usd_fx_dir : -ps.usd_fx_dir)
                              : 0);
      if(ps.clamp_to_fit)
        {
         const double step  = (ps.lot_step > 0.0 ? ps.lot_step : 1.0);
         const double min_l = (ps.min_lot > 0.0 ? ps.min_lot : step);
         double q = cand.sizing.lots;
         while(q + 1e-12 >= min_l)
           {
            const double q_rk = q * rpl;
            const double q_mg = q * umg;
            bool ok_fit = true;
            if(max_single_usd > 0.0 && q_rk > max_single_usd + 1e-9) ok_fit = false;
            if(ok_fit && max_margin_usd > 0.0 && umg > 0.0 && (running_margin + q_mg) > max_margin_usd + 1e-9) ok_fit = false;
            if(ok_fit && risk_cap_on && (running_risk + q_rk) > max_risk_usd + 1e-6) ok_fit = false;
            if(ok_fit && fx_sign > 0 && max_fx_usd > 0.0 && (running_fx_long + q_rk) > max_fx_usd + 1e-9) ok_fit = false;
            if(ok_fit && fx_sign < 0 && max_fx_usd > 0.0 && (running_fx_short + q_rk) > max_fx_usd + 1e-9) ok_fit = false;
            if(ok_fit && ps.sector == SEC_Grains && max_ag_usd > 0.0 && (running_ag_risk + q_rk) > max_ag_usd + 1e-9) ok_fit = false;
            if(ok_fit)
               break;
            q -= step;
           }
         if(q + 1e-12 < min_l)
           {
            pruned_count++;
            continue;
           }
         cand.sizing.lots        = NormalizeDouble(q, TSB::StepDigits(step));
         cand.sizing.risk_amount = cand.sizing.lots * rpl;
        }
      else
        {
         const double q_rk = cand.sizing.risk_amount;
         const double q_mg = cand.sizing.lots * umg;
         bool ok_fit = true;
         if(max_single_usd > 0.0 && q_rk > max_single_usd + 1e-9) ok_fit = false;
         if(ok_fit && max_margin_usd > 0.0 && umg > 0.0 && (running_margin + q_mg) > max_margin_usd + 1e-9) ok_fit = false;
         if(ok_fit && risk_cap_on && (running_risk + q_rk) > max_risk_usd + 1e-6) ok_fit = false;
         if(ok_fit && fx_sign > 0 && max_fx_usd > 0.0 && (running_fx_long + q_rk) > max_fx_usd + 1e-9) ok_fit = false;
         if(ok_fit && fx_sign < 0 && max_fx_usd > 0.0 && (running_fx_short + q_rk) > max_fx_usd + 1e-9) ok_fit = false;
         if(ok_fit && ps.sector == SEC_Grains && max_ag_usd > 0.0 && (running_ag_risk + q_rk) > max_ag_usd + 1e-9) ok_fit = false;
         if(!ok_fit)
           {
            pruned_count++;
            continue;
           }
        }

      const double acc_risk = MathMax(0.0, cand.sizing.risk_amount);
      running_risk   += acc_risk;
      running_margin += cand.sizing.lots * umg;
      if(fx_sign > 0)
         running_fx_long += acc_risk;
      else if(fx_sign < 0)
         running_fx_short += acc_risk;
      if(ps.sector == SEC_Grains)
        {
         running_ag_risk += acc_risk;
         running_ag_cnt++;
        }
      approved[approved_count] = cand;
      approved_count++;
     }

   ArrayResize(approved, approved_count);
   Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=%d pruned=%d open_risk=%.2f",
              n, approved_count, pruned_count, running_risk));
   return(approved_count);
  }

#endif // PORTFOLIO_MQH
