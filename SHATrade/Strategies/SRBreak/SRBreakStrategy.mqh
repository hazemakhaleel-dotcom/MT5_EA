//+------------------------------------------------------------------+
//| SRBreakStrategy.mqh                                              |
//| Portable causal multi-touch S/R breakout strategy (S2, H4-base)  |
//+------------------------------------------------------------------+
#ifndef STRATEGY_SRBREAK_STRATEGY_MQH
#define STRATEGY_SRBREAK_STRATEGY_MQH

#include "../../Core/Signals/Signals.types.mqh"
#include "../../Core/MarketPlatform/MarketDataPlatform.mqh"
#include "../../Core/Shared/TSB.math.mqh"
#include "../../Core/Shared/TSB.util.mqh"

struct SRBreakConfig
  {
   bool   enable_entry;
   int    pivot_left;
   int    pivot_right;
   int    atr_period;
   double zone_atr_mult;
   int    max_age_bars;
   int    max_zones;
   int    min_touches;
   double break_buf_atr;
   double min_vol_ratio;
   int    direction_mode;   // 0=Both, 1=Long only, 2=Short only
   double stop_atr_mult;
   double take_atr_mult;
   int    hold_bars;
   bool   once_per_bar;
   ulong  owned_magic;

   SRBreakConfig()
     {
      Reset();
     }

   void Reset()
     {
      enable_entry   = true;
      pivot_left     = 3;
      pivot_right    = 3;
      atr_period     = 14;
      zone_atr_mult  = 0.50;
      max_age_bars   = 150;
      max_zones      = 12;
      min_touches    = 3;
      break_buf_atr  = 0.25;
      min_vol_ratio  = 0.0;
      direction_mode = 0;
      stop_atr_mult  = 2.0;
      take_atr_mult  = 0.0;
      hold_bars      = 12;
      once_per_bar   = true;
      owned_magic    = 0;
     }
  };

struct SRZone
  {
   double px;
   int    touches;
   int    kind;     // +1 = Resistance, -1 = Support
   int    last_t;
   int    broken;   // 0 = active, +1 = broken up, -1 = broken down

   SRZone()
     {
      Reset();
     }

   void Reset()
     {
      px      = 0.0;
      touches = 0;
      kind    = 0;
      last_t  = -1;
      broken  = 0;
     }
  };

// Per-(symbol, tf) closed-bar dedup cache preventing intrabar re-evaluation.
class CSRBreakBarCache
  {
private:
   string    m_syms[];
   Timeframe m_tfs[];
   datetime  m_bars[];
   int       m_next_evict;

   int FindSlot(const string symbol, const Timeframe tf)
     {
      const int n = ArraySize(m_syms);
      for(int i = 0; i < n; ++i)
        {
         if(m_tfs[i] == tf && m_syms[i] == symbol)
            return(i);
        }
      return(-1);
     }

public:
   CSRBreakBarCache() : m_next_evict(0) {}

   bool Has(const string symbol, const Timeframe tf, const datetime bar_time)
     {
      const int idx = FindSlot(symbol, tf);
      if(idx < 0)
         return(false);
      return(m_bars[idx] == bar_time);
     }

   void Mark(const string symbol, const Timeframe tf, const datetime bar_time)
     {
      int idx = FindSlot(symbol, tf);
      if(idx < 0)
        {
         const int n = ArraySize(m_syms);
         if(n < 128)
           {
            idx = n;
            ArrayResize(m_syms, idx + 1);
            ArrayResize(m_tfs, idx + 1);
            ArrayResize(m_bars, idx + 1);
           }
         else
           {
            idx = m_next_evict;
            m_next_evict = (m_next_evict + 1) % 128;
           }
         m_syms[idx] = symbol;
         m_tfs[idx]  = tf;
        }
      m_bars[idx] = bar_time;
     }

   void Reset()
     {
      ArrayResize(m_syms, 0);
      ArrayResize(m_tfs, 0);
      ArrayResize(m_bars, 0);
      m_next_evict = 0;
     }
  };

