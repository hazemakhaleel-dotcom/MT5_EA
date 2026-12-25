//+------------------------------------------------------------------+
//| Kernel.stateio.mqh                                               |
//| Dirty-gated state persistence and restore helpers for Kernel     |
//+------------------------------------------------------------------+
#ifndef KERNEL_STATEIO_MQH
#define KERNEL_STATEIO_MQH

#include "../Shared/TSB.persistence.mqh"
#include "../Shared/TSB.logger.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../State/StateManager.mqh"
#include "../Execution/Execution.reconcile.mqh"
#include "../PositionManager/PositionManager.mqh"

static ulong    g_kernel_saved_state_rev       = 0;
static ulong    g_kernel_saved_pm_rev          = 0;
static ulong    g_kernel_saved_def_rev         = 0;
static datetime g_kernel_saved_entry_bar       = 0;
static datetime g_kernel_saved_no_reentry_bar  = 0;
static bool     g_kernel_saved_revs_valid      = false;
static string   g_kernel_last_saved_core       = "";
static double   g_kernel_last_saved_peak       = 0.0;
static datetime g_kernel_last_save_time        = 0;
static ulong    g_kernel_last_save_fail_ts     = 0;
static bool     g_kernel_last_save_fail_epoch  = false;
static ulong    g_kernel_state_serialize_count = 0;
static bool     g_kernel_logged_no_store       = false;
static string   g_kernel_last_recovery_nonce   = "";

inline void Kernel_ResetStateSaveCache()
  {
   g_kernel_saved_state_rev       = 0;
   g_kernel_saved_pm_rev          = 0;
   g_kernel_saved_def_rev         = 0;
   g_kernel_saved_entry_bar       = 0;
   g_kernel_saved_no_reentry_bar  = 0;
   g_kernel_saved_revs_valid      = false;
   g_kernel_last_saved_core       = "";
   g_kernel_last_saved_peak       = 0.0;
   g_kernel_last_save_time        = 0;
   g_kernel_last_save_fail_ts     = 0;
   g_kernel_last_save_fail_epoch  = false;
   g_kernel_state_serialize_count = 0;
   g_kernel_logged_no_store       = false;
   g_kernel_last_recovery_nonce   = "";
  }

inline ulong Kernel_StateSerializeCount()
  {
   return(g_kernel_state_serialize_count);
  }

inline string Kernel_SafePersistText(const string raw)
  {
   string out = raw;
   StringReplace(out, "\r", " ");
   StringReplace(out, "\n", " ");
   StringReplace(out, ";", "_");
   return(out);
  }

enum StateLoadStatus
  {
   SLS_MISSING = 0,
   SLS_LOADED  = 1,
   SLS_CORRUPT = 2
  };

inline string Kernel_GetLastRecoveryNonce()
  {
   return(g_kernel_last_recovery_nonce);
  }

inline void Kernel_SetLastRecoveryNonce(const string nonce)
  {
   g_kernel_last_recovery_nonce = Kernel_SafePersistText(nonce);
  }

inline uint Kernel_StateFNV1a(const string text)
  {
   return(TSB_FNV1a(text));
  }

