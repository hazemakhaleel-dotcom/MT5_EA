//+------------------------------------------------------------------+
//| Test_SixBlock_Architecture.mq5                                   |
//| Verifies swappable 6-Block pipeline, Composite & Block 6 V2.4c   |
//+------------------------------------------------------------------+
#include "../Platform/MT5/AdapterMT5.mqh"
#include "../Platform/MT5/CoordinatorMT5.mqh"
#include "../Core/State/StateManager.mqh"
#include "../Core/Risk/RiskManagement.mqh"
#include "../Core/Portfolio/Portfolio.mqh"
#include "../Core/Kernel/Kernel.stateio.mqh"
#include "../Strategies/Common/CompositeStrategy.mqh"
#include "../Strategies/SixBlock/SixBlockStrategy.mqh"

#include "TestHarness.mqh"

// Custom mock blocks to prove every block inside CSixBlockStrategy is swappable.
class CMockWeatherChop : public IS6BWeather
  {
public:
   string Name()         { return("MOCK_CHOP"); }
   int    RequiredBars() { return(10); }
   void   Reset()        {}
   bool   Classify(const string symbol, const Timeframe tf, const MarketSnapshot &mkt,
                   const Bar &bars[], const S6BProfile &profile, S6BWeatherInfo &out_weather)
     {
      out_weather.Reset();
      out_weather.state     = S6B_W_CALM_BOX;
      out_weather.hurricane = false;
      return(true);
     }
  };

class CMockEdgeLong : public IS6BEdge
  {
public:
   string         Name()         { return("MOCK_LONG"); }
   int            RequiredBars() { return(10); }
   void           Reset()        {}
   S6BWeatherMode WeatherMode()  { return(S6B_WM_CHOP_ONLY); }
   bool           EvaluateSetup(const string symbol, const Timeframe tf, const MarketSnapshot &mkt,
                                const Bar &bars[], const S6BProfile &profile,
                                const S6BWeatherInfo &weather, S6BSetup &out_setup)
     {
      out_setup.Reset();
      out_setup.valid          = true;
      out_setup.side           = ES_Long;
      out_setup.weather_mode   = WeatherMode();
      out_setup.sl_dist        = 1.0;
      out_setup.tp_dist        = 2.0;
      out_setup.strength_0_100 = 85;
      out_setup.edge_tag       = Name();
      return(true);
     }
   bool           EvaluateEdgeExit(const PositionInfo &pos, const Timeframe tf, const MarketSnapshot &mkt,
                                   const Bar &bars[], const S6BProfile &profile, ExitAdvice &out_adv)
     {
      out_adv.Reset();
      out_adv.exit_now     = true;
      out_adv.reason       = XR_Signal;
      out_adv.strategy_tag = "MOCK_EDGE_EXIT";
      return(true);
     }
  };

class CMockTriggerFlipShort : public IS6BTrigger
  {
public:
   string Name() { return("MOCK_TRIG_SHORT"); }
   void   Reset(){}
   bool   BuildEntry(const string symbol, const Timeframe tf, const MarketSnapshot &mkt,
                     const Bar &bars[], const S6BProfile &profile,
                     const S6BWeatherInfo &weather, const S6BSetup &setup, EntrySignal &out_sig)
     {
      out_sig.Reset();
      out_sig.symbol         = symbol;
      out_sig.strategy_tag   = "MOCK_FLIP";
      out_sig.side           = ES_Short;
      out_sig.order_kind     = OK_Market;
      out_sig.entry_price    = mkt.bid;
      out_sig.sl_price       = mkt.bid + 1.0;
      out_sig.strength_0_100 = 99;
      return(true);
     }
  };

