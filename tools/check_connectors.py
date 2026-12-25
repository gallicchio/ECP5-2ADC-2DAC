#!/usr/bin/env python3
"""The connectors a stranger plugs something into, checked on the PLACED BOARD (ai-pcb-design, "Checks no board ships
without", 3).  Rev A's netlist was right and its Pmod sockets were still mirrored end for end (REVB 14), and its RAILS
header had every name beside the ground row (REVB 10, 25): neither the power-pin audit nor the pair audit can see that.

    python3 tools/check_connectors.py [BOARD.kicad_pcb]      exit 1 on any failure
    python3 tools/check_connectors.py --selftest             plants each fault and expects it to be caught

1. J303, J304 against the Digilent Pmod Interface Specification 1.3.1, figure 5: a host socket on the board's east edge,
   seen from above, has pin 1 at the north end and VCC at the south.  Of the right-angle socket's two rows of pins the
   inboard one belongs to the upper contacts (its leads go over the lower ones), which are Pmod pins 1-6.
2. J602 RAILS: every name printed above the header is the net of the pin straight below it, in the row next to the names,
   and the other row is all ground.
3. J601: "+5V" and "GND" each beside its own pin.
4. J501, J502 (USB-C): VBUS on A4 A9 B4 B9, ground on A1 A12 B1 B12, CC1 and CC2 each to its own 5.1 k to ground.
"""
import copy
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "gen"))
from sexp import parse, kids, kid, val

BOARD = os.path.join(ROOT, "ECP5-2ADC-2DAC.kicad_pcb")


def read(path):
    """pads[(ref, num)] = (x, y, net); values[ref]; texts = [(text, x, y)] on the front silkscreen."""
    d = parse(open(path, encoding="utf-8").read())[0]
    nets = {str(val(n, 1)): str(val(n, 2)) for n in kids(d, "net")}
    pads, values, texts = {}, {}, []
    for fp in kids(d, "footprint"):
        ref = value = None
        for p in kids(fp, "property"):
            if val(p, 1) == "Reference":
                ref = val(p, 2)
            if val(p, 1) == "Value":
                value = val(p, 2)
        at = kid(fp, "at")
        fx, fy = float(val(at, 1)), float(val(at, 2))
        rot = math.radians(float(val(at, 3)) if len(at) > 3 else 0.0)
        values[ref] = value
        for p in kids(fp, "pad"):
            a = kid(p, "at"); n = kid(p, "net")
            x, y = float(val(a, 1)), float(val(a, 2))
            if n is None or not str(val(p, 1)):
                continue
            name = str(val(n, len(n) - 1))
            pads[(ref, str(val(p, 1)))] = (fx + x * math.cos(rot) + y * math.sin(rot), fy - x * math.sin(rot) + y * math.cos(rot), nets.get(name, name))
    for t in kids(d, "gr_text"):
        if str(val(kid(t, "layer"), 1)) == "F.SilkS" or str(val(kid(t, "layer"), 1)) == "F.Silkscreen":
            a = kid(t, "at"); texts.append((str(val(t, 1)), float(val(a, 1)), float(val(a, 2))))
    return pads, values, texts


def through(ref_from, net, pads):
    """The net on the far side of the one series resistor on `net`, or None."""
    for (r, n), (x, y, m) in pads.items():
        if m == net and r.startswith("R") and r != ref_from:
            o = [v[2] for (r2, n2), v in pads.items() if r2 == r and n2 != n]
            if len(o) == 1:
                return r, o[0]
    return None, None


