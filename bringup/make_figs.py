#!/usr/bin/env python3
"""The bring-up's cabling pictures: bringup/figs/visit*.png, one per physical configuration of BRINGUP.md.

    python3 bringup/make_figs.py

Each is the board's own 3D render (revA/render-top.png: the boards on the bench are rev A) as it lies on the
bench, SMAs to the left, with a ring round each place a cable or a probe goes and a label saying what goes there.
Positions come from build/placement.json (board millimetres), so a moved part moves its ring; the render shows the
whole board with nothing else opaque in it, so millimetres map straight to pixels (the mapping is checked below against
the picture's own opaque area).
"""
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD_W, BOARD_H = 158.0, 119.0                      # mm (README.md)
SCALE = 1.5                                          # the render is 1376 px wide: enlarged so the labels read on a phone
MARGIN_L, MARGIN_R, MARGIN_T, MARGIN_B = 520, 560, 90, 120

RED, BLUE, GREEN, ORANGE, PURPLE, GREY = (220, 40, 40), (40, 90, 220), (20, 150, 60), (230, 130, 0), (150, 60, 190), (90, 90, 90)


def font(size, bold=False):
    for name in (('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'),):
        for d in ('/usr/share/fonts/truetype/dejavu/', '/usr/share/fonts/dejavu/'):
            if os.path.exists(d + name):
                return ImageFont.truetype(d + name, size)
    return ImageFont.load_default()


