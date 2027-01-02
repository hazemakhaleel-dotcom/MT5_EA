//+------------------------------------------------------------------+
//| SixBlockStrategy.mqh                                             |
//| Composes swappable Blocks 1-5 behind a single IStrategy contract |
//+------------------------------------------------------------------+
#ifndef STRATEGY_SIXBLOCK_STRATEGY_MQH
#define STRATEGY_SIXBLOCK_STRATEGY_MQH

#include "S6B.Types.mqh"
#include "S6B.Indicators.mqh"
#include "S6B.Weather.mqh"
#include "S6B.Trigger.mqh"
#include "S6B.ExitEngine.mqh"
#include "Edges/S6B.Edge.Donchian.mqh"
#include "Edges/S6B.Edge.Trendline.mqh"
#include "Edges/S6B.Edge.KeltnerSnapback.mqh"
#include "Edges/S6B.Edge.RangeFade.mqh"
#include "Edges/S6B.Edge.CalendarTOM.mqh"
#include "Edges/S6B.Edge.RTHOpen.mqh"
#include "Edges/S6B.Edge.Template.mqh"

class CS6BEntryAdapter : public IEntrySignalBlock
  {
private:
   S6BProfile    m_profile;
   IS6BWeather  *m_weather;
   IS6BEdge     *m_edge;
   IS6BTrigger  *m_trigger;
   string        m_name;

public:
   CS6BEntryAdapter() : m_weather(NULL), m_edge(NULL), m_trigger(NULL), m_name("SIX_BLOCK")
     {
      m_profile.Reset();
     }

   void Configure(const string name,
                  const S6BProfile &profile,
                  IS6BWeather *w_blk,
                  IS6BEdge *e_blk,
                  IS6BTrigger *t_blk)
     {
      m_name    = (name != "" ? name : "SIX_BLOCK");
      m_profile = profile;
      m_weather = w_blk;
      m_edge    = e_blk;
      m_trigger = t_blk;
     }

   string Name() { return(m_name); }

   int RequiredBars()
     {
      int req = 60;
      if(m_weather != NULL)
        {
         if(m_profile.use_anchor_fetch)
            req = MathMax(req, 20);
         else
            req = MathMax(req, MathMax(m_weather.RequiredBars(), m_profile.anchor_sma_period + 10));
        }
      if(m_edge != NULL)    req = MathMax(req, m_edge.RequiredBars());
      return(req);
     }

   void Reset()
     {
      if(m_weather != NULL) m_weather.Reset();
      if(m_edge != NULL)    m_edge.Reset();
      if(m_trigger != NULL) m_trigger.Reset();
     }

   bool Evaluate(const string symbol,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 EntrySignal &out_sig)
     {
      out_sig.Reset();
      if(m_weather == NULL || m_edge == NULL || m_trigger == NULL)
         return(false);

      S6BWeatherInfo weather;
      if(!m_weather.Classify(symbol, tf, mkt, bars, m_profile, weather))
         return(false);

      S6BSetup setup;
      if(!m_edge.EvaluateSetup(symbol, tf, mkt, bars, m_profile, weather, setup))
         return(false);

      return(m_trigger.BuildEntry(symbol, tf, mkt, bars, m_profile, weather, setup, out_sig));
     }
  };

class CS6BExitAdapter : public IExitSignalBlock
  {
private:
   S6BProfile     m_profile;
   IS6BEdge      *m_edge;
   IS6BExitEngine *m_exit_engine;
   string         m_name;

public:
   CS6BExitAdapter() : m_edge(NULL), m_exit_engine(NULL), m_name("SIX_BLOCK_EXIT")
     {
      m_profile.Reset();
     }

   void Configure(const string name,
                  const S6BProfile &profile,
                  IS6BEdge *e_blk,
                  IS6BExitEngine *x_blk)
     {
      m_name        = (name != "" ? name : "SIX_BLOCK_EXIT");
      m_profile     = profile;
      m_edge        = e_blk;
      m_exit_engine = x_blk;
     }

   string Name() { return(m_name); }

   int RequiredBars()
     {
      int req = 25;
      if(m_exit_engine != NULL) req = MathMax(req, m_exit_engine.RequiredBars());
      if(m_edge != NULL)        req = MathMax(req, m_edge.RequiredBars());
      return(req);
     }

   void Reset()
     {
      if(m_exit_engine != NULL) m_exit_engine.Reset();
     }

   bool Evaluate(const PositionInfo &pos,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(m_exit_engine == NULL)
         return(false);
      return(m_exit_engine.EvaluateExit(pos, tf, mkt, bars, m_profile, m_edge, out_adv));
     }
  };

