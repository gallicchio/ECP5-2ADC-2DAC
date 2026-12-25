#!/usr/bin/env python3
"""The microSD visit, hands only: it watches the card reader, USB PROG and the socket, and says what to do next.

    python3 bringup/sdvisit.py                  # on bell: the reader, then board A, then board B
    python3 bringup/sdvisit.py --skip-reader    # straight to the boards
    python3 bringup/sdvisit.py --boards B       # one board
    python3 bringup/sdvisit.py --sim all        # no bench: every scenario against the simulated board (rtl/sdprobe.v)

Nothing needs typing: a card in the reader, a board on USB PROG, a card pushed into J504 or taken out are all seen.
Enter means "go on without waiting"; Ctrl-C ends the visit with its summary.  Order for each board:

  1. the board on USB PROG through the D+/D- swapped cable, J504 microSD EMPTY
  2. the FPGA's IDCODE is read, then build/sdprobe.bit goes into the FPGA (never the flash) and the six empty lines are measured
  3. the card is pushed in: seen by the lines' rise times, which a card's 5-10 pF and its own pull-ups change; then every check of host/sdprobe.py
  4. a line that does not reach the card: a live display of the six lines while the card and the socket are pressed
  5. a card that works: out and in once more, then the bring-up design's own check, the one that failed in November (bringup.bit, into
     the FPGA only): it speaks SPI mode, and a card keeps the mode it first came up in until its power goes
  6. another card, or the board unplugged: the next board

Nothing is written to a card, and nothing to a flash.  Everything is kept in bringup/data/sdvisit_<date>_<time>/.
"""
import argparse
import datetime
import json
import os
import select
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
GW = os.path.join(PROJECT, 'gateware', 'bringup')
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(GW, 'host'))
import ecp5bu                                                     # noqa: E402
import sdprobe                                                    # noqa: E402
import visit1                                                     # noqa: E402  (openFPGALoader and its messages)

BIT = {'probe': os.path.join(GW, 'build', 'sdprobe.bit'), 'bringup': os.path.join(GW, 'build', 'bringup.bit')}
LOADED, SAME = sdprobe.CHANGED, sdprobe.SAME     # ns a rise time moves, either way, with a card on the line; what counts as no change
GONE = (OSError, termios.error)     # the board unplugged under us (serial.SerialException is an OSError; flushing a port that is gone is a termios.error)


class Skip(Exception):
    """Enter was pressed: go on without what we were waiting for."""


# ---- what is said and kept -----------------------------------------------------------------------------------------
class Log:
    def __init__(self, folder, quiet=False):
        self.folder, self.quiet, self.lines = folder, quiet, []
        os.makedirs(folder, exist_ok=True)
        self.f = open(os.path.join(folder, 'visit.log'), 'a')

    def __call__(self, text=''):
        self.lines.append(text)
        self.f.write('%s  %s\n' % (datetime.datetime.now().strftime('%H:%M:%S'), text)); self.f.flush()
        if not self.quiet:
            print(text, flush=True)

    def do(self, text):
        """Something for Jason's hands."""
        self('')
        self('\a>>> ' + text)

    def live(self, text):
        if not self.quiet:
            print('\r    ' + text.ljust(100), end='', flush=True)

    def save(self, name, data):
        with open(os.path.join(self.folder, name + '.json'), 'w') as f:
            json.dump(data, f, indent=1)


