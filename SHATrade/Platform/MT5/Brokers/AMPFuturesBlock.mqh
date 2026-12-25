//+------------------------------------------------------------------+
//| AMPFuturesBlock.mqh                                              |
//| Bucket 2 (optional): standalone AMP Futures broker adapter/preset|
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_BROKERS_AMP_MQH
#define PLATFORM_MT5_BROKERS_AMP_MQH

#include "../../../Core/Platform/PlatformContract.mqh"
#include "../../../Core/Shared/TSB.logger.mqh"
#include "../../../Core/Kernel/Kernel.types.mqh"

#define AMP_TP_COMMENT_PREFIX "AMP_TP|"

struct AMPFuturesConfig
  {
   bool   enabled;
   bool   apply_margin_cutoff;
   int    entry_cutoff_min;
   int    flatten_min;
   int    cme_break_start_min;
   int    cme_break_end_min;
   int    server_to_ct_offset_min;
   double margin_safety_mult;
   double min_margin_per_contract;
   bool   use_resting_limit_tp;
   int    expiry_block_days;
   int    expiry_flatten_hours;
   ulong  magic_base;

   AMPFuturesConfig()
     {
      Reset();
     }

   void Reset()
     {
      enabled                 = false;
      apply_margin_cutoff     = true;
      entry_cutoff_min        = 930;  // 15:30 CT
      flatten_min             = 945;  // 15:45 CT
      cme_break_start_min     = 960;  // 16:00 CT
      cme_break_end_min       = 1020; // 17:00 CT
      server_to_ct_offset_min = 0;
      margin_safety_mult      = 2.0;
      min_margin_per_contract = 0.0;
      use_resting_limit_tp    = false;
      expiry_block_days       = 3;
      expiry_flatten_hours    = 24;
      magic_base              = 0;
     }
  };

// AMP/CQG posts periodic "Correction [synchronization]" balance deals with no magic/position/volume.
inline bool AMP_IsSyncCorrectionDeal(const DealInfo &info)
  {
   return(info.magic == 0 && info.position_id == 0 && info.volume <= 0.0);
  }

// V463-09: Async cancel (RR_AcceptedAsync) is NOT confirmed cancelled; treat only sync OK/SKIPPED as confirmed.
inline bool AMP_IsCancelConfirmed(const RetInfo &cr)
  {
   return(cr.reason != RR_AcceptedAsync && (cr.code == RC_OK || cr.code == RC_SKIPPED));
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
   if(cfg.market_cfg.expiry_block_days <= 0)
      cfg.market_cfg.expiry_block_days = amp.expiry_block_days;
   if(cfg.market_cfg.expiry_flatten_hours <= 0)
      cfg.market_cfg.expiry_flatten_hours = amp.expiry_flatten_hours;

   if(amp.apply_margin_cutoff)
     {
      if(cfg.market_cfg.use_session_filter || cfg.market_cfg.use_entry_cutoff || cfg.market_cfg.use_daily_break)
         Kernel_Log("AMP_CONFIG_OVERRIDE", StringFormat("reason=apply_margin_cutoff cutoff=%d flatten=%d tz=%d",
                      amp.entry_cutoff_min, amp.flatten_min, amp.server_to_ct_offset_min));
      cfg.market_cfg.use_session_filter    = true;
      cfg.market_cfg.session_start_min     = amp.cme_break_end_min;
      cfg.market_cfg.session_end_min       = amp.flatten_min;
      cfg.market_cfg.use_entry_cutoff      = true;
      cfg.market_cfg.entry_cutoff_min      = amp.entry_cutoff_min;
      cfg.market_cfg.use_daily_break       = true;
      cfg.market_cfg.daily_break_start_min = amp.cme_break_start_min;
      cfg.market_cfg.daily_break_end_min   = amp.cme_break_end_min;
      cfg.market_cfg.flatten_friday_only   = false;
      cfg.market_cfg.friday_flatten_min    = -1;
      cfg.market_cfg.session_tz_offset_min = amp.server_to_ct_offset_min;
      cfg.pm_cfg.flatten_on_session_end    = true;
     }

   Kernel_ApplyAssetClassProfile(cfg);
  }

// Decorator over CPlatformAdapterDecorator adding AMP margin buffer & optional resting Limit TP orders.
// Every inner call goes through m_inner (never Platform_*) to prevent recursion.
struct AMPPendingTPRearm
  {
   ulong    pos_key;
   string   symbol;
   double   tp_price;
   ulong    magic;
   int      failures;
   datetime created_time;
   datetime last_try_time;
   ulong    last_try_ms;
   ulong    recorded_seq;
   long     placed_day;

   void Reset()
     {
      pos_key       = 0;
      symbol        = "";
      tp_price      = 0.0;
      magic         = 0;
      failures      = 0;
      created_time  = 0;
      last_try_time = 0;
      last_try_ms   = 0;
      recorded_seq  = 0;
      placed_day    = 0;
     }
  };

