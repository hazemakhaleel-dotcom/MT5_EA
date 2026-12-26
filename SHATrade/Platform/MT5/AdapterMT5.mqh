//+------------------------------------------------------------------+
//| AdapterMT5.mqh                                                   |
//| Bucket 2: sole MT5 / <Trade/Trade.mqh> / File IO implementation  |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_ADAPTER_MQH
#define PLATFORM_MT5_ADAPTER_MQH

#include <Trade/Trade.mqh>
#include "../../Core/Platform/PlatformContract.mqh"
#include "../../Core/Shared/TSB.util.mqh"
#include "../../Core/Shared/TSB.math.mqh"
#include "../../Core/Shared/TSB.logger.mqh"
#include "../../Core/Shared/TSB.persistence.mqh"

inline RC MT5_ClassifyRetcode(const uint retcode)
  {
   switch(retcode)
     {
      case TRADE_RETCODE_DONE:
      case TRADE_RETCODE_DONE_PARTIAL:
      case TRADE_RETCODE_PLACED:
         return(RC_OK);

      case TRADE_RETCODE_NO_CHANGES:
      case TRADE_RETCODE_POSITION_CLOSED:
      case TRADE_RETCODE_MARKET_CLOSED:
         return(RC_SKIPPED);

      case TRADE_RETCODE_REQUOTE:
      case TRADE_RETCODE_PRICE_CHANGED:
      case TRADE_RETCODE_PRICE_OFF:
      case TRADE_RETCODE_TIMEOUT:
      case TRADE_RETCODE_CONNECTION:
      case TRADE_RETCODE_TOO_MANY_REQUESTS:
      case TRADE_RETCODE_ORDER_CHANGED:
      case TRADE_RETCODE_LOCKED:
      case TRADE_RETCODE_FROZEN:
         return(RC_RETRYABLE);

      default:
         return(RC_FATAL);
     }
  }

inline RetReason MT5_ClassifyReason(const uint retcode)
  {
   switch(retcode)
     {
      case TRADE_RETCODE_PLACED:
      case TRADE_RETCODE_DONE_PARTIAL:
         return(RR_AcceptedAsync);
      case 0:
      case TRADE_RETCODE_TIMEOUT:
      case TRADE_RETCODE_CONNECTION:
         return(RR_AmbiguousSend);
      case TRADE_RETCODE_REQUOTE:
      case TRADE_RETCODE_PRICE_CHANGED:
         // TRADE_RETCODE_PRICE_OFF intentionally maps to RR_None so non-blocking mode yields after 1 send instead of same-tick requote retry.
         return(RR_RequoteOrPrice);
      case TRADE_RETCODE_NO_CHANGES:
         return(RR_NoChanges);
      case TRADE_RETCODE_POSITION_CLOSED:
         return(RR_PositionClosed);
      case TRADE_RETCODE_INVALID_STOPS:
      case TRADE_RETCODE_INVALID_PRICE:
      case TRADE_RETCODE_FROZEN:
         return(RR_InvalidStopsOrPrice);
      case TRADE_RETCODE_MARKET_CLOSED:
         return(RR_MarketClosed);
      default:
         return(RR_None);
     }
  }

inline Timeframe MT5_ToTimeframe(const ENUM_TIMEFRAMES tf)
  {
   switch(tf)
     {
      case PERIOD_CURRENT: return(TF_CURRENT);
      case PERIOD_M1:      return(TF_M1);
      case PERIOD_M2:      return(TF_M2);
      case PERIOD_M3:      return(TF_M3);
      case PERIOD_M4:      return(TF_M4);
      case PERIOD_M5:      return(TF_M5);
      case PERIOD_M6:      return(TF_M6);
      case PERIOD_M10:     return(TF_M10);
      case PERIOD_M12:     return(TF_M12);
      case PERIOD_M15:     return(TF_M15);
      case PERIOD_M20:     return(TF_M20);
      case PERIOD_M30:     return(TF_M30);
      case PERIOD_H1:      return(TF_H1);
      case PERIOD_H2:      return(TF_H2);
      case PERIOD_H3:      return(TF_H3);
      case PERIOD_H4:      return(TF_H4);
      case PERIOD_H6:      return(TF_H6);
      case PERIOD_H8:      return(TF_H8);
      case PERIOD_H12:     return(TF_H12);
      case PERIOD_D1:      return(TF_D1);
      case PERIOD_W1:      return(TF_W1);
      case PERIOD_MN1:     return(TF_MN1);
      default:             return(TF_INVALID);
     }
  }

inline ENUM_TIMEFRAMES MT5_FromTimeframe(const Timeframe tf)
  {
   switch(tf)
     {
      case TF_M1:  return(PERIOD_M1);
      case TF_M2:  return(PERIOD_M2);
      case TF_M3:  return(PERIOD_M3);
      case TF_M4:  return(PERIOD_M4);
      case TF_M5:  return(PERIOD_M5);
      case TF_M6:  return(PERIOD_M6);
      case TF_M10: return(PERIOD_M10);
      case TF_M12: return(PERIOD_M12);
      case TF_M15: return(PERIOD_M15);
      case TF_M20: return(PERIOD_M20);
      case TF_M30: return(PERIOD_M30);
      case TF_H1:  return(PERIOD_H1);
      case TF_H2:  return(PERIOD_H2);
      case TF_H3:  return(PERIOD_H3);
      case TF_H4:  return(PERIOD_H4);
      case TF_H6:  return(PERIOD_H6);
      case TF_H8:  return(PERIOD_H8);
      case TF_H12: return(PERIOD_H12);
      case TF_D1:  return(PERIOD_D1);
      case TF_W1:  return(PERIOD_W1);
      case TF_MN1: return(PERIOD_MN1);
      default:     return(PERIOD_CURRENT);
     }
  }

inline FillPolicy MT5_ToFillPolicy(const ENUM_ORDER_TYPE_FILLING filling)
  {
   switch(filling)
     {
      case ORDER_FILLING_IOC:    return(FP_IOC);
      case ORDER_FILLING_RETURN: return(FP_RETURN);
      default:                   return(FP_FOK);
     }
  }

inline ENUM_ORDER_TYPE_FILLING MT5_FromFillPolicy(const FillPolicy policy)
  {
   switch(policy)
     {
      case FP_IOC:    return(ORDER_FILLING_IOC);
      case FP_RETURN: return(ORDER_FILLING_RETURN);
      default:        return(ORDER_FILLING_FOK);
     }
  }

inline ENUM_ORDER_TYPE MT5_ToOrderType(const EntrySide side, const OrderKind kind)
  {
   if(side == ES_Long)
     {
      if(kind == OK_Limit)     return(ORDER_TYPE_BUY_LIMIT);
      if(kind == OK_Stop)      return(ORDER_TYPE_BUY_STOP);
      if(kind == OK_StopLimit) return(ORDER_TYPE_BUY_STOP_LIMIT);
      return(ORDER_TYPE_BUY);
     }
   if(kind == OK_Limit)     return(ORDER_TYPE_SELL_LIMIT);
   if(kind == OK_Stop)      return(ORDER_TYPE_SELL_STOP);
   if(kind == OK_StopLimit) return(ORDER_TYPE_SELL_STOP_LIMIT);
   return(ORDER_TYPE_SELL);
  }

