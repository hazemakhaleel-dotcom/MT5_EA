//+------------------------------------------------------------------+
//| Execution.reconcile.mqh                                          |
//| Pure position/order reconcile diffs, OMS cache & deferred state  |
//+------------------------------------------------------------------+
#ifndef EXECUTION_RECONCILE_MQH
#define EXECUTION_RECONCILE_MQH

#include "Execution.types.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../State/StateManager.mqh"
#include "../Shared/TSB.util.mqh"
#include "../Shared/TSB.math.mqh"
#include "../Shared/TSB.logger.mqh"

static PositionInfo      g_oms_positions[];
static OrderInfo         g_oms_orders[];
static DeferredBracket   g_oms_deferred[];
static PendingAsyncOrder g_oms_async_orders[];
static ulong           g_oms_deferred_rev      = 0;
static bool            g_oms_dirty             = true;
static bool            g_oms_logged_disconnect = false;
static string          g_exec_symbol_filter    = "";
static ulong           g_exec_magic_base       = TSB_MAGIC_BASE;
static bool            g_exec_filter_magic     = true;

inline int Exec_UnresolvedDeferredCount()
  {
   int cnt = 0;
   for(int d = 0; d < ArraySize(g_oms_deferred); ++d)
      if(g_oms_deferred[d].ticket == 0)
         cnt++;
   return(cnt);
  }

inline ulong Exec_DeferredRev()
  {
   return(g_oms_deferred_rev);
  }

inline void Exec_SetScope(const string symbol_filter,
                          const ulong magic_base,
                          const bool filter_magic)
  {
   g_exec_symbol_filter = symbol_filter;
   g_exec_magic_base    = TSB::MagicBase(magic_base);
   g_exec_filter_magic  = filter_magic;
  }

inline void Exec_ClearCache()
  {
   ArrayResize(g_oms_positions, 0);
   ArrayResize(g_oms_orders, 0);
   ArrayResize(g_oms_deferred, 0);
   ArrayResize(g_oms_async_orders, 0);
   g_oms_deferred_rev++;
   g_oms_dirty             = true;
   g_oms_logged_disconnect = false;
  }

#ifndef TSB_ASYNC_LEDGER_CAP
#define TSB_ASYNC_LEDGER_CAP 16
#endif
#ifndef TSB_DEFERRED_CAP
#define TSB_DEFERRED_CAP 64
#endif

// V464-16 / V466-07: Record ambiguous pending order or partial-fill residual in bounded persistent async ledger.
inline bool Exec_RecordAsyncOrder(const ulong order_ticket,
                                  const string symbol,
                                  const ulong magic,
                                  const bool is_long,
                                  const double residual_vol,
                                  const double target_pos_vol = 0.0,
                                  const bool target_is_reduction = false)
  {
   if(symbol == "")
      return(false);
   const int n = ArraySize(g_oms_async_orders);
   if(order_ticket > 0)
     {
      for(int i = 0; i < n; ++i)
        {
         if(g_oms_async_orders[i].order_ticket == order_ticket)
           {
            g_oms_async_orders[i].residual_vol        = residual_vol;
            g_oms_async_orders[i].target_pos_vol      = target_pos_vol;
            g_oms_async_orders[i].target_is_reduction = target_is_reduction;
            g_oms_deferred_rev++;
            return(true);
           }
        }
     }
   if(n >= TSB_ASYNC_LEDGER_CAP)
     {
      Kernel_Log("ASYNC_LEDGER_CAP_HIT", StringFormat("cap=%d sym=%s ord=%llu", TSB_ASYNC_LEDGER_CAP, symbol, order_ticket));
      State_AddHealth(HF_ReconcileMismatch);
      State_RecordError(RetMake(RC_FATAL, 0, "ASYNC_LEDGER_CAP_HIT"));
      return(false);
     }
   ArrayResize(g_oms_async_orders, n + 1);
   g_oms_async_orders[n].Reset();
   g_oms_async_orders[n].order_ticket        = order_ticket;
   g_oms_async_orders[n].symbol              = symbol;
   g_oms_async_orders[n].magic               = magic;
   g_oms_async_orders[n].is_long             = is_long;
   g_oms_async_orders[n].residual_vol        = residual_vol;
   g_oms_async_orders[n].target_pos_vol      = target_pos_vol;
   g_oms_async_orders[n].target_is_reduction = target_is_reduction;
   g_oms_async_orders[n].created_time        = Platform_GetServerTime();
   g_oms_deferred_rev++;
   return(true);
  }

inline int Exec_AsyncOrderCount()
  {
   return(ArraySize(g_oms_async_orders));
  }

// V466-07: Export/restore helpers so async ledger survives restarts via Kernel.stateio.mqh.
inline int Exec_GetAsyncOrders(PendingAsyncOrder &out[])
  {
   const int n = ArraySize(g_oms_async_orders);
   ArrayResize(out, n);
   for(int i = 0; i < n; ++i)
      out[i] = g_oms_async_orders[i];
   return(n);
  }

inline void Exec_RestoreAsyncOrders(const PendingAsyncOrder &in[])
  {
   const int raw_n = ArraySize(in);
   ArrayResize(g_oms_async_orders, 0);
   int kept = 0;
   for(int i = 0; i < raw_n && kept < TSB_ASYNC_LEDGER_CAP; ++i)
     {
      if(in[i].symbol == "" ||
         !TSB::IsFinite(in[i].residual_vol) || in[i].residual_vol < 0.0 ||
         !TSB::IsFinite(in[i].target_pos_vol) || in[i].target_pos_vol < 0.0 ||
         in[i].reconcile_ticks < 0)
         continue;
      ArrayResize(g_oms_async_orders, kept + 1);
      g_oms_async_orders[kept] = in[i];
      kept++;
     }
   g_oms_deferred_rev++;
  }

inline bool Exec_AsyncMagicMatches(const ulong entry_magic,
                                   const ulong actual_magic,
                                   const bool eff_filter_mag,
                                   const ulong eff_magic_base)
  {
   if(entry_magic > 0)
      return(actual_magic == entry_magic);
   if(!eff_filter_mag)
      return(true);
   if(eff_magic_base == 0)
      return(false);
   return(TSB::IsOwnedMagic(actual_magic, eff_magic_base));
  }

