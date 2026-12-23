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
static bool     g_kernel_saved_revs_valid      = false;
static string   g_kernel_last_saved_core       = "";
static double   g_kernel_last_saved_peak       = 0.0;
static datetime g_kernel_last_save_time        = 0;
static ulong    g_kernel_state_serialize_count = 0;

inline void Kernel_ResetStateSaveCache()
  {
   g_kernel_saved_state_rev       = 0;
   g_kernel_saved_pm_rev          = 0;
   g_kernel_saved_def_rev         = 0;
   g_kernel_saved_revs_valid      = false;
   g_kernel_last_saved_core       = "";
   g_kernel_last_saved_peak       = 0.0;
   g_kernel_last_save_time        = 0;
   g_kernel_state_serialize_count = 0;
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

inline string Kernel_BuildStateCorePayload(const Telemetry &st)
  {
   g_kernel_state_serialize_count++;
   string payload = "VER=1\n";
   payload += StringFormat("DAY_KEY=%lld\n", st.current_day_key);
   payload += StringFormat("DAY_START_EQ=%.6f\n", st.day_start_equity);
   payload += StringFormat("DAILY_DD_LATCH=%d\n", (State_HasHealth((uint)HF_DailyDDReached) ? 1 : 0));
   payload += StringFormat("TOTAL_DD_LATCH=%d\n", (State_HasHealth((uint)HF_TotalDDReached) ? 1 : 0));
   payload += StringFormat("ERROR_STORM_LATCH=%d\n", (State_HasHealth((uint)HF_ErrorStorm) ? 1 : 0));
   payload += StringFormat("KILL_ACTIVE=%d\n", (st.kill_active ? 1 : 0));
   payload += "KILL_REASON=" + Kernel_SafePersistText(st.kill_reason) + "\n";
   payload += StringFormat("PAUSED=%d\n", (st.paused ? 1 : 0));
   payload += "PAUSE_REASON=" + Kernel_SafePersistText(st.pause_reason) + "\n";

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
      payload += StringFormat("DEFER=%llu;%s;%llu;%d;%.8f;%.8f;%.8f;%.8f;%d;%lld\n",
                              defs[i].ticket,
                              Kernel_SafePersistText(defs[i].symbol),
                              defs[i].magic,
                              (defs[i].is_long ? 1 : 0),
                              defs[i].desired_sl,
                              defs[i].desired_tp,
                              defs[i].sl_at_defer,
                              defs[i].tp_at_defer,
                              defs[i].failures,
                              (long)defs[i].last_rearm_time);
     }
   return(payload);
  }

inline void Kernel_SaveStateImpl(const bool persist_state,
                                 const string symbol,
                                 const ulong magic_base,
                                 const bool force = false)
  {
   if(!persist_state || !StateStore_HasStore() || symbol == "")
      return;

   const ulong    cur_state_rev = State_PersistRev();
   const ulong    cur_pm_rev    = PM_TracksRev();
   const ulong    cur_def_rev   = Exec_DeferredRev();
   const double   cur_peak      = State_PeakEquity();
   const datetime now           = Platform_GetServerTime();

   if(!force && g_kernel_saved_revs_valid &&
      cur_state_rev == g_kernel_saved_state_rev &&
      cur_pm_rev == g_kernel_saved_pm_rev &&
      cur_def_rev == g_kernel_saved_def_rev)
     {
      const double peak_diff = MathAbs(cur_peak - g_kernel_last_saved_peak);
      if(peak_diff <= 1e-6)
         return;
      // Throttle PEAK_EQ-only disk writes during trending equity runs (10s or 0.1% jump).
      const double min_delta = MathMax(1.0, g_kernel_last_saved_peak * 0.001);
      const bool   time_due  = (g_kernel_last_save_time <= 0 || now <= 0 || ((long)now - (long)g_kernel_last_save_time) >= 10);
      if(peak_diff < min_delta && !time_due)
         return;
     }

   Telemetry st;
   State_Get(st);
   const string core         = Kernel_BuildStateCorePayload(st);
   const bool   core_changed = (core != g_kernel_last_saved_core);
   const double peak_diff    = MathAbs(st.peak_equity - g_kernel_last_saved_peak);
   const bool   peak_changed = (peak_diff > 1e-6);

   if(!force && !core_changed)
     {
      if(!peak_changed)
        {
         g_kernel_saved_state_rev  = cur_state_rev;
         g_kernel_saved_pm_rev     = cur_pm_rev;
         g_kernel_saved_def_rev    = cur_def_rev;
         g_kernel_saved_revs_valid = true;
         return;
        }
      const double min_delta = MathMax(1.0, g_kernel_last_saved_peak * 0.001);
      const bool   time_due  = (g_kernel_last_save_time <= 0 || now <= 0 || ((long)now - (long)g_kernel_last_save_time) >= 10);
      if(peak_diff < min_delta && !time_due)
        {
         g_kernel_saved_state_rev  = cur_state_rev;
         g_kernel_saved_pm_rev     = cur_pm_rev;
         g_kernel_saved_def_rev    = cur_def_rev;
         g_kernel_saved_revs_valid = true;
         return;
        }
     }

   const string payload = core + StringFormat("PEAK_EQ=%.6f\nEND=1\n", st.peak_equity);
   const string key     = StateStore_MakeKey(symbol, magic_base);
   if(StateStore_Save(key, payload))
     {
      g_kernel_saved_state_rev  = cur_state_rev;
      g_kernel_saved_pm_rev     = cur_pm_rev;
      g_kernel_saved_def_rev    = cur_def_rev;
      g_kernel_saved_revs_valid = true;
      g_kernel_last_saved_core  = core;
      g_kernel_last_saved_peak  = st.peak_equity;
      g_kernel_last_save_time   = now;
     }
  }

