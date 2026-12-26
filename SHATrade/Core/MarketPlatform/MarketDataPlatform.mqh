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
static bool               g_cycle_cache_active    = false;
static string             g_bar_cache_sym         = "";
static Timeframe          g_bar_cache_tf          = TF_CURRENT;
static datetime           g_bar_cache_bar0_time   = 0;
static bool               g_bar_cache_cycle_fresh = false;
static Bar                g_bar_cache_bars[];
static Bar                g_live_bar_buf[];
static bool               g_cycle_mode_valid      = false;
static AccountMarginMode  g_cycle_mode            = AM_Netting;
static bool               g_cycle_bar0_valid      = false;
static string             g_cycle_bar0_sym        = "";
static Timeframe          g_cycle_bar0_tf         = TF_CURRENT;
static datetime           g_cycle_bar0_time       = 0;

// Precomputed schedule bounds (populated once per Market_Configure).
static int                g_sched_start_m         = 0;
static int                g_sched_end_m           = 1440;
static bool               g_sched_full_day        = true;
static int                g_sched_brk_start_m     = 0;
static int                g_sched_brk_end_m       = 0;
static int                g_sched_cutoff_m        = 0;
static int                g_sched_cutoff_end_m    = 1440;
static bool               g_sched_cutoff_valid    = true;
static int                g_sched_fri_m           = -1;

inline bool Market_InMinuteRange(const int mod_min, const int start_m, const int end_m)
  {
   if(start_m <= 0 && end_m >= 1440)
      return(true);
   if(start_m == end_m)
      return(false);
   if(start_m < end_m)
      return(mod_min >= start_m && mod_min < end_m);
   // Overnight wrap-around window (e.g., 17:00 -> 15:45 or 22:00 -> 06:00).
   return(mod_min >= start_m || mod_min < end_m);
  }

inline void Market_BeginCycleCache()
  {
   g_cycle_cache_active    = true;
   g_bar_cache_cycle_fresh = false;
   g_cycle_mode_valid      = false;
   g_cycle_bar0_valid      = false;
   g_cycle_bar0_sym        = "";
   g_cycle_bar0_tf         = TF_CURRENT;
   g_cycle_bar0_time       = 0;
  }

inline void Market_EndCycleCache()
  {
   g_cycle_cache_active    = false;
   g_bar_cache_cycle_fresh = false;
   g_cycle_mode_valid      = false;
   g_cycle_bar0_valid      = false;
   g_cycle_bar0_sym        = "";
   g_cycle_bar0_tf         = TF_CURRENT;
   g_cycle_bar0_time       = 0;
  }

inline void Market_ResolveScheduleBounds(const MarketConfig &cfg,
                                         int &start_m,
                                         int &end_m,
                                         bool &full_day,
                                         int &brk_start_m,
                                         int &brk_end_m,
                                         int &cutoff_m,
                                         int &cutoff_end_m)
  {
   start_m      = (int)TSB::Clamp((double)cfg.session_start_min, 0.0, 1439.0);
   end_m        = (cfg.session_end_min >= 1440 ? 1440 : (int)TSB::Clamp((double)cfg.session_end_min, 0.0, 1439.0));
   full_day     = (!cfg.use_session_filter || (start_m <= 0 && end_m >= 1440));
   brk_start_m  = (int)TSB::Clamp((double)cfg.daily_break_start_min, 0.0, 1439.0);
   brk_end_m    = (cfg.daily_break_end_min >= 1440 ? 1440 : (int)TSB::Clamp((double)cfg.daily_break_end_min, 0.0, 1439.0));
   cutoff_m     = (int)TSB::Clamp((double)cfg.entry_cutoff_min, 0.0, 1439.0);
   cutoff_end_m = (cfg.use_session_filter ? end_m : 1440);
   if(cfg.use_daily_break)
     {
      if(!cfg.use_session_filter || full_day ||
         (cutoff_m != cutoff_end_m && Market_InMinuteRange(brk_start_m, cutoff_m, cutoff_end_m)))
         cutoff_end_m = brk_start_m;
     }
  }

