#!/usr/bin/env python3
"""The microSD probe (rtl/sdprobe.v) from the PC: what is wrong between the FPGA and a card that does not answer.

    openFPGALoader -c ft2232 build/sdprobe.bit                  # into the FPGA only (never -f: the flash keeps bringup.bit)
    python3 host/sdprobe.py out --save ../../bringup/data/sdprobe_out.json     # the card OUT of J504: the lines alone
    python3 host/sdprobe.py in --against ../../bringup/data/sdprobe_out.json   # the card IN: the lines, then the card
    python3 host/sdprobe.py --sim                               # the same procedure against the RTL, through ten worlds

Four checks, the first two with or without a card:

  lines   every line released and read (each has a pull-up: all read high), then each one driven low in turn and
          all six read: a line stuck low or stuck high, two lines bridged.
  rise    each line held low, released, and the time it takes to read high again counted in 10 ns steps.  Through the
          board's 47 k (CLK: the pull-up inside the FPGA) that time is the line's capacitance: about 28 ns per pF.
          A line that never rises has no pull-up on it: its FPGA ball does not reach the board.  A line a card is on
          rises later than it does with the socket empty (a card's pin is 5-10 pF): compare `in` with `out`.
  native  the card's wake-up in native SD mode at 100 kHz: CMD0, CMD8, CMD55 + ACMD41 until ready, CMD2.  The answers
          come back on CMD, so this needs only CLK and CMD (and VDD, VSS).
  spi     CMD0 and CMD8 in SPI mode, as the bring-up design sends them, at 100 kHz: this needs DAT3 (chip select) and
          DAT0 (the answer) as well.

Nothing is written to the card.  `verdict()` turns the four into sentences that name the tail of J504, the resistor
and the FPGA ball (bringup/figs/microsd_tails.png).
"""
import argparse
import json
import os
import statistics
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ecp5bu                                                     # noqa: E402  (the transports and the bus's framing)

ID = 0x5D9B0BE1
F_CLK = 100e6
RISE_OWN = 3                        # cycles the timer counts on a line that rises at once (sim/tb_sdprobe.v, 0 pF)
NS_PER_PF = 0.6 * 47.0              # a 47 k pull-up to the input's threshold (about 1.5 V of 3.3 V): 28 ns per pF
REGS = dict(ID=0x00, VERSION=0x01, SCRATCH=0x02, PINS=0x03, RISE=0x04, PAT_ADDR=0x05, PAT_DATA=0x06, RUN=0x07, STEP=0x08,
            DUMP_LEN=0x7E, DUMP=0x7F)
LINES = ['clk', 'cmd', 'dat0', 'dat1', 'dat2', 'dat3']
CLK, CMD, DAT0, DAT1, DAT2, DAT3 = (1 << k for k in range(6))
# where each line is on the board: J504's tail (the card's pin number), the FPGA ball, the pull-up
WHERE = {'clk': ('tail 5', 'T15', None), 'cmd': ('tail 3', 'P12', 'R6503'), 'dat0': ('tail 7', 'T14', 'R6504'),
         'dat1': ('tail 8', 'T13', 'R6505'), 'dat2': ('tail 1', 'P13', 'R6501'), 'dat3': ('tail 2', 'N12', 'R6502')}


def crc7(bits):
    c = 0
    for b in bits:
        x = b ^ (c >> 6 & 1)
        c = (c << 1) & 0x7F
        if x:
            c ^= 0x09
    return c


def to_bits(data):
    return [(byte >> (7 - k)) & 1 for byte in data for k in range(8)]


def from_bits(bits):
    v = 0
    for b in bits:
        v = v << 1 | b
    return v


def frame(index, arg):
    """The 48 bits of a command, native or SPI: 01, the index, the argument, CRC-7, 1."""
    body = to_bits(bytes([0x40 | index]) + arg.to_bytes(4, 'big'))
    return body + [crc7(body) >> k & 1 for k in range(6, -1, -1)] + [1]


