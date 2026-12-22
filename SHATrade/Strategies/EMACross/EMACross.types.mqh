//+------------------------------------------------------------------+
//| EMACross.types.mqh                                               |
//| Configuration DTO for plug-and-play EMACross strategy            |
//+------------------------------------------------------------------+
#ifndef STRATEGY_EMACROSS_TYPES_MQH
#define STRATEGY_EMACROSS_TYPES_MQH

struct EMACrossConfig
  {
   bool   enable_entry;
   int    fast_ema;
   int    slow_ema;
   int    atr_period;
   double stop_atr_mult;
   double take_atr_mult;
   int    min_strength;
   bool   once_per_bar;
   bool   enable_exit;
   bool   allow_reverse;
   ulong  owned_magic;

   EMACrossConfig()
     {
      Reset();
     }

   void Reset()
     {
      enable_entry  = true;
      fast_ema      = 21;
      slow_ema      = 55;
      atr_period    = 14;
      stop_atr_mult = 2.0;
      take_atr_mult = 3.0;
      min_strength  = 60;
      once_per_bar  = true;
      enable_exit   = true;
      allow_reverse = false;
      owned_magic   = 0;
     }
  };

#endif // STRATEGY_EMACROSS_TYPES_MQH
