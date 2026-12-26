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
static string          g_pm_fb_syms[];
static datetime        g_pm_fb_next[];
static int             g_pm_fb_sec[];
static bool            g_pm_flatten_latched     = false;
static ExitReason      g_pm_flatten_reason      = XR_SessionEnd;
static string          g_pm_flatten_label       = "";
static string          g_pm_fl_syms[];
static ExitReason      g_pm_fl_reasons[];
static string          g_pm_fl_labels[];
static ulong           g_pm_naked_audit_keys[16];

inline int PM_FindFlattenLatchIdx(const string sym)
  {
   for(int i = 0; i < ArraySize(g_pm_fl_syms); ++i)
      if(g_pm_fl_syms[i] == sym)
         return(i);
   return(-1);
  }

inline bool PM_IsFlattenLatchedFor(const string sym, ExitReason &out_reason, string &out_label)
  {
   const int idx = PM_FindFlattenLatchIdx(sym);
   if(idx >= 0)
     {
      out_reason = g_pm_fl_reasons[idx];
      out_label  = g_pm_fl_labels[idx];
      return(true);
     }
   if(g_pm_flatten_latched && ArraySize(g_pm_fl_syms) == 0)
     {
      out_reason = g_pm_flatten_reason;
      out_label  = g_pm_flatten_label;
      return(true);
     }
   return(false);
  }

inline void PM_SetFlattenLatchFor(const string sym, const ExitReason reason, const string label)
  {
   int idx = PM_FindFlattenLatchIdx(sym);
   if(idx < 0)
     {
      idx = ArraySize(g_pm_fl_syms);
      ArrayResize(g_pm_fl_syms, idx + 1);
      ArrayResize(g_pm_fl_reasons, idx + 1);
      ArrayResize(g_pm_fl_labels, idx + 1);
      g_pm_fl_syms[idx] = sym;
      g_pm_tracks_rev++;
     }
   else if(g_pm_fl_reasons[idx] != reason || g_pm_fl_labels[idx] != label)
      g_pm_tracks_rev++;
   g_pm_fl_reasons[idx] = reason;
   g_pm_fl_labels[idx]  = label;
   g_pm_flatten_latched = true;
   g_pm_flatten_reason  = reason;
   g_pm_flatten_label   = label;
  }

inline void PM_ClearFlattenLatchFor(const string sym)
  {
   const int idx = PM_FindFlattenLatchIdx(sym);
   if(idx >= 0)
     {
      const int n = ArraySize(g_pm_fl_syms);
      for(int i = idx + 1; i < n; ++i)
        {
         g_pm_fl_syms[i - 1]    = g_pm_fl_syms[i];
         g_pm_fl_reasons[i - 1] = g_pm_fl_reasons[i];
         g_pm_fl_labels[i - 1]  = g_pm_fl_labels[i];
        }
      ArrayResize(g_pm_fl_syms, n - 1);
      ArrayResize(g_pm_fl_reasons, n - 1);
      ArrayResize(g_pm_fl_labels, n - 1);
      g_pm_tracks_rev++;
     }
   if(ArraySize(g_pm_fl_syms) == 0 && g_pm_flatten_latched)
     {
      g_pm_flatten_latched = false;
      g_pm_flatten_label   = "";
      g_pm_tracks_rev++;
     }
  }

inline ulong PM_TracksRev()
  {
   return(g_pm_tracks_rev);
  }

inline void PM_GetFlattenLatch(bool &latched, ExitReason &reason, string &label)
  {
   if(ArraySize(g_pm_fl_syms) > 0)
     {
      latched = true;
      reason  = g_pm_fl_reasons[0];
      label   = g_pm_fl_labels[0];
      return;
     }
   latched = g_pm_flatten_latched;
   reason  = g_pm_flatten_reason;
   label   = g_pm_flatten_label;
  }

inline int PM_GetFlattenLatchCount()
  {
   return(ArraySize(g_pm_fl_syms));
  }

inline bool PM_GetFlattenLatchAt(const int idx, string &sym, ExitReason &reason, string &label)
  {
   if(idx < 0 || idx >= ArraySize(g_pm_fl_syms))
      return(false);
   sym    = g_pm_fl_syms[idx];
   reason = g_pm_fl_reasons[idx];
   label  = g_pm_fl_labels[idx];
   return(true);
  }

inline void PM_RestoreFlattenLatchFor(const string sym, const ExitReason reason, const string label)
  {
   if(sym == "")
      return;
   PM_SetFlattenLatchFor(sym, reason, label);
  }

