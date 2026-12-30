#!/usr/bin/env python3
"""
LatexCraft v1.0.56 — Studio DSP Audio & SFX Synthesis Suite.

Synthesizes all 58 v2/v1.0.56 studio-grade mono 44.1 kHz OGG Vorbis SFX:
  - 18 upgraded LatexCraft v2.0 sound effects (rich multi-layered physical modeling)
  - 40 brand-new v1.0.56 sound files across 33 new sound events:
      * Night Goo-Orb Rain FX: goo_rain_whistle (x2), goo_rain_splash (x3)
      * Dimension Ambience: dim_ambient_wind (seamless loop), dim_ambient_drip (x3),
                            dim_crystal_chime (x2)
      * Predators Pack A: prowler_{idle,pounce,hurt,death}, weaver_{idle,spit,hurt,death},
                          swooper_{idle,swoop,hurt,death}
      * Predators Pack B: juggernaut_{idle,slam,hurt,death}, sentinel_{idle,beam,hurt,death},
                          hound_{idle,bark,hurt,death}
      * Apparatus & Architecture: vacbed_pump (loop), tank_dive_splash, tank_hum (loop),
                                  grate_clank (x2)

Usage (recommended with uv):
    uv run --with soundfile --with numpy --with scipy python tools/generate_sfx_v56_studio.py

Or with a Python environment providing numpy, scipy, and soundfile (or ffmpeg/oggenc on PATH):
    python tools/generate_sfx_v56_studio.py
    python tools/generate_sfx_v56_studio.py --verify-only
"""

from __future__ import annotations

import argparse
import hashlib
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from scipy import signal

try:
    import soundfile as sf  # type: ignore
except ImportError:
    sf = None


SR = 44100
TARGET_PEAK_DB = -1.50
TARGET_PEAK_LIN = 10.0 ** (TARGET_PEAK_DB / 20.0)  # ~0.8414
TWO_PI = 2.0 * math.pi


# ---------------------------------------------------------------------------
# Deterministic PRNG & Core DSP Primitives
# ---------------------------------------------------------------------------


def make_rng(name: str, salt: int = 5601) -> np.random.Generator:
    digest = hashlib.sha256(f"latexcraft-v56:{salt}:{name}".encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], "little")
    return np.random.default_rng(seed)


def time_axis(dur: float) -> np.ndarray:
    n = max(1, int(round(dur * SR)))
    return np.arange(n, dtype=np.float64) / SR


def env_ad(t: np.ndarray, attack: float, decay: float, curve: float = 1.6) -> np.ndarray:
    a = np.clip(t / max(attack, 1e-5), 0.0, 1.0)
    a = np.sin(0.5 * math.pi * a) ** 1.15
    d = np.exp(-np.maximum(t - attack, 0.0) / max(decay, 1e-5)) ** curve
    return np.where(t < attack, a, d)


def env_adsr(
    t: np.ndarray,
    attack: float,
    decay: float,
    sustain_level: float,
    release_start: float,
    release: float,
) -> np.ndarray:
    out = np.zeros_like(t)
    atk_mask = t < attack
    out[atk_mask] = np.sin(0.5 * math.pi * (t[atk_mask] / max(attack, 1e-5)))
    dec_mask = (t >= attack) & (t < release_start)
    dt = t[dec_mask] - attack
    out[dec_mask] = sustain_level + (1.0 - sustain_level) * np.exp(-dt / max(decay, 1e-5))
    rel_mask = t >= release_start
    if np.any(rel_mask):
        start_val = sustain_level + (1.0 - sustain_level) * math.exp(
            -max(release_start - attack, 0.0) / max(decay, 1e-5)
        )
        rt = t[rel_mask] - release_start
        out[rel_mask] = start_val * np.exp(-rt / max(release, 1e-5))
    return out


def env_window(t: np.ndarray, start: float, end: float, fade_in: float = 0.02, fade_out: float = 0.04) -> np.ndarray:
    env = np.zeros_like(t)
    active = (t >= start) & (t <= end)
    if not np.any(active):
        return env
    ta = t[active]
    e = np.ones_like(ta)
    if fade_in > 0:
        fi = np.clip((ta - start) / fade_in, 0.0, 1.0)
        e *= 0.5 - 0.5 * np.cos(math.pi * fi)
    if fade_out > 0:
        fo = np.clip((end - ta) / fade_out, 0.0, 1.0)
        e *= 0.5 - 0.5 * np.cos(math.pi * fo)
    env[active] = e
    return env


def pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """Spectral 1/f pink noise (smooth, click-free, zero DC)."""
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    scale = np.ones_like(freqs)
    scale[0] = 0.0
    scale[1:] = 1.0 / np.sqrt(np.maximum(freqs[1:], 18.0))
    out = np.fft.irfft(spec * scale, n=n)
    std = np.std(out)
    return out / max(std, 1e-9)


def brown_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """Spectral 1/f^2 warm brown noise (zero DC, periodic-friendly)."""
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    scale = np.ones_like(freqs)
    scale[0] = 0.0
    scale[1:] = 1.0 / np.maximum(freqs[1:], 25.0)
    out = np.fft.irfft(spec * scale, n=n)
    std = np.std(out)
    return out / max(std, 1e-9)


def periodic_band_noise(n: int, f_lo: float, f_hi: float, slope: float, rng: np.random.Generator) -> np.ndarray:
    """Mathematically periodic band-limited noise for seamless looping."""
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    mag = np.zeros_like(freqs)
    mask = (freqs >= f_lo) & (freqs <= f_hi)
    if np.any(mask):
        f = freqs[mask]
        mag[mask] = (f / max(f_lo, 1.0)) ** (-slope)
        # Smooth cosine roll-off at band edges
        edge_lo = np.clip((f - f_lo) / max(0.15 * f_lo, 15.0), 0.0, 1.0)
        edge_hi = np.clip((f_hi - f) / max(0.15 * f_hi, 30.0), 0.0, 1.0)
        mag[mask] *= np.sin(0.5 * math.pi * edge_lo) * np.sin(0.5 * math.pi * edge_hi)
    phases = rng.uniform(0.0, TWO_PI, size=len(freqs))
    phases[0] = 0.0
    if n % 2 == 0:
        phases[-1] = 0.0
    spec = mag * np.exp(1j * phases)
    out = np.fft.irfft(spec, n=n)
    std = np.std(out)
    return out / max(std, 1e-9)


def biquad_sos(mode: str, freq: float, q: float = 0.707) -> np.ndarray:
    """Audio EQ Cookbook biquad section returned as 1x6 SOS matrix."""
    fc = float(np.clip(freq, 22.0, SR * 0.45))
    q = float(max(q, 0.2))
    w0 = TWO_PI * fc / SR
    cw = math.cos(w0)
    sw = math.sin(w0)
    alpha = sw / (2.0 * q)

    if mode == "lp":
        b0 = (1.0 - cw) * 0.5
        b1 = 1.0 - cw
        b2 = (1.0 - cw) * 0.5
    elif mode == "hp":
        b0 = (1.0 + cw) * 0.5
        b1 = -(1.0 + cw)
        b2 = (1.0 + cw) * 0.5
    elif mode == "bp":
        b0 = alpha
        b1 = 0.0
        b2 = -alpha
    elif mode == "bp_const_skirt":
        b0 = sw * 0.5
        b1 = 0.0
        b2 = -sw * 0.5
    elif mode == "notch":
        b0 = 1.0
        b1 = -2.0 * cw
        b2 = 1.0
    else:
        raise ValueError(f"Unknown biquad mode: {mode}")

    a0 = 1.0 + alpha
    a1 = -2.0 * cw
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def filter_static(x: np.ndarray, mode: str, freq: float, q: float = 0.707, order: int = 1) -> np.ndarray:
    sos = biquad_sos(mode, freq, q)
    y = x
    for _ in range(order):
        y = signal.sosfilt(sos, y)
    return y


def filter_swept(
    x: np.ndarray,
    mode: str,
    freq_arr: np.ndarray,
    q_arr: np.ndarray | float = 2.0,
    block_size: int = 128,
) -> np.ndarray:
    """Smooth time-varying biquad filter preserving internal filter state across blocks."""
    n = len(x)
    out = np.empty(n, dtype=np.float64)
    q_is_arr = isinstance(q_arr, np.ndarray)
    zi = np.zeros((1, 2), dtype=np.float64)
    for start in range(0, n, block_size):
        end = min(start + block_size, n)
        mid = (start + end) // 2
        f = float(freq_arr[mid])
        q = float(q_arr[mid]) if q_is_arr else float(q_arr)
        sos = biquad_sos(mode, f, q)
        out[start:end], zi = signal.sosfilt(sos, x[start:end], zi=zi)
    return out


def sine_sweep(freq_arr: np.ndarray, phase0: float = 0.0) -> np.ndarray:
    phase = phase0 + TWO_PI * np.cumsum(freq_arr) / SR
    return np.sin(phase)


def fm_tone(
    freq_arr: np.ndarray,
    mod_ratio: float | np.ndarray,
    mod_index: float | np.ndarray,
    phase0: float = 0.0,
) -> np.ndarray:
    c_phase = phase0 + TWO_PI * np.cumsum(freq_arr) / SR
    m_freq = freq_arr * mod_ratio
    m_phase = TWO_PI * np.cumsum(m_freq) / SR
    return np.sin(c_phase + mod_index * np.sin(m_phase))


def glottal_train(freq_arr: np.ndarray, brightness: float = 0.55) -> np.ndarray:
    """Band-limited soft vocal/animal glottal pulse train (rich warm harmonics, zero aliasing)."""
    phase = np.cumsum(freq_arr) / SR
    # Sum first 12 harmonics with smooth 1/k^p spectral tilt & anti-aliasing rolloff
    out = np.zeros_like(freq_arr)
    nyq_lim = SR * 0.42
    for k in range(1, 14):
        amp = (1.0 / (k ** (1.35 - 0.55 * brightness)))
        mask = np.clip((nyq_lim - k * freq_arr) / 1500.0, 0.0, 1.0)
        out += amp * mask * np.sin(TWO_PI * k * phase)
    return out * 0.55


def formant_voice(
    exc: np.ndarray,
    f1: np.ndarray,
    f2: np.ndarray,
    f3: np.ndarray,
    q1: float = 6.0,
    q2: float = 8.0,
    q3: float = 10.0,
    gains: tuple[float, float, float] = (1.0, 0.62, 0.28),
) -> np.ndarray:
    """Parallel 3-formant vocal tract resonator."""
    y1 = filter_swept(exc, "bp", f1, q1) * gains[0]
    y2 = filter_swept(exc, "bp", f2, q2) * gains[1]
    y3 = filter_swept(exc, "bp", f3, q3) * gains[2]
    return y1 + y2 + y3


def add_at(buf: np.ndarray, start_sec: float, chunk: np.ndarray, gain: float = 1.0) -> None:
    idx = int(round(start_sec * SR))
    if idx >= len(buf) or idx + len(chunk) <= 0:
        return
    src_start = max(0, -idx)
    dst_start = max(0, idx)
    length = min(len(chunk) - src_start, len(buf) - dst_start)
    if length > 0:
        buf[dst_start : dst_start + length] += chunk[src_start : src_start + length] * gain


def minnaert_bubble(dur: float, f0: float, f1: float, damping: float = 28.0, phase0: float = 0.0) -> np.ndarray:
    """Physical Minnaert resonant liquid bubble chirp (rising pitch + exponential damping)."""
    t = time_axis(dur)
    tau = max(dur * 0.34, 0.006)
    freq = f0 + (f1 - f0) * (1.0 - np.exp(-t / tau))
    atk = np.clip(t / 0.0022, 0.0, 1.0)
    env = atk * np.exp(-damping * t)
    body = sine_sweep(freq, phase0) + 0.14 * sine_sweep(freq * 2.02, phase0)
    return body * env


def modal_strike(
    dur: float,
    modes: list[tuple[float, float, float]],
    rng: np.random.Generator,
    hit_brightness: float = 0.4,
) -> np.ndarray:
    """
    Inharmonic modal resonator bank (metal grates, prison bars, crystals, steel latches).
    modes: list of (freq_hz, amp, decay_sec)
    """
    t = time_axis(dur)
    out = np.zeros_like(t)
    for freq, amp, decay in modes:
        ph = rng.uniform(0.0, TWO_PI)
        atk = np.clip(t / 0.0012, 0.0, 1.0)
        out += amp * atk * np.exp(-t / max(decay, 0.005)) * np.sin(TWO_PI * freq * t + ph)
    if hit_brightness > 0:
        click = pink_noise(len(t), rng) * np.exp(-t / 0.0045)
        click = filter_static(click, "bp", 2800.0, 1.2)
        out += click * hit_brightness
    return out


