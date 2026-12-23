//+------------------------------------------------------------------+
//| Inputs.mqh                                                       |
//| Bucket 2: centralized MT5 EA inputs (keeps Core input-free)      |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_INPUTS_MQH
#define PLATFORM_MT5_INPUTS_MQH

#include "../../Core/PositionManager/PM.types.mqh"

input group "Kernel & Runtime"
input string           INP_KernelSymbol            = "";             // Trade symbol (blank=chart)
input ENUM_TIMEFRAMES  INP_KernelTimeframe         = PERIOD_CURRENT; // Timeframe (CURRENT=chart)
input AssetClass       INP_KernelAssetClass        = AC_Auto;        // Asset class profile (Auto/FX/Fut/Stk)
input DistanceUnitMode INP_KernelDistanceUnit      = DU_Auto;        // Distance unit (Auto/Points/Ticks)
input bool             INP_KernelUseTimer          = true;           // Enable timer-driven cycles
input int              INP_KernelTimerMs           = 500;            // Timer cadence (ms)
input bool             INP_KernelEntryOnNewBarOnly = true;           // Scan entries once per new bar
input bool             INP_KernelLogToFile         = false;          // Mirror logs to logs/*.csv
input bool             INP_KernelPersistState      = true;           // Persist latches & tracks to state/*.dat
input bool             INP_KernelStartPaused       = false;          // Start paused (no new entries)
input bool             INP_KernelStartKill         = false;          // Start with Kill switch active
input ulong            INP_KernelMagicBase         = 900000;         // Magic base (span=100 per chart)
input bool             INP_KernelFilterMagic       = true;           // Manage only EA magic trades

input group "Market Data & Session"
input int             INP_MarketDefaultBars       = 500;            // Default bars lookback
input int             INP_MarketMetaCacheSec      = 60;             // Symbol meta cache TTL (sec)
input bool            INP_MarketUseSessionFilter  = false;          // Enable custom session window
input int             INP_MarketSessionStartHour  = 0;              // Session start hour (0-23)
input int             INP_MarketSessionStartMin   = 0;              // Session start minute (0-59)
input int             INP_MarketSessionEndHour    = 24;             // Session end hour (0-24)
input int             INP_MarketSessionEndMin     = 0;              // Session end minute (0-59)
input bool            INP_MarketUseEntryCutoff    = false;          // Separate entry cutoff time
input int             INP_MarketEntryCutoffHour   = 0;              // Entry cutoff hour (0-23)
input int             INP_MarketEntryCutoffMin    = 0;              // Entry cutoff minute (0-59)
input bool            INP_MarketUseDailyBreak     = false;          // Enable daily exchange break
input int             INP_MarketBreakStartHour    = 16;             // Daily break start hour (0-23)
input int             INP_MarketBreakStartMin     = 0;              // Daily break start minute (0-59)
input int             INP_MarketBreakEndHour      = 17;             // Daily break end hour (0-23)
input int             INP_MarketBreakEndMin       = 0;              // Daily break end minute (0-59)
input bool            INP_MarketFlattenFriOnly    = false;          // Flatten on Friday close only
input int             INP_MarketFriFlattenHour    = -1;             // Friday flatten hour (-1=use end)
input int             INP_MarketFriFlattenMin     = 0;              // Friday flatten minute (0-59)
input int             INP_MarketTzOffsetMin       = 0;              // Session TZ offset vs server (min)
input int             INP_MarketExpiryBlockDays   = 0;              // Block entries N days pre-expiry
input int             INP_MarketExpiryFlattenHrs  = 0;              // Flatten N hours pre-expiry
input int             INP_MarketMaxStaleSec       = 120;            // Max tick staleness (sec, 0=off)

input group "State & Safety Limits"
input bool            INP_StateLogTelemetry       = true;           // Log periodic telemetry summaries
input int             INP_StateTelemetrySec       = 60;             // Telemetry log interval (sec)
input double          INP_StateMaxDailyDDPct      = 5.0;            // Max daily drawdown % (0=off)
input bool            INP_StateKillOnDailyDD      = false;          // Trigger Kill on daily DD breach
input double          INP_StateMaxTotalDDPct      = 0.0;            // Max peak-equity DD % (0=off)
input bool            INP_StateKillOnTotalDD      = false;          // Trigger Kill on total DD breach
input int             INP_StateErrorStormCount    = 5;              // Consecutive errors for ErrorStorm
input int             INP_StateLatencyWarnMs      = 2000;           // Tick latency warning (ms)

input group "Entry Signals (EMA Cross)"
input bool            INP_EntryEnableEMA          = true;           // Enable EMA crossover entry
input int             INP_EntryFastEMA            = 21;             // Fast EMA period
input int             INP_EntrySlowEMA            = 55;             // Slow EMA period
input int             INP_EntryATRPeriod          = 14;             // ATR period for SL/TP
input double          INP_EntryStopATRMult        = 2.0;            // Stop loss ATR multiplier
input double          INP_EntryTakeATRMult        = 3.0;            // Take profit ATR multiplier
input int             INP_EntryStrengthThreshold  = 60;             // Min EMA signal strength (0-100)
input bool            INP_EntryOncePerBar         = true;           // Emit at most one signal/bar

input group "Exit Signals"
input bool            INP_ExitEnableEMACross      = true;           // Exit on opposite EMA cross
input bool            INP_ExitAllowReverse        = false;          // Request reversal on cross exit
input int             INP_ExitMaxHoldBars         = 240;            // Max hold bars (0=disabled)

