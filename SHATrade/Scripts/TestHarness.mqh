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

inline bool RequireSafeTestEnv(const string script_name)
  {
   if(MQLInfoInteger(MQL_TESTER) != 0)
      return(true);
   if((ENUM_ACCOUNT_TRADE_MODE)AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO)
      return(true);
   Print("[ABORT] ", script_name, " refused to run on non-demo live account");
   return(false);
  }

#endif
