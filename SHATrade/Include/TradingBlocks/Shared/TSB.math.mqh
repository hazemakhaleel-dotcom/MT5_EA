//+------------------------------------------------------------------+
//| TSB.math.mqh                                                     |
//| Pure math, rounding, normalization, EMA, and ATR helpers         |
//+------------------------------------------------------------------+
#ifndef TSB_MATH_MQH
#define TSB_MATH_MQH

namespace TSB
  {
   inline double RoundToStep(const double value, const double step)
     {
      if(step <= 0.0)
         return(value);
      return(MathRound(value / step) * step);
     }

   // Floors toward zero for non-negative values so lot sizing never exceeds risk cap.
   inline double FloorToStep(const double value, const double step)
     {
      if(step <= 0.0)
         return(value);
      if(value <= 0.0)
         return(0.0);
      return(MathFloor((value / step) + 1e-9) * step);
     }

   inline double CeilToStep(const double value, const double step)
     {
      if(step <= 0.0)
         return(value);
      if(value <= 0.0)
         return(0.0);
      return(MathCeil((value / step) - 1e-9) * step);
     }

   inline int StepDigits(const double step)
     {
      if(step <= 0.0)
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
      if(price <= 0.0)
         return(0.0);
      double p = price;
      if(tick_size > 0.0)
         p = RoundToStep(p, tick_size);
      const int d = (digits >= 0 ? digits : 0);
      return(NormalizeDouble(p, d));
     }

   inline double PointsToOffset(const double points, const double point, const bool add)
     {
      if(point <= 0.0)
         return(0.0);
      const double delta = points * point;
      return(add ? delta : -delta);
     }

   // Preserved interface name; returns a signed price offset.
   inline double PointsToPrice(const double points, const double point, const bool add)
     {
      return(PointsToOffset(points, point, add));
     }

   inline double PriceToPoints(const double from, const double to, const double point)
     {
      if(point <= 0.0)
         return(0.0);
      return((to - from) / point);
     }

   inline double Clamp(const double value, const double lo, const double hi)
     {
      if(value < lo)
         return(lo);
      if(value > hi)
         return(hi);
      return(value);
     }

   // Series-ordered rates[] (rates[0] = newest, rates[n-1] = oldest).
   inline double CalcEMA(const MqlRates &rates[], const int period, const int shift)
     {
      const int size = ArraySize(rates);
      if(period <= 0 || shift < 0 || size <= shift + period)
         return(0.0);

      const int seed_start = size - period;
      double sum = 0.0;
      for(int i = seed_start; i < size; ++i)
         sum += rates[i].close;

      double ema = sum / (double)period;
      const double alpha = 2.0 / ((double)period + 1.0);
      for(int i = seed_start - 1; i >= shift; --i)
         ema = (rates[i].close * alpha) + (ema * (1.0 - alpha));

      return(ema);
     }

   // Wilder ATR on series-ordered rates[] (rates[0] = newest, rates[n-1] = oldest).
   inline double CalcATR(const MqlRates &rates[], const int period, const int shift)
     {
      const int size = ArraySize(rates);
      if(period <= 0 || shift < 0 || size <= shift + period)
         return(0.0);

      const int oldest_tr = size - 2;
      const int seed_end  = oldest_tr - period + 1;
      if(seed_end < shift)
         return(0.0);

      double tr_sum = 0.0;
      for(int i = oldest_tr; i >= seed_end; --i)
        {
         const double hl = rates[i].high - rates[i].low;
         const double hc = MathAbs(rates[i].high - rates[i + 1].close);
         const double lc = MathAbs(rates[i].low  - rates[i + 1].close);
         tr_sum += MathMax(hl, MathMax(hc, lc));
        }

      double atr = tr_sum / (double)period;
      for(int i = seed_end - 1; i >= shift; --i)
        {
         const double hl = rates[i].high - rates[i].low;
         const double hc = MathAbs(rates[i].high - rates[i + 1].close);
         const double lc = MathAbs(rates[i].low  - rates[i + 1].close);
         const double tr = MathMax(hl, MathMax(hc, lc));
         atr = ((atr * (double)(period - 1)) + tr) / (double)period;
        }

      return(atr);
     }
  }

#endif // TSB_MATH_MQH