inline string Kernel_BuildStateCorePayload(const Telemetry &st,
                                           const datetime last_entry_bar = 0,
                                           const datetime no_reentry_bar = 0)
  {
   g_kernel_state_serialize_count++;
   string payload = "VER=1\n";
   payload += StringFormat("LAST_ENTRY_BAR=%lld\n", (long)last_entry_bar);
   payload += StringFormat("NO_REENTRY_BAR=%lld\n", (long)no_reentry_bar);
   payload += StringFormat("DAY_KEY=%lld\n", st.current_day_key);
   payload += StringFormat("DAY_START_EQ=%.6f\n", st.day_start_equity);
   payload += StringFormat("DAILY_DD_LATCH=%d\n", (State_HasHealth((uint)HF_DailyDDReached) ? 1 : 0));
   payload += StringFormat("TOTAL_DD_LATCH=%d\n", (State_HasHealth((uint)HF_TotalDDReached) ? 1 : 0));
   payload += StringFormat("ERROR_STORM_LATCH=%d\n", (State_HasHealth((uint)HF_ErrorStorm) ? 1 : 0));
   payload += StringFormat("KILL_ACTIVE=%d\n", (st.kill_active ? 1 : 0));
   payload += "KILL_REASON=" + Kernel_SafePersistText(st.kill_reason) + "\n";
   payload += StringFormat("PAUSED=%d\n", (st.paused ? 1 : 0));
   payload += "PAUSE_REASON=" + Kernel_SafePersistText(st.pause_reason) + "\n";
   if(g_kernel_last_recovery_nonce != "")
      payload += "REC_NONCE=" + Kernel_SafePersistText(g_kernel_last_recovery_nonce) + "\n";
   const int fl_cnt = PM_GetFlattenLatchCount();
   if(fl_cnt > 0)
     {
      for(int fi = 0; fi < fl_cnt; ++fi)
        {
         string fsym = "", flab = "";
         ExitReason freas = XR_SessionEnd;
         if(PM_GetFlattenLatchAt(fi, fsym, freas, flab))
            payload += StringFormat("FLATTEN_LATCH_SYM=%s;%d;%s\n",
                                    Kernel_SafePersistText(fsym), (int)freas, Kernel_SafePersistText(flab));
        }
     }
   else
     {
      bool fl_latched = false;
      ExitReason fl_reason = XR_SessionEnd;
      string fl_label = "";
      PM_GetFlattenLatch(fl_latched, fl_reason, fl_label);
      if(fl_latched)
         payload += StringFormat("FLATTEN_LATCH=1;%d;%s\n", (int)fl_reason, Kernel_SafePersistText(fl_label));
     }

   PMPositionTrack tracks[];
   const int nt = PM_ExportTracks(tracks);
   for(int i = 0; i < nt; ++i)
     {
      payload += StringFormat("TRACK=%llu;%.8f;%lld;%lld;%d;%d\n",
                              tracks[i].ticket,
                              tracks[i].initial_risk_dist,
                              (long)tracks[i].last_modify_time,
                              (long)tracks[i].mod_window_start,
                              tracks[i].mod_count_in_window,
                              (tracks[i].be_applied ? 1 : 0));
     }

   DeferredBracket defs[];
   const int nd = Exec_GetDeferredBrackets(defs);
   for(int i = 0; i < nd; ++i)
     {
      payload += StringFormat("DEFER=%llu;%s;%llu;%d;%.8f;%.8f;%.8f;%.8f;%d;%lld;%llu;%lld\n",
                              defs[i].ticket,
                              Kernel_SafePersistText(defs[i].symbol),
                              defs[i].magic,
                              (defs[i].is_long ? 1 : 0),
                              defs[i].desired_sl,
                              defs[i].desired_tp,
                              defs[i].sl_at_defer,
                              defs[i].tp_at_defer,
                              defs[i].failures,
                              (long)defs[i].last_rearm_time,
                              defs[i].position_id,
                              (long)defs[i].created_time);
     }
   return(payload);
  }

inline bool Kernel_PeakWriteThrottled(const double peak_diff, const datetime now)
  {
   const double min_delta = MathMax(1.0, g_kernel_last_saved_peak * 0.001);
   const bool   time_due  = (g_kernel_last_save_time <= 0 || now <= 0 || ((long)now - (long)g_kernel_last_save_time) >= 10);
   return(peak_diff < min_delta && !time_due);
  }

inline void Kernel_CommitSavedRevs(const ulong s_rev, const ulong p_rev, const ulong d_rev,
                                   const datetime entry_bar, const datetime no_reentry_bar)
  {
   g_kernel_saved_state_rev      = s_rev;
   g_kernel_saved_pm_rev         = p_rev;
   g_kernel_saved_def_rev        = d_rev;
   g_kernel_saved_entry_bar      = entry_bar;
   g_kernel_saved_no_reentry_bar = no_reentry_bar;
   g_kernel_saved_revs_valid     = true;
  }

