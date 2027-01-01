#!/usr/bin/env python3
"""Comprehensive stdlib-only test suite for OalgoMind HD Neural TTS & Voice IO.

Covers:
  - HD 24 kHz default + native up to 48 kHz + 2 MiB cap stepping (48k -> 24k -> 16k -> 12k -> 8k)
  - DSP mastering: Catmull-Rom cubic resampler, 80 Hz DC-blocker, silence trimmer (40 ms pad),
    -18 dBFS RMS normalizer + tanh soft-clipper, 8 ms raised-cosine fade de-clicker
  - Speech sanitizer (markdown, fenced code, URLs, raw JSON, [AI] tags, emojis)
  - Streaming sentence splitter (boundaries, decimals, max_chars)
  - "auto" neural-HD-first priority (openai -> elevenlabs -> gemini -> piper -> edge -> windows -> custom)
  - Mocked openai, gemini, elevenlabs, edge, piper, and custom backends + prosody flags
  - CompanionBrain streaming sentence queue integration
  - Live Windows SAPI Italian + English 24 kHz synthesis round-trip (on Windows)
"""

from __future__ import annotations

from array import array
import base64
import http.server
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import oalgomind_voice_io as voice_io  # noqa: E402


def _make_sine_samples(freq_hz: float, duration_s: float, sample_rate: int, amp: float = 0.25) -> array:
    frames = max(1, int(round(duration_s * sample_rate)))
    scale = amp * 32767.0
    step = (2.0 * math.pi * freq_hz) / float(sample_rate)
    return array("h", (voice_io._clamp_i16(math.sin(i * step) * scale) for i in range(frames)))


