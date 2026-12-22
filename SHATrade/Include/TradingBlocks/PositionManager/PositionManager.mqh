//+------------------------------------------------------------------+
//| PositionManager.mqh                                              |
//| Exit-first per-symbol coordinator (zero direct broker calls)     |
//+------------------------------------------------------------------+
#ifndef POSITIONMANAGER_MQH
#define POSITIONMANAGER_MQH

#include "PM.types.mqh"
#include "PM.inputs.mqh"
#include "PM.TradeLifecycle.mqh"
#include "PM.ExitExecutor.mqh"
#include "../Execution/Execution.reconcile.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Portfolio/Portfolio.inputs.mqh"
#include "../Signals/ExitSignals.mqh"
#include "../State/State.inputs.mqh"
#include "../State/StateManager.mqh"
#include "../Kernel/Logger.mqh"
#include "../Shared/TSB.math.mqh"

static string          g_pm_locked_symbols[];
static PMPositionTrack g_pm_tracks[];

inline bool PM_AcquireLock(const string symbol)
  {
   const int n = ArraySize(g_pm_locked_symbols);
   for(int i = 0; i < n; ++i)
     {
      if(g_pm_locked_symbols[i] == symbol)
         return(false);
     }
   ArrayResize(g_pm_locked_symbols, n + 1);
   g_pm_locked_symbols[n] = symbol;
   return(true);
  }

inline void PM_ReleaseLock(const string symbol)
  {
   const int n = ArraySize(g_pm_locked_symbols);
   for(int i = 0; i < n; ++i)
     {
      if(g_pm_locked_symbols[i] == symbol)
        {
         for(int j = i; j < n - 1; ++j)
            g_pm_locked_symbols[j] = g_pm_locked_symbols[j + 1];
         ArrayResize(g_pm_locked_symbols, n - 1);
         return;
        }
     }
  }

inline bool PM_IsLossSideSL(const PositionSnapshot &pos)
  {
   if(pos.sl <= 0.0 || pos.open_price <= 0.0)
      return(false);
   return(pos.is_long ? (pos.sl < pos.open_price) : (pos.sl > pos.open_price));
  }

inline int PM_GetOrCreateTrackIndex(const PositionSnapshot &pos)
  {
   const int n = ArraySize(g_pm_tracks);
   for(int i = 0; i < n; ++i)
     {
      if(g_pm_tracks[i].ticket == pos.ticket)
        {
         if(g_pm_tracks[i].initial_risk_dist <= 0.0 && PM_IsLossSideSL(pos))
            g_pm_tracks[i].initial_risk_dist = MathAbs(pos.open_price - pos.sl);
         return(i);
        }
     }

   ArrayResize(g_pm_tracks, n + 1);
   g_pm_tracks[n] = PMPositionTrack();
   g_pm_tracks[n].ticket = pos.ticket;
   if(PM_IsLossSideSL(pos))
      g_pm_tracks[n].initial_risk_dist = MathAbs(pos.open_price - pos.sl);
   return(n);
  }

