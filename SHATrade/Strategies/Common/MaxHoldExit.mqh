//+------------------------------------------------------------------+
//| MaxHoldExit.mqh                                                  |
//| Portable trading-bar max-hold exit plugin (skips weekend gaps)   |
//+------------------------------------------------------------------+
#ifndef STRATEGY_MAXHOLD_EXIT_MQH
#define STRATEGY_MAXHOLD_EXIT_MQH

#include "../../Core/Signals/Signals.types.mqh"
#include "../../Core/MarketPlatform/MarketDataPlatform.mqh"

struct MaxHoldConfig
  {
   int   max_hold_bars;
   ulong owned_magic; // 0 = unscoped (manages all magics unless INP_KernelFilterMagic=true binds magic_base)

   MaxHoldConfig()
     {
      Reset();
     }

   void Reset()
     {
      max_hold_bars = 240;
      owned_magic   = 0;
     }
  };

class CExitMaxHoldBars : public IExitSignalBlock
  {
private:
   MaxHoldConfig m_cfg;

public:
   CExitMaxHoldBars()
     {
      m_cfg.Reset();
     }

   void Configure(const MaxHoldConfig &cfg)
     {
      m_cfg = cfg;
     }

   void Reset()
     {
     }

   string Name()
     {
      return("MAX_HOLD_BARS");
     }

   int RequiredBars()
     {
      return(0);
     }

   bool Evaluate(const PositionInfo &pos,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(m_cfg.max_hold_bars <= 0 || pos.open_time <= 0 || mkt.time < pos.open_time)
         return(false);

      if(m_cfg.owned_magic != 0 && !TSB::IsOwnedMagic(pos.magic, m_cfg.owned_magic))
         return(false);

      long held_bars = (long)Market_BarsSince(pos.symbol, tf, pos.open_time, mkt.time);
      if(held_bars < 0)
        {
         const int period_sec = Market_PeriodSeconds(tf);
         if(period_sec <= 0)
            return(false);
         long elapsed = (long)mkt.time - (long)pos.open_time;
         // Subtract full 48h weekend spans when falling back to wall-clock elapsed time.
         const long start_wk = ((long)pos.open_time + 259200) / 604800;
         const long end_wk   = ((long)mkt.time + 259200) / 604800;
         if(end_wk > start_wk)
            elapsed -= (end_wk - start_wk) * 172800;
         if(elapsed < 0)
            elapsed = 0;
         held_bars = elapsed / (long)period_sec;
        }

      if(held_bars >= (long)m_cfg.max_hold_bars)
        {
         out_adv.exit_now     = true;
         out_adv.reason       = XR_Time;
         out_adv.strategy_tag = "MAX_HOLD_BARS";
         return(true);
        }

      return(false);
     }
  };

#endif // STRATEGY_MAXHOLD_EXIT_MQH
