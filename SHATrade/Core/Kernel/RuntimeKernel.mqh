//+------------------------------------------------------------------+
//| RuntimeKernel.mqh                                                |
//| Platform-neutral control plane: Reconcile->Gates->PM->Entry->Log |
//+------------------------------------------------------------------+
#ifndef RUNTIMEKERNEL_MQH
#define RUNTIMEKERNEL_MQH

#include "Kernel.types.mqh"
#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Shared/TSB.logger.mqh"
#include "../Shared/TSB.persistence.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../State/StateManager.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Signals/EntrySignals.mqh"
#include "../Signals/ExitSignals.mqh"
#include "../Signals/StrategyRegistry.mqh"
#include "../Risk/RiskManagement.mqh"
#include "../Portfolio/Portfolio.mqh"
#include "../Execution/ExecutionOMS.mqh"
#include "../PositionManager/PositionManager.mqh"

static KernelConfig  g_kernel_cfg;
static KernelContext g_kernel_ctx;
static string        g_kernel_last_gate_reason    = "";
static bool          g_kernel_latency_high_logged = false;
static datetime      g_kernel_last_entry_bar      = 0;
static datetime      g_kernel_no_reentry_bar      = 0;
static ulong         g_kernel_last_deal_ticket    = 0;
static EntrySignal   g_kernel_retry_signals[];
static datetime      g_kernel_retry_bar           = 0;
static string        g_kernel_last_saved_core     = "";
static double        g_kernel_last_saved_peak     = 0.0;
static datetime      g_kernel_last_save_time      = 0;

inline void Kernel_ApplyAssetClassProfile(KernelConfig &cfg)
  {
   if(cfg.asset_class == AC_Futures)
     {
      if(cfg.distance_unit == DU_Auto)
         cfg.distance_unit = DU_Ticks;
      cfg.portfolio_allow_hedging         = false;
      cfg.enforce_single_strategy_netting = true;
      cfg.require_integer_volume          = true;
     }
   else if(cfg.asset_class == AC_Stocks)
     {
      if(cfg.distance_unit == DU_Auto)
         cfg.distance_unit = DU_Ticks;
      cfg.portfolio_allow_hedging         = false;
      cfg.enforce_single_strategy_netting = true;
      cfg.require_integer_volume          = true;
     }
   else if(cfg.asset_class == AC_Forex)
     {
      if(cfg.distance_unit == DU_Auto)
         cfg.distance_unit = DU_Points;
     }

   cfg.market_cfg.distance_unit   = cfg.distance_unit;
   cfg.exec_pol.distance_unit     = cfg.distance_unit;
   cfg.pm_cfg.trail.distance_unit = cfg.distance_unit;
   cfg.pm_cfg.allow_hedging       = cfg.portfolio_allow_hedging;
  }

inline string Kernel_SafePersistText(const string raw)
  {
   string out = raw;
   StringReplace(out, "\r", " ");
   StringReplace(out, "\n", " ");
   StringReplace(out, ";", "_");
   StringReplace(out, "=", "_");
   return(out);
  }

