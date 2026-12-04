#!/usr/bin/env python3
"""Render a 1024x1024 editorial infographic summing up 4 December 2026 world news.

Deterministic, fully offline, pure Python 3.13 standard library plus Pillow.
The page is composed on a 2x supersampled canvas (2048x2048) and downscaled with
LANCZOS to the final 1024x1024 RGB PNG so serif headlines and hairline rules stay
crisp. No randomness, no wall clock, no network access; running twice yields
byte-identical output.

Usage:
    python main.py [OUTPUT] | -o/--output OUTPUT      (default: /output/entry.png)
"""

import argparse
import io
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFont, PngImagePlugin

# ----------------------------------------------------------------------------
# Global configuration
# ----------------------------------------------------------------------------
SUPERSAMPLE = 2          # draw at 2x, downsample to the target size
CANVAS = 1024            # final square side in logical pixels
DATE_LINE = "FRIDAY, 4 DEC 2026"

PALETTE = {
    "paper": "#F6F3EC",      # warm off-white page background
    "card": "#FFFDF9",       # story card surface
    "hairline": "#DDD6C7",   # card borders and fine rules
    "navy": "#122033",       # masthead deep ink blue
    "red": "#C8102E",        # accent red
    "ink": "#1A1D21",        # headline text
    "slate": "#4A525D",      # body text
    "muted": "#7A828C",      # captions, source lines, axis labels
    "frame": "#F7F4EE",      # illustration frame fill
}

WIDTH_MARGIN = 0.92          # 8% width headroom so wider Linux/PIL fonts never overflow


def S(v):
    """Map a logical coordinate onto the supersampled pixel grid."""
    return round(v * SUPERSAMPLE)


# ----------------------------------------------------------------------------
# Fonts: cross-platform fallback stacks (macOS, Linux, Windows)
# ----------------------------------------------------------------------------
_WIN = "C:/Windows/Fonts/"
_FONT_PATHS = {
    "serif": [  # bold serif used for headlines and big numerals
        (_WIN + "georgiab.ttf", 0),
        ("/System/Library/Fonts/Supplemental/Georgia Bold.ttf", 0),
        ("/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf", 0),
        ("/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf", 0),
        ("/usr/share/fonts/liberation/LiberationSerif-Bold.ttf", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 0),
        ("/usr/share/fonts/dejavu/DejaVuSerif-Bold.ttf", 0),
        (_WIN + "timesbd.ttf", 0),
    ],
    "bold": [  # sans-serif bold used for kickers, badges and labels
        (_WIN + "segoeuib.ttf", 0),
        (_WIN + "arialbd.ttf", 0),
        ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
        ("/System/Library/Fonts/Helvetica.ttc", 1),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", 0),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf", 0),
        ("/usr/share/fonts/liberation/LiberationSans-Bold.ttf", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
        ("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", 0),
    ],
    "text": [  # sans-serif regular used for body and source lines
        (_WIN + "segoeui.ttf", 0),
        (_WIN + "arial.ttf", 0),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
        ("/System/Library/Fonts/Helvetica.ttc", 0),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", 0),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf", 0),
        ("/usr/share/fonts/liberation/LiberationSans-Regular.ttf", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
        ("/usr/share/fonts/dejavu/DejaVuSans.ttf", 0),
    ],
}

_font_cache = {}
_font_used = {}


def font(role, logical_size):
    """Load (and cache) a font at the given logical pixel size, rendered at 2x."""
    px = max(6, round(logical_size * SUPERSAMPLE))
    key = (role, px)
    if key in _font_cache:
        return _font_cache[key]
    face = None
    for path, index in _FONT_PATHS[role]:
        try:
            face = ImageFont.truetype(path, px, index=index)
            _font_used.setdefault(role, path)
            break
        except (OSError, ValueError):
            continue
    if face is None:
        try:
            face = ImageFont.load_default(px)
        except TypeError:
            face = ImageFont.load_default()
        _font_used.setdefault(role, "PIL default")
    _font_cache[key] = face
    return face


def text_width(f, s):
    bbox = f.getbbox(s)
    return max(bbox[2], int(math.ceil(f.getlength(s))))


def line_height(f):
    ascent, descent = f.getmetrics()
    return ascent + descent


