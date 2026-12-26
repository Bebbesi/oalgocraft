#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for LetsDo-Suite-26.4.jar.

Fixes client-side IllegalArgumentException crash when a 1-block flower (e.g.,
`minecraft:poppy`) is placed into a Meadow Big Flower Pot:
  java.lang.IllegalArgumentException:
    Cannot set property EnumProperty{name=half, clazz=class ...DoubleBlockHalf, values=[upper, lower]}
    as it does not exist in Block{minecraft:poppy}
    at net.satisfy.meadow.client.renderer.block.storage.FlowerPotBigRenderer.render(FlowerPotBigRenderer.java:25)

Root cause:
  `FlowerPotBigBlock.canInsertStack` explicitly allows both `DoublePlantBlock`
  and any block in `BlockTags.FLOWERS`, but `FlowerPotBigRenderer.render`
  unconditionally invokes `state.setValue(DoublePlantBlock.HALF, DoubleBlockHalf.UPPER)`
  without checking `state.hasProperty(DoublePlantBlock.HALF)`.

Fix:
  Guards the upper-half `setValue`/`translate(0, 1, 0)`/`renderBlock` sequence in
  `FlowerPotBigRenderer.render` with `if (state.hasProperty(DoublePlantBlock.HALF))`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\LetsDo-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASS = "net/satisfy/meadow/client/renderer/block/storage/FlowerPotBigRenderer.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMeadowFlowerPotBig {
    private static final String OWNER =
            "net/satisfy/meadow/client/renderer/block/storage/FlowerPotBigRenderer";
    private static final String TARGET_METHOD = "render";
    private static final String TARGET_DESC =
            "(Lnet/satisfy/foundation/storage/StorageBlockEntity;"
                    + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                    + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                    + "Lnet/minecraft/core/NonNullList;)V";

    private static final String STORAGE_BE = "net/satisfy/foundation/storage/StorageBlockEntity";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String BLOCK_ITEM = "net/minecraft/world/item/BlockItem";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String DOUBLE_PLANT_BLOCK = "net/minecraft/world/level/block/DoublePlantBlock";
    private static final String DOUBLE_BLOCK_HALF = "net/minecraft/world/level/block/state/properties/DoubleBlockHalf";
    private static final String CLIENT_UTIL = "net/satisfy/foundation/render/ClientUtil";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchMeadowFlowerPotBig <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("ERROR: method not found: " + TARGET_METHOD + TARGET_DESC);
            System.exit(2);
        }

        boolean alreadyPatched = isPatched(target);
        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }

        byte[] outBytes;
        if (alreadyPatched) {
            outBytes = raw;
            System.out.println("ALREADY_PATCHED");
        } else {
            outBytes = patchClass(raw);
            verifyBytecode(outBytes);
            System.out.println("PATCHED_OK");
        }
        Files.write(outPath, outBytes);
    }

    private static boolean isPatched(MethodNode mn) {
        boolean sawHasPropertyBeforeSetValue = false;
        boolean sawSetValue = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && BLOCK_STATE.equals(m.owner)) {
                if ("hasProperty".equals(m.name)
                        && "(Lnet/minecraft/world/level/block/state/properties/Property;)Z".equals(m.desc)
                        && !sawSetValue) {
                    sawHasPropertyBeforeSetValue = true;
                } else if ("setValue".equals(m.name)
                        && "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;"
                                .equals(m.desc)) {
                    sawSetValue = true;
                }
            }
        }
        return sawHasPropertyBeforeSetValue && sawSetValue;
    }

    private static byte[] patchClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(0);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                final MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if (!TARGET_METHOD.equals(name) || !TARGET_DESC.equals(desc)) {
                    return outMv;
                }
                return new MethodVisitor(Opcodes.ASM9, null) {
                    @Override
                    public void visitCode() {
                        outMv.visitCode();
                        Label lRet = new Label();

                        // if (itemStacks.isEmpty()) return;
                        outMv.visitVarInsn(Opcodes.ALOAD, 4);
                        outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "isEmpty", "()Z", false);
                        outMv.visitJumpInsn(Opcodes.IFNE, lRet);

                        // ItemStack itemStack = itemStacks.get(0);
                        outMv.visitVarInsn(Opcodes.ALOAD, 4);
                        outMv.visitInsn(Opcodes.ICONST_0);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "get", "(I)Ljava/lang/Object;", false);
                        outMv.visitTypeInsn(Opcodes.CHECKCAST, ITEM_STACK);
                        outMv.visitVarInsn(Opcodes.ASTORE, 5);

                        // Item item = itemStack.getItem(); if (!(item instanceof BlockItem)) return;
                        outMv.visitVarInsn(Opcodes.ALOAD, 5);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                ITEM_STACK,
                                "getItem",
                                "()Lnet/minecraft/world/item/Item;",
                                false);
                        outMv.visitVarInsn(Opcodes.ASTORE, 6);
                        outMv.visitVarInsn(Opcodes.ALOAD, 6);
                        outMv.visitTypeInsn(Opcodes.INSTANCEOF, BLOCK_ITEM);
                        outMv.visitJumpInsn(Opcodes.IFEQ, lRet);

                        // BlockState state = ((BlockItem) item).getBlock().defaultBlockState();
                        outMv.visitVarInsn(Opcodes.ALOAD, 6);
                        outMv.visitTypeInsn(Opcodes.CHECKCAST, BLOCK_ITEM);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                BLOCK_ITEM,
                                "getBlock",
                                "()Lnet/minecraft/world/level/block/Block;",
                                false);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                BLOCK,
                                "defaultBlockState",
                                "()L" + BLOCK_STATE + ";",
                                false);
                        outMv.visitVarInsn(Opcodes.ASTORE, 7);

                        // matrices.translate(-0.5f, 0.4f, -0.5f);
                        outMv.visitVarInsn(Opcodes.ALOAD, 2);
                        outMv.visitLdcInsn(Float.valueOf(-0.5f));
                        outMv.visitLdcInsn(Float.valueOf(0.4f));
                        outMv.visitLdcInsn(Float.valueOf(-0.5f));
                        outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, POSE_STACK, "translate", "(FFF)V", false);

                        // ClientUtil.renderBlock(state, matrices, vertexConsumers, entity);
                        outMv.visitVarInsn(Opcodes.ALOAD, 7);
                        outMv.visitVarInsn(Opcodes.ALOAD, 2);
                        outMv.visitVarInsn(Opcodes.ALOAD, 3);
                        outMv.visitVarInsn(Opcodes.ALOAD, 1);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKESTATIC,
                                CLIENT_UTIL,
                                "renderBlock",
                                "(L" + BLOCK_STATE + ";L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR
                                        + ";Lnet/minecraft/world/level/block/entity/BlockEntity;)V",
                                false);

                        // if (!state.hasProperty(DoublePlantBlock.HALF)) return;
                        outMv.visitVarInsn(Opcodes.ALOAD, 7);
                        outMv.visitFieldInsn(
                                Opcodes.GETSTATIC,
                                DOUBLE_PLANT_BLOCK,
                                "HALF",
                                "Lnet/minecraft/world/level/block/state/properties/EnumProperty;");
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                BLOCK_STATE,
                                "hasProperty",
                                "(Lnet/minecraft/world/level/block/state/properties/Property;)Z",
                                false);
                        outMv.visitJumpInsn(Opcodes.IFEQ, lRet);

                        // state = state.setValue(DoublePlantBlock.HALF, DoubleBlockHalf.UPPER);
                        outMv.visitVarInsn(Opcodes.ALOAD, 7);
                        outMv.visitFieldInsn(
                                Opcodes.GETSTATIC,
                                DOUBLE_PLANT_BLOCK,
                                "HALF",
                                "Lnet/minecraft/world/level/block/state/properties/EnumProperty;");
                        outMv.visitFieldInsn(
                                Opcodes.GETSTATIC,
                                DOUBLE_BLOCK_HALF,
                                "UPPER",
                                "L" + DOUBLE_BLOCK_HALF + ";");
                        outMv.visitMethodInsn(
                                Opcodes.INVOKEVIRTUAL,
                                BLOCK_STATE,
                                "setValue",
                                "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;",
                                false);
                        outMv.visitTypeInsn(Opcodes.CHECKCAST, BLOCK_STATE);
                        outMv.visitVarInsn(Opcodes.ASTORE, 7);

                        // matrices.translate(0.0f, 1.0f, 0.0f);
                        outMv.visitVarInsn(Opcodes.ALOAD, 2);
                        outMv.visitInsn(Opcodes.FCONST_0);
                        outMv.visitInsn(Opcodes.FCONST_1);
                        outMv.visitInsn(Opcodes.FCONST_0);
                        outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, POSE_STACK, "translate", "(FFF)V", false);

                        // ClientUtil.renderBlock(state, matrices, vertexConsumers, entity);
                        outMv.visitVarInsn(Opcodes.ALOAD, 7);
                        outMv.visitVarInsn(Opcodes.ALOAD, 2);
                        outMv.visitVarInsn(Opcodes.ALOAD, 3);
                        outMv.visitVarInsn(Opcodes.ALOAD, 1);
                        outMv.visitMethodInsn(
                                Opcodes.INVOKESTATIC,
                                CLIENT_UTIL,
                                "renderBlock",
                                "(L" + BLOCK_STATE + ";L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR
                                        + ";Lnet/minecraft/world/level/block/entity/BlockEntity;)V",
                                false);

                        outMv.visitLabel(lRet);
                        outMv.visitFrame(
                                Opcodes.F_FULL,
                                5,
                                new Object[] { OWNER, STORAGE_BE, POSE_STACK, SUBMIT_COLLECTOR, NON_NULL_LIST },
                                0,
                                new Object[] {});
                        outMv.visitInsn(Opcodes.RETURN);
                        outMv.visitMaxs(4, 8);
                        outMv.visitEnd();
                    }
                };
            }
        };
        cr.accept(cv, ClassReader.EXPAND_FRAMES);
        return cw.toByteArray();
    }

    private static void verifyBytecode(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        boolean verifiedTarget = false;
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                if (!isPatched(mn)) {
                    throw new IllegalStateException("Post-patch check returned false");
                }
                verifiedTarget = true;
            }
        }
        if (!verifiedTarget) {
            throw new IllegalStateException("Target method missing after patch");
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: Path, asm_cp: str) -> Path:
    src = tmp / "PatchMeadowFlowerPotBig.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [str(javac), "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return tmp


