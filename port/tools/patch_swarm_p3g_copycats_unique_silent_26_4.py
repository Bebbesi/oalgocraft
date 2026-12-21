#!/usr/bin/env python3
"""p3g fix for Copycats+ 84x `@Unique` public-method discard warnings (MC 26.4).

Root cause (observed in `2026-12-20-1.log.gz`, 59% of all server boot WARNs):
  Copycats+ declares `@Unique public` fallback methods (`rotate`, `mirror`,
  `useItemOn`, `useWithoutItem`, `onLoad`) across 7 mixin classes without
  `silent = true`. Whenever a target Copycat block/block-entity subclass already
  defines the method, SpongePowered Mixin discards the fallback (intended
  behavior) and logs 84 `Discarding @Unique public method ... because it already
  exists` warnings per boot.

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter):
  Sets `silent = true` on the `@Unique` annotation of those exact public
  fallback methods across the 7 Copycats mixin classes. Runtime behavior is 100%
  identical; all 84 redundant Mixin discard warnings are silenced. Strictly
  commutative with `patch_swarm_p3a_copycats_server_virtualworld_26_4.py` and
  `patch_swarm_p3f_fluid_tint_null_26_4.py` (completely disjoint classes).

Usage:
  python -B port/tools/patch_swarm_p3g_copycats_unique_silent_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3g_copycats_unique_silent_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_CLASSES = (
    "com/copycatsplus/copycats/mixin/copycat/step/CopycatStepBlockMixin.class",
    "com/copycatsplus/copycats/mixin/copycat/panel/CopycatPanelBlockMixin.class",
    "com/copycatsplus/copycats/mixin/foundation/copycat/CopycatBlockEntityMixin.class",
    "com/copycatsplus/copycats/neoforge/mixin/foundation/copycat/CopycatBlockMixin.class",
    "com/copycatsplus/copycats/neoforge/mixin/foundation/copycat/CopycatBlockEntityMixin.class",
    "com/copycatsplus/copycats/neoforge/mixin/foundation/copycat/multistate/MultiStateCopycatBlockMixin.class",
    "com/copycatsplus/copycats/neoforge/mixin/foundation/copycat/multistate/MultiStateCopycatBlockEntityMixin.class",
)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCopycatsUniqueSilent {
    static final String UNIQUE_DESC = "Lorg/spongepowered/asm/mixin/Unique;";
    static final Set<String> TARGET_METHODS = Set.of(
            "rotate", "mirror", "useItemOn", "useWithoutItem", "onLoad"
    );

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = readClass(out);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static boolean isSilentTrue(AnnotationNode an) {
        if (an.values == null) return false;
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if ("silent".equals(an.values.get(i)) && Boolean.TRUE.equals(an.values.get(i + 1))) {
                return true;
            }
        }
        return false;
    }

    static void setSilentTrue(AnnotationNode an) {
        if (an.values == null) {
            an.values = new ArrayList<>();
        }
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if ("silent".equals(an.values.get(i))) {
                an.values.set(i + 1, Boolean.TRUE);
                return;
            }
        }
        an.values.add("silent");
        an.values.add(Boolean.TRUE);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            throw new IllegalArgumentException("Expected <check|apply> <classFile>...");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        int changedMethods = 0;
        for (int i = 1; i < args.length; i++) {
            Path p = Path.of(args[i]);
            ClassNode cn = readClass(Files.readAllBytes(p));
            boolean clsChanged = false;
            for (MethodNode m : cn.methods) {
                if ((m.access & Opcodes.ACC_PUBLIC) == 0 || !TARGET_METHODS.contains(m.name)) {
                    continue;
                }
                if (m.visibleAnnotations == null) continue;
                for (AnnotationNode an : m.visibleAnnotations) {
                    if (UNIQUE_DESC.equals(an.desc) && !isSilentTrue(an)) {
                        changedMethods++;
                        clsChanged = true;
                        if (apply) {
                            setSilentTrue(an);
                        }
                    }
                }
            }
            if (apply && clsChanged) {
                Files.write(p, writeAndVerify(cn));
            }
        }
        System.out.println(changedMethods);
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs: list[str] = []
    if explicit:
        dirs.append(explicit)
    if os.environ.get("ASM_DIR"):
        dirs.append(os.environ["ASM_DIR"])
    dirs.extend(DEFAULT_ASM_DIRS)
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars: dict[str, Path] = {}
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        needed = ("core", "tree", "util", "analysis")
        if all(k in jars for k in needed):
            return os.pathsep.join(str(jars[k]) for k in needed)
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars in {dirs}")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("JAVAC") or shutil.which("javac")
    java = os.environ.get("JAVA") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    roots = [Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")]
    if os.environ.get("JAVA_HOME"):
        roots.insert(0, Path(os.environ["JAVA_HOME"]))
    for root in roots:
        if not root.is_dir():
            continue
        for bin_dir in [root / "bin", *sorted(root.glob("jdk-25*/bin"), reverse=True), *sorted(root.glob("jdk-21*/bin"), reverse=True)]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchCopycatsUniqueSilent.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def is_copycats_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return all(t in names for t in TARGET_CLASSES)
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc not in seen and is_copycats_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, java: str, cp: str, apply: bool, tmp: Path) -> int:
    sub = tmp / f"cc_{abs(hash(str(jar_path))) % 1000000}"
    sub.mkdir(parents=True, exist_ok=True)
    extracted: list[tuple[str, Path, bytes]] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        for entry in TARGET_CLASSES:
            raw = z.read(entry)
            outp = sub / entry.replace("/", "__")
            outp.write_bytes(raw)
            extracted.append((entry, outp, raw))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchCopycatsUniqueSilent", mode, *(str(p) for _, p, _ in extracted)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchCopycatsUniqueSilent failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
    changed_methods = int(res.stdout.strip())
    if changed_methods == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (unsilenced_unique_methods={changed_methods})")
        return 1

    replacements = {entry: p.read_bytes() for entry, p, raw in extracted if p.read_bytes() != raw}
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_cc_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} (classes={len(replacements)}, unique_methods_silenced={changed_methods})")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Copycats jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No Copycats+ jar found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3g_cc_") as td:
            java, cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
