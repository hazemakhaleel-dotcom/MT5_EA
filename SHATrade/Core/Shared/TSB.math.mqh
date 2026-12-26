//+------------------------------------------------------------------+
//| TSB.math.mqh                                                     |
//| Pure math, rounding, normalization, EMA, and ATR helpers         |
//+------------------------------------------------------------------+
#ifndef TSB_MATH_MQH
#define TSB_MATH_MQH

#include "TSB.types.mqh"

namespace TSB
  {
   inline bool IsFinite(const double value)
     {
      return(value == value && (value - value) == 0.0);
     }

   inline double RoundToStep(const double value, const double step)
     {
      if(!IsFinite(value))
         return(0.0);
      if(!IsFinite(step) || step <= 0.0)
         return(value);
      const double ratio = value / step;
      if(!IsFinite(ratio))
         return(0.0);
      return(MathRound(ratio) * step);
     }

   // Floors toward zero for non-negative values so lot sizing never exceeds risk cap.
   inline double FloorToStep(const double value, const double step)
     {
      if(!IsFinite(value) || value <= 0.0)
         return(0.0);
      if(!IsFinite(step) || step <= 0.0)
         return(value);
      const double ratio = value / step;
      if(!IsFinite(ratio))
         return(0.0);
      const double eps   = MathMin(1e-9, MathMax(1e-12, ratio * 1e-12));
      return(MathFloor(ratio + eps) * step);
     }

   inline int StepDigits(const double step)
     {
      if(!IsFinite(step) || step <= 0.0)
         return(2);
      double scaled = step;
      int digits = 0;
      while(digits < 8 && MathAbs(scaled - MathRound(scaled)) > 1e-8)
        {
         scaled *= 10.0;
         digits++;
        }
      return(digits);
     }

   inline double NormalizePrice(const double price, const double tick_size, const int digits)
     {
      if(!IsFinite(price) || price <= 0.0)
         return(0.0);
      double p = price;
      if(IsFinite(tick_size) && tick_size > 0.0)
         p = RoundToStep(p, tick_size);
      const int d = (digits >= 0 ? digits : 0);
      return(NormalizeDouble(p, d));
     }

   inline double PointsToOffset(const double points, const double point, const bool add)
     {
      if(!IsFinite(points) || !IsFinite(point) || point <= 0.0)
         return(0.0);
      const double delta = points * point;
      if(!IsFinite(delta))
         return(0.0);
      return(add ? delta : -delta);
     }

   inline double PriceToPoints(const double from, const double to, const double point)
     {
      if(!IsFinite(from) || !IsFinite(to) || !IsFinite(point) || point <= 0.0)
         return(0.0);
      const double res = (to - from) / point;
      return(IsFinite(res) ? res : 0.0);
     }

   inline double Clamp(const double value, const double lo, const double hi)
     {
      if(!IsFinite(value))
         return(lo);
      if(value < lo)
         return(lo);
      if(value > hi)
         return(hi);
      return(value);
     }

   // Resolves the active user-facing distance unit (points vs exchange ticks).
   inline double DistanceUnit(const SymbolMeta &meta, const DistanceUnitMode mode)
     {
      if(mode == DU_Ticks)
         return(meta.tick_size > 0.0 ? meta.tick_size : meta.point);
      if(mode == DU_Points)
         return(meta.point > 0.0 ? meta.point : meta.tick_size);
      if(meta.tick_size > 0.0 && meta.point > 0.0 && meta.tick_size > (meta.point * 1.0001))
         return(meta.tick_size);
      return(meta.point > 0.0 ? meta.point : meta.tick_size);
     }

   // Shared bounded-seed EMA runner for CalcEMA and CalcEMAPair (V464-19).
   inline bool CalcEMARun(const Bar &bars[], const int period, const int target_shift,
                          const bool want_prev, double &ema_out, double &prev_out)
     {
      ema_out  = 0.0;
      prev_out = 0.0;
      const int size      = ArraySize(bars);
      const int min_shift = (want_prev ? (target_shift + 1) : target_shift);
      if(period <= 0 || target_shift < 0 || size < min_shift + period)
         return(false);

      const int max_win    = min_shift + MathMax(period * 5 + 10, 100);
      const int eff_size   = (size > max_win ? max_win : size);
      const int seed_start = eff_size - period;
      double sum = 0.0;
      for(int i = seed_start; i < eff_size; ++i)
        {
         if(!IsFinite(bars[i].close))
            return(false);
         sum += bars[i].close;
        }

      double ema = sum / (double)period;
      const double alpha = 2.0 / ((double)period + 1.0);
      if(want_prev && seed_start == target_shift + 1)
         prev_out = ema;
      for(int i = seed_start - 1; i >= target_shift; --i)
        {
         if(!IsFinite(bars[i].close))
            return(false);
         ema = (bars[i].close * alpha) + (ema * (1.0 - alpha));
         if(want_prev && i == target_shift + 1)
            prev_out = ema;
        }

      if(!IsFinite(ema) || (want_prev && !IsFinite(prev_out)))
         return(false);
      ema_out = ema;
      return(true);
     }

   // Series-ordered bars[] (bars[0] = newest, bars[n-1] = oldest).
   inline double CalcEMA(const Bar &bars[], const int period, const int shift)
     {
      double ema = 0.0, dummy = 0.0;
      if(!CalcEMARun(bars, period, shift, false, ema, dummy))
         return(0.0);
      return(ema);
     }

   // Single-pass EMA computation for shift=1 and shift=2 with bounded seed depth.
   inline bool CalcEMAPair(const Bar &bars[], const int period, double &ema1_out, double &ema2_out)
     {
      return(CalcEMARun(bars, period, 1, true, ema1_out, ema2_out));
     }

   // Wilder ATR on series-ordered bars[] (bars[0] = newest, bars[n-1] = oldest).
   inline double CalcATR(const Bar &bars[], const int period, const int shift)
     {
      const int size = ArraySize(bars);
      if(period <= 0 || shift < 0 || size <= shift + period)
         return(0.0);

      const int max_win   = shift + MathMax(period * 5 + 10, 100);
      const int eff_size  = (size > max_win ? max_win : size);
      const int oldest_tr = eff_size - 2;
      const int seed_end  = oldest_tr - period + 1;
      if(seed_end < shift)
         return(0.0);

      double tr_sum = 0.0;
      for(int i = oldest_tr; i >= seed_end; --i)
        {
         if(!IsFinite(bars[i].high) || !IsFinite(bars[i].low) || !IsFinite(bars[i + 1].close))
            return(0.0);
         const double hl = bars[i].high - bars[i].low;
         const double hc = MathAbs(bars[i].high - bars[i + 1].close);
         const double lc = MathAbs(bars[i].low  - bars[i + 1].close);
         tr_sum += MathMax(hl, MathMax(hc, lc));
        }

      double atr = tr_sum / (double)period;
      for(int i = seed_end - 1; i >= shift; --i)
        {
         if(!IsFinite(bars[i].high) || !IsFinite(bars[i].low) || !IsFinite(bars[i + 1].close))
            return(0.0);
         const double hl = bars[i].high - bars[i].low;
         const double hc = MathAbs(bars[i].high - bars[i + 1].close);
         const double lc = MathAbs(bars[i].low  - bars[i + 1].close);
         const double tr = MathMax(hl, MathMax(hc, lc));
         atr = ((atr * (double)(period - 1)) + tr) / (double)period;
        }

      return(IsFinite(atr) ? atr : 0.0);
     }
  }

#endif // TSB_MATH_MQH