inline string Kernel_BuildStateCorePayload(const Telemetry &st)
  {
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

inline string Kernel_BuildStatePayload()
  {
   Telemetry st;
   State_Get(st);
   return(Kernel_BuildStateCorePayload(st) + StringFormat("PEAK_EQ=%.6f\n", st.peak_equity));
  }

inline ulong Kernel_MagicBase()
  {
   return(TSB::MagicBase(g_kernel_cfg.magic_base));
  }

inline void Kernel_SaveState(const bool force = false)
  {
   if(!g_kernel_cfg.persist_state || !StateStore_HasStore() || g_kernel_ctx.symbol == "")
      return;

   Telemetry st;
   State_Get(st);
   const string   core = Kernel_BuildStateCorePayload(st);
   const datetime now  = Platform_GetServerTime();
   const bool     core_changed = (core != g_kernel_last_saved_core);
   const double   peak_diff    = MathAbs(st.peak_equity - g_kernel_last_saved_peak);
   const bool     peak_changed = (peak_diff > 1e-6);

   if(!force && !core_changed)
     {
      if(!peak_changed)
         return;
      // Throttle PEAK_EQ-only disk writes during trending equity runs (10s or 0.1% jump).
      const double min_delta = MathMax(1.0, g_kernel_last_saved_peak * 0.001);
      const bool   time_due  = (g_kernel_last_save_time <= 0 || now <= 0 || ((long)now - (long)g_kernel_last_save_time) >= 10);
      if(peak_diff < min_delta && !time_due)
         return;
     }

   const string payload = core + StringFormat("PEAK_EQ=%.6f\n", st.peak_equity);
   const string key     = StateStore_MakeKey(g_kernel_ctx.symbol, Kernel_MagicBase());
   if(StateStore_Save(key, payload))
     {
      g_kernel_last_saved_core = core;
      g_kernel_last_saved_peak = st.peak_equity;
      g_kernel_last_save_time  = now;
     }
  }

inline bool Kernel_LoadState(const datetime now)
  {
   if(!g_kernel_cfg.persist_state || !StateStore_HasStore() || g_kernel_ctx.symbol == "")
      return(false);
   const string key = StateStore_MakeKey(g_kernel_ctx.symbol, Kernel_MagicBase());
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

   if(!has_ver)
      return(false);

   // Allow user to clear input-driven start_paused / start_kill via EA Inputs without lockout.
   if(paused && pause_reason == "INPUT_START_PAUSED" && !g_kernel_cfg.start_paused)
     {
      paused       = false;
      pause_reason = "";
     }
   if(kill_active && kill_reason == "INPUT_START_KILL" && !g_kernel_cfg.start_kill)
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
   g_kernel_last_saved_core = Kernel_BuildStateCorePayload(st_after);
   g_kernel_last_saved_peak = st_after.peak_equity;
   g_kernel_last_save_time  = now;
   Kernel_Log("STATE_RESTORED", StringFormat("key=%s day_eq=%.2f peak_eq=%.2f tracks=%d defers=%d kill=%d",
              key, day_start_eq, peak_eq, track_cnt, def_cnt, (kill_active ? 1 : 0)));
   return(true);
  }

inline void Kernel_GetContext(KernelContext &out)
  {
   out = g_kernel_ctx;
  }

inline void Kernel_MergeSignal(EntrySignal &signals[], int &sig_count, const EntrySignal &cand)
  {
   for(int i = 0; i < sig_count; ++i)
     {
      if(signals[i].symbol == cand.symbol &&
         signals[i].side == cand.side &&
         signals[i].strategy_tag == cand.strategy_tag)
        {
         signals[i] = cand;
         return;
        }
     }
   ArrayResize(signals, sig_count + 1);
   signals[sig_count] = cand;
   sig_count++;
  }

inline void Kernel_TriggerKill(const string reason)
  {
   State_SetKill(true, reason);
   PM_ResetForcedBackoff();
   const datetime now = Platform_GetServerTime();
   Logger_SetTime(now);
   Kernel_Log("KILL_ON", StringFormat("reason=%s", reason));
   if(Platform_IsConnected())
     {
      ReconcileReport rep;
      Exec_Reconcile(rep);
      if(Platform_IsTradeAllowed() && Exec_HasOpenExposure(g_kernel_ctx.symbol))
         PM_ExecuteForcedWithBackoff(g_kernel_ctx.symbol, XR_Kill, reason, now);
     }
   Kernel_SaveState(true);
  }

inline void Kernel_ClearKill(const string reason = "MANUAL")
  {
   State_SetKill(false, "");
   PM_ResetForcedBackoff();
   Logger_SetTime(Platform_GetServerTime());
   Kernel_Log("KILL_OFF", StringFormat("reason=%s", reason));
   Kernel_SaveState(true);
  }

inline void Kernel_ResetErrorStorm(const string reason = "MANUAL")
  {
   State_ResetErrorStorm();
   Logger_SetTime(Platform_GetServerTime());
   Kernel_Log("ERROR_STORM_RESET", StringFormat("reason=%s", reason));
   Kernel_SaveState(true);
  }

inline void Kernel_ResetTotalDD(const string reason = "MANUAL")
  {
   State_ResetTotalDD();
   Logger_SetTime(Platform_GetServerTime());
   Kernel_Log("TOTAL_DD_RESET", StringFormat("reason=%s", reason));
   Kernel_SaveState(true);
  }

inline void Kernel_TogglePause(const bool paused, const string reason = "")
  {
   State_SetPause(paused, reason);
   Logger_SetTime(Platform_GetServerTime());
   Kernel_Log("PAUSE_TOGGLE", StringFormat("paused=%d reason=%s", (paused ? 1 : 0), reason));
   Kernel_SaveState(true);
  }

inline bool Kernel_Init(const KernelConfig &cfg)
  {
   if(!Platform_HasAdapter())
      return(false);

   g_kernel_cfg = cfg;
   Kernel_ApplyAssetClassProfile(g_kernel_cfg);

   const datetime now    = Platform_GetServerTime();
   const ulong    seed   = (now > 0 ? (ulong)now : Platform_GetTickCountMs());
   const string   run_id = StringFormat("R%llu", seed);

   Logger_SetTime(now);
   Logger_Init(run_id, g_kernel_cfg.log_to_file);

   g_kernel_ctx.Reset();
   g_kernel_ctx.symbol    = (g_kernel_cfg.symbol != "" ? g_kernel_cfg.symbol : Platform_GetDefaultSymbol());
   g_kernel_ctx.timeframe = (g_kernel_cfg.timeframe != TF_CURRENT ? g_kernel_cfg.timeframe : Platform_GetDefaultTimeframe());
   g_kernel_ctx.run_id    = run_id;
   g_kernel_ctx.now       = now;

   g_kernel_last_gate_reason    = "";
   g_kernel_latency_high_logged = false;
   g_kernel_last_entry_bar      = 0;
   g_kernel_no_reentry_bar      = 0;
   g_kernel_last_deal_ticket    = 0;
   g_kernel_last_saved_core     = "";
   g_kernel_last_saved_peak     = 0.0;
   g_kernel_last_save_time      = 0;
   ArrayResize(g_kernel_retry_signals, 0);
   g_kernel_retry_bar           = 0;

   Market_Configure(g_kernel_cfg.market_cfg);
   Market_ClearCache();
   Exec_ClearCache();
   Exec_SetScope(g_kernel_ctx.symbol, Kernel_MagicBase(), g_kernel_cfg.filter_magic);
   Exec_SetPolicy(g_kernel_cfg.exec_pol);
   PM_ClearState();
   Signals_BindMagicBaseAll(Kernel_MagicBase());
   Signals_ResetAll();

   const bool connected = Platform_IsConnected();
   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   const bool acc_ok = Platform_GetAccountInfo(equity, balance, margin_free);
   const bool valid_init_eq = (acc_ok && (connected || equity > 0.0));
   State_Init(g_kernel_cfg.state_cfg, (valid_init_eq ? equity : 0.0), now);

   if(g_kernel_cfg.start_paused)
     {
      State_SetPause(true, "INPUT_START_PAUSED");
      Kernel_Log("PAUSE_TOGGLE", "paused=1 reason=INPUT_START_PAUSED");
     }
   if(g_kernel_cfg.start_kill)
     {
      State_SetKill(true, "INPUT_START_KILL");
      Kernel_Log("KILL_ON", "reason=INPUT_START_KILL");
     }

   if(g_kernel_cfg.persist_state)
      Kernel_LoadState(now);
   if(valid_init_eq)
      State_UpdateAccount(equity, now);

   if(g_kernel_cfg.enforce_single_strategy_netting &&
      ArraySize(g_strategies) > 1 &&
      Platform_GetAccountMode() != AM_Hedging)
      Kernel_Log("KERNEL_WARN", StringFormat("sym=%s msg=NETTING_MULTI_STRATEGY_GUARD strategies=%d",
                 g_kernel_ctx.symbol, ArraySize(g_strategies)));

   if(!Market_InitSymbol(g_kernel_ctx.symbol, g_kernel_ctx.timeframe))
      Kernel_Log("KERNEL_WARN", StringFormat("sym=%s msg=PRELOAD_INCOMPLETE", g_kernel_ctx.symbol));

   ReconcileReport rep;
   if(Exec_Reconcile(rep))
      PM_PruneTracks();
   Kernel_SaveState(true);

   g_kernel_ctx.initialized = true;
   Kernel_Log("KERNEL_INIT", StringFormat("sym=%s tf=%d entry_blocks=%d exit_blocks=%d equity=%.2f magic_base=%llu",
              g_kernel_ctx.symbol, (int)g_kernel_ctx.timeframe,
              Signals_EntryBlockCount(), Signals_ExitBlockCount(),
              equity, Kernel_MagicBase()));
   return(true);
  }

inline bool Kernel_Deinit(const int reason = 0)
  {
   if(g_kernel_ctx.initialized)
     {
      Kernel_SaveState(true);
      Logger_SetTime(Platform_GetServerTime());
      Telemetry st;
      State_Get(st);
      Kernel_Log("KERNEL_DEINIT", StringFormat("reason=%d ticks=%d entries=%d exits=%d pnl=%.2f errors=%d",
                 reason, st.ticks_processed, st.entries_sent, st.exits_sent,
                 st.cum_pnl, st.total_errors));
     }
   g_kernel_ctx.initialized = false;
   ArrayResize(g_kernel_retry_signals, 0);
   g_kernel_retry_bar = 0;
   Logger_Deinit();
   return(true);
  }

inline bool Kernel_RunCycleBody(const bool from_timer)
  {
   if(!from_timer)
      State_IncTick();

   const string    sym        = g_kernel_ctx.symbol;
   const Timeframe tf         = g_kernel_ctx.timeframe;
   const ulong     magic_base = Kernel_MagicBase();

   // 1. Reconcile broker vs OMS cache (single source of truth, scoped to this instance).
   const datetime server_now = Platform_GetServerTime();
   Logger_SetTime(server_now);

   ReconcileReport recon;
   Exec_Reconcile(recon);

   // 2. Refresh connectivity, trade permissions, and account metrics (guard offline equity==0).
   const bool connected = Platform_IsConnected();
   if(!connected)
      State_AddHealth(HF_Disconnected);
   else
      State_ClearHealth(HF_Disconnected);

   if(!Platform_IsTradeAllowed())
      State_AddHealth(HF_TradeDisabled);
   else
      State_ClearHealth(HF_TradeDisabled);

   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   if(Platform_GetAccountInfo(equity, balance, margin_free) && (connected || equity > 0.0))
      State_UpdateAccount(equity, server_now);

   // 3. Snapshot market data & log tick latency transitions (edge-triggered).
   MarketSnapshot mkt;
   const bool snap_ok = Market_Snapshot(sym, mkt, server_now);
   State_RecordLatency(mkt.latency_ms);
   const bool latency_high = State_HasHealth((uint)HF_LatencyHigh);
   if(latency_high && !g_kernel_latency_high_logged)
     {
      g_kernel_latency_high_logged = true;
      Kernel_Log("HEALTH_LATENCY_WARN", StringFormat("sym=%s latency_ms=%llu", sym, mkt.latency_ms));
     }
   else if(!latency_high)
     {
      g_kernel_latency_high_logged = false;
     }

   if(!snap_ok || !mkt.data_valid)
      State_AddHealth(HF_DataStale);
   else
      State_ClearHealth(HF_DataStale);

   if(snap_ok && g_kernel_cfg.exec_pol.max_spread_pts > 0.0 &&
      mkt.spread_units > g_kernel_cfg.exec_pol.max_spread_pts)
      State_AddHealth(HF_SpreadTooWide);
   else if(snap_ok)
      State_ClearHealth(HF_SpreadTooWide);

   if(snap_ok && mkt.contract_expiring)
      State_AddHealth(HF_ContractExpiring);
   else if(snap_ok)
      State_ClearHealth(HF_ContractExpiring);

   g_kernel_ctx.now             = (mkt.time > 0 ? mkt.time : server_now);
   g_kernel_ctx.is_session_open = mkt.session_open;
   g_kernel_ctx.spread          = mkt.spread_units;

   State_MaybeLogTelemetry(server_now);

   // 4. Gate Pass A (before PM): Kill flattens scoped exposure with shared retry backoff when online.
   Telemetry st;
   State_Get(st);
   if(st.kill_active)
     {
      if(!State_HasHealth((uint)HF_Disconnected | (uint)HF_TradeDisabled))
        {
         if(Exec_HasOpenExposure(sym))
            PM_ExecuteForcedWithBackoff(sym, XR_Kill, st.kill_reason, server_now);
         else
            PM_ResetForcedBackoff();
        }
      return(true);
     }

   // Always invoke PM_Step so non-quote housekeeping (ErrorStorm exits, pending TTL) runs on stale/quiet symbols.
   PMStepResult pm_res;
   PMConfig live_pm = g_kernel_cfg.pm_cfg;
   live_pm.allow_hedging = (g_kernel_cfg.portfolio_allow_hedging && mkt.account_mode == AM_Hedging);
   PM_Step(sym, tf, mkt, server_now, live_pm, pm_res);

   const datetime cur_bar_time = Market_BarTime(sym, tf, 0);

   // Prevent same-bar opposite re-entry unconditionally BEFORE Gate Pass B so transient skips cannot lose it.
   if(pm_res.exits_executed > 0 && !pm_res.reverse_requested)
     {
      ArrayResize(g_kernel_retry_signals, 0);
      g_kernel_retry_bar = 0;
      if(cur_bar_time > 0)
        {
         g_kernel_last_entry_bar = cur_bar_time;
         g_kernel_no_reentry_bar = cur_bar_time;
        }
      return(true);
     }

   // 5. Gate Pass B (before Entry): enforce ALL gates.
   State_Get(st);
   string block_reason = "";
   if(st.kill_active)
      block_reason = "KILL_ACTIVE";
   else if(st.paused)
      block_reason = "PAUSED";
   else if(State_HasHealth((uint)HF_Disconnected))
      block_reason = "DISCONNECTED";
   else if(State_HasHealth((uint)HF_TradeDisabled))
      block_reason = "TRADE_DISABLED";
   else if(!snap_ok || !mkt.data_valid || State_HasHealth((uint)HF_DataStale))
      block_reason = "DATA_STALE";
   else if(!mkt.session_open)
      block_reason = "SESSION_CLOSED";
   else if(!mkt.entry_window_open)
      block_reason = "ENTRY_CUTOFF";
   else if(State_HasHealth((uint)HF_ContractExpiring))
      block_reason = "CONTRACT_EXPIRING";
   else if(State_HasHealth((uint)HF_SpreadTooWide))
      block_reason = "SPREAD_TOO_WIDE";
   else if(State_HasHealth((uint)HF_DailyDDReached))
      block_reason = "DAILY_DD_REACHED";
   else if(State_HasHealth((uint)HF_TotalDDReached))
      block_reason = "TOTAL_DD_REACHED";
   else if(State_HasHealth((uint)HF_ErrorStorm))
      block_reason = "ERROR_STORM";
   else if(State_HasHealth((uint)HF_ReconcileMismatch))
      block_reason = "RECON_MISMATCH";

   if(block_reason != "")
     {
      if(block_reason != g_kernel_last_gate_reason)
        {
         g_kernel_last_gate_reason = block_reason;
         Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=%s health=%s",
                    sym, block_reason, TSB::HealthMaskToString(st.health_mask)));
        }
      return(true);
     }
   g_kernel_last_gate_reason = "";

   if(cur_bar_time != g_kernel_retry_bar)
     {
      ArrayResize(g_kernel_retry_signals, 0);
      g_kernel_retry_bar = 0;
     }

   const bool bar_blocked =
      (cur_bar_time > 0 && cur_bar_time == g_kernel_no_reentry_bar) ||
      (g_kernel_cfg.entry_on_new_bar_only && cur_bar_time > 0 && cur_bar_time == g_kernel_last_entry_bar);

   const bool has_retry = (ArraySize(g_kernel_retry_signals) > 0 && cur_bar_time > 0 && cur_bar_time == g_kernel_retry_bar);
   if(bar_blocked && !pm_res.reverse_requested && !has_retry)
      return(true);

   // 6. Entry Pipeline: Signals -> Risk -> Portfolio -> Execution.
   EntrySignal signals[];
   int sig_count = 0;
   if(!bar_blocked)
      sig_count = Signals_FindEntries(sym, tf, mkt, signals);

   // Merge reversal signals without creating duplicate same-bar entries.
   if(pm_res.reverse_requested)
     {
      for(int ri = 0; ri < pm_res.reverse_count; ++ri)
        {
         if(pm_res.reverse_signals[ri].side == ES_Long || pm_res.reverse_signals[ri].side == ES_Short)
            Kernel_MergeSignal(signals, sig_count, pm_res.reverse_signals[ri]);
        }
     }

   // Merge same-bar queued retry signals, refreshing market entry/SL/TP to live quotes.
   if(has_retry)
     {
      const int rq = ArraySize(g_kernel_retry_signals);
      for(int qi = 0; qi < rq; ++qi)
        {
         EntrySignal rs = g_kernel_retry_signals[qi];
         if(rs.order_kind == OK_Market && rs.entry_price > 0.0 && (rs.side == ES_Long || rs.side == ES_Short))
           {
            const bool   r_long  = (rs.side == ES_Long);
            const double sl_dist = MathAbs(rs.entry_price - rs.sl_price);
            const double tp_dist = (rs.tp_price > 0.0 ? MathAbs(rs.tp_price - rs.entry_price) : 0.0);
            const double live_px = TSB::NormalizePrice(r_long ? mkt.ask : mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
            rs.entry_price = live_px;
            if(sl_dist > 0.0)
               rs.sl_price = TSB::NormalizePrice(r_long ? (live_px - sl_dist) : (live_px + sl_dist), mkt.meta.tick_size, mkt.meta.digits);
            if(tp_dist > 0.0)
               rs.tp_price = TSB::NormalizePrice(r_long ? (live_px + tp_dist) : (live_px - tp_dist), mkt.meta.tick_size, mkt.meta.digits);
           }
         Kernel_MergeSignal(signals, sig_count, rs);
        }
      ArrayResize(g_kernel_retry_signals, 0);
      g_kernel_retry_bar = 0;
     }

   if(sig_count <= 0)
     {
      if(cur_bar_time > 0)
         g_kernel_last_entry_bar = cur_bar_time;
      return(true);
     }

   for(int i = 0; i < sig_count; ++i)
     {
      Kernel_Log("ENTRY_SIGNAL", StringFormat("sym=%s side=%d strength=%d tag=%s",
                 signals[i].symbol, (int)signals[i].side,
                 signals[i].strength_0_100, signals[i].strategy_tag));
     }

   RiskContext rc;
   Risk_Bootstrap(rc,
                  g_kernel_cfg.risk_per_trade_pct,
                  g_kernel_cfg.min_rr,
                  g_kernel_cfg.min_stop_pts,
                  g_kernel_cfg.max_margin_pct,
                  g_kernel_cfg.distance_unit,
                  g_kernel_cfg.max_volume_cap,
                  g_kernel_cfg.require_integer_volume,
                  g_kernel_cfg.round_turn_cost_per_lot);
   OrderIntent intents[];
   bool risk_retryable = false;
   if(Risk_BuildIntents(rc, signals, magic_base, intents, risk_retryable) <= 0)
     {
      if(risk_retryable && cur_bar_time > 0)
        {
         ArrayResize(g_kernel_retry_signals, sig_count);
         for(int qi = 0; qi < sig_count; ++qi)
            g_kernel_retry_signals[qi] = signals[qi];
         g_kernel_retry_bar = cur_bar_time;
        }
      else if(cur_bar_time > 0)
        {
         g_kernel_last_entry_bar = cur_bar_time;
        }
      return(true);
     }

   PositionInfo existing[];
   Exec_GetCachedPositions("", existing);
   OrderInfo pending[];
   Exec_GetCachedOrders("", pending);

   double open_risk_amount = 0.0;
   const double rt_cost = g_kernel_cfg.round_turn_cost_per_lot;
   const int n_ex = ArraySize(existing);
   for(int i = 0; i < n_ex; ++i)
     {
      SymbolMeta emeta;
      if(Market_GetCachedMeta(existing[i].symbol, server_now, emeta))
         open_risk_amount += Risk_CalcPositionRiskAmount(existing[i], emeta, rt_cost);
     }
   const int n_pd = ArraySize(pending);
   for(int i = 0; i < n_pd; ++i)
     {
      SymbolMeta pmeta;
      if(Market_GetCachedMeta(pending[i].symbol, server_now, pmeta))
         open_risk_amount += Risk_CalcOrderRiskAmount(pending[i], pmeta, rt_cost);
     }

   PortfolioState ps;
   ps.open_positions                  = n_ex + n_pd;
   ps.max_concurrent                  = g_kernel_cfg.portfolio_max_concurrent;
   ps.max_per_symbol                  = g_kernel_cfg.portfolio_max_per_symbol;
   ps.allow_hedging_symbol            = (g_kernel_cfg.portfolio_allow_hedging && mkt.account_mode == AM_Hedging);
   ps.account_equity                  = (rc.equity > 0.0 ? rc.equity : st.current_equity);
   ps.open_risk_amount                = open_risk_amount;
   ps.max_total_open_risk_pct         = g_kernel_cfg.portfolio_max_open_risk_pct;
   ps.enforce_single_strategy_netting = g_kernel_cfg.enforce_single_strategy_netting;

   OrderIntent approved[];
   const int approved_count = Portfolio_SelectIntents(intents, ps, existing, pending, approved);
   if(approved_count <= 0)
     {
      if(cur_bar_time > 0)
         g_kernel_last_entry_bar = cur_bar_time;
      return(true);
     }

   bool any_retryable = risk_retryable;
   for(int i = 0; i < approved_count; ++i)
     {
      ExecRequest req;
      req.sig        = approved[i].sig;
      req.lots       = approved[i].sizing.lots;
      req.price      = Exec_IsPendingOrderKind(approved[i].sig.order_kind)
                       ? approved[i].sig.entry_price
                       : 0.0;
      req.sl         = approved[i].sizing.sl_price;
      req.tp         = approved[i].sizing.tp_price;
      req.magic      = approved[i].magic;
      req.comment    = approved[i].comment;
      req.expiration = (approved[i].sig.ttl_sec > 0 ? (server_now + approved[i].sig.ttl_sec) : 0);

      ExecReport report = Exec_PlaceEntry(g_kernel_cfg.exec_pol, req);
      State_RecordExec(report.ret);
      if(report.ret.code == RC_OK && report.bracket_status == BRK_FAILED)
         State_RecordError(RetMake(RC_RETRYABLE, report.ret.last_error, "BRACKET_UNVERIFIED"));
      if(report.ret.code == RC_RETRYABLE ||
         report.ret.msg == "SPREAD_TOO_WIDE" ||
         report.ret.msg == "SPREAD_TOO_WIDE_RETRY")
        {
         any_retryable = true;
         if(cur_bar_time > 0)
           {
            const int rq = ArraySize(g_kernel_retry_signals);
            ArrayResize(g_kernel_retry_signals, rq + 1);
            g_kernel_retry_signals[rq] = approved[i].sig;
            g_kernel_retry_bar = cur_bar_time;
           }
        }
     }

   if(!any_retryable && cur_bar_time > 0)
      g_kernel_last_entry_bar = cur_bar_time;

   if(Exec_IsDirty())
     {
      ReconcileReport post_entry;
      Exec_Reconcile(post_entry);
     }

   return(true);
  }