inline void PM_PruneTracks()
  {
   PositionSnapshot all_pos[];
   const int np = Exec_GetCachedPositions("", all_pos);
   const int nt = ArraySize(g_pm_tracks);
   int write = 0;

   for(int i = 0; i < nt; ++i)
     {
      bool alive = false;
      for(int j = 0; j < np; ++j)
        {
         if(all_pos[j].ticket == g_pm_tracks[i].ticket)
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
      ArrayResize(g_pm_tracks, write);
  }

inline void PM_ClearState()
  {
   ArrayResize(g_pm_locked_symbols, 0);
   ArrayResize(g_pm_tracks, 0);
  }

// Deterministic waterfall: Forced Exit -> Pending TTL -> Bracket Re-Arm -> Strategy Exit/Reverse -> BE & Trail.
inline bool PM_Step(const string symbol,
                    const ENUM_TIMEFRAMES tf,
                    const MarketSnapshot &mkt,
                    PMStepResult &res)
  {
   res = PMStepResult();
   if(symbol == "")
      return(false);

   if(!PM_AcquireLock(symbol))
      return(false);

   Telemetry st;
   State_Get(st);

   // 1. Forced exits always supersede everything else.
   if(st.kill_active)
     {
      PM_ExecuteForcedExit(symbol, XR_Kill, st.kill_reason);
      res.worked = true;
      PM_PruneTracks();
      PM_ReleaseLock(symbol);
      return(true);
     }
   if(INP_PMFlattenOnSessionEnd && !mkt.session_open && Exec_HasOpenPosition(symbol))
     {
      PM_ExecuteForcedExit(symbol, XR_SessionEnd, "SESSION_CLOSED");
      res.worked = true;
      PM_PruneTracks();
      PM_ReleaseLock(symbol);
      return(true);
     }
   if(State_HasHealth((uint)HF_ErrorStorm) && Exec_HasOpenPosition(symbol))
     {
      PM_ExecuteForcedExit(symbol, XR_ErrorStorm, "ERROR_STORM");
      res.worked = true;
      PM_PruneTracks();
      PM_ReleaseLock(symbol);
      return(true);
     }
   if(State_HasHealth((uint)HF_DailyDDReached) && INP_StateKillOnDailyDD && Exec_HasOpenPosition(symbol))
     {
      PM_ExecuteForcedExit(symbol, XR_DailyDD, "DAILY_DD_REACHED");
      res.worked = true;
      PM_PruneTracks();
      PM_ReleaseLock(symbol);
      return(true);
     }

   // 2. Pending order TTL housekeeping.
   res.cancels_executed = PM_CancelStaleOrders(symbol, mkt.time, INP_PMDefaultPendingTTLSec);
   if(res.cancels_executed > 0)
     {
      res.worked = true;
      ReconcileReport rep;
      Exec_Reconcile(rep);
     }

   PositionSnapshot positions[];
   const int np = Exec_GetCachedPositions(symbol, positions);
   PM_PruneTracks();

   if(np <= 0)
     {
      PM_ReleaseLock(symbol);
      return(res.worked);
     }

   const PMTrailConfig trail_cfg = PM_BuildTrailConfig();
   double atr_value = 0.0;
   if(trail_cfg.mode == PM_TRAIL_ATR && INP_PMTrailATRPeriod > 0)
     {
      MqlRates rates[];
      const int bars_need = INP_PMTrailATRPeriod * 3 + 10;
      if(Market_GetRates(symbol, tf, bars_need, rates))
         atr_value = TSB::CalcATR(rates, INP_PMTrailATRPeriod, 1);
     }

   for(int i = 0; i < np; ++i)
     {
      const PositionSnapshot pos = positions[i];

      // 3. Deferred bracket re-arming.
      if(pos.bracket_deferred)
        {
         if(State_IsKillActive())
           {
            PM_ExecuteForcedExit(symbol, XR_Kill, "KILL_DURING_REARM");
            res.worked = true;
            break;
           }
         bool emergency_closed = false;
         const RetInfo rearm_ret = PM_RearmBrackets(pos, mkt, INP_PMMaxBracketRetries, emergency_closed);
         res.worked = true;
         if(emergency_closed)
           {
            if(rearm_ret.code == RC_OK)
               res.exits_executed++;
            else if(rearm_ret.code != RC_SKIPPED)
               State_RecordError(rearm_ret);
           }
         else if(rearm_ret.code == RC_OK)
           {
            res.rearms_executed++;
           }
         else if(rearm_ret.code != RC_SKIPPED && rearm_ret.code != RC_KILL_ACTIVE)
           {
            State_RecordError(rearm_ret);
           }
         ReconcileReport rep;
         Exec_Reconcile(rep);
         continue;
        }

      // 4. Strategy exit / reverse advice (takes precedence over trailing).
      PositionContext pctx;
      pctx.ticket     = pos.ticket;
      pctx.symbol     = pos.symbol;
      pctx.is_long    = pos.is_long;
      pctx.volume     = pos.volume;
      pctx.open_price = pos.open_price;
      pctx.sl         = pos.sl;
      pctx.tp         = pos.tp;
      pctx.open_time  = pos.open_time;
      pctx.magic      = pos.magic;

      ExitAdvice adv;
      if(Signals_AdviseExit(pctx, tf, mkt, adv) && adv.exit_now)
        {
         PM_ProcessStrategyExit(pos, adv, mkt, INP_PortfolioAllowHedgingSymbol, res);
         continue;
        }

      // 5. Break-even & trailing stop update.
      if(State_IsKillActive())
        {
         PM_ExecuteForcedExit(symbol, XR_Kill, "KILL_DURING_TRAIL");
         res.worked = true;
         break;
        }

      static string last_trail_skip_key = "";
      const int t_idx = PM_GetOrCreateTrackIndex(pos);
      const PMTrailDecision dec = PM_ComputeNextSL(pos, mkt, atr_value, trail_cfg, g_pm_tracks[t_idx], mkt.time);
      if(dec.should_modify)
        {
         const RetInfo mod_ret = Exec_AttachOrModify(pos.ticket, pos.symbol, dec.new_sl, dec.new_tp);
         if(mod_ret.code == RC_OK)
           {
            last_trail_skip_key = "";
            const bool is_be = (trail_cfg.be_trigger_r > 0.0 && g_pm_tracks[t_idx].initial_risk_dist > 0.0 &&
                                (pos.is_long
                                 ? (mkt.bid - pos.open_price + 1e-12 >= trail_cfg.be_trigger_r * g_pm_tracks[t_idx].initial_risk_dist)
                                 : (pos.open_price - mkt.ask + 1e-12 >= trail_cfg.be_trigger_r * g_pm_tracks[t_idx].initial_risk_dist)));
            PM_RecordModify(g_pm_tracks[t_idx], mkt.time, is_be);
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
         const string skip_key = StringFormat("%s|%llu|%d", pos.symbol, pos.ticket, (int)dec.skip_reason);
         if(skip_key != last_trail_skip_key)
           {
            last_trail_skip_key = skip_key;
            Kernel_Log("PM_TRAIL_SKIP", StringFormat("sym=%s ticket=%llu reason=%s",
                       pos.symbol, pos.ticket, PM_SkipToString(dec.skip_reason)));
           }
        }
     }

   PM_ReleaseLock(symbol);
   return(res.worked);
  }

// Convenience overload matching Interfaces v1 signature.
inline bool PM_Step(const string symbol)
  {
   MarketSnapshot mkt;
   if(!Market_Snapshot(symbol, mkt))
      return(false);
   PMStepResult res;
   return(PM_Step(symbol, PERIOD_CURRENT, mkt, res));
  }

inline RetInfo PM_ForceExit(const string symbol, const ExitReason reason, const string note)
  {
   return(PM_ExecuteForcedExit(symbol, reason, note));
  }

inline bool PM_HasOpenPosition(const string symbol)
  {
   return(Exec_HasOpenPosition(symbol));
  }

#endif // POSITIONMANAGER_MQH
