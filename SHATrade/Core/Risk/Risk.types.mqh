//+------------------------------------------------------------------+
//| Risk.types.mqh                                                   |
//| Risk context, sizing decision, and order intent DTOs             |
//+------------------------------------------------------------------+
#ifndef RISK_TYPES_MQH
#define RISK_TYPES_MQH

#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.types.mqh"

struct RiskContext
  {
   double           equity;
   double           margin_free;
   double           risk_per_trade;
   double           min_rr;
   double           min_stop_pts;
   double           max_margin_usage_pct;
   DistanceUnitMode distance_unit;
   double           max_volume_cap;
   bool             require_integer_volume;
   double           round_turn_cost_per_lot;

   RiskContext()
     {
      Reset();
     }

   void Reset()
     {
      equity                  = 0.0;
      margin_free             = 0.0;
      risk_per_trade          = 1.0;
      min_rr                  = 1.5;
      min_stop_pts            = 10.0;
      max_margin_usage_pct    = 50.0;
      distance_unit           = DU_Auto;
      max_volume_cap          = 0.0;
      require_integer_volume  = false;
      round_turn_cost_per_lot = 0.0;
     }
  };

struct SizingDecision
  {
   RetInfo ret;
   double  lots;
   double  sl_price;
   double  tp_price;
   double  rr;
   double  risk_amount;

   SizingDecision()
     {
      Reset();
     }

   void Reset()
     {
      ret.Reset();
      lots        = 0.0;
      sl_price    = 0.0;
      tp_price    = 0.0;
      rr          = 0.0;
      risk_amount = 0.0;
     }
  };

struct OrderIntent
  {
   EntrySignal    sig;
   SizingDecision sizing;
   ulong          magic;
   string         comment;

   OrderIntent()
     {
      Reset();
     }

   void Reset()
     {
      sig.Reset();
      sizing.Reset();
      magic   = 0;
      comment = "";
     }
  };

#endif // RISK_TYPES_MQH
