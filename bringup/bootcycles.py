#!/usr/bin/env python3
"""Does board A boot from its flash and link on Ethernet at every power-up?  Power cycles by outlet 5 of the mains strip (bell's USB hub).

    python3 bringup/bootcycles.py --look            # only the guards: who uses the hub now?  switches nothing
    python3 bringup/bootcycles.py --n 20 --out bringup/data/board_A/bootcycles_20261230 --agreed    # after every session on bell has said yes
    python3 bringup/bootcycles.py --sim [--plant busy|claim|noboot|nolink|missing|stuck|renumber|word0]            # no hardware

Jason allowed it on 2026-12-29 provided that no other session uses a USB connection to the dev boards at the time.  So before EVERY cycle:
no other program has a port or a USB device of the hub open, no debug server runs, nobody holds a claim on a board, and this project holds
NP05B:5 and ECP5-2ADC-2DAC@A.  (--network-only NAME: that project's claims may stand, for it said yes and reaches its boards
over the network; a port it has open still stops the run.)  Otherwise it stops, the outlet on.  It stops too if the power did not go or a device of the hub does not come back.
A cycle: a random mark into the design's SCRATCH register; outlet off 15 s; on; then the version (the flash's design), the mark gone (the FPGA
was loaded anew), PLL, the PHY's ID and straps, the time to a link and its speed, 65,536 words of SDRAM; and whether every serial port of the hub
came back under its own /dev/ttyUSB number (bell-RabbitEars' wish)."""
import argparse, glob, json, os, random, re, subprocess, sys, time
H = os.path.dirname(os.path.abspath(__file__)); LAB = os.path.expanduser('~/mudd/lab-instrument-control'); ME = 'ECP5-2ADC-2DAC'
sys.path[:0] = [os.path.join(H, '..', 'gateware', 'bringup', 'host'), LAB, os.path.join(LAB, 'synaccess')]
HUB, BOARD, VERSION = '1-6', '1-6.3.2', '20261224'
PORT = '/dev/serial/by-path/pci-0000:12:00.0-usb-0:6.3.2:1.1-port0'
OLD = ('33120A@', 'E3646A@', 'SDG1032X', 'SDS2104X', 'Fluke45', 'NP05B:')     # instruments' claims that stand for weeks: their ports are looked at instead
SERVERS = r'(^|/)(hw_server|cs_server|xsdb|xsct|vivado|vivado_lab|openocd|openFPGALoader|minicom|picocom|loader|rdi_xsdb)( |$)'


class Bench:
    def __init__(s): from synaccess_NP05B import NP05B; s.strip = NP05B(by=ME)
    def devices(s):
        r = {}
        for d in glob.glob(f'/sys/bus/usb/devices/{HUB}*'):
            try: r[os.path.basename(d)] = open(d + '/idVendor').read().strip() + ':' + open(d + '/idProduct').read().strip()
            except OSError: pass
        return r
    def ttys(s):
        return {os.path.basename(d) + ':' + os.path.basename(os.path.dirname(t)).split(':')[1]: os.path.basename(t)
                for d in glob.glob(f'/sys/bus/usb/devices/{HUB}*') if ':' not in d for t in glob.glob(d + '/*:*/ttyUSB*')}
    def users(s):
        """Other programs with a port or a USB node of the hub open, and debug servers."""
        nodes = {}
        for d in s.devices():
            p = f'/sys/bus/usb/devices/{d}/'
            try: nodes['/dev/bus/usb/%03d/%03d' % (int(open(p + 'busnum').read()), int(open(p + 'devnum').read()))] = d
            except OSError: continue
            for t in glob.glob(p + d + ':*/tty*') + glob.glob(p + d + ':*/tty/tty*'): nodes['/dev/' + os.path.basename(t)] = d
        out = []
        for pid in filter(str.isdigit, os.listdir('/proc')):
            if int(pid) == os.getpid(): continue
            try:
                args = open(f'/proc/{pid}/cmdline').read().replace('\0', ' ').strip(); fds = [os.path.realpath(f) for f in glob.glob(f'/proc/{pid}/fd/*')]
            except OSError: continue
            hit = sorted({nodes[f] for f in fds if f in nodes})
            batch = '/vivado ' in args.split('-')[0] + ' ' and ' -mode batch ' in args        # a synthesis; one that opens a target starts hw_server, which stops us
            if hit or (re.search(SERVERS, args.split(' ')[0] + ' ') and not batch): out.append(f'pid {pid} {args[:70]} {" ".join(hit)}')
        return out
    def claims(s):
        t = subprocess.run([sys.executable, LAB + '/bench_claims.py', 'list'], capture_output=True, text=True, check=True).stdout
        return re.findall(r'^(\S+)\s+(\S+)\s+since ', t, re.M)
    def outlets(s): return s.strip.outlets()
    def outlet(s, on): s.strip.set(5, on)
    def sleep(s, t): time.sleep(t)
    def now(s): return time.monotonic()
    def ready(s): return BOARD in s.devices() and os.path.exists(PORT)
    def board(s): import ecp5bu; return ecp5bu.Board(port=PORT)


