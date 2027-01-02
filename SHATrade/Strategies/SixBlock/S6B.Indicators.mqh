//+------------------------------------------------------------------+
//| S6B.Indicators.mqh                                               |
//| Pure Bucket 1 causal indicators & UTC calendar helpers (series)  |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_INDICATORS_MQH
#define STRATEGY_S6B_INDICATORS_MQH

#include "../../Core/Shared/TSB.types.mqh"
#include "../../Core/Shared/TSB.math.mqh"

inline double S6B_CalcSMA(const Bar &bars[], const int period, const int shift = 1)
  {
   const int n = ArraySize(bars);
   if(period <= 0 || shift < 0 || n < shift + period)
      return(0.0);
   double sum = 0.0;
   for(int i = shift; i < shift + period; ++i)
      sum += bars[i].close;
   return(sum / (double)period);
  }

inline double S6B_CalcATRMean(const Bar &bars[], const int atr_period, const int ma_period, const int shift = 1)
  {
   const int n = ArraySize(bars);
   if(atr_period <= 0 || ma_period <= 0 || shift < 0 || n <= shift + atr_period + ma_period)
      return(0.0);
   // Single-pass Wilder ATR series from oldest bar forward so SMA(atr, ma_period) is O(N).
   const int max_win = shift + ma_period + MathMax(atr_period * 5 + 10, 100);
   const int eff_n   = (n > max_win ? max_win : n);
   const int oldest_tr = eff_n - 2;
   const int seed_end  = oldest_tr - atr_period + 1;
   if(seed_end < shift + ma_period - 1)
      return(0.0);

   double tr_sum = 0.0;
   for(int i = oldest_tr; i >= seed_end; --i)
     {
      const double hl = bars[i].high - bars[i].low;
      const double hc = MathAbs(bars[i].high - bars[i + 1].close);
      const double lc = MathAbs(bars[i].low - bars[i + 1].close);
      tr_sum += MathMax(hl, MathMax(hc, lc));
     }
   double atr = tr_sum / (double)atr_period;
   double ma_sum = 0.0;
   int    ma_cnt = 0;
   const int ma_hi = shift + ma_period - 1;
   if(seed_end <= ma_hi && seed_end >= shift)
     {
      ma_sum += atr;
      ma_cnt++;
     }
   for(int i = seed_end - 1; i >= shift; --i)
     {
      const double hl = bars[i].high - bars[i].low;
      const double hc = MathAbs(bars[i].high - bars[i + 1].close);
      const double lc = MathAbs(bars[i].low - bars[i + 1].close);
      const double tr = MathMax(hl, MathMax(hc, lc));
      atr = ((atr * (double)(atr_period - 1)) + tr) / (double)atr_period;
      if(i <= ma_hi && i >= shift)
        {
         ma_sum += atr;
         ma_cnt++;
        }
     }
   return(ma_cnt == ma_period ? (ma_sum / (double)ma_period) : 0.0);
  }

inline double S6B_CalcChop14(const Bar &bars[], const int period = 14, const int shift = 1)
  {
   const int n = ArraySize(bars);
   if(period <= 1 || shift < 0 || n <= shift + period)
      return(-1.0);
   double tr_sum = 0.0;
   double hh = bars[shift].high;
   double ll = bars[shift].low;
   for(int i = shift; i < shift + period; ++i)
     {
      const double hl = bars[i].high - bars[i].low;
      const double hc = MathAbs(bars[i].high - bars[i + 1].close);
      const double lc = MathAbs(bars[i].low - bars[i + 1].close);
      tr_sum += MathMax(hl, MathMax(hc, lc));
      if(bars[i].high > hh) hh = bars[i].high;
      if(bars[i].low < ll)  ll = bars[i].low;
     }
   const double rng = hh - ll;
   if(rng <= 0.0 || tr_sum <= 0.0)
      return(-1.0);
   const double val = 100.0 * MathLog10(tr_sum / rng) / MathLog10((double)period);
   if(!TSB::IsFinite(val))
      return(-1.0);
   return(TSB::Clamp(val, 0.0, 100.0));
  }

// Prior-bar Donchian channel excluding bar[shift] itself.
inline bool S6B_CalcDonchian(const Bar &bars[], const int lookback, const int shift, double &out_hi, double &out_lo)
  {
   out_hi = 0.0;
   out_lo = 0.0;
   const int n = ArraySize(bars);
   if(lookback <= 0 || shift < 0 || n < shift + 1 + lookback)
      return(false);
   double hi = bars[shift + 1].high;
   double lo = bars[shift + 1].low;
   for(int i = shift + 2; i <= shift + lookback; ++i)
     {
      if(bars[i].high > hi) hi = bars[i].high;
      if(bars[i].low < lo)  lo = bars[i].low;
     }
   out_hi = hi;
   out_lo = lo;
   return(true);
  }

