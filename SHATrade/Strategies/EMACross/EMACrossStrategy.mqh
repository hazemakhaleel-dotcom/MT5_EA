//+------------------------------------------------------------------+
//| EMACrossStrategy.mqh                                             |
//| Portable plug-and-play EMA crossover entry, exit, and IStrategy  |
//+------------------------------------------------------------------+
#ifndef STRATEGY_EMACROSS_STRATEGY_MQH
#define STRATEGY_EMACROSS_STRATEGY_MQH

#include "../../Core/Signals/Signals.types.mqh"
#include "../../Core/Shared/TSB.math.mqh"
#include "../../Core/Shared/TSB.util.mqh"

struct EMACrossConfig
  {
   bool   enable_entry;
   int    fast_ema;
   int    slow_ema;
   int    atr_period;
   double stop_atr_mult;
   double take_atr_mult;
   int    min_strength;
   bool   once_per_bar;
   bool   enable_exit;
   bool   allow_reverse;
   ulong  owned_magic;

   EMACrossConfig()
     {
      Reset();
     }

   void Reset()
     {
      enable_entry  = true;
      fast_ema      = 21;
      slow_ema      = 55;
      atr_period    = 14;
      stop_atr_mult = 2.0;
      take_atr_mult = 3.0;
      min_strength  = 60;
      once_per_bar  = true;
      enable_exit   = true;
      allow_reverse = false;
      owned_magic   = 0;
     }
  };

// Shared per-(symbol, tf, dir) closed-bar cache preventing redundant EMA/ATR recomputation intrabar.
class CBarDedupCache
  {
private:
   string    m_syms[];
   Timeframe m_tfs[];
   int       m_dirs[];
   datetime  m_bars[];

   int FindSlot(const string symbol, const Timeframe tf, const int dir)
     {
      const int n = ArraySize(m_syms);
      for(int i = 0; i < n; ++i)
        {
         if(m_tfs[i] == tf && m_dirs[i] == dir && m_syms[i] == symbol)
            return(i);
        }
      return(-1);
     }

public:
   bool Has(const string symbol, const Timeframe tf, const int dir, const datetime bar_time)
     {
      const int idx = FindSlot(symbol, tf, dir);
      if(idx < 0)
         return(false);
      return(m_bars[idx] == bar_time);
     }

   void Mark(const string symbol, const Timeframe tf, const int dir, const datetime bar_time)
     {
      int idx = FindSlot(symbol, tf, dir);
      if(idx < 0)
        {
         const int n = ArraySize(m_syms);
         if(n >= 128)
           {
            idx = 0;
            for(int i = 1; i < n; ++i)
              {
               if(m_bars[i] < m_bars[idx])
                  idx = i;
              }
           }
         else
           {
            idx = n;
            ArrayResize(m_syms, idx + 1);
            ArrayResize(m_tfs, idx + 1);
            ArrayResize(m_dirs, idx + 1);
            ArrayResize(m_bars, idx + 1);
           }
         m_syms[idx] = symbol;
         m_tfs[idx]  = tf;
         m_dirs[idx] = dir;
        }
      m_bars[idx] = bar_time;
     }

   void Reset()
     {
      ArrayResize(m_syms, 0);
      ArrayResize(m_tfs, 0);
      ArrayResize(m_dirs, 0);
      ArrayResize(m_bars, 0);
     }
  };

// Shared EMA crossover + ATR separation helper used by entry and exit blocks.
inline bool EMACross_EvalCross(const EMACrossConfig &cfg,
                               const Bar &bars[],
                               bool &bull_cross,
                               bool &bear_cross,
                               double &fast1,
                               double &slow1)
  {
   bull_cross = false;
   bear_cross = false;
   fast1      = 0.0;
   slow1      = 0.0;
   if(cfg.fast_ema <= 0 || cfg.slow_ema <= 0 || cfg.fast_ema >= cfg.slow_ema || cfg.atr_period <= 0)
      return(false);
   const int min_needed = MathMax(cfg.slow_ema, cfg.atr_period) + 3;
   if(ArraySize(bars) < min_needed)
      return(false);
   double fast2 = 0.0, slow2 = 0.0;
   if(!TSB::CalcEMAPair(bars, cfg.fast_ema, fast1, fast2) ||
      !TSB::CalcEMAPair(bars, cfg.slow_ema, slow1, slow2))
      return(false);
   if(!TSB::IsFinite(fast1) || !TSB::IsFinite(slow1) || !TSB::IsFinite(fast2) || !TSB::IsFinite(slow2) ||
      fast1 <= 0.0 || slow1 <= 0.0 || fast2 <= 0.0 || slow2 <= 0.0)
      return(false);
   bull_cross = (fast2 <= slow2 && fast1 > slow1);
   bear_cross = (fast2 >= slow2 && fast1 < slow1);
   return(true);
  }