inline bool SRBreak_IsPivotHigh(const double &h[], const int p, const int left, const int right)
  {
   const double v = h[p];
   if(!TSB::IsFinite(v))
      return(false);
   for(int k = p - left; k < p; ++k)
     {
      if(!TSB::IsFinite(h[k]) || v <= h[k])
         return(false);
     }
   for(int k = p + 1; k <= p + right; ++k)
     {
      if(!TSB::IsFinite(h[k]) || v < h[k])
         return(false);
     }
   return(true);
  }

inline bool SRBreak_IsPivotLow(const double &l[], const int p, const int left, const int right)
  {
   const double v = l[p];
   if(!TSB::IsFinite(v))
      return(false);
   for(int k = p - left; k < p; ++k)
     {
      if(!TSB::IsFinite(l[k]) || v >= l[k])
         return(false);
     }
   for(int k = p + 1; k <= p + right; ++k)
     {
      if(!TSB::IsFinite(l[k]) || v > l[k])
         return(false);
     }
   return(true);
  }

inline void SRBreak_RegisterPivot(SRZone &zones[],
                                  int &zcount,
                                  const int max_cap,
                                  const int kind,
                                  const double piv_px,
                                  const double merge_dist,
                                  const int t)
  {
   int match_idx = -1;
   double best_d = merge_dist;
   for(int i = 0; i < zcount; ++i)
     {
      if(zones[i].broken != 0 || zones[i].kind != kind)
         continue;
      const double dist = MathAbs(zones[i].px - piv_px);
      if(dist <= best_d)
        {
         best_d    = dist;
         match_idx = i;
        }
     }
   if(match_idx >= 0)
     {
      zones[match_idx].px      = (0.7 * zones[match_idx].px) + (0.3 * piv_px);
      zones[match_idx].touches = zones[match_idx].touches + 1;
      zones[match_idx].last_t  = t;
      return;
     }
   if(zcount >= max_cap)
     {
      // Drop the weakest/oldest zone before appending when full.
      int drop_idx = 0;
      for(int i = 1; i < zcount; ++i)
        {
         if(zones[i].touches < zones[drop_idx].touches ||
            (zones[i].touches == zones[drop_idx].touches && zones[i].last_t < zones[drop_idx].last_t))
            drop_idx = i;
        }
      for(int i = drop_idx; i < zcount - 1; ++i)
         zones[i] = zones[i + 1];
      zcount--;
     }
   zones[zcount].px      = piv_px;
   zones[zcount].touches = 1;
   zones[zcount].kind    = kind;
   zones[zcount].last_t  = t;
   zones[zcount].broken  = 0;
   zcount++;
  }

