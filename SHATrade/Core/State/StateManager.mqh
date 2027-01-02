//+------------------------------------------------------------------+
//| StateManager.mqh                                                 |
//| Layer 2 telemetry, health bitmask, daily DD, error-storm & kill  |
//+------------------------------------------------------------------+
#ifndef STATEMANAGER_MQH
#define STATEMANAGER_MQH

#include "State.types.mqh"
#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.logger.mqh"

static StateConfig g_state_cfg;
static Telemetry   g_state_telemetry;
static ulong       g_state_persist_rev = 0;

#define STATE_PERSIST_HEALTH_MASK ((uint)HF_DailyDDReached | (uint)HF_TotalDDReached | (uint)HF_ErrorStorm | (uint)HF_SoftBrakeActive)

inline ulong State_PersistRev()
  {
   return(g_state_persist_rev);
  }

inline long State_DayKey(const datetime now)
  {
   if(now <= 0)
      return(0);
   const long shifted = (long)now + (long)g_state_cfg.day_rollover_offset_min * 60;
   return(TSB::DayKey((datetime)(shifted > 0 ? shifted : 0)));
  }

inline void State_AddHealth(const HealthFlag flag)
  {
   if(flag == HF_None)
      return;
   const uint before = g_state_telemetry.health_mask;
   g_state_telemetry.health_mask |= (uint)flag;
   if(((before ^ g_state_telemetry.health_mask) & STATE_PERSIST_HEALTH_MASK) != 0)
      g_state_persist_rev++;
  }

inline void State_ClearHealth(const HealthFlag flag)
  {
   if(flag == HF_None)
      return;
   const uint before = g_state_telemetry.health_mask;
   g_state_telemetry.health_mask &= ~((uint)flag);
   if(((before ^ g_state_telemetry.health_mask) & STATE_PERSIST_HEALTH_MASK) != 0)
      g_state_persist_rev++;
  }

inline bool State_HasHealth(const uint flag_mask)
  {
   return((g_state_telemetry.health_mask & flag_mask) != 0);
  }

inline uint State_HealthMask()
  {
   return(g_state_telemetry.health_mask);
  }

inline bool State_IsPaused()
  {
   return(g_state_telemetry.paused);
  }

inline string State_KillReason()
  {
   return(g_state_telemetry.kill_reason);
  }

inline double State_CurrentEquity()
  {
   return(g_state_telemetry.current_equity);
  }

inline double State_PeakEquity()
  {
   return(g_state_telemetry.peak_equity);
  }

inline bool State_IsSoftBrakeActive()
  {
   return(g_state_telemetry.soft_brake_active);
  }

inline void State_SetPause(const bool active, const string reason = "")
  {
   const string next_reason = (active ? reason : "");
   if(g_state_telemetry.paused != active || g_state_telemetry.pause_reason != next_reason)
      g_state_persist_rev++;
   g_state_telemetry.paused       = active;
   g_state_telemetry.pause_reason = next_reason;
  }

inline void State_SetKill(const bool active, const string reason = "")
  {
   const string next_reason = (active ? reason : "");
   if(g_state_telemetry.kill_active != active || g_state_telemetry.kill_reason != next_reason)
      g_state_persist_rev++;
   g_state_telemetry.kill_active = active;
   g_state_telemetry.kill_reason = next_reason;
  }

inline bool State_IsKillActive()
  {
   return(g_state_telemetry.kill_active);
  }

inline bool State_Init(const StateConfig &cfg,
                       const double initial_equity = 0.0,
                       const datetime now = 0)
  {
   g_state_cfg = cfg;
   g_state_telemetry.Reset();
   if(initial_equity > 0.0)
     {
      g_state_telemetry.day_start_equity = initial_equity;
      g_state_telemetry.peak_equity      = initial_equity;
      g_state_telemetry.current_equity   = initial_equity;
     }
   if(now > 0)
     {
      g_state_telemetry.current_day_key  = State_DayKey(now);
      g_state_telemetry.last_update_time = now;
     }
   g_state_persist_rev++;
   return(true);
  }