class CPlatformAdapterAMP : public CPlatformAdapterDecorator
  {
private:
   AMPFuturesConfig  m_cfg;
   AMPPendingTPRearm m_pending_tp[];
   AMPPendingTPRearm m_active_tp[];
   ulong             m_poll_seq;
   bool              m_has_read_override;
   bool              m_last_read_ok_override;
   bool              m_deinit_sweep_pending;
   ulong             m_deinit_sweep_magic;
   bool              m_reverse_suspect_halt;

   long CurrentServerDay()
     {
      if(!HasInner())
         return(0);
      const datetime t = m_inner.GetServerTime();
      if(t <= 0)
         return(0);
      return((long)t / 86400);
     }

   void RecordActiveTP(const ulong pos_key, const string sym, const double tp_px, const ulong magic)
     {
      if(pos_key == 0 || sym == "" || !TSB::IsFinite(tp_px) || tp_px <= 0.0)
         return;
      const long cur_day = CurrentServerDay();
      const int n = ArraySize(m_active_tp);
      for(int i = 0; i < n; ++i)
        {
         if(m_active_tp[i].pos_key == pos_key)
           {
            m_active_tp[i].symbol     = sym;
            m_active_tp[i].tp_price   = tp_px;
            m_active_tp[i].magic      = magic;
            if(cur_day > 0)
               m_active_tp[i].placed_day = cur_day;
            return;
           }
        }
      if(n >= 64)
        {
         if(HasInner())
           {
            PositionInfo cur_pos[];
            const int cnp = m_inner.GetOpenPositions("", 0, false, cur_pos);
            if(cnp >= 0 && m_inner.LastReadOk())
              {
               for(int i = ArraySize(m_active_tp) - 1; i >= 0; --i)
                 {
                  bool still_open = false;
                  for(int p = 0; p < cnp; ++p)
                    {
                     if(TSB::PositionKey(cur_pos[p]) == m_active_tp[i].pos_key || cur_pos[p].ticket == m_active_tp[i].pos_key)
                       { still_open = true; break; }
                    }
                  if(!still_open)
                     ClearActiveTP(m_active_tp[i].pos_key);
                 }
              }
           }
         if(ArraySize(m_active_tp) >= 64)
           {
            Kernel_Log("AMP_TP_TRACK_CAP_HIT", StringFormat("list=active cap=64 sym=%s key=%llu", sym, pos_key));
            return;
           }
        }
      const int ins = ArraySize(m_active_tp);
      ArrayResize(m_active_tp, ins + 1);
      m_active_tp[ins].Reset();
      m_active_tp[ins].pos_key    = pos_key;
      m_active_tp[ins].symbol     = sym;
      m_active_tp[ins].tp_price   = tp_px;
      m_active_tp[ins].magic      = magic;
      m_active_tp[ins].placed_day = cur_day;
     }

   void ClearActiveTP(const ulong pos_key, const ulong key2 = 0)
     {
      for(int i = ArraySize(m_active_tp) - 1; i >= 0; --i)
        {
         const ulong k = m_active_tp[i].pos_key;
         if((pos_key > 0 && k == pos_key) || (key2 > 0 && k == key2))
           {
            const int n = ArraySize(m_active_tp);
            for(int j = i + 1; j < n; ++j)
               m_active_tp[j - 1] = m_active_tp[j];
            ArrayResize(m_active_tp, n - 1);
           }
        }
     }

   int FindActiveTPIndex(const ulong pos_key)
     {
      for(int i = 0; i < ArraySize(m_active_tp); ++i)
        {
         if(m_active_tp[i].pos_key == pos_key)
            return(i);
        }
      return(-1);
     }

   void RecordPendingTP(const ulong pos_key, const string sym, const double tp_px, const ulong magic, const ulong seq = 0)
     {
      if(pos_key == 0 || sym == "" || !TSB::IsFinite(tp_px) || tp_px <= 0.0)
         return;
      const int n = ArraySize(m_pending_tp);
      for(int i = 0; i < n; ++i)
        {
         if(m_pending_tp[i].pos_key == pos_key)
           {
            m_pending_tp[i].symbol       = sym;
            m_pending_tp[i].tp_price     = tp_px;
            m_pending_tp[i].magic        = magic;
            m_pending_tp[i].recorded_seq = seq;
            return;
           }
        }
      if(n >= 64)
        {
         if(HasInner())
           {
            PositionInfo cur_pos[];
            const int cnp = m_inner.GetOpenPositions("", 0, false, cur_pos);
            if(cnp >= 0 && m_inner.LastReadOk())
              {
               for(int i = ArraySize(m_pending_tp) - 1; i >= 0; --i)
                 {
                  bool still_open = false;
                  for(int p = 0; p < cnp; ++p)
                    {
                     if(TSB::PositionKey(cur_pos[p]) == m_pending_tp[i].pos_key || cur_pos[p].ticket == m_pending_tp[i].pos_key)
                       { still_open = true; break; }
                    }
                  if(!still_open)
                     ClearPendingTP(m_pending_tp[i].pos_key);
                 }
              }
           }
         if(ArraySize(m_pending_tp) >= 64)
           {
            Kernel_Log("AMP_TP_TRACK_CAP_HIT", StringFormat("list=pending cap=64 sym=%s key=%llu", sym, pos_key));
            return;
           }
        }
      const int ins = ArraySize(m_pending_tp);
      ArrayResize(m_pending_tp, ins + 1);
      m_pending_tp[ins].Reset();
      m_pending_tp[ins].pos_key      = pos_key;
      m_pending_tp[ins].symbol       = sym;
      m_pending_tp[ins].tp_price     = tp_px;
      m_pending_tp[ins].magic        = magic;
      m_pending_tp[ins].recorded_seq = seq;
     }

   void ClearPendingTP(const ulong pos_key, const ulong key2 = 0)
     {
      for(int i = ArraySize(m_pending_tp) - 1; i >= 0; --i)
        {
         const ulong k = m_pending_tp[i].pos_key;
         if((pos_key > 0 && k == pos_key) || (key2 > 0 && k == key2))
           {
            const int n = ArraySize(m_pending_tp);
            for(int j = i + 1; j < n; ++j)
               m_pending_tp[j - 1] = m_pending_tp[j];
            ArrayResize(m_pending_tp, n - 1);
           }
        }
     }

   int RecordPendingTPFailure(const int pidx, const datetime now_t, const ulong now_ms, const bool force_clear = false)
     {
      m_pending_tp[pidx].failures++;
      m_pending_tp[pidx].last_try_time = now_t;
      m_pending_tp[pidx].last_try_ms   = now_ms;
      const int fails = m_pending_tp[pidx].failures;
      if(force_clear)
         ClearPendingTP(m_pending_tp[pidx].pos_key);
      else if(fails >= 5 && (fails % 5) == 0)
         Kernel_Log("AMP_TP_REARM_EXHAUSTED", StringFormat("sym=%s key=%llu fails=%d backoff=active",
                      m_pending_tp[pidx].symbol, m_pending_tp[pidx].pos_key, fails));
      return(fails);
     }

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
      bool bs_open = false;
      if(!m_inner.IsSessionOpen(symbol, bs_open) || !bs_open)
         return(false);
      return(true);
     }

   bool FindPositionByKey(const string symbol_filter, const ulong key, PositionInfo &out)
     {
      out.Reset();
      if(!HasInner() || key == 0)
         return(false);
      PositionInfo positions[];
      const int np = m_inner.GetOpenPositions(symbol_filter, 0, false, positions);
      for(int i = 0; i < np; ++i)
        {
         if(positions[i].ticket == key || TSB::PositionKey(positions[i]) == key)
           {
            out = positions[i];
            return(true);
           }
        }
      return(false);
     }

   RetInfo MakeTPDeferred(const RetInfo &base_ret, SendResult &out)
     {
      RetInfo ok_deferred  = base_ret;
      ok_deferred.msg      = "OK_AMP_TP_DEFERRED";
      out.bracket_deferred = true;
      out.ret              = ok_deferred;
      return(ok_deferred);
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
      tp_req.filling        = filling;
      tp_req.auto_filling   = auto_filling;
      tp_req.expiration     = 0;
      tp_req.day_expiration      = true;
      tp_req.reduce_only         = true;
      tp_req.parent_position_key = pos_key;
      SendResult tp_res;
      const RetInfo sr = m_inner.SendOrder(tp_req, tp_res);
      if(sr.reason == RR_AmbiguousSend)
        {
         Kernel_Log("AMP_TP_SEND_AMBIGUOUS", StringFormat("sym=%s key=%llu msg=%s", symbol, pos_key, sr.msg));
         RecordPendingTP(pos_key, symbol, tp_price, magic, m_poll_seq);
         return(sr);
        }
      if(sr.code == RC_OK)
        {
         PositionInfo recheck;
         const bool still_open = FindPositionByKey(symbol, pos_key, recheck);
         if(!m_inner.LastReadOk())
           {
            // Fail-closed: if we cannot confirm the parent position still exists, cancel the resting TP and defer re-arm.
            if(tp_res.order_ticket > 0)
              {
               const RetInfo rc_fail = m_inner.CancelOrder(tp_res.order_ticket);
               if(!AMP_IsCancelConfirmed(rc_fail))
                  Kernel_Log("AMP_TP_CANCEL_UNCONFIRMED", StringFormat("site=recheck sym=%s ord=%llu rc=%s", symbol, tp_res.order_ticket, TSB::RCToString(rc_fail.code)));
              }
            else
              {
               bool dummy_r = false;
               CancelTPOrdersForKeys(pos_key, pos_key, magic, dummy_r, symbol);
              }
            RecordPendingTP(pos_key, symbol, tp_price, magic, m_poll_seq);
            Kernel_Log("AMP_TP_RECHECK_READ_FAIL", StringFormat("sym=%s key=%llu ord=%llu", symbol, pos_key, tp_res.order_ticket));
            return(RetMake(RC_RETRYABLE, m_inner.GetLastErrorCode(), "AMP_TP_RECHECK_READ_FAIL"));
           }
         const bool vol_mismatch = (still_open && MathAbs(recheck.volume - volume) > 1e-9);
         if(!still_open || recheck.is_long != pos_is_long || vol_mismatch)
           {
            RetInfo cr;
            if(tp_res.order_ticket > 0)
               cr = m_inner.CancelOrder(tp_res.order_ticket);
            else
              {
               bool dummy_c = false;
               cr = CancelTPOrdersForKeys(pos_key, pos_key, magic, dummy_c, symbol);
              }
            if(cr.reason == RR_AcceptedAsync)
              {
               if(still_open && recheck.is_long == pos_is_long)
                  RecordPendingTP(pos_key, symbol, tp_price, magic, m_poll_seq);
               Kernel_Log("AMP_TP_POST_PLACE_CANCEL_ASYNC", StringFormat("sym=%s key=%llu ord=%llu", symbol, pos_key, tp_res.order_ticket));
               return(RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC"));
              }
            if(cr.code == RC_SKIPPED)
              {
               // Order already gone before cancel: check whether it filled into an unintended reverse position.
               PositionInfo rev_chk[];
               int n_rev = m_inner.GetOpenPositions(symbol, 0, false, rev_chk);
               if(!m_inner.LastReadOk())
                  n_rev = m_inner.GetOpenPositions(symbol, 0, false, rev_chk);
               bool suspect_reverse = (!m_inner.LastReadOk());
               if(suspect_reverse)
                  Kernel_Log("AMP_TP_POST_PLACE_FILL_SUSPECT", StringFormat("sym=%s key=%llu ord=%llu reason=READ_FAIL halt=1",
                               symbol, pos_key, tp_res.order_ticket));
               if(!suspect_reverse)
                 {
                  for(int ri = 0; ri < n_rev; ++ri)
                    {
                     if(rev_chk[ri].is_long != pos_is_long && (magic == 0 || rev_chk[ri].magic == magic))
                       {
                        suspect_reverse = true;
                        Kernel_Log("AMP_TP_POST_PLACE_FILL_SUSPECT", StringFormat("sym=%s key=%llu ord=%llu rev_ticket=%llu rev_vol=%.2f halt=1",
                                     symbol, pos_key, tp_res.order_ticket, rev_chk[ri].ticket, rev_chk[ri].volume));
                        break;
                       }
                    }
                 }
               if(suspect_reverse)
                 {
                  ClearPendingTP(pos_key);
                  ClearActiveTP(pos_key);
                  m_reverse_suspect_halt = true;
                  return(RetMakeReason(RC_FATAL, cr.last_error, RR_AmbiguousSend, "AMP_TP_REVERSE_SUSPECT"));
                 }
              }
            if(!AMP_IsCancelConfirmed(cr))
              {
               if(still_open && recheck.is_long == pos_is_long)
                  RecordPendingTP(pos_key, symbol, tp_price, magic, m_poll_seq);
               Kernel_Log("AMP_TP_POST_PLACE_CANCEL_FAIL", StringFormat("sym=%s key=%llu ord=%llu msg=%s",
                          symbol, pos_key, tp_res.order_ticket, cr.msg));
               return(cr);
              }
            if(vol_mismatch && still_open && recheck.is_long == pos_is_long)
              {
               RecordPendingTP(pos_key, symbol, tp_price, magic, m_poll_seq);
               Kernel_Log("AMP_TP_POST_PLACE_CANCEL", StringFormat("sym=%s key=%llu ord=%llu reason=VOL_MISMATCH",
                            symbol, pos_key, tp_res.order_ticket));
               return(RetMake(RC_RETRYABLE, 0, "AMP_TP_VOL_MISMATCH_RETRY"));
              }
            ClearActiveTP(pos_key);
            Kernel_Log("AMP_TP_POST_PLACE_CANCEL", StringFormat("sym=%s key=%llu ord=%llu reason=POS_GONE",
                         symbol, pos_key, tp_res.order_ticket));
            return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "AMP_TP_POS_CLOSED_POST_PLACE"));
           }
         RecordActiveTP(pos_key, symbol, tp_price, magic);
        }
      return(sr);
     }

   // Cancels all resting TP orders matching key1 or key2 (scoped to owner_magic when known).
   RetInfo CancelTPOrdersForKeys(const ulong key1, const ulong key2, const ulong owner_magic, bool &canceled_any,
                                 const string symbol_filter = "")
     {
      canceled_any = false;
      if(!HasInner() || (key1 == 0 && key2 == 0))
         return(RetOk("NO_TP"));
      OrderInfo orders[];
      const int n = m_inner.GetOpenOrders(symbol_filter, 0, false, orders);
      if(!m_inner.LastReadOk())
         return(RetMake(RC_RETRYABLE, m_inner.GetLastErrorCode(), "AMP_ORD_READ_FAILED"));
      for(int i = 0; i < n; ++i)
        {
         if(owner_magic > 0)
           {
            if(orders[i].magic != owner_magic)
               continue;
           }
         else if(m_cfg.magic_base > 0)
           {
            if(!TSB::IsOwnedMagic(orders[i].magic, m_cfg.magic_base))
               continue;
           }
         else
           {
            // V463-10: Fail closed when both owner_magic and m_cfg.magic_base are 0 (never cancel unowned orders).
            continue;
           }
         const ulong parsed = AMP_ParseTPTicket(orders[i].comment);
         if(MatchesTPKey(parsed, key1, key2))
           {
            const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
            if(!AMP_IsCancelConfirmed(cr))
               return(cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
            canceled_any = true;
           }
        }
      return(RetOk("TP_CANCELED"));
     }

public:
   CPlatformAdapterAMP()
     {
      m_cfg.Reset();
      m_poll_seq = 0;
      m_has_read_override = false;
      m_last_read_ok_override = false;
      m_deinit_sweep_pending = false;
      m_deinit_sweep_magic = 0;
      m_reverse_suspect_halt = false;
     }

   void Configure(IPlatformAdapter *inner, const AMPFuturesConfig &cfg)
     {
      SetInner(inner);
      m_cfg = cfg;
      m_has_read_override = false;
     }

   void SetConfig(const AMPFuturesConfig &cfg)
     {
      m_cfg = cfg;
      m_has_read_override = false;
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
      if(m_reverse_suspect_halt && !req.reduce_only)
        {
         out.ret = RetMakeReason(RC_FATAL, 0, RR_AmbiguousSend, "AMP_TP_REVERSE_SUSPECT_HALT");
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

      ulong  pos_key      = out.position_ticket;
      ulong  pos_ticket   = out.position_ticket;
      double pos_vol      = (out.volume_filled > 0.0 ? out.volume_filled : req.volume);
      const bool req_long = (req.side == ES_Long);
      bool   pos_is_long  = req_long;
      ulong  pos_magic    = req.magic;

      bool pos_resolved = false;
      PositionInfo matched;
      if(pos_key > 0 && FindPositionByKey(req.symbol, pos_key, matched))
        {
         if(matched.is_long == req_long)
           {
            pos_key      = TSB::PositionKey(matched);
            pos_ticket   = matched.ticket;
            pos_vol      = matched.volume;
            pos_is_long  = matched.is_long;
            pos_magic    = matched.magic;
            pos_resolved = true;
           }
         else
           {
            pos_key = 0;
           }
        }
      else if(pos_key == 0)
        {
         PositionInfo pos[];
         const int np = m_inner.GetOpenPositions(req.symbol, 0, false, pos);
         int match_count = 0;
         int match_idx   = -1;
         int exact_idx   = -1;
         for(int i = 0; i < np; ++i)
           {
            if(pos[i].is_long != req_long || pos[i].magic != req.magic)
               continue;
            if(out.order_ticket > 0 &&
               (pos[i].ticket == out.order_ticket || TSB::PositionKey(pos[i]) == out.order_ticket))
              {
               exact_idx = i;
               break;
              }
            match_count++;
            match_idx = i;
           }
         const int chosen = (exact_idx >= 0 ? exact_idx : ((match_count == 1 && !(out.accepted_async && out.deal_ticket == 0)) ? match_idx : -1));
         if(chosen >= 0)
           {
            pos_key      = TSB::PositionKey(pos[chosen]);
            pos_ticket   = pos[chosen].ticket;
            pos_vol      = pos[chosen].volume;
            pos_is_long  = pos[chosen].is_long;
            pos_magic    = pos[chosen].magic;
            pos_resolved = true;
           }
        }

      if(!pos_resolved || pos_key == 0 || pos_vol <= 0.0)
         return(MakeTPDeferred(r, out));

      bool canceled_any = false;
      const RetInfo cr = CancelTPOrdersForKeys(pos_key, pos_ticket, pos_magic, canceled_any);
      if(!AMP_IsCancelConfirmed(cr))
        {
         RecordPendingTP(pos_key, req.symbol, req.tp, pos_magic, 0);
         return(MakeTPDeferred(r, out));
        }

      const RetInfo tp_ret = PlaceRestingTP(req.symbol, pos_key, pos_is_long,
                                            pos_vol, req.tp, pos_magic,
                                            FP_RETURN, true);
      if(tp_ret.code != RC_OK)
        {
         if(tp_ret.msg == "AMP_TP_REVERSE_SUSPECT")
           {
            out.ret = tp_ret;
            return(tp_ret);
           }
         if(tp_ret.reason != RR_PositionClosed)
            RecordPendingTP(pos_key, req.symbol, req.tp, pos_magic, 0);
         return(MakeTPDeferred(r, out));
        }
      return(r);
     }

   RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp)
     {
      m_has_read_override = false;
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "AMP_NO_INNER"));
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return(m_inner.ModifyPosition(ticket, sl, tp));

      PositionInfo pos;
      const bool found_pos = FindPositionByKey("", ticket, pos);
      if(!found_pos && !m_inner.LastReadOk())
         return(RetMake(RC_RETRYABLE, m_inner.GetLastErrorCode(), "AMP_POS_READ_FAILED"));
      const ulong tp_key      = (found_pos ? TSB::PositionKey(pos) : ticket);
      const ulong live_ticket = (found_pos ? pos.ticket : ticket);
      const ulong owner_magic = (found_pos ? pos.magic : 0);
      bool sl_modified = false;
      RetInfo r = RetMakeReason(RC_SKIPPED, 0, RR_NoChanges, "NO_CHANGES");

      if(!found_pos || MathAbs(pos.sl - sl) > 1e-9 || MathAbs(pos.tp) > 1e-9)
        {
         r = m_inner.ModifyPosition(live_ticket, sl, 0.0);
         if(r.code == RC_SKIPPED && (r.reason == RR_PositionClosed || r.last_error == 10036))
           {
            ClearPendingTP(tp_key, live_ticket);
            ClearActiveTP(tp_key, live_ticket);
            bool dummy = false;
            CancelTPOrdersForKeys(tp_key, live_ticket, owner_magic, dummy, (found_pos ? pos.symbol : ""));
            return(r);
           }
         if(r.code != RC_OK && r.code != RC_SKIPPED)
            return(r);
         sl_modified = (r.code == RC_OK);
        }

      if(tp <= 0.0)
        {
         ClearPendingTP(tp_key, live_ticket);
            ClearActiveTP(tp_key, live_ticket);
         bool canceled = false;
         const RetInfo cr = CancelTPOrdersForKeys(tp_key, live_ticket, owner_magic, canceled, (found_pos ? pos.symbol : ""));
         if(cr.code != RC_OK && cr.code != RC_SKIPPED)
            return(cr);
         if(sl_modified || canceled)
            return(RetOk(sl_modified ? "OK" : "AMP_TP_UPDATED"));
         return(r);
        }

      if(!found_pos)
         return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POSITION_ALREADY_CLOSED"));

      const EntrySide expected_side = (pos.is_long ? ES_Short : ES_Long);
      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders(pos.symbol, 0, false, orders);
      if(!m_inner.LastReadOk())
         return(RetMake(RC_RETRYABLE, m_inner.GetLastErrorCode(), "AMP_ORD_READ_FAILED"));
      bool match_exists = false;
      bool canceled_any = false;
      for(int i = 0; i < no; ++i)
        {
         if(owner_magic > 0)
           {
            if(orders[i].magic != owner_magic)
               continue;
           }
         else if(m_cfg.magic_base > 0)
           {
            if(!TSB::IsOwnedMagic(orders[i].magic, m_cfg.magic_base))
               continue;
           }
         else
           {
            continue;
           }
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
               RecordActiveTP(tp_key, pos.symbol, tp, pos.magic);
              }
            else
              {
               const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
               if(!AMP_IsCancelConfirmed(cr))
                  return(cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
               if(cr.code == RC_SKIPPED)
                 {
                  PositionInfo rechk_m;
                  const bool still_m = FindPositionByKey(pos.symbol, tp_key, rechk_m);
                  if(!m_inner.LastReadOk())
                     return(RetMake(RC_RETRYABLE, m_inner.GetLastErrorCode(), "AMP_MODIFY_RECHECK_READ_FAIL"));
                  if(!still_m || rechk_m.is_long != pos.is_long || MathAbs(rechk_m.volume - pos.volume) > 1e-9)
                    {
                     ClearPendingTP(tp_key, live_ticket);
                     ClearActiveTP(tp_key, live_ticket);
                     return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "AMP_TP_POS_CHANGED_ON_CANCEL"));
                    }
                 }
               canceled_any = true;
              }
           }
        }
      if(!match_exists)
        {
         const RetInfo pr = PlaceRestingTP(pos.symbol, tp_key, pos.is_long, pos.volume, tp, pos.magic, FP_RETURN, true);
         if(pr.code == RC_OK)
            ClearPendingTP(tp_key);
         else if(pr.msg != "AMP_TP_REVERSE_SUSPECT" && pr.reason != RR_PositionClosed)
            RecordPendingTP(tp_key, pos.symbol, tp, pos.magic, 0);
         return(pr);
        }
      if(sl_modified || canceled_any)
         return(RetOk(sl_modified ? "OK" : "AMP_TP_UPDATED"));
      return(r);
     }

   RetInfo ClosePosition(const ulong ticket, const int deviation_pts)
     {
      m_has_read_override = false;
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "AMP_NO_INNER"));
      ulong  pos_key = ticket;
      ulong  owner_magic = 0;
      string pos_sym = "";
      bool   pos_read_ok = true;
      bool   tp_cancel_failed = false;
      bool   tp_canceled_pre_close = false;
      double saved_tp_px = 0.0;
      if(m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         PositionInfo pos;
         const bool found_pos = FindPositionByKey("", ticket, pos);
         pos_read_ok = (found_pos || m_inner.LastReadOk());
         if(found_pos)
           {
            pos_key     = TSB::PositionKey(pos);
            owner_magic = pos.magic;
            pos_sym     = pos.symbol;
           }
         const int aidx_pre = FindActiveTPIndex(pos_key);
         if(aidx_pre >= 0)
            saved_tp_px = m_active_tp[aidx_pre].tp_price;
         if(pos_read_ok)
           {
            const RetInfo cr = CancelTPOrdersForKeys(pos_key, ticket, owner_magic, tp_canceled_pre_close, pos_sym);
            if(!AMP_IsCancelConfirmed(cr))
              {
               tp_cancel_failed = true;
               // Never block an emergency/SL/Kill position close on a stuck resting TP cancel;
               // retry cancel immediately after close and rely on orphan TP pruning if still stuck.
               Kernel_Log("AMP_TP_CANCEL_FAIL", StringFormat("ticket=%llu rc=%s msg=%s",
                          ticket, TSB::RCToString(cr.code), cr.msg));
              }
           }
         else
           {
            Kernel_Log("AMP_TP_CANCEL_DEFERRED", StringFormat("ticket=%llu reason=POS_READ_FAILED", ticket));
           }
        }
      const RetInfo close_ret = m_inner.ClosePosition(ticket, deviation_pts);
      if(m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         const bool already_gone = (close_ret.reason == RR_PositionClosed);
         const bool async_close  = (close_ret.reason == RR_AcceptedAsync);
         if(already_gone)
           {
            ClearPendingTP(pos_key, ticket);
            ClearActiveTP(pos_key, ticket);
           }
         else if(close_ret.code == RC_OK && !async_close)
           {
            // V463-06: Verify position is actually closed (volume == 0) before wiping TP tracking;
            // partial close leaves a surviving remainder that must keep/re-arm resting TP.
            PositionInfo rem_pos;
            const bool still_open = FindPositionByKey(pos_sym, pos_key, rem_pos);
            if(m_inner.LastReadOk() && !still_open)
              {
               ClearPendingTP(pos_key, ticket);
               ClearActiveTP(pos_key, ticket);
              }
            else if(still_open && rem_pos.volume > 0.0 && saved_tp_px > 0.0)
              {
               RecordPendingTP(TSB::PositionKey(rem_pos), rem_pos.symbol, saved_tp_px, rem_pos.magic, 0);
              }
           }
         else if(tp_canceled_pre_close && saved_tp_px > 0.0 && pos_sym != "")
           {
            // Close failed or is async-settling after TP was canceled: re-arm resting TP if position survives.
            RecordPendingTP(pos_key, pos_sym, saved_tp_px, owner_magic, 0);
           }
        }
      if(tp_cancel_failed && pos_read_ok && m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         bool dummy2 = false;
         const RetInfo cr2 = CancelTPOrdersForKeys(pos_key, ticket, owner_magic, dummy2, pos_sym);
         if(cr2.code != RC_OK && cr2.code != RC_SKIPPED)
            Kernel_Log("AMP_TP_ORPHAN_ALERT", StringFormat("ticket=%llu rc=%s msg=%s",
                       ticket, TSB::RCToString(cr2.code), cr2.msg));
        }
      return(close_ret);
     }

   void CancelAllOwnedRestingTPs(const ulong magic_base)
     {
      m_has_read_override = false;
      if(!HasInner() || !m_cfg.enabled || !m_cfg.use_resting_limit_tp || magic_base == 0)
         return;
      if(!m_inner.IsConnected() || !m_inner.IsTradeAllowed())
        {
         m_deinit_sweep_pending = true;
         m_deinit_sweep_magic   = magic_base;
         Kernel_Log("AMP_TP_DEINIT_CANCEL_SKIPPED", StringFormat("magic=%llu connected=%d trade_allowed=%d sweep_pending=1",
                      magic_base, (m_inner.IsConnected() ? 1 : 0), (m_inner.IsTradeAllowed() ? 1 : 0)));
         return;
        }
      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders("", magic_base, (magic_base > 0), orders);
      if(no < 0 || !m_inner.LastReadOk())
        {
         m_deinit_sweep_pending = true;
         m_deinit_sweep_magic   = magic_base;
         return;
        }
      bool all_canceled = true;
      for(int i = 0; i < no; ++i)
        {
         if(!AMP_IsTPOrderComment(orders[i].comment))
            continue;
         if(magic_base > 0 && !TSB::IsOwnedMagic(orders[i].magic, magic_base))
            continue;
         const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
         if(!AMP_IsCancelConfirmed(cr))
           {
            all_canceled = false;
            Kernel_Log("AMP_TP_DEINIT_CANCEL_FAIL", StringFormat("sym=%s ord=%llu rc=%s",
                         orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
           }
        }
      if(!all_canceled)
        {
         m_deinit_sweep_pending = true;
         m_deinit_sweep_magic   = magic_base;
         return;
        }
      m_deinit_sweep_pending = false;
      m_deinit_sweep_magic   = 0;
      ArrayResize(m_pending_tp, 0);
      ArrayResize(m_active_tp, 0);
     }

   // Pure read-only position query: attaches exact-volume matching resting TP without mutating broker state.
   bool LastReadOk()
     {
      if(m_has_read_override)
         return(m_last_read_ok_override);
      return(HasInner() ? m_inner.LastReadOk() : false);
     }

   bool HasReverseSuspectHalt() const
     {
      return(m_reverse_suspect_halt);
     }

   void ClearReverseSuspectHalt()
     {
      if(m_reverse_suspect_halt)
         Kernel_Log("AMP_TP_REVERSE_HALT_CLEARED", "reason=operator_reset");
      m_reverse_suspect_halt = false;
     }

   void ClearBrokerHalt()
     {
      ClearReverseSuspectHalt();
     }

   int GetOpenPositions(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[])
     {
      ArrayResize(out, 0);
      m_has_read_override = false;
      if(!HasInner())
         return(-1);
      const int np = m_inner.GetOpenPositions(symbol_filter, magic_base, filter_magic, out);
      const bool pos_ok = (np >= 0 && m_inner.LastReadOk());
      if(!pos_ok)
        {
         m_has_read_override     = true;
         m_last_read_ok_override = false;
         return(-1);
        }
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp || np == 0)
        {
         m_has_read_override     = true;
         m_last_read_ok_override = true;
         return(np);
        }

      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders(symbol_filter, 0, false, orders);
      // Preserve successful position read status even if nested TP-overlay order read fails.
      m_has_read_override     = true;
      m_last_read_ok_override = true;
      if(no < 0 || !m_inner.LastReadOk())
        {
         Kernel_Log("AMP_GET_ORDERS_READ_FAIL", StringFormat("sym=%s err=%d", symbol_filter, m_inner.GetLastErrorCode()));
         return(np);
        }
      if(no == 0)
         return(np);

      bool tp_attached[];
      ArrayResize(tp_attached, np);
      for(int p = 0; p < np; ++p)
         tp_attached[p] = false;

      for(int i = 0; i < no; ++i)
        {
         if(!AMP_IsTPOrderComment(orders[i].comment))
            continue;
         if(symbol_filter != "" && orders[i].symbol != symbol_filter)
            continue;
         const ulong tp_key = AMP_ParseTPTicket(orders[i].comment);
         if(tp_key == 0)
            continue;
         for(int p = 0; p < np; ++p)
           {
            if(tp_attached[p])
               continue;
            if(orders[i].magic == out[p].magic &&
               (TSB::PositionKey(out[p]) == tp_key || out[p].ticket == tp_key))
              {
               const EntrySide expected_side = (out[p].is_long ? ES_Short : ES_Long);
               const bool vol_ok  = (MathAbs(orders[i].volume - out[p].volume) <= 1e-9);
               const bool side_ok = (orders[i].side == expected_side);
               if(vol_ok && side_ok)
                 {
                  tp_attached[p] = true;
                  out[p].tp = orders[i].price_open;
                 }
               break;
              }
           }
        }
      return(np);
     }

   // Explicit mutating broker maintenance pass (invoked once per kernel cycle, never inside getters).
   void MaintainBroker(const string symbol_filter, const ulong magic_base, const bool filter_magic, const bool suppress_mutations)
     {
      m_has_read_override = false;
      if(!HasInner())
         return;
      // When connected during OnDeinit teardown, CancelAllOwnedRestingTPs cancels all owned TPs;
      // if deferred until reconnect inside live MaintainBroker, the EA is running again so only orphan TPs are swept.
      if(m_deinit_sweep_pending && m_inner.IsConnected() && m_inner.IsTradeAllowed())
        {
         const ulong smag = (m_deinit_sweep_magic > 0 ? m_deinit_sweep_magic : magic_base);
         if(smag > 0)
           {
            OrderInfo sw_orders[];
            const int sw_no = m_inner.GetOpenOrders("", smag, true, sw_orders);
            const bool sw_ord_ok = (sw_no >= 0 && m_inner.LastReadOk());
            PositionInfo sw_pos[];
            const int sw_np = m_inner.GetOpenPositions("", smag, true, sw_pos);
            const bool sw_pos_ok = (sw_np >= 0 && m_inner.LastReadOk());
            if(sw_ord_ok && sw_pos_ok)
              {
               bool all_cancel_ok = true;
               for(int i = 0; i < sw_no; ++i)
                 {
                  if(!AMP_IsTPOrderComment(sw_orders[i].comment))
                     continue;
                  if(!TSB::IsOwnedMagic(sw_orders[i].magic, smag))
                     continue;
                  // Always preserve live resting TPs protecting an open parent position; cancel orphans only.
                  bool has_parent = false;
                  const ulong tp_key = AMP_ParseTPTicket(sw_orders[i].comment);
                  for(int p = 0; p < sw_np; ++p)
                    {
                     if(sw_pos[p].magic == sw_orders[i].magic &&
                        (TSB::PositionKey(sw_pos[p]) == tp_key || sw_pos[p].ticket == tp_key))
                       { has_parent = true; break; }
                    }
                  if(!has_parent)
                    {
                     const RetInfo cr = m_inner.CancelOrder(sw_orders[i].ticket);
                     if(!AMP_IsCancelConfirmed(cr))
                       {
                        all_cancel_ok = false;
                        Kernel_Log("AMP_TP_DEINIT_CANCEL_FAIL", StringFormat("sym=%s ord=%llu rc=%s",
                                     sw_orders[i].symbol, sw_orders[i].ticket, TSB::RCToString(cr.code)));
                       }
                    }
                 }
               if(all_cancel_ok)
                 {
                  m_deinit_sweep_pending = false;
                  m_deinit_sweep_magic   = 0;
                 }
              }
           }
         else
           {
            m_deinit_sweep_pending = false;
            m_deinit_sweep_magic   = 0;
           }
        }
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return;

      PositionInfo out[];
      const int np = m_inner.GetOpenPositions(symbol_filter, magic_base, filter_magic, out);
      if(np < 0 || !m_inner.LastReadOk())
         return;

      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders(symbol_filter, 0, false, orders);
      if(no < 0 || !m_inner.LastReadOk())
         return;
      if(no <= 0 && ArraySize(m_pending_tp) <= 0 && ArraySize(m_active_tp) <= 0)
         return;
      m_poll_seq++;

      bool tp_matched[];
      ArrayResize(tp_matched, np);
      for(int p = 0; p < np; ++p)
         tp_matched[p] = false;

      for(int i = 0; i < no; ++i)
        {
         if(!AMP_IsTPOrderComment(orders[i].comment))
            continue;
         if(symbol_filter != "" && orders[i].symbol != symbol_filter)
            continue;

         const ulong tp_key = AMP_ParseTPTicket(orders[i].comment);
         if(tp_key == 0)
            continue;

         int match_idx = -1;
         for(int p = 0; p < np; ++p)
           {
            if(orders[i].magic == out[p].magic &&
               (TSB::PositionKey(out[p]) == tp_key || out[p].ticket == tp_key))
              {
               match_idx = p;
               break;
              }
           }

         const bool owned_ord = (magic_base > 0 && TSB::IsOwnedMagic(orders[i].magic, magic_base));
         if(match_idx >= 0)
           {
            const ulong live_key = TSB::PositionKey(out[match_idx]);
            if(tp_matched[match_idx])
              {
               if(owned_ord && CanMutateSymbol(orders[i].symbol))
                 {
                  const RetInfo dr = m_inner.CancelOrder(orders[i].ticket);
                  if(!AMP_IsCancelConfirmed(dr))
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
               ClearPendingTP(live_key);
               RecordActiveTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic);
              }
            else if(owned_ord && CanMutateSymbol(orders[i].symbol))
              {
               if(side_ok && !suppress_mutations)
                 {
                  TickInfo tick;
                  const bool tick_ok = m_inner.GetTick(out[match_idx].symbol, tick) && tick.valid;
                  const bool oversized_tp = (orders[i].volume > out[match_idx].volume + 1e-9);
                  if(!tick_ok && !oversized_tp)
                    {
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=REPLACE_SKIP msg=TICK_UNAVAILABLE",
                                  out[match_idx].symbol, orders[i].ticket));
                     continue;
                    }
                  const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
                  if(!AMP_IsCancelConfirmed(cr))
                    {
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=CANCEL rc=%s",
                                  orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
                     continue;
                    }
                  if(!tick_ok)
                    {
                     RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq);
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=REPLACE_SKIP msg=TICK_UNAVAILABLE_OVERSIZED_CANCELLED",
                                  out[match_idx].symbol, orders[i].ticket));
                     continue;
                    }
                  const bool favorable_side = (out[match_idx].is_long
                                               ? (orders[i].price_open > tick.bid)
                                               : (orders[i].price_open < tick.ask));
                  if(!favorable_side)
                    {
                     RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq);
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=REPLACE_SKIP msg=NOT_PROFIT_SIDE",
                                  out[match_idx].symbol, orders[i].ticket));
                     continue;
                    }
                  const RetInfo pr = PlaceRestingTP(out[match_idx].symbol, live_key, out[match_idx].is_long,
                                                    out[match_idx].volume, orders[i].price_open,
                                                    out[match_idx].magic, FP_RETURN, true);
                  if(pr.code == RC_OK)
                    {
                     tp_matched[match_idx] = true;
                     ClearPendingTP(live_key);
                    }
                  else
                    {
                     if(pr.msg != "AMP_TP_REVERSE_SUSPECT")
                        RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq);
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s key=%llu op=REPLACE rc=%s msg=%s",
                                  out[match_idx].symbol, live_key, TSB::RCToString(pr.code), pr.msg));
                    }
                 }
               else
                 {
                  const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
                  if(!AMP_IsCancelConfirmed(cr))
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=CANCEL rc=%s",
                                  orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
                  else if(side_ok)
                     RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq);
                  else
                    {
                     Kernel_Log("AMP_TP_WRONG_SIDE_CANCELED", StringFormat("sym=%s key=%llu ord=%llu",
                                  out[match_idx].symbol, live_key, orders[i].ticket));
                     const int aidx = FindActiveTPIndex(live_key);
                     if(aidx >= 0)
                        RecordPendingTP(live_key, out[match_idx].symbol, m_active_tp[aidx].tp_price, out[match_idx].magic, m_poll_seq);
                    }
                 }
              }
           }
         else if(owned_ord && CanMutateSymbol(orders[i].symbol))
           {
            if(symbol_filter == "" && !filter_magic)
              {
               bool key_exists = false;
               for(int p = 0; p < np; ++p)
                 {
                  if(out[p].symbol == orders[i].symbol &&
                     (out[p].ticket == tp_key || TSB::PositionKey(out[p]) == tp_key))
                    {
                     key_exists = true;
                     break;
                    }
                 }
               if(!key_exists)
                 {
                  const RetInfo ocr = m_inner.CancelOrder(orders[i].ticket);
                  if(!AMP_IsCancelConfirmed(ocr))
                     Kernel_Log("AMP_TP_CANCEL_UNCONFIRMED", StringFormat("site=orphan_sym sym=%s ord=%llu rc=%s", orders[i].symbol, orders[i].ticket, TSB::RCToString(ocr.code)));
                 }
              }
            else
              {
               PositionInfo orphan_pos;
               if(!FindPositionByKey(orders[i].symbol, tp_key, orphan_pos) && m_inner.LastReadOk())
                 {
                  const RetInfo ocr = m_inner.CancelOrder(orders[i].ticket);
                  if(!AMP_IsCancelConfirmed(ocr))
                     Kernel_Log("AMP_TP_CANCEL_UNCONFIRMED", StringFormat("site=orphan_all sym=%s ord=%llu rc=%s", orders[i].symbol, orders[i].ticket, TSB::RCToString(ocr.code)));
                 }
              }
           }
        }

      if(ArraySize(m_pending_tp) > 0)
        {
         for(int j = ArraySize(m_pending_tp) - 1; j >= 0; --j)
           {
            const bool in_sym = (symbol_filter == "" || m_pending_tp[j].symbol == symbol_filter);
            const bool in_mag = (!filter_magic || (magic_base > 0 && TSB::IsOwnedMagic(m_pending_tp[j].magic, magic_base)));
            if(!in_sym || !in_mag)
               continue;
            bool alive = false;
            for(int p = 0; p < np; ++p)
              {
               if(TSB::PositionKey(out[p]) == m_pending_tp[j].pos_key)
                 {
                  alive = true;
                  break;
                 }
              }
            if(!alive)
              {
               if(symbol_filter != "" || filter_magic)
                 {
                  PositionInfo chk_p;
                  if(FindPositionByKey(m_pending_tp[j].symbol, m_pending_tp[j].pos_key, chk_p) || !m_inner.LastReadOk())
                     alive = true;
                 }
               if(!alive)
                  ClearPendingTP(m_pending_tp[j].pos_key);
              }
           }
        }

      // Detect ORDER_TIME_DAY expired TPs: prune closed active_tp entries and promote open positions missing their resting TP.
      if(ArraySize(m_active_tp) > 0)
        {
         for(int j = ArraySize(m_active_tp) - 1; j >= 0; --j)
           {
            const bool in_sym = (symbol_filter == "" || m_active_tp[j].symbol == symbol_filter);
            const bool in_mag = (!filter_magic || (magic_base > 0 && TSB::IsOwnedMagic(m_active_tp[j].magic, magic_base)));
            if(!in_sym || !in_mag)
               continue;
            int open_idx = -1;
            for(int p = 0; p < np; ++p)
              {
               if(TSB::PositionKey(out[p]) == m_active_tp[j].pos_key)
                 {
                  open_idx = p;
                  break;
                 }
              }
            if(open_idx < 0)
              {
               if(symbol_filter != "" || filter_magic)
                 {
                  PositionInfo chk_a;
                  if(FindPositionByKey(m_active_tp[j].symbol, m_active_tp[j].pos_key, chk_a) || !m_inner.LastReadOk())
                     continue;
                 }
               ClearActiveTP(m_active_tp[j].pos_key);
              }
            else if(!tp_matched[open_idx])
              {
               const long cur_day = CurrentServerDay();
               const bool day_rolled = (m_active_tp[j].placed_day > 0 && cur_day > m_active_tp[j].placed_day);
               if(m_active_tp[j].placed_day > 0 && cur_day > 0 && !day_rolled)
                 {
                  // Same-day disappearance indicates manual cancellation rather than ORDER_TIME_DAY overnight expiry.
                  Kernel_Log("AMP_TP_MANUAL_CANCEL_DETECTED", StringFormat("sym=%s key=%llu tp=%.5f",
                               m_active_tp[j].symbol, m_active_tp[j].pos_key, m_active_tp[j].tp_price));
                  ClearActiveTP(m_active_tp[j].pos_key);
                  continue;
                 }
               // Open position has no live resting TP after day rollover (ORDER_TIME_DAY expired overnight): queue immediate re-arm.
               bool already_pending = false;
               for(int q = 0; q < ArraySize(m_pending_tp); ++q)
                 {
                  if(m_pending_tp[q].pos_key == m_active_tp[j].pos_key)
                    {
                     already_pending = true;
                     break;
                    }
                 }
               if(!already_pending)
                 {
                  RecordPendingTP(m_active_tp[j].pos_key, m_active_tp[j].symbol, m_active_tp[j].tp_price, m_active_tp[j].magic, 0);
                  Kernel_Log("AMP_TP_DAY_EXPIRED_REARM", StringFormat("sym=%s key=%llu tp=%.5f",
                               m_active_tp[j].symbol, m_active_tp[j].pos_key, m_active_tp[j].tp_price));
                 }
              }
           }
        }

      if(!suppress_mutations && magic_base > 0 && ArraySize(m_pending_tp) > 0)
        {
         const datetime now_t  = m_inner.GetServerTime();
         const ulong    now_ms = m_inner.GetTickCountMs();
         for(int p = 0; p < np; ++p)
           {
            if(tp_matched[p] || !TSB::IsOwnedMagic(out[p].magic, magic_base) || !CanMutateSymbol(out[p].symbol))
               continue;
            const ulong live_key = TSB::PositionKey(out[p]);
            int pidx = -1;
            for(int j = 0; j < ArraySize(m_pending_tp); ++j)
              {
               if(m_pending_tp[j].pos_key == live_key)
                 {
                  pidx = j;
                  break;
                 }
              }
            if(pidx < 0 || m_pending_tp[pidx].recorded_seq == m_poll_seq)
               continue;
            if(m_pending_tp[pidx].created_time <= 0 && now_t > 0)
               m_pending_tp[pidx].created_time = now_t;
            const bool age_expired = (m_pending_tp[pidx].created_time > 0 && now_t > m_pending_tp[pidx].created_time &&
                                      ((long)now_t - (long)m_pending_tp[pidx].created_time) >= 3600);
            if(m_pending_tp[pidx].failures >= 30 || age_expired)
              {
               Kernel_Log("AMP_TP_REARM_GAVE_UP", StringFormat("sym=%s key=%llu fails=%d age_exp=%d",
                            out[p].symbol, live_key, m_pending_tp[pidx].failures, (age_expired ? 1 : 0)));
               ClearPendingTP(live_key);
               continue;
              }
            const int  shift_f  = (m_pending_tp[pidx].failures > 5 ? 5 : m_pending_tp[pidx].failures);
            const long backoff_s = (long)MathMin(60.0, (double)(2 << shift_f));
            const bool cool_sec = (m_pending_tp[pidx].last_try_time > 0 && now_t > 0 &&
                                   now_t >= m_pending_tp[pidx].last_try_time &&
                                   ((long)now_t - (long)m_pending_tp[pidx].last_try_time) < backoff_s);
            const bool cool_ms  = (now_t <= 0 && m_pending_tp[pidx].last_try_ms > 0 &&
                                   now_ms >= m_pending_tp[pidx].last_try_ms &&
                                   (now_ms - m_pending_tp[pidx].last_try_ms) < (ulong)(backoff_s * 1000));
            if(cool_sec || cool_ms)
               continue;
            TickInfo tick;
            if(!m_inner.GetTick(out[p].symbol, tick) || !tick.valid)
               continue;
            const double req_tp = m_pending_tp[pidx].tp_price;
            const bool fav = (out[p].is_long ? (req_tp > tick.bid) : (req_tp < tick.ask));
            if(!fav)
              {
               RecordPendingTPFailure(pidx, now_t, now_ms);
               continue;
              }
            const RetInfo pr = PlaceRestingTP(out[p].symbol, live_key, out[p].is_long,
                                              out[p].volume, req_tp, out[p].magic, FP_RETURN, true);
            if(pr.code == RC_OK)
              {
               tp_matched[p] = true;
               ClearPendingTP(live_key);
              }
            else
              {
               if(pr.msg == "AMP_TP_REVERSE_SUSPECT")
                 {
                  ClearPendingTP(live_key);
                  Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s key=%llu op=RECOVER rc=%s msg=%s halted=1",
                               out[p].symbol, live_key, TSB::RCToString(pr.code), pr.msg));
                 }
               else
                 {
                  const int fails = RecordPendingTPFailure(pidx, now_t, now_ms, false);
                  Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s key=%llu op=RECOVER rc=%s msg=%s fails=%d",
                               out[p].symbol, live_key, TSB::RCToString(pr.code), pr.msg, fails));
                 }
              }
           }
        }
     }

   int GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[])
     {
      ArrayResize(out, 0);
      m_has_read_override = false;
      if(!HasInner())
         return(-1);
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return(m_inner.GetOpenOrders(symbol_filter, magic_base, filter_magic, out));

      OrderInfo raw[];
      const int nr = m_inner.GetOpenOrders(symbol_filter, magic_base, filter_magic, raw);
      if(nr < 0 || !m_inner.LastReadOk())
         return(-1);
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

inline void AMP_Unbind(const ulong magic_base = 0, const bool cancel_resting_tps = false)
  {
   if(g_platform_adapter == GetPointer(g_amp_adapter))
     {
      if(cancel_resting_tps)
         g_amp_adapter.CancelAllOwnedRestingTPs(magic_base);
      Platform_SetAdapter(g_amp_adapter.Inner());
      g_amp_adapter.ClearInner();
     }
  }

static bool  g_amp_disabled_sweep_pending = false;
static ulong g_amp_disabled_sweep_magic   = 0;

inline void AMP_ResetDisabledSweepState()
  {
   g_amp_disabled_sweep_pending = false;
   g_amp_disabled_sweep_magic   = 0;
  }

inline void AMP_SweepOrphanRestingTPsIfDisabled(const ulong magic_base)
  {
   if(!Platform_HasAdapter() || magic_base == 0)
      return;
   if(!Platform_IsConnected() || !Platform_IsTradeAllowed())
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      return;
     }
   OrderInfo orders[];
   int no = 0;
   if(!Platform_GetOpenOrdersChecked("", magic_base, true, orders, no))
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      return;
     }
   if(no <= 0)
     {
      g_amp_disabled_sweep_pending = false;
      g_amp_disabled_sweep_magic   = 0;
      return;
     }
   PositionInfo positions[];
   int np = 0;
   if(!Platform_GetOpenPositionsChecked("", magic_base, true, positions, np))
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      return;
     }
   bool all_ok = true;
   for(int i = 0; i < no; ++i)
     {
      if(!AMP_IsTPOrderComment(orders[i].comment))
         continue;
      if(!TSB::IsOwnedMagic(orders[i].magic, magic_base))
         continue;
      // V463-05: Preserve live resting TPs protecting an open parent position; cancel orphans only.
      const ulong tp_key = AMP_ParseTPTicket(orders[i].comment);
      bool has_parent = false;
      for(int p = 0; p < np; ++p)
        {
         if(positions[p].magic == orders[i].magic &&
            (TSB::PositionKey(positions[p]) == tp_key || positions[p].ticket == tp_key))
           {
            has_parent = true;
            break;
           }
        }
      if(has_parent)
         continue;
      const RetInfo cr = Platform_CancelOrder(orders[i].ticket);
      if(!AMP_IsCancelConfirmed(cr))
         all_ok = false;
      Kernel_Log("AMP_TP_DISABLED_SWEEP", StringFormat("sym=%s ord=%llu rc=%s",
                   orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
     }
   if(all_ok)
     {
      g_amp_disabled_sweep_pending = false;
      g_amp_disabled_sweep_magic   = 0;
     }
   else
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
     }
  }

inline void AMP_RetryDisabledOrphanSweepIfPending()
  {
   if(!g_amp_disabled_sweep_pending || g_amp_disabled_sweep_magic == 0)
      return;
   AMP_SweepOrphanRestingTPsIfDisabled(g_amp_disabled_sweep_magic);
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
   AMP_ResetDisabledSweepState();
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
