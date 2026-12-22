//+------------------------------------------------------------------+
//| Risk.inputs.mqh                                                  |
//| Position sizing and risk validation inputs                       |
//+------------------------------------------------------------------+
#ifndef RISK_INPUTS_MQH
#define RISK_INPUTS_MQH

input group "Risk Management"
input double INP_RiskPerTradePct  = 1.0;  // Risk per trade (% of equity)
input double INP_MinRiskReward    = 1.5;  // Minimum reward:risk ratio
input double INP_RiskMinStopPts   = 10.0; // Minimum stop distance (points)
input double INP_RiskMaxMarginPct = 50.0; // Max free margin used/trade (%)

#endif // RISK_INPUTS_MQH
