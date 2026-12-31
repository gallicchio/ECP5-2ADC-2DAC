#!/usr/bin/env python3
"""What does one open row do to the SDRAM tester's next test?  Is it the fault of REVB 45 (only word 0 wrong, holding its old value)?

    python3 bringup/scratch_2026-12-30/sdopen.py --sim               # a fake board
    python3 bringup/scratch_2026-12-30/sdopen.py --out FILE.json     # claim ECP5-2ADC-2DAC@A first; about a minute; registers only

The tester (rtl/sdram_test.v) opens a row for every word and closes it with the word's auto-precharge.  An abort takes effect only in a waiting cycle, so
about every second one falls between ACTIVATE and WRITE and leaves the row open, in bank 0 while the address is below 4 M.  A trial: 1024 words of the old
pattern; a long write of the same pattern, aborted (or, as the control, a short one that ends by itself); a pause; then the first test with the other pattern.
The clock is inverted (polarity 1, the right one) all the time."""
import argparse, collections, json, os, random, sys, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '..', '..', 'gateware', 'bringup', 'host'))
PORT = '/dev/serial/by-path/pci-0000:12:00.0-usb-0:6.3.2:1.1-port0'; CTRL = lambda pat, bits: (pat << 4) | (5 << 8) | (1 << 12) | bits


class Fake:
    def __init__(s): s.word0, s.open = 0xFFFF, False
    def wr(s, r, v):
        if r == 'SDRAM_CTRL' and v & 2: s.open = random.random() < 0.45
    def rd(s, r): return 5
    def wait(s, t): pass
    def sdram_test(s, n, pattern, rdlat, pol):
        want = 0xFFFF if pattern == 4 else 0; got = s.word0 if s.open else want; s.word0, s.open = got, False
        r = {'errors': int(got != want)}
        if r['errors']: r.update(first_addr=0, first_expected=want, first_got=got)
        return r
    def ident(s): return {'version': 'fake'}
    def close(s): pass


ap = argparse.ArgumentParser(); ap.add_argument('--sim', action='store_true'); ap.add_argument('--out'); ap.add_argument('--seconds', type=float, default=55); a = ap.parse_args()
if a.sim: b = Fake()
else: import ecp5bu; b = ecp5bu.Board(port=PORT)
print(time.strftime('%H:%M:%S'), b.ident()['version']); T = []; t0 = time.monotonic()
while len(T) < 400 if a.sim else time.monotonic() - t0 < a.seconds:
    k = len(T); old, new = ((4, 5), (5, 4))[k // 2 % 2]; abort = bool(k % 2)
    clean = b.sdram_test(1024, pattern=old, rdlat=5, pol=1)['errors'] or b.sdram_test(1024, pattern=old, rdlat=5, pol=1)['errors']   # the second heals and shows it
    if abort:
        b.wr('SDRAM_LEN', 1 << 24); b.wr('SDRAM_CTRL', CTRL(old, 1)); b.wait(random.uniform(0.005, 0.05)); b.wr('SDRAM_CTRL', CTRL(old, 2)); b.wait(0.002); b.wr('SDRAM_CTRL', CTRL(old, 0))
        busy = not a.sim and bool(b.rd('SDRAM_STAT') & 2)
    else: busy = False
    b.wait(0.02); r = b.sdram_test(1024, pattern=new, rdlat=5, pol=1)
    T.append(dict(abort=abort, old=old, new=new, before=clean, still_busy=busy, errors=r['errors'], addr=r.get('first_addr'), want=r.get('first_expected'), got=r.get('first_got')))
b.close(); S = []
for ab in (False, True):
    t = [x for x in T if x['abort'] == ab]; bad = [x for x in t if x['errors']]
    S.append(dict(aborted_before=ab, tests=len(t), wrong=len(bad), before_wrong=sum(x['before'] > 0 for x in t), still_busy=sum(x['still_busy'] for x in t),
                  kinds=dict(collections.Counter(f"{x['errors']} wrong, first at {x['addr']}: want {x['want']:04x} got {x['got']:04x}" for x in bad).most_common(6))))
    print(json.dumps(S[-1]))
if a.out: json.dump({'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'summary': S, 'trials': T}, open(a.out, 'w'))
