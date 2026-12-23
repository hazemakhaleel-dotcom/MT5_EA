//+------------------------------------------------------------------+
//| Signals.types.mqh                                                |
//| Plug-and-play entry, exit, and unified strategy contracts        |
//+------------------------------------------------------------------+
#ifndef SIGNALS_TYPES_MQH
#define SIGNALS_TYPES_MQH

#include "../Shared/TSB.types.mqh"

// Plug-and-play entry signal interface (platform-neutral).
interface IEntrySignalBlock
  {
   string Name();
   int    RequiredBars();
   void   Reset();
   bool   Evaluate(const string symbol,
                   const Timeframe tf,
                   const MarketSnapshot &mkt,
                   const Bar &bars[],
                   EntrySignal &out_sig);
  };

// Plug-and-play exit signal interface (platform-neutral).
interface IExitSignalBlock
  {
   string Name();
   int    RequiredBars();
   void   Reset();
   bool   Evaluate(const PositionInfo &pos,
                   const Timeframe tf,
                   const MarketSnapshot &mkt,
                   const Bar &bars[],
                   ExitAdvice &out_adv);
  };

// Unified strategy bundle combining entry + exit + magic binding + reset.
interface IStrategy
  {
   string             Name();
   void               BindMagicBase(const ulong magic_base);
   void               Reset();
   IEntrySignalBlock *EntryBlock();
   IExitSignalBlock  *ExitBlock();
  };

#endif // SIGNALS_TYPES_MQH
