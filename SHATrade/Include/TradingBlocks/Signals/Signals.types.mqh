//+------------------------------------------------------------------+
//| Signals.types.mqh                                                |
//| Signal DTOs and plug-and-play entry/exit block interfaces        |
//+------------------------------------------------------------------+
#ifndef SIGNALS_TYPES_MQH
#define SIGNALS_TYPES_MQH

#include "../MarketPlatform/Market.types.mqh"

enum EntrySide
  {
   ES_None  = 0,
   ES_Long  = 1,
   ES_Short = 2
  };

enum ExitReason
  {
   XR_None             = 0,
   XR_Stop             = 1,
   XR_TakeProfit       = 2,
   XR_Trailing         = 3,
   XR_Time             = 4,
   XR_Reverse          = 5,
   XR_Manual           = 6,
   XR_Kill             = 7,
   XR_DailyDD          = 8,
   XR_ErrorStorm       = 9,
   XR_SessionEnd       = 10,
   XR_BracketEmergency = 11
  };

struct EntrySignal
  {
   string          symbol;
   EntrySide       side;
   ENUM_ORDER_TYPE order_type;
   double          entry_price_hint;
   double          sl_price_hint;
   double          tp_price_hint;
   int             strength_0_100;
   int             ttl_sec;
   string          strategy_tag;

   EntrySignal()
     {
      Reset();
     }

   void Reset()
     {
      symbol           = "";
      side             = ES_None;
      order_type       = ORDER_TYPE_BUY;
      entry_price_hint = 0.0;
      sl_price_hint    = 0.0;
      tp_price_hint    = 0.0;
      strength_0_100   = 0;
      ttl_sec          = 0;
      strategy_tag     = "";
     }
  };

struct ExitAdvice
  {
   bool       exit_now;
   ExitReason reason;
   double     new_sl;
   double     new_tp;
   EntrySide  reverse_side;
   double     reverse_sl_hint;
   double     reverse_tp_hint;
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
      new_sl           = 0.0;
      new_tp           = 0.0;
      reverse_side     = ES_None;
      reverse_sl_hint  = 0.0;
      reverse_tp_hint  = 0.0;
      reverse_strength = 0;
      strategy_tag     = "";
     }
  };

struct PositionContext
  {
   ulong    ticket;
   string   symbol;
   bool     is_long;
   double   volume;
   double   open_price;
   double   sl;
   double   tp;
   datetime open_time;
   ulong    magic;

   PositionContext()
     : ticket(0),
       symbol(""),
       is_long(true),
       volume(0.0),
       open_price(0.0),
       sl(0.0),
       tp(0.0),
       open_time(0),
       magic(0)
     {
     }
  };

// Plug-and-play entry signal interface (MQL5 interface methods are implicitly public & pure virtual).
interface IEntrySignalBlock
  {
   string Name();
   int    RequiredBars();
   bool   Evaluate(const string symbol,
                   const ENUM_TIMEFRAMES tf,
                   const MarketSnapshot &mkt,
                   const MqlRates &rates[],
                   EntrySignal &out_sig);
  };

// Plug-and-play exit signal interface.
interface IExitSignalBlock
  {
   string Name();
   int    RequiredBars();
   bool   Evaluate(const PositionContext &pos,
                   const ENUM_TIMEFRAMES tf,
                   const MarketSnapshot &mkt,
                   const MqlRates &rates[],
                   ExitAdvice &out_adv);
  };

#endif // SIGNALS_TYPES_MQH
