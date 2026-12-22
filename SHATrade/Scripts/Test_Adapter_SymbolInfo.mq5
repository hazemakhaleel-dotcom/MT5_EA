//+------------------------------------------------------------------+
//| Test_Adapter_SymbolInfo.mq5                                      |
//| Validates Adapter symbol meta, tick, spread, account, and rates  |
//+------------------------------------------------------------------+
#property script_show_inputs

#include "../Include/TradingBlocks/Adapter/AdapterMQL5.mqh"
#include "../Include/TradingBlocks/Shared/TSB.math.mqh"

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

   const string sym = _Symbol;
   SymbolMeta meta;
   const bool meta_ok = Adapter_SymbolMeta(sym, meta);
   Check(meta_ok, "Adapter_SymbolMeta succeeds");
   Check(meta.point > 0.0, "meta.point > 0");
   Check(meta.tick_size > 0.0, "meta.tick_size > 0");
   Check(meta.lot_step > 0.0, "meta.lot_step > 0");
   Check(meta.min_lot > 0.0 && meta.max_lot >= meta.min_lot, "meta lot bounds valid");
   Check(meta.tick_value > 0.0 && meta.contract_size > 0.0, "meta tick_value and contract_size > 0");
   Check(meta.stop_level_pts >= 0 && meta.freeze_level_pts >= 0, "stop/freeze levels non-negative");

   SymbolMeta bad_meta;
   Check(!Adapter_SymbolMeta("", bad_meta), "Adapter_SymbolMeta rejects empty symbol");

   TickInfo tick;
   const bool tick_ok = Adapter_Tick(sym, tick);
   Check(tick_ok && tick.valid, "Adapter_Tick valid");
   Check(tick.bid > 0.0 && tick.ask >= tick.bid, "tick bid/ask sane");

   double spread = -1.0;
   Check(Adapter_Spread(sym, spread) && spread >= 0.0, "Adapter_Spread non-negative");

   double eq = 0.0, bal = 0.0, mf = 0.0;
   Check(Adapter_AccountInfo(eq, bal, mf) && eq >= 0.0 && bal >= 0.0, "Adapter_AccountInfo valid");

   const AccountMarginMode mode = Adapter_AccountMode();
   Check(mode == AM_Netting || mode == AM_Hedging || mode == AM_Exchange, "Adapter_AccountMode valid enum");

   bool session_open = false;
   Check(Adapter_SessionOpen(sym, session_open), "Adapter_SessionOpen succeeds");
   Check(Adapter_ClassifyRetcode(TRADE_RETCODE_POSITION_CLOSED) == RC_SKIPPED, "POSITION_CLOSED maps to RC_SKIPPED");
   Check(Adapter_ClassifyRetcode(TRADE_RETCODE_REQUOTE) == RC_RETRYABLE, "REQUOTE maps to RC_RETRYABLE");

   MqlRates rates[];
   const bool rates_ok = Adapter_CopyRates(sym, PERIOD_CURRENT, 10, rates);
   Check(rates_ok && ArraySize(rates) == 10, "Adapter_CopyRates copies 10 bars");
   Check(rates_ok && rates[0].time >= rates[9].time, "Adapter_CopyRates returns series order");
   Check(MathAbs(TSB::FloorToStep(0.30, 0.01) - 0.30) < 1e-9, "TSB::FloorToStep avoids fp underflow");
   Check(MathAbs(TSB::FloorToStep(0.309, 0.01) - 0.30) < 1e-9, "TSB::FloorToStep floors downward");
   Check(MathAbs(TSB::PointsToPrice(50.0, 0.0001, true) - 0.005) < 1e-9, "TSB::PointsToPrice add");
   Check(MathAbs(TSB::PointsToPrice(50.0, 0.0001, false) + 0.005) < 1e-9, "TSB::PointsToPrice sub");
   Check(TSB::IsOwnedMagic(TSB::MagicFor("STRAT_A", 900000), 900000), "TSB::IsOwnedMagic accepts hashed magic");
   Check(!TSB::IsOwnedMagic(0, 900000), "TSB::IsOwnedMagic rejects manual magic=0");

   PrintFormat("Test_Adapter_SymbolInfo SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