class Fake(Bench):
    """The bench and the board as a program sees them, with one planted fault from the third cycle on."""
    def __init__(s, plant): s.plant, s.t, s.on, s.k, s.scratch, s.rst = plant, 0.0, True, 0, 0, 0.0
    def late(s, p): return s.plant == p and s.k >= 2
    def devices(s):
        d = {'1-6': 'a', '1-6.3': 'b', BOARD: 'c', '1-6.3.3': 'd'}
        if not s.on and s.plant != 'stuck': return {}
        if s.t - s.rst < 9 and s.k: return {'1-6': 'a'}
        if s.late('missing') : d.pop('1-6.3.3')
        return d
    def ttys(s): return {d + ':1.0': 'ttyUSB%d' % (i + (2 if s.late('renumber') else 0)) for i, d in enumerate(sorted(s.devices()))}
    def users(s): return ['pid 1 hw_server 1-6.3.3'] if s.late('busy') else []
    def claims(s): return [('NP05B:5', ME), (ME + '@A', ME), ('E3646A@X:1', 'GPSDO-PYNQ-Z2')] + ([('ZCU102@2', 'CostasLink-FMC')] if s.late('claim') else [])
    def outlets(s): return {1: True, 2: True, 3: True, 4: True, 5: s.on}
    def outlet(s, on):
        if on and not s.on: s.k += 1; s.rst = s.t; s.scratch = 0 if s.plant != 'stuck' else s.scratch
        s.on = on
    def sleep(s, t): s.t += t
    def now(s): return s.t
    def ready(s): return BOARD in s.devices()
    def board(s):
        if s.late('noboot'): raise IOError('board: ID register reads 00000000')
        return s
    def close(s): pass
    def wr(s, r, v): s.scratch = v
    def rd(s, r): return s.scratch
    def ident(s): return {'version': s.version}
    def status(s): return {'pll_lock': True}
    def phy_id(s): return (0x1C, 0xC916)
    def phy_straps(s): return {'txdly': True, 'rxdly': True}
    def phy_status(s): up = not s.late('nolink') and s.t - s.rst > 11; return {'link_now': up, 'speed': 1000 if up else 10, 'full_duplex': up, 'bmsr': 0, 'physr': 0}
    def sdram_test(s, n, **k): s.tests = getattr(s, 'tests', 0) + 1; return {'errors': int(s.late('word0') and s.tests % 2)}


def guard(x, network_only=()):
    """Why the hub must not be switched now: a list, empty when nothing speaks against it."""
    c = x.claims(); why = ['in use: ' + u for u in x.users()]
    why += [f'claimed: {r} by {w}' for r, w in c if w != ME and w not in network_only and not r.startswith(OLD)]
    why += [f'this project does not hold {r}' for r in ('NP05B:5', ME + '@A') if (r, ME) not in c]
    o = x.outlets()
    if not o[5]: why.append('outlet 5 is off already')
    return why


