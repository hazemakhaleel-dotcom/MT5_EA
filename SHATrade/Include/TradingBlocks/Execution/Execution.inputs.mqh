//+------------------------------------------------------------------+
//| Execution.inputs.mqh                                             |
//| Execution / OMS policy inputs                                    |
//+------------------------------------------------------------------+
#ifndef EXECUTION_INPUTS_MQH
#define EXECUTION_INPUTS_MQH

input group "Execution / OMS"
input int                     INP_ExecMaxDeviationPts  = 10;                // Max slippage deviation (pts)
input double                  INP_ExecMaxSpreadPts     = 30.0;              // Max allowed spread (pts, 0=off)
input ENUM_ORDER_TYPE_FILLING INP_ExecPreferredFilling = ORDER_FILLING_FOK; // Preferred order filling mode
input bool                    INP_ExecAutoFilling      = true;              // Auto-fallback filling mode
input int                     INP_ExecMaxRetries       = 3;                 // Retry attempts on transient err
input int                     INP_ExecRetryBackoffMs   = 200;               // Retry backoff base (ms)
input int                     INP_ExecFillPollMs       = 2000;              // Post-fill bracket poll (ms)

#endif // EXECUTION_INPUTS_MQH
