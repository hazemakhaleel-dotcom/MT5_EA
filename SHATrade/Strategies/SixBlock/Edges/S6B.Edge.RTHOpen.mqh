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
   int            RequiredBars(){ return(30); }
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
      if(ArraySize(bars) < 20)
         return(false);

      int y = 0, m = 0, d = 0, dow = 0, hm = 0;
      S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y, m, d, dow, hm);
      // Opening RTH bar starts at 08:30 CT (allow configurable session_start_hm).
      const int open_hm = (profile.session_start_hm > 0 ? profile.session_start_hm : 830);
      if(hm != open_hm)
         return(false);

      const double prev_atr = TSB::CalcATR(bars, 14, 2);
      if(!TSB::IsFinite(prev_atr) || prev_atr <= 0.0)
         return(false);

      const double imp   = bars[1].close - bars[1].open;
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
