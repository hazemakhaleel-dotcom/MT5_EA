//+------------------------------------------------------------------+
//| MarketDataPlatform.mqh                                           |
//| Port-backed cached SymbolMeta, session cache, atomic Snapshot    |
//+------------------------------------------------------------------+
#ifndef MARKETDATAPLATFORM_MQH
#define MARKETDATAPLATFORM_MQH

#include "Market.types.mqh"
#include "../Platform/PlatformContract.mqh"
#include "../Shared/TSB.math.mqh"

struct MarketMetaEntry
  {
   string     symbol;
   SymbolMeta meta;
   datetime   fetched_at;

   MarketMetaEntry()
     {
      Reset();
     }

   void Reset()
     {
      symbol     = "";
      meta.Reset();
      fetched_at = 0;
     }
  };

struct MarketSessionEntry
  {
   string symbol;
   long   minute_key;
   bool   broker_open;

   MarketSessionEntry()
     {
      Reset();
     }

   void Reset()
     {
      symbol      = "";
      minute_key  = -1;
      broker_open = false;
     }
  };

static MarketConfig       g_market_cfg;
static MarketMetaEntry    g_market_cache[];
static MarketSessionEntry g_session_cache[];
static bool               g_cycle_cache_active = false;
static string             g_bar_cache_sym      = "";
static Timeframe          g_bar_cache_tf       = TF_CURRENT;
static Bar                g_bar_cache_bars[];
static bool               g_cycle_mode_valid   = false;
static AccountMarginMode  g_cycle_mode         = AM_Netting;

inline void Market_BeginCycleCache()
  {
   g_cycle_cache_active = true;
   g_bar_cache_sym      = "";
   g_bar_cache_tf       = TF_CURRENT;
   ArrayResize(g_bar_cache_bars, 0);
   g_cycle_mode_valid   = false;
  }

inline void Market_EndCycleCache()
  {
   g_cycle_cache_active = false;
   g_bar_cache_sym      = "";
   g_bar_cache_tf       = TF_CURRENT;
   ArrayResize(g_bar_cache_bars, 0);
   g_cycle_mode_valid   = false;
  }

inline void Market_Configure(const MarketConfig &cfg)
  {
   g_market_cfg = cfg;
  }

inline void Market_ClearCache()
  {
   ArrayResize(g_market_cache, 0);
   ArrayResize(g_session_cache, 0);
   Market_EndCycleCache();
  }

