//+------------------------------------------------------------------+
//| ExitSignals.mqh                                                  |
//| Plug-and-play exit signal block registry                         |
//+------------------------------------------------------------------+
#ifndef EXITSIGNALS_MQH
#define EXITSIGNALS_MQH

#include "Signals.types.mqh"
#include "../MarketPlatform/MarketDataPlatform.mqh"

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

inline void Signals_ResetExits()
  {
   const int n = ArraySize(g_exit_blocks);
   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] != NULL && CheckPointer(g_exit_blocks[i]) != POINTER_INVALID)
         g_exit_blocks[i].Reset();
     }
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
                               const Timeframe tf,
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

   Bar bars[];
   bool have_bars = false;
   if(max_bars > 0)
      have_bars = Market_GetBars(pos.symbol, tf, max_bars, bars);

   for(int i = 0; i < n; ++i)
     {
      if(g_exit_blocks[i] == NULL || CheckPointer(g_exit_blocks[i]) == POINTER_INVALID)
         continue;

      const int req = g_exit_blocks[i].RequiredBars();
      ExitAdvice adv;
      bool advised = false;

      if(req <= 0 || have_bars)
        {
         advised = g_exit_blocks[i].Evaluate(pos, tf, mkt, bars, adv);
        }
      else
        {
         Bar local_bars[];
         if(Market_GetBars(pos.symbol, tf, req, local_bars))
            advised = g_exit_blocks[i].Evaluate(pos, tf, mkt, local_bars, adv);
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

#endif // EXITSIGNALS_MQH
