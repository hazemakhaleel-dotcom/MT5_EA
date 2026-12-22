//+------------------------------------------------------------------+
//| AdapterMQL5.mqh                                                  |
//| Sole boundary wrapping <Trade/Trade.mqh> and MQL5 platform APIs  |
//+------------------------------------------------------------------+
#ifndef ADAPTERMQL5_MQH
#define ADAPTERMQL5_MQH

#include <Trade/Trade.mqh>
#include "Adapter.types.mqh"
#include "../Shared/TSB.util.mqh"

inline RC Adapter_ClassifyRetcode(const uint retcode)
  {
   switch(retcode)
     {
      case TRADE_RETCODE_DONE:
      case TRADE_RETCODE_DONE_PARTIAL:
      case TRADE_RETCODE_PLACED:
         return(RC_OK);

      case TRADE_RETCODE_NO_CHANGES:
      case TRADE_RETCODE_POSITION_CLOSED:
         return(RC_SKIPPED);

      case TRADE_RETCODE_REQUOTE:
      case TRADE_RETCODE_PRICE_CHANGED:
      case TRADE_RETCODE_PRICE_OFF:
      case TRADE_RETCODE_TIMEOUT:
      case TRADE_RETCODE_CONNECTION:
      case TRADE_RETCODE_TOO_MANY_REQUESTS:
      case TRADE_RETCODE_LOCKED:
      case TRADE_RETCODE_FROZEN:
         return(RC_RETRYABLE);

      default:
         return(RC_FATAL);
     }
  }

inline ENUM_ORDER_TYPE_FILLING Adapter_ResolveFilling(const string symbol,
                                                      const ENUM_ORDER_TYPE_FILLING preferred,
                                                      const bool auto_fallback)
  {
   if(!auto_fallback)
      return(preferred);

   const long modes = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
   const ENUM_SYMBOL_TRADE_EXECUTION exec_mode =
      (ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(symbol, SYMBOL_TRADE_EXEMODE);

   if(preferred == ORDER_FILLING_FOK && (modes & SYMBOL_FILLING_FOK) != 0)
      return(ORDER_FILLING_FOK);
   if(preferred == ORDER_FILLING_IOC && (modes & SYMBOL_FILLING_IOC) != 0)
      return(ORDER_FILLING_IOC);
   if(preferred == ORDER_FILLING_RETURN && exec_mode != SYMBOL_TRADE_EXECUTION_MARKET)
      return(ORDER_FILLING_RETURN);

   if((modes & SYMBOL_FILLING_FOK) != 0)
      return(ORDER_FILLING_FOK);
   if((modes & SYMBOL_FILLING_IOC) != 0)
      return(ORDER_FILLING_IOC);
   if(exec_mode != SYMBOL_TRADE_EXECUTION_MARKET)
      return(ORDER_FILLING_RETURN);

   return(preferred);
  }

inline bool Adapter_SymbolMeta(const string symbol, SymbolMeta &out)
  {
   out.Reset();
   if(symbol == "")
      return(false);

   ResetLastError();
   if(!SymbolSelect(symbol, true))
      return(false);

   double point = 0.0;
   if(!SymbolInfoDouble(symbol, SYMBOL_POINT, point) || point <= 0.0)
      return(false);

   out.symbol           = symbol;
   out.digits           = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   out.point            = point;
   out.tick_size        = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   if(out.tick_size <= 0.0)
      out.tick_size = point;
   out.tick_value       = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE);
   out.tick_value_loss  = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
   if(out.tick_value_loss <= 0.0)
      out.tick_value_loss = out.tick_value;
   out.contract_size    = SymbolInfoDouble(symbol, SYMBOL_TRADE_CONTRACT_SIZE);
   out.lot_step         = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
   out.min_lot          = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
   out.max_lot          = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX);
   out.stop_level_pts   = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
   out.freeze_level_pts = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_FREEZE_LEVEL);
   out.filling_modes    = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
   out.exec_mode        = (ENUM_SYMBOL_TRADE_EXECUTION)SymbolInfoInteger(symbol, SYMBOL_TRADE_EXEMODE);
   out.trade_mode       = (ENUM_SYMBOL_TRADE_MODE)SymbolInfoInteger(symbol, SYMBOL_TRADE_MODE);
   out.trading_allowed  = (out.trade_mode == SYMBOL_TRADE_MODE_FULL);
   if(out.lot_step <= 0.0 || out.min_lot <= 0.0 || out.max_lot <= 0.0 ||
      out.max_lot < out.min_lot || out.tick_value <= 0.0)
      return(false);
   return(true);
  }