class Pattern:
    """Steps for Probe.play.  CLK is always driven and every clock is two steps, low then high; what the lines
    read at the end of the low step is what a host samples on the rising edge."""
    def __init__(self):
        self.steps = []

    def clock(self, cmd=1, cmd_drive=True, cs=None):
        """One clock.  cmd: the level on CMD (driven unless cmd_drive is False); cs: DAT3 driven to that level, or
        None to leave DAT3 to its pull-up.  Returns the index of the low step."""
        drive = CLK | (CMD if cmd_drive else 0) | (DAT3 if cs is not None else 0)
        level = DAT0 | DAT1 | DAT2 | (CMD if cmd else 0) | (DAT3 if cs in (None, 1) else 0)
        self.steps += [(level, drive), (level | CLK, drive)]
        return len(self.steps) - 2

    def idle(self, n, **kw):
        return [self.clock(**kw) for _ in range(n)]

    def send(self, index, arg, **kw):
        for b in frame(index, arg):
            self.clock(cmd=b, **kw)

    def listen(self, n, **kw):
        """n clocks with CMD released: the steps at which to read the answer."""
        return [self.clock(cmd=1, cmd_drive=False, **kw) for _ in range(n)]


class Probe:
    def __init__(self, transport):
        self.t = transport
        self.scale = getattr(transport, 'scale', 1.0)        # a simulated board's seconds per bench second
        self.step_s = getattr(transport, 'step_s', 5e-6)     # a pattern's step: 5 us, so a card's clock is 100 kHz

    def close(self): self.t.close()
    def __enter__(self): return self
    def __exit__(self, *a): self.close()

    # -- the bus -----------------------------------------------------------------------------------------------
    def wr(self, reg, val):
        self.t.write(ecp5bu._pack_w(REGS[reg], val))

    def rd(self, reg):
        self.t.write(ecp5bu._pack_r(REGS[reg]))
        return struct.unpack('<I', self.t.read(4))[0]

    def ident(self):
        self.t.write(b'\x00' * 5)                             # ends any half-sent write (regbus.v)
        self.t.sleep(0.2)
        self.t.flush()
        i = self.rd('ID')
        if i != ID:
            raise IOError('the board answers ID %08x, not the probe\'s %08x: load build/sdprobe.bit into the FPGA '
                          '(openFPGALoader -c ft2232 build/sdprobe.bit)' % (i, ID))
        self.wr('SCRATCH', 0xA5C33C5A)
        if self.rd('SCRATCH') != 0xA5C33C5A:
            raise IOError('the probe\'s scratch register does not read back')
        return {'id': '%08x' % i, 'version': '%08x' % self.rd('VERSION'), 'pll_lock': bool(self.rd('PINS') >> 24 & 1)}

    # -- the three engines ---------------------------------------------------------------------------------------
    def pins(self, level=None, drive=None):
        """Drive the lines of `drive` to `level` and release the rest (if given); the six pins as they read 5 ms
        later (a released line has risen through its pull-up long before)."""
        if level is not None:
            self.wr('PINS', (level & 0x3F) | (drive & 0x3F) << 8)
            self.t.sleep(5e-3)
        return self.rd('PINS') >> 16 & 0x3F

    def rise(self, line, low_s=16e-6):
        """Hold line (0-5) low for low_s, release it: the clock cycles (10 ns) until it reads high, less the timer's
        own; None if it never does (10.5 ms)."""
        self.wr('RISE', line | (max(8, int(low_s * F_CLK)) - 1) << 16)
        self.t.sleep(low_s / self.scale)
        for _ in range(200):
            v = self.rd('RISE')
            if not v >> 31:
                return None if v >> 30 & 1 else max(0, (v & 0xFFFFF) - RISE_OWN)
            self.t.sleep(2e-4 / self.scale)
        raise IOError('the rise timer never finished')

    def play(self, steps, step_s=None):
        """Play (level, drive) steps of step_s each; the six pins as read at the end of every step."""
        n = len(steps)
        step_s = step_s or self.step_s
        if not 0 < n <= 4096:
            raise ValueError('a pattern is 1 to 4096 steps, not %d' % n)
        self.wr('STEP', max(8, round(step_s * F_CLK)) - 1)
        self.wr('PAT_ADDR', 0)
        data = b''.join(ecp5bu._pack_w(REGS['PAT_DATA'], level | drive << 8) for level, drive in steps)
        for k in range(0, len(data), 500):                    # whole writes in each piece: one USB packet, no gap in a write
            self.t.write(data[k:k + 500])
        if self.rd('PAT_ADDR') != n % 4096:
            raise IOError('the pattern did not arrive whole (%d of %d steps)' % (self.rd('PAT_ADDR'), n))
        self.wr('RUN', (n - 1) << 16)
        self.t.sleep(n * step_s / self.scale)
        for _ in range(500):
            if not self.rd('RUN') & 1:
                break
            self.t.sleep(2e-4 / self.scale)
        else:
            raise IOError('the pattern never finished')
        self.wr('DUMP_LEN', n)
        self.t.write(ecp5bu._pack_r(REGS['DUMP']))
        return [w & 0x3F for w in struct.unpack('<%dI' % n, self.t.read(4 * n))]

    # -- the checks ------------------------------------------------------------------------------------------------
    def lines(self):
        """Every line released, then each driven low in turn: what all six read each time."""
        out = {'released': self.pins(0x3F, 0)}
        for k, name in enumerate(LINES):
            out['low_' + name] = self.pins(0x3F & ~(1 << k), 1 << k)
        self.pins(0x3F, 0)
        return out

    def rises(self, n=9):
        """Each line's rise time through its pull-up, ns (the median of n); None for a line that never rises."""
        self.pins(0x3F, 0)
        out = {}
        for k, name in enumerate(LINES):
            got = []
            for _ in range(n):
                c = self.rise(k)
                if c is None:
                    got = None
                    break
                got.append(c)
            out[name] = None if got is None else statistics.median(got) * 1e9 / F_CLK
        return out

    def _answer(self, cap, window, nbits):
        """The answer on CMD in the steps of `window`: None if CMD never went low, else a dict."""
        bits = [cap[s] >> 1 & 1 for s in window]
        if 0 not in bits:
            return None
        a = bits[bits.index(0):][:nbits]
        r = {'after_clocks': bits.index(0), 'bits': ''.join(map(str, a)), 'whole': len(a) == nbits}
        if not r['whole']:
            return r
        r['index'] = from_bits(a[2:8])
        if nbits == 48:
            r['value'] = from_bits(a[8:40])
            r['crc_ok'] = crc7(a[:40]) == from_bits(a[40:47])
        else:
            r['value'] = from_bits(a[8:128])
            r['crc_ok'] = crc7(a[8:128]) == from_bits(a[128:135])
        r['framed'] = a[1] == 0 and a[-1] == 1                 # from the card (bit 2 is 0), ended by a 1: an answer, not a line stuck low
        return r

    def native(self, step_s=None, tries=60):
        """The card's wake-up in native SD mode.  Needs CLK and CMD only."""
        self.pins(0x3F & ~CLK, CLK | CMD)                      # CLK low, CMD high, both driven; the data lines released
        p = Pattern()
        p.idle(128)                                            # more than the 74 a card wants, and it ends any half-heard command
        p.send(0, 0); p.idle(8)
        p.send(8, 0x1AA); w8 = p.listen(72)
        p.send(55, 0); w55 = p.listen(72)
        p.send(41, 0x40FF8000); w41 = p.listen(72)
        cap = self.play(p.steps, step_s)
        out = {'cmd8': self._answer(cap, w8, 48), 'cmd55': self._answer(cap, w55, 48), 'acmd41': self._answer(cap, w41, 48),
               'acmd41_tries': 1, 'ready': False, 'cid': None}
        r3 = out['acmd41']
        while r3 and r3.get('framed') and not r3['value'] >> 31 and out['acmd41_tries'] < tries:
            self.t.sleep(0.02)
            p = Pattern()
            p.idle(8); p.send(55, 0); p.listen(72)
            p.send(41, 0x40FF8000); w41 = p.listen(72)
            r3 = self._answer(self.play(p.steps, step_s), w41, 48)
            out['acmd41'] = r3
            out['acmd41_tries'] += 1
        out['ready'] = bool(r3 and r3.get('framed') and r3['value'] >> 31)
        if out['ready']:
            out['ocr'] = '%08x' % r3['value']
            p = Pattern()
            p.idle(8); p.send(2, 0); w2 = p.listen(160)
            r2 = self._answer(self.play(p.steps, step_s), w2, 136)
            if r2 and r2.get('framed'):
                cid = r2['value'].to_bytes(15, 'big')
                out['cid'] = {'maker': cid[0], 'oem': cid[1:3].decode('latin1'), 'name': cid[3:8].decode('latin1'),
                              'serial': '%08x' % int.from_bytes(cid[9:13], 'big'), 'crc_ok': r2['crc_ok']}
        self.pins(0x3F & ~CLK, CLK)
        return out

    def spi(self, step_s=None):
        """CMD0 and CMD8 in SPI mode: DAT3 is the chip select, DAT0 the answer."""
        self.pins(0x3F & ~CLK, CLK | CMD | DAT3)
        out = {}
        for name, index, arg, extra in (('cmd0', 0, 0, 0), ('cmd8', 8, 0x1AA, 4)):
            p = Pattern()
            p.idle(80 if index == 0 else 8, cs=1)
            p.idle(8, cs=0)
            p.send(index, arg, cs=0)
            w = p.idle(8 * 16, cs=0)
            p.idle(8, cs=1)
            cap = self.play(p.steps, step_s)
            seen = [from_bits([cap[s] >> 2 & 1 for s in w[k:k + 8]]) for k in range(0, len(w), 8)]
            hit = next((k for k, b in enumerate(seen) if not b & 0x80), None)
            out[name] = {'seen': bytes(seen).hex(), 'r1': None if hit is None else seen[hit],
                         'rest': None if hit is None else bytes(seen[hit + 1:hit + 1 + extra]).hex()}
        self.pins(0x3F & ~CLK, CLK)
        return out

    def check(self, card=True):
        out = {'ident': self.ident(), 'lines': self.lines(), 'rise_ns': self.rises()}
        if card:
            out['native'] = self.native()
            out['spi'] = self.spi()
        self.pins(0x3F, 0)
        return out


