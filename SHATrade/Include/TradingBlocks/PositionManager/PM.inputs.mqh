//+------------------------------------------------------------------+
//| PM.inputs.mqh                                                    |
//| Position Manager trailing, BE, throttle, and housekeeping inputs |
//+------------------------------------------------------------------+
#ifndef PM_INPUTS_MQH
#define PM_INPUTS_MQH

#include "PM.types.mqh"

input group "Position Manager & Trailing"
input ENUM_PM_TrailMode INP_PMTrailMode            = PM_TRAIL_ATR; // Trailing stop mode
input double            INP_PMBETriggerR           = 1.0;          // Break-even trigger (R, 0=off)
input double            INP_PMBEBufferPts          = 5.0;          // Break-even buffer (points)
input double            INP_PMTrailFixedPts        = 150.0;        // Fixed trail distance (points)
input int               INP_PMTrailATRPeriod       = 14;           // ATR period for trailing
input double            INP_PMTrailATRMult         = 2.0;          // ATR trail multiplier
input double            INP_PMTrailPercent         = 1.0;          // Percent trail distance (%)
input int               INP_PMMinMovePoints        = 20;           // Min SL step move (points)
input int               INP_PMModifyThrottleSec    = 5;            // Min seconds between SL edits
input int               INP_PMMaxModPerMin         = 6;            // Max SL edits per minute
input double            INP_PMMaxSpreadForTrail    = 40.0;         // Max spread to trail (pts, 0=off)
input int               INP_PMMaxBracketRetries    = 3;            // Bracket re-arm fails before exit
input int               INP_PMDefaultPendingTTLSec = 3600;         // Pending order TTL (sec, 0=off)
input bool              INP_PMFlattenOnSessionEnd  = false;        // Flatten positions at session end

#endif // PM_INPUTS_MQH
