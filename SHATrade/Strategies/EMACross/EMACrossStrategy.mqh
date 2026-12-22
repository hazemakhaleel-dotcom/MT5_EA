//+------------------------------------------------------------------+
//| EMACrossStrategy.mqh                                             |
//| Portable plug-and-play EMA crossover entry, exit, and IStrategy  |
//+------------------------------------------------------------------+
#ifndef STRATEGY_EMACROSS_STRATEGY_MQH
#define STRATEGY_EMACROSS_STRATEGY_MQH

#include "EMACross.types.mqh"
#include "../../Core/Signals/Signals.types.mqh"
#include "../../Core/Shared/TSB.math.mqh"
#include "../../Core/Shared/TSB.util.mqh"

// Pure-bar EMA crossover entry block (zero indicator handles, zero MT5 types).
class CEntryEMACross : public IEntrySignalBlock
  {
private:
   EMACrossConfig m_cfg;
   string         m_keys[];
   datetime       m_eval_bar[];

   int FindKeySlot(const string key)
     {
      const int n = ArraySize(m_keys);
      for(int i = 0; i < n; ++i)
        {
         if(m_keys[i] == key)
            return(i);
        }
      return(-1);
     }

   bool WasBarEvaluated(const string key, const datetime bar_time)
     {
      const int idx = FindKeySlot(key);
      if(idx < 0)
         return(false);
      return(m_eval_bar[idx] == bar_time);
     }

   void MarkBarEvaluated(const string key, const datetime bar_time)
     {
      int idx = FindKeySlot(key);
      if(idx < 0)
        {
         idx = ArraySize(m_keys);
         ArrayResize(m_keys, idx + 1);
         ArrayResize(m_eval_bar, idx + 1);
         m_keys[idx] = key;
        }
      m_eval_bar[idx] = bar_time;
     }

public:
   CEntryEMACross()
     {
      m_cfg.Reset();
     }

   void Configure(const EMACrossConfig &cfg)
     {
      m_cfg = cfg;
     }

   void BindOwnedMagic(const ulong magic)
     {
      m_cfg.owned_magic = magic;
     }

   void ResetDedup()
     {
      ArrayResize(m_keys, 0);
      ArrayResize(m_eval_bar, 0);
     }

   void Reset()
     {
      ResetDedup();
     }

   string Name()
     {
      return("EMA_CROSS");
     }

   int RequiredBars()
     {
      const int base = MathMax(MathMax(m_cfg.fast_ema, m_cfg.slow_ema), m_cfg.atr_period);
      return(base * 3 + 10);
     }

   bool Evaluate(const string symbol,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 EntrySignal &out_sig)
     {
      out_sig.Reset();
      if(!m_cfg.enable_entry)
         return(false);

      const int fast_p = m_cfg.fast_ema;
      const int slow_p = m_cfg.slow_ema;
      const int atr_p  = m_cfg.atr_period;
      if(fast_p <= 0 || slow_p <= 0 || fast_p >= slow_p || atr_p <= 0)
         return(false);

      const int min_needed = MathMax(slow_p, atr_p) + 3;
      if(ArraySize(bars) < min_needed)
         return(false);

      const string   key      = symbol + "|" + IntegerToString((int)tf);
      const datetime bar_time = bars[1].time;
      if(WasBarEvaluated(key, bar_time))
         return(false);

      const double fast1 = TSB::CalcEMA(bars, fast_p, 1);
      const double slow1 = TSB::CalcEMA(bars, slow_p, 1);
      const double fast2 = TSB::CalcEMA(bars, fast_p, 2);
      const double slow2 = TSB::CalcEMA(bars, slow_p, 2);
      const double atr1  = TSB::CalcATR(bars, atr_p, 1);

      if(fast1 <= 0.0 || slow1 <= 0.0 || fast2 <= 0.0 || slow2 <= 0.0 || atr1 <= 0.0)
         return(false);

      const bool bull_cross = (fast2 <= slow2 && fast1 > slow1);
      const bool bear_cross = (fast2 >= slow2 && fast1 < slow1);
      if(!bull_cross && !bear_cross)
        {
         // Cache non-cross closed bars so intrabar ticks do not recompute EMA/ATR.
         MarkBarEvaluated(key, bar_time);
         return(false);
        }

      const double sep_ratio = MathAbs(fast1 - slow1) / atr1;
      const int    strength  = (int)TSB::Clamp(60.0 + (sep_ratio * 35.0), 60.0, 95.0);
      if(strength < m_cfg.min_strength)
        {
         MarkBarEvaluated(key, bar_time);
         return(false);
        }

      const double stop_dist = atr1 * (m_cfg.stop_atr_mult > 0.0 ? m_cfg.stop_atr_mult : 2.0);
      const double take_dist = atr1 * (m_cfg.take_atr_mult > 0.0 ? m_cfg.take_atr_mult : 3.0);

      out_sig.symbol         = symbol;
      out_sig.strategy_tag   = "EMA_CROSS";
      out_sig.order_kind     = OK_Market;
      out_sig.strength_0_100 = strength;

      if(bull_cross)
        {
         out_sig.side        = ES_Long;
         out_sig.entry_price = TSB::NormalizePrice(mkt.ask, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price    = TSB::NormalizePrice(mkt.ask - stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price    = TSB::NormalizePrice(mkt.ask + take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }
      else
        {
         out_sig.side        = ES_Short;
         out_sig.entry_price = TSB::NormalizePrice(mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price    = TSB::NormalizePrice(mkt.bid + stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price    = TSB::NormalizePrice(mkt.bid - take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }

      if(m_cfg.once_per_bar)
         MarkBarEvaluated(key, bar_time);

      return(true);
     }
  };

// Opposite EMA crossover exit / reversal advisor bound to owned_magic.
class CExitEMACross : public IExitSignalBlock
  {
private:
   EMACrossConfig m_cfg;
   string         m_keys[];
   datetime       m_non_exit_bar[];

   int FindKeySlot(const string key)
     {
      const int n = ArraySize(m_keys);
      for(int i = 0; i < n; ++i)
        {
         if(m_keys[i] == key)
            return(i);
        }
      return(-1);
     }

   bool WasBarCleared(const string key, const datetime bar_time)
     {
      const int idx = FindKeySlot(key);
      if(idx < 0)
         return(false);
      return(m_non_exit_bar[idx] == bar_time);
     }

   void MarkBarCleared(const string key, const datetime bar_time)
     {
      int idx = FindKeySlot(key);
      if(idx < 0)
        {
         idx = ArraySize(m_keys);
         ArrayResize(m_keys, idx + 1);
         ArrayResize(m_non_exit_bar, idx + 1);
         m_keys[idx] = key;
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

   void BindOwnedMagic(const ulong magic)
     {
      m_cfg.owned_magic = magic;
     }

   void ResetCache()
     {
      ArrayResize(m_keys, 0);
      ArrayResize(m_non_exit_bar, 0);
     }

   void Reset()
     {
      ResetCache();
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
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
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
      if(ArraySize(bars) < min_needed)
         return(false);

      const string   key      = pos.symbol + "|" + IntegerToString((int)tf) + "|" + (pos.is_long ? "L" : "S");
      const datetime bar_time = bars[1].time;
      if(WasBarCleared(key, bar_time))
         return(false);

      const double fast1 = TSB::CalcEMA(bars, fast_p, 1);
      const double slow1 = TSB::CalcEMA(bars, slow_p, 1);
      const double fast2 = TSB::CalcEMA(bars, fast_p, 2);
      const double slow2 = TSB::CalcEMA(bars, slow_p, 2);
      if(fast1 <= 0.0 || slow1 <= 0.0 || fast2 <= 0.0 || slow2 <= 0.0)
         return(false);

      const bool bull_cross = (fast2 <= slow2 && fast1 > slow1);
      const bool bear_cross = (fast2 >= slow2 && fast1 < slow1);

      const bool should_exit = (pos.is_long && bear_cross) || (!pos.is_long && bull_cross);
      if(!should_exit)
        {
         MarkBarCleared(key, bar_time);
         return(false);
        }

      out_adv.exit_now     = true;
      out_adv.strategy_tag = "EMA_CROSS";

      if(!m_cfg.allow_reverse || !mkt.data_valid || mkt.bid <= 0.0 || mkt.ask <= 0.0)
        {
         out_adv.reason = XR_Signal;
         return(true);
        }

      const double atr1 = TSB::CalcATR(bars, atr_p, 1);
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

// Unified 1-object plug-and-play strategy bundle.
class CEMACrossStrategy : public IStrategy
  {
private:
   CEntryEMACross m_entry;
   CExitEMACross  m_exit;

public:
   void Configure(const EMACrossConfig &cfg)
     {
      m_entry.Configure(cfg);
      m_exit.Configure(cfg);
     }

   string Name()
     {
      return("EMA_CROSS");
     }

   void BindMagicBase(const ulong magic_base)
     {
      const ulong owned = TSB::MagicFor("EMA_CROSS", magic_base);
      m_entry.BindOwnedMagic(owned);
      m_exit.BindOwnedMagic(owned);
     }

   void Reset()
     {
      m_entry.Reset();
      m_exit.Reset();
     }

   IEntrySignalBlock *EntryBlock()
     {
      return(GetPointer(m_entry));
     }

   IExitSignalBlock *ExitBlock()
     {
      return(GetPointer(m_exit));
     }
  };

#endif // STRATEGY_EMACROSS_STRATEGY_MQH