inline void State_RestorePersisted(const long saved_day_key,
                                   const double saved_day_start_eq,
                                   const double saved_peak_eq,
                                   const bool daily_dd_latched,
                                   const bool total_dd_latched,
                                   const bool error_storm_latched,
                                   const bool kill_active,
                                   const string kill_reason,
                                   const bool paused,
                                   const string pause_reason,
                                   const datetime now,
                                   const bool soft_brake_active = false)
  {
   if(saved_peak_eq > g_state_telemetry.peak_equity)
      g_state_telemetry.peak_equity = saved_peak_eq;

   const long cur_day_key = (now > 0 ? State_DayKey(now) : 0);
   if(saved_day_key > 0 && saved_day_start_eq > 0.0)
     {
      if(cur_day_key <= 0 || cur_day_key <= saved_day_key)
        {
         g_state_telemetry.current_day_key  = saved_day_key;
         g_state_telemetry.day_start_equity = saved_day_start_eq;
         if(daily_dd_latched)
            State_AddHealth(HF_DailyDDReached);
        }
      else if(cur_day_key > saved_day_key)
        {
         // A new day rolled over while offline; clear the intraday DD latch.
         State_ClearHealth(HF_DailyDDReached);
        }
     }

   if(total_dd_latched)
      State_AddHealth(HF_TotalDDReached);
   if(error_storm_latched)
      State_AddHealth(HF_ErrorStorm);
   if(soft_brake_active)
     {
      g_state_telemetry.soft_brake_active = true;
      State_AddHealth(HF_SoftBrakeActive);
     }

   if(kill_active && !g_state_telemetry.kill_active)
      State_SetKill(true, (kill_reason != "" ? kill_reason : "RESTORED_KILL"));
   if(paused && !g_state_telemetry.paused)
      State_SetPause(true, (pause_reason != "" ? pause_reason : "RESTORED_PAUSE"));
   g_state_persist_rev++;
  }

inline void State_IncTick()
  {
   g_state_telemetry.ticks_processed++;
  }

