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
   string           symbol;
   Timeframe        timeframe;
   AssetClass       asset_class;
   DistanceUnitMode distance_unit;
   bool             use_timer;
   int              timer_ms;
   bool             log_to_file;
   bool             persist_state;
   bool             start_paused;
   bool             start_kill;
   ulong            magic_base;
   bool             filter_magic;
   bool             entry_on_new_bar_only;
   double           risk_per_trade_pct;
   double           min_rr;
   double           min_stop_pts;
   double           max_margin_pct;
   double           max_volume_cap;
   bool             require_integer_volume;
   double           round_turn_cost_per_lot;
   int              portfolio_max_concurrent;
   int              portfolio_max_per_symbol;
   double           portfolio_max_open_risk_pct;
   bool             portfolio_allow_hedging;
   bool             enforce_single_strategy_netting;
   StateConfig      state_cfg;
   MarketConfig     market_cfg;
   ExecPolicy       exec_pol;
   PMConfig         pm_cfg;

   KernelConfig()
     {
      Reset();
     }

   void Reset()
     {
      symbol                          = "";
      timeframe                       = TF_CURRENT;
      asset_class                     = AC_Auto;
      distance_unit                   = DU_Auto;
      use_timer                       = true;
      timer_ms                        = 500;
      log_to_file                     = false;
      persist_state                   = false;
      start_paused                    = false;
      start_kill                      = false;
      magic_base                      = 900000;
      filter_magic                    = true;
      entry_on_new_bar_only           = true;
      risk_per_trade_pct              = 1.0;
      min_rr                          = 1.5;
      min_stop_pts                    = 10.0;
      max_margin_pct                  = 50.0;
      max_volume_cap                  = 0.0;
      require_integer_volume          = false;
      round_turn_cost_per_lot         = 0.0;
      portfolio_max_concurrent        = 1;
      portfolio_max_per_symbol        = 1;
      portfolio_max_open_risk_pct     = 0.0;
      portfolio_allow_hedging         = false;
      enforce_single_strategy_netting = false;
      state_cfg.Reset();
      market_cfg.Reset();
      exec_pol.Reset();
      pm_cfg.Reset();
     }
  };

struct KernelContext
  {
   datetime  now;
   string    symbol;
   Timeframe timeframe;
   bool      is_session_open;
   double    spread;
   string    run_id;
   bool      initialized;

   KernelContext()
     {
      Reset();
     }

   void Reset()
     {
      now             = 0;
      symbol          = "";
      timeframe       = TF_CURRENT;
      is_session_open = false;
      spread          = 0.0;
      run_id          = "";
      initialized     = false;
     }
  };

#endif // KERNEL_TYPES_MQH
