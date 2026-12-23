//+------------------------------------------------------------------+
//| Test_Adapter_SymbolInfo.mq5                                      |
//| Validates PlatformContract/MT5 adapter, Bar, Timeframe & TimeISO |
//+------------------------------------------------------------------+
#include "../Platform/MT5/AdapterMT5.mqh"
#include "../Core/Shared/TSB.math.mqh"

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

   const string sym = _Symbol;
   SymbolMeta meta;
   const bool meta_ok = Platform_GetSymbolMeta(sym, meta);
   Check(meta_ok, "Platform_GetSymbolMeta succeeds");
   Check(meta.point > 0.0, "meta.point > 0");
   Check(meta.tick_size > 0.0, "meta.tick_size > 0");
   Check(meta.lot_step > 0.0, "meta.lot_step > 0");
   Check(meta.min_lot > 0.0 && meta.max_lot >= meta.min_lot, "meta lot bounds valid");
   Check(meta.tick_value > 0.0 && meta.contract_size > 0.0, "meta tick_value and contract_size > 0");
   Check(meta.stop_level_pts >= 0 && meta.freeze_level_pts >= 0, "stop/freeze levels non-negative");

   SymbolMeta bad_meta;
   Check(!Platform_GetSymbolMeta("", bad_meta), "Platform_GetSymbolMeta rejects empty symbol");

   TickInfo tick;
   const bool tick_ok = Platform_GetTick(sym, tick);
   Check(tick_ok && tick.valid, "Platform_GetTick valid");
   Check(tick.bid > 0.0 && tick.ask >= tick.bid, "tick bid/ask sane");

   const double spread = TSB::PriceToPoints(tick.bid, tick.ask, meta.point);
   Check(spread >= 0.0, "TSB::PriceToPoints spread non-negative");

   double eq = 0.0, bal = 0.0, mf = 0.0;
   Check(Platform_GetAccountInfo(eq, bal, mf) && eq >= 0.0 && bal >= 0.0, "Platform_GetAccountInfo valid");

   const AccountMarginMode mode = Platform_GetAccountMode();
   Check(mode == AM_Netting || mode == AM_Hedging || mode == AM_Exchange, "Platform_GetAccountMode valid enum");

   Check(Platform_IsConnected(), "Platform_IsConnected returns true");
   PrintFormat("[INFO] Platform_IsTradeAllowed = %s", (Platform_IsTradeAllowed() ? "true" : "false"));

   bool session_open = false;
   Check(Platform_IsSessionOpen(sym, session_open), "Platform_IsSessionOpen succeeds");
   Check(MT5_ClassifyRetcode(TRADE_RETCODE_POSITION_CLOSED) == RC_SKIPPED, "POSITION_CLOSED maps to RC_SKIPPED");
   Check(MT5_ClassifyRetcode(TRADE_RETCODE_REQUOTE) == RC_RETRYABLE, "REQUOTE maps to RC_RETRYABLE");
   Check(MT5_FromTimeframe(MT5_ToTimeframe(PERIOD_H4)) == PERIOD_H4, "MT5_To/FromTimeframe H4 round-trip");
   Check(MT5_FromTimeframe(TF_D1) == PERIOD_D1, "MT5_FromTimeframe D1 maps cleanly");

   Bar bars[];
   const bool bars_ok = Platform_CopyBars(sym, TF_CURRENT, 10, bars);
   Check(bars_ok && ArraySize(bars) == 10, "Platform_CopyBars copies 10 Bar items");
   Check(bars_ok && bars[0].time >= bars[9].time, "Platform_CopyBars returns series order");
   Check(Platform_GetBarTime(sym, TF_CURRENT, 0) > 0, "Platform_GetBarTime returns non-zero");
   if(bars_ok)
      Check(Platform_GetBarsSince(sym, TF_CURRENT, bars[5].time, bars[0].time) >= 0, "Platform_GetBarsSince returns valid bar count");

   Check(TSB::TimeISO(0) == "1970-01-01 00:00:00", "TSB::TimeISO epoch zero");
   Check(TSB::TimeISO((datetime)1735689600) == "2025-01-01 00:00:00", "TSB::TimeISO pure UTC 2025-01-01");

   Check(MathAbs(TSB::FloorToStep(0.30, 0.01) - 0.30) < 1e-9, "TSB::FloorToStep avoids fp underflow");
   Check(MathAbs(TSB::FloorToStep(0.309, 0.01) - 0.30) < 1e-9, "TSB::FloorToStep floors downward");
   Check(MathAbs(TSB::PointsToOffset(50.0, 0.0001, true) - 0.005) < 1e-9, "TSB::PointsToOffset add");
   Check(MathAbs(TSB::PointsToOffset(50.0, 0.0001, false) + 0.005) < 1e-9, "TSB::PointsToOffset sub");

   Bar ema_bars[];
   ArrayResize(ema_bars, 6);
   for(int i = 0; i < 6; ++i)
     {
      ema_bars[i].Reset();
      ema_bars[i].time  = (datetime)(1700000000 - i * 3600);
      ema_bars[i].close = 1.10000 + (double)(6 - i) * 0.00010;
     }
   Check(TSB::CalcEMA(ema_bars, 5, 1) > 0.0, "TSB::CalcEMA accepts exact minimum size == shift + period");

   ArrayResize(ema_bars, 20);
   for(int i = 0; i < 20; ++i)
     {
      ema_bars[i].Reset();
      ema_bars[i].time  = (datetime)(1700000000 - i * 3600);
      ema_bars[i].close = 1.10000 + (double)(20 - i) * 0.00010;
     }
   double ep1 = 0.0, ep2 = 0.0;
   const bool ep_ok = TSB::CalcEMAPair(ema_bars, 5, ep1, ep2);
   Check(ep_ok && MathAbs(ep1 - TSB::CalcEMA(ema_bars, 5, 1)) < 1e-12 &&
         MathAbs(ep2 - TSB::CalcEMA(ema_bars, 5, 2)) < 1e-12,
         "TSB::CalcEMAPair matches TSB::CalcEMA for shift=1 and shift=2");

   const ulong m_a = TSB::MagicFor("EMA_CROSS", 900000);
   const ulong m_b = TSB::MagicFor("EMA_CROSS", 900100);
   Check(TSB::IsOwnedMagic(m_a, 900000), "TSB::IsOwnedMagic accepts own magic");
   Check(!TSB::IsOwnedMagic(m_b, 900000), "TSB::IsOwnedMagic isolates chart magic spans (100)");
   Check(!TSB::IsOwnedMagic(0, 900000), "TSB::IsOwnedMagic rejects manual magic=0");

   PrintFormat("Test_Adapter_SymbolInfo SUMMARY: passed=%d failed=%d -> %s",
               g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