// Keeps broker-adjusted StopLevel/FreezeLevel fresh without reloading static symbol meta.
inline void Adapter_RefreshDynamicLevels(const string symbol, SymbolMeta &meta)
  {
   if(symbol == "")
      return;
   meta.stop_level_pts   = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
   meta.freeze_level_pts = (int)SymbolInfoInteger(symbol, SYMBOL_TRADE_FREEZE_LEVEL);
  }

inline ulong Adapter_PingMs()
  {
   const long ping_us = TerminalInfoInteger(TERMINAL_PING_LAST);
   if(ping_us <= 0)
      return(0);
   return((ulong)(ping_us / 1000));
  }

inline bool Adapter_Tick(const string symbol, TickInfo &out)
  {
   out.Reset();
   if(symbol == "")
      return(false);

   MqlTick tick;
   const ulong t0      = GetTickCount64();
   const bool ok       = SymbolInfoTick(symbol, tick);
   const ulong t1      = GetTickCount64();
   const ulong call_ms = (t1 >= t0 ? (t1 - t0) : 0);
   const ulong ping_ms = Adapter_PingMs();
   out.latency_ms      = (ping_ms > call_ms ? ping_ms : call_ms);

   if(!ok || tick.bid <= 0.0 || tick.ask <= 0.0 || tick.ask < tick.bid)
      return(false);

   out.time  = tick.time;
   out.bid   = tick.bid;
   out.ask   = tick.ask;
   out.valid = true;
   return(true);
  }

inline bool Adapter_CopyRates(const string symbol,
                              const ENUM_TIMEFRAMES tf,
                              const int count,
                              MqlRates &rates[])
  {
   if(symbol == "" || count <= 0)
      return(false);

   ResetLastError();
   const int copied = CopyRates(symbol, tf, 0, count, rates);
   if(copied != count)
      return(false);
   ArraySetAsSeries(rates, true);
   return(true);
  }

inline bool Adapter_CopyRatesAtLeast(const string symbol,
                                     const ENUM_TIMEFRAMES tf,
                                     const int desired,
                                     const int min_count,
                                     MqlRates &rates[])
  {
   if(symbol == "" || desired <= 0 || min_count <= 0)
      return(false);

   ResetLastError();
   const int copied = CopyRates(symbol, tf, 0, desired, rates);
   if(copied < min_count)
      return(false);
   ArraySetAsSeries(rates, true);
   return(true);
  }

inline datetime Adapter_BarTime(const string symbol,
                                const ENUM_TIMEFRAMES tf,
                                const int shift = 0)
  {
   if(symbol == "" || shift < 0)
      return(0);
   return(iTime(symbol, tf, shift));
  }

// Counts completed trading bars between open_time and now (mid-bar safe, excludes weekends/holidays).
inline int Adapter_BarsSince(const string symbol,
                             const ENUM_TIMEFRAMES tf,
                             const datetime from_time,
                             const datetime to_time)
  {
   if(symbol == "" || from_time <= 0 || to_time < from_time)
      return(-1);
   const int from_shift = iBarShift(symbol, tf, from_time, false);
   const int to_shift   = iBarShift(symbol, tf, to_time, false);
   if(from_shift >= 0 && to_shift >= 0 && from_shift >= to_shift)
      return(from_shift - to_shift);
   const int bars = Bars(symbol, tf, from_time, to_time);
   if(bars <= 0)
      return(-1);
   return(bars - 1);
  }