def studio_reverb(
    x: np.ndarray,
    rt60: float = 0.85,
    wet: float = 0.28,
    damp_hz: float = 4200.0,
    pre_delay_ms: float = 12.0,
) -> np.ndarray:
    """
    Clean mono-compatible Schroeder/Freeverb studio reverb (4 damped comb filters + 2 allpass).
    Adds realistic spatial bloom (cavern, tank chamber, sanctuary) without metallic ringing.
    """
    if wet <= 0.0:
        return x
    n = len(x)
    pre = int(round(pre_delay_ms * 0.001 * SR))
    src = np.zeros(n, dtype=np.float64)
    if pre < n:
        src[pre:] = x[: n - pre]

    # Prime comb delay lengths (~25..41 ms)
    comb_delays = (1117, 1361, 1597, 1823)
    # 1-pole low-pass damping coefficient inside feedback path
    lp_a = math.exp(-TWO_PI * damp_hz / SR)
    comb_sum = np.zeros(n, dtype=np.float64)

    for d in comb_delays:
        g = 10.0 ** (-3.0 * (d / SR) / max(rt60, 0.08))
        g = min(g, 0.94)
        # Vectorized block recursion (block length <= d allows pure numpy slicing!)
        y = np.zeros(n, dtype=np.float64)
        lp_state = np.zeros(d, dtype=np.float64)
        # First block has no feedback
        first = min(d, n)
        y[:first] = src[:first]
        pos = d
        while pos < n:
            end = min(pos + d, n)
            blen = end - pos
            prev = y[pos - d : pos - d + blen]
            # Approximate per-sample 1-pole LP damping with causal lfilter on block
            damped = signal.lfilter([1.0 - lp_a], [1.0, -lp_a], prev)
            y[pos:end] = src[pos:end] + g * damped
            pos = end
        comb_sum += y

    wet_sig = comb_sum * 0.25

    # Two cascaded Schroeder allpass diffusers (prime delays ~5.1ms, ~1.7ms)
    for d, g in ((227, 0.5), (79, 0.45)):
        y = np.zeros(n, dtype=np.float64)
        first = min(d, n)
        y[:first] = -g * wet_sig[:first]
        pos = d
        while pos < n:
            end = min(pos + d, n)
            blen = end - pos
            y[pos:end] = -g * wet_sig[pos:end] + wet_sig[pos - d : pos - d + blen] + g * y[pos - d : pos - d + blen]
            pos = end
        wet_sig = y

    return (1.0 - wet) * x + wet * wet_sig


def make_seamless_loop(x: np.ndarray, crossfade_sec: float = 0.25) -> np.ndarray:
    """Folds tail into head via equal-power cosine/sine crossfade for click-free looping."""
    cf = int(round(crossfade_sec * SR))
    if cf <= 16 or cf * 3 >= len(x):
        return x
    body_len = len(x) - cf
    out = x[:body_len].copy()
    theta = np.linspace(0.0, 0.5 * math.pi, cf, endpoint=False)
    fade_in = np.sin(theta)
    fade_out = np.cos(theta)
    out[:cf] = out[:cf] * fade_in + x[body_len:] * fade_out
    return out


def soft_saturate(x: np.ndarray, drive: float = 1.25) -> np.ndarray:
    """Warm analog soft-knee saturation preserving low-level linearity."""
    if drive <= 1.0:
        return x
    peak = float(np.max(np.abs(x)))
    if peak < 1e-9:
        return x
    norm = x / peak
    sat = np.tanh(norm * drive) / math.tanh(drive)
    return sat * peak


def master_signal(
    x: np.ndarray,
    *,
    loop: bool = False,
    hp_hz: float = 26.0,
    lp_hz: float = 16500.0,
    drive: float = 1.22,
    fade_in_ms: float = 4.0,
    fade_out_ms: float = 25.0,
    target_db: float = TARGET_PEAK_DB,
) -> np.ndarray:
    """Studio mastering bus: DC-block HP, warm saturation, anti-sibilance LP, fades, peak norm."""
    y = np.asarray(x, dtype=np.float64)
    y = np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)
    y = y - np.mean(y)

    if loop:
        # Periodic-safe FFT bandpass (zero boundary transient on loops!)
        n = len(y)
        spec = np.fft.rfft(y)
        freqs = np.fft.rfftfreq(n, 1.0 / SR)
        hp_mask = np.where(freqs < hp_hz, 0.0, 1.0 / np.sqrt(1.0 + (hp_hz / np.maximum(freqs, 1e-3)) ** 6))
        lp_mask = 1.0 / np.sqrt(1.0 + (freqs / lp_hz) ** 6)
        spec[0] = 0.0
        y = np.fft.irfft(spec * hp_mask * lp_mask, n=n)
    else:
        sos_hp = signal.butter(2, hp_hz, btype="highpass", fs=SR, output="sos")
        sos_lp = signal.butter(2, lp_hz, btype="lowpass", fs=SR, output="sos")
        y = signal.sosfilt(sos_hp, y)
        y = signal.sosfilt(sos_lp, y)

    y = soft_saturate(y, drive=drive)

    if not loop:
        fi = min(int(round(fade_in_ms * 0.001 * SR)), len(y) // 6)
        fo = min(int(round(fade_out_ms * 0.001 * SR)), len(y) // 3)
        if fi > 1:
            y[:fi] *= 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fi))
        if fo > 1:
            y[-fo:] *= 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, fo))

    y = y - np.mean(y)
    peak = float(np.max(np.abs(y)))
    if peak < 1e-9:
        raise ValueError("Synthesized signal is silent!")
    target_lin = 10.0 ** (target_db / 20.0)
    return (y * (target_lin / peak)).astype(np.float32)


# ===========================================================================
# PART 1: 18 UPGRADED LATEXCRAFT V2.0 STUDIO SFX
# ===========================================================================


def sfx_vacbed_hiss() -> np.ndarray:
    rng = make_rng("vacbed_hiss")
    t = time_axis(2.15)
    n = len(t)
    # Two-stage pressurized vacuum draw-down airflow
    pnoise = pink_noise(n, rng)
    env_main = env_adsr(t, 0.09, 0.45, 0.72, 1.55, 0.24)
    f_valve_hi = 3450.0 * np.exp(-0.55 * t) + 760.0
    f_valve_lo = 920.0 * np.exp(-0.62 * t) + 250.0
    hiss_hi = filter_swept(pnoise, "bp", f_valve_hi, 3.2) * 0.62
    hiss_lo = filter_swept(pnoise, "bp", f_valve_lo, 2.6) * 0.55
    # Subtle 13.5 Hz diaphragm valve flutter
    flutter = 1.0 + 0.14 * np.sin(TWO_PI * 13.5 * t) * np.exp(-0.35 * t)
    # Deep vacuum chamber suction resonance
    chamber = sine_sweep(98.0 - 34.0 * (1.0 - np.exp(-t * 1.1))) * env_adsr(t, 0.18, 0.5, 0.65, 1.65, 0.22) * 0.34
    # Subtle taut elastomeric membrane pull creak mid-way
    creak_env = env_window(t, 0.45, 1.35, 0.18, 0.25)
    creak_f = 340.0 + 190.0 * np.sin(TWO_PI * 1.1 * (t - 0.45))
    creak = fm_tone(creak_f, 1.5, 0.9) * creak_env * 0.11
    mix = (hiss_hi + hiss_lo) * env_main * flutter + chamber + creak
    return master_signal(studio_reverb(mix, rt60=0.45, wet=0.14), drive=1.18)


def sfx_vacbed_seal() -> np.ndarray:
    rng = make_rng("vacbed_seal")
    t = time_axis(1.25)
    n = len(t)
    # 1. Airtight sub-bass membrane lock thump
    thump_f = 44.0 + 82.0 * np.exp(-t / 0.065)
    thump = sine_sweep(thump_f) * env_ad(t, 0.006, 0.16, 1.4) * 0.78
    # 2. Pneumatic check-valve mechanical clunk
    valve = modal_strike(0.35, [(420.0, 0.45, 0.045), (1180.0, 0.28, 0.03), (2350.0, 0.15, 0.02)], rng, 0.25)
    # 3. Glossy taut latex pull-seal harmonic glide
    glide_env = env_window(t, 0.04, 0.62, 0.04, 0.16)
    glide_f = 480.0 + 360.0 * np.sin(math.pi * np.clip((t - 0.04) / 0.52, 0.0, 1.0)) ** 0.85
    glide = (fm_tone(glide_f, 2.0, 0.65) + 0.35 * sine_sweep(glide_f * 0.5)) * glide_env * 0.36
    # 4. Crisp suction lock tail hiss
    tail_env = env_window(t, 0.12, 1.15, 0.05, 0.42)
    tail_f = 2200.0 * np.exp(-(t - 0.12) * 1.8) + 420.0
    tail = filter_swept(pink_noise(n, rng), "bp", tail_f, 3.0) * tail_env * 0.38
    mix = thump + glide + tail
    add_at(mix, 0.015, valve, 0.55)
    return master_signal(studio_reverb(mix, rt60=0.42, wet=0.16), drive=1.22)


def sfx_tank_splash_black() -> np.ndarray:
    rng = make_rng("tank_splash_black")
    dur = 1.45
    t = time_axis(dur)
    n = len(t)
    # Heavy gelatinous obsidian-latex plunge
    sub_f = 38.0 + 78.0 * np.exp(-t / 0.085)
    sub = sine_sweep(sub_f) * env_ad(t, 0.008, 0.24, 1.3) * 0.72
    # Viscous low-passed liquid sheet splash
    splash_f = 1350.0 * np.exp(-t * 2.2) + 210.0
    splash = filter_swept(pink_noise(n, rng), "bp", splash_f, 1.5) * env_ad(t, 0.015, 0.36, 1.1) * 0.58
    # Thick surface slap transient
    slap = filter_static(pink_noise(n, rng), "bp", 680.0, 2.4) * env_ad(t, 0.003, 0.045, 1.5) * 0.48
    mix = sub + splash + slap
    # 18 heavy viscous rising Minnaert bubbles
    for i in range(18):
        start = 0.03 + rng.uniform(0.0, 0.85) * (0.35 + 0.65 * (i / 18.0))
        f0 = rng.uniform(145.0, 340.0)
        f1 = f0 * rng.uniform(1.65, 2.45)
        b = minnaert_bubble(rng.uniform(0.055, 0.12), f0, f1, damping=rng.uniform(22.0, 38.0))
        add_at(mix, start, b, rng.uniform(0.16, 0.34))
    return master_signal(studio_reverb(mix, rt60=0.72, wet=0.26, damp_hz=2600.0), drive=1.24)


def sfx_tank_splash_white() -> np.ndarray:
    rng = make_rng("tank_splash_white")
    dur = 1.32
    t = time_axis(dur)
    n = len(t)
    # Slightly lighter, brighter glossy pearl-white liquid splash
    sub_f = 48.0 + 88.0 * np.exp(-t / 0.07)
    sub = sine_sweep(sub_f) * env_ad(t, 0.006, 0.20, 1.35) * 0.64
    splash_f = 2150.0 * np.exp(-t * 2.5) + 340.0
    splash = filter_swept(pink_noise(n, rng), "bp", splash_f, 1.6) * env_ad(t, 0.012, 0.32, 1.15) * 0.56
    slap = filter_static(pink_noise(n, rng), "bp", 1120.0, 2.2) * env_ad(t, 0.002, 0.04, 1.5) * 0.45
    mix = sub + splash + slap
    # 22 livelier pearl-gloss bubbles
    for i in range(22):
        start = 0.02 + rng.uniform(0.0, 0.78) * (0.3 + 0.7 * (i / 22.0))
        f0 = rng.uniform(240.0, 560.0)
        f1 = f0 * rng.uniform(1.75, 2.65)
        b = minnaert_bubble(rng.uniform(0.045, 0.095), f0, f1, damping=rng.uniform(26.0, 44.0))
        add_at(mix, start, b, rng.uniform(0.14, 0.30))
    return master_signal(studio_reverb(mix, rt60=0.68, wet=0.25, damp_hz=3800.0), drive=1.20)


def sfx_rope_launch() -> np.ndarray:
    rng = make_rng("rope_launch")
    t = time_axis(0.72)
    n = len(t)
    # Mechanical trigger click + compressed air pop
    mech = modal_strike(0.12, [(1250.0, 0.5, 0.018), (3100.0, 0.32, 0.012)], rng, 0.35)
    air_f = 2800.0 * np.exp(-t * 6.5) + 420.0
    air = filter_swept(pink_noise(n, rng), "bp", air_f, 2.2) * env_ad(t, 0.005, 0.16, 1.2) * 0.65
    # Elastic taut rubber tether Doppler whip-zing
    twang_f = 210.0 + 620.0 * np.exp(-t / 0.14) + 35.0 * np.sin(TWO_PI * 19.0 * t) * np.exp(-t * 4.5)
    twang = fm_tone(twang_f, 2.0, 1.3 * np.exp(-t * 3.5)) * env_ad(t, 0.012, 0.24, 1.3) * 0.55
    # High whistling cord trail
    whistle_f = 1650.0 * np.exp(-t * 3.2) + 520.0
    whistle = filter_swept(pink_noise(n, rng), "bp", whistle_f, 7.5) * env_window(t, 0.04, 0.66, 0.04, 0.22) * 0.35
    mix = air + twang + whistle
    add_at(mix, 0.0, mech, 0.62)
    return master_signal(studio_reverb(mix, rt60=0.35, wet=0.14), drive=1.24)


def sfx_rope_stake_plant() -> np.ndarray:
    rng = make_rng("rope_stake_plant")
    t = time_axis(0.78)
    n = len(t)
    # Deep ground-drive impact thump
    thump = sine_sweep(42.0 + 96.0 * np.exp(-t / 0.055)) * env_ad(t, 0.003, 0.18, 1.4) * 0.85
    # Steel spike modal ring
    spike = modal_strike(
        0.55,
        [(390.0, 0.48, 0.18), (1140.0, 0.35, 0.13), (2290.0, 0.22, 0.08), (3680.0, 0.12, 0.045)],
        rng,
        0.45,
    )
    # Gravel/earth crunch around stake
    crunch = filter_static(pink_noise(n, rng), "bp", 920.0, 1.2) * env_ad(t, 0.004, 0.095, 1.5) * 0.45
    # Rubber collar elastic settle twang
    settle_env = env_window(t, 0.08, 0.68, 0.02, 0.28)
    settle = sine_sweep(138.0 + 42.0 * np.exp(-(t - 0.08) * 9.0)) * settle_env * 0.26
    mix = thump + crunch + settle
    add_at(mix, 0.004, spike, 0.58)
    return master_signal(studio_reverb(mix, rt60=0.48, wet=0.18), drive=1.26)


