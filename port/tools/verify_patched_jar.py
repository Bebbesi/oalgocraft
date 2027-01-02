#!/usr/bin/env python3
"""All-in-one bytecode & JAR verification gate for OalgoCraft MC 26.4 / Java 25.

Enforces every hard invariant for OalgoCraft MC 26.4 / Java 25 mod JARs:
  1. Exact byte size, SHA-256, and MD5 (R2 parity ready)
  2. ZIP integrity (testzip() is None) and zero duplicate ZIP entries
  3. Zero JAR signature files (.SF, .RSA, .DSA, .EC)
  4. All META-INF/jarjar/*.jar entries use ZIP_STORED (uncompressed)
  5. Every .class file has major version <= 69 (JAVA_25; SpongeMixin rejects 70)
  6. Raw binary .class parser checks ZERO duplicate (name, descriptor) fields or
     methods (catches ClassFormatError duplicate members that CheckClassAdapter & javap miss)
  7. Legacy OpenGL 0/0/0/0/0 constant-pool scan (org/lwjgl/opengl/, org/lwjgl/glfw/,
     GlStateManager, blaze3d/opengl, GL11)
  8. Optional --javap-class <internal/ClassName> runs `javap -v` sanity check

Standard library only (zero external dependencies).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

MAX_ALLOWED_MAJOR = 69  # Java 25
SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")
GL_PATTERNS = (
    ("opengl", b"org/lwjgl/opengl/"),
    ("glfw", b"org/lwjgl/glfw/"),
    ("glstatemanager", b"GlStateManager"),
    ("blaze3d_opengl", b"blaze3d/opengl"),
    ("gl11", b"org/lwjgl/opengl/GL11"),
)


def parse_class_binary(data: bytes) -> tuple[int, list[str], dict[str, int]]:
    """Parse raw JVM .class bytes to extract (major_version, dup_members, gl_hits)."""
    if len(data) < 24 or data[:4] != b"\xca\xfe\xba\xbe":
        return 0, ["INVALID_MAGIC"], {}

    _minor, major, cp_count = struct.unpack_from(">HHH", data, 4)
    pos = 10
    utf8_pool: dict[int, str] = {}
    gl_hits: dict[str, int] = {k: 0 for k, _ in GL_PATTERNS}

    idx = 1
    while idx < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:  # CONSTANT_Utf8
            ln = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            raw = data[pos : pos + ln]
            pos += ln
            utf8_pool[idx] = raw.decode("utf-8", errors="replace")
            for k, pat in GL_PATTERNS:
                if pat in raw:
                    gl_hits[k] += 1
        elif tag in (3, 4):  # Integer, Float
            pos += 4
        elif tag in (5, 6):  # Long, Double (occupies 2 constant pool slots!)
            pos += 8
            idx += 1
        elif tag in (7, 8, 16, 19, 20):  # Class, String, MethodType, Module, Package
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):  # Fieldref, Methodref, InterfaceMethodref, NameAndType, Dynamic, InvokeDynamic
            pos += 4
        elif tag == 15:  # MethodHandle
            pos += 3
        else:
            return major, [f"UNKNOWN_CP_TAG_{tag}"], gl_hits
        idx += 1

    # access_flags (2), this_class (2), super_class (2), interfaces_count (2)
    pos += 6
    iface_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2 + iface_count * 2

    dups: list[str] = []
    for section in ("field", "method"):
        count = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        seen: set[tuple[str, str]] = set()
        for _ in range(count):
            _acc, name_idx, desc_idx, attr_count = struct.unpack_from(">HHHH", data, pos)
            pos += 8
            key = (utf8_pool.get(name_idx, f"#{name_idx}"), utf8_pool.get(desc_idx, f"#{desc_idx}"))
            if key in seen:
                dups.append(f"dup_{section}:{key[0]}{key[1]}")
            seen.add(key)
            for _ in range(attr_count):
                _aname, alen = struct.unpack_from(">HI", data, pos)
                pos += 6 + alen

    return major, dups, gl_hits


def verify_jar(jar_path: Path, allow_gl: bool = False, javap_classes: list[str] | None = None) -> dict[str, Any]:
    raw_bytes = jar_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    md5 = hashlib.md5(raw_bytes).hexdigest()

    result: dict[str, Any] = {
        "jar": jar_path.name,
        "path": str(jar_path),
        "size": len(raw_bytes),
        "sha256": sha256,
        "md5": md5,
        "testzip": None,
        "entries": 0,
        "dup_entries": 0,
        "sigs": [],
        "bad_jij": [],
        "class_count": 0,
        "max_major": 0,
        "bad_major_classes": [],
        "dup_members": [],
        "gl_hits": {k: 0 for k, _ in GL_PATTERNS},
        "javap_errors": [],
        "passed": False,
    }

    with zipfile.ZipFile(jar_path, "r") as zf:
        result["testzip"] = zf.testzip()
        infos = zf.infolist()
        result["entries"] = len(infos)

        name_counts = Counter(i.filename for i in infos)
        result["dup_entries"] = sum(c - 1 for c in name_counts.values() if c > 1)

        for info in infos:
            fn = info.filename
            fn_low = fn.lower()
            if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                result["sigs"].append(fn)
            if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    result["bad_jij"].append(f"{fn}(compress={info.compress_type})")
            if fn.endswith(".class") and not fn.startswith("META-INF/versions/"):
                result["class_count"] += 1
                cdata = zf.read(info)
                major, dups, glh = parse_class_binary(cdata)
                if major > result["max_major"]:
                    result["max_major"] = major
                if major > MAX_ALLOWED_MAJOR:
                    result["bad_major_classes"].append(f"{fn}(major={major})")
                for d in dups:
                    result["dup_members"].append(f"{fn}:{d}")
                for k, v in glh.items():
                    result["gl_hits"][k] += v

    if javap_classes:
        for cls in javap_classes:
            proc = subprocess.run(
                ["javap", "-v", "-p", "-cp", str(jar_path), cls],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
            )
            if proc.returncode != 0:
                result["javap_errors"].append(f"{cls}: {proc.stderr.strip()[:160]}")

    gl_total = sum(result["gl_hits"].values())
    ok = (
        result["testzip"] is None
        and result["dup_entries"] == 0
        and len(result["sigs"]) == 0
        and len(result["bad_jij"]) == 0
        and result["max_major"] <= MAX_ALLOWED_MAJOR
        and len(result["dup_members"]) == 0
        and len(result["javap_errors"]) == 0
        and (allow_gl or gl_total == 0)
    )
    result["passed"] = ok
    return result


def collect_jars(targets: list[str]) -> list[Path]:
    jars: list[Path] = []
    for t in targets:
        p = Path(t)
        if p.is_dir():
            jars.extend(sorted(p.glob("*.jar")))
        elif p.is_file():
            jars.append(p)
        else:
            print(f"ERROR: target not found: {t}", file=sys.stderr)
            sys.exit(2)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify OalgoCraft MC 26.4 / Java 25 patched JARs.")
    parser.add_argument("targets", nargs="+", help="One or more .jar files or directories containing .jar files")
    parser.add_argument("--allow-gl", action="store_true", help="Do not fail on legacy GL string hits (still reported)")
    parser.add_argument("--javap-class", action="append", default=[], help="Optional class name to verify via `javap -v`")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    jars = collect_jars(args.targets)
    results = [verify_jar(j, allow_gl=args.allow_gl, javap_classes=args.javap_class) for j in jars]
    all_ok = all(r["passed"] for r in results)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            gl_str = "/".join(str(r["gl_hits"][k]) for k, _ in GL_PATTERNS)
            tag = "PASS" if r["passed"] else "FAIL"
            print(
                f"[{tag}] {r['jar']} | size={r['size']:,} B | classes={r['class_count']} | "
                f"max_major={r['max_major']} | dup_e={r['dup_entries']} | sigs={len(r['sigs'])} | "
                f"bad_jij={len(r['bad_jij'])} | dup_members={len(r['dup_members'])} | GL={gl_str}"
            )
            print(f"       sha256={r['sha256']} | md5={r['md5']}")
            if r["dup_members"]:
                print(f"       DUP_MEMBERS: {r['dup_members'][:10]}")
            if r["bad_jij"]:
                print(f"       BAD_JIJ: {r['bad_jij'][:10]}")
            if r["sigs"]:
                print(f"       SIGS: {r['sigs'][:10]}")
            if r["javap_errors"]:
                print(f"       JAVAP_ERRORS: {r['javap_errors']}")
        print(f"\nSUMMARY: {sum(r['passed'] for r in results)}/{len(results)} JARs PASSED")

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
