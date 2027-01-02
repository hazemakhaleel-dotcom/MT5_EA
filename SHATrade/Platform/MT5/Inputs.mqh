//+------------------------------------------------------------------+
//| Inputs.mqh                                                       |
//| Bucket 2: centralized MT5 EA inputs (keeps Core input-free)      |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_INPUTS_MQH
#define PLATFORM_MT5_INPUTS_MQH

#include "../../Core/PositionManager/PM.types.mqh"

enum ENUM_StrategyId
  {
   STRAT_EMA_CROSS = 0,  // EMA Cross (Trend Crossover)
   STRAT_SIX_BLOCK = 1   // Six-Block Modular Framework (V2.4c)
  };

input group "Strategy Selector"
input ENUM_StrategyId INP_StrategyId              = STRAT_EMA_CROSS; // Active strategy

#include "StrategyInputs/EMACross.inputs.mqh"
#include "StrategyInputs/SixBlock.inputs.mqh"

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
input bool             INP_KernelStartPaused       = true;           // Start paused (no new entries)
input bool             INP_KernelStartKill         = false;          // Start with Kill switch active
input bool             INP_KernelClearLatches      = false;          // One-shot reset Kill/DD/ErrorStorm
input ulong            INP_KernelMagicBase         = 900000;         // Magic base (span=100 per chart)
input bool             INP_KernelFilterMagic       = true;           // Manage only EA magic trades

input group "Market Data & Session"
input int             INP_MarketDefaultBars       = 500;            // Default bars lookback
input int             INP_MarketMetaCacheSec      = 60;             // Symbol meta cache TTL (sec)
input bool            INP_MarketUseSessionFilter  = false;          // Enable custom session window
input string          INP_MarketSessionStart      = "00:00";        // Session start HH:MM
input string          INP_MarketSessionEnd        = "24:00";        // Session end HH:MM (24:00=full)
input bool            INP_MarketUseEntryCutoff    = false;          // Separate entry cutoff time
input string          INP_MarketEntryCutoff       = "00:00";        // Entry cutoff HH:MM
input bool            INP_MarketUseDailyBreak     = false;          // Enable daily exchange break
input string          INP_MarketBreakStart        = "16:00";        // Daily break start HH:MM
input string          INP_MarketBreakEnd          = "17:00";        // Daily break end HH:MM
input bool            INP_MarketFlattenFriOnly    = false;          // Flatten on Friday close only
input string          INP_MarketFriFlatten        = "";             // Friday flatten HH:MM (blank=off)
input string          INP_MarketEarlyCloseDates   = "";             // Early-close YYYY-MM-DD=HH:MM CSV
input int             INP_MarketTzOffsetMin       = 0;              // Session TZ offset vs server (min)
input int             INP_MarketExpiryBlockDays   = 0;              // Pre-expiry block days (0=AMP,-1=off)
input int             INP_MarketExpiryFlattenHrs  = 0;              // Pre-expiry flatten hrs (0=AMP,-1=off)
input int             INP_MarketMaxStaleSec       = 120;            // Max tick staleness (sec, 0=off)

input group "State & Safety Limits"
input bool            INP_StateLogTelemetry       = true;           // Log periodic telemetry summaries
input int             INP_StateTelemetrySec       = 60;             // Telemetry log interval (sec)
input double          INP_StateMaxDailyDDPct      = 3.0;            // Max daily drawdown % (0=off)
input bool            INP_StateKillOnDailyDD      = true;           // Trigger Kill on daily DD breach
input double          INP_StateMaxTotalDDPct      = 8.0;            // Max peak-equity DD % (0=off)
input bool            INP_StateKillOnTotalDD      = true;           // Trigger Kill on total DD breach
input double          INP_StateSoftBrakeDDPct     = 0.0;            // Soft brake DD trigger % (0=off)
input double          INP_StateSoftBrakeResetPct  = 4.0;            // Soft brake reset DD %
input int             INP_StateErrorStormCount    = 5;              // Consecutive errors for ErrorStorm
input int             INP_StateLatencyWarnMs      = 2000;           // Tick latency warning (ms)

input group "Shared Exit Signals"
input int             INP_ExitMaxHoldBars         = 240;            // Max hold bars (0=disabled)

