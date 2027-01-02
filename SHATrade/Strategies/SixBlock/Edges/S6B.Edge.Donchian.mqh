//+------------------------------------------------------------------+
//| S6B.Edge.Donchian.mqh                                            |
//| Module A: Two-sided Donchian channel breakout (A_CTA_DON55_B)    |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_DONCHIAN_MQH
#define STRATEGY_S6B_EDGE_DONCHIAN_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"

class CS6BEdgeDonchian : public IS6BEdge
  {
public:
   CS6BEdgeDonchian() {}

   string         Name()        { return("A_CTA_DON55_B"); }
   int            RequiredBars(){ return(75); }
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
      const int lb = (profile.donchian_lookback > 0 ? profile.donchian_lookback : 55);
      double dh = 0.0, dl = 0.0;
      if(!S6B_CalcDonchian(bars, lb, 1, dh, dl))
         return(false);
      const double atr = TSB::CalcATR(bars, 14, 1);
      if(!TSB::IsFinite(atr) || atr <= 0.0)
         return(false);

      const double c = bars[1].close;
      EntrySide side = ES_None;
      if(c > dh)      side = ES_Long;
      else if(c < dl) side = ES_Short;
      if(side == ES_None)
         return(false);

      out_setup.valid          = true;
      out_setup.side           = side;
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = atr * (profile.sl_atr_mult > 0.0 ? profile.sl_atr_mult : 2.0);
      out_setup.tp_dist        = (profile.tp_atr_mult > 0.0 ? atr * profile.tp_atr_mult : 0.0);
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

#endif // STRATEGY_S6B_EDGE_DONCHIAN_MQH
