//+------------------------------------------------------------------+
//| CoordinatorMT5.mqh                                               |
//| Bucket 2 MT5 GlobalVariable implementation of IAccountCoordinator|
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_COORDINATOR_MT5_MQH
#define PLATFORM_MT5_COORDINATOR_MT5_MQH

#include "../../Core/Shared/TSB.coordinator.mqh"
#include "../../Core/Shared/TSB.util.mqh"

// Encodes one chart's exposure into 6 GlobalVariables (skipped in Strategy Tester).
class CCoordinatorMT5 : public IAccountCoordinator
  {
private:
   string Hash8(const string s)
     {
      uint h = 2166136261U;
      const int n = StringLen(s);
      for(int i = 0; i < n; ++i)
         h = (h ^ (uint)(StringGetCharacter(s, i) & 0xFF)) * 16777619U;
      return(StringFormat("%08X", h));
     }

   string PrefixForAccount(const string account_id)
     {
      const string aid = (account_id != "" ? account_id : "DEFAULT");
      return("SHAC_" + Hash8(aid) + "_");
     }

   string SlotPrefix(const string account_id, const string slot_key)
     {
      return(PrefixForAccount(account_id) + Hash8(slot_key) + "_");
     }

   void SetTemp(const string name, const double val)
     {
      if(!GlobalVariableCheck(name))
         GlobalVariableTemp(name);
      GlobalVariableSet(name, val);
     }

public:
   CCoordinatorMT5() {}

   bool PublishSlot(const string account_id, const CoordExposure &slot)
     {
      if(MQLInfoInteger(MQL_TESTER) != 0 || slot.slot_key == "")
         return(true);
      const string pfx = SlotPrefix(account_id, slot.slot_key);
      SetTemp(pfx + "MG", slot.margin_usd);
      SetTemp(pfx + "RK", slot.open_risk_usd);
      SetTemp(pfx + "SC", (double)slot.sector);
      SetTemp(pfx + "FX", (double)slot.usd_fx_dir);
      SetTemp(pfx + "CN", (double)slot.open_count);
      SetTemp(pfx + "TS", (double)slot.updated_at);
      return(true);
     }

   bool RemoveSlot(const string account_id, const string slot_key)
     {
      if(MQLInfoInteger(MQL_TESTER) != 0 || slot_key == "")
         return(true);
      const string pfx = SlotPrefix(account_id, slot_key);
      GlobalVariableDel(pfx + "MG");
      GlobalVariableDel(pfx + "RK");
      GlobalVariableDel(pfx + "SC");
      GlobalVariableDel(pfx + "FX");
      GlobalVariableDel(pfx + "CN");
      GlobalVariableDel(pfx + "TS");
      return(true);
     }

   bool ReadAccountTotals(const string account_id,
                          const string exclude_slot_key,
                          const datetime now,
                          const int ttl_sec,
                          CoordTotals &out_totals)
     {
      out_totals.Reset();
      if(MQLInfoInteger(MQL_TESTER) != 0)
         return(true);
      const string acct_pfx = PrefixForAccount(account_id);
      const string excl_pfx = (exclude_slot_key != "" ? SlotPrefix(account_id, exclude_slot_key) : "");
      const int    plen     = StringLen(acct_pfx);

      for(int i = GlobalVariablesTotal() - 1; i >= 0; --i)
        {
         const string nm = GlobalVariableName(i);
         if(StringFind(nm, acct_pfx) != 0)
            continue;
         if(StringLen(nm) <= plen + 3 || StringSubstr(nm, StringLen(nm) - 3) != "_TS")
            continue;
         const string spfx = StringSubstr(nm, 0, StringLen(nm) - 2);
         if(excl_pfx != "" && spfx == excl_pfx)
            continue;
         const datetime ts = (datetime)GlobalVariableGet(nm);
         if(ttl_sec > 0 && now > 0 && (ts <= 0 || ((long)now - (long)ts) > (long)ttl_sec))
            continue;
         const double mg    = GlobalVariableGet(spfx + "MG");
         const double rk    = GlobalVariableGet(spfx + "RK");
         const int    sec   = (int)GlobalVariableGet(spfx + "SC");
         const int    fxdir = (int)GlobalVariableGet(spfx + "FX");
         const int    cnt   = (int)GlobalVariableGet(spfx + "CN");
         if(mg > 0.0) out_totals.total_margin_usd += mg;
         if(rk > 0.0) out_totals.total_open_risk_usd += rk;
         if(fxdir > 0 && rk > 0.0) out_totals.usd_fx_long_risk_usd += rk;
         if(fxdir < 0 && rk > 0.0) out_totals.usd_fx_short_risk_usd += rk;
         if(sec == (int)SEC_Grains)
           {
            if(rk > 0.0) out_totals.ag_open_risk_usd += rk;
            if(cnt > 0)  out_totals.ag_open_count += cnt;
           }
        }
      return(true);
     }
  };

static CCoordinatorMT5 g_mt5_coordinator;

inline void CoordinatorMT5_Bind()
  {
   Coord_Set(GetPointer(g_mt5_coordinator));
  }

inline void CoordinatorMT5_Unbind()
  {
   Coord_Clear();
  }

#endif // PLATFORM_MT5_COORDINATOR_MT5_MQH
