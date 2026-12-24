//+------------------------------------------------------------------+
//| TestHarness.mqh                                                  |
//| Shared assertion counters and Check() helper for unit scripts    |
//+------------------------------------------------------------------+
#ifndef SHATRADE_SCRIPTS_TEST_HARNESS_MQH
#define SHATRADE_SCRIPTS_TEST_HARNESS_MQH

static int g_passed = 0;
static int g_failed = 0;

inline void Check(const bool cond, const string name)
  {
   if(cond)
     {
      g_passed++;
      Print("[PASS] ", name);
     }
   else
     {
      g_failed++;
      Print("[FAIL] ", name);
     }
  }

#endif
