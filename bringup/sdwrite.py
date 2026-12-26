#!/usr/bin/env python3
"""Does the microSD card keep up with a recorder?  IT OVERWRITES PART OF THE CARD.  (Written 2026-12-25 for DroneChirp-ECP5.)

    python3 bringup/sdwrite.py --sim                          # the whole procedure on the simulated board and card, a minute
    python3 bringup/sdwrite.py --serial XXXXXXXX --look       # which card is it, and what is on it: nothing is written
    python3 bringup/sdwrite.py --serial XXXXXXXX              # the test: 10 minutes at 12.5 MB/s, and at 6.25 MB/s if that was not clean

The card is in J504 and has had no SPI spoken to it since it got its power (else: J501 USB PROG out for ten seconds and in again).
The steps:
  1. build/sdprobe.bit goes into the FPGA (never the flash); the card is brought up in native SD mode, four lines at 50 MHz.  A card
     whose serial number is not the one given, or that is on the list of cards to keep, is left alone;
  2. its registers, its partition table and its first blocks are read and kept in bringup/data/ before anything is written;
  3. a short trial: 4096 blocks as fast as they go, every one read back.  Anything wrong ends it here;
  4. the run: data at a recorder's rate, from 4 GiB up, in one CMD25; rtl/sd_stream.v times every pause of the card;
  5. blocks all over the run, and those round the longest pauses, are read back and compared.
The verdict is against an 8 MB ring: the data that had to wait must never have been more than that.
"""
import argparse
import datetime
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'gateware', 'bringup', 'host')]
import ecp5bu                                                     # noqa: E402
import sdprobe                                                    # noqa: E402
import sdvisit                                                    # noqa: E402  (the board found, its bit stream loaded)

KEEP = [(0xC4, 'NCard')]                                          # never written, whatever serial number is given: the PYNQ's card
FIRST = 4 << 30 >> 9                                              # the test's first block: 4 GiB up
RING = 8 << 20 >> 9                                               # 8 MB in blocks
MS = 1e3


def say(s=''):
    print(s, flush=True)


def refuse(cid, serial):
    """Why this card must not be written, or None."""
    if any(cid['maker'] == m and cid['name'].startswith(n) for m, n in KEEP):
        return 'this is a card to keep (maker 0x%02x, %s)' % (cid['maker'], cid['name'])
    if not cid['crc_ok']:
        return 'its CID arrived with a wrong CRC'
    if cid['serial'] != serial.lower():
        return 'its serial number is %s, not %s' % (cid['serial'], serial)


def partitions(b0):
    """The partition table of block 0: [(type, first block, blocks)]."""
    if b0[510:512] != b'\x55\xaa':
        return []
    e = [b0[446 + 16 * k:462 + 16 * k] for k in range(4)]
    return [(x[4], int.from_bytes(x[8:12], 'little'), int.from_bytes(x[12:16], 'little')) for x in e if x[4]]