def check(board):
    pads, values, texts = board
    bad, said = [], []
    # 1. the Pmods
    for ref, port in (("J303", "PMODA_"), ("J304", "PMODB_")):
        ps = {n: v for (r, n), v in pads.items() if r == ref}
        xs = sorted({round(v[0], 1) for v in ps.values()}); ys = sorted({round(v[1], 1) for v in ps.values()})
        if len(xs) != 2 or len(ys) != 6:
            bad.append("%s: pads do not make 2 rows of 6 along the east edge (%s, %s)" % (ref, xs, ys)); continue
        where = {(round(v[0], 1), round(v[1], 1)): (n, v[2]) for n, v in ps.items()}
        for row, x in enumerate(xs):                                  # 0: inboard, Pmod pins 1-6; 1: outboard, 7-12
            for k, y in enumerate(ys):                                # from the north
                pin = 1 + k + 6 * row
                num, net = where[(x, y)]
                if k < 4:
                    far = None if net in ("GND", "+3V3") else through(ref, net, pads)[1]
                    got, want = (far or net).split("/")[-1], "%s%d" % (port, k + 4 * row)
                else:
                    got, want = net, "GND" if k == 4 else "+3V3"
                if got != want:
                    bad.append("%s: Pmod pin %d (pad %s) carries %s, the standard's place for %s" % (ref, pin, num, got, want))
        said.append("%s: pin 1 at the north end, inboard; ground and 3.3 V at the south" % ref)
    # 2. the RAILS header
    short = {"+3V3_ADC": "3V3A", "+3V3_DAC": "3V3D", "+1V0_PHY": "1V0"}
    ps = {n: v for (r, n), v in pads.items() if r == "J602"}
    ytop = min(v[1] for v in ps.values()); ybot = max(v[1] for v in ps.values())
    names = {short.get(v[2], v[2]) for v in ps.values()} - {"GND"}
    printed = [(t, x, y) for t, x, y in texts if t in names and ytop - 6 < y < ybot + 6 and min(v[0] for v in ps.values()) - 1.3 < x < max(v[0] for v in ps.values()) + 1.3]
    if len(printed) != 9:
        bad.append("J602: %d rail names printed beside it, not 9" % len(printed))
    for t, x, y in printed:
        near = ytop if abs(y - ytop) < abs(y - ybot) else ybot
        n, v = min(((n, v) for n, v in ps.items() if abs(v[1] - near) < 0.1), key=lambda nv: abs(nv[1][0] - x))
        if short.get(v[2], v[2]) != t:
            bad.append("J602: \"%s\" is printed beside pin %s, which is %s" % (t, n, v[2]))
        far = [v2 for v2 in ps.values() if abs(v2[1] - near) > 1 and abs(v2[0] - v[0]) < 0.1]
        if [f[2] for f in far] != ["GND"]:
            bad.append("J602: the pin across from %s is not ground" % t)
    said.append("J602: nine names, each beside its own rail; the other row all ground")
    # 3. the bench input
    for num, name in (("1", "GND"), ("2", "+5V")):
        x, y, net = pads[("J601", num)]
        other = pads[("J601", "2" if num == "1" else "1")]
        ts = [(math.hypot(tx - x, ty - y), math.hypot(tx - other[0], ty - other[1])) for t, tx, ty in texts if t == name]
        if not ts or min(ts)[0] > 6.5 or min(ts)[0] >= min(ts)[1]:
            bad.append("J601: no \"%s\" printed beside pin %s" % (name, num))
        if (net == "GND") != (name == "GND"):
            bad.append("J601: pin %s is %s, printed %s" % (num, net, name))
    said.append("J601: +5V and GND each beside its own pin")
    # 4. the USB-Cs
    for ref in ("J501", "J502"):
        g = lambda p: pads.get((ref, p), (0, 0, "?"))[2]
        for p in ("A1", "A12", "B1", "B12"):
            if g(p) != "GND":
                bad.append("%s: %s is %s, not ground" % (ref, p, g(p)))
        if len({g(p) for p in ("A4", "A9", "B4", "B9")}) != 1 or "GND" in g("A4"):
            bad.append("%s: the four VBUS pins are not one net" % ref)
        cc = []
        for p in ("A5", "B5"):
            r, far = through(ref, g(p), pads)
            cc.append(r)
            if far != "GND" or not (values.get(r) or "").startswith("5.1k"):
                bad.append("%s: %s reaches %s through %s (%s), not ground through 5.1 k" % (ref, p, far, r, values.get(r)))
        if len(set(cc)) != 2:
            bad.append("%s: CC1 and CC2 share a resistor" % ref)
        said.append("%s: VBUS, ground, CC1 and CC2 as the USB-C receptacle has them" % ref)
    return bad, said


def selftest(board):
    """Each fault planted in a copy of the board: every one must be caught."""
    def plant(fn):
        b = copy.deepcopy(board); fn(b[0], b[1], b[2]); return check(b)[0]
    def flip(ref):
        def f(p, v, t):
            ks = [k for k in p if k[0] == ref]; s = sum(p[k][1] for k in ks) * 2 / len(ks)
            for k in ks:
                p[k] = (p[k][0], s - p[k][1], p[k][2])
        return f
    def rows(p, v, t):
        ks = [k for k in p if k[0] == "J602"]; s = sum(p[k][1] for k in ks) * 2 / len(ks)
        for k in ks:
            p[k] = (p[k][0], s - p[k][1], p[k][2])
    def j601(p, v, t):
        a, b = p[("J601", "1")], p[("J601", "2")]
        p[("J601", "1")], p[("J601", "2")] = (b[0], b[1], a[2]), (a[0], a[1], b[2])
    def cc(p, v, t):
        p[("J501", "B5")] = p[("J501", "B5")][:2] + (p[("J501", "A5")][2],)
    n = 0
    before = set(check(board)[0])                                      # a fault counts as caught only by a failure the untouched board does not have
    for name, fn in (("Pmod A end for end (rev A's fault)", flip("J303")), ("Pmod B end for end", flip("J304")),
                     ("RAILS rows exchanged (rev A's fault)", rows), ("J601 the other way round", j601), ("CC2 tied to CC1", cc)):
        bad = [b for b in plant(fn) if b not in before]
        print("%-40s %s" % (name, "caught: " + bad[0] if bad else "NOT CAUGHT")); n += not bad
    return n


def main(argv):
    path = next((a for a in argv[1:] if not a.startswith("-")), BOARD)
    board = read(path)
    if "--selftest" in argv:
        n = selftest(board); own = len(check(board)[0])
        print("RESULT: %s%s" % ("FAIL" if n else "every planted fault caught", "; the untouched board itself fails %d" % own if own else "")); return 1 if n else 0
    bad, said = check(board)
    for b in bad:
        print("FAIL", b)
    if not bad:
        print("\n".join(said))
    print("RESULT: %s" % ("FAIL, %d" % len(bad) if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