inline bool Adapter_Spread(const string symbol, double &out_points)
  {
   out_points = 0.0;
   double point = 0.0;
   if(!SymbolInfoDouble(symbol, SYMBOL_POINT, point) || point <= 0.0)
      return(false);

   TickInfo tick;
   if(!Adapter_Tick(symbol, tick))
      return(false);

   out_points = (tick.ask - tick.bid) / point;
   return(true);
  }

// Checks broker session table for today and yesterday (handles 00:00..24:00 & midnight crosses).
inline bool Adapter_SessionOpen(const string symbol, bool &out_open)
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
      out_open = true;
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

   // Unconfigured custom symbols / tester stubs with no session rows default to open.
   if(!any_session_defined)
     {
      out_open = true;
      return(true);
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
            out_open = true;
            return(true);
           }
        }
     }

   return(true);
  }

inline bool Adapter_AccountInfo(double &equity, double &balance, double &margin_free)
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
   return(equity >= 0.0 && balance >= 0.0);
  }

inline AccountMarginMode Adapter_AccountMode()
  {
   const long mode = AccountInfoInteger(ACCOUNT_MARGIN_MODE);
   if(mode == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
      return(AM_Hedging);
   if(mode == ACCOUNT_MARGIN_MODE_EXCHANGE)
      return(AM_Exchange);
   return(AM_Netting);
  }

// Terminal network connectivity (controls whether OMS reconciliation can run).
inline bool Adapter_IsTerminalConnected()
  {
   return(TerminalInfoInteger(TERMINAL_CONNECTED) != 0);
  }

// Algorithmic trading permissions across terminal, EA, and broker account.
inline bool Adapter_IsTradeAllowed()
  {
   return(TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) != 0 &&
          MQLInfoInteger(MQL_TRADE_ALLOWED) != 0 &&
          AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) != 0 &&
          AccountInfoInteger(ACCOUNT_TRADE_EXPERT) != 0);
  }

inline bool Adapter_CheckMargin(const string symbol,
                                const ENUM_ORDER_TYPE type,
                                const double volume,
                                const double price,
                                double &margin_required)
  {
   margin_required = 0.0;
   if(symbol == "" || volume <= 0.0 || price <= 0.0)
      return(false);
   ResetLastError();
   return(OrderCalcMargin(type, symbol, volume, price, margin_required));
  }

inline datetime Adapter_TradeServerTime()
  {
   const datetime t = TimeTradeServer();
   return(t > 0 ? t : TimeCurrent());
  }

inline int Adapter_PeriodSeconds(const ENUM_TIMEFRAMES tf)
  {
   return(PeriodSeconds(tf));
  }

inline string Adapter_ChartSymbol()
  {
   return(_Symbol);
  }

inline ENUM_TIMEFRAMES Adapter_ChartPeriod()
  {
   return(Period());
  }

inline ulong Adapter_GetTickCountMs()
  {
   return(GetTickCount64());
  }

inline void Adapter_SleepMs(const uint ms)
  {
   if(ms == 0)
      return;
   if(!MQLInfoInteger(MQL_TESTER))
      Sleep(ms);
  }

