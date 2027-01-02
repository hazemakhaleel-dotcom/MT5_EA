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
#include "../Shared/TSB.coordinator.mqh"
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
static ulong         g_kernel_seen_deals[64];
static int           g_kernel_seen_deal_head      = 0;
static EntrySignal   g_kernel_retry_signals[];
static datetime      g_kernel_retry_bar           = 0;
static int           g_kernel_retry_count         = 0;
static datetime      g_kernel_retry_not_before    = 0;
static bool          g_kernel_state_corrupt       = false;
static bool          g_kernel_coord_pub_valid     = false;
static datetime      g_kernel_coord_pub_time      = 0;
static string        g_kernel_coord_pub_key       = "";
static double        g_kernel_coord_pub_risk      = 0.0;
static double        g_kernel_coord_pub_margin    = 0.0;
static int           g_kernel_coord_pub_cnt       = -1;
static int           g_kernel_coord_pub_fxdir     = 0;
static int           g_kernel_coord_pub_ex        = -1;
static int           g_kernel_coord_pub_pd        = -1;

inline bool Kernel_HasSeenDeal(const ulong deal_ticket)
  {
   for(int i = 0; i < 64; ++i)
     {
      if(g_kernel_seen_deals[i] == deal_ticket)
         return(true);
     }
   return(false);
  }

inline void Kernel_MarkSeenDeal(const ulong deal_ticket)
  {
   g_kernel_seen_deals[g_kernel_seen_deal_head] = deal_ticket;
   g_kernel_seen_deal_head = (g_kernel_seen_deal_head + 1) % 64;
  }

inline ulong Kernel_MagicBase()
  {
   return(TSB::MagicBase(g_kernel_cfg.magic_base));
  }

inline void Kernel_SaveState(const bool force = false)
  {
   if(g_kernel_state_corrupt)
      return;
   Kernel_SaveStateImpl(g_kernel_cfg.persist_state, g_kernel_ctx.symbol, Kernel_MagicBase(),
                        force, g_kernel_last_entry_bar, g_kernel_no_reentry_bar);
  }

