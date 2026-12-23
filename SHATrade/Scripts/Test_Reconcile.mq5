//+------------------------------------------------------------------+
//| Test_Reconcile.mq5                                               |
//| Validates reconcile diffs, deferred brackets, latches, Kill gate |
//+------------------------------------------------------------------+
#include "../Platform/MT5/AdapterMT5.mqh"
#include "../Core/Execution/Execution.reconcile.mqh"
#include "../Core/Execution/ExecutionOMS.mqh"
#include "../Core/State/StateManager.mqh"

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
   PlatformMT5_Bind();
   Exec_ClearCache();

   // 1. Adopt orphan, purge ghost, sync external SL/TP, preserve deferred bracket (dynamic arrays).
   PositionInfo cache[];
   ArrayResize(cache, 2);
   cache[0].ticket                 = 10;
   cache[0].symbol                 = "EURUSD";
   cache[0].sl                     = 1.09000;
   cache[0].tp                     = 1.11000;
   cache[0].bracket_deferred       = true;
   cache[0].desired_sl             = 1.09500;
   cache[0].desired_tp             = 1.11500;
   cache[0].bracket_rearm_failures = 1;

   cache[1].ticket = 20;
   cache[1].symbol = "GBPUSD";

   PositionInfo broker[];
   ArrayResize(broker, 2);
   broker[0].ticket = 10;
   broker[0].symbol = "EURUSD";
   broker[0].sl     = 0.0;
   broker[0].tp     = 1.11000;

   broker[1].ticket = 30;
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

   // 2. Auto-clear deferred bracket once broker attaches matching SL & TP.
   broker[0].sl = 1.09500;
   broker[0].tp = 1.11500;
   ReconcileReport rep2;
   Exec_ReconcileDiff(cache, broker, rep2);
   Check(!cache[0].bracket_deferred && cache[0].bracket_rearm_failures == 0,
         "auto-clears deferred bracket once desired SL/TP exist on broker");

   // 3. Steady-state diff produces zero mismatches.
   ReconcileReport rep3;
   Exec_ReconcileDiff(cache, broker, rep3);
   Check(rep3.mismatches == 0 && rep3.adopted == 0 && rep3.purged == 0, "steady state has zero mismatches");

   // 4. Separate deferred registry: Exec_MarkBracketDeferred does NOT insert skeleton row into g_oms_positions.
   Exec_ClearCache();
   Exec_MarkBracketDeferred(555, "EURUSD", 1.09500, 1.11500, 1.09000, 1.11000);
   Check(Exec_PositionCount("") == 0, "Exec_MarkBracketDeferred does not insert zeroed skeleton row");

   // NETTING scale-in with pre-existing SL/TP (1.09000/1.11000) does NOT falsely auto-clear deferred bracket.
   PositionInfo net_b[];
   ArrayResize(net_b, 1);
   net_b[0].ticket = 555;
   net_b[0].symbol = "EURUSD";
   net_b[0].sl     = 1.09000;
   net_b[0].tp     = 1.11000;
   ReconcileReport rep_net;
   Exec_ReconcileDiff(g_oms_positions, net_b, rep_net);
   Check(rep_net.adopted == 1 && ArraySize(g_oms_positions) == 1 && g_oms_positions[0].bracket_deferred,
         "NETTING pre-existing SL/TP keeps deferred bracket pending and counts adoption");

   // 5. Pending order reconcile diff (dynamic arrays).
   OrderInfo o_cache[];
   ArrayResize(o_cache, 1);
   o_cache[0].ticket = 100;
   o_cache[0].symbol = "EURUSD";
   OrderInfo o_broker[];
   ArrayResize(o_broker, 1);
   o_broker[0].ticket = 200;
   o_broker[0].symbol = "GBPUSD";
   ReconcileReport o_rep;
   Exec_ReconcileOrdersDiff(o_cache, o_broker, o_rep);
   Check(o_rep.adopted == 1 && o_rep.purged == 1 && o_rep.open_orders == 1, "order diff adopts and purges");

   // 6. HealthFlag bitmask & strict HF_ErrorStorm latch.
   StateConfig scfg;
   scfg.error_storm_count = 2;
   scfg.max_daily_dd_pct  = 5.0;
   scfg.kill_on_daily_dd  = true;
   State_Init(scfg, 10000.0, (datetime)1700000000);
   State_AddHealth(HF_ErrorStorm);
   State_AddHealth(HF_SpreadTooWide);
   Check(State_HasHealth((uint)HF_ErrorStorm) && State_HasHealth((uint)HF_SpreadTooWide),
         "bitmask preserves concurrent health flags");
   State_ClearHealth(HF_SpreadTooWide);
   Check(State_HasHealth((uint)HF_ErrorStorm) && !State_HasHealth((uint)HF_SpreadTooWide),
         "clearing one flag keeps peer flag active");

   State_RecordSuccess();
   Check(State_HasHealth((uint)HF_ErrorStorm), "HF_ErrorStorm stays latched across State_RecordSuccess");
   State_ResetErrorStorm();
   Check(!State_HasHealth((uint)HF_ErrorStorm), "State_ResetErrorStorm clears latched HF_ErrorStorm");

   // 7. Kill-switch gating on Exec_PlaceEntry & Exec_AttachOrModify; close/cancel remain allowed.
   State_SetKill(true, "TEST_KILL");
   ExecPolicy pol;
   ExecRequest req;
   req.sig.symbol = "EURUSD";
   req.sig.side   = ES_Long;
   req.lots       = 0.10;
   ExecReport er = Exec_PlaceEntry(pol, req);
   Check(er.ret.code == RC_KILL_ACTIVE, "Exec_PlaceEntry rejects with RC_KILL_ACTIVE");

   RetInfo mr = Exec_AttachOrModify(10, "EURUSD", 1.09500, 1.11500);
   Check(mr.code == RC_KILL_ACTIVE, "Exec_AttachOrModify rejects with RC_KILL_ACTIVE");

   RetInfo clr = Exec_ClosePosition(ULONG_MAX, "EURUSD");
   Check(clr.code != RC_KILL_ACTIVE, "Exec_ClosePosition allowed during Kill");
   RetInfo cnr = Exec_CancelOrder(ULONG_MAX);
   Check(cnr.code == RC_SKIPPED && cnr.msg == "ORDER_NOT_FOUND",
         "Exec_CancelOrder allowed during Kill and skips missing order locally");

   // 7b. Exact 1e-8 tolerance and manual partial SL edit clearing deferred bracket.
   Check(Exec_IsBracketSatisfied(1.09499, 1.11500, 1.09500, 1.11500, 0.0, 0.0),
         "Exec_IsBracketSatisfied handles manual override");
   Check(!Exec_IsBracketSatisfied(1.09499, 1.11000, 1.09500, 1.11500, 1.09499, 1.11000),
         "Exec_IsBracketSatisfied 1e-8 tol distinguishes 1-point delta");
   Check(Exec_IsBracketSatisfied(1.09400, 0.0, 1.09500, 1.11500, 0.0, 0.0),
         "partial manual SL edit clears deferred bracket");

   // 8. Daily DD latches until next day rollover & kill_on_daily_dd triggers Kill.
   const datetime day1 = (datetime)1700000000;
   State_Init(scfg, 10000.0, day1);
   State_UpdateAccount(9400.0, day1 + 60);
   Check(State_HasHealth((uint)HF_DailyDDReached) && State_IsKillActive(),
         "Daily DD breach latches HF_DailyDDReached and sets Kill when enabled");
   State_UpdateAccount(9900.0, day1 + 120);
   Check(State_HasHealth((uint)HF_DailyDDReached), "Daily DD stays latched intraday");
   State_UpdateAccount(9900.0, day1 + 86400);
   Check(!State_HasHealth((uint)HF_DailyDDReached), "Daily DD clears on next day rollover");

   // 9. Netting position_id != ticket reconcile + multi-position BRK_FAILED does not steal existing pos bracket.
   Exec_ClearCache();
   PositionInfo nb_mut[];
   ArrayResize(nb_mut, 1);
   nb_mut[0].ticket      = 1001;
   nb_mut[0].position_id = 1001;
   nb_mut[0].symbol      = "MES";
   nb_mut[0].is_long     = true;
   nb_mut[0].volume      = 2.0;
   nb_mut[0].sl          = 4990.0;
   nb_mut[0].magic       = 900001;
   ReconcileReport r_mut1;
   Exec_ReconcileDiff(g_oms_positions, nb_mut, r_mut1);
   nb_mut[0].ticket = 1055; // netting ticket mutation while position_id stays 1001
   nb_mut[0].volume = 1.0;
   ReconcileReport r_mut2;
   Exec_ReconcileDiff(g_oms_positions, nb_mut, r_mut2);
   Check(r_mut2.adopted == 0 && r_mut2.purged == 0 && g_oms_positions[0].ticket == 1055 &&
         g_oms_positions[0].position_id == 1001,
         "netting ticket mutation keeps identity with 0 adopted/purged");

   Exec_ClearCache();
   PositionInfo hedge_b[];
   ArrayResize(hedge_b, 1);
   hedge_b[0].ticket = 201; hedge_b[0].position_id = 201; hedge_b[0].symbol = "EURUSD";
   hedge_b[0].is_long = true; hedge_b[0].sl = 1.09500; hedge_b[0].tp = 1.11000; hedge_b[0].magic = 900001;
   ReconcileReport rh1;
   Exec_ReconcileDiff(g_oms_positions, hedge_b, rh1);
   Exec_MarkUnverifiedBracket("EURUSD", 900001, true, 1.09600, 1.11200);
   ArrayResize(hedge_b, 2);
   hedge_b[1].ticket = 202; hedge_b[1].position_id = 202; hedge_b[1].symbol = "EURUSD";
   hedge_b[1].is_long = true; hedge_b[1].sl = 0.0; hedge_b[1].tp = 0.0; hedge_b[1].magic = 900001;
   ReconcileReport rh2;
   Exec_ReconcileDiff(g_oms_positions, hedge_b, rh2);
   Check(!g_oms_positions[0].bracket_deferred && g_oms_positions[1].bracket_deferred &&
         MathAbs(g_oms_positions[1].desired_sl - 1.09600) < 1e-8,
         "multi-position BRK_FAILED binds to new naked pos, never existing protected pos");

   State_SetKill(false, "");
   Exec_ClearCache();

   PrintFormat("Test_Reconcile SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
