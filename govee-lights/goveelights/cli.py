"""`govee` command line."""

from __future__ import annotations

import argparse
import json
import sys

from . import config, music, scenes
from .actions import Controller, interpret
from .cloud import CloudClient
from .lan import LanClient, discover


def cmd_discover(args, cfg):
    devs = discover(timeout=args.timeout, extra_ips=cfg.get("scan_ips"))
    if not devs:
        print("No lights answered. Checklist:\n"
              "  1. Govee Home app -> each light -> settings (gear) -> turn on 'LAN Control'\n"
              "  2. Laptop on the same Wi-Fi as the lights (not a guest network)\n"
              "  3. Firewall allows UDP 4001-4003; or add IPs: govee config --scan-ip 192.168.1.50")
        return 1
    known = {d["device"]: d.get("name", "") for d in cfg.get("devices", [])}
    cfg["devices"] = []
    for d in devs:
        d.name = known.get(d.device, "")
        cfg["devices"].append(d.to_dict())
        print(f"  {d.sku:8} {d.ip:16} {d.device}  {d.name or '(unnamed: govee name ' + d.ip + ' desk)'}")
    print(f"Saved {len(devs)} light(s) to {config.save(cfg)}")
    return 0


def cmd_name(args, cfg):
    for d in cfg.get("devices", []):
        if args.which in (d["ip"], d["device"], d["sku"], d.get("name")):
            d["name"] = args.name
            config.save(cfg)
            print(f"{d['sku']} at {d['ip']} is now '{args.name}'")
            return 0
    print(f"No saved light matches '{args.which}'. Run `govee discover` first.")
    return 1


def cmd_config(args, cfg):
    if args.api_key:
        cfg["api_key"] = args.api_key
    if args.scan_ip:
        cfg["scan_ips"] = sorted(set(cfg.get("scan_ips", []) + args.scan_ip))
    if args.new_token:
        cfg["server_token"] = ""
        from .server import ensure_token
        ensure_token(cfg)
    if args.api_key or args.scan_ip or args.new_token:
        config.save(cfg)
    shown = dict(cfg)
    if shown.get("api_key"):
        shown["api_key"] = shown["api_key"][:4] + "…"
    print(f"# {config.path()}\n{json.dumps(shown, indent=2)}")
    return 0


def cmd_cloud_sync(args, cfg):
    devs = CloudClient(cfg.get("api_key", "")).devices()
    lan_ids = {d["device"] for d in cfg.get("devices", [])}
    cfg["cloud_devices"] = []
    print("Use these sku/device values in Siri Shortcuts (see docs/SIRI.md):")
    for d in devs:
        on_lan = d["device"] in lan_ids
        print(f"  {d.get('deviceName', ''):24} sku={d['sku']:8} device={d['device']}  {'[LAN]' if on_lan else '[cloud]'}")
        for ld in cfg.get("devices", []):  # borrow the app's names for LAN lights
            if ld["device"] == d["device"] and not ld.get("name"):
                ld["name"] = d.get("deviceName", "")
        if not on_lan and d.get("type", "").endswith("light"):
            cfg["cloud_devices"].append({"sku": d["sku"], "device": d["device"], "name": d.get("deviceName", "")})
    config.save(cfg)
    return 0


def cmd_status(args, cfg):
    for d in cfg.get("devices", []):
        st = LanClient(d["ip"]).status()
        print(f"  {d.get('name') or d['sku']:16} {d['ip']:16} {json.dumps(st) if st else 'no reply'}")
    return 0