// Strictly causal replay over closed bars bars[1]..bars[n-1] (never reads forming bars[0]).
// Matches sr_tl_lib.py add_causal_sr_zones: evaluate bar t BEFORE registering pivot p = t - right.
inline bool SRBreak_EvalSignal(const SRBreakConfig &cfg,
                               const Bar &bars[],
                               EntrySide &side_out,
                               double &atr_out,
                               int &touches_out,
                               double &level_out)
  {
   side_out    = ES_None;
   atr_out     = 0.0;
   touches_out = 0;
   level_out   = 0.0;

   const int n = ArraySize(bars);
   const int left  = MathMax(cfg.pivot_left, 1);
   const int right = MathMax(cfg.pivot_right, 1);
   const int atr_p = MathMax(cfg.atr_period, 1);
   const int m     = n - 1;  // count of closed bars: bars[1]..bars[n-1]
   if(m < atr_p + left + right + 5)
      return(false);

   double h[];
   double l[];
   double c[];
   double tr[];
   double atr_arr[];
   ArrayResize(h, m);
   ArrayResize(l, m);
   ArrayResize(c, m);
   ArrayResize(tr, m);
   ArrayResize(atr_arr, m);

   for(int t = 0; t < m; ++t)
     {
      const int si = n - 1 - t;  // chronological: t=0 -> bars[n-1], t=m-1 -> bars[1]
      h[t] = bars[si].high;
      l[t] = bars[si].low;
      c[t] = bars[si].close;
      if(!TSB::IsFinite(h[t]) || !TSB::IsFinite(l[t]) || !TSB::IsFinite(c[t]))
         return(false);
      if(t == 0)
        {
         tr[t] = h[t] - l[t];
        }
      else
        {
         const double hl = h[t] - l[t];
         const double hc = MathAbs(h[t] - c[t - 1]);
         const double lc = MathAbs(l[t] - c[t - 1]);
         tr[t] = MathMax(hl, MathMax(hc, lc));
        }
      atr_arr[t] = 0.0;
     }

   // Rolling SMA(atr_p) of True Range matching Python sr_tl_lib.py / loop1_pvt_discovery.py.
   double tr_sum = 0.0;
   for(int t = 0; t < m; ++t)
     {
      tr_sum += tr[t];
      if(t >= atr_p)
         tr_sum -= tr[t - atr_p];
      if(t >= atr_p - 1)
         atr_arr[t] = tr_sum / (double)atr_p;
     }

   const int max_cap       = 32;
   const int eff_max_zones = MathMin(MathMax(cfg.max_zones, 2), max_cap);
   const int max_age       = MathMax(cfg.max_age_bars, 1);
   SRZone zones[];
   ArrayResize(zones, max_cap);
   int zcount = 0;

   bool   last_brk_up = false;
   bool   last_brk_dn = false;
   int    last_res_t  = 0;
   int    last_sup_t  = 0;
   double last_res_px = 0.0;
   double last_sup_px = 0.0;

   for(int t = 0; t < m; ++t)
     {
      const double a = atr_arr[t];
      const bool has_atr = (TSB::IsFinite(a) && a > 0.0);

      // 1) Evaluate bar t strictly against pre-existing unbroken zones.
      if(t > 0 && has_atr && zcount > 0)
        {
         const double c_prev = c[t - 1];
         const double ct     = c[t];
         int best_res = -1;
         int best_sup = -1;

         for(int i = 0; i < zcount; ++i)
           {
            if(zones[i].broken != 0)
               continue;
            const double px = zones[i].px;
            if(zones[i].kind == 1 && px >= c_prev - 0.35 * a)
              {
               if(best_res < 0 || px < zones[best_res].px)
                  best_res = i;
              }
            else if(zones[i].kind == -1 && px <= c_prev + 0.35 * a)
              {
               if(best_sup < 0 || px > zones[best_sup].px)
                  best_sup = i;
              }
           }

         bool brk_up = false;
         bool brk_dn = false;
         int  res_t  = 0;
         int  sup_t  = 0;
         double res_px = 0.0;
         double sup_px = 0.0;

         if(best_res >= 0)
           {
            res_px = zones[best_res].px;
            if(c_prev <= res_px + 0.15 * a && ct > res_px + cfg.break_buf_atr * a)
              {
               zones[best_res].broken = 1;
               res_t  = zones[best_res].touches;
               brk_up = true;
              }
           }
         if(best_sup >= 0)
           {
            sup_px = zones[best_sup].px;
            if(c_prev >= sup_px - 0.15 * a && ct < sup_px - cfg.break_buf_atr * a)
              {
               zones[best_sup].broken = -1;
               sup_t  = zones[best_sup].touches;
               brk_dn = true;
              }
           }

         if(t == m - 1)
           {
            last_brk_up = brk_up;
            last_brk_dn = brk_dn;
            last_res_t  = res_t;
            last_sup_t  = sup_t;
            last_res_px = res_px;
            last_sup_px = sup_px;
           }
        }

      // 2) Register pivot confirmed at bar t (p = t - right) strictly AFTER evaluating bar t.
      const int p = t - right;
      if(p >= left && has_atr)
        {
         const double merge_dist = MathMax(cfg.zone_atr_mult, 0.0) * a;
         if(SRBreak_IsPivotHigh(h, p, left, right))
            SRBreak_RegisterPivot(zones, zcount, max_cap, 1, h[p], merge_dist, t);
         if(SRBreak_IsPivotLow(l, p, left, right))
            SRBreak_RegisterPivot(zones, zcount, max_cap, -1, l[p], merge_dist, t);
        }

      // 3) Prune broken and expired zones; cap count to eff_max_zones by (touches, last_t).
      if(zcount > 0)
        {
         int w = 0;
         for(int i = 0; i < zcount; ++i)
           {
            if(zones[i].broken == 0 && (t - zones[i].last_t) <= max_age)
              {
               if(w != i)
                  zones[w] = zones[i];
               w++;
              }
           }
         zcount = w;
         while(zcount > eff_max_zones)
           {
            int drop_idx = 0;
            for(int i = 1; i < zcount; ++i)
              {
               if(zones[i].touches < zones[drop_idx].touches ||
                  (zones[i].touches == zones[drop_idx].touches && zones[i].last_t < zones[drop_idx].last_t))
                  drop_idx = i;
              }
            for(int i = drop_idx; i < zcount - 1; ++i)
               zones[i] = zones[i + 1];
            zcount--;
           }
        }
     }

   atr_out = atr_arr[m - 1];
   if(!TSB::IsFinite(atr_out) || atr_out <= 0.0)
      return(false);

   const int min_t = MathMax(cfg.min_touches, 1);
   EntrySide cand = ES_None;
   int    cand_touches = 0;
   double cand_level   = 0.0;

   if(last_brk_up && !last_brk_dn && last_res_t >= min_t && cfg.direction_mode != 2)
     {
      cand         = ES_Long;
      cand_touches = last_res_t;
      cand_level   = last_res_px;
     }
   else if(last_brk_dn && !last_brk_up && last_sup_t >= min_t && cfg.direction_mode != 1)
     {
      cand         = ES_Short;
      cand_touches = last_sup_t;
      cand_level   = last_sup_px;
     }

   if(cand == ES_None)
      return(false);

   // Optional causal volume ratio filter: vol[bars[1]] / mean(vol[bars[2]..bars[21]]).
   if(TSB::IsFinite(cfg.min_vol_ratio) && cfg.min_vol_ratio > 0.0)
     {
      if(n < 22)
         return(false);
      double vsum = 0.0;
      for(int k = 2; k <= 21; ++k)
         vsum += (double)MathMax(bars[k].volume, (long)0);
      const double vavg = vsum / 20.0;
      if(vavg <= 0.0)
         return(false);
      const double vcur = (double)MathMax(bars[1].volume, (long)0);
      if((vcur / vavg) < cfg.min_vol_ratio)
         return(false);
     }

   side_out    = cand;
   touches_out = cand_touches;
   level_out   = cand_level;
   return(true);
  }

