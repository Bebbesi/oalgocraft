#!/usr/bin/env python3
"""Stdlib-only HD WAV/PCM16 codec, DSP mastering, speech sanitizer, and neural TTS/STT backends for OalgoMind.

Python 3.10+ stdlib only (no mandatory pip installs). Enforces a strict 2 MiB audio cap
(matching ``PcmWavCodec.MAX_AUDIO_BYTES`` in Java). Reads API keys strictly from environment
variables and never logs or prints secrets.

HD DSP Mastering Pipeline:
  - Default 24 kHz HD TTS output (preserves native up to 48 kHz when under 2 MiB cap,
    stepping 48000 -> 24000 -> 16000 -> 12000 -> 8000 only if needed).
  - Catmull-Rom cubic interpolation resampler (eliminates metallic linear aliasing).
  - 80 Hz 1st-order high-pass DC-blocker / rumble filter.
  - Smart leading/trailing silence trimmer (40 ms natural breath padding).
  - -18 dBFS RMS loudness normalizer + soft-knee ``tanh`` peak limiter (zero hard clipping).
  - 8 ms raised-cosine fade-in/out de-clicker.

Speech Sanitizer & Streaming Queue:
  - ``sanitize_for_speech(text)`` strips markdown, fenced code blocks, URLs, raw JSON,
    ``[AI]`` prefixes, formatting codes, and emojis so companions never read formatting aloud.
  - ``split_into_sentences(text, max_chars=220)`` splits long replies cleanly at sentence
    boundaries for low-latency first-sentence TTS synthesis & queuing.

TTS backends (``auto`` prefers neural HD voices first):
  - ``openai``: OpenAI-compatible ``POST /v1/audio/speech`` (``gpt-4o-mini-tts`` / ``tts-1-hd``, 24 kHz WAV).
  - ``elevenlabs``: ElevenLabs ``POST /v1/text-to-speech/{voice_id}`` (``pcm_24000`` / WAV).
  - ``gemini``: Google Gemini ``models/gemini-2.5-flash-preview-tts`` (PCM16 24 kHz -> WAV).
  - ``piper``: Optional local ``piper`` neural TTS binary.
  - ``edge``: Optional ``edge-tts`` CLI with 24 kHz ffmpeg transcode and prosody flags.
  - ``windows``: Offline Windows SAPI ``SpeechSynthesizer`` at 24 kHz with Rate & culture matching.
  - ``custom``: Command template from ``OALGOMIND_TTS_CMD`` (no shell interpolation).
  - ``auto``: ``openai`` -> ``elevenlabs`` -> ``gemini`` -> ``piper`` -> ``edge`` -> ``windows`` -> ``custom``.

STT backends:
  - ``openai``: OpenAI / Groq / local Whisper ``POST /v1/audio/transcriptions`` multipart upload.
  - ``whisper_cli``: Optional local ``whisper-cli`` / ``whisper-cpp`` / ``whisper`` binary.
  - ``windows``: Offline Windows SAPI ``SpeechRecognitionEngine`` fallback (if lang pack installed).
  - ``player2``: Optional Player2 local desktop compatibility (``http://127.0.0.1:4315``).
  - ``custom``: Command template from ``OALGOMIND_STT_CMD`` (no shell interpolation).
  - ``auto``: First available backend.
"""

from __future__ import annotations

import argparse
from array import array
import base64
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence
import urllib.error
import urllib.request
import uuid

MAX_AUDIO_BYTES = 2 * 1024 * 1024  # 2 MiB strict cap (matches Java PcmWavCodec)
DEFAULT_TTS_SAMPLE_RATE = 24000
DEFAULT_STT_SAMPLE_RATE = 16000
MIN_SAMPLE_RATE = 8000
MAX_SAMPLE_RATE = 96000
MAX_NATIVE_TTS_RATE = 48000
DEFAULT_SILENCE_RMS = 120.0
DEFAULT_TRIM_RMS = 150.0
DEFAULT_TRIM_PAD_MS = 40
DEFAULT_TARGET_RMS = 4125.0  # -18.0 dBFS relative to 32767 full scale
DEFAULT_MAX_GAIN = 6.0
DEFAULT_FADE_MS = 8
DEFAULT_DC_CUTOFF_HZ = 80.0
DEFAULT_HTTP_TIMEOUT = 30.0
DEFAULT_PLAYER2_URL = "http://127.0.0.1:4315"

TTS_BACKENDS = ("auto", "openai", "elevenlabs", "gemini", "piper", "edge", "windows", "custom")
STT_BACKENDS = ("auto", "openai", "whisper_cli", "windows", "player2", "custom")

_SAPI_LANG_TAGS = {
    "it": ("it-IT", "it"),
    "en": ("en-US", "en-GB", "en"),
    "es": ("es-ES", "es-MX", "es"),
    "fr": ("fr-FR", "fr"),
    "de": ("de-DE", "de"),
    "pt": ("pt-BR", "pt-PT", "pt"),
    "ja": ("ja-JP", "ja"),
}

_EDGE_DEFAULT_VOICES = {
    "it": "it-IT-ElsaNeural",
    "en": "en-US-AvaMultilingualNeural",
    "es": "es-ES-ElviraNeural",
    "fr": "fr-FR-DeniseNeural",
    "de": "de-DE-KatjaNeural",
    "pt": "pt-BR-FranciscaNeural",
    "ja": "ja-JP-NanamiNeural",
}

_EDGE_VOICE_ALIASES = {
    "elsa": "it-IT-ElsaNeural",
    "isabella": "it-IT-IsabellaNeural",
    "diego": "it-IT-DiegoNeural",
    "ava": "en-US-AvaMultilingualNeural",
    "aria": "en-US-AriaNeural",
}

_OPENAI_STYLE_INSTRUCTIONS = {
    "cheerful": "Speak warmly and cheerfully with bright, natural energy.",
    "happy": "Speak warmly and happily with friendly inflection.",
    "excited": "Speak with lively enthusiasm and upbeat pacing.",
    "angry": "Speak firmly and intensely with crisp articulation.",
    "sad": "Speak softly and gently with a subdued, empathetic tone.",
    "surprised": "Speak with expressive surprise and energetic pitch lift.",
    "whisper": "Speak in a soft, quiet, close-mic whisper.",
    "calm": "Speak calmly, smoothly, and steadily.",
}

# Pre-compiled speech sanitizer patterns
_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_RAW_JSON_OBJ_RE = re.compile(r'\{[^{}]*"[^"]+"\s*:[^{}]*\}')
_RAW_JSON_ARR_RE = re.compile(r'\[\s*(?:"[^"]*"|\d+|\{[^{}]*\})(?:\s*,\s*(?:"[^"]*"|\d+|\{[^{}]*\}))*\s*\]')
_LEADING_TAG_RE = re.compile(r"^(?:\[(?:AI|BOT|COMPANION|SYSTEM|VOICE)\]\s*)+", re.IGNORECASE)
_MC_COLOR_RE = re.compile(r"§[0-9a-fk-or]", re.IGNORECASE)
_MD_HEADING_RE = re.compile(r"(?m)^\s{0,3}#{1,6}\s+")
_MD_QUOTE_RE = re.compile(r"(?m)^\s*>\s?")
_MD_BULLET_RE = re.compile(r"(?m)^\s*[-*+]\s+")
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_MD_EMPH_RE = re.compile(r"(\*\*\*|\*\*|\*|___|__|~~)")
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FA6F"
    "\U0001FA70-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "\uFE0E\uFE0F\u200D"
    "]+",
    flags=re.UNICODE,
)
_WHITESPACE_RE = re.compile(r"\s+")
# Split after sentence-ending punctuation (. ! ? ;) followed by whitespace/end,
# which naturally preserves decimal numbers like "20.0" or "4.5".
_SENTENCE_SPLIT_RE = re.compile(r"(?:[.!?;]+(?:\s+|$)|\n+)")


class VoiceIOError(RuntimeError):
    """Raised when WAV decoding, resampling, TTS, or STT fails."""


class VoiceCapExceededError(VoiceIOError):
    """Raised when an audio payload exceeds ``MAX_AUDIO_BYTES`` (2 MiB)."""


class VoiceBackendUnavailableError(VoiceIOError):
    """Raised when no requested TTS/STT backend is available on this host."""


# ---------------------------------------------------------------------------
# Speech sanitizer & streaming sentence splitter
# ---------------------------------------------------------------------------


def sanitize_for_speech(text: str) -> str:
    """Strip markdown, code blocks, URLs, raw JSON, ``[AI]`` prefixes, and emojis for natural TTS."""
    if not text:
        return ""
    s = str(text)
    s = _MC_COLOR_RE.sub("", s)
    s = _LEADING_TAG_RE.sub("", s.lstrip())
    s = _FENCED_CODE_RE.sub(" ", s)
    s = _MD_LINK_RE.sub(r"\1", s)
    s = _URL_RE.sub(" ", s)
    # Strip nested/flat raw JSON blocks iteratively
    for _ in range(3):
        updated = _RAW_JSON_OBJ_RE.sub(" ", s)
        updated = _RAW_JSON_ARR_RE.sub(" ", updated)
        if updated == s:
            break
        s = updated
    s = _INLINE_CODE_RE.sub(r"\1", s)
    s = _MD_HEADING_RE.sub("", s)
    s = _MD_QUOTE_RE.sub("", s)
    s = _MD_BULLET_RE.sub("", s)
    s = _MD_EMPH_RE.sub("", s)
    s = _EMOJI_RE.sub(" ", s)
    s = _WHITESPACE_RE.sub(" ", s).strip()
    s = _LEADING_TAG_RE.sub("", s).strip()
    # Collapse leftover stray brackets/markdown artifacts
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = _WHITESPACE_RE.sub(" ", s).strip()
    return s


