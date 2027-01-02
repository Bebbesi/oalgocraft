"""Generate seamless high-res procedural micro-surface textures for Substance Painter session import.

These tileable 1024x1024 grayscale height/roughness resources are imported into Adobe Substance
3D Painter via `import_session_resource(..., usage="TEXTURE", confirm=True)` and applied with
Triplanar projection (`set_fill_projection(..., mode="Triplanar")`) so fine physical detail
(vulcanized latex micro-pores, anisotropic brushed chrome/steel grain, diamond filter knurling,
ballistic hex rubber micro-weave, reinforced boot tread, and organic gloss breakup) wraps cleanly
across every UV seam with zero distortion.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image


def _periodic_value_noise(size: int, freq: int, rng: np.random.Generator) -> np.ndarray:
    grid = rng.random((freq, freq), dtype=np.float32)
    coords = np.linspace(0, freq, size, endpoint=False, dtype=np.float32)
    xi = np.floor(coords).astype(np.int32)
    xf = coords - xi
    # Quintic smoothstep
    u = xf * xf * xf * (xf * (xf * 6.0 - 15.0) + 10.0)
    x0 = xi % freq
    x1 = (xi + 1) % freq
    y0 = x0[:, None]
    y1 = x1[:, None]
    u_y = u[:, None]
    u_x = u[None, :]
    c00 = grid[y0, x0[None, :]]
    c10 = grid[y0, x1[None, :]]
    c01 = grid[y1, x0[None, :]]
    c11 = grid[y1, x1[None, :]]
    nx0 = c00 * (1.0 - u_x) + c10 * u_x
    nx1 = c01 * (1.0 - u_x) + c11 * u_x
    return nx0 * (1.0 - u_y) + nx1 * u_y


def _fbm(size: int, freqs: list[tuple[int, float]], seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    wsum = 0.0
    for f, w in freqs:
        acc += _periodic_value_noise(size, f, rng) * w
        wsum += w
    acc /= max(1e-6, wsum)
    return (acc - acc.min()) / max(1e-6, acc.max() - acc.min())


def _save_gray(arr01: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    u8 = np.clip(np.round(arr01 * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="L").save(path, optimize=True)
    return path


def generate_all_resources(out_dir: Path, size: int = 1024) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, str] = {}

    # 1. Vulcanized latex micro-pore height (ultra-subtle centered around 0.50: 0.44..0.56)
    pores = _fbm(size, [(16, 0.20), (48, 0.30), (128, 0.35), (256, 0.15)], seed=101)
    latex_micro = 0.44 + 0.12 * pores
    paths["latex_micropore_height"] = str(_save_gray(latex_micro, out_dir / "lc_latex_micropore_height.png"))

    # 2. Latex organic gloss / sheen breakup (subtle natural roughness variation 0.06..0.14)
    sheen = _fbm(size, [(6, 0.45), (16, 0.35), (48, 0.20)], seed=202)
    paths["latex_sheen_mask"] = str(_save_gray(sheen, out_dir / "lc_latex_sheen_mask.png"))

    # 3. Anisotropic brushed chrome / steel directional micro-grain
    rng = np.random.default_rng(303)
    # High frequency vertically, low frequency horizontally -> crisp brushed metal streaks
    g_fine = _periodic_value_noise(size, 256, rng)
    # Stretch horizontally by circularly averaging along X
    streak = np.zeros_like(g_fine)
    for shift in range(-18, 19):
        w = np.exp(-0.5 * (shift / 9.0) ** 2)
        streak += np.roll(g_fine, shift, axis=1) * w
    streak = (streak - streak.min()) / max(1e-6, streak.max() - streak.min())
    micro_scratches = _fbm(size, [(32, 0.35), (96, 0.65)], seed=304)
    brushed = 0.43 + 0.14 * (0.78 * streak + 0.22 * micro_scratches)
    paths["brushed_metal_height"] = str(_save_gray(brushed, out_dir / "lc_brushed_metal_height.png"))

    # 4. Gas mask filter canister precision diamond knurling
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size
    n_knurl = 48.0
    u_d = (x + y) * n_knurl
    v_d = (x - y) * n_knurl
    pyr = np.minimum(np.abs(np.mod(u_d, 1.0) - 0.5) * 2.0, np.abs(np.mod(v_d, 1.0) - 0.5) * 2.0)
    # Flat-topped diamond knurl + subtle surface wear
    wear = _fbm(size, [(16, 0.5), (64, 0.5)], seed=404)
    knurl = np.clip(0.32 + 0.42 * np.clip(pyr * 1.25, 0.0, 1.0) + 0.06 * (wear - 0.5), 0.0, 1.0)
    paths["knurled_filter_height"] = str(_save_gray(knurl, out_dir / "lc_knurled_filter_height.png"))

    # 5. Ballistic rubber-steel hexagonal tactical micro-weave
    scale = 40.0
    px = x * scale
    py = y * scale * (2.0 / np.sqrt(3.0))
    # Hex grid distance via dual triangle lattices
    s1 = np.abs(np.sin(np.pi * px))
    s2 = np.abs(np.sin(np.pi * (0.5 * px + 0.8660254 * py)))
    s3 = np.abs(np.sin(np.pi * (0.5 * px - 0.8660254 * py)))
    hex_cell = np.clip((s1 * s2 * s3) ** 0.35, 0.0, 1.0)
    grain = _fbm(size, [(32, 0.4), (128, 0.6)], seed=505)
    ballistic = 0.42 + 0.18 * hex_cell + 0.05 * (grain - 0.5)
    paths["ballistic_rubber_height"] = str(_save_gray(ballistic, out_dir / "lc_ballistic_rubber_height.png"))

    # 6. Reinforced boot / heel leather-rubber lugged tread
    t_freq = 18.0
    chev = np.abs(np.mod(x * t_freq + np.abs(np.mod(y * t_freq * 0.5, 1.0) - 0.5) * 1.4, 1.0) - 0.5) * 2.0
    lug = np.clip((chev - 0.25) / 0.35, 0.0, 1.0)
    sole_grain = _fbm(size, [(24, 0.4), (96, 0.6)], seed=606)
    tread = 0.34 + 0.34 * lug + 0.08 * (sole_grain - 0.5)
    paths["boot_tread_height"] = str(_save_gray(tread, out_dir / "lc_boot_tread_height.png"))

    return paths


if __name__ == "__main__":
    import json
    import os

    studio = os.environ.get("LC_3D_STUDIO", "").strip()
    if not studio:
        cfg = Path(__file__).resolve().parents[1] / ".mcp_paths.local.json"
        if cfg.is_file():
            studio = str(json.loads(cfg.read_text(encoding="utf-8")).get("LC_3D_STUDIO", "")).strip()
    out = Path(studio or str(Path.cwd() / "latexcraft_3d_studio")) / "painter" / "resources"
    res = generate_all_resources(out)
    for k, v in res.items():
        print(f"{k:28s} -> {v}")
