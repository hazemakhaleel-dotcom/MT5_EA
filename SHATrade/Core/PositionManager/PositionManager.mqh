//+------------------------------------------------------------------+
//| PositionManager.mqh                                              |
//| Exit-first symbol coordinator (zero direct broker/input coupling)|
//+------------------------------------------------------------------+
#ifndef POSITIONMANAGER_MQH
#define POSITIONMANAGER_MQH

#include "PM.types.mqh"
#include "PM.TradeLifecycle.mqh"
#include "PM.ExitExecutor.mqh"
#include "../Execution/Execution.reconcile.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Signals/SignalRegistry.mqh"
#include "../State/StateManager.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.logger.mqh"

static PMPositionTrack g_pm_tracks[];
static ulong           g_pm_tracks_rev          = 0;
static string          g_pm_atr_symbol          = "";
static Timeframe       g_pm_atr_tf              = TF_CURRENT;
static int             g_pm_atr_period          = 0;
static datetime        g_pm_atr_bar_time        = 0;
static double          g_pm_atr_val             = 0.0;
static datetime        g_pm_force_next_try      = 0;
static int             g_pm_force_backoff_sec   = 2;

inline ulong PM_TracksRev()
  {
   return(g_pm_tracks_rev);
  }

inline bool PM_IsLossSideSL(const PositionInfo &pos)
  {
   if(pos.sl <= 0.0 || pos.open_price <= 0.0)
      return(false);
   return(pos.is_long ? (pos.sl < pos.open_price) : (pos.sl > pos.open_price));
  }

inline int PM_GetOrCreateTrackIndex(const PositionInfo &pos)
  {
   const ulong pkey = TSB::PositionKey(pos);
   const int n = ArraySize(g_pm_tracks);
   for(int i = 0; i < n; ++i)
     {
      if(g_pm_tracks[i].ticket == pkey || g_pm_tracks[i].ticket == pos.ticket)
        {
         if(g_pm_tracks[i].ticket != pkey)
           {
            g_pm_tracks[i].ticket = pkey;
            g_pm_tracks_rev++;
           }
         if(g_pm_tracks[i].initial_risk_dist <= 0.0 && PM_IsLossSideSL(pos))
           {
            g_pm_tracks[i].initial_risk_dist = MathAbs(pos.open_price - pos.sl);
            g_pm_tracks_rev++;
           }
         return(i);
        }
     }

   ArrayResize(g_pm_tracks, n + 1);
   g_pm_tracks[n].Reset();
   g_pm_tracks[n].ticket = pkey;
   if(PM_IsLossSideSL(pos))
      g_pm_tracks[n].initial_risk_dist = MathAbs(pos.open_price - pos.sl);
   g_pm_tracks_rev++;
   return(n);
  }

inline void PM_PruneTracks()
  {
   const int nt = ArraySize(g_pm_tracks);
   if(nt == 0)
      return;

   PositionInfo all_pos[];
   const int np = Exec_GetCachedPositions("", all_pos);
   int write = 0;

   for(int i = 0; i < nt; ++i)
     {
      bool alive = false;
      for(int j = 0; j < np; ++j)
        {
         if(TSB::PositionKey(all_pos[j]) == g_pm_tracks[i].ticket || all_pos[j].ticket == g_pm_tracks[i].ticket)
           {
            alive = true;
            break;
           }
        }
      if(alive)
        {
         if(write != i)
            g_pm_tracks[write] = g_pm_tracks[i];
         write++;
        }
     }

   if(write != nt)
     {
      ArrayResize(g_pm_tracks, write);
      g_pm_tracks_rev++;
     }
  }

inline double PM_GetCachedATR(const string symbol, const Timeframe tf, const int period)
  {
   if(period <= 0)
      return(0.0);

   const datetime bar0 = Market_BarTime(symbol, tf, 0);
   if(bar0 > 0 &&
      g_pm_atr_symbol == symbol &&
      g_pm_atr_tf == tf &&
      g_pm_atr_period == period &&
      g_pm_atr_bar_time == bar0 &&
      g_pm_atr_val > 0.0)
      return(g_pm_atr_val);

   Bar bars[];
   const int bars_need = period * 3 + 10;
   if(!Market_GetBars(symbol, tf, bars_need, bars))
      return(0.0);

   const double atr = TSB::CalcATR(bars, period, 1);
   if(atr > 0.0)
     {
      g_pm_atr_symbol   = symbol;
      g_pm_atr_tf       = tf;
      g_pm_atr_period   = period;
      g_pm_atr_bar_time = bar0;
      g_pm_atr_val      = atr;
     }
   return(atr);
  }