inline double S6B_CalcCLV(const Bar &b)
  {
   const double rng = b.high - b.low;
   if(rng <= 1e-12)
      return(0.0);
   return(((b.close - b.low) - (b.high - b.close)) / rng);
  }

inline double S6B_CalcRelVol(const Bar &bars[], const int lookback = 20, const int shift = 1)
  {
   const int n = ArraySize(bars);
   if(lookback <= 0 || shift < 0 || n < shift + 1 + lookback)
      return(0.0);
   double sum = 0.0;
   for(int i = shift + 1; i <= shift + lookback; ++i)
      sum += (double)bars[i].volume;
   const double avg = sum / (double)lookback;
   if(avg <= 0.0)
      return(0.0);
   const double cur = (double)bars[shift].volume;
   return(cur / avg);
  }

// Pure UTC/offset timestamp decomposition (zero MT5 TimeToStruct dependency).
inline void S6B_ToLocalParts(const datetime ts,
                             const int offset_min,
                             int &out_year,
                             int &out_month,
                             int &out_day,
                             int &out_dow,
                             int &out_hhmm)
  {
   const long adj = (long)ts + (long)offset_min * 60;
   const long s   = (adj > 0 ? adj : 0);
   const long z   = (s / 86400) + 719468;
   const long era = (z >= 0 ? z : z - 146096) / 146097;
   const long doe = z - era * 146097;
   const long yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
   long       yr  = yoe + era * 400;
   const long doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
   const long mp  = (5 * doy + 2) / 153;
   const int  day = (int)(doy - (153 * mp + 2) / 5 + 1);
   const int  mon = (int)(mp + (mp < 10 ? 3 : -9));
   if(mon <= 2)
      yr++;
   const long sod = s % 86400;
   out_year  = (int)yr;
   out_month = mon;
   out_day   = day;
   out_dow   = (int)((((s / 86400) + 4) % 7 + 7) % 7); // 0=Sun..6=Sat
   out_hhmm  = (int)((sod / 3600) * 100 + ((sod % 3600) / 60));
  }

// Checks HHMM membership inside [start_hm, end_hm), supporting overnight wrap-around.
inline bool S6B_InSessionHM(const int hm, const int start_hm, const int end_hm)
  {
   if(start_hm == end_hm)
      return(true);
   if(start_hm < end_hm)
      return(hm >= start_hm && hm < end_hm);
   return(hm >= start_hm || hm < end_hm);
  }

// Counts closed bars [1..n-1] containing or following pos_open_time (live-fill safe).
inline int S6B_CountClosedBarsHeld(const Bar &bars[], const datetime pos_open_time)
  {
   const int n = ArraySize(bars);
   if(n <= 1 || pos_open_time <= 0)
      return(0);
   int held = 0;
   for(int i = 1; i < n; ++i)
     {
      if(bars[i].time >= pos_open_time || bars[i - 1].time > pos_open_time)
         held++;
      else
         break;
     }
   return(held);
  }

inline bool S6B_IsLeapYear(const int y)
  {
   return(((y % 4 == 0) && (y % 100 != 0)) || (y % 400 == 0));
  }

inline int S6B_DaysInMonth(const int y, const int m)
  {
   switch(m)
     {
      case 1: case 3: case 5: case 7: case 8: case 10: case 12: return(31);
      case 4: case 6: case 9: case 11: return(30);
      case 2: return(S6B_IsLeapYear(y) ? 29 : 28);
      default: return(30);
     }
  }

// Zeller/Sakamoto weekday: 0=Sun..6=Sat
inline int S6B_WeekdayYMD(int y, const int m, const int d)
  {
   const int t[12] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};
   if(m < 3) y -= 1;
   return((y + y / 4 - y / 100 + y / 400 + t[m - 1] + d) % 7);
  }

// Computes 1-based weekday index in month (wd_in) and remaining weekdays (0=last weekday).
inline void S6B_CalcMonthWorkday(const int y, const int m, const int day, int &out_wd_in, int &out_rem_wd)
  {
   const int last_dom = S6B_DaysInMonth(y, m);
   out_wd_in  = 0;
   out_rem_wd = 0;
   for(int dom = 1; dom <= last_dom; ++dom)
     {
      const int dow = S6B_WeekdayYMD(y, m, dom);
      if(dow >= 1 && dow <= 5)
        {
         if(dom <= day) out_wd_in++;
         else           out_rem_wd++;
        }
     }
  }

