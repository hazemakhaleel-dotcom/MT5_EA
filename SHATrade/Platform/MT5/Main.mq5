//+------------------------------------------------------------------+
//| Project: SHATrade Trading Strategy Builder                       |
//| File: Main.mq5                                                   |
//| Description: Bucket 2 thin MT5 shell & plug-and-play wiring      |
//+------------------------------------------------------------------+
#property version     "4.67"
#property description "SHATrade v4.6.7 Multi-Asset Platform-Isolated Modular EA"

#include "Main.mqh"

// Default plug-and-play strategies (Bucket 1 — swap or add strategies here).
CEMACrossStrategy g_strategy_ema;
CExitMaxHoldBars  g_exit_max_hold;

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
   amp.use_resting_limit_tp    = INP_AMPUseRestingLimitTP;
   amp.magic_base              = TSB::MagicBase(INP_KernelMagicBase);
   amp.symbol                  = (INP_KernelSymbol != "" ? INP_KernelSymbol : _Symbol);
   amp.instance_id             = (INP_InstanceId != "" ? INP_InstanceId
                                  : ("C" + IntegerToString((long)ChartID())));
   amp.persist_state           = (INP_KernelPersistState && MQLInfoInteger(MQL_TESTER) == 0);
  }

void BuildKernelConfig(KernelConfig &cfg)
  {
   cfg.ResetSafe();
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
   cfg.instance_id              = (INP_InstanceId != "" ? INP_InstanceId
                                   : ("C" + IntegerToString((long)ChartID())));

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
   cfg.state_cfg.error_storm_count      = INP_StateErrorStormCount;
   cfg.state_cfg.latency_warn_ms        = INP_StateLatencyWarnMs;

   cfg.risk_per_trade_pct      = INP_RiskPerTradePct;
   cfg.min_rr                  = INP_MinRiskReward;
   cfg.min_stop_pts            = INP_RiskMinStopPts;
   cfg.max_margin_pct          = INP_RiskMaxMarginPct;
   cfg.max_volume_cap          = INP_RiskMaxVolumeCap;
   cfg.require_integer_volume  = INP_RiskRequireIntVol;
   cfg.round_turn_cost_per_lot = INP_RiskRoundTurnCost;

   cfg.portfolio_max_concurrent        = INP_PortfolioMaxConcurrent;
   cfg.portfolio_max_per_symbol        = INP_PortfolioMaxPerSymbol;
   cfg.portfolio_max_open_risk_pct     = INP_PortfolioMaxOpenRiskPct;
   cfg.portfolio_allow_hedging         = INP_PortfolioAllowHedgingSymbol;
   cfg.enforce_single_strategy_netting = INP_PortfolioSingleStratNet;

   cfg.exec_pol.deviation_pts    = INP_ExecMaxDeviationPts;
   cfg.exec_pol.max_spread_pts   = INP_ExecMaxSpreadPts;
   cfg.exec_pol.filling          = MT5_ToFillPolicy(INP_ExecPreferredFilling);
   cfg.exec_pol.auto_filling     = INP_ExecAutoFilling;
   cfg.exec_pol.max_retries      = INP_ExecMaxRetries;
   cfg.exec_pol.retry_backoff_ms = INP_ExecRetryBackoffMs;
   cfg.exec_pol.fill_poll_ms     = INP_ExecFillPollMs;
   cfg.exec_pol.allow_deferred_sl = INP_ExecAllowDeferredSL;
   cfg.exec_pol.non_blocking_poll = INP_ExecNonBlockingPoll;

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
   cfg.pm_cfg.max_bracket_retries       = INP_PMMaxBracketRetries;
   cfg.pm_cfg.rearm_interval_sec        = INP_PMRearmIntervalSec;
   cfg.pm_cfg.default_pending_ttl_sec   = INP_PMDefaultPendingTTLSec;
   cfg.pm_cfg.flatten_on_session_end    = INP_PMFlattenOnSessionEnd;
   cfg.pm_cfg.allow_hedging             = INP_PortfolioAllowHedgingSymbol;
  }