inline void MT5_FromOrderType(const ENUM_ORDER_TYPE type, EntrySide &side, OrderKind &kind)
  {
   switch(type)
     {
      case ORDER_TYPE_BUY:             side = ES_Long;  kind = OK_Market;    break;
      case ORDER_TYPE_BUY_LIMIT:       side = ES_Long;  kind = OK_Limit;     break;
      case ORDER_TYPE_BUY_STOP:        side = ES_Long;  kind = OK_Stop;      break;
      case ORDER_TYPE_BUY_STOP_LIMIT:  side = ES_Long;  kind = OK_StopLimit; break;
      case ORDER_TYPE_SELL:            side = ES_Short; kind = OK_Market;    break;
      case ORDER_TYPE_SELL_LIMIT:      side = ES_Short; kind = OK_Limit;     break;
      case ORDER_TYPE_SELL_STOP:       side = ES_Short; kind = OK_Stop;      break;
      case ORDER_TYPE_SELL_STOP_LIMIT: side = ES_Short; kind = OK_StopLimit; break;
      default:                         side = ES_None;  kind = OK_Market;    break;
     }
  }

inline DealDirection MT5_ToDealDirection(const ENUM_DEAL_ENTRY entry)
  {
   switch(entry)
     {
      case DEAL_ENTRY_OUT:    return(DEAL_DIR_OUT);
      case DEAL_ENTRY_INOUT:  return(DEAL_DIR_INOUT);
      case DEAL_ENTRY_OUT_BY: return(DEAL_DIR_OUT_BY);
      default:                return(DEAL_DIR_IN);
     }
  }

inline bool MT5_TranslateTradeEvent(const MqlTradeTransaction &trans, TradeEvent &out)
  {
   out.Reset();
   if(trans.type == TRADE_TRANSACTION_DEAL_ADD)
     {
      out.type         = TE_DealAdded;
      out.deal_ticket  = trans.deal;
      out.order_ticket = trans.order;
      out.position_id  = trans.position;
      out.symbol       = trans.symbol;
      return(true);
     }
   if(trans.type == TRADE_TRANSACTION_ORDER_ADD ||
      trans.type == TRADE_TRANSACTION_ORDER_UPDATE ||
      trans.type == TRADE_TRANSACTION_ORDER_DELETE)
     {
      out.type         = TE_OrderChanged;
      out.order_ticket = trans.order;
      out.symbol       = trans.symbol;
      return(true);
     }
   if(trans.type == TRADE_TRANSACTION_POSITION)
     {
      out.type        = TE_PositionChanged;
      out.position_id = trans.position;
      out.symbol      = trans.symbol;
      return(true);
     }
   return(false);
  }

inline ENUM_ORDER_TYPE_FILLING MT5_ResolveFillingWithMode(const string symbol,
                                                           const ENUM_ORDER_TYPE_FILLING preferred,
                                                           const bool auto_fallback,
                                                           const ENUM_SYMBOL_TRADE_EXECUTION exec_mode)
  {
   if(!auto_fallback)
      return(preferred);

   const long modes = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);

   if(preferred == ORDER_FILLING_FOK && (modes & SYMBOL_FILLING_FOK) != 0)
      return(ORDER_FILLING_FOK);
   if(preferred == ORDER_FILLING_IOC && (modes & SYMBOL_FILLING_IOC) != 0)
      return(ORDER_FILLING_IOC);
   if(preferred == ORDER_FILLING_RETURN && exec_mode == SYMBOL_TRADE_EXECUTION_EXCHANGE)
      return(ORDER_FILLING_RETURN);

   if((modes & SYMBOL_FILLING_FOK) != 0)
      return(ORDER_FILLING_FOK);
   if((modes & SYMBOL_FILLING_IOC) != 0)
      return(ORDER_FILLING_IOC);
   if(exec_mode == SYMBOL_TRADE_EXECUTION_EXCHANGE)
      return(ORDER_FILLING_RETURN);

   return(preferred == ORDER_FILLING_RETURN ? ORDER_FILLING_FOK : preferred);
  }

