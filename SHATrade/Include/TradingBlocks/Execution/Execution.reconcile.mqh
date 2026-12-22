//+------------------------------------------------------------------+
//| Execution.reconcile.mqh                                          |
//| Pure position/order reconcile diffs and OMS snapshot cache       |
//+------------------------------------------------------------------+
#ifndef EXECUTION_RECONCILE_MQH
#define EXECUTION_RECONCILE_MQH

#include "Execution.types.mqh"

static PositionSnapshot g_oms_positions[];
static OrderSnapshot    g_oms_orders[];
static bool             g_oms_dirty         = true;
static ulong            g_exec_magic_base   = TSB_MAGIC_BASE;
static bool             g_exec_filter_magic = true;

inline void Exec_SetMagicFilter(const ulong magic_base, const bool filter_magic)
  {
   g_exec_magic_base   = magic_base;
   g_exec_filter_magic = filter_magic;
  }

inline void Exec_ClearCache()
  {
   ArrayResize(g_oms_positions, 0);
   ArrayResize(g_oms_orders, 0);
   g_oms_dirty = true;
  }

inline void Exec_MarkDirty()
  {
   g_oms_dirty = true;
  }

inline bool Exec_IsDirty()
  {
   return(g_oms_dirty);
  }

inline int Exec_FindCachedPosIndex(const PositionSnapshot &cache[], const ulong ticket)
  {
   const int n = ArraySize(cache);
   for(int i = 0; i < n; ++i)
     {
      if(cache[i].ticket == ticket)
         return(i);
     }
   return(-1);
  }

inline int Exec_FindBrokerOrderIndex(const OrderSnapshot &orders[], const ulong ticket)
  {
   const int n = ArraySize(orders);
   for(int i = 0; i < n; ++i)
     {
      if(orders[i].ticket == ticket)
         return(i);
     }
   return(-1);
  }

// Pure diff: adopts orphans, purges ghosts, absorbs external SL/TP edits, preserves deferred brackets.
inline void Exec_ReconcileDiff(PositionSnapshot &cache[],
                               const PositionSnapshot &broker[],
                               ReconcileReport &rep)
  {
   const int b_count = ArraySize(broker);
   const int c_count = ArraySize(cache);

   PositionSnapshot next[];
   ArrayResize(next, b_count);

   for(int b = 0; b < b_count; ++b)
     {
      next[b] = broker[b];
      const int idx = Exec_FindCachedPosIndex(cache, broker[b].ticket);
      if(idx < 0)
        {
         rep.adopted++;
         rep.mismatches++;
        }
      else
        {
         const bool sl_changed = (MathAbs(cache[idx].sl - broker[b].sl) > 1e-8);
         const bool tp_changed = (MathAbs(cache[idx].tp - broker[b].tp) > 1e-8);
         if(sl_changed || tp_changed)
           {
            rep.sltp_synced++;
            rep.mismatches++;
           }

         next[b].bracket_deferred       = cache[idx].bracket_deferred;
         next[b].desired_sl             = cache[idx].desired_sl;
         next[b].desired_tp             = cache[idx].desired_tp;
         next[b].bracket_rearm_failures = cache[idx].bracket_rearm_failures;

         if(next[b].bracket_deferred)
           {
            const bool sl_ok = (next[b].desired_sl <= 0.0 || next[b].sl > 0.0);
            const bool tp_ok = (next[b].desired_tp <= 0.0 || next[b].tp > 0.0);
            if(sl_ok && tp_ok)
              {
               next[b].bracket_deferred       = false;
               next[b].desired_sl             = 0.0;
               next[b].desired_tp             = 0.0;
               next[b].bracket_rearm_failures = 0;
              }
           }
        }
     }

   for(int c = 0; c < c_count; ++c)
     {
      if(Exec_FindCachedPosIndex(broker, cache[c].ticket) < 0)
        {
         rep.purged++;
         rep.mismatches++;
        }
     }

   ArrayResize(cache, b_count);
   for(int i = 0; i < b_count; ++i)
      cache[i] = next[i];

   rep.open_positions = b_count;
   rep.healed         = (rep.error_count == 0);
  }

