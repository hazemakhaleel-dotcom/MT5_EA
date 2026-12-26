# SHATrade Contributor & Agent Rules

- **Keep `SHATrade_Guide.md` in sync in the same PR:** whenever you add, rename, or remove a Core block, Strategy, Broker block, MT5 input group, or `.set` preset—or change the runtime cycle, safety gates, or recovery steps—update `SHATrade_Guide.md`. Keep it plain English, concise, and diagram-driven (no raw API signatures).
- **Keep technical docs aligned:** update `SHATrade_Architecture.md`, `SHATrade_Interfaces.md`, `SHATrade_FolderStructure.md`, and `README.md` whenever block contracts, layouts, or user-facing counts change.
- **Preserve the Two-Bucket boundary:** never add MT5 APIs, native MT5 types/enums, `File*`/`Folder*` I/O, `input` declarations, or AMP broker logic inside `SHATrade/Core/` or `SHATrade/Strategies/`.
- **Keep MT5 comments compact & LF endings everywhere:** use LF line endings (no CRLF) and keep non-group `input` inline comments `<= 63` characters.
- **Verify locally before committing or merging:** run `python3 tests/run_e2e_backtest.py` (enforces DAG, Bucket 1 portability, preset parity, `SHATrade_Guide.md` sync, 6 unit scripts, E2E stress tests, and 11 backtests).
- **Recompile when touching MQL5:** if any file under `SHATrade/` changes, verify all 7 `.mq5` targets compile cleanly in MetaEditor64 (`0 errors, 0 warnings`).
