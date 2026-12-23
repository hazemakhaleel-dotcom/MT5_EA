//+------------------------------------------------------------------+
//| Test_E2E_Integration.mq5                                         |
//| Multi-scenario end-to-end integration test (safe on live charts) |
//+------------------------------------------------------------------+
#include "../Platform/MT5/AdapterMT5.mqh"
#include "../Core/Kernel/RuntimeKernel.mqh"
#include "../Strategies/EMACross/EMACrossStrategy.mqh"
#include "../Strategies/Common/MaxHoldExit.mqh"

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

// Helper: build a synthetic series-ordered crossover bar array (bars[0]=newest).
void BuildCrossBars(const datetime base_bar,
                    const double base_px,
                    const int count,
                    const bool bull_cross,
                    Bar &bars[])
  {
   ArrayResize(bars, count);
   for(int i = count - 1; i >= 0; --i)
     {
      const int age = i;
      double px = base_px;
      if(bull_cross)
         px = (age >= 2) ? (base_px - (double)(count - age) * 0.00010) : (base_px + 0.00400);
      else
         px = (age >= 2) ? (base_px + (double)(count - age) * 0.00010) : (base_px - 0.00400);

      bars[i].time   = base_bar - (datetime)((long)age * 3600);
      bars[i].open   = px - 0.00010;
      bars[i].high   = px + 0.00035;
      bars[i].low    = px - 0.00035;
      bars[i].close  = px;
      bars[i].volume = 100;
      bars[i].spread = 10;
     }
  }

void MakeSnap(const string sym,
              const datetime now,
              const double bid,
              const double ask,
              const bool valid,
              MarketSnapshot &mkt)
  {
   mkt.Reset();
   mkt.symbol                = sym;
   mkt.time                  = now;
   mkt.bid                   = bid;
   mkt.ask                   = ask;
   mkt.spread_pts            = (ask - bid) / 0.00001;
   mkt.broker_session_open   = true;
   mkt.session_open          = true;
   mkt.data_valid            = valid;
   mkt.account_mode          = AM_Hedging;
   mkt.meta.symbol           = sym;
   mkt.meta.digits           = 5;
   mkt.meta.point            = 0.00001;
   mkt.meta.tick_size        = 0.00001;
   mkt.meta.tick_value       = 1.0;
   mkt.meta.tick_value_loss  = 1.0;
   mkt.meta.contract_size    = 100000.0;
   mkt.meta.lot_step         = 0.01;
   mkt.meta.min_lot          = 0.01;
   mkt.meta.max_lot          = 10.0;
   mkt.meta.stop_level_pts   = 20;
   mkt.meta.freeze_level_pts = 10;
   mkt.meta.trading_allowed  = true;
  }