inline int Exec_ReconcileAsyncOrders(const OrderInfo &broker_orders[],
                                     const PositionInfo &broker_pos[],
                                     const string symbol_filter = "",
                                     const ulong magic_base = 0,
                                     const bool filter_magic = false,
                                     const bool use_explicit_scope = false)
  {
   const int n = ArraySize(g_oms_async_orders);
   if(n == 0)
      return(0);
   const datetime now_t = Platform_GetServerTime();
   const ulong eff_magic_base = (use_explicit_scope ? magic_base : (magic_base > 0 ? magic_base : g_exec_magic_base));
   const bool  eff_filter_mag = (use_explicit_scope ? filter_magic : (filter_magic || g_exec_filter_magic));
   int write = 0;
   int expired_cnt = 0;
   for(int i = 0; i < n; ++i)
     {
      // V467-07: Preserve out-of-scope async entries untouched when broker snapshots are scope-filtered.
      const bool sym_in_scope = (symbol_filter == "" || g_oms_async_orders[i].symbol == symbol_filter);
      const bool mag_in_scope = (!eff_filter_mag ||
                                 (eff_magic_base > 0 && (g_oms_async_orders[i].magic == 0 ||
                                  TSB::IsOwnedMagic(g_oms_async_orders[i].magic, eff_magic_base))));
      if(!sym_in_scope || !mag_in_scope)
        {
         if(write != i)
            g_oms_async_orders[write] = g_oms_async_orders[i];
         write++;
         continue;
        }
      bool resolved = false;
      bool resolved_via_history = false;
      bool resting_in_orders = false;
      if(g_oms_async_orders[i].order_ticket > 0)
        {
         for(int bo = 0; bo < ArraySize(broker_orders); ++bo)
           {
            if(broker_orders[bo].ticket == g_oms_async_orders[i].order_ticket)
              { resting_in_orders = true; break; }
           }
         if(!resting_in_orders)
            g_oms_async_orders[i].reconcile_ticks++;
         // V466-05 / V467-05: Evaluate volume targets only once the tracked order is no longer resting
         // so a sibling fill cannot prematurely resolve an order whose remainder is still live, and enforce
         // IsOwnedMagic on netting magic==0 entries when magic filtering is active.
         if(g_oms_async_orders[i].target_is_reduction)
           {
            if(!resting_in_orders)
              {
               double opp_vol = 0.0;
               for(int p = 0; p < ArraySize(broker_pos); ++p)
                 {
                  if(broker_pos[p].symbol == g_oms_async_orders[i].symbol &&
                     Exec_AsyncMagicMatches(g_oms_async_orders[i].magic, broker_pos[p].magic, eff_filter_mag, eff_magic_base) &&
                     broker_pos[p].is_long != g_oms_async_orders[i].is_long)
                     opp_vol += broker_pos[p].volume;
                 }
               if(opp_vol <= g_oms_async_orders[i].target_pos_vol + 1e-6)
                  resolved = true;
              }
           }
         else if(g_oms_async_orders[i].target_pos_vol > 0.0)
           {
            if(!resting_in_orders)
              {
               double sum_vol = 0.0;
               for(int p = 0; p < ArraySize(broker_pos); ++p)
                 {
                  if(broker_pos[p].symbol == g_oms_async_orders[i].symbol &&
                     Exec_AsyncMagicMatches(g_oms_async_orders[i].magic, broker_pos[p].magic, eff_filter_mag, eff_magic_base) &&
                     broker_pos[p].is_long == g_oms_async_orders[i].is_long)
                     sum_vol += broker_pos[p].volume;
                 }
               if(sum_vol >= g_oms_async_orders[i].target_pos_vol - 1e-6)
                  resolved = true;
              }
           }
         else
           {
            // Pure pending order with no volume target resolves when visible in broker_orders or live positions.
            if(resting_in_orders)
               resolved = true;
            for(int p = 0; !resolved && p < ArraySize(broker_pos); ++p)
              {
               if(broker_pos[p].ticket == g_oms_async_orders[i].order_ticket ||
                  broker_pos[p].position_id == g_oms_async_orders[i].order_ticket)
                  resolved = true;
              }
           }
         // V466-06: If order is no longer resting and not matched in live exposure, check terminal deal/open-magic history
         // (handles filled-and-immediately-closed via SL/TP before next reconcile without false ASYNC_LEDGER_EXPIRED).
         if(!resolved && !resting_in_orders)
           {
            const ulong ot = g_oms_async_orders[i].order_ticket;
            DealInfo di;
            ulong hist_magic = 0;
            const bool deal_found = Platform_GetDealInfo(ot, di);
            const bool deal_ok = (deal_found &&
                                  (di.deal_ticket > 0 || di.order_ticket > 0) &&
                                  (di.order_ticket == ot || di.deal_ticket == ot) &&
                                  (g_oms_async_orders[i].symbol == "" || di.symbol == g_oms_async_orders[i].symbol) &&
                                  (g_oms_async_orders[i].magic == 0 || di.magic == 0 ||
                                   di.magic == g_oms_async_orders[i].magic) &&
                                  (!eff_filter_mag || eff_magic_base == 0 ||
                                   TSB::IsOwnedMagic(di.magic, eff_magic_base)));
            const bool hist_ok = (!deal_found && Platform_GetPositionOpenMagic(ot, hist_magic) && hist_magic > 0 &&
                                  (g_oms_async_orders[i].magic == 0 || hist_magic == g_oms_async_orders[i].magic) &&
                                  (!eff_filter_mag || eff_magic_base == 0 ||
                                   TSB::IsOwnedMagic(hist_magic, eff_magic_base)));
            if(deal_ok || hist_ok)
              {
               resolved = true;
               resolved_via_history = true;
              }
           }
        }
      else
        {
         g_oms_async_orders[i].reconcile_ticks++;
         // V467-06: Require setup_time >= created_time (when created_time > 0) so pre-existing orders cannot resolve ticket==0 entries.
         for(int o = 0; o < ArraySize(broker_orders); ++o)
           {
            const bool ord_long = (broker_orders[o].side == ES_Long);
            const bool ord_mag_ok = Exec_AsyncMagicMatches(g_oms_async_orders[i].magic, broker_orders[o].magic, eff_filter_mag, eff_magic_base);
            const bool time_ok = (g_oms_async_orders[i].created_time <= 0 ||
                                  (broker_orders[o].setup_time > 0 &&
                                   broker_orders[o].setup_time >= g_oms_async_orders[i].created_time));
            if(broker_orders[o].symbol == g_oms_async_orders[i].symbol &&
               ord_mag_ok &&
               ord_long == g_oms_async_orders[i].is_long &&
               time_ok &&
               (g_oms_async_orders[i].residual_vol <= 0.0 ||
                MathAbs(broker_orders[o].volume - g_oms_async_orders[i].residual_vol) <= 1e-6))
              { resolved = true; break; }
           }
        }
      const bool has_clock = (g_oms_async_orders[i].created_time > 0 && now_t > g_oms_async_orders[i].created_time);
      const bool aged = (has_clock
                         ? (((long)now_t - (long)g_oms_async_orders[i].created_time) >= 60)
                         : (g_oms_async_orders[i].reconcile_ticks >= 120));
      if(resolved)
        {
         Kernel_Log(resolved_via_history ? "ASYNC_ORDER_RESOLVED_HISTORY" : "ASYNC_LEDGER_RESOLVED",
                    StringFormat("sym=%s ord=%llu",
                    g_oms_async_orders[i].symbol, g_oms_async_orders[i].order_ticket));
         continue;
        }
      // V467-01: Never expire a live order still confirmed resting in broker_orders (e.g., FP_RETURN partial remainder >60s).
      if(aged && !resting_in_orders)
        {
         expired_cnt++;
         Kernel_Log("ASYNC_LEDGER_EXPIRED", StringFormat("sym=%s ord=%llu vol=%.2f ticks=%d",
                    g_oms_async_orders[i].symbol, g_oms_async_orders[i].order_ticket,
                    g_oms_async_orders[i].residual_vol, g_oms_async_orders[i].reconcile_ticks));
         continue;
        }
      if(write != i)
         g_oms_async_orders[write] = g_oms_async_orders[i];
      write++;
     }
   if(write != n)
     {
      ArrayResize(g_oms_async_orders, write);
      g_oms_deferred_rev++;
     }
   return(expired_cnt);
  }

