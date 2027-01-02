#include <fstream>
#include <sstream>

static int g_e2e_pass = 0;
static int g_e2e_fail = 0;
static void ECheck(bool cond, const string& name) {
    if (cond) { g_e2e_pass++; std::printf("[PASS] %s\n", name.c_str()); }
    else { g_e2e_fail++; std::printf("[FAIL] %s\n", name.c_str()); }
    std::fflush(stdout);
}

static void ResetEnv(const string& sym = "EURUSD", long acct_mode = ACCOUNT_MARGIN_MODE_RETAIL_HEDGING) {
    g_env() = MockEnv{};
    g_env().chart_symbol = sym;
    g_env().chart_tf = PERIOD_H1;
    g_env().account_mode = acct_mode;
    g_env().server_time = 1735689600;
    g_env().tick_time = 0;
    g_env().bid = 1.10000;
    g_env().ask = 1.10012;
    g_env().equity = 10000.0;
    g_env().balance = 10000.0;
    g_env().margin_free = 10000.0;
    g_env().calc_pnl = false;
    g_env().commission_per_lot = 0.0;
    AMP_Unbind();
    PlatformMT5_Bind();
    Market_ClearCache();
    g_mt5_adapter.ResetCaches();
    INP_StrategyId              = STRAT_EMA_CROSS;
    INP_KernelStartPaused       = false;
    INP_KernelStartKill         = false;
    INP_KernelClearLatches      = false;
    INP_KernelAssetClass        = AC_Auto;
    INP_KernelDistanceUnit      = DU_Auto;
    INP_KernelPersistState      = true;
    INP_MarketUseSessionFilter  = false;
    INP_MarketSessionStart      = "00:00";
    INP_MarketSessionEnd        = "24:00";
    INP_MarketUseEntryCutoff    = false;
    INP_MarketEntryCutoff       = "00:00";
    INP_MarketUseDailyBreak     = false;
    INP_MarketBreakStart        = "16:00";
    INP_MarketBreakEnd          = "17:00";
    INP_MarketFlattenFriOnly    = false;
    INP_MarketFriFlatten        = "";
    INP_MarketEarlyCloseDates   = "";
    INP_MarketTzOffsetMin       = 0;
    INP_MarketExpiryBlockDays   = 0;
    INP_MarketExpiryFlattenHrs  = 0;
    INP_StateMaxDailyDDPct      = 5.0;
    INP_StateKillOnDailyDD      = false;
    INP_StateMaxTotalDDPct      = 0.0;
    INP_StateKillOnTotalDD      = false;
    INP_RiskPerTradePct         = 1.0;
    INP_RiskMaxVolumeCap        = 0.0;
    INP_RiskRequireIntVol       = false;
    INP_RiskRoundTurnCost       = 0.0;
    INP_PortfolioMaxOpenRiskPct = 0.0;
    INP_PortfolioSingleStratNet = false;
    INP_ExecAllowDeferredSL     = true;
    INP_PMTriggerPriceMode      = TPM_BidAsk;
    INP_AMPEnable               = false;
    INP_AMPApplyMarginCutoff    = true;
    INP_AMPEntryCutoff          = "15:30";
    INP_AMPFlatten              = "15:45";
    INP_AMPServerToCTOffsetMin  = 0;
    INP_AMPMarginSafetyMult     = 2.0;
    INP_AMPMinMarginPerCtr      = 0.0;
}

static std::vector<MqlRates> LoadCSV(const string& path) {
    std::vector<MqlRates> asc;
    std::ifstream in(path);
    if (!in.is_open()) {
        std::fprintf(stderr, "[ERROR] LoadCSV: failed to open %s\n", path.c_str());
        return asc;
    }
    string line;
    if (!std::getline(in, line)) return asc; // header
    int line_no = 1;
    while (std::getline(in, line)) {
        line_no++;
        if (line.empty()) continue;
        std::stringstream ss(line);
        string t_s, o_s, h_s, l_s, c_s, v_s;
        if (!std::getline(ss, t_s, ',') || !std::getline(ss, o_s, ',') ||
            !std::getline(ss, h_s, ',') || !std::getline(ss, l_s, ',') ||
            !std::getline(ss, c_s, ',') || !std::getline(ss, v_s, ',')) {
            std::fprintf(stderr, "[WARN] LoadCSV: malformed row %d in %s\n", line_no, path.c_str());
            continue;
        }
        try {
            auto parse_ll = [](const string& s, long long& out) -> bool {
                size_t pos = 0;
                out = std::stoll(s, &pos);
                while (pos < s.size() && (s[pos] == ' ' || s[pos] == '\r' || s[pos] == '\t')) pos++;
                return pos == s.size();
            };
            auto parse_d = [](const string& s, double& out) -> bool {
                size_t pos = 0;
                out = std::stod(s, &pos);
                while (pos < s.size() && (s[pos] == ' ' || s[pos] == '\r' || s[pos] == '\t')) pos++;
                return pos == s.size() && std::isfinite(out);
            };
            MqlRates r;
            long long t_val = 0, v_val = 0;
            if (!parse_ll(t_s, t_val) || !parse_d(o_s, r.open) || !parse_d(h_s, r.high) ||
                !parse_d(l_s, r.low) || !parse_d(c_s, r.close) || !parse_ll(v_s, v_val)) {
                std::fprintf(stderr, "[WARN] LoadCSV: strict parse failed on row %d in %s\n", line_no, path.c_str());
                continue;
            }
            r.time = static_cast<datetime>(t_val);
            r.tick_volume = v_val;
            const double oc_max = std::max(r.open, r.close);
            const double oc_min = std::min(r.open, r.close);
            if (r.time <= 0 || r.open <= 0.0 || r.close <= 0.0 || r.low <= 0.0 ||
                r.high < oc_max - 1e-12 || r.low > oc_min + 1e-12 || r.high < r.low) {
                std::fprintf(stderr, "[WARN] LoadCSV: invalid OHLC geometry on row %d in %s\n", line_no, path.c_str());
                continue;
            }
            if (!asc.empty() && r.time <= asc.back().time) {
                std::fprintf(stderr, "[WARN] LoadCSV: non-monotonic timestamp on row %d in %s\n", line_no, path.c_str());
                continue;
            }
            asc.push_back(r);
        } catch (...) {
            std::fprintf(stderr, "[WARN] LoadCSV: parse error on row %d in %s\n", line_no, path.c_str());
        }
    }
    return asc;
}

static void SetCrossBars(datetime t_now, bool bull, int n = 80, double base = 1.10000) {
    g_env().bars.clear();
    g_env().bars.resize(static_cast<size_t>(n));
    for (int i = 0; i < n; ++i) {
        double px = bull
            ? ((i >= 2) ? (base - (double)(n - i) * 0.00010) : (base + 0.00450))
            : ((i >= 2) ? (base + (double)(n - i) * 0.00010) : (base - 0.00450));
        MqlRates r;
        r.time = t_now - (datetime)(i * 3600);
        r.open = px - 0.00010;
        r.high = px + 0.00035;
        r.low  = px - 0.00035;
        r.close = px;
        r.tick_volume = 100;
        g_env().bars[static_cast<size_t>(i)] = r;
    }
    g_env().server_time = t_now + 60;
    g_env().bid = g_env().bars[0].close;
    g_env().ask = g_env().bid + 0.00010;
}

// Pure in-memory non-MT5 adapter for E2E-23 swap proof (0 MT5 API calls).
struct CMockLogSink : public ILogSink {
    int opens = 0, closes = 0, writes = 0;
    bool Open(const string, const bool) override { opens++; return true; }
    void Close() override { closes++; }
    void Write(const string, const string, const string, const string) override { writes++; }
};

struct CMockPlatformAdapter : public IPlatformAdapter {
    string sym = "SIMUSD";
    Timeframe tf = TF_H1;
    datetime now = 1735689600;
    double bid = 1.20000, ask = 1.20010;
    double equity = 20000.0;
    ulong next_id = 4000;
    int sends = 0, modifies = 0, closes = 0, cancels = 0;
    MqlArray<PositionInfo> open_pos;
    MqlArray<OrderInfo> open_ord;
    std::map<ulong, DealInfo> deals;

    bool GetSymbolMeta(const string s, SymbolMeta& out) override {
        out.Reset(); out.symbol = s; out.digits = 5; out.point = 0.00001; out.tick_size = 0.00001;
        out.tick_value = 1.0; out.tick_value_loss = 1.0; out.contract_size = 100000.0;
        out.lot_step = 0.01; out.min_lot = 0.01; out.max_lot = 100.0;
        out.stop_level_pts = 0; out.freeze_level_pts = 0; out.trading_allowed = true;
        return true;
    }
    void RefreshDynamicLevels(const string, SymbolMeta& meta) override {
        meta.stop_level_pts = 0; meta.freeze_level_pts = 0;
    }
    bool GetTick(const string, TickInfo& out) override {
        out.Reset(); out.time = now; out.bid = bid; out.ask = ask; out.latency_ms = 5; out.valid = true;
        return true;
    }
    int CopyBars(const string, const Timeframe, const int count, MqlArray<Bar>& bars) override {
        bars.data.resize(static_cast<size_t>(count));
        for (int i = 0; i < count; ++i) {
            bars[i].Reset(); bars[i].time = now - (datetime)(i * 3600);
            bars[i].open = bid; bars[i].high = bid + 0.0005; bars[i].low = bid - 0.0005; bars[i].close = bid;
            bars[i].volume = 50;
        }
        return count;
    }
    datetime GetBarTime(const string, const Timeframe, const int shift) override {
        return now - (datetime)(shift * 3600);
    }
    int GetBarsSince(const string, const Timeframe, const datetime f, const datetime t) override {
        return (t >= f) ? static_cast<int>((t - f) / 3600) : -1;
    }
    bool IsSessionOpen(const string, bool& out_open) override { out_open = true; return true; }
    bool GetAccountInfo(double& eq, double& bal, double& mf) override { eq = equity; bal = equity; mf = equity; return true; }
    AccountMarginMode GetAccountMode() override { return AM_Netting; }
    bool IsConnected() override { return true; }
    bool IsTradeAllowed() override { return true; }
    bool CheckMargin(const string, const EntrySide, const double vol, const double, double& m) override {
        m = vol * 1000.0; return true;
    }
    datetime GetServerTime() override { return now; }
    string GetDefaultSymbol() override { return sym; }
    Timeframe GetDefaultTimeframe() override { return tf; }
    ulong GetTickCountMs() override { return 1000; }
    void SleepMs(const uint) override {}
    RetInfo SendOrder(const SendRequest& req, SendResult& out) override {
        sends++;
        out.Reset();
        ulong id = next_id++;
        PositionInfo p; p.Reset();
        p.ticket = id; p.symbol = req.symbol; p.is_long = (req.side == ES_Long);
        p.volume = req.volume; p.open_price = (req.side == ES_Long ? ask : bid);
        p.sl = req.sl; p.tp = req.tp; p.open_time = now; p.magic = req.magic; p.comment = req.comment;
        open_pos.data.push_back(p);
        out.order_ticket = id; out.deal_ticket = id + 10000; out.position_ticket = id;
        out.price_filled = p.open_price; out.volume_filled = req.volume; out.ret = RetOk("SIM_FILLED");
        DealInfo d; d.Reset();
        d.deal_ticket = out.deal_ticket; d.order_ticket = id; d.position_id = id;
        d.symbol = req.symbol; d.direction = DEAL_DIR_IN; d.volume = req.volume; d.price = p.open_price;
        d.magic = req.magic; d.time = now; deals[d.deal_ticket] = d;
        return out.ret;
    }
    RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp) override {
        modifies++;
        for (auto& p : open_pos.data) {
            if (p.ticket == ticket) { p.sl = sl; p.tp = tp; return RetOk("SIM_MOD"); }
        }
        return RetMake(RC_SKIPPED, 0, "NOT_FOUND");
    }
    RetInfo ClosePosition(const ulong ticket, const int) override {
        closes++;
        for (auto it = open_pos.data.begin(); it != open_pos.data.end(); ++it) {
            if (it->ticket == ticket) {
                DealInfo d; d.Reset();
                d.deal_ticket = next_id++ + 20000; d.position_id = ticket;
                d.symbol = it->symbol; d.direction = DEAL_DIR_OUT; d.volume = it->volume;
                d.profit = 77.50; d.magic = it->magic; d.time = now; deals[d.deal_ticket] = d;
                open_pos.data.erase(it);
                return RetOk("SIM_CLOSED");
            }
        }
        return RetMake(RC_SKIPPED, 0, "NOT_FOUND");
    }
    RetInfo CancelOrder(const ulong) override { cancels++; return RetMake(RC_SKIPPED, 0, "NONE"); }
    int GetOpenPositions(const string sf, const ulong mb, const bool fm, MqlArray<PositionInfo>& out) override {
        out.data.clear();
        for (const auto& p : open_pos.data) {
            if (sf != "" && p.symbol != sf) continue;
            if (fm && !TSB::IsOwnedMagic(p.magic, mb)) continue;
            out.data.push_back(p);
        }
        return static_cast<int>(out.data.size());
    }
    int GetOpenOrders(const string, const ulong, const bool, MqlArray<OrderInfo>& out) override {
        out.data.clear(); return 0;
    }
    bool GetPositionOpenMagic(const ulong pid, ulong& magic_out) override {
        for (const auto& kv : deals) {
            if (kv.second.position_id == pid && kv.second.direction == DEAL_DIR_IN) {
                magic_out = kv.second.magic; return true;
            }
        }
        return false;
    }
    bool GetDealInfo(const ulong dt, DealInfo& out) override {
        auto it = deals.find(dt);
        if (it == deals.end()) return false;
        out = it->second; return true;
    }
    int GetLastErrorCode() override { return 0; }
    string GetAccountIdentity() override { return "InMem_1"; }
};

// Plug-and-play dummy strategy for E2E-24 & E2E-25.
struct CDummyEntry : public IEntrySignalBlock {
    string tag;
    int strength = 80;
    bool fire = true;
    int reset_calls = 0;
    EntrySide side = ES_Long;
    string Name() override { return tag; }
    int RequiredBars() override { return 1; }
    void Reset() override { reset_calls++; }
    bool Evaluate(const string sym, const Timeframe, const MarketSnapshot& mkt, const MqlArray<Bar>&, EntrySignal& out) override {
        if (!fire) return false;
        fire = false;
        out.Reset(); out.symbol = sym; out.side = side; out.order_kind = OK_Market;
        out.entry_price = (side == ES_Long ? mkt.ask : mkt.bid);
        out.sl_price = (side == ES_Long ? mkt.ask - 0.00100 : mkt.bid + 0.00100);
        out.tp_price = (side == ES_Long ? mkt.ask + 0.00200 : mkt.bid - 0.00200);
        out.strength_0_100 = strength; out.strategy_tag = tag;
        return true;
    }
};

struct CDummyExit : public IExitSignalBlock {
    string tag;
    ulong owned_magic = 0;
    bool fire = false;
    int reset_calls = 0;
    string Name() override { return tag + "_EXIT"; }
    int RequiredBars() override { return 0; }
    void Reset() override { reset_calls++; }
    bool Evaluate(const PositionInfo& pos, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, ExitAdvice& out) override {
        out.Reset();
        if (!fire) return false;
        if (owned_magic != 0 && pos.magic != owned_magic) return false;
        out.exit_now = true; out.reason = XR_Signal; out.strategy_tag = tag;
        return true;
    }
};

struct CDummyBreakoutStrategy : public IStrategy {
    CDummyEntry m_entry;
    CDummyExit  m_exit;
    string tag;
    explicit CDummyBreakoutStrategy(const string& t, int str = 80, EntrySide s = ES_Long) : tag(t) {
        m_entry.tag = t; m_entry.strength = str; m_entry.side = s;
        m_exit.tag = t;
    }
    string Name() override { return tag; }
    void BindMagicBase(const ulong base) override { m_exit.owned_magic = TSB::MagicFor(tag, base); }
    void Reset() override { m_entry.Reset(); m_exit.Reset(); }
    IEntrySignalBlock* EntryBlock() override { return GetPointer(m_entry); }
    IExitSignalBlock*  ExitBlock() override  { return GetPointer(m_exit); }
};

struct CMemStateStore : public IStateStore {
    std::map<string, string> kv;
    bool allow_save = true;
    bool force_load_empty_ok = false;
    int  save_calls = 0;
    bool Save(const string key, const string payload) override {
        save_calls++;
        if (!allow_save) return false;
        kv[key] = payload; return true;
    }
    bool Load(const string key, string& payload) override {
        if (force_load_empty_ok) { payload = ""; return true; }
        auto it = kv.find(key); if (it == kv.end()) return false;
        payload = it->second; return true;
    }
    bool Remove(const string key) override { return kv.erase(key) > 0; }
};

struct CScopedAdapter {
    IPlatformAdapter *orig;
    CScopedAdapter(CPlatformAdapterDecorator &dec) : orig(g_platform_adapter) {
        dec.SetInner(orig);
        Platform_SetAdapter(GetPointer(dec));
    }
    ~CScopedAdapter() { Platform_SetAdapter(orig); }
};

struct CFaultAdapterDecorator : public CPlatformAdapterDecorator {
    bool fail_session = false;
    bool fail_tick = false;
    bool fail_pos_read = false;
    bool fail_ord_read = false;
    bool force_connected = false;
    bool force_close_ok = false;
    bool force_skip_mod = false;
    bool force_zero_margin = false;
    int  tick_calls = 0;
    bool IsConnected() override { return force_connected ? true : CPlatformAdapterDecorator::IsConnected(); }
    bool IsSessionOpen(const string sym, bool &out_open) override {
        if (fail_session) { out_open = false; return false; }
        return CPlatformAdapterDecorator::IsSessionOpen(sym, out_open);
    }
    bool GetTick(const string sym, TickInfo &out) override {
        tick_calls++;
        if (fail_tick) { out.Reset(); out.valid = false; return false; }
        return CPlatformAdapterDecorator::GetTick(sym, out);
    }
    int GetOpenPositions(const string sf, const ulong mb, const bool fm, MqlArray<PositionInfo> &out) override {
        if (fail_pos_read) { out.resize(0); return -1; }
        return CPlatformAdapterDecorator::GetOpenPositions(sf, mb, fm, out);
    }
    int GetOpenOrders(const string sf, const ulong mb, const bool fm, MqlArray<OrderInfo> &out) override {
        if (fail_ord_read) { out.resize(0); return -1; }
        return CPlatformAdapterDecorator::GetOpenOrders(sf, mb, fm, out);
    }
    RetInfo ClosePosition(const ulong t, const int dev) override {
        if (force_close_ok) return RetOk("SENT");
        return CPlatformAdapterDecorator::ClosePosition(t, dev);
    }
    RetInfo ModifyPosition(const ulong t, const double sl, const double tp) override {
        if (force_skip_mod) return RetMakeReason(RC_SKIPPED, 0, RR_NoChanges, "NO_CHANGE_SIM");
        return CPlatformAdapterDecorator::ModifyPosition(t, sl, tp);
    }
    bool CheckMargin(const string sym, const EntrySide s, const double v, const double px, double &out_m) override {
        if (force_zero_margin) { out_m = 0.0; return true; }
        return CPlatformAdapterDecorator::CheckMargin(sym, s, v, px, out_m);
    }
};

struct CPendTimeoutInjectDecorator : public CPlatformAdapterDecorator {
    int sends = 0;
    bool injected = false;
    ulong inj_ticket = 0;
    double inj_vol = 0.0, inj_px = 0.0;
    ulong inj_magic = 0;
    CPendTimeoutInjectDecorator(ulong t, double v, double px, ulong m) : inj_ticket(t), inj_vol(v), inj_px(px), inj_magic(m) {}
    RetInfo SendOrder(const SendRequest&, SendResult &out) override {
        sends++; out.Reset(); out.ret = RetMakeReason(RC_RETRYABLE, 10012, RR_AmbiguousSend, "TIMEOUT"); out.raw_retcode = 10012; return out.ret;
    }
    int GetOpenOrders(const string sf, const ulong mb, const bool fm, MqlArray<OrderInfo> &out) override {
        if (sends >= 1 && !injected) {
            injected = true;
            MockOrd mo; mo.ticket = inj_ticket; mo.symbol = "EURUSD"; mo.type = ORDER_TYPE_BUY_LIMIT;
            mo.volume = inj_vol; mo.price_open = inj_px; mo.magic = inj_magic;
            g_env().orders.push_back(mo);
        }
        return CPlatformAdapterDecorator::GetOpenOrders(sf, mb, fm, out);
    }
};

struct CAuditLogSink : public ILogSink {
    int hits = 0;
    bool Open(const string, const bool) override { return true; }
    void Write(const string, const string, const string ev, const string) override {
        if (ev == "NAKED_POSITION_AUDIT") hits++;
    }
    void Close() override {}
};

struct CAlwaysLongEntry : public IEntrySignalBlock {
    string tag;
    CAlwaysLongEntry(const string t = "ALWAYS_LONG") : tag(t) {}
    string Name() override { return tag; }
    int RequiredBars() override { return 0; }
    void Reset() override {}
    bool Evaluate(const string sym, const Timeframe, const MarketSnapshot& m, const MqlArray<Bar>&, EntrySignal& o) override {
        o.Reset(); o.symbol = sym; o.side = ES_Long; o.order_kind = OK_Market;
        o.entry_price = m.ask; o.sl_price = m.ask - 0.00200; o.tp_price = m.ask + 0.00400;
        o.strength_0_100 = 80; o.strategy_tag = tag;
        return true;
    }
};

template<typename T>
static bool CheckInvalidInput(T &inp, const T bad) {
    const T saved = inp;
    inp = bad;
    const bool rejected = !ValidateInputs();
    inp = saved;
    return rejected;
}

static void RunScenarios() {
    std::printf("[SCENARIO] Running E2E Kernel stress, regression & portability scenarios (E2E-1..111)...\n");

    // 1. Non-reversal exit MUST suppress same-bar opposite re-entry even when entry_on_new_bar_only=false.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelTimeframe = PERIOD_H1;
        INP_KernelEntryOnNewBarOnly = false;
        INP_EntryOncePerBar = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExitEnableEMACross = true; INP_ExitAllowReverse = false;
        INP_ExitMaxHoldBars = 0;
        INP_PMTrailMode = PM_TRAIL_NONE;
        INP_StateErrorStormCount = 5;
        INP_MarketMaxStaleSec = 120;
        OnInit();

        datetime bar_t = 1735689600;
        SetCrossBars(bar_t, false);
        MockPos mp;
        mp.ticket = 5001; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10500; mp.sl = 1.10000; mp.tp = 1.12000;
        mp.time = bar_t - 7200; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-1a: bear cross closes LONG with allow_reverse=false");
        g_env().server_time = bar_t + 120;
        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-1b: unconditional same-bar exit suppression blocks SHORT when entry_on_new_bar_only=false");
        OnDeinit(0);
    }

    // 2. Reversal mode closes LONG and opens fresh SHORT with post-close ATR geometry in same cycle.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelEntryOnNewBarOnly = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExitEnableEMACross = true; INP_ExitAllowReverse = true;
        INP_PMTrailMode = PM_TRAIL_NONE;
        OnInit();

        datetime bar_t = 1735693200;
        SetCrossBars(bar_t, false);
        MockPos mp;
        mp.ticket = 5002; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10500; mp.sl = 1.10000; mp.tp = 1.12000;
        mp.time = bar_t - 7200; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        Kernel_Tick();
        ECheck(g_env().positions.size() == 1 &&
               g_env().positions[0].type == POSITION_TYPE_SELL &&
               g_env().positions[0].sl > g_env().positions[0].open_price &&
               g_env().positions[0].tp < g_env().positions[0].open_price,
               "E2E-2: XR_Reverse closes LONG and opens SHORT with valid post-close SL/TP");
        OnDeinit(0);
    }

    // 3. Stale/quiet tick still expires pending orders & triggers HF_ErrorStorm forced exit on timer.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_MarketMaxStaleSec = 60;
        INP_PMDefaultPendingTTLSec = 300;
        INP_PMTrailMode = PM_TRAIL_NONE;
        OnInit();

        MockOrd mo;
        mo.ticket = 7001; mo.symbol = "EURUSD"; mo.type = ORDER_TYPE_BUY_LIMIT;
        mo.volume = 0.10; mo.price_open = 1.09000; mo.setup_time = g_env().server_time - 600;
        mo.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().orders.push_back(mo);
        g_env().tick_time = g_env().server_time - 300;

        Kernel_Timer();
        ECheck(g_env().orders.empty(), "E2E-3a: stale-tick timer cycle still cancels expired pending order");

        MockPos mp;
        mp.ticket = 7002; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        State_AddHealth(HF_ErrorStorm);
        Kernel_Timer();
        ECheck(g_env().positions.empty(), "E2E-3b: stale-tick timer cycle still executes HF_ErrorStorm forced exit");
        OnDeinit(0);
    }

    // 4. Platform_SendOrder pending order falls back from ORDER_FILLING_RETURN on INVALID_FILL (10030).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().reject_pending_return = true;
        SendRequest req;
        req.symbol = "EURUSD"; req.side = ES_Long; req.kind = OK_Limit; req.volume = 0.10;
        req.price = 1.09500; req.sl = 1.09000; req.tp = 1.10500;
        req.auto_filling = true; req.filling = FP_FOK;
        SendResult res;
        RetInfo ret = Platform_SendOrder(req, res);
        ECheck(ret.code == RC_OK && res.raw_retcode == TRADE_RETCODE_PLACED &&
               g_env().last_filling == ORDER_FILLING_FOK,
               "E2E-4: pending order falls back cleanly from RETURN to FOK on INVALID_FILL");
    }

    // 5. OnTradeTransaction -> MT5_TranslateTradeEvent -> Kernel_OnTradeEvent dedup & post-deinit ignore.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        OnInit();
        MockDeal d_in;
        d_in.ticket = 90001; d_in.order = 8001; d_in.position_id = 8001; d_in.symbol = "EURUSD";
        d_in.entry = DEAL_ENTRY_IN; d_in.volume = 0.10; d_in.price = 1.10000;
        d_in.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE); d_in.time = g_env().server_time;
        g_env().deals[d_in.ticket] = d_in;
        MockDeal d_out = d_in;
        d_out.ticket = 90002; d_out.entry = DEAL_ENTRY_OUT; d_out.profit = 123.45;
        d_out.magic = 0;
        g_env().deals[d_out.ticket] = d_out;

        MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD; tx.deal = 90002;
        MqlTradeRequest tr; MqlTradeResult res;
        OnTradeTransaction(tx, tr, res);
        OnTradeTransaction(tx, tr, res);
        Telemetry st; State_Get(st);
        ECheck(MathAbs(st.cum_pnl - 123.45) < 1e-6,
               "E2E-5a: manual close resolves ownership via DEAL_POSITION_ID and dedups duplicate deal");

        ReconcileReport post_d;
        Exec_Reconcile(post_d);
        MockDeal d_post = d_out;
        d_post.ticket = 90003; d_post.profit = 555.00;
        g_env().deals[d_post.ticket] = d_post;
        OnDeinit(0);
        tx.deal = 90003;
        OnTradeTransaction(tx, tr, res);
        State_Get(st);
        ECheck(MathAbs(st.cum_pnl - 123.45) < 1e-6 && !Exec_IsDirty(),
               "E2E-5b: post-deinit OnTradeTransaction safely ignored (no PnL/dirty mutation)");
    }

    // 6. Forced exit backoff prevents broker hammering (real 2s -> 4s progression).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_ExecMaxRetries = 0;
        INP_StateErrorStormCount = 50;
        OnInit();
        MockPos mp;
        mp.ticket = 7701; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        ReconcileReport r6; Exec_Reconcile(r6);
        State_AddHealth(HF_ErrorStorm);
        g_env().close_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };

        int before = g_env().close_calls;
        PMConfig pmcfg; pmcfg.Reset();
        MarketSnapshot mkt; mkt.Reset(); mkt.symbol = "EURUSD"; mkt.data_valid = false;
        PMStepResult pmres;
        datetime t = g_env().server_time;
        PM_Step("EURUSD", TF_H1, mkt, t + 1, pmcfg, pmres); // attempt 1 -> next try t+3
        bool c1 = (g_env().close_calls == before + 1);
        PM_Step("EURUSD", TF_H1, mkt, t + 2, pmcfg, pmres); // suppressed
        bool c2 = (g_env().close_calls == before + 1);
        PM_Step("EURUSD", TF_H1, mkt, t + 3, pmcfg, pmres); // attempt 2 -> next try t+7
        bool c3 = (g_env().close_calls == before + 2);
        PM_Step("EURUSD", TF_H1, mkt, t + 6, pmcfg, pmres); // suppressed (4s backoff)
        bool c4 = (g_env().close_calls == before + 2);
        PM_Step("EURUSD", TF_H1, mkt, t + 7, pmcfg, pmres); // attempt 3 -> DONE
        ECheck(c1 && c2 && c3 && c4 && g_env().close_calls == before + 3 && g_env().positions.empty(),
               "E2E-6: forced-exit backoff enforces real 2s -> 4s retry spacing");
        OnDeinit(0);
        INP_ExecMaxRetries = 3;
        INP_StateErrorStormCount = 5;
    }

    // 7. Mid-bar Platform_GetBarsSince across a 48-hour weekend gap returns 1.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bars.clear();
        MqlRates b_mon, b_fri;
        b_mon.time = 1736121600; b_mon.open = b_mon.high = b_mon.low = b_mon.close = 1.10000;
        b_fri.time = 1735945200; b_fri.open = b_fri.high = b_fri.low = b_fri.close = 1.09900;
        g_env().bars.push_back(b_mon);
        g_env().bars.push_back(b_fri);
        const int bs = Platform_GetBarsSince("EURUSD", TF_H1, b_fri.time + 1800, b_mon.time + 60);
        ECheck(bs == 1, "E2E-7: mid-bar Platform_GetBarsSince across weekend returns 1 trading bar (not 48)");
    }

    // 8. Risk_BuildIntents allocates margin to stronger signal first.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MqlArray<EntrySignal> msigs(2);
        msigs[0].symbol = "EURUSD"; msigs[0].side = ES_Long; msigs[0].order_kind = OK_Market;
        msigs[0].entry_price = 1.10000; msigs[0].sl_price = 1.09900; msigs[0].tp_price = 1.10200;
        msigs[0].strength_0_100 = 62; msigs[0].strategy_tag = "WEAK";
        msigs[1] = msigs[0];
        msigs[1].strength_0_100 = 92; msigs[1].strategy_tag = "STRONG";

        RiskContext rc;
        rc.equity = 10000.0; rc.margin_free = 1150.0; rc.risk_per_trade = 1.0;
        rc.min_rr = 1.5; rc.min_stop_pts = 10.0; rc.max_margin_usage_pct = 100.0;
        MqlArray<OrderIntent> intents;
        MqlArray<EntrySignal> retry_signals;
        const int icnt = Risk_BuildIntents(rc, msigs, TSB_MAGIC_BASE, intents, retry_signals);
        ECheck(icnt == 2 && intents[0].sig.strategy_tag == "STRONG" &&
               intents[0].sizing.lots > intents[1].sizing.lots && retry_signals.size() == 0,
               "E2E-8: Risk_BuildIntents allocates margin to stronger signal first");
    }

    // 9. Transient REQUOTE/PRICE_CHANGED retries succeed on attempt 3.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_PRICE_CHANGED, TRADE_RETCODE_DONE };
        ExecPolicy pol; pol.Reset(); pol.max_retries = 3; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && rep.attempts == 3 && g_env().positions.size() == 1,
               "E2E-9: transient REQUOTE/PRICE_CHANGED retries succeed cleanly on attempt 3");
    }

    // 10. Repeated INVALID_STOPS trips HF_ErrorStorm latch & Kernel_ResetErrorStorm clears it.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_StateErrorStormCount = 2;
        OnInit();
        g_env().send_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        ExecPolicy pol; pol.Reset(); pol.max_retries = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        ExecReport r1 = Exec_PlaceEntry(pol, req); State_RecordExec(r1.ret);
        ExecReport r2 = Exec_PlaceEntry(pol, req); State_RecordExec(r2.ret);
        ECheck(State_HasHealth((uint)HF_ErrorStorm), "E2E-10a: repeated INVALID_STOPS trips HF_ErrorStorm");
        State_RecordSuccess();
        ECheck(State_HasHealth((uint)HF_ErrorStorm), "E2E-10b: HF_ErrorStorm remains latched after success");
        Kernel_ResetErrorStorm("STRESS_CLEAR");
        ECheck(!State_HasHealth((uint)HF_ErrorStorm), "E2E-10c: Kernel_ResetErrorStorm clears latch");
        OnDeinit(0);
    }

    // 11. DONE_PARTIAL fill flag + partial close retry leave zero exposure.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_DONE_PARTIAL };
        g_env().partial_fill_ratio = 0.5;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 3; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.20; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        Exec_SetPolicy(pol);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && MathAbs(rep.volume_filled - 0.10) < 1e-6,
               "E2E-11a: DONE_PARTIAL records exact partial volume via neutral partial_fill flag");

        g_env().partial_close_once = true;
        RetInfo clr = Exec_ClosePosition(rep.position_ticket, "EURUSD");
        ECheck(clr.code == RC_OK && g_env().positions.empty(),
               "E2E-11b: partial close retries remainder until position fully flat");
    }

    // 12. Disconnect preserves OMS cache; reconnect clears flags.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        OnInit();
        MockPos mp; mp.ticket = 9101; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        Kernel_Tick();
        ECheck(Exec_PositionCount("EURUSD") == 1, "E2E-12a: OMS tracks open position while connected");

        g_env().connected = 0;
        Kernel_Timer();
        ECheck(State_HasHealth((uint)HF_Disconnected) && State_HasHealth((uint)HF_ReconcileMismatch) &&
               Exec_PositionCount("EURUSD") == 1,
               "E2E-12b: disconnect flags health mask and preserves cached position");

        g_env().connected = 1;
        Kernel_Timer();
        ECheck(!State_HasHealth((uint)HF_Disconnected) && !State_HasHealth((uint)HF_ReconcileMismatch),
               "E2E-12c: reconnect clears disconnect and reconcile flags");
        OnDeinit(0);
    }

    // 13. AutoTrading disabled sets HF_TradeDisabled without breaking reconcile.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        OnInit();
        g_env().trade_allowed = 0;
        Kernel_Tick();
        ECheck(State_HasHealth((uint)HF_TradeDisabled) && !State_HasHealth((uint)HF_Disconnected) &&
               !State_HasHealth((uint)HF_ReconcileMismatch),
               "E2E-13: AutoTrading disabled sets HF_TradeDisabled without breaking reconcile");
        g_env().trade_allowed = 1;
        Kernel_Tick();
        ECheck(!State_HasHealth((uint)HF_TradeDisabled), "E2E-13b: re-enabling AutoTrading clears HF_TradeDisabled");
        OnDeinit(0);
    }

    // 14. High latency & wide spread flags.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_StateLatencyWarnMs = 500;
        INP_ExecMaxSpreadPts = 20.0;
        OnInit();
        g_env().ping_us = 1500000;
        g_env().ask = g_env().bid + 0.00050;
        Kernel_Tick();
        ECheck(State_HasHealth((uint)HF_LatencyHigh) && State_HasHealth((uint)HF_SpreadTooWide),
               "E2E-14a: latency and wide spread flags activate simultaneously");
        g_env().ping_us = 20000;
        g_env().ask = g_env().bid + 0.00010;
        Kernel_Tick();
        ECheck(!State_HasHealth((uint)HF_LatencyHigh) && !State_HasHealth((uint)HF_SpreadTooWide),
               "E2E-14b: latency and spread flags clear on recovery");
        OnDeinit(0);
    }

    // 15. Custom overnight session (22->06) & flatten_on_session_end safety on snapshot fail.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_MarketUseSessionFilter = true;
        INP_MarketSessionStart = "22:00";
        INP_MarketSessionEnd = "06:00";
        INP_PMFlattenOnSessionEnd = true;
        g_env().session_defined = true;
        g_env().session_from_sec = 0;
        g_env().session_to_sec = 86400;
        g_env().server_time = 1735772400; // 23:00 UTC (inside 22->06 overnight window)
        OnInit();
        MockPos mp; mp.ticket = 9201; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        g_env().snapshot_fail = true;
        Kernel_Tick();
        ECheck(g_env().positions.size() == 1 && State_HasHealth((uint)HF_DataStale),
               "E2E-15a: snapshot failure sets HF_DataStale and never falsely flattens");

        g_env().snapshot_fail = false;
        g_env().server_time = 1735772400; // 23:00 UTC (inside 22->06 overnight window)
        Kernel_Tick();
        ECheck(g_env().positions.size() == 1,
               "E2E-15c: valid snapshot inside custom overnight session (23:00) does NOT flatten");

        g_env().server_time = 1735732800; // 12:00 UTC (outside 22->06 overnight window)
        Kernel_Tick();
        ECheck(g_env().positions.empty(),
               "E2E-15b: valid snapshot outside custom overnight session flattens position");
        OnDeinit(0);
        INP_MarketUseSessionFilter = false;
        INP_PMFlattenOnSessionEnd = false;
    }

    // 16. Two-step deferred bracket full lifecycle.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 1; pol.retry_backoff_ms = 0; pol.fill_poll_ms = 0; pol.max_spread_pts = 50.0;
        Exec_SetPolicy(pol);
        Exec_ClearCache();
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00030; req.tp = g_env().bid + 0.00100;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && rep.bracket_status == BRK_DEFERRED &&
               g_env().positions.size() == 1 && g_env().positions[0].sl == 0.0,
               "E2E-16a: StopLevel-blocked SL opens naked and registers BRK_DEFERRED");

        ReconcileReport recon;
        Exec_Reconcile(recon);
        ECheck(Exec_PositionCount("EURUSD") == 1 && g_oms_positions[0].bracket_deferred,
               "E2E-16b: deferred bracket metadata survives OMS reconcile");

        g_env().stop_level_pts = 10;
        g_env().freeze_level_pts = 100;
        g_env().positions[0].sl = g_env().bid - 0.00020;
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        bool emg = false;
        g_oms_positions[0].sl = g_env().positions[0].sl;
        RetInfo rf = PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 5, 3, 1, emg);
        ECheck(rf.code == RC_SKIPPED && rf.msg == "BRACKET_REARM_FROZEN" && !emg,
               "E2E-16c: FreezeLevel pauses re-arm cleanly with RC_SKIPPED");

        g_env().positions[0].sl = 0.0;
        g_env().freeze_level_pts = 0;
        Exec_Reconcile(recon);
        Market_Snapshot("EURUSD", mkt);
        RetInfo rr = PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 10, 3, 1, emg);
        ECheck(rr.code == RC_OK && g_env().positions[0].sl > 0.0 && ArraySize(g_oms_deferred) == 0,
               "E2E-16d: relaxed StopLevel re-arms SL/TP and clears g_oms_deferred[]");
    }

    // 17. Deferred bracket exhausted retries -> emergency close (verifies aliasing fix).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 10; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos mp; mp.ticket = 9301; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 0.0; mp.tp = 0.0;
        mp.time = g_env().server_time; mp.magic = TSB_MAGIC_BASE;
        g_env().positions.push_back(mp);
        Exec_MarkBracketDeferred(9301, "EURUSD", 1.09800, 1.10400, 0.0, 0.0);
        ReconcileReport recon; Exec_Reconcile(recon);
        g_env().modify_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        bool emg = false;
        PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 1, 2, 0, emg);
        ECheck(!emg && g_env().positions.size() == 1 && g_oms_positions[0].bracket_rearm_failures == 1,
               "E2E-17a: first failed re-arm increments failure counter without closing");
        Exec_Reconcile(recon);
        ECheck(g_oms_positions.size() == 1 && g_oms_positions[0].bracket_deferred &&
               g_oms_positions[0].bracket_rearm_failures == 1,
               "E2E-17b: failure counter survives OMS reconcile");
        PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 5, 2, 0, emg);
        ECheck(emg && g_env().positions.empty(),
               "E2E-17c: exhausted deferred bracket retries trigger emergency close");
    }

    // 18. Pause switch blocks new entries while PM continues trailing open position.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelStartPaused = true;
        INP_PMTrailMode = PM_TRAIL_FIXED;
        INP_PMTrailFixedPts = 100.0;
        INP_PMBETriggerR = 0.0;
        INP_PMMinMovePoints = 10;
        INP_PMModifyThrottleSec = 0;
        OnInit();
        datetime bt = 1735689600;
        SetCrossBars(bt, true);
        MockPos mp; mp.ticket = 9401; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.09500; mp.sl = 1.09400; mp.tp = 1.12000;
        mp.time = bt - 7200; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        g_env().bid = 1.10300; g_env().ask = 1.10310;
        int sends_before = g_env().send_calls;
        Kernel_Tick();
        ECheck(g_env().send_calls == sends_before && g_env().positions.size() == 1 &&
               g_env().positions[0].sl > 1.09400,
               "E2E-18: Pause blocks new entries while PM continues trailing existing position");
        OnDeinit(0);
        INP_KernelStartPaused = false;
    }

    // 19. Multi-chart magic isolation.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos pa; pa.ticket = 9501; pa.symbol = "EURUSD"; pa.magic = TSB::MagicFor("EMA_CROSS", 900000);
        MockPos pb; pb.ticket = 9502; pb.symbol = "EURUSD"; pb.magic = TSB::MagicFor("EMA_CROSS", 900100);
        MockPos pm; pm.ticket = 9503; pm.symbol = "EURUSD"; pm.magic = 0;
        g_env().positions = { pa, pb, pm };
        Exec_ClearCache();
        Exec_SetScope("EURUSD", 900000, true);
        ReconcileReport recon; Exec_Reconcile(recon);
        ECheck(Exec_PositionCount("EURUSD") == 1 && g_oms_positions[0].ticket == 9501,
               "E2E-19: strict TSB_MAGIC_SPAN=100 isolates chart A from chart B and manual trades");
    }

    // 20. Long-lookback plugin failure does NOT starve shorter-lookback plugin.
    {
        struct CHugeLookback : public IEntrySignalBlock {
            string Name() override { return "HUGE"; }
            int RequiredBars() override { return 99999; }
            void Reset() override {}
            bool Evaluate(const string, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, EntrySignal&) override {
                return false;
            }
        };
        struct CShortReady : public IEntrySignalBlock {
            string Name() override { return "SHORT_OK"; }
            int RequiredBars() override { return 5; }
            void Reset() override {}
            bool Evaluate(const string sym, const Timeframe, const MarketSnapshot& mkt, const MqlArray<Bar>& bars, EntrySignal& out) override {
                if (ArraySize(bars) < 5) return false;
                out.Reset(); out.symbol = sym; out.side = ES_Long; out.order_kind = OK_Market;
                out.entry_price = mkt.ask; out.sl_price = mkt.ask - 0.00100; out.tp_price = mkt.ask + 0.00200;
                out.strength_0_100 = 80; out.strategy_tag = "SHORT_OK";
                return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bars.resize(50);
        for (int i = 0; i < 50; ++i) {
            g_env().bars[static_cast<size_t>(i)].time = g_env().server_time - i * 3600;
            g_env().bars[static_cast<size_t>(i)].close = 1.10000;
        }
        CHugeLookback huge; CShortReady short_ok;
        Signals_ClearEntries();
        Signals_RegisterEntry(GetPointer(huge));
        Signals_RegisterEntry(GetPointer(short_ok));
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        MqlArray<EntrySignal> out;
        int cnt = Signals_FindEntries("EURUSD", TF_H1, mkt, out);
        ECheck(cnt == 1 && out[0].strategy_tag == "SHORT_OK",
               "E2E-20: huge-lookback plugin cannot starve short-lookback plugin");
        Signals_ClearEntries();
    }

    // 21. Transient GetDealInfo failure marks OMS dirty instead of silently dropping event.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        OnInit();
        ReconcileReport recon; Exec_Reconcile(recon);
        g_env().deal_info_fail = true;
        TradeEvent ev; ev.Reset(); ev.type = TE_DealAdded; ev.deal_ticket = 88888;
        Kernel_OnTradeEvent(ev);
        ECheck(Exec_IsDirty(), "E2E-21: failed deal lookup still marks OMS dirty for reconcile");
        g_env().deal_info_fail = false;
        OnDeinit(0);
    }

    // 22. 500-cycle rapid fault/reconcile/restart chaos stress test.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelEntryOnNewBarOnly = false;
        INP_PMDefaultPendingTTLSec = 600;
        INP_StateErrorStormCount = 50;
        OnInit();
        uint32_t rng = 0xC0FFEE42U;
        auto next_r = [&]() { rng = rng * 1664525U + 1013904223U; return rng; };
        int restarts = 0;
        for (int step = 0; step < 500; ++step) {
            g_env().server_time += 60;
            uint32_t r = next_r() % 100;
            g_env().connected = (r < 5) ? 0 : 1;
            g_env().trade_allowed = (r >= 5 && r < 10) ? 0 : 1;
            g_env().snapshot_fail = (r >= 10 && r < 15);
            g_env().ask = g_env().bid + ((r >= 15 && r < 22) ? 0.00080 : 0.00010);
            g_env().ping_us = (r >= 22 && r < 27) ? 3000000 : 15000;
            if (r >= 27 && r < 30 && g_env().orders.size() < 2) {
                MockOrd mo; mo.ticket = g_env().next_ticket++; mo.symbol = "EURUSD";
                mo.type = ORDER_TYPE_BUY_LIMIT; mo.price_open = g_env().bid - 0.00500;
                mo.setup_time = g_env().server_time - ((step % 2) * 900);
                mo.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
                g_env().orders.push_back(mo);
            }
            if (r == 99) {
                OnDeinit(0);
                OnInit();
                restarts++;
            }
            if (step % 2 == 0) Kernel_Tick(); else Kernel_Timer();
        }
        g_env().connected = 1; g_env().trade_allowed = 1; g_env().snapshot_fail = false;
        g_env().ping_us = 15000; g_env().ask = g_env().bid + 0.00010;
        Kernel_Tick();
        Telemetry st; State_Get(st);
        ECheck(restarts > 0 && std::isfinite(st.current_equity) &&
               !State_HasHealth((uint)HF_Disconnected) && !State_HasHealth((uint)HF_TradeDisabled),
               "E2E-22: 500-cycle chaos stress (disconnects/stales/spreads/restarts) recovers cleanly");
        OnDeinit(0);
    }

    // 23. Non-MT5 Adapter Swap Proof: Core + Strategies run on pure in-memory IPlatformAdapter + ILogSink.
    {
        CMockPlatformAdapter mock_adapter;
        CMockLogSink mock_sink;
        Platform_SetAdapter(GetPointer(mock_adapter));
        Logger_SetSink(GetPointer(mock_sink));

        CDummyBreakoutStrategy strat("SIM_STRAT", 85, ES_Long);
        Signals_ClearAll();
        Signals_RegisterStrategy(GetPointer(strat), TSB_MAGIC_BASE);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.entry_on_new_bar_only = false;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_FIXED;
        kcfg.pm_cfg.trail.fixed_pts = 50.0;
        kcfg.pm_cfg.trail.be_trigger_r = 0.0;
        kcfg.pm_cfg.trail.min_move_pts = 10.0;
        kcfg.pm_cfg.trail.modify_throttle_sec = 0;
        kcfg.risk_per_trade_pct = 1.0;

        bool init_ok = Kernel_Init(kcfg);
        Kernel_Tick(); // enters LONG via mock_adapter
        bool entered = (mock_adapter.sends == 1 && mock_adapter.open_pos.size() == 1);

        // Advance quote +100 pts to trigger trailing SL via mock_adapter.
        mock_adapter.now += 60;
        mock_adapter.bid = 1.20150; mock_adapter.ask = 1.20160;
        Kernel_Tick();
        bool trailed = (mock_adapter.modifies == 1 && mock_adapter.open_pos[0].sl > 1.20000);

        // Trigger exit via dummy strategy exit block & feed synthetic TradeEvent.
        strat.m_exit.fire = true;
        mock_adapter.now += 60;
        Kernel_Tick();
        TradeEvent tev; tev.Reset(); tev.type = TE_DealAdded;
        for (const auto& kv : mock_adapter.deals) {
            if (kv.second.direction == DEAL_DIR_OUT) tev.deal_ticket = kv.first;
        }
        Kernel_OnTradeEvent(tev);
        Telemetry st; State_Get(st);
        Kernel_Deinit(0);

        ECheck(init_ok && entered, "E2E-23a: swapped non-MT5 IPlatformAdapter initializes and enters position");
        ECheck(trailed && mock_adapter.closes == 1 && mock_adapter.open_pos.size() == 0 &&
               MathAbs(st.cum_pnl - 77.50) < 1e-6,
               "E2E-23b: swapped non-MT5 adapter trails, exits, and records TradeEvent PnL");
        ECheck(mock_sink.opens == 1 && mock_sink.writes > 0 && mock_sink.closes >= 1,
               "E2E-23c: swapped non-MT5 ILogSink receives open, writes, and close");

        Signals_ClearAll();
        ResetEnv(); // restores PlatformMT5_Bind()
    }

    // 24. Plug-and-play IStrategy hot-swap & automatic Reset() during Kernel_Init.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CDummyBreakoutStrategy custom("HOT_SWAP", 90, ES_Short);
        Signals_ClearAll();
        Signals_RegisterStrategy(GetPointer(custom), TSB_MAGIC_BASE);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.entry_on_new_bar_only = false;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_NONE;
        Kernel_Init(kcfg);
        ECheck(custom.m_entry.reset_calls == 1 && custom.m_exit.reset_calls == 1,
               "E2E-24a: Kernel_Init automatically invokes Reset() on registered IStrategy blocks");

        Kernel_Tick();
        ulong expected_magic = TSB::MagicFor("HOT_SWAP", TSB_MAGIC_BASE);
        ECheck(g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_SELL &&
               g_env().positions[0].magic == expected_magic,
               "E2E-24b: custom IStrategy places order with its own isolated hashed magic");

        custom.m_exit.fire = true;
        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-24c: custom IStrategy exit closes its own position cleanly");
        Kernel_Deinit(0);
        Signals_ClearAll();
    }

    // 25. Multi-strategy coexistence: strength priority + strict per-strategy exit ownership.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CDummyBreakoutStrategy s_weak("STRAT_A", 65, ES_Long);
        CDummyBreakoutStrategy s_strong("STRAT_B", 92, ES_Long);
        Signals_ClearAll();
        Signals_RegisterStrategy(GetPointer(s_weak), TSB_MAGIC_BASE);
        Signals_RegisterStrategy(GetPointer(s_strong), TSB_MAGIC_BASE);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.entry_on_new_bar_only = false;
        kcfg.portfolio_max_concurrent = 1;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_NONE;
        Kernel_Init(kcfg);
        Kernel_Tick();

        ulong magic_a = TSB::MagicFor("STRAT_A", TSB_MAGIC_BASE);
        ulong magic_b = TSB::MagicFor("STRAT_B", TSB_MAGIC_BASE);
        ECheck(magic_a != magic_b && g_env().positions.size() == 1 && g_env().positions[0].magic == magic_b,
               "E2E-25a: Portfolio picks stronger IStrategy under max_concurrent=1 with distinct magics");

        // Fire Strategy A exit -> MUST NOT close Strategy B's position!
        s_weak.m_exit.fire = true;
        Kernel_Tick();
        ECheck(g_env().positions.size() == 1 && g_env().positions[0].magic == magic_b,
               "E2E-25b: Strategy A exit cannot close Strategy B owned position");

        // Fire Strategy B exit -> closes Strategy B's position cleanly.
        s_strong.m_exit.fire = true;
        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-25c: Strategy B exit closes its own owned position");
        Kernel_Deinit(0);
        Signals_ClearAll();
    }

    // 26. P0-1: HF_Disconnected / HF_TradeDisabled short-circuits PM_Step and does NOT trip HF_ErrorStorm.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_StateErrorStormCount = 2;
        INP_PMTrailMode = PM_TRAIL_FIXED;
        INP_PMTrailFixedPts = 100.0;
        INP_PMBETriggerR = 0.0;
        INP_PMModifyThrottleSec = 0;
        INP_PMMinMovePoints = 10;
        OnInit();

        MockPos mp; mp.ticket = 9601; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.09500; mp.sl = 1.09400; mp.tp = 1.12000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        g_env().bid = 1.10300; g_env().ask = 1.10310;
        g_env().connected = 1; g_env().trade_allowed = 1;
        Kernel_Tick();

        int mods_before = g_env().modify_calls;
        int closes_before = g_env().close_calls;
        g_env().modify_retcode_queue = { TRADE_RETCODE_CONNECTION, TRADE_RETCODE_CONNECTION, TRADE_RETCODE_CONNECTION };
        g_env().connected = 0;
        for (int i = 0; i < 4; ++i) { g_env().server_time += 10; Kernel_Timer(); }
        g_env().connected = 1;
        g_env().trade_allowed = 0;
        for (int i = 0; i < 4; ++i) { g_env().server_time += 10; Kernel_Timer(); }
        g_env().trade_allowed = 1;
        bool no_storm_offline = !State_HasHealth((uint)HF_ErrorStorm) &&
                                g_env().modify_calls == mods_before &&
                                g_env().close_calls == closes_before &&
                                g_env().positions.size() == 1;
        ECheck(no_storm_offline,
               "E2E-26: disconnect/trade-disabled skips PM broker calls and never trips HF_ErrorStorm");
        OnDeinit(0);
    }

    // 27. P0-2: Trailing SL respects StopLevel on existing pos.tp (freeze_level_pts == 0).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_PMTrailMode = PM_TRAIL_FIXED;
        INP_PMTrailFixedPts = 100.0;
        INP_PMBETriggerR = 0.0;
        INP_PMModifyThrottleSec = 0;
        INP_StateErrorStormCount = 2;
        g_env().stop_level_pts = 30;
        g_env().freeze_level_pts = 0;
        g_env().enforce_stop_level_on_modify = true;
        OnInit();

        MockPos mp; mp.ticket = 9701; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.09500; mp.sl = 1.09400;
        mp.tp = 1.10315; // only 15 pts above bid (< stop_level_pts=30)
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        g_env().bid = 1.10300; g_env().ask = 1.10310;
        int mods_before = g_env().modify_calls;
        for (int i = 0; i < 4; ++i) { g_env().server_time += 5; Kernel_Tick(); }
        Telemetry st; State_Get(st);
        ECheck(g_env().modify_calls == mods_before && st.total_errors == 0 && !State_HasHealth((uint)HF_ErrorStorm),
               "E2E-27: trailing skips cleanly when pos.tp is inside StopLevel (0 INVALID_STOPS errors)");
        OnDeinit(0);
    }

    // 28. P0-3: Unverified BRK_FAILED tracks unresolved deferral and binds on next reconcile to re-arm SL/TP.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50;
        g_env().freeze_level_pts = 0;
        g_env().hide_positions_in_poll = true;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 0; pol.fill_poll_ms = 0; pol.max_spread_pts = 50.0;
        Exec_SetPolicy(pol);
        Exec_ClearCache();
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00030; req.tp = g_env().bid + 0.00100;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        bool failed_tracked = (rep.ret.code == RC_OK && rep.bracket_status == BRK_FAILED &&
                               ArraySize(g_oms_deferred) == 1 && g_oms_deferred[0].ticket == 0);

        g_env().hide_positions_in_poll = false;
        g_env().stop_level_pts = 10;
        ReconcileReport recon; Exec_Reconcile(recon);
        bool bound_ok = (ArraySize(g_oms_positions) == 1 && g_oms_positions[0].bracket_deferred &&
                         g_oms_deferred[0].ticket == g_oms_positions[0].ticket);
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        bool emg = false;
        RetInfo rearm = PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 5, 3, 1, emg);
        ECheck(failed_tracked && bound_ok && rearm.code == RC_OK && g_env().positions[0].sl > 0.0,
               "E2E-28: BRK_FAILED tracks unresolved deferral, binds on reconcile, and re-arms SL/TP");
    }

    // 29. P0-4: Fixed batch margin budget enforces max_margin_usage_pct across multiple signals.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MqlArray<EntrySignal> msigs(3);
        for (int i = 0; i < 3; ++i) {
            msigs[i].Reset();
            msigs[i].symbol = "EURUSD"; msigs[i].side = ES_Long; msigs[i].order_kind = OK_Market;
            msigs[i].entry_price = 1.10012; msigs[i].sl_price = 1.10002; msigs[i].tp_price = 1.10032;
            msigs[i].strength_0_100 = 80 - i;
            msigs[i].strategy_tag = "MB_" + IntegerToString(i);
        }
        RiskContext rc;
        rc.equity = 50000.0; rc.margin_free = 10000.0; rc.risk_per_trade = 1.0;
        rc.min_rr = 1.5; rc.min_stop_pts = 5.0; rc.max_margin_usage_pct = 50.0; // $5,000 fixed budget
        MqlArray<OrderIntent> intents;
        MqlArray<EntrySignal> retry_signals;
        int cnt = Risk_BuildIntents(rc, msigs, TSB_MAGIC_BASE, intents, retry_signals);
        double total_margin = 0.0;
        for (int i = 0; i < cnt; ++i) {
            double m = 0.0;
            OrderCalcMargin(ORDER_TYPE_BUY, "EURUSD", intents[i].sizing.lots, 1.10012, m);
            total_margin += m;
        }
        ECheck(cnt >= 1 && total_margin <= 5000.0 + 1e-6,
               "E2E-29: Risk_BuildIntents caps cumulative batch margin at 50% fixed budget");
    }

    // 30. P0-5 & State invariants: equity <= 0 triggers DD/Kill, backward clock ignored, entries_sent counts RC_OK only.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig scfg; scfg.Reset();
        scfg.max_daily_dd_pct = 5.0; scfg.kill_on_daily_dd = true;
        datetime d1 = 1735689600;
        State_Init(scfg, 10000.0, d1);
        g_env().equity = 0.0; g_env().balance = 0.0; g_env().margin_free = 0.0;
        double eq = -1, bal = -1, mf = -1;
        bool acc_ok = Platform_GetAccountInfo(eq, bal, mf);
        State_UpdateAccount(eq, d1 + 60);
        bool dd_zero = (acc_ok && eq == 0.0 && State_HasHealth((uint)HF_DailyDDReached) && State_IsKillActive());

        State_UpdateAccount(9900.0, d1 - 86400); // backward clock jitter must NOT clear DD latch
        bool jitter_safe = State_HasHealth((uint)HF_DailyDDReached);

        State_RecordExec(RetMake(RC_FATAL, 10016, "FAIL"));
        Telemetry st; State_Get(st);
        bool count_fail_ok = (st.entries_sent == 0);
        State_RecordExec(RetOk("OK"));
        State_Get(st);
        bool count_ok = (st.entries_sent == 1);

        ECheck(dd_zero && jitter_safe && count_fail_ok && count_ok,
               "E2E-30: equity<=0 triggers DD/Kill, backward clock ignored, entries_sent counts RC_OK only");
    }

    // 31. P0-6: Market & Close INVALID_FILL fallback + RETURN restricted to EXCHANGE.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_INSTANT;
        g_env().filling_modes = 0;
        ENUM_ORDER_TYPE_FILLING inst_fill = MT5_ResolveFilling("EURUSD", ORDER_FILLING_RETURN, true);
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        ENUM_ORDER_TYPE_FILLING exch_fill = MT5_ResolveFilling("EURUSD", ORDER_FILLING_RETURN, true);
        bool mode_ok = (inst_fill != ORDER_FILLING_RETURN && exch_fill == ORDER_FILLING_RETURN);

        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_MARKET;
        g_env().filling_modes = SYMBOL_FILLING_FOK | SYMBOL_FILLING_IOC;
        g_env().reject_market_fok = true;
        SendRequest sreq; sreq.Reset();
        sreq.symbol = "EURUSD"; sreq.side = ES_Long; sreq.kind = OK_Market;
        sreq.volume = 0.10; sreq.price = g_env().ask; sreq.auto_filling = true; sreq.filling = FP_FOK;
        SendResult sres;
        RetInfo sret = Platform_SendOrder(sreq, sres);
        bool mkt_ok = (sret.code == RC_OK && g_env().last_filling == ORDER_FILLING_IOC && g_env().positions.size() == 1);

        g_env().reject_close_ioc = true;
        ulong pt = g_env().positions[0].ticket;
        RetInfo cret = Platform_ClosePosition(pt, 10);
        bool cls_ok = (cret.code == RC_OK && g_env().last_filling == ORDER_FILLING_FOK && g_env().positions.empty());

        ECheck(mode_ok && mkt_ok && cls_ok,
               "E2E-31: RETURN restricted to EXCHANGE; market & close fallback cleanly on INVALID_FILL");
    }

    // 32. P1-7, P1-8, P1-9: same-bar retry queue on once_per_bar=true, Configure preserves owned_magic, XR_Reverse guards.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelEntryOnNewBarOnly = true;
        INP_EntryOncePerBar = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExecMaxRetries = 0;
        INP_ExecMaxSpreadPts = 20.0;
        INP_PMTrailMode = PM_TRAIL_NONE;
        OnInit();

        datetime bar_t = 1735689600;
        SetCrossBars(bar_t, true);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        Kernel_Tick(); // hits REQUOTE -> queues retry signal on same bar despite once_per_bar=true
        bool queued = g_env().positions.empty();
        g_env().server_time = bar_t + 90;
        Kernel_Tick(); // retries queued signal on same bar and enters!
        bool retried_ok = (queued && g_env().positions.size() == 1);
        OnDeinit(0);
        PlatformMT5_Bind();

        CEMACrossStrategy ems;
        ems.BindMagicBase(TSB_MAGIC_BASE);
        EMACrossConfig ec; ec.Reset();
        ec.fast_ema = 5; ec.slow_ema = 12; ec.atr_period = 5;
        ec.enable_entry = false; ec.enable_exit = true; ec.allow_reverse = true;
        ec.min_strength = 60; ec.owned_magic = 0;
        ems.Configure(ec);
        PositionInfo p; p.Reset();
        p.ticket = 1; p.symbol = "EURUSD"; p.is_long = true; p.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        SetCrossBars(bar_t + 3600, false);
        MqlArray<Bar> bb;
        Platform_CopyBars("EURUSD", TF_H1, 60, bb);
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        ExitAdvice adv;
        bool rev_guarded = ems.ExitBlock()->Evaluate(p, TF_H1, mkt, bb, adv) &&
                           adv.exit_now && adv.reason == XR_Signal; // preserved owned_magic + blocked XR_Reverse when enable_entry=false!

        ECheck(retried_ok && rev_guarded,
               "E2E-32: same-bar retry queue works with once_per_bar=true; Configure keeps owned_magic; XR_Reverse checks enable_entry");
        INP_ExecMaxRetries = 3;
        INP_ExecMaxSpreadPts = 30.0;
    }

    // 33. P1-10 & P1-12: TIMEOUT-but-filled dedup prevents duplicate order; RC_SKIPPED rearm keeps broker SL/TP.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().timeout_still_filled = true;
        g_env().stop_level_pts = 10; g_env().freeze_level_pts = 0;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 2; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        Exec_SetPolicy(pol);
        Exec_ClearCache();
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00200; req.tp = g_env().bid + 0.00400;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        bool dedup_ok = (rep.ret.code == RC_OK && rep.ret.msg == "RECOVERED_AFTER_RETRY" &&
                         g_env().send_calls == 1 && g_env().positions.size() == 1);

        // P1-12: verify Exec_UpdateBracketRearmState(ticket, true, 0.0, 0.0, now) preserves actual SL/TP.
        g_env().positions[0].sl = 1.09777;
        g_env().positions[0].tp = 1.10555;
        Exec_MarkBracketDeferred(g_env().positions[0].ticket, "EURUSD", 1.09500, 1.11000, 0.0, 0.0);
        ReconcileReport recon; Exec_Reconcile(recon);
        Exec_UpdateBracketRearmState(g_oms_positions[0].ticket, true, 0.0, 0.0, g_env().server_time);
        bool keep_sltp = (MathAbs(g_oms_positions[0].sl - 1.09777) < 1e-6 &&
                          MathAbs(g_oms_positions[0].tp - 1.10555) < 1e-6);

        ECheck(dedup_ok && keep_sltp,
               "E2E-33: TIMEOUT-but-filled recovers without duplicate send; RC_SKIPPED rearm preserves broker SL/TP");
    }

    // 34. Bucket 1 #1: Crash/restart state persistence (CMockStateStore + CStateStoreMT5 atomic save/load).
    {
        struct CMockStateStore : public IStateStore {
            std::map<string, string> kv;
            bool Save(const string key, const string payload) override { kv[key] = payload; return true; }
            bool Load(const string key, string &payload) override {
                auto it = kv.find(key);
                if (it == kv.end()) return false;
                payload = it->second;
                return true;
            }
            bool Remove(const string key) override { return kv.erase(key) > 0; }
        };

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CMockStateStore store;
        StateStore_Set(&store);

        datetime day1 = 1735689600; // 2025-01-01 00:00 UTC (Wed)
        g_env().server_time = day1 + 3600;
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;

        MockPos mp;
        mp.ticket = 7771; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 0.0; mp.tp = 0.0;
        mp.time = day1; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = true;
        kcfg.state_cfg.max_daily_dd_pct = 5.0; kcfg.state_cfg.max_total_dd_pct = 10.0;
        kcfg.magic_base = TSB_MAGIC_BASE;
        Kernel_Init(kcfg);

        // Push equity to peak 12000 then drop to 10500 (12.5% total DD; >=5% daily DD if day_start=10000 -> wait: drop to 9000 for daily DD!).
        g_env().equity = 12000.0; g_env().balance = 12000.0;
        Kernel_RunCycle(false);
        g_env().equity = 9400.0; g_env().balance = 9400.0;
        Kernel_RunCycle(false);
        g_env().connected = 0; // keep MockPos 7771 open across offline kill/crash
        Kernel_TriggerKill("CRASH_TEST");

        MqlArray<PMPositionTrack> trks; trks.resize(1);
        trks[0].Reset(); trks[0].ticket = 7771; trks[0].initial_risk_dist = 0.00250; trks[0].be_applied = true;
        PM_RestoreTracks(trks);
        Exec_MarkBracketDeferred(7771, "EURUSD", 1.09800, 1.10600, 0.0, 0.0);
        Kernel_Deinit(0);

        // Same-day restart preserves daily DD latch, total DD latch, peak, kill, track, deferred bracket.
        g_env().connected = 1;
        g_env().server_time = day1 + 7200;
        g_env().equity = 9600.0; g_env().balance = 9600.0;
        Kernel_Init(kcfg);
        Telemetry st1; State_Get(st1);
        MqlArray<PMPositionTrack> exp_t; PM_ExportTracks(exp_t);
        MqlArray<DeferredBracket> exp_d; Exec_GetDeferredBrackets(exp_d);
        bool same_day_ok = (MathAbs(st1.peak_equity - 12000.0) < 1e-6 &&
                            MathAbs(st1.day_start_equity - 10000.0) < 1e-6 &&
                            State_HasHealth((uint)HF_DailyDDReached) &&
                            State_HasHealth((uint)HF_TotalDDReached) &&
                            st1.kill_active && st1.kill_reason == "CRASH_TEST" &&
                            exp_t.size() == 1 && exp_t[0].be_applied &&
                            MathAbs(exp_t[0].initial_risk_dist - 0.00250) < 1e-7 &&
                            exp_d.size() == 1 && exp_d[0].ticket == 7771);
        Kernel_Deinit(0);

        // Next-day restart clears DailyDD latch while preserving peak, TotalDD, Kill, track, deferred.
        g_env().server_time = day1 + 86400 + 600;
        g_env().equity = 9700.0; g_env().balance = 9700.0;
        Kernel_Init(kcfg);
        Telemetry st2; State_Get(st2);
        bool next_day_ok = (!State_HasHealth((uint)HF_DailyDDReached) &&
                            MathAbs(st2.peak_equity - 12000.0) < 1e-6 &&
                            State_HasHealth((uint)HF_TotalDDReached) &&
                            st2.kill_active);
        Kernel_Deinit(0);

        // Also test CStateStoreMT5 atomic file save/load via Main.mq5 when is_tester == 0.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        INP_KernelSymbol = "EURUSD";
        INP_KernelPersistState = true;
        INP_StateMaxTotalDDPct = 10.0;
        INP_KernelUseTimer = false;
        g_env().equity = 10000.0; g_env().balance = 10000.0;
        OnInit();
        g_env().equity = 11000.0; g_env().balance = 11000.0;
        Kernel_Tick();
        g_env().equity = 9800.0; g_env().balance = 9800.0;
        Kernel_Tick();
        const string skey34 = Kernel_StateKey("EURUSD", 900000);
        OnDeinit(0);

        const string dat_key = "state/" + skey34 + ".dat";
        const string tmp_key = "state/" + skey34 + ".tmp";
        bool file_atomic_ok = (g_env().files.count(dat_key) == 1 && g_env().files.count(tmp_key) == 0);
        g_env().equity = 9900.0; g_env().balance = 9900.0;
        OnInit();
        Telemetry st3; State_Get(st3);
        bool mt5_restore_ok = (file_atomic_ok && MathAbs(st3.peak_equity - 11000.0) < 1e-6 &&
                               State_HasHealth((uint)HF_TotalDDReached));
        OnDeinit(0);
        INP_StateMaxTotalDDPct = 0.0;

        ECheck(same_day_ok && next_day_ok && mt5_restore_ok,
               "E2E-34: state persistence (CMockStateStore + atomic CStateStoreMT5) preserves latches/tracks across restart & rolls daily DD");
    }

    // 35. Bucket 1 #2: Peak-equity Total DD latch + Kill + ResetTotalDD, and Portfolio Total Open Risk % cap.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime d0 = 1735689600;
        StateConfig sc; sc.Reset();
        sc.max_daily_dd_pct = 0.0; sc.max_total_dd_pct = 10.0; sc.kill_on_total_dd = true;
        State_Init(sc, 10000.0, d0);
        State_UpdateAccount(12000.0, d0 + 60);
        State_UpdateAccount(10600.0, d0 + 120); // 11.67% below 12000 peak
        bool latched = (State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive());
        State_UpdateAccount(10700.0, d0 + 86400 + 60); // next day must stay latched
        bool stayed_next_day = State_HasHealth((uint)HF_TotalDDReached);
        Kernel_ResetTotalDD("MANUAL");
        Kernel_ClearKill("MANUAL");
        Telemetry st; State_Get(st);
        bool reset_ok = (!State_HasHealth((uint)HF_TotalDDReached) && !st.kill_active &&
                         MathAbs(st.peak_equity - 10700.0) < 1e-6);

        // Portfolio total open risk cap: BE position = 0 risk; loss-side position consumes budget.
        SymbolMeta meta; meta.Reset();
        meta.symbol = "EURUSD"; meta.digits = 5; meta.point = 0.00001;
        meta.tick_size = 0.00001; meta.tick_value = 1.0; meta.tick_value_loss = 1.0;

        MqlArray<PositionInfo> ex; ex.resize(1);
        ex[0].Reset(); ex[0].ticket = 1; ex[0].symbol = "EURUSD"; ex[0].is_long = true;
        ex[0].volume = 1.0; ex[0].open_price = 1.10000; ex[0].sl = 1.09900; // $100 downside risk
        ex[0].magic = 900001;
        MqlArray<OrderInfo> pd; pd.resize(0);

        PortfolioState ps; ps.Reset();
        ps.open_positions = 1; ps.max_concurrent = 3; ps.max_per_symbol = 3;
        ps.allow_hedging_symbol = true; ps.account_equity = 10000.0;
        ps.max_total_open_risk_pct = 1.5; // $150 cap
        ps.open_risk_amount = Risk_CalcPositionRiskAmount(ex[0], meta, 0.0);

        MqlArray<OrderIntent> intents; intents.resize(1);
        intents[0].Reset(); intents[0].sig.symbol = "GBPUSD"; intents[0].sig.side = ES_Long;
        intents[0].sig.strength_0_100 = 80; intents[0].sizing.ret = RetOk("OK");
        intents[0].sizing.lots = 0.10; intents[0].sizing.sl_price = 1.24000; intents[0].sizing.risk_amount = 100.0; intents[0].magic = 900002;
        MqlArray<OrderIntent> app1;
        int c1 = Portfolio_SelectIntents(intents, ps, ex, pd, app1); // 100 + 100 > 150 -> reject

        ex[0].sl = 1.10000; // moved to BE -> zero downside risk
        ps.open_risk_amount = Risk_CalcPositionRiskAmount(ex[0], meta, 0.0);
        MqlArray<OrderIntent> app2;
        int c2 = Portfolio_SelectIntents(intents, ps, ex, pd, app2); // 0 + 100 <= 150 -> accept

        ECheck(latched && stayed_next_day && reset_ok && c1 == 0 && MathAbs(ps.open_risk_amount) < 1e-9 && c2 == 1,
               "E2E-35: peak-equity Total DD latches across day rollover & resets; open-risk cap counts loss-side SL only (BE=0)");
    }

    // 36. Bucket 1 #3: Realized entry slippage (adverse & price improvement) & Telemetry accumulation.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig sc; sc.Reset(); State_Init(sc, 10000.0, g_env().server_time);
        ExecPolicy pol; pol.Reset(); pol.max_retries = 0; pol.max_spread_pts = 50.0; pol.distance_unit = DU_Points;
        Exec_SetPolicy(pol); Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        g_env().fill_slippage_price = 0.00005; // +5 pts adverse
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00200; req.tp = g_env().bid + 0.00400;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport r1 = Exec_PlaceEntry(pol, req);

        g_env().fill_slippage_price = -0.00002; // -2 pts price improvement
        ExecReport r2 = Exec_PlaceEntry(pol, req);

        Telemetry st; State_Get(st);
        bool slip_ok = (r1.ret.code == RC_OK && r2.ret.code == RC_OK &&
                        MathAbs(r1.slippage_price - 0.00005) < 1e-7 &&
                        MathAbs(r1.slippage_units - 5.0) < 1e-3 &&
                        MathAbs(r2.slippage_units - (-2.0)) < 1e-3 &&
                        st.slippage_fills == 2 &&
                        MathAbs(st.cum_slippage_units - 3.0) < 1e-3);
        ECheck(slip_ok,
               "E2E-36: realized entry slippage logs adverse & improvement fills into ExecReport and Telemetry");
    }

    // 37. Bucket 1 #5 + Bucket 2: Minute-precise HH:MM Globex session, entry cutoff, daily break, TZ offset & Friday-only flatten.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        MarketConfig mc; mc.Reset();
        mc.use_session_filter = true; mc.session_start_min = Market_HMToMin(17, 0);
        mc.session_end_min = Market_HMToMin(15, 45);
        mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 30);
        mc.use_daily_break = true; mc.daily_break_start_min = Market_HMToMin(16, 0);
        mc.daily_break_end_min = Market_HMToMin(17, 0);
        mc.session_tz_offset_min = -360; // UTC server -> CT (-6h)
        mc.flatten_friday_only = false;
        Market_Configure(mc);

        datetime wed_utc0 = 1735689600; // 2025-01-01 00:00 UTC (Wed)
        bool s1, e1, f1, s2, e2, f2, s3, e3, f3, s4, e4, f4, s5, e5, f5;
        Market_EvalSchedule(wed_utc0 + 21 * 3600 + 29 * 60, true, s1, e1, f1); // 15:29 CT
        Market_EvalSchedule(wed_utc0 + 21 * 3600 + 30 * 60, true, s2, e2, f2); // 15:30 CT
        Market_EvalSchedule(wed_utc0 + 21 * 3600 + 45 * 60, true, s3, e3, f3); // 15:45 CT
        Market_EvalSchedule(wed_utc0 + 22 * 3600 + 30 * 60, true, s4, e4, f4); // 16:30 CT (break)
        Market_EvalSchedule(wed_utc0 + 23 * 3600 + 0  * 60, true, s5, e5, f5); // 17:00 CT
        bool globex_ok = (s1 && e1 && !f1) && (s2 && !e2 && !f2) && (!s3 && !e3 && f3) &&
                         (!s4 && !e4 && f4) && (s5 && e5 && !f5);

        // Daytime session with flatten_friday_only=true and friday_flatten_min=-1 (must NOT flatten Fri morning).
        mc.session_start_min = Market_HMToMin(9, 0);
        mc.session_end_min = Market_HMToMin(16, 0);
        mc.use_entry_cutoff = false; mc.use_daily_break = false;
        mc.flatten_friday_only = true; mc.friday_flatten_min = -1;
        mc.session_tz_offset_min = 0;
        Market_Configure(mc);
        datetime thu_utc0 = wed_utc0 + 86400;
        datetime fri_utc0 = wed_utc0 + 2 * 86400;
        bool fs1, fe1, ff1, fs2, fe2, ff2, fs3, fe3, ff3;
        Market_EvalSchedule(thu_utc0 + 16 * 3600 + 30 * 60, true, fs1, fe1, ff1); // Thu 16:30
        Market_EvalSchedule(fri_utc0 + 8  * 3600,           true, fs2, fe2, ff2); // Fri 08:00 pre-open
        Market_EvalSchedule(fri_utc0 + 16 * 3600 + 5 * 60,  true, fs3, fe3, ff3); // Fri 16:05 post-close
        bool fri_ok = (!ff1 && !ff2 && ff3);

        ECheck(globex_ok && fri_ok,
               "E2E-37: HH:MM Globex session, 15:30 entry cutoff, 15:45 flatten, 16:00-17:00 break, TZ offset & Friday-only flatten");
    }

    // 38. Bucket 2: Multi-asset configurable profiles (CME MES futures vs Forex vs Stocks), integer contracts, max cap & RT cost.
    {
        KernelConfig fc; fc.Reset(); fc.asset_class = AC_Futures; fc.distance_unit = DU_Auto;
        Kernel_ApplyAssetClassProfile(fc);
        KernelConfig fxc; fxc.Reset(); fxc.asset_class = AC_Forex; fxc.distance_unit = DU_Auto;
        Kernel_ApplyAssetClassProfile(fxc);
        KernelConfig sc; sc.Reset(); sc.asset_class = AC_Stocks; sc.distance_unit = DU_Auto;
        Kernel_ApplyAssetClassProfile(sc);

        bool profiles_ok = (fc.distance_unit == DU_Ticks && fc.require_integer_volume &&
                            fc.enforce_single_strategy_netting && !fc.portfolio_allow_hedging) &&
                           (fxc.distance_unit == DU_Points && !fxc.require_integer_volume) &&
                           (sc.distance_unit == DU_Ticks && sc.require_integer_volume &&
                            sc.enforce_single_strategy_netting);

        SymbolMeta mes; mes.Reset();
        mes.symbol = "MES"; mes.digits = 2; mes.point = 0.01; mes.tick_size = 0.25;
        mes.tick_value = 1.25; mes.tick_value_loss = 1.25; mes.lot_step = 1.0;
        mes.min_lot = 1.0; mes.max_lot = 100.0; mes.trading_allowed = true;

        EntrySignal sig; sig.Reset();
        sig.symbol = "MES"; sig.side = ES_Long; sig.order_kind = OK_Market;
        sig.entry_price = 5000.00; sig.sl_price = 4995.00; sig.tp_price = 5010.00; // 20 ticks SL / 40 ticks TP

        RiskContext rc; rc.Reset();
        rc.equity = 10000.0; rc.risk_per_trade = 1.0; rc.min_rr = 1.5;
        rc.min_stop_pts = 4.0; rc.distance_unit = DU_Ticks; rc.require_integer_volume = true;
        SizingDecision s_raw = Risk_BuildOrderWithMeta(rc, sig, mes); // risk=$25/ctr -> 4 ctrs, RR=2.0

        rc.round_turn_cost_per_lot = 5.0; // risk=$30/ctr, reward=$45/ctr -> RR=1.5, 3 ctrs
        SizingDecision s_cost = Risk_BuildOrderWithMeta(rc, sig, mes);

        rc.max_volume_cap = 2.0; // hard cap -> 2 ctrs, risk_amount=$60
        SizingDecision s_cap = Risk_BuildOrderWithMeta(rc, sig, mes);

        bool unit_ok = MathAbs(TSB::DistanceUnit(mes, DU_Ticks) - 0.25) < 1e-9;
        bool sizing_ok = (s_raw.ret.code == RC_OK && MathAbs(s_raw.lots - 4.0) < 1e-9 && MathAbs(s_raw.rr - 2.0) < 1e-6) &&
                         (s_cost.ret.code == RC_OK && MathAbs(s_cost.lots - 3.0) < 1e-9 && MathAbs(s_cost.rr - 1.5) < 1e-6 &&
                          MathAbs(s_cost.risk_amount - 90.0) < 1e-6) &&
                         (s_cap.ret.code == RC_OK && MathAbs(s_cap.lots - 2.0) < 1e-9 && MathAbs(s_cap.risk_amount - 60.0) < 1e-6);

        ECheck(profiles_ok && unit_ok && sizing_ok,
               "E2E-38: AssetClass profiles (Futures/Forex/Stocks), DU_Ticks, integer sizing, RT-cost R:R/risk & max_volume_cap");
    }

    // 39. Bucket 2: Contract expiry guard (block + flatten), tick.last + TPM_LastOrBidAsk, single-strategy netting guard.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5002.00; g_env().ask = 5002.25; g_env().last = 5006.00;
        datetime now = 1735689600;
        g_env().server_time = now;

        MarketConfig mc; mc.Reset(); mc.expiry_block_days = 3; mc.expiry_flatten_hours = 24;
        mc.distance_unit = DU_Ticks; Market_Configure(mc); Market_ClearCache();
        SymbolMeta meta; meta.Reset(); meta.expiration_time = 0;
        bool exp0_b, exp0_f; Market_EvalExpiry(meta, now, exp0_b, exp0_f);
        meta.expiration_time = now + 2 * 86400;
        bool exp2_b, exp2_f; Market_EvalExpiry(meta, now, exp2_b, exp2_f);
        meta.expiration_time = now + 12 * 3600;
        bool exp12_b, exp12_f; Market_EvalExpiry(meta, now, exp12_b, exp12_f);

        // Flatten test via PM_Step when expiry_flatten_active.
        g_env().expiration_time = now + 12 * 3600;
        MockPos ep; ep.ticket = 5001; ep.symbol = "MES"; ep.type = POSITION_TYPE_BUY;
        ep.volume = 1.0; ep.open_price = 5000.00; ep.sl = 4995.00; ep.tp = 5015.00;
        ep.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(ep);
        StateConfig sc; sc.Reset(); State_Init(sc, 10000.0, now);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ReconcileReport rep; Exec_Reconcile(rep);
        MarketSnapshot mkt; Market_Snapshot("MES", mkt, now);
        PMConfig pmc; pmc.Reset(); PMStepResult pmr;
        PM_Step("MES", TF_H1, mkt, now, pmc, pmr);
        bool expiry_ok = (!exp0_b && !exp0_f && exp2_b && !exp2_f && exp12_b && exp12_f &&
                          g_env().positions.empty());

        // tick.last + TPM_LastOrBidAsk BE trigger (bid=5004.50 is 0.9R < 1.0R, last=5005.25 is 1.05R >= 1.0R, in-band).
        PositionInfo lpos; lpos.Reset();
        lpos.ticket = 5002; lpos.symbol = "MES"; lpos.is_long = true;
        lpos.open_price = 5000.00; lpos.sl = 4995.00;
        mkt.bid = 5004.50; mkt.ask = 5004.75; mkt.last = 5005.25; mkt.spread_units = 1.0;
        mkt.meta.point = 0.01; mkt.meta.tick_size = 0.25; mkt.meta.digits = 2;
        PMPositionTrack trk; trk.Reset(); trk.ticket = 5002; trk.initial_risk_dist = 5.0;
        PMTrailConfig tc; tc.Reset();
        tc.mode = PM_TRAIL_BE_ONLY; tc.distance_unit = DU_Ticks; tc.be_trigger_r = 1.0;
        tc.be_buffer_pts = 1.0; tc.min_move_pts = 1.0; tc.modify_throttle_sec = 0; tc.max_spread_pts = 10.0;
        tc.trigger_price_mode = TPM_BidAsk;
        PMTrailDecision d_ba = PM_ComputeNextSL(lpos, mkt, 0.0, tc, trk, now);
        tc.trigger_price_mode = TPM_LastOrBidAsk;
        PMTrailDecision d_last = PM_ComputeNextSL(lpos, mkt, 0.0, tc, trk, now);
        bool last_ok = (!d_ba.should_modify && d_last.should_modify && d_last.is_be_move &&
                        MathAbs(d_last.new_sl - 5000.25) < 1e-6);

        // Single-strategy netting guard.
        MqlArray<PositionInfo> ex; ex.resize(1);
        ex[0].Reset(); ex[0].ticket = 10; ex[0].symbol = "MES"; ex[0].is_long = true; ex[0].magic = 900001;
        MqlArray<OrderInfo> pd; pd.resize(0);
        PortfolioState ps; ps.Reset(); ps.open_positions = 1; ps.max_concurrent = 4; ps.max_per_symbol = 4;
        ps.allow_hedging_symbol = false; ps.enforce_single_strategy_netting = true;
        MqlArray<OrderIntent> intents; intents.resize(1);
        intents[0].Reset(); intents[0].sig.symbol = "MES"; intents[0].sig.side = ES_Long;
        intents[0].sig.strength_0_100 = 80; intents[0].sizing.ret = RetOk("OK"); intents[0].sizing.lots = 1.0;
        intents[0].magic = 900002;
        MqlArray<OrderIntent> out_diff; int n_diff = Portfolio_SelectIntents(intents, ps, ex, pd, out_diff);
        intents[0].magic = 900001;
        MqlArray<OrderIntent> out_same; int n_same = Portfolio_SelectIntents(intents, ps, ex, pd, out_same);

        ECheck(expiry_ok && last_ok && n_diff == 0 && n_same == 1,
               "E2E-39: contract expiry block/flatten, tick.last TPM_LastOrBidAsk BE trigger & single-strategy netting guard");
    }

    // 40. Bucket 3: AMP Futures block OFF (no-op) vs ON (preset + margin safety multiplier & floor).
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        KernelConfig cfg_off; cfg_off.Reset();
        AMPFuturesConfig amp; amp.Reset(); amp.enabled = false;
        AMP_ApplyConfig(cfg_off, amp);
        AMP_Bind(amp);
        bool off_ok = (cfg_off.asset_class == AC_Auto && !cfg_off.market_cfg.use_session_filter &&
                       g_platform_adapter == GetPointer(g_mt5_adapter));

        KernelConfig cfg_on; cfg_on.Reset();
        amp.enabled = true; amp.margin_safety_mult = 2.0; amp.min_margin_per_contract = 2500.0;
        AMP_ApplyConfig(cfg_on, amp);
        AMP_Bind(amp);
        double mreq_floor = 0.0, mreq_mult = 0.0;
        // OrderCalcMargin for "MES" returns vol * price * 1000:
        //   vol=2, price=1.0 -> inner=2000 -> *2 = 4000 -> floor 2*2500 = 5000
        //   vol=1, price=5.0 -> inner=5000 -> *2 = 10000 -> > floor 2500 -> 10000
        bool ok_m1 = Platform_CheckMargin("MES", ES_Long, 2.0, 1.0, mreq_floor);
        bool ok_m2 = Platform_CheckMargin("MES", ES_Long, 1.0, 5.0, mreq_mult);
        AMP_Unbind();
        bool on_ok = (cfg_on.asset_class == AC_Futures && cfg_on.distance_unit == DU_Ticks &&
                      cfg_on.market_cfg.entry_cutoff_min == 930 &&
                      cfg_on.market_cfg.session_end_min == 945 &&
                      cfg_on.market_cfg.daily_break_start_min == 960 && cfg_on.market_cfg.daily_break_end_min == 1020 &&
                      cfg_on.pm_cfg.trail.trigger_price_mode == TPM_LastOrBidAsk &&
                      ok_m1 && MathAbs(mreq_floor - 5000.0) < 1e-6 &&
                      ok_m2 && MathAbs(mreq_mult - 10000.0) < 1e-6 &&
                      g_platform_adapter == GetPointer(g_mt5_adapter));

        ECheck(off_ok && on_ok,
               "E2E-40: AMP Futures block is no-op when OFF; applies CME preset + margin safety mult/floor when ON");
    }

    // 41. Bucket 3: Option A AMP native SL/TP passthrough, ModifyPosition, ClosePosition & AMP_IsSyncCorrectionDeal.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        AMPFuturesConfig amp; amp.Reset();
        amp.enabled = true;
        AMP_Bind(amp);

        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 1.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5020.00;
        req.magic = 900001; req.filling = FP_FOK; req.auto_filling = false;
        SendResult sr;
        RetInfo r_send = Platform_SendOrder(req, sr);
        bool native_ok = (r_send.code == RC_OK && g_env().positions.size() == 1 &&
                          g_env().orders.empty() &&
                          MathAbs(g_env().positions[0].sl - 4990.00) < 1e-6 &&
                          MathAbs(g_env().positions[0].tp - 5020.00) < 1e-6);

        MqlArray<PositionInfo> vis_pos;
        int n_vis_pos = Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis_pos);
        bool read_ok = (n_vis_pos == 1 && MathAbs(vis_pos[0].tp - 5020.00) < 1e-6);

        // ModifyPosition updates native TP cleanly without extra resting orders.
        ulong ptick = g_env().positions[0].ticket;
        RetInfo r_mod = Platform_ModifyPosition(ptick, 4990.00, 5030.00);
        MqlArray<PositionInfo> vis_pos2;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis_pos2);
        bool mod_ok = (r_mod.code == RC_OK && vis_pos2.size() == 1 &&
                       MathAbs(vis_pos2[0].tp - 5030.00) < 1e-6 && g_env().orders.empty());

        // ClosePosition flattens cleanly.
        RetInfo r_cls = Platform_ClosePosition(ptick, 10);
        bool close_ok = (r_cls.code == RC_OK && g_env().positions.empty() && g_env().orders.empty());

        // CQG/AMP sync-correction deal helper & GetDealInfo filter.
        DealInfo sync_d; sync_d.Reset(); sync_d.magic = 0; sync_d.position_id = 0; sync_d.volume = 0.0;
        DealInfo real_d; real_d.Reset(); real_d.magic = 900001; real_d.position_id = ptick; real_d.volume = 1.0;
        MockDeal md_sync; md_sync.ticket = 77701; md_sync.symbol = "MES"; md_sync.type = DEAL_TYPE_BUY;
        md_sync.magic = 0; md_sync.position_id = 0; md_sync.volume = 0.0; md_sync.profit = -2.5;
        g_env().deals[77701] = md_sync;
        DealInfo di_out;
        bool sync_ok = (AMP_IsSyncCorrectionDeal(sync_d) && !AMP_IsSyncCorrectionDeal(real_d) &&
                        !Platform_GetDealInfo(77701, di_out));
        AMP_Unbind();

        ECheck(native_ok && read_ok && mod_ok && close_ok && sync_ok,
               "E2E-41: Option A AMP native SL/TP lifecycle & CQG sync-correction deal filter");
    }

    // 42. Bucket 3: End-to-end CME MES futures simulation with AC_Futures + AMP enabled + native SL/TP + 15:45 flatten.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25; g_env().tick_value_profit = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().equity = 25000.0; g_env().balance = 25000.0; g_env().margin_free = 25000.0;
        g_env().margin_per_lot = 500.0;

        INP_KernelSymbol = "MES";
        INP_KernelAssetClass = AC_Futures;
        INP_KernelUseTimer = false;
        INP_KernelEntryOnNewBarOnly = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_EntryStopATRMult = 1.5; INP_EntryTakeATRMult = 3.0;
        INP_RiskPerTradePct = 1.0; INP_MinRiskReward = 1.5; INP_RiskMinStopPts = 2.0;
        INP_ExecMaxSpreadPts = 4.0; // 4 ticks = 1.00 index pt
        INP_PMTrailMode = PM_TRAIL_NONE;
        INP_AMPEnable = true;
        INP_AMPApplyMarginCutoff = true;
        INP_AMPEntryCutoff = "15:30";
        INP_AMPFlatten = "15:45";
        INP_AMPServerToCTOffsetMin = 0;
        INP_AMPMarginSafetyMult = 1.5;
        INP_AMPMinMarginPerCtr = 100.0;

        // Build bullish cross bars ending at Thu 2025-01-02 14:00 CT (bar scale suitable for MES 5000.00).
        datetime t_entry = 1735776000 + 14 * 3600; // 2025-01-02 14:00 UTC/CT
        g_env().bars.clear();
        g_env().bars.resize(80);
        for (int i = 0; i < 80; ++i) {
            double px = (i >= 2) ? (5000.00 - (double)(80 - i) * 0.50) : 5012.00;
            MqlRates r;
            r.time = t_entry - (datetime)(i * 3600);
            r.open = px - 0.25; r.high = px + 1.25; r.low = px - 1.25; r.close = px; r.tick_volume = 100;
            g_env().bars[static_cast<size_t>(i)] = r;
        }
        g_env().server_time = t_entry + 60;
        g_env().bid = 5012.00; g_env().ask = 5012.25; g_env().last = 5012.00;

        OnInit();
        Kernel_Tick();
        bool entered_ok = (g_env().positions.size() == 1 &&
                           g_env().positions[0].volume >= 1.0 &&
                           MathAbs(g_env().positions[0].volume - MathFloor(g_env().positions[0].volume)) < 1e-9 &&
                           g_env().positions[0].sl > 0.0 &&
                           g_env().positions[0].tp > 5012.25 &&
                           g_env().orders.empty());

        // Advance to 15:46 CT (past AMP 15:45 hard flatten) -> position flattened, 0 errors.
        g_env().server_time = 1735776000 + 15 * 3600 + 46 * 60;
        g_env().bid = 5012.50; g_env().ask = 5012.75; g_env().last = 5012.50;
        Kernel_Tick();
        Telemetry st; State_Get(st);
        bool flattened_ok = (g_env().positions.empty() && g_env().orders.empty() && st.total_errors == 0);
        OnDeinit(0);

        ECheck(entered_ok && flattened_ok,
               "E2E-42: CME MES end-to-end sim (AC_Futures + AMP ON, whole contracts, native SL/TP, 15:45 flatten, 0 errs)");
    }

    // 43. Option A AMP P0/P1 Hardening: closed-pos ModifyPosition returns RR_PositionClosed, CheckMargin floor/mult
    //     on zero-margin inner, netting ticket mutation preserves native SL/TP, balance deal filtered, AMP_Unbind clean.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().margin_per_lot = 100.0;

        AMPFuturesConfig amp; amp.Reset();
        amp.enabled = true; amp.margin_safety_mult = 2.0; amp.min_margin_per_contract = 500.0;
        AMP_Bind(amp);

        // (a) ModifyPosition on an already-closed position returns RC_SKIPPED with RR_PositionClosed.
        RetInfo r_closed = Platform_ModifyPosition(999999, 4990.00, 5020.00);
        bool p01_ok = (r_closed.code == RC_SKIPPED && r_closed.reason == RR_PositionClosed && g_env().orders.empty());

        // (b) CheckMargin enforces floor (2 ctrs * $500 = $1000 > 2 ctrs * $100 * 2.0 = $400) and multiplier.
        double m_floor = 0.0;
        bool ok_mf = Platform_CheckMargin("MES", ES_Long, 2.0, 5000.25, m_floor);
        g_env().margin_per_lot = 1000.0;
        double m_mult = 0.0;
        bool ok_mm = Platform_CheckMargin("MES", ES_Long, 2.0, 5000.25, m_mult);
        bool margin_ok = (ok_mf && MathAbs(m_floor - 1000.0) < 1e-6 &&
                          ok_mm && MathAbs(m_mult - 4000.0) < 1e-6);

        // (c) Open 2-ctr LONG, mutate POSITION_TICKET (netting partial close to 1 ctr) -> native SL/TP intact.
        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 2.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5020.00; req.magic = 900001;
        SendResult sr;
        Platform_SendOrder(req, sr);
        ulong orig_pid = g_env().positions[0].position_id > 0 ? g_env().positions[0].position_id : g_env().positions[0].ticket;
        g_env().positions[0].position_id = orig_pid;
        g_env().positions[0].ticket = orig_pid + 500;
        g_env().positions[0].volume = 1.0;
        MqlArray<PositionInfo> p_sync;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p_sync);
        bool p02_ok = (p_sync.size() == 1 && MathAbs(p_sync[0].sl - 4990.00) < 1e-6 &&
                       MathAbs(p_sync[0].tp - 5020.00) < 1e-6 && g_env().orders.empty());

        // (d) Non-trade DEAL_TYPE_BALANCE deal filtered by AdapterMT5::GetDealInfo.
        MockDeal bdeal; bdeal.ticket = 88888; bdeal.symbol = "MES"; bdeal.type = DEAL_TYPE_BALANCE;
        bdeal.magic = 0; bdeal.position_id = 0; bdeal.volume = 0.0; bdeal.profit = -5.0;
        g_env().deals[88888] = bdeal;
        DealInfo di;
        bool p17_ok = (!Platform_GetDealInfo(88888, di));

        AMP_Unbind();
        bool unbind_ok = (g_platform_adapter == GetPointer(g_mt5_adapter));

        ECheck(p01_ok && margin_ok && p02_ok && p17_ok && unbind_ok,
               "E2E-43: Option A AMP hardening (closed-pos RR_PositionClosed, margin floor/mult, netting native SL/TP, balance filter, unbind)");
    }

    // 44. Adversarial P0/P1 Regression: Offline boot preserves persisted tracks & avoids 0-equity false DD/Kill;
    //     clearing INP_KernelStartPaused/StartKill unlocks EA; PEAK_EQ-only saves throttled; corrupt lines ignored.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        datetime day1 = 1735689600;
        g_env().server_time = day1 + 3600;
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;

        MockPos mp; mp.ticket = 4401; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09800; mp.tp = 1.10600;
        mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = true;
        kcfg.start_paused = true; kcfg.state_cfg.max_daily_dd_pct = 5.0; kcfg.state_cfg.max_total_dd_pct = 10.0;
        kcfg.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kcfg);
        MqlArray<PMPositionTrack> trks; trks.resize(1);
        trks[0].Reset(); trks[0].ticket = 4401; trks[0].initial_risk_dist = 0.00200; trks[0].be_applied = true;
        PM_RestoreTracks(trks);
        Kernel_Deinit(0);

        // Offline restart with equity == 0.0 AND start_paused switched back to false:
        // must NOT wipe tracks, must NOT latch false 100% DD/Kill, and must clear INPUT_START_PAUSED!
        g_env().connected = 0;
        g_env().equity = 0.0; g_env().balance = 0.0;
        kcfg.start_paused = false;
        Kernel_Init(kcfg);
        Kernel_RunCycle(false);
        Telemetry st_off; State_Get(st_off);
        MqlArray<PMPositionTrack> exp_t; PM_ExportTracks(exp_t);
        bool offline_ok = (!State_HasHealth((uint)HF_DailyDDReached) &&
                           !State_HasHealth((uint)HF_TotalDDReached) &&
                           !st_off.kill_active && !st_off.paused &&
                           exp_t.size() == 1 && exp_t[0].ticket == 4401 && exp_t[0].be_applied);
        Kernel_Deinit(0);

        ECheck(offline_ok,
               "E2E-44: offline restart with equity==0 preserves tracks, avoids false 100% DD/Kill & honors cleared start_paused");
    }

    // 45. Adversarial P1 Regression: tick_val<=0 + rt_cost guard, 24h+daily_break cutoff, EXCHANGE DEAL_PRICE fallback,
    //     TP-only manual edit keeps deferred SL, unbounded/0-equity open-risk cap, and Kernel_Init AssetClass profile.
    {
        // (a) P1-2: tick_val == 0 with rt_cost > 0 must reject with RISK_ZERO.
        SymbolMeta bad_m; bad_m.Reset(); bad_m.symbol = "MES"; bad_m.digits = 2; bad_m.point = 0.01;
        bad_m.tick_size = 0.25; bad_m.tick_value = 0.0; bad_m.tick_value_loss = 0.0; bad_m.trading_allowed = true;
        RiskContext rc; rc.Reset(); rc.equity = 10000.0; rc.risk_per_trade = 1.0; rc.round_turn_cost_per_lot = 5.0;
        EntrySignal esig; esig.Reset(); esig.symbol = "MES"; esig.side = ES_Long; esig.order_kind = OK_Market;
        esig.entry_price = 5000.0; esig.sl_price = 4995.0; esig.tp_price = 5010.0;
        bool p12_ok = (Risk_BuildOrderWithMeta(rc, esig, bad_m).ret.msg == "RISK_ZERO");

        // (b) P1-5: 24h session (00:00->24:00) + daily break (16:00->17:00) + entry cutoff (15:30) keeps 18:00 entries OPEN.
        MarketConfig mc; mc.Reset();
        mc.use_session_filter = true; mc.session_start_min = 0; mc.session_end_min = 1440;
        mc.use_daily_break = true; mc.daily_break_start_min = Market_HMToMin(16, 0); mc.daily_break_end_min = Market_HMToMin(17, 0);
        mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 30);
        Market_Configure(mc);
        datetime d0 = 1735689600;
        bool s1540, e1540, f1540, s1800, e1800, f1800;
        Market_EvalSchedule(d0 + 15 * 3600 + 40 * 60, true, s1540, e1540, f1540);
        Market_EvalSchedule(d0 + 18 * 3600,           true, s1800, e1800, f1800);
        bool p15_ok = (s1540 && !e1540 && s1800 && e1800);

        // (c) P1-6: EXCHANGE mode passes price=0 and falls back to DEAL_PRICE when ResultPrice()==0.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        g_env().zero_result_price = true;
        g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().fill_slippage_price = 0.25;
        SendRequest xreq; xreq.Reset(); xreq.symbol = "MES"; xreq.side = ES_Long; xreq.kind = OK_Market;
        xreq.volume = 1.0; xreq.price = 5000.25;
        SendResult xres;
        Platform_SendOrder(xreq, xres);
        bool p16_ok = (xres.ret.code == RC_OK && MathAbs(xres.price_filled - 5000.50) < 1e-6);

        // (d) P1-10: TP-only manual edit does NOT clear deferred SL protection when actual_sl == 0.
        bool p110_ok = (!Exec_IsBracketSatisfied(0.0, 1.12000, 1.09500, 1.11000, 0.0, 0.0) &&
                         Exec_IsBracketSatisfied(1.09400, 0.0, 1.09500, 1.11000, 0.0, 0.0));

        // (e) P1-11: Portfolio open-risk cap rejects when equity<=0 or an open position has no SL.
        MqlArray<OrderIntent> ints; ints.resize(1);
        ints[0].Reset(); ints[0].sig.symbol = "EURUSD"; ints[0].sig.side = ES_Long;
        ints[0].sig.strength_0_100 = 80; ints[0].sizing.ret = RetOk("OK"); ints[0].sizing.lots = 0.1; ints[0].sizing.risk_amount = 50.0;
        MqlArray<PositionInfo> naked; naked.resize(1);
        naked[0].Reset(); naked[0].ticket = 1; naked[0].symbol = "GBPUSD"; naked[0].sl = 0.0;
        MqlArray<OrderInfo> nopd; nopd.resize(0);
        PortfolioState ps; ps.Reset(); ps.max_concurrent = 4; ps.max_per_symbol = 4; ps.max_total_open_risk_pct = 2.0;
        ps.account_equity = 0.0;
        MqlArray<OrderIntent> app_a, app_b;
        int ca = Portfolio_SelectIntents(ints, ps, nopd.size() ? naked : MqlArray<PositionInfo>(), nopd, app_a);
        ps.account_equity = 10000.0;
        int cb = Portfolio_SelectIntents(ints, ps, naked, nopd, app_b);
        bool p111_ok = (ca == 0 && cb == 0);

        // (f) P1-13: Kernel_Init applies Kernel_ApplyAssetClassProfile automatically for direct Core hosts.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        KernelConfig fc; fc.Reset(); fc.symbol = "MES"; fc.asset_class = AC_Futures; fc.distance_unit = DU_Auto;
        Kernel_Init(fc);
        bool p113_ok = (g_kernel_cfg.distance_unit == DU_Ticks && g_kernel_cfg.require_integer_volume &&
                        g_kernel_cfg.enforce_single_strategy_netting && !g_kernel_cfg.portfolio_allow_hedging);
        Kernel_Deinit(0);

        ECheck(p12_ok && p15_ok && p16_ok && p110_ok && p111_ok && p113_ok,
               "E2E-45: P1 hardening (tick_val=0, 24h+break cutoff, EXCHANGE DEAL_PRICE fallback, SL-safe defer, unbounded risk cap, Kernel_Init profile)");
    }

    // 46. P0-1 Regression: NETTING partial close mutating POSITION_TICKET with constant POSITION_IDENTIFIER
    //     MUST retry using refreshed ticket until flat (Option A AMP bound).
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().sim_netting = true; g_env().sim_mutate_netting_ticket = true;
        g_env().calc_pnl = true; g_env().partial_close_once = true;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true;
        AMP_Bind(amp);
        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 5.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5020.00; req.magic = 900001;
        SendResult sr; Platform_SendOrder(req, sr);
        ulong orig_t = g_env().positions[0].ticket;
        ExecPolicy epol; epol.Reset(); epol.max_retries = 3; epol.retry_backoff_ms = 0;
        Exec_SetPolicy(epol);
        RetInfo cr = Exec_ClosePosition(orig_t, "MES", 10);
        AMP_Unbind();
        ECheck(cr.code == RC_OK && g_env().positions.empty() && g_env().orders.empty(),
               "E2E-46: NETTING partial close ticket mutation retries to flat with Option A AMP bound");
    }

    // 47. P0-2 Regression: HEDGING 2-pos BRK_FAILED binds ONLY to newly opened naked Pos #2, not existing Pos #1.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MqlArray<PositionInfo> brk; brk.resize(1);
        brk[0].Reset(); brk[0].ticket = 101; brk[0].position_id = 101; brk[0].symbol = "EURUSD";
        brk[0].is_long = true; brk[0].sl = 1.09500; brk[0].tp = 1.11000; brk[0].magic = 900001;
        ReconcileReport r1; Exec_ReconcileDiff(g_oms_positions, brk, r1);
        Exec_MarkUnverifiedBracket("EURUSD", 900001, true, 1.09600, 1.11200);
        brk.resize(2);
        brk[1].Reset(); brk[1].ticket = 102; brk[1].position_id = 102; brk[1].symbol = "EURUSD";
        brk[1].is_long = true; brk[1].sl = 0.0; brk[1].tp = 0.0; brk[1].magic = 900001;
        ReconcileReport r2; Exec_ReconcileDiff(g_oms_positions, brk, r2);
        ECheck(!g_oms_positions[0].bracket_deferred && g_oms_positions[1].bracket_deferred &&
               MathAbs(g_oms_positions[1].desired_sl - 1.09600) < 1e-8,
               "E2E-47: HEDGING 2-pos BRK_FAILED binds strictly to new naked Pos #2");
    }

    // 48. Option A AMP native TP/SL execution, DEAL_FEE accounting & netting scale-in/partial-close bracket preservation.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().sim_netting = true; g_env().calc_pnl = true; g_env().fee_per_lot = 1.0;
        g_env().commission_per_lot = 2.0;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true;
        AMP_Bind(amp);
        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 2.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5010.00; req.magic = 900001;
        SendResult sr; Platform_SendOrder(req, sr);
        bool native_ok = (sr.ret.code == RC_OK && g_env().positions.size() == 1 &&
                          g_env().orders.empty() &&
                          MathAbs(g_env().positions[0].sl - 4990.00) < 1e-6 &&
                          MathAbs(g_env().positions[0].tp - 5010.00) < 1e-6);

        // Trigger native TP hit via simulated tick at 5010.00 -> flat, 0 orders, DEAL_FEE < 0 recorded.
        sim_process_tick(5010.00, 5010.25, 5010.00, g_env().server_time + 60);
        bool full_tp_ok = (g_env().positions.empty() && g_env().orders.empty());
        AMP_Unbind();
        bool fee_ok = false;
        for (const auto& kv : g_env().deals) {
            if (kv.second.entry == DEAL_ENTRY_OUT && kv.second.fee < 0.0) fee_ok = true;
        }
        ECheck(native_ok && full_tp_ok && fee_ok,
               "E2E-48: Option A AMP native SL/TP fill & DEAL_FEE accounting");
    }

    // 49. P0-4 Regression: persisted TOTAL_DD_REACHED Kill survives start_kill=true -> false restart cycle.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = true;
        kcfg.state_cfg.max_total_dd_pct = 10.0; kcfg.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kcfg);
        State_UpdateAccount(8800.0, g_env().server_time + 60); // 12% DD -> TOTAL_DD_REACHED Kill
        Kernel_Deinit(0);

        kcfg.start_kill = true;
        Kernel_Init(kcfg);
        Kernel_Deinit(0);

        kcfg.start_kill = false;
        Kernel_Init(kcfg);
        Telemetry st; State_Get(st);
        bool survived = (st.kill_active && st.kill_reason == "TOTAL_DD_REACHED" &&
                         State_HasHealth((uint)HF_TotalDDReached));
        Kernel_Deinit(0);
        ECheck(survived, "E2E-49: persisted TOTAL_DD_REACHED Kill survives start_kill true->false toggle");
    }

    // 50. P1-1 Regression: TP-only deferred bracket where price rallies past TP with SL already attached
    //     clears cleanly WITHOUT false PM_EMERGENCY_EXIT.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true;
        AMP_Bind(amp);
        MockPos mp; mp.ticket = 5001; mp.position_id = 5001; mp.symbol = "MES"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 1.0; mp.open_price = 5000.00; mp.sl = 4990.00; mp.tp = 0.0; mp.magic = 900001;
        g_env().positions.push_back(mp);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(5001, "MES", 4990.00, 5010.00, 4990.00, 0.0);
        ReconcileReport rr; Exec_Reconcile(rr);

        g_env().bid = 5015.00; g_env().ask = 5015.25; // surpassed TP=5010 in profit
        MarketSnapshot mkt; Market_Snapshot("MES", mkt, g_env().server_time + 10);
        bool em = false;
        PositionInfo p0 = g_oms_positions[0];
        RetInfo ret = PM_RearmBrackets(p0, mkt, g_env().server_time + 10, 3, 0, em);
        AMP_Unbind();
        ECheck(!em && ret.code == RC_OK && g_env().positions.size() == 1 && !g_oms_positions[0].bracket_deferred,
               "E2E-50: TP-only defer surpassed in profit clears without false PM_EMERGENCY_EXIT");
    }

    // 51. P1-2 Regression: 2 strategies on same bar (Strat A succeeds, Strat B hits RC_RETRYABLE)
    //     -> Strat A does NOT double-enter on next tick; ONLY Strat B retries.
    {
        struct CFixedTestEntry : public IEntrySignalBlock {
            string tag; int calls = 0; bool fire_always = true;
            CFixedTestEntry(string t) : tag(t) {}
            string Name() override { return tag; }
            int RequiredBars() override { return 0; }
            void Reset() override { calls = 0; }
            bool Evaluate(const string s, const Timeframe, const MarketSnapshot& m, const MqlArray<Bar>&, EntrySignal& o) override {
                calls++;
                if (!fire_always) return false;
                o.Reset(); o.symbol = s; o.side = ES_Long; o.order_kind = OK_Market;
                o.entry_price = m.ask; o.sl_price = m.ask - 0.00200; o.tp_price = m.ask + 0.00400;
                o.strength_0_100 = 80; o.strategy_tag = tag;
                return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().send_retcode_queue = { TRADE_RETCODE_DONE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        Signals_ClearAll();
        CFixedTestEntry sA("STRAT_A"), sB("STRAT_B");
        Signals_RegisterEntry(&sA); Signals_RegisterEntry(&sB);
        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = false;
        kcfg.entry_on_new_bar_only = true; kcfg.portfolio_max_concurrent = 4; kcfg.portfolio_max_per_symbol = 4;
        kcfg.portfolio_allow_hedging = true; kcfg.exec_pol.max_retries = 0;
        Kernel_Init(kcfg);
        Kernel_Tick(); // Bar T tick 1: A fills, B gets REQUOTE -> queued
        int pos_after_t1 = static_cast<int>(g_env().positions.size());
        g_env().server_time += 10;
        Kernel_Tick(); // Bar T tick 2: ONLY B retries; A must NOT fire/enter again
        int pos_after_t2 = static_cast<int>(g_env().positions.size());
        int sends_total = g_env().send_calls;
        Kernel_Deinit(0); Signals_ClearAll();
        ECheck(pos_after_t1 == 1 && pos_after_t2 == 2 && sends_total == 3 && sA.calls == 1 && sB.calls == 1,
               "E2E-51: multi-strategy partial retry does not double-enter Strat A and retries only Strat B");
    }

    // 52. P1-3, P1-4, P2-1 Regression: async TRADE_RETCODE_PLACED market fill verification,
    //     entry_cutoff >= session_end wrap guard, exchange TZ Daily DD rollover, and no RETURN on MARKET mode.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        g_env().sim_async_placed_once = true; g_env().fill_slippage_price = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        ExecPolicy ep; ep.Reset(); ep.max_retries = 0; ep.max_spread_pts = 10.0; ep.fill_poll_ms = 500;
        Exec_SetPolicy(ep); Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecRequest er; er.Reset(); er.sig.symbol = "MES"; er.sig.side = ES_Long; er.sig.order_kind = OK_Market;
        er.lots = 1.0; er.sl = 4990.00; er.tp = 5020.00; er.magic = 900001;
        ExecReport rep = Exec_PlaceEntry(ep, er);
        bool async_ok = (rep.ret.code == RC_OK && rep.bracket_status == BRK_OK &&
                         MathAbs(rep.price_filled - 5000.50) < 1e-6 && MathAbs(rep.volume_filled - 1.0) < 1e-6);

        MarketConfig mc; mc.Reset();
        mc.use_session_filter = true; mc.session_start_min = Market_HMToMin(17, 0); mc.session_end_min = Market_HMToMin(15, 45);
        mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 50); // past end
        Market_Configure(mc);
        bool so = false, eo = false, fa = false;
        Market_EvalSchedule(1735689600 + 10 * 3600, true, so, eo, fa);
        bool wrap_ok = (so && eo);

        // Exchange TZ offset (-360m = CT): 23:00 UTC (17:00 CT) -> 00:15 UTC (18:15 CT) stays same CT day!
        StateConfig sc; sc.Reset(); sc.max_daily_dd_pct = 5.0; sc.day_rollover_offset_min = -360;
        datetime utc_2300 = 1735689600 + 23 * 3600;
        State_Init(sc, 10000.0, utc_2300);
        State_UpdateAccount(9400.0, utc_2300 + 900);
        State_UpdateAccount(9900.0, utc_2300 + 4500); // 00:15 UTC next day, still 18:15 CT
        bool tz_dd_ok = State_HasHealth((uint)HF_DailyDDReached);

        // P2-1: MT5_BuildFillCandidates omits ORDER_FILLING_RETURN on non-EXCHANGE market orders.
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_MARKET;
        g_env().filling_modes = SYMBOL_FILLING_FOK;
        MqlArray<ENUM_ORDER_TYPE_FILLING> fc;
        int fcnt = MT5_BuildFillCandidates("EURUSD", ORDER_FILLING_FOK, true, false, fc);
        bool no_ret_ok = true;
        for (int i = 0; i < fcnt; ++i) {
            if (fc[i] == ORDER_FILLING_RETURN) no_ret_ok = false;
        }
        ECheck(async_ok && wrap_ok && tz_dd_ok && no_ret_ok,
               "E2E-52: async PLACED fill verify, cutoff wrap guard, TZ-aligned Daily DD, and no RETURN on MARKET");
    }

    // 53. P1-5, P1-6, P2-7 & 16-deal ring buffer regression.
    {
        struct CImmediateExit : public IExitSignalBlock {
            string Name() override { return "IMM_EXIT"; }
            int RequiredBars() override { return 0; }
            void Reset() override {}
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, ExitAdvice& o) override {
                o.Reset(); o.exit_now = true; o.reason = XR_Signal; o.strategy_tag = "IMM_EXIT"; return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().use_day_sessions = true;
        g_env().day_sessions[1] = {{0, 3600}}; // Mon open 00:00..01:00 only; closed at 05:00
        g_env().server_time = 1736139600; // Mon 2025-01-06 05:00 UTC (session closed)
        MockPos mp; mp.ticket = 5301; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.1; mp.open_price = 1.10000; mp.sl = 1.09500; mp.magic = 900001;
        g_env().positions.push_back(mp);
        KernelConfig kcfg; kcfg.Reset(); kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.start_kill = true; kcfg.persist_state = false;
        Kernel_Init(kcfg);
        int closes_init = g_env().close_calls;
        Kernel_Tick();
        bool closed_quiet_ok = (g_env().close_calls == closes_init);
        Kernel_Deinit(0);

        // P1-6: pending order with sl=0 triggers UNBOUNDED_OPEN_RISK.
        MqlArray<OrderIntent> ints; ints.resize(1);
        ints[0].Reset(); ints[0].sig.symbol = "EURUSD"; ints[0].sig.side = ES_Long; ints[0].sig.strength_0_100 = 80;
        ints[0].sizing.ret = RetOk("OK"); ints[0].sizing.lots = 0.1; ints[0].sizing.risk_amount = 50.0;
        MqlArray<PositionInfo> ep; ep.resize(0);
        MqlArray<OrderInfo> po; po.resize(1); po[0].Reset(); po[0].ticket = 1; po[0].symbol = "GBPUSD"; po[0].sl = 0.0;
        PortfolioState ps; ps.Reset(); ps.max_concurrent = 4; ps.max_per_symbol = 4;
        ps.account_equity = 10000.0; ps.max_total_open_risk_pct = 2.0;
        MqlArray<OrderIntent> app;
        bool pend_unb_ok = (Portfolio_SelectIntents(ints, ps, ep, po, app) == 0);

        // P2-7: deferred bracket waiting on StopLevel still allows Strategy Exit to close.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig sc53; sc53.Reset(); State_Init(sc53, 10000.0, g_env().server_time);
        Market_ClearCache();
        g_env().stop_level_pts = 50; g_env().bid = 1.10000; g_env().ask = 1.10010;
        MockPos dp; dp.ticket = 5302; dp.symbol = "EURUSD"; dp.type = POSITION_TYPE_BUY;
        dp.volume = 0.1; dp.open_price = 1.10000; dp.sl = 0.0; dp.magic = 900001;
        g_env().positions.push_back(dp);
        Signals_ClearAll(); CImmediateExit ex; Signals_RegisterExit(&ex);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(5302, "EURUSD", 1.09980, 1.10500, 0.0, 0.0); // inside 50-pt StopLevel
        ReconcileReport dr; Exec_Reconcile(dr);
        MarketSnapshot dm; Market_Snapshot("EURUSD", dm, g_env().server_time + 10);
        PMConfig pmc; pmc.Reset(); pmc.max_bracket_retries = 5; pmc.rearm_interval_sec = 0;
        PMStepResult pmr; PM_Step("EURUSD", TF_H1, dm, g_env().server_time + 10, pmc, pmr);
        bool def_exit_ok = (pmr.exits_executed == 1 && g_env().positions.empty());
        Signals_ClearAll();

        // 16-deal ring buffer deduplicates interleaved repeat deal tickets.
        kcfg.Reset(); kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = false;
        Kernel_Init(kcfg);
        MockDeal d1; d1.ticket = 6001; d1.position_id = 1; d1.symbol = "EURUSD"; d1.entry = DEAL_ENTRY_OUT; d1.profit = 50.0; d1.magic = 900001;
        MockDeal d2; d2.ticket = 6002; d2.position_id = 2; d2.symbol = "EURUSD"; d2.entry = DEAL_ENTRY_OUT; d2.profit = 25.0; d2.magic = 900001;
        g_env().deals[6001] = d1; g_env().deals[6002] = d2;
        TradeEvent e1; e1.Reset(); e1.type = TE_DealAdded; e1.deal_ticket = 6001;
        TradeEvent e2; e2.Reset(); e2.type = TE_DealAdded; e2.deal_ticket = 6002;
        Kernel_OnTradeEvent(e1); Kernel_OnTradeEvent(e2); Kernel_OnTradeEvent(e1);
        Telemetry st; State_Get(st);
        bool dedup_ring_ok = (MathAbs(st.cum_pnl - 75.0) < 1e-6);
        Kernel_Deinit(0);

        ECheck(closed_quiet_ok && pend_unb_ok && def_exit_ok && dedup_ring_ok,
               "E2E-53: closed-session Kill quiet, pending UNBOUNDED_OPEN_RISK, deferred exit pass-through & deal ring dedup");
    }

    // 54. Realistic Mark-to-Market unrealized DD Kill + AMP intraday->maintenance margin jump.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().calc_pnl = true; g_env().sim_mark_to_market = true;
        g_env().margin_per_lot = 50.0; // AMP intraday
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().equity = 2000.0; g_env().balance = 2000.0; g_env().margin_free = 2000.0;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true; amp.margin_safety_mult = 1.0; amp.min_margin_per_contract = 0.0;
        AMP_Bind(amp);
        KernelConfig kcfg; kcfg.Reset(); kcfg.symbol = "MES"; kcfg.timeframe = TF_M15; kcfg.persist_state = false;
        kcfg.asset_class = AC_Futures; kcfg.state_cfg.max_total_dd_pct = 5.0; kcfg.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kcfg);

        MockPos mp; mp.ticket = 5401; mp.position_id = 5401; mp.symbol = "MES"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 2.0; mp.open_price = 5000.00; mp.sl = 4950.00; mp.magic = 900001;
        g_env().positions.push_back(mp);
        // Drop market 12 pts (48 ticks * $1.25 * 2 = -$120 = 6% unrealized DD) -> must trigger Total DD Kill & flatten!
        sim_process_tick(4988.00, 4988.25, 4988.00, g_env().server_time + 60);
        Kernel_Tick();
        bool mtm_kill_ok = (State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive() && g_env().positions.empty());
        Kernel_Deinit(0);

        // Maintenance margin jump ($50 -> $1500/ctr with $2000 equity & 50% max_margin_pct = $1000 budget) blocks entry.
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().margin_per_lot = 1500.0;
        RiskContext rc; rc.Reset(); rc.equity = 2000.0; rc.margin_free = 2000.0;
        rc.risk_per_trade = 5.0; rc.min_rr = 1.0; rc.max_margin_usage_pct = 50.0;
        rc.distance_unit = DU_Ticks; rc.require_integer_volume = true;
        EntrySignal sig; sig.Reset(); sig.symbol = "MES"; sig.side = ES_Long; sig.order_kind = OK_Market;
        sig.entry_price = 5000.00; sig.sl_price = 4990.00; sig.tp_price = 5020.00;
        SizingDecision sz = Risk_BuildOrder(rc, sig);
        bool margin_jump_ok = (sz.ret.code == RC_SKIPPED && sz.ret.msg == "INSUFFICIENT_MARGIN");
        AMP_Unbind();
        ECheck(mtm_kill_ok && margin_jump_ok,
               "E2E-54: MTM unrealized drawdown latches Kill & flattens; intraday->maintenance margin jump blocks entry");
    }

    // 55. Multi-symbol MES+MNQ Portfolio open-risk + real temp-dir CStateStoreMT5 atomic/corrupt-tmp & CSV log.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().is_tester = 0;
        char td_tmpl[] = "/tmp/shatrade_fs_XXXXXX";
        char* td = mkdtemp(td_tmpl);
        g_env().fs_root = td ? string(td) : "";

        MockSymbolSpec mes;
        mes.digits = 2; mes.point = 0.01; mes.tick_size = 0.25; mes.tick_value = 1.25; mes.tick_value_loss = 1.25;
        mes.lot_step = 1.0; mes.min_lot = 1.0; mes.max_lot = 50.0; mes.bid = 5000.00; mes.ask = 5000.25; mes.margin_per_lot = 100.0;
        MockSymbolSpec mnq;
        mnq.digits = 2; mnq.point = 0.01; mnq.tick_size = 0.25; mnq.tick_value = 0.50; mnq.tick_value_loss = 0.50;
        mnq.lot_step = 1.0; mnq.min_lot = 1.0; mnq.max_lot = 50.0; mnq.bid = 20000.00; mnq.ask = 20000.25; mnq.margin_per_lot = 100.0;
        g_env().symbol_specs["MES"] = mes;
        g_env().symbol_specs["MNQ"] = mnq;

        // Cross-symbol open-risk calculation via per-symbol SymbolMeta.
        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "MES"; kcfg.timeframe = TF_M15; kcfg.persist_state = true; kcfg.log_to_file = true;
        kcfg.asset_class = AC_Futures; kcfg.portfolio_max_concurrent = 2; kcfg.portfolio_max_open_risk_pct = 1.5;
        Kernel_Init(kcfg);
        SymbolMeta m_mes, m_mnq;
        bool metas_ok = (Platform_GetSymbolMeta("MES", m_mes) && Platform_GetSymbolMeta("MNQ", m_mnq) &&
                         MathAbs(m_mes.tick_value - 1.25) < 1e-6 && MathAbs(m_mnq.tick_value - 0.50) < 1e-6);
        PositionInfo p_mes; p_mes.Reset(); p_mes.symbol = "MES"; p_mes.is_long = true; p_mes.volume = 1.0;
        p_mes.open_price = 5000.00; p_mes.sl = 4980.00; // 80 ticks * $1.25 = $100
        double open_r = Risk_CalcPositionRiskAmount(p_mes, m_mes, 0.0);
        MqlArray<OrderIntent> ints; ints.resize(1);
        ints[0].Reset(); ints[0].sig.symbol = "MNQ"; ints[0].sig.side = ES_Long; ints[0].sig.strength_0_100 = 80;
        ints[0].sizing.ret = RetOk("OK"); ints[0].sizing.lots = 1.0; ints[0].sizing.risk_amount = 80.0; // $100+$80 > $150 cap
        MqlArray<PositionInfo> ex_p; ex_p.resize(1); ex_p[0] = p_mes;
        MqlArray<OrderInfo> no_o; no_o.resize(0);
        PortfolioState ps; ps.Reset(); ps.max_concurrent = 2; ps.max_per_symbol = 1;
        ps.account_equity = 10000.0; ps.open_risk_amount = open_r; ps.max_total_open_risk_pct = 1.5;
        MqlArray<OrderIntent> app;
        bool xsym_cap_ok = (MathAbs(open_r - 100.0) < 1e-6 && Portfolio_SelectIntents(ints, ps, ex_p, no_o, app) == 0);

        // Corrupt leftover .tmp file on real disk must NOT clobber good .dat state!
        State_UpdateAccount(11500.0, g_env().server_time + 30);
        Kernel_SaveState(true);
        string st_key = Kernel_StateKey("MES", Kernel_MagicBase());
        {
            std::ofstream corrupt(g_env().fs_root + "/state/" + st_key + ".tmp");
            corrupt << "GARBAGE_TRUNCATED";
        }
        Kernel_Deinit(0);
        Kernel_Init(kcfg);
        Telemetry st_rel; State_Get(st_rel);
        bool disk_ok = (MathAbs(st_rel.peak_equity - 11500.0) < 1e-4);
        string csv_path = g_env().fs_root + "/logs/SHATrade_" + g_kernel_ctx.run_id + "_" + std::to_string(ChartID()) + ".csv";
        bool csv_ok = std::filesystem::exists(csv_path) && std::filesystem::file_size(csv_path) > 40;
        Kernel_Deinit(0);
        if (td) std::filesystem::remove_all(td);
        ECheck(metas_ok && xsym_cap_ok && disk_ok && csv_ok,
               "E2E-55: multi-symbol MES+MNQ risk cap, real disk atomic .dat/.tmp recovery & CSV logger flush");
    }
    // 56. v4.4 Opt 1: Dirty-gated Kernel.stateio skips serialization on steady-state ticks & persists all mutations.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().server_time = 1735689600;
        g_env().bid = 1.10000; g_env().ask = 1.10010;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        Signals_ClearAll();

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.persist_state = true;
        kcfg.state_cfg.max_total_dd_pct = 10.0;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_BE_ONLY;
        kcfg.pm_cfg.trail.be_trigger_r = 1.0;
        kcfg.pm_cfg.trail.be_buffer_pts = 2.0;
        kcfg.pm_cfg.trail.min_move_pts = 1.0;
        kcfg.pm_cfg.trail.modify_throttle_sec = 0;
        kcfg.pm_cfg.trail.max_spread_pts = 50.0;
        Kernel_Init(kcfg);

        // Open a position first so steady-state ticks also exercise PM track + reconcile paths.
        MockPos mp; mp.ticket = 5601; mp.position_id = 5601; mp.symbol = "EURUSD";
        mp.type = POSITION_TYPE_BUY; mp.volume = 0.1; mp.open_price = 1.10000;
        mp.sl = 1.09500; mp.tp = 1.12000; mp.magic = 900001;
        g_env().positions.push_back(mp);
        Kernel_Tick();

        ulong ser0 = Kernel_StateSerializeCount();
        ulong sr0 = State_PersistRev(), pr0 = PM_TracksRev(), dr0 = Exec_DeferredRev();
        for (int i = 0; i < 50; ++i) {
            g_env().server_time += 1;
            Kernel_Tick();
        }
        bool steady_zero_ok = (Kernel_StateSerializeCount() == ser0 &&
                               State_PersistRev() == sr0 &&
                               PM_TracksRev() == pr0 &&
                               Exec_DeferredRev() == dr0);

        // Mutation 1: BE modify bumps PM_TracksRev() and serializes.
        ulong ser_pre_be = Kernel_StateSerializeCount();
        g_env().server_time += 5;
        g_env().bid = 1.10600; g_env().ask = 1.10610; // 1.2R >= 1.0R
        Kernel_Tick();
        bool be_ok = (PM_TracksRev() > pr0 && Kernel_StateSerializeCount() > ser_pre_be);

        // Mutation 2: Peak equity jump (>= 0.1%) triggers save.
        ulong ser_pre_pk = Kernel_StateSerializeCount();
        g_env().server_time += 1;
        g_env().equity = 10050.0; g_env().balance = 10050.0;
        Kernel_Tick();
        bool peak_ok = (MathAbs(State_PeakEquity() - 10050.0) < 1e-6 &&
                        Kernel_StateSerializeCount() > ser_pre_pk);

        // Mutation 3: Deferred bracket bumps Exec_DeferredRev() and serializes (StopLevel-blocked so it stays deferred).
        ulong ser_pre_def = Kernel_StateSerializeCount();
        g_env().stop_level_pts = 50;
        Exec_MarkBracketDeferred(5601, "EURUSD", 1.10590, 1.12000, 1.10002, 1.12000);
        bool def_rev_ok = (Exec_DeferredRev() > dr0);
        Kernel_Tick();
        bool def_ser_ok = (Kernel_StateSerializeCount() > ser_pre_def);

        // Mutation 4: Total DD latch bumps State_PersistRev() and serializes.
        ulong ser_pre_dd = Kernel_StateSerializeCount();
        g_env().equity = 8900.0; g_env().balance = 8900.0; // >10% off 10050
        Kernel_Tick();
        bool dd_ok = (State_HasHealth((uint)HF_TotalDDReached) &&
                      State_PersistRev() > sr0 &&
                      Kernel_StateSerializeCount() > ser_pre_dd);

        // Restart recovery verifies all persisted mutations survive reload.
        Kernel_Deinit(0);
        Kernel_Init(kcfg);
        MqlArray<PMPositionTrack> rel_tr; PM_ExportTracks(rel_tr);
        bool track_be_rel = false;
        for (int i = 0; i < rel_tr.size(); ++i) {
            if (rel_tr[i].ticket == 5601 && rel_tr[i].be_applied) track_be_rel = true;
        }
        MqlArray<DeferredBracket> rel_def;
        int ndef = Exec_GetDeferredBrackets(rel_def);
        bool reload_ok = (State_HasHealth((uint)HF_TotalDDReached) &&
                          MathAbs(State_PeakEquity() - 10050.0) < 1e-6 &&
                          track_be_rel &&
                          ndef >= 1 && rel_def[0].ticket == 5601);
        Kernel_Deinit(0);
        ECheck(steady_zero_ok && be_ok && peak_ok && def_rev_ok && def_ser_ok && dd_ok && reload_ok,
               "E2E-56: dirty-gated Kernel.stateio (0 serializations on 50 steady ticks; BE/peak/defer/DD persist)");
    }

    // 57. v4.4 Opt 2: 1-minute Adapter session cache hit/miss & break detection with Option A AMP bound.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().use_day_sessions = true;
        g_env().day_sessions[3] = {{0, 16 * 3600}, {17 * 3600, 86400}}; // Wed 2025-01-01
        datetime wed10 = 1735689600 + 10 * 3600;
        g_env().server_time = wed10;

        AMPFuturesConfig amp; amp.Reset();
        amp.enabled = true;
        AMP_Bind(amp);

        MockPos mp; mp.ticket = 5701; mp.position_id = 5701; mp.symbol = "MES";
        mp.type = POSITION_TYPE_BUY; mp.volume = 1.0; mp.open_price = 5000.00;
        mp.sl = 4990.00; mp.tp = 5020.00; mp.magic = 900001;
        g_env().positions.push_back(mp);

        MqlArray<PositionInfo> vis;
        int st0 = g_env().session_trade_calls;
        for (int i = 0; i < 25; ++i) {
            g_env().server_time = wed10 + i; // same minute
            Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis);
        }
        bool passthrough_ok = (g_env().session_trade_calls == st0 && vis.size() == 1 &&
                               MathAbs(vis[0].tp - 5020.00) < 1e-6);

        // Direct 1-minute IsSessionOpen cache verification.
        bool is_open = false;
        Platform_IsSessionOpen("MES", is_open);
        int st1 = g_env().session_trade_calls;
        for (int i = 0; i < 10; ++i) {
            g_env().server_time = wed10 + 30 + i; // still 10:00:xx
            Platform_IsSessionOpen("MES", is_open);
        }
        bool cache_hit_ok = (is_open && g_env().session_trade_calls == st1);
        g_env().server_time = wed10 + 60; // 10:01:00 -> new minute refreshes
        Platform_IsSessionOpen("MES", is_open);
        bool cache_miss_ok = (is_open && g_env().session_trade_calls > st1);

        // During CME daily break (16:30), IsSessionOpen refreshes and reports closed.
        g_env().server_time = 1735689600 + 16 * 3600 + 30 * 60;
        Platform_IsSessionOpen("MES", is_open);
        bool break_closed_ok = (!is_open);
        AMP_Unbind();

        ECheck(passthrough_ok && cache_hit_ok && cache_miss_ok && break_closed_ok,
               "E2E-57: 1-min IsSessionOpen cache hit/miss, break detection & zero-overhead Option A AMP read");
    }

    // 58. v4.4 Opt 3: Cross-tick bar cache refreshes only bar[0] intrabar & reloads full series on new bar cross.
    {
        struct CLongLookbackExit : public IExitSignalBlock {
            int req = 175;
            bool fired = false;
            string Name() override { return "LONG_LB_EXIT"; }
            int RequiredBars() override { return req; }
            void Reset() override { fired = false; }
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>& bars, ExitAdvice& out) override {
                out.Reset();
                if (bars.size() < 2) return false;
                if (bars[0].close < bars[1].close - 0.00200) {
                    fired = true;
                    out.exit_now = true; out.reason = XR_Signal; out.strategy_tag = "LONG_LB_EXIT";
                    return true;
                }
                return false;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bar_t = 1735689600;
        SetCrossBars(bar_t, true, 200, 1.10000);
        g_env().server_time = bar_t + 1;
        Signals_ClearAll();
        CLongLookbackExit lb_exit;
        Signals_RegisterExit(&lb_exit);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = false;
        kcfg.entry_on_new_bar_only = true;
        Kernel_Init(kcfg);

        MockPos mp; mp.ticket = 5801; mp.position_id = 5801; mp.symbol = "EURUSD";
        mp.type = POSITION_TYPE_BUY; mp.volume = 0.1; mp.open_price = 1.10000;
        mp.sl = 1.09000; mp.tp = 1.12000; mp.magic = 900001;
        g_env().positions.push_back(mp);

        // Prime cache on first tick.
        Kernel_Tick();
        int bars0 = g_env().copy_rates_bars_total;
        double live_c = 1.10450;
        for (int i = 0; i < 20; ++i) {
            live_c += 0.00005;
            g_env().bars[0].close = live_c;
            g_env().bars[0].high = live_c + 0.00020;
            g_env().server_time = bar_t + 2 + i * 2;
            Kernel_Tick();
        }
        int delta_intrabar = g_env().copy_rates_bars_total - bars0;
        MqlArray<Bar> cur_bars;
        bool got_bars = Market_GetBars("EURUSD", TF_H1, 175, cur_bars);
        bool live_bar0_ok = (got_bars && cur_bars.size() == 175 && MathAbs(cur_bars[0].close - live_c) < 1e-6);

        // Advance to a new bar (bar_t + 3600) with a drop triggering exit.
        MqlRates nb;
        nb.time = bar_t + 3600; nb.open = live_c; nb.high = live_c;
        nb.low = live_c - 0.00500; nb.close = live_c - 0.00400; nb.tick_volume = 120;
        g_env().bars.insert(g_env().bars.begin(), nb);
        g_env().server_time = bar_t + 3605;
        g_env().bid = nb.close; g_env().ask = nb.close + 0.00010;
        int bars1 = g_env().copy_rates_bars_total;
        Kernel_Tick();
        int delta_newbar = g_env().copy_rates_bars_total - bars1;
        bool newbar_ok = (delta_newbar >= 100 && lb_exit.fired && g_env().positions.empty());
        Kernel_Deinit(0);
        Signals_ClearAll();

        ECheck(delta_intrabar < 250 && live_bar0_ok && newbar_ok,
               "E2E-58: cross-tick bar cache refreshes bar[0] intrabar (<250 bars vs 3500) & reloads on new bar exit");
    }

    // 59. v4.4 Opt 4 & 5: Cached Risk meta, ParseHHMM/schedule, State getters, flat Reconcile fast-path, CTrade reuse.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().server_time = 1735689600;
        Market_ClearCache();
        MarketSnapshot mkt;
        bool snap_ok = Market_Snapshot("EURUSD", mkt, g_env().server_time);
        int ss0 = g_env().symbol_select_calls;
        RiskContext rc; rc.Reset(); rc.equity = 10000.0; rc.margin_free = 10000.0;
        rc.risk_per_trade = 1.0; rc.min_rr = 1.5; rc.min_stop_pts = 10.0;
        EntrySignal sig; sig.Reset(); sig.symbol = "EURUSD"; sig.side = ES_Long; sig.order_kind = OK_Market;
        sig.entry_price = 1.10012; sig.sl_price = 1.09812; sig.tp_price = 1.10412;
        SizingDecision sz = Risk_BuildOrder(rc, sig);
        bool meta_cache_ok = (snap_ok && sz.ret.code == RC_OK && g_env().symbol_select_calls == ss0);

        bool parse_ok = (Market_ParseHHMM("00:00", 99) == 0 &&
                         Market_ParseHHMM("24:00", 99, true) == 1440 &&
                         Market_ParseHHMM("24:00", 99, false) == 99 &&
                         Market_ParseHHMM("15:45", 0) == 945 &&
                         Market_ParseHHMM("25:00", 77) == 77 &&
                         Market_ParseHHMM("12:60", 77) == 77 &&
                         Market_ParseHHMM("", -1) == -1 &&
                         Market_ParseHHMM("-1", 55) == 55 &&
                         Market_ParseHHMM("12:ab", 33) == 33);

        StateConfig sc; sc.Reset(); State_Init(sc, 10000.0, g_env().server_time);
        State_UpdateAccount(10400.0, g_env().server_time + 10);
        State_SetPause(true, "TEST");
        Telemetry st; State_Get(st);
        bool getters_ok = (State_IsPaused() == st.paused &&
                           State_HealthMask() == st.health_mask &&
                           MathAbs(State_PeakEquity() - st.peak_equity) < 1e-9 &&
                           MathAbs(State_CurrentEquity() - st.current_equity) < 1e-9);

        // Flat Exec_Reconcile fast-path -> immediate adoption when broker position appears.
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport rep_flat, rep_adopt;
        bool flat_ok = (Exec_Reconcile(rep_flat) && rep_flat.adopted == 0 && rep_flat.purged == 0 && rep_flat.mismatches == 0 && rep_flat.open_positions == 0);
        MockPos ext; ext.ticket = 5901; ext.position_id = 5901; ext.symbol = "EURUSD";
        ext.type = POSITION_TYPE_BUY; ext.volume = 0.1; ext.open_price = 1.10000;
        ext.sl = 1.09500; ext.tp = 1.11000; ext.magic = 900001;
        g_env().positions.push_back(ext);
        bool adopt_ok = (Exec_Reconcile(rep_adopt) && Exec_PositionCount("EURUSD") == 1);

        // Reusable CTrade m_trade: SendOrder -> ModifyPosition -> pending SendOrder (diff magic) -> CancelOrder -> ClosePosition.
        SendRequest mq; mq.Reset();
        mq.symbol = "EURUSD"; mq.side = ES_Long; mq.kind = OK_Market; mq.volume = 0.1;
        mq.price = 1.10012; mq.sl = 1.09500; mq.tp = 1.11000; mq.magic = 900011;
        SendResult sr1; RetInfo r1 = Platform_SendOrder(mq, sr1);
        RetInfo r2 = Platform_ModifyPosition(sr1.position_ticket, 1.09600, 1.11200);
        SendRequest pq; pq.Reset();
        pq.symbol = "EURUSD"; pq.side = ES_Long; pq.kind = OK_Limit; pq.volume = 0.1;
        pq.price = 1.09000; pq.sl = 1.08500; pq.tp = 1.10000; pq.magic = 900022;
        SendResult sr2; RetInfo r3 = Platform_SendOrder(pq, sr2);
        RetInfo r4 = Platform_CancelOrder(sr2.order_ticket);
        RetInfo r5 = Platform_ClosePosition(sr1.position_ticket, 10);
        bool trade_reuse_ok = (r1.code == RC_OK && r2.code == RC_OK && r3.code == RC_OK &&
                               r4.code == RC_OK && r5.code == RC_OK &&
                               g_env().last_close_magic == 900011 &&
                               sr1.order_ticket != sr2.order_ticket);

        ECheck(meta_cache_ok && parse_ok && getters_ok && flat_ok && adopt_ok && trade_reuse_ok,
               "E2E-59: cached Risk meta, ParseHHMM, State getters, flat Reconcile fast-path & CTrade reuse");
    }

    // 60. v4.4 Simp 1-3: HH:MM input wiring, AMP expiry override, CBarDedupCache typed slots, OMS slippage & AMP helpers.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        INP_MarketUseSessionFilter = true; INP_MarketSessionStart = "08:30"; INP_MarketSessionEnd = "15:15";
        INP_MarketUseEntryCutoff = true; INP_MarketEntryCutoff = "14:45";
        INP_MarketUseDailyBreak = true; INP_MarketBreakStart = "12:00"; INP_MarketBreakEnd = "12:30";
        INP_MarketFlattenFriOnly = true; INP_MarketFriFlatten = "15:00";
        INP_MarketExpiryBlockDays = 5; INP_MarketExpiryFlattenHrs = 48;
        KernelConfig kcfg;
        BuildKernelConfig(kcfg);
        bool inp_wire_ok = (kcfg.market_cfg.session_start_min == 510 &&
                            kcfg.market_cfg.session_end_min == 915 &&
                            kcfg.market_cfg.entry_cutoff_min == 885 &&
                            kcfg.market_cfg.daily_break_start_min == 720 &&
                            kcfg.market_cfg.daily_break_end_min == 750 &&
                            kcfg.market_cfg.friday_flatten_min == 900);

        INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true;
        INP_AMPEntryCutoff = "15:30"; INP_AMPFlatten = "15:45";
        AMPFuturesConfig ac;
        BuildAMPConfig(ac);
        AMP_ApplyConfig(kcfg, ac);
        bool amp_exp_keep_ok = (kcfg.market_cfg.entry_cutoff_min == 930 &&
                                kcfg.market_cfg.session_end_min == 945 &&
                                kcfg.market_cfg.friday_flatten_min == -1 &&
                                kcfg.market_cfg.expiry_block_days == 5 &&
                                kcfg.market_cfg.expiry_flatten_hours == 48);

        KernelConfig kcfg_def; kcfg_def.Reset();
        AMP_ApplyConfig(kcfg_def, ac);
        bool amp_exp_def_ok = (kcfg_def.market_cfg.expiry_block_days == 3 &&
                               kcfg_def.market_cfg.expiry_flatten_hours == 24);

        // CBarDedupCache typed slots isolate (symbol, tf, dir).
        CBarDedupCache cache;
        cache.Mark("MES", TF_M15, 0, 1000);
        bool dedup_ok = (cache.Has("MES", TF_M15, 0, 1000) &&
                         !cache.Has("MES", TF_H1, 0, 1000) &&
                         !cache.Has("MES", TF_M15, 1, 1000) &&
                         !cache.Has("MES", TF_M15, -1, 1000) &&
                         !cache.Has("MNQ", TF_M15, 0, 1000));
        cache.Reset();
        dedup_ok = (dedup_ok && !cache.Has("MES", TF_M15, 0, 1000));

        // OMS slippage helper (market fill slippage recorded; pending limit zero slippage).
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().fill_slippage_price = 0.50;
        StateConfig sc; sc.Reset(); State_Init(sc, 25000.0, g_env().server_time);
        ExecPolicy ep; ep.Reset(); ep.distance_unit = DU_Ticks; ep.max_retries = 0; ep.max_spread_pts = 10.0;
        Exec_SetPolicy(ep); Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecRequest er; er.Reset(); er.sig.symbol = "MES"; er.sig.side = ES_Long; er.sig.order_kind = OK_Market;
        er.sig.entry_price = 5000.25; er.lots = 1.0; er.sl = 4990.00; er.tp = 5020.00; er.magic = 900001;
        ExecReport mr = Exec_PlaceEntry(ep, er);
        Telemetry st; State_Get(st);
        bool slip_ok = (mr.ret.code == RC_OK && MathAbs(mr.slippage_units - 2.0) < 1e-6 && st.slippage_fills == 1);

        ECheck(inp_wire_ok && amp_exp_keep_ok && amp_exp_def_ok && dedup_ok && slip_ok,
               "E2E-60: HH:MM input wiring, AMP expiry override, CBarDedupCache slots & OMS slippage");
    }

    // 61. v4.4 review-fix regressions: ParseHHMM overflow/spaces, bar cache reload & non-zero BarTime,
    //     IsStopped guards, AMP magic/profit-side/vanished-TP, stateio END=1 & rev sync, stale-tick flatten,
    //     closed-session TTL suppress, per-symbol backoff, pure TP-only defer, close flip guard,
    //     flat reconcile notes, and transient equity==0 && balance>0 guard.
    {
        // (1) Market_ParseHHMM rejects 64-bit wraparound overflow, interior spaces, and "24:00" when allow_24=false.
        bool hhmm_ok = (Market_ParseHHMM("4294967308:30", -1) == -1 &&
                        Market_ParseHHMM("1 2:3 0", -1) == -1 &&
                        Market_ParseHHMM("24:00", -1, false) == -1 &&
                        Market_ParseHHMM(" 09:30 ", -1) == 570);

        // (2) Market_BarTime does not cache 0 inside a cycle; Market_GetBars full reload refreshes bars[1].
        struct CZeroBarTimeDecorator : public CPlatformAdapterDecorator {
            bool first_zero = true;
            datetime GetBarTime(const string s, const Timeframe tf, const int sh) override {
                if (first_zero && sh == 0) { first_zero = false; return 0; }
                return HasInner() ? m_inner->GetBarTime(s, tf, sh) : 0;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt = 1735689600;
        SetCrossBars(bt, true, 20, 1.10000);
        IPlatformAdapter *bt_orig = g_platform_adapter;
        CZeroBarTimeDecorator bt_dec; bt_dec.SetInner(bt_orig);
        Platform_SetAdapter(GetPointer(bt_dec));
        Market_ClearCache();
        Market_BeginCycleCache();
        datetime t0 = Market_BarTime("EURUSD", TF_H1, 0);
        datetime t1 = Market_BarTime("EURUSD", TF_H1, 0);
        MqlArray<Bar> b_small, b_big;
        bool gb1 = Market_GetBars("EURUSD", TF_H1, 5, b_small);
        g_env().bars[1].close = 1.23456;
        bool gb2 = Market_GetBars("EURUSD", TF_H1, 10, b_big);
        Market_EndCycleCache();
        Platform_SetAdapter(bt_orig);
        bool bar_cache_ok = (t0 == 0 && t1 == bt && gb1 && gb2 && b_big.size() == 10 &&
                             MathAbs(b_big[1].close - 1.23456) < 1e-6);

        // (3) AdapterMT5 IsStopped() returns RC_FATAL "TERMINAL_STOPPED" without calling m_trade.
        MockPos sp; sp.ticket = 6101; sp.position_id = 6101; sp.symbol = "EURUSD"; sp.type = POSITION_TYPE_BUY;
        sp.volume = 0.1; sp.open_price = 1.10000; sp.sl = 1.09500; sp.tp = 1.11000; sp.magic = 900001;
        g_env().positions.push_back(sp);
        MockOrd so; so.ticket = 6102; so.symbol = "EURUSD"; so.type = ORDER_TYPE_BUY_LIMIT;
        so.volume = 0.1; so.price_open = 1.09500; so.magic = 900001;
        g_env().orders.push_back(so);
        int sends_before = g_env().send_calls;
        g_env().is_stopped = true;
        SendRequest sreq; sreq.Reset(); sreq.symbol = "EURUSD"; sreq.side = ES_Long; sreq.kind = OK_Market;
        sreq.volume = 0.1; sreq.price = 1.10010; sreq.magic = 900001;
        SendResult sres;
        RetInfo r_send = Platform_SendOrder(sreq, sres);
        RetInfo r_mod  = Platform_ModifyPosition(6101, 1.09600, 1.11000);
        RetInfo r_cls  = Platform_ClosePosition(6101, 10);
        RetInfo r_can  = Platform_CancelOrder(6102);
        g_env().is_stopped = false;
        bool stopped_ok = (r_send.code == RC_FATAL && sres.ret.code == RC_FATAL &&
                           r_send.msg == "TERMINAL_STOPPED" &&
                           r_mod.code == RC_FATAL && r_cls.code == RC_FATAL && r_can.code == RC_FATAL &&
                           g_env().send_calls == sends_before);

        // (5) Kernel.stateio rejects truncated file missing END=1 & syncs revs on throttled no-op.
        struct CMockStore61 : public IStateStore {
            std::map<string, string> kv;
            bool Save(const string key, const string payload) override { kv[key] = payload; return true; }
            bool Load(const string key, string &payload) override {
                auto it = kv.find(key);
                if (it == kv.end()) return false;
                payload = it->second;
                return true;
            }
            bool Remove(const string key) override { return kv.erase(key) > 0; }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        CMockStore61 st61;
        StateStore_Set(&st61);
        StateConfig sc61; sc61.Reset();
        State_Init(sc61, 10000.0, g_env().server_time);
        PM_ClearState(); Exec_ClearCache(); Kernel_ResetStateSaveCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true);
        string skey = Kernel_StateKey("EURUSD", TSB_MAGIC_BASE);
        string full_payload = st61.kv[skey];
        size_t end_pos = full_payload.find("END=1");
        bool has_end_marker = (end_pos != string::npos);
        st61.kv[skey] = has_end_marker ? full_payload.substr(0, end_pos) : "VER=1\n";
        datetime lb61 = 0, nrb61 = 0;
        bool trunc_rejected = (Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, lb61, nrb61) == SLS_CORRUPT);
        st61.kv[skey] = full_payload;
        bool valid_loaded = (Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, lb61, nrb61) == SLS_LOADED);
        // Bump PM_TracksRev with identical payload + tiny peak delta (<0.1%) within 10s -> syncs revs on first call.
        MqlArray<PMPositionTrack> tr61; PM_ExportTracks(tr61); PM_RestoreTracks(tr61);
        g_env().server_time += 1;
        State_UpdateAccount(10000.5, g_env().server_time);
        ulong ser_b = Kernel_StateSerializeCount();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false);
        ulong ser_m = Kernel_StateSerializeCount();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false);
        ulong ser_a = Kernel_StateSerializeCount();
        bool stateio_ok = (has_end_marker && trunc_rejected && valid_loaded && ser_m == ser_b + 1 && ser_a == ser_m);
        StateStore_Clear();

        // (6) PositionManager: stale-tick session/expiry flatten, closed-session TTL suppress,
        //     per-symbol forced-exit backoff isolation, and pure TP-only surpassed deferral clear.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        datetime now_pm = g_env().server_time + 100;
        PM_ClearState(); Exec_ClearCache(); Exec_SetScope("", TSB_MAGIC_BASE, true);
        ExecPolicy ep61; ep61.Reset(); ep61.max_retries = 0; ep61.retry_backoff_ms = 0; Exec_SetPolicy(ep61);
        PMConfig pmc; pmc.Reset(); pmc.flatten_on_session_end = true; pmc.default_pending_ttl_sec = 60;
        MockPos p_ses; p_ses.ticket = 6131; p_ses.position_id = 6131; p_ses.symbol = "MES";
        p_ses.type = POSITION_TYPE_BUY; p_ses.volume = 1.0; p_ses.open_price = 5000.00; p_ses.magic = 900001;
        g_env().positions.push_back(p_ses);
        ReconcileReport rr61; Exec_Reconcile(rr61);
        MarketSnapshot m_stale; m_stale.Reset(); m_stale.symbol = "MES"; m_stale.meta.point = 0.01;
        m_stale.data_valid = false; m_stale.broker_session_known = true; m_stale.broker_session_open = true; m_stale.flatten_window_active = true;
        PMStepResult pres1; PM_Step("MES", TF_M15, m_stale, now_pm, pmc, pres1);
        bool stale_ses_ok = g_env().positions.empty();

        MockPos p_exp; p_exp.ticket = 6132; p_exp.position_id = 6132; p_exp.symbol = "MNQ";
        p_exp.type = POSITION_TYPE_BUY; p_exp.volume = 1.0; p_exp.open_price = 18000.00; p_exp.magic = 900001;
        g_env().positions.push_back(p_exp);
        Exec_Reconcile(rr61);
        m_stale.symbol = "MNQ"; m_stale.flatten_window_active = false; m_stale.expiry_flatten_active = true;
        PMStepResult pres2; PM_Step("MNQ", TF_M15, m_stale, now_pm, pmc, pres2);
        bool stale_exp_ok = g_env().positions.empty();

        MockOrd o_ttl; o_ttl.ticket = 6140; o_ttl.symbol = "EURUSD"; o_ttl.type = ORDER_TYPE_BUY_LIMIT;
        o_ttl.volume = 0.1; o_ttl.price_open = 1.09000; o_ttl.magic = 900001; o_ttl.setup_time = now_pm - 7200;
        g_env().orders.push_back(o_ttl);
        Exec_Reconcile(rr61);
        MarketSnapshot m_closed; m_closed.Reset(); m_closed.symbol = "EURUSD"; m_closed.meta.point = 0.00001;
        m_closed.broker_session_known = true; m_closed.broker_session_open = false; m_closed.data_valid = false;
        PMStepResult pres3; PM_Step("EURUSD", TF_H1, m_closed, now_pm, pmc, pres3);
        bool closed_ttl_ok = (g_env().orders.size() == 1 && pres3.cancels_executed == 0);
        g_env().orders.clear();

        // Per-symbol forced-exit backoff: MES fails close -> enters backoff; MNQ still closes immediately at same clock_now.
        MockPos pa; pa.ticket = 6141; pa.position_id = 6141; pa.symbol = "MES";
        pa.type = POSITION_TYPE_BUY; pa.volume = 1.0; pa.open_price = 5000.00; pa.magic = 900001;
        MockPos pb; pb.ticket = 6142; pb.position_id = 6142; pb.symbol = "MNQ";
        pb.type = POSITION_TYPE_BUY; pb.volume = 1.0; pb.open_price = 18000.00; pb.magic = 900001;
        g_env().positions.push_back(pa); g_env().positions.push_back(pb);
        Exec_Reconcile(rr61);
        g_env().close_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        State_SetKill(true, "BACKOFF_ISO");
        MarketSnapshot m_a; m_a.Reset(); m_a.symbol = "MES"; m_a.meta.point = 0.01; m_a.broker_session_known = true; m_a.broker_session_open = true;
        MarketSnapshot m_b; m_b.Reset(); m_b.symbol = "MNQ"; m_b.meta.point = 0.01; m_b.broker_session_known = true; m_b.broker_session_open = true;
        PMStepResult pba, pbb;
        PM_Step("MES", TF_M15, m_a, now_pm, pmc, pba);
        PM_Step("MNQ", TF_M15, m_b, now_pm, pmc, pbb);
        bool backoff_iso_ok = (g_env().positions.size() == 1 && g_env().positions[0].symbol == "MES");
        State_SetKill(false, "");

        // Pure TP-only (sl=0, tp>0) surpassed deferral clears cleanly without emergency close.
        g_env().positions.clear(); g_env().orders.clear();
        MockPos p_tpo; p_tpo.ticket = 6143; p_tpo.position_id = 6143; p_tpo.symbol = "MES";
        p_tpo.type = POSITION_TYPE_BUY; p_tpo.volume = 1.0; p_tpo.open_price = 5000.00; p_tpo.sl = 4990.00; p_tpo.tp = 0.0;
        p_tpo.magic = 900001;
        g_env().positions.push_back(p_tpo);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(6143, "MES", 0.0, 5010.00, 0.0, 0.0);
        Exec_Reconcile(rr61);
        g_env().bid = 5015.00; g_env().ask = 5015.25;
        MarketSnapshot m_tpo; Market_Snapshot("MES", m_tpo, now_pm + 10);
        bool em_tpo = false;
        PositionInfo pt0 = g_oms_positions[0];
        RetInfo rtpo = PM_RearmBrackets(pt0, m_tpo, now_pm + 10, 3, 0, em_tpo);
        bool pure_tp_ok = (!em_tpo && rtpo.code == RC_OK && g_env().positions.size() == 1 &&
                           !g_oms_positions[0].bracket_deferred);

        // (7) ExecutionOMS: Exec_ClosePosition stops when netting flips side; flat Exec_Reconcile populates out.notes.
        struct CFlipOnCloseDecorator : public CPlatformAdapterDecorator {
            int calls = 0;
            RetInfo ClosePosition(const ulong, const int) override {
                calls++;
                if (!g_env().positions.empty()) g_env().positions[0].type = POSITION_TYPE_SELL;
                return RetOk("FLIPPED");
            }
        };
        g_env().positions.clear(); g_env().orders.clear();
        MockPos p_flp; p_flp.ticket = 6150; p_flp.position_id = 6150; p_flp.symbol = "MES";
        p_flp.type = POSITION_TYPE_BUY; p_flp.volume = 1.0; p_flp.open_price = 5000.00; p_flp.magic = 900001;
        g_env().positions.push_back(p_flp);
        IPlatformAdapter *orig_adp = g_platform_adapter;
        CFlipOnCloseDecorator flip_adp; flip_adp.SetInner(orig_adp);
        Platform_SetAdapter(GetPointer(flip_adp));
        ExecPolicy ep_flp; ep_flp.Reset(); ep_flp.max_retries = 3; ep_flp.retry_backoff_ms = 0;
        Exec_SetPolicy(ep_flp);
        RetInfo r_flp = Exec_ClosePosition(6150, "MES", 10);
        Platform_SetAdapter(orig_adp);
        bool flip_guard_ok = (r_flp.code == RC_OK && flip_adp.calls == 1 &&
                              g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_SELL);

        g_env().positions.clear(); g_env().orders.clear(); Exec_ClearCache();
        ReconcileReport rep_flat; Exec_Reconcile(rep_flat);
        bool flat_notes_ok = (rep_flat.healed && rep_flat.notes == "pos=0 ord=0 adopted=0 purged=0 synced=0");

        // (8) RuntimeKernel ignores transient equity==0 && balance>0.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().equity = 10000.0; g_env().balance = 10000.0;
        KernelConfig kc_eq; kc_eq.Reset();
        kc_eq.symbol = "EURUSD"; kc_eq.timeframe = TF_H1; kc_eq.persist_state = false;
        kc_eq.state_cfg.max_total_dd_pct = 10.0; kc_eq.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kc_eq);
        g_env().server_time += 10;
        g_env().equity = 0.0; g_env().balance = 10000.0;
        Kernel_Tick();
        bool trans_eq_ok = (!State_IsKillActive() && !State_HasHealth((uint)HF_TotalDDReached) &&
                            MathAbs(State_CurrentEquity() - 10000.0) < 1e-6);
        Kernel_Deinit(0);

        ECheck(hhmm_ok && bar_cache_ok && stopped_ok && stateio_ok && stale_ses_ok &&
               stale_exp_ok && closed_ttl_ok && backoff_iso_ok && pure_tp_ok &&
               flip_guard_ok && flat_notes_ok && trans_eq_ok,
               "E2E-61: v4.4 review fixes (ParseHHMM, bar cache, IsStopped, stateio, PM, OMS, transient eq=0)");
    }

    // 62. P0-1 Regression: Final-attempt TIMEOUT-but-filled recovers (max_retries=0), and unrecovered TIMEOUT sets unknown_outcome.
    {
        struct CTimeoutFillDecorator : public CPlatformAdapterDecorator {
            bool fill_on_timeout = true;
            int send_count = 0;
            RetInfo SendOrder(const SendRequest& req, SendResult& out) override {
                send_count++;
                if (fill_on_timeout) {
                    MockPos mp; mp.ticket = g_env().next_ticket++; mp.position_id = mp.ticket;
                    mp.symbol = req.symbol; mp.type = (req.side == ES_Long ? POSITION_TYPE_BUY : POSITION_TYPE_SELL);
                    mp.volume = req.volume; mp.open_price = req.price; mp.sl = req.sl; mp.tp = req.tp;
                    mp.magic = req.magic; mp.time = g_env().server_time;
                    g_env().positions.push_back(mp);
                }
                out.Reset();
                out.ret = RetMakeReason(RC_RETRYABLE, TRADE_RETCODE_TIMEOUT, RR_AmbiguousSend, "TIMEOUT");
                return out.ret;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep62; ep62.Reset(); ep62.max_retries = 0; ep62.retry_backoff_ms = 0;
        Exec_SetPolicy(ep62);
        IPlatformAdapter *orig62 = g_platform_adapter;
        CTimeoutFillDecorator dec62; dec62.SetInner(orig62);
        Platform_SetAdapter(GetPointer(dec62));
        ExecRequest req62; req62.Reset();
        req62.sig.symbol = "EURUSD"; req62.sig.side = ES_Long; req62.sig.order_kind = OK_Market;
        req62.lots = 0.10; req62.sl = 1.09800; req62.tp = 1.10400; req62.magic = TSB_MAGIC_BASE + 1;
        dec62.fill_on_timeout = true;
        ExecReport rep_rec = Exec_PlaceEntry(ep62, req62);
        bool rec_ok = (rep_rec.ret.code == RC_OK && !rep_rec.unknown_outcome && g_env().positions.size() == 1);
        g_env().positions.clear(); Exec_ClearCache();
        dec62.fill_on_timeout = false;
        dec62.send_count = 0;
        ExecReport rep_unk = Exec_PlaceEntry(ep62, req62);
        bool unk_ok = (rep_unk.ret.code == RC_RETRYABLE && rep_unk.unknown_outcome && dec62.send_count == 1);
        Platform_SetAdapter(orig62);
        ECheck(rec_ok && unk_ok,
               "E2E-62: P0-1 final-attempt TIMEOUT recovers fill when present and marks unknown_outcome when absent");
    }

    // 63. P0-2 Regression: Netting account blocks EA entry when foreign-magic position exists on symbol.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos fpos; fpos.ticket = 6301; fpos.position_id = 6301; fpos.symbol = "EURUSD";
        fpos.type = POSITION_TYPE_BUY; fpos.volume = 0.50; fpos.open_price = 1.10000;
        fpos.magic = 0; // manual / foreign trade
        g_env().positions.push_back(fpos);
        ExecPolicy ep63; ep63.Reset(); ep63.max_retries = 0;
        Exec_SetPolicy(ep63);
        ExecRequest req63; req63.Reset();
        req63.sig.symbol = "EURUSD"; req63.sig.side = ES_Long; req63.sig.order_kind = OK_Market;
        req63.lots = 0.10; req63.sl = 1.09800; req63.tp = 1.10400; req63.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep63 = Exec_PlaceEntry(ep63, req63);
        ECheck(rep63.ret.code == RC_SKIPPED && rep63.ret.msg == "FOREIGN_NETTING_EXPOSURE" && g_env().send_calls == 0,
               "E2E-63: P0-2 netting entry blocked when foreign-magic exposure exists on symbol");
    }

    // 64. P0-4 Regression: Corrupt state file (bad CRC) latches STATE_CORRUPT_QUARANTINED Kill and preserves file on disk.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        CMemStateStore st64; StateStore_Set(&st64);
        string skey64 = Kernel_StateKey("EURUSD", TSB_MAGIC_BASE);
        string bad_payload = "VER=1\nPEAK_EQ=15000.000000\nCRC=12345\nEND=1\n";
        st64.kv[skey64] = bad_payload;
        KernelConfig kc64; kc64.Reset();
        kc64.symbol = "EURUSD"; kc64.timeframe = TF_H1; kc64.persist_state = true;
        Kernel_Init(kc64);
        bool killed = (State_IsKillActive() && State_KillReason() == "STATE_CORRUPT_QUARANTINED");
        bool preserved = (st64.kv[skey64] == bad_payload);
        Kernel_Deinit(0);
        bool preserved_after_deinit = (st64.kv[skey64] == bad_payload);
        Kernel_ClearKill("CLEANUP", true);
        StateStore_Clear();
        ECheck(killed && preserved && preserved_after_deinit,
               "E2E-64: P0-4 corrupt state latches STATE_CORRUPT_QUARANTINED Kill without overwriting file");
    }

    // 65. P0-5 Regression: Deferred bracket re-arm under PM_TRAIL_ATR preserves TP and skips same-pass trailing.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        datetime bt65 = 1735689600;
        SetCrossBars(bt65, true);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        MockPos mp65; mp65.ticket = 6501; mp65.position_id = 6501; mp65.symbol = "EURUSD";
        mp65.type = POSITION_TYPE_BUY; mp65.volume = 0.10; mp65.open_price = 1.09500;
        mp65.sl = 0.0; mp65.tp = 0.0; mp65.magic = TSB_MAGIC_BASE + 1; mp65.time = bt65 - 3600;
        g_env().positions.push_back(mp65);
        g_env().bid = 1.10500; g_env().ask = 1.10510;
        Exec_MarkBracketDeferred(6501, "EURUSD", 1.09300, 1.12000, 0.0, 0.0);
        ReconcileReport rr65; Exec_Reconcile(rr65);
        MarketSnapshot m65; Market_Snapshot("EURUSD", m65, bt65);
        PMConfig pmc65; pmc65.Reset();
        pmc65.trail.mode = PM_TRAIL_ATR; pmc65.trail.atr_mult = 1.0;
        pmc65.trail_atr_period = 5; pmc65.trail.min_move_pts = 1; pmc65.rearm_interval_sec = 0;
        PMStepResult res65;
        PM_Step("EURUSD", TF_H1, m65, bt65, pmc65, res65);
        ECheck(res65.rearms_executed == 1 && res65.trails_executed == 0 &&
               MathAbs(g_env().positions[0].sl - 1.09300) < 1e-6 &&
               MathAbs(g_env().positions[0].tp - 1.12000) < 1e-6,
               "E2E-65: P0-5 rearm under PM_TRAIL_ATR skips same-pass trailing and preserves TP");
    }

    // 66. P1-1 Regression: BRK_CHK_DEFER (StopLevel wait) never increments failure fuse or emergency-closes.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos mp66; mp66.ticket = 6601; mp66.position_id = 6601; mp66.symbol = "EURUSD";
        mp66.type = POSITION_TYPE_BUY; mp66.volume = 0.10; mp66.open_price = 1.10000;
        mp66.sl = 0.0; mp66.tp = 0.0; mp66.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp66);
        g_env().bid = 1.10000; g_env().ask = 1.10010;
        Exec_MarkBracketDeferred(6601, "EURUSD", 1.09980, 1.10500, 0.0, 0.0); // SL 20 pts < StopLevel 50
        ReconcileReport rr66; Exec_Reconcile(rr66);
        MarketSnapshot m66; Market_Snapshot("EURUSD", m66);
        bool em66 = false;
        for (int k = 0; k < 5; ++k) {
            PM_RearmBrackets(g_oms_positions[0], m66, g_env().server_time + k * 5, 2, 0, em66);
        }
        ECheck(!em66 && g_env().positions.size() == 1 && g_oms_positions[0].bracket_rearm_failures == 0,
               "E2E-66: P1-1 StopLevel wait (BRK_CHK_DEFER) does not increment failure fuse or emergency-close");
    }

    // 67. P1-5 Regression: Connected equity==0 && balance==0 glitch does not trigger 100% DD Kill.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().connected = 1;
        KernelConfig kc67; kc67.Reset();
        kc67.symbol = "EURUSD"; kc67.timeframe = TF_H1; kc67.persist_state = false;
        kc67.state_cfg.max_total_dd_pct = 10.0; kc67.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kc67);
        g_env().server_time += 10;
        g_env().equity = 0.0; g_env().balance = 0.0;
        Kernel_Tick();
        bool ok67 = (!State_IsKillActive() && !State_HasHealth((uint)HF_TotalDDReached) &&
                     MathAbs(State_CurrentEquity() - 10000.0) < 1e-6);
        Kernel_Deinit(0);
        ECheck(ok67, "E2E-67: P1-5 connected equity==0 && balance==0 glitch does not trip 100% DD Kill");
    }

    // 68. P1-6 Regression: LAST_ENTRY_BAR persists across restart and blocks duplicate same-bar entry.
    {
        // Reuses shared CMemStateStore & CAlwaysLongEntry
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        datetime bt68 = 1735689600; SetCrossBars(bt68, true);
        CMemStateStore st68; StateStore_Set(&st68);
        Signals_ClearAll(); CAlwaysLongEntry sig68("ALWAYS_LONG_68"); Signals_RegisterEntry(&sig68);
        KernelConfig kc68; kc68.Reset();
        kc68.symbol = "EURUSD"; kc68.timeframe = TF_H1; kc68.persist_state = true;
        kc68.entry_on_new_bar_only = true; kc68.portfolio_max_concurrent = 4; kc68.portfolio_max_per_symbol = 4;
        Kernel_Init(kc68);
        Kernel_Tick(); // enters on bar bt68
        int pos1 = static_cast<int>(g_env().positions.size());
        Kernel_Deinit(0);
        // Restart on SAME bar bt68
        Kernel_Init(kc68);
        g_env().server_time = bt68 + 60;
        Kernel_Tick(); // must NOT double-enter on same bar!
        int pos2 = static_cast<int>(g_env().positions.size());
        Kernel_Deinit(0); Signals_ClearAll(); StateStore_Clear();
        ECheck(pos1 == 1 && pos2 == 1,
               "E2E-68: P1-6 LAST_ENTRY_BAR persists across restart and blocks duplicate same-bar entry");
    }

    // 69. P1-8, P1-14, P1-16 Regression: NaN/Inf rejected by Risk; magic collision hard-fails; full TF round-trip.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MarketSnapshot m69; Market_Snapshot("EURUSD", m69);
        RiskContext rc69;
        Risk_Bootstrap(rc69, 1.0, 1.5, 5.0, 50.0, DU_Points, 0.0, false, 0.0, 10000.0, 10000.0);
        rc69.equity = std::numeric_limits<double>::quiet_NaN();
        EntrySignal s69; s69.Reset(); s69.symbol = "EURUSD"; s69.side = ES_Long; s69.order_kind = OK_Market;
        s69.entry_price = m69.ask; s69.sl_price = m69.ask - 0.00200; s69.tp_price = m69.ask + 0.00400;
        bool nan_eq_rej = (Risk_BuildOrderWithMeta(rc69, s69, m69.meta).ret.code != RC_OK);
        Risk_Bootstrap(rc69, 1.0, 1.5, 5.0, 50.0, DU_Points, 0.0, false, 0.0, 10000.0, 10000.0);
        s69.sl_price = std::numeric_limits<double>::infinity();
        bool inf_sl_rej = (Risk_BuildOrderWithMeta(rc69, s69, m69.meta).ret.code != RC_OK);
        Signals_ClearAll();
        CEMACrossStrategy dup1, dup2;
        bool reg1 = Signals_RegisterStrategy(&dup1, TSB_MAGIC_BASE);
        bool reg2 = Signals_RegisterStrategy(&dup2, TSB_MAGIC_BASE);
        Signals_ClearAll();
        bool tf_ok = (MT5_ToTimeframe(PERIOD_M2) == TF_M2 && MT5_FromTimeframe(TF_M2) == PERIOD_M2 &&
                      MT5_ToTimeframe(PERIOD_H12) == TF_H12 && MT5_FromTimeframe(TF_H12) == PERIOD_H12 &&
                      MT5_ToTimeframe((ENUM_TIMEFRAMES)99999) == TF_INVALID);
        ECheck(nan_eq_rej && inf_sl_rej && reg1 && !reg2 && tf_ok,
               "E2E-69: P1-8/P1-14/P1-16 NaN/Inf rejected, magic collision fails, full MT5 timeframes map cleanly");
    }

    // 70. P1-19 Regression: Exec_ClosePosition recovers TIMEOUT-then-POSITION_ALREADY_CLOSED as RC_OK.
    {
        struct CCloseTimeoutGone : public CPlatformAdapterDecorator {
            int calls = 0;
            RetInfo ClosePosition(const ulong ticket, const int) override {
                calls++;
                if (calls == 1) {
                    // Simulate fill on server while reply timed out
                    g_env().positions.clear();
                    return RetMake(RC_RETRYABLE, TRADE_RETCODE_TIMEOUT, "TIMEOUT");
                }
                return RetMakeReason(RC_SKIPPED, TRADE_RETCODE_POSITION_CLOSED, RR_PositionClosed, "POSITION_ALREADY_CLOSED");
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos mp70; mp70.ticket = 7001; mp70.position_id = 7001; mp70.symbol = "EURUSD";
        mp70.type = POSITION_TYPE_BUY; mp70.volume = 0.10; mp70.open_price = 1.10000; mp70.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp70);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep70; ep70.Reset(); ep70.max_retries = 2; ep70.retry_backoff_ms = 0;
        Exec_SetPolicy(ep70);
        IPlatformAdapter *orig70 = g_platform_adapter;
        CCloseTimeoutGone dec70; dec70.SetInner(orig70);
        Platform_SetAdapter(GetPointer(dec70));
        RetInfo r70 = Exec_ClosePosition(7001, "EURUSD", 10);
        Platform_SetAdapter(orig70);
        ECheck(r70.code == RC_OK && r70.msg == "CLOSE_RECOVERED",
               "E2E-70: P1-19 close timeout followed by position gone recovers as RC_OK (CLOSE_RECOVERED)");
    }

    // 71. Section 11 & P1-15 Regression: Cutoff inside daily break does not wrap overnight; ValidateInputs rejects bad params.
    {
        MarketConfig mc71; mc71.Reset();
        mc71.use_session_filter = true; mc71.session_start_min = 0; mc71.session_end_min = 1440;
        mc71.use_daily_break = true; mc71.daily_break_start_min = 960; mc71.daily_break_end_min = 1020; // 16:00-17:00
        mc71.use_entry_cutoff = true; mc71.entry_cutoff_min = 990; // 16:30 inside daily break
        bool s_open = false, e_open = false, f_act = false;
        // 10:00 (600 min) must still be open for entries (must NOT wrap overnight!)
        Market_Configure(mc71);
        Market_EvalSchedule((datetime)(1735689600 + 10 * 3600), true, s_open, e_open, f_act);
        bool cutoff_ok = (s_open && e_open && !f_act);

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        double saved_risk = INP_RiskPerTradePct;
        INP_RiskPerTradePct = 150.0;
        int init_bad = OnInit();
        INP_RiskPerTradePct = saved_risk;
        ECheck(cutoff_ok && init_bad == INIT_PARAMETERS_INCORRECT,
               "E2E-71: cutoff inside daily break avoids overnight wrap; ValidateInputs rejects >100% risk");
    }

    // 72. P0-3 Regression: Unresolved deferred bracket expires by wall-clock (300s) with error escalation,
    //     and PM_Step emits edge-triggered NAKED_POSITION_AUDIT for owned sl==0 without deferral.
    {
        // Reuses shared CAuditLogSink
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        datetime t72 = 1735689600; g_env().server_time = t72;
        Exec_MarkUnverifiedBracket("EURUSD", TSB_MAGIC_BASE + 1, true, 1.09800, 1.10400);
        MqlArray<DeferredBracket> d72a; Exec_GetDeferredBrackets(d72a);
        bool init_def = (d72a.size() == 1 && d72a[0].failures == 0);
        // Reconcile cycles within 120s must NOT expire unresolved deferral
        ReconcileReport rr72;
        for (int k = 1; k <= 5; ++k) {
            g_env().server_time = t72 + k * 24;
            Exec_Reconcile(rr72);
        }
        MqlArray<DeferredBracket> d72b; Exec_GetDeferredBrackets(d72b);
        bool kept_before_300s = (d72b.size() == 1 && d72b[0].failures == 0 && rr72.error_count == 0);
        // After 305s wall-clock, unresolved deferral expires AND signals reconcile error (never silent)
        g_env().server_time = t72 + 305;
        Exec_Reconcile(rr72);
        MqlArray<DeferredBracket> d72c; Exec_GetDeferredBrackets(d72c);
        bool expired_after_300s = (d72c.size() == 0 && rr72.error_count > 0 && !rr72.healed);

        // Edge-triggered NAKED_POSITION_AUDIT on owned sl==0 without deferred bracket
        CAuditLogSink sink72; Logger_SetSink(&sink72); Logger_Init("T72", true);
        MockPos mp72; mp72.ticket = 7201; mp72.position_id = 7201; mp72.symbol = "EURUSD";
        mp72.type = POSITION_TYPE_BUY; mp72.volume = 0.10; mp72.open_price = 1.10000;
        mp72.sl = 0.0; mp72.tp = 1.10500; mp72.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp72);
        Exec_Reconcile(rr72);
        MarketSnapshot m72; Market_Snapshot("EURUSD", m72, g_env().server_time);
        PMConfig pmc72; pmc72.Reset(); pmc72.trail.mode = PM_TRAIL_NONE;
        PMStepResult res72;
        PM_Step("EURUSD", TF_H1, m72, g_env().server_time, pmc72, res72);
        PM_Step("EURUSD", TF_H1, m72, g_env().server_time + 1, pmc72, res72);
        Logger_Deinit(); Logger_ClearSink();
        ECheck(init_def && kept_before_300s && expired_after_300s && sink72.hits == 1,
               "E2E-72: P0-3 unresolved defer retains past 120s, escalates at 300s & NAKED_POSITION_AUDIT logs once");
    }

    // 73. P1-1 Regression: When SL is valid and TP is inside StopLevel, PM_RearmBrackets attaches SL immediately.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos mp73; mp73.ticket = 7301; mp73.position_id = 7301; mp73.symbol = "EURUSD";
        mp73.type = POSITION_TYPE_BUY; mp73.volume = 0.10; mp73.open_price = 1.10000;
        mp73.sl = 0.0; mp73.tp = 0.0; mp73.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp73);
        g_env().bid = 1.10000; g_env().ask = 1.10010;
        // SL 100 pts away (valid > 50), TP 20 pts away (inside StopLevel 50 -> BRK_CHK_DEFER)
        Exec_MarkBracketDeferred(7301, "EURUSD", 1.09900, 1.10020, 0.0, 0.0);
        ReconcileReport rr73; Exec_Reconcile(rr73);
        MarketSnapshot m73; Market_Snapshot("EURUSD", m73);
        bool em73 = false;
        RetInfo r73 = PM_RearmBrackets(g_oms_positions[0], m73, g_env().server_time + 5, 2, 0, em73);
        ECheck(!em73 && r73.code == RC_SKIPPED && r73.msg == "BRACKET_REARM_PENDING" &&
               MathAbs(g_env().positions[0].sl - 1.09900) < 1e-6 &&
               MathAbs(g_env().positions[0].tp) < 1e-9 &&
               MathAbs(g_oms_positions[0].sl - 1.09900) < 1e-6 &&
               g_oms_positions[0].bracket_rearm_failures == 0,
               "E2E-73: P1-1 valid SL attaches & syncs cache immediately while TP waits inside StopLevel");
    }

    // 74. P1-3 Regression: ExecReport populates volume_requested, partial_fill, and raw_retcode on DONE_PARTIAL.
    {
        struct CPartialFill74 : public CPlatformAdapterDecorator {
            RetInfo SendOrder(const SendRequest& req, SendResult& out) override {
                out.Reset();
                MockPos mp; mp.ticket = g_env().next_ticket++; mp.position_id = mp.ticket;
                mp.symbol = req.symbol; mp.type = POSITION_TYPE_BUY;
                mp.volume = req.volume * 0.5; mp.open_price = req.price; mp.sl = req.sl; mp.tp = req.tp;
                mp.magic = req.magic; mp.time = g_env().server_time;
                g_env().positions.push_back(mp);
                out.position_ticket = mp.ticket; out.order_ticket = mp.ticket;
                out.volume_filled = mp.volume; out.price_filled = req.price;
                out.partial_fill = true;
                out.ret = RetMake(RC_OK, TRADE_RETCODE_DONE_PARTIAL, "DONE_PARTIAL");
                return out.ret;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep74; ep74.Reset(); ep74.max_retries = 0; Exec_SetPolicy(ep74);
        IPlatformAdapter *orig74 = g_platform_adapter;
        CPartialFill74 dec74; dec74.SetInner(orig74); Platform_SetAdapter(GetPointer(dec74));
        ExecRequest req74; req74.Reset();
        req74.sig.symbol = "EURUSD"; req74.sig.side = ES_Long; req74.sig.order_kind = OK_Market;
        req74.lots = 1.00; req74.sl = 1.09800; req74.tp = 1.10400; req74.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep74 = Exec_PlaceEntry(ep74, req74);
        Platform_SetAdapter(orig74);
        ECheck(rep74.ret.code == RC_OK && rep74.partial_fill &&
               MathAbs(rep74.volume_requested - 1.00) < 1e-6 &&
               MathAbs(rep74.volume_filled - 0.50) < 1e-6 &&
               rep74.raw_retcode == TRADE_RETCODE_DONE_PARTIAL,
               "E2E-74: P1-3 ExecReport records volume_requested, partial_fill, and raw_retcode on partial fill");
    }

    // 75. P1-4 Regression: Session flatten latch survives broker-closed window and executes on reopen.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        MockPos mp75; mp75.ticket = 7501; mp75.position_id = 7501; mp75.symbol = "EURUSD";
        mp75.type = POSITION_TYPE_BUY; mp75.volume = 0.10; mp75.open_price = 1.10000;
        mp75.sl = 1.09500; mp75.tp = 1.11000; mp75.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp75);
        ReconcileReport rr75; Exec_Reconcile(rr75);
        MarketSnapshot m75; Market_Snapshot("EURUSD", m75);
        PMConfig pmc75; pmc75.Reset(); pmc75.flatten_on_session_end = true; pmc75.trail.mode = PM_TRAIL_NONE;
        PMStepResult res75;
        // Step 1: flatten window fires while broker session is closed -> latches without sending close
        m75.flatten_window_active = true; m75.broker_session_known = true; m75.broker_session_open = false;
        PM_Step("EURUSD", TF_H1, m75, g_env().server_time, pmc75, res75);
        bool still_open_closed = (g_env().positions.size() == 1);
        // Step 2: broker reopens and flatten window has passed -> latched flatten MUST still close position!
        m75.flatten_window_active = false; m75.broker_session_known = true; m75.broker_session_open = true;
        PM_Step("EURUSD", TF_H1, m75, g_env().server_time + 60, pmc75, res75);
        bool closed_on_reopen = g_env().positions.empty();
        ECheck(still_open_closed && closed_on_reopen,
               "E2E-75: P1-4 session flatten latch survives broker-closed window and flattens on reopen");
    }

    // 76. P1-10 Regression: Missing symbol metadata on open position fails closed when portfolio_max_open_risk_pct > 0.
    {
        struct CMissingMeta76 : public CPlatformAdapterDecorator {
            bool GetSymbolMeta(const string sym, SymbolMeta& out) override {
                if (sym == "MYSTERY_SYM") return false;
                return CPlatformAdapterDecorator::GetSymbolMeta(sym, out);
            }
        };
        // Reuses shared CAlwaysLongEntry
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt76 = 1735689600; SetCrossBars(bt76, true);
        MockPos mp76; mp76.ticket = 7601; mp76.position_id = 7601; mp76.symbol = "MYSTERY_SYM";
        mp76.type = POSITION_TYPE_BUY; mp76.volume = 1.0; mp76.open_price = 100.0;
        mp76.sl = 90.0; mp76.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp76);
        IPlatformAdapter *orig76 = g_platform_adapter;
        CMissingMeta76 dec76; dec76.SetInner(orig76); Platform_SetAdapter(GetPointer(dec76));
        Signals_ClearAll(); CAlwaysLongEntry sig76("ALWAYS_76"); Signals_RegisterEntry(&sig76);
        KernelConfig kc76; kc76.Reset();
        kc76.symbol = "EURUSD"; kc76.timeframe = TF_H1; kc76.persist_state = false;
        kc76.portfolio_max_open_risk_pct = 5.0; kc76.portfolio_max_concurrent = 4;
        Kernel_Init(kc76);
        // Reconcile all symbols into cache so MYSTERY_SYM is present in existing[]
        Exec_SetScope("", TSB_MAGIC_BASE, true);
        Kernel_Tick();
        int sends76 = g_env().send_calls;
        Kernel_Deinit(0); Signals_ClearAll(); Platform_SetAdapter(orig76);
        ECheck(sends76 == 0,
               "E2E-76: P1-10 missing symbol metadata fails closed when portfolio_max_open_risk_pct > 0");
    }

    // 77. P1-11 Regression: Risk margin check rejects NaN/negative margin and re-checks at scaled final lots.
    {
        struct CMarginCheck77 : public CPlatformAdapterDecorator {
            bool return_nan = false;
            int checks = 0;
            double last_checked_vol = 0.0;
            bool CheckMargin(const string sym, const EntrySide side, const double vol, const double px, double& req) override {
                checks++; last_checked_vol = vol;
                if (return_nan) { req = std::numeric_limits<double>::quiet_NaN(); return true; }
                // Non-linear tiered margin: 10000 per lot -> forces scale down from 0.50 to 0.25, then re-checks at 0.25
                req = vol * 10000.0;
                return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        IPlatformAdapter *orig77 = g_platform_adapter;
        CMarginCheck77 dec77; dec77.SetInner(orig77); Platform_SetAdapter(GetPointer(dec77));
        RiskContext rc77;
        Risk_Bootstrap(rc77, 1.0, 1.5, 5.0, 25.0, DU_Points, 0.0, false, 0.0, 10000.0, 10000.0);
        EntrySignal s77; s77.Reset(); s77.symbol = "EURUSD"; s77.side = ES_Long; s77.order_kind = OK_Market;
        s77.entry_price = 1.10012; s77.sl_price = 1.09812; s77.tp_price = 1.10412; // 200 pts -> 0.50 lot raw
        dec77.return_nan = true;
        SizingDecision d77_nan = Risk_BuildOrder(rc77, s77);
        bool nan_rej = (d77_nan.ret.code != RC_OK);
        dec77.return_nan = false; dec77.checks = 0;
        SizingDecision d77_ok = Risk_BuildOrder(rc77, s77);
        Platform_SetAdapter(orig77);
        ECheck(nan_rej && d77_ok.ret.code == RC_OK && dec77.checks >= 2 &&
               MathAbs(dec77.last_checked_vol - d77_ok.lots) < 1e-6 && d77_ok.lots <= 0.25 + 1e-6,
               "E2E-77: P1-11 Risk rejects NaN margin and re-verifies CheckMargin at scaled final lots");
    }

    // 78. P1-18 Regression: Trail-modify failures on protected position throttle retries & do not trip HF_ErrorStorm.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig sc78; sc78.Reset(); sc78.error_storm_count = 2;
        State_Init(sc78, 10000.0, g_env().server_time);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        MockPos mp78; mp78.ticket = 7801; mp78.position_id = 7801; mp78.symbol = "EURUSD";
        mp78.type = POSITION_TYPE_BUY; mp78.volume = 0.10; mp78.open_price = 1.09500;
        mp78.sl = 1.09400; mp78.tp = 1.12000; mp78.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp78);
        g_env().bid = 1.10500; g_env().ask = 1.10510;
        ReconcileReport rr78; Exec_Reconcile(rr78);
        MarketSnapshot m78; Market_Snapshot("EURUSD", m78);
        PMConfig pmc78; pmc78.Reset();
        pmc78.trail.mode = PM_TRAIL_FIXED; pmc78.trail.fixed_pts = 100.0;
        pmc78.trail.min_move_pts = 10; pmc78.trail.modify_throttle_sec = 30;
        g_env().modify_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        PMStepResult res78;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time, pmc78, res78);
        int mods_t1 = g_env().modify_calls;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 5, pmc78, res78); // throttled within 30s
        int mods_t2 = g_env().modify_calls;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 35, pmc78, res78); // 2nd failure after cooldown
        int mods_t3 = g_env().modify_calls;
        pmc78.trail.modify_throttle_sec = 0;
        g_env().modify_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 100, pmc78, res78);
        int mods_z1 = g_env().modify_calls;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 102, pmc78, res78); // min 5s failure backoff blocks
        int mods_z2 = g_env().modify_calls;
        ECheck(mods_t1 == 1 && mods_t2 == 1 && mods_t3 == 2 && mods_z1 == 3 && mods_z2 == 3 && !State_HasHealth((uint)HF_ErrorStorm),
               "E2E-78: P1-18 protected trail-modify failures throttle retries (incl. throttle=0 5s backoff) without ErrorStorm");
    }

    // 79. Section 11 Regression: Same-bar retry cap (max 3) & IsSessionOpen failure defaults broker_session_open=true.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MarketSnapshot m79;
        { CFaultAdapterDecorator dec79; dec79.fail_session = true; CScopedAdapter sc79(dec79); Market_Snapshot("EURUSD", m79); }
        bool unknown_not_closed = m79.broker_session_open;

        // Verify same-bar retry cap stops at 3 retries on persistent REQUOTE
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt79 = 1735689600; SetCrossBars(bt79, true);
        Signals_ClearAll(); CAlwaysLongEntry sig79("CAP_79"); Signals_RegisterEntry(&sig79);
        KernelConfig kc79; kc79.Reset();
        kc79.symbol = "EURUSD"; kc79.timeframe = TF_H1; kc79.persist_state = false; kc79.start_paused = false;
        kc79.entry_on_new_bar_only = true; kc79.exec_pol.max_retries = 0;
        kc79.state_cfg.error_storm_count = 100;
        Kernel_Init(kc79);
        g_env().send_retcode_queue = {
            TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE,
            TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE
        };
        for (int k = 0; k < 6; ++k) {
            g_env().server_time = bt79 + 60 + k * 5;
            Kernel_Tick();
        }
        int sends79 = g_env().send_calls; // 1 initial + 3 retries = 4 max!
        Kernel_Deinit(0); Signals_ClearAll();
        ECheck(unknown_not_closed && sends79 == 4,
               "E2E-79: IsSessionOpen failure defaults open (unknown!=closed) & same-bar retry caps at 3");
    }

    // 80. P2 Quote Validation & TSB Math NaN/Inf Fuzzing Regression.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bid = 1.10050; g_env().ask = 1.10010; // inverted ask < bid
        MarketSnapshot m80a; Market_Snapshot("EURUSD", m80a);
        bool inv_invalid = !m80a.data_valid;
        g_env().bid = std::numeric_limits<double>::quiet_NaN(); g_env().ask = 1.10010;
        MarketSnapshot m80b; Market_Snapshot("EURUSD", m80b);
        bool nan_invalid = !m80b.data_valid;
        double qnan = std::numeric_limits<double>::quiet_NaN();
        double pinf = std::numeric_limits<double>::infinity();
        bool math_ok = (!TSB::IsFinite(qnan) && !TSB::IsFinite(pinf) && TSB::IsFinite(1.25) &&
                        TSB::FloorToStep(qnan, 0.01) == 0.0 &&
                        TSB::RoundToStep(pinf, 0.01) == 0.0 &&
                        TSB::NormalizePrice(qnan, 0.00001, 5) == 0.0 &&
                        TSB::StepDigits(qnan) == 2);
        ECheck(inv_invalid && nan_invalid && math_ok,
               "E2E-80: Market_Snapshot rejects inverted/NaN quotes & TSB math safely handles NaN/Inf");
    }

    // 81. Shim Fidelity & ValidateInputs Full Boundary Matrix Regression.
    {
        MqlDateTime dt81;
        TimeToStruct((datetime)1735689600, dt81); // 2025-01-01 00:00:00 UTC
        bool doy_zero_based = (dt81.year == 2025 && dt81.mon == 1 && dt81.day == 1 && dt81.day_of_year == 0);

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos mp81; mp81.ticket = 8101; mp81.position_id = 8101; mp81.symbol = "EURUSD";
        mp81.type = POSITION_TYPE_BUY; mp81.volume = 0.10; mp81.open_price = 1.10000;
        mp81.sl = 0.0; mp81.tp = 0.0; mp81.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp81);
        g_env().modify_retcode_queue = { TRADE_RETCODE_DONE };
        RetInfo rm81 = Platform_ModifyPosition(8101, 1.09800, 1.10500);
        bool forced_done_applies = (rm81.code == RC_OK &&
                                    MathAbs(g_env().positions[0].sl - 1.09800) < 1e-6 &&
                                    MathAbs(g_env().positions[0].tp - 1.10500) < 1e-6);

        // ValidateInputs rejects bad EMA, bad margin %, bad AMP offset, bad AMP safety mult
        int sav_fast = INP_EntryFastEMA, sav_slow = INP_EntrySlowEMA;
        double sav_mrg = INP_RiskMaxMarginPct;
        bool sav_amp = INP_AMPEnable; int sav_off = INP_AMPServerToCTOffsetMin; double sav_mult = INP_AMPMarginSafetyMult;
        INP_EntryFastEMA = 50; INP_EntrySlowEMA = 20;
        bool bad_ema = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_EntryFastEMA = sav_fast; INP_EntrySlowEMA = sav_slow;
        INP_RiskMaxMarginPct = 120.0;
        bool bad_mrg = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_RiskMaxMarginPct = sav_mrg;
        INP_AMPEnable = true; INP_AMPServerToCTOffsetMin = 999;
        bool bad_off = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_AMPServerToCTOffsetMin = 0; INP_AMPMarginSafetyMult = 0.5;
        bool bad_mult = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_AMPEnable = sav_amp; INP_AMPServerToCTOffsetMin = sav_off; INP_AMPMarginSafetyMult = sav_mult;
        double sav_r = INP_RiskPerTradePct, sav_rr = INP_MinRiskReward, sav_or = INP_PortfolioMaxOpenRiskPct;
        INP_RiskPerTradePct = std::numeric_limits<double>::quiet_NaN();
        bool bad_nan_risk = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_RiskPerTradePct = sav_r;
        INP_MinRiskReward = -1.0;
        bool bad_neg_rr = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_MinRiskReward = sav_rr;
        INP_PortfolioMaxOpenRiskPct = -2.0;
        bool bad_neg_or = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_PortfolioMaxOpenRiskPct = sav_or;
        g_env().modify_retcode_queue = { TRADE_RETCODE_DONE };
        RetInfo rm_missing = Platform_ModifyPosition(999999, 1.09800, 1.10500);
        bool missing_mod_fails = (rm_missing.code != RC_OK);

        bool sav_en_ema = INP_EntryEnableEMA, sav_ex_ema = INP_ExitEnableEMACross;
        int sav_fe = INP_EntryFastEMA, sav_se = INP_EntrySlowEMA;
        INP_EntryEnableEMA = false; INP_ExitEnableEMACross = true;
        INP_EntryFastEMA = 20; INP_EntrySlowEMA = 10;
        bool bad_exit_ema = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_EntryEnableEMA = sav_en_ema; INP_ExitEnableEMACross = sav_ex_ema;
        INP_EntryFastEMA = sav_fe; INP_EntrySlowEMA = sav_se;

        ECheck(doy_zero_based && forced_done_applies && missing_mod_fails && bad_exit_ema &&
               bad_ema && bad_mrg && bad_off && bad_mult && bad_nan_risk && bad_neg_rr && bad_neg_or,
               "E2E-81: shim 0-based day_of_year, forced DONE PositionModify & full ValidateInputs NaN/range matrix");
    }

    // 82. Review Fix Regression: LAST_ENTRY_BAR dirty-save without rev bump, missing CRC rejected as SLS_CORRUPT,
    //     and FLATTEN_LATCH persisted across restart while broker_closed.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CMemStateStore st82; StateStore_Set(&st82);
        Kernel_ResetStateSaveCache();
        StateConfig sc82; sc82.Reset();
        State_Init(sc82, 10000.0, g_env().server_time);
        PM_ClearState(); Exec_ClearCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 0, 0);
        // Now change ONLY last_entry_bar (no State/PM/Defer rev bump) and call non-forced save
        datetime bar82 = 1735689600;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, bar82, 0);
        datetime out_le = 0, out_nr = 0;
        StateLoadStatus ls_ok = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, out_le, out_nr);
        bool bar_persisted = (ls_ok == SLS_LOADED && out_le == bar82);

        // Strip CRC= line -> must be rejected as SLS_CORRUPT
        string skey82 = Kernel_StateKey("EURUSD", TSB_MAGIC_BASE);
        string raw82 = st82.kv[skey82];
        size_t cpos = raw82.find("CRC=");
        size_t epos = raw82.find("END=1");
        if (cpos != string::npos && epos != string::npos && epos > cpos)
            st82.kv[skey82] = raw82.substr(0, cpos) + raw82.substr(epos);
        StateLoadStatus ls_nocrc = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, out_le, out_nr);

        // Persist FLATTEN_LATCH across restart
        PM_RestoreFlattenLatch(true, XR_SessionEnd, "SESSION_CLOSED");
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, bar82, 0);
        PM_ClearState();
        StateLoadStatus ls_fl = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, out_le, out_nr);
        bool fl_latched = false; ExitReason fl_r = XR_None; string fl_l = "";
        PM_GetFlattenLatch(fl_latched, fl_r, fl_l);
        StateStore_Clear();
        ECheck(bar_persisted && ls_nocrc == SLS_CORRUPT && ls_fl == SLS_LOADED && fl_latched && fl_r == XR_SessionEnd,
               "E2E-82: LAST_ENTRY_BAR dirty-saves, missing CRC returns SLS_CORRUPT, FLATTEN_LATCH persists across restart");
    }

    // 83. Review Fix Regression: Multi-position NAKED_POSITION_AUDIT logs once per ticket (no ping-pong spam),
    //     and Exec_PlaceEntry halts after attempt 1 TIMEOUT without re-sending while preserving unknown_outcome=true.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        CAuditLogSink sink83; Logger_SetSink(&sink83); Logger_Init("T83", true);
        MockPos p83a; p83a.ticket = 8301; p83a.position_id = 8301; p83a.symbol = "EURUSD";
        p83a.type = POSITION_TYPE_BUY; p83a.volume = 0.10; p83a.open_price = 1.10000; p83a.sl = 0.0; p83a.magic = TSB_MAGIC_BASE + 1;
        MockPos p83b = p83a; p83b.ticket = 8302; p83b.position_id = 8302;
        g_env().positions.push_back(p83a); g_env().positions.push_back(p83b);
        ReconcileReport rr83; Exec_Reconcile(rr83);
        MarketSnapshot m83; Market_Snapshot("EURUSD", m83, g_env().server_time);
        PMConfig pmc83; pmc83.Reset(); pmc83.trail.mode = PM_TRAIL_NONE;
        PMStepResult res83;
        for (int k = 0; k < 5; ++k) PM_Step("EURUSD", TF_H1, m83, g_env().server_time + k, pmc83, res83);
        Logger_Deinit(); Logger_ClearSink();

        // Attempt 1 TIMEOUT (10012): halts without a 2nd send and preserves unknown_outcome=true.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        ExecPolicy ep83; ep83.Reset(); ep83.max_retries = 2; ep83.max_spread_pts = 50.0; ep83.retry_backoff_ms = 0;
        Exec_SetPolicy(ep83);
        ExecRequest req83; req83.Reset(); req83.sig.symbol = "EURUSD"; req83.sig.side = ES_Long;
        req83.sig.order_kind = OK_Market; req83.lots = 0.10; req83.sl = 1.09800; req83.tp = 1.10400; req83.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep83 = Exec_PlaceEntry(ep83, req83);
        ECheck(sink83.hits == 2 && rep83.ret.code != RC_OK && rep83.unknown_outcome && g_env().send_calls == 1,
               "E2E-83: multi-pos NAKED_POSITION_AUDIT logs once per ticket & TIMEOUT halts with unknown_outcome=true");
    }

    // 84. Review Fix Regression: Risk NaN/Inf fail-closed matrix (tick_size=+Inf, margin_free=NaN/+Inf,
    //     open_risk tick_value_loss=NaN, and recheck_margin RPC failure -> RC_RETRYABLE).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        double qnan = std::numeric_limits<double>::quiet_NaN();
        double pinf = std::numeric_limits<double>::infinity();
        RiskContext rc84;
        Risk_Bootstrap(rc84, 1.0, 1.5, 5.0, 25.0, DU_Points, 0.0, false, 4.0, 10000.0, 10000.0);
        EntrySignal s84; s84.Reset(); s84.symbol = "EURUSD"; s84.side = ES_Long; s84.order_kind = OK_Market;
        s84.entry_price = 1.10012; s84.sl_price = 1.09812; s84.tp_price = 1.10412;

        SymbolMeta m_inf; Platform_GetSymbolMeta("EURUSD", m_inf);
        m_inf.tick_size = pinf;
        SizingDecision d_inf = Risk_BuildOrderWithMeta(rc84, s84, m_inf); // falls back to meta.point -> 100/(200+4) floored = 0.49
        RiskContext rc84_rt = rc84; rc84_rt.round_turn_cost_per_lot = qnan;
        SizingDecision d_rt_nan = Risk_BuildOrderWithMeta(rc84_rt, s84, m_inf);
        bool inf_ts_safe = (d_inf.ret.code == RC_OK && MathAbs(d_inf.lots - 0.49) < 1e-6 &&
                            d_rt_nan.ret.code == RC_SKIPPED && d_rt_nan.ret.msg == "RISK_NON_FINITE");

        rc84.margin_free = qnan;
        SizingDecision d_m_nan = Risk_BuildOrder(rc84, s84);
        rc84.margin_free = pinf;
        SizingDecision d_m_inf = Risk_BuildOrder(rc84, s84);
        bool margin_nan_inf_rej = (d_m_nan.ret.code == RC_SKIPPED && d_m_inf.ret.code == RC_SKIPPED);

        SymbolMeta m_nan_tv = m_inf; m_nan_tv.tick_size = 0.00001; m_nan_tv.tick_value_loss = qnan; m_nan_tv.tick_value = qnan;
        double bad_stop_risk = Risk_CalcStopRiskAmount(0.10, 1.10000, 1.09800, true, m_nan_tv, 0.0);
        bool stop_risk_sentinel = (bad_stop_risk < 0.0);

        struct CRecheckFail84 : public CPlatformAdapterDecorator {
            int n = 0;
            bool CheckMargin(const string, const EntrySide, const double, const double, double& out) override {
                n++;
                if (n == 1) { out = 5000.0; return true; } // triggers downscale
                return false; // RPC failure on recheck -> must return RC_RETRYABLE
            }
        };
        rc84.margin_free = 10000.0;
        IPlatformAdapter* orig84 = g_platform_adapter;
        CRecheckFail84 dec84; dec84.SetInner(orig84); Platform_SetAdapter(GetPointer(dec84));
        SizingDecision d_rpc = Risk_BuildOrder(rc84, s84);
        Platform_SetAdapter(orig84);
        ECheck(inf_ts_safe && margin_nan_inf_rej && stop_risk_sentinel && d_rpc.ret.code == RC_RETRYABLE,
               "E2E-84: Risk guards +Inf tick_size, NaN/+Inf margin_free, NaN open-risk sentinel & recheck RPC RC_RETRYABLE");
    }

    // 85. Review Fix Regression: Market_Snapshot NaN spread=0 and TSB overflow/NaN math safety.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        double qnan = std::numeric_limits<double>::quiet_NaN();
        g_env().bid = qnan; g_env().ask = 1.10010;
        MarketSnapshot m85; Market_Snapshot("EURUSD", m85);
        bool snap_spread_zero = (!m85.data_valid && m85.spread_pts == 0.0 && m85.spread_units == 0.0);
        bool math_overflow_ok = (TSB::FloorToStep(1e308, 1e-100) == 0.0 &&
                                 TSB::RoundToStep(1e308, 1e-100) == 0.0 &&
                                 TSB::Clamp(qnan, 1.0, 5.0) == 1.0);
        ECheck(snap_spread_zero && math_overflow_ok,
               "E2E-85: NaN quote spread=0 & TSB overflow/NaN Clamp safety");
    }

    // 86. Review Fix Regression: Multi-strategy same-bar retry cap counts retry passes (not per-signal),
    //     and Exec_ClosePosition escalates PARTIAL_CLOSE_INCOMPLETE and recovers POSITION_ALREADY_CLOSED after partial close.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        SetCrossBars(g_env().server_time, true);
        Signals_ClearAll();
        CAlwaysLongEntry s1("M86_A"), s2("M86_B"), s3("M86_C");
        Signals_RegisterEntry(&s1); Signals_RegisterEntry(&s2); Signals_RegisterEntry(&s3);
        KernelConfig kc86; kc86.Reset();
        kc86.symbol = "EURUSD"; kc86.timeframe = TF_H1; kc86.persist_state = false; kc86.start_paused = false;
        kc86.entry_on_new_bar_only = true; kc86.portfolio_max_concurrent = 4; kc86.portfolio_max_per_symbol = 4;
        kc86.portfolio_allow_hedging = true; kc86.exec_pol.max_retries = 0; kc86.state_cfg.error_storm_count = 100;
        Kernel_Init(kc86);
        g_env().send_retcode_queue = {
            TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE,
            TRADE_RETCODE_DONE,    TRADE_RETCODE_DONE,    TRADE_RETCODE_DONE
        };
        Kernel_Tick(); // Tick 1: all 3 REQUOTE -> queued on retry pass 0
        int pos_t1 = (int)g_env().positions.size();
        g_env().server_time += 5;
        Kernel_Tick(); // Tick 2: retry pass 1 fills all 3!
        int pos_t2 = (int)g_env().positions.size();
        Kernel_Deinit(0); Signals_ClearAll();

        // Exec_ClosePosition partial close remaining
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep86; ep86.Reset(); ep86.max_retries = 0; ep86.fill_poll_ms = 0;
        Exec_SetPolicy(ep86);
        MockPos mp86; mp86.ticket = 8601; mp86.position_id = 8601; mp86.symbol = "EURUSD";
        mp86.type = POSITION_TYPE_BUY; mp86.volume = 1.00; mp86.open_price = 1.10000; mp86.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp86);
        g_env().partial_close_once = true;
        RetInfo cr86 = Exec_ClosePosition(8601, "EURUSD");
        bool partial_rem = (cr86.code == RC_FATAL && cr86.msg == "PARTIAL_CLOSE_INCOMPLETE" &&
                            g_env().positions.size() == 1 && MathAbs(g_env().positions[0].volume - 0.50) < 1e-6);
        // Now verify partial close followed by POSITION_ALREADY_CLOSED on retry recovers as CLOSE_RECOVERED
        g_env().positions.clear();
        mp86.ticket = 8602; mp86.position_id = 8602; mp86.volume = 1.00;
        g_env().positions.push_back(mp86);
        ep86.max_retries = 1; ep86.retry_backoff_ms = 0; Exec_SetPolicy(ep86);
        g_env().partial_close_once = true;
        g_env().close_retcode_queue = { TRADE_RETCODE_DONE, TRADE_RETCODE_POSITION_CLOSED };
        RetInfo cr86b = Exec_ClosePosition(8602, "EURUSD");
        bool partial_rec = (cr86b.code == RC_OK && cr86b.msg == "CLOSE_RECOVERED");
        ECheck(pos_t1 == 0 && pos_t2 == 3 && partial_rem && partial_rec,
               "E2E-86: multi-strategy retry passes, PARTIAL_CLOSE_INCOMPLETE & partial-close CLOSE_RECOVERED");
    }

    // 87. P0 Regression: Connected equity <= 0.0 with balance > 0.0 still updates StateManager and triggers DD/Kill,
    //     while disconnected equity == 0.0 is still ignored as an offline transient read.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        KernelConfig kc87; kc87.Reset(); kc87.symbol = "EURUSD"; kc87.timeframe = TF_H1;
        kc87.persist_state = false; kc87.log_to_file = false;
        kc87.state_cfg.max_daily_dd_pct = 10.0; kc87.state_cfg.kill_on_daily_dd = true;
        kc87.state_cfg.max_total_dd_pct = 20.0; kc87.state_cfg.kill_on_total_dd = true;
        g_env().balance = 10000.0; g_env().equity = 10000.0; g_env().margin_free = 10000.0;
        g_env().connected = true;
        Kernel_Init(kc87);
        // Offline transient equity == 0.0 must NOT trip Kill.
        g_env().connected = false; g_env().equity = 0.0; g_env().server_time += 5;
        Kernel_Tick();
        bool offline_ignored = (!State_IsKillActive());
        // Connected blowup (equity <= 0.0 while balance > 0.0) MUST update StateManager and trip Kill.
        g_env().connected = true; g_env().equity = -250.0; g_env().server_time += 5;
        Kernel_Tick();
        Telemetry tel87; State_Get(tel87);
        bool blowup_killed = (State_IsKillActive() && tel87.daily_dd_pct >= 100.0);
        Kernel_ClearKill("CLEANUP_87");
        Kernel_Deinit(0);
        // Also verify connected equity==0.0 WITH open exposure triggers DD/Kill
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().balance = 10000.0; g_env().equity = 10000.0; g_env().margin_free = 10000.0;
        g_env().connected = true;
        MockPos p87; p87.ticket = 8701; p87.position_id = 8701; p87.symbol = "EURUSD";
        p87.type = POSITION_TYPE_BUY; p87.volume = 1.0; p87.open_price = 1.10000; p87.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(p87);
        Kernel_Init(kc87);
        g_env().equity = 0.0; g_env().server_time += 5;
        Kernel_Tick();
        bool zero_with_pos_killed = State_IsKillActive();
        Kernel_ClearKill("CLEANUP_87B");
        Kernel_Deinit(0);
        ECheck(offline_ignored && blowup_killed && zero_with_pos_killed,
               "E2E-87: connected equity<0 or equity==0 with open pos triggers DD/Kill while offline/flat eq==0 ignored");
    }

    // 88. AdapterMT5 SYMBOL_FILLING_MODE bitmask filter & SYMBOL_TRADE_MODE_* (DISABLED/LONGONLY/SHORTONLY/CLOSEONLY) guards.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        // Filling bitmask: IOC-only symbol must skip FOK even when preferred is FP_FOK.
        g_env().filling_modes = SYMBOL_FILLING_IOC;
        g_env().reject_market_fok = true;
        SendRequest req88; req88.Reset(); req88.symbol = "MES"; req88.side = ES_Long; req88.kind = OK_Market;
        req88.volume = 1.0; req88.price = 5000.25; req88.filling = FP_FOK; req88.auto_filling = true; req88.magic = 900001;
        SendResult sr88;
        RetInfo r_ioc = Platform_SendOrder(req88, sr88);
        bool fill_mask_ok = (r_ioc.code == RC_OK && g_env().send_calls == 1 && g_env().last_filling == ORDER_FILLING_IOC);

        // Trade mode enforcement: LONGONLY blocks SHORT, SHORTONLY blocks LONG, CLOSEONLY blocks new entries, DISABLED blocks close/modify.
        g_env().trade_mode = SYMBOL_TRADE_MODE_LONGONLY;
        req88.side = ES_Short;
        bool blk_short = (Platform_SendOrder(req88, sr88).code == RC_FATAL);
        g_env().trade_mode = SYMBOL_TRADE_MODE_SHORTONLY;
        req88.side = ES_Long;
        bool blk_long = (Platform_SendOrder(req88, sr88).code == RC_FATAL);
        g_env().trade_mode = SYMBOL_TRADE_MODE_CLOSEONLY;
        bool blk_closeonly = (Platform_SendOrder(req88, sr88).code == RC_FATAL);
        g_env().trade_mode = SYMBOL_TRADE_MODE_DISABLED;
        bool blk_dis_mod = (Platform_ModifyPosition(g_env().positions[0].ticket, 4990.0, 5020.0).code == RC_FATAL);
        bool blk_dis_cls = (Platform_ClosePosition(g_env().positions[0].ticket, 10).code == RC_FATAL);
        g_env().trade_mode = SYMBOL_TRADE_MODE_FULL;

        ECheck(fill_mask_ok && blk_short && blk_long && blk_closeonly && blk_dis_mod && blk_dis_cls,
               "E2E-88: AdapterMT5 SYMBOL_FILLING_MODE bitmask & SYMBOL_TRADE_MODE_* enforcement");
    }

    // 89. AdapterMT5::GetSymbolMeta rejects NaN/+Inf symbol metadata and RetReason classifies retcodes cleanly.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        SymbolMeta sm89;
        g_env().tick_value = std::numeric_limits<double>::quiet_NaN();
        bool reject_nan = !g_platform_adapter->GetSymbolMeta("MES", sm89);
        g_env().tick_value = std::numeric_limits<double>::infinity();
        bool reject_inf = !g_platform_adapter->GetSymbolMeta("MES", sm89);
        g_env().tick_value = 1.25;
        bool accept_ok = g_platform_adapter->GetSymbolMeta("MES", sm89);

        // RetReason classification on missing order/position
        RetInfo miss_ord = Platform_CancelOrder(999999);
        RetInfo miss_pos = Platform_ModifyPosition(999999, 4990.0, 5020.0);
        bool reason_ok = (miss_ord.code == RC_SKIPPED && miss_ord.reason == RR_OrderNotFound &&
                          miss_pos.code == RC_SKIPPED && miss_pos.reason == RR_PositionClosed);

        ECheck(reject_nan && reject_inf && accept_ok && reason_ok,
               "E2E-89: AdapterMT5 rejects NaN/+Inf SymbolMeta & classifies RR_OrderNotFound/RR_PositionClosed");
    }

    // 90. Hardening & Opt Regression: Main.mq5 ValidateInputs guards (State DD, MarketMaxStaleSec, PMTrailATRPeriod)
    //     and PM_Step shared exit bar prefetch across multiple open positions.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        const double qnan = std::numeric_limits<double>::quiet_NaN();
        bool bad_ddd   = CheckInvalidInput(INP_StateMaxDailyDDPct, -1.0);
        bool bad_tdd   = CheckInvalidInput(INP_StateMaxTotalDDPct, 150.0);
        bool bad_stale = CheckInvalidInput(INP_MarketMaxStaleSec, -5);
        auto orig_tm   = INP_PMTrailMode; INP_PMTrailMode = PM_TRAIL_ATR;
        bool bad_atr   = CheckInvalidInput(INP_PMTrailATRPeriod, 0);
        bool bad_tatr  = CheckInvalidInput(INP_PMTrailATRMult, 0.0);
        INP_PMTrailMode = orig_tm;
        bool bad_espr  = CheckInvalidInput(INP_ExecMaxSpreadPts, qnan);
        bool bad_pspr  = CheckInvalidInput(INP_PMMaxSpreadForTrail, -1.0);
        bool bad_satr  = CheckInvalidInput(INP_EntryStopATRMult, qnan);
        bool bad_be    = CheckInvalidInput(INP_PMBETriggerR, -0.5);
        bool valid_restored = (ValidateInputs() && bad_satr && bad_tatr && bad_be);

        // Also verify PM_Step prefetches exit bars ONCE for 2 open positions on the same symbol
        struct CCountBarsExit90 : public IExitSignalBlock {
            int eval_calls = 0;
            void Reset() override {}
            string Name() override { return "COUNT_BARS_EXIT_90"; }
            int RequiredBars() override { return 5; }
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar> &bars, ExitAdvice &out) override {
                eval_calls++;
                out.Reset();
                return (ArraySize(bars) >= 5 && false);
            }
        };
        struct CCountCopyBarsAdp90 : public CPlatformAdapterDecorator {
            int copy_bars_calls = 0;
            int CopyBars(const string s, const Timeframe tf, const int cnt, MqlArray<Bar> &out) override {
                copy_bars_calls++;
                return CPlatformAdapterDecorator::CopyBars(s, tf, cnt, out);
            }
        };
        datetime bt90 = 1735689600;
        SetCrossBars(bt90, true);
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); Signals_ClearAll();
        CCountBarsExit90 exit90;
        Signals_RegisterExit(GetPointer(exit90));
        MockPos p90a; p90a.ticket = 9001; p90a.position_id = 9001; p90a.symbol = "EURUSD";
        p90a.type = POSITION_TYPE_BUY; p90a.volume = 0.1; p90a.open_price = 1.10000; p90a.sl = 1.09500; p90a.magic = TSB_MAGIC_BASE + 1;
        MockPos p90b = p90a; p90b.ticket = 9002; p90b.position_id = 9002;
        g_env().positions.push_back(p90a); g_env().positions.push_back(p90b);
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport rr90; Exec_Reconcile(rr90);
        MarketSnapshot m90; Market_Snapshot("EURUSD", m90, bt90 + 10);
        IPlatformAdapter *orig90 = g_platform_adapter;
        CCountCopyBarsAdp90 cadp90; cadp90.SetInner(orig90);
        Platform_SetAdapter(GetPointer(cadp90));
        PMConfig pmc90; pmc90.Reset(); pmc90.trail.mode = PM_TRAIL_NONE;
        PMStepResult res90;
        PM_Step("EURUSD", TF_H1, m90, bt90 + 10, pmc90, res90);
        Platform_SetAdapter(orig90);
        Signals_ClearAll();
        bool shared_bars_ok = (exit90.eval_calls == 2 && cadp90.copy_bars_calls == 1);
        ECheck(bad_ddd && bad_tdd && bad_stale && bad_atr && bad_espr && bad_pspr && valid_restored && shared_bars_ok,
               "E2E-90: Main.mq5 ValidateInputs (DD/stale/ATR/spread) & PM_Step single shared exit bar fetch");
    }

    // 91. Round 3: Per-leg entry bracket defer (valid SL attached, close TP deferred), NaN Exec guards & bad-quote rearm skip.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 50; // 0.00050
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); State_Init(StateConfig());
        ExecPolicy pol91; pol91.Reset(); pol91.max_retries = 0; pol91.fill_poll_ms = 0;
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol91);

        // Long: SL=1.09900 (100 pts >= 50 OK), TP=1.10030 (20 pts < 50 DEFER) -> SL attached immediately, TP=0 & BRK_DEFERRED.
        ExecRequest req91; req91.Reset();
        req91.sig.symbol = "EURUSD"; req91.sig.side = ES_Long; req91.sig.order_kind = OK_Market;
        req91.lots = 0.1; req91.sl = 1.09900; req91.tp = 1.10030; req91.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep91 = Exec_PlaceEntry(pol91, req91);
        bool per_leg_ok = (rep91.ret.code == RC_OK && rep91.bracket_status == BRK_DEFERRED &&
                           g_env().positions.size() == 1 &&
                           MathAbs(g_env().positions[0].sl - 1.09900) < 1e-6 &&
                           MathAbs(g_env().positions[0].tp) < 1e-9);

        // NaN guards in Exec_PlaceEntry & Exec_AttachOrModify.
        const double qnan91 = std::numeric_limits<double>::quiet_NaN();
        ExecRequest req_nan = req91; req_nan.lots = qnan91;
        ExecReport r_nan_lot = Exec_PlaceEntry(pol91, req_nan);
        ExecRequest req_nansl = req91; req_nansl.sl = qnan91;
        ExecReport r_nan_sl = Exec_PlaceEntry(pol91, req_nansl);
        RetInfo r_mod_nan = Exec_AttachOrModify(g_env().positions[0].ticket, "EURUSD", qnan91, 1.10200);
        bool nan_exec_ok = (r_nan_lot.ret.code == RC_FATAL && r_nan_sl.ret.code == RC_FATAL && r_mod_nan.code == RC_FATAL);

        // Bad/zero quote in PM_RearmBrackets skips without counting failures or emergency-closing.
        PositionInfo pos91; pos91.Reset();
        pos91.ticket = g_env().positions[0].ticket; pos91.position_id = pos91.ticket;
        pos91.symbol = "EURUSD"; pos91.is_long = true; pos91.sl = 1.09900; pos91.tp = 0.0;
        pos91.bracket_deferred = true; pos91.desired_sl = 1.09900; pos91.desired_tp = 1.10030;
        pos91.bracket_rearm_failures = 2;
        MarketSnapshot bad_mkt; bad_mkt.Reset(); bad_mkt.data_valid = false; bad_mkt.bid = 0.0; bad_mkt.ask = 0.0;
        bool ec91 = false;
        RetInfo r_badq = PM_RearmBrackets(pos91, bad_mkt, 1735689700, 3, 0, ec91);
        bool bad_quote_ok = (r_badq.code == RC_SKIPPED && r_badq.msg == "BRACKET_REARM_BAD_QUOTE" && !ec91 && g_env().positions.size() == 1);

        ECheck(per_leg_ok && nan_exec_ok && bad_quote_ok,
               "E2E-91: per-leg entry bracket defer (SL attached, TP deferred), NaN Exec guards & bad-quote rearm skip");
    }

    // 92. Round 3: SL-only rearm failure escalates to emergency close & Exec_MarkUnverifiedBracket appends multiple rows.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 50; // SL valid (100 pts), TP deferred (20 pts)
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); State_Init(StateConfig());
        ExecPolicy pol92; pol92.Reset(); pol92.max_retries = 0; pol92.fill_poll_ms = 0;
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol92);

        MockPos mp92; mp92.ticket = 9201; mp92.position_id = 9201; mp92.symbol = "EURUSD";
        mp92.type = POSITION_TYPE_BUY; mp92.volume = 0.1; mp92.open_price = 1.10010; mp92.sl = 0.0; mp92.tp = 0.0;
        mp92.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp92);
        ReconcileReport rr92; Exec_Reconcile(rr92);
        Exec_MarkBracketDeferred(9201, "EURUSD", 1.09900, 1.10030);

        struct CFailModAdp92 : public CPlatformAdapterDecorator {
            RetInfo ModifyPosition(const ulong t, const double sl, const double tp) override {
                return RetMake(RC_FATAL, 10016, "FORCED_SL_MOD_FAIL");
            }
        };
        IPlatformAdapter *orig92 = g_platform_adapter;
        CFailModAdp92 fadp92; fadp92.SetInner(orig92);
        Platform_SetAdapter(GetPointer(fadp92));

        MarketSnapshot m92; Market_Snapshot("EURUSD", m92, 1735689700);
        MqlArray<PositionInfo> p92;
        Exec_GetCachedPositions("EURUSD", p92);
        bool ec92a = false, ec92b = false;
        RetInfo r92a = PM_RearmBrackets(p92[0], m92, 1735689710, 2, 0, ec92a);
        Exec_GetCachedPositions("EURUSD", p92);
        RetInfo r92b = PM_RearmBrackets(p92[0], m92, 1735689720, 2, 0, ec92b);
        Platform_SetAdapter(orig92);
        bool sl_only_esc_ok = (r92a.code == RC_FATAL && !ec92a && ec92b && g_env().positions.empty());

        // Exec_MarkUnverifiedBracket appends distinct unresolved rows instead of overwriting.
        Exec_ClearCache();
        Exec_MarkUnverifiedBracket("EURUSD", TSB_MAGIC_BASE + 1, true, 1.09900, 1.10200);
        Exec_MarkUnverifiedBracket("EURUSD", TSB_MAGIC_BASE + 1, true, 1.09850, 1.10250);
        MqlArray<DeferredBracket> defs92;
        Exec_GetDeferredBrackets(defs92);
        bool multi_unver_ok = (defs92.size() == 2 &&
                               MathAbs(defs92[0].desired_sl - 1.09900) < 1e-6 &&
                               MathAbs(defs92[1].desired_sl - 1.09850) < 1e-6);

        ECheck(sl_only_esc_ok && multi_unver_ok,
               "E2E-92: SL-only rearm failure escalates to emergency close & Exec_MarkUnverifiedBracket appends rows");
    }

    // 93. Round 3: BRK_FAILED ErrorStorm accumulation, empty/unreadable state file -> SLS_CORRUPT, IsOwnedMagic ULONG_MAX safety.
    {
        StateConfig sc93; sc93.Reset(); sc93.error_storm_count = 2;
        State_Init(sc93);
        State_RecordExec(RetOk("OK"), false);
        const bool after1_ok = (g_state_telemetry.entries_sent == 1 &&
                                g_state_telemetry.consecutive_errors == 1 &&
                                !State_HasHealth((uint)HF_ErrorStorm));
        State_RecordExec(RetOk("OK"), false);
        const bool after2_ok = (g_state_telemetry.entries_sent == 2 &&
                                g_state_telemetry.consecutive_errors == 2 &&
                                State_HasHealth((uint)HF_ErrorStorm));

        // StateStore_Load returning true with empty payload must yield SLS_CORRUPT (fail-closed).
        CMemStateStore estore93; estore93.allow_save = false; estore93.force_load_empty_ok = true;
        IStateStore *orig_st93 = g_state_store;
        StateStore_Set(GetPointer(estore93));
        datetime leb93 = 0, nrb93 = 0;
        StateLoadStatus sls93 = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, 1735689700, leb93, nrb93, true);
        StateStore_Set(orig_st93);
        const bool corrupt_empty_ok = (sls93 == SLS_CORRUPT);

        // IsOwnedMagic near ULONG_MAX must not wrap around.
        const ulong near_max = std::numeric_limits<ulong>::max() - 10ULL;
        const bool owned_wrap_ok = (TSB::IsOwnedMagic(near_max + 5ULL, near_max) &&
                                    !TSB::IsOwnedMagic(1ULL, near_max));

        ECheck(after1_ok && after2_ok && corrupt_empty_ok && owned_wrap_ok,
               "E2E-93: BRK_FAILED ErrorStorm accumulation, empty state -> SLS_CORRUPT & IsOwnedMagic ULONG_MAX safety");
    }

    // 94. AdapterMT5 rejects ES_None, Exec_CancelOrder enforces magic ownership, and Exec_AttachOrModify resolves mutated netting tickets.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        PlatformMT5_Bind();
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        // AdapterMT5 SendOrder rejects ES_None.
        SendRequest bad_side; bad_side.Reset();
        bad_side.symbol = "MES"; bad_side.side = ES_None; bad_side.kind = OK_Market; bad_side.volume = 1.0;
        SendResult sr_bs;
        RetInfo r_bs = Platform_SendOrder(bad_side, sr_bs);
        bool side_guard_ok = (r_bs.code == RC_FATAL && r_bs.msg == "INVALID_SIDE");

        // Exec_CancelOrder refuses to cancel a foreign-magic pending order when filter_magic=true.
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        MockOrd foreign_ord; foreign_ord.ticket = 9402; foreign_ord.symbol = "MES";
        foreign_ord.type = ORDER_TYPE_BUY_LIMIT; foreign_ord.volume = 1.0; foreign_ord.price_open = 4980.0;
        foreign_ord.magic = TSB_MAGIC_BASE + 5000;
        g_env().orders.push_back(foreign_ord);
        RetInfo r_for = Exec_CancelOrder(9402);
        bool foreign_kept = (r_for.code == RC_SKIPPED && r_for.msg == "FOREIGN_ORDER" &&
                             g_env().orders.size() == 1 && g_env().orders[0].ticket == 9402);

        // Exec_AttachOrModify resolves mutated netting ticket via position_id.
        MockPos mp94; mp94.ticket = 9450; mp94.position_id = 9410; mp94.symbol = "MES";
        mp94.type = POSITION_TYPE_BUY; mp94.volume = 1.0; mp94.open_price = 5000.0; mp94.sl = 4990.0; mp94.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp94);
        RetInfo r_mod94 = Exec_AttachOrModify(9410, "MES", 4992.0, 5020.0);
        bool live_ticket_ok = (r_mod94.code == RC_OK && MathAbs(g_env().positions[0].sl - 4992.0) < 1e-6);

        ECheck(side_guard_ok && foreign_kept && live_ticket_ok,
               "E2E-94: AdapterMT5 rejects ES_None, Exec_CancelOrder guards foreign magic & Exec_AttachOrModify resolves mutated ticket");
    }

    // 95. Round 3: Future-tick staleness, invalid meta cache reject, Risk/Portfolio NaN guards, EMACross bad-quote & Main ValidateInputs.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        Market_ClearCache();
        MarketConfig mc95; mc95.Reset(); mc95.max_stale_sec = 60;
        Market_Configure(mc95);
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().tick_time = 1735689800; // 100s in future vs server_now=1735689700
        g_env().server_time = 1735689700;
        MarketSnapshot m_fut;
        bool fut_ok = (Market_Snapshot("EURUSD", m_fut, 1735689700) && !m_fut.data_valid);

        // Invalid meta (max_lot < min_lot) rejected by Market_GetCachedMeta.
        Market_ClearCache();
        g_env().min_lot = 1.0; g_env().max_lot = 0.5;
        SymbolMeta bad_meta;
        bool bad_meta_rej = !Market_GetCachedMeta("EURUSD", 1735689700, bad_meta);
        g_env().min_lot = 0.01; g_env().max_lot = 100.0;

        // Risk & Portfolio NaN guards.
        const double qnan95 = std::numeric_limits<double>::quiet_NaN();
        SymbolMeta good_meta; Market_GetCachedMeta("EURUSD", 1735689700, good_meta);
        RiskContext rc95; rc95.Reset(); rc95.equity = 10000.0; rc95.margin_free = 10000.0; rc95.risk_per_trade = 1.0;
        rc95.min_rr = qnan95;
        EntrySignal sig95; sig95.Reset(); sig95.symbol = "EURUSD"; sig95.side = ES_Long;
        sig95.entry_price = 1.10010; sig95.sl_price = 1.09910; sig95.tp_price = 1.10210; sig95.strength_0_100 = 80;
        SizingDecision sz95 = Risk_BuildOrderWithMeta(rc95, sig95, good_meta);
        bool risk_nan_ok = (sz95.ret.code == RC_SKIPPED && sz95.ret.msg == "RISK_NON_FINITE");

        PortfolioState ps95; ps95.Reset(); ps95.max_total_open_risk_pct = qnan95; ps95.account_equity = 10000.0;
        MqlArray<OrderIntent> ints95(1), appr95;
        ints95[0].Reset(); ints95[0].sig = sig95; ints95[0].sizing.ret = RetOk("OK"); ints95[0].sizing.lots = 0.1; ints95[0].sizing.risk_amount = 10.0;
        MqlArray<PositionInfo> ex95; MqlArray<OrderInfo> pe95;
        int sel95 = Portfolio_SelectIntents(ints95, ps95, ex95, pe95, appr95);
        bool port_nan_ok = (sel95 == 0);

        // EMACross with bad quote does NOT consume once_per_bar; subsequent valid tick emits signal.
        datetime bt95 = 1735689600;
        SetCrossBars(bt95, true);
        MqlArray<Bar> bars95; Platform_CopyBars("EURUSD", TF_H1, 100, bars95);
        CEntryEMACross ema95; EMACrossConfig ec95; ec95.Reset(); ec95.fast_ema = 5; ec95.slow_ema = 12; ec95.atr_period = 5; ec95.once_per_bar = true;
        ema95.Configure(ec95);
        MarketSnapshot m_inv95; m_inv95.Reset(); m_inv95.data_valid = false; m_inv95.bid = 0.0; m_inv95.ask = 0.0;
        EntrySignal es95;
        bool skip_bad_q = !ema95.Evaluate("EURUSD", TF_H1, m_inv95, bars95, es95);
        MarketSnapshot m_ok95; m_ok95.Reset(); m_ok95.data_valid = true; m_ok95.bid = 1.10000; m_ok95.ask = 1.10010; m_ok95.meta = good_meta;
        bool fire_valid_q = ema95.Evaluate("EURUSD", TF_H1, m_ok95, bars95, es95) && es95.side == ES_Long;
        bool ema_quote_ok = (skip_bad_q && fire_valid_q);

        // Main.mq5 ValidateInputs new guards.
        ResetEnv("EURUSD");
        INP_KernelUseTimer = true; INP_KernelTimerMs = 0;
        bool bad_tmr = !ValidateInputs();
        INP_KernelTimerMs = 1000;
        INP_ExecFillPollMs = -1;
        bool bad_fpoll = !ValidateInputs();
        INP_ExecFillPollMs = 2000;
    INP_ExecAllowDeferredSL = true;
        INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true;
        INP_AMPEntryCutoff = "15:45"; INP_AMPFlatten = "15:30";
        bool bad_amp_cut = !ValidateInputs();
        INP_AMPEntryCutoff = "15:30"; INP_AMPFlatten = "15:45";
        bool restored95 = ValidateInputs();
        INP_AMPEnable = false;

        ECheck(fut_ok && bad_meta_rej && risk_nan_ok && port_nan_ok && ema_quote_ok &&
               bad_tmr && bad_fpoll && bad_amp_cut && restored95,
               "E2E-95: future-tick stale, invalid meta, Risk/Portfolio NaN, EMACross bad-quote & ValidateInputs");
    }

    // 96. Round 4 P0: Exec_PlaceEntry retry recomputes per-leg defer_sl/defer_tp + NaN geometry guard.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 50; // 0.00050
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); State_Init(StateConfig());
        ExecPolicy pol96; pol96.Reset(); pol96.max_retries = 1; pol96.retry_backoff_ms = 0; pol96.fill_poll_ms = 0;
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol96);

        // Attempt 1: SL=1.09980 (20 pts < 50 -> defer_sl=true), TP=1.10200 (OK) -> returns RC_RETRYABLE and moves quote up.
        // Attempt 2: bid=1.10100 -> SL=1.09980 (120 pts >= 50 -> BRK_CHK_OK) -> MUST reset defer_sl=false and send SL!
        struct CRetryDeferAdp96 : public CPlatformAdapterDecorator {
            int attempt = 0;
            double sent_sl_2 = 0.0;
            RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                attempt++;
                if (attempt == 1) {
                    g_env().bid = 1.10100; g_env().ask = 1.10110;
                    out.Reset(); out.ret = RetMake(RC_RETRYABLE, 10004, "REQUOTE");
                    return out.ret;
                }
                sent_sl_2 = req.sl;
                return CPlatformAdapterDecorator::SendOrder(req, out);
            }
        };
        IPlatformAdapter *orig96 = g_platform_adapter;
        CRetryDeferAdp96 radp96; radp96.SetInner(orig96);
        Platform_SetAdapter(GetPointer(radp96));

        ExecRequest req96; req96.Reset();
        req96.sig.symbol = "EURUSD"; req96.sig.side = ES_Long; req96.sig.order_kind = OK_Market;
        req96.lots = 0.1; req96.sl = 1.09980; req96.tp = 1.10200; req96.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep96 = Exec_PlaceEntry(pol96, req96);
        Platform_SetAdapter(orig96);

        bool retry_defer_ok = (rep96.ret.code == RC_OK && radp96.attempt == 2 &&
                               MathAbs(radp96.sent_sl_2 - 1.09980) < 1e-6 &&
                               g_env().positions.size() == 1 &&
                               MathAbs(g_env().positions[0].sl - 1.09980) < 1e-6 &&
                               MathAbs(g_env().positions[0].tp - 1.10200) < 1e-6);

        // NaN bid/ask/point in Exec_CheckBracketGeometry must return BRK_CHK_INVALID.
        const double qnan96 = std::numeric_limits<double>::quiet_NaN();
        MarketSnapshot mnan96; mnan96.Reset(); mnan96.meta.point = 0.00001; mnan96.bid = qnan96; mnan96.ask = 1.10010;
        bool nan_geom_ok = (Exec_CheckBracketGeometry(true, 1.09900, 1.10200, mnan96) == BRK_CHK_INVALID);

        ECheck(retry_defer_ok && nan_geom_ok,
               "E2E-96: Exec_PlaceEntry retry recomputes defer_sl/defer_tp & Exec_CheckBracketGeometry rejects NaN");
    }

    // 97. Round 4 P2: Kernel_SaveStateImpl failure throttle (non-forced throttled 10s, forced bypasses, retries after 10s).
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        State_Init(StateConfig());
        Kernel_ResetStateSaveCache();

        CMemStateStore fstore97; fstore97.allow_save = false;
        IStateStore *orig_st97 = g_state_store;
        StateStore_Set(GetPointer(fstore97));

        g_env().server_time = 1735690000;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // fails, calls=1
        g_env().server_time = 1735690005;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // throttled, calls still 1
        const bool throttled_ok = (fstore97.save_calls == 1);
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 1735689600, 0);  // forced bypasses, calls=2
        const bool forced_ok = (fstore97.save_calls == 2);
        fstore97.allow_save = true;
        g_env().server_time = 1735690016;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // >=10s elapsed, succeeds, calls=3
        const bool recovered_ok = (fstore97.save_calls == 3);
        StateStore_Set(orig_st97);

        ECheck(throttled_ok && forced_ok && recovered_ok,
               "E2E-97: Kernel_SaveStateImpl failure throttle skips <10s retries, allows forced saves & recovers");
    }

    // 98. Round 5 P1/P2: Async close settlement continues past partial decrease & honors 50ms step up to fill_poll_ms,
    //     and Exec_RestoreDeferredBrackets validates/dedups/caps@64.
    {
        // Part A: Async close partial decrease -> full close on poll 3 (must complete in 1 ClosePosition call, not break early).
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep98; ep98.Reset();
        ep98.max_retries = 1; ep98.retry_backoff_ms = 10; ep98.fill_poll_ms = 5000;
        Exec_SetPolicy(ep98);

        MockPos mp98; mp98.ticket = 9801; mp98.position_id = 9801; mp98.symbol = "EURUSD";
        mp98.type = POSITION_TYPE_BUY; mp98.volume = 1.00; mp98.open_price = 1.10000; mp98.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp98);

        struct CAsyncCloseAdp98 : public CPlatformAdapterDecorator {
            int close_calls = 0;
            int poll_calls  = 0;
            ulong fake_ms   = 1000;
            RetInfo ClosePosition(const ulong ticket, const int dev) override {
                (void)ticket; (void)dev;
                close_calls++;
                // Async broker ack: position not yet removed; partial decrease appears on poll 1, gone on poll 3.
                return RetOk("ASYNC_CLOSE_ACK");
            }
            int GetOpenPositions(const string sym, const ulong magic_base, const bool filter_magic,
                                 MqlArray<PositionInfo> &out) override {
                if (close_calls > 0) {
                    poll_calls++;
                    if (poll_calls == 1 && !g_env().positions.empty())
                        g_env().positions[0].volume = 0.50; // partial fill leg 1
                    else if (poll_calls >= 3)
                        g_env().positions.clear();          // leg 2 settled to 0
                }
                return CPlatformAdapterDecorator::GetOpenPositions(sym, magic_base, filter_magic, out);
            }
            ulong GetTickCountMs() override { return fake_ms; }
            void SleepMs(const uint ms) override { fake_ms += ms; }
        };
        IPlatformAdapter *orig98 = g_platform_adapter;
        CAsyncCloseAdp98 ac98; ac98.SetInner(orig98);
        Platform_SetAdapter(GetPointer(ac98));
        RetInfo cr98 = Exec_ClosePosition(9801, "EURUSD");
        Platform_SetAdapter(orig98);
        bool async_close_ok = (cr98.code == RC_OK && ac98.close_calls == 1 && ac98.poll_calls == 3 &&
                               ac98.fake_ms == 1100); // 2 sleeps x 50ms fixed step (not 10ms backoff)

        // Part B: Exec_RestoreDeferredBrackets validates/dedups/caps at 64.
        const double qnan98 = std::numeric_limits<double>::quiet_NaN();
        MqlArray<DeferredBracket> in98;
        auto push_def = [&](ulong tk, string sym, double dsl, double dtp, double sl0, double tp0) {
            DeferredBracket d; d.Reset();
            d.ticket = tk; d.symbol = sym; d.desired_sl = dsl; d.desired_tp = dtp;
            d.sl_at_defer = sl0; d.tp_at_defer = tp0;
            int sz = ArraySize(in98); ArrayResize(in98, sz + 1); in98[sz] = d;
        };
        push_def(1, "", 1.09, 1.11, 0.0, 0.0);         // invalid: empty symbol
        push_def(2, "EURUSD", qnan98, 1.11, 0.0, 0.0); // invalid: NaN sl
        push_def(3, "EURUSD", 1.09, -1.0, 0.0, 0.0);   // invalid: negative tp
        push_def(4, "EURUSD", 0.0, 0.0, 0.0, 0.0);     // invalid: neither sl nor tp
        push_def(0, "EURUSD", 1.09, 1.11, 0.0, 0.0);   // valid unresolved #1
        push_def(0, "EURUSD", 1.08, 1.12, 0.0, 0.0);   // duplicate unresolved -> skipped
        {
            DeferredBracket bad_fail; bad_fail.Reset();
            bad_fail.ticket = 99; bad_fail.symbol = "EURUSD"; bad_fail.desired_sl = 1.09; bad_fail.failures = -1;
            int sz = ArraySize(in98); ArrayResize(in98, sz + 1); in98[sz] = bad_fail;
        }
        push_def(100, "EURUSD", 1.09, 1.11, 0.0, 0.0); // valid #2
        push_def(100, "EURUSD", 1.08, 1.12, 0.0, 0.0); // duplicate ticket 100 -> skipped
        for (int k = 101; k < 170; ++k)
            push_def((ulong)k, "EURUSD", 1.09, 1.11, 0.0, 0.0); // total 71 valid, capped at 64
        Exec_RestoreDeferredBrackets(in98);
        MqlArray<DeferredBracket> out98;
        int restored_n = Exec_GetDeferredBrackets(out98);
        bool def_restore_ok = (restored_n == 64 && out98[0].ticket == 0 && out98[1].ticket == 0 &&
                               out98[2].ticket == 100 && MathAbs(out98[2].desired_sl - 1.08) < 1e-9 &&
                               out98[63].ticket == 161);

        // Part C: Netting partial reduction & scale-in preserves SL/TP + unknown_outcome persists unresolved bracket.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().sim_netting = true;
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecPolicy ep98c; ep98c.Reset(); ep98c.max_retries = 0; ep98c.fill_poll_ms = 0; ep98c.max_spread_pts = 10.0; ep98c.distance_unit = DU_Ticks;
        Exec_SetPolicy(ep98c);

        // Open 2-ctr LONG with SL=4990, TP=5020, then send 1-ctr opposite SELL (netting partial reduction) with sl=0 -> remaining 1-ctr LONG preserves SL=4990, TP=5020!
        MockPos np98; np98.ticket = 9810; np98.position_id = 9810; np98.symbol = "MES";
        np98.type = POSITION_TYPE_BUY; np98.volume = 2.0; np98.open_price = 5000.00; np98.sl = 4990.00; np98.tp = 5020.00; np98.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(np98);
        ExecRequest red98; red98.Reset();
        red98.sig.symbol = "MES"; red98.sig.side = ES_Short; red98.sig.order_kind = OK_Market;
        red98.lots = 1.0; red98.sl = 5015.00; red98.tp = 4980.00; red98.magic = TSB_MAGIC_BASE + 1;
        ExecReport r_red98 = Exec_PlaceEntry(ep98c, red98);
        bool net_red_ok = (r_red98.ret.code == RC_OK && g_env().positions.size() == 1 &&
                           MathAbs(g_env().positions[0].volume - 1.0) < 1e-6 &&
                           MathAbs(g_env().positions[0].sl - 4990.00) < 1e-6 &&
                           MathAbs(g_env().positions[0].tp - 5020.00) < 1e-6);

        // Unresolved TIMEOUT persists unverified bracket intent via Exec_MarkUnverifiedBracket.
        g_env().positions.clear(); Exec_ClearCache();
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        ExecRequest to98; to98.Reset();
        to98.sig.symbol = "MES"; to98.sig.side = ES_Long; to98.sig.order_kind = OK_Market;
        to98.lots = 1.0; to98.sl = 4990.00; to98.tp = 5020.00; to98.magic = TSB_MAGIC_BASE + 1;
        ExecReport r_to98 = Exec_PlaceEntry(ep98c, to98);
        MqlArray<DeferredBracket> udefs98;
        int n_udefs98 = Exec_GetDeferredBrackets(udefs98);
        bool unk_def_ok = (r_to98.unknown_outcome && n_udefs98 == 1 && MathAbs(udefs98[0].desired_sl - 4990.00) < 1e-6);

        ECheck(async_close_ok, "E2E-98a: async close partial-decrease poll waits for full settlement");
        ECheck(def_restore_ok, "E2E-98b: Exec_RestoreDeferredBrackets keep-last dedup, multi-unresolved & 64-cap");
        ECheck(net_red_ok && unk_def_ok, "E2E-98c: netting partial-reduction preserves SL/TP & unknown_outcome persists unresolved bracket");
    }

    // 99. Round 5 P2: AdapterMT5 TF_INVALID/CheckMargin/SendOrder guards, State_UpdateAccount(NaN),
    //     Risk max_margin_usage_pct>100 & NaN override, and EMACross crossed-quote rejection.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        const double qnan99 = std::numeric_limits<double>::quiet_NaN();

        // AdapterMT5 TF_INVALID guards
        MqlArray<Bar> b99;
        bool tf_inv_ok = (Platform_CopyBars("EURUSD", TF_INVALID, 10, b99) == 0 &&
                          Platform_GetBarTime("EURUSD", TF_INVALID, 0) == 0 &&
                          Platform_GetBarsSince("EURUSD", TF_INVALID, 1735689600, 1735693200) == -1);

        // AdapterMT5 CheckMargin & SendOrder guards
        double mreq99a = 123.0, mreq99b = 123.0;
        bool cm_nan_ok = (!Platform_CheckMargin("EURUSD", ES_Long, qnan99, 1.10, mreq99a) && mreq99a == 0.0 &&
                          !Platform_CheckMargin("EURUSD", ES_Long, 0.1, qnan99, mreq99b) && mreq99b == 0.0);
        SendRequest sr99; SendResult sres99;
        sr99.Reset(); sres99.Reset(); sr99.symbol = ""; sr99.side = ES_Long; sr99.volume = 0.1;
        bool so_sym_ok = (Platform_SendOrder(sr99, sres99).code == RC_FATAL && sres99.ret.msg == "INVALID_REQUEST");
        sr99.Reset(); sres99.Reset(); sr99.symbol = "EURUSD"; sr99.side = ES_Long; sr99.volume = qnan99;
        bool so_vol_ok = (Platform_SendOrder(sr99, sres99).code == RC_FATAL && sres99.ret.msg == "INVALID_REQUEST");
        sr99.Reset(); sres99.Reset(); sr99.symbol = "EURUSD"; sr99.side = ES_Long; sr99.kind = OK_Limit; sr99.volume = 0.1; sr99.price = 0.0;
        bool so_px_ok  = (Platform_SendOrder(sr99, sres99).code == RC_FATAL && sres99.ret.msg == "INVALID_PRICE");

        // State_UpdateAccount(NaN) must not corrupt equity/DD telemetry or last_update_time
        StateConfig sc99; sc99.Reset(); State_Init(sc99);
        State_UpdateAccount(10000.0, 1735689600);
        State_UpdateAccount(qnan99, 1735689660);
        Telemetry t99 = g_state_telemetry;
        bool state_nan_ok = (MathAbs(t99.day_start_equity - 10000.0) < 1e-6 &&
                             MathAbs(t99.peak_equity - 10000.0) < 1e-6 &&
                             MathAbs(t99.current_equity - 10000.0) < 1e-6 &&
                             MathAbs(t99.daily_dd_pct) < 1e-6 && MathAbs(t99.total_dd_pct) < 1e-6 &&
                             t99.health_mask == 0 && t99.last_update_time == 1735689600 && !t99.kill_active);

        // Risk_BuildOrder & Risk_BuildIntents reject max_margin_usage_pct > 100 and NaN margin_budget_override
        RiskContext rc99; rc99.Reset(); rc99.equity = 10000.0; rc99.margin_free = 10000.0;
        rc99.risk_per_trade = 1.0; rc99.max_margin_usage_pct = 150.0;
        EntrySignal sig99; sig99.Reset(); sig99.symbol = "EURUSD"; sig99.side = ES_Long;
        sig99.entry_price = 1.10010; sig99.sl_price = 1.09910; sig99.tp_price = 1.10210; sig99.strength_0_100 = 80;
        double mu99 = 99.0;
        SizingDecision d99a = Risk_BuildOrder(rc99, sig99, mu99);
        MqlArray<EntrySignal> sigs99(1); sigs99[0] = sig99;
        MqlArray<OrderIntent> ints99;
        int n_int99 = Risk_BuildIntents(rc99, sigs99, TSB_MAGIC_BASE, ints99);
        rc99.max_margin_usage_pct = 50.0; mu99 = 99.0;
        SizingDecision d99b = Risk_BuildOrder(rc99, sig99, mu99, qnan99);
        bool risk_m_ok = (d99a.ret.code == RC_SKIPPED && d99a.ret.msg == "RISK_NON_FINITE" &&
                          d99a.lots == 0.0 && d99a.risk_amount == 0.0 && n_int99 == 0 &&
                          d99b.ret.code == RC_SKIPPED && d99b.ret.msg == "RISK_NON_FINITE" &&
                          d99b.lots == 0.0 && d99b.risk_amount == 0.0 && mu99 == 0.0);

        // EMACross crossed quote (ask < bid) rejected without consuming once_per_bar
        datetime bt99 = 1735689600;
        SetCrossBars(bt99, true);
        MqlArray<Bar> bars99; Platform_CopyBars("EURUSD", TF_H1, 100, bars99);
        SymbolMeta meta99; Market_GetCachedMeta("EURUSD", bt99, meta99);
        CEntryEMACross ema99; EMACrossConfig ec99; ec99.Reset(); ec99.fast_ema = 5; ec99.slow_ema = 12; ec99.atr_period = 5; ec99.once_per_bar = true;
        ema99.Configure(ec99);
        MarketSnapshot m_cross99; m_cross99.Reset(); m_cross99.data_valid = true;
        m_cross99.bid = 1.10020; m_cross99.ask = 1.10000; m_cross99.meta = meta99; // crossed: ask < bid
        EntrySignal es99;
        bool rej_cross99 = !ema99.Evaluate("EURUSD", TF_H1, m_cross99, bars99, es99);
        MarketSnapshot m_good99 = m_cross99; m_good99.bid = 1.10000; m_good99.ask = 1.10010;
        bool ok_after99  = ema99.Evaluate("EURUSD", TF_H1, m_good99, bars99, es99) && es99.side == ES_Long;

        ECheck(tf_inv_ok, "E2E-99a: AdapterMT5 rejects TF_INVALID in bar queries");
        ECheck(cm_nan_ok && so_sym_ok && so_vol_ok && so_px_ok, "E2E-99b: AdapterMT5 CheckMargin & SendOrder reject NaN/empty/zero-price");
        ECheck(state_nan_ok, "E2E-99c: State_UpdateAccount ignores NaN equity without corrupting telemetry");
        ECheck(risk_m_ok, "E2E-99d: Risk rejects max_margin_usage_pct>100 and NaN margin_budget_override");
        ECheck(rej_cross99 && ok_after99, "E2E-99e: EMACross rejects crossed quote without consuming once_per_bar");
    }

    // 100. Round 6 Execution & PM hardening:
    //   a) Exec_ClosePosition returns RC_RETRYABLE/CLOSE_DISCONNECTED when disconnected (never false-flat RC_OK)
    //   b) Exec_MarkBracketDeferred preserves failures/last_rearm_time on scale-in; Restore rejects failures>1000
    //   c) PM_RearmBrackets refuses to clear TP-surpassed naked pos (pos.sl<=0); Exec_AttachOrModify rejects sl<=0&&tp<=0
    //   d) PM_RearmBrackets counts persistent SL-only RC_SKIPPED toward failure fuse
    {
        // 100a
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        PlatformMT5_Bind();
        MockPos mp100; mp100.ticket = 10001; mp100.position_id = 10001; mp100.symbol = "EURUSD";
        mp100.type = POSITION_TYPE_BUY; mp100.volume = 1.0; mp100.open_price = 1.10000; mp100.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp100);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep100; ep100.Reset(); ep100.max_retries = 0; ep100.fill_poll_ms = 200;
        Exec_SetPolicy(ep100);
        struct CDiscCloseAdp100 : public CPlatformAdapterDecorator {
            bool IsConnected() override { return false; }
            RetInfo ClosePosition(const ulong, const int) override { return RetOk("SENT"); }
        };
        IPlatformAdapter *raw100 = g_platform_adapter;
        CDiscCloseAdp100 disc100; disc100.SetInner(raw100);
        Platform_SetAdapter(GetPointer(disc100));
        RetInfo rc100a = Exec_ClosePosition(10001, "EURUSD", 10);
        Platform_SetAdapter(raw100);
        ECheck(rc100a.code == RC_RETRYABLE && rc100a.msg == "CLOSE_DISCONNECTED",
               "E2E-100a: Exec_ClosePosition never treats disconnected empty read as flat RC_OK");

        // 100b
        Exec_ClearCache();
        MqlArray<DeferredBracket> in100; in100.resize(2);
        in100[0].Reset(); in100[0].ticket = 10010; in100[0].symbol = "EURUSD"; in100[0].desired_sl = 1.0900; in100[0].failures = 2; in100[0].last_rearm_time = 1735689600;
        in100[1].Reset(); in100[1].ticket = 10011; in100[1].symbol = "EURUSD"; in100[1].desired_sl = 1.0900; in100[1].failures = 5000; // >1000 rejected
        Exec_RestoreDeferredBrackets(in100);
        Exec_MarkBracketDeferred(10010, "EURUSD", 1.0920, 1.1100, 0.0, 0.0); // scale-in update
        MqlArray<DeferredBracket> out100;
        int n100 = Exec_GetDeferredBrackets(out100);
        ECheck(n100 == 1 && out100[0].ticket == 10010 && MathAbs(out100[0].desired_sl - 1.0920) < 1e-9 &&
               out100[0].failures == 2 && out100[0].last_rearm_time == 1735689600,
               "E2E-100b: Exec_MarkBracketDeferred preserves failure budget & Restore rejects failures>1000");

        // 100c
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5015.00; g_env().ask = 5015.25;
        MockPos p_naked; p_naked.ticket = 10020; p_naked.position_id = 10020; p_naked.symbol = "MES";
        p_naked.type = POSITION_TYPE_BUY; p_naked.volume = 1.0; p_naked.open_price = 5000.00; p_naked.sl = 0.0; p_naked.tp = 0.0; p_naked.magic = 900001;
        g_env().positions.push_back(p_naked);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10020, "MES", 0.0, 5010.00, 0.0, 0.0);
        ReconcileReport rr100; Exec_Reconcile(rr100);
        MarketSnapshot m100; Market_Snapshot("MES", m100, g_env().server_time + 10);
        bool em100 = false; PositionInfo pos100 = g_oms_positions[0];
        PM_RearmBrackets(pos100, m100, g_env().server_time + 10, 1, 0, em100);
        RetInfo no_sltp = Exec_AttachOrModify(10020, "MES", 0.0, 0.0);
        ECheck(em100 && g_env().positions.empty() && no_sltp.code == RC_FATAL && no_sltp.msg == "INVALID_BRACKET_PRICE",
               "E2E-100c: TP-surpassed naked pos triggers close & Exec_AttachOrModify rejects sl<=0&&tp<=0");

        // 100d
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().stop_level_pts = 0;
        MockPos p_sk; p_sk.ticket = 10030; p_sk.position_id = 10030; p_sk.symbol = "EURUSD";
        p_sk.type = POSITION_TYPE_BUY; p_sk.volume = 0.1; p_sk.open_price = 1.10000; p_sk.sl = 0.0; p_sk.tp = 0.0; p_sk.magic = 900001;
        g_env().positions.push_back(p_sk);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10030, "EURUSD", 1.09500, 1.10001, 0.0, 0.0); // TP inside StopLevel? no, set StopLevel=50 so TP fails StopLevel while SL is valid
        g_env().stop_level_pts = 50;
        Exec_Reconcile(rr100);
        struct CSkipModAdp100 : public CPlatformAdapterDecorator {
            RetInfo ModifyPosition(const ulong, const double, const double) override { RetInfo r; r.Reset(); r.code = RC_SKIPPED; r.msg = "BROKER_CUSTOM_SKIP"; return r; }
        };
        PlatformMT5_Bind();
        IPlatformAdapter *raw100d = g_platform_adapter;
        CSkipModAdp100 skip100; skip100.SetInner(raw100d);
        Platform_SetAdapter(GetPointer(skip100));
        MarketSnapshot m100d; Market_Snapshot("EURUSD", m100d, g_env().server_time + 10);
        bool em100d = false; PositionInfo pos100d = g_oms_positions[0];
        PM_RearmBrackets(pos100d, m100d, g_env().server_time + 10, 2, 0, em100d);
        MqlArray<DeferredBracket> def100d; Exec_GetDeferredBrackets(def100d);
        Platform_SetAdapter(raw100d);
        ECheck(ArraySize(def100d) == 1 && def100d[0].failures == 1,
               "E2E-100d: PM_RearmBrackets counts persistent SL-only RC_SKIPPED toward failure fuse");
    }

    // 101. Round 6 Kernel / Market / Risk / Portfolio / StateIO hardening:
    //   a) Split session fail-open: IsSessionOpen fail -> broker_session_open=true (exits ok) & broker_session_known=false (entries blocked)
    //   b) Risk rejects negative margin_budget_override != -1 & zero-margin glitch; Portfolio rejects sl_price<=0 under open-risk cap
    //   c) Kernel_SaveStateImpl engages 10s throttle even when server_time == 0
    {
        // 101a
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().server_time += 120;
        MarketSnapshot ms101;
        { CFaultAdapterDecorator badses101; badses101.fail_session = true; CScopedAdapter sc101a(badses101);
          Market_Snapshot("EURUSD", ms101, g_env().server_time + 60); }
        ECheck(ms101.data_valid && ms101.broker_session_open && !ms101.broker_session_known,
               "E2E-101a: IsSessionOpen failure keeps exits open (broker_session_open) while marking broker_session_known=false");

        // 101b
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        RiskContext rc101; rc101.Reset(); rc101.equity = 10000.0; rc101.margin_free = 10000.0;
        rc101.risk_per_trade = 1.0; rc101.max_margin_usage_pct = 50.0;
        EntrySignal sig101; sig101.Reset(); sig101.symbol = "EURUSD"; sig101.side = ES_Long;
        sig101.entry_price = 1.10010; sig101.sl_price = 1.09910; sig101.tp_price = 1.10210; sig101.strength_0_100 = 80;
        double mu101 = 0.0;
        SizingDecision d_neg = Risk_BuildOrder(rc101, sig101, mu101, -5.0);
        SizingDecision d_zm;
        { CFaultAdapterDecorator zm101; zm101.force_zero_margin = true; CScopedAdapter sc101b(zm101);
          d_zm = Risk_BuildOrder(rc101, sig101, mu101, -1.0); }

        PortfolioState ps101; ps101.Reset(); ps101.account_equity = 10000.0; ps101.max_total_open_risk_pct = 2.0; ps101.max_concurrent = 5;
        MqlArray<PositionInfo> ex101; MqlArray<OrderInfo> pd101; MqlArray<OrderIntent> ints101(1); MqlArray<OrderIntent> app101;
        ints101[0].Reset(); ints101[0].sig.symbol = "EURUSD"; ints101[0].sig.side = ES_Long; ints101[0].sig.strength_0_100 = 80;
        ints101[0].sizing.ret = RetOk("OK"); ints101[0].sizing.lots = 0.1; ints101[0].sizing.sl_price = 0.0; ints101[0].sizing.risk_amount = 0.0;
        int n_unprot = Portfolio_SelectIntents(ints101, ps101, ex101, pd101, app101);
        ECheck(d_neg.ret.code == RC_SKIPPED && d_neg.ret.msg == "RISK_NON_FINITE" &&
               d_zm.ret.code == RC_RETRYABLE && d_zm.ret.msg == "MARGIN_INVALID" && n_unprot == 0,
               "E2E-101b: Risk rejects neg override & zero-margin glitch; Portfolio rejects sl_price<=0 under open-risk cap");

        // 101c
        ResetEnv("EURUSD");
        CMemStateStore fs101; fs101.allow_save = false;
        IStateStore *orig_st101 = g_state_store;
        StateStore_Set(GetPointer(fs101));
        Kernel_ResetStateSaveCache();
        g_env().server_time = 0; // clock unavailable -> must use tick-ms fallback
        g_env().tick_ms = 50000;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0);
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // same tick_ms -> throttled
        g_env().tick_ms = 61000; // +11s -> allowed
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0);
        StateStore_Set(orig_st101);
        ECheck(fs101.save_calls == 2, "E2E-101c: Kernel_SaveStateImpl throttles retries even when server_time==0");
    }

    // 102. MT5 SendOrder bracket/type guards + PM trailing/rearm Bucket A regressions (mkt.last band, TP-freeze bypass, non-widening SL, profit-lock manual SL).
    {
        // 102a
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        const double qnan102 = std::numeric_limits<double>::quiet_NaN();
        SendRequest sr; SendResult sres;
        sr.Reset(); sres.Reset(); sr.symbol = "EURUSD"; sr.side = ES_Long; sr.kind = OK_StopLimit; sr.volume = 0.1; sr.price = 1.10;
        bool sl_type_rej = (Platform_SendOrder(sr, sres).code == RC_FATAL && sres.ret.msg == "UNSUPPORTED_ORDER_TYPE");
        sr.Reset(); sres.Reset(); sr.symbol = "EURUSD"; sr.side = ES_Long; sr.kind = OK_Market; sr.volume = 0.1; sr.sl = qnan102;
        bool sl_nan_rej  = (Platform_SendOrder(sr, sres).code == RC_FATAL && sres.ret.msg == "INVALID_BRACKET_PRICE");
        sr.Reset(); sres.Reset(); sr.symbol = "EURUSD"; sr.side = ES_Long; sr.kind = OK_Market; sr.volume = 0.1; sr.tp = -1.0;
        bool tp_neg_rej  = (Platform_SendOrder(sr, sres).code == RC_FATAL && sres.ret.msg == "INVALID_BRACKET_PRICE");
        ECheck(sl_type_rej && sl_nan_rej && tp_neg_rej,
               "E2E-102a: AdapterMT5::SendOrder rejects OK_StopLimit and NaN/negative sl/tp");

        // 102b: PM_ComputeNextSL mkt.last sanity band + SL-only trail bypassing TP freeze + non-widening rearm + profit-lock manual SL.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        MarketSnapshot m102; m102.Reset();
        m102.symbol = "MES"; m102.data_valid = true; m102.broker_session_known = true; m102.broker_session_open = true;
        m102.meta.symbol = "MES"; m102.meta.digits = 2; m102.meta.point = 0.01; m102.meta.tick_size = 0.25;
        m102.meta.stop_level_pts = 0; m102.meta.freeze_level_pts = 200; // 2.00 freeze distance
        m102.bid = 5010.00; m102.ask = 5010.25;
        m102.last = 5200.00; // corrupted outlier last print outside sanity band!
        PositionInfo p102; p102.Reset();
        p102.ticket = 10201; p102.position_id = 10201; p102.symbol = "MES"; p102.is_long = true;
        p102.open_price = 5000.00; p102.sl = 4990.00;
        p102.tp = 5010.50; // within 2.00 TP freeze level! SL is 20.00 away (not frozen)
        PMPositionTrack trk102; trk102.Reset(); trk102.ticket = 10201; trk102.initial_risk_dist = 10.00;
        PMTrailConfig tcfg102; tcfg102.Reset();
        tcfg102.mode = PM_TRAIL_FIXED; tcfg102.trigger_price_mode = TPM_LastOrBidAsk;
        tcfg102.distance_unit = DU_Ticks; tcfg102.fixed_pts = 20.0; // 5.00 dist -> from bid=5010 => 5005.00 (NOT 5195.00!)
        tcfg102.be_trigger_r = 0.0; tcfg102.min_move_pts = 1.0;
        PMTrailDecision dec102 = PM_ComputeNextSL(p102, m102, 0.0, tcfg102, trk102, 1735689700);
        bool last_band_and_tp_freeze_ok = (dec102.should_modify && MathAbs(dec102.new_sl - 5005.00) < 1e-6);

        // Non-widening SL in PM_RearmBrackets: pos.sl=5002.00 (already tighter) vs desired_sl=4990.00 -> keeps 5002.00!
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5010.00; g_env().ask = 5010.25;
        MockPos mp102; mp102.ticket = 10202; mp102.position_id = 10202; mp102.symbol = "MES";
        mp102.type = POSITION_TYPE_BUY; mp102.volume = 1.0; mp102.open_price = 5000.00; mp102.sl = 5002.00; mp102.tp = 0.0; mp102.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp102);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10202, "MES", 4990.00, 5025.00, 5002.00, 0.0);
        ReconcileReport rr102; Exec_Reconcile(rr102);
        MarketSnapshot m102b; Market_Snapshot("MES", m102b, g_env().server_time + 10);
        bool em102 = false; PositionInfo pos102b = g_oms_positions[0];
        RetInfo rm102 = PM_RearmBrackets(pos102b, m102b, g_env().server_time + 10, 3, 0, em102);
        bool non_widen_ok = (rm102.code == RC_OK && MathAbs(g_env().positions[0].sl - 5002.00) < 1e-6 &&
                             MathAbs(g_env().positions[0].tp - 5025.00) < 1e-6);

        // Profit-locked manual SL (> open_price on long) satisfies deferred bracket (no V463-19 regression!).
        bool profit_lock_ok = Exec_IsBracketSatisfied(5005.00, 5025.00, 4990.00, 5025.00, 0.0, 0.0);

        ECheck(last_band_and_tp_freeze_ok && non_widen_ok && profit_lock_ok,
               "E2E-102b: mkt.last sanity band, SL trail bypasses TP freeze, non-widening rearm & profit-lock manual SL");
    }

    // 103. Main.mq5 ValidateInputs upper bounds, magic overflow, filter magic_base>0 & invalid entry cutoff guard.
    {
        ResetEnv("EURUSD");
        bool ok_base   = ValidateInputs();
        bool rej_timer = CheckInvalidInput(INP_KernelTimerMs, 120000);
        bool rej_ret   = CheckInvalidInput(INP_ExecMaxRetries, 50);
        bool rej_str   = CheckInvalidInput(INP_EntryStrengthThreshold, 150);
        bool rej_mb    = CheckInvalidInput(INP_KernelMagicBase, (ulong)ULONG_MAX);
        bool saved_filt = INP_KernelFilterMagic;
        INP_KernelFilterMagic = true;
        bool rej_filt_m0 = CheckInvalidInput(INP_KernelMagicBase, (ulong)0);
        INP_KernelFilterMagic = saved_filt;
        // Cutoff inside daily break must be rejected by ValidateInputs via Market_IsCutoffConfigValid.
        INP_MarketUseDailyBreak = true; INP_MarketBreakStart = "16:00"; INP_MarketBreakEnd = "17:00";
        INP_MarketUseEntryCutoff = true; INP_MarketEntryCutoff = "16:30";
        bool rej_bad_cut = !ValidateInputs();
        INP_MarketUseEntryCutoff = false; INP_MarketUseDailyBreak = false;
        ECheck(ok_base && rej_timer && rej_ret && rej_str && rej_mb && rej_filt_m0 && rej_bad_cut && ValidateInputs(),
               "E2E-103: ValidateInputs enforces upper bounds, magic overflow, filter magic_base>0 & Market_IsCutoffConfigValid");
    }

    // 104. Checked read sentinel (-1): connected broker read failure never causes false-flat in Reconcile or ClosePosition.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        MockPos mp104; mp104.ticket = 10401; mp104.position_id = 10401; mp104.symbol = "EURUSD";
        mp104.type = POSITION_TYPE_BUY; mp104.volume = 0.2; mp104.open_price = 1.10000; mp104.sl = 1.09500; mp104.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp104);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport r104_ok;
        bool init_ok104 = Exec_Reconcile(r104_ok);

        ReconcileReport r104_fail; bool rec_fail104 = false, cache_kept104 = false; RetInfo cl104;
        { CFaultAdapterDecorator bad104; bad104.fail_pos_read = true; bad104.force_connected = true; bad104.force_close_ok = true;
          CScopedAdapter sc104(bad104);
          rec_fail104 = !Exec_Reconcile(r104_fail);
          cache_kept104 = (Exec_PositionCount("EURUSD") == 1 && r104_fail.notes == "BROKER_READ_FAILED_CACHE_PRESERVED");
          cl104 = Exec_ClosePosition(10401, "EURUSD", 10); }
        ECheck(init_ok104 && rec_fail104 && cache_kept104 && cl104.code == RC_RETRYABLE,
               "E2E-104: connected -1 read sentinel preserves OMS cache and blocks false-flat close");
    }

    // 105. Account-scoped state keys, legacy key migration & cleanup, and HF_StateSaveFailed entry gate.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        g_env().account_server = "Broker-Live"; g_env().account_login = 777001;
        CMemStateStore st105; StateStore_Set(&st105);

        // Save under legacy 2-arg key -> Kernel_Init loads from legacy, migrates to scoped key, removes legacy key.
        StateConfig sc105; sc105.Reset();
        State_Init(sc105, 10000.0, g_env().server_time);
        State_UpdateAccount(12500.0, g_env().server_time + 10);
        Telemetry st_tmp; State_Get(st_tmp);
        string core105 = Kernel_BuildStateCorePayload(st_tmp, 0, 0);
        string body105 = core105 + StringFormat("PEAK_EQ=%.6f\n", st_tmp.peak_equity);
        string legacy_key = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE);
        string scoped_key = Kernel_StateKey("EURUSD", TSB_MAGIC_BASE);
        st105.kv[legacy_key] = body105 + StringFormat("CRC=%u\nEND=1\n", Kernel_StateFNV1a(body105));

        KernelConfig kc105; kc105.Reset();
        kc105.symbol = "EURUSD"; kc105.timeframe = TF_H1; kc105.persist_state = true;
        Kernel_Init(kc105);
        bool migrated_ok = (scoped_key != legacy_key &&
                            MathAbs(State_PeakEquity() - 12500.0) < 1e-6 &&
                            st105.kv.count(scoped_key) == 1 &&
                            st105.kv.count(legacy_key) == 0);

        // Save failure sets HF_StateSaveFailed and blocks new entries; subsequent save clears it.
        st105.allow_save = false;
        Kernel_SaveState(true);
        bool save_fail_flag = State_HasHealth((uint)HF_StateSaveFailed);
        st105.allow_save = true;
        Kernel_SaveState(true);
        bool save_rec_flag = !State_HasHealth((uint)HF_StateSaveFailed);
        Kernel_Deinit(0);
        StateStore_Clear();

        ECheck(migrated_ok && save_fail_flag && save_rec_flag,
               "E2E-105: account-scoped state key migration removes legacy key & HF_StateSaveFailed sets/clears cleanly");
    }

    // 106. Execution/PM/Portfolio: immediate naked TP-surpassed close, single-leg norm-to-zero guard, disconnected forced exit, Portfolio zero-risk/wrong-side/NaN-pending SL.
    {
        // Immediate naked TP-surpassed close with max_retries=5 (must close on 1st call, not wait 5 intervals)
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5015.00; g_env().ask = 5015.25;
        MockPos p106; p106.ticket = 10601; p106.position_id = 10601; p106.symbol = "MES";
        p106.type = POSITION_TYPE_BUY; p106.volume = 1.0; p106.open_price = 5000.00; p106.sl = 0.0; p106.tp = 0.0; p106.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(p106);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10601, "MES", 0.0, 5010.00, 0.0, 0.0);
        ReconcileReport rr106; Exec_Reconcile(rr106);
        MarketSnapshot m106; Market_Snapshot("MES", m106, g_env().server_time + 10);
        bool em106 = false; PositionInfo pos106 = g_oms_positions[0];
        PM_RearmBrackets(pos106, m106, g_env().server_time + 10, 5, 60, em106);
        bool immediate_naked_close = (em106 && g_env().positions.empty());

        // Single-leg normalize-to-zero rejected (sl=0.01 rounds to 0.0 on tick_size=0.25)
        RetInfo leg_strip = Exec_AttachOrModify(10601, "MES", 0.01, 5020.00);
        bool rej_leg_strip = (leg_strip.code == RC_FATAL && leg_strip.msg == "INVALID_BRACKET_PRICE");

        // Disconnected PM_ExecuteForcedExit returns RC_RETRYABLE (never false RC_OK)
        g_env().connected = 0;
        RetInfo disc_fx = PM_ExecuteForcedExit("MES", XR_Kill, "TEST_DISC");
        g_env().connected = 1;
        bool rej_disc_fx = (disc_fx.code == RC_RETRYABLE && disc_fx.msg == "FORCED_EXIT_DISCONNECTED");

        // Portfolio rejects zero-risk intent, wrong-side SL, and NaN pending SL under risk_cap_on
        PortfolioState ps106; ps106.Reset(); ps106.account_equity = 10000.0; ps106.max_total_open_risk_pct = 2.0; ps106.max_concurrent = 5;
        MqlArray<PositionInfo> ex106; MqlArray<OrderInfo> pd106; MqlArray<OrderIntent> ints106(2); MqlArray<OrderIntent> app106;
        ints106[0].Reset(); ints106[0].sig.symbol = "EURUSD"; ints106[0].sig.side = ES_Long; ints106[0].sig.entry_price = 1.1000; ints106[0].sig.strength_0_100 = 80;
        ints106[0].sizing.ret = RetOk("OK"); ints106[0].sizing.lots = 0.1; ints106[0].sizing.sl_price = 1.0950; ints106[0].sizing.risk_amount = 0.0; // zero risk
        ints106[1].Reset(); ints106[1].sig.symbol = "EURUSD"; ints106[1].sig.side = ES_Long; ints106[1].sig.entry_price = 1.1000; ints106[1].sig.strength_0_100 = 80;
        ints106[1].sizing.ret = RetOk("OK"); ints106[1].sizing.lots = 0.1; ints106[1].sizing.sl_price = 1.1050; ints106[1].sizing.risk_amount = 50.0; // wrong-side SL
        int n_bad_int = Portfolio_SelectIntents(ints106, ps106, ex106, pd106, app106);

        MqlArray<OrderInfo> pd_nan(1); pd_nan[0].Reset(); pd_nan[0].symbol = "EURUSD"; pd_nan[0].sl = std::numeric_limits<double>::quiet_NaN();
        ints106[0].sizing.risk_amount = 50.0;
        int n_nan_pd = Portfolio_SelectIntents(ints106, ps106, ex106, pd_nan, app106);

        ECheck(immediate_naked_close && rej_leg_strip && rej_disc_fx && n_bad_int == 0 && n_nan_pd == 0,
               "E2E-106: immediate naked TP close, single-leg norm guard, disconnected forced exit, & Portfolio SL/risk cap");
    }

    // 107. Kernel/Adapter: ClearKill enforces corrupt quarantine unless clear_quarantine=true, clock==0 unknown session, NaN market price rejection.
    {
        ResetEnv("EURUSD");
        g_env().is_tester = 0;
        CMemStateStore st107; StateStore_Set(&st107);
        string skey107 = Kernel_StateKey("EURUSD", TSB_MAGIC_BASE);
        string bad107 = "VER=1\nPEAK_EQ=15000.000000\nCRC=99999\nEND=1\n";
        st107.kv[skey107] = bad107;
        KernelConfig kc107; kc107.Reset(); kc107.symbol = "EURUSD"; kc107.timeframe = TF_H1; kc107.persist_state = true;
        Kernel_Init(kc107);
        Kernel_ClearKill("PLAIN_CLEAR"); // default clear_quarantine=false -> MUST stay killed and preserve corrupt file!
        bool kept_on_plain = (st107.kv[skey107] == bad107 && State_IsKillActive());
        Kernel_ClearKill("ACK_CLEAR", true); // explicit clear_quarantine=true -> clears kill and overwrites with clean state
        bool cleared_on_ack = (st107.kv[skey107] != bad107 && !State_IsKillActive());
        Kernel_Deinit(0);
        StateStore_Clear();

        PlatformMT5_Bind();
        g_env().server_time = 0;
        bool s_open107 = true;
        bool s_known107 = Platform_IsSessionOpen("EURUSD", s_open107);
        bool clock0_unknown = (!s_known107 && !s_open107);

        SendRequest sr107; SendResult res107;
        sr107.Reset(); res107.Reset(); sr107.symbol = "EURUSD"; sr107.side = ES_Long; sr107.kind = OK_Market; sr107.volume = 0.1;
        sr107.price = std::numeric_limits<double>::quiet_NaN();
        bool mkt_nan_rej = (Platform_SendOrder(sr107, res107).code == RC_FATAL && res107.ret.msg == "INVALID_PRICE");

        ECheck(kept_on_plain && cleared_on_ack && clock0_unknown && mkt_nan_rej,
               "E2E-107: ClearKill enforces corrupt quarantine, clock==0 unknown session & NaN market price rejection");
    }

    // 108. Fail-closed read guards: Exec_PlaceEntry PRE_POS_READ_FAILED, PM_RearmBrackets failed-reconcile, & PM_ExecuteForcedExit best-effort flatten on reconcile warn.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy pol108; pol108.Reset();

        IPlatformAdapter *raw108 = g_platform_adapter;
        CFaultAdapterDecorator bad108; bad108.fail_pos_read = true; bad108.force_connected = true; bad108.SetInner(raw108);
        Platform_SetAdapter(GetPointer(bad108));

        // (a) Exec_PlaceEntry must return RC_RETRYABLE (PRE_POS_READ_FAILED) when pre-send GetOpenPositions returns -1.
        ExecRequest er108; er108.Reset();
        er108.sig.symbol = "EURUSD"; er108.sig.side = ES_Long; er108.sig.order_kind = OK_Market;
        er108.lots = 0.1; er108.sl = 1.09500; er108.tp = 1.10500; er108.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep108 = Exec_PlaceEntry(pol108, er108);
        bool pre_pos_guard = (rep108.ret.code == RC_RETRYABLE && rep108.ret.msg == "PRE_POS_READ_FAILED");

        // (b) PM_RearmBrackets must NOT falsely report POSITION_ALREADY_CLOSED if Exec_Reconcile fails after RC_SKIPPED.
        bad108.fail_pos_read = false;
        MockPos mp108; mp108.ticket = 10801; mp108.position_id = 10801; mp108.symbol = "EURUSD";
        mp108.type = POSITION_TYPE_BUY; mp108.volume = 0.1; mp108.open_price = 1.10000; mp108.sl = 0.0; mp108.tp = 0.0; mp108.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp108);
        ReconcileReport rr108; Exec_Reconcile(rr108);
        Exec_MarkBracketDeferred(10801, "EURUSD", 1.09500, 1.10500, 0.0, 0.0);
        Exec_Reconcile(rr108);
        MqlArray<PositionInfo> cp108; Exec_GetCachedPositions("EURUSD", cp108);
        bad108.force_skip_mod = true;
        bad108.fail_pos_read = true;
        MarketSnapshot mkt108; Market_Snapshot("EURUSD", mkt108);
        bool em108 = false;
        RetInfo rearm108 = PM_RearmBrackets(cp108[0], mkt108, Platform_GetServerTime(), 0, 3, em108);
        bool rearm_no_false_close = (rearm108.msg != "POSITION_ALREADY_CLOSED" && rearm108.code == RC_SKIPPED);

        // (c) PM_ExecuteForcedExit still attempts best-effort close of cached exposure even when pre-reconcile read fails!
        bad108.force_skip_mod = false;
        Exec_MarkDirty();
        PM_ExecuteForcedExit("EURUSD", XR_Kill, "WARN_FLATTEN");
        bool forced_best_effort = g_env().positions.empty();

        Platform_SetAdapter(raw108);
        ECheck(pre_pos_guard && rearm_no_false_close && forced_best_effort,
               "E2E-108: -1 read guards in Exec_PlaceEntry & PM_RearmBrackets + best-effort PM_ExecuteForcedExit");
    }

    // 109. P0-01 & P0-02: Ambiguous TIMEOUT/CONNECTION NEVER re-submits a 2nd risk-adding order, recovers delayed visibility across polls, and pending recovery matches exact price+volume.
    {
        // (a) Unconfirmed TIMEOUT must send ONCE only (send_calls==1), never retry a 2nd SendOrder, and mark unknown_outcome=true.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT, TRADE_RETCODE_DONE };
        ExecPolicy pol109; pol109.Reset(); pol109.max_retries = 3; pol109.retry_backoff_ms = 0; pol109.max_spread_pts = 50.0;
        ExecRequest req109; req109.Reset();
        req109.sig.symbol = "EURUSD"; req109.sig.side = ES_Long; req109.sig.order_kind = OK_Market;
        req109.lots = 0.10; req109.sl = 1.09800; req109.tp = 1.10400; req109.magic = TSB_MAGIC_BASE + 1;
        ExecReport r109a = Exec_PlaceEntry(pol109, req109);
        bool no_dup_send = (r109a.ret.code != RC_OK && r109a.unknown_outcome && g_env().send_calls == 1 && g_env().positions.size() == 0);

        // (b) Delayed visibility after TIMEOUT: fill appears on 2nd GetOpenPositions poll -> recovers RC_OK with send_calls==1!
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        struct CDelayedFill109 : public CPlatformAdapterDecorator {
            int pos_polls = 0;
            bool injected = false;
            int GetOpenPositions(const string sf, const ulong mb, const bool fm, MqlArray<PositionInfo> &out) override {
                if (g_env().send_calls >= 1) {
                    pos_polls++;
                    if (pos_polls >= 2 && !injected) {
                        injected = true;
                        MockPos mp; mp.ticket = 10901; mp.position_id = 10901; mp.symbol = "EURUSD";
                        mp.type = POSITION_TYPE_BUY; mp.volume = 0.10; mp.open_price = 1.10000;
                        mp.sl = 1.09800; mp.tp = 1.10400; mp.magic = TSB_MAGIC_BASE + 1;
                        g_env().positions.push_back(mp);
                    }
                }
                return CPlatformAdapterDecorator::GetOpenPositions(sf, mb, fm, out);
            }
        };
        IPlatformAdapter *raw109 = g_platform_adapter;
        CDelayedFill109 df109; df109.SetInner(raw109);
        Platform_SetAdapter(GetPointer(df109));
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        ExecReport r109b = Exec_PlaceEntry(pol109, req109);
        Platform_SetAdapter(raw109);
        bool delayed_rec = (r109b.ret.code == RC_OK && !r109b.unknown_outcome && g_env().send_calls == 1 && r109b.position_ticket == 10901);

        // (c) P0-02: Pending order recovery ignores wrong-price/wrong-volume order and matches exact price+volume order.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        ExecRequest preq109; preq109.Reset();
        preq109.sig.symbol = "EURUSD"; preq109.sig.side = ES_Long; preq109.sig.order_kind = OK_Limit;
        preq109.price = 1.09500; preq109.lots = 0.10; preq109.sl = 1.09000; preq109.tp = 1.10500; preq109.magic = TSB_MAGIC_BASE + 1;
        CPendTimeoutInjectDecorator wp109(10955, 0.25, 1.08000, TSB_MAGIC_BASE + 1); // wrong price & volume
        ExecReport r109c;
        { CScopedAdapter sc109c(wp109); r109c = Exec_PlaceEntry(pol109, preq109); }
        bool pend_mismatch_rej = (r109c.ret.code != RC_OK && r109c.unknown_outcome && r109c.order_ticket == 0 && wp109.sends == 1);

        // Positive exact-match pending recovery (volume=0.10, price=1.09500) succeeds with send_calls==1.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        CPendTimeoutInjectDecorator ep109(10956, 0.10, 1.09500, TSB_MAGIC_BASE + 1);
        ExecReport r109d;
        { CScopedAdapter sc109d(ep109); r109d = Exec_PlaceEntry(pol109, preq109); }
        bool pend_exact_ok = (r109d.ret.code == RC_OK && !r109d.unknown_outcome && r109d.order_ticket == 10956 && ep109.sends == 1);

        ECheck(no_dup_send && delayed_rec && pend_mismatch_rej && pend_exact_ok,
               "E2E-109: P0-01 no duplicate send on TIMEOUT + delayed-fill recovery; P0-02 pending price+vol match");
    }

    // 110. P1-01 & P1-03: allow_deferred_sl=false rejects naked-SL entry; Kill allows strictly risk-reducing SL attach/tighten while blocking widening/non-reducing.
    {
        // (a) allow_deferred_sl=false rejects entry when SL is inside StopLevel.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50; // 50 pts = 0.00050
        ExecPolicy pol110; pol110.Reset(); pol110.allow_deferred_sl = false; pol110.max_spread_pts = 50.0;
        ExecRequest req110; req110.Reset();
        req110.sig.symbol = "EURUSD"; req110.sig.side = ES_Long; req110.sig.order_kind = OK_Market;
        req110.lots = 0.10; req110.sl = g_env().bid - 0.00010; req110.tp = g_env().ask + 0.00500; req110.magic = TSB_MAGIC_BASE + 1;
        ExecReport r110a = Exec_PlaceEntry(pol110, req110);
        KernelConfig kc110_def; BuildKernelConfig(kc110_def);
        INP_ExecAllowDeferredSL = false;
        KernelConfig kc110_off; BuildKernelConfig(kc110_off);
        INP_ExecAllowDeferredSL = true;
        bool inp_wired = (kc110_def.exec_pol.allow_deferred_sl && !kc110_off.exec_pol.allow_deferred_sl);
        bool sl_defer_blocked = (inp_wired && r110a.ret.code == RC_SKIPPED && r110a.ret.msg == "BRACKET_SL_DEFER_DISABLED" && g_env().send_calls == 0);

        // (b) P1-03: During Kill, default Exec_AttachOrModify rejects; risk_reducing_only allows initial SL & SL tighten, blocks SL widen.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos mp110; mp110.ticket = 11001; mp110.position_id = 11001; mp110.symbol = "EURUSD";
        mp110.type = POSITION_TYPE_BUY; mp110.volume = 0.10; mp110.open_price = 1.10000; mp110.sl = 0.0; mp110.tp = 1.10500; mp110.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp110);
        State_SetKill(true, "TEST_KILL_110");
        RetInfo k_def  = Exec_AttachOrModify(11001, "EURUSD", 1.09500, 1.10500);       // default -> blocked
        RetInfo k_wsid = Exec_AttachOrModify(11001, "EURUSD", 1.10500, 1.10500, true); // wrong-side SL on naked -> blocked
        RetInfo k_tpch = Exec_AttachOrModify(11001, "EURUSD", 1.09500, 1.10800, true); // altered TP during Kill -> blocked
        RetInfo k_init = Exec_AttachOrModify(11001, "EURUSD", 1.09500, 1.10500, true); // naked -> SL attach allowed
        RetInfo k_tigh = Exec_AttachOrModify(11001, "EURUSD", 1.09700, 1.10500, true); // tighter SL -> allowed
        RetInfo k_wide = Exec_AttachOrModify(11001, "EURUSD", 1.09400, 1.10500, true); // wider SL -> blocked
        State_SetKill(false, "CLEAR_110");
        bool kill_sl_ok = (k_def.code == RC_KILL_ACTIVE && k_wsid.code == RC_KILL_ACTIVE &&
                           k_tpch.code == RC_KILL_ACTIVE && k_init.code == RC_OK &&
                           k_tigh.code == RC_OK && k_wide.code == RC_KILL_ACTIVE);

        ECheck(sl_defer_blocked && kill_sl_ok,
               "E2E-110: allow_deferred_sl=false blocks naked SL entry; Kill allows risk-reducing SL attach/tighten only");
    }

    // 111. Bucket A Consolidation: real max_retries works, MaxHoldExit weekend 48h & IsOwnedMagic, EMACross take_atr_mult==0, Risk NaN TP + live SL/stale + pct_cap.
    {
        // (a) Real max_retries executes full retries on transient REQUOTE/PRICE_OFF (not crippled to 1 attempt).
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_PRICE_OFF, TRADE_RETCODE_DONE };
        ExecPolicy pol111; pol111.Reset(); pol111.max_retries = 3; pol111.retry_backoff_ms = 0; pol111.max_spread_pts = 50.0;
        ExecRequest req111; req111.Reset();
        req111.sig.symbol = "EURUSD"; req111.sig.side = ES_Long; req111.sig.order_kind = OK_Market;
        req111.lots = 0.10; req111.sl = 1.09500; req111.tp = 1.11000; req111.magic = TSB_MAGIC_BASE + 1;
        ExecReport r111 = Exec_PlaceEntry(pol111, req111);
        bool retries_ok = (r111.ret.code == RC_OK && g_env().send_calls == 3 && g_env().positions.size() == 1);

        // (b) MaxHoldExit subtracts 48h weekend in fallback & enforces TSB::IsOwnedMagic.
        struct CFailBarsSince111 : public CPlatformAdapterDecorator {
            int GetBarsSince(const string, const Timeframe, const datetime, const datetime) override { return -1; }
        };
        CFailBarsSince111 fb111;
        CExitMaxHoldBars mh111;
        MaxHoldConfig mhc111; mhc111.Reset(); mhc111.max_hold_bars = 10; mhc111.owned_magic = TSB_MAGIC_BASE;
        mh111.Configure(mhc111);
        PositionInfo p_wk; p_wk.Reset();
        p_wk.symbol = "EURUSD"; p_wk.magic = TSB_MAGIC_BASE + 7; // owned within span
        p_wk.open_time = 1735938000; // Fri 2025-01-03 21:00 UTC
        MarketSnapshot m_wk; m_wk.Reset(); m_wk.time = p_wk.open_time + 54 * 3600; // Mon 03:00 UTC (54h wall = 6h trading < 10h)
        MqlArray<Bar> nb111; ExitAdvice adv111;
        bool wk_not_fired = false, wk_foreign_skip = false;
        { CScopedAdapter sc111(fb111);
          wk_not_fired = !mh111.Evaluate(p_wk, TF_H1, m_wk, nb111, adv111);
          m_wk.time = p_wk.open_time + 60 * 3600; // 60h wall - 48h weekend = 12h >= 10h -> fires
          wk_not_fired = wk_not_fired && mh111.Evaluate(p_wk, TF_H1, m_wk, nb111, adv111);
          p_wk.magic = TSB_MAGIC_BASE + 999; // foreign magic -> skipped
          wk_foreign_skip = !mh111.Evaluate(p_wk, TF_H1, m_wk, nb111, adv111); }

        // (c) EMACross honors take_atr_mult == 0.0 (disables TP instead of falling back to 3.0).
        datetime bt111 = 1735689600;
        SetCrossBars(bt111, true);
        MqlArray<Bar> b111; Platform_CopyBars("EURUSD", TF_H1, 100, b111);
        CEntryEMACross ema0; EMACrossConfig ec0; ec0.Reset();
        ec0.fast_ema = 5; ec0.slow_ema = 12; ec0.atr_period = 5; ec0.take_atr_mult = 0.0;
        ema0.Configure(ec0);
        MarketSnapshot m_ema0; Market_Snapshot("EURUSD", m_ema0, bt111 + 10);
        EntrySignal sig0;
        bool tp_zero_ok = (ema0.Evaluate("EURUSD", TF_H1, m_ema0, b111, sig0) && sig0.tp_price == 0.0 && sig0.sl_price > 0.0);

        // (d) Risk guards NaN TP, live crossed SL, stale market price, and pct_cap on margin_budget_override.
        const double qnan111 = std::numeric_limits<double>::quiet_NaN();
        RiskContext rc111; rc111.Reset(); rc111.equity = 10000.0; rc111.margin_free = 10000.0;
        rc111.risk_per_trade = 1.0; rc111.min_rr = 0.0; rc111.max_margin_usage_pct = 10.0; // pct_cap = $1000
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().margin_per_lot = 2000.0;
        EntrySignal sr_nan; sr_nan.Reset(); sr_nan.symbol = "EURUSD"; sr_nan.side = ES_Long; sr_nan.order_kind = OK_Market;
        sr_nan.entry_price = 1.10010; sr_nan.sl_price = 1.09510; sr_nan.tp_price = qnan111;
        double mu111 = 0.0;
        bool nan_tp_rej = (Risk_BuildOrder(rc111, sr_nan, mu111).ret.msg == "STOP_INVALID");
        EntrySignal sr_xsl = sr_nan; sr_xsl.tp_price = 0.0; sr_xsl.sl_price = 1.10050; sr_xsl.entry_price = 1.10100;
        bool xsl_rej = (Risk_BuildOrder(rc111, sr_xsl, mu111).ret.msg == "SL_CROSSED_LIVE");
        EntrySignal sr_cap = sr_nan; sr_cap.tp_price = 0.0; sr_cap.sl_price = 1.09910; // $100 risk -> 1.0 lot = $2000 margin > $1000 pct_cap
        SizingDecision sz_cap = Risk_BuildOrder(rc111, sr_cap, mu111, 9000.0); // override $9000 must still be capped to $1000!
        bool pct_cap_ok = (sz_cap.ret.code == RC_OK && mu111 <= 1000.0 + 1e-6);

        ECheck(retries_ok && wk_not_fired && wk_foreign_skip && tp_zero_ok && nan_tp_rej && xsl_rej && pct_cap_ok,
               "E2E-111: real max_retries, MaxHoldExit weekend/magic, EMACross tp==0, Risk NaN TP/SL_CROSSED_LIVE/pct_cap");
    }

    // 112. v4.5 Live-Readiness (Fixes #1, #4, #5 + REV-01, REV-05): Operator latch recovery (INP_KernelClearLatches),
    //      64-bit ChartID duplicate-chart lock & dead-chart takeover, and holiday early-close schedule.
    {
        // (a) Operator latch recovery via INP_KernelClearLatches=true -> clears Kill/DailyDD/TotalDD/ErrorStorm/Quarantine,
        //     re-anchors day_start_equity so Daily DD does NOT re-latch, pauses with OPERATOR_RESET_ACK, then auto-resumes.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD"; INP_KernelTimeframe = PERIOD_H1; INP_KernelUseTimer = false;
        INP_KernelPersistState = true; INP_StateMaxDailyDDPct = 3.0; INP_StateKillOnDailyDD = true;
        INP_StateMaxTotalDDPct = 5.0; INP_StateErrorStormCount = 3;
        g_env().server_time = 1735689600;
        bool init112a = (OnInit() == INIT_SUCCEEDED);
        State_UpdateAccount(9600.0, g_env().server_time + 10); // 4% daily DD -> latches HF_DailyDDReached
        g_env().equity = 9600.0; g_env().balance = 9600.0; g_env().margin_free = 9600.0;
        State_SetKill(true, "DAILY_DD_REACHED");
        State_AddHealth(HF_TotalDDReached);
        State_AddHealth(HF_ErrorStorm);
        Kernel_SaveState(true);
        OnDeinit(0);
        // Reload with INP_KernelClearLatches=true -> latches cleared, day_start_equity re-anchored to 9600
        INP_KernelClearLatches = true;
        bool init112b = (OnInit() == INIT_SUCCEEDED);
        Telemetry st112b; State_Get(st112b);
        bool reset_ack_ok = (init112a && init112b && !st112b.kill_active &&
                             !State_HasHealth(HF_DailyDDReached) && !State_HasHealth(HF_TotalDDReached) &&
                             !State_HasHealth(HF_ErrorStorm) &&
                             std::fabs(st112b.day_start_equity - 9600.0) < 1e-4 &&
                             st112b.paused && st112b.pause_reason == "OPERATOR_RESET_ACK");
        OnDeinit(0);
        // Reload with INP_KernelClearLatches=false at 9600 -> Daily DD must NOT re-latch, live trading resumed
        INP_KernelClearLatches = false;
        bool init112c = (OnInit() == INIT_SUCCEEDED);
        Telemetry st112c; State_Get(st112c);
        bool resume_ok = (init112c && !st112c.kill_active && !st112c.paused && !State_HasHealth(HF_DailyDDReached));
        OnDeinit(0);

        // (b) Duplicate-chart GlobalVariableTemp lock rejects live second chart using realistic 64-bit ChartIDs (>2^53).
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        INP_KernelSymbol = "EURUSD"; INP_KernelTimeframe = PERIOD_H1; INP_KernelUseTimer = false;
        const long cid1 = 133800000000000005LL;
        const long cid2 = 133800000000000006LL;
        g_env().chart_id = cid1;
        bool lock_owner_ok = (OnInit() == INIT_SUCCEEDED);
        g_env().alive_charts[cid1] = PERIOD_H1;
        g_env().chart_id = cid2;
        bool dup_blocked = (OnInit() == INIT_FAILED);
        // Owner chart closes/crashes without OnDeinit -> ChartPeriod(cid1)==0 -> cid2 takes over & cleans stale GV
        g_env().alive_charts.erase(cid1);
        bool dead_takeover = (OnInit() == INIT_SUCCEEDED && g_env().global_vars.size() == 1);
        OnDeinit(0);
        bool lock_released = g_env().global_vars.empty();

        // (c) Early-close CSV validation + 15-min cutoff + early flatten.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        bool csv_valid = (Market_AreEarlyCloseDatesValid("") &&
                          Market_AreEarlyCloseDatesValid("2026-07-03=11:45, 2026-11-27=11:45") &&
                          !Market_AreEarlyCloseDatesValid("2026-13-40=11:45") &&
                          !Market_AreEarlyCloseDatesValid("bad_entry"));
        MarketConfig mc112; mc112.Reset();
        mc112.early_close_dates = "2026-07-03=11:45,2026-11-27=11:45";
        Market_Configure(mc112);
        const datetime jul3_00 = 1783036800; // 2026-07-03 00:00 UTC
        const datetime jul2_00 = 1782950400; // 2026-07-02 00:00 UTC
        bool s1 = false, e1 = false, f1 = false;
        bool s2 = false, e2 = false, f2 = false;
        bool s3 = false, e3 = false, f3 = false;
        bool s4 = false, e4 = false, f4 = false;
        Market_EvalSchedule(jul3_00 + (11 * 60 + 25) * 60, true, s1, e1, f1);
        Market_EvalSchedule(jul3_00 + (11 * 60 + 30) * 60, true, s2, e2, f2);
        Market_EvalSchedule(jul3_00 + (11 * 60 + 45) * 60, true, s3, e3, f3);
        Market_EvalSchedule(jul2_00 + (11 * 60 + 45) * 60, true, s4, e4, f4);
        bool early_ok = (csv_valid &&
                         s1 && e1 && !f1 &&
                         s2 && !e2 && !f2 &&
                         !e3 && f3 &&
                         s4 && e4 && !f4);

        ECheck(reset_ack_ok && resume_ok && lock_owner_ok && dup_blocked && dead_takeover && lock_released && early_ok,
               "E2E-112: INP_KernelClearLatches reset/resume, duplicate-chart lock/takeover, early-close CSV schedule");
    }

    // 113. v4.5 Live-Readiness (Fixes #6, #7, #9, #11, #12): Exec_CancelOrder fail-closed on read fail,
    //      RR_SpreadTooWide enum reason, AMP -1 expiry opt-out, zero-equity bar-slot guard, real PERIOD_* values.
    {
        // (a) Exec_CancelOrder fails closed when broker open-order read fails (-1) for uncached ticket.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockOrd mo113; mo113.ticket = 11301; mo113.symbol = "EURUSD"; mo113.type = ORDER_TYPE_BUY_LIMIT;
        mo113.volume = 0.10; mo113.price_open = 1.09500; mo113.magic = TSB_MAGIC_BASE + 1;
        g_env().orders.push_back(mo113);
        struct CFailOrderRead113 : public CPlatformAdapterDecorator {
            int GetOpenOrders(const string, const ulong, const bool, MqlArray<OrderInfo>&) override { return -1; }
        };
        CFailOrderRead113 fail_ord113;
        RetInfo cancel_r113;
        { CScopedAdapter sc113(fail_ord113); cancel_r113 = Exec_CancelOrder(11301); }
        bool cancel_fail_closed = (cancel_r113.code == RC_RETRYABLE &&
                                   cancel_r113.msg == "ORDER_OWNERSHIP_READ_FAILED" &&
                                   g_env().cancel_calls == 0 && g_env().orders.size() == 1);

        // (b) RR_SpreadTooWide enum reason returned on wide spread (no .msg == reliance).
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bid = 1.10000; g_env().ask = 1.10100; // 100 pts spread
        ExecPolicy pol113; pol113.Reset(); pol113.max_spread_pts = 10.0;
        ExecRequest req113; req113.Reset();
        req113.sig.symbol = "EURUSD"; req113.sig.side = ES_Long; req113.sig.order_kind = OK_Market;
        req113.lots = 0.10; req113.sl = 1.09500; req113.tp = 1.11000; req113.magic = TSB_MAGIC_BASE + 1;
        ExecReport r_sp113 = Exec_PlaceEntry(pol113, req113);
        bool spread_reason_ok = (r_sp113.ret.code == RC_SKIPPED && r_sp113.ret.reason == RR_SpreadTooWide);

        // (c) AMP expiry -1 opt-out disables expiry guard (0 still receives AMP defaults 3d / 24h).
        KernelConfig k_def113; k_def113.Reset();
        AMPFuturesConfig amp113; amp113.Reset(); amp113.enabled = true;
        AMP_ApplyConfig(k_def113, amp113);
        KernelConfig k_opt113; k_opt113.Reset();
        k_opt113.market_cfg.expiry_block_days = -1;
        k_opt113.market_cfg.expiry_flatten_hours = -1;
        AMP_ApplyConfig(k_opt113, amp113);
        bool amp_optout_ok = (k_def113.market_cfg.expiry_block_days == 3 &&
                              k_def113.market_cfg.expiry_flatten_hours == 24 &&
                              k_opt113.market_cfg.expiry_block_days == 0 &&
                              k_opt113.market_cfg.expiry_flatten_hours == 0);

        // (d) Zero equity at bar open skips entry WITHOUT consuming bar slot; recovery on same bar trades.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt113 = 1735689600;
        SetCrossBars(bt113, true);
        g_env().server_time = bt113 + 10; g_env().tick_time = bt113 + 10;
        INP_KernelSymbol = "EURUSD"; INP_KernelTimeframe = PERIOD_H1; INP_KernelUseTimer = false;
        INP_EntryEnableEMA = true; INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_RiskPerTradePct = 1.0; INP_MinRiskReward = 1.0; INP_ExecMaxSpreadPts = 50.0;
        g_env().equity = 0.0; g_env().balance = 0.0; g_env().margin_free = 0.0;
        bool init113 = (OnInit() == INIT_SUCCEEDED);
        OnTick();
        bool skipped_zero_eq = (g_env().positions.empty());
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;
        g_env().server_time = bt113 + 20; g_env().tick_time = bt113 + 20;
        OnTick();
        bool traded_same_bar = (init113 && skipped_zero_eq && g_env().positions.size() == 1);
        OnDeinit(0);

        // (e) Real MT5 ENUM_TIMEFRAMES values & PeriodSeconds switch mapping.
        bool tf_mt5_ok = (static_cast<int>(PERIOD_H1) == 16385 && static_cast<int>(PERIOD_H4) == 16388 &&
                          static_cast<int>(PERIOD_D1) == 16408 && static_cast<int>(PERIOD_W1) == 32769 &&
                          PeriodSeconds(PERIOD_M15) == 900 && PeriodSeconds(PERIOD_H1) == 3600 &&
                          PeriodSeconds(PERIOD_H4) == 14400 && PeriodSeconds(PERIOD_D1) == 86400 &&
                          MT5_FromTimeframe(MT5_ToTimeframe(PERIOD_H1)) == PERIOD_H1 &&
                          MT5_FromTimeframe(MT5_ToTimeframe(PERIOD_D1)) == PERIOD_D1);

        ECheck(cancel_fail_closed && spread_reason_ok && amp_optout_ok && traded_same_bar && tf_mt5_ok,
               "E2E-113: Exec_CancelOrder fail-closed, RR_SpreadTooWide, AMP -1 opt-out, zero-eq bar guard, MT5 PERIOD_*");
    }

    // 114. Fresh-Eyes Core (REV-02, REV-06, REV-07, REV-16, REV-18, REV-19):
    //      DEFAULT->real account reload, tick-fail snapshot schedule/expiry, Globex 17:00 DD rollover,
    //      Mon-Thu early-close reopen, Logger_Init timestamp preservation, backward cur_day_key fail-closed.
    {
        // (a) REV-02: Offline boot ("DEFAULT") then login -> reloads real saved Kill without clobbering it.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().is_tester = 0;
        g_env().account_server = "AMPGlobalUSA-Live"; g_env().account_login = 123456;
        CMemStateStore ms114; StateStore_Set(&ms114);
        KernelConfig kc114; kc114.Reset(); kc114.symbol = "MES"; kc114.timeframe = TF_M15;
        kc114.persist_state = true; kc114.start_paused = false;
        Kernel_Init(kc114);
        State_SetKill(true, "REAL_LATCH");
        Kernel_SaveState(true);
        string real_key = Kernel_StateKey("MES", Kernel_MagicBase());
        Kernel_Deinit(0);
        // Simulate reboot while broker login incomplete -> returns empty server/login ("DEFAULT")
        g_env().account_server = ""; g_env().account_login = 0;
        Kernel_Init(kc114);
        bool pre_login_clear = !State_IsKillActive();
        // Login completes -> identity flips to real account -> save blocked until reload, Kernel_Tick reloads Kill!
        g_env().account_server = "AMPGlobalUSA-Live"; g_env().account_login = 123456;
        Kernel_SaveState(true); // MUST refuse to overwrite real_key!
        bool not_clobbered = (ms114.kv[real_key].find("REAL_LATCH") != std::string::npos);
        Kernel_Tick();
        bool reloaded_kill = (State_IsKillActive() && State_KillReason() == "REAL_LATCH");
        Kernel_Deinit(0);
        StateStore_Clear();

        // (b) REV-06: Market_Snapshot tick failure still computes flatten_window_active, expiry & broker_session_known.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().session_defined = true; g_env().session_from_sec = 0; g_env().session_to_sec = 3600;
        g_env().expiration_time = 1735689600 + 3600; // 1h left
        g_env().snapshot_fail = true;
        MarketConfig mc114b; mc114b.Reset();
        mc114b.use_daily_break = true; mc114b.daily_break_start_min = 960; mc114b.daily_break_end_min = 1020;
        mc114b.expiry_flatten_hours = 24;
        Market_Configure(mc114b);
        MarketSnapshot m114b;
        bool snap_ret = Market_Snapshot("MES", m114b, 1735689600 + 16 * 3600 + 60);
        bool tick_fail_sched_ok = (!snap_ret && !m114b.data_valid && m114b.broker_session_known &&
                                   m114b.flatten_window_active && m114b.expiry_flatten_active);

        // (c) REV-07: CME Globex overnight (17:00->15:45 CT) rolls Daily DD at 17:00 CT, NOT 00:00 CT.
        KernelConfig kg114; kg114.Reset();
        kg114.market_cfg.use_session_filter = true;
        kg114.market_cfg.session_start_min = 17 * 60; kg114.market_cfg.session_end_min = 15 * 60 + 45;
        kg114.market_cfg.session_tz_offset_min = 0;
        Kernel_ApplyAssetClassProfile(kg114);
        kg114.state_cfg.max_daily_dd_pct = 3.0;
        const datetime sun_1800 = 1736035200 + 18 * 3600; // Sun 2025-01-05 18:00 UTC/CT
        State_Init(kg114.state_cfg, 10000.0, sun_1800);
        State_UpdateAccount(9600.0, sun_1800 + 3600); // Sun 19:00 CT -> 4% DD latched
        State_UpdateAccount(9900.0, sun_1800 + 7 * 3600); // Mon 01:00 CT -> MUST stay latched!
        bool stay_latched_mid = State_HasHealth(HF_DailyDDReached);
        State_UpdateAccount(9900.0, sun_1800 + 23 * 3600); // Mon 17:00 CT -> NEW CME trade date clears latch!
        bool reset_at_1700 = !State_HasHealth(HF_DailyDDReached);

        // (d) REV-16: Early close on Mon-Thu reopens at 17:00 CT for Globex evening session.
        MarketConfig mc114d; mc114d.Reset();
        mc114d.use_session_filter = true; mc114d.session_start_min = 17 * 60; mc114d.session_end_min = 15 * 60 + 45;
        mc114d.early_close_dates = "2026-11-26=12:00"; // Thu Thanksgiving
        Market_Configure(mc114d);
        const datetime thu_00 = 1795651200; // 2026-11-26 00:00 UTC
        bool es1 = false, ee1 = false, ef1 = false, es2 = false, ee2 = false, ef2 = false;
        Market_EvalSchedule(thu_00 + 12 * 3600, true, es1, ee1, ef1);
        Market_EvalSchedule(thu_00 + 17 * 3600, true, es2, ee2, ef2);
        bool reopen_ok = (!ee1 && ef1 && es2 && ee2 && !ef2);

        // (e) REV-18: Logger_Init preserves g_log_now (no 1970-01-01 boot timestamp).
        struct CCapSink114 : public ILogSink {
            string first_ts;
            bool Open(const string, const bool) override { return true; }
            void Close() override {}
            void Write(const string ts, const string, const string, const string) override { if (first_ts == "") first_ts = ts; }
        };
        CCapSink114 cap114;
        Logger_SetSink(&cap114);
        Logger_SetTime(1735689600);
        Logger_Init("R114", false);
        Kernel_Log("BOOT_TEST", "ok");
        Logger_ClearSink();
        bool ts_ok = (cap114.first_ts == "2025-01-01 00:00:00");

        // (f) REV-19: Backward cur_day_key < saved_day_key preserves day_start_equity and HF_DailyDDReached.
        StateConfig sc114f; sc114f.Reset(); sc114f.max_daily_dd_pct = 3.0;
        State_Init(sc114f, 9600.0, 1735689600); // day_key = 20089
        State_RestorePersisted(20090, 10000.0, 10000.0, true, false, false, false, "", false, "", 1735689600);
        Telemetry st114f; State_Get(st114f);
        bool bwd_ok = (std::fabs(st114f.day_start_equity - 10000.0) < 1e-4 && State_HasHealth(HF_DailyDDReached));

        ECheck(pre_login_clear && not_clobbered && reloaded_kill && tick_fail_sched_ok &&
               stay_latched_mid && reset_at_1700 && reopen_ok && ts_ok && bwd_ok,
               "E2E-114: DEFAULT->real reload, tick-fail schedule/expiry, Globex 17:00 DD, early-close reopen, Logger ts, backward day_key");
    }

    // 115. Fresh-Eyes Execution/PM/Signals (REV-03, REV-04, REV-08, REV-09, REV-10, REV-20, REV-21, REV-22):
    {
        // (a) REV-03: Unchanged volume after RC_OK close returns CLOSE_SETTLEMENT_PENDING (1 call, no double-close flip).
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecPolicy ep115; ep115.Reset(); ep115.max_retries = 3; ep115.retry_backoff_ms = 0; ep115.fill_poll_ms = 0;
        Exec_SetPolicy(ep115);
        MockPos mp115; mp115.ticket = 11501; mp115.position_id = 11501; mp115.symbol = "MES";
        mp115.type = POSITION_TYPE_BUY; mp115.volume = 2.0; mp115.open_price = 5000.00; mp115.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp115);
        struct CUnsettledClose115 : public CPlatformAdapterDecorator {
            int closes = 0;
            RetInfo ClosePosition(const ulong, const int) override { closes++; return RetOk("PLACED"); }
        };
        CUnsettledClose115 uc115;
        RetInfo cr115;
        { CScopedAdapter sc(uc115); cr115 = Exec_ClosePosition(11501, "MES", 4); }
        bool no_flip_ok = (cr115.code == RC_RETRYABLE && cr115.msg == "CLOSE_SETTLEMENT_PENDING" && uc115.closes == 1);
        // Ambiguous close polls once and does NOT send a 2nd close order.
        struct CAmbClose115 : public CPlatformAdapterDecorator {
            int closes = 0;
            RetInfo ClosePosition(const ulong, const int) override {
                closes++; g_env().positions.clear();
                return RetMakeReason(RC_RETRYABLE, TRADE_RETCODE_TIMEOUT, RR_AmbiguousSend, "TIMEOUT");
            }
        };
        CAmbClose115 ac115;
        RetInfo cra115;
        { CScopedAdapter sc(ac115); cra115 = Exec_ClosePosition(11501, "MES", 4); }
        bool amb_close_ok = (cra115.code == RC_OK && cra115.msg == "CLOSE_RECOVERED" && ac115.closes == 1);

        // (b) REV-04: Exchange PLACED fill with SL/TP already attached skips redundant ModifyPosition -> BRK_OK;
        //     tighter live SL satisfies Exec_IsBracketSatisfied(..., +1).
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        g_env().sim_async_placed_once = true; g_env().bid = 5000.00; g_env().ask = 5000.25;
        ExecPolicy ep115b; ep115b.Reset(); ep115b.max_retries = 0; ep115b.max_spread_pts = 10.0; ep115b.fill_poll_ms = 500;
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true); Exec_SetPolicy(ep115b);
        ExecRequest req115b; req115b.Reset(); req115b.sig.symbol = "MES"; req115b.sig.side = ES_Long;
        req115b.sig.order_kind = OK_Market; req115b.lots = 1.0; req115b.sl = 4990.00; req115b.tp = 5020.00;
        req115b.magic = TSB_MAGIC_BASE + 1;
        // Capture ORDER_SUBMIT log (REV-22)
        struct CSubSink115 : public ILogSink {
            string sub;
            bool Open(const string, const bool) override { return true; }
            void Close() override {}
            void Write(const string, const string, const string ev, const string det) override { if (ev == "ORDER_SUBMIT") sub = det; }
        };
        CSubSink115 ss115; Logger_SetSink(&ss115);
        ExecReport r115b = Exec_PlaceEntry(ep115b, req115b);
        Logger_ClearSink();
        bool placed_ok = (r115b.ret.code == RC_OK && r115b.bracket_status == BRK_OK && g_env().modify_calls == 0);
        bool log_after_ok = (ss115.sub.find("price=5000.") != std::string::npos && ss115.sub.find("pos=0") == std::string::npos);
        bool tighter_ok = Exec_IsBracketSatisfied(5010.0, 5020.0, 5000.0, 5020.0, 5010.0, 5020.0, 1) &&
                          Exec_IsBracketSatisfied(4990.0, 4980.0, 5000.0, 4980.0, 4990.0, 4980.0, -1);

        // (c) REV-08: RC_FATAL + RR_AmbiguousSend (retcode==0) still runs recovery and sets unknown_outcome=true.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        struct CZeroAmb115 : public CPlatformAdapterDecorator {
            int sends = 0;
            RetInfo SendOrder(const SendRequest&, SendResult &out) override {
                sends++; out.Reset();
                return RetMakeReason(RC_FATAL, 0, RR_AmbiguousSend, "ZERO_AMB");
            }
        };
        CZeroAmb115 za115;
        ExecReport r115c;
        { CScopedAdapter sc(za115); r115c = Exec_PlaceEntry(ep115b, req115b); }
        bool zero_amb_ok = (za115.sends == 1 && r115c.unknown_outcome);

        // (d) REV-09: Netting scale-in with async PLACED fill verifies cleanly as BRK_OK (no BRK_FAILED).
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().sim_netting = true; g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        g_env().sim_async_placed_once = true; g_env().bid = 5000.00; g_env().ask = 5000.25;
        MockPos np115; np115.ticket = 11590; np115.position_id = 11590; np115.symbol = "MES";
        np115.type = POSITION_TYPE_BUY; np115.volume = 1.0; np115.open_price = 4999.00;
        np115.sl = 4990.00; np115.tp = 5020.00; np115.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(np115);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecReport r115d = Exec_PlaceEntry(ep115b, req115b);
        bool scale_in_ok = (r115d.ret.code == RC_OK && r115d.bracket_status == BRK_OK &&
                            g_env().positions.size() == 1 && std::fabs(g_env().positions[0].volume - 2.0) < 1e-6);

        // (e) REV-10: PM_RearmBrackets throttles RR_MarketClosed without counting failure; PM_Step skips when broker_closed.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        MockPos np115e; np115e.ticket = 11591; np115e.position_id = 11591; np115e.symbol = "MES";
        np115e.type = POSITION_TYPE_BUY; np115e.volume = 1.0; np115e.open_price = 5000.00;
        np115e.sl = 0.0; np115e.tp = 0.0; np115e.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(np115e);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true); PM_ClearState();
        Exec_MarkBracketDeferred(11591, "MES", 4990.00, 5020.00, 0.0, 0.0);
        g_env().modify_retcode_queue = { TRADE_RETCODE_MARKET_CLOSED };
        ReconcileReport rr115e; Exec_Reconcile(rr115e);
        MarketSnapshot m115e; Market_Snapshot("MES", m115e, 1735689600);
        MqlArray<PositionInfo> cp115e; Exec_GetCachedPositions("MES", cp115e);
        bool em_closed115 = false;
        RetInfo rm115e = PM_RearmBrackets(cp115e[0], m115e, 1735689600, 1, 0, em_closed115);
        MqlArray<DeferredBracket> db115e; Exec_GetDeferredBrackets(db115e);
        bool mkt_closed_ok = (rm115e.reason == RR_MarketClosed && !em_closed115 && db115e.size() == 1 && db115e[0].failures == 0);
        m115e.broker_session_known = true; m115e.broker_session_open = false;
        int mods_before115 = g_env().modify_calls;
        PMConfig pmc115; pmc115.Reset(); PMStepResult psr115;
        PM_Step("MES", TF_M15, m115e, 1735689605, pmc115, psr115);
        bool pm_closed_skip = (g_env().modify_calls == mods_before115);

        // (f) REV-20: fill_poll_ms=2600 polls past old 10-iteration (~1.8s) cap.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        ExecPolicy ep115f; ep115f.Reset(); ep115f.fill_poll_ms = 2600;
        struct CSlowPoll115 : public CPlatformAdapterDecorator {
            int polls = 0; ulong ms = 0;
            int GetOpenPositions(const string, const ulong, const bool, MqlArray<PositionInfo>& out) override {
                polls++; ArrayResize(out, 0); return 0;
            }
            ulong GetTickCountMs() override { return ms; }
            void SleepMs(const uint d) override { ms += d; }
        };
        CSlowPoll115 sp115;
        ExecReport r115f; r115f.Reset();
        MqlArray<ulong> pt115, pk115; MqlArray<double> pv115;
        bool slp115 = false;
        MarketSnapshot m115f; Market_Snapshot("MES", m115f, 1735689600);
        { CScopedAdapter sc(sp115);
          Exec_PollPostFillAndBracket(ep115f, req115b, true, true, 4990.00, 5020.00, 5000.25, false, m115f, pt115, pk115, pv115, 0, r115f, slp115); }
        bool poll_ms_ok = (sp115.polls >= 13 && sp115.ms == 2600);

        // (g) REV-21: Signals_RegisterStrategy rolls back entry when exit block cap is full.
        Signals_ClearAll();
        CEMACrossStrategy cap_ex[TSB_MAX_SIGNAL_BLOCKS];
        for (int i = 0; i < TSB_MAX_SIGNAL_BLOCKS; ++i)
            Signals_RegisterExit(cap_ex[i].ExitBlock());
        CEMACrossStrategy cand115;
        int ent_before = Signals_EntryBlockCount();
        bool atomic_reg_fail = (!Signals_RegisterStrategy(&cand115, TSB_MAGIC_BASE) &&
                                Signals_EntryBlockCount() == ent_before);
        Signals_ClearAll();

        ECheck(no_flip_ok && amb_close_ok && placed_ok && log_after_ok && tighter_ok &&
               zero_amb_ok && scale_in_ok && mkt_closed_ok && pm_closed_skip && poll_ms_ok && atomic_reg_fail,
               "E2E-115: no double-close, PLACED skip-mod/ORDER_SUBMIT, tighter SL, retcode=0 amb, scale-in, MarketClosed, poll_ms, atomic reg");
    }

    // 116. Fresh-Eyes Kernel/Inputs/Presets (REV-11, REV-12, REV-13, REV-23, REV-25, REV-27):
    {
        // (a) REV-11 + REV-23: 2s retry cooldown suppresses rapid tick; SL-crossed retry dropped instead of rebased.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD"; INP_KernelTimeframe = PERIOD_H1; INP_KernelUseTimer = false;
        INP_KernelEntryOnNewBarOnly = true; INP_EntryOncePerBar = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExecMaxRetries = 0; INP_ExecMaxSpreadPts = 20.0; INP_PMTrailMode = PM_TRAIL_NONE;
        g_env().server_time = 1735689600; g_env().tick_time = 1735689600;
        OnInit();
        SetCrossBars(1735689600, true);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        Kernel_Tick(); // sends=1 -> REQUOTE -> queued with not_before = +2s
        g_env().server_time += 1; g_env().tick_time = g_env().server_time;
        Kernel_Tick(); // inside 2s cooldown -> MUST NOT resend yet
        bool cooldown_ok = (g_env().send_calls == 1);
        // Move price drastically past SL (down 0.05000) and past cooldown -> MUST drop retry, not chase!
        g_env().bid -= 0.05000; g_env().ask -= 0.05000;
        g_env().server_time += 5; g_env().tick_time = g_env().server_time;
        Kernel_Tick();
        bool stale_drop_ok = (g_env().send_calls == 1 && g_env().positions.empty());
        OnDeinit(0);

        // (b) REV-12: Reversal refreshes post-close margin_free before Risk_Bootstrap.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25; g_env().tick_value_profit = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 10.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().equity = 2000.0; g_env().balance = 2000.0; g_env().margin_free = 400.0; // too low pre-close
        g_env().margin_per_lot = 600.0;
        MockPos mp116; mp116.ticket = 11601; mp116.position_id = 11601; mp116.symbol = "MES";
        mp116.type = POSITION_TYPE_BUY; mp116.volume = 1.0; mp116.open_price = 5000.00;
        mp116.sl = 4990.00; mp116.tp = 5020.00; mp116.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp116);
        struct CRevExit116 : public IExitSignalBlock {
            string Name() override { return "REV_EX"; }
            int RequiredBars() override { return 0; }
            void Reset() override {}
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, ExitAdvice &out) override {
                out.Reset(); out.exit_now = true; out.reason = XR_Reverse;
                out.reverse_side = ES_Short; out.reverse_sl_dist = 4.0;
                out.reverse_tp_dist = 8.0; out.reverse_strength = 80;
                out.strategy_tag = "REV116";
                return true;
            }
        };
        struct CFreeOnClose116 : public CPlatformAdapterDecorator {
            RetInfo ClosePosition(const ulong tk, const int dev) override {
                RetInfo r = CPlatformAdapterDecorator::ClosePosition(tk, dev);
                if (r.code == RC_OK) g_env().margin_free = 2000.0; // broker frees margin on close
                return r;
            }
        };
        Signals_ClearAll(); CRevExit116 rx116; Signals_RegisterExit(&rx116);
        KernelConfig kc116; kc116.Reset(); kc116.symbol = "MES"; kc116.timeframe = TF_M15;
        kc116.persist_state = false; kc116.start_paused = false; kc116.asset_class = AC_Futures;
        kc116.risk_per_trade_pct = 2.0; kc116.min_rr = 1.0; kc116.max_margin_pct = 50.0;
        kc116.exec_pol.max_spread_pts = 10.0;
        CFreeOnClose116 foc116;
        bool rev_sized_ok = false;
        { CScopedAdapter sc(foc116);
          Kernel_Init(kc116); Kernel_Tick();
          rev_sized_ok = (g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_SELL);
          Kernel_Deinit(0); }
        Signals_ClearAll();

        // (c) REV-13: ValidateInputs rejects bad TZ offset, bad FriFlatten typo, AMP flatten > 16:00 CT, and AMP bad cutoff.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        bool v_tz = CheckInvalidInput(INP_MarketTzOffsetMin, -900);
        INP_MarketFriFlatten = "15.45"; bool v_fri = !ValidateInputs(); INP_MarketFriFlatten = "";
        INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true; INP_AMPFlatten = "16:30";
        bool v_amp_flt = !ValidateInputs();
        INP_AMPFlatten = "15:45"; INP_AMPApplyMarginCutoff = false;
        INP_MarketUseDailyBreak = true; INP_MarketBreakStart = "16:00"; INP_MarketBreakEnd = "17:00";
        INP_MarketUseEntryCutoff = true; INP_MarketEntryCutoff = "16:30";
        bool v_amp_cut = !ValidateInputs();
        INP_AMPEnable = false; INP_AMPApplyMarginCutoff = true; INP_MarketUseEntryCutoff = false; INP_MarketUseDailyBreak = false;
        bool val_ok = (v_tz && v_fri && v_amp_flt && v_amp_cut && ValidateInputs());

        // (d) REV-25: Live AMP_CME_MES_Live.set core settings pass ValidateInputs().
        INP_KernelAssetClass = AC_Futures; INP_KernelDistanceUnit = DU_Ticks;
        INP_ExecPreferredFilling = ORDER_FILLING_IOC;
        INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true; INP_AMPEntryCutoff = "15:30"; INP_AMPFlatten = "15:45";
        INP_AMPServerToCTOffsetMin = -360; INP_AMPMarginSafetyMult = 2.0; INP_AMPMinMarginPerCtr = 40.0;
        INP_MarketEarlyCloseDates = "2027-01-18=11:45,2027-02-15=11:45,2027-05-31=11:45,2027-06-18=11:45,2027-07-05=11:45,2027-09-06=11:45,2027-11-25=11:45,2027-11-26=11:45";
        bool preset_amp_ok = ValidateInputs();

        // (e) REV-27: Kernel_OnTradeEvent ignores foreign symbol events without calling GetDealInfo or marking dirty.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        KernelConfig kc116e; kc116e.Reset(); kc116e.symbol = "MES"; kc116e.timeframe = TF_M15; kc116e.persist_state = false;
        Kernel_Init(kc116e);
        ReconcileReport rr116e; Exec_Reconcile(rr116e); // clears dirty
        TradeEvent fev; fev.Reset(); fev.type = TE_OrderChanged; fev.symbol = "MNQ";
        Kernel_OnTradeEvent(fev);
        bool foreign_ignored = !Exec_IsDirty();
        Kernel_Deinit(0);

        ECheck(cooldown_ok && stale_drop_ok && rev_sized_ok && val_ok && preset_amp_ok && foreign_ignored,
               "E2E-116: retry cooldown/SL-cross drop, reversal margin refresh, ValidateInputs/AMP preset, foreign event filter");
    }

    // 117. Option 1B strategy selector (INP_StrategyId) & StrategyInputs split:
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_StrategyId = STRAT_EMA_CROSS;
        INP_KernelSymbol = "EURUSD"; INP_KernelTimeframe = PERIOD_H1;
        INP_KernelUseTimer = false; INP_KernelPersistState = false;
        INP_ExitMaxHoldBars = 120;
        bool valid_ok = (ValidateInputs() && OnInit() == INIT_SUCCEEDED &&
                         Signals_EntryBlockCount() == 1 && Signals_ExitBlockCount() == 2);
        OnDeinit(0);

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Unbind();
        Signals_ClearAll();
        INP_StrategyId = (ENUM_StrategyId)99;
        bool bad_val_ok = (!ValidateInputs() &&
                           OnInit() == INIT_PARAMETERS_INCORRECT &&
                           !Platform_HasAdapter() &&
                           Signals_EntryBlockCount() == 0);
        bool bad_reg_ok = (!RegisterActiveStrategy((ENUM_StrategyId)99, TSB_MAGIC_BASE) &&
                           Signals_EntryBlockCount() == 0);
        INP_StrategyId = STRAT_EMA_CROSS;
        PlatformMT5_Bind();
        ECheck(valid_ok && bad_val_ok && bad_reg_ok,
               "E2E-117: Option 1B INP_StrategyId dispatches STRAT_EMA_CROSS and rejects invalid ID cleanly");
    }

    // 118. Six-Block Framework (STRAT_SIX_BLOCK), CCompositeStrategy dispatch, V2.4c Block 6 & Soft Brake persistence:
    {
        // (a) Single-edge STRAT_SIX_BLOCK with V2.4c Block 6 settings enabled
        ResetEnv("M6E", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().is_tester = 0;
        g_env().equity = 15000.0; g_env().balance = 15000.0; g_env().margin_free = 15000.0;
        INP_StrategyId                 = STRAT_SIX_BLOCK;
        INP_S6BEdgeId                  = S6B_EDGE_DONCHIAN;
        INP_S6BSecondaryEdgeId         = -1;
        INP_S6BSLATRMult               = 2.0;
        INP_KernelSymbol               = "M6E";
        INP_KernelTimeframe            = PERIOD_D1;
        INP_KernelUseTimer             = false;
        INP_KernelPersistState         = true;
        INP_ExitMaxHoldBars            = 120;
        INP_StateMaxDailyDDPct         = 5.0;
        INP_StateMaxTotalDDPct         = 25.0;
        INP_StateSoftBrakeDDPct        = 8.0;
        INP_StateSoftBrakeResetPct     = 4.0;
        INP_RiskPerTradePct            = 2.25;
        INP_RiskSizingMode             = SM_ThreeZone;
        INP_RiskMaxSingleTradePct      = 6.0;
        INP_RiskQuietFloorUSD          = 90.0;
        INP_RiskRoundNearestInt        = true;
        INP_RiskMaxPosMarginPct        = 25.0;
        INP_PortfolioMaxOpenRiskPct    = 12.0;
        INP_PortfolioSector            = SEC_FX;
        INP_PortfolioUsdFxDir          = 1;
        INP_PortfolioClampToFit        = true;
        INP_PortfolioMaxTotalMarginPct = 50.0;
        INP_PortfolioMaxUsdFxRiskPct   = 4.0;
        INP_PortfolioMaxAgRiskPct      = 4.0;
        INP_PortfolioMaxAgOpenCount    = 1;
        INP_PortfolioCoordEnable       = true;
        bool s6b_single_ok = (ValidateInputs() && OnInit() == INIT_SUCCEEDED &&
                              Signals_EntryBlockCount() == 1 && Signals_ExitBlockCount() == 2);

        // (d) Soft Brake hysteresis (-8% trip, -6% hold) survives save/load restart and clears at -3%
        State_UpdateAccount(13700.0, g_env().server_time + 60); // -8.67% DD
        bool sb_tripped = State_IsSoftBrakeActive() && State_HasHealth((uint)HF_SoftBrakeActive);
        Kernel_SaveState(true);
        OnDeinit(0);

        g_env().equity = 13700.0; g_env().balance = 13700.0; g_env().margin_free = 13700.0;
        State_Init(StateConfig{}, 15000.0, g_env().server_time + 120);
        bool sb_before_load = !State_IsSoftBrakeActive();
        bool sb_reload_ok = (OnInit() == INIT_SUCCEEDED && State_IsSoftBrakeActive() &&
                             State_HasHealth((uint)HF_SoftBrakeActive));
        State_UpdateAccount(14100.0, g_env().server_time + 180); // -6.00% DD -> stays ON
        bool sb_hold_ok = State_IsSoftBrakeActive();
        State_UpdateAccount(14550.0, g_env().server_time + 240); // -3.00% DD -> clears OFF
        bool sb_clear_ok = (!State_IsSoftBrakeActive() && !State_HasHealth((uint)HF_SoftBrakeActive));
        // Clean up persisted state file before OnDeinit unbinds CStateStoreMT5
        StateStore_Remove(Kernel_StateKey("M6E", TSB::MagicBase(INP_KernelMagicBase)));
        OnDeinit(0);

        // (b) Dual-sleeve composite mode (CALENDAR_TOM + DONCHIAN under single magic)
        INP_KernelPersistState = false;
        INP_S6BEdgeId          = S6B_EDGE_CALENDAR_TOM;
        INP_S6BSecondaryEdgeId = (int)S6B_EDGE_DONCHIAN;
        bool s6b_comp_ok = (ValidateInputs() && OnInit() == INIT_SUCCEEDED &&
                            Signals_EntryBlockCount() == 1 && Signals_ExitBlockCount() == 2 &&
                            g_strategy_composite.ChildCount() == 2);
        OnDeinit(0);

        // (c) Invalid Six-Block inputs rejected cleanly
        INP_S6BSecondaryEdgeId = 99;
        bool bad_sec_ok = !ValidateInputs();
        INP_S6BSecondaryEdgeId = -1;
        INP_S6BSLATRMult = 0.0;
        bool bad_sl_ok = !ValidateInputs();

        // Restore ALL modified globals back to exact v4.5 defaults for golden backtests
        INP_StrategyId                 = STRAT_EMA_CROSS;
        INP_S6BEdgeId                  = S6B_EDGE_DONCHIAN;
        INP_S6BSecondaryEdgeId         = -1;
        INP_S6BSLATRMult               = 2.0;
        INP_KernelSymbol               = "";
        INP_KernelTimeframe            = PERIOD_CURRENT;
        INP_KernelUseTimer             = true;
        INP_KernelPersistState         = true;
        INP_ExitMaxHoldBars            = 240;
        INP_StateMaxDailyDDPct         = 3.0;
        INP_StateMaxTotalDDPct         = 8.0;
        INP_StateSoftBrakeDDPct        = 0.0;
        INP_StateSoftBrakeResetPct     = 4.0;
        INP_RiskPerTradePct            = 0.5;
        INP_RiskSizingMode             = SM_Floor;
        INP_RiskMaxSingleTradePct      = 0.0;
        INP_RiskQuietFloorUSD          = 0.0;
        INP_RiskRoundNearestInt        = false;
        INP_RiskMaxPosMarginPct        = 0.0;
        INP_PortfolioMaxOpenRiskPct    = 2.0;
        INP_PortfolioSector            = SEC_Other;
        INP_PortfolioUsdFxDir          = 0;
        INP_PortfolioClampToFit        = false;
        INP_PortfolioMaxTotalMarginPct = 0.0;
        INP_PortfolioMaxUsdFxRiskPct   = 0.0;
        INP_PortfolioMaxAgRiskPct      = 0.0;
        INP_PortfolioMaxAgOpenCount    = 0;
        INP_PortfolioCoordEnable       = false;
        g_env().is_tester              = 1;

        ECheck(s6b_single_ok && sb_tripped && sb_before_load && sb_reload_ok &&
               sb_hold_ok && sb_clear_ok && s6b_comp_ok && bad_sec_ok && bad_sl_ok,
               "E2E-118: Six-Block single/composite dispatch, invalid input checks & Soft Brake persistence");
    }

    // 119. PR #15 review regressions: SoftBrake/UsdFxDir/SixBlock HHMM validation,
    //      single-chart local exposure caps (coord_enable=false), and coordinator heartbeat throttling.
    {
        INP_StrategyId = STRAT_SIX_BLOCK;
        INP_S6BEdgeId = S6B_EDGE_DONCHIAN;
        INP_S6BSecondaryEdgeId = -1;
        INP_StateSoftBrakeDDPct = 8.0;
        INP_StateSoftBrakeResetPct = 8.0;
        bool bad_sb_eq = !ValidateInputs();
        INP_StateSoftBrakeResetPct = 9.0;
        bool bad_sb_gt = !ValidateInputs();
        INP_StateSoftBrakeResetPct = 4.0;
        INP_PortfolioUsdFxDir = 2;
        bool bad_fx_dir = !ValidateInputs();
        INP_PortfolioUsdFxDir = 0;
        INP_S6BMinRelVol = -0.1;
        bool bad_rv = !ValidateInputs();
        INP_S6BMinRelVol = 1.2;
        INP_S6BSessionStartHM = 2599;
        bool bad_hm1 = !ValidateInputs();
        INP_S6BSessionStartHM = 100;
        INP_S6BSessionEndHM = 2401;
        bool bad_hm2 = !ValidateInputs();
        INP_S6BSessionEndHM = 1400;
        INP_S6BCLVThreshold = 1.5;
        bool bad_clv = !ValidateInputs();
        INP_S6BCLVThreshold = 0.2;
        INP_S6BTOMShortInWD = 0;
        bool bad_tom = !ValidateInputs();
        INP_S6BTOMShortInWD = 1;
        bool val_ok = (bad_sb_eq && bad_sb_gt && bad_fx_dir && bad_rv && bad_hm1 && bad_hm2 && bad_clv && bad_tom && ValidateInputs());

        // Coordinator heartbeat throttling via spy IAccountCoordinator
        struct CCoordSpy119 : public IAccountCoordinator {
            int pub_calls = 0;
            double last_margin = 0.0;
            int last_fx = 0;
            bool PublishSlot(const string account_id, const CoordExposure &slot) override {
                pub_calls++; last_margin = slot.margin_usd; last_fx = slot.usd_fx_dir; return true;
            }
            bool RemoveSlot(const string account_id, const string slot_key) override { return true; }
            bool ReadAccountTotals(const string account_id, const string exclude_slot_key,
                                   const datetime now, const int ttl_sec, CoordTotals &out_totals) override {
                out_totals.Reset(); return true;
            }
        };
        ResetEnv("M6E", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.0001;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 12.0;
        g_env().margin_per_lot = 231.0;
        g_env().equity = 15000.0; g_env().balance = 15000.0; g_env().margin_free = 15000.0;
        g_env().bid = 1.1000; g_env().ask = 1.1001;
        CCoordSpy119 spy;
        Coord_Set(&spy);
        INP_KernelSymbol = "M6E"; INP_KernelTimeframe = PERIOD_D1;
        INP_KernelPersistState = false; INP_KernelUseTimer = false; INP_KernelStartPaused = false;
        INP_PortfolioCoordEnable = true; INP_PortfolioCoordTTLSec = 120;
        INP_PortfolioSector = SEC_FX; INP_PortfolioUsdFxDir = 1;
        KernelConfig k119; BuildKernelConfig(k119);
        Signals_ClearAll();
        Kernel_Init(k119);
        datetime t_hb = g_env().server_time;
        MockOrd po119; po119.ticket = 11901; po119.symbol = "M6E"; po119.type = ORDER_TYPE_BUY_LIMIT;
        po119.volume = 2.0; po119.price_open = 1.0900; po119.sl = 1.0800; po119.magic = 900001;
        g_env().orders.push_back(po119);
        ReconcileReport rep119; Exec_Reconcile(rep119);
        Kernel_RefreshCoordinatorHeartbeat("M6E", t_hb);
        int c1 = spy.pub_calls; double m1 = spy.last_margin; int fx1 = spy.last_fx;
        Kernel_RefreshCoordinatorHeartbeat("M6E", t_hb + 2);
        int c2 = spy.pub_calls;
        Kernel_RefreshCoordinatorHeartbeat("M6E", t_hb + 35); // > max(5, 120/4)=30
        int c3 = spy.pub_calls;
        Kernel_RefreshCoordinatorHeartbeat("M6E", t_hb + 36, true);
        int c4 = spy.pub_calls;
        bool hb_ok = (c1 == 1 && c2 == 1 && c3 == 2 && c4 == 3 &&
                      MathAbs(m1 - 462.0) < 1e-6 && fx1 == 1);
        Kernel_Deinit(0);
        Coord_Clear();

        // Single-chart (coord_enable=false) local FX & margin caps block new signal via RuntimeKernel
        ResetEnv("M6E", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 1;
        g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.0001;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 12.0;
        g_env().margin_per_lot = 2500.0;
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;
        g_env().bid = 1.1000; g_env().ask = 1.1001;
        g_env().bars.clear();
        datetime bt119 = g_env().server_time;
        for (int i = 0; i < 10; ++i) {
            MqlRates r; r.time = bt119 - i * 86400; r.open = 1.1000; r.high = 1.1010; r.low = 1.0990; r.close = 1.1000; r.tick_volume = 100; r.real_volume = 100; r.spread = 1;
            g_env().bars.push_back(r);
        }
        struct CLongOnce119 : public IEntrySignalBlock {
            string Name() override { return "LONG_ONCE_119"; }
            int RequiredBars() override { return 5; }
            void Reset() override {}
            bool Evaluate(const string s, const Timeframe tf, const MarketSnapshot &mkt, const MqlArray<Bar> &b, EntrySignal &out) override {
                out.Reset(); out.symbol = s; out.strategy_tag = "LONG_ONCE_119"; out.side = ES_Long; out.order_kind = OK_Market;
                out.entry_price = mkt.ask; out.sl_price = mkt.ask - 0.0080; out.strength_0_100 = 80; return true;
            }
        };
        CLongOnce119 sig119;
        MockPos ex119; ex119.ticket = 11910; ex119.position_id = 11910; ex119.symbol = "M6E";
        ex119.type = POSITION_TYPE_BUY; ex119.volume = 2.0; ex119.open_price = 1.1000; ex119.sl = 1.0920;
        ex119.magic = 900001; // 2 * $100 = $200 risk, 2 * $2500 = $5000 margin (50% of $10k)
        g_env().positions.push_back(ex119);
        INP_StrategyId = STRAT_SIX_BLOCK;
        INP_KernelSymbol = "M6E"; INP_KernelTimeframe = PERIOD_D1; INP_KernelStartPaused = false;
        INP_PortfolioCoordEnable = false; INP_PortfolioMaxConcurrent = 5; INP_PortfolioMaxPerSymbol = 5;
        INP_PortfolioMaxOpenRiskPct = 12.0; INP_PortfolioMaxTotalMarginPct = 50.0;
        INP_PortfolioSector = SEC_FX; INP_PortfolioUsdFxDir = 1; INP_PortfolioMaxUsdFxRiskPct = 4.0;
        INP_PortfolioClampToFit = false; INP_RiskSizingMode = SM_ThreeZone;
        INP_RiskPerTradePct = 2.25; INP_RiskMaxSingleTradePct = 6.0; INP_RiskQuietFloorUSD = 50.0;
        INP_RiskRequireIntVol = true; INP_MinRiskReward = 0.0; INP_RiskMinStopPts = 0.0;
        INP_RiskRoundTurnCost = 1.50; INP_ExecMaxSpreadPts = 10.0;
        BuildKernelConfig(k119);
        Signals_ClearAll();
        Signals_RegisterEntry(GetPointer(sig119));
        Kernel_Init(k119);
        int sends_before119 = g_env().send_calls;
        Kernel_Tick();
        bool local_cap_ok = (g_env().send_calls == sends_before119 && g_env().positions.size() == 1);
        Kernel_Deinit(0);
        Signals_ClearAll();

        // Restore ALL modified globals back to exact v4.5 defaults
        INP_StrategyId                 = STRAT_EMA_CROSS;
        INP_S6BEdgeId                  = S6B_EDGE_DONCHIAN;
        INP_S6BSecondaryEdgeId         = -1;
        INP_S6BMinRelVol               = 1.2;
        INP_S6BSessionStartHM          = 100;
        INP_S6BSessionEndHM            = 1400;
        INP_S6BCLVThreshold            = 0.2;
        INP_S6BTOMShortInWD            = 1;
        INP_KernelSymbol               = "";
        INP_KernelTimeframe            = PERIOD_CURRENT;
        INP_KernelUseTimer             = true;
        INP_KernelPersistState         = true;
        INP_KernelStartPaused          = true;
        INP_StateSoftBrakeDDPct        = 0.0;
        INP_StateSoftBrakeResetPct     = 4.0;
        INP_RiskPerTradePct            = 0.5;
        INP_MinRiskReward              = 1.5;
        INP_RiskMinStopPts             = 10.0;
        INP_RiskRequireIntVol          = false;
        INP_RiskRoundTurnCost          = 0.0;
        INP_RiskSizingMode             = SM_Floor;
        INP_RiskMaxSingleTradePct      = 0.0;
        INP_RiskQuietFloorUSD          = 0.0;
        INP_PortfolioMaxConcurrent     = 1;
        INP_PortfolioMaxPerSymbol      = 1;
        INP_PortfolioMaxOpenRiskPct    = 2.0;
        INP_PortfolioSector            = SEC_Other;
        INP_PortfolioUsdFxDir          = 0;
        INP_PortfolioClampToFit        = false;
        INP_PortfolioMaxTotalMarginPct = 0.0;
        INP_PortfolioMaxUsdFxRiskPct   = 0.0;
        INP_PortfolioCoordEnable       = false;
        INP_PortfolioCoordTTLSec       = 120;
        INP_ExecMaxSpreadPts           = 30.0;
        g_env().is_tester              = 1;

        ECheck(val_ok && hb_ok && local_cap_ok,
               "E2E-119: Validation hardening, coordinator heartbeat throttle & single-chart local caps");
    }

    // 120. Pass-2 review: INP_PMTrailATRTF (H4 ATR on H1 chart), ExitAdvice.suppress_trail,
    //      KILL_ACTIVE coordinator heartbeat refresh, and SM_Floor compute_unit_margin cap.
    {
        // 120a. ValidateInputs rejects invalid INP_PMTrailATRTF and accepts PERIOD_H4
        auto orig_tr_tf = INP_PMTrailATRTF;
        INP_PMTrailATRTF = static_cast<ENUM_TIMEFRAMES>(99999);
        bool bad_tr_tf = !ValidateInputs();
        INP_PMTrailATRTF = PERIOD_H4;
        bool good_tr_tf = ValidateInputs();
        INP_PMTrailATRTF = orig_tr_tf;

        // 120b. PM_Step uses H4 ATR (0.0040) instead of H1 ATR (0.0005) when trail_atr_tf = TF_H4
        struct CH4VsH1Adapter120 : public CPlatformAdapterDecorator {
            datetime base_t = 0;
            int CopyBars(const string s, const Timeframe tf, const int cnt, MqlArray<Bar> &out) override {
                if (cnt <= 0) return 0;
                int n = cnt;
                out.resize(n);
                int sec = (tf == TF_H4 ? 14400 : 3600);
                double rng = (tf == TF_H4 ? 0.0040 : 0.0005);
                for (int i = 0; i < n; ++i) {
                    out[i].time = base_t - static_cast<datetime>(i * sec);
                    out[i].open = 1.10000;
                    out[i].high = 1.10000 + rng * 0.5;
                    out[i].low  = 1.10000 - rng * 0.5;
                    out[i].close = 1.10000;
                    out[i].volume = 100;
                    out[i].spread = 1;
                }
                return n;
            }
            datetime GetBarTime(const string s, const Timeframe tf, const int shift) override {
                int sec = (tf == TF_H4 ? 14400 : 3600);
                return base_t - static_cast<datetime>(shift * sec);
            }
        };
        struct CSuppressTrailExit120 : public IExitSignalBlock {
            string Name() override { return "SUPPRESS_TRAIL_120"; }
            int RequiredBars() override { return 5; }
            void Reset() override {}
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, ExitAdvice &out) override {
                out.Reset();
                out.suppress_trail = true;
                return false;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 1.10500; g_env().ask = 1.10510;
        datetime bt120 = 1735689600;
        g_env().server_time = bt120 + 60;
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); Signals_ClearAll(); State_Init(StateConfig());
        MarketConfig mcfg120; mcfg120.Reset(); Market_Configure(mcfg120);
        ExecPolicy pol120; pol120.Reset();
        Exec_SetPolicy(pol120);
        MockPos p120; p120.ticket = 12001; p120.position_id = 12001; p120.symbol = "EURUSD";
        p120.type = POSITION_TYPE_BUY; p120.volume = 0.1; p120.open_price = 1.10000; p120.sl = 1.09000; p120.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(p120);
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport rr120; Exec_Reconcile(rr120);
        CH4VsH1Adapter120 adp120; adp120.base_t = bt120;
        IPlatformAdapter *orig120 = g_platform_adapter;
        adp120.SetInner(orig120);
        Platform_SetAdapter(GetPointer(adp120));
        MarketSnapshot m120; Market_Snapshot("EURUSD", m120, bt120 + 60);
        PMConfig pmc120; pmc120.Reset();
        pmc120.trail.mode = PM_TRAIL_ATR; pmc120.trail.be_trigger_r = 0.0;
        pmc120.trail.atr_mult = 1.0; pmc120.trail.min_move_pts = 1.0;
        pmc120.trail.modify_throttle_sec = 0; pmc120.trail.max_spread_pts = 40.0;
        pmc120.trail_atr_period = 14; pmc120.trail_atr_tf = TF_H4;
        PMStepResult res120;
        PM_Step("EURUSD", TF_H1, m120, bt120 + 60, pmc120, res120);
        const double sl_after_h4 = (g_env().positions.empty() ? -1.0 : g_env().positions[0].sl);
        bool h4_atr_ok = (res120.trails_executed == 1 && sl_after_h4 > 0.0 &&
                          MathAbs(sl_after_h4 - 1.10100) < 1e-5);
        // Now register suppress_trail exit block and verify no further SL tighten at higher price
        CSuppressTrailExit120 sup120;
        Signals_RegisterExit(GetPointer(sup120));
        g_env().bid = 1.10800; g_env().ask = 1.10810;
        Market_Snapshot("EURUSD", m120, bt120 + 120);
        PMStepResult res120s;
        PM_Step("EURUSD", TF_H1, m120, bt120 + 120, pmc120, res120s);
        const double sl_after_sup = (g_env().positions.empty() ? -1.0 : g_env().positions[0].sl);
        bool suppress_ok = (res120s.trails_executed == 0 && sl_after_sup > 0.0 &&
                            MathAbs(sl_after_sup - 1.10100) < 1e-5);
        Platform_SetAdapter(orig120);
        Signals_ClearAll();

        // 120c. KILL_ACTIVE still refreshes coordinator heartbeat while broker session is closed
        struct CCoordSpy120 : public IAccountCoordinator {
            int pub_calls = 0;
            bool PublishSlot(const string, const CoordExposure&) override { pub_calls++; return true; }
            bool RemoveSlot(const string, const string) override { return true; }
            bool ReadAccountTotals(const string, const string, const datetime, const int, CoordTotals &out) override { out.Reset(); return true; }
        };
        ResetEnv("M6E", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.0001;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25; g_env().margin_per_lot = 231.0;
        g_env().bid = 1.1000; g_env().ask = 1.1001;
        g_env().use_day_sessions = true; // no sessions populated -> broker_session_open=false (closed)
        g_env().server_time = bt120 + 60;
        CCoordSpy120 spy120;
        Coord_Set(&spy120);
        INP_KernelSymbol = "M6E"; INP_KernelTimeframe = PERIOD_D1;
        INP_KernelPersistState = false; INP_KernelUseTimer = false; INP_KernelStartPaused = false;
        INP_PortfolioCoordEnable = true; INP_PortfolioCoordTTLSec = 120;
        KernelConfig k120; BuildKernelConfig(k120);
        Kernel_Init(k120);
        MockPos kp120; kp120.ticket = 12002; kp120.position_id = 12002; kp120.symbol = "M6E";
        kp120.type = POSITION_TYPE_BUY; kp120.volume = 1.0; kp120.open_price = 1.1000; kp120.sl = 1.0920; kp120.magic = 900001;
        g_env().positions.push_back(kp120);
        ReconcileReport krr120; Exec_Reconcile(krr120);
        Kernel_TriggerKill("TEST_KILL_HB");
        int pub_before120 = spy120.pub_calls;
        Kernel_Tick();
        g_env().server_time += 40;
        Kernel_Tick();
        bool kill_hb_ok = (spy120.pub_calls > pub_before120);
        Kernel_Deinit(0);
        Coord_Clear();

        // 120d. SM_Floor + max_margin_usage_pct=0 + portfolio_max_total_margin_pct=10 enforces margin cap
        ResetEnv("M6E", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 1;
        g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.0001;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 12.0;
        g_env().margin_per_lot = 1500.0;
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;
        g_env().bid = 1.1000; g_env().ask = 1.1001;
        g_env().bars.clear();
        for (int i = 0; i < 10; ++i) {
            MqlRates r; r.time = bt120 - i * 86400; r.open = 1.1000; r.high = 1.1010; r.low = 1.0990; r.close = 1.1000; r.tick_volume = 100; r.real_volume = 100; r.spread = 1;
            g_env().bars.push_back(r);
        }
        struct CLong120 : public IEntrySignalBlock {
            string Name() override { return "LONG_120"; }
            int RequiredBars() override { return 5; }
            void Reset() override {}
            bool Evaluate(const string s, const Timeframe tf, const MarketSnapshot &mkt, const MqlArray<Bar> &b, EntrySignal &out) override {
                out.Reset(); out.symbol = s; out.strategy_tag = "LONG_120"; out.side = ES_Long; out.order_kind = OK_Market;
                out.entry_price = mkt.ask; out.sl_price = mkt.ask - 0.0080; out.strength_0_100 = 80; return true;
            }
        };
        CLong120 sig120;
        INP_KernelSymbol = "M6E"; INP_KernelTimeframe = PERIOD_D1; INP_KernelStartPaused = false;
        INP_RiskSizingMode = SM_Floor; INP_RiskPerTradePct = 1.0; INP_MinRiskReward = 0.0;
        INP_RiskMinStopPts = 0.0; INP_RiskMaxMarginPct = 0.0; INP_RiskRequireIntVol = true;
        INP_PortfolioCoordEnable = false; INP_PortfolioClampToFit = false;
        INP_PortfolioMaxTotalMarginPct = 10.0; // $1000 cap vs $1500/lot -> must reject!
        INP_ExecMaxSpreadPts = 10.0;
        BuildKernelConfig(k120);
        Signals_ClearAll();
        Signals_RegisterEntry(GetPointer(sig120));
        Kernel_Init(k120);
        int sends_before120 = g_env().send_calls;
        Kernel_Tick();
        bool floor_mg_ok = (g_env().send_calls == sends_before120 && g_env().positions.empty());
        Kernel_Deinit(0);
        Signals_ClearAll();

        // Restore ALL modified globals back to exact v4.5 defaults
        INP_KernelSymbol               = "";
        INP_KernelTimeframe            = PERIOD_CURRENT;
        INP_KernelUseTimer             = true;
        INP_KernelPersistState         = true;
        INP_KernelStartPaused          = true;
        INP_RiskPerTradePct            = 0.5;
        INP_MinRiskReward              = 1.5;
        INP_RiskMinStopPts             = 10.0;
        INP_RiskMaxMarginPct           = 50.0;
        INP_RiskRequireIntVol          = false;
        INP_RiskSizingMode             = SM_Floor;
        INP_PortfolioClampToFit        = false;
        INP_PortfolioMaxTotalMarginPct = 0.0;
        INP_PortfolioCoordEnable       = false;
        INP_PortfolioCoordTTLSec       = 120;
        INP_PMTrailATRTF               = PERIOD_CURRENT;
        INP_ExecMaxSpreadPts           = 30.0;
        g_env().is_tester              = 1;

        if (!(bad_tr_tf && good_tr_tf && h4_atr_ok && suppress_ok && kill_hb_ok && floor_mg_ok)) {
            std::printf("  [INFO] E2E-120 bad_tr_tf=%d good_tr_tf=%d h4_atr_ok=%d (trails=%d sl=%.5f) suppress_ok=%d (trails=%d sl=%.5f) kill_hb_ok=%d (pub=%d before=%d) floor_mg_ok=%d\n",
                        bad_tr_tf, good_tr_tf, h4_atr_ok, res120.trails_executed, sl_after_h4,
                        suppress_ok, res120s.trails_executed, sl_after_sup,
                        kill_hb_ok, spy120.pub_calls, pub_before120, floor_mg_ok);
        }
        ECheck(bad_tr_tf && good_tr_tf && h4_atr_ok && suppress_ok && kill_hb_ok && floor_mg_ok,
               "E2E-120: INP_PMTrailATRTF H4 ATR, suppress_trail, KILL_ACTIVE heartbeat & SM_Floor unit margin cap");
    }
}


struct BTResult {
    string label;
    string tf_name;
    int bars = 0;
    int trades = 0;
    int wins = 0;
    int losses = 0;
    double gross_win = 0.0;
    double gross_loss = 0.0;
    double net_pnl = 0.0;
    double max_dd_pct = 0.0;
    int trails = 0;
    int errors = 0;
    int break_breaches = 0;
    int orphan_tp_orders = 0;
    bool ok_life = false;
    bool ok_trades = false;
};

static void DrainTradeTransactions(size_t& last_seen_all) {
    while (last_seen_all < g_env().all_deals_log.size()) {
        MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD;
        tx.deal = g_env().all_deals_log[last_seen_all++];
        MqlTradeRequest tr; MqlTradeResult tres;
        OnTradeTransaction(tx, tr, tres);
    }
}

// Deterministic 3-week M15 CME Globex MES bar generator (0.25 ticks, Sun 17:00 CT open, 16:00-17:00 break, real_volume).
static std::vector<MqlRates> GenerateCMEGlobexMESBars(datetime start_mon_0000_ct, int weeks) {
    std::vector<MqlRates> asc;
    double px = 5000.00;
    int bar_idx = 0;
    for (int d = -1; d < weeks * 7; ++d) {
        datetime day0 = start_mon_0000_ct + static_cast<datetime>(d) * 86400;
        int dow = TSB::DayOfWeek(day0); // 0=Sun..6=Sat
        if (dow == 6) continue;
        for (int m = 0; m < 1440; m += 15) {
            if (dow == 0 && m < 17 * 60) continue;           // Sun opens 17:00 CT
            if (dow == 5 && m >= 16 * 60) continue;          // Fri closes 16:00 CT
            if (m >= 16 * 60 && m < 17 * 60) continue;       // Daily maintenance break 16:00-17:00 CT
            bool is_rth = (m >= 8 * 60 + 30 && m < 15 * 60);
            double wave = std::sin(bar_idx * 0.14) * 3.5 + std::sin(bar_idx * 0.035) * 6.0;
            double drift = wave * (is_rth ? 0.65 : 0.30);
            double amp = (is_rth ? 5.5 : 2.5);
            double open = std::round(px * 4.0) / 4.0;
            double close = std::round((open + drift) * 4.0) / 4.0;
            double high = std::round((std::max(open, close) + amp) * 4.0) / 4.0;
            double low  = std::round((std::min(open, close) - amp) * 4.0) / 4.0;
            MqlRates r;
            r.time = day0 + m * 60;
            r.open = open; r.high = high; r.low = low; r.close = close;
            r.tick_volume = is_rth ? 450 : 120;
            r.real_volume = is_rth ? 18000 : 3200;
            asc.push_back(r);
            px = close;
            bar_idx++;
        }
    }
    return asc;
}

static BTResult RunRealBacktest(const string& sym,
                                const string& csv_path,
                                ENUM_TIMEFRAMES tf,
                                const string& tf_name,
                                int digits,
                                double point,
                                double tick_size,
                                double tick_value,
                                double spread_pts,
                                int fast_ema,
                                int slow_ema,
                                ENUM_PM_TrailMode trail_mode,
                                bool allow_reverse,
                                bool inject_faults,
                                const string& label) {
    BTResult r;
    r.label = label;
    r.tf_name = tf_name;
    auto asc = LoadCSV(csv_path);
    r.bars = static_cast<int>(asc.size());
    if (r.bars < 200) return r;

    ResetEnv(sym, ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
    g_env().chart_tf = tf;
    g_env().digits = digits;
    g_env().point = point;
    g_env().tick_size = tick_size;
    g_env().tick_value = tick_value;
    g_env().tick_value_loss = tick_value;
    g_env().tick_value_profit = tick_value;
    g_env().stop_level_pts = 10;
    g_env().freeze_level_pts = 5;
    g_env().equity = 10000.0;
    g_env().balance = 10000.0;
    g_env().margin_free = 10000.0;
    g_env().calc_pnl = true;
    g_env().commission_per_lot = 7.0;
    g_env().sim_netting = true;
    g_env().sim_mark_to_market = true;
    g_env().sim_stop_slippage_price = tick_size;

    INP_KernelSymbol = sym;
    INP_KernelTimeframe = tf;
    INP_KernelUseTimer = false;
    INP_KernelEntryOnNewBarOnly = !inject_faults;
    INP_KernelLogToFile = false;
    INP_MarketMaxStaleSec = std::max(3600, PeriodSeconds(tf) * 3);
    INP_StateMaxDailyDDPct = 0.0;
    INP_StateErrorStormCount = inject_faults ? 20 : 5;
    INP_StateLogTelemetry = false;
    INP_EntryEnableEMA = true;
    INP_EntryFastEMA = fast_ema;
    INP_EntrySlowEMA = slow_ema;
    INP_EntryATRPeriod = 14;
    INP_EntryStopATRMult = 2.0;
    INP_EntryTakeATRMult = 3.0;
    INP_EntryStrengthThreshold = 60;
    INP_EntryOncePerBar = true;
    INP_ExitEnableEMACross = true;
    INP_ExitAllowReverse = allow_reverse;
    INP_ExitMaxHoldBars = (tf == PERIOD_D1 ? 60 : 240);
    INP_RiskPerTradePct = 1.0;
    INP_MinRiskReward = 1.4;
    INP_RiskMinStopPts = 5.0;
    INP_RiskMaxMarginPct = 50.0;
    INP_PortfolioMaxConcurrent = 1;
    INP_PortfolioMaxPerSymbol = 1;
    INP_PortfolioAllowHedgingSymbol = false;
    INP_ExecMaxSpreadPts = 80.0;
    INP_ExecMaxRetries = 2;
    INP_ExecRetryBackoffMs = 0;
    INP_PMTrailMode = trail_mode;
    INP_PMBETriggerR = 1.0;
    INP_PMBEBufferPts = 5.0;
    INP_PMMinMovePoints = 20.0;
    INP_PMModifyThrottleSec = 0;
    INP_PMMaxModPerMin = 60;
    INP_PMMaxSpreadForTrail = 80.0;

    const double start_eq = 10000.0;
    const double half_spread = (spread_pts * point) * 0.5;
    const int tf_sec = PeriodSeconds(tf);
    double peak_eq = start_eq;

    OnInit();
    int lookback = std::max(slow_ema * 3 + 20, 120);
    int mods_before = g_env().modify_calls;
    size_t last_seen_all = 0;

    for (int i = lookback; i < r.bars; ++i) {
        const MqlRates& cur = asc[static_cast<size_t>(i)];
        g_env().bars.clear();
        int take = std::min(lookback, i + 1);
        g_env().bars.reserve(static_cast<size_t>(take));
        MqlRates live = cur;
        live.high = cur.open; live.low = cur.open; live.close = cur.open; live.tick_volume = 1;
        g_env().bars.push_back(live);
        for (int s = 1; s < take; ++s) {
            g_env().bars.push_back(asc[static_cast<size_t>(i - s)]);
        }

        if (inject_faults) {
            if (i % 500 == 250) g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
            if (i % 1200 == 600) { OnDeinit(0); OnInit(); }
            g_env().snapshot_fail = (i % 400 == 100);
        } else {
            g_env().snapshot_fail = false;
        }

        // Realistic 4-tick intra-bar OHLC progression (O -> L/H -> H/L -> C) with live forming bar at bars[0].
        bool bull = (cur.close >= cur.open);
        double pts[4] = { cur.open, (bull ? cur.low : cur.high), (bull ? cur.high : cur.low), cur.close };
        int offsets[4] = { 0, tf_sec / 4, tf_sec / 2, std::max(1, tf_sec - 1) };
        double hi_so_far = cur.open, lo_so_far = cur.open;
        for (int k = 0; k < 4; ++k) {
            double px = pts[k];
            if (px > hi_so_far) hi_so_far = px;
            if (px < lo_so_far) lo_so_far = px;
            g_env().bars[0].high = hi_so_far;
            g_env().bars[0].low = lo_so_far;
            g_env().bars[0].close = px;
            double ask_px = (inject_faults && k == 0 && i % 350 == 50) ? (px + 0.00120) : (px + half_spread);
            sim_process_tick(px - half_spread, ask_px, px, cur.time + offsets[k]);
            DrainTradeTransactions(last_seen_all);
            Kernel_Tick();
            DrainTradeTransactions(last_seen_all);
            if (g_env().equity > peak_eq) peak_eq = g_env().equity;
            double dd = (peak_eq - g_env().equity) / peak_eq * 100.0;
            if (dd > r.max_dd_pct) r.max_dd_pct = dd;
        }
    }

    const MqlRates& last = asc.back();
    g_env().snapshot_fail = false;
    sim_process_tick(last.close - half_spread, last.close + half_spread, last.close, last.time + tf_sec);
    PM_ExecuteForcedExit(sym, XR_SessionEnd, "EOT_FLATTEN");
    DrainTradeTransactions(last_seen_all);

    for (const auto& kv : g_env().deals) {
        if (kv.second.entry == DEAL_ENTRY_OUT || kv.second.entry == DEAL_ENTRY_INOUT) {
            r.trades++;
            double pnl = kv.second.profit + (kv.second.commission + kv.second.fee) * 2.0;
            if (pnl >= 0.0) { r.wins++; r.gross_win += pnl; }
            else { r.losses++; r.gross_loss += std::fabs(pnl); }
        }
    }
    r.net_pnl = g_env().balance - start_eq;
    r.trails = g_env().modify_calls - mods_before;
    Telemetry st; State_Get(st);
    r.errors = st.total_errors;
    r.ok_life = (std::isfinite(r.net_pnl) && g_env().positions.empty() && g_env().balance > 0.0 &&
                 (inject_faults || r.errors == 0));
    r.ok_trades = (r.trades > 0);
    OnDeinit(0);
    return r;
}

static BTResult RunCMEFuturesBacktest(bool chaos, ENUM_PM_TrailMode trail_mode, const string& label) {
    BTResult r;
    r.label = label;
    r.tf_name = chaos ? "M15*" : "M15";
    const datetime mon_start = 1736121600; // Mon 2025-01-06 00:00 UTC (=CT for test server_to_ct=0)
    auto asc = GenerateCMEGlobexMESBars(mon_start, 3);
    r.bars = static_cast<int>(asc.size());

    ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
    g_env().is_tester = 0;
    char td_tmpl[] = "/tmp/shatrade_cme_XXXXXX";
    char* td = mkdtemp(td_tmpl);
    g_env().fs_root = td ? string(td) : "";
    g_env().chart_tf = PERIOD_M15;
    g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
    g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25; g_env().tick_value_profit = 1.25;
    g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
    g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
    g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
    g_env().filling_modes = SYMBOL_FILLING_IOC;
    g_env().equity = 25000.0; g_env().balance = 25000.0; g_env().margin_free = 25000.0;
    g_env().calc_pnl = true; g_env().commission_per_lot = 1.24; g_env().fee_per_lot = 0.70;
    g_env().sim_netting = true; g_env().sim_mutate_netting_ticket = chaos;
    g_env().sim_mark_to_market = true; g_env().sim_stop_slippage_price = 0.25;
    g_env().sim_limit_reject_wrong_side = true;
    g_env().limit_partial_fill_ratio = chaos ? 0.5 : 1.0;
    g_env().expiration_time = mon_start + 18 * 86400; // expiry inside week 3
    g_env().use_day_sessions = true;
    g_env().day_sessions[0] = {{17 * 3600, 86400}};
    for (int d = 1; d <= 4; ++d) g_env().day_sessions[d] = {{0, 16 * 3600}, {17 * 3600, 86400}};
    g_env().day_sessions[5] = {{0, 16 * 3600}};

    INP_KernelSymbol = "MES"; INP_KernelTimeframe = PERIOD_M15; INP_KernelUseTimer = false;
    INP_KernelAssetClass = AC_Futures; INP_KernelDistanceUnit = DU_Ticks;
    INP_KernelPersistState = chaos; INP_KernelLogToFile = false;
    INP_MarketMaxStaleSec = 3600;
    INP_StateMaxDailyDDPct = 0.0; INP_StateErrorStormCount = chaos ? 25 : 5; INP_StateLogTelemetry = false;
    INP_EntryEnableEMA = true; INP_EntryFastEMA = 12; INP_EntrySlowEMA = 26; INP_EntryATRPeriod = 14;
    INP_EntryStopATRMult = 1.5; INP_EntryTakeATRMult = 1.8; INP_EntryStrengthThreshold = 60;
    INP_EntryOncePerBar = true; INP_ExitEnableEMACross = true; INP_ExitAllowReverse = false;
    INP_ExitMaxHoldBars = 40;
    INP_RiskPerTradePct = 1.0; INP_MinRiskReward = 1.1; INP_RiskMinStopPts = 4.0;
    INP_RiskMaxMarginPct = 50.0; INP_RiskRequireIntVol = true; INP_RiskRoundTurnCost = 1.94;
    INP_PortfolioMaxConcurrent = 1; INP_PortfolioMaxPerSymbol = 1;
    INP_ExecMaxSpreadPts = 8.0; INP_ExecMaxRetries = 2; INP_ExecRetryBackoffMs = 0;
    INP_PMTrailMode = trail_mode; INP_PMTrailATRPeriod = 14; INP_PMTrailATRMult = 2.0; INP_PMBETriggerR = 1.0; INP_PMBEBufferPts = 2.0; INP_PMModifyThrottleSec = 0; INP_PMMaxModPerMin = 60; INP_PMMinMovePoints = 2.0; INP_PMMaxSpreadForTrail = 8.0;
    INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true;
    INP_AMPEntryCutoff = "15:30";
    INP_AMPFlatten = "15:45";
    INP_MarketExpiryBlockDays = 2; INP_MarketExpiryFlattenHrs = 12;
    INP_AMPServerToCTOffsetMin = 0; INP_AMPMarginSafetyMult = 1.5; INP_AMPMinMarginPerCtr = 50.0;

    const double start_eq = 25000.0;
    double peak_eq = start_eq;
    OnInit();
    int lookback = 100;
    int mods_before = g_env().modify_calls;
    size_t last_seen_all = 0;

    for (int i = lookback; i < r.bars; ++i) {
        const MqlRates& cur = asc[static_cast<size_t>(i)];
        int mod_min = static_cast<int>((cur.time % 86400) / 60);
        // Simulate intraday ($50) -> maintenance ($1500) margin jump from 15:45..17:00 CT.
        g_env().margin_per_lot = (mod_min >= 15 * 60 + 45 && mod_min < 17 * 60) ? 1500.0 : 50.0;

        g_env().bars.clear();
        int take = std::min(lookback, i + 1);
        g_env().bars.reserve(static_cast<size_t>(take));
        MqlRates live = cur; live.high = cur.open; live.low = cur.open; live.close = cur.open;
        g_env().bars.push_back(live);
        for (int s = 1; s < take; ++s) g_env().bars.push_back(asc[static_cast<size_t>(i - s)]);

        if (i % 150 == 75) {
            // Periodic CQG synchronization balance correction deal must be filtered safely.
            ulong sd = 900000 + static_cast<ulong>(i);
            MockDeal corr; corr.ticket = sd; corr.symbol = "MES"; corr.type = DEAL_TYPE_BALANCE;
            corr.magic = 0; corr.position_id = 0; corr.volume = 0.0; corr.profit = 0.50;
            g_env().deals[sd] = corr;
            TradeEvent tev; tev.Reset(); tev.type = TE_DealAdded; tev.deal_ticket = sd;
            Kernel_OnTradeEvent(tev);
        }
        if (chaos && i % 300 == 120) g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        if (chaos && i % 400 == 200) { OnDeinit(0); OnInit(); }

        bool bull = (cur.close >= cur.open);
        double pts[4] = { cur.open, (bull ? cur.low : cur.high), (bull ? cur.high : cur.low), cur.close };
        int offsets[4] = { 0, 225, 450, 899 };
        double hi_s = cur.open, lo_s = cur.open;
        for (int k = 0; k < 4; ++k) {
            double px = pts[k];
            if (px > hi_s) hi_s = px;
            if (px < lo_s) lo_s = px;
            g_env().bars[0].high = hi_s; g_env().bars[0].low = lo_s; g_env().bars[0].close = px;
            sim_process_tick(px, px + 0.25, px, cur.time + offsets[k]);
            DrainTradeTransactions(last_seen_all);
            Kernel_Tick();
            DrainTradeTransactions(last_seen_all);
            if (g_env().equity > peak_eq) peak_eq = g_env().equity;
            double dd = (peak_eq - g_env().equity) / peak_eq * 100.0;
            if (dd > r.max_dd_pct) r.max_dd_pct = dd;
        }
        // Assert no open exposure survives past 15:45 CT flatten into maintenance break (15:45..17:00 CT) or expiry.
        if (mod_min >= 15 * 60 + 45 && mod_min < 17 * 60 && !g_env().positions.empty()) r.break_breaches++;
        if (cur.time >= g_env().expiration_time - 12 * 3600 && !g_env().positions.empty()) r.break_breaches++;
    }

    if (asc.empty()) return r;
    const MqlRates& last = asc.back();
    sim_process_tick(last.close, last.close + 0.25, last.close, last.time + 900);
    PM_ExecuteForcedExit("MES", XR_SessionEnd, "EOT_FLATTEN");
    DrainTradeTransactions(last_seen_all);
    r.orphan_tp_orders = static_cast<int>(g_env().orders.size());
    for (const auto& kv : g_env().deals) {
        if (kv.second.entry == DEAL_ENTRY_OUT || kv.second.entry == DEAL_ENTRY_INOUT) {
            r.trades++;
            double pnl = kv.second.profit + (kv.second.commission + kv.second.fee) * 2.0;
            if (pnl >= 0.0) { r.wins++; r.gross_win += pnl; }
            else { r.losses++; r.gross_loss += std::fabs(pnl); }
        }
    }
    r.net_pnl = g_env().balance - start_eq;
    r.trails = g_env().modify_calls - mods_before;
    Telemetry st; State_Get(st);
    r.errors = st.total_errors;
    r.ok_life = (std::isfinite(r.net_pnl) && g_env().positions.empty() && r.orphan_tp_orders == 0 &&
                 r.break_breaches == 0 && g_env().balance > 0.0 && (chaos || r.errors == 0));
    r.ok_trades = (r.trades > 0);
    OnDeinit(0);
    if (td) std::filesystem::remove_all(td);
    return r;
}

int main() {
    RunScenarios();

    std::fflush(stdout);
    int saved_fd = dup(fileno(stdout));
    FILE* nullf = std::fopen("/dev/null", "w");
    dup2(fileno(nullf), fileno(stdout));

    const string data_dir = "__DATA_DIR__";
    std::vector<BTResult> results;
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_M1.csv",  PERIOD_M1,  "M1",  5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD M1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_M1.csv",  PERIOD_M1,  "M1*", 5, 0.00001, 0.00001, 1.0, 12.0, 12, 26, PM_TRAIL_ATR,     true,  true,  "EURUSD M1  CHAOS+RESTART"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_M15.csv", PERIOD_M15, "M15", 5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD M15 EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_H1.csv",  PERIOD_H1,  "H1",  5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD H1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_H1.csv",  PERIOD_H1,  "H1",  5, 0.00001, 0.00001, 1.0, 12.0, 12, 26, PM_TRAIL_BE_ONLY, true,  false, "EURUSD H1  EMA12/26 BE+Reverse"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_H4.csv",  PERIOD_H4,  "H4",  5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD H4  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_D1.csv",  PERIOD_D1,  "D1",  5, 0.00001, 0.00001, 1.0, 15.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD D1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("GBPUSD", data_dir + "/GBPUSD_H1.csv",  PERIOD_H1,  "H1",  5, 0.00001, 0.00001, 1.0, 15.0, 21, 55, PM_TRAIL_ATR,     false, false, "GBPUSD H1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("USDJPY", data_dir + "/USDJPY_H1.csv",  PERIOD_H1,  "H1",  3, 0.001,   0.001,   0.67,14.0, 21, 55, PM_TRAIL_ATR,     false, false, "USDJPY H1  EMA21/55 ATR-Trail"));
    results.push_back(RunCMEFuturesBacktest(false, PM_TRAIL_NONE, "MES M15 AMP NativeSLTP"));
    results.push_back(RunCMEFuturesBacktest(true,  PM_TRAIL_ATR,  "MES M15 AMP CHAOS+RESTART"));

    std::fflush(stdout);
    dup2(saved_fd, fileno(stdout));
    close(saved_fd);
    std::fclose(nullf);

    std::printf("[BACKTEST] Realistic 4-tick OHLC + Netting + MTM + Stop-Slippage FX & CME MES/AMP results:\n");
    int total_bars = 0, total_trades = 0, total_trails = 0;
    for (const auto& r : results) {
        total_bars += r.bars; total_trades += r.trades; total_trails += r.trails;
        const double pf = (r.gross_loss > 0.0 ? r.gross_win / r.gross_loss : (r.gross_win > 0.0 ? 99.99 : 0.0));
        const double wr = (r.trades > 0 ? 100.0 * r.wins / r.trades : 0.0);
        std::printf("[BACKTEST]   %-30s | bars=%5d trades=%3d W/L=%3d/%3d (%4.1f%%) | Net=%+8.2f | PF=%.2f | MaxDD=%5.2f%% | Trails=%3d | Brk=%d Orph=%d Errs=%d\n",
                    r.label.c_str(), r.bars, r.trades, r.wins, r.losses, wr, r.net_pnl, pf, r.max_dd_pct, r.trails, r.break_breaches, r.orphan_tp_orders, r.errors);
        ECheck(r.ok_life, r.label + ": clean lifecycle, flattened EOT, 0 breaches/orphans");
        ECheck(r.ok_trades, r.label + ": exercised real entry/exit/OMS/TP pipeline");
        // Per-fixture golden regression bands for all 11 backtests (no unguarded runs).
        bool golden_ok = (r.bars >= 1000 && r.break_breaches == 0 && r.orphan_tp_orders == 0 && std::isfinite(r.net_pnl) && r.errors == 0);
        if (r.label == "EURUSD M1  EMA21/55 ATR-Trail")       golden_ok = golden_ok && (r.trades >= 100 && r.trades <= 120 && r.trails >= 35);
        else if (r.label == "EURUSD M1  CHAOS+RESTART")        golden_ok = golden_ok && (r.trades >= 185 && r.trades <= 220 && r.trails >= 70);
        else if (r.label == "EURUSD M15 EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 80  && r.trades <= 100 && r.max_dd_pct < 25.0);
        else if (r.label == "EURUSD H1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 85  && r.trades <= 105 && r.max_dd_pct < 30.0);
        else if (r.label == "EURUSD H1  EMA12/26 BE+Reverse")  golden_ok = golden_ok && (r.trades >= 195 && r.trades <= 230 && r.max_dd_pct < 50.0);
        else if (r.label == "EURUSD H4  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 30  && r.trades <= 42  && r.max_dd_pct < 25.0);
        else if (r.label == "EURUSD D1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 16  && r.trades <= 26  && r.max_dd_pct < 15.0);
        else if (r.label == "GBPUSD H1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 90  && r.trades <= 110 && r.max_dd_pct < 40.0);
        else if (r.label == "USDJPY H1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 100 && r.trades <= 125 && r.max_dd_pct < 40.0);
        else if (r.label == "MES M15 AMP NativeSLTP")          golden_ok = golden_ok && (r.trades >= 10  && r.trades <= 15  && r.net_pnl > 1500.0 && r.max_dd_pct < 2.0);
        else if (r.label == "MES M15 AMP CHAOS+RESTART")       golden_ok = golden_ok && (r.trades >= 8   && r.trades <= 20  && r.trails >= 30 && r.net_pnl > 1500.0 && r.max_dd_pct < 2.0);
        else golden_ok = false;
        ECheck(golden_ok, r.label + ": golden regression band");
    }
    std::printf("[BACKTEST]   TOTALS: %d bars processed, %d trades executed, %d trail/SL modifications\n",
                total_bars, total_trades, total_trails);

    std::printf("E2E_AND_BACKTEST SUMMARY: passed=%d failed=%d -> %s\n",
                g_e2e_pass, g_e2e_fail, (g_e2e_fail == 0 ? "PASS" : "FAIL"));
    return (g_e2e_fail == 0 ? 0 : 1);
}
