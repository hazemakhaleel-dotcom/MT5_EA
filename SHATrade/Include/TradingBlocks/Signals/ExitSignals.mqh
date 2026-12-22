//+------------------------------------------------------------------+
//| ExitSignals.mqh                                                  |
//| Plug-and-play exit block registry and built-in exit advisors     |
//+------------------------------------------------------------------+
#ifndef EXITSIGNALS_MQH
#define EXITSIGNALS_MQH

#include "Signals.types.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Shared/TSB.math.mqh"

static IExitSignalBlock *g_exit_blocks[];

inline bool Signals_RegisterExit(IExitSignalBlock *block)
  {
   if(block == NULL || CheckPointer(block) == POINTER_INVALID)
      return(false);

   const int n = ArraySize(g_exit_blocks);
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == block)
         return(true);
     }

   ArrayResize(g_exit_blocks, n + 1);
   g_exit_blocks[n] = block;
   return(true);
  }

inline void Signals_ClearExits()
  {
   ArrayResize(g_exit_blocks, 0);
  }

inline int Signals_ExitBlockCount()
  {
   return(ArraySize(g_exit_blocks));
  }

inline bool Signals_AdviseExit(const PositionInfo &pos,
                               const ENUM_TIMEFRAMES tf,
                               const MarketSnapshot &mkt,
                               ExitAdvice &out)
  {
   out.Reset();
   const int n = ArraySize(g_exit_blocks);
   if(n <= 0)
      return(false);

   int max_bars = 0;
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;
      const int req = g_exit_blocks[i].RequiredBars();
      if(req > max_bars)
         max_bars = req;
     }

   MqlRates rates[];
   bool have_rates = false;
   if(max_bars > 0)
      have_rates = Market_GetRates(pos.symbol, tf, max_bars, rates);

   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;

      const int req = g_exit_blocks[i].RequiredBars();
      ExitAdvice adv;
      bool advised = false;

      if(req <= 0 || have_rates)
        {
         advised = g_exit_blocks[i].Evaluate(pos, tf, mkt, rates, adv);
        }
      else
        {
         MqlRates local_rates[];
         if(Market_GetRates(pos.symbol, tf, req, local_rates))
            advised = g_exit_blocks[i].Evaluate(pos, tf, mkt, local_rates, adv);
        }

      if(advised && adv.exit_now)
        {
         if(adv.strategy_tag == "")
            adv.strategy_tag = g_exit_blocks[i].Name();
         out = adv;
         return(true);
        }
     }

   return(false);
  }

