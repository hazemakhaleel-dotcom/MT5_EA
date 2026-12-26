#pragma once
#include <algorithm>
#include <climits>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <deque>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

using std::string;
using ulong = uint64_t;
using uint = uint32_t;
using datetime = int64_t;
#ifndef NULL
#define NULL nullptr
#endif
#ifndef ULONG_MAX
#define ULONG_MAX UINT64_MAX
#endif
#define INVALID_HANDLE (-1)

// Minimal dynamic array wrapper matching MQL5 array semantics.
template <typename T>
struct MqlArray {
    // std::vector<bool> returns a proxy bit-reference, breaking T& operator[].
    using storage_type = typename std::conditional<
        std::is_same<T, bool>::value, std::deque<bool>, std::vector<T>>::type;
    storage_type data;
    bool as_series = false;
    MqlArray() = default;
    explicit MqlArray(int n) : data(static_cast<size_t>(std::max(0, n))) {}
    T& operator[](int i) {
        if (i < 0 || static_cast<size_t>(i) >= data.size()) {
            std::fprintf(stderr, "MqlArray OOB: idx=%d size=%zu\n", i, data.size());
            std::abort();
        }
        size_t idx = as_series ? (data.size() - 1 - static_cast<size_t>(i)) : static_cast<size_t>(i);
        return data[idx];
    }
    const T& operator[](int i) const {
        if (i < 0 || static_cast<size_t>(i) >= data.size()) {
            std::fprintf(stderr, "MqlArray const OOB: idx=%d size=%zu\n", i, data.size());
            std::abort();
        }
        size_t idx = as_series ? (data.size() - 1 - static_cast<size_t>(i)) : static_cast<size_t>(i);
        return data[idx];
    }
    int size() const { return static_cast<int>(data.size()); }
    int resize(int n) {
        data.resize(static_cast<size_t>(std::max(0, n)));
        return size();
    }
};

template <typename T>
inline int ArraySize(const MqlArray<T>& a) { return a.size(); }

template <typename T>
inline int ArrayResize(MqlArray<T>& a, int new_size, int /*reserve_size*/ = 0) { return a.resize(new_size); }

template <typename T>
inline bool ArraySetAsSeries(MqlArray<T>& a, bool flag) {
    bool prev = a.as_series;
    a.as_series = flag;
    return prev;
}

// Pointer helpers
enum ENUM_POINTER_TYPE { POINTER_INVALID = 0, POINTER_DYNAMIC = 1, POINTER_AUTOMATIC = 2 };
template <typename T>
inline T* GetPointer(T& obj) { return &obj; }
template <typename T>
inline ENUM_POINTER_TYPE CheckPointer(const T* ptr) {
    return ptr == nullptr ? POINTER_INVALID : POINTER_AUTOMATIC;
}

// MQL5 enums
enum ENUM_TIMEFRAMES {
    PERIOD_CURRENT = 0, PERIOD_M1 = 1, PERIOD_M2 = 2, PERIOD_M3 = 3, PERIOD_M4 = 4,
    PERIOD_M5 = 5, PERIOD_M6 = 6, PERIOD_M10 = 10, PERIOD_M12 = 12, PERIOD_M15 = 15,
    PERIOD_M20 = 20, PERIOD_M30 = 30, PERIOD_H1 = 16385, PERIOD_H2 = 16386, PERIOD_H3 = 16387,
    PERIOD_H4 = 16388, PERIOD_H6 = 16390, PERIOD_H8 = 16392, PERIOD_H12 = 16396,
    PERIOD_D1 = 16408, PERIOD_W1 = 32769, PERIOD_MN1 = 49153
};
enum ENUM_ORDER_TYPE {
    ORDER_TYPE_BUY = 0, ORDER_TYPE_SELL = 1, ORDER_TYPE_BUY_LIMIT = 2,
    ORDER_TYPE_SELL_LIMIT = 3, ORDER_TYPE_BUY_STOP = 4, ORDER_TYPE_SELL_STOP = 5,
    ORDER_TYPE_BUY_STOP_LIMIT = 6, ORDER_TYPE_SELL_STOP_LIMIT = 7
};
enum ENUM_ORDER_TYPE_FILLING {
    ORDER_FILLING_FOK = 0, ORDER_FILLING_IOC = 1, ORDER_FILLING_RETURN = 2
};
enum ENUM_ORDER_TYPE_TIME { ORDER_TIME_GTC = 0, ORDER_TIME_DAY = 1, ORDER_TIME_SPECIFIED = 2 };
enum ENUM_SYMBOL_TRADE_EXECUTION {
    SYMBOL_TRADE_EXECUTION_REQUEST = 0, SYMBOL_TRADE_EXECUTION_INSTANT = 1,
    SYMBOL_TRADE_EXECUTION_MARKET = 2, SYMBOL_TRADE_EXECUTION_EXCHANGE = 3
};
enum ENUM_SYMBOL_TRADE_MODE {
    SYMBOL_TRADE_MODE_DISABLED = 0, SYMBOL_TRADE_MODE_LONGONLY = 1,
    SYMBOL_TRADE_MODE_SHORTONLY = 2, SYMBOL_TRADE_MODE_CLOSEONLY = 3,
    SYMBOL_TRADE_MODE_FULL = 4
};
enum ENUM_DAY_OF_WEEK {
    SUNDAY = 0, MONDAY = 1, TUESDAY = 2, WEDNESDAY = 3,
    THURSDAY = 4, FRIDAY = 5, SATURDAY = 6
};
enum ENUM_DEAL_ENTRY {
    DEAL_ENTRY_IN = 0, DEAL_ENTRY_OUT = 1, DEAL_ENTRY_INOUT = 2, DEAL_ENTRY_OUT_BY = 3
};
enum ENUM_TRADE_TRANSACTION_TYPE {
    TRADE_TRANSACTION_ORDER_ADD = 0, TRADE_TRANSACTION_ORDER_UPDATE = 1,
    TRADE_TRANSACTION_ORDER_DELETE = 2, TRADE_TRANSACTION_DEAL_ADD = 6,
    TRADE_TRANSACTION_POSITION = 9
};

// Property enums
enum ENUM_SYMBOL_INFO_INTEGER {
    SYMBOL_DIGITS, SYMBOL_TRADE_STOPS_LEVEL, SYMBOL_TRADE_FREEZE_LEVEL,
    SYMBOL_FILLING_MODE, SYMBOL_TRADE_EXEMODE, SYMBOL_TRADE_MODE,
    SYMBOL_EXPIRATION_TIME
};
enum ENUM_SYMBOL_INFO_DOUBLE {
    SYMBOL_POINT, SYMBOL_TRADE_TICK_SIZE, SYMBOL_TRADE_TICK_VALUE,
    SYMBOL_TRADE_TICK_VALUE_LOSS, SYMBOL_TRADE_TICK_VALUE_PROFIT,
    SYMBOL_TRADE_CONTRACT_SIZE, SYMBOL_VOLUME_STEP, SYMBOL_VOLUME_MIN,
    SYMBOL_VOLUME_MAX
};
enum ENUM_ACCOUNT_INFO_DOUBLE { ACCOUNT_EQUITY, ACCOUNT_BALANCE, ACCOUNT_MARGIN_FREE };
enum ENUM_ACCOUNT_TRADE_MODE { ACCOUNT_TRADE_MODE_DEMO = 0, ACCOUNT_TRADE_MODE_CONTEST = 1, ACCOUNT_TRADE_MODE_REAL = 2 };
enum ENUM_ACCOUNT_INFO_INTEGER { ACCOUNT_MARGIN_MODE, ACCOUNT_TRADE_ALLOWED, ACCOUNT_TRADE_EXPERT, ACCOUNT_LOGIN, ACCOUNT_TRADE_MODE };
enum ENUM_ACCOUNT_INFO_STRING { ACCOUNT_SERVER };
enum ENUM_TERMINAL_INFO_INTEGER { TERMINAL_CONNECTED, TERMINAL_TRADE_ALLOWED, TERMINAL_PING_LAST };
enum ENUM_DEINIT_REASON { REASON_PROGRAM = 0, REASON_REMOVE = 1, REASON_RECOMPILE = 2, REASON_CHARTCHANGE = 3, REASON_CHARTCLOSE = 4, REASON_PARAMETERS = 5, REASON_ACCOUNT = 6, REASON_TEMPLATE = 7, REASON_INITFAILED = 8, REASON_CLOSE = 9 };
enum ENUM_MQL_INFO_INTEGER { MQL_TRADE_ALLOWED, MQL_TESTER };
enum ENUM_POSITION_PROPERTY_INTEGER {
    POSITION_TICKET, POSITION_IDENTIFIER, POSITION_TYPE, POSITION_TIME, POSITION_MAGIC
};
enum ENUM_POSITION_PROPERTY_DOUBLE {
    POSITION_VOLUME, POSITION_PRICE_OPEN, POSITION_SL, POSITION_TP,
    POSITION_PROFIT, POSITION_SWAP
};
enum ENUM_POSITION_PROPERTY_STRING { POSITION_SYMBOL, POSITION_COMMENT };
enum ENUM_ORDER_PROPERTY_INTEGER {
    ORDER_TYPE, ORDER_TIME_SETUP, ORDER_TIME_EXPIRATION, ORDER_MAGIC
};
enum ENUM_ORDER_PROPERTY_DOUBLE {
    ORDER_VOLUME_CURRENT, ORDER_PRICE_OPEN, ORDER_SL, ORDER_TP
};
enum ENUM_ORDER_PROPERTY_STRING { ORDER_SYMBOL, ORDER_COMMENT };
enum ENUM_DEAL_PROPERTY_INTEGER {
    DEAL_ORDER, DEAL_POSITION_ID, DEAL_ENTRY, DEAL_TYPE, DEAL_MAGIC, DEAL_TIME
};
enum ENUM_DEAL_PROPERTY_DOUBLE {
    DEAL_VOLUME, DEAL_PRICE, DEAL_PROFIT, DEAL_SWAP, DEAL_COMMISSION, DEAL_FEE
};
enum ENUM_DEAL_PROPERTY_STRING { DEAL_SYMBOL };

#define SYMBOL_FILLING_FOK 1
#define SYMBOL_FILLING_IOC 2
#define ACCOUNT_MARGIN_MODE_RETAIL_NETTING 0
#define ACCOUNT_MARGIN_MODE_EXCHANGE 1
#define ACCOUNT_MARGIN_MODE_RETAIL_HEDGING 2
#define POSITION_TYPE_BUY 0
#define POSITION_TYPE_SELL 1
#define DEAL_TYPE_BUY 0
#define DEAL_TYPE_SELL 1
#define DEAL_TYPE_BALANCE 2
#define INIT_SUCCEEDED 0
#define INIT_FAILED 1
#define INIT_PARAMETERS_INCORRECT (-2)
#define TIME_DATE 1
#define TIME_SECONDS 2
#define FILE_WRITE 1
#define FILE_CSV 2
#define FILE_ANSI 4
#define FILE_SHARE_READ 8
#define FILE_READ 16
#define FILE_TXT 32
#define FILE_REWRITE 64

// Trade return codes
#define TRADE_RETCODE_REQUOTE 10004
#define TRADE_RETCODE_PLACED 10008
#define TRADE_RETCODE_DONE 10009
#define TRADE_RETCODE_DONE_PARTIAL 10010
#define TRADE_RETCODE_TIMEOUT 10012
#define TRADE_RETCODE_INVALID 10013
#define TRADE_RETCODE_INVALID_PRICE 10015
#define TRADE_RETCODE_INVALID_STOPS 10016
#define TRADE_RETCODE_NO_MONEY      10019
#define TRADE_RETCODE_MARKET_CLOSED 10018
#define TRADE_RETCODE_PRICE_CHANGED 10020
#define TRADE_RETCODE_PRICE_OFF 10021
#define TRADE_RETCODE_ORDER_CHANGED 10023
#define TRADE_RETCODE_TOO_MANY_REQUESTS 10024
#define TRADE_RETCODE_NO_CHANGES 10025
#define TRADE_RETCODE_LOCKED 10028
#define TRADE_RETCODE_FROZEN 10029
#define TRADE_RETCODE_INVALID_FILL 10030
#define TRADE_RETCODE_CONNECTION 10031
#define TRADE_RETCODE_POSITION_CLOSED 10036

