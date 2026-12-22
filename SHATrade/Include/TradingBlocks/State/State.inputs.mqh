//+------------------------------------------------------------------+
//| State.inputs.mqh                                                 |
//| Telemetry and safety threshold inputs                            |
//+------------------------------------------------------------------+
#ifndef STATE_INPUTS_MQH
#define STATE_INPUTS_MQH

input group "State & Safety Limits"
input bool   INP_StateLogTelemetry    = true;  // Log periodic telemetry summaries
input double INP_StateMaxDailyDDPct   = 5.0;   // Max daily drawdown % (0=off)
input bool   INP_StateKillOnDailyDD   = false; // Trigger Kill on daily DD breach
input int    INP_StateErrorStormCount = 5;     // Consecutive errors for ErrorStorm
input int    INP_StateLatencyWarnMs   = 2000;  // Tick latency warning (ms)

#endif // STATE_INPUTS_MQH