def _split_long_clause(clause: str, max_chars: int) -> list[str]:
    text = clause.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_chars:
        window = remaining[: max_chars + 1]
        cut = -1
        for sep in (", ", ": ", " - ", " "):
            idx = window.rfind(sep)
            if idx >= max_chars // 3:
                cut = idx + len(sep)
                break
        if cut <= 0:
            cut = max_chars
        part = remaining[:cut].strip()
        if part:
            chunks.append(part)
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def split_into_sentences(text: str, max_chars: int = 220) -> list[str]:
    """Split text cleanly at ``.`` / ``!`` / ``?`` / ``;`` boundaries for low-latency TTS queuing."""
    clean = _WHITESPACE_RE.sub(" ", (text or "").replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not clean:
        return []
    limit = max(24, int(max_chars))

    raw_sentences: list[str] = []
    start = 0
    for match in _SENTENCE_SPLIT_RE.finditer(clean):
        end = match.end()
        seg = clean[start:end].strip()
        if seg:
            raw_sentences.append(seg)
        start = end
    tail = clean[start:].strip()
    if tail:
        raw_sentences.append(tail)

    out: list[str] = []
    for seg in raw_sentences:
        if len(seg) <= limit:
            out.append(seg)
        else:
            out.extend(_split_long_clause(seg, limit))
    return out


# ---------------------------------------------------------------------------
# Pure-stdlib WAV / PCM16 codec & HD DSP mastering
# ---------------------------------------------------------------------------


def _ensure_little_endian_i16(samples: array) -> array:
    if samples.typecode != "h":
        raise VoiceIOError(f"Expected int16 array('h'), got typecode {samples.typecode!r}")
    if sys.byteorder != "little":
        out = array("h", samples)
        out.byteswap()
        return out
    return samples


def _clamp_i16(val: float) -> int:
    iv = int(round(val))
    if iv > 32767:
        return 32767
    if iv < -32768:
        return -32768
    return iv


def decode_wav(data: bytes, *, max_bytes: int = MAX_AUDIO_BYTES) -> tuple[array, int, int]:
    """Parse a RIFF/WAVE PCM16 buffer into ``(samples_i16, sample_rate, channels)``.

    Handles arbitrary chunk ordering and extra metadata chunks (``LIST``, ``fact``, ``JUNK``).
    Rejects payloads larger than ``max_bytes`` before decoding.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise VoiceIOError("WAV payload must be bytes-like")
    raw = bytes(data)
    if len(raw) > max_bytes:
        raise VoiceCapExceededError(f"WAV payload size {len(raw)} bytes exceeds cap of {max_bytes} bytes")
    if len(raw) < 12:
        raise VoiceIOError(f"WAV payload too short ({len(raw)} bytes)")
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise VoiceIOError("Invalid WAV header (expected RIFF/WAVE)")

    pos = 12
    length = len(raw)
    audio_format: int | None = None
    channels: int | None = None
    sample_rate: int | None = None
    bits_per_sample: int | None = None
    pcm_bytes: bytes | None = None

    while pos + 8 <= length:
        chunk_id = raw[pos : pos + 4]
        chunk_size = struct.unpack_from("<I", raw, pos + 4)[0]
        pos += 8
        if chunk_size > length - pos:
            raise VoiceIOError(f"Truncated WAV chunk {chunk_id!r} (claims {chunk_size} bytes, {length - pos} left)")
        chunk_data = raw[pos : pos + chunk_size]
        pos += chunk_size
        if chunk_size & 1 and pos < length:
            pos += 1  # word-aligned padding byte

        if chunk_id == b"fmt ":
            if len(chunk_data) < 16:
                raise VoiceIOError("WAV fmt chunk shorter than 16 bytes")
            audio_format, channels, sample_rate, _byte_rate, _block_align, bits_per_sample = struct.unpack_from(
                "<HHIIHH", chunk_data, 0
            )
        elif chunk_id == b"data":
            pcm_bytes = chunk_data

    if audio_format is None or channels is None or sample_rate is None or bits_per_sample is None:
        raise VoiceIOError("WAV missing fmt chunk")
    if audio_format != 1:
        raise VoiceIOError(f"Unsupported WAV audio format {audio_format} (only PCM=1 supported)")
    if bits_per_sample != 16:
        raise VoiceIOError(f"Unsupported WAV bit depth {bits_per_sample} (only 16-bit PCM supported)")
    if channels < 1 or channels > 8:
        raise VoiceIOError(f"Unsupported WAV channel count: {channels}")
    if sample_rate < MIN_SAMPLE_RATE or sample_rate > MAX_SAMPLE_RATE:
        raise VoiceIOError(f"Unsupported WAV sample rate: {sample_rate} Hz")
    if pcm_bytes is None:
        raise VoiceIOError("WAV missing data chunk")
    if len(pcm_bytes) > max_bytes:
        raise VoiceCapExceededError(f"WAV PCM data {len(pcm_bytes)} bytes exceeds cap of {max_bytes} bytes")
    usable = len(pcm_bytes) - (len(pcm_bytes) % (2 * channels))
    samples = array("h")
    samples.frombytes(pcm_bytes[:usable])
    if sys.byteorder != "little":
        samples.byteswap()
    return samples, sample_rate, channels


def encode_wav(
    samples: array | Sequence[int],
    sample_rate: int = DEFAULT_TTS_SAMPLE_RATE,
    channels: int = 1,
    *,
    max_bytes: int = MAX_AUDIO_BYTES,
) -> bytes:
    """Encode signed 16-bit PCM samples into a canonical 44-byte RIFF/WAVE PCM16 buffer."""
    if channels < 1 or channels > 8:
        raise VoiceIOError(f"Unsupported channel count: {channels}")
    if sample_rate < MIN_SAMPLE_RATE or sample_rate > MAX_SAMPLE_RATE:
        raise VoiceIOError(f"Unsupported sample rate: {sample_rate} Hz")

    if isinstance(samples, array):
        arr = _ensure_little_endian_i16(samples)
    else:
        arr = array("h", (_clamp_i16(float(x)) for x in samples))
        if sys.byteorder != "little":
            arr.byteswap()

    pcm_len = len(arr) * 2
    if pcm_len % (2 * channels) != 0:
        raise VoiceIOError("Sample count is not a multiple of channel count")
    total_len = 44 + pcm_len
    if total_len > max_bytes:
        raise VoiceCapExceededError(f"Encoded WAV size {total_len} bytes exceeds cap of {max_bytes} bytes")

    byte_rate = sample_rate * channels * 2
    block_align = channels * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + pcm_len,
        b"WAVE",
        b"fmt ",
        16,
        1,  # PCM
        channels,
        sample_rate,
        byte_rate,
        block_align,
        16,
        b"data",
        pcm_len,
    )
    return header + arr.tobytes()


def downmix_to_mono(samples: array | Sequence[int], channels: int) -> array:
    """Downmix interleaved PCM16 samples to single-channel mono."""
    if channels <= 1:
        return array("h", samples)
    src = samples if isinstance(samples, array) else array("h", samples)
    frames = len(src) // channels
    out = array("h", [0]) * frames
    inv = 1.0 / float(channels)
    for i in range(frames):
        base = i * channels
        acc = 0
        for ch in range(channels):
            acc += src[base + ch]
        out[i] = _clamp_i16(acc * inv)
    return out


def resample_linear(samples: array | Sequence[int], src_rate: int, dst_rate: int) -> array:
    """Linearly resample mono PCM16 samples from ``src_rate`` to ``dst_rate``."""
    if src_rate < MIN_SAMPLE_RATE or src_rate > MAX_SAMPLE_RATE:
        raise VoiceIOError(f"Unsupported source sample rate: {src_rate}")
    if dst_rate < MIN_SAMPLE_RATE or dst_rate > MAX_SAMPLE_RATE:
        raise VoiceIOError(f"Unsupported destination sample rate: {dst_rate}")
    src = samples if isinstance(samples, array) else array("h", samples)
    n = len(src)
    if n == 0 or src_rate == dst_rate:
        return array("h", src)
    dst_len = max(1, int(round(n * (float(dst_rate) / float(src_rate)))))
    if n == 1:
        return array("h", [src[0]]) * dst_len
    ratio = float(src_rate) / float(dst_rate)
    last = n - 1
    out = array("h", [0]) * dst_len
    for i in range(dst_len):
        pos = i * ratio
        idx = int(pos)
        if idx >= last:
            out[i] = src[last]
        else:
            frac = pos - idx
            s0 = src[idx]
            s1 = src[idx + 1]
            out[i] = _clamp_i16(s0 + (s1 - s0) * frac)
    return out


def resample_cubic(samples: array | Sequence[int], src_rate: int, dst_rate: int) -> array:
    """Catmull-Rom cubic interpolation resampler for mono PCM16 samples."""
    if src_rate < MIN_SAMPLE_RATE or src_rate > MAX_SAMPLE_RATE:
        raise VoiceIOError(f"Unsupported source sample rate: {src_rate}")
    if dst_rate < MIN_SAMPLE_RATE or dst_rate > MAX_SAMPLE_RATE:
        raise VoiceIOError(f"Unsupported destination sample rate: {dst_rate}")
    src = samples if isinstance(samples, array) else array("h", samples)
    n = len(src)
    if n == 0 or src_rate == dst_rate:
        return array("h", src)
    dst_len = max(1, int(round(n * (float(dst_rate) / float(src_rate)))))
    if n == 1:
        return array("h", [src[0]]) * dst_len
    if n < 4:
        return resample_linear(src, src_rate, dst_rate)

    ratio = float(src_rate) / float(dst_rate)
    last = n - 1
    out = array("h", [0]) * dst_len
    for i in range(dst_len):
        pos = i * ratio
        idx = int(pos)
        if idx >= last:
            out[i] = src[last]
            continue
        t = pos - idx
        t2 = t * t
        t3 = t2 * t
        i0 = idx - 1 if idx > 0 else 0
        i1 = idx
        i2 = idx + 1 if idx + 1 <= last else last
        i3 = idx + 2 if idx + 2 <= last else last
        p0 = float(src[i0])
        p1 = float(src[i1])
        p2 = float(src[i2])
        p3 = float(src[i3])
        val = 0.5 * (
            (2.0 * p1)
            + (-p0 + p2) * t
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
        )
        out[i] = _clamp_i16(val)
    return out


def remove_dc_and_rumble(
    samples: array | Sequence[int],
    sample_rate: int,
    *,
    cutoff_hz: float = DEFAULT_DC_CUTOFF_HZ,
) -> array:
    """1st-order high-pass DC-blocker and sub-80 Hz rumble filter."""
    src = samples if isinstance(samples, array) else array("h", samples)
    n = len(src)
    if n == 0 or sample_rate <= 0 or cutoff_hz <= 0.0:
        return array("h", src)
    rc = 1.0 / (2.0 * math.pi * float(cutoff_hz))
    dt = 1.0 / float(sample_rate)
    alpha = rc / (rc + dt)
    out = array("h", [0]) * n
    prev_x = float(src[0])
    prev_y = 0.0
    out[0] = 0
    for i in range(1, n):
        x = float(src[i])
        y = alpha * (prev_y + x - prev_x)
        prev_x = x
        prev_y = y
        out[i] = _clamp_i16(y)
    return out


def trim_silence(
    samples: array | Sequence[int],
    sample_rate: int,
    *,
    threshold_rms: float = DEFAULT_TRIM_RMS,
    pad_ms: int = DEFAULT_TRIM_PAD_MS,
) -> array:
    """Trim leading and trailing silence while preserving ``pad_ms`` natural breath padding."""
    src = samples if isinstance(samples, array) else array("h", samples)
    n = len(src)
    if n == 0 or sample_rate <= 0:
        return array("h", src)
    win = max(1, int(round(sample_rate * 0.010)))  # 10 ms analysis window
    thresh_sq = float(threshold_rms) * float(threshold_rms)

    first_active: int | None = None
    last_active: int | None = None

    for start in range(0, n, win):
        end = min(n, start + win)
        acc = 0.0
        for j in range(start, end):
            v = float(src[j])
            acc += v * v
        if (acc / float(end - start)) >= thresh_sq:
            first_active = start
            break

    if first_active is None:
        return array("h", src)

    for end in range(n, 0, -win):
        start = max(0, end - win)
        acc = 0.0
        for j in range(start, end):
            v = float(src[j])
            acc += v * v
        if (acc / float(end - start)) >= thresh_sq:
            last_active = end
            break

    if last_active is None or last_active <= first_active:
        return array("h", src)

    pad_samples = max(0, int(round((sample_rate * float(pad_ms)) / 1000.0)))
    lo = max(0, first_active - pad_samples)
    hi = min(n, last_active + pad_samples)
    return array("h", src[lo:hi])


def normalize_and_limit(
    samples: array | Sequence[int],
    *,
    target_rms: float = DEFAULT_TARGET_RMS,
    max_gain: float = DEFAULT_MAX_GAIN,
    soft_knee: float = 0.80,
    ceiling: float = 0.96,
) -> array:
    """Normalize speech RMS toward ``-18 dBFS`` with a soft-knee ``tanh`` peak limiter (zero hard clipping)."""
    src = samples if isinstance(samples, array) else array("h", samples)
    n = len(src)
    if n == 0:
        return array("h", src)
    rms = compute_rms(src)
    if rms < 1e-3:
        return array("h", src)

    gain = min(float(max_gain), float(target_rms) / rms)
    ceil = max(0.7, min(0.99, float(ceiling)))
    knee = max(0.5, min(ceil - 0.05, float(soft_knee)))
    headroom = ceil - knee
    inv_scale = 1.0 / 32767.0
    out = array("h", [0]) * n
    for i in range(n):
        x = (float(src[i]) * gain) * inv_scale
        ax = abs(x)
        if ax <= knee:
            y = x
        else:
            limited = knee + headroom * math.tanh((ax - knee) / headroom)
            y = limited if x >= 0.0 else -limited
        out[i] = _clamp_i16(y * 32767.0)
    return out


def apply_fade_declick(
    samples: array | Sequence[int],
    sample_rate: int,
    *,
    fade_ms: int = DEFAULT_FADE_MS,
) -> array:
    """Apply smooth raised-cosine fade-in and fade-out de-click ramps."""
    src = samples if isinstance(samples, array) else array("h", samples)
    n = len(src)
    if n < 2 or sample_rate <= 0 or fade_ms <= 0:
        return array("h", src)
    fade_len = min(n // 2, max(1, int(round((sample_rate * float(fade_ms)) / 1000.0))))
    out = array("h", src)
    if fade_len <= 1:
        out[0] = 0
        out[n - 1] = 0
        return out
    denom = float(fade_len - 1)
    for i in range(fade_len):
        w = 0.5 * (1.0 - math.cos((math.pi * float(i)) / denom))
        out[i] = _clamp_i16(float(out[i]) * w)
        tail_idx = n - 1 - i
        out[tail_idx] = _clamp_i16(float(out[tail_idx]) * w)
    return out


def master_pcm(
    samples: array | Sequence[int],
    sample_rate: int,
    *,
    dc_cutoff_hz: float = DEFAULT_DC_CUTOFF_HZ,
    trim_rms: float = DEFAULT_TRIM_RMS,
    trim_pad_ms: int = DEFAULT_TRIM_PAD_MS,
    target_rms: float = DEFAULT_TARGET_RMS,
    max_gain: float = DEFAULT_MAX_GAIN,
    fade_ms: int = DEFAULT_FADE_MS,
) -> array:
    """Run full broadcast mastering chain: DC-blocker -> silence trim -> -18 dBFS norm/limiter -> fade de-click."""
    pcm = samples if isinstance(samples, array) else array("h", samples)
    if not pcm:
        return array("h")
    pcm = remove_dc_and_rumble(pcm, sample_rate, cutoff_hz=dc_cutoff_hz)
    pcm = trim_silence(pcm, sample_rate, threshold_rms=trim_rms, pad_ms=trim_pad_ms)
    pcm = normalize_and_limit(pcm, target_rms=target_rms, max_gain=max_gain)
    pcm = apply_fade_declick(pcm, sample_rate, fade_ms=fade_ms)
    return pcm


def normalize_wav(
    data: bytes,
    target_rate: int = DEFAULT_STT_SAMPLE_RATE,
    *,
    max_bytes: int = MAX_AUDIO_BYTES,
    cubic: bool = True,
) -> bytes:
    """Validate, downmix to mono, resample to ``target_rate``, and enforce ``max_bytes``."""
    samples, src_rate, channels = decode_wav(data, max_bytes=max_bytes)
    mono = downmix_to_mono(samples, channels)
    if src_rate != target_rate:
        mono = resample_cubic(mono, src_rate, target_rate) if cubic else resample_linear(mono, src_rate, target_rate)
    return encode_wav(mono, target_rate, 1, max_bytes=max_bytes)


def compute_rms(samples: array | Sequence[int]) -> float:
    """Compute root-mean-square amplitude over signed 16-bit PCM samples."""
    n = len(samples)
    if n == 0:
        return 0.0
    total = 0.0
    for s in samples:
        fs = float(s)
        total += fs * fs
    return math.sqrt(total / float(n))


def wav_info(data: bytes, *, max_bytes: int = MAX_AUDIO_BYTES) -> dict[str, Any]:
    """Return metadata (sample_rate, channels, frames, duration_ms, rms, bytes) for a WAV buffer."""
    samples, rate, channels = decode_wav(data, max_bytes=max_bytes)
    frames = len(samples) // channels if channels > 0 else 0
    duration_ms = int(round((frames * 1000.0) / float(rate))) if rate > 0 else 0
    mono = downmix_to_mono(samples, channels)
    return {
        "sample_rate": rate,
        "channels": channels,
        "frames": frames,
        "duration_ms": duration_ms,
        "rms": round(compute_rms(mono), 2),
        "bytes": len(data),
    }


def is_silent(data: bytes, rms_threshold: float = DEFAULT_SILENCE_RMS) -> bool:
    """Return True if the WAV buffer is empty, invalid, or below ``rms_threshold``."""
    try:
        samples, _rate, channels = decode_wav(data)
    except VoiceIOError:
        return True
    if not samples:
        return True
    mono = downmix_to_mono(samples, channels)
    return compute_rms(mono) < rms_threshold


def generate_sine_wav(
    freq_hz: float = 440.0,
    duration_s: float = 0.25,
    sample_rate: int = DEFAULT_STT_SAMPLE_RATE,
    amplitude: float = 0.25,
) -> bytes:
    """Generate a synthetic mono PCM16 sine wave WAV (for self-tests & diagnostics)."""
    frames = max(1, int(round(duration_s * sample_rate)))
    amp = max(0.0, min(1.0, amplitude)) * 32767.0
    step = (2.0 * math.pi * freq_hz) / float(sample_rate)
    samples = array("h", (_clamp_i16(math.sin(i * step) * amp) for i in range(frames)))
    return encode_wav(samples, sample_rate, 1)


def generate_silence_wav(duration_s: float = 0.25, sample_rate: int = DEFAULT_STT_SAMPLE_RATE) -> bytes:
    """Generate silent mono PCM16 WAV bytes."""
    frames = max(1, int(round(duration_s * sample_rate)))
    return encode_wav(array("h", [0]) * frames, sample_rate, 1)


def build_multipart_form(
    fields: Mapping[str, str],
    files: Sequence[tuple[str, str, str, bytes]],
) -> tuple[bytes, str]:
    """Build an RFC 7578 ``multipart/form-data`` request body using stdlib only.

    ``files`` is a sequence of ``(field_name, filename, content_type, data_bytes)``.
    Returns ``(body_bytes, content_type_header)``.
    """
    boundary = f"----OalgoMindBoundary{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        safe_name = name.replace('"', "")
        chunks.append(f"--{boundary}\r\n".encode("ascii"))
        chunks.append(f'Content-Disposition: form-data; name="{safe_name}"\r\n\r\n'.encode("utf-8"))
        chunks.append(str(value).encode("utf-8"))
        chunks.append(b"\r\n")
    for field_name, filename, content_type, payload in files:
        safe_field = field_name.replace('"', "")
        safe_file = filename.replace('"', "").replace("\r", "").replace("\n", "")
        chunks.append(f"--{boundary}\r\n".encode("ascii"))
        chunks.append(
            f'Content-Disposition: form-data; name="{safe_field}"; filename="{safe_file}"\r\n'.encode("utf-8")
        )
        chunks.append(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        chunks.append(payload)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


# ---------------------------------------------------------------------------
# Backend discovery & helpers
# ---------------------------------------------------------------------------


def _normalize_lang(lang: str | None) -> str:
    if not lang:
        return "en"
    low = lang.strip().lower().replace("_", "-")
    return low.split("-", 1)[0] or "en"


def _clamp_speed(speed: float) -> float:
    return max(0.5, min(2.0, float(speed)))


def _clamp_pitch(pitch: float) -> float:
    return max(-6.0, min(6.0, float(pitch)))


def _is_loopback_url(url: str) -> bool:
    low = url.lower()
    return (
        low.startswith("http://127.0.0.1")
        or low.startswith("http://localhost")
        or low.startswith("http://[::1]")
    )


def _find_powershell() -> str | None:
    if os.name != "nt":
        return None
    return shutil.which("powershell.exe") or shutil.which("powershell")


def _find_whisper_cli() -> str | None:
    env_bin = os.environ.get("WHISPER_CLI_BIN")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for candidate in ("whisper-cli", "whisper-cpp", "whisper"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _find_piper() -> tuple[str | None, str | None]:
    env_bin = os.environ.get("PIPER_BIN")
    bin_path = env_bin if env_bin and Path(env_bin).is_file() else shutil.which("piper")
    model_path = os.environ.get("PIPER_MODEL")
    if model_path and not Path(model_path).is_file():
        model_path = None
    return bin_path, model_path


def _find_edge_tts_cmd() -> list[str] | None:
    exe = shutil.which("edge-tts")
    if exe:
        return [exe]
    try:
        import importlib.util

        if importlib.util.find_spec("edge_tts") is not None:
            return [sys.executable, "-m", "edge_tts"]
    except Exception:
        pass
    return None


def _openai_tts_config() -> tuple[str, str, str]:
    base_url = (
        os.environ.get("OALGOMIND_TTS_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or "https://api.openai.com/v1"
    ).rstrip("/")
    api_key = (
        os.environ.get("OALGOMIND_TTS_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    model = os.environ.get("OALGOMIND_TTS_MODEL") or os.environ.get("OPENAI_TTS_MODEL") or "gpt-4o-mini-tts"
    return base_url, api_key, model


def _gemini_tts_config() -> tuple[str, str, str, str]:
    base_url = (
        os.environ.get("OALGOMIND_GEMINI_BASE_URL")
        or "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")
    api_key = (
        os.environ.get("GEMINI_API_KEY")
        or os.environ.get("GOOGLE_API_KEY")
        or ""
    ).strip()
    model = os.environ.get("OALGOMIND_GEMINI_TTS_MODEL") or "gemini-2.5-flash-preview-tts"
    default_voice = os.environ.get("OALGOMIND_GEMINI_TTS_VOICE") or "Kore"
    return base_url, api_key, model, default_voice


def _elevenlabs_tts_config() -> tuple[str, str, str, str]:
    base_url = (
        os.environ.get("OALGOMIND_ELEVENLABS_BASE_URL")
        or "https://api.elevenlabs.io/v1"
    ).rstrip("/")
    api_key = (os.environ.get("ELEVENLABS_API_KEY") or "").strip()
    model = os.environ.get("OALGOMIND_ELEVENLABS_MODEL") or "eleven_multilingual_v2"
    default_voice = os.environ.get("OALGOMIND_ELEVENLABS_VOICE_ID") or "21m00Tcm4TlvDq8ikWAM"
    return base_url, api_key, model, default_voice


def _openai_stt_config() -> tuple[str, str, str]:
    explicit_url = os.environ.get("OALGOMIND_STT_BASE_URL") or os.environ.get("GROQ_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    custom_key = os.environ.get("OALGOMIND_STT_API_KEY", "").strip()

    if explicit_url:
        base_url = explicit_url.rstrip("/")
        api_key = custom_key or openai_key or groq_key
        default_model = "whisper-large-v3-turbo" if "groq.com" in base_url.lower() else "whisper-1"
    elif openai_key or custom_key:
        base_url = "https://api.openai.com/v1"
        api_key = custom_key or openai_key
        default_model = "whisper-1"
    elif groq_key:
        base_url = "https://api.groq.com/openai/v1"
        api_key = groq_key
        default_model = "whisper-large-v3-turbo"
    else:
        base_url = "https://api.openai.com/v1"
        api_key = ""
        default_model = "whisper-1"

    model = os.environ.get("OALGOMIND_STT_MODEL") or default_model
    return base_url, api_key, model


def _tokenize_template(template: str, replacements: Mapping[str, str]) -> list[str]:
    """Split a command template into argv tokens and substitute placeholders safely (no shell)."""
    tokens = shlex.split(template, posix=(os.name != "nt"))
    out: list[str] = []
    for tok in tokens:
        if os.name == "nt" and len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
            tok = tok[1:-1]
        expanded = tok
        for key, val in replacements.items():
            expanded = expanded.replace("{" + key + "}", val)
        out.append(expanded)
    return out


def _encode_ps_command(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def _fit_wav_under_cap(
    wav_bytes: bytes,
    preferred_rate: int = DEFAULT_TTS_SAMPLE_RATE,
    *,
    apply_mastering: bool = True,
) -> bytes:
    """Normalize & master synthesized WAV to mono PCM16, keeping native up to 48 kHz under 2 MiB.

    Steps down ``48000 -> 24000 -> 16000 -> 12000 -> 8000`` only if needed to fit ``MAX_AUDIO_BYTES``.
    """
    # Allow decoding raw TTS buffers larger than 2 MiB so rate step-down can fit them under the cap.
    samples, src_rate, channels = decode_wav(wav_bytes, max_bytes=MAX_AUDIO_BYTES * 8)
    mono = downmix_to_mono(samples, channels)
    if apply_mastering:
        mono = master_pcm(mono, src_rate)

    pref = max(MIN_SAMPLE_RATE, min(MAX_NATIVE_TTS_RATE, int(preferred_rate)))
    # Preserve native rate up to 48 kHz when >= preferred_rate; otherwise start at preferred_rate.
    start_rate = min(src_rate, MAX_NATIVE_TTS_RATE) if src_rate >= pref else pref

    candidates: list[int] = [start_rate]
    for fallback in (48000, 24000, 16000, 12000, 8000):
        if fallback < start_rate and fallback not in candidates:
            candidates.append(fallback)

    last_err: Exception | None = None
    for rate in candidates:
        try:
            resampled = resample_cubic(mono, src_rate, rate) if rate != src_rate else mono
            return encode_wav(resampled, rate, 1, max_bytes=MAX_AUDIO_BYTES)
        except VoiceCapExceededError as exc:
            last_err = exc
    raise last_err or VoiceCapExceededError(f"Audio exceeds {MAX_AUDIO_BYTES} byte cap")


def resolve_auto_tts_order(*, custom_cmd: str | None = None) -> list[str]:
    """Return available TTS backends ordered by HD neural quality first.

    Priority: ``openai`` -> ``elevenlabs`` -> ``gemini`` -> ``piper`` -> ``edge`` -> ``windows`` -> ``custom``.
    """
    order: list[str] = []
    tts_url, tts_key, _ = _openai_tts_config()
    if tts_key or _is_loopback_url(tts_url):
        order.append("openai")
    el_url, el_key, _, _ = _elevenlabs_tts_config()
    if el_key or _is_loopback_url(el_url):
        order.append("elevenlabs")
    gem_url, gem_key, _, _ = _gemini_tts_config()
    if gem_key or _is_loopback_url(gem_url):
        order.append("gemini")
    piper_bin, piper_model = _find_piper()
    if piper_bin and piper_model:
        order.append("piper")
    if _find_edge_tts_cmd() and shutil.which("ffmpeg"):
        order.append("edge")
    if _find_powershell():
        order.append("windows")
    if os.environ.get("OALGOMIND_TTS_CMD", "").strip() or custom_cmd:
        order.append("custom")
    return order


def list_backends() -> dict[str, Any]:
    """Report available TTS and STT backends on the current host (never exposes secrets)."""
    tts_url, tts_key, tts_model = _openai_tts_config()
    el_url, el_key, el_model, _ = _elevenlabs_tts_config()
    gem_url, gem_key, gem_model, _ = _gemini_tts_config()
    stt_url, stt_key, stt_model = _openai_stt_config()
    piper_bin, piper_model = _find_piper()
    edge_cmd = _find_edge_tts_cmd()
    ffmpeg_bin = shutil.which("ffmpeg")
    whisper_bin = _find_whisper_cli()
    whisper_model = os.environ.get("WHISPER_MODEL")
    ps_bin = _find_powershell()

    return {
        "tts": {
            "openai": {
                "available": bool(tts_key) or _is_loopback_url(tts_url),
                "has_api_key": bool(tts_key),
                "model": tts_model,
            },
            "elevenlabs": {
                "available": bool(el_key) or _is_loopback_url(el_url),
                "has_api_key": bool(el_key),
                "model": el_model,
            },
            "gemini": {
                "available": bool(gem_key) or _is_loopback_url(gem_url),
                "has_api_key": bool(gem_key),
                "model": gem_model,
            },
            "piper": {"available": bool(piper_bin and piper_model), "has_bin": bool(piper_bin), "has_model": bool(piper_model)},
            "edge": {"available": bool(edge_cmd and ffmpeg_bin), "has_edge_tts": bool(edge_cmd), "has_ffmpeg": bool(ffmpeg_bin)},
            "windows": {"available": bool(ps_bin)},
            "custom": {"available": bool(os.environ.get("OALGOMIND_TTS_CMD", "").strip())},
        },
        "stt": {
            "openai": {
                "available": bool(stt_key) or _is_loopback_url(stt_url),
                "has_api_key": bool(stt_key),
                "model": stt_model,
            },
            "whisper_cli": {
                "available": bool(whisper_bin),
                "has_bin": bool(whisper_bin),
                "has_model": bool(whisper_model and Path(whisper_model).is_file()),
            },
            "windows": {"available": bool(ps_bin)},
            "player2": {"available": True, "url": os.environ.get("PLAYER2_URL") or DEFAULT_PLAYER2_URL},
            "custom": {"available": bool(os.environ.get("OALGOMIND_STT_CMD", "").strip())},
        },
    }


# ---------------------------------------------------------------------------
# TTS backends
# ---------------------------------------------------------------------------


def _tts_windows(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
) -> tuple[bytes, str]:
    del pitch, style  # Windows SAPI SpeechSynthesizer exposes Rate (-10..+10) directly
    ps = _find_powershell()
    if not ps:
        raise VoiceBackendUnavailableError("Windows SAPI TTS is only available on Windows with PowerShell")
    lang_code = _normalize_lang(lang)
    preferred = list(_SAPI_LANG_TAGS.get(lang_code, (lang_code,)))
    spd = _clamp_speed(speed)
    sapi_rate = max(-10, min(10, int(round((spd - 1.0) * 6.0))))

    with tempfile.TemporaryDirectory(prefix="oalgomind_tts_") as tmp:
        cfg_path = Path(tmp) / "cfg.json"
        out_path = Path(tmp) / "out.wav"
        cfg_path.write_text(
            json.dumps(
                {
                    "text": text,
                    "voice": voice or "",
                    "preferredCultures": preferred,
                    "rate": sapi_rate,
                    "sampleRate": DEFAULT_TTS_SAMPLE_RATE,
                    "outPath": str(out_path),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        script = (
            "$ErrorActionPreference = 'Stop'; "
            "Add-Type -AssemblyName System.Speech; "
            "$cfg = Get-Content -LiteralPath $env:OALGOMIND_TTS_CFG -Raw -Encoding UTF8 | ConvertFrom-Json; "
            "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$chosen = ''; "
            "$voices = $synth.GetInstalledVoices() | Where-Object { $_.Enabled }; "
            "if ($cfg.voice -and $cfg.voice.Trim().Length -gt 0) { "
            "  $match = $voices | Where-Object { $_.VoiceInfo.Name -like ('*' + $cfg.voice + '*') } | Select-Object -First 1; "
            "  if ($match) { $synth.SelectVoice($match.VoiceInfo.Name); $chosen = $match.VoiceInfo.Name } "
            "} "
            "if (-not $chosen) { "
            "  foreach ($cult in $cfg.preferredCultures) { "
            "    $match = $voices | Where-Object { $_.VoiceInfo.Culture.Name -like ($cult + '*') } | Select-Object -First 1; "
            "    if ($match) { $synth.SelectVoice($match.VoiceInfo.Name); $chosen = $match.VoiceInfo.Name; break } "
            "  } "
            "} "
            "if (-not $chosen) { $chosen = $synth.Voice.Name } "
            "$synth.Rate = [int]$cfg.rate; "
            "$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo([int]$cfg.sampleRate, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
            "$synth.SetOutputToWaveFile($cfg.outPath, $fmt); "
            "$synth.Speak([string]$cfg.text); "
            "$synth.Dispose(); "
            "Write-Output $chosen"
        )
        env = os.environ.copy()
        env["OALGOMIND_TTS_CFG"] = str(cfg_path)
        proc = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-EncodedCommand", _encode_ps_command(script)],
            capture_output=True,
            env=env,
            timeout=timeout,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"Windows SAPI TTS failed (exit {proc.returncode}): {err or 'unknown error'}")
        if not out_path.is_file():
            raise VoiceIOError("Windows SAPI TTS did not produce an output WAV file")
        chosen_voice = proc.stdout.decode("utf-8", errors="replace").strip() or "sapi-default"
        return out_path.read_bytes(), chosen_voice


def _tts_openai(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
) -> tuple[bytes, str]:
    del lang  # OpenAI neural TTS models auto-detect language natively
    base_url, api_key, model = _openai_tts_config()
    if not api_key and not _is_loopback_url(base_url):
        raise VoiceBackendUnavailableError(
            "OpenAI TTS requires OPENAI_API_KEY or OALGOMIND_TTS_API_KEY env var (or loopback OALGOMIND_TTS_BASE_URL)"
        )
    chosen_voice = voice or os.environ.get("OALGOMIND_TTS_VOICE") or "coral"
    url = f"{base_url}/audio/speech"
    body_obj: dict[str, Any] = {
        "model": model,
        "input": text,
        "voice": chosen_voice,
        "response_format": "wav",
        "speed": round(_clamp_speed(speed), 3),
    }
    style_key = (style or "").strip().lower()
    if style_key and style_key not in ("natural", "neutral"):
        instr = _OPENAI_STYLE_INSTRUCTIONS.get(style_key, f"Speak in a {style_key} tone.")
        if abs(pitch) >= 1.0:
            instr += " Slightly higher pitch." if pitch > 0 else " Slightly lower pitch."
        if "gpt-4o" in model.lower() or "mini-tts" in model.lower():
            body_obj["instructions"] = instr

    payload = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "audio/wav"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_AUDIO_BYTES * 4 + 1)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240]
        raise VoiceIOError(f"OpenAI TTS HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise VoiceIOError(f"OpenAI TTS request failed: {exc}") from exc
    if raw[:4] != b"RIFF":
        # Treat raw linear PCM16 24 kHz mono fallback
        if len(raw) % 2 == 0 and raw:
            samples = array("h")
            samples.frombytes(raw)
            if sys.byteorder != "little":
                samples.byteswap()
            raw = encode_wav(samples, 24000, 1, max_bytes=MAX_AUDIO_BYTES * 8)
        else:
            raise VoiceIOError("OpenAI TTS returned non-WAV audio payload")
    return raw, f"{model}:{chosen_voice}"


def _tts_gemini(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
) -> tuple[bytes, str]:
    del lang
    base_url, api_key, model, default_voice = _gemini_tts_config()
    if not api_key and not _is_loopback_url(base_url):
        raise VoiceBackendUnavailableError(
            "Gemini TTS requires GEMINI_API_KEY or GOOGLE_API_KEY env var"
        )
    chosen_voice = voice or default_voice
    model_path = model if model.startswith("models/") else f"models/{model}"
    url = f"{base_url}/{model_path}:generateContent"

    cues: list[str] = []
    style_key = (style or "").strip().lower()
    if style_key and style_key not in ("natural", "neutral"):
        cues.append(f"{style_key} tone")
    if speed > 1.15:
        cues.append("slightly faster pace")
    elif speed < 0.85:
        cues.append("slower pace")
    if pitch >= 1.5:
        cues.append("slightly higher pitch")
    elif pitch <= -1.5:
        cues.append("slightly lower pitch")
    prompt_text = f"Say in a {', '.join(cues)}: {text}" if cues else text

    body_obj = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": chosen_voice},
                }
            },
        },
    }
    payload = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["x-goog-api-key"] = api_key
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_json = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240]
        raise VoiceIOError(f"Gemini TTS HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise VoiceIOError(f"Gemini TTS request failed: {exc}") from exc

    try:
        parsed = json.loads(raw_json.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise VoiceIOError(f"Gemini TTS returned invalid JSON: {exc}") from exc

    inline_data: dict[str, Any] | None = None
    for cand in parsed.get("candidates") or []:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            if isinstance(part, dict) and isinstance(part.get("inlineData"), dict):
                inline_data = part["inlineData"]
                break
        if inline_data:
            break
    if not inline_data or not inline_data.get("data"):
        raise VoiceIOError("Gemini TTS response missing audio inlineData")

    audio_bytes = base64.b64decode(str(inline_data["data"]))
    if audio_bytes[:4] == b"RIFF":
        return audio_bytes, f"{model}:{chosen_voice}"

    mime = str(inline_data.get("mimeType") or "audio/L16;codec=pcm;rate=24000")
    rate_match = re.search(r"rate=(\d+)", mime, flags=re.IGNORECASE)
    pcm_rate = int(rate_match.group(1)) if rate_match else 24000
    if len(audio_bytes) % 2 != 0:
        audio_bytes = audio_bytes[:-1]
    if not audio_bytes:
        raise VoiceIOError("Gemini TTS returned empty PCM payload")
    samples = array("h")
    samples.frombytes(audio_bytes)
    if sys.byteorder != "little":
        samples.byteswap()
    wav_bytes = encode_wav(samples, pcm_rate, 1, max_bytes=MAX_AUDIO_BYTES * 8)
    return wav_bytes, f"{model}:{chosen_voice}"


def _tts_elevenlabs(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
) -> tuple[bytes, str]:
    del lang, pitch
    base_url, api_key, model, default_voice = _elevenlabs_tts_config()
    if not api_key and not _is_loopback_url(base_url):
        raise VoiceBackendUnavailableError("ElevenLabs TTS requires ELEVENLABS_API_KEY env var")
    chosen_voice = voice or default_voice
    url = f"{base_url}/text-to-speech/{chosen_voice}?output_format=pcm_24000"

    style_key = (style or "").strip().lower()
    stability = 0.5
    expressiveness = 0.0
    if style_key in ("excited", "cheerful", "happy", "angry", "surprised"):
        stability = 0.35
        expressiveness = 0.35
    elif style_key in ("calm", "sad", "whisper"):
        stability = 0.72
        expressiveness = 0.15

    el_speed = max(0.7, min(1.2, _clamp_speed(speed)))
    body_obj = {
        "text": text,
        "model_id": model,
        "voice_settings": {
            "stability": stability,
            "similarity_boost": 0.75,
            "style": expressiveness,
            "speed": round(el_speed, 3),
        },
    }
    payload = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "audio/pcm, audio/wav"}
    if api_key:
        headers["xi-api-key"] = api_key
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_AUDIO_BYTES * 4 + 1)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240]
        raise VoiceIOError(f"ElevenLabs TTS HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise VoiceIOError(f"ElevenLabs TTS request failed: {exc}") from exc

    if not raw:
        raise VoiceIOError("ElevenLabs TTS returned empty payload")
    if raw[:4] == b"RIFF":
        return raw, f"{model}:{chosen_voice}"
    if len(raw) % 2 != 0:
        raw = raw[:-1]
    samples = array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    wav_bytes = encode_wav(samples, 24000, 1, max_bytes=MAX_AUDIO_BYTES * 8)
    return wav_bytes, f"{model}:{chosen_voice}"


def _tts_edge(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
) -> tuple[bytes, str]:
    cmd = _find_edge_tts_cmd()
    if not cmd:
        raise VoiceBackendUnavailableError("edge_tts CLI is not installed (optional)")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise VoiceBackendUnavailableError("edge TTS requires ffmpeg on PATH to convert MP3 to PCM16 WAV")
    lang_code = _normalize_lang(lang)
    if voice:
        chosen_voice = _EDGE_VOICE_ALIASES.get(voice.strip().lower(), voice.strip())
    else:
        chosen_voice = _EDGE_DEFAULT_VOICES.get(lang_code, "en-US-AvaMultilingualNeural")

    spd = _clamp_speed(speed)
    rate_pct = int(round((spd - 1.0) * 100.0))
    rate_flag = f"{rate_pct:+d}%"

    pit = _clamp_pitch(pitch)
    pitch_hz = int(round(pit * 5.0))
    pitch_flag = f"{pitch_hz:+d}Hz"

    style_key = (style or "").strip().lower()
    vol_flag = "-20%" if style_key == "whisper" else "+0%"

    with tempfile.TemporaryDirectory(prefix="oalgomind_edge_") as tmp:
        txt_path = Path(tmp) / "input.txt"
        mp3_path = Path(tmp) / "out.mp3"
        wav_path = Path(tmp) / "out.wav"
        txt_path.write_text(text, encoding="utf-8")
        proc = subprocess.run(
            [
                *cmd,
                "--voice",
                chosen_voice,
                f"--rate={rate_flag}",
                f"--pitch={pitch_flag}",
                f"--volume={vol_flag}",
                "--file",
                str(txt_path),
                "--write-media",
                str(mp3_path),
            ],
            capture_output=True,
            timeout=timeout,
        )
        if proc.returncode != 0 or not mp3_path.is_file():
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"edge_tts failed (exit {proc.returncode}): {err}")
        conv = subprocess.run(
            [ffmpeg, "-y", "-i", str(mp3_path), "-ac", "1", "-ar", str(DEFAULT_TTS_SAMPLE_RATE), "-f", "wav", str(wav_path)],
            capture_output=True,
            timeout=timeout,
        )
        if conv.returncode != 0 or not wav_path.is_file():
            err = conv.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"ffmpeg MP3->WAV conversion failed: {err}")
        return wav_path.read_bytes(), chosen_voice


def _tts_piper(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
) -> tuple[bytes, str]:
    del lang, pitch, style
    piper_bin, env_model = _find_piper()
    if not piper_bin:
        raise VoiceBackendUnavailableError("piper binary not found on PATH (or PIPER_BIN)")
    model = voice if (voice and Path(voice).is_file()) else env_model
    if not model:
        raise VoiceBackendUnavailableError("piper requires PIPER_MODEL pointing to an .onnx voice model")
    spd = _clamp_speed(speed)
    length_scale = 1.0 / spd
    with tempfile.TemporaryDirectory(prefix="oalgomind_piper_") as tmp:
        wav_path = Path(tmp) / "out.wav"
        cmd = [piper_bin, "--model", model, "--output_file", str(wav_path)]
        if abs(spd - 1.0) >= 0.02:
            cmd.extend(["--length_scale", f"{length_scale:.3f}"])
        proc = subprocess.run(
            cmd,
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
        )
        if proc.returncode != 0 or not wav_path.is_file():
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"piper failed (exit {proc.returncode}): {err}")
        return wav_path.read_bytes(), Path(model).stem


def _tts_custom(
    text: str,
    lang: str,
    voice: str | None,
    timeout: float,
    *,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
    custom_cmd: str | None = None,
) -> tuple[bytes, str]:
    template = (custom_cmd or os.environ.get("OALGOMIND_TTS_CMD") or "").strip()
    if not template:
        raise VoiceBackendUnavailableError("custom TTS requires OALGOMIND_TTS_CMD env var")
    with tempfile.TemporaryDirectory(prefix="oalgomind_ctts_") as tmp:
        wav_path = Path(tmp) / "out.wav"
        txt_path = Path(tmp) / "input.txt"
        txt_path.write_text(text, encoding="utf-8")
        argv = _tokenize_template(
            template,
            {
                "text": text,
                "text_file": str(txt_path),
                "output": str(wav_path),
                "lang": _normalize_lang(lang),
                "voice": voice or "",
                "speed": f"{_clamp_speed(speed):.2f}",
                "pitch": f"{_clamp_pitch(pitch):.2f}",
                "style": style or "natural",
            },
        )
        if not argv:
            raise VoiceIOError("OALGOMIND_TTS_CMD expanded to an empty command")
        env = os.environ.copy()
        env["OALGOMIND_TTS_TEXT"] = text
        env["OALGOMIND_TTS_OUTPUT"] = str(wav_path)
        env["OALGOMIND_TTS_LANG"] = _normalize_lang(lang)
        env["OALGOMIND_TTS_VOICE"] = voice or ""
        env["OALGOMIND_TTS_SPEED"] = f"{_clamp_speed(speed):.2f}"
        env["OALGOMIND_TTS_PITCH"] = f"{_clamp_pitch(pitch):.2f}"
        env["OALGOMIND_TTS_STYLE"] = style or "natural"
        proc = subprocess.run(argv, capture_output=True, env=env, timeout=timeout)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"custom TTS failed (exit {proc.returncode}): {err}")
        if wav_path.is_file():
            raw = wav_path.read_bytes()
        else:
            raw = proc.stdout
        if not raw:
            raise VoiceIOError("custom TTS produced empty output")
        return raw, "custom"


def synthesize_speech(
    text: str,
    *,
    backend: str = "auto",
    lang: str = "en",
    voice: str | None = None,
    speed: float = 1.0,
    pitch: float = 0.0,
    style: str | None = None,
    target_rate: int = DEFAULT_TTS_SAMPLE_RATE,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    custom_cmd: str | None = None,
    sanitize: bool = True,
    master: bool = True,
) -> dict[str, Any]:
    """Synthesize ``text`` into HD mastered mono PCM16 WAV (``<= 2 MiB``)."""
    clean_text = sanitize_for_speech(text) if sanitize else (text or "").strip()
    if not clean_text:
        return {"ok": False, "error": "EMPTY_TEXT", "message": "Text for TTS must not be empty"}
    chosen = (backend or "auto").strip().lower()
    if chosen not in TTS_BACKENDS:
        return {"ok": False, "error": "UNKNOWN_TTS_BACKEND", "message": f"Unsupported TTS backend: {chosen!r}"}

    if chosen == "auto":
        order = resolve_auto_tts_order(custom_cmd=custom_cmd)
        if not order:
            return {
                "ok": False,
                "error": "NO_TTS_BACKEND",
                "message": (
                    "No TTS backend available (set OPENAI_API_KEY / ELEVENLABS_API_KEY / GEMINI_API_KEY, "
                    "install piper or edge-tts+ffmpeg, or set OALGOMIND_TTS_CMD)."
                ),
            }
    else:
        order = [chosen]

    errors: list[str] = []
    for name in order:
        try:
            if name == "openai":
                raw, used_voice = _tts_openai(clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style)
            elif name == "elevenlabs":
                raw, used_voice = _tts_elevenlabs(clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style)
            elif name == "gemini":
                raw, used_voice = _tts_gemini(clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style)
            elif name == "piper":
                raw, used_voice = _tts_piper(clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style)
            elif name == "edge":
                raw, used_voice = _tts_edge(clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style)
            elif name == "windows":
                raw, used_voice = _tts_windows(clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style)
            elif name == "custom":
                raw, used_voice = _tts_custom(
                    clean_text, lang, voice, timeout, speed=speed, pitch=pitch, style=style, custom_cmd=custom_cmd
                )
            else:
                raise VoiceIOError(f"Unknown TTS backend: {name}")

            wav_bytes = _fit_wav_under_cap(raw, preferred_rate=target_rate, apply_mastering=master)
            info = wav_info(wav_bytes)
            return {
                "ok": True,
                "backend": name,
                "voice": used_voice,
                "lang": _normalize_lang(lang),
                "format": "wav",
                "sample_rate": info["sample_rate"],
                "channels": info["channels"],
                "duration_ms": info["duration_ms"],
                "bytes": len(wav_bytes),
                "wav_bytes": wav_bytes,
                "wav_base64": base64.b64encode(wav_bytes).decode("ascii"),
            }
        except VoiceCapExceededError as exc:
            return {"ok": False, "backend": name, "error": "AUDIO_TOO_LARGE", "message": str(exc)}
        except (VoiceBackendUnavailableError, VoiceIOError, subprocess.TimeoutExpired, OSError) as exc:
            errors.append(f"{name}: {exc}")

    return {
        "ok": False,
        "error": "TTS_FAILED",
        "message": "; ".join(errors) if errors else "TTS synthesis failed",
    }


# ---------------------------------------------------------------------------
# STT backends
# ---------------------------------------------------------------------------


def _stt_openai(wav_bytes: bytes, lang: str, timeout: float) -> str:
    base_url, api_key, model = _openai_stt_config()
    if not api_key and not _is_loopback_url(base_url):
        raise VoiceBackendUnavailableError(
            "OpenAI STT requires OPENAI_API_KEY, GROQ_API_KEY, or OALGOMIND_STT_API_KEY env var"
        )
    fields = {"model": model}
    if lang:
        fields["language"] = _normalize_lang(lang)
    body, content_type = build_multipart_form(
        fields,
        [("file", "utterance.wav", "audio/wav", wav_bytes)],
    )
    headers = {"Content-Type": content_type, "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    url = f"{base_url}/audio/transcriptions"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240]
        raise VoiceIOError(f"OpenAI STT HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise VoiceIOError(f"OpenAI STT request failed: {exc}") from exc
    text_body = raw.decode("utf-8", errors="replace").strip()
    if not text_body:
        return ""
    try:
        parsed = json.loads(text_body)
        if isinstance(parsed, dict):
            return str(parsed.get("text", "")).strip()
    except json.JSONDecodeError:
        pass
    return text_body


def _stt_whisper_cli(wav_bytes: bytes, lang: str, timeout: float) -> str:
    bin_path = _find_whisper_cli()
    if not bin_path:
        raise VoiceBackendUnavailableError("whisper-cli / whisper binary not found on PATH (or WHISPER_CLI_BIN)")
    exe_name = Path(bin_path).name.lower()
    model = os.environ.get("WHISPER_MODEL", "").strip()
    with tempfile.TemporaryDirectory(prefix="oalgomind_wcli_") as tmp:
        wav_path = Path(tmp) / "input.wav"
        wav_path.write_bytes(wav_bytes)
        if "whisper-cli" in exe_name or "whisper-cpp" in exe_name:
            if not model or not Path(model).is_file():
                raise VoiceBackendUnavailableError("whisper-cli requires WHISPER_MODEL pointing to a ggml model file")
            cmd = [bin_path, "-m", model, "-f", str(wav_path), "-l", _normalize_lang(lang), "-nt", "-np"]
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", errors="replace").strip()
                raise VoiceIOError(f"whisper-cli failed (exit {proc.returncode}): {err}")
            return proc.stdout.decode("utf-8", errors="replace").strip()
        # Python openai-whisper CLI layout
        out_dir = Path(tmp) / "out"
        out_dir.mkdir(exist_ok=True)
        cmd = [
            bin_path,
            str(wav_path),
            "--language",
            _normalize_lang(lang),
            "--output_format",
            "txt",
            "--output_dir",
            str(out_dir),
            "--fp16",
            "False",
        ]
        if model:
            cmd.extend(["--model", model])
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"whisper failed (exit {proc.returncode}): {err}")
        txt_file = out_dir / "input.txt"
        if txt_file.is_file():
            return txt_file.read_text(encoding="utf-8", errors="replace").strip()
        return proc.stdout.decode("utf-8", errors="replace").strip()


def _stt_windows(wav_bytes: bytes, lang: str, timeout: float) -> str:
    ps = _find_powershell()
    if not ps:
        raise VoiceBackendUnavailableError("Windows SAPI STT is only available on Windows with PowerShell")
    lang_code = _normalize_lang(lang)
    preferred = list(_SAPI_LANG_TAGS.get(lang_code, (lang_code,)))
    with tempfile.TemporaryDirectory(prefix="oalgomind_wstt_") as tmp:
        wav_path = Path(tmp) / "input.wav"
        cfg_path = Path(tmp) / "cfg.json"
        wav_path.write_bytes(wav_bytes)
        cfg_path.write_text(
            json.dumps({"wavPath": str(wav_path), "preferredCultures": preferred}),
            encoding="utf-8",
        )
        script = (
            "$ErrorActionPreference = 'Stop'; "
            "Add-Type -AssemblyName System.Speech; "
            "$cfg = Get-Content -LiteralPath $env:OALGOMIND_STT_CFG -Raw -Encoding UTF8 | ConvertFrom-Json; "
            "$recs = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers(); "
            "if (-not $recs -or $recs.Count -eq 0) { Write-Error 'SAPI_LANG_PACK_MISSING'; exit 42 } "
            "$chosen = $null; "
            "foreach ($cult in $cfg.preferredCultures) { "
            "  $match = $recs | Where-Object { $_.Culture.Name -like ($cult + '*') } | Select-Object -First 1; "
            "  if ($match) { $chosen = $match; break } "
            "} "
            "if (-not $chosen) { Write-Error 'SAPI_LANG_PACK_MISSING'; exit 42 } "
            "$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($chosen); "
            "$engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
            "$engine.SetInputToWaveFile($cfg.wavPath); "
            "$parts = @(); "
            "while ($true) { "
            "  $r = $engine.Recognize(); "
            "  if ($null -eq $r) { break } "
            "  if ($r.Text) { $parts += $r.Text } "
            "} "
            "$engine.Dispose(); "
            "Write-Output ($parts -join ' ')"
        )
        env = os.environ.copy()
        env["OALGOMIND_STT_CFG"] = str(cfg_path)
        proc = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-EncodedCommand", _encode_ps_command(script)],
            capture_output=True,
            env=env,
            timeout=timeout,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            if proc.returncode == 42 or "SAPI_LANG_PACK_MISSING" in err:
                raise VoiceBackendUnavailableError(
                    f"Windows SAPI speech recognition language pack not installed for '{lang_code}'"
                )
            raise VoiceIOError(f"Windows SAPI STT failed (exit {proc.returncode}): {err}")
        return proc.stdout.decode("utf-8", errors="replace").strip()


def _stt_player2(wav_bytes: bytes, lang: str, timeout: float) -> str:
    base_url = (os.environ.get("PLAYER2_URL") or DEFAULT_PLAYER2_URL).rstrip("/")
    api_key = os.environ.get("PLAYER2_API_KEY", "").strip()
    body, content_type = build_multipart_form(
        {"language": _normalize_lang(lang)},
        [("file", "utterance.wav", "audio/wav", wav_bytes)],
    )
    headers = {
        "Content-Type": content_type,
        "Accept": "application/json",
        "player2-game-key": "oalgomind",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    url = f"{base_url}/v1/audio/transcriptions"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except Exception as exc:
        raise VoiceBackendUnavailableError(f"Player2 STT unreachable at {base_url}: {exc}") from exc
    text_body = raw.decode("utf-8", errors="replace").strip()
    try:
        parsed = json.loads(text_body)
        if isinstance(parsed, dict):
            return str(parsed.get("text", "")).strip()
    except json.JSONDecodeError:
        pass
    return text_body


def _stt_custom(
    wav_bytes: bytes,
    lang: str,
    timeout: float,
    custom_cmd: str | None = None,
) -> str:
    template = (custom_cmd or os.environ.get("OALGOMIND_STT_CMD") or "").strip()
    if not template:
        raise VoiceBackendUnavailableError("custom STT requires OALGOMIND_STT_CMD env var")
    with tempfile.TemporaryDirectory(prefix="oalgomind_cstt_") as tmp:
        wav_path = Path(tmp) / "input.wav"
        wav_path.write_bytes(wav_bytes)
        argv = _tokenize_template(template, {"input": str(wav_path), "lang": _normalize_lang(lang)})
        if not argv:
            raise VoiceIOError("OALGOMIND_STT_CMD expanded to an empty command")
        env = os.environ.copy()
        env["OALGOMIND_STT_INPUT"] = str(wav_path)
        env["OALGOMIND_STT_LANG"] = _normalize_lang(lang)
        proc = subprocess.run(argv, capture_output=True, env=env, timeout=timeout)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise VoiceIOError(f"custom STT failed (exit {proc.returncode}): {err}")
        return proc.stdout.decode("utf-8", errors="replace").strip()


def transcribe_audio(
    wav_bytes: bytes,
    *,
    backend: str = "auto",
    lang: str = "it",
    silence_rms: float = DEFAULT_SILENCE_RMS,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    custom_cmd: str | None = None,
) -> dict[str, Any]:
    """Transcribe a PCM16 WAV buffer (``<= 2 MiB``) using the chosen or auto-selected STT backend."""
    try:
        normalized = normalize_wav(wav_bytes, target_rate=DEFAULT_STT_SAMPLE_RATE, max_bytes=MAX_AUDIO_BYTES)
        info = wav_info(normalized)
    except VoiceCapExceededError as exc:
        return {"ok": False, "error": "AUDIO_TOO_LARGE", "message": str(exc)}
    except VoiceIOError as exc:
        return {"ok": False, "error": "INVALID_WAV", "message": str(exc)}

    if info["rms"] < silence_rms:
        return {
            "ok": True,
            "backend": "silence_gate",
            "text": "",
            "silent": True,
            "language": _normalize_lang(lang),
            "duration_ms": info["duration_ms"],
            "rms": info["rms"],
        }

    chosen = (backend or "auto").strip().lower()
    if chosen not in STT_BACKENDS:
        return {"ok": False, "error": "UNKNOWN_STT_BACKEND", "message": f"Unsupported STT backend: {chosen!r}"}

    if chosen == "auto":
        order: list[str] = []
        stt_url, stt_key, _ = _openai_stt_config()
        if stt_key or _is_loopback_url(stt_url):
            order.append("openai")
        if _find_whisper_cli():
            order.append("whisper_cli")
        if os.environ.get("OALGOMIND_STT_CMD", "").strip() or custom_cmd:
            order.append("custom")
        if os.name == "nt":
            order.append("windows")
        if not order:
            return {
                "ok": False,
                "error": "NO_STT_BACKEND",
                "message": "No STT backend available (set OPENAI_API_KEY / GROQ_API_KEY, install whisper-cli, or set OALGOMIND_STT_CMD).",
            }
    else:
        order = [chosen]

    errors: list[str] = []
    for name in order:
        try:
            if name == "openai":
                text = _stt_openai(normalized, lang, timeout)
            elif name == "whisper_cli":
                text = _stt_whisper_cli(normalized, lang, timeout)
            elif name == "windows":
                text = _stt_windows(normalized, lang, timeout)
            elif name == "player2":
                text = _stt_player2(normalized, lang, timeout)
            elif name == "custom":
                text = _stt_custom(normalized, lang, timeout, custom_cmd=custom_cmd)
            else:
                raise VoiceIOError(f"Unknown STT backend: {name}")
            return {
                "ok": True,
                "backend": name,
                "text": text,
                "silent": False,
                "language": _normalize_lang(lang),
                "duration_ms": info["duration_ms"],
                "rms": info["rms"],
            }
        except (VoiceBackendUnavailableError, VoiceIOError, subprocess.TimeoutExpired, OSError) as exc:
            errors.append(f"{name}: {exc}")

    return {
        "ok": False,
        "error": "STT_FAILED",
        "message": "; ".join(errors) if errors else "STT transcription failed",
        "duration_ms": info["duration_ms"],
        "rms": info["rms"],
    }


# ---------------------------------------------------------------------------
# Offline self-test
# ---------------------------------------------------------------------------


def run_self_test() -> int:
    """Verify WAV codec, cubic resampling, DSP mastering, sanitizer, splitter, safety caps & multipart offline."""
    checks: list[str] = []

    # 1. Mono sine WAV round-trip at 24 kHz HD default
    sine = generate_sine_wav(freq_hz=440.0, duration_s=0.25, sample_rate=DEFAULT_TTS_SAMPLE_RATE, amplitude=0.3)
    samples, rate, ch = decode_wav(sine)
    assert rate == 24000 and ch == 1 and len(samples) == 6000, (rate, ch, len(samples))
    info = wav_info(sine)
    assert info["duration_ms"] == 250 and info["rms"] > 5000.0, info
    checks.append("wav_mono_24k_roundtrip")

    # 2. Stereo -> mono downmix + extra chunk tolerance
    stereo_src = array("h")
    for s in samples[:2400]:
        stereo_src.append(s)
        stereo_src.append(s)
    stereo_wav = encode_wav(stereo_src, 24000, 2)
    junk = b"JUNK" + struct.pack("<I", 4) + b"TEST"
    pos_data = stereo_wav.find(b"data")
    riff_size = struct.unpack_from("<I", stereo_wav, 4)[0] + len(junk)
    chunked_wav = stereo_wav[:4] + struct.pack("<I", riff_size) + stereo_wav[8:pos_data] + junk + stereo_wav[pos_data:]
    mono_norm = normalize_wav(chunked_wav, target_rate=24000)
    m_samples, m_rate, m_ch = decode_wav(mono_norm)
    assert m_rate == 24000 and m_ch == 1 and len(m_samples) == 2400
    checks.append("stereo_downmix_and_chunk_walk")

    # 3. Cubic & linear resampling 24k -> 48k -> 24k and 24k -> 16k
    up48 = resample_cubic(samples, 24000, 48000)
    assert len(up48) == 12000
    down24 = resample_cubic(up48, 48000, 24000)
    assert len(down24) == 6000
    assert abs(compute_rms(down24) - compute_rms(samples)) < 250.0
    down16 = resample_linear(samples, 24000, 16000)
    assert len(down16) == 4000
    checks.append("cubic_and_linear_resampler")

    # 4. DSP mastering: DC-blocker, silence trimmer, -18 dBFS norm + tanh limiter, fade de-click
    dc_biased = array("h", (_clamp_i16(s * 0.2 + 4000.0) for s in samples))
    dc_clean = remove_dc_and_rumble(dc_biased, 24000)
    assert abs(sum(dc_clean[2000:]) / float(len(dc_clean) - 2000)) < 200.0
    padded = array("h", [0] * 4800) + samples + array("h", [0] * 4800)
    trimmed = trim_silence(padded, 24000, pad_ms=40)
    assert len(trimmed) < len(padded) and len(trimmed) >= len(samples)
    mastered = master_pcm(padded, 24000)
    assert mastered[0] == 0 and mastered[-1] == 0
    assert 2500.0 <= compute_rms(mastered) <= 5500.0
    checks.append("dsp_mastering_chain")

    # 5. Speech sanitizer & streaming sentence splitter
    dirty = "[AI] **Ciao!** Visita https://example.com ```py\nprint(1)\n``` {\"ok\": true} 😊 TPS 20.0, MSPT 4.5. Pronto!"
    sanitized = sanitize_for_speech(dirty)
    assert "[AI]" not in sanitized and "**" not in sanitized and "https://" not in sanitized and "print(1)" not in sanitized
    assert "Ciao!" in sanitized and "TPS 20.0" in sanitized and "Pronto!" in sanitized
    parts = split_into_sentences(sanitized, max_chars=220)
    assert len(parts) == 3, parts
    checks.append("speech_sanitizer_and_splitter")

    # 6. Silence gate & empty/corrupt handling
    silence = generate_silence_wav(0.2, 16000)
    assert is_silent(silence)
    assert not is_silent(sine)
    assert is_silent(b"not-a-wav")
    stt_sil = transcribe_audio(silence, backend="openai", lang="it")
    assert stt_sil["ok"] is True and stt_sil["silent"] is True and stt_sil["text"] == ""
    tts_empty = synthesize_speech("   ", backend="windows")
    assert tts_empty["ok"] is False and tts_empty["error"] == "EMPTY_TEXT"
    stt_bad = transcribe_audio(b"corrupt", backend="auto")
    assert stt_bad["ok"] is False and stt_bad["error"] == "INVALID_WAV"
    checks.append("silence_and_error_gates")

    # 7. Strict 2 MiB safety cap
    oversized = b"RIFF" + struct.pack("<I", MAX_AUDIO_BYTES + 100) + b"WAVE" + (b"\x00" * (MAX_AUDIO_BYTES + 1))
    cap_hit = False
    try:
        decode_wav(oversized)
    except VoiceCapExceededError:
        cap_hit = True
    assert cap_hit
    stt_big = transcribe_audio(oversized, backend="auto")
    assert stt_big["ok"] is False and stt_big["error"] == "AUDIO_TOO_LARGE"
    checks.append("max_audio_2mib_cap")

    # 8. Multipart form encoding & safe argv tokenization
    body, ctype = build_multipart_form({"model": "whisper-1", "language": "it"}, [("file", "a.wav", "audio/wav", b"1234")])
    assert ctype.startswith("multipart/form-data; boundary=")
    assert b'name="model"' in body and b"whisper-1" in body and b"1234" in body
    argv = _tokenize_template('mytool --text "{text}" --out "{output}"', {"text": "ciao & calc.exe", "output": "x.wav"})
    assert argv == ["mytool", "--text", "ciao & calc.exe", "--out", "x.wav"]
    checks.append("multipart_and_safe_argv")

    print(
        json.dumps(
            {
                "ok": True,
                "self_test": "PASS",
                "default_tts_sample_rate": DEFAULT_TTS_SAMPLE_RATE,
                "checks": checks,
                "max_audio_bytes": MAX_AUDIO_BYTES,
                "backends": list_backends(),
            },
            indent=2,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoMind stdlib HD WAV/TTS/STT voice IO utility.")
    parser.add_argument("--self-test", action="store_true", help="Run offline WAV/DSP/sanitizer/safety self-tests.")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("backends", help="List available TTS/STT backends.")

    p_tts = sub.add_parser("tts", help="Synthesize text to an HD mastered WAV file.")
    p_tts.add_argument("text")
    p_tts.add_argument("--output", required=True)
    p_tts.add_argument("--backend", choices=TTS_BACKENDS, default="auto")
    p_tts.add_argument("--lang", default="it")
    p_tts.add_argument("--voice", default=None)
    p_tts.add_argument("--speed", type=float, default=1.0)
    p_tts.add_argument("--pitch", type=float, default=0.0)
    p_tts.add_argument("--style", default=None)

    p_stt = sub.add_parser("stt", help="Transcribe a WAV file.")
    p_stt.add_argument("input")
    p_stt.add_argument("--backend", choices=STT_BACKENDS, default="auto")
    p_stt.add_argument("--lang", default="it")

    args = parser.parse_args(argv)
    if args.self_test:
        return run_self_test()
    if args.cmd == "backends":
        print(json.dumps(list_backends(), indent=2))
        return 0
    if args.cmd == "tts":
        res = synthesize_speech(
            args.text,
            backend=args.backend,
            lang=args.lang,
            voice=args.voice,
            speed=args.speed,
            pitch=args.pitch,
            style=args.style,
        )
        if not res.get("ok"):
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 1
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(res.pop("wav_bytes"))
        res.pop("wav_base64", None)
        res["output"] = str(out_path)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "stt":
        data = Path(args.input).read_bytes()
        res = transcribe_audio(data, backend=args.backend, lang=args.lang)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
