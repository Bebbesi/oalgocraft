#!/usr/bin/env python3
"""p3g hygiene fix for Valkyrien Skies 2 and Eureka (MC 26.4).

Root causes (identified by static sweep #55 and server/client boot telemetry #48):
  1. Both `valkyrienskies-26.4-ported.jar` and `eureka-26.4-ported.jar` bundle
     the stale MC 26.2 `META-INF/jars/cloth-config-neoforge-26.2.155.jar` via
     JarJar (referencing removed `net/minecraft/client/renderer/RenderPipelines`
     in 12 classes -> `NoClassDefFoundError` + `JarSelector` WARN on boot),
     even though the 26.4 pack ships `cloth-config-neoforge-26.4.173.jar`.
  2. `valkyrienskies-common.mixins.json` lists `feature.commands.ClientSuggestionProviderAccessor`
     under `"client"`, targeting `net.minecraft.client.multiplayer.ClientSuggestionProvider`
     which was removed in MC 26.4 (causing a client-boot Mixin target error;
     `/vs` commands are already deferred in `patch_swarm_p3c_vs2_eureka_26_4.py`).
  3. `org/valkyrienskies/mod/forge/mixin/feature/shipyard_entities/MixinPersistentEntitySectionManager`
     re-declares `OfLevel` (`getLevel()` + `setLevel(Level)`) identically to
     `org/valkyrienskies/mod/mixin/feature/shipyard_entities/MixinPersistentEntitySectionManager`,
     triggering 2x `Method overwrite conflict for getLevel / setLevel` warnings
     on every server boot.

Fixes (idempotent, deterministic, content-matched, strictly commutative with
`patch_swarm_p3f_vs2_dims_shutdown_26_4.py`):
  1. Strips `META-INF/jars/cloth-config-neoforge-26.2.*.jar` and removes the
     matching `me.shedaniel.cloth:cloth-config-neoforge` entry from
     `META-INF/jarjar/metadata.json` in VS2 and Eureka.
  2. Removes `"feature.commands.ClientSuggestionProviderAccessor"` from
     `valkyrienskies-common.mixins.json`.
  3. Removes the duplicate `OfLevel` interface, `valkyrienskies$level`/`sectionStorage`
     fields, and `getLevel`/`setLevel` methods from VS2's forge
     `MixinPersistentEntitySectionManager.class` (verified with ASM
     `CheckClassAdapter` + `Analyzer<BasicVerifier>`), preserving
     `processUnloads_catchException`.

Usage:
  python -B port/tools/patch_swarm_p3g_vs2_eureka_hygiene_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3g_vs2_eureka_hygiene_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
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

VS_COMMON_MIXINS = "valkyrienskies-common.mixins.json"
DEAD_CLIENT_MIXIN = "feature.commands.ClientSuggestionProviderAccessor"
FORGE_PESM_CLASS = "org/valkyrienskies/mod/forge/mixin/feature/shipyard_entities/MixinPersistentEntitySectionManager.class"
JARJAR_META = "META-INF/jarjar/metadata.json"
STALE_CLOTH_RE = re.compile(r"^META-INF/jars/cloth-config-neoforge-26\.2\.[^/]+\.jar$")
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchVs2ForgePesm {
    static final String OF_LEVEL = "org/valkyrienskies/mod/mixinducks/world/OfLevel";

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

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            throw new IllegalArgumentException("Expected <check|apply> <classFile>");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        Path p = Path.of(args[1]);
        ClassNode cn = readClass(Files.readAllBytes(p));

        boolean hasOfLevel = cn.interfaces != null && cn.interfaces.contains(OF_LEVEL);
        boolean hasDupMethods = false;
        boolean hasProcessUnloads = false;
        for (MethodNode m : cn.methods) {
            if (("getLevel".equals(m.name) && "()Lnet/minecraft/world/level/Level;".equals(m.desc))
                    || ("setLevel".equals(m.name) && "(Lnet/minecraft/world/level/Level;)V".equals(m.desc))) {
                hasDupMethods = true;
            }
            if ("processUnloads_catchException".equals(m.name)) {
                hasProcessUnloads = true;
            }
        }
        if (!hasProcessUnloads) {
            throw new IllegalStateException("Unexpected MixinPersistentEntitySectionManager: missing processUnloads_catchException");
        }
        if (!hasOfLevel && !hasDupMethods) {
            System.out.println("0");
            return;
        }
        if (!apply) {
            System.out.println("1");
            return;
        }
        if (cn.interfaces != null) {
            cn.interfaces.remove(OF_LEVEL);
        }
        cn.methods.removeIf(m ->
                ("getLevel".equals(m.name) && "()Lnet/minecraft/world/level/Level;".equals(m.desc))
                || ("setLevel".equals(m.name) && "(Lnet/minecraft/world/level/Level;)V".equals(m.desc)));
        cn.fields.removeIf(f ->
                "valkyrienskies$level".equals(f.name) || "sectionStorage".equals(f.name));
        Files.write(p, writeAndVerify(cn));
        System.out.println("1");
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
    src = tmp / "PatchVs2ForgePesm.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def is_target_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            if VS_COMMON_MIXINS in names or FORGE_PESM_CLASS in names:
                return True
            if "META-INF/neoforge.mods.toml" in names:
                toml_txt = z.read("META-INF/neoforge.mods.toml").decode("utf-8", errors="ignore")
                if 'modId="vs_eureka"' in toml_txt or 'modId = "vs_eureka"' in toml_txt:
                    return True
                if 'modId="valkyrienskies"' in toml_txt or 'modId = "valkyrienskies"' in toml_txt:
                    return True
            return False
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
            if rc not in seen and is_target_jar(c):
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
    removals: set[str] = set()
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())

        # 1. Strip stale 26.2 cloth-config JiJ + metadata entry
        stale_jars = [n for n in names if STALE_CLOTH_RE.match(n)]
        if stale_jars:
            removals.update(stale_jars)
            notes.append(f"strip_jij={len(stale_jars)}")
        if JARJAR_META in names:
            meta = json.loads(z.read(JARJAR_META).decode("utf-8"))
            orig_jars = meta.get("jars", [])
            new_jars = [
                j for j in orig_jars
                if not (
                    isinstance(j, dict)
                    and STALE_CLOTH_RE.match(str(j.get("path", "")))
                )
            ]
            if len(new_jars) != len(orig_jars):
                meta["jars"] = new_jars
                replacements[JARJAR_META] = (json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                notes.append("jarjar_meta")

        # 2. Remove dead ClientSuggestionProviderAccessor from valkyrienskies-common.mixins.json
        if VS_COMMON_MIXINS in names:
            mdata = json.loads(z.read(VS_COMMON_MIXINS).decode("utf-8"))
            changed_m = False
            for section in ("client", "mixins"):
                arr = mdata.get(section)
                if isinstance(arr, list) and DEAD_CLIENT_MIXIN in arr:
                    mdata[section] = [x for x in arr if x != DEAD_CLIENT_MIXIN]
                    changed_m = True
            if changed_m:
                replacements[VS_COMMON_MIXINS] = (json.dumps(mdata, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                notes.append("drop_ClientSuggestionProviderAccessor")

        # 3. Remove duplicate OfLevel/getLevel/setLevel from forge MixinPersistentEntitySectionManager
        if FORGE_PESM_CLASS in names:
            cls_file = tmp / f"ForgePESM_{abs(hash(str(jar_path))) % 1000000}.class"
            cls_file.write_bytes(z.read(FORGE_PESM_CLASS))
            mode = "apply" if apply else "check"
            res = subprocess.run(
                [java, "-cp", cp, "PatchVs2ForgePesm", mode, str(cls_file)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(f"PatchVs2ForgePesm failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
            if int(res.stdout.strip()) == 1:
                notes.append("dedup_ForgeMixinPersistentEntitySectionManager")
                if apply:
                    replacements[FORGE_PESM_CLASS] = cls_file.read_bytes()

    if not notes:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_vs2_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in removals:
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
        print(f"PATCHED: {jar_path} ({', '.join(notes)})")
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
    ap.add_argument("targets", nargs="+", help="mods directory or VS2/Eureka jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No Valkyrien Skies 2 / Eureka jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3g_vs2_") as td:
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
