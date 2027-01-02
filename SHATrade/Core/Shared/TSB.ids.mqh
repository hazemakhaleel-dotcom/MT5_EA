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
   HF_ReconcileMismatch = 4,
   HF_DailyDDReached    = 8,
   HF_DataStale         = 16,
   HF_LatencyHigh       = 32,
   HF_Disconnected      = 64,
   HF_TradeDisabled     = 128,
   HF_TotalDDReached    = 256,
   HF_ContractExpiring  = 512,
   HF_StateSaveFailed   = 1024,
   HF_SoftBrakeActive   = 2048
  };

// Platform-neutral return reasons so Core never branches on broker-specific numeric retcodes.
enum RetReason
  {
   RR_None           = 0,
   RR_AmbiguousSend  = 1,
   RR_PositionClosed = 2,
   RR_NoChanges      = 3,
   RR_MarketClosed   = 4,
   RR_OrderNotFound  = 5,
   RR_InvalidStops   = 6,
   RR_NoMoney        = 7,
   RR_SpreadTooWide  = 8
  };

enum AssetClass
  {
   AC_Auto    = 0,
   AC_Forex   = 1,
   AC_Futures = 2,
   AC_Stocks  = 3
  };

enum DistanceUnitMode
  {
   DU_Auto   = 0,
   DU_Points = 1,
   DU_Ticks  = 2
  };

enum TriggerPriceMode
  {
   TPM_BidAsk       = 0,
   TPM_LastOrBidAsk = 1
  };

enum AccountMarginMode
  {
   AM_Netting  = 0,
   AM_Hedging  = 1,
   AM_Exchange = 2
  };

enum SizingMode
  {
   SM_Floor     = 0,
   SM_ThreeZone = 1
  };

enum SectorId
  {
   SEC_Other  = 0,
   SEC_Metals = 1,
   SEC_Rates  = 2,
   SEC_FX     = 3,
   SEC_Grains = 4,
   SEC_Energy = 5
  };

struct RetInfo
  {
   RC        code;
   int       last_error;
   RetReason reason;
   string    msg;

   RetInfo()
     {
      Reset();
     }

   void Reset()
     {
      code       = RC_OK;
      last_error = 0;
      reason     = RR_None;
      msg        = "";
     }
  };

inline RetInfo RetOk(const string msg = "OK")
  {
   RetInfo r;
   r.code       = RC_OK;
   r.last_error = 0;
   r.reason     = RR_None;
   r.msg        = msg;
   return(r);
  }

inline RetInfo RetMake(const RC code, const int err, const string msg)
  {
   RetInfo r;
   r.code       = code;
   r.last_error = err;
   r.reason     = RR_None;
   r.msg        = msg;
   return(r);
  }

inline RetInfo RetMakeReason(const RC code, const int err, const RetReason reason, const string msg)
  {
   RetInfo r;
   r.code       = code;
   r.last_error = err;
   r.reason     = reason;
   r.msg        = msg;
   return(r);
  }

#define TSB_MAGIC_BASE ((ulong)900000)
#define TSB_MAGIC_SPAN ((ulong)100)

#endif // TSB_IDS_MQH
