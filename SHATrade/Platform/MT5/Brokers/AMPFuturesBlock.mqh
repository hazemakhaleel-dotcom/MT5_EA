//+------------------------------------------------------------------+
//| AMPFuturesBlock.mqh                                              |
//| Bucket 2 (optional): standalone AMP Futures broker adapter/preset|
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_BROKERS_AMP_MQH
#define PLATFORM_MT5_BROKERS_AMP_MQH

#include "../../../Core/Platform/PlatformContract.mqh"
#include "../../../Core/Shared/TSB.logger.mqh"
#include "../../../Core/Shared/TSB.persistence.mqh"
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
   string symbol;
   string instance_id;
   bool   persist_state;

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
      symbol                  = "";
      instance_id             = "";
      persist_state           = true;
     }
  };

// AMP/CQG posts periodic "Correction [synchronization]" balance deals with no magic/position/volume.
inline bool AMP_IsSyncCorrectionDeal(const DealInfo &info)
  {
   return(info.magic == 0 && info.position_id == 0 && info.volume <= 0.0);
  }

// V465-03: Whitelist-only cancel confirmation; RC_SKIPPED confirms only when order/position is genuinely absent.
inline bool AMP_IsCancelConfirmed(const RetInfo &cr)
  {
   return(cr.reason != RR_AcceptedAsync &&
          (cr.code == RC_OK ||
           (cr.code == RC_SKIPPED && (cr.reason == RR_OrderNotFound || cr.reason == RR_PositionClosed))));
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
   ulong    order_ticket;
   ulong    entry_order_ticket;
   string   symbol;
   double   tp_price;
   ulong    magic;
   bool     pos_is_long;
   int      failures;
   datetime created_time;
   ulong    created_ms;
   datetime not_before_ts;
   datetime last_try_time;
   ulong    last_try_ms;
   ulong    recorded_seq;
   long     placed_day;
   bool     async_unconfirmed;
   int      async_rearm_count;
   int      async_grace_ticks;

   void Reset()
     {
      pos_key            = 0;
      order_ticket       = 0;
      entry_order_ticket = 0;
      symbol             = "";
      tp_price           = 0.0;
      magic              = 0;
      pos_is_long        = true;
      failures           = 0;
      created_time       = 0;
      created_ms         = 0;
      not_before_ts      = 0;
      last_try_time      = 0;
      last_try_ms        = 0;
      recorded_seq       = 0;
      placed_day         = 0;
      async_unconfirmed  = false;
      async_rearm_count  = 0;
      async_grace_ticks  = 0;
     }
  };

struct AMPReverseWatch
  {
   string   symbol;
   ulong    magic;
   bool     parent_is_long;
   ulong    order_ticket;
   datetime expires_at;
   int      ticks_seen;

   void Reset()
     {
      symbol         = "";
      magic          = 0;
      parent_is_long = true;
      order_ticket   = 0;
      expires_at     = 0;
      ticks_seen     = 0;
     }
  };

