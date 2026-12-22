//+------------------------------------------------------------------+
//| Kernel.types.mqh                                                 |
//| Runtime Kernel configuration and context DTOs                    |
//+------------------------------------------------------------------+
#ifndef KERNEL_TYPES_MQH
#define KERNEL_TYPES_MQH

#include "../State/State.types.mqh"
#include "../MarketPlatform/Market.types.mqh"
#include "../Execution/Execution.types.mqh"
#include "../PositionManager/PM.types.mqh"

struct KernelConfig
  {
   string          symbol;
   ENUM_TIMEFRAMES timeframe;
   bool            use_timer;
   int             timer_ms;
   bool            log_to_file;
   bool            start_paused;
   bool            start_kill;
   ulong           magic_base;
   bool            filter_magic;
   bool            entry_on_new_bar_only;
   double          risk_per_trade_pct;
   double          min_rr;
   double          min_stop_pts;
   double          max_margin_pct;
   int             portfolio_max_concurrent;
   int             portfolio_max_per_symbol;
   bool            portfolio_allow_hedging;
   StateConfig     state_cfg;
   MarketConfig    market_cfg;
   ExecPolicy      exec_pol;
   PMConfig        pm_cfg;

   KernelConfig()
     {
      Reset();
     }

   void Reset()
     {
      symbol                   = "";
      timeframe                = PERIOD_CURRENT;
      use_timer                = true;
      timer_ms                 = 500;
      log_to_file              = false;
      start_paused             = false;
      start_kill               = false;
      magic_base               = 900000;
      filter_magic             = true;
      entry_on_new_bar_only    = true;
      risk_per_trade_pct       = 1.0;
      min_rr                   = 1.5;
      min_stop_pts             = 10.0;
      max_margin_pct           = 50.0;
      portfolio_max_concurrent = 1;
      portfolio_max_per_symbol = 1;
      portfolio_allow_hedging  = false;
      state_cfg.Reset();
      market_cfg.Reset();
      exec_pol.Reset();
      pm_cfg.Reset();
     }
  };

struct KernelContext
  {
   datetime        now;
   string          symbol;
   ENUM_TIMEFRAMES timeframe;
   bool            is_session_open;
   double          spread;
   string          run_id;
   bool            initialized;

   KernelContext()
     {
      Reset();
     }

   void Reset()
     {
      now             = 0;
      symbol          = "";
      timeframe       = PERIOD_CURRENT;
      is_session_open = false;
      spread          = 0.0;
      run_id          = "";
      initialized     = false;
     }
  };

#endif // KERNEL_TYPES_MQH