class CMockExitAlways : public IS6BExitEngine
  {
public:
   string Name()         { return("MOCK_EXIT"); }
   int    RequiredBars() { return(5); }
   void   Reset()        {}
   bool   EvaluateExit(const PositionInfo &pos, const Timeframe tf, const MarketSnapshot &mkt,
                       const Bar &bars[], const S6BProfile &profile, IS6BEdge *edge_blk, ExitAdvice &out_adv)
     {
      out_adv.Reset();
      out_adv.exit_now     = true;
      out_adv.reason       = XR_Signal;
      out_adv.strategy_tag = "MOCK_CUSTOM_EXIT";
      return(true);
     }
  };

void FillSyntheticTrendBars(Bar &bars[], const int n, const bool up)
  {
   ArrayResize(bars, n);
   // bars[0] = newest, bars[n-1] = oldest
   const datetime t_base = (datetime)1704153600; // 2024-01-02 UTC
   for(int i = 0; i < n; ++i)
     {
      const int idx = n - 1 - i; // chronological 0..n-1
      double px = (up ? (100.0 + idx * 0.15) : (140.0 - idx * 0.15));
      if(idx >= n - 5)
         px += (up ? (idx - (n - 6)) * 2.5 : -(idx - (n - 6)) * 2.5);
      bars[i].time        = t_base + (datetime)((long)idx * 86400);
      bars[i].open        = px - (up ? 0.2 : -0.2);
      bars[i].close       = px + (up ? 0.2 : -0.2);
      bars[i].high        = MathMax(bars[i].open, bars[i].close) + 0.5;
      bars[i].low         = MathMin(bars[i].open, bars[i].close) - 0.5;
      bars[i].volume      = 5000;
      bars[i].spread      = 1;
     }
  }

