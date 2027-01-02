#!/usr/bin/env python3
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path("/home/antigravity/hazemakhaleel-dotcom/MT5_EA")
SCRATCH = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch")
SHIM = SCRATCH / "mql5_shim.hpp"

LAYERS = {
    "Shared": 0,
    "Adapter": 1,
    "State": 2,
    "MarketPlatform": 2,
    "Signals": 3,
    "Risk": 3,
    "Execution": 3,
    "Portfolio": 4,
    "PositionManager": 4,
    "Kernel": 5,
}

DTO_NAMES = (
    "SymbolMeta|TickInfo|MarketSnapshot|EntrySignal|ExitAdvice|PositionInfo|"
    "OrderInfo|SendRequest|SendResult|DealInfo|StateConfig|Telemetry|"
    "MarketConfig|RiskContext|SizingDecision|OrderIntent|ExecPolicy|"
    "ExecRequest|ExecReport|DeferredBracket|ReconcileReport|PortfolioState|"
    "PortfolioDecision|PMTrailConfig|PMConfig|PMPositionTrack|PMTrailDecision|"
    "PMStepResult|KernelConfig|KernelContext|EMACrossConfig|MaxHoldConfig|RetInfo"
)

errors = []

def fail(msg):
    errors.append(msg)
    print(f"[STATIC FAIL] {msg}")

def gather_files():
    return sorted(list(REPO.rglob("*.mqh")) + list(REPO.rglob("*.mq5")))

def strip_comments(text):
    text = re.sub(r"//.*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return text

def strip_strings(text):
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)

def block_layer(path: Path):
    rel = path.relative_to(REPO).parts
    if len(rel) >= 4 and rel[0] == "SHATrade" and rel[1] == "Include" and rel[2] == "TradingBlocks":
        blk = rel[3]
        return blk, LAYERS.get(blk, 99)
    return None, None

