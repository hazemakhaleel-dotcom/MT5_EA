//+------------------------------------------------------------------+
//| State.types.mqh                                                  |
//| State configuration and telemetry/health/pause/kill DTOs         |
//+------------------------------------------------------------------+
#ifndef STATE_TYPES_MQH
#define STATE_TYPES_MQH

#include "../Shared/TSB.ids.mqh"

struct StateConfig
  {
   bool   log_telemetry;
   int    telemetry_interval_sec;
   double max_daily_dd_pct;
   bool   kill_on_daily_dd;
   double max_total_dd_pct;
   bool   kill_on_total_dd;
   int    error_storm_count;
   int    latency_warn_ms;
   int    day_rollover_offset_min;
   double soft_brake_dd_pct;
   double soft_brake_reset_pct;

   StateConfig()
     {
      Reset();
     }

   void Reset()
     {
      log_telemetry           = true;
      telemetry_interval_sec  = 60;
      max_daily_dd_pct        = 5.0;
      kill_on_daily_dd        = false;
      max_total_dd_pct        = 0.0;
      kill_on_total_dd        = false;
      error_storm_count       = 5;
      latency_warn_ms         = 2000;
      day_rollover_offset_min = 0;
      soft_brake_dd_pct       = 0.0;
      soft_brake_reset_pct    = 0.0;
     }
  };

struct Telemetry
  {
   int        ticks_processed;
   int        entries_sent;
   int        exits_sent;
   double     cum_pnl;
   double     day_start_equity;
   double     peak_equity;
   double     current_equity;
   double     daily_dd_pct;
   double     total_dd_pct;
   double     cum_slippage_units;
   int        slippage_fills;
   long       current_day_key;
   int        consecutive_errors;
   int        total_errors;
   int        reconcile_mismatches;
   uint       health_mask;
   bool       paused;
   bool       kill_active;
   bool       soft_brake_active;
   string     pause_reason;
   string     kill_reason;
   ulong      last_tick_latency_ms;
   datetime   last_update_time;
   datetime   last_telemetry_log_time;

   Telemetry()
     {
      Reset();
     }

   void Reset()
     {
      ticks_processed         = 0;
      entries_sent            = 0;
      exits_sent              = 0;
      cum_pnl                 = 0.0;
      day_start_equity        = 0.0;
      peak_equity             = 0.0;
      current_equity          = 0.0;
      daily_dd_pct            = 0.0;
      total_dd_pct            = 0.0;
      cum_slippage_units      = 0.0;
      slippage_fills          = 0;
      current_day_key         = 0;
      consecutive_errors      = 0;
      total_errors            = 0;
      reconcile_mismatches    = 0;
      health_mask             = (uint)HF_None;
      paused                  = false;
      kill_active             = false;
      soft_brake_active       = false;
      pause_reason            = "";
      kill_reason             = "";
      last_tick_latency_ms    = 0;
      last_update_time        = 0;
      last_telemetry_log_time = 0;
     }
  };

#endif // STATE_TYPES_MQH
