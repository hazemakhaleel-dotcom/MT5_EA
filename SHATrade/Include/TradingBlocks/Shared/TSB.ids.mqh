//+------------------------------------------------------------------+
//| TSB.ids.mqh                                                      |
//| Core return codes, health bitmask flags, account mode, constants |
//+------------------------------------------------------------------+
#ifndef TSB_IDS_MQH
#define TSB_IDS_MQH

// Return codes used across every SHATrade block.
enum RC
  {
   RC_OK          = 0,
   RC_SKIPPED     = 1,
   RC_RETRYABLE   = 2,
   RC_FATAL       = 3,
   RC_KILL_ACTIVE = 4
  };

// Bitmask health flags so concurrent faults never overwrite each other.
enum HealthFlag
  {
   HF_None              = 0,
   HF_SpreadTooWide     = 1,
   HF_ErrorStorm        = 2,
   HF_TradeContextBusy  = 4,
   HF_ReconcileMismatch = 8,
   HF_SlippageExcessive = 16,
   HF_DailyDDReached    = 32,
   HF_DataStale         = 64,
   HF_LatencyHigh       = 128,
   HF_Disconnected      = 256
  };

enum AccountMarginMode
  {
   AM_Netting  = 0,
   AM_Hedging  = 1,
   AM_Exchange = 2
  };

struct RetInfo
  {
   RC     code;
   int    last_error;
   string msg;

   RetInfo()
     : code(RC_OK),
       last_error(0),
       msg("")
     {
     }

   void Reset()
     {
      code       = RC_OK;
      last_error = 0;
      msg        = "";
     }
  };

inline RetInfo RetOk(const string msg = "OK")
  {
   RetInfo r;
   r.code       = RC_OK;
   r.last_error = 0;
   r.msg        = msg;
   return(r);
  }

inline RetInfo RetMake(const RC code, const int err, const string msg)
  {
   RetInfo r;
   r.code       = code;
   r.last_error = err;
   r.msg        = msg;
   return(r);
  }

const ulong TSB_MAGIC_BASE = 900000;
const ulong TSB_MAGIC_MASK = 0x00FFFFFF;

#endif // TSB_IDS_MQH