inline void PM_ResetForcedBackoff()
  {
   g_pm_force_next_try    = 0;
   g_pm_force_backoff_sec = 2;
  }

inline int PM_ExportTracks(PMPositionTrack &out[])
  {
   const int n = ArraySize(g_pm_tracks);
   ArrayResize(out, n);
   for(int i = 0; i < n; ++i)
      out[i] = g_pm_tracks[i];
   return(n);
  }

inline void PM_RestoreTracks(const PMPositionTrack &in[])
  {
   const int n = ArraySize(in);
   ArrayResize(g_pm_tracks, n);
   for(int i = 0; i < n; ++i)
      g_pm_tracks[i] = in[i];
   g_pm_tracks_rev++;
  }

inline void PM_ClearState()
  {
   ArrayResize(g_pm_tracks, 0);
   g_pm_tracks_rev++;
   g_pm_atr_symbol   = "";
   g_pm_atr_tf       = TF_CURRENT;
   g_pm_atr_period   = 0;
   g_pm_atr_bar_time = 0;
   g_pm_atr_val      = 0.0;
   PM_ResetForcedBackoff();
  }

inline void PM_ExecuteForcedWithBackoff(const string symbol,
                                        const ExitReason reason,
                                        const string note,
                                        const datetime clock_now)
  {
   if(clock_now > 0 && g_pm_force_next_try > 0 && clock_now < g_pm_force_next_try)
      return;
   PM_ExecuteForcedExit(symbol, reason, note);
   if(Exec_HasOpenExposure(symbol))
     {
      g_pm_force_next_try    = clock_now + g_pm_force_backoff_sec;
      g_pm_force_backoff_sec = MathMin(30, g_pm_force_backoff_sec * 2);
     }
   else
     {
      PM_ResetForcedBackoff();
     }
  }

