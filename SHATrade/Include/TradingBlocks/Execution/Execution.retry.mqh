//+------------------------------------------------------------------+
//| Execution.retry.mqh                                              |
//| Retry classification and backoff helper                          |
//+------------------------------------------------------------------+
#ifndef EXECUTION_RETRY_MQH
#define EXECUTION_RETRY_MQH

#include "../Shared/TSB.ids.mqh"
#include "../Adapter/AdapterMQL5.mqh"

inline bool Exec_IsRetryable(const RC code)
  {
   return(code == RC_RETRYABLE);
  }

inline bool Exec_IsFatal(const RC code)
  {
   return(code == RC_FATAL || code == RC_KILL_ACTIVE);
  }

inline void Exec_RetryDelay(const int attempt, const int base_ms)
  {
   if(base_ms <= 0)
      return;
   const int mult = (attempt > 0 ? attempt : 1);
   Adapter_SleepMs((uint)(base_ms * mult));
  }

#endif // EXECUTION_RETRY_MQH