void ConfigureDefaultPlugins()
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

   MaxHoldConfig hold_cfg;
   hold_cfg.max_hold_bars = INP_ExitMaxHoldBars;
   hold_cfg.owned_magic   = (INP_KernelFilterMagic ? TSB::MagicBase(INP_KernelMagicBase) : 0);
   g_exit_max_hold.Configure(hold_cfg);
  }

bool ValidateInputs()
  {
   if(MT5_ToTimeframe(INP_KernelTimeframe) == TF_INVALID)
      return(false);
   if(INP_KernelAssetClass != AC_Auto && INP_KernelAssetClass != AC_Forex &&
      INP_KernelAssetClass != AC_Futures && INP_KernelAssetClass != AC_Stocks)
      return(false);
   if(INP_KernelDistanceUnit != DU_Auto && INP_KernelDistanceUnit != DU_Points &&
      INP_KernelDistanceUnit != DU_Ticks)
      return(false);
   if(INP_ExecPreferredFilling != ORDER_FILLING_FOK &&
      INP_ExecPreferredFilling != ORDER_FILLING_IOC &&
      INP_ExecPreferredFilling != ORDER_FILLING_RETURN)
      return(false);
   if(INP_PMTrailMode != PM_TRAIL_NONE && INP_PMTrailMode != PM_TRAIL_BE_ONLY &&
      INP_PMTrailMode != PM_TRAIL_FIXED && INP_PMTrailMode != PM_TRAIL_ATR &&
      INP_PMTrailMode != PM_TRAIL_PERCENT)
      return(false);
   if(INP_PMTriggerPriceMode != TPM_BidAsk && INP_PMTriggerPriceMode != TPM_LastOrBidAsk)
      return(false);
   if(!TSB::IsFinite(INP_RiskPerTradePct) || INP_RiskPerTradePct <= 0.0 || INP_RiskPerTradePct > 100.0)
      return(false);
   if(!TSB::IsFinite(INP_MinRiskReward) || INP_MinRiskReward < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_RiskMinStopPts) || INP_RiskMinStopPts < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_RiskMaxMarginPct) || INP_RiskMaxMarginPct < 0.0 || INP_RiskMaxMarginPct > 100.0)
      return(false);
   if(!TSB::IsFinite(INP_RiskMaxVolumeCap) || INP_RiskMaxVolumeCap < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_RiskRoundTurnCost) || INP_RiskRoundTurnCost < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_PortfolioMaxOpenRiskPct) || INP_PortfolioMaxOpenRiskPct < 0.0 || INP_PortfolioMaxOpenRiskPct > 100.0)
      return(false);
   if(INP_KernelUseTimer && (INP_KernelTimerMs <= 0 || INP_KernelTimerMs > 60000))
      return(false);
   if(INP_ExecMaxRetries < 0 || INP_ExecMaxRetries > 10 ||
      INP_ExecRetryBackoffMs < 0 || INP_ExecRetryBackoffMs > 5000 ||
      INP_ExecMaxDeviationPts < 0 || INP_ExecMaxDeviationPts > 5000 ||
      INP_ExecFillPollMs < 0 || INP_ExecFillPollMs > 15000)
      return(false);
   if(INP_EntryStrengthThreshold < 0 || INP_EntryStrengthThreshold > 100)
      return(false);
   if(INP_KernelMagicBase > (ulong)(LONG_MAX - TSB_MAGIC_SPAN))
      return(false);
   if((INP_KernelFilterMagic || (INP_AMPEnable && INP_AMPUseRestingLimitTP)) && INP_KernelMagicBase == 0)
      return(false);
   if(INP_ExitMaxHoldBars > 0 && !INP_KernelFilterMagic)
      return(false);
   if(StringLen(INP_InstanceId) > 32)
      return(false);
   for(int ii = 0; ii < StringLen(INP_InstanceId); ++ii)
     {
      const ushort ch = StringGetCharacter(INP_InstanceId, ii);
      const bool ok_ch = ((ch >= '0' && ch <= '9') || (ch >= 'A' && ch <= 'Z') ||
                          (ch >= 'a' && ch <= 'z') || ch == '_' || ch == '-');
      if(!ok_ch)
         return(false);
     }
   if(INP_PortfolioMaxConcurrent < 0 || INP_PortfolioMaxPerSymbol < 0)
      return(false);
   if(INP_PortfolioMaxConcurrent > 0 && INP_PortfolioMaxPerSymbol > INP_PortfolioMaxConcurrent)
      return(false);
   if(INP_MarketTzOffsetMin < -840 || INP_MarketTzOffsetMin > 840)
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
   if(INP_StateErrorStormCount < 0 || INP_StateErrorStormCount > 100 || INP_StateLatencyWarnMs < 0 || INP_StateTelemetrySec < 0)
      return(false);
   if(INP_ExitMaxHoldBars < 0 || INP_MarketDefaultBars < 0 || INP_MarketMetaCacheSec < 0 ||
      INP_MarketExpiryBlockDays < 0 || INP_MarketExpiryFlattenHrs < 0)
      return(false);
   if(INP_PMMaxBracketRetries < 0 || INP_PMMaxBracketRetries > 20 || INP_PMRearmIntervalSec < 0 || INP_PMDefaultPendingTTLSec < 0 ||
      INP_PMModifyThrottleSec < 0 || INP_PMMaxModPerMin < 0)
      return(false);
   if(!TSB::IsFinite(INP_ExecMaxSpreadPts) || INP_ExecMaxSpreadPts < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_PMMaxSpreadForTrail) || INP_PMMaxSpreadForTrail < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_StateMaxDailyDDPct) || INP_StateMaxDailyDDPct < 0.0 || INP_StateMaxDailyDDPct > 100.0)
      return(false);
   if(!TSB::IsFinite(INP_StateMaxTotalDDPct) || INP_StateMaxTotalDDPct < 0.0 || INP_StateMaxTotalDDPct > 100.0)
      return(false);
   if(INP_MarketMaxStaleSec < 0)
      return(false);
   if(INP_PMTrailMode == PM_TRAIL_ATR && INP_PMTrailATRPeriod <= 0)
      return(false);
   if(!TSB::IsFinite(INP_EntryStopATRMult) || INP_EntryStopATRMult < 0.0 ||
      (INP_EntryEnableEMA && INP_EntryStopATRMult <= 0.0))
      return(false);
   if(!TSB::IsFinite(INP_EntryTakeATRMult) || INP_EntryTakeATRMult < 0.0)
      return(false);
   if(!TSB::IsFinite(INP_PMBETriggerR) || INP_PMBETriggerR < 0.0 ||
      !TSB::IsFinite(INP_PMBEBufferPts) || INP_PMBEBufferPts < 0.0 ||
      !TSB::IsFinite(INP_PMTrailFixedPts) || INP_PMTrailFixedPts < 0.0 ||
      !TSB::IsFinite(INP_PMTrailATRMult) || INP_PMTrailATRMult < 0.0 ||
      !TSB::IsFinite(INP_PMTrailPercent) || INP_PMTrailPercent < 0.0 ||
      !TSB::IsFinite(INP_PMMinMovePoints) || INP_PMMinMovePoints < 0.0)
      return(false);
   if((INP_PMTrailMode == PM_TRAIL_FIXED && INP_PMTrailFixedPts <= 0.0) ||
      (INP_PMTrailMode == PM_TRAIL_ATR && INP_PMTrailATRMult <= 0.0) ||
      (INP_PMTrailMode == PM_TRAIL_PERCENT && INP_PMTrailPercent <= 0.0))
      return(false);
   if((INP_EntryEnableEMA || INP_ExitEnableEMACross) && (INP_EntryFastEMA <= 0 || INP_EntrySlowEMA <= INP_EntryFastEMA || INP_EntryATRPeriod <= 0))
      return(false);
   if(INP_AMPEnable && (INP_AMPServerToCTOffsetMin < -840 || INP_AMPServerToCTOffsetMin > 840 ||
      !TSB::IsFinite(INP_AMPMarginSafetyMult) || INP_AMPMarginSafetyMult < 1.0 || INP_AMPMarginSafetyMult > 5.0 ||
      !TSB::IsFinite(INP_AMPMinMarginPerCtr) || INP_AMPMinMarginPerCtr < 0.0))
      return(false);
   if(INP_AMPEnable && INP_AMPApplyMarginCutoff)
     {
      const int amp_cut = Market_ParseHHMM(INP_AMPEntryCutoff, -1);
      const int amp_flt = Market_ParseHHMM(INP_AMPFlatten, -1);
      if(amp_cut < 0 || amp_flt < 0 || amp_cut >= amp_flt || amp_flt > 960)
         return(false);
     }
   if(INP_MarketUseEntryCutoff && !(INP_AMPEnable && INP_AMPApplyMarginCutoff))
     {
      MarketConfig tmp_mcfg;
      tmp_mcfg.use_session_filter    = INP_MarketUseSessionFilter;
      tmp_mcfg.session_start_min     = Market_ParseHHMM(INP_MarketSessionStart, 0);
      tmp_mcfg.session_end_min       = Market_ParseHHMM(INP_MarketSessionEnd, 1440, true);
      tmp_mcfg.use_daily_break       = INP_MarketUseDailyBreak;
      tmp_mcfg.daily_break_start_min = Market_ParseHHMM(INP_MarketBreakStart, 960);
      tmp_mcfg.daily_break_end_min   = Market_ParseHHMM(INP_MarketBreakEnd, 1020, true);
      tmp_mcfg.use_entry_cutoff      = INP_MarketUseEntryCutoff;
      tmp_mcfg.entry_cutoff_min      = Market_ParseHHMM(INP_MarketEntryCutoff, 0);
      if(!Market_IsCutoffConfigValid(tmp_mcfg))
         return(false);
     }
   if(INP_KernelStartKill && INP_KernelClearKillOnStart)
      return(false);
   const bool any_rec = (INP_KernelClearKillOnStart || INP_KernelResetTotalDDOnStart || INP_KernelResetErrorStormOnStart);
   if(any_rec && INP_KernelRecoveryNonce == "")
      return(false);
   if(INP_KernelRecoveryNonce != "")
     {
      const int nlen = StringLen(INP_KernelRecoveryNonce);
      if(nlen > 32)
         return(false);
      for(int ni = 0; ni < nlen; ++ni)
        {
         const ushort ch = StringGetCharacter(INP_KernelRecoveryNonce, ni);
         const bool ok_ch = ((ch >= '0' && ch <= '9') || (ch >= 'A' && ch <= 'Z') ||
                             (ch >= 'a' && ch <= 'z') || ch == '_' || ch == '-');
         if(!ok_ch)
            return(false);
        }
     }
   return(true);
  }

