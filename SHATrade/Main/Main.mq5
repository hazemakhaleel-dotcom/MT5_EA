//+------------------------------------------------------------------+
//| Project: SHATrade Trading Strategy Builder                       |
//| File: Main.mq5                                                   |
//| Description: Thin MT5 entrypoint & plug-and-play block wiring    |
//+------------------------------------------------------------------+
#property version     "3.20"
#property description "SHATrade v3.2 Modular Plug-and-Play Expert Advisor"

#include "Main.mqh"

// Default plug-and-play signal blocks (swap or add custom blocks here).
CEntryEMACross   g_entry_ema;
CExitEMACross    g_exit_ema;
CExitMaxHoldBars g_exit_max_hold;

void BuildKernelConfig(KernelConfig &cfg)
  {
   cfg.Reset();
   cfg.symbol                   = INP_KernelSymbol;
   cfg.timeframe                = INP_KernelTimeframe;
   cfg.use_timer                = INP_KernelUseTimer;
   cfg.timer_ms                 = INP_KernelTimerMs;
   cfg.entry_on_new_bar_only    = INP_KernelEntryOnNewBarOnly;
   cfg.log_to_file              = INP_KernelLogToFile;
   cfg.start_paused             = INP_KernelStartPaused;
   cfg.start_kill               = INP_KernelStartKill;
   cfg.magic_base               = INP_KernelMagicBase;
   cfg.filter_magic             = INP_KernelFilterMagic;

   cfg.market_cfg.default_bars       = INP_MarketDefaultBars;
   cfg.market_cfg.meta_cache_sec     = INP_MarketMetaCacheSec;
   cfg.market_cfg.use_session_filter = INP_MarketUseSessionFilter;
   cfg.market_cfg.session_start_hour = INP_MarketSessionStartHour;
   cfg.market_cfg.session_end_hour   = INP_MarketSessionEndHour;
   cfg.market_cfg.max_stale_sec      = INP_MarketMaxStaleSec;

   cfg.state_cfg.log_telemetry          = INP_StateLogTelemetry;
   cfg.state_cfg.telemetry_interval_sec = INP_StateTelemetrySec;
   cfg.state_cfg.max_daily_dd_pct       = INP_StateMaxDailyDDPct;
   cfg.state_cfg.kill_on_daily_dd       = INP_StateKillOnDailyDD;
   cfg.state_cfg.error_storm_count      = INP_StateErrorStormCount;
   cfg.state_cfg.latency_warn_ms        = INP_StateLatencyWarnMs;

   cfg.risk_per_trade_pct = INP_RiskPerTradePct;
   cfg.min_rr             = INP_MinRiskReward;
   cfg.min_stop_pts       = INP_RiskMinStopPts;
   cfg.max_margin_pct     = INP_RiskMaxMarginPct;

   cfg.portfolio_max_concurrent = INP_PortfolioMaxConcurrent;
   cfg.portfolio_max_per_symbol = INP_PortfolioMaxPerSymbol;
   cfg.portfolio_allow_hedging  = INP_PortfolioAllowHedgingSymbol;

   cfg.exec_pol.deviation_pts    = INP_ExecMaxDeviationPts;
   cfg.exec_pol.max_spread_pts   = INP_ExecMaxSpreadPts;
   cfg.exec_pol.filling          = INP_ExecPreferredFilling;
   cfg.exec_pol.auto_filling     = INP_ExecAutoFilling;
   cfg.exec_pol.max_retries      = INP_ExecMaxRetries;
   cfg.exec_pol.retry_backoff_ms = INP_ExecRetryBackoffMs;
   cfg.exec_pol.fill_poll_ms     = INP_ExecFillPollMs;

   cfg.pm_cfg.trail.mode                = INP_PMTrailMode;
   cfg.pm_cfg.trail.be_trigger_r        = INP_PMBETriggerR;
   cfg.pm_cfg.trail.be_buffer_pts       = INP_PMBEBufferPts;
   cfg.pm_cfg.trail.fixed_pts           = INP_PMTrailFixedPts;
   cfg.pm_cfg.trail.atr_mult            = INP_PMTrailATRMult;
   cfg.pm_cfg.trail.percent             = INP_PMTrailPercent;
   cfg.pm_cfg.trail.min_move_pts        = (double)INP_PMMinMovePoints;
   cfg.pm_cfg.trail.modify_throttle_sec = INP_PMModifyThrottleSec;
   cfg.pm_cfg.trail.max_mod_per_min     = INP_PMMaxModPerMin;
   cfg.pm_cfg.trail.max_spread_pts      = INP_PMMaxSpreadForTrail;
   cfg.pm_cfg.trail_atr_period          = INP_PMTrailATRPeriod;
   cfg.pm_cfg.max_bracket_retries       = INP_PMMaxBracketRetries;
   cfg.pm_cfg.rearm_interval_sec        = INP_PMRearmIntervalSec;
   cfg.pm_cfg.default_pending_ttl_sec   = INP_PMDefaultPendingTTLSec;
   cfg.pm_cfg.flatten_on_session_end    = INP_PMFlattenOnSessionEnd;
   cfg.pm_cfg.allow_hedging             = INP_PortfolioAllowHedgingSymbol;
  }