def static_checks(files):
    print(f"=== Static checks on {len(files)} MQL5 files ===")
    guards = {}
    graph = {}

    mql4_forbidden = [
        (r"#property\s+strict", "#property strict"),
        (r"\bOrderSelect\s*\([^,)]+,", "MQL4 2-arg OrderSelect("),
        (r"\bSELECT_BY_POS\b|\bSELECT_BY_TICKET\b", "MQL4 SELECT_BY_*"),
        (r"\bOrdersHistoryTotal\s*\(", "OrdersHistoryTotal("),
        (r"\bMarketInfo\s*\(", "MarketInfo("),
        (r"\bRefreshRates\s*\(", "RefreshRates("),
        (r"\bOP_BUY\b|\bOP_SELL\b", "OP_BUY/OP_SELL"),
    ]
    cpp_forbidden = [
        (r"\bnullptr\b", "nullptr"),
        (r"->", "-> operator"),
        (r"\bstd::", "std::"),
        (r"\bauto\s+[A-Za-z_]", "auto variable"),
        (r"\bconstexpr\b", "constexpr"),
        (r"\bstatic_assert\b", "static_assert"),
        (rf"=\s*(?:{DTO_NAMES})\s*\(\s*\)\s*;", "temporary struct ctor assignment"),
    ]
    adapter_only_apis = [
        r"<Trade/Trade\.mqh>", r"\bCTrade\b", r"\bPositionSelect\b",
        r"\bPositionSelectByTicket\b", r"\bPositionClose\b", r"\bPositionGetTicket\b",
        r"\bPositionsTotal\b", r"\bOrdersTotal\b", r"\bOrderGetTicket\b",
        r"\bSymbolInfoDouble\b", r"\bSymbolInfoInteger\b", r"\bSymbolInfoTick\b",
        r"\bSymbolInfoSessionTrade\b", r"\bCopyRates\b", r"\bAccountInfoDouble\b",
        r"\bAccountInfoInteger\b", r"\bOrderCalcMargin\b", r"\bHistoryDealSelect\b",
        r"\bHistorySelectByPosition\b", r"\bTimeCurrent\s*\(", r"\bTimeTradeServer\s*\(",
    ]

    for f in files:
        raw_bytes = f.read_bytes()
        rel = f.relative_to(REPO)
        if b"\r\n" in raw_bytes:
            fail(f"{rel}: contains CRLF line endings")
        text = raw_bytes.decode("utf-8")
        code = strip_comments(text)
        src_blk, src_lyr = block_layer(f)

        # Forbid *.inputs.mqh inside Include/TradingBlocks/
        if src_blk is not None and f.name.endswith(".inputs.mqh"):
            fail(f"{rel}: *.inputs.mqh is forbidden inside TradingBlocks/")

        # Include guard checks for .mqh
        if f.suffix == ".mqh":
            m_ifndef = re.search(r"^\s*#ifndef\s+(\w+)", code, flags=re.M)
            m_define = re.search(r"^\s*#define\s+(\w+)", code, flags=re.M)
            m_endif = re.findall(r"^\s*#endif\b", code, flags=re.M)
            if not m_ifndef or not m_define or m_ifndef.group(1) != m_define.group(1) or len(m_endif) < 1:
                fail(f"{rel}: missing or mismatched #ifndef/#define/#endif guard")
            else:
                g = m_ifndef.group(1)
                if g in guards:
                    fail(f"{rel}: duplicate include guard {g} (also in {guards[g]})")
                guards[g] = rel

        # Include path existence, backslash check & STRICT layer DAG enforcement
        deps = []
        for inc in re.findall(r'#include\s+"([^"]+)"', text):
            if "\\" in inc:
                fail(f"{rel}: backslash in #include \"{inc}\"")
            target = (f.parent / inc).resolve()
            cur = f.parent.resolve()
            ok = True
            for part in inc.split("/"):
                if part == "..":
                    cur = cur.parent
                elif part == ".":
                    continue
                else:
                    if not cur.exists() or part not in os.listdir(cur):
                        ok = False
                        break
                    cur = cur / part
            if not ok or not target.is_file():
                fail(f"{rel}: missing include target \"{inc}\"")
            else:
                deps.append(target)
                if src_blk is not None:
                    dst_blk, dst_lyr = block_layer(target)
                    if dst_blk is not None and dst_blk != src_blk:
                        if dst_lyr >= src_lyr:
                            fail(f"{rel} (L{src_lyr} {src_blk}): forbidden DAG include -> {target.relative_to(REPO)} (L{dst_lyr} {dst_blk})")
        graph[f.resolve()] = deps

        # Forbidden MQL4 / C++ tokens
        for pat, label in mql4_forbidden:
            if re.search(pat, text if "property" in pat else code):
                fail(f"{rel}: forbidden MQL4 token {label}")
        code_no_str = strip_strings(code)
        for pat, label in cpp_forbidden:
            if re.search(pat, code_no_str):
                fail(f"{rel}: forbidden C++-only/MQL5-hazard token {label}")

        # Broker/platform API leaks outside AdapterMQL5.mqh
        if f.name != "AdapterMQL5.mqh":
            for pat in adapter_only_apis:
                if re.search(pat, code):
                    fail(f"{rel}: platform/broker API leak matching {pat}")

        # Leftover placeholders
        if re.search(r"\b(TODO|STUB|UNIMPLEMENTED)\b", text):
            fail(f"{rel}: contains leftover placeholder TODO/STUB/UNIMPLEMENTED")

        # Input trailing comment length <= 63
        for line in text.splitlines():
            if re.match(r"^\s*input\s+(?!group\b)", line) and "//" in line:
                comment = line.split("//", 1)[1].strip()
                if len(comment) > 63:
                    fail(f"{rel}: input comment > 63 chars ({len(comment)}): {comment}")

    # Cycle detection (DFS)
    color = {}
    def dfs(node, stack):
        color[node] = 1
        for d in graph.get(node, []):
            if d not in graph:
                continue
            if color.get(d, 0) == 1:
                cycle = " -> ".join(str(p.relative_to(REPO)) for p in stack + [d])
                fail(f"Include cycle detected: {cycle}")
            elif color.get(d, 0) == 0:
                dfs(d, stack + [d])
        color[node] = 2

    for n in graph:
        if color.get(n, 0) == 0:
            dfs(n, [n])

    if not errors:
        print("[STATIC PASS] Strict layer DAG, no inputs in TradingBlocks, no temp struct ctors, no leaks, zero cycles!")