inline ENUM_ORDER_TYPE_FILLING MT5_ResolveFilling(const string symbol,
                                                  const ENUM_ORDER_TYPE_FILLING preferred,
                                                  const bool auto_fallback)
  {
   const ENUM_SYMBOL_TRADE_EXECUTION exec_mode =
      (ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(symbol, SYMBOL_TRADE_EXEMODE);
   return(MT5_ResolveFillingWithMode(symbol, preferred, auto_fallback, exec_mode));
  }

inline int MT5_BuildFillCandidates(const string symbol,
                                   const ENUM_ORDER_TYPE_FILLING preferred,
                                   const bool auto_fallback,
                                   const bool is_pending,
                                   const ENUM_SYMBOL_TRADE_EXECUTION exec_mode,
                                   ENUM_ORDER_TYPE_FILLING &cands[])
  {
   ArrayResize(cands, 3);
   int count = 0;
   if(!auto_fallback)
     {
      cands[count++] = preferred;
      return(count);
     }

   const ENUM_ORDER_TYPE_FILLING primary = is_pending
      ? ORDER_FILLING_RETURN
      : MT5_ResolveFillingWithMode(symbol, preferred, true, exec_mode);
   cands[count++] = primary;

   if(is_pending)
     {
      const ENUM_ORDER_TYPE_FILLING alt = MT5_ResolveFillingWithMode(symbol, preferred, true, exec_mode);
      if(alt != primary)
         cands[count++] = alt;
     }

   const long modes = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
   const bool allow_return = (is_pending || exec_mode == SYMBOL_TRADE_EXECUTION_EXCHANGE);
   const ENUM_ORDER_TYPE_FILLING fallbacks[3] = { ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN };
   for(int fi = 0; fi < 3 && count < 3; ++fi)
     {
      if(fallbacks[fi] == ORDER_FILLING_RETURN && !allow_return)
         continue;
      if(modes > 0)
        {
         if(fallbacks[fi] == ORDER_FILLING_FOK && (modes & SYMBOL_FILLING_FOK) == 0)
            continue;
         if(fallbacks[fi] == ORDER_FILLING_IOC && (modes & SYMBOL_FILLING_IOC) == 0)
            continue;
        }
      bool exists = false;
      for(int fj = 0; fj < count; ++fj)
        {
         if(cands[fj] == fallbacks[fi])
           {
            exists = true;
            break;
           }
        }
      if(!exists)
         cands[count++] = fallbacks[fi];
     }
   return(count);
  }

inline int MT5_BuildFillCandidates(const string symbol,
                                   const ENUM_ORDER_TYPE_FILLING preferred,
                                   const bool auto_fallback,
                                   const bool is_pending,
                                   ENUM_ORDER_TYPE_FILLING &cands[])
  {
   const ENUM_SYMBOL_TRADE_EXECUTION exec_mode =
      (ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(symbol, SYMBOL_TRADE_EXEMODE);
   return(MT5_BuildFillCandidates(symbol, preferred, auto_fallback, is_pending, exec_mode, cands));
  }

inline ulong MT5_PingMs()
  {
   const long ping_us = TerminalInfoInteger(TERMINAL_PING_LAST);
   if(ping_us <= 0)
      return(0);
   return((ulong)(ping_us / 1000));
  }

// MT5 terminal + optional MQL5/Files/logs CSV sink.
class CLogSinkMT5 : public ILogSink
  {
private:
   int  m_handle;
   bool m_to_file;

public:
   CLogSinkMT5()
     {
      m_handle  = INVALID_HANDLE;
      m_to_file = false;
     }

   bool Open(const string run_id, const bool to_file)
     {
      Close();
      m_to_file = to_file;
      if(to_file)
        {
         FolderCreate("logs");
         string fname = "logs/SHATrade_" + run_id + ".csv";
         for(int seq = 1; seq <= 99 && FileIsExist(fname); ++seq)
            fname = StringFormat("logs/SHATrade_%s_%d.csv", run_id, seq);
         if(FileIsExist(fname))
            fname = StringFormat("logs/SHATrade_%s_%I64u.csv", run_id, (ulong)GetTickCount64());
         m_handle = FileOpen(fname, FILE_WRITE | FILE_CSV | FILE_ANSI | FILE_SHARE_READ, ',');
         if(m_handle != INVALID_HANDLE)
            FileWrite(m_handle, "timestamp", "run_id", "event", "details");
         else
            PrintFormat("[SHATrade] LOGGER_FILE_FAIL file=%s err=%d", fname, GetLastError());
         return(m_handle != INVALID_HANDLE);
        }
      return(true);
     }

   void Close()
     {
      if(m_handle != INVALID_HANDLE)
        {
         FileClose(m_handle);
         m_handle = INVALID_HANDLE;
        }
      m_to_file = false;
     }

   void Write(const string ts, const string run_id, const string event, const string details)
     {
      PrintFormat("[SHATrade] ts=%s run=%s ev=%s %s", ts, run_id, event, details);
      if(m_to_file && m_handle != INVALID_HANDLE)
        {
         string safe_details = details;
         StringReplace(safe_details, ",", ";");
         FileWrite(m_handle, ts, run_id, event, safe_details);
         FileFlush(m_handle);
        }
     }
  };

// MT5 implementation of Bucket 1's IPlatformAdapter contract.
class CPlatformAdapterMT5 : public IPlatformAdapter
  {
private:
   CTrade m_trade;
   string m_sess_sym;
   long   m_sess_min_key;
   bool   m_sess_open;
   bool   m_allow_24h_undefined_session;
   bool   m_last_read_ok;

   void ConvertRatesToBars(const MqlRates &raw[], const int count, Bar &bars[])
     {
      ArrayResize(bars, count);
      for(int i = 0; i < count; ++i)
        {
         bars[i].time   = raw[i].time;
         bars[i].open   = raw[i].open;
         bars[i].high   = raw[i].high;
         bars[i].low    = raw[i].low;
         bars[i].close  = raw[i].close;
         bars[i].volume = (raw[i].real_volume > 0 ? (long)raw[i].real_volume : (long)raw[i].tick_volume);
         bars[i].spread = raw[i].spread;
        }
     }

public:
   CPlatformAdapterMT5()
     {
      m_trade.SetAsyncMode(false);
      ResetCaches();
     }

   void SetAllow24hUndefinedSession(const bool allow)
     {
      m_allow_24h_undefined_session = allow;
      m_sess_sym = "";
      m_sess_min_key = -1;
     }

   void ResetCaches()
     {
      m_sess_sym     = "";
      m_sess_min_key = -1;
      m_sess_open    = false;
      m_allow_24h_undefined_session = false;
      m_last_read_ok = true;
     }

   bool GetSymbolMeta(const string symbol, SymbolMeta &out)
     {
      out.Reset();
      if(symbol == "")
         return(false);

      ResetLastError();
      if(!SymbolSelect(symbol, true))
         return(false);

      double point = 0.0;
      if(!SymbolInfoDouble(symbol, SYMBOL_POINT, point) || !TSB::IsFinite(point) || point <= 0.0)
         return(false);

      const ENUM_SYMBOL_TRADE_MODE trade_mode =
         (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(symbol, SYMBOL_TRADE_MODE);

      out.symbol           = symbol;
      out.digits           = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
      out.point            = point;
      out.tick_size        = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
      if(!TSB::IsFinite(out.tick_size) || out.tick_size <= 0.0)
         out.tick_size = point;
      out.tick_value       = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE);
      out.tick_value_loss  = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
      if(!TSB::IsFinite(out.tick_value_loss) || out.tick_value_loss <= 0.0)
         out.tick_value_loss = out.tick_value;
      out.contract_size    = SymbolInfoDouble(symbol, SYMBOL_TRADE_CONTRACT_SIZE);
      out.lot_step         = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
      out.min_lot          = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
      out.max_lot          = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX);
      out.stop_level_pts   = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
      out.freeze_level_pts = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_FREEZE_LEVEL);
      out.trading_allowed  = (trade_mode == SYMBOL_TRADE_MODE_FULL);
      out.expiration_time  = (datetime)SymbolInfoInteger(symbol, SYMBOL_EXPIRATION_TIME);
      if(!TSB::IsFinite(out.lot_step) || out.lot_step <= 0.0 ||
         !TSB::IsFinite(out.min_lot) || out.min_lot <= 0.0 ||
         !TSB::IsFinite(out.max_lot) || out.max_lot <= 0.0 ||
         out.max_lot < out.min_lot ||
         !TSB::IsFinite(out.tick_value) || out.tick_value <= 0.0 ||
         !TSB::IsFinite(out.tick_value_loss) || out.tick_value_loss <= 0.0 ||
         !TSB::IsFinite(out.contract_size) || out.contract_size < 0.0)
         return(false);
      return(true);
     }

   void RefreshDynamicLevels(const string symbol, SymbolMeta &meta)
     {
      if(symbol == "")
         return;
      meta.stop_level_pts   = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
      meta.freeze_level_pts = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_FREEZE_LEVEL);
     }

   bool GetTick(const string symbol, TickInfo &out)
     {
      out.Reset();
      if(symbol == "")
         return(false);

      MqlTick tick;
      const ulong t0      = GetTickCount64();
      const bool ok       = SymbolInfoTick(symbol, tick);
      const ulong t1      = GetTickCount64();
      const ulong call_ms = (t1 >= t0 ? (t1 - t0) : 0);
      const ulong ping_ms = MT5_PingMs();
      out.latency_ms      = (ping_ms > call_ms ? ping_ms : call_ms);

      if(!ok || !TSB::IsFinite(tick.bid) || !TSB::IsFinite(tick.ask) ||
         tick.bid <= 0.0 || tick.ask <= 0.0 || tick.ask < tick.bid)
         return(false);

      out.time  = tick.time;
      out.bid   = tick.bid;
      out.ask   = tick.ask;
      out.last  = (TSB::IsFinite(tick.last) && tick.last > 0.0 ? tick.last : 0.0);
      out.valid = true;
      return(true);
     }

   int CopyBars(const string symbol, const Timeframe tf, const int count, Bar &bars[])
     {
      ArrayResize(bars, 0);
      if(symbol == "" || tf == TF_INVALID || count <= 0)
         return(-1);

      MqlRates raw[];
      ResetLastError();
      const int copied = CopyRates(symbol, MT5_FromTimeframe(tf), 0, count, raw);
      if(copied < 0)
         return(-1);
      if(copied == 0)
         return(0);
      ArraySetAsSeries(raw, true);
      ConvertRatesToBars(raw, copied, bars);
      return(copied);
     }

   datetime GetBarTime(const string symbol, const Timeframe tf, const int shift)
     {
      if(symbol == "" || tf == TF_INVALID || shift < 0)
         return(0);
      return(iTime(symbol, MT5_FromTimeframe(tf), shift));
     }

   int GetBarsSince(const string symbol, const Timeframe tf, const datetime from_time, const datetime to_time)
     {
      if(symbol == "" || tf == TF_INVALID || from_time <= 0 || to_time < from_time)
         return(-1);
      const ENUM_TIMEFRAMES mt5_tf = MT5_FromTimeframe(tf);
      const int from_shift = iBarShift(symbol, mt5_tf, from_time, false);
      const int to_shift   = iBarShift(symbol, mt5_tf, to_time, false);
      if(from_shift >= 0 && to_shift >= 0 && from_shift >= to_shift)
         return(from_shift - to_shift);
      const int bars = Bars(symbol, mt5_tf, from_time, to_time);
      if(bars <= 0)
         return(-1);
      return(bars - 1);
     }

   bool IsSessionOpen(const string symbol, bool &out_open)
     {
      out_open = false;
      if(symbol == "")
         return(false);

      const ENUM_SYMBOL_TRADE_MODE mode =
         (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(symbol, SYMBOL_TRADE_MODE);
      if(mode == SYMBOL_TRADE_MODE_DISABLED)
         return(true);

      datetime now = TimeTradeServer();
      if(now <= 0)
         now = TimeCurrent();
      if(now <= 0)
        {
         out_open = false;
         return(false);
        }

      const long min_key = (long)now / 60;
      if(m_sess_sym == symbol && m_sess_min_key == min_key)
        {
         out_open = m_sess_open;
         return(true);
        }

      bool any_session_defined = false;
      for(int d = 0; d < 7; ++d)
        {
         datetime f = 0, t = 0;
         if(SymbolInfoSessionTrade(symbol, (ENUM_DAY_OF_WEEK)d, 0, f, t))
           {
            any_session_defined = true;
            break;
           }
        }

      if(!any_session_defined)
        {
         if(m_allow_24h_undefined_session && mode == SYMBOL_TRADE_MODE_FULL)
           {
            m_sess_sym     = symbol;
            m_sess_min_key = min_key;
            m_sess_open    = true;
            out_open       = true;
            return(true);
           }
         out_open = false;
         return(false);
        }

      for(int day_offset = 0; day_offset >= -1; --day_offset)
        {
         const datetime ref_day = (datetime)((long)now + ((long)day_offset * 86400));
         MqlDateTime dt;
         if(!TimeToStruct(ref_day, dt))
            continue;
         const ENUM_DAY_OF_WEEK dow = (ENUM_DAY_OF_WEEK)dt.day_of_week;
         const datetime day0 = (datetime)(((long)ref_day / 86400) * 86400);

         for(uint idx = 0; idx < 16; ++idx)
           {
            datetime from_dt = 0, to_dt = 0;
            if(!SymbolInfoSessionTrade(symbol, dow, idx, from_dt, to_dt))
               break;

            const long f = (long)from_dt;
            const long t = (long)to_dt;
            long duration = t - f;
            if(duration == 0)
               continue;
            if(duration < 0)
               duration += 86400;

            const datetime a = (datetime)((long)day0 + (f % 86400));
            const datetime b = (datetime)((long)a + duration);
            if(now >= a && now < b)
              {
               out_open       = true;
               m_sess_sym     = symbol;
               m_sess_min_key = min_key;
               m_sess_open    = true;
               return(true);
              }
           }
        }

      m_sess_sym     = symbol;
      m_sess_min_key = min_key;
      m_sess_open    = false;
      return(true);
     }

   bool GetAccountInfo(double &equity, double &balance, double &margin_free)
     {
      equity      = 0.0;
      balance     = 0.0;
      margin_free = 0.0;
      ResetLastError();
      equity = AccountInfoDouble(ACCOUNT_EQUITY);
      if(GetLastError() != 0)
         return(false);
      balance = AccountInfoDouble(ACCOUNT_BALANCE);
      if(GetLastError() != 0)
         return(false);
      margin_free = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
      if(GetLastError() != 0)
         return(false);
      if(!TSB::IsFinite(equity) || !TSB::IsFinite(balance) || !TSB::IsFinite(margin_free))
         return(false);
      return(true);
     }

   AccountMarginMode GetAccountMode()
     {
      const long mode = AccountInfoInteger(ACCOUNT_MARGIN_MODE);
      if(mode == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
         return(AM_Hedging);
      if(mode == ACCOUNT_MARGIN_MODE_EXCHANGE)
         return(AM_Exchange);
      return(AM_Netting);
     }

   bool IsConnected()
     {
      return(TerminalInfoInteger(TERMINAL_CONNECTED) != 0);
     }

   bool IsTradeAllowed()
     {
      return(TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) != 0 &&
             MQLInfoInteger(MQL_TRADE_ALLOWED) != 0 &&
             AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) != 0 &&
             AccountInfoInteger(ACCOUNT_TRADE_EXPERT) != 0);
     }

   bool CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required)
     {
      margin_required = 0.0;
      if(symbol == "" || !TSB::IsFinite(volume) || !TSB::IsFinite(price) ||
         volume <= 0.0 || price <= 0.0 || (side != ES_Long && side != ES_Short))
         return(false);
      const ENUM_ORDER_TYPE calc_type = (side == ES_Long ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
      ResetLastError();
      if(!OrderCalcMargin(calc_type, symbol, volume, price, margin_required))
        {
         margin_required = 0.0;
         return(false);
        }
      if(!TSB::IsFinite(margin_required) || margin_required < 0.0)
        {
         margin_required = 0.0;
         return(false);
        }
      return(true);
     }

   datetime GetServerTime()
     {
      const datetime t = TimeTradeServer();
      return(t > 0 ? t : TimeCurrent());
     }

   string GetDefaultSymbol()
     {
      return(_Symbol);
     }

   Timeframe GetDefaultTimeframe()
     {
      return(MT5_ToTimeframe(Period()));
     }

   ulong GetTickCountMs()
     {
      return(GetTickCount64());
     }

   void SleepMs(const uint ms)
     {
      if(ms == 0)
         return;
      if(!MQLInfoInteger(MQL_TESTER))
         Sleep(ms);
     }

   RetInfo SendOrder(const SendRequest &req, SendResult &out)
     {
      out.Reset();
      if(IsStopped())
        {
         out.ret = RetMake(RC_FATAL, 0, "TERMINAL_STOPPED");
         return(out.ret);
        }
      if(!IsConnected())
        {
         out.ret = RetMakeReason(RC_RETRYABLE, 0, RR_AmbiguousSend, "DISCONNECTED");
         return(out.ret);
        }
      if(req.side != ES_Long && req.side != ES_Short)
        {
         out.ret = RetMake(RC_FATAL, 0, "INVALID_SIDE");
         return(out.ret);
        }
      if(req.symbol == "" || !TSB::IsFinite(req.volume) || req.volume <= 0.0)
        {
         out.ret = RetMake(RC_FATAL, 0, "INVALID_REQUEST");
         return(out.ret);
        }
      if(req.kind != OK_Market && req.kind != OK_Limit && req.kind != OK_Stop)
        {
         out.ret = RetMake(RC_FATAL, 0, "UNSUPPORTED_ORDER_TYPE");
         return(out.ret);
        }
      if(!TSB::IsFinite(req.sl) || req.sl < 0.0 || !TSB::IsFinite(req.tp) || req.tp < 0.0)
        {
         out.ret = RetMake(RC_FATAL, 0, "INVALID_BRACKET_PRICE");
         return(out.ret);
        }
      const bool is_pending = (req.kind == OK_Limit || req.kind == OK_Stop);
      if(!TSB::IsFinite(req.price) || req.price < 0.0 || (is_pending && req.price <= 0.0))
        {
         out.ret = RetMake(RC_FATAL, 0, "INVALID_PRICE");
         return(out.ret);
        }

      m_trade.SetExpertMagicNumber(req.magic);
      m_trade.SetDeviationInPoints((ulong)MathMax(0, req.deviation));

      const ENUM_SYMBOL_TRADE_MODE trade_mode = (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(req.symbol, SYMBOL_TRADE_MODE);
      if(trade_mode == SYMBOL_TRADE_MODE_DISABLED)
        {
         out.ret = RetMakeReason(RC_SKIPPED, 0, RR_MarketClosed, "SYMBOL_TRADE_DISABLED");
         return(out.ret);
        }
      const bool restricted_mode = (trade_mode == SYMBOL_TRADE_MODE_CLOSEONLY ||
                                    (trade_mode == SYMBOL_TRADE_MODE_LONGONLY && req.side == ES_Short) ||
                                    (trade_mode == SYMBOL_TRADE_MODE_SHORTONLY && req.side == ES_Long));
      if(restricted_mode && !req.reduce_only)
        {
         out.ret = RetMakeReason(RC_SKIPPED, 0, RR_MarketClosed,
                                 (trade_mode == SYMBOL_TRADE_MODE_CLOSEONLY ? "SYMBOL_CLOSE_ONLY" : "SYMBOL_DIRECTION_RESTRICTED"));
         return(out.ret);
        }
      if(req.reduce_only)
        {
         // MT5 has no native server-side reduce-only flag: enforce parent/opposite-side position check in BOTH FULL and restricted modes.
         PositionInfo opp_check[];
         const int n_opp = GetOpenPositions(req.symbol, 0, false, opp_check);
         bool has_opp = false;
         if(n_opp > 0 && m_last_read_ok)
           {
            const bool need_long = (req.side == ES_Short);
            for(int oi = 0; oi < n_opp; ++oi)
              {
               if(opp_check[oi].is_long != need_long)
                  continue;
               if(opp_check[oi].volume + 1e-9 < req.volume)
                  continue;
               if(req.magic == 0 || opp_check[oi].magic != req.magic)
                  continue;
               if(req.parent_position_key > 0)
                 {
                  if(TSB::PositionKey(opp_check[oi]) != req.parent_position_key &&
                     opp_check[oi].ticket != req.parent_position_key)
                     continue;
                 }
               has_opp = true;
               break;
              }
           }
         if(!m_last_read_ok)
           {
            out.ret = RetMake(RC_RETRYABLE, (int)GetLastError(), "REDUCE_ONLY_READ_FAIL");
            return(out.ret);
           }
         if(!has_opp)
           {
            out.ret = RetMakeReason(RC_SKIPPED, 0, (restricted_mode ? RR_MarketClosed : RR_PositionClosed), "REDUCE_ONLY_NO_PARENT");
            return(out.ret);
           }
        }

      const ENUM_ORDER_TYPE mt5_type = MT5_ToOrderType(req.side, req.kind);
      const ENUM_ORDER_TYPE_FILLING pref_fill = MT5_FromFillPolicy(req.filling);
      const ENUM_SYMBOL_TRADE_EXECUTION exe_mode = (ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(req.symbol, SYMBOL_TRADE_EXEMODE);

      ENUM_ORDER_TYPE_FILLING fill_candidates[];
      const int fill_count = MT5_BuildFillCandidates(req.symbol, pref_fill, req.auto_filling, is_pending, exe_mode, fill_candidates);
      const ENUM_ORDER_TYPE_TIME time_type = (req.expiration > 0 ? ORDER_TIME_SPECIFIED : (req.day_expiration ? ORDER_TIME_DAY : ORDER_TIME_GTC));
      const string mt5_comment = StringSubstr(req.comment, 0, 31);
      const double mkt_px = (exe_mode == SYMBOL_TRADE_EXECUTION_EXCHANGE ? 0.0 : req.price);

      bool sent = false;
      uint retcode = 0;
      ENUM_ORDER_TYPE_FILLING used_filling = pref_fill;
      for(int fc = 0; fc < fill_count; ++fc)
        {
         used_filling = fill_candidates[fc];
         m_trade.SetTypeFilling(used_filling);
         ResetLastError();
         sent = false;
         switch(mt5_type)
           {
            case ORDER_TYPE_BUY:
               sent = m_trade.Buy(req.volume, req.symbol, mkt_px, req.sl, req.tp, mt5_comment);
               break;
            case ORDER_TYPE_SELL:
               sent = m_trade.Sell(req.volume, req.symbol, mkt_px, req.sl, req.tp, mt5_comment);
               break;
            case ORDER_TYPE_BUY_LIMIT:
               sent = m_trade.BuyLimit(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, mt5_comment);
               break;
            case ORDER_TYPE_SELL_LIMIT:
               sent = m_trade.SellLimit(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, mt5_comment);
               break;
            case ORDER_TYPE_BUY_STOP:
               sent = m_trade.BuyStop(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, mt5_comment);
               break;
            case ORDER_TYPE_SELL_STOP:
               sent = m_trade.SellStop(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, mt5_comment);
               break;
            default:
               out.ret = RetMake(RC_FATAL, GetLastError(), "UNSUPPORTED_ORDER_TYPE");
               return(out.ret);
           }

         retcode = m_trade.ResultRetcode();
         if(retcode != TRADE_RETCODE_INVALID_FILL || !req.auto_filling)
            break;
        }

      out.raw_retcode           = retcode;
      out.partial_fill          = (retcode == TRADE_RETCODE_DONE_PARTIAL);
      out.accepted_async        = (retcode == TRADE_RETCODE_PLACED || retcode == TRADE_RETCODE_DONE_PARTIAL);
      out.has_resting_remainder = (retcode == TRADE_RETCODE_DONE_PARTIAL && (is_pending || used_filling == ORDER_FILLING_RETURN));
      out.order_ticket   = m_trade.ResultOrder();
      out.deal_ticket    = m_trade.ResultDeal();
      out.price_filled   = m_trade.ResultPrice();
      out.volume_filled  = m_trade.ResultVolume();

      if(retcode == 0 && !sent)
        {
         out.ret = RetMakeReason(RC_FATAL, GetLastError(), RR_None, "TRADE_REQUEST_REJECTED_LOCAL");
         return(out.ret);
        }

      const RC rc = MT5_ClassifyRetcode(retcode);
      out.ret = RetMakeReason(rc, (int)retcode, MT5_ClassifyReason(retcode), m_trade.ResultRetcodeDescription());

      if(rc == RC_OK)
        {
         if(out.deal_ticket > 0 && HistoryDealSelect(out.deal_ticket))
           {
            out.position_ticket = (ulong)HistoryDealGetInteger(out.deal_ticket, DEAL_POSITION_ID);
            if(out.price_filled <= 0.0)
               out.price_filled = HistoryDealGetDouble(out.deal_ticket, DEAL_PRICE);
            if(out.volume_filled <= 0.0)
               out.volume_filled = HistoryDealGetDouble(out.deal_ticket, DEAL_VOLUME);
           }
         if(!is_pending && out.position_ticket == 0)
           {
            // Async placement or HistoryDealSelect lag: force OMS 2-step fill/bracket verification.
            out.bracket_deferred = true;
           }
        }

      return(out.ret);
     }

   RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp)
     {
      if(ticket == 0)
         return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));
      if(!TSB::IsFinite(sl) || sl < 0.0 || !TSB::IsFinite(tp) || tp < 0.0)
         return(RetMake(RC_FATAL, 0, "INVALID_BRACKET_PRICE"));
      if(IsStopped())
         return(RetMake(RC_FATAL, 0, "TERMINAL_STOPPED"));
      if(!IsConnected())
         return(RetMakeReason(RC_RETRYABLE, 0, RR_AmbiguousSend, "DISCONNECTED"));

      if(!PositionSelectByTicket(ticket))
         return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POSITION_ALREADY_CLOSED"));

      const string mod_sym = PositionGetString(POSITION_SYMBOL);
      if(mod_sym != "" && (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(mod_sym, SYMBOL_TRADE_MODE) == SYMBOL_TRADE_MODE_DISABLED)
         return(RetMakeReason(RC_SKIPPED, 0, RR_MarketClosed, "SYMBOL_TRADE_DISABLED"));

      m_trade.SetExpertMagicNumber((ulong)PositionGetInteger(POSITION_MAGIC));
      ResetLastError();
      const bool sent = m_trade.PositionModify(ticket, sl, tp);
      const uint retcode = m_trade.ResultRetcode();

      if(retcode == 0 && !sent)
         return(RetMake(RC_FATAL, GetLastError(), "POSITION_MODIFY_LOCAL_FAIL"));

      return(RetMakeReason(MT5_ClassifyRetcode(retcode), (int)retcode, MT5_ClassifyReason(retcode), m_trade.ResultRetcodeDescription()));
     }

   RetInfo ClosePosition(const ulong ticket, const int deviation_pts)
     {
      if(ticket == 0)
         return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));
      if(IsStopped())
         return(RetMake(RC_FATAL, 0, "TERMINAL_STOPPED"));
      if(!IsConnected())
         return(RetMakeReason(RC_RETRYABLE, 0, RR_AmbiguousSend, "DISCONNECTED"));

      if(!PositionSelectByTicket(ticket))
         return(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POSITION_ALREADY_CLOSED"));

      const string sym       = PositionGetString(POSITION_SYMBOL);
      if(sym != "" && (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(sym, SYMBOL_TRADE_MODE) == SYMBOL_TRADE_MODE_DISABLED)
         return(RetMakeReason(RC_SKIPPED, 0, RR_MarketClosed, "SYMBOL_TRADE_DISABLED"));
      const ulong  pos_magic = (ulong)PositionGetInteger(POSITION_MAGIC);

      m_trade.SetExpertMagicNumber(pos_magic);
      m_trade.SetDeviationInPoints((ulong)MathMax(0, deviation_pts));

      ENUM_ORDER_TYPE_FILLING fill_candidates[];
      const int fill_count = (sym != ""
                              ? MT5_BuildFillCandidates(sym, ORDER_FILLING_IOC, true, false, fill_candidates)
                              : 0);

      bool sent = false;
      uint retcode = 0;
      const int max_tries = (fill_count > 0 ? fill_count : 1);
      for(int fc = 0; fc < max_tries; ++fc)
        {
         m_trade.SetTypeFilling(fill_count > 0 ? fill_candidates[fc] : ORDER_FILLING_IOC);
         ResetLastError();
         sent = m_trade.PositionClose(ticket, (ulong)MathMax(0, deviation_pts));
         retcode = m_trade.ResultRetcode();
         if(retcode != TRADE_RETCODE_INVALID_FILL || fill_count <= 1)
            break;
        }

      if(retcode == 0 && !sent)
         return(RetMake(RC_FATAL, GetLastError(), "POSITION_CLOSE_LOCAL_FAIL"));
      if(retcode == TRADE_RETCODE_POSITION_CLOSED)
         return(RetMakeReason(RC_SKIPPED, (int)retcode, RR_PositionClosed, "POSITION_ALREADY_CLOSED"));

      return(RetMakeReason(MT5_ClassifyRetcode(retcode), (int)retcode, MT5_ClassifyReason(retcode), m_trade.ResultRetcodeDescription()));
     }

   RetInfo CancelOrder(const ulong ticket)
     {
      if(ticket == 0)
         return(RetMake(RC_FATAL, 0, "INVALID_ORDER_TICKET"));
      if(IsStopped())
         return(RetMake(RC_FATAL, 0, "TERMINAL_STOPPED"));
      if(!IsConnected())
         return(RetMakeReason(RC_RETRYABLE, 0, RR_AmbiguousSend, "DISCONNECTED"));

      if(!OrderSelect(ticket))
         return(RetMakeReason(RC_SKIPPED, 0, RR_OrderNotFound, "ORDER_NOT_FOUND"));

      const string ord_sym = OrderGetString(ORDER_SYMBOL);
      if(ord_sym != "" && (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(ord_sym, SYMBOL_TRADE_MODE) == SYMBOL_TRADE_MODE_DISABLED)
         return(RetMakeReason(RC_SKIPPED, 0, RR_MarketClosed, "SYMBOL_TRADE_DISABLED"));

      m_trade.SetExpertMagicNumber((ulong)OrderGetInteger(ORDER_MAGIC));
      ResetLastError();
      const bool sent = m_trade.OrderDelete(ticket);
      const uint retcode = m_trade.ResultRetcode();

      if(retcode == 0 && !sent)
         return(RetMake(RC_FATAL, GetLastError(), "ORDER_DELETE_LOCAL_FAIL"));

      return(RetMakeReason(MT5_ClassifyRetcode(retcode), (int)retcode, MT5_ClassifyReason(retcode), m_trade.ResultRetcodeDescription()));
     }

   int GetOpenPositions(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[])
     {
      m_last_read_ok = true;
      if(!IsConnected())
        {
         m_last_read_ok = false;
         if(ArraySize(out) != 0)
            ArrayResize(out, 0);
         return(-1);
        }
      for(int attempt = 0; attempt < 2; ++attempt)
        {
         m_last_read_ok = true;
         const int total = PositionsTotal();
         if(total <= 0)
           {
            if(ArraySize(out) != 0)
               ArrayResize(out, 0);
            return(0);
           }
         ArrayResize(out, total);
         int count = 0;

         for(int i = 0; i < total; ++i)
           {
            ResetLastError();
            const ulong ticket = PositionGetTicket(i);
            if(ticket == 0)
              {
               m_last_read_ok = false;
               continue;
              }

            const string sym = PositionGetString(POSITION_SYMBOL);
            if(GetLastError() != 0 || sym == "")
              {
               m_last_read_ok = false;
               continue;
              }
            if(symbol_filter != "" && sym != symbol_filter)
               continue;

            const ulong magic = (ulong)PositionGetInteger(POSITION_MAGIC);
            if(GetLastError() != 0)
              {
               m_last_read_ok = false;
               continue;
              }
            if(filter_magic && !TSB::IsOwnedMagic(magic, magic_base))
               continue;

            out[count].Reset();
            out[count].ticket      = ticket;
            const ulong pid        = (ulong)PositionGetInteger(POSITION_IDENTIFIER);
            out[count].position_id = (pid > 0 ? pid : ticket);
            out[count].symbol      = sym;
            out[count].is_long     = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
            out[count].volume      = PositionGetDouble(POSITION_VOLUME);
            out[count].open_price  = PositionGetDouble(POSITION_PRICE_OPEN);
            out[count].sl          = PositionGetDouble(POSITION_SL);
            out[count].tp          = PositionGetDouble(POSITION_TP);
            out[count].profit      = PositionGetDouble(POSITION_PROFIT);
            out[count].swap        = PositionGetDouble(POSITION_SWAP);
            out[count].open_time   = (datetime)PositionGetInteger(POSITION_TIME);
            out[count].magic       = magic;
            out[count].comment     = PositionGetString(POSITION_COMMENT);
            if(GetLastError() != 0)
              {
               m_last_read_ok = false;
               continue;
              }
            count++;
           }
         if(PositionsTotal() != total || !m_last_read_ok)
           {
            m_last_read_ok = false;
            if(attempt == 0)
               continue;
            ArrayResize(out, 0);
            return(-1);
           }
         ArrayResize(out, count);
         return(count);
        }
      ArrayResize(out, 0);
      m_last_read_ok = false;
      return(-1);
     }

   int GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[])
     {
      m_last_read_ok = true;
      if(!IsConnected())
        {
         m_last_read_ok = false;
         if(ArraySize(out) != 0)
            ArrayResize(out, 0);
         return(-1);
        }
      for(int attempt = 0; attempt < 2; ++attempt)
        {
         m_last_read_ok = true;
         const int total = OrdersTotal();
         if(total <= 0)
           {
            if(ArraySize(out) != 0)
               ArrayResize(out, 0);
            return(0);
           }
         ArrayResize(out, total);
         int count = 0;

         for(int i = 0; i < total; ++i)
           {
            ResetLastError();
            const ulong ticket = OrderGetTicket(i);
            if(ticket == 0)
              {
               m_last_read_ok = false;
               continue;
              }

            const string sym = OrderGetString(ORDER_SYMBOL);
            if(GetLastError() != 0 || sym == "")
              {
               m_last_read_ok = false;
               continue;
              }
            if(symbol_filter != "" && sym != symbol_filter)
               continue;

            const ulong magic = (ulong)OrderGetInteger(ORDER_MAGIC);
            if(GetLastError() != 0)
              {
               m_last_read_ok = false;
               continue;
              }
            if(filter_magic && !TSB::IsOwnedMagic(magic, magic_base))
               continue;

            EntrySide side = ES_None;
            OrderKind kind = OK_Market;
            MT5_FromOrderType((ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE), side, kind);

            out[count].Reset();
            out[count].ticket     = ticket;
            out[count].symbol     = sym;
            out[count].side       = side;
            out[count].kind       = kind;
            out[count].volume     = OrderGetDouble(ORDER_VOLUME_CURRENT);
            out[count].price_open = OrderGetDouble(ORDER_PRICE_OPEN);
            out[count].sl         = OrderGetDouble(ORDER_SL);
            out[count].tp         = OrderGetDouble(ORDER_TP);
            out[count].setup_time = (datetime)OrderGetInteger(ORDER_TIME_SETUP);
            out[count].expiration = (datetime)OrderGetInteger(ORDER_TIME_EXPIRATION);
            out[count].magic      = magic;
            out[count].comment    = OrderGetString(ORDER_COMMENT);
            if(GetLastError() != 0)
              {
               m_last_read_ok = false;
               continue;
              }
            count++;
           }
         if(OrdersTotal() != total || !m_last_read_ok)
           {
            m_last_read_ok = false;
            if(attempt == 0)
               continue;
            ArrayResize(out, 0);
            return(-1);
           }
         ArrayResize(out, count);
         return(count);
        }
      ArrayResize(out, 0);
      m_last_read_ok = false;
      return(-1);
     }

   bool GetPositionOpenMagic(const ulong position_id, ulong &magic_out)
     {
      magic_out = 0;
      if(position_id == 0)
         return(false);
      if(!HistorySelectByPosition((long)position_id))
         return(false);

      const int total = HistoryDealsTotal();
      if(total <= 0)
         return(false);

      ulong fallback_magic = 0;
      bool  found_any = false;
      for(int i = 0; i < total; ++i)
        {
         const ulong deal_ticket = HistoryDealGetTicket(i);
         if(deal_ticket == 0)
            continue;
         const long dtype = HistoryDealGetInteger(deal_ticket, DEAL_TYPE);
         if(dtype != DEAL_TYPE_BUY && dtype != DEAL_TYPE_SELL)
            continue;
         const ulong magic = (ulong)HistoryDealGetInteger(deal_ticket, DEAL_MAGIC);
         const ENUM_DEAL_ENTRY entry = (ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal_ticket, DEAL_ENTRY);
         if(!found_any)
           {
            fallback_magic = magic;
            found_any = true;
           }
         if(entry == DEAL_ENTRY_IN || entry == DEAL_ENTRY_INOUT)
           {
            magic_out = magic;
            return(true);
           }
        }
      if(found_any)
        {
         magic_out = fallback_magic;
         return(true);
        }
      return(false);
     }

   bool GetDealInfo(const ulong deal_ticket, DealInfo &out)
     {
      out.Reset();
      if(deal_ticket == 0)
         return(false);
      ulong matched_deal = 0;
      if(HistoryDealSelect(deal_ticket))
        {
         matched_deal = deal_ticket;
        }
      else
        {
         // Contract fallback (PlatformContract.mqh): callers such as Exec_ReconcileAsyncOrders
         // may pass an order_ticket when order_ticket != deal_ticket on exchange/futures accounts.
         const datetime now_t  = TimeCurrent();
         const datetime from_t = (now_t > 86400 ? (datetime)(now_t - 86400) : (datetime)0);
         const datetime to_t   = (now_t > 0 ? (datetime)(now_t + 3600) : (datetime)2147483647);
         if(HistorySelect(from_t, to_t))
           {
            const int total = HistoryDealsTotal();
            for(int i = total - 1; i >= 0; --i)
              {
               const ulong dt = HistoryDealGetTicket(i);
               if(dt == 0)
                  continue;
               if((ulong)HistoryDealGetInteger(dt, DEAL_ORDER) != deal_ticket)
                  continue;
               const long cand_type = HistoryDealGetInteger(dt, DEAL_TYPE);
               if(cand_type != DEAL_TYPE_BUY && cand_type != DEAL_TYPE_SELL)
                  continue;
               matched_deal = dt;
               break;
              }
           }
        }
      if(matched_deal == 0)
         return(false);

      const long dtype = HistoryDealGetInteger(matched_deal, DEAL_TYPE);
      if(dtype != DEAL_TYPE_BUY && dtype != DEAL_TYPE_SELL)
         return(false);

      out.deal_ticket  = matched_deal;
      out.order_ticket = (ulong)HistoryDealGetInteger(matched_deal, DEAL_ORDER);
      out.position_id  = (ulong)HistoryDealGetInteger(matched_deal, DEAL_POSITION_ID);
      out.symbol       = HistoryDealGetString(matched_deal, DEAL_SYMBOL);
      out.direction    = MT5_ToDealDirection((ENUM_DEAL_ENTRY)HistoryDealGetInteger(matched_deal, DEAL_ENTRY));
      out.volume       = HistoryDealGetDouble(matched_deal, DEAL_VOLUME);
      out.price        = HistoryDealGetDouble(matched_deal, DEAL_PRICE);
      out.profit       = HistoryDealGetDouble(matched_deal, DEAL_PROFIT);
      out.swap         = HistoryDealGetDouble(matched_deal, DEAL_SWAP);
      out.commission   = HistoryDealGetDouble(matched_deal, DEAL_COMMISSION);
      out.fee          = HistoryDealGetDouble(matched_deal, DEAL_FEE);
      out.magic        = (ulong)HistoryDealGetInteger(matched_deal, DEAL_MAGIC);
      out.time         = (datetime)HistoryDealGetInteger(matched_deal, DEAL_TIME);
      return(true);
     }

   int GetLastErrorCode()
     {
      return(GetLastError());
     }

   string GetAccountIdentity()
     {
      const long login = AccountInfoInteger(ACCOUNT_LOGIN);
      const string srv = AccountInfoString(ACCOUNT_SERVER);
      if(login <= 0 && MQLInfoInteger(MQL_TESTER) == 0)
         return("");
      if(login <= 0 && srv == "")
         return("");
      if(srv == "")
         return(StringFormat("%lld", login));
      return(StringFormat("%lld_%s", login, srv));
     }

   void MaintainBroker(const string symbol_filter, const ulong magic_base, const bool filter_magic, const bool suppress_new_tp_mutations)
     {
      // Base MT5 adapter requires no extra broker-side maintenance pass.
     }

   bool LastReadOk()
     {
      return(m_last_read_ok);
     }

   void ClearBrokerHalt()
     {
     }
  };

