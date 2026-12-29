import numpy as np, pandas as pd, math
from pathlib import Path
B=Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
OUT=Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch/candle_stats_n8_12.csv")
SYMS=["GCE","SIE","CLE","NGE","CPE","PLE","ZSE","ZCE"]; TFS=["M1","M5","M15","M30","H1","H4","D1"]
def wilson(k,n):
    if n==0: return (0,0)
    z=1.96;p=k/n;d=1+z*z/n;c=p+z*z/(2*n);m=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))
    return ((c-m)/d,(c+m)/d)
rows=[]
for s in SYMS:
    for tf in TFS:
        df=pd.read_csv(B/s/f"{tf}.csv",usecols=["time","open","close"])
        if s=="CLE": df=df[df.time>="2020-05-01"]
        o=df.open.values;c=df.close.values
        col=np.sign(c-o).astype(np.int8)  # +1 white, -1 black, 0 doji
        n=len(col)
        rl=np.zeros(n,dtype=np.int32)  # run length of same non-doji color ending at i
        for i in range(n):
            if col[i]!=0: rl[i]=rl[i-1]+1 if i>0 and col[i-1]==col[i] else 1
        for N in range(8,13):
            for mode in ("atleast","exact"):
                for cc,name in ((1,"white"),(-1,"black")):
                    m=(col==cc)&((rl>=N) if mode=="atleast" else (rl==N))
                    idx=np.nonzero(m)[0]
                    for H in (1,2,3):
                        v=idx[idx+H<n]
                        if len(v)==0: continue
                        # all next H candles opposite color
                        ok=np.ones(len(v),bool)
                        for j in range(1,H+1): ok&=(col[v+j]==-cc)
                        k=int(ok.sum());nn=len(v);lo,hi=wilson(k,nn)
                        rows.append((s,tf,N,mode,name,H,nn,k,k/nn,lo,hi))
pd.DataFrame(rows,columns="symbol tf streak mode color next_h samples hits prob ci_lo ci_hi".split()).to_csv(OUT,index=False)
print(len(rows))