// Legacy single-symbol state-restore helper (v1 payloads); clears per-symbol latch map and restores global latch.
inline void PM_RestoreFlattenLatch(const bool latched, const ExitReason reason, const string label)
  {
   ArrayResize(g_pm_fl_syms, 0);
   ArrayResize(g_pm_fl_reasons, 0);
   ArrayResize(g_pm_fl_labels, 0);
   g_pm_flatten_latched = latched;
   g_pm_flatten_reason  = reason;
   g_pm_flatten_label   = label;
   g_pm_tracks_rev++;
  }

inline bool PM_HasNakedAuditKey(const ulong pkey)
  {
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_naked_audit_keys[i] == pkey)
         return(true);
     }
   return(false);
  }

inline void PM_RecordNakedAuditKey(const ulong pkey)
  {
   if(pkey == 0 || PM_HasNakedAuditKey(pkey))
      return;
   for(int i = 0; i < 16; ++i)
     {
      if(g_pm_naked_audit_keys[i] == 0)
        {
         g_pm_naked_audit_keys[i] = pkey;
         return;
        }
     }
   for(int i = 0; i < 15; ++i)
      g_pm_naked_audit_keys[i] = g_pm_naked_audit_keys[i + 1];
   g_pm_naked_audit_keys[15] = pkey;
  }

inline void PM_PruneNakedAuditKeys(const PositionInfo &positions[], const int np)
  {
   for(int i = 0; i < 16; ++i)
     {
      const ulong k = g_pm_naked_audit_keys[i];
      if(k == 0)
         continue;
      bool alive = false;
      for(int j = 0; j < np; ++j)
        {
         if(TSB::PositionKey(positions[j]) == k && positions[j].sl <= 0.0 && !positions[j].bracket_deferred)
           {
            alive = true;
            break;
           }
        }
      if(!alive)
         g_pm_naked_audit_keys[i] = 0;
     }
  }

inline double PM_InitialRiskDistFromPos(const PositionInfo &pos)
  {
   if(pos.open_price <= 0.0)
      return(0.0);
   const double ref_sl = (pos.sl > 0.0 ? pos.sl : (pos.bracket_deferred ? pos.desired_sl : 0.0));
   if(ref_sl <= 0.0)
      return(0.0);
   const bool loss_side = (pos.is_long ? (ref_sl < pos.open_price) : (ref_sl > pos.open_price));
   return(loss_side ? MathAbs(pos.open_price - ref_sl) : 0.0);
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
         const double init_rd = PM_InitialRiskDistFromPos(pos);
         if(g_pm_tracks[i].initial_risk_dist <= 0.0 && init_rd > 0.0)
           {
            g_pm_tracks[i].initial_risk_dist = init_rd;
            g_pm_tracks_rev++;
           }
         return(i);
        }
     }

   ArrayResize(g_pm_tracks, n + 1);
   g_pm_tracks[n].Reset();
   g_pm_tracks[n].ticket = pkey;
   const double init_rd_new = PM_InitialRiskDistFromPos(pos);
   if(init_rd_new > 0.0)
      g_pm_tracks[n].initial_risk_dist = init_rd_new;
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
   if(TSB::IsFinite(atr) && atr > 0.0)
     {
      g_pm_atr_symbol   = symbol;
      g_pm_atr_tf       = tf;
      g_pm_atr_period   = period;
      g_pm_atr_bar_time = bar0;
      g_pm_atr_val      = atr;
     }
   return(atr);
  }

inline int PM_FindForceBackoffIndex(const string symbol)
  {
   const int n = ArraySize(g_pm_fb_syms);
   for(int i = 0; i < n; ++i)
     {
      if(g_pm_fb_syms[i] == symbol)
         return(i);
     }
   return(-1);
  }

