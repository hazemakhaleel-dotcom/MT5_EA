//+------------------------------------------------------------------+
//| CandleReversalStrategy.mqh                                       |
//| Portable plug-and-play N-candle streak reversal strategy         |
//+------------------------------------------------------------------+
#ifndef STRATEGY_CANDLEREVERSAL_STRATEGY_MQH
#define STRATEGY_CANDLEREVERSAL_STRATEGY_MQH

#include "../../Core/Signals/Signals.types.mqh"
#include "../../Core/MarketPlatform/MarketDataPlatform.mqh"
#include "../../Core/Shared/TSB.math.mqh"
#include "../../Core/Shared/TSB.util.mqh"

struct CandleReversalConfig
  {
   bool   enable_entry;
   int    streak_bars;
   int    hold_bars;
   bool   allow_immediate_reentry;
   int    atr_period;
   double stop_atr_mult;
   double take_atr_mult;
   bool   once_per_bar;
   ulong  owned_magic;

   CandleReversalConfig()
     {
      Reset();
     }

   void Reset()
     {
      enable_entry            = true;
      streak_bars             = 3;
      hold_bars               = 1;
      allow_immediate_reentry = true;
      atr_period              = 14;
      stop_atr_mult           = 20.0;
      take_atr_mult           = 0.0;
      once_per_bar            = true;
      owned_magic             = 0;
     }
  };

// Self-contained per-(symbol, tf) closed-bar dedup cache preventing intrabar re-evaluation.
class CCandleRevBarCache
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
   CCandleRevBarCache() : m_next_evict(0) {}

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

// Inspects the N most recently closed bars bars[1]..bars[streak_bars] (bars[0] is forming).
// All white (close > open) -> ES_Short; all black (close < open) -> ES_Long; doji/bad breaks streak.
inline EntrySide CandleReversal_EvalStreak(const int streak_bars, const Bar &bars[])
  {
   if(streak_bars < 1 || ArraySize(bars) < streak_bars + 1)
      return(ES_None);

   bool all_white = true;
   bool all_black = true;

   for(int i = 1; i <= streak_bars; ++i)
     {
      const double o = bars[i].open;
      const double c = bars[i].close;
      if(!TSB::IsFinite(o) || !TSB::IsFinite(c) || o <= 0.0 || c <= 0.0)
         return(ES_None);

      if(c > o)
         all_black = false;
      else if(c < o)
         all_white = false;
      else
         return(ES_None);

      if(!all_white && !all_black)
         return(ES_None);
     }

   if(all_white)
      return(ES_Short);
   if(all_black)
      return(ES_Long);
   return(ES_None);
  }

// Computes emergency SL distance (positive-clamped for Longs) and optional TP distance.
inline bool CandleReversal_CalcStopDists(const CandleReversalConfig &cfg,
                                         const Bar &bars[],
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

   const double tick_size = (TSB::IsFinite(meta.tick_size) && meta.tick_size > 0.0
                             ? meta.tick_size
                             : (TSB::IsFinite(meta.point) && meta.point > 0.0 ? meta.point : 0.0));
   if(tick_size <= 0.0)
      return(false);

   const double atr1 = (cfg.atr_period > 0 ? TSB::CalcATR(bars, cfg.atr_period, 1) : 0.0);
   double raw_stop = 0.0;
   if(TSB::IsFinite(atr1) && atr1 > 0.0 && TSB::IsFinite(cfg.stop_atr_mult) && cfg.stop_atr_mult > 0.0)
      raw_stop = atr1 * cfg.stop_atr_mult;
   else
      raw_stop = MathMax(tick_size * 100.0, entry_px * 0.05);

   if(side == ES_Long)
     {
      const double min_floor = MathMax(tick_size, entry_px * 0.05);
      const double max_long_stop = entry_px - min_floor;
      if(raw_stop > max_long_stop)
         raw_stop = max_long_stop;
      if(!TSB::IsFinite(raw_stop) || raw_stop <= 0.0 || (entry_px - raw_stop) <= 0.0)
         raw_stop = entry_px - tick_size;
     }

   stop_dist_out = raw_stop;
   if(!TSB::IsFinite(stop_dist_out) || stop_dist_out <= 0.0)
     {
      stop_dist_out = 0.0;
      return(false);
     }

   if(TSB::IsFinite(cfg.take_atr_mult) && cfg.take_atr_mult > 0.0 &&
      TSB::IsFinite(atr1) && atr1 > 0.0)
      take_dist_out = atr1 * cfg.take_atr_mult;

   return(true);
  }

