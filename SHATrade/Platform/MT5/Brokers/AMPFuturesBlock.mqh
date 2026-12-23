//+------------------------------------------------------------------+
//| AMPFuturesBlock.mqh                                              |
//| Bucket 2 (optional): standalone AMP Futures broker adapter/preset|
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_BROKERS_AMP_MQH
#define PLATFORM_MT5_BROKERS_AMP_MQH

#include "../../../Core/Platform/PlatformContract.mqh"
#include "../../../Core/State/StateManager.mqh"
#include "../../../Core/Kernel/Kernel.types.mqh"

#define AMP_TP_COMMENT_PREFIX "AMP_TP|"

struct AMPFuturesConfig
  {
   bool   enabled;
   bool   apply_margin_cutoff;
   int    entry_cutoff_hour;
   int    entry_cutoff_min;
   int    flatten_hour;
   int    flatten_min;
   int    cme_break_start_hour;
   int    cme_break_start_min;
   int    cme_break_end_hour;
   int    cme_break_end_min;
   int    server_to_ct_offset_min;
   double margin_safety_mult;
   double min_margin_per_contract;
   bool   use_resting_limit_tp;
   int    expiry_block_days;
   int    expiry_flatten_hours;

   AMPFuturesConfig()
     {
      Reset();
     }

   void Reset()
     {
      enabled                 = false;
      apply_margin_cutoff     = true;
      entry_cutoff_hour       = 15;
      entry_cutoff_min        = 30;
      flatten_hour            = 15;
      flatten_min             = 45;
      cme_break_start_hour    = 16;
      cme_break_start_min     = 0;
      cme_break_end_hour      = 17;
      cme_break_end_min       = 0;
      server_to_ct_offset_min = 0;
      margin_safety_mult      = 2.0;
      min_margin_per_contract = 0.0;
      use_resting_limit_tp    = false;
      expiry_block_days       = 3;
      expiry_flatten_hours    = 24;
     }
  };

// AMP/CQG posts periodic "Correction [synchronization]" balance deals with no magic/position/volume.
inline bool AMP_IsSyncCorrectionDeal(const DealInfo &info)
  {
   return(info.magic == 0 && info.position_id == 0 && info.volume <= 0.0);
  }

inline bool AMP_IsTPOrderComment(const string comment)
  {
   return(StringSubstr(comment, 0, 7) == AMP_TP_COMMENT_PREFIX);
  }

inline ulong AMP_ParseTPTicket(const string comment)
  {
   if(!AMP_IsTPOrderComment(comment))
      return(0);
   const string raw = StringSubstr(comment, 7);
   if(raw == "")
      return(0);
   const long val = StringToInteger(raw);
   return(val > 0 ? (ulong)val : 0);
  }

inline void AMP_ApplyConfig(KernelConfig &cfg, const AMPFuturesConfig &amp)
  {
   if(!amp.enabled)
      return;

   cfg.asset_class                     = AC_Futures;
   cfg.pm_cfg.trail.trigger_price_mode = TPM_LastOrBidAsk;
   cfg.market_cfg.expiry_block_days    = amp.expiry_block_days;
   cfg.market_cfg.expiry_flatten_hours = amp.expiry_flatten_hours;

   if(amp.apply_margin_cutoff)
     {
      cfg.market_cfg.use_session_filter     = true;
      cfg.market_cfg.session_start_hour     = amp.cme_break_end_hour;
      cfg.market_cfg.session_start_min      = amp.cme_break_end_min;
      cfg.market_cfg.session_end_hour       = amp.flatten_hour;
      cfg.market_cfg.session_end_min        = amp.flatten_min;
      cfg.market_cfg.use_entry_cutoff       = true;
      cfg.market_cfg.entry_cutoff_hour      = amp.entry_cutoff_hour;
      cfg.market_cfg.entry_cutoff_min       = amp.entry_cutoff_min;
      cfg.market_cfg.use_daily_break        = true;
      cfg.market_cfg.daily_break_start_hour = amp.cme_break_start_hour;
      cfg.market_cfg.daily_break_start_min  = amp.cme_break_start_min;
      cfg.market_cfg.daily_break_end_hour   = amp.cme_break_end_hour;
      cfg.market_cfg.daily_break_end_min    = amp.cme_break_end_min;
      cfg.market_cfg.flatten_friday_only    = false;
      cfg.market_cfg.session_tz_offset_min  = amp.server_to_ct_offset_min;
      cfg.pm_cfg.flatten_on_session_end     = true;
     }

   Kernel_ApplyAssetClassProfile(cfg);
  }

