//+------------------------------------------------------------------+
//| Inputs.mqh                                                       |
//| Bucket 2: centralized MT5 EA inputs (keeps Core input-free)      |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_INPUTS_MQH
#define PLATFORM_MT5_INPUTS_MQH

#include "../../Core/PositionManager/PM.types.mqh"

input group "Kernel & Runtime"
input string          INP_KernelSymbol            = "";             // Trade symbol (blank=chart)
input ENUM_TIMEFRAMES INP_KernelTimeframe         = PERIOD_CURRENT; // Timeframe (CURRENT=chart)
input bool            INP_KernelUseTimer          = true;           // Enable timer-driven cycles
input int             INP_KernelTimerMs           = 500;            // Timer cadence (ms)
input bool            INP_KernelEntryOnNewBarOnly = true;           // Scan entries once per new bar
input bool            INP_KernelLogToFile         = false;          // Mirror logs to logs/*.csv
input bool            INP_KernelStartPaused       = false;          // Start paused (no new entries)
input bool            INP_KernelStartKill         = false;          // Start with Kill switch active
input ulong           INP_KernelMagicBase         = 900000;         // Magic base (span=100 per chart)
input bool            INP_KernelFilterMagic       = true;           // Manage only EA magic trades

input group "Market Data & Session"
input int             INP_MarketDefaultBars       = 500;            // Default bars lookback
input int             INP_MarketMetaCacheSec      = 60;             // Symbol meta cache TTL (sec)
input bool            INP_MarketUseSessionFilter  = false;          // Enable custom session hours
input int             INP_MarketSessionStartHour  = 0;              // Session start hour (0-23)
input int             INP_MarketSessionEndHour    = 24;             // Session end hour (1-24)
input int             INP_MarketMaxStaleSec       = 120;            // Max tick staleness (sec, 0=off)

input group "State & Safety Limits"
input bool            INP_StateLogTelemetry       = true;           // Log periodic telemetry summaries
input int             INP_StateTelemetrySec       = 60;             // Telemetry log interval (sec)
input double          INP_StateMaxDailyDDPct      = 5.0;            // Max daily drawdown % (0=off)
input bool            INP_StateKillOnDailyDD      = false;          // Trigger Kill on daily DD breach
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
input double          INP_RiskMinStopPts          = 10.0;           // Minimum stop distance (points)
input double          INP_RiskMaxMarginPct        = 50.0;           // Max free margin used/trade (%)

input group "Portfolio Constraints"
input int             INP_PortfolioMaxConcurrent      = 1;          // Max open positions total
input int             INP_PortfolioMaxPerSymbol       = 1;          // Max open positions/symbol
input bool            INP_PortfolioAllowHedgingSymbol = false;      // Allow hedge on HEDGING acct

input group "Execution / OMS"
input int                     INP_ExecMaxDeviationPts  = 10;                // Max slippage deviation (pts)
input double                  INP_ExecMaxSpreadPts     = 30.0;              // Max allowed spread (pts, 0=off)
input ENUM_ORDER_TYPE_FILLING INP_ExecPreferredFilling = ORDER_FILLING_FOK; // Preferred order filling mode
input bool                    INP_ExecAutoFilling      = true;              // Auto-fallback filling mode
input int                     INP_ExecMaxRetries       = 3;                 // Retry attempts on transient err
input int                     INP_ExecRetryBackoffMs   = 200;               // Retry backoff base (ms)
input int                     INP_ExecFillPollMs       = 2000;              // Post-fill bracket poll (ms)

input group "Position Manager & Trailing"
input ENUM_PM_TrailMode INP_PMTrailMode            = PM_TRAIL_ATR;  // Trailing stop mode
input double            INP_PMBETriggerR           = 1.0;           // Break-even trigger (R, 0=off)
input double            INP_PMBEBufferPts          = 5.0;           // Break-even buffer (points)
input double            INP_PMTrailFixedPts        = 150.0;         // Fixed trail distance (points)
input int               INP_PMTrailATRPeriod       = 14;            // ATR period for trailing
input double            INP_PMTrailATRMult         = 2.0;           // ATR trail multiplier
input double            INP_PMTrailPercent         = 1.0;           // Percent trail distance (%)
input int               INP_PMMinMovePoints        = 20;            // Min SL step move (points)
input int               INP_PMModifyThrottleSec    = 5;             // Min seconds between SL edits
input int               INP_PMMaxModPerMin         = 6;             // Max SL edits per minute
input double            INP_PMMaxSpreadForTrail    = 40.0;          // Max spread to trail (pts, 0=off)
input int               INP_PMMaxBracketRetries    = 3;             // Bracket re-arm fails before exit
input int               INP_PMRearmIntervalSec     = 1;             // Min seconds between re-arm tries
input int               INP_PMDefaultPendingTTLSec = 3600;          // Pending order TTL (sec, 0=off)
input bool              INP_PMFlattenOnSessionEnd  = false;         // Flatten at custom session end

#endif // PLATFORM_MT5_INPUTS_MQH