inline void AMP_ClearPersistedDisabledReverseHalt(const ulong magic_base,
                                                  const string symbol_hint = "",
                                                  const string instance_id_hint = "")
  {
   if(!StateStore_HasStore() || magic_base == 0)
      return;
   const string eff_sym = (symbol_hint != "" ? symbol_hint : "ALL");
   const string key = ("AMP_TP_" + StateStore_MakeKey(eff_sym, magic_base, Platform_GetAccountIdentity(), instance_id_hint));
   if(key == "" || !StateStore_Exists(key))
      return;
   string existing = "";
   if(!StateStore_Load(key, existing) || existing == "")
      return;
   string lines[];
   const int nl = StringSplit(existing, '\n', lines);
   string crc_body = "";
   string kept_records = "";
   bool has_ver = false, has_crc = false, has_end = false, end_is_last = true, had_halt = false;
   uint file_crc = 0;
   for(int i = 0; i < nl; ++i)
     {
      string ln = lines[i];
      StringReplace(ln, "\r", "");
      if(ln == "")
         continue;
      if(has_end)
        {
         end_is_last = false;
         break;
        }
      if(ln == "END=1")
        {
         has_end = true;
         continue;
        }
      if(StringSubstr(ln, 0, 4) == "CRC=")
        {
         ulong fc_u = 0;
         if(!TSB::ParseUlong(StringSubstr(ln, 4), fc_u))
           {
            has_crc = false;
            break;
           }
         file_crc = (uint)fc_u;
         has_crc = true;
         continue;
        }
      crc_body += (ln + "\n");
      if(ln == "V=1")
        {
         has_ver = true;
         continue;
        }
      if(ln == "HALT=1")
        {
         had_halt = true;
         continue;
        }
      if(StringSubstr(ln, 0, 2) == "A|" || StringSubstr(ln, 0, 2) == "P|")
         kept_records += (ln + "\n");
     }
   if(!had_halt)
      return;
   if(!has_ver || !has_crc || !has_end || !end_is_last || TSB_FNV1a(crc_body) != file_crc)
      return;
   const string body = "V=1\n" + kept_records;
   const uint crc = TSB_FNV1a(body);
   const string payload = body + StringFormat("CRC=%u\nEND=1\n", crc);
   if(!StateStore_Save(key, payload))
      Kernel_Log("AMP_TP_STATE_SAVE_FAIL", StringFormat("key=%s op=CLEAR_DISABLED_HALT", key));
   else
      Kernel_Log("AMP_TP_DISABLED_HALT_CLEARED", StringFormat("key=%s", key));
  }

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
   datetime          m_deinit_sweep_last_try;
   ulong             m_deinit_sweep_last_ms;
   bool              m_reverse_suspect_halt;
   bool              m_late_disabled_reverse_suspect;
   AMPReverseWatch   m_reverse_watch[];
   bool              m_was_mutable;
   bool              m_tp_state_loaded;
   bool              m_saw_broker_tp_orders;
   string            m_last_state_key;
   string            m_loaded_state_key;
   double            m_last_canceled_tp_px;

   void SetReverseSuspectHalt()
     {
      const bool changed = !m_reverse_suspect_halt;
      m_reverse_suspect_halt = true;
      if(changed)
         SaveTPState();
     }

   long CurrentServerDay()
     {
      if(!HasInner())
         return(0);
      const datetime t = m_inner.GetServerTime();
      if(t <= 0)
         return(0);
      const long ct_sec     = (long)t + (long)m_cfg.server_to_ct_offset_min * 60;
      const long cutoff_sec = (m_cfg.cme_break_start_min > 0 && m_cfg.cme_break_start_min < 1440
                               ? (long)m_cfg.cme_break_start_min * 60 : 0);
      const long sess_sec   = ct_sec - cutoff_sec;
      return(sess_sec >= 0 ? (sess_sec / 86400) : ((sess_sec - 86399) / 86400));
     }

   bool CheckReverseAfterSkippedCancel(const string symbol, const ulong pos_key, const bool pos_is_long,
                                       const ulong magic, const ulong order_ticket, const string op_tag)
     {
      PositionInfo rev_chk[];
      int n_rev = m_inner.GetOpenPositions(symbol, 0, false, rev_chk);
      if(!m_inner.LastReadOk())
         n_rev = m_inner.GetOpenPositions(symbol, 0, false, rev_chk);
      bool suspect_reverse = (!m_inner.LastReadOk());
      if(suspect_reverse)
         Kernel_Log("AMP_TP_CANCEL_SKIP_FILL_SUSPECT", StringFormat("sym=%s key=%llu ord=%llu op=%s reason=READ_FAIL halt=1",
                      symbol, pos_key, order_ticket, op_tag));
      if(!suspect_reverse)
        {
         for(int ri = 0; ri < n_rev; ++ri)
           {
            if(rev_chk[ri].is_long != pos_is_long && (magic == 0 || rev_chk[ri].magic == magic))
              {
               suspect_reverse = true;
               Kernel_Log("AMP_TP_CANCEL_SKIP_FILL_SUSPECT", StringFormat("sym=%s key=%llu ord=%llu op=%s rev_ticket=%llu rev_vol=%.2f halt=1",
                            symbol, pos_key, order_ticket, op_tag, rev_chk[ri].ticket, rev_chk[ri].volume));
               break;
              }
           }
        }
      if(suspect_reverse)
        {
         ClearPendingTP(pos_key);
         ClearActiveTP(pos_key);
         SetReverseSuspectHalt();
         return(true);
        }
      AddReverseWatch(symbol, magic, pos_is_long, order_ticket);
      return(false);
     }

   string TPStateKey()
     {
      if(m_cfg.magic_base == 0)
         return("");
      const string sym = (m_cfg.symbol != "" ? m_cfg.symbol : "ALL");
      const string acct = (HasInner() ? m_inner.GetAccountIdentity() : "");
      return("AMP_TP_" + StateStore_MakeKey(sym, m_cfg.magic_base, acct, m_cfg.instance_id));
     }

   void SaveTPState()
     {
      if(!m_cfg.persist_state || !StateStore_HasStore() || !m_cfg.enabled || !m_cfg.use_resting_limit_tp || m_cfg.magic_base == 0)
         return;
      const string key = TPStateKey();
      if(key == "")
         return;
      if(!m_tp_state_loaded || (m_loaded_state_key != "" && key != m_loaded_state_key))
        {
         LoadTPState();
         if(!m_tp_state_loaded || (m_loaded_state_key != "" && key != m_loaded_state_key))
            return;
        }
      string payload = "V=1\n";
      if(m_reverse_suspect_halt)
         payload += "HALT=1\n";
      for(int i = 0; i < ArraySize(m_active_tp); ++i)
        {
         payload += StringFormat("A|%llu|%llu|%s|%.10f|%llu|%lld|%d|%d|%lld\n",
                                 m_active_tp[i].pos_key, m_active_tp[i].order_ticket,
                                 m_active_tp[i].symbol, m_active_tp[i].tp_price,
                                 m_active_tp[i].magic, m_active_tp[i].placed_day,
                                 (m_active_tp[i].async_unconfirmed ? 1 : 0),
                                 m_active_tp[i].async_rearm_count,
                                 (long)m_active_tp[i].created_time);
        }
      for(int i = 0; i < ArraySize(m_pending_tp); ++i)
        {
         payload += StringFormat("P|%llu|%s|%.10f|%llu|%d|%lld|%d|%lld|%llu|%d\n",
                                 m_pending_tp[i].pos_key, m_pending_tp[i].symbol,
                                 m_pending_tp[i].tp_price, m_pending_tp[i].magic,
                                 (m_pending_tp[i].pos_is_long ? 1 : 0), (long)m_pending_tp[i].not_before_ts,
                                 m_pending_tp[i].failures, (long)m_pending_tp[i].created_time,
                                 m_pending_tp[i].entry_order_ticket,
                                 m_pending_tp[i].async_rearm_count);
        }
      const uint crc = TSB_FNV1a(payload);
      payload += StringFormat("CRC=%u\nEND=1\n", crc);
      if(!StateStore_Save(key, payload))
         Kernel_Log("AMP_TP_STATE_SAVE_FAIL", StringFormat("key=%s", key));
     }

   void LoadTPState()
     {
      if(!m_cfg.persist_state || !StateStore_HasStore() || !m_cfg.enabled || !m_cfg.use_resting_limit_tp || m_cfg.magic_base == 0)
        {
         m_tp_state_loaded = true;
         return;
        }
      const string acct = (HasInner() ? m_inner.GetAccountIdentity() : "");
      if(acct == "" && HasInner() && !m_inner.IsConnected())
         return;
      const string key = TPStateKey();
      string payload = "";
      if(key == "")
         return;
      if(m_loaded_state_key != "" && key != m_loaded_state_key)
         ResetInstanceRuntimeState();
      m_tp_state_loaded  = true;
      m_loaded_state_key = key;
      m_last_state_key   = key;
      if(!StateStore_Load(key, payload) || payload == "")
        {
         if(StateStore_Exists(key))
           {
            m_reverse_suspect_halt = true;
            Kernel_Log("AMP_TP_STATE_CORRUPT", StringFormat("key=%s io_fail=1 halt=1", key));
           }
         return;
        }
      string lines[];
      const int nl = StringSplit(payload, '\n', lines);
      bool   has_ver      = false;
      bool   record_bad   = false;
      bool   has_crc      = false;
      bool   loaded_halt  = false;
      bool   has_end      = false;
      bool   end_is_last  = false;
      uint   expected_crc = 0;
      string crc_body     = "";
      AMPPendingTPRearm tmp_active[];
      AMPPendingTPRearm tmp_pending[];
      for(int i = 0; i < nl; ++i)
        {
         string line = lines[i];
         StringReplace(line, "\r", "");
         if(line == "")
            continue;
         if(has_end)
           {
            end_is_last = false;
            break;
           }
         if(StringSubstr(line, 0, 4) == "CRC=")
           {
            ulong crc_u = 0;
            if(!TSB::ParseUlong(StringSubstr(line, 4), crc_u))
               record_bad = true;
            has_crc = true;
            expected_crc = (uint)crc_u;
            continue;
           }
         if(StringSubstr(line, 0, 4) == "END=")
           {
            has_end = (StringSubstr(line, 4) == "1");
            end_is_last = has_end;
            continue;
           }
         crc_body += line + "\n";
         if(line == "V=1")
           {
            has_ver = true;
            continue;
           }
         if(line == "HALT=1")
           {
            loaded_halt = true;
            continue;
           }
         string cols[];
         const int nc = StringSplit(line, '|', cols);
         if(nc >= 7 && nc <= 10 && cols[0] == "A")
           {
            ulong pk = 0, ot = 0, mg = 0;
            double tp = 0.0;
            long pd = 0, async_u_l = 0, rearm_cnt_l = 0, act_ct_l = 0;
            const string sm = cols[3];
            const bool opt_async_ok = (nc < 8 || (TSB::ParseLong(cols[7], async_u_l) && (async_u_l == 0 || async_u_l == 1)));
            const bool opt_rearm_ok = (nc < 9 || (TSB::ParseLong(cols[8], rearm_cnt_l) && rearm_cnt_l >= 0));
            const bool opt_ct_ok    = (nc < 10 || (TSB::ParseLong(cols[9], act_ct_l) && act_ct_l >= 0));
            const bool parse_ok = (TSB::ParseUlong(cols[1], pk) && TSB::ParseUlong(cols[2], ot) &&
                                   TSB::ParseDouble(cols[4], tp) && TSB::ParseUlong(cols[5], mg) &&
                                   TSB::ParseLong(cols[6], pd) && opt_async_ok && opt_rearm_ok && opt_ct_ok);
            const bool async_u = (nc >= 8 && async_u_l != 0);
            // V466-15: Reject persisted A| records with foreign symbol or unowned magic as corrupt.
            const bool sym_ok = (m_cfg.symbol == "" || sm == m_cfg.symbol);
            const bool mag_ok = (m_cfg.magic_base == 0 || TSB::IsOwnedMagic(mg, m_cfg.magic_base));
            if(!parse_ok || pk == 0 || sm == "" || tp <= 0.0 || !sym_ok || !mag_ok)
              {
               record_bad = true;
               continue;
              }
            bool dup_a = (FindActiveTPIndex(pk) >= 0);
            for(int qa = 0; !dup_a && qa < ArraySize(tmp_active); ++qa)
              {
               if(tmp_active[qa].pos_key == pk)
                  dup_a = true;
              }
            if(!dup_a && (ArraySize(m_active_tp) + ArraySize(tmp_active)) < 64)
              {
               const int ins = ArraySize(tmp_active);
               ArrayResize(tmp_active, ins + 1);
               tmp_active[ins].Reset();
               tmp_active[ins].pos_key           = pk;
               tmp_active[ins].order_ticket      = ot;
               tmp_active[ins].symbol            = sm;
               tmp_active[ins].tp_price          = tp;
               tmp_active[ins].magic             = mg;
               tmp_active[ins].placed_day        = pd;
               tmp_active[ins].async_unconfirmed = async_u;
               tmp_active[ins].async_rearm_count = (int)rearm_cnt_l;
               tmp_active[ins].created_time      = (act_ct_l > 0 ? (datetime)act_ct_l : (async_u && HasInner() ? m_inner.GetServerTime() : 0));
              }
           }
         else if(nc >= 7 && nc <= 11 && cols[0] == "P")
           {
            ulong pk = 0, mg = 0, saved_eot = 0;
            double tp = 0.0;
            long is_l_v = 0, nb_l = 0, fail_l = 0, ct_l = 0, rearm_cnt_l = 0;
            const string sm = cols[2];
            const bool opt_fail_ok  = (nc < 8 || (TSB::ParseLong(cols[7], fail_l) && fail_l >= 0));
            const bool opt_ct_ok    = (nc < 9 || (TSB::ParseLong(cols[8], ct_l) && ct_l >= 0));
            const bool eot_ok       = (nc < 10 || TSB::ParseUlong(cols[9], saved_eot));
            const bool opt_rearm_ok = (nc < 11 || (TSB::ParseLong(cols[10], rearm_cnt_l) && rearm_cnt_l >= 0));
            const bool parse_ok = (TSB::ParseUlong(cols[1], pk) && TSB::ParseDouble(cols[3], tp) &&
                                   TSB::ParseUlong(cols[4], mg) && TSB::ParseLong(cols[5], is_l_v) &&
                                   (is_l_v == 0 || is_l_v == 1) &&
                                   TSB::ParseLong(cols[6], nb_l) && nb_l >= 0 &&
                                   opt_fail_ok && opt_ct_ok && eot_ok && opt_rearm_ok);
            const bool is_l = (is_l_v != 0);
            const datetime nb = (datetime)nb_l;
            const int saved_fail = (int)fail_l;
            const datetime saved_ct = (datetime)ct_l;
            // V466-15: Reject persisted P| records with foreign symbol or unowned magic as corrupt.
            const bool sym_ok = (m_cfg.symbol == "" || sm == m_cfg.symbol);
            const bool mag_ok = (m_cfg.magic_base == 0 || TSB::IsOwnedMagic(mg, m_cfg.magic_base));
            if(!parse_ok || sm == "" || tp <= 0.0 || !sym_ok || !mag_ok)
              {
               record_bad = true;
               continue;
              }
            if((ArraySize(m_pending_tp) + ArraySize(tmp_pending)) < 64)
              {
               bool dup = false;
               for(int q = 0; q < ArraySize(m_pending_tp); ++q)
                 {
                  if((pk > 0 && m_pending_tp[q].pos_key == pk) ||
                     (pk == 0 && m_pending_tp[q].pos_key == 0 &&
                      ((saved_eot > 0 && m_pending_tp[q].entry_order_ticket == saved_eot) ||
                       (saved_eot == 0 && m_pending_tp[q].entry_order_ticket == 0 &&
                        m_pending_tp[q].symbol == sm && m_pending_tp[q].magic == mg &&
                        m_pending_tp[q].pos_is_long == is_l && MathAbs(m_pending_tp[q].tp_price - tp) <= 1e-9))))
                    { dup = true; break; }
                 }
               for(int q = 0; !dup && q < ArraySize(tmp_pending); ++q)
                 {
                  if((pk > 0 && tmp_pending[q].pos_key == pk) ||
                     (pk == 0 && tmp_pending[q].pos_key == 0 &&
                      ((saved_eot > 0 && tmp_pending[q].entry_order_ticket == saved_eot) ||
                       (saved_eot == 0 && tmp_pending[q].entry_order_ticket == 0 &&
                        tmp_pending[q].symbol == sm && tmp_pending[q].magic == mg &&
                        tmp_pending[q].pos_is_long == is_l && MathAbs(tmp_pending[q].tp_price - tp) <= 1e-9))))
                    { dup = true; break; }
                 }
               if(!dup)
                 {
                  const int ins = ArraySize(tmp_pending);
                  ArrayResize(tmp_pending, ins + 1);
                  tmp_pending[ins].Reset();
                  tmp_pending[ins].pos_key            = pk;
                  tmp_pending[ins].entry_order_ticket = saved_eot;
                  tmp_pending[ins].symbol             = sm;
                  tmp_pending[ins].tp_price           = tp;
                  tmp_pending[ins].magic              = mg;
                  tmp_pending[ins].pos_is_long        = is_l;
                  tmp_pending[ins].not_before_ts      = nb;
                  tmp_pending[ins].failures           = saved_fail;
                  tmp_pending[ins].created_time       = (saved_ct > 0 ? saved_ct : (HasInner() ? m_inner.GetServerTime() : 0));
                  tmp_pending[ins].async_rearm_count  = (int)rearm_cnt_l;
                 }
              }
           }
         else
           {
            record_bad = true;
           }
        }
      if(!has_ver || record_bad || !has_crc || !has_end || !end_is_last || TSB_FNV1a(crc_body) != expected_crc)
        {
         m_reverse_suspect_halt = true;
         if(payload != "" && !StateStore_Save(key + "_quarantine", payload))
            Kernel_Log("AMP_TP_QUARANTINE_SAVE_FAIL", StringFormat("key=%s op=LOAD", key));
         Kernel_Log("AMP_TP_STATE_CORRUPT", StringFormat("key=%s ver=%d crc=%d end=%d halt=1",
                    key, (has_ver ? 1 : 0), (has_crc ? 1 : 0), (end_is_last ? 1 : 0)));
         return;
        }
      if(loaded_halt)
         m_reverse_suspect_halt = true;
      for(int i = 0; i < ArraySize(tmp_active); ++i)
        {
         const int ins = ArraySize(m_active_tp);
         ArrayResize(m_active_tp, ins + 1);
         m_active_tp[ins] = tmp_active[i];
        }
      for(int i = 0; i < ArraySize(tmp_pending); ++i)
        {
         const int ins = ArraySize(m_pending_tp);
         ArrayResize(m_pending_tp, ins + 1);
         m_pending_tp[ins] = tmp_pending[i];
        }
     }

   void AddReverseWatch(const string sym, const ulong magic, const bool parent_is_long, const ulong ord_ticket)
     {
      if(sym == "" || !HasInner())
         return;
      const datetime now_t = m_inner.GetServerTime();
      const datetime exp_t = (now_t > 0 ? (datetime)(now_t + 15) : 0);
      const int n = ArraySize(m_reverse_watch);
      if(n >= 16)
        {
         for(int i = 1; i < n; ++i)
            m_reverse_watch[i - 1] = m_reverse_watch[i];
         ArrayResize(m_reverse_watch, n - 1);
        }
      const int ins = ArraySize(m_reverse_watch);
      ArrayResize(m_reverse_watch, ins + 1);
      m_reverse_watch[ins].Reset();
      m_reverse_watch[ins].symbol         = sym;
      m_reverse_watch[ins].magic          = magic;
      m_reverse_watch[ins].parent_is_long = parent_is_long;
      m_reverse_watch[ins].order_ticket   = ord_ticket;
      m_reverse_watch[ins].expires_at     = exp_t;
     }

   int FindActiveByOrderTicket(const ulong ord_ticket) const
     {
      if(ord_ticket == 0)
         return(-1);
      for(int i = 0; i < ArraySize(m_active_tp); ++i)
        {
         if(m_active_tp[i].order_ticket == ord_ticket)
            return(i);
        }
      return(-1);
     }

   ulong ResolveTPKeyFromOrder(const OrderInfo &ord) const
     {
      const ulong parsed = AMP_ParseTPTicket(ord.comment);
      if(parsed > 0)
         return(parsed);
      const int aidx = FindActiveByOrderTicket(ord.ticket);
      if(aidx >= 0)
         return(m_active_tp[aidx].pos_key);
      return(0);
     }

   bool IsAMPTrackedTPOrder(const OrderInfo &ord) const
     {
      return(AMP_IsTPOrderComment(ord.comment) || FindActiveByOrderTicket(ord.ticket) >= 0);
     }

   void RecordActiveTP(const ulong pos_key, const string sym, const double tp_px, const ulong magic,
                       const ulong order_ticket = 0, const bool async_unconfirmed = false)
     {
      if(pos_key == 0 || sym == "" || !TSB::IsFinite(tp_px) || tp_px <= 0.0)
         return;
      const long cur_day = CurrentServerDay();
      const int n = ArraySize(m_active_tp);
      for(int i = 0; i < n; ++i)
        {
         if(m_active_tp[i].pos_key == pos_key)
           {
            bool dirty = false;
            if(m_active_tp[i].symbol != sym) { m_active_tp[i].symbol = sym; dirty = true; }
            if(MathAbs(m_active_tp[i].tp_price - tp_px) > 1e-9) { m_active_tp[i].tp_price = tp_px; dirty = true; }
            if(m_active_tp[i].magic != magic) { m_active_tp[i].magic = magic; dirty = true; }
            if(order_ticket > 0 && m_active_tp[i].order_ticket != order_ticket) { m_active_tp[i].order_ticket = order_ticket; dirty = true; }
            if(cur_day > 0 && m_active_tp[i].placed_day != cur_day) { m_active_tp[i].placed_day = cur_day; dirty = true; }
            if(m_active_tp[i].async_unconfirmed != async_unconfirmed)
              {
               m_active_tp[i].async_unconfirmed = async_unconfirmed;
               if(async_unconfirmed)
                 {
                  m_active_tp[i].async_rearm_count = 0;
                  if(HasInner())
                     m_active_tp[i].created_time = m_inner.GetServerTime();
                 }
               dirty = true;
              }
            if(dirty)
               SaveTPState();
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
            Kernel_Log("AMP_TP_TABLE_FULL", StringFormat("list=active cap=64 sym=%s key=%llu halt=1", sym, pos_key));
            SetReverseSuspectHalt();
            return;
           }
        }
      const int ins = ArraySize(m_active_tp);
      ArrayResize(m_active_tp, ins + 1);
      m_active_tp[ins].Reset();
      m_active_tp[ins].pos_key      = pos_key;
      m_active_tp[ins].order_ticket = order_ticket;
      m_active_tp[ins].symbol       = sym;
      m_active_tp[ins].tp_price     = tp_px;
      m_active_tp[ins].magic             = magic;
      m_active_tp[ins].placed_day        = cur_day;
      m_active_tp[ins].async_unconfirmed = async_unconfirmed;
      if(async_unconfirmed && HasInner())
         m_active_tp[ins].created_time = m_inner.GetServerTime();
      SaveTPState();
     }

   void ClearActiveTP(const ulong pos_key, const ulong key2 = 0)
     {
      bool changed = false;
      for(int i = ArraySize(m_active_tp) - 1; i >= 0; --i)
        {
         const ulong k = m_active_tp[i].pos_key;
         if((pos_key > 0 && k == pos_key) || (key2 > 0 && k == key2))
           {
            const int n = ArraySize(m_active_tp);
            for(int j = i + 1; j < n; ++j)
               m_active_tp[j - 1] = m_active_tp[j];
            ArrayResize(m_active_tp, n - 1);
            changed = true;
           }
        }
      if(changed)
         SaveTPState();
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

   void RecordPendingTP(const ulong pos_key, const string sym, const double tp_px, const ulong magic, const ulong seq = 0,
                        const datetime not_before = 0, const bool is_long = true, const ulong entry_ord_ticket = 0)
     {
      if(sym == "" || !TSB::IsFinite(tp_px) || tp_px <= 0.0)
         return;
      const int n = ArraySize(m_pending_tp);
      for(int i = 0; i < n; ++i)
        {
         const bool match_key = (pos_key > 0 && m_pending_tp[i].pos_key == pos_key);
         const bool match_unres = (pos_key == 0 && m_pending_tp[i].pos_key == 0 &&
                                   ((entry_ord_ticket > 0 && m_pending_tp[i].entry_order_ticket == entry_ord_ticket) ||
                                    (entry_ord_ticket == 0 && m_pending_tp[i].entry_order_ticket == 0 &&
                                     m_pending_tp[i].symbol == sym && m_pending_tp[i].magic == magic &&
                                     m_pending_tp[i].pos_is_long == is_long && MathAbs(m_pending_tp[i].tp_price - tp_px) <= 1e-9)));
         if(match_key || match_unres)
           {
            m_pending_tp[i].symbol        = sym;
            m_pending_tp[i].tp_price      = tp_px;
            m_pending_tp[i].magic         = magic;
            m_pending_tp[i].pos_is_long   = is_long;
            m_pending_tp[i].recorded_seq  = seq;
            if(entry_ord_ticket > 0)
               m_pending_tp[i].entry_order_ticket = entry_ord_ticket;
            if(not_before > 0)
               m_pending_tp[i].not_before_ts = not_before;
            SaveTPState();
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
                  if(m_pending_tp[i].pos_key == 0)
                     continue;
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
            Kernel_Log("AMP_TP_TABLE_FULL", StringFormat("list=pending cap=64 sym=%s key=%llu halt=1", sym, pos_key));
            SetReverseSuspectHalt();
            return;
           }
        }
      const int ins = ArraySize(m_pending_tp);
      ArrayResize(m_pending_tp, ins + 1);
      m_pending_tp[ins].Reset();
      m_pending_tp[ins].pos_key            = pos_key;
      m_pending_tp[ins].entry_order_ticket = entry_ord_ticket;
      m_pending_tp[ins].symbol             = sym;
      m_pending_tp[ins].tp_price      = tp_px;
      m_pending_tp[ins].magic         = magic;
      m_pending_tp[ins].pos_is_long   = is_long;
      m_pending_tp[ins].created_time  = (HasInner() ? m_inner.GetServerTime() : 0);
      m_pending_tp[ins].recorded_seq  = seq;
      m_pending_tp[ins].not_before_ts = not_before;
      SaveTPState();
     }

   void ClearPendingTP(const ulong pos_key, const ulong key2 = 0)
     {
      bool changed = false;
      for(int i = ArraySize(m_pending_tp) - 1; i >= 0; --i)
        {
         const ulong k = m_pending_tp[i].pos_key;
         if((pos_key > 0 && k == pos_key) || (key2 > 0 && k == key2))
           {
            const int n = ArraySize(m_pending_tp);
            for(int j = i + 1; j < n; ++j)
               m_pending_tp[j - 1] = m_pending_tp[j];
            ArrayResize(m_pending_tp, n - 1);
            changed = true;
           }
        }
      if(changed)
         SaveTPState();
     }

   int RecordPendingTPFailure(const int pidx, const datetime now_t, const ulong now_ms, const bool force_clear = false)
     {
      m_pending_tp[pidx].failures++;
      m_pending_tp[pidx].last_try_time = now_t;
      m_pending_tp[pidx].last_try_ms   = now_ms;
      const int fails = m_pending_tp[pidx].failures;
      if(force_clear)
         ClearPendingTP(m_pending_tp[pidx].pos_key);
      else
        {
         SaveTPState();
         if(fails >= 5 && (fails % 5) == 0)
            Kernel_Log("AMP_TP_REARM_EXHAUSTED", StringFormat("sym=%s key=%llu fails=%d backoff=active",
                         m_pending_tp[pidx].symbol, m_pending_tp[pidx].pos_key, fails));
        }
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
            if(!AMP_IsCancelConfirmed(cr))
              {
               if(still_open && recheck.is_long == pos_is_long)
                  RecordPendingTP(pos_key, symbol, tp_price, magic, m_poll_seq);
               Kernel_Log("AMP_TP_POST_PLACE_CANCEL_FAIL", StringFormat("sym=%s key=%llu ord=%llu rc=%s reason=%d",
                            symbol, pos_key, tp_res.order_ticket, TSB::RCToString(cr.code), (int)cr.reason));
               return(RetMakeReason(RC_RETRYABLE, cr.last_error, cr.reason, "AMP_TP_CANCEL_UNCONFIRMED"));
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
                  SetReverseSuspectHalt();
                  return(RetMakeReason(RC_FATAL, cr.last_error, RR_AmbiguousSend, "AMP_TP_REVERSE_SUSPECT"));
                 }
               // V464-10: Watch for late-registering reverse fills over the next 15s.
               AddReverseWatch(symbol, magic, pos_is_long, tp_res.order_ticket);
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
         bool is_async_unconfirmed = (sr.reason == RR_AcceptedAsync);
         if(is_async_unconfirmed && tp_res.order_ticket > 0)
           {
            OrderInfo chk_live_o[];
            const int n_lo = m_inner.GetOpenOrders(symbol, 0, false, chk_live_o);
            if(n_lo >= 0 && m_inner.LastReadOk())
              {
               for(int lo = 0; lo < n_lo; ++lo)
                 {
                  if(chk_live_o[lo].ticket == tp_res.order_ticket)
                    { is_async_unconfirmed = false; break; }
                 }
              }
           }
         RecordActiveTP(pos_key, symbol, tp_price, magic, tp_res.order_ticket, is_async_unconfirmed);
        }
      return(sr);
     }

   // Cancels all resting TP orders matching key1 or key2 (scoped to owner_magic when known).
   RetInfo CancelTPOrdersForKeys(const ulong key1, const ulong key2, const ulong owner_magic, bool &canceled_any,
                                 const string symbol_filter = "")
     {
      canceled_any = false;
      m_last_canceled_tp_px = 0.0;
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
         const ulong parsed = ResolveTPKeyFromOrder(orders[i]);
         if(MatchesTPKey(parsed, key1, key2))
           {
            if(orders[i].price_open > 0.0 && m_last_canceled_tp_px <= 0.0)
               m_last_canceled_tp_px = orders[i].price_open;
            const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
            if(!AMP_IsCancelConfirmed(cr))
               return(cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
            if(cr.code == RC_SKIPPED &&
               CheckReverseAfterSkippedCancel(orders[i].symbol, parsed, (orders[i].side == ES_Short), orders[i].magic, orders[i].ticket, "CANCEL_KEY"))
               return(RetMakeReason(RC_FATAL, 0, RR_AmbiguousSend, "AMP_TP_REVERSE_SUSPECT"));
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
      m_deinit_sweep_last_try = 0;
      m_deinit_sweep_last_ms = 0;
      m_reverse_suspect_halt = false;
      m_late_disabled_reverse_suspect = false;
      m_was_mutable = false;
      m_tp_state_loaded = false;
      m_saw_broker_tp_orders = false;
      m_last_state_key = "";
      m_loaded_state_key = "";
      m_last_canceled_tp_px = 0.0;
     }

   void ResetInstanceRuntimeState()
     {
      ArrayResize(m_active_tp, 0);
      ArrayResize(m_pending_tp, 0);
      ArrayResize(m_reverse_watch, 0);
      m_reverse_suspect_halt = false;
      m_deinit_sweep_pending  = false;
      m_deinit_sweep_magic    = 0;
      m_deinit_sweep_last_try = 0;
      m_deinit_sweep_last_ms  = 0;
      m_was_mutable           = false;
      m_saw_broker_tp_orders = false;
      m_poll_seq             = 0;
      m_last_state_key       = "";
      m_loaded_state_key     = "";
     }

   void Configure(IPlatformAdapter *inner, const AMPFuturesConfig &cfg)
     {
      SetInner(inner);
      m_cfg = cfg;
      const string new_key = TPStateKey();
      if(m_last_state_key != "" && new_key != m_last_state_key)
         ResetInstanceRuntimeState();
      if(HasInner() && new_key != "")
         m_last_state_key = new_key;
      m_has_read_override = false;
      m_tp_state_loaded = false;
      if(StateStore_HasStore())
         LoadTPState();
     }

   void SetConfig(const AMPFuturesConfig &cfg)
     {
      m_cfg = cfg;
      const string new_key = TPStateKey();
      if(m_last_state_key != "" && new_key != m_last_state_key)
         ResetInstanceRuntimeState();
      if(HasInner() && new_key != "")
         m_last_state_key = new_key;
      m_has_read_override = false;
      m_tp_state_loaded = false;
      if(StateStore_HasStore())
         LoadTPState();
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
      m_has_read_override = false;
      if(!HasInner())
        {
         out.ret = RetMake(RC_FATAL, 0, "AMP_NO_INNER");
         return(out.ret);
        }
      if(!m_cfg.enabled)
         return(m_inner.SendOrder(req, out));
      if(m_reverse_suspect_halt && !req.reduce_only)
        {
         out.ret = RetMakeReason(RC_FATAL, 0, RR_AmbiguousSend, "AMP_TP_REVERSE_SUSPECT_HALT");
         return(out.ret);
        }
      if(!m_cfg.use_resting_limit_tp || req.tp <= 0.0)
         return(m_inner.SendOrder(req, out));
      if(req.kind != OK_Market)
        {
         Kernel_Log("AMP_PENDING_ENTRY_TP_REJECTED", StringFormat("sym=%s kind=%d tp=%.5f", req.symbol, (int)req.kind, req.tp));
         out.ret = RetMake(RC_FATAL, 0, "AMP_PENDING_ENTRY_TP_UNSUPPORTED");
         return(out.ret);
        }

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
        {
         RecordPendingTP(0, req.symbol, req.tp, pos_magic, 0, 0, req_long, out.order_ticket);
         return(MakeTPDeferred(r, out));
        }

      bool canceled_any = false;
      const RetInfo cr = CancelTPOrdersForKeys(pos_key, pos_ticket, pos_magic, canceled_any, req.symbol);
      if(!AMP_IsCancelConfirmed(cr))
        {
         RecordPendingTP(pos_key, req.symbol, req.tp, pos_magic, 0, 0, pos_is_long);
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
         if(tp_ret.reason != RR_PositionClosed && tp_ret.reason != RR_AmbiguousSend)
            RecordPendingTP(pos_key, req.symbol, req.tp, pos_magic, 0, 0, pos_is_long);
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
      // V467-12: Confirmed absent position must not call inner ModifyPosition; sweep any orphan TP and return RR_PositionClosed.
      if(!found_pos)
        {
         bool dummy = false;
         const RetInfo cr = CancelTPOrdersForKeys(tp_key, live_ticket, owner_magic, dummy, "");
         if(!AMP_IsCancelConfirmed(cr))
            return(cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
         ClearPendingTP(tp_key, live_ticket);
         ClearActiveTP(tp_key, live_ticket);
         return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POSITION_ALREADY_CLOSED"));
        }
      bool sl_modified = false;
      RetInfo r = RetMakeReason(RC_SKIPPED, 0, RR_NoChanges, "NO_CHANGES");

      if(MathAbs(pos.sl - sl) > 1e-9 || MathAbs(pos.tp) > 1e-9)
        {
         r = m_inner.ModifyPosition(live_ticket, sl, 0.0);
         if(r.code == RC_SKIPPED && (r.reason == RR_PositionClosed || r.last_error == 10036))
           {
            bool dummy = false;
            const RetInfo cr = CancelTPOrdersForKeys(tp_key, live_ticket, owner_magic, dummy, pos.symbol);
            if(!AMP_IsCancelConfirmed(cr))
               return(cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
            ClearPendingTP(tp_key, live_ticket);
            ClearActiveTP(tp_key, live_ticket);
            return(r);
           }
         if(r.code != RC_OK && r.code != RC_SKIPPED)
            return(r);
         sl_modified = (r.code == RC_OK);
        }

      if(tp <= 0.0)
        {
         // V466-04: Confirm resting TP cancel BEFORE wiping pending/active TP tracking.
         bool canceled = false;
         const RetInfo cr = CancelTPOrdersForKeys(tp_key, live_ticket, owner_magic, canceled, pos.symbol);
         if(!AMP_IsCancelConfirmed(cr))
           {
            RetInfo cerr = (cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
            if(sl_modified)
               cerr.msg = "SL_OK_TP_FAIL:" + cerr.msg;
            return(cerr);
           }
         ClearPendingTP(tp_key, live_ticket);
         ClearActiveTP(tp_key, live_ticket);
         if(sl_modified)
            return(r.reason == RR_AcceptedAsync ? r : RetOk("OK"));
         if(canceled)
            return(RetOk("AMP_TP_UPDATED"));
         return(r);
        }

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
         const ulong parsed = ResolveTPKeyFromOrder(orders[i]);
         if(MatchesTPKey(parsed, tp_key, live_ticket))
           {
            if(!match_exists &&
               parsed == tp_key &&
               orders[i].side == expected_side &&
               MathAbs(orders[i].price_open - tp) <= 1e-9 &&
               MathAbs(orders[i].volume - pos.volume) <= 1e-9)
              {
               match_exists = true;
               RecordActiveTP(tp_key, pos.symbol, tp, pos.magic, orders[i].ticket);
              }
            else
              {
               const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
               if(!AMP_IsCancelConfirmed(cr))
                 {
                  RetInfo cerr = (cr.reason == RR_AcceptedAsync ? RetMakeReason(RC_RETRYABLE, cr.last_error, RR_AcceptedAsync, "AMP_TP_CANCEL_ASYNC") : cr);
                  if(sl_modified)
                     cerr.msg = "SL_OK_TP_FAIL:" + cerr.msg;
                  return(cerr);
                 }
               if(cr.code == RC_SKIPPED)
                 {
                  if(CheckReverseAfterSkippedCancel(pos.symbol, tp_key, pos.is_long, pos.magic, orders[i].ticket, "MOD_REPLACE"))
                     return(RetMake(RC_FATAL, 0, "AMP_TP_REVERSE_SUSPECT"));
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
         RetInfo pr = PlaceRestingTP(pos.symbol, tp_key, pos.is_long, pos.volume, tp, pos.magic, FP_RETURN, true);
         if(pr.code == RC_OK)
           {
            ClearPendingTP(tp_key);
            if(sl_modified && r.reason == RR_AcceptedAsync && pr.reason == RR_None)
               pr.reason = RR_AcceptedAsync;
           }
         else
           {
            if(pr.msg != "AMP_TP_REVERSE_SUSPECT" && pr.reason != RR_PositionClosed && pr.reason != RR_AmbiguousSend)
               RecordPendingTP(tp_key, pos.symbol, tp, pos.magic, 0, 0, pos.is_long);
            if(sl_modified)
               pr.msg = "SL_OK_TP_FAIL:" + pr.msg;
           }
         return(pr);
        }
      if(sl_modified)
         return(r.reason == RR_AcceptedAsync ? r : RetOk("OK"));
      if(canceled_any)
         return(RetOk("AMP_TP_UPDATED"));
      return(r);
     }

   RetInfo ClosePosition(const ulong ticket, const int deviation_pts)
     {
      m_has_read_override = false;
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "AMP_NO_INNER"));
      ulong  pos_key      = ticket;
      ulong  close_ticket = ticket;
      ulong  owner_magic  = 0;
      string pos_sym      = "";
      bool   pos_is_long  = true;
      bool   pos_read_ok  = true;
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
            pos_key      = TSB::PositionKey(pos);
            // V466-03: Always forward resolved pos.ticket (never raw position_id) to m_inner.ClosePosition.
            if(pos.ticket > 0)
               close_ticket = pos.ticket;
            owner_magic  = pos.magic;
            pos_sym      = pos.symbol;
            pos_is_long  = pos.is_long;
           }
         const int aidx_pre = FindActiveTPIndex(pos_key);
         if(aidx_pre >= 0)
            saved_tp_px = m_active_tp[aidx_pre].tp_price;
         if(pos_read_ok)
           {
            const RetInfo cr = CancelTPOrdersForKeys(pos_key, close_ticket, owner_magic, tp_canceled_pre_close, pos_sym);
            if(saved_tp_px <= 0.0 && m_last_canceled_tp_px > 0.0)
               saved_tp_px = m_last_canceled_tp_px;
            if(!AMP_IsCancelConfirmed(cr))
              {
               tp_cancel_failed = true;
               // Never block an emergency/SL/Kill position close on a stuck resting TP cancel;
               // retry cancel immediately after close and rely on orphan TP pruning if still stuck.
               Kernel_Log("AMP_TP_CANCEL_FAIL", StringFormat("ticket=%llu rc=%s msg=%s",
                          close_ticket, TSB::RCToString(cr.code), cr.msg));
              }
           }
         else
           {
            Kernel_Log("AMP_TP_CANCEL_DEFERRED", StringFormat("ticket=%llu reason=POS_READ_FAILED", close_ticket));
           }
        }
      RetInfo close_ret = m_inner.ClosePosition(close_ticket, deviation_pts);
      if(m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         const bool already_gone = (close_ret.reason == RR_PositionClosed);
         const bool async_close  = (close_ret.reason == RR_AcceptedAsync);
         if(already_gone)
           {
            // V466-03: Confirm position is actually gone before wiping tracking on RR_PositionClosed.
            PositionInfo gone_chk;
            const bool still_live = FindPositionByKey(pos_sym, pos_key, gone_chk);
            if(m_inner.LastReadOk() && !still_live)
              {
               ClearPendingTP(pos_key, close_ticket);
               ClearActiveTP(pos_key, close_ticket);
              }
            else if(still_live)
              {
               Kernel_Log("AMP_CLOSE_STILL_LIVE_CONTRADICTION", StringFormat("sym=%s ticket=%llu key=%llu", pos_sym, close_ticket, pos_key));
              }
           }
         else if(close_ret.code == RC_OK && !async_close)
           {
            // V463-06 + V464-03: Verify position is actually closed (volume == 0) before wiping TP tracking;
            // on read failure, clear stale active record and queue delayed pending re-arm.
            PositionInfo rem_pos;
            const bool still_open = FindPositionByKey(pos_sym, pos_key, rem_pos);
            if(m_inner.LastReadOk() && !still_open)
              {
               ClearPendingTP(pos_key, close_ticket);
               ClearActiveTP(pos_key, close_ticket);
              }
            else if(still_open && rem_pos.volume > 0.0 && saved_tp_px > 0.0)
              {
               ClearActiveTP(pos_key, close_ticket);
               RecordPendingTP(TSB::PositionKey(rem_pos), rem_pos.symbol, saved_tp_px, rem_pos.magic, 0, 0, rem_pos.is_long);
              }
            else if(!m_inner.LastReadOk())
              {
               ClearActiveTP(pos_key, close_ticket);
               if(saved_tp_px > 0.0 && pos_sym != "")
                 {
                  const datetime now_c = m_inner.GetServerTime();
                  RecordPendingTP(pos_key, pos_sym, saved_tp_px, owner_magic, 0, (now_c > 0 ? (datetime)(now_c + 3) : 0), pos_is_long);
                 }
              }
           }
         else if(tp_canceled_pre_close && saved_tp_px > 0.0 && pos_sym != "")
           {
            // Close failed or is async-settling after TP was canceled: delay re-arm on async close so settlement completes first.
            ClearActiveTP(pos_key, close_ticket);
            const datetime now_c = m_inner.GetServerTime();
            const datetime nb_ts = (async_close && now_c > 0 ? (datetime)(now_c + 5) : 0);
            RecordPendingTP(pos_key, pos_sym, saved_tp_px, owner_magic, 0, nb_ts, pos_is_long);
           }
        }
      if((tp_cancel_failed || !pos_read_ok) && m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         bool dummy2 = false;
         const RetInfo cr2 = CancelTPOrdersForKeys(pos_key, close_ticket, owner_magic, dummy2, pos_sym);
         if(!AMP_IsCancelConfirmed(cr2))
           {
            Kernel_Log("AMP_TP_ORPHAN_ALERT", StringFormat("ticket=%llu rc=%s msg=%s",
                       close_ticket, TSB::RCToString(cr2.code), cr2.msg));
            if(close_ret.code == RC_OK)
               close_ret.msg = "CLOSED_TP_ORPHAN_PENDING";
           }
        }
      return(close_ret);
     }

   void CancelAllOwnedRestingTPs(const ulong magic_base, const bool only_orphans = false)
     {
      m_has_read_override = false;
      if(!HasInner() || !m_cfg.enabled || !m_cfg.use_resting_limit_tp || magic_base == 0)
         return;
      if(!m_inner.IsConnected() || !m_inner.IsTradeAllowed())
        {
         m_deinit_sweep_pending = true;
         m_deinit_sweep_magic   = magic_base;
         Kernel_Log("AMP_TP_DEINIT_CANCEL_SKIPPED", StringFormat("magic=%llu connected=%d trade_allowed=%d only_orphans=%d sweep_pending=1",
                      magic_base, (m_inner.IsConnected() ? 1 : 0), (m_inner.IsTradeAllowed() ? 1 : 0), (only_orphans ? 1 : 0)));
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
      PositionInfo positions[];
      int np = 0;
      if(only_orphans)
        {
         np = m_inner.GetOpenPositions("", magic_base, (magic_base > 0), positions);
         if(np < 0 || !m_inner.LastReadOk())
           {
            m_deinit_sweep_pending = true;
            m_deinit_sweep_magic   = magic_base;
            return;
           }
        }
      bool all_canceled = true;
      for(int i = 0; i < no; ++i)
        {
         if(!IsAMPTrackedTPOrder(orders[i]))
            continue;
         if(magic_base > 0 && !TSB::IsOwnedMagic(orders[i].magic, magic_base))
            continue;
         if(only_orphans)
           {
            const ulong tp_key = ResolveTPKeyFromOrder(orders[i]);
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
           }
         const ulong deinit_tp_key = ResolveTPKeyFromOrder(orders[i]);
         const RetInfo cr = m_inner.CancelOrder(orders[i].ticket);
         if(!AMP_IsCancelConfirmed(cr))
           {
            all_canceled = false;
            Kernel_Log("AMP_TP_DEINIT_CANCEL_FAIL", StringFormat("sym=%s ord=%llu rc=%s",
                         orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
           }
         else if(cr.code == RC_SKIPPED)
           {
            // V466-17: Check for reverse fill & register watch when deinit cancel returns RC_SKIPPED.
            CheckReverseAfterSkippedCancel(orders[i].symbol, deinit_tp_key, (orders[i].side == ES_Short),
                                           orders[i].magic, orders[i].ticket, "DEINIT");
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
      if(!only_orphans)
        {
         ArrayResize(m_pending_tp, 0);
         ArrayResize(m_active_tp, 0);
         SaveTPState();
        }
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

   void TriggerReverseSuspectHalt()
     {
      SetReverseSuspectHalt();
     }

   bool IsInnerBound() { return(HasInner()); }

   // V466-17: Unified skipped-cancel handler (immediate opposite-side check + 15s reverse watch).
   bool HandleSkippedCancel(const string symbol, const ulong pos_key, const bool pos_is_long,
                            const ulong magic, const ulong order_ticket, const string site)
     {
      if(!HasInner())
         return(false);
      return(CheckReverseAfterSkippedCancel(symbol, pos_key, pos_is_long, magic, order_ticket, site));
     }

   bool ConsumeLateDisabledReverseSuspect()
     {
      const bool v = m_late_disabled_reverse_suspect;
      m_late_disabled_reverse_suspect = false;
      return(v);
     }

   void ClearReverseSuspectHalt()
     {
      const bool was_halted = m_reverse_suspect_halt;
      if(was_halted)
         Kernel_Log("AMP_TP_REVERSE_HALT_CLEARED", "reason=operator_reset");
      m_reverse_suspect_halt = false;
      // V467-02/03/11: Reset timers/failure counters on retained pending TPs so operator recovery gives a fresh re-arm window.
      m_late_disabled_reverse_suspect = false;
      const datetime reset_now = (HasInner() ? m_inner.GetServerTime() : 0);
      const ulong    reset_ms  = (HasInner() ? m_inner.GetTickCountMs() : 0);
      bool reset_any = false;
      for(int i = 0; i < ArraySize(m_pending_tp); ++i)
        {
         m_pending_tp[i].failures          = 0;
         m_pending_tp[i].last_try_time     = 0;
         m_pending_tp[i].last_try_ms       = 0;
         m_pending_tp[i].created_time      = reset_now;
         m_pending_tp[i].created_ms        = reset_ms;
         m_pending_tp[i].async_rearm_count = 0;
         m_pending_tp[i].async_grace_ticks = 0;
         reset_any = true;
        }
      if(m_cfg.enabled && m_cfg.use_resting_limit_tp)
        {
         if(was_halted || reset_any)
            SaveTPState();
        }
      else if(m_cfg.magic_base > 0)
        {
         AMP_ClearPersistedDisabledReverseHalt(m_cfg.magic_base, m_cfg.symbol, m_cfg.instance_id);
        }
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
      if(m_poll_seq > 0 && !m_saw_broker_tp_orders && ArraySize(m_active_tp) == 0 && ArraySize(m_pending_tp) == 0)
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
         if(!IsAMPTrackedTPOrder(orders[i]))
            continue;
         if(symbol_filter != "" && orders[i].symbol != symbol_filter)
            continue;
         const ulong tp_key = ResolveTPKeyFromOrder(orders[i]);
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
   // V466-20: suppress_new_tp_mutations=true suppresses new/replacement TP placements while still permitting
   // strictly risk-reducing orphan/duplicate/wrong-side/deinit cancels when connected & trade-allowed.
   void MaintainBroker(const string symbol_filter, const ulong magic_base, const bool filter_magic, const bool suppress_new_tp_mutations)
     {
      m_has_read_override = false;
      if(!HasInner())
         return;
      // When connected during OnDeinit teardown, CancelAllOwnedRestingTPs cancels all owned TPs;
      // if deferred until reconnect inside live MaintainBroker, the EA is running again so only orphan TPs are swept.
      if(m_deinit_sweep_pending && m_inner.IsConnected() && m_inner.IsTradeAllowed())
        {
         bool sweep_due = true;
         const datetime sw_now = m_inner.GetServerTime();
         const ulong    sw_ms  = m_inner.GetTickCountMs();
         const bool     sw_adv = (sw_now > 0 && m_deinit_sweep_last_try > 0 && sw_now > m_deinit_sweep_last_try);
         if(sw_adv)
           {
            if((sw_now - m_deinit_sweep_last_try) < 5)
               sweep_due = false;
           }
         else if(m_deinit_sweep_last_ms > 0 && sw_ms >= m_deinit_sweep_last_ms && (sw_ms - m_deinit_sweep_last_ms) < 5000)
           {
            sweep_due = false;
           }
         if(sweep_due)
           {
            if(sw_now > 0)
               m_deinit_sweep_last_try = sw_now;
            if(sw_ms > 0)
               m_deinit_sweep_last_ms = sw_ms;
           }
         const ulong smag = (m_deinit_sweep_magic > 0 ? m_deinit_sweep_magic : magic_base);
         if(sweep_due && smag > 0)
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
                  if(!IsAMPTrackedTPOrder(sw_orders[i]))
                     continue;
                  if(!TSB::IsOwnedMagic(sw_orders[i].magic, smag))
                     continue;
                  // Always preserve live resting TPs protecting an open parent position; cancel orphans only.
                  bool has_parent = false;
                  const ulong tp_key = ResolveTPKeyFromOrder(sw_orders[i]);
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
                     else if(cr.code == RC_SKIPPED)
                       {
                        // V466-17: Check for reverse fill & register watch on deferred deinit sweep RC_SKIPPED.
                        CheckReverseAfterSkippedCancel(sw_orders[i].symbol, tp_key, (sw_orders[i].side == ES_Short),
                                                       sw_orders[i].magic, sw_orders[i].ticket, "DEINIT_DEFERRED");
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
         else if(smag == 0)
           {
            m_deinit_sweep_pending = false;
            m_deinit_sweep_magic   = 0;
           }
        }
      // Poll bounded late-reverse watches even when resting Limit TP is disabled (e.g. DISABLED_SWEEP watch).
      if(ArraySize(m_reverse_watch) > 0 && (!m_cfg.enabled || !m_cfg.use_resting_limit_tp))
        {
         PositionInfo w_out[];
         const int w_np = m_inner.GetOpenPositions("", 0, false, w_out);
         if(w_np >= 0 && m_inner.LastReadOk())
           {
            const datetime now_w = m_inner.GetServerTime();
            for(int wi = ArraySize(m_reverse_watch) - 1; wi >= 0; --wi)
              {
               bool detected = false;
               for(int p = 0; p < w_np; ++p)
                 {
                  if(w_out[p].symbol == m_reverse_watch[wi].symbol &&
                     w_out[p].is_long != m_reverse_watch[wi].parent_is_long &&
                     (m_reverse_watch[wi].magic == 0 || w_out[p].magic == m_reverse_watch[wi].magic))
                    {
                     detected = true;
                     m_late_disabled_reverse_suspect = true;
                     SetReverseSuspectHalt();
                     Kernel_Log("AMP_TP_LATE_REVERSE_SUSPECT", StringFormat("sym=%s ord=%llu rev_ticket=%llu halt=1 mode=disabled",
                                  m_reverse_watch[wi].symbol, m_reverse_watch[wi].order_ticket, w_out[p].ticket));
                     break;
                    }
                 }
               m_reverse_watch[wi].ticks_seen++;
               if(m_reverse_watch[wi].expires_at == 0 && now_w > 0)
                  m_reverse_watch[wi].expires_at = (datetime)(now_w + 15);
               const bool expired_w = ((m_reverse_watch[wi].expires_at > 0 && now_w > 0 && now_w >= m_reverse_watch[wi].expires_at) ||
                                       m_reverse_watch[wi].ticks_seen >= 30);
               if(detected || expired_w)
                 {
                  const int wn = ArraySize(m_reverse_watch);
                  for(int k = wi + 1; k < wn; ++k)
                     m_reverse_watch[k - 1] = m_reverse_watch[k];
                  ArrayResize(m_reverse_watch, wn - 1);
                 }
              }
           }
        }
      if(!m_cfg.enabled || !m_cfg.use_resting_limit_tp)
         return;
      if((!m_tp_state_loaded || (m_loaded_state_key != "" && TPStateKey() != m_loaded_state_key)) && StateStore_HasStore())
         LoadTPState();

      const bool cur_mutable = (symbol_filter != "" ? CanMutateSymbol(symbol_filter) : (m_inner.IsConnected() && m_inner.IsTradeAllowed()));
      const bool reopen_edge = (cur_mutable && !m_was_mutable);
      m_was_mutable = cur_mutable;

      PositionInfo out[];
      const int np = m_inner.GetOpenPositions(symbol_filter, magic_base, filter_magic, out);
      if(np < 0 || !m_inner.LastReadOk())
         return;

      // V464-10: Check bounded late-reverse watches after RC_SKIPPED TP cancels.
      if(ArraySize(m_reverse_watch) > 0)
        {
         const datetime now_w = m_inner.GetServerTime();
         for(int wi = ArraySize(m_reverse_watch) - 1; wi >= 0; --wi)
           {
            bool detected = false;
            for(int p = 0; p < np; ++p)
              {
               if(out[p].symbol == m_reverse_watch[wi].symbol &&
                  out[p].is_long != m_reverse_watch[wi].parent_is_long &&
                  (m_reverse_watch[wi].magic == 0 || out[p].magic == m_reverse_watch[wi].magic))
                 {
                  detected = true;
                  SetReverseSuspectHalt();
                  Kernel_Log("AMP_TP_LATE_REVERSE_SUSPECT", StringFormat("sym=%s ord=%llu rev_ticket=%llu halt=1",
                               m_reverse_watch[wi].symbol, m_reverse_watch[wi].order_ticket, out[p].ticket));
                  break;
                 }
              }
            m_reverse_watch[wi].ticks_seen++;
            if(m_reverse_watch[wi].expires_at == 0 && now_w > 0)
               m_reverse_watch[wi].expires_at = (datetime)(now_w + 15);
            const bool expired_w = ((m_reverse_watch[wi].expires_at > 0 && now_w > 0 && now_w >= m_reverse_watch[wi].expires_at) ||
                                    m_reverse_watch[wi].ticks_seen >= 30);
            if(detected || expired_w)
              {
               const int wn = ArraySize(m_reverse_watch);
               for(int k = wi + 1; k < wn; ++k)
                  m_reverse_watch[k - 1] = m_reverse_watch[k];
               ArrayResize(m_reverse_watch, wn - 1);
              }
           }
        }

      OrderInfo orders[];
      const int no = m_inner.GetOpenOrders(symbol_filter, 0, false, orders);
      if(no < 0 || !m_inner.LastReadOk())
         return;
      m_saw_broker_tp_orders = false;
      for(int oi = 0; oi < no; ++oi)
        {
         if(IsAMPTrackedTPOrder(orders[oi]))
           { m_saw_broker_tp_orders = true; break; }
        }
      if(reopen_edge && m_saw_broker_tp_orders)
         Kernel_Log("AMP_SESSION_REOPEN_SWEEP", StringFormat("sym=%s orders=%d", symbol_filter, no));
      m_poll_seq++;
      if(no <= 0 && ArraySize(m_pending_tp) <= 0 && ArraySize(m_active_tp) <= 0)
         return;

      bool tp_matched[];
      ArrayResize(tp_matched, np);
      for(int p = 0; p < np; ++p)
         tp_matched[p] = false;

      for(int i = 0; i < no; ++i)
        {
         if(!IsAMPTrackedTPOrder(orders[i]))
            continue;
         if(symbol_filter != "" && orders[i].symbol != symbol_filter)
            continue;

         const ulong tp_key = ResolveTPKeyFromOrder(orders[i]);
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
                  else if(dr.code == RC_SKIPPED)
                     CheckReverseAfterSkippedCancel(out[match_idx].symbol, live_key, out[match_idx].is_long,
                                                    out[match_idx].magic, orders[i].ticket, "DEDUP");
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
               RecordActiveTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, orders[i].ticket);
              }
            else if(owned_ord && CanMutateSymbol(orders[i].symbol))
              {
               if(side_ok && !suppress_new_tp_mutations && !m_reverse_suspect_halt)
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
                  if(cr.code == RC_SKIPPED)
                    {
                     if(CheckReverseAfterSkippedCancel(out[match_idx].symbol, live_key, out[match_idx].is_long,
                                                       out[match_idx].magic, orders[i].ticket, "REPLACE"))
                        continue;
                     PositionInfo rechk;
                     const bool still_open = FindPositionByKey(out[match_idx].symbol, live_key, rechk);
                     if(!m_inner.LastReadOk() || !still_open || rechk.is_long != out[match_idx].is_long ||
                        MathAbs(rechk.volume - out[match_idx].volume) > 1e-9)
                       {
                        Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=REPLACE_SKIP msg=PARENT_CHANGED_AFTER_SKIP",
                                     out[match_idx].symbol, orders[i].ticket));
                        continue;
                       }
                    }
                  if(!tick_ok)
                    {
                     RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq, 0, out[match_idx].is_long);
                     Kernel_Log("AMP_TP_RESYNC_FAIL", StringFormat("sym=%s ord=%llu op=REPLACE_SKIP msg=TICK_UNAVAILABLE_OVERSIZED_CANCELLED",
                                  out[match_idx].symbol, orders[i].ticket));
                     continue;
                    }
                  const bool favorable_side = (out[match_idx].is_long
                                               ? (orders[i].price_open > tick.bid)
                                               : (orders[i].price_open < tick.ask));
                  if(!favorable_side)
                    {
                     RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq, 0, out[match_idx].is_long);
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
                        RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq, 0, out[match_idx].is_long);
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
                  else if(cr.code == RC_SKIPPED &&
                          CheckReverseAfterSkippedCancel(out[match_idx].symbol, live_key, out[match_idx].is_long,
                                                         out[match_idx].magic, orders[i].ticket,
                                                         (side_ok ? "SUPPRESSED" : "WRONG_SIDE")))
                     continue;
                  else if(side_ok)
                    {
                     ClearActiveTP(live_key);
                     RecordPendingTP(live_key, out[match_idx].symbol, orders[i].price_open, out[match_idx].magic, m_poll_seq, 0, out[match_idx].is_long);
                    }
                  else
                    {
                     Kernel_Log("AMP_TP_WRONG_SIDE_CANCELED", StringFormat("sym=%s key=%llu ord=%llu",
                                  out[match_idx].symbol, live_key, orders[i].ticket));
                     const int aidx = FindActiveTPIndex(live_key);
                     const double prev_active_tp = (aidx >= 0 ? m_active_tp[aidx].tp_price : 0.0);
                     ClearActiveTP(live_key);
                     if(prev_active_tp > 0.0)
                        RecordPendingTP(live_key, out[match_idx].symbol, prev_active_tp, out[match_idx].magic, m_poll_seq, 0, out[match_idx].is_long);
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
                     out[p].magic == orders[i].magic &&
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
                  else if(ocr.code == RC_SKIPPED)
                     CheckReverseAfterSkippedCancel(orders[i].symbol, tp_key, (orders[i].side == ES_Short), orders[i].magic, orders[i].ticket, "ORPHAN_SYM");
                 }
              }
            else
              {
               PositionInfo orphan_pos;
               const bool found_orphan_parent = FindPositionByKey(orders[i].symbol, tp_key, orphan_pos);
               if((!found_orphan_parent || orphan_pos.magic != orders[i].magic) && m_inner.LastReadOk())
                 {
                  const RetInfo ocr = m_inner.CancelOrder(orders[i].ticket);
                  if(!AMP_IsCancelConfirmed(ocr))
                     Kernel_Log("AMP_TP_CANCEL_UNCONFIRMED", StringFormat("site=orphan_all sym=%s ord=%llu rc=%s", orders[i].symbol, orders[i].ticket, TSB::RCToString(ocr.code)));
                  else if(ocr.code == RC_SKIPPED)
                     CheckReverseAfterSkippedCancel(orders[i].symbol, tp_key, (orders[i].side == ES_Short), orders[i].magic, orders[i].ticket, "ORPHAN_ALL");
                 }
              }
           }
        }

      if(ArraySize(m_pending_tp) > 0)
        {
         // V464-04: Resolve any unresolved (pos_key == 0) async-entry pending TPs to newly settled open positions, or expire after 120s TTL.
         const datetime unres_now = m_inner.GetServerTime();
         bool unres_changed = false;
         for(int j = ArraySize(m_pending_tp) - 1; j >= 0; --j)
           {
            if(m_pending_tp[j].pos_key != 0)
               continue;
            int match_cnt = 0;
            int match_p = -1;
            if(m_pending_tp[j].entry_order_ticket > 0)
              {
               for(int p = 0; p < np; ++p)
                 {
                  if(tp_matched[p])
                     continue;
                  if(out[p].symbol == m_pending_tp[j].symbol &&
                     out[p].magic == m_pending_tp[j].magic &&
                     out[p].is_long == m_pending_tp[j].pos_is_long &&
                     (out[p].ticket == m_pending_tp[j].entry_order_ticket ||
                      out[p].position_id == m_pending_tp[j].entry_order_ticket))
                    {
                     match_cnt = 1;
                     match_p = p;
                     break;
                    }
                 }
              }
            if(match_cnt == 0)
              {
               for(int p = 0; p < np; ++p)
                 {
                  if(tp_matched[p])
                     continue;
                  const ulong cand_k = TSB::PositionKey(out[p]);
                  bool claimed = false;
                  for(int q = 0; q < ArraySize(m_pending_tp); ++q)
                    {
                     if(q != j && m_pending_tp[q].pos_key > 0 && m_pending_tp[q].pos_key == cand_k)
                       { claimed = true; break; }
                    }
                  if(claimed)
                     continue;
                  if(out[p].symbol == m_pending_tp[j].symbol &&
                     out[p].magic == m_pending_tp[j].magic &&
                     out[p].is_long == m_pending_tp[j].pos_is_long)
                    {
                     match_cnt++;
                     match_p = p;
                    }
                 }
              }
            if(match_cnt == 1 && match_p >= 0)
              {
               const ulong resolved_k = TSB::PositionKey(out[match_p]);
               bool already_owned = false;
               for(int q = 0; q < ArraySize(m_pending_tp); ++q)
                 {
                  if(q != j && m_pending_tp[q].pos_key == resolved_k)
                    { already_owned = true; break; }
                 }
               if(!already_owned)
                 {
                  m_pending_tp[j].pos_key = resolved_k;
                  unres_changed = true;
                 }
              }
            else
              {
               const ulong unres_ms = m_inner.GetTickCountMs();
               if(m_pending_tp[j].created_time <= 0 && unres_now > 0)
                 {
                  m_pending_tp[j].created_time = unres_now;
                  unres_changed = true;
                 }
               if(m_pending_tp[j].created_ms == 0 && unres_ms > 0)
                  m_pending_tp[j].created_ms = unres_ms;
               const bool unres_clk_adv = (m_pending_tp[j].created_time > 0 && unres_now > m_pending_tp[j].created_time);
               const bool unres_expired = ((unres_clk_adv && ((long)unres_now - (long)m_pending_tp[j].created_time) >= 120) ||
                                           (!unres_clk_adv && m_pending_tp[j].created_ms > 0 && unres_ms >= m_pending_tp[j].created_ms &&
                                            (unres_ms - m_pending_tp[j].created_ms) >= 120000));
               if(unres_expired)
                 {
                  // V466-14: Fail closed if an owned live position exists on (symbol, magic) when unresolved TP expires.
                  bool has_live_owned = false;
                  for(int p = 0; p < np; ++p)
                    {
                     if(out[p].symbol == m_pending_tp[j].symbol &&
                        (m_pending_tp[j].magic == 0 || out[p].magic == m_pending_tp[j].magic))
                       { has_live_owned = true; break; }
                    }
                  if(has_live_owned)
                    {
                     // V467-02: Halt fail-closed while retaining m_pending_tp[j] so clearing halt preserves TP intent.
                     const bool was_halted = m_reverse_suspect_halt;
                     SetReverseSuspectHalt();
                     if(!was_halted)
                        Kernel_Log("AMP_TP_UNRESOLVED_EXPIRED", StringFormat("sym=%s magic=%llu tp=%.5f halt=1 retained=1",
                                     m_pending_tp[j].symbol, m_pending_tp[j].magic, m_pending_tp[j].tp_price));
                    }
                  else
                    {
                     Kernel_Log("AMP_TP_UNRESOLVED_EXPIRED", StringFormat("sym=%s magic=%llu tp=%.5f halt=0",
                                  m_pending_tp[j].symbol, m_pending_tp[j].magic, m_pending_tp[j].tp_price));
                     const int n_p = ArraySize(m_pending_tp);
                     for(int k = j + 1; k < n_p; ++k)
                        m_pending_tp[k - 1] = m_pending_tp[k];
                     ArrayResize(m_pending_tp, n_p - 1);
                     unres_changed = true;
                    }
                 }
              }
           }
         if(unres_changed)
            SaveTPState();
         for(int j = ArraySize(m_pending_tp) - 1; j >= 0; --j)
           {
            if(m_pending_tp[j].pos_key == 0)
               continue;
            const bool in_sym = (symbol_filter == "" || m_pending_tp[j].symbol == symbol_filter);
            const bool in_mag = (!filter_magic || (magic_base > 0 && TSB::IsOwnedMagic(m_pending_tp[j].magic, magic_base)));
            if(!in_sym || !in_mag)
               continue;
            bool alive = false;
            for(int p = 0; p < np; ++p)
              {
               if(TSB::PositionKey(out[p]) == m_pending_tp[j].pos_key || out[p].ticket == m_pending_tp[j].pos_key)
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
               if(TSB::PositionKey(out[p]) == m_active_tp[j].pos_key || out[p].ticket == m_active_tp[j].pos_key)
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
               if(cur_day <= 0)
                  continue;
               const bool day_rolled = (m_active_tp[j].placed_day > 0 && cur_day > m_active_tp[j].placed_day);
               if(m_active_tp[j].placed_day > 0 && cur_day > 0 && !day_rolled)
                 {
                  // V466-16: If this TP was placed via RR_AcceptedAsync and never observed live in broker_ord,
                  // treat its same-day absence as an async broker rejection and re-arm rather than manual cancellation.
                  if(m_active_tp[j].async_unconfirmed)
                    {
                     // Grace window: allow 3s (or 3 polls on frozen/backward clock) for broker propagation before treating missing async TP as rejected.
                     const datetime now_u = m_inner.GetServerTime();
                     m_active_tp[j].async_grace_ticks++;
                     const bool clk_adv_u = (m_active_tp[j].created_time > 0 && now_u > m_active_tp[j].created_time);
                     if((clk_adv_u && ((long)now_u - (long)m_active_tp[j].created_time) < 3) ||
                        (!clk_adv_u && m_active_tp[j].async_grace_ticks < 3))
                        continue;
                     if(m_active_tp[j].async_rearm_count >= 3)
                       {
                        // V467-03: Halt fail-closed and preserve TP intent in m_pending_tp before clearing active tracking.
                        const ulong  ex_k = m_active_tp[j].pos_key;
                        const string ex_s = m_active_tp[j].symbol;
                        const double ex_t = m_active_tp[j].tp_price;
                        const ulong  ex_m = m_active_tp[j].magic;
                        SetReverseSuspectHalt();
                        Kernel_Log("AMP_TP_ASYNC_REARM_EXHAUSTED", StringFormat("sym=%s key=%llu tp=%.5f halt=1 retained=1",
                                     ex_s, ex_k, ex_t));
                        RecordPendingTP(ex_k, ex_s, ex_t, ex_m, 0, 0, out[open_idx].is_long);
                        ClearActiveTP(ex_k);
                        continue;
                       }
                     const ulong  ak = m_active_tp[j].pos_key;
                     const string as = m_active_tp[j].symbol;
                     const double at = m_active_tp[j].tp_price;
                     const ulong  am = m_active_tp[j].magic;
                     const int    next_rc = m_active_tp[j].async_rearm_count + 1;
                     ClearActiveTP(ak);
                     RecordPendingTP(ak, as, at, am, 0, 0, out[open_idx].is_long);
                     for(int ri = 0; ri < ArraySize(m_pending_tp); ++ri)
                       {
                        if(m_pending_tp[ri].pos_key == ak)
                          { m_pending_tp[ri].async_rearm_count = next_rc; SaveTPState(); break; }
                       }
                     Kernel_Log("AMP_TP_ASYNC_REJECT_REARM", StringFormat("sym=%s key=%llu tp=%.5f attempt=%d", as, ak, at, next_rc));
                     continue;
                    }
                  // Same-day disappearance after confirmed live presence indicates manual cancellation.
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
                  RecordPendingTP(m_active_tp[j].pos_key, m_active_tp[j].symbol, m_active_tp[j].tp_price, m_active_tp[j].magic, 0, 0, out[open_idx].is_long);
                  Kernel_Log("AMP_TP_DAY_EXPIRED_REARM", StringFormat("sym=%s key=%llu tp=%.5f",
                               m_active_tp[j].symbol, m_active_tp[j].pos_key, m_active_tp[j].tp_price));
                 }
              }
           }
        }

      if(!suppress_new_tp_mutations && !m_reverse_suspect_halt && magic_base > 0 && ArraySize(m_pending_tp) > 0)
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
            if(m_pending_tp[pidx].not_before_ts > 0 && now_t > 0 && now_t < m_pending_tp[pidx].not_before_ts)
               continue;
            if(m_pending_tp[pidx].created_time <= 0 && now_t > 0)
               m_pending_tp[pidx].created_time = now_t;
            const bool age_expired = (m_pending_tp[pidx].created_time > 0 && now_t > m_pending_tp[pidx].created_time &&
                                      ((long)now_t - (long)m_pending_tp[pidx].created_time) >= 3600);
            if(m_pending_tp[pidx].failures >= 30 || age_expired)
              {
               // V467-11: Fail closed into halt while retaining pending TP intent for operator recovery.
               const bool was_halted = m_reverse_suspect_halt;
               SetReverseSuspectHalt();
               if(!was_halted)
                  Kernel_Log("AMP_TP_REARM_GAVE_UP", StringFormat("sym=%s key=%llu fails=%d age_exp=%d halt=1 retained=1",
                               out[p].symbol, live_key, m_pending_tp[pidx].failures, (age_expired ? 1 : 0)));
               continue;
              }
            const int  shift_f  = (m_pending_tp[pidx].failures > 5 ? 5 : m_pending_tp[pidx].failures);
            const long backoff_s = (long)MathMin(60.0, (double)(2 << shift_f));
            const bool clock_adv = (m_pending_tp[pidx].last_try_time > 0 && now_t > m_pending_tp[pidx].last_try_time);
            const bool cool_sec = (clock_adv &&
                                   ((long)now_t - (long)m_pending_tp[pidx].last_try_time) < backoff_s);
            const bool cool_ms  = (!clock_adv && m_pending_tp[pidx].last_try_ms > 0 &&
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
            const int carry_async_rc = m_pending_tp[pidx].async_rearm_count;
            const RetInfo pr = PlaceRestingTP(out[p].symbol, live_key, out[p].is_long,
                                              out[p].volume, req_tp, out[p].magic, FP_RETURN, true);
            if(pr.code == RC_OK)
              {
               const int aidx_c = FindActiveTPIndex(live_key);
               if(aidx_c >= 0 && m_active_tp[aidx_c].async_unconfirmed)
                  m_active_tp[aidx_c].async_rearm_count = carry_async_rc;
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
         if(IsAMPTrackedTPOrder(raw[i]))
            continue;
         out[kept++] = raw[i];
        }
      ArrayResize(out, kept);
      return(kept);
     }

   bool IsTrackedTPOrder(const OrderInfo &ord) const
     {
      return(IsAMPTrackedTPOrder(ord));
     }

   ulong ResolveTrackedTPKey(const OrderInfo &ord) const
     {
      return(ResolveTPKeyFromOrder(ord));
     }

   // Read-only loader of persisted A| (order_ticket, pos_key) pairs for disabled-mode orphan sweeps.
   void LoadPersistedTicketsReadOnly(const ulong magic_base, ulong &out_tickets[], ulong &out_keys[],
                                     const string symbol_hint = "", const string instance_id_hint = "") const
     {
      ArrayResize(out_tickets, 0);
      ArrayResize(out_keys, 0);
      if(!StateStore_HasStore() || magic_base == 0)
         return;
      const string eff_sym  = (symbol_hint != "" ? symbol_hint : (m_cfg.symbol != "" ? m_cfg.symbol : "ALL"));
      const string eff_inst = (instance_id_hint != "" ? instance_id_hint : m_cfg.instance_id);
      const string key = ("AMP_TP_" + StateStore_MakeKey(eff_sym, magic_base, Platform_GetAccountIdentity(), eff_inst));
      if(key == "" || !StateStore_Exists(key))
         return;
      string payload = "";
      if(!StateStore_Load(key, payload) || payload == "")
         return;
      string lines[];
      const int nl = StringSplit(payload, '\n', lines);
      string crc_body = "";
      bool has_ver = false, has_crc = false, has_end = false, end_is_last = true;
      uint file_crc = 0;
      ulong tmp_t[];
      ulong tmp_k[];
      for(int i = 0; i < nl; ++i)
        {
         string line = lines[i];
         StringReplace(line, "\r", "");
         if(line == "")
            continue;
         if(has_end)
           {
            end_is_last = false;
            break;
           }
         if(StringFind(line, "CRC=") == 0)
           {
            ulong fc_u = 0;
            if(!TSB::ParseUlong(StringSubstr(line, 4), fc_u))
               return;
            has_crc = true;
            file_crc = (uint)fc_u;
            continue;
           }
         if(line == "END=1")
           {
            has_end = true;
            continue;
           }
         crc_body += line + "\n";
         if(line == "V=1")
           {
            has_ver = true;
            continue;
           }
         string cols[];
         const int nc = StringSplit(line, '|', cols);
         if(nc >= 7 && nc <= 10 && cols[0] == "A")
           {
            ulong pk = 0, ot = 0, mg = 0;
            double tp_px = 0.0;
            const bool sym_ok = (cols[3] != "" && (eff_sym == "ALL" || cols[3] == eff_sym));
            if(sym_ok &&
               TSB::ParseUlong(cols[1], pk) && TSB::ParseUlong(cols[2], ot) && pk > 0 && ot > 0 &&
               TSB::ParseDouble(cols[4], tp_px) && tp_px > 0.0 &&
               TSB::ParseUlong(cols[5], mg) && TSB::IsOwnedMagic(mg, magic_base))
              {
               const int sz = ArraySize(tmp_t);
               ArrayResize(tmp_t, sz + 1);
               ArrayResize(tmp_k, sz + 1);
               tmp_t[sz] = ot;
               tmp_k[sz] = pk;
              }
           }
        }
      if(!has_ver || !has_crc || !has_end || !end_is_last || TSB_FNV1a(crc_body) != file_crc)
         return;
      const int n_out = ArraySize(tmp_t);
      ArrayResize(out_tickets, n_out);
      ArrayResize(out_keys, n_out);
      for(int j = 0; j < n_out; ++j)
        {
         out_tickets[j] = tmp_t[j];
         out_keys[j]    = tmp_k[j];
        }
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

inline void AMP_Unbind(const ulong magic_base = 0, const bool cancel_resting_tps = false, const bool only_orphans = false)
  {
   if(g_platform_adapter == GetPointer(g_amp_adapter))
     {
      if(cancel_resting_tps)
         g_amp_adapter.CancelAllOwnedRestingTPs(magic_base, only_orphans);
      Platform_SetAdapter(g_amp_adapter.Inner());
      g_amp_adapter.ClearInner();
     }
  }

static bool     g_amp_disabled_sweep_pending  = false;
static ulong    g_amp_disabled_sweep_magic    = 0;
static string   g_amp_disabled_sweep_sym      = "";
static string   g_amp_disabled_sweep_inst     = "";
static datetime        g_amp_disabled_sweep_last_try  = 0;
static ulong           g_amp_disabled_sweep_last_ms   = 0;
static bool            g_amp_disabled_reverse_suspect = false;
static AMPReverseWatch g_amp_disabled_reverse_watch[];

inline void AMP_AddDisabledReverseWatch(const string sym, const ulong magic,
                                        const bool parent_is_long, const ulong ord_ticket)
  {
   const int wn = ArraySize(g_amp_disabled_reverse_watch);
   for(int i = 0; i < wn; ++i)
     {
      if(g_amp_disabled_reverse_watch[i].order_ticket == ord_ticket &&
         g_amp_disabled_reverse_watch[i].symbol == sym)
         return;
     }
   if(wn >= 16)
      return;
   ArrayResize(g_amp_disabled_reverse_watch, wn + 1);
   g_amp_disabled_reverse_watch[wn].Reset();
   g_amp_disabled_reverse_watch[wn].symbol         = sym;
   g_amp_disabled_reverse_watch[wn].magic          = magic;
   g_amp_disabled_reverse_watch[wn].parent_is_long = parent_is_long;
   g_amp_disabled_reverse_watch[wn].order_ticket   = ord_ticket;
   const datetime now_t = Platform_GetServerTime();
   g_amp_disabled_reverse_watch[wn].expires_at     = (now_t > 0 ? (datetime)(now_t + 15) : 0);
  }

inline void AMP_PollDisabledReverseWatch()
  {
   if(ArraySize(g_amp_disabled_reverse_watch) <= 0 || !Platform_HasAdapter())
      return;
   PositionInfo w_out[];
   int w_np = 0;
   if(!Platform_GetOpenPositionsChecked("", 0, false, w_out, w_np))
      return;
   const datetime now_w = Platform_GetServerTime();
   for(int wi = ArraySize(g_amp_disabled_reverse_watch) - 1; wi >= 0; --wi)
     {
      bool detected = false;
      for(int p = 0; p < w_np; ++p)
        {
         if(w_out[p].symbol == g_amp_disabled_reverse_watch[wi].symbol &&
            w_out[p].is_long != g_amp_disabled_reverse_watch[wi].parent_is_long &&
            (g_amp_disabled_reverse_watch[wi].magic == 0 || w_out[p].magic == g_amp_disabled_reverse_watch[wi].magic))
           {
            detected = true;
            g_amp_disabled_reverse_suspect = true;
            g_amp_adapter.TriggerReverseSuspectHalt();
            Kernel_Log("AMP_TP_DISABLED_LATE_REVERSE_SUSPECT", StringFormat("sym=%s ord=%llu rev_ticket=%llu halt=1",
                         g_amp_disabled_reverse_watch[wi].symbol, g_amp_disabled_reverse_watch[wi].order_ticket, w_out[p].ticket));
            break;
           }
        }
      g_amp_disabled_reverse_watch[wi].ticks_seen++;
      if(g_amp_disabled_reverse_watch[wi].expires_at == 0 && now_w > 0)
         g_amp_disabled_reverse_watch[wi].expires_at = (datetime)(now_w + 15);
      const bool expired_w = ((g_amp_disabled_reverse_watch[wi].expires_at > 0 && now_w > 0 && now_w >= g_amp_disabled_reverse_watch[wi].expires_at) ||
                              g_amp_disabled_reverse_watch[wi].ticks_seen >= 30);
      if(detected || expired_w)
        {
         const int wn = ArraySize(g_amp_disabled_reverse_watch);
         for(int k = wi + 1; k < wn; ++k)
            g_amp_disabled_reverse_watch[k - 1] = g_amp_disabled_reverse_watch[k];
         ArrayResize(g_amp_disabled_reverse_watch, wn - 1);
        }
     }
  }

inline bool AMP_ConsumeDisabledReverseSuspect()
  {
   const bool v = g_amp_disabled_reverse_suspect;
   g_amp_disabled_reverse_suspect = false;
   return(v || g_amp_adapter.ConsumeLateDisabledReverseSuspect());
  }

inline void AMP_PersistDisabledReverseHalt(const ulong magic_base,
                                           const string symbol_hint = "",
                                           const string instance_id_hint = "")
  {
   if(!StateStore_HasStore() || magic_base == 0)
      return;
   const string eff_sym = (symbol_hint != "" ? symbol_hint : "ALL");
   const string key = ("AMP_TP_" + StateStore_MakeKey(eff_sym, magic_base, Platform_GetAccountIdentity(), instance_id_hint));
   if(key == "")
      return;
   string body = "V=1\nHALT=1\n";
   if(StateStore_Exists(key))
     {
      string existing = "";
      if(StateStore_Load(key, existing) && existing != "")
        {
         string lines[];
         const int nl = StringSplit(existing, '\n', lines);
         string crc_body = "";
         string kept_records = "";
         bool has_ver = false, has_crc = false, has_end = false, end_is_last = true;
         uint file_crc = 0;
         for(int i = 0; i < nl; ++i)
           {
            string ln = lines[i];
            StringReplace(ln, "\r", "");
            if(ln == "")
               continue;
            if(has_end)
              {
               end_is_last = false;
               break;
              }
            if(ln == "END=1")
              {
               has_end = true;
               continue;
              }
            if(StringSubstr(ln, 0, 4) == "CRC=")
              {
               ulong fc_u = 0;
               if(!TSB::ParseUlong(StringSubstr(ln, 4), fc_u))
                 {
                  has_crc = false;
                  break;
                 }
               file_crc = (uint)fc_u;
               has_crc = true;
               continue;
              }
            crc_body += (ln + "\n");
            if(ln == "V=1")
              {
               has_ver = true;
               continue;
              }
            if(StringSubstr(ln, 0, 2) == "A|" || StringSubstr(ln, 0, 2) == "P|")
               kept_records += (ln + "\n");
           }
         if(has_ver && has_crc && has_end && end_is_last && TSB_FNV1a(crc_body) == file_crc)
            body += kept_records;
         else
           {
            if(!StateStore_Save(key + "_quarantine", existing))
               Kernel_Log("AMP_TP_QUARANTINE_SAVE_FAIL", StringFormat("key=%s op=DISABLED_HALT", key));
            Kernel_Log("AMP_TP_STATE_CORRUPT", StringFormat("key=%s op=DISABLED_HALT ver=%d crc=%d end=%d",
                       key, (has_ver ? 1 : 0), (has_crc ? 1 : 0), (end_is_last ? 1 : 0)));
           }
        }
      else
        {
         Kernel_Log("AMP_TP_STATE_CORRUPT", StringFormat("key=%s op=DISABLED_HALT io_fail=1", key));
        }
     }
   const uint crc = TSB_FNV1a(body);
   const string payload = body + StringFormat("CRC=%u\nEND=1\n", crc);
   if(!StateStore_Save(key, payload))
      Kernel_Log("AMP_TP_STATE_SAVE_FAIL", StringFormat("key=%s op=DISABLED_HALT", key));
   else
      Kernel_Log("AMP_TP_DISABLED_HALT_PERSISTED", StringFormat("key=%s", key));
  }

inline void AMP_ResetDisabledSweepState()
  {
   g_amp_disabled_sweep_pending   = false;
   g_amp_disabled_sweep_magic     = 0;
   g_amp_disabled_sweep_sym       = "";
   g_amp_disabled_sweep_inst      = "";
   g_amp_disabled_sweep_last_try  = 0;
   g_amp_disabled_sweep_last_ms   = 0;
   g_amp_disabled_reverse_suspect = false;
   ArrayResize(g_amp_disabled_reverse_watch, 0);
  }

inline void AMP_SweepOrphanRestingTPsIfDisabled(const ulong magic_base,
                                                const string symbol_hint = "",
                                                const string instance_id_hint = "")
  {
   if(!Platform_HasAdapter() || magic_base == 0)
      return;
   if(!Platform_IsConnected() || !Platform_IsTradeAllowed())
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      g_amp_disabled_sweep_sym     = symbol_hint;
      g_amp_disabled_sweep_inst    = instance_id_hint;
      return;
     }
   OrderInfo orders[];
   int no = 0;
   if(!Platform_GetOpenOrdersChecked("", magic_base, true, orders, no))
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      g_amp_disabled_sweep_sym     = symbol_hint;
      g_amp_disabled_sweep_inst    = instance_id_hint;
      return;
     }
   if(no <= 0)
     {
      g_amp_disabled_sweep_pending = false;
      g_amp_disabled_sweep_magic   = 0;
      g_amp_disabled_sweep_sym     = "";
      g_amp_disabled_sweep_inst    = "";
      return;
     }
   PositionInfo positions[];
   int np = 0;
   if(!Platform_GetOpenPositionsChecked("", magic_base, true, positions, np))
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      g_amp_disabled_sweep_sym     = symbol_hint;
      g_amp_disabled_sweep_inst    = instance_id_hint;
      return;
     }
   ulong persisted_tickets[];
   ulong persisted_keys[];
   g_amp_adapter.LoadPersistedTicketsReadOnly(magic_base, persisted_tickets, persisted_keys, symbol_hint, instance_id_hint);
   const int n_pers = ArraySize(persisted_tickets);
   bool all_ok = true;
   int  live_parent_tp_count = 0;
   for(int i = 0; i < no; ++i)
     {
      ulong pers_key = 0;
      for(int k = 0; k < n_pers; ++k)
        {
         if(persisted_tickets[k] == orders[i].ticket)
           {
            pers_key = persisted_keys[k];
            break;
           }
        }
      if(!g_amp_adapter.IsTrackedTPOrder(orders[i]) && pers_key == 0)
         continue;
      if(!TSB::IsOwnedMagic(orders[i].magic, magic_base))
         continue;
      // V463-05: Preserve live resting TPs protecting an open parent position; cancel orphans only.
      ulong tp_key = g_amp_adapter.ResolveTrackedTPKey(orders[i]);
      if(tp_key == 0)
         tp_key = pers_key;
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
        {
         live_parent_tp_count++;
         continue;
        }
      const RetInfo cr = Platform_CancelOrder(orders[i].ticket);
      if(!AMP_IsCancelConfirmed(cr))
         all_ok = false;
      else if(cr.code == RC_SKIPPED)
        {
         // V466-17: Unified immediate reverse check + 15s reverse watch on disabled-mode skipped cancel.
         const bool parent_is_long = (orders[i].side == ES_Short);
         if(g_platform_adapter == GetPointer(g_amp_adapter) && g_amp_adapter.IsInnerBound())
           {
            if(g_amp_adapter.HandleSkippedCancel(orders[i].symbol, tp_key, parent_is_long, orders[i].magic, orders[i].ticket, "DISABLED_SWEEP"))
               g_amp_disabled_reverse_suspect = true;
           }
         else
           {
            PositionInfo rev_chk[];
            int n_rev = 0;
            bool rev_ok = Platform_GetOpenPositionsChecked(orders[i].symbol, 0, false, rev_chk, n_rev);
            if(!rev_ok)
               rev_ok = Platform_GetOpenPositionsChecked(orders[i].symbol, 0, false, rev_chk, n_rev);
            bool suspect_rev = !rev_ok;
            for(int ri = 0; !suspect_rev && ri < n_rev; ++ri)
              {
               if(rev_chk[ri].is_long != parent_is_long &&
                  (orders[i].magic == 0 || rev_chk[ri].magic == orders[i].magic))
                  suspect_rev = true;
              }
            if(suspect_rev)
              {
               g_amp_disabled_reverse_suspect = true;
               g_amp_adapter.TriggerReverseSuspectHalt();
               Kernel_Log("AMP_TP_DISABLED_SWEEP_REVERSE_SUSPECT", StringFormat("sym=%s ord=%llu halt=1",
                            orders[i].symbol, orders[i].ticket));
              }
            else
              {
               AMP_AddDisabledReverseWatch(orders[i].symbol, orders[i].magic, parent_is_long, orders[i].ticket);
              }
           }
        }
      Kernel_Log("AMP_TP_DISABLED_SWEEP", StringFormat("sym=%s ord=%llu rc=%s",
                   orders[i].symbol, orders[i].ticket, TSB::RCToString(cr.code)));
     }
   // V466-02: Keep pending=true while any owned resting TP still has a live parent so it is swept once parent closes.
   if(all_ok && live_parent_tp_count == 0)
     {
      g_amp_disabled_sweep_pending = false;
      g_amp_disabled_sweep_magic   = 0;
      g_amp_disabled_sweep_sym     = "";
      g_amp_disabled_sweep_inst    = "";
     }
   else
     {
      g_amp_disabled_sweep_pending = true;
      g_amp_disabled_sweep_magic   = magic_base;
      g_amp_disabled_sweep_sym     = symbol_hint;
      g_amp_disabled_sweep_inst    = instance_id_hint;
     }
  }

inline void AMP_RetryDisabledOrphanSweepIfPending()
  {
   AMP_PollDisabledReverseWatch();
   if(!g_amp_disabled_sweep_pending || g_amp_disabled_sweep_magic == 0)
      return;
   const datetime now_t  = Platform_GetServerTime();
   const ulong    now_ms = Platform_GetTickCountMs();
   const bool     t_adv  = (now_t > 0 && g_amp_disabled_sweep_last_try > 0 && now_t > g_amp_disabled_sweep_last_try);
   if(t_adv)
     {
      if((now_t - g_amp_disabled_sweep_last_try) < 5)
         return;
     }
   else if(g_amp_disabled_sweep_last_ms > 0 && now_ms >= g_amp_disabled_sweep_last_ms &&
           (now_ms - g_amp_disabled_sweep_last_ms) < 5000)
     {
      return;
     }
   if(now_t > 0)
      g_amp_disabled_sweep_last_try = now_t;
   if(now_ms > 0)
      g_amp_disabled_sweep_last_ms = now_ms;
   AMP_SweepOrphanRestingTPsIfDisabled(g_amp_disabled_sweep_magic, g_amp_disabled_sweep_sym, g_amp_disabled_sweep_inst);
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