void OnStart()
  {
   g_passed = 0;
   g_failed = 0;
   PlatformMT5_Bind();

   const string sym = (_Symbol != "" ? _Symbol : "EURUSD");
   const datetime t0 = (datetime)1700000000;

   // Scenario 1: Kernel lifecycle + safe paused init + unified IStrategy registration.
   CEMACrossStrategy strat_ema;
   CExitMaxHoldBars  exit_hold;

   EMACrossConfig ecfg;
   ecfg.enable_entry  = true;
   ecfg.fast_ema      = 5;
   ecfg.slow_ema      = 12;
   ecfg.atr_period    = 5;
   ecfg.stop_atr_mult = 2.0;
   ecfg.take_atr_mult = 3.0;
   ecfg.min_strength  = 60;
   ecfg.once_per_bar  = true;
   ecfg.enable_exit   = true;
   ecfg.allow_reverse = false;
   strat_ema.Configure(ecfg);

   MaxHoldConfig hcfg;
   hcfg.max_hold_bars = 10;
   hcfg.owned_magic   = 0;
   exit_hold.Configure(hcfg);

   Signals_ClearAll();
   Signals_RegisterStrategy(GetPointer(strat_ema), TSB_MAGIC_BASE);
   Signals_RegisterExit(GetPointer(exit_hold));

   KernelConfig kcfg;
   kcfg.Reset();
   kcfg.symbol                = sym;
   kcfg.timeframe             = TF_H1;
   kcfg.start_paused          = true;
   kcfg.entry_on_new_bar_only = false;
   kcfg.log_to_file           = false;
   kcfg.magic_base            = TSB_MAGIC_BASE;
   kcfg.filter_magic          = true;
   kcfg.state_cfg.max_daily_dd_pct  = 5.0;
   kcfg.state_cfg.kill_on_daily_dd  = true;
   kcfg.state_cfg.error_storm_count = 2;

   Check(Kernel_Init(kcfg), "S1: Kernel_Init succeeds (paused safe mode)");
   Check(Signals_EntryBlockCount() == 1 && Signals_ExitBlockCount() == 2,
         "S1: IStrategy & standalone exit registries wired");
   Check(Kernel_Tick(), "S1: Kernel_Tick runs cleanly while paused");

   // Scenario 2: once_per_bar prevents duplicate cross emissions on the same closed bar.
   Bar bull_bars[];
   BuildCrossBars(t0, 1.10000, 60, true, bull_bars);
   MarketSnapshot mkt;
   MakeSnap(sym, t0 + 10, bull_bars[0].close, bull_bars[0].close + 0.00010, true, mkt);

   IEntrySignalBlock *entry_blk = strat_ema.EntryBlock();
   EntrySignal sig1, sig2;
   const bool f1 = entry_blk.Evaluate(sym, TF_H1, mkt, bull_bars, sig1);
   const bool f2 = entry_blk.Evaluate(sym, TF_H1, mkt, bull_bars, sig2);
   Check(f1 && sig1.side == ES_Long && !f2,
         "S2: CEntryEMACross once_per_bar=true emits exactly once per cross bar");

   ecfg.once_per_bar = false;
   strat_ema.Configure(ecfg);
   strat_ema.Reset();
   const bool f3 = entry_blk.Evaluate(sym, TF_H1, mkt, bull_bars, sig1);
   const bool f4 = entry_blk.Evaluate(sym, TF_H1, mkt, bull_bars, sig2);
   Check(f3 && f4, "S2b: CEntryEMACross once_per_bar=false allows intrabar re-emit");

   // Scenario 3: CExitEMACross non-reverse vs reverse + bounded key cache across LONG->SHORT.
   Bar bear_bars[];
   BuildCrossBars(t0 + 3600, 1.10000, 60, false, bear_bars);
   PositionInfo pos;
   pos.ticket     = ULONG_MAX;
   pos.symbol     = sym;
   pos.is_long    = true;
   pos.open_price = 1.09800;
   pos.sl         = 1.09600;
   pos.tp         = 1.10400;
   pos.open_time  = t0;
   pos.magic      = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);

   IExitSignalBlock *exit_blk = strat_ema.ExitBlock();
   ExitAdvice adv_sig;
   Check(exit_blk.Evaluate(pos, TF_H1, mkt, bear_bars, adv_sig) &&
         adv_sig.exit_now && adv_sig.reason == XR_Signal,
         "S3: CExitEMACross emits XR_Signal when allow_reverse=false");

   ecfg.allow_reverse = true;
   strat_ema.Configure(ecfg);
   strat_ema.Reset();
   Bar bull_bars2[];
   BuildCrossBars(t0 + 7200, 1.10000, 60, true, bull_bars2);
   PositionInfo spos = pos;
   spos.is_long = false;
   ExitAdvice adv_rev;
   Check(exit_blk.Evaluate(spos, TF_H1, mkt, bull_bars2, adv_rev) &&
         adv_rev.exit_now && adv_rev.reason == XR_Reverse &&
         adv_rev.reverse_side == ES_Long && adv_rev.reverse_sl_dist > 0.0,
         "S3b: CExitEMACross emits XR_Reverse with positive ATR distances");

   // Scenario 4: Wrong-side & deferred bracket lifecycle + manual partial edit + stale-tick PM.
   Check(Exec_CheckBracketGeometry(true, mkt.bid + 0.00020, 0.0, mkt) == BRK_CHK_INVALID,
         "S4: wrong-sided SL rejected INVALID");
   Check(Exec_CheckBracketGeometry(true, mkt.bid - 0.00010, mkt.bid + 0.00100, mkt) == BRK_CHK_DEFER,
         "S4: inside-StopLevel SL defers");
   Check(Exec_IsBracketSatisfied(1.09400, 0.0, 1.09500, 1.11500, 0.0, 0.0),
         "S4b: manual partial SL edit clears deferred bracket");
   Check(!Exec_IsBracketSatisfied(1.09499, 1.11000, 1.09500, 1.11500, 1.09499, 1.11000),
         "S4c: 1e-8 tol rejects unedited 1-pt drift");

   PositionInfo s4_broker[];
   ArrayResize(s4_broker, 1);
   s4_broker[0].ticket     = 99001;
   s4_broker[0].symbol     = sym;
   s4_broker[0].is_long    = true;
   s4_broker[0].volume     = 0.10;
   s4_broker[0].open_price = mkt.bid - 0.00200;
   s4_broker[0].sl         = mkt.bid - 0.00300;
   s4_broker[0].tp         = mkt.bid + 0.00300;
   s4_broker[0].magic      = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
   Exec_ClearCache();
   ReconcileReport s4_rep;
   Exec_ReconcileDiff(g_oms_positions, s4_broker, s4_rep);
   MarketSnapshot stale_mkt = mkt;
   stale_mkt.data_valid = false;
   PMConfig pmcfg = kcfg.pm_cfg;
   pmcfg.trail.mode                = PM_TRAIL_FIXED;
   pmcfg.trail.fixed_pts           = 100.0;
   pmcfg.trail.modify_throttle_sec = 0;
   PMStepResult pmres;
   PM_Step(sym, TF_H1, stale_mkt, t0 + 100, pmcfg, pmres);
   Check(pmres.trails_executed == 0 && pmres.rearms_executed == 0,
         "S4d: stale quote skips quote-dependent trailing/re-arm cleanly");
   Exec_ClearCache();

   // Scenario 5: Platform_ModifyPosition returns RC_SKIPPED on closed/missing ticket.
   State_SetKill(false, "");
   RetInfo mod_missing = Platform_ModifyPosition(ULONG_MAX, 1.09500, 1.10500);
   Check(mod_missing.code == RC_SKIPPED,
         "S5: Platform_ModifyPosition returns RC_SKIPPED on missing ticket");

   // Scenario 6: ErrorStorm latch -> forced exit safety -> manual reset.
   State_Init(kcfg.state_cfg, 10000.0, t0);
   State_RecordError(RetMake(RC_FATAL, 10016, "TEST_ERR_1"));
   State_RecordError(RetMake(RC_FATAL, 10016, "TEST_ERR_2"));
   Check(State_HasHealth((uint)HF_ErrorStorm), "S6: ErrorStorm latches after threshold");
   State_RecordSuccess();
   Check(State_HasHealth((uint)HF_ErrorStorm), "S6b: ErrorStorm stays latched across success");
   Kernel_ResetErrorStorm("E2E_RESET");
   Check(!State_HasHealth((uint)HF_ErrorStorm), "S6c: Kernel_ResetErrorStorm clears latch");

   // Scenario 7: Daily DD -> Kill escalation -> Kill gate blocks entries -> ClearKill + day rollover.
   State_UpdateAccount(9400.0, t0 + 60);
   Check(State_HasHealth((uint)HF_DailyDDReached) && State_IsKillActive(),
         "S7: Daily DD breach escalates to Kill");
   ExecPolicy epol;
   ExecRequest ereq;
   ereq.sig.symbol = sym;
   ereq.sig.side   = ES_Long;
   ereq.lots       = 0.10;
   ExecReport krep = Exec_PlaceEntry(epol, ereq);
   Check(krep.ret.code == RC_KILL_ACTIVE, "S7b: Kill blocks Exec_PlaceEntry");
   Kernel_ClearKill("E2E_RESUME");
   Check(!State_IsKillActive(), "S7c: Kernel_ClearKill disarms Kill");
   State_UpdateAccount(9900.0, t0 + 86400);
   Check(!State_HasHealth((uint)HF_DailyDDReached), "S7d: Daily DD clears on day rollover");

   // Scenario 8: Mid-bar BarsSince accuracy (on live chart history if available).
   const datetime bt1 = Platform_GetBarTime(sym, TF_H1, 1);
   const datetime bt0 = Platform_GetBarTime(sym, TF_H1, 0);
   if(bt1 > 0 && bt0 > bt1)
     {
      const int bs_exact  = Platform_GetBarsSince(sym, TF_H1, bt1, bt0);
      const int bs_midbar = Platform_GetBarsSince(sym, TF_H1, bt1 + 1, bt0 + 1);
      Check(bs_exact == 1 && bs_midbar == 1,
            "S8: Platform_GetBarsSince returns 1 for both bar-open and mid-bar fills");
     }
   else
     {
      PrintFormat("[INFO] S8 skipped (insufficient H1 bars on %s)", sym);
     }

   // Scenario 9: Multi-signal strength priority + Portfolio tie-break + HEDGING/NETTING cap.
   OrderIntent intents[];
   ArrayResize(intents, 2);
   intents[0].sig.symbol         = "EURUSD";
   intents[0].sig.side           = ES_Long;
   intents[0].sig.strength_0_100 = 80;
   intents[0].sig.strategy_tag   = "LOW_RR";
   intents[0].sizing.ret         = RetOk("OK");
   intents[0].sizing.lots        = 0.10;
   intents[0].sizing.rr          = 1.6;
   intents[1] = intents[0];
   intents[1].sig.symbol         = "GBPUSD";
   intents[1].sig.strategy_tag   = "HIGH_RR";
   intents[1].sizing.rr          = 2.8;

   PositionInfo no_pos[];
   OrderInfo    no_ord[];
   OrderIntent  approved[];
   PortfolioState ps;
   ps.max_concurrent       = 1;
   ps.max_per_symbol       = 1;
   ps.allow_hedging_symbol = false;
   const int app_cnt = Portfolio_SelectIntents(intents, ps, no_pos, no_ord, approved);
   Check(app_cnt == 1 && approved[0].sig.strategy_tag == "HIGH_RR",
         "S9: Portfolio selects higher RR on strength tie");

   Kernel_Deinit(0);
   Signals_ClearAll();

   PrintFormat("Test_E2E_Integration SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
