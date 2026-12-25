#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for RefinedStorage-Suite-26.4.jar.

Fixes a severe upstream Refined Storage bug where `AbstractDirectionalBlock.rotate(BlockState, Rotation)`
completely ignores the `Rotation` parameter and unconditionally advances the direction by one step:

  public BlockState rotate(BlockState state, Rotation rotation) {
      EnumProperty<T> property = this.getDirectionType().getProperty();
      T direction = state.getValue(property);
      return state.setValue(property, this.getDirectionType().rotate(direction));
  }

Impact:
  Vanilla `StructureTemplate.placeInWorld(...)` always invokes `BlockState.rotate(rotation)` even when
  `rotation == Rotation.NONE`. Consequently, every Refined Storage directional block placed via
  `StructureTemplate` / `/place template` / schematics / worldgen gets corrupted:
    - `DefaultDirectionType` (`importer`, `exporter`, `external_storage`, `constructor`, `destructor`,
      `autocrafter`, ...): `NORTH -> SOUTH`, `SOUTH -> WEST` (importers & external storages turn 180 deg
      away from the chest/barrel they face and disconnect from the network behind them).
    - `OrientedDirectionType` (`disk_drive`, `grid`, `crafting_grid`, `pattern_grid`, ...): `NORTH -> EAST`.
    - `CLOCKWISE_180` and `COUNTERCLOCKWISE_90` only advance 1 step instead of rotating accurately.

Fix:
  Patches `com/refinedmods/refinedstorage/common/support/AbstractDirectionalBlock.rotate(BlockState, Rotation)`:
    - Returns `state` unchanged when `rotation == null || rotation == Rotation.NONE`.
    - Keeps `directionType.rotate(direction)` for `Rotation.CLOCKWISE_90`, preserving exact existing
      Refined Storage wrench cycling behavior (`AbstractBaseBlock.getRotatedBlockState` passes `CLOCKWISE_90`).
    - For `Rotation.CLOCKWISE_180` and `Rotation.COUNTERCLOCKWISE_90`:
        - `Direction`: delegates to `rotation.rotate(Direction)` (keeps `UP`/`DOWN` unchanged).
        - `HorizontalDirection`: applies `directionType.rotate(...)` 2x (`180`) or 3x (`CCW_90`).
        - `OrientedDirection`: rotates within the 4-entry horizontal plane (`0..3`, `4..7`, `8..11`).
        - Any other custom enum: falls back to `directionType.rotate(direction)`.

OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW` frames +
`CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on nested JARs.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path("RefinedStorage-Suite-26.4.jar")
TARGET_CLASS = "com/refinedmods/refinedstorage/common/support/AbstractDirectionalBlock.class"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchRsDirRotate {
    static final String MARKER = "oalgo$rsRotateNoneFix264";
    static final String OWNER = "com/refinedmods/refinedstorage/common/support/AbstractDirectionalBlock";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String ROTATION = "net/minecraft/world/level/block/Rotation";
    static final String DIR_TYPE = "com/refinedmods/refinedstorage/common/support/direction/DirectionType";
    static final String ENUM_PROP = "net/minecraft/world/level/block/state/properties/EnumProperty";
    static final String PROP = "net/minecraft/world/level/block/state/properties/Property";
    static final String MC_DIR = "net/minecraft/core/Direction";
    static final String HORIZ_DIR = "com/refinedmods/refinedstorage/common/support/direction/HorizontalDirection";
    static final String ORIENT_DIR = "com/refinedmods/refinedstorage/common/support/direction/OrientedDirection";
    static final String ROTATE_DESC = "(L" + BLOCK_STATE + ";L" + ROTATION + ";)L" + BLOCK_STATE + ";";
    static final String HELPER_DESC = "(L" + DIR_TYPE + ";Ljava/lang/Enum;L" + ROTATION + ";)Ljava/lang/Enum;";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static byte[] verifyAndWrite(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : v.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static MethodNode buildHelper() {
        // private static Enum oalgo$rotateDir(DirectionType dt, Enum dir, Rotation rotation)
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$rotateDir", HELPER_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode lNotCw90 = new LabelNode();
        LabelNode lNotMcDir = new LabelNode();
        LabelNode lNotHoriz = new LabelNode();
        LabelNode lHorizCcw = new LabelNode();
        LabelNode lNotOrient = new LabelNode();
        LabelNode lStep3 = new LabelNode();
        LabelNode lHaveStep = new LabelNode();

        Object[] baseLocals = new Object[]{DIR_TYPE, "java/lang/Enum", ROTATION};

        // if (rotation == Rotation.CLOCKWISE_90) return dt.rotate(dir);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROTATION, "CLOCKWISE_90", "L" + ROTATION + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotCw90));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "rotate", "(Ljava/lang/Enum;)Ljava/lang/Enum;", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        // if (dir instanceof Direction) return rotation.rotate((Direction) dir);
        il.add(lNotCw90);
        il.add(new FrameNode(Opcodes.F_NEW, 3, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, MC_DIR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotMcDir));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, MC_DIR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROTATION, "rotate", "(L" + MC_DIR + ";)L" + MC_DIR + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        // if (dir instanceof HorizontalDirection) { Enum r = dt.rotate(dt.rotate(dir)); return rot == CLOCKWISE_180 ? r : dt.rotate(r); }
        il.add(lNotMcDir);
        il.add(new FrameNode(Opcodes.F_NEW, 3, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, HORIZ_DIR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotHoriz));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "rotate", "(Ljava/lang/Enum;)Ljava/lang/Enum;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "rotate", "(Ljava/lang/Enum;)Ljava/lang/Enum;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROTATION, "CLOCKWISE_180", "L" + ROTATION + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lHorizCcw));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lHorizCcw);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{DIR_TYPE, "java/lang/Enum", ROTATION, "java/lang/Enum"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "rotate", "(Ljava/lang/Enum;)Ljava/lang/Enum;", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        // if (dir instanceof OrientedDirection) {
        //     int ord = dir.ordinal(); int base = (ord / 4) * 4; int step = (rotation == CLOCKWISE_180) ? 2 : 3;
        //     return OrientedDirection.values()[base + ((ord - base + step) & 3)];
        // }
        il.add(lNotHoriz);
        il.add(new FrameNode(Opcodes.F_NEW, 3, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ORIENT_DIR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotOrient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Enum", "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // ord
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // base
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROTATION, "CLOCKWISE_180", "L" + ROTATION + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lStep3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveStep));
        il.add(lStep3);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{DIR_TYPE, "java/lang/Enum", ROTATION, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(lHaveStep);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{DIR_TYPE, "java/lang/Enum", ROTATION, Opcodes.INTEGER, Opcodes.INTEGER}, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // step
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ORIENT_DIR, "values", "()[L" + ORIENT_DIR + ";", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.ARETURN));

        // fallback for any unknown custom DirectionType: dt.rotate(dir)
        il.add(lNotOrient);
        il.add(new FrameNode(Opcodes.F_NEW, 3, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "rotate", "(Ljava/lang/Enum;)Ljava/lang/Enum;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildMarker() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        byte[] src = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);

        if (mode.equals("check")) {
            if (hasMarker(cn)) {
                System.out.println("PATCHED");
                System.exit(0);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }

        if (!mode.equals("apply")) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (hasMarker(cn)) {
            Files.write(Path.of(args[2]), src);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        // Verify original rotate(BlockState, Rotation) matches expected buggy shape before rewriting
        MethodNode rot = findMethod(cn, "rotate", ROTATE_DESC);
        boolean foundDtRotate = false;
        for (AbstractInsnNode n = rot.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(DIR_TYPE) && mi.name.equals("rotate")) {
                foundDtRotate = true;
                break;
            }
        }
        if (!foundDtRotate) {
            throw new IllegalStateException("Unexpected AbstractDirectionalBlock.rotate bytecode (missing DirectionType.rotate call)");
        }

        // Rebuild rotate(BlockState, Rotation) cleanly with explicit F_NEW frame
        rot.instructions.clear();
        rot.tryCatchBlocks.clear();
        rot.localVariables = null;

        InsnList il = rot.instructions;
        LabelNode lRetSame = new LabelNode();
        LabelNode lDoRotate = new LabelNode();

        // if (rotation == null || rotation == Rotation.NONE) return state;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetSame));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROTATION, "NONE", "L" + ROTATION + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDoRotate));
        il.add(lRetSame);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{OWNER, BLOCK_STATE, ROTATION}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));

        // DirectionType dt = this.getDirectionType();
        // EnumProperty prop = dt.getProperty();
        // Enum dir = (Enum) state.getValue(prop);
        // return (BlockState) state.setValue(prop, oalgo$rotateDir(dt, dir, rotation));
        il.add(lDoRotate);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{OWNER, BLOCK_STATE, ROTATION}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getDirectionType", "()L" + DIR_TYPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DIR_TYPE, "getProperty", "()L" + ENUM_PROP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROP + ";)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Enum"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$rotateDir", HELPER_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "setValue", "(L" + PROP + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_STATE));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(buildHelper());
        cn.methods.add(buildMarker());

        byte[] out = verifyAndWrite(cn);
        Files.write(Path.of(args[2]), out);
        System.out.println("APPLIED");
    }
}
"""


def _compile_patcher(td: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = find_asm_classpath()
    src = td / "PatchRsDirRotate.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr or r.stdout}")
    return java, f"{td}{';' if sys.platform == 'win32' else ':'}{cp}"


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="rs_rot_chk_") as td:
        td_p = Path(td)
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                print(f"ERROR: missing {TARGET_CLASS} in {jar_path.name}", file=sys.stderr)
                return 2
            cls_in = td_p / "in.class"
            cls_in.write_bytes(z.read(TARGET_CLASS))
        java, cp = _compile_patcher(td_p)
        r = subprocess.run([java, "-cp", cp, "PatchRsDirRotate", "check", str(cls_in)], capture_output=True, text=True)
        out = (r.stdout or "").strip()
        print(f"CHECK {jar_path.name}: {out or r.stderr.strip()}")
        return r.returncode


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="rs_rot_app_") as td:
        td_p = Path(td)
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                print(f"ERROR: missing {TARGET_CLASS} in {jar_path.name}", file=sys.stderr)
                return 2
            cls_in = td_p / "in.class"
            cls_in.write_bytes(z.read(TARGET_CLASS))
        cls_out = td_p / "out.class"
        java, cp = _compile_patcher(td_p)
        r = subprocess.run([java, "-cp", cp, "PatchRsDirRotate", "apply", str(cls_in), str(cls_out)], capture_output=True, text=True)
        if r.returncode != 0:
            print(f"ERROR: patcher failed:\n{r.stderr or r.stdout}", file=sys.stderr)
            return 1
        status = (r.stdout or "").strip()
        if status == "ALREADY_PATCHED":
            print(f"APPLY {jar_path.name}: already patched (sha256={sha256_file(jar_path)})")
            return 0
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: cls_out.read_bytes()})
        verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched 1 entry (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="rs_rot_st_") as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = check_jar(a) == 1
        assert apply_jar(a) == 0
        sha1 = sha256_file(a)
        assert check_jar(a) == 0
        assert apply_jar(a) == 0
        sha2 = sha256_file(a)
        idem = sha1 == sha2
        assert apply_jar(b) == 0
        det = sha1 == sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
            bad_jij = [
                i.filename for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
