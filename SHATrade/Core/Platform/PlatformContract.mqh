//+------------------------------------------------------------------+
//| PlatformContract.mqh                                             |
//| Swappable platform port interface (IPlatformAdapter) & facade    |
//+------------------------------------------------------------------+
#ifndef PLATFORM_CONTRACT_MQH
#define PLATFORM_CONTRACT_MQH

#include "../Shared/TSB.ids.mqh"
#include "../Shared/TSB.types.mqh"
#include "../Shared/TSB.util.mqh"

struct SendRequest
  {
   string     symbol;
   EntrySide  side;
   OrderKind  kind;
   double     volume;
   double     price;
   double     sl;
   double     tp;
   int        deviation;
   ulong      magic;
   string     comment;
   FillPolicy filling;
   bool       auto_filling;
   datetime   expiration;
   bool       day_expiration;
   bool       reduce_only;
   ulong      parent_position_key;

   SendRequest()
     {
      Reset();
     }

   void Reset()
     {
      symbol       = "";
      side         = ES_Long;
      kind         = OK_Market;
      volume       = 0.0;
      price        = 0.0;
      sl           = 0.0;
      tp           = 0.0;
      deviation    = 10;
      magic        = 0;
      comment      = "";
      filling      = FP_FOK;
      auto_filling = true;
      expiration     = 0;
      day_expiration = false;
      reduce_only         = false;
      parent_position_key = 0;
     }
  };

struct SendResult
  {
   RetInfo ret;
   ulong   order_ticket;
   ulong   deal_ticket;
   ulong   position_ticket;
   double  price_filled;
   double  volume_filled;
   uint    raw_retcode;
   bool    partial_fill;
   bool    bracket_deferred;
   bool    accepted_async;
   bool    has_resting_remainder;

   SendResult()
     {
      Reset();
     }

   void Reset()
     {
      ret.Reset();
      order_ticket     = 0;
      deal_ticket      = 0;
      position_ticket  = 0;
      price_filled     = 0.0;
      volume_filled    = 0.0;
      raw_retcode      = 0;
      partial_fill          = false;
      bracket_deferred      = false;
      accepted_async        = false;
      has_resting_remainder = false;
     }
  };

struct DealInfo
  {
   ulong         deal_ticket;
   ulong         order_ticket;
   ulong         position_id;
   string        symbol;
   DealDirection direction;
   double        volume;
   double        price;
   double        profit;
   double        swap;
   double        commission;
   double        fee;
   ulong         magic;
   datetime      time;

   DealInfo()
     {
      Reset();
     }

   void Reset()
     {
      deal_ticket  = 0;
      order_ticket = 0;
      position_id  = 0;
      symbol       = "";
      direction    = DEAL_DIR_IN;
      volume       = 0.0;
      price        = 0.0;
      profit       = 0.0;
      swap         = 0.0;
      commission   = 0.0;
      fee          = 0.0;
      magic        = 0;
      time         = 0;
     }
  };

