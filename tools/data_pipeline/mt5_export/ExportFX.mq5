void ExportSym(string root,string s){
  if(!SymbolSelect(s,true)) return;
  datetime now=TimeCurrent();
  string code=StringSubstr(s,3); string ml=StringSubstr(code,0,1); int yy=(int)StringToInteger(StringSubstr(code,1));
  int yr=(yy<10)?2010+yy:2000+yy; int mo=(ml=="H")?3:(ml=="M")?6:(ml=="U")?9:12;
  MqlDateTime dt; ZeroMemory(dt); dt.year=yr; dt.mon=mo; dt.day=15;
  datetime t0=StructToTime(dt)-86400*480; if(t0<D'2016.07.01') t0=D'2016.07.01';
  datetime tend=StructToTime(dt)+86400*20; if(tend>now) tend=now;
  if(FileIsExist("export\\"+root+"\\"+s+"_M1.csv")) {Print("SKIP ",s); return;}
  string path="export\\"+root+"\\"+s+"_M1.csv";
  int h=FileOpen(path,FILE_WRITE|FILE_TXT|FILE_ANSI);
  if(h==INVALID_HANDLE){Print("open fail ",path);return;}
  FileWriteString(h,"time,open,high,low,close,tick_volume,real_volume,spread\n");
  long total=0;
  for(datetime a=t0;a<tend;a+=86400*30){
    MqlRates r[]; int got=-1;
    for(int k=0;k<4;k++){ got=CopyRates(s,PERIOD_M1,a,MathMin(a+86400*30-60,tend),r); if(got>=0) break; Sleep(200);}
    if(got<=0) continue;
    for(int i=0;i<got;i++){
      FileWriteString(h,TimeToString(r[i].time,TIME_DATE|TIME_SECONDS)+","+DoubleToString(r[i].open,6)+","+DoubleToString(r[i].high,6)+","+DoubleToString(r[i].low,6)+","+DoubleToString(r[i].close,6)+","+IntegerToString(r[i].tick_volume)+","+IntegerToString(r[i].real_volume)+","+IntegerToString(r[i].spread)+"\n");
      total++;}
  }
  FileClose(h); Print("EXPORTED ",s," bars=",total);
}
void OnStart(){
  int n=SymbolsTotal(false);
  for(int i=0;i<n;i++){string s=SymbolName(i,false);
    if(StringLen(s)>6) continue;
    if(StringFind(s,"EEU")==0) ExportSym("EEU",s);
    else if(StringFind(s,"EJY")==0) ExportSym("EJY",s);
  }
  int d=FileOpen("export_done.txt",FILE_WRITE|FILE_TXT|FILE_ANSI); FileWriteString(d,"done"); FileClose(d);
}