input group "Risk Management"
input double          INP_RiskPerTradePct         = 1.0;            // Risk per trade (% of equity)
input double          INP_MinRiskReward           = 1.5;            // Minimum reward:risk ratio
input double          INP_RiskMinStopPts          = 10.0;           // Min stop distance (pts or ticks)
input double          INP_RiskMaxMarginPct        = 50.0;           // Max free margin used/trade (%)
input double          INP_RiskMaxVolumeCap        = 0.0;            // Hard max volume cap (0=broker)
input bool            INP_RiskRequireIntVol       = false;          // Require whole contracts/shares
input double          INP_RiskRoundTurnCost       = 0.0;            // Round-turn cost/lot in R:R & risk

input group "Portfolio Constraints"
input int             INP_PortfolioMaxConcurrent      = 1;          // Max open positions (chart scope)
input int             INP_PortfolioMaxPerSymbol       = 1;          // Max open positions/symbol
input double          INP_PortfolioMaxOpenRiskPct     = 0.0;        // Max open risk % (chart scope, 0=off)
input bool            INP_PortfolioAllowHedgingSymbol = false;      // Allow hedge on HEDGING acct
input bool            INP_PortfolioSingleStratNet     = false;      // One strategy/symbol on netting

input group "Execution / OMS"
input int                     INP_ExecMaxDeviationPts  = 10;                // Max slippage deviation (units)
input double                  INP_ExecMaxSpreadPts     = 30.0;              // Max spread (pts/ticks, 0=off)
input ENUM_ORDER_TYPE_FILLING INP_ExecPreferredFilling = ORDER_FILLING_FOK; // Preferred order filling mode
input bool                    INP_ExecAutoFilling      = true;              // Auto-fallback filling mode
input int                     INP_ExecMaxRetries       = 3;                 // Retry attempts on transient err
input int                     INP_ExecRetryBackoffMs   = 200;               // Retry backoff base (ms)
input int                     INP_ExecFillPollMs       = 2000;              // Post-fill bracket poll (ms)

input group "Position Manager & Trailing"
input ENUM_PM_TrailMode INP_PMTrailMode            = PM_TRAIL_ATR;  // Trailing stop mode
input TriggerPriceMode  INP_PMTriggerPriceMode     = TPM_BidAsk;    // Trail/BE reference price mode
input double            INP_PMBETriggerR           = 1.0;           // Break-even trigger (R, 0=off)
input double            INP_PMBEBufferPts          = 5.0;           // Break-even buffer (pts/ticks)
input double            INP_PMTrailFixedPts        = 150.0;         // Fixed trail dist (pts/ticks)
input int               INP_PMTrailATRPeriod       = 14;            // ATR period for trailing
input double            INP_PMTrailATRMult         = 2.0;           // ATR trail multiplier
input double            INP_PMTrailPercent         = 1.0;           // Percent trail distance (%)
input int               INP_PMMinMovePoints        = 20;            // Min SL step move (pts/ticks)
input int               INP_PMModifyThrottleSec    = 5;             // Min seconds between SL edits
input int               INP_PMMaxModPerMin         = 6;             // Max SL edits per minute
input double            INP_PMMaxSpreadForTrail    = 40.0;          // Max spread to trail (0=off)
input int               INP_PMMaxBracketRetries    = 3;             // Bracket re-arm fails before exit
input int               INP_PMRearmIntervalSec     = 1;             // Min seconds between re-arm tries
input int               INP_PMDefaultPendingTTLSec = 3600;          // Pending order TTL (sec, 0=off)
input bool              INP_PMFlattenOnSessionEnd  = false;         // Flatten at custom session end

input group "Broker: AMP Futures (Optional)"
input bool              INP_AMPEnable              = false;         // Enable AMP Futures broker block
input bool              INP_AMPApplyMarginCutoff   = true;          // Apply AMP intraday session cutoff
input int               INP_AMPEntryCutoffHour     = 15;            // AMP entry cutoff hour (CT)
input int               INP_AMPEntryCutoffMin      = 30;            // AMP entry cutoff minute (CT)
input int               INP_AMPFlattenHour         = 15;            // AMP hard flatten hour (CT)
input int               INP_AMPFlattenMin          = 45;            // AMP hard flatten minute (CT)
input int               INP_AMPBreakStartHour      = 16;            // CME break start hour (CT)
input int               INP_AMPBreakStartMin       = 0;             // CME break start minute (CT)
input int               INP_AMPBreakEndHour        = 17;            // CME break end hour (CT)
input int               INP_AMPBreakEndMin         = 0;             // CME break end minute (CT)
input int               INP_AMPServerToCTOffsetMin = 0;             // Server-to-CT offset min (-480 EET)
input double            INP_AMPMarginSafetyMult    = 2.0;           // Margin safety multiplier (>1.0)
input double            INP_AMPMinMarginPerCtr     = 0.0;           // Min margin floor per contract
input bool              INP_AMPUseRestingLimitTP   = false;         // Use Limit TP instead of MIT TP
input int               INP_AMPExpiryBlockDays     = 3;             // Block entries N days pre-expiry
input int               INP_AMPExpiryFlattenHrs    = 24;            // Flatten N hours pre-expiry

#endif // PLATFORM_MT5_INPUTS_MQH
