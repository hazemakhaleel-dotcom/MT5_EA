//+------------------------------------------------------------------+
//| S6B.Edge.RangeFade.mqh                                           |
//| Module C: Sideways D1 Keltner fade -> SMA5 exit (C_D1_KELT_S5)   |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_RANGEFADE_MQH
#define STRATEGY_S6B_EDGE_RANGEFADE_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"

class CS6BEdgeRangeFade : public IS6BEdge
  {
public:
   CS6BEdgeRangeFade() {}

   string         Name()        { return("C_D1_KELT_S5"); }
   int            RequiredBars(){ return(70); }
   void           Reset()       {}
   S6BWeatherMode WeatherMode() { return(S6B_WM_CHOP_ONLY); }

   bool EvaluateSetup(const string symbol,
                      const Timeframe tf,
                      const MarketSnapshot &mkt,
                      const Bar &bars[],
                      const S6BProfile &profile,
                      const S6BWeatherInfo &weather,
                      S6BSetup &out_setup)
     {
      out_setup.Reset();
      const double e20 = TSB::CalcEMA(bars, 20, 1);
      const double atr = TSB::CalcATR(bars, 14, 1);
      if(!TSB::IsFinite(e20) || e20 <= 0.0 || !TSB::IsFinite(atr) || atr <= 0.0)
         return(false);

      const double c  = bars[1].close;
      const double km = (profile.keltner_mult > 0.0 ? profile.keltner_mult : 1.5);
      const bool xl = (c <= e20 - km * atr);
      const bool xs = (c >= e20 + km * atr);
      if(xl == xs)
         return(false);

      out_setup.valid          = true;
      out_setup.side           = (xl ? ES_Long : ES_Short);
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = atr * (profile.sl_atr_mult > 0.0 ? profile.sl_atr_mult : 2.0);
      out_setup.tp_dist        = (profile.tp_atr_mult > 0.0 ? atr * profile.tp_atr_mult : 0.0);
      out_setup.strength_0_100 = (profile.min_strength > 0 ? profile.min_strength : 70);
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
      const double s5 = S6B_CalcSMA(bars, 5, 1);
      if(!TSB::IsFinite(s5) || s5 <= 0.0 || ArraySize(bars) < 2)
         return(false);
      const double c = bars[1].close;
      if((pos.is_long && c >= s5) || (!pos.is_long && c <= s5))
        {
         out_adv.exit_now     = true;
         out_adv.reason       = XR_Signal;
         out_adv.strategy_tag = "C_SMA5_REVERT";
         return(true);
        }
      return(false);
     }
  };

#endif // STRATEGY_S6B_EDGE_RANGEFADE_MQH