inline int EMACross_EvalStrengthAndStops(const EMACrossConfig &cfg,
                                         const Bar &bars[],
                                         const double fast1,
                                         const double slow1,
                                         int &strength_out,
                                         double &stop_dist_out,
                                         double &take_dist_out)
  {
   strength_out  = 0;
   stop_dist_out = 0.0;
   take_dist_out = 0.0;
   const double atr1 = TSB::CalcATR(bars, cfg.atr_period, 1);
   if(!TSB::IsFinite(atr1) || atr1 <= 0.0)
      return(0);
   // EMA crossover strength scales linearly with ATR-normalized EMA separation in [60..95] (0 ATR -> 60, >=1 ATR -> 95).
   const double sep_ratio = MathAbs(fast1 - slow1) / atr1;
   strength_out           = (int)TSB::Clamp(60.0 + (sep_ratio * 35.0), 60.0, 95.0);
   if(strength_out < cfg.min_strength)
      return(-1);
   stop_dist_out = atr1 * (cfg.stop_atr_mult > 0.0 ? cfg.stop_atr_mult : 2.0);
   take_dist_out = (cfg.take_atr_mult > 0.0 ? atr1 * cfg.take_atr_mult : 0.0);
   return(1);
  }

// Pure-bar EMA crossover entry block (zero indicator handles, zero MT5 types).
class CEntryEMACross : public IEntrySignalBlock
  {
private:
   EMACrossConfig m_cfg;
   CBarDedupCache m_cache;

public:
   CEntryEMACross()
     {
      m_cfg.Reset();
     }

   void Configure(const EMACrossConfig &cfg)
     {
      const ulong prev_magic = m_cfg.owned_magic;
      m_cfg = cfg;
      if(m_cfg.owned_magic == 0 && prev_magic != 0)
         m_cfg.owned_magic = prev_magic;
     }

   void ResetDedup()
     {
      m_cache.Reset();
     }

   void Reset()
     {
      ResetDedup();
     }

   string Name()
     {
      return("EMA_CROSS");
     }

   int RequiredBars()
     {
      if(!m_cfg.enable_entry)
         return(0);
      const int base = MathMax(MathMax(m_cfg.fast_ema, m_cfg.slow_ema), m_cfg.atr_period);
      return(base * 3 + 10);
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

      if(ArraySize(bars) < 2)
         return(false);

      const datetime bar_time = bars[1].time;
      if(m_cache.Has(symbol, tf, 0, bar_time))
         return(false);

      bool bull_cross = false, bear_cross = false;
      double fast1 = 0.0, slow1 = 0.0;
      if(!EMACross_EvalCross(m_cfg, bars, bull_cross, bear_cross, fast1, slow1))
         return(false);
      if(!bull_cross && !bear_cross)
        {
         // Cache non-cross closed bars so intrabar ticks do not recompute EMA/ATR.
         m_cache.Mark(symbol, tf, 0, bar_time);
         return(false);
        }

      int strength = 0;
      double stop_dist = 0.0, take_dist = 0.0;
      const int eval_rc = EMACross_EvalStrengthAndStops(m_cfg, bars, fast1, slow1, strength, stop_dist, take_dist);
      if(eval_rc <= 0)
        {
         if(eval_rc < 0)
            m_cache.Mark(symbol, tf, 0, bar_time);
         return(false);
        }

      // Do not consume once_per_bar on an invalid/zero/crossed quote; allow the next valid tick on this bar to fire.
      if(!mkt.data_valid || !TSB::IsFinite(mkt.bid) || !TSB::IsFinite(mkt.ask) ||
         mkt.bid <= 0.0 || mkt.ask <= 0.0 || mkt.ask < mkt.bid)
         return(false);

      out_sig.symbol         = symbol;
      out_sig.strategy_tag   = "EMA_CROSS";
      out_sig.order_kind     = OK_Market;
      out_sig.strength_0_100 = strength;

      if(bull_cross)
        {
         out_sig.side        = ES_Long;
         out_sig.entry_price = TSB::NormalizePrice(mkt.ask, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price    = TSB::NormalizePrice(mkt.ask - stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price    = (take_dist > 0.0 ? TSB::NormalizePrice(mkt.ask + take_dist, mkt.meta.tick_size, mkt.meta.digits) : 0.0);
        }
      else
        {
         out_sig.side        = ES_Short;
         out_sig.entry_price = TSB::NormalizePrice(mkt.bid, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.sl_price    = TSB::NormalizePrice(mkt.bid + stop_dist, mkt.meta.tick_size, mkt.meta.digits);
         out_sig.tp_price    = (take_dist > 0.0 ? TSB::NormalizePrice(mkt.bid - take_dist, mkt.meta.tick_size, mkt.meta.digits) : 0.0);
        }

      const bool geom_ok = (bull_cross
                            ? (out_sig.sl_price < out_sig.entry_price && (take_dist <= 0.0 || out_sig.tp_price > out_sig.entry_price))
                            : (out_sig.sl_price > out_sig.entry_price && (take_dist <= 0.0 || out_sig.tp_price < out_sig.entry_price)));
      if(!TSB::IsFinite(out_sig.entry_price) || out_sig.entry_price <= 0.0 ||
         !TSB::IsFinite(out_sig.sl_price) || out_sig.sl_price <= 0.0 ||
         (take_dist > 0.0 && (!TSB::IsFinite(out_sig.tp_price) || out_sig.tp_price <= 0.0)) ||
         !geom_ok)
        {
         out_sig.Reset();
         return(false);
        }

      if(m_cfg.once_per_bar)
         m_cache.Mark(symbol, tf, 0, bar_time);

      return(true);
     }
  };

// Opposite EMA crossover exit / reversal advisor bound to owned_magic.
class CExitEMACross : public IExitSignalBlock
  {
private:
   EMACrossConfig m_cfg;
   CBarDedupCache m_cache;

public:
   CExitEMACross()
     {
      m_cfg.Reset();
     }

   void Configure(const EMACrossConfig &cfg)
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

   void ResetCache()
     {
      m_cache.Reset();
     }

   void Reset()
     {
      ResetCache();
     }

   string Name()
     {
      return("EMA_CROSS_EXIT");
     }

   int RequiredBars()
     {
      if(!m_cfg.enable_exit)
         return(0);
      const int base = MathMax(MathMax(m_cfg.fast_ema, m_cfg.slow_ema), m_cfg.atr_period);
      return(base * 3 + 10);
     }

   bool Evaluate(const PositionInfo &pos,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(!m_cfg.enable_exit)
         return(false);

      // Strategy-to-exit binding: skip positions opened by other strategies when owned_magic is set.
      if(m_cfg.owned_magic != 0 && pos.magic != m_cfg.owned_magic)
         return(false);

      if(ArraySize(bars) < 2)
         return(false);

      const int      dir      = (pos.is_long ? 1 : -1);
      const datetime bar_time = bars[1].time;
      if(m_cache.Has(pos.symbol, tf, dir, bar_time))
         return(false);

      bool bull_cross = false, bear_cross = false;
      double fast1 = 0.0, slow1 = 0.0;
      if(!EMACross_EvalCross(m_cfg, bars, bull_cross, bear_cross, fast1, slow1))
         return(false);

      const bool should_exit = (pos.is_long && bear_cross) || (!pos.is_long && bull_cross);
      if(!should_exit)
        {
         m_cache.Mark(pos.symbol, tf, dir, bar_time);
         return(false);
        }

      out_adv.exit_now     = true;
      out_adv.strategy_tag = "EMA_CROSS";

      if(!m_cfg.allow_reverse || !m_cfg.enable_entry || !mkt.data_valid ||
         !TSB::IsFinite(mkt.bid) || !TSB::IsFinite(mkt.ask) || mkt.bid <= 0.0 || mkt.ask <= 0.0 ||
         mkt.ask < mkt.bid)
        {
         out_adv.reason = XR_Signal;
         return(true);
        }

      int strength = 0;
      double stop_dist = 0.0, take_dist = 0.0;
      if(EMACross_EvalStrengthAndStops(m_cfg, bars, fast1, slow1, strength, stop_dist, take_dist) <= 0)
        {
         out_adv.reason = XR_Signal;
         return(true);
        }

      out_adv.reason           = XR_Reverse;
      out_adv.reverse_side     = (bear_cross ? ES_Short : ES_Long);
      out_adv.reverse_sl_dist  = stop_dist;
      out_adv.reverse_tp_dist  = take_dist;
      out_adv.reverse_strength = strength;
      return(true);
     }
  };

// Unified 1-object plug-and-play strategy bundle.
class CEMACrossStrategy : public IStrategy
  {
private:
   CEntryEMACross m_entry;
   CExitEMACross  m_exit;

public:
   void Configure(const EMACrossConfig &cfg)
     {
      m_entry.Configure(cfg);
      m_exit.Configure(cfg);
     }

   string Name()
     {
      return("EMA_CROSS");
     }

   void BindMagicBase(const ulong magic_base)
     {
      const ulong owned = TSB::MagicFor("EMA_CROSS", magic_base);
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

#endif // STRATEGY_EMACROSS_STRATEGY_MQH