// Pure-bar N-candle streak reversal entry block (zero indicator handles, zero MT5 types).
class CEntryCandleReversal : public IEntrySignalBlock
  {
private:
   CandleReversalConfig m_cfg;
   CCandleRevBarCache   m_cache;

public:
   CEntryCandleReversal()
     {
      m_cfg.Reset();
     }

   void Configure(const CandleReversalConfig &cfg)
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
      return("CANDLE_REV");
     }

   int RequiredBars()
     {
      if(!m_cfg.enable_entry)
         return(0);
      const int streak_need = MathMax(m_cfg.streak_bars, 1) + 2;
      const int atr_need    = (m_cfg.atr_period > 0 ? (m_cfg.atr_period * 3 + 10) : 20);
      return(MathMax(streak_need, atr_need));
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

      if(ArraySize(bars) < MathMax(m_cfg.streak_bars, 1) + 1)
         return(false);

      const datetime bar_time = bars[1].time;
      if(m_cache.Has(symbol, tf, bar_time))
         return(false);

      const EntrySide side = CandleReversal_EvalStreak(m_cfg.streak_bars, bars);
      if(side == ES_None)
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
      if(!CandleReversal_CalcStopDists(m_cfg, bars, side, raw_entry, mkt.meta, stop_dist, take_dist))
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
      out_sig.strategy_tag   = "CANDLE_REV";
      out_sig.order_kind     = OK_Market;
      out_sig.entry_price    = entry_px;
      out_sig.sl_price       = sl_px;
      out_sig.tp_price       = tp_px;
      out_sig.strength_0_100 = 80;

      if(m_cfg.once_per_bar)
         m_cache.Mark(symbol, tf, bar_time);

      return(true);
     }
  };

// Hold-M-bars exit block with optional same-bar immediate re-entry via XR_Reverse.
class CExitCandleReversal : public IExitSignalBlock
  {
private:
   CandleReversalConfig m_cfg;

public:
   CExitCandleReversal()
     {
      m_cfg.Reset();
     }

   void Configure(const CandleReversalConfig &cfg)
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
      return("CANDLE_REV_EXIT");
     }

   int RequiredBars()
     {
      if(m_cfg.hold_bars <= 0 || !m_cfg.allow_immediate_reentry || !m_cfg.enable_entry)
         return(0);
      const int streak_need = MathMax(m_cfg.streak_bars, 1) + 2;
      const int atr_need    = (m_cfg.atr_period > 0 ? (m_cfg.atr_period * 3 + 10) : 20);
      return(MathMax(streak_need, atr_need));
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
      out_adv.strategy_tag = "CANDLE_REV";

      if(!m_cfg.allow_immediate_reentry || !m_cfg.enable_entry || !mkt.data_valid ||
         !TSB::IsFinite(mkt.bid) || !TSB::IsFinite(mkt.ask) ||
         mkt.bid <= 0.0 || mkt.ask <= 0.0 || mkt.ask < mkt.bid)
         return(true);

      const EntrySide new_side = CandleReversal_EvalStreak(m_cfg.streak_bars, bars);
      if(new_side == ES_Long || new_side == ES_Short)
        {
         const double raw_entry = (new_side == ES_Long ? mkt.ask : mkt.bid);
         double stop_dist = 0.0, take_dist = 0.0;
         if(CandleReversal_CalcStopDists(m_cfg, bars, new_side, raw_entry, mkt.meta, stop_dist, take_dist))
           {
            out_adv.reason           = XR_Reverse;
            out_adv.reverse_side     = new_side;
            out_adv.reverse_sl_dist  = stop_dist;
            out_adv.reverse_tp_dist  = take_dist;
            out_adv.reverse_strength = 80;
           }
        }

      return(true);
     }
  };

// Unified 1-object plug-and-play strategy bundle.
class CCandleReversalStrategy : public IStrategy
  {
private:
   CEntryCandleReversal m_entry;
   CExitCandleReversal  m_exit;

public:
   void Configure(const CandleReversalConfig &cfg)
     {
      m_entry.Configure(cfg);
      m_exit.Configure(cfg);
     }

   string Name()
     {
      return("CANDLE_REV");
     }

   void BindMagicBase(const ulong magic_base)
     {
      const ulong owned = TSB::MagicFor("CANDLE_REV", magic_base);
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

#endif // STRATEGY_CANDLEREVERSAL_STRATEGY_MQH