def sfx_rope_snap() -> np.ndarray:
    rng = make_rng("rope_snap")
    t = time_axis(0.64)
    n = len(t)
    # Brief pre-snap elastic strain groan (0.00..0.075s)
    strain_env = env_window(t, 0.0, 0.085, 0.015, 0.01)
    strain = fm_tone(290.0 + 1800.0 * t, 1.5, 0.8) * strain_env * 0.25
    # Supersonic elastic rupture crack at 0.075s
    snap_t = np.maximum(t - 0.075, 0.0)
    crack_active = t >= 0.075
    crack = np.zeros(n)
    crack[crack_active] = filter_static(pink_noise(int(np.sum(crack_active)), rng), "bp", 2400.0, 0.9) * np.exp(
        -snap_t[crack_active] / 0.016
    )
    # Elastic whip-back zing + rubber slap recoil
    recoil_f = 160.0 + 780.0 * np.exp(-snap_t / 0.065)
    recoil = np.where(crack_active, fm_tone(recoil_f, 2.2, 1.5 * np.exp(-snap_t * 10.0)) * np.exp(-snap_t / 0.14), 0.0)
    # Secondary slap-back echo at 0.19s
    slap2 = minnaert_bubble(0.08, 340.0, 140.0, damping=36.0)
    mix = strain + crack * 0.95 + recoil * 0.60
    add_at(mix, 0.18, slap2, 0.24)
    return master_signal(studio_reverb(mix, rt60=0.40, wet=0.16), drive=1.28)


def sfx_bolas_throw() -> np.ndarray:
    rng = make_rng("bolas_throw")
    dur = 0.98
    t = time_axis(dur)
    n = len(t)
    # 3 accelerating spin whooshes (weighted steel spheres on chain)
    spin_phase = TWO_PI * (2.6 * t + 1.8 * t * t)
    whoosh_mod = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(spin_phase - 0.6)) ** 1.6
    env = env_adsr(t, 0.08, 0.35, 0.85, 0.68, 0.16)
    whoosh_f = 420.0 + 1320.0 * (0.5 + 0.5 * np.sin(spin_phase - 0.6))
    whoosh = filter_swept(pink_noise(n, rng), "bp", whoosh_f, 2.4) * whoosh_mod * env * 0.72
    # Low aerodynamic spin hum
    hum = sine_sweep(135.0 + 65.0 * np.sin(spin_phase)) * whoosh_mod * env * 0.22
    mix = whoosh + hum
    # Chain-link clinks synced with spin peaks
    for hit_t in (0.09, 0.24, 0.38, 0.51, 0.63, 0.75):
        clink = modal_strike(
            0.09,
            [
                (rng.uniform(2200.0, 2700.0), 0.35, 0.032),
                (rng.uniform(4100.0, 5100.0), 0.22, 0.022),
            ],
            rng,
            0.18,
        )
        add_at(mix, hit_t, clink, rng.uniform(0.24, 0.42))
    return master_signal(studio_reverb(mix, rt60=0.38, wet=0.14), drive=1.18)


def sfx_bolas_cage_slam() -> np.ndarray:
    rng = make_rng("bolas_cage_slam")
    t = time_axis(0.95)
    n = len(t)
    # Massive seismic cage drop boom
    boom = sine_sweep(34.0 + 72.0 * np.exp(-t / 0.075)) * env_ad(t, 0.004, 0.26, 1.3) * 0.85
    # Heavy interlocking steel-bar prison cage clang
    cage = modal_strike(
        0.78,
        [
            (245.0, 0.55, 0.32),
            (518.0, 0.46, 0.26),
            (892.0, 0.38, 0.20),
            (1540.0, 0.28, 0.14),
            (2680.0, 0.18, 0.09),
            (4120.0, 0.10, 0.05),
        ],
        rng,
        0.52,
    )
    # Secondary latch-bar lock clack at 0.11s
    latch = modal_strike(0.28, [(640.0, 0.45, 0.09), (1860.0, 0.32, 0.055)], rng, 0.30)
    # Vulcanized rubber base bounce dampener
    rubber = sine_sweep(92.0 - 28.0 * np.exp(-t * 8.0)) * env_window(t, 0.02, 0.36, 0.01, 0.18) * 0.34
    mix = boom + rubber
    add_at(mix, 0.0, cage, 0.68)
    add_at(mix, 0.105, latch, 0.45)
    return master_signal(studio_reverb(mix, rt60=0.78, wet=0.25, damp_hz=3600.0), drive=1.28)


def sfx_cross_latch() -> np.ndarray:
    rng = make_rng("cross_latch")
    t = time_axis(0.68)
    mix = np.zeros_like(t)
    # Twin precision ratchet clicks (0.00s & 0.095s)
    r1 = modal_strike(0.08, [(1680.0, 0.45, 0.018), (3650.0, 0.35, 0.012)], rng, 0.35)
    r2 = modal_strike(0.08, [(1920.0, 0.48, 0.018), (4120.0, 0.32, 0.012)], rng, 0.32)
    add_at(mix, 0.005, r1, 0.55)
    add_at(mix, 0.095, r2, 0.62)
    # Heavy machined steel cuff lock-in slam at 0.185s
    lock = modal_strike(
        0.42,
        [(480.0, 0.55, 0.14), (1320.0, 0.42, 0.095), (2740.0, 0.28, 0.055), (4650.0, 0.14, 0.03)],
        rng,
        0.48,
    )
    add_at(mix, 0.185, lock, 0.82)
    # Padded rubber cuff dampened thud
    thud_t = time_axis(0.22)
    thud = sine_sweep(58.0 + 75.0 * np.exp(-thud_t / 0.035)) * env_ad(thud_t, 0.003, 0.08, 1.5)
    add_at(mix, 0.185, thud, 0.52)
    return master_signal(studio_reverb(mix, rt60=0.42, wet=0.16), drive=1.24)


def sfx_shower_spray() -> np.ndarray:
    rng = make_rng("shower_spray")
    dur = 2.65
    t = time_axis(dur)
    n = len(t)
    # Brass nozzle valve hiss opening into pressurized warm glossy spray
    valve = filter_swept(pink_noise(n, rng), "bp", 1200.0 + 2600.0 * np.exp(-t * 5.0), 3.0) * env_ad(t, 0.015, 0.16) * 0.45
    # Lush dual-band mist stream
    env_mist = env_adsr(t, 0.12, 0.4, 0.84, 2.05, 0.30)
    p = pink_noise(n, rng)
    w = rng.standard_normal(n)
    mist_body = filter_static(p, "bp", 1320.0, 0.85) * 0.58
    mist_air = filter_static(w, "bp", 3350.0, 1.15) * 0.22
    # Natural water-pressure shimmer modulation
    shimmer = 1.0 + 0.12 * np.sin(TWO_PI * 3.2 * t) + 0.08 * np.sin(TWO_PI * 7.7 * t)
    mix = valve + (mist_body + mist_air) * env_mist * shimmer
    # Dense delicate micro-droplet patter against tiled floor
    for _ in range(44):
        st = rng.uniform(0.14, 2.25)
        f0 = rng.uniform(620.0, 1650.0)
        b = minnaert_bubble(rng.uniform(0.018, 0.042), f0, f0 * 1.55, damping=rng.uniform(75.0, 130.0))
        add_at(mix, st, b, rng.uniform(0.05, 0.12))
    return master_signal(studio_reverb(mix, rt60=0.58, wet=0.22, damp_hz=5200.0), drive=1.14)


def sfx_pet_bowl_lap() -> np.ndarray:
    rng = make_rng("pet_bowl_lap")
    t = time_axis(0.58)
    mix = np.zeros_like(t)
    # Two playful viscous liquid lapping motions
    for offset, pitch_mul in ((0.03, 1.0), (0.28, 1.14)):
        lt = time_axis(0.24)
        # Soft viscous surface draw
        draw_f = (260.0 + 440.0 * np.sin(math.pi * np.clip(lt / 0.16, 0.0, 1.0))) * pitch_mul
        draw = filter_swept(pink_noise(len(lt), rng), "bp", draw_f, 3.6) * env_ad(lt, 0.025, 0.085, 1.3) * 0.55
        b1 = minnaert_bubble(0.075, 290.0 * pitch_mul, 680.0 * pitch_mul, damping=34.0)
        b2 = minnaert_bubble(0.055, 420.0 * pitch_mul, 890.0 * pitch_mul, damping=44.0)
        add_at(mix, offset, draw, 0.72)
        add_at(mix, offset + 0.045, b1, 0.48)
        add_at(mix, offset + 0.095, b2, 0.28)
    # Subtle warm steel/ceramic bowl rim resonance
    rim = modal_strike(0.18, [(1120.0, 0.12, 0.07), (2640.0, 0.07, 0.04)], rng, 0.05)
    add_at(mix, 0.04, rim, 0.35)
    return master_signal(studio_reverb(mix, rt60=0.32, wet=0.14), drive=1.16)


def sfx_portal_hum() -> np.ndarray:
    """Seamless 4.00s surreal Latex Dimension rift loop (integer cycles -> zero seam!)."""
    rng = make_rng("portal_hum")
    dur = 4.00
    t = time_axis(dur)
    n = len(t)
    # All frequencies snapped to exact integer cycles over 4.00s (0.25 Hz grid)
    def snap(hz: float) -> float:
        return round(hz * dur) / dur

    f_root = snap(65.5)   # ~C2
    f_fifth = snap(98.25) # ~G2
    f_oct = snap(131.0)   # ~C3
    f_ninth = snap(147.0) # ~D3
    f_shimmer = snap(393.0)

    # Slow breathing LFO (exact 1 cycle and 2 cycles per 4s)
    lfo1 = 0.5 + 0.5 * np.sin(TWO_PI * 0.25 * t)
    lfo2 = 0.5 + 0.5 * np.sin(TWO_PI * 0.50 * t + 1.1)

    # Warm detuned analog pad harmonics (exact integer detune +/- 0.25 Hz)
    pad = (
        0.48 * np.sin(TWO_PI * f_root * t)
        + 0.24 * np.sin(TWO_PI * (f_root + 0.25) * t + 0.5)
        + 0.28 * np.sin(TWO_PI * f_fifth * t + 0.9)
        + 0.22 * np.sin(TWO_PI * f_oct * t + 1.7) * (0.65 + 0.35 * lfo1)
        + 0.14 * np.sin(TWO_PI * (f_oct - 0.25) * t + 2.4)
        + 0.12 * np.sin(TWO_PI * f_ninth * t + 0.4) * (0.4 + 0.6 * lfo2)
        + 0.08 * np.sin(TWO_PI * f_shimmer * t + 1.2 * np.sin(TWO_PI * 0.5 * t)) * (0.35 + 0.65 * lfo1)
    )
    # Periodic surreal viscous shimmer airflow
    air = periodic_band_noise(n, 220.0, 1450.0, slope=0.9, rng=rng) * (0.14 + 0.10 * lfo1)
    # Subtle resonant sub-warble
    warble = np.sin(TWO_PI * snap(196.5) * t + 0.45 * np.sin(TWO_PI * 0.75 * t)) * 0.09
    mix = pad + air + warble
    return master_signal(mix, loop=True, hp_hz=28.0, lp_hz=9000.0, drive=1.18)


def sfx_cultist_chant() -> np.ndarray:
    rng = make_rng("cultist_chant")
    dur = 2.40
    t = time_axis(dur)
    n = len(t)
    # 3-syllable dark liturgical formant chant (/o/ -> /a/ -> /u/)
    vibrato = 1.0 + 0.016 * np.sin(TWO_PI * 5.2 * t)
    pitch = np.where(t < 0.78, 124.0, np.where(t < 1.52, 138.6, 116.5))
    # Smooth pitch transitions
    sos_smooth = signal.butter(2, 8.0, btype="lowpass", fs=SR, output="sos")
    pitch = signal.sosfiltfilt(sos_smooth, pitch) * vibrato

    # Dual unison choir voices (baritone lead + sub-fifth shadow)
    v1 = glottal_train(pitch, brightness=0.48)
    v2 = glottal_train(pitch * 0.749, brightness=0.35) * 0.45
    breath = filter_static(pink_noise(n, rng), "bp", 1200.0, 1.5) * 0.12
    exc = v1 + v2 + breath

    # Vowel trajectories: /o/ (450, 820, 2400) -> /a/ (700, 1150, 2550) -> /u/ (320, 680, 2250)
    f1 = signal.sosfiltfilt(sos_smooth, np.where(t < 0.78, 450.0, np.where(t < 1.52, 690.0, 330.0)))
    f2 = signal.sosfiltfilt(sos_smooth, np.where(t < 0.78, 820.0, np.where(t < 1.52, 1160.0, 690.0)))
    f3 = signal.sosfiltfilt(sos_smooth, np.where(t < 0.78, 2380.0, np.where(t < 1.52, 2560.0, 2220.0)))

    voice = formant_voice(exc, f1, f2, f3, q1=7.0, q2=9.5, q3=12.0)
    syl_env = (
        env_window(t, 0.04, 0.80, 0.09, 0.14) * 0.90
        + env_window(t, 0.74, 1.56, 0.09, 0.14) * 1.00
        + env_window(t, 1.48, 2.28, 0.10, 0.34) * 0.85
    )
    mix = voice * np.clip(syl_env, 0.0, 1.0)
    return master_signal(studio_reverb(mix, rt60=1.25, wet=0.38, damp_hz=2800.0), drive=1.18)


