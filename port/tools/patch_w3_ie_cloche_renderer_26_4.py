#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ImmersiveEngineering-Suite-26.4.jar.

Fixes a client crash when rendering an Immersive Engineering Garden Cloche
growing crop or double-crop recipes:
  java.lang.NullPointerException: Cannot invoke "org.joml.Matrix4fc.properties()"
      because "right" is null
  -> caught mid-submit without popping PoseStack
  -> java.lang.IllegalStateException: Pose stack not empty
      at LevelRenderer.checkPoseStack(LevelRenderer.java:1163)

Root cause:
  In Minecraft 26.4, `new Transformation((Matrix4fc) null)` stores `null` in
  `Transformation.matrix` instead of substituting an identity matrix.
  Immersive Engineering's `ClocheRenderFunctions$RenderFunctionCrop.getBlocks`
  (1 call site) and `ClocheRenderFunctions$RenderFunctionDoubleCrop.getBlocks`
  (2 call sites) still construct `new Transformation((Matrix4fc) null)`.
  When `ClocheRenderer.render(...)` pushes a pose and calls
  `PoseStack.mulPose(Transformation)`, JOML `Matrix4f.mul(null)` throws NPE
  before `PoseStack.popPose()` executes, leaving the `PoseStack` unbalanced
  and crashing the client at `LevelRenderer.checkPoseStack`.

Fix:
  1. `ClocheRenderFunctions$RenderFunctionCrop.getBlocks`:
     Replace `new Transformation((Matrix4fc) null)` (1 site) with
     `Transformation.IDENTITY`.
  2. `ClocheRenderFunctions$RenderFunctionDoubleCrop.getBlocks`:
     Replace `new Transformation((Matrix4fc) null)` (2 sites) with
     `Transformation.IDENTITY`.
  3. `ClocheRenderer`:
     - Add `private static void oalgo$mulPoseSafe(PoseStack, Transformation)`
       which skips `mulPose` when `transform == null || transform.getMatrix() == null`
       (defensive guard for third-party `ClocheRenderFunction` implementations),
       and route `ClocheRenderer.render`'s `PoseStack.mulPose(Transformation)` call
       through it.
     - Guard both `pushPose()`/`popPose()` scopes in `ClocheRenderer.render` with
       `try/finally`-equivalent `Throwable` handlers that restore `PoseStack`
       depth and immediately rethrow the original exception (no swallowing).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, explicit `F_NEW` frames,
`ClassWriter.COMPUTE_MAXS` — never `COMPUTE_FRAMES` — plus `CheckClassAdapter`
and `BasicVerifier`).