inline void Exec_MarkDirty()
  {
   g_oms_dirty = true;
  }

inline bool Exec_IsDirty()
  {
   return(g_oms_dirty);
  }

// Strict same-field tagged matching (ticket==ticket or position_id==position_id; never cross-field).
inline int Exec_FindCachedPosIndexTagged(const PositionInfo &cache[],
                                         const ulong ticket,
                                         const ulong position_id,
                                         const string symbol = "")
  {
   const int n = ArraySize(cache);
   for(int i = 0; i < n; ++i)
     {
      const bool match_ticket = (ticket > 0 && cache[i].ticket == ticket);
      const bool match_posid  = (position_id > 0 && cache[i].position_id > 0 &&
                                 cache[i].position_id == position_id);
      if(match_ticket || match_posid)
        {
         if(symbol != "" && cache[i].symbol != "" && cache[i].symbol != symbol)
            continue;
         return(i);
        }
     }
   return(-1);
  }

inline int Exec_FindCachedPosIndex(const PositionInfo &cache[], const ulong ticket, const string symbol = "")
  {
   return(Exec_FindCachedPosIndexTagged(cache, ticket, 0, symbol));
  }

inline int Exec_FindBrokerOrderIndex(const OrderInfo &orders[], const ulong ticket)
  {
   const int n = ArraySize(orders);
   for(int i = 0; i < n; ++i)
     {
      if(orders[i].ticket == ticket)
         return(i);
     }
   return(-1);
  }

// V464-15 / V466-11: Strict same-field tagged matching (ticket==ticket or position_id==position_id; never cross-field).
inline int Exec_FindDeferredIndex(const ulong ticket, const ulong position_id = 0, const string symbol = "")
  {
   const int n = ArraySize(g_oms_deferred);
   for(int i = 0; i < n; ++i)
     {
      const bool match_ticket = (ticket > 0 && g_oms_deferred[i].ticket == ticket);
      const bool match_posid  = (position_id > 0 && g_oms_deferred[i].position_id > 0 &&
                                 g_oms_deferred[i].position_id == position_id);
      if(match_ticket || match_posid)
        {
         if(symbol != "" && g_oms_deferred[i].symbol != "" && g_oms_deferred[i].symbol != symbol)
            continue;
         return(i);
        }
     }
   return(-1);
  }

// V464-07: Update sl_at_defer/tp_at_defer after EA's own trail/BE modify so it never masquerades as manual override.
inline void Exec_SyncDeferredAfterOwnModify(const ulong ticket,
                                            const ulong position_id,
                                            const string symbol,
                                            const double new_sl,
                                            const double new_tp)
  {
   const int didx = Exec_FindDeferredIndex(ticket, position_id, symbol);
   if(didx < 0)
      return;
   if(new_sl > 0.0)
      g_oms_deferred[didx].sl_at_defer = new_sl;
   if(new_tp > 0.0)
      g_oms_deferred[didx].tp_at_defer = new_tp;
   g_oms_deferred_rev++;
  }

inline int Exec_FindUnresolvedDeferredIndex(const string symbol,
                                            const ulong magic,
                                            const bool is_long)
  {
   const int n = ArraySize(g_oms_deferred);
   int match_idx   = -1;
   int match_count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(g_oms_deferred[i].ticket == 0 &&
         g_oms_deferred[i].symbol == symbol &&
         g_oms_deferred[i].magic == magic &&
         g_oms_deferred[i].is_long == is_long)
        {
         match_idx = i;
         match_count++;
        }
     }
   if(match_count > 1)
     {
      Kernel_Log("DEFER_UNRESOLVED_AMBIGUOUS", StringFormat("sym=%s magic=%llu long=%d matches=%d",
                 symbol, magic, (is_long ? 1 : 0), match_count));
      return(-1);
     }
   return(match_idx);
  }