inline void State_UpdateAccount(const double equity, const datetime now)
  {
   if(!TSB::IsFinite(equity))
      return;

   if(now > 0)
      g_state_telemetry.last_update_time = now;

   if(equity <= 0.0 && g_state_telemetry.day_start_equity <= 0.0 && g_state_telemetry.peak_equity <= 0.0)
      return;

   const long   prev_day_key = g_state_telemetry.current_day_key;
   const double prev_day_eq  = g_state_telemetry.day_start_equity;
   const long   day_key      = (now > 0 ? State_DayKey(now) : g_state_telemetry.current_day_key);
   if(g_state_telemetry.day_start_equity <= 0.0 && equity > 0.0)
     {
      g_state_telemetry.day_start_equity = equity;
      g_state_telemetry.current_day_key  = day_key;
      g_state_telemetry.daily_dd_pct     = 0.0;
      State_ClearHealth(HF_DailyDDReached);
     }
   else if(day_key > 0)
     {
      if(g_state_telemetry.current_day_key == 0)
        {
         g_state_telemetry.current_day_key = day_key;
        }
      else if(day_key > g_state_telemetry.current_day_key && equity > 0.0)
        {
         g_state_telemetry.day_start_equity = equity;
         g_state_telemetry.current_day_key  = day_key;
         g_state_telemetry.daily_dd_pct     = 0.0;
         State_ClearHealth(HF_DailyDDReached);
        }
     }
   if(g_state_telemetry.current_day_key != prev_day_key ||
      MathAbs(g_state_telemetry.day_start_equity - prev_day_eq) > 1e-9)
      g_state_persist_rev++;

   if(equity > g_state_telemetry.peak_equity)
      g_state_telemetry.peak_equity = equity;

   g_state_telemetry.current_equity = equity;
   if(g_state_telemetry.day_start_equity > 0.0)
     {
      const double dd = (g_state_telemetry.day_start_equity - equity) /
                        g_state_telemetry.day_start_equity * 100.0;
      g_state_telemetry.daily_dd_pct = (dd > 0.0 ? dd : 0.0);
     }
   if(g_state_telemetry.peak_equity > 0.0)
     {
      const double tdd = (g_state_telemetry.peak_equity - equity) /
                         g_state_telemetry.peak_equity * 100.0;
      g_state_telemetry.total_dd_pct = (tdd > 0.0 ? tdd : 0.0);
     }

   // Universal Soft Drawdown Brake with hysteresis (trigger at soft_brake_dd_pct, reset at soft_brake_reset_pct).
   if(g_state_cfg.soft_brake_dd_pct > 0.0)
     {
      if(!g_state_telemetry.soft_brake_active && g_state_telemetry.total_dd_pct >= g_state_cfg.soft_brake_dd_pct)
        {
         g_state_telemetry.soft_brake_active = true;
         State_AddHealth(HF_SoftBrakeActive);
         g_state_persist_rev++;
         Kernel_Log("SOFT_BRAKE_ON", StringFormat("tdd=%.2f%% thr=%.2f%%",
                    g_state_telemetry.total_dd_pct, g_state_cfg.soft_brake_dd_pct));
        }
      else if(g_state_telemetry.soft_brake_active && g_state_telemetry.total_dd_pct <= g_state_cfg.soft_brake_reset_pct)
        {
         g_state_telemetry.soft_brake_active = false;
         State_ClearHealth(HF_SoftBrakeActive);
         g_state_persist_rev++;
         Kernel_Log("SOFT_BRAKE_OFF", StringFormat("tdd=%.2f%% reset=%.2f%%",
                    g_state_telemetry.total_dd_pct, g_state_cfg.soft_brake_reset_pct));
        }
     }

   // Latch HF_DailyDDReached until the next day rollover to prevent intraday flapping.
   if(g_state_cfg.max_daily_dd_pct > 0.0 && g_state_telemetry.daily_dd_pct >= g_state_cfg.max_daily_dd_pct)
     {
      State_AddHealth(HF_DailyDDReached);
      if(g_state_cfg.kill_on_daily_dd && !g_state_telemetry.kill_active)
        {
         State_SetKill(true, "DAILY_DD_REACHED");
         Kernel_Log("KILL_ON", "reason=DAILY_DD_REACHED");
        }
     }

   // Latch HF_TotalDDReached across day rollovers until explicit reset.
   if(g_state_cfg.max_total_dd_pct > 0.0 && g_state_telemetry.total_dd_pct >= g_state_cfg.max_total_dd_pct)
     {
      if(!State_HasHealth((uint)HF_TotalDDReached) &&
         g_state_telemetry.entries_sent == 0 && g_state_telemetry.exits_sent == 0 &&
         MathAbs(g_state_telemetry.cum_pnl) <= 1e-6)
        {
         Kernel_Log("STATE_WITHDRAWAL_DD_SUSPECT", StringFormat("peak=%.2f eq=%.2f tdd=%.2f%%",
                    g_state_telemetry.peak_equity, equity, g_state_telemetry.total_dd_pct));
        }
      State_AddHealth(HF_TotalDDReached);
      if(g_state_cfg.kill_on_total_dd && !g_state_telemetry.kill_active)
        {
         State_SetKill(true, "TOTAL_DD_REACHED");
         Kernel_Log("KILL_ON", "reason=TOTAL_DD_REACHED");
        }
     }
  }

// Explicit manual reset API for latched HF_TotalDDReached and peak-equity high-water mark.
inline void State_ResetTotalDD(const double new_peak_equity = 0.0)
  {
   g_state_telemetry.peak_equity       = (new_peak_equity > 0.0 ? new_peak_equity : g_state_telemetry.current_equity);
   g_state_telemetry.total_dd_pct      = 0.0;
   g_state_telemetry.soft_brake_active = false;
   State_ClearHealth(HF_TotalDDReached);
   State_ClearHealth(HF_SoftBrakeActive);
   g_state_persist_rev++;
  }

// Explicit manual reset API for latched HF_DailyDDReached and daily equity baseline.
inline void State_ResetDailyDD(const double new_day_start_eq = 0.0)
  {
   g_state_telemetry.day_start_equity = (new_day_start_eq > 0.0 ? new_day_start_eq : g_state_telemetry.current_equity);
   g_state_telemetry.daily_dd_pct     = 0.0;
   State_ClearHealth(HF_DailyDDReached);
   g_state_persist_rev++;
  }

inline void State_RecordSlippage(const double slip_units)
  {
   g_state_telemetry.slippage_fills++;
   g_state_telemetry.cum_slippage_units += slip_units;
  }

// Clears consecutive error counter without clearing a latched HF_ErrorStorm fault.
inline void State_RecordSuccess()
  {
   g_state_telemetry.consecutive_errors = 0;
  }