# ---- the bench -----------------------------------------------------------------------------------------------------
class Bench:
    """bell: its card readers, its USB, openFPGALoader."""
    sim = False

    def hand(self, what):
        """Called after each request.  (The simulation's hands act here.)  An Enter typed before it does not count."""
        if sys.stdin and sys.stdin.isatty():
            termios.tcflush(sys.stdin, termios.TCIFLUSH)

    def pause(self, seconds):
        """Wait, and raise Skip if Enter is pressed meanwhile."""
        if sys.stdin and sys.stdin.isatty():
            if select.select([sys.stdin], [], [], seconds)[0]:
                sys.stdin.readline()
                raise Skip
        else:
            time.sleep(seconds)

    # -- the reader
    def disks(self):
        """The removable disks that hold a medium: {name: lsblk's record}."""
        p = subprocess.run(['lsblk', '-b', '-J', '-o', 'NAME,SIZE,START,TYPE,RM,TRAN,VENDOR,MODEL,PTTYPE,PTUUID,FSTYPE,MOUNTPOINT'], capture_output=True, text=True)
        out = {}
        for d in json.loads(p.stdout or '{"blockdevices": []}')['blockdevices']:
            if d['type'] == 'disk' and (d['rm'] or d['name'].startswith('mmcblk')) and d['size']:
                out[d['name']] = d
        return out

    def read_some(self, disk, limit=64 << 20):
        """Read the disk itself if this user may, else files on it if it is mounted.  (bytes, seconds, what) or None."""
        names = []
        if os.access('/dev/' + disk['name'], os.R_OK):
            names, what = ['/dev/' + disk['name']], 'the disk itself'
        else:
            what = 'its files'
            for part in disk.get('children') or [disk]:
                for folder, _, files in os.walk(part.get('mountpoint') or '/nonexistent'):
                    names += [os.path.join(folder, f) for f in files]
                    if len(names) > 200:
                        break
        got, t0 = 0, time.time()
        for n in names:
            try:
                # O_NOATIME: else reading would write the files' access times to the card (refused for a file of another user: skipped)
                with open(os.open(n, os.O_RDONLY | os.O_NOATIME), 'rb', buffering=0) as f:
                    os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)     # from the card, not from memory
                    while got < limit:
                        b = f.read(1 << 20)
                        if not b:
                            break
                        got += len(b)
            except PermissionError:
                continue
            if got >= limit or time.time() - t0 > 15:
                break
        return (got, time.time() - t0, what) if got else None

    def kernel_errors(self, disk, since):
        p = subprocess.run(['journalctl', '-k', '--no-pager', '-o', 'cat', '--since', '@%d' % since], capture_output=True, text=True)
        return [l for l in p.stdout.split('\n') if disk['name'] in l and any(w in l.lower() for w in ('i/o error', 'medium error', 'sense key', 'failed', 'offline'))]

    def unmount(self, disk):
        """Every partition of it unmounted; the ones that would not."""
        left = []
        for part in disk.get('children') or [disk]:
            if part.get('mountpoint'):
                p = subprocess.run(['udisksctl', 'unmount', '-b', '/dev/' + part['name'], '--no-user-interaction'], capture_output=True, text=True)
                if p.returncode:
                    left.append(part['mountpoint'])
        return left

    # -- the board
    def boards(self):
        """The FT2232Hs with a blank EEPROM, as this board's is: [(bus, device)].  (Another project's have names.)"""
        out, top = [], '/sys/bus/usb/devices'
        for d in os.listdir(top):
            def rd(name):
                try: return open(os.path.join(top, d, name)).read().strip()
                except OSError: return None
            if rd('idVendor') == '0403' and rd('idProduct') == '6010' and rd('product') == 'Dual RS232-HS':
                out.append((int(rd('busnum')), int(rd('devnum'))))
        return out

    def load(self, which):
        """The IDCODE, then a bit stream into the FPGA (its flash is not touched).  None, or what went wrong."""
        status, text = visit1.run_loader(['--detect', '-c', 'ft2232'], 30)
        code = visit1.parse_idcode(text)
        if code != visit1.IDCODE_LFE5U_25F:
            return 'JTAG gives %s, not 0x%08X: %s' % ('0x%08X' % code if code else 'no IDCODE', visit1.IDCODE_LFE5U_25F, visit1.loader_hint(text))
        status, text = visit1.run_loader(['-c', 'ft2232', BIT[which]], 60)
        time.sleep(0.5)                                           # the PLL locks
        return None if status == 0 else 'openFPGALoader: %s' % (text.strip().splitlines() or ['?'])[-1][:120]

    def restart(self):
        """The FPGA started again from its own flash (a JTAG refresh)."""
        visit1.run_loader(['-c', 'ft2232', '-r'], 30)

    def probe(self):
        for _ in range(20):                                       # the serial port comes a moment after the USB device
            try:
                return sdprobe.Probe(ecp5bu.SerialTransport('auto'))
            except IOError:
                time.sleep(0.25)
        return sdprobe.Probe(ecp5bu.SerialTransport('auto'))

    def bringup_check(self):
        with ecp5bu.Board() as b:
            return b.sd_check()