// Decorator over CPlatformAdapterDecorator adding AMP margin buffer & optional resting Limit TP orders.
// Every inner call goes through m_inner (never Platform_*) to prevent recursion.
class CPlatformAdapterAMP : public CPlatformAdapterDecorator
  {
private:
   AMPFuturesConfig m_cfg;

   bool MatchesTPKey(const ulong parsed, const ulong key1, const ulong key2)
     {
      if(parsed == 0)
         return(false);
      return((key1 > 0 && parsed == key1) || (key2 > 0 && parsed == key2));
     }

   bool CanMutateSymbol(const string symbol)
     {
      if(!HasInner() || !m_inner.IsConnected() || !m_inner.IsTradeAllowed())
         return(false);
      bool bs_open = true;
      if(m_inner.IsSessionOpen(symbol, bs_open) && !bs_open)
         return(false);
      return(true);
     }

   RetInfo PlaceRestingTP(const string symbol,
                          const ulong pos_key,
                          const bool pos_is_long,
                          const double volume,
                          const double tp_price,
                          const ulong magic,
                          const FillPolicy filling,
                          const bool auto_filling)
     {
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "AMP_NO_INNER"));
      SendRequest tp_req;
      tp_req.symbol       = symbol;
      tp_req.side         = (pos_is_long ? ES_Short : ES_Long);
      tp_req.kind         = OK_Limit;
      tp_req.volume       = volume;
      tp_req.price        = tp_price;
      tp_req.sl           = 0.0;
      tp_req.tp           = 0.0;
      tp_req.deviation    = 0;
      tp_req.magic        = magic;
      tp_req.comment      = AMP_TP_COMMENT_PREFIX + IntegerToString((long)pos_key);
      tp_req.filling      = filling;
      tp_req.auto_filling = auto_filling;
      tp_req.expiration   = 0;
      SendResult tp_res;
      return(m_inner.SendOrder(tp_req, tp_res));
     }

   // Cancels all resting TP orders matching key1 or key2; propagates any broker cancel failure.
   RetInfo CancelTPOrdersForKeys(const ulong key1, const ulong key2, bool &canceled_any)
     {
      canceled_any = false;
      if(!HasInner() || (key1 == 0 && key2 == 0))
         return(RetOk("NO_TP"));
      OrderInfo orders[];
      const int n = m_inner.GetOpenOrders("", 0, false, orders);
      for(int i = 0; i < n; ++i)
        {
         const ulong parsed = AMP_ParseTPTicket(orders[i].comment);
         if(MatchesTPKey(parsed, key1, key2))
           {
            const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
            if(cr.code != RC_OK && cr.code != RC_SKIPPED)
               return(cr);
            canceled_any = true;
           }
        }
      return(RetOk("TP_CANCELED"));
     }

