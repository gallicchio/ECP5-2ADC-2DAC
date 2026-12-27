#!/usr/bin/env python3
"""A coat of silkscreen ink between a connector's grounded metal and the tracks and vias of other nets that run under it.

    python3 pcb/shell_ink.py                      lay the coat on the board file (after pcb/build_pcb.py), then check it
    python3 pcb/shell_ink.py --check [ZIP]        check only, on the plotted files; default: the release's Gerber zip
    python3 pcb/shell_ink.py --planted            the check against faults put into the plotted data

Solder mask is paint: ai-pcb-design (guide/mechanical, "No track of another net under a connector's metal shell") asks for no such
track, or for ink over it.  Here moving them would mean a new route, so ink it is.  Where the metal is, from the makers' drawings:

    SMA   BWSMA-KWE-Z001 (page 6): a 6 mm square of brass, with PTFE inside a 4.2 mm circle round the centre pin
    USB-C USB4105 (sheet 1, the view from below): steel from 1.54 mm in front of the body's rear face; plastic behind it,
          and the shell's lower corners are round: it is flat to 1.28 mm from either side
    HDMI  A71-05H4-111N1 (sheet 1): steel from the contacts' tails to the front

The RJ45's underside is plastic over the pairs, and the microSD socket's too.  Both rev A boards have these tracks without ink, and
board A works: this is a precaution (BenchRF's session asked, 2026-12-26).  The ink stays 0.15 mm from every opening in the mask.
"""
import math, os, re, subprocess, sys, tempfile, uuid, zipfile
sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import mask_dams as M                                      # its Gerber reader; it finds a python with shapely if this one has none
import shapely
from shapely.geometry import Point, box
from shapely.affinity import rotate, translate
NAME = "ECP5-2ADC-2DAC"
PCB = os.path.join(ROOT, NAME + ".kicad_pcb")
ZIP = os.path.join(ROOT, "mfg", "release", NAME + "_gerbers.zip")
KICAD = os.environ.get("KICAD_APPIMAGE", os.path.expanduser("~/.local/bin/kicad-10.0.7-x86_64.AppImage"))
CLEAR, OVER, SLOP = 0.15, 0.25, 0.10                       # ink to an opening; ink past the copper; how far the metal may lie off its drawing
TAG = uuid.UUID("5be11a7e-0000-4000-8000-000000000000")    # our patches' uuids come from this one, so a second run replaces them


def metal(fp):
    """The metal's outline seen from above, in the footprint's own frame with y up, or None."""
    if "BWSMA-KWE" in fp:
        return box(-3 - SLOP, -3 - SLOP, 3 + SLOP, 3 + SLOP).difference(Point(0, 0).buffer(2.1 - SLOP, 32))
    if "USB4105" in fp:                                    # the body's rear face is at y = -3.68 on KiCad's page, +3.68 here
        return box(-3.6, -3.67 - SLOP, 3.6, 3.68 - 1.54 + SLOP)      # its lower corners are round: flat to 3.19 mm from the middle
    if "A71-05H4" in fp:                                   # the body 11.2 mm wide; its pads' openings are taken off below
        return box(-5.6 - SLOP, -4.1 - SLOP, 5.6 + SLOP, 2.4 + SLOP)
    return None


def connectors(text):
    """[(ref, metal on the board, y up)] of the front's connectors with grounded metal on the board."""
    out = []
    for f in re.finditer(r'\n\t\(footprint "([^"]*)"(.*?)\n\t\)', text, re.S):
        g = metal(f[1])
        if g is None:
            continue
        ref = re.search(r'"Reference" "([^"]*)"', f[2])[1]
        assert re.search(r'\n\t\t\(layer "F\.Cu"\)', f[2]), ref + " is not on the front"
        a = [float(v) for v in re.search(r'\n\t\t\(at ([^)]*)\)', f[2])[1].split()] + [0.0]
        out.append((ref, translate(rotate(g, a[2], origin=(0, 0)), a[0], -a[1])))
    n = {k: sum(1 for r, _ in out if r in v) for k, v in (("SMA", ("J101", "J102", "J204", "J205", "J301", "J302")), ("USB-C", ("J501", "J502")), ("HDMI", ("J503",)))}
    if n != {"SMA": 6, "USB-C": 2, "HDMI": 1} or len(out) != 9:
        raise SystemExit("shell_ink: FAIL: the connectors with metal are %s, not six SMA, two USB-C and the HDMI" % [r for r, _ in out])
    return out


def plots(z):
    """The front's copper as things, its mask openings and its ink as shapes, from a zip of plots."""
    rd = lambda l: [t for d, t in M.gerber(z.read("%s-F_%s.gbr" % (NAME, l)).decode()) if d]
    return rd("Cu"), shapely.union_all([t.shape for t in rd("Mask")]), shapely.union_all([t.shape for t in rd("Silkscreen")])


