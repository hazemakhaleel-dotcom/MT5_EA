//+------------------------------------------------------------------+
//| Project: SHATrade Trading Strategy Builder                       |
//| File: Main.mq5                                                   |
//| Description: Bucket 2 thin MT5 shell & plug-and-play wiring      |
//+------------------------------------------------------------------+
#property version     "4.50"
#property description "SHATrade v4.5 Multi-Asset Portable Modular EA"

#include "Main.mqh"

// Default plug-and-play strategies (Bucket 1 — swap or add strategies here).
CEMACrossStrategy  g_strategy_ema;
CSixBlockStrategy  g_strategy_s6b_primary;
CSixBlockStrategy  g_strategy_s6b_secondary;
CCompositeStrategy g_strategy_composite;
CExitMaxHoldBars   g_exit_max_hold;

void BuildAMPConfig(AMPFuturesConfig &amp)
  {
   amp.Reset();
   amp.enabled                 = INP_AMPEnable;
   amp.apply_margin_cutoff     = INP_AMPApplyMarginCutoff;
   amp.entry_cutoff_min        = Market_ParseHHMM(INP_AMPEntryCutoff, 930);
   amp.flatten_min             = Market_ParseHHMM(INP_AMPFlatten, 945);
   amp.server_to_ct_offset_min = INP_AMPServerToCTOffsetMin;
   amp.margin_safety_mult      = INP_AMPMarginSafetyMult;
   amp.min_margin_per_contract = INP_AMPMinMarginPerCtr;
  }

