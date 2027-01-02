#!/usr/bin/env python3
"""Generate crisp, celestial/alchemical-astrolabe PNG icons & tier frames for the Wave 10 Skill Tree.

Usage:
  py -3 scripts/gen_skill_icons.py                       # write all 96 PNGs to kubejs/assets/oalgocraft/textures/gui/skills/
  py -3 scripts/gen_skill_icons.py --verify              # verify every PNG on disk (RGBA, non-empty, <1 MiB) + tree refs
  py -3 scripts/gen_skill_icons.py --contact-sheet PATH  # write visual contact sheet for inspection (e.g. outside repo)

All textures are rendered deterministically via 8x supersampled vector/SDF layers with premultiplied-alpha
Lanczos downsampling, obsidian-indigo contrast outlines, and branch-matched celestial palettes.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
import zlib
from pathlib import Path
from typing import Callable, Iterable, Sequence

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    HAS_PIL_NUMPY = True
except ImportError:  # pragma: no cover - stdlib fallback for --verify --no-write
    np = None  # type: ignore[assignment]
    Image = ImageDraw = ImageFilter = None  # type: ignore[assignment]
    HAS_PIL_NUMPY = False

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "kubejs" / "assets" / "oalgocraft" / "textures" / "gui" / "skills"
CLASSES_DIR = ROOT / "config" / "puffish_skills" / "categories" / "classes"

# ---------------------------------------------------------------------------
# Canonical Branch Colors (synchronized with w10_tree_arch.md §1.2)
# ---------------------------------------------------------------------------
BRANCH_COLORS: dict[str, tuple[str, str]] = {
    "vanguard":  ("#E85D5D", "#5C1C1C"),
    "sentinel":  ("#5DA9E9", "#1A3D5E"),
    "alchemist": ("#4CD495", "#145238"),
    "ranger":    ("#F2B138", "#5E400E"),
    "arcanist":  ("#A77BF3", "#3A2263"),
    "engineer":  ("#E08E45", "#5E3514"),
    "miner":     ("#D4C36A", "#544B1F"),
    "explorer":  ("#F07C9C", "#5E2438"),
    "artisan":   ("#48C9B0", "#164F45"),
    "scholar":   ("#6ECBF5", "#1B4A63"),
}

BRIDGE_PAIRS: list[tuple[str, str]] = [
    ("vanguard", "engineer"),
    ("engineer", "miner"),
    ("miner", "explorer"),
    ("explorer", "artisan"),
    ("artisan", "scholar"),
    ("scholar", "arcanist"),
    ("arcanist", "ranger"),
    ("ranger", "alchemist"),
    ("alchemist", "sentinel"),
    ("sentinel", "vanguard"),
]

TIERS = ("nexus", "minor", "notable", "bridge", "keystone")
FRAME_STATES = ("", "_locked", "_available", "_affordable", "_unlocked")

# Common celestial / metallic tones
OBSIDIAN = "#080B16"
STARLIGHT = "#E8F0FF"
NEXUS_GOLD = "#FFE8A3"
WARM_GOLD = "#F2C45A"
DEEP_GOLD = "#9A6818"
SILVER_HI = "#F0F5FF"
SILVER_MID = "#B4C4DE"
SILVER_LO = "#556684"
WOOD_HI = "#C9935B"
WOOD_LO = "#5E3A1E"


# ---------------------------------------------------------------------------
# Color & Geometry Helpers
# ---------------------------------------------------------------------------
def hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def rgb_tuple(c: tuple[float, float, float]) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(round(c[0] * 255.0)))),
        max(0, min(255, int(round(c[1] * 255.0)))),
        max(0, min(255, int(round(c[2] * 255.0)))),
    )


def mix(c1: tuple[float, float, float], c2: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (c1[0] * (1.0 - t) + c2[0] * t, c1[1] * (1.0 - t) + c2[1] * t, c1[2] * (1.0 - t) + c2[2] * t)


def lighten(c: str | tuple[float, float, float], t: float, toward: str = "#FFF9EC") -> tuple[float, float, float]:
    base = hex_rgb(c) if isinstance(c, str) else c
    return mix(base, hex_rgb(toward), t)


def darken(c: str | tuple[float, float, float], t: float, toward: str = "#0B0E1D") -> tuple[float, float, float]:
    base = hex_rgb(c) if isinstance(c, str) else c
    return mix(base, hex_rgb(toward), t)


def pal(branch: str) -> dict[str, tuple[float, float, float]]:
    acc_hex, neb_hex = BRANCH_COLORS[branch]
    acc = hex_rgb(acc_hex)
    neb = hex_rgb(neb_hex)
    return {
        "base": acc,
        "peak": lighten(acc, 0.72),
        "hi": lighten(acc, 0.40),
        "mid": acc,
        "lo": mix(acc, neb, 0.58),
        "deep": darken(neb, 0.45),
        "neb": neb,
        "halo": lighten(acc, 0.25),
    }


def polar(cx: float, cy: float, r: float, deg: float) -> tuple[float, float]:
    rad = math.radians(deg)
    return (cx + r * math.cos(rad), cy + r * math.sin(rad))


def rot_pts(pts: Sequence[tuple[float, float]], deg: float, cx: float = 16.0, cy: float = 16.0) -> list[tuple[float, float]]:
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    out = []
    for x, y in pts:
        dx, dy = x - cx, y - cy
        out.append((cx + dx * c - dy * s, cy + dx * s + dy * c))
    return out


def star_pts(cx: float, cy: float, r_out: float, r_in: float, n: int, start_deg: float = -90.0) -> list[tuple[float, float]]:
    pts = []
    step = 180.0 / n
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        pts.append(polar(cx, cy, r, start_deg + i * step))
    return pts


def reg_poly(cx: float, cy: float, r: float, n: int, start_deg: float = -90.0) -> list[tuple[float, float]]:
    step = 360.0 / n
    return [polar(cx, cy, r, start_deg + i * step) for i in range(n)]


def quad_bezier(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], steps: int = 20) -> list[tuple[float, float]]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        out.append((x, y))
    return out


def cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 24,
) -> list[tuple[float, float]]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
        out.append((x, y))
    return out


def arc_pts(cx: float, cy: float, rx: float, ry: float, a0: float, a1: float, steps: int = 24) -> list[tuple[float, float]]:
    out = []
    for i in range(steps + 1):
        deg = a0 + (a1 - a0) * (i / steps)
        rad = math.radians(deg)
        out.append((cx + rx * math.cos(rad), cy + ry * math.sin(rad)))
    return out


def thick_ribbon(
    pts: Sequence[tuple[float, float]],
    w0: float,
    w1: float | None = None,
    widths: Sequence[float] | None = None,
) -> list[tuple[float, float]]:
    """Build a closed smooth tapered polygon ribbon along a polyline."""
    n = len(pts)
    if n < 2:
        return list(pts)
    w_end = w0 if w1 is None else w1
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        if i == 0:
            tx, ty = pts[1][0] - x, pts[1][1] - y
        elif i == n - 1:
            tx, ty = x - pts[-2][0], y - pts[-2][1]
        else:
            tx, ty = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        mag = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / mag, tx / mag
        w = widths[i] if widths is not None else (w0 + (w_end - w0) * (i / (n - 1)))
        hw = w * 0.5
        left.append((x + nx * hw, y + ny * hw))
        right.append((x - nx * hw, y - ny * hw))
    return left + list(reversed(right))


# ---------------------------------------------------------------------------
# Premultiplied-Alpha Downsampler & Supersampled Icon Canvas
# ---------------------------------------------------------------------------
def _downsample_premul(rgba_f32: np.ndarray, target_size: int) -> Image.Image:
    """Downsample float32 [H, W, 4] in [0,1] cleanly via premultiplied-alpha Lanczos."""
    a = np.clip(rgba_f32[:, :, 3:4], 0.0, 1.0)
    rgb_premul = np.clip(rgba_f32[:, :, :3], 0.0, 1.0) * a
    premul = np.concatenate([rgb_premul, a], axis=2)
    u8 = np.clip(np.round(premul * 255.0), 0, 255).astype(np.uint8)
    # PIL RGBa mode represents premultiplied RGBA natively
    img_pre = Image.fromarray(u8, mode="RGBa")
    small_pre = img_pre.resize((target_size, target_size), Image.Resampling.LANCZOS)
    return small_pre.convert("RGBA")


def _alpha_over(dst: np.ndarray, src: np.ndarray) -> np.ndarray:
    """Porter-Duff src-over-dst on straight float32 RGBA arrays."""
    sa = src[:, :, 3:4]
    da = dst[:, :, 3:4]
    out_a = sa + da * (1.0 - sa)
    safe_a = np.where(out_a > 1e-6, out_a, 1.0)
    out_rgb = (src[:, :, :3] * sa + dst[:, :, :3] * da * (1.0 - sa)) / safe_a
    out_rgb = np.where(out_a > 1e-6, out_rgb, 0.0)
    return np.concatenate([np.clip(out_rgb, 0.0, 1.0), np.clip(out_a, 0.0, 1.0)], axis=2)


def _norm_color(c: str | tuple[float, float, float]) -> tuple[float, float, float]:
    return hex_rgb(c) if isinstance(c, str) else c


class IconCanvas:
    """8x supersampled 32x32 icon painter with bevel shading, metallic ramps, and celestial glow."""

    def __init__(self, size: int = 32, ss: int = 8) -> None:
        self.size = size
        self.ss = ss
        self.dim = size * ss
        self.buf = np.zeros((self.dim, self.dim, 4), dtype=np.float32)
        ys, xs = np.mgrid[0:self.dim, 0:self.dim].astype(np.float32)
        self.ux = (xs + 0.5) / self.ss  # 0..size
        self.uy = (ys + 0.5) / self.ss  # 0..size
        # Diagonal light gradient in [0..1] from top-left (1) to bottom-right (0)
        self.light_field = np.clip(1.0 - (self.ux * 0.55 + self.uy * 0.45) / float(size), 0.0, 1.0)

    def _scaled(self, pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
        s = self.ss
        return [(x * s, y * s) for x, y in pts]

    def _mask_from_draw(self, fn: Callable[[ImageDraw.ImageDraw], None]) -> np.ndarray:
        m = Image.new("L", (self.dim, self.dim), 0)
        d = ImageDraw.Draw(m)
        fn(d)
        return np.asarray(m, dtype=np.float32) / 255.0

    def _composite_shaded(
        self,
        mask: np.ndarray,
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.75,
        stroke_color: str | tuple[float, float, float] | None = None,
        stroke_w: float = 0.0,
        grad_angle: float | None = None,
    ) -> None:
        c_mid = _norm_color(fill)
        c_hi = _norm_color(hi) if hi is not None else lighten(c_mid, 0.42)
        c_lo = _norm_color(lo) if lo is not None else darken(c_mid, 0.45)

        if grad_angle is not None:
            rad = math.radians(grad_angle)
            gx, gy = math.cos(rad), math.sin(rad)
            g = ((self.ux - self.size * 0.5) * gx + (self.uy - self.size * 0.5) * gy) / (self.size * 0.72) + 0.5
            lf = np.clip(g, 0.0, 1.0)
        else:
            lf = self.light_field

        if bevel > 0.0:
            # Compute smooth surface normal approximation from blurred mask for crisp top-left bevel
            m_img = Image.fromarray(np.clip(mask * 255.0, 0, 255).astype(np.uint8), mode="L")
            blur = np.asarray(m_img.filter(ImageFilter.GaussianBlur(radius=self.ss * 0.9)), dtype=np.float32) / 255.0
            gy_arr, gx_arr = np.gradient(blur)
            # Light from top-left (-0.7, -0.7): positive dot where height rises toward bottom-right
            bev = np.clip((gx_arr * 0.72 + gy_arr * 0.72) * (self.ss * 3.8), -1.0, 1.0) * bevel
            shade = np.clip(lf * 0.70 + 0.15 + bev * 0.48, 0.0, 1.0)
        else:
            shade = lf

        # 3-stop jewel ramp: lo -> mid -> hi
        rgb = np.zeros((self.dim, self.dim, 3), dtype=np.float32)
        upper = np.clip((shade - 0.5) * 2.0, 0.0, 1.0)
        lower = np.clip(shade * 2.0, 0.0, 1.0)
        for ch in range(3):
            low_part = c_lo[ch] * (1.0 - lower) + c_mid[ch] * lower
            hi_part = c_mid[ch] * (1.0 - upper) + c_hi[ch] * upper
            rgb[:, :, ch] = np.where(shade < 0.5, low_part, hi_part)

        layer = np.zeros((self.dim, self.dim, 4), dtype=np.float32)
        layer[:, :, :3] = rgb
        layer[:, :, 3] = np.clip(mask * alpha, 0.0, 1.0)
        self.buf = _alpha_over(self.buf, layer)

        if stroke_color is not None and stroke_w > 0.0:
            # Draw crisp interior/edge rim line
            rad_px = max(1, int(round(stroke_w * self.ss * 0.5)))
            m_u8 = np.clip(mask * 255.0, 0, 255).astype(np.uint8)
            im = Image.fromarray(m_u8, mode="L")
            eroded = np.asarray(im.filter(ImageFilter.MinFilter(size=rad_px * 2 + 1)), dtype=np.float32) / 255.0
            rim = np.clip(mask - eroded, 0.0, 1.0)
            sc = _norm_color(stroke_color)
            sl = np.zeros((self.dim, self.dim, 4), dtype=np.float32)
            sl[:, :, 0], sl[:, :, 1], sl[:, :, 2] = sc
            sl[:, :, 3] = rim * alpha
            self.buf = _alpha_over(self.buf, sl)

    def poly(
        self,
        pts: Sequence[tuple[float, float]],
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.75,
        stroke_color: str | tuple[float, float, float] | None = None,
        stroke_w: float = 0.0,
        grad_angle: float | None = None,
    ) -> None:
        spts = self._scaled(pts)
        mask = self._mask_from_draw(lambda d: d.polygon(spts, fill=255))
        self._composite_shaded(mask, fill, hi, lo, alpha, bevel, stroke_color, stroke_w, grad_angle)

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.75,
        stroke_color: str | tuple[float, float, float] | None = None,
        stroke_w: float = 0.0,
    ) -> None:
        dist = np.hypot(self.ux - cx, self.uy - cy)
        aa = 1.0 / self.ss
        mask = np.clip((r + aa * 0.5 - dist) / aa, 0.0, 1.0)
        self._composite_shaded(mask, fill, hi, lo, alpha, bevel, stroke_color, stroke_w)

    def ellipse(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.75,
        angle: float = 0.0,
        stroke_color: str | tuple[float, float, float] | None = None,
        stroke_w: float = 0.0,
    ) -> None:
        dx = self.ux - cx
        dy = self.uy - cy
        if angle != 0.0:
            rad = math.radians(-angle)
            c, s = math.cos(rad), math.sin(rad)
            dx, dy = dx * c - dy * s, dx * s + dy * c
        d = np.hypot(dx / max(rx, 1e-4), dy / max(ry, 1e-4))
        aa = (1.0 / self.ss) / max(min(rx, ry), 0.5)
        mask = np.clip((1.0 + aa * 0.5 - d) / aa, 0.0, 1.0)
        self._composite_shaded(mask, fill, hi, lo, alpha, bevel, stroke_color, stroke_w)

    def ring(
        self,
        cx: float,
        cy: float,
        r_out: float,
        r_in: float,
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.7,
    ) -> None:
        dist = np.hypot(self.ux - cx, self.uy - cy)
        aa = 1.0 / self.ss
        m_out = np.clip((r_out + aa * 0.5 - dist) / aa, 0.0, 1.0)
        m_in = np.clip((dist - (r_in - aa * 0.5)) / aa, 0.0, 1.0)
        mask = m_out * m_in
        self._composite_shaded(mask, fill, hi, lo, alpha, bevel)

    def ellipse_ring(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        thick: float,
        angle: float,
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.55,
    ) -> None:
        dx = self.ux - cx
        dy = self.uy - cy
        rad = math.radians(-angle)
        c, s = math.cos(rad), math.sin(rad)
        lx, ly = dx * c - dy * s, dx * s + dy * c
        # Approximate Euclidean distance to ellipse boundary
        d_out = np.hypot(lx / max(rx + thick * 0.5, 0.2), ly / max(ry + thick * 0.5, 0.2))
        d_in = np.hypot(lx / max(rx - thick * 0.5, 0.1), ly / max(ry - thick * 0.5, 0.1))
        aa = (1.0 / self.ss) / max(min(rx, ry), 0.5)
        mask = np.clip((1.0 - d_out) / aa + 0.5, 0.0, 1.0) * np.clip((d_in - 1.0) / aa + 0.5, 0.0, 1.0)
        self._composite_shaded(mask, fill, hi, lo, alpha, bevel)

    def line(
        self,
        pts: Sequence[tuple[float, float]],
        width: float,
        fill: str | tuple[float, float, float],
        hi: str | tuple[float, float, float] | None = None,
        lo: str | tuple[float, float, float] | None = None,
        alpha: float = 1.0,
        bevel: float = 0.55,
        round_caps: bool = True,
    ) -> None:
        s = self.ss
        w = max(1, int(round(width * s)))
        spts = self._scaled(pts)
        r = width * s * 0.5

        def _draw(d: ImageDraw.ImageDraw) -> None:
            d.line(spts, fill=255, width=w, joint="curve")
            if round_caps:
                for px, py in (spts[0], spts[-1]):
                    d.ellipse((px - r, py - r, px + r, py + r), fill=255)
            for px, py in spts[1:-1]:
                d.ellipse((px - r * 0.96, py - r * 0.96, px + r * 0.96, py + r * 0.96), fill=255)

        mask = self._mask_from_draw(_draw)
        self._composite_shaded(mask, fill, hi, lo, alpha, bevel)

    def glow(self, cx: float, cy: float, r: float, color: str | tuple[float, float, float], alpha: float = 0.50) -> None:
        dist = np.hypot(self.ux - cx, self.uy - cy)
        g = np.clip(1.0 - dist / max(r, 1e-4), 0.0, 1.0) ** 2.1
        c = _norm_color(color)
        layer = np.zeros((self.dim, self.dim, 4), dtype=np.float32)
        layer[:, :, 0], layer[:, :, 1], layer[:, :, 2] = c
        layer[:, :, 3] = g * alpha
        self.buf = _alpha_over(self.buf, layer)

    def sparkle(self, cx: float, cy: float, r: float, color: str | tuple[float, float, float] = "#FFFDF0", alpha: float = 0.95) -> None:
        pts = star_pts(cx, cy, r, r * 0.24, 4, -90.0)
        self.poly(pts, color, hi="#FFFFFF", lo=color, alpha=alpha, bevel=0.0)
        self.glow(cx, cy, r * 0.85, color, alpha=alpha * 0.45)

    def cut_circle(self, cx: float, cy: float, r: float) -> None:
        dist = np.hypot(self.ux - cx, self.uy - cy)
        aa = 1.0 / self.ss
        keep = np.clip((dist - (r - aa * 0.5)) / aa, 0.0, 1.0)
        self.buf[:, :, 3] *= keep

    def cut_poly(self, pts: Sequence[tuple[float, float]]) -> None:
        spts = self._scaled(pts)
        mask = self._mask_from_draw(lambda d: d.polygon(spts, fill=255))
        self.buf[:, :, 3] *= (1.0 - mask)

    def finish(
        self,
        outline_color: str | tuple[float, float, float] = OBSIDIAN,
        outline_px: float = 1.05,
        halo_color: str | tuple[float, float, float] | None = None,
        halo_px: float = 2.0,
        halo_alpha: float = 0.28,
    ) -> Image.Image:
        """Apply crisp obsidian-indigo outline + subtle celestial rim halo behind artwork, then downsample."""
        alpha_img = Image.fromarray(np.clip(self.buf[:, :, 3] * 255.0, 0, 255).astype(np.uint8), mode="L")
        base = np.zeros_like(self.buf)

        if halo_color is not None and halo_px > 0.0 and halo_alpha > 0.0:
            hc = _norm_color(halo_color)
            h_blur = np.asarray(
                alpha_img.filter(ImageFilter.GaussianBlur(radius=halo_px * self.ss * 0.72)),
                dtype=np.float32,
            ) / 255.0
            halo_layer = np.zeros_like(self.buf)
            halo_layer[:, :, 0], halo_layer[:, :, 1], halo_layer[:, :, 2] = hc
            halo_layer[:, :, 3] = np.clip(h_blur * 1.45, 0.0, 1.0) * halo_alpha
            base = _alpha_over(base, halo_layer)

        if outline_px > 0.0:
            oc = _norm_color(outline_color)
            # Smooth morphological dilation via blur + crisp threshold ramp
            rad_px = outline_px * self.ss
            blur_o = np.asarray(alpha_img.filter(ImageFilter.GaussianBlur(radius=rad_px * 0.52)), dtype=np.float32) / 255.0
            # Threshold tuned so outline width tracks outline_px cleanly with smooth anti-aliased edge
            o_mask = np.clip((blur_o - 0.09) / 0.18, 0.0, 1.0)
            o_layer = np.zeros_like(self.buf)
            o_layer[:, :, 0], o_layer[:, :, 1], o_layer[:, :, 2] = oc
            o_layer[:, :, 3] = o_mask * 0.96
            base = _alpha_over(base, o_layer)

        combined = _alpha_over(base, self.buf)
        return _downsample_premul(combined, self.size)


# ---------------------------------------------------------------------------
# 1. Tier Frame Generator (5 Tiers x 5 States = 25 PNGs, 48x48 RGBA)
# ---------------------------------------------------------------------------
FRAME_PALETTES: dict[str, dict[str, tuple[float, float, float] | float]] = {
    "": {  # Neutral silver-white tint mask for Wave 11 multiplicative tinting
        "core_c": hex_rgb("#262D42"),
        "core_e": hex_rgb("#161B2B"),
        "core_a": 0.90,
        "rim_peak": hex_rgb("#FFFFFF"),
        "rim_hi": hex_rgb("#EEF2FA"),
        "rim_mid": hex_rgb("#C4CCE0"),
        "rim_lo": hex_rgb("#7A849E"),
        "groove": hex_rgb("#3C445C"),
        "pip": hex_rgb("#FFFFFF"),
        "aura": hex_rgb("#DDE6FF"),
        "aura_a": 0.22,
        "bloom": hex_rgb("#A8B8E0"),
        "bloom_a": 0.12,
    },
    "_locked": {
        "core_c": hex_rgb("#0D1222"),
        "core_e": hex_rgb("#070A14"),
        "core_a": 0.94,
        "rim_peak": hex_rgb("#68799C"),
        "rim_hi": hex_rgb("#516080"),
        "rim_mid": hex_rgb("#37435C"),
        "rim_lo": hex_rgb("#1E2638"),
        "groove": hex_rgb("#111624"),
        "pip": hex_rgb("#5C6C8C"),
        "aura": hex_rgb("#25304D"),
        "aura_a": 0.10,
        "bloom": hex_rgb("#1E2944"),
        "bloom_a": 0.05,
    },
    "_available": {
        "core_c": hex_rgb("#121D36"),
        "core_e": hex_rgb("#090E1C"),
        "core_a": 0.95,
        "rim_peak": hex_rgb("#E8F3FF"),
        "rim_hi": hex_rgb("#B6D4FA"),
        "rim_mid": hex_rgb("#7A9FD1"),
        "rim_lo": hex_rgb("#3B5580"),
        "groove": hex_rgb("#182540"),
        "pip": hex_rgb("#D8ECFF"),
        "aura": hex_rgb("#70A8F0"),
        "aura_a": 0.26,
        "bloom": hex_rgb("#4878C0"),
        "bloom_a": 0.16,
    },
    "_affordable": {
        "core_c": hex_rgb("#1A1F3A"),
        "core_e": hex_rgb("#0B0E1D"),
        "core_a": 0.96,
        "rim_peak": hex_rgb("#FFF9D6"),
        "rim_hi": hex_rgb("#FFE58F"),
        "rim_mid": hex_rgb("#EAB642"),
        "rim_lo": hex_rgb("#966314"),
        "groove": hex_rgb("#422A08"),
        "pip": hex_rgb("#FFF6C4"),
        "aura": hex_rgb("#FFCF5C"),
        "aura_a": 0.42,
        "bloom": hex_rgb("#E8A838"),
        "bloom_a": 0.20,
    },
    "_unlocked": {
        "core_c": hex_rgb("#193056"),
        "core_e": hex_rgb("#0B1428"),
        "core_a": 0.96,
        "rim_peak": hex_rgb("#FFFFFF"),
        "rim_hi": hex_rgb("#FFF0AA"),
        "rim_mid": hex_rgb("#8CE0FF"),
        "rim_lo": hex_rgb("#4D88C4"),
        "groove": hex_rgb("#24446E"),
        "pip": hex_rgb("#FFFFFF"),
        "aura": hex_rgb("#9EE8FF"),
        "aura_a": 0.50,
        "bloom": hex_rgb("#7BD4FF"),
        "bloom_a": 0.34,
    },
}


def _sdf_reg_polygon(x: np.ndarray, y: np.ndarray, n: int, r_inradius: float, rot_deg: float = 0.0) -> np.ndarray:
    """Exact signed distance to a regular n-gon with apothem r_inradius (negative inside)."""
    rad0 = math.radians(rot_deg)
    c0, s0 = math.cos(-rad0), math.sin(-rad0)
    rx = x * c0 - y * s0
    ry = x * s0 + y * c0
    ang = np.arctan2(ry, rx)
    sector = 2.0 * math.pi / n
    a = ((ang + sector * 0.5) % sector) - sector * 0.5
    r = np.hypot(rx, ry)
    # Distance to the flat edge at x = r_inradius
    px = r * np.cos(a)
    py = np.abs(r * np.sin(a))
    half_side = r_inradius * math.tan(sector * 0.5)
    dx = px - r_inradius
    dy = np.maximum(py - half_side, 0.0)
    return np.where(dx > 0.0, np.hypot(dx, dy), np.maximum(dx, py - half_side))


def _sdf_star_crown(
    x: np.ndarray,
    y: np.ndarray,
    r_base: float,
    r_major: float,
    r_minor: float,
) -> np.ndarray:
    """Sharp sculpted 8-point celestial star-crown SDF (4 cardinal lances + 4 diagonal rays)."""
    ang = np.arctan2(y, x)
    r = np.hypot(x, y)
    # Crisp pointed lances at cardinals (0, 90, 180, 270) and secondary star points at 45, 135, 225, 315
    c4_card = np.maximum(0.0, np.cos(4.0 * ang)) ** 2.1
    c4_diag = np.maximum(0.0, -np.cos(4.0 * ang)) ** 2.3
    target_r = r_base + (r_major - r_base) * c4_card + (r_minor - r_base) * c4_diag
    return (r - target_r) * 0.85


def _sdf_diamond_crest(x: np.ndarray, y: np.ndarray, r_tip: float, bulge: float = 0.22) -> np.ndarray:
    """Sculpted astrolabe diamond/rhombus crest with gentle convex sides & cardinal tips."""
    ax = np.abs(x)
    ay = np.abs(y)
    # Blend L1 diamond with mild L2 roundness so icons fit comfortably inside while silhouette reads as crisp rhombus
    p = 1.18
    d_rhomb = ((ax ** p + ay ** p) ** (1.0 / p))
    # Subtle concave-flared cardinal tips
    ang = np.arctan2(y, x)
    tip_flare = (np.maximum(0.0, np.cos(4.0 * ang)) ** 6.0) * (r_tip * 0.08)
    return (d_rhomb - (r_tip * (1.0 - bulge * 0.15) + tip_flare)) * 0.82


def _sdf_segment(x: np.ndarray, y: np.ndarray, x1: float, y1: float, x2: float, y2: float) -> np.ndarray:
    vx, vy = x2 - x1, y2 - y1
    wx, wy = x - x1, y - y1
    l2 = vx * vx + vy * vy
    t = np.clip((wx * vx + wy * vy) / max(l2, 1e-6), 0.0, 1.0)
    return np.hypot(wx - t * vx, wy - t * vy)


def make_frame(tier: str, state: str) -> Image.Image:
    """Render one 48x48 RGBA tier frame in a specific state using 8x SSAA SDFs."""
    size = 48
    ss = 8
    dim = size * ss
    ys, xs = np.mgrid[0:dim, 0:dim].astype(np.float32)
    # Centered coordinates in [-24, +24]
    cx = (xs + 0.5) / ss - 24.0
    cy = (ys + 0.5) / ss - 24.0
    r = np.hypot(cx, cy)
    ang = np.arctan2(cy, cx)
    aa = 1.0 / ss

    p = FRAME_PALETTES[state]

    # Build tier-specific outer SDF, inner cavity SDF, decorative grooves, and star pips
    pip_coords: list[tuple[float, float, float]] = []  # (x, y, radius)
    tick_mask = np.zeros((dim, dim), dtype=np.float32)
    groove_sdf: np.ndarray

    if tier == "minor":
        # Circular star-ring with 4 cardinal micro-lugs
        d_circle = r - 19.8
        d_lugs = np.minimum(
            _sdf_segment(np.abs(cx), np.abs(cy), 18.0, 0.0, 21.1, 0.0) - 1.15,
            _sdf_segment(np.abs(cx), np.abs(cy), 0.0, 18.0, 0.0, 21.1) - 1.15,
        )
        outer_sdf = np.minimum(d_circle, d_lugs)
        inner_sdf = r - 15.2
        groove_sdf = np.abs(r - 17.5) - 0.36
        for deg in (0, 90, 180, 270):
            px, py = polar(0.0, 0.0, 20.1, deg)
            pip_coords.append((px, py, 0.85))
    elif tier == "notable":
        # Crisp octagonal astrolabe bezel with stepped inner rim and 4 diagonal star studs
        outer_sdf = _sdf_reg_polygon(cx, cy, 8, 20.5, rot_deg=0.0)
        # Add subtle cardinal notches protruding slightly
        d_card = np.minimum(
            _sdf_segment(np.abs(cx), np.abs(cy), 19.0, 0.0, 21.9, 0.0) - 1.35,
            _sdf_segment(np.abs(cx), np.abs(cy), 0.0, 19.0, 0.0, 21.9) - 1.35,
        )
        outer_sdf = np.minimum(outer_sdf, d_card)
        inner_sdf = _sdf_reg_polygon(cx, cy, 8, 15.5, rot_deg=0.0)
        groove_sdf = np.abs(_sdf_reg_polygon(cx, cy, 8, 17.9, rot_deg=0.0)) - 0.40
        for deg in (45, 135, 225, 315):
            px, py = polar(0.0, 0.0, 19.6, deg)
            pip_coords.append((px, py, 1.05))
        for deg in (0, 90, 180, 270):
            px, py = polar(0.0, 0.0, 21.0, deg)
            pip_coords.append((px, py, 0.80))
    elif tier == "bridge":
        # Rotated diamond/rhombus crest with sculpted cardinal finials
        outer_sdf = _sdf_diamond_crest(cx, cy, 22.8, bulge=0.18)
        inner_sdf = _sdf_diamond_crest(cx, cy, 17.6, bulge=0.12)
        groove_sdf = np.abs(_sdf_diamond_crest(cx, cy, 20.1, bulge=0.15)) - 0.42
        for deg in (0, 90, 180, 270):
            px, py = polar(0.0, 0.0, 20.6, deg)
            pip_coords.append((px, py, 1.15))
        for deg in (45, 135, 225, 315):
            px, py = polar(0.0, 0.0, 14.8, deg)
            pip_coords.append((px, py, 0.72))
    elif tier == "keystone":
        # Ornate 8-point royal star crown: unmistakable scalloped star silhouette over octagonal bezel
        d_crown = _sdf_star_crown(cx, cy, r_base=17.6, r_major=23.5, r_minor=21.8)
        d_oct = _sdf_reg_polygon(cx, cy, 8, 18.6, rot_deg=0.0)
        outer_sdf = np.minimum(d_crown, d_oct)
        inner_sdf = _sdf_reg_polygon(cx, cy, 8, 14.6, rot_deg=0.0)
        groove_sdf = np.abs(r - 16.8) - 0.48
        for deg in (0, 90, 180, 270):
            px, py = polar(0.0, 0.0, 21.4, deg)
            pip_coords.append((px, py, 1.25))
        for deg in (45, 135, 225, 315):
            px, py = polar(0.0, 0.0, 20.0, deg)
            pip_coords.append((px, py, 0.95))
    else:  # nexus
        # Grand circular double-ring astrolabe compass with deep starry dial channel, 10 branch ticks & 4 compass lances
        d_outer_ring = r - 21.4
        d_lances = np.minimum(
            _sdf_segment(np.abs(cx), np.abs(cy), 18.5, 0.0, 23.4, 0.0) - np.clip(1.65 - (np.abs(cx) - 18.5) * 0.25, 0.35, 1.65),
            _sdf_segment(np.abs(cx), np.abs(cy), 0.0, 18.5, 0.0, 23.4) - np.clip(1.65 - (np.abs(cy) - 18.5) * 0.25, 0.35, 1.65),
        )
        outer_sdf = np.minimum(d_outer_ring, d_lances)
        inner_sdf = r - 14.3
        # Distinct wide dark celestial dial channel between inner ring (14.3..16.5) and outer ring (19.2..21.4)
        groove_sdf = np.abs(r - 17.85) - 1.32
        # 10 gleaming branch radial ticks at exact multiples of 36 deg!
        for k in range(10):
            deg = k * 36.0
            x1, y1 = polar(0.0, 0.0, 16.4, deg)
            x2, y2 = polar(0.0, 0.0, 19.3, deg)
            seg = _sdf_segment(cx, cy, x1, y1, x2, y2) - 0.45
            tick_mask = np.maximum(tick_mask, np.clip((aa * 0.5 - seg) / aa, 0.0, 1.0))
        for deg in (0, 90, 180, 270):
            px, py = polar(0.0, 0.0, 21.8, deg)
            pip_coords.append((px, py, 1.15))

    # Masks
    outer_mask = np.clip((aa * 0.5 - outer_sdf) / aa, 0.0, 1.0)
    inner_mask = np.clip((aa * 0.5 - inner_sdf) / aa, 0.0, 1.0)
    bezel_mask = np.clip(outer_mask * (1.0 - inner_mask), 0.0, 1.0)
    groove_mask = np.clip((aa * 0.5 - groove_sdf) / aa, 0.0, 1.0) * bezel_mask

    buf = np.zeros((dim, dim, 4), dtype=np.float32)

    # 1. Soft outer celestial aura
    aura_a = float(p["aura_a"])
    if aura_a > 0.0:
        aura_w = 2.6 if tier in ("keystone", "nexus") else 2.2
        aura_f = np.clip(1.0 - np.maximum(outer_sdf, 0.0) / aura_w, 0.0, 1.0) ** 2.2
        aura_l = np.zeros_like(buf)
        aura_l[:, :, :3] = p["aura"]  # type: ignore[assignment]
        aura_l[:, :, 3] = aura_f * aura_a
        buf = _alpha_over(buf, aura_l)

    # 2. Crisp dark obsidian-indigo outer keyline (0.9px outside frame silhouette)
    out_line = np.clip((0.95 - outer_sdf) / (aa * 1.4), 0.0, 1.0)
    ol_l = np.zeros_like(buf)
    ol_l[:, :, :3] = hex_rgb(OBSIDIAN)
    ol_l[:, :, 3] = out_line * 0.96
    buf = _alpha_over(buf, ol_l)

    # 3. Deep obsidian-indigo inner glass cavity with subtle radial depth + starlight bloom
    core_t = np.clip(r / 16.5, 0.0, 1.0)
    core_l = np.zeros_like(buf)
    cc = p["core_c"]  # type: ignore[index]
    ce = p["core_e"]  # type: ignore[index]
    bl = p["bloom"]  # type: ignore[index]
    bl_a = float(p["bloom_a"])
    bloom_f = np.clip(1.0 - r / 14.5, 0.0, 1.0) ** 2.0 * bl_a
    for ch in range(3):
        base_c = cc[ch] * (1.0 - core_t) + ce[ch] * core_t  # type: ignore[index]
        core_l[:, :, ch] = np.clip(base_c + bl[ch] * bloom_f, 0.0, 1.0)  # type: ignore[index]
    core_l[:, :, 3] = inner_mask * float(p["core_a"])
    buf = _alpha_over(buf, core_l)

    # 4. Sculpted metallic bezel with crisp directional lighting & double-chamfer bevel
    # Normalized position along bezel width (0 at inner edge, 1 at outer edge)
    b_width = np.maximum(outer_sdf - inner_sdf, 1.0)
    # Bevel ridge peaks near middle of bezel
    edge_d = np.minimum(-outer_sdf, inner_sdf)
    ridge = np.clip(edge_d / 1.8, 0.0, 1.0)
    # Directional metallic sheen (top-left light + subtle bottom-right bounce reflection)
    light_dir = np.clip(0.54 - (cx * 0.62 + cy * 0.78) / 38.0, 0.0, 1.0)
    spec_band = np.exp(-(((cx + cy) / 14.0) ** 2)) * 0.24
    # Inner chamfer catches bright light on bottom-right, outer chamfer catches bright light on top-left
    outer_slope = np.clip(1.0 - np.abs(outer_sdf + 0.9) / 1.3, 0.0, 1.0)
    inner_slope = np.clip(1.0 - np.abs(inner_sdf - 0.8) / 1.1, 0.0, 1.0)
    light_sign = np.clip(-(cx * 0.7 + cy * 0.7) / 20.0, -1.0, 1.0)
    shade = np.clip(
        0.18 + light_dir * 0.56 + ridge * 0.14 + spec_band
        + outer_slope * light_sign * 0.28 - inner_slope * light_sign * 0.22,
        0.0,
        1.0,
    )

    r_peak = p["rim_peak"]
    r_hi = p["rim_hi"]
    r_mid = p["rim_mid"]
    r_lo = p["rim_lo"]
    grv = p["groove"]

    bez_rgb = np.zeros((dim, dim, 3), dtype=np.float32)
    for ch in range(3):
        t1 = np.clip(shade / 0.45, 0.0, 1.0)
        t2 = np.clip((shade - 0.45) / 0.35, 0.0, 1.0)
        t3 = np.clip((shade - 0.80) / 0.20, 0.0, 1.0)
        c01 = r_lo[ch] * (1.0 - t1) + r_mid[ch] * t1  # type: ignore[index]
        c12 = r_mid[ch] * (1.0 - t2) + r_hi[ch] * t2  # type: ignore[index]
        c23 = r_hi[ch] * (1.0 - t3) + r_peak[ch] * t3  # type: ignore[index]
        col = np.where(shade < 0.45, c01, np.where(shade < 0.80, c12, c23))
        # Darken engraved groove channel cleanly (extra-deep dark sky dial channel on nexus)
        g_str = 0.92 if tier == "nexus" else 0.78
        col = col * (1.0 - groove_mask * g_str) + grv[ch] * (groove_mask * g_str)  # type: ignore[index]
        # Illuminate Nexus radial astrolabe ticks inside the channel
        if tier == "nexus":
            col = col * (1.0 - tick_mask) + r_hi[ch] * tick_mask  # type: ignore[index]
        bez_rgb[:, :, ch] = col

    bez_l = np.zeros_like(buf)
    bez_l[:, :, :3] = bez_rgb
    bez_l[:, :, 3] = bezel_mask
    buf = _alpha_over(buf, bez_l)

    # 5. Crisp inner cavity keyline separating bezel from dark core
    in_line = np.clip(1.0 - np.abs(inner_sdf) / 0.65, 0.0, 1.0)
    il_l = np.zeros_like(buf)
    il_l[:, :, :3] = grv if state != "_unlocked" else r_hi  # type: ignore[assignment]
    il_l[:, :, 3] = in_line * (0.85 if state != "_unlocked" else 0.70)
    buf = _alpha_over(buf, il_l)

    # 6. Luminous star-pips & jewel studs
    pip_col = p["pip"]
    for px, py, pr in pip_coords:
        dp = np.hypot(cx - px, cy - py)
        # Tiny dark ring around each jewel stud for crisp readability
        pm_ring = np.clip((pr + 0.55 - dp) / (aa * 1.4), 0.0, 1.0)
        pl_r = np.zeros_like(buf)
        pl_r[:, :, :3] = grv  # type: ignore[assignment]
        pl_r[:, :, 3] = pm_ring * 0.85
        buf = _alpha_over(buf, pl_r)

        pm = np.clip((pr - dp) / (aa * 1.3), 0.0, 1.0)
        pl = np.zeros_like(buf)
        pl[:, :, :3] = pip_col  # type: ignore[assignment]
        pl[:, :, 3] = pm
        buf = _alpha_over(buf, pl)

        if state in ("_affordable", "_unlocked", ""):
            pg = np.clip(1.0 - dp / (pr * 2.5), 0.0, 1.0) ** 2.0
            pgl = np.zeros_like(buf)
            pgl[:, :, :3] = pip_col  # type: ignore[assignment]
            pgl[:, :, 3] = pg * (0.45 if state == "_unlocked" else 0.25)
            buf = _alpha_over(buf, pgl)

    return _downsample_premul(buf, size)


# ---------------------------------------------------------------------------
# 2. Origin Nexus Icon (1 PNG, 32x32 RGBA)
# ---------------------------------------------------------------------------
def draw_nexus_origin() -> Image.Image:
    c = IconCanvas(32)
    # Soft golden-cyan celestial nebula backing glow
    c.glow(16, 16, 14.5, "#6CC8FF", alpha=0.35)
    c.glow(16, 16, 11.0, NEXUS_GOLD, alpha=0.55)
    # Concentric celestial armillary ring with 10 ticks
    c.ring(16, 16, 12.2, 10.6, "#88D4FF", hi="#E8F8FF", lo="#2B5B8A")
    for k in range(10):
        p1 = polar(16, 16, 10.6, k * 36.0)
        p2 = polar(16, 16, 13.4, k * 36.0)
        c.line([p1, p2], 0.9, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    # Secondary 10-point golden sunburst behind primary star
    c.poly(star_pts(16, 16, 12.4, 5.2, 10, -90.0), WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    # Primary 4-point compass rose star
    c.poly(star_pts(16, 16, 13.6, 3.8, 4, -90.0), NEXUS_GOLD, hi="#FFFFFF", lo="#C48B22")
    # Inner armillary ring & radiant sapphire-white core gem
    c.ring(16, 16, 5.2, 3.8, "#F2C45A", hi="#FFF6C8", lo="#8A5A12")
    c.circle(16, 16, 3.6, "#8CE2FF", hi="#FFFFFF", lo="#2A6BA8")
    c.sparkle(16, 16, 3.0, "#FFFFFF")
    return c.finish(halo_color=NEXUS_GOLD, halo_px=2.3, halo_alpha=0.38)


# ---------------------------------------------------------------------------
# 3. 10 Branch Emblems (32x32 RGBA)
# ---------------------------------------------------------------------------
def draw_branch_vanguard() -> Image.Image:
    p = pal("vanguard")
    c = IconCanvas(32)
    c.glow(16, 14, 12.5, p["base"], alpha=0.30)
    # Upright Gladius greatsword: flared blade + winged crimson crossguard + pommel
    # Blade right & left halves for crisp center fuller ridge
    c.poly([(16, 3.0), (19.6, 8.2), (18.4, 21.0), (16, 21.0)], SILVER_MID, hi=SILVER_HI, lo=SILVER_LO, bevel=0.4)
    c.poly([(16, 3.0), (16, 21.0), (13.6, 21.0), (12.4, 8.2)], SILVER_HI, hi="#FFFFFF", lo=SILVER_MID, bevel=0.4)
    # Glowing crimson fuller channel
    c.poly([(16, 6.2), (17.2, 9.2), (16.9, 19.6), (15.1, 19.6), (14.8, 9.2)], p["base"], hi=p["peak"], lo=p["lo"])
    # Flared winged crossguard
    guard = [(6.4, 18.8), (11.5, 20.6), (16, 19.6), (20.5, 20.6), (25.6, 18.8), (22.6, 22.8), (16, 22.2), (9.4, 22.8)]
    c.poly(guard, p["base"], hi=p["hi"], lo=p["deep"])
    # Grip & star pommel
    c.poly([(14.6, 22.0), (17.4, 22.0), (17.1, 26.8), (14.9, 26.8)], WOOD_HI, hi="#E4B47B", lo=WOOD_LO)
    c.poly(star_pts(16, 27.6, 3.0, 1.5, 4, -90.0), WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly(reg_poly(16, 21.0, 2.0, 4, 0.0), p["peak"], hi="#FFFFFF", lo=p["base"])
    c.sparkle(16, 5.2, 2.4, "#FFE8E8")
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.32)


def draw_branch_sentinel() -> Image.Image:
    p = pal("sentinel")
    c = IconCanvas(32)
    c.glow(16, 16, 12.5, p["base"], alpha=0.30)
    # Fortified Scutum kite/aegis crest
    outer = [(16, 3.6), (25.5, 6.8), (24.6, 16.5), (21.2, 23.4), (16, 28.4), (10.8, 23.4), (7.4, 16.5), (6.5, 6.8)]
    inner = [(16, 6.0), (23.0, 8.4), (22.3, 16.2), (19.5, 21.8), (16, 25.6), (12.5, 21.8), (9.7, 16.2), (9.0, 8.4)]
    c.poly(outer, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly(inner, p["lo"], hi=p["base"], lo=p["deep"])
    # Vertical & chevron steel-blue bastion ribs
    c.poly([(14.8, 6.2), (17.2, 6.2), (17.2, 25.2), (14.8, 25.2)], p["hi"], hi=p["peak"], lo=p["lo"])
    c.poly([(9.0, 12.6), (16, 16.2), (23.0, 12.6), (22.6, 15.2), (16, 18.8), (9.4, 15.2)], p["hi"], hi=p["peak"], lo=p["lo"])
    # Central luminous aegis boss diamond
    c.poly(reg_poly(16, 15.4, 4.4, 4, 0.0), SILVER_HI, hi="#FFFFFF", lo=p["lo"])
    c.poly(reg_poly(16, 15.4, 2.5, 4, 0.0), p["peak"], hi="#FFFFFF", lo=p["base"])
    c.sparkle(16, 7.2, 2.2, "#E8F6FF")
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.32)


def draw_branch_alchemist() -> Image.Image:
    p = pal("alchemist")
    c = IconCanvas(32)
    c.glow(16, 19, 11.5, p["base"], alpha=0.36)
    # Alembic retort round flask with glowing emerald elixir & rising vapor
    # Cork & flared lip
    c.poly([(13.8, 4.0), (18.2, 4.0), (17.8, 7.0), (14.2, 7.0)], WOOD_HI, hi="#ECC28A", lo=WOOD_LO)
    c.poly([(12.2, 6.8), (19.8, 6.8), (19.2, 8.6), (12.8, 8.6)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    # Glass neck & bulb
    c.poly([(13.5, 8.4), (18.5, 8.4), (18.5, 13.0), (13.5, 13.0)], "#98B8CE", hi="#E8F6FF", lo="#3E5870")
    c.circle(16, 19.6, 8.6, "#88B0C8", hi="#E0F4FF", lo="#324B64")
    # Dark interior glass cavity
    c.circle(16, 19.6, 7.2, "#10202C", hi="#1C3448", lo="#091018", bevel=0.2)
    # Glowing emerald elixir filling bottom two-thirds of bulb
    elix = arc_pts(16, 19.6, 6.9, 6.9, -15, 195, 28)
    c.poly(elix, p["base"], hi=p["peak"], lo=p["lo"])
    c.ellipse(16, 17.8, 6.6, 1.5, p["hi"], hi=p["peak"], lo=p["base"], bevel=0.3)
    # Effervescent bubbles & glass specular crescent
    c.circle(13.6, 21.0, 1.3, p["peak"], hi="#FFFFFF", lo=p["base"])
    c.circle(17.8, 22.4, 1.0, p["peak"], hi="#FFFFFF", lo=p["base"])
    c.circle(16.0, 15.6, 1.0, p["hi"], hi="#FFFFFF", lo=p["base"])
    c.line(arc_pts(16, 19.6, 5.6, 5.6, 198, 248, 12), 1.3, "#FFFFFF", hi="#FFFFFF", lo="#C0F5FF", alpha=0.85, bevel=0.0)
    # Rising alchemical sparkle
    c.sparkle(22.4, 9.6, 2.3, p["peak"])
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.34)


def draw_branch_ranger() -> Image.Image:
    p = pal("ranger")
    c = IconCanvas(32)
    c.glow(16, 16, 12.0, p["base"], alpha=0.28)
    # Drawn Sagitta recurve bow (diagonal) + taut silver string + nocked arrow
    upper_limb = cubic_bezier((8.5, 6.2), (16.5, 5.2), (21.5, 10.5), (20.8, 15.8))
    lower_limb = cubic_bezier((20.8, 15.8), (21.2, 20.5), (25.5, 22.8), (24.5, 26.2))
    # Rotate classic vertical bow 45 deg for dramatic diagonal sweep
    bow_v = (
        cubic_bezier((13.0, 4.5), (20.2, 6.5), (20.8, 11.5), (18.4, 16.0))
        + cubic_bezier((18.4, 16.0), (20.8, 20.5), (20.2, 25.5), (13.0, 27.5))[1:]
    )
    bow = rot_pts(bow_v, -42.0)
    # Taut drawn bowstring from limb tips back to nock point
    tip_a = bow[0]
    tip_b = bow[-1]
    nock = rot_pts([(9.2, 16.0)], -42.0)[0]
    c.line([tip_a, nock, tip_b], 1.15, STARLIGHT, hi="#FFFFFF", lo=SILVER_LO, bevel=0.2)
    # Recurve bow limbs in amber-gold
    c.poly(thick_ribbon(bow, 1.5, 1.5, widths=[1.4 + 1.3 * math.sin(math.pi * i / (len(bow) - 1)) for i in range(len(bow))]),
           p["base"], hi=p["peak"], lo=p["deep"])
    # Arrow shaft + fletching + broadhead
    arr_tail = rot_pts([(6.8, 16.0)], -42.0)[0]
    arr_head = rot_pts([(26.2, 16.0)], -42.0)[0]
    c.line([arr_tail, arr_head], 1.5, WOOD_HI, hi=NEXUS_GOLD, lo=WOOD_LO)
    # Fletching feathers
    f1 = rot_pts([(6.6, 16.0), (9.8, 13.4), (12.0, 14.0), (9.4, 16.0)], -42.0)
    f2 = rot_pts([(6.6, 16.0), (9.8, 18.6), (12.0, 18.0), (9.4, 16.0)], -42.0)
    c.poly(f1, p["hi"], hi=p["peak"], lo=p["lo"])
    c.poly(f2, p["base"], hi=p["hi"], lo=p["deep"])
    # Razor broadhead tip
    head = rot_pts([(28.2, 16.0), (22.2, 12.6), (23.8, 16.0), (22.2, 19.4)], -42.0)
    c.poly(head, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.sparkle(arr_head[0], arr_head[1], 2.5, p["peak"])
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.32)


def draw_branch_arcanist() -> Image.Image:
    p = pal("arcanist")
    c = IconCanvas(32)
    c.glow(16, 16, 13.0, p["base"], alpha=0.40)
    # Radiant violet hexagram (two interlocked equilateral triangles) + levitating amethyst crystal
    c.ring(16, 16, 12.4, 11.1, p["lo"], hi=p["hi"], lo=p["deep"])
    tri1 = reg_poly(16, 16, 11.8, 3, -90.0)
    tri2 = reg_poly(16, 16, 11.8, 3, 90.0)
    for tri in (tri1, tri2):
        c.line(tri + [tri[0]], 1.65, p["base"], hi=p["peak"], lo=p["lo"])
    # Faceted central arcane crystal
    c.poly([(16, 9.2), (20.2, 16.0), (16, 22.8), (11.8, 16.0)], p["hi"], hi="#FFFFFF", lo=p["lo"])
    c.poly([(16, 9.2), (20.2, 16.0), (16, 16.0)], "#FFFFFF", hi="#FFFFFF", lo=p["hi"], alpha=0.55, bevel=0.0)
    c.sparkle(16, 16, 3.6, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_px=2.4, halo_alpha=0.38)


def draw_branch_engineer() -> Image.Image:
    p = pal("engineer")
    c = IconCanvas(32)
    c.glow(16, 16, 12.0, p["base"], alpha=0.30)
    # Precision 8-tooth copper clockwork flywheel gear + glowing drive axle
    # 8 gear teeth
    for k in range(8):
        ang = k * 45.0
        tooth = rot_pts([(14.1, 3.6), (17.9, 3.6), (18.4, 8.2), (13.6, 8.2)], ang)
        c.poly(tooth, p["base"], hi=p["peak"], lo=p["deep"])
    # Outer flywheel rim & inner spokes
    c.ring(16, 16, 10.6, 6.4, p["base"], hi=p["peak"], lo=p["deep"])
    for k in range(4):
        p1 = polar(16, 16, 3.4, k * 45.0)
        p2 = polar(16, 16, 7.6, k * 45.0)
        c.line([p1, p2], 1.7, p["lo"], hi=p["hi"], lo=p["deep"])
    # Brass hub + glowing kinetic core
    c.circle(16, 16, 4.4, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.circle(16, 16, 2.3, "#FFE8A3", hi="#FFFFFF", lo=p["base"])
    # 4 corner rivets on rim
    for k in range(4):
        rx, ry = polar(16, 16, 8.5, 45.0 + k * 90.0)
        c.circle(rx, ry, 0.9, NEXUS_GOLD, hi="#FFFFFF", lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.32)


def draw_branch_miner() -> Image.Image:
    p = pal("miner")
    c = IconCanvas(32)
    c.glow(18, 12, 11.0, p["base"], alpha=0.30)
    # Iconic golden-slate great pickaxe crossing sparkling ore crystals
    # Emerging bright crystal cluster bottom-right
    c.poly([(18.4, 27.2), (16.4, 21.0), (19.8, 15.8), (23.2, 20.6), (22.2, 27.2)], "#58F0D8", hi="#FFFFFF", lo="#187066")
    c.poly([(22.6, 27.2), (22.0, 20.4), (26.2, 17.6), (28.0, 23.8), (25.6, 27.2)], p["hi"], hi="#FFFFFF", lo=p["lo"])
    # Diagonal haft from bottom-left to top-right
    c.line([(6.0, 26.2), (21.2, 11.0)], 2.4, WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    # Swept curved double pickaxe head
    pick_curve = quad_bezier((7.4, 7.2), (19.4, 6.8), (24.4, 18.8), 20)
    widths = [1.4 + 2.6 * math.sin(math.pi * i / (len(pick_curve) - 1)) for i in range(len(pick_curve))]
    c.poly(thick_ribbon(pick_curve, 1.4, widths=widths), p["base"], hi=p["peak"], lo=p["deep"])
    # Center socket collar
    c.poly(rot_pts([(16.8, 8.8), (21.0, 8.8), (21.0, 12.6), (16.8, 12.6)], 45.0, 18.9, 10.7),
           SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.sparkle(20.0, 17.6, 2.6, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.32)


def draw_branch_explorer() -> Image.Image:
    p = pal("explorer")
    c = IconCanvas(32)
    c.glow(16, 16, 12.5, p["base"], alpha=0.32)
    # Winged rose-coral compass rose (Vela)
    # Sweeping stylized wings left and right
    lw = [(12.2, 16.5), (5.0, 11.2), (3.8, 13.8), (8.6, 17.6), (5.2, 17.8), (10.6, 20.6)]
    rw = [(32 - x, y) for x, y in lw]
    c.poly(lw, p["lo"], hi=p["hi"], lo=p["deep"])
    c.poly(rw, p["lo"], hi=p["hi"], lo=p["deep"])
    # Outer compass dial ring
    c.ring(16, 16, 9.6, 8.2, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    # Diagonal minor compass rays
    c.poly(star_pts(16, 16, 8.6, 2.8, 4, -45.0), SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Primary cardinal rose star (bright coral North needle)
    c.poly(star_pts(16, 16, 12.8, 3.2, 4, -90.0), SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.poly([(16, 3.2), (18.3, 13.7), (16, 16), (13.7, 13.7)], p["base"], hi=p["peak"], lo=p["lo"])
    c.circle(16, 16, 2.4, NEXUS_GOLD, hi="#FFFFFF", lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.34)


def draw_branch_artisan() -> Image.Image:
    p = pal("artisan")
    c = IconCanvas(32)
    c.glow(16, 12, 11.0, p["base"], alpha=0.34)
    # Master blacksmith anvil crowned by a levitating faceted teal prism gem
    # Floating masterwork prism gem
    c.poly([(16, 3.4), (20.8, 8.2), (16, 13.2), (11.2, 8.2)], p["base"], hi=p["peak"], lo=p["lo"])
    c.poly([(16, 3.4), (20.8, 8.2), (16, 8.2)], "#FFFFFF", hi="#FFFFFF", lo=p["hi"], alpha=0.50, bevel=0.0)
    c.sparkle(16, 6.2, 2.2, "#FFFFFF")
    # Sculpted steel-teal anvil below
    anvil = [
        (4.2, 16.4), (9.8, 15.4), (25.8, 15.4), (26.4, 18.6), (22.0, 20.0),
        (20.6, 23.2), (24.4, 25.4), (24.4, 27.6), (7.8, 27.6), (7.8, 25.4),
        (11.6, 23.2), (10.6, 20.0), (5.8, 18.4),
    ]
    c.poly(anvil, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Luminous teal top-face temper sheen
    c.poly([(9.8, 15.4), (25.6, 15.4), (25.6, 17.0), (9.8, 17.0)], p["hi"], hi=p["peak"], lo=p["base"])
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.32)


def draw_branch_scholar() -> Image.Image:
    p = pal("scholar")
    c = IconCanvas(32)
    c.glow(16, 11, 11.5, p["base"], alpha=0.36)
    # Open illuminated grimoire beneath floating cyan astrolabe ring & star
    # Floating astrolabe above book
    c.ellipse_ring(16, 9.2, 7.6, 3.2, 1.35, -18.0, p["hi"], hi=p["peak"], lo=p["lo"])
    c.ellipse_ring(16, 9.2, 7.6, 3.2, 1.35, 18.0, p["base"], hi=p["hi"], lo=p["deep"])
    c.sparkle(16, 9.2, 3.2, "#FFFFFF")
    # Book hard cover
    c.poly([(4.4, 16.2), (16, 18.8), (27.6, 16.2), (26.4, 26.8), (16, 28.4), (5.6, 26.8)], p["lo"], hi=p["base"], lo=p["deep"])
    # Splayed glowing parchment pages
    c.poly([(6.0, 14.8), (15.6, 17.4), (15.6, 26.0), (6.8, 24.4)], "#EEF4FA", hi="#FFFFFF", lo="#A8C0D8")
    c.poly([(26.0, 14.8), (16.4, 17.4), (16.4, 26.0), (25.2, 24.4)], "#DCE8F4", hi="#F8FCFF", lo="#94B0CC")
    # Glowing cyan script runes on pages
    for y_off in (18.2, 20.6, 23.0):
        c.line([(8.2, y_off - 0.8), (13.6, y_off + 0.5)], 0.9, p["base"], hi=p["peak"], lo=p["lo"])
        c.line([(18.4, y_off + 0.5), (23.8, y_off - 0.8)], 0.9, p["base"], hi=p["peak"], lo=p["lo"])
    # Gold spine bookmark
    c.poly([(15.2, 17.6), (16.8, 17.6), (16.8, 28.6), (16.0, 27.2), (15.2, 28.6)], WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"], halo_px=2.2, halo_alpha=0.34)


# ---------------------------------------------------------------------------
# 4. 10 Cross-Branch Bridge Crests (32x32 RGBA, fusing BOTH branch hexes!)
# ---------------------------------------------------------------------------
def _bridge_backdrop(c: IconCanvas, b_a: str, b_b: str) -> tuple[dict, dict]:
    pa, pb = pal(b_a), pal(b_b)
    # Subtle twin-hemisphere celestial arc linking both branch hues
    c.glow(11, 16, 10.5, pa["base"], alpha=0.28)
    c.glow(21, 16, 10.5, pb["base"], alpha=0.28)
    # Starlight bridge ring segments left (A) and right (B)
    c.line(arc_pts(16, 16, 12.2, 12.2, 110, 250, 18), 1.4, pa["base"], hi=pa["peak"], lo=pa["lo"])
    c.line(arc_pts(16, 16, 12.2, 12.2, -70, 70, 18), 1.4, pb["base"], hi=pb["peak"], lo=pb["lo"])
    c.sparkle(16, 4.0, 2.0, STARLIGHT)
    c.sparkle(16, 28.0, 2.0, STARLIGHT)
    return pa, pb


def draw_bridge_vanguard_engineer() -> Image.Image:
    # Battlesmith's Temper: Crimson sword blade intersecting copper cogwheel
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "vanguard", "engineer")
    # Copper gear right-center
    for k in range(8):
        tooth = rot_pts([(17.0, 8.2), (19.6, 8.2), (20.0, 11.4), (16.6, 11.4)], k * 45.0, 18.3, 17.5)
        c.poly(tooth, pb["base"], hi=pb["peak"], lo=pb["deep"])
    c.ring(18.3, 17.5, 6.8, 3.6, pb["base"], hi=pb["peak"], lo=pb["deep"])
    # Crimson sword slashing diagonally bottom-left -> top-right
    blade = rot_pts([(15.0, 5.2), (17.2, 5.2), (16.8, 21.8), (15.4, 21.8)], 38.0)
    c.poly(blade, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.line([(10.6, 22.8), (22.2, 8.2)], 1.2, pa["base"], hi=pa["peak"], lo=pa["lo"])
    guard = rot_pts([(11.6, 20.8), (20.4, 20.8), (19.8, 22.8), (12.2, 22.8)], 38.0)
    c.poly(guard, pa["base"], hi=pa["peak"], lo=pa["deep"])
    c.sparkle(18.3, 17.5, 2.4, STARLIGHT)
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_engineer_miner() -> Image.Image:
    # Kinetic Bore: Copper spiral auger drill biting into golden crystal
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "engineer", "miner")
    # Golden crystal cluster at bottom
    c.poly([(9.5, 25.6), (12.5, 19.4), (16.0, 21.8), (15.0, 26.2)], pb["base"], hi=pb["peak"], lo=pb["deep"])
    c.poly([(16.0, 26.2), (18.4, 19.2), (22.6, 21.0), (21.6, 25.8)], pb["hi"], hi=pb["peak"], lo=pb["lo"])
    # Copper mechanical drill housing top + spiral bit pointing down
    c.poly([(11.2, 6.6), (20.8, 6.6), (20.2, 11.4), (11.8, 11.4)], pa["base"], hi=pa["peak"], lo=pa["deep"])
    c.poly([(12.2, 11.4), (19.8, 11.4), (16.0, 23.4)], SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    for y in (13.4, 16.4, 19.2):
        w = (23.4 - y) * 0.34
        c.line([(16.0 - w, y - 0.8), (16.0 + w, y + 0.8)], 1.3, pa["hi"], hi=pa["peak"], lo=pa["lo"])
    c.sparkle(16.0, 23.0, 2.6, pb["peak"])
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_miner_explorer() -> Image.Image:
    # Deep Spelunker: Golden spelunker lantern + rose compass arrow
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "miner", "explorer")
    # Rose compass arrow sweeping behind
    c.line([(8.2, 23.4), (23.4, 8.2)], 1.8, pb["base"], hi=pb["peak"], lo=pb["lo"])
    c.poly([(24.6, 7.0), (19.0, 8.2), (21.2, 10.4), (23.4, 12.6)], pb["hi"], hi=pb["peak"], lo=pb["lo"])
    # Golden cave lantern center
    c.poly([(12.2, 10.4), (19.8, 10.4), (18.6, 12.4), (13.4, 12.4)], pa["lo"], hi=pa["hi"], lo=pa["deep"])
    c.poly([(12.8, 12.4), (19.2, 12.4), (19.2, 21.6), (12.8, 21.6)], pa["base"], hi=pa["peak"], lo=pa["lo"])
    c.poly([(11.6, 21.4), (20.4, 21.4), (19.6, 23.6), (12.4, 23.6)], pa["lo"], hi=pa["hi"], lo=pa["deep"])
    c.circle(16.0, 17.0, 2.4, "#FFFDF0", hi="#FFFFFF", lo=pa["base"])
    c.glow(16.0, 17.0, 5.5, pa["peak"], alpha=0.45)
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_explorer_artisan() -> Image.Image:
    # Wayfarer's Guild: Rose swift wing cradling faceted teal guild gemstone
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "explorer", "artisan")
    # Swept rose wings left and right
    wing_l = [(14.0, 17.8), (6.0, 10.4), (5.2, 13.6), (9.6, 17.2), (6.2, 17.6), (11.8, 21.6)]
    wing_r = [(32 - x, y) for x, y in wing_l]
    c.poly(wing_l, pa["base"], hi=pa["peak"], lo=pa["deep"])
    c.poly(wing_r, pa["base"], hi=pa["peak"], lo=pa["deep"])
    # Faceted teal guild emblem gem center
    c.poly(reg_poly(16, 15.6, 6.2, 6, -90.0), pb["base"], hi=pb["peak"], lo=pb["deep"])
    c.poly(reg_poly(16, 15.6, 3.2, 6, -90.0), pb["peak"], hi="#FFFFFF", lo=pb["base"])
    c.sparkle(16, 15.6, 2.6, "#FFFFFF")
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_artisan_scholar() -> Image.Image:
    # Runesmith's Atelier: Teal forging hammer inscribing glowing sky-cyan rune tablet
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "artisan", "scholar")
    # Sky-cyan rune stone tablet bottom-right
    c.poly([(13.8, 12.8), (24.6, 12.8), (24.6, 25.0), (13.8, 25.0)], pb["lo"], hi=pb["base"], lo=pb["deep"])
    # Glowing geometric diamond-staff arcane rune on tablet
    c.line([(19.2, 14.6), (19.2, 23.2)], 1.25, pb["peak"], hi="#FFFFFF", lo=pb["hi"])
    c.line([(19.2, 15.6), (22.0, 18.4), (19.2, 21.2), (16.4, 18.4), (19.2, 15.6)], 1.15, pb["peak"], hi="#FFFFFF", lo=pb["hi"])
    # Teal forging hammer angled top-left striking tablet
    c.line([(7.6, 23.4), (16.4, 13.2)], 2.0, WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    head = rot_pts([(11.4, 8.8), (20.4, 8.8), (19.6, 13.4), (12.2, 13.4)], -38.0, 15.8, 11.2)
    c.poly(head, pa["base"], hi=pa["peak"], lo=pa["deep"])
    c.sparkle(18.6, 14.0, 2.6, "#FFFFFF")
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_scholar_arcanist() -> Image.Image:
    # Astral Savant: Sky-cyan armillary rings orbiting radiant violet arcane star-crystal
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "scholar", "arcanist")
    c.ellipse_ring(16, 16, 10.6, 4.4, 1.5, -30.0, pa["hi"], hi=pa["peak"], lo=pa["lo"])
    c.ellipse_ring(16, 16, 10.6, 4.4, 1.5, 30.0, pa["base"], hi=pa["hi"], lo=pa["deep"])
    c.poly(star_pts(16, 16, 7.6, 3.2, 6, -90.0), pb["base"], hi=pb["peak"], lo=pb["deep"])
    c.circle(16, 16, 2.8, "#FFFFFF", hi="#FFFFFF", lo=pb["hi"])
    c.sparkle(16, 16, 3.2, "#FFFFFF")
    return c.finish(halo_color=STARLIGHT, halo_px=2.4, halo_alpha=0.36)


def draw_bridge_arcanist_ranger() -> Image.Image:
    # Spellbow Conduit: Amber broadhead arrow charged with violet arcane energy arcs
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "arcanist", "ranger")
    # Swirling violet arcane spiral arcs around arrow path
    c.line(cubic_bezier((8.4, 21.0), (11.0, 12.0), (19.0, 20.0), (22.6, 11.4)), 1.6, pa["hi"], hi=pa["peak"], lo=pa["lo"])
    c.line(cubic_bezier((11.0, 23.6), (17.5, 22.0), (14.5, 11.0), (20.2, 9.2)), 1.3, pa["base"], hi=pa["peak"], lo=pa["deep"])
    # Amber-gold radiant arrow piercing NE
    c.line([(7.6, 24.4), (22.6, 9.4)], 2.0, pb["base"], hi=pb["peak"], lo=pb["deep"])
    head = rot_pts([(25.8, 16.0), (19.2, 12.2), (21.0, 16.0), (19.2, 19.8)], -45.0)
    c.poly(head, pb["hi"], hi="#FFFFFF", lo=pb["lo"])
    c.sparkle(22.4, 9.6, 2.8, pa["peak"])
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.34)


def draw_bridge_ranger_alchemist() -> Image.Image:
    # Wildwood Stalker: Amber hunting arrow tipped with glowing emerald botanical droplet
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "ranger", "alchemist")
    # Emerald botanical leaf curving right
    leaf = cubic_bezier((12.0, 23.4), (16.5, 13.0), (23.0, 11.5), (24.4, 9.0)) + list(
        reversed(cubic_bezier((12.0, 23.4), (21.5, 22.5), (24.5, 15.5), (24.4, 9.0)))
    )
    c.poly(leaf, pb["base"], hi=pb["peak"], lo=pb["deep"])
    # Amber arrow crossing leaf
    c.line([(7.8, 22.0), (21.8, 11.2)], 1.9, pa["base"], hi=pa["peak"], lo=pa["deep"])
    head = rot_pts([(24.6, 16.0), (18.8, 12.8), (20.2, 16.0), (18.8, 19.2)], -37.0)
    c.poly(head, pa["hi"], hi="#FFFFFF", lo=pa["lo"])
    # Glowing emerald venom droplet below tip
    drop = [(22.4, 16.6), (24.6, 20.6), (22.4, 22.8), (20.2, 20.6)]
    c.poly(drop, pb["peak"], hi="#FFFFFF", lo=pb["base"])
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_alchemist_sentinel() -> Image.Image:
    # Living Aegis: Steel-blue shield cradling a luminous emerald heart/vitality drop
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "alchemist", "sentinel")
    shield = [(16, 6.2), (24.0, 9.0), (23.2, 17.6), (16, 25.8), (8.8, 17.6), (8.0, 9.0)]
    c.poly(shield, pb["base"], hi=pb["peak"], lo=pb["deep"])
    inner = [(16, 8.4), (21.6, 10.4), (21.0, 17.2), (16, 23.2), (11.0, 17.2), (10.4, 10.4)]
    c.poly(inner, pb["deep"], hi=pb["lo"], lo=OBSIDIAN, bevel=0.25)
    # Radiant emerald vital heart inside shield
    heart = (
        cubic_bezier((16, 20.8), (11.0, 17.6), (11.0, 12.6), (13.8, 12.2))
        + cubic_bezier((13.8, 12.2), (15.2, 12.0), (15.8, 13.4), (16.0, 14.2))[1:]
        + cubic_bezier((16.0, 14.2), (16.2, 13.4), (16.8, 12.0), (18.2, 12.2))[1:]
        + cubic_bezier((18.2, 12.2), (21.0, 12.6), (21.0, 17.6), (16.0, 20.8))[1:]
    )
    c.poly(heart, pa["base"], hi=pa["peak"], lo=pa["lo"])
    c.sparkle(16, 16.0, 2.2, "#FFFFFF")
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


def draw_bridge_sentinel_vanguard() -> Image.Image:
    # Iron Juggernaut: Heavy steel-blue buckler split by blazing crimson greatsword
    c = IconCanvas(32)
    pa, pb = _bridge_backdrop(c, "sentinel", "vanguard")
    # Heavy octagonal steel-blue shield
    c.poly(reg_poly(16, 16.5, 9.2, 8, 22.5), pa["base"], hi=pa["peak"], lo=pa["deep"])
    c.poly(reg_poly(16, 16.5, 6.4, 8, 22.5), pa["lo"], hi=pa["base"], lo=pa["deep"])
    # Crimson greatsword slashing across
    c.poly([(16.0, 4.6), (18.6, 8.6), (17.8, 21.8), (14.2, 21.8), (13.4, 8.6)], pb["base"], hi=pb["peak"], lo=pb["deep"])
    c.poly([(10.4, 20.6), (21.6, 20.6), (20.8, 23.0), (11.2, 23.0)], WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly([(14.8, 23.0), (17.2, 23.0), (16.8, 27.2), (15.2, 27.2)], pb["lo"], hi=pb["hi"], lo=pb["deep"])
    c.sparkle(16.0, 9.0, 2.3, "#FFF2F2")
    return c.finish(halo_color=STARLIGHT, halo_px=2.2, halo_alpha=0.32)


# ---------------------------------------------------------------------------
# 5. 50 Curated Skill Glyphs (32x32 RGBA — 5 per branch family)
# ---------------------------------------------------------------------------
# --- Vanguard (5) ---
def glyph_greatsword() -> Image.Image:
    p = pal("vanguard")
    c = IconCanvas(32)
    # Diagonal heavy claymore SW -> NE
    blade = rot_pts([(14.0, 3.6), (16.0, 2.2), (18.0, 3.6), (17.8, 20.6), (14.2, 20.6)], 42.0)
    c.poly(blade, SILVER_MID, hi="#FFFFFF", lo=SILVER_LO)
    fuller = rot_pts([(15.4, 6.0), (16.6, 6.0), (16.5, 19.6), (15.5, 19.6)], 42.0)
    c.poly(fuller, p["base"], hi=p["peak"], lo=p["lo"])
    guard = rot_pts([(9.4, 19.8), (22.6, 19.8), (21.4, 22.4), (10.6, 22.4)], 42.0)
    c.poly(guard, p["base"], hi=p["hi"], lo=p["deep"])
    grip = rot_pts([(14.7, 22.2), (17.3, 22.2), (17.0, 27.4), (15.0, 27.4)], 42.0)
    c.poly(grip, WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    pom = rot_pts([(16.0, 28.4)], 42.0)[0]
    c.circle(pom[0], pom[1], 2.0, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_battleaxe() -> Image.Image:
    p = pal("vanguard")
    c = IconCanvas(32)
    # Twin-bit bearded crimson battleaxe upright
    c.poly([(14.7, 4.6), (17.3, 4.6), (17.3, 27.8), (14.7, 27.8)], WOOD_HI, hi="#E8B87E", lo=WOOD_LO)
    # Left & right curved axe blades
    l_blade = [(14.6, 9.6), (9.8, 6.0), (5.6, 8.2), (4.6, 13.8), (6.6, 19.4), (11.2, 20.4), (14.6, 16.0)]
    r_blade = [(32 - x, y) for x, y in l_blade]
    c.poly(l_blade, SILVER_MID, hi="#FFFFFF", lo=SILVER_LO)
    c.poly(r_blade, SILVER_MID, hi="#FFFFFF", lo=SILVER_LO)
    # Crimson bevel inlays on axe cheeks
    c.poly([(13.8, 10.6), (9.6, 8.4), (7.6, 13.4), (9.6, 17.6), (13.8, 15.0)], p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(18.2, 10.6), (22.4, 8.4), (24.4, 13.4), (22.4, 17.6), (18.2, 15.0)], p["base"], hi=p["peak"], lo=p["deep"])
    # Top spear finial
    c.poly([(16.0, 2.8), (18.2, 7.6), (13.8, 7.6)], p["hi"], hi=p["peak"], lo=p["lo"])
    return c.finish(halo_color=p["halo"])


def glyph_mace_smash() -> Image.Image:
    p = pal("vanguard")
    c = IconCanvas(32)
    # Diagonal flanged war-mace with crimson shockwave arcs
    c.line([(6.6, 25.4), (17.8, 14.2)], 2.4, WOOD_HI, hi="#E8B87E", lo=WOOD_LO)
    # Flanged mace head at (19.5, 12.5)
    c.poly(star_pts(19.5, 12.5, 7.8, 4.4, 6, -15.0), SILVER_MID, hi="#FFFFFF", lo=SILVER_LO)
    c.circle(19.5, 12.5, 4.0, p["base"], hi=p["peak"], lo=p["deep"])
    # Impact shockwave arcs bottom-right & top-left
    c.line(arc_pts(19.5, 12.5, 10.2, 10.2, -55, 35, 14), 1.6, p["hi"], hi=p["peak"], lo=p["base"])
    c.line(arc_pts(19.5, 12.5, 12.2, 12.2, -35, 20, 10), 1.1, p["peak"], hi="#FFFFFF", lo=p["hi"])
    return c.finish(halo_color=p["halo"])


def glyph_armor_crack() -> Image.Image:
    p = pal("vanguard")
    c = IconCanvas(32)
    # Heavy steel plate cuirass cleaved in two by a blazing crimson lightning fissure
    left_plate = [(7.0, 7.4), (14.6, 6.2), (16.4, 12.6), (12.6, 17.6), (15.4, 24.4), (8.6, 24.6), (6.0, 16.0)]
    right_plate = [(17.6, 6.2), (25.0, 7.4), (26.0, 16.0), (23.4, 24.6), (18.4, 24.4), (15.8, 17.6), (19.4, 12.6)]
    c.poly(left_plate, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly(right_plate, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Blazing crimson cleave lightning bolt through the split
    crack = [(16.2, 3.6), (18.0, 12.2), (14.2, 17.4), (17.2, 28.0)]
    c.line(crack, 2.5, p["base"], hi=p["peak"], lo=p["lo"])
    c.line(crack, 1.0, "#FFFFFF", hi="#FFFFFF", lo=p["peak"], bevel=0.0)
    c.sparkle(16.2, 15.0, 3.0, p["peak"])
    return c.finish(halo_color=p["halo"])


def glyph_blood_fury() -> Image.Image:
    p = pal("vanguard")
    c = IconCanvas(32)
    c.glow(16, 17, 12.0, p["base"], alpha=0.40)
    # Fierce roaring crimson flame-horns curving around a blazing blood-drop core
    left_horn = (
        cubic_bezier((14.6, 26.8), (4.6, 23.2), (3.4, 12.0), (9.6, 4.6))
        + list(reversed(cubic_bezier((14.6, 26.8), (9.4, 21.0), (8.2, 13.8), (11.2, 9.6))))
        + [(9.6, 4.6)]
    )
    right_horn = [(32.0 - x, y) for x, y in left_horn]
    c.poly(left_horn, p["lo"], hi=p["base"], lo=p["deep"])
    c.poly(right_horn, p["lo"], hi=p["base"], lo=p["deep"])
    # Blazing crimson blood drop surging upward in the center
    drop = (
        cubic_bezier((16.0, 5.2), (10.2, 14.6), (10.6, 25.4), (16.0, 26.2))
        + list(reversed(cubic_bezier((16.0, 5.2), (21.8, 14.6), (21.4, 25.4), (16.0, 26.2))))
    )
    c.poly(drop, p["base"], hi=p["peak"], lo=p["deep"])
    # Inner hot core streak
    core = [(16.0, 11.4), (18.4, 18.8), (16.0, 23.6), (13.6, 18.8)]
    c.poly(core, "#FFD6C8", hi="#FFFFFF", lo=p["base"])
    c.sparkle(16.0, 18.4, 2.4, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_alpha=0.38)


# --- Sentinel (5) ---
def glyph_tower_shield() -> Image.Image:
    p = pal("sentinel")
    c = IconCanvas(32)
    # Tall crenellated fortress tower shield
    body = [(8.4, 4.6), (12.2, 4.6), (12.2, 6.6), (14.2, 6.6), (14.2, 4.6), (17.8, 4.6),
            (17.8, 6.6), (19.8, 6.6), (19.8, 4.6), (23.6, 4.6), (23.6, 22.8), (16.0, 28.0), (8.4, 22.8)]
    c.poly(body, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly([(10.4, 8.0), (21.6, 8.0), (21.6, 21.8), (16.0, 25.4), (10.4, 21.8)], p["base"], hi=p["hi"], lo=p["deep"])
    c.poly([(14.8, 8.0), (17.2, 8.0), (17.2, 25.2), (14.8, 25.2)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.poly([(10.4, 13.8), (21.6, 13.8), (21.6, 16.0), (10.4, 16.0)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    return c.finish(halo_color=p["halo"])


def glyph_iron_plate() -> Image.Image:
    p = pal("sentinel")
    c = IconCanvas(32)
    # Sculpted steel-blue breastplate cuirass with layered pauldrons
    # Pauldrons
    c.poly([(4.4, 10.2), (10.6, 6.8), (12.6, 11.4), (6.6, 15.6)], p["hi"], hi=p["peak"], lo=p["lo"])
    c.poly([(27.6, 10.2), (21.4, 6.8), (19.4, 11.4), (25.4, 15.6)], p["hi"], hi=p["peak"], lo=p["lo"])
    # Torso plate
    torso = [(9.4, 8.4), (13.0, 7.6), (16.0, 10.4), (19.0, 7.6), (22.6, 8.4), (23.0, 18.6), (21.2, 26.2), (16.0, 27.6), (10.8, 26.2), (9.0, 18.6)]
    c.poly(torso, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Layered steel-blue abdominal lames & center ridge
    c.poly([(11.0, 11.6), (16.0, 13.4), (21.0, 11.6), (20.4, 18.4), (16.0, 20.6), (11.6, 18.4)], p["base"], hi=p["peak"], lo=p["deep"])
    c.line([(11.4, 21.8), (16.0, 23.4), (20.6, 21.8)], 1.4, p["hi"], hi=p["peak"], lo=p["lo"])
    c.line([(16.0, 10.8), (16.0, 26.6)], 1.3, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    return c.finish(halo_color=p["halo"])


def glyph_heart_bastion() -> Image.Image:
    p = pal("sentinel")
    c = IconCanvas(32)
    # Protective armor chevron brackets flanking a luminous steel-armored heart
    c.line([(5.0, 11.0), (5.0, 20.4), (10.8, 26.4)], 2.2, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.line([(27.0, 11.0), (27.0, 20.4), (21.2, 26.4)], 2.2, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    heart = (
        cubic_bezier((16.0, 25.0), (7.6, 19.6), (7.6, 10.4), (12.2, 9.2))
        + cubic_bezier((12.2, 9.2), (14.4, 8.8), (15.6, 10.8), (16.0, 12.2))[1:]
        + cubic_bezier((16.0, 12.2), (16.4, 10.8), (17.6, 8.8), (19.8, 9.2))[1:]
        + cubic_bezier((19.8, 9.2), (24.4, 10.4), (24.4, 19.6), (16.0, 25.0))[1:]
    )
    c.poly(heart, p["base"], hi=p["peak"], lo=p["deep"])
    # Crossed steel armor band across heart
    c.poly([(11.6, 15.6), (20.4, 15.6), (19.2, 18.2), (12.8, 18.2)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.sparkle(16.0, 16.9, 2.2, "#FFFFFF")
    return c.finish(halo_color=p["halo"])


def glyph_anvil_stance() -> Image.Image:
    p = pal("sentinel")
    c = IconCanvas(32)
    # Grounded immovable iron pillar / armored bastion weight with braced shockwave arcs
    c.poly([(11.2, 5.2), (20.8, 5.2), (22.0, 8.4), (10.0, 8.4)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.poly([(12.0, 8.4), (20.0, 8.4), (21.6, 21.4), (10.4, 21.4)], p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(6.6, 21.4), (25.4, 21.4), (27.2, 25.6), (4.8, 25.6)], SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Braced stability anchor ripples below base
    c.line([(4.4, 27.6), (12.0, 27.6)], 1.3, p["hi"], hi=p["peak"], lo=p["lo"])
    c.line([(20.0, 27.6), (27.6, 27.6)], 1.3, p["hi"], hi=p["peak"], lo=p["lo"])
    # Downward anchor chevrons carved on pillar
    c.line([(13.2, 11.8), (16.0, 15.0), (18.8, 11.8)], 1.6, p["peak"], hi="#FFFFFF", lo=p["hi"])
    c.line([(13.2, 16.0), (16.0, 19.2), (18.8, 16.0)], 1.6, p["peak"], hi="#FFFFFF", lo=p["hi"])
    return c.finish(halo_color=p["halo"])


def glyph_thorns_aegis() -> Image.Image:
    p = pal("sentinel")
    c = IconCanvas(32)
    # Spiked retaliatory round buckler radiating 8 sharp star-thorns
    c.poly(star_pts(16, 16, 13.6, 8.2, 8, -90.0), SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.circle(16, 16, 8.6, p["base"], hi=p["peak"], lo=p["deep"])
    c.ring(16, 16, 8.6, 6.8, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly(star_pts(16, 16, 5.2, 2.2, 4, -90.0), p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"])


# --- Alchemist (5) ---
def glyph_elixir_vial() -> Image.Image:
    p = pal("alchemist")
    c = IconCanvas(32)
    c.glow(16, 18, 11.0, p["base"], alpha=0.35)
    # Diamond-cut potion phial glowing with emerald elixir
    c.poly([(13.8, 4.0), (18.2, 4.0), (17.8, 7.2), (14.2, 7.2)], WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    c.poly([(12.4, 7.0), (19.6, 7.0), (18.6, 9.6), (13.4, 9.6)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    body = [(14.0, 9.6), (18.0, 9.6), (25.2, 17.8), (16.0, 28.0), (6.8, 17.8)]
    c.poly(body, "#8CB8D0", hi="#E8F8FF", lo="#325068")
    inner = [(14.8, 11.2), (17.2, 11.2), (23.0, 17.8), (16.0, 25.8), (9.0, 17.8)]
    c.poly(inner, "#10222E", hi="#1C3648", lo="#091018", bevel=0.15)
    liquid = [(10.4, 16.4), (21.6, 16.4), (22.8, 17.8), (16.0, 25.6), (9.2, 17.8)]
    c.poly(liquid, p["base"], hi=p["peak"], lo=p["lo"])
    c.line([(11.6, 18.0), (15.4, 22.8)], 1.3, "#FFFFFF", hi="#FFFFFF", lo=p["peak"], alpha=0.75, bevel=0.0)
    c.sparkle(16.0, 19.6, 2.3, "#FFFFFF")
    return c.finish(halo_color=p["halo"])


def glyph_vital_leaf() -> Image.Image:
    p = pal("alchemist")
    c = IconCanvas(32)
    c.glow(16, 16, 12.0, p["base"], alpha=0.34)
    # Lush emerald botanical leaf angled SW -> NE with central stem & radiant dewdrop
    leaf = (
        cubic_bezier((7.2, 24.4), (7.0, 11.2), (15.6, 5.6), (25.4, 5.8))
        + list(reversed(cubic_bezier((7.2, 24.4), (20.4, 24.8), (25.8, 16.0), (25.4, 5.8))))
    )
    c.poly(leaf, p["base"], hi=p["peak"], lo=p["deep"])
    c.line([(5.4, 26.4), (21.8, 9.6)], 1.6, p["peak"], hi="#FFFFFF", lo=p["lo"])
    c.line([(12.0, 19.6), (11.2, 13.6)], 1.1, p["hi"], hi=p["peak"], lo=p["base"])
    c.line([(16.0, 15.6), (15.6, 10.6)], 1.1, p["hi"], hi=p["peak"], lo=p["base"])
    c.line([(14.0, 17.6), (19.8, 17.8)], 1.1, p["hi"], hi=p["peak"], lo=p["base"])
    c.sparkle(21.4, 9.6, 2.4, "#FFFFFF")
    return c.finish(halo_color=p["halo"])


def glyph_antidote_drop() -> Image.Image:
    p = pal("alchemist")
    c = IconCanvas(32)
    c.glow(16, 17, 11.0, p["base"], alpha=0.34)
    # Protective ward crescent cradling a pure luminous teardrop
    c.line(arc_pts(16, 17, 11.2, 11.2, 18, 162, 20), 2.3, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    drop = (
        cubic_bezier((16.0, 4.6), (9.4, 13.4), (9.2, 22.8), (16.0, 23.2))
        + list(reversed(cubic_bezier((16.0, 4.6), (22.6, 13.4), (22.8, 22.8), (16.0, 23.2))))
    )
    c.poly(drop, p["base"], hi=p["peak"], lo=p["deep"])
    # Tiny purity cross inside teardrop
    c.line([(16.0, 13.6), (16.0, 19.6)], 1.5, "#FFFFFF", hi="#FFFFFF", lo=p["peak"])
    c.line([(13.0, 16.6), (19.0, 16.6)], 1.5, "#FFFFFF", hi="#FFFFFF", lo=p["peak"])
    return c.finish(halo_color=p["halo"])


def glyph_golden_chalice() -> Image.Image:
    p = pal("alchemist")
    c = IconCanvas(32)
    c.glow(16, 9, 10.0, p["base"], alpha=0.40)
    # Radiant emerald elixir brimming above golden alchemical chalice
    c.ellipse(16, 10.2, 7.6, 2.8, p["base"], hi=p["peak"], lo=p["lo"])
    c.sparkle(16, 6.2, 3.0, p["peak"])
    c.circle(11.6, 7.2, 1.1, p["peak"], hi="#FFFFFF", lo=p["base"])
    c.circle(20.6, 7.6, 1.0, p["peak"], hi="#FFFFFF", lo=p["base"])
    # Chalice cup, stem, and flared base
    cup = [(7.6, 10.2), (24.4, 10.2), (22.4, 17.6), (17.8, 20.6), (14.2, 20.6), (9.6, 17.6)]
    c.poly(cup, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly([(14.4, 20.2), (17.6, 20.2), (17.8, 24.8), (14.2, 24.8)], WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly([(10.0, 24.8), (22.0, 24.8), (23.4, 27.6), (8.6, 27.6)], WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly(reg_poly(16, 15.2, 2.4, 4, 0.0), p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"])


def glyph_transmute_star() -> Image.Image:
    p = pal("alchemist")
    c = IconCanvas(32)
    c.glow(16, 16, 12.5, p["base"], alpha=0.38)
    # Alchemical transmutation circle + inscribed triangle + emerald philosopher's stone
    c.ring(16, 16, 12.6, 11.1, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    tri = reg_poly(16, 16.6, 10.4, 3, -90.0)
    c.line(tri + [tri[0]], 1.6, p["hi"], hi=p["peak"], lo=p["lo"])
    c.ring(16, 17.2, 5.4, 4.2, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly(reg_poly(16, 17.2, 3.6, 4, 0.0), p["base"], hi="#FFFFFF", lo=p["lo"])
    c.sparkle(16, 17.2, 2.6, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_alpha=0.36)


# --- Ranger (5) ---
def glyph_recurve_bow() -> Image.Image:
    p = pal("ranger")
    c = IconCanvas(32)
    # Swept recurve bow silhouette with glowing string
    bow = (
        cubic_bezier((11.2, 4.4), (21.6, 6.2), (22.4, 11.8), (19.6, 16.0))
        + cubic_bezier((19.6, 16.0), (22.4, 20.2), (21.6, 25.8), (11.2, 27.6))[1:]
    )
    c.line([bow[0], (10.4, 16.0), bow[-1]], 1.25, STARLIGHT, hi="#FFFFFF", lo=SILVER_LO, bevel=0.2)
    widths = [1.6 + 1.5 * math.sin(math.pi * i / (len(bow) - 1)) for i in range(len(bow))]
    c.poly(thick_ribbon(bow, 1.6, widths=widths), p["base"], hi=p["peak"], lo=p["deep"])
    # Grip wrap
    c.poly([(18.0, 14.0), (21.4, 14.0), (21.4, 18.0), (18.0, 18.0)], WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    # Glowing wind arrow line
    c.line([(7.0, 16.0), (25.6, 16.0)], 1.6, p["hi"], hi=p["peak"], lo=p["lo"])
    c.poly([(27.8, 16.0), (22.2, 13.0), (23.6, 16.0), (22.2, 19.0)], SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    return c.finish(halo_color=p["halo"])


def glyph_crossbow_bolt() -> Image.Image:
    p = pal("ranger")
    c = IconCanvas(32)
    # Heavy mechanical crossbow angled diagonally with loaded gleaming bolt
    # Prod (bow arms) perpendicular to stock
    prod = rot_pts(quad_bezier((6.2, 12.2), (16.0, 6.2), (25.8, 12.2), 18), 42.0)
    c.line([prod[0], rot_pts([(16.0, 18.6)], 42.0)[0], prod[-1]], 1.15, STARLIGHT, hi="#FFFFFF", lo=SILVER_LO, bevel=0.2)
    c.poly(thick_ribbon(prod, 1.5, widths=[1.5 + 1.3 * math.sin(math.pi * i / (len(prod) - 1)) for i in range(len(prod))]),
           SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Stock
    stock = rot_pts([(14.4, 9.0), (17.6, 9.0), (17.2, 26.8), (14.8, 26.8)], 42.0)
    c.poly(stock, WOOD_HI, hi="#E8B87E", lo=WOOD_LO)
    # Glowing amber bolt & quarreled tip
    bolt = rot_pts([(16.0, 4.0), (16.0, 19.0)], 42.0)
    c.line(bolt, 1.7, p["base"], hi=p["peak"], lo=p["lo"])
    tip = rot_pts([(16.0, 2.8), (18.8, 8.2), (16.0, 6.8), (13.2, 8.2)], 42.0)
    c.poly(tip, p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"])


def glyph_hawk_eye() -> Image.Image:
    p = pal("ranger")
    c = IconCanvas(32)
    c.glow(16, 16, 10.5, p["base"], alpha=0.35)
    # Sharp fierce raptor eye + targeting reticle ticks
    eye = (
        cubic_bezier((4.2, 16.4), (10.2, 8.6), (21.8, 8.6), (27.8, 15.6))
        + list(reversed(cubic_bezier((4.2, 16.4), (10.2, 23.4), (21.8, 23.4), (27.8, 15.6))))
    )
    c.poly(eye, "#151D30", hi="#283654", lo="#090D18", stroke_color=p["hi"], stroke_w=1.4)
    c.circle(16.0, 16.0, 5.2, p["base"], hi=p["peak"], lo=p["deep"])
    c.circle(16.0, 16.0, 2.3, "#0A0D18", hi="#1A2236", lo="#04060A", bevel=0.1)
    c.circle(14.5, 14.3, 1.1, "#FFFFFF", hi="#FFFFFF", lo="#FFF8DC", bevel=0.0)
    # Reticle ticks N/S/E/W
    for p1, p2 in [((16, 4.4), (16, 8.4)), ((16, 23.6), (16, 27.6)), ((3.4, 16), (7.4, 16)), ((24.6, 16), (28.6, 16))]:
        c.line([p1, p2], 1.25, p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"])


def glyph_wolf_fang() -> Image.Image:
    p = pal("ranger")
    c = IconCanvas(32)
    # Twin curved ivory-amber predator fangs + crisp triple claw slash marks top-right
    for ox, oy in ((0.0, 0.0), (3.6, 2.2), (7.2, 4.4)):
        c.line(quad_bezier((15.2 + ox, 5.2 + oy), (18.4 + ox, 8.6 + oy), (20.4 + ox, 13.4 + oy), 12),
               1.25, p["base"], hi=p["peak"], lo=p["lo"])
    # Secondary rear fang
    fang2 = (
        cubic_bezier((16.2, 10.6), (21.6, 12.0), (24.6, 17.8), (23.4, 25.0))
        + list(reversed(cubic_bezier((16.2, 10.6), (17.8, 16.2), (20.0, 21.2), (23.4, 25.0))))
    )
    c.poly(fang2, "#D8CCB4", hi="#FFFDF6", lo="#8E7A5A")
    # Primary large curved wolf fang
    fang1 = (
        cubic_bezier((6.4, 7.6), (14.4, 8.2), (19.6, 16.4), (17.8, 27.0))
        + list(reversed(cubic_bezier((6.4, 7.6), (8.2, 15.8), (12.2, 22.6), (17.8, 27.0))))
    )
    c.poly(fang1, "#F7EFE0", hi="#FFFFFF", lo="#B49E7A")
    # Amber root collar band on primary fang
    c.poly([(5.6, 6.2), (12.6, 7.0), (11.8, 10.8), (6.0, 10.2)], p["base"], hi=p["peak"], lo=p["deep"])
    return c.finish(halo_color=p["halo"])


def glyph_shadow_cloak() -> Image.Image:
    p = pal("ranger")
    c = IconCanvas(32)
    # Hooded stealth ranger cowl & flowing cloak with glowing amber eyes
    cloak = [(16.0, 4.4), (23.2, 8.8), (26.6, 25.2), (21.0, 27.6), (16.0, 24.4), (11.0, 27.6), (5.4, 25.2), (8.8, 8.8)]
    c.poly(cloak, "#3A4260", hi="#66749E", lo="#1A2034")
    # Hood opening in deep shadow
    hood = [(16.0, 7.6), (20.8, 11.4), (19.6, 17.6), (16.0, 19.6), (12.4, 17.6), (11.2, 11.4)]
    c.poly(hood, "#0B0E1A", hi="#161C30", lo="#05070E", bevel=0.2)
    # Trim collar in amber
    c.line([(10.6, 18.0), (16.0, 21.0), (21.4, 18.0)], 1.6, p["base"], hi=p["peak"], lo=p["deep"])
    # Twin glowing amber eyes peering from hood shadow
    c.poly([(12.8, 13.4), (15.0, 14.2), (13.4, 14.8)], p["peak"], hi="#FFFFFF", lo=p["base"], bevel=0.0)
    c.poly([(19.2, 13.4), (17.0, 14.2), (18.6, 14.8)], p["peak"], hi="#FFFFFF", lo=p["base"], bevel=0.0)
    c.glow(16.0, 14.0, 4.5, p["base"], alpha=0.35)
    return c.finish(halo_color=p["halo"])


# --- Arcanist (5) ---
def glyph_mana_crystal() -> Image.Image:
    p = pal("arcanist")
    c = IconCanvas(32)
    c.glow(16, 16, 12.5, p["base"], alpha=0.40)
    # Main faceted amethyst crystal spire + twin orbiting shards
    c.poly([(16.0, 3.4), (21.8, 10.6), (20.2, 23.8), (16.0, 28.4), (11.8, 23.8), (10.2, 10.6)], p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(16.0, 3.4), (16.0, 28.4), (11.8, 23.8), (10.2, 10.6)], p["hi"], hi="#FFFFFF", lo=p["base"], alpha=0.55, bevel=0.2)
    c.poly([(16.0, 3.4), (21.8, 10.6), (16.0, 13.0)], "#FFFFFF", hi="#FFFFFF", lo=p["peak"], alpha=0.50, bevel=0.0)
    # Orbiting mini crystals
    c.poly([(6.8, 13.6), (8.6, 16.4), (6.8, 19.2), (5.0, 16.4)], p["hi"], hi="#FFFFFF", lo=p["lo"])
    c.poly([(25.2, 12.6), (27.0, 15.4), (25.2, 18.2), (23.4, 15.4)], p["hi"], hi="#FFFFFF", lo=p["lo"])
    c.sparkle(16.0, 9.4, 2.6, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_alpha=0.38)


def glyph_arcane_orb() -> Image.Image:
    p = pal("arcanist")
    c = IconCanvas(32)
    c.glow(16, 16, 13.0, p["base"], alpha=0.42)
    # Back tilted orbit ring
    c.ellipse_ring(16, 16, 12.4, 4.6, 1.4, -28.0, p["lo"], hi=p["hi"], lo=p["deep"])
    # Luminous arcane crystal focus orb
    c.circle(16, 16, 7.6, p["base"], hi=p["peak"], lo=p["deep"])
    c.glow(13.8, 13.4, 5.2, "#FFFFFF", alpha=0.55)
    # Front crossing orbit ring
    c.ellipse_ring(16, 16, 12.4, 4.6, 1.45, 28.0, p["hi"], hi="#FFFFFF", lo=p["base"])
    c.sparkle(24.6, 10.8, 2.4, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_alpha=0.38)


def glyph_spell_haste() -> Image.Image:
    p = pal("arcanist")
    c = IconCanvas(32)
    c.glow(16, 16, 11.5, p["base"], alpha=0.36)
    # Arcane hourglass framed by rapid violet motion-halo & lightning bolt
    c.line(arc_pts(16, 16, 11.8, 11.8, -60, 120, 18), 1.4, p["hi"], hi=p["peak"], lo=p["lo"])
    c.line(arc_pts(16, 16, 11.8, 11.8, 120, 300, 18), 1.4, p["base"], hi=p["hi"], lo=p["deep"])
    # Twin speed-lightning bolt / hourglass core
    bolt = [(19.4, 4.2), (10.6, 16.2), (16.4, 16.2), (12.6, 27.8), (22.0, 14.4), (16.2, 14.4)]
    c.poly(bolt, p["hi"], hi="#FFFFFF", lo=p["base"])
    c.sparkle(16.0, 15.2, 2.4, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_alpha=0.36)


def glyph_elemental_triad() -> Image.Image:
    p = pal("arcanist")
    c = IconCanvas(32)
    # Connecting arcane triangle
    tri = [(16.0, 7.6), (23.6, 21.8), (8.4, 21.8)]
    c.line(tri + [tri[0]], 1.5, p["hi"], hi=p["peak"], lo=p["lo"])
    # Top: Fire flame coral-orange
    c.glow(16.0, 8.2, 6.2, "#FF7A45", alpha=0.38)
    c.poly([(16.0, 3.4), (19.8, 9.0), (16.0, 12.6), (12.2, 9.0)], "#FF7A45", hi="#FFF0B8", lo="#9E2B14")
    # Bottom-left: Frost crystal ice-cyan
    c.glow(8.8, 21.6, 6.2, "#62D8FF", alpha=0.38)
    c.poly(star_pts(8.8, 21.6, 4.8, 2.2, 6, -90.0), "#62D8FF", hi="#FFFFFF", lo="#1E6C9E")
    # Bottom-right: Storm lightning violet-gold
    c.glow(23.2, 21.6, 6.2, "#C98CFF", alpha=0.38)
    c.circle(23.2, 21.6, 4.2, p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(24.2, 18.2), (21.2, 21.8), (23.4, 21.8), (22.2, 25.0), (25.4, 21.2), (23.2, 21.2)], "#FFF4A8", hi="#FFFFFF", lo="#D49A22")
    return c.finish(halo_color=p["halo"])


def glyph_void_sigil() -> Image.Image:
    p = pal("arcanist")
    c = IconCanvas(32)
    c.glow(16, 16, 13.0, p["base"], alpha=0.45)
    # Eldritch eclipsed void-ring with vertical slit-eye & floating runic crown
    c.ring(16, 16, 11.8, 9.2, p["base"], hi=p["peak"], lo=p["deep"])
    c.circle(16, 16, 8.6, "#120922", hi="#26144A", lo="#06030D", bevel=0.2)
    # Glowing eldritch eye aperture
    eye = (
        cubic_bezier((8.8, 16.0), (12.4, 11.4), (19.6, 11.4), (23.2, 16.0))
        + list(reversed(cubic_bezier((8.8, 16.0), (12.4, 20.6), (19.6, 20.6), (23.2, 16.0))))
    )
    c.poly(eye, p["hi"], hi="#FFFFFF", lo=p["base"])
    c.poly([(16.0, 12.2), (17.4, 16.0), (16.0, 19.8), (14.6, 16.0)], "#0D061A", hi="#241046", lo="#040208", bevel=0.1)
    for deg in (0, 90, 180, 270):
        px, py = polar(16, 16, 12.6, deg)
        c.circle(px, py, 1.3, p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"], halo_alpha=0.40)


# --- Engineer (5) ---
def glyph_brass_cog() -> Image.Image:
    p = pal("engineer")
    c = IconCanvas(32)
    # Large copper-brass gear bottom-left + meshed smaller pinion top-right
    for k in range(8):
        t = rot_pts([(11.6, 10.6), (14.0, 10.6), (14.4, 13.4), (11.2, 13.4)], k * 45.0, 12.8, 19.2)
        c.poly(t, p["base"], hi=p["peak"], lo=p["deep"])
    c.ring(12.8, 19.2, 6.4, 3.0, p["base"], hi=p["peak"], lo=p["deep"])
    c.circle(12.8, 19.2, 2.2, NEXUS_GOLD, hi="#FFFFFF", lo=DEEP_GOLD)

    for k in range(6):
        t = rot_pts([(21.0, 5.4), (23.0, 5.4), (23.4, 7.8), (20.6, 7.8)], k * 60.0 + 15.0, 22.0, 11.4)
        c.poly(t, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.ring(22.0, 11.4, 4.4, 2.0, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.circle(22.0, 11.4, 1.5, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    return c.finish(halo_color=p["halo"])


def glyph_kinetic_piston() -> Image.Image:
    p = pal("engineer")
    c = IconCanvas(32)
    # Diagonal mechanical piston housing + extending steel rod + brass strike head
    # Housing bottom-left
    body = rot_pts([(11.4, 15.2), (20.6, 15.2), (20.6, 26.2), (11.4, 26.2)], 42.0)
    c.poly(body, p["base"], hi=p["peak"], lo=p["deep"])
    # Extending polished piston rod
    rod = rot_pts([(14.4, 8.0), (17.6, 8.0), (17.6, 16.0), (14.4, 16.0)], 42.0)
    c.poly(rod, SILVER_MID, hi="#FFFFFF", lo=SILVER_LO)
    # Broad strike plate head top-right
    head = rot_pts([(9.4, 4.6), (22.6, 4.6), (22.6, 8.4), (9.4, 8.4)], 42.0)
    c.poly(head, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    # Kinetic glow stripe on housing
    glow_bar = rot_pts([(13.0, 19.4), (19.0, 19.4), (19.0, 21.8), (13.0, 21.8)], 42.0)
    c.poly(glow_bar, "#96E8FF", hi="#FFFFFF", lo="#2B72A8")
    return c.finish(halo_color=p["halo"])


def glyph_wrench_reach() -> Image.Image:
    p = pal("engineer")
    c = IconCanvas(32)
    # Crisp open-jaw brass/steel spanner wrench SW -> NE + extending golden reach rays
    # Shaft
    handle = rot_pts([(14.0, 12.6), (18.0, 12.6), (17.6, 27.2), (14.4, 27.2)], 42.0)
    c.poly(handle, p["base"], hi=p["peak"], lo=p["deep"])
    # Classic open C-shaped spanner head drawn explicitly as a bold polygon (clean bevel!)
    jaw_local = [
        (10.0, 8.2), (11.6, 4.2), (13.8, 4.2), (13.8, 9.6),
        (18.2, 9.6), (18.2, 4.2), (20.4, 4.2), (22.0, 8.2),
        (20.2, 13.2), (11.8, 13.2),
    ]
    c.poly(rot_pts(jaw_local, 42.0), SILVER_MID, hi="#FFFFFF", lo=SILVER_LO)
    # Pommel hole accent
    pom = rot_pts([(16.0, 25.2)], 42.0)[0]
    c.circle(pom[0], pom[1], 1.15, "#1A120A", hi="#3A2816", lo="#0A0602", bevel=0.1)
    # Extending golden reach arcs radiating from wrench jaw
    c.line(arc_pts(22.4, 9.4, 5.0, 5.0, -78, 12, 12), 1.35, NEXUS_GOLD, hi="#FFFFFF", lo=p["base"])
    c.line(arc_pts(22.4, 9.4, 7.8, 7.8, -72, 6, 12), 1.15, p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"])


def glyph_steam_turbine() -> Image.Image:
    p = pal("engineer")
    c = IconCanvas(32)
    # Pinwheel 6-blade copper turbine rotor with bright steam sheen
    c.ring(16, 16, 12.2, 10.6, p["lo"], hi=p["hi"], lo=p["deep"])
    for k in range(6):
        blade = rot_pts([(16.0, 16.0), (18.6, 10.6), (17.0, 5.8), (13.4, 7.2), (14.2, 12.8)], k * 60.0)
        c.poly(blade, p["base"], hi=p["peak"], lo=p["deep"])
    c.circle(16, 16, 3.8, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    c.circle(16, 16, 1.8, p["peak"], hi="#FFFFFF", lo=p["base"])
    return c.finish(halo_color=p["halo"])


def glyph_overclock_core() -> Image.Image:
    p = pal("engineer")
    c = IconCanvas(32)
    c.glow(16, 16, 13.0, "#FFCC66", alpha=0.45)
    # Copper dynamo coils framing an incandescent plasma-gold reactor core
    for deg in (0, 90, 180, 270):
        coil = rot_pts([(13.4, 3.6), (18.6, 3.6), (17.8, 8.4), (14.2, 8.4)], deg)
        c.poly(coil, p["base"], hi=p["peak"], lo=p["deep"])
    c.ring(16, 16, 9.6, 7.2, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.circle(16, 16, 6.8, "#FFAF38", hi="#FFF9CC", lo="#B84B14")
    c.poly(star_pts(16, 16, 5.6, 2.2, 4, -45.0), "#FFFFFF", hi="#FFFFFF", lo=NEXUS_GOLD)
    c.sparkle(16, 16, 3.2, "#FFFFFF")
    return c.finish(halo_color=p["halo"], halo_alpha=0.40)


# --- Miner (5) ---
def glyph_ore_pickaxe() -> Image.Image:
    p = pal("miner")
    c = IconCanvas(32)
    # Clean bold diagonal mining pickaxe
    c.line([(6.2, 25.8), (22.4, 9.6)], 2.5, WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    curve = quad_bezier((6.8, 8.0), (19.6, 6.2), (24.4, 21.4), 22)
    widths = [1.5 + 2.8 * math.sin(math.pi * i / (len(curve) - 1)) for i in range(len(curve))]
    c.poly(thick_ribbon(curve, 1.5, widths=widths), p["base"], hi=p["peak"], lo=p["deep"])
    c.poly(rot_pts([(17.2, 8.6), (21.8, 8.6), (21.8, 13.0), (17.2, 13.0)], 45.0, 19.5, 10.8),
           SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    return c.finish(halo_color=p["halo"])


def glyph_fortune_gem() -> Image.Image:
    p = pal("miner")
    c = IconCanvas(32)
    c.glow(16, 16, 12.5, p["base"], alpha=0.40)
    # Radiant multifaceted emerald-gold diamond gem with twin sparkles
    outer = [(10.2, 6.6), (21.8, 6.6), (27.4, 13.4), (16.0, 26.8), (4.6, 13.4)]
    c.poly(outer, p["base"], hi=p["peak"], lo=p["deep"])
    # Crown & facet highlights
    c.poly([(10.2, 6.6), (21.8, 6.6), (20.2, 13.4), (11.8, 13.4)], p["peak"], hi="#FFFFFF", lo=p["hi"])
    c.poly([(11.8, 13.4), (20.2, 13.4), (16.0, 26.8)], p["hi"], hi=p["peak"], lo=p["lo"])
    c.poly([(10.2, 6.6), (11.8, 13.4), (4.6, 13.4)], "#FFFFFF", hi="#FFFFFF", lo=p["peak"], alpha=0.55, bevel=0.0)
    c.sparkle(23.6, 7.6, 2.8, "#FFFFFF")
    c.sparkle(8.2, 22.8, 2.0, p["peak"])
    return c.finish(halo_color=p["halo"], halo_alpha=0.36)


def glyph_lantern_helm() -> Image.Image:
    p = pal("miner")
    c = IconCanvas(32)
    # Soft warm headlamp light cone beaming right
    c.poly([(19.6, 13.6), (29.0, 8.2), (29.0, 21.8), (19.6, 17.2)], NEXUS_GOLD, hi="#FFFFFF", lo=p["base"], alpha=0.48, bevel=0.0)
    # Domed miner's hard hat with top crown ridge
    dome = arc_pts(14.0, 20.0, 9.6, 9.6, 180, 360, 24) + [(25.6, 21.8), (3.4, 21.8)]
    c.poly(dome, p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(12.2, 9.0), (15.8, 9.0), (16.4, 20.4), (11.6, 20.4)], p["hi"], hi=p["peak"], lo=p["lo"])
    c.poly([(3.8, 20.8), (26.0, 20.8), (25.2, 23.4), (4.6, 23.4)], p["lo"], hi=p["hi"], lo=p["deep"])
    # Headlamp mount + blazing bulb
    c.poly([(17.0, 12.6), (21.6, 13.0), (21.6, 18.2), (17.0, 18.6)], SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.circle(20.6, 15.6, 2.1, "#FFFFFF", hi="#FFFFFF", lo=NEXUS_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_bedrock_drill() -> Image.Image:
    p = pal("miner")
    c = IconCanvas(32)
    # Heavy conical rock-auger drill descending into fractured slate stone
    c.poly([(8.8, 4.4), (23.2, 4.4), (22.4, 9.4), (9.6, 9.4)], SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly([(10.4, 9.4), (21.6, 9.4), (16.0, 26.8)], p["base"], hi=p["peak"], lo=p["deep"])
    # Spiral flute bands
    for y in (12.0, 15.6, 19.2, 22.4):
        w = (26.8 - y) * 0.34
        c.line([(16.0 - w, y - 0.9), (16.0 + w, y + 0.9)], 1.5, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    # Stone shatter sparks at tip
    c.line([(9.6, 24.4), (6.0, 26.6)], 1.4, p["hi"], hi=p["peak"], lo=p["lo"])
    c.line([(22.4, 24.4), (26.0, 26.6)], 1.4, p["hi"], hi=p["peak"], lo=p["lo"])
    c.sparkle(16.0, 26.4, 2.6, "#FFFFFF")
    return c.finish(halo_color=p["halo"])


def glyph_crystal_vein() -> Image.Image:
    p = pal("miner")
    c = IconCanvas(32)
    c.glow(16, 15, 11.5, p["base"], alpha=0.35)
    # Three angular crystal spires erupting from dark ore matrix
    # Left spire
    c.poly([(9.2, 23.8), (6.4, 12.6), (9.8, 9.2), (13.4, 14.0), (13.6, 23.8)], p["lo"], hi=p["hi"], lo=p["deep"])
    # Right spire
    c.poly([(18.4, 23.8), (19.0, 13.0), (23.6, 9.8), (26.0, 14.6), (22.8, 23.8)], p["base"], hi=p["peak"], lo=p["lo"])
    # Center tall spire
    c.poly([(12.2, 24.2), (12.4, 9.8), (16.0, 4.4), (19.6, 9.8), (19.8, 24.2)], p["hi"], hi="#FFFFFF", lo=p["base"])
    # Dark stone base rock
    c.poly([(5.6, 23.4), (11.0, 21.4), (21.0, 21.4), (26.4, 23.4), (24.4, 27.6), (7.6, 27.6)], "#4A5266", hi="#707B94", lo="#222634")
    c.sparkle(16.0, 8.0, 2.4, "#FFFFFF")
    return c.finish(halo_color=p["halo"])


# --- Explorer (5) ---
def glyph_compass_rose() -> Image.Image:
    p = pal("explorer")
    c = IconCanvas(32)
    c.ring(16, 16, 11.4, 9.6, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly(star_pts(16, 16, 9.6, 3.2, 4, -45.0), SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly(star_pts(16, 16, 13.4, 3.4, 4, -90.0), SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    # Rose-coral North pointer
    c.poly([(16.0, 2.6), (18.4, 13.6), (16.0, 16.0), (13.6, 13.6)], p["base"], hi=p["peak"], lo=p["lo"])
    c.circle(16, 16, 2.2, NEXUS_GOLD, hi="#FFFFFF", lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_winged_boot() -> Image.Image:
    p = pal("explorer")
    c = IconCanvas(32)
    # Stylized traveler's boot with swept rose-coral ankle wing
    boot = [
        (11.4, 9.6), (18.8, 9.6), (18.6, 19.6), (26.6, 21.2), (27.0, 25.4),
        (9.6, 25.4), (9.6, 21.0), (11.2, 18.2),
    ]
    c.poly(boot, WOOD_HI, hi="#EBBF88", lo=WOOD_LO)
    c.poly([(10.6, 9.0), (19.6, 9.0), (19.4, 12.2), (10.8, 12.2)], p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(9.4, 24.4), (27.0, 24.4), (27.0, 26.4), (9.4, 26.4)], "#363E52", hi="#5A6684", lo="#181C28")
    # Swept multi-feather wing streaming left-upward from ankle
    wing = [(13.0, 17.6), (4.6, 10.0), (4.2, 13.0), (8.2, 16.0), (4.8, 16.2), (8.6, 19.0), (5.8, 19.6), (12.4, 21.2)]
    c.poly(wing, p["hi"], hi=p["peak"], lo=p["base"])
    return c.finish(halo_color=p["halo"])


def glyph_feather_fall() -> Image.Image:
    p = pal("explorer")
    c = IconCanvas(32)
    # Graceful curved rose-coral plume feather + floating wind ribbons
    vane = (
        cubic_bezier((8.2, 24.0), (7.6, 11.8), (15.4, 5.2), (25.2, 5.4))
        + list(reversed(cubic_bezier((8.2, 24.0), (18.4, 21.6), (23.4, 14.8), (25.2, 5.4))))
    )
    c.poly(vane, p["base"], hi=p["peak"], lo=p["deep"])
    # Cut a classic feather barb notch
    c.cut_poly([(18.8, 15.6), (23.6, 14.4), (22.0, 17.8)])
    # Curved white-gold rachis quill shaft
    c.line(quad_bezier((5.6, 26.6), (14.4, 16.4), (23.4, 7.2), 18), 1.5, "#FFF6F0", hi="#FFFFFF", lo=p["hi"])
    # Soft drifting air stream curls
    c.line(quad_bezier((14.0, 25.4), (20.4, 26.8), (26.4, 22.8), 14), 1.25, STARLIGHT, hi="#FFFFFF", lo=SILVER_LO)
    c.line(quad_bezier((4.6, 12.2), (7.4, 7.4), (12.4, 5.6), 14), 1.15, STARLIGHT, hi="#FFFFFF", lo=SILVER_LO)
    return c.finish(halo_color=p["halo"])


def glyph_trident_tide() -> Image.Image:
    p = pal("explorer")
    c = IconCanvas(32)
    # Three-pronged marine trident riding a curling sea-wave arc
    c.line([(16.0, 7.2), (16.0, 26.6)], 2.1, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    # Prongs
    c.poly([(16.0, 3.6), (18.4, 9.2), (16.0, 8.0), (13.6, 9.2)], p["hi"], hi=p["peak"], lo=p["base"])
    c.line([(9.6, 7.6), (9.6, 14.0), (22.4, 14.0), (22.4, 7.6)], 1.9, p["base"], hi=p["peak"], lo=p["deep"])
    c.poly([(9.6, 5.0), (11.6, 9.4), (7.6, 9.4)], p["hi"], hi=p["peak"], lo=p["base"])
    c.poly([(22.4, 5.0), (24.4, 9.4), (20.4, 9.4)], p["hi"], hi=p["peak"], lo=p["base"])
    # Curling luminous aqua-rose wave crest at base
    wave = cubic_bezier((5.4, 25.4), (10.6, 19.6), (18.4, 27.6), (26.6, 21.8))
    c.line(wave, 2.3, "#6AD8F5", hi="#E8FCFF", lo="#246B94")
    return c.finish(halo_color=p["halo"])


def glyph_saddle_spur() -> Image.Image:
    p = pal("explorer")
    c = IconCanvas(32)
    # Sculpted rider's leather saddle silhouette + gleaming rose-gold star-rowel spur
    saddle = [
        (5.4, 10.6), (9.6, 12.8), (15.4, 13.8), (21.2, 11.4), (24.4, 8.2),
        (25.6, 12.6), (22.6, 18.2), (17.6, 20.6), (14.4, 20.6), (10.4, 18.8), (6.4, 14.4),
    ]
    c.poly(saddle, WOOD_HI, hi="#ECC28A", lo=WOOD_LO)
    # Rose-coral saddle blanket trim underneath
    c.poly([(6.4, 14.4), (10.8, 18.6), (17.6, 20.4), (22.4, 17.8), (21.6, 21.8), (15.4, 23.2), (8.4, 20.6)],
           p["base"], hi=p["peak"], lo=p["deep"])
    # Stirrup strap & iron ring hanging below
    c.line([(13.8, 18.6), (13.8, 24.4)], 1.6, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.ring(13.8, 25.4, 2.8, 1.4, SILVER_HI, hi="#FFFFFF", lo=SILVER_LO)
    # Gleaming 6-point star-rowel spur emblem bottom-right
    c.poly(star_pts(23.2, 23.4, 5.0, 2.0, 6, -90.0), p["hi"], hi="#FFFFFF", lo=p["lo"])
    c.circle(23.2, 23.4, 1.5, NEXUS_GOLD, hi="#FFFFFF", lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"])


# --- Artisan (5) ---
def glyph_forge_anvil() -> Image.Image:
    p = pal("artisan")
    c = IconCanvas(32)
    anvil = [
        (3.8, 12.6), (10.2, 10.6), (27.4, 10.6), (27.8, 15.2), (22.6, 17.4),
        (21.2, 21.8), (25.6, 24.4), (25.6, 27.2), (6.8, 27.2), (6.8, 24.4),
        (11.4, 21.8), (10.2, 17.4), (5.0, 15.2),
    ]
    c.poly(anvil, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.poly([(10.0, 10.6), (27.2, 10.6), (27.2, 13.0), (10.0, 13.0)], p["base"], hi=p["peak"], lo=p["lo"])
    c.sparkle(18.0, 8.2, 2.8, p["peak"])
    c.sparkle(12.2, 7.2, 1.8, NEXUS_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_hammer_repair() -> Image.Image:
    p = pal("artisan")
    c = IconCanvas(32)
    # Crossed blacksmith hammer & glowing repair tongs/wrench with central mend-spark
    # Forging tongs/wrench NW -> SE
    c.line([(8.6, 8.6), (23.8, 23.8)], 2.2, SILVER_MID, hi=SILVER_HI, lo=SILVER_LO)
    c.circle(23.8, 23.8, 3.6, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.circle(23.8, 23.8, 1.5, "#161B2B", hi="#2A3248", lo="#0A0D16", bevel=0.1)
    # Blacksmith hammer SW -> NE
    c.line([(6.8, 25.2), (20.2, 11.8)], 2.5, WOOD_HI, hi="#ECC088", lo=WOOD_LO)
    head = rot_pts([(13.8, 5.8), (25.6, 5.8), (24.8, 12.0), (14.6, 12.0)], 45.0, 19.7, 9.0)
    c.poly(head, p["base"], hi=p["peak"], lo=p["deep"])
    # Radiant teal mend-spark at crossing
    c.sparkle(14.8, 16.2, 3.8, p["peak"])
    return c.finish(halo_color=p["halo"])


def glyph_emerald_coin() -> Image.Image:
    p = pal("artisan")
    c = IconCanvas(32)
    c.glow(16, 16, 12.0, p["base"], alpha=0.34)
    # Octagonal guild trade coin with teal-emerald inlaid star
    c.poly(reg_poly(16, 16, 12.0, 8, 22.5), WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly(reg_poly(16, 16, 9.2, 8, 22.5), p["base"], hi=p["peak"], lo=p["deep"])
    c.poly(star_pts(16, 16, 5.8, 2.4, 4, -90.0), NEXUS_GOLD, hi="#FFFFFF", lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_four_leaf_luck() -> Image.Image:
    p = pal("artisan")
    c = IconCanvas(32)
    c.glow(16, 15, 11.5, p["base"], alpha=0.34)
    # Curved stem
    c.line(quad_bezier((16.0, 16.5), (15.4, 23.0), (11.6, 27.4), 14), 1.8, p["lo"], hi=p["hi"], lo=p["deep"])
    # Four symmetrical heart-petals at diagonals
    for deg in (-45, 45, 135, 225):
        px, py = polar(16.0, 15.0, 5.6, deg)
        c.circle(px, py, 4.4, p["base"], hi=p["peak"], lo=p["deep"])
    c.circle(16.0, 15.0, 2.4, p["peak"], hi="#FFFFFF", lo=p["base"])
    c.sparkle(16.0, 15.0, 2.6, NEXUS_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_masterwork_crown() -> Image.Image:
    p = pal("artisan")
    c = IconCanvas(32)
    c.glow(16, 15, 11.5, WARM_GOLD, alpha=0.34)
    # Three-spired artisan coronet inlaid with radiant teal masterwork gemstone
    crown = [
        (5.4, 23.4), (4.6, 11.4), (10.6, 16.6), (16.0, 7.6),
        (21.4, 16.6), (27.4, 11.4), (26.6, 23.4),
    ]
    c.poly(crown, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.poly([(5.6, 22.0), (26.4, 22.0), (26.4, 25.4), (5.6, 25.4)], p["base"], hi=p["peak"], lo=p["deep"])
    # Jewel finials & central teal diamond
    for x, y in ((4.6, 10.6), (16.0, 6.8), (27.4, 10.6)):
        c.circle(x, y, 1.7, p["peak"], hi="#FFFFFF", lo=p["base"])
    c.poly(reg_poly(16.0, 18.0, 3.0, 4, 0.0), p["hi"], hi="#FFFFFF", lo=p["lo"])
    return c.finish(halo_color=p["halo"])


# --- Scholar (5) ---
def glyph_open_tome() -> Image.Image:
    p = pal("scholar")
    c = IconCanvas(32)
    # Open illuminated ledger / spellbook
    c.poly([(4.2, 10.2), (16.0, 13.4), (27.8, 10.2), (26.6, 24.4), (16.0, 26.8), (5.4, 24.4)], p["lo"], hi=p["base"], lo=p["deep"])
    c.poly([(6.0, 8.6), (15.4, 11.8), (15.4, 23.6), (6.6, 21.6)], "#EFF6FC", hi="#FFFFFF", lo="#A6C2DC")
    c.poly([(26.0, 8.6), (16.6, 11.8), (16.6, 23.6), (25.4, 21.6)], "#DCEAF7", hi="#F8FCFF", lo="#94B2D0")
    for y in (13.4, 16.4, 19.4):
        c.line([(8.2, y - 0.8), (13.4, y + 0.6)], 1.0, p["base"], hi=p["peak"], lo=p["lo"])
        c.line([(18.6, y + 0.6), (23.8, y - 0.8)], 1.0, p["base"], hi=p["peak"], lo=p["lo"])
    c.poly([(15.2, 12.0), (16.8, 12.0), (16.8, 27.4), (16.0, 25.8), (15.2, 27.4)], WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_enchant_quill() -> Image.Image:
    p = pal("scholar")
    c = IconCanvas(32)
    c.glow(18, 12, 10.5, p["base"], alpha=0.35)
    # Elegant sky-cyan feathered writing quill + shimmering ink trail
    plume = (
        cubic_bezier((9.4, 22.8), (9.8, 11.2), (17.2, 5.4), (25.8, 5.2))
        + list(reversed(cubic_bezier((9.4, 22.8), (19.0, 19.8), (24.0, 13.8), (25.8, 5.2))))
    )
    c.poly(plume, p["base"], hi=p["peak"], lo=p["deep"])
    c.line(quad_bezier((6.0, 26.2), (14.6, 16.4), (23.8, 7.2), 16), 1.45, "#FFFFFF", hi="#FFFFFF", lo=p["hi"])
    # Nib tip in gold + glowing enchant curve
    c.poly([(5.2, 27.0), (8.2, 25.6), (6.6, 24.0)], WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.line(quad_bezier((8.8, 27.2), (16.4, 27.6), (24.4, 24.4), 16), 1.35, p["peak"], hi="#FFFFFF", lo=p["base"])
    c.sparkle(22.6, 24.6, 2.4, NEXUS_GOLD)
    return c.finish(halo_color=p["halo"])


def glyph_xp_orb() -> Image.Image:
    p = pal("scholar")
    c = IconCanvas(32)
    c.glow(16, 16, 13.0, "#88F59C", alpha=0.40)
    # Radiant layered experience orb (lime-cyan luminescence + starlight halo)
    c.circle(16, 16, 9.6, p["base"], hi=p["peak"], lo=p["deep"])
    c.circle(16, 16, 6.8, "#7DF29E", hi="#E8FFE4", lo="#2B9E68")
    c.circle(14.2, 13.8, 3.0, "#FFFFFF", hi="#FFFFFF", lo="#C8FFDC", alpha=0.85, bevel=0.0)
    c.sparkle(24.8, 7.4, 2.6, "#FFF8B0")
    c.sparkle(7.4, 24.4, 2.0, p["peak"])
    return c.finish(halo_color=p["halo"], halo_alpha=0.38)


def glyph_astrolabe_ring() -> Image.Image:
    p = pal("scholar")
    c = IconCanvas(32)
    c.glow(16, 16, 11.5, p["base"], alpha=0.32)
    # Intersecting celestial armillary sphere rings + polar axis pin
    c.line([(16.0, 3.6), (16.0, 28.4)], 1.4, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.ring(16, 16, 11.2, 9.6, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    c.ellipse_ring(16, 16, 10.8, 4.4, 1.5, -24.0, p["hi"], hi=p["peak"], lo=p["lo"])
    c.ellipse_ring(16, 16, 4.6, 10.4, 1.4, 12.0, p["base"], hi=p["hi"], lo=p["deep"])
    c.circle(16, 16, 2.4, "#FFFFFF", hi="#FFFFFF", lo=p["hi"])
    return c.finish(halo_color=p["halo"])


def glyph_celestial_eye() -> Image.Image:
    p = pal("scholar")
    c = IconCanvas(32)
    c.glow(16, 16, 12.5, p["base"], alpha=0.38)
    # Radiating astronomical rays top & bottom
    for deg in (-125, -90, -55, 55, 90, 125):
        p1 = polar(16, 16, 8.6, deg)
        p2 = polar(16, 16, 12.8, deg)
        c.line([p1, p2], 1.25, WARM_GOLD, hi=NEXUS_GOLD, lo=DEEP_GOLD)
    # Almond astronomical eye
    eye = (
        cubic_bezier((4.2, 16.0), (10.2, 8.8), (21.8, 8.8), (27.8, 16.0))
        + list(reversed(cubic_bezier((4.2, 16.0), (10.2, 23.2), (21.8, 23.2), (27.8, 16.0))))
    )
    c.poly(eye, "#132238", hi="#243F66", lo="#09101C", stroke_color=p["hi"], stroke_w=1.45)
    c.circle(16, 16, 4.8, p["base"], hi=p["peak"], lo=p["deep"])
    c.poly(star_pts(16, 16, 3.4, 1.3, 4, -90.0), "#FFFFFF", hi="#FFFFFF", lo=p["peak"])
    return c.finish(halo_color=p["halo"], halo_alpha=0.36)


# ---------------------------------------------------------------------------
# Master Registry (96 Canonical PNGs per w10_tree_arch.md §7)
# ---------------------------------------------------------------------------
def build_registry() -> dict[str, Callable[[], Image.Image]]:
    reg: dict[str, Callable[[], Image.Image]] = {
        "nexus_origin.png": draw_nexus_origin,
        # 10 Branch Emblems
        "branch_vanguard.png": draw_branch_vanguard,
        "branch_sentinel.png": draw_branch_sentinel,
        "branch_alchemist.png": draw_branch_alchemist,
        "branch_ranger.png": draw_branch_ranger,
        "branch_arcanist.png": draw_branch_arcanist,
        "branch_engineer.png": draw_branch_engineer,
        "branch_miner.png": draw_branch_miner,
        "branch_explorer.png": draw_branch_explorer,
        "branch_artisan.png": draw_branch_artisan,
        "branch_scholar.png": draw_branch_scholar,
        # 10 Cross-Branch Bridge Crests
        "bridge_vanguard_engineer.png": draw_bridge_vanguard_engineer,
        "bridge_engineer_miner.png": draw_bridge_engineer_miner,
        "bridge_miner_explorer.png": draw_bridge_miner_explorer,
        "bridge_explorer_artisan.png": draw_bridge_explorer_artisan,
        "bridge_artisan_scholar.png": draw_bridge_artisan_scholar,
        "bridge_scholar_arcanist.png": draw_bridge_scholar_arcanist,
        "bridge_arcanist_ranger.png": draw_bridge_arcanist_ranger,
        "bridge_ranger_alchemist.png": draw_bridge_ranger_alchemist,
        "bridge_alchemist_sentinel.png": draw_bridge_alchemist_sentinel,
        "bridge_sentinel_vanguard.png": draw_bridge_sentinel_vanguard,
        # 50 Curated Skill Glyphs
        "glyph_greatsword.png": glyph_greatsword,
        "glyph_battleaxe.png": glyph_battleaxe,
        "glyph_mace_smash.png": glyph_mace_smash,
        "glyph_armor_crack.png": glyph_armor_crack,
        "glyph_blood_fury.png": glyph_blood_fury,
        "glyph_tower_shield.png": glyph_tower_shield,
        "glyph_iron_plate.png": glyph_iron_plate,
        "glyph_heart_bastion.png": glyph_heart_bastion,
        "glyph_anvil_stance.png": glyph_anvil_stance,
        "glyph_thorns_aegis.png": glyph_thorns_aegis,
        "glyph_elixir_vial.png": glyph_elixir_vial,
        "glyph_vital_leaf.png": glyph_vital_leaf,
        "glyph_antidote_drop.png": glyph_antidote_drop,
        "glyph_golden_chalice.png": glyph_golden_chalice,
        "glyph_transmute_star.png": glyph_transmute_star,
        "glyph_recurve_bow.png": glyph_recurve_bow,
        "glyph_crossbow_bolt.png": glyph_crossbow_bolt,
        "glyph_hawk_eye.png": glyph_hawk_eye,
        "glyph_wolf_fang.png": glyph_wolf_fang,
        "glyph_shadow_cloak.png": glyph_shadow_cloak,
        "glyph_mana_crystal.png": glyph_mana_crystal,
        "glyph_arcane_orb.png": glyph_arcane_orb,
        "glyph_spell_haste.png": glyph_spell_haste,
        "glyph_elemental_triad.png": glyph_elemental_triad,
        "glyph_void_sigil.png": glyph_void_sigil,
        "glyph_brass_cog.png": glyph_brass_cog,
        "glyph_kinetic_piston.png": glyph_kinetic_piston,
        "glyph_wrench_reach.png": glyph_wrench_reach,
        "glyph_steam_turbine.png": glyph_steam_turbine,
        "glyph_overclock_core.png": glyph_overclock_core,
        "glyph_ore_pickaxe.png": glyph_ore_pickaxe,
        "glyph_fortune_gem.png": glyph_fortune_gem,
        "glyph_lantern_helm.png": glyph_lantern_helm,
        "glyph_bedrock_drill.png": glyph_bedrock_drill,
        "glyph_crystal_vein.png": glyph_crystal_vein,
        "glyph_compass_rose.png": glyph_compass_rose,
        "glyph_winged_boot.png": glyph_winged_boot,
        "glyph_feather_fall.png": glyph_feather_fall,
        "glyph_trident_tide.png": glyph_trident_tide,
        "glyph_saddle_spur.png": glyph_saddle_spur,
        "glyph_forge_anvil.png": glyph_forge_anvil,
        "glyph_hammer_repair.png": glyph_hammer_repair,
        "glyph_emerald_coin.png": glyph_emerald_coin,
        "glyph_four_leaf_luck.png": glyph_four_leaf_luck,
        "glyph_masterwork_crown.png": glyph_masterwork_crown,
        "glyph_open_tome.png": glyph_open_tome,
        "glyph_enchant_quill.png": glyph_enchant_quill,
        "glyph_xp_orb.png": glyph_xp_orb,
        "glyph_astrolabe_ring.png": glyph_astrolabe_ring,
        "glyph_celestial_eye.png": glyph_celestial_eye,
    }
    # 25 Tier Frames (5 tiers x 5 states, 48x48)
    for tier in TIERS:
        for state in FRAME_STATES:
            fname = f"frame_{tier}{state}.png"
            reg[fname] = (lambda t=tier, s=state: make_frame(t, s))  # type: ignore[misc]
    return reg


def collect_referenced_textures() -> set[str]:
    """Scan generated Puffish configs & constellation_meta.json for all oalgocraft:textures/gui/skills/*.png refs."""
    prefix = "oalgocraft:textures/gui/skills/"
    refs: set[str] = set()

    def _walk(obj: object) -> None:
        if isinstance(obj, str):
            if obj.startswith(prefix):
                refs.add(obj[len(prefix):])
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for v in obj:
                _walk(v)

    for fname in ("category.json", "definitions.json", "constellation_meta.json"):
        p = CLASSES_DIR / fname
        if p.is_file():
            _walk(json.loads(p.read_text(encoding="utf-8")))
    return refs


def _read_png_stdlib(path: Path) -> tuple[int, int, int, int, list[int]]:
    """Pure-stdlib RGBA PNG reader returning (width, height, bit_depth, color_type, alpha_bytes)."""
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("bad PNG signature")
    pos = 8
    w = h = bd = ct = 0
    idat = bytearray()
    while pos + 8 <= len(raw):
        ln, tag = struct.unpack(">I4s", raw[pos:pos + 8])
        pos += 8
        chunk = raw[pos:pos + ln]
        crc_got, = struct.unpack(">I", raw[pos + ln:pos + ln + 4])
        if (zlib.crc32(tag + chunk) & 0xFFFFFFFF) != crc_got:
            raise ValueError(f"bad CRC in {tag!r}")
        pos += ln + 4
        if tag == b"IHDR":
            w, h, bd, ct = struct.unpack(">IIBB", chunk[:10])
        elif tag == b"IDAT":
            idat.extend(chunk)
        elif tag == b"IEND":
            break
    if ct != 6 or bd != 8:
        return w, h, bd, ct, []
    dec = zlib.decompress(bytes(idat))
    bpp = 4
    stride = w * bpp
    prev = bytearray(stride)
    alphas: list[int] = []
    idx = 0
    for _ in range(h):
        ftype = dec[idx]
        idx += 1
        row = bytearray(dec[idx:idx + stride])
        idx += stride
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p_val = a + b - c
                pa, pb, pc = abs(p_val - a), abs(p_val - b), abs(p_val - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif ftype != 0:
            raise ValueError(f"unsupported PNG filter {ftype}")
        alphas.extend(row[3::4])
        prev = row
    return w, h, bd, ct, alphas


def verify_assets(out_dir: Path, check_refs: bool = True) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not out_dir.is_dir():
        return False, [f"missing directory: {out_dir}"]
    pngs = sorted(out_dir.glob("*.png"))
    total_bytes = 0
    for p in pngs:
        sz = p.stat().st_size
        total_bytes += sz
        if sz == 0:
            errors.append(f"{p.name}: empty 0-byte file")
            continue
        try:
            expected_dim = (48, 48) if p.name.startswith("frame_") else (32, 32)
            if HAS_PIL_NUMPY:
                with Image.open(p) as im:
                    im.load()
                    if im.mode != "RGBA":
                        errors.append(f"{p.name}: mode {im.mode} != RGBA")
                    if im.size != expected_dim:
                        errors.append(f"{p.name}: size {im.size} != {expected_dim}")
                    arr = np.asarray(im)
                    alpha = arr[:, :, 3]
                    a_max, a_min, n_vis = int(alpha.max()), int(alpha.min()), int((alpha > 20).sum())
            else:
                w, h, bd, ct, alphas = _read_png_stdlib(p)
                if ct != 6 or bd != 8:
                    errors.append(f"{p.name}: not 8-bit RGBA (ct={ct}, bd={bd})")
                    continue
                if (w, h) != expected_dim:
                    errors.append(f"{p.name}: size {(w, h)} != {expected_dim}")
                a_max, a_min = max(alphas), min(alphas)
                n_vis = sum(1 for a in alphas if a > 20)
            if a_max < 180 or n_vis < 40:
                errors.append(f"{p.name}: nearly empty alpha content")
            if a_min > 10:
                errors.append(f"{p.name}: lacks transparent border (min alpha={a_min})")
        except Exception as exc:
            errors.append(f"{p.name}: corrupt PNG ({exc})")

    if total_bytes >= 1024 * 1024:
        errors.append(f"total directory bytes {total_bytes} >= 1 MiB")

    if check_refs:
        refs = collect_referenced_textures()
        on_disk = {p.name for p in pngs}
        missing = sorted(refs - on_disk)
        for m in missing:
            errors.append(f"missing referenced texture: {m}")

    return len(errors) == 0, errors


def render_framed_preview(out_dir: Path, preview_path: Path) -> None:
    """Render a realistic in-game composite preview: icons seated inside tier frames at Puffish's 16:26 ratio."""
    samples = [
        ("frame_nexus_unlocked.png", "nexus_origin.png", "NEXUS"),
        ("frame_keystone_unlocked.png", "branch_vanguard.png", "KEY unlocked"),
        ("frame_keystone_affordable.png", "branch_arcanist.png", "KEY afford"),
        ("frame_notable_available.png", "branch_engineer.png", "NOT avail"),
        ("frame_notable_locked.png", "branch_sentinel.png", "NOT locked"),
        ("frame_bridge_unlocked.png", "bridge_vanguard_engineer.png", "BRG unlocked"),
        ("frame_bridge_affordable.png", "bridge_scholar_arcanist.png", "BRG afford"),
        ("frame_minor_unlocked.png", "glyph_blood_fury.png", "MIN blood_fury"),
        ("frame_minor_affordable.png", "glyph_wrench_reach.png", "MIN wrench"),
        ("frame_minor_available.png", "glyph_wolf_fang.png", "MIN wolf_fang"),
        ("frame_minor_unlocked.png", "glyph_saddle_spur.png", "MIN saddle"),
        ("frame_minor_unlocked.png", "glyph_hammer_repair.png", "MIN hammer"),
        ("frame_bridge_unlocked.png", "bridge_artisan_scholar.png", "BRG art-sch"),
        ("frame_notable_unlocked.png", "branch_miner.png", "NOT miner"),
        ("frame_minor_available.png", "glyph_lantern_helm.png", "MIN lantern"),
        ("frame_notable_unlocked.png", "glyph_anvil_stance.png", "NOT anvil_st"),
    ]
    cols = 4
    rows = (len(samples) + cols - 1) // cols
    cell = 152
    img = Image.new("RGBA", (cols * cell + 16, rows * cell + 16), (10, 15, 30, 255))
    draw = ImageDraw.Draw(img)
    for idx, (f_name, i_name, lbl) in enumerate(samples):
        r, c_i = divmod(idx, cols)
        x0, y0 = 8 + c_i * cell, 8 + r * cell
        draw.rectangle((x0 + 2, y0 + 2, x0 + cell - 4, y0 + cell - 4), fill=(15, 22, 42, 255), outline=(45, 62, 98, 255))
        f_im = Image.open(out_dir / f_name).convert("RGBA")
        i_im = Image.open(out_dir / i_name).convert("RGBA")
        # Composite at exact Puffish 26:16 ratio (48px frame + 29px icon centered)
        comp = f_im.copy()
        i_scaled = i_im.resize((30, 30), Image.Resampling.LANCZOS)
        comp.alpha_composite(i_scaled, (9, 9))
        zoomed = comp.resize((96, 96), Image.Resampling.NEAREST)
        img.alpha_composite(zoomed, (x0 + (cell - 96) // 2, y0 + 18))
        # Also show native 1:1 (26px) top-right
        native = comp.resize((28, 28), Image.Resampling.LANCZOS)
        img.alpha_composite(native, (x0 + cell - 34, y0 + 6))
        draw.text((x0 + 8, y0 + cell - 24), lbl, fill=(224, 236, 255, 255))
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(preview_path, format="PNG")


def render_contact_sheet(out_dir: Path, sheet_path: Path) -> None:
    """Render a zoomed 3x visual inspection grid over dark constellation sky (#0C1224)."""
    names = sorted(p.name for p in out_dir.glob("*.png"))
    cols = 10
    rows = (len(names) + cols - 1) // cols
    cell_w, cell_h = 156, 174
    sheet = Image.new("RGBA", (cols * cell_w + 16, rows * cell_h + 16), (12, 18, 36, 255))
    draw = ImageDraw.Draw(sheet)

    # Preview frame_notable_unlocked behind a sample of icons? No, show raw PNG at 3x on dark sky!
    for idx, name in enumerate(names):
        r, col = divmod(idx, cols)
        x0 = 8 + col * cell_w
        y0 = 8 + r * cell_h
        draw.rectangle((x0 + 2, y0 + 2, x0 + cell_w - 4, y0 + cell_h - 4), fill=(16, 24, 46, 255), outline=(42, 58, 92, 255))
        im = Image.open(out_dir / name).convert("RGBA")
        scale = 2 if im.width == 48 else 3
        zoomed = im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
        px = x0 + (cell_w - zoomed.width) // 2
        py = y0 + 18 + (108 - zoomed.height) // 2
        sheet.alpha_composite(zoomed, (px, py))
        # Also draw 1:1 native preview in top-right corner of cell
        sheet.alpha_composite(im, (x0 + cell_w - im.width - 8, y0 + 6))
        label = name[:-4]
        if len(label) > 22:
            label = label[:22]
        draw.text((x0 + 8, y0 + cell_h - 28), label, fill=(220, 232, 255, 255))
        draw.text((x0 + 8, y0 + 8), f"{im.width}x{im.height}", fill=(120, 150, 200, 255))

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path, format="PNG")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Wave 10 Puffish Skill Tree PNG icons & frames.")
    parser.add_argument("--verify", action="store_true", help="Verify PNGs on disk and tree icon references.")
    parser.add_argument("--no-write", action="store_true", help="Skip generating files (use with --verify).")
    parser.add_argument("--contact-sheet", type=Path, default=None, help="Write zoomed contact sheet PNG to path.")
    parser.add_argument("--framed-preview", type=Path, default=None, help="Write composite framed-icon preview PNG.")
    args = parser.parse_args(argv)

    if not args.no_write:
        if not HAS_PIL_NUMPY:
            print("ERROR: generating PNGs requires Pillow and numpy (use --verify --no-write for stdlib verify)", file=sys.stderr)
            return 1
        registry = build_registry()
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        for fname in sorted(registry):
            img = registry[fname]()
            img.save(OUT_DIR / fname, format="PNG", optimize=True, compress_level=9)

    pngs = sorted(OUT_DIR.glob("*.png"))
    total_bytes = sum(p.stat().st_size for p in pngs)
    frames_n = sum(1 for p in pngs if p.name.startswith("frame_"))
    icons_n = len(pngs) - frames_n
    print(f"skill icons: {len(pngs)} PNGs ({icons_n}x 32x32 icons + {frames_n}x 48x48 frames), {total_bytes:,} bytes -> {OUT_DIR.relative_to(ROOT)}")

    if args.contact_sheet is not None:
        render_contact_sheet(OUT_DIR, args.contact_sheet)
        print(f"contact sheet written -> {args.contact_sheet}")

    if args.framed_preview is not None:
        render_framed_preview(OUT_DIR, args.framed_preview)
        print(f"framed preview written -> {args.framed_preview}")

    if args.verify or not args.no_write:
        ok, errs = verify_assets(OUT_DIR, check_refs=args.verify)
        if not ok:
            for e in errs:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        refs = collect_referenced_textures()
        print(f"verify: PASS ({len(pngs)} valid RGBA PNGs, {total_bytes:,} B < 1 MiB, referenced={len(refs)}, missing=0)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