def look(p, addr, n=64):
    """The card's first blocks and each partition's: {block: bytes}; None for one that did not read."""
    out = {}
    def get(b):
        r, d = p.data_in(17, addr(b), 512)
        out[b] = d if r['clean'] else None
    for b in range(n):
        get(b)
    for _, first, _ in partitions(out[0] or bytes(512)):
        for b in range(first, first + n // 2):
            get(b)
    return out


def report(r, period):
    rate = r['written'] * 512 / r['seconds'] / 1e6 if r['seconds'] else 0
    p999 = sdprobe.percentile(r['hist'], 0.999)
    r['rate_MB_s'], r['p999'] = rate, p999
    r['over_100ms'] = sum(1 for x in r['log'] if x[2] >= 0.1)
    say('      %d blocks (%.2f GB) in %.1f s: %.2f MB/s%s.' % (r['written'], r['written'] * 512 / 1e9, r['seconds'], rate, '' if period else ', as fast as it goes'))
    say('      longest pause after a block %.2f ms (block %d of the run); after CMD12 %.2f ms; 99.9 %% of pauses are at most %.3f ms.'
        % (r['longest_block'] * MS, r['longest_block_at'], r['longest_stop'] * MS, (p999 or 0) * MS))
    say('      pauses of %g ms or more: %d; of 100 ms or more: %d%s.' % (r['thresh'] * MS, r['over'], r['over_100ms'],
                                                                            ' (of the first 1024 logged)' if r['over'] > 1024 else ''))
    long = {k: n for k, n in r['hist'].items() if sdprobe.bucket_from(k) / sdprobe.F_CLK >= 1e-3}
    if long:
        k = max(long, key=long.get)
        say('      the usual long pause: %.1f to %.1f ms, %d of the %d of 1 ms or more.'
            % (sdprobe.bucket_from(k) / sdprobe.F_CLK * MS, sdprobe.bucket_from(k + 1) / sdprobe.F_CLK * MS, long[k], sum(long.values())))
    if period:
        say('      the most data that had to wait: %d blocks (%.2f MB); a ring of 8 MB holds %d.' % (r['ring_peak'], r['ring_peak'] * 512 / 1e6, RING))
    seen, sent = sum(r['hist'].values()), r['written'] + r['commands']
    r['counts_agree'] = bool(r['failed']) or seen == sent                   # the design's own bookkeeping, on the chip
    if not r['counts_agree']:
        say('FAULT the histogram holds %d pauses and there were %d (blocks and commands): do not trust the percentile.' % (seen, sent))
    if r['failed']:
        say('FAULT it stopped: %s (verdict %s, the card\'s status %s).' % (r['failed'], r['verdict'], r['status']))


def run(p, a, d, out):
    say('The card is brought up ...')
    h = out['host'] = p.card(keep=True, blocks=1 if a.sim else 8)
    lines, good, _ = sdprobe.verdict_host(h)
    for s in lines:
        say(s)
    if h['failed'] or not h.get('high_speed', {}).get('switched') or h['high_speed'].get('phase') is None:
        say('FAULT the card is not up on four lines at 50 MHz: nothing was written.')
        return 1
    why = refuse(h['up']['cid'], a.serial)
    if why:
        say('FAULT %s: nothing was written.' % why)
        return 1
    addr = (lambda b: b) if h['up']['ccs'] else (lambda b: b * 512)
    size = h['up']['blocks']

    before = look(p, addr, 2 if a.sim else 64)
    with open(os.path.join(d, 'before.json'), 'w') as f:
        json.dump({b: v.hex() if v else None for b, v in before.items()}, f)
    out['partitions'] = partitions(before[0] or bytes(512))
    say('ok    kept in %s/before.json: %d of the card\'s blocks.  Partitions (type, first block, blocks): %s'
        % (os.path.relpath(d), len(before), ', '.join('0x%02x %d %d' % x for x in out['partitions']) or 'none'))
    if any(v is None for v in before.values()):
        say('FAULT some of them did not read: nothing was written.')
        return 1
    if a.look:
        return 0

    n = a.trial
    if a.first + n + int(a.seconds * a.rate * 1e6 / 512) > size:
        say('FAULT the run would pass the card\'s end: nothing was written.')
        return 1
    say('\nThe trial: %d blocks from block %d, as fast as they go, all read back ...' % (n, a.first))
    r = out['trial'] = p.stream(a.first, n, poll_s=a.poll, thresh=100000)
    report(r, 0)
    bad = out['trial_bad'] = p.verify(addr, range(a.first, a.first + r['written']))
    say('FAULT %d of them read back wrong: %s' % (len(bad), bad[:5]) if bad else 'ok    all %d read back as written.' % r['written'])
    if bad or r['failed'] or not r['counts_agree']:
        return 1

    fault, base = 0, a.first + n
    out['runs'] = []
    for rate in [a.rate] + ([a.rate / 2] if a.then_half else []):
        period = round(512 / (rate * 1e6) * sdprobe.F_CLK)
        count = int(a.seconds * sdprobe.F_CLK / period)
        if base + count > size:
            base = a.first + n
        say('\nThe run: %.2f MB/s (a block every %d cycles) for %.0f s, %d blocks from block %d, %s ...'
            % (rate, period, a.seconds, count, base, '%d to a CMD25' % a.chunk if a.chunk else 'in one CMD25'))
        t0, last = time.time(), [0]
        def progress(w, longest, peak):
            if time.time() - last[0] > max(30, a.seconds / 40):
                last[0] = time.time()
                say('      %s  %d blocks, longest pause %.1f ms, most waiting %d' % (time.strftime('%H:%M:%S'), w, longest * MS, peak))
        r = p.stream(base, count, chunk=a.chunk, period=period, thresh=round(a.log_ms * 1e-3 * sdprobe.F_CLK), poll_s=a.poll, progress=progress)
        r['rate_asked'] = rate
        out['runs'].append(r)
        report(r, period)
        w = r['written']
        some = set(random.Random(1).sample(range(w), min(w, a.check))) | set(range(min(w, a.ends))) | set(range(max(0, w - a.ends), w))
        for _, at, _ in sorted(r['log'], key=lambda x: -x[2])[:1 if a.sim else 20]:
            some |= {x for x in range(at - 2, at + 3) if 0 <= x < w}
        bad = r['bad'] = p.verify(addr, [base + x for x in sorted(some)])
        r['checked'] = len(some)
        say('FAULT %d of %d read back wrong: %s' % (len(bad), len(some), bad[:5]) if bad else 'ok    %d blocks of it read back, all as written.' % len(some))
        clean = not bad and not r['failed'] and r['ring_peak'] <= RING and r['counts_agree']
        say('%s %.2f MB/s for %.0f s with a ring of 8 MB: %s.' % ('ok   ' if clean else 'FAULT', rate, r['seconds'], 'the card keeps up' if clean else 'the card does not keep up'))
        base += count
        fault = 0 if clean else 1
        if clean:
            break
    return fault


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--serial', help='the serial number of the card that may be overwritten (from its CID, 8 hex digits)')
    ap.add_argument('--look', action='store_true', help='read only')
    ap.add_argument('--rate', type=float, default=12.5, help='MB/s (12.5)')
    ap.add_argument('--seconds', type=float, default=600, help='how long (600)')
    ap.add_argument('--one-rate', dest='then_half', action='store_false', help='do not go on to half the rate if the first was not clean')
    ap.add_argument('--chunk', type=int, default=0, help='blocks to a CMD25 (0: all in one)')
    ap.add_argument('--first', type=int, default=FIRST, help='the first block written (%d: 4 GiB up)' % FIRST)
    ap.add_argument('--trial', type=int, default=4096)
    ap.add_argument('--check', type=int, default=2000, help='how many blocks of a run are read back')
    ap.add_argument('--log-ms', type=float, default=5, help='pauses of so many ms or more are logged one by one (5)')
    ap.add_argument('--leave', action='store_true', help='leave sdprobe.bit running (else the board restarts from its flash)')
    ap.add_argument('--sim', action='store_true', help='on the simulated board and card, everything scaled down')
    ap.add_argument('--sim-card', type=json.loads, default={}, metavar='JSON', help='with --sim: more of the card\'s behaviour, as {"bad_n": 20} (sdprobe.KNOBS)')
    a = ap.parse_args()
    a.poll, a.ends = 1.0, 8                                       # seconds between looks; blocks read back at each end of a run
    if a.sim:
        a.serial = a.serial or '12345678'
        a.seconds, a.trial, a.check, a.ends, a.poll, a.log_ms = 0.0022, 6, 3, 1, 0.1, 0.2      # (the simulated card remembers 64 blocks)
    elif not a.serial:
        ap.error('say which card may be overwritten: --serial (`--serial 0 --look` shows the one that is in, and writes nothing)')
    d = os.path.join(HERE, 'data', 'sdwrite_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + ('_sim%d' % os.getpid() if a.sim else ''))
    os.makedirs(d)
    out = {'time': time.strftime('%F %T'), 'args': vars(a)}
    bench = None
    if a.sim:
        sdprobe.build_sim()
        p = sdprobe.Probe(sdprobe.SimTransport(card=1, stall_n=30, stall_us=300, **a.sim_card))
    else:
        bench = sdvisit.Bench()
        if len(bench.boards()) != 1:
            raise SystemExit('%d boards with a blank FT2232H are on the USB; it has to be one' % len(bench.boards()))
        why = bench.load('probe')
        if why:
            raise SystemExit(why)
        p = bench.probe()
    status = 1
    try:
        out['ident'] = i = p.ident()
        say('probe %s version %s, PLL %s; %s' % (i['id'], i['version'], 'locked' if i['pll_lock'] else 'NOT LOCKED', out['time']))
        if int(i['version'], 16) < sdprobe.STREAM_VERSION:
            raise SystemExit('this bit stream cannot write a stream: build it (gateware/bringup/build.sh sdprobe)')
        status = run(p, a, d, out)
    finally:
        with open(os.path.join(d, 'result.json'), 'w') as f:
            json.dump(out, f, indent=1)
        try:
            p.release()
        finally:
            p.close()
            if bench and not a.leave:
                bench.restart()
        say('\n%s; everything is in %s/result.json' % (time.strftime('%F %T'), os.path.relpath(d)))
    return status


if __name__ == '__main__':
    sys.exit(main())