inline void Exec_RemoveDeferredAt(const int idx)
  {
   const int n = ArraySize(g_oms_deferred);
   if(idx < 0 || idx >= n)
      return;
   for(int i = idx; i < n - 1; ++i)
      g_oms_deferred[i] = g_oms_deferred[i + 1];
   ArrayResize(g_oms_deferred, n - 1);
   g_oms_deferred_rev++;
  }

inline bool Exec_PruneDeferred(const PositionInfo &broker[],
                               const string symbol_filter = "",
                               const ulong magic_base = 0,
                               const bool filter_magic = false,
                               const bool use_explicit_scope = false)
  {
   const string eff_sym    = (use_explicit_scope ? symbol_filter : g_exec_symbol_filter);
   const ulong  eff_magic  = (use_explicit_scope ? magic_base    : g_exec_magic_base);
   const bool   eff_filter = (use_explicit_scope ? filter_magic  : g_exec_filter_magic);
   const int nd = ArraySize(g_oms_deferred);
   int write = 0;
   bool mutated = false;
   bool unresolved_expired_escalate = false;
   const datetime now_t = Platform_GetServerTime();
   for(int i = 0; i < nd; ++i)
     {
      // V463-17: Never prune deferred records outside the active reconcile scope.
      const bool in_scope = ((eff_sym == "" || g_oms_deferred[i].symbol == eff_sym) &&
                             (!eff_filter ||
                              (eff_magic > 0 && (g_oms_deferred[i].magic == 0 ||
                               TSB::IsOwnedMagic(g_oms_deferred[i].magic, eff_magic)))));
      if(!in_scope)
        {
         if(write != i)
            g_oms_deferred[write] = g_oms_deferred[i];
         write++;
         continue;
        }
      bool keep = false;
      if(g_oms_deferred[i].ticket > 0 || g_oms_deferred[i].position_id > 0)
        {
         const int bidx = Exec_FindCachedPosIndexTagged(broker, g_oms_deferred[i].ticket, g_oms_deferred[i].position_id, g_oms_deferred[i].symbol);
         keep = (bidx >= 0 && (g_oms_deferred[i].symbol == "" || broker[bidx].symbol == g_oms_deferred[i].symbol));
        }
      else
        {
         g_oms_deferred[i].prune_ticks++;
         if(g_oms_deferred[i].created_time <= 0 && now_t > 0)
            g_oms_deferred[i].created_time = now_t;
         if(g_oms_deferred[i].created_time > 0 && now_t > g_oms_deferred[i].created_time)
            keep = (((long)now_t - (long)g_oms_deferred[i].created_time) < 30);
         else
            keep = (g_oms_deferred[i].prune_ticks < 60);
         if(!keep)
           {
            bool has_unbracketed_match = false;
            const int nb = ArraySize(broker);
            for(int b = 0; b < nb; ++b)
              {
               if(broker[b].symbol == g_oms_deferred[i].symbol &&
                  broker[b].magic == g_oms_deferred[i].magic &&
                  broker[b].is_long == g_oms_deferred[i].is_long &&
                  (broker[b].sl <= 0.0 || (g_oms_deferred[i].desired_tp > 0.0 && broker[b].tp <= 0.0)))
                 {
                  has_unbracketed_match = true;
                  break;
                 }
              }
            // V463-11: Hard ceiling so ambiguous colliding entries cannot pin rep.healed=false forever.
            const bool hard_expired = ((g_oms_deferred[i].created_time > 0 && now_t > g_oms_deferred[i].created_time &&
                                        ((long)now_t - (long)g_oms_deferred[i].created_time) >= 120) ||
                                       g_oms_deferred[i].prune_ticks >= 120);
            if(has_unbracketed_match && !hard_expired)
              {
               keep = true;
               if(g_oms_deferred[i].prune_ticks % 10 == 0)
                  Kernel_Log("DEFER_UNRESOLVED_STUCK",
                             StringFormat("sym=%s magic=%llu long=%d ticks=%d",
                                          g_oms_deferred[i].symbol, g_oms_deferred[i].magic,
                                          (g_oms_deferred[i].is_long ? 1 : 0), g_oms_deferred[i].prune_ticks));
              }
            else if(has_unbracketed_match && hard_expired)
              {
               unresolved_expired_escalate = true;
               Kernel_Log("DEFER_UNRESOLVED_EXPIRED_ESCALATE",
                          StringFormat("sym=%s magic=%llu long=%d ticks=%d",
                                       g_oms_deferred[i].symbol, g_oms_deferred[i].magic,
                                       (g_oms_deferred[i].is_long ? 1 : 0), g_oms_deferred[i].prune_ticks));
              }
            else
              {
               Kernel_Log("DEFER_UNRESOLVED_EXPIRED",
                          StringFormat("sym=%s magic=%llu long=%d",
                                       g_oms_deferred[i].symbol, g_oms_deferred[i].magic,
                                       (g_oms_deferred[i].is_long ? 1 : 0)));
              }
           }
        }
      if(keep)
        {
         if(write != i)
            g_oms_deferred[write] = g_oms_deferred[i];
         write++;
        }
     }
   if(write != nd)
     {
      ArrayResize(g_oms_deferred, write);
      mutated = true;
     }
   if(mutated)
      g_oms_deferred_rev++;
   return(unresolved_expired_escalate);
  }