def cycle(x, k, off, words=65536, patterns=tuple(range(7)), version=VERSION):
    r = {'k': k, 'at': time.strftime('%Y-%m-%d %H:%M:%S')}; before, o0, tty0 = x.devices(), x.outlets(), x.ttys()
    b = x.board(); mark = random.getrandbits(31) | 1; b.wr('SCRATCH', mark); assert b.rd('SCRATCH') == mark, 'the mark did not hold'; b.close()
    x.outlet(False); gone = False
    try:
        t = x.now()
        while x.now() - t < off: gone = gone or HUB not in x.devices(); x.sleep(0.25)
    finally: x.outlet(True)
    t = x.now(); r['hub_gone'] = gone
    while x.devices() != before and x.now() - t < 60: x.sleep(0.25)
    r['usb_back_s'] = round(x.now() - t, 1); now = x.devices(); r['missing'] = sorted(d for d in before if now.get(d) != before[d])
    r['outlets_same'] = x.outlets() == o0
    while not x.ready() and x.now() - t < 60: x.sleep(0.25)
    x.sleep(1.0); tty1 = x.ttys(); r['ports_moved'] = {d: [n, tty1.get(d)] for d, n in tty0.items() if tty1.get(d) != n}
    try:
        b = x.board(); r['version'] = b.ident()['version']; r['loaded_anew'] = b.rd('SCRATCH') != mark; r['pll'] = b.status()['pll_lock']; r['answers_s'] = round(x.now() - t, 1)
        r['phy_id'] = '%04x %04x' % tuple(b.phy_id()); r['straps'] = b.phy_straps(); s = b.phy_status()
        while not s['link_now'] and x.now() - t < 45: x.sleep(0.25); s = b.phy_status()
        r.update(link=s['link_now'], speed=s['speed'], full_duplex=s['full_duplex'], link_seen_s=round(x.now() - t, 1), sdram=b.sdram_test(words, pattern=patterns[k % len(patterns)], rdlat=5))
        r['sdram_errors'] = r['sdram']['errors']; r['sdram_errors_again'] = b.sdram_test(words if r['sdram']['errors'] else min(words, 65536), pattern=patterns[k % len(patterns)], rdlat=5)['errors']; b.close()
    except Exception as e: r['fault'] = f'{type(e).__name__}: {e}'[:200]
    r['boot_ok'] = r.get('version') == version and r.get('loaded_anew') is True and r.get('pll') is True and r.get('sdram_errors_again') == 0
    r['first_words_ok'] = r.get('sdram_errors') == 0                                             # wrong once on 2026-12-30: word 0, see scratch_2026-12-30
    r['link_ok'] = r.get('link') is True and r.get('speed') == 1000 and r.get('full_duplex') is True and r.get('straps') == {'txdly': True, 'rxdly': True} and r.get('phy_id') == '001c c916'
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--n', type=int, default=20); ap.add_argument('--start', type=int, default=0, help='number of the first cycle, to go on after a stop'); ap.add_argument('--off', type=float, default=15.0); ap.add_argument('--words', type=int, default=65536, help='length of the SDRAM test; 16777216 is all four banks, about 5 s')
    ap.add_argument('--patterns', default='0,1,2,3,4,5,6', help='taken in turn; 2,3 (5555 and aaaa first) differ from cells that wake up as 0000 or ffff'); ap.add_argument('--version', default=VERSION, help='of the design in the flash'); ap.add_argument('--out'); ap.add_argument('--look', action='store_true')
    ap.add_argument('--agreed', action='store_true', help='every session on bell has said yes'); ap.add_argument('--sim', action='store_true')
    ap.add_argument('--plant', choices=('busy', 'claim', 'noboot', 'nolink', 'missing', 'stuck', 'renumber', 'word0')); ap.add_argument('--network-only', action='append', default=[]); a = ap.parse_args()
    x = Fake(a.plant) if a.sim else Bench(); x.version = a.version
    if a.look:
        w = guard(x, a.network_only); print('\n'.join(w) or 'nothing speaks against switching now'); print('on the hub:', x.devices()); return 1 if w else 0
    if not a.sim and not (a.agreed and a.out): ap.error('--agreed and --out are needed on the bench')
    R, why = [], None
    for k in range(a.start, a.start + a.n):
        w = guard(x, a.network_only)
        if w: why = 'not switched: ' + '; '.join(w); break
        r = cycle(x, k, a.off, a.words, tuple(int(p) for p in a.patterns.split(',')), a.version); R.append(r); ok = r['boot_ok'] and r['link_ok'] and r['first_words_ok']
        print(time.strftime('%H:%M:%S'), 'cycle', k + 1, 'ok, answers after %s s, link seen after %s s, ports moved: %s' % (r['answers_s'], r['link_seen_s'], r['ports_moved'] or 'none') if ok else 'FAULT ' + json.dumps(r), flush=True)
        if a.out:
            with open(a.out + '.jsonl', 'a') as f: f.write(json.dumps(r) + '\n')
        if not r['hub_gone'] or r['missing'] or not r['outlets_same']: why = 'the hub: gone %s, missing %s, other outlets as before %s' % (r['hub_gone'], r['missing'], r['outlets_same']); break
        if not r['boot_ok']: why = 'the board did not boot right: left as it is, to be looked at'; break
    T = {'cycles': len(R), 'booted': sum(r['boot_ok'] for r in R), 'linked': sum(r['link_ok'] for r in R), 'first_sdram_test_ok': sum(r['first_words_ok'] for r in R), 'cycles_with_ports_moved': sum(bool(r['ports_moved']) for r in R), 'ports_moved_last': R[-1]['ports_moved'] if R else {}, 'stopped': why, 'outlet5_on': x.outlets()[5]}
    print(json.dumps(T))
    if a.out: json.dump({**T, 'runs': R}, open(a.out + '.json', 'w'), indent=1)
    return 0 if len(R) == a.n and T['booted'] == T['linked'] == T['first_sdram_test_ok'] == a.n else 1


if __name__ == '__main__': sys.exit(main())