inline bool Market_IsCutoffConfigValid(const MarketConfig &cfg)
  {
   if(!cfg.use_entry_cutoff)
      return(true);
   int start_m = 0, end_m = 0, brk_start_m = 0, brk_end_m = 0, cutoff_m = 0, cutoff_end_m = 0;
   bool full_day = false;
   Market_ResolveScheduleBounds(cfg, start_m, end_m, full_day, brk_start_m, brk_end_m, cutoff_m, cutoff_end_m);
   if(cfg.use_daily_break && Market_InMinuteRange(cutoff_m, brk_start_m, brk_end_m))
      return(false);
   if(cutoff_m == cutoff_end_m)
      return(false);
   return(!cfg.use_session_filter || full_day || Market_InMinuteRange(cutoff_m, start_m, cutoff_end_m));
  }

static long g_early_day_keys[];
static int  g_early_mins[];

// Validates and optionally parses CSV of "YYYY-MM-DD=HH:MM" exchange early-close overrides (max 32).
inline bool Market_ParseEarlyCloseDates(const string csv,
                                        long &out_day_keys[],
                                        int &out_mins[],
                                        const bool store = false)
  {
   if(store)
     {
      ArrayResize(out_day_keys, 0);
      ArrayResize(out_mins, 0);
     }
   if(csv == "")
      return(true);
   string parts[];
   const int np = StringSplit(csv, ',', parts);
   int cnt = 0;
   for(int i = 0; i < np; ++i)
     {
      const string raw_tok = parts[i];
      int lo = 0, hi = StringLen(raw_tok) - 1;
      while(lo <= hi && StringGetCharacter(raw_tok, lo) == ' ')
         lo++;
      while(hi >= lo && StringGetCharacter(raw_tok, hi) == ' ')
         hi--;
      if(lo > hi)
         continue;
      const string tok = StringSubstr(raw_tok, lo, hi - lo + 1);
      const int eq = StringFind(tok, "=");
      if(eq != 10)
         return(false);
      const string d = StringSubstr(tok, 0, 10);
      const string t = StringSubstr(tok, 11);
      if(StringGetCharacter(d, 4) != '-' || StringGetCharacter(d, 7) != '-' ||
         !Market_IsAllDigits(StringSubstr(d, 0, 4)) ||
         !Market_IsAllDigits(StringSubstr(d, 5, 2)) ||
         !Market_IsAllDigits(StringSubstr(d, 8, 2)))
         return(false);
      const int yr = (int)StringToInteger(StringSubstr(d, 0, 4));
      const int mo = (int)StringToInteger(StringSubstr(d, 5, 2));
      const int da = (int)StringToInteger(StringSubstr(d, 8, 2));
      if(yr < 1970 || yr > 2100 || mo < 1 || mo > 12 || da < 1 || da > 31)
         return(false);
      const int m = Market_ParseHHMM(t, -1);
      if(m < 0 || cnt >= 32)
         return(false);
      if(store)
        {
         const long y   = (long)yr - (mo <= 2 ? 1 : 0);
         const long era = (y >= 0 ? y : y - 399) / 400;
         const long yoe = y - era * 400;
         const long doy = (153 * (mo + (mo > 2 ? -3 : 9)) + 2) / 5 + da - 1;
         const long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
         ArrayResize(out_day_keys, cnt + 1);
         ArrayResize(out_mins, cnt + 1);
         out_day_keys[cnt] = era * 146097 + doe - 719468;
         out_mins[cnt]     = m;
        }
      cnt++;
     }
   return(true);
  }

inline bool Market_AreEarlyCloseDatesValid(const string csv)
  {
   long dummy_k[];
   int  dummy_m[];
   return(Market_ParseEarlyCloseDates(csv, dummy_k, dummy_m, false));
  }

inline void Market_Configure(const MarketConfig &cfg)
  {
   g_market_cfg = cfg;
   Market_ResolveScheduleBounds(cfg, g_sched_start_m, g_sched_end_m, g_sched_full_day,
                                g_sched_brk_start_m, g_sched_brk_end_m, g_sched_cutoff_m, g_sched_cutoff_end_m);
   g_sched_cutoff_valid = Market_IsCutoffConfigValid(cfg);
   g_sched_fri_m        = (cfg.friday_flatten_min >= 0 ? (int)TSB::Clamp((double)cfg.friday_flatten_min, 0.0, 1439.0) : -1);
   Market_ParseEarlyCloseDates(cfg.early_close_dates, g_early_day_keys, g_early_mins, true);
  }

