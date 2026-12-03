"""Music-reactive lighting: listen to an audio input, find the beat, drive the lights over LAN.

Audio source:
  * simplest: your laptop mic hears the speakers (works with anything, incl. AirPlay / a party)
  * cleanest: route system audio into a virtual input (macOS: BlackHole, Windows: "Stereo Mix",
    Linux: a PulseAudio/PipeWire "Monitor of ..." source) and pass --input <name>.

Requires: pip install 'goveelights[music]'  (numpy + sounddevice)
"""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass

from . import colors
from .lights import Lights

GOLDEN = 0.61803398875
MODES = {
    "pulse": "Brightness punches with the bass; color steps around the wheel on every beat",
    "spectrum": "Bass=red, mids=green, highs=blue - the color *is* the sound",
    "strobe": "Every light flashes a different random color on each beat, then fades",
    "chill": "Slow color drift; loudness gently breathes the brightness",
}


@dataclass
class Features:
    level: float = 0.0   # overall loudness 0..1 (auto-gained)
    bass: float = 0.0    # 0..1
    mid: float = 0.0
    treble: float = 0.0
    beat: bool = False


class Analyzer:
    """Turns raw audio blocks into normalized features with an automatic gain, so it works at any volume."""

    def __init__(self, samplerate: int = 44100):
        import numpy as np  # local import: only needed for music
        self.np = np
        self.sr = samplerate
        self._peaks = {"level": 1e-4, "bass": 1e-4, "mid": 1e-4, "treble": 1e-4}
        self._bass_avg = 0.0
        self._last_beat = 0.0

    def process(self, block, now: float | None = None) -> Features:
        np = self.np
        now = time.monotonic() if now is None else now
        x = np.asarray(block, dtype=np.float32)
        if x.ndim > 1:
            x = x.mean(axis=1)
        if x.size == 0:
            return Features()
        spec = np.abs(np.fft.rfft(x * np.hanning(x.size)))
        freqs = np.fft.rfftfreq(x.size, 1.0 / self.sr)

        def band(lo, hi):
            m = (freqs >= lo) & (freqs < hi)
            return float(spec[m].mean()) if m.any() else 0.0

        raw = {
            "level": float(np.sqrt(np.mean(x ** 2))),
            "bass": band(20, 160),
            "mid": band(160, 2000),
            "treble": band(2000, 10000),
        }
        out = {}
        for k, v in raw.items():
            # fast-attack, slow-release peak tracker = automatic gain control
            self._peaks[k] = max(v, self._peaks[k] * 0.995, 1e-4)
            out[k] = min(1.0, v / self._peaks[k])

        bass = raw["bass"]
        beat = False
        if self._bass_avg > 0 and bass > 1.45 * self._bass_avg and out["bass"] > 0.35 and now - self._last_beat > 0.18:
            beat = True
            self._last_beat = now
        self._bass_avg = bass if self._bass_avg == 0 else 0.92 * self._bass_avg + 0.08 * bass
        return Features(beat=beat, **out)


class Visualizer:
    """Maps features -> one color per light. Pure logic, no I/O (easy to test)."""

    def __init__(self, mode: str = "pulse", n_lights: int = 1, floor: float = 0.06):
        if mode not in MODES:
            raise ValueError(f"Unknown music mode '{mode}'. Options: {', '.join(MODES)}")
        self.mode = mode
        self.n = max(1, n_lights)
        self.floor = floor
        self.hue = random.random()
        self.env = 0.0
        self.strobe = [(0, 0, 0)] * self.n
        self.t0 = time.monotonic()

    def frame(self, f: Features) -> list[tuple[int, int, int]]:
        if self.mode == "pulse":
            if f.beat:
                self.hue = (self.hue + GOLDEN) % 1.0
                self.env = 1.0
            self.env = max(f.bass * 0.85, self.env * 0.82)
            lvl = self.floor + (1 - self.floor) * self.env
            return [colors.hsv(self.hue + i * 0.08, 1.0, lvl) for i in range(self.n)]

        if self.mode == "spectrum":
            total = f.bass + f.mid + f.treble or 1.0
            rgb = (255 * f.bass / total, 255 * f.mid / total, 255 * f.treble / total)
            m = max(rgb) or 1.0
            rgb = tuple(c / m * 255 for c in rgb)  # full saturation, then scale by loudness
            return [colors.scale(rgb, self.floor + (1 - self.floor) * f.level)] * self.n

        if self.mode == "strobe":
            if f.beat:
                self.strobe = [colors.hsv(random.random()) for _ in range(self.n)]
            else:
                self.strobe = [colors.scale(c, 0.75) for c in self.strobe]
            return self.strobe

        # chill
        self.hue = ((time.monotonic() - self.t0) / 40.0) % 1.0
        lvl = 0.25 + 0.75 * f.level
        return [colors.hsv(self.hue + i * 0.15, 0.85, lvl) for i in range(self.n)]


def list_inputs() -> list[str]:
    import sounddevice as sd
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            out.append(f"[{i}] {d['name']}  ({d['max_input_channels']} ch, {int(d['default_samplerate'])} Hz)")
    return out


def run(lights: Lights, stop: threading.Event, mode: str = "pulse", input_device=None,
        fps: float = 15.0, samplerate: int = 44100) -> None:
    """Blocking loop until `stop` is set. Run inside EffectRunner or directly."""
    try:
        import sounddevice as sd
    except ImportError as e:
        raise RuntimeError("Music sync needs: pip install 'goveelights[music]'") from e
    if lights.lan_count == 0:
        raise RuntimeError("Music sync needs LAN-controlled lights (the cloud API is far too slow/rate limited).")

    if isinstance(input_device, str) and input_device.isdigit():
        input_device = int(input_device)
    analyzer = Analyzer(samplerate)
    viz = Visualizer(mode, lights.lan_count)
    latest: dict[str, Features] = {"f": Features()}
    beat_seen = threading.Event()

    def callback(indata, frames, t, status):
        f = analyzer.process(indata.copy())
        if f.beat:
            beat_seen.set()
        latest["f"] = f

    lights.power(True)
    lights.brightness(100)
    period = 1.0 / max(1.0, min(30.0, fps))
    last_sent: list | None = None
    with sd.InputStream(device=input_device, channels=1, samplerate=samplerate, blocksize=1024, callback=callback):
        while not stop.is_set():
            f = latest["f"]
            if beat_seen.is_set():  # never miss a beat that landed between frames
                f = Features(f.level, f.bass, f.mid, f.treble, beat=True)
                beat_seen.clear()
            cols = viz.frame(f)
            if cols != last_sent:
                lights.fast_colors(cols)
                last_sent = cols
            stop.wait(period)
