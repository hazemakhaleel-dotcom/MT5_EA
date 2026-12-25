//+------------------------------------------------------------------+
//| Execution.brackets.mqh                                           |
//| StopLevel and FreezeLevel geometry validation helpers            |
//+------------------------------------------------------------------+
#ifndef EXECUTION_BRACKETS_MQH
#define EXECUTION_BRACKETS_MQH

#include "Execution.types.mqh"
#include "../Shared/TSB.types.mqh"
#include "../Shared/TSB.math.mqh"

// Classifies SL/TP vs live Bid/Ask: INVALID (wrong side/crossed), DEFER (inside StopLevel), OK.
inline BracketCheckResult Exec_CheckBracketGeometry(const bool is_long,
                                                    const double sl,
                                                    const double tp,
                                                    const MarketSnapshot &mkt)
  {
   if(!TSB::IsFinite(mkt.meta.point) || mkt.meta.point <= 0.0 ||
      !TSB::IsFinite(mkt.bid) || mkt.bid <= 0.0 ||
      !TSB::IsFinite(mkt.ask) || mkt.ask <= 0.0 ||
      !TSB::IsFinite(sl) || sl < 0.0 || !TSB::IsFinite(tp) || tp < 0.0)
      return(BRK_CHK_INVALID);

   const double min_dist = (double)MathMax(0, mkt.meta.stop_level_pts) * mkt.meta.point;
   const double eps      = mkt.meta.point * 1e-6;
   bool need_defer = false;

   if(is_long)
     {
      if(sl > 0.0)
        {
         const double dist = mkt.bid - sl;
         if(dist <= 0.0)
            return(BRK_CHK_INVALID);
         if((dist + eps) < min_dist)
            need_defer = true;
        }
      if(tp > 0.0)
        {
         const double dist = tp - mkt.bid;
         if(dist <= 0.0)
            return(BRK_CHK_INVALID);
         if((dist + eps) < min_dist)
            need_defer = true;
        }
     }
   else
     {
      if(sl > 0.0)
        {
         const double dist = sl - mkt.ask;
         if(dist <= 0.0)
            return(BRK_CHK_INVALID);
         if((dist + eps) < min_dist)
            need_defer = true;
        }
      if(tp > 0.0)
        {
         const double dist = mkt.ask - tp;
         if(dist <= 0.0)
            return(BRK_CHK_INVALID);
         if((dist + eps) < min_dist)
            need_defer = true;
        }
     }

   return(need_defer ? BRK_CHK_DEFER : BRK_CHK_OK);
  }

// Checks whether SL/TP levels can be attached immediately against StopLevel.
inline bool Exec_CanAttachBracket(const bool is_long,
                                  const double sl,
                                  const double tp,
                                  const MarketSnapshot &mkt)
  {
   return(Exec_CheckBracketGeometry(is_long, sl, tp, mkt) == BRK_CHK_OK);
  }

// Validates pending order entry price and attached SL/TP against StopLevel.
inline bool Exec_ValidatePendingOrder(const EntrySide side,
                                      const OrderKind kind,
                                      const double price,
                                      const double sl,
                                      const double tp,
                                      const MarketSnapshot &mkt)
  {
   if(!TSB::IsFinite(price) || price <= 0.0 || !TSB::IsFinite(sl) || sl < 0.0 ||
      !TSB::IsFinite(tp) || tp < 0.0 || !TSB::IsFinite(mkt.meta.point) || mkt.meta.point <= 0.0 ||
      !TSB::IsFinite(mkt.bid) || mkt.bid <= 0.0 || !TSB::IsFinite(mkt.ask) || mkt.ask <= 0.0)
      return(false);
   if(side != ES_Long && side != ES_Short)
      return(false);

   const double min_dist = (double)MathMax(0, mkt.meta.stop_level_pts) * mkt.meta.point;
   const double eps      = mkt.meta.point * 1e-6;
   const bool   is_long  = (side == ES_Long);

   if(is_long && kind == OK_Limit)
     {
      if((mkt.ask - price) <= 0.0 || ((mkt.ask - price) + eps) < min_dist)
         return(false);
     }
   else if(is_long && kind == OK_Stop)
     {
      if((price - mkt.ask) <= 0.0 || ((price - mkt.ask) + eps) < min_dist)
         return(false);
     }
   else if(!is_long && kind == OK_Limit)
     {
      if((price - mkt.bid) <= 0.0 || ((price - mkt.bid) + eps) < min_dist)
         return(false);
     }
   else if(!is_long && kind == OK_Stop)
     {
      if((mkt.bid - price) <= 0.0 || ((mkt.bid - price) + eps) < min_dist)
         return(false);
     }
   else
     {
      return(false);
     }

   if(is_long)
     {
      if(sl > 0.0 && ((price - sl) <= 0.0 || ((price - sl) + eps) < min_dist))
         return(false);
      if(tp > 0.0 && ((tp - price) <= 0.0 || ((tp - price) + eps) < min_dist))
         return(false);
     }
   else
     {
      if(sl > 0.0 && ((sl - price) <= 0.0 || ((sl - price) + eps) < min_dist))
         return(false);
      if(tp > 0.0 && ((price - tp) <= 0.0 || ((price - tp) + eps) < min_dist))
         return(false);
     }

   return(true);
  }

// Returns true when existing SL/TP are outside FreezeLevel and safe to modify.
inline bool Exec_ValidateModifyFreeze(const bool is_long,
                                      const double current_sl,
                                      const double current_tp,
                                      const MarketSnapshot &mkt,
                                      const bool check_tp = true)
  {
   if(mkt.meta.freeze_level_pts <= 0)
      return(true);
   if(!TSB::IsFinite(current_sl) || current_sl < 0.0 || !TSB::IsFinite(current_tp) || current_tp < 0.0 ||
      !TSB::IsFinite(mkt.meta.point) || mkt.meta.point <= 0.0 ||
      !TSB::IsFinite(mkt.bid) || mkt.bid <= 0.0 || !TSB::IsFinite(mkt.ask) || mkt.ask <= 0.0)
      return(false);

   const double freeze_dist = (double)mkt.meta.freeze_level_pts * mkt.meta.point;
   const double eps         = mkt.meta.point * 1e-6;

   if(is_long)
     {
      if(current_sl > 0.0 && ((mkt.bid - current_sl) + eps) < freeze_dist)
         return(false);
      if(check_tp && current_tp > 0.0 && ((current_tp - mkt.bid) + eps) < freeze_dist)
         return(false);
     }
   else
     {
      if(current_sl > 0.0 && ((current_sl - mkt.ask) + eps) < freeze_dist)
         return(false);
      if(check_tp && current_tp > 0.0 && ((mkt.ask - current_tp) + eps) < freeze_dist)
         return(false);
     }

   return(true);
  }

#endif // EXECUTION_BRACKETS_MQH