void ConfigureDefaultPlugins(const ulong magic_base)
  {
   EMACrossConfig ema_cfg;
   ema_cfg.enable_entry  = INP_EntryEnableEMA;
   ema_cfg.fast_ema      = INP_EntryFastEMA;
   ema_cfg.slow_ema      = INP_EntrySlowEMA;
   ema_cfg.atr_period    = INP_EntryATRPeriod;
   ema_cfg.stop_atr_mult = INP_EntryStopATRMult;
   ema_cfg.take_atr_mult = INP_EntryTakeATRMult;
   ema_cfg.min_strength  = INP_EntryStrengthThreshold;
   ema_cfg.once_per_bar  = INP_EntryOncePerBar;
   ema_cfg.enable_exit   = INP_ExitEnableEMACross;
   ema_cfg.allow_reverse = INP_ExitAllowReverse;
   ema_cfg.owned_magic   = TSB::MagicFor("EMA_CROSS", magic_base);

   g_entry_ema.ResetDedup();
   g_entry_ema.Configure(ema_cfg);

   g_exit_ema.ResetCache();
   g_exit_ema.Configure(ema_cfg);

   MaxHoldConfig hold_cfg;
   hold_cfg.max_hold_bars = INP_ExitMaxHoldBars;
   hold_cfg.owned_magic   = 0;
   g_exit_max_hold.Configure(hold_cfg);
  }

int OnInit()
  {
   KernelConfig cfg;
   BuildKernelConfig(cfg);
   ConfigureDefaultPlugins(TSB::MagicBase(cfg.magic_base));

   Signals_ClearEntries();
   Signals_ClearExits();

   Signals_RegisterEntry(GetPointer(g_entry_ema));
   Signals_RegisterExit(GetPointer(g_exit_ema));
   Signals_RegisterExit(GetPointer(g_exit_max_hold));

   if(!Kernel_Init(cfg))
      return(INIT_FAILED);

   if(cfg.use_timer && cfg.timer_ms > 0)
     {
      if(!EventSetMillisecondTimer(cfg.timer_ms))
         Kernel_Log("KERNEL_WARN", StringFormat("msg=TIMER_SET_FAIL ms=%d", cfg.timer_ms));
     }

   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   Kernel_Deinit(reason);
   Signals_ClearEntries();
   Signals_ClearExits();
  }

void OnTick()
  {
   Kernel_Tick();
  }

void OnTimer()
  {
   Kernel_Timer();
  }

void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
  {
   Kernel_OnTradeTransaction(trans, request, result);
  }
