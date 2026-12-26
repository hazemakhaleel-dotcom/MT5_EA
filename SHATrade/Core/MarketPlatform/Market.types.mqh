//+------------------------------------------------------------------+
//| Market.types.mqh                                                 |
//| MarketPlatform configuration DTO (MarketSnapshot is in TSB.types)|
//+------------------------------------------------------------------+
#ifndef MARKET_TYPES_MQH
#define MARKET_TYPES_MQH

#include "../Shared/TSB.types.mqh"
#include "../Shared/TSB.math.mqh"

struct MarketConfig
  {
   int              default_bars;
   int              meta_cache_sec;
   DistanceUnitMode distance_unit;
   bool             use_session_filter;
   int              session_start_min;
   int              session_end_min;
   bool             use_entry_cutoff;
   int              entry_cutoff_min;
   bool             use_daily_break;
   int              daily_break_start_min;
   int              daily_break_end_min;
   bool             flatten_friday_only;
   int              friday_flatten_min;
   int              session_tz_offset_min;
   int              expiry_block_days;
   int              expiry_flatten_hours;
   int              max_stale_sec;
   string           early_close_dates;

   MarketConfig()
     {
      Reset();
     }

   void Reset()
     {
      default_bars          = 500;
      meta_cache_sec        = 60;
      distance_unit         = DU_Auto;
      use_session_filter    = false;
      session_start_min     = 0;
      session_end_min       = 1440;
      use_entry_cutoff      = false;
      entry_cutoff_min      = 0;
      use_daily_break       = false;
      daily_break_start_min = 0;
      daily_break_end_min   = 0;
      flatten_friday_only   = false;
      friday_flatten_min    = -1;
      session_tz_offset_min = 0;
      expiry_block_days     = 0;
      expiry_flatten_hours  = 0;
      max_stale_sec         = 120;
      early_close_dates     = "";
     }
  };

inline int Market_HMToMin(const int hour, const int minute, const bool allow_24 = false)
  {
   if(allow_24 && hour >= 24)
      return(1440);
   return((int)TSB::Clamp((double)hour, 0.0, 23.0) * 60 + (int)TSB::Clamp((double)minute, 0.0, 59.0));
  }

inline bool Market_IsAllDigits(const string s)
  {
   const int len = StringLen(s);
   if(len <= 0)
      return(false);
   for(int i = 0; i < len; ++i)
     {
      const uint ch = StringGetCharacter(s, i);
      if(ch < '0' || ch > '9')
         return(false);
     }
   return(true);
  }

// Parses "HH:MM" (or bare "HH") into minutes-of-day [0..1439] (or 1440 when allow_24=true).
inline int Market_ParseHHMM(const string hhmm, const int fallback_min, const bool allow_24 = false)
  {
   int lo = 0;
   int hi = StringLen(hhmm) - 1;
   while(lo <= hi && StringGetCharacter(hhmm, lo) == ' ')
      lo++;
   while(hi >= lo && StringGetCharacter(hhmm, hi) == ' ')
      hi--;
   if(lo > hi)
      return(fallback_min);

   const string s = StringSubstr(hhmm, lo, hi - lo + 1);
   if(s == "-1")
      return(fallback_min);

   const int colon = StringFind(s, ":");
   if(colon == 0)
      return(fallback_min);

   string h_str = s;
   string m_str = "0";
   if(colon > 0)
     {
      h_str = StringSubstr(s, 0, colon);
      m_str = StringSubstr(s, colon + 1);
     }
   if(StringLen(h_str) > 2 || StringLen(m_str) > 2)
      return(fallback_min);
   if(!Market_IsAllDigits(h_str) || !Market_IsAllDigits(m_str))
      return(fallback_min);
   const int h = (int)StringToInteger(h_str);
   const int m = (int)StringToInteger(m_str);
   if(allow_24 && h == 24 && m == 0)
      return(1440);
   if(h < 0 || h > 23 || m < 0 || m > 59)
      return(fallback_min);
   return(h * 60 + m);
  }

#endif // MARKET_TYPES_MQH