# ---- the reader ----------------------------------------------------------------------------------------------------
def fingerprint(disk):
    """What the board must find on the same card: the size, and what block 0 says (the disk's signature, the first partition)."""
    first = (disk.get('children') or [{}])[0]
    return {'blocks': disk['size'] // 512, 'pttype': disk.get('pttype'), 'ptuuid': disk.get('ptuuid'), 'start': first.get('start'),
            'fstype': first.get('fstype') or disk.get('fstype'), 'model': ('%s %s' % (disk.get('vendor') or '', disk.get('model') or '')).strip()}


def reader(bench, say, cards):
    """One card after another in the reader, until a board is plugged in or Enter is pressed."""
    say.do('READER: a microSD card into the reader on bell, contacts as the reader wants them.  (The card from board A first, if it is still in J504.)')
    bench.hand('reader')
    seen = set()
    while not bench.boards():
        disks = bench.disks()
        seen &= set(disks)                                        # a reader keeps its name when its card changes
        new = [d for d in disks if d not in seen]
        if not new:
            try:
                bench.pause(0.5)
            except Skip:
                break
            continue
        t0 = time.time()
        if not bench.sim:
            time.sleep(4)                                         # the desktop mounts it, if it does
        disk = bench.disks().get(new[0])
        seen.add(new[0])
        if not disk:
            continue
        fp = fingerprint(disk)
        got, errors = bench.read_some(disk), bench.kernel_errors(disk, t0 - 2)
        name = 'card %d' % (len(cards) + 1)
        fp.update(name=name, errors=errors, read=got)
        cards.append(fp)
        say.save('reader_%d' % len(cards), fp)
        say('ok    %s: the reader sees %.1f GB (%d blocks)%s%s.' % (name, fp['blocks'] * 512 / 1e9, fp['blocks'],
            ', %s partition table' % fp['pttype'] if fp['pttype'] else ', no partition table', ', %s' % fp['fstype'] if fp['fstype'] else ''))
        say('ok    %s: %.0f MB of %s read at %.0f MB/s.' % (name, got[0] / 1e6, got[2], got[0] / 1e6 / max(got[1], 1e-3)) if got else
            '      %s: only the partition table was read (no files on it, or it is not mounted): enough to say the card is alive.' % name)
        for e in errors[:3]:
            say('FAULT %s: the kernel says: %s' % (name, e[:140]))
        left = bench.unmount(disk)
        say.do(('%s is done%s: take it out.  A second card may go into the reader now; otherwise go on to the board.' % (name, '' if not left else ' (still mounted at %s: eject it on the desktop first)' % left[0])))
        say('    (plug the board in when ready: that ends this step)')
        bench.hand('reader done')
    if not cards:
        say('FAULT no card was seen in the reader.  If one was in it: that card is dead, or the reader is.  Another card goes to the board.')


def reader_cards():
    """Every card the reader has seen on any visit, for a visit that skips it."""
    data, out = os.path.join(HERE, 'data'), {}
    for d in sorted(d for d in os.listdir(data) if d.startswith('sdvisit_')) if os.path.isdir(data) else []:
        for f in sorted(f for f in os.listdir(os.path.join(data, d)) if f.startswith('reader_')):
            c = json.load(open(os.path.join(data, d, f)))
            out[c['blocks'], c['ptuuid']] = dict(c, name='the card read %s-%s-%s %s:%s' % (d[8:12], d[12:14], d[14:16], d[17:19], d[19:21]))
    return list(out.values())


