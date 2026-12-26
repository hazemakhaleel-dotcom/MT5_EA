//+------------------------------------------------------------------+
//| Execution.types.mqh                                              |
//| Execution policy, request, report, reconcile, and deferred DTOs  |
//+------------------------------------------------------------------+
#ifndef EXECUTION_TYPES_MQH
#define EXECUTION_TYPES_MQH

#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.types.mqh"

enum BracketStatus
  {
   BRK_NONE     = 0,
   BRK_OK       = 1,
   BRK_DEFERRED = 2,
   BRK_FAILED   = 3
  };

enum BracketCheckResult
  {
   BRK_CHK_OK      = 0,
   BRK_CHK_DEFER   = 1,
   BRK_CHK_INVALID = 2
  };

struct ExecPolicy
  {
   int              deviation_pts;
   double           max_spread_pts;
   DistanceUnitMode distance_unit;
   FillPolicy       filling;
   bool             auto_filling;
   int              max_retries;
   int              retry_backoff_ms;
   int              fill_poll_ms;
   bool             allow_deferred_sl;
   bool             non_blocking_poll;
   bool             allow_naked_entry;

   ExecPolicy()
     {
      Reset();
     }

   void Reset()
     {
      deviation_pts    = 10;
      max_spread_pts   = 30.0;
      distance_unit    = DU_Auto;
      filling          = FP_FOK;
      auto_filling     = true;
      max_retries      = 3;
      retry_backoff_ms = 200;
      fill_poll_ms      = 2000;
      allow_deferred_sl = false;
      non_blocking_poll = false;
      allow_naked_entry = false;
     }
  };

struct ExecRequest
  {
   EntrySignal sig;
   double      lots;
   double      price;
   double      sl;
   double      tp;
   ulong       magic;
   string      comment;
   datetime    expiration;

   ExecRequest()
     {
      Reset();
     }

   void Reset()
     {
      sig.Reset();
      lots       = 0.0;
      price      = 0.0;
      sl         = 0.0;
      tp         = 0.0;
      magic      = 0;
      comment    = "";
      expiration = 0;
     }
  };

struct ExecReport
  {
   RetInfo       ret;
   BracketStatus bracket_status;
   ulong         deal_ticket;
   ulong         order_ticket;
   ulong         position_ticket;
   double        expected_price;
   double        price_filled;
   double        slippage_price;
   double        slippage_units;
   double        volume_requested;
   double        volume_filled;
   bool          partial_fill;
   bool          unknown_outcome;
   int           raw_retcode;
   int           attempts;

   ExecReport()
     {
      Reset();
     }

   void Reset()
     {
      ret.Reset();
      bracket_status   = BRK_NONE;
      deal_ticket      = 0;
      order_ticket     = 0;
      position_ticket  = 0;
      expected_price   = 0.0;
      price_filled     = 0.0;
      slippage_price   = 0.0;
      slippage_units   = 0.0;
      volume_requested = 0.0;
      volume_filled    = 0.0;
      partial_fill     = false;
      unknown_outcome  = false;
      raw_retcode      = 0;
      attempts         = 0;
     }
  };

struct DeferredBracket
  {
   ulong    ticket;
   ulong    position_id;
   string   symbol;
   ulong    magic;
   bool     is_long;
   double   desired_sl;
   double   desired_tp;
   double   sl_at_defer;
   double   tp_at_defer;
   int      failures;
   int      prune_ticks;
   datetime created_time;
   datetime last_rearm_time;
   ulong    last_rearm_ms;

   DeferredBracket()
     {
      Reset();
     }

   void Reset()
     {
      ticket          = 0;
      position_id     = 0;
      symbol          = "";
      magic           = 0;
      is_long         = false;
      desired_sl      = 0.0;
      desired_tp      = 0.0;
      sl_at_defer     = 0.0;
      tp_at_defer     = 0.0;
      failures        = 0;
      prune_ticks     = 0;
      created_time    = 0;
      last_rearm_time = 0;
      last_rearm_ms   = 0;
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
   bool   healed;             // true when reconcile completed with zero unresolved errors (clean or auto-healed)
   bool   clean_sync;         // true only when healed AND adopted==0 && purged==0 && sltp_synced==0 (V464-15)
   bool   unresolved_expired; // true when a live unbracketed unresolved deferred entry hit the hard ceiling (V464-06)
   string notes;

   ReconcileReport()
     {
      Reset();
     }

   void Reset()
     {
      open_positions     = 0;
      open_orders        = 0;
      adopted            = 0;
      purged             = 0;
      sltp_synced        = 0;
      mismatches         = 0;
      error_count        = 0;
      healed             = false;
      clean_sync         = false;
      unresolved_expired = false;
      notes              = "";
     }
  };

// V464-16: Bounded ledger for ambiguous pending orders and partial-fill residuals.
struct PendingAsyncOrder
  {
   ulong    order_ticket;
   string   symbol;
   ulong    magic;
   bool     is_long;
   double   residual_vol;
   double   target_pos_vol;
   bool     target_is_reduction;
   datetime created_time;
   int      reconcile_ticks;

   PendingAsyncOrder()
     {
      Reset();
     }

   void Reset()
     {
      order_ticket    = 0;
      symbol          = "";
      magic           = 0;
      is_long         = false;
      residual_vol        = 0.0;
      target_pos_vol      = 0.0;
      target_is_reduction = false;
      created_time        = 0;
      reconcile_ticks = 0;
     }
  };

#endif // EXECUTION_TYPES_MQH
