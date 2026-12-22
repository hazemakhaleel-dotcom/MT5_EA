//+------------------------------------------------------------------+
//| Adapter.types.mqh                                                |
//| Adapter-specific send/deal DTOs (shared DTOs live in TSB.types)  |
//+------------------------------------------------------------------+
#ifndef ADAPTER_TYPES_MQH
#define ADAPTER_TYPES_MQH

#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.types.mqh"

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
     {
      Reset();
     }

   void Reset()
     {
      symbol       = "";
      type         = ORDER_TYPE_BUY;
      volume       = 0.0;
      price        = 0.0;
      sl           = 0.0;
      tp           = 0.0;
      deviation    = 10;
      magic        = 0;
      comment      = "";
      filling      = ORDER_FILLING_FOK;
      auto_filling = true;
      expiration   = 0;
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
     {
      Reset();
     }

   void Reset()
     {
      ret.Reset();
      order_ticket    = 0;
      deal_ticket     = 0;
      position_ticket = 0;
      price_filled    = 0.0;
      volume_filled   = 0.0;
      raw_retcode     = 0;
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
     {
      Reset();
     }

   void Reset()
     {
      deal_ticket  = 0;
      order_ticket = 0;
      position_id  = 0;
      symbol       = "";
      entry        = DEAL_ENTRY_IN;
      volume       = 0.0;
      price        = 0.0;
      profit       = 0.0;
      swap         = 0.0;
      commission   = 0.0;
      fee          = 0.0;
      magic        = 0;
      time         = 0;
     }
  };

#endif // ADAPTER_TYPES_MQH
