#!/usr/bin/env python3
"""Night Shift Operator - retro-futuristic mission patch.

Deterministic, stdlib-only renderer. Draws at 2x supersample with simple
scanline primitives (spans, polygons, stamped thick strokes), box-downscales
to 1024x1024 and writes a PNG with zlib/struct. No fonts, no Pillow:
lettering is a hand-built stroke alphabet placed along patch arcs.
"""
import math
import os
import struct
import zlib

SS = 2
W = 1024 * SS
H = 1024 * SS
buf = bytearray(W * H * 3)

# Mid-century screen-print palette
NAVY = (13, 18, 43)
NAVY2 = (22, 30, 68)
INK = (8, 11, 30)
CREAM = (242, 227, 193)
PAPER = (250, 240, 214)
ORANGE = (228, 87, 46)
EMBER = (244, 140, 52)
TEAL = (20, 145, 150)
TEAL_LT = (94, 224, 210)
SKY_TOP = (11, 32, 70)
SKY_BOT = (18, 104, 112)
RED = (190, 52, 44)


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(v)


def mix(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def span(y, x1, x2, col):
    if y < 0 or y >= H:
        return
    x1 = max(0, int(x1)); x2 = min(W - 1, int(x2))
    if x2 < x1:
        return
    i = (y * W + x1) * 3
    buf[i:i + (x2 - x1 + 1) * 3] = bytes(col) * (x2 - x1 + 1)


def rect(x1, y1, x2, y2, col):
    for y in range(int(y1 * SS), int(y2 * SS) + 1):
        span(y, x1 * SS, x2 * SS, col)


def disc(cx, cy, r, col):
    cx *= SS; cy *= SS; r *= SS
    for y in range(int(cy - r), int(cy + r) + 1):
        dy = y - cy
        dx = math.sqrt(max(0.0, r * r - dy * dy))
        span(y, cx - dx, cx + dx, col)


def ellipse(cx, cy, rx, ry, col):
    cx *= SS; cy *= SS; rx *= SS; ry *= SS
    for y in range(int(cy - ry), int(cy + ry) + 1):
        t = (y - cy) / ry
        dx = rx * math.sqrt(max(0.0, 1 - t * t))
        span(y, cx - dx, cx + dx, col)


def ring(cx, cy, r_out, r_in, col):
    cx *= SS; cy *= SS; r_out *= SS; r_in *= SS
    for y in range(int(cy - r_out), int(cy + r_out) + 1):
        dy = y - cy
        dxo = math.sqrt(max(0.0, r_out * r_out - dy * dy))
        if abs(dy) < r_in:
            dxi = math.sqrt(r_in * r_in - dy * dy)
            span(y, cx - dxo, cx - dxi, col)
            span(y, cx + dxi, cx + dxo, col)
        else:
            span(y, cx - dxo, cx + dxo, col)


def poly(points, col):
    pts = [(x * SS, y * SS) for x, y in points]
    ys = [p[1] for p in pts]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]; x2, y2 = pts[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            span(y, xs[i], xs[i + 1], col)


def thick_line(p1, p2, r, col):
    x1, y1 = p1; x2, y2 = p2
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / max(1.0, r * 0.45)))
    for i in range(steps + 1):
        t = i / steps
        disc(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, col)


def thick_poly(points, r, col, close=False):
    pts = list(points) + ([points[0]] if close else [])
    for a, b in zip(pts, pts[1:]):
        thick_line(a, b, r, col)


def arc_stroke(cx, cy, r, a1, a2, width, col, dash=None):
    """Thick arc; dash=(on_deg, off_deg) for patch stitching."""
    total = abs(a2 - a1)
    steps = max(8, int(total * r / max(1.0, width * 0.4)))
    for i in range(steps + 1):
        a = a1 + (a2 - a1) * i / steps
        if dash:
            deg = math.degrees(abs(a - a1)) % (dash[0] + dash[1])
            if deg > dash[0]:
                continue
        disc(cx + r * math.cos(a), cy + r * math.sin(a), width / 2, col)


def rounded_rect(x1, y1, x2, y2, r, col):
    rect(x1 + r, y1, x2 - r, y2, col)
    rect(x1, y1 + r, x2, y2 - r, col)
    for cx, cy in ((x1 + r, y1 + r), (x2 - r, y1 + r), (x1 + r, y2 - r), (x2 - r, y2 - r)):
        disc(cx, cy, r, col)


