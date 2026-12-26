//+------------------------------------------------------------------+
//| PM.TradeLifecycle.mqh                                            |
//| Pure trailing/BE guardrail engine, bracket re-arm, TTL cancel    |
//+------------------------------------------------------------------+
#ifndef PM_TRADELIFECYCLE_MQH
#define PM_TRADELIFECYCLE_MQH

#include "PM.types.mqh"
#include "../Execution/Execution.types.mqh"
#include "../Execution/Execution.brackets.mqh"
#include "../Execution/Execution.reconcile.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../State/StateManager.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.logger.mqh"

inline void PM_RecordModify(PMPositionTrack &track,
                            const datetime now,
                            const bool mark_be = false)
  {
   track.last_modify_time = now;
   if(now > 0)
     {
      if(track.mod_window_start == 0 || now < track.mod_window_start ||
         ((long)now - (long)track.mod_window_start) >= 60)
        {
         track.mod_window_start    = now;
         track.mod_count_in_window = 1;
        }
      else
        {
         track.mod_count_in_window++;
        }
     }
   if(mark_be)
      track.be_applied = true;
  }

// Pure trailing & BE decision engine (const track; caller calls PM_RecordModify on RC_OK).
inline PMTrailDecision PM_ComputeNextSL(const PositionInfo &pos,
                                        const MarketSnapshot &mkt,
                                        const double atr_value,
                                        const PMTrailConfig &cfg,
                                        const PMPositionTrack &track,
                                        const datetime now)
  {
   PMTrailDecision dec;
   dec.new_tp = pos.tp;

   if(cfg.mode == PM_TRAIL_NONE)
     {
      dec.skip_reason = PM_SKIP_DISABLED;
      return(dec);
     }

   if(!TSB::IsFinite(mkt.meta.point) || mkt.meta.point <= 0.0 ||
      !TSB::IsFinite(mkt.bid) || mkt.bid <= 0.0 ||
      !TSB::IsFinite(mkt.ask) || mkt.ask <= 0.0 ||
      !TSB::IsFinite(pos.open_price) || pos.open_price <= 0.0)
     {
      dec.skip_reason = PM_SKIP_INVALID_DATA;
      return(dec);
     }

   const double eff_spread = (mkt.spread_units > 0.0 ? mkt.spread_units : mkt.spread_pts);
   if(cfg.max_spread_pts > 0.0 && eff_spread > cfg.max_spread_pts)
     {
      dec.skip_reason = PM_SKIP_SPREAD;
      return(dec);
     }

   if(now > 0 && track.last_modify_time > 0)
     {
      const long max_future_throttle = (long)MathMax(60, cfg.modify_throttle_sec);
      const bool in_future_window = ((long)now < (long)track.last_modify_time &&
                                     ((long)track.last_modify_time - (long)now) <= max_future_throttle);
      if(in_future_window ||
         (cfg.modify_throttle_sec > 0 && (long)now >= (long)track.last_modify_time &&
          ((long)now - (long)track.last_modify_time) < (long)cfg.modify_throttle_sec))
        {
         dec.skip_reason = PM_SKIP_THROTTLE;
         return(dec);
        }
     }

   if(cfg.max_mod_per_min > 0 && now > 0 && track.mod_window_start > 0 &&
      now >= track.mod_window_start &&
      ((long)now - (long)track.mod_window_start) < 60 &&
      track.mod_count_in_window >= cfg.max_mod_per_min)
     {
      dec.skip_reason = PM_SKIP_RATE_LIMIT;
      return(dec);
     }

   // V464-18: Trailing modifies SL only; unchanged TP should not freeze-block tightening SL.
   if(!Exec_ValidateModifyFreeze(pos.is_long, pos.sl, pos.tp, mkt, false))
     {
      dec.skip_reason = PM_SKIP_FREEZE;
      return(dec);
     }

   const double dist_unit = TSB::DistanceUnit(mkt.meta, cfg.distance_unit);
   const double mid_px    = 0.5 * (mkt.bid + mkt.ask);
   const double last_band = MathMax(MathAbs(mkt.ask - mkt.bid), mkt.meta.point * 100.0) * 10.0;
   const bool   last_sane = (cfg.trigger_price_mode == TPM_LastOrBidAsk &&
                             TSB::IsFinite(mkt.last) && mkt.last > 0.0 &&
                             MathAbs(mkt.last - mid_px) <= last_band);
   const double ref_px    = (last_sane ? mkt.last : (pos.is_long ? mkt.bid : mkt.ask));

   double best_sl      = 0.0;
   bool   has_cand     = false;
   bool   be_triggered = false;

   // Break-even hop at +R (available in all enabled trailing modes).
   if(cfg.be_trigger_r > 0.0 && track.initial_risk_dist > 0.0)
     {
      const double gain = pos.is_long ? (ref_px - pos.open_price) : (pos.open_price - ref_px);
      if((gain + 1e-12) >= (cfg.be_trigger_r * track.initial_risk_dist))
        {
         const double buf = MathMax(0.0, cfg.be_buffer_pts) * dist_unit;
         best_sl      = pos.is_long ? (pos.open_price + buf) : (pos.open_price - buf);
         has_cand     = (best_sl > 0.0);
         be_triggered = has_cand;
        }
     }

   // Trailing distance candidate.
   double trail_sl = 0.0;
   if(cfg.mode == PM_TRAIL_FIXED && cfg.fixed_pts > 0.0)
     {
      trail_sl = pos.is_long
                 ? (ref_px - cfg.fixed_pts * dist_unit)
                 : (ref_px + cfg.fixed_pts * dist_unit);
     }
   else if(cfg.mode == PM_TRAIL_ATR && atr_value > 0.0 && cfg.atr_mult > 0.0)
     {
      trail_sl = pos.is_long
                 ? (ref_px - atr_value * cfg.atr_mult)
                 : (ref_px + atr_value * cfg.atr_mult);
     }
   else if(cfg.mode == PM_TRAIL_PERCENT && cfg.percent > 0.0)
     {
      trail_sl = pos.is_long
                 ? (ref_px * (1.0 - cfg.percent * 0.01))
                 : (ref_px * (1.0 + cfg.percent * 0.01));
     }

   bool is_be_hop = (be_triggered && !track.be_applied);
   if(trail_sl > 0.0)
     {
      if(!has_cand)
        {
         best_sl   = trail_sl;
         has_cand  = true;
         is_be_hop = false;
        }
      else
        {
         const bool trail_tighter = pos.is_long ? (trail_sl > best_sl) : (trail_sl < best_sl);
         if(trail_tighter)
            best_sl = trail_sl;
        }
     }

   if(!has_cand)
     {
      dec.skip_reason = (cfg.mode == PM_TRAIL_BE_ONLY ? PM_SKIP_NOT_TIGHTER : PM_SKIP_INVALID_DATA);
      return(dec);
     }

   const double norm_sl = TSB::NormalizePrice(best_sl, mkt.meta.tick_size, mkt.meta.digits);
   if(norm_sl <= 0.0)
     {
      dec.skip_reason = PM_SKIP_INVALID_DATA;
      return(dec);
     }

   // Tighten-only rule.
   if(pos.sl > 0.0)
     {
      if(pos.is_long && norm_sl <= (pos.sl + 1e-12))
        {
         dec.skip_reason = PM_SKIP_NOT_TIGHTER;
         return(dec);
        }
      if(!pos.is_long && norm_sl >= (pos.sl - 1e-12))
        {
         dec.skip_reason = PM_SKIP_NOT_TIGHTER;
         return(dec);
        }

      // Exempt the initial break-even hop from min_move_pts so small-R trades still lock BE.
      if(!is_be_hop)
        {
         const double move_units = (dist_unit > 0.0 ? MathAbs(norm_sl - pos.sl) / dist_unit : 0.0);
         if(cfg.min_move_pts > 0.0 && (move_units + 1e-6) < cfg.min_move_pts)
           {
            dec.skip_reason = PM_SKIP_MIN_MOVE;
            return(dec);
           }
        }
     }

   // StopLevel distance safety against live quote for both new SL and existing TP.
   if(!Exec_CanAttachBracket(pos.is_long, norm_sl, pos.tp, mkt))
     {
      dec.skip_reason = PM_SKIP_STOP_LEVEL;
      return(dec);
     }

   dec.should_modify = true;
   dec.is_be_move    = is_be_hop;
   dec.new_sl        = norm_sl;
   dec.new_tp        = pos.tp;
   dec.skip_reason   = PM_SKIP_NONE;
   return(dec);
  }

