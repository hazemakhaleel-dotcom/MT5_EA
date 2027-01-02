//+------------------------------------------------------------------+
//| S6B.Types.mqh                                                    |
//| Bucket 1 contracts, DTOs & swappable interfaces for 6-Block EA   |
//+------------------------------------------------------------------+
#ifndef STRATEGY_S6B_TYPES_MQH
#define STRATEGY_S6B_TYPES_MQH

#include "../../Core/Shared/TSB.types.mqh"
#include "../../Core/Signals/Signals.types.mqh"

enum S6BLane
  {
   S6B_LANE_SLOW = 0,
   S6B_LANE_FAST = 1
  };

enum S6BWeatherState
  {
   S6B_W_INVALID     = 0,
   S6B_W_TREND_UP    = 1,
   S6B_W_TREND_DOWN  = 2,
   S6B_W_CALM_BOX    = 3,
   S6B_W_NEUTRAL_BUF = 4,
   S6B_W_HURRICANE   = 5
  };

enum S6BWeatherMode
  {
   S6B_WM_TREND_DIR_ONLY  = 0,
   S6B_WM_CHOP_ONLY       = 1,
   S6B_WM_BYPASS_CALENDAR = 2,
   S6B_WM_HURRICANE_ONLY  = 3,
   S6B_WM_NONE            = 4
  };

enum S6BDirMask
  {
   S6B_DIR_BOTH       = 0,
   S6B_DIR_LONG_ONLY  = 1,
   S6B_DIR_SHORT_ONLY = 2
  };

enum S6BEdgeId
  {
   S6B_EDGE_DONCHIAN     = 0,
   S6B_EDGE_TRENDLINE    = 1,
   S6B_EDGE_KELTNER_SNAP = 2,
   S6B_EDGE_RANGE_FADE   = 3,
   S6B_EDGE_CALENDAR_TOM = 4,
   S6B_EDGE_RTH_OPEN     = 5,
   S6B_EDGE_TEMPLATE     = 6
  };

// Block 1: The Playground (Symbol Profile Card)
struct S6BProfile
  {
   S6BLane    lane;
   S6BDirMask allowed_dirs;
   Timeframe  anchor_tf;
   int        anchor_sma_period;
   double     chop_trend_max;
   double     chop_side_min;
   double     storm_atr_mult;
   double     storm_bar_mult;
   int        tz_offset_min;
   int        session_start_hm;
   int        session_end_hm;
   int        fast_flatten_hm;
   double     sl_atr_mult;
   double     tp_atr_mult;
   int        donchian_lookback;
   double     keltner_mult;
   double     break_buf_atr;
   double     min_rel_vol;
   double     clv_threshold;
   double     rth_impulse_k;
   int        tom_long_rem_wd;
   int        tom_short_in_wd;
   int        tom_short_out_wd;
   int        early_cut_bars;
   double     early_cut_r;
   int        max_hold_bars;
   bool       first_profit_exit;
   bool       use_pullback_limit;
   double     limit_offset_atr;
   int        limit_ttl_sec;
   bool       one_shot_per_day;
   bool       respect_weather;
   bool       respect_hurricane;
   bool       use_anchor_fetch;
   int        min_strength;

   S6BProfile()
     {
      Reset();
     }

   void Reset()
     {
      lane               = S6B_LANE_SLOW;
      allowed_dirs       = S6B_DIR_BOTH;
      anchor_tf          = TF_D1;
      anchor_sma_period  = 200;
      chop_trend_max     = 52.0;
      chop_side_min      = 55.0;
      storm_atr_mult     = 2.5;
      storm_bar_mult     = 3.5;
      tz_offset_min      = -360;
      session_start_hm   = 100;
      session_end_hm     = 1400;
      fast_flatten_hm    = 1255;
      sl_atr_mult        = 2.0;
      tp_atr_mult        = 0.0;
      donchian_lookback  = 55;
      keltner_mult       = 1.5;
      break_buf_atr      = 0.25;
      min_rel_vol        = 1.2;
      clv_threshold      = 0.2;
      rth_impulse_k      = 1.0;
      tom_long_rem_wd    = 5;
      tom_short_in_wd    = 1;
      tom_short_out_wd   = 5;
      early_cut_bars     = 0;
      early_cut_r        = -0.45;
      max_hold_bars      = 0;
      first_profit_exit  = false;
      use_pullback_limit = false;
      limit_offset_atr   = 0.25;
      limit_ttl_sec      = 14400;
      one_shot_per_day   = false;
      respect_weather    = true;
      respect_hurricane  = true;
      use_anchor_fetch   = false;
      min_strength       = 70;
     }
  };