void BuildKernelConfig(KernelConfig &cfg)
  {
   cfg.Reset();
   cfg.symbol                   = INP_KernelSymbol;
   cfg.timeframe                = MT5_ToTimeframe(INP_KernelTimeframe);
   cfg.asset_class              = INP_KernelAssetClass;
   cfg.distance_unit            = INP_KernelDistanceUnit;
   cfg.use_timer                = INP_KernelUseTimer;
   cfg.timer_ms                 = INP_KernelTimerMs;
   cfg.entry_on_new_bar_only    = INP_KernelEntryOnNewBarOnly;
   cfg.log_to_file              = INP_KernelLogToFile;
   // Disable disk persistence in Strategy Tester so runs remain isolated.
   cfg.persist_state            = (INP_KernelPersistState && MQLInfoInteger(MQL_TESTER) == 0);
   cfg.start_paused             = INP_KernelStartPaused;
   cfg.start_kill               = INP_KernelStartKill;
   cfg.magic_base               = INP_KernelMagicBase;
   cfg.filter_magic             = INP_KernelFilterMagic;

   cfg.market_cfg.default_bars          = INP_MarketDefaultBars;
   cfg.market_cfg.meta_cache_sec        = INP_MarketMetaCacheSec;
   cfg.market_cfg.use_session_filter    = INP_MarketUseSessionFilter;
   cfg.market_cfg.session_start_min     = Market_ParseHHMM(INP_MarketSessionStart, 0);
   cfg.market_cfg.session_end_min       = Market_ParseHHMM(INP_MarketSessionEnd, 1440, true);
   cfg.market_cfg.use_entry_cutoff      = INP_MarketUseEntryCutoff;
   cfg.market_cfg.entry_cutoff_min      = Market_ParseHHMM(INP_MarketEntryCutoff, 0);
   cfg.market_cfg.use_daily_break       = INP_MarketUseDailyBreak;
   cfg.market_cfg.daily_break_start_min = Market_ParseHHMM(INP_MarketBreakStart, 960);
   cfg.market_cfg.daily_break_end_min   = Market_ParseHHMM(INP_MarketBreakEnd, 1020, true);
   cfg.market_cfg.flatten_friday_only   = INP_MarketFlattenFriOnly;
   cfg.market_cfg.friday_flatten_min    = Market_ParseHHMM(INP_MarketFriFlatten, -1);
   cfg.market_cfg.early_close_dates     = INP_MarketEarlyCloseDates;
   cfg.market_cfg.session_tz_offset_min = INP_MarketTzOffsetMin;
   cfg.market_cfg.expiry_block_days     = INP_MarketExpiryBlockDays;
   cfg.market_cfg.expiry_flatten_hours  = INP_MarketExpiryFlattenHrs;
   cfg.market_cfg.max_stale_sec         = INP_MarketMaxStaleSec;

   cfg.state_cfg.log_telemetry          = INP_StateLogTelemetry;
   cfg.state_cfg.telemetry_interval_sec = INP_StateTelemetrySec;
   cfg.state_cfg.max_daily_dd_pct       = INP_StateMaxDailyDDPct;
   cfg.state_cfg.kill_on_daily_dd       = INP_StateKillOnDailyDD;
   cfg.state_cfg.max_total_dd_pct       = INP_StateMaxTotalDDPct;
   cfg.state_cfg.kill_on_total_dd       = INP_StateKillOnTotalDD;
   cfg.state_cfg.soft_brake_dd_pct      = INP_StateSoftBrakeDDPct;
   cfg.state_cfg.soft_brake_reset_pct   = INP_StateSoftBrakeResetPct;
   cfg.state_cfg.error_storm_count      = INP_StateErrorStormCount;
   cfg.state_cfg.latency_warn_ms        = INP_StateLatencyWarnMs;

   cfg.risk_per_trade_pct      = INP_RiskPerTradePct;
   cfg.min_rr                  = INP_MinRiskReward;
   cfg.min_stop_pts            = INP_RiskMinStopPts;
   cfg.max_margin_pct          = INP_RiskMaxMarginPct;
   cfg.max_volume_cap          = INP_RiskMaxVolumeCap;
   cfg.require_integer_volume  = INP_RiskRequireIntVol;
   cfg.round_turn_cost_per_lot = INP_RiskRoundTurnCost;
   cfg.sizing_mode               = INP_RiskSizingMode;
   cfg.max_single_trade_risk_pct = INP_RiskMaxSingleTradePct;
   cfg.quiet_bar_risk_floor_usd  = INP_RiskQuietFloorUSD;
   cfg.round_nearest_integer     = INP_RiskRoundNearestInt;
   cfg.max_pos_margin_pct        = INP_RiskMaxPosMarginPct;

   cfg.portfolio_max_concurrent        = INP_PortfolioMaxConcurrent;
   cfg.portfolio_max_per_symbol        = INP_PortfolioMaxPerSymbol;
   cfg.portfolio_max_open_risk_pct     = INP_PortfolioMaxOpenRiskPct;
   cfg.portfolio_allow_hedging         = INP_PortfolioAllowHedgingSymbol;
   cfg.enforce_single_strategy_netting = INP_PortfolioSingleStratNet;
   cfg.sector                          = INP_PortfolioSector;
   cfg.usd_fx_dir                      = INP_PortfolioUsdFxDir;
   cfg.portfolio_clamp_to_fit          = INP_PortfolioClampToFit;
   cfg.portfolio_max_total_margin_pct  = INP_PortfolioMaxTotalMarginPct;
   cfg.portfolio_max_usd_fx_risk_pct   = INP_PortfolioMaxUsdFxRiskPct;
   cfg.portfolio_max_ag_risk_pct       = INP_PortfolioMaxAgRiskPct;
   cfg.portfolio_max_ag_open_count     = INP_PortfolioMaxAgOpenCount;
   cfg.coord_enable                    = INP_PortfolioCoordEnable;
   cfg.coord_ttl_sec                   = INP_PortfolioCoordTTLSec;

   cfg.exec_pol.deviation_pts     = INP_ExecMaxDeviationPts;
   cfg.exec_pol.max_spread_pts    = INP_ExecMaxSpreadPts;
   cfg.exec_pol.filling           = MT5_ToFillPolicy(INP_ExecPreferredFilling);
   cfg.exec_pol.auto_filling      = INP_ExecAutoFilling;
   cfg.exec_pol.max_retries       = INP_ExecMaxRetries;
   cfg.exec_pol.retry_backoff_ms  = INP_ExecRetryBackoffMs;
   cfg.exec_pol.fill_poll_ms      = INP_ExecFillPollMs;
   cfg.exec_pol.allow_deferred_sl = INP_ExecAllowDeferredSL;

   cfg.pm_cfg.trail.mode                = INP_PMTrailMode;
   cfg.pm_cfg.trail.trigger_price_mode  = INP_PMTriggerPriceMode;
   cfg.pm_cfg.trail.be_trigger_r        = INP_PMBETriggerR;
   cfg.pm_cfg.trail.be_buffer_pts       = INP_PMBEBufferPts;
   cfg.pm_cfg.trail.fixed_pts           = INP_PMTrailFixedPts;
   cfg.pm_cfg.trail.atr_mult            = INP_PMTrailATRMult;
   cfg.pm_cfg.trail.percent             = INP_PMTrailPercent;
   cfg.pm_cfg.trail.min_move_pts        = INP_PMMinMovePoints;
   cfg.pm_cfg.trail.modify_throttle_sec = INP_PMModifyThrottleSec;
   cfg.pm_cfg.trail.max_mod_per_min     = INP_PMMaxModPerMin;
   cfg.pm_cfg.trail.max_spread_pts      = INP_PMMaxSpreadForTrail;
   cfg.pm_cfg.trail_atr_period          = INP_PMTrailATRPeriod;
   cfg.pm_cfg.trail_atr_tf              = MT5_ToTimeframe(INP_PMTrailATRTF);
   cfg.pm_cfg.max_bracket_retries       = INP_PMMaxBracketRetries;
   cfg.pm_cfg.rearm_interval_sec        = INP_PMRearmIntervalSec;
   cfg.pm_cfg.default_pending_ttl_sec   = INP_PMDefaultPendingTTLSec;
   cfg.pm_cfg.flatten_on_session_end    = INP_PMFlattenOnSessionEnd;
   cfg.pm_cfg.allow_hedging             = INP_PortfolioAllowHedgingSymbol;
  }