inline RetInfo PM_RearmEmergencyClose(const ulong ticket,
                                      const string sym,
                                      const int fails,
                                      bool &emergency_closed,
                                      const string reason = "BRACKET_REARM_EXHAUSTED")
  {
   emergency_closed = true;
   Kernel_Log("PM_EMERGENCY_EXIT", StringFormat("sym=%s ticket=%llu fails=%d reason=%s",
              sym, ticket, fails, reason));
   RetInfo close_ret = Exec_ClosePosition(ticket, sym);
   if(close_ret.code == RC_OK)
      State_RecordExit(0.0);
   return(close_ret);
  }

// Throttled deferred-bracket re-arming; StopLevel waits return RC_SKIPPED (never trip ErrorStorm).
inline bool PM_ConfirmBracketViaReconcile(const ulong ticket,
                                          const ulong pkey,
                                          const string sym,
                                          const bool tp_dropped_in_profit,
                                          const double sl,
                                          const datetime now,
                                          const bool sl_only_mode,
                                          double &applied_sl,
                                          RetInfo &out_ret)
  {
   const int didx_before = (sl_only_mode ? Exec_FindDeferredIndex(ticket, pkey, sym) : -1);
   const bool had_desired_tp_before = (didx_before >= 0 && g_oms_deferred[didx_before].desired_tp > 0.0);
   // V466-09: Only fail confirmation when broker read itself failed (rep.error_count > 0),
   // never due to an unrelated unhealed row on another position/order.
   ReconcileReport rep;
   Exec_Reconcile(rep);
   if(rep.error_count > 0)
      return(false);
   PositionInfo live[];
   const int nl = Exec_GetCachedPositions(sym, live);
   bool still_open = false;
   bool matched    = false;
   for(int k = 0; k < nl; ++k)
     {
      if(live[k].ticket == ticket || TSB::PositionKey(live[k]) == pkey)
        {
         still_open = true;
         SymbolMeta pm_meta;
         const bool has_pm_meta = (Market_GetCachedMeta(sym, now, pm_meta) || Platform_GetSymbolMeta(sym, pm_meta));
         const double lvl_tol = (has_pm_meta
                                 ? MathMax(1e-8, (pm_meta.tick_size > 0.0 ? pm_meta.tick_size : pm_meta.point) * 0.5)
                                 : 1e-8);
         if(sl_only_mode)
           {
            if(live[k].sl > 0.0)
               applied_sl = live[k].sl;
            const bool sl_eq = (sl <= 0.0 || (live[k].sl > 0.0 && MathAbs(live[k].sl - sl) <= lvl_tol));
            matched = (sl_eq && (!live[k].bracket_deferred || (sl > 0.0 && live[k].sl > 0.0)));
           }
         else
           {
            const bool sl_eq = (sl <= 0.0 || (live[k].sl > 0.0 && MathAbs(live[k].sl - sl) <= lvl_tol));
            matched = ((sl_eq && !live[k].bracket_deferred) ||
                       (tp_dropped_in_profit && sl > 0.0 && MathAbs(live[k].sl - sl) <= lvl_tol && live[k].tp <= 0.0));
           }
         break;
        }
     }
   if(!still_open || matched)
     {
      bool keep_tp_deferred = false;
      if(still_open && sl_only_mode)
        {
         const int didx_sl = Exec_FindDeferredIndex(ticket, pkey, sym);
         if((didx_sl >= 0 && g_oms_deferred[didx_sl].desired_tp > 0.0) || had_desired_tp_before)
           {
            bool has_live_tp = false;
            for(int k2 = 0; k2 < nl; ++k2)
              {
               if(live[k2].ticket == ticket || TSB::PositionKey(live[k2]) == pkey)
                 {
                  has_live_tp = (live[k2].tp > 0.0);
                  break;
                 }
              }
            if(!has_live_tp)
               keep_tp_deferred = true;
           }
        }
      if(keep_tp_deferred)
        {
         Exec_SyncCachedSL(pkey, (applied_sl > 0.0 ? applied_sl : sl));
         const int didx_u = Exec_FindDeferredIndex(ticket, pkey, sym);
         if(didx_u >= 0)
           {
            g_oms_deferred[didx_u].sl_at_defer = (applied_sl > 0.0 ? applied_sl : sl);
            g_oms_deferred_rev++;
           }
        }
      else
         Exec_UpdateBracketRearmState(ticket, true, (sl_only_mode ? applied_sl : 0.0), 0.0, now, true, pkey);
      out_ret = RetOk(still_open ? "BRACKET_ALREADY_SET" : "POSITION_ALREADY_CLOSED");
      return(true);
     }
   return(false);
  }

