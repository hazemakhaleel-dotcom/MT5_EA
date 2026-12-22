//+------------------------------------------------------------------+
//| Signals.types.mqh                                                |
//| Plug-and-play entry/exit block interfaces and built-in configs   |
//+------------------------------------------------------------------+
#ifndef SIGNALS_TYPES_MQH
#define SIGNALS_TYPES_MQH

#include "../Shared/TSB.types.mqh"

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

struct MaxHoldConfig
  {
   int   max_hold_bars;
   ulong owned_magic;

   MaxHoldConfig()
     {
      Reset();
     }

   void Reset()
     {
      max_hold_bars = 240;
      owned_magic   = 0;
     }
  };

// Plug-and-play entry signal interface (MQL5 interface methods are implicitly public & pure virtual).
interface IEntrySignalBlock
  {
   string Name();
   int    RequiredBars();
   bool   Evaluate(const string symbol,
                   const ENUM_TIMEFRAMES tf,
                   const MarketSnapshot &mkt,
                   const MqlRates &rates[],
                   EntrySignal &out_sig);
  };

// Plug-and-play exit signal interface.
interface IExitSignalBlock
  {
   string Name();
   int    RequiredBars();
   bool   Evaluate(const PositionInfo &pos,
                   const ENUM_TIMEFRAMES tf,
                   const MarketSnapshot &mkt,
                   const MqlRates &rates[],
                   ExitAdvice &out_adv);
  };

#endif // SIGNALS_TYPES_MQH