// Built-in opposite EMA crossover exit / reversal advisor bound to owned_magic.
class CExitEMACross : public IExitSignalBlock
  {
private:
   EMACrossConfig m_cfg;
   ulong          m_tickets[];
   datetime       m_non_exit_bar[];

   int FindTicketSlot(const ulong ticket)
     {
      const int n = ArraySize(m_tickets);
      for(int i = 0; i < n; ++i)
        {
         if(m_tickets[i] == ticket)
            return(i);
        }
      return(-1);
     }

   bool WasBarCleared(const ulong ticket, const datetime bar_time)
     {
      const int idx = FindTicketSlot(ticket);
      if(idx < 0)
         return(false);
      return(m_non_exit_bar[idx] == bar_time);
     }

   void MarkBarCleared(const ulong ticket, const datetime bar_time)
     {
      int idx = FindTicketSlot(ticket);
      if(idx < 0)
        {
         idx = ArraySize(m_tickets);
         ArrayResize(m_tickets, idx + 1);
         ArrayResize(m_non_exit_bar, idx + 1);
         m_tickets[idx] = ticket;
        }
      m_non_exit_bar[idx] = bar_time;
     }

public:
   CExitEMACross()
     {
      m_cfg.Reset();
     }

   void Configure(const EMACrossConfig &cfg)
     {
      m_cfg = cfg;
     }

   void ResetCache()
     {
      ArrayResize(m_tickets, 0);
      ArrayResize(m_non_exit_bar, 0);
     }

   string Name()
     {
      return("EMA_CROSS_EXIT");
     }

   int RequiredBars()
     {
      const int base = MathMax(MathMax(m_cfg.fast_ema, m_cfg.slow_ema), m_cfg.atr_period);
      return(base * 3 + 10);
     }

   bool Evaluate(const PositionInfo &pos,
                 const ENUM_TIMEFRAMES tf,
                 const MarketSnapshot &mkt,
                 const MqlRates &rates[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(!m_cfg.enable_exit)
         return(false);

      // Strategy-to-exit binding: skip positions opened by other strategies when owned_magic is set.
      if(m_cfg.owned_magic != 0 && pos.magic != m_cfg.owned_magic)
         return(false);

      const int fast_p = m_cfg.fast_ema;
      const int slow_p = m_cfg.slow_ema;
      const int atr_p  = m_cfg.atr_period;
      if(fast_p <= 0 || slow_p <= 0 || fast_p >= slow_p || atr_p <= 0)
         return(false);

      const int min_needed = MathMax(slow_p, atr_p) + 3;
      if(ArraySize(rates) < min_needed)
         return(false);

      const datetime bar_time = rates[1].time;
      if(pos.ticket > 0 && WasBarCleared(pos.ticket, bar_time))
         return(false);

      const double fast1 = TSB::CalcEMA(rates, fast_p, 1);
      const double slow1 = TSB::CalcEMA(rates, slow_p, 1);
      const double fast2 = TSB::CalcEMA(rates, fast_p, 2);
      const double slow2 = TSB::CalcEMA(rates, slow_p, 2);
      if(fast1 <= 0.0 || slow1 <= 0.0 || fast2 <= 0.0 || slow2 <= 0.0)
         return(false);

      const bool bull_cross = (fast2 <= slow2 && fast1 > slow1);
      const bool bear_cross = (fast2 >= slow2 && fast1 < slow1);

      const bool should_exit = (pos.is_long && bear_cross) || (!pos.is_long && bull_cross);
      if(!should_exit)
        {
         if(pos.ticket > 0)
            MarkBarCleared(pos.ticket, bar_time);
         return(false);
        }

      out_adv.exit_now     = true;
      out_adv.strategy_tag = "EMA_CROSS";

      if(!m_cfg.allow_reverse || !mkt.data_valid || mkt.bid <= 0.0 || mkt.ask <= 0.0)
        {
         out_adv.reason = XR_Signal;
         return(true);
        }

      const double atr1 = TSB::CalcATR(rates, atr_p, 1);
      if(atr1 <= 0.0)
        {
         out_adv.reason = XR_Signal;
         return(true);
        }

      const double stop_dist = atr1 * (m_cfg.stop_atr_mult > 0.0 ? m_cfg.stop_atr_mult : 2.0);
      const double take_dist = atr1 * (m_cfg.take_atr_mult > 0.0 ? m_cfg.take_atr_mult : 3.0);
      const double sep_ratio = MathAbs(fast1 - slow1) / atr1;

      out_adv.reason           = XR_Reverse;
      out_adv.reverse_side     = (bear_cross ? ES_Short : ES_Long);
      out_adv.reverse_sl_dist  = stop_dist;
      out_adv.reverse_tp_dist  = take_dist;
      out_adv.reverse_strength = (int)TSB::Clamp(60.0 + (sep_ratio * 35.0), 60.0, 95.0);
      return(true);
     }
  };

// Built-in trading-bar max-hold advisor (excludes weekends/holidays via Market_BarsSince).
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

   string Name()
     {
      return("MAX_HOLD_BARS");
     }

   int RequiredBars()
     {
      return(0);
     }

   bool Evaluate(const PositionInfo &pos,
                 const ENUM_TIMEFRAMES tf,
                 const MarketSnapshot &mkt,
                 const MqlRates &rates[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(m_cfg.max_hold_bars <= 0 || pos.open_time <= 0 || mkt.time < pos.open_time)
         return(false);

      if(m_cfg.owned_magic != 0 && pos.magic != m_cfg.owned_magic)
         return(false);

      long held_bars = (long)Market_BarsSince(pos.symbol, tf, pos.open_time, mkt.time);
      if(held_bars < 0)
        {
         const int period_sec = Market_PeriodSeconds(tf);
         if(period_sec <= 0)
            return(false);
         held_bars = ((long)mkt.time - (long)pos.open_time) / (long)period_sec;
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

#endif // EXITSIGNALS_MQH
