//+------------------------------------------------------------------+
//| Test_Reconcile.mq5                                               |
//| Validates position/order reconcile diffs, HealthFlag, Kill gate  |
//+------------------------------------------------------------------+
#property script_show_inputs

#include "../Include/TradingBlocks/Execution/Execution.reconcile.mqh"
#include "../Include/TradingBlocks/Execution/ExecutionOMS.mqh"
#include "../Include/TradingBlocks/State/StateManager.mqh"

static int g_passed = 0;
static int g_failed = 0;

void Check(const bool cond, const string name)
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

void OnStart()
  {
   g_passed = 0;
   g_failed = 0;

   // 1. Adopt orphan, purge ghost, sync external SL/TP, preserve deferred bracket.
   PositionSnapshot cache[2];
   cache[0].ticket                 = 10;
   cache[0].symbol                 = "EURUSD";
   cache[0].sl                     = 1.09000;
   cache[0].tp                     = 1.11000;
   cache[0].bracket_deferred       = true;
   cache[0].desired_sl             = 1.09500;
   cache[0].desired_tp             = 1.11500;
   cache[0].bracket_rearm_failures = 1;

   cache[1].ticket = 20; // Ghost (closed externally)
   cache[1].symbol = "GBPUSD";

   PositionSnapshot broker[2];
   broker[0].ticket = 10;
   broker[0].symbol = "EURUSD";
   broker[0].sl     = 0.0;     // Changed externally, still missing SL -> keep deferred!
   broker[0].tp     = 1.11000;

   broker[1].ticket = 30;      // Orphan (opened externally)
   broker[1].symbol = "USDJPY";
   broker[1].sl     = 149.0;

   ReconcileReport rep;
   Exec_ReconcileDiff(cache, broker, rep);
   Check(rep.adopted == 1, "adopts orphan ticket 30");
   Check(rep.purged == 1, "purges ghost ticket 20");
   Check(rep.sltp_synced == 1, "detects external SL change on ticket 10");
   Check(rep.open_positions == 2 && rep.healed, "report open_positions=2 and healed=true");
   Check(cache[0].bracket_deferred && cache[0].bracket_rearm_failures == 1,
         "preserves deferred bracket metadata when SL still missing");

   // 2. Auto-clear deferred bracket once broker attaches SL & TP.
   broker[0].sl = 1.09500;
   broker[0].tp = 1.11500;
   ReconcileReport rep2;
   Exec_ReconcileDiff(cache, broker, rep2);
   Check(!cache[0].bracket_deferred && cache[0].bracket_rearm_failures == 0,
         "auto-clears deferred bracket once SL/TP exist on broker");

   // 3. Steady-state diff produces zero mismatches.
   ReconcileReport rep3;
   Exec_ReconcileDiff(cache, broker, rep3);
   Check(rep3.mismatches == 0 && rep3.adopted == 0 && rep3.purged == 0, "steady state has zero mismatches");

   // 4. Pending order reconcile diff.
   OrderSnapshot o_cache[1];
   o_cache[0].ticket = 100;
   o_cache[0].symbol = "EURUSD";
   OrderSnapshot o_broker[1];
   o_broker[0].ticket = 200;
   o_broker[0].symbol = "GBPUSD";
   ReconcileReport o_rep;
   Exec_ReconcileOrdersDiff(o_cache, o_broker, o_rep);
   Check(o_rep.adopted == 1 && o_rep.purged == 1 && o_rep.open_orders == 1, "order diff adopts and purges");

   // 5. HealthFlag bitmask does not clobber concurrent faults.
   State_Init(10000.0, (datetime)1700000000);
   State_AddHealth(HF_ErrorStorm);
   State_AddHealth(HF_SpreadTooWide);
   Check(State_HasHealth((uint)HF_ErrorStorm) && State_HasHealth((uint)HF_SpreadTooWide),
         "bitmask preserves concurrent health flags");
   State_ClearHealth(HF_SpreadTooWide);
   Check(State_HasHealth((uint)HF_ErrorStorm) && !State_HasHealth((uint)HF_SpreadTooWide),
         "clearing one flag keeps peer flag active");

   // 6. Kill-switch gating on Exec_PlaceEntry & Exec_AttachOrModify.
   State_SetKill(true, "TEST_KILL");
   ExecPolicy pol;
   ExecRequest req;
   req.cand.symbol = "EURUSD";
   req.cand.side   = ES_Long;
   req.lots        = 0.10;
   ExecReport er = Exec_PlaceEntry(pol, req);
   Check(er.ret.code == RC_KILL_ACTIVE, "Exec_PlaceEntry rejects with RC_KILL_ACTIVE");

   RetInfo mr = Exec_AttachOrModify(10, "EURUSD", 1.09500, 1.11500);
   Check(mr.code == RC_KILL_ACTIVE, "Exec_AttachOrModify rejects with RC_KILL_ACTIVE");

   RetInfo ms = Exec_AttachOrModify("EURUSD", 1.09500, 1.11500);
   Check(ms.code == RC_KILL_ACTIVE, "Exec_AttachOrModify(symbol) rejects with RC_KILL_ACTIVE");

   // Risk-reducing calls must NOT be blocked by Kill switch.
   RetInfo clr = Exec_ClosePosition(999999, "EURUSD");
   Check(clr.code != RC_KILL_ACTIVE, "Exec_ClosePosition allowed during Kill");
   RetInfo cnr = Exec_CancelOrder(999999);
   Check(cnr.code != RC_KILL_ACTIVE, "Exec_CancelOrder allowed during Kill");

   // Daily DD latches until next day rollover (no intraday flapping).
   const datetime day1 = (datetime)1700000000;
   State_Init(10000.0, day1);
   State_UpdateAccount(9400.0, 10000.0, 9400.0, day1 + 60); // 6% DD > 5% default
   Check(State_HasHealth((uint)HF_DailyDDReached), "Daily DD breach sets HF_DailyDDReached");
   State_UpdateAccount(9900.0, 10000.0, 9900.0, day1 + 120); // Rebound same day stays latched
   Check(State_HasHealth((uint)HF_DailyDDReached), "Daily DD stays latched intraday");
   State_UpdateAccount(9900.0, 10000.0, 9900.0, day1 + 86400); // Next day clears latch
   Check(!State_HasHealth((uint)HF_DailyDDReached), "Daily DD clears on next day rollover");

   // Clean up global test state.
   State_SetKill(false, "");
   State_SetHealth(HF_None);
   Exec_ClearCache();

   PrintFormat("Test_Reconcile SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