static ulong    g_pm_rearm_zero_ms_keys[16] = {0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static datetime g_pm_rearm_zero_ms_ts[16]   = {0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};

inline void PM_ResetRearmZeroMsState()
  {
   for(int i = 0; i < 16; ++i)
     {
      g_pm_rearm_zero_ms_keys[i] = 0;
      g_pm_rearm_zero_ms_ts[i]   = 0;
     }
  }

inline RetInfo PM_RearmBrackets(const PositionInfo &pos,
                                const MarketSnapshot &mkt,
                                const datetime now,
                                const int max_retries,
                                const int rearm_interval_sec,
                                bool &emergency_closed)
  {
   emergency_closed = false;
   if(!pos.bracket_deferred)
      return(RetOk("NOT_DEFERRED"));

   if(rearm_interval_sec > 0 && pos.last_rearm_time > 0 && now > 0)
     {
      if(now > pos.last_rearm_time && ((long)now - (long)pos.last_rearm_time) < (long)rearm_interval_sec)
         return(RetMake(RC_SKIPPED, 0, "REARM_THROTTLED"));
      if(now == pos.last_rearm_time)
        {
         const ulong now_ms = Platform_GetTickCountMs();
         if(pos.last_rearm_ms == 0)
           {
            const ulong zkey = TSB::PositionKey(pos);
            int zidx = -1;
            int free_slot = -1;
            int oldest_slot = 0;
            for(int zi = 0; zi < 16; ++zi)
              {
               if(g_pm_rearm_zero_ms_keys[zi] == zkey)
                 {
                  zidx = zi;
                  break;
                 }
               if(g_pm_rearm_zero_ms_keys[zi] == 0 && free_slot < 0)
                  free_slot = zi;
               if(g_pm_rearm_zero_ms_ts[zi] < g_pm_rearm_zero_ms_ts[oldest_slot])
                  oldest_slot = zi;
              }
            if(zidx < 0 || g_pm_rearm_zero_ms_ts[zidx] != now)
              {
               const int slot = (zidx >= 0 ? zidx : (free_slot >= 0 ? free_slot : oldest_slot));
               g_pm_rearm_zero_ms_keys[slot] = zkey;
               g_pm_rearm_zero_ms_ts[slot]   = now;
               return(RetMake(RC_SKIPPED, 0, "REARM_THROTTLED"));
              }
            // Second consecutive tick at identical server_time with last_rearm_ms==0: allow through to populate last_rearm_ms / advance fuse.
           }
         else if(now_ms >= pos.last_rearm_ms && (now_ms - pos.last_rearm_ms) < (ulong)rearm_interval_sec * 1000)
           {
            return(RetMake(RC_SKIPPED, 0, "REARM_THROTTLED"));
           }
        }
     }

   // Snapshot fields before mutating OMS cache to avoid reference-aliasing double counts.
   const ulong  ticket        = pos.ticket;
   const ulong  pkey          = TSB::PositionKey(pos);
   const string sym           = pos.symbol;
   const int    next_failures = pos.bracket_rearm_failures + 1;
   const int    limit         = (max_retries > 0 ? max_retries : 3);

   const long max_wait_sec = (long)MathMax(300, limit * MathMax(10, rearm_interval_sec) * 10);
   const bool clock_frozen_or_bad = (pos.defer_created_time <= 0 || now <= 0 ||
                                     now < pos.defer_created_time ||
                                     (pos.last_rearm_time > 0 && now <= pos.last_rearm_time));
   const bool naked_wait_expired = (pos.sl <= 0.0 &&
                                    ((pos.defer_created_time > 0 && now > pos.defer_created_time &&
                                      ((long)now - (long)pos.defer_created_time) >= max_wait_sec) ||
                                     ((clock_frozen_or_bad || now <= pos.defer_created_time) && next_failures >= limit * 3)));
   if(!mkt.data_valid || !TSB::IsFinite(mkt.bid) || !TSB::IsFinite(mkt.ask) ||
      mkt.bid <= 0.0 || mkt.ask <= 0.0 || !TSB::IsFinite(mkt.meta.point) || mkt.meta.point <= 0.0)
     {
      const bool count_clockless = (clock_frozen_or_bad || now <= pos.defer_created_time);
      Exec_UpdateBracketRearmState(pos.ticket, false, 0.0, pos.tp, now, count_clockless, pos.position_id);
      if(naked_wait_expired)
         return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed, "BRACKET_REARM_BAD_QUOTE_TIMEOUT"));
      return(RetMake(RC_SKIPPED, 0, "BRACKET_REARM_BAD_QUOTE"));
     }

   double sl = pos.desired_sl;
   double tp = pos.desired_tp;
   bool   tp_dropped_in_profit = false;
   BracketCheckResult bchk = Exec_CheckBracketGeometry(pos.is_long, sl, tp, mkt);

   // Immediate emergency close if price already breached the intended SL while bracket was deferred.
   if(bchk == BRK_CHK_INVALID)
     {
      const bool sl_breached = (sl > 0.0 && ((pos.is_long && mkt.bid <= sl) || (!pos.is_long && mkt.ask >= sl)));
      if(sl_breached)
         return(PM_RearmEmergencyClose(ticket, sym, pos.bracket_rearm_failures, emergency_closed, "BRACKET_SL_BREACHED"));
      // If only TP was surpassed in profit, attach SL-only to protect the winning position.
      if(sl > 0.0 && tp > 0.0)
        {
         const BracketCheckResult sl_only_chk = Exec_CheckBracketGeometry(pos.is_long, sl, 0.0, mkt);
         if(sl_only_chk == BRK_CHK_OK || sl_only_chk == BRK_CHK_DEFER)
           {
            tp                   = 0.0;
            tp_dropped_in_profit = true;
            bchk                 = sl_only_chk;
           }
        }
      else if(sl <= 0.0 && tp > 0.0 && pos.sl > 0.0)
        {
         Exec_UpdateBracketRearmState(pos.ticket, true, pos.sl, 0.0, now, true, pos.position_id);
         return(RetOk("BRACKET_TP_SURPASSED"));
        }
      else if(sl <= 0.0 && tp > 0.0 && pos.sl <= 0.0)
        {
         return(PM_RearmEmergencyClose(ticket, sym, pos.bracket_rearm_failures, emergency_closed, "BRACKET_TP_SURPASSED_NAKED"));
        }
     }

   if(bchk == BRK_CHK_OK)
     {
      if(tp_dropped_in_profit && sl > 0.0 && MathAbs(pos.sl - sl) <= 1e-8 && pos.tp <= 0.0)
        {
         Exec_UpdateBracketRearmState(pos.ticket, true, sl, 0.0, now, true, pos.position_id);
         return(RetOk("BRACKET_SL_ALREADY_SET"));
        }

      if(!Exec_ValidateModifyFreeze(pos.is_long, pos.sl, pos.tp, mkt))
        {
         Exec_UpdateBracketRearmState(pos.ticket, false, 0.0, pos.tp, now, false, pos.position_id);
         if(naked_wait_expired)
            return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed, "BRACKET_REARM_FROZEN_TIMEOUT"));
         return(RetMake(RC_SKIPPED, 0, "BRACKET_REARM_FROZEN"));
        }

      double eff_sl = (sl > 0.0 ? sl : pos.sl);
      // P1-EX3: Never widen an existing protective SL during deferred re-arm (e.g. manual tighten / in-profit BE).
      if(pos.sl > 0.0 && eff_sl > 0.0)
        {
         const bool would_widen = (pos.is_long ? (eff_sl < pos.sl - 1e-9) : (eff_sl > pos.sl + 1e-9));
         if(would_widen)
           {
            eff_sl = pos.sl;
            const bool quote_protective = (pos.is_long ? (mkt.bid > 0.0 && pos.sl < mkt.bid)
                                                       : (mkt.ask > 0.0 && pos.sl > mkt.ask));
            if(quote_protective)
              {
               const int didx_sl = Exec_FindDeferredIndex(ticket, pkey, pos.symbol);
               if(didx_sl >= 0 && MathAbs(g_oms_deferred[didx_sl].desired_sl - pos.sl) > 1e-8)
                 {
                  g_oms_deferred[didx_sl].desired_sl = pos.sl;
                  g_oms_deferred_rev++;
                 }
              }
           }
        }
      // P1-EX3 / V462-23: Preserve externally modified broker TP, otherwise apply desired_tp.
      const double tp_tol = MathMax(1e-8, (mkt.meta.tick_size > 0.0 ? mkt.meta.tick_size : mkt.meta.point) * 0.5);
      const bool tp_ext_changed = (pos.tp > 0.0 && MathAbs(pos.tp - pos.tp_at_defer) > tp_tol);
      const double eff_tp = (tp_dropped_in_profit ? 0.0 : (tp_ext_changed ? pos.tp : (tp > 0.0 ? tp : pos.tp)));
      const bool   is_sl_protect = (pos.sl <= 0.0 && eff_sl > 0.0);
      const double call_tp       = (State_IsKillActive() && is_sl_protect ? pos.tp : eff_tp);
      RetInfo mod = Exec_AttachOrModify(ticket, sym, eff_sl, call_tp, is_sl_protect);
      if(mod.code == RC_OK)
        {
         double dummy_v = 0.0;
         RetInfo verified_ret;
         if(PM_ConfirmBracketViaReconcile(ticket, pkey, sym, tp_dropped_in_profit, eff_sl, now, false, dummy_v, verified_ret))
           {
            Kernel_Log("PM_REARM_BRACKETS", StringFormat("sym=%s ticket=%llu sl=%.5f tp=%.5f",
                       sym, ticket, eff_sl, call_tp));
            return(mod);
           }
         Exec_UpdateBracketRearmState(pos.ticket, false, eff_sl, call_tp, now, true, pos.position_id);
         Kernel_Log("PM_REARM_UNCONFIRMED", StringFormat("sym=%s ticket=%llu sl=%.5f tp=%.5f fails=%d",
                    sym, ticket, eff_sl, call_tp, next_failures));
         if(next_failures >= limit)
            return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed, "BRACKET_REARM_UNCONFIRMED"));
         return(RetMake(RC_RETRYABLE, 0, "BRACKET_UNCONFIRMED"));
        }
      if(mod.code == RC_SKIPPED)
        {
         double dummy_sl = 0.0;
         RetInfo confirmed;
         if(PM_ConfirmBracketViaReconcile(ticket, pkey, sym, tp_dropped_in_profit, eff_sl, now, false, dummy_sl, confirmed))
            return(confirmed);
        }
      if(mod.code == RC_KILL_ACTIVE)
         return(mod);

      Exec_UpdateBracketRearmState(pos.ticket, false, 0.0, 0.0, now, true, pos.position_id);
      if(next_failures >= limit)
         return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed));
      return(mod);
     }

   // P1-1: If SL alone is valid while TP is inside StopLevel, attach SL immediately to protect the position.
   double applied_sl = pos.sl;
   if(bchk == BRK_CHK_DEFER && sl > 0.0 && tp > 0.0 && pos.sl <= 0.0)
     {
      if(Exec_CheckBracketGeometry(pos.is_long, sl, 0.0, mkt) == BRK_CHK_OK &&
         Exec_ValidateModifyFreeze(pos.is_long, pos.sl, pos.tp, mkt, false))
        {
         RetInfo sl_mod = Exec_AttachOrModify(ticket, sym, sl, pos.tp, true);
         if(sl_mod.code == RC_OK)
           {
            const int didx_pre = Exec_FindDeferredIndex(ticket, pkey, pos.symbol);
            const double prev_sl_at_defer = (didx_pre >= 0 ? g_oms_deferred[didx_pre].sl_at_defer : 0.0);
            if(didx_pre >= 0 && g_oms_deferred[didx_pre].desired_tp > 0.0)
              {
               g_oms_deferred[didx_pre].sl_at_defer = TSB::NormalizePrice(sl, mkt.meta.tick_size, mkt.meta.digits);
               g_oms_deferred_rev++;
              }
            RetInfo sl_ver;
            if(PM_ConfirmBracketViaReconcile(ticket, pkey, sym, false, sl, now, true, applied_sl, sl_ver))
              {
               Exec_SyncCachedSL(pkey, applied_sl > 0.0 ? applied_sl : sl);
               Kernel_Log("PM_REARM_SL_ONLY", StringFormat("sym=%s ticket=%llu sl=%.5f", sym, ticket, sl));
              }
            else
              {
               const int didx_post = Exec_FindDeferredIndex(ticket, pkey, pos.symbol);
               if(didx_post >= 0)
                  g_oms_deferred[didx_post].sl_at_defer = prev_sl_at_defer;
               Exec_UpdateBracketRearmState(pos.ticket, false, applied_sl, pos.tp, now, true, pos.position_id);
               if(next_failures >= limit)
                  return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed, "BRACKET_SL_ONLY_UNCONFIRMED"));
               return(RetMake(RC_RETRYABLE, 0, "BRACKET_SL_ONLY_UNCONFIRMED"));
              }
           }
         else if(sl_mod.code == RC_KILL_ACTIVE)
           {
            return(sl_mod);
           }
         else if(sl_mod.code == RC_SKIPPED &&
                 (sl_mod.reason == RR_NoChanges || sl_mod.reason == RR_PositionClosed))
           {
            RetInfo confirmed_sl;
            if(PM_ConfirmBracketViaReconcile(ticket, pkey, sym, false, sl, now, true, applied_sl, confirmed_sl))
               return(confirmed_sl);
           }
         else
           {
            Kernel_Log("PM_REARM_SL_ONLY_FAIL", StringFormat("sym=%s ticket=%llu rc=%s msg=%s",
                       sym, ticket, TSB::RCToString(sl_mod.code), sl_mod.msg));
            Exec_UpdateBracketRearmState(pos.ticket, false, applied_sl, pos.tp, now, true, pos.position_id);
            if(next_failures >= limit)
               return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed));
            return(sl_mod);
           }
        }
     }

   // P1-1: Legal StopLevel waits (BRK_CHK_DEFER) are NOT broker failures and must not trip emergency market flatten,
   // except advancing failure counter when server clock is missing/frozen/rolled back so naked_wait_expired still bounds exposure.
   if(bchk == BRK_CHK_DEFER)
     {
      const bool count_clockless = (applied_sl <= 0.0 && clock_frozen_or_bad);
      Exec_UpdateBracketRearmState(pos.ticket, false, applied_sl, pos.tp, now, count_clockless, pos.position_id);
      if(naked_wait_expired && applied_sl <= 0.0)
         return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed, "BRACKET_REARM_DEFER_TIMEOUT"));
      return(RetMake(RC_SKIPPED, 0, "BRACKET_REARM_PENDING"));
     }

   Exec_UpdateBracketRearmState(pos.ticket, false, 0.0, 0.0, now, true, pos.position_id);
   if(next_failures >= limit)
      return(PM_RearmEmergencyClose(ticket, sym, next_failures, emergency_closed));

   return(RetMake(RC_SKIPPED, 0, "BRACKET_REARM_PENDING"));
  }