inline bool Exec_IsBracketSatisfied(const double actual_sl,
                                    const double actual_tp,
                                    const double desired_sl,
                                    const double desired_tp,
                                    const double sl_at_defer,
                                    const double tp_at_defer,
                                    const bool   is_long = true,
                                    const double open_price = 0.0)
  {
   const double tol = 1e-8;
   bool sl_ok = true;
   bool manual_override = false;
   if(desired_sl > 0.0)
     {
      const bool matches_desired = (actual_sl > 0.0 && MathAbs(actual_sl - desired_sl) <= tol);
      // V463-19: Require protective-side SL when open_price is known and no prior SL existed at defer.
      const bool side_valid      = (open_price <= 0.0 ||
                                    (is_long ? (actual_sl < open_price + tol) : (actual_sl > open_price - tol)));
      // V464-07 / V466-12 / V467-08: Enforce the stricter of sl_at_defer and desired_sl, and require side_valid on both branches.
      const double tight_floor   = (sl_at_defer <= 0.0
                                    ? desired_sl
                                    : (is_long ? MathMax(sl_at_defer, desired_sl) : MathMin(sl_at_defer, desired_sl)));
      const bool tight_valid     = (is_long ? (actual_sl >= tight_floor - tol) : (actual_sl <= tight_floor + tol));
      const bool externally_set  = (actual_sl > 0.0 && side_valid && tight_valid && sl_at_defer <= 0.0);
      const bool externally_mod  = (actual_sl > 0.0 && side_valid && tight_valid && sl_at_defer > 0.0 && MathAbs(actual_sl - sl_at_defer) > tol);
      if(!matches_desired && (externally_set || externally_mod))
         manual_override = true;
      sl_ok = (matches_desired || externally_set || externally_mod);
     }

   bool tp_ok = true;
   if(desired_tp > 0.0)
     {
      const bool matches_desired = (actual_tp > 0.0 && MathAbs(actual_tp - desired_tp) <= tol);
      // V463-19: Require protective-side TP when open_price is known so wrong-side TP cannot clear defer.
      const bool tp_side_valid   = (open_price <= 0.0 ||
                                    (is_long ? (actual_tp > open_price - tol) : (actual_tp < open_price + tol)));
      const bool externally_set  = (actual_tp > 0.0 && tp_side_valid && tp_at_defer <= 0.0);
      const bool externally_mod  = (actual_tp > 0.0 && tp_side_valid && tp_at_defer > 0.0 && MathAbs(actual_tp - tp_at_defer) > tol);
      if(!matches_desired && (externally_set || externally_mod))
         manual_override = true;
      tp_ok = (matches_desired || externally_set || externally_mod);
     }

   // Respect manual intervention only when stop-loss protection is satisfied (never drop SL for TP-only edit).
   return((sl_ok && tp_ok) || (manual_override && sl_ok));
  }

// Pure diff: adopts orphans, purges ghosts, syncs external SL/TP, preserves deferred brackets.
inline void Exec_ReconcileDiff(PositionInfo &cache[],
                               const PositionInfo &broker[],
                               ReconcileReport &rep,
                               const string symbol_filter = "",
                               const ulong magic_base = 0,
                               const bool filter_magic = false,
                               const bool use_explicit_scope = false)
  {
   const int b_count = ArraySize(broker);
   const int c_count = ArraySize(cache);

   PositionInfo next[];
   ArrayResize(next, b_count);

   int cached_idx[];
   ArrayResize(cached_idx, b_count);
   for(int b = 0; b < b_count; ++b)
     {
      cached_idx[b] = Exec_FindCachedPosIndexTagged(cache, broker[b].ticket, broker[b].position_id, broker[b].symbol);
     }

   for(int b = 0; b < b_count; ++b)
     {
      next[b] = broker[b];
      const int idx    = cached_idx[b];

      int def_idx = Exec_FindDeferredIndex(broker[b].ticket, broker[b].position_id, broker[b].symbol);
      if(def_idx >= 0)
        {
         if(broker[b].position_id > 0 && g_oms_deferred[def_idx].position_id == 0)
           {
            g_oms_deferred[def_idx].position_id = broker[b].position_id;
            g_oms_deferred_rev++;
           }
         if(broker[b].ticket > 0 && g_oms_deferred[def_idx].ticket == 0)
           {
            g_oms_deferred[def_idx].ticket = broker[b].ticket;
            g_oms_deferred_rev++;
           }
        }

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
        }

      double sl_at_defer = 0.0;
      double tp_at_defer = 0.0;
      if(def_idx < 0)
        {
         bool can_bind_unresolved = (idx < 0);
         if(!can_bind_unresolved && broker[b].sl <= 0.0 && broker[b].tp <= 0.0)
           {
            // Only bind to an already-cached naked position if no newly adopted broker row matches the same key.
            can_bind_unresolved = true;
            for(int nb = 0; nb < b_count; ++nb)
              {
               if(nb != b && cached_idx[nb] < 0 &&
                  broker[nb].symbol == broker[b].symbol && broker[nb].magic == broker[b].magic &&
                  broker[nb].is_long == broker[b].is_long)
                 {
                  can_bind_unresolved = false;
                  break;
                 }
              }
           }
         if(can_bind_unresolved)
           {
            const int u_idx = Exec_FindUnresolvedDeferredIndex(broker[b].symbol, broker[b].magic, broker[b].is_long);
            if(u_idx >= 0)
              {
               def_idx = u_idx;
               g_oms_deferred[def_idx].ticket      = broker[b].ticket;
               g_oms_deferred[def_idx].position_id = broker[b].position_id;
               g_oms_deferred[def_idx].failures    = 0;
               g_oms_deferred_rev++;
              }
           }
        }
      if(def_idx >= 0)
        {
         next[b].bracket_deferred       = true;
         next[b].desired_sl             = g_oms_deferred[def_idx].desired_sl;
         next[b].desired_tp             = g_oms_deferred[def_idx].desired_tp;
         next[b].tp_at_defer            = g_oms_deferred[def_idx].tp_at_defer;
         next[b].defer_created_time     = g_oms_deferred[def_idx].created_time;
         next[b].bracket_rearm_failures = g_oms_deferred[def_idx].failures;
         next[b].last_rearm_time        = g_oms_deferred[def_idx].last_rearm_time;
         next[b].last_rearm_ms          = g_oms_deferred[def_idx].last_rearm_ms;
         sl_at_defer                    = g_oms_deferred[def_idx].sl_at_defer;
         tp_at_defer                    = g_oms_deferred[def_idx].tp_at_defer;
        }
      else if(idx >= 0 && cache[idx].bracket_deferred)
        {
         next[b].bracket_deferred       = true;
         next[b].desired_sl             = cache[idx].desired_sl;
         next[b].desired_tp             = cache[idx].desired_tp;
         next[b].tp_at_defer            = cache[idx].tp_at_defer;
         next[b].defer_created_time     = cache[idx].defer_created_time;
         next[b].bracket_rearm_failures = cache[idx].bracket_rearm_failures;
         next[b].last_rearm_time        = cache[idx].last_rearm_time;
         next[b].last_rearm_ms          = cache[idx].last_rearm_ms;
         sl_at_defer                    = cache[idx].sl;
         tp_at_defer                    = (cache[idx].tp_at_defer > 0.0 ? cache[idx].tp_at_defer : cache[idx].tp);
        }

      if(next[b].bracket_deferred &&
         Exec_IsBracketSatisfied(next[b].sl, next[b].tp,
                                 next[b].desired_sl, next[b].desired_tp,
                                 sl_at_defer, tp_at_defer,
                                 next[b].is_long, next[b].open_price))
        {
         next[b].bracket_deferred       = false;
         next[b].desired_sl             = 0.0;
         next[b].desired_tp             = 0.0;
         next[b].tp_at_defer            = 0.0;
         next[b].defer_created_time     = 0;
         next[b].bracket_rearm_failures = 0;
         next[b].last_rearm_time        = 0;
         next[b].last_rearm_ms          = 0;
         if(def_idx >= 0)
            Exec_RemoveDeferredAt(def_idx);
        }
     }

   for(int c = 0; c < c_count; ++c)
     {
      if(Exec_FindCachedPosIndexTagged(broker, cache[c].ticket, cache[c].position_id, cache[c].symbol) < 0)
        {
         rep.purged++;
         rep.mismatches++;
        }
     }

   if(Exec_PruneDeferred(broker, symbol_filter, magic_base, filter_magic, use_explicit_scope))
      rep.unresolved_expired = true;

   ArrayResize(cache, b_count);
   for(int i = 0; i < b_count; ++i)
      cache[i] = next[i];

   const string eff_sym_u = (use_explicit_scope ? symbol_filter : g_exec_symbol_filter);
   const ulong  eff_mag_u = (use_explicit_scope ? magic_base    : g_exec_magic_base);
   const bool   eff_flt_u = (use_explicit_scope ? filter_magic  : g_exec_filter_magic);
   int unres_cnt = 0;
   for(int d = 0; d < ArraySize(g_oms_deferred); ++d)
     {
      if(g_oms_deferred[d].ticket != 0)
         continue;
      const bool in_sym = (eff_sym_u == "" || g_oms_deferred[d].symbol == "" || g_oms_deferred[d].symbol == eff_sym_u);
      const bool in_mag = (!eff_flt_u || (eff_mag_u > 0 && (g_oms_deferred[d].magic == 0 || TSB::IsOwnedMagic(g_oms_deferred[d].magic, eff_mag_u))));
      if(in_sym && in_mag)
         unres_cnt++;
     }
   rep.open_positions = b_count;
   rep.healed         = (rep.error_count == 0 && unres_cnt == 0 && !rep.unresolved_expired);
   rep.clean_sync     = (rep.healed && rep.adopted == 0 && rep.purged == 0 && rep.sltp_synced == 0);
  }

