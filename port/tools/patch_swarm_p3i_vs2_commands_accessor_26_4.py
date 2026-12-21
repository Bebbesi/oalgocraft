#!/usr/bin/env python3
"""p3i fix for Valkyrien Skies 2 unregistered ClientSuggestionProviderAccessor (MC 26.4).

Root cause (found by full 349-jar unregistered-referenced @Mixin sweep #473):
  1. MC 26.4 removed `net.minecraft.client.multiplayer.ClientSuggestionProvider`
     (replaced by `net.minecraft.client.multiplayer.ClientSuggestionContext`).
     `patch_swarm_p3g_vs2_eureka_hygiene_26_4.py` already removed the dead
     `feature.commands.ClientSuggestionProviderAccessor` entry from
     `valkyrienskies-common.mixins.json`.
  2. However, `org/valkyrienskies/mod/common/command/VSCommandsKt.getShipWorld`
     still contains `instanceof`, `checkcast`, and `invokeinterface getMinecraft()`
     bytecode references to the unregistered `@Mixin` interface
     `org/valkyrienskies/mod/mixin/feature/commands/ClientSuggestionProviderAccessor`,
     and the dead `@Mixin` `.class` file remains in `valkyrienskies-26.4-ported.jar`.
     Executing that branch triggers SpongePowered Mixin's `IllegalClassLoadError`
     (`ClientSuggestionProviderAccessor is in a mixin package and cannot be referenced
     directly`).

Fix (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly commutative with `p3f_vs2_dims_shutdown`,
`p3g_vs2_eureka_hygiene`, and `p3g_vs2_client_rejoin`):
  1. Rewrites `VSCommandsKt.getShipWorld(SharedSuggestionProvider)` so the client
     branch checks `instanceof net/minecraft/client/multiplayer/ClientSuggestionContext`
     and obtains `Minecraft` via `Minecraft.getInstance()` instead of casting to
     `ClientSuggestionProviderAccessor.getMinecraft()`.
  2. Removes the orphaned dead
     `org/valkyrienskies/mod/mixin/feature/commands/ClientSuggestionProviderAccessor.class`
     entry from the VS2 jar.

Usage:
  python -B port/tools/patch_swarm_p3i_vs2_commands_accessor_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3i_vs2_commands_accessor_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

VS_COMMANDS_KT = "org/valkyrienskies/mod/common/command/VSCommandsKt.class"
DEAD_ACCESSOR_CLASS = "org/valkyrienskies/mod/mixin/feature/commands/ClientSuggestionProviderAccessor.class"
DEAD_ACCESSOR_TOKEN = b"ClientSuggestionProviderAccessor"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchVs2CommandsAccessor {
    static final String DEAD_ACCESSOR =
            "org/valkyrienskies/mod/mixin/feature/commands/ClientSuggestionProviderAccessor";
    static final String CLIENT_SUGGESTION_CTX =
            "net/minecraft/client/multiplayer/ClientSuggestionContext";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String MC_RET_DESC = "()Lnet/minecraft/client/Minecraft;";
    static final String GET_SHIP_WORLD_NAME = "getShipWorld";
    static final String GET_SHIP_WORLD_DESC =
            "(Lnet/minecraft/commands/SharedSuggestionProvider;)Lorg/valkyrienskies/core/api/world/ShipWorld;";

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + check.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static int countDeadRefsInClass(ClassNode cn) {
        int refs = 0;
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && DEAD_ACCESSOR.equals(ti.desc)) {
                    refs++;
                } else if (n instanceof MethodInsnNode mi && DEAD_ACCESSOR.equals(mi.owner)) {
                    refs++;
                } else if (n instanceof FieldInsnNode fi && DEAD_ACCESSOR.equals(fi.owner)) {
                    refs++;
                }
            }
        }
        return refs;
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

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (GET_SHIP_WORLD_NAME.equals(m.name) && GET_SHIP_WORLD_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing expected VSCommandsKt.getShipWorld method");
        }

        int totalDead = countDeadRefsInClass(cn);
        if (totalDead == 0) {
            boolean hasClientCtx = false;
            int getInstanceCalls = 0;
            for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.INSTANCEOF
                        && CLIENT_SUGGESTION_CTX.equals(ti.desc)) {
                    hasClientCtx = true;
                } else if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && MINECRAFT.equals(mi.owner)
                        && "getInstance".equals(mi.name)
                        && MC_RET_DESC.equals(mi.desc)) {
                    getInstanceCalls++;
                }
            }
            if (!hasClientCtx || getInstanceCalls < 2) {
                throw new IllegalStateException(
                        "Unexpected VSCommandsKt.getShipWorld state: dead=0, hasClientCtx="
                                + hasClientCtx + ", getInstanceCalls=" + getInstanceCalls);
            }
            System.out.println("0");
            return;
        }

        List<TypeInsnNode> instanceofNodes = new ArrayList<>();
        List<AbstractInsnNode[]> getMcTriples = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && DEAD_ACCESSOR.equals(ti.desc)) {
                instanceofNodes.add(ti);
            } else if (n instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ALOAD
                    && vi.var == 0) {
                AbstractInsnNode n1 = vi.getNext();
                AbstractInsnNode n2 = (n1 != null) ? n1.getNext() : null;
                if (n1 instanceof TypeInsnNode cast
                        && cast.getOpcode() == Opcodes.CHECKCAST
                        && DEAD_ACCESSOR.equals(cast.desc)
                        && n2 instanceof MethodInsnNode invoke
                        && invoke.getOpcode() == Opcodes.INVOKEINTERFACE
                        && DEAD_ACCESSOR.equals(invoke.owner)
                        && "getMinecraft".equals(invoke.name)
                        && MC_RET_DESC.equals(invoke.desc)) {
                    getMcTriples.add(new AbstractInsnNode[] { vi, cast, invoke });
                }
            }
        }

        int matchedDead = instanceofNodes.size() + 2 * getMcTriples.size();
        if (instanceofNodes.size() != 1 || getMcTriples.size() != 2 || matchedDead != totalDead) {
            throw new IllegalStateException(
                    "Unexpected VSCommandsKt ClientSuggestionProviderAccessor shape: instanceof="
                            + instanceofNodes.size() + ", triples=" + getMcTriples.size()
                            + ", totalDead=" + totalDead);
        }

        if (!apply) {
            System.out.println("1");
            return;
        }

        instanceofNodes.get(0).desc = CLIENT_SUGGESTION_CTX;
        for (AbstractInsnNode[] triple : getMcTriples) {
            target.instructions.insertBefore(
                    triple[0],
                    new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", MC_RET_DESC, false));
            target.instructions.remove(triple[0]);
            target.instructions.remove(triple[1]);
            target.instructions.remove(triple[2]);
        }

        int remaining = countDeadRefsInClass(cn);
        if (remaining != 0) {
            throw new IllegalStateException("Residual ClientSuggestionProviderAccessor references: " + remaining);
        }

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
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars (core/tree/util/analysis) in {dirs}")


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
        for bin_dir in [
            root / "bin",
            *sorted(root.glob("jdk-25*/bin"), reverse=True),
            *sorted(root.glob("jdk-21*/bin"), reverse=True),
        ]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchVs2CommandsAccessor.java"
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
            return VS_COMMANDS_KT in set(z.namelist())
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

        cls_file = tmp / f"VSCommandsKt_{abs(hash(str(jar_path))) % 1000000}.class"
        cls_file.write_bytes(z.read(VS_COMMANDS_KT))
        mode = "apply" if apply else "check"
        res = subprocess.run(
            [java, "-cp", cp, "PatchVs2CommandsAccessor", mode, str(cls_file)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"PatchVs2CommandsAccessor failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
        if int(res.stdout.strip()) == 1:
            notes.append("rewrite_VSCommandsKt")
            if apply:
                patched_bytes = cls_file.read_bytes()
                if DEAD_ACCESSOR_TOKEN in patched_bytes:
                    raise RuntimeError(f"Post-patch {VS_COMMANDS_KT} still contains {DEAD_ACCESSOR_TOKEN!r}")
                replacements[VS_COMMANDS_KT] = patched_bytes

        if DEAD_ACCESSOR_CLASS in names:
            removals.add(DEAD_ACCESSOR_CLASS)
            notes.append("drop_ClientSuggestionProviderAccessor_class")

    if not notes:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3i_vs2cmd_", suffix=".jar", dir=str(jar_path.parent))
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
    ap.add_argument("targets", nargs="+", help="mods directory or Valkyrien Skies 2 jar path(s)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No Valkyrien Skies 2 jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3i_vs2cmd_") as td:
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