def bare(cu, openings, where):
    """{net: the copper that lies under the metal with mask alone over it}"""
    out = {}
    for t in cu:
        if t.net != "GND" and t.shape.intersects(where):
            out[t.net or "(no net)"] = shapely.union_all([out.get(t.net or "(no net)", Point()), t.shape.intersection(where).difference(openings)])
    return {n: g for n, g in out.items() if g.area > 1e-4}


def check(conn, cu, openings, ink):
    """(faults, square mm of other nets' copper under metal).  A sliver beside an opening, where ink may not lie, is allowed for."""
    faults, total = [], 0.0
    for ref, g in conn:
        for net, c in sorted(bare(cu, openings, g).items()):
            total += c.area
            left = c.difference(ink).difference(openings.buffer(CLEAR + 0.02))
            if left.area > 0.002:
                x, y = left.representative_point().coords[0]
                faults.append("%s: %.3f mm2 of %s under its metal with no ink over it, at (%.2f, %.2f)" % (ref, left.area, net, x, -y))
    return faults, total


def plot(path):
    """A zip of the three front plots of a board file, made as the release makes them."""
    k = [KICAD, "kicad-cli"] if os.path.exists(KICAD) else ["kicad-cli"]
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run(k + ["pcb", "export", "gerbers", "-o", d, "--layers", "F.Cu,F.Mask,F.Silkscreen", "--no-protel-ext", "--subtract-soldermask", path],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("shell_ink: FAIL: kicad-cli: " + r.stderr[-300:])
        p = os.path.join(d, "z.zip")
        with zipfile.ZipFile(p, "w") as z:
            for f in os.listdir(d):
                if f.endswith(".gbr"):
                    z.write(os.path.join(d, f), f)
        return plots(zipfile.ZipFile(p))


def lay():
    text = open(PCB, encoding="utf-8").read()
    ours = r'\t\(gr_poly\n(?:(?!\n\t\)).)*?\(uuid "5be11a7e-[^"]*"\)\n\t\)\n'
    text = re.sub(ours, "", text, flags=re.S)
    conn = connectors(text)
    open(PCB, "w", encoding="utf-8").write(text)
    cu, openings, _ = plot(PCB)
    body, n = [], 0
    for ref, g in conn:
        under = bare(cu, openings, g)
        if not under:
            continue
        patch = shapely.union_all(list(under.values())).buffer(OVER, 4).intersection(g.buffer(OVER, 4)).difference(openings.buffer(CLEAR + 0.01, 8)).simplify(0.005)
        for p in shapely.get_parts(patch):
            if p.area < 0.03:
                continue
            assert not p.interiors, ref + ": a patch with a hole"
            pts = " ".join("(xy %.4f %.4f)" % (x, -y) for x, y in list(p.exterior.coords)[:-1])
            body.append('\t(gr_poly\n\t\t(pts\n\t\t\t%s\n\t\t)\n\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type solid)\n\t\t)\n\t\t(fill yes)\n\t\t(layer "F.SilkS")\n\t\t(uuid "5be11a7e-%s")\n\t)\n'
                        % (pts, str(uuid.uuid5(TAG, "%s %d" % (ref, n)))[9:]))
            n += 1
    at = text.rindex("\t(embedded_fonts no)\n)")
    open(PCB, "w", encoding="utf-8").write(text[:at] + "".join(body) + text[at:])
    faults, total = check(conn, *plot(PCB))
    return n, faults, total


def main(argv):
    if not argv:
        n, faults, total = lay()
        say = "%d patches laid" % n
    else:
        z = zipfile.ZipFile(next((a for a in argv if not a.startswith("-")), ZIP))
        conn = connectors(open(PCB, encoding="utf-8").read())
        cu, openings, ink = plots(z)
        faults, total = check(conn, cu, openings, ink)
        say = "the plotted files"
        if "--planted" in argv:
            if faults:
                raise SystemExit("shell_ink: FAIL: the files have faults of their own: " + faults[0])
            miss = 0
            for ref, g in conn:                            # each connector in turn: its ink taken away, then a new track under its metal
                if bare(cu, openings, g):
                    f = check(conn, cu, openings, ink.difference(g.buffer(1)))[0]
                    miss += not any(x.startswith(ref + ":") for x in f)
                x, y = g.difference(openings.buffer(0.5)).difference(ink.buffer(0.3)).representative_point().coords[0]
                f = check(conn, cu + [M.Thing(Point(x, y).buffer(0.1), "PLANTED", None, "stroke")], openings, ink)[0]
                miss += not any(x.startswith(ref + ":") and "PLANTED" in x for x in f)
            print("shell_ink: %s" % ("FAIL: %d planted faults missed" % miss if miss else "every planted fault found, at %d connectors" % len(conn)))
            return 1 if miss else 0
    for f in faults:
        print("FAIL " + f)
    print("shell_ink: %s: %s; %.2f mm2 of other nets' copper under the metal of %d connectors, %s" % ("FAIL" if faults else "ok", say, total, 9, "%d places without ink" % len(faults) if faults else "all of it under ink"))
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
