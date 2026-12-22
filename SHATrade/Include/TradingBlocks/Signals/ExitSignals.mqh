//+------------------------------------------------------------------+
//| ExitSignals.mqh                                                  |
//| Plug-and-play exit block registry and built-in exit advisors     |
//+------------------------------------------------------------------+
#ifndef EXITSIGNALS_MQH
#define EXITSIGNALS_MQH

#include "Signals.types.mqh"
#include "Entry.inputs.mqh"
#include "Exit.inputs.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Shared/TSB.math.mqh"

static IExitSignalBlock *g_exit_blocks[];

inline bool Signals_RegisterExit(IExitSignalBlock *block)
  {
   if(block == NULL || CheckPointer(block) == POINTER_INVALID)
      return(false);

   const int n = ArraySize(g_exit_blocks);
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == block)
         return(true);
     }

   ArrayResize(g_exit_blocks, n + 1);
   g_exit_blocks[n] = block;
   return(true);
  }

inline void Signals_ClearExits()
  {
   ArrayResize(g_exit_blocks, 0);
  }

inline int Signals_ExitBlockCount()
  {
   return(ArraySize(g_exit_blocks));
  }

inline bool Signals_AdviseExit(const PositionContext &pos,
                               const ENUM_TIMEFRAMES tf,
                               const MarketSnapshot &mkt,
                               ExitAdvice &out)
  {
   out.Reset();
   const int n = ArraySize(g_exit_blocks);
   if(n <= 0)
      return(false);

   int max_bars = 0;
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;
      const int req = g_exit_blocks[i].RequiredBars();
      if(req > max_bars)
         max_bars = req;
     }

   MqlRates rates[];
   bool have_rates = false;
   if(max_bars > 0)
      have_rates = Market_GetRates(pos.symbol, tf, max_bars, rates);

   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;

      if(g_exit_blocks[i].RequiredBars() > 0 && !have_rates)
         continue;

      ExitAdvice adv;
      if(g_exit_blocks[i].Evaluate(pos, tf, mkt, rates, adv) && adv.exit_now)
        {
         if(adv.strategy_tag == "")
            adv.strategy_tag = g_exit_blocks[i].Name();
         out = adv;
         return(true);
        }
     }

   return(false);
  }

// Built-in opposite EMA crossover exit / reversal advisor.
class CExitEMACross : public IExitSignalBlock
  {
public:
   string Name()
     {
      return("EMA_CROSS_EXIT");
     }

   int RequiredBars()
     {
      const int base = MathMax(MathMax(INP_EntryFastEMA, INP_EntrySlowEMA), INP_EntryATRPeriod);
      return(base * 3 + 10);
     }

   bool Evaluate(const PositionContext &pos,
                 const ENUM_TIMEFRAMES tf,
                 const MarketSnapshot &mkt,
                 const MqlRates &rates[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(!INP_ExitEnableEMACross)
         return(false);

      const int fast_p = INP_EntryFastEMA;
      const int slow_p = INP_EntrySlowEMA;
      const int atr_p  = INP_EntryATRPeriod;
      if(fast_p <= 0 || slow_p <= 0 || fast_p >= slow_p || atr_p <= 0)
         return(false);

      const int min_needed = MathMax(slow_p, atr_p) + 3;
      if(ArraySize(rates) < min_needed)
         return(false);

      const double fast1 = TSB::CalcEMA(rates, fast_p, 1);
      const double slow1 = TSB::CalcEMA(rates, slow_p, 1);
      const double fast2 = TSB::CalcEMA(rates, fast_p, 2);
      const double slow2 = TSB::CalcEMA(rates, slow_p, 2);
      if(fast1 <= 0.0 || slow1 <= 0.0 || fast2 <= 0.0 || slow2 <= 0.0)
         return(false);

      const bool bull_cross = (fast2 <= slow2 && fast1 > slow1);
      const bool bear_cross = (fast2 >= slow2 && fast1 < slow1);

      const bool should_exit = (pos.is_long && bear_cross) || (!pos.is_long && bull_cross);
      if(!should_exit)
         return(false);

      out_adv.exit_now     = true;
      out_adv.strategy_tag = "EMA_CROSS";

      if(!INP_ExitAllowReverse || !mkt.data_valid || mkt.bid <= 0.0 || mkt.ask <= 0.0)
        {
         out_adv.reason = XR_Stop;
         return(true);
        }

      const double atr1 = TSB::CalcATR(rates, atr_p, 1);
      if(atr1 <= 0.0)
        {
         out_adv.reason = XR_Stop;
         return(true);
        }

      const double stop_dist = atr1 * (INP_EntryStopATRMult > 0.0 ? INP_EntryStopATRMult : 2.0);
      const double take_dist = atr1 * (INP_EntryTakeATRMult > 0.0 ? INP_EntryTakeATRMult : 3.0);
      const double sep_ratio = MathAbs(fast1 - slow1) / atr1;

      out_adv.reason           = XR_Reverse;
      out_adv.reverse_strength = (int)TSB::Clamp(60.0 + (sep_ratio * 35.0), 60.0, 95.0);

      if(bear_cross)
        {
         out_adv.reverse_side    = ES_Short;
         out_adv.reverse_sl_hint = TSB::NormalizePrice(mkt.bid + stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_adv.reverse_tp_hint = TSB::NormalizePrice(mkt.bid - take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }
      else
        {
         out_adv.reverse_side    = ES_Long;
         out_adv.reverse_sl_hint = TSB::NormalizePrice(mkt.ask - stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_adv.reverse_tp_hint = TSB::NormalizePrice(mkt.ask + take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }

      return(true);
     }
  };

// Built-in wall-clock time-based exit advisor (no bar history needed).
class CExitMaxHoldBars : public IExitSignalBlock
  {
public:
   string Name()
     {
      return("MAX_HOLD_BARS");
     }

   int RequiredBars()
     {
      return(0);
     }

   bool Evaluate(const PositionContext &pos,
                 const ENUM_TIMEFRAMES tf,
                 const MarketSnapshot &mkt,
                 const MqlRates &rates[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(INP_ExitMaxHoldBars <= 0 || pos.open_time <= 0 || mkt.time < pos.open_time)
         return(false);

      const int period_sec = Adapter_PeriodSeconds(tf);
      if(period_sec <= 0)
         return(false);

      const long held_bars = ((long)mkt.time - (long)pos.open_time) / (long)period_sec;
      if(held_bars >= (long)INP_ExitMaxHoldBars)
        {
         out_adv.exit_now     = true;
         out_adv.reason       = XR_Time;
         out_adv.strategy_tag = "MAX_HOLD_BARS";
         return(true);
        }

      return(false);
     }
  };

#endif // EXITSIGNALS_MQH
