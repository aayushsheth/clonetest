"""Mood scenes. Static ones are one-shot; animated ones run as background effects."""

from __future__ import annotations

import random
import threading
import time

from . import colors
from .lights import Lights

# name -> (description, brightness, color string)
STATIC = {
    "chill":   ("Purple-pink lounge glow", 40, "190,60,255"),
    "focus":   ("Bright daylight for deep work", 100, "5500k"),
    "reading": ("Soft warm white", 70, "3000k"),
    "sunset":  ("Golden-hour orange", 60, "255,90,10"),
    "movie":   ("Dim blue bias light", 10, "0,40,255"),
    "romance": ("Low deep red", 25, "255,0,40"),
    "night":   ("Barely-there amber nightlight", 3, "255,80,0"),
    "gaming":  ("Cyan + magenta energy", 90, "0,255,255"),
}


def party(lights: Lights, stop: threading.Event, speed: float = 1.0) -> None:
    """Fast saturated color jumps, different on every light."""
    lights.power(True)
    lights.brightness(100)
    while not stop.is_set():
        lights.fast_colors([colors.hsv(random.random()) for _ in range(max(1, lights.lan_count))])
        stop.wait(0.45 / max(0.1, speed))


def rainbow(lights: Lights, stop: threading.Event, speed: float = 1.0) -> None:
    """Smooth hue rotation, offset per light so the room 'flows'."""
    lights.power(True)
    lights.brightness(100)
    n = max(1, lights.lan_count)
    h = 0.0
    while not stop.is_set():
        lights.fast_colors([colors.hsv(h + i / n) for i in range(n)])
        h += 0.01 * speed
        stop.wait(0.1)


def breathe(lights: Lights, stop: threading.Event, color: str = "sky", period: float = 6.0) -> None:
    """Slow inhale/exhale - try with a box-breathing period of 16s."""
    import math
    _, rgb = colors.parse(color)
    lights.power(True)
    lights.brightness(100)
    t0 = time.monotonic()
    while not stop.is_set():
        phase = (time.monotonic() - t0) / period
        level = 0.08 + 0.92 * (0.5 - 0.5 * math.cos(2 * math.pi * phase))
        lights.fast_color(colors.scale(rgb, level))
        stop.wait(0.08)


def candle(lights: Lights, stop: threading.Event) -> None:
    """Flickering firelight."""
    lights.power(True)
    lights.brightness(60)
    while not stop.is_set():
        f = random.uniform(0.55, 1.0)
        lights.fast_colors([(255, int(70 + 50 * f * random.random()), 0) for _ in range(max(1, lights.lan_count))])
        stop.wait(random.uniform(0.08, 0.25))


def sunrise(lights: Lights, stop: threading.Event, minutes: float = 15.0) -> None:
    """Wake-up light: deep red -> orange -> daylight over N minutes. Pair with an iPhone alarm automation."""
    stops = [(0.0, (255, 0, 0), 1), (0.35, (255, 60, 0), 20), (0.7, (255, 160, 60), 60), (1.0, (255, 240, 220), 100)]
    total = minutes * 60
    lights.power(True)
    t0 = time.monotonic()
    last_b = -1
    while not stop.is_set():
        p = min(1.0, (time.monotonic() - t0) / total)
        for (p0, c0, b0), (p1, c1, b1) in zip(stops, stops[1:]):
            if p <= p1:
                k = (p - p0) / (p1 - p0)
                rgb = tuple(int(a + (b - a) * k) for a, b in zip(c0, c1))
                bright = int(b0 + (b1 - b0) * k)
                break
        if bright != last_b:
            lights.brightness(max(1, bright))
            last_b = bright
        lights.color(rgb)
        if p >= 1.0:
            return
        stop.wait(2.0)


ANIMATED = {
    "party": ("Random color hits on every light", party),
    "rainbow": ("Flowing rainbow across the room", rainbow),
    "breathe": ("Slow breathing pulse (calm / meditation)", breathe),
    "candle": ("Flickering candlelight", candle),
    "sunrise": ("15-minute wake-up sunrise", sunrise),
}


def all_scenes() -> dict[str, str]:
    out = {k: v[0] for k, v in STATIC.items()}
    out.update({k: v[0] + " (animated)" for k, v in ANIMATED.items()})
    return out


def apply_static(lights: Lights, name: str) -> None:
    _, bright, color = STATIC[name]
    lights.power(True)
    lights.set(color)
    lights.brightness(bright)