// Deterministic waterfall: Forced Exit -> Pending TTL -> (valid quote) Bracket Re-Arm -> Strategy Exit/Reverse -> BE & Trail.
inline bool PM_Step(const string symbol,
                    const Timeframe tf,
                    const MarketSnapshot &mkt,
                    const datetime server_now,
                    const PMConfig &cfg,
                    PMStepResult &res)
  {
   res.Reset();
   if(symbol == "")
      return(false);

   const datetime clock_now = (server_now > 0 ? server_now : mkt.time);

   // Never send broker mutations or prune tracks while offline or trading is disabled.
   if(State_HasHealth((uint)HF_Disconnected | (uint)HF_TradeDisabled))
      return(false);

   // Only suppress forced close/cancel spam when broker explicitly reports session closed.
   const bool broker_closed = (mkt.meta.point > 0.0 && !mkt.broker_session_open);

   // 1. Forced exits always supersede everything else (check positions AND pending orders).
   if(State_IsKillActive())
     {
      if(!broker_closed)
        {
         if(Exec_HasOpenExposure(symbol))
            PM_ExecuteForcedWithBackoff(symbol, XR_Kill, State_KillReason(), clock_now);
         else
            PM_ResetForcedBackoff();
        }
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   if(cfg.flatten_on_session_end && mkt.data_valid && mkt.broker_session_open &&
      mkt.flatten_window_active && Exec_HasOpenExposure(symbol))
     {
      PM_ExecuteForcedWithBackoff(symbol, XR_SessionEnd, "SESSION_CLOSED", clock_now);
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   if(mkt.data_valid && mkt.broker_session_open &&
      mkt.expiry_flatten_active && Exec_HasOpenExposure(symbol))
     {
      PM_ExecuteForcedWithBackoff(symbol, XR_ContractExpiry, "CONTRACT_EXPIRING", clock_now);
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   if(State_HasHealth((uint)HF_ErrorStorm) && Exec_HasOpenExposure(symbol))
     {
      if(!broker_closed)
         PM_ExecuteForcedWithBackoff(symbol, XR_ErrorStorm, "ERROR_STORM", clock_now);
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   PM_ResetForcedBackoff();

   // 2. Pending order TTL housekeeping (uses server_now so quiet/stale symbols still expire orders).
   res.cancels_executed = PM_CancelStaleOrders(symbol, clock_now, cfg.default_pending_ttl_sec);
   if(res.cancels_executed > 0)
     {
      res.worked = true;
      ReconcileReport rep;
      Exec_Reconcile(rep);
     }

   // Skip quote-dependent position actions on invalid/stale snapshots to avoid false re-arm/exit decisions.
   if(!mkt.data_valid || mkt.bid <= 0.0 || mkt.ask <= 0.0 || mkt.meta.point <= 0.0)
     {
      PM_PruneTracks();
      return(res.worked);
     }

   PositionInfo positions[];
   const int np = Exec_GetCachedPositions(symbol, positions);
   PM_PruneTracks();

   if(np <= 0)
      return(res.worked);

   double atr_value = 0.0;
   if(cfg.trail.mode == PM_TRAIL_ATR && cfg.trail_atr_period > 0)
      atr_value = PM_GetCachedATR(symbol, tf, cfg.trail_atr_period);

   for(int i = 0; i < np; ++i)
     {
      PositionInfo pos = positions[i];
      bool skip_trail = false;

      // 3. Deferred bracket re-arming (still allow Strategy Exits below if re-arm is waiting).
      if(pos.bracket_deferred)
        {
         if(State_IsKillActive())
           {
            if(!broker_closed)
               PM_ExecuteForcedExit(symbol, XR_Kill, "KILL_DURING_REARM");
            res.worked = true;
            break;
           }
         bool emergency_closed = false;
         RetInfo rearm_ret = PM_RearmBrackets(pos, mkt, clock_now,
                                              cfg.max_bracket_retries,
                                              cfg.rearm_interval_sec,
                                              emergency_closed);
         res.worked = true;
         if(emergency_closed)
           {
            if(rearm_ret.code == RC_OK)
               res.exits_executed++;
            else if(rearm_ret.code != RC_SKIPPED)
               State_RecordError(rearm_ret);
            ReconcileReport rep;
            Exec_Reconcile(rep);
            continue;
           }
         if(rearm_ret.code == RC_OK)
           {
            res.rearms_executed++;
            ReconcileReport rep;
            Exec_Reconcile(rep);
            pos.bracket_deferred = false;
           }
         else
           {
            if(rearm_ret.code != RC_SKIPPED && rearm_ret.code != RC_KILL_ACTIVE)
               State_RecordError(rearm_ret);
            skip_trail = true;
           }
        }

      // 4. Strategy exit / reverse advice (takes precedence over trailing and still runs while bracket waits).
      ExitAdvice adv;
      if(Signals_AdviseExit(pos, tf, mkt, adv) && adv.exit_now)
        {
         PM_ProcessStrategyExit(pos, adv, mkt, cfg.allow_hedging, res);
         continue;
        }

      if(skip_trail)
         continue;

      // 5. Break-even & trailing stop update.
      if(State_IsKillActive())
        {
         if(!broker_closed)
            PM_ExecuteForcedExit(symbol, XR_Kill, "KILL_DURING_TRAIL");
         res.worked = true;
         break;
        }

      const int t_idx = PM_GetOrCreateTrackIndex(pos);
      PMTrailDecision dec = PM_ComputeNextSL(pos, mkt, atr_value, cfg.trail, g_pm_tracks[t_idx], clock_now);
      if(dec.should_modify)
        {
         RetInfo mod_ret = Exec_AttachOrModify(pos.ticket, pos.symbol, dec.new_sl, dec.new_tp);
         if(mod_ret.code == RC_OK)
           {
            g_pm_tracks[t_idx].last_skip_reason = PM_SKIP_NONE;
            PM_RecordModify(g_pm_tracks[t_idx], clock_now, dec.is_be_move);
            g_pm_tracks_rev++;
            res.trails_executed++;
            res.worked = true;
            State_RecordSuccess();
            Kernel_Log("PM_TRAIL_MOVE", StringFormat("sym=%s ticket=%llu old_sl=%.5f new_sl=%.5f",
                       pos.symbol, pos.ticket, pos.sl, dec.new_sl));
            ReconcileReport rep;
            Exec_Reconcile(rep);
           }
         else if(mod_ret.code != RC_SKIPPED && mod_ret.code != RC_KILL_ACTIVE)
           {
            State_RecordError(mod_ret);
           }
        }
      else if(dec.skip_reason == PM_SKIP_SPREAD ||
              dec.skip_reason == PM_SKIP_THROTTLE ||
              dec.skip_reason == PM_SKIP_RATE_LIMIT ||
              dec.skip_reason == PM_SKIP_FREEZE ||
              dec.skip_reason == PM_SKIP_MIN_MOVE ||
              dec.skip_reason == PM_SKIP_STOP_LEVEL)
        {
         if(g_pm_tracks[t_idx].last_skip_reason != dec.skip_reason)
           {
            g_pm_tracks[t_idx].last_skip_reason = dec.skip_reason;
            Kernel_Log("PM_TRAIL_SKIP", StringFormat("sym=%s ticket=%llu reason=%s",
                       pos.symbol, pos.ticket, PM_SkipToString(dec.skip_reason)));
           }
        }
     }

   return(res.worked);
  }

#endif // POSITIONMANAGER_MQH