def star4(cx, cy, r, col):
    poly([(cx, cy - r), (cx + r * 0.22, cy - r * 0.22), (cx + r, cy),
          (cx + r * 0.22, cy + r * 0.22), (cx, cy + r),
          (cx - r * 0.22, cy + r * 0.22), (cx - r, cy),
          (cx - r * 0.22, cy - r * 0.22)], col)


# ---- stroke alphabet: polylines in a unit box, y=0 bottom, y=1 top ----
def _arc_pts(cx, cy, rx, ry, a1, a2, n=14):
    return [(cx + rx * math.cos(a1 + (a2 - a1) * i / n),
             cy + ry * math.sin(a1 + (a2 - a1) * i / n)) for i in range(n + 1)]


GLYPHS = {
    'N': [[(0, 0), (0, 1), (1, 0), (1, 1)]],
    'I': [[(0.18, 1), (0.82, 1)], [(0.5, 1), (0.5, 0)], [(0.18, 0), (0.82, 0)]],
    'G': [_arc_pts(0.52, 0.5, 0.48, 0.5, math.radians(38), math.radians(392)),
          [(0.52, 0.42), (1.0, 0.42), (1.0, 0.12)]],
    'H': [[(0, 0), (0, 1)], [(1, 0), (1, 1)], [(0, 0.5), (1, 0.5)]],
    'T': [[(0, 1), (1, 1)], [(0.5, 1), (0.5, 0)]],
    'S': [[(0.92, 0.86), (0.68, 1.0), (0.34, 1.0), (0.1, 0.84), (0.12, 0.64),
           (0.38, 0.52), (0.68, 0.44), (0.9, 0.32), (0.86, 0.13), (0.6, 0.0),
           (0.28, 0.0), (0.06, 0.14)]],
    'F': [[(0.95, 1), (0.05, 1), (0.05, 0)], [(0.05, 0.55), (0.78, 0.55)]],
    'O': [_arc_pts(0.5, 0.5, 0.48, 0.5, 0, math.tau, 22)],
    '0': [_arc_pts(0.5, 0.5, 0.42, 0.5, 0, math.tau, 22)],
    'P': [[(0.05, 0), (0.05, 1), (0.62, 1)] + _arc_pts(0.62, 0.75, 0.36, 0.25,
          math.pi / 2, -math.pi / 2, 10)[1:] + [(0.05, 0.5)]],
    'E': [[(0.92, 1), (0.05, 1), (0.05, 0), (0.95, 0)], [(0.05, 0.52), (0.76, 0.52)]],
    'R': [[(0.05, 0), (0.05, 1), (0.6, 1)] + _arc_pts(0.6, 0.76, 0.37, 0.24,
          math.pi / 2, -math.pi / 2, 10)[1:] + [(0.05, 0.52)],
          [(0.55, 0.5), (0.98, 0)]],
    'A': [[(0, 0), (0.5, 1), (1, 0)], [(0.24, 0.38), (0.76, 0.38)]],
    '3': [_arc_pts(0.42, 0.74, 0.4, 0.26, math.radians(115), math.radians(-115), 12),
          _arc_pts(0.42, 0.26, 0.44, 0.26, math.radians(115), math.radians(-140), 12)],
    ':': [],
    ' ': [],
}


def draw_glyph(ch, origin, right, up, w, h, stroke, col):
    ox, oy = origin
    if ch == ':':
        for fy in (0.28, 0.72):
            cx = ox + right[0] * 0 + up[0] * (fy - 0.5) * h
            cy = oy + right[1] * 0 + up[1] * (fy - 0.5) * h
            disc(cx, cy, stroke * 0.95, col)
        return
    for line in GLYPHS.get(ch, []):
        pts = [(ox + right[0] * (x - 0.5) * w + up[0] * (y - 0.5) * h,
                oy + right[1] * (x - 0.5) * w + up[1] * (y - 0.5) * h)
               for x, y in line]
        thick_poly(pts, stroke, col)