inline void Kernel_SaveStateImpl(const bool persist_state,
                                 const string symbol,
                                 const ulong magic_base,
                                 const bool force = false,
                                 const datetime last_entry_bar = 0,
                                 const datetime no_reentry_bar = 0,
                                 const string instance_id = "")
  {
   if(!persist_state || symbol == "")
      return;
   if(!StateStore_HasStore())
     {
      if(!g_kernel_logged_no_store)
        {
         g_kernel_logged_no_store = true;
         Kernel_Log("STATE_NO_STORE", StringFormat("sym=%s", symbol));
        }
      return;
     }

   const ulong    cur_state_rev = State_PersistRev();
   const ulong    cur_pm_rev    = PM_TracksRev();
   const ulong    cur_def_rev   = Exec_DeferredRev();
   const double   cur_peak      = State_PeakEquity();
   const datetime now           = Platform_GetServerTime();
   const bool     use_epoch     = (now > 0);
   const ulong    fail_now      = (use_epoch ? (ulong)now : Platform_GetTickCountMs());
   const ulong    fail_window   = (use_epoch ? (ulong)10 : (ulong)10000);

   if(g_kernel_last_save_fail_ts > 0 && use_epoch != g_kernel_last_save_fail_epoch)
      g_kernel_last_save_fail_ts = 0; // Clock domain switched; never compare epoch seconds against tick ms.
   if(!force && g_kernel_last_save_fail_ts > 0 && fail_now >= g_kernel_last_save_fail_ts &&
      (fail_now - g_kernel_last_save_fail_ts) < fail_window)
      return;

   if(!force && g_kernel_saved_revs_valid &&
      cur_state_rev == g_kernel_saved_state_rev &&
      cur_pm_rev == g_kernel_saved_pm_rev &&
      cur_def_rev == g_kernel_saved_def_rev &&
      last_entry_bar == g_kernel_saved_entry_bar &&
      no_reentry_bar == g_kernel_saved_no_reentry_bar)
     {
      const double peak_diff = MathAbs(cur_peak - g_kernel_last_saved_peak);
      if(peak_diff <= 1e-6 || Kernel_PeakWriteThrottled(peak_diff, now))
         return;
     }

   Telemetry st;
   State_Get(st);
   const string core         = Kernel_BuildStateCorePayload(st, last_entry_bar, no_reentry_bar);
   const bool   core_changed = (core != g_kernel_last_saved_core);
   const double peak_diff    = MathAbs(st.peak_equity - g_kernel_last_saved_peak);
   const bool   peak_changed = (peak_diff > 1e-6);

   if(!force && !core_changed)
     {
      if(!peak_changed || Kernel_PeakWriteThrottled(peak_diff, now))
        {
         Kernel_CommitSavedRevs(cur_state_rev, cur_pm_rev, cur_def_rev, last_entry_bar, no_reentry_bar);
         return;
        }
     }

   const string body_no_crc = core + StringFormat("PEAK_EQ=%.6f\n", st.peak_equity);
   const uint   crc         = Kernel_StateFNV1a(body_no_crc);
   const string payload     = body_no_crc + StringFormat("CRC=%u\nEND=1\n", crc);
   const string acct_id     = Platform_GetAccountIdentity();
   const string key         = StateStore_MakeKey(symbol, magic_base, acct_id, instance_id);
   if(StateStore_Save(key, payload))
     {
      State_ClearHealth(HF_StateSaveFailed);
      Kernel_CommitSavedRevs(cur_state_rev, cur_pm_rev, cur_def_rev, last_entry_bar, no_reentry_bar);
      g_kernel_last_saved_core   = core;
      g_kernel_last_saved_peak   = st.peak_equity;
      g_kernel_last_save_time       = now;
      g_kernel_last_save_fail_ts    = 0;
      g_kernel_last_save_fail_epoch = false;
     }
   else
     {
      State_AddHealth(HF_StateSaveFailed);
      Kernel_Log("STATE_SAVE_FAIL", StringFormat("key=%s", key));
      g_kernel_last_save_fail_ts    = (fail_now > 0 ? fail_now : 1);
      g_kernel_last_save_fail_epoch = use_epoch;
     }
  }

