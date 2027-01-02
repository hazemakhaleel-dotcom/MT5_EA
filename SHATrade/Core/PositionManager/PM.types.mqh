//+------------------------------------------------------------------+
//| PM.types.mqh                                                     |
//| Position Manager trailing modes, skip reasons, config & results  |
//+------------------------------------------------------------------+
#ifndef PM_TYPES_MQH
#define PM_TYPES_MQH

#include "../Shared/TSB.types.mqh"

enum ENUM_PM_TrailMode
  {
   PM_TRAIL_NONE    = 0,
   PM_TRAIL_BE_ONLY = 1,
   PM_TRAIL_FIXED   = 2,
   PM_TRAIL_ATR     = 3,
   PM_TRAIL_PERCENT = 4
  };

enum ENUM_PM_TrailSkip
  {
   PM_SKIP_NONE         = 0,
   PM_SKIP_DISABLED     = 1,
   PM_SKIP_SPREAD       = 2,
   PM_SKIP_THROTTLE     = 3,
   PM_SKIP_RATE_LIMIT   = 4,
   PM_SKIP_FREEZE       = 5,
   PM_SKIP_NOT_TIGHTER  = 6,
   PM_SKIP_MIN_MOVE     = 7,
   PM_SKIP_STOP_LEVEL   = 8,
   PM_SKIP_INVALID_DATA = 9
  };

struct PMTrailConfig
  {
   ENUM_PM_TrailMode mode;
   DistanceUnitMode  distance_unit;
   TriggerPriceMode  trigger_price_mode;
   double            be_trigger_r;
   double            be_buffer_pts;
   double            fixed_pts;
   double            atr_mult;
   double            percent;
   double            min_move_pts;
   int               modify_throttle_sec;
   int               max_mod_per_min;
   double            max_spread_pts;

   PMTrailConfig()
     {
      Reset();
     }

   void Reset()
     {
      mode                = PM_TRAIL_NONE;
      distance_unit       = DU_Auto;
      trigger_price_mode  = TPM_BidAsk;
      be_trigger_r        = 1.0;
      be_buffer_pts       = 5.0;
      fixed_pts           = 150.0;
      atr_mult            = 2.0;
      percent             = 1.0;
      min_move_pts        = 20.0;
      modify_throttle_sec = 5;
      max_mod_per_min     = 6;
      max_spread_pts      = 40.0;
     }
  };

struct PMConfig
  {
   PMTrailConfig trail;
   int           trail_atr_period;
   Timeframe     trail_atr_tf;
   int           max_bracket_retries;
   int           rearm_interval_sec;
   int           default_pending_ttl_sec;
   bool          flatten_on_session_end;
   bool          allow_hedging;

   PMConfig()
     {
      Reset();
     }

   void Reset()
     {
      trail.Reset();
      trail_atr_period        = 14;
      trail_atr_tf            = TF_CURRENT;
      max_bracket_retries     = 3;
      rearm_interval_sec      = 1;
      default_pending_ttl_sec = 3600;
      flatten_on_session_end  = false;
      allow_hedging           = false;
     }
  };

struct PMPositionTrack
  {
   ulong             ticket;
   double            initial_risk_dist;
   datetime          last_modify_time;
   datetime          mod_window_start;
   int               mod_count_in_window;
   bool              be_applied;
   ENUM_PM_TrailSkip last_skip_reason;

   PMPositionTrack()
     {
      Reset();
     }

   void Reset()
     {
      ticket              = 0;
      initial_risk_dist   = 0.0;
      last_modify_time    = 0;
      mod_window_start    = 0;
      mod_count_in_window = 0;
      be_applied          = false;
      last_skip_reason    = PM_SKIP_NONE;
     }
  };

struct PMTrailDecision
  {
   bool              should_modify;
   bool              is_be_move;
   double            new_sl;
   double            new_tp;
   ENUM_PM_TrailSkip skip_reason;

   PMTrailDecision()
     {
      Reset();
     }

   void Reset()
     {
      should_modify = false;
      is_be_move    = false;
      new_sl        = 0.0;
      new_tp        = 0.0;
      skip_reason   = PM_SKIP_NONE;
     }
  };

struct PMStepResult
  {
   bool        worked;
   int         exits_executed;
   int         cancels_executed;
   int         rearms_executed;
   int         trails_executed;
   bool        reverse_requested;
   int         reverse_count;
   EntrySignal reverse_signals[8];

   PMStepResult()
     {
      Reset();
     }

   void Reset()
     {
      worked            = false;
      exits_executed    = 0;
      cancels_executed  = 0;
      rearms_executed   = 0;
      trails_executed   = 0;
      reverse_requested = false;
      reverse_count     = 0;
      for(int i = 0; i < 8; ++i)
         reverse_signals[i].Reset();
     }
  };

inline string PM_SkipToString(const ENUM_PM_TrailSkip skip)
  {
   switch(skip)
     {
      case PM_SKIP_NONE:         return("NONE");
      case PM_SKIP_DISABLED:     return("DISABLED");
      case PM_SKIP_SPREAD:       return("Spread");
      case PM_SKIP_THROTTLE:     return("Throttle");
      case PM_SKIP_RATE_LIMIT:   return("RateLimit");
      case PM_SKIP_FREEZE:       return("Freeze");
      case PM_SKIP_NOT_TIGHTER:  return("NotTighter");
      case PM_SKIP_MIN_MOVE:     return("MinMove");
      case PM_SKIP_STOP_LEVEL:   return("StopLevel");
      case PM_SKIP_INVALID_DATA: return("InvalidData");
     }
   return("Unknown");
  }

#endif // PM_TYPES_MQH