void ConfigureSharedExits(const ulong eff_magic)
  {
   MaxHoldConfig hold_cfg;
   hold_cfg.max_hold_bars = INP_ExitMaxHoldBars;
   hold_cfg.owned_magic   = (INP_KernelFilterMagic ? eff_magic : 0);
   g_exit_max_hold.Configure(hold_cfg);
  }

void BuildSixBlockProfile(S6BProfile &prof)
  {
   prof.Reset();
   prof.lane               = INP_S6BLane;
   prof.allowed_dirs       = INP_S6BAllowedDirs;
   prof.anchor_tf          = MT5_ToTimeframe(INP_S6BAnchorTF);
   prof.use_anchor_fetch   = INP_S6BUseAnchorFetch;
   prof.anchor_sma_period  = INP_S6BAnchorSMAPeriod;
   prof.chop_trend_max     = INP_S6BChopTrendMax;
   prof.chop_side_min      = INP_S6BChopSideMin;
   prof.storm_atr_mult     = INP_S6BStormATRMult;
   prof.storm_bar_mult     = INP_S6BStormBarMult;
   prof.tz_offset_min      = (INP_AMPEnable ? INP_AMPServerToCTOffsetMin : INP_MarketTzOffsetMin);
   prof.session_start_hm   = INP_S6BSessionStartHM;
   prof.session_end_hm     = INP_S6BSessionEndHM;
   prof.fast_flatten_hm    = INP_S6BFastFlattenHM;
   prof.sl_atr_mult        = INP_S6BSLATRMult;
   prof.tp_atr_mult        = INP_S6BTPATRMult;
   prof.donchian_lookback  = INP_S6BDonchianLB;
   prof.keltner_mult       = INP_S6BKeltnerMult;
   prof.break_buf_atr      = INP_S6BBreakBufATR;
   prof.min_rel_vol        = INP_S6BMinRelVol;
   prof.clv_threshold      = INP_S6BCLVThreshold;
   prof.rth_impulse_k      = INP_S6BRTHImpulseK;
   prof.tom_long_rem_wd    = INP_S6BTOMLongRemWD;
   prof.tom_short_in_wd    = INP_S6BTOMShortInWD;
   prof.tom_short_out_wd   = INP_S6BTOMShortOutWD;
   prof.early_cut_bars     = INP_S6BEarlyCutBars;
   prof.early_cut_r        = INP_S6BEarlyCutR;
   prof.max_hold_bars      = INP_ExitMaxHoldBars;
   prof.first_profit_exit  = INP_S6BFirstProfitExit;
   prof.use_pullback_limit = INP_S6BUseLimitEntry;
   prof.limit_offset_atr   = INP_S6BLimitOffsetATR;
   prof.limit_ttl_sec      = INP_S6BLimitTTLSec;
   prof.one_shot_per_day   = INP_S6BOneShotPerDay;
   prof.respect_weather    = INP_S6BRespectWeather;
   prof.respect_hurricane  = INP_S6BRespectHurr;
   prof.min_strength       = INP_S6BMinStrength;
  }