def run_class_op(
    mode: str,
    class_bytes: bytes,
    tmp: Path,
    java: Path,
    asm_cp: str,
) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    if out_file.exists():
        out_file.unlink()
    in_file.write_bytes(class_bytes)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [str(java), "-cp", cp, "PatchMeadowFlowerPotBig", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    out_bytes = out_file.read_bytes() if out_file.exists() else b""
    return res.returncode, out_bytes, (res.stdout + res.stderr).strip()


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="meadow_pot_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        rc, _, msg = run_class_op("check", raw, tmp, java, asm_cp)
        print(f"{jar_path.name}: {msg}")
        return rc


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="meadow_pot_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_CLASS not in zin.namelist():
                print(f"MISSING_CLASS: {TARGET_CLASS} in {jar_path}", file=sys.stderr)
                return 2
            raw = zin.read(TARGET_CLASS)
            rc, patched_bytes, msg = run_class_op("apply", raw, tmp, java, asm_cp)
            if rc != 0:
                print(f"ERROR patching {jar_path.name}: {msg}", file=sys.stderr)
                return rc
            if msg == "ALREADY_PATCHED":
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0

            out_jar = tmp / jar_path.name
            with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                seen: set[str] = set()
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    new_info.compress_type = (
                        zipfile.ZIP_STORED if name.endswith("/") else zipfile.ZIP_DEFLATED
                    )
                    new_info.external_attr = info.external_attr
                    data = patched_bytes if name == TARGET_CLASS else zin.read(name)
                    zout.writestr(new_info, data)

        verify_zip_integrity(out_jar)
        atomic_replace(out_jar, jar_path)
        print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
        return 0


def self_test() -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="meadow_pot_selftest_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        synth_src = tmp / "MakeSynth.java"
        synth_src.write_text(
            r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.*;
public final class MakeSynth {
    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC,
                "net/satisfy/meadow/client/renderer/block/storage/FlowerPotBigRenderer",
                null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(
                Opcodes.ACC_PUBLIC,
                "render",
                "(Lnet/satisfy/foundation/storage/StorageBlockEntity;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/core/NonNullList;)V",
                null, null);
        mv.visitCode();
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/level/block/DoublePlantBlock",
                "HALF", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;");
        mv.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/level/block/state/properties/DoubleBlockHalf",
                "UPPER", "Lnet/minecraft/world/level/block/state/properties/DoubleBlockHalf;");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "setValue",
                "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;",
                false);
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(3, 5);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(Path.of(args[0]), cw.toByteArray());
    }
}
""",
            encoding="utf-8",
        )
        res = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(tmp), str(synth_src)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        synth_cls = tmp / "synth.class"
        cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
        res = subprocess.run([str(java), "-cp", cp, "MakeSynth", str(synth_cls)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

        jar1 = tmp / "test1.jar"
        jar2 = tmp / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(zipfile.ZipInfo(TARGET_CLASS, date_time=FIXED_ZIP_TIME), synth_cls.read_bytes())

        assert check_jar(jar1) == 1, "unpatched jar must fail check (rc=1)"
        assert apply_jar(jar1) == 0, "apply1 failed"
        h1 = sha256_file(jar1)
        assert check_jar(jar1) == 0, "patched jar must pass check (rc=0)"
        assert apply_jar(jar1) == 0, "idempotent apply failed"
        h1_idem = sha256_file(jar1)
        assert h1 == h1_idem, "not idempotent"
        assert apply_jar(jar2) == 0, "apply2 failed"
        h2 = sha256_file(jar2)
        assert h1 == h2, "not deterministic"
        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check:
        return check_jar(args.jar)
    return apply_jar(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
