//+------------------------------------------------------------------+
//| SignalRegistry.mqh                                               |
//| Unified entry, exit, and IStrategy plug-and-play registry        |
//+------------------------------------------------------------------+
#ifndef SIGNALREGISTRY_MQH
#define SIGNALREGISTRY_MQH

#ifndef TSB_MAX_REQUIRED_BARS
#define TSB_MAX_REQUIRED_BARS 5000
#endif

#include "Signals.types.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"
#include "../Shared/TSB.logger.mqh"

static IEntrySignalBlock *g_entry_blocks[];
static IExitSignalBlock  *g_exit_blocks[];
static IStrategy         *g_strategies[];
static ulong              g_signals_magic_base = 0;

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

   if(n >= 32)
     {
      Kernel_Log("KERNEL_ERROR", StringFormat("msg=ENTRY_REGISTRY_FULL cap=32 block=%s", block.Name()));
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

   if(n >= 32)
     {
      Kernel_Log("KERNEL_ERROR", StringFormat("msg=EXIT_REGISTRY_FULL cap=32 block=%s", block.Name()));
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

inline string Signals_OwnerStrategyName(IExitSignalBlock *blk)
  {
   if(blk == NULL)
      return("");
   const int ns = ArraySize(g_strategies);
   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] != NULL && CheckPointer(g_strategies[i]) != POINTER_INVALID &&
         g_strategies[i].ExitBlock() == blk)
        {
         IEntrySignalBlock *entry_blk = g_strategies[i].EntryBlock();
         if(entry_blk != NULL && CheckPointer(entry_blk) != POINTER_INVALID && entry_blk.Name() != "")
            return(entry_blk.Name());
         return(g_strategies[i].Name());
        }
     }
   return("");
  }

inline bool Signals_IsOwnedExitBlock(IExitSignalBlock *blk)
  {
   return(Signals_OwnerStrategyName(blk) != "");
  }

inline bool Signals_RegisterStrategy(IStrategy *strategy, const ulong magic_base = TSB_MAGIC_BASE)
  {
   if(strategy == NULL || CheckPointer(strategy) == POINTER_INVALID)
      return(false);

   const string sname     = strategy.Name();
   if(sname == "")
     {
      Kernel_Log("KERNEL_ERROR", "msg=STRATEGY_EMPTY_NAME_REJECT");
      return(false);
     }
   IEntrySignalBlock *entry_blk = strategy.EntryBlock();
   IExitSignalBlock  *exit_blk  = strategy.ExitBlock();
   const bool has_entry = (entry_blk != NULL && CheckPointer(entry_blk) != POINTER_INVALID);
   const bool has_exit  = (exit_blk  != NULL && CheckPointer(exit_blk)  != POINTER_INVALID);
   if(!has_entry && !has_exit)
      return(false);

   const string ename = (has_entry ? entry_blk.Name() : "");
   if(has_entry && ename == "")
     {
      Kernel_Log("KERNEL_ERROR", StringFormat("msg=ENTRY_EMPTY_NAME_REJECT strat=%s", sname));
      return(false);
     }

   const ulong  eff_base    = TSB::MagicBase(magic_base);
   const ulong  new_magic   = TSB::MagicFor(sname, eff_base);
   const ulong  entry_magic = (has_entry ? TSB::MagicFor(ename, eff_base) : new_magic);
   const int    ns          = ArraySize(g_strategies);
   bool         exists      = false;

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
      const ulong other_magic = TSB::MagicFor(other_name, eff_base);
      IEntrySignalBlock *block = g_strategies[i].EntryBlock();
      const ulong other_emagic = (block != NULL && CheckPointer(block) != POINTER_INVALID && block.Name() != ""
                                  ? TSB::MagicFor(block.Name(), eff_base) : other_magic);
      if(other_magic == new_magic || other_magic == entry_magic ||
         other_emagic == new_magic || other_emagic == entry_magic)
        {
         Kernel_Log("KERNEL_ERROR", StringFormat("msg=MAGIC_COLLISION_REJECT strat=%s other=%s magic=%llu",
                    sname, other_name, new_magic));
         return(false);
        }
     }

   const int prev_ne = ArraySize(g_entry_blocks);
   if(has_entry)
     {
      if(!Signals_RegisterEntry(entry_blk))
         return(false);
     }

   if(has_exit)
     {
      if(!Signals_RegisterExit(exit_blk))
        {
         ArrayResize(g_entry_blocks, prev_ne);
         return(false);
        }
     }

   g_signals_magic_base = eff_base;
   strategy.BindMagicBase(eff_base);

   if(!exists)
     {
      ArrayResize(g_strategies, ns + 1);
      g_strategies[ns] = strategy;
     }

   return(true);
  }

