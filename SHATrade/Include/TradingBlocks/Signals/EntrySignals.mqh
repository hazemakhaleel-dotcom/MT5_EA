//+------------------------------------------------------------------+
//| EntrySignals.mqh                                                 |
//| Plug-and-play entry block registry and default CEntryEMACross    |
//+------------------------------------------------------------------+
#ifndef ENTRYSIGNALS_MQH
#define ENTRYSIGNALS_MQH

#include "Signals.types.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Shared/TSB.math.mqh"

static IEntrySignalBlock *g_entry_blocks[];

inline bool Signals_RegisterEntry(IEntrySignalBlock *block)
  {
   if(block == NULL || CheckPointer(block) == POINTER_INVALID)
      return(false);

   const int n = ArraySize(g_entry_blocks);
   for(int i = 0; i < n; ++i)
     {
      if(g_entry_blocks[i] == block)
         return(true);
     }

   ArrayResize(g_entry_blocks, n + 1);
   g_entry_blocks[n] = block;
   return(true);
  }

inline void Signals_ClearEntries()
  {
   ArrayResize(g_entry_blocks, 0);
  }

inline int Signals_EntryBlockCount()
  {
   return(ArraySize(g_entry_blocks));
  }

inline int Signals_FindEntries(const string symbol,
                               const ENUM_TIMEFRAMES tf,
                               const MarketSnapshot &mkt,
                               EntrySignal &out_signals[])
  {
   ArrayResize(out_signals, 0);
   const int n = ArraySize(g_entry_blocks);
   if(n <= 0 || !mkt.data_valid)
      return(0);

   int max_bars = 0;
   for(int i = 0; i < n; ++i)
     {
      if(g_entry_blocks[i] == NULL || CheckPointer(g_entry_blocks[i]) == POINTER_INVALID)
         continue;
      const int req = g_entry_blocks[i].RequiredBars();
      if(req > max_bars)
         max_bars = req;
     }

   MqlRates shared_rates[];
   bool have_shared = false;
   if(max_bars > 0)
      have_shared = Market_GetRates(symbol, tf, max_bars, shared_rates);

   int out_count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(g_entry_blocks[i] == NULL || CheckPointer(g_entry_blocks[i]) == POINTER_INVALID)
         continue;

      const int req = g_entry_blocks[i].RequiredBars();
      EntrySignal sig;
      bool fired = false;

      if(req <= 0 || have_shared)
        {
         fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, shared_rates, sig);
        }
      else
        {
         // Fallback per-plugin fetch so one long-lookback block cannot starve shorter blocks.
         MqlRates local_rates[];
         if(Market_GetRates(symbol, tf, req, local_rates))
            fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, local_rates, sig);
        }

      if(!fired || sig.side == ES_None)
         continue;

      if(sig.symbol == "")
         sig.symbol = symbol;
      if(sig.strategy_tag == "")
         sig.strategy_tag = g_entry_blocks[i].Name();

      ArrayResize(out_signals, out_count + 1);
      out_signals[out_count] = sig;
      out_count++;
     }

   return(out_count);
  }

// Built-in pure-bar EMA crossover entry block (zero indicator handles).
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

   void ResetDedup()
     {
      ArrayResize(m_keys, 0);
      ArrayResize(m_eval_bar, 0);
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
                 const ENUM_TIMEFRAMES tf,
                 const MarketSnapshot &mkt,
                 const MqlRates &rates[],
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
      if(ArraySize(rates) < min_needed)
         return(false);

      const string   key      = symbol + "|" + IntegerToString((int)tf);
      const datetime bar_time = rates[1].time;
      if(WasBarEvaluated(key, bar_time))
         return(false);

      const double fast1 = TSB::CalcEMA(rates, fast_p, 1);
      const double slow1 = TSB::CalcEMA(rates, slow_p, 1);
      const double fast2 = TSB::CalcEMA(rates, fast_p, 2);
      const double slow2 = TSB::CalcEMA(rates, slow_p, 2);
      const double atr1  = TSB::CalcATR(rates, atr_p, 1);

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
      out_sig.strength_0_100 = strength;

      if(bull_cross)
        {
         out_sig.side        = ES_Long;
         out_sig.order_type  = ORDER_TYPE_BUY;
         out_sig.entry_price = TSB::NormalizePrice(mkt.ask, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price    = TSB::NormalizePrice(mkt.ask - stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price    = TSB::NormalizePrice(mkt.ask + take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }
      else
        {
         out_sig.side        = ES_Short;
         out_sig.order_type  = ORDER_TYPE_SELL;
         out_sig.entry_price = TSB::NormalizePrice(mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price    = TSB::NormalizePrice(mkt.bid + stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price    = TSB::NormalizePrice(mkt.bid - take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }

      if(m_cfg.once_per_bar)
         MarkBarEvaluated(key, bar_time);

      return(true);
     }
  };

#endif // ENTRYSIGNALS_MQH
