//+------------------------------------------------------------------+
//| S6B.Trigger.mqh                                                  |
//| Default Block 4 closed-bar trigger, weather gate & order builder |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_TRIGGER_MQH
#define STRATEGY_S6B_TRIGGER_MQH

#include "S6B.Types.mqh"
#include "S6B.Indicators.mqh"

class CS6BTriggerDefault : public IS6BTrigger
  {
private:
   datetime m_last_bar_time;
   int      m_last_day_key;

public:
   CS6BTriggerDefault() : m_last_bar_time(0), m_last_day_key(0) {}

   string Name() { return("STD_TRIGGER"); }

   void Reset()
     {
      m_last_bar_time = 0;
      m_last_day_key  = 0;
     }

   bool BuildEntry(const string symbol,
                   const Timeframe tf,
                   const MarketSnapshot &mkt,
                   const Bar &bars[],
                   const S6BProfile &profile,
                   const S6BWeatherInfo &weather,
                   const S6BSetup &setup,
                   EntrySignal &out_sig)
     {
      out_sig.Reset();
      if(!setup.valid || (setup.side != ES_Long && setup.side != ES_Short))
         return(false);
      if(ArraySize(bars) < 2)
         return(false);

      const datetime bar_time = bars[1].time;
      if(bar_time > 0 && bar_time == m_last_bar_time)
         return(false);

      if(profile.respect_hurricane && setup.weather_mode != S6B_WM_NONE && weather.hurricane)
         return(false);

      if(profile.respect_weather)
        {
         if(setup.weather_mode == S6B_WM_TREND_DIR_ONLY)
           {
            if(setup.side == ES_Long && weather.state != S6B_W_TREND_UP)
               return(false);
            if(setup.side == ES_Short && weather.state != S6B_W_TREND_DOWN)
               return(false);
           }
         else if(setup.weather_mode == S6B_WM_CHOP_ONLY)
           {
            if(weather.state != S6B_W_CALM_BOX)
               return(false);
           }
        }

      if(profile.allowed_dirs == S6B_DIR_LONG_ONLY && setup.side != ES_Long)
         return(false);
      if(profile.allowed_dirs == S6B_DIR_SHORT_ONLY && setup.side != ES_Short)
         return(false);

      int y = 0, m = 0, d = 0, dow = 0, hm = 0;
      S6B_ToLocalParts(bar_time, profile.tz_offset_min, y, m, d, dow, hm);
      const int day_key = y * 10000 + m * 100 + d;
      if(profile.one_shot_per_day && day_key == m_last_day_key)
         return(false);

      if(!mkt.data_valid || !TSB::IsFinite(mkt.bid) || !TSB::IsFinite(mkt.ask) ||
         mkt.bid <= 0.0 || mkt.ask <= 0.0 || mkt.ask < mkt.bid)
         return(false);
      if(!TSB::IsFinite(setup.sl_dist) || setup.sl_dist <= 0.0)
         return(false);

      const double tick_size = (TSB::IsFinite(mkt.meta.tick_size) && mkt.meta.tick_size > 0.0
                                ? mkt.meta.tick_size
                                : mkt.meta.point);
      const int    digits    = mkt.meta.digits;
      const double ref_px    = (setup.side == ES_Long ? mkt.ask : mkt.bid);
      const bool   use_lim   = (profile.use_pullback_limit && profile.limit_offset_atr > 0.0);
      const double pb_off    = (use_lim ? setup.sl_dist * profile.limit_offset_atr : 0.0);
      const double raw_entry = (setup.side == ES_Long ? (ref_px - pb_off) : (ref_px + pb_off));
      const double entry_px  = TSB::NormalizePrice(raw_entry, tick_size, digits);
      const double sl_px     = TSB::NormalizePrice(setup.side == ES_Long
                                                   ? (entry_px - setup.sl_dist)
                                                   : (entry_px + setup.sl_dist),
                                                   tick_size, digits);
      const double tp_px     = (setup.tp_dist > 0.0
                                ? TSB::NormalizePrice(setup.side == ES_Long
                                                      ? (entry_px + setup.tp_dist)
                                                      : (entry_px - setup.tp_dist),
                                                      tick_size, digits)
                                : 0.0);
      const bool geom_ok = (setup.side == ES_Long
                            ? (sl_px < entry_px && (setup.tp_dist <= 0.0 || tp_px > entry_px))
                            : (sl_px > entry_px && (setup.tp_dist <= 0.0 || tp_px < entry_px)));
      if(entry_px <= 0.0 || sl_px <= 0.0 || !geom_ok)
         return(false);

      out_sig.symbol         = symbol;
      out_sig.strategy_tag   = (setup.edge_tag != "" ? setup.edge_tag : "S6B");
      out_sig.side           = setup.side;
      out_sig.order_kind     = (use_lim ? OK_Limit : OK_Market);
      out_sig.entry_price    = entry_px;
      out_sig.sl_price       = sl_px;
      out_sig.tp_price       = tp_px;
      out_sig.ttl_sec        = (use_lim ? profile.limit_ttl_sec : 0);
      out_sig.strength_0_100 = (int)TSB::Clamp((double)setup.strength_0_100, 0.0, 100.0);

      m_last_bar_time = bar_time;
      m_last_day_key  = day_key;
      return(true);
     }
  };

#endif // STRATEGY_S6B_TRIGGER_MQH