inline void PM_ResetForcedBackoff(const string symbol = "")
  {
   PM_ResetAsyncCancelDefer(symbol);
   if(symbol == "")
     {
      ArrayResize(g_pm_fb_syms, 0);
      ArrayResize(g_pm_fb_next, 0);
      ArrayResize(g_pm_fb_sec, 0);
      return;
     }
   const int idx = PM_FindForceBackoffIndex(symbol);
   if(idx < 0)
      return;
   const int last = ArraySize(g_pm_fb_syms) - 1;
   if(idx != last)
     {
      g_pm_fb_syms[idx] = g_pm_fb_syms[last];
      g_pm_fb_next[idx] = g_pm_fb_next[last];
      g_pm_fb_sec[idx]  = g_pm_fb_sec[last];
     }
   ArrayResize(g_pm_fb_syms, last);
   ArrayResize(g_pm_fb_next, last);
   ArrayResize(g_pm_fb_sec, last);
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
   ArrayResize(g_pm_tracks, 0);
   const int n = ArraySize(in);
   int kept = 0;
   for(int i = 0; i < n && kept < 128; ++i)
     {
      if(in[i].ticket == 0)
         continue;
      if(!TSB::IsFinite(in[i].initial_risk_dist) || in[i].initial_risk_dist < 0.0)
         continue;
      bool dup = false;
      for(int j = 0; j < kept; ++j)
        {
         if(g_pm_tracks[j].ticket == in[i].ticket)
           {
            dup = true;
            break;
           }
        }
      if(dup)
         continue;
      ArrayResize(g_pm_tracks, kept + 1);
      g_pm_tracks[kept] = in[i];
      if(g_pm_tracks[kept].mod_count_in_window < 0)
         g_pm_tracks[kept].mod_count_in_window = 0;
      kept++;
     }
   g_pm_tracks_rev++;
  }

inline void PM_ClearState()
  {
   ArrayResize(g_pm_tracks, 0);
   g_pm_tracks_rev++;
   g_pm_atr_symbol   = "";
   g_pm_atr_tf       = TF_CURRENT;
   g_pm_atr_period   = 0;
   g_pm_atr_bar_time       = 0;
   g_pm_atr_val            = 0.0;
   g_pm_flatten_latched    = false;
   g_pm_flatten_reason     = XR_SessionEnd;
   g_pm_flatten_label      = "";
   ArrayResize(g_pm_fl_syms, 0);
   ArrayResize(g_pm_fl_reasons, 0);
   ArrayResize(g_pm_fl_labels, 0);
   for(int i = 0; i < 16; ++i)
      g_pm_naked_audit_keys[i] = 0;
   PM_ResetForcedBackoff();
   PM_ResetTTLCancelBackoff();
   PM_ClearCloseSettling();
  }

