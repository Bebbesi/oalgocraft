#!/usr/bin/env python3
"""Minimal RCON client for the local test server: python scripts/rcon.py "cmd1" "cmd2" ...

Prints each command and its reply. Port/password come from _server/server.properties (defaults 25575 / oalgotest).
"""
import os
import socket
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def props():
    out = {"rcon.port": "25575", "rcon.password": "oalgotest"}
    path = os.path.join(ROOT, "_server", "server.properties")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if "=" in line and not line.startswith("#"):
                    k, v = line.strip().split("=", 1)
                    out[k] = v
    return out


class Rcon:
    def __init__(self, host="127.0.0.1"):
        p = props()
        self.sock = socket.create_connection((host, int(p["rcon.port"])), timeout=30)
        self.rid = 0
        try:
            rid = self._send(3, p["rcon.password"])[0]
        except Exception:
            self.close()
            raise
        if rid == -1:
            self.close()
            raise SystemExit("RCON auth failed")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def _packet(self):
        def read(n):
            buf = b""
            while len(buf) < n:
                chunk = self.sock.recv(n - len(buf))
                if not chunk:
                    raise ConnectionError("RCON closed")
                buf += chunk
            return buf
        size = struct.unpack("<i", read(4))[0]
        if size < 10:
            raise ConnectionError(f"RCON invalid packet size: {size}")
        data = read(size)
        rid, _typ = struct.unpack("<ii", data[:8])
        return rid, data[8:-2].decode("utf-8", "replace")

    def _send(self, typ, body):
        self.rid += 1
        payload = struct.pack("<ii", self.rid, typ) + body.encode("utf-8") + b"\0\0"
        self.sock.sendall(struct.pack("<i", len(payload)) + payload)
        return self._packet()

    def cmd(self, command):
        return self._send(2, command)[1]


if __name__ == "__main__":
    with Rcon() as r:
        for c in sys.argv[1:]:
            print(f"> {c}\n{r.cmd(c)}")
