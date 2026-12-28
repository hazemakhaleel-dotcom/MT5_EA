//+------------------------------------------------------------------+
//| CandleReversal.inputs.mqh                                        |
//| Bucket 2: standalone MT5 input section for CCandleReversal       |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_STRATEGYINPUTS_CANDLEREVERSAL_MQH
#define PLATFORM_MT5_STRATEGYINPUTS_CANDLEREVERSAL_MQH

input group "Strategy: Candle Reversal"
input bool            INP_CREnableEntry           = true;           // Enable candle streak reversal entry
input int             INP_CRStreakBars            = 3;              // Consecutive same-color candles (N)
input int             INP_CRHoldBars              = 1;              // Hold trade open for M candles
input bool            INP_CRAllowImmediateReentry = true;           // Re-enter on exit bar if streak holds
input int             INP_CRATRPeriod             = 14;             // ATR period for emergency SL/TP
input double          INP_CRStopATRMult           = 20.0;           // Emergency SL ATR multiplier
input double          INP_CRTakeATRMult           = 0.0;            // Optional TP ATR mult (0=disabled)
input bool            INP_CROncePerBar            = true;           // Emit at most one signal/bar

#endif // PLATFORM_MT5_STRATEGYINPUTS_CANDLEREVERSAL_MQH