inline void Market_ClearCache()
  {
   ArrayResize(g_market_cache, 0);
   ArrayResize(g_session_cache, 0);
   g_bar_cache_sym       = "";
   g_bar_cache_tf        = TF_CURRENT;
   g_bar_cache_bar0_time = 0;
   ArrayResize(g_bar_cache_bars, 0);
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
   if(!TSB::IsFinite(fresh.point) || fresh.point <= 0.0 ||
      !TSB::IsFinite(fresh.lot_step) || fresh.lot_step <= 0.0 ||
      !TSB::IsFinite(fresh.min_lot) || fresh.min_lot <= 0.0 ||
      !TSB::IsFinite(fresh.max_lot) || (fresh.max_lot > 0.0 && (fresh.max_lot + 1e-12) < fresh.min_lot) ||
      !TSB::IsFinite(fresh.tick_size) || fresh.tick_size < 0.0 ||
      !TSB::IsFinite(fresh.tick_value) || fresh.tick_value < 0.0)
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

inline bool Market_GetBrokerSessionOpen(const string symbol, const datetime now, bool &out_known)
  {
   out_known = true;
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
     {
      // Exits stay fail-open (unknown != broker_closed), while entries gate on broker_session_known.
      out_known = false;
      return(true);
     }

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

inline datetime Market_AdjustedTime(const datetime now)
  {
   if(now <= 0)
      return(0);
   return((datetime)((long)now + (long)g_market_cfg.session_tz_offset_min * 60));
  }

inline int Market_MinuteOfDay(const datetime ts)
  {
   if(ts <= 0)
      return(0);
   long sod = (long)ts % 86400;
   if(sod < 0)
      sod += 86400;
   return((int)(sod / 60));
  }

inline void Market_EvalSchedule(const datetime now,
                                const bool broker_open,
                                bool &out_session_open,
                                bool &out_entry_open,
                                bool &out_flatten_active)
  {
   if(now <= 0)
     {
      out_session_open   = broker_open;
      out_entry_open     = broker_open;
      out_flatten_active = false;
      return;
     }
   const datetime adj     = Market_AdjustedTime(now);
   const int      mod_min = Market_MinuteOfDay(adj);
   const int      dow     = (adj > 0 ? TSB::DayOfWeek(adj) : -1);
   const bool     in_custom = (!g_market_cfg.use_session_filter ||
                               Market_InMinuteRange(mod_min, g_sched_start_m, g_sched_end_m));
   const bool     in_break  = (g_market_cfg.use_daily_break &&
                               Market_InMinuteRange(mod_min, g_sched_brk_start_m, g_sched_brk_end_m));
   out_session_open         = (broker_open && in_custom && !in_break);
   out_entry_open           = out_session_open;
   out_flatten_active       = false;

   if(out_session_open && g_market_cfg.use_entry_cutoff &&
      g_sched_cutoff_valid && g_sched_cutoff_m != g_sched_cutoff_end_m &&
      Market_InMinuteRange(mod_min, g_sched_cutoff_m, g_sched_cutoff_end_m))
      out_entry_open = false;

   bool in_fri_window = false;
   if(g_sched_fri_m >= 0 && now > 0 && dow == 5 && mod_min >= g_sched_fri_m)
     {
      in_fri_window    = true;
      out_entry_open   = false;
      out_session_open = false;
     }

   bool in_early_close = false;
   const int n_ec = ArraySize(g_early_day_keys);
   if(n_ec > 0 && adj > 0)
     {
      const long cur_dk = TSB::DayKey(adj);
      for(int ec = 0; ec < n_ec; ++ec)
        {
         if(g_early_day_keys[ec] == cur_dk)
           {
            const int ec_m   = g_early_mins[ec];
            const int ec_cut = (ec_m >= 15 ? (ec_m - 15) : 0);
            const int ec_end = (dow != 5 && g_market_cfg.use_session_filter &&
                                g_sched_start_m > g_sched_end_m && ec_m < g_sched_start_m)
                               ? g_sched_start_m : 1440;
            if(mod_min >= ec_cut && mod_min < ec_end)
               out_entry_open = false;
            if(mod_min >= ec_m && mod_min < ec_end)
              {
               in_early_close   = true;
               out_session_open = false;
               out_entry_open   = false;
              }
            break;
           }
        }
     }

   if(g_market_cfg.flatten_friday_only)
     {
      if(g_sched_fri_m >= 0)
         out_flatten_active = (in_fri_window || in_early_close);
      else if(g_market_cfg.use_session_filter)
         out_flatten_active = (in_early_close || (dow == 5 && !in_custom && (g_sched_start_m >= g_sched_end_m || mod_min >= g_sched_end_m)));
      else
         out_flatten_active = in_early_close;
     }
   else
     {
      out_flatten_active = (!in_custom || in_break || in_fri_window || in_early_close);
     }
  }

inline void Market_EvalExpiry(const SymbolMeta &meta,
                              const datetime now,
                              bool &out_expiring,
                              bool &out_flatten)
  {
   out_expiring = false;
   out_flatten  = false;
   if(meta.expiration_time <= 0 || now <= 0)
      return;

   const long secs_left = (long)meta.expiration_time - (long)now;
   if(g_market_cfg.expiry_block_days > 0 && secs_left <= (long)g_market_cfg.expiry_block_days * 86400)
      out_expiring = true;
   if(g_market_cfg.expiry_flatten_hours > 0 && secs_left <= (long)g_market_cfg.expiry_flatten_hours * 3600)
     {
      out_flatten  = true;
      out_expiring = true;
     }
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
   out.broker_session_open = Market_GetBrokerSessionOpen(symbol, server_now, out.broker_session_known);
   Market_EvalSchedule(server_now, out.broker_session_open,
                       out.session_open, out.entry_window_open, out.flatten_window_active);
   Market_EvalExpiry(out.meta, server_now, out.contract_expiring, out.expiry_flatten_active);

   TickInfo tick;
   if(!Platform_GetTick(symbol, tick))
     {
      out.latency_ms = tick.latency_ms;
      out.time       = server_now;
      return(false);
     }

   const double dist_unit = TSB::DistanceUnit(out.meta, g_market_cfg.distance_unit);
   out.time         = (tick.time > 0 ? tick.time : server_now);
   out.bid          = tick.bid;
   out.ask          = tick.ask;
   out.last         = tick.last;
   out.latency_ms   = tick.latency_ms;
   const bool finite_quote = (TSB::IsFinite(tick.bid) && TSB::IsFinite(tick.ask));
   out.spread_pts   = (finite_quote && TSB::IsFinite(out.meta.point) && out.meta.point > 0.0
                       ? TSB::PriceToPoints(tick.bid, tick.ask, out.meta.point) : 0.0);
   out.spread_units = (finite_quote && TSB::IsFinite(dist_unit) && dist_unit > 0.0
                       ? ((tick.ask - tick.bid) / dist_unit) : out.spread_pts);

   bool stale = false;
   if(g_market_cfg.max_stale_sec > 0 && server_now > 0)
     {
      if(tick.time <= 0)
        {
         stale = true;
        }
      else
        {
         const long age = (long)server_now - (long)tick.time;
         if(age > (long)g_market_cfg.max_stale_sec || age < -(long)g_market_cfg.max_stale_sec)
            stale = true;
        }
     }

   out.data_valid = (tick.valid && finite_quote && TSB::IsFinite(out.meta.point) &&
                     tick.bid > 0.0 && tick.ask >= tick.bid && out.meta.point > 0.0 && !stale);
   return(true);
  }

inline datetime Market_BarTime(const string symbol,
                               const Timeframe tf,
                               const int shift = 0)
  {
   if(shift == 0 && g_cycle_cache_active)
     {
      if(g_cycle_bar0_valid && g_cycle_bar0_sym == symbol && g_cycle_bar0_tf == tf)
         return(g_cycle_bar0_time);
      const datetime t = Platform_GetBarTime(symbol, tf, 0);
      if(t > 0)
        {
         g_cycle_bar0_valid = true;
         g_cycle_bar0_sym   = symbol;
         g_cycle_bar0_tf    = tf;
         g_cycle_bar0_time  = t;
        }
      return(t);
     }
   return(Platform_GetBarTime(symbol, tf, shift));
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
      g_bar_cache_cycle_fresh &&
      g_bar_cache_sym == symbol &&
      g_bar_cache_tf == tf &&
      ArraySize(g_bar_cache_bars) >= bars_count)
     {
      ArrayResize(out, bars_count);
      for(int i = 0; i < bars_count; ++i)
         out[i] = g_bar_cache_bars[i];
      return(true);
     }

   // Cross-tick same-bar fast path: refresh only the live forming bar when bar0 timestamp is unchanged.
   const datetime cur_bar0 = Market_BarTime(symbol, tf, 0);
   if(cur_bar0 > 0 &&
      g_bar_cache_sym == symbol &&
      g_bar_cache_tf == tf &&
      g_bar_cache_bar0_time == cur_bar0 &&
      ArraySize(g_bar_cache_bars) >= bars_count)
     {
      if(Platform_CopyBars(symbol, tf, 1, g_live_bar_buf) && ArraySize(g_live_bar_buf) >= 1 && g_live_bar_buf[0].time == cur_bar0)
        {
         g_bar_cache_bars[0]     = g_live_bar_buf[0];
         g_bar_cache_cycle_fresh = g_cycle_cache_active;
         ArrayResize(out, bars_count);
         for(int i = 0; i < bars_count; ++i)
            out[i] = g_bar_cache_bars[i];
         return(true);
        }
     }

   const int prev_sz = ArraySize(g_bar_cache_bars);
   if(g_bar_cache_sym == symbol && g_bar_cache_tf == tf && prev_sz > bars_count)
     {
      if(Platform_CopyBars(symbol, tf, prev_sz, g_bar_cache_bars) && ArraySize(g_bar_cache_bars) >= bars_count)
        {
         g_bar_cache_bar0_time = g_bar_cache_bars[0].time;
         if(g_cycle_cache_active && g_bar_cache_bars[0].time > 0)
           {
            g_cycle_bar0_valid = true;
            g_cycle_bar0_sym   = symbol;
            g_cycle_bar0_tf    = tf;
            g_cycle_bar0_time  = g_bar_cache_bars[0].time;
           }
         g_bar_cache_cycle_fresh = g_cycle_cache_active;
         ArrayResize(out, bars_count);
         for(int i = 0; i < bars_count; ++i)
            out[i] = g_bar_cache_bars[i];
         return(true);
        }
     }

   if(!Platform_CopyBars(symbol, tf, bars_count, out))
      return(false);

   const int copied = ArraySize(out);
   if(copied > 0)
     {
      g_bar_cache_sym       = symbol;
      g_bar_cache_tf        = tf;
      g_bar_cache_bar0_time = out[0].time;
      ArrayResize(g_bar_cache_bars, copied);
      for(int i = 0; i < copied; ++i)
         g_bar_cache_bars[i] = out[i];
      if(g_cycle_cache_active && out[0].time > 0)
        {
         g_cycle_bar0_valid = true;
         g_cycle_bar0_sym   = symbol;
         g_cycle_bar0_tf    = tf;
         g_cycle_bar0_time  = out[0].time;
        }
      g_bar_cache_cycle_fresh = g_cycle_cache_active;
     }
   return(true);
  }

inline int Market_PeriodSeconds(const Timeframe tf)
  {
   return(Platform_GetTimeframeSeconds(tf));
  }

inline int Market_BarsSince(const string symbol,
                            const Timeframe tf,
                            const datetime from_time,
                            const datetime to_time)
  {
   return(Platform_GetBarsSince(symbol, tf, from_time, to_time));
  }

#endif // MARKETDATAPLATFORM_MQH