// Computes ATR-normalized SL distance (positive-clamped for Longs) and optional TP distance.
inline bool SRBreak_CalcStopDists(const SRBreakConfig &cfg,
                                  const double atr_val,
                                  const EntrySide side,
                                  const double entry_px,
                                  const SymbolMeta &meta,
                                  double &stop_dist_out,
                                  double &take_dist_out)
  {
   stop_dist_out = 0.0;
   take_dist_out = 0.0;
   if((side != ES_Long && side != ES_Short) || !TSB::IsFinite(entry_px) || entry_px <= 0.0)
      return(false);
   if(!TSB::IsFinite(atr_val) || atr_val <= 0.0 || !TSB::IsFinite(cfg.stop_atr_mult) || cfg.stop_atr_mult <= 0.0)
      return(false);

   const double tick_size = (TSB::IsFinite(meta.tick_size) && meta.tick_size > 0.0
                             ? meta.tick_size
                             : (TSB::IsFinite(meta.point) && meta.point > 0.0 ? meta.point : 0.0));
   if(tick_size <= 0.0)
      return(false);

   double raw_stop = atr_val * cfg.stop_atr_mult;
   if(side == ES_Long)
     {
      const double max_long_stop = entry_px - tick_size;
      if(raw_stop > max_long_stop)
         raw_stop = max_long_stop;
     }

   stop_dist_out = raw_stop;
   if(!TSB::IsFinite(stop_dist_out) || stop_dist_out <= 0.0)
     {
      stop_dist_out = 0.0;
      return(false);
     }

   if(TSB::IsFinite(cfg.take_atr_mult) && cfg.take_atr_mult > 0.0)
      take_dist_out = atr_val * cfg.take_atr_mult;

   return(true);
  }