inline void PM_ExecuteForcedWithBackoff(const string symbol,
                                        const ExitReason reason,
                                        const string note,
                                        const datetime clock_now)
  {
   int idx = PM_FindForceBackoffIndex(symbol);
   if(idx >= 0 && clock_now > 0 && g_pm_fb_next[idx] > 0 && clock_now < g_pm_fb_next[idx])
     {
      if(((long)g_pm_fb_next[idx] - (long)clock_now) <= 60)
         return;
      g_pm_fb_next[idx] = 0;
     }
   const RetInfo fr = PM_ExecuteForcedExit(symbol, reason, note);
   if(Exec_HasOpenExposure(symbol))
     {
      if(idx < 0)
        {
         idx = ArraySize(g_pm_fb_syms);
         ArrayResize(g_pm_fb_syms, idx + 1);
         ArrayResize(g_pm_fb_next, idx + 1);
         ArrayResize(g_pm_fb_sec, idx + 1);
         g_pm_fb_syms[idx] = symbol;
         g_pm_fb_sec[idx]  = 2;
        }
      if(fr.reason == RR_AcceptedAsync)
        {
         g_pm_fb_next[idx] = (clock_now > 0 ? (clock_now + 1) : 0);
         g_pm_fb_sec[idx]  = 2;
        }
      else
        {
         const int cur_sec = (g_pm_fb_sec[idx] > 0 ? g_pm_fb_sec[idx] : 2);
         g_pm_fb_next[idx] = (clock_now > 0 ? (clock_now + cur_sec) : 0);
         g_pm_fb_sec[idx]  = MathMin(30, cur_sec * 2);
        }
     }
   else
     {
      PM_ResetForcedBackoff(symbol);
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
   const bool broker_closed = (mkt.meta.point > 0.0 && mkt.broker_session_known && !mkt.broker_session_open);

   // 1. Forced exits always supersede everything else (check positions AND pending orders).
   if(State_IsKillActive())
     {
      if(!broker_closed)
        {
         if(!Exec_HasOpenExposure(symbol))
           {
            ReconcileReport kill_rep;
            Exec_Reconcile(kill_rep);
           }
         if(Exec_HasOpenExposure(symbol))
            PM_ExecuteForcedWithBackoff(symbol, XR_Kill, State_KillReason(), clock_now);
         else
            PM_ResetForcedBackoff(symbol);
        }
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   ExitReason sym_fl_reason = XR_SessionEnd;
   string     sym_fl_label  = "";
   bool       sym_latched   = PM_IsFlattenLatchedFor(symbol, sym_fl_reason, sym_fl_label);
   bool has_exposure = Exec_HasOpenExposure(symbol);
   bool fl_recon_ok  = true;
   if(!has_exposure && !broker_closed &&
      (sym_latched ||
       (cfg.flatten_on_session_end && mkt.flatten_window_active) ||
       mkt.expiry_flatten_active ||
       State_HasHealth((uint)HF_ErrorStorm)))
     {
      ReconcileReport fl_rep;
      fl_recon_ok  = Exec_Reconcile(fl_rep);
      has_exposure = Exec_HasOpenExposure(symbol);
     }
   if(!has_exposure && sym_latched && fl_recon_ok && !broker_closed)
     {
      PM_ClearFlattenLatchFor(symbol);
      sym_latched = false;
     }
   if(cfg.flatten_on_session_end && mkt.flatten_window_active && has_exposure)
     {
      PM_SetFlattenLatchFor(symbol, XR_SessionEnd, "SESSION_CLOSED");
      sym_latched   = true;
      sym_fl_reason = XR_SessionEnd;
      sym_fl_label  = "SESSION_CLOSED";
     }
   if(mkt.expiry_flatten_active && has_exposure)
     {
      PM_SetFlattenLatchFor(symbol, XR_ContractExpiry, "CONTRACT_EXPIRING");
      sym_latched   = true;
      sym_fl_reason = XR_ContractExpiry;
      sym_fl_label  = "CONTRACT_EXPIRING";
     }
   if(sym_latched && has_exposure)
     {
      if(!broker_closed)
         PM_ExecuteForcedWithBackoff(symbol, sym_fl_reason, sym_fl_label, clock_now);
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   if(State_HasHealth((uint)HF_ErrorStorm) && has_exposure)
     {
      if(!broker_closed)
         PM_ExecuteForcedWithBackoff(symbol, XR_ErrorStorm, "ERROR_STORM", clock_now);
      res.worked = true;
      PM_PruneTracks();
      return(true);
     }
   PM_ResetForcedBackoff(symbol);

   // 2. Pending order TTL housekeeping (uses server_now so quiet/stale symbols still expire orders).
   if(!broker_closed)
      res.cancels_executed = PM_CancelStaleOrders(symbol, clock_now, cfg.default_pending_ttl_sec);
   if(res.cancels_executed > 0)
     {
      res.worked = true;
      ReconcileReport rep;
      Exec_Reconcile(rep);
     }

   // Skip quote-dependent position actions on invalid/stale snapshots, EXCEPT naked deferred-SL wall-clock fuse checks.
   if(!mkt.data_valid || !TSB::IsFinite(mkt.bid) || mkt.bid <= 0.0 ||
      !TSB::IsFinite(mkt.ask) || mkt.ask <= 0.0 ||
      !TSB::IsFinite(mkt.meta.point) || mkt.meta.point <= 0.0)
     {
      PositionInfo bad_pos[];
      const int bnp = Exec_GetCachedPositions(symbol, bad_pos);
      for(int bi = 0; bi < bnp; ++bi)
        {
         if(bad_pos[bi].bracket_deferred && bad_pos[bi].sl <= 0.0 && !broker_closed)
           {
            bool em_closed = false;
            const RetInfo em_ret = PM_RearmBrackets(bad_pos[bi], mkt, clock_now,
                                                    cfg.max_bracket_retries,
                                                    cfg.rearm_interval_sec,
                                                    em_closed);
            if(em_closed)
              {
               res.worked = true;
               if(em_ret.code == RC_OK)
                  res.exits_executed++;
               else if(em_ret.code != RC_SKIPPED && em_ret.reason != RR_AcceptedAsync)
                  State_RecordError(em_ret);
               ReconcileReport rep;
               Exec_Reconcile(rep);
              }
           }
        }
      PM_PruneTracks();
      return(res.worked);
     }

   PM_FlushPendingReverse(symbol, mkt, cfg.allow_hedging, res);

   PositionInfo positions[];
   const int np = Exec_GetCachedPositions(symbol, positions);
   PM_PruneTracks();
   PM_PruneNakedAuditKeys(positions, np);

   if(np <= 0)
      return(res.worked);

   double atr_value = 0.0;
   if(cfg.trail.mode == PM_TRAIL_ATR && cfg.trail_atr_period > 0)
      atr_value = PM_GetCachedATR(symbol, tf, cfg.trail_atr_period);

   Bar shared_exit_bars[];
   bool have_shared_exit_bars = false;
   const int max_exit_bars = Signals_MaxExitRequiredBars();
   if(max_exit_bars > 0 && symbol != "")
      have_shared_exit_bars = Market_GetBars(symbol, tf, max_exit_bars, shared_exit_bars);

   bool loop_reconciled = false;
   for(int i = 0; i < np; ++i)
     {
      if(loop_reconciled)
        {
         PositionInfo fresh_pos[];
         const int n_fresh = Exec_GetCachedPositions(symbol, fresh_pos);
         const ulong cur_k = TSB::PositionKey(positions[i]);
         bool still_present = false;
         for(int fi = 0; fi < n_fresh; ++fi)
           {
            if(TSB::PositionKey(fresh_pos[fi]) == cur_k || fresh_pos[fi].ticket == positions[i].ticket)
              {
               positions[i] = fresh_pos[fi];
               still_present = true;
               break;
              }
           }
         if(!still_present)
            continue;
        }
      bool skip_trail = false;

      // P0-3: Edge-triggered per-ticket audit warning if an owned position is naked without deferred tracking.
      const ulong audit_key = TSB::PositionKey(positions[i]);
      if(!positions[i].bracket_deferred && positions[i].sl <= 0.0 && !PM_HasNakedAuditKey(audit_key))
        {
         PM_RecordNakedAuditKey(audit_key);
         Kernel_Log("NAKED_POSITION_AUDIT", StringFormat("sym=%s ticket=%llu magic=%llu",
                    positions[i].symbol, positions[i].ticket, positions[i].magic));
        }

      // 3. Deferred bracket re-arming (still allow Strategy Exits below if re-arm is waiting).
      if(positions[i].bracket_deferred)
        {
         if(State_IsKillActive())
           {
            if(!broker_closed)
               PM_ExecuteForcedExit(symbol, XR_Kill, "KILL_DURING_REARM");
            res.worked = true;
            break;
           }
         bool emergency_closed = false;
         RetInfo rearm_ret = PM_RearmBrackets(positions[i], mkt, clock_now,
                                              cfg.max_bracket_retries,
                                              cfg.rearm_interval_sec,
                                              emergency_closed);
         res.worked = true;
         if(emergency_closed)
           {
            if(rearm_ret.code == RC_OK)
               res.exits_executed++;
            else if(rearm_ret.code != RC_SKIPPED && rearm_ret.reason != RR_AcceptedAsync)
               State_RecordError(rearm_ret);
            ReconcileReport rep;
            Exec_Reconcile(rep);
            loop_reconciled = true;
            if(State_IsKillActive())
               break;
            continue;
           }
         if(rearm_ret.code == RC_OK)
           {
            res.rearms_executed++;
            ReconcileReport rep;
            Exec_Reconcile(rep);
            loop_reconciled = true;
            // P0-5: Never trail on the stale pre-rearm snapshot (sl/tp are pre-rearm, often 0.0).
            skip_trail = true;
            PositionInfo post_rearm[];
            const int npr = Exec_GetCachedPositions(symbol, post_rearm);
            bool found_post = false;
            for(int k = 0; k < npr; ++k)
              {
               const ulong cur_pkey = TSB::PositionKey(positions[i]);
               if(TSB::PositionKey(post_rearm[k]) == cur_pkey || post_rearm[k].ticket == positions[i].ticket)
                 {
                  positions[i] = post_rearm[k];
                  found_post = true;
                  break;
                 }
              }
            if(!found_post)
               continue;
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
      const bool use_shared_bars = (have_shared_exit_bars && positions[i].symbol == symbol);
      if(Signals_AdviseExit(positions[i], tf, mkt, shared_exit_bars, use_shared_bars, adv) && adv.exit_now)
        {
         PM_ProcessStrategyExit(positions[i], adv, mkt, cfg.allow_hedging, res);
         loop_reconciled = true;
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

      const int t_idx = PM_GetOrCreateTrackIndex(positions[i]);
      PMTrailDecision dec = PM_ComputeNextSL(positions[i], mkt, atr_value, cfg.trail, g_pm_tracks[t_idx], clock_now);
      if(dec.should_modify)
        {
         RetInfo mod_ret = Exec_AttachOrModify(positions[i].ticket, positions[i].symbol, dec.new_sl, dec.new_tp);
         if(mod_ret.code == RC_OK)
           {
            const ulong pkey_t = TSB::PositionKey(positions[i]);
            const int didx_pre = Exec_FindDeferredIndex(positions[i].ticket, positions[i].position_id, positions[i].symbol);
            const double prev_sl_at_defer = (didx_pre >= 0 ? g_oms_deferred[didx_pre].sl_at_defer : 0.0);
            const double prev_tp_at_defer = (didx_pre >= 0 ? g_oms_deferred[didx_pre].tp_at_defer : 0.0);
            // V464-07: Sync deferred baseline before reconcile so own trail/BE move never triggers manual_override.
            Exec_SyncDeferredAfterOwnModify(positions[i].ticket, positions[i].position_id,
                                            positions[i].symbol, dec.new_sl, dec.new_tp);
            ReconcileReport rep;
            Exec_Reconcile(rep);
            const bool recon_ok = (rep.error_count == 0);
            loop_reconciled = true;
            const double sl_tol = MathMax(1e-8, (mkt.meta.tick_size > 0.0 ? mkt.meta.tick_size : mkt.meta.point) * 0.5);
            bool trail_confirmed = false;
            if(recon_ok)
              {
               PositionInfo post_pos[];
               const int npost = Exec_GetCachedPositions(positions[i].symbol, post_pos);
               for(int pp = 0; pp < npost; ++pp)
                 {
                  if(post_pos[pp].ticket == positions[i].ticket ||
                     TSB::PositionKey(post_pos[pp]) == pkey_t)
                    {
                     trail_confirmed = (post_pos[pp].sl > 0.0 && MathAbs(post_pos[pp].sl - dec.new_sl) <= sl_tol);
                     break;
                    }
                 }
              }
            if(!trail_confirmed && didx_pre >= 0)
              {
               const int didx_post = Exec_FindDeferredIndex(positions[i].ticket, positions[i].position_id, positions[i].symbol);
               if(didx_post >= 0)
                 {
                  g_oms_deferred[didx_post].sl_at_defer = prev_sl_at_defer;
                  g_oms_deferred[didx_post].tp_at_defer = prev_tp_at_defer;
                  g_oms_deferred_rev++;
                 }
              }
            const int post_t_idx = PM_GetOrCreateTrackIndex(positions[i]);
            if(trail_confirmed)
              {
               g_pm_tracks[post_t_idx].last_skip_reason = PM_SKIP_NONE;
               PM_RecordModify(g_pm_tracks[post_t_idx], clock_now, dec.is_be_move);
               g_pm_tracks_rev++;
               res.trails_executed++;
               res.worked = true;
               State_RecordModifySuccess();
               Kernel_Log("PM_TRAIL_MOVE", StringFormat("sym=%s ticket=%llu old_sl=%.5f new_sl=%.5f",
                          positions[i].symbol, positions[i].ticket, positions[i].sl, dec.new_sl));
              }
            else
              {
               Kernel_Log("PM_TRAIL_UNCONFIRMED", StringFormat("sym=%s ticket=%llu expected_sl=%.5f",
                          positions[i].symbol, positions[i].ticket, dec.new_sl));
              }
            continue;
           }
         else if(mod_ret.code != RC_SKIPPED && mod_ret.code != RC_KILL_ACTIVE)
           {
            // P1-18: Throttle repeated trail-modify failures on a protected position so they do not trip ErrorStorm.
            // Enforce a minimum 5s failure backoff even when modify_throttle_sec == 0.
            g_pm_tracks[t_idx].last_modify_time = (cfg.trail.modify_throttle_sec > 0 ? clock_now : (clock_now + 5));
            g_pm_tracks_rev++;
            if(positions[i].sl <= 0.0)
               State_RecordError(mod_ret);
            else
               Kernel_Log("PM_TRAIL_FAIL", StringFormat("sym=%s ticket=%llu rc=%s msg=%s",
                          positions[i].symbol, positions[i].ticket, TSB::RCToString(mod_ret.code), mod_ret.msg));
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
                       positions[i].symbol, positions[i].ticket, PM_SkipToString(dec.skip_reason)));
           }
        }
     }

   return(res.worked);
  }

#endif // POSITIONMANAGER_MQH