// Bucket 1 -> Bucket 2 port: every platform adapter (MT5, NinjaTrader, mock, etc.) implements this.
interface IPlatformAdapter
  {
   bool              GetSymbolMeta(const string symbol, SymbolMeta &out);
   void              RefreshDynamicLevels(const string symbol, SymbolMeta &meta);
   bool              GetTick(const string symbol, TickInfo &out);
   int               CopyBars(const string symbol, const Timeframe tf, const int count, Bar &bars[]);
   datetime          GetBarTime(const string symbol, const Timeframe tf, const int shift);
   int               GetBarsSince(const string symbol, const Timeframe tf, const datetime from_time, const datetime to_time);
   bool              IsSessionOpen(const string symbol, bool &out_open);
   bool              GetAccountInfo(double &equity, double &balance, double &margin_free);
   AccountMarginMode GetAccountMode();
   bool              IsConnected();
   bool              IsTradeAllowed();
   bool              CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required);
   datetime          GetServerTime();
   string            GetDefaultSymbol();
   Timeframe         GetDefaultTimeframe();
   ulong             GetTickCountMs();
   void              SleepMs(const uint ms);
   RetInfo           SendOrder(const SendRequest &req, SendResult &out);
   RetInfo           ModifyPosition(const ulong ticket, const double sl, const double tp);
   RetInfo           ClosePosition(const ulong ticket, const int deviation_pts);
   RetInfo           CancelOrder(const ulong ticket);
   int               GetOpenPositions(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[]);
   int               GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[]);
   bool              GetPositionOpenMagic(const ulong position_id, ulong &magic_out);
   // Looks up deal metadata by deal_ticket; Exec_ReconcileAsyncOrders may also pass an order_ticket
   // for terminal deal-history fallback (matching out.order_ticket == ticket || out.deal_ticket == ticket).
   bool              GetDealInfo(const ulong deal_ticket, DealInfo &out);
   string            GetAccountIdentity();
   // V466-20: suppress_new_tp_mutations=true blocks new/replacement TP orders while allowing risk-reducing orphan/deinit cancels.
   void              MaintainBroker(const string symbol_filter, const ulong magic_base, const bool filter_magic, const bool suppress_new_tp_mutations);
   int               GetLastErrorCode();
   bool              LastReadOk();
   void              ClearBrokerHalt();
  };

