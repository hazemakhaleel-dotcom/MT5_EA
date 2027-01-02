//+------------------------------------------------------------------+
//| CompositeStrategy.mqh                                            |
//| Bucket 1 netting-safe multi-strategy combiner (single magic)     |
//+------------------------------------------------------------------+
#ifndef STRATEGY_COMPOSITE_STRATEGY_MQH
#define STRATEGY_COMPOSITE_STRATEGY_MQH

#include "../../Core/Signals/Signals.types.mqh"
#include "../../Core/Shared/TSB.util.mqh"
#include "../../Core/Shared/TSB.math.mqh"

#define COMP_MAX_CHILDREN 8

enum AggEntryMode
  {
   AGG_PRIORITY = 0, // Open trade holds; flat tie-break evaluates child 0..N-1
   AGG_ALL      = 1, // Unanimous same-side signal across all children
   AGG_QUORUM   = 2  // At least quorum_k children agree on same side
  };

enum AggExitMode
  {
   EXIT_ACTIVE_CHILD = 0, // Route exit strictly to the child that opened the trade
   EXIT_ANY          = 1  // Exit when any child recommends closing
  };

class CCompositeEntryBlock : public IEntrySignalBlock
  {
private:
   IStrategy    *m_children[COMP_MAX_CHILDREN];
   int           m_count;
   AggEntryMode  m_mode;
   int           m_quorum_k;
   ulong         m_owned_magic;
   int           m_active_child;
   string        m_name;

public:
   CCompositeEntryBlock() : m_count(0), m_mode(AGG_PRIORITY), m_quorum_k(2), m_owned_magic(0), m_active_child(-1), m_name("COMPOSITE")
     {
      for(int i = 0; i < COMP_MAX_CHILDREN; ++i)
         m_children[i] = NULL;
     }

   void Configure(const string name, const AggEntryMode mode, const int quorum_k)
     {
      m_name     = (name != "" ? name : "COMPOSITE");
      m_mode     = mode;
      m_quorum_k = (quorum_k > 0 ? quorum_k : 1);
     }

   void SetMagicBase(const ulong magic_base)
     {
      m_owned_magic = magic_base;
      for(int i = 0; i < m_count; ++i)
        {
         IStrategy *child = m_children[i];
         if(child != NULL)
            child.BindMagicBase(magic_base);
        }
     }

   bool AddChild(IStrategy *child)
     {
      if(child == NULL || m_count >= COMP_MAX_CHILDREN)
         return(false);
      m_children[m_count] = child;
      if(m_owned_magic > 0)
         child.BindMagicBase(m_owned_magic);
      m_count++;
      return(true);
     }

   void ClearChildren()
     {
      for(int i = 0; i < COMP_MAX_CHILDREN; ++i)
         m_children[i] = NULL;
      m_count        = 0;
      m_active_child = -1;
     }

   int ChildCount() const { return(m_count); }
   int ActiveChild() const { return(m_active_child); }
   void SetActiveChild(const int idx) { m_active_child = idx; }
   IStrategy *ChildAt(const int idx) const { return((idx >= 0 && idx < m_count) ? m_children[idx] : NULL); }

   string Name() { return(m_name); }

   int RequiredBars()
     {
      int req = 0;
      for(int i = 0; i < m_count; ++i)
        {
         IStrategy *child = m_children[i];
         if(child != NULL)
           {
            IEntrySignalBlock *entry_blk = child.EntryBlock();
            if(entry_blk != NULL)
               req = MathMax(req, entry_blk.RequiredBars());
           }
        }
      return(req);
     }

   void Reset()
     {
      m_active_child = -1;
      for(int i = 0; i < m_count; ++i)
        {
         IStrategy *child = m_children[i];
         if(child != NULL)
            child.Reset();
        }
     }

   bool Evaluate(const string symbol,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 EntrySignal &out_sig)
     {
      out_sig.Reset();
      if(m_count <= 0)
         return(false);

      if(m_mode == AGG_PRIORITY)
        {
         for(int i = 0; i < m_count; ++i)
           {
            IStrategy *child = m_children[i];
            if(child == NULL)
               continue;
            IEntrySignalBlock *entry_blk = child.EntryBlock();
            if(entry_blk == NULL)
               continue;
            EntrySignal cand;
            if(entry_blk.Evaluate(symbol, tf, mkt, bars, cand) &&
               (cand.side == ES_Long || cand.side == ES_Short))
              {
               out_sig              = cand;
               out_sig.strategy_tag = m_name;
               m_active_child       = i;
               return(true);
              }
           }
         return(false);
        }

      int long_cnt = 0, short_cnt = 0;
      EntrySignal first_long, first_short;
      int first_l_idx = -1, first_s_idx = -1;
      for(int i = 0; i < m_count; ++i)
        {
         IStrategy *child = m_children[i];
         if(child == NULL)
            continue;
         IEntrySignalBlock *entry_blk = child.EntryBlock();
         if(entry_blk == NULL)
            continue;
         EntrySignal cand;
         if(!entry_blk.Evaluate(symbol, tf, mkt, bars, cand))
            continue;
         if(cand.side == ES_Long)
           {
            if(long_cnt == 0) { first_long = cand; first_l_idx = i; }
            long_cnt++;
           }
         else if(cand.side == ES_Short)
           {
            if(short_cnt == 0) { first_short = cand; first_s_idx = i; }
            short_cnt++;
           }
        }
      const int need = (m_mode == AGG_ALL ? m_count : m_quorum_k);
      if(long_cnt >= need && short_cnt == 0)
        {
         out_sig              = first_long;
         out_sig.strategy_tag = m_name;
         m_active_child       = first_l_idx;
         return(true);
        }
      if(short_cnt >= need && long_cnt == 0)
        {
         out_sig              = first_short;
         out_sig.strategy_tag = m_name;
         m_active_child       = first_s_idx;
         return(true);
        }
      return(false);
     }
  };

