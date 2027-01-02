//+------------------------------------------------------------------+
//| S6B.Edge.KeltnerSnapback.mqh                                     |
//| Module B: D1 Keltner stretch -> H1 turn snapback (B_DKELT15_B)   |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_KELTNERSNAPBACK_MQH
#define STRATEGY_S6B_EDGE_KELTNERSNAPBACK_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"
#include "../../../Core/MarketPlatform/MarketDataPlatform.mqh"

class CS6BEdgeKeltnerSnapback : public IS6BEdge
  {
public:
   CS6BEdgeKeltnerSnapback() {}

   string         Name()        { return("B_DKELT15_B"); }
   int            RequiredBars(){ return(40); }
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
      if(ArraySize(bars) < 3)
         return(false);

      int y = 0, m = 0, d = 0, dow = 0, hm = 0;
      S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y, m, d, dow, hm);
      if(profile.session_start_hm < profile.session_end_hm &&
         (hm < profile.session_start_hm || hm >= profile.session_end_hm))
         return(false);

      double d1_c = 0.0, d1_s20 = 0.0, d1_atr = 0.0;
      if(profile.use_anchor_fetch && tf != TF_D1)
        {
         Bar d1_bars[];
         if(!Market_GetBars(symbol, TF_D1, 40, d1_bars) || ArraySize(d1_bars) < 25)
            return(false);
         d1_c   = d1_bars[1].close;
         d1_s20 = S6B_CalcSMA(d1_bars, 20, 1);
         d1_atr = TSB::CalcATR(d1_bars, 14, 1);
        }
      else
        {
         d1_c   = bars[1].close;
         d1_s20 = S6B_CalcSMA(bars, 20, 1);
         d1_atr = TSB::CalcATR(bars, 14, 1);
        }
      if(!TSB::IsFinite(d1_s20) || !TSB::IsFinite(d1_atr) || d1_atr <= 0.0)
         return(false);

      const double c   = bars[1].close;
      const double ph  = bars[2].high;
      const double pl  = bars[2].low;
      const double clv = S6B_CalcCLV(bars[1]);
      const double km  = (profile.keltner_mult > 0.0 ? profile.keltner_mult : 1.5);
      const double ct  = profile.clv_threshold;

      const bool kl = (d1_c < d1_s20 - km * d1_atr && c > ph && clv > ct);
      const bool ks = (d1_c > d1_s20 + km * d1_atr && c < pl && clv < -ct);
      if(kl == ks)
         return(false);

      out_setup.valid          = true;
      out_setup.side           = (kl ? ES_Long : ES_Short);
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = d1_atr * (profile.sl_atr_mult > 0.0 ? profile.sl_atr_mult : 1.25);
      out_setup.tp_dist        = (profile.tp_atr_mult > 0.0 ? d1_atr * profile.tp_atr_mult : d1_atr * 2.5);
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

#endif // STRATEGY_S6B_EDGE_KELTNERSNAPBACK_MQH