// Reusable pass-through decorator base class so broker wrappers override only custom methods.
class CPlatformAdapterDecorator : public IPlatformAdapter
  {
protected:
   IPlatformAdapter *m_inner;

   bool HasInner()
     {
      return(m_inner != NULL && CheckPointer(m_inner) != POINTER_INVALID);
     }

public:
   CPlatformAdapterDecorator()
     {
      m_inner = NULL;
     }

   void SetInner(IPlatformAdapter *inner)
     {
      m_inner = inner;
     }

   IPlatformAdapter *Inner()
     {
      return(m_inner);
     }

   void ClearInner()
     {
      m_inner = NULL;
     }

   bool GetSymbolMeta(const string symbol, SymbolMeta &out)
     {
      out.Reset();
      return(HasInner() ? m_inner.GetSymbolMeta(symbol, out) : false);
     }

   void RefreshDynamicLevels(const string symbol, SymbolMeta &meta)
     {
      if(HasInner())
         m_inner.RefreshDynamicLevels(symbol, meta);
     }

   bool GetTick(const string symbol, TickInfo &out)
     {
      out.Reset();
      return(HasInner() ? m_inner.GetTick(symbol, out) : false);
     }

   int CopyBars(const string symbol, const Timeframe tf, const int count, Bar &bars[])
     {
      ArrayResize(bars, 0);
      return(HasInner() ? m_inner.CopyBars(symbol, tf, count, bars) : 0);
     }

   datetime GetBarTime(const string symbol, const Timeframe tf, const int shift)
     {
      return(HasInner() ? m_inner.GetBarTime(symbol, tf, shift) : 0);
     }

   int GetBarsSince(const string symbol, const Timeframe tf, const datetime from_time, const datetime to_time)
     {
      return(HasInner() ? m_inner.GetBarsSince(symbol, tf, from_time, to_time) : -1);
     }

   bool IsSessionOpen(const string symbol, bool &out_open)
     {
      out_open = false;
      return(HasInner() ? m_inner.IsSessionOpen(symbol, out_open) : false);
     }

   bool GetAccountInfo(double &equity, double &balance, double &margin_free)
     {
      equity      = 0.0;
      balance     = 0.0;
      margin_free = 0.0;
      return(HasInner() ? m_inner.GetAccountInfo(equity, balance, margin_free) : false);
     }

   AccountMarginMode GetAccountMode()
     {
      return(HasInner() ? m_inner.GetAccountMode() : AM_Netting);
     }

   bool IsConnected()
     {
      return(HasInner() ? m_inner.IsConnected() : false);
     }

   bool IsTradeAllowed()
     {
      return(HasInner() ? m_inner.IsTradeAllowed() : false);
     }

   bool CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required)
     {
      margin_required = 0.0;
      return(HasInner() ? m_inner.CheckMargin(symbol, side, volume, price, margin_required) : false);
     }

   datetime GetServerTime()
     {
      return(HasInner() ? m_inner.GetServerTime() : 0);
     }

   string GetDefaultSymbol()
     {
      return(HasInner() ? m_inner.GetDefaultSymbol() : "");
     }

   Timeframe GetDefaultTimeframe()
     {
      return(HasInner() ? m_inner.GetDefaultTimeframe() : TF_CURRENT);
     }

   ulong GetTickCountMs()
     {
      return(HasInner() ? m_inner.GetTickCountMs() : 0);
     }

   void SleepMs(const uint ms)
     {
      if(HasInner())
         m_inner.SleepMs(ms);
     }

   RetInfo SendOrder(const SendRequest &req, SendResult &out)
     {
      out.Reset();
      if(!HasInner())
        {
         out.ret = RetMake(RC_FATAL, 0, "NO_INNER_ADAPTER");
         return(out.ret);
        }
      return(m_inner.SendOrder(req, out));
     }

   RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp)
     {
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "NO_INNER_ADAPTER"));
      return(m_inner.ModifyPosition(ticket, sl, tp));
     }

   RetInfo ClosePosition(const ulong ticket, const int deviation_pts)
     {
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "NO_INNER_ADAPTER"));
      return(m_inner.ClosePosition(ticket, deviation_pts));
     }

   RetInfo CancelOrder(const ulong ticket)
     {
      if(!HasInner())
         return(RetMake(RC_FATAL, 0, "NO_INNER_ADAPTER"));
      return(m_inner.CancelOrder(ticket));
     }

   int GetOpenPositions(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[])
     {
      ArrayResize(out, 0);
      return(HasInner() ? m_inner.GetOpenPositions(symbol_filter, magic_base, filter_magic, out) : -1);
     }

   int GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[])
     {
      ArrayResize(out, 0);
      return(HasInner() ? m_inner.GetOpenOrders(symbol_filter, magic_base, filter_magic, out) : -1);
     }

   bool GetPositionOpenMagic(const ulong position_id, ulong &magic_out)
     {
      magic_out = 0;
      return(HasInner() ? m_inner.GetPositionOpenMagic(position_id, magic_out) : false);
     }

   bool GetDealInfo(const ulong deal_ticket, DealInfo &out)
     {
      out.Reset();
      return(HasInner() ? m_inner.GetDealInfo(deal_ticket, out) : false);
     }

   string GetAccountIdentity()
     {
      return(HasInner() ? m_inner.GetAccountIdentity() : "");
     }

   void MaintainBroker(const string symbol_filter, const ulong magic_base, const bool filter_magic, const bool suppress_new_tp_mutations)
     {
      if(HasInner())
         m_inner.MaintainBroker(symbol_filter, magic_base, filter_magic, suppress_new_tp_mutations);
     }

   int GetLastErrorCode()
     {
      return(HasInner() ? m_inner.GetLastErrorCode() : 0);
     }

   bool LastReadOk()
     {
      return(HasInner() ? m_inner.LastReadOk() : false);
     }

   void ClearBrokerHalt()
     {
      if(HasInner())
         m_inner.ClearBrokerHalt();
     }
  };

static IPlatformAdapter *g_platform_adapter = NULL;

inline void Platform_SetAdapter(IPlatformAdapter *adapter)
  {
   g_platform_adapter = adapter;
  }

inline void Platform_ClearAdapter()
  {
   g_platform_adapter = NULL;
  }

inline bool Platform_HasAdapter()
  {
   return(g_platform_adapter != NULL && CheckPointer(g_platform_adapter) != POINTER_INVALID);
  }

inline bool Platform_GetSymbolMeta(const string symbol, SymbolMeta &out)
  {
   out.Reset();
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.GetSymbolMeta(symbol, out));
  }

