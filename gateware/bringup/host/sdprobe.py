#!/usr/bin/env python3
"""The microSD probe (rtl/sdprobe.v) from the PC: what is wrong between the FPGA and a card that does not answer.

    openFPGALoader -c ft2232 build/sdprobe.bit                  # into the FPGA only (never -f: the flash keeps bringup.bit)
    python3 host/sdprobe.py out --save ../../bringup/data/sdprobe_out.json     # the card OUT of J504: the lines alone
    python3 host/sdprobe.py in --against ../../bringup/data/sdprobe_out.json   # the card IN: the lines, then the card
    python3 host/sdprobe.py card                                # a card that answers: only the host (data at 25 and 50 MHz)
    python3 host/sdprobe.py --sim                               # the same procedure against the RTL, through 20 worlds

Five checks, the first two with or without a card:

  lines   every line released and read (each has a pull-up: all read high), then each one driven low in turn and
          all six read: a line stuck low or stuck high, two lines bridged.
  rise    each line held low, released, and the time it takes to read high again counted in 10 ns steps.  Through the
          board's 47 k (CLK: the pull-up inside the FPGA) that time is the line's capacitance: about 28 ns per pF.
          A line that never rises has no pull-up on it: its FPGA ball does not reach the board.  A line a card is on
          changes its time against the socket empty: later by the card's 5-10 pF, or EARLIER where the card has a
          pull-up of its own (measured 2026-12-24: one card on all five lines, one on DAT3 alone; CLK has none, so it
          is always later).  Compare `in` with `out`.  A line whose data come with right CRCs is good whatever its time.
  native  the card's wake-up in native SD mode at 100 kHz: CMD0, CMD8, CMD55 + ACMD41 until ready, CMD2.  The answers
          come back on CMD, so this needs only CLK and CMD (and VDD, VSS).
  spi     CMD0 and CMD8 in SPI mode, as the bring-up design sends them, at 100 kHz: this needs DAT3 (chip select) and
          DAT0 (the answer) as well.  After `native` its silence says nothing: a card keeps the mode it came up in until
          its power goes.  A fair SPI test is a card fresh from its power, before anything else speaks to it.

  host    (2026-12-24, between native and spi) a real host in the FPGA (rtl/sd_host.v): the card brought to its
          transfer state at 400 kHz, then data: its SCR and block 0 on DAT0 alone, block 0 and eight more on all
          four lines at 25 MHz at each sampling point (a CRC-16 per line: a data line that fails is named), then
          50 MHz if the card has high speed.  `card` runs this alone.

Nothing is written to the card unless --write-back is given: then its last block is written with its own bytes.
`verdict()` turns the checks into sentences that name the tail of J504, the resistor and the FPGA ball
(bringup/figs/microsd_tails.png).
"""
import argparse
import json
import os
import random
import re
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
            HOST_CTL=0x10, HOST_ARG=0x11, HOST_CMD=0x12, HOST_STAT=0x13, HOST_RESP0=0x14, HOST_RESP1=0x15, HOST_RESP2=0x16,
            HOST_RESP3=0x17, HOST_RESP4=0x18, WBUF_ADDR=0x19, WBUF_DATA=0x1A, DUMP_SEL=0x1B, DUMP_LEN=0x7E, DUMP=0x7F)
REGS.update((n, 0x20 + k) for k, n in enumerate(
    'ST_CTL ST_FIRST ST_COUNT ST_CHUNK ST_PERIOD ST_THRESH ST_SEL ST_WRITTEN ST_TICKS ST_LEVEL ST_MAXLEVEL ST_MAXBLK ST_MAXBLK_AT '
    'ST_MAXSTOP ST_MAXSTOP_AT ST_NOVER ST_HIST ST_LOG_AT ST_LOG_LEN ST_NCMDS ST_STATUS'.split()))
STREAM_VERSION = 0x20261225         # the first with the recorder's writing (rtl/sd_stream.v)
WHY = {0: None, 1: 'CMD25 got no good response', 2: 'the card did not take a block', 3: 'the card kept DAT0 low (or gave no verdict) for 2.7 s',
       4: 'CMD12 got no good response', 5: 'an error bit in the card\'s status after CMD12'}
HOST_VERSION = 0x20261224           # the first bit stream with the host (rtl/sd_host.v)
R1_ERRORS = 0xFDF98008              # the bits of a card's status that are errors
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
        self.cs = None

    def clock(self, cmd=1, cmd_drive=True, cs=None):
        """One clock.  cmd: the level on CMD (driven unless cmd_drive is False); cs: DAT3 driven to that level, or
        None to leave DAT3 to its pull-up.  Returns the index of the low step.  DAT3 never moves together with
        CLK: when cs changes, CLK first stays low for one more step (a chip select that falls with the clock
        leaves a card to guess whether that edge counts)."""
        drive = CLK | (CMD if cmd_drive else 0) | (DAT3 if cs is not None else 0)
        level = DAT0 | DAT1 | DAT2 | (CMD if cmd else 0) | (DAT3 if cs in (None, 1) else 0)
        if self.steps and cs != self.cs:
            self.steps.append(self.steps[-2])
        self.cs = cs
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


def stream_block(b):
    """What rtl/sd_stream.v writes into block b."""
    out = bytearray()
    for w in range(128):
        x = (b ^ w << 25 ^ 0x9E3779B9) & 0xFFFFFFFF
        x ^= x << 13 & 0xFFFFFFFF
        x ^= x >> 17
        x ^= x << 5 & 0xFFFFFFFF
        out += x.to_bytes(4, 'little')
    return bytes(out)


def bucket(cycles):
    """The histogram bucket of a pause (rtl/sd_stream.v), and a bucket's shortest pause in cycles."""
    top = max(0, cycles.bit_length() - 1)
    return top * 4 + ((cycles << 31 - top) >> 29 & 3)