inline bool Market_GetCachedMeta(const string symbol, const datetime now, SymbolMeta &out)
  {
   const int ttl = (g_market_cfg.meta_cache_sec > 0 ? g_market_cfg.meta_cache_sec : 0);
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

   if(idx >= 0 && ttl > 0 && now > 0 && g_market_cache[idx].fetched_at > 0)
     {
      const long age = (long)now - (long)g_market_cache[idx].fetched_at;
      if(age >= 0 && age < ttl &&
         g_market_cache[idx].meta.point > 0.0 &&
         g_market_cache[idx].meta.lot_step > 0.0 &&
         g_market_cache[idx].meta.min_lot > 0.0)
        {
         out = g_market_cache[idx].meta;
         return(true);
        }
     }

   SymbolMeta fresh;
   if(!Platform_GetSymbolMeta(symbol, fresh))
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

inline bool Market_GetBrokerSessionOpen(const string symbol, const datetime now)
  {
   const long minute_key = (now > 0 ? ((long)now / 60) : -1);
   const int n = ArraySize(g_session_cache);
   int idx = -1;

   for(int i = 0; i < n; ++i)
     {
      if(g_session_cache[i].symbol == symbol)
        {
         idx = i;
         break;
        }
     }

   if(idx >= 0 && minute_key >= 0 && g_session_cache[idx].minute_key == minute_key)
      return(g_session_cache[idx].broker_open);

   bool broker_open = false;
   if(!Platform_IsSessionOpen(symbol, broker_open))
      return(false);

   if(idx < 0)
     {
      idx = n;
      ArrayResize(g_session_cache, n + 1);
      g_session_cache[idx].Reset();
      g_session_cache[idx].symbol = symbol;
     }
   g_session_cache[idx].minute_key  = minute_key;
   g_session_cache[idx].broker_open = broker_open;
   return(broker_open);
  }

inline bool Market_InCustomSessionWindow(const datetime now)
  {
   if(!g_market_cfg.use_session_filter)
      return(true);
   if(now <= 0)
      return(true);

   const int start_h = (int)TSB::Clamp((double)g_market_cfg.session_start_hour, 0.0, 23.0);
   const int end_h   = (int)TSB::Clamp((double)g_market_cfg.session_end_hour, 0.0, 24.0);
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

inline bool Market_InitSymbol(const string symbol, const Timeframe tf)
  {
   const datetime now = Platform_GetServerTime();
   SymbolMeta meta;
   if(!Market_GetCachedMeta(symbol, now, meta))
      return(false);

   Bar bars[];
   const int preload = (g_market_cfg.default_bars > 0 ? g_market_cfg.default_bars : 100);
   const int min_ok  = (preload < 10 ? preload : 10);
   return(Platform_CopyBarsAtLeast(symbol, tf, preload, min_ok, bars));
  }

inline bool Market_Snapshot(const string symbol, MarketSnapshot &out, const datetime now_override = 0)
  {
   out.Reset();
   out.symbol = symbol;

   const datetime server_now = (now_override > 0 ? now_override : Platform_GetServerTime());
   if(!Market_GetCachedMeta(symbol, server_now, out.meta))
      return(false);
   Platform_RefreshDynamicLevels(symbol, out.meta);

   TickInfo tick;
   if(!Platform_GetTick(symbol, tick))
     {
      out.latency_ms = tick.latency_ms;
      out.time       = server_now;
      return(false);
     }

   out.time       = (tick.time > 0 ? tick.time : server_now);
   out.bid        = tick.bid;
   out.ask        = tick.ask;
   out.latency_ms = tick.latency_ms;
   out.spread_pts = TSB::PriceToPoints(tick.bid, tick.ask, out.meta.point);
   if(g_cycle_cache_active && g_cycle_mode_valid)
     {
      out.account_mode = g_cycle_mode;
     }
   else
     {
      out.account_mode = Platform_GetAccountMode();
      if(g_cycle_cache_active)
        {
         g_cycle_mode       = out.account_mode;
         g_cycle_mode_valid = true;
        }
     }
   out.broker_session_open = Market_GetBrokerSessionOpen(symbol, server_now);
   out.session_open        = (out.broker_session_open && Market_InCustomSessionWindow(server_now));

   bool stale = false;
   if(g_market_cfg.max_stale_sec > 0 && server_now > 0 && tick.time > 0)
     {
      const long age = (long)server_now - (long)tick.time;
      if(age > (long)g_market_cfg.max_stale_sec)
         stale = true;
     }

   out.data_valid = (tick.valid && out.meta.point > 0.0 && !stale);
   return(true);
  }

inline bool Market_GetBars(const string symbol,
                           const Timeframe tf,
                           const int bars_count,
                           Bar &out[])
  {
   if(bars_count <= 0)
     {
      ArrayResize(out, 0);
      return(false);
     }

   if(g_cycle_cache_active &&
      g_bar_cache_sym == symbol &&
      g_bar_cache_tf == tf &&
      ArraySize(g_bar_cache_bars) >= bars_count)
     {
      ArrayResize(out, bars_count);
      for(int i = 0; i < bars_count; ++i)
         out[i] = g_bar_cache_bars[i];
      return(true);
     }

   if(!Platform_CopyBars(symbol, tf, bars_count, out))
      return(false);

   if(g_cycle_cache_active)
     {
      const int cur = ArraySize(g_bar_cache_bars);
      if(g_bar_cache_sym != symbol || g_bar_cache_tf != tf || bars_count > cur)
        {
         g_bar_cache_sym = symbol;
         g_bar_cache_tf  = tf;
         ArrayResize(g_bar_cache_bars, bars_count);
         for(int i = 0; i < bars_count; ++i)
            g_bar_cache_bars[i] = out[i];
        }
     }
   return(true);
  }

inline int Market_PeriodSeconds(const Timeframe tf)
  {
   return(Platform_GetTimeframeSeconds(tf));
  }

inline datetime Market_BarTime(const string symbol,
                               const Timeframe tf,
                               const int shift = 0)
  {
   return(Platform_GetBarTime(symbol, tf, shift));
  }

inline int Market_BarsSince(const string symbol,
                            const Timeframe tf,
                            const datetime from_time,
                            const datetime to_time)
  {
   return(Platform_GetBarsSince(symbol, tf, from_time, to_time));
  }

#endif // MARKETDATAPLATFORM_MQH
