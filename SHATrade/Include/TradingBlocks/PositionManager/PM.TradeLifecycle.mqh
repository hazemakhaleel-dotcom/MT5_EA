//+------------------------------------------------------------------+
//| PM.TradeLifecycle.mqh                                            |
//| Pure trailing/BE guardrail engine, bracket re-arm, TTL cancel    |
//+------------------------------------------------------------------+
#ifndef PM_TRADELIFECYCLE_MQH
#define PM_TRADELIFECYCLE_MQH

#include "PM.types.mqh"
#include "PM.inputs.mqh"
#include "../Execution/Execution.types.mqh"
#include "../Execution/Execution.brackets.mqh"
#include "../Execution/Execution.reconcile.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../State/StateManager.mqh"
#include "../Kernel/Logger.mqh"
#include "../Shared/TSB.math.mqh"

inline PMTrailConfig PM_BuildTrailConfig()
  {
   PMTrailConfig cfg;
   cfg.mode                = INP_PMTrailMode;
   cfg.be_trigger_r        = INP_PMBETriggerR;
   cfg.be_buffer_pts       = INP_PMBEBufferPts;
   cfg.fixed_pts           = INP_PMTrailFixedPts;
   cfg.atr_mult            = INP_PMTrailATRMult;
   cfg.percent             = INP_PMTrailPercent;
   cfg.min_move_pts        = (double)INP_PMMinMovePoints;
   cfg.modify_throttle_sec = INP_PMModifyThrottleSec;
   cfg.max_mod_per_min     = INP_PMMaxModPerMin;
   cfg.max_spread_pts      = INP_PMMaxSpreadForTrail;
   return(cfg);
  }

inline void PM_RecordModify(PMPositionTrack &track,
                            const datetime now,
                            const bool mark_be = false)
  {
   track.last_modify_time = now;
   if(track.mod_window_start == 0 || (now - track.mod_window_start) >= 60)
     {
      track.mod_window_start    = now;
      track.mod_count_in_window = 1;
     }
   else
     {
      track.mod_count_in_window++;
     }
   if(mark_be)
      track.be_applied = true;
  }

