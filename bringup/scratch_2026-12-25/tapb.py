import sys,time; sys.path[:0]=['bringup','gateware/bringup/host']; import bench
from ecp5bu import Board
s=bench.Bench().scope
for q in ('SWITch','COUPling','IMPedance','PROBe','SCALe','OFFSet','BWLimit'):
    try: print('CH4',q,s.q(':CHANnel4:%s?'%q).strip(),end='; ')
    except Exception as e: print(q,repr(e)[:80],end='; ')
print()
try: print('timebase',s.q(':TIMebase:SCALe?').strip(),'trigger',s.q(':TRIGger:STATus?').strip())
except Exception as e: print(repr(e)[:80])
with Board() as b:
    for c in (8192,2048,14336,8192):
        b.dac(2,'dc',code=c); time.sleep(1.0); _,A,B,_=b.capture(4096); print('DAC 2 code %5d: ADC B %.1f, CH4 mean %s, max %s, min %s'%(c,B.mean(),s.pava('MEAN',4),s.pava('MAX',4),s.pava('MIN',4)))
