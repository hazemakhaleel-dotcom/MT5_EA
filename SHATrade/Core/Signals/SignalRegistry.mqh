//+------------------------------------------------------------------+
//| SignalRegistry.mqh                                               |
//| Unified entry, exit, and IStrategy plug-and-play registry        |
//+------------------------------------------------------------------+
#ifndef SIGNALREGISTRY_MQH
#define SIGNALREGISTRY_MQH

#include "Signals.types.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Shared/TSB.logger.mqh"

#define TSB_MAX_SIGNAL_BLOCKS 32

static IEntrySignalBlock *g_entry_blocks[];
static IExitSignalBlock  *g_exit_blocks[];
static IStrategy         *g_strategies[];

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
   if(n >= TSB_MAX_SIGNAL_BLOCKS)
     {
      Kernel_Log("KERNEL_ERROR", "msg=ENTRY_BLOCK_CAP_REACHED");
      return(false);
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
   if(n >= TSB_MAX_SIGNAL_BLOCKS)
     {
      Kernel_Log("KERNEL_ERROR", "msg=EXIT_BLOCK_CAP_REACHED");
      return(false);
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

inline bool Signals_IsOwnedEntryBlock(IEntrySignalBlock *blk)
  {
   const int ns = ArraySize(g_strategies);
   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] != NULL && CheckPointer(g_strategies[i]) != POINTER_INVALID &&
         g_strategies[i].EntryBlock() == blk)
         return(true);
     }
   return(false);
  }

inline bool Signals_IsOwnedExitBlock(IExitSignalBlock *blk)
  {
   const int ns = ArraySize(g_strategies);
   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] != NULL && CheckPointer(g_strategies[i]) != POINTER_INVALID &&
         g_strategies[i].ExitBlock() == blk)
         return(true);
     }
   return(false);
  }

inline bool Signals_RegisterStrategy(IStrategy *strategy, const ulong magic_base = TSB_MAGIC_BASE)
  {
   if(strategy == NULL || CheckPointer(strategy) == POINTER_INVALID)
      return(false);

   const string sname     = strategy.Name();
   const ulong  new_magic = TSB::MagicFor(sname, magic_base);
   const int    ns        = ArraySize(g_strategies);
   bool         exists    = false;

   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] == NULL || CheckPointer(g_strategies[i]) == POINTER_INVALID)
         continue;
      if(g_strategies[i] == strategy)
        {
         exists = true;
         continue;
        }
      const string other_name = g_strategies[i].Name();
      if(TSB::MagicFor(other_name, magic_base) == new_magic)
        {
         Kernel_Log("KERNEL_ERROR", StringFormat("msg=MAGIC_COLLISION_REJECT strat=%s other=%s magic=%llu",
                    sname, other_name, new_magic));
         return(false);
        }
     }

   if(!exists && ns >= TSB_MAX_SIGNAL_BLOCKS)
     {
      Kernel_Log("KERNEL_ERROR", "msg=STRATEGY_CAP_REACHED");
      return(false);
     }

   strategy.BindMagicBase(magic_base);

   IEntrySignalBlock *entry_blk = strategy.EntryBlock();
   IExitSignalBlock  *exit_blk  = strategy.ExitBlock();
   const bool has_entry = (entry_blk != NULL && CheckPointer(entry_blk) != POINTER_INVALID);
   const bool has_exit  = (exit_blk  != NULL && CheckPointer(exit_blk)  != POINTER_INVALID);
   if(!has_entry && !has_exit)
      return(false);

   const int prev_entries = ArraySize(g_entry_blocks);
   bool entry_ok = (!has_entry || Signals_RegisterEntry(entry_blk));
   bool exit_ok  = (entry_ok && (!has_exit || Signals_RegisterExit(exit_blk)));
   if(entry_ok && !exit_ok && ArraySize(g_entry_blocks) > prev_entries)
      ArrayResize(g_entry_blocks, prev_entries);

   const bool ok = (entry_ok && exit_ok);
   if(ok && !exists)
     {
      ArrayResize(g_strategies, ns + 1);
      g_strategies[ns] = strategy;
     }

   return(ok);
  }