def tracked_width(f, s, tracking):
    return sum(f.getlength(ch) for ch in s) + tracking * (len(s) - 1)


def draw_tracked(draw, x, y, s, f, fill, tracking, anchor="lm"):
    """Draw a string with uniform letter-spacing, advancing the cursor."""
    for ch in s:
        draw.text((x, y), ch, font=f, fill=fill, anchor=anchor)
        x += f.getlength(ch) + tracking
    return x


def wrap_text(text, f, max_w, max_lines):
    """Greedy word wrap by measured pixel width; ellipsis on the last kept line."""
    words = text.split()
    lines, current = [], ""
    for word in words:
        trial = word if not current else current + " " + word
        if text_width(f, trial) <= max_w:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        keep = lines[: max_lines - 1]
        rest = " ".join(lines[max_lines - 1:]).split()
        while rest and text_width(f, " ".join(rest) + "\u2026") > max_w:
            rest = rest[:-1]
        keep.append((" ".join(rest) + "\u2026") if rest else "\u2026")
        lines = keep
    return lines


def block_height(f, n_lines, lh):
    return 0 if n_lines == 0 else (n_lines - 1) * lh + line_height(f)


# ----------------------------------------------------------------------------
# Drawing canvas: logical coordinates with an origin offset onto the 2x image
# ----------------------------------------------------------------------------
class Canvas:
    def __init__(self, img, ox=0.0, oy=0.0):
        self.img = img
        self.ox = ox
        self.oy = oy
        self.d = ImageDraw.Draw(img)

    def P(self, x, y):
        return (S(x + self.ox), S(y + self.oy))

    def line(self, pts, fill, width=1.0):
        self.d.line([self.P(*q) for q in pts], fill=fill, width=max(1, S(width)), joint="curve")

    def polygon(self, pts, fill=None, outline=None, width=1.0):
        q = [self.P(*t) for t in pts]
        if fill:
            self.d.polygon(q, fill=fill)
        if outline:
            self.d.line(q + [q[0]], fill=outline, width=max(1, S(width)), joint="curve")

    def ellipse(self, cx, cy, r, fill=None, outline=None, width=1.0):
        x, y = self.P(cx, cy)
        rr = S(r)
        self.d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill, outline=outline,
                       width=max(1, S(width)))

    def rounded_rect(self, x0, y0, x1, y1, radius, fill=None, outline=None, width=1.0):
        a, b = self.P(x0, y0), self.P(x1, y1)
        self.d.rounded_rectangle((a[0], a[1], b[0] - 1, b[1] - 1), radius=S(radius),
                                 fill=fill, outline=outline, width=max(1, S(width)))

    def arc(self, cx, cy, r, start, end, fill, width):
        x, y = self.P(cx, cy)
        rr = S(r)
        self.d.arc((x - rr, y - rr, x + rr, y + rr), start, end, fill=fill, width=max(1, S(width)))

    def text(self, x, y, s, f, fill, anchor="la"):
        self.d.text(self.P(x, y), s, font=f, fill=fill, anchor=anchor)

    def dash(self, pts, fill, width=1.0, on=5.0, off=4.0):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dist = math.hypot(x1 - x0, y1 - y0)
            if dist == 0:
                continue
            ux, uy = (x1 - x0) / dist, (y1 - y0) / dist
            pos = 0.0
            while pos < dist:
                end = min(pos + on, dist)
                self.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
                          fill, width)
                pos += on + off