inline RetInfo Adapter_Send(const SendRequest &req, SendResult &out)
  {
   out.Reset();

   CTrade trade;
   trade.SetAsyncMode(false);
   trade.SetExpertMagicNumber(req.magic);
   trade.SetDeviationInPoints((ulong)MathMax(0, req.deviation));

   const bool is_pending = (req.type == ORDER_TYPE_BUY_LIMIT ||
                            req.type == ORDER_TYPE_SELL_LIMIT ||
                            req.type == ORDER_TYPE_BUY_STOP ||
                            req.type == ORDER_TYPE_SELL_STOP);

   ENUM_ORDER_TYPE_FILLING fill_candidates[];
   int fill_count = 0;
   if(req.auto_filling)
     {
      const ENUM_ORDER_TYPE_FILLING primary = is_pending
         ? ORDER_FILLING_RETURN
         : Adapter_ResolveFilling(req.symbol, req.filling, true);
      ArrayResize(fill_candidates, 1);
      fill_candidates[fill_count++] = primary;
      if(is_pending)
        {
         const ENUM_ORDER_TYPE_FILLING alt = Adapter_ResolveFilling(req.symbol, req.filling, true);
         if(alt != primary)
           {
            ArrayResize(fill_candidates, fill_count + 1);
            fill_candidates[fill_count++] = alt;
           }
        }
      const ENUM_ORDER_TYPE_FILLING fallbacks[3] = { ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN };
      for(int fi = 0; fi < 3; ++fi)
        {
         bool exists = false;
         for(int fj = 0; fj < fill_count; ++fj)
           {
            if(fill_candidates[fj] == fallbacks[fi])
              {
               exists = true;
               break;
              }
           }
         if(!exists)
           {
            ArrayResize(fill_candidates, fill_count + 1);
            fill_candidates[fill_count++] = fallbacks[fi];
           }
        }
     }
   else
     {
      ArrayResize(fill_candidates, 1);
      fill_candidates[fill_count++] = req.filling;
     }

   const ENUM_ORDER_TYPE_TIME time_type = (req.expiration > 0 ? ORDER_TIME_SPECIFIED : ORDER_TIME_GTC);

   bool sent = false;
   uint retcode = 0;
   for(int fc = 0; fc < fill_count; ++fc)
     {
      trade.SetTypeFilling(fill_candidates[fc]);
      ResetLastError();
      sent = false;
      switch(req.type)
        {
         case ORDER_TYPE_BUY:
            sent = trade.Buy(req.volume, req.symbol, req.price, req.sl, req.tp, req.comment);
            break;
         case ORDER_TYPE_SELL:
            sent = trade.Sell(req.volume, req.symbol, req.price, req.sl, req.tp, req.comment);
            break;
         case ORDER_TYPE_BUY_LIMIT:
            sent = trade.BuyLimit(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, req.comment);
            break;
         case ORDER_TYPE_SELL_LIMIT:
            sent = trade.SellLimit(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, req.comment);
            break;
         case ORDER_TYPE_BUY_STOP:
            sent = trade.BuyStop(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, req.comment);
            break;
         case ORDER_TYPE_SELL_STOP:
            sent = trade.SellStop(req.volume, req.price, req.symbol, req.sl, req.tp, time_type, req.expiration, req.comment);
            break;
         default:
            out.ret = RetMake(RC_FATAL, GetLastError(), "UNSUPPORTED_ORDER_TYPE");
            return(out.ret);
        }

      retcode = trade.ResultRetcode();
      if(retcode != TRADE_RETCODE_INVALID_FILL || !req.auto_filling || !is_pending)
         break;
     }

   out.raw_retcode    = retcode;
   out.order_ticket   = trade.ResultOrder();
   out.deal_ticket    = trade.ResultDeal();
   out.price_filled   = trade.ResultPrice();
   out.volume_filled  = trade.ResultVolume();

   if(retcode == 0 && !sent)
     {
      out.ret = RetMake(RC_FATAL, GetLastError(), "TRADE_REQUEST_REJECTED_LOCAL");
      return(out.ret);
     }

   const RC rc = Adapter_ClassifyRetcode(retcode);
   out.ret = RetMake(rc, (int)retcode, trade.ResultRetcodeDescription());

   if(rc == RC_OK)
     {
      if(out.deal_ticket > 0 && HistoryDealSelect(out.deal_ticket))
         out.position_ticket = (ulong)HistoryDealGetInteger(out.deal_ticket, DEAL_POSITION_ID);
     }

   return(out.ret);
  }

