"""Album-art lighting: whenever the song changes, the room takes on the cover art's color.

Sources: Spotify or Apple Music on macOS (via osascript), or any MPRIS player on Linux (via playerctl).
Requires: pip install 'goveelights[art]'  (Pillow)
"""

from __future__ import annotations

import io
import platform
import re
import subprocess
import threading
import urllib.request

from . import colors
from .lights import Lights


def _osa(script: str) -> str:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=10)
    return r.stdout.strip() if r.returncode == 0 else ""


def _running(app: str) -> bool:
    return _osa(f'application "{app}" is running') == "true"


def current_track() -> dict | None:
    """{'id', 'title', 'artist', 'art': bytes|None} for whatever is playing, or None."""
    system = platform.system()
    if system == "Darwin":
        if _running("Spotify") and _osa('tell application "Spotify" to player state as string') == "playing":
            info = _osa('tell application "Spotify" to (id of current track) & "|||" & (name of current track) '
                        '& "|||" & (artist of current track) & "|||" & (artwork url of current track)')
            if info:
                tid, title, artist, url = (info.split("|||") + ["", "", "", ""])[:4]
                return {"id": tid, "title": title, "artist": artist, "art_url": url}
        if _running("Music") and _osa('tell application "Music" to player state as string') == "playing":
            info = _osa('tell application "Music" to (persistent ID of current track) & "|||" & '
                        '(name of current track) & "|||" & (artist of current track)')
            if info:
                tid, title, artist = (info.split("|||") + ["", "", ""])[:3]
                return {"id": tid, "title": title, "artist": artist, "art_osa": "Music"}
        return None
    if system == "Linux":
        try:
            r = subprocess.run(["playerctl", "metadata", "--format",
                                "{{status}}|||{{mpris:trackid}}|||{{title}}|||{{artist}}|||{{mpris:artUrl}}"],
                               capture_output=True, text=True, timeout=5)
        except FileNotFoundError:
            return None
        parts = (r.stdout.strip().split("|||") + [""] * 5)[:5]
        if parts[0] != "Playing":
            return None
        return {"id": parts[1] or parts[2], "title": parts[2], "artist": parts[3], "art_url": parts[4]}
    return None


def _art_bytes(track: dict) -> bytes | None:
    url = track.get("art_url")
    if url:
        if url.startswith("file://"):
            with open(urllib.request.url2pathname(url[7:]), "rb") as fh:
                return fh.read()
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.read()
    if track.get("art_osa") == "Music":
        out = _osa('tell application "Music" to get raw data of artwork 1 of current track')
        m = re.search(r"«data \w{4}([0-9A-Fa-f]+)»", out)
        return bytes.fromhex(m.group(1)) if m else None
    return None


def dominant_color(image_bytes: bytes) -> tuple[int, int, int]:
    """The most *vivid* common color of an image (not just the average, which is usually brown)."""
    from PIL import Image
    import colorsys

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize((64, 64))
    pal_img = img.quantize(colors=6)
    palette = pal_img.getpalette()
    best, best_score = (255, 200, 150), -1.0
    for count, idx in pal_img.getcolors():
        rgb = tuple(palette[idx * 3: idx * 3 + 3])
        _, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        score = count * (0.15 + s) * (0.2 + v)
        if score > best_score:
            best, best_score = rgb, score
    return colors.boost(best)


def run(lights: Lights, stop: threading.Event, poll: float = 3.0, on_change=None) -> None:
    last_id = None
    while not stop.is_set():
        try:
            track = current_track()
        except Exception:
            track = None
        if track and track.get("id") != last_id:
            last_id = track.get("id")
            art = _art_bytes(track)
            if art:
                rgb = dominant_color(art)
                lights.color(rgb)
                if on_change:
                    on_change(track, rgb)
        stop.wait(poll)
