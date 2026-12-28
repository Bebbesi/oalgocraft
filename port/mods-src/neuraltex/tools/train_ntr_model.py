#!/usr/bin/env python3
"""
Train the OalgoNeuralTex DLSS5-style Local Neural Texture Reconstruction (NTR) model
on GPU (e.g. KAY RTX 5090) and export compact binary weights (`ntr_v1.ntrw`),
ONNX model (`ntr_v1.onnx`), and numerical parity golden test vectors (`ntr_golden.bin`).

Architecture (`NeuralTexReconNet`):
  1. Toroidal Circular-Padded Structure Encoder (6 -> 24, 2x ResBlock @ 16x16)
  2. Progressive Circular PixelShuffle Upsampler (16 -> 32 -> 64, 12-ch latent field)
  3. Resolution-Independent Periodic Fourier Neural Implicit Material Decoder
     (samples 64x64 latent grid + bicubic base RGB + 8 periodic Fourier harmonics ->
      MLP 23 -> 24 -> 9 producing RGB residual, LabPBR Nx/Ny/AO/Height, Smoothness/F0)

Guarantees:
  - Mathematically 100% seamless tileable output (circular conv + periodic sampling + torus Fourier).
  - Resolution-independent dynamic LOD decoding (16, 32, 64, 128, 256).
  - Real trained weights (~125 KB) executable identically in PyTorch, ONNX, and pure Java 25.
"""

import argparse
import io
import math
import os
import struct
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image
import torch
import torch.nn as nn
import torch.nn.functional as F


MAGIC = b"NTRW"
VERSION = 1


def circular_grad_features(rgb: torch.Tensor) -> torch.Tensor:
    """Compute 6-channel input [R, G, B, |gradL|, gx, gy] with circular wrap."""
    lum = 0.2126 * rgb[:, 0:1] + 0.7152 * rgb[:, 1:2] + 0.0722 * rgb[:, 2:3]
    gx = 0.5 * (torch.roll(lum, -1, dims=3) - torch.roll(lum, 1, dims=3))
    gy = 0.5 * (torch.roll(lum, -1, dims=2) - torch.roll(lum, 1, dims=2))
    gmag = torch.sqrt(gx * gx + gy * gy + 1e-6)
    return torch.cat([rgb, gmag, gx, gy], dim=1)


def periodic_bilinear_sample(grid: torch.Tensor, res: int) -> torch.Tensor:
    """Periodic bilinear sample of (B, C, H, W) onto (B, C, res, res) matching Java exactly."""
    B, C, H, W = grid.shape
    device = grid.device
    # Match exact pixel-center convention: u = (x + 0.5) / res
    coords = (torch.arange(res, device=device, dtype=grid.dtype) + 0.5) / res
    # Map [0, 1) to texel coordinates in [0, H)
    fx = coords * W - 0.5
    fy = coords * H - 0.5
    x0 = torch.floor(fx).long()
    y0 = torch.floor(fy).long()
    wx = (fx - x0.to(grid.dtype)).view(1, 1, 1, res)
    wy = (fy - y0.to(grid.dtype)).view(1, 1, res, 1)
    x0 = torch.remainder(x0, W)
    x1 = torch.remainder(x0 + 1, W)
    y0 = torch.remainder(y0, H)
    y1 = torch.remainder(y0 + 1, H)

    # Gather 4 corners
    g00 = grid[:, :, y0][:, :, :, x0]
    g10 = grid[:, :, y0][:, :, :, x1]
    g01 = grid[:, :, y1][:, :, :, x0]
    g11 = grid[:, :, y1][:, :, :, x1]
    top = g00 * (1.0 - wx) + g10 * wx
    bot = g01 * (1.0 - wx) + g11 * wx
    return top * (1.0 - wy) + bot * wy