class CStateStoreMT5 : public IStateStore
  {
public:
   bool Save(const string key, const string payload)
     {
      if(key == "")
         return(false);
      FolderCreate("state");
      const string tmp_path = "state/" + key + ".tmp";
      const string dat_path = "state/" + key + ".dat";
      const int h = FileOpen(tmp_path, FILE_WRITE | FILE_TXT | FILE_ANSI);
      if(h == INVALID_HANDLE)
         return(false);
      const uint written = FileWriteString(h, payload);
      FileFlush(h);
      FileClose(h);
      if(StringLen(payload) > 0 && written < (uint)StringLen(payload))
        {
         FileDelete(tmp_path);
         return(false);
        }
      return(FileMove(tmp_path, 0, dat_path, FILE_REWRITE));
     }

   bool Load(const string key, string &payload)
     {
      payload = "";
      if(key == "")
         return(false);
      const string dat_path = "state/" + key + ".dat";
      ResetLastError();
      if(!FileIsExist(dat_path))
         return(false);
      const int h = FileOpen(dat_path, FILE_READ | FILE_TXT | FILE_ANSI);
      if(h == INVALID_HANDLE)
         return(false);
      string out = "";
      bool first = true;
      while(!FileIsEnding(h))
        {
         const string line = FileReadString(h);
         if(!first)
            out += "\n";
         out += line;
         first = false;
        }
      FileClose(h);
      payload = out;
      return(true);
     }

   bool Remove(const string key)
     {
      if(key == "")
         return(false);
      const string tmp_path = "state/" + key + ".tmp";
      const string dat_path = "state/" + key + ".dat";
      bool ok = true;
      if(FileIsExist(tmp_path) && !FileDelete(tmp_path))
         ok = false;
      if(FileIsExist(dat_path) && !FileDelete(dat_path))
         ok = false;
      return(ok);
     }

   bool Exists(const string key)
     {
      if(key == "")
         return(false);
      const string dat_path = "state/" + key + ".dat";
      ResetLastError();
      if(FileIsExist(dat_path))
         return(true);
      const int err = GetLastError();
      return(err != 0 && err != 5019);
     }
  };

static CPlatformAdapterMT5 g_mt5_adapter;
static CLogSinkMT5         g_mt5_log_sink;
static CStateStoreMT5      g_mt5_state_store;

inline void PlatformMT5_SetAllow24hUndefinedSession(const bool allow)
  {
   g_mt5_adapter.SetAllow24hUndefinedSession(allow);
  }

inline void PlatformMT5_Bind()
  {
   g_mt5_adapter.ResetCaches();
   Platform_SetAdapter(GetPointer(g_mt5_adapter));
   Logger_SetSink(GetPointer(g_mt5_log_sink));
   StateStore_Set(GetPointer(g_mt5_state_store));
  }

inline void PlatformMT5_Unbind()
  {
   Platform_ClearAdapter();
   Logger_ClearSink();
   StateStore_Clear();
   g_mt5_adapter.ResetCaches();
  }

#endif // PLATFORM_MT5_ADAPTER_MQH
