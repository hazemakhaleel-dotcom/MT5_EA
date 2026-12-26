//+------------------------------------------------------------------+
//| TSB.types.mqh                                                    |
//| Platform-neutral universal domain enums and DTOs                 |
//+------------------------------------------------------------------+
#ifndef TSB_TYPES_MQH
#define TSB_TYPES_MQH

#include "TSB.ids.mqh"

// Platform-neutral timeframe enum (values match seconds; 0 = host chart default).
enum Timeframe
  {
   TF_INVALID = -1,
   TF_CURRENT = 0,
   TF_M1      = 60,
   TF_M2      = 120,
   TF_M3      = 180,
   TF_M4      = 240,
   TF_M5      = 300,
   TF_M6      = 360,
   TF_M10     = 600,
   TF_M12     = 720,
   TF_M15     = 900,
   TF_M20     = 1200,
   TF_M30     = 1800,
   TF_H1      = 3600,
   TF_H2      = 7200,
   TF_H3      = 10800,
   TF_H4      = 14400,
   TF_H6      = 21600,
   TF_H8      = 28800,
   TF_H12     = 43200,
   TF_D1      = 86400,
   TF_W1      = 604800,
   TF_MN1     = 2592000
  };

enum OrderKind
  {
   OK_Market    = 0,
   OK_Limit     = 1,
   OK_Stop      = 2,
   OK_StopLimit = 3
  };

enum FillPolicy
  {
   FP_FOK    = 0,
   FP_IOC    = 1,
   FP_RETURN = 2
  };

enum DealDirection
  {
   DEAL_DIR_IN     = 0,
   DEAL_DIR_OUT    = 1,
   DEAL_DIR_INOUT  = 2,
   DEAL_DIR_OUT_BY = 3
  };

enum TradeEventType
  {
   TE_None            = 0,
   TE_DealAdded       = 1,
   TE_OrderChanged    = 2,
   TE_PositionChanged = 3
  };

// Platform-neutral OHLCV bar (series ordered: index 0 = newest).
struct Bar
  {
   datetime time;
   double   open;
   double   high;
   double   low;
   double   close;
   long     volume;
   int      spread;

   Bar()
     {
      Reset();
     }

   void Reset()
     {
      time   = 0;
      open   = 0.0;
      high   = 0.0;
      low    = 0.0;
      close  = 0.0;
      volume = 0;
      spread = 0;
     }
  };

struct TradeEvent
  {
   TradeEventType type;
   ulong          deal_ticket;
   ulong          order_ticket;
   ulong          position_id;
   string         symbol;

   TradeEvent()
     {
      Reset();
     }

   void Reset()
     {
      type         = TE_None;
      deal_ticket  = 0;
      order_ticket = 0;
      position_id  = 0;
      symbol       = "";
     }
  };

struct SymbolMeta
  {
   string symbol;
   int    digits;
   double point;
   double tick_size;
   double tick_value;
   double tick_value_loss;
   double contract_size;
   double lot_step;
   double min_lot;
   double max_lot;
   int      stop_level_pts;
   int      freeze_level_pts;
   bool     trading_allowed;
   datetime expiration_time;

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
      trading_allowed  = false;
      expiration_time  = 0;
     }
  };

struct TickInfo
  {
   datetime time;
   double   bid;
   double   ask;
   double   last;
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
      last       = 0.0;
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
   double            last;
   double            spread_pts;
   double            spread_units;
   bool              broker_session_open;
   bool              broker_session_known;
   bool              session_open;
   bool              entry_window_open;
   bool              flatten_window_active;
   bool              contract_expiring;
   bool              expiry_flatten_active;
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
      symbol                = "";
      time                  = 0;
      bid                   = 0.0;
      ask                   = 0.0;
      last                  = 0.0;
      spread_pts            = 0.0;
      spread_units          = 0.0;
      broker_session_open   = false;
      broker_session_known  = false;
      session_open          = false;
      entry_window_open     = false;
      flatten_window_active = false;
      contract_expiring     = false;
      expiry_flatten_active = false;
      data_valid            = false;
      latency_ms            = 0;
      account_mode          = AM_Netting;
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
   XR_BracketEmergency = 9,
   XR_ContractExpiry   = 10
  };

// Unified entry signal / order candidate DTO.
struct EntrySignal
  {
   string    symbol;
   EntrySide side;
   OrderKind order_kind;
   double    entry_price;
   double    sl_price;
   double    tp_price;
   int       strength_0_100;
   int       ttl_sec;
   string    strategy_tag;
   ulong     magic;

   EntrySignal()
     {
      Reset();
     }

   void Reset()
     {
      symbol         = "";
      side           = ES_None;
      order_kind     = OK_Market;
      entry_price    = 0.0;
      sl_price       = 0.0;
      tp_price       = 0.0;
      strength_0_100 = 0;
      ttl_sec        = 0;
      strategy_tag   = "";
      magic          = 0;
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
   ulong      magic;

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
      magic            = 0;
     }
  };

// Unified position DTO across Adapter, OMS, PositionManager, and Strategies.
struct PositionInfo
  {
   ulong    ticket;
   ulong    position_id;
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
   double   tp_at_defer;
   datetime defer_created_time;
   int      bracket_rearm_failures;
   datetime last_rearm_time;
   ulong    last_rearm_ms;

   PositionInfo()
     {
      Reset();
     }

   void Reset()
     {
      ticket                 = 0;
      position_id            = 0;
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
      tp_at_defer            = 0.0;
      defer_created_time     = 0;
      bracket_rearm_failures = 0;
      last_rearm_time        = 0;
      last_rearm_ms          = 0;
     }
  };

// Unified pending order DTO across Adapter, OMS, Portfolio, and PositionManager.
struct OrderInfo
  {
   ulong     ticket;
   string    symbol;
   EntrySide side;
   OrderKind kind;
   double    volume;
   double    price_open;
   double    sl;
   double    tp;
   datetime  setup_time;
   datetime  expiration;
   ulong     magic;
   string    comment;

   OrderInfo()
     {
      Reset();
     }

   void Reset()
     {
      ticket     = 0;
      symbol     = "";
      side       = ES_None;
      kind       = OK_Limit;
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