void PersistDisabledReverseHaltIfSuspect(const ulong magic_base, const string sym,
                                         const string inst, const bool persist_enabled)
  {
   if(AMP_ConsumeDisabledReverseSuspect() && persist_enabled && MQLInfoInteger(MQL_TESTER) == 0)
      AMP_PersistDisabledReverseHalt(TSB::MagicBase(magic_base), (sym != "" ? sym : _Symbol), inst);
  }

void HandleDisabledReverseSuspectKill()
  {
   if(!AMP_ConsumeDisabledReverseSuspect())
      return;
   if(INP_KernelPersistState && MQLInfoInteger(MQL_TESTER) == 0)
     {
      const string eff_sym  = (INP_KernelSymbol != "" ? INP_KernelSymbol : _Symbol);
      const string eff_inst = (INP_InstanceId != "" ? INP_InstanceId : ("C" + IntegerToString((long)ChartID())));
      AMP_PersistDisabledReverseHalt(TSB::MagicBase(INP_KernelMagicBase), eff_sym, eff_inst);
     }
   Kernel_TriggerKill("AMP_TP_DISABLED_SWEEP_REVERSE_SUSPECT");
  }

int OnInit()
  {
   if(!ValidateInputs())
     {
      Print("SHATrade OnInit rejected: invalid input parameters");
      if(INP_KernelMagicBase > 0 && INP_KernelMagicBase <= (ulong)(LONG_MAX - TSB_MAGIC_SPAN))
        {
         const string sw_sym  = (INP_KernelSymbol != "" ? INP_KernelSymbol : _Symbol);
         const string sw_inst = (INP_InstanceId != "" ? INP_InstanceId : ("C" + IntegerToString((long)ChartID())));
         PlatformMT5_Bind();
         // V466-22: Preserve pending disabled-sweep state if transient broker read failed.
         AMP_SweepOrphanRestingTPsIfDisabled(TSB::MagicBase(INP_KernelMagicBase), sw_sym, sw_inst);
         PersistDisabledReverseHaltIfSuspect(INP_KernelMagicBase, sw_sym, sw_inst, INP_KernelPersistState);
         PlatformMT5_Unbind();
        }
      return(INIT_PARAMETERS_INCORRECT);
     }

   PlatformMT5_Bind();

   KernelConfig cfg;
   BuildKernelConfig(cfg);
   int amp_tz_offset_min = 0;
   if(INP_AMPEnable)
     {
      AMPFuturesConfig amp;
      BuildAMPConfig(amp);
      amp_tz_offset_min = amp.server_to_ct_offset_min;
      AMP_ApplyConfig(cfg, amp);
      AMP_Bind(amp);
      if(!amp.use_resting_limit_tp)
         AMP_SweepOrphanRestingTPsIfDisabled(TSB::MagicBase(cfg.magic_base), amp.symbol, amp.instance_id);
     }
   else
     {
      const string sw_sym = (cfg.symbol != "" ? cfg.symbol : _Symbol);
      AMP_SweepOrphanRestingTPsIfDisabled(TSB::MagicBase(cfg.magic_base), sw_sym, cfg.instance_id);
     }
   ConfigureDefaultPlugins();

   Signals_ClearAll();
   if(!Signals_RegisterStrategy(GetPointer(g_strategy_ema), TSB::MagicBase(cfg.magic_base)))
     {
      PersistDisabledReverseHaltIfSuspect(cfg.magic_base, cfg.symbol, cfg.instance_id, cfg.persist_state);
      AMP_Unbind(TSB::MagicBase(cfg.magic_base), true, true);
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }
   if(!Signals_RegisterExit(GetPointer(g_exit_max_hold)))
     {
      Signals_ClearAll();
      PersistDisabledReverseHaltIfSuspect(cfg.magic_base, cfg.symbol, cfg.instance_id, cfg.persist_state);
      AMP_Unbind(TSB::MagicBase(cfg.magic_base), true, true);
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }

   if(!Kernel_Init(cfg))
     {
      Signals_ClearAll();
      PersistDisabledReverseHaltIfSuspect(cfg.magic_base, cfg.symbol, cfg.instance_id, cfg.persist_state);
      AMP_Unbind(TSB::MagicBase(cfg.magic_base), true, true);
      PlatformMT5_Unbind();
      return(INIT_FAILED);
     }
   if(INP_AMPEnable)
      Kernel_Log("AMP_TZ_OFFSET_ACTIVE", StringFormat("offset_min=%d cutoff=%s flatten=%s dst_note=verify_US_EU_DST",
                 amp_tz_offset_min, INP_AMPEntryCutoff, INP_AMPFlatten));

   const bool any_rec = (INP_KernelClearKillOnStart || INP_KernelResetTotalDDOnStart || INP_KernelResetErrorStormOnStart);
   if(any_rec)
     {
      if(INP_KernelRecoveryNonce != "" && !Kernel_HasRecoveryNonce(INP_KernelRecoveryNonce))
        {
         if(Kernel_IsStateCorrupt() && !INP_KernelClearKillOnStart)
           {
            Kernel_Log("RECOVERY_BLOCKED_QUARANTINE", StringFormat("nonce=%s require=ClearKillOnStart", INP_KernelRecoveryNonce));
           }
         else
           {
            if(INP_KernelClearKillOnStart)
              {
               Kernel_ClearKill("OPERATOR_INPUT_RESET", true);
               if(!Kernel_IsStateCorrupt() && (!INP_AMPEnable || !INP_AMPUseRestingLimitTP))
                  AMP_ClearPersistedDisabledReverseHalt(TSB::MagicBase(cfg.magic_base), (cfg.symbol != "" ? cfg.symbol : _Symbol), cfg.instance_id);
              }
            if(Kernel_IsStateCorrupt())
              {
               Kernel_Log("RECOVERY_BLOCKED_QUARANTINE", StringFormat("nonce=%s reason=ARCHIVE_OR_CLEAR_FAILED", INP_KernelRecoveryNonce));
              }
            else
              {
               if(INP_KernelResetTotalDDOnStart)
                  Kernel_ResetTotalDD("OPERATOR_INPUT_RESET");
               if(INP_KernelResetErrorStormOnStart)
                  Kernel_ResetErrorStorm("OPERATOR_INPUT_RESET");
               if(!Kernel_CommitRecoveryNonce(INP_KernelRecoveryNonce))
                 {
                  Kernel_Log("RECOVERY_NONCE_COMMIT_FAILED", StringFormat("nonce=%s", INP_KernelRecoveryNonce));
                  Kernel_TriggerKill("RECOVERY_NONCE_SAVE_FAILED");
                 }
              }
           }
        }
      else
        {
         Kernel_Log("RECOVERY_NONCE_CONSUMED", StringFormat("nonce=%s", INP_KernelRecoveryNonce));
        }
     }

   HandleDisabledReverseSuspectKill();

   if(INP_AMPEnable && INP_AMPApplyMarginCutoff && INP_AMPServerToCTOffsetMin == 0)
      Kernel_Log("KERNEL_WARN", "msg=AMP_CT_OFFSET_ZERO verify INP_AMPServerToCTOffsetMin vs broker server TZ (e.g. -480 for EET)");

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
   // V466-01: Enumerate all MT5 REASON_* cases: full cancel on permanent removal (REMOVE/CHARTCLOSE/PROGRAM),
   // orphan-only sweep on every other reason (CLOSE/ACCOUNT/INITFAILED/PARAMETERS/RECOMPILE/TEMPLATE/CHARTCHANGE/unknown)
   // so live TPs stay intact while already-orphaned TPs are never abandoned across config/symbol/magic reloads.
   const bool is_full_remove = (reason == REASON_REMOVE || reason == REASON_CHARTCLOSE ||
                                reason == REASON_PROGRAM);
   const bool is_orphan_only = !is_full_remove;
   AMP_Unbind(Kernel_MagicBase(), true, is_orphan_only);
   Kernel_Deinit(reason);
   Signals_ClearAll();
   PlatformMT5_Unbind();
  }

void OnTick()
  {
   if(!INP_AMPEnable || !INP_AMPUseRestingLimitTP)
     {
      AMP_RetryDisabledOrphanSweepIfPending();
      HandleDisabledReverseSuspectKill();
     }
   Kernel_Tick();
  }

void OnTimer()
  {
   if(!INP_AMPEnable || !INP_AMPUseRestingLimitTP)
     {
      AMP_RetryDisabledOrphanSweepIfPending();
      HandleDisabledReverseSuspectKill();
     }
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