def sfx_leviathan_roar() -> np.ndarray:
    rng = make_rng("leviathan_roar")
    dur = 3.40
    t = time_axis(dur)
    n = len(t)
    # Colossal abyssal boss roar: surging fundamental sweeping 142 Hz -> 44 Hz
    f_fund = 44.0 + 98.0 * np.exp(-np.maximum(t - 0.18, 0.0) / 1.15) * (0.75 + 0.25 * np.sin(math.pi * np.clip(t / 0.45, 0.0, 1.0)))
    growl_fm = 1.0 + 0.065 * np.sin(TWO_PI * 24.0 * t) * env_window(t, 0.1, 2.6, 0.2, 0.6)
    glottal = glottal_train(f_fund * growl_fm, brightness=0.72)
    sub_beast = sine_sweep(f_fund * 0.5) * 0.55

    # Monstrous sweeping throat formants
    f1 = 220.0 + 260.0 * np.exp(-t * 0.75)
    f2 = 620.0 + 480.0 * np.exp(-t * 0.9)
    f3 = 1480.0 + 620.0 * np.exp(-t * 1.1)
    roar_env = env_adsr(t, 0.20, 0.85, 0.78, 2.35, 0.42)
    throat = formant_voice(glottal + 0.35 * pink_noise(n, rng), f1, f2, f3, q1=4.5, q2=6.0, q3=7.0)
    # Viscous churning latex-goo undertone
    sludge = filter_swept(brown_noise(n, rng), "bp", 260.0 + 180.0 * np.sin(TWO_PI * 1.8 * t), 2.5) * 0.42
    mix = (throat * 0.88 + sub_beast * 0.48 + sludge * 0.35) * roar_env
    # Massive cavernous cathedral/citadel decay
    return master_signal(studio_reverb(mix, rt60=1.55, wet=0.34, damp_hz=2600.0), drive=1.32)


def sfx_leviathan_tentacle_slam() -> np.ndarray:
    rng = make_rng("leviathan_tentacle_slam")
    dur = 1.50
    t = time_axis(dur)
    n = len(t)
    # 1. Heavy air displacement whip whoosh (0.00..0.22s)
    whoosh_env = env_window(t, 0.0, 0.24, 0.08, 0.03)
    whoosh_f = 220.0 + 980.0 * np.clip(t / 0.20, 0.0, 1.0)
    whoosh = filter_swept(pink_noise(n, rng), "bp", whoosh_f, 1.8) * whoosh_env * 0.52

    # 2. Colossal seismic slam impact at 0.20s
    it = np.maximum(t - 0.20, 0.0)
    hit = t >= 0.20
    boom = np.where(hit, sine_sweep(30.0 + 102.0 * np.exp(-it / 0.095)) * np.exp(-it / 0.34), 0.0) * 0.92
    # Heavy rubber-flesh slap crack
    slap = np.where(hit, filter_static(pink_noise(n, rng), "bp", 780.0, 1.1) * np.exp(-it / 0.075), 0.0) * 0.72
    # Stone/goo scatter rumble
    rumble = np.where(hit, filter_static(brown_noise(n, rng), "lp", 320.0, 0.8) * np.exp(-it / 0.42), 0.0) * 0.45

    mix = whoosh + boom + slap + rumble
    # Heavy viscous goo splatter drops after impact
    for _ in range(14):
        st = 0.24 + rng.uniform(0.0, 0.65)
        f0 = rng.uniform(140.0, 380.0)
        b = minnaert_bubble(rng.uniform(0.05, 0.11), f0, f0 * 1.9, damping=rng.uniform(24.0, 42.0))
        add_at(mix, st, b, rng.uniform(0.14, 0.28))
    return master_signal(studio_reverb(mix, rt60=0.95, wet=0.28, damp_hz=2500.0), drive=1.30)


def sfx_latex_tree_fruit_pop() -> np.ndarray:
    rng = make_rng("latex_tree_fruit_pop")
    t = time_axis(0.55)
    mix = np.zeros_like(t)
    # Brief elastic stem tension tug (0.00..0.06s)
    tug_env = env_window(t, 0.0, 0.065, 0.012, 0.012)
    tug = sine_sweep(220.0 + 1800.0 * t) * tug_env * 0.22
    mix += tug
    # Juicy hollow resin-pod pop at 0.055s
    pop = minnaert_bubble(0.16, 195.0, 680.0, damping=26.0)
    add_at(mix, 0.055, pop, 0.92)
    # Crisp soft wet snap
    snap_t = time_axis(0.06)
    snap = filter_static(pink_noise(len(snap_t), rng), "bp", 1850.0, 2.2) * np.exp(-snap_t / 0.012)
    add_at(mix, 0.055, snap, 0.36)
    # Warm crystalline harmonic sparkle (rose-resin chime)
    sparkle = modal_strike(
        0.42,
        [(1046.5, 0.24, 0.18), (1568.0, 0.16, 0.15), (2093.0, 0.09, 0.11)],
        rng,
        0.04,
    )
    add_at(mix, 0.07, sparkle, 0.42)
    # Tiny follow-up wet droplet
    add_at(mix, 0.22, minnaert_bubble(0.06, 520.0, 1180.0, damping=48.0), 0.20)
    return master_signal(studio_reverb(mix, rt60=0.45, wet=0.20), drive=1.14)


def sfx_goo_heal_pulse() -> np.ndarray:
    rng = make_rng("goo_heal_pulse")
    dur = 1.72
    t = time_axis(dur)
    n = len(t)
    # Warm restorative major-9th crystalline shimmer chord (C4-G4-D5-E5-B5)
    notes = [(261.63, 0.40, 0.00), (392.00, 0.32, 0.05), (587.33, 0.28, 0.11), (659.25, 0.25, 0.17), (987.77, 0.18, 0.24)]
    mix = np.zeros(n, dtype=np.float64)
    for freq, amp, onset in notes:
        nt = np.maximum(t - onset, 0.0)
        active = t >= onset
        env = np.where(active, env_ad(nt, 0.065, 0.52, 1.15), 0.0)
        # Gentle chorus shimmer via slight paired detune
        tone = (
            0.65 * np.sin(TWO_PI * freq * nt)
            + 0.35 * np.sin(TWO_PI * (freq * 1.004) * nt + 0.7)
            + 0.16 * np.sin(TWO_PI * (freq * 2.0) * nt + 0.3) * np.exp(-nt * 2.5)
        )
        mix += tone * env * amp
    # Soothing warm viscous fluid bloom underneath
    swell_f = 240.0 + 420.0 * np.sin(math.pi * np.clip(t / 1.35, 0.0, 1.0))
    swell = filter_swept(pink_noise(n, rng), "bp", swell_f, 3.2) * env_window(t, 0.02, 1.55, 0.22, 0.55) * 0.26
    sub = sine_sweep(130.81 + 12.0 * np.sin(TWO_PI * 1.2 * t)) * env_window(t, 0.0, 1.45, 0.18, 0.55) * 0.24
    mix += swell + sub
    return master_signal(studio_reverb(mix, rt60=0.95, wet=0.34, damp_hz=5500.0), drive=1.12)


# ===========================================================================
# PART 2: NIGHT GOO-ORB RAIN FX (2 events, 5 variants)
# ===========================================================================


def _make_goo_rain_whistle(variant: int) -> np.ndarray:
    rng = make_rng(f"goo_rain_whistle_{variant}")
    dur = 0.76 if variant == 1 else 0.84
    t = time_axis(dur)
    n = len(t)
    # Soft descending viscous drop air-sheen whoosh + hollow glassy Doppler tone
    f_start = 2150.0 if variant == 1 else 1820.0
    f_end = 420.0 if variant == 1 else 350.0
    f_air = f_end + (f_start - f_end) * np.exp(-t * (2.6 if variant == 1 else 2.2))
    env = env_window(t, 0.02, dur - 0.04, 0.12, 0.18)
    air = filter_swept(pink_noise(n, rng), "bp", f_air, 4.2) * env * 0.65
    # Dreamy glassy hollow orb descent tone
    f_orb = (740.0 if variant == 1 else 620.0) * np.exp(-t * 1.55) + 185.0
    flutter = 1.0 + 0.08 * np.sin(TWO_PI * (9.5 if variant == 1 else 7.8) * t)
    orb = sine_sweep(f_orb) * env * flutter * 0.34
    # Soft low viscous slip-stream body
    slip = filter_swept(brown_noise(n, rng), "bp", f_orb * 0.85, 2.0) * env * 0.25
    mix = air + orb + slip
    return master_signal(studio_reverb(mix, rt60=0.52, wet=0.22, damp_hz=3600.0), drive=1.12)


def _make_goo_rain_splash(variant: int) -> np.ndarray:
    rng = make_rng(f"goo_rain_splash_{variant}")
    dur = (0.68, 0.74, 0.64)[variant - 1]
    t = time_axis(dur)
    n = len(t)
    # Lush glossy wet splat + resonant sub-pop!
    sub_base = (48.0, 42.0, 56.0)[variant - 1]
    sub_jump = (108.0, 96.0, 124.0)[variant - 1]
    sub_pop = sine_sweep(sub_base + sub_jump * np.exp(-t / 0.042)) * env_ad(t, 0.004, 0.13, 1.35) * 0.76
    # Glossy surface splat burst
    splat_f = (1650.0, 1380.0, 1920.0)[variant - 1] * np.exp(-t * 4.8) + 280.0
    splat = filter_swept(pink_noise(n, rng), "bp", splat_f, 1.8) * env_ad(t, 0.006, 0.15, 1.25) * 0.56
    # Core resonant goo bloop
    bloop = minnaert_bubble(0.11, (190.0, 165.0, 225.0)[variant - 1], (520.0, 450.0, 610.0)[variant - 1], damping=28.0)
    mix = sub_pop + splat
    add_at(mix, 0.008, bloop, 0.64)
    # Multi-droplet glossy splash burst ring (5-8 distinct rising plinks)
    n_drops = (6, 8, 5)[variant - 1]
    for i in range(n_drops):
        st = 0.035 + i * rng.uniform(0.032, 0.058) + rng.uniform(0.0, 0.025)
        f0 = rng.uniform(360.0, 740.0) * (1.0 + 0.08 * variant)
        f1 = f0 * rng.uniform(1.65, 2.35)
        d = minnaert_bubble(rng.uniform(0.04, 0.085), f0, f1, damping=rng.uniform(32.0, 56.0))
        add_at(mix, st, d, rng.uniform(0.16, 0.32))
    return master_signal(studio_reverb(mix, rt60=0.55, wet=0.22, damp_hz=4200.0), drive=1.18)


# ===========================================================================
# PART 3: DIMENSION AMBIENCE (3 events, 6 files)
# ===========================================================================


def sfx_dim_ambient_wind() -> np.ndarray:
    """Seamless 8.00s surreal warm twilight wind & distant rubber resonance loop."""
    rng = make_rng("dim_ambient_wind")
    dur = 8.00
    t = time_axis(dur)
    n = len(t)
    # Exact periodic modulation cycles (0.125 Hz, 0.25 Hz, 0.375 Hz)
    swell1 = 0.58 + 0.42 * np.sin(TWO_PI * 0.125 * t)
    swell2 = 0.55 + 0.45 * np.sin(TWO_PI * 0.250 * t + 1.4)
    swell3 = 0.50 + 0.50 * np.sin(TWO_PI * 0.375 * t + 2.7)

    # Layer 1: Warm hollow low-mid canyon wind (130..580 Hz)
    wind_lo = periodic_band_noise(n, 130.0, 580.0, slope=0.65, rng=rng) * swell1 * 0.58
    # Layer 2: Silky twilight upper-canopy air sigh (620..2200 Hz)
    wind_hi = periodic_band_noise(n, 620.0, 2200.0, slope=1.15, rng=rng) * swell2 * 0.30
    # Layer 3: Distant surreal hollow rubber-dome resonance (exact integer cycles!)
    f1 = round(55.0 * dur) / dur     # A1
    f2 = round(82.5 * dur) / dur     # E2
    f3 = round(165.0 * dur) / dur    # E3
    f4 = round(247.5 * dur) / dur    # B3
    res = (
        0.26 * np.sin(TWO_PI * f1 * t) * (0.6 + 0.4 * swell1)
        + 0.18 * np.sin(TWO_PI * f2 * t + 0.8) * (0.5 + 0.5 * swell2)
        + 0.10 * np.sin(TWO_PI * f3 * t + 1.5) * swell3
        + 0.05 * np.sin(TWO_PI * f4 * t + 0.3) * swell2 * swell3
    )
    mix = wind_lo + wind_hi + res
    return master_signal(mix, loop=True, hp_hz=28.0, lp_hz=6800.0, drive=1.10)


def _make_dim_ambient_drip(variant: int) -> np.ndarray:
    rng = make_rng(f"dim_ambient_drip_{variant}")
    dur = (1.22, 1.38, 1.16)[variant - 1]
    t = time_axis(dur)
    mix = np.zeros_like(t)
    # Primary glossy cavern/canopy Minnaert droplet
    f0 = (520.0, 390.0, 670.0)[variant - 1]
    f1 = (1520.0, 1140.0, 1890.0)[variant - 1]
    d1 = minnaert_bubble(0.085, f0, f1, damping=36.0)
    add_at(mix, 0.03, d1, 0.90)
    # Subtle glossy surface impact micro-click
    clk_t = time_axis(0.025)
    clk = filter_static(pink_noise(len(clk_t), rng), "bp", f1 * 1.1, 2.5) * np.exp(-clk_t / 0.004)
    add_at(mix, 0.028, clk, 0.18)
    # Variant 2 has an organic secondary smaller echo-drip from hanging tendril
    if variant == 2:
        d2 = minnaert_bubble(0.065, 590.0, 1620.0, damping=44.0)
        add_at(mix, 0.29, d2, 0.52)
    elif variant == 3:
        d2 = minnaert_bubble(0.05, 810.0, 2100.0, damping=55.0)
        add_at(mix, 0.17, d2, 0.30)
    # Rich reverberant cavernous canopy decay
    return master_signal(studio_reverb(mix, rt60=1.25, wet=0.46, damp_hz=3600.0, pre_delay_ms=18.0), drive=1.10)


