//+------------------------------------------------------------------+
//| S6B.ExitEngine.mqh                                               |
//| Default Block 5 exit engine (flat clock, edge exit, early cut)   |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_EXITENGINE_MQH
#define STRATEGY_S6B_EXITENGINE_MQH

#include "S6B.Types.mqh"
#include "S6B.Indicators.mqh"

class CS6BExitEngineDefault : public IS6BExitEngine
  {
public:
   CS6BExitEngineDefault() {}

   string Name() { return("STD_EXIT_ENGINE"); }
   int    RequiredBars() { return(25); }
   void   Reset() {}

   bool EvaluateExit(const PositionInfo &pos,
                     const Timeframe tf,
                     const MarketSnapshot &mkt,
                     const Bar &bars[],
                     const S6BProfile &profile,
                     IS6BEdge *edge_blk,
                     ExitAdvice &out_adv)
     {
      out_adv.Reset();
      const int n = ArraySize(bars);

      // 1. Fast Lane hard daily flatten cutoff (zero overnight risk).
      if(profile.lane == S6B_LANE_FAST && profile.fast_flatten_hm > 0 && mkt.time > 0)
        {
         int y = 0, m = 0, d = 0, dow = 0, hm = 0;
         S6B_ToLocalParts(mkt.time, profile.tz_offset_min, y, m, d, dow, hm);
         if(hm >= profile.fast_flatten_hm && hm < 1700)
           {
            out_adv.exit_now     = true;
            out_adv.reason       = XR_SessionEnd;
            out_adv.strategy_tag = "S6B_FAST_FLATTEN";
            return(true);
           }
        }

      // 2. Delegate edge-specific exit rules (e.g., TOM calendar close or SMA5 mean reversion).
      if(edge_blk != NULL)
        {
         ExitAdvice edge_adv;
         if(edge_blk.EvaluateEdgeExit(pos, tf, mkt, bars, profile, edge_adv) && edge_adv.exit_now)
           {
            out_adv = edge_adv;
            return(true);
           }
        }

      const int tf_sec = TSB::TimeframeSeconds(tf);
      int bars_held = 0;
      if(n > 1 && pos.open_time > 0 && tf_sec > 0)
        {
         for(int i = 1; i < n; ++i)
           {
            if(bars[i].time >= pos.open_time)
               bars_held++;
            else
               break;
           }
        }

      // 3. Dead-trade early cut when stuck underwater beyond early_cut_bars.
      if(profile.early_cut_bars > 0 && bars_held >= profile.early_cut_bars &&
         pos.open_price > 0.0 && pos.sl > 0.0 && mkt.data_valid)
        {
         const double r_dist = MathAbs(pos.open_price - pos.sl);
         if(r_dist > 0.0)
           {
            const double cur_px = (pos.is_long ? mkt.bid : mkt.ask);
            const double cur_r  = (pos.is_long ? (cur_px - pos.open_price) : (pos.open_price - cur_px)) / r_dist;
            if(cur_r <= profile.early_cut_r)
              {
               out_adv.exit_now     = true;
               out_adv.reason       = XR_Signal;
               out_adv.strategy_tag = "S6B_EARLY_CUT";
               return(true);
              }
           }
        }

      // 4. First profitable close exit (used by mean-reversion edges).
      if(profile.first_profit_exit && bars_held >= 1 && n > 1 && pos.open_price > 0.0)
        {
         const double pnl_px = (pos.is_long ? (bars[1].close - pos.open_price) : (pos.open_price - bars[1].close));
         if(pnl_px > 0.0)
           {
            out_adv.exit_now     = true;
            out_adv.reason       = XR_Signal;
            out_adv.strategy_tag = "S6B_FIRST_PROFIT";
            return(true);
           }
        }

      // 5. Max holding trading bars.
      if(profile.max_hold_bars > 0 && bars_held >= profile.max_hold_bars)
        {
         out_adv.exit_now     = true;
         out_adv.reason       = XR_Time;
         out_adv.strategy_tag = "S6B_MAX_HOLD";
         return(true);
        }

      return(false);
     }
  };

#endif // STRATEGY_S6B_EXITENGINE_MQH
