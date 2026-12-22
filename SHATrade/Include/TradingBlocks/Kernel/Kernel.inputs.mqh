//+------------------------------------------------------------------+
//| Kernel.inputs.mqh                                                |
//| Runtime Kernel orchestration and cadence inputs                  |
//+------------------------------------------------------------------+
#ifndef KERNEL_INPUTS_MQH
#define KERNEL_INPUTS_MQH

input group "Kernel & Runtime"
input string          INP_KernelSymbol      = "";             // Trade symbol (blank=chart)
input ENUM_TIMEFRAMES INP_KernelTimeframe   = PERIOD_CURRENT; // Timeframe (CURRENT=chart)
input bool            INP_KernelUseTimer    = true;           // Enable timer-driven cycles
input int             INP_KernelTimerMs     = 500;            // Timer cadence (ms)
input bool            INP_KernelLogToFile   = false;          // Mirror logs to CSV file
input bool            INP_KernelStartPaused = false;          // Start paused (no new entries)
input bool            INP_KernelStartKill   = false;          // Start with Kill switch active
input ulong           INP_KernelMagicBase   = 900000;         // Base magic number range
input bool            INP_KernelFilterMagic = true;           // Manage only EA magic trades

#endif // KERNEL_INPUTS_MQH