// Block 2 output
struct S6BWeatherInfo
  {
   S6BWeatherState state;
   int             dir_bias;
   bool            hurricane;
   double          anchor_close;
   double          anchor_sma;
   double          anchor_chop;
   double          anchor_atr;

   S6BWeatherInfo()
     {
      Reset();
     }

   void Reset()
     {
      state        = S6B_W_INVALID;
      dir_bias     = 0;
      hurricane    = false;
      anchor_close = 0.0;
      anchor_sma   = 0.0;
      anchor_chop  = 0.0;
      anchor_atr   = 0.0;
     }
  };

// Block 3 output
struct S6BSetup
  {
   bool           valid;
   EntrySide      side;
   S6BWeatherMode weather_mode;
   double         sl_dist;
   double         tp_dist;
   int            strength_0_100;
   string         edge_tag;

   S6BSetup()
     {
      Reset();
     }

   void Reset()
     {
      valid          = false;
      side           = ES_None;
      weather_mode   = S6B_WM_TREND_DIR_ONLY;
      sl_dist        = 0.0;
      tp_dist        = 0.0;
      strength_0_100 = 0;
      edge_tag       = "";
     }
  };

// Block 4 config
struct S6BTriggerConfig
  {
   bool   respect_weather;
   bool   respect_hurricane;
   bool   one_shot_per_day;
   bool   use_pullback_limit;
   double limit_offset_atr;
   int    limit_ttl_sec;

   S6BTriggerConfig()
     {
      Reset();
     }

   void Reset()
     {
      respect_weather    = true;
      respect_hurricane  = true;
      one_shot_per_day   = false;
      use_pullback_limit = false;
      limit_offset_atr   = 0.25;
      limit_ttl_sec      = 14400;
     }
  };

// Block 5 config
struct S6BExitConfig
  {
   S6BLane lane;
   int     tz_offset_min;
   int     fast_flatten_hm;
   int     early_cut_bars;
   double  early_cut_r;
   int     max_hold_bars;
   bool    first_profit_exit;

   S6BExitConfig()
     {
      Reset();
     }

   void Reset()
     {
      lane              = S6B_LANE_SLOW;
      tz_offset_min     = -360;
      fast_flatten_hm   = 1255;
      early_cut_bars    = 0;
      early_cut_r       = -0.45;
      max_hold_bars     = 0;
      first_profit_exit = false;
     }
  };

// Swappable Block 2 interface: Weather Report
interface IS6BWeather
  {
   string Name();
   int    RequiredBars();
   void   Reset();
   bool   Classify(const string symbol,
                   const Timeframe tf,
                   const MarketSnapshot &mkt,
                   const Bar &bars[],
                   const S6BProfile &profile,
                   S6BWeatherInfo &out_weather);
  };

// Swappable Block 3 interface: Edge Module
interface IS6BEdge
  {
   string         Name();
   int            RequiredBars();
   void           Reset();
   S6BWeatherMode WeatherMode();
   bool           EvaluateSetup(const string symbol,
                                const Timeframe tf,
                                const MarketSnapshot &mkt,
                                const Bar &bars[],
                                const S6BProfile &profile,
                                const S6BWeatherInfo &weather,
                                S6BSetup &out_setup);
   bool           EvaluateEdgeExit(const PositionInfo &pos,
                                   const Timeframe tf,
                                   const MarketSnapshot &mkt,
                                   const Bar &bars[],
                                   const S6BProfile &profile,
                                   ExitAdvice &out_adv);
  };

// Swappable Block 4 interface: Entry Trigger
interface IS6BTrigger
  {
   string Name();
   void   Reset();
   bool   BuildEntry(const string symbol,
                     const Timeframe tf,
                     const MarketSnapshot &mkt,
                     const Bar &bars[],
                     const S6BProfile &profile,
                     const S6BWeatherInfo &weather,
                     const S6BSetup &setup,
                     EntrySignal &out_sig);
  };

// Swappable Block 5 interface: Exit Engine
interface IS6BExitEngine
  {
   string Name();
   int    RequiredBars();
   void   Reset();
   bool   EvaluateExit(const PositionInfo &pos,
                       const Timeframe tf,
                       const MarketSnapshot &mkt,
                       const Bar &bars[],
                       const S6BProfile &profile,
                       IS6BEdge *edge_blk,
                       ExitAdvice &out_adv);
  };

#endif // STRATEGY_S6B_TYPES_MQH
