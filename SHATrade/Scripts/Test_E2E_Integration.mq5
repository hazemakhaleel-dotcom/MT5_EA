//+------------------------------------------------------------------+
//| Test_E2E_Integration.mq5                                         |
//| Multi-scenario end-to-end integration test (safe on live charts) |
//+------------------------------------------------------------------+
#include "../Include/TradingBlocks/Kernel/RuntimeKernel.mqh"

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

// Helper: build a synthetic series-ordered crossover bar array (rates[0]=newest).
void BuildCrossRates(const datetime base_bar,
                     const double base_px,
                     const int count,
                     const bool bull_cross,
                     MqlRates &rates[])
  {
   ArrayResize(rates, count);
   // Fill oldest -> newest so EMA/ATR are well-conditioned.
   for(int i = count - 1; i >= 0; --i)
     {
      const int age = i;
      double px = base_px;
      if(bull_cross)
        {
         // Downtrend into bar 2, sharp thrust on bar 1 to trigger fast>slow cross.
         px = (age >= 2) ? (base_px - (double)(count - age) * 0.00010) : (base_px + 0.00400);
        }
      else
        {
         // Uptrend into bar 2, sharp drop on bar 1 to trigger fast<slow cross.
         px = (age >= 2) ? (base_px + (double)(count - age) * 0.00010) : (base_px - 0.00400);
        }
      rates[i].time        = base_bar - (datetime)((long)age * 3600);
      rates[i].open        = px - 0.00010;
      rates[i].high        = px + 0.00035;
      rates[i].low         = px - 0.00035;
      rates[i].close       = px;
      rates[i].tick_volume = 100;
      rates[i].spread      = 10;
      rates[i].real_volume = 0;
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

   const string sym = (_Symbol != "" ? _Symbol : "EURUSD");
   const datetime t0 = (datetime)1700000000;

   // Scenario 1: Kernel lifecycle + safe paused init + plugin registration.
   CEntryEMACross   entry_ema;
   CExitEMACross    exit_ema;
   CExitMaxHoldBars exit_hold;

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
   ecfg.owned_magic   = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);

   entry_ema.ResetDedup();
   entry_ema.Configure(ecfg);
   exit_ema.ResetCache();
   exit_ema.Configure(ecfg);

   MaxHoldConfig hcfg;
   hcfg.max_hold_bars = 10;
   hcfg.owned_magic   = 0;
   exit_hold.Configure(hcfg);

   Signals_ClearEntries();
   Signals_ClearExits();
   Signals_RegisterEntry(GetPointer(entry_ema));
   Signals_RegisterExit(GetPointer(exit_ema));
   Signals_RegisterExit(GetPointer(exit_hold));

   KernelConfig kcfg;
   kcfg.Reset();
   kcfg.symbol                = sym;
   kcfg.timeframe             = PERIOD_H1;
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
         "S1: entry & exit plug-and-play registries wired");
   Check(Kernel_Tick(), "S1: Kernel_Tick runs cleanly while paused");

   // Scenario 2: once_per_bar prevents duplicate cross emissions on the same closed bar.
   MqlRates bull_rates[];
   BuildCrossRates(t0, 1.10000, 60, true, bull_rates);
   MarketSnapshot mkt;
   MakeSnap(sym, t0 + 10, bull_rates[0].close, bull_rates[0].close + 0.00010, true, mkt);

   EntrySignal sig1, sig2;
   const bool f1 = entry_ema.Evaluate(sym, PERIOD_H1, mkt, bull_rates, sig1);
   const bool f2 = entry_ema.Evaluate(sym, PERIOD_H1, mkt, bull_rates, sig2);
   Check(f1 && sig1.side == ES_Long && !f2,
         "S2: CEntryEMACross once_per_bar=true emits exactly once per cross bar");

   // With once_per_bar=false, same cross bar re-emits.
   ecfg.once_per_bar = false;
   entry_ema.ResetDedup();
   entry_ema.Configure(ecfg);
   const bool f3 = entry_ema.Evaluate(sym, PERIOD_H1, mkt, bull_rates, sig1);
   const bool f4 = entry_ema.Evaluate(sym, PERIOD_H1, mkt, bull_rates, sig2);
   Check(f3 && f4, "S2b: CEntryEMACross once_per_bar=false allows intrabar re-emit");

   // Scenario 3: CExitEMACross non-reverse vs reverse + bounded key cache across LONG->SHORT.
   MqlRates bear_rates[];
   BuildCrossRates(t0 + 3600, 1.10000, 60, false, bear_rates);
   PositionInfo pos;
   pos.ticket     = ULONG_MAX;
   pos.symbol     = sym;
   pos.is_long    = true;
   pos.open_price = 1.09800;
   pos.sl         = 1.09600;
   pos.tp         = 1.10400;
   pos.open_time  = t0;
   pos.magic      = ecfg.owned_magic;

   ExitAdvice adv_sig;
   Check(exit_ema.Evaluate(pos, PERIOD_H1, mkt, bear_rates, adv_sig) &&
         adv_sig.exit_now && adv_sig.reason == XR_Signal,
         "S3: CExitEMACross emits XR_Signal when allow_reverse=false");

   // Flip side on same bar & ticket: LONG cleared cache must NOT block SHORT exit on bull cross.
   ecfg.allow_reverse = true;
   exit_ema.ResetCache();
   exit_ema.Configure(ecfg);
   MqlRates bull_rates2[];
   BuildCrossRates(t0 + 7200, 1.10000, 60, true, bull_rates2);
   PositionInfo spos = pos;
   spos.is_long = false;
   ExitAdvice adv_rev;
   Check(exit_ema.Evaluate(spos, PERIOD_H1, mkt, bull_rates2, adv_rev) &&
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

   // Stale quote must still let PM_Step run without crashing or falsifying trailing decisions.
   MarketSnapshot stale_mkt = mkt;
   stale_mkt.data_valid = false;
   PMConfig pmcfg = kcfg.pm_cfg;
   PMStepResult pmres;
   PM_Step(sym, PERIOD_H1, stale_mkt, t0 + 100, pmcfg, pmres);
   Check(pmres.trails_executed == 0 && pmres.rearms_executed == 0,
         "S4d: stale quote skips quote-dependent trailing/re-arm cleanly");

   // Scenario 5: Adapter_PositionModifyByTicket returns RC_SKIPPED on closed/missing ticket.
   State_SetKill(false, "");
   RetInfo mod_missing = Adapter_PositionModifyByTicket(ULONG_MAX, 1.09500, 1.10500);
   Check(mod_missing.code == RC_SKIPPED,
         "S5: Adapter_PositionModifyByTicket returns RC_SKIPPED on missing ticket");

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
   const datetime bt1 = Adapter_BarTime(sym, PERIOD_H1, 1);
   const datetime bt0 = Adapter_BarTime(sym, PERIOD_H1, 0);
   if(bt1 > 0 && bt0 > bt1)
     {
      const int bs_exact  = Adapter_BarsSince(sym, PERIOD_H1, bt1, bt0);
      const int bs_midbar = Adapter_BarsSince(sym, PERIOD_H1, bt1 + 1, bt0 + 1);
      Check(bs_exact == 1 && bs_midbar == 1,
            "S8: Adapter_BarsSince returns 1 for both bar-open and mid-bar fills");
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
   Signals_ClearEntries();
   Signals_ClearExits();

   PrintFormat("Test_E2E_Integration SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