Usage:
  python port/tools/patch_w3_ie_cloche_renderer_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_ie_cloche_renderer_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_ie_cloche_renderer_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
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
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "ImmersiveEngineering-Suite-26.4.jar"
TARGETS = (
    "blusunrize/immersiveengineering/client/utils/ClocheRenderFunctions$RenderFunctionCrop.class",
    "blusunrize/immersiveengineering/client/utils/ClocheRenderFunctions$RenderFunctionDoubleCrop.class",
    "blusunrize/immersiveengineering/client/render/tile/ClocheRenderer.class",
)

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchIeClocheRenderer {
    static final String CROP_FN = "blusunrize/immersiveengineering/client/utils/ClocheRenderFunctions$RenderFunctionCrop";
    static final String DOUBLE_CROP_FN = "blusunrize/immersiveengineering/client/utils/ClocheRenderFunctions$RenderFunctionDoubleCrop";
    static final String CLOCHE_RENDERER = "blusunrize/immersiveengineering/client/render/tile/ClocheRenderer";
    static final String TRANSFORMATION = "com/mojang/math/Transformation";
    static final String TRANSFORMATION_DESC = "Lcom/mojang/math/Transformation;";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String RENDER_DESC =
        "(Lblusunrize/immersiveengineering/common/blocks/metal/ClocheBlockEntity;"
        + "FLcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeCollector;II)V";
    static final String GET_BLOCKS_DESC =
        "(Lnet/minecraft/world/item/ItemStack;F)Ljava/util/Collection;";
    static final String SAFE_MUL_NAME = "oalgo$mulPoseSafe";
    static final String SAFE_MUL_DESC = "(L" + POSE_STACK + ";" + TRANSFORMATION_DESC + ")V";

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checkCn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkCn, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkCn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(checkCn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "VERIFY_FAIL " + checkCn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static boolean isNullTransformationInit(AbstractInsnNode n) {
        if (!(n instanceof TypeInsnNode t) || t.getOpcode() != Opcodes.NEW || !t.desc.equals(TRANSFORMATION)) {
            return false;
        }
        AbstractInsnNode i1 = nextReal(t);
        AbstractInsnNode i2 = nextReal(i1);
        AbstractInsnNode i3 = nextReal(i2);
        return i1 != null && i1.getOpcode() == Opcodes.DUP
            && i2 != null && i2.getOpcode() == Opcodes.ACONST_NULL
            && i3 instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKESPECIAL
            && mi.owner.equals(TRANSFORMATION)
            && mi.name.equals("<init>")
            && mi.desc.equals("(Lorg/joml/Matrix4fc;)V");
    }

    static byte[] patchRenderFunction(byte[] raw, String expectedName, int expectedSites, boolean checkOnly) throws Exception {
        ClassNode cn = readCn(raw);
        if (!cn.name.equals(expectedName)) {
            throw new IllegalStateException("Unexpected class: " + cn.name + " (expected " + expectedName + ")");
        }
        MethodNode mn = findMethod(cn, "getBlocks", GET_BLOCKS_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing getBlocks in " + expectedName);
        }

        List<AbstractInsnNode> hits = new ArrayList<>();
        int identityRefs = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isNullTransformationInit(n)) {
                hits.add(n);
            } else if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals(TRANSFORMATION)
                && fi.name.equals("IDENTITY")
                && fi.desc.equals(TRANSFORMATION_DESC)) {
                identityRefs++;
            }
        }

        if (hits.isEmpty()) {
            if (identityRefs >= expectedSites) {
                return null;
            }
            throw new IllegalStateException(
                "Unexpected state in " + expectedName + ".getBlocks: hits=0 identityRefs=" + identityRefs
                + " (expected >= " + expectedSites + ")");
        }
        if (hits.size() != expectedSites) {
            throw new IllegalStateException(
                "Unexpected null Transformation count in " + expectedName + ".getBlocks: "
                + hits.size() + " (expected " + expectedSites + ")");
        }
        if (checkOnly) {
            return new byte[0];
        }

        for (AbstractInsnNode start : hits) {
            AbstractInsnNode i1 = nextReal(start);
            AbstractInsnNode i2 = nextReal(i1);
            AbstractInsnNode i3 = nextReal(i2);
            mn.instructions.set(start, new FieldInsnNode(
                Opcodes.GETSTATIC, TRANSFORMATION, "IDENTITY", TRANSFORMATION_DESC));
            mn.instructions.remove(i1);
            mn.instructions.remove(i2);
            mn.instructions.remove(i3);
        }

        return writeAndVerify(cn);
    }

    static boolean isPoseOp(AbstractInsnNode n, String name) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && mi.owner.equals(POSE_STACK)
            && mi.name.equals(name)
            && mi.desc.equals("()V");
    }

    static boolean isMulTransformation(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
            && mi.owner.equals(POSE_STACK)
            && mi.name.equals("mulPose")
            && mi.desc.equals("(" + TRANSFORMATION_DESC + ")V");
    }

    static boolean isSafeMulCall(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKESTATIC
            && mi.owner.equals(CLOCHE_RENDERER)
            && mi.name.equals(SAFE_MUL_NAME)
            && mi.desc.equals(SAFE_MUL_DESC);
    }

    static byte[] patchClocheRenderer(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readCn(raw);
        if (!cn.name.equals(CLOCHE_RENDERER)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "render", RENDER_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing ClocheRenderer.render");
        }

        boolean hasHelper = findMethod(cn, SAFE_MUL_NAME, SAFE_MUL_DESC) != null;
        int unsafeMuls = 0;
        int safeMuls = 0;
        List<MethodInsnNode> pushes = new ArrayList<>();
        List<MethodInsnNode> pops = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMulTransformation(n)) unsafeMuls++;
            if (isSafeMulCall(n)) safeMuls++;
            if (isPoseOp(n, "pushPose")) pushes.add((MethodInsnNode) n);
            if (isPoseOp(n, "popPose")) pops.add((MethodInsnNode) n);
        }

        int tcbCount = mn.tryCatchBlocks == null ? 0 : mn.tryCatchBlocks.size();
        boolean patched = hasHelper && unsafeMuls == 0 && safeMuls == 1 && tcbCount >= 2;
        if (patched) {
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }

        if (unsafeMuls != 1) {
            throw new IllegalStateException("Expected 1 PoseStack.mulPose(Transformation) in ClocheRenderer.render, found " + unsafeMuls);
        }
        if (pushes.size() != 2 || pops.size() != 2) {
            throw new IllegalStateException("Expected 2 pushPose/popPose pairs in ClocheRenderer.render, found pushes="
                + pushes.size() + " pops=" + pops.size());
        }
        if (tcbCount != 0) {
            throw new IllegalStateException("Unexpected existing tryCatchBlocks in ClocheRenderer.render: " + tcbCount);
        }

        // 1. Add defensive oalgo$mulPoseSafe helper
        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SAFE_MUL_NAME, SAFE_MUL_DESC, null, null);
            InsnList hil = helper.instructions;
            LabelNode lSkip = new LabelNode();
            hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hil.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hil.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, TRANSFORMATION, "getMatrix", "()Lorg/joml/Matrix4fc;", false));
            hil.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hil.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, POSE_STACK, "mulPose", "(" + TRANSFORMATION_DESC + ")V", false));
            hil.add(lSkip);
            hil.add(new FrameNode(
                Opcodes.F_NEW, 2, new Object[]{POSE_STACK, TRANSFORMATION}, 0, new Object[0]));
            hil.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(helper);
        }

        // 2. Replace PoseStack.mulPose(Transformation) with oalgo$mulPoseSafe(PoseStack, Transformation)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMulTransformation(n)) {
                mn.instructions.set(n, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, CLOCHE_RENDERER, SAFE_MUL_NAME, SAFE_MUL_DESC, false));
                break;
            }
        }

        // 3. Wrap both pushPose/popPose scopes with finally-equivalent handlers that restore depth and rethrow.
        // Outer scope: push[0]..pop[1]; inner scope: push[1]..pop[0].
        MethodInsnNode outerPush = pushes.get(0);
        MethodInsnNode innerPush = pushes.get(1);
        MethodInsnNode innerPop = pops.get(0);
        MethodInsnNode outerPop = pops.get(1);

        AbstractInsnNode innerPopLoad = innerPop.getPrevious();
        AbstractInsnNode outerPopLoad = outerPop.getPrevious();
        if (!(innerPopLoad instanceof VarInsnNode iv) || iv.getOpcode() != Opcodes.ALOAD || iv.var != 3) {
            throw new IllegalStateException("Unexpected instruction before inner popPose");
        }
        if (!(outerPopLoad instanceof VarInsnNode ov) || ov.getOpcode() != Opcodes.ALOAD || ov.var != 3) {
            throw new IllegalStateException("Unexpected instruction before outer popPose");
        }

        LabelNode lOuterStart = new LabelNode();
        LabelNode lInnerStart = new LabelNode();
        LabelNode lInnerEnd = new LabelNode();
        LabelNode lOuterEnd = new LabelNode();
        LabelNode lInnerCatch = new LabelNode();
        LabelNode lOuterCatch = new LabelNode();

        mn.instructions.insert(outerPush, lOuterStart);
        mn.instructions.insert(innerPush, lInnerStart);
        mn.instructions.insertBefore(innerPopLoad, lInnerEnd);
        mn.instructions.insertBefore(outerPopLoad, lOuterEnd);

        int excSlot = Math.max(mn.maxLocals, 23);
        Object[] handlerLocals = new Object[]{
            CLOCHE_RENDERER,
            "blusunrize/immersiveengineering/common/blocks/metal/ClocheBlockEntity",
            Opcodes.FLOAT,
            POSE_STACK,
            "net/minecraft/client/renderer/SubmitNodeCollector",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos",
            "blusunrize/immersiveengineering/api/crafting/ClocheRecipe"
        };

        InsnList tail = new InsnList();
        tail.add(lInnerCatch);
        tail.add(new FrameNode(Opcodes.F_NEW, handlerLocals.length, handlerLocals, 1, new Object[]{"java/lang/Throwable"}));
        tail.add(new VarInsnNode(Opcodes.ASTORE, excSlot));
        tail.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        tail.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        tail.add(new VarInsnNode(Opcodes.ALOAD, excSlot));
        tail.add(new InsnNode(Opcodes.ATHROW));

        tail.add(lOuterCatch);
        tail.add(new FrameNode(Opcodes.F_NEW, handlerLocals.length, handlerLocals, 1, new Object[]{"java/lang/Throwable"}));
        tail.add(new VarInsnNode(Opcodes.ASTORE, excSlot));
        tail.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        tail.add(new VarInsnNode(Opcodes.ALOAD, excSlot));
        tail.add(new InsnNode(Opcodes.ATHROW));

        mn.instructions.add(tail);

        // Inner handler MUST precede outer handler in exception table.
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lInnerStart, lInnerEnd, lInnerCatch, null));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lOuterStart, lOuterEnd, lOuterCatch, null));

        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int pending = 0;

        byte[] rCrop = Files.readAllBytes(inDir.resolve("ClocheRenderFunctions$RenderFunctionCrop.class"));
        byte[] uCrop = patchRenderFunction(rCrop, CROP_FN, 1, checkOnly);
        if (uCrop != null) {
            pending++;
            if (!checkOnly) Files.write(outDir.resolve("ClocheRenderFunctions$RenderFunctionCrop.class"), uCrop);
        }

        byte[] rDouble = Files.readAllBytes(inDir.resolve("ClocheRenderFunctions$RenderFunctionDoubleCrop.class"));
        byte[] uDouble = patchRenderFunction(rDouble, DOUBLE_CROP_FN, 2, checkOnly);
        if (uDouble != null) {
            pending++;
            if (!checkOnly) Files.write(outDir.resolve("ClocheRenderFunctions$RenderFunctionDoubleCrop.class"), uDouble);
        }

        byte[] rRenderer = Files.readAllBytes(inDir.resolve("ClocheRenderer.class"));
        byte[] uRenderer = patchClocheRenderer(rRenderer, checkOnly);
        if (uRenderer != null) {
            pending++;
            if (!checkOnly) Files.write(outDir.resolve("ClocheRenderer.class"), uRenderer);
        }

        if (checkOnly) {
            System.out.println("CHECK_PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        } else {
            System.out.println("APPLIED=" + pending);
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        cand = target / JAR_NAME
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{JAR_NAME} not found in directory {target}")
    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")
    return target


def run_asm(jar_path: Path, mode: str) -> int:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="patch_ie_cloche_") as td:
        tmp = Path(td)
        src = tmp / "PatchIeClocheRenderer.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in TARGETS:
                if entry not in names:
                    raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                (in_dir / Path(entry).name).write_bytes(zf.read(entry))

        cp_sep = ";" if sys.platform.startswith("win") else ":"
        compile_proc = subprocess.run(
            [javac_exe, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True, text=True,
        )
        if compile_proc.returncode != 0:
            if compile_proc.stdout:
                print(compile_proc.stdout, file=sys.stderr)
            if compile_proc.stderr:
                print(compile_proc.stderr, file=sys.stderr)
            return 2

        run_proc = subprocess.run(
            [java_exe, "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchIeClocheRenderer", mode, str(in_dir), str(out_dir)],
            capture_output=True, text=True,
        )
        if run_proc.stdout.strip():
            print(run_proc.stdout.strip())
        if run_proc.stderr.strip():
            print(run_proc.stderr.strip(), file=sys.stderr)

        if mode == "check":
            return run_proc.returncode

        if run_proc.returncode != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for entry in TARGETS:
            out_file = out_dir / Path(entry).name
            if out_file.is_file():
                replacements[entry] = out_file.read_bytes()

        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"[PATCHED] {jar_path.name}: {len(replacements)} classes updated (sha256={sha256_file(jar_path)})")
        else:
            print(f"[OK] Already patched: {jar_path.name} (sha256={sha256_file(jar_path)})")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_ie_cloche_") as td:
        tmp = Path(td) / jar_path.name
        shutil.copy2(jar_path, tmp)
        if run_asm(tmp, "apply") != 0:
            return 2
        if run_asm(tmp, "check") != 0:
            return 2
        # Verify idempotency: second apply must update 0 classes and keep identical state.
        sha_first = sha256_file(tmp)
        if run_asm(tmp, "apply") != 0:
            return 2
        if sha256_file(tmp) != sha_first:
            print("[SELF-TEST FAIL] second --apply changed SHA-256", file=sys.stderr)
            return 2
        print("[SELF-TEST PASS] ImmersiveEngineering ClocheRenderer patcher verified cleanly")
        return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Fix IE ClocheRenderer NPE from new Transformation(null) and balance PoseStack on exception"
    )
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path)
    args = ap.parse_args(argv)
    try:
        jar = resolve_jar(args.target)
        if args.check:
            return run_asm(jar, "check")
        if args.apply:
            return run_asm(jar, "apply")
        return self_test(jar)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