bool ValidateEMACrossInputs()
  {
   if(INP_EntryStrengthThreshold < 0 || INP_EntryStrengthThreshold > 100)
      return(false);
   if(!(INP_EntryStopATRMult >= 0.0) || (INP_EntryEnableEMA && !(INP_EntryStopATRMult > 0.0)) ||
      !(INP_EntryTakeATRMult >= 0.0))
      return(false);
   if((INP_EntryEnableEMA || INP_ExitEnableEMACross) &&
      (INP_EntryFastEMA <= 0 || INP_EntrySlowEMA <= INP_EntryFastEMA || INP_EntryATRPeriod <= 0))
      return(false);
   return(true);
  }

bool IsValidS6BHHMM(const int hm, const bool allow_2400 = false)
  {
   if(hm < 0)
      return(false);
   if(allow_2400 && hm == 2400)
      return(true);
   return((hm / 100) <= 23 && (hm % 100) <= 59);
  }

bool ValidateSixBlockInputs()
  {
   if((int)INP_S6BEdgeId < 0 || (int)INP_S6BEdgeId > (int)S6B_EDGE_TEMPLATE ||
      INP_S6BAnchorSMAPeriod <= 0 || INP_S6BDonchianLB <= 0 ||
      !(INP_S6BSLATRMult > 0.0) || !(INP_S6BTPATRMult >= 0.0) ||
      !(INP_S6BChopTrendMax > 0.0 && INP_S6BChopTrendMax <= 100.0) ||
      !(INP_S6BChopSideMin >= INP_S6BChopTrendMax && INP_S6BChopSideMin <= 100.0) ||
      !(INP_S6BStormATRMult > 0.0) || !(INP_S6BStormBarMult > 0.0) ||
      !(INP_S6BMinRelVol >= 0.0) || !(INP_S6BBreakBufATR >= 0.0) ||
      !(INP_S6BKeltnerMult > 0.0) || !(INP_S6BRTHImpulseK > 0.0) ||
      !TSB::IsFinite(INP_S6BCLVThreshold) || INP_S6BCLVThreshold < -1.0 || INP_S6BCLVThreshold > 1.0 ||
      !TSB::IsFinite(INP_S6BEarlyCutR) ||
      INP_S6BTOMLongRemWD < 0 || INP_S6BTOMShortInWD < 1 || INP_S6BTOMShortOutWD < 1 ||
      !IsValidS6BHHMM(INP_S6BSessionStartHM, false) ||
      !IsValidS6BHHMM(INP_S6BSessionEndHM, true) ||
      !IsValidS6BHHMM(INP_S6BFastFlattenHM, false) ||
      INP_S6BSecondaryEdgeId < -1 || INP_S6BSecondaryEdgeId > (int)S6B_EDGE_TEMPLATE ||
      INP_S6BMinStrength < 0 || INP_S6BMinStrength > 100 ||
      INP_S6BEarlyCutBars < 0 || INP_S6BLimitTTLSec < 0 ||
      !(INP_S6BLimitOffsetATR >= 0.0))
      return(false);
   if(MT5_ToTimeframe(INP_S6BAnchorTF) == TF_INVALID)
      return(false);
   return(true);
  }

bool ValidateActiveStrategyInputs(const ENUM_StrategyId strat_id)
  {
   switch(strat_id)
     {
      case STRAT_EMA_CROSS:
         return(ValidateEMACrossInputs());
      case STRAT_SIX_BLOCK:
         return(ValidateSixBlockInputs());
      default:
         return(false);
     }
  }

