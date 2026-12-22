//+------------------------------------------------------------------+
//| StrategyRegistry.mqh                                             |
//| Unified 1-call registration, reset, and clear for IStrategy      |
//+------------------------------------------------------------------+
#ifndef STRATEGYREGISTRY_MQH
#define STRATEGYREGISTRY_MQH

#include "EntrySignals.mqh"
#include "ExitSignals.mqh"

inline bool Signals_RegisterStrategy(IStrategy *strategy, const ulong magic_base = TSB_MAGIC_BASE)
  {
   if(strategy == NULL || CheckPointer(strategy) == POINTER_INVALID)
      return(false);

   strategy.BindMagicBase(magic_base);

   bool ok = false;
   IEntrySignalBlock *entry_blk = strategy.EntryBlock();
   if(entry_blk != NULL && CheckPointer(entry_blk) != POINTER_INVALID)
      ok = (Signals_RegisterEntry(entry_blk) || ok);

   IExitSignalBlock *exit_blk = strategy.ExitBlock();
   if(exit_blk != NULL && CheckPointer(exit_blk) != POINTER_INVALID)
      ok = (Signals_RegisterExit(exit_blk) || ok);

   return(ok);
  }

inline void Signals_ResetAll()
  {
   Signals_ResetEntries();
   Signals_ResetExits();
  }

inline void Signals_ClearAll()
  {
   Signals_ClearEntries();
   Signals_ClearExits();
  }

#endif // STRATEGYREGISTRY_MQH
