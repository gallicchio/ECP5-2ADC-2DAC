#!/usr/bin/env python3
"""Board A's power off and on again from the PC: bell's USB hub hangs on outlet 5 of the networked mains strip (Jason, 2026-12-25).

    python3 bringup/power_cycle.py --dry        everything but the switching (it must say "never lost power")
    python3 bringup/power_cycle.py              outlet 5 off for 15 s and on again, then: did the board lose its power?

How it tells: it first loads blink.bit into the FPGA's volatile memory.  If blink still greets afterwards, the board never lost its power (the hub
can hold its ports up from the PC).  Its count is one digit and wraps, so the number itself proves nothing.  If the board answers as bringup.bit, it booted from its flash: the power went.

The hub carries other projects' USB cables too (a ZCU102's JTAG and serial port, the E3646A's and a 33120A's serial adapters): warn their sessions
before each use.  Only outlet 5 is ever switched, and only while NP05B:5 is claimed (bench_claims.py) by the name given with --by.
"""
import argparse
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.expanduser('~/mudd/lab-instrument-control')
sys.path[:0] = [os.path.join(HERE, '..', 'gateware', 'bringup', 'host'), LAB, os.path.join(LAB, 'synaccess')]
import serial                                                                                       # noqa: E402

OUTLET = 5
HUB, BOARD = '1-6', '1-6.3.2'
PORT = '/dev/serial/by-path/pci-0000:12:00.0-usb-0:6.3.2:1.1-port0'
BLINK = os.path.join(HERE, '..', 'gateware', 'bringup', 'build', 'blink.bit')


def say(s):
    print(f'{time.strftime("%H:%M:%S")} {s}', flush=True)


def present(name):
    return os.path.exists(f'/sys/bus/usb/devices/{name}/devnum')


def greeting(seconds=3.5):
    """blink's last count, or None if it does not greet."""
    with serial.Serial(PORT, 115200, timeout=0.3) as s:
        s.reset_input_buffer()
        end, got = time.monotonic() + seconds, b''
        while time.monotonic() < end:
            got += s.read(200)
    n = re.findall(rb'ECP5-2ADC-2DAC blink ([0-9A-Fa-f]+)\r', got)
    return n[-1].decode() if n else None


def bringup_version():
    """The version in bringup.bit's register, or None if it does not answer."""
    import ecp5bu
    try:
        b = ecp5bu.Board(port=PORT)
    except Exception as e:                                                                          # any failure means "it did not answer"
        say(f'bringup.bit does not answer: {type(e).__name__}: {e}')
        return None
    try:
        return b.ident()
    finally:
        b.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--by', default='ECP5-2ADC-2DAC', help='the project that holds the claim NP05B:5')
    ap.add_argument('--off', type=float, default=15.0, help='seconds without mains')
    ap.add_argument('--dry', action='store_true', help='switch nothing')
    a = ap.parse_args()
    from synaccess_NP05B import NP05B
    strip = NP05B(by=a.by)
    before = strip.outlets()
    say(f'outlets before: {before}')
    if not before[OUTLET]:
        sys.exit(f'outlet {OUTLET} is off already: find out why first')
    if not present(BOARD):
        sys.exit(f'board A is not on USB at {BOARD}')
    r = subprocess.run(['openFPGALoader', '-c', 'ft2232', BLINK], capture_output=True, text=True)
    if r.returncode:
        sys.exit('blink.bit did not load:\n' + r.stdout + r.stderr)
    time.sleep(1)
    n0 = greeting()
    if n0 is None:
        sys.exit('blink.bit does not greet: nothing was switched')
    say(f'blink.bit runs, count {n0}')

    seen = None
    try:
        if a.dry:
            say('dry: outlet left on')
        else:
            strip.set(OUTLET, False)
            say(f'outlet {OUTLET} off')
        end = time.monotonic() + a.off
        while time.monotonic() < end:
            now = (present(HUB), present(BOARD))
            if now != seen:
                say(f'on USB: hub {"yes" if now[0] else "no"}, board A {"yes" if now[1] else "no"}')
                seen = now
            time.sleep(0.25)
    finally:
        if not a.dry:
            strip.set(OUTLET, True)
            say(f'outlet {OUTLET} on')
    end = time.monotonic() + 60
    while not (present(BOARD) and os.path.exists(PORT)):
        if time.monotonic() > end:
            sys.exit('board A did not come back on USB in 60 s: the hub may need its plug pulled by hand')
        time.sleep(0.25)
    time.sleep(3)                                                                                   # the boot from flash, and the hub's other devices
    after = strip.outlets()
    say(f'outlets after: {after}' + ('' if after == before else '  CHANGED'))
    n1 = greeting()
    if n1 is not None:
        say(f'VERDICT: never lost power (blink.bit still runs)')
        return 1
    v = bringup_version()
    if v is None:
        say('VERDICT: unknown (neither design answers)')
        return 2
    say(f'VERDICT: the power went and came back (it booted from its flash: {v})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
