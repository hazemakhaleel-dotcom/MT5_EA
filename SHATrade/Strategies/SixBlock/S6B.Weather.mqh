//+------------------------------------------------------------------+
//| S6B.Weather.mqh                                                  |
//| Default Block 2 Traffic Light + Always-On Hurricane Guard        |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_WEATHER_MQH
#define STRATEGY_S6B_WEATHER_MQH

#include "S6B.Types.mqh"
#include "S6B.Indicators.mqh"
#include "../../Core/MarketPlatform/MarketDataPlatform.mqh"

class CS6BWeatherDefault : public IS6BWeather
  {
public:
   CS6BWeatherDefault() {}

   string Name() { return("STD_WEATHER"); }
   int    RequiredBars() { return(210); }
   void   Reset() {}

   bool EvaluateBars(const Bar &anchor_bars[],
                     const Bar &edge_bars[],
                     const S6BProfile &profile,
                     S6BWeatherInfo &out_weather)
     {
      out_weather.Reset();
      const int na = ArraySize(anchor_bars);
      const int ne = ArraySize(edge_bars);
      if(na < 20 || ne < 16)
         return(false);

      const double a_c     = anchor_bars[1].close;
      const double a_rng   = anchor_bars[1].high - anchor_bars[1].low;
      const double a_sma   = S6B_CalcSMA(anchor_bars, profile.anchor_sma_period, 1);
      const double a_chop  = S6B_CalcChop14(anchor_bars, 14, 1);
      const double a_atr   = TSB::CalcATR(anchor_bars, 14, 1);
      const double a_atr50 = S6B_CalcATRMean(anchor_bars, 14, 50, 1);
      const double e_atr   = TSB::CalcATR(edge_bars, 14, 1);
      const double e_rng   = edge_bars[1].high - edge_bars[1].low;

      out_weather.anchor_close = a_c;
      out_weather.anchor_sma   = a_sma;
      out_weather.anchor_chop  = a_chop;
      out_weather.anchor_atr   = a_atr;

      if(TSB::IsFinite(a_c) && TSB::IsFinite(a_sma) && a_sma > 0.0)
         out_weather.dir_bias = (a_c > a_sma ? 1 : (a_c < a_sma ? -1 : 0));

      const bool valid_storm = (TSB::IsFinite(a_atr) && a_atr > 0.0 &&
                                TSB::IsFinite(a_atr50) && a_atr50 > 0.0 &&
                                TSB::IsFinite(e_atr) && e_atr > 0.0);
      const bool shock = (!valid_storm) ||
                         (a_atr > profile.storm_atr_mult * a_atr50) ||
                         (a_rng > profile.storm_bar_mult * a_atr) ||
                         (e_rng > profile.storm_bar_mult * e_atr);
      out_weather.hurricane = shock;

      if(shock)
        {
         out_weather.state = S6B_W_HURRICANE;
         return(true);
        }
      if(a_chop < 0.0)
        {
         out_weather.state = S6B_W_INVALID;
         return(true);
        }
      if(a_chop > profile.chop_side_min)
        {
         out_weather.state = S6B_W_CALM_BOX;
         return(true);
        }
      if(a_chop < profile.chop_trend_max)
        {
         if(out_weather.dir_bias == 1)      out_weather.state = S6B_W_TREND_UP;
         else if(out_weather.dir_bias == -1) out_weather.state = S6B_W_TREND_DOWN;
         else                                out_weather.state = S6B_W_NEUTRAL_BUF;
         return(true);
        }
      out_weather.state = S6B_W_NEUTRAL_BUF;
      return(true);
     }

   bool Classify(const string symbol,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 const S6BProfile &profile,
                 S6BWeatherInfo &out_weather)
     {
      if(profile.use_anchor_fetch && profile.anchor_tf != tf)
        {
         Bar anchor_bars[];
         const int min_need = MathMax(profile.anchor_sma_period + 1, 66);
         const int req_bars = MathMax(profile.anchor_sma_period + 10, 160);
         if(!Market_GetBars(symbol, profile.anchor_tf, req_bars, anchor_bars) ||
            ArraySize(anchor_bars) < min_need)
           {
            out_weather.Reset();
            return(false);
           }
         return(EvaluateBars(anchor_bars, bars, profile, out_weather));
        }
      return(EvaluateBars(bars, bars, profile, out_weather));
     }
  };

#endif // STRATEGY_S6B_WEATHER_MQH
