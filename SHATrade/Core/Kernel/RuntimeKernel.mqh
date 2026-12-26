//+------------------------------------------------------------------+
//| RuntimeKernel.mqh                                                |
//| Platform-neutral control plane: Reconcile->Gates->PM->Entry->Log |
//+------------------------------------------------------------------+
#ifndef RUNTIMEKERNEL_MQH
#define RUNTIMEKERNEL_MQH

#include "Kernel.types.mqh"
#include "Kernel.stateio.mqh"
#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Shared/TSB.logger.mqh"
#include "../Shared/TSB.persistence.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../State/StateManager.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Signals/SignalRegistry.mqh"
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
#ifndef TSB_SEEN_DEALS_CAP
#define TSB_SEEN_DEALS_CAP 256
#endif
static ulong         g_kernel_seen_deals[TSB_SEEN_DEALS_CAP];
static int           g_kernel_seen_deal_head      = 0;
static EntrySignal   g_kernel_retry_signals[];
static datetime      g_kernel_retry_bar           = 0;
static int           g_kernel_retry_count         = 0;
static bool          g_kernel_state_corrupt       = false;

inline bool Kernel_HasSeenDeal(const ulong deal_ticket)
  {
   for(int i = 0; i < TSB_SEEN_DEALS_CAP; ++i)
     {
      if(g_kernel_seen_deals[i] == deal_ticket)
         return(true);
     }
   return(false);
  }

inline void Kernel_MarkSeenDeal(const ulong deal_ticket)
  {
   g_kernel_seen_deals[g_kernel_seen_deal_head] = deal_ticket;
   g_kernel_seen_deal_head = (g_kernel_seen_deal_head + 1) % TSB_SEEN_DEALS_CAP;
  }

inline ulong Kernel_MagicBase()
  {
   return(TSB::MagicBase(g_kernel_cfg.magic_base));
  }

inline bool Kernel_SaveState(const bool force = false)
  {
   if(g_kernel_state_corrupt)
      return(false);
   return(Kernel_SaveStateImpl(g_kernel_cfg.persist_state, g_kernel_ctx.symbol, Kernel_MagicBase(),
                               force, g_kernel_last_entry_bar, g_kernel_no_reentry_bar, g_kernel_cfg.instance_id));
  }

inline StateLoadStatus Kernel_LoadState(const datetime now)
  {
   datetime loaded_entry = 0, loaded_no_reentry = 0;
   const StateLoadStatus st = Kernel_LoadStateImpl(g_kernel_cfg.persist_state, g_kernel_ctx.symbol, Kernel_MagicBase(),
                                                   g_kernel_cfg.start_paused, g_kernel_cfg.start_kill, now,
                                                   loaded_entry, loaded_no_reentry, g_kernel_cfg.filter_magic, g_kernel_cfg.instance_id);
   if(st == SLS_LOADED)
     {
      if(loaded_entry > 0)
         g_kernel_last_entry_bar = loaded_entry;
      if(loaded_no_reentry > 0)
         g_kernel_no_reentry_bar = loaded_no_reentry;
     }
   return(st);
  }

inline void Kernel_MergeSignal(EntrySignal &signals[], int &sig_count, const EntrySignal &cand, const bool overwrite = true)
  {
   for(int i = 0; i < sig_count; ++i)
     {
      if(signals[i].symbol == cand.symbol &&
         signals[i].side == cand.side &&
         signals[i].strategy_tag == cand.strategy_tag)
        {
         if(overwrite)
            signals[i] = cand;
         return;
        }
     }
   ArrayResize(signals, sig_count + 1);
   signals[sig_count] = cand;
   sig_count++;
  }