bool RegisterActiveStrategy(const ENUM_StrategyId strat_id, const ulong eff_magic)
  {
   switch(strat_id)
     {
      case STRAT_EMA_CROSS:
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
         g_strategy_ema.Configure(ema_cfg);
         return(Signals_RegisterStrategy(GetPointer(g_strategy_ema), eff_magic));
        }
      case STRAT_SIX_BLOCK:
        {
         S6BProfile prof;
         BuildSixBlockProfile(prof);
         g_strategy_s6b_primary.Configure(prof, INP_S6BEdgeId);
         if(INP_S6BSecondaryEdgeId >= 0)
           {
            g_strategy_s6b_secondary.Configure(prof, (S6BEdgeId)INP_S6BSecondaryEdgeId);
            g_strategy_composite.Configure("S6B_COMPOSITE", AGG_PRIORITY, EXIT_ACTIVE_CHILD);
            g_strategy_composite.ClearChildren();
            g_strategy_composite.AddChild(GetPointer(g_strategy_s6b_primary));
            g_strategy_composite.AddChild(GetPointer(g_strategy_s6b_secondary));
            return(Signals_RegisterStrategy(GetPointer(g_strategy_composite), eff_magic));
           }
         return(Signals_RegisterStrategy(GetPointer(g_strategy_s6b_primary), eff_magic));
        }
      default:
         return(false);
     }
  }

