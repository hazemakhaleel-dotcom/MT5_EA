//+------------------------------------------------------------------+
//| Test_Portfolio_TieBreak.mq5                                      |
//| Validates Risk sizing math & Portfolio ranking/tie-break rules   |
//+------------------------------------------------------------------+
#property script_show_inputs

#include "../Include/TradingBlocks/Risk/RiskManagement.mqh"
#include "../Include/TradingBlocks/Portfolio/Portfolio.mqh"
#include "../Include/TradingBlocks/Execution/Execution.types.mqh"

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
   rc.equity         = 10000.0;
   rc.risk_per_trade = 1.0;   // $100 max risk
   rc.min_rr         = 1.5;
   rc.min_stop_pts   = 100.0; // 100 points = 0.00100 (10 ticks)

   // 1. Valid long: SL 104 pts below entry rounds to 1.09900 (10 ticks = $100/lot -> 1.00 lot).
   OrderCandidate c_ok;
   c_ok.symbol         = "EURUSD";
   c_ok.side           = ES_Long;
   c_ok.entry_price    = 1.10000;
   c_ok.sl_price       = 1.09896; // rounds to 1.09900 (10 ticks = $100/lot -> 1.00 lot)
   c_ok.tp_price       = 1.10200; // RR = 2.0
   c_ok.strength_0_100 = 80;

   SizingDecision sz_ok = Risk_BuildOrderWithMeta(rc, c_ok, meta);
   Check(sz_ok.ret.code == RC_OK && MathAbs(sz_ok.lots - 1.00) < 1e-6, "valid long accepted with 1.00 lot");
   Check(MathAbs(sz_ok.risk_r - 2.0) < 1e-6, "RR computed as 2.0");

   // 2. Floor-to-step check: SL = 11 ticks -> risk_per_lot = $110 -> raw = 0.9090 -> floors to 0.90.
   OrderCandidate c_floor = c_ok;
   c_floor.sl_price = 1.09890;
   c_floor.tp_price = 1.10220; // RR = 2.0
   SizingDecision sz_floor = Risk_BuildOrderWithMeta(rc, c_floor, meta);
   Check(sz_floor.ret.code == RC_OK && MathAbs(sz_floor.lots - 0.90) < 1e-6, "lots floored to 0.90 (never rounded up)");

   // 2b. Valid short + zero risk_per_trade rejection + order_type/side mismatch rejection.
   OrderCandidate c_short;
   c_short.symbol      = "EURUSD";
   c_short.side        = ES_Short;
   c_short.order_type  = ORDER_TYPE_SELL;
   c_short.entry_price = 1.10000;
   c_short.sl_price    = 1.10100;
   c_short.tp_price    = 1.09800;
   Check(Risk_BuildOrderWithMeta(rc, c_short, meta).ret.code == RC_OK, "valid short accepted");

   RiskContext rc_zero = rc;
   rc_zero.risk_per_trade = 0.0;
   Check(Risk_BuildOrderWithMeta(rc_zero, c_ok, meta).ret.code == RC_SKIPPED, "zero risk_per_trade rejected");

   OrderCandidate c_mismatch = c_ok;
   c_mismatch.order_type = ORDER_TYPE_SELL_LIMIT;
   Check(Risk_BuildOrderWithMeta(rc, c_mismatch, meta).ret.code == RC_SKIPPED, "order_type/side mismatch rejected");

   // 3. Inverted SL rejected.
   OrderCandidate c_inv_sl = c_ok;
   c_inv_sl.sl_price = 1.10100;
   Check(Risk_BuildOrderWithMeta(rc, c_inv_sl, meta).ret.code == RC_SKIPPED, "inverted long SL rejected");

   // 4. Inverted TP rejected.
   OrderCandidate c_inv_tp = c_ok;
   c_inv_tp.tp_price = 1.09900;
   Check(Risk_BuildOrderWithMeta(rc, c_inv_tp, meta).ret.code == RC_SKIPPED, "inverted long TP rejected");

   // 5. Stop too tight checked in meta.point (50 pts < 100 pts, though 5 ticks).
   OrderCandidate c_tight = c_ok;
   c_tight.sl_price = 1.09950;
   c_tight.tp_price = 1.10150;
   SizingDecision sz_tight = Risk_BuildOrderWithMeta(rc, c_tight, meta);
   Check(sz_tight.ret.code == RC_SKIPPED && sz_tight.ret.msg == "STOP_TOO_TIGHT", "min stop uses meta.point");

   // 6. Low RR rejected.
   OrderCandidate c_low_rr = c_ok;
   c_low_rr.sl_price = 1.09900;
   c_low_rr.tp_price = 1.10100; // RR = 1.0 < 1.5
   SizingDecision sz_rr = Risk_BuildOrderWithMeta(rc, c_low_rr, meta);
   Check(sz_rr.ret.code == RC_SKIPPED && sz_rr.ret.msg == "RR_TOO_LOW", "RR below min rejected");

   // 7. Size below min_lot rejected.
   RiskContext rc_tiny = rc;
   rc_tiny.equity = 1.0; // $0.01 risk -> < 0.01 lot
   SizingDecision sz_tiny = Risk_BuildOrderWithMeta(rc_tiny, c_floor, meta);
   Check(sz_tiny.ret.code == RC_SKIPPED && sz_tiny.ret.msg == "SIZE_BELOW_MIN", "below min_lot rejected");

   // 8. Portfolio tie-breaking: pick highest strength, break ties with risk_r.
   OrderIntent intents[4];
   intents[0].cand.symbol         = "EURUSD";
   intents[0].cand.side           = ES_Long;
   intents[0].cand.strength_0_100 = 70;
   intents[0].cand.strategy_tag   = "LOW";
   intents[0].sizing.ret          = RetOk("OK");
   intents[0].sizing.lots         = 0.50;
   intents[0].sizing.risk_r       = 2.0;

   intents[1].cand.symbol         = "GBPUSD";
   intents[1].cand.side           = ES_Long;
   intents[1].cand.strength_0_100 = 85;
   intents[1].cand.strategy_tag   = "TIE_LOW_R";
   intents[1].sizing.ret          = RetOk("OK");
   intents[1].sizing.lots         = 0.50;
   intents[1].sizing.risk_r       = 1.8;

   intents[2].cand.symbol         = "USDJPY";
   intents[2].cand.side           = ES_Short;
   intents[2].cand.strength_0_100 = 85;
   intents[2].cand.strategy_tag   = "TIE_HIGH_R";
   intents[2].sizing.ret          = RetOk("OK");
   intents[2].sizing.lots         = 0.50;
   intents[2].sizing.risk_r       = 2.5;

   intents[3].cand.symbol         = "USDJPY";
   intents[3].cand.side           = ES_Short;
   intents[3].cand.strength_0_100 = 80;
   intents[3].cand.strategy_tag   = "SAME_SYM";
   intents[3].sizing.ret          = RetOk("OK");
   intents[3].sizing.lots         = 0.50;
   intents[3].sizing.risk_r       = 3.0;

   PositionSnapshot existing[];
   OrderIntent approved[];
   PortfolioState ps;
   ps.open_positions = 0;
   ps.max_concurrent = 1;
   ps.max_per_symbol = 1;

   int sel = Portfolio_SelectIntents(intents, ps, existing, approved);
   Check(sel == 1 && approved[0].cand.strategy_tag == "TIE_HIGH_R", "max_concurrent=1 picks highest strength then risk_r");

   // Allow 2 concurrent, 1 per symbol -> USDJPY duplicate rejected, GBPUSD chosen next.
   ps.max_concurrent = 2;
   sel = Portfolio_SelectIntents(intents, ps, existing, approved);
   Check(sel == 2 && approved[0].cand.symbol == "USDJPY" && approved[1].cand.symbol == "GBPUSD",
         "per-symbol cap=1 blocks duplicate USDJPY");

   // Existing position on USDJPY blocks new USDJPY signal.
   ArrayResize(existing, 1);
   existing[0].ticket  = 101;
   existing[0].symbol  = "USDJPY";
   existing[0].is_long = false;
   ps.open_positions = 1;
   ps.max_concurrent = 2;
   sel = Portfolio_SelectIntents(intents, ps, existing, approved);
   Check(sel == 1 && approved[0].cand.symbol == "GBPUSD", "existing position enforces per-symbol & global cap");

   // Hedging policy: existing SHORT on USDJPY blocks opposite LONG when allow_hedging_symbol=false.
   OrderIntent opp[1];
   opp[0].cand.symbol         = "USDJPY";
   opp[0].cand.side           = ES_Long;
   opp[0].cand.strength_0_100 = 90;
   opp[0].sizing.ret          = RetOk("OK");
   opp[0].sizing.lots         = 0.20;
   opp[0].sizing.risk_r       = 2.0;

   ps.open_positions       = 1;
   ps.max_concurrent       = 3;
   ps.max_per_symbol       = 2;
   ps.allow_hedging_symbol = false;
   sel = Portfolio_SelectIntents(opp, ps, existing, approved);
   Check(sel == 0, "allow_hedging_symbol=false blocks opposite exposure");

   ps.allow_hedging_symbol = true;
   sel = Portfolio_SelectIntents(opp, ps, existing, approved);
   Check(sel == 1, "allow_hedging_symbol=true permits opposite exposure");

   // Pending orders count toward global concurrency cap.
   OrderSnapshot pend[1];
   pend[0].ticket = 500;
   pend[0].symbol = "EURUSD";
   pend[0].type   = ORDER_TYPE_BUY_LIMIT;
   ps.open_positions = 1;
   ps.max_concurrent = 2;
   sel = Portfolio_SelectIntents(opp, ps, existing, pend, approved);
   Check(sel == 0, "pending order counts against max_concurrent");

   PrintFormat("Test_Portfolio_TieBreak SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