inline void Signals_BindMagicBaseAll(const ulong magic_base)
  {
   const int ns = ArraySize(g_strategies);
   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] != NULL && CheckPointer(g_strategies[i]) != POINTER_INVALID)
         g_strategies[i].BindMagicBase(magic_base);
     }
  }

inline void Signals_ResetAll()
  {
   const int ns = ArraySize(g_strategies);
   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] != NULL && CheckPointer(g_strategies[i]) != POINTER_INVALID)
         g_strategies[i].Reset();
     }

   const int ne = ArraySize(g_entry_blocks);
   for(int i = 0; i < ne; ++i)
     {
      if(g_entry_blocks[i] != NULL && CheckPointer(g_entry_blocks[i]) != POINTER_INVALID &&
         !Signals_IsOwnedEntryBlock(g_entry_blocks[i]))
         g_entry_blocks[i].Reset();
     }

   const int nx = ArraySize(g_exit_blocks);
   for(int i = 0; i < nx; ++i)
     {
      if(g_exit_blocks[i] != NULL && CheckPointer(g_exit_blocks[i]) != POINTER_INVALID &&
         !Signals_IsOwnedExitBlock(g_exit_blocks[i]))
         g_exit_blocks[i].Reset();
     }
  }

inline void Signals_ClearAll()
  {
   ArrayResize(g_strategies, 0);
   Signals_ClearEntries();
   Signals_ClearExits();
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
      else if(req < max_bars)
        {
         Bar local_bars[];
         if(Market_GetBars(symbol, tf, req, local_bars))
            fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, local_bars, sig);
        }

      if(!fired || sig.side == ES_None)
         continue;

      if(sig.symbol == "")
         sig.symbol = symbol;
      else if(symbol != "" && sig.symbol != symbol)
        {
         Kernel_Log("SIGNAL_SYMBOL_MISMATCH", StringFormat("expected=%s got=%s block=%s",
                    symbol, sig.symbol, g_entry_blocks[i].Name()));
         continue;
        }
      if(sig.strategy_tag == "")
         sig.strategy_tag = g_entry_blocks[i].Name();

      out_signals[out_count] = sig;
      out_count++;
     }

   ArrayResize(out_signals, out_count);
   return(out_count);
  }

inline int Signals_MaxExitRequiredBars()
  {
   int max_bars = 0;
   const int n = ArraySize(g_exit_blocks);
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;
      const int req = g_exit_blocks[i].RequiredBars();
      if(req > max_bars)
         max_bars = req;
     }
   return(max_bars);
  }

inline bool Signals_AdviseExit(const PositionInfo &pos,
                               const Timeframe tf,
                               const MarketSnapshot &mkt,
                               const Bar &shared_bars[],
                               const bool have_shared_bars,
                               ExitAdvice &out)
  {
   out.Reset();
   const int n = ArraySize(g_exit_blocks);
   if(n <= 0)
      return(false);

   bool suppress_trail = false;
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;

      const int req = g_exit_blocks[i].RequiredBars();
      ExitAdvice adv;
      bool advised = false;

      if(req <= 0 || have_shared_bars)
        {
         advised = g_exit_blocks[i].Evaluate(pos, tf, mkt, shared_bars, adv);
        }
      else
        {
         Bar local_bars[];
         if(Market_GetBars(pos.symbol, tf, req, local_bars))
            advised = g_exit_blocks[i].Evaluate(pos, tf, mkt, local_bars, adv);
        }

      if(adv.suppress_trail)
         suppress_trail = true;

      if(advised && adv.exit_now)
        {
         if(adv.strategy_tag == "")
            adv.strategy_tag = g_exit_blocks[i].Name();
         out = adv;
         return(true);
        }
     }

   out.suppress_trail = suppress_trail;
   return(false);
  }

inline bool Signals_AdviseExit(const PositionInfo &pos,
                               const Timeframe tf,
                               const MarketSnapshot &mkt,
                               ExitAdvice &out)
  {
   Bar bars[];
   bool have_bars = false;
   const int max_bars = Signals_MaxExitRequiredBars();
   if(max_bars > 0)
      have_bars = Market_GetBars(pos.symbol, tf, max_bars, bars);
   return(Signals_AdviseExit(pos, tf, mkt, bars, have_bars, out));
  }

#endif // SIGNALREGISTRY_MQH