# ----------------------------------------------------------------------------
# Illustrations (drawn in local coordinates; see CARDS for each placement)
# ----------------------------------------------------------------------------
def draw_hormuz(c):
    """Schematic Strait of Hormuz: shipping lane, sea mines, closure barrier."""
    c.rounded_rect(0, 0, 340, 220, 10, fill=PALETTE["frame"], outline=PALETTE["hairline"])
    c.rounded_rect(6, 6, 334, 214, 6, fill="#E6EDF1")
    land, coast = "#DCD5C6", "#BDB4A2"
    north = [(8, 8), (332, 8), (332, 46), (292, 58), (252, 72), (218, 90), (186, 102), (150, 98),
             (112, 84), (72, 78), (40, 92), (8, 98)]
    south = [(8, 212), (8, 152), (60, 142), (118, 148), (160, 157), (196, 150), (214, 131),
             (232, 140), (242, 170), (264, 190), (300, 200), (332, 198), (332, 212)]
    c.polygon(north, fill=land)
    c.polygon(south, fill=land)
    c.line(north[2:], coast, 1.2)
    c.line(south[1:-1], coast, 1.2)
    c.text(22, 28, "IRAN", font("bold", 9), "#8C8474")
    c.text(22, 182, "OMAN \u00b7 UAE", font("bold", 9), "#8C8474")
    c.text(70, 133, "STRAIT OF HORMUZ", font("bold", 8), PALETTE["slate"])

    lane = [(14, 126), (70, 121), (130, 124), (180, 120), (210, 119), (262, 128), (326, 150)]
    c.dash(lane, "#8FA3B8", 1.4, 5, 4)

    def tanker(cx, cy):
        c.polygon([(cx - 15, cy - 4), (cx + 12, cy - 4), (cx + 17, cy + 1), (cx + 12, cy + 5),
                   (cx - 15, cy + 5)], fill=PALETTE["navy"])
        c.rounded_rect(cx - 12, cy - 9, cx - 5, cy - 4, 1, fill=PALETTE["slate"])

    def mine(cx, cy):
        for k in range(8):
            a = k * math.pi / 4
            c.line([(cx + 3 * math.cos(a), cy + 3 * math.sin(a)),
                    (cx + 6.5 * math.cos(a), cy + 6.5 * math.sin(a))], "#B83227", 1.2)
        c.ellipse(cx, cy, 3.6, fill="#B83227")

    tanker(52, 122)
    tanker(294, 140)
    mine(132, 112)
    mine(248, 135)
    c.line([(205, 98), (205, 138)], "#B83227", 3)
    c.ellipse(205, 119, 8, fill="#FFFDF9", outline="#B83227", width=2)
    c.line([(201.5, 115.5), (208.5, 122.5)], "#B83227", 2)
    c.line([(208.5, 115.5), (201.5, 122.5)], "#B83227", 2)

    badge, bf = "HORMUZ: CLOSED \u00b7 7 CONDITIONS", font("bold", 8.5)
    bw = text_width(bf, badge) / SUPERSAMPLE + 16
    c.rounded_rect(332 - bw, 191, 332, 211, 10, fill="#B83227")
    c.text(332 - bw / 2, 201, badge, bf, "#FFFDF9", "mm")


def _frame(c, size=112):
    c.rounded_rect(0, 0, size, size, 12, fill=PALETTE["frame"], outline=PALETTE["hairline"])


def draw_chip(c):
    """AI chip with an export-control prohibition symbol."""
    _frame(c)
    blue = "#2B5B84"
    for i in range(5):
        k = 28 + 56 * (i + 1) / 6
        c.line([(k, 19), (k, 28)], blue, 2)
        c.line([(k, 84), (k, 93)], blue, 2)
        c.line([(19, k), (28, k)], blue, 2)
        c.line([(84, k), (93, k)], blue, 2)
    c.rounded_rect(28, 28, 84, 84, 6, fill="#EAF1F7", outline=blue, width=2.5)
    c.rounded_rect(36, 36, 76, 76, 3, fill="#F8FBFD", outline=blue, width=1)
    for k in (1, 2):
        v = 36 + 40 * k / 3
        c.line([(v, 37), (v, 75)], "#BCD0E0", 0.8)
        c.line([(37, v), (75, v)], "#BCD0E0", 0.8)
    c.rounded_rect(44, 47, 68, 65, 3, fill="#F8FBFD")
    c.text(56, 56.5, "AI", font("bold", 15), blue, "mm")
    c.ellipse(86, 26, 15, fill="#FBECEB", outline="#B83227", width=3)
    c.line([(75.4, 36.6), (96.6, 15.4)], "#B83227", 3)


