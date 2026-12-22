//+------------------------------------------------------------------+
//| State.types.mqh                                                  |
//| Telemetry, health bitmask, pause, and kill state DTO             |
//+------------------------------------------------------------------+
#ifndef STATE_TYPES_MQH
#define STATE_TYPES_MQH

#include "../Shared/TSB.ids.mqh"

struct Telemetry
  {
   int        ticks_processed;
   int        entries_sent;
   int        exits_sent;
   double     cum_pnl;
   double     day_start_equity;
   double     current_equity;
   double     daily_dd_pct;
   long       current_day_key;
   int        consecutive_errors;
   int        total_errors;
   int        reconcile_mismatches;
   uint       health_mask;
   HealthFlag hf;
   bool       paused;
   bool       kill_active;
   string     pause_reason;
   string     kill_reason;
   ulong      last_tick_latency_ms;
   datetime   last_update_time;

   Telemetry()
     {
      Reset();
     }

   void Reset()
     {
      ticks_processed      = 0;
      entries_sent         = 0;
      exits_sent           = 0;
      cum_pnl              = 0.0;
      day_start_equity     = 0.0;
      current_equity       = 0.0;
      daily_dd_pct         = 0.0;
      current_day_key      = 0;
      consecutive_errors   = 0;
      total_errors         = 0;
      reconcile_mismatches = 0;
      health_mask          = (uint)HF_None;
      hf                   = HF_None;
      paused               = false;
      kill_active          = false;
      pause_reason         = "";
      kill_reason          = "";
      last_tick_latency_ms = 0;
      last_update_time     = 0;
     }
  };

#endif // STATE_TYPES_MQH