def _make_dim_crystal_chime(variant: int) -> np.ndarray:
    rng = make_rng(f"dim_crystal_chime_{variant}")
    dur = 2.25 if variant == 1 else 2.48
    t = time_axis(dur)
    # Warm rose-resin crystalline pentatonic harmonic shimmer
    if variant == 1:
        chord = [
            (739.99, 0.48, 0.92),   # F#5
            (1108.73, 0.36, 0.85),  # C#6
            (1479.98, 0.24, 0.72),  # F#6
            (1864.66, 0.16, 0.58),  # A#6
            (2959.96, 0.08, 0.38),  # F#7 shimmer
        ]
    else:
        chord = [
            (622.25, 0.46, 1.02),   # D#5
            (932.33, 0.36, 0.92),   # A#5
            (1396.91, 0.26, 0.78),  # F6
            (1864.66, 0.17, 0.62),  # A#6
            (2489.02, 0.09, 0.42),  # D#7 shimmer
        ]
    mix = np.zeros_like(t)
    for idx, (freq, amp, decay) in enumerate(chord):
        onset = idx * 0.042
        nt = np.maximum(t - onset, 0.0)
        active = t >= onset
        shimmer = 1.0 + 0.10 * np.sin(TWO_PI * (3.8 + idx * 0.7) * nt)
        atk = np.clip(nt / 0.014, 0.0, 1.0)
        tone = (
            0.72 * np.sin(TWO_PI * freq * nt)
            + 0.28 * np.sin(TWO_PI * (freq * 1.0032) * nt + 0.6)
        )
        mix += np.where(active, tone * atk * np.exp(-nt / decay) * shimmer * amp, 0.0)
    # Soft warm air halo
    halo = filter_static(pink_noise(len(t), rng), "bp", 2200.0, 2.5) * env_ad(t, 0.08, 0.45, 1.2) * 0.08
    return master_signal(studio_reverb(mix + halo, rt60=1.45, wet=0.42, damp_hz=6200.0), drive=1.08)


# ===========================================================================
# PART 4: NEW MOBS PACK A (12 sound events: Prowler, Weaver, Swooper)
# ===========================================================================


def sfx_prowler_idle() -> np.ndarray:
    rng = make_rng("prowler_idle")
    t = time_axis(1.38)
    n = len(t)
    # Low feline stealth purr-rumble (26 Hz purr modulation over 84 Hz throat fundamental)
    env = env_window(t, 0.05, 1.32, 0.22, 0.34)
    purr_mod = 0.55 + 0.45 * np.sin(TWO_PI * 25.5 * t)
    f_pitch = 86.0 - 14.0 * (t / 1.38) + 4.0 * np.sin(TWO_PI * 3.0 * t)
    growl = glottal_train(f_pitch, brightness=0.38) * purr_mod
    throat = formant_voice(growl, np.full(n, 260.0), np.full(n, 640.0), np.full(n, 1620.0), 4.5, 6.0, 8.0)
    # Sleek glossy rubber-hide rub/breath whisper
    rub = filter_swept(pink_noise(n, rng), "bp", 950.0 + 380.0 * np.sin(TWO_PI * 1.4 * t), 3.0) * 0.20
    mix = (throat * 0.85 + rub) * env
    return master_signal(studio_reverb(mix, rt60=0.45, wet=0.16), drive=1.22)


def sfx_prowler_pounce() -> np.ndarray:
    rng = make_rng("prowler_pounce")
    t = time_axis(0.78)
    n = len(t)
    # Fierce panther lunge snarl-hiss + whip-snap elastic slash
    f_pitch = 195.0 * np.exp(-t * 2.1) + 92.0
    snarl = glottal_train(f_pitch, brightness=0.80) + 0.45 * pink_noise(n, rng)
    f1 = 460.0 + 280.0 * np.exp(-t * 3.5)
    f2 = 1280.0 + 520.0 * np.exp(-t * 3.2)
    f3 = 2450.0 + 450.0 * np.exp(-t * 2.8)
    voice = formant_voice(snarl, f1, f2, f3, 4.0, 5.5, 7.0) * env_ad(t, 0.018, 0.24, 1.25)
    # Coiled latex whip-snap lunge whoosh
    whip_f = 2900.0 * np.exp(-t * 5.2) + 460.0
    whip = filter_swept(pink_noise(n, rng), "bp", whip_f, 1.6) * env_ad(t, 0.008, 0.14, 1.3) * 0.72
    sub = sine_sweep(58.0 + 95.0 * np.exp(-t / 0.045)) * env_ad(t, 0.004, 0.10, 1.5) * 0.45
    mix = voice * 0.72 + whip + sub
    return master_signal(studio_reverb(mix, rt60=0.40, wet=0.15), drive=1.28)


def sfx_prowler_hurt() -> np.ndarray:
    rng = make_rng("prowler_hurt")
    t = time_axis(0.58)
    n = len(t)
    # Sharp yelping feline slick growl
    f_pitch = 155.0 + 290.0 * np.exp(-t / 0.11)
    exc = glottal_train(f_pitch, brightness=0.72) + 0.30 * pink_noise(n, rng)
    voice = formant_voice(
        exc,
        520.0 + 260.0 * np.exp(-t * 5.0),
        1420.0 + 420.0 * np.exp(-t * 4.5),
        np.full(n, 2600.0),
        5.0,
        6.5,
        8.0,
    ) * env_ad(t, 0.010, 0.17, 1.3)
    # Wet rubber recoil thwack
    thwack = sine_sweep(68.0 + 140.0 * np.exp(-t / 0.03)) * env_ad(t, 0.003, 0.07, 1.5) * 0.48
    return master_signal(studio_reverb(voice * 0.78 + thwack, rt60=0.35, wet=0.14), drive=1.24)


def sfx_prowler_death() -> np.ndarray:
    rng = make_rng("prowler_death")
    dur = 1.45
    t = time_axis(dur)
    n = len(t)
    # Descending slick snarl collapsing into glossy puddle melt
    f_pitch = 56.0 + 195.0 * np.exp(-t / 0.42)
    exc = glottal_train(f_pitch, brightness=0.55 * np.exp(-t * 0.8) + 0.15) + 0.32 * pink_noise(n, rng)
    voice = formant_voice(
        exc,
        240.0 + 340.0 * np.exp(-t * 1.8),
        620.0 + 680.0 * np.exp(-t * 1.6),
        np.full(n, 1750.0),
        4.5,
        6.0,
        8.0,
    ) * env_adsr(t, 0.025, 0.42, 0.48, 0.82, 0.32)
    # Wet puddle dissolve bubbles
    mix = voice * 0.76
    for _ in range(10):
        st = rng.uniform(0.38, 1.18)
        f0 = rng.uniform(160.0, 380.0)
        add_at(mix, st, minnaert_bubble(0.075, f0, f0 * 1.8, damping=30.0), rng.uniform(0.14, 0.28))
    return master_signal(studio_reverb(mix, rt60=0.65, wet=0.22), drive=1.24)


def sfx_weaver_idle() -> np.ndarray:
    rng = make_rng("weaver_idle")
    t = time_axis(1.12)
    mix = np.zeros_like(t)
    # Rhythmic arachnid rubber-chitin mandible chittering clicks
    clicks = (0.06, 0.14, 0.21, 0.36, 0.43, 0.50, 0.76, 0.84, 0.93)
    for st in clicks:
        base_f = rng.uniform(860.0, 1480.0)
        clk = modal_strike(
            0.055,
            [(base_f, 0.52, 0.014), (base_f * 2.15, 0.36, 0.010), (base_f * 3.4, 0.18, 0.007)],
            rng,
            0.28,
        )
        add_at(mix, st, clk, rng.uniform(0.45, 0.82))
    # Subtle taut rubber-web creak underneath
    creak_env = env_window(t, 0.25, 0.85, 0.12, 0.18)
    creak = fm_tone(290.0 + 110.0 * np.sin(TWO_PI * 3.5 * t), 2.5, 0.85) * creak_env * 0.16
    mix += creak
    return master_signal(studio_reverb(mix, rt60=0.38, wet=0.15), drive=1.18)


def sfx_weaver_spit() -> np.ndarray:
    rng = make_rng("weaver_spit")
    t = time_axis(0.72)
    n = len(t)
    # Quick mandible click prep (0.00..0.06s)
    prep = modal_strike(0.06, [(1320.0, 0.45, 0.012), (2880.0, 0.30, 0.009)], rng, 0.22)
    # Pressurized wet goo-web squirt launch at 0.05s
    st = np.maximum(t - 0.05, 0.0)
    act = t >= 0.05
    squirt_f = 340.0 + 1750.0 * np.exp(-st * 7.0) + 420.0 * np.sin(TWO_PI * 16.0 * st) * np.exp(-st * 6.0)
    squirt = np.where(act, filter_swept(pink_noise(n, rng), "bp", squirt_f, 2.4) * env_ad(st, 0.010, 0.19, 1.25), 0.0)
    # Elastic goo-glob pop + whip
    glob = minnaert_bubble(0.11, 240.0, 740.0, damping=28.0)
    elastic = np.where(act, fm_tone(420.0 * np.exp(-st * 3.8) + 160.0, 2.0, 1.1) * env_ad(st, 0.008, 0.16, 1.3), 0.0)
    mix = squirt * 0.82 + elastic * 0.36
    add_at(mix, 0.0, prep, 0.50)
    add_at(mix, 0.06, glob, 0.58)
    for k in range(4):
        add_at(mix, 0.14 + k * 0.065, minnaert_bubble(0.05, 420.0 + k * 90.0, 920.0 + k * 140.0, damping=42.0), 0.22)
    return master_signal(studio_reverb(mix, rt60=0.40, wet=0.16), drive=1.22)


def sfx_weaver_hurt() -> np.ndarray:
    rng = make_rng("weaver_hurt")
    t = time_axis(0.55)
    n = len(t)
    # Frantic high rubber-chitin screech-chitter
    f_car = 560.0 + 980.0 * np.exp(-t / 0.14) + 180.0 * np.sin(TWO_PI * 38.0 * t)
    screech = fm_tone(f_car, 1.68, 2.1 * np.exp(-t * 3.0)) * env_ad(t, 0.008, 0.18, 1.3) * 0.62
    # Crisp carapace crack
    crack = modal_strike(0.12, [(1450.0, 0.5, 0.025), (3240.0, 0.35, 0.016)], rng, 0.42)
    mix = screech
    add_at(mix, 0.0, crack, 0.60)
    return master_signal(studio_reverb(mix, rt60=0.35, wet=0.15), drive=1.22)


def sfx_weaver_death() -> np.ndarray:
    rng = make_rng("weaver_death")
    t = time_axis(1.36)
    n = len(t)
    # Descending arachnid screech-hiss
    f_car = 180.0 + 920.0 * np.exp(-t / 0.34)
    screech = fm_tone(f_car, 1.42, 1.8 * np.exp(-t * 1.6)) * env_ad(t, 0.015, 0.42, 1.2) * 0.52
    hiss = filter_swept(pink_noise(n, rng), "bp", 2600.0 * np.exp(-t * 1.7) + 420.0, 3.0) * env_ad(t, 0.03, 0.52) * 0.42
    mix = screech + hiss
    # Cascading collapsing chitin-leg clicks
    for i in range(9):
        st = 0.08 + i * 0.088 + rng.uniform(0.0, 0.03)
        bf = rng.uniform(720.0, 1550.0) * (1.0 - 0.05 * i)
        add_at(mix, st, modal_strike(0.05, [(bf, 0.45, 0.014), (bf * 2.3, 0.25, 0.009)], rng, 0.2), 0.38)
    # Final glossy abdomen pop
    add_at(mix, 0.72, minnaert_bubble(0.14, 150.0, 480.0, damping=24.0), 0.62)
    return master_signal(studio_reverb(mix, rt60=0.58, wet=0.20), drive=1.24)


def sfx_swooper_idle() -> np.ndarray:
    rng = make_rng("swooper_idle")
    t = time_axis(1.26)
    n = len(t)
    mix = np.zeros(n, dtype=np.float64)
    # Two leathery glossy membrane wing-beats (warm low-passed whooshes)
    for onset, pitch_mul in ((0.06, 1.0), (0.62, 0.92)):
        wt = time_axis(0.46)
        wf = (140.0 + 480.0 * np.sin(math.pi * np.clip(wt / 0.36, 0.0, 1.0)) ** 1.2) * pitch_mul
        flap = filter_swept(pink_noise(len(wt), rng), "bp", wf, 1.5) * env_window(wt, 0.0, 0.42, 0.08, 0.16)
        sub = sine_sweep(58.0 + 38.0 * np.sin(math.pi * np.clip(wt / 0.28, 0.0, 1.0))) * env_window(wt, 0.04, 0.32, 0.05, 0.12) * 0.42
        add_at(mix, onset, flap * 0.72 + sub, 0.92)
    # Soft eerie twilight echo-chirp trill
    trill_env = env_window(t, 0.36, 0.74, 0.04, 0.12)
    trill_f = 1320.0 - 380.0 * (t - 0.36) + 95.0 * np.sin(TWO_PI * 22.0 * t)
    mix += sine_sweep(trill_f) * trill_env * 0.22
    return master_signal(studio_reverb(mix, rt60=0.68, wet=0.25), drive=1.16)