def bucket_from(k):
    return (4 + k % 4) * 2.0 ** (k // 4 - 2)


def percentile(hist, q):
    """The pause (in seconds, the upper end of its bucket) that a fraction q of all pauses do not exceed."""
    total, n = sum(hist.values()), 0
    for k in sorted(hist):
        n += hist[k]
        if n >= q * total:
            return bucket_from(k + 1) / F_CLK


def ticks_on(turns, last, now):
    """The 32-bit tick counter followed past its end: (times round, the count), given the count read before."""
    return turns + (now < last), now


def best_phase(clean, period):
    """The middle of the longest run of clean sampling points; they go round the clock's period (in cycles, 8 at most
    are tried).  None if none is clean."""
    n = min(period, 8)
    ok = [k in clean for k in range(n)]
    if not any(ok):
        return None
    if all(ok):
        return min(1, n - 1)
    best = None
    for start in range(n):
        if ok[start] and not ok[start - 1]:
            length = 0
            while ok[(start + length) % n]:
                length += 1
            if best is None or length > best[0]:
                best = (length, (start + (length - 1) // 2) % n)
    return best[1]


class Probe:
    def __init__(self, transport):
        self.t = transport
        self.scale = getattr(transport, 'scale', 1.0)        # a simulated board's seconds per bench second
        self.step_s = getattr(transport, 'step_s', 5e-6)     # a pattern's step: 5 us, so a card's clock is 100 kHz
        self.div_slow = getattr(transport, 'div_slow', 124)  # the host's clock while a card starts: 400 kHz
        self.h = dict(en=False, wide=False, phase=1, div=self.div_slow, blen=512)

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

    # -- the host (rtl/sd_host.v): the card in native SD mode, with data, at speed ---------------------------------
    def host(self, **kw):
        """Set the host: en (it has the six lines and CLK runs), wide (four data lines), phase (the sampling point,
        cycles after CLK rises), div (CLK's half period in cycles less one), blen (bytes in a block)."""
        self.h.update(kw)
        h = self.h
        self.wr('HOST_CTL', int(h['en']) | int(h['wide']) << 1 | h['phase'] << 4 | h['div'] << 8 | h['blen'] << 16)

    def cmd(self, index, arg=0, resp=1, busy=False, data=0):
        """One command: resp 0 none, 1 48 bits, 2 136 bits; busy: wait while DAT0 is low after it; data 1 reads a
        block, 2 writes the write buffer.  What came of it, the response's value among it."""
        h = self.h
        self.wr('HOST_ARG', arg)
        self.wr('HOST_CMD', index | resp << 6 | int(busy) << 8 | data << 9)
        period = 2 * (h['div'] + 1) / F_CLK
        clocks = 48 + 16 + (0, 48, 136)[resp] + (8 * h['blen'] // (4 if h['wide'] else 1) + 32 if data else 0)
        self.t.sleep(clocks * period / self.scale)
        poll = max(5e-6, 20 * period)
        for _ in range(3000):
            st = self.rd('HOST_STAT')
            if not st & 1:
                break
            self.t.sleep(poll / self.scale)
        else:
            raise IOError('the host never finished CMD%d' % index)
        out = dict(index=index, no_response=bool(st >> 1 & 1), crc_bad=bool(st >> 2 & 1), dat_timeout=bool(st >> 3 & 1),
                   dat_crc_bad=st >> 4 & 15, wr_status=st >> 8 & 7, end_bad=bool(st >> 11 & 1))
        if resp == 0:
            out['no_response'] = False
        elif not out['no_response']:
            w = 0
            for k in range(2 if resp == 1 else 5):
                w |= self.rd('HOST_RESP%d' % k) << 32 * k
            out['rindex'] = w >> (40 if resp == 1 else 128) & 0x3F
            out['value'] = w >> 8 & ((1 << (32 if resp == 1 else 120)) - 1)
        return out

    def data_in(self, index, arg, n=512, fetch=True, app=None):
        """A command that brings n bytes back on the data lines (app: the card's address, for an ACMD)."""
        self.host(blen=n)
        if app is not None:
            self.cmd(55, app << 16)
        r = self.cmd(index, arg, data=1)
        r['clean'] = not (r['no_response'] or r['crc_bad'] or r['dat_timeout'] or r['dat_crc_bad'] or r['end_bad'])
        data = None
        if fetch and not r['no_response'] and not r['dat_timeout']:
            words = (n + 3) // 4
            self.wr('DUMP_SEL', 1)
            self.wr('DUMP_LEN', words)
            self.t.write(ecp5bu._pack_r(REGS['DUMP']))
            data = self.t.read(4 * words)[:n]
            self.wr('DUMP_SEL', 0)
        return r, data

    def data_out(self, index, arg, data):
        """A command that sends a block: the card's verdict is wr_status (2: taken, 5: its CRC wrong, 6: write error)."""
        self.host(blen=len(data))
        padded = data + bytes(-len(data) % 4)
        self.wr('WBUF_ADDR', 0)
        blob = b''.join(ecp5bu._pack_w(REGS['WBUF_DATA'], int.from_bytes(padded[k:k + 4], 'little')) for k in range(0, len(padded), 4))
        for k in range(0, len(blob), 500):
            self.t.write(blob[k:k + 500])
        if self.rd('WBUF_ADDR') != len(padded) // 4 % 128:
            raise IOError('the block to write did not arrive whole')
        r = self.cmd(index, arg, data=2)
        r['taken'] = not (r['no_response'] or r['dat_timeout'] or r['end_bad']) and r['wr_status'] == 2
        return r

    def card_up(self, tries=300):
        """The card from CMD0 to the transfer state, on CLK and CMD alone, at the start-up clock."""
        out = {'failed': None}
        self.pins(0x3F, 0)
        self.host(en=True, wide=False, phase=1, div=self.div_slow, blen=512)
        period = 2 * (self.div_slow + 1) / F_CLK
        self.t.sleep(200 * period / self.scale)               # more than the 74 clocks a card wants first
        self.cmd(0, 0, resp=0)
        r = self.cmd(8, 0x1AA)
        out['v2'] = not r['no_response'] and not r['crc_bad'] and r['value'] & 0xFFF == 0x1AA
        for n in range(1, tries + 1):
            r55 = self.cmd(55, 0)
            r = self.cmd(41, 0x40FF8000 if out['v2'] else 0x00FF8000)      # R3: no CRC in it
            if r['no_response'] or r['value'] >> 31:
                break
            self.t.sleep(0.01)
        out['acmd41_tries'] = n
        if r['no_response']:
            out['failed'] = 'ACMD41 gets no response (CMD55: %s)' % ('no response' if r55['no_response'] else 'status %08x' % r55['value'])
            return out
        out['ocr'] = '%08x' % r['value']
        if not r['value'] >> 31:
            out['failed'] = 'the card is not ready after %d ACMD41 (OCR %s)' % (n, out['ocr'])
            return out
        out['ccs'] = bool(r['value'] >> 30 & 1)                # block addresses (SDHC, SDXC) or byte addresses
        r = self.cmd(2, 0, resp=2)
        if r['no_response']:
            out['failed'] = 'CMD2 (the CID) gets no response'
            return out
        cid = r['value'].to_bytes(15, 'big')
        out['cid'] = {'hex': cid.hex(), 'maker': cid[0], 'oem': cid[1:3].decode('latin1'), 'name': cid[3:8].decode('latin1'),
                      'serial': '%08x' % int.from_bytes(cid[9:13], 'big'), 'date': '%d-%02d' % (2000 + (cid[13] & 0xF) * 16 + (cid[14] >> 4), cid[14] & 0xF),
                      'crc_ok': not r['crc_bad']}
        r = self.cmd(3, 0)
        if r['no_response'] or r['crc_bad']:
            out['failed'] = 'CMD3 (the card\'s address) gets %s' % ('no response' if r['no_response'] else 'a response with a wrong CRC')
            return out
        out['rca'] = rca = r['value'] >> 16
        r = self.cmd(9, rca << 16, resp=2)
        if not r['no_response']:
            csd = r['value']                                   # bits 127..8 of the register
            out['csd'] = '%030x' % csd
            if csd >> 118 == 1:                                # version 2: C_SIZE in bits 69..48
                out['blocks'] = ((csd >> 40 & 0x3FFFFF) + 1) * 1024
            elif csd >> 118 == 0:                              # version 1: C_SIZE 73..62, its multiplier 49..47, the block length 83..80
                out['blocks'] = ((csd >> 54 & 0xFFF) + 1) << ((csd >> 39 & 7) + 2 + (csd >> 72 & 0xF) - 9)
        r = self.cmd(7, rca << 16, busy=True)
        if r['no_response'] or r['dat_timeout']:
            out['failed'] = 'CMD7 (select) %s' % ('gets no response' if r['no_response'] else 'leaves DAT0 low: the card stays busy (or DAT0 is held low)')
            return out
        out['locked'] = bool(r['value'] >> 25 & 1)
        self.cmd(16, 512)
        return out

    def scan(self, arg, period):
        """Block `arg` read once at each sampling point of the clock's period: what was wrong each time."""
        out = {}
        for ph in range(min(period, 8)):
            self.host(phase=ph)
            r, _ = self.data_in(17, arg, 512, fetch=False)
            out[ph] = {'crc_bad': r['dat_crc_bad'], 'cmd_bad': r['no_response'] or r['crc_bad'], 'timeout': r['dat_timeout'], 'end_bad': r['end_bad']}
            if not r['clean']:
                self.t.sleep(2e-3 / self.scale)                 # whatever the card was still sending has ended
        return out

    def run_blocks(self, addr, first, count):
        """Blocks first..first+count-1 read: how many, and how many times each line's CRC (or anything else) was wrong."""
        out = {'blocks': count, 'crc_bad': [0, 0, 0, 0], 'other_bad': 0}
        for lba in range(first, first + count):
            r, _ = self.data_in(17, addr(lba), 512, fetch=False)
            for k in range(4):
                out['crc_bad'][k] += r['dat_crc_bad'] >> k & 1
            out['other_bad'] += r['no_response'] or r['crc_bad'] or r['dat_timeout'] or r['end_bad']
        return out

    def write_check(self, addr, lba, data):
        """Write `data` to block lba and read it back."""
        w = self.data_out(24, addr(lba), data)
        st = self.cmd(13, self.rca << 16)
        r, back = self.data_in(17, addr(lba), 512)
        return {'block': lba, 'taken': w['taken'], 'wr_status': w['wr_status'], 'timeout': w['dat_timeout'], 'no_response': w['no_response'],
                'status_after': None if st['no_response'] else '%08x' % st['value'], 'read_clean': r['clean'], 'same': back == data}

    # -- the recorder's writing (rtl/sd_stream.v): IT OVERWRITES THE CARD -----------------------------------------------
    def stream(self, first, count, chunk=0, period=0, thresh=1000000, progress=None, poll_s=1.0, stop_after=None, buckets=range(128)):
        """Write `count` blocks from block `first` with CMD25, `chunk` to a command (0: all in one), a block's worth of data
        arriving every `period` cycles of 10 ns (0: always there).  The card is up, on four lines (Probe.card(keep=True)).
        What came of it: the pauses in seconds, the peak of the ring in blocks."""
        for reg, v in (('ST_FIRST', first), ('ST_COUNT', count), ('ST_CHUNK', chunk), ('ST_PERIOD', period), ('ST_THRESH', thresh)):
            self.wr(reg, v)
            if self.rd(reg) != v & 0xFFFFFFFF:
                raise IOError('%s does not read back' % reg)
        self.wr('ST_CTL', 1)
        quiet, before = 0, -1
        turns, tick = 0, 0                                   # ST_TICKS comes round to 0 every 2**32 * 128 cycles, 91.6 minutes
        while True:
            self.t.sleep(poll_s)
            ctl = self.rd('ST_CTL')
            turns, tick = ticks_on(turns, tick, self.rd('ST_TICKS'))
            w = self.rd('ST_WRITTEN')
            if progress:
                progress(w, self.rd('ST_MAXBLK') / F_CLK, self.rd('ST_MAXLEVEL'))
            if ctl & 2:
                break
            if not ctl & 1:
                raise IOError('the writing never started')
            if stop_after is not None and w >= stop_after:
                self.wr('ST_CTL', 2)
            quiet, before = (quiet + 1 if w == before else 0), w
            if quiet * poll_s > 30:
                raise IOError('nothing written for 30 s, and no end')
        why = ctl >> 4 & 7
        turns, tick = ticks_on(turns, tick, self.rd('ST_TICKS'))
        out = dict(first=first, asked=count, chunk=chunk, period=period, written=self.rd('ST_WRITTEN'), seconds=(turns * 2 ** 32 + tick) * 128 / F_CLK,
                   failed=WHY.get(why, why), verdict=ctl >> 8 & 7 if why == 2 else None, status='%08x' % self.rd('ST_STATUS'), commands=self.rd('ST_NCMDS'),
                   ring_peak=self.rd('ST_MAXLEVEL'), longest_block=self.rd('ST_MAXBLK') / F_CLK, longest_block_at=self.rd('ST_MAXBLK_AT'),
                   longest_stop=self.rd('ST_MAXSTOP') / F_CLK, longest_stop_at=self.rd('ST_MAXSTOP_AT'), over=self.rd('ST_NOVER'), thresh=thresh / F_CLK)
        hist = {}
        for k in buckets:
            self.wr('ST_SEL', k)
            n = self.rd('ST_HIST')
            if n:
                hist[k] = n
        out['hist'] = hist                                   # bucket k: pauses of (4 + k % 4) * 2 ** (k // 4 - 2) cycles up to the next bucket's
        log = []
        for k in range(min(out['over'], 1024)):
            self.wr('ST_SEL', k)
            a, n = self.rd('ST_LOG_AT'), self.rd('ST_LOG_LEN')
            log.append(('stop' if a >> 31 else 'block', a & 0x7FFFFFFF, n / F_CLK))
        out['log'] = log
        return out

    def verify(self, addr, blocks):
        """Blocks read back one by one: those that do not hold what rtl/sd_stream.v writes there."""
        bad = []
        for b in blocks:
            r, d = self.data_in(17, addr(b), 512)
            if not r['clean'] or d != stream_block(b):
                bad.append((b, 'read wrong' if not r['clean'] else 'holds something else'))
        return bad

    def card(self, write_back=False, exercise=False, blocks=8, keep=False):
        """The card brought up and its data lines tried: DAT0 alone, then all four at 25 MHz at every sampling point,
        then at 50 MHz if the card has high speed.  write_back: the card's last block written with its own bytes.
        exercise (the simulation's self-test): blocks 5 and 6 written with a pattern, on four lines and on one.
        keep: leave the card up and the host on, at the speed reached."""
        out = {'up': self.card_up(), 'failed': None}
        try:
            if out['up']['failed']:
                out['failed'] = out['up']['failed']
                return out
            self.rca = rca = out['up']['rca']
            ccs = out['up']['ccs']
            addr = lambda lba: lba if ccs else lba * 512

            r, scr = self.data_in(51, 0, 8, app=rca)           # the SCR: 8 bytes on DAT0, still at the start-up clock
            out['scr'] = {'clean': r['clean'], 'timeout': r['dat_timeout'], 'hex': scr.hex() if scr else None}
            if not r['clean']:
                out['failed'] = 'one data line: ' + ('no data comes back on DAT0' if r['dat_timeout'] else
                                                     'the SCR arrives with a wrong CRC' if r['dat_crc_bad'] else 'ACMD51 is not answered right')
                return out
            four = bool(scr[1] & 4)
            self.host(div=1, phase=1)                          # 25 MHz
            r, b1 = self.data_in(17, addr(0), 512)
            out['one_line'] = {'clean': r['clean'], 'timeout': r['dat_timeout'], 'crc_bad': r['dat_crc_bad'],
                               'ends_55aa': bool(b1) and b1[510:] == b'\x55\xaa', 'block0': b1.hex() if b1 else None}
            if exercise and r['clean']:
                out['write_one_line'] = self.write_check(addr, 6, bytes((k * 29 + 7) & 0xFF for k in range(512)))
            if not four:
                out['failed'] = 'the card\'s SCR (%s) does not list four data lines' % scr.hex()
                return out
            self.cmd(55, rca << 16)
            r = self.cmd(6, 2)                                 # ACMD6: four data lines
            if r['no_response'] or r['crc_bad'] or r['value'] & R1_ERRORS:
                out['failed'] = 'ACMD6 (four data lines) is not taken'
                return out
            self.host(wide=True)
            sc = self.scan(addr(0), 4)
            f = {'scan': sc, 'clean': [ph for ph, v in sc.items() if not any(v.values())]}
            f['phase'] = best_phase(f['clean'], 4)
            heard = [v for v in sc.values() if not v['cmd_bad'] and not v['timeout']]
            f['dead_lines'] = [k for k in range(4) if heard and all(v['crc_bad'] >> k & 1 for v in heard)]
            out['four_lines'] = f
            if f['phase'] is not None:
                self.host(phase=f['phase'])
                r, b4 = self.data_in(17, addr(0), 512)
                f['same_as_one_line'] = b4 == b1
                f['more'] = self.run_blocks(addr, 1, blocks)
                if exercise:
                    out['write_four_lines'] = self.write_check(addr, 5, bytes((k * 37 + 11) & 0xFF for k in range(512)))
                if write_back and out['up'].get('blocks'):
                    last = out['up']['blocks'] - 1
                    r, own = self.data_in(17, addr(last), 512)
                    out['write_back'] = self.write_check(addr, last, own) if r['clean'] else {'block': last, 'taken': False, 'read_clean': False}
                r, sw = self.data_in(6, 0x00FFFFF1, 64)        # CMD6, asking only: is function 1 of group 1 (high speed) there?
                hs = {'asked': r['clean'], 'answered': not r['no_response'], 'offered': bool(r['clean'] and sw[13] & 2), 'switched': False}
                if hs['offered']:
                    r, sw = self.data_in(6, 0x80FFFFF1, 64)
                    hs['switched'] = bool(r['clean'] and sw[16] & 0xF == 1)
                if hs['switched']:
                    self.t.sleep(1e-4 / self.scale)
                    self.host(div=0)                           # 50 MHz
                    hs['scan'] = sc = self.scan(addr(0), 2)
                    hs['clean'] = [ph for ph, v in sc.items() if not any(v.values())]
                    hs['phase'] = best_phase(hs['clean'], 2)
                    if hs['phase'] is not None:
                        self.host(phase=hs['phase'])
                        hs['more'] = self.run_blocks(addr, 1, blocks)
                        if exercise:
                            out['write_50'] = self.write_check(addr, 7, bytes((k * 53 + 3) & 0xFF for k in range(512)))
                out['high_speed'] = hs
            return out
        finally:
            if not keep:
                self.release()

    def release(self):
        self.host(en=False, wide=False, phase=1, div=self.div_slow, blen=512)
        self.pins(0x3F & ~CLK, CLK)

    def check(self, card=True, write_back=False, exercise=False):
        out = {'ident': self.ident(), 'lines': self.lines(), 'rise_ns': self.rises()}
        if card:
            out['native'] = self.native()
            ln = out['lines']
            lines_ok = ln['released'] == 0x3F and all(ln['low_' + n] == 0x3F & ~(1 << k) for k, n in enumerate(LINES))
            if int(out['ident']['version'], 16) < HOST_VERSION:
                out['host_skipped'] = 'this bit stream (version %s) has no host: load the build/sdprobe.bit of 2026-12-24 or later' % out['ident']['version']
            elif not out['native']['ready']:
                out['host_skipped'] = 'the card did not come up in native SD mode'
            elif not lines_ok:
                out['host_skipped'] = 'the lines have faults'
            else:
                out['host'] = self.card(write_back=write_back, exercise=exercise)   # before SPI mode: a card stays in that
            out['spi'] = self.spi()
        self.pins(0x3F, 0)
        return out


def where(name):
    tail, ball, res = WHERE[name]
    return '%s (J504 %s, FPGA %s%s)' % (name.upper(), tail, ball, ', ' + res if res else '')


def verdict_host(h):
    """What Probe.card() found, as sentences; then whether all of it was right, and the data lines that carry nothing."""
    say, dead = [], []
    up = h['up']
    if up['failed']:
        say.append('FAULT the host (native SD mode at the start-up clock): %s.' % up['failed'])
        if 'no response' in up['failed']:                     # what `card` by itself most often meets
            say.append('      A card that has been in SPI mode since it got its power answers nothing in native mode: this script\'s `in` run ends with an SPI'
                       ' check and the bring-up design\'s card check is one.  Take the card out, push it back in, and run this again.')
        return say, False, dead
    cid, size = up['cid'], up.get('blocks')
    say.append('ok    the host: ready after %d ACMD41 (OCR %s: %s); CID maker 0x%02x, name %r, serial %s, made %s; address %04x%s; selected%s.'
               % (up['acmd41_tries'], up['ocr'], 'block addresses, SDHC or SDXC' if up['ccs'] else 'byte addresses, SDSC',
                  cid['maker'], cid['name'], cid['serial'], cid['date'], up['rca'],
                  '; %.1f GB (%d blocks)' % (size * 512 / 1e9, size) if size else '', ', and LOCKED' if up.get('locked') else ''))
    if 'one_line' not in h:
        say.append('FAULT %s: the card answers on CMD and %s (J504 tail 7, FPGA T14, R6504).' % (h['failed'], 'DAT0 does not bring its data'))
        return say, False, ['dat0']
    one = h['one_line']
    if one['clean']:
        say.append('ok    one data line (DAT0) at 25 MHz: block 0 read, its CRC-16 right; it %s.'
                   % ('ends 55 aa (a partition table)' if one['ends_55aa'] else 'does not end 55 aa (no partition table on this card)'))
    else:
        say.append('FAULT one data line (DAT0) at 25 MHz: block 0 %s, though the SCR came right at the start-up clock: the edges at 25 MHz.'
                   % ('never comes' if one['timeout'] else 'comes with a wrong CRC-16'))
    wrote = []                                                # the writes, said after the reads
    for key, lines in (('write_one_line', 'one line'), ('write_four_lines', 'four lines'), ('write_back', 'four lines'), ('write_50', 'four lines at 50 MHz')):
        if key in h:
            w = h[key]
            good = w['taken'] and w.get('read_clean') and w.get('same')
            wrote.append('%s a block written on %s (block %d%s): %s.' % ('ok   ' if good else 'FAULT', lines, w['block'], ', its own bytes' if key == 'write_back' else '',
                       'the card took it (010) and it reads back the same' if good else
                       'it could not be read first' if not w.get('read_clean', True) and not w['taken'] else
                       'the card\'s verdict is %s' % format(w.get('wr_status', 0), '03b') if not w['taken'] else 'it reads back different'))
    if 'four_lines' not in h:
        say.append('FAULT four data lines: %s.' % h['failed'])
        return say + wrote, False, dead
    f = h['four_lines']
    points = lambda phases: ', '.join('%d' % (10 * k) for k in phases) or 'none'
    if f['phase'] is not None:
        m = f['more']
        if any(m['crc_bad']) or m['other_bad'] or not f.get('same_as_one_line'):
            say.append('FAULT four data lines at 25 MHz: of %d more blocks the CRC-16 was wrong %s times on DAT0-3 (%d other failures)%s.'
                       % (m['blocks'], '/'.join(map(str, m['crc_bad'])), m['other_bad'], '' if f.get('same_as_one_line') else '; block 0 differs from the read on one line'))
        else:
            say.append('ok    four data lines at 25 MHz: block 0 the same bytes as on one line; %d more blocks, the CRC-16 right on DAT0, DAT1, DAT2 and DAT3 '
                       'every time.  Sampling points that read clean: %s ns after CLK rises at the pin (0 to 30 tried); %d used.'
                       % (m['blocks'], points(f['clean']), 10 * f['phase']))
    elif f['dead_lines']:
        dead = ['dat%d' % k for k in f['dead_lines']]
        say.append('FAULT four data lines: the CRC-16 is wrong on %s at every sampling point%s: %s not carry the card\'s data to the FPGA '
                   '(the tail\'s solder joint, or the spring inside J504).'
                   % (' and '.join(where(n) for n in dead), ' and right on the other lines' if len(dead) < 4 else '',
                      'that line does' if len(dead) == 1 else 'those lines do'))
    else:
        say.append('FAULT four data lines at 25 MHz: no sampling point reads all four lines clean (lines with a wrong CRC-16 at 0, 10, 20, 30 ns: %s).'
                   % ', '.join(format(v['crc_bad'], '04b') for v in f['scan'].values()))
    hs = h.get('high_speed')
    if hs:
        if not hs['offered']:
            say.append('      high speed (50 MHz): %s.' % ('the card does not offer it' if hs['asked'] else 'the card\'s answer to CMD6 did not come clean' if hs['answered']
                                                           else 'the card gives CMD6 no answer (a card older than SD 1.10 has no high speed)'))
        elif not hs['switched']:
            say.append('ODD   high speed (50 MHz): the card offers it and did not switch.')
        elif hs['phase'] is None:
            say.append('ODD   high speed (50 MHz): the card switched, and neither sampling point (0, 10 ns after CLK rises) reads clean: 10 ns steps '
                       'are coarse for a 20 ns clock; 25 MHz stands.')
        else:
            m = hs['more']
            bad = any(m['crc_bad']) or m['other_bad']
            say.append('%s high speed (50 MHz): the card switched; %d blocks, the CRC-16 %s; sampling point %d ns (clean: %s).'
                       % ('ODD  ' if bad else 'ok   ', m['blocks'], 'wrong %s times on DAT0-3' % '/'.join(map(str, m['crc_bad'])) if bad else 'right on all four lines',
                          10 * hs['phase'], points(hs['clean'])))
    say += wrote
    return say, not any(x.startswith('FAULT') for x in say), dead


CHANGED, SAME = 40, 16              # ns a rise time moves, either way, when a card is on the line; and what counts as no change


def proven(r):
    """The lines that have carried the card's own answers or data, with right CRCs: no rise time can say otherwise."""
    good, nat, h = set(), r.get('native') or {}, r.get('host') or {}
    if any(nat.get(k) and nat[k].get('framed') for k in ('cmd8', 'cmd55', 'acmd41')):
        good |= {'clk', 'cmd'}
    if (h.get('one_line') or {}).get('clean'):
        good.add('dat0')
    f = h.get('four_lines') or {}
    if f.get('phase') is not None:
        good |= {'dat0', 'dat1', 'dat2', 'dat3'}
    elif f.get('dead_lines') and len(f['dead_lines']) < 4:
        good |= {'dat%d' % k for k in range(4) if k not in f['dead_lines']}
    if ((r.get('spi') or {}).get('cmd0') or {}).get('r1') == 1:
        good |= {'clk', 'cmd', 'dat0', 'dat3'}
    return good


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
               + ('' if 'native' in r else '  (through 47 k that is about %s)' % ', '.join('%s %.0f pF' % (n.upper(), rs[n] / NS_PER_PF) for n in ok_rise if n != 'clk')))
    on_card = None
    if base is not None:
        on_card, off_card, sooner, sure = [], [], [], proven(r)
        for name in ok_rise:
            b = base['rise_ns'].get(name)
            if b is None:
                continue
            d = rs[name] - b
            (on_card if abs(d) >= CHANGED or name in sure else off_card if abs(d) <= SAME else []).append(name)
            if d <= -CHANGED:
                sooner.append(name)
            if SAME < abs(d) < CHANGED and name not in sure:
                say.append('ODD   %s rises %.0f ns %s with the card in: too little to call.' % (where(name), abs(d), 'later' if d > 0 else 'sooner'))
        if on_card:
            say.append('ok    the card is on %s%s%s.' % (', '.join(n.upper() for n in on_card),
                       ' (rise times changed by 40 ns or more against the socket empty, or its data came through)',
                       '; it has pull-ups of its own on %s' % ', '.join(n.upper() for n in sooner) if sooner else ''))
        for name in off_card:
            say.append('FAULT %s rises as it does with the socket empty: the line does not reach the '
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
    host_ok, dead = None, []
    if 'host' in r:
        more, host_ok, dead = verdict_host(r['host'])
        say += more
    elif nat['ready'] and r.get('host_skipped'):
        say.append('      the host (data, at speed) was not tried: %s.' % r['host_skipped'])
    if spi_ok:
        say.append('ok    SPI mode: CMD0 answers 01%s.' % ('; CMD8 answers %02x %s' % (spi['cmd8']['r1'], spi['cmd8']['rest']) if spi['cmd8']['r1'] is not None else '; CMD8 gets no answer'))
    elif nat_any and host_ok:
        say.append('      SPI mode: CMD0 gets no answer.  That says nothing here: the card has just come up in native mode, and keeps it until its power goes.')
    else:
        say.append('FAULT SPI mode: CMD0 gets %s (DAT0 gave %s).' % ('no answer' if spi['cmd0']['r1'] is None else 'R1 = %02x' % spi['cmd0']['r1'], spi['cmd0']['seen']))
    # the conclusion
    if bad:
        say.append('SO    the lines have the faults above: mend those first; what the card did means little until then.')
    elif nat['ready'] and spi_ok and host_ok is False:
        say.append('SO    the card is alive on CLK, CMD, DAT0 and DAT3 (all the bring-up design\'s SPI check needs)%s.'
                   % (', and %s not carry data: four data lines cannot be used until that is mended' % ' and '.join(n.upper() + ' does' for n in dead) if dead
                      else ', and its data fail as above'))
    elif nat['ready'] and spi_ok:
        say.append('SO    the card and all its lines work from this design%s: if the bring-up design still gets no answer, the fault is in that design or its bit stream.'
                   % (', with data on all four lines at 25 MHz' if host_ok else ''))
    elif nat_any and host_ok:
        say.append('SO    the card and all its lines work from this design, with data on all four lines at 25 MHz.  SPI mode is a separate test: a card fresh from its power.')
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
OSS = os.environ.get('OSS_CAD_SUITE', os.path.expanduser('~/mudd/133electronics/icepi-zero-dac-adc/tools/oss-cad-suite'))
KNOBS = {'card': 1, 'open': 2, 'ball': 3, 'bridge': 4, 'power': 5, 'nopull': 6, 'cb': 7, 'cc': 8, 't_out': 9, 'spi_mode': 10, 'old': 11, 'ext_bad_data_crc': 12, 'ext_bad_cmd_crc': 13,
         'pull': 14, 'pull3': 15, 'lock': 16, 'stall_n': 17, 'stall_us': 18, 'bad_n': 19, 'hang_n': 20, 'late': 21, 'ready': 22}


RTL = ['rtl/sdprobe.v', 'rtl/sd_host.v', 'rtl/sd_stream.v', 'rtl/uart.v', 'rtl/regbus.v']


EXT_FILES = ('sdModel.v', 'sd_crc_7.v', 'sd_crc_16.v')       # the card model from elsewhere (README: where it is)
EXT_DISK = random.Random(1).randbytes(4096)                  # what its card holds: eight blocks


def build_sim(gates=False, ext=None):
    """The simulator: of the RTL, or (gates) of the netlist yosys's synth_ecp5 makes of it, as the bit stream has it
    but for the UART's rate and the host's timeout, which are the simulation's.  ext: a directory with EXT_FILES,
    whose card then takes the place of the testbench's own."""
    def stale(target, srcs):
        return not os.path.exists(target) or any(os.path.getmtime(f) > os.path.getmtime(target) for f in srcs)
    rtl = [os.path.join(TOP, f) for f in RTL]
    os.makedirs(os.path.join(TOP, 'build'), exist_ok=True)
    flags = []
    if gates:
        syn = os.path.join(TOP, 'build', 'sdprobe_syn.v')
        if stale(syn, rtl):
            subprocess.check_call([os.path.join(OSS, 'bin', 'yosys'), '-q', '-p',
                                   'read_verilog -defer %s; chparam -set UART_DIV 6 -set HOST_TMO_BITS 16 sdprobe; synth_ecp5 -top sdprobe; '
                                   'write_verilog -noattr %s.tmp' % (' '.join(rtl), syn)], env=dict(os.environ, PATH=os.path.join(OSS, 'bin') + ':' + os.environ['PATH']))
            os.replace(syn + '.tmp', syn)
        design = [syn, os.path.join(TOP, 'sim/ecp5_gate_models.v')]
        flags = ['-DGATES', '-I', os.path.join(OSS, 'share', 'yosys', 'ecp5')]
    else:
        design = rtl
    vvp = os.path.join(TOP, 'build', 'tb_sdprobe%s%s.vvp' % ('_gates' if gates else '', '_ext' if ext else ''))
    srcs = [os.path.join(TOP, 'sim/tb_sdprobe.v')] + design + [os.path.join(TOP, f) for f in ('sim/ecp5_sim_models.v', 'sim/models2.v')]
    if ext:
        disk = os.path.join(TOP, 'build', 'ext_disk.hex')
        with open(disk, 'w') as f:
            f.write(''.join('%02x\n' % b for b in EXT_DISK))
        srcs += [os.path.join(ext, f) for f in EXT_FILES]
        flags += ['-DEXTCARD', '-DEXT_RAMDISK="%s"' % disk, '-DEXT_LOG="%s"' % os.path.join(TOP, 'build', 'ext_card.log')]
    if stale(vvp, srcs):
        tmp = '%s.%d' % (vvp, os.getpid())                    # whole or not at all: another run may be starting
        subprocess.check_call([os.path.join(OSS, 'bin', 'iverilog'), '-g2012'] + flags + ['-o', tmp, '-s', 'tb_sdprobe'] + srcs)
        os.replace(tmp, vvp)
    return vvp


class SimTransport(ecp5bu.Transport):
    """The pipes of sim/tb_sdprobe.v (the protocol of sim/tb_cosim.v; see host/cosim.py)."""
    scale = 1e-3                    # simulated seconds per bench second
    step_s = 1e-6                   # patterns five times faster than on the board (the models do not mind): shorter runs
    div_slow = 24                   # and the host's start-up clock 2 MHz for 400 kHz
    gates = False                   # the netlist of yosys in place of the RTL
    ext = None                      # a directory with the card model from elsewhere, in place of the testbench's own

    def __init__(self, **knobs):
        vvp = build_sim(self.gates, self.ext)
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
        with open(self.log.name) as f:
            self.said = f.read()
        if self.proc.returncode == 0:
            import shutil
            shutil.rmtree(self.dir, ignore_errors=True)


# the worlds of the self-test: the knobs, and words its verdict must (and must not) hold
WORLDS = [
    ('a good card', dict(card=1), ['ok    lines', 'the card is on CLK, CMD, DAT0, DAT1, DAT2, DAT3 (', 'ready after 3', "name 'SIMSD', CRC right",
                                   'ok    the host: ready after', '7.9 GB (15523840 blocks)', 'ok    one data line (DAT0) at 25 MHz', 'it ends 55 aa',
                                   'ok    a block written on one line (block 6)', 'ok    a block written on four lines (block 5)',
                                   'ok    a block written on four lines at 50 MHz (block 7)',
                                   'ok    four data lines at 25 MHz: block 0 the same bytes', 'read clean: 0, 10, 20 ns', '; 10 used',
                                   'ok    high speed (50 MHz): the card switched; 8 blocks, the CRC-16 right on all four lines',
                                   'SPI mode: CMD0 answers 01; CMD8 answers 01 000001aa', 'the card and all its lines work'], ['FAULT', 'ODD']),
    ('a card with no supply (an open VDD or VSS tail)', dict(card=1, power=0),
     ['ok    lines', 'the card is on CLK, CMD', 'FAULT native', 'FAULT SPI', 'although CLK and CMD reach it: its supply'], []),
    ('CLK open at the socket (tail 5 or its spring)', dict(card=1, open=1),
     ['FAULT CLK (J504 tail 5, FPGA T15) rises as it does with the socket empty', 'the card is on CMD', 'FAULT native', 'CLK does not reach it'], ['ok    native']),
    ('CMD open at the socket (tail 3 or its spring)', dict(card=1, open=2),
     ['FAULT CMD (J504 tail 3, FPGA P12, R6503) rises as it does with the socket empty', 'FAULT native', 'FAULT SPI', 'CMD does not reach it'], []),
    ('DAT0 open at the socket (tail 7)', dict(card=1, open=4),
     ['FAULT DAT0 (J504 tail 7, FPGA T14, R6504) rises as it does with the socket empty', 'ok    native', 'ok    the host: ready after',
      'FAULT one data line: no data comes back on DAT0', 'FAULT SPI', 'the card lives'], []),
    ('DAT2 open at the socket (tail 1 or its spring)', dict(card=1, open=16),
     ['FAULT DAT2 (J504 tail 1, FPGA P13, R6501) rises as it does with the socket empty', 'ok    native', 'ok    one data line (DAT0) at 25 MHz',
      'FAULT four data lines: the CRC-16 is wrong on DAT2 (J504 tail 1, FPGA P13, R6501) at every sampling point and right on the other lines',
      'ok    SPI', 'DAT2 does not carry data'], ['ok    four data lines']),
    ('DAT3 open at the socket (tail 2 or its spring)', dict(card=1, open=32),
     ['FAULT DAT3 (J504 tail 2, FPGA N12, R6502) rises as it does with the socket empty', 'ok    native', 'ok    one data line (DAT0) at 25 MHz',
      'FAULT four data lines: the CRC-16 is wrong on DAT3 (J504 tail 2, FPGA N12, R6502) at every sampling point', 'FAULT SPI', 'the card lives'], []),
    ('the FPGA ball of CMD not soldered (P12)', dict(card=1, ball=2),
     ['FAULT CMD (J504 tail 3, FPGA P12, R6503) reads LOW when released', 'FAULT native', 'mend those first'], ['ok    lines']),
    ('a solder bridge from CMD to +3V3', dict(card=1, bridge=1),
     ['FAULT CMD (J504 tail 3, FPGA P12, R6503) cannot be pulled low', 'FAULT native', 'mend those first'], ['ok    lines']),
    ('a solder bridge from DAT0 to CLK', dict(card=1, bridge=2),
     ['FAULT CLK (J504 tail 5, FPGA T15) and DAT0 (J504 tail 7, FPGA T14, R6504) move together: bridged', 'mend those first'], ['ok    lines']),
    ('R6504 (DAT0\'s pull-up) missing', dict(card=1, nopull=4),
     ['FAULT DAT0 (J504 tail 7, FPGA T14, R6504) reads LOW when released'], ['ok    lines']),
    ('a fast card (its lines settle 3 ns after the clock)', dict(card=1, t_out=3),
     ['read clean: 0, 10, 20, 30 ns', 'ok    high speed (50 MHz)', 'clean: 0, 10)', 'the card and all its lines work'], ['FAULT', 'ODD']),
    ('a card the bring-up design left in SPI mode', dict(card=1, spi_mode=1),
     ['FAULT native', 'ok    SPI mode: CMD0 answers 01', 'stays there until its power is cycled'], ['the host']),
    ('an old 2 GB card (byte addresses, no CMD8, no high speed)', dict(card=1, old=1),
     ['OCR 80ff8000: byte addresses, SDSC', '2.0 GB (3862528 blocks)', 'ok    four data lines at 25 MHz', 'ok    a block written on four lines (block 5)',
      'high speed (50 MHz): the card gives CMD6 no answer', 'the card and all its lines work'], ['FAULT', 'ODD']),
    # the two cards of board A as they measured there on 2026-12-24
    ('a card with pull-ups on every line, that keeps native mode', dict(card=1, pull=37, pull3=37, lock=1, t_out=3),
     ['the card is on CLK, CMD, DAT0, DAT1, DAT2, DAT3 (', 'pull-ups of its own on CMD, DAT0, DAT1, DAT2, DAT3', 'the card and all its lines work', 'That says nothing here'], ['FAULT', 'ODD']),
    ('a card with a pull-up on DAT3 alone, that keeps native mode', dict(card=1, pull3=50, lock=1, t_out=3),
     ['the card is on CLK, CMD, DAT0, DAT1, DAT2, DAT3 (', 'pull-ups of its own on DAT3', 'the card and all its lines work'], ['FAULT', 'ODD']),
    ('the same with DAT3 open at the socket', dict(card=1, pull3=50, lock=1, t_out=3, open=32),
     ['FAULT DAT3 (J504 tail 2, FPGA N12, R6502) rises as it does', 'the CRC-16 is wrong on DAT3'], ['all its lines work']),
    # `card` alone (the host and nothing else)
    ('`card` on a card with no supply', dict(card=1, power=0),
     ['FAULT the host (native SD mode at the start-up clock): ACMD41 gets no response (CMD55: no response)'], ['ok  '], 'card'),
    ('`card --write-back` on a good card', dict(card=1),
     ['ok    four data lines at 25 MHz', 'ok    a block written on four lines (block 15523839, its own bytes): the card took it (010)',
      'ok    high speed (50 MHz)'], ['FAULT', 'ODD'], 'card'),
]


def selftest(only=None, jobs=4, gates=False):
    from concurrent.futures import ThreadPoolExecutor
    SimTransport.gates = gates

    def run(knobs, mode='in'):
        with Probe(SimTransport(**knobs)) as p:
            if mode == 'card':
                return {'ident': p.ident(), 'host': p.card(write_back=True)}
            return p.check(card=mode == 'in', exercise=True)
    worlds = [w for w in WORLDS if not only or only in w[0]]
    build_sim(gates)                                          # once, before the simulators start side by side
    with ThreadPoolExecutor(jobs) as ex:                      # each world is its own simulator
        f_base = ex.submit(run, dict(card=0), 'out')
        futures = [ex.submit(run, w[1], w[4] if len(w) > 4 else 'in') for w in worlds]
        base = f_base.result()
        results = [f.result() for f in futures]
    print('the socket empty:')
    for s in verdict(base):
        print('    ' + s)
    failed = 0
    if not all(t is not None and t > 100 for t in base['rise_ns'].values()) or base['lines']['released'] != 0x3F:
        failed += 1
        print('  FAIL: the empty socket\'s lines are not all high with a rise time')
    for (name, knobs, must, must_not, *mode), r in zip(worlds, results):
        text = verdict_host(r['host'])[0] if mode == ['card'] else verdict(r, base)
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


def stream_check(gates=False, jobs=11):
    """The recorder's writing (rtl/sd_stream.v) against the simulated card: every block where it should be and read back, the pauses
    and the ring's peak against what the card did, and each way it can go wrong.
    gates: a netlist takes some two minutes for each simulated millisecond, so there the card is up from the start, the runs are short, and what
    it holds is read out of the simulation at the end."""
    from concurrent.futures import ThreadPoolExecutor
    SimTransport.gates = gates
    build_sim(gates)

    def one(name, knobs, kw, judge):
        p = Probe(SimTransport(card=1, **knobs))
        if gates:
            p.rca = 0xAAAA
            p.host(en=True, wide=True, div=0, phase=0, blen=512)
        else:
            c = p.card(blocks=1, keep=True)
            if c['failed'] or not c['high_speed'].get('switched'):
                return name, ['the card did not come up at 50 MHz: %s' % c['failed']], {}
        r = p.stream(poll_s=0.1, **kw)
        n = r['written']
        back = not gates and (not r['failed'] or r['verdict'])
        r['bad'] = p.verify(lambda b: b, range(kw["first"] + max(0, n - 24), kw['first'] + n)) if back else []
        after = p.verify(lambda b: b, [kw['first'] + n]) if back else [1]
        p.release(); p.close()
        holds = {int(b): bytes.fromhex(h) for b, h in re.findall(r'holds (\d+) ([0-9a-f]{1024})', p.t.said)}
        want = set(range(kw['first'] + max(0, n - 60), kw['first'] + n))
        r['bad'] += [(b, 'the card holds something else') for b in sorted(want) if holds.get(b) != stream_block(b)]
        m = re.search(r'blocks (\d+), the host spoke while the card was busy (\d+) times, .* longest (\d+) ns', p.t.said)
        r['model'] = dict(blocks=int(m[1]), rude=int(m[2]), longest=int(m[3]) * 1e-9)
        f = []
        if r['bad']: f.append('blocks read back wrong: %s' % r['bad'][:3])
        if not after: f.append('the block after the last was written too')
        if r['model']['rude']: f.append('the host spoke while the card was busy %d times' % r['model']['rude'])
        if r['model']['blocks'] - n != ('DAT0' in (r['failed'] or '')):      # (a block the card took and then hung on is not counted here)
            f.append('the card counts %d blocks, the design %d' % (r['model']['blocks'], n))
        if not r['failed']:
            if sum(r['hist'].values()) != n + r['commands']: f.append('the histogram holds %d pauses, not %d' % (sum(r['hist'].values()), n + r['commands']))
            if abs(r['longest_block'] - r['model']['longest']) > 0.2e-6: f.append('longest pause %.2f us, the card says %.2f' % (r['longest_block'] * 1e6, r['model']['longest'] * 1e6))
            if bucket(round(r['longest_block'] * F_CLK)) not in r['hist']: f.append('the longest pause is in no bucket')
        return name, f + [s for ok, s in judge(r) if not ok], r
    a = 8388608
    cases = [
        ('40 blocks in one command, as fast as it goes', {}, dict(first=a, count=40),
         lambda r: [(r['written'] == 40 and r['commands'] == 1, '40 blocks, one command'), (r['seconds'] < 40 * 24e-6 + 60e-6, 'no faster than %.0f us' % (r['seconds'] * 1e6))]),
        ('30 blocks, 8 to a command', {}, dict(first=a + 7, count=30, chunk=8),
         lambda r: [(r['written'] == 30 and r['commands'] == 4, '30 blocks, 4 commands'), (r['longest_stop'] > 5e-6, 'the stop\'s busy is not seen')]),
        ('one block', {}, dict(first=a + 1, count=1), lambda r: [(r['written'] == 1, 'one block')]),
        ('paced at 12.5 MB/s, no stalls: the ring stays empty', {}, dict(first=a, count=30, period=4096),
         lambda r: [(r['written'] == 30, 'written'), (r['ring_peak'] <= 2, 'ring peak %d' % r['ring_peak']), (abs(r['seconds'] - 30 * 40.96e-6) < 60e-6, 'took %.0f us' % (r['seconds'] * 1e6))]),
        ('paced at 12.5 MB/s, a 400 us stall after every 20th block', dict(stall_n=20, stall_us=400), dict(first=a, count=70, period=4096, thresh=20000),
         lambda r: [(r['written'] == 70, 'written'), (9 <= r['ring_peak'] <= 12, 'ring peak %d, 400 us is 9.8 blocks' % r['ring_peak']),
                    (r['over'] == 3 and [x[1] for x in r['log']] == [19, 39, 59], 'the log: %s' % r['log']), (all(abs(x[2] - 400e-6) < 3e-6 for x in r['log']), 'the log: %s' % r['log'])]),
        ('the same, 10 blocks to a command', dict(stall_n=20, stall_us=400), dict(first=a, count=70, chunk=10, period=4096, thresh=20000),
         lambda r: [(r['written'] == 70 and r['commands'] == 7, 'written'), (15 <= r['ring_peak'] <= 23, 'ring peak %d' % r['ring_peak']), (r['over'] == 3, 'the log: %s' % r['log'])]),
        ('the card is slow to say it is busy (three clocks)', dict(late=3), dict(first=a, count=30), lambda r: [(r['written'] == 30, 'written')]),
        ('a 1.5 ms stall: longer than one block\'s patience, shorter than a stream\'s', dict(stall_n=5, stall_us=1500), dict(first=a, count=8, period=4096),
         lambda r: [(r['written'] == 8 and not r['failed'], 'ended with %s' % r['failed'])]),
        ('the card finds the 10th block\'s CRC wrong', dict(bad_n=10), dict(first=a, count=30),
         lambda r: [(r['written'] == 9 and r['verdict'] == 5 and bool(r['failed']), 'written %d, verdict %s, %s' % (r['written'], r['verdict'], r['failed']))]),
        ('the card never comes back after the 6th', dict(hang_n=6), dict(first=a, count=30),
         lambda r: [(r['written'] == 5 and 'DAT0' in (r['failed'] or ''), 'written %d, %s' % (r['written'], r['failed']))]),
        ('stopped early', {}, dict(first=a, count=100000, period=4096, stop_after=5), lambda r: [(5 <= r['written'] < 200 and not r['failed'], 'written %d, %s' % (r['written'], r['failed']))]),
    ]
    if gates:
        few = range(12, 48)
        cases = [
            ('12 blocks, 5 to a command, data every 26 us, a 30 us stall after every 4th', dict(ready=1, stall_n=4, stall_us=30), dict(first=a, count=12, chunk=5, period=2600, thresh=2000, buckets=few),
             lambda r: [(r['written'] == 12 and r['commands'] == 3 and not r['failed'], 'written %d, %s' % (r['written'], r['failed'])),
                        ([x[1] for x in r['log']] == [3, 7, 11] and all(abs(x[2] - 30e-6) < 3e-6 for x in r['log']), 'the log: %s' % r['log'])]),
            ('the card finds the 4th block\'s CRC wrong', dict(ready=1, bad_n=4), dict(first=a + 3, count=9, buckets=few),
             lambda r: [(r['written'] == 3 and r['verdict'] == 5, 'written %d, verdict %s, %s' % (r['written'], r['verdict'], r['failed']))]),
        ]
    failed = 0
    with ThreadPoolExecutor(jobs) as ex:
        for name, f, r in ex.map(lambda c: one(*c), cases):
            failed += bool(f)
            print('%s  %s%s' % ('FAIL' if f else 'ok  ', name, '' if not r else ': %d blocks, %d commands, %.0f us, longest pause %.2f us (stop %.2f), ring peak %d%s' % (
                r['written'], r['commands'], r['seconds'] * 1e6, r['longest_block'] * 1e6, r['longest_stop'] * 1e6, r['ring_peak'], '; ' + r['failed'] if r['failed'] else '')))
            for s in f:
                print('      ' + s)
    print('\n%d ways of writing, %d failed' % (len(cases), failed))
    return 1 if failed else 0


def ext_check(ext, gates=False):
    """The host against a card model its author did not write: sdModel.v of the opencores "SD card controller"
    (bench/verilog/sdModel.v, rtl/verilog/sd_crc_7.v and sd_crc_16.v of github.com/mczerski/SD-card-controller, in
    the directory `ext`; LGPL, not kept in this repository).  The model is an SD 1.0 card: no CMD8, byte addresses,
    data on four lines only (so nothing here is on one line), no CMD6, CMD13 or ACMD51.  Its ready bit in the OCR
    is upside down (set for the 63 clocks after CMD0, clear ever after), so that bit is not looked at.  It changes
    its lines as CLK falls with no delay: every sampling point reads clean."""
    SimTransport.gates, SimTransport.ext = gates, ext
    done, failed = [], []

    def check(name, ok, detail=''):
        done.append(name)
        if not ok:
            failed.append(name)
        print('%s  %s%s' % ('ok  ' if ok else 'FAIL', name, '  (%s)' % detail if detail else ''), flush=True)

    def clean_points(sc):
        return [ph for ph in sorted(sc) if not (sc[ph]['crc_bad'] or sc[ph]['cmd_bad'] or sc[ph]['timeout'] or sc[ph]['end_bad'])]

    def block(n):
        return EXT_DISK[512 * n:512 * n + 512]
    with Probe(SimTransport(card=1)) as p:
        p.pins(0x3F, 0)
        p.host(en=True, wide=False, phase=1, div=p.div_slow, blen=512)
        p.t.sleep(200 * 2 * (p.div_slow + 1) / F_CLK / p.scale)
        p.cmd(0, 0, resp=0)
        r = p.cmd(8, 0x1AA)
        check('CMD8 gets no answer (an SD 1.0 card)', r['no_response'])
        r = p.cmd(55, 0)
        check('CMD55: a response, index 55, its CRC-7 right', not r['no_response'] and not r['crc_bad'] and r.get('rindex') == 55, str(r))
        r = p.cmd(41, 0x00FF8000)
        check('ACMD41: the OCR', not r['no_response'] and r.get('value', 0) & 0x7FFFFFFF == 0x00FF8000, str(r))
        r = p.cmd(2, 0, resp=2)
        check('CMD2: 136 bits, the CID the model holds, its CRC-7 right', not r['no_response'] and r.get('value') == 0x1b534d534d49202010025166450082 and not r['crc_bad'],
              '%030x, CRC %s' % (r.get('value', 0), 'wrong' if r['crc_bad'] else 'right'))
        r = p.cmd(3, 0)
        rca = r.get('value', 0) >> 16
        check('CMD3: the card\'s address', not r['no_response'] and not r['crc_bad'] and rca == 0x2000, '%04x' % rca)
        r = p.cmd(7, rca << 16, busy=True)
        check('CMD7: selected', not r['no_response'] and not r['crc_bad'] and not r['dat_timeout'], str(r))
        p.cmd(55, rca << 16)
        r = p.cmd(6, 2)
        check('ACMD6: four data lines', not r['no_response'] and not r['crc_bad'], str(r))
        p.cmd(16, 512)

        p.host(wide=True, div=1)
        pts = clean_points(p.scan(0, 4))
        check('25 MHz: block 0 read at each sampling point, all four clean', pts == [0, 1, 2, 3], str(pts))
        p.host(phase=1)
        for n in (0, 1, 7):
            r, d = p.data_in(17, 512 * n)
            check('block %d read: the bytes of the model\'s disk, the CRC-16 right on all four lines' % n, r['clean'] and d == block(n), str(r))
        new = random.Random(2).randbytes(512)
        r = p.data_out(24, 512 * 3, new)
        check('block 3 written: the model finds the CRC-16 right on all four lines (its verdict 010)', r['taken'], 'verdict %s' % format(r['wr_status'], '03b'))
        r, d = p.data_in(17, 512 * 3)
        check('  it reads back the same', r['clean'] and d == new, str(r))
        for n in (2, 4):
            r, d = p.data_in(17, 512 * n)
            check('  block %d beside it is untouched' % n, r['clean'] and d == block(n), str(r))

        p.t.world(ext_bad_data_crc=1)
        r, d = p.data_in(17, 0)
        check('the model made to send a wrong CRC-16: the host says so on every line, the bytes still right', r['dat_crc_bad'] == 15 and d == block(0), str(r))
        r = p.data_out(24, 512 * 5, new)
        check('the model made to find the CRC-16 wrong: the host reports a verdict that is not 010', not r['taken'] and not r['dat_timeout'] and not r['no_response'],
              'verdict %s' % format(r['wr_status'], '03b'))
        p.t.world(ext_bad_data_crc=0)
        r, d = p.data_in(17, 0)
        check('  and block 0 reads clean again', r['clean'] and d == block(0), str(r))
        p.t.world(ext_bad_cmd_crc=1)
        r = p.cmd(16, 512)
        check('the model made to send a wrong CRC-7: the host says so', r['crc_bad'] and not r['no_response'], str(r))
        p.t.world(ext_bad_cmd_crc=0)
        r = p.cmd(16, 512)
        check('  and the next response is clean', not r['crc_bad'] and not r['no_response'], str(r))

        p.host(div=0)
        pts = clean_points(p.scan(0, 2))
        check('50 MHz: block 0 read at both sampling points, both clean', pts == [0, 1], str(pts))
        p.host(phase=0)
        r, d = p.data_in(17, 512)
        check('50 MHz: block 1 read', r['clean'] and d == block(1), str(r))
        new = random.Random(3).randbytes(512)
        r = p.data_out(24, 512 * 6, new)
        check('50 MHz: block 6 written (verdict 010)', r['taken'], 'verdict %s' % format(r['wr_status'], '03b'))
        r, d = p.data_in(17, 512 * 6)
        check('  it reads back the same', r['clean'] and d == new, str(r))
    print('\n%d checks against the card model from elsewhere, %d failed' % (len(done), len(failed)))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', nargs='?', choices=['out', 'in', 'card'], help='out: the socket empty (lines and rise times only); in: a card in (every check); '
                    'card: only the host (a card that answers: its data lines at 25 and 50 MHz)')
    ap.add_argument('--write-back', action='store_true', help="with in or card: also write the card's last block with its own bytes (four lines, 25 MHz)")
    ap.add_argument('--jobs', type=int, default=4, help='with --sim: simulators side by side')
    ap.add_argument('--gates', action='store_true', help="with --sim: the netlist yosys's synth_ecp5 makes of the RTL in place of the RTL (slower)")
    ap.add_argument('--ext', metavar='DIR', help='with --sim: the host against the opencores card model in DIR (sdModel.v, sd_crc_7.v, sd_crc_16.v; '
                    'the README says where they are) in place of the worlds')
    ap.add_argument('--port', default='auto', help="the FT2232H's channel B (default: found under /dev/serial/by-id)")
    ap.add_argument('--save', help='write the result to this JSON file')
    ap.add_argument('--against', help='the JSON of an `out` run: the rise times are compared with it')
    ap.add_argument('--sim', action='store_true', help='run the procedure against rtl/sdprobe.v in iverilog, through its worlds; no board')
    ap.add_argument('--stream', action='store_true', help='with --sim: the recorder\'s writing against the simulated card')
    ap.add_argument('--only', help='with --sim: only the worlds whose name holds this')
    a = ap.parse_args()
    if a.ext and not a.sim:
        ap.error('--ext goes with --sim')
    if a.sim and a.ext:
        return ext_check(os.path.abspath(a.ext), a.gates)
    if a.sim and a.stream:
        return stream_check(a.gates)
    if a.sim:
        return selftest(a.only, a.jobs, a.gates)
    if not a.what:
        ap.error('say `out` (the socket empty) or `in` (a card in), or --sim')
    base = json.load(open(a.against)) if a.against else None
    with Probe(ecp5bu.SerialTransport(a.port)) as p:
        if a.what == 'card':
            r = {'ident': p.ident()}
            if int(r['ident']['version'], 16) < HOST_VERSION:
                raise SystemExit('this bit stream (version %s) has no host: load the build/sdprobe.bit of 2026-12-24 or later' % r['ident']['version'])
            r['host'] = p.card(write_back=a.write_back)
        else:
            r = p.check(card=a.what == 'in', write_back=a.write_back)
    r['card'] = a.what
    r['time'] = subprocess.check_output(['date', '+%F %T']).decode().strip()
    if a.save:
        with open(a.save, 'w') as f:
            json.dump(r, f, indent=1)
    print('probe %(id)s version %(version)s, PLL %(lock)s; %(time)s; the card %(what)s' % dict(
        id=r['ident']['id'], version=r['ident']['version'], lock='locked' if r['ident']['pll_lock'] else 'NOT LOCKED', time=r['time'],
        what='OUT' if a.what == 'out' else 'IN'))
    for s in (verdict_host(r['host'])[0] if a.what == 'card' else verdict(r, base)):
        print(s)
    return 0


if __name__ == '__main__':
    sys.exit(main())
