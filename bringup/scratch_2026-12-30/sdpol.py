#!/usr/bin/env python3
"""Why was word 0 of the SDRAM wrong in 1 of 13 cold boots?  Suspect: until the first test the bring-up gateware clocks the SDRAM with polarity 0
(top.v: sd_pol = 0), marginal by REVB 19; a refresh misread as ACTIVATE leaves a row open, and the next first write goes into that row.

    python3 bringup/scratch_2026-12-30/sdpol.py --out FILE.json      # claim ECP5-2ADC-2DAC@A first; about a minute; registers only, nothing loaded
    python3 bringup/scratch_2026-12-30/sdpol.py --sim                # a fake board with the suspected fault

A trial: idle for a while with polarity 0 or 1 (refreshes only), then a test with polarity 1.  Patterns 4 (FFFF) and 5 (0000) in turn, so a word that was
not written shows the other pattern.  The two polarities are interleaved; the refreshes seen while idle are 50 MHz / 300 = 167 a millisecond."""
import argparse, collections, json, os, random, sys, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, '..', '..', 'gateware', 'bringup', 'host'))
PORT = '/dev/serial/by-path/pci-0000:12:00.0-usb-0:6.3.2:1.1-port0'; WORDS = 1024


class Fake:
    def __init__(s): s.pol, s.word0, s.t, s.open = 0, 0xFFFF, 0.0, False
    def wr(s, r, v): s.pol = v >> 12 & 1
    def wait(s, t): s.t += t; s.open = s.pol == 0 and random.random() < 1 - 2.718 ** (-t / 3)
    def sdram_test(s, n, pattern, rdlat, pol):
        want = 0xFFFF if pattern == 4 else 0; got = s.word0 if s.open else want; s.word0 = got; s.pol = pol
        r = {'errors': int(got != want)}
        if r['errors']: r.update(first_addr=0, first_expected=want, first_got=got)
        return r
    def ident(s): return {'version': 'fake'}
    def close(s): pass


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--sim', action='store_true'); ap.add_argument('--out'); ap.add_argument('--seconds', type=float, default=55)
    ap.add_argument('--pol', type=int, nargs='+', default=[0, 1]); ap.add_argument('--idle', type=float, nargs='+', default=[0.02, 0.5]); a = ap.parse_args()
    if a.sim: b = Fake()
    else: import ecp5bu; b = ecp5bu.Board(port=PORT)
    print(time.strftime('%H:%M:%S'), b.ident()['version']); T = []; k = 0; t0 = time.monotonic()
    conds = [(p, i) for i in a.idle for p in a.pol]; order = conds[:]
    b.sdram_test(WORDS, pattern=4, rdlat=5, pol=1)
    while (len(T) < 400) if a.sim else (time.monotonic() - t0 < a.seconds):
        if k % len(conds) == 0: random.shuffle(order)
        pol, idle = order[k % len(conds)]; pat = 5 if k % 2 == 0 else 4; k += 1          # never the same pattern twice running: it would hide a missed write
        b.wr('SDRAM_CTRL', (pat << 4) | (5 << 8) | (pol << 12)); b.wait(idle)
        r = b.sdram_test(WORDS, pattern=pat, rdlat=5, pol=1)
        T.append(dict(pol=pol, idle=idle, pattern=pat, errors=r['errors'], addr=r.get('first_addr'), want=r.get('first_expected'), got=r.get('first_got')))
    b.close(); S = []
    for pol, idle in conds:
        t = [x for x in T if (x['pol'], x['idle']) == (pol, idle)]; bad = [x for x in t if x['errors']]
        S.append(dict(idle_polarity=pol, idle_s=idle, tests=len(t), wrong=len(bad), kinds=dict(collections.Counter(f"{x['errors']} wrong, first at {x['addr']}: want {x['want']:04x} got {x['got']:04x}" for x in bad).most_common(6))))
        print(json.dumps(S[-1]))
    if a.out: json.dump({'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'summary': S, 'trials': T}, open(a.out, 'w'))


if __name__ == '__main__': main()
