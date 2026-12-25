import sys,time,numpy as np; sys.path.insert(0,'gateware/bringup/host')
from ecp5bu import Board
with Board() as b:
    for ca,cb in ((8192,8192),(2048,14336),(8192,8192),(14336,2048),(2048,2048)):
        b.dac(1,'dc',code=ca); b.dac(2,'dc',code=cb); t0=time.time(); h=[]
        while time.time()-t0<15: 
            _,a,bb,_=b.capture(4096); h.append((time.time()-t0,a.mean(),bb.mean())); time.sleep(.1)
        h=np.array(h); g=lambda t: h[abs(h[:,0]-t).argmin(),1:].round(1).tolist()
        print('DAC1 %5d DAC2 %5d: [A,B] at 0.1, 1, 3, 7, 15 s:'%(ca,cb),[g(t) for t in (0,1,3,7,15)],flush=True)
    for d in (1,2): b.dac(d,'dc',code=8192)
