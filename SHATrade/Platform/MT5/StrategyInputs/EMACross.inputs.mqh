//+------------------------------------------------------------------+
//| EMACross.inputs.mqh                                              |
//| Bucket 2: standalone MT5 input section for CEMACrossStrategy     |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_STRATEGYINPUTS_EMACROSS_MQH
#define PLATFORM_MT5_STRATEGYINPUTS_EMACROSS_MQH

input group "Strategy: EMA Cross"
input bool            INP_EntryEnableEMA          = true;           // Enable EMA crossover entry
input int             INP_EntryFastEMA            = 21;             // Fast EMA period
input int             INP_EntrySlowEMA            = 55;             // Slow EMA period
input int             INP_EntryATRPeriod          = 14;             // ATR period for SL/TP
input double          INP_EntryStopATRMult        = 2.0;            // Stop loss ATR multiplier
input double          INP_EntryTakeATRMult        = 3.0;            // Take profit ATR multiplier
input int             INP_EntryStrengthThreshold  = 60;             // Min EMA signal strength (0-100)
input bool            INP_EntryOncePerBar         = true;           // Emit at most one signal/bar
input bool            INP_ExitEnableEMACross      = true;           // Exit on opposite EMA cross
input bool            INP_ExitAllowReverse        = false;          // Request reversal on cross exit

#endif // PLATFORM_MT5_STRATEGYINPUTS_EMACROSS_MQH