inline void Platform_RefreshDynamicLevels(const string symbol, SymbolMeta &meta)
  {
   if(!Platform_HasAdapter())
      return;
   g_platform_adapter.RefreshDynamicLevels(symbol, meta);
  }

inline bool Platform_GetTick(const string symbol, TickInfo &out)
  {
   out.Reset();
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.GetTick(symbol, out));
  }

inline bool Platform_CopyBars(const string symbol, const Timeframe tf, const int count, Bar &bars[])
  {
   ArrayResize(bars, 0);
   if(!Platform_HasAdapter() || count <= 0)
      return(false);
   return(g_platform_adapter.CopyBars(symbol, tf, count, bars) == count);
  }

inline bool Platform_CopyBarsAtLeast(const string symbol, const Timeframe tf, const int desired, const int min_count, Bar &bars[])
  {
   ArrayResize(bars, 0);
   if(!Platform_HasAdapter() || desired <= 0 || min_count <= 0)
      return(false);
   return(g_platform_adapter.CopyBars(symbol, tf, desired, bars) >= min_count);
  }

inline datetime Platform_GetBarTime(const string symbol, const Timeframe tf, const int shift = 0)
  {
   if(!Platform_HasAdapter())
      return(0);
   return(g_platform_adapter.GetBarTime(symbol, tf, shift));
  }

inline int Platform_GetBarsSince(const string symbol, const Timeframe tf, const datetime from_time, const datetime to_time)
  {
   if(!Platform_HasAdapter())
      return(-1);
   return(g_platform_adapter.GetBarsSince(symbol, tf, from_time, to_time));
  }

inline bool Platform_IsSessionOpen(const string symbol, bool &out_open)
  {
   out_open = false;
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.IsSessionOpen(symbol, out_open));
  }

inline bool Platform_GetAccountInfo(double &equity, double &balance, double &margin_free)
  {
   equity      = 0.0;
   balance     = 0.0;
   margin_free = 0.0;
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.GetAccountInfo(equity, balance, margin_free));
  }

inline AccountMarginMode Platform_GetAccountMode()
  {
   if(!Platform_HasAdapter())
      return(AM_Netting);
   return(g_platform_adapter.GetAccountMode());
  }

inline bool Platform_IsConnected()
  {
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.IsConnected());
  }

inline bool Platform_IsTradeAllowed()
  {
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.IsTradeAllowed());
  }

inline bool Platform_CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required)
  {
   margin_required = 0.0;
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.CheckMargin(symbol, side, volume, price, margin_required));
  }

inline datetime Platform_GetServerTime()
  {
   if(!Platform_HasAdapter())
      return(0);
   return(g_platform_adapter.GetServerTime());
  }

inline string Platform_GetDefaultSymbol()
  {
   if(!Platform_HasAdapter())
      return("");
   return(g_platform_adapter.GetDefaultSymbol());
  }

inline Timeframe Platform_GetDefaultTimeframe()
  {
   if(!Platform_HasAdapter())
      return(TF_CURRENT);
   return(g_platform_adapter.GetDefaultTimeframe());
  }

inline int Platform_GetTimeframeSeconds(const Timeframe tf)
  {
   const Timeframe eff = (tf != TF_CURRENT ? tf : Platform_GetDefaultTimeframe());
   return(TSB::TimeframeSeconds(eff));
  }

inline ulong Platform_GetTickCountMs()
  {
   if(!Platform_HasAdapter())
      return(0);
   return(g_platform_adapter.GetTickCountMs());
  }

inline void Platform_SleepMs(const uint ms)
  {
   if(!Platform_HasAdapter())
      return;
   g_platform_adapter.SleepMs(ms);
  }

inline RetInfo Platform_SendOrder(const SendRequest &req, SendResult &out)
  {
   out.Reset();
   if(!Platform_HasAdapter())
     {
      out.ret = RetMake(RC_FATAL, 0, "NO_PLATFORM_ADAPTER");
      return(out.ret);
     }
   return(g_platform_adapter.SendOrder(req, out));
  }