bool ValidateInputs()
  {
   if(!ValidateActiveStrategyInputs(INP_StrategyId))
      return(false);
   if(MT5_ToTimeframe(INP_KernelTimeframe) == TF_INVALID)
      return(false);
   if(!(INP_RiskPerTradePct > 0.0 && INP_RiskPerTradePct <= 100.0) ||
      !(INP_MinRiskReward >= 0.0) || !(INP_RiskMinStopPts >= 0.0) ||
      !(INP_RiskMaxMarginPct >= 0.0 && INP_RiskMaxMarginPct <= 100.0) ||
      !(INP_RiskMaxVolumeCap >= 0.0) || !(INP_RiskRoundTurnCost >= 0.0) ||
      !(INP_PortfolioMaxOpenRiskPct >= 0.0))
      return(false);
   if(INP_KernelUseTimer && (INP_KernelTimerMs <= 0 || INP_KernelTimerMs > 60000))
      return(false);
   if(INP_ExecMaxRetries < 0 || INP_ExecMaxRetries > 10 ||
      INP_ExecRetryBackoffMs < 0 || INP_ExecRetryBackoffMs > 5000 ||
      INP_ExecMaxDeviationPts < 0 || INP_ExecMaxDeviationPts > 5000 ||
      INP_ExecFillPollMs < 0 || INP_ExecFillPollMs > 15000)
      return(false);
   if(INP_KernelMagicBase > (ULONG_MAX - TSB_MAGIC_SPAN))
      return(false);
   if(INP_KernelFilterMagic && INP_KernelMagicBase == 0)
      return(false);
   if(INP_PortfolioMaxConcurrent < 0 || INP_PortfolioMaxPerSymbol < 0)
      return(false);
   if(!(INP_StateSoftBrakeDDPct >= 0.0 && INP_StateSoftBrakeDDPct <= 100.0) ||
      !(INP_StateSoftBrakeResetPct >= 0.0 && INP_StateSoftBrakeResetPct <= 100.0) ||
      (INP_StateSoftBrakeDDPct > 0.0 && INP_StateSoftBrakeResetPct >= INP_StateSoftBrakeDDPct) ||
      !(INP_RiskMaxSingleTradePct >= 0.0 && INP_RiskMaxSingleTradePct <= 100.0) ||
      !(INP_RiskQuietFloorUSD >= 0.0) ||
      !(INP_RiskMaxPosMarginPct >= 0.0 && INP_RiskMaxPosMarginPct <= 100.0) ||
      !(INP_PortfolioMaxTotalMarginPct >= 0.0 && INP_PortfolioMaxTotalMarginPct <= 100.0) ||
      !(INP_PortfolioMaxUsdFxRiskPct >= 0.0 && INP_PortfolioMaxUsdFxRiskPct <= 100.0) ||
      !(INP_PortfolioMaxAgRiskPct >= 0.0 && INP_PortfolioMaxAgRiskPct <= 100.0) ||
      INP_PortfolioUsdFxDir < -1 || INP_PortfolioUsdFxDir > 1 ||
      INP_PortfolioMaxAgOpenCount < 0 || INP_PortfolioCoordTTLSec < 0)
      return(false);
   if(INP_StateErrorStormCount < 0 || INP_StateLatencyWarnMs < 0 || INP_StateTelemetrySec < 0)
      return(false);
   if(INP_ExitMaxHoldBars < 0 || INP_MarketDefaultBars < 0 || INP_MarketMetaCacheSec < 0 ||
      INP_MarketTzOffsetMin < -840 || INP_MarketTzOffsetMin > 840 ||
      INP_MarketExpiryBlockDays < -1 || INP_MarketExpiryFlattenHrs < -1 || INP_MarketMaxStaleSec < 0)
      return(false);
   if(INP_MarketUseSessionFilter &&
      (Market_ParseHHMM(INP_MarketSessionStart, -1) < 0 || Market_ParseHHMM(INP_MarketSessionEnd, -1, true) < 0))
      return(false);
   if(INP_MarketUseEntryCutoff && Market_ParseHHMM(INP_MarketEntryCutoff, -1) < 0)
      return(false);
   if(INP_MarketUseDailyBreak &&
      (Market_ParseHHMM(INP_MarketBreakStart, -1) < 0 || Market_ParseHHMM(INP_MarketBreakEnd, -1, true) < 0))
      return(false);
   if(INP_MarketFriFlatten != "" && Market_ParseHHMM(INP_MarketFriFlatten, -1) < 0)
      return(false);
   if(!Market_AreEarlyCloseDatesValid(INP_MarketEarlyCloseDates))
      return(false);
   if(INP_PMMaxBracketRetries < 0 || INP_PMRearmIntervalSec < 0 || INP_PMDefaultPendingTTLSec < 0 ||
      INP_PMModifyThrottleSec < 0 || INP_PMMaxModPerMin < 0)
      return(false);
   if(!(INP_ExecMaxSpreadPts >= 0.0) || !(INP_PMMaxSpreadForTrail >= 0.0) ||
      !(INP_StateMaxDailyDDPct >= 0.0 && INP_StateMaxDailyDDPct <= 100.0) ||
      !(INP_StateMaxTotalDDPct >= 0.0 && INP_StateMaxTotalDDPct <= 100.0))
      return(false);
   if(MT5_ToTimeframe(INP_PMTrailATRTF) == TF_INVALID)
      return(false);
   if(INP_PMTrailMode == PM_TRAIL_ATR && INP_PMTrailATRPeriod <= 0)
      return(false);
   if(!(INP_PMBETriggerR >= 0.0) || !(INP_PMBEBufferPts >= 0.0) ||
      !(INP_PMTrailFixedPts >= 0.0) || !(INP_PMTrailATRMult >= 0.0) ||
      !(INP_PMTrailPercent >= 0.0) || !(INP_PMMinMovePoints >= 0.0))
      return(false);
   if((INP_PMTrailMode == PM_TRAIL_FIXED && !(INP_PMTrailFixedPts > 0.0)) ||
      (INP_PMTrailMode == PM_TRAIL_ATR && !(INP_PMTrailATRMult > 0.0)) ||
      (INP_PMTrailMode == PM_TRAIL_PERCENT && !(INP_PMTrailPercent > 0.0)))
      return(false);
   if(INP_AMPEnable && (INP_AMPServerToCTOffsetMin < -840 || INP_AMPServerToCTOffsetMin > 840 ||
      !(INP_AMPMarginSafetyMult >= 1.0) || !(INP_AMPMinMarginPerCtr >= 0.0)))
      return(false);
   if(INP_AMPEnable && INP_AMPApplyMarginCutoff)
     {
      const int amp_cut = Market_ParseHHMM(INP_AMPEntryCutoff, -1);
      const int amp_flt = Market_ParseHHMM(INP_AMPFlatten, -1);
      if(amp_cut < 0 || amp_flt < 0 || amp_cut >= amp_flt || amp_flt > 960)
         return(false);
     }
   KernelConfig vcfg;
   BuildKernelConfig(vcfg);
   if(INP_AMPEnable)
     {
      AMPFuturesConfig vamp;
      BuildAMPConfig(vamp);
      AMP_ApplyConfig(vcfg, vamp);
     }
   if(!Market_IsCutoffConfigValid(vcfg.market_cfg))
      return(false);
   return(true);
  }

static string g_main_lock_var = "";

void ReleaseInstanceLock()
  {
   if(g_main_lock_var == "")
      return;
   GlobalVariableDel(g_main_lock_var);
   g_main_lock_var = "";
  }