// Pure-bar causal multi-touch S/R breakout entry block (zero MT5 APIs or handles).
class CEntrySRBreak : public IEntrySignalBlock
  {
private:
   SRBreakConfig    m_cfg;
   CSRBreakBarCache m_cache;

public:
   CEntrySRBreak()
     {
      m_cfg.Reset();
     }

   void Configure(const SRBreakConfig &cfg)
     {
      const ulong prev_magic = m_cfg.owned_magic;
      m_cfg = cfg;
      if(m_cfg.owned_magic == 0 && prev_magic != 0)
         m_cfg.owned_magic = prev_magic;
     }

   void Reset()
     {
      m_cache.Reset();
     }

   string Name()
     {
      return("SR_BREAK");
     }

   int RequiredBars()
     {
      if(!m_cfg.enable_entry)
         return(0);
      const int need = m_cfg.max_age_bars * 3 + m_cfg.atr_period + m_cfg.pivot_left + m_cfg.pivot_right + 20;
      return(MathMax(need, 450));
     }

   bool Evaluate(const string symbol,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 EntrySignal &out_sig)
     {
      out_sig.Reset();
      if(!m_cfg.enable_entry)
         return(false);

      const int min_need = MathMax(m_cfg.atr_period, 1) + MathMax(m_cfg.pivot_left, 1) + MathMax(m_cfg.pivot_right, 1) + 6;
      if(ArraySize(bars) < min_need)
         return(false);

      const datetime bar_time = bars[1].time;
      if(m_cache.Has(symbol, tf, bar_time))
         return(false);

      EntrySide side = ES_None;
      double atr_val = 0.0, level_px = 0.0;
      int touches = 0;
      if(!SRBreak_EvalSignal(m_cfg, bars, side, atr_val, touches, level_px))
        {
         m_cache.Mark(symbol, tf, bar_time);
         return(false);
        }

      // Do not consume once_per_bar on an invalid/zero/crossed quote; allow next valid tick to fire.
      if(!mkt.data_valid || !TSB::IsFinite(mkt.bid) || !TSB::IsFinite(mkt.ask) ||
         mkt.bid <= 0.0 || mkt.ask <= 0.0 || mkt.ask < mkt.bid)
         return(false);

      const double raw_entry = (side == ES_Long ? mkt.ask : mkt.bid);
      double stop_dist = 0.0, take_dist = 0.0;
      if(!SRBreak_CalcStopDists(m_cfg, atr_val, side, raw_entry, mkt.meta, stop_dist, take_dist))
         return(false);

      const double tick_size = (mkt.meta.tick_size > 0.0 ? mkt.meta.tick_size : mkt.meta.point);
      const double entry_px  = TSB::NormalizePrice(raw_entry, tick_size, mkt.meta.digits);
      const double sl_px     = TSB::NormalizePrice(side == ES_Long ? (raw_entry - stop_dist) : (raw_entry + stop_dist),
                                                   tick_size, mkt.meta.digits);
      const double tp_px     = (take_dist > 0.0
                                ? TSB::NormalizePrice(side == ES_Long ? (raw_entry + take_dist) : (raw_entry - take_dist),
                                                      tick_size, mkt.meta.digits)
                                : 0.0);

      const bool geom_ok = (side == ES_Long
                            ? (sl_px < entry_px && (take_dist <= 0.0 || tp_px > entry_px))
                            : (sl_px > entry_px && (take_dist <= 0.0 || tp_px < entry_px)));
      if(!TSB::IsFinite(entry_px) || entry_px <= 0.0 ||
         !TSB::IsFinite(sl_px) || sl_px <= 0.0 ||
         (take_dist > 0.0 && (!TSB::IsFinite(tp_px) || tp_px <= 0.0)) ||
         !geom_ok)
         return(false);

      out_sig.symbol         = symbol;
      out_sig.side           = side;
      out_sig.strategy_tag   = "SR_BREAK";
      out_sig.order_kind     = OK_Market;
      out_sig.entry_price    = entry_px;
      out_sig.sl_price       = sl_px;
      out_sig.tp_price       = tp_px;
      out_sig.strength_0_100 = (int)TSB::Clamp(60.0 + (double)MathMin(touches, 6) * 5.0, 65.0, 95.0);

      if(m_cfg.once_per_bar)
         m_cache.Mark(symbol, tf, bar_time);

      return(true);
     }
  };