def draw_nato(c):
    """NATO-style compass star with a winter blackout badge."""
    _frame(c)
    c.ellipse(56, 56, 46, fill="#EEF3F8", outline="#D6E2EE", width=3)
    tips, inner = 38.0, 9.5
    ni = inner * math.cos(math.pi / 4)
    left = [(56, 56 - tips), (56 - ni, 56 - ni), (56 - tips, 56), (56 - ni, 56 + ni),
            (56, 56 + tips)]
    right = [(56, 56 - tips), (56 + ni, 56 - ni), (56 + tips, 56), (56 + ni, 56 + ni),
             (56, 56 + tips)]
    c.polygon(left, fill="#3F4E66")
    c.polygon(right, fill="#8FA3B8")
    c.ellipse(87, 87, 15, fill=PALETTE["navy"], outline=PALETTE["card"], width=2)
    c.polygon([(90, 77), (81, 89), (86, 89), (84, 98), (93, 85), (88, 85)], fill=PALETTE["card"])
    c.line([(76, 98), (98, 76)], PALETTE["red"], 2.5)


def draw_scales(c):
    """Scales of justice on columns with a LIVE marker (senate impeachment hearing)."""
    _frame(c)
    plum, plum2 = "#7D4E57", "#9A6B74"
    ang = math.radians(8)
    cx, cy, half = 56, 30, 33
    lx, ly = cx - half * math.cos(ang), cy + half * math.sin(ang)
    rx, ry = cx + half * math.cos(ang), cy - half * math.sin(ang)
    c.line([(56, 33), (56, 70)], plum, 2.5)
    c.line([(lx, ly), (rx, ry)], plum, 2.5)
    for ex, ey in ((lx, ly), (rx, ry)):
        c.polygon([(ex, ey), (ex - 11, ey + 18), (ex + 11, ey + 18)], outline=plum, width=1.2)
        c.arc(ex, ey + 18, 11, 0, 180, plum, 2.2)
    c.ellipse(56, 30, 3.2, fill=plum)
    c.rounded_rect(18, 70, 94, 76, 1, fill=plum)
    for col in (28, 56, 84):
        c.rounded_rect(col - 3.5, 76, col + 3.5, 98, 1, fill=plum2)
    c.rounded_rect(14, 98, 98, 104, 1, fill=plum)
    c.ellipse(98, 12, 9, fill="#F2D6DA")
    c.ellipse(98, 12, 5, fill=PALETTE["red"])
    c.text(88, 12.5, "LIVE", font("bold", 8), PALETTE["red"], "rm")


def draw_ring(c):
    """148-of-193 progress ring for the UN General Assembly vote."""
    _frame(c)
    c.arc(56, 56, 40.5, 0, 360, "#E4E0D8", 11)
    sweep = 360.0 * 148 / 193
    c.arc(56, 56, 40.5, -90, -90 + sweep, "#2E7D6B", 11)
    for a in (-90.0, -90.0 + sweep):
        r = math.radians(a)
        c.ellipse(56 + 40.5 * math.cos(r), 56 + 40.5 * math.sin(r), 5.5, fill="#2E7D6B")
    c.text(56, 51, "148", font("serif", 28), PALETTE["ink"], "mm")
    c.text(56, 73, "OF 193", font("bold", 9), PALETTE["muted"], "mm")