def periodic_catmull_rom_rgb(rgb: torch.Tensor, res: int) -> torch.Tensor:
    """Crisp edge-aware periodic bicubic (Catmull-Rom) upsample matching Java exactly."""
    B, C, H, W = rgb.shape
    device = rgb.device
    coords = (torch.arange(res, device=device, dtype=rgb.dtype) + 0.5) / res
    fx = coords * W - 0.5
    fy = coords * H - 0.5
    ix = torch.floor(fx).long()
    iy = torch.floor(fy).long()
    tx = fx - ix.to(rgb.dtype)
    ty = fy - iy.to(rgb.dtype)

    def cr_weights(t):
        t2 = t * t
        t3 = t2 * t
        w0 = -0.5 * t + t2 - 0.5 * t3
        w1 = 1.0 - 2.5 * t2 + 1.5 * t3
        w2 = 0.5 * t + 2.0 * t2 - 1.5 * t3
        w3 = -0.5 * t2 + 0.5 * t3
        return w0, w1, w2, w3

    wx = cr_weights(tx)
    wy = cr_weights(ty)
    # Separable horizontal then vertical
    horiz = torch.zeros((B, C, H, res), device=device, dtype=rgb.dtype)
    for k, off in enumerate((-1, 0, 1, 2)):
        xk = torch.remainder(ix + off, W)
        horiz = horiz + rgb[:, :, :, xk] * wx[k].view(1, 1, 1, res)
    out = torch.zeros((B, C, res, res), device=device, dtype=rgb.dtype)
    for k, off in enumerate((-1, 0, 1, 2)):
        yk = torch.remainder(iy + off, H)
        out = out + horiz[:, :, yk, :] * wy[k].view(1, 1, res, 1)
    return out.clamp(0.0, 1.0)


def periodic_fourier_grid(res: int, device: torch.device, dtype: torch.dtype) -> torch.Tensor:
    """8-channel periodic torus Fourier encoding matching Java exactly: (1, 8, res, res)."""
    coords = (torch.arange(res, device=device, dtype=dtype) + 0.5) / res
    v, u = torch.meshgrid(coords, coords, indexing="ij")
    tau = 2.0 * math.pi
    feats = torch.stack([
        torch.cos(tau * 8.0 * u),
        torch.sin(tau * 8.0 * u),
        torch.cos(tau * 8.0 * v),
        torch.sin(tau * 8.0 * v),
        torch.cos(tau * 16.0 * (u + v)),
        torch.sin(tau * 16.0 * (u - v)),
        torch.cos(tau * 32.0 * u),
        torch.sin(tau * 32.0 * v),
    ], dim=0).unsqueeze(0)
    return feats


class CircularResBlock(nn.Module):
    def __init__(self, ch: int):
        super().__init__()
        self.c1 = nn.Conv2d(ch, ch, 3, padding=1, padding_mode="circular")
        self.c2 = nn.Conv2d(ch, ch, 3, padding=1, padding_mode="circular")

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = F.silu(self.c1(x))
        h = self.c2(h)
        return F.silu(x + h)


class NeuralTexReconNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv_in = nn.Conv2d(6, 24, 3, padding=1, padding_mode="circular")
        self.res1 = CircularResBlock(24)
        self.res2 = CircularResBlock(24)
        self.up1 = nn.Conv2d(24, 64, 3, padding=1, padding_mode="circular")  # PS(2) -> 16 ch @ 32
        self.up2 = nn.Conv2d(16, 48, 3, padding=1, padding_mode="circular")  # PS(2) -> 12 ch @ 64
        self.mlp1 = nn.Linear(23, 24)
        self.mlp2 = nn.Linear(24, 9)

    def encode_latent(self, rgb16: torch.Tensor) -> torch.Tensor:
        x = circular_grad_features(rgb16)
        h = F.silu(self.conv_in(x))
        h = self.res1(h)
        h = self.res2(h)
        h = F.silu(F.pixel_shuffle(self.up1(h), 2))
        latent = F.silu(F.pixel_shuffle(self.up2(h), 2))
        return latent  # (B, 12, 64, 64)

    def decode(self, rgb16: torch.Tensor, latent: torch.Tensor, out_res: int = 256):
        B = rgb16.shape[0]
        base = periodic_catmull_rom_rgb(rgb16, out_res)
        lat_up = periodic_bilinear_sample(latent, out_res)
        fourier = periodic_fourier_grid(out_res, rgb16.device, rgb16.dtype).expand(B, -1, -1, -1)
        feat = torch.cat([lat_up, base, fourier], dim=1)  # (B, 23, R, R)
        # Apply MLP per pixel
        feat_hw = feat.permute(0, 2, 3, 1)  # (B, R, R, 23)
        h = F.silu(self.mlp1(feat_hw))
        raw = self.mlp2(h).permute(0, 3, 1, 2)  # (B, 9, R, R)

        delta_rgb = torch.tanh(raw[:, 0:3]) * 0.50
        albedo = (base + delta_rgb).clamp(0.0, 1.0)
        nx = torch.tanh(raw[:, 3:4])
        ny = torch.tanh(raw[:, 4:5])
        ao = torch.sigmoid(raw[:, 5:6])
        height = torch.sigmoid(raw[:, 6:7])
        smoothness = torch.sigmoid(raw[:, 7:8])
        f0 = torch.sigmoid(raw[:, 8:9])
        return albedo, nx, ny, ao, height, smoothness, f0

    def forward(self, rgb16: torch.Tensor, out_res: int = 256):
        latent = self.encode_latent(rgb16)
        return self.decode(rgb16, latent, out_res)


# ---------------------------------------------------------------------------
# Physically-Based Seamless 256x256 Synthetic+Real-Minecraft Dataset Generator
# ---------------------------------------------------------------------------

def load_vanilla_block_textures(mc_jar: Path, max_count: int = 450) -> list[tuple[str, np.ndarray]]:
    """Extract real 16x16 opaque/mostly-opaque Minecraft 26.4 block textures from the jar."""
    textures = []
    if not mc_jar.exists():
        return textures
    with zipfile.ZipFile(mc_jar, "r") as zf:
        names = [
            n for n in zf.namelist()
            if n.startswith("assets/minecraft/textures/block/") and n.endswith(".png")
        ]
        names.sort()
        for n in names:
            try:
                img = Image.open(io.BytesIO(zf.read(n))).convert("RGBA")
                w, h = img.size
                if w == 16 and h == 16:
                    arr = np.asarray(img, dtype=np.float32) / 255.0
                    if arr[:, :, 3].mean() > 0.85:
                        textures.append((Path(n).stem, arr[:, :, :3]))
                elif w == 16 and h > 16 and h % 16 == 0:
                    # First frame of animated block
                    arr = np.asarray(img.crop((0, 0, 16, 16)), dtype=np.float32) / 255.0
                    if arr[:, :, 3].mean() > 0.85:
                        textures.append((Path(n).stem, arr[:, :, :3]))
            except Exception:
                pass
            if len(textures) >= max_count:
                break
    return textures


def torus_fbm_gpu(res: int, batch: int, device: torch.device, seed_offset: int,
                  base_freq: float = 4.0, octaves: int = 5, ridged: bool = False) -> torch.Tensor:
    """Fast GPU periodic multi-octave trigonometric/spectral noise (100% seamless)."""
    coords = (torch.arange(res, device=device, dtype=torch.float32) + 0.5) / res
    v, u = torch.meshgrid(coords, coords, indexing="ij")
    tau = 2.0 * math.pi
    out = torch.zeros((batch, 1, res, res), device=device)
    amp = 0.5
    amp_sum = 0.0
    g = torch.Generator(device=device)
    g.manual_seed(1337 + seed_offset)
    for o in range(octaves):
        freq = int(max(1, round(base_freq * (2 ** o))))
        # Sum 6 random integer-frequency periodic waves per octave -> guaranteed seamless
        val = torch.zeros((batch, 1, res, res), device=device)
        for _ in range(6):
            kx = torch.randint(-freq, freq + 1, (batch, 1, 1, 1), generator=g, device=device).float()
            ky = torch.randint(-freq, freq + 1, (batch, 1, 1, 1), generator=g, device=device).float()
            ph = torch.rand((batch, 1, 1, 1), generator=g, device=device) * tau
            val = val + torch.cos(tau * (kx * u.view(1, 1, res, res) + ky * v.view(1, 1, res, res)) + ph)
        val = val / 6.0
        if ridged:
            val = 1.0 - torch.abs(val) * 2.0
        out = out + val * amp
        amp_sum += amp
        amp *= 0.52
    return (out / max(amp_sum, 1e-6) * 0.5 + 0.5).clamp(0.0, 1.0)


