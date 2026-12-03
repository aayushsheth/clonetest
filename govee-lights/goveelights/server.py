"""Tiny HTTP server your iPhone (Siri Shortcuts) can call on your home Wi-Fi.

  GET /on  /off  /color/purple  /brightness/40  /scene/party  /music/pulse  /album-art  /stop
  GET /say?text=make%20it%20purple   <- one shortcut, any phrase
  GET /status   /scenes
Add ?light=bedroom to target one light. Every request needs ?token=... or an X-Token header.
Responses are short plain-text sentences, so a Shortcut can have Siri speak them.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import config, music, scenes
from .actions import Controller, interpret


def make_handler(ctrl: Controller, token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "goveelights"

        def log_message(self, fmt, *args):
            print(f"[{self.address_string()}] {fmt % args}")

        def _reply(self, code: int, body, ctype="text/plain; charset=utf-8"):
            data = (json.dumps(body, indent=2) if not isinstance(body, str) else body).encode()
            if not isinstance(body, str):
                ctype = "application/json"
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self.do_GET()

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[-1] for k, v in parse_qs(url.query).items()}
            given = self.headers.get("X-Token") or q.get("token", "")
            if not token or not hmac.compare_digest(given.encode(), token.encode()):
                return self._reply(401, "Unauthorized: missing or wrong token")
            parts = [unquote(p) for p in url.path.strip("/").split("/") if p]
            light = q.get("light") or None
            try:
                return self._reply(200, self.route(parts, q, light))
            except (ValueError, KeyError) as e:
                return self._reply(400, str(e))
            except Exception as e:
                return self._reply(500, f"Error: {e}")

        def route(self, parts, q, light):
            if not parts:
                return __doc__
            cmd, arg = parts[0].lower(), (parts[1] if len(parts) > 1 else None)
            if cmd == "on":
                return ctrl.power(True, light)
            if cmd == "off":
                return ctrl.power(False, light)
            if cmd == "color" and arg:
                return ctrl.color(arg, light)
            if cmd == "brightness" and arg:
                return ctrl.brightness(int(arg), light)
            if cmd == "scene" and arg:
                return ctrl.scene(arg, light)
            if cmd == "music":
                return ctrl.music(arg or "pulse", light, input_device=q.get("input"))
            if cmd in ("album-art", "albumart", "nowplaying"):
                return ctrl.album_art(light)
            if cmd == "stop":
                return ctrl.stop()
            if cmd == "say":
                return interpret(ctrl, q.get("text") or (arg or ""))
            if cmd == "status":
                return ctrl.status()
            if cmd == "scenes":
                return {"scenes": scenes.all_scenes(), "music_modes": music.MODES}
            raise ValueError(f"Unknown command '/{'/'.join(parts)}'")

    return Handler


def local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def ensure_token(cfg: dict) -> str:
    if not cfg.get("server_token"):
        cfg["server_token"] = secrets.token_urlsafe(16)
        config.save(cfg)
    return cfg["server_token"]


def serve(host: str = "0.0.0.0", port: int = 8787, cfg: dict | None = None) -> None:
    cfg = cfg if cfg is not None else config.load()
    token = ensure_token(cfg)
    ctrl = Controller(cfg)
    httpd = ThreadingHTTPServer((host, port), make_handler(ctrl, token))
    hostname = socket.gethostname().split(".")[0]
    print(f"Govee lights server on http://{local_ip()}:{port}  (also http://{hostname}.local:{port})")
    print(f"Token: {token}")
    print(f"Try:   http://{local_ip()}:{port}/scene/party?token={token}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ctrl.stop()
        httpd.server_close()
