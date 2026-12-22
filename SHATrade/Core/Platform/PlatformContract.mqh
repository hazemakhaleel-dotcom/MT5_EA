//+------------------------------------------------------------------+
//| PlatformContract.mqh                                             |
//| Swappable platform port interface (IPlatformAdapter) & facade    |
//+------------------------------------------------------------------+
#ifndef PLATFORM_CONTRACT_MQH
#define PLATFORM_CONTRACT_MQH

#include "Platform.types.mqh"
#include "../Shared/TSB.util.mqh"

// Bucket 1 -> Bucket 2 port: every platform adapter (MT5, NinjaTrader, mock, etc.) implements this.
interface IPlatformAdapter
  {
   bool              GetSymbolMeta(const string symbol, SymbolMeta &out);
   void              RefreshDynamicLevels(const string symbol, SymbolMeta &meta);
   bool              GetTick(const string symbol, TickInfo &out);
   bool              CopyBars(const string symbol, const Timeframe tf, const int count, Bar &bars[]);
   bool              CopyBarsAtLeast(const string symbol, const Timeframe tf, const int desired, const int min_count, Bar &bars[]);
   datetime          GetBarTime(const string symbol, const Timeframe tf, const int shift);
   int               GetBarsSince(const string symbol, const Timeframe tf, const datetime from_time, const datetime to_time);
   bool              GetSpread(const string symbol, double &out_points);
   bool              IsSessionOpen(const string symbol, bool &out_open);
   bool              GetAccountInfo(double &equity, double &balance, double &margin_free);
   AccountMarginMode GetAccountMode();
   bool              IsConnected();
   bool              IsTradeAllowed();
   bool              CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required);
   datetime          GetServerTime();
   int               GetTimeframeSeconds(const Timeframe tf);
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
   bool              GetDealInfo(const ulong deal_ticket, DealInfo &out);
   int               GetLastErrorCode();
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
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.CopyBars(symbol, tf, count, bars));
  }

inline bool Platform_CopyBarsAtLeast(const string symbol, const Timeframe tf, const int desired, const int min_count, Bar &bars[])
  {
   ArrayResize(bars, 0);
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.CopyBarsAtLeast(symbol, tf, desired, min_count, bars));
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

inline bool Platform_GetSpread(const string symbol, double &out_points)
  {
   out_points = 0.0;
   if(!Platform_HasAdapter())
      return(false);
   return(g_platform_adapter.GetSpread(symbol, out_points));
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

inline int Platform_GetTimeframeSeconds(const Timeframe tf)
  {
   if(!Platform_HasAdapter())
      return(TSB::TimeframeSeconds(tf));
   return(g_platform_adapter.GetTimeframeSeconds(tf));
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
      return(0);
   return(g_platform_adapter.GetOpenPositions(symbol_filter, magic_base, filter_magic, out));
  }

inline int Platform_GetOpenOrders(const string symbol_filter, const ulong magic_base, const bool filter_magic, OrderInfo &out[])
  {
   ArrayResize(out, 0);
   if(!Platform_HasAdapter())
      return(0);
   return(g_platform_adapter.GetOpenOrders(symbol_filter, magic_base, filter_magic, out));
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

#endif // PLATFORM_CONTRACT_MQH
