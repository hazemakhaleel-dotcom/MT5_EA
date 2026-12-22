//+------------------------------------------------------------------+
//| Test_PM_Trailing.mq5                                             |
//| Validates BE hop, trailing modes, tighten-only, and guardrails   |
//+------------------------------------------------------------------+
#property script_show_inputs

#include "../Include/TradingBlocks/PositionManager/PM.TradeLifecycle.mqh"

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

   MarketSnapshot mkt;
   mkt.symbol                = "EURUSD";
   mkt.meta.symbol           = "EURUSD";
   mkt.meta.digits           = 5;
   mkt.meta.point            = 0.00001;
   mkt.meta.tick_size        = 0.00001;
   mkt.meta.stop_level_pts   = 20;
   mkt.meta.freeze_level_pts = 10;
   mkt.bid                   = 1.10200;
   mkt.ask                   = 1.10215;
   mkt.spread_pts            = 15.0;
   mkt.time                  = (datetime)1700000100;
   mkt.data_valid            = true;

   PositionSnapshot pos;
   pos.ticket     = 1;
   pos.symbol     = "EURUSD";
   pos.is_long    = true;
   pos.volume     = 0.10;
   pos.open_price = 1.10000;
   pos.sl         = 1.09900; // Initial risk = 100 pts (0.00100)
   pos.tp         = 1.10500;

   PMPositionTrack track;
   track.ticket            = 1;
   track.initial_risk_dist = 0.00100;

   PMTrailConfig cfg;
   cfg.mode                = PM_TRAIL_BE_ONLY;
   cfg.be_trigger_r        = 1.0;
   cfg.be_buffer_pts       = 5.0;
   cfg.fixed_pts           = 100.0;
   cfg.atr_mult            = 2.0;
   cfg.percent             = 0.1;
   cfg.min_move_pts        = 20.0;
   cfg.modify_throttle_sec = 5;
   cfg.max_mod_per_min     = 2;
   cfg.max_spread_pts      = 30.0;

   // 1. BE hop triggers at +2R (expected SL = 1.10005).
   PMTrailDecision d = PM_ComputeNextSL(pos, mkt, 0.0, cfg, track, mkt.time);
   Check(d.should_modify && MathAbs(d.new_sl - 1.10005) < 1e-6, "BE hop moves SL to entry + buffer");

   // 2. Throttle skip within 5s after recording modify.
   PM_RecordModify(track, mkt.time, true);
   pos.sl = d.new_sl;
   d = PM_ComputeNextSL(pos, mkt, 0.0, cfg, track, mkt.time + 2);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_THROTTLE, "throttle blocks modify within cooldown");

   // 3. Fixed trailing after throttle window.
   cfg.mode = PM_TRAIL_FIXED;
   mkt.bid  = 1.10250;
   mkt.ask  = 1.10265;
   d = PM_ComputeNextSL(pos, mkt, 0.0, cfg, track, mkt.time + 10);
   Check(d.should_modify && MathAbs(d.new_sl - 1.10150) < 1e-6, "fixed trail moves SL to bid - fixed_pts");

   // 4. Rate limit skip after 2 modifications in 60s window.
   PM_RecordModify(track, mkt.time + 10, false);
   pos.sl  = d.new_sl;
   mkt.bid = 1.10350;
   mkt.ask = 1.10365;
   d = PM_ComputeNextSL(pos, mkt, 0.0, cfg, track, mkt.time + 20);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_RATE_LIMIT, "max_mod_per_min enforced");

   // 5. After 60s window resets, ATR trail applies.
   cfg.mode = PM_TRAIL_ATR;
   cfg.atr_mult = 2.0;
   d = PM_ComputeNextSL(pos, mkt, 0.00050, cfg, track, mkt.time + 70);
   Check(d.should_modify && MathAbs(d.new_sl - 1.10250) < 1e-6, "ATR trail moves SL to bid - 2*ATR");

   // 6. Tighten-only rule: pullback cannot loosen SL.
   pos.sl  = d.new_sl;
   mkt.bid = 1.10300;
   mkt.ask = 1.10315;
   d = PM_ComputeNextSL(pos, mkt, 0.00050, cfg, track, mkt.time + 80);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_NOT_TIGHTER, "tighten-only rejects looser SL");

   // 7. MinMovePts skip (10 pts < 20 pts).
   mkt.bid = 1.10360; // ATR trail = 1.10260 (+10 pts)
   mkt.ask = 1.10375;
   d = PM_ComputeNextSL(pos, mkt, 0.00050, cfg, track, mkt.time + 80);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_MIN_MOVE, "min_move_pts skips tiny shift");

   // 8. Spread skip.
   mkt.spread_pts = 45.0;
   mkt.bid = 1.10450;
   mkt.ask = 1.10495;
   d = PM_ComputeNextSL(pos, mkt, 0.00050, cfg, track, mkt.time + 80);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_SPREAD, "wide spread skips trail");

   // 9. StopLevel skip (fixed_pts = 10 < stop_level_pts = 20).
   mkt.spread_pts = 15.0;
   cfg.mode = PM_TRAIL_FIXED;
   cfg.fixed_pts = 10.0;
   mkt.bid = 1.10450;
   mkt.ask = 1.10465;
   d = PM_ComputeNextSL(pos, mkt, 0.0, cfg, track, mkt.time + 80);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_STOP_LEVEL, "StopLevel rejects too-close SL");

   // 10. FreezeLevel skip when existing SL is within 10 pts of Bid.
   cfg.fixed_pts = 100.0;
   pos.sl  = 1.10445;
   mkt.bid = 1.10450;
   mkt.ask = 1.10465;
   d = PM_ComputeNextSL(pos, mkt, 0.0, cfg, track, mkt.time + 80);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_FREEZE, "FreezeLevel blocks modify when frozen");

   // 11. Percent trail on SHORT position.
   PositionSnapshot spos;
   spos.ticket     = 2;
   spos.symbol     = "EURUSD";
   spos.is_long    = false;
   spos.open_price = 1.10000;
   spos.sl         = 1.10500;
   spos.tp         = 1.09000;

   PMPositionTrack strack;
   strack.ticket            = 2;
   strack.initial_risk_dist = 0.00500;

   cfg.mode    = PM_TRAIL_PERCENT;
   cfg.percent = 0.1; // ~110 pts above Ask
   mkt.bid     = 1.09800;
   mkt.ask     = 1.09815;
   d = PM_ComputeNextSL(spos, mkt, 0.0, cfg, strack, mkt.time + 90);
   Check(d.should_modify && d.new_sl < spos.sl && d.new_sl > mkt.ask, "percent trail tightens SHORT SL");

   // 12. Strict StopLevel boundary (19.6 pts fails 20 pt StopLevel; no 0.5 pt slack).
   Check(!Exec_CanAttachBracket(true, mkt.bid - 0.000196, 0.0, mkt), "StopLevel rejects 19.6 pts");
   Check(Exec_CanAttachBracket(true, mkt.bid - 0.000200, 0.0, mkt), "StopLevel accepts exact 20.0 pts");

   // 13. Pending order StopLevel validator.
   Check(Exec_ValidatePendingOrder(ORDER_TYPE_BUY_LIMIT, mkt.ask - 0.00050, mkt.ask - 0.00150, mkt.ask + 0.00050, mkt),
         "Exec_ValidatePendingOrder accepts valid BuyLimit");
   Check(!Exec_ValidatePendingOrder(ORDER_TYPE_BUY_LIMIT, mkt.ask - 0.00010, 0.0, 0.0, mkt),
         "Exec_ValidatePendingOrder rejects too-close BuyLimit");

   // 14. Disabled mode skips cleanly.
   cfg.mode = PM_TRAIL_NONE;
   d = PM_ComputeNextSL(spos, mkt, 0.0, cfg, strack, mkt.time + 100);
   Check(!d.should_modify && d.skip_reason == PM_SKIP_DISABLED, "PM_TRAIL_NONE skips trailing");

   PrintFormat("Test_PM_Trailing SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
