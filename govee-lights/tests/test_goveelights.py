import json
import math
import threading
import time
import urllib.error
import urllib.request

import pytest

from goveelights import colors, config
from goveelights.actions import Controller, interpret
from goveelights.lan import LanClient, discover
from goveelights.lights import Lights

from fake_device import FakeGovee


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("GOVEE_LIGHTS_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.delenv("GOVEE_API_KEY", raising=False)
    c = config.load()
    c["devices"] = [{"ip": "127.0.0.1", "device": "AA:BB:CC:DD:EE:FF:00:11", "sku": "H6159", "name": "desk"}]
    config.save(c)
    return config.load()


@pytest.fixture
def fake():
    with FakeGovee() as f:
        yield f


def wait_for(pred, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def test_discover_unicast(fake):
    devs = discover(timeout=0.6, extra_ips=["127.0.0.1"])
    assert [(d.ip, d.sku) for d in devs] == [("127.0.0.1", "H6159")]


def test_lan_commands_and_status(fake):
    c = LanClient("127.0.0.1")
    c.power(True)
    c.brightness(150)  # clamps to 100
    c.color(300, 10, -5)  # clamps
    assert wait_for(lambda: fake.state["color"] == {"r": 255, "g": 10, "b": 0})
    st = c.status()
    assert st["onOff"] == 1 and st["brightness"] == 100


def test_color_temp(fake):
    LanClient("127.0.0.1").color_temp(2700)
    assert wait_for(lambda: fake.state["colorTemInKelvin"] == 2700)


def test_colors_parse():
    assert colors.parse("purple") == ("rgb", (140, 0, 255))
    assert colors.parse("#FF8800") == ("rgb", (255, 136, 0))
    assert colors.parse("255, 136, 0") == ("rgb", (255, 136, 0))
    assert colors.parse("warm") == ("temp", 2700)
    assert colors.parse("3500K") == ("temp", 3500)
    with pytest.raises(ValueError):
        colors.parse("blurple")


def test_target_filter(cfg, fake):
    assert Lights(cfg, target="desk").names() == ["desk"]
    with pytest.raises(RuntimeError):
        Lights(cfg, target="kitchen", auto_discover=False)


@pytest.mark.parametrize("phrase,expect", [
    ("make it purple", lambda s: s["color"] == {"r": 140, "g": 0, "b": 255}),
    ("movie time", lambda s: s["brightness"] == 10),
    ("dim to 20 percent", lambda s: s["brightness"] == 20),
    ("turn off the desk lights", lambda s: s["onOff"] == 0),
    ("warm light please", lambda s: s["colorTemInKelvin"] == 2700),
])
def test_interpret(cfg, fake, phrase, expect):
    fake.state["onOff"] = 1
    msg = interpret(Controller(cfg), phrase)
    assert "Sorry" not in msg
    assert wait_for(lambda: expect(fake.state)), (phrase, msg, fake.state)


def test_interpret_unknown(cfg, fake):
    assert interpret(Controller(cfg), "make me a sandwich").startswith("Sorry")


def test_animated_scene_runs_and_stops(cfg, fake):
    ctrl = Controller(cfg)
    ctrl.scene("party", speed=10)
    assert ctrl.effects.current == "party"
    assert wait_for(lambda: sum(m["cmd"] == "colorwc" for m in fake.received) >= 3)
    ctrl.stop()
    assert ctrl.effects.current is None


def test_music_analyzer_detects_beats_and_visualizer():
    np = pytest.importorskip("numpy")
    from goveelights.music import Analyzer, Visualizer
    sr, n = 44100, 1024
    a = Analyzer(sr)
    t = np.arange(n) / sr
    quiet = 0.01 * np.sin(2 * math.pi * 2000 * t)
    kick = 0.9 * np.sin(2 * math.pi * 60 * t)
    beats, now = 0, 0.0
    viz = Visualizer("pulse", n_lights=2)
    frames = []
    for i in range(60):
        now += n / sr
        f = a.process(kick if i % 20 == 10 else quiet, now=now)
        beats += f.beat
        frames.append(viz.frame(f))
    assert beats == 3
    assert all(len(fr) == 2 for fr in frames)
    for mode in ("spectrum", "strobe", "chill"):
        v = Visualizer(mode, 3)
        out = v.frame(a.process(kick, now=now + 1))
        assert len(out) == 3 and all(0 <= c <= 255 for rgb in out for c in rgb)


def test_dominant_color_picks_vivid():
    Image = pytest.importorskip("PIL.Image")
    import io
    img = Image.new("RGB", (100, 100), (90, 80, 70))  # mostly dull brown
    for x in range(30):
        for y in range(100):
            img.putpixel((x, y), (20, 60, 230))  # a strong blue stripe
    buf = io.BytesIO()
    img.save(buf, "PNG")
    from goveelights.nowplaying import dominant_color
    r, g, b = dominant_color(buf.getvalue())
    assert b > 200 and r < 100


def test_http_server(cfg, fake):
    from http.server import ThreadingHTTPServer
    from goveelights.server import make_handler
    ctrl = Controller(cfg)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctrl, "secret"))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/on")
        assert e.value.code == 401
        body = urllib.request.urlopen(base + "/color/teal?token=secret").read().decode()
        assert "teal" in body
        assert wait_for(lambda: fake.state["color"] == {"r": 0, "g": 200, "b": 160})
        req = urllib.request.Request(base + "/say?text=party%20mode", headers={"X-Token": "secret"})
        assert "party" in urllib.request.urlopen(req).read().decode()
        st = json.loads(urllib.request.urlopen(base + "/status?token=secret").read())
        assert st["effect"] == "party"
        assert "Stopped" in urllib.request.urlopen(base + "/stop?token=secret").read().decode()
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/scene/nope?token=secret")
        assert e.value.code == 400
    finally:
        ctrl.stop()
        httpd.shutdown()


def test_mcp_server_builds(cfg):
    pytest.importorskip("mcp")
    from goveelights.mcp_server import build_server
    assert build_server() is not None
