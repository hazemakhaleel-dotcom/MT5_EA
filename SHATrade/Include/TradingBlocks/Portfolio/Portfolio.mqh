//+------------------------------------------------------------------+
//| Portfolio.mqh                                                    |
//| Exposure constraints, concurrency caps, hedging & tie-breaker    |
//+------------------------------------------------------------------+
#ifndef PORTFOLIO_MQH
#define PORTFOLIO_MQH

#include "Portfolio.types.mqh"
#include "Portfolio.inputs.mqh"
#include "../Execution/Execution.types.mqh"
#include "../Kernel/Logger.mqh"

inline PortfolioDecision Portfolio_Evaluate(const string symbol,
                                            const OrderCandidate &c,
                                            const SizingDecision &sz,
                                            const PortfolioState &ps)
  {
   PortfolioDecision decision;

   if(ps.max_concurrent > 0 && ps.open_positions >= ps.max_concurrent)
     {
      decision.reason = "MAX_CONCURRENT";
      return(decision);
     }

   if(sz.ret.code != RC_OK || sz.lots <= 0.0)
     {
      decision.reason = "INVALID_SIZING";
      return(decision);
     }

   if(c.side != ES_Long && c.side != ES_Short)
     {
      decision.reason = "INVALID_SIDE";
      return(decision);
     }

   decision.verdict  = PV_Accept;
   decision.priority = c.strength_0_100;
   decision.reason   = StringFormat("ACCEPT %s", symbol);
   return(decision);
  }

inline bool Portfolio_IsPendingLong(const ENUM_ORDER_TYPE type)
  {
   return(type == ORDER_TYPE_BUY || type == ORDER_TYPE_BUY_LIMIT || type == ORDER_TYPE_BUY_STOP);
  }

inline int Portfolio_CountSymbolExposure(const string symbol,
                                         const PositionSnapshot &existing[],
                                         const OrderSnapshot &pending[],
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
      if(approved[i].cand.symbol == symbol)
         count++;
     }
   return(count);
  }

inline bool Portfolio_HasOppositeExposure(const string symbol,
                                          const EntrySide side,
                                          const PositionSnapshot &existing[],
                                          const OrderSnapshot &pending[],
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
      if(pending[i].symbol == symbol && Portfolio_IsPendingLong(pending[i].type) != want_long)
         return(true);
     }
   for(int i = 0; i < approved_count; ++i)
     {
      if(approved[i].cand.symbol == symbol && approved[i].cand.side != side)
         return(true);
     }
   return(false);
  }

// Ranks valid intents by strength (desc), then risk_r (desc), enforcing caps and hedging policy.
inline int Portfolio_SelectIntents(const OrderIntent &intents[],
                                   const PortfolioState &ps,
                                   const PositionSnapshot &existing[],
                                   const OrderSnapshot &pending[],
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

   // Simple stable selection sort (tiny intent lists).
   for(int i = 0; i < n - 1; ++i)
     {
      int best = i;
      for(int j = i + 1; j < n; ++j)
        {
         const OrderIntent a = intents[order[j]];
         const OrderIntent b = intents[order[best]];
         bool better = false;
         if(a.cand.strength_0_100 > b.cand.strength_0_100)
            better = true;
         else if(a.cand.strength_0_100 == b.cand.strength_0_100 &&
                 a.sizing.risk_r > b.sizing.risk_r + 1e-12)
            better = true;
         else if(a.cand.strength_0_100 == b.cand.strength_0_100 &&
                 MathAbs(a.sizing.risk_r - b.sizing.risk_r) <= 1e-12 &&
                 order[j] < order[best])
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

   const int total_existing = ArraySize(existing) + ArraySize(pending);
   const int base_open = MathMax(ps.open_positions, total_existing);
   int approved_count = 0;
   int pruned_count   = 0;

   for(int k = 0; k < n; ++k)
     {
      const OrderIntent cand_intent = intents[order[k]];
      PortfolioState live_ps = ps;
      live_ps.open_positions = base_open + approved_count;

      const PortfolioDecision eval = Portfolio_Evaluate(cand_intent.cand.symbol,
                                                        cand_intent.cand,
                                                        cand_intent.sizing,
                                                        live_ps);
      if(eval.verdict != PV_Accept)
        {
         pruned_count++;
         continue;
        }

      if(!ps.allow_hedging_symbol &&
         Portfolio_HasOppositeExposure(cand_intent.cand.symbol,
                                       cand_intent.cand.side,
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
         const int sym_open = Portfolio_CountSymbolExposure(cand_intent.cand.symbol,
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

      ArrayResize(approved, approved_count + 1);
      approved[approved_count] = cand_intent;
      approved_count++;
     }

   Kernel_Log("PORT_APPROVE", StringFormat("total=%d selected=%d pruned=%d",
              n, approved_count, pruned_count));
   return(approved_count);
  }

// 4-argument overload (ignores pending orders).
inline int Portfolio_SelectIntents(const OrderIntent &intents[],
                                   const PortfolioState &ps,
                                   const PositionSnapshot &existing[],
                                   OrderIntent &approved[])
  {
   OrderSnapshot no_pending[];
   return(Portfolio_SelectIntents(intents, ps, existing, no_pending, approved));
  }

#endif // PORTFOLIO_MQH