inline StateLoadStatus Kernel_LoadStateImpl(const bool persist_state,
                                            const string symbol,
                                            const ulong magic_base,
                                            const bool start_paused,
                                            const bool start_kill,
                                            const datetime now,
                                            datetime &out_last_entry_bar,
                                            datetime &out_no_reentry_bar,
                                            const bool filter_magic = true,
                                            const string instance_id = "")
  {
   out_last_entry_bar = 0;
   out_no_reentry_bar = 0;
   if(!persist_state || !StateStore_HasStore() || symbol == "")
      return(SLS_MISSING);
   const string acct_id = Platform_GetAccountIdentity();
   const string key     = StateStore_MakeKey(symbol, magic_base, acct_id, instance_id);
   string payload = "";
   string pending_migrate_from = "";
   if(!StateStore_Load(key, payload))
     {
      // V463-02: Distinguish missing state file from existing-but-unreadable file (never reset Kill/DD latches on I/O error).
      if(StateStore_Exists(key))
        {
         Kernel_Log("STATE_LOAD_IO_FAIL", StringFormat("key=%s", key));
         return(SLS_CORRUPT);
        }
      // Load legacy candidate first; defer migration Save/Remove until CRC and schema validation succeed.
      if(instance_id != "")
        {
         const string no_inst_key = StateStore_MakeKey(symbol, magic_base, acct_id);
         if(no_inst_key != key)
           {
            if(StateStore_Load(no_inst_key, payload))
              {
               if(payload == "")
                  return(SLS_CORRUPT);
               pending_migrate_from = no_inst_key;
              }
            else if(StateStore_Exists(no_inst_key))
              {
               Kernel_Log("STATE_LOAD_IO_FAIL", StringFormat("key=%s", no_inst_key));
               return(SLS_CORRUPT);
              }
           }
        }
      if(pending_migrate_from == "" && acct_id != "")
        {
         const string legacy_key = StateStore_MakeKey(symbol, magic_base);
         if(legacy_key != key)
           {
            if(StateStore_Load(legacy_key, payload))
              {
               if(payload == "")
                  return(SLS_CORRUPT);
               pending_migrate_from = legacy_key;
              }
            else if(StateStore_Exists(legacy_key))
              {
               Kernel_Log("STATE_LOAD_IO_FAIL", StringFormat("key=%s", legacy_key));
               return(SLS_CORRUPT);
              }
           }
        }
      if(pending_migrate_from == "")
         return(SLS_MISSING);
     }
   if(payload == "")
      return(SLS_CORRUPT);

   string lines[];
   const int nlines = StringSplit(payload, '\n', lines);
   if(nlines <= 0)
      return(SLS_CORRUPT);

   long     day_key        = 0;
   double   day_start_eq   = 0.0;
   double   peak_eq        = 0.0;
   bool     daily_dd_latch = false;
   bool     total_dd_latch = false;
   bool     err_storm      = false;
   bool     kill_active    = false;
   string   kill_reason    = "";
   bool     paused         = false;
   string   pause_reason   = "";
   string   rec_nonce      = "";
   bool     has_ver        = false;
   bool     has_end        = false;
   bool     end_is_last    = false;
   bool     has_crc        = false;
   bool     has_day_key    = false;
   bool     has_day_eq     = false;
   bool     has_peak_eq    = false;
   bool     has_kill       = false;
   bool     has_paused     = false;
   uint     expected_crc   = 0;
   string   crc_body       = "";
   datetime   last_entry_bar = 0;
   datetime   no_reentry_bar = 0;
   bool       fl_latched     = false;
   ExitReason fl_reason      = XR_SessionEnd;
   string     fl_label       = "";
   string     fl_syms[];
   ExitReason fl_reasons[];
   string     fl_labels[];
   int        fl_sym_cnt     = 0;

   PMPositionTrack tracks[];
   int track_cnt = 0;
   DeferredBracket defs[];
   int def_cnt = 0;
   int skipped_rows = 0;

   for(int i = 0; i < nlines; ++i)
     {
      string line = lines[i];
      StringReplace(line, "\r", "");
      if(line == "")
         continue;
      if(has_end)
         return(SLS_CORRUPT);
      const int eq = StringFind(line, "=");
      if(eq <= 0)
         return(SLS_CORRUPT);
      const string k = StringSubstr(line, 0, eq);
      const string v = StringSubstr(line, eq + 1);

      if(k != "CRC" && k != "END")
         crc_body += line + "\n";

      if(k == "VER")                     has_ver        = (v == "1");
      else if(k == "CRC")              { has_crc = true; expected_crc = (uint)StringToInteger(v); }
      else if(k == "END")              { has_end = (v == "1"); end_is_last = has_end; }
      else if(k == "LAST_ENTRY_BAR")     last_entry_bar = (datetime)StringToInteger(v);
      else if(k == "NO_REENTRY_BAR")     no_reentry_bar = (datetime)StringToInteger(v);
      else if(k == "DAY_KEY")            { day_key        = StringToInteger(v); has_day_key = true; }
      else if(k == "DAY_START_EQ")       { day_start_eq   = StringToDouble(v); has_day_eq = true; }
      else if(k == "PEAK_EQ")            { peak_eq        = StringToDouble(v); has_peak_eq = true; }
      else if(k == "DAILY_DD_LATCH")     daily_dd_latch = (StringToInteger(v) != 0);
      else if(k == "TOTAL_DD_LATCH")     total_dd_latch = (StringToInteger(v) != 0);
      else if(k == "ERROR_STORM_LATCH")  err_storm      = (StringToInteger(v) != 0);
      else if(k == "KILL_ACTIVE")        { kill_active    = (StringToInteger(v) != 0); has_kill = true; }
      else if(k == "KILL_REASON")        kill_reason    = v;
      else if(k == "PAUSED")             { paused         = (StringToInteger(v) != 0); has_paused = true; }
      else if(k == "PAUSE_REASON")       pause_reason   = v;
      else if(k == "REC_NONCE")          rec_nonce      = v;
      else if(k == "FLATTEN_LATCH_SYM")
        {
         string f[];
         if(StringSplit(v, ';', f) >= 3 && f[0] != "")
           {
            ArrayResize(fl_syms, fl_sym_cnt + 1);
            ArrayResize(fl_reasons, fl_sym_cnt + 1);
            ArrayResize(fl_labels, fl_sym_cnt + 1);
            fl_syms[fl_sym_cnt]    = f[0];
            fl_reasons[fl_sym_cnt] = (ExitReason)StringToInteger(f[1]);
            fl_labels[fl_sym_cnt]  = f[2];
            fl_sym_cnt++;
           }
         else
            skipped_rows++;
        }
      else if(k == "FLATTEN_LATCH")
        {
         string f[];
         if(StringSplit(v, ';', f) >= 3)
           {
            fl_latched = (StringToInteger(f[0]) != 0);
            fl_reason  = (ExitReason)StringToInteger(f[1]);
            fl_label   = f[2];
           }
         else
            skipped_rows++;
        }
      else if(k == "TRACK")
        {
         string f[];
         if(StringSplit(v, ';', f) >= 6)
           {
            ulong raw_t = 0;
            const double rdist  = StringToDouble(f[1]);
            const long   raw_lm = StringToInteger(f[2]);
            const long   raw_mw = StringToInteger(f[3]);
            const long   raw_mc = StringToInteger(f[4]);
            if(!TSB::ParseUlong(f[0], raw_t) || raw_t == 0 || !TSB::IsFinite(rdist) || rdist < 0.0 ||
               raw_lm < 0 || raw_mw < 0 || raw_mc < 0)
              {
               skipped_rows++;
               continue;
              }
            ArrayResize(tracks, track_cnt + 1, 16);
            tracks[track_cnt].Reset();
            tracks[track_cnt].ticket              = raw_t;
            tracks[track_cnt].initial_risk_dist   = rdist;
            tracks[track_cnt].last_modify_time    = (datetime)raw_lm;
            tracks[track_cnt].mod_window_start    = (datetime)raw_mw;
            tracks[track_cnt].mod_count_in_window = (int)raw_mc;
            tracks[track_cnt].be_applied          = (StringToInteger(f[5]) != 0);
            track_cnt++;
           }
         else
            skipped_rows++;
        }
      else if(k == "DEFER")
        {
         string f[];
         if(StringSplit(v, ';', f) >= 10)
           {
            ulong raw_t = 0, raw_m = 0;
            const double dsl    = StringToDouble(f[4]);
            const double dtp    = StringToDouble(f[5]);
            const double sl_def = StringToDouble(f[6]);
            const double tp_def = StringToDouble(f[7]);
            const long   raw_fl = StringToInteger(f[8]);
            const long   raw_lr = StringToInteger(f[9]);
            if(!TSB::ParseUlong(f[0], raw_t) || !TSB::ParseUlong(f[2], raw_m) || f[1] == "" || f[1] != symbol)
              {
               skipped_rows++;
               continue;
              }
            if(filter_magic && raw_m > 0 && !TSB::IsOwnedMagic(raw_m, magic_base))
               continue;
            if(!TSB::IsFinite(dsl) || !TSB::IsFinite(dtp) || dsl < 0.0 || dtp < 0.0 ||
               !TSB::IsFinite(sl_def) || !TSB::IsFinite(tp_def) || sl_def < 0.0 || tp_def < 0.0 ||
               raw_fl < 0 || raw_fl > 1000 || raw_lr < 0)
              {
               skipped_rows++;
               continue;
              }
            ulong raw_pid = 0;
            long  raw_ct  = 0;
            if(ArraySize(f) >= 12)
              {
               raw_ct = StringToInteger(f[11]);
               if(!TSB::ParseUlong(f[10], raw_pid) || raw_ct < 0)
                 {
                  skipped_rows++;
                  continue;
                 }
              }
            ArrayResize(defs, def_cnt + 1, 16);
            defs[def_cnt].Reset();
            defs[def_cnt].ticket          = raw_t;
            defs[def_cnt].symbol          = f[1];
            defs[def_cnt].magic           = raw_m;
            defs[def_cnt].is_long         = (StringToInteger(f[3]) != 0);
            defs[def_cnt].desired_sl      = dsl;
            defs[def_cnt].desired_tp      = dtp;
            defs[def_cnt].sl_at_defer     = sl_def;
            defs[def_cnt].tp_at_defer     = tp_def;
            defs[def_cnt].failures        = (int)raw_fl;
            defs[def_cnt].last_rearm_time = (datetime)raw_lr;
            if(ArraySize(f) >= 12)
              {
               defs[def_cnt].position_id  = raw_pid;
               defs[def_cnt].created_time = (raw_ct > 0 ? (datetime)raw_ct : now);
              }
            else
              {
               defs[def_cnt].created_time = now;
              }
            def_cnt++;
           }
         else
            skipped_rows++;
        }
     }

   if(!has_ver || !has_end || !end_is_last)
      return(SLS_CORRUPT);
   if(!has_crc || Kernel_StateFNV1a(crc_body) != expected_crc)
      return(SLS_CORRUPT);
   if(!has_day_key || !has_day_eq || !has_peak_eq || !has_kill || !has_paused || skipped_rows > 0 ||
      !TSB::IsFinite(day_start_eq) || day_start_eq < 0.0 || !TSB::IsFinite(peak_eq) || peak_eq < 0.0)
     {
      Kernel_Log("STATE_CORRUPT_SCHEMA", StringFormat("sym=%s dk=%d de=%d pe=%d k=%d p=%d skipped=%d eq_ok=%d",
                 symbol, (has_day_key?1:0), (has_day_eq?1:0), (has_peak_eq?1:0), (has_kill?1:0), (has_paused?1:0), skipped_rows,
                 (TSB::IsFinite(day_start_eq) && day_start_eq >= 0.0 && TSB::IsFinite(peak_eq) && peak_eq >= 0.0 ? 1 : 0)));
      return(SLS_CORRUPT);
     }

   if(pending_migrate_from != "")
     {
      if(StateStore_Save(key, payload))
        {
         if(!StateStore_Remove(pending_migrate_from))
            Kernel_Log("STATE_MIGRATE_CLEANUP_FAIL", StringFormat("legacy=%s", pending_migrate_from));
         Kernel_Log("STATE_MIGRATED", StringFormat("from=%s to=%s", pending_migrate_from, key));
        }
      else
        {
         State_AddHealth(HF_StateSaveFailed);
         Kernel_Log("STATE_MIGRATE_SAVE_FAIL", StringFormat("from=%s to=%s", pending_migrate_from, key));
        }
     }

   // Allow user to clear input-driven start_paused / start_kill via EA Inputs without erasing real latches.
   if(paused && pause_reason == "INPUT_START_PAUSED" && !start_paused)
     {
      paused       = false;
      pause_reason = "";
     }
   if(kill_active && kill_reason == "INPUT_START_KILL" && !start_kill)
     {
      kill_active = false;
      kill_reason = "";
     }

   State_RestorePersisted(day_key, day_start_eq, peak_eq,
                          daily_dd_latch, total_dd_latch, err_storm,
                          kill_active, kill_reason, paused, pause_reason, now);
   if(track_cnt > 0)
      PM_RestoreTracks(tracks);
   if(fl_sym_cnt > 0)
     {
      PM_RestoreFlattenLatch(false, XR_SessionEnd, "");
      for(int fi = 0; fi < fl_sym_cnt; ++fi)
         PM_RestoreFlattenLatchFor(fl_syms[fi], fl_reasons[fi], fl_labels[fi]);
     }
   else if(fl_latched)
      PM_RestoreFlattenLatch(fl_latched, fl_reason, fl_label);
   if(def_cnt > 0)
      Exec_RestoreDeferredBrackets(defs);
   out_last_entry_bar = last_entry_bar;
   out_no_reentry_bar = no_reentry_bar;
   g_kernel_last_recovery_nonce = rec_nonce;

   Telemetry st_after;
   State_Get(st_after);
   g_kernel_last_saved_core  = Kernel_BuildStateCorePayload(st_after, last_entry_bar, no_reentry_bar);
   g_kernel_last_saved_peak  = st_after.peak_equity;
   g_kernel_last_save_time   = now;
   Kernel_CommitSavedRevs(State_PersistRev(), PM_TracksRev(), Exec_DeferredRev(), last_entry_bar, no_reentry_bar);

   Kernel_Log("STATE_RESTORED", StringFormat("sym=%s magic=%llu day_eq=%.2f peak=%.2f kill=%d paused=%d tracks=%d defers=%d",
              symbol, magic_base, st_after.day_start_equity, st_after.peak_equity,
              (st_after.kill_active ? 1 : 0), (st_after.paused ? 1 : 0), track_cnt, def_cnt));
   return(SLS_LOADED);
  }

#endif // KERNEL_STATEIO_MQH