# ---- the socket ----------------------------------------------------------------------------------------------------
def rises(p):
    """The lines' rise times, quickly: ns, None for one that never rises.  (CLK moves once each time, with CMD high: nothing to a card.)"""
    out = {}
    for k, name in enumerate(sdprobe.LINES):
        got = sorted(p.rise(k) or 1 << 20 for _ in range(3))[1]
        out[name] = None if got >= 1 << 20 else got * 1e9 / sdprobe.F_CLK
    return out


def on_card(now, base):
    """How much later (or, with a pull-up in the card, sooner: negative) each line rises than with the socket empty, ns."""
    return {n: t - base[n] for n, t in now.items() if t is not None and base.get(n) is not None}


def state(v):
    return 'CARD' if abs(v) >= LOADED else 'open' if abs(v) <= SAME else ' ?  '


def show(d):
    return '   '.join('%s %s' % (n.upper(), state(v)) for n, v in d.items())


def wait_in(bench, p, base):
    """Until a card is on the lines and has stayed there: the same picture for a second and a half (the click)."""
    n, last = 0, None
    while n < (3 if bench.sim else 5):
        d = on_card(rises(p), base['rise_ns'])
        now = {k: state(v) for k, v in d.items()}
        n = n + 1 if now == last and 'CARD' in now.values() else 0
        last = now
        bench.pause(0.05 if bench.sim else 0.3)


def wait_out(bench, p, base):
    """Until every line is as it was with the socket empty."""
    while any(abs(v) > SAME for v in on_card(rises(p), base['rise_ns']).values()):
        bench.pause(0.05 if bench.sim else 0.3)


def press(bench, say, p, base, seconds=45):
    """The lines shown live while the card and the socket are pressed: every picture that was seen, in order, as line -> state."""
    say.do('PRESS: push gently on the card, then on the socket\'s lid over the contacts, then on each tail.  %d s; Enter ends it.' % seconds)
    seen, t0, n = [], time.time(), 0
    try:
        while time.time() - t0 < seconds:
            d = on_card(rises(p), base['rise_ns'])
            say.live(show(d))
            now = {k: state(v) for k, v in d.items()}
            if not seen or seen[-1] != now:
                seen.append(now)
            n += 1
            if n == 1:
                bench.hand('press')                               # the first picture is of the card as it sat
            if bench.sim and n > 8:
                break
            bench.pause(0.05 if bench.sim else 0.15)
    except Skip:
        pass
    say('')
    return seen


def same_card(cards, h):
    """Which card of the reader this is, by its size and its block 0, or why none."""
    blocks, one = h['up'].get('blocks'), h.get('one_line') or {}
    b0 = bytes.fromhex(one['block0']) if one.get('clean') and one.get('block0') else None
    for c in cards:
        if c['blocks'] != blocks:
            continue
        if b0 is None:
            return '%s, by its size alone' % c['name']
        checks = []
        if c['pttype'] == 'dos' and c['ptuuid']:
            checks.append(('the disk\'s signature', '%08x' % int.from_bytes(b0[440:444], 'little') == c['ptuuid']))
        if c['pttype'] == 'dos' and c['start']:
            checks.append(('the first partition\'s start', int.from_bytes(b0[454:458], 'little') == c['start']))
        if all(ok for _, ok in checks):
            return '%s: the same %d blocks%s as the reader found' % (c['name'], blocks, ''.join(' and ' + w for w, _ in checks))
        return None
    return None


def check_card(bench, say, p, board, base, cards, n):
    """Every check on the card that has just gone in.  Returns (the result, its sentences, whether all of it is right)."""
    say('      checking: the lines, the card in native SD mode, its data at 25 and 50 MHz, SPI mode ...')
    r = p.check(card=True)
    text = sdprobe.verdict(r, base)
    say.save('board_%s_in_%d' % (board, n), r)
    for s in text:
        say(s)
    if 'host' in r and not r['host']['up']['failed'] and cards:
        who = same_card(cards, r['host'])
        say('ok    the board reads %s.' % who if who else '      this is not a card the reader saw (another size or another block 0).')
    return r, text, text[-1].startswith('SO    the card and all its lines work')


