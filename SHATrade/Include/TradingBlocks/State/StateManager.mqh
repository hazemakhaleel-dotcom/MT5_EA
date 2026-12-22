//+------------------------------------------------------------------+
//| StateManager.mqh                                                 |
//| Telemetry cache, bitmask health flags, daily DD, pause & kill    |
//+------------------------------------------------------------------+
#ifndef STATEMANAGER_MQH
#define STATEMANAGER_MQH

#include "State.types.mqh"
#include "State.inputs.mqh"
#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Execution/Execution.types.mqh"
#include "../Signals/Signals.types.mqh"

static Telemetry g_state_telemetry;

inline HealthFlag State_PrimaryHealth(const uint mask)
  {
   if((mask & (uint)HF_Disconnected)      != 0) return(HF_Disconnected);
   if((mask & (uint)HF_ErrorStorm)        != 0) return(HF_ErrorStorm);
   if((mask & (uint)HF_DailyDDReached)    != 0) return(HF_DailyDDReached);
   if((mask & (uint)HF_ReconcileMismatch) != 0) return(HF_ReconcileMismatch);
   if((mask & (uint)HF_DataStale)         != 0) return(HF_DataStale);
   if((mask & (uint)HF_LatencyHigh)       != 0) return(HF_LatencyHigh);
   if((mask & (uint)HF_SpreadTooWide)     != 0) return(HF_SpreadTooWide);
   if((mask & (uint)HF_SlippageExcessive) != 0) return(HF_SlippageExcessive);
   if((mask & (uint)HF_TradeContextBusy)  != 0) return(HF_TradeContextBusy);
   return(HF_None);
  }

inline void State_AddHealth(const HealthFlag flag)
  {
   if(flag == HF_None)
      return;
   g_state_telemetry.health_mask |= (uint)flag;
   g_state_telemetry.hf = State_PrimaryHealth(g_state_telemetry.health_mask);
  }

inline void State_ClearHealth(const HealthFlag flag)
  {
   if(flag == HF_None)
      return;
   g_state_telemetry.health_mask &= ~((uint)flag);
   g_state_telemetry.hf = State_PrimaryHealth(g_state_telemetry.health_mask);
  }

inline bool State_HasHealth(const uint flag_mask)
  {
   return((g_state_telemetry.health_mask & flag_mask) != 0);
  }

// Preserved API: HF_None clears all flags; any other flag sets its bit without clobbering peers.
inline void State_SetHealth(const HealthFlag flag)
  {
   if(flag == HF_None)
     {
      g_state_telemetry.health_mask = (uint)HF_None;
      g_state_telemetry.hf = HF_None;
      return;
     }
   State_AddHealth(flag);
  }

inline void State_SetPause(const bool active, const string reason = "")
  {
   g_state_telemetry.paused       = active;
   g_state_telemetry.pause_reason = (active ? reason : "");
  }

inline bool State_IsPaused()
  {
   return(g_state_telemetry.paused);
  }

inline void State_SetKill(const bool active, const string reason = "")
  {
   g_state_telemetry.kill_active = active;
   g_state_telemetry.kill_reason = (active ? reason : "");
  }

inline bool State_IsKillActive()
  {
   return(g_state_telemetry.kill_active);
  }

inline bool State_Init(const double initial_equity = 0.0, const datetime now = 0)
  {
   g_state_telemetry.Reset();
   if(initial_equity > 0.0)
     {
      g_state_telemetry.day_start_equity = initial_equity;
      g_state_telemetry.current_equity   = initial_equity;
     }
   if(now > 0)
     {
      g_state_telemetry.current_day_key  = TSB::DayKey(now);
      g_state_telemetry.last_update_time = now;
     }
   return(true);
  }

inline void State_IncTick()
  {
   g_state_telemetry.ticks_processed++;
  }

inline void State_UpdateAccount(const double equity,
                                const double balance,
                                const double margin_free,
                                const datetime now)
  {
   if(now > 0)
      g_state_telemetry.last_update_time = now;

   if(equity <= 0.0)
      return;

   const long day_key = (now > 0 ? TSB::DayKey(now) : g_state_telemetry.current_day_key);
   if(g_state_telemetry.day_start_equity <= 0.0 ||
      (day_key != 0 && day_key != g_state_telemetry.current_day_key))
     {
      g_state_telemetry.day_start_equity = equity;
      g_state_telemetry.current_day_key  = day_key;
      g_state_telemetry.daily_dd_pct     = 0.0;
      State_ClearHealth(HF_DailyDDReached);
     }

   g_state_telemetry.current_equity = equity;
   if(g_state_telemetry.day_start_equity > 0.0)
     {
      const double dd = (g_state_telemetry.day_start_equity - equity) /
                        g_state_telemetry.day_start_equity * 100.0;
      g_state_telemetry.daily_dd_pct = (dd > 0.0 ? dd : 0.0);
     }

   // Latch HF_DailyDDReached until the next day rollover to prevent intraday flapping.
   if(INP_StateMaxDailyDDPct > 0.0 && g_state_telemetry.daily_dd_pct >= INP_StateMaxDailyDDPct)
     {
      State_AddHealth(HF_DailyDDReached);
      if(INP_StateKillOnDailyDD && !g_state_telemetry.kill_active)
         State_SetKill(true, "DAILY_DD_REACHED");
     }
  }

inline void State_RecordSuccess()
  {
   g_state_telemetry.consecutive_errors = 0;
   State_ClearHealth(HF_ErrorStorm);
  }

inline void State_RecordError(const RetInfo &e)
  {
   if(e.code == RC_OK || e.code == RC_SKIPPED || e.code == RC_KILL_ACTIVE)
      return;

   g_state_telemetry.consecutive_errors++;
   g_state_telemetry.total_errors++;
   const int threshold = (INP_StateErrorStormCount > 0 ? INP_StateErrorStormCount : 1);
   if(g_state_telemetry.consecutive_errors >= threshold)
      State_AddHealth(HF_ErrorStorm);
  }

inline void State_RecordExec(const ExecReport &r)
  {
   if(r.ret.code == RC_SKIPPED || r.ret.code == RC_KILL_ACTIVE)
      return;

   g_state_telemetry.entries_sent++;
   if(r.ret.code == RC_OK)
      State_RecordSuccess();
   else
      State_RecordError(r.ret);
  }

inline void State_RecordExit(const string symbol,
                             const ExitReason reason,
                             const double realized_pnl = 0.0)
  {
   g_state_telemetry.exits_sent++;
   g_state_telemetry.cum_pnl += realized_pnl;
  }

inline void State_RecordRealizedPnL(const double pnl)
  {
   g_state_telemetry.cum_pnl += pnl;
  }

inline void State_RecordReconcile(const ReconcileReport &rep)
  {
   g_state_telemetry.reconcile_mismatches = rep.mismatches;
   if(!rep.healed)
      State_AddHealth(HF_ReconcileMismatch);
   else
      State_ClearHealth(HF_ReconcileMismatch);
  }

inline void State_RecordLatency(const ulong latency_ms)
  {
   g_state_telemetry.last_tick_latency_ms = latency_ms;
   if(INP_StateLatencyWarnMs > 0 && latency_ms > (ulong)INP_StateLatencyWarnMs)
      State_AddHealth(HF_LatencyHigh);
   else
      State_ClearHealth(HF_LatencyHigh);
  }

inline bool State_Get(Telemetry &out)
  {
   out = g_state_telemetry;
   return(true);
  }

#endif // STATEMANAGER_MQH