// Explicit manual reset API for latched HF_ErrorStorm.
inline void State_ResetErrorStorm()
  {
   g_state_telemetry.consecutive_errors = 0;
   State_ClearHealth(HF_ErrorStorm);
   g_state_persist_rev++;
  }

inline void State_RecordError(const RetInfo &e)
  {
   if(e.code == RC_OK || e.code == RC_SKIPPED || e.code == RC_KILL_ACTIVE)
      return;

   g_state_telemetry.consecutive_errors++;
   g_state_telemetry.total_errors++;
   const int threshold = (g_state_cfg.error_storm_count > 0 ? g_state_cfg.error_storm_count : 1);
   if(g_state_telemetry.consecutive_errors >= threshold)
      State_AddHealth(HF_ErrorStorm);
  }

inline void State_RecordExec(const RetInfo &ret, const bool bracket_ok = true)
  {
   if(ret.code == RC_SKIPPED || ret.code == RC_KILL_ACTIVE)
      return;

   if(ret.code == RC_OK)
     {
      g_state_telemetry.entries_sent++;
      if(bracket_ok)
         State_RecordSuccess();
      else
         State_RecordError(RetMake(RC_RETRYABLE, ret.last_error, "BRACKET_UNVERIFIED"));
     }
   else
     {
      State_RecordError(ret);
     }
  }

inline void State_RecordExit(const double realized_pnl = 0.0)
  {
   g_state_telemetry.exits_sent++;
   g_state_telemetry.cum_pnl += realized_pnl;
  }

inline void State_RecordRealizedPnL(const double pnl)
  {
   g_state_telemetry.cum_pnl += pnl;
  }

inline void State_RecordReconcile(const int mismatches, const bool healed)
  {
   g_state_telemetry.reconcile_mismatches = mismatches;
   if(!healed)
      State_AddHealth(HF_ReconcileMismatch);
   else
      State_ClearHealth(HF_ReconcileMismatch);
  }

inline void State_RecordLatency(const ulong latency_ms)
  {
   g_state_telemetry.last_tick_latency_ms = latency_ms;
   if(g_state_cfg.latency_warn_ms > 0 && latency_ms > (ulong)g_state_cfg.latency_warn_ms)
      State_AddHealth(HF_LatencyHigh);
   else
      State_ClearHealth(HF_LatencyHigh);
  }

inline void State_MaybeLogTelemetry(const datetime now)
  {
   if(!g_state_cfg.log_telemetry || now <= 0)
      return;
   const int interval = (g_state_cfg.telemetry_interval_sec > 0 ? g_state_cfg.telemetry_interval_sec : 60);
   if(g_state_telemetry.last_telemetry_log_time > 0 && now < g_state_telemetry.last_telemetry_log_time)
      g_state_telemetry.last_telemetry_log_time = 0;
   if(g_state_telemetry.last_telemetry_log_time > 0 &&
      ((long)now - (long)g_state_telemetry.last_telemetry_log_time) < (long)interval)
      return;
   g_state_telemetry.last_telemetry_log_time = now;
   const double avg_slip = (g_state_telemetry.slippage_fills > 0
                            ? (g_state_telemetry.cum_slippage_units / (double)g_state_telemetry.slippage_fills)
                            : 0.0);
   Kernel_Log("TELEMETRY",
              StringFormat("ticks=%d entries=%d exits=%d pnl=%.2f eq=%.2f dd=%.2f%% tdd=%.2f%% avg_slip=%.2f health=%s paused=%d kill=%d",
                           g_state_telemetry.ticks_processed,
                           g_state_telemetry.entries_sent,
                           g_state_telemetry.exits_sent,
                           g_state_telemetry.cum_pnl,
                           g_state_telemetry.current_equity,
                           g_state_telemetry.daily_dd_pct,
                           g_state_telemetry.total_dd_pct,
                           avg_slip,
                           TSB::HealthMaskToString(g_state_telemetry.health_mask),
                           (g_state_telemetry.paused ? 1 : 0),
                           (g_state_telemetry.kill_active ? 1 : 0)));
  }

inline bool State_Get(Telemetry &out)
  {
   out = g_state_telemetry;
   return(true);
  }

#endif // STATEMANAGER_MQH