inline bool Kernel_RunCycle(const bool from_timer)
  {
   if(!g_kernel_ctx.initialized)
      return(false);

   Market_BeginCycleCache();
   const bool ok = Kernel_RunCycleBody(from_timer);
   Market_EndCycleCache();
   Kernel_SaveState();
   return(ok);
  }

inline bool Kernel_Tick()
  {
   return(Kernel_RunCycle(false));
  }

inline bool Kernel_Timer()
  {
   return(Kernel_RunCycle(true));
  }

// Platform-neutral trade/deal/order event handler (shells translate native callbacks to TradeEvent).
inline void Kernel_OnTradeEvent(const TradeEvent &ev)
  {
   if(!g_kernel_ctx.initialized)
      return;

   Logger_SetTime(Platform_GetServerTime());

   if(ev.type == TE_DealAdded && ev.deal_ticket > 0)
     {
      if(ev.deal_ticket == g_kernel_last_deal_ticket)
         return;

      DealInfo info;
      if(!Platform_GetDealInfo(ev.deal_ticket, info))
        {
         Exec_MarkDirty();
         return;
        }

      if(g_kernel_ctx.symbol != "" && info.symbol != g_kernel_ctx.symbol)
         return;

      if(g_kernel_cfg.filter_magic)
        {
         const ulong magic_base = Kernel_MagicBase();
         bool owned = TSB::IsOwnedMagic(info.magic, magic_base);
         if(!owned && info.position_id > 0)
           {
            if(Exec_HasCachedTicket(info.position_id))
              {
               owned = true;
              }
            else
              {
               ulong open_magic = 0;
               if(Platform_GetPositionOpenMagic(info.position_id, open_magic) &&
                  TSB::IsOwnedMagic(open_magic, magic_base))
                  owned = true;
              }
           }
         if(!owned)
            return;
        }

      g_kernel_last_deal_ticket = ev.deal_ticket;
      Exec_MarkDirty();
      if(info.direction == DEAL_DIR_IN)
        {
         const double entry_cost = info.swap + info.commission + info.fee;
         if(entry_cost != 0.0)
            State_RecordRealizedPnL(entry_cost);
        }
      else if(info.direction == DEAL_DIR_OUT ||
              info.direction == DEAL_DIR_INOUT ||
              info.direction == DEAL_DIR_OUT_BY)
        {
         const double net_pnl = info.profit + info.swap + info.commission + info.fee;
         State_RecordRealizedPnL(net_pnl);
         Kernel_Log("DEAL_CLOSED", StringFormat("sym=%s deal=%llu pos=%llu price=%.5f pnl=%.2f comm=%.2f fee=%.2f",
                    info.symbol, info.deal_ticket, info.position_id, info.price, net_pnl, info.commission, info.fee));
        }
      return;
     }

   if(ev.type == TE_OrderChanged || ev.type == TE_PositionChanged)
      Exec_MarkDirty();
  }

#endif // RUNTIMEKERNEL_MQH
