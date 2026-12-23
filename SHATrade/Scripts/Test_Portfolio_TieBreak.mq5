//+------------------------------------------------------------------+
//| Test_Portfolio_TieBreak.mq5                                      |
//| Validates Risk sizing math, margin checks & Portfolio tie-break  |
//+------------------------------------------------------------------+
#include "../Platform/MT5/AdapterMT5.mqh"
#include "../Core/Risk/RiskManagement.mqh"
#include "../Core/Portfolio/Portfolio.mqh"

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

   // Setup synthetic CFD/FX meta where tick_size != point to catch unit bugs.
   SymbolMeta meta;
   meta.symbol          = "EURUSD";
   meta.digits          = 5;
   meta.point           = 0.00001;
   meta.tick_size       = 0.00010;
   meta.tick_value      = 10.0;
   meta.tick_value_loss = 10.0;
   meta.lot_step        = 0.01;
   meta.min_lot         = 0.01;
   meta.max_lot         = 10.0;
   meta.trading_allowed = true;

   RiskContext rc;
   rc.equity               = 10000.0;
   rc.margin_free          = 10000.0;
   rc.risk_per_trade       = 1.0;   // $100 max risk
   rc.min_rr               = 1.5;
   rc.min_stop_pts         = 100.0; // 100 points = 0.00100 (10 ticks)
   rc.max_margin_usage_pct = 50.0;
   rc.distance_unit        = DU_Points;

   // 1. Valid long: SL 104 pts below entry rounds to 1.09900 (10 ticks = $100/lot -> 1.00 lot).
   EntrySignal c_ok;
   c_ok.symbol         = "EURUSD";
   c_ok.side           = ES_Long;
   c_ok.order_kind     = OK_Market;
   c_ok.entry_price    = 1.10000;
   c_ok.sl_price       = 1.09896;
   c_ok.tp_price       = 1.10200; // RR = 2.0
   c_ok.strength_0_100 = 80;

   SizingDecision sz_ok = Risk_BuildOrderWithMeta(rc, c_ok, meta);
   Check(sz_ok.ret.code == RC_OK && MathAbs(sz_ok.lots - 1.00) < 1e-6, "valid long accepted with 1.00 lot");
   Check(MathAbs(sz_ok.rr - 2.0) < 1e-6, "RR computed as 2.0");

   // 2. Floor-to-step check: SL = 11 ticks -> risk_per_lot = $110 -> raw = 0.9090 -> floors to 0.90.
   EntrySignal c_floor = c_ok;
   c_floor.sl_price = 1.09890;
   c_floor.tp_price = 1.10220; // RR = 2.0
   SizingDecision sz_floor = Risk_BuildOrderWithMeta(rc, c_floor, meta);
   Check(sz_floor.ret.code == RC_OK && MathAbs(sz_floor.lots - 0.90) < 1e-6, "lots floored to 0.90 (never rounded up)");

   // 2b. Valid short + zero risk_per_trade + invalid side/kind checks.
   EntrySignal c_short;
   c_short.symbol      = "EURUSD";
   c_short.side        = ES_Short;
   c_short.order_kind  = OK_Market;
   c_short.entry_price = 1.10000;
   c_short.sl_price    = 1.10100;
   c_short.tp_price    = 1.09800;
   Check(Risk_BuildOrderWithMeta(rc, c_short, meta).ret.code == RC_OK, "valid short accepted");

   RiskContext rc_zero = rc;
   rc_zero.risk_per_trade = 0.0;
   Check(Risk_BuildOrderWithMeta(rc_zero, c_ok, meta).ret.code == RC_SKIPPED, "zero risk_per_trade rejected");

   EntrySignal c_noside = c_ok;
   c_noside.side = ES_None;
   Check(Risk_BuildOrderWithMeta(rc, c_noside, meta).ret.code == RC_SKIPPED, "ES_None side rejected");

   EntrySignal c_stoplim = c_ok;
   c_stoplim.order_kind = OK_StopLimit;
   Check(Risk_BuildOrderWithMeta(rc, c_stoplim, meta).ret.msg == "UNSUPPORTED_ORDER_TYPE", "OK_StopLimit rejected");

   // 3. Inverted SL/TP rejected.
   EntrySignal c_inv_sl = c_ok;
   c_inv_sl.sl_price = 1.10100;
   Check(Risk_BuildOrderWithMeta(rc, c_inv_sl, meta).ret.code == RC_SKIPPED, "inverted long SL rejected");

   EntrySignal c_inv_tp = c_ok;
   c_inv_tp.tp_price = 1.09900;
   Check(Risk_BuildOrderWithMeta(rc, c_inv_tp, meta).ret.code == RC_SKIPPED, "inverted long TP rejected");

   // 4. Stop too tight checked in meta.point (50 pts < 100 pts, though 5 ticks).
   EntrySignal c_tight = c_ok;
   c_tight.sl_price = 1.09950;
   c_tight.tp_price = 1.10150;
   SizingDecision sz_tight = Risk_BuildOrderWithMeta(rc, c_tight, meta);
   Check(sz_tight.ret.code == RC_SKIPPED && sz_tight.ret.msg == "STOP_TOO_TIGHT", "min stop uses meta.point");

   // 5. Low RR and below min_lot rejected.
   EntrySignal c_low_rr = c_ok;
   c_low_rr.sl_price = 1.09900;
   c_low_rr.tp_price = 1.10100;
   SizingDecision sz_rr = Risk_BuildOrderWithMeta(rc, c_low_rr, meta);
   Check(sz_rr.ret.code == RC_SKIPPED && sz_rr.ret.msg == "RR_TOO_LOW", "RR below min rejected");

   RiskContext rc_tiny = rc;
   rc_tiny.equity = 1.0;
   SizingDecision sz_tiny = Risk_BuildOrderWithMeta(rc_tiny, c_floor, meta);
   Check(sz_tiny.ret.code == RC_SKIPPED && sz_tiny.ret.msg == "SIZE_BELOW_MIN", "below min_lot rejected");

   // 6. Margin checks: margin_free <= 0 rejected; pending order margin check succeeds; cumulative deduction.
   const string live_sym = (_Symbol != "" ? _Symbol : "EURUSD");
   SymbolMeta live_meta;
   const bool live_ok = Platform_GetSymbolMeta(live_sym, live_meta);
   if(live_ok && live_meta.trading_allowed)
     {
      TickInfo live_tick;
      const double live_px = (Platform_GetTick(live_sym, live_tick) && live_tick.ask > 0.0) ? live_tick.ask : 1.10000;
      const double dist_sl = MathMax(rc.min_stop_pts * live_meta.point * 2.0,
                                     (live_meta.tick_size > 0.0 ? live_meta.tick_size : live_meta.point) * 10.0);
      EntrySignal c_live;
      c_live.symbol         = live_sym;
      c_live.side           = ES_Long;
      c_live.order_kind     = OK_Market;
      c_live.entry_price    = live_px;
      c_live.sl_price       = live_px - dist_sl;
      c_live.tp_price       = live_px + (dist_sl * 2.0);
      c_live.strength_0_100 = 80;

      RiskContext rc_live = rc;
      rc_live.equity               = 100000.0;
      rc_live.margin_free          = 100000.0;
      rc_live.max_margin_usage_pct = 50.0;

      RiskContext rc_nomarg = rc_live;
      rc_nomarg.margin_free = 0.0;
      SizingDecision sz_nomarg = Risk_BuildOrder(rc_nomarg, c_live);
      Check(sz_nomarg.ret.code == RC_SKIPPED && sz_nomarg.ret.msg == "INSUFFICIENT_MARGIN",
            "margin_free <= 0 rejected");

      EntrySignal c_pend = c_live;
      c_pend.order_kind = OK_Limit;
      double used_pend = 0.0;
      SizingDecision sz_pend = Risk_BuildOrder(rc_live, c_pend, used_pend);
      Check(sz_pend.ret.code == RC_OK && used_pend > 0.0, "pending order margin check projects via EntrySide");

      // Dynamic cumulative margin check calibrated to the broker's real leverage/contract size.
      EntrySignal multi[];
      ArrayResize(multi, 2);
      multi[0] = c_live;
      multi[0].strategy_tag   = "S_LOW";
      multi[0].strength_0_100 = 65;
      multi[1] = c_live;
      multi[1].strategy_tag   = "S_HIGH";
      multi[1].strength_0_100 = 90;

      RiskContext rc_tight_m = rc_live;
      rc_tight_m.margin_free          = used_pend * 1.3;
      rc_tight_m.max_margin_usage_pct = 100.0;
      OrderIntent m_intents[];
      const int m_cnt = Risk_BuildIntents(rc_tight_m, multi, 900000, m_intents);
      const bool priority_ok = (m_cnt >= 1 && m_intents[0].sig.strategy_tag == "S_HIGH");
      const bool margin_ok   = (m_cnt == 1 || (m_cnt == 2 && m_intents[1].sizing.lots < m_intents[0].sizing.lots));
      Check(priority_ok && margin_ok,
            "Risk_BuildIntents ranks higher strength first and deducts cumulative margin");
     }
   else
     {
      PrintFormat("[INFO] Skipping live margin tests for %s (meta_ok=%d allowed=%d)",
                  live_sym, (live_ok ? 1 : 0), (live_meta.trading_allowed ? 1 : 0));
     }

   // 7. Portfolio tie-breaking & pending order directional recognition via Portfolio_SelectIntents.
   OrderInfo pend_dir[];
   ArrayResize(pend_dir, 1);
   pend_dir[0].ticket = 499;
   pend_dir[0].symbol = "EURUSD";
   pend_dir[0].side   = ES_Long;
   pend_dir[0].kind   = OK_StopLimit;
   OrderIntent opp_eur[];
   ArrayResize(opp_eur, 1);
   opp_eur[0].sig.symbol         = "EURUSD";
   opp_eur[0].sig.side           = ES_Short;
   opp_eur[0].sig.strength_0_100 = 85;
   opp_eur[0].sizing.ret         = RetOk("OK");
   opp_eur[0].sizing.lots        = 0.20;
   opp_eur[0].sizing.rr          = 2.0;
   PositionInfo no_pos[];
   OrderIntent  dir_approved[];
   PortfolioState ps_dir;
   ps_dir.open_positions       = 0;
   ps_dir.max_concurrent       = 3;
   ps_dir.max_per_symbol       = 2;
   ps_dir.allow_hedging_symbol = false;
   Check(Portfolio_SelectIntents(opp_eur, ps_dir, no_pos, pend_dir, dir_approved) == 0,
         "pending long OrderInfo blocks opposite short when hedging disabled");
   pend_dir[0].side = ES_Short;
   Check(Portfolio_SelectIntents(opp_eur, ps_dir, no_pos, pend_dir, dir_approved) == 1,
         "pending short OrderInfo allows same-direction short when hedging disabled");

   OrderIntent intents[];
   ArrayResize(intents, 4);
   intents[0].sig.symbol         = "EURUSD";
   intents[0].sig.side           = ES_Long;
   intents[0].sig.strength_0_100 = 70;
   intents[0].sig.strategy_tag   = "LOW";
   intents[0].sizing.ret         = RetOk("OK");
   intents[0].sizing.lots        = 0.50;
   intents[0].sizing.rr          = 2.0;

   intents[1].sig.symbol         = "GBPUSD";
   intents[1].sig.side           = ES_Long;
   intents[1].sig.strength_0_100 = 85;
   intents[1].sig.strategy_tag   = "TIE_LOW_R";
   intents[1].sizing.ret         = RetOk("OK");
   intents[1].sizing.lots        = 0.50;
   intents[1].sizing.rr          = 1.8;

   intents[2].sig.symbol         = "USDJPY";
   intents[2].sig.side           = ES_Short;
   intents[2].sig.strength_0_100 = 85;
   intents[2].sig.strategy_tag   = "TIE_HIGH_R";
   intents[2].sizing.ret         = RetOk("OK");
   intents[2].sizing.lots        = 0.50;
   intents[2].sizing.rr          = 2.5;

   intents[3].sig.symbol         = "USDJPY";
   intents[3].sig.side           = ES_Short;
   intents[3].sig.strength_0_100 = 80;
   intents[3].sig.strategy_tag   = "SAME_SYM";
   intents[3].sizing.ret         = RetOk("OK");
   intents[3].sizing.lots        = 0.50;
   intents[3].sizing.rr          = 3.0;

   PositionInfo existing[];
   OrderInfo    no_pending[];
   OrderIntent  approved[];
   PortfolioState ps;
   ps.open_positions = 0;
   ps.max_concurrent = 1;
   ps.max_per_symbol = 1;

   int sel = Portfolio_SelectIntents(intents, ps, existing, no_pending, approved);
   Check(sel == 1 && approved[0].sig.strategy_tag == "TIE_HIGH_R", "max_concurrent=1 picks highest strength then rr");

   ps.max_concurrent = 2;
   sel = Portfolio_SelectIntents(intents, ps, existing, no_pending, approved);
   Check(sel == 2 && approved[0].sig.symbol == "USDJPY" && approved[1].sig.symbol == "GBPUSD",
         "per-symbol cap=1 blocks duplicate USDJPY");

   ArrayResize(existing, 1);
   existing[0].ticket  = 101;
   existing[0].symbol  = "USDJPY";
   existing[0].is_long = false;
   ps.open_positions = 1;
   ps.max_concurrent = 2;
   sel = Portfolio_SelectIntents(intents, ps, existing, no_pending, approved);
   Check(sel == 1 && approved[0].sig.symbol == "GBPUSD", "existing position enforces per-symbol & global cap");

   OrderIntent opp[];
   ArrayResize(opp, 1);
   opp[0].sig.symbol         = "USDJPY";
   opp[0].sig.side           = ES_Long;
   opp[0].sig.strength_0_100 = 90;
   opp[0].sizing.ret         = RetOk("OK");
   opp[0].sizing.lots        = 0.20;
   opp[0].sizing.rr          = 2.0;

   ps.open_positions       = 1;
   ps.max_concurrent       = 3;
   ps.max_per_symbol       = 2;
   ps.allow_hedging_symbol = false;
   sel = Portfolio_SelectIntents(opp, ps, existing, no_pending, approved);
   Check(sel == 0, "allow_hedging_symbol=false blocks opposite exposure");

   ps.allow_hedging_symbol = true;
   sel = Portfolio_SelectIntents(opp, ps, existing, no_pending, approved);
   Check(sel == 1, "allow_hedging_symbol=true permits opposite exposure");

   OrderInfo pend[];
   ArrayResize(pend, 1);
   pend[0].ticket = 500;
   pend[0].symbol = "EURUSD";
   pend[0].side   = ES_Long;
   pend[0].kind   = OK_Limit;
   ps.open_positions = 1;
   ps.max_concurrent = 2;
   sel = Portfolio_SelectIntents(opp, ps, existing, pend, approved);
   Check(sel == 0, "pending order counts against max_concurrent");

   PrintFormat("Test_Portfolio_TieBreak SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