def where(name):
    tail, ball, res = WHERE[name]
    return '%s (J504 %s, FPGA %s%s)' % (name.upper(), tail, ball, ', ' + res if res else '')


def verdict(r, base=None):
    """What a check() result says, as sentences.  `base` is the result with the socket empty, for the rise times."""
    say = []
    ln = r['lines']
    bad = set()
    for k, name in enumerate(LINES):
        if not ln['released'] >> k & 1:
            bad.add(name)
            say.append('FAULT %s reads LOW when released: %s.' % (where(name),
                       'no pull-up reaches the pin (the ball, or %s), or it is shorted to ground' % WHERE[name][2] if k else
                       'shorted to ground (its pull-up is inside the FPGA)'))
        got = ln['low_' + name]
        if got >> k & 1:
            bad.add(name)
            say.append('FAULT %s cannot be pulled low by the FPGA: shorted to +3V3 (a solder bridge to J504 tail 4?).' % where(name))
        for j, other in enumerate(LINES):
            if j != k and not got >> j & 1 and ln['released'] >> j & 1:
                bad.add(name); bad.add(other)
                if j > k:
                    say.append('FAULT %s and %s move together: bridged.' % (where(name), where(other)))
    if not bad:
        say.append('ok    lines: all six read high when released; each can be pulled low alone; no two are bridged.')
    rs = r['rise_ns']
    for name in LINES:
        t = rs[name]
        if name in bad:
            continue
        if t is None:
            say.append('FAULT %s never rises after being held low: no pull-up on this pin, so the FPGA ball does not '
                       'reach the board (or the resistor is missing).' % where(name))
            bad.add(name)
        elif name != 'clk' and not 100 <= t <= 2500:
            say.append('ODD   %s rises in %.0f ns: %.0f pF through 47 k is outside anything a track and a card make.' % (where(name), t, t / NS_PER_PF))
    ok_rise = [n for n in LINES if rs[n] is not None and n not in bad]
    say.append('      rise times: ' + ', '.join('%s %s' % (n.upper(), 'never' if rs[n] is None else '%.0f ns' % rs[n]) for n in LINES)
               + '  (through 47 k that is about %s)' % ', '.join('%s %.0f pF' % (n.upper(), rs[n] / NS_PER_PF) for n in ok_rise if n != 'clk'))
    on_card = None
    if base is not None:
        on_card, off_card = [], []
        for name in ok_rise:
            b = base['rise_ns'].get(name)
            if b is None:
                continue
            d = rs[name] - b
            (on_card if d >= 40 else off_card if d <= 16 else []).append(name)
            if 16 < d < 40:
                say.append('ODD   %s rises %.0f ns later with the card in: too little to call.' % (where(name), d))
        if on_card:
            say.append('ok    the card loads %s (each rises 40 ns or more later than with the socket empty).' % ', '.join(n.upper() for n in on_card))
        for name in off_card:
            say.append('FAULT %s rises no later with the card in than with the socket empty: the line does not reach the '
                       'card (the tail\'s solder joint, or the spring inside J504).' % where(name))
    if 'native' not in r:
        return say
    nat, spi = r['native'], r['spi']
    answered = [k for k in ('cmd8', 'cmd55', 'acmd41') if nat[k] and nat[k].get('framed')]
    nat_any = bool(answered)
    noise = [k for k in ('cmd8', 'cmd55', 'acmd41') if nat[k] and not nat[k].get('framed')]
    spi_ok = spi['cmd0']['r1'] == 0x01
    if nat['ready']:
        cid = nat['cid']
        say.append('ok    native SD mode: the card answers CMD8, CMD55 and ACMD41 and is ready after %d (OCR %s)%s.'
                   % (nat['acmd41_tries'], nat.get('ocr'), '; its CID: maker 0x%02x, name %r, CRC %s' % (cid['maker'], cid['name'], 'right' if cid['crc_ok'] else 'WRONG') if cid else '; no CID'))
    elif nat_any:
        say.append('ODD   native SD mode: the card answers %s and is never ready after %d ACMD41: it is alive on CLK and CMD; read the bits.'
                   % (', '.join(answered), nat['acmd41_tries']))
    else:
        say.append('FAULT native SD mode: no answer on CMD to CMD8, CMD55 or ACMD41%s.'
                   % (' (CMD went low after %s, but not as an answer: %s...)' % (noise[0], nat[noise[0]]['bits'][:24]) if noise else ''))
    if spi_ok:
        say.append('ok    SPI mode: CMD0 answers 01%s.' % ('; CMD8 answers %02x %s' % (spi['cmd8']['r1'], spi['cmd8']['rest']) if spi['cmd8']['r1'] is not None else '; CMD8 gets no answer'))
    else:
        say.append('FAULT SPI mode: CMD0 gets %s (DAT0 gave %s).' % ('no answer' if spi['cmd0']['r1'] is None else 'R1 = %02x' % spi['cmd0']['r1'], spi['cmd0']['seen']))
    # the conclusion
    if bad:
        say.append('SO    the lines have the faults above: mend those first; what the card did means little until then.')
    elif nat['ready'] and spi_ok:
        say.append('SO    the card and all its lines work from this design: if the bring-up design still gets no answer, the fault is in that design or its bit stream.')
    elif nat_any and not spi_ok:
        say.append('SO    the card lives (CLK, CMD, VDD and VSS reach it) and SPI mode fails: DAT3 (the chip select, J504 tail 2) or DAT0 (the answer, tail 7) does not reach it'
                   + ('.' if base is None else ': see the rise times above.'))
    elif spi_ok:
        say.append('SO    the card answers in SPI mode and not in native mode: a card that has once been put in SPI mode stays there until its power is cycled.')
    elif on_card is None:
        say.append('SO    the card is silent in both modes; without a run with the socket empty (`out --save`) the rise times cannot say which line fails to reach it.')
    elif all(n in on_card for n in ('clk', 'cmd')):
        say.append('SO    the card is silent in both modes although CLK and CMD reach it: its supply (J504 tail 4 VDD, tail 6 VSS: a meter, CONFIGS 3c and 3e) or the card itself (a PC\'s reader, 3a).')
    else:
        say.append('SO    the card is silent in both modes and %s not reach it: that is why.' % ' and '.join(n.upper() + ' does' for n in ('clk', 'cmd') if n not in on_card))
    return say