// Pure trailing & BE decision engine (does not mutate track; caller calls PM_RecordModify on RC_OK).
inline PMTrailDecision PM_ComputeNextSL(const PositionSnapshot &pos,
                                        const MarketSnapshot &mkt,
                                        const double atr_value,
                                        const PMTrailConfig &cfg,
                                        PMPositionTrack &track,
                                        const datetime now)
  {
   PMTrailDecision dec;
   dec.new_tp = pos.tp;

   if(cfg.mode == PM_TRAIL_NONE)
     {
      dec.skip_reason = PM_SKIP_DISABLED;
      dec.note = "TRAIL_DISABLED";
      return(dec);
     }

   if(mkt.meta.point <= 0.0 || mkt.bid <= 0.0 || mkt.ask <= 0.0 || pos.open_price <= 0.0)
     {
      dec.skip_reason = PM_SKIP_INVALID_DATA;
      dec.note = "INVALID_PRICE_DATA";
      return(dec);
     }

   if(cfg.max_spread_pts > 0.0 && mkt.spread_pts > cfg.max_spread_pts)
     {
      dec.skip_reason = PM_SKIP_SPREAD;
      dec.note = "SPREAD_TOO_WIDE";
      return(dec);
     }

   if(cfg.modify_throttle_sec > 0 && track.last_modify_time > 0 &&
      (now - track.last_modify_time) < cfg.modify_throttle_sec)
     {
      dec.skip_reason = PM_SKIP_THROTTLE;
      dec.note = "THROTTLED";
      return(dec);
     }

   if(cfg.max_mod_per_min > 0 && track.mod_window_start > 0 &&
      (now - track.mod_window_start) < 60 &&
      track.mod_count_in_window >= cfg.max_mod_per_min)
     {
      dec.skip_reason = PM_SKIP_RATE_LIMIT;
      dec.note = "RATE_LIMITED";
      return(dec);
     }

   if(!Exec_ValidateModifyFreeze(pos.is_long, pos.sl, pos.tp, mkt))
     {
      dec.skip_reason = PM_SKIP_FREEZE;
      dec.note = "FROZEN";
      return(dec);
     }

   double best_sl = 0.0;
   bool   has_cand = false;

   // Break-even hop at +R (available in all enabled trailing modes).
   if(cfg.be_trigger_r > 0.0 && track.initial_risk_dist > 0.0)
     {
      const double gain = pos.is_long ? (mkt.bid - pos.open_price) : (pos.open_price - mkt.ask);
      if((gain + 1e-12) >= (cfg.be_trigger_r * track.initial_risk_dist))
        {
         const double buf = MathMax(0.0, cfg.be_buffer_pts) * mkt.meta.point;
         best_sl  = pos.is_long ? (pos.open_price + buf) : (pos.open_price - buf);
         has_cand = (best_sl > 0.0);
        }
     }

   // Trailing distance candidate.
   double trail_sl = 0.0;
   if(cfg.mode == PM_TRAIL_FIXED && cfg.fixed_pts > 0.0)
     {
      trail_sl = pos.is_long
                 ? (mkt.bid - cfg.fixed_pts * mkt.meta.point)
                 : (mkt.ask + cfg.fixed_pts * mkt.meta.point);
     }
   else if(cfg.mode == PM_TRAIL_ATR && atr_value > 0.0 && cfg.atr_mult > 0.0)
     {
      trail_sl = pos.is_long
                 ? (mkt.bid - atr_value * cfg.atr_mult)
                 : (mkt.ask + atr_value * cfg.atr_mult);
     }
   else if(cfg.mode == PM_TRAIL_PERCENT && cfg.percent > 0.0)
     {
      trail_sl = pos.is_long
                 ? (mkt.bid * (1.0 - cfg.percent * 0.01))
                 : (mkt.ask * (1.0 + cfg.percent * 0.01));
     }

   if(trail_sl > 0.0)
     {
      if(!has_cand)
        {
         best_sl  = trail_sl;
         has_cand = true;
        }
      else
        {
         best_sl = pos.is_long ? MathMax(best_sl, trail_sl) : MathMin(best_sl, trail_sl);
        }
     }

   if(!has_cand)
     {
      dec.skip_reason = (cfg.mode == PM_TRAIL_BE_ONLY ? PM_SKIP_NOT_TIGHTER : PM_SKIP_INVALID_DATA);
      dec.note = (cfg.mode == PM_TRAIL_BE_ONLY ? "BE_NOT_REACHED" : "NO_CANDIDATE");
      return(dec);
     }

   const double norm_sl = TSB::NormalizePrice(best_sl, mkt.meta.tick_size, mkt.meta.digits);
   if(norm_sl <= 0.0)
     {
      dec.skip_reason = PM_SKIP_INVALID_DATA;
      dec.note = "NORMALIZED_SL_ZERO";
      return(dec);
     }

   // Tighten-only rule.
   if(pos.sl > 0.0)
     {
      if(pos.is_long && norm_sl <= (pos.sl + 1e-12))
        {
         dec.skip_reason = PM_SKIP_NOT_TIGHTER;
         dec.note = "NOT_TIGHTER_LONG";
         return(dec);
        }
      if(!pos.is_long && norm_sl >= (pos.sl - 1e-12))
        {
         dec.skip_reason = PM_SKIP_NOT_TIGHTER;
         dec.note = "NOT_TIGHTER_SHORT";
         return(dec);
        }

      const double move_pts = MathAbs(norm_sl - pos.sl) / mkt.meta.point;
      if(cfg.min_move_pts > 0.0 && (move_pts + 1e-6) < cfg.min_move_pts)
        {
         dec.skip_reason = PM_SKIP_MIN_MOVE;
         dec.note = "MIN_MOVE";
         return(dec);
        }
     }

   // StopLevel / FreezeLevel distance safety against live quote.
   const double min_stop_dist = (double)MathMax(mkt.meta.stop_level_pts, mkt.meta.freeze_level_pts) * mkt.meta.point;
   const double eps = mkt.meta.point * 1e-6;
   const double stop_dist = pos.is_long ? (mkt.bid - norm_sl) : (norm_sl - mkt.ask);
   if(stop_dist <= 0.0 || (stop_dist + eps) < min_stop_dist)
     {
      dec.skip_reason = PM_SKIP_STOP_LEVEL;
      dec.note = "STOP_LEVEL";
      return(dec);
     }

   dec.should_modify = true;
   dec.new_sl        = norm_sl;
   dec.new_tp        = pos.tp;
   dec.skip_reason   = PM_SKIP_NONE;
   dec.note          = "OK";
   return(dec);
  }

