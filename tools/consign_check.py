#!/usr/bin/env python3
"""Which of this board's parts JLCPCB cannot supply today: is anything to be consigned (~/pcbs/CONSIGNMENT.md)?

    python3 tools/consign_check.py                 # 2 assembled boards
    python3 tools/consign_check.py --boards 5
    python3 tools/consign_check.py C1521614        # is this code still on the board, and is it still short?

Reads the codes the design orders (build/lcsc.json, which build.py writes from gen/parts.py) and asks JLCPCB's catalogue for
each, live, past jlc_api's 24 h cache.  About 15 s; writes nothing.  Free stock is the smaller of stockCount and
canPresaleNumber (some of the shelf is promised to other orders).  SHORT: less than the boards and JLCPCB's spares take.
THIN: less than ten times that.  Pieces bought ahead (OWNED, below) count as free.  Exit 1 if a part is SHORT and no stand-in below covers it, 2 if a query failed.
It cannot know whether an order is open or placed: bringup/STATUS.md and the end of CLAUDE_CODE_CHAT.md say.
"""
import argparse, collections, json, os, sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import jlc_api

# Stand-ins that go on the same land with no change to the drawing.  Using one means changing its code in gen/parts.py and
# a new build and release, and is Jason's choice.
# (Rev B, 2026-12-25, took rev A's four sold-out parts off the board; three of them are now the stand-ins of their replacements.  The fourth, the USB-C jack, came back
# on 2026-12-30, and its replacement is the stand-in.)
STANDINS = {
    "C653820": [("C578873", "AD9767ASTZ: the same chip in a tray instead of on a reel")],
    "C1550826": [("C1550834", "LFE5U-45F-6BG256C: the slowest grade, 0..85 C; the gateware is built for it"), ("C1551409", "LFE5U-45F-8BG256C: the fastest grade, 0..85 C"), ("C1551291", "LFE5U-45F-7BG256C"),
                 ("C1550825", "LFE5U-45F-8BG256I"), ("C1551083", "LFE5U-45F-6BG256I")],      # (none on the shelf on 2026-12-31: buy one of them ahead.  Going back to the 25F is Jason's choice: git tag revB-25F-release)
    "C202202": [("C7836", "rev A's buffer, the same TI part without the automotive grade"), ("C2862344", "the same on a small reel (T for R)")],
    "C5184243": [("C3025063", "USB4105-GF-A-060: the same land, shell stakes 0.60 mm long, not 1.20: a weaker hold")],
    "C131196": [("C145262", "rev A's photodiode, VBPW34S: the same land and polarity, 55 against 35 uA at 1 mW/cm2")],
}

# Bought ahead by Jason on 2026-12-30 for rev B, in "My parts lib" at JLCPCB (~/pcbs/GLOBAL_SOURCING.md, section 1).  Take a line out once an order has used it.
OWNED = {"C653820": 3, "C514277": 2, "C5742665": 3}
# Pre-ordered, not there yet: does not count.  Move a line to OWNED once Jason sees the pieces in "My parts lib".
PREORDERED = {"C1550826": (3, "2026-12-31")}


def ask(code):
    try:
        for it in jlc_api._post(code, 5):
            if (it.get("componentCode") or "").upper() == code:
                return it
        return {}
    except Exception as e:
        return e


def free(it):
    return min(int(it.get("stockCount") or 0), int(it.get("canPresaleNumber") or 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", type=str.upper)
    ap.add_argument("--boards", type=int, default=2)
    a = ap.parse_args()
    refs = collections.defaultdict(list)
    for ref, code in json.load(open(os.path.join(HERE, "..", "build", "lcsc.json"))).items():
        refs[code].append(ref)
    for c in a.codes:
        if c not in refs:
            print("%-9s NOT ON THE BOARD any more: nothing to buy for it" % c)
    codes = [c for c in (a.codes or sorted(refs)) if c in refs]
    subs = [s for c in codes for s, _ in STANDINS.get(c, [])]
    with ThreadPoolExecutor(3) as ex:                     # three at a time: polite to their server
        got = dict(zip(codes + subs, ex.map(ask, codes + subs)))
    failed = [c for c, it in got.items() if isinstance(it, Exception)]
    uncovered = 0
    for c in codes:
        it = got[c]
        if c in failed:
            print("%-9s QUERY FAILED: %s" % (c, it)); continue
        need = len(refs[c]) * a.boards
        want, have = need + int(it.get("lossNumber") or 0), free(it)
        own = OWNED.get(c, 0)
        if own:
            print("%-9s OWNED %d of %d needed for %d boards are in My parts lib%s" % (c, own, want, a.boards, "" if own >= want else ": the rest from the shelf"))
        have += own
        if c in PREORDERED:
            print("%-9s PRE-ORDERED %d on %s, not in My parts lib yet: do not order the boards before they are" % ((c,) + PREORDERED[c]))
        state = "SHORT" if have < want else "THIN" if have < 10 * want else "ok"
        if state == "ok" and not a.codes:
            continue
        print("%-9s %-5s %-20s %s: %d a board, %d for %d boards with spares, %d free, $%.2f" % (
            c, state, it.get("componentModelEn") or "(not listed)", ",".join(refs[c][:4]), len(refs[c]), want, a.boards, have, jlc_api.unit_price(it, want)))
        covered = False
        for s, why in STANDINS.get(c, []):
            si = got[s]
            if isinstance(si, Exception) or not si:
                print("            stand-in %s: no answer" % s); continue
            sw = need + int(si.get("lossNumber") or 0)
            covered |= free(si) >= sw
            print("            stand-in %s %s: %d free, $%.2f; %s" % (s, si.get("componentModelEn"), free(si), jlc_api.unit_price(si, sw), why))
        uncovered += state == "SHORT" and not covered
    print("%d codes asked for %d boards: %s" % (len(codes), a.boards, "%d SHORT with no stand-in in stock: consign or change the part" % uncovered if uncovered
          else "nothing has to be consigned"))
    if failed:
        print("%d queries failed: not a full answer, run it again" % len(failed))
    return 2 if failed else 1 if uncovered else 0


if __name__ == "__main__":
    sys.exit(main())