inline void Signals_BindMagicBaseAll(const ulong magic_base)
  {
   const ulong eff_base = TSB::MagicBase(magic_base);
   g_signals_magic_base = eff_base;
   const int ns = ArraySize(g_strategies);
   for(int i = 0; i < ns; ++i)
     {
      if(g_strategies[i] != NULL && CheckPointer(g_strategies[i]) != POINTER_INVALID)
         g_strategies[i].BindMagicBase(eff_base);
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
   g_signals_magic_base = 0;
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
      const int raw_req = g_entry_blocks[i].RequiredBars();
      const int req     = (raw_req > TSB_MAX_REQUIRED_BARS ? TSB_MAX_REQUIRED_BARS : (raw_req < 0 ? 0 : raw_req));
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

      const int raw_req = g_entry_blocks[i].RequiredBars();
      const int req     = (raw_req > TSB_MAX_REQUIRED_BARS ? TSB_MAX_REQUIRED_BARS : (raw_req < 0 ? 0 : raw_req));
      EntrySignal sig;
      bool fired = false;

      if(req <= 0 || have_shared)
        {
         fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, shared_bars, sig);
        }
      else
        {
         Bar local_bars[];
         if(Market_GetBars(symbol, tf, req, local_bars))
            fired = g_entry_blocks[i].Evaluate(symbol, tf, mkt, local_bars, sig);
        }

      if(!fired || sig.side == ES_None)
         continue;

      if(sig.symbol != "" && sig.symbol != symbol)
        {
         Kernel_Log("SIGNAL_REJECT", StringFormat("reason=SYMBOL_MISMATCH expected=%s got=%s block=%s",
                    symbol, sig.symbol, g_entry_blocks[i].Name()));
         continue;
        }
      sig.symbol = symbol;
      // V466-08: Always enforce canonical non-empty strategy_tag, clamped strength [0..100], and authoritative slot magic.
      const string blk_name = g_entry_blocks[i].Name();
      sig.strategy_tag = (blk_name != "" ? blk_name : ("STRAT_" + IntegerToString(i)));
      if(sig.strength_0_100 < 0)
         sig.strength_0_100 = 0;
      else if(sig.strength_0_100 > 100)
         sig.strength_0_100 = 100;
      if(g_signals_magic_base > 0)
         sig.magic = TSB::MagicFor(sig.strategy_tag, g_signals_magic_base);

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
      const int raw_req = g_exit_blocks[i].RequiredBars();
      const int req     = (raw_req > TSB_MAX_REQUIRED_BARS ? TSB_MAX_REQUIRED_BARS : (raw_req < 0 ? 0 : raw_req));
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

   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;

      const string owner_name = Signals_OwnerStrategyName(g_exit_blocks[i]);
      if(owner_name != "" && g_signals_magic_base > 0 && pos.magic > 0 &&
         pos.magic != TSB::MagicFor(owner_name, g_signals_magic_base))
         continue;

      const int raw_req = g_exit_blocks[i].RequiredBars();
      const int req     = (raw_req > TSB_MAX_REQUIRED_BARS ? TSB_MAX_REQUIRED_BARS : (raw_req < 0 ? 0 : raw_req));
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

      if(advised && adv.exit_now)
        {
         const string eblk_name  = g_exit_blocks[i].Name();
         adv.strategy_tag = (owner_name != "" ? owner_name
                             : (eblk_name != "" ? eblk_name : ("EXIT_" + IntegerToString(i))));
         if(!TSB::IsFinite(adv.reverse_sl_dist) || adv.reverse_sl_dist < 0.0)
            adv.reverse_sl_dist = 0.0;
         if(!TSB::IsFinite(adv.reverse_tp_dist) || adv.reverse_tp_dist < 0.0)
            adv.reverse_tp_dist = 0.0;
         if(g_signals_magic_base > 0 && (owner_name != "" || adv.magic == 0))
            adv.magic = TSB::MagicFor(adv.strategy_tag, g_signals_magic_base);
         if(adv.reverse_strength < 0)
            adv.reverse_strength = 0;
         else if(adv.reverse_strength > 100)
            adv.reverse_strength = 100;
         out = adv;
         return(true);
        }
     }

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
