#!/usr/bin/env python3
"""Wordless Standoff: a robot vacuum duels one stubborn sock.

Draws one deterministic 1024x1024 PNG with the standard library only
(no randomness, no clock, no network, no model) and writes it to
/output/entry.png. An optional argv[1] overrides the output path for
local testing; the grader runs with no arguments.
"""
import math
import os
import struct
import sys
import zlib

W = H = 1024
SS = 2                      # supersampling factor, box-downsampled
CW, CH = W * SS, H * SS
INK = (43, 32, 38)          # warm near-black outline


class Canvas:
    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    def _blend(self, x, y, rgb, alpha):
        if 0 <= x < CW and 0 <= y < CH:
            i = (y * CW + x) * 3
            if alpha >= 255:
                self.px[i:i + 3] = bytes(rgb)
            else:
                a = alpha / 255.0
                for k in range(3):
                    self.px[i + k] = int(self.px[i + k] * (1 - a) + rgb[k] * a)

    def _span(self, y, x0, x1, rgb, alpha):
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0)
        x1 = min(CW - 1, x1)
        if x1 < x0:
            return
        if alpha >= 255:
            row = bytes(rgb) * (x1 - x0 + 1)
            i = (y * CW + x0) * 3
            self.px[i:i + len(row)] = row
        else:
            for x in range(x0, x1 + 1):
                self._blend(x, y, rgb, alpha)

    def rect(self, x0, y0, x1, y1, rgb, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._span(y, int(x0 * SS), int(x1 * SS), rgb, alpha)

    def ellipse(self, cx, cy, rx, ry, rgb, alpha=255):
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            t = (yy / SS - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, int((cx - dx) * SS), int((cx + dx) * SS), rgb, alpha)

    def ring(self, cx, cy, rx, ry, width, rgb, alpha=255):
        # Ellipse outline by stamping the outer shape then punching inner
        # only where the caller has already laid the fill colour is risky,
        # so sample the parametric curve with round stamps instead.
        steps = max(64, int(2 * math.pi * max(rx, ry) / 2))
        for s in range(steps + 1):
            a = 2 * math.pi * s / steps
            self.ellipse(cx + rx * math.cos(a), cy + ry * math.sin(a),
                         width / 2, width / 2, rgb, alpha)

    def polygon(self, pts, rgb, alpha=255):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i] * SS), int(nodes[i + 1] * SS),
                           rgb, alpha)

    def line(self, x0, y0, x1, y1, width, rgb, alpha=255):
        r = width / 2
        for yy in range(int((min(y0, y1) - r) * SS),
                        int((max(y0, y1) + r) * SS) + 1):
            for xx in range(int((min(x0, x1) - r) * SS),
                            int((max(x0, x1) + r) * SS) + 1):
                x, y = xx / SS, yy / SS
                dx, dy = x1 - x0, y1 - y0
                t = 0 if dx == dy == 0 else max(
                    0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy)
                             / (dx * dx + dy * dy)))
                if math.hypot(x - (x0 + t * dx), y - (y0 + t * dy)) <= r:
                    self._blend(xx, yy, rgb, alpha)

    def polyline(self, pts, width, rgb, alpha=255):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, rgb, alpha)

    def arc(self, cx, cy, r, a0, a1, width, rgb, alpha=255):
        steps = max(16, int(abs(a1 - a0) * r / 3))
        pts = [(cx + r * math.cos(a0 + (a1 - a0) * s / steps),
                cy + r * math.sin(a0 + (a1 - a0) * s / steps))
               for s in range(steps + 1)]
        self.polyline(pts, width, rgb, alpha)

    def star(self, cx, cy, r_out, r_in, points, rgb, rot=0.0):
        pts = []
        for i in range(points * 2):
            r = r_out if i % 2 == 0 else r_in
            a = rot + math.pi * i / points
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.polygon(pts, rgb)

    def downsample(self):
        out = bytearray(W * H * 3)
        for y in range(H):
            for x in range(W):
                acc = [0, 0, 0]
                for dy in range(SS):
                    base = ((y * SS + dy) * CW + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        acc[0] += self.px[i]
                        acc[1] += self.px[i + 1]
                        acc[2] += self.px[i + 2]
                o = (y * W + x) * 3
                n = SS * SS
                out[o:o + 3] = bytes((acc[0] // n, acc[1] // n, acc[2] // n))
        return bytes(out)


def png_bytes(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def draw():
    c = Canvas()

    # ---- room: warm wall, wood floor -------------------------------------
    for i in range(32):
        t = i / 31
        c.rect(0, i * 20, W, i * 20 + 20,
               (int(246 - 26 * t), int(214 - 30 * t), int(170 - 34 * t)))
    c.rect(0, 600, W, H, (154, 102, 66))
    for i in range(9):  # floor planks
        y = 618 + i * 48
        c.line(0, y, W, y, 4, (122, 78, 48))
    for i in range(14):
        x = (i * 173) % W
        c.line(x, 600 + (i % 5) * 84, x, 684 + (i % 5) * 84, 4, (122, 78, 48))

    # ---- window with blinds + high-noon sun, centre back ------------------
    c.rect(392, 64, 632, 372, INK)
    c.rect(404, 76, 620, 360, (255, 236, 176))
    c.ellipse(512, 150, 58, 58, (255, 196, 64))
    c.ring(512, 150, 58, 58, 7, (232, 150, 44))
    for i in range(7):
        y = 96 + i * 40
        c.rect(404, y, 620, y + 14, (238, 205, 150))
    c.line(512, 76, 512, 360, 10, INK)
    # sunbeam wedge onto the rug
    c.polygon([(430, 360), (600, 360), (760, 920), (300, 920)],
              (255, 226, 150), alpha=70)

    # picture frame with a cactus (no text anywhere)
    c.rect(96, 110, 252, 300, INK)
    c.rect(108, 122, 240, 288, (250, 238, 210))
    c.line(174, 272, 174, 176, 26, (74, 140, 92))
    c.polyline([(174, 214), (140, 214), (140, 182)], 20, (74, 140, 92))
    c.polyline([(174, 196), (208, 196), (208, 164)], 20, (74, 140, 92))
    c.line(120, 272, 228, 272, 8, (196, 130, 80))

    # floor lamp, right
    c.line(906, 560, 906, 300, 10, INK)
    c.polygon([(852, 300), (960, 300), (934, 196), (878, 196)], (240, 170, 84))
    c.polygon([(852, 300), (960, 300), (934, 196), (878, 196)], INK, alpha=0)
    c.line(852, 300, 878, 196, 6, INK)
    c.line(960, 300, 934, 196, 6, INK)
    c.line(878, 196, 934, 196, 6, INK)
    c.ellipse(906, 566, 52, 12, INK)

    # ---- sofa silhouette behind the rug -----------------------------------
    c.rect(120, 402, 904, 596, (52, 96, 104))
    c.rect(120, 402, 904, 470, (64, 112, 120))
    for x in (300, 512, 724):
        c.line(x, 410, x, 560, 7, (40, 76, 84))
    c.rect(88, 452, 168, 612, (44, 84, 92))
    c.rect(856, 452, 936, 612, (44, 84, 92))
    c.rect(120, 540, 904, 596, (40, 76, 84))
    # two dust bunnies peek over the sofa back, spectating
    for cx in (238, 462):
        c.ellipse(cx - 16, 368, 9, 22, (176, 164, 150))   # ears
        c.ellipse(cx + 16, 368, 9, 22, (176, 164, 150))
        c.ellipse(cx, 396, 32, 25, (188, 176, 162))
        c.ellipse(cx - 11, 392, 5, 6, INK)
        c.ellipse(cx + 11, 392, 5, 6, INK)
        c.arc(cx, 402, 9, 0.3, math.pi - 0.3, 4, INK)     # nervous mouth

    # ---- the rug: the duel arena ------------------------------------------
    rug = [(150, 640), (874, 640), (972, 952), (52, 952)]
    c.polygon(rug, (166, 52, 48))
    inner = [(196, 676), (828, 676), (902, 916), (122, 916)]
    c.polygon(inner, (196, 74, 58))
    core = [(248, 712), (776, 712), (828, 880), (196, 880)]
    c.polygon(core, (238, 196, 140))
    for x in range(150, 900, 62):  # border diamonds
        c.star(x, 658, 13, 5, 4, (238, 196, 140))
    for x in range(120, 940, 54):  # fringe
        c.line(x, 952, x - 6, 982, 6, (238, 214, 170))

    # long noon shadows stretching toward the viewer
    c.polygon([(210, 720), (430, 720), (560, 930), (300, 930)],
              (90, 40, 40), alpha=90)
    c.polygon([(660, 740), (800, 740), (880, 930), (700, 930)],
              (90, 40, 40), alpha=90)

    # crumbs that have wisely retreated to the rug edges
    for (x, y, r) in [(150, 820, 9), (196, 866, 7), (880, 830, 9),
                      (842, 884, 7), (512, 896, 8)]:
        c.ellipse(x, y, r, r * 0.7, (214, 164, 96))

    # ---- LEFT: the robot vacuum gunslinger --------------------------------
    vx, vy = 318, 668
    c.ellipse(vx, vy + 96, 196, 40, (90, 40, 40), alpha=110)   # contact shade
    c.ellipse(vx, vy + 34, 192, 104, INK)                       # outline
    c.ellipse(vx, vy + 28, 184, 98, (58, 62, 74))               # bumper band
    c.ellipse(vx, vy, 184, 96, INK)
    c.ellipse(vx, vy - 6, 176, 90, (226, 230, 236))             # top shell
    c.ellipse(vx - 8, vy - 14, 128, 62, (240, 243, 247))
    c.ring(vx - 8, vy - 14, 128, 62, 5, (178, 186, 198))
    # lidar turret
    c.ellipse(vx - 62, vy - 62, 46, 30, INK)
    c.ellipse(vx - 62, vy - 68, 42, 27, (84, 92, 108))
    c.ellipse(vx - 62, vy - 74, 26, 15, (120, 132, 150))
    c.ellipse(vx - 50, vy - 78, 7, 5, (210, 220, 232))
    # buttons
    c.ellipse(vx + 66, vy - 44, 17, 11, (84, 92, 108))
    c.ellipse(vx + 108, vy - 26, 12, 8, (84, 92, 108))
    # glaring sensor eyes on the front band, aimed right at the sock
    c.line(vx + 52, vy - 2, vx + 128, vy + 22, 15, INK)         # brow
    c.ellipse(vx + 102, vy + 46, 24, 18, (255, 84, 64))
    c.ellipse(vx + 112, vy + 46, 10, 11, INK)
    c.ellipse(vx + 42, vy + 54, 18, 14, (255, 84, 64))
    c.ellipse(vx + 50, vy + 54, 7, 8, INK)
    # grim mouth slit
    c.line(vx + 66, vy + 84, vx + 126, vy + 78, 8, INK)
    # side brush = the gun hand, hovering at its side, bristles fanned
    bx, by = vx + 184, vy + 8
    for ang in (-1.25, -0.85, -0.45, -0.05, 0.35):
        ex = bx + 96 * math.cos(ang)
        ey = by + 96 * math.sin(ang) * 0.72
        c.line(bx, by, ex, ey, 13, (244, 178, 60))
        c.line(bx, by, ex, ey, 5, (196, 128, 36))
    c.ellipse(bx, by, 21, 17, INK)
    c.ellipse(bx, by - 3, 16, 12, (84, 92, 108))
    # dust puffs kicked up behind it
    for (x, y, r) in [(118, 742, 30), (86, 716, 22), (140, 706, 18)]:
        c.ellipse(x, y, r, r * 0.72, (232, 214, 188), alpha=210)
    # cowboy hat, tilted low over the turret
    c.ellipse(vx - 46, vy - 96, 152, 31, (140, 88, 46))
    c.polygon([(vx - 128, vy - 104), (vx - 104, vy - 184),
               (vx - 20, vy - 198), (vx + 26, vy - 122)], (150, 96, 50))
    c.polyline([(vx - 124, vy - 116), (vx + 20, vy - 132)], 16, (94, 54, 28))
    c.star(vx - 52, vy - 124, 15, 6, 5, (244, 196, 80))

    # ---- RIGHT: one stubborn sock, standing its ground --------------------
    # spine: cuff at top, leg down, foot toe pointing left at the vacuum
    spine = [(742, 452), (738, 556), (744, 648), (706, 716), (628, 742)]
    c.polyline(spine, 142, INK)                                  # outline
    c.polyline(spine, 126, (246, 240, 228))                      # body
    c.ellipse(782, 690, 46, 52, (246, 240, 228))                 # heel
    c.arc(782, 690, 50, -1.25, 1.35, 10, INK)                    # heel curve
    # striped leg bands: flat horizontal bands inside the leg width,
    # then the side outlines are redrawn over their edges
    for (y0, y1, col) in [(486, 516, (206, 62, 58)),
                          (590, 616, (52, 96, 140)),
                          (648, 672, (206, 62, 58))]:
        c.rect(686, y0, 800, y1, col)
    c.line(682, 452, 680, 664, 11, INK)                          # left edge
    c.line(804, 452, 806, 656, 11, INK)                          # right edge
    # toe cap: a crescent at the toe tip, following the foot outline
    c.arc(652, 744, 52, math.pi * 0.62, math.pi * 1.42, 30, (206, 62, 58))
    c.arc(664, 744, 52, math.pi * 0.66, math.pi * 1.38, 12, (52, 96, 140))
    # ribbed cuff
    c.ellipse(742, 450, 74, 30, INK)
    c.ellipse(742, 444, 68, 26, (206, 62, 58))
    c.ellipse(742, 440, 50, 17, (150, 40, 40))
    for dx in range(-54, 60, 18):
        c.line(742 + dx, 428, 742 + dx, 458, 5, (150, 40, 40))
    # glaring stitched eye + brow, aimed left
    c.line(668, 540, 724, 522, 12, INK)
    c.ellipse(694, 562, 19, 22, (255, 255, 255))
    c.ellipse(686, 564, 9, 11, INK)
    c.ellipse(682, 558, 3, 4, (255, 255, 255))
    # grim zigzag mouth (no letter-like stitches: the scene is wordless)
    c.polyline([(666, 638), (682, 626), (698, 638), (714, 626), (728, 636)],
               8, INK)
    # sweat bead of effort, toe tapping arcs
    c.ellipse(812, 520, 10, 15, (120, 196, 232))
    c.arc(606, 742, 44, math.pi * 0.95, math.pi * 1.45, 7, INK)
    c.arc(606, 742, 66, math.pi * 0.98, math.pi * 1.38, 7, INK)
    # heel spur
    c.star(838, 724, 26, 10, 6, (244, 196, 80))
    c.ellipse(838, 724, 7, 7, INK)
    # tiny cowboy hat on the cuff
    c.ellipse(742, 414, 96, 22, (140, 88, 46))
    c.polygon([(690, 412), (702, 352), (762, 344), (794, 406)], (150, 96, 50))
    c.line(694, 400, 790, 394, 13, (94, 54, 28))
    c.star(742, 396, 12, 5, 5, (244, 196, 80))
    # dust puff at its planted toe
    for (x, y, r) in [(612, 776, 24), (652, 788, 17)]:
        c.ellipse(x, y, r, r * 0.7, (232, 214, 188), alpha=210)

    # ---- centre: a dust tumbleweed rolls between them ---------------------
    tx, ty = 516, 862
    c.ellipse(tx, ty + 34, 52, 12, (90, 40, 40), alpha=100)
    for i in range(14):
        a = i * 2.39996  # golden angle, deterministic
        r = 16 + (i % 5) * 9
        c.arc(tx + 22 * math.cos(a), ty + 16 * math.sin(a), r,
              a, a + 3.6, 6, (168, 140, 108))
    c.arc(tx, ty, 46, 0.2, 5.6, 7, (140, 112, 84))
    c.arc(tx, ty, 32, 2.4, 8.0, 6, (188, 160, 124))
    # motion ticks trailing the tumbleweed
    for (x, y) in [(440, 838), (450, 868), (434, 896)]:
        c.line(x, y, x + 34, y, 7, (140, 112, 84))

    # locked gazes: short tension ticks between the two rivals' eyes
    for (x, y) in [(548, 596), (586, 584), (548, 632), (586, 644)]:
        c.line(x, y, x + 22, y - 6, 7, INK)

    # dust motes hanging in the sunbeam
    for i in range(26):
        x = 380 + (i * 97) % 280
        y = 420 + (i * 61) % 380
        c.ellipse(x, y, 4, 4, (255, 240, 200), alpha=190)

    # faint vignette along the bottom edge only, to ground the rug
    c.rect(0, H - 26, W, H, (60, 30, 30), alpha=40)

    return c.downsample()


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    data = png_bytes(draw())
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    assert len(data) <= 1024 * 1024, "over the 1 MiB gate"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (1024, 1024), "wrong dimensions"
    parent = os.path.dirname(os.path.abspath(out))
    os.makedirs(parent, exist_ok=True)
    with open(out, "wb") as fh:
        fh.write(data)
    with open(out, "rb") as fh:
        back = fh.read()
    assert back == data, "written bytes differ on re-read"
    print(f"wrote {out}: {len(data)} bytes, {width}x{height}")


if __name__ == "__main__":
    main()
