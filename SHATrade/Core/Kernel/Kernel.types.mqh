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

// Core defaults in Reset() are permissive for unit/programmatic tests; live deployments use MT5 Inputs.mqh & presets/*.set.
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
   string           instance_id;
   bool             block_on_high_latency;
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
      instance_id                     = "";
      block_on_high_latency           = false;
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

   // V464-14: Production-safe Core defaults matching Inputs.mqh safety posture.
   void ResetSafe()
     {
      Reset();
      persist_state               = true;
      start_paused                = true;
      risk_per_trade_pct          = 0.5;
      portfolio_max_open_risk_pct = 2.0;
      state_cfg.max_daily_dd_pct  = 3.0;
      state_cfg.kill_on_daily_dd  = true;
      state_cfg.max_total_dd_pct  = 10.0;
      state_cfg.kill_on_total_dd  = true;
      exec_pol.allow_deferred_sl  = false;
     }
  };

struct KernelContext
  {
   datetime  now;
   string    symbol;
   Timeframe timeframe;
   string    run_id;
   bool      initialized;

   KernelContext()
     {
      Reset();
     }

   void Reset()
     {
      now         = 0;
      symbol      = "";
      timeframe   = TF_CURRENT;
      run_id      = "";
      initialized = false;
     }
  };

inline void Kernel_ApplyAssetClassProfile(KernelConfig &cfg)
  {
   if(cfg.asset_class == AC_Futures || cfg.asset_class == AC_Stocks)
     {
      if(cfg.distance_unit == DU_Auto)
         cfg.distance_unit = DU_Ticks;
      cfg.portfolio_allow_hedging         = false;
      cfg.enforce_single_strategy_netting = true;
      cfg.require_integer_volume          = true;
     }
   else if(cfg.asset_class == AC_Forex)
     {
      if(cfg.distance_unit == DU_Auto)
         cfg.distance_unit = DU_Points;
     }

   cfg.market_cfg.distance_unit          = cfg.distance_unit;
   cfg.exec_pol.distance_unit            = cfg.distance_unit;
   cfg.pm_cfg.trail.distance_unit        = cfg.distance_unit;
   cfg.pm_cfg.allow_hedging              = cfg.portfolio_allow_hedging;
   cfg.state_cfg.day_rollover_offset_min = cfg.market_cfg.session_tz_offset_min;
  }

#endif // KERNEL_TYPES_MQH
