//+------------------------------------------------------------------+
//| TSB.util.mqh                                                     |
//| Pure magic hashing, ownership checks, time & status formatters   |
//+------------------------------------------------------------------+
#ifndef TSB_UTIL_MQH
#define TSB_UTIL_MQH

#include "TSB.ids.mqh"

namespace TSB
  {
   inline ulong MagicBase(const ulong override_base = 0)
     {
      return(override_base > 0 ? override_base : TSB_MAGIC_BASE);
     }

   inline ulong MagicFor(const string strategy_tag, const ulong base = TSB_MAGIC_BASE)
     {
      uint hash = 0;
      const int length = StringLen(strategy_tag);
      for(int i = 0; i < length; ++i)
         hash = (hash * 131U) + (uint)StringGetCharacter(strategy_tag, i);
      return(base + (ulong)(hash & (uint)TSB_MAGIC_MASK));
     }

   inline bool IsOwnedMagic(const ulong magic, const ulong base = TSB_MAGIC_BASE)
     {
      return(magic >= base && magic <= (base + TSB_MAGIC_MASK));
     }

   inline string TimeISO(const datetime value)
     {
      string s = TimeToString(value, TIME_DATE | TIME_SECONDS);
      StringReplace(s, ".", "-");
      return(s);
     }

   inline long DayKey(const datetime value)
     {
      return((long)value / 86400);
     }

   inline string RCToString(const RC code)
     {
      switch(code)
        {
         case RC_OK:          return("OK");
         case RC_SKIPPED:     return("SKIPPED");
         case RC_RETRYABLE:   return("RETRYABLE");
         case RC_FATAL:       return("FATAL");
         case RC_KILL_ACTIVE: return("KILL_ACTIVE");
        }
      return("UNKNOWN");
     }

   inline void AppendHealthFlag(string &out, const string label)
     {
      if(out != "")
         out += "|";
      out += label;
     }

   inline string HealthMaskToString(const uint mask)
     {
      if(mask == 0)
         return("NONE");
      string out = "";
      if((mask & HF_SpreadTooWide)     != 0) AppendHealthFlag(out, "SPREAD");
      if((mask & HF_ErrorStorm)        != 0) AppendHealthFlag(out, "ERROR_STORM");
      if((mask & HF_TradeContextBusy)  != 0) AppendHealthFlag(out, "CONTEXT_BUSY");
      if((mask & HF_ReconcileMismatch) != 0) AppendHealthFlag(out, "RECON_MISMATCH");
      if((mask & HF_SlippageExcessive) != 0) AppendHealthFlag(out, "SLIPPAGE");
      if((mask & HF_DailyDDReached)    != 0) AppendHealthFlag(out, "DAILY_DD");
      if((mask & HF_DataStale)         != 0) AppendHealthFlag(out, "DATA_STALE");
      if((mask & HF_LatencyHigh)       != 0) AppendHealthFlag(out, "LATENCY");
      if((mask & HF_Disconnected)      != 0) AppendHealthFlag(out, "DISCONNECTED");
      return(out == "" ? "UNKNOWN" : out);
     }
  }

#endif // TSB_UTIL_MQH