inline StateLoadStatus Kernel_LoadState(const datetime now)
  {
   datetime loaded_entry = 0, loaded_no_reentry = 0;
   const StateLoadStatus st = Kernel_LoadStateImpl(g_kernel_cfg.persist_state, g_kernel_ctx.symbol, Kernel_MagicBase(),
                                                   g_kernel_cfg.start_paused, g_kernel_cfg.start_kill, now,
                                                   loaded_entry, loaded_no_reentry, g_kernel_cfg.filter_magic);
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

inline void Kernel_QueueRetrySignal(const EntrySignal &sig, const datetime bar_time, const datetime now = 0)
  {
   if(bar_time <= 0)
      return;
   if(g_kernel_retry_bar != bar_time)
     {
      ArrayResize(g_kernel_retry_signals, 0);
      g_kernel_retry_bar        = bar_time;
      g_kernel_retry_count      = 0;
      g_kernel_retry_not_before = 0;
     }
   if(g_kernel_retry_count >= 3)
      return;
   int rq = ArraySize(g_kernel_retry_signals);
   Kernel_MergeSignal(g_kernel_retry_signals, rq, sig);
   g_kernel_retry_not_before = (now > 0 ? now + 2 : 0);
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

inline void Kernel_ClearKill(const string reason = "MANUAL", const bool clear_quarantine = false)
  {
   if(g_kernel_state_corrupt)
     {
      if(!clear_quarantine)
        {
         Kernel_Log("KERNEL_WARN", StringFormat("msg=CLEAR_KILL_CORRUPT_BLOCKED reason=%s", reason));
         return;
        }
      g_kernel_state_corrupt = false;
      Kernel_Log("STATE_QUARANTINE_CLEARED", StringFormat("reason=%s", reason));
     }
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

inline void Kernel_ResetDailyDD(const string reason = "MANUAL")
  {
   State_ResetDailyDD();
   Logger_SetTime(Platform_GetServerTime());
   Kernel_Log("DAILY_DD_RESET", StringFormat("reason=%s", reason));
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

   Logger_Init(run_id, g_kernel_cfg.log_to_file);
   Logger_SetTime(now);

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
   for(int i = 0; i < 64; ++i)
      g_kernel_seen_deals[i] = 0;
   Kernel_ResetStateSaveCache();
   ArrayResize(g_kernel_retry_signals, 0);
   g_kernel_retry_bar           = 0;
   g_kernel_retry_count         = 0;
   g_kernel_retry_not_before    = 0;
   g_kernel_state_corrupt       = false;
   g_kernel_coord_pub_valid     = false;
   g_kernel_coord_pub_time      = 0;
   g_kernel_coord_pub_key       = "";
   g_kernel_coord_pub_risk      = 0.0;
   g_kernel_coord_pub_margin    = 0.0;
   g_kernel_coord_pub_cnt       = -1;
   g_kernel_coord_pub_fxdir     = 0;
   g_kernel_coord_pub_ex        = -1;
   g_kernel_coord_pub_pd        = -1;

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
      const StateLoadStatus load_st = Kernel_LoadState(now);
      if(load_st == SLS_CORRUPT)
        {
         g_kernel_state_corrupt = true;
         State_SetKill(true, "STATE_CORRUPT_QUARANTINED");
         Kernel_Log("KILL_ON", "reason=STATE_CORRUPT_QUARANTINED");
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

inline void Kernel_PublishCoordinatorSlot(const string sym,
                                          const double open_risk_usd,
                                          const int open_count,
                                          const double margin_usd,
                                          const datetime now,
                                          const int fx_dir_override = 0,
                                          const bool force = false,
                                          const int ex_count = -1,
                                          const int pd_count = -1)
  {
   if(!g_kernel_cfg.coord_enable || !Coord_HasCoordinator())
      return;
   const string slot_key    = Kernel_StateKey(sym, Kernel_MagicBase());
   const double clean_risk  = MathMax(0.0, open_risk_usd);
   const double clean_mg    = MathMax(0.0, margin_usd);
   const int    clean_cnt   = MathMax(0, open_count);
   const int    refresh_sec = MathMax(5, g_kernel_cfg.coord_ttl_sec / 4);
   const bool   same_vals   = (g_kernel_coord_pub_valid &&
                               g_kernel_coord_pub_key == slot_key &&
                               MathAbs(clean_risk - g_kernel_coord_pub_risk) <= 1e-6 &&
                               MathAbs(clean_mg - g_kernel_coord_pub_margin) <= 1e-6 &&
                               clean_cnt == g_kernel_coord_pub_cnt &&
                               fx_dir_override == g_kernel_coord_pub_fxdir);
   const bool   within_ttl  = (now > 0 && g_kernel_coord_pub_time > 0 &&
                               now >= g_kernel_coord_pub_time &&
                               (now - g_kernel_coord_pub_time) < refresh_sec);
   if(!force && same_vals && within_ttl)
      return;

   CoordExposure slot;
   slot.slot_key      = slot_key;
   slot.symbol        = sym;
   slot.sector        = g_kernel_cfg.sector;
   slot.usd_fx_dir    = fx_dir_override;
   slot.margin_usd    = clean_mg;
   slot.open_risk_usd = clean_risk;
   slot.open_count    = clean_cnt;
   slot.updated_at    = now;
   if(Coord_Publish(Platform_GetAccountIdentity(), slot))
     {
      g_kernel_coord_pub_valid  = true;
      g_kernel_coord_pub_time   = now;
      g_kernel_coord_pub_key    = slot_key;
      g_kernel_coord_pub_risk   = clean_risk;
      g_kernel_coord_pub_margin = clean_mg;
      g_kernel_coord_pub_cnt    = clean_cnt;
      g_kernel_coord_pub_fxdir  = fx_dir_override;
      if(ex_count >= 0) g_kernel_coord_pub_ex = ex_count;
      if(pd_count >= 0) g_kernel_coord_pub_pd = pd_count;
     }
  }

inline void Kernel_RefreshCoordinatorHeartbeat(const string sym,
                                               const datetime now,
                                               const bool force = false)
  {
   if(!g_kernel_cfg.coord_enable || !Coord_HasCoordinator())
      return;
   PositionInfo hb_ex[];
   Exec_GetCachedPositions("", hb_ex);
   OrderInfo hb_pd[];
   Exec_GetCachedOrders("", hb_pd);

   double hb_risk             = 0.0;
   double local_fx_long_risk  = 0.0;
   double local_fx_short_risk = 0.0;
   const double rt_cost = g_kernel_cfg.round_turn_cost_per_lot;
   const int n_ex = ArraySize(hb_ex);
   for(int i = 0; i < n_ex; ++i)
     {
      SymbolMeta emeta;
      if(Market_GetCachedMeta(hb_ex[i].symbol, now, emeta))
        {
         const double r_amt = Risk_CalcPositionRiskAmount(hb_ex[i], emeta, rt_cost);
         if(TSB::IsFinite(r_amt) && r_amt > 0.0)
           {
            hb_risk += r_amt;
            if(g_kernel_cfg.usd_fx_dir != 0)
              {
               const int d = (hb_ex[i].is_long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
               if(d > 0) local_fx_long_risk += r_amt;
               else if(d < 0) local_fx_short_risk += r_amt;
              }
           }
        }
     }
   const int n_pd = ArraySize(hb_pd);
   for(int i = 0; i < n_pd; ++i)
     {
      SymbolMeta pmeta;
      if(Market_GetCachedMeta(hb_pd[i].symbol, now, pmeta))
        {
         const double r_amt = Risk_CalcOrderRiskAmount(hb_pd[i], pmeta, rt_cost);
         if(TSB::IsFinite(r_amt) && r_amt > 0.0)
           {
            hb_risk += r_amt;
            if(g_kernel_cfg.usd_fx_dir != 0)
              {
               const int d = (hb_pd[i].side == ES_Long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
               if(d > 0) local_fx_long_risk += r_amt;
               else if(d < 0) local_fx_short_risk += r_amt;
              }
           }
        }
     }
   int signed_fx_dir = 0;
   if(g_kernel_cfg.usd_fx_dir != 0)
     {
      if(local_fx_long_risk > 0.0 && local_fx_short_risk <= 0.0)
         signed_fx_dir = 1;
      else if(local_fx_short_risk > 0.0 && local_fx_long_risk <= 0.0)
         signed_fx_dir = -1;
      else if(n_ex > 0)
         signed_fx_dir = (hb_ex[0].is_long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
      else if(n_pd > 0)
         signed_fx_dir = (hb_pd[0].side == ES_Long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
     }

   const string slot_key    = Kernel_StateKey(sym, Kernel_MagicBase());
   const int    refresh_sec = MathMax(5, g_kernel_cfg.coord_ttl_sec / 4);
   const bool   within_ttl  = (now > 0 && g_kernel_coord_pub_time > 0 &&
                               now >= g_kernel_coord_pub_time &&
                               (now - g_kernel_coord_pub_time) < refresh_sec);
   if(!force && g_kernel_coord_pub_valid && g_kernel_coord_pub_key == slot_key &&
      n_ex == g_kernel_coord_pub_ex && n_pd == g_kernel_coord_pub_pd &&
      MathAbs(hb_risk - g_kernel_coord_pub_risk) <= 1e-6 &&
      signed_fx_dir == g_kernel_coord_pub_fxdir && within_ttl)
      return;

   double hb_margin = 0.0;
   for(int i = 0; i < n_ex; ++i)
     {
      double emg = 0.0;
      if(Platform_CheckMargin(hb_ex[i].symbol, (hb_ex[i].is_long ? ES_Long : ES_Short), hb_ex[i].volume, hb_ex[i].open_price, emg) &&
         TSB::IsFinite(emg) && emg > 0.0)
         hb_margin += emg;
     }
   for(int i = 0; i < n_pd; ++i)
     {
      double pmg = 0.0;
      if(Platform_CheckMargin(hb_pd[i].symbol, hb_pd[i].side, hb_pd[i].volume, hb_pd[i].price_open, pmg) &&
         TSB::IsFinite(pmg) && pmg > 0.0)
         hb_margin += pmg;
     }
   Kernel_PublishCoordinatorSlot(sym, hb_risk, n_ex + n_pd, hb_margin, now, signed_fx_dir, force, n_ex, n_pd);
  }

inline bool Kernel_Deinit(const int reason = 0)
  {
   if(g_kernel_ctx.initialized)
     {
      if(g_kernel_cfg.coord_enable && Coord_HasCoordinator())
         Coord_Remove(Platform_GetAccountIdentity(), Kernel_StateKey(g_kernel_ctx.symbol, Kernel_MagicBase()));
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
   g_kernel_retry_bar       = 0;
   g_kernel_coord_pub_valid = false;
   g_kernel_coord_pub_time  = 0;
   g_kernel_coord_pub_key   = "";
   g_kernel_coord_pub_ex    = -1;
   g_kernel_coord_pub_pd    = -1;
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

   // 2. Refresh connectivity, trade permissions, and account metrics (guard offline/transient equity==0).
   const bool connected = Platform_IsConnected();
   if(!connected)
      State_AddHealth(HF_Disconnected);
   else if(State_HasHealth((uint)HF_Disconnected))
     {
      State_ClearHealth(HF_Disconnected);
      Market_ClearCache();
     }

   if(g_kernel_cfg.persist_state && connected && Kernel_NeedsAccountStateReload())
     {
      const StateLoadStatus rl_st = Kernel_LoadState(server_now);
      if(rl_st == SLS_CORRUPT)
        {
         g_kernel_state_corrupt = true;
         State_SetKill(true, "STATE_CORRUPT_QUARANTINED");
         Kernel_Log("KILL_ON", "reason=STATE_CORRUPT_QUARANTINED");
        }
      else
        {
         if(g_kernel_cfg.start_paused && !State_IsPaused())
            State_SetPause(true, "INPUT_START_PAUSED");
         if(g_kernel_cfg.start_kill && !State_IsKillActive())
            State_SetKill(true, "INPUT_START_KILL");
         Exec_MarkDirty();
        }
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

   if(mkt.meta.point > 0.0 && mkt.contract_expiring)
      State_AddHealth(HF_ContractExpiring);
   else if(mkt.meta.point > 0.0)
      State_ClearHealth(HF_ContractExpiring);

   g_kernel_ctx.now = (mkt.time > 0 ? mkt.time : server_now);
   State_MaybeLogTelemetry(server_now);

   // 4. Gate Pass A (before PM): Kill flattens scoped exposure with backoff when online & session open.
   const bool broker_closed = (mkt.meta.point > 0.0 && mkt.broker_session_known && !mkt.broker_session_open);
   if(State_IsKillActive())
     {
      if(!State_HasHealth((uint)HF_Disconnected | (uint)HF_TradeDisabled) && !broker_closed)
        {
         if(Exec_HasOpenExposure(sym))
            PM_ExecuteForcedWithBackoff(sym, XR_Kill, State_KillReason(), server_now);
         else
            PM_ResetForcedBackoff(sym);
        }
      Kernel_RefreshCoordinatorHeartbeat(sym, server_now);
      return(true);
     }

   // Always invoke PM_Step so non-quote housekeeping (ErrorStorm exits, pending TTL) runs on stale/quiet symbols.
   PMStepResult pm_res;
   PMConfig live_pm = g_kernel_cfg.pm_cfg;
   live_pm.allow_hedging = (g_kernel_cfg.portfolio_allow_hedging && mkt.account_mode == AM_Hedging);
   PM_Step(sym, tf, mkt, server_now, live_pm, pm_res);
   Kernel_RefreshCoordinatorHeartbeat(sym, server_now);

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

   // 5. Gate Pass B (before Entry): enforce ALL gates before consuming bar-dedup slot.
   string block_reason = "";
   if(State_IsKillActive())
      block_reason = "KILL_ACTIVE";
   else if(State_IsPaused())
      block_reason = "PAUSED";
   else if(State_HasHealth((uint)HF_Disconnected))
      block_reason = "DISCONNECTED";
   else if(State_HasHealth((uint)HF_TradeDisabled))
      block_reason = "TRADE_DISABLED";
   else if(!acc_ok || !TSB::IsFinite(equity) || equity <= 0.0)
      block_reason = "NO_ACCOUNT_INFO";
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
   else if(State_HasHealth((uint)HF_StateSaveFailed))
      block_reason = "STATE_SAVE_FAILED";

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
      g_kernel_retry_bar        = 0;
      g_kernel_retry_count      = 0;
      g_kernel_retry_not_before = 0;
     }

   const bool bar_blocked =
      (cur_bar_time > 0 && cur_bar_time == g_kernel_no_reentry_bar) ||
      (g_kernel_cfg.entry_on_new_bar_only && (cur_bar_time <= 0 || cur_bar_time == g_kernel_last_entry_bar));

   const bool has_retry = (ArraySize(g_kernel_retry_signals) > 0 && cur_bar_time > 0 &&
                           cur_bar_time == g_kernel_retry_bar &&
                           (server_now <= 0 || server_now >= g_kernel_retry_not_before));
   if(bar_blocked && !pm_res.reverse_requested && !has_retry)
      return(true);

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
            Kernel_MergeSignal(signals, sig_count, pm_res.reverse_signals[ri]);
        }
     }

   // Merge same-bar queued retry signals, dropping stale or SL-crossed signals before rebasing.
   if(has_retry)
     {
      g_kernel_retry_count++;
      g_kernel_retry_not_before = 0;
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
            const bool crossed_sl = (sl_dist > 0.0 && (r_long ? (rs.sl_price >= live_px) : (rs.sl_price <= live_px)));
            if(crossed_sl || (sl_dist > 0.0 && MathAbs(live_px - rs.entry_price) > sl_dist))
              {
               Kernel_Log("RETRY_DROP_STALE", StringFormat("sym=%s tag=%s orig=%.5f live=%.5f",
                          rs.symbol, rs.strategy_tag, rs.entry_price, live_px));
               continue;
              }
            rs.entry_price = live_px;
            if(sl_dist > 0.0)
               rs.sl_price = TSB::NormalizePrice(r_long ? (live_px - sl_dist) : (live_px + sl_dist), mkt.meta.tick_size, mkt.meta.digits);
            if(tp_dist > 0.0)
               rs.tp_price = TSB::NormalizePrice(r_long ? (live_px + tp_dist) : (live_px - tp_dist), mkt.meta.tick_size, mkt.meta.digits);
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

   // Re-read equity/margin after any close/cancel in this cycle so reversals size accurately and respect DD breaches.
   if(pm_res.exits_executed > 0 || pm_res.cancels_executed > 0)
     {
      const bool acc_ok_post = Platform_GetAccountInfo(equity, balance, margin_free);
      if(!acc_ok_post || !TSB::IsFinite(equity) || equity <= 0.0)
         return(true);
      State_UpdateAccount(equity, server_now);
      if(State_IsKillActive() || State_HasHealth((uint)HF_DailyDDReached | (uint)HF_TotalDDReached))
         return(true);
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
   rc.sizing_mode               = g_kernel_cfg.sizing_mode;
   rc.max_single_trade_risk_pct = g_kernel_cfg.max_single_trade_risk_pct;
   rc.quiet_bar_risk_floor_usd  = g_kernel_cfg.quiet_bar_risk_floor_usd;
   rc.round_nearest_integer     = g_kernel_cfg.round_nearest_integer;
   rc.max_pos_margin_pct        = g_kernel_cfg.max_pos_margin_pct;
   rc.soft_brake_active         = State_IsSoftBrakeActive();
   rc.compute_unit_margin       = (g_kernel_cfg.portfolio_max_total_margin_pct > 0.0);
   OrderIntent intents[];
   EntrySignal risk_retry_signals[];
   const int intent_cnt = Risk_BuildIntents(rc, signals, magic_base, intents, risk_retry_signals);
   const int rr_cnt     = ArraySize(risk_retry_signals);
   for(int qi = 0; qi < rr_cnt; ++qi)
      Kernel_QueueRetrySignal(risk_retry_signals[qi], cur_bar_time, server_now);
   if(intent_cnt <= 0)
      return(true);

   PositionInfo existing[];
   Exec_GetCachedPositions("", existing);
   OrderInfo pending[];
   Exec_GetCachedOrders("", pending);

   double open_risk_amount    = 0.0;
   double local_margin_est    = 0.0;
   double local_fx_long_risk  = 0.0;
   double local_fx_short_risk = 0.0;
   bool   risk_meta_missing   = false;
   const bool   need_local_margin = (g_kernel_cfg.coord_enable || g_kernel_cfg.portfolio_max_total_margin_pct > 0.0);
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
           {
            open_risk_amount += r_amt;
            if(g_kernel_cfg.usd_fx_dir != 0 && r_amt > 0.0)
              {
               const int d = (existing[i].is_long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
               if(d > 0) local_fx_long_risk += r_amt;
               else if(d < 0) local_fx_short_risk += r_amt;
              }
           }
         double emg = 0.0;
         if(need_local_margin &&
            Platform_CheckMargin(existing[i].symbol, (existing[i].is_long ? ES_Long : ES_Short), existing[i].volume, existing[i].open_price, emg) &&
            TSB::IsFinite(emg) && emg > 0.0)
            local_margin_est += emg;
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
           {
            open_risk_amount += r_amt;
            if(g_kernel_cfg.usd_fx_dir != 0 && r_amt > 0.0)
              {
               const int d = (pending[i].side == ES_Long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
               if(d > 0) local_fx_long_risk += r_amt;
               else if(d < 0) local_fx_short_risk += r_amt;
              }
           }
         double pmg = 0.0;
         if(need_local_margin &&
            Platform_CheckMargin(pending[i].symbol, pending[i].side, pending[i].volume, pending[i].price_open, pmg) &&
            TSB::IsFinite(pmg) && pmg > 0.0)
            local_margin_est += pmg;
        }
      else
         risk_meta_missing = true;
     }
   if(risk_meta_missing && g_kernel_cfg.portfolio_max_open_risk_pct > 0.0)
     {
      Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=PORTFOLIO_RISK_META_MISSING", sym));
      return(true);
     }

   const double local_ag_risk = (g_kernel_cfg.sector == SEC_Grains ? open_risk_amount : 0.0);
   const int    local_ag_cnt  = (g_kernel_cfg.sector == SEC_Grains ? (n_ex + n_pd) : 0);

   int signed_fx_dir = 0;
   if(g_kernel_cfg.usd_fx_dir != 0)
     {
      if(local_fx_long_risk > 0.0 && local_fx_short_risk <= 0.0)
         signed_fx_dir = 1;
      else if(local_fx_short_risk > 0.0 && local_fx_long_risk <= 0.0)
         signed_fx_dir = -1;
      else if(n_ex > 0)
         signed_fx_dir = (existing[0].is_long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
      else if(n_pd > 0)
         signed_fx_dir = (pending[0].side == ES_Long ? g_kernel_cfg.usd_fx_dir : -g_kernel_cfg.usd_fx_dir);
     }
   Kernel_PublishCoordinatorSlot(sym, open_risk_amount, n_ex + n_pd, local_margin_est, server_now, signed_fx_dir, false, n_ex, n_pd);

   CoordTotals ct;
   if(g_kernel_cfg.coord_enable && Coord_HasCoordinator())
      Coord_ReadTotals(Platform_GetAccountIdentity(), Kernel_StateKey(sym, magic_base),
                       server_now, g_kernel_cfg.coord_ttl_sec, ct);

   double ps_step = 1.0, ps_min_lot = 1.0;
   SymbolMeta ps_meta;
   if(Market_GetCachedMeta(sym, server_now, ps_meta))
      Risk_ResolveLotConstraints(ps_meta, rc, ps_step, ps_min_lot);

   PortfolioState ps;
   ps.open_positions                  = n_ex + n_pd;
   ps.max_concurrent                  = g_kernel_cfg.portfolio_max_concurrent;
   ps.max_per_symbol                  = g_kernel_cfg.portfolio_max_per_symbol;
   ps.allow_hedging_symbol            = (g_kernel_cfg.portfolio_allow_hedging && mkt.account_mode == AM_Hedging);
   ps.account_equity                  = (rc.equity > 0.0 ? rc.equity : State_CurrentEquity());
   ps.open_risk_amount                = open_risk_amount;
   ps.max_total_open_risk_pct         = g_kernel_cfg.portfolio_max_open_risk_pct;
   ps.enforce_single_strategy_netting = g_kernel_cfg.enforce_single_strategy_netting;
   ps.sector                          = g_kernel_cfg.sector;
   ps.usd_fx_dir                      = g_kernel_cfg.usd_fx_dir;
   ps.clamp_to_fit                    = g_kernel_cfg.portfolio_clamp_to_fit;
   ps.max_total_margin_pct            = g_kernel_cfg.portfolio_max_total_margin_pct;
   ps.max_single_trade_risk_pct       = g_kernel_cfg.max_single_trade_risk_pct;
   ps.max_usd_fx_risk_pct             = g_kernel_cfg.portfolio_max_usd_fx_risk_pct;
   ps.max_ag_risk_pct                 = g_kernel_cfg.portfolio_max_ag_risk_pct;
   ps.max_ag_open_count               = g_kernel_cfg.portfolio_max_ag_open_count;
   ps.coord_margin_usd                = ct.total_margin_usd + local_margin_est;
   ps.coord_open_risk_usd             = ct.total_open_risk_usd;
   ps.coord_usd_fx_long_risk_usd      = ct.usd_fx_long_risk_usd + local_fx_long_risk;
   ps.coord_usd_fx_short_risk_usd     = ct.usd_fx_short_risk_usd + local_fx_short_risk;
   ps.coord_ag_open_risk_usd          = ct.ag_open_risk_usd + local_ag_risk;
   ps.coord_ag_open_count             = ct.ag_open_count + local_ag_cnt;
   ps.lot_step                        = ps_step;
   ps.min_lot                         = ps_min_lot;

   OrderIntent approved[];
   const int approved_count = Portfolio_SelectIntents(intents, ps, existing, pending, approved);
   if(approved_count <= 0)
      return(true);

   bool loop_placed_any = false;
   for(int i = 0; i < approved_count; ++i)
     {
      if(i > 0)
        {
         const bool loop_conn = Platform_IsConnected();
         if(!loop_conn)
            State_AddHealth(HF_Disconnected);
         if(!Platform_IsTradeAllowed())
            State_AddHealth(HF_TradeDisabled);
         if(State_IsKillActive() || State_IsPaused() ||
            State_HasHealth((uint)HF_ErrorStorm | (uint)HF_DailyDDReached | (uint)HF_TotalDDReached |
                            (uint)HF_Disconnected | (uint)HF_TradeDisabled))
            break;
         double loop_eq = 0.0, loop_bal = 0.0, loop_mf = 0.0;
         if(Platform_GetAccountInfo(loop_eq, loop_bal, loop_mf) && TSB::IsFinite(loop_eq))
           {
            const bool loop_blowup = (loop_conn && TSB::IsFinite(loop_bal) && loop_bal > 0.0 &&
                                      (loop_eq < 0.0 ||
                                       (loop_eq == 0.0 && (recon.open_positions > 0 || loop_placed_any || Exec_HasOpenExposure(sym)))));
            if(loop_eq > 0.0 || loop_blowup)
               State_UpdateAccount(loop_eq, server_now);
            if(g_kernel_cfg.max_margin_pct > 0.0 && (!TSB::IsFinite(loop_mf) || loop_mf <= 0.0))
              {
               Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_NO_FREE_MARGIN", sym));
               break;
              }
            if(g_kernel_cfg.max_margin_pct > 0.0 && loop_eq > 0.0 &&
               TSB::IsFinite(approved[i].sizing.lots) && approved[i].sizing.lots > 0.0)
              {
               double req_m = 0.0;
               const double est_px = (approved[i].sig.entry_price > 0.0
                                      ? approved[i].sig.entry_price
                                      : (approved[i].sig.side == ES_Long ? mkt.ask : mkt.bid));
               if(est_px <= 0.0 ||
                  !Platform_CheckMargin(approved[i].sig.symbol, approved[i].sig.side, approved[i].sizing.lots, est_px, req_m) ||
                  !TSB::IsFinite(req_m) || req_m <= 0.0)
                 {
                  Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_MARGIN_CHECK_FAIL", approved[i].sig.symbol));
                  continue;
                 }
               const double max_m = loop_mf * (g_kernel_cfg.max_margin_pct * 0.01);
               if(req_m > max_m + 1e-6)
                 {
                  Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_MARGIN_CAP req=%.2f max=%.2f",
                             approved[i].sig.symbol, req_m, max_m));
                  continue;
                 }
              }
           }
         else if(g_kernel_cfg.max_margin_pct > 0.0)
           {
            Kernel_Log("GATE_SKIP", StringFormat("sym=%s reason=LOOP_NO_ACCOUNT_INFO", sym));
            break;
           }
        }
      if(State_IsKillActive() || State_IsPaused() ||
         State_HasHealth((uint)HF_ErrorStorm | (uint)HF_DailyDDReached | (uint)HF_TotalDDReached |
                         (uint)HF_Disconnected | (uint)HF_TradeDisabled))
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
      req.expiration = (approved[i].sig.ttl_sec > 0 ? (server_now + approved[i].sig.ttl_sec) : 0);

      ExecReport report = Exec_PlaceEntry(g_kernel_cfg.exec_pol, req);
      if(report.ret.code == RC_OK || report.position_ticket > 0)
         loop_placed_any = true;
      State_RecordExec(report.ret, report.bracket_status != BRK_FAILED);
      if(!report.unknown_outcome &&
         (report.ret.code == RC_RETRYABLE || report.ret.reason == RR_SpreadTooWide))
         Kernel_QueueRetrySignal(approved[i].sig, cur_bar_time, server_now);
     }

   if(Exec_IsDirty())
     {
      ReconcileReport post_entry;
      Exec_Reconcile(post_entry);
     }
   Kernel_RefreshCoordinatorHeartbeat(sym, server_now);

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
   if(ev.symbol != "" && g_kernel_ctx.symbol != "" && ev.symbol != g_kernel_ctx.symbol)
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