NEXT = """      What is left is VDD, VSS or the card itself.  With the board still powered: the Fluke on volts, black on an SMA jack's
      body, red on J504 tail 4 (sixth from the printed word "microSD"): 3.3 V; then tail 6 (fourth from it): 0.000 V.
      The picture is bringup/figs/microsd_tails.png.  A card the reader has read, 3.3 V and 0 V, and still silence: a spring in J504."""


def board_visit(bench, say, board, cards, summary):
    """One board from the plug to the unplug."""
    say.do('BOARD %s: J504 microSD EMPTY, then J501 USB PROG to bell with the D+/D- swapped cable.%s' % (board, '' if board != 'B' else
           '\n    ONLY if board B has had the FB6241 rework (figs/rework_ftdi.png, job 1): without it its USB chip cannot start.  Enter: leave board B out.'))
    bench.hand('plug ' + board)
    t0, told = time.time(), False
    while len(bench.boards()) != 1:
        if len(bench.boards()) > 1:
            say('FAULT two boards like this one are on bell: leave one.')
            bench.pause(3)
        if time.time() - t0 > 30 and not told:
            told = True
            say('      nothing on USB PROG yet.  POWER LEDs lit and still nothing: the cable (it must be the swapped one)%s.' %
                (', or FB6241 not reworked: C6241\'s left end must read 3.3 V, not 1.8 V (REVB 12)' if board != 'A' else ''))
        bench.pause(0.3)
    say('ok    board %s is on USB (FT2232H).' % board)
    if not bench.sim:
        time.sleep(1.0)
    bad = bench.load('probe')
    if bad:
        say('FAULT %s' % bad); summary.append('board %s: %s' % (board, bad)); return
    p, n, own_done = bench.probe(), 0, False
    try:
        base = p.check(card=False)
        nat = p.native()
        if any(nat[k] and nat[k].get('framed') for k in ('cmd8', 'cmd55', 'acmd41')):
            say.do('a card is in J504 already, and it ANSWERS.  Take it out first: the empty socket must be measured.')
            bench.hand('remove')
            while on_card(rises(p), base['rise_ns']).get('clk', 0) > -LOADED:       # CLK has no pull-up in any card: without it, always sooner
                bench.pause(0.05 if bench.sim else 0.3)
            if not bench.sim:
                time.sleep(1.0)
            base = p.check(card=False)
        for s in sdprobe.verdict(base):
            say(s)
        say.save('board_%s_out' % board, base)
        while True:
            say.do('BOARD %s: push the card into J504 (label out, contacts toward the board) until it clicks and stays.' % board)
            bench.hand('insert')
            try:
                wait_in(bench, p, base)
            except Skip:
                say('      (Enter: checked without waiting for the lines)')
            n += 1
            r, text, good = check_card(bench, say, p, board, base, cards, n)
            if not good:
                if all(abs(v) <= SAME for v in on_card(r['rise_ns'], base['rise_ns']).values()):
                    say('      no line has a card on it: it is not in, or it sprang back out.  Push it until it clicks; the picture below must say CARD.')
                seen = press(bench, say, p, base)
                say.save('board_%s_press_%d' % (board, n), seen)
                sure = sdprobe.proven(r)
                came = [m for m in sdprobe.LINES if seen and seen[0].get(m) != 'CARD' and any(d.get(m) == 'CARD' for d in seen) and m not in sure]
                never = [m for m in sdprobe.LINES if seen and not any(d.get(m) == 'CARD' for d in seen) and m not in sure]
                if came:
                    say('FOUND %s came on the card only during the pressing%s.' % (', '.join(m.upper() for m in came),
                        ': the card had not clicked in; take it out and try again' if len(came) >= 5 else ': a cracked joint or a lazy spring at ' + ', '.join(sdprobe.where(m) for m in came)))
                if never:
                    say('FAULT never on the card, pressed or not: %s.' % ', '.join(sdprobe.where(m) for m in never))
                if not never and not came:
                    say(NEXT)
            elif not own_done:
                say.do('BOARD %s: it works.  Once more for the bring-up design\'s own check (SPI mode, a card fresh from its power): the card OUT, then IN again until it clicks.' % board)
                bench.hand('again')
                try:
                    wait_out(bench, p, base)
                    bench.hand('again in')
                    wait_in(bench, p, base)
                    p.close()
                    bad = bench.load('bringup')
                    own = None if bad else bench.bringup_check()
                    if own is not None:
                        own_done = True
                        say.save('board_%s_bringup_%d' % (board, n), own)
                        say('ok    the bring-up design\'s own check: the card answers in SPI mode, its CID (%r) and block 0 read with right CRCs.' % own.get('name') if own.get('ok') else
                            'ODD   the bring-up design\'s own check fails (%s) on a card fresh from its power that works in native mode: that design\'s SPI check, or a card without SPI mode (try another).' %
                            ('no answer to CMD0' if not own.get('card') else 'it answers, then fails'))
                        summary.append('board %s: the bring-up design\'s own SPI check: %s' % (board, 'right' if own.get('ok') else 'FAILS'))
                    bad = bad or bench.load('probe')
                    if bad:
                        say('FAULT %s' % bad); return
                    p = bench.probe(); p.ident()
                except Skip:
                    say('      (Enter: left out)')
            line = 'board %s, insertion %d: %s' % (board, n, text[-1].replace('SO    ', ''))
            summary.append(line)
            say.do('BOARD %s: done with this card.  Take it out; then EITHER push in another (or the same one again), OR unplug the board.' % board)
            bench.hand('after')
            try:
                wait_out(bench, p, base)
            except Skip:
                pass
    except Skip:
        say('      (Enter: on)')
    except GONE as e:
        if not bench.sim:
            time.sleep(1.0)                                       # the kernel takes the device away a moment later
        if bench.boards():
            say('FAULT the board stopped answering while still on USB: %s' % e)
            summary.append('board %s: stopped answering: %s' % (board, e))
        else:
            say('      board %s unplugged.' % board)
    finally:
        try: p.close()
        except Exception: pass
        if bench.boards():
            bench.restart()
        if not n:
            summary.append('board %s: no card was checked in it' % board)


