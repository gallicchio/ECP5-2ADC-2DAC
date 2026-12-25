import sys,time,json,numpy as np; sys.path.insert(0,'gateware/bringup/host')
from ecp5bu import Board
C=[1024,2048,3584,5120,6656,8192,9728,11264,12800,14336,15360]
with Board() as b:
    A=np.zeros((len(C),len(C))); B=A.copy()
    for i,ca in enumerate(C):
        for j,cb in enumerate(C):
            b.dac(1,'dc',code=ca); b.dac(2,'dc',code=cb); time.sleep(.12); _,a,bb,_=b.capture(4096); A[i,j]=a.mean(); B[i,j]=bb.mean()
    x=(np.array(C)-8192)
    # ideal line: from the diagonal (both together), as this morning
    pa=np.polyfit(x,np.diag(A),1); pb=np.polyfit(x,np.diag(B),1)
    np.set_printoptions(linewidth=170,suppress=True,precision=1)
    print('codes',C); print('ADC B error (codes) from its line; rows DAC 1 (the other channel), columns DAC 2 (its own)'); print(B-np.polyval(pb,x)[None,:])
    print('ADC A error; rows DAC 2 (the other), columns DAC 1 (its own)'); print((A-np.polyval(pa,x)[:,None]).T)
    np.savez('bringup/scratch_2026-12-25/grid.npz',C=C,A=A,B=B)
    # how fast: step the OTHER channel and watch
    b.dac(2,'dc',code=2048); b.dac(1,'dc',code=2048); time.sleep(2); t0=time.time(); b.dac(1,'dc',code=8192); o=[]
    while time.time()-t0<3: t=time.time()-t0; o.append((round(t,3),round(float(b.capture(1024)[2].mean()),1)))
    print('ADC B at 2048 after DAC 1 goes 2048 -> mid:',o[:8],'...',o[-1])
    for d in (1,2): b.dac(d,'dc',code=8192)