inline RetInfo PM_RearmBrackets(const PositionSnapshot &pos,
                                const MarketSnapshot &mkt,
                                const int max_retries,
                                bool &emergency_closed)
  {
   emergency_closed = false;
   if(!pos.bracket_deferred)
      return(RetOk("NOT_DEFERRED"));

   const double sl = pos.desired_sl;
   const double tp = pos.desired_tp;

   if(Exec_CanAttachBracket(pos.is_long, sl, tp, mkt))
     {
      const RetInfo mod = Exec_AttachOrModify(pos.ticket, pos.symbol, sl, tp);
      if(mod.code == RC_OK)
        {
         Exec_UpdateBracketRearmState(pos.ticket, true, sl, tp);
         Kernel_Log("PM_REARM_BRACKETS", StringFormat("sym=%s ticket=%llu sl=%.5f tp=%.5f",
                    pos.symbol, pos.ticket, sl, tp));
         return(mod);
        }
      if(mod.code == RC_SKIPPED)
        {
         // Broker reports NO_CHANGES or POSITION_CLOSED: reconcile via OMS instead of reading Adapter directly.
         ReconcileReport rep;
         Exec_Reconcile(rep);
         PositionSnapshot live[];
         const int nl = Exec_GetCachedPositions(pos.symbol, live);
         bool still_open = false;
         bool matched    = false;
         for(int k = 0; k < nl; ++k)
           {
            if(live[k].ticket == pos.ticket)
              {
               still_open = true;
               const bool sl_ok = (sl <= 0.0 || live[k].sl > 0.0);
               const bool tp_ok = (tp <= 0.0 || live[k].tp > 0.0);
               matched = (!live[k].bracket_deferred || (sl_ok && tp_ok));
               break;
              }
           }
         if(!still_open || matched)
           {
            Exec_UpdateBracketRearmState(pos.ticket, true, sl, tp);
            return(RetOk(still_open ? "BRACKET_ALREADY_SET" : "POSITION_ALREADY_CLOSED"));
           }
        }
      if(mod.code == RC_KILL_ACTIVE)
         return(mod);
     }

   Exec_UpdateBracketRearmState(pos.ticket, false, 0.0, 0.0);
   const int limit = (max_retries > 0 ? max_retries : 3);
   if((pos.bracket_rearm_failures + 1) >= limit)
     {
      emergency_closed = true;
      Kernel_Log("PM_EMERGENCY_EXIT", StringFormat("sym=%s ticket=%llu fails=%d reason=BRACKET_REARM_EXHAUSTED",
                 pos.symbol, pos.ticket, pos.bracket_rearm_failures + 1));
      const RetInfo close_ret = Exec_ClosePosition(pos.ticket, pos.symbol);
      if(close_ret.code == RC_OK)
         State_RecordExit(pos.symbol, XR_BracketEmergency, 0.0);
      return(close_ret);
     }

   return(RetMake(RC_RETRYABLE, 0, "BRACKET_REARM_PENDING"));
  }

// 3-argument compatibility overload.
inline RetInfo PM_RearmBrackets(const PositionSnapshot &pos,
                                const MarketSnapshot &mkt,
                                const int max_retries)
  {
   bool emergency_closed = false;
   return(PM_RearmBrackets(pos, mkt, max_retries, emergency_closed));
  }

inline int PM_CancelStaleOrders(const string symbol,
                                const datetime now,
                                const int default_ttl_sec)
  {
   OrderSnapshot orders[];
   const int count = Exec_GetCachedOrders(symbol, orders);
   int cancelled = 0;

   for(int i = 0; i < count; ++i)
     {
      const bool expired_explicit = (orders[i].expiration > 0 && now >= orders[i].expiration);
      const bool expired_ttl = (orders[i].expiration == 0 && default_ttl_sec > 0 &&
                                orders[i].setup_time > 0 &&
                                ((long)now - (long)orders[i].setup_time) >= (long)default_ttl_sec);
      if(!expired_explicit && !expired_ttl)
         continue;

      const RetInfo cr = Exec_CancelOrder(orders[i].ticket);
      if(cr.code == RC_OK)
        {
         cancelled++;
         Kernel_Log("PM_TTL_CANCEL", StringFormat("sym=%s order=%llu", orders[i].symbol, orders[i].ticket));
        }
      else if(cr.code != RC_SKIPPED)
        {
         State_RecordError(cr);
        }
     }

   return(cancelled);
  }

#endif // PM_TRADELIFECYCLE_MQH
