//+------------------------------------------------------------------+
//| EntrySignals.mqh                                                 |
//| Plug-and-play entry block registry and default CEntryEMACross    |
//+------------------------------------------------------------------+
#ifndef ENTRYSIGNALS_MQH
#define ENTRYSIGNALS_MQH

#include "Signals.types.mqh"
#include "Entry.inputs.mqh"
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

   MqlRates rates[];
   if(max_bars > 0 && !Market_GetRates(symbol, tf, max_bars, rates))
      return(0);

   int out_count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(g_entry_blocks[i] == NULL || CheckPointer(g_entry_blocks[i]) == POINTER_INVALID)
         continue;

      EntrySignal sig;
      if(!g_entry_blocks[i].Evaluate(symbol, tf, mkt, rates, sig))
         continue;

      if(sig.side == ES_None || sig.strength_0_100 < INP_EntryStrengthThreshold)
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

// Compatibility wrapper returning the highest-strength signal.
inline bool Signals_FindEntry(const string symbol,
                              const ENUM_TIMEFRAMES tf,
                              EntrySignal &out_sig)
  {
   out_sig.Reset();
   MarketSnapshot mkt;
   if(!Market_Snapshot(symbol, mkt))
      return(false);

   EntrySignal signals[];
   const int count = Signals_FindEntries(symbol, tf, mkt, signals);
   if(count <= 0)
      return(false);

   int best = 0;
   for(int i = 1; i < count; ++i)
     {
      if(signals[i].strength_0_100 > signals[best].strength_0_100)
         best = i;
     }
   out_sig = signals[best];
   return(true);
  }

// Built-in pure-bar EMA crossover entry block (zero indicator handles).
class CEntryEMACross : public IEntrySignalBlock
  {
private:
   string   m_symbols[];
   datetime m_last_bar[];

   int FindSymbolSlot(const string symbol)
     {
      const int n = ArraySize(m_symbols);
      for(int i = 0; i < n; ++i)
        {
         if(m_symbols[i] == symbol)
            return(i);
        }
      return(-1);
     }

   bool WasBarProcessed(const string symbol, const datetime bar_time)
     {
      const int idx = FindSymbolSlot(symbol);
      if(idx < 0)
         return(false);
      return(m_last_bar[idx] == bar_time);
     }

   void MarkBarProcessed(const string symbol, const datetime bar_time)
     {
      int idx = FindSymbolSlot(symbol);
      if(idx < 0)
        {
         idx = ArraySize(m_symbols);
         ArrayResize(m_symbols, idx + 1);
         ArrayResize(m_last_bar, idx + 1);
         m_symbols[idx] = symbol;
        }
      m_last_bar[idx] = bar_time;
     }

public:
   void ResetDedup()
     {
      ArrayResize(m_symbols, 0);
      ArrayResize(m_last_bar, 0);
     }

   string Name()
     {
      return("EMA_CROSS");
     }

   int RequiredBars()
     {
      const int base = MathMax(MathMax(INP_EntryFastEMA, INP_EntrySlowEMA), INP_EntryATRPeriod);
      return(base * 3 + 10);
     }

   bool Evaluate(const string symbol,
                 const ENUM_TIMEFRAMES tf,
                 const MarketSnapshot &mkt,
                 const MqlRates &rates[],
                 EntrySignal &out_sig)
     {
      out_sig.Reset();
      if(!INP_EntryEnableEMA)
         return(false);

      const int fast_p = INP_EntryFastEMA;
      const int slow_p = INP_EntrySlowEMA;
      const int atr_p  = INP_EntryATRPeriod;
      if(fast_p <= 0 || slow_p <= 0 || fast_p >= slow_p || atr_p <= 0)
         return(false);

      const int min_needed = MathMax(slow_p, atr_p) + 3;
      if(ArraySize(rates) < min_needed)
         return(false);

      const datetime bar_time = rates[1].time;
      if(INP_EntryOncePerBar && WasBarProcessed(symbol, bar_time))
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
         return(false);

      const double stop_dist = atr1 * (INP_EntryStopATRMult > 0.0 ? INP_EntryStopATRMult : 2.0);
      const double take_dist = atr1 * (INP_EntryTakeATRMult > 0.0 ? INP_EntryTakeATRMult : 3.0);
      const double sep_ratio = MathAbs(fast1 - slow1) / atr1;
      const int    strength  = (int)TSB::Clamp(60.0 + (sep_ratio * 35.0), 60.0, 95.0);

      out_sig.symbol         = symbol;
      out_sig.strategy_tag   = "EMA_CROSS";
      out_sig.strength_0_100 = strength;

      if(bull_cross)
        {
         out_sig.side             = ES_Long;
         out_sig.order_type       = ORDER_TYPE_BUY;
         out_sig.entry_price_hint = TSB::NormalizePrice(mkt.ask, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price_hint    = TSB::NormalizePrice(mkt.ask - stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price_hint    = TSB::NormalizePrice(mkt.ask + take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }
      else
        {
         out_sig.side             = ES_Short;
         out_sig.order_type       = ORDER_TYPE_SELL;
         out_sig.entry_price_hint = TSB::NormalizePrice(mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price_hint    = TSB::NormalizePrice(mkt.bid + stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price_hint    = TSB::NormalizePrice(mkt.bid - take_dist, mkt.meta.tick_size, mkt.meta.digits);
        }

      if(INP_EntryOncePerBar)
         MarkBarProcessed(symbol, bar_time);

      return(true);
     }
  };

#endif // ENTRYSIGNALS_MQH