def visit(bench, say, boards, skip_reader=False):
    cards, summary = [], []
    try:
        if not skip_reader:
            reader(bench, say, cards)
            for c in cards:
                summary.append('%s in the reader: %.1f GB, %s' % (c['name'], c['blocks'] * 512 / 1e9, 'ERRORS' if c['errors'] else 'read without an error'))
            if not cards:
                summary.append('no card was seen in the reader')
        elif not bench.sim:
            cards = reader_cards()
            for c in cards:
                say('      %s: %d blocks, %s.' % (c['name'], c['blocks'], c['fstype'] or 'no file system'))
        for k, b in enumerate(boards):
            try:
                board_visit(bench, say, b, cards, summary)
            except Skip:
                say('      board %s left out.' % b); summary.append('board %s: left out' % b)
            if k + 1 < len(boards) and bench.boards():
                say.do('unplug board %s.' % b)
                bench.hand('unplug')
                while bench.boards():
                    bench.pause(0.3)
    except (KeyboardInterrupt, Skip):
        say('      ended.')
    say(''); say('SUMMARY')
    for s in summary:
        say('  ' + s)
    say.save('summary', {'time': datetime.datetime.now().strftime('%F %T'), 'summary': summary, 'cards': cards})
    say('kept in %s' % os.path.relpath(say.folder, PROJECT))
    return summary


