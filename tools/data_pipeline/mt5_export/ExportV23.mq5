bool IsMonthCode(ushort mc) {
  return (mc == 'F' || mc == 'G' || mc == 'H' || mc == 'J' ||
          mc == 'K' || mc == 'M' || mc == 'N' || mc == 'Q' ||
          mc == 'U' || mc == 'V' || mc == 'X' || mc == 'Z');
}

int MonthNum(string ml) {
  if (ml == "F") return 1;
  if (ml == "G") return 2;
  if (ml == "H") return 3;
  if (ml == "J") return 4;
  if (ml == "K") return 5;
  if (ml == "M") return 6;
  if (ml == "N") return 7;
  if (ml == "Q") return 8;
  if (ml == "U") return 9;
  if (ml == "V") return 10;
  if (ml == "X") return 11;
  if (ml == "Z") return 12;
  return 0;
}

bool MatchContract(string s, string root, int min_yr, int max_yr) {
  int rl = StringLen(root);
  int sl = StringLen(s);
  if (sl != rl + 2 && sl != rl + 3) return false;
  if (StringFind(s, root) != 0) return false;
  ushort mc = StringGetCharacter(s, rl);
  if (!IsMonthCode(mc)) return false;
  for (int i = rl + 1; i < sl; i++) {
    ushort ch = StringGetCharacter(s, i);
    if (ch < '0' || ch > '9') return false;
  }
  string ystr = StringSubstr(s, rl + 1);
  int yy = (int)StringToInteger(ystr);
  int yr = (StringLen(ystr) == 2) ? (2000 + yy) : (2010 + yy);
  if (yr < min_yr || yr > max_yr) return false;
  return true;
}

void ExportContract(string root, string s) {
  string path = "export\\" + root + "\\" + s + "_M1.csv";
  if (FileIsExist(path)) {
    int chk = FileOpen(path, FILE_READ|FILE_BIN);
    if (chk != INVALID_HANDLE) {
      ulong sz = FileSize(chk);
      FileClose(chk);
      if (sz > 10000) {
        Print("SKIP ", s, " sz=", sz);
        return;
      }
    }
  }
  if (!SymbolSelect(s, true)) {
    Print("SELECT_FAIL ", s);
    return;
  }
  int rl = StringLen(root);
  string code = StringSubstr(s, rl);
  string ml = StringSubstr(code, 0, 1);
  int yy = (int)StringToInteger(StringSubstr(code, 1));
  int yr = (StringLen(code) == 2) ? (2010 + yy) : (2000 + yy);
  int mo = MonthNum(ml);
  if (mo == 0) return;

  MqlDateTime dt;
  ZeroMemory(dt);
  dt.year = yr;
  dt.mon = mo;
  dt.day = 20;
  datetime now = TimeCurrent();
  datetime t0 = StructToTime(dt) - 86400 * 300;
  if (t0 < D'2016.01.01') t0 = D'2016.01.01';
  datetime tend = StructToTime(dt) + 86400 * 15;
  if (tend > now) tend = now;
  if (t0 >= tend) {
    Print("FUTURE_SKIP ", s);
    return;
  }

  int digits = (int)SymbolInfoInteger(s, SYMBOL_DIGITS);
  int dec = MathMax(digits, 6);

  int h = FileOpen(path, FILE_WRITE|FILE_TXT|FILE_ANSI);
  if (h == INVALID_HANDLE) {
    Print("OPEN_FAIL ", path);
    return;
  }
  FileWriteString(h, "time,open,high,low,close,tick_volume,real_volume,spread\n");

  long total = 0;
  datetime chunk = 86400 * 120;
  datetime last_written = 0;
  string buf = "";
  int bcnt = 0;

  for (datetime a = t0; a < tend; a += chunk) {
    datetime b = a + chunk - 60;
    if (b > tend) b = tend;
    MqlRates r[];
    int got = -1;
    for (int k = 0; k < 3; k++) {
      got = CopyRates(s, PERIOD_M1, a, b, r);
      if (got >= 0) break;
      Sleep(150);
    }
    if (got <= 0) continue;
    for (int i = 0; i < got; i++) {
      if (r[i].time <= last_written) continue;
      last_written = r[i].time;
      buf += TimeToString(r[i].time, TIME_DATE|TIME_SECONDS) + ","
          + DoubleToString(r[i].open, dec) + ","
          + DoubleToString(r[i].high, dec) + ","
          + DoubleToString(r[i].low, dec) + ","
          + DoubleToString(r[i].close, dec) + ","
          + IntegerToString(r[i].tick_volume) + ","
          + IntegerToString(r[i].real_volume) + ","
          + IntegerToString(r[i].spread) + "\n";
      bcnt++;
      total++;
      if (bcnt >= 1000) {
        FileWriteString(h, buf);
        buf = "";
        bcnt = 0;
      }
    }
  }
  if (bcnt > 0) FileWriteString(h, buf);
  FileClose(h);
  Print("EXPORTED ", s, " bars=", total, " dec=", dec);
  if (yr < 2026) SymbolSelect(s, false);
}

void OnStart() {
  uint start_ms = GetTickCount();
  string roots[] = {"M6E", "M6A", "ZLE", "ZWA", "ZME", "MGC", "XC", "XB", "XW"};
  int min_yrs[]  = { 2016,  2016,  2016,  2016,  2016,  2016,  2021, 2021, 2021};
  int max_yr = 2027;
  int ntot = SymbolsTotal(false);
  int prog_h = FileOpen("export_v23_progress.txt", FILE_WRITE|FILE_TXT|FILE_ANSI);
  for (int ri = 0; ri < ArraySize(roots); ri++) {
    string root = roots[ri];
    int cnt = 0;
    for (int i = 0; i < ntot; i++) {
      string s = SymbolName(i, false);
      if (MatchContract(s, root, min_yrs[ri], max_yr)) {
        ExportContract(root, s);
        cnt++;
      }
    }
    string msg = "ROOT_DONE " + root + " contracts=" + IntegerToString(cnt) + " elapsed_s=" + IntegerToString((int)((GetTickCount() - start_ms)/1000)) + "\n";
    Print(msg);
    if (prog_h != INVALID_HANDLE) {
      FileWriteString(prog_h, msg);
      FileFlush(prog_h);
    }
  }
  if (prog_h != INVALID_HANDLE) FileClose(prog_h);
  int d = FileOpen("export_v23_done.txt", FILE_WRITE|FILE_TXT|FILE_ANSI);
  if (d != INVALID_HANDLE) {
    FileWriteString(d, "done elapsed_s=" + IntegerToString((int)((GetTickCount() - start_ms)/1000)) + "\n");
    FileClose(d);
  }
}