class Fig:
    def __init__(self, title, subtitle=''):
        src = Image.open(os.path.join(PROJECT, 'revA', 'render-top.png')).convert('RGBA')
        # the board is the dark green rectangle: its bounding box in the render, found from the pixels
        px = src.load(); w, h = src.size
        xs = [x for x in range(w) if sum(1 for y in range(0, h, 4) if _is_board(px[x, y])) > h // 16]
        ys = [y for y in range(h) if sum(1 for x in range(0, w, 4) if _is_board(px[x, y])) > w // 16]
        self.bx0, self.bx1, self.by0, self.by1 = min(xs), max(xs), min(ys), max(ys)
        assert abs((self.bx1 - self.bx0) / (self.by1 - self.by0) - BOARD_W / BOARD_H) < 0.02, 'the render is not the whole board'
        crop = src.crop((self.bx0 - 70, self.by0 - 20, self.bx1 + 20, self.by1 + 20))
        self.ox, self.oy = 70, 20                      # the board's corner inside the crop
        self.k = (self.bx1 - self.bx0) / BOARD_W * SCALE
        crop = crop.resize((int(crop.width * SCALE), int(crop.height * SCALE)), Image.LANCZOS)
        self.im = Image.new('RGB', (crop.width + MARGIN_L + MARGIN_R, crop.height + MARGIN_T + MARGIN_B), (255, 255, 255))
        self.im.paste(crop, (MARGIN_L, MARGIN_T), crop)
        self.d = ImageDraw.Draw(self.im)
        self.d.text((20, 14), title, fill=(0, 0, 0), font=font(34, True))
        if subtitle:
            self.d.text((20, 54), subtitle, fill=(60, 60, 60), font=font(22))
        self.taken = {'L': [], 'R': []}
        self.place = json.load(open(os.path.join(PROJECT, 'revA', 'build', 'placement.json')))

    def xy(self, where, dx=0.0, dy=0.0):
        x, y = (self.place[where][0], self.place[where][1]) if isinstance(where, str) else where
        return (MARGIN_L + (self.ox * SCALE) + (x + dx) * self.k, MARGIN_T + (self.oy * SCALE) + (y + dy) * self.k)

    def ring(self, where, color, r=4.5, dx=0.0, dy=0.0, box=None):
        x, y = self.xy(where, dx, dy)
        if box:
            w, h = box[0] * self.k / 2, box[1] * self.k / 2
            self.d.rectangle((x - w, y - h, x + w, y + h), outline=color, width=5)
        else:
            rr = r * self.k
            self.d.ellipse((x - rr, y - rr, x + rr, y + rr), outline=color, width=5)
        return x, y

    def label(self, where, text, color, side, r=4.5, dx=0.0, dy=0.0, box=None, y_slot=None):
        """A ring (or box) at `where` and a label in the left or right margin, joined by a line."""
        x, y = self.ring(where, color, r, dx, dy, box)
        f = font(21, True)
        lines = text.split('\n')
        h = 27 * len(lines) + 14
        w = max(self.d.textlength(s, font=f) for s in lines) + 20
        want = (y_slot if y_slot is not None else y) - h / 2
        ly = max(MARGIN_T + 4, want)
        for (a, b2) in sorted(self.taken[side]):          # move down past any label already there
            if ly < b2 + 8 and ly + h > a - 8:
                ly = b2 + 8
        self.taken[side].append((ly, ly + h))
        lx = 14 if side == 'L' else self.im.width - MARGIN_R + 14 + 0
        if side == 'L':
            lx = max(8, MARGIN_L - 30 - w)
        self.d.rectangle((lx, ly, lx + w, ly + h), outline=color, width=3, fill=(255, 255, 255))
        for i, s in enumerate(lines):
            self.d.text((lx + 10, ly + 7 + 27 * i), s, fill=color, font=f)
        edge = (lx + w, ly + h / 2) if side == 'L' else (lx, ly + h / 2)
        rim = (box[0] * self.k / 2 if box else r * self.k)
        self.d.line((edge[0], edge[1], x - rim if side == 'L' else x + rim, y), fill=color, width=4)

    def jumper(self, a, b, color, text, bulge=10.0, text_bulge=34.0):
        """An SMA cable from connector a to connector b, drawn as a loop off the left edge; its name stands left of
        every loop (text_bulge), level with the middle of its own."""
        xa, ya = self.xy(a, dx=-6.5); xb, yb = self.xy(b, dx=-6.5)
        self.ring(a, color, 4.5, dx=-3.0); self.ring(b, color, 4.5, dx=-3.0)
        x_out = xa - bulge * self.k
        self.d.line((xa, ya, x_out, ya, x_out, yb, xb, yb), fill=color, width=9, joint='curve')
        f = font(21, True)
        w = self.d.textlength(text, font=f)
        tx, ty = xa - text_bulge * self.k - w - 14, (ya + yb) / 2 - 14
        self.d.line((tx + w + 8, ty + 13, x_out, ty + 13), fill=color, width=3)
        self.d.rectangle((tx - 8, ty - 6, tx + w + 8, ty + 32), fill=(255, 255, 255), outline=color, width=3)
        self.d.text((tx, ty), text, fill=color, font=f)

    def note(self, text, color=(0, 0, 0)):
        f = font(21)
        y = self.im.height - MARGIN_B + 18
        self.d.rectangle((MARGIN_L, y - 8, self.im.width - MARGIN_R, self.im.height - 6), fill=(255, 255, 235))
        for i, s in enumerate(text.split('\n')):
            self.d.text((MARGIN_L + 10, y + 27 * i), s, fill=color, font=f)

    def save(self, name):
        os.makedirs(os.path.join(HERE, 'figs'), exist_ok=True)
        path = os.path.join(HERE, 'figs', name)
        # 128 colours: a third of the full-colour PNG's size, and the labels stay sharp (these files are in git)
        self.im.quantize(colors=128, method=Image.MEDIANCUT, dither=Image.NONE).save(path, optimize=True)
        print(path, self.im.size)
        return path


def _is_board(p):
    r, g, b, a = p
    return a > 128 and g > r + 8 and g > b + 4 and r < 90        # the solder mask's green


def zoom(name, title, subtitle, x0, y0, x1, y1, points, note='', z=5.0, shunts=()):
    """A close-up of the render, board millimetres (x0, y0)-(x1, y1) enlarged z times, with numbered points.  `points`:
    (n, (x, y) in board mm, label, colour, side 'L' or 'R').  Pad positions come from the board file (its origin is
    placement.json's plus 25 mm in x and y).  `shunts`: ((x, y), (x, y), colour), a jumper drawn over two pins."""
    src = Image.open(os.path.join(PROJECT, 'revA', 'render-top.png')).convert('RGBA')
    px = src.load(); w, h = src.size
    xs = [x for x in range(w) if sum(1 for y in range(0, h, 4) if _is_board(px[x, y])) > h // 16]
    bx0 = min(xs); k0 = (max(xs) - bx0) / BOARD_W
    ys = [y for y in range(h) if sum(1 for x in range(0, w, 4) if _is_board(px[x, y])) > w // 16]
    by0 = min(ys)
    crop = src.crop((int(bx0 + x0 * k0), int(by0 + y0 * k0), int(bx0 + x1 * k0), int(by0 + y1 * k0)))
    crop = crop.resize((int(crop.width * z), int(crop.height * z)), Image.LANCZOS)
    ml, mr, mt, mb = 470, 470, 100, 40 + 30 * (note.count('\n') + 1 if note else 0)
    im = Image.new('RGB', (crop.width + ml + mr, crop.height + mt + mb), (255, 255, 255))
    im.paste(crop, (ml, mt), crop)
    d = ImageDraw.Draw(im)
    d.text((20, 14), title, fill=(0, 0, 0), font=font(34, True))
    d.text((20, 58), subtitle, fill=(60, 60, 60), font=font(22))
    kk = k0 * z

    def at(x, y):
        return ml + (x - x0) * kk - (int(bx0 + x0 * k0) - (bx0 + x0 * k0)) * z, mt + (y - y0) * kk - (int(by0 + y0 * k0) - (by0 + y0 * k0)) * z
    taken = {'L': [], 'R': []}
    f, fn = font(21, True), font(26, True)
    for a, b, col in shunts:
        (ax, ay), (bx, by) = at(*a), at(*b); m = 1.25 * kk
        d.rounded_rectangle((min(ax, bx) - m, min(ay, by) - m, max(ax, bx) + m, max(ay, by) + m), radius=14, outline=(255, 255, 255), fill=col, width=4)
    for n, (x, y), text, col, side in points:
        cx, cy = at(x, y)
        r = 0.55 * kk
        lines = text.split('\n')
        hh = 27 * len(lines) + 14
        ww = max(d.textlength(s, font=f) for s in lines) + 64
        ly = max(mt, cy - hh / 2)
        for (a, b) in sorted(taken[side]):
            if ly < b + 10 and ly + hh > a - 10:
                ly = b + 10
        taken[side].append((ly, ly + hh))
        lx = ml - 30 - ww if side == 'L' else im.width - mr + 30
        d.line((lx + ww if side == 'L' else lx, ly + hh / 2, cx - r if side == 'L' else cx + r, cy), fill=col, width=4)
        d.rectangle((lx, ly, lx + ww, ly + hh), outline=col, width=3, fill=(255, 255, 255))
        d.text((lx + 12, ly + hh / 2 - 15), str(n), fill=col, font=fn)
        for i, s in enumerate(lines):
            d.text((lx + 50, ly + 7 + 27 * i), s, fill=col, font=f)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=col, width=5)
        d.text((cx + r + 2, cy - r - 30), str(n), fill=col, font=fn, stroke_width=3, stroke_fill=(255, 255, 255))
    if note:
        y = im.height - mb + 14
        d.rectangle((20, y - 8, im.width - 20, im.height - 8), fill=(255, 255, 235))
        for i, s in enumerate(note.split('\n')):
            d.text((30, y + 30 * i), s, fill=(0, 0, 0), font=font(22))
    path = os.path.join(HERE, 'figs', name)
    im.quantize(colors=128, method=Image.MEDIANCUT, dither=Image.NONE).save(path, optimize=True)
    print(path, im.size)
    return path


def driver_probe():
    # REVB 34: the LED driver (U202B, Q201, R2508, R2509; JP2009 EXT to J210).  Pads from the board file, minus 25 mm.
    P = lambda x, y: (x - 25.0, y - 25.0)
    zoom('revb34_driver_probe.png', 'REVB 34: where to touch the Fluke\'s red probe',
         'the LED driver, SMAs to the left; DAC 1 asks for 20 mA; black probe on J602 RAILS GND (top row)',
         8.0, 70.0, 38.0, 90.0, [
             (1, P(48.40, 102.73), 'R2509 (10R), its LOWER pad\n(Q201 emitter):  0.20 V', (220, 40, 40), 'R'),
             (2, P(48.40, 104.22), 'R2508 (100R), its UPPER pad\n(U202 pin 7):  about 0.95 V', (40, 90, 220), 'R'),
             (3, P(48.40, 105.88), 'R2508 (100R), its LOWER pad\n(Q201 base):  about 0.95 V', (20, 150, 60), 'R'),
             (4, P(44.61, 103.60), 'Q201, its lone pin\n(collector):  about 3 V lit,\n4.1 V if no current', (150, 60, 190), 'L'),
             (5, P(50.52, 101.69), 'U202 pin 5, the top-left pin\n(VA1, the DAC):  0.20 V', (230, 130, 0), 'R'),
         ],
         note='R2509\'s UPPER pad is GND.  Pads 1 and 2 are 1.5 mm apart: a slip between them reads in between.\n'
              'The resistors\' and the transistor\'s names are not printed on the board (only U202\'s is).')


def jumper_probe():
    # REVB 34, the last stretch: Q201's collector, JP2009 and J210, with a jumper on J210 in place of the LED
    P = lambda x, y: (x - 25.0, y - 25.0)
    zoom('revb34_jumper_probe.png', 'REVB 34, last step: a jumper on J210 in place of an LED',
         'SMAs to the left.  J501 USB PROG unplugged while the two jumpers go on; then plug it in again, and one reading',
         8.0, 70.0, 42.0, 90.0, [
             ('1', (21.41, 83.60), 'Jumper on JP2009:\nmiddle pin and EXT pin', (150, 60, 190), 'L'),
             ('2', (34.27, 84.60), 'Jumper on J210 LED EXT:\nacross its two pins', (20, 150, 60), 'R'),
             ('3', P(48.40, 104.22), 'Red probe: point 2 again.\nAbout 0.9 V: all good.\nStill 2.98 V: a break\nbeyond the transistor', (40, 90, 220), 'R'),
         ],
         note='Black probe on J602 RAILS GND (top row), as before.  Take the jumper off J210 afterwards.',
         shunts=(((20.14, 83.6), (22.68, 83.6), (150, 60, 190)), ((33.0, 84.6), (35.54, 84.6), (20, 150, 60))))


def tap_question():
    # REVB 27: what was on J108 TAP B and over the ADC in November, from Jason's photo (its pixels, after the crop)
    im = Image.open(os.path.join(PROJECT, 'photos', '20261118_113014.jpg')).crop((1950, 1050, 2750, 1750)).resize((1200, 1050), Image.LANCZOS)
    ml, mr, mt, mb = 20, 590, 100, 20
    out = Image.new('RGB', (1200 + ml + mr, 1050 + mt + mb), (255, 255, 255)); out.paste(im, (ml, mt)); d = ImageDraw.Draw(out)
    d.text((20, 12), 'Board A on 18 November: what has changed since?', fill=(0, 0, 0), font=font(34, True))
    d.text((20, 56), 'Just look; touch nothing here while the board has power.', fill=(60, 60, 60), font=font(22))
    for n, tip, y, col, text in (
            (1, (650, 292), 150, GREEN, 'An EMPTY connector, for comparison\n(J107 TAP A): a small round socket,\nno cable on it'),
            (2, (585, 505), 400, RED, 'J108 TAP B: a thin TAN CABLE is\nplugged on here.  Is it still on,\nor is the socket empty like 1?'),
            (3, (1005, 590), 650, ORANGE, 'A black CLIP lay across the ADC chip.\nIs it, or anything else, still there?'),
            (4, (835, 590), 850, BLUE, 'The ADC chip (U103, AD9238).\nWas anything here cleaned or moved?')):
        lines = text.split('\n'); x0, h = 1200 + ml + 24, 30 * len(lines) + 16; tx, ty = ml + tip[0], mt + tip[1]; sx, sy = x0, y + h / 2
        L = math.hypot(sx - tx, sy - ty); ux, uy = (sx - tx) / L, (sy - ty) / L
        for w, c in ((14, (255, 255, 255)), (7, col)):                      # white under the colour, so it shows on any part of the photo
            d.line((sx, sy, tx + 20 * ux, ty + 20 * uy), fill=c, width=w)
            s = 34 if w == 14 else 28
            d.polygon([(tx - (3 if w == 14 else 0) * ux, ty - (3 if w == 14 else 0) * uy), (tx + s * ux - s * .5 * uy, ty + s * uy + s * .5 * ux), (tx + s * ux + s * .5 * uy, ty + s * uy - s * .5 * ux)], fill=c)
        d.rectangle((x0, y, x0 + 550, y + h), outline=col, width=4, fill=(255, 255, 255))
        d.text((x0 + 12, y + h / 2 - 18), str(n), fill=col, font=font(30, True))
        for i, s in enumerate(lines):
            d.text((x0 + 48, y + 8 + 30 * i), s, fill=col, font=font(22, True))
    path = os.path.join(HERE, 'figs', 'revb27_tap_question.jpg')          # a photo: JPEG keeps its colours
    out.save(path, quality=88); print(path, out.size)


def ref_wires():
    # REVB 27: board A's repair, on the photo of its back (the same scale and origin as microsd_tails, in the board file's own millimetres)
    K, X0, Y0, PX0, PY0, z = 20.0, 130.5, 103.5, 1570.0, 2035.0, 4.2
    px = lambda x, y: (PX0 - (x + 25 - X0) * K, PY0 + (y + 25 - Y0) * K)
    (cx0, cy0), (cx1, cy1) = px(50.4, 48.4), px(38.4, 60.4)
    im = Image.open(os.path.join(PROJECT, 'photos', '20261116_084538.jpg')).convert('RGB').crop((int(cx0), int(cy0), int(cx1), int(cy1)))
    im = im.resize((int(im.width * z), int(im.height * z)), Image.LANCZOS)
    ml, mt = 440, 110
    out = Image.new('RGB', (im.width + ml + 440, im.height + mt + 130), (255, 255, 255)); out.paste(im, (ml, mt)); d = ImageDraw.Draw(out)
    d.text((20, 14), 'REVB 27: two short wires on the BACK of board A', fill=(0, 0, 0), font=font(34, True))
    d.text((20, 60), 'J501 USB PROG unplugged.  Back side up, SMAs to the right.  Behind the ADC chip', fill=(60, 60, 60), font=font(22))
    at = lambda x, y: (ml + (px(x, y)[0] - int(cx0)) * z, mt + (px(x, y)[1] - int(cy0)) * z)
    f = font(21, True)
    for a, b, bulge, col, side, text in (((44.12, 51.62), (44.12, 54.66), 175, RED, 'L', 'Wire 1: the TOP end of C1311\nto the TOP end of C1321\n(REFT_A to REFT_B)'),
                                         ((44.12, 53.70), (44.12, 56.70), -165, BLUE, 'R', 'Wire 2: the BOTTOM end of C1311\nto the BOTTOM end of C1321\n(REFB_A to REFB_B)')):
        (ax, ay), (bx, by) = at(*a), at(*b); s = -1 if side == 'L' else 1
        pts = [(ax + s * abs(bulge) * math.sin(math.pi * t / 30), ay + (by - ay) * t / 30) for t in range(31)]
        for w, c in ((15, (255, 255, 255)), (9, col)):
            d.line(pts, fill=c, width=w, joint='curve')
            for x, y in ((ax, ay), (bx, by)):
                r = 15 if w == 15 else 11
                d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        mx, my = pts[15]; lines = text.split('\n'); ww = max(d.textlength(q, font=f) for q in lines) + 24; h = 28 * len(lines) + 16
        lx = 20 if side == 'L' else out.width - ww - 14; ly = my - h / 2
        d.line((lx + ww if side == 'L' else lx, my, mx, my), fill=(255, 255, 255), width=9); d.line((lx + ww if side == 'L' else lx, my, mx, my), fill=col, width=4)
        d.rectangle((lx, ly, lx + ww, ly + h), outline=col, width=4, fill=(255, 255, 255))
        for i, q in enumerate(lines):
            d.text((lx + 12, ly + 8 + 28 * i), q, fill=col, font=f)
    note = ('C1311 and C1321 are the two LARGER tan capacitors, one above the other, 3 mm apart.  Fine insulated wire, bare only at the ends.\n'
            'Neither wire may touch the other end of either capacitor.  Check before power, in ohms: wire 1 to wire 2 is not a short.')
    d.rectangle((20, out.height - 96, out.width - 20, out.height - 12), fill=(255, 255, 235))
    for i, q in enumerate(note.split('\n')):
        d.text((30, out.height - 88 + 34 * i), q, fill=(0, 0, 0), font=font(21))
    path = os.path.join(HERE, 'figs', 'revb27_ref_wires.jpg'); out.save(path, quality=88); print(path, out.size)


def microsd_tails():
    """CONFIGS 3: J504's nine soldered tails and the five pull-ups beside them, named on the photo of board A's back
    (photos/20261116_084538.jpg; the back seen as it lies, SMAs to the right, so board x runs right to left).  The
    pads' positions are the board file's; the photo's scale and origin were fitted to R6501, R6505 and J504's shell
    tabs (20.0 px per mm)."""
    src = Image.open(os.path.join(PROJECT, 'photos', '20261116_084538.jpg')).convert('RGB')
    K, X0, Y0, PX0, PY0 = 20.0, 130.5, 103.5, 1570.0, 2035.0     # board (130.5, 103.5) mm is photo pixel (1570, 2035)
    px = lambda x, y: (PX0 - (x - X0) * K, PY0 + (y - Y0) * K)
    (cx0, cy1), (cx1, cy0) = px(155.0, 121.0), px(126.0, 94.0)
    z = 3.0
    crop = src.crop((int(cx0), int(cy0), int(cx1), int(cy1))).resize((int((cx1 - cx0) * z), int((cy1 - cy0) * z)), Image.LANCZOS)
    ml, mr, mt, mb = 690, 560, 110, 180
    im = Image.new('RGB', (crop.width + ml + mr, crop.height + mt + mb), (255, 255, 255))
    im.paste(crop, (ml, mt))
    d = ImageDraw.Draw(im)
    d.text((20, 14), 'CONFIGS 3: J504 microSD, its soldered tails and pull-ups (the BACK of the board)', fill=(0, 0, 0), font=font(34, True))
    d.text((20, 60), 'board A, 2026-11-16: the card in, label out, at the locked position.  SMAs to the right, the Pmod end to the left',
           fill=(60, 60, 60), font=font(22))
    at = lambda x, y: (ml + (px(x, y)[0] - int(cx0)) * z, mt + (px(x, y)[1] - int(cy0)) * z)
    f, fn = font(21, True), font(24, True)
    tails = [('9', 102.44, 'CD: card detect, not connected', GREY),
             ('8', 103.54, 'DAT1   (R6505)', BLUE),
             ('7', 104.64, 'DAT0, the answer in SPI mode   (R6504, FPGA T14)', GREEN),
             ('6', 105.74, 'VSS: GND', (0, 0, 0)),
             ('5', 106.84, 'CLK   (FPGA T15, no resistor)', ORANGE),
             ('4', 107.94, 'VDD: +3V3', RED),
             ('3', 109.04, 'CMD, the commands   (R6503, FPGA P12)', PURPLE),
             ('2', 110.14, 'DAT3, chip select in SPI mode   (R6502, FPGA N12)', BLUE),
             ('1', 111.24, 'DAT2   (R6501)', BLUE)]
    for n, y, text, col in tails:                                    # one label per tail, level with it
        cx, cy = at(133.45, y)
        hh = 40
        ww = d.textlength(text, font=f) + 58
        lx = ml - 20 - ww
        d.line((lx + ww, cy, cx - 9, cy), fill=col, width=3)
        d.rectangle((lx, cy - hh / 2, lx + ww, cy + hh / 2), outline=col, width=3, fill=(255, 255, 255))
        d.text((lx + 10, cy - 15), n, fill=col, font=fn)
        d.text((lx + 42, cy - 13), text, fill=col, font=f)
        d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), outline=col, width=3)
    res = [('R6501', 103.5, 'DAT2 (tail 1)'), ('R6502', 105.5, 'DAT3 (tail 2)'), ('R6503', 107.5, 'CMD (tail 3)'),
           ('R6504', 109.5, 'DAT0 (tail 7)'), ('R6505', 111.5, 'DAT1 (tail 8)')]
    for name, y, text in res:
        cx, cy = at(131.32, y)
        s_ = '%s 47k: ringed pad is %s' % (name, text)
        ww = d.textlength(s_, font=f) + 24; hh = 40
        lx = im.width - mr + 20
        d.line((lx, cy, cx + 11, cy), fill=(255, 255, 255), width=3)
        d.rectangle((lx, cy - hh / 2, lx + ww, cy + hh / 2), outline=GREY, width=3, fill=(255, 255, 255))
        d.text((lx + 12, cy - 13), s_, fill=GREY, font=f)
        d.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), outline=(255, 255, 255), width=3)
    note = ('The numbers are the card\'s pin numbers: tail 9 is the one nearest the printed word "microSD", tail 1 the one at the R6505 end.  Each resistor\'s pad\n'
            'nearer the socket is its signal (ringed); its other pad is +3V3.  The resistors stand in the opposite order to the tails: R6501 is DAT2, the far tail.\n'
            'Black probe on an SMA jack\'s body (J504\'s metal shell is connected to nothing).  Powered: tail 4 reads 3.3 V and tail 6 reads 0 V.  The tails are\n'
            '1.1 mm apart: a fine tip, and the board unpowered for any ohms reading.')
    y = im.height - mb + 16
    d.rectangle((20, y - 8, im.width - 20, im.height - 10), fill=(255, 255, 235))
    for i, s_ in enumerate(note.split('\n')):
        d.text((30, y + 34 * i), s_, fill=(0, 0, 0), font=font(22))
    path = os.path.join(HERE, 'figs', 'microsd_tails.png')
    im.quantize(colors=256, method=Image.MEDIANCUT, dither=Image.NONE).save(path, optimize=True)
    print(path, im.size)
    return path