static ulong    g_pm_ttl_fail_ord[16];
static datetime g_pm_ttl_fail_until[16];

inline void PM_ResetTTLCancelBackoff()
  {
   for(int i = 0; i < 16; ++i)
     {
      g_pm_ttl_fail_ord[i]   = 0;
      g_pm_ttl_fail_until[i] = 0;
     }
  }

inline bool PM_IsTTLCancelBackedOff(const ulong ticket, const datetime now)
  {
   if(ticket == 0 || now <= 0)
      return(false);
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_ttl_fail_ord[i] == ticket)
        {
         if(now < g_pm_ttl_fail_until[i] && ((long)g_pm_ttl_fail_until[i] - (long)now) <= 60)
            return(true);
         g_pm_ttl_fail_ord[i]   = 0;
         g_pm_ttl_fail_until[i] = 0;
         return(false);
        }
     }
   return(false);
  }

inline void PM_RecordTTLCancelBackoff(const ulong ticket, const datetime now, const int sec = 5)
  {
   if(ticket == 0 || now <= 0)
      return;
   int slot = -1;
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_ttl_fail_ord[i] == ticket)
        {
         slot = i;
         break;
        }
      if(slot < 0 && g_pm_ttl_fail_ord[i] == 0)
         slot = i;
     }
   if(slot < 0)
     {
      slot = 0;
      for(int i = 1; i < 16; ++i)
        {
         if(g_pm_ttl_fail_until[i] < g_pm_ttl_fail_until[slot])
            slot = i;
        }
     }
   g_pm_ttl_fail_ord[slot]   = ticket;
   g_pm_ttl_fail_until[slot] = now + sec;
  }