inline RetInfo Adapter_PositionModifyByTicket(const ulong ticket, const double sl, const double tp)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));

   if(!PositionSelectByTicket(ticket))
      return(RetMake(RC_SKIPPED, 0, "POSITION_ALREADY_CLOSED"));

   CTrade trade;
   trade.SetAsyncMode(false);
   ResetLastError();
   const bool sent = trade.PositionModify(ticket, sl, tp);
   const uint retcode = trade.ResultRetcode();

   if(retcode == 0 && !sent)
      return(RetMake(RC_FATAL, GetLastError(), "POSITION_MODIFY_LOCAL_FAIL"));

   return(RetMake(Adapter_ClassifyRetcode(retcode), (int)retcode, trade.ResultRetcodeDescription()));
  }

inline RetInfo Adapter_PositionCloseByTicket(const ulong ticket, const int deviation_pts)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_TICKET"));

   if(!PositionSelectByTicket(ticket))
      return(RetMake(RC_SKIPPED, 0, "POSITION_ALREADY_CLOSED"));

   const string sym       = PositionGetString(POSITION_SYMBOL);
   const ulong  pos_magic = (ulong)PositionGetInteger(POSITION_MAGIC);

   CTrade trade;
   trade.SetAsyncMode(false);
   trade.SetExpertMagicNumber(pos_magic);
   trade.SetDeviationInPoints((ulong)MathMax(0, deviation_pts));

   if(sym != "")
      trade.SetTypeFilling(Adapter_ResolveFilling(sym, ORDER_FILLING_IOC, true));

   ResetLastError();
   const bool sent = trade.PositionClose(ticket, (ulong)MathMax(0, deviation_pts));
   const uint retcode = trade.ResultRetcode();

   if(retcode == 0 && !sent)
      return(RetMake(RC_FATAL, GetLastError(), "POSITION_CLOSE_LOCAL_FAIL"));

   return(RetMake(Adapter_ClassifyRetcode(retcode), (int)retcode, trade.ResultRetcodeDescription()));
  }

inline RetInfo Adapter_OrderCancel(const ulong ticket)
  {
   if(ticket == 0)
      return(RetMake(RC_FATAL, 0, "INVALID_ORDER_TICKET"));

   if(!OrderSelect(ticket))
      return(RetMake(RC_SKIPPED, 0, "ORDER_NOT_FOUND"));

   CTrade trade;
   trade.SetAsyncMode(false);
   ResetLastError();
   const bool sent = trade.OrderDelete(ticket);
   const uint retcode = trade.ResultRetcode();

   if(retcode == 0 && !sent)
      return(RetMake(RC_FATAL, GetLastError(), "ORDER_DELETE_LOCAL_FAIL"));

   return(RetMake(Adapter_ClassifyRetcode(retcode), (int)retcode, trade.ResultRetcodeDescription()));
  }

inline int Adapter_GetOpenPositions(const string symbol_filter,
                                    const ulong magic_base,
                                    const bool filter_magic,
                                    PositionInfo &out[])
  {
   ArrayResize(out, 0);
   const int total = PositionsTotal();
   int count = 0;

   for(int i = 0; i < total; ++i)
     {
      const ulong ticket = PositionGetTicket(i);
      if(ticket == 0)
         continue;

      const string sym = PositionGetString(POSITION_SYMBOL);
      if(symbol_filter != "" && sym != symbol_filter)
         continue;

      const ulong magic = (ulong)PositionGetInteger(POSITION_MAGIC);
      if(filter_magic && !TSB::IsOwnedMagic(magic, magic_base))
         continue;

      ArrayResize(out, count + 1);
      out[count].Reset();
      out[count].ticket     = ticket;
      out[count].symbol     = sym;
      out[count].is_long    = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      out[count].volume     = PositionGetDouble(POSITION_VOLUME);
      out[count].open_price = PositionGetDouble(POSITION_PRICE_OPEN);
      out[count].sl         = PositionGetDouble(POSITION_SL);
      out[count].tp         = PositionGetDouble(POSITION_TP);
      out[count].profit     = PositionGetDouble(POSITION_PROFIT);
      out[count].swap       = PositionGetDouble(POSITION_SWAP);
      out[count].open_time  = (datetime)PositionGetInteger(POSITION_TIME);
      out[count].magic      = magic;
      out[count].comment    = PositionGetString(POSITION_COMMENT);
      count++;
     }
   return(count);
  }