# ---- the simulated bench: rtl/sdprobe.v with a socket and a card, and hands that do what each scenario says --------------
class SimBench(Bench):
    sim = True

    def __init__(self, sc):
        self.sc, self.plugged, self.t, self.done = sc, None, None, []
        self.reader_disks, self.inserts, self.swap = [], 0, 0

    def pause(self, seconds):
        self.idle = getattr(self, 'idle', 0) + 1
        if self.idle > 60:
            self.idle = 0
            raise Skip                                            # nobody comes: Enter

    def hand(self, what):
        self.done.append(what); self.idle = 0
        if what in ('reader', 'reader done'):
            left = self.sc.get('reader', [])
            k = self.done.count('reader done')
            self.reader_disks = [left[k]] if k < len(left) else []
            self.swap = getattr(self, 'looks', 0) if k else 0
            if not self.reader_disks and what == 'reader done' or not left:
                self.idle = 58
        elif what.startswith('plug'):
            self.plugged = what[-1] if what[-1] in self.sc.get('usb', 'A') else None
        elif what == 'insert':
            knobs = self.sc['card'][min(self.inserts, len(self.sc['card']) - 1)]
            self.inserts += 1
            self.t.world(**dict(dict(card=1, open=0, power=1, spi_mode=0, pull=0, pull3=50, lock=1, t_out=3), **knobs))
        elif what == 'again in':
            self.t.world(card=1)
        elif what in ('remove', 'again'):
            self.t.world(card=0)
        elif what == 'press':
            if 'press' in self.sc:
                self.t.world(**self.sc['press'])
        elif what == 'after':
            if self.inserts < len(self.sc['card']):
                self.t.world(card=0)
            else:
                self.plugged = None
                self.t.close()

                def gone(*a): raise OSError('unplugged')
                self.t.write = self.t.read = gone
        elif what == 'unplug':
            self.plugged = None

    def disks(self):
        self.looks = getattr(self, 'looks', 0) + 1               # the reader is empty for a moment between two cards
        return {} if self.swap and self.looks - self.swap < 3 else {d['name']: d for d in self.reader_disks}

    def read_some(self, disk): return (8 << 20, 0.4, 'its files')
    def kernel_errors(self, disk, since): return self.sc.get('errors', [])
    def unmount(self, disk): return []
    def boards(self): return [(1, 2)] if self.plugged else []
    def load(self, which): return None
    def restart(self): pass

    def probe(self):
        if self.t is None or self.t.proc.poll() is not None:
            self.t = sdprobe.SimTransport(**(dict(card=1, pull3=50, lock=1, t_out=3) if 'left_in' in self.sc else dict(card=0)))
        sdprobe_t = self.t

        class Shared(sdprobe.Probe):                              # the session closes and reopens the port; the simulated board stays
            def close(self): pass
        return Shared(sdprobe_t)

    def bringup_check(self):                                      # a stand-in that asks the simulated card itself, in SPI mode
        hit = not self.sc.get('no_spi') and self.probe().spi()['cmd0']['r1'] == 1
        return {'card': hit, 'ok': hit, 'name': 'a stand-in'}