def sfx_swooper_swoop() -> np.ndarray:
    rng = make_rng("swooper_swoop")
    t = time_axis(1.06)
    n = len(t)
    # Eerie descending aerial dive-bomb shriek
    f_shriek = 520.0 + 1420.0 * np.exp(-t / 0.38) + 42.0 * np.sin(TWO_PI * 14.0 * t)
    exc = glottal_train(f_shriek * 0.5, brightness=0.78) + 0.35 * sine_sweep(f_shriek)
    shriek = formant_voice(exc, f_shriek * 0.95, f_shriek * 1.75, np.full(n, 3100.0), 5.0, 6.5, 8.0)
    shriek *= env_adsr(t, 0.04, 0.32, 0.65, 0.72, 0.18)
    # Rushing dive wind-gust sweeping up then down
    wind_f = 380.0 + 1450.0 * np.sin(math.pi * np.clip(t / 0.88, 0.0, 1.0)) ** 1.4
    wind = filter_swept(pink_noise(n, rng), "bp", wind_f, 1.5) * env_window(t, 0.02, 0.96, 0.14, 0.24) * 0.65
    # Membrane wing-snap at pull-up (0.62s)
    snap_t = time_axis(0.26)
    snap = filter_swept(pink_noise(len(snap_t), rng), "bp", 920.0 * np.exp(-snap_t * 5.0) + 180.0, 1.4) * env_ad(snap_t, 0.01, 0.10)
    mix = shriek * 0.72 + wind
    add_at(mix, 0.60, snap, 0.52)
    return master_signal(studio_reverb(mix, rt60=0.75, wet=0.26), drive=1.22)


def sfx_swooper_hurt() -> np.ndarray:
    rng = make_rng("swooper_hurt")
    t = time_axis(0.60)
    n = len(t)
    # Startled aerial screech-squawk
    f_sq = 760.0 + 880.0 * np.exp(-t / 0.09) + 180.0 * np.sin(TWO_PI * 9.0 * t) * np.exp(-t * 4.0)
    voice = fm_tone(f_sq, 1.5, 1.2 * np.exp(-t * 3.5)) * env_ad(t, 0.008, 0.20, 1.3) * 0.68
    flap = filter_static(pink_noise(n, rng), "bp", 540.0, 1.4) * env_ad(t, 0.012, 0.14) * 0.44
    return master_signal(studio_reverb(voice + flap, rt60=0.55, wet=0.20), drive=1.22)


def sfx_swooper_death() -> np.ndarray:
    rng = make_rng("swooper_death")
    t = time_axis(1.42)
    n = len(t)
    # Spiraling downward fading aerial cry
    f_cry = 220.0 + 1380.0 * np.exp(-t / 0.36) + 55.0 * np.sin(TWO_PI * 11.0 * t)
    cry = (fm_tone(f_cry, 1.35, 0.9) + 0.4 * sine_sweep(f_cry * 0.5)) * env_adsr(t, 0.02, 0.45, 0.45, 0.85, 0.30) * 0.58
    # Wet floppy membrane crash splat at 0.78s
    ct = time_axis(0.55)
    crash = (
        sine_sweep(42.0 + 85.0 * np.exp(-ct / 0.05)) * env_ad(ct, 0.004, 0.15) * 0.70
        + filter_swept(pink_noise(len(ct), rng), "bp", 1250.0 * np.exp(-ct * 4.5) + 220.0, 1.5) * env_ad(ct, 0.008, 0.18) * 0.58
    )
    mix = cry
    add_at(mix, 0.76, crash, 0.82)
    for k in range(5):
        add_at(mix, 0.82 + k * 0.06, minnaert_bubble(0.065, 210.0 + k * 55.0, 520.0 + k * 85.0, damping=34.0), 0.22)
    return master_signal(studio_reverb(mix, rt60=0.72, wet=0.24), drive=1.24)


# ===========================================================================
# PART 5: NEW MOBS PACK B (12 sound events: Juggernaut, Sentinel, Hound)
# ===========================================================================


def sfx_juggernaut_idle() -> np.ndarray:
    rng = make_rng("juggernaut_idle")
    t = time_axis(1.80)
    n = len(t)
    # Heavy biomechanical pressure-tank rumble + cyclic hydraulic piston wheeze-hiss
    env = env_window(t, 0.04, 1.74, 0.18, 0.30)
    rumble = (
        0.52 * sine_sweep(np.full(n, 52.0) + 4.0 * np.sin(TWO_PI * 1.1 * t))
        + 0.28 * sine_sweep(np.full(n, 104.0))
        + 0.25 * filter_static(brown_noise(n, rng), "lp", 180.0, 1.0)
    )
    # Hydraulic piston exhaust hiss in mid-breath (0.28..1.35s)
    piston_env = env_window(t, 0.24, 1.38, 0.12, 0.28)
    piston_f = 620.0 + 1350.0 * np.sin(math.pi * np.clip((t - 0.24) / 1.10, 0.0, 1.0)) ** 1.3
    piston = filter_swept(pink_noise(n, rng), "bp", piston_f, 3.2) * piston_env * 0.56
    # Deep mechanical steel-rubber joint groan
    groan_env = env_window(t, 0.15, 0.72, 0.08, 0.18)
    groan = fm_tone(96.0 + 28.0 * (t - 0.15), 2.0, 1.1) * groan_env * 0.28
    mix = rumble * env * 0.70 + piston + groan
    return master_signal(studio_reverb(mix, rt60=0.58, wet=0.20), drive=1.24)


def sfx_juggernaut_slam() -> np.ndarray:
    rng = make_rng("juggernaut_slam")
    t = time_axis(1.38)
    n = len(t)
    # 1. Hydraulic piston windup hiss (0.00..0.18s)
    windup = filter_swept(pink_noise(n, rng), "bp", 550.0 + 2200.0 * np.clip(t / 0.17, 0.0, 1.0), 2.6)
    windup *= env_window(t, 0.0, 0.19, 0.03, 0.02) * 0.52

    # 2. Colossal seismic ground-slam shockwave at 0.17s
    st = np.maximum(t - 0.17, 0.0)
    hit = t >= 0.17
    boom = np.where(hit, sine_sweep(28.0 + 96.0 * np.exp(-st / 0.10)) * np.exp(-st / 0.38), 0.0) * 0.96
    # Heavy armored rubber-steel impact clang
    clang = modal_strike(
        0.72,
        [(185.0, 0.52, 0.28), (442.0, 0.42, 0.22), (960.0, 0.30, 0.14), (1920.0, 0.18, 0.08)],
        rng,
        0.48,
    )
    # Earth-shattering low debris rumble
    debris = np.where(hit, filter_static(brown_noise(n, rng), "bp", 160.0, 0.9) * np.exp(-st / 0.42), 0.0) * 0.55
    mix = windup + boom + debris
    add_at(mix, 0.17, clang, 0.65)
    # Back-tank goo slosh splash bursts
    for _ in range(10):
        add_at(mix, 0.24 + rng.uniform(0.0, 0.52), minnaert_bubble(0.08, rng.uniform(140.0, 320.0), rng.uniform(360.0, 680.0), damping=26.0), 0.22)
    return master_signal(studio_reverb(mix, rt60=0.92, wet=0.26, damp_hz=2600.0), drive=1.32)


def sfx_juggernaut_hurt() -> np.ndarray:
    rng = make_rng("juggernaut_hurt")
    t = time_axis(0.72)
    n = len(t)
    # Heavy damped armored steel-rubber thud
    armor = modal_strike(0.36, [(210.0, 0.55, 0.14), (580.0, 0.38, 0.09), (1420.0, 0.22, 0.045)], rng, 0.40)
    # Pressurized steam-valve relief burst
    valve = filter_swept(pink_noise(n, rng), "bp", 2600.0 * np.exp(-t * 4.2) + 640.0, 2.8) * env_ad(t, 0.012, 0.20) * 0.56
    # Deep mechanical grunt
    grunt = glottal_train(132.0 * np.exp(-t * 1.8) + 62.0, brightness=0.55)
    grunt = formant_voice(grunt, np.full(n, 250.0), np.full(n, 680.0), np.full(n, 1520.0), 4.5, 6.0, 7.0) * env_ad(t, 0.018, 0.24) * 0.65
    mix = valve + grunt
    add_at(mix, 0.0, armor, 0.78)
    return master_signal(studio_reverb(mix, rt60=0.52, wet=0.18), drive=1.26)


def sfx_juggernaut_death() -> np.ndarray:
    rng = make_rng("juggernaut_death")
    dur = 2.10
    t = time_axis(dur)
    n = len(t)
    # Catastrophic pressure-tank blowout hiss + powering-down hydraulic groan
    blow_f = 3400.0 * np.exp(-t * 1.45) + 380.0
    blow = filter_swept(pink_noise(n, rng), "bp", blow_f, 2.4) * env_adsr(t, 0.02, 0.55, 0.60, 1.35, 0.35) * 0.68
    groan_f = 34.0 + 115.0 * np.exp(-t / 0.62)
    groan = (glottal_train(groan_f, brightness=0.50) + 0.5 * sine_sweep(groan_f)) * env_adsr(t, 0.04, 0.6, 0.55, 1.25, 0.38) * 0.58
    mix = blow + groan
    # Massive armored collapse crash at 0.92s
    ct = time_axis(0.95)
    crash_boom = sine_sweep(30.0 + 82.0 * np.exp(-ct / 0.085)) * env_ad(ct, 0.004, 0.34, 1.3) * 0.92
    crash_metal = modal_strike(
        0.75,
        [(165.0, 0.55, 0.30), (390.0, 0.45, 0.24), (840.0, 0.34, 0.16), (1780.0, 0.22, 0.09)],
        rng,
        0.50,
    )
    add_at(mix, 0.92, crash_boom, 0.95)
    add_at(mix, 0.92, crash_metal, 0.68)
    return master_signal(studio_reverb(mix, rt60=1.05, wet=0.28, damp_hz=2800.0), drive=1.30)


def sfx_sentinel_idle() -> np.ndarray:
    """Hovering chrome-obsidian octahedral guardian: crystalline gyro hum + rotating ring shimmer."""
    rng = make_rng("sentinel_idle")
    dur = 2.20
    t = time_axis(dur)
    n = len(t)
    env = env_window(t, 0.04, dur - 0.04, 0.18, 0.24)
    # Rotating 3-ring orbit modulation with breathing dynamic contour
    orbit1 = 0.55 + 0.45 * np.sin(TWO_PI * 1.35 * t)
    orbit2 = 0.52 + 0.48 * np.sin(TWO_PI * 2.15 * t + 1.1)
    breath = 0.45 + 0.55 * (np.sin(math.pi * np.clip(t / dur, 0.0, 1.0)) ** 1.6)
    gyro = (
        0.38 * np.sin(TWO_PI * 110.0 * t)
        + 0.26 * np.sin(TWO_PI * 111.6 * t + 0.5)
        + 0.22 * np.sin(TWO_PI * 220.0 * t) * orbit1
        + 0.16 * np.sin(TWO_PI * 330.0 * t + 0.8) * orbit2
        + 0.11 * np.sin(TWO_PI * 660.0 * t + 0.4 * np.sin(TWO_PI * 2.5 * t)) * orbit1
    ) * breath
    # Delicate crystalline shield-ring overtone pings standing out over gyro hum
    mix = gyro * env * 0.52
    for st, freq in ((0.22, 1320.0), (0.88, 1760.0), (1.48, 1568.0)):
        ping = modal_strike(0.45, [(freq, 0.32, 0.24), (freq * 1.5, 0.16, 0.16)], rng, 0.02)
        add_at(mix, st, ping, 0.72)
    return master_signal(studio_reverb(mix, rt60=0.78, wet=0.28, damp_hz=5800.0), drive=1.12)


def sfx_sentinel_beam() -> np.ndarray:
    rng = make_rng("sentinel_beam")
    dur = 1.26
    t = time_axis(dur)
    n = len(t)
    # 1. Accelerating rising crystalline turbine charge (0.00..0.40s)
    chg_mask = t < 0.42
    chg_f = 220.0 + 1520.0 * np.clip(t / 0.40, 0.0, 1.0) ** 1.75
    charge = np.where(chg_mask, (fm_tone(chg_f, 1.5, 0.85) + 0.45 * sine_sweep(chg_f * 0.5)) * env_window(t, 0.0, 0.42, 0.04, 0.02), 0.0) * 0.56

    # 2. Electromagnetic ignition snap + sustained warbling resonant goo-beam fire (0.40..1.20s)
    ft = np.maximum(t - 0.40, 0.0)
    fire = t >= 0.40
    fire_env = np.where(fire, env_adsr(ft, 0.008, 0.22, 0.72, 0.58, 0.18), 0.0)
    beam_f = 420.0 + 180.0 * np.exp(-ft * 5.0) + 45.0 * np.sin(TWO_PI * 26.0 * ft)
    beam_core = fm_tone(beam_f, 2.0, 2.2 * np.exp(-ft * 1.4) + 0.6) * 0.68
    beam_sub = sine_sweep(78.0 + 110.0 * np.exp(-ft / 0.055)) * np.exp(-ft / 0.26) * 0.65
    beam_sizzle = filter_swept(pink_noise(n, rng), "bp", 2600.0 + 1400.0 * np.exp(-ft * 3.5), 2.5) * 0.36
    mix = charge + (beam_core + beam_sizzle) * fire_env + np.where(fire, beam_sub, 0.0)
    return master_signal(studio_reverb(mix, rt60=0.68, wet=0.24, damp_hz=5200.0), drive=1.26)


def sfx_sentinel_hurt() -> np.ndarray:
    rng = make_rng("sentinel_hurt")
    t = time_axis(0.64)
    # Bright chrome-obsidian shield deflection clang + gyro pitch glitch
    clang = modal_strike(
        0.55,
        [(620.0, 0.50, 0.22), (1385.0, 0.42, 0.18), (2490.0, 0.30, 0.12), (4180.0, 0.16, 0.07)],
        rng,
        0.35,
    )
    glitch_f = 340.0 + 260.0 * np.sin(TWO_PI * 24.0 * t) * np.exp(-t * 5.0)
    glitch = fm_tone(glitch_f, 2.0, 1.4 * np.exp(-t * 4.0)) * env_ad(t, 0.005, 0.18) * 0.45
    mix = glitch
    add_at(mix, 0.0, clang, 0.78)
    return master_signal(studio_reverb(mix, rt60=0.62, wet=0.22, damp_hz=5500.0), drive=1.20)