def arc_text(text, cx, cy, radius, top, w, h, advance, stroke, col):
    n = len(text)
    for i, ch in enumerate(text):
        offset = (i - (n - 1) / 2) * advance
        if top:
            t = -math.pi / 2 + offset / radius
            d = (math.cos(t), math.sin(t))
            right = (-math.sin(t), math.cos(t))
            up = d
        else:
            t = math.pi / 2 - offset / radius
            d = (math.cos(t), math.sin(t))
            right = (math.sin(t), -math.cos(t))
            up = (-d[0], -d[1])
        origin = (cx + d[0] * radius, cy + d[1] * radius)
        draw_glyph(ch, origin, right, up, w, h, stroke, col)


def flat_text(text, cx, cy, w, h, advance, stroke, col):
    n = len(text)
    for i, ch in enumerate(text):
        origin = (cx + (i - (n - 1) / 2) * advance, cy)
        draw_glyph(ch, origin, (1, 0), (0, -1), w, h, stroke, col)


def draw():
    cx = cy = 512
    # --- backdrop: deep navy field, fine stars, faint halftone corners
    for y in range(H):
        t = y / H
        span(y, 0, W - 1, mix((7, 10, 28), (19, 26, 58), t))
    seed = 1234567
    def rnd():
        nonlocal seed
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        return seed / 0x7FFFFFFF
    for _ in range(150):
        x, y = rnd() * 1024, rnd() * 1024
        if math.hypot(x - cx, y - cy) < 478:
            continue
        r = 1.2 + rnd() * 2.2
        disc(x, y, r, mix(NAVY2, CREAM, 0.35 + rnd() * 0.5))

    # --- patch body: cream rim, orange stitch band, navy letter band
    disc(cx, cy, 472, INK)
    disc(cx, cy, 466, CREAM)
    disc(cx, cy, 450, ORANGE)
    arc_stroke(cx, cy, 442, 0, math.tau, 5, CREAM, dash=(2.4, 2.0))
    disc(cx, cy, 432, NAVY)
    ring(cx, cy, 432, 426, TEAL)
    # letter band subtle radial shading
    arc_stroke(cx, cy, 418, 0, math.tau, 3, (38, 48, 96))

    # --- inner scene disc with smooth sky gradient (row-clipped)
    R = 338
    for yy in range(cy - R, cy + R + 1):
        t = (yy - (cy - R)) / (2 * R)
        col = mix(SKY_TOP, SKY_BOT, t ** 1.25)
        dx = math.sqrt(max(0.0, R * R - (yy - cy) ** 2))
        for y in range(yy * SS, yy * SS + SS):
            span(y, (cx - dx) * SS, (cx + dx) * SS, col)
    # halftone screen-print dots in upper sky, clipped to scene
    for gy in range(196, 430, 30):
        for gx in range(210, 820, 30):
            ox = 15 if (gy // 30) % 2 else 0
            if math.hypot(gx + ox - cx, gy - cy) < R - 14 and gy < 400:
                disc(gx + ox, gy, 2.4, (34, 86, 114))
    # stars in scene
    for _ in range(90):
        a = rnd() * math.tau; rr = math.sqrt(rnd()) * (R - 18)
        x, y = cx + rr * math.cos(a), cy + rr * math.sin(a)
        if y > 640:
            continue
        disc(x, y, 1.4 + rnd() * 2.4, mix(CREAM, TEAL_LT, rnd() * 0.6))
    star4(268, 300, 17, CREAM)
    star4(742, 262, 13, EMBER)
    star4(700, 392, 10, CREAM)

    # crescent moon, upper right: one clean thick arc, no bite disc
    arc_stroke(724, 308, 57, math.radians(116), math.radians(244), 30, CREAM)
    star4(762, 292, 12, EMBER)

    # distant hills / horizon, bottom edge follows the scene circle (no spill)
    hill = []
    for x in range(190, 835, 8):
        y = 748 - 42 * math.exp(-((x - 300) / 150) ** 2) - 56 * math.exp(-((x - 720) / 170) ** 2)
        hill.append((x, y))
    arc_bottom = [(cx + (R - 2) * math.cos(math.radians(a)),
                   cy + (R - 2) * math.sin(math.radians(a)))
                  for a in range(38, 143, 4)]
    poly(hill + arc_bottom, (10, 26, 54))
    # tiny lit windows on the horizon (the night shift is awake)
    for wx, wy in ((252, 742), (292, 730), (700, 724), (742, 736), (788, 752)):
        rect(wx, wy, wx + 9, wy + 7, EMBER)

    # control tower silhouette, right horizon, lit cab window
    poly([(740, 762), (746, 692), (774, 692), (780, 762)], INK)
    rounded_rect(732, 664, 788, 694, 6, INK)
    rect(744, 672, 776, 684, EMBER)
    thick_line((760, 664), (760, 638), 5, INK)
    disc(760, 632, 8, RED)
    disc(760, 632, 3.5, EMBER)

    # orbit ring sweeping behind robot (tilted ellipse, back half)
    orbit = []
    for i in range(121):
        a = math.pi + math.pi * i / 120  # back half
        ex, ey = 300 * math.cos(a), 92 * math.sin(a)
        ca, sa = math.cos(-0.32), math.sin(-0.32)
        orbit.append((cx + ex * ca - ey * sa, 508 + ex * sa + ey * ca))
    thick_poly(orbit, 6, EMBER)

    # --- robot operator bust (focal)
    # shoulders / suit
    poly([(356, 850), (372, 700), (430, 648), (594, 648), (652, 700), (668, 850)], ORANGE)
    poly([(356, 850), (372, 700), (430, 648), (512, 648), (512, 850)], (208, 74, 40))
    # collar
    poly([(440, 660), (584, 660), (556, 706), (468, 706)], NAVY)
    # chest control panel with 03:00 display
    rounded_rect(438, 718, 586, 812, 16, NAVY)
    rounded_rect(452, 730, 572, 776, 10, (7, 24, 38))
    flat_text("03:00", 512, 753, 21, 30, 25, 3.4, TEAL_LT)
    for i, col in enumerate((RED, EMBER, TEAL_LT)):
        disc(474 + i * 38, 794, 9, col)
    # suit stripes + shoulder patches
    thick_line((392, 726), (404, 838), 8, CREAM)
    thick_line((632, 726), (620, 838), 8, CREAM)
    disc(404, 690, 20, TEAL); star4(404, 690, 12, CREAM)
    # cream name tag on the collar: this operator is an AI
    rounded_rect(478, 674, 546, 710, 10, CREAM)
    flat_text("AI", 512, 692, 19, 25, 25, 4.0, NAVY)

    # neck + helmet dome
    rect(478, 596, 546, 664, (52, 60, 92))
    disc(cx, 478, 158, CREAM)
    disc(cx, 478, 158, CREAM)
    # helmet shading crescent (screen-print flat shadow, right side)
    arc_stroke(cx, 478, 146, math.radians(-62), math.radians(62), 20, (226, 205, 164))
    # ear caps / comms pucks
    disc(362, 500, 34, ORANGE); disc(362, 500, 19, NAVY); disc(362, 500, 8, TEAL_LT)
    disc(662, 500, 34, ORANGE); disc(662, 500, 19, NAVY); disc(662, 500, 8, TEAL_LT)
    # antenna + beacon
    thick_line((512, 322), (512, 262), 7, CREAM)
    disc(512, 248, 17, RED); disc(512, 248, 8, EMBER); disc(506, 242, 4, PAPER)
    # helmet top stripe
    arc_stroke(cx, 478, 132, math.radians(205), math.radians(335), 15, ORANGE)

    # visor: big dark rounded shape
    ellipse(cx, 486, 116, 96, INK)
    visor_edge = [(cx + 116 * math.cos(math.tau * i / 72),
                   486 + 96 * math.sin(math.tau * i / 72)) for i in range(73)]
    thick_poly(visor_edge, 3.5, TEAL)
    # headset mic boom from right ear cap curving to the mouth
    mic = [(656, 516), (634, 546), (600, 560), (572, 556)]
    thick_poly(mic, 5.5, CREAM)
    disc(564, 554, 10, ORANGE)
    # glowing eyes (awake, on duty) + brow line
    ellipse(468, 474, 17, 24, TEAL_LT)
    ellipse(556, 474, 17, 24, TEAL_LT)
    disc(468, 466, 6, PAPER); disc(556, 466, 6, PAPER)
    # crescent reflection in visor
    arc_stroke(468, 486, 74, math.radians(115), math.radians(205), 9, (64, 120, 150))
    # mouth: small speaker grille / calm smile arc
    arc_stroke(cx, 512, 42, math.radians(28), math.radians(152), 8, EMBER)
    for dx in (-26, 0, 26):
        disc(cx + dx, 552, 5, TEAL)
    # cheek lights
    disc(424, 526, 8, EMBER); disc(600, 526, 8, EMBER)

    # raised waving arm, right side (active silhouette)
    thick_line((640, 712), (716, 612), 30, ORANGE)
    thick_line((640, 712), (716, 612), 30, (208, 74, 40))
    disc(726, 596, 30, CREAM)
    for a in (-0.9, -0.45, 0.0, 0.45):
        thick_line((726, 596), (726 + 44 * math.sin(a), 596 - 44 * math.cos(a)), 10, CREAM)
    # left arm holding a glowing mug (night-shift gear)
    thick_line((384, 716), (318, 640), 30, (208, 74, 40))
    rounded_rect(282, 596, 348, 656, 10, TEAL)
    arc_stroke(352, 626, 20, math.radians(-80), math.radians(80), 9, TEAL)
    rect(282, 596, 348, 612, TEAL_LT)
    star4(315, 632, 11, CREAM)
    # steam: two wavy vertical wisps (not letterforms)
    for sx0 in (300, 330):
        wisp = [(sx0 + 7 * math.sin(i / 5.0), 588 - i * 4.2) for i in range(11)]
        thick_poly(wisp, 4.5, CREAM)

    # orbit ring front half + satellite on it
    orbit = []
    for i in range(121):
        a = math.pi * i / 120
        ex, ey = 300 * math.cos(a), 92 * math.sin(a)
        ca, sa = math.cos(-0.32), math.sin(-0.32)
        orbit.append((cx + ex * ca - ey * sa, 508 + ex * sa + ey * ca))
    thick_poly(orbit, 6, EMBER)
    # small ringed planet riding the orbit, upper left, clear of the mug
    disc(246, 428, 19, EMBER)
    disc(239, 421, 7, PAPER)
    arc_stroke(246, 428, 13, math.radians(20), math.radians(140), 5, ORANGE)
    planet_ring = []
    for i in range(41):
        a = math.tau * i / 40
        ex, ey = 32 * math.cos(a), 10 * math.sin(a)
        ca, sa = math.cos(-0.35), math.sin(-0.35)
        planet_ring.append((246 + ex * ca - ey * sa, 428 + ex * sa + ey * ca))
    thick_poly(planet_ring, 4.5, EMBER)

    # --- restore scene edge: repaint letter band outside scene, crisp ring
    ring(cx, cy, 432, R, NAVY)
    ring(cx, cy, 432, 426, TEAL)
    arc_stroke(cx, cy, R + 3, 0, math.tau, 7, CREAM)
    arc_stroke(cx, cy, 442, 0, math.tau, 5, CREAM, dash=(2.4, 2.0))
    # outer rim highlight
    arc_stroke(cx, cy, 458, math.radians(160), math.radians(320), 4, PAPER)

    # --- lettering in band
    arc_text("NIGHT SHIFT", cx, cy, 384, True, 46, 66, 56, 7.2, CREAM)
    arc_text("OPERATOR", cx, cy, 384, False, 50, 66, 62, 7.2, CREAM)
    # side separator stars in band
    star4(cx - 384, cy, 20, EMBER)
    star4(cx + 384, cy, 20, EMBER)
    disc(cx - 384, cy - 44, 6, TEAL_LT); disc(cx - 384, cy + 44, 6, TEAL_LT)
    disc(cx + 384, cy - 44, 6, TEAL_LT); disc(cx + 384, cy + 44, 6, TEAL_LT)


def downscale():
    out = bytearray(1024 * 1024 * 3)
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = (2 * y + 1) * W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x; i1 = r1 + 6 * x; j = o + 3 * x
            out[j] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3] + 2) >> 2
            out[j + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4] + 2) >> 2
            out[j + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5] + 2) >> 2
    return bytes(out)


def write_png(path, rgb):
    raw = bytearray()
    stride = 1024 * 3
    for y in range(1024):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    draw()
    rgb = downscale()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"), rgb)


if __name__ == "__main__":
    main()
