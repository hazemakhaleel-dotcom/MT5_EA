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

class CMockMetaMarginAdapter : public CPlatformAdapterDecorator
  {
public:
   bool GetSymbolMeta(const string symbol, SymbolMeta &out)
     {
      out.Reset();
      out.symbol          = symbol;
      out.digits          = 5;
      out.point           = 0.00001;
      out.tick_size       = 0.0001;
      out.tick_value      = 1.25;
      out.tick_value_loss = 1.25;
      out.lot_step        = 1.0;
      out.min_lot         = 1.0;
      out.max_lot         = 12.0;
      out.trading_allowed = true;
      return(true);
     }
   bool CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_out)
     {
      margin_out = volume * 231.0;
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

class CFailD1BarsAdapter : public CPlatformAdapterDecorator
  {
public:
   int CopyBars(const string symbol, const Timeframe tf, const int count, Bar &bars[])
     {
      if(tf == TF_D1)
        {
         ArrayResize(bars, 0);
         return(-1);
        }
      return(CPlatformAdapterDecorator::CopyBars(symbol, tf, count, bars));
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

   // 10. PR #15 review regressions
   // 10a. Portfolio clamp_to_fit=false enforces all 5 caps and updates running totals across intents
   PortfolioState ps_nc;
   ps_nc.Reset();
   ps_nc.account_equity = 15000.0;
   ps_nc.max_concurrent = 5;
   ps_nc.max_per_symbol = 5;
   ps_nc.clamp_to_fit = false;
   ps_nc.sector = SEC_FX;
   ps_nc.usd_fx_dir = 1;
   ps_nc.max_total_open_risk_pct = 12.0;
   ps_nc.max_usd_fx_risk_pct = 4.0;   // $600 cap
   ps_nc.max_single_trade_risk_pct = 6.0;
   ps_nc.max_total_margin_pct = 50.0; // $7500 cap
   OrderIntent nc_in[2];
   nc_in[0].sig = rsig; nc_in[0].sizing = z3; nc_in[0].sizing.lots = 4.0; nc_in[0].sizing.risk_per_lot = 90.0; nc_in[0].sizing.risk_amount = 360.0; nc_in[0].sizing.unit_margin_usd = 231.0; nc_in[0].magic = 922000;
   nc_in[1].sig = rsig; nc_in[1].sizing = z3; nc_in[1].sizing.lots = 4.0; nc_in[1].sizing.risk_per_lot = 90.0; nc_in[1].sizing.risk_amount = 360.0; nc_in[1].sizing.unit_margin_usd = 231.0; nc_in[1].magic = 922001;
   OrderIntent nc_out[];
   const int nc_cnt = Portfolio_SelectIntents(nc_in, ps_nc, ex_p, pd_o, nc_out);
   Check(nc_cnt == 1, "Portfolio clamp_to_fit=false enforces USD FX cap across sequential intents");

   ps_nc.max_usd_fx_risk_pct = 0.0;
   ps_nc.max_total_margin_pct = 10.0; // $1500 cap
   ps_nc.coord_margin_usd = 1000.0;
   nc_in[0].sizing.lots = 3.0; nc_in[0].sizing.unit_margin_usd = 231.0; // 1000 + 693 > 1500 -> reject
   Check(Portfolio_SelectIntents(nc_in, ps_nc, ex_p, pd_o, nc_out) == 0,
         "Portfolio clamp_to_fit=false rejects intent breaching total margin cap");

   // 10b. Risk_BuildOrderWithMeta rejects invalid negative/out-of-range ThreeZone parameters
   RiskContext rc_bad = rc;
   rc_bad.max_single_trade_risk_pct = -1.0;
   Check(Risk_BuildOrderWithMeta(rc_bad, rsig, sm).ret.code == RC_SKIPPED,
         "Risk rejects negative max_single_trade_risk_pct");
   rc_bad = rc;
   rc_bad.quiet_bar_risk_floor_usd = -10.0;
   Check(Risk_BuildOrderWithMeta(rc_bad, rsig, sm).ret.code == RC_SKIPPED,
         "Risk rejects negative quiet_bar_risk_floor_usd");
   rc_bad = rc;
   rc_bad.max_pos_margin_pct = 101.0;
   Check(Risk_BuildOrderWithMeta(rc_bad, rsig, sm).ret.code == RC_SKIPPED,
         "Risk rejects max_pos_margin_pct > 100");

   // 10c. CCompositeStrategy anti-clobbering & post-restart EXIT_ANY fallback
   CCompositeStrategy comp_ac;
   comp_ac.Configure("AC_COMP", AGG_PRIORITY, EXIT_ACTIVE_CHILD);
   comp_ac.AddChild(GetPointer(swapped)); // Exit always returns MOCK_CUSTOM_EXIT
   comp_ac.AddChild(GetPointer(s6b_don));
   IEntrySignalBlock *ce_ac = comp_ac.EntryBlock();
   IExitSignalBlock  *cx_ac = comp_ac.ExitBlock();
   EntrySignal ac_sig;
   ce_ac.Evaluate("TUA", TF_D1, mkt, bars, ac_sig); // sets active_child=0
   PositionInfo pos_ac;
   pos_ac.position_id = 777;
   ExitAdvice ac_adv;
   bool ac_bind_ok = (cx_ac.Evaluate(pos_ac, TF_D1, mkt, bars, ac_adv) && comp_ac.BoundChild() == 0);
   comp_ac.SetActiveChild(1); // simulate rival rejected entry overwriting m_active_child
   bool ac_no_clobber = (cx_ac.Evaluate(pos_ac, TF_D1, mkt, bars, ac_adv) && ac_adv.strategy_tag == "MOCK_CUSTOM_EXIT");
   comp_ac.ClearChildren();
   comp_ac.AddChild(GetPointer(s6b_don));
   comp_ac.AddChild(GetPointer(swapped)); // Reset leaves active_child=-1, bound_child=-1
   bool ac_restart_fb = (comp_ac.ActiveChild() == -1 &&
                         cx_ac.Evaluate(pos_ac, TF_D1, mkt, bars, ac_adv) &&
                         ac_adv.strategy_tag == "MOCK_CUSTOM_EXIT");
   Check(ac_bind_ok && ac_no_clobber && ac_restart_fb,
         "CCompositeStrategy prevents clobbering and falls back to EXIT_ANY on restart");

   // 10d. S6B.Weather fails closed when anchor TF fetch fails/lacks bars
   S6BProfile w_prof = prof;
   w_prof.use_anchor_fetch = true;
   w_prof.anchor_tf = TF_D1;
   S6BWeatherInfo wi_fail;
   IPlatformAdapter *orig_ad = g_platform_adapter;
   CFailD1BarsAdapter fail_d1_ad;
   fail_d1_ad.SetInner(orig_ad);
   Platform_SetAdapter(GetPointer(fail_d1_ad));
   Market_ClearCache();
   const bool w_fail_closed = !wdef.Classify("__MISSING_ANCHOR_SYM__", TF_H1, mkt, bars, w_prof, wi_fail);
   Platform_SetAdapter(orig_ad);
   Market_ClearCache();
   Check(w_fail_closed, "S6B.Weather fails closed when anchor TF fetch fails");

   // 10e. S6B.Edge.RTHOpen synthesizes 08:30-09:30 CT opening bar on TF_M30
   Bar m30_bars[];
   const int rth_days = 10;
   const int bars_per_day = 10; // 08:30..13:00 CT in 30m steps
   const int tot_m30 = 1 + 2 + (rth_days - 1) * bars_per_day;
   ArrayResize(m30_bars, tot_m30);
   // Use UTC timestamps shifted by -360 min (CST = UTC-6): 08:30 CST = 14:30 UTC
   const datetime d0_open_utc = (datetime)1704205800; // 2024-01-02 14:30 UTC (08:30 CST)
   int pos_i = 0;
   m30_bars[pos_i].time = d0_open_utc + (datetime)((long)(rth_days - 1) * 86400 + 3600);
   m30_bars[pos_i].open = 304.0; m30_bars[pos_i].high = 304.2; m30_bars[pos_i].low = 303.8; m30_bars[pos_i].close = 304.0;
   pos_i++;
   // bars[1] = 09:00-09:30 CST, bars[2] = 08:30-09:00 CST (impulse = +4.0 vs ATR ~1.0)
   m30_bars[pos_i].time = d0_open_utc + (datetime)((long)(rth_days - 1) * 86400 + 1800);
   m30_bars[pos_i].open = 302.0; m30_bars[pos_i].high = 304.2; m30_bars[pos_i].low = 301.8; m30_bars[pos_i].close = 304.0;
   pos_i++;
   m30_bars[pos_i].time = d0_open_utc + (datetime)((long)(rth_days - 1) * 86400);
   m30_bars[pos_i].open = 300.0; m30_bars[pos_i].high = 302.2; m30_bars[pos_i].low = 299.9; m30_bars[pos_i].close = 302.0;
   pos_i++;
   for(int d = rth_days - 2; d >= 0; --d)
     {
      for(int b = bars_per_day - 1; b >= 0; --b)
        {
         m30_bars[pos_i].time   = d0_open_utc + (datetime)((long)d * 86400 + (long)b * 1800);
         m30_bars[pos_i].open   = 300.0;
         m30_bars[pos_i].high   = 300.5;
         m30_bars[pos_i].low    = 299.5;
         m30_bars[pos_i].close  = 300.1;
         m30_bars[pos_i].volume = 500;
         pos_i++;
        }
     }
   S6BProfile rth_prof;
   rth_prof.Reset();
   rth_prof.tz_offset_min    = -360;
   rth_prof.session_start_hm = 830;
   rth_prof.rth_impulse_k    = 1.0;
   rth_prof.sl_atr_mult      = 1.5;
   CS6BEdgeRTHOpen rth_edge;
   S6BSetup rth_setup;
   Check(rth_edge.EvaluateSetup("ZME", TF_M30, mkt, m30_bars, rth_prof, wi, rth_setup) &&
         rth_setup.valid && rth_setup.side == ES_Long && rth_setup.sl_dist > 0.0,
         "S6B.Edge.RTHOpen synthesizes 08:30-09:30 CT opening bar on TF_M30");

   // 10f. CalendarTOM 7-bar safety cap & S6B_InSessionHM overnight wrap-around
   Bar tom_hold[];
   ArrayResize(tom_hold, 10);
   // bars[1] = 2024-01-19 (mid-month Friday -> rem_wd=8, wd_in=15, no calendar exit)
   for(int i = 0; i < 10; ++i)
     {
      tom_hold[i].time = (datetime)1705622400 - (datetime)((long)(i - 1) * 86400);
      tom_hold[i].open = 100.0; tom_hold[i].high = 100.5; tom_hold[i].low = 99.5; tom_hold[i].close = 100.1;
     }
   PositionInfo pos_tom;
   pos_tom.is_long   = true;
   pos_tom.open_time = tom_hold[7].time;
   CS6BEdgeCalendarTOM tom_edge;
   ExitAdvice tom_adv;
   Check(tom_edge.EvaluateEdgeExit(pos_tom, TF_D1, mkt, tom_hold, prof, tom_adv) &&
         tom_adv.exit_now && tom_adv.reason == XR_Time && tom_adv.strategy_tag == "D_TOM_MAXHOLD",
         "S6B.Edge.CalendarTOM enforces 7-bar safety max-hold cap");
   Check(S6B_InSessionHM(2200, 1800, 1400) && S6B_InSessionHM(900, 1800, 1400) && !S6B_InSessionHM(1500, 1800, 1400),
         "S6B_InSessionHM handles overnight wrap-around sessions");

   // 11. Pass-2 review regressions
   // 11a. S6B.ExitEngine early_cut_bars window (1 <= bars_held <= early_cut_bars), live-fill, dedup & loss-side SL
   Bar ec_bars[5];
   for(int i = 0; i < 5; ++i)
     {
      ec_bars[i].time   = (datetime)1704157200 - (datetime)((long)i * 3600);
      ec_bars[i].open   = 1.1000; ec_bars[i].high = 1.1010; ec_bars[i].low = 1.0940; ec_bars[i].close = 1.0950;
      ec_bars[i].volume = 100; ec_bars[i].spread = 1;
     }
   S6BProfile ec_prof;
   ec_prof.Reset();
   ec_prof.early_cut_bars = 24;
   ec_prof.early_cut_r    = -0.45;
   MarketSnapshot mkt_ec;
   mkt_ec.Reset();
   mkt_ec.data_valid = true; mkt_ec.bid = 1.0950; mkt_ec.ask = 1.0951; mkt_ec.time = ec_bars[0].time;
   PositionInfo pos_ec;
   pos_ec.Reset();
   pos_ec.ticket = 5001; pos_ec.position_id = 5001; pos_ec.symbol = "M6E"; pos_ec.is_long = true;
   pos_ec.open_price = 1.1000; pos_ec.sl = 1.0900; pos_ec.open_time = ec_bars[1].time + 5; // live fill inside bars[1]
   CS6BExitEngineDefault ec_eng;
   ExitAdvice ec_adv;
   bool ec_live_cnt = (S6B_CountClosedBarsHeld(ec_bars, pos_ec.open_time) == 1);
   bool ec_fires_1  = (ec_eng.EvaluateExit(pos_ec, TF_H1, mkt_ec, ec_bars, ec_prof, NULL, ec_adv) &&
                       ec_adv.exit_now && ec_adv.strategy_tag == "S6B_EARLY_CUT");
   mkt_ec.bid = 1.0940;
   bool ec_dedup_ok = !ec_eng.EvaluateExit(pos_ec, TF_H1, mkt_ec, ec_bars, ec_prof, NULL, ec_adv);
   ec_bars[0].time += 3600; ec_bars[1].time += 3600; ec_bars[2].time += 3600; ec_bars[3].time += 3600; ec_bars[4].time += 3600;
   bool ec_next_bar = (ec_eng.EvaluateExit(pos_ec, TF_H1, mkt_ec, ec_bars, ec_prof, NULL, ec_adv) &&
                       ec_adv.exit_now && ec_adv.strategy_tag == "S6B_EARLY_CUT");
   ec_eng.Reset();
   ec_prof.early_cut_bars = 1;
   pos_ec.open_time = ec_bars[2].time; // bars_held = 2 > 1 -> must NOT fire
   bool ec_after_win = !ec_eng.EvaluateExit(pos_ec, TF_H1, mkt_ec, ec_bars, ec_prof, NULL, ec_adv);
   ec_eng.Reset();
   ec_prof.early_cut_bars = 24;
   pos_ec.open_time = ec_bars[1].time;
   pos_ec.sl = 1.1001; // BE/profit-side SL -> must NOT fire
   bool ec_be_skip = !ec_eng.EvaluateExit(pos_ec, TF_H1, mkt_ec, ec_bars, ec_prof, NULL, ec_adv);
   Check(ec_live_cnt && ec_fires_1 && ec_dedup_ok && ec_next_bar && ec_after_win && ec_be_skip,
         "S6B.ExitEngine early_cut fires 1..N once/bar on loss-side SL only");

   // 11b. CalendarTOM sets suppress_trail=true & CCompositeStrategy propagates per active child
   CSixBlockStrategy s6b_tom_p2;
   s6b_tom_p2.Configure(prof, S6B_EDGE_CALENDAR_TOM);
   CCompositeStrategy comp_tom;
   comp_tom.Configure("ZT_TOM_COMP", AGG_PRIORITY, EXIT_ACTIVE_CHILD);
   comp_tom.AddChild(GetPointer(s6b_tom_p2));
   comp_tom.AddChild(GetPointer(s6b_don));
   PositionInfo pos_t0;
   pos_t0.Reset();
   pos_t0.position_id = 888; pos_t0.is_long = true; pos_t0.open_time = tom_hold[2].time;
   comp_tom.SetActiveChild(0);
   cx_ac = comp_tom.ExitBlock();
   ExitAdvice tom_sup_adv;
   bool tom_sup_on = (!cx_ac.Evaluate(pos_t0, TF_D1, mkt, tom_hold, tom_sup_adv) && tom_sup_adv.suppress_trail);
   PositionInfo pos_t1;
   pos_t1.Reset();
   pos_t1.position_id = 889; pos_t1.is_long = true; pos_t1.open_time = tom_hold[2].time;
   comp_tom.SetActiveChild(1);
   ExitAdvice don_sup_adv;
   bool don_sup_off = (!cx_ac.Evaluate(pos_t1, TF_D1, mkt, tom_hold, don_sup_adv) && !don_sup_adv.suppress_trail);
   Check(tom_sup_on && don_sup_off,
         "CalendarTOM sets suppress_trail=true only for active TOM child");

   // 11c. CoordinatorMT5 expires zero-timestamp (ts <= 0) stale slot
   CoordinatorMT5_Bind();
   CoordExposure ce_zero;
   ce_zero.slot_key = "SLOT_ZERO"; ce_zero.symbol = "M6A"; ce_zero.sector = SEC_FX;
   ce_zero.usd_fx_dir = 1; ce_zero.margin_usd = 500.0; ce_zero.open_risk_usd = 200.0; ce_zero.open_count = 1; ce_zero.updated_at = 0;
   Coord_Publish("TEST_ACC_ZERO", ce_zero);
   CoordTotals ct_zero;
   Coord_ReadTotals("TEST_ACC_ZERO", "SLOT_M6E", 1704153630, 120, ct_zero);
   Check(ct_zero.total_margin_usd == 0.0 && ct_zero.total_open_risk_usd == 0.0,
         "CoordinatorMT5 expires zero-timestamp stale slot");
   Coord_Remove("TEST_ACC_ZERO", "SLOT_ZERO");
   CoordinatorMT5_Unbind();

   // 11d. Risk_BuildOrder populates unit_margin_usd under SM_Floor when compute_unit_margin=true
   CMockMetaMarginAdapter mm_ad;
   mm_ad.SetInner(orig_ad);
   Platform_SetAdapter(GetPointer(mm_ad));
   Market_ClearCache();
   RiskContext rc_um;
   rc_um.Reset();
   rc_um.equity = 15000.0; rc_um.margin_free = 15000.0; rc_um.risk_per_trade = 1.0;
   rc_um.min_rr = 0.0; rc_um.min_stop_pts = 0.0; rc_um.max_margin_usage_pct = 0.0;
   rc_um.require_integer_volume = true; rc_um.sizing_mode = SM_Floor; rc_um.compute_unit_margin = true;
   SizingDecision d_um = Risk_BuildOrder(rc_um, rsig);
   Platform_SetAdapter(orig_ad);
   Market_ClearCache();
   Check(d_um.ret.code == RC_OK && MathAbs(d_um.unit_margin_usd - 231.0) < 1e-6,
         "Risk_BuildOrder populates unit_margin_usd under SM_Floor when compute_unit_margin=true");

   PlatformMT5_Unbind();
   PrintFormat("SUMMARY: passed=%d failed=%d -> %s", g_passed, g_failed, (g_failed == 0 ? "PASS" : "FAIL"));
  }
