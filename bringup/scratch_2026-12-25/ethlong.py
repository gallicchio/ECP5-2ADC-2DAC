"""Frames from the board to this PC over the real cable, addressed to this PC alone; every one counted."""
import sys,time,socket,struct,zlib,threading,re,subprocess; sys.path.insert(0,'gateware/bringup/host')
from ecp5bu import Board
IF='enp1s0f0np0'
mac=bytes.fromhex(open('/sys/class/net/%s/address'%IF).read().strip().replace(':',''))
ip=[int(x) for x in re.search(r'inet ([\d.]+)',subprocess.check_output(['ip','-4','addr','show',IF],text=True)).group(1).split('.')]
def unicast(f):
    f=bytearray(f[:-4]); f[0:6]=mac; f[30:34]=bytes(ip); f[24:26]=b'\0\0'
    s=sum(struct.unpack('>10H',f[14:34])); s=(s&0xffff)+(s>>16); s=(s&0xffff)+(s>>16); f[24:26]=struct.pack('>H',~s&0xffff)
    return bytes(f)+struct.pack('<I',zlib.crc32(f)&0xffffffff)
def nic():
    o={}
    for k in ('rx_crc_errors','rx_errors','rx_dropped'):
        o[k]=int(open('/sys/class/net/%s/statistics/%s'%(IF,k)).read())
    return o
sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,48<<20); sock.bind((''.join(''),50007)); sock.settimeout(.5)
n=0; wrong=0; stop=False; want=None
def rx():
    global n,wrong
    while not stop:
        try: d=sock.recv(2048)
        except socket.timeout: continue
        if d==want: n+=1
        elif d[:4]==b'ECP5': wrong+=1
with Board() as b:
    n0=nic(); th=threading.Thread(target=rx); th.start(); tot=0; bits=0
    for plen,count,gap,reps in ((18,65535,1200,2),(1472,65535,1200,5)):
        f=unicast(b.eth_frame(payload_len=plen,seq=7)); want=f[42:42+plen]; n=wrong=0
        b.eth_load(f); t=time.time()
        for r in range(reps): b.eth_send(count,gap)
        dt=time.time()-t; time.sleep(1.2)
        print('board -> PC: %d-byte frames: sent %d, received byte for byte right %d, wrong %d, missing %d; %.1f s, %.0f Mbit/s of frames'%(len(f),count*reps,n,wrong,count*reps-n-wrong,dt,count*reps*len(f)*8/dt/1e6),flush=True)
    stop=True; th.join(); n1=nic(); print('PC network port error counters rose by',{k:n1[k]-n0[k] for k in n0}); print('board: bad frames received meanwhile',b.eth_counts())
    print('link after',b.phy_status()['link'],b.phy_status()['speed'])
    # ADC B: what moves it?
    for d in (1,2):
        o=3-d; b.dac(o,'dc',code=8192); row=[]
        for c in (2048,5120,8192,11264,14336):
            b.dac(d,'dc',code=c); time.sleep(.15); _,A,B,_=b.capture(4096); row.append((c,round(float(A.mean()),1),round(float(B.mean()),1)))
        print('DAC',d,'code, ADC A mean, ADC B mean:',row); b.dac(d,'dc',code=8192)
    for fr in (1e4,1e6):
        import numpy as np
        b.dac(1,'sine',freq=fr); time.sleep(.2); _,A,B,_=b.capture(8192); print('DAC 1 sine %g Hz: std A %.1f, B %.1f, correlation %.3f'%(fr,A.std(),B.std(),np.corrcoef(A,B)[0,1]))
    b.dac(1,'dc',code=8192)
