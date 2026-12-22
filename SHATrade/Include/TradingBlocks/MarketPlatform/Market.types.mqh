//+------------------------------------------------------------------+
//| Market.types.mqh                                                 |
//| MarketPlatform configuration DTO (MarketSnapshot is in TSB.types)|
//+------------------------------------------------------------------+
#ifndef MARKET_TYPES_MQH
#define MARKET_TYPES_MQH

#include "../Shared/TSB.types.mqh"

struct MarketConfig
  {
   int  default_bars;
   int  meta_cache_sec;
   bool use_session_filter;
   int  session_start_hour;
   int  session_end_hour;
   int  max_stale_sec;

   MarketConfig()
     {
      Reset();
     }

   void Reset()
     {
      default_bars       = 500;
      meta_cache_sec     = 60;
      use_session_filter = false;
      session_start_hour = 0;
      session_end_hour   = 24;
      max_stale_sec      = 120;
     }
  };

#endif // MARKET_TYPES_MQH
