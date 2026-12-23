//+------------------------------------------------------------------+
//| Market.types.mqh                                                 |
//| MarketPlatform configuration DTO (MarketSnapshot is in TSB.types)|
//+------------------------------------------------------------------+
#ifndef MARKET_TYPES_MQH
#define MARKET_TYPES_MQH

#include "../Shared/TSB.types.mqh"

struct MarketConfig
  {
   int              default_bars;
   int              meta_cache_sec;
   DistanceUnitMode distance_unit;
   bool             use_session_filter;
   int              session_start_hour;
   int              session_start_min;
   int              session_end_hour;
   int              session_end_min;
   bool             use_entry_cutoff;
   int              entry_cutoff_hour;
   int              entry_cutoff_min;
   bool             use_daily_break;
   int              daily_break_start_hour;
   int              daily_break_start_min;
   int              daily_break_end_hour;
   int              daily_break_end_min;
   bool             flatten_friday_only;
   int              friday_flatten_hour;
   int              friday_flatten_min;
   int              session_tz_offset_min;
   int              expiry_block_days;
   int              expiry_flatten_hours;
   int              max_stale_sec;

   MarketConfig()
     {
      Reset();
     }

   void Reset()
     {
      default_bars           = 500;
      meta_cache_sec         = 60;
      distance_unit          = DU_Auto;
      use_session_filter     = false;
      session_start_hour     = 0;
      session_start_min      = 0;
      session_end_hour       = 24;
      session_end_min        = 0;
      use_entry_cutoff       = false;
      entry_cutoff_hour      = 0;
      entry_cutoff_min       = 0;
      use_daily_break        = false;
      daily_break_start_hour = 0;
      daily_break_start_min  = 0;
      daily_break_end_hour   = 0;
      daily_break_end_min    = 0;
      flatten_friday_only    = false;
      friday_flatten_hour    = -1;
      friday_flatten_min     = 0;
      session_tz_offset_min  = 0;
      expiry_block_days      = 0;
      expiry_flatten_hours   = 0;
      max_stale_sec          = 120;
     }
  };

#endif // MARKET_TYPES_MQH