public:
   CPlatformAdapterAMP()
     {
      m_cfg.Reset();
     }

   void Configure(IPlatformAdapter *inner, const AMPFuturesConfig &cfg)
     {
      SetInner(inner);
      m_cfg = cfg;
     }

   void SetConfig(const AMPFuturesConfig &cfg)
     {
      m_cfg = cfg;
     }

   bool CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required)
     {
      margin_required = 0.0;
      if(!HasInner())
         return(false);
      if(!m_inner.CheckMargin(symbol, side, volume, price, margin_required))
         return(false);
      if(m_cfg.enabled)
        {
         if(m_cfg.margin_safety_mult > 1.0)
            margin_required *= m_cfg.margin_safety_mult;
         if(m_cfg.min_margin_per_contract > 0.0 && volume > 0.0)
            margin_required = MathMax(margin_required, volume * m_cfg.min_margin_per_contract);
        }
      return(true);
     }

   RetInfo SendOrder(const SendRequest &req, SendResult &out)
     {
      out.Reset();
      if(!HasInner())
        {
         out.ret = RetMake(RC_FATAL, 0, "AMP_NO_INNER");
         return(out.ret);
        }

      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp || req.kind != OK_Market || req.tp <= 0.0)
         return(m_inner.SendOrder(req, out));

      // AMP MT5 treats attached TP as Market-If-Touched; strip it and rest a true opposite Limit order.
      SendRequest inner_req = req;
      inner_req.tp = 0.0;
      const RetInfo r = m_inner.SendOrder(inner_req, out);
      if(r.code != RC_OK)
         return(r);

      ulong  pos_key     = out.position_ticket;
      ulong  pos_ticket  = out.position_ticket;
      double pos_vol     = (out.volume_filled > 0.0 ? out.volume_filled : req.volume);
      const bool req_long = (req.side == ES_Long);
      bool   pos_is_long = req_long;
      ulong  pos_magic   = req.magic;

      PositionInfo pos[];
      const int np = m_inner.GetOpenPositions(req.symbol, 0, false, pos);
      for(int i = 0; i < np; ++i)
        {
         if(pos[i].is_long != req_long)
            continue;
         const ulong pkey = TSB::PositionKey(pos[i]);
         if((pos_key > 0 && (pkey == pos_key || pos[i].ticket == pos_key)) ||
            (pos_key == 0 && (pos[i].magic == req.magic || np == 1)))
           {
            pos_key     = pkey;
            pos_ticket  = pos[i].ticket;
            pos_vol     = pos[i].volume;
            pos_is_long = pos[i].is_long;
            pos_magic   = pos[i].magic;
            break;
           }
        }

      if(pos_key == 0 || pos_vol <= 0.0)
        {
         RetInfo ok_deferred = r;
         ok_deferred.msg      = "OK_AMP_TP_DEFERRED";
         out.bracket_deferred = true;
         out.ret              = ok_deferred;
         return(ok_deferred);
        }

      bool canceled_any = false;
      const RetInfo cr = CancelTPOrdersForKeys(pos_key, pos_ticket, canceled_any);
      if(cr.code != RC_OK && cr.code != RC_SKIPPED)
        {
         RetInfo ok_deferred = r;
         ok_deferred.msg      = "OK_AMP_TP_DEFERRED";
         out.bracket_deferred = true;
         out.ret              = ok_deferred;
         return(ok_deferred);
        }

      const RetInfo tp_ret = PlaceRestingTP(req.symbol, pos_key, pos_is_long,
                                            pos_vol, req.tp, pos_magic,
                                            FP_RETURN, true);
      if(tp_ret.code != RC_OK)
        {
         // Entry already filled; never fail entry (prevents double-entry), defer TP to OMS/PM re-arm.
         RetInfo ok_deferred = r;
         ok_deferred.msg      = "OK_AMP_TP_DEFERRED";
         out.bracket_deferred = true;
         out.ret              = ok_deferred;
         return(ok_deferred);
        }
      return(r);
     }

   RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp)
     {
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "AMP_NO_INNER"));
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return(m_inner.ModifyPosition(ticket, sl, tp));

      PositionInfo positions[];
      const int np = m_inner.GetOpenPositions("", 0, false, positions);
      bool found_pos = false;
      PositionInfo pos;
      for(int i = 0; i < np; ++i)
        {
         if(positions[i].ticket == ticket || TSB::PositionKey(positions[i]) == ticket)
           {
            pos = positions[i];
            found_pos = true;
            break;
           }
        }

      const ulong tp_key = (found_pos ? TSB::PositionKey(pos) : ticket);
      const ulong live_ticket = (found_pos ? pos.ticket : ticket);
      bool sl_modified = false;
      RetInfo r = RetMake(RC_SKIPPED, 0, "NO_CHANGES");

      if(!found_pos || MathAbs(pos.sl - sl) > 1e-9 || MathAbs(pos.tp) > 1e-9)
        {
         r = m_inner.ModifyPosition(live_ticket, sl, 0.0);
         if(r.code == RC_SKIPPED && (r.msg == "POSITION_ALREADY_CLOSED" || r.last_error == 10036))
           {
            bool dummy = false;
            CancelTPOrdersForKeys(tp_key, live_ticket, dummy);
            return(r);
           }
         if(r.code != RC_OK && r.code != RC_SKIPPED)
            return(r);
         sl_modified = (r.code == RC_OK);
        }

      if(tp <= 0.0)
        {
         bool canceled = false;
         const RetInfo cr = CancelTPOrdersForKeys(tp_key, live_ticket, canceled);
         if(cr.code != RC_OK && cr.code != RC_SKIPPED)
            return(cr);
         if(sl_modified || canceled)
            return(RetOk(sl_modified ? "OK" : "AMP_TP_UPDATED"));
         return(r);
        }

      if(!found_pos)
         return(RetMake(RC_SKIPPED, 0, "POSITION_ALREADY_CLOSED"));

      const EntrySide expected_side = (pos.is_long ? ES_Short : ES_Long);
      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders("", 0, false, orders);
      bool match_exists = false;
      bool canceled_any = false;
      for(int i = 0; i < no; ++i)
        {
         const ulong parsed = AMP_ParseTPTicket(orders[i].comment);
         if(MatchesTPKey(parsed, tp_key, live_ticket))
           {
            if(!match_exists &&
               parsed == tp_key &&
               orders[i].side == expected_side &&
               MathAbs(orders[i].price_open - tp) <= 1e-9 &&
               MathAbs(orders[i].volume - pos.volume) <= 1e-9)
              {
               match_exists = true;
              }
            else
              {
               const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
               if(cr.code != RC_OK && cr.code != RC_SKIPPED)
                  return(cr);
               canceled_any = true;
              }
           }
        }
      if(!match_exists)
         return(PlaceRestingTP(pos.symbol, tp_key, pos.is_long, pos.volume, tp, pos.magic, FP_RETURN, true));
      if(sl_modified || canceled_any)
         return(RetOk(sl_modified ? "OK" : "AMP_TP_UPDATED"));
      return(r);
     }

   RetInfo ClosePosition(const ulong ticket, const int deviation_pts)
     {
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "AMP_NO_INNER"));
      if(m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         ulong pos_key = ticket;
         PositionInfo positions[];
         const int np = m_inner.GetOpenPositions("", 0, false, positions);
         for(int i = 0; i < np; ++i)
           {
            if(positions[i].ticket == ticket || TSB::PositionKey(positions[i]) == ticket)
              {
               pos_key = TSB::PositionKey(positions[i]);
               break;
              }
           }
         bool dummy = false;
         const RetInfo cr = CancelTPOrdersForKeys(pos_key, ticket, dummy);
         if(cr.code != RC_OK && cr.code != RC_SKIPPED)
            return(cr);
        }
      return(m_inner.ClosePosition(ticket, deviation_pts));
     }

   int GetOpenPositions(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[])
     {
      ArrayResize(out, 0);
      if(!HasInner())
         return(0);
      const int np = m_inner.GetOpenPositions(symbol_filter, magic_base, filter_magic, out);
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return(np);

      bool tp_matched[];
      ArrayResize(tp_matched, np);
      for(int p = 0; p < np; ++p)
         tp_matched[p] = false;

      const bool kill_active = State_IsKillActive();
      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders("", 0, false, orders);
      for(int i = 0; i < no; ++i)
        {
         if(!AMP_IsTPOrderComment(orders[i].comment))
            continue;
         if(symbol_filter != "" && orders[i].symbol != symbol_filter)
            continue;

         const ulong tp_key = AMP_ParseTPTicket(orders[i].comment);
         if(tp_key == 0)
            continue;

         const bool can_mutate = CanMutateSymbol(orders[i].symbol);
         int match_idx = -1;
         for(int p = 0; p < np; ++p)
           {
            if(TSB::PositionKey(out[p]) == tp_key || out[p].ticket == tp_key)
              {
               match_idx = p;
               break;
              }
           }

         if(match_idx >= 0)
           {
            // Cancel duplicate resting TP orders immediately to prevent double-fill netting reversal.
            if(tp_matched[match_idx])
              {
               if(can_mutate)
                 {
                  const RetInfo dr = m_inner.CancelOrder(orders[i].ticket);
                  if(dr.code != RC_OK && dr.code != RC_SKIPPED)
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=DEDUP rc=%s",
                                orders[i].symbol, orders[i].ticket, TSB::RCToString(dr.code)));
                 }
               continue;
              }

            const EntrySide expected_side = (out[match_idx].is_long ? ES_Short : ES_Long);
            const bool vol_ok  = (MathAbs(orders[i].volume - out[match_idx].volume) <= 1e-9);
            const bool side_ok = (orders[i].side == expected_side);
            if(vol_ok && side_ok)
              {
               tp_matched[match_idx] = true;
               out[match_idx].tp = orders[i].price_open;
              }
            else if(can_mutate)
              {
               const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
               if(cr.code != RC_OK && cr.code != RC_SKIPPED)
                 {
                  Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=CANCEL rc=%s",
                             orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
                 }
               else if(side_ok && !kill_active)
                 {
                  // Netting partial close/scale-in drifted volume: replace TP only when Kill is inactive & side matches.
                  const ulong live_key = TSB::PositionKey(out[match_idx]);
                  const RetInfo pr = PlaceRestingTP(out[match_idx].symbol, live_key, out[match_idx].is_long,
                                                    out[match_idx].volume, orders[i].price_open,
                                                    out[match_idx].magic, FP_RETURN, true);
                  if(pr.code == RC_OK)
                    {
                     tp_matched[match_idx] = true;
                     out[match_idx].tp = orders[i].price_open;
                    }
                  else
                    {
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s key=%llu op=REPLACE rc=%s msg=%s",
                                out[match_idx].symbol, live_key, TSB::RCToString(pr.code), pr.msg));
                    }
                 }
              }
           }
         else if(can_mutate && (!filter_magic || TSB::IsOwnedMagic(orders[i].magic, magic_base)))
           {
            PositionInfo all_sym[];
            const int na = m_inner.GetOpenPositions(orders[i].symbol, 0, false, all_sym);
            bool alive_unfiltered = false;
            for(int a = 0; a < na; ++a)
              {
               if(TSB::PositionKey(all_sym[a]) == tp_key || all_sym[a].ticket == tp_key)
                 {
                  alive_unfiltered = true;
                  break;
                 }
              }
            if(!alive_unfiltered)
               m_inner.CancelOrder(orders[i].ticket);
           }
        }
      return(np);
     }

   int GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[])
     {
      ArrayResize(out, 0);
      if(!HasInner())
         return(0);
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return(m_inner.GetOpenOrders(symbol_filter, magic_base, filter_magic, out));

      OrderInfo raw[];
      const int nr = m_inner.GetOpenOrders(symbol_filter, magic_base, filter_magic, raw);
      int kept = 0;
      ArrayResize(out, nr);
      for(int i = 0; i < nr; ++i)
        {
         if(AMP_IsTPOrderComment(raw[i].comment))
            continue;
         out[kept++] = raw[i];
        }
      ArrayResize(out, kept);
      return(kept);
     }

   bool GetDealInfo(const ulong deal_ticket, DealInfo &out)
     {
      out.Reset();
      if(!HasInner())
         return(false);
      if(!m_inner.GetDealInfo(deal_ticket, out))
         return(false);
      if(m_cfg.enabled && AMP_IsSyncCorrectionDeal(out))
        {
         out.Reset();
         return(false);
        }
      return(true);
     }
  };

static CPlatformAdapterAMP g_amp_adapter;

inline void AMP_Unbind()
  {
   if(g_platform_adapter == GetPointer(g_amp_adapter))
     {
      Platform_SetAdapter(g_amp_adapter.Inner());
      g_amp_adapter.ClearInner();
     }
  }

inline void AMP_Bind(const AMPFuturesConfig &amp)
  {
   if(!amp.enabled)
     {
      AMP_Unbind();
      return;
     }
   if(!Platform_HasAdapter())
      return;
   if(g_platform_adapter != GetPointer(g_amp_adapter))
     {
      g_amp_adapter.Configure(g_platform_adapter, amp);
      Platform_SetAdapter(GetPointer(g_amp_adapter));
     }
   else
     {
      g_amp_adapter.SetConfig(amp);
     }
  }

#endif // PLATFORM_MT5_BROKERS_AMP_MQH
