//+------------------------------------------------------------------+
//| Portfolio.inputs.mqh                                             |
//| Concurrency, per-symbol exposure, and hedging policy inputs      |
//+------------------------------------------------------------------+
#ifndef PORTFOLIO_INPUTS_MQH
#define PORTFOLIO_INPUTS_MQH

input group "Portfolio Constraints"
input int  INP_PortfolioMaxConcurrent      = 1;     // Max open positions total
input int  INP_PortfolioMaxPerSymbol       = 1;     // Max open positions/symbol
input bool INP_PortfolioAllowHedgingSymbol = false; // Allow hedge on HEDGING acct

#endif // PORTFOLIO_INPUTS_MQH
