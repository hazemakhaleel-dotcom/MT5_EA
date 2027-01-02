//+------------------------------------------------------------------+
//| S6B.Edge.Trendline.mqh                                           |
//| Module A: Causal H4->H1 pivot trendline breakout (A_TL_H4H1_B)   |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EDGE_TRENDLINE_MQH
#define STRATEGY_S6B_EDGE_TRENDLINE_MQH

#include "../S6B.Types.mqh"
#include "../S6B.Indicators.mqh"
#include "../../../Core/MarketPlatform/MarketDataPlatform.mqh"

class CS6BEdgeTrendline : public IS6BEdge
  {
private:
   string   m_cached_sym;
   bool     m_cached_use_h4;
   datetime m_cached_bar_time;
   double   m_cached_bb;
   bool     m_cached_valid;
   bool     m_cached_ok;
   double   m_cached_sup;
   double   m_cached_res;
   double   m_cached_h4_c;
   double   m_cached_h4_atr;
   double   m_cached_h4_sma;

   void ClearCache()
     {
      m_cached_sym      = "";
      m_cached_use_h4   = false;
      m_cached_bar_time = 0;
      m_cached_bb       = 0.0;
      m_cached_valid    = false;
      m_cached_ok       = false;
      m_cached_sup      = 0.0;
      m_cached_res      = 0.0;
      m_cached_h4_c     = 0.0;
      m_cached_h4_atr   = 0.0;
      m_cached_h4_sma   = 0.0;
     }

public:
   CS6BEdgeTrendline() { ClearCache(); }

   string         Name()        { return("A_TL_H4H1_B"); }
   int            RequiredBars(){ return(180); }
   void           Reset()       { ClearCache(); }
   S6BWeatherMode WeatherMode() { return(S6B_WM_HURRICANE_ONLY); }

   bool EvaluateSetup(const string symbol,
                      const Timeframe tf,
                      const MarketSnapshot &mkt,
                      const Bar &bars[],
                      const S6BProfile &profile,
                      const S6BWeatherInfo &weather,
                      S6BSetup &out_setup)
     {
      out_setup.Reset();
      if(ArraySize(bars) < 25)
         return(false);

      int y = 0, m = 0, d = 0, dow = 0, hm = 0;
      S6B_ToLocalParts(bars[1].time, profile.tz_offset_min, y, m, d, dow, hm);
      if(!S6B_InSessionHM(hm, profile.session_start_hm, profile.session_end_hm))
         return(false);

      const double rv = S6B_CalcRelVol(bars, 20, 1);
      if(profile.min_rel_vol > 0.0 && rv < profile.min_rel_vol)
         return(false);

      double sup_next = 0.0, res_next = 0.0, h4_c = 0.0, h4_atr = 0.0, h4_sma = 0.0;
      const bool use_h4 = (profile.use_anchor_fetch && tf != TF_H4);
      if(use_h4)
        {
         const datetime h4_t1 = Market_BarTime(symbol, TF_H4, 1);
         if(h4_t1 > 0 && m_cached_valid && m_cached_use_h4 &&
            m_cached_sym == symbol && m_cached_bar_time == h4_t1 &&
            MathAbs(profile.break_buf_atr - m_cached_bb) <= 1e-12)
           {
            if(!m_cached_ok)
               return(false);
            sup_next = m_cached_sup;
            res_next = m_cached_res;
            h4_c     = m_cached_h4_c;
            h4_atr   = m_cached_h4_atr;
            h4_sma   = m_cached_h4_sma;
           }
         else
           {
            Bar h4_bars[];
            if(!Market_GetBars(symbol, TF_H4, 220, h4_bars) || ArraySize(h4_bars) < 60)
               return(false);
            const datetime key_t = h4_bars[1].time;
            if(key_t > 0 && m_cached_valid && m_cached_use_h4 &&
               m_cached_sym == symbol && m_cached_bar_time == key_t &&
               MathAbs(profile.break_buf_atr - m_cached_bb) <= 1e-12)
              {
               if(!m_cached_ok)
                  return(false);
               sup_next = m_cached_sup;
               res_next = m_cached_res;
               h4_c     = m_cached_h4_c;
               h4_atr   = m_cached_h4_atr;
               h4_sma   = m_cached_h4_sma;
              }
            else
              {
               const bool ok = S6B_CalcCausalTrendlines(h4_bars, 1, 200, 2, 2, 5, 150, 0.25, profile.break_buf_atr, sup_next, res_next);
               h4_c   = h4_bars[1].close;
               h4_atr = TSB::CalcATR(h4_bars, 14, 1);
               h4_sma = S6B_CalcSMA(h4_bars, 200, 1);
               if(key_t > 0 && (ok || ArraySize(h4_bars) >= 200))
                 {
                  m_cached_sym      = symbol;
                  m_cached_use_h4   = true;
                  m_cached_bar_time = key_t;
                  m_cached_bb       = profile.break_buf_atr;
                  m_cached_valid    = true;
                  m_cached_ok       = ok;
                  m_cached_sup      = sup_next;
                  m_cached_res      = res_next;
                  m_cached_h4_c     = h4_c;
                  m_cached_h4_atr   = h4_atr;
                  m_cached_h4_sma   = h4_sma;
                 }
               if(!ok)
                  return(false);
              }
           }
        }
      else
        {
         const datetime key_t = bars[2].time;
         if(key_t > 0 && m_cached_valid && !m_cached_use_h4 &&
            m_cached_sym == symbol && m_cached_bar_time == key_t &&
            MathAbs(profile.break_buf_atr - m_cached_bb) <= 1e-12)
           {
            if(!m_cached_ok)
               return(false);
            sup_next = m_cached_sup;
            res_next = m_cached_res;
           }
         else
           {
            const bool ok = S6B_CalcCausalTrendlines(bars, 2, 180, 2, 2, 5, 150, 0.25, profile.break_buf_atr, sup_next, res_next);
            if(key_t > 0 && (ok || ArraySize(bars) >= 182))
              {
               m_cached_sym      = symbol;
               m_cached_use_h4   = false;
               m_cached_bar_time = key_t;
               m_cached_bb       = profile.break_buf_atr;
               m_cached_valid    = true;
               m_cached_ok       = ok;
               m_cached_sup      = sup_next;
               m_cached_res      = res_next;
              }
            if(!ok)
               return(false);
           }
         h4_c   = bars[1].close;
         h4_atr = TSB::CalcATR(bars, 14, 1);
         const int sma_p = (ArraySize(bars) - 2 < 200 ? ArraySize(bars) - 2 : 200);
         h4_sma = S6B_CalcSMA(bars, sma_p, 1);
        }

      if(!TSB::IsFinite(h4_atr) || h4_atr <= 0.0 || !TSB::IsFinite(h4_sma) || h4_sma <= 0.0)
         return(false);

      const double c  = bars[1].close;
      const double cp = bars[2].close;
      const double bb = (profile.break_buf_atr > 0.0 ? profile.break_buf_atr : 0.25);
      const bool up = (res_next > 0.0 && cp <= res_next + 0.15 * h4_atr && c > res_next + bb * h4_atr && h4_c > h4_sma);
      const bool dn = (sup_next > 0.0 && cp >= sup_next - 0.15 * h4_atr && c < sup_next - bb * h4_atr && h4_c < h4_sma);
      if(up == dn)
         return(false);

      out_setup.valid          = true;
      out_setup.side           = (up ? ES_Long : ES_Short);
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = h4_atr * (profile.sl_atr_mult > 0.0 ? profile.sl_atr_mult : 1.0);
      out_setup.tp_dist        = (profile.tp_atr_mult > 0.0 ? h4_atr * profile.tp_atr_mult : 0.0);
      out_setup.strength_0_100 = (profile.min_strength > 0 ? profile.min_strength : 80);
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

#endif // STRATEGY_S6B_EDGE_TRENDLINE_MQH
