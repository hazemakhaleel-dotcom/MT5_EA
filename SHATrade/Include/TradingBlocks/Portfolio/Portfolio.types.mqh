//+------------------------------------------------------------------+
//| Portfolio.types.mqh                                              |
//| Portfolio constraints state and evaluation decision DTOs         |
//+------------------------------------------------------------------+
#ifndef PORTFOLIO_TYPES_MQH
#define PORTFOLIO_TYPES_MQH

#include "../Risk/Risk.types.mqh"

struct PortfolioState
  {
   int  open_positions;
   int  max_concurrent;
   int  max_per_symbol;
   bool allow_hedging_symbol;

   PortfolioState()
     : open_positions(0),
       max_concurrent(1),
       max_per_symbol(1),
       allow_hedging_symbol(false)
     {
     }
  };

enum PortfolioVerdict
  {
   PV_Reject = 0,
   PV_Accept = 1
  };

struct PortfolioDecision
  {
   PortfolioVerdict verdict;
   int              priority;
   string           reason;

   PortfolioDecision()
     : verdict(PV_Reject),
       priority(0),
       reason("")
     {
     }
  };

#endif // PORTFOLIO_TYPES_MQH
