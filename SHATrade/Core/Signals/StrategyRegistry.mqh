//+------------------------------------------------------------------+
//| StrategyRegistry.mqh                                             |
//| Unified 1-call registration, reset, and clear for IStrategy      |
//+------------------------------------------------------------------+
#ifndef STRATEGYREGISTRY_MQH
#define STRATEGYREGISTRY_MQH

#include "EntrySignals.mqh"
#include "ExitSignals.mqh"
#include "../Shared/TSB.logger.mqh"

static IStrategy *g_strategies[];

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
      if(other_name != sname && TSB::MagicFor(other_name, magic_base) == new_magic)
         Kernel_Log("KERNEL_WARN", StringFormat("msg=MAGIC_COLLISION strat=%s other=%s magic=%llu",
                    sname, other_name, new_magic));
     }

   strategy.BindMagicBase(magic_base);

   bool ok = false;
   IEntrySignalBlock *entry_blk = strategy.EntryBlock();
   if(entry_blk != NULL && CheckPointer(entry_blk) != POINTER_INVALID)
      ok = (Signals_RegisterEntry(entry_blk) || ok);

   IExitSignalBlock *exit_blk = strategy.ExitBlock();
   if(exit_blk != NULL && CheckPointer(exit_blk) != POINTER_INVALID)
      ok = (Signals_RegisterExit(exit_blk) || ok);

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

#endif // STRATEGYREGISTRY_MQH
