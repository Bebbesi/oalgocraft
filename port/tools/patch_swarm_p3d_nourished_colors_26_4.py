#!/usr/bin/env python3
"""p3d fix for marieslib-0.1.2-beta.3.jar (Nourished magenta #FF00FF UI).

Root cause:
  `dev.marie.framework.registry.MarieApiRegistries.onDatapackApplyBegin()`
  calls `ColorDefinitionRegistry.resetInternal()` (and
  `TrackerRegistry.resetInternal()`) on the 2nd+ datapack apply (e.g.
  /reload, switching/rejoining worlds, or repeated applies within a JVM
  session), while only snapshotting and restoring `codeProfiles`,
  `codeMilestones`, `codeTrackerMilestones`, `codeValueSynergies`, and
  `codeSourcePairSynergies`.

  With `ColorDefinitionRegistry` wiped and `config/nourished/colors.json`
  empty (`[]`), every `MarieColors.resolveColor(NourishedColors.*)` call
  falls back to `0xFFFF00FF` (`-65281`), turning the entire Nourished
  DietScreen (`J`) and HUD Editor (`J`x2) solid magenta (except icons
  and `Theme.DARK` banner elements).

Fix (idempotent, 1 class, OW2 ASM 9.x):
  In `MarieApiRegistries`:
    - Add private static `List` fields `oalgo$codeColorDefinitions` and
      `oalgo$codeTrackers`, initialized to `List.of()` in `<clinit>`.
    - On the first `onDatapackApplyBegin()` call (`!datapackApplyCompletedOnce`),
      snapshot `ColorDefinitionRegistry.getAll()` and `TrackerRegistry.getAll()`
      via `List.copyOf(...)` right before returning.
    - On subsequent `onDatapackApplyBegin()` calls, after resetting registries
      and restoring existing lists, restore both snapshots via
      `oalgo$restoreColorDefinitions()` and `oalgo$restoreTrackers()`.
    - In `resetForTests()`, also reset both snapshot fields to `List.of()`.

Usage:
  python -B port/tools/patch_swarm_p3d_nourished_colors_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3d_nourished_colors_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TARGET_JAR = "marieslib-0.1.2-beta.3.jar"
TARGET_CLASS = "dev/marie/framework/registry/MarieApiRegistries.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMarieApiRegistries {
    static final String OWNER = "dev/marie/framework/registry/MarieApiRegistries";
    static final String LIST = "java/util/List";
    static final String LIST_DESC = "L" + LIST + ";";
    static final String COLOR_REG = "dev/marie/framework/color/ColorDefinitionRegistry";
    static final String COLOR_DEF = "dev/marie/framework/color/ColorDefinition";
    static final String TRACKER_REG = "dev/marie/framework/tracking/tracker/registry/TrackerRegistry";
    static final String TRACKER_DEF = "dev/marie/framework/tracking/tracker/definition/TrackerDefinition";
    static final String F_COLORS = "oalgo$codeColorDefinitions";
    static final String F_TRACKERS = "oalgo$codeTrackers";
    static final String M_SNAPSHOT = "oalgo$snapshotExtra";
    static final String M_RESTORE = "oalgo$restoreExtra";

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("Expected <classFile>");
        }
        Path p = Path.of(args[0]);
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean hasFields = false;
        for (FieldNode f : cn.fields) {
            if (F_COLORS.equals(f.name)) {
                hasFields = true;
            }
        }
        boolean hasHelpers = false;
        for (MethodNode m : cn.methods) {
            if (M_SNAPSHOT.equals(m.name)) {
                hasHelpers = true;
            }
        }
        if (hasFields && hasHelpers) {
            System.out.println("0");
            return;
        }
        if (hasFields || hasHelpers) {
            throw new IllegalStateException("Partial patch state detected in " + cn.name);
        }

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_COLORS, LIST_DESC, null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_TRACKERS, LIST_DESC, null, null));

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        patchResetMethod(clinit);

        MethodNode resetTests = requireMethod(cn, "resetForTests", "()V");
        patchResetMethod(resetTests);

        MethodNode onBegin = requireMethod(cn, "onDatapackApplyBegin", "()V");
        patchOnDatapackApplyBegin(onBegin);

        cn.methods.add(buildSnapshotHelper());
        cn.methods.add(buildRestoreHelper());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println("1");
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void patchResetMethod(MethodNode m) {
        InsnNode ret = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = (InsnNode) n;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in " + m.name);
        }
        InsnList il = new InsnList();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()" + LIST_DESC, true));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, F_COLORS, LIST_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()" + LIST_DESC, true));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, F_TRACKERS, LIST_DESC));
        m.instructions.insertBefore(ret, il);
    }

    static void patchOnDatapackApplyBegin(MethodNode m) {
        // Expect exactly two RETURN instructions:
        //   1st: end of initial snapshot branch (!datapackApplyCompletedOnce)
        //   2nd: end of reset-and-restore branch (datapackApplyCompletedOnce)
        List<InsnNode> returns = new ArrayList<>();
        boolean sawColorReset = false;
        boolean sawTrackerReset = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (COLOR_REG.equals(mi.owner) && "resetInternal".equals(mi.name) && "()V".equals(mi.desc)) {
                    sawColorReset = true;
                }
                if (TRACKER_REG.equals(mi.owner) && "resetInternal".equals(mi.name) && "()V".equals(mi.desc)) {
                    sawTrackerReset = true;
                }
            }
            if (n.getOpcode() == Opcodes.RETURN) {
                returns.add((InsnNode) n);
            }
        }
        if (!sawColorReset || !sawTrackerReset || returns.size() != 2) {
            throw new IllegalStateException(
                    "Unexpected onDatapackApplyBegin shape: colorReset=" + sawColorReset
                            + " trackerReset=" + sawTrackerReset + " returns=" + returns.size());
        }
        m.instructions.insertBefore(
                returns.get(0),
                new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, M_SNAPSHOT, "()V", false));
        m.instructions.insertBefore(
                returns.get(1),
                new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, M_RESTORE, "()V", false));
    }

    static MethodNode buildSnapshotHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                M_SNAPSHOT, "()V", null, null);
        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLOR_REG, "getAll", "()" + LIST_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(Ljava/util/Collection;)" + LIST_DESC, true));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, F_COLORS, LIST_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRACKER_REG, "getAll", "()" + LIST_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(Ljava/util/Collection;)" + LIST_DESC, true));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, F_TRACKERS, LIST_DESC));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildRestoreHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                M_RESTORE, "()V", null, null);
        InsnList il = mn.instructions;

        // Loop 1: ColorDefinitionRegistry.register(...)
        LabelNode lColorHead = new LabelNode();
        LabelNode lColorEnd = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, F_COLORS, LIST_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(lColorHead);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {LIST, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lColorEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, COLOR_DEF));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLOR_REG, "register", "(L" + COLOR_DEF + ";)V", false));
        il.add(new IincInsnNode(1, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lColorHead));
        il.add(lColorEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {LIST, Opcodes.INTEGER}, 0, new Object[0]));

        // Loop 2: TrackerRegistry.register(...)
        LabelNode lTrackerHead = new LabelNode();
        LabelNode lTrackerEnd = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, F_TRACKERS, LIST_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(lTrackerHead);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {LIST, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTrackerEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TRACKER_DEF));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRACKER_REG, "register", "(L" + TRACKER_DEF + ";)V", false));
        il.add(new IincInsnNode(1, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lTrackerHead));
        il.add(lTrackerEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {LIST, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    key = prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
    needed = ("core", "tree", "util", "analysis")
    missing = [k for k in needed if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in needed)


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / "PatchMarieApiRegistries.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == TARGET_JAR:
            out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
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


def process_jar(jar_path: Path, cp: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            raise RuntimeError(f"{TARGET_CLASS} not found in {jar_path}")
        raw = z.read(TARGET_CLASS)

    cls_file = tmp / "MarieApiRegistries.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", cp, "PatchMarieApiRegistries", str(cls_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    changed = int(res.stdout.strip())
    if changed == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path}")
        return 1

    new_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3d_ml_", suffix=".jar", dir=str(jar_path.parent))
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
                data = new_bytes if info.filename == TARGET_CLASS else zin.read(info.filename)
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
        print(f"PATCHED: {jar_path} (MarieApiRegistries.class, {len(raw)} -> {len(new_bytes)} B)")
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
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3d_nourished_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
