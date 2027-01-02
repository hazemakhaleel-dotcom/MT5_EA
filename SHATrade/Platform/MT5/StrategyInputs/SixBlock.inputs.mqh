//+------------------------------------------------------------------+
//| SixBlock.inputs.mqh                                              |
//| Bucket 2 MT5 inputs for the swappable 6-Block Strategy Framework |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_SIXBLOCK_INPUTS_MQH
#define PLATFORM_MT5_SIXBLOCK_INPUTS_MQH

#include "../../../Strategies/SixBlock/S6B.Types.mqh"

input group "Strategy: Six-Block Framework"
input S6BEdgeId       INP_S6BEdgeId          = S6B_EDGE_DONCHIAN; // Primary Block 3 edge module
input int             INP_S6BSecondaryEdgeId = -1;                // Optional 2nd edge for composite (-1=off)
input S6BLane         INP_S6BLane            = S6B_LANE_SLOW;     // Lane mode (Slow OVN / Fast Day)
input S6BDirMask      INP_S6BAllowedDirs     = S6B_DIR_BOTH;      // Allowed trade direction mask
input ENUM_TIMEFRAMES INP_S6BAnchorTF        = PERIOD_D1;         // Block 2 weather anchor timeframe
input bool            INP_S6BUseAnchorFetch  = false;             // Fetch anchor TF bars via Market_GetBars
input int             INP_S6BAnchorSMAPeriod = 200;               // Block 2 direction SMA period
input double          INP_S6BChopTrendMax    = 52.0;              // Max chop14 for trend weather
input double          INP_S6BChopSideMin     = 55.0;              // Min chop14 for sideways weather
input double          INP_S6BStormATRMult    = 2.5;               // Hurricane ATR/ATR50 multiplier
input double          INP_S6BStormBarMult    = 3.5;               // Hurricane bar-range/ATR multiplier
input int             INP_S6BSessionStartHM  = 100;               // Edge session start HHMM (CT)
input int             INP_S6BSessionEndHM    = 1400;              // Edge session end HHMM (CT)
input int             INP_S6BFastFlattenHM   = 1255;              // Fast lane daily flatten HHMM (CT)
input double          INP_S6BSLATRMult       = 2.0;               // Initial stop ATR multiplier
input double          INP_S6BTPATRMult       = 0.0;               // Optional TP ATR mult (0=off)
input int             INP_S6BDonchianLB      = 55;                // Module A Donchian lookback bars
input double          INP_S6BKeltnerMult     = 1.5;               // Module B/C Keltner band mult
input double          INP_S6BBreakBufATR     = 0.25;              // Module A trendline break buffer ATR
input double          INP_S6BMinRelVol       = 1.2;               // Module A min relative volume
input double          INP_S6BCLVThreshold    = 0.2;               // Module B min CLV magnitude
input double          INP_S6BRTHImpulseK     = 1.0;               // Fast F3 opening impulse ATR mult
input int             INP_S6BTOMLongRemWD    = 5;                 // Module D long entry rem workdays
input int             INP_S6BTOMShortInWD    = 1;                 // Module D short entry workday
input int             INP_S6BTOMShortOutWD   = 5;                 // Module D short exit workday
input int             INP_S6BEarlyCutBars    = 0;                 // Block 5 dead-trade cut bars (0=off)
input double          INP_S6BEarlyCutR       = -0.45;             // Block 5 dead-trade cut R threshold
input bool            INP_S6BFirstProfitExit = false;             // Block 5 exit on first profit close
input bool            INP_S6BUseLimitEntry   = false;             // Block 4 timed pullback limit order
input double          INP_S6BLimitOffsetATR  = 0.25;              // Block 4 limit offset fraction of SL
input int             INP_S6BLimitTTLSec     = 14400;             // Block 4 limit order TTL (sec)
input bool            INP_S6BOneShotPerDay   = false;             // Block 4 max 1 signal per day
input bool            INP_S6BRespectWeather  = true;              // Block 4 obey weather state gate
input bool            INP_S6BRespectHurr     = true;              // Block 4 obey Hurricane guard
input int             INP_S6BMinStrength     = 75;                // Signal priority strength (0-100)

#endif // PLATFORM_MT5_SIXBLOCK_INPUTS_MQH
