"""Shared high-level actions used by the CLI, the Siri HTTP server and the MCP server."""

from __future__ import annotations

import functools
import re

from . import music, nowplaying, scenes
from .lights import EffectRunner, Lights


class Controller:
    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg
        self.effects = EffectRunner()

    def lights(self, target: str | None = None) -> Lights:
        return Lights(self.cfg, target=target)

    def power(self, on: bool, target=None) -> str:
        if not on:
            self.effects.stop()
        L = self.lights(target)
        L.power(on)
        return f"Turned {'on' if on else 'off'}: {', '.join(L.names())}"

    def color(self, value: str, target=None) -> str:
        self.effects.stop()
        L = self.lights(target)
        L.power(True)
        L.set(value)
        return f"Set {value} on {', '.join(L.names())}"

    def brightness(self, level: int, target=None) -> str:
        L = self.lights(target)
        L.brightness(level)
        return f"Brightness {level}% on {', '.join(L.names())}"

    def scene(self, name: str, target=None, **opts) -> str:
        name = name.lower().strip()
        L = self.lights(target)
        if name in scenes.STATIC:
            self.effects.stop()
            scenes.apply_static(L, name)
            return f"Scene '{name}' on"
        if name in scenes.ANIMATED:
            fn = scenes.ANIMATED[name][1]
            self.effects.start(name, functools.partial(_call, fn, L, opts))
            return f"Scene '{name}' running (stop with 'stop')"
        raise ValueError(f"Unknown scene '{name}'. Options: {', '.join(scenes.all_scenes())}")

    def music(self, mode: str = "pulse", target=None, input_device=None) -> str:
        if mode not in music.MODES:
            raise ValueError(f"Unknown mode '{mode}'. Options: {', '.join(music.MODES)}")
        L = self.lights(target)
        self.effects.start(f"music:{mode}", lambda stop: music.run(L, stop, mode=mode, input_device=input_device))
        return f"Music sync ({mode}) running on {L.lan_count} light(s)"

    def album_art(self, target=None) -> str:
        L = self.lights(target)
        self.effects.start("album-art", lambda stop: nowplaying.run(L, stop))
        return "Album-art colors on: lights follow the cover of whatever's playing"

    def stop(self) -> str:
        was = self.effects.current
        self.effects.stop()
        return f"Stopped {was}" if was else "Nothing was running"

    def status(self) -> dict:
        return {"effect": self.effects.current, "last_error": self.effects.last_error}


def interpret(ctrl: Controller, text: str) -> str:
    """Rule-based understanding of a spoken phrase, for a single 'Hey Siri, lights' shortcut.

    e.g. "make it purple", "party mode", "sync to the music", "dim to 20", "movie time", "turn off"
    """
    from . import colors

    t = text.lower().strip().rstrip(".!?")
    words = re.findall(r"[a-z]+|\d+", t)
    target = None
    m = re.search(r"\b(?:in|on|off|for) the ([a-z ]+?)(?: lights?| lamps?)?$", t)
    if m and m.group(1).strip() not in ("light", "lights", "lamp", "lamps", "room", "music", "beat", "song"):
        target = m.group(1).strip()
        # drop the room name so it can't be mistaken for a color/scene; keep the "on"/"off"
        t = t[: m.start()] + " " + m.group(0).split()[0]
        words = re.findall(r"[a-z]+|\d+", t)

    if any(p in t for p in ("stop", "cancel", "enough")):
        return ctrl.stop()
    if re.search(r"\b(off|kill|lights out|goodnight|good night)\b", t):
        return ctrl.power(False, target)
    if any(p in t for p in ("music", "song", "beat", "dance", "sync")):
        mode = next((w for w in words if w in music.MODES), "pulse")
        return ctrl.music(mode, target)
    if any(p in t for p in ("album", "cover", "artwork", "now playing")):
        return ctrl.album_art(target)
    for w in words:
        if w in scenes.STATIC or w in scenes.ANIMATED:
            return ctrl.scene(w, target)
    m = re.search(r"(\d{1,3})\s*(%|percent)?", t)
    if m and any(p in t for p in ("bright", "dim", "percent", "%", "level")):
        return ctrl.brightness(int(m.group(1)), target)
    if "dim" in t or "darker" in t:
        return ctrl.brightness(15, target)
    if "brighter" in t or "full" in t:
        return ctrl.brightness(100, target)
    for w in words:
        if w in colors.NAMED or w in colors.TEMPS:
            return ctrl.color(w, target)
    if re.search(r"\bon\b", t):
        return ctrl.power(True, target)
    return ("Sorry, I didn't get that. Try a color, a scene like party or chill, "
            "'sync to music', 'dim to 20', or 'off'.")


def _call(fn, lights, opts, stop):
    return fn(lights, stop, **opts)
