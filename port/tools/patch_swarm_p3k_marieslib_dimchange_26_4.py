#!/usr/bin/env python3
"""p3k fix for MarieLib P0 player-lockout on dimension-change login (MC 26.4).

Root cause (caught live on dedicated server, #533):
  When a player logs in inside a dimension whose login handler teleports them
  (e.g. `compactmachines:compact_world` -> Overworld via `PlayerEventHandler.onPlayerJoinedServer`),
  NeoForge fires `PlayerChangedDimensionEvent` BEFORE `marieslib`'s own
  `PlayerTrackingLifecycle.onPlayerJoin` listener runs.
  1. `PlayerTrackingLifecycle.onPlayerChangeDimension` retrieves `TrackingData`
     and triggers `trackingDeltaSyncer` (`NourishedSyncHandler.syncDietDelta`),
     omitting `data.setMemoryConfig(DiminishingReturnsSupport.resolveMemoryConfig())`
     (which `onPlayerJoin` and `onPlayerRespawn` both call).
  2. `TrackingData.config()` throws `IllegalStateException: [MarieLib]
     DiminishingReturnsConfig not injected. This indicates a missed injection site.`
     when `this.memoryConfig == null`, causing `PlayerList.placeNewPlayer` to abort
     and kick the player with `Invalid player data` (permanent login lockout!).

Fix (2-layer defense-in-depth, idempotent, deterministic, content-matched,
OW2 ASM 9.x + CheckClassAdapter + BasicVerifier, strictly commutative with
`patch_swarm_p3d_nourished_colors_26_4.py`, `patch_swarm_run8_jei_26_4.py`,
and `patch_swarm_run10_26_4.py`):
  1. `dev/marie/framework/handler/PlayerTrackingLifecycle.onPlayerChangeDimension`:
     injects `tracking.setMemoryConfig(DiminishingReturnsSupport.resolveMemoryConfig())`
     immediately after `tracking = TrackingAttachment.getData(player)` (matching
     `onPlayerJoin` and `onPlayerRespawn`).
  2. `dev/marie/framework/tracking/TrackingData.config()`:
     when `this.memoryConfig == null`, lazily resolves and caches
     `IMarieConfig.get().trackingMemoryConfig()` before falling through to the
     original `IllegalStateException` guard, so no missed injection site anywhere
     in `marieslib`/`nourished` can ever lock out a player.

Usage:
  python -B port/tools/patch_swarm_p3k_marieslib_dimchange_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3k_marieslib_dimchange_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

LIFECYCLE_CLASS = "dev/marie/framework/handler/PlayerTrackingLifecycle.class"
TRACKING_DATA_CLASS = "dev/marie/framework/tracking/TrackingData.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchMarieLibDimChange {
    static final String TRACKING_ATTACHMENT = "dev/marie/framework/tracking/TrackingAttachment";
    static final String TRACKING_DATA = "dev/marie/framework/tracking/TrackingData";
    static final String DR_SUPPORT = "dev/marie/framework/handler/DiminishingReturnsSupport";
    static final String DR_CONFIG = "dev/marie/framework/tracking/DiminishingReturnsConfig";
    static final String DR_CONFIG_DESC = "L" + DR_CONFIG + ";";
    static final String IMARIE_CONFIG = "dev/marie/framework/core/IMarieConfig";
    static final String DIM_CHANGE_DESC =
            "(Lnet/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerChangedDimensionEvent;)V";
    static final String GET_DATA_DESC =
            "(Lnet/minecraft/world/entity/player/Player;)Ldev/marie/framework/tracking/TrackingData;";
    static final String SET_MEM_CFG_DESC = "(" + DR_CONFIG_DESC + ")V";
    static final String RESOLVE_MEM_CFG_DESC = "()" + DR_CONFIG_DESC;
    static final String IMARIE_GET_DESC = "()L" + IMARIE_CONFIG + ";";
    static final String ERR_MSG =
            "[MarieLib] DiminishingReturnsConfig not injected. This indicates a missed injection site.";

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

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode)) {
            n = n.getNext();
        }
        return n;
    }

    static boolean patchLifecycle(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("onPlayerChangeDimension".equals(m.name) && DIM_CHANGE_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing PlayerTrackingLifecycle.onPlayerChangeDimension");
        }

        boolean alreadyHasSetMem = false;
        VarInsnNode trackingStore = null;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && TRACKING_DATA.equals(mi.owner)
                    && "setMemoryConfig".equals(mi.name)
                    && SET_MEM_CFG_DESC.equals(mi.desc)) {
                alreadyHasSetMem = true;
            }
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && TRACKING_ATTACHMENT.equals(mi.owner)
                    && "getData".equals(mi.name)
                    && GET_DATA_DESC.equals(mi.desc)) {
                AbstractInsnNode next = nextReal(mi.getNext());
                if (next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    trackingStore = vi;
                }
            }
        }
        if (trackingStore == null) {
            throw new IllegalStateException("Missing TrackingAttachment.getData -> astore in onPlayerChangeDimension");
        }
        if (alreadyHasSetMem) {
            return false;
        }
        if (!apply) {
            return true;
        }

        InsnList inject = new InsnList();
        inject.add(new VarInsnNode(Opcodes.ALOAD, trackingStore.var));
        inject.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, DR_SUPPORT, "resolveMemoryConfig", RESOLVE_MEM_CFG_DESC, false));
        inject.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, TRACKING_DATA, "setMemoryConfig", SET_MEM_CFG_DESC, false));
        target.instructions.insert(trackingStore, inject);

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    static boolean patchTrackingData(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("config".equals(m.name) && RESOLVE_MEM_CFG_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing TrackingData.config()");
        }

        boolean alreadyResolves = false;
        boolean hasErrMsg = false;
        JumpInsnNode firstIfNonNull = null;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && IMARIE_CONFIG.equals(mi.owner)
                    && "get".equals(mi.name)
                    && IMARIE_GET_DESC.equals(mi.desc)) {
                alreadyResolves = true;
            }
            if (n instanceof LdcInsnNode ldc && ERR_MSG.equals(ldc.cst)) {
                hasErrMsg = true;
            }
            if (firstIfNonNull == null
                    && n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && TRACKING_DATA.equals(fi.owner)
                    && "memoryConfig".equals(fi.name)
                    && DR_CONFIG_DESC.equals(fi.desc)) {
                AbstractInsnNode next = nextReal(fi.getNext());
                if (next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    firstIfNonNull = ji;
                }
            }
        }
        if (!hasErrMsg || firstIfNonNull == null) {
            throw new IllegalStateException(
                    "Unexpected TrackingData.config() shape: hasErrMsg=" + hasErrMsg
                            + ", hasIfNonNull=" + (firstIfNonNull != null));
        }
        if (alreadyResolves) {
            return false;
        }
        if (!apply) {
            return true;
        }

        // Reuse existing non-null return target (already carries F_SAME frame)
        LabelNode returnLabel = firstIfNonNull.label;
        InsnList inject = new InsnList();
        inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inject.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, IMARIE_CONFIG, "get", IMARIE_GET_DESC, true));
        inject.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, IMARIE_CONFIG, "trackingMemoryConfig", RESOLVE_MEM_CFG_DESC, true));
        inject.add(new FieldInsnNode(
                Opcodes.PUTFIELD, TRACKING_DATA, "memoryConfig", DR_CONFIG_DESC));
        inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inject.add(new FieldInsnNode(
                Opcodes.GETFIELD, TRACKING_DATA, "memoryConfig", DR_CONFIG_DESC));
        inject.add(new JumpInsnNode(Opcodes.IFNONNULL, returnLabel));
        target.instructions.insert(firstIfNonNull, inject);

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected <check|apply> <lifecycleClass> <trackingDataClass>");
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        boolean c1 = patchLifecycle(Path.of(args[1]), apply);
        boolean c2 = patchTrackingData(Path.of(args[2]), apply);
        System.out.println((c1 ? "1" : "0") + "," + (c2 ? "1" : "0"));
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
    src = tmp / "PatchMarieLibDimChange.java"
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
            return LIFECYCLE_CLASS in names and TRACKING_DATA_CLASS in names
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
    tag = abs(hash(str(jar_path))) % 1000000
    lc_file = tmp / f"PlayerTrackingLifecycle_{tag}.class"
    td_file = tmp / f"TrackingData_{tag}.class"
    with zipfile.ZipFile(jar_path, "r") as z:
        lc_file.write_bytes(z.read(LIFECYCLE_CLASS))
        td_file.write_bytes(z.read(TRACKING_DATA_CLASS))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchMarieLibDimChange", mode, str(lc_file), str(td_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"PatchMarieLibDimChange failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
    parts = res.stdout.strip().split(",")
    if len(parts) != 2 or any(x not in ("0", "1") for x in parts):
        raise RuntimeError(f"Unexpected ASM helper output: {res.stdout!r}")

    notes: list[str] = []
    replacements: dict[str, bytes] = {}
    if parts[0] == "1":
        notes.append("inject_onPlayerChangeDimension_setMemoryConfig")
        if apply:
            replacements[LIFECYCLE_CLASS] = lc_file.read_bytes()
    if parts[1] == "1":
        notes.append("lazy_resolve_TrackingData_config")
        if apply:
            replacements[TRACKING_DATA_CLASS] = td_file.read_bytes()

    if not notes:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3k_marieslib_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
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
    ap.add_argument("targets", nargs="+", help="mods directory or MarieLib jar path(s)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No MarieLib jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3k_marieslib_") as td:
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
