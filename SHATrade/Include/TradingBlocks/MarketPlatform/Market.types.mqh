//+------------------------------------------------------------------+
//| Market.types.mqh                                                 |
//| Normalized read-only market snapshot DTO                         |
//+------------------------------------------------------------------+
#ifndef MARKET_TYPES_MQH
#define MARKET_TYPES_MQH

#include "../Adapter/Adapter.types.mqh"

struct MarketSnapshot
  {
   string            symbol;
   datetime          time;
   double            bid;
   double            ask;
   double            spread_pts;
   bool              session_open;
   bool              data_valid;
   ulong             latency_ms;
   AccountMarginMode account_mode;
   SymbolMeta        meta;

   MarketSnapshot()
     : symbol(""),
       time(0),
       bid(0.0),
       ask(0.0),
       spread_pts(0.0),
       session_open(false),
       data_valid(false),
       latency_ms(0),
       account_mode(AM_Netting),
       meta()
     {
     }
  };

#endif // MARKET_TYPES_MQH
