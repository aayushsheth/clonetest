"""A fake Govee light that speaks the LAN protocol on 127.0.0.1, for tests and demos."""

import json
import socket
import threading


class FakeGovee:
    def __init__(self, ip="127.0.0.1", device="AA:BB:CC:DD:EE:FF:00:11", sku="H6159"):
        self.ip, self.device, self.sku = ip, device, sku
        self.received = []
        self.state = {"onOff": 0, "brightness": 50, "color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": 0}
        self._stop = threading.Event()
        self._socks = []
        for port in (4001, 4003):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((ip, port))
            s.settimeout(0.1)
            self._socks.append(s)
        self._threads = [threading.Thread(target=self._loop, args=(s,), daemon=True) for s in self._socks]

    def __enter__(self):
        for t in self._threads:
            t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        for t in self._threads:
            t.join()
        for s in self._socks:
            s.close()

    def _reply(self, msg):
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        out.sendto(json.dumps({"msg": msg}).encode(), ("127.0.0.1", 4002))
        out.close()

    def _loop(self, sock):
        while not self._stop.is_set():
            try:
                data, _ = sock.recvfrom(4096)
            except socket.timeout:
                continue
            msg = json.loads(data)["msg"]
            self.received.append(msg)
            cmd, d = msg["cmd"], msg["data"]
            if cmd == "scan":
                self._reply({"cmd": "scan", "data": {"ip": self.ip, "device": self.device, "sku": self.sku}})
            elif cmd == "turn":
                self.state["onOff"] = d["value"]
            elif cmd == "brightness":
                self.state["brightness"] = d["value"]
            elif cmd == "colorwc":
                self.state["color"], self.state["colorTemInKelvin"] = d["color"], d["colorTemInKelvin"]
            elif cmd == "devStatus":
                self._reply({"cmd": "devStatus", "data": dict(self.state)})