def sfx_sentinel_death() -> np.ndarray:
    rng = make_rng("sentinel_death")
    dur = 1.68
    t = time_axis(dur)
    # Spinning-down gyroscopic desync whine
    f_down = 95.0 + 1080.0 * np.exp(-t / 0.44) + 38.0 * np.sin(TWO_PI * 16.0 * t)
    whine = fm_tone(f_down, 1.5, 1.3 * np.exp(-t * 1.1)) * env_adsr(t, 0.015, 0.55, 0.50, 1.05, 0.32) * 0.54
    mix = whine
    # Three shattering obsidian-chrome shield ring clangs
    for st, mul in ((0.10, 1.0), (0.34, 0.86), (0.62, 0.74)):
        shatter = modal_strike(
            0.48,
            [(580.0 * mul, 0.45, 0.18), (1490.0 * mul, 0.38, 0.14), (3120.0 * mul, 0.25, 0.09)],
            rng,
            0.35,
        )
        add_at(mix, st, shatter, 0.62)
    # Resonant core implosion pop at 0.96s
    pt = time_axis(0.55)
    implode = (
        sine_sweep(38.0 + 145.0 * np.exp(-pt / 0.065)) * env_ad(pt, 0.004, 0.24, 1.3) * 0.90
        + filter_swept(pink_noise(len(pt), rng), "bp", 2200.0 * np.exp(-pt * 5.0) + 320.0, 2.0) * env_ad(pt, 0.005, 0.14) * 0.48
    )
    add_at(mix, 0.96, implode, 0.88)
    return master_signal(studio_reverb(mix, rt60=0.92, wet=0.28, damp_hz=5000.0), drive=1.26)


def sfx_hound_idle() -> np.ndarray:
    rng = make_rng("hound_idle")
    t = time_axis(1.18)
    n = len(t)
    # Wet pack-predator low snarl-pant (dual rhythmic breaths)
    breath_env = env_window(t, 0.04, 0.54, 0.08, 0.14) + env_window(t, 0.56, 1.12, 0.08, 0.18)
    f_pitch = 114.0 + 16.0 * np.sin(TWO_PI * 1.9 * t)
    snarl = glottal_train(f_pitch, brightness=0.58) + 0.38 * pink_noise(n, rng)
    voice = formant_voice(snarl, np.full(n, 360.0), np.full(n, 920.0), np.full(n, 2150.0), 4.5, 6.0, 8.0)
    # Sticky jowl-goo squelch undertones
    mix = voice * breath_env * 0.78
    for st in (0.18, 0.44, 0.74, 0.95):
        add_at(mix, st, minnaert_bubble(0.06, rng.uniform(220.0, 420.0), rng.uniform(520.0, 880.0), damping=38.0), 0.22)
    return master_signal(studio_reverb(mix, rt60=0.40, wet=0.15), drive=1.22)


def sfx_hound_bark() -> np.ndarray:
    rng = make_rng("hound_bark")
    t = time_axis(0.62)
    n = len(t)
    # Punchy aggressive canine formant snap-bark
    f_pitch = 152.0 + 245.0 * np.exp(-t / 0.085)
    exc = glottal_train(f_pitch, brightness=0.82) + 0.42 * pink_noise(n, rng)
    f1 = 440.0 + 360.0 * np.exp(-t * 6.5)
    f2 = 1080.0 + 620.0 * np.exp(-t * 5.5)
    bark = formant_voice(exc, f1, f2, np.full(n, 2350.0), 4.2, 5.5, 7.5) * env_ad(t, 0.008, 0.16, 1.35)
    # Snappy jaw clack + wet lunge splatter
    jaw = modal_strike(0.06, [(920.0, 0.50, 0.015), (2180.0, 0.36, 0.010)], rng, 0.38)
    mix = bark * 0.85
    add_at(mix, 0.012, jaw, 0.55)
    add_at(mix, 0.06, minnaert_bubble(0.08, 210.0, 580.0, damping=30.0), 0.36)
    return master_signal(studio_reverb(mix, rt60=0.42, wet=0.16), drive=1.28)


def sfx_hound_hurt() -> np.ndarray:
    rng = make_rng("hound_hurt")
    t = time_axis(0.55)
    n = len(t)
    # Sharp canine whimper-yelp + wet rubber smack
    f_pitch = 265.0 + 440.0 * np.exp(-t / 0.095)
    exc = glottal_train(f_pitch, brightness=0.72) + 0.25 * pink_noise(n, rng)
    yelp = formant_voice(
        exc,
        580.0 + 320.0 * np.exp(-t * 5.5),
        1480.0 + 480.0 * np.exp(-t * 4.5),
        np.full(n, 2750.0),
        5.0,
        6.5,
        8.0,
    ) * env_ad(t, 0.008, 0.16, 1.3)
    smack = sine_sweep(72.0 + 130.0 * np.exp(-t / 0.028)) * env_ad(t, 0.003, 0.06, 1.5) * 0.44
    return master_signal(studio_reverb(yelp * 0.80 + smack, rt60=0.36, wet=0.15), drive=1.24)


def sfx_hound_death() -> np.ndarray:
    rng = make_rng("hound_death")
    t = time_axis(1.32)
    n = len(t)
    # Fading guttural pack-howl groan dropping into wet collapse
    f_pitch = 74.0 + 235.0 * np.exp(-t / 0.38)
    exc = glottal_train(f_pitch, brightness=0.58 * np.exp(-t * 0.7) + 0.15) + 0.30 * pink_noise(n, rng)
    groan = formant_voice(
        exc,
        290.0 + 360.0 * np.exp(-t * 1.9),
        740.0 + 620.0 * np.exp(-t * 1.7),
        np.full(n, 1950.0),
        4.5,
        6.0,
        8.0,
    ) * env_adsr(t, 0.02, 0.38, 0.46, 0.78, 0.30)
    mix = groan * 0.78
    for _ in range(8):
        add_at(mix, rng.uniform(0.45, 1.08), minnaert_bubble(0.07, rng.uniform(180.0, 390.0), rng.uniform(440.0, 820.0), damping=32.0), 0.22)
    return master_signal(studio_reverb(mix, rt60=0.58, wet=0.20), drive=1.24)


# ===========================================================================
# PART 6: UPGRADED APPARATUS & ARCHITECTURE (4 events, 5 files)
# ===========================================================================


def sfx_vacbed_pump() -> np.ndarray:
    """Seamless 2.40s rhythmic mechanical vacuum-seal rotary diaphragm pump loop."""
    rng = make_rng("vacbed_pump")
    dur = 2.40
    t = time_axis(dur)
    n = len(t)
    # Exact 6 pump strokes in 2.40s (2.5 Hz exact periodicity!)
    stroke_hz = 2.5
    phase = (t * stroke_hz) % 1.0
    # Smooth rhythmic diaphragm stroke envelope
    stroke_env = np.sin(math.pi * np.clip(phase / 0.65, 0.0, 1.0)) ** 1.4
    # Warm 60 / 120 / 180 Hz electric rotary motor hum (all integer multiples of 1/2.4 = 0.416667 Hz)
    motor = (
        0.48 * np.sin(TWO_PI * 60.0 * t)
        + 0.28 * np.sin(TWO_PI * 120.0 * t + 0.4) * (0.72 + 0.28 * stroke_env)
        + 0.14 * np.sin(TWO_PI * 180.0 * t + 1.1) * stroke_env
    )
    # Muted rhythmic pneumatic check-valve exhaust puffs
    puff = periodic_band_noise(n, 480.0, 2600.0, slope=0.75, rng=rng) * (stroke_env ** 1.8) * 0.36
    # Subtle soft elastomeric manifold thump on each stroke
    thump = np.sin(TWO_PI * (90.0 * t)) * np.exp(-phase * 10.0) * 0.30
    mix = motor * 0.72 + puff + thump
    return master_signal(mix, loop=True, hp_hz=28.0, lp_hz=7200.0, drive=1.18)


def sfx_tank_dive_splash() -> np.ndarray:
    rng = make_rng("tank_dive_splash")
    dur = 1.68
    t = time_axis(dur)
    n = len(t)
    # Full-body plunge into giant multi-block cylindrical glossy latex vat!
    # 1. Heavy submerged displacement boom
    boom = sine_sweep(32.0 + 82.0 * np.exp(-t / 0.11)) * env_ad(t, 0.008, 0.34, 1.25) * 0.86
    # 2. Sweeping full-immersion liquid rush (goes bright splash -> muffled underwater submerge)
    rush_f = 1950.0 * np.exp(-t * 2.1) + 190.0
    rush = filter_swept(pink_noise(n, rng), "bp", rush_f, 1.35) * env_ad(t, 0.015, 0.46, 1.1) * 0.64
    # 3. Surface impact slap
    slap = filter_static(pink_noise(n, rng), "bp", 820.0, 1.8) * env_ad(t, 0.004, 0.06, 1.5) * 0.52
    mix = boom + rush + slap
    # 4. Rich rising cascade of 26 submerged tank bubbles
    for i in range(26):
        st = 0.05 + rng.uniform(0.0, 1.05) * (0.25 + 0.75 * (i / 26.0))
        f0 = rng.uniform(130.0, 440.0)
        f1 = f0 * rng.uniform(1.70, 2.55)
        b = minnaert_bubble(rng.uniform(0.05, 0.13), f0, f1, damping=rng.uniform(20.0, 38.0))
        add_at(mix, st, b, rng.uniform(0.14, 0.30))
    # Resonant steel-and-glass cylindrical tank acoustic chamber bloom
    return master_signal(studio_reverb(mix, rt60=0.92, wet=0.30, damp_hz=2800.0), drive=1.24)


def sfx_tank_hum() -> np.ndarray:
    """Seamless 3.20s pressurized industrial latex vat chamber resonance loop."""
    rng = make_rng("tank_hum")
    dur = 3.20
    t = time_axis(dur)
    n = len(t)

    def snap(hz: float) -> float:
        return round(hz * dur) / dur

    # Slow liquid-agitator swirl LFO (exact 1 & 2 cycles per 3.20s)
    lfo1 = 0.5 + 0.5 * np.sin(TWO_PI * (1.0 / dur) * t)
    lfo2 = 0.5 + 0.5 * np.sin(TWO_PI * (2.0 / dur) * t + 1.3)

    # Warm glass-and-steel pressurized vat harmonics
    chamber = (
        0.52 * np.sin(TWO_PI * snap(55.0) * t)
        + 0.30 * np.sin(TWO_PI * snap(110.0) * t + 0.4) * (0.7 + 0.3 * lfo1)
        + 0.16 * np.sin(TWO_PI * snap(165.0) * t + 0.9) * (0.55 + 0.45 * lfo2)
        + 0.08 * np.sin(TWO_PI * snap(275.0) * t + 1.5) * lfo1
    )
    # Soft submerged viscous circulation turbulence
    swirl = periodic_band_noise(n, 90.0, 460.0, slope=0.95, rng=rng) * (0.20 + 0.10 * lfo2)
    mix = chamber + swirl
    return master_signal(mix, loop=True, hp_hz=26.0, lp_hz=5500.0, drive=1.14)


def _make_grate_clank(variant: int) -> np.ndarray:
    rng = make_rng(f"grate_clank_{variant}")
    dur = 0.48 if variant == 1 else 0.52
    t = time_axis(dur)
    mix = np.zeros_like(t)
    mul = 1.0 if variant == 1 else 0.91
    # Crisp hollow industrial steel catwalk / drain grate primary impact
    primary = modal_strike(
        0.40,
        [
            (378.0 * mul, 0.52, 0.15),
            (792.0 * mul, 0.46, 0.12),
            (1465.0 * mul, 0.36, 0.085),
            (2680.0 * mul, 0.24, 0.052),
            (4180.0 * mul, 0.14, 0.030),
        ],
        rng,
        0.46,
    )
    # Subtle hollow sub-grate pit thud
    pit_t = time_axis(0.18)
    pit = sine_sweep((74.0 + 95.0 * np.exp(-pit_t / 0.03)) * mul) * env_ad(pit_t, 0.002, 0.075, 1.5)
    # Tiny metallic grate rattle settle 85ms later
    rattle = modal_strike(
        0.16,
        [(940.0 * mul, 0.34, 0.042), (2140.0 * mul, 0.24, 0.028), (3820.0 * mul, 0.14, 0.018)],
        rng,
        0.22,
    )
    add_at(mix, 0.0, primary, 0.85)
    add_at(mix, 0.0, pit, 0.38)
    add_at(mix, 0.082 if variant == 1 else 0.096, rattle, 0.34)
    return master_signal(studio_reverb(mix, rt60=0.46, wet=0.18, damp_hz=4500.0), drive=1.22)


# ===========================================================================
# Complete Registry of All 58 V2 / V1.0.56 Studio SFX
# ===========================================================================


@dataclass(frozen=True)
class SfxSpec:
    rel_ogg: str
    builder: Callable[[], np.ndarray]
    is_loop: bool = False
    category: str = "v2_upgraded"