// Pure diff for pending orders.
inline void Exec_ReconcileOrdersDiff(OrderSnapshot &cache[],
                                     const OrderSnapshot &broker[],
                                     ReconcileReport &rep)
  {
   const int b_count = ArraySize(broker);
   const int c_count = ArraySize(cache);

   for(int b = 0; b < b_count; ++b)
     {
      if(Exec_FindBrokerOrderIndex(cache, broker[b].ticket) < 0)
        {
         rep.adopted++;
         rep.mismatches++;
        }
     }

   for(int c = 0; c < c_count; ++c)
     {
      if(Exec_FindBrokerOrderIndex(broker, cache[c].ticket) < 0)
        {
         rep.purged++;
         rep.mismatches++;
        }
     }

   ArrayResize(cache, b_count);
   for(int i = 0; i < b_count; ++i)
      cache[i] = broker[i];

   rep.open_orders = b_count;
   rep.healed      = (rep.error_count == 0);
  }

inline int Exec_GetCachedPositions(const string symbol_filter, PositionSnapshot &out[])
  {
   ArrayResize(out, 0);
   const int n = ArraySize(g_oms_positions);
   int count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(symbol_filter != "" && g_oms_positions[i].symbol != symbol_filter)
         continue;
      ArrayResize(out, count + 1);
      out[count] = g_oms_positions[i];
      count++;
     }
   return(count);
  }

inline int Exec_GetCachedOrders(const string symbol_filter, OrderSnapshot &out[])
  {
   ArrayResize(out, 0);
   const int n = ArraySize(g_oms_orders);
   int count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(symbol_filter != "" && g_oms_orders[i].symbol != symbol_filter)
         continue;
      ArrayResize(out, count + 1);
      out[count] = g_oms_orders[i];
      count++;
     }
   return(count);
  }

inline int Exec_PositionCount(const string symbol_filter = "")
  {
   if(symbol_filter == "")
      return(ArraySize(g_oms_positions));

   int count = 0;
   const int n = ArraySize(g_oms_positions);
   for(int i = 0; i < n; ++i)
     {
      if(g_oms_positions[i].symbol == symbol_filter)
         count++;
     }
   return(count);
  }

inline bool Exec_HasOpenPosition(const string symbol)
  {
   return(Exec_PositionCount(symbol) > 0);
  }

inline void Exec_MarkBracketDeferred(const ulong ticket,
                                     const string symbol,
                                     const double desired_sl,
                                     const double desired_tp)
  {
   if(ticket == 0)
      return;

   int idx = Exec_FindCachedPosIndex(g_oms_positions, ticket);
   if(idx < 0)
     {
      idx = ArraySize(g_oms_positions);
      ArrayResize(g_oms_positions, idx + 1);
      g_oms_positions[idx].ticket = ticket;
      g_oms_positions[idx].symbol = symbol;
     }

   g_oms_positions[idx].bracket_deferred       = true;
   g_oms_positions[idx].desired_sl             = desired_sl;
   g_oms_positions[idx].desired_tp             = desired_tp;
   g_oms_positions[idx].bracket_rearm_failures = 0;
  }

inline void Exec_UpdateBracketRearmState(const ulong ticket,
                                         const bool succeeded,
                                         const double applied_sl,
                                         const double applied_tp)
  {
   const int idx = Exec_FindCachedPosIndex(g_oms_positions, ticket);
   if(idx < 0)
      return;

   if(succeeded)
     {
      g_oms_positions[idx].bracket_deferred       = false;
      g_oms_positions[idx].desired_sl             = 0.0;
      g_oms_positions[idx].desired_tp             = 0.0;
      g_oms_positions[idx].bracket_rearm_failures = 0;
      if(applied_sl > 0.0)
         g_oms_positions[idx].sl = applied_sl;
      if(applied_tp > 0.0)
         g_oms_positions[idx].tp = applied_tp;
     }
   else
     {
      g_oms_positions[idx].bracket_rearm_failures++;
     }
  }

#endif // EXECUTION_RECONCILE_MQH
