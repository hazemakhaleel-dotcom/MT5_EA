//+------------------------------------------------------------------+
//| Portfolio.types.mqh                                              |
//| Portfolio constraints state and evaluation decision DTOs         |
//+------------------------------------------------------------------+
#ifndef PORTFOLIO_TYPES_MQH
#define PORTFOLIO_TYPES_MQH

#include "../Shared/TSB.types.mqh"

struct PortfolioState
  {
   int    open_positions;
   int    max_concurrent;
   int    max_per_symbol;
   bool   allow_hedging_symbol;
   double account_equity;
   double open_risk_amount;
   double max_total_open_risk_pct;
   bool   enforce_single_strategy_netting;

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
     {
      Reset();
     }

   void Reset()
     {
      verdict  = PV_Reject;
      priority = 0;
      reason   = "";
     }
  };

#endif // PORTFOLIO_TYPES_MQH
