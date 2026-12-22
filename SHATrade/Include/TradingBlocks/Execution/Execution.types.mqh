//+------------------------------------------------------------------+
//| Execution.types.mqh                                              |
//| Execution policy, request, report, snapshot, and reconcile DTOs  |
//+------------------------------------------------------------------+
#ifndef EXECUTION_TYPES_MQH
#define EXECUTION_TYPES_MQH

#include "../Risk/Risk.types.mqh"
#include "../Shared/TSB.ids.mqh"

enum BracketStatus
  {
   BRK_NONE     = 0,
   BRK_OK       = 1,
   BRK_DEFERRED = 2,
   BRK_FAILED   = 3
  };

struct ExecPolicy
  {
   int                     deviation_pts;
   double                  max_spread_pts;
   ENUM_ORDER_TYPE_FILLING filling;
   bool                    auto_filling;
   int                     max_retries;
   int                     retry_backoff_ms;
   int                     fill_poll_ms;

   ExecPolicy()
     : deviation_pts(10),
       max_spread_pts(30.0),
       filling(ORDER_FILLING_FOK),
       auto_filling(true),
       max_retries(3),
       retry_backoff_ms(200),
       fill_poll_ms(2000)
     {
     }
  };

struct ExecRequest
  {
   OrderCandidate cand;
   double         lots;
   double         price;
   double         sl;
   double         tp;
   ulong          magic;
   string         comment;
   datetime       expiration;

   ExecRequest()
     : cand(),
       lots(0.0),
       price(0.0),
       sl(0.0),
       tp(0.0),
       magic(0),
       comment(""),
       expiration(0)
     {
     }
  };

struct ExecReport
  {
   RetInfo       ret;
   BracketStatus bracket_status;
   ulong         deal_ticket;
   ulong         order_ticket;
   ulong         position_ticket;
   double        price_filled;
   double        volume_filled;
   int           attempts;

   ExecReport()
     : ret(),
       bracket_status(BRK_NONE),
       deal_ticket(0),
       order_ticket(0),
       position_ticket(0),
       price_filled(0.0),
       volume_filled(0.0),
       attempts(0)
     {
     }
  };

struct PositionSnapshot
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

   PositionSnapshot()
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
       comment(""),
       bracket_deferred(false),
       desired_sl(0.0),
       desired_tp(0.0),
       bracket_rearm_failures(0)
     {
     }
  };

struct OrderSnapshot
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

   OrderSnapshot()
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

struct ReconcileReport
  {
   int    open_positions;
   int    open_orders;
   int    adopted;
   int    purged;
   int    sltp_synced;
   int    mismatches;
   int    error_count;
   bool   healed;
   string notes;

   ReconcileReport()
     : open_positions(0),
       open_orders(0),
       adopted(0),
       purged(0),
       sltp_synced(0),
       mismatches(0),
       error_count(0),
       healed(true),
       notes("")
     {
     }
  };

#endif // EXECUTION_TYPES_MQH