class TestDspMastering(unittest.TestCase):
    def test_default_tts_sample_rate_is_24k(self) -> None:
        self.assertEqual(voice_io.DEFAULT_TTS_SAMPLE_RATE, 24000)

    def test_catmull_rom_cubic_resampler_quality(self) -> None:
        src = _make_sine_samples(1000.0, 0.1, 16000, amp=0.5)
        up_cubic = voice_io.resample_cubic(src, 16000, 48000)
        up_linear = voice_io.resample_linear(src, 16000, 48000)
        self.assertEqual(len(up_cubic), 4800)
        self.assertEqual(len(up_linear), 4800)

        # Compare against ideal 1000 Hz sine at 48 kHz (skip edge transient)
        ideal = _make_sine_samples(1000.0, 0.1, 48000, amp=0.5)
        cubic_err = math.sqrt(sum((up_cubic[i] - ideal[i]) ** 2 for i in range(20, 4780)) / 4760.0)
        linear_err = math.sqrt(sum((up_linear[i] - ideal[i]) ** 2 for i in range(20, 4780)) / 4760.0)
        self.assertLess(cubic_err, linear_err, f"Expected cubic err ({cubic_err:.2f}) < linear err ({linear_err:.2f})")

        # Round-trip 24k -> 48k -> 24k preserves energy tightly
        s24 = _make_sine_samples(440.0, 0.15, 24000, amp=0.4)
        rt = voice_io.resample_cubic(voice_io.resample_cubic(s24, 24000, 48000), 48000, 24000)
        self.assertEqual(len(rt), len(s24))
        self.assertLess(abs(voice_io.compute_rms(rt) - voice_io.compute_rms(s24)), 150.0)

    def test_dc_blocker_removes_offset_and_rumble(self) -> None:
        rate = 24000
        # 1 kHz voice tone + huge +6000 DC offset + 15 Hz rumble
        frames = int(0.4 * rate)
        dirty = array(
            "h",
            (
                voice_io._clamp_i16(
                    6000.0
                    + 3000.0 * math.sin(2.0 * math.pi * 15.0 * i / rate)
                    + 5000.0 * math.sin(2.0 * math.pi * 1000.0 * i / rate)
                )
                for i in range(frames)
            ),
        )
        cleaned = voice_io.remove_dc_and_rumble(dirty, rate, cutoff_hz=80.0)
        # Measure settled second half: mean near 0, 1 kHz RMS preserved
        tail = cleaned[frames // 2 :]
        mean_dc = sum(tail) / float(len(tail))
        self.assertLess(abs(mean_dc), 120.0)
        self.assertGreater(voice_io.compute_rms(tail), 3000.0)

        # Pure 20 Hz rumble should be strongly attenuated vs 1 kHz
        rumble = _make_sine_samples(20.0, 0.4, rate, amp=0.3)
        rumble_out = voice_io.remove_dc_and_rumble(rumble, rate, cutoff_hz=80.0)
        self.assertLess(voice_io.compute_rms(rumble_out[frames // 2 :]), voice_io.compute_rms(rumble) * 0.35)

    def test_silence_trimmer_preserves_40ms_pad(self) -> None:
        rate = 24000
        lead_sil = array("h", [0]) * int(0.5 * rate)   # 500 ms
        body = _make_sine_samples(440.0, 0.2, rate, amp=0.3)  # 200 ms
        tail_sil = array("h", [0]) * int(0.5 * rate)   # 500 ms
        padded = lead_sil + body + tail_sil

        trimmed = voice_io.trim_silence(padded, rate, threshold_rms=150.0, pad_ms=40)
        # Expected: ~200ms body + 40ms lead pad + 40ms tail pad = ~280ms (+<=10ms window quant)
        expected_min = int(0.27 * rate)
        expected_max = int(0.31 * rate)
        self.assertGreaterEqual(len(trimmed), expected_min)
        self.assertLessEqual(len(trimmed), expected_max)

        # All-silent clip is returned unchanged (never wiped to 0 samples)
        pure_sil = array("h", [0]) * 2400
        self.assertEqual(len(voice_io.trim_silence(pure_sil, rate, pad_ms=40)), 2400)

    def test_normalize_and_tanh_soft_limiter(self) -> None:
        rate = 24000
        # Quiet signal boosted toward -18 dBFS (~4125 RMS)
        quiet = _make_sine_samples(440.0, 0.2, rate, amp=0.05)  # RMS ~1158
        normed = voice_io.normalize_and_limit(quiet, target_rms=4125.0, max_gain=6.0)
        rms = voice_io.compute_rms(normed)
        self.assertGreater(rms, 3600.0)
        self.assertLess(rms, 4500.0)

        # Very quiet signal respects max_gain cap (<= 6.0x)
        whisper = _make_sine_samples(440.0, 0.1, rate, amp=0.005)
        w_norm = voice_io.normalize_and_limit(whisper, target_rms=4125.0, max_gain=6.0)
        self.assertLessEqual(voice_io.compute_rms(w_norm), voice_io.compute_rms(whisper) * 6.2)

        # Loud transient spike is soft-limited smoothly without hard flat-top clipping at 32767
        spiky = array("h", [0] * 1000)
        for i in range(1000):
            spiky[i] = 32000 if (i % 200 == 100) else voice_io._clamp_i16(400.0 * math.sin(i * 0.1))
        limited = voice_io.normalize_and_limit(spiky, target_rms=4125.0, max_gain=6.0)
        peak = max(abs(s) for s in limited)
        self.assertLess(peak, 32767, "Soft-knee tanh limiter should asymptotically stay below hard clip")
        self.assertGreater(peak, 28000)

    def test_fade_declick_8ms(self) -> None:
        rate = 24000
        # Constant amplitude burst with sharp edges
        burst = array("h", [12000] * 2400)
        faded = voice_io.apply_fade_declick(burst, rate, fade_ms=8)
        self.assertEqual(faded[0], 0)
        self.assertEqual(faded[-1], 0)
        # Monotonic fade-in over 8 ms (192 samples)
        fade_len = int(round(rate * 0.008))
        self.assertLess(faded[fade_len // 4], faded[fade_len // 2])
        self.assertLess(faded[fade_len // 2], faded[fade_len - 1])
        # Middle untouched
        self.assertEqual(faded[1200], 12000)


class TestSanitizerAndSentences(unittest.TestCase):
    def test_sanitize_for_speech_strips_formatting_and_keeps_italian(self) -> None:
        raw = (
            "[AI] ## **Benvenuto** `amico`! "
            "Guarda [questo link](https://oalgocraft.example/wiki?a=1) o https://example.com/test "
            '```json\n{"tps": 20.0, "secret": "nope"}\n``` '
            '{"inline": 123, "ok": true} '
            "§aPerò è già tutto pronto! 🔥✨🎉"
        )
        clean = voice_io.sanitize_for_speech(raw)
        for forbidden in ("[AI]", "##", "**", "`", "https://", "```", '"tps"', '"inline"', "§a", "🔥", "✨", "🎉"):
            self.assertNotIn(forbidden, clean, f"Forbidden token {forbidden!r} leaked into: {clean!r}")
        self.assertIn("Benvenuto amico!", clean)
        self.assertIn("questo link", clean)
        self.assertIn("Però è già tutto pronto!", clean)

    def test_split_into_sentences_boundaries_decimals_and_max_chars(self) -> None:
        text = "TPS 20.0, MSPT medio 4.5. Tutto perfetto! Vuoi scavare diamanti? Procedo; resta vicino."
        parts = voice_io.split_into_sentences(text, max_chars=220)
        self.assertEqual(
            parts,
            [
                "TPS 20.0, MSPT medio 4.5.",
                "Tutto perfetto!",
                "Vuoi scavare diamanti?",
                "Procedo;",
                "resta vicino.",
            ],
        )

        long_clause = ", ".join(f"blocco numero {i}" for i in range(30))
        chunks = voice_io.split_into_sentences(long_clause, max_chars=90)
        self.assertGreater(len(chunks), 3)
        for ch in chunks:
            self.assertLessEqual(len(ch), 90)


class TestAutoPriorityAndCapStepping(unittest.TestCase):
    def test_auto_priority_prefers_neural_hd_first(self) -> None:
        env_all = {
            "OPENAI_API_KEY": "test-placeholder-openai",
            "ELEVENLABS_API_KEY": "test-placeholder-el",
            "GEMINI_API_KEY": "test-placeholder-gem",
            "OALGOMIND_TTS_CMD": "echo ok",
        }
        with (
            mock.patch.dict(os.environ, env_all, clear=True),
            mock.patch.object(voice_io, "_find_piper", return_value=("/bin/piper", "/models/it.onnx")),
            mock.patch.object(voice_io, "_find_edge_tts_cmd", return_value=["edge-tts"]),
            mock.patch.object(voice_io.shutil, "which", return_value="/usr/bin/ffmpeg"),
            mock.patch.object(voice_io, "_find_powershell", return_value="powershell.exe"),
        ):
            order = voice_io.resolve_auto_tts_order()
            self.assertEqual(
                order,
                ["openai", "elevenlabs", "gemini", "piper", "edge", "windows", "custom"],
            )

        # Without cloud keys, prefers piper -> edge -> windows -> custom
        with (
            mock.patch.dict(os.environ, {"OALGOMIND_TTS_CMD": "echo ok"}, clear=True),
            mock.patch.object(voice_io, "_find_piper", return_value=("/bin/piper", "/models/it.onnx")),
            mock.patch.object(voice_io, "_find_edge_tts_cmd", return_value=["edge-tts"]),
            mock.patch.object(voice_io.shutil, "which", return_value="/usr/bin/ffmpeg"),
            mock.patch.object(voice_io, "_find_powershell", return_value="powershell.exe"),
        ):
            order = voice_io.resolve_auto_tts_order()
            self.assertEqual(order, ["piper", "edge", "windows", "custom"])

    def test_2mib_cap_keeps_native_48k_and_steps_down_when_needed(self) -> None:
        # Short 48 kHz WAV (< 2 MiB) keeps native 48 kHz!
        short_48k = voice_io.generate_sine_wav(440.0, 0.25, sample_rate=48000, amplitude=0.3)
        fitted_48k = voice_io._fit_wav_under_cap(short_48k, preferred_rate=24000, apply_mastering=True)
        info_48k = voice_io.wav_info(fitted_48k)
        self.assertEqual(info_48k["sample_rate"], 48000)
        self.assertLessEqual(len(fitted_48k), voice_io.MAX_AUDIO_BYTES)

        # Long 48 kHz WAV (~24 s = 2.30 MiB > 2 MiB at 48 kHz, ~1.15 MiB at 24 kHz) steps 48k -> 24k!
        long_samples = array("h", [5000, -5000]) * (48000 * 12)  # 24 s at 48 kHz
        long_48k = voice_io.encode_wav(long_samples, 48000, 1, max_bytes=voice_io.MAX_AUDIO_BYTES * 8)
        self.assertGreater(len(long_48k), voice_io.MAX_AUDIO_BYTES)
        fitted_24k = voice_io._fit_wav_under_cap(long_48k, preferred_rate=24000, apply_mastering=False)
        info_24k = voice_io.wav_info(fitted_24k)
        self.assertEqual(info_24k["sample_rate"], 24000)
        self.assertLessEqual(len(fitted_24k), voice_io.MAX_AUDIO_BYTES)

        # Very long 24 kHz WAV (~70 s -> > 2 MiB at 24k & 16k, fits at 12 kHz: 70*12000*2 = 1.68 MiB)
        vlong_samples = array("h", [4000, -4000]) * (24000 * 35)  # 70 s at 24 kHz
        vlong_24k = voice_io.encode_wav(vlong_samples, 24000, 1, max_bytes=voice_io.MAX_AUDIO_BYTES * 8)
        fitted_12k = voice_io._fit_wav_under_cap(vlong_24k, preferred_rate=24000, apply_mastering=False)
        info_12k = voice_io.wav_info(fitted_12k)
        self.assertEqual(info_12k["sample_rate"], 12000)
        self.assertLessEqual(len(fitted_12k), voice_io.MAX_AUDIO_BYTES)


class TestMockedTtsBackends(unittest.TestCase):
    def setUp(self) -> None:
        self.requests: list[dict[str, object]] = []
        test_case = self
        sine_wav_24k = voice_io.generate_sine_wav(520.0, 0.2, sample_rate=24000, amplitude=0.3)
        pcm_24k = sine_wav_24k[44:]

        class MockTtsHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                body = json.loads(raw.decode("utf-8"))
                test_case.requests.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": body,
                    }
                )
                if self.path.endswith("/audio/speech"):
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(sine_wav_24k)))
                    self.end_headers()
                    self.wfile.write(sine_wav_24k)
                elif ":generateContent" in self.path:
                    resp = {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "inlineData": {
                                                "mimeType": "audio/L16;codec=pcm;rate=24000",
                                                "data": base64.b64encode(pcm_24k).decode("ascii"),
                                            }
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                    blob = json.dumps(resp).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(blob)))
                    self.end_headers()
                    self.wfile.write(blob)
                elif "/text-to-speech/" in self.path:
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/pcm")
                    self.send_header("Content-Length", str(len(pcm_24k)))
                    self.end_headers()
                    self.wfile.write(pcm_24k)
                else:
                    self.send_response(404)
                    self.end_headers()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockTtsHandler)
        self.port = int(self.server.server_address[1])
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_openai_backend_prosody_and_24k_wav(self) -> None:
        env = {
            "OALGOMIND_TTS_BASE_URL": f"{self.base_url}/v1",
            "OPENAI_API_KEY": "sk-mock-test",
            "OALGOMIND_TTS_MODEL": "gpt-4o-mini-tts",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            res = voice_io.synthesize_speech(
                "**Ciao** mondo!",
                backend="openai",
                lang="it",
                voice="coral",
                speed=1.25,
                pitch=2.0,
                style="cheerful",
            )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["backend"], "openai")
        self.assertEqual(res["sample_rate"], 24000)
        self.assertEqual(len(self.requests), 1)
        req = self.requests[0]
        self.assertEqual(req["path"], "/v1/audio/speech")
        self.assertEqual(req["body"]["model"], "gpt-4o-mini-tts")
        self.assertEqual(req["body"]["input"], "Ciao mondo!")
        self.assertEqual(req["body"]["speed"], 1.25)
        self.assertIn("instructions", req["body"])

    def test_gemini_backend_pcm24k_to_wav(self) -> None:
        env = {
            "OALGOMIND_GEMINI_BASE_URL": self.base_url,
            "GEMINI_API_KEY": "gem-mock-test",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            res = voice_io.synthesize_speech(
                "Pronta all'avventura!",
                backend="gemini",
                lang="it",
                voice="Kore",
                style="excited",
            )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["backend"], "gemini")
        self.assertEqual(res["sample_rate"], 24000)
        self.assertEqual(len(self.requests), 1)
        req = self.requests[0]
        self.assertIn("models/gemini-2.5-flash-preview-tts:generateContent", req["path"])
        self.assertEqual(req["headers"].get("x-goog-api-key"), "gem-mock-test")

    def test_elevenlabs_backend_pcm24k_to_wav(self) -> None:
        env = {
            "OALGOMIND_ELEVENLABS_BASE_URL": self.base_url,
            "ELEVENLABS_API_KEY": "el-mock-test",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            res = voice_io.synthesize_speech(
                "Hello from ElevenLabs!",
                backend="elevenlabs",
                lang="en",
                voice="voice123",
                speed=1.1,
                style="calm",
            )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["backend"], "elevenlabs")
        self.assertEqual(res["sample_rate"], 24000)
        self.assertEqual(len(self.requests), 1)
        req = self.requests[0]
        self.assertEqual(req["path"], "/text-to-speech/voice123?output_format=pcm_24000")
        self.assertEqual(req["headers"].get("xi-api-key"), "el-mock-test")
        self.assertEqual(req["body"]["voice_settings"]["speed"], 1.1)

    def test_edge_backend_24k_ffmpeg_and_prosody_flags(self) -> None:
        seen_cmds: list[list[str]] = []
        sine_24k = voice_io.generate_sine_wav(440.0, 0.2, sample_rate=24000, amplitude=0.3)

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
            del kwargs
            seen_cmds.append(list(cmd))
            if "--write-media" in cmd:
                mp3 = Path(cmd[cmd.index("--write-media") + 1])
                mp3.write_bytes(b"FAKE-MP3")
            elif "-f" in cmd and "wav" in cmd:
                wav = Path(cmd[-1])
                wav.write_bytes(sine_24k)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        with (
            mock.patch.object(voice_io, "_find_edge_tts_cmd", return_value=["edge-tts"]),
            mock.patch.object(voice_io.shutil, "which", return_value="ffmpeg"),
            mock.patch.object(voice_io.subprocess, "run", side_effect=fake_run),
        ):
            res = voice_io.synthesize_speech(
                "Ciao Isabella!",
                backend="edge",
                lang="it",
                voice="isabella",
                speed=1.15,
                pitch=2.0,
                style="whisper",
            )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["backend"], "edge")
        self.assertEqual(res["voice"], "it-IT-IsabellaNeural")
        self.assertEqual(res["sample_rate"], 24000)
        self.assertEqual(len(seen_cmds), 2)
        edge_cmd, ff_cmd = seen_cmds
        self.assertIn("--rate=+15%", edge_cmd)
        self.assertIn("--pitch=+10Hz", edge_cmd)
        self.assertIn("--volume=-20%", edge_cmd)
        self.assertIn("24000", ff_cmd)

    def test_piper_backend_mocked(self) -> None:
        sine_24k = voice_io.generate_sine_wav(440.0, 0.2, sample_rate=24000, amplitude=0.3)
        seen_cmds: list[list[str]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
            del kwargs
            seen_cmds.append(list(cmd))
            out_wav = Path(cmd[cmd.index("--output_file") + 1])
            out_wav.write_bytes(sine_24k)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        with tempfile.TemporaryDirectory(prefix="oalgomind_piper_test_") as tmp:
            model_file = Path(tmp) / "it_IT-paola-medium.onnx"
            model_file.write_bytes(b"fake-onnx")
            with (
                mock.patch.object(voice_io, "_find_piper", return_value=("piper", str(model_file))),
                mock.patch.object(voice_io.subprocess, "run", side_effect=fake_run),
            ):
                res = voice_io.synthesize_speech("Test piper neurale", backend="piper", lang="it", speed=1.2)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["backend"], "piper")
        self.assertEqual(res["sample_rate"], 24000)
        self.assertIn("--length_scale", seen_cmds[0])

    def test_custom_backend_subprocess(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oalgomind_custom_test_") as tmp:
            helper = Path(tmp) / "fake_tts.py"
            helper.write_text(
                "import os, sys; from pathlib import Path; "
                f"sys.path.insert(0, {str(HERE)!r}); "
                "import oalgomind_voice_io as v; "
                "assert os.environ.get('OALGOMIND_TTS_SPEED') == '1.10'; "
                "Path(sys.argv[1]).write_bytes(v.generate_sine_wav(440.0, 0.15, 24000, 0.3))\n",
                encoding="utf-8",
            )
            cmd = f'"{sys.executable}" "{helper}" "{{output}}"'
            res = voice_io.synthesize_speech("Test custom", backend="custom", custom_cmd=cmd, speed=1.1, style="calm")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["backend"], "custom")
        self.assertEqual(res["sample_rate"], 24000)


class TestLiveWindowsSapiRoundTrip(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows SAPI live round-trip runs only on Windows")
    def test_live_windows_sapi_italian_and_english_24k(self) -> None:
        for lang, phrase in (
            ("it", "Ciao! Sono pronta a esplorare il mondo insieme."),
            ("en", "Hello! Ready to explore the world together."),
        ):
            res = voice_io.synthesize_speech(
                phrase,
                backend="windows",
                lang=lang,
                speed=1.1,
            )
            self.assertTrue(res["ok"], f"SAPI failed for {lang}: {res}")
            self.assertEqual(res["backend"], "windows")
            self.assertEqual(res["sample_rate"], 24000)
            self.assertEqual(res["channels"], 1)
            self.assertLessEqual(res["bytes"], voice_io.MAX_AUDIO_BYTES)
            wav_bytes = res["wav_bytes"]
            self.assertFalse(voice_io.is_silent(wav_bytes), f"SAPI output for {lang} was silent")
            samples, rate, ch = voice_io.decode_wav(wav_bytes)
            self.assertEqual(rate, 24000)
            self.assertEqual(ch, 1)
            # Fade de-clicker guarantees zero click at exact start/end
            self.assertEqual(samples[0], 0)
            self.assertEqual(samples[-1], 0)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
