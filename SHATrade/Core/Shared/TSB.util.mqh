//+------------------------------------------------------------------+
//| TSB.util.mqh                                                     |
//| Pure magic hashing, ownership checks, UTC ISO time & formatters  |
//+------------------------------------------------------------------+
#ifndef TSB_UTIL_MQH
#define TSB_UTIL_MQH

#include "TSB.ids.mqh"
#include "TSB.types.mqh"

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
      return(base + (ulong)(hash % (uint)TSB_MAGIC_SPAN));
     }

   inline bool IsOwnedMagic(const ulong magic, const ulong base = TSB_MAGIC_BASE)
     {
      return(magic >= base && (magic - base) < (ulong)TSB_MAGIC_SPAN);
     }

   // Returns invariant position identifier when available (NETTING-safe), falling back to ticket.
   inline ulong PositionKey(const PositionInfo &pos)
     {
      return(pos.position_id > 0 ? pos.position_id : pos.ticket);
     }

   inline int TimeframeSeconds(const Timeframe tf)
     {
      return((int)tf);
     }

   // Pure UTC ISO-8601 formatter (zero platform TimeToString dependency).
   inline string TimeISO(const datetime value)
     {
      if(value <= 0)
         return("1970-01-01 00:00:00");
      const long total = (long)value;
      const long z     = (total / 86400) + 719468;
      const long era   = (z >= 0 ? z : z - 146096) / 146097;
      const long doe   = z - era * 146097;
      const long yoe   = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
      long       yr    = yoe + era * 400;
      const long doy   = doe - (365 * yoe + yoe / 4 - yoe / 100);
      const long mp    = (5 * doy + 2) / 153;
      const int  day   = (int)(doy - (153 * mp + 2) / 5 + 1);
      const int  mon   = (int)(mp + (mp < 10 ? 3 : -9));
      if(mon <= 2)
         yr++;
      const long sod = total % 86400;
      const int  hh  = (int)(sod / 3600);
      const int  mm  = (int)((sod % 3600) / 60);
      const int  ss  = (int)(sod % 60);
      return(StringFormat("%04d-%02d-%02d %02d:%02d:%02d", (int)yr, mon, day, hh, mm, ss));
     }

   inline long DayKey(const datetime value)
     {
      return((long)value / 86400);
     }

   // Pure UTC day-of-week: 0=Sunday .. 5=Friday .. 6=Saturday (1970-01-01 was Thursday=4).
   inline int DayOfWeek(const datetime value)
     {
      if(value <= 0)
         return(0);
      return((int)(((((long)value / 86400) + 4) % 7 + 7) % 7));
     }

   inline string SanitizeKey(const string raw)
     {
      string out = "";
      bool replaced = false;
      uint h = 2166136261u;
      const int n = StringLen(raw);
      for(int i = 0; i < n; ++i)
        {
         const uint ch = StringGetCharacter(raw, i);
         h ^= (ch & 0xFFu);
         h *= 16777619u;
         if(ch > 0xFFu)
           {
            h ^= ((ch >> 8) & 0xFFu);
            h *= 16777619u;
           }
         const bool ok = ((ch >= '0' && ch <= '9') ||
                          (ch >= 'A' && ch <= 'Z') ||
                          (ch >= 'a' && ch <= 'z') ||
                          ch == '_' || ch == '-');
         if(!ok)
            replaced = true;
         out += (ok ? StringSubstr(raw, i, 1) : "_");
        }
      if(out == "")
         return("DEFAULT");
      if(replaced)
         out += StringFormat("_%04X", (h & 0xFFFFu));
      return(out);
     }

   inline bool ParseUlong(const string raw, ulong &out)
     {
      out = 0;
      const int n = StringLen(raw);
      if(n <= 0)
         return(false);
      ulong acc = 0;
      for(int i = 0; i < n; ++i)
        {
         const uint ch = StringGetCharacter(raw, i);
         if(ch < '0' || ch > '9')
            return(false);
         const ulong d = (ulong)(ch - '0');
         if(acc > ((ULONG_MAX - d) / 10))
            return(false);
         acc = acc * 10 + d;
        }
      out = acc;
      return(true);
     }

   // V466-18: Strict finite decimal parser (rejects non-numeric text like "abc" that StringToDouble maps to 0.0).
   inline bool ParseDouble(const string raw, double &out)
     {
      out = 0.0;
      const int n = StringLen(raw);
      if(n <= 0)
         return(false);
      int i = 0;
      uint ch = StringGetCharacter(raw, i);
      if(ch == '+' || ch == '-')
        {
         i++;
         if(i >= n)
            return(false);
        }
      int digits = 0;
      bool seen_dot = false;
      bool seen_exp = false;
      int exp_digits = 0;
      for(; i < n; ++i)
        {
         ch = StringGetCharacter(raw, i);
         if(ch >= '0' && ch <= '9')
           {
            if(seen_exp)
               exp_digits++;
            else
               digits++;
           }
         else if(ch == '.' && !seen_dot && !seen_exp)
           {
            seen_dot = true;
           }
         else if((ch == 'e' || ch == 'E') && !seen_exp && digits > 0)
           {
            seen_exp = true;
            if(i + 1 < n)
              {
               const uint nxt = StringGetCharacter(raw, i + 1);
               if(nxt == '+' || nxt == '-')
                  i++;
              }
           }
         else
            return(false);
        }
      if(digits <= 0 || (seen_exp && exp_digits <= 0))
         return(false);
      const double v = StringToDouble(raw);
      if(v != v || (v - v) != 0.0)
         return(false);
      out = v;
      return(true);
     }

   // Strict signed 64-bit integer parser (rejects empty strings, whitespace, and trailing garbage).
   inline bool ParseLong(const string raw, long &out)
     {
      out = 0;
      const int n = StringLen(raw);
      if(n <= 0)
         return(false);
      int i = 0;
      bool neg = false;
      const uint first = StringGetCharacter(raw, 0);
      if(first == '-' || first == '+')
        {
         neg = (first == '-');
         i = 1;
         if(n == 1)
            return(false);
        }
      ulong acc = 0;
      const ulong lim = (neg ? (ulong)9223372036854775808ULL : (ulong)9223372036854775807ULL);
      for(; i < n; ++i)
        {
         const uint ch = StringGetCharacter(raw, i);
         if(ch < '0' || ch > '9')
            return(false);
         const ulong d = (ulong)(ch - '0');
         if(acc > (lim - d) / 10ULL)
            return(false);
         acc = acc * 10ULL + d;
        }
      if(neg)
         out = (acc == (ulong)9223372036854775808ULL ? (long)(-9223372036854775807LL - 1LL) : -(long)acc);
      else
         out = (long)acc;
      return(true);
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
      if((mask & HF_ReconcileMismatch) != 0) AppendHealthFlag(out, "RECON_MISMATCH");
      if((mask & HF_DailyDDReached)    != 0) AppendHealthFlag(out, "DAILY_DD");
      if((mask & HF_TotalDDReached)    != 0) AppendHealthFlag(out, "TOTAL_DD");
      if((mask & HF_ContractExpiring)  != 0) AppendHealthFlag(out, "EXPIRING");
      if((mask & HF_StateSaveFailed)   != 0) AppendHealthFlag(out, "STATE_SAVE_FAIL");
      if((mask & HF_DataStale)         != 0) AppendHealthFlag(out, "DATA_STALE");
      if((mask & HF_LatencyHigh)       != 0) AppendHealthFlag(out, "LATENCY");
      if((mask & HF_Disconnected)      != 0) AppendHealthFlag(out, "DISCONNECTED");
      if((mask & HF_TradeDisabled)     != 0) AppendHealthFlag(out, "TRADE_DISABLED");
      return(out == "" ? "UNKNOWN" : out);
     }
  }

#endif // TSB_UTIL_MQH
