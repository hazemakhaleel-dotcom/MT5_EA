//+------------------------------------------------------------------+
//| Risk.types.mqh                                                   |
//| Risk context, order candidate, sizing decision, and intent DTOs  |
//+------------------------------------------------------------------+
#ifndef RISK_TYPES_MQH
#define RISK_TYPES_MQH

#include "../Signals/Signals.types.mqh"
#include "../Shared/TSB.ids.mqh"

struct RiskContext
  {
   double equity;
   double margin_free;
   double risk_per_trade;
   double min_rr;
   double min_stop_pts;
   double max_margin_usage_pct;

   RiskContext()
     : equity(0.0),
       margin_free(0.0),
       risk_per_trade(1.0),
       min_rr(1.5),
       min_stop_pts(10.0),
       max_margin_usage_pct(50.0)
     {
     }
  };

struct OrderCandidate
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

   OrderCandidate()
     : symbol(""),
       side(ES_None),
       order_type(ORDER_TYPE_BUY),
       entry_price(0.0),
       sl_price(0.0),
       tp_price(0.0),
       strength_0_100(0),
       ttl_sec(0),
       strategy_tag("")
     {
     }
  };

struct SizingDecision
  {
   RetInfo ret;
   double  lots;
   double  sl_price;
   double  tp_price;
   double  risk_r;

   SizingDecision()
     : ret(),
       lots(0.0),
       sl_price(0.0),
       tp_price(0.0),
       risk_r(0.0)
     {
     }
  };

struct OrderIntent
  {
   OrderCandidate cand;
   SizingDecision sizing;
   ulong          magic;
   string         comment;

   OrderIntent()
     : cand(),
       sizing(),
       magic(0),
       comment("")
     {
     }
  };

#endif // RISK_TYPES_MQH
