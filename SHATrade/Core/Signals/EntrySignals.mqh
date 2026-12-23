//+------------------------------------------------------------------+
//| EntrySignals.mqh                                                 |
//| Plug-and-play entry signal block registry                        |
//+------------------------------------------------------------------+
#ifndef ENTRYSIGNALS_MQH
#define ENTRYSIGNALS_MQH

#include "Signals.types.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"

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

inline void Signals_ResetEntries()
  {
   const int n = ArraySize(g_entry_blocks);
   for(int i = 0; i < n; ++i)
     {
      if(g_entry_blocks[i] != NULL && CheckPointer(g_entry_blocks[i]) != POINTER_INVALID)
         g_entry_blocks[i].Reset();
     }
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
                               const Timeframe tf,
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

   Bar shared_bars[];
   bool have_shared = false;
   if(max_bars > 0)
      have_shared = Market_GetBars(symbol, tf, max_bars, shared_bars);

   ArrayResize(out_signals, n);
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
         fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, shared_bars, sig);
        }
      else
        {
         // Fallback per-plugin fetch so one long-lookback block cannot starve shorter blocks.
         Bar local_bars[];
         if(Market_GetBars(symbol, tf, req, local_bars))
            fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, local_bars, sig);
        }

      if(!fired || sig.side == ES_None)
         continue;

      if(sig.symbol == "")
         sig.symbol = symbol;
      if(sig.strategy_tag == "")
         sig.strategy_tag = g_entry_blocks[i].Name();

      out_signals[out_count] = sig;
      out_count++;
     }

   ArrayResize(out_signals, out_count);
   return(out_count);
  }

#endif // ENTRYSIGNALS_MQH