inline int PM_CancelStaleOrders(const string symbol,
                                const datetime server_now,
                                const int default_ttl_sec)
  {
   OrderInfo orders[];
   const int count = Exec_GetCachedOrders(symbol, orders);
   int cancelled = 0;

   for(int i = 0; i < count; ++i)
     {
      const bool expired_explicit = (orders[i].expiration > 0 && server_now >= orders[i].expiration);
      const bool expired_ttl = (orders[i].expiration == 0 && default_ttl_sec > 0 &&
                                orders[i].setup_time > 0 &&
                                ((long)server_now - (long)orders[i].setup_time) >= (long)default_ttl_sec);
      if(!expired_explicit && !expired_ttl)
         continue;
      if(PM_IsTTLCancelBackedOff(orders[i].ticket, server_now))
         continue;

      RetInfo cr = Exec_CancelOrder(orders[i].ticket);
      if(cr.code == RC_OK)
        {
         cancelled++;
         Kernel_Log("PM_TTL_CANCEL", StringFormat("sym=%s order=%llu", orders[i].symbol, orders[i].ticket));
        }
      else if(cr.code != RC_SKIPPED)
        {
         PM_RecordTTLCancelBackoff(orders[i].ticket, server_now, 5);
         Kernel_Log("PM_TTL_CANCEL_FAIL", StringFormat("sym=%s order=%llu rc=%s msg=%s",
                    orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code), cr.msg));
        }
     }

   return(cancelled);
  }

#endif // PM_TRADELIFECYCLE_MQH