input group "Risk Management"
input double          INP_RiskPerTradePct         = 0.5;            // Risk per trade (% of equity)
input double          INP_MinRiskReward           = 1.5;            // Minimum reward:risk ratio
input double          INP_RiskMinStopPts          = 10.0;           // Min stop distance (pts or ticks)
input double          INP_RiskMaxMarginPct        = 50.0;           // Max free margin used/trade (%)
input double          INP_RiskMaxVolumeCap        = 0.0;            // Hard max volume cap (0=broker)
input bool            INP_RiskRequireIntVol       = false;          // Require whole contracts/shares
input double          INP_RiskRoundTurnCost       = 0.0;            // Round-turn cost/lot in R:R & risk
input SizingMode      INP_RiskSizingMode          = SM_Floor;       // Sizing mode (Floor / ThreeZone)
input double          INP_RiskMaxSingleTradePct   = 0.0;            // Hard single-trade stop cap % (0=off)
input double          INP_RiskQuietFloorUSD       = 0.0;            // Zone 3 quiet-bar floor USD (0=off)
input bool            INP_RiskRoundNearestInt     = false;          // Zone 3 nearest-integer rounding
input double          INP_RiskMaxPosMarginPct     = 0.0;            // Single-pos margin cap % (0=off)

input group "Portfolio Constraints"
input int             INP_PortfolioMaxConcurrent      = 1;          // Max open positions (chart scope)
input int             INP_PortfolioMaxPerSymbol       = 1;          // Max open positions/symbol
input double          INP_PortfolioMaxOpenRiskPct     = 2.0;        // Max open risk % (chart scope, 0=off)
input bool            INP_PortfolioAllowHedgingSymbol = false;      // Allow hedge on HEDGING acct
input bool            INP_PortfolioSingleStratNet     = false;      // One strategy/symbol on netting
input SectorId        INP_PortfolioSector             = SEC_Other;  // Symbol sector for account caps
input int             INP_PortfolioUsdFxDir           = 0;          // Long USD FX sign (+1/-1/0)
input bool            INP_PortfolioClampToFit         = false;      // Step qty down to fit all caps
input double          INP_PortfolioMaxTotalMarginPct  = 0.0;        // Account total margin cap % (0=off)
input double          INP_PortfolioMaxUsdFxRiskPct    = 0.0;        // Same-dir USD FX open risk % (0=off)
input double          INP_PortfolioMaxAgRiskPct       = 0.0;        // Ag/Grains open risk cap % (0=off)
input int             INP_PortfolioMaxAgOpenCount     = 0;          // Max open Ag/Grains trades (0=off)
input bool            INP_PortfolioCoordEnable        = false;      // Share exposure across MT5 charts
input int             INP_PortfolioCoordTTLSec        = 120;        // Coordinator slot stale TTL (sec)

input group "Execution / OMS"
input int                     INP_ExecMaxDeviationPts  = 10;                // Max slippage deviation (units)
input double                  INP_ExecMaxSpreadPts     = 30.0;              // Max spread (pts/ticks, 0=off)
input ENUM_ORDER_TYPE_FILLING INP_ExecPreferredFilling = ORDER_FILLING_FOK; // Preferred order filling mode
input bool                    INP_ExecAutoFilling      = true;              // Auto-fallback filling mode
input int                     INP_ExecMaxRetries       = 3;                 // Retry attempts on transient err
input int                     INP_ExecRetryBackoffMs   = 200;               // Retry backoff base (ms)
input int                     INP_ExecFillPollMs       = 2000;              // Post-fill bracket poll (ms)
input bool                    INP_ExecAllowDeferredSL  = false;             // Allow deferred SL on StopLevel

input group "Position Manager & Trailing"
input ENUM_PM_TrailMode INP_PMTrailMode            = PM_TRAIL_ATR;  // Trailing stop mode
input TriggerPriceMode  INP_PMTriggerPriceMode     = TPM_BidAsk;    // Trail/BE reference price mode
input double            INP_PMBETriggerR           = 1.0;           // Break-even trigger (R, 0=off)
input double            INP_PMBEBufferPts          = 5.0;           // Break-even buffer (pts/ticks)
input double            INP_PMTrailFixedPts        = 150.0;         // Fixed trail dist (pts/ticks)
input int               INP_PMTrailATRPeriod       = 14;            // ATR period for trailing
input ENUM_TIMEFRAMES   INP_PMTrailATRTF           = PERIOD_CURRENT;// ATR trail timeframe (CURRENT=chart)
input double            INP_PMTrailATRMult         = 2.0;           // ATR trail multiplier
input double            INP_PMTrailPercent         = 1.0;           // Percent trail distance (%)
input double            INP_PMMinMovePoints        = 20.0;          // Min SL step move (pts/ticks)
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
input string            INP_AMPEntryCutoff         = "15:30";       // AMP entry cutoff HH:MM (CT)
input string            INP_AMPFlatten             = "15:45";       // AMP hard flatten HH:MM (CT)
input int               INP_AMPServerToCTOffsetMin = 0;             // Server-to-CT offset min (-360 UTC/CST)
input double            INP_AMPMarginSafetyMult    = 2.0;           // Margin safety multiplier (>1.0)
input double            INP_AMPMinMarginPerCtr     = 0.0;           // Min margin floor per contract

#endif // PLATFORM_MT5_INPUTS_MQH
