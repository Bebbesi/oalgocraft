#!/usr/bin/env python3
"""Deterministic, idempotent, 100% lossless sounds.json audio streaming, preload cleanup,
same-namespace duplicate OGG deduplication, and dead zero-reference OGG removal patcher.

Why this exists (v1.0.72 baseline_jars audit — 141 JARs, 12,183 OGGs, ~8.50 GiB decoded PCM16):
  1. `oalgocraft-core`'s `SoundEngineAutoStreamMixin` (`AudioStreamPolicy`) only checks compressed
     OGG size >= 256 KiB. That misses hundreds of low-bitrate Vorbis tracks and 96/192 kHz ambient
     moods < 256 KiB compressed that decode to 1.0–5.4 MiB of permanent 16-bit OpenAL PCM inside
     `SoundBufferLibrary.cache` (~414–518 MiB PCM).
  2. Setting `"stream": true` directly in `assets/<ns>/sounds.json` works unconditionally across
     vanilla `SoundEngine.playWithoutEvent`, `requestPreload`, and any mod checking
     `Sound.shouldStream()` directly — with zero lossy re-encoding and zero `.class` edits.
  3. Strips `"preload": true` on entries that are streamed (vanilla cannot preload streamed sounds
     and Create `morepropulsion` + `JustDireThings` mark 16.5–34.0s loops `preload: true`).
  4. Repoints exact SHA-256 duplicate `.ogg` entries (>= 4 KiB) within the same `assets/<ns>/sounds.json`
     namespace to a single canonical sound name so `SoundBufferLibrary.cache` shares one OpenAL
     buffer instead of decoding identical audio multiple times under distinct Identifiers. (Keeps
     the duplicate `.ogg` files on disk so direct resource readers remain 100% intact.)
  5. Removes 2 pack-wide zero-reference dead OGGs (dynamically re-verified 0 refs inside the JAR):
       - `Aether-Suite-26.4.jar`: `assets/deep_aether/sounds/menu_mono.ogg` (1,203.4 KiB / 13.6 MiB PCM)
       - `AmbientSounds-Suite-26.4.jar`: `assets/ambientsounds/sounds/water/beach2.ogg` (781.3 KiB / 9.1 MiB PCM)

Safety invariants:
  - NEVER touches ARR `celestech-26.4.jar`.
  - Zero `.class`, `.png`, or `.mcmeta` modifications (100% commutative with bytecode & texture patchers).
  - Never touches `"type": "event"` entries or short SFX (`duration < 4.0s`, except unparsed files >= 256 KiB).
  - Preserves `ZIP_STORED` for all `META-INF/jarjar/*.jar` entries, strips `.SF/.RSA/.DSA/.EC` signatures,
    zero duplicate ZIP entries, deterministic timestamps on modified entries, atomic replace + `testzip()`.

CLI:
  py -3.14 port/tools/patch_s70_ogg_streaming_26_4.py --check <jar-or-dir>
  py -3.14 port/tools/patch_s70_ogg_streaming_26_4.py --apply <jar-or-dir> [--report <json>]
  py -3.14 port/tools/patch_s70_ogg_streaming_26_4.py --self-test <jar-or-dir>
Exit codes: 0 ok/patched/already_applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

EXCLUDED_JARS = frozenset({"celestech-26.4.jar"})  # ARR — never modify!
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

# Streaming thresholds (100% lossless sounds.json flag only)
STREAM_PCM_THRESHOLD_BYTES = 1_048_576  # 1.0 MiB decoded 16-bit PCM
STREAM_RAW_THRESHOLD_BYTES = 262_144    # 256 KiB compressed OGG
STREAM_MIN_DURATION_SEC = 4.0           # Keep ultra-short bursts buffered for instant playback
STREAM_LONG_DURATION_SEC = 10.0         # Always stream >= 10s clips even if ultra-low bitrate
DUP_OGG_MIN_BYTES = 4096

# Dead zero-reference OGGs (verified 0 refs across all 141 baseline JARs AND re-checked dynamically)
DEAD_OGG_CANDIDATES: dict[str, tuple[tuple[str, str], ...]] = {
    "Aether-Suite-26.4.jar": (
        ("assets/deep_aether/sounds/menu_mono.ogg", "menu_mono"),
    ),
    "AmbientSounds-Suite-26.4.jar": (
        ("assets/ambientsounds/sounds/water/beach2.ogg", "beach2"),
    ),
}


def parse_ogg_info(data: bytes) -> tuple[int, int, float]:
    """Return (channels, sample_rate, duration_s) from an Ogg Vorbis stream header + last granulepos."""
    if len(data) < 28 or data[:4] != b"OggS":
        return 0, 0, 0.0
    idx = data.find(b"\x01vorbis")
    if idx == -1 or idx + 16 > len(data):
        return 0, 0, 0.0
    channels = data[idx + 11]
    sample_rate = struct.unpack_from("<I", data, idx + 12)[0]
    max_granule = 0
    pos = len(data)
    while pos > 0:
        p = data.rfind(b"OggS", 0, pos)
        if p == -1:
            break
        if p + 14 <= len(data):
            gp = struct.unpack_from("<q", data, p + 6)[0]
            if gp > 0:
                max_granule = gp
                break
        pos = p
    duration = (max_granule / sample_rate) if (sample_rate > 0 and max_granule > 0) else 0.0
    return channels, sample_rate, duration


def should_stream_ogg(raw_len: int, channels: int, sample_rate: int, duration: float) -> tuple[bool, int]:
    """Return (should_stream, estimated_pcm16_bytes)."""
    if duration > 0.0 and sample_rate > 0 and channels > 0:
        est_pcm = int(duration * sample_rate * channels * 2)
        if duration < STREAM_MIN_DURATION_SEC:
            return False, est_pcm
        stream = (
            est_pcm >= STREAM_PCM_THRESHOLD_BYTES
            or raw_len >= STREAM_RAW_THRESHOLD_BYTES
            or duration >= STREAM_LONG_DURATION_SEC
        )
        return stream, est_pcm
    # Fallback when Vorbis granulepos could not be parsed
    est_pcm = raw_len * 10
    return raw_len >= STREAM_RAW_THRESHOLD_BYTES, est_pcm


def is_signature_entry(name: str) -> bool:
    low = name.lower()
    return low.startswith("meta-inf/") and low.endswith(SIG_SUFFIXES)


def atomic_replace(src: Path, dst: Path) -> None:
    os.replace(src, dst)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_dead_oggs(jar_name: str, zf: zipfile.ZipFile, names: set[str]) -> list[str]:
    candidates = DEAD_OGG_CANDIDATES.get(jar_name, ())
    dead: list[str] = []
    for rel_path, token in candidates:
        if rel_path not in names:
            continue
        token_b = token.encode("utf-8")
        token_s = token
        referenced = False
        for n in names:
            if n == rel_path or n.endswith((".ogg", ".png", ".jpg", ".jpeg", ".webp")):
                continue
            if n.endswith(".class"):
                if token_b in zf.read(n):
                    referenced = True
                    break
            elif n.endswith((".json", ".mcmeta", ".toml", ".txt", ".lang", ".xml", ".yml", ".yaml")):
                if token_s in zf.read(n).decode("utf-8", errors="replace"):
                    referenced = True
                    break
        if not referenced:
            dead.append(rel_path)
    return dead


def analyze_jar(jar_path: Path) -> tuple[dict[str, bytes], set[str], dict]:
    """Compute lossless replacements & removals for one JAR without modifying disk."""
    jar_name = jar_path.name
    stats = {
        "jar": jar_name,
        "skipped_arr": jar_name in EXCLUDED_JARS,
        "sounds_json_modified": 0,
        "stream_promoted_entries": 0,
        "stream_promoted_unique_oggs": 0,
        "stream_promoted_pcm_bytes": 0,
        "stream_promoted_lt256k_unique": 0,
        "stream_promoted_lt256k_pcm_bytes": 0,
        "preload_removed": 0,
        "dup_ogg_entries_repointed": 0,
        "dup_ogg_pcm_bytes_saved": 0,
        "dead_oggs_removed": [],
        "dead_ogg_raw_bytes": 0,
        "dead_ogg_pcm_bytes": 0,
    }
    if jar_name in EXCLUDED_JARS:
        return {}, set(), stats

    replacements: dict[str, bytes] = {}
    removals: set[str] = set()
    promoted_keys: set[str] = set()
    promoted_lt256k_keys: set[str] = set()

    with zipfile.ZipFile(jar_path, "r") as zf:
        names_list = zf.namelist()
        names = set(names_list)
        sounds_jsons = sorted(n for n in names if n.startswith("assets/") and n.endswith("/sounds.json"))
        dead_oggs = _find_dead_oggs(jar_name, zf, names)

        if not sounds_jsons and not dead_oggs:
            return {}, set(), stats

        # 1. Dead zero-reference OGG removals
        for dp in dead_oggs:
            raw = zf.read(dp)
            ch, sr, dur = parse_ogg_info(raw)
            pcm = int(dur * sr * ch * 2) if (dur > 0 and sr > 0 and ch > 0) else len(raw) * 10
            removals.add(dp)
            stats["dead_oggs_removed"].append(dp)
            stats["dead_ogg_raw_bytes"] += len(raw)
            stats["dead_ogg_pcm_bytes"] += pcm

        # 2. Index all OGGs in this JAR by exact path for fast lookup & same-namespace SHA-256 dedup
        ogg_info_cache: dict[str, tuple[int, int, int, float, int, str]] = {}
        # ns -> sha256 -> sorted list of rel_names (without .ogg)
        ns_ogg_hashes: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))

        if sounds_jsons:
            for n in sorted(names):
                if not (n.startswith("assets/") and "/sounds/" in n and n.lower().endswith(".ogg")):
                    continue
                if n in removals:
                    continue
                parts = n.split("/")
                if len(parts) < 4 or parts[2] != "sounds":
                    continue
                ns = parts[1]
                rel = "/".join(parts[3:])[:-4]
                raw = zf.read(n)
                ch, sr, dur = parse_ogg_info(raw)
                _, est_pcm = should_stream_ogg(len(raw), ch, sr, dur)
                sha = hashlib.sha256(raw).hexdigest() if len(raw) >= DUP_OGG_MIN_BYTES else ""
                ogg_info_cache[n] = (len(raw), ch, sr, dur, est_pcm, sha)
                if sha:
                    ns_ogg_hashes[ns][sha].append(rel)

        # Build same-namespace duplicate map: non_canonical_rel -> canonical_rel
        ns_dup_map: dict[str, dict[str, str]] = {}
        for ns, hmap in ns_ogg_hashes.items():
            dmap: dict[str, str] = {}
            for _sha, rels in hmap.items():
                if len(rels) > 1:
                    rels_sorted = sorted(rels)
                    canon = rels_sorted[0]
                    for dup in rels_sorted[1:]:
                        dmap[dup] = canon
            if dmap:
                ns_dup_map[ns] = dmap

        # 3. Inspect & transform each sounds.json
        for sj_path in sounds_jsons:
            sj_ns = sj_path.split("/")[1]
            raw_sj = zf.read(sj_path)
            try:
                sj = json.loads(raw_sj.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"Invalid JSON in {jar_name}::{sj_path}: {exc}") from exc
            if not isinstance(sj, dict):
                continue

            changed = False
            dmap = ns_dup_map.get(sj_ns, {})
            repointed_keys_seen: set[str] = set()

            for _evt, cfg in sj.items():
                if not isinstance(cfg, dict):
                    continue
                sounds = cfg.get("sounds")
                if not isinstance(sounds, list):
                    continue
                for idx, entry in enumerate(sounds):
                    if isinstance(entry, str):
                        orig_name = entry
                        is_stream = False
                        is_preload = False
                        entry_dict: dict | None = None
                    elif isinstance(entry, dict):
                        if entry.get("type", "file") == "event":
                            continue
                        orig_name = entry.get("name", "")
                        if not isinstance(orig_name, str) or not orig_name:
                            continue
                        is_stream = bool(entry.get("stream", False))
                        is_preload = bool(entry.get("preload", False))
                        entry_dict = entry
                    else:
                        continue

                    if ":" in orig_name:
                        ref_ns, ref_rel = orig_name.split(":", 1)
                    else:
                        ref_ns, ref_rel = sj_ns, orig_name

                    # (a) Same-namespace exact SHA-256 duplicate OGG repointing
                    new_name = orig_name
                    repointed_dup_pcm = 0
                    if ref_ns == sj_ns and ref_rel in dmap:
                        canon_rel = dmap[ref_rel]
                        new_name = f"{ref_ns}:{canon_rel}" if ":" in orig_name else canon_rel
                        if new_name != orig_name:
                            if entry_dict is None:
                                entry_dict = {"name": new_name}
                                sounds[idx] = entry_dict
                            else:
                                entry_dict["name"] = new_name
                            changed = True
                            stats["dup_ogg_entries_repointed"] += 1
                            dup_fp = f"assets/{ref_ns}/sounds/{ref_rel}.ogg"
                            ref_key = f"{ref_ns}:{ref_rel}"
                            if ref_key not in repointed_keys_seen and dup_fp in ogg_info_cache:
                                repointed_keys_seen.add(ref_key)
                                repointed_dup_pcm = ogg_info_cache[dup_fp][4]
                            ref_rel = canon_rel

                    # (b) Streaming promotion for large/long non-streamed OGGs
                    fp = f"assets/{ref_ns}/sounds/{ref_rel}.ogg"
                    if not is_stream and fp in ogg_info_cache:
                        raw_len, ch, sr, dur, est_pcm, _sha = ogg_info_cache[fp]
                        want_stream, _ = should_stream_ogg(raw_len, ch, sr, dur)
                        if want_stream:
                            if entry_dict is None:
                                entry_dict = {"name": new_name, "stream": True}
                                sounds[idx] = entry_dict
                            else:
                                entry_dict["stream"] = True
                            is_stream = True
                            changed = True
                            stats["stream_promoted_entries"] += 1
                            key = f"{ref_ns}:{ref_rel}"
                            if key not in promoted_keys:
                                promoted_keys.add(key)
                                stats["stream_promoted_unique_oggs"] += 1
                                stats["stream_promoted_pcm_bytes"] += est_pcm
                                if raw_len < STREAM_RAW_THRESHOLD_BYTES:
                                    promoted_lt256k_keys.add(key)
                                    stats["stream_promoted_lt256k_unique"] += 1
                                    stats["stream_promoted_lt256k_pcm_bytes"] += est_pcm
                    if repointed_dup_pcm and not is_stream:
                        stats["dup_ogg_pcm_bytes_saved"] += repointed_dup_pcm

                    # (c) Remove redundant/wasteful "preload": true on streamed sounds
                    if is_stream and is_preload and entry_dict is not None and "preload" in entry_dict:
                        del entry_dict["preload"]
                        changed = True
                        stats["preload_removed"] += 1

            if changed:
                out_txt = json.dumps(sj, indent=4, ensure_ascii=False) + "\n"
                replacements[sj_path] = out_txt.encode("utf-8")
                stats["sounds_json_modified"] += 1

    return replacements, removals, stats


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    tmp_path.unlink(missing_ok=True)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen or fn in removals or is_signature_entry(fn):
                    continue
                seen.add(fn)
                if fn in replacements:
                    data = replacements[fn]
                    dt = FIXED_ZIP_TIME
                    extra = b""
                else:
                    data = b"" if info.is_dir() else zin.read(fn)
                    dt = info.date_time
                    extra = info.extra
                fn_low = fn.lower()
                must_store = (
                    info.is_dir()
                    or info.compress_type == zipfile.ZIP_STORED
                    or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                )
                ctype = zipfile.ZIP_STORED if must_store else zipfile.ZIP_DEFLATED
                zi = zipfile.ZipInfo(fn, date_time=dt)
                zi.compress_type = ctype
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = extra
                if ctype == zipfile.ZIP_STORED:
                    zi.file_size = len(data)
                    zi.compress_size = len(data)
                    zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)

        # Verify integrity, unique entries, zero signatures, ZIP_STORED JiJ
        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"CORRUPT_ZIP in {jar_path.name}: {bad}")
            names = zv.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"DUPLICATE_ZIP_ENTRIES in {jar_path.name}")
            sigs = [n for n in names if is_signature_entry(n)]
            if sigs:
                raise RuntimeError(f"SIGNATURES_LEFT in {jar_path.name}: {sigs}")
            bad_jij = [
                zi.filename for zi in zv.infolist()
                if zi.filename.lower().startswith("meta-inf/jarjar/")
                and zi.filename.lower().endswith(".jar")
                and zi.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"COMPRESSED_JIJ in {jar_path.name}: {bad_jij}")

        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def iter_targets(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(p for p in target.iterdir() if p.is_file() and p.suffix.lower() == ".jar")
    raise FileNotFoundError(f"Target not found: {target}")


def run_mode(target: Path, mode: str, output_dir: Path | None, report_path: Path | None) -> int:
    jars = iter_targets(target)
    if not jars:
        print(f"ERROR: no JAR files found in {target}", file=sys.stderr)
        return 2

    pending_jars = 0
    applied_jars = 0
    all_stats: list[dict] = []

    for jar in jars:
        repl, rem, st = analyze_jar(jar)
        has_changes = bool(repl or rem)
        st["pending"] = has_changes
        if has_changes:
            pending_jars += 1
            if mode == "apply":
                dst = jar
                if output_dir is not None:
                    output_dir.mkdir(parents=True, exist_ok=True)
                    dst = output_dir / jar.name
                    shutil.copy2(jar, dst)
                before_sha = sha256_file(dst)
                rewrite_jar(dst, repl, rem)
                after_sha = sha256_file(dst)
                st["before_sha256"] = before_sha
                st["after_sha256"] = after_sha
                applied_jars += 1
                print(
                    f"PATCHED {jar.name}: sounds_json={st['sounds_json_modified']} "
                    f"stream+={st['stream_promoted_unique_oggs']}({st['stream_promoted_pcm_bytes']/1048576:.1f}MB PCM, "
                    f"lt256k={st['stream_promoted_lt256k_unique']}) "
                    f"preload-={st['preload_removed']} "
                    f"dup_repoint={st['dup_ogg_entries_repointed']} "
                    f"dead_rm={len(st['dead_oggs_removed'])} "
                    f"sha={after_sha[:12]}"
                )
            else:
                print(
                    f"PENDING {jar.name}: sounds_json={st['sounds_json_modified']} "
                    f"stream+={st['stream_promoted_unique_oggs']}({st['stream_promoted_pcm_bytes']/1048576:.1f}MB PCM, "
                    f"lt256k={st['stream_promoted_lt256k_unique']}) "
                    f"preload-={st['preload_removed']} "
                    f"dup_repoint={st['dup_ogg_entries_repointed']} "
                    f"dead_rm={len(st['dead_oggs_removed'])}"
                )
        all_stats.append(st)

    tot_stream_u = sum(s["stream_promoted_unique_oggs"] for s in all_stats)
    tot_stream_e = sum(s["stream_promoted_entries"] for s in all_stats)
    tot_stream_pcm = sum(s["stream_promoted_pcm_bytes"] for s in all_stats)
    tot_lt_u = sum(s["stream_promoted_lt256k_unique"] for s in all_stats)
    tot_lt_pcm = sum(s["stream_promoted_lt256k_pcm_bytes"] for s in all_stats)
    tot_preload = sum(s["preload_removed"] for s in all_stats)
    tot_dup_e = sum(s["dup_ogg_entries_repointed"] for s in all_stats)
    tot_dup_pcm = sum(s["dup_ogg_pcm_bytes_saved"] for s in all_stats)
    tot_dead_n = sum(len(s["dead_oggs_removed"]) for s in all_stats)
    tot_dead_raw = sum(s["dead_ogg_raw_bytes"] for s in all_stats)
    tot_dead_pcm = sum(s["dead_ogg_pcm_bytes"] for s in all_stats)

    summary = {
        "mode": mode,
        "jars_scanned": len(jars),
        "jars_pending": pending_jars,
        "jars_applied": applied_jars,
        "stream_promoted_unique_oggs": tot_stream_u,
        "stream_promoted_entries": tot_stream_e,
        "stream_promoted_pcm_mib": round(tot_stream_pcm / 1048576, 2),
        "stream_promoted_lt256k_unique": tot_lt_u,
        "stream_promoted_lt256k_pcm_mib": round(tot_lt_pcm / 1048576, 2),
        "preload_removed": tot_preload,
        "dup_ogg_entries_repointed": tot_dup_e,
        "dup_ogg_pcm_mib_saved": round(tot_dup_pcm / 1048576, 2),
        "dead_oggs_removed": tot_dead_n,
        "dead_ogg_raw_mib": round(tot_dead_raw / 1048576, 2),
        "dead_ogg_pcm_mib": round(tot_dead_pcm / 1048576, 2),
        "per_jar": [s for s in all_stats if s["pending"]],
    }
    print(
        f"SUMMARY mode={mode} scanned={len(jars)} pending={pending_jars} applied={applied_jars} "
        f"stream+={tot_stream_u} ({tot_stream_pcm/1048576:.2f} MiB PCM; lt256k={tot_lt_u}/{tot_lt_pcm/1048576:.2f} MiB) "
        f"preload-={tot_preload} dup_repoint={tot_dup_e} ({tot_dup_pcm/1048576:.2f} MiB PCM) "
        f"dead_rm={tot_dead_n} ({tot_dead_raw/1048576:.2f} MiB raw / {tot_dead_pcm/1048576:.2f} MiB PCM)"
    )

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    if mode == "check":
        return 0 if pending_jars == 0 else 1
    return 0


def run_self_test(target: Path) -> int:
    jars = iter_targets(target)
    tested = 0
    with tempfile.TemporaryDirectory(prefix="s70_ogg_st_") as td:
        tdir = Path(td)
        for src in jars:
            repl, rem, _ = analyze_jar(src)
            if not (repl or rem):
                continue
            tested += 1
            a = tdir / f"a_{src.name}"
            b = tdir / f"b_{src.name}"
            shutil.copy2(src, a)
            shutil.copy2(src, b)
            rc_pre = run_mode(a, "check", None, None)
            rc1 = run_mode(a, "apply", None, None)
            h1 = sha256_file(a)
            rc_chk = run_mode(a, "check", None, None)
            rc2 = run_mode(a, "apply", None, None)
            h2 = sha256_file(a)
            run_mode(b, "apply", None, None)
            hb = sha256_file(b)
            ok = (rc_pre == 1 and rc1 == 0 and rc_chk == 0 and rc2 == 0 and h1 == h2 and h1 == hb)
            if not ok:
                print(
                    f"SELF_TEST FAIL {src.name}: pre={rc_pre} rc1={rc1} chk={rc_chk} rc2={rc2} "
                    f"idem={h1==h2} det={h1==hb}",
                    file=sys.stderr,
                )
                return 1
            if tested >= 5:
                break
        # Negative test: ARR celestech must always be skipped cleanly
        neg = tdir / "celestech-26.4.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("assets/celestech/sounds.json", json.dumps({"x": {"sounds": ["a"]}}))
        repl_n, rem_n, st_n = analyze_jar(neg)
        assert not repl_n and not rem_n and st_n["skipped_arr"]
    print(f"SELF_TEST PASS tested={tested} arr_guard=True")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check; exit 0 if clean, 1 if pending")
    g.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch in place (or copy changed JARs to --output-dir)")
    g.add_argument("--self-test", metavar="JAR_OR_DIR", help="Run idempotency/determinism/ARR-guard self-test")
    ap.add_argument("--output-dir", type=Path, default=None, help="With --apply, write patched copies here instead of modifying input")
    ap.add_argument("--report", type=Path, default=None, help="Optional JSON summary report output path")
    args = ap.parse_args()

    try:
        if args.check:
            return run_mode(Path(args.check), "check", None, args.report)
        if args.apply:
            return run_mode(Path(args.apply), "apply", args.output_dir, args.report)
        return run_self_test(Path(args.self_test))
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
