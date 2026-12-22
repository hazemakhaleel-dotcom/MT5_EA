//+------------------------------------------------------------------+
//| Entry.inputs.mqh                                                 |
//| Entry signal parameters (default EMA crossover block)            |
//+------------------------------------------------------------------+
#ifndef ENTRY_INPUTS_MQH
#define ENTRY_INPUTS_MQH

input group "Entry Signals (EMA Cross)"
input bool   INP_EntryEnableEMA         = true; // Enable EMA crossover entry
input int    INP_EntryFastEMA           = 21;   // Fast EMA period
input int    INP_EntrySlowEMA           = 55;   // Slow EMA period
input int    INP_EntryATRPeriod         = 14;   // ATR period for SL/TP
input double INP_EntryStopATRMult       = 2.0;  // Stop loss ATR multiplier
input double INP_EntryTakeATRMult       = 3.0;  // Take profit ATR multiplier
input int    INP_EntryStrengthThreshold = 60;   // Min signal strength (0-100)
input bool   INP_EntryOncePerBar        = true; // Emit at most one signal/bar

#endif // ENTRY_INPUTS_MQH
