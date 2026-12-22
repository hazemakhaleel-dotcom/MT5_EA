//+------------------------------------------------------------------+
//| Adapter.types.mqh                                                |
//| Normalized platform/broker DTOs exposed by Adapter layer         |
//+------------------------------------------------------------------+
#ifndef ADAPTER_TYPES_MQH
#define ADAPTER_TYPES_MQH

#include "../Shared/TSB.ids.mqh"

struct SymbolMeta
  {
   string                      symbol;
   int                         digits;
   double                      point;
   double                      tick_size;
   double                      tick_value;
   double                      tick_value_loss;
   double                      tick_value_profit;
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
     : symbol(""),
       digits(0),
       point(0.0),
       tick_size(0.0),
       tick_value(0.0),
       tick_value_loss(0.0),
       tick_value_profit(0.0),
       contract_size(0.0),
       lot_step(0.0),
       min_lot(0.0),
       max_lot(0.0),
       stop_level_pts(0),
       freeze_level_pts(0),
       filling_modes(0),
       exec_mode(SYMBOL_TRADE_EXECUTION_MARKET),
       trade_mode(SYMBOL_TRADE_MODE_DISABLED),
       trading_allowed(false)
     {
     }
  };

struct TickInfo
  {
   datetime time;
   ulong    time_msc;
   double   bid;
   double   ask;
   double   last;
   ulong    latency_ms;
   bool     valid;

   TickInfo()
     : time(0),
       time_msc(0),
       bid(0.0),
       ask(0.0),
       last(0.0),
       latency_ms(0),
       valid(false)
     {
     }
  };

struct SendRequest
  {
   string                  symbol;
   ENUM_ORDER_TYPE         type;
   double                  volume;
   double                  price;
   double                  sl;
   double                  tp;
   int                     deviation;
   ulong                   magic;
   string                  comment;
   ENUM_ORDER_TYPE_FILLING filling;
   bool                    auto_filling;
   datetime                expiration;

   SendRequest()
     : symbol(""),
       type(ORDER_TYPE_BUY),
       volume(0.0),
       price(0.0),
       sl(0.0),
       tp(0.0),
       deviation(10),
       magic(0),
       comment(""),
       filling(ORDER_FILLING_FOK),
       auto_filling(true),
       expiration(0)
     {
     }
  };

struct SendResult
  {
   RetInfo ret;
   ulong   order_ticket;
   ulong   deal_ticket;
   ulong   position_ticket;
   double  price_filled;
   double  volume_filled;
   uint    raw_retcode;

   SendResult()
     : ret(),
       order_ticket(0),
       deal_ticket(0),
       position_ticket(0),
       price_filled(0.0),
       volume_filled(0.0),
       raw_retcode(0)
     {
     }
  };

struct BrokerPosition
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

   BrokerPosition()
     : ticket(0),
       symbol(""),
       is_long(true),
       volume(0.0),
       open_price(0.0),
       sl(0.0),
       tp(0.0),
       profit(0.0),
       swap(0.0),
       open_time(0),
       magic(0),
       comment("")
     {
     }
  };

struct BrokerOrder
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

   BrokerOrder()
     : ticket(0),
       symbol(""),
       type(ORDER_TYPE_BUY_LIMIT),
       volume(0.0),
       price_open(0.0),
       sl(0.0),
       tp(0.0),
       setup_time(0),
       expiration(0),
       magic(0),
       comment("")
     {
     }
  };

struct DealInfo
  {
   ulong           deal_ticket;
   ulong           order_ticket;
   ulong           position_id;
   string          symbol;
   ENUM_DEAL_ENTRY entry;
   double          volume;
   double          price;
   double          profit;
   double          swap;
   double          commission;
   double          fee;
   ulong           magic;
   datetime        time;

   DealInfo()
     : deal_ticket(0),
       order_ticket(0),
       position_id(0),
       symbol(""),
       entry(DEAL_ENTRY_IN),
       volume(0.0),
       price(0.0),
       profit(0.0),
       swap(0.0),
       commission(0.0),
       fee(0.0),
       magic(0),
       time(0)
     {
     }
  };

#endif // ADAPTER_TYPES_MQH
