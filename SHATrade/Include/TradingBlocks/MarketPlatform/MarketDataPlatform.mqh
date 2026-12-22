//+------------------------------------------------------------------+
//| MarketDataPlatform.mqh                                           |
//| Adapter-backed cached SymbolMeta, atomic Tick, and rates gateway |
//+------------------------------------------------------------------+
#ifndef MARKETDATAPLATFORM_MQH
#define MARKETDATAPLATFORM_MQH

#include "Market.types.mqh"
#include "Market.inputs.mqh"
#include "../Adapter/AdapterMQL5.mqh"
#include "../Shared/TSB.math.mqh"

struct MarketMetaEntry
  {
   string     symbol;
   SymbolMeta meta;
   datetime   fetched_at;

   MarketMetaEntry()
     : symbol(""),
       meta(),
       fetched_at(0)
     {
     }
  };

static MarketMetaEntry g_market_cache[];

inline void Market_ClearCache()
  {
   ArrayResize(g_market_cache, 0);
  }

inline bool Market_GetCachedMeta(const string symbol, const datetime now, SymbolMeta &out)
  {
   const int ttl = (INP_MarketMetaCacheSec > 0 ? INP_MarketMetaCacheSec : 0);
   const int n = ArraySize(g_market_cache);
   int idx = -1;

   for(int i = 0; i < n; ++i)
     {
      if(g_market_cache[i].symbol == symbol)
        {
         idx = i;
         break;
        }
     }

   if(idx >= 0 && ttl > 0 && now > 0 && g_market_cache[idx].fetched_at > 0 &&
      ((long)now - (long)g_market_cache[idx].fetched_at) < ttl &&
      g_market_cache[idx].meta.point > 0.0 &&
      g_market_cache[idx].meta.lot_step > 0.0 &&
      g_market_cache[idx].meta.min_lot > 0.0)
     {
      out = g_market_cache[idx].meta;
      return(true);
     }

   SymbolMeta fresh;
   if(!Adapter_SymbolMeta(symbol, fresh))
      return(false);

   if(idx < 0)
     {
      idx = n;
      ArrayResize(g_market_cache, n + 1);
     }
   g_market_cache[idx].symbol     = symbol;
   g_market_cache[idx].meta       = fresh;
   g_market_cache[idx].fetched_at = now;
   out = fresh;
   return(true);
  }

inline bool Market_InCustomSessionWindow(const datetime now)
  {
   if(!INP_MarketUseSessionFilter)
      return(true);
   if(now <= 0)
      return(true);

   const int start_h = (int)TSB::Clamp((double)INP_MarketSessionStartHour, 0.0, 23.0);
   const int end_h   = (int)TSB::Clamp((double)INP_MarketSessionEndHour, 0.0, 24.0);
   if(start_h <= 0 && end_h >= 24)
      return(true);
   if(start_h == end_h)
      return(false);

   const int hour = (int)(((long)now % 86400) / 3600);
   if(start_h < end_h)
      return(hour >= start_h && hour < end_h);

   // Overnight window (e.g., 22 -> 6).
   return(hour >= start_h || hour < end_h);
  }

inline bool Market_InitSymbol(const string symbol, const ENUM_TIMEFRAMES tf)
  {
   const datetime now = Adapter_TradeServerTime();
   SymbolMeta meta;
   if(!Market_GetCachedMeta(symbol, now, meta))
      return(false);

   MqlRates rates[];
   const int preload = (INP_MarketDefaultBars > 0 ? INP_MarketDefaultBars : 100);
   return(Adapter_CopyRates(symbol, tf, preload, rates));
  }

inline bool Market_Snapshot(const string symbol, MarketSnapshot &out)
  {
   out = MarketSnapshot();
   out.symbol = symbol;

   const datetime server_now = Adapter_TradeServerTime();
   if(!Market_GetCachedMeta(symbol, server_now, out.meta))
      return(false);
   Adapter_RefreshDynamicLevels(symbol, out.meta);

   TickInfo tick;
   if(!Adapter_Tick(symbol, tick))
     {
      out.latency_ms = tick.latency_ms;
      out.time       = server_now;
      return(false);
     }

   out.time         = (tick.time > 0 ? tick.time : server_now);
   out.bid          = tick.bid;
   out.ask          = tick.ask;
   out.latency_ms   = tick.latency_ms;
   out.spread_pts   = TSB::PriceToPoints(tick.bid, tick.ask, out.meta.point);
   out.account_mode = Adapter_AccountMode();

   bool broker_open = false;
   Adapter_SessionOpen(symbol, broker_open);
   out.session_open = (broker_open && Market_InCustomSessionWindow(server_now));

   bool stale = false;
   if(INP_MarketMaxStaleSec > 0 && server_now > 0 && tick.time > 0)
     {
      const long age = (long)server_now - (long)tick.time;
      if(age > (long)INP_MarketMaxStaleSec)
         stale = true;
     }

   out.data_valid = (tick.valid && out.meta.point > 0.0 && !stale);
   return(true);
  }

inline bool Market_GetRates(const string symbol,
                            const ENUM_TIMEFRAMES tf,
                            const int bars,
                            MqlRates &out[])
  {
   return(Adapter_CopyRates(symbol, tf, bars, out));
  }

#endif // MARKETDATAPLATFORM_MQH
