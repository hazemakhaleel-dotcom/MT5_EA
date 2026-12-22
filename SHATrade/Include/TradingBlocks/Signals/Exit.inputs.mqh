//+------------------------------------------------------------------+
//| Exit.inputs.mqh                                                  |
//| Exit signal parameters (opposite cross and max hold bars)        |
//+------------------------------------------------------------------+
#ifndef EXIT_INPUTS_MQH
#define EXIT_INPUTS_MQH

input group "Exit Signals"
input bool INP_ExitEnableEMACross = true;  // Exit on opposite EMA cross
input bool INP_ExitAllowReverse   = false; // Request reversal on cross exit
input int  INP_ExitMaxHoldBars    = 240;   // Max hold bars (0=disabled)

#endif // EXIT_INPUTS_MQH