# ---- the simulated board (sim/tb_sdprobe.v) ---------------------------------------------------------------------
OSS = os.environ.get('OSS_CAD_SUITE', '/home/jason/mudd/133electronics/icepi-zero-dac-adc/tools/oss-cad-suite')
KNOBS = {'card': 1, 'open': 2, 'ball': 3, 'bridge': 4, 'power': 5, 'nopull': 6, 'cb': 7, 'cc': 8}


def build_sim():
    vvp = os.path.join(TOP, 'build', 'tb_sdprobe.vvp')
    srcs = [os.path.join(TOP, f) for f in ('sim/tb_sdprobe.v', 'rtl/sdprobe.v', 'rtl/uart.v', 'rtl/regbus.v',
                                           'sim/ecp5_sim_models.v', 'sim/models2.v')]
    if not os.path.exists(vvp) or any(os.path.getmtime(f) > os.path.getmtime(vvp) for f in srcs):
        os.makedirs(os.path.dirname(vvp), exist_ok=True)
        tmp = '%s.%d' % (vvp, os.getpid())                    # whole or not at all: another run may be starting
        subprocess.check_call([os.path.join(OSS, 'bin', 'iverilog'), '-g2012', '-o', tmp, '-s', 'tb_sdprobe'] + srcs)
        os.replace(tmp, vvp)
    return vvp


