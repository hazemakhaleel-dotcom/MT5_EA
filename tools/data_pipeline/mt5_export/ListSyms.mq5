#property script_show_inputs
void OnStart(){
  int h=FileOpen("syms_list.txt",FILE_WRITE|FILE_TXT|FILE_ANSI);
  int n=SymbolsTotal(false);
  FileWriteString(h,"total="+IntegerToString(n)+" conn="+IntegerToString((int)TerminalInfoInteger(TERMINAL_CONNECTED))+"\n");
  for(int i=0;i<n;i++){string s=SymbolName(i,false);
    FileWriteString(h,s+"|"+SymbolInfoString(s,SYMBOL_DESCRIPTION)+"|"+SymbolInfoString(s,SYMBOL_PATH)+"\n");}
  FileClose(h);
}
