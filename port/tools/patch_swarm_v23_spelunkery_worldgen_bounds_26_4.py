#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Spelunkery worldgen far-chunk read/write safety (#3850).

Fixes live server ERROR/WARN spam (687x unsafe far-chunk reads/writes in
spelunkery:{large_lapis_vein,large_coal_vein,diamond_ore_lava,ore_aquifer*}):
- Emits com/ordana/spelunkery/worldgen/features/OalgoSpelunkerySafeWorldGen.class with:
  - safeSetBlock(WorldGenLevel, BlockPos, BlockState, int)Z
  - safeGetBlockState(WorldGenLevel, BlockPos)BlockState
  checking WorldGenRegion.isWithinWriteZone(pos) (or ensureCanWrite/hasChunk) before reading/writing.
- Rewrites every WorldGenLevel.setBlock and WorldGenLevel.getBlockState callsite across all
  com/ordana/spelunkery/worldgen/features/*.class classes to INVOKESTATIC OalgoSpelunkerySafeWorldGen
  (zero stackmap/frame changes in any feature class).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tool

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
FEATURE_PREFIX = "com/ordana/spelunkery/worldgen/features/"
HELPER_CLASS = FEATURE_PREFIX + "OalgoSpelunkerySafeWorldGen.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;
import org.objectweb.asm.tree.analysis.*;

public class PatchSpelunkeryBounds {
    private static final String HELPER_OWNER = "com/ordana/spelunkery/worldgen/features/OalgoSpelunkerySafeWorldGen";
    private static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    private static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";

    private static final String SET_DESC = "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z";
    private static final String SAFE_SET_DESC = "(L" + WGL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z";
    private static final String GET_DESC = "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
    private static final String SAFE_GET_DESC = "(L" + WGL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";

    private static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode mn : cn.methods) {
            try {
                new Analyzer<>(verifier).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER_OWNER;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // safeSetBlock(WorldGenLevel, BlockPos, BlockState, int)Z
        MethodNode mSet = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "safeSetBlock", SAFE_SET_DESC, null, null);
        LabelNode notWgrSet = new LabelNode();
        LabelNode doSet = new LabelNode();
        LabelNode retFalse = new LabelNode();
        InsnList is = mSet.instructions;
        is.add(new VarInsnNode(Opcodes.ALOAD, 0));
        is.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        is.add(new VarInsnNode(Opcodes.ALOAD, 1));
        is.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        is.add(new VarInsnNode(Opcodes.ALOAD, 0));
        is.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        is.add(new JumpInsnNode(Opcodes.IFEQ, notWgrSet));
        is.add(new VarInsnNode(Opcodes.ALOAD, 0));
        is.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        is.add(new VarInsnNode(Opcodes.ALOAD, 1));
        is.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BLOCK_POS + ";)Z", false));
        is.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        is.add(new JumpInsnNode(Opcodes.GOTO, doSet));
        is.add(notWgrSet);
        is.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        is.add(new VarInsnNode(Opcodes.ALOAD, 0));
        is.add(new VarInsnNode(Opcodes.ALOAD, 1));
        is.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "ensureCanWrite", "(L" + BLOCK_POS + ";)Z", true));
        is.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        is.add(doSet);
        is.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        is.add(new VarInsnNode(Opcodes.ALOAD, 0));
        is.add(new VarInsnNode(Opcodes.ALOAD, 1));
        is.add(new VarInsnNode(Opcodes.ALOAD, 2));
        is.add(new VarInsnNode(Opcodes.ILOAD, 3));
        is.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "setBlock", SET_DESC, true));
        is.add(new InsnNode(Opcodes.IRETURN));
        is.add(retFalse);
        is.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        is.add(new InsnNode(Opcodes.ICONST_0));
        is.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mSet);

        // safeGetBlockState(WorldGenLevel, BlockPos)BlockState
        MethodNode mGet = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "safeGetBlockState", SAFE_GET_DESC, null, null);
        LabelNode doGet = new LabelNode();
        LabelNode retAir = new LabelNode();
        InsnList ig = mGet.instructions;
        ig.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ig.add(new JumpInsnNode(Opcodes.IFNULL, retAir));
        ig.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ig.add(new JumpInsnNode(Opcodes.IFNULL, retAir));
        ig.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ig.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        ig.add(new JumpInsnNode(Opcodes.IFEQ, doGet));
        ig.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ig.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        ig.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ig.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BLOCK_POS + ";)Z", false));
        ig.add(new JumpInsnNode(Opcodes.IFEQ, retAir));
        ig.add(doGet);
        ig.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ig.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ig.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ig.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getBlockState", GET_DESC, true));
        ig.add(new InsnNode(Opcodes.ARETURN));
        ig.add(retAir);
        ig.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ig.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
        ig.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BLOCK_STATE + ";", false));
        ig.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mGet);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, "OalgoSpelunkerySafeWorldGen");
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Path inHelper = Paths.get(args[3]);
        Path outHelper = Paths.get(args[4]);

        byte[] expectedHelper = buildHelperClass();
        boolean helperOk = Files.isRegularFile(inHelper) && Arrays.equals(Files.readAllBytes(inHelper), expectedHelper);

        List<Path> files = new ArrayList<>();
        try (var stream = Files.list(inDir)) {
            stream.filter(p -> p.getFileName().toString().endsWith(".class")).sorted().forEach(files::add);
        }
        if (files.isEmpty()) {
            System.err.println("NO_SPELUNKERY_FEATURE_CLASSES");
            System.exit(2);
        }

        int unpatched = 0;
        int patched = 0;
        int modClasses = 0;

        for (Path p : files) {
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int local = 0;
            for (MethodNode mn : cn.methods) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && WGL.equals(mi.owner)
                                && "setBlock".equals(mi.name) && SET_DESC.equals(mi.desc)) {
                            unpatched++;
                            if (apply) {
                                mi.setOpcode(Opcodes.INVOKESTATIC);
                                mi.owner = HELPER_OWNER;
                                mi.name = "safeSetBlock";
                                mi.desc = SAFE_SET_DESC;
                                mi.itf = false;
                                local++;
                            }
                        } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && WGL.equals(mi.owner)
                                && "getBlockState".equals(mi.name) && GET_DESC.equals(mi.desc)) {
                            unpatched++;
                            if (apply) {
                                mi.setOpcode(Opcodes.INVOKESTATIC);
                                mi.owner = HELPER_OWNER;
                                mi.name = "safeGetBlockState";
                                mi.desc = SAFE_GET_DESC;
                                mi.itf = false;
                                local++;
                            }
                        } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && HELPER_OWNER.equals(mi.owner)) {
                            patched++;
                        }
                    }
                }
            }
            if (apply && local > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyClass(out, p.getFileName().toString());
                Files.write(outDir.resolve(p.getFileName()), out);
                modClasses++;
            }
        }

        if (!apply) {
            if (helperOk && unpatched == 0 && patched > 0) {
                System.out.println("ALREADY_PATCHED spelunkery features (sites=" + patched + ")");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH spelunkery features (unpatched=" + unpatched + ", patched=" + patched + ", helperOk=" + helperOk + ")");
            System.exit(1);
        }

        if (helperOk && unpatched == 0 && patched > 0) {
            System.out.println("NOOP_ALREADY_PATCHED spelunkery features (sites=" + patched + ")");
            System.exit(0);
        }
        Files.write(outHelper, expectedHelper);
        System.out.println("PATCHED spelunkery features (modifiedClasses=" + modClasses + ", sites=" + unpatched + ")");
    }
}
"""


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                    written.add(info.filename)
                else:
                    zout.writestr(info, zin.read(info.filename))
            for name in sorted(replacements):
                if name not in written:
                    ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def run_patch(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as z:
        names = z.namelist()
        feat_entries = sorted(
            n for n in names
            if n.startswith(FEATURE_PREFIX)
            and n.endswith(".class")
            and n != HELPER_CLASS
            and "/" not in n[len(FEATURE_PREFIX):]
        )
        if not feat_entries:
            print(f"ERROR: missing {FEATURE_PREFIX}*.class in {jar_path}", file=sys.stderr)
            return 2
        feat_bytes = {n: z.read(n) for n in feat_entries}
        helper_bytes = z.read(HELPER_CLASS) if HELPER_CLASS in names else None

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="spelunkery_bounds_") as td_str:
        td = Path(td_str)
        in_dir = td / "in"
        out_dir = td / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        for entry, data in feat_bytes.items():
            (in_dir / Path(entry).name).write_bytes(data)
        in_helper = td / "in_helper.class"
        out_helper = td / "out_helper.class"
        if helper_bytes is not None:
            in_helper.write_bytes(helper_bytes)

        src_file = td / "PatchSpelunkeryBounds.java"
        src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchSpelunkeryBounds", mode, str(in_dir), str(out_dir), str(in_helper), str(out_helper)],
            capture_output=True, text=True,
        )
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if apply and out_helper.is_file():
            replacements: dict[str, bytes] = {HELPER_CLASS: out_helper.read_bytes()}
            for p in out_dir.glob("*.class"):
                replacements[f"{FEATURE_PREFIX}{p.name}"] = p.read_bytes()
            rewrite_jar(jar_path, replacements)
            print(f"WROTE {len(replacements)} entries -> {jar_path}")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="spelunkery_selftest_") as td_str:
        td = Path(td_str)
        copy1 = td / "sp1.jar"
        copy2 = td / "sp2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        assert run_patch(copy1, apply=True) == 0
        h1 = sha256_file(copy1)
        assert run_patch(copy1, apply=False) == 0
        assert run_patch(copy1, apply=True) == 0
        idem = (h1 == sha256_file(copy1))

        assert run_patch(copy2, apply=True) == 0
        det = (h1 == sha256_file(copy2))

        neg_jar = td / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg = (run_patch(neg_jar, apply=False) == 2)

        with zipfile.ZipFile(copy1, "r") as z:
            zip_ok = (z.testzip() is None)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} ZIP_OK={zip_ok} SHA256={h1}")
        return 0 if (idem and det and neg and zip_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_patch(args.jar, apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
