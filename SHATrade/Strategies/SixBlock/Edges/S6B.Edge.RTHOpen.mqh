//+------------------------------------------------------------------+
//| S6B.Edge.RTHOpen.mqh                                             |
//| Fast Lane F3: CBOT RTH Open Continuation (F3_CBOT_RTH_K10)       |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_RTHOPEN_MQH
#define STRATEGY_S6B_EDGE_RTHOPEN_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"

class CS6BEdgeRTHOpen : public IS6BEdge
  {
public:
   CS6BEdgeRTHOpen() {}

   string         Name()        { return("F3_CBOT_RTH_K10"); }
   int            RequiredBars(){ return(450); }
   void           Reset()       {}
   S6BWeatherMode WeatherMode() { return(S6B_WM_TREND_DIR_ONLY); }

   bool EvaluateSetup(const string symbol,
                      const Timeframe tf,
                      const MarketSnapshot &mkt,
                      const Bar &bars[],
                      const S6BProfile &profile,
                      const S6BWeatherInfo &weather,
                      S6BSetup &out_setup)
     {
      out_setup.Reset();
      const int n = ArraySize(bars);
      if(n < 20)
         return(false);

      // Opening RTH bar starts at 08:30 CT (allow configurable session_start_hm).
      const int open_hm = (profile.session_start_hm > 0 ? profile.session_start_hm : 830);
      double prev_atr = 0.0;
      double imp      = 0.0;

      if(tf == TF_M30)
        {
         if(n < 34)
            return(false);
         const int open_min   = (open_hm / 100) * 60 + (open_hm % 100);
         const int second_min = (open_min + 30) % 1440;
         const int second_hm  = (second_min / 60) * 100 + (second_min % 60);
         int y1 = 0, m1 = 0, d1 = 0, dow1 = 0, hm1 = 0;
         int y2 = 0, m2 = 0, d2 = 0, dow2 = 0, hm2 = 0;
         S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y1, m1, d1, dow1, hm1);
         S6B_ToLocalParts(bars[2].time, profile.tz_offset_min, y2, m2, d2, dow2, hm2);
         if(hm1 != second_hm || hm2 != open_hm || (bars[1].time - bars[2].time) != 1800)
            return(false);
         imp = bars[1].close - bars[2].open;

         Bar synth[];
         ArrayResize(synth, 102);
         int  cnt      = 0;
         long last_key = -1;
         for(int i = 3; i < n; ++i)
           {
            int yi = 0, mi = 0, di = 0, dowi = 0, hmi = 0;
            S6B_ToLocalParts(bars[i].time, profile.tz_offset_min, yi, mi, di, dowi, hmi);
            const int min_i = (hmi / 100) * 60 + (hmi % 100);
            if(min_i < open_min || min_i >= open_min + 295)
               continue;
            int b_idx = (min_i - open_min) / 60;
            if(b_idx > 4)
               b_idx = 4;
            const long b_key = (long)(yi * 10000 + mi * 100 + di) * 10 + (long)b_idx;
            if(cnt == 0 || b_key != last_key)
              {
               if(cnt >= 100)
                  break;
               cnt++;
               synth[cnt].time   = bars[i].time;
               synth[cnt].open   = bars[i].open;
               synth[cnt].high   = bars[i].high;
               synth[cnt].low    = bars[i].low;
               synth[cnt].close  = bars[i].close;
               synth[cnt].volume = bars[i].volume;
               synth[cnt].spread = bars[i].spread;
               last_key          = b_key;
              }
            else
              {
               synth[cnt].time = bars[i].time;
               synth[cnt].open = bars[i].open;
               if(bars[i].high > synth[cnt].high) synth[cnt].high = bars[i].high;
               if(bars[i].low < synth[cnt].low)   synth[cnt].low  = bars[i].low;
               synth[cnt].volume += bars[i].volume;
              }
           }
         if(cnt < 15)
            return(false);
         ArrayResize(synth, cnt + 1);
         synth[0].time = bars[1].time;
         synth[0].open = bars[2].open;
         synth[0].high = MathMax(bars[1].high, bars[2].high);
         synth[0].low  = MathMin(bars[1].low, bars[2].low);
         synth[0].close = bars[1].close;
         prev_atr = TSB::CalcATR(synth, 14, 1);
        }
      else
        {
         int y = 0, m = 0, d = 0, dow = 0, hm = 0;
         S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y, m, d, dow, hm);
         if(hm != open_hm)
            return(false);
         prev_atr = TSB::CalcATR(bars, 14, 2);
         imp      = bars[1].close - bars[1].open;
        }

      if(!TSB::IsFinite(prev_atr) || prev_atr <= 0.0)
         return(false);

      const double k_imp = (profile.rth_impulse_k > 0.0 ? profile.rth_impulse_k : 1.0);
      EntrySide side = ES_None;
      if(imp >= k_imp * prev_atr)       side = ES_Long;
      else if(imp <= -k_imp * prev_atr) side = ES_Short;
      if(side == ES_None)
         return(false);

      out_setup.valid          = true;
      out_setup.side           = side;
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = prev_atr * (profile.sl_atr_mult > 0.0 ? profile.sl_atr_mult : 1.5);
      out_setup.tp_dist        = (profile.tp_atr_mult > 0.0 ? prev_atr * profile.tp_atr_mult : 0.0);
      out_setup.strength_0_100 = (profile.min_strength > 0 ? profile.min_strength : 75);
      out_setup.edge_tag       = Name();
      return(true);
     }

   bool EvaluateEdgeExit(const PositionInfo &pos,
                         const Timeframe tf,
                         const MarketSnapshot &mkt,
                         const Bar &bars[],
                         const S6BProfile &profile,
                         ExitAdvice &out_adv)
     {
      out_adv.Reset();
      return(false);
     }
  };

#endif // STRATEGY_S6B_EDGE_RTHOPEN_MQH
