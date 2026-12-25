import sys,time,numpy as np; sys.path.insert(0,'gateware/bringup/host')
from ecp5bu import Board
C=np.arange(256,16384,512); 
with Board() as b:
    for rep in range(2):
        order=np.random.permutation(len(C)); A=np.zeros(len(C)); B=np.zeros(len(C))
        for i in order:
            b.dac(1,'dc',code=int(C[i])); b.dac(2,'dc',code=int(C[i])); time.sleep(.03); _,a,bb,_=b.capture(4096); A[i]=a.mean(); B[i]=bb.mean()
        for n,y in (('ADC A',A),('ADC B',B)):
            m=abs(C-8192)<=4096; p=np.polyfit(C[m],y[m],1); r=y-np.polyval(p,C); ok=(y>5)&(y<4090); q=np.polyfit(C[ok],y[ok],1); rr=y[ok]-np.polyval(q,C[ok])
            print(rep,n,'slope x4 %.4f'%(4*q[0]),'line over the whole range: worst %.2f codes at DAC %d'%(abs(rr).max(),C[ok][abs(rr).argmax()]),'| fit to the middle half, at +-0.75: %.1f %.1f'%(np.interp(2048,C,r),np.interp(14336,C,r)),'| ends read %.0f %.0f'%(y[0],y[-1]))
    b.dac(1,'dc',code=2048); b.dac(2,'dc',code=14336); t0=time.time(); h=[]
    while time.time()-t0<12: 
        _,a,bb,_=b.capture(4096); h.append((a.mean(),bb.mean())); time.sleep(.2)
    h=np.array(h); print('held 12 s at -0.75 (A) and +0.75 (B): A first %.2f last %.2f, B first %.2f last %.2f, worst change %.2f'%(h[0,0],h[-1,0],h[0,1],h[-1,1],np.ptp(h,axis=0).max()))
    for d in (1,2): b.dac(d,'dc',code=8192)
