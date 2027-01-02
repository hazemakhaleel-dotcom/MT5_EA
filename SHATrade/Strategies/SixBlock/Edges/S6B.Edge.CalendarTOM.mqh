//+------------------------------------------------------------------+
//| S6B.Edge.CalendarTOM.mqh                                         |
//| Module D: Treasury Turn-of-Month calendar flow (D_TOM_LS)        |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_CALENDARTOM_MQH
#define STRATEGY_S6B_EDGE_CALENDARTOM_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"

class CS6BEdgeCalendarTOM : public IS6BEdge
  {
public:
   CS6BEdgeCalendarTOM() {}

   string         Name()        { return("D_TOM_LS"); }
   int            RequiredBars(){ return(35); }
   void           Reset()       {}
   S6BWeatherMode WeatherMode() { return(S6B_WM_BYPASS_CALENDAR); }

   bool EvaluateSetup(const string symbol,
                      const Timeframe tf,
                      const MarketSnapshot &mkt,
                      const Bar &bars[],
                      const S6BProfile &profile,
                      const S6BWeatherInfo &weather,
                      S6BSetup &out_setup)
     {
      out_setup.Reset();
      if(ArraySize(bars) < 2)
         return(false);
      const double atr = TSB::CalcATR(bars, 14, 1);
      if(!TSB::IsFinite(atr) || atr <= 0.0)
         return(false);

      int y = 0, m = 0, d = 0, dow = 0, hm = 0;
      S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y, m, d, dow, hm);
      int wd_in = 0, rem_wd = 0;
      S6B_CalcMonthWorkday(y, m, d, wd_in, rem_wd);

      EntrySide side = ES_None;
      if(rem_wd == profile.tom_long_rem_wd)     side = ES_Long;
      else if(wd_in == profile.tom_short_in_wd) side = ES_Short;
      if(side == ES_None)
         return(false);

      out_setup.valid          = true;
      out_setup.side           = side;
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = atr * (profile.sl_atr_mult > 0.0 ? profile.sl_atr_mult : 2.0);
      out_setup.tp_dist        = (profile.tp_atr_mult > 0.0 ? atr * profile.tp_atr_mult : 0.0);
      out_setup.strength_0_100 = 90; // Highest priority tie-break for CCompositeStrategy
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
      const int n = ArraySize(bars);
      if(n < 2)
         return(false);
      int bars_held = 0;
      if(pos.open_time > 0)
        {
         for(int i = 1; i < n; ++i)
           {
            if(bars[i].time >= pos.open_time)
               bars_held++;
            else
               break;
           }
        }
      int y = 0, m = 0, d = 0, dow = 0, hm = 0;
      S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y, m, d, dow, hm);
      int wd_in = 0, rem_wd = 0;
      S6B_CalcMonthWorkday(y, m, d, wd_in, rem_wd);

      if((pos.is_long && rem_wd == 0) ||
         (!pos.is_long && (wd_in == profile.tom_short_out_wd ||
                           (bars_held >= 1 && wd_in > profile.tom_short_out_wd && wd_in <= profile.tom_short_out_wd + 3))))
        {
         out_adv.exit_now     = true;
         out_adv.reason       = XR_Signal;
         out_adv.strategy_tag = "D_TOM_EXIT";
         return(true);
        }
      if(bars_held >= 7)
        {
         out_adv.exit_now     = true;
         out_adv.reason       = XR_Time;
         out_adv.strategy_tag = "D_TOM_MAXHOLD";
         return(true);
        }
      return(false);
     }
  };

#endif // STRATEGY_S6B_EDGE_CALENDARTOM_MQH