bool AcquireInstanceLock(const string sym, const ulong magic_base)
  {
   if(MQLInfoInteger(MQL_TESTER))
      return(true);
   const string pfx      = "SHAT_" + StringFormat("%08X", Kernel_StateFNV1a(Kernel_StateKey(sym, magic_base))) + "_";
   const long   my_chart = ChartID();
   const string my_var   = pfx + IntegerToString(my_chart);
   for(int i = GlobalVariablesTotal() - 1; i >= 0; --i)
     {
      const string nm = GlobalVariableName(i);
      if(StringFind(nm, pfx) != 0)
         continue;
      const long owner = StringToInteger(StringSubstr(nm, StringLen(pfx)));
      if(owner > 0 && owner != my_chart)
        {
         if(ChartPeriod(owner) > 0)
           {
            PrintFormat("[SHATrade] DUPLICATE_INSTANCE_LOCK lock=%s owner_chart=%lld my_chart=%lld",
                        nm, owner, my_chart);
            return(false);
           }
         GlobalVariableDel(nm);
        }
     }
   GlobalVariableTemp(my_var);
   g_main_lock_var = my_var;
   return(true);
  }

int OnInit()
  {
   if(!ValidateInputs())
     {
      Print("SHATrade OnInit rejected: invalid input parameters");
      return(INIT_PARAMETERS_INCORRECT);
     }

   PlatformMT5_Bind();

   KernelConfig cfg;
   BuildKernelConfig(cfg);
   if(cfg.coord_enable)
      CoordinatorMT5_Bind();
   if(INP_AMPEnable)
     {
      AMPFuturesConfig amp;
      BuildAMPConfig(amp);
      AMP_ApplyConfig(cfg, amp);
      AMP_Bind(amp);
     }
   else
     {
      if(cfg.market_cfg.expiry_block_days < 0)
         cfg.market_cfg.expiry_block_days = 0;
      if(cfg.market_cfg.expiry_flatten_hours < 0)
         cfg.market_cfg.expiry_flatten_hours = 0;
     }

   const string eff_sym = (cfg.symbol != "" ? cfg.symbol : Platform_GetDefaultSymbol());
   if(!AcquireInstanceLock(eff_sym, TSB::MagicBase(cfg.magic_base)))
     {
      CoordinatorMT5_Unbind();
      AMP_Unbind();
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }

   const ulong eff_magic = TSB::MagicBase(cfg.magic_base);
   ConfigureSharedExits(eff_magic);

   Signals_ClearAll();
   if(!RegisterActiveStrategy(INP_StrategyId, eff_magic))
     {
      ReleaseInstanceLock();
      CoordinatorMT5_Unbind();
      AMP_Unbind();
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }
   if(!Signals_RegisterExit(GetPointer(g_exit_max_hold)))
     {
      Signals_ClearAll();
      ReleaseInstanceLock();
      CoordinatorMT5_Unbind();
      AMP_Unbind();
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }

   if(!Kernel_Init(cfg))
     {
      Signals_ClearAll();
      ReleaseInstanceLock();
      CoordinatorMT5_Unbind();
      AMP_Unbind();
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }

   if(cfg.persist_state && Platform_GetAccountIdentity() == "DEFAULT")
      Kernel_Log("KERNEL_WARN", "msg=ACCOUNT_ID_DEFAULT_FALLBACK server/login unavailable; verify state isolation");

   if(INP_KernelClearLatches)
     {
      Kernel_ClearKill("OPERATOR_RESET", true);
      Kernel_ResetDailyDD("OPERATOR_RESET");
      Kernel_ResetTotalDD("OPERATOR_RESET");
      Kernel_ResetErrorStorm("OPERATOR_RESET");
      State_SetPause(true, "OPERATOR_RESET_ACK");
      Kernel_SaveState(true);
      Kernel_Log("KERNEL_WARN", "msg=LATCHES_CLEARED paused until INP_KernelClearLatches=false");
     }

   if(INP_AMPEnable && INP_AMPApplyMarginCutoff && INP_AMPServerToCTOffsetMin == 0)
      Kernel_Log("KERNEL_WARN", "msg=AMP_CT_OFFSET_ZERO verify INP_AMPServerToCTOffsetMin vs broker server TZ (e.g. -360 UTC/CST, -300 UTC/CDT)");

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
   Signals_ClearAll();
   ReleaseInstanceLock();
   CoordinatorMT5_Unbind();
   AMP_Unbind();
   PlatformMT5_Unbind();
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
   TradeEvent ev;
   if(MT5_TranslateTradeEvent(trans, ev))
      Kernel_OnTradeEvent(ev);
  }