def draw_chart(c):
    """Schematic super El Nino strength curve (illustrative, not measured data)."""
    c.rounded_rect(0, 0, 368, 96, 10, fill="#FBF9F4", outline=PALETTE["hairline"])
    orange, red = "#C46210", PALETTE["red"]

    def X(t):
        return 36 + t / 23.0 * 320

    def Y(v):
        return 72 - v / 3.0 * 50

    def val(t):
        s = 3.4 if t < 7 else 14.0
        return 2.6 * math.exp(-((t - 7) / s) ** 2)

    pts = [(X(i / 96 * 23), Y(val(i / 96 * 23))) for i in range(97)]
    overlay = Image.new("RGBA", (S(368), S(96)), (0, 0, 0, 0))
    ImageDraw.Draw(overlay).polygon([(S(36), S(72))] + [(S(x), S(y)) for x, y in pts]
                                    + [(S(356), S(72))], fill=(196, 98, 16, 45))
    c.img.alpha_composite(overlay, dest=(S(c.ox), S(c.oy)))
    c.line([(36, 72), (356, 72)], "#B9B2A3", 1)
    c.dash([(36, Y(2.0)), (356, Y(2.0))], red, 1.1, 4, 3)
    c.line(pts, orange, 2.2)
    c.ellipse(X(7), Y(val(7)), 3.6, fill=orange, outline=PALETTE["card"], width=1)
    f8 = font("bold", 8)
    c.text(X(7), 13, "SUPER EL NI\u00d1O", f8, orange, "mm")
    c.text(40, 26, "+2.0 VERY STRONG", font("bold", 7.5), red, "la")
    c.text(360, 5, "SCHEMATIC \u00b7 NOT MEASURED DATA", font("bold", 7), PALETTE["muted"], "ra")
    c.text(31, 72, "0", f8, PALETTE["muted"], "rm")
    c.text(31, Y(3.0), "+3", f8, PALETTE["muted"], "rm")
    for t, s, a in ((0, "JUN 2026", "la"), (7, "DEC 2026", "ma"), (23, "MAY 2027", "ra")):
        c.line([(X(t), 72), (X(t), 75)], "#B9B2A3", 1)
        c.text(X(t) + (1 if t == 0 else (-1 if t == 23 else 0)), 77, s, f8, PALETTE["slate"], a)


# ----------------------------------------------------------------------------
# News content: the six stories of 4 December 2026
# ----------------------------------------------------------------------------
CARDS = [
    dict(id=1, kicker="MIDDLE EAST", accent="#B83227", tint="#FBECEB", box=(28, 128, 968, 264),
         pad=22, column_w=560, art=(634, 150, 340, 220), illustration=draw_hormuz, hero=True,
         title_size=24, title_max=2, title_lh=1.22, body_size=14, body_max=4, body_lh=1.42,
         source_size=11, source_top=False,
         title="Iran vows Hormuz stays shut until its seven conditions are met",
         body="Tehran's security chief says the strait will stay closed until the US meets Iran's "
              "seven demands, while the Revolutionary Guards claim more tankers hit sea mines "
              "despite US air cover. The strait is a key route for global oil shipping.",
         source="Sources: CBS News, Iran International",
         metric=("7", "conditions Tehran demands before the strait reopens")),
    dict(id=2, kicker="TECH & POLICY", accent="#2B5B84", tint="#EAF1F7", box=(28, 408, 476, 204),
         pad=18, column_w=312, art=(374, 454, 112, 112), illustration=draw_chip, hero=False,
         title_size=17, title_max=2, title_lh=1.22, body_size=12.5, body_max=4, body_lh=1.38,
         source_size=10.5, source_top=False,
         title="Senators grill Nvidia chief over chips reaching China",
         body="In a bipartisan Senate Banking hearing lasting over three hours, Jensen Huang denied "
              "knowingly selling to diverters but said smuggled systems did end up in China.",
         source="Sources: AP, Variety"),
    dict(id=3, kicker="UKRAINE & NATO", accent="#3F4E66", tint="#ECEFF3", box=(520, 408, 476, 204),
         pad=18, column_w=312, art=(866, 454, 112, 112), illustration=draw_nato, hero=False,
         title_size=17, title_max=2, title_lh=1.22, body_size=12.5, body_max=4, body_lh=1.38,
         source_size=10.5, source_top=False,
         title="Rubio: Russia not serious about ending Ukraine war",
         body="The US secretary of state told NATO allies Moscow has shown no real will for peace, "
              "as fresh overnight Russian strikes again hit Ukrainian energy sites.",
         source="Source: Sky News"),
    dict(id=4, kicker="ASIA POLITICS", accent="#7D4E57", tint="#F5EEF0", box=(28, 628, 476, 204),
         pad=18, column_w=312, art=(374, 674, 112, 112), illustration=draw_scales, hero=False,
         title_size=17, title_max=2, title_lh=1.22, body_size=12.5, body_max=4, body_lh=1.38,
         source_size=10.5, source_top=False,
         title="Philippine VP Duterte takes the stand at her Senate trial",
         body="On day 49 of the televised impeachment trial, Sara Duterte testified on an "
              "unexplained-wealth charge she calls political persecution. Conviction could end her "
              "presidential hopes.",
         source="Sources: ABC News, ABS-CBN"),
    dict(id=5, kicker="UN DIPLOMACY", accent="#2E7D6B", tint="#E9F4F1", box=(520, 628, 476, 204),
         pad=18, column_w=312, art=(866, 674, 112, 112), illustration=draw_ring, hero=False,
         title_size=17, title_max=2, title_lh=1.22, body_size=12.5, body_max=4, body_lh=1.38,
         source_size=10.5, source_top=False,
         title="UN backs Japan's call to abolish nuclear weapons",
         body="The General Assembly adopted Japan's resolution for the 33rd straight year, with 148 "
              "of 193 member states voting in favor.",
         source="Sources: Japan MOFA, Jiji"),
    dict(id=6, kicker="CLIMATE", accent="#C46210", tint="#FDF1E6", box=(28, 848, 968, 132),
         pad=18, column_w=540, art=(610, 866, 368, 96), illustration=draw_chart, hero=False,
         title_size=18, title_max=1, title_lh=1.22, body_size=12.5, body_max=2, body_lh=1.38,
         source_size=10.5, source_top=True,
         title="WMO: record super El Ni\u00f1o to last well into 2027",
         body="The UN weather agency calls it the strongest El Ni\u00f1o since modern records began "
              "in 1950, with extreme-weather risks continuing through 2027.",
         source="Source: WMO"),
]
SOURCES_FOOTER = "Sources: CBS News, Iran International, AP, Sky News, ABC News, Japan MOFA, WMO"