inline bool S6B_CleanTrendlinePair(const double &c_arr[],
                                   const double &atr_arr[],
                                   const int p1,
                                   const double y1,
                                   const double slope,
                                   const int cur_t,
                                   const double viol_atr,
                                   const bool is_sup)
  {
   for(int k = p1 + 1; k < cur_t; ++k)
     {
      const double ak = atr_arr[k];
      if(!TSB::IsFinite(ak) || ak <= 0.0)
         continue;
      const double val = y1 + slope * (double)(k - p1);
      if(is_sup && c_arr[k] < val - viol_atr * ak)
         return(false);
      if(!is_sup && c_arr[k] > val + viol_atr * ak)
         return(false);
     }
   return(true);
  }

// Causal pivot trendlines projected onto the next bar (aligned with sr_tl_lib / indicators.py).
inline bool S6B_CalcCausalTrendlines(const Bar &bars[],
                                     const int start_shift,
                                     const int max_bars,
                                     const int left_p,
                                     const int right_p,
                                     const int min_sep,
                                     const int max_age,
                                     const double viol_atr,
                                     const double break_buf,
                                     double &out_sup_next,
                                     double &out_res_next)
  {
   out_sup_next = 0.0;
   out_res_next = 0.0;
   const int avail = ArraySize(bars) - start_shift;
   if(avail < left_p + right_p + 20)
      return(false);
   const int n = (avail > max_bars ? max_bars : avail);

   double h_arr[];
   double l_arr[];
   double c_arr[];
   double atr_arr[];
   ArrayResize(h_arr, n);
   ArrayResize(l_arr, n);
   ArrayResize(c_arr, n);
   ArrayResize(atr_arr, n);
   // Copy oldest -> newest into chronological arrays
   for(int t = 0; t < n; ++t)
     {
      const int idx = start_shift + (n - 1 - t);
      h_arr[t] = bars[idx].high;
      l_arr[t] = bars[idx].low;
      c_arr[t] = bars[idx].close;
      atr_arr[t] = 0.0;
     }
   if(n > 15)
     {
      double tr_sum = 0.0;
      for(int t = 1; t <= 14; ++t)
        {
         const double hl = h_arr[t] - l_arr[t];
         const double hc = MathAbs(h_arr[t] - c_arr[t - 1]);
         const double lc = MathAbs(l_arr[t] - c_arr[t - 1]);
         tr_sum += MathMax(hl, MathMax(hc, lc));
        }
      double atr = tr_sum / 14.0;
      atr_arr[14] = atr;
      for(int t = 15; t < n; ++t)
        {
         const double hl = h_arr[t] - l_arr[t];
         const double hc = MathAbs(h_arr[t] - c_arr[t - 1]);
         const double lc = MathAbs(l_arr[t] - c_arr[t - 1]);
         atr = ((atr * 13.0) + MathMax(hl, MathMax(hc, lc))) / 14.0;
         atr_arr[t] = atr;
        }
     }

   int    sw_lo_i[8];
   double sw_lo_y[8];
   int    sw_lo_n = 0;
   int    sw_hi_i[8];
   double sw_hi_y[8];
   int    sw_hi_n = 0;
   int    sup_p1[12];
   double sup_y1[12];
   double sup_sl[12];
   bool   sup_brk[12];
   int    sup_n = 0;
   int    res_p1[12];
   double res_y1[12];
   double res_sl[12];
   bool   res_brk[12];
   int    res_n = 0;

   for(int t = 0; t < n; ++t)
     {
      const int p = t - right_p;
      if(p >= left_p)
        {
         bool is_hi = true, is_lo = true;
         for(int k = p - left_p; k <= p + right_p; ++k)
           {
            if(k == p) continue;
            if(h_arr[k] >= h_arr[p]) is_hi = false;
            if(l_arr[k] <= l_arr[p]) is_lo = false;
           }
         if(is_lo)
           {
            for(int j = sw_lo_n - 1; j >= 0; --j)
              {
               if(p - sw_lo_i[j] < min_sep) continue;
               const double slp = (l_arr[p] - sw_lo_y[j]) / (double)(p - sw_lo_i[j]);
               if(slp > 0.0 && S6B_CleanTrendlinePair(c_arr, atr_arr, sw_lo_i[j], sw_lo_y[j], slp, t, viol_atr, true))
                 {
                  if(sup_n >= 12)
                    {
                     for(int m = 1; m < 12; ++m)
                       { sup_p1[m - 1] = sup_p1[m]; sup_y1[m - 1] = sup_y1[m]; sup_sl[m - 1] = sup_sl[m]; sup_brk[m - 1] = sup_brk[m]; }
                     sup_n = 11;
                    }
                  sup_p1[sup_n] = sw_lo_i[j]; sup_y1[sup_n] = sw_lo_y[j]; sup_sl[sup_n] = slp; sup_brk[sup_n] = false;
                  sup_n++;
                  break;
                 }
              }
            if(sw_lo_n >= 8)
              {
               for(int m = 1; m < 8; ++m) { sw_lo_i[m - 1] = sw_lo_i[m]; sw_lo_y[m - 1] = sw_lo_y[m]; }
               sw_lo_n = 7;
              }
            sw_lo_i[sw_lo_n] = p; sw_lo_y[sw_lo_n] = l_arr[p]; sw_lo_n++;
           }
         if(is_hi)
           {
            for(int j = sw_hi_n - 1; j >= 0; --j)
              {
               if(p - sw_hi_i[j] < min_sep) continue;
               const double slp = (h_arr[p] - sw_hi_y[j]) / (double)(p - sw_hi_i[j]);
               if(slp < 0.0 && S6B_CleanTrendlinePair(c_arr, atr_arr, sw_hi_i[j], sw_hi_y[j], slp, t, viol_atr, false))
                 {
                  if(res_n >= 12)
                    {
                     for(int m = 1; m < 12; ++m)
                       { res_p1[m - 1] = res_p1[m]; res_y1[m - 1] = res_y1[m]; res_sl[m - 1] = res_sl[m]; res_brk[m - 1] = res_brk[m]; }
                     res_n = 11;
                    }
                  res_p1[res_n] = sw_hi_i[j]; res_y1[res_n] = sw_hi_y[j]; res_sl[res_n] = slp; res_brk[res_n] = false;
                  res_n++;
                  break;
                 }
              }
            if(sw_hi_n >= 8)
              {
               for(int m = 1; m < 8; ++m) { sw_hi_i[m - 1] = sw_hi_i[m]; sw_hi_y[m - 1] = sw_hi_y[m]; }
               sw_hi_n = 7;
              }
            sw_hi_i[sw_hi_n] = p; sw_hi_y[sw_hi_n] = h_arr[p]; sw_hi_n++;
           }
        }

      const double at = atr_arr[t];
      const bool has_a = (TSB::IsFinite(at) && at > 0.0);
      double best_sup = 0.0, best_res = 0.0;
      int ks = 0;
      for(int j = 0; j < sup_n; ++j)
        {
         const int age = t - sup_p1[j];
         if(age > max_age || sup_brk[j]) continue;
         const double val = sup_y1[j] + sup_sl[j] * (double)age;
         if(has_a && c_arr[t] < val - break_buf * at) { sup_brk[j] = true; continue; }
         sup_p1[ks] = sup_p1[j]; sup_y1[ks] = sup_y1[j]; sup_sl[ks] = sup_sl[j]; sup_brk[ks] = false; ks++;
         const double vn = sup_y1[j] + sup_sl[j] * (double)(age + 1);
         if(best_sup <= 0.0 || vn > best_sup) best_sup = vn;
        }
      sup_n = ks;
      int kr = 0;
      for(int j = 0; j < res_n; ++j)
        {
         const int age = t - res_p1[j];
         if(age > max_age || res_brk[j]) continue;
         const double val = res_y1[j] + res_sl[j] * (double)age;
         if(has_a && c_arr[t] > val + break_buf * at) { res_brk[j] = true; continue; }
         res_p1[kr] = res_p1[j]; res_y1[kr] = res_y1[j]; res_sl[kr] = res_sl[j]; res_brk[kr] = false; kr++;
         const double vn = res_y1[j] + res_sl[j] * (double)(age + 1);
         if(best_res <= 0.0 || vn < best_res) best_res = vn;
        }
      res_n = kr;
      if(t == n - 1)
        {
         out_sup_next = best_sup;
         out_res_next = best_res;
        }
     }
   return(out_sup_next > 0.0 || out_res_next > 0.0);
  }

#endif // STRATEGY_S6B_INDICATORS_MQH
