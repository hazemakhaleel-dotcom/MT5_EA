//+------------------------------------------------------------------+
//| SRBreak.inputs.mqh                                               |
//| Bucket 2: standalone MT5 input section for CSRBreakStrategy      |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_STRATEGYINPUTS_SRBREAK_MQH
#define PLATFORM_MT5_STRATEGYINPUTS_SRBREAK_MQH

input group "Strategy: S/R Break"
input bool   INP_SRBEnableEntry   = true;  // Enable S/R breakout entry
input int    INP_SRBPivotLeft     = 3;     // Pivot left bars for S/R zone
input int    INP_SRBPivotRight    = 3;     // Pivot right bars (causal lag)
input int    INP_SRBATRPeriod     = 14;    // ATR period (SMA True Range)
input double INP_SRBZoneATRMult   = 0.50;  // Zone merge tolerance (x ATR)
input int    INP_SRBMaxAgeBars    = 150;   // Max zone age in bars
input int    INP_SRBMaxZones      = 12;    // Max active S/R zones retained
input int    INP_SRBMinTouches    = 3;     // Min zone touches before break
input double INP_SRBBreakBufATR   = 0.25;  // Breakout buffer beyond zone (ATR)
input double INP_SRBMinVolRatio   = 0.0;   // Min volume ratio vs 20-bar avg (0=off)
input int    INP_SRBDirectionMode = 0;     // Direction (0=Both, 1=Long, 2=Short)
input double INP_SRBStopATRMult   = 2.0;   // Stop loss ATR multiplier
input double INP_SRBTakeATRMult   = 0.0;   // Take profit ATR mult (0=off)
input int    INP_SRBHoldBars      = 12;    // Hold duration in trading bars (0=off)
input bool   INP_SRBOncePerBar    = true;  // Emit at most one signal/bar

#endif // PLATFORM_MT5_STRATEGYINPUTS_SRBREAK_MQH
