#!/usr/bin/env python3
"""Save a PNG of the Minecraft test client window only (Win32 PrintWindow): python scripts/grab_window.py out.png"""
import ctypes, sys, struct, zlib
from ctypes import wintypes
u, g = ctypes.windll.user32, ctypes.windll.gdi32
u.SetProcessDPIAware()
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from mcwindow import find_window
found = [find_window()]   # only the window of the client launch_client.py started
h = found[0][0]
r = wintypes.RECT(); u.GetClientRect(h, ctypes.byref(r)); w, hh = r.right, r.bottom
if w <= 0 or hh <= 0:
    sys.exit(f"window {found[0][1]!r} has invalid size {w}x{hh} (minimized?)")
dc = u.GetDC(h)
mdc = g.CreateCompatibleDC(dc)
bmp = g.CreateCompatibleBitmap(dc, w, hh)
old = g.SelectObject(mdc, bmp)
try:
    u.PrintWindow(h, mdc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("a", wintypes.LONG), ("b", wintypes.LONG), ("c", wintypes.DWORD), ("d", wintypes.DWORD)]
    bi = BIH(ctypes.sizeof(BIH), w, -hh, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * hh * 4)
    g.GetDIBits(mdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
finally:
    g.SelectObject(mdc, old)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(h, dc)
px = buf.raw
rgb = bytearray(w * hh * 3)
rgb[0::3] = px[2::4]; rgb[1::3] = px[1::4]; rgb[2::3] = px[0::4]
raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(hh))
def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
open(sys.argv[1], "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, hh, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
print(found[0][1], w, hh, "->", sys.argv[1])