def mql5_to_cpp(code):
    code = re.sub(r"^\s*#property\b.*$", "", code, flags=re.M)
    code = re.sub(r"^\s*#include\s+<Trade/Trade\.mqh>\s*$", "", code, flags=re.M)
    code = re.sub(r"^\s*input\s+group\b.*$", "", code, flags=re.M)
    code = re.sub(r"^(\s*)input\s+([A-Za-z0-9_]+)\s+", r"\1inline \2 ", code, flags=re.M)
    iface_pat = re.compile(r"\binterface\s+(\w+)\s*\{(.*?)\};", re.S)
    while True:
        m = iface_pat.search(code)
        if not m:
            break
        name, body = m.group(1), m.group(2)
        body = re.sub(
            r"(\b(?:string|int|bool|void|double|ulong)\s+\w+\s*\([^;]*?\))\s*;",
            r"virtual \1 = 0;",
            body,
            flags=re.S,
        )
        rep = f"class {name}\n  {{\npublic:\n   virtual ~{name}() = default;\n{body}\n  }};"
        code = code[:m.start()] + rep + code[m.end():]

    code = re.sub(r"\b(g_entry_blocks\[[^\]]+\])\.", r"\1->", code)
    code = re.sub(r"\b(g_exit_blocks\[[^\]]+\])\.", r"\1->", code)
    code = re.sub(r"\b(block)\.", r"\1->", code)

    code = re.sub(
        r"\b(const\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*&\s*([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]",
        r"\1MqlArray<\2> &\3",
        code,
    )
    code = re.sub(
        r"\b(static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\*\s*([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]\s*;",
        r"\1MqlArray<\2*> \3;",
        code,
    )
    def repl_dyn(m):
        prefix = m.group(1) or ""
        t = m.group(2)
        n = m.group(3)
        if t in ("return", "else", "case", "if"):
            return m.group(0)
        return f"{prefix}MqlArray<{t}> {n};"
    code = re.sub(
        r"^\s*(static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]\s*;",
        repl_dyn,
        code,
        flags=re.M,
    )
    code = re.sub(
        r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(\d+)\s*\]\s*;",
        r"MqlArray<\1> \2(\3);",
        code,
        flags=re.M,
    )
    return code

def flatten_includes(entry_path, seen=None):
    if seen is None:
        seen = set()
    entry_path = entry_path.resolve()
    if entry_path in seen:
        return ""
    seen.add(entry_path)
    text = entry_path.read_text(encoding="utf-8")
    out = []
    for line in text.splitlines():
        m = re.match(r'^\s*#include\s+"([^"]+)"\s*$', line)
        if m:
            target = (entry_path.parent / m.group(1)).resolve()
            out.append(flatten_includes(target, seen))
        else:
            out.append(line)
    return "\n".join(out) + "\n"