def h23_trial():
    """The sample box (Yongu H23, BUY_FOR_LAB.md; docs/DESIGN.md, last section): what to look at and measure when it comes.
    Left: the board's back (revA/render-bottom.png, board x running right to left).  Right: the box seen from one end,
    drawn from the numbers in the maker's drawing; no box has been measured."""
    im = Image.new('RGB', (2300, 1330), (255, 255, 255)); d = ImageDraw.Draw(im)
    fb, f, fs = font(34, True), font(23, True), font(22)
    d.text((24, 16), 'Trying a board in the sample box (Yongu H23, 125 x 51 x 160 mm)', fill=(0, 0, 0), font=fb)
    d.text((24, 62), 'Board B, bare: no power, no cables, standoffs off.  Slide it in from one end, component side up, in the LOWER pair of slots.', fill=(60, 60, 60), font=fs)

    def tag(x, y, text, col, to=None):
        lines = text.split('\n'); w = max(d.textlength(q, font=f) for q in lines) + 22; h = 29 * len(lines) + 14
        if to:
            sx, sy = min(max(to[0], x), x + w), min(max(to[1], y), y + h); a = math.atan2(to[1] - sy, to[0] - sx)
            d.line((sx, sy, to[0], to[1]), fill=(255, 255, 255), width=10); d.line((sx, sy, to[0], to[1]), fill=col, width=5)
            d.polygon([to] + [(to[0] - 24 * math.cos(a + s), to[1] - 24 * math.sin(a + s)) for s in (-0.4, 0.4)], fill=col)
        d.rectangle((x, y, x + w, y + h), fill=(255, 255, 255), outline=col, width=4)
        for i, q in enumerate(lines):
            d.text((x + 11, y + 7 + 29 * i), q, fill=col, font=f)

    src = Image.open(os.path.join(PROJECT, 'revA', 'render-bottom.png')).convert('RGB')
    x0, x1, y0, y1 = 133, 1242, 142, 977                    # the board in the render, px
    assert abs((x1 - x0) / (y1 - y0) - BOARD_W / BOARD_H) < 0.005
    place = json.load(open(os.path.join(PROJECT, 'revA', 'build', 'placement.json')))
    cx, cy, z, px, py = 100, 112, 0.86, 30, 190
    crop = src.crop((cx, cy, 1330, 1008)); im.paste(crop.resize((int(crop.width * z), int(crop.height * z)), Image.LANCZOS), (px, py))
    k = (x1 - x0) / BOARD_W
    at = lambda x, y: (px + (x1 - x * k - cx) * z, py + (y0 + y * k - cy) * z)
    d.text((30, 142), "The board's BACK", fill=(0, 0, 0), font=font(27, True))
    for y in (0.0, BOARD_H):                                # the strips that ride in the slots
        a, b = at(BOARD_W, y), at(0, y); s = 1 if y == 0 else -1
        d.rectangle((a[0], min(a[1], a[1] + s * 1.5 * k * z), b[0], max(a[1], a[1] + s * 1.5 * k * z)), fill=BLUE)
    tx, ty = at(*place['T401'][:2]); d.rectangle((tx - 6.8 * k * z, ty - 8 * k * z, tx + 6.8 * k * z, ty + 8 * k * z), outline=RED, width=5)
    qx, qy = at(*place['C4951'][:2]); d.rectangle((qx - 3.4 * k * z, qy - 2.3 * k * z, qx + 3.4 * k * z, qy + 2.3 * k * z), outline=ORANGE, width=5)
    tag(330, 296, 'T401 magnetics (black, "G2406S"):\nthe tallest part on the back, up to 4.4 mm.\nIt must not touch the floor of the box', RED, (tx + 6.8 * k * z, ty))
    tag(420, 214, 'C4951 (tan): must clear the screw channel', ORANGE, (qx + 3.4 * k * z, qy))
    tag(330, 800, 'Blue: the two long edges ride in the slots.\nNo part on the back may scrape', BLUE, (at(80, BOARD_H)[0], at(80, BOARD_H)[1] - 6))

    # the box from one end: millimetres from its outside bottom left corner
    K, bx, by = 8.3, 1150, 830
    P = lambda x, y: (bx + x * K, by - y * K)
    box = lambda a, b, c, e, **kw: d.rectangle((P(a, e)[0], P(a, e)[1], P(c, b)[0], P(c, b)[1]), **kw)
    d.text((bx, 142), 'The box from the SMA end, plate off (expected sizes, in mm)', fill=(0, 0, 0), font=font(27, True))
    metal = (175, 178, 184)
    box(0, 0, 125, 51, fill=metal); box(2, 2, 123, 49, fill=(255, 255, 255))
    ledge = (51 - 37.5) / 2
    for flip in (0, 1):
        for m in (0, 1):
            def b2(a, b, c, e, col):
                a, c = (125 - c, 125 - a) if m else (a, c); b, e = (51 - e, 51 - b) if flip else (b, e); box(a, b, c, e, fill=col)
            b2(2, 5.5, 4.475, ledge, metal); b2(2, ledge + 1.8, 4.475, ledge + 2.8, metal); b2(2, 2, 6, 5.2, metal)
            hx, hy = (125 - 118.3) / 2, (51 - 44.3) / 2
            X, Y = P(125 - hx if m else hx, 51 - hy if flip else hy); r = 1.45 * K; d.ellipse((X - r, Y - r, X + r, Y + r), fill=(60, 60, 60))
    box(3, ledge, 122, ledge + 1.6, fill=(30, 105, 60)); tc = 125 / 2 + BOARD_H / 2 - place['T401'][1]; box(tc - 7.5, ledge - 4.4, tc + 7.5, ledge, fill=(35, 35, 35))      # seen from the SMA end
    tag(bx + 250, by - 340, 'Board: the LOWER slots,\ncomponent side up', GREEN, P(62, ledge + 1.6))
    tag(bx + 560, by - 230, 'T401: about 0.4 mm or more\nof air under it', RED, P(tc, ledge - 2.2))

    def dim(a, b, text, tx, ty):
        (ax, ay), (cx2, cy2) = P(*a), P(*b); d.line((ax, ay, cx2, cy2), fill=PURPLE, width=4)
        for X, Y in ((ax, ay), (cx2, cy2)):
            d.ellipse((X - 6, Y - 6, X + 6, Y + 6), fill=PURPLE)
        w = d.textlength(text, font=f); d.rectangle((tx - 8, ty - 4, tx + w + 8, ty + 32), fill=(255, 255, 255), outline=PURPLE, width=3); d.text((tx, ty), text, fill=PURPLE, font=f)
    dim((12, 0), (12, ledge + 1.6), '1: 8.35', bx + 120, by - 62)
    dim((hx, 51 + 3.5), (125 - hx, 51 + 3.5), '2: 118.3 between screw centres', bx + 320, by - 51 * K - 80)
    dim((125 + 3, hy), (125 + 3, 51 - hy), '3: 44.3', P(128, 0)[0] - 48, by - 51 * K / 2 - 14)

    y = 985; d.rectangle((24, y, 2276, 1306), fill=(255, 255, 235), outline=(200, 200, 160), width=2)
    for i, (q, col) in enumerate((('Good: the board slides in by hand along its whole length, nothing scrapes, and a strip of paper passes between T401 and the floor.', GREEN),
                                  ('Not good: it jams, rocks, or T401 touches.  Stop and say so; do not force or file anything.', RED),
                                  ('Measure (a caliper, to 0.1 mm) and type the numbers in the chat:', (0, 0, 0)),
                                  ("   1  from the box's outside bottom to the board's TOP surface, at one end        2, 3  between the centres of the screw holes, across and up", PURPLE),
                                  ('   4  an end plate: width, height, thickness        5  the length of the box without its end plates (160)        6  the screws: M3 or M2.5', PURPLE),
                                  ('Do not power a board in the box yet: first a strip of insulating tape goes on the floor under T401.', (0, 0, 0)))):
        d.text((44, y + 14 + 49 * i), q, fill=col, font=font(23, i < 3 or i == 5))
    path = os.path.join(HERE, 'figs', 'h23_box_trial.png'); im.save(path); print(path, im.size)