class CSixBlockStrategy : public IStrategy
  {
private:
   S6BProfile              m_profile;
   CS6BWeatherDefault      m_def_weather;
   CS6BTriggerDefault      m_def_trigger;
   CS6BExitEngineDefault   m_def_exit;
   CS6BEdgeDonchian        m_edge_don;
   CS6BEdgeTrendline       m_edge_tl;
   CS6BEdgeKeltnerSnapback m_edge_kelt;
   CS6BEdgeRangeFade       m_edge_fade;
   CS6BEdgeCalendarTOM     m_edge_tom;
   CS6BEdgeRTHOpen         m_edge_rth;
   CS6BEdgeTemplate        m_edge_tmpl;

   IS6BWeather            *m_weather;
   IS6BEdge               *m_edge;
   IS6BTrigger            *m_trigger;
   IS6BExitEngine         *m_exit_engine;
   CS6BEntryAdapter        m_entry_adapter;
   CS6BExitAdapter         m_exit_adapter;
   ulong                   m_owned_magic;
   string                  m_name;

   IS6BEdge *ResolveBuiltInEdge(const S6BEdgeId id)
     {
      switch(id)
        {
         case S6B_EDGE_DONCHIAN:     return(GetPointer(m_edge_don));
         case S6B_EDGE_TRENDLINE:    return(GetPointer(m_edge_tl));
         case S6B_EDGE_KELTNER_SNAP: return(GetPointer(m_edge_kelt));
         case S6B_EDGE_RANGE_FADE:   return(GetPointer(m_edge_fade));
         case S6B_EDGE_CALENDAR_TOM: return(GetPointer(m_edge_tom));
         case S6B_EDGE_RTH_OPEN:     return(GetPointer(m_edge_rth));
         case S6B_EDGE_TEMPLATE:     return(GetPointer(m_edge_tmpl));
        }
      return(GetPointer(m_edge_tmpl));
     }

   void RebindAdapters()
     {
      m_entry_adapter.Configure(m_name, m_profile, m_weather, m_edge, m_trigger);
      m_exit_adapter.Configure(m_name + "_EXIT", m_profile, m_edge, m_exit_engine);
     }

public:
   CSixBlockStrategy() : m_owned_magic(0), m_name("SIX_BLOCK")
     {
      m_profile.Reset();
      m_weather     = GetPointer(m_def_weather);
      m_edge        = GetPointer(m_edge_don);
      m_trigger     = GetPointer(m_def_trigger);
      m_exit_engine = GetPointer(m_def_exit);
      RebindAdapters();
     }

   void Configure(const S6BProfile &profile, const S6BEdgeId edge_id)
     {
      m_profile     = profile;
      m_weather     = GetPointer(m_def_weather);
      m_edge        = ResolveBuiltInEdge(edge_id);
      m_trigger     = GetPointer(m_def_trigger);
      m_exit_engine = GetPointer(m_def_exit);
      m_name        = "S6B_" + m_edge.Name();
      RebindAdapters();
     }

   // Swappable block setters: replace ANY single block without modifying the rest.
   void SetWeather(IS6BWeather *w_blk)       { if(w_blk != NULL) { m_weather = w_blk; RebindAdapters(); } }
   void SetEdge(IS6BEdge *e_blk)             { if(e_blk != NULL) { m_edge = e_blk; m_name = "S6B_" + m_edge.Name(); RebindAdapters(); } }
   void SetTrigger(IS6BTrigger *t_blk)       { if(t_blk != NULL) { m_trigger = t_blk; RebindAdapters(); } }
   void SetExitEngine(IS6BExitEngine *x_blk) { if(x_blk != NULL) { m_exit_engine = x_blk; RebindAdapters(); } }

   string             Name() { return(m_name); }
   void               BindMagicBase(const ulong magic_base) { m_owned_magic = magic_base; }
   void               Reset() { m_entry_adapter.Reset(); m_exit_adapter.Reset(); }
   IEntrySignalBlock *EntryBlock() { return(GetPointer(m_entry_adapter)); }
   IExitSignalBlock  *ExitBlock() { return(GetPointer(m_exit_adapter)); }
  };

#endif // STRATEGY_SIXBLOCK_STRATEGY_MQH