// Hold-M-trading-bars exit block scoped to SR_BREAK magic ownership.
class CExitSRBreak : public IExitSignalBlock
  {
private:
   SRBreakConfig m_cfg;

public:
   CExitSRBreak()
     {
      m_cfg.Reset();
     }

   void Configure(const SRBreakConfig &cfg)
     {
      const ulong prev_magic = m_cfg.owned_magic;
      m_cfg = cfg;
      if(m_cfg.owned_magic == 0 && prev_magic != 0)
         m_cfg.owned_magic = prev_magic;
     }

   void BindOwnedMagic(const ulong magic)
     {
      m_cfg.owned_magic = magic;
     }

   void Reset()
     {
     }

   string Name()
     {
      return("SR_BREAK_EXIT");
     }

   int RequiredBars()
     {
      return(0);
     }

   bool Evaluate(const PositionInfo &pos,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(m_cfg.hold_bars <= 0 || pos.open_time <= 0 || mkt.time < pos.open_time)
         return(false);

      if(m_cfg.owned_magic != 0 && pos.magic != m_cfg.owned_magic)
         return(false);

      long held_bars = (long)Market_BarsSince(pos.symbol, tf, pos.open_time, mkt.time);
      if(held_bars < 0)
        {
         const int period_sec = Market_PeriodSeconds(tf);
         if(period_sec <= 0)
            return(false);
         long elapsed = (long)mkt.time - (long)pos.open_time;
         // Subtract full 48h weekend spans when falling back to wall-clock elapsed time.
         const long start_wk = ((long)pos.open_time + 259200) / 604800;
         const long end_wk   = ((long)mkt.time + 259200) / 604800;
         if(end_wk > start_wk)
            elapsed -= (end_wk - start_wk) * 172800;
         if(elapsed < 0)
            elapsed = 0;
         held_bars = elapsed / (long)period_sec;
        }

      if(held_bars < (long)m_cfg.hold_bars)
         return(false);

      out_adv.exit_now     = true;
      out_adv.reason       = XR_Time;
      out_adv.strategy_tag = "SR_BREAK";
      return(true);
     }
  };

// Unified 1-object plug-and-play strategy bundle.
class CSRBreakStrategy : public IStrategy
  {
private:
   CEntrySRBreak m_entry;
   CExitSRBreak  m_exit;

public:
   void Configure(const SRBreakConfig &cfg)
     {
      m_entry.Configure(cfg);
      m_exit.Configure(cfg);
     }

   string Name()
     {
      return("SR_BREAK");
     }

   void BindMagicBase(const ulong magic_base)
     {
      const ulong owned = TSB::MagicFor("SR_BREAK", magic_base);
      m_exit.BindOwnedMagic(owned);
     }

   void Reset()
     {
      m_entry.Reset();
      m_exit.Reset();
     }

   IEntrySignalBlock *EntryBlock()
     {
      return(GetPointer(m_entry));
     }

   IExitSignalBlock *ExitBlock()
     {
      return(GetPointer(m_exit));
     }
  };

#endif // STRATEGY_SRBREAK_STRATEGY_MQH
