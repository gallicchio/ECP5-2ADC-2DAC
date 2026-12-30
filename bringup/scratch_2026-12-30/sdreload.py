#!/usr/bin/env python3
"""Is the first SDRAM word ever wrong after a reload from the flash, the power staying on?  (After 1 of 20 cold boots it was: want 0000 got ffff.)

    python3 bringup/scratch_2026-12-30/sdreload.py --out FILE.json     # claim ECP5-2ADC-2DAC@A first; about 3 minutes; nothing is written to the flash

A trial: 65,536 words of FFFF; openFPGALoader -c ft2232 -r; then the same first test as in the cold boot that failed (pattern 5, 0000).  A first word that was
not written reads ffff."""
import argparse, json, os, subprocess, sys, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '..', '..', 'gateware', 'bringup', 'host')); import ecp5bu
PORT = '/dev/serial/by-path/pci-0000:12:00.0-usb-0:6.3.2:1.1-port0'
ap = argparse.ArgumentParser(); ap.add_argument('--out', required=True); ap.add_argument('--seconds', type=float, default=170); a = ap.parse_args()
T = []; t0 = time.monotonic()
while time.monotonic() - t0 < a.seconds:
    b = ecp5bu.Board(port=PORT); full = b.sdram_test(65536, pattern=4, rdlat=5)['errors']; b.wr('SCRATCH', 0x5A5A1234); b.close()
    r = subprocess.run(['openFPGALoader', '-c', 'ft2232', '-r'], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr
    t = time.monotonic(); b = None
    while b is None:
        try: b = ecp5bu.Board(port=PORT); new = b.rd('SCRATCH') != 0x5A5A1234
        except Exception:
            b = None; time.sleep(0.1)
            if time.monotonic() - t > 15: raise
    first = b.sdram_test(65536, pattern=5, rdlat=5); again = b.sdram_test(65536, pattern=5, rdlat=5)['errors']; b.close()
    T.append(dict(before=full, loaded_anew=new, after_s=round(time.monotonic() - t, 2), first=first, again=again))
    if first['errors'] or again or full or not new: print(time.strftime('%H:%M:%S'), json.dumps(T[-1]), flush=True)
S = dict(reloads=len(T), loaded_anew=sum(x['loaded_anew'] for x in T), first_test_wrong=sum(x['first']['errors'] > 0 for x in T), second_test_wrong=sum(x['again'] > 0 for x in T))
print(json.dumps(S)); json.dump({'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'summary': S, 'trials': T}, open(a.out, 'w'))