inline RetInfo Platform_ModifyPosition(const ulong ticket, const double sl, const double tp)
  {
   if(!Platform_HasAdapter())
      return(RetMake(RC_FATAL, 0, "NO_PLATFORM_ADAPTER"));
   return(g_platform_adapter.ModifyPosition(ticket, sl, tp));
  }

inline RetInfo Platform_ClosePosition(const ulong ticket, const int deviation_pts)
  {
   if(!Platform_HasAdapter())
      return(RetMake(RC_FATAL, 0, "NO_PLATFORM_ADAPTER"));
   return(g_platform_adapter.ClosePosition(ticket, deviation_pts));
  }

inline RetInfo Platform_CancelOrder(const ulong ticket)
  {
   if(!Platform_HasAdapter())
      return(RetMake(RC_FATAL, 0, "NO_PLATFORM_ADAPTER"));
   return(g_platform_adapter.CancelOrder(ticket));
  }

inline int Platform_GetOpenPositions(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[])
  {
   ArrayResize(out, 0);
   if(!Platform_HasAdapter())
      return(-1);
   return(g_platform_adapter.GetOpenPositions(symbol_filter, magic_base, filter_magic, out));
  }

inline bool Platform_GetOpenPositionsChecked(const string symbol_filter, const ulong magic_base, const bool filter_magic, PositionInfo &out[], int &count_out)
  {
   count_out = 0;
   ArrayResize(out, 0);
   if(!Platform_HasAdapter())
      return(false);
   const int n = g_platform_adapter.GetOpenPositions(symbol_filter, magic_base, filter_magic, out);
   if(n < 0 || n > ArraySize(out) || !g_platform_adapter.LastReadOk())
     {
      ArrayResize(out, 0);
      return(false);
     }
   count_out = n;
   return(true);
  }

inline int Platform_GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[])
  {
   ArrayResize(out, 0);
   if(!Platform_HasAdapter())
      return(-1);
   return(g_platform_adapter.GetOpenOrders(symbol_filter, magic_base, filter_magic, out));
  }

inline bool Platform_GetOpenOrdersChecked(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[], int &count_out)
  {
   count_out = 0;
   ArrayResize(out, 0);
   if(!Platform_HasAdapter())
      return(false);
   const int n = g_platform_adapter.GetOpenOrders(symbol_filter, magic_base, filter_magic, out);
   if(n < 0 || n > ArraySize(out) || !g_platform_adapter.LastReadOk())
     {
      ArrayResize(out, 0);
      return(false);
     }
   count_out = n;
   return(true);
  }

inline bool Platform_GetPositionOpenMagic(const ulong position_id, ulong &magic_out)
  {
   magic_out = 0;
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.GetPositionOpenMagic(position_id, magic_out));
  }

inline bool Platform_GetDealInfo(const ulong deal_ticket, DealInfo &out)
  {
   out.Reset();
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.GetDealInfo(deal_ticket, out));
  }

inline int Platform_GetLastErrorCode()
  {
   if(!Platform_HasAdapter())
      return(0);
   return(g_platform_adapter.GetLastErrorCode());
  }

inline string Platform_GetAccountIdentity()
  {
   if(!Platform_HasAdapter())
      return("");
   return(g_platform_adapter.GetAccountIdentity());
  }

inline void Platform_MaintainBroker(const string symbol_filter, const ulong magic_base, const bool filter_magic, const bool suppress_new_tp_mutations)
  {
   if(!Platform_HasAdapter())
      return;
   g_platform_adapter.MaintainBroker(symbol_filter, magic_base, filter_magic, suppress_new_tp_mutations);
  }

inline bool Platform_LastReadOk()
  {
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.LastReadOk());
  }

inline void Platform_ClearBrokerHalt()
  {
   if(!Platform_HasAdapter())
      return;
   g_platform_adapter.ClearBrokerHalt();
  }

#endif // PLATFORM_CONTRACT_MQH