inline bool Kernel_LoadStateImpl(const bool persist_state,
                                 const string symbol,
                                 const ulong magic_base,
                                 const bool start_paused,
                                 const bool start_kill,
                                 const datetime now)
  {
   if(!persist_state || !StateStore_HasStore() || symbol == "")
      return(false);
   const string key = StateStore_MakeKey(symbol, magic_base);
   string payload = "";
   if(!StateStore_Load(key, payload) || payload == "")
      return(false);

   string lines[];
   const int nlines = StringSplit(payload, '\n', lines);
   if(nlines <= 0)
      return(false);

   long   day_key        = 0;
   double day_start_eq   = 0.0;
   double peak_eq        = 0.0;
   bool   daily_dd_latch = false;
   bool   total_dd_latch = false;
   bool   err_storm      = false;
   bool   kill_active    = false;
   string kill_reason    = "";
   bool   paused         = false;
   string pause_reason   = "";
   bool   has_ver        = false;
   bool   has_end        = false;

   PMPositionTrack tracks[];
   int track_cnt = 0;
   DeferredBracket defs[];
   int def_cnt = 0;

   for(int i = 0; i < nlines; ++i)
     {
      string line = lines[i];
      StringReplace(line, "\r", "");
      if(line == "")
         continue;
      const int eq = StringFind(line, "=");
      if(eq <= 0)
         continue;
      const string k = StringSubstr(line, 0, eq);
      const string v = StringSubstr(line, eq + 1);

      if(k == "VER")                     has_ver        = (v == "1");
      else if(k == "END")                has_end        = (v == "1");
      else if(k == "DAY_KEY")            day_key        = StringToInteger(v);
      else if(k == "DAY_START_EQ")       day_start_eq   = StringToDouble(v);
      else if(k == "PEAK_EQ")            peak_eq        = StringToDouble(v);
      else if(k == "DAILY_DD_LATCH")     daily_dd_latch = (StringToInteger(v) != 0);
      else if(k == "TOTAL_DD_LATCH")     total_dd_latch = (StringToInteger(v) != 0);
      else if(k == "ERROR_STORM_LATCH")  err_storm      = (StringToInteger(v) != 0);
      else if(k == "KILL_ACTIVE")        kill_active    = (StringToInteger(v) != 0);
      else if(k == "KILL_REASON")        kill_reason    = v;
      else if(k == "PAUSED")             paused         = (StringToInteger(v) != 0);
      else if(k == "PAUSE_REASON")       pause_reason   = v;
      else if(k == "TRACK")
        {
         string f[];
         if(StringSplit(v, ';', f) >= 6)
           {
            const long raw_t = StringToInteger(f[0]);
            if(raw_t <= 0)
               continue;
            ArrayResize(tracks, track_cnt + 1);
            tracks[track_cnt].Reset();
            tracks[track_cnt].ticket              = (ulong)raw_t;
            tracks[track_cnt].initial_risk_dist   = StringToDouble(f[1]);
            tracks[track_cnt].last_modify_time    = (datetime)StringToInteger(f[2]);
            tracks[track_cnt].mod_window_start    = (datetime)StringToInteger(f[3]);
            tracks[track_cnt].mod_count_in_window = (int)StringToInteger(f[4]);
            tracks[track_cnt].be_applied          = (StringToInteger(f[5]) != 0);
            track_cnt++;
           }
        }
      else if(k == "DEFER")
        {
         string f[];
         if(StringSplit(v, ';', f) >= 10)
           {
            const long raw_t = StringToInteger(f[0]);
            const long raw_m = StringToInteger(f[2]);
            if(raw_t < 0 || raw_m < 0 || f[1] == "")
               continue;
            ArrayResize(defs, def_cnt + 1);
            defs[def_cnt].Reset();
            defs[def_cnt].ticket          = (ulong)raw_t;
            defs[def_cnt].symbol          = f[1];
            defs[def_cnt].magic           = (ulong)raw_m;
            defs[def_cnt].is_long         = (StringToInteger(f[3]) != 0);
            defs[def_cnt].desired_sl      = StringToDouble(f[4]);
            defs[def_cnt].desired_tp      = StringToDouble(f[5]);
            defs[def_cnt].sl_at_defer     = StringToDouble(f[6]);
            defs[def_cnt].tp_at_defer     = StringToDouble(f[7]);
            defs[def_cnt].failures        = (int)StringToInteger(f[8]);
            defs[def_cnt].last_rearm_time = (datetime)StringToInteger(f[9]);
            def_cnt++;
           }
        }
     }

   if(!has_ver || !has_end)
      return(false);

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
   if(def_cnt > 0)
      Exec_RestoreDeferredBrackets(defs);

   Telemetry st_after;
   State_Get(st_after);
   g_kernel_last_saved_core  = Kernel_BuildStateCorePayload(st_after);
   g_kernel_last_saved_peak  = st_after.peak_equity;
   g_kernel_last_save_time   = now;
   g_kernel_saved_state_rev  = State_PersistRev();
   g_kernel_saved_pm_rev     = PM_TracksRev();
   g_kernel_saved_def_rev    = Exec_DeferredRev();
   g_kernel_saved_revs_valid = true;
   Kernel_Log("STATE_RESTORED", StringFormat("key=%s day_eq=%.2f peak_eq=%.2f tracks=%d defers=%d kill=%d",
              key, day_start_eq, peak_eq, track_cnt, def_cnt, (kill_active ? 1 : 0)));
   return(true);
  }

#endif // KERNEL_STATEIO_MQH
