//+------------------------------------------------------------------+
//| TSB.coordinator.mqh                                              |
//| Platform-neutral cross-chart account exposure coordinator port   |
//+------------------------------------------------------------------+
#ifndef TSB_COORDINATOR_MQH
#define TSB_COORDINATOR_MQH

#include "TSB.ids.mqh"

struct CoordExposure
  {
   string   slot_key;
   string   symbol;
   SectorId sector;
   int      usd_fx_dir;
   double   margin_usd;
   double   open_risk_usd;
   int      open_count;
   datetime updated_at;

   CoordExposure()
     {
      Reset();
     }

   void Reset()
     {
      slot_key      = "";
      symbol        = "";
      sector        = SEC_Other;
      usd_fx_dir    = 0;
      margin_usd    = 0.0;
      open_risk_usd = 0.0;
      open_count    = 0;
      updated_at    = 0;
     }
  };

struct CoordTotals
  {
   double total_margin_usd;
   double total_open_risk_usd;
   double usd_fx_long_risk_usd;
   double usd_fx_short_risk_usd;
   double ag_open_risk_usd;
   int    ag_open_count;

   CoordTotals()
     {
      Reset();
     }

   void Reset()
     {
      total_margin_usd      = 0.0;
      total_open_risk_usd   = 0.0;
      usd_fx_long_risk_usd  = 0.0;
      usd_fx_short_risk_usd = 0.0;
      ag_open_risk_usd      = 0.0;
      ag_open_count         = 0;
     }
  };

interface IAccountCoordinator
  {
   bool PublishSlot(const string account_id, const CoordExposure &slot);
   bool RemoveSlot(const string account_id, const string slot_key);
   bool ReadAccountTotals(const string account_id,
                          const string exclude_slot_key,
                          const datetime now,
                          const int ttl_sec,
                          CoordTotals &out_totals);
  };

static IAccountCoordinator *g_acct_coordinator = NULL;

inline void Coord_Set(IAccountCoordinator *coord)
  {
   g_acct_coordinator = coord;
  }

inline void Coord_Clear()
  {
   g_acct_coordinator = NULL;
  }

inline bool Coord_HasCoordinator()
  {
   return(g_acct_coordinator != NULL && CheckPointer(g_acct_coordinator) != POINTER_INVALID);
  }

inline bool Coord_Publish(const string account_id, const CoordExposure &slot)
  {
   if(!Coord_HasCoordinator() || slot.slot_key == "")
      return(false);
   return(g_acct_coordinator.PublishSlot(account_id, slot));
  }

inline bool Coord_Remove(const string account_id, const string slot_key)
  {
   if(!Coord_HasCoordinator() || slot_key == "")
      return(false);
   return(g_acct_coordinator.RemoveSlot(account_id, slot_key));
  }

inline bool Coord_ReadTotals(const string account_id,
                             const string exclude_slot_key,
                             const datetime now,
                             const int ttl_sec,
                             CoordTotals &out_totals)
  {
   out_totals.Reset();
   if(!Coord_HasCoordinator())
      return(false);
   return(g_acct_coordinator.ReadAccountTotals(account_id, exclude_slot_key, now, ttl_sec, out_totals));
  }

#endif // TSB_COORDINATOR_MQH