ALL_SFX: list[SfxSpec] = [
    # --- 18 Upgraded Existing v2 SFX ---
    SfxSpec("vacbed_hiss", sfx_vacbed_hiss, False, "v2_upgraded"),
    SfxSpec("vacbed_seal", sfx_vacbed_seal, False, "v2_upgraded"),
    SfxSpec("tank_splash_black", sfx_tank_splash_black, False, "v2_upgraded"),
    SfxSpec("tank_splash_white", sfx_tank_splash_white, False, "v2_upgraded"),
    SfxSpec("rope_launch", sfx_rope_launch, False, "v2_upgraded"),
    SfxSpec("rope_stake_plant", sfx_rope_stake_plant, False, "v2_upgraded"),
    SfxSpec("rope_snap", sfx_rope_snap, False, "v2_upgraded"),
    SfxSpec("bolas_throw", sfx_bolas_throw, False, "v2_upgraded"),
    SfxSpec("bolas_cage_slam", sfx_bolas_cage_slam, False, "v2_upgraded"),
    SfxSpec("cross_latch", sfx_cross_latch, False, "v2_upgraded"),
    SfxSpec("shower_spray", sfx_shower_spray, False, "v2_upgraded"),
    SfxSpec("pet_bowl_lap", sfx_pet_bowl_lap, False, "v2_upgraded"),
    SfxSpec("portal_hum", sfx_portal_hum, True, "v2_upgraded"),
    SfxSpec("cultist_chant", sfx_cultist_chant, False, "v2_upgraded"),
    SfxSpec("leviathan_roar", sfx_leviathan_roar, False, "v2_upgraded"),
    SfxSpec("leviathan_tentacle_slam", sfx_leviathan_tentacle_slam, False, "v2_upgraded"),
    SfxSpec("latex_tree_fruit_pop", sfx_latex_tree_fruit_pop, False, "v2_upgraded"),
    SfxSpec("goo_heal_pulse", sfx_goo_heal_pulse, False, "v2_upgraded"),
    # --- Night Goo-Orb Rain FX (2 events, 5 files) ---
    SfxSpec("goo_rain_whistle_1", lambda: _make_goo_rain_whistle(1), False, "rain_fx"),
    SfxSpec("goo_rain_whistle_2", lambda: _make_goo_rain_whistle(2), False, "rain_fx"),
    SfxSpec("goo_rain_splash_1", lambda: _make_goo_rain_splash(1), False, "rain_fx"),
    SfxSpec("goo_rain_splash_2", lambda: _make_goo_rain_splash(2), False, "rain_fx"),
    SfxSpec("goo_rain_splash_3", lambda: _make_goo_rain_splash(3), False, "rain_fx"),
    # --- Dimension Ambience (3 events, 6 files) ---
    SfxSpec("dim_ambient_wind", sfx_dim_ambient_wind, True, "dim_ambience"),
    SfxSpec("dim_ambient_drip_1", lambda: _make_dim_ambient_drip(1), False, "dim_ambience"),
    SfxSpec("dim_ambient_drip_2", lambda: _make_dim_ambient_drip(2), False, "dim_ambience"),
    SfxSpec("dim_ambient_drip_3", lambda: _make_dim_ambient_drip(3), False, "dim_ambience"),
    SfxSpec("dim_crystal_chime_1", lambda: _make_dim_crystal_chime(1), False, "dim_ambience"),
    SfxSpec("dim_crystal_chime_2", lambda: _make_dim_crystal_chime(2), False, "dim_ambience"),
    # --- New Mobs Pack A (12 events, 12 files) ---
    SfxSpec("prowler_idle", sfx_prowler_idle, False, "mob_pack_a"),
    SfxSpec("prowler_pounce", sfx_prowler_pounce, False, "mob_pack_a"),
    SfxSpec("prowler_hurt", sfx_prowler_hurt, False, "mob_pack_a"),
    SfxSpec("prowler_death", sfx_prowler_death, False, "mob_pack_a"),
    SfxSpec("weaver_idle", sfx_weaver_idle, False, "mob_pack_a"),
    SfxSpec("weaver_spit", sfx_weaver_spit, False, "mob_pack_a"),
    SfxSpec("weaver_hurt", sfx_weaver_hurt, False, "mob_pack_a"),
    SfxSpec("weaver_death", sfx_weaver_death, False, "mob_pack_a"),
    SfxSpec("swooper_idle", sfx_swooper_idle, False, "mob_pack_a"),
    SfxSpec("swooper_swoop", sfx_swooper_swoop, False, "mob_pack_a"),
    SfxSpec("swooper_hurt", sfx_swooper_hurt, False, "mob_pack_a"),
    SfxSpec("swooper_death", sfx_swooper_death, False, "mob_pack_a"),
    # --- New Mobs Pack B (12 events, 12 files) ---
    SfxSpec("juggernaut_idle", sfx_juggernaut_idle, False, "mob_pack_b"),
    SfxSpec("juggernaut_slam", sfx_juggernaut_slam, False, "mob_pack_b"),
    SfxSpec("juggernaut_hurt", sfx_juggernaut_hurt, False, "mob_pack_b"),
    SfxSpec("juggernaut_death", sfx_juggernaut_death, False, "mob_pack_b"),
    SfxSpec("sentinel_idle", sfx_sentinel_idle, False, "mob_pack_b"),
    SfxSpec("sentinel_beam", sfx_sentinel_beam, False, "mob_pack_b"),
    SfxSpec("sentinel_hurt", sfx_sentinel_hurt, False, "mob_pack_b"),
    SfxSpec("sentinel_death", sfx_sentinel_death, False, "mob_pack_b"),
    SfxSpec("hound_idle", sfx_hound_idle, False, "mob_pack_b"),
    SfxSpec("hound_bark", sfx_hound_bark, False, "mob_pack_b"),
    SfxSpec("hound_hurt", sfx_hound_hurt, False, "mob_pack_b"),
    SfxSpec("hound_death", sfx_hound_death, False, "mob_pack_b"),
    # --- Upgraded Apparatus & Architecture (4 new events, 5 files) ---
    SfxSpec("vacbed_pump", sfx_vacbed_pump, True, "apparatus"),
    SfxSpec("tank_dive_splash", sfx_tank_dive_splash, False, "apparatus"),
    SfxSpec("tank_hum", sfx_tank_hum, True, "apparatus"),
    SfxSpec("grate_clank_1", lambda: _make_grate_clank(1), False, "apparatus"),
    SfxSpec("grate_clank_2", lambda: _make_grate_clank(2), False, "apparatus"),
]


# ---------------------------------------------------------------------------
# OGG Vorbis Encoding (2-Pass Decoded Peak Target) & QA Verifier
# ---------------------------------------------------------------------------


def _write_ogg_raw(pcm: np.ndarray, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if sf is not None:
        sf.write(str(out_path), pcm, SR, format="OGG", subtype="VORBIS")
        return

    ffmpeg = shutil.which("ffmpeg")
    oggenc = shutil.which("oggenc") or shutil.which("oggenc2")
    if not ffmpeg and not oggenc:
        raise RuntimeError(
            "No OGG Vorbis encoder available. Run via:\n"
            "  uv run --with soundfile --with numpy --with scipy python tools/generate_sfx_v56_studio.py"
        )

    pcm16 = np.clip(np.round(pcm * 32767.0), -32768, 32767).astype("<i2")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = Path(tf.name)
    try:
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(pcm16.tobytes())
        if oggenc:
            subprocess.run([oggenc, "-Q", "-q", "6", "-o", str(out_path), str(wav_path)], check=True)
        else:
            subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav_path), "-c:a", "libvorbis", "-q:a", "6", str(out_path)],
                check=True,
            )
    finally:
        wav_path.unlink(missing_ok=True)


def write_ogg_calibrated(pcm: np.ndarray, out_path: Path, target_db: float = TARGET_PEAK_DB) -> None:
    """
    Encode OGG Vorbis with damped closed-loop decoded-peak calibration so lossy MDCT
    overshoots never clip and every decoded Vorbis peak sits cleanly around -1.5 dBFS.
    """
    base = pcm.astype(np.float32, copy=True)
    if sf is None:
        _write_ogg_raw(base, out_path)
        return

    max_input_lin = 10.0 ** (-0.50 / 20.0)
    base_peak = max(float(np.max(np.abs(base))), 1e-9)
    scale = 1.0
    best_bytes: bytes | None = None
    best_score = float("inf")

    for _ in range(8):
        cur = (base * scale).astype(np.float32)
        _write_ogg_raw(cur, out_path)
        decoded, _ = sf.read(str(out_path), dtype="float32")
        peak = float(np.max(np.abs(decoded)))
        if peak <= 1e-9:
            return
        pk_db = 20.0 * math.log10(peak)
        # Heavily penalize any overshoot above -1.25 dBFS
        penalty = 10.0 * max(0.0, pk_db - (-1.25))
        score = abs(pk_db - target_db) + penalty
        if score < best_score:
            best_score = score
            best_bytes = out_path.read_bytes()
        if -1.75 <= pk_db <= -1.25:
            return
        # Damped multiplicative update (stronger downward step if overshooting)
        step = 0.80 if pk_db > target_db else 0.55
        err_db = (target_db - pk_db) * step
        scale = min(scale * (10.0 ** (err_db / 20.0)), max_input_lin / base_peak)

    if best_bytes is not None:
        out_path.write_bytes(best_bytes)


def verify_ogg_file(path: Path, *, is_loop: bool = False) -> dict[str, object]:
    raw = path.read_bytes()
    if len(raw) < 256:
        raise AssertionError(f"{path.name}: file too small ({len(raw)} B)")
    if raw[:4] != b"OggS":
        raise AssertionError(f"{path.name}: missing OggS magic (got {raw[:4]!r})")
    vorbis_idx = raw.find(b"\x01vorbis")
    if vorbis_idx == -1:
        raise AssertionError(f"{path.name}: missing \\x01vorbis identification header (not OGG Vorbis)")
    ch = raw[vorbis_idx + 11]
    sr = struct.unpack("<I", raw[vorbis_idx + 12 : vorbis_idx + 16])[0]
    if ch != 1 or sr != SR:
        raise AssertionError(f"{path.name}: expected mono {SR}Hz, got ch={ch} sr={sr}")

    info: dict[str, object] = {
        "file": path.name,
        "bytes": len(raw),
        "ch": ch,
        "sr": sr,
    }
    if sf is not None:
        data, d_sr = sf.read(str(path), dtype="float32")
        if d_sr != SR:
            raise AssertionError(f"{path.name}: decoded sr={d_sr} != {SR}")
        if not np.all(np.isfinite(data)):
            raise AssertionError(f"{path.name}: contains NaN/Inf")
        dur = len(data) / d_sr
        if dur < 0.25:
            raise AssertionError(f"{path.name}: duration too short ({dur:.3f}s)")
        peak = float(np.max(np.abs(data)))
        rms = float(np.sqrt(np.mean(data.astype(np.float64) ** 2)))
        dc = float(np.mean(data.astype(np.float64)))
        peak_db = 20.0 * math.log10(max(peak, 1e-12))
        rms_db = 20.0 * math.log10(max(rms, 1e-12))
        if peak_db > -0.95 or peak_db < -2.30:
            raise AssertionError(f"{path.name}: decoded peak {peak_db:.2f} dBFS outside [-2.30, -0.95] dBFS")
        if rms_db < -34.0 or rms_db > -5.5:
            raise AssertionError(f"{path.name}: abnormal RMS {rms_db:.2f} dBFS")
        if abs(dc) > 0.005:
            raise AssertionError(f"{path.name}: excessive DC offset {dc:+.5f}")
        if is_loop:
            seam = abs(float(data[-1]) - float(data[0]))
            if seam > 0.045:
                raise AssertionError(f"{path.name}: loop seam discontinuity {seam:.4f}")
        info.update(dur=dur, peak_db=peak_db, rms_db=rms_db, dc=dc)
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LatexCraft v1.0.56 Studio DSP SFX Generator & Verifier")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Target sounds/v2 directory (defaults to src/main/resources/assets/latexcraft/sounds/v2)",
    )
    parser.add_argument("--verify-only", action="store_true", help="Skip synthesis and verify existing OGG files")
    parser.add_argument("--only", nargs="*", help="Optional subset of sound stems to synthesize")
    args = parser.parse_args(argv)

    script_dir = Path(__file__).resolve().parent
    mod_root = script_dir.parent
    out_dir = args.out_dir or (mod_root / "src" / "main" / "resources" / "assets" / "latexcraft" / "sounds" / "v2")

    specs = ALL_SFX
    if args.only:
        wanted = set(args.only)
        specs = [s for s in ALL_SFX if s.rel_ogg in wanted]
        if not specs:
            print(f"No matching SFX found for --only={args.only}", file=sys.stderr)
            return 2

    if not args.verify_only:
        print(f"Synthesizing {len(specs)} studio DSP SFX -> {out_dir}")
        for spec in specs:
            pcm = spec.builder()
            write_ogg_calibrated(pcm, out_dir / f"{spec.rel_ogg}.ogg")

    print(f"\nVerifying {len(specs)} OGG Vorbis assets in {out_dir}:")
    total_bytes = 0
    peaks: list[float] = []
    for spec in specs:
        ogg_path = out_dir / f"{spec.rel_ogg}.ogg"
        if not ogg_path.is_file():
            raise FileNotFoundError(f"Missing generated OGG: {ogg_path}")
        info = verify_ogg_file(ogg_path, is_loop=spec.is_loop)
        total_bytes += int(info["bytes"])
        if "peak_db" in info:
            peaks.append(float(info["peak_db"]))
            tag = "LOOP" if spec.is_loop else "SHOT"
            print(
                f"  [OK] {spec.rel_ogg:26s} {tag}  {info['dur']:5.2f}s  "
                f"{int(info['bytes']):6d}B  pk={info['peak_db']:6.2f}dB  "
                f"rms={info['rms_db']:6.2f}dB  dc={info['dc']:+.4f}"
            )
        else:
            print(f"  [OK] {spec.rel_ogg:26s} {int(info['bytes']):6d}B  OggS+Vorbis 44.1kHz mono")

    print(f"\nALL {len(specs)} OGG VORBIS SFX PASSED STUDIO QA!")
    print(f"Total v2 audio size: {total_bytes / 1024.0:.1f} KiB")
    if peaks:
        print(f"Decoded peak range: [{min(peaks):.2f}, {max(peaks):.2f}] dBFS (target {TARGET_PEAK_DB:.2f} dBFS)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