inline void Kernel_QueueRetrySignal(const EntrySignal &sig, const datetime bar_time)
  {
   if(bar_time <= 0)
      return;
   if(g_kernel_retry_bar != bar_time)
     {
      ArrayResize(g_kernel_retry_signals, 0);
      g_kernel_retry_bar   = bar_time;
      g_kernel_retry_count = 0;
     }
   if(g_kernel_retry_count >= 3)
      return;
   int rq = ArraySize(g_kernel_retry_signals);
   Kernel_MergeSignal(g_kernel_retry_signals, rq, sig);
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
      bool bs_open = true;
      const bool closed = (Platform_IsSessionOpen(g_kernel_ctx.symbol, bs_open) && !bs_open);
      if(!closed && Platform_IsTradeAllowed() && Exec_HasOpenExposure(g_kernel_ctx.symbol))
         PM_ExecuteForcedWithBackoff(g_kernel_ctx.symbol, XR_Kill, reason, now);
     }
   Kernel_SaveState(true);
  }

inline bool Kernel_IsStateCorrupt()
  {
   return(g_kernel_state_corrupt);
  }

inline void Kernel_ClearKill(const string reason = "MANUAL", const bool clear_quarantine = false)
  {
   if(g_kernel_state_corrupt)
     {
      if(clear_quarantine)
        {
         const string q_acct = Platform_GetAccountIdentity();
         const ulong  q_mb   = TSB::MagicBase(g_kernel_cfg.magic_base);
         const string q_key  = StateStore_MakeKey(g_kernel_ctx.symbol, q_mb, q_acct, g_kernel_cfg.instance_id);
         bool any_src = StateStore_Exists(q_key);
         string probe_raw = "";
         if(!any_src && StateStore_Load(q_key, probe_raw))
            any_src = true;
         if(!any_src && g_kernel_cfg.instance_id != "")
           {
            const string q_no_inst = StateStore_MakeKey(g_kernel_ctx.symbol, q_mb, q_acct);
            any_src = (StateStore_Exists(q_no_inst) || StateStore_Load(q_no_inst, probe_raw));
           }
         if(!any_src && q_acct != "")
           {
            const string q_leg = StateStore_MakeKey(g_kernel_ctx.symbol, q_mb);
            any_src = (StateStore_Exists(q_leg) || StateStore_Load(q_leg, probe_raw));
           }
         const bool has_src  = (g_kernel_cfg.persist_state && StateStore_HasStore() && g_kernel_ctx.symbol != "" && any_src);
         const bool arch_ok  = (!has_src || Kernel_ArchiveCorruptState(g_kernel_cfg.persist_state,
                                                                       g_kernel_ctx.symbol,
                                                                       TSB::MagicBase(g_kernel_cfg.magic_base),
                                                                       g_kernel_cfg.instance_id));
         if(!arch_ok)
           {
            Kernel_Log("KERNEL_WARN", StringFormat("msg=CLEAR_KILL_ARCHIVE_FAILED reason=%s", reason));
            return;
           }
         g_kernel_state_corrupt = false;
         Kernel_Log("STATE_QUARANTINE_CLEARED", StringFormat("reason=%s", reason));
        }
      else
        {
         Kernel_Log("KERNEL_WARN", StringFormat("msg=CLEAR_KILL_CORRUPT_PRESERVED reason=%s", reason));
         return;
        }
     }
   State_SetKill(false, "");
   Platform_ClearBrokerHalt();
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

// V466-10: Commit recovery nonce only after all requested operator resets complete and state is not quarantined.
inline bool Kernel_CommitRecoveryNonce(const string nonce)
  {
   if(nonce == "" || g_kernel_state_corrupt)
      return(false);
   Kernel_SetLastRecoveryNonce(nonce);
   const bool saved = Kernel_SaveState(true);
   if(!saved)
      Kernel_Log("RECOVERY_NONCE_SAVE_FAIL", StringFormat("nonce=%s", nonce));
   return(saved);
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
   if(!TSB::IsFinite(cfg.risk_per_trade_pct) || cfg.risk_per_trade_pct < 0.0 || cfg.risk_per_trade_pct > 100.0 ||
      !TSB::IsFinite(cfg.min_rr) || cfg.min_rr < 0.0 ||
      !TSB::IsFinite(cfg.min_stop_pts) || cfg.min_stop_pts < 0.0 ||
      !TSB::IsFinite(cfg.max_margin_pct) || cfg.max_margin_pct < 0.0 || cfg.max_margin_pct > 100.0 ||
      !TSB::IsFinite(cfg.max_volume_cap) || cfg.max_volume_cap < 0.0 ||
      !TSB::IsFinite(cfg.portfolio_max_open_risk_pct) || cfg.portfolio_max_open_risk_pct < 0.0 ||
      !TSB::IsFinite(cfg.round_turn_cost_per_lot) || cfg.round_turn_cost_per_lot < 0.0 ||
      !TSB::IsFinite(cfg.state_cfg.max_daily_dd_pct) || cfg.state_cfg.max_daily_dd_pct < 0.0 ||
      !TSB::IsFinite(cfg.state_cfg.max_total_dd_pct) || cfg.state_cfg.max_total_dd_pct < 0.0 ||
      !TSB::IsFinite(cfg.exec_pol.max_spread_pts) || cfg.exec_pol.max_spread_pts < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.max_spread_pts) || cfg.pm_cfg.trail.max_spread_pts < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.be_trigger_r) || cfg.pm_cfg.trail.be_trigger_r < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.be_buffer_pts) || cfg.pm_cfg.trail.be_buffer_pts < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.fixed_pts) || cfg.pm_cfg.trail.fixed_pts < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.atr_mult) || cfg.pm_cfg.trail.atr_mult < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.percent) || cfg.pm_cfg.trail.percent < 0.0 ||
      !TSB::IsFinite(cfg.pm_cfg.trail.min_move_pts) || cfg.pm_cfg.trail.min_move_pts < 0.0 ||
      cfg.portfolio_max_concurrent < 0 || cfg.portfolio_max_per_symbol < 0 ||
      !Market_IsCutoffConfigValid(cfg.market_cfg))
      return(false);

   g_kernel_cfg = cfg;
   Kernel_ApplyAssetClassProfile(g_kernel_cfg);

   const datetime now    = Platform_GetServerTime();
   const ulong    seed   = (now > 0 ? (ulong)now : Platform_GetTickCountMs());
   const string   id_tag = (g_kernel_cfg.instance_id != ""
                            ? TSB::SanitizeKey(g_kernel_cfg.instance_id)
                            : StringFormat("%llu", TSB::MagicBase(g_kernel_cfg.magic_base)));
   const string   run_id = StringFormat("R%llu_%s", seed, id_tag);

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
   g_kernel_seen_deal_head      = 0;
   for(int i = 0; i < TSB_SEEN_DEALS_CAP; ++i)
      g_kernel_seen_deals[i] = 0;
   Kernel_ResetStateSaveCache();
   ArrayResize(g_kernel_retry_signals, 0);
   g_kernel_retry_bar           = 0;
   g_kernel_retry_count         = 0;
   g_kernel_state_corrupt       = false;

   Market_Configure(g_kernel_cfg.market_cfg);
   Market_ClearCache();
   Exec_ClearCache();
   Exec_SetScope(g_kernel_ctx.symbol, Kernel_MagicBase(), g_kernel_cfg.filter_magic);
   Exec_SetPolicy(g_kernel_cfg.exec_pol);
   PM_ClearState();
   Signals_BindMagicBaseAll(Kernel_MagicBase());
   Signals_ResetAll();

   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   const bool acc_ok = Platform_GetAccountInfo(equity, balance, margin_free);
   const bool valid_init_eq = (acc_ok && TSB::IsFinite(equity) && equity > 0.0);
   State_Init(g_kernel_cfg.state_cfg, (valid_init_eq ? equity : 0.0), now);

   // Load persisted latches BEFORE applying start_paused/start_kill so input toggles cannot erase real latches.
   if(g_kernel_cfg.persist_state)
     {
      if(!StateStore_HasStore())
        {
         State_AddHealth(HF_StateSaveFailed);
         Kernel_Log("STATE_STORE_MISSING", StringFormat("sym=%s persist=1", g_kernel_ctx.symbol));
        }
      else
        {
         const StateLoadStatus load_st = Kernel_LoadState(now);
         if(load_st == SLS_CORRUPT)
           {
            g_kernel_state_corrupt = true;
            State_SetKill(true, "STATE_CORRUPT_QUARANTINED");
            Kernel_Log("KILL_ON", "reason=STATE_CORRUPT_QUARANTINED");
           }
        }
     }

   if(g_kernel_cfg.start_paused && !State_IsPaused())
     {
      State_SetPause(true, "INPUT_START_PAUSED");
      Kernel_Log("PAUSE_TOGGLE", "paused=1 reason=INPUT_START_PAUSED");
     }
   if(g_kernel_cfg.start_kill && !State_IsKillActive())
     {
      State_SetKill(true, "INPUT_START_KILL");
      Kernel_Log("KILL_ON", "reason=INPUT_START_KILL");
     }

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

   const bool suppress_broker_mut = (State_IsKillActive() || State_HasHealth((uint)HF_ErrorStorm));
   Platform_MaintainBroker(sym, magic_base, g_kernel_cfg.filter_magic, suppress_broker_mut);

   ReconcileReport recon;
   Exec_Reconcile(recon);

   // 2. Refresh connectivity, trade permissions, and account metrics (guard offline/transient equity==0).
   const bool connected = Platform_IsConnected();
   if(!connected)
      State_AddHealth(HF_Disconnected);
   else if(State_HasHealth((uint)HF_Disconnected))
     {
      State_ClearHealth(HF_Disconnected);
      Market_ClearCache();
     }

   if(!Platform_IsTradeAllowed())
      State_AddHealth(HF_TradeDisabled);
   else
      State_ClearHealth(HF_TradeDisabled);

   double equity = 0.0, balance = 0.0, margin_free = 0.0;
   const bool acc_ok = Platform_GetAccountInfo(equity, balance, margin_free);
   const bool valid_blowup_eq = (connected && TSB::IsFinite(balance) && balance > 0.0 &&
                                 (equity < 0.0 || (equity == 0.0 && recon.open_positions > 0)));
   if(acc_ok && TSB::IsFinite(equity) && (equity > 0.0 || valid_blowup_eq))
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

   g_kernel_ctx.now = (mkt.time > 0 ? mkt.time : server_now);
   State_MaybeLogTelemetry(server_now);

   // 4. Gate Pass A (before PM): Kill flattens scoped exposure with backoff when online & session open.
   const bool broker_closed = (mkt.meta.point > 0.0 && mkt.broker_session_known && !mkt.broker_session_open);
   if(State_IsKillActive())
     {
      // V464-25: Keep PM position tracks pruned during Kill without running strategy entries or trailing.
      PM_PruneTracks();
      if(!State_HasHealth((uint)HF_Disconnected | (uint)HF_TradeDisabled) && !broker_closed)
        {
         if(Exec_HasOpenExposure(sym))
            PM_ExecuteForcedWithBackoff(sym, XR_Kill, State_KillReason(), server_now);
         else
            PM_ResetForcedBackoff(sym);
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
      g_kernel_retry_bar   = 0;
      g_kernel_retry_count = 0;
      if(cur_bar_time > 0)
        {
         g_kernel_last_entry_bar = cur_bar_time;
         g_kernel_no_reentry_bar = cur_bar_time;
        }
      return(true);
     }

   // 5. Gate Pass B (before Entry): enforce ALL gates.
   string block_reason = "";
   if(State_IsKillActive())
      block_reason = "KILL_ACTIVE";
   else if(State_IsPaused())
      block_reason = "PAUSED";
   else if(State_HasHealth((uint)HF_Disconnected))
      block_reason = "DISCONNECTED";
   else if(State_HasHealth((uint)HF_TradeDisabled))
      block_reason = "TRADE_DISABLED";
   else if(!snap_ok || !mkt.data_valid || State_HasHealth((uint)HF_DataStale))
      block_reason = "DATA_STALE";
   else if(!mkt.broker_session_known)
      block_reason = "SESSION_UNKNOWN";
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
   else if(g_kernel_cfg.persist_state && State_HasHealth((uint)HF_StateSaveFailed))
      block_reason = "STATE_SAVE_FAILED";
   else if(g_kernel_cfg.block_on_high_latency && State_HasHealth((uint)HF_LatencyHigh))
      block_reason = "LATENCY_HIGH";

   if(block_reason != "")
     {
      if(block_reason != g_kernel_last_gate_reason)
        {
         g_kernel_last_gate_reason = block_reason;
         Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=%s health=%s",
                    sym, block_reason, TSB::HealthMaskToString(State_HealthMask())));
        }
      return(true);
     }
   g_kernel_last_gate_reason = "";

   if(cur_bar_time != g_kernel_retry_bar)
     {
      ArrayResize(g_kernel_retry_signals, 0);
      g_kernel_retry_bar   = 0;
      g_kernel_retry_count = 0;
     }

   const bool bar_time_missing = (g_kernel_cfg.entry_on_new_bar_only && cur_bar_time <= 0);
   const bool bar_no_reentry   = (cur_bar_time > 0 && cur_bar_time == g_kernel_no_reentry_bar);
   const bool bar_same_entry   = (g_kernel_cfg.entry_on_new_bar_only && cur_bar_time > 0 && cur_bar_time == g_kernel_last_entry_bar);
   const bool bar_blocked      = (bar_time_missing || bar_no_reentry || bar_same_entry);

   const bool has_retry = (ArraySize(g_kernel_retry_signals) > 0 && cur_bar_time > 0 && cur_bar_time == g_kernel_retry_bar);
   // P1-KN4: Never bypass missing bar_time or explicit non-reverse no_reentry_bar; reversals only bypass same-bar entry throttle.
   if(bar_time_missing)
      return(true);
   if(bar_blocked && !(pm_res.reverse_requested && !bar_no_reentry) && !(has_retry && !bar_no_reentry))
      return(true);

   // V466-19: Verify account info before stamping g_kernel_last_entry_bar or invoking Signals_FindEntries
   // so transient GetAccountInfo failures retry on the next tick of the same bar.
   if(!acc_ok)
     {
      Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=NO_ACCOUNT_INFO", sym));
      return(true);
     }

   // 6. Entry Pipeline: Signals -> Risk -> Portfolio -> Execution.
   EntrySignal signals[];
   int sig_count = 0;
   if(!bar_blocked)
     {
      sig_count = Signals_FindEntries(sym, tf, mkt, signals);
      // Mark bar evaluated immediately so partial retries cannot double-enter non-retryable strategies.
      if(cur_bar_time > 0)
         g_kernel_last_entry_bar = cur_bar_time;
     }

   // Merge reversal signals without creating duplicate same-bar entries.
   if(pm_res.reverse_requested)
     {
      for(int ri = 0; ri < pm_res.reverse_count; ++ri)
        {
         if(pm_res.reverse_signals[ri].side == ES_Long || pm_res.reverse_signals[ri].side == ES_Short)
           {
            EntrySignal rev_sig = pm_res.reverse_signals[ri];
            // V464-22: Reject unowned reverse magic AND stamp owned magic_base when magic == 0.
            if(magic_base > 0)
              {
               if(rev_sig.magic == 0)
                  rev_sig.magic = (rev_sig.strategy_tag != ""
                                   ? TSB::MagicFor(rev_sig.strategy_tag, magic_base)
                                   : TSB::MagicBase(magic_base));
               else if(!TSB::IsOwnedMagic(rev_sig.magic, magic_base))
                 {
                  Kernel_Log("KERNEL_UNOWNED_REV_MAGIC", StringFormat("sym=%s magic=%llu", rev_sig.symbol, rev_sig.magic));
                  continue;
                 }
              }
            Kernel_MergeSignal(signals, sig_count, rev_sig);
           }
        }
     }

   // Merge same-bar queued retry signals, refreshing market entry/SL/TP to live quotes.
   if(has_retry)
     {
      g_kernel_retry_count++;
      const int rq = ArraySize(g_kernel_retry_signals);
      for(int qi = 0; qi < rq; ++qi)
        {
         EntrySignal rs = g_kernel_retry_signals[qi];
         if(rs.order_kind == OK_Market && rs.entry_price > 0.0 && (rs.side == ES_Long || rs.side == ES_Short))
           {
            const bool   r_long  = (rs.side == ES_Long);
            const double sl_dist = (rs.sl_price > 0.0 ? MathAbs(rs.entry_price - rs.sl_price) : 0.0);
            const double tp_dist = (rs.tp_price > 0.0 ? MathAbs(rs.tp_price - rs.entry_price) : 0.0);
            const double live_px = TSB::NormalizePrice(r_long ? mkt.ask : mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
            rs.entry_price = live_px;
            if(sl_dist > 0.0)
               rs.sl_price = TSB::NormalizePrice(r_long ? (live_px - sl_dist) : (live_px + sl_dist), mkt.meta.tick_size, mkt.meta.digits);
            if(tp_dist > 0.0)
               rs.tp_price = TSB::NormalizePrice(r_long ? (live_px + tp_dist) : (live_px - tp_dist), mkt.meta.tick_size, mkt.meta.digits);
           }
         else if(rs.order_kind != OK_Market && rs.entry_price > 0.0 && (rs.side == ES_Long || rs.side == ES_Short))
           {
            // V464-27: Drop stale non-market retry if TTL elapsed or live price crossed pending trigger.
            const bool ttl_expired = (rs.ttl_sec > 0 && g_kernel_retry_bar > 0 && server_now > g_kernel_retry_bar &&
                                      ((long)server_now - (long)g_kernel_retry_bar) > rs.ttl_sec);
            const bool r_long      = (rs.side == ES_Long);
            const bool crossed_lim = (rs.order_kind == OK_Limit && (r_long ? (rs.entry_price >= mkt.ask) : (rs.entry_price <= mkt.bid)));
            const bool crossed_stp = (rs.order_kind == OK_Stop  && (r_long ? (rs.entry_price <= mkt.ask) : (rs.entry_price >= mkt.bid)));
            if(ttl_expired || crossed_lim || crossed_stp)
              {
               Kernel_Log("KERNEL_RETRY_DROPPED_STALE", StringFormat("sym=%s kind=%d px=%.5f", rs.symbol, (int)rs.order_kind, rs.entry_price));
               continue;
              }
           }
         Kernel_MergeSignal(signals, sig_count, rs, false);
        }
      ArrayResize(g_kernel_retry_signals, 0);
     }

   if(sig_count <= 0)
      return(true);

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
                  g_kernel_cfg.round_turn_cost_per_lot,
                  equity,
                  margin_free);
   OrderIntent intents[];
   EntrySignal risk_retry_signals[];
   const int intent_cnt = Risk_BuildIntents(rc, signals, magic_base, intents, risk_retry_signals);
   const int rr_cnt     = ArraySize(risk_retry_signals);
   for(int qi = 0; qi < rr_cnt; ++qi)
      Kernel_QueueRetrySignal(risk_retry_signals[qi], cur_bar_time);
   if(intent_cnt <= 0)
      return(true);

   PositionInfo existing[];
   Exec_GetCachedPositions("", existing);
   OrderInfo pending[];
   Exec_GetCachedOrders("", pending);

   double open_risk_amount = 0.0;
   bool   risk_meta_missing = false;
   const double rt_cost = g_kernel_cfg.round_turn_cost_per_lot;
   const int n_ex = ArraySize(existing);
   for(int i = 0; i < n_ex; ++i)
     {
      SymbolMeta emeta;
      if(Market_GetCachedMeta(existing[i].symbol, server_now, emeta))
        {
         const double r_amt = Risk_CalcPositionRiskAmount(existing[i], emeta, rt_cost);
         if(!TSB::IsFinite(r_amt) || r_amt < 0.0)
            risk_meta_missing = true;
         else
            open_risk_amount += r_amt;
        }
      else
         risk_meta_missing = true;
     }
   const int n_pd = ArraySize(pending);
   for(int i = 0; i < n_pd; ++i)
     {
      SymbolMeta pmeta;
      if(Market_GetCachedMeta(pending[i].symbol, server_now, pmeta))
        {
         const double r_amt = Risk_CalcOrderRiskAmount(pending[i], pmeta, rt_cost);
         if(!TSB::IsFinite(r_amt) || r_amt < 0.0)
            risk_meta_missing = true;
         else
            open_risk_amount += r_amt;
        }
      else
         risk_meta_missing = true;
     }
   if(risk_meta_missing && g_kernel_cfg.portfolio_max_open_risk_pct > 0.0)
     {
      Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=PORTFOLIO_RISK_META_MISSING", sym));
      return(true);
     }

   PortfolioState ps;
   ps.open_positions                  = n_ex + n_pd;
   ps.max_concurrent                  = g_kernel_cfg.portfolio_max_concurrent;
   ps.max_per_symbol                  = g_kernel_cfg.portfolio_max_per_symbol;
   ps.allow_hedging_symbol            = (g_kernel_cfg.portfolio_allow_hedging && mkt.account_mode == AM_Hedging);
   ps.account_equity                  = (rc.equity > 0.0 ? rc.equity : State_CurrentEquity());
   ps.open_risk_amount                = open_risk_amount;
   ps.max_total_open_risk_pct         = g_kernel_cfg.portfolio_max_open_risk_pct;
   ps.enforce_single_strategy_netting = g_kernel_cfg.enforce_single_strategy_netting;

   OrderIntent approved[];
   const int approved_count = Portfolio_SelectIntents(intents, ps, existing, pending, approved);
   if(approved_count <= 0)
      return(true);

   bool   loop_placed_any       = false;
   double batch_reserved_margin = 0.0;
   double batch_initial_mf      = -1.0;
   for(int i = 0; i < approved_count; ++i)
     {
      const string ord_sym = (approved[i].sig.symbol != "" ? approved[i].sig.symbol : sym);
      double order_req_margin = 0.0;
      const bool loop_conn = Platform_IsConnected();
      if(!loop_conn)
         State_AddHealth(HF_Disconnected);
      if(!Platform_IsTradeAllowed())
         State_AddHealth(HF_TradeDisabled);
      if(State_IsKillActive() || State_IsPaused() ||
         State_HasHealth((uint)HF_ErrorStorm | (uint)HF_DailyDDReached | (uint)HF_TotalDDReached |
                         (uint)HF_Disconnected | (uint)HF_TradeDisabled) ||
         (g_kernel_cfg.persist_state && State_HasHealth((uint)HF_StateSaveFailed)))
         break;

      // V462-42: Always re-gate fresh market/spread/equity/margin including i == 0.
      if(i >= 0)
        {
         MarketSnapshot loop_mkt;
         if(!Market_Snapshot(ord_sym, loop_mkt) || !loop_mkt.data_valid ||
            !loop_mkt.broker_session_known || !loop_mkt.session_open ||
            !loop_mkt.entry_window_open || loop_mkt.contract_expiring ||
            (g_kernel_cfg.exec_pol.max_spread_pts > 0.0 && loop_mkt.spread_units > g_kernel_cfg.exec_pol.max_spread_pts))
           {
            Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_MARKET_OR_SPREAD_BLOCK", ord_sym));
            break;
           }
         double loop_eq = 0.0, loop_bal = 0.0, loop_mf = 0.0;
         if(Platform_GetAccountInfo(loop_eq, loop_bal, loop_mf) && TSB::IsFinite(loop_eq))
           {
            const bool loop_blowup = (loop_conn && TSB::IsFinite(loop_bal) && loop_bal > 0.0 &&
                                      (loop_eq < 0.0 ||
                                       (loop_eq == 0.0 && (recon.open_positions > 0 || loop_placed_any || Exec_HasOpenExposure(ord_sym)))));
            if(loop_eq > 0.0 || loop_blowup)
               State_UpdateAccount(loop_eq, server_now);
            if(loop_eq <= 0.0)
              {
               Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_NON_POSITIVE_EQUITY", ord_sym));
               break;
              }
            if(g_kernel_cfg.max_margin_pct > 0.0 && (!TSB::IsFinite(loop_mf) || loop_mf <= 0.0))
              {
               Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_NO_FREE_MARGIN", ord_sym));
               break;
              }
            if(g_kernel_cfg.max_margin_pct > 0.0 &&
               TSB::IsFinite(approved[i].sizing.lots) && approved[i].sizing.lots > 0.0)
              {
               double req_m = 0.0;
               const double live_side_px = (approved[i].sig.side == ES_Long ? loop_mkt.ask : loop_mkt.bid);
               const double est_px = ((approved[i].sig.order_kind == OK_Market && live_side_px > 0.0)
                                      ? live_side_px
                                      : (approved[i].sig.entry_price > 0.0 ? approved[i].sig.entry_price : live_side_px));
               if(est_px <= 0.0 ||
                  !Platform_CheckMargin(ord_sym, approved[i].sig.side, approved[i].sizing.lots, est_px, req_m) ||
                  !TSB::IsFinite(req_m) || req_m <= 0.0)
                 {
                  Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_MARGIN_CHECK_FAIL", ord_sym));
                  continue;
                 }
               if(batch_initial_mf < 0.0)
                  batch_initial_mf = loop_mf;
               const double batch_cap = batch_initial_mf * (g_kernel_cfg.max_margin_pct * 0.01);
               const double max_m = MathMin(loop_mf * (g_kernel_cfg.max_margin_pct * 0.01),
                                            MathMax(0.0, batch_cap - batch_reserved_margin));
               if(req_m > max_m + 1e-6)
                 {
                  Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_MARGIN_CAP req=%.2f max=%.2f",
                             ord_sym, req_m, max_m));
                  continue;
                 }
               order_req_margin = req_m;
              }
           }
         else
           {
            Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_NO_ACCOUNT_INFO", ord_sym));
            break;
           }
        }
      if(State_IsKillActive() || State_IsPaused() ||
         State_HasHealth((uint)HF_ErrorStorm | (uint)HF_DailyDDReached | (uint)HF_TotalDDReached |
                         (uint)HF_Disconnected | (uint)HF_TradeDisabled) ||
         (g_kernel_cfg.persist_state && State_HasHealth((uint)HF_StateSaveFailed)))
         break;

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
      req.expiration = (Exec_IsPendingOrderKind(approved[i].sig.order_kind) && server_now > 0 && approved[i].sig.ttl_sec > 0 ? (server_now + approved[i].sig.ttl_sec) : 0);

      ExecReport report = Exec_PlaceEntry(g_kernel_cfg.exec_pol, req);
      if(report.ret.code == RC_OK || report.position_ticket > 0 || report.unknown_outcome)
        {
         loop_placed_any = true;
         if(order_req_margin > 0.0)
            batch_reserved_margin += order_req_margin;
        }
      State_RecordExec(report.ret, report.bracket_status != BRK_FAILED);
      if(!report.unknown_outcome &&
         (report.ret.code == RC_RETRYABLE ||
          report.ret.msg == "SPREAD_TOO_WIDE" ||
          report.ret.msg == "SPREAD_TOO_WIDE_RETRY"))
         Kernel_QueueRetrySignal(approved[i].sig, cur_bar_time);
     }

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
      if(Kernel_HasSeenDeal(ev.deal_ticket))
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
            if(Exec_HasCachedPositionId(info.position_id))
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

      Kernel_MarkSeenDeal(ev.deal_ticket);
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