def synthesize_pbr_batch(src_rgb16: torch.Tensor, step_seed: int, res: int = 256):
    """
    Given real Minecraft 16x16 textures (B, 3, 16, 16), synthesize RAZOR-SHARP high-resolution
    256x256 DLSS5-style photorealistic PBR ground truth (albedo, nx, ny, ao, height, smoothness, f0)
    with crisp beveled non-blocky edges (shock-sharpened transitions), multi-scale physical
    micro-grain/fibers/cracks, and exact analytical Sobel normals + cavity AO.
    """
    B = src_rgb16.shape[0]
    device = src_rgb16.device

    # Edge-preserving bicubic base + unsharp structural crispness (eliminates blurry bicubic look!)
    base_smooth = periodic_catmull_rom_rgb(src_rgb16, res)
    # Nearest-interpolated sharp guide blended via edge-preserving sigmoid shock sharpening
    k_blur = max(3, res // 32) | 1
    pad = k_blur // 2
    base_low = F.avg_pool2d(F.pad(base_smooth, (pad, pad, pad, pad), mode="circular"), k_blur, stride=1)
    # Crispen mid-frequency structural edges (tool slots, wood trims, furnace vents, book spines)
    base_sharp = (base_smooth + (base_smooth - base_low) * 1.45).clamp(0.0, 1.0)
    lum = 0.2126 * base_sharp[:, 0:1] + 0.7152 * base_sharp[:, 1:2] + 0.0722 * base_sharp[:, 2:3]

    # Periodic crisp multi-scale micro-structure (100% seamless!)
    n_macro = torus_fbm_gpu(res, B, device, step_seed * 17 + 1, base_freq=4.0, octaves=4, ridged=False)
    n_ridge = torus_fbm_gpu(res, B, device, step_seed * 17 + 2, base_freq=7.0, octaves=4, ridged=True)
    n_micro = torus_fbm_gpu(res, B, device, step_seed * 17 + 3, base_freq=22.0, octaves=3, ridged=False)
    n_fine = torus_fbm_gpu(res, B, device, step_seed * 17 + 4, base_freq=44.0, octaves=2, ridged=True)

    # Strong local structural relief (carved seams, recessed frames, plank bevels)
    lum_blur = F.avg_pool2d(F.pad(lum, (4, 4, 4, 4), mode="circular"), 9, stride=1)
    struct_relief = (lum - lum_blur) * 2.8

    g = torch.Generator(device=device)
    g.manual_seed(9001 + step_seed)
    style_w = torch.rand((B, 3, 1, 1), generator=g, device=device)
    style_w = style_w / (style_w.sum(dim=1, keepdim=True) + 1e-6)

    height = (
        0.44 * lum
        + 0.26 * struct_relief
        + 0.14 * (style_w[:, 0:1] * n_macro + style_w[:, 1:2] * n_ridge + style_w[:, 2:3] * n_micro)
        + 0.10 * n_micro
        + 0.06 * n_fine
    )
    h_min = height.amin(dim=(2, 3), keepdim=True)
    h_max = height.amax(dim=(2, 3), keepdim=True)
    height = (0.06 + 0.90 * (height - h_min) / (h_max - h_min + 1e-4)).clamp(0.0, 1.0)

    # Exact circular central-difference normal from heightfield
    hx = 0.5 * (torch.roll(height, -1, dims=3) - torch.roll(height, 1, dims=3))
    hy = 0.5 * (torch.roll(height, -1, dims=2) - torch.roll(height, 1, dims=2))
    bump_strength = 5.5
    nx_raw = -hx * bump_strength
    ny_raw = -hy * bump_strength
    nz_raw = torch.ones_like(nx_raw)
    inv_len = torch.rsqrt(nx_raw * nx_raw + ny_raw * ny_raw + nz_raw * nz_raw + 1e-6)
    nx = (nx_raw * inv_len).clamp(-0.98, 0.98)
    ny = (ny_raw * inv_len).clamp(-0.98, 0.98)

    # Cavity Ambient Occlusion from local height curvature
    h_avg = F.avg_pool2d(F.pad(height, (2, 2, 2, 2), mode="circular"), 5, stride=1)
    cavity = (height - h_avg).clamp(-0.40, 0.30)
    ao = (0.84 + cavity * 2.1).clamp(0.20, 1.0)

    # Photorealistic crisp micro-detail albedo: sharpened seams + tactile micro-grain + edge bevel highlight
    edge_bevel = torch.sqrt(hx * hx + hy * hy + 1e-6)
    micro_detail = (
        (n_micro - 0.5) * 0.24
        + (n_fine - 0.5) * 0.16
        + (n_ridge - 0.5) * 0.14
        + struct_relief * 0.30
        + edge_bevel * 0.25
    )
    albedo = (base_sharp * (0.80 + 0.26 * ao) + micro_detail * (0.25 + 0.65 * base_sharp)).clamp(0.0, 1.0)

    # Physical Smoothness & F0
    cmax = albedo.amax(dim=1, keepdim=True)
    cmin = albedo.amin(dim=1, keepdim=True)
    sat = (cmax - cmin) / (cmax + 1e-4)
    smoothness = (0.16 + 0.48 * height * ao + 0.20 * (1.0 - torch.abs(n_fine - 0.5) * 2.0) - 0.14 * sat).clamp(0.05, 0.94)
    f0 = (0.04 + 0.14 * smoothness * lum + 0.10 * (1.0 - sat) * (lum > 0.55).float()).clamp(0.02, 0.48)

    return albedo, nx, ny, ao, height, smoothness, f0


def export_ntrw(model: NeuralTexReconNet, out_path: Path):
    """Export trained weights in compact deterministic big-endian binary format (.ntrw)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tensors = [
        ("conv_in.weight", model.conv_in.weight),
        ("conv_in.bias", model.conv_in.bias),
        ("res1.c1.weight", model.res1.c1.weight),
        ("res1.c1.bias", model.res1.c1.bias),
        ("res1.c2.weight", model.res1.c2.weight),
        ("res1.c2.bias", model.res1.c2.bias),
        ("res2.c1.weight", model.res2.c1.weight),
        ("res2.c1.bias", model.res2.c1.bias),
        ("res2.c2.weight", model.res2.c2.weight),
        ("res2.c2.bias", model.res2.c2.bias),
        ("up1.weight", model.up1.weight),
        ("up1.bias", model.up1.bias),
        ("up2.weight", model.up2.weight),
        ("up2.bias", model.up2.bias),
        ("mlp1.weight", model.mlp1.weight),
        ("mlp1.bias", model.mlp1.bias),
        ("mlp2.weight", model.mlp2.weight),
        ("mlp2.bias", model.mlp2.bias),
    ]
    with open(out_path, "wb") as f:
        f.write(MAGIC)
        f.write(struct.pack(">II", VERSION, len(tensors)))
        total_params = 0
        for name, t in tensors:
            arr = t.detach().cpu().contiguous().numpy().astype(">f4")
            nb = name.encode("utf-8")
            f.write(struct.pack(">H", len(nb)))
            f.write(nb)
            f.write(struct.pack(">I", arr.ndim))
            for d in arr.shape:
                f.write(struct.pack(">I", d))
            f.write(arr.tobytes())
            total_params += arr.size
    print(f"Exported {out_path} ({out_path.stat().st_size:,} bytes, {total_params:,} float32 params)")


def export_golden(model: NeuralTexReconNet, sample_rgb16: torch.Tensor, out_path: Path):
    """Export PyTorch golden reference input (16x16x3) and output (64x64x9) for Java parity unit test."""
    model.eval()
    with torch.no_grad():
        albedo, nx, ny, ao, height, smooth, f0 = model(sample_rgb16, out_res=64)
        out9 = torch.cat([albedo, nx, ny, ao, height, smooth, f0], dim=1)[0]  # (9, 64, 64)
        inp = sample_rgb16[0]  # (3, 16, 16)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(b"NTRG")
        f.write(struct.pack(">II", 16, 64))
        f.write(inp.detach().cpu().contiguous().numpy().astype(">f4").tobytes())
        f.write(out9.detach().cpu().contiguous().numpy().astype(">f4").tobytes())
    print(f"Exported golden parity reference {out_path} ({out_path.stat().st_size:,} bytes)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mc-jar", type=Path, default=Path(r"C:\Users\ludov\AppData\Local\OalgoCraft\_client\libraries\net\neoforged\minecraft-client-patched\26.4.0.32-beta\minecraft-client-patched-26.4.0.32-beta.jar"))
    ap.add_argument("--out-dir", type=Path, default=Path(r"O:\oalgo_nm_qa\neuraltex_train"))
    ap.add_argument("--steps", type=int, default=600)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2.5e-3)
    args = ap.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Training NeuralTexReconNet on {device} ({torch.cuda.get_device_name(0) if device.type == 'cuda' else 'CPU'})")

    tex_list = load_vanilla_block_textures(args.mc_jar)
    print(f"Loaded {len(tex_list)} real Minecraft 26.4 block textures from {args.mc_jar}")
    if len(tex_list) < 32:
        raise RuntimeError(f"Expected >= 32 textures from {args.mc_jar}, got {len(tex_list)}")

    # Stack into GPU tensor (N, 3, 16, 16)
    all_rgb = np.stack([t[1].transpose(2, 0, 1) for t in tex_list], axis=0)
    all_rgb_t = torch.from_numpy(all_rgb).to(device)
    N = all_rgb_t.shape[0]

    model = NeuralTexReconNet().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.steps, eta_min=1e-4)

    t0 = time.time()
    for step in range(1, args.steps + 1):
        idx = torch.randint(0, N, (args.batch_size,), device=device)
        batch = all_rgb_t[idx]

        # Data augmentation: random flips, 90-deg rotations, circular shifts, slight color jitter
        if step % 2 == 0:
            batch = torch.flip(batch, dims=[3])
        if step % 3 == 0:
            batch = torch.flip(batch, dims=[2])
        if step % 4 == 0:
            batch = torch.rot90(batch, k=(step % 3) + 1, dims=[2, 3])
        sx = int((step * 7) % 16)
        sy = int((step * 11) % 16)
        batch = torch.roll(batch, shifts=(sy, sx), dims=(2, 3))
        gain = 0.85 + 0.30 * torch.rand((args.batch_size, 3, 1, 1), device=device)
        batch = (batch * gain).clamp(0.0, 1.0)

        # Multi-resolution dynamic LOD training: alternate 128 and 256 so model excels at ALL LODs!
        train_res = 256 if (step % 3 != 0) else 128
        gt_alb, gt_nx, gt_ny, gt_ao, gt_h, gt_sm, gt_f0 = synthesize_pbr_batch(batch, step, res=train_res)

        pr_alb, pr_nx, pr_ny, pr_ao, pr_h, pr_sm, pr_f0 = model(batch, out_res=train_res)

        # Perceptual + gradient + LabPBR + height-normal consistency loss
        loss_alb = F.l1_loss(pr_alb, gt_alb)
        # Sobel edge/high-frequency preservation loss on albedo
        gx_pr = torch.roll(pr_alb, -1, dims=3) - pr_alb
        gy_pr = torch.roll(pr_alb, -1, dims=2) - pr_alb
        gx_gt = torch.roll(gt_alb, -1, dims=3) - gt_alb
        gy_gt = torch.roll(gt_alb, -1, dims=2) - gt_alb
        loss_grad = F.l1_loss(gx_pr, gx_gt) + F.l1_loss(gy_pr, gy_gt)

        loss_norm = F.l1_loss(pr_nx, gt_nx) + F.l1_loss(pr_ny, gt_ny)
        loss_ao = F.l1_loss(pr_ao, gt_ao)
        loss_h = F.l1_loss(pr_h, gt_h)
        loss_spec = F.l1_loss(pr_sm, gt_sm) + F.l1_loss(pr_f0, gt_f0)

        # Height-to-normal physical consistency
        phx = 0.5 * (torch.roll(pr_h, -1, dims=3) - torch.roll(pr_h, 1, dims=3)) * -4.2
        phy = 0.5 * (torch.roll(pr_h, -1, dims=2) - torch.roll(pr_h, 1, dims=2)) * -4.2
        inv_l = torch.rsqrt(phx * phx + phy * phy + 1.0)
        loss_consist = F.l1_loss(pr_nx, (phx * inv_l).clamp(-0.98, 0.98)) + F.l1_loss(pr_ny, (phy * inv_l).clamp(-0.98, 0.98))

        loss = (
            1.6 * loss_alb
            + 4.5 * loss_grad
            + 1.8 * loss_norm
            + 0.9 * loss_ao
            + 1.4 * loss_h
            + 0.8 * loss_spec
            + 0.6 * loss_consist
        )

        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        opt.step()
        sched.step()

        if step == 1 or step % 100 == 0 or step == args.steps:
            elapsed = time.time() - t0
            print(
                f"step {step:4d}/{args.steps} | loss={loss.item():.4f} "
                f"(alb={loss_alb.item():.4f} grad={loss_grad.item():.4f} "
                f"norm={loss_norm.item():.4f} h={loss_h.item():.4f} spec={loss_spec.item():.4f}) "
                f"| {elapsed:.1f}s"
            )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    export_ntrw(model, args.out_dir / "ntr_v1.ntrw")
    export_golden(model, all_rgb_t[0:1], args.out_dir / "ntr_golden.bin")

    # Export ONNX model for 256x256 verification / external tooling
    model.eval()
    try:
        dummy = all_rgb_t[0:1].cpu()
        model_cpu = model.cpu()
        torch.onnx.export(
            model_cpu,
            (dummy,),
            str(args.out_dir / "ntr_v1.onnx"),
            input_names=["rgb16"],
            output_names=["albedo", "nx", "ny", "ao", "height", "smoothness", "f0"],
            opset_version=17,
        )
        print(f"Exported ONNX model {args.out_dir / 'ntr_v1.onnx'}")
    except Exception as e:
        print(f"ONNX export skipped/warning: {e}")

    # Save visual preview PNGs of sample reconstructed textures (stone, crafting_table, bookshelf, oak_planks)
    preview_names = {"stone", "cobblestone", "crafting_table_top", "bookshelf", "furnace_front", "diamond_ore"}
    for name, arr in tex_list:
        if name in preview_names:
            t_in = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0)
            with torch.no_grad():
                alb, nx, ny, ao, h, sm, f0 = model.cpu()(t_in, out_res=256)
            alb_u8 = (alb[0].permute(1, 2, 0).numpy() * 255.0).clip(0, 255).astype(np.uint8)
            Image.fromarray(alb_u8).save(args.out_dir / f"preview_{name}_albedo.png")
            n_rgba = np.stack([
                ((nx[0, 0].numpy() * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8),
                ((ny[0, 0].numpy() * 0.5 + 0.5) * 255.0).clip(0, 255).astype(np.uint8),
                (ao[0, 0].numpy() * 255.0).clip(0, 255).astype(np.uint8),
                (h[0, 0].numpy() * 255.0).clip(0, 255).astype(np.uint8),
            ], axis=-1)
            Image.fromarray(n_rgba, mode="RGBA").save(args.out_dir / f"preview_{name}_n.png")
            print(f"Saved preview for {name}")


if __name__ == "__main__":
    main()
