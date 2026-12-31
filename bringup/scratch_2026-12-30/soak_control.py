"""Does the soak's SDRAM test count and see faults?  (bringup/soak.py logs "words": 0 for a whole array: 2 x 2^24 wraps to 0 in the board's 25 bits,
and a test that never ran would read 0 as well.)  Run after the 11 h soak, on the design in the flash, before anything else touched the board.
    python3 bringup/scratch_2026-12-30/soak_control.py          # claim ECP5-2ADC-2DAC@A first; about 40 s"""
import json, os, sys, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '../../gateware/bringup/host'))
from ecp5bu import Board
N = 1 << 24; R = dict(at=time.strftime('%Y-%m-%d %H:%M:%S'), tests=[])
def t(b, **k):
    r = b.sdram_test(**k); r['seconds'] = round(r['seconds'], 2); R['tests'].append(r); print(r, flush=True); return r
with Board() as b:
    R['version'] = b.ident()['version']; R['errors_by_latency_4096_words'] = s = b.sdram_scan(); print(s, flush=True)
    good = [l for l, e in s.items() if e == 0]; lat = good[len(good) // 2]
    whole = t(b, words=N, pattern=0, rdlat=lat); short = t(b, words=N - 1, pattern=0, rdlat=lat); wrong = t(b, words=N, pattern=0, rdlat=1)
    small = [t(b, words=1 << 16, pattern=p, rdlat=1) for p in range(7)]
    again = t(b, words=N, pattern=1, rdlat=lat)
R['ok'] = whole['errors'] == short['errors'] == again['errors'] == 0 and whole['words_done'] == 0 and short['words_done'] == 2 * (N - 1) and wrong['errors'] > 0
json.dump(R, open(os.path.join(H, 'soak_control.json'), 'w'), indent=1); print('PASS' if R['ok'] else 'FAIL'); sys.exit(0 if R['ok'] else 1)