class CCompositeExitBlock : public IExitSignalBlock
  {
private:
   CCompositeEntryBlock *m_entry_ref;
   AggExitMode           m_mode;
   string                m_name;
   ulong                 m_bound_pos_key;
   int                   m_bound_child;

public:
   CCompositeExitBlock() : m_entry_ref(NULL), m_mode(EXIT_ACTIVE_CHILD), m_name("COMPOSITE_EXIT"),
                           m_bound_pos_key(0), m_bound_child(-1) {}

   void Bind(CCompositeEntryBlock *entry_ref, const string name, const AggExitMode mode)
     {
      m_entry_ref = entry_ref;
      m_name      = (name != "" ? name : "COMPOSITE_EXIT");
      m_mode      = mode;
     }

   int BoundChild() const { return(m_bound_child); }
   string Name() { return(m_name); }

   int RequiredBars()
     {
      if(m_entry_ref == NULL)
         return(0);
      int req = 0;
      const int n = m_entry_ref.ChildCount();
      for(int i = 0; i < n; ++i)
        {
         IStrategy *child = m_entry_ref.ChildAt(i);
         if(child != NULL)
           {
            IExitSignalBlock *exit_blk = child.ExitBlock();
            if(exit_blk != NULL)
               req = MathMax(req, exit_blk.RequiredBars());
           }
        }
      return(req);
     }

   void Reset()
     {
      m_bound_pos_key = 0;
      m_bound_child   = -1;
     }

   bool Evaluate(const PositionInfo &pos,
                 const Timeframe tf,
                 const MarketSnapshot &mkt,
                 const Bar &bars[],
                 ExitAdvice &out_adv)
     {
      out_adv.Reset();
      if(m_entry_ref == NULL)
         return(false);
      const int n = m_entry_ref.ChildCount();
      if(m_mode == EXIT_ACTIVE_CHILD)
        {
         const ulong pk = TSB::PositionKey(pos);
         int eff_child = -1;
         if(pk > 0)
           {
            if(pk != m_bound_pos_key)
              {
               m_bound_pos_key = pk;
               m_bound_child   = m_entry_ref.ActiveChild();
              }
            eff_child = m_bound_child;
           }
         else
           {
            eff_child = m_entry_ref.ActiveChild();
           }
         if(eff_child >= 0 && eff_child < n)
           {
            IStrategy *child = m_entry_ref.ChildAt(eff_child);
            if(child != NULL)
              {
               IExitSignalBlock *exit_blk = child.ExitBlock();
               if(exit_blk != NULL && exit_blk.Evaluate(pos, tf, mkt, bars, out_adv))
                  return(true);
              }
            return(false);
           }
         // Restart fail-safe: when active/bound child is unknown (-1), fall through to EXIT_ANY.
        }
      for(int i = 0; i < n; ++i)
        {
         IStrategy *child = m_entry_ref.ChildAt(i);
         if(child != NULL)
           {
            IExitSignalBlock *exit_blk = child.ExitBlock();
            ExitAdvice child_adv;
            if(exit_blk != NULL && exit_blk.Evaluate(pos, tf, mkt, bars, child_adv))
              {
               out_adv = child_adv;
               return(true);
              }
           }
        }
      return(false);
     }
  };

class CCompositeStrategy : public IStrategy
  {
private:
   string               m_name;
   CCompositeEntryBlock m_entry;
   CCompositeExitBlock  m_exit;

public:
   CCompositeStrategy() : m_name("COMPOSITE")
     {
      m_exit.Bind(GetPointer(m_entry), m_name + "_EXIT", EXIT_ACTIVE_CHILD);
     }

   void Configure(const string name,
                  const AggEntryMode entry_mode = AGG_PRIORITY,
                  const AggExitMode exit_mode = EXIT_ACTIVE_CHILD,
                  const int quorum_k = 2)
     {
      m_name = (name != "" ? name : "COMPOSITE");
      m_entry.Configure(m_name, entry_mode, quorum_k);
      m_exit.Bind(GetPointer(m_entry), m_name + "_EXIT", exit_mode);
     }

   bool AddChild(IStrategy *child) { return(m_entry.AddChild(child)); }
   void ClearChildren() { m_entry.ClearChildren(); m_exit.Reset(); }
   int  ChildCount() const { return(m_entry.ChildCount()); }
   int  ActiveChild() const { return(m_entry.ActiveChild()); }
   int  BoundChild() const { return(m_exit.BoundChild()); }
   void SetActiveChild(const int idx) { m_entry.SetActiveChild(idx); }

   string             Name() { return(m_name); }
   void               BindMagicBase(const ulong magic_base) { m_entry.SetMagicBase(magic_base); }
   void               Reset() { m_entry.Reset(); m_exit.Reset(); }
   IEntrySignalBlock *EntryBlock() { return(GetPointer(m_entry)); }
   IExitSignalBlock  *ExitBlock() { return(GetPointer(m_exit)); }
  };

#endif // STRATEGY_COMPOSITE_STRATEGY_MQH