def run_effect(ctrl: Controller, msg: str):
    print(msg + "  (Ctrl+C to stop)")
    ctrl.effects.wait()
    if ctrl.effects.last_error:
        print(ctrl.effects.last_error, file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="govee", description="Govee lights from your laptop, Siri, Claude and your music.")
    p.add_argument("-l", "--light", help="only lights whose name/IP/model contains this (default: all)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("discover", help="find LAN-enabled lights and save them")
    s.add_argument("--timeout", type=float, default=3.0)
    s = sub.add_parser("name", help="give a light a friendly name: govee name 192.168.1.50 desk")
    s.add_argument("which"); s.add_argument("name")
    sub.add_parser("on"); sub.add_parser("off"); sub.add_parser("stop")
    sub.add_parser("status", help="ask each LAN light for its state")
    s = sub.add_parser("color", help="purple | warm | #ff8800 | 255,136,0 | 2700k")
    s.add_argument("value")
    s = sub.add_parser("brightness"); s.add_argument("level", type=int)
    s = sub.add_parser("scene", help="apply a scene (see `govee scenes`)")
    s.add_argument("name"); s.add_argument("--minutes", type=float, help="sunrise length")
    s.add_argument("--speed", type=float, help="party/rainbow speed multiplier")
    s.add_argument("--color", help="breathe color")
    sub.add_parser("scenes", help="list scenes and music modes")
    s = sub.add_parser("music", help="sync lights to audio: " + ", ".join(music.MODES))
    s.add_argument("mode", nargs="?", default="pulse", choices=list(music.MODES))
    s.add_argument("--input", help="audio input name/index (see `govee audio-devices`)")
    s.add_argument("--fps", type=float, default=15.0)
    sub.add_parser("audio-devices", help="list audio inputs for music sync")
    sub.add_parser("album-art", help="match lights to the current song's cover art")
    s = sub.add_parser("say", help='natural-ish phrase: govee say "party mode"'); s.add_argument("text", nargs="+")
    s = sub.add_parser("serve", help="HTTP server for Siri Shortcuts")
    s.add_argument("--port", type=int, default=8787); s.add_argument("--host", default="0.0.0.0")
    s = sub.add_parser("config", help="show/update settings")
    s.add_argument("--api-key"); s.add_argument("--scan-ip", action="append")
    s.add_argument("--new-token", action="store_true", help="rotate the Siri server token")
    sub.add_parser("cloud-sync", help="pull device list/names from the Govee cloud API")
    sub.add_parser("mcp", help="run the MCP server (stdio) for Claude")

    args = p.parse_args(argv)
    cfg = config.load()
    ctrl = Controller(cfg)
    L = args.light
    try:
        c = args.cmd
        if c == "discover": return cmd_discover(args, cfg)
        if c == "name": return cmd_name(args, cfg)
        if c == "config": return cmd_config(args, cfg)
        if c == "cloud-sync": return cmd_cloud_sync(args, cfg)
        if c == "status": return cmd_status(args, cfg)
        if c == "on": print(ctrl.power(True, L))
        elif c == "off": print(ctrl.power(False, L))
        elif c == "stop": print("Effects run inside `govee serve`/`govee music`; Ctrl+C those to stop.")
        elif c == "color": print(ctrl.color(args.value, L))
        elif c == "brightness": print(ctrl.brightness(args.level, L))
        elif c == "scenes":
            for k, v in scenes.all_scenes().items():
                print(f"  {k:10} {v}")
            print("music modes:")
            for k, v in music.MODES.items():
                print(f"  {k:10} {v}")
        elif c == "scene":
            opts = {k: v for k, v in (("minutes", args.minutes), ("speed", args.speed), ("color", args.color)) if v}
            msg = ctrl.scene(args.name, L, **opts)
            if ctrl.effects.current:
                return run_effect(ctrl, msg)
            print(msg)
        elif c == "music":
            lights = ctrl.lights(L)
            ctrl.effects.start(f"music:{args.mode}", lambda stop: music.run(
                lights, stop, mode=args.mode, input_device=args.input, fps=args.fps))
            return run_effect(ctrl, f"Music sync '{args.mode}' on {lights.lan_count} light(s)")
        elif c == "audio-devices":
            print("\n".join(music.list_inputs()))
        elif c == "album-art":
            return run_effect(ctrl, ctrl.album_art(L))
        elif c == "say":
            msg = interpret(ctrl, " ".join(args.text))
            if ctrl.effects.current:
                return run_effect(ctrl, msg)
            print(msg)
        elif c == "serve":
            from .server import serve
            serve(args.host, args.port, cfg)
        elif c == "mcp":
            from .mcp_server import main as mcp_main
            mcp_main()
        return 0
    except (RuntimeError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