SIMDISK = {'name': 'sdz', 'size': 15523840 * 512, 'start': None, 'type': 'disk', 'rm': True, 'pttype': None, 'ptuuid': None, 'fstype': 'vfat', 'vendor': 'SIM', 'model': 'READER'}
SCENARIOS = {                       # what the hands do; words that must, and must not, be said (the card has board A's second card's pull-up and habits)
    'good': (dict(reader=[SIMDISK], card=[{}]),
             ['card 1: the reader sees 7.9 GB', 'board A is on USB', 'ok    lines', 'the card and all its lines work', 'the board reads card 1', 'own check: the card answers in SPI mode',
              'board A unplugged', 'board B: left out'], ['FAULT', 'PRESS']),
    'line_open': (dict(reader=[SIMDISK], card=[dict(open=1)]),
                  ['CLK (J504 tail 5, FPGA T15) rises as it does with the socket empty', 'PRESS', 'FAULT never on the card, pressed or not: CLK (J504 tail 5'], ['own check', 'FOUND']),
    'line_comes_when_pressed': (dict(reader=[SIMDISK], card=[dict(open=2), {}], press=dict(open=0)),
                                ['CMD (J504 tail 3, FPGA P12, R6503) rises as it does with the socket empty', 'FOUND CMD came on the card only during the pressing: a cracked joint',
                                 'insertion 2: the card and all its lines work'], ['never on the card']),
    'pull_ups': (dict(reader=[SIMDISK], card=[dict(pull=37, pull3=37)]),       # board A's first card, 2026-12-24
                 ['pull-ups of its own on CMD, DAT0', 'the card and all its lines work', 'own check: the card answers in SPI mode'], ['FAULT', 'PRESS', 'FOUND']),
    'not_clicked': (dict(reader=[SIMDISK], card=[dict(card=0), {}], press=dict(card=1, pull3=50)),
                    ['no line has a card on it', 'the card had not clicked in', 'insertion 2: the card and all its lines work'], ['a cracked joint']),
    'no_spi': (dict(reader=[SIMDISK], card=[{}], no_spi=1), ['the card and all its lines work', "own check fails (no answer to CMD0) on a card fresh"], ['FAULT', 'PRESS']),
    'no_supply': (dict(reader=[SIMDISK], card=[dict(power=0)]),
                  ['although CLK and CMD reach it: its supply', 'What is left is VDD, VSS or the card itself'], ['own check', 'FOUND', 'never on the card']),
    'card_left_in': (dict(reader=[], card=[{}], left_in=1),
                     ['no card was seen in the reader', 'a card is in J504 already, and it ANSWERS', 'the card and all its lines work'], ['rises as it does with the socket empty']),
    'both_boards': (dict(reader=[SIMDISK, dict(SIMDISK, size=31116288 * 512)], usb='AB', card=[{}]),
                    ['card 2: the reader sees 15.9 GB', 'board A, insertion 1: the card and all its lines work', 'board B, insertion 1: the card and all its lines work'], ['FAULT']),
}


def simulate(name, folder):
    sc, must, must_not = SCENARIOS[name]
    bench, say = SimBench(sc), Log(os.path.join(folder, 'sim_' + name), quiet=True)
    if name == 'both_boards':                                     # board B's hands start afresh
        inner = bench.hand

        def hand(what):
            if what == 'plug B':
                bench.inserts, bench.t = 0, None
            inner(what)
        bench.hand = hand
    t0 = time.time()
    crash = []
    try:
        visit(bench, say, ['A', 'B'])
    except Exception:
        import traceback
        crash = ['crashed: ' + traceback.format_exc()[-900:]]
    text = '\n'.join(say.lines)
    wrong = crash + ['lacks %r' % m for m in must if m not in text] + ['should not say %r' % m for m in must_not if m in text]
    return name, wrong, time.time() - t0, text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--boards', default='A,B')
    ap.add_argument('--skip-reader', action='store_true')
    ap.add_argument('--sim', metavar='SCENARIO', help='all, or one of: ' + ', '.join(SCENARIOS))
    ap.add_argument('--show', action='store_true', help='with --sim: print what the visit said')
    a = ap.parse_args()
    if a.sim:
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        sdprobe.build_sim()
        folder = tempfile.mkdtemp(prefix='sdvisit_sim_')
        names = list(SCENARIOS) if a.sim == 'all' else a.sim.split(',')
        with ThreadPoolExecutor(9) as ex:
            res = list(ex.map(lambda n: simulate(n, folder), names))
        for name, wrong, dt, text in res:
            if a.show or wrong:
                print('---- %s\n%s' % (name, text.replace('\a', '')))
            print('%s  %s (%.0f s)%s' % ('FAIL' if wrong else 'ok  ', name, dt, ''.join('\n      ' + w for w in wrong)))
        print('\n%d scenarios, %d failed' % (len(res), sum(bool(w) for _, w, _, _ in res)))
        return int(any(w for _, w, _, _ in res))
    for b in BIT.values():
        if not os.path.exists(b):
            raise SystemExit('missing: ' + b)
    folder = os.path.join(HERE, 'data', datetime.datetime.now().strftime('sdvisit_%Y%m%d_%H%M%S'))
    visit(Bench(), Log(folder), [b.strip().upper() for b in a.boards.split(',') if b.strip()], a.skip_reader)
    return 0


if __name__ == '__main__':
    sys.exit(main())
