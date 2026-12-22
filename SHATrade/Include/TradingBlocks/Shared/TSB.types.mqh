//+------------------------------------------------------------------+
//| TSB.types.mqh                                                    |
//| Collapsed universal domain DTOs shared cleanly across all layers |
//+------------------------------------------------------------------+
#ifndef TSB_TYPES_MQH
#define TSB_TYPES_MQH

#include "TSB.ids.mqh"

struct SymbolMeta
  {
   string                      symbol;
   int                         digits;
   double                      point;
   double                      tick_size;
   double                      tick_value;
   double                      tick_value_loss;
   double                      contract_size;
   double                      lot_step;
   double                      min_lot;
   double                      max_lot;
   int                         stop_level_pts;
   int                         freeze_level_pts;
   long                        filling_modes;
   ENUM_SYMBOL_TRADE_EXECUTION exec_mode;
   ENUM_SYMBOL_TRADE_MODE      trade_mode;
   bool                        trading_allowed;

   SymbolMeta()
     {
      Reset();
     }

   void Reset()
     {
      symbol           = "";
      digits           = 0;
      point            = 0.0;
      tick_size        = 0.0;
      tick_value       = 0.0;
      tick_value_loss  = 0.0;
      contract_size    = 0.0;
      lot_step         = 0.0;
      min_lot          = 0.0;
      max_lot          = 0.0;
      stop_level_pts   = 0;
      freeze_level_pts = 0;
      filling_modes    = 0;
      exec_mode        = SYMBOL_TRADE_EXECUTION_MARKET;
      trade_mode       = SYMBOL_TRADE_MODE_DISABLED;
      trading_allowed  = false;
     }
  };

struct TickInfo
  {
   datetime time;
   double   bid;
   double   ask;
   ulong    latency_ms;
   bool     valid;

   TickInfo()
     {
      Reset();
     }

   void Reset()
     {
      time       = 0;
      bid        = 0.0;
      ask        = 0.0;
      latency_ms = 0;
      valid      = false;
     }
  };

struct MarketSnapshot
  {
   string            symbol;
   datetime          time;
   double            bid;
   double            ask;
   double            spread_pts;
   bool              broker_session_open;
   bool              session_open;
   bool              data_valid;
   ulong             latency_ms;
   AccountMarginMode account_mode;
   SymbolMeta        meta;

   MarketSnapshot()
     {
      Reset();
     }

   void Reset()
     {
      symbol              = "";
      time                = 0;
      bid                 = 0.0;
      ask                 = 0.0;
      spread_pts          = 0.0;
      broker_session_open = false;
      session_open        = false;
      data_valid          = false;
      latency_ms          = 0;
      account_mode        = AM_Netting;
      meta.Reset();
     }
  };

enum EntrySide
  {
   ES_None  = 0,
   ES_Long  = 1,
   ES_Short = 2
  };

enum ExitReason
  {
   XR_None             = 0,
   XR_Signal           = 1,
   XR_Stop             = 2,
   XR_Time             = 3,
   XR_Reverse          = 4,
   XR_Kill             = 5,
   XR_DailyDD          = 6,
   XR_ErrorStorm       = 7,
   XR_SessionEnd       = 8,
   XR_BracketEmergency = 9
  };

// Unified entry signal / order candidate DTO (eliminates EntrySignal -> OrderCandidate copy).
struct EntrySignal
  {
   string          symbol;
   EntrySide       side;
   ENUM_ORDER_TYPE order_type;
   double          entry_price;
   double          sl_price;
   double          tp_price;
   int             strength_0_100;
   int             ttl_sec;
   string          strategy_tag;

   EntrySignal()
     {
      Reset();
     }

   void Reset()
     {
      symbol         = "";
      side           = ES_None;
      order_type     = ORDER_TYPE_BUY;
      entry_price    = 0.0;
      sl_price       = 0.0;
      tp_price       = 0.0;
      strength_0_100 = 0;
      ttl_sec        = 0;
      strategy_tag   = "";
     }
  };

// Exit advice uses positive SL/TP distances for reversals so post-close fills align to fresh quotes.
struct ExitAdvice
  {
   bool       exit_now;
   ExitReason reason;
   EntrySide  reverse_side;
   double     reverse_sl_dist;
   double     reverse_tp_dist;
   int        reverse_strength;
   string     strategy_tag;

   ExitAdvice()
     {
      Reset();
     }

   void Reset()
     {
      exit_now         = false;
      reason           = XR_None;
      reverse_side     = ES_None;
      reverse_sl_dist  = 0.0;
      reverse_tp_dist  = 0.0;
      reverse_strength = 0;
      strategy_tag     = "";
     }
  };

// Unified position DTO across Adapter, OMS, PositionManager, and Signals.
struct PositionInfo
  {
   ulong    ticket;
   string   symbol;
   bool     is_long;
   double   volume;
   double   open_price;
   double   sl;
   double   tp;
   double   profit;
   double   swap;
   datetime open_time;
   ulong    magic;
   string   comment;
   bool     bracket_deferred;
   double   desired_sl;
   double   desired_tp;
   int      bracket_rearm_failures;
   datetime last_rearm_time;

   PositionInfo()
     {
      Reset();
     }

   void Reset()
     {
      ticket                 = 0;
      symbol                 = "";
      is_long                = true;
      volume                 = 0.0;
      open_price             = 0.0;
      sl                     = 0.0;
      tp                     = 0.0;
      profit                 = 0.0;
      swap                   = 0.0;
      open_time              = 0;
      magic                  = 0;
      comment                = "";
      bracket_deferred       = false;
      desired_sl             = 0.0;
      desired_tp             = 0.0;
      bracket_rearm_failures = 0;
      last_rearm_time        = 0;
     }
  };

// Unified pending order DTO across Adapter, OMS, Portfolio, and PositionManager.
struct OrderInfo
  {
   ulong           ticket;
   string          symbol;
   ENUM_ORDER_TYPE type;
   double          volume;
   double          price_open;
   double          sl;
   double          tp;
   datetime        setup_time;
   datetime        expiration;
   ulong           magic;
   string          comment;

   OrderInfo()
     {
      Reset();
     }

   void Reset()
     {
      ticket     = 0;
      symbol     = "";
      type       = ORDER_TYPE_BUY_LIMIT;
      volume     = 0.0;
      price_open = 0.0;
      sl         = 0.0;
      tp         = 0.0;
      setup_time = 0;
      expiration = 0;
      magic      = 0;
      comment    = "";
     }
  };

#endif // TSB_TYPES_MQH