class SimTransport(ecp5bu.Transport):
    """The pipes of sim/tb_sdprobe.v (the protocol of sim/tb_cosim.v; see host/cosim.py)."""
    scale = 1e-3                    # simulated seconds per bench second
    step_s = 1e-6                   # patterns five times faster than on the board (the models do not mind): shorter runs

    def __init__(self, **knobs):
        vvp = build_sim()
        self.dir = tempfile.mkdtemp(prefix='sdprobe_sim_')
        self.cmd_path, self.resp_path = os.path.join(self.dir, 'cmd'), os.path.join(self.dir, 'resp')
        os.mkfifo(self.cmd_path); os.mkfifo(self.resp_path)
        self.log = open(os.path.join(self.dir, 'vvp.log'), 'w')
        self.proc = subprocess.Popen([os.path.join(OSS, 'bin', 'vvp'), '-n', vvp, '+cmd=' + self.cmd_path, '+resp=' + self.resp_path],
                                     cwd=TOP, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(600):                                  # the pipe opens once the simulator has opened its end
            try:
                fd = os.open(self.cmd_path, os.O_WRONLY | os.O_NONBLOCK)
                break
            except OSError:
                if self.proc.poll() is not None:
                    raise IOError('the simulator did not start (see %s)' % self.log.name)
                time.sleep(0.05)
        else:
            raise IOError('the simulator never opened its command pipe (see %s)' % self.log.name)
        os.set_blocking(fd, True)
        self.cmd = os.fdopen(fd, 'w')
        self.resp = open(self.resp_path, 'r')
        self.world(**knobs)
        self.sleep(0.5)                                       # the PLL locks

    def world(self, **knobs):
        for k, v in knobs.items():
            self.cmd.write('K %d %g\n' % (KNOBS[k], v))
        self.sleep(0.01)

    def _line(self):
        s = self.resp.readline()
        if not s:
            raise IOError('the simulator stopped (see %s)' % self.log.name)
        return s.strip()

    def write(self, data):
        self.cmd.write(''.join('S %02x\n' % b for b in data))

    def read(self, n):
        self.cmd.write('R %d\n' % n); self.cmd.flush()
        out = bytearray()
        for _ in range(n):
            s = self._line()
            if s == 'TO':
                raise IOError('probe (simulated): wanted %d bytes, got %d' % (n, len(out)))
            out.append(int(s, 16))
        return bytes(out)

    def sleep(self, seconds):
        self.cmd.write('W %d\n' % max(1, int(seconds * self.scale * 1e9)))

    def time(self):
        self.cmd.write('T\n'); self.cmd.flush()
        return float(self._line()) * 1e-9 / self.scale

    def flush(self):
        self.cmd.write('F\n'); self.cmd.flush()

    def close(self):
        try:
            self.cmd.write('E\n'); self.cmd.flush()
            self.proc.wait(timeout=20)
        except Exception:
            self.proc.kill()
        for f in (self.cmd, self.resp, self.log):
            try: f.close()
            except Exception: pass
        if self.proc.returncode == 0:
            import shutil
            shutil.rmtree(self.dir, ignore_errors=True)


# the worlds of the self-test: the knobs, and words its verdict must (and must not) hold
WORLDS = [
    ('a good card', dict(card=1), ['ok    lines', 'the card loads CLK, CMD, DAT0, DAT1, DAT2, DAT3', 'ready after 3', "name 'SIMSD', CRC right",
                                   'SPI mode: CMD0 answers 01; CMD8 answers 01 000001aa', 'the card and all its lines work'], ['FAULT']),
    ('a card with no supply (an open VDD or VSS tail)', dict(card=1, power=0),
     ['ok    lines', 'the card loads CLK, CMD', 'FAULT native', 'FAULT SPI', 'although CLK and CMD reach it: its supply'], []),
    ('CLK open at the socket (tail 5 or its spring)', dict(card=1, open=1),
     ['FAULT CLK (J504 tail 5, FPGA T15) rises no later with the card in', 'the card loads CMD', 'FAULT native', 'CLK does not reach it'], ['ok    native']),
    ('CMD open at the socket (tail 3 or its spring)', dict(card=1, open=2),
     ['FAULT CMD (J504 tail 3, FPGA P12, R6503) rises no later', 'FAULT native', 'FAULT SPI', 'CMD does not reach it'], []),
    ('DAT0 open at the socket (tail 7)', dict(card=1, open=4),
     ['FAULT DAT0 (J504 tail 7, FPGA T14, R6504) rises no later', 'ok    native', 'FAULT SPI', 'the card lives'], []),
    ('the FPGA ball of CMD not soldered (P12)', dict(card=1, ball=2),
     ['FAULT CMD (J504 tail 3, FPGA P12, R6503) reads LOW when released', 'FAULT native', 'mend those first'], ['ok    lines']),
    ('a solder bridge from CMD to +3V3', dict(card=1, bridge=1),
     ['FAULT CMD (J504 tail 3, FPGA P12, R6503) cannot be pulled low', 'FAULT native', 'mend those first'], ['ok    lines']),
    ('a solder bridge from DAT0 to CLK', dict(card=1, bridge=2),
     ['FAULT CLK (J504 tail 5, FPGA T15) and DAT0 (J504 tail 7, FPGA T14, R6504) move together: bridged', 'mend those first'], ['ok    lines']),
    ('R6504 (DAT0\'s pull-up) missing', dict(card=1, nopull=4),
     ['FAULT DAT0 (J504 tail 7, FPGA T14, R6504) reads LOW when released'], ['ok    lines']),
]


def selftest(only=None, jobs=6):
    from concurrent.futures import ThreadPoolExecutor

    def run(knobs, card=True):
        with Probe(SimTransport(**knobs)) as p:
            return p.check(card=card)
    worlds = [w for w in WORLDS if not only or only in w[0]]
    build_sim()                                               # once, before the simulators start side by side
    with ThreadPoolExecutor(jobs) as ex:                      # each world is its own simulator
        f_base = ex.submit(run, dict(card=0), False)
        futures = [ex.submit(run, w[1]) for w in worlds]
        base = f_base.result()
        results = [f.result() for f in futures]
    print('the socket empty:')
    for s in verdict(base):
        print('    ' + s)
    failed = 0
    if not all(t is not None and t > 100 for t in base['rise_ns'].values()) or base['lines']['released'] != 0x3F:
        failed += 1
        print('  FAIL: the empty socket\'s lines are not all high with a rise time')
    for (name, knobs, must, must_not), r in zip(worlds, results):
        text = verdict(r, base)
        missing = [m for m in must if not any(m in s for s in text)]
        extra = [m for m in must_not if any(m in s for s in text)]
        print('%s  %s' % ('FAIL' if missing or extra else 'ok  ', name))
        for s in text:
            print('    ' + s)
        for m in missing:
            print('  FAIL: the verdict lacks %r' % m)
        for m in extra:
            print('  FAIL: the verdict should not say %r' % m)
        failed += bool(missing or extra)
    print('\n%d worlds, %d failed' % (len(worlds) + 1, failed))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', nargs='?', choices=['out', 'in'], help='out: the socket empty (lines and rise times only); in: a card in (all four checks)')
    ap.add_argument('--port', default='auto', help="the FT2232H's channel B (default: found under /dev/serial/by-id)")
    ap.add_argument('--save', help='write the result to this JSON file')
    ap.add_argument('--against', help='the JSON of an `out` run: the rise times are compared with it')
    ap.add_argument('--sim', action='store_true', help='run the procedure against rtl/sdprobe.v in iverilog, through its worlds; no board')
    ap.add_argument('--only', help='with --sim: only the worlds whose name holds this')
    a = ap.parse_args()
    if a.sim:
        return selftest(a.only)
    if not a.what:
        ap.error('say `out` (the socket empty) or `in` (a card in), or --sim')
    base = json.load(open(a.against)) if a.against else None
    with Probe(ecp5bu.SerialTransport(a.port)) as p:
        r = p.check(card=a.what == 'in')
    r['card'] = a.what
    r['time'] = subprocess.check_output(['date', '+%F %T']).decode().strip()
    if a.save:
        with open(a.save, 'w') as f:
            json.dump(r, f, indent=1)
    print('probe %(id)s version %(version)s, PLL %(lock)s; %(time)s; the card %(what)s' % dict(
        id=r['ident']['id'], version=r['ident']['version'], lock='locked' if r['ident']['pll_lock'] else 'NOT LOCKED', time=r['time'],
        what='IN' if a.what == 'in' else 'OUT'))
    for s in verdict(r, base):
        print(s)
    return 0


if __name__ == '__main__':
    sys.exit(main())