inline int Adapter_GetOpenOrders(const string symbol_filter,
                                 const ulong magic_base,
                                 const bool filter_magic,
                                 OrderInfo &out[])
  {
   ArrayResize(out, 0);
   const int total = OrdersTotal();
   int count = 0;

   for(int i = 0; i < total; ++i)
     {
      const ulong ticket = OrderGetTicket(i);
      if(ticket == 0)
         continue;

      const string sym = OrderGetString(ORDER_SYMBOL);
      if(symbol_filter != "" && sym != symbol_filter)
         continue;

      const ulong magic = (ulong)OrderGetInteger(ORDER_MAGIC);
      if(filter_magic && !TSB::IsOwnedMagic(magic, magic_base))
         continue;

      ArrayResize(out, count + 1);
      out[count].Reset();
      out[count].ticket     = ticket;
      out[count].symbol     = sym;
      out[count].type       = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      out[count].volume     = OrderGetDouble(ORDER_VOLUME_CURRENT);
      out[count].price_open = OrderGetDouble(ORDER_PRICE_OPEN);
      out[count].sl         = OrderGetDouble(ORDER_SL);
      out[count].tp         = OrderGetDouble(ORDER_TP);
      out[count].setup_time = (datetime)OrderGetInteger(ORDER_TIME_SETUP);
      out[count].expiration = (datetime)OrderGetInteger(ORDER_TIME_EXPIRATION);
      out[count].magic      = magic;
      out[count].comment    = OrderGetString(ORDER_COMMENT);
      count++;
     }
   return(count);
  }

// Looks up the opening DEAL_ENTRY_IN magic for a position (handles manual/SL/TP closes with magic=0).
inline bool Adapter_GetPositionOpenMagic(const ulong position_id, ulong &magic_out)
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
      const ulong magic = (ulong)HistoryDealGetInteger(deal_ticket, DEAL_MAGIC);
      const ENUM_DEAL_ENTRY entry = (ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal_ticket, DEAL_ENTRY);
      if(!found_any)
        {
         fallback_magic = magic;
         found_any = true;
        }
      if(entry == DEAL_ENTRY_IN)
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

inline bool Adapter_GetDealInfo(const ulong deal_ticket, DealInfo &out)
  {
   out.Reset();
   if(deal_ticket == 0)
      return(false);
   if(!HistoryDealSelect(deal_ticket))
      return(false);

   out.deal_ticket  = deal_ticket;
   out.order_ticket = (ulong)HistoryDealGetInteger(deal_ticket, DEAL_ORDER);
   out.position_id  = (ulong)HistoryDealGetInteger(deal_ticket, DEAL_POSITION_ID);
   out.symbol       = HistoryDealGetString(deal_ticket, DEAL_SYMBOL);
   out.entry        = (ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal_ticket, DEAL_ENTRY);
   out.volume       = HistoryDealGetDouble(deal_ticket, DEAL_VOLUME);
   out.price        = HistoryDealGetDouble(deal_ticket, DEAL_PRICE);
   out.profit       = HistoryDealGetDouble(deal_ticket, DEAL_PROFIT);
   out.swap         = HistoryDealGetDouble(deal_ticket, DEAL_SWAP);
   out.commission   = HistoryDealGetDouble(deal_ticket, DEAL_COMMISSION);
   out.fee          = HistoryDealGetDouble(deal_ticket, DEAL_FEE);
   out.magic        = (ulong)HistoryDealGetInteger(deal_ticket, DEAL_MAGIC);
   out.time         = (datetime)HistoryDealGetInteger(deal_ticket, DEAL_TIME);
   return(true);
  }

inline int Adapter_LastError()
  {
   return(GetLastError());
  }

#endif // ADAPTERMQL5_MQH