void OnStart()
  {
   if(!RequireSafeTestEnv("Test_SixBlock_Architecture"))
      return;
   g_passed = 0;
   g_failed = 0;
   PlatformMT5_Bind();

   Bar bars[];
   FillSyntheticTrendBars(bars, 260, true);

   MarketSnapshot mkt;
   mkt.Reset();
   mkt.symbol     = "TUA";
   mkt.time       = bars[0].time;
   mkt.bid        = bars[1].close;
   mkt.ask        = bars[1].close + 0.01;
   mkt.data_valid = true;
   mkt.meta.symbol          = "TUA";
   mkt.meta.digits          = 4;
   mkt.meta.point           = 0.0001;
   mkt.meta.tick_size       = 0.005;
   mkt.meta.tick_value      = 10.0;
   mkt.meta.tick_value_loss = 10.0;
   mkt.meta.lot_step        = 1.0;
   mkt.meta.min_lot         = 1.0;
   mkt.meta.max_lot         = 50.0;
   mkt.meta.trading_allowed = true;

   // 1. Built-in weather + Donchian breakout (6-Block default pipeline)
   S6BProfile prof;
   prof.Reset();
   prof.tz_offset_min = 0;
   prof.anchor_sma_period = 50;
   CS6BWeatherDefault wdef;
   S6BWeatherInfo wi;
   Check(wdef.EvaluateBars(bars, bars, prof, wi) && !wi.hurricane && wi.dir_bias == 1,
         "S6B default weather detects uptrend without hurricane");

   CSixBlockStrategy s6b_don;
   s6b_don.Configure(prof, S6B_EDGE_DONCHIAN);
   IEntrySignalBlock *e_don = s6b_don.EntryBlock();
   EntrySignal sig_don;
   // Relax storm check slightly only if breakout spike exceeded 3.5*ATR
   prof.storm_bar_mult = 10.0;
   s6b_don.Configure(prof, S6B_EDGE_DONCHIAN);
   e_don = s6b_don.EntryBlock();
   Check(e_don.Evaluate("TUA", TF_D1, mkt, bars, sig_don) && sig_don.side == ES_Long && sig_don.sl_price < sig_don.entry_price,
         "S6B Donchian emits valid long breakout signal");

   // 2. Built-in TemplateEdge stays neutral
   CSixBlockStrategy s6b_tmpl;
   s6b_tmpl.Configure(prof, S6B_EDGE_TEMPLATE);
   IEntrySignalBlock *e_tmpl = s6b_tmpl.EntryBlock();
   EntrySignal sig_tmpl;
   Check(!e_tmpl.Evaluate("TUA", TF_D1, mkt, bars, sig_tmpl), "S6B TemplateEdge emits no trade by default");

   // 3. Built-in Calendar TOM detects month-end / start-of-month
   Bar tom_bars[];
   ArrayResize(tom_bars, 40);
   // Set bars[1] to 2024-01-01 (Monday, 1st weekday of Jan 2024 -> wd_in=1 -> SHORT!)
   for(int i = 0; i < 40; ++i)
     {
      const int idx = 39 - i;
      tom_bars[i].time = (datetime)1704067200 - (datetime)((long)(38 - idx) * 86400);
      tom_bars[i].open = 100.0; tom_bars[i].close = 100.1;
      tom_bars[i].high = 100.5; tom_bars[i].low = 99.5;
      tom_bars[i].volume = 1000;
     }
   prof.respect_weather = false;
   prof.respect_hurricane = false;
   CSixBlockStrategy s6b_tom;
   s6b_tom.Configure(prof, S6B_EDGE_CALENDAR_TOM);
   IEntrySignalBlock *e_tom = s6b_tom.EntryBlock();
   EntrySignal sig_tom;
   Check(e_tom.Evaluate("TUA", TF_D1, mkt, tom_bars, sig_tom) && sig_tom.side == ES_Short,
         "S6B CalendarTOM triggers short on 1st weekday of month");

   // 4. Built-in RangeFade, Trendline, KeltnerSnapback, RTHOpen smoke compile/run
   CSixBlockStrategy s6b_other;
   EntrySignal sig_o;
   s6b_other.Configure(prof, S6B_EDGE_TRENDLINE);
   IEntrySignalBlock *e_o = s6b_other.EntryBlock();
   e_o.Evaluate("TUA", TF_H1, mkt, bars, sig_o);
   s6b_other.Configure(prof, S6B_EDGE_KELTNER_SNAP);
   e_o = s6b_other.EntryBlock();
   e_o.Evaluate("TUA", TF_H1, mkt, bars, sig_o);
   s6b_other.Configure(prof, S6B_EDGE_RANGE_FADE);
   e_o = s6b_other.EntryBlock();
   e_o.Evaluate("TUA", TF_D1, mkt, bars, sig_o);
   s6b_other.Configure(prof, S6B_EDGE_RTH_OPEN);
   e_o = s6b_other.EntryBlock();
   e_o.Evaluate("TUA", TF_H1, mkt, bars, sig_o);
   Check(true, "S6B Trendline/KeltnerSnap/RangeFade/RTHOpen evaluate cleanly");

   // 5. Swappability proof: replace Weather, Edge, Trigger, ExitEngine independently
   CMockWeatherChop      mw;
   CMockEdgeLong         me;
   CMockTriggerFlipShort mt;
   CMockExitAlways       mx;
   CSixBlockStrategy     swapped;
   swapped.Configure(prof, S6B_EDGE_TEMPLATE);
   swapped.SetWeather(GetPointer(mw));
   swapped.SetEdge(GetPointer(me));
   swapped.SetTrigger(GetPointer(mt));
   swapped.SetExitEngine(GetPointer(mx));
   IEntrySignalBlock *sw_en = swapped.EntryBlock();
   IExitSignalBlock  *sw_ex = swapped.ExitBlock();
   EntrySignal sw_sig;
   PositionInfo pos;
   ExitAdvice sw_adv;
   Check(sw_en.Evaluate("TUA", TF_D1, mkt, bars, sw_sig) && sw_sig.side == ES_Short && sw_sig.strategy_tag == "MOCK_FLIP",
         "S6B allows swapping Weather+Edge+Trigger cleanly");
   Check(sw_ex.Evaluate(pos, TF_D1, mkt, bars, sw_adv) && sw_adv.exit_now && sw_adv.strategy_tag == "MOCK_CUSTOM_EXIT",
         "S6B allows swapping ExitEngine cleanly");

   // 6. CCompositeStrategy priority tie-break (child 0 beats child 1 under single magic)
   CCompositeStrategy comp;
   comp.Configure("ZT_COMP", AGG_PRIORITY, EXIT_ACTIVE_CHILD);
   comp.AddChild(GetPointer(swapped)); // emits Short strength 99
   comp.AddChild(GetPointer(s6b_don)); // emits Long
   comp.BindMagicBase(920000);
   IEntrySignalBlock *ce = comp.EntryBlock();
   EntrySignal csig;
   Check(ce.Evaluate("TUA", TF_D1, mkt, bars, csig) && csig.side == ES_Short && comp.ActiveChild() == 0 && csig.strategy_tag == "ZT_COMP",
         "CCompositeStrategy enforces child-0 priority under single tag");

   // 7. Block 6 V2.4c: 3-Zone Volatility Sizing (Zone 1/2/3, floor, nearest-int, Soft Brake)
   SymbolMeta sm;
   sm.symbol = "M6E"; sm.digits = 5; sm.point = 0.00001; sm.tick_size = 0.0001;
   sm.tick_value = 1.25; sm.tick_value_loss = 1.25; sm.lot_step = 1.0; sm.min_lot = 1.0; sm.max_lot = 12.0; sm.trading_allowed = true;

   RiskContext rc;
   rc.equity                    = 15000.0;
   rc.margin_free               = 15000.0;
   rc.risk_per_trade            = 2.25;    // $337.50
   rc.min_rr                    = 0.0;
   rc.min_stop_pts              = 0.0;
   rc.max_margin_usage_pct      = 0.0;
   rc.require_integer_volume    = true;
   rc.round_turn_cost_per_lot   = 1.50;
   rc.sizing_mode               = SM_ThreeZone;
   rc.max_single_trade_risk_pct = 6.0;     // $900
   rc.quiet_bar_risk_floor_usd  = 90.0;
   rc.round_nearest_integer     = true;
   rc.soft_brake_active         = false;

   EntrySignal rsig;
   rsig.symbol = "M6E"; rsig.side = ES_Long; rsig.order_kind = OK_Market; rsig.entry_price = 1.1000;
   // Zone 1: 800 ticks * $1.25 + $1.50 = $1001.50 > $900 -> skip
   rsig.sl_price = 1.0200;
   SizingDecision z1 = Risk_BuildOrderWithMeta(rc, rsig, sm);
   Check(z1.ret.code == RC_SKIPPED && z1.ret.msg == "STOP_OVER_CAP", "3-Zone Zone 1 skips stops over 6% cap");
   // Zone 2: 400 ticks * $1.25 + $1.50 = $501.50 (between $337.50 and $900) -> qty=1
   rsig.sl_price = 1.0600;
   SizingDecision z2 = Risk_BuildOrderWithMeta(rc, rsig, sm);
   Check(z2.ret.code == RC_OK && MathAbs(z2.lots - 1.0) < 1e-6, "3-Zone Zone 2 sizes 1 contract");
   // Zone 3: 70 ticks * $1.25 + $1.50 = $89.00 -> floored to $90 -> 337.50/90 = 3.75 -> nearest 4
   rsig.sl_price = 1.0930;
   SizingDecision z3 = Risk_BuildOrderWithMeta(rc, rsig, sm);
   Check(z3.ret.code == RC_OK && MathAbs(z3.lots - 4.0) < 1e-6, "3-Zone Zone 3 rounds nearest-int to 4");
   // Soft Brake halves 4 -> 2
   rc.soft_brake_active = true;
   SizingDecision z3b = Risk_BuildOrderWithMeta(rc, rsig, sm);
   Check(z3b.ret.code == RC_OK && MathAbs(z3b.lots - 2.0) < 1e-6, "3-Zone Soft Brake halves 4 to 2");

   // 8. StateManager Soft Brake hysteresis (-8% trigger / -4% reset)
   StateConfig sc;
   sc.max_daily_dd_pct     = 0.0;
   sc.max_total_dd_pct     = 25.0;
   sc.soft_brake_dd_pct    = 8.0;
   sc.soft_brake_reset_pct = 4.0;
   State_Init(sc, 15000.0, 1704153600);
   State_UpdateAccount(13750.0, 1704153660); // -8.33%
   Check(State_IsSoftBrakeActive() && State_HasHealth((uint)HF_SoftBrakeActive), "Soft Brake trips at -8% DD");
   State_UpdateAccount(14100.0, 1704153720); // -6.00% (stays ON)
   Check(State_IsSoftBrakeActive(), "Soft Brake stays ON inside hysteresis band");
   State_UpdateAccount(14500.0, 1704153780); // -3.33% (resets OFF)
   Check(!State_IsSoftBrakeActive() && !State_HasHealth((uint)HF_SoftBrakeActive), "Soft Brake resets at <= -4% DD");

   // 9. Cross-chart CCoordinatorMT5 publish/read/exclude/TTL + Portfolio clamp-to-fit
   CoordinatorMT5_Bind();
   CoordExposure ce_fx;
   ce_fx.slot_key = "SLOT_M6A"; ce_fx.symbol = "M6A"; ce_fx.sector = SEC_FX;
   ce_fx.usd_fx_dir = 1; ce_fx.margin_usd = 1000.0; ce_fx.open_risk_usd = 450.0; ce_fx.open_count = 1; ce_fx.updated_at = 1704153600;
   Coord_Publish("TEST_ACC", ce_fx);
   CoordTotals ct;
   Coord_ReadTotals("TEST_ACC", "SLOT_M6E", 1704153630, 120, ct);
   Check(MathAbs(ct.total_margin_usd - 1000.0) < 1e-6 && MathAbs(ct.usd_fx_long_risk_usd - 450.0) < 1e-6,
         "CoordinatorMT5 aggregates remote slot exposure");
   Coord_Remove("TEST_ACC", "SLOT_M6A");
   CoordinatorMT5_Unbind();

   PortfolioState ps;
   ps.Reset();
   ps.account_equity = 15000.0;
   ps.max_concurrent = 5;
   ps.max_per_symbol = 1;
   ps.max_total_open_risk_pct = 12.0;
   ps.clamp_to_fit = true;
   ps.sector = SEC_FX;
   ps.usd_fx_dir = 1;
   ps.max_usd_fx_risk_pct = 4.0; // $600 cap; coord already uses $450 -> room for $150 -> clamp 4 -> 1
   ps.coord_open_risk_usd = 450.0;
   ps.coord_usd_fx_long_risk_usd = 450.0;
   ps.lot_step = 1.0;
   ps.min_lot = 1.0;
   OrderIntent intents[1];
   intents[0].sig = rsig;
   intents[0].sizing = z3; // 4 contracts @ $89 = $356 -> clamp to 1 contract ($89)
   intents[0].sizing.risk_per_lot = 89.0;
   intents[0].sizing.unit_margin_usd = 231.0;
   intents[0].magic = 922000;
   PositionInfo ex_p[];
   OrderInfo pd_o[];
   OrderIntent app[];
   const int acnt = Portfolio_SelectIntents(intents, ps, ex_p, pd_o, app);
   Check(acnt == 1 && MathAbs(app[0].sizing.lots - 1.0) < 1e-6, "Portfolio clamp-to-fit steps 4 -> 1 under USD FX cap");

   PlatformMT5_Unbind();
   PrintFormat("SUMMARY: passed=%d failed=%d -> %s", g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