// Pure diff for pending orders.
inline void Exec_ReconcileOrdersDiff(OrderInfo &cache[],
                                     const OrderInfo &broker[],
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
   rep.healed      = (rep.healed && rep.error_count == 0);
   rep.clean_sync  = (rep.clean_sync && rep.healed && rep.adopted == 0 && rep.purged == 0);
  }

inline int Exec_GetCachedPositions(const string symbol_filter, PositionInfo &out[])
  {
   const int n = ArraySize(g_oms_positions);
   ArrayResize(out, n);
   int count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(symbol_filter != "" && g_oms_positions[i].symbol != symbol_filter)
         continue;
      out[count] = g_oms_positions[i];
      count++;
     }
   ArrayResize(out, count);
   return(count);
  }

inline int Exec_GetCachedOrders(const string symbol_filter, OrderInfo &out[])
  {
   const int n = ArraySize(g_oms_orders);
   ArrayResize(out, n);
   int count = 0;
   for(int i = 0; i < n; ++i)
     {
      if(symbol_filter != "" && g_oms_orders[i].symbol != symbol_filter)
         continue;
      out[count] = g_oms_orders[i];
      count++;
     }
   ArrayResize(out, count);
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

inline int Exec_OrderCount(const string symbol_filter = "")
  {
   if(symbol_filter == "")
      return(ArraySize(g_oms_orders));

   int count = 0;
   const int n = ArraySize(g_oms_orders);
   for(int i = 0; i < n; ++i)
     {
      if(g_oms_orders[i].symbol == symbol_filter)
         count++;
     }
   return(count);
  }

inline bool Exec_HasOpenPosition(const string symbol)
  {
   return(Exec_PositionCount(symbol) > 0);
  }

inline bool Exec_HasOpenExposure(const string symbol = "")
  {
   return(Exec_PositionCount(symbol) > 0 || Exec_OrderCount(symbol) > 0);
  }

inline bool Exec_HasCachedTicket(const ulong ticket)
  {
   return(ticket > 0 && Exec_FindCachedPosIndex(g_oms_positions, ticket) >= 0);
  }

inline bool Exec_HasCachedPositionId(const ulong pos_id)
  {
   return(pos_id > 0 && Exec_FindCachedPosIndexTagged(g_oms_positions, 0, pos_id) >= 0);
  }

inline void Exec_SyncCachedSL(const ulong pkey, const double sl)
  {
   int idx = Exec_FindCachedPosIndexTagged(g_oms_positions, 0, pkey);
   if(idx < 0)
      idx = Exec_FindCachedPosIndexTagged(g_oms_positions, pkey, 0);
   if(idx >= 0 && sl > 0.0)
      g_oms_positions[idx].sl = sl;
  }

// Stores deferred bracket metadata separately so no zeroed skeleton row enters g_oms_positions.
inline void Exec_MarkBracketDeferred(const ulong ticket,
                                     const string symbol,
                                     const double desired_sl,
                                     const double desired_tp,
                                     const double sl_at_defer = 0.0,
                                     const double tp_at_defer = 0.0,
                                     const ulong position_id = 0,
                                     const ulong magic = 0,
                                     const bool is_long = false)
  {
   if(ticket == 0 && position_id == 0)
      return;

   const int cached_idx = Exec_FindCachedPosIndexTagged(g_oms_positions, ticket, position_id, symbol);
   const ulong eff_ticket = (cached_idx >= 0 && g_oms_positions[cached_idx].ticket > 0 ? g_oms_positions[cached_idx].ticket : ticket);
   const ulong eff_posid  = (position_id > 0 ? position_id : (cached_idx >= 0 ? g_oms_positions[cached_idx].position_id : 0));
   const ulong eff_magic  = (magic > 0 ? magic : (cached_idx >= 0 ? g_oms_positions[cached_idx].magic : 0));
   const bool  eff_long   = (cached_idx >= 0 ? g_oms_positions[cached_idx].is_long : is_long);
   int def_idx = Exec_FindDeferredIndex(eff_ticket, eff_posid, symbol);
   const bool is_new = (def_idx < 0);
   if(is_new)
     {
      def_idx = ArraySize(g_oms_deferred);
      if(def_idx >= TSB_DEFERRED_CAP)
        {
         Kernel_Log("DEFER_TABLE_FULL", StringFormat("sym=%s ticket=%llu pos_id=%llu cap=%d",
                    symbol, eff_ticket, eff_posid, TSB_DEFERRED_CAP));
         State_AddHealth(HF_ReconcileMismatch);
         State_RecordError(RetMake(RC_FATAL, 0, "DEFER_TABLE_FULL"));
         return;
        }
      ArrayResize(g_oms_deferred, def_idx + 1);
      g_oms_deferred[def_idx].Reset();
      g_oms_deferred[def_idx].ticket      = eff_ticket;
      g_oms_deferred[def_idx].position_id = eff_posid;
      g_oms_deferred[def_idx].magic       = eff_magic;
      g_oms_deferred[def_idx].is_long     = eff_long;
     }
   else
     {
      if(eff_posid > 0 && g_oms_deferred[def_idx].position_id == 0)
         g_oms_deferred[def_idx].position_id = eff_posid;
      if(eff_magic > 0 && g_oms_deferred[def_idx].magic == 0)
         g_oms_deferred[def_idx].magic = eff_magic;
      if(cached_idx >= 0)
         g_oms_deferred[def_idx].is_long = eff_long;
     }
   g_oms_deferred[def_idx].symbol      = symbol;
   if(is_new)
     {
      g_oms_deferred[def_idx].desired_sl  = desired_sl;
      g_oms_deferred[def_idx].desired_tp  = desired_tp;
      g_oms_deferred[def_idx].sl_at_defer = sl_at_defer;
      g_oms_deferred[def_idx].tp_at_defer = tp_at_defer;
     }
   else
     {
      if(desired_sl > 0.0)
         g_oms_deferred[def_idx].desired_sl = desired_sl;
      if(desired_tp > 0.0)
         g_oms_deferred[def_idx].desired_tp = desired_tp;
      // Preserve non-zero manual-override baseline across scale-ins.
      if(sl_at_defer > 0.0 && g_oms_deferred[def_idx].sl_at_defer <= 0.0)
         g_oms_deferred[def_idx].sl_at_defer = sl_at_defer;
      if(tp_at_defer > 0.0 && g_oms_deferred[def_idx].tp_at_defer <= 0.0)
         g_oms_deferred[def_idx].tp_at_defer = tp_at_defer;
     }
   if(is_new)
     {
      g_oms_deferred[def_idx].failures        = 0;
      g_oms_deferred[def_idx].last_rearm_time = 0;
      g_oms_deferred[def_idx].last_rearm_ms   = 0;
     }
   if(g_oms_deferred[def_idx].created_time <= 0)
      g_oms_deferred[def_idx].created_time = Platform_GetServerTime();
   g_oms_deferred_rev++;

   const int idx = cached_idx;
   if(idx >= 0)
     {
      g_oms_positions[idx].bracket_deferred       = true;
      g_oms_positions[idx].desired_sl             = g_oms_deferred[def_idx].desired_sl;
      g_oms_positions[idx].desired_tp             = g_oms_deferred[def_idx].desired_tp;
      g_oms_positions[idx].tp_at_defer            = g_oms_deferred[def_idx].tp_at_defer;
      g_oms_positions[idx].defer_created_time     = g_oms_deferred[def_idx].created_time;
      g_oms_positions[idx].bracket_rearm_failures = g_oms_deferred[def_idx].failures;
      g_oms_positions[idx].last_rearm_time        = g_oms_deferred[def_idx].last_rearm_time;
      g_oms_positions[idx].last_rearm_ms          = g_oms_deferred[def_idx].last_rearm_ms;
     }
  }

// Tracks an unverified BRK_FAILED fill so the next reconcile binds its ticket for PM_RearmBrackets.
inline void Exec_MarkUnverifiedBracket(const string symbol,
                                       const ulong magic,
                                       const bool is_long,
                                       const double desired_sl,
                                       const double desired_tp)
  {
   if(symbol == "" || (desired_sl <= 0.0 && desired_tp <= 0.0))
      return;

   int def_idx = ArraySize(g_oms_deferred);
   datetime prev_created = 0;
   int      prev_prune   = 0;
   if(def_idx >= TSB_DEFERRED_CAP)
     {
      // Cap deferred tracking table to prevent unbounded growth; reuse oldest unresolved slot if full.
      def_idx = Exec_FindUnresolvedDeferredIndex(symbol, magic, is_long);
      if(def_idx < 0)
        {
         Kernel_Log("DEFER_TABLE_FULL", StringFormat("sym=%s magic=%llu cap=%d", symbol, magic, TSB_DEFERRED_CAP));
         State_AddHealth(HF_ReconcileMismatch);
         State_RecordError(RetMake(RC_FATAL, 0, "DEFER_TABLE_FULL"));
         return;
        }
      prev_created = g_oms_deferred[def_idx].created_time;
      prev_prune   = g_oms_deferred[def_idx].prune_ticks;
      g_oms_deferred[def_idx].Reset();
     }
   else
     {
      ArrayResize(g_oms_deferred, def_idx + 1);
      g_oms_deferred[def_idx].Reset();
     }
   const datetime now_u = Platform_GetServerTime();
   g_oms_deferred[def_idx].ticket          = 0;
   g_oms_deferred[def_idx].symbol          = symbol;
   g_oms_deferred[def_idx].magic           = magic;
   g_oms_deferred[def_idx].is_long         = is_long;
   g_oms_deferred[def_idx].desired_sl      = desired_sl;
   g_oms_deferred[def_idx].desired_tp      = desired_tp;
   g_oms_deferred[def_idx].sl_at_defer     = 0.0;
   g_oms_deferred[def_idx].tp_at_defer     = 0.0;
   g_oms_deferred[def_idx].failures        = 0;
   g_oms_deferred[def_idx].prune_ticks     = prev_prune;
   g_oms_deferred[def_idx].created_time    = (prev_created > 0 ? prev_created : now_u);
   g_oms_deferred[def_idx].last_rearm_time = 0;
   g_oms_deferred[def_idx].last_rearm_ms   = 0;
   g_oms_deferred_rev++;
  }

inline void Exec_UpdateBracketRearmState(const ulong ticket,
                                         const bool succeeded,
                                         const double applied_sl,
                                         const double applied_tp,
                                         const datetime attempt_time = 0,
                                         const bool count_failure = true,
                                         const ulong position_id = 0)
  {
   const int idx     = Exec_FindCachedPosIndexTagged(g_oms_positions, ticket, position_id);
   const ulong eff_t = (idx >= 0 && g_oms_positions[idx].ticket > 0 ? g_oms_positions[idx].ticket : ticket);
   const ulong eff_p = (position_id > 0 ? position_id : (idx >= 0 ? g_oms_positions[idx].position_id : 0));
   const int def_idx = Exec_FindDeferredIndex(eff_t, eff_p);

   if(succeeded)
     {
      if(def_idx >= 0)
         Exec_RemoveDeferredAt(def_idx);
      if(idx >= 0)
        {
         g_oms_positions[idx].bracket_deferred       = false;
         g_oms_positions[idx].desired_sl             = 0.0;
         g_oms_positions[idx].desired_tp             = 0.0;
         g_oms_positions[idx].tp_at_defer            = 0.0;
         g_oms_positions[idx].defer_created_time     = 0;
         g_oms_positions[idx].bracket_rearm_failures = 0;
         g_oms_positions[idx].last_rearm_time        = 0;
         g_oms_positions[idx].last_rearm_ms          = 0;
         if(applied_sl > 0.0)
            g_oms_positions[idx].sl = applied_sl;
         if(applied_tp > 0.0)
            g_oms_positions[idx].tp = applied_tp;
        }
     }
   else
     {
      const ulong try_ms = Platform_GetTickCountMs();
      if(def_idx >= 0)
        {
         if(count_failure && g_oms_deferred[def_idx].failures < 1000)
            g_oms_deferred[def_idx].failures++;
         if(attempt_time > 0)
            g_oms_deferred[def_idx].last_rearm_time = attempt_time;
         if(try_ms > 0)
            g_oms_deferred[def_idx].last_rearm_ms = try_ms;
         g_oms_deferred_rev++;
        }
      if(idx >= 0)
        {
         if(count_failure && g_oms_positions[idx].bracket_rearm_failures < 1000)
            g_oms_positions[idx].bracket_rearm_failures++;
         if(attempt_time > 0)
            g_oms_positions[idx].last_rearm_time = attempt_time;
         if(try_ms > 0)
            g_oms_positions[idx].last_rearm_ms = try_ms;
        }
     }
  }

inline int Exec_GetDeferredBrackets(DeferredBracket &out[])
  {
   const int n = ArraySize(g_oms_deferred);
   ArrayResize(out, n);
   for(int i = 0; i < n; ++i)
      out[i] = g_oms_deferred[i];
   return(n);
  }

inline void Exec_RestoreDeferredBrackets(const DeferredBracket &in[])
  {
   ArrayResize(g_oms_deferred, 0);
   const int n = ArraySize(in);
   int dropped = 0;
   int deduped = 0;
   int unresolved_kept = 0;
   for(int i = 0; i < n; ++i)
     {
      const DeferredBracket d = in[i];
      if(d.symbol == "" ||
         !TSB::IsFinite(d.desired_sl) || !TSB::IsFinite(d.desired_tp) ||
         !TSB::IsFinite(d.sl_at_defer) || !TSB::IsFinite(d.tp_at_defer) ||
         d.desired_sl < 0.0 || d.desired_tp < 0.0 ||
         d.sl_at_defer < 0.0 || d.tp_at_defer < 0.0 ||
         (d.desired_sl <= 0.0 && d.desired_tp <= 0.0) ||
         d.failures < 0 || d.failures > 1000 || d.prune_ticks < 0 || d.created_time < 0 || d.last_rearm_time < 0)
        {
         dropped++;
         continue;
        }
      const bool has_id = (d.ticket > 0 || d.position_id > 0);
      if(has_id)
        {
         const int existing = Exec_FindDeferredIndex(d.ticket, d.position_id, d.symbol);
         if(existing >= 0)
           {
            g_oms_deferred[existing] = d; // Keep-last: newer persisted state supersedes older row.
            deduped++;
            continue;
           }
        }
      else if(unresolved_kept >= 16)
        {
         dropped++;
         continue;
        }
      if(ArraySize(g_oms_deferred) >= TSB_DEFERRED_CAP)
        {
         dropped++;
         continue;
        }
      if(!has_id)
         unresolved_kept++;
      const int sz = ArraySize(g_oms_deferred);
      ArrayResize(g_oms_deferred, sz + 1, 16);
      g_oms_deferred[sz] = d;
     }
   if(dropped > 0 || deduped > 0)
      Kernel_Log("DEFER_RESTORE_SKIP", StringFormat("dropped=%d deduped=%d restored=%d", dropped, deduped, ArraySize(g_oms_deferred)));
   g_oms_dirty = true;
   g_oms_deferred_rev++;
  }

#endif // EXECUTION_RECONCILE_MQH