def compile_and_run_script(script_rel, expect_substr="failed=0 -> PASS"):
    src_path = REPO / script_rel
    flat = flatten_includes(src_path)
    cpp_body = mql5_to_cpp(flat)
    out_cpp = SCRATCH / (src_path.stem + ".cpp")
    out_bin = SCRATCH / (src_path.stem + ".bin")

    driver = f'#include "{SHIM}"\n{cpp_body}\nint main() {{ OnStart(); return 0; }}\n'
    out_cpp.write_text(driver, encoding="utf-8")

    cmd = ["g++", "-std=c++17", "-Wall", "-Wextra", "-Wno-unused-parameter",
           "-Wno-unused-function", "-Wno-unused-variable", "-Wno-sign-compare",
           "-o", str(out_bin), str(out_cpp)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        fail(f"g++ compile failed for {script_rel}:\n{res.stderr}")
        return
    run = subprocess.run([str(out_bin)], capture_output=True, text=True)
    print(f"--- {script_rel} ---")
    print(run.stdout.strip())
    if run.returncode != 0 or expect_substr not in run.stdout:
        fail(f"Execution failed for {script_rel} (rc={run.returncode})")

def compile_and_run_e2e():
    src_path = REPO / "SHATrade/Main/Main.mq5"
    flat = flatten_includes(src_path)
    cpp_body = mql5_to_cpp(flat)
    out_cpp = SCRATCH / "Main_E2E.cpp"
    out_bin = SCRATCH / "Main_E2E.bin"

    e2e_main = r'''
static void MakeCrossBars(bool bullish, double base_price, datetime end_time) {
    g_env().bars.clear();
    g_env().bars.resize(200);
    std::vector<double> closes(200, base_price);
    if (bullish) {
        for (int i = 0; i < 197; ++i) closes[i] = base_price - (i * 0.00005);
        closes[197] = base_price - 196 * 0.00005;
        closes[198] = base_price + 0.03000;
        closes[199] = base_price + 0.03100;
    } else {
        for (int i = 0; i < 197; ++i) closes[i] = base_price + (i * 0.00005);
        closes[197] = base_price + 196 * 0.00005;
        closes[198] = base_price - 0.03000;
        closes[199] = base_price - 0.03100;
    }
    for (int s = 0; s < 200; ++s) {
        double c = closes[199 - s];
        MqlRates r;
        r.time = end_time - s * 3600;
        r.open = c - 0.00010;
        r.high = c + 0.00050;
        r.low  = c - 0.00050;
        r.close = c;
        g_env().bars[s] = r;
    }
}

int main() {
    int e2e_pass = 0, e2e_fail = 0;
    auto chk = [&](bool c, const char* name) {
        if (c) { e2e_pass++; Print(string("[E2E PASS] ") + name); }
        else   { e2e_fail++; Print(string("[E2E FAIL] ") + name); }
    };

    INP_EntryFastEMA = 5;
    INP_EntrySlowEMA = 12;
    INP_EntryATRPeriod = 5;
    INP_EntryStopATRMult = 1.0;
    INP_EntryTakeATRMult = 2.0;
    INP_ExitAllowReverse = false;
    INP_PMTrailMode = PM_TRAIL_ATR;
    INP_PMBETriggerR = 1.0;
    INP_PMBEBufferPts = 5.0;
    INP_PMTrailATRPeriod = 5;
    INP_PMTrailATRMult = 1.5;
    INP_PMMinMovePoints = 10;
    INP_PMModifyThrottleSec = 5;
    INP_PMMaxBracketRetries = 3;
    INP_PMRearmIntervalSec = 2;
    INP_PMFlattenOnSessionEnd = true;
    INP_RiskPerTradePct = 1.0;
    INP_MinRiskReward = 1.5;
    INP_ExecMaxSpreadPts = 30.0;
    INP_ExecFillPollMs = 0;
    INP_KernelEntryOnNewBarOnly = true;

    g_env().chart_symbol = "EURUSD";
    g_env().chart_tf = PERIOD_H1;
    g_env().equity = 10000.0;
    g_env().balance = 10000.0;
    g_env().margin_free = 10000.0;
    g_env().point = 0.00001;
    g_env().tick_size = 0.00001;
    g_env().tick_value = 1.0;
    g_env().tick_value_loss = 1.0;
    g_env().digits = 5;
    g_env().stop_level_pts = 10000;
    g_env().freeze_level_pts = 0;
    g_env().bid = 1.13000;
    g_env().ask = 1.13010;
    g_env().server_time = 1700000000;
    g_env().account_mode = ACCOUNT_MARGIN_MODE_RETAIL_NETTING;

    MakeCrossBars(true, 1.10000, g_env().server_time);
    chk(OnInit() == INIT_SUCCEEDED, "1. OnInit succeeds");
    chk(Signals_EntryBlockCount() == 1 && Signals_ExitBlockCount() == 2, "1b. Default plugins registered");

    // 1. Bullish cross opens LONG with deferred bracket (huge StopLevel).
    OnTick();
    chk(g_env().positions.size() == 1 && g_env().positions[0].sl == 0.0, "1c. Huge StopLevel deferred SL attach");

    // 1d. Wait while StopLevel still huge: throttled retries must NOT trip HF_ErrorStorm!
    g_env().server_time += 1;
    OnTimer();
    chk(!State_HasHealth((uint)HF_ErrorStorm), "1d. StopLevel wait does NOT trip HF_ErrorStorm");
    Telemetry st_tmr; State_Get(st_tmr);
    chk(st_tmr.ticks_processed == 1, "1e. OnTimer does not double-count ticks_processed");

    // 1f. StopLevel normalizes -> PM re-arms deferred bracket!
    g_env().stop_level_pts = 20;
    g_env().server_time += 5;
    OnTick();
    chk(g_env().positions.size() == 1 && g_env().positions[0].sl > 0.0 && g_env().positions[0].tp > 0.0,
        "1f. PM re-armed deferred SL & TP");

    // 2. BE hop + ATR trail tightens SL upward.
    double prev_sl = g_env().positions[0].sl;
    g_env().bid = 1.16000;
    g_env().ask = 1.16010;
    g_env().server_time += 20;
    OnTick();
    chk(g_env().positions[0].sl > prev_sl, "2. PM tightened SL upward via BE/ATR trail");

    // 3. Transient Market_Snapshot failure with INP_PMFlattenOnSessionEnd=true must NOT liquidate!
    g_env().snapshot_fail = true;
    g_env().server_time += 5;
    OnTick();
    chk(g_env().positions.size() == 1, "3. Snapshot failure does NOT falsely liquidate position");
    g_env().snapshot_fail = false;

    // 4. Opposite cross with INP_ExitAllowReverse=false -> closes LONG and STAYS FLAT!
    g_env().bid = 1.07000;
    g_env().ask = 1.07010;
    g_env().server_time += 3600;
    MakeCrossBars(false, 1.10000, g_env().server_time);
    OnTick();
    chk(g_env().positions.empty(), "4. INP_ExitAllowReverse=false closed LONG and stayed FLAT");
    chk(g_env().last_close_magic == TSB::MagicFor("EMA_CROSS", Kernel_MagicBase()),
        "4b. Adapter_PositionCloseByTicket stamped position magic onto closing deal");

    // 5. Re-open LONG on next bar, then test INP_ExitAllowReverse=true reversal with fresh post-close SL/TP!
    g_env().bid = 1.13000;
    g_env().ask = 1.13010;
    g_env().server_time += 3600;
    MakeCrossBars(true, 1.10000, g_env().server_time);
    OnTick();
    chk(g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_BUY, "5. Re-opened LONG");

    EMACrossConfig rev_cfg;
    rev_cfg.fast_ema = 5; rev_cfg.slow_ema = 12; rev_cfg.atr_period = 5;
    rev_cfg.stop_atr_mult = 1.0; rev_cfg.take_atr_mult = 2.0;
    rev_cfg.allow_reverse = true; rev_cfg.enable_exit = true;
    rev_cfg.owned_magic = TSB::MagicFor("EMA_CROSS", Kernel_MagicBase());
    g_exit_ema.Configure(rev_cfg);

    g_env().bid = 1.07000;
    g_env().ask = 1.07010;
    g_env().server_time += 3600;
    MakeCrossBars(false, 1.10000, g_env().server_time);
    OnTick();
    chk(g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_SELL,
        "5b. Opposite cross with allow_reverse=true reversed to SHORT through Kernel");

    // 6. OnTradeTransaction: manual close (deal.magic=0) owned via opening deal position_id!
    ulong open_pos_id = g_env().positions[0].ticket;
    MockDeal manual_out;
    manual_out.ticket = 99999; manual_out.order = 500; manual_out.position_id = open_pos_id;
    manual_out.symbol = "EURUSD"; manual_out.entry = DEAL_ENTRY_OUT;
    manual_out.profit = 120.0; manual_out.swap = -5.0; manual_out.commission = -7.0; manual_out.fee = -1.0;
    manual_out.magic = 0; // manual close!
    g_env().deals[99999] = manual_out;
    MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD; tx.deal = 99999;
    MqlTradeRequest rq; MqlTradeResult rs;
    OnTradeTransaction(tx, rq, rs);
    Telemetry st; State_Get(st);
    chk(std::fabs(st.cum_pnl - 107.0) < 1e-6, "6. OnTradeTransaction tracks manual close (magic=0) via position_id");

    // 7. AutoTrading OFF keeps Exec_Reconcile healed=true and sets HF_TradeDisabled (NOT HF_Disconnected).
    g_env().connected = 1;
    g_env().trade_allowed = 0;
    g_env().server_time += 10;
    OnTick();
    chk(State_HasHealth((uint)HF_TradeDisabled) && !State_HasHealth((uint)HF_Disconnected) &&
        !State_HasHealth((uint)HF_ReconcileMismatch),
        "7. AutoTrading OFF sets HF_TradeDisabled without breaking reconcile");
    g_env().trade_allowed = 1;
    g_env().server_time += 10;
    OnTick();
    chk(!State_HasHealth((uint)HF_TradeDisabled), "7b. AutoTrading ON clears HF_TradeDisabled");

    // 8. ErrorStorm latch survives State_RecordSuccess(), clears via Kernel_ResetErrorStorm().
    State_AddHealth(HF_ErrorStorm);
    State_RecordSuccess();
    chk(State_HasHealth((uint)HF_ErrorStorm), "8. HF_ErrorStorm stays latched after State_RecordSuccess");
    Kernel_ResetErrorStorm("TEST");
    chk(!State_HasHealth((uint)HF_ErrorStorm), "8b. Kernel_ResetErrorStorm clears HF_ErrorStorm");

    // 9. Wrong-sided SL rejected immediately by Exec_PlaceEntry without opening unprotected trade.
    size_t pos_before = g_env().positions.size();
    ExecPolicy pol;
    ExecRequest bad_req;
    bad_req.sig.symbol = "EURUSD"; bad_req.sig.side = ES_Long; bad_req.sig.order_type = ORDER_TYPE_BUY;
    bad_req.lots = 0.10; bad_req.sl = g_env().bid + 0.00500; bad_req.tp = g_env().bid + 0.01000;
    ExecReport bad_rep = Exec_PlaceEntry(pol, bad_req);
    chk(bad_rep.ret.code == RC_SKIPPED && bad_rep.ret.msg == "BRACKET_WRONG_SIDE" &&
        g_env().positions.size() == pos_before,
        "9. Wrong-sided SL rejected immediately without opening unprotected position");

    // 10. Multi-chart magic isolation: other chart's position (900100) untouched by Kill on 900000.
    MockPos other_ea;
    other_ea.ticket = 888888; other_ea.symbol = "EURUSD"; other_ea.magic = TSB::MagicFor("EMA_CROSS", 900100);
    g_env().positions.push_back(other_ea);
    Kernel_TriggerKill("E2E_KILL");
    chk(State_IsKillActive(), "10. Kernel_TriggerKill sets kill active");
    chk(g_env().positions.size() == 1 && g_env().positions[0].ticket == 888888,
        "10b. Kill flattens own magic (900000) and leaves other chart (900100) untouched");
    Kernel_ClearKill("E2E_CLEAR");
    chk(!State_IsKillActive(), "10c. Kernel_ClearKill clears kill active");

    // 11. NETTING safety: allow_hedging_symbol=true on NETTING still blocks opposite exposure.
    g_kernel_cfg.portfolio_allow_hedging = true;
    MqlArray<PositionInfo> net_ex; ArrayResize(net_ex, 1); net_ex[0].symbol = "EURUSD"; net_ex[0].is_long = false;
    MqlArray<OrderInfo> net_pd;
    MqlArray<OrderIntent> net_in; ArrayResize(net_in, 1);
    net_in[0].sig.symbol = "EURUSD"; net_in[0].sig.side = ES_Long; net_in[0].sig.strength_0_100 = 90;
    net_in[0].sizing.ret = RetOk("OK"); net_in[0].sizing.lots = 0.1;
    PortfolioState nps; nps.open_positions = 1; nps.max_concurrent = 3; nps.max_per_symbol = 3;
    nps.allow_hedging_symbol = (g_kernel_cfg.portfolio_allow_hedging && g_env().account_mode == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
    MqlArray<OrderIntent> net_ap;
    chk(Portfolio_SelectIntents(net_in, nps, net_ex, net_pd, net_ap) == 0,
        "11. NETTING mode ignores allow_hedging_symbol=true");

    OnDeinit(0);

    PrintFormat("Main_E2E SUMMARY: passed=%d failed=%d -> %s",
                e2e_pass, e2e_fail, (e2e_fail == 0 ? "PASS" : "FAIL"));
    return e2e_fail == 0 ? 0 : 1;
}
'''
    driver = f'#include "{SHIM}"\n{cpp_body}\n{e2e_main}\n'
    out_cpp.write_text(driver, encoding="utf-8")

    cmd = ["g++", "-std=c++17", "-Wall", "-Wextra", "-Wno-unused-parameter",
           "-Wno-unused-function", "-Wno-unused-variable", "-Wno-sign-compare",
           "-o", str(out_bin), str(out_cpp)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        fail(f"g++ compile failed for Main.mq5 E2E:\n{res.stderr}")
        return
    run = subprocess.run([str(out_bin)], capture_output=True, text=True)
    print("--- Main.mq5 E2E Simulation ---")
    print(run.stdout.strip())
    if run.returncode != 0 or "failed=0 -> PASS" not in run.stdout:
        fail(f"Main.mq5 E2E failed (rc={run.returncode})")

def main():
    files = gather_files()
    static_checks(files)
    compile_and_run_script("SHATrade/Scripts/Test_Adapter_SymbolInfo.mq5")
    compile_and_run_script("SHATrade/Scripts/Test_Portfolio_TieBreak.mq5")
    compile_and_run_script("SHATrade/Scripts/Test_PM_Trailing.mq5")
    compile_and_run_script("SHATrade/Scripts/Test_Reconcile.mq5")
    compile_and_run_e2e()

    if errors:
        print(f"\nOVERALL: FAILED ({len(errors)} error(s))")
        sys.exit(1)
    print("\nOVERALL: ALL STATIC CHECKS, TEST SCRIPTS, AND E2E SIMULATION PASSED!")

if __name__ == "__main__":
    main()