// Core MQL5 structs
struct MqlRates {
    datetime time = 0;
    double open = 0, high = 0, low = 0, close = 0;
    int64_t tick_volume = 0;
    int spread = 0;
    int64_t real_volume = 0;
};
struct MqlTick {
    datetime time = 0;
    double bid = 0, ask = 0, last = 0;
    ulong volume = 0;
    ulong time_msc = 0;
};
struct MqlDateTime {
    int year = 2026, mon = 1, day = 1, hour = 0, min = 0, sec = 0, day_of_week = 1, day_of_year = 0;
};
struct MqlTradeTransaction {
    ulong deal = 0, order = 0, position = 0;
    string symbol;
    ENUM_TRADE_TRANSACTION_TYPE type = TRADE_TRANSACTION_DEAL_ADD;
};
struct MqlTradeRequest {};
struct MqlTradeResult {};

// Math & string helpers
inline double MathAbs(double x) { return std::fabs(x); }
inline double MathRound(double x) { return std::round(x); }
inline double MathFloor(double x) { return std::floor(x); }
inline double MathCeil(double x) { return std::ceil(x); }
template <typename A, typename B>
inline double MathMax(A a, B b) { return std::max(static_cast<double>(a), static_cast<double>(b)); }
template <typename A, typename B>
inline double MathMin(A a, B b) { return std::min(static_cast<double>(a), static_cast<double>(b)); }
inline int MathMax(int a, int b) { return std::max(a, b); }
inline int MathMin(int a, int b) { return std::min(a, b); }
inline double NormalizeDouble(double val, int digits) {
    double p = std::pow(10.0, std::max(0, digits));
    return std::round(val * p) / p;
}
inline int StringLen(const string& s) { return static_cast<int>(s.size()); }
inline uint StringGetCharacter(const string& s, int i) { return static_cast<unsigned char>(s[static_cast<size_t>(i)]); }
inline string IntegerToString(long long v) { return std::to_string(v); }
inline int StringReplace(string& s, const string& find, const string& repl) {
    int count = 0;
    size_t pos = 0;
    while ((pos = s.find(find, pos)) != string::npos) {
        s.replace(pos, find.size(), repl);
        pos += repl.size();
        count++;
    }
    return count;
}
inline string StringSubstr(const string& s, int start_pos, int length = -1) {
    if (start_pos < 0 || static_cast<size_t>(start_pos) >= s.size()) return "";
    if (length < 0) return s.substr(static_cast<size_t>(start_pos));
    return s.substr(static_cast<size_t>(start_pos), static_cast<size_t>(length));
}
inline int StringFind(const string& s, const string& match, int start_pos = 0) {
    if (start_pos < 0 || static_cast<size_t>(start_pos) > s.size()) return -1;
    size_t p = s.find(match, static_cast<size_t>(start_pos));
    return (p == string::npos ? -1 : static_cast<int>(p));
}
inline int StringTrimLeft(string& s) {
    size_t i = 0;
    while(i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n')) ++i;
    if(i > 0) s.erase(0, i);
    return (int)i;
}
inline int StringTrimRight(string& s) {
    size_t n = 0;
    while(!s.empty() && (s.back() == ' ' || s.back() == '\t' || s.back() == '\r' || s.back() == '\n')) { s.pop_back(); ++n; }
    return (int)n;
}
inline int StringSplit(const string& s, unsigned short sep, MqlArray<string>& out) {
    out.resize(0);
    if (s.empty()) return 0;
    char ch = static_cast<char>(sep);
    size_t pos = 0;
    while (true) {
        size_t next = s.find(ch, pos);
        int idx = out.size();
        out.resize(idx + 1);
        if (next == string::npos) {
            out[idx] = s.substr(pos);
            break;
        }
        out[idx] = s.substr(pos, next - pos);
        pos = next + 1;
    }
    return out.size();
}
inline double StringToDouble(const string& s) {
    return std::strtod(s.c_str(), nullptr);
}
inline long long StringToInteger(const string& s) {
    return std::strtoll(s.c_str(), nullptr, 10);
}
inline string DoubleToString(double v, int digits = 8) {
    char buf[128];
    std::snprintf(buf, sizeof(buf), "%.*f", std::max(0, digits), v);
    return string(buf);
}
inline auto mql_fmt_arg(const string& s) { return s.c_str(); }
template <typename T>
inline auto mql_fmt_arg(const T& v) { return v; }

template <typename... Args>
inline string StringFormat(const char* fmt, const Args&... args) {
    int needed = std::snprintf(nullptr, 0, fmt, mql_fmt_arg(args)...);
    if (needed <= 0) return string();
    string out(static_cast<size_t>(needed), '\0');
    std::snprintf(&out[0], static_cast<size_t>(needed) + 1, fmt, mql_fmt_arg(args)...);
    return out;
}
inline string StringFormat(const string& fmt) { return fmt; }
template <typename... Args>
inline void Print(const Args&... args) {
    ((std::printf("%s", [&]() -> string {
        if constexpr (std::is_convertible_v<std::decay_t<Args>, string>) return string(args);
        else return std::to_string(args);
    }().c_str())), ...);
    std::printf("\n");
}
template <typename... Args>
inline void PrintFormat(const char* fmt, const Args&... args) {
    std::printf(fmt, mql_fmt_arg(args)...);
    std::printf("\n");
}
inline string TimeToString(datetime t, int /*flags*/) {
    std::time_t tt = static_cast<std::time_t>(t);
    struct tm* g = std::gmtime(&tt);
    char buf[64];
    if (!g) return "1970.01.01 00:00:00";
    std::snprintf(buf, sizeof(buf), "%04d.%02d.%02d %02d:%02d:%02d",
                  g->tm_year + 1900, g->tm_mon + 1, g->tm_mday,
                  g->tm_hour, g->tm_min, g->tm_sec);
    return string(buf);
}
inline bool TimeToStruct(datetime t, MqlDateTime& dt) {
    std::time_t tt = static_cast<std::time_t>(t);
    struct tm* g = std::gmtime(&tt);
    if (!g) return false;
    dt.year = g->tm_year + 1900; dt.mon = g->tm_mon + 1; dt.day = g->tm_mday;
    dt.hour = g->tm_hour; dt.min = g->tm_min; dt.sec = g->tm_sec;
    dt.day_of_week = g->tm_wday; dt.day_of_year = g->tm_yday;
    return true;
}

// Per-symbol override specification for multi-symbol simulation.
struct MockSymbolSpec {
    int digits = 5;
    double point = 0.00001;
    double tick_size = 0.00001;
    double tick_value = 1.0;
    double tick_value_loss = 1.0;
    double tick_value_profit = 1.0;
    double contract_size = 100000.0;
    double lot_step = 0.01, min_lot = 0.01, max_lot = 100.0;
    int stop_level_pts = 0, freeze_level_pts = 0;
    long filling_modes = SYMBOL_FILLING_FOK | SYMBOL_FILLING_IOC;
    ENUM_SYMBOL_TRADE_EXECUTION exec_mode = SYMBOL_TRADE_EXECUTION_MARKET;
    ENUM_SYMBOL_TRADE_MODE trade_mode = SYMBOL_TRADE_MODE_FULL;
    datetime expiration_time = 0;
    double bid = 1.10000, ask = 1.10010, last = 0.0;
    datetime tick_time = 0;
    double margin_per_lot = 0.0;
    double commission_per_lot = 0.0;
    double fee_per_lot = 0.0;
    double swap_per_lot = 0.0;
    std::vector<MqlRates> bars;
    std::map<ENUM_TIMEFRAMES, std::vector<MqlRates>> tf_bars;
    bool use_day_sessions = false;
    std::map<int, std::vector<std::pair<datetime, datetime>>> day_sessions;
};

// Mock broker state
struct MockPos {
    ulong ticket = 0; ulong position_id = 0; string symbol = "EURUSD"; long type = POSITION_TYPE_BUY;
    double volume = 0.1, open_price = 1.10000, sl = 0, tp = 0, profit = 0, swap = 0;
    datetime time = 1700000000; ulong magic = 900000; string comment = "";
};
struct MockOrd {
    ulong ticket = 0; string symbol = "EURUSD"; ENUM_ORDER_TYPE type = ORDER_TYPE_BUY_LIMIT;
    ENUM_ORDER_TYPE_TIME time_type = ORDER_TIME_GTC;
    double volume = 0.1, price_open = 1.09, sl = 0, tp = 0;
    datetime setup_time = 1700000000, expiration = 0; ulong magic = 900000; string comment = "";
};
struct MockDeal {
    ulong ticket = 0, order = 0, position_id = 0; string symbol = "EURUSD";
    ENUM_DEAL_ENTRY entry = DEAL_ENTRY_IN; long type = DEAL_TYPE_BUY; double volume = 0.1, price = 1.10000;
    double profit = 0, swap = 0, commission = 0, fee = 0; ulong magic = 900000; datetime time = 1700000000;
};
struct MockFileHandle {
    string path;
    bool writable = false;
    bool is_csv = false;
    string content;
    size_t read_pos = 0;
};

struct MockEnv {
    string chart_symbol = "EURUSD";
    ENUM_TIMEFRAMES chart_tf = PERIOD_H1;
    datetime server_time = 1700000000;
    datetime tick_time = 0;
    datetime expiration_time = 0;
    ulong tick_ms = 1000;
    int digits = 5;
    double point = 0.00001;
    double tick_size = 0.00001;
    double tick_value = 1.0;
    double tick_value_loss = 1.0;
    double tick_value_profit = 1.0;
    double contract_size = 100000.0;
    double lot_step = 0.01, min_lot = 0.01, max_lot = 100.0;
    int stop_level_pts = 20, freeze_level_pts = 10;
    long filling_modes = SYMBOL_FILLING_FOK | SYMBOL_FILLING_IOC;
    ENUM_SYMBOL_TRADE_EXECUTION exec_mode = SYMBOL_TRADE_EXECUTION_MARKET;
    ENUM_SYMBOL_TRADE_MODE trade_mode = SYMBOL_TRADE_MODE_FULL;
    double bid = 1.10000, ask = 1.10010, last = 0.0;
    double fill_slippage_price = 0.0;
    double sim_stop_slippage_price = 0.0;
    double equity = 10000.0, balance = 10000.0, margin_free = 10000.0;
    long account_mode = ACCOUNT_MARGIN_MODE_RETAIL_NETTING;
    long account_login = 0;
    long account_trade_mode = ACCOUNT_TRADE_MODE_DEMO;
    string account_server = "";
    int connected = 1, trade_allowed = 1, account_trade_allowed = 1, account_trade_expert = 1, is_tester = 1;
    bool is_stopped = false;
    bool snapshot_fail = false;
    bool calc_pnl = false;
    bool quiet_logs = false;
    bool reject_pending_return = false;
    bool reject_market_fok = false;
    bool reject_close_ioc = false;
    bool timeout_still_filled = false;
    bool hide_positions_in_poll = false;
    bool enforce_stop_level_on_modify = false;
    bool deal_info_fail = false;
    bool partial_close_once = false;
    bool zero_result_price = false;
    bool session_defined = true;
    long session_from_sec = 0;
    long session_to_sec = 86400;
    bool use_day_sessions = false;
    std::map<int, std::vector<std::pair<long, long>>> day_sessions;
    long ping_us = 15000;
    long chart_id = 10001;
    double partial_fill_ratio = 1.0;
    double limit_partial_fill_ratio = 1.0;
    bool sim_netting = false;
    bool sim_mutate_netting_ticket = false;
    bool sim_mark_to_market = false;
    bool sim_async_placed_once = false;
    bool sim_async_modify_once = false;
    bool sim_async_close_once = false;
    bool sim_async_cancel_once = false;
    int  sim_async_delay_polls = 0;
    int  sim_async_cancel_delay_polls = 0;
    bool sim_enforce_margin = false;
    bool sim_enforce_stop_level_on_entry = false;
    int  sim_broker_tz_offset_min = 0;
    bool sim_limit_reject_wrong_side = false;
    int last_error = 0;
    uint next_retcode = TRADE_RETCODE_DONE;
    std::vector<uint> send_retcode_queue;
    std::vector<uint> modify_retcode_queue;
    std::vector<uint> close_retcode_queue;
    std::vector<uint> cancel_retcode_queue;
    ulong next_ticket = 1000;
    ulong last_close_magic = 999999;
    ENUM_ORDER_TYPE_FILLING last_filling = ORDER_FILLING_FOK;
    std::vector<MqlRates> bars;
    std::map<ENUM_TIMEFRAMES, std::vector<MqlRates>> tf_bars;
    struct PendingAsyncFill {
        string sym; bool is_long; double vol; double px; double sl; double tp;
        ulong magic; string comment; ulong order_t; ulong deal_t;
    };
    std::vector<MockPos> positions;
    std::vector<PendingAsyncFill> pending_async_fills;
    struct PendingAsyncModify { ulong ticket; double sl; double tp; };
    struct PendingAsyncClose  { ulong ticket; ulong magic; };
    std::vector<PendingAsyncModify> pending_async_modifies;
    std::vector<PendingAsyncClose>  pending_async_closes;
    std::vector<ulong>              pending_async_cancels;
    std::vector<MockOrd> orders;
    std::map<ulong, MockDeal> deals;
    std::vector<ulong> sel_history_deals;
    std::vector<ulong> closed_deals_log;
    std::vector<ulong> all_deals_log;
    std::map<string, MockSymbolSpec> symbol_specs;
    int sel_pos_idx = -1;
    int sel_ord_idx = -1;
    bool sel_pos_valid = false;
    bool sel_ord_valid = false;
    MockPos sel_pos_snap{};
    MockOrd sel_ord_snap{};
    ulong sel_deal_ticket = 0;
    int send_calls = 0, modify_calls = 0, close_calls = 0, cancel_calls = 0;
    int copy_rates_calls = 0, copy_rates_bars_total = 0;
    int session_trade_calls = 0, symbol_select_calls = 0;
    int limit_tp_fills = 0;
    double commission_per_lot = 0.0;
    double fee_per_lot = 0.0;
    double swap_per_lot = 0.0;
    double margin_per_lot = 0.0;
    string fs_root = "";
    std::map<string, string> files;
    std::map<int, MockFileHandle> open_files;
    int next_file_handle = 1;
};

inline MockEnv& g_env() {
    static MockEnv e;
    return e;
}

inline const MockSymbolSpec* sim_find_spec(const string& sym) {
    auto it = g_env().symbol_specs.find(sym);
    return (it == g_env().symbol_specs.end() ? nullptr : &it->second);
}
inline double sim_sym_point(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->point : g_env().point;
}
inline double sim_sym_tick_size(const string& sym) {
    auto* s = sim_find_spec(sym);
    double ts = s ? s->tick_size : g_env().tick_size;
    return ts > 0.0 ? ts : sim_sym_point(sym);
}
inline double sim_sym_tick_value(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->tick_value : g_env().tick_value;
}
inline double sim_sym_bid(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->bid : g_env().bid;
}
inline double sim_sym_ask(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->ask : g_env().ask;
}
inline double sim_sym_comm(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->commission_per_lot : g_env().commission_per_lot;
}
inline double sim_sym_fee(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->fee_per_lot : g_env().fee_per_lot;
}
inline double sim_sym_swap(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->swap_per_lot : g_env().swap_per_lot;
}
inline double sim_sym_lot_step(const string& sym) {
    auto* s = sim_find_spec(sym);
    return s ? s->lot_step : g_env().lot_step;
}

inline int PeriodSeconds(ENUM_TIMEFRAMES tf) {
    ENUM_TIMEFRAMES eff = (tf == PERIOD_CURRENT ? g_env().chart_tf : tf);
    switch (eff) {
        case PERIOD_M1:  return 60;
        case PERIOD_M2:  return 120;
        case PERIOD_M3:  return 180;
        case PERIOD_M4:  return 240;
        case PERIOD_M5:  return 300;
        case PERIOD_M6:  return 360;
        case PERIOD_M10: return 600;
        case PERIOD_M12: return 720;
        case PERIOD_M15: return 900;
        case PERIOD_M20: return 1200;
        case PERIOD_M30: return 1800;
        case PERIOD_H1:  return 3600;
        case PERIOD_H2:  return 7200;
        case PERIOD_H3:  return 10800;
        case PERIOD_H4:  return 14400;
        case PERIOD_H6:  return 21600;
        case PERIOD_H8:  return 28800;
        case PERIOD_H12: return 43200;
        case PERIOD_D1:  return 86400;
        case PERIOD_W1:  return 604800;
        case PERIOD_MN1: return 2592000;
        default:         return 3600;
    }
}
#define _Symbol (g_env().chart_symbol)
inline ENUM_TIMEFRAMES Period() { return g_env().chart_tf; }
inline long ChartID() { return g_env().chart_id; }
inline void ResetLastError() { g_env().last_error = 0; }
inline int GetLastError() { return g_env().last_error; }
inline datetime TimeCurrent() { return g_env().server_time; }
inline datetime TimeTradeServer() { return g_env().server_time; }
inline ulong GetTickCount64() { return g_env().tick_ms; }
inline void Sleep(uint /*ms*/) {}
inline bool EventSetMillisecondTimer(int /*ms*/) { return true; }
inline void EventKillTimer() {}

inline string sim_fs_path(const string& rel) {
    return g_env().fs_root + "/" + rel;
}
inline bool FolderCreate(const string path) {
    if (!g_env().fs_root.empty()) {
        std::error_code ec;
        std::filesystem::create_directories(sim_fs_path(path), ec);
        return !ec;
    }
    return true;
}
inline int FileOpen(const string path, int flags, char /*delim*/ = '\t') {
    bool is_csv = (flags & FILE_CSV) != 0;
    if (is_csv && g_env().fs_root.empty()) return INVALID_HANDLE;
    bool is_write = (flags & FILE_WRITE) != 0;
    bool is_read = (flags & FILE_READ) != 0;
    if (!g_env().fs_root.empty()) {
        string full = sim_fs_path(path);
        std::error_code ec;
        std::filesystem::path p(full);
        if (p.has_parent_path()) std::filesystem::create_directories(p.parent_path(), ec);
        if (is_read && !is_write) {
            std::ifstream in(full, std::ios::binary);
            if (!in.is_open()) return INVALID_HANDLE;
            std::ostringstream ss; ss << in.rdbuf();
            int h = g_env().next_file_handle++;
            MockFileHandle fh;
            fh.path = path; fh.writable = false; fh.is_csv = is_csv; fh.content = ss.str(); fh.read_pos = 0;
            g_env().open_files[h] = fh;
            return h;
        }
        if (is_write) {
            std::string init_content = "";
            if (is_read) {
                std::ifstream in(sim_fs_path(path), std::ios::binary);
                if (in.is_open()) { std::ostringstream ss; ss << in.rdbuf(); init_content = ss.str(); }
            }
            int h = g_env().next_file_handle++;
            MockFileHandle fh;
            fh.path = path; fh.writable = true; fh.is_csv = is_csv; fh.content = init_content; fh.read_pos = 0;
            g_env().open_files[h] = fh;
            return h;
        }
        return INVALID_HANDLE;
    }
    if (is_read && !is_write) {
        auto it = g_env().files.find(path);
        if (it == g_env().files.end()) return INVALID_HANDLE;
        int h = g_env().next_file_handle++;
        MockFileHandle fh;
        fh.path = path; fh.writable = false; fh.is_csv = false; fh.content = it->second; fh.read_pos = 0;
        g_env().open_files[h] = fh;
        return h;
    }
    if (is_write) {
        std::string init_content = "";
        if (is_read) {
            auto it = g_env().files.find(path);
            if (it != g_env().files.end()) init_content = it->second;
        }
        int h = g_env().next_file_handle++;
        MockFileHandle fh;
        fh.path = path; fh.writable = true; fh.is_csv = false; fh.content = init_content; fh.read_pos = 0;
        g_env().open_files[h] = fh;
        return h;
    }
    return INVALID_HANDLE;
}
inline uint FileWriteString(int h, const string& s) {
    auto it = g_env().open_files.find(h);
    if (it == g_env().open_files.end() || !it->second.writable) return 0;
    it->second.content += s;
    return static_cast<uint>(s.size());
}
inline bool FileIsEnding(int h) {
    auto it = g_env().open_files.find(h);
    if (it == g_env().open_files.end()) return true;
    return it->second.read_pos >= it->second.content.size();
}
inline string FileReadString(int h) {
    auto it = g_env().open_files.find(h);
    if (it == g_env().open_files.end()) return "";
    string& c = it->second.content;
    size_t& p = it->second.read_pos;
    if (p >= c.size()) return "";
    size_t nl = c.find('\n', p);
    string line;
    if (nl == string::npos) {
        line = c.substr(p);
        p = c.size();
    } else {
        line = c.substr(p, nl - p);
        p = nl + 1;
    }
    if (!line.empty() && line.back() == '\r') line.pop_back();
    return line;
}
inline void sim_flush_handle(const MockFileHandle& fh) {
    if (!fh.writable) return;
    if (!g_env().fs_root.empty()) {
        std::ofstream out(sim_fs_path(fh.path), std::ios::binary | std::ios::trunc);
        out.write(fh.content.data(), static_cast<std::streamsize>(fh.content.size()));
        out.flush();
    } else {
        g_env().files[fh.path] = fh.content;
    }
}
inline void FileFlush(int h) {
    auto it = g_env().open_files.find(h);
    if (it != g_env().open_files.end()) sim_flush_handle(it->second);
}
inline void FileClose(int h) {
    auto it = g_env().open_files.find(h);
    if (it != g_env().open_files.end()) {
        sim_flush_handle(it->second);
        g_env().open_files.erase(it);
    }
}
inline bool FileIsExist(const string& path) {
    if (!g_env().fs_root.empty()) {
        std::error_code ec;
        return std::filesystem::exists(sim_fs_path(path), ec);
    }
    return g_env().files.find(path) != g_env().files.end();
}
inline bool FileMove(const string& src, int /*common_flag*/, const string& dst, int mode_flags) {
    if (!g_env().fs_root.empty()) {
        std::error_code ec;
        string sfull = sim_fs_path(src);
        string dfull = sim_fs_path(dst);
        if (!std::filesystem::exists(sfull, ec)) return false;
        if ((mode_flags & FILE_REWRITE) == 0 && std::filesystem::exists(dfull, ec)) return false;
        std::filesystem::rename(sfull, dfull, ec);
        return !ec;
    }
    auto it = g_env().files.find(src);
    if (it == g_env().files.end()) return false;
    if ((mode_flags & FILE_REWRITE) == 0 && g_env().files.find(dst) != g_env().files.end()) return false;
    g_env().files[dst] = it->second;
    g_env().files.erase(it);
    return true;
}
inline bool FileDelete(const string& path) {
    if (!g_env().fs_root.empty()) {
        std::error_code ec;
        return std::filesystem::remove(sim_fs_path(path), ec);
    }
    return g_env().files.erase(path) > 0;
}
inline string sim_csv_str(const string& s) { return s; }
inline string sim_csv_str(const char* s) { return string(s); }
template <typename T>
inline string sim_csv_str(const T& v) { return std::to_string(v); }
template <typename... Args>
inline void FileWrite(int h, const Args&... args) {
    auto it = g_env().open_files.find(h);
    if (it == g_env().open_files.end() || !it->second.writable) return;
    std::vector<string> cols = { sim_csv_str(args)... };
    for (size_t i = 0; i < cols.size(); ++i) {
        if (i > 0) it->second.content += ",";
        it->second.content += cols[i];
    }
    it->second.content += "\n";
}

inline bool SymbolSelect(const string& sym, bool) { g_env().symbol_select_calls++; return !sym.empty(); }
inline long SymbolInfoInteger(const string& sym, ENUM_SYMBOL_INFO_INTEGER p) {
    if (auto* s = sim_find_spec(sym)) {
        switch (p) {
            case SYMBOL_DIGITS: return s->digits;
            case SYMBOL_TRADE_STOPS_LEVEL: return s->stop_level_pts;
            case SYMBOL_TRADE_FREEZE_LEVEL: return s->freeze_level_pts;
            case SYMBOL_FILLING_MODE: return s->filling_modes;
            case SYMBOL_TRADE_EXEMODE: return s->exec_mode;
            case SYMBOL_TRADE_MODE: return s->trade_mode;
            case SYMBOL_EXPIRATION_TIME: return static_cast<long>(s->expiration_time);
        }
    }
    switch (p) {
        case SYMBOL_DIGITS: return g_env().digits;
        case SYMBOL_TRADE_STOPS_LEVEL: return g_env().stop_level_pts;
        case SYMBOL_TRADE_FREEZE_LEVEL: return g_env().freeze_level_pts;
        case SYMBOL_FILLING_MODE: return g_env().filling_modes;
        case SYMBOL_TRADE_EXEMODE: return g_env().exec_mode;
        case SYMBOL_TRADE_MODE: return g_env().trade_mode;
        case SYMBOL_EXPIRATION_TIME: return static_cast<long>(g_env().expiration_time);
    }
    return 0;
}
inline double SymbolInfoDouble(const string& sym, ENUM_SYMBOL_INFO_DOUBLE p) {
    if (auto* s = sim_find_spec(sym)) {
        switch (p) {
            case SYMBOL_POINT: return s->point;
            case SYMBOL_TRADE_TICK_SIZE: return s->tick_size;
            case SYMBOL_TRADE_TICK_VALUE: return s->tick_value;
            case SYMBOL_TRADE_TICK_VALUE_LOSS: return s->tick_value_loss;
            case SYMBOL_TRADE_TICK_VALUE_PROFIT: return s->tick_value_profit;
            case SYMBOL_TRADE_CONTRACT_SIZE: return s->contract_size;
            case SYMBOL_VOLUME_STEP: return s->lot_step;
            case SYMBOL_VOLUME_MIN: return s->min_lot;
            case SYMBOL_VOLUME_MAX: return s->max_lot;
        }
    }
    switch (p) {
        case SYMBOL_POINT: return g_env().point;
        case SYMBOL_TRADE_TICK_SIZE: return g_env().tick_size;
        case SYMBOL_TRADE_TICK_VALUE: return g_env().tick_value;
        case SYMBOL_TRADE_TICK_VALUE_LOSS: return g_env().tick_value_loss;
        case SYMBOL_TRADE_TICK_VALUE_PROFIT: return g_env().tick_value_profit;
        case SYMBOL_TRADE_CONTRACT_SIZE: return g_env().contract_size;
        case SYMBOL_VOLUME_STEP: return g_env().lot_step;
        case SYMBOL_VOLUME_MIN: return g_env().min_lot;
        case SYMBOL_VOLUME_MAX: return g_env().max_lot;
    }
    return 0.0;
}
inline bool SymbolInfoDouble(const string& s, ENUM_SYMBOL_INFO_DOUBLE p, double& out) {
    out = SymbolInfoDouble(s, p);
    switch (p) {
        case SYMBOL_POINT:
        case SYMBOL_TRADE_TICK_SIZE:
        case SYMBOL_TRADE_TICK_VALUE:
        case SYMBOL_TRADE_TICK_VALUE_LOSS:
        case SYMBOL_TRADE_TICK_VALUE_PROFIT:
        case SYMBOL_TRADE_CONTRACT_SIZE:
        case SYMBOL_VOLUME_STEP:
        case SYMBOL_VOLUME_MIN:
        case SYMBOL_VOLUME_MAX:
            return true;
    }
    return false;
}
inline bool SymbolInfoTick(const string& sym, MqlTick& t) {
    if (g_env().snapshot_fail) return false;
    if (auto* s = sim_find_spec(sym)) {
        t.time = (s->tick_time > 0 ? s->tick_time : g_env().server_time);
        t.time_msc = static_cast<ulong>(t.time) * 1000ULL;
        t.bid = s->bid;
        t.ask = s->ask;
        t.last = s->last;
        return true;
    }
    t.time = (g_env().tick_time > 0 ? g_env().tick_time : g_env().server_time);
    t.time_msc = static_cast<ulong>(t.time) * 1000ULL;
    t.bid = g_env().bid;
    t.ask = g_env().ask;
    t.last = g_env().last;
    return true;
}
inline bool SymbolInfoSessionTrade(const string& sym, ENUM_DAY_OF_WEEK dow, uint idx, datetime& f, datetime& t) {
    g_env().session_trade_calls++;
    if (auto* s = sim_find_spec(sym)) {
        if (s->use_day_sessions) {
            auto it = s->day_sessions.find(static_cast<int>(dow));
            if (it == s->day_sessions.end() || idx >= static_cast<uint>(it->second.size())) return false;
            f = it->second[idx].first;
            t = it->second[idx].second;
            return true;
        }
    }
    if (g_env().use_day_sessions) {
        auto it = g_env().day_sessions.find(static_cast<int>(dow));
        if (it == g_env().day_sessions.end() || idx >= static_cast<uint>(it->second.size())) return false;
        f = it->second[idx].first;
        t = it->second[idx].second;
        return true;
    }
    if (!g_env().session_defined || idx > 0) return false;
    f = g_env().session_from_sec;
    t = g_env().session_to_sec;
    return true;
}
inline const std::vector<MqlRates>& sim_sym_bars(const string& sym) {
    auto* s = sim_find_spec(sym);
    return (s && !s->bars.empty()) ? s->bars : g_env().bars;
}
inline const std::vector<MqlRates>& sim_sym_bars_tf(const string& sym, ENUM_TIMEFRAMES tf) {
    static const std::vector<MqlRates> kEmpty;
    const ENUM_TIMEFRAMES eff = (tf == PERIOD_CURRENT ? g_env().chart_tf : tf);
    if (auto* s = sim_find_spec(sym)) {
        auto it = s->tf_bars.find(eff);
        if (it != s->tf_bars.end() && !it->second.empty()) return it->second;
    }
    auto git = g_env().tf_bars.find(eff);
    if (git != g_env().tf_bars.end() && !git->second.empty()) return git->second;
    if (eff == g_env().chart_tf) return sim_sym_bars(sym);
    return kEmpty;
}
inline int CopyRates(const string& sym, ENUM_TIMEFRAMES tf, int start, int count, MqlArray<MqlRates>& out) {
    g_env().copy_rates_calls++;
    out.as_series = false;
    const auto& bars = sim_sym_bars_tf(sym, tf);
    if (bars.empty()) {
        int sec = PeriodSeconds(tf);
        out.resize(count);
        for (int i = 0; i < count; ++i) {
            int age = count - 1 - i;
            out[i].time = g_env().server_time - static_cast<datetime>(age) * sec;
            out[i].open = out[i].high = out[i].low = out[i].close = 1.10000;
        }
        g_env().copy_rates_bars_total += count;
        return count;
    }
    int n = static_cast<int>(bars.size());
    int avail = std::min(count, std::max(0, n - start));
    out.resize(avail);
    for (int i = 0; i < avail; ++i) {
        out[avail - 1 - i] = bars[static_cast<size_t>(start + i)];
    }
    g_env().copy_rates_bars_total += avail;
    return avail;
}
inline datetime iTime(const string& sym, ENUM_TIMEFRAMES tf, int shift) {
    const auto& bars = sim_sym_bars_tf(sym, tf);
    if (bars.empty()) {
        int sec = PeriodSeconds(tf);
        return (g_env().server_time / sec) * sec - static_cast<datetime>(shift) * sec;
    }
    if (shift < 0 || shift >= static_cast<int>(bars.size())) return 0;
    return bars[static_cast<size_t>(shift)].time;
}
inline int iBarShift(const string& sym, ENUM_TIMEFRAMES tf, datetime t, bool exact = false) {
    const auto& bars = sim_sym_bars_tf(sym, tf);
    if (bars.empty()) {
        int sec = PeriodSeconds(tf);
        datetime b0 = (g_env().server_time / sec) * sec;
        datetime bt = (t / sec) * sec;
        return static_cast<int>((b0 - bt) / sec);
    }
    int n = static_cast<int>(bars.size());
    for (int i = 0; i < n; ++i) {
        if (exact) {
            if (bars[static_cast<size_t>(i)].time == t) return i;
        } else {
            if (bars[static_cast<size_t>(i)].time <= t) return i;
        }
    }
    return exact ? -1 : (n - 1);
}
inline int Bars(const string& sym, ENUM_TIMEFRAMES tf, datetime from_t, datetime to_t) {
    if (from_t > to_t) return 0;
    const auto& bars = sim_sym_bars_tf(sym, tf);
    if (bars.empty()) {
        int sec = PeriodSeconds(tf);
        return static_cast<int>((to_t - from_t) / sec) + 1;
    }
    int cnt = 0;
    for (const auto& b : bars) {
        if (b.time >= from_t && b.time <= to_t) cnt++;
    }
    return cnt;
}
// Real MQL5 1-arg AccountInfoDouble overload ONLY (2-arg overload does not exist in MetaEditor64).
inline double AccountInfoDouble(ENUM_ACCOUNT_INFO_DOUBLE p) {
    if (p == ACCOUNT_EQUITY) return g_env().equity;
    if (p == ACCOUNT_BALANCE) return g_env().balance;
    return g_env().margin_free;
}
inline long AccountInfoInteger(ENUM_ACCOUNT_INFO_INTEGER p) {
    if (p == ACCOUNT_TRADE_ALLOWED) return g_env().account_trade_allowed;
    if (p == ACCOUNT_TRADE_EXPERT) return g_env().account_trade_expert;
    if (p == ACCOUNT_LOGIN) return g_env().account_login;
    if (p == ACCOUNT_TRADE_MODE) return g_env().account_trade_mode;
    return g_env().account_mode;
}
inline string AccountInfoString(ENUM_ACCOUNT_INFO_STRING p) {
    if (p == ACCOUNT_SERVER) return g_env().account_server;
    return "";
}
inline long TerminalInfoInteger(ENUM_TERMINAL_INFO_INTEGER p) {
    if (p == TERMINAL_PING_LAST) return g_env().ping_us;
    if (p == TERMINAL_TRADE_ALLOWED) return g_env().trade_allowed;
    return g_env().connected;
}
inline long MQLInfoInteger(ENUM_MQL_INFO_INTEGER p) {
    return p == MQL_TESTER ? g_env().is_tester : g_env().trade_allowed;
}
inline bool OrderCalcMargin(ENUM_ORDER_TYPE t, const string& sym, double vol, double price, double& out) {
    if (t != ORDER_TYPE_BUY && t != ORDER_TYPE_SELL &&
        t != ORDER_TYPE_BUY_LIMIT && t != ORDER_TYPE_SELL_LIMIT &&
        t != ORDER_TYPE_BUY_STOP && t != ORDER_TYPE_SELL_STOP) return false;
    if (auto* s = sim_find_spec(sym)) {
        if (s->margin_per_lot > 0.0) { out = vol * s->margin_per_lot; return true; }
    }
    if (g_env().margin_per_lot > 0.0) {
        out = vol * g_env().margin_per_lot;
        return true;
    }
    const double cs = (sim_find_spec(sym) ? sim_find_spec(sym)->contract_size : g_env().contract_size);
    const double base_margin = (cs > 0.0 ? cs / 100.0 : 1000.0);
    if (sym.size() >= 3 && sym.substr(0, 3) == "USD")
        out = vol * base_margin;
    else
        out = vol * price * base_margin;
    return true;
}

inline ulong sim_close_position_at(size_t idx, double close_px, ulong close_magic);
inline ulong sim_apply_fill(const string& sym, bool is_long, double fill_vol, double fill_px,
                            double sl, double tp, ulong magic, const string& comment,
                            ulong order_t, ulong deal_t, bool stage_async);

inline void sim_release_async_fills() {
    const bool has_pos_work = !g_env().pending_async_fills.empty() ||
                              !g_env().pending_async_modifies.empty() ||
                              !g_env().pending_async_closes.empty();
    if (!has_pos_work) return;
    if (g_env().sim_async_delay_polls > 0) { g_env().sim_async_delay_polls--; return; }
    if (!g_env().pending_async_fills.empty()) {
        auto fills = g_env().pending_async_fills;
        g_env().pending_async_fills.clear();
        for (const auto& f : fills) {
            sim_apply_fill(f.sym, f.is_long, f.vol, f.px, f.sl, f.tp, f.magic, f.comment, f.order_t, f.deal_t, false);
        }
    }
    if (!g_env().pending_async_modifies.empty()) {
        auto mods = g_env().pending_async_modifies;
        g_env().pending_async_modifies.clear();
        for (const auto& m : mods) {
            for (auto& pos : g_env().positions) {
                if (pos.ticket == m.ticket) { pos.sl = m.sl; pos.tp = m.tp; break; }
            }
        }
    }
    if (!g_env().pending_async_closes.empty()) {
        auto cls = g_env().pending_async_closes;
        g_env().pending_async_closes.clear();
        for (const auto& c : cls) {
            for (size_t i = 0; i < g_env().positions.size(); ++i) {
                if (g_env().positions[i].ticket == c.ticket) {
                    const double cpx = (g_env().positions[i].type == POSITION_TYPE_BUY
                                        ? (g_env().symbol_specs.count(g_env().positions[i].symbol) ? g_env().symbol_specs[g_env().positions[i].symbol].bid : g_env().bid)
                                        : (g_env().symbol_specs.count(g_env().positions[i].symbol) ? g_env().symbol_specs[g_env().positions[i].symbol].ask : g_env().ask));
                    sim_close_position_at(i, cpx, c.magic);
                    break;
                }
            }
        }
    }
}

inline void sim_release_async_cancels() {
    if (g_env().pending_async_cancels.empty()) return;
    if (g_env().sim_async_cancel_delay_polls > 0) { g_env().sim_async_cancel_delay_polls--; return; }
    auto cnls = g_env().pending_async_cancels;
    g_env().pending_async_cancels.clear();
    for (ulong ot : cnls) {
        for (auto it = g_env().orders.begin(); it != g_env().orders.end(); ++it) {
            if (it->ticket == ot) { g_env().orders.erase(it); break; }
        }
    }
}

inline int sim_positions_total_raw() {
    if (g_env().hide_positions_in_poll) return 0;
    return static_cast<int>(g_env().positions.size());
}
inline int PositionsTotal() {
    if (g_env().hide_positions_in_poll) return 0;
    sim_release_async_fills();
    return static_cast<int>(g_env().positions.size());
}
inline ulong PositionGetTicket(int i) {
    if (i < 0 || i >= sim_positions_total_raw()) {
        g_env().sel_pos_idx = -1;
        g_env().sel_pos_valid = false;
        return 0;
    }
    g_env().sel_pos_idx = i;
    g_env().sel_pos_snap = g_env().positions[static_cast<size_t>(i)];
    g_env().sel_pos_valid = true;
    return g_env().sel_pos_snap.ticket;
}
inline bool PositionSelectByTicket(ulong t) {
    const int n = sim_positions_total_raw();
    for (int i = 0; i < n; ++i) {
        if (g_env().positions[static_cast<size_t>(i)].ticket == t) {
            g_env().sel_pos_idx = i;
            g_env().sel_pos_snap = g_env().positions[static_cast<size_t>(i)];
            g_env().sel_pos_valid = true;
            return true;
        }
    }
    g_env().sel_pos_idx = -1;
    g_env().sel_pos_valid = false;
    return false;
}
inline const MockPos* sim_sel_pos() {
    return g_env().sel_pos_valid ? &g_env().sel_pos_snap : nullptr;
}
inline long PositionGetInteger(ENUM_POSITION_PROPERTY_INTEGER p) {
    const MockPos* pos = sim_sel_pos(); if (!pos) return 0;
    if (p == POSITION_TICKET) return static_cast<long>(pos->ticket);
    if (p == POSITION_IDENTIFIER) return static_cast<long>(pos->position_id > 0 ? pos->position_id : pos->ticket);
    if (p == POSITION_TYPE) return pos->type;
    if (p == POSITION_TIME) return static_cast<long>(pos->time);
    return static_cast<long>(pos->magic);
}
inline double PositionGetDouble(ENUM_POSITION_PROPERTY_DOUBLE p) {
    const MockPos* pos = sim_sel_pos(); if (!pos) return 0.0;
    if (p == POSITION_VOLUME) return pos->volume;
    if (p == POSITION_PRICE_OPEN) return pos->open_price;
    if (p == POSITION_SL) return pos->sl;
    if (p == POSITION_TP) return pos->tp;
    if (p == POSITION_PROFIT) return pos->profit;
    return pos->swap;
}
inline string PositionGetString(ENUM_POSITION_PROPERTY_STRING p) {
    const MockPos* pos = sim_sel_pos(); if (!pos) return "";
    return p == POSITION_SYMBOL ? pos->symbol : pos->comment;
}

inline int sim_orders_total_raw() { return static_cast<int>(g_env().orders.size()); }
inline int OrdersTotal() { sim_release_async_cancels(); return static_cast<int>(g_env().orders.size()); }
inline ulong OrderGetTicket(int i) {
    if (i < 0 || i >= sim_orders_total_raw()) {
        g_env().sel_ord_idx = -1;
        g_env().sel_ord_valid = false;
        return 0;
    }
    g_env().sel_ord_idx = i;
    g_env().sel_ord_snap = g_env().orders[static_cast<size_t>(i)];
    g_env().sel_ord_valid = true;
    return g_env().sel_ord_snap.ticket;
}
inline bool OrderSelect(ulong ticket) {
    const int n = sim_orders_total_raw();
    for (int i = 0; i < n; ++i) {
        if (g_env().orders[static_cast<size_t>(i)].ticket == ticket) {
            g_env().sel_ord_idx = i;
            g_env().sel_ord_snap = g_env().orders[static_cast<size_t>(i)];
            g_env().sel_ord_valid = true;
            return true;
        }
    }
    g_env().sel_ord_idx = -1;
    g_env().sel_ord_valid = false;
    return false;
}
inline const MockOrd* sim_sel_ord() {
    return g_env().sel_ord_valid ? &g_env().sel_ord_snap : nullptr;
}
inline long OrderGetInteger(ENUM_ORDER_PROPERTY_INTEGER p) {
    const MockOrd* o = sim_sel_ord(); if (!o) return 0;
    if (p == ORDER_TYPE) return o->type;
    if (p == ORDER_TIME_SETUP) return static_cast<long>(o->setup_time);
    if (p == ORDER_TIME_EXPIRATION) return static_cast<long>(o->expiration);
    return static_cast<long>(o->magic);
}
inline double OrderGetDouble(ENUM_ORDER_PROPERTY_DOUBLE p) {
    const MockOrd* o = sim_sel_ord(); if (!o) return 0.0;
    if (p == ORDER_VOLUME_CURRENT) return o->volume;
    if (p == ORDER_PRICE_OPEN) return o->price_open;
    if (p == ORDER_SL) return o->sl;
    return o->tp;
}
inline string OrderGetString(ENUM_ORDER_PROPERTY_STRING p) {
    const MockOrd* o = sim_sel_ord(); if (!o) return "";
    return p == ORDER_SYMBOL ? o->symbol : o->comment;
}

inline bool HistoryDealSelect(ulong ticket) {
    if (g_env().deal_info_fail) return false;
    auto it = g_env().deals.find(ticket);
    if (it == g_env().deals.end()) return false;
    g_env().sel_history_deals.clear();
    g_env().sel_deal_ticket = ticket;
    return true;
}
inline bool HistorySelect(datetime from_date, datetime to_date) {
    if (g_env().deal_info_fail) return false;
    g_env().sel_deal_ticket = 0;
    g_env().sel_history_deals.clear();
    for (const auto& kv : g_env().deals) {
        if (kv.second.time >= from_date && kv.second.time <= to_date)
            g_env().sel_history_deals.push_back(kv.first);
    }
    return true;
}
inline bool HistorySelectByPosition(long position_id) {
    g_env().sel_deal_ticket = 0;
    g_env().sel_history_deals.clear();
    for (const auto& kv : g_env().deals) {
        if (static_cast<long>(kv.second.position_id) == position_id)
            g_env().sel_history_deals.push_back(kv.first);
    }
    return !g_env().sel_history_deals.empty();
}
inline int HistoryDealsTotal() {
    return static_cast<int>(g_env().sel_history_deals.size());
}
inline ulong HistoryDealGetTicket(int i) {
    if (i < 0 || i >= HistoryDealsTotal()) return 0;
    return g_env().sel_history_deals[static_cast<size_t>(i)];
}
inline const MockDeal* sim_find_deal(ulong t) {
    bool in_cache = (t != 0 && t == g_env().sel_deal_ticket);
    if (!in_cache) {
        for (ulong dt : g_env().sel_history_deals) {
            if (dt == t) { in_cache = true; break; }
        }
    }
    if (!in_cache) return nullptr;
    auto it = g_env().deals.find(t);
    return (it != g_env().deals.end()) ? &it->second : nullptr;
}
inline long HistoryDealGetInteger(ulong t, ENUM_DEAL_PROPERTY_INTEGER p) {
    const MockDeal* d = sim_find_deal(t); if (!d) return 0;
    if (p == DEAL_ORDER) return static_cast<long>(d->order);
    if (p == DEAL_POSITION_ID) return static_cast<long>(d->position_id);
    if (p == DEAL_ENTRY) return d->entry;
    if (p == DEAL_TYPE) return d->type;
    if (p == DEAL_MAGIC) return static_cast<long>(d->magic);
    return static_cast<long>(d->time);
}
inline double HistoryDealGetDouble(ulong t, ENUM_DEAL_PROPERTY_DOUBLE p) {
    const MockDeal* d = sim_find_deal(t); if (!d) return 0.0;
    if (p == DEAL_VOLUME) return d->volume;
    if (p == DEAL_PRICE) return d->price;
    if (p == DEAL_PROFIT) return d->profit;
    if (p == DEAL_SWAP) return d->swap;
    if (p == DEAL_COMMISSION) return d->commission;
    return d->fee;
}
inline string HistoryDealGetString(ulong t, ENUM_DEAL_PROPERTY_STRING) {
    const MockDeal* d = sim_find_deal(t);
    return d ? d->symbol : "";
}

inline double sim_calc_pnl(const MockPos& p, double close_px, double vol = -1.0) {
    double v = (vol >= 0.0 ? vol : p.volume);
    double dir = (p.type == POSITION_TYPE_BUY ? 1.0 : -1.0);
    double ts = sim_sym_tick_size(p.symbol);
    double tv = sim_sym_tick_value(p.symbol);
    double ticks = (close_px - p.open_price) / (ts > 0.0 ? ts : 1.0);
    return dir * ticks * tv * v;
}

inline void sim_update_mtm() {
    if (!g_env().sim_mark_to_market) return;
    double floating = 0.0;
    double used_margin = 0.0;
    for (auto& p : g_env().positions) {
        double mark = (p.type == POSITION_TYPE_BUY ? sim_sym_bid(p.symbol) : sim_sym_ask(p.symbol));
        p.profit = sim_calc_pnl(p, mark);
        floating += p.profit;
        double mreq = 0.0;
        ENUM_ORDER_TYPE ot = (p.type == POSITION_TYPE_BUY ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
        if (OrderCalcMargin(ot, p.symbol, p.volume, p.open_price, mreq))
            used_margin += mreq;
    }
    g_env().equity = g_env().balance + floating;
    g_env().margin_free = g_env().equity - used_margin;
}

inline void sim_record_deal(const MockDeal& d) {
    g_env().deals[d.ticket] = d;
    g_env().all_deals_log.push_back(d.ticket);
    if (d.entry == DEAL_ENTRY_OUT || d.entry == DEAL_ENTRY_INOUT)
        g_env().closed_deals_log.push_back(d.ticket);
    if (g_env().calc_pnl) {
        g_env().balance += d.profit + d.commission + d.fee + d.swap;
        if (!g_env().sim_mark_to_market) {
            g_env().equity = g_env().balance;
            g_env().margin_free = g_env().equity;
        }
    }
}

// Applies a fill to g_env().positions using hedging or true netting aggregation (returns position_id).
inline ulong sim_apply_fill(const string& sym, bool is_long, double fill_vol, double fill_px,
                            double sl, double tp, ulong magic, const string& comment,
                            ulong order_t, ulong deal_t, bool stage_async = false) {
    double comm = -sim_sym_comm(sym) * fill_vol * 0.5;
    double fee  = -sim_sym_fee(sym) * fill_vol * 0.5;
    double swap = sim_sym_swap(sym) * fill_vol * 0.5;

    if (stage_async) {
        MockEnv::PendingAsyncFill f;
        f.sym = sym; f.is_long = is_long; f.vol = fill_vol; f.px = fill_px;
        f.sl = sl; f.tp = tp; f.magic = magic; f.comment = comment;
        f.order_t = order_t; f.deal_t = deal_t;
        g_env().pending_async_fills.push_back(f);
        return order_t;
    }

    if (g_env().sim_netting &&
        g_env().account_mode != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING) {
        for (size_t i = 0; i < g_env().positions.size(); ++i) {
            MockPos& p = g_env().positions[i];
            if (p.symbol != sym) continue;
            bool p_long = (p.type == POSITION_TYPE_BUY);
            ulong pid = (p.position_id > 0 ? p.position_id : p.ticket);
            if (p_long == is_long) {
                double new_vol = p.volume + fill_vol;
                p.open_price = (p.open_price * p.volume + fill_px * fill_vol) / new_vol;
                p.volume = new_vol;
                if (g_env().sim_mutate_netting_ticket) p.ticket = order_t;
                if (sl > 0.0) p.sl = sl;
                if (tp > 0.0) p.tp = tp;
                MockDeal d;
                d.ticket = deal_t; d.order = order_t; d.position_id = pid; d.symbol = sym;
                d.entry = DEAL_ENTRY_IN; d.type = is_long ? DEAL_TYPE_BUY : DEAL_TYPE_SELL;
                d.volume = fill_vol; d.price = fill_px; d.commission = comm; d.fee = fee; d.swap = swap;
                d.magic = magic; d.time = g_env().server_time;
                sim_record_deal(d);
                sim_update_mtm();
                return pid;
            }
            // Opposite netting fill: partial reduce, full close, or flip (DEAL_ENTRY_INOUT).
            double close_vol = std::min(p.volume, fill_vol);
            double rem_fill  = fill_vol - close_vol;
            double rem_pos   = p.volume - close_vol;
            double pnl = g_env().calc_pnl ? sim_calc_pnl(p, fill_px, close_vol) : 0.0;
            MockDeal d;
            d.ticket = deal_t; d.order = order_t; d.position_id = pid; d.symbol = sym;
            d.entry = (rem_fill > 1e-9 ? DEAL_ENTRY_INOUT : DEAL_ENTRY_OUT);
            d.type = is_long ? DEAL_TYPE_BUY : DEAL_TYPE_SELL;
            d.volume = fill_vol; d.price = fill_px; d.profit = pnl;
            d.commission = comm; d.fee = fee; d.swap = swap;
            d.magic = magic; d.time = g_env().server_time;
            sim_record_deal(d);
            if (rem_fill > 1e-9) {
                p.type = is_long ? POSITION_TYPE_BUY : POSITION_TYPE_SELL;
                p.volume = rem_fill;
                p.open_price = fill_px;
                p.sl = sl; p.tp = tp; p.magic = magic; p.comment = comment;
                p.position_id = order_t;
                p.ticket = order_t;
                p.time = g_env().server_time;
            } else if (rem_pos > 1e-9) {
                p.volume = rem_pos;
                if (g_env().sim_mutate_netting_ticket) p.ticket = order_t;
            } else {
                g_env().positions.erase(g_env().positions.begin() + static_cast<long>(i));
            }
            sim_update_mtm();
            return pid;
        }
    }

    MockPos p;
    p.ticket = order_t; p.position_id = order_t; p.symbol = sym;
    p.type = is_long ? POSITION_TYPE_BUY : POSITION_TYPE_SELL;
    p.volume = fill_vol; p.open_price = fill_px; p.sl = sl; p.tp = tp;
    p.time = g_env().server_time; p.magic = magic; p.comment = comment;
    g_env().positions.push_back(p);

    MockDeal d;
    d.ticket = deal_t; d.order = order_t; d.position_id = order_t; d.symbol = sym;
    d.entry = DEAL_ENTRY_IN; d.type = is_long ? DEAL_TYPE_BUY : DEAL_TYPE_SELL;
    d.volume = fill_vol; d.price = fill_px; d.commission = comm; d.fee = fee; d.swap = swap;
    d.magic = magic; d.time = p.time;
    sim_record_deal(d);
    sim_update_mtm();
    return order_t;
}

// Closes a single position directly at an exact fill price (for SL/TP/gap execution).
inline ulong sim_close_position_at(size_t idx, double close_px, ulong magic = 0) {
    MockPos p = g_env().positions[idx];
    double pnl = g_env().calc_pnl ? sim_calc_pnl(p, close_px) : 0.0;
    double comm = g_env().calc_pnl ? (-sim_sym_comm(p.symbol) * p.volume * 0.5) : 0.0;
    double fee  = g_env().calc_pnl ? (-sim_sym_fee(p.symbol) * p.volume * 0.5) : 0.0;
    double swap = g_env().calc_pnl ? (sim_sym_swap(p.symbol) * p.volume * 0.5) : 0.0;
    ulong dt = g_env().next_ticket++ + 20000;
    MockDeal d;
    d.ticket = dt; d.order = dt;
    d.position_id = (p.position_id > 0 ? p.position_id : p.ticket);
    d.symbol = p.symbol; d.entry = DEAL_ENTRY_OUT;
    d.type = (p.type == POSITION_TYPE_BUY ? DEAL_TYPE_SELL : DEAL_TYPE_BUY);
    d.volume = p.volume; d.price = close_px; d.profit = pnl;
    d.commission = comm; d.fee = fee; d.swap = swap;
    d.magic = magic; d.time = g_env().server_time;
    g_env().positions.erase(g_env().positions.begin() + static_cast<long>(idx));
    sim_record_deal(d);
    sim_update_mtm();
    return dt;
}

// Processes a live market tick: fills pending Limit/Stop orders, triggers SL/TP independently, updates MTM.
inline void sim_process_tick(double bid, double ask, double last, datetime t) {
    g_env().server_time = t;
    g_env().bid = bid;
    g_env().ask = ask;
    g_env().last = last;
    if (auto it = g_env().symbol_specs.find(g_env().chart_symbol); it != g_env().symbol_specs.end()) {
        it->second.bid = bid;
        it->second.ask = ask;
        it->second.last = last;
    }
    sim_release_async_fills();

    // 1. Evaluate resting pending orders (enforce ORDER_TIME_DAY & ORDER_TIME_SPECIFIED expiry, then Limit/Stop fills).
    for (size_t i = 0; i < g_env().orders.size(); ) {
        MockOrd o = g_env().orders[i];
        const bool exp_spec = (o.time_type == ORDER_TIME_SPECIFIED && o.expiration > 0 && t > 0 && t >= o.expiration);
        const long tz_off   = static_cast<long>(g_env().sim_broker_tz_offset_min) * 60L;
        const bool exp_day  = (o.time_type == ORDER_TIME_DAY && o.setup_time > 0 && t > 0 && ((t + tz_off) / 86400) > ((o.setup_time + tz_off) / 86400));
        if (exp_spec || exp_day) {
            g_env().orders.erase(g_env().orders.begin() + static_cast<long>(i));
            continue;
        }
        bool triggered = false;
        bool is_long = false;
        double fill_px = o.price_open;
        const double obid = (o.symbol == g_env().chart_symbol ? bid : sim_sym_bid(o.symbol));
        const double oask = (o.symbol == g_env().chart_symbol ? ask : sim_sym_ask(o.symbol));
        if (o.type == ORDER_TYPE_BUY_LIMIT && oask <= o.price_open) {
            triggered = true; is_long = true; fill_px = o.price_open;
        } else if (o.type == ORDER_TYPE_SELL_LIMIT && obid >= o.price_open) {
            triggered = true; is_long = false; fill_px = o.price_open;
        } else if (o.type == ORDER_TYPE_BUY_STOP && oask >= o.price_open) {
            triggered = true; is_long = true; fill_px = std::max(oask, o.price_open) + g_env().sim_stop_slippage_price;
        } else if (o.type == ORDER_TYPE_SELL_STOP && obid <= o.price_open) {
            triggered = true; is_long = false; fill_px = std::min(obid, o.price_open) - g_env().sim_stop_slippage_price;
        }
        if (!triggered) { ++i; continue; }

        bool is_limit = (o.type == ORDER_TYPE_BUY_LIMIT || o.type == ORDER_TYPE_SELL_LIMIT);
        double step = sim_sym_lot_step(o.symbol);
        double fill_vol = o.volume;
        if (is_limit && g_env().limit_partial_fill_ratio < 0.999999 && o.volume > step * 1.5) {
            fill_vol = std::max(step, std::floor((o.volume * g_env().limit_partial_fill_ratio) / step) * step);
        }
        if (is_limit && o.comment.rfind("AMP_TP|", 0) == 0) g_env().limit_tp_fills++;

        if (fill_vol + 1e-9 < o.volume) {
            g_env().orders[i].volume = o.volume - fill_vol;
            ++i;
        } else {
            g_env().orders.erase(g_env().orders.begin() + static_cast<long>(i));
        }
        ulong deal_t = g_env().next_ticket++ + 10000;
        sim_apply_fill(o.symbol, is_long, fill_vol, fill_px, o.sl, o.tp, o.magic, o.comment, o.ticket, deal_t, false);
    }

    // 2. Evaluate open positions' native SL/TP independently (gap-through + stop slippage, no overwrite).
    for (size_t i = 0; i < g_env().positions.size(); ) {
        const MockPos& p = g_env().positions[i];
        bool is_long = (p.type == POSITION_TYPE_BUY);
        double pbid = (p.symbol == g_env().chart_symbol ? bid : sim_sym_bid(p.symbol));
        double pask = (p.symbol == g_env().chart_symbol ? ask : sim_sym_ask(p.symbol));
        if (is_long) {
            if (p.sl > 0.0 && pbid <= p.sl) {
                sim_close_position_at(i, std::min(pbid, p.sl) - g_env().sim_stop_slippage_price, 0);
                continue;
            }
            if (p.tp > 0.0 && pbid >= p.tp) {
                sim_close_position_at(i, p.tp, 0);
                continue;
            }
        } else {
            if (p.sl > 0.0 && pask >= p.sl) {
                sim_close_position_at(i, std::max(pask, p.sl) + g_env().sim_stop_slippage_price, 0);
                continue;
            }
            if (p.tp > 0.0 && pask <= p.tp) {
                sim_close_position_at(i, p.tp, 0);
                continue;
            }
        }
        ++i;
    }

    sim_update_mtm();
}

inline bool IsStopped() { return g_env().is_stopped; }

class CTrade {
    ulong m_magic = 0;
    ulong m_dev = 10;
    uint m_ret = 0;
    ulong m_order = 0, m_deal = 0;
    double m_price = 0, m_vol = 0;
    ENUM_ORDER_TYPE_FILLING m_filling = ORDER_FILLING_FOK;
public:
    void SetAsyncMode(bool) {}
    void SetExpertMagicNumber(ulong m) { m_magic = m; }
    void SetDeviationInPoints(ulong d) { m_dev = d; }
    void SetTypeFilling(ENUM_ORDER_TYPE_FILLING f) { m_filling = f; g_env().last_filling = f; }
    bool SetTypeFillingBySymbol(const string& sym) {
        long fm = SymbolInfoInteger(sym, SYMBOL_FILLING_MODE);
        if ((fm & SYMBOL_FILLING_FOK) != 0) m_filling = ORDER_FILLING_FOK;
        else if ((fm & SYMBOL_FILLING_IOC) != 0) m_filling = ORDER_FILLING_IOC;
        else m_filling = ORDER_FILLING_RETURN;
        g_env().last_filling = m_filling;
        return true;
    }
    uint ResultRetcode() const { return m_ret; }
    string ResultRetcodeDescription() const {
        if (m_ret == TRADE_RETCODE_DONE) return "done";
        if (m_ret == TRADE_RETCODE_PLACED) return "placed";
        if (m_ret == TRADE_RETCODE_INVALID_FILL) return "invalid_fill";
        if (m_ret == TRADE_RETCODE_INVALID_PRICE) return "invalid_price";
        return "err_" + std::to_string(m_ret);
    }
    ulong ResultOrder() const { return m_order; }
    ulong ResultDeal() const { return m_deal; }
    double ResultPrice() const { return m_price; }
    double ResultVolume() const { return m_vol; }

    static uint pop_rc(std::vector<uint>& q, uint fallback) {
        if (!q.empty()) {
            uint rc = q.front();
            q.erase(q.begin());
            return rc;
        }
        return fallback;
    }

    bool openMarket(double vol, const string& sym, double price, double sl, double tp,
                    const string& comment, bool is_long) {
        m_ret = 0; m_order = 0; m_deal = 0; m_price = 0.0; m_vol = 0.0;
        g_env().send_calls++;
        if (g_env().reject_market_fok && m_filling == ORDER_FILLING_FOK) {
            m_ret = TRADE_RETCODE_INVALID_FILL;
            return false;
        }
        if (g_env().sim_enforce_margin) {
            double req_m = 0.0;
            double chk_px = (price > 0.0 ? price : (is_long ? sim_sym_ask(sym) : sim_sym_bid(sym)));
            if (OrderCalcMargin(is_long ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, sym, vol, chk_px, req_m) && req_m > g_env().margin_free + 1e-6) {
                m_ret = TRADE_RETCODE_NO_MONEY;
                return false;
            }
        }
        const long sl_pts_mkt = std::max(0L, SymbolInfoInteger(sym, SYMBOL_TRADE_STOPS_LEVEL));
        if (g_env().sim_enforce_stop_level_on_entry && sl_pts_mkt > 0) {
            const double min_d = static_cast<double>(sl_pts_mkt) * sim_sym_point(sym) - 1e-9;
            const double bid = sim_sym_bid(sym), ask = sim_sym_ask(sym);
            if (is_long) {
                if ((sl > 0.0 && (bid - sl) < min_d) || (tp > 0.0 && (tp - bid) < min_d)) {
                    m_ret = TRADE_RETCODE_INVALID_STOPS;
                    return false;
                }
            } else {
                if ((sl > 0.0 && (sl - ask) < min_d) || (tp > 0.0 && (ask - tp) < min_d)) {
                    m_ret = TRADE_RETCODE_INVALID_STOPS;
                    return false;
                }
            }
        }
        if (g_env().sim_async_placed_once) {
            g_env().sim_async_placed_once = false;
            ulong t = g_env().next_ticket++;
            double base_px = (price > 0.0 ? price : (is_long ? sim_sym_ask(sym) : sim_sym_bid(sym)));
            double fill_px = base_px + (is_long ? g_env().fill_slippage_price : -g_env().fill_slippage_price);
            sim_apply_fill(sym, is_long, vol, fill_px, sl, tp, m_magic, comment, t, t + 10000, true);
            m_ret = TRADE_RETCODE_PLACED;
            m_order = t; m_deal = 0; m_price = 0.0; m_vol = 0.0;
            return true;
        }
        bool sim_timeout_filled = false;
        if (g_env().timeout_still_filled) {
            g_env().timeout_still_filled = false;
            sim_timeout_filled = true;
            m_ret = TRADE_RETCODE_TIMEOUT;
        } else {
            m_ret = pop_rc(g_env().send_retcode_queue, g_env().next_retcode);
            if (m_ret != TRADE_RETCODE_DONE && m_ret != TRADE_RETCODE_DONE_PARTIAL) return false;
        }
        double step = sim_sym_lot_step(sym);
        double fill_vol = (m_ret == TRADE_RETCODE_DONE_PARTIAL)
            ? std::max(step, std::floor((vol * g_env().partial_fill_ratio) / step) * step)
            : vol;
        double base_px = (price > 0.0 ? price : (is_long ? sim_sym_ask(sym) : sim_sym_bid(sym)));
        double fill_px = base_px + (is_long ? g_env().fill_slippage_price : -g_env().fill_slippage_price);
        ulong t = g_env().next_ticket++;
        m_order = t; m_deal = t + 10000;
        m_price = (g_env().zero_result_price ? 0.0 : fill_px);
        m_vol = fill_vol;
        sim_apply_fill(sym, is_long, fill_vol, fill_px, sl, tp, m_magic, comment, t, m_deal, false);
        if (sim_timeout_filled) {
            m_order = 0; m_deal = 0; m_price = 0; m_vol = 0;
            return false;
        }
        return true;
    }
    bool Buy(double v, const string& s, double p, double sl, double tp, const string& c = "") {
        return openMarket(v, s, p, sl, tp, c, true);
    }
    bool Sell(double v, const string& s, double p, double sl, double tp, const string& c = "") {
        return openMarket(v, s, p, sl, tp, c, false);
    }
    bool openPending(double v, double p, const string& s, double sl, double tp,
                     ENUM_ORDER_TYPE_TIME tt, datetime exp, const string& c, ENUM_ORDER_TYPE ot) {
        m_ret = 0; m_order = 0; m_deal = 0; m_price = 0.0; m_vol = 0.0;
        g_env().send_calls++;
        if (g_env().reject_pending_return && m_filling == ORDER_FILLING_RETURN) {
            m_ret = TRADE_RETCODE_INVALID_FILL;
            return false;
        }
        uint forced = pop_rc(g_env().send_retcode_queue, g_env().next_retcode);
        if (forced != 0 && forced != TRADE_RETCODE_DONE && forced != TRADE_RETCODE_PLACED) {
            m_ret = forced;
            return false;
        }
        if (g_env().sim_enforce_margin) {
            double req_m = 0.0;
            if (OrderCalcMargin(ot, s, v, p, req_m) && req_m > g_env().margin_free + 1e-6) {
                m_ret = TRADE_RETCODE_NO_MONEY;
                return false;
            }
        }
        const long sl_pts_pnd = std::max(0L, SymbolInfoInteger(s, SYMBOL_TRADE_STOPS_LEVEL));
        if (g_env().sim_enforce_stop_level_on_entry && sl_pts_pnd > 0) {
            const double min_d = static_cast<double>(sl_pts_pnd) * sim_sym_point(s) - 1e-9;
            const bool is_long_p = (ot == ORDER_TYPE_BUY_LIMIT || ot == ORDER_TYPE_BUY_STOP);
            if (is_long_p) {
                if ((sl > 0.0 && (p - sl) < min_d) || (tp > 0.0 && (tp - p) < min_d)) {
                    m_ret = TRADE_RETCODE_INVALID_STOPS;
                    return false;
                }
            } else {
                if ((sl > 0.0 && (sl - p) < min_d) || (tp > 0.0 && (p - tp) < min_d)) {
                    m_ret = TRADE_RETCODE_INVALID_STOPS;
                    return false;
                }
            }
        }
        if (g_env().sim_limit_reject_wrong_side) {
            if (ot == ORDER_TYPE_BUY_LIMIT && p >= sim_sym_ask(s)) {
                m_ret = TRADE_RETCODE_INVALID_PRICE;
                return false;
            }
            if (ot == ORDER_TYPE_SELL_LIMIT && p <= sim_sym_bid(s)) {
                m_ret = TRADE_RETCODE_INVALID_PRICE;
                return false;
            }
            if (ot == ORDER_TYPE_BUY_STOP && p <= sim_sym_ask(s)) {
                m_ret = TRADE_RETCODE_INVALID_PRICE;
                return false;
            }
            if (ot == ORDER_TYPE_SELL_STOP && p >= sim_sym_bid(s)) {
                m_ret = TRADE_RETCODE_INVALID_PRICE;
                return false;
            }
        }
        m_ret = TRADE_RETCODE_PLACED;
        ulong t = g_env().next_ticket++;
        m_order = t; m_price = p; m_vol = v;
        MockOrd o; o.ticket = t; o.symbol = s; o.type = ot; o.time_type = tt; o.volume = v;
        o.price_open = p; o.sl = sl; o.tp = tp; o.setup_time = g_env().server_time;
        o.expiration = exp; o.magic = m_magic; o.comment = c;
        g_env().orders.push_back(o);
        return true;
    }
    bool BuyLimit(double v, double p, const string& s, double sl, double tp,
                  ENUM_ORDER_TYPE_TIME tt, datetime exp, const string& c = "") {
        return openPending(v, p, s, sl, tp, tt, exp, c, ORDER_TYPE_BUY_LIMIT);
    }
    bool SellLimit(double v, double p, const string& s, double sl, double tp,
                   ENUM_ORDER_TYPE_TIME tt, datetime exp, const string& c = "") {
        return openPending(v, p, s, sl, tp, tt, exp, c, ORDER_TYPE_SELL_LIMIT);
    }
    bool BuyStop(double v, double p, const string& s, double sl, double tp,
                 ENUM_ORDER_TYPE_TIME tt, datetime exp, const string& c = "") {
        return openPending(v, p, s, sl, tp, tt, exp, c, ORDER_TYPE_BUY_STOP);
    }
    bool SellStop(double v, double p, const string& s, double sl, double tp,
                  ENUM_ORDER_TYPE_TIME tt, datetime exp, const string& c = "") {
        return openPending(v, p, s, sl, tp, tt, exp, c, ORDER_TYPE_SELL_STOP);
    }
    bool PositionModify(ulong ticket, double sl, double tp) {
        m_ret = 0; m_order = 0; m_deal = 0; m_price = 0.0; m_vol = 0.0;
        g_env().modify_calls++;
        if (g_env().sim_async_modify_once) {
            g_env().sim_async_modify_once = false;
            bool found = false;
            for (const auto& p : g_env().positions) {
                if (p.ticket == ticket) {
                    found = true;
                    if (g_env().enforce_stop_level_on_modify) {
                        double pt = sim_sym_point(p.symbol);
                        double min_d = static_cast<double>(std::max(0L, SymbolInfoInteger(p.symbol, SYMBOL_TRADE_STOPS_LEVEL))) * pt;
                        double frz_d = static_cast<double>(std::max(0L, SymbolInfoInteger(p.symbol, SYMBOL_TRADE_FREEZE_LEVEL))) * pt;
                        double eps = pt * 1e-6;
                        bool is_long = (p.type == POSITION_TYPE_BUY);
                        double pbid = sim_sym_bid(p.symbol), pask = sim_sym_ask(p.symbol);
                        if (frz_d > 0.0) {
                            if (p.sl > 0.0 && (is_long ? (pbid - p.sl) : (p.sl - pask)) < frz_d - eps) { m_ret = TRADE_RETCODE_FROZEN; return false; }
                            if (p.tp > 0.0 && (is_long ? (p.tp - pbid) : (pask - p.tp)) < frz_d - eps) { m_ret = TRADE_RETCODE_FROZEN; return false; }
                        }
                        if (sl > 0.0) {
                            double d = is_long ? (pbid - sl) : (sl - pask);
                            if (d <= 0.0 || d + eps < min_d) { m_ret = TRADE_RETCODE_INVALID_STOPS; return false; }
                        }
                        if (tp > 0.0) {
                            double d = is_long ? (tp - pbid) : (pask - tp);
                            if (d <= 0.0 || d + eps < min_d) { m_ret = TRADE_RETCODE_INVALID_STOPS; return false; }
                        }
                    }
                    break;
                }
            }
            if (!found) { m_ret = TRADE_RETCODE_POSITION_CLOSED; return false; }
            g_env().pending_async_modifies.push_back({ticket, sl, tp});
            m_ret = TRADE_RETCODE_PLACED;
            return true;
        }
        uint forced = pop_rc(g_env().modify_retcode_queue, 0);
        if (forced != 0) {
            m_ret = forced;
            if (forced == TRADE_RETCODE_DONE) {
                bool found = false;
                for (auto& p : g_env().positions) {
                    if (p.ticket == ticket) { p.sl = sl; p.tp = tp; found = true; break; }
                }
                if (!found) { m_ret = TRADE_RETCODE_POSITION_CLOSED; return false; }
                return true;
            }
            return false;
        }
        for (auto& p : g_env().positions) {
            if (p.ticket == ticket) {
                if (g_env().enforce_stop_level_on_modify) {
                    double pt = sim_sym_point(p.symbol);
                    double min_d = static_cast<double>(std::max(0L, SymbolInfoInteger(p.symbol, SYMBOL_TRADE_STOPS_LEVEL))) * pt;
                    double frz_d = static_cast<double>(std::max(0L, SymbolInfoInteger(p.symbol, SYMBOL_TRADE_FREEZE_LEVEL))) * pt;
                    double eps = pt * 1e-6;
                    bool is_long = (p.type == POSITION_TYPE_BUY);
                    double pbid = sim_sym_bid(p.symbol), pask = sim_sym_ask(p.symbol);
                    if (frz_d > 0.0) {
                        if (p.sl > 0.0) {
                            double cur_sl_d = is_long ? (pbid - p.sl) : (p.sl - pask);
                            if (cur_sl_d < frz_d - eps) { m_ret = TRADE_RETCODE_FROZEN; return false; }
                        }
                        if (p.tp > 0.0) {
                            double cur_tp_d = is_long ? (p.tp - pbid) : (pask - p.tp);
                            if (cur_tp_d < frz_d - eps) { m_ret = TRADE_RETCODE_FROZEN; return false; }
                        }
                    }
                    if (sl > 0.0) {
                        double d = is_long ? (pbid - sl) : (sl - pask);
                        if (d <= 0.0 || d + eps < min_d) { m_ret = TRADE_RETCODE_INVALID_STOPS; return false; }
                    }
                    if (tp > 0.0) {
                        double d = is_long ? (tp - pbid) : (pask - tp);
                        if (d <= 0.0 || d + eps < min_d) { m_ret = TRADE_RETCODE_INVALID_STOPS; return false; }
                    }
                }
                if (std::fabs(sl - p.sl) <= 1e-12 && std::fabs(tp - p.tp) <= 1e-12) {
                    m_ret = TRADE_RETCODE_NO_CHANGES;
                    return false;
                }
                p.sl = sl; p.tp = tp; m_ret = TRADE_RETCODE_DONE; return true;
            }
        }
        m_ret = TRADE_RETCODE_POSITION_CLOSED;
        return false;
    }
    bool PositionClose(ulong ticket, ulong /*dev*/) {
        m_ret = 0; m_order = 0; m_deal = 0; m_price = 0.0; m_vol = 0.0;
        g_env().close_calls++;
        g_env().last_close_magic = m_magic;
        if (g_env().reject_close_ioc && m_filling == ORDER_FILLING_IOC) {
            m_ret = TRADE_RETCODE_INVALID_FILL;
            return false;
        }
        if (g_env().sim_async_close_once) {
            g_env().sim_async_close_once = false;
            bool found = false;
            for (const auto& p : g_env().positions) { if (p.ticket == ticket) { found = true; break; } }
            if (!found) { m_ret = TRADE_RETCODE_POSITION_CLOSED; return false; }
            g_env().pending_async_closes.push_back({ticket, m_magic});
            m_ret = TRADE_RETCODE_PLACED;
            return true;
        }
        uint forced = pop_rc(g_env().close_retcode_queue, 0);
        if (forced != 0 && forced != TRADE_RETCODE_DONE && forced != TRADE_RETCODE_DONE_PARTIAL) {
            m_ret = forced;
            return false;
        }
        for (size_t i = 0; i < g_env().positions.size(); ++i) {
            MockPos& p = g_env().positions[i];
            if (p.ticket == ticket) {
                if (g_env().enforce_stop_level_on_modify) {
                    double pt = sim_sym_point(p.symbol);
                    double frz_d = static_cast<double>(std::max(0L, SymbolInfoInteger(p.symbol, SYMBOL_TRADE_FREEZE_LEVEL))) * pt;
                    double eps = pt * 1e-6;
                    if (frz_d > 0.0) {
                        bool is_long = (p.type == POSITION_TYPE_BUY);
                        double pbid = sim_sym_bid(p.symbol), pask = sim_sym_ask(p.symbol);
                        if (p.sl > 0.0) {
                            double cur_sl_d = is_long ? (pbid - p.sl) : (p.sl - pask);
                            if (cur_sl_d < frz_d - eps) { m_ret = TRADE_RETCODE_FROZEN; return false; }
                        }
                        if (p.tp > 0.0) {
                            double cur_tp_d = is_long ? (p.tp - pbid) : (pask - p.tp);
                            if (cur_tp_d < frz_d - eps) { m_ret = TRADE_RETCODE_FROZEN; return false; }
                        }
                    }
                }
                double step = sim_sym_lot_step(p.symbol);
                if (forced == TRADE_RETCODE_DONE_PARTIAL && p.volume <= step * 1.5) {
                    m_ret = TRADE_RETCODE_INVALID;
                    return false;
                }
                if ((g_env().partial_close_once || forced == TRADE_RETCODE_DONE_PARTIAL) && p.volume > step * 1.5) {
                    g_env().partial_close_once = false;
                    double close_vol = std::max(step, std::floor((p.volume * 0.5) / step) * step);
                    double rem_vol = p.volume - close_vol;
                    double close_px = (p.type == POSITION_TYPE_BUY ? sim_sym_bid(p.symbol) : sim_sym_ask(p.symbol));
                    double pnl = g_env().calc_pnl ? sim_calc_pnl(p, close_px, close_vol) : 0.0;
                    double comm = g_env().calc_pnl ? (-sim_sym_comm(p.symbol) * close_vol * 0.5) : 0.0;
                    double fee  = g_env().calc_pnl ? (-sim_sym_fee(p.symbol) * close_vol * 0.5) : 0.0;
                    double swap = g_env().calc_pnl ? (sim_sym_swap(p.symbol) * close_vol * 0.5) : 0.0;
                    ulong dt = g_env().next_ticket++ + 20000;
                    MockDeal d;
                    d.ticket = dt; d.order = dt;
                    d.position_id = (p.position_id > 0 ? p.position_id : p.ticket);
                    d.symbol = p.symbol; d.entry = DEAL_ENTRY_OUT;
                    d.type = (p.type == POSITION_TYPE_BUY ? DEAL_TYPE_SELL : DEAL_TYPE_BUY);
                    d.volume = close_vol; d.price = close_px; d.profit = pnl;
                    d.commission = comm; d.swap = swap; d.fee = fee; d.magic = m_magic; d.time = g_env().server_time;
                    p.volume = rem_vol;
                    if (g_env().sim_mutate_netting_ticket) p.ticket = g_env().next_ticket++;
                    sim_record_deal(d);
                    sim_update_mtm();
                    m_order = dt; m_deal = dt; m_price = close_px; m_vol = close_vol;
                    m_ret = TRADE_RETCODE_DONE_PARTIAL;
                    return true;
                }
                double close_px = (p.type == POSITION_TYPE_BUY ? sim_sym_bid(p.symbol) : sim_sym_ask(p.symbol));
                const double close_vol = p.volume;
                const ulong dt = sim_close_position_at(i, close_px, m_magic);
                m_order = dt; m_deal = dt; m_price = close_px; m_vol = close_vol;
                m_ret = TRADE_RETCODE_DONE;
                return true;
            }
        }
        m_ret = TRADE_RETCODE_POSITION_CLOSED;
        return false;
    }
    bool OrderDelete(ulong ticket) {
        m_ret = 0; m_order = 0; m_deal = 0; m_price = 0.0; m_vol = 0.0;
        g_env().cancel_calls++;
        if (g_env().sim_async_cancel_once) {
            g_env().sim_async_cancel_once = false;
            bool found = false;
            for (const auto& o : g_env().orders) { if (o.ticket == ticket) { found = true; break; } }
            if (!found) { m_ret = TRADE_RETCODE_INVALID; return false; }
            g_env().pending_async_cancels.push_back(ticket);
            m_ret = TRADE_RETCODE_PLACED;
            return true;
        }
        uint forced = pop_rc(g_env().cancel_retcode_queue, 0);
        if (forced != 0 && forced != TRADE_RETCODE_DONE) {
            m_ret = forced;
            return false;
        }
        for (auto it = g_env().orders.begin(); it != g_env().orders.end(); ++it) {
            if (it->ticket == ticket) {
                if (g_env().enforce_stop_level_on_modify) {
                    double pt = sim_sym_point(it->symbol);
                    double frz_d = static_cast<double>(std::max(0L, SymbolInfoInteger(it->symbol, SYMBOL_TRADE_FREEZE_LEVEL))) * pt;
                    double eps = pt * 1e-6;
                    if (frz_d > 0.0) {
                        bool is_buy = (it->type == ORDER_TYPE_BUY_LIMIT || it->type == ORDER_TYPE_BUY_STOP || it->type == ORDER_TYPE_BUY_STOP_LIMIT);
                        double ref_px = is_buy ? sim_sym_ask(it->symbol) : sim_sym_bid(it->symbol);
                        if (std::fabs(it->price_open - ref_px) < frz_d - eps) {
                            m_ret = TRADE_RETCODE_FROZEN;
                            return false;
                        }
                    }
                }
                g_env().orders.erase(it);
                m_ret = TRADE_RETCODE_DONE;
                return true;
            }
        }
        m_ret = TRADE_RETCODE_INVALID;
        return false;
    }
};
