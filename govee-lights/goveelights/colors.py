"""Color names, parsing and small color helpers."""

from __future__ import annotations

import colorsys
import re

NAMED = {
    "red": (255, 0, 0), "orange": (255, 100, 0), "amber": (255, 150, 20), "yellow": (255, 210, 0),
    "lime": (150, 255, 0), "green": (0, 255, 0), "mint": (60, 255, 150), "teal": (0, 200, 160),
    "cyan": (0, 255, 255), "sky": (80, 170, 255), "blue": (0, 0, 255), "indigo": (75, 0, 200),
    "purple": (140, 0, 255), "violet": (190, 60, 255), "magenta": (255, 0, 255),
    "pink": (255, 60, 150), "hotpink": (255, 20, 120), "rose": (255, 80, 100), "white": (255, 255, 255),
}

# Named white temperatures (Kelvin) are handled as color_temp, not RGB.
TEMPS = {"candle": 2000, "warm": 2700, "soft": 3000, "neutral": 4000, "daylight": 5500, "cool": 6500}


def parse(value: str):
    """Return ("rgb", (r,g,b)) or ("temp", kelvin). Accepts names, #hex, 'r,g,b', '2700k'."""
    v = value.strip().lower().replace(" ", "")
    if v in NAMED:
        return "rgb", NAMED[v]
    if v in TEMPS:
        return "temp", TEMPS[v]
    m = re.fullmatch(r"(\d{4})k", v)
    if m:
        return "temp", int(m.group(1))
    m = re.fullmatch(r"#?([0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return "rgb", (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = re.fullmatch(r"(\d{1,3}),(\d{1,3}),(\d{1,3})", v)
    if m:
        return "rgb", tuple(min(255, int(x)) for x in m.groups())
    raise ValueError(f"Unknown color '{value}'. Try a name ({', '.join(sorted(NAMED))}), "
                     f"a white ({', '.join(TEMPS)}), #ff8800, '255,136,0' or '2700k'.")


def hsv(h: float, s: float = 1.0, v: float = 1.0) -> tuple[int, int, int]:
    """h in [0,1)."""
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return int(r * 255), int(g * 255), int(b * 255)


def scale(rgb, factor: float) -> tuple[int, int, int]:
    f = max(0.0, min(1.0, factor))
    return tuple(int(c * f) for c in rgb)


def boost(rgb) -> tuple[int, int, int]:
    """Push a (possibly dull) color to full saturation/value so it looks good on LEDs."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if s < 0.15:  # basically grey/white/black album art -> soft warm white
        return (255, 200, 150)
    return hsv(h, max(s, 0.75), 1.0)