def main():
    # ---- the map: every place the plan names ------------------------------------------------------------------
    f = Fig('ECP5-2ADC-2DAC: where things are', 'the board as it lies on the bench: SMAs to the left, USB and Ethernet to the right')
    for ref, t in (('J301', 'CLK IN'), ('J302', 'CLK OUT'), ('J101', 'ADC A IN'), ('J102', 'ADC B IN'), ('J204', 'DAC 1 OUT'), ('J205', 'DAC 2 OUT')):
        f.label(ref, 'SMA  ' + t, BLUE, 'L', dx=-3.0)
    f.label('SW101', 'SW101 noise resistors\n(all OFF)', GREY, 'L', box=(10, 9))
    f.label('J401', 'RJ45  ETHERNET', GREEN, 'R', box=(17, 17))
    f.label('J501', 'USB-C  "USB PROG" (upper)\npower, JTAG, serial', RED, 'R', box=(9, 10), dx=-3)
    f.label('J502', 'USB-C  "USB USER" (lower)', ORANGE, 'R', box=(9, 10), dx=-3)
    f.label('J503', 'mini-HDMI', PURPLE, 'R', box=(9, 12), dx=-3)
    f.label('J304', 'PMOD B', GREY, 'R', box=(12, 20))
    f.label('J303', 'PMOD A', GREY, 'R', box=(12, 20))
    f.label('J601', 'J601  "5 V IN" bench header\n(2 pins: +5V and GND as printed)', RED, 'R', box=(5, 8))
    f.label('J602', 'J602  RAILS header\ntop row GND (under the printed names),\nbottom row the 9 rails', ORANGE, 'L', box=(26, 7), dx=11.5)
    f.label('SW301', 'BTN0 (upper), BTN1 (lower)', GREY, 'L', box=(8, 16), dy=4.2)
    f.note('The microSD socket (J504) is on the back, under the area between the FPGA and PMOD B; the card slides in from the right.\n'
           'Eight red POWER LEDs sit in a row just right of the RAILS header; eight white LEDs along the top edge.')
    f.save('map.png')

    # ---- Visit 0: the jumpers --------------------------------------------------------------------------------------
    f = Fig('Visit 0: the jumpers before any power', 'ten shunts; everything else stays off the board')
    f.label('JP3001', 'JP3001 TERM (CLK IN): shunt IN', BLUE, 'L', box=(6, 4))
    f.label('JP103', 'JP103 GAIN (A, stage 1): shunt IN = x1', BLUE, 'L', box=(6, 4))
    f.label('JP101', 'JP101 TERM (A): shunt IN = 50 ohm', BLUE, 'L', box=(6, 4))
    f.label('JP102', 'JP102 SRC (A): shunt on the SMA side', GREEN, 'L', box=(8, 4))
    f.label('JP203', 'JP203 GAIN (B, stage 1): shunt IN = x1', BLUE, 'L', box=(6, 4))
    f.label('JP201', 'JP201 TERM (B): shunt IN = 50 ohm', BLUE, 'L', box=(6, 4))
    f.label('JP202', 'JP202 SRC (B): shunt on the SMA side', GREEN, 'L', box=(8, 4))
    f.label('JP2009', 'JP2009 LED: NO shunt (open)', RED, 'L', box=(8, 4))
    f.label('SW101', 'SW101: all four OFF', GREY, 'L', box=(10, 9))
    f.label('JP104', 'JP104 GAIN (A, stage 2): shunt IN = x1', BLUE, 'R', box=(6, 4))
    f.label('JP204', 'JP204 GAIN (B, stage 2): shunt IN = x1', BLUE, 'R', box=(6, 4))
    f.label('JP1203', 'JP1203 ALT (B): shunt on the PD side', GREEN, 'R', box=(8, 4))
    f.label('JP501', 'JP501 FTDI OFF: NO shunt (open)', RED, 'R', box=(5, 5))
    f.note('Blue = a 2-pin jumper with its shunt IN.  Green = a 3-pin jumper: the shunt joins the middle pin to the side named.\n'
           'Red = leave OPEN.  Every jumper has its choices printed beside it on the board.')
    f.save('visit0_jumpers.png')

    # ---- Visit 1a: first power ---------------------------------------------------------------------------------------
    f = Fig('Visit 1, step A: power only', 'one lead pair from the supply; the Fluke in your hands; NO USB yet')
    f.label('J601', 'E3646A  OUTPUT 1, short thick leads\n(no BNC, no thin wire)\nred (+) -> UPPER pin (+5V)\nblack (-) -> LOWER pin (GND,\nnearer the bottom edge)', RED, 'R', box=(5, 8))
    f.label('J602', 'Fluke 45, red probe:\nthe nine BOTTOM-row pins,\nleft to right, 3 s each:\n+5V  +3V3  +1V1  +2V5  3V3A\n3V3D  +5VA  1V0  -4V2\nblack probe: any TOP-row pin\n(all GND, though the names\nare printed above it)', ORANGE, 'L', box=(26, 7), dx=11.5)
    f.label('D602', 'eight red POWER LEDs:\nall lit?', RED, 'R', box=(26, 5), dx=10.5)
    f.note('Nothing on any SMA, USB, Ethernet or Pmod.  The supply is switched on from the PC, not by hand.')
    f.save('visit1a_power.png')

    # ---- Visit 1b: USB and the self-test cables -------------------------------------------------------------------------
    f = Fig('Visit 1, step B: USB and the self-test cables', 'after this you can leave: everything here runs without instruments')
    f.jumper('J302', 'J301', BLUE, 'SMA cable 1', bulge=9)
    f.jumper('J204', 'J101', GREEN, 'SMA cable 2', bulge=20)
    f.jumper('J205', 'J102', ORANGE, 'SMA cable 3', bulge=31)
    f.label('J401', 'Ethernet cable\nto the lab switch (192.168.8.x)', GREEN, 'R', box=(17, 17))
    f.label('J501', 'USB-C cable 1 to the PC (bell)\ninto "USB PROG" (the UPPER one)', RED, 'R', box=(9, 10), dx=-3)
    f.label('J502', 'USB-C cable 2 to the PC (bell)\ninto "USB USER" (the lower one)', ORANGE, 'R', box=(9, 10), dx=-3)
    f.label((114.0, 84.0), 'microSD card: in the socket\non the BACK (any card;\nnothing is written to it)', PURPLE, 'R', box=(16, 14))
    f.label('J601', 'E3646A OUTPUT 1 stays\n(+ to +5V, - to GND)', RED, 'R', box=(5, 8))
    f.note('SMA cable 1: CLK OUT -> CLK IN.   SMA cable 2: DAC 1 OUT -> ADC A IN.   SMA cable 3: DAC 2 OUT -> ADC B IN.\n'
           'If cables 2 and 3 end up crossed, say nothing: the software finds out which is where.')
    f.save('visit1b_selftest.png')

    # ---- Visit 2: the references ---------------------------------------------------------------------------------------
    f = Fig('Visit 2: generators and scope', 'the three SMA cables come off; six instrument cables go on')
    f.label('J301', 'SDG1032X  CH2  ->  CLK IN', PURPLE, 'L', dx=-3.0)
    f.label('J302', 'SDS2104X Plus  CH3  <-  CLK OUT', BLUE, 'L', dx=-3.0)
    f.label('J101', 'SDG1032X  CH1  ->  ADC A IN', PURPLE, 'L', dx=-3.0)
    f.label('J102', '33220A  Output  ->  ADC B IN', ORANGE, 'L', dx=-3.0)
    f.label('J204', 'SDS2104X Plus  CH1  <-  DAC 1 OUT', BLUE, 'L', dx=-3.0)
    f.label('J205', 'SDS2104X Plus  CH2  <-  DAC 2 OUT', BLUE, 'L', dx=-3.0)
    f.label('J107', 'optional: U.FL pigtail  TAP A\n->  SDS2104X Plus  CH4', BLUE, 'R', r=2.5)
    f.label('J601', 'E3646A OUTPUT 1 stays', RED, 'R', box=(5, 8))
    f.label('J501', 'USB PROG, USB USER, Ethernet,\nmicroSD: all stay', GREY, 'R', box=(9, 10), dx=-3)
    f.note('Scope inputs: plain BNC cables (not the 10x probes).  Generator outputs are switched on from the PC, at low level first,\n'
           'and each cable is checked by what it does before any full-level signal is sent.')
    f.save('visit2_instruments.png')

    # ---- Visit 3: hands on -------------------------------------------------------------------------------------------------
    f = Fig('Visit 3: the places the sit-down session names', 'one change at a time; each step says which one')
    f.label('JP103', 'JP103, JP104: GAIN of channel A\n(shunt out = x10 each)', BLUE, 'L', box=(6, 4))
    f.label('JP101', 'JP101: TERM A', BLUE, 'L', box=(6, 4))
    f.label('JP102', 'JP102: SRC A  (SMA | NOISE)', GREEN, 'L', box=(8, 4))
    f.label('JP202', 'JP202: SRC B  (SMA | ALT)', GREEN, 'L', box=(8, 4))
    f.label('JP1203', 'JP1203: ALT of B  (PD | NOISE)', GREEN, 'L', box=(8, 4))
    f.label('JP2009', 'JP2009: LED  (on-board LED | EXT)', RED, 'L', box=(8, 4))
    f.label('SW101', 'SW101: noise resistor\n0 / 100 / 1k / 10k', GREY, 'L', box=(10, 9))
    f.label('J107', 'TAP A (U.FL)', BLUE, 'R', r=2.5)
    f.label('J108', 'TAP B (U.FL)', BLUE, 'R', r=2.5)
    f.label('SW303', 'SW303 PROG (reboots the FPGA)', GREY, 'R', r=3.5)
    f.label('J109', 'TAP TIA (U.FL)', BLUE, 'R', r=2.5)
    f.label('J602', 'RAILS: scope probes on\n+3V3 (2nd pin) and +1V1 (3rd pin)', ORANGE, 'R', box=(26, 7), dx=11.5)
    f.label('J603', 'TAP -4V2 (U.FL)', BLUE, 'R', r=2.5)
    f.save('visit3_places.png')
    driver_probe()
    jumper_probe()
    tap_question()
    ref_wires()
    microsd_tails()
    h23_trial()


if __name__ == '__main__':
    main()
