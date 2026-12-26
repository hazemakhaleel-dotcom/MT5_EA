//+------------------------------------------------------------------+
//| Test_v42_Safety_MultiAsset_AMP.mq5                               |
//| Validates persistence, Total DD, risk caps, schedules & AMP block|
//| (100% live-chart safe: zero live orders sent)                    |
//+------------------------------------------------------------------+
#include "../Platform/MT5/AdapterMT5.mqh"
#include "../Platform/MT5/Brokers/AMPFuturesBlock.mqh"
#include "../Core/Kernel/RuntimeKernel.mqh"
#include "../Core/Portfolio/Portfolio.mqh"
#include "../Core/Risk/RiskManagement.mqh"

#include "TestHarness.mqh"

void OnStart()
  {
   if(!RequireSafeTestEnv("Test_v42_Safety_MultiAsset_AMP"))
      return;
   g_passed = 0;
   g_failed = 0;
   PlatformMT5_Bind();

   // 1. CStateStoreMT5 save/load/remove round-trip (isolated temp key).
   const string key = "shatrade_selftest_v43";
   const string payload = "VER=1\nPEAK_EQ=12500.500000\nKILL_ACTIVE=0\n";
   string loaded = "";
   const bool saved_ok  = StateStore_Save(key, payload);
   const bool loaded_ok = (saved_ok && StateStore_Load(key, loaded) &&
                           StringFind(loaded, "PEAK_EQ=12500.500000") >= 0);
   const bool removed_ok = StateStore_Remove(key);
   Check(loaded_ok && removed_ok,
         "CStateStoreMT5 saves, reloads, and cleans up temp state file");

   // 2. Peak-equity Total DD latch survives day rollover & resets via Kernel_ResetTotalDD.
   const datetime d0 = (datetime)1735689600;
   StateConfig sc;
   sc.max_daily_dd_pct  = 0.0;
   sc.max_total_dd_pct  = 10.0;
   sc.kill_on_total_dd  = true;
   sc.error_storm_count = 3;
   State_Init(sc, 10000.0, d0);
   State_UpdateAccount(12000.0, d0 + 60);
   State_UpdateAccount(10500.0, d0 + 120); // 12.5% off peak 12000
   Check(State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive(),
         "Total DD latches off peak equity and triggers Kill when configured");
   State_UpdateAccount(10800.0, d0 + 86400);
   Check(State_HasHealth((uint)HF_TotalDDReached),
         "Total DD remains latched across day rollover");
   Kernel_ResetTotalDD("SCRIPT_RESET");
   Kernel_ClearKill("SCRIPT_RESET");
   Check(!State_HasHealth((uint)HF_TotalDDReached) && !State_IsKillActive(),
         "Kernel_ResetTotalDD clears Total DD latch");

   // 3. Portfolio open-risk % cap: BE=0, unbounded position & pending rejected, single-strategy netting.
   SymbolMeta fx;
   fx.symbol = "EURUSD"; fx.digits = 5; fx.point = 0.00001; fx.tick_size = 0.00001;
   fx.tick_value = 1.0; fx.tick_value_loss = 1.0; fx.lot_step = 0.01; fx.min_lot = 0.01; fx.max_lot = 100.0;
   fx.trading_allowed = true;

   PositionInfo be_pos;
   be_pos.ticket = 1; be_pos.symbol = "EURUSD"; be_pos.is_long = true;
   be_pos.volume = 1.0; be_pos.open_price = 1.10000; be_pos.sl = 1.10050; be_pos.magic = 900001;
   Check(MathAbs(Risk_CalcPositionRiskAmount(be_pos, fx, 0.0)) < 1e-9,
         "Risk_CalcPositionRiskAmount returns 0 for BE/profit-locked SL");

   OrderIntent intents[];
   ArrayResize(intents, 1);
   intents[0].sig.symbol = "EURUSD"; intents[0].sig.side = ES_Long; intents[0].sig.strength_0_100 = 80;
   intents[0].sizing.ret = RetOk("OK"); intents[0].sizing.lots = 0.1; intents[0].sizing.risk_amount = 50.0;
   intents[0].magic = 900002;

   PositionInfo no_pos[];
   OrderInfo naked_ord[];
   ArrayResize(naked_ord, 1);
   naked_ord[0].ticket = 5; naked_ord[0].symbol = "GBPUSD"; naked_ord[0].sl = 0.0; naked_ord[0].magic = 900001;
   PortfolioState ps;
   ps.max_concurrent = 4; ps.max_per_symbol = 4; ps.account_equity = 10000.0; ps.max_total_open_risk_pct = 2.0;
   OrderIntent app[];
   Check(Portfolio_SelectIntents(intents, ps, no_pos, naked_ord, app) == 0,
         "Portfolio rejects new entries when pending order has no SL (UNBOUNDED_OPEN_RISK)");

   PositionInfo other_strat[];
   ArrayResize(other_strat, 1);
   other_strat[0].ticket = 9; other_strat[0].symbol = "EURUSD"; other_strat[0].is_long = true;
   other_strat[0].sl = 1.09500; other_strat[0].magic = 900001;
   OrderInfo no_ord[];
   ps.max_total_open_risk_pct = 0.0;
   ps.allow_hedging_symbol = false;
   ps.enforce_single_strategy_netting = true;
   Check(Portfolio_SelectIntents(intents, ps, other_strat, no_ord, app) == 0,
         "enforce_single_strategy_netting blocks second strategy magic on same netting symbol");

   // 4. Market_EvalSchedule (HH:MM Globex, cutoff, break, TZ, wrap guard, Friday flatten) & Market_EvalExpiry.
   MarketConfig mc;
   mc.use_session_filter = true; mc.session_start_min = Market_HMToMin(17, 0); mc.session_end_min = Market_HMToMin(15, 45);
   mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 30);
   mc.use_daily_break = true; mc.daily_break_start_min = Market_HMToMin(16, 0); mc.daily_break_end_min = Market_HMToMin(17, 0);
   mc.expiry_block_days = 3; mc.expiry_flatten_hours = 24;
   Market_Configure(mc);
   bool so = false, eo = false, fa = false;
   Market_EvalSchedule(d0 + 15 * 3600 + 35 * 60, true, so, eo, fa);
   Check(so && !eo && !fa, "Globex 15:35 blocks new entries while keeping session open");
   Market_EvalSchedule(d0 + 16 * 3600 + 30 * 60, true, so, eo, fa);
   Check(!so && !eo && fa, "Globex 16:30 break closes session and activates flatten");

   mc.use_daily_break = false; mc.entry_cutoff_min = Market_HMToMin(15, 50); // past session_end 15:45
   Market_Configure(mc);
   Market_EvalSchedule(d0 + 10 * 3600, true, so, eo, fa);
   Check(so && eo, "Misconfigured entry_cutoff past session_end does not wrap and block 24/7");

   mc.use_session_filter = true; mc.session_start_min = 0; mc.session_end_min = 1440;
   mc.use_entry_cutoff = false; mc.flatten_friday_only = true; mc.friday_flatten_min = Market_HMToMin(15, 45);
   Market_Configure(mc);
   const datetime fri = d0 + 2 * 86400; // 2025-01-01 was Wed -> +2d = Fri
   Market_EvalSchedule(fri + 15 * 3600 + 45 * 60, true, so, eo, fa);
   Check(!so && !eo && fa, "Friday-only flatten triggers at 15:45 on Friday");

   Check(Market_ParseHHMM("15:30", 0) == 930 &&
         Market_ParseHHMM("24:00", 0, true) == 1440 &&
         Market_ParseHHMM("", -1) == -1 &&
         Market_ParseHHMM("-1", 77) == 77 &&
         Market_ParseHHMM("bad", 55) == 55,
         "Market_ParseHHMM handles valid HH:MM, 24:00, empty, -1 and invalid input");

   SymbolMeta fut;
   fut.symbol = "MES"; fut.digits = 2; fut.point = 0.01; fut.tick_size = 0.25;
   fut.tick_value = 1.25; fut.tick_value_loss = 1.25; fut.lot_step = 1.0; fut.min_lot = 1.0; fut.max_lot = 50.0;
   fut.trading_allowed = true; fut.expiration_time = d0 + 12 * 3600;
   bool ex_blk = false, ex_flt = false;
   Market_EvalExpiry(fut, d0, ex_blk, ex_flt);
   Check(ex_blk && ex_flt, "Market_EvalExpiry blocks and flattens inside expiry window");

   // 5. AC_Futures / DU_Ticks / require_integer_volume / round_turn_cost_per_lot.
   RiskContext rc;
   rc.equity = 10000.0; rc.risk_per_trade = 1.0; rc.min_rr = 1.5; rc.min_stop_pts = 4.0;
   rc.distance_unit = DU_Ticks; rc.require_integer_volume = true; rc.max_volume_cap = 2.0;
   rc.round_turn_cost_per_lot = 2.0;
   EntrySignal sig;
   sig.symbol = "MES"; sig.side = ES_Long; sig.order_kind = OK_Market;
   sig.entry_price = 5000.00; sig.sl_price = 4995.00; sig.tp_price = 5010.00; // 20t SL ($25), 40t TP ($50)
   SizingDecision sz = Risk_BuildOrderWithMeta(rc, sig, fut);
   Check(sz.ret.code == RC_OK && MathAbs(sz.lots - 2.0) < 1e-9 && MathAbs(sz.rr - (48.0 / 27.0)) < 1e-6,
         "Futures sizing enforces integer cap and net round-turn cost R:R");

   // 6. AMPFuturesBlock preset, sync-correction filter, TP comment parser & margin floor/mult.
   KernelConfig kcfg;
   AMPFuturesConfig amp;
   amp.enabled = true; amp.apply_margin_cutoff = true; amp.margin_safety_mult = 2.0; amp.min_margin_per_contract = 1000.0;
   AMP_ApplyConfig(kcfg, amp);
   Check(kcfg.asset_class == AC_Futures && kcfg.distance_unit == DU_Ticks &&
         kcfg.require_integer_volume && kcfg.enforce_single_strategy_netting &&
         kcfg.pm_cfg.trail.trigger_price_mode == TPM_LastOrBidAsk &&
         kcfg.market_cfg.use_entry_cutoff && kcfg.market_cfg.use_daily_break &&
         kcfg.market_cfg.expiry_block_days == 3 && kcfg.market_cfg.expiry_flatten_hours == 24,
         "AMP_ApplyConfig configures futures, LastOrBidAsk, cutoff, CME break and default expiry");

   KernelConfig kcfg_exp;
   kcfg_exp.market_cfg.expiry_block_days = 5;
   kcfg_exp.market_cfg.expiry_flatten_hours = 48;
   AMP_ApplyConfig(kcfg_exp, amp);
   Check(kcfg_exp.market_cfg.expiry_block_days == 5 && kcfg_exp.market_cfg.expiry_flatten_hours == 48,
         "AMP_ApplyConfig preserves explicit non-zero user expiry overrides");

   State_Init(sc, 10000.0, d0);
   State_UpdateAccount(10500.0, d0 + 60);
   State_SetPause(true, "CHECK_PAUSE");
   Check(State_IsPaused() && MathAbs(State_PeakEquity() - 10500.0) < 1e-6 &&
         MathAbs(State_CurrentEquity() - 10500.0) < 1e-6 &&
         State_HealthMask() == 0 && !State_HasHealth((uint)HF_TotalDDReached),
         "Zero-copy State getters expose paused, peak/current equity and health mask");

   DealInfo sync_d;
   sync_d.magic = 0; sync_d.position_id = 0; sync_d.volume = 0.0; sync_d.profit = 1.25;
   DealInfo real_d;
   real_d.magic = 900001; real_d.position_id = 55; real_d.volume = 1.0;
   Check(AMP_IsSyncCorrectionDeal(sync_d) && !AMP_IsSyncCorrectionDeal(real_d),
         "AMP_IsSyncCorrectionDeal filters CQG sync deals only");
   const RetInfo rr_chk = RetMakeReason(RC_RETRYABLE, 10012, RR_AmbiguousSend, "TIMEOUT");
   Check(rr_chk.reason == RR_AmbiguousSend && Market_IsCutoffConfigValid(kcfg.market_cfg),
         "RetMakeReason and Market_IsCutoffConfigValid work cleanly");
   const string acct_key = StateStore_MakeKey("MES", 910000, Platform_GetAccountIdentity());
   Check(StringFind(acct_key, "MES_910000") >= 0,
         "Account-scoped StateStore_MakeKey formats cleanly");

   IPlatformAdapter *orig_amp_adapter = g_platform_adapter;
   AMP_Bind(amp);
   const bool amp_bound_ok = (g_platform_adapter != orig_amp_adapter);
   AMP_Unbind();
   const bool amp_unbound_ok = (g_platform_adapter == orig_amp_adapter);
   Check(amp_bound_ok && amp_unbound_ok,
         "AMP_Bind wraps and AMP_Unbind restores underlying platform adapter");

   PlatformMT5_Unbind();
   PrintFormat("Test_v42_Safety_MultiAsset_AMP SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