# ----------------------------------------------------------------------------
# Adaptive layout: every text block self-sizes to its column, so wider Linux or
# PIL-default fonts shrink gracefully instead of tripping a hard assertion.
# ----------------------------------------------------------------------------
def draw_left_bar(img, box, radius, color, bar_w):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    rounded = Image.new("L", (w, h), 0)
    ImageDraw.Draw(rounded).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    strip = Image.new("L", (w, h), 0)
    ImageDraw.Draw(strip).rectangle((0, 0, bar_w - 1, h), fill=255)
    img.paste(color, (x0, y0), ImageChops.multiply(rounded, strip))


def draw_card(img, spec, report):
    d = ImageDraw.Draw(img)
    x, y, w, h = spec["box"]
    pad = spec["pad"]
    box2 = (S(x), S(y), S(x + w), S(y + h))
    d.rounded_rectangle((box2[0], box2[1], box2[2] - 1, box2[3] - 1), radius=S(8),
                        fill=PALETTE["card"])
    draw_left_bar(img, box2, S(8), spec["accent"], S(4))
    d.rounded_rectangle((box2[0], box2[1], box2[2] - 1, box2[3] - 1), radius=S(8),
                        outline=PALETTE["hairline"], width=S(1))

    ax, ay, aw, ah = spec["art"]
    spec["illustration"](Canvas(img, ax, ay))

    tx, ty = S(x + pad), S(y + pad)
    max_w = int(S(spec["column_w"]) * WIDTH_MARGIN)
    ph = S(20)
    tracking = S(0.9)

    # kicker pill: shrink the type until the pill fits the text column
    kicker_size = 10.0
    while kicker_size > 7.5:
        pf = font("bold", kicker_size)
        if tracked_width(pf, spec["kicker"], tracking) + S(16) <= max_w:
            break
        kicker_size -= 0.5
    pf = font("bold", kicker_size)
    pw = tracked_width(pf, spec["kicker"], tracking) + S(16)
    d.rounded_rectangle((tx, ty, tx + pw, ty + ph), radius=ph // 2, fill=spec["tint"])
    draw_tracked(d, tx + S(8), ty + ph // 2, spec["kicker"], pf, spec["accent"], tracking)
    row_right = tx + pw

    if spec["hero"]:
        lab = "TOP STORY"
        lab_size = kicker_size
        while lab_size > 7.5:
            lf = font("bold", lab_size)
            if tracked_width(lf, lab, tracking) + S(16) <= max_w - (row_right - tx) - S(6):
                break
            lab_size -= 0.5
        lf = font("bold", lab_size)
        lw = tracked_width(lf, lab, tracking) + S(16)
        x2 = row_right + S(6)
        d.rounded_rectangle((x2, ty, x2 + lw, ty + ph), radius=ph // 2, fill=PALETTE["red"])
        draw_tracked(d, x2 + S(8), ty + ph // 2, lab, lf, "#FFFDF9", tracking)
        row_right = x2 + lw

    # source line: shrink to fit; on a same-row card, fall back to the bottom
    source_size = float(spec["source_size"])
    while source_size > 7.5:
        sf = font("text", source_size)
        if text_width(sf, spec["source"]) <= max_w:
            break
        source_size -= 0.5
    sf = font("text", source_size)
    sw = text_width(sf, spec["source"])
    if spec["source_top"] and row_right + S(10) <= tx + max_w - sw:
        sx = tx + max_w - sw
        sy = ty + (ph - line_height(sf)) // 2
        floor_y, margin = S(y + h - pad), S(3)
    else:
        sx, sy = tx, S(y + h - pad) - line_height(sf)
        floor_y, margin = sy, S(8)
    d.text((sx, sy), spec["source"], font=sf, fill=PALETTE["muted"], anchor="la")

    # title: shrink the serif type until the wrapped lines fit the column
    title_size = float(spec["title_size"])
    while title_size > 11.0:
        tf = font("serif", title_size)
        tlines = wrap_text(spec["title"], tf, max_w, spec["title_max"])
        if max((text_width(tf, l) for l in tlines), default=0) <= max_w:
            break
        title_size -= 0.5
    tf = font("serif", title_size)
    tlines = wrap_text(spec["title"], tf, max_w, spec["title_max"])
    tlh = int(S(title_size) * spec["title_lh"])
    th = block_height(tf, len(tlines), tlh)
    cur = ty + ph + S(10)
    for i, line in enumerate(tlines):
        d.text((tx, cur + i * tlh), line, font=tf, fill=PALETTE["ink"], anchor="la")
    cur += th + S(8)

    # body: step down the type (and gently tighten leading) until it fits above
    # the source line; in the worst case it truncates to one ellipsised line
    # rather than ever raising.
    body_size = float(spec["body_size"])
    body_lh = float(spec["body_lh"])
    max_lines = spec["body_max"]
    while True:
        bf = font("text", body_size)
        blines = wrap_text(spec["body"], bf, max_w, max_lines)
        blh = int(S(body_size) * body_lh)
        bh = block_height(bf, len(blines), blh)
        wide = max((text_width(bf, l) for l in blines), default=0) > max_w
        if not wide and cur + bh + margin <= floor_y:
            break
        if body_size > 8.0:
            body_size -= 0.5
            body_lh = max(1.25, body_lh - 0.02)
        elif max_lines > 1:
            max_lines -= 1
            body_size = float(spec["body_size"])
            body_lh = float(spec["body_lh"])
        else:
            body_size, body_lh, max_lines = 8.0, 1.25, 1
            break
    bf = font("text", body_size)
    blines = wrap_text(spec["body"], bf, max_w, max_lines)
    blh = int(S(body_size) * body_lh)
    bh = block_height(bf, len(blines), blh)
    for i, line in enumerate(blines):
        d.text((tx, cur + i * blh), line, font=bf, fill=PALETTE["slate"], anchor="la")
    cur += bh

    # metric row: shrink the caption until the whole row fits the column
    if spec.get("metric"):
        num, cap = spec["metric"]
        num_size, cap_size = 22.0, 11.0
        while cap_size > 7.5:
            nf = font("serif", num_size)
            cf = font("text", cap_size)
            if text_width(nf, num) + S(10) + text_width(cf, cap) <= max_w:
                break
            cap_size -= 0.5
        nf = font("serif", num_size)
        cf = font("text", cap_size)
        nw = text_width(nf, num)
        my = cur + S(8)
        d.text((tx, my), num, font=nf, fill=spec["accent"], anchor="la")
        d.text((tx + nw + S(10), my + line_height(nf) // 2), cap, font=cf,
               fill=PALETTE["slate"], anchor="lm")
        cur = my + line_height(nf)

    report.append((spec["id"], len(tlines), len(blines), body_size,
                   max(0.0, (floor_y - cur) / SUPERSAMPLE)))


# ----------------------------------------------------------------------------
# Page composition
# ----------------------------------------------------------------------------
def render():
    img = Image.new("RGBA", (S(CANVAS), S(CANVAS)), PALETTE["paper"])
    d = ImageDraw.Draw(img)

    # masthead
    d.rectangle((0, 0, S(CANVAS) - 1, S(104) - 1), fill=PALETTE["navy"])
    d.rectangle((0, S(104), S(CANVAS) - 1, S(108) - 1), fill=PALETTE["red"])
    d.text((S(28), S(17)), "THE DAILY BRIEF", font=font("serif", 34), fill="#FFFDF9", anchor="la")
    draw_tracked(d, S(28), S(75), "WORLD NEWS IN ONE FRAME", font("bold", 13), "#B9C2D0", S(1.8))
    d.text((S(996), S(31)), DATE_LINE, font=font("bold", 13), fill="#E9E4D8", anchor="ra")
    pf, tracking = font("bold", 10), S(0.9)
    lab = "6 KEY STORIES"
    lw = tracked_width(pf, lab, tracking) + S(16)
    d.rounded_rectangle((S(996) - lw, S(54), S(996), S(74)), radius=S(10), fill=PALETTE["red"])
    draw_tracked(d, S(996) - lw + S(8), S(64), lab, pf, "#FFFDF9", tracking)

    report = []
    for spec in CARDS:
        draw_card(img, spec, report)

    # footer: shrink the type until the left and right labels cannot collide
    left = SOURCES_FOOTER
    right = "DEC 4, 2026 \u00b7 GLOBAL EDITION"
    footer_size = 10.5
    while footer_size > 7.0:
        ff = font("text", footer_size)
        rf = font("bold", footer_size)
        left_w = text_width(ff, left)
        right_w = tracked_width(rf, right, S(0.6))
        if left_w + S(16) + right_w <= S(996) - S(28):
            break
        footer_size -= 0.5
    ff = font("text", footer_size)
    rf = font("bold", footer_size)
    left_w = text_width(ff, left)
    right_w = tracked_width(rf, right, S(0.6))
    d.text((S(28), S(1002)), left, font=ff, fill=PALETTE["muted"], anchor="lm")
    draw_tracked(d, S(996) - right_w, S(1002), right, rf, PALETTE["muted"], S(0.6))

    out = img.convert("RGB").resize((CANVAS, CANVAS), Image.Resampling.LANCZOS)
    return out, report


# ----------------------------------------------------------------------------
# Deterministic save + CLI
# ----------------------------------------------------------------------------
def save_png(img, path):
    """Encode a metadata-free PNG in memory, verify it, then write it in one shot.

    Encoding into a BytesIO first guarantees the size/mode assertions hold before
    anything touches the filesystem. An empty PngImagePlugin.PngInfo() means no
    textual ancillary chunks are emitted, and compress_level=9 + optimize give a
    canonical deflate stream, so the same input image always yields the same bytes.
    """
    assert img.size == (CANVAS, CANVAS), f"unexpected size {img.size}"
    assert img.mode == "RGB", f"unexpected mode {img.mode}"
    buffer = io.BytesIO()
    img.save(buffer, format="PNG", optimize=True, compress_level=9,
             pnginfo=PngImagePlugin.PngInfo())
    payload = buffer.getvalue()
    assert len(payload) < 1024 * 1024, f"PNG too large: {len(payload)} bytes"
    with open(path, "wb") as fh:
        fh.write(payload)
    return len(payload)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Render the 4 Dec 2026 world-news infographic.",
        epilog="Fully offline and deterministic: repeated runs produce byte-identical PNGs.")
    ap.add_argument("output", nargs="?", help="output PNG path")
    ap.add_argument("-o", "--output", dest="out", help="output PNG path")
    args = ap.parse_args(argv)
    path = args.out or args.output or "/output/entry.png"
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)

    img, report = render()
    size = save_png(img, path)
    print(f"wrote {path} ({size} bytes)")
    print("fonts:", {k: os.path.basename(v) for k, v in _font_used.items()})
    for cid, nt, nb, bs, spare in report:
        print(f"card {cid}: title {nt} line(s), body {nb} line(s) @ {bs}px, spare {spare:.1f}px")
    return 0


if __name__ == "__main__":
    sys.exit(main())
