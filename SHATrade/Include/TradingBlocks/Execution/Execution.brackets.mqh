//+------------------------------------------------------------------+
//| Execution.brackets.mqh                                           |
//| StopLevel and FreezeLevel geometry validation helpers            |
//+------------------------------------------------------------------+
#ifndef EXECUTION_BRACKETS_MQH
#define EXECUTION_BRACKETS_MQH

#include "../MarketPlatform/Market.types.mqh"

// Checks whether SL/TP levels satisfy current Bid/Ask StopLevel/FreezeLevel geometry.
inline bool Exec_CanAttachBracket(const bool is_long,
                                  const double sl,
                                  const double tp,
                                  const MarketSnapshot &mkt)
  {
   if(mkt.meta.point <= 0.0 || mkt.bid <= 0.0 || mkt.ask <= 0.0)
      return(false);

   const double min_dist = (double)MathMax(mkt.meta.stop_level_pts, mkt.meta.freeze_level_pts) * mkt.meta.point;
   const double eps      = mkt.meta.point * 1e-6;

   if(is_long)
     {
      if(sl > 0.0)
        {
         const double dist = mkt.bid - sl;
         if(dist <= 0.0 || (dist + eps) < min_dist)
            return(false);
        }
      if(tp > 0.0)
        {
         const double dist = tp - mkt.bid;
         if(dist <= 0.0 || (dist + eps) < min_dist)
            return(false);
        }
     }
   else
     {
      if(sl > 0.0)
        {
         const double dist = sl - mkt.ask;
         if(dist <= 0.0 || (dist + eps) < min_dist)
            return(false);
        }
      if(tp > 0.0)
        {
         const double dist = mkt.ask - tp;
         if(dist <= 0.0 || (dist + eps) < min_dist)
            return(false);
        }
     }

   return(true);
  }

// Validates pending order entry price and attached SL/TP against StopLevel/FreezeLevel.
inline bool Exec_ValidatePendingOrder(const ENUM_ORDER_TYPE type,
                                      const double price,
                                      const double sl,
                                      const double tp,
                                      const MarketSnapshot &mkt)
  {
   if(price <= 0.0 || mkt.meta.point <= 0.0 || mkt.bid <= 0.0 || mkt.ask <= 0.0)
      return(false);

   const double min_dist = (double)MathMax(mkt.meta.stop_level_pts, mkt.meta.freeze_level_pts) * mkt.meta.point;
   const double eps      = mkt.meta.point * 1e-6;
   bool is_long = true;

   switch(type)
     {
      case ORDER_TYPE_BUY_LIMIT:
         is_long = true;
         if((mkt.ask - price) <= 0.0 || ((mkt.ask - price) + eps) < min_dist)
            return(false);
         break;
      case ORDER_TYPE_BUY_STOP:
         is_long = true;
         if((price - mkt.ask) <= 0.0 || ((price - mkt.ask) + eps) < min_dist)
            return(false);
         break;
      case ORDER_TYPE_SELL_LIMIT:
         is_long = false;
         if((price - mkt.bid) <= 0.0 || ((price - mkt.bid) + eps) < min_dist)
            return(false);
         break;
      case ORDER_TYPE_SELL_STOP:
         is_long = false;
         if((mkt.bid - price) <= 0.0 || ((mkt.bid - price) + eps) < min_dist)
            return(false);
         break;
      default:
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
                                      const MarketSnapshot &mkt)
  {
   if(mkt.meta.freeze_level_pts <= 0)
      return(true);
   if(mkt.meta.point <= 0.0 || mkt.bid <= 0.0 || mkt.ask <= 0.0)
      return(false);

   const double freeze_dist = (double)mkt.meta.freeze_level_pts * mkt.meta.point;
   const double eps         = mkt.meta.point * 1e-6;

   if(is_long)
     {
      if(current_sl > 0.0 && ((mkt.bid - current_sl) + eps) < freeze_dist)
         return(false);
      if(current_tp > 0.0 && ((current_tp - mkt.bid) + eps) < freeze_dist)
         return(false);
     }
   else
     {
      if(current_sl > 0.0 && ((current_sl - mkt.ask) + eps) < freeze_dist)
         return(false);
      if(current_tp > 0.0 && ((mkt.ask - current_tp) + eps) < freeze_dist)
         return(false);
     }

   return(true);
  }

#endif // EXECUTION_BRACKETS_MQH
