//+------------------------------------------------------------------+
//| S6B.Edge.Template.mqh                                            |
//| Extensible Block 3 Edge skeleton for future SHATrade strategies  |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_TEMPLATE_MQH
#define STRATEGY_S6B_EDGE_TEMPLATE_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"

class CS6BEdgeTemplate : public IS6BEdge
  {
public:
   CS6BEdgeTemplate() {}

   string         Name()        { return("TEMPLATE_EDGE"); }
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
      // Copy this file and replace this section with your verified Block 3 rule.
      return(false);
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

#endif // STRATEGY_S6B_EDGE_TEMPLATE_MQH
