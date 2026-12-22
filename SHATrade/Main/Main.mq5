//+------------------------------------------------------------------+
//| Project: SHATrade Trading Strategy Builder                       |
//| File: Main.mq5                                                   |
//| Description: Thin MT5 entrypoint & plug-and-play block wiring    |
//+------------------------------------------------------------------+
#property version     "3.00"
#property description "SHATrade v3 Modular Plug-and-Play Expert Advisor"

#include "Main.mqh"

// Default plug-and-play signal blocks (swap or add custom blocks here).
CEntryEMACross   g_entry_ema;
CExitEMACross    g_exit_ema;
CExitMaxHoldBars g_exit_max_hold;

int OnInit()
  {
   Signals_ClearEntries();
   Signals_ClearExits();

   Signals_RegisterEntry(GetPointer(g_entry_ema));
   Signals_RegisterExit(GetPointer(g_exit_ema));
   Signals_RegisterExit(GetPointer(g_exit_max_hold));

   if(!Kernel_Init())
      return(INIT_FAILED);

   if(INP_KernelUseTimer && INP_KernelTimerMs > 0)
     {
      if(!EventSetMillisecondTimer(INP_KernelTimerMs))
         Kernel_Log("KERNEL_WARN", StringFormat("msg=TIMER_SET_FAIL ms=%d", INP_KernelTimerMs));
     }

   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   Kernel_Deinit(reason);
   Signals_ClearEntries();
   Signals_ClearExits();
  }

void OnTick()
  {
   Kernel_Tick();
  }

void OnTimer()
  {
   Kernel_Timer();
  }

void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
  {
   Kernel_OnTradeTransaction(trans, request, result);
  }
