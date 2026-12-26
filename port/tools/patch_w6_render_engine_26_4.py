#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave-6 patcher for MoreCulling 1.10.0-beta.1 (MC 26.4).

Fixes a confirmed multi-threaded data race between Sodium chunk-builder workers and
MoreCulling's lazy on-demand translucency/empty-face cache initialization:

  1. ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin.moreculling$hasQuadsOnSide:
     - Previously wrote `this.moreculling$emptyFaces = 0` BEFORE invoking
       `BakedOpacity.moreculling$resetTranslucencyCache(state)`, allowing concurrent
       chunk-builder threads to observe `emptyFaces == 0 != -1` and skip initialization
       (returning stale `emptyFaces = 0` and default `hasTextureTranslucency = true`).
     - Also previously poisoned `emptyFaces = 0` permanently if queried while
       `MoreCulling.bakedModelManager == null` before models finished loading.
     - Now reads volatile `emptyFaces` once into a local; returns `true` uncached if
       `!canOcclude && bakedModelManager == null`; invokes `resetTranslucencyCache(state)`
       behind an `instanceof BakedOpacity` null-safe guard BEFORE publishing `emptyFaces`;
       falls back to `emptyFaces = 0` only if `canOcclude` or if the cache remained `-1`.

  2. ca/fxco/moreculling/mixin/models/SingleVariant_cacheMixin.moreculling$resetTranslucencyCache,
     ca/fxco/moreculling/mixin/models/MultiPartModel_cacheMixin.moreculling$resetTranslucencyCache,
     ca/fxco/moreculling/mixin/models/WeightedVariants_cacheMixin.moreculling$resetTranslucencyCache:
     - Previously called `moreculling$setHasQuadsOnSide(byte)` (the volatile sentinel)
       BEFORE `moreculling$setHasTextureTranslucency(boolean)`, opening a JMM visibility
       window where concurrent readers observing `emptyFaces != -1` could read the stale
       default `hasTextureTranslucency = true`.
     - Swaps both calls so `moreculling$setHasTextureTranslucency(boolean)` is always
       written BEFORE the volatile sentinel `moreculling$setHasQuadsOnSide(byte)`.

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with explicit
`F_NEW` FrameNodes only (no `COMPUTE_FRAMES`), verified via `CheckClassAdapter` +
`BasicVerifier`. Composes cleanly on top of prior MoreCulling patchers (preserving
`ACC_VOLATILE` flags, `moreculling$hasTextureTranslucency`, `CullingUtils`, `SpriteUtils`,
and `Block_neoforgeDrawSideMixin`).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_CLASSES = (
    "ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin.class",
    "ca/fxco/moreculling/mixin/models/SingleVariant_cacheMixin.class",
    "ca/fxco/moreculling/mixin/models/MultiPartModel_cacheMixin.class",
    "ca/fxco/moreculling/mixin/models/WeightedVariants_cacheMixin.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW6MoreCullingRace {
    private static final String MORE_MIXIN = "ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin";
    private static final String MORE_STATE = "ca/fxco/moreculling/api/blockstate/MoreStateCulling";
    private static final String BAKED_OPACITY = "ca/fxco/moreculling/api/model/BakedOpacity";
    private static final String MODEL_MGR = "net/minecraft/client/resources/model/ModelManager";
    private static final String MODEL_SET = "net/minecraft/client/renderer/block/BlockStateModelSet";
    private static final String BS_MODEL = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String BIT_UTILS = "ca/fxco/moreculling/utils/BitUtils";
    private static final String MORECULLING = "ca/fxco/moreculling/MoreCulling";

    private static final String SET_QUADS = "moreculling$setHasQuadsOnSide";
    private static final String SET_TRANS = "moreculling$setHasTextureTranslucency";
    private static final String RESET_CACHE = "moreculling$resetTranslucencyCache";

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + chk.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean isCall(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && mi.owner.equals(owner)
                && mi.name.equals(name)
                && mi.desc.equals(desc);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
            if (!(p instanceof LabelNode) && !(p instanceof LineNumberNode) && !(p instanceof FrameNode)) {
                return p;
            }
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getNext(); p != null; p = p.getNext()) {
            if (!(p instanceof LabelNode) && !(p instanceof LineNumberNode) && !(p instanceof FrameNode)) {
                return p;
            }
        }
        return null;
    }

    private static boolean patchMoreMixin(Path inFile, Path outFile, boolean apply) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, ClassReader.EXPAND_FRAMES);

        if (!hasField(cn, "moreculling$emptyFaces", "B")
                || !hasField(cn, "moreculling$hasTextureTranslucency", "Z")
                || !hasField(cn, "canOcclude", "Z")) {
            throw new RuntimeException("PRECONDITION_MISMATCH: expected fields missing in " + cn.name);
        }
        FieldNode efField = cn.fields.stream().filter(f -> f.name.equals("moreculling$emptyFaces")).findFirst().orElseThrow();
        FieldNode trField = cn.fields.stream().filter(f -> f.name.equals("moreculling$hasTextureTranslucency")).findFirst().orElseThrow();
        if ((efField.access & Opcodes.ACC_VOLATILE) == 0 || (trField.access & Opcodes.ACC_VOLATILE) == 0) {
            throw new RuntimeException("PRECONDITION_MISMATCH: expected ACC_VOLATILE on cache fields");
        }

        MethodNode mn = findMethod(cn, "moreculling$hasQuadsOnSide", "(L" + DIRECTION + ";)Z");
        if (mn == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing moreculling$hasQuadsOnSide");
        }

        boolean alreadyPatched = false;
        boolean sawPutEmptyFaces = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && BAKED_OPACITY.equals(ti.desc)) {
                alreadyPatched = true;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                    && MORE_MIXIN.equals(fi.owner) && "moreculling$emptyFaces".equals(fi.name)) {
                sawPutEmptyFaces = true;
            }
        }
        if (alreadyPatched) {
            return false;
        }
        if (!sawPutEmptyFaces) {
            throw new RuntimeException("PRECONDITION_MISMATCH: unexpected bytecode in moreculling$hasQuadsOnSide");
        }
        if (!apply) {
            return true;
        }

        InsnList il = new InsnList();
        LabelNode lNotOcclude = new LabelNode();
        LabelNode lHaveMgr = new LabelNode();
        LabelNode lAfterReset = new LabelNode();
        LabelNode lCheckDir = new LabelNode();
        LabelNode lDirNonNull = new LabelNode();
        LabelNode lRetTrue = new LabelNode();
        LabelNode lRetFalse = new LabelNode();

        // byte bits = this.moreculling$emptyFaces;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MORE_MIXIN, "moreculling$emptyFaces", "B"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));

        // if (bits == -1) {
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCheckDir));

        //   if (this.canOcclude) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MORE_MIXIN, "canOcclude", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotOcclude));
        //     bits = 0; this.moreculling$emptyFaces = 0;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, MORE_MIXIN, "moreculling$emptyFaces", "B"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheckDir));

        //   } else {
        il.add(lNotOcclude);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MORE_MIXIN, DIRECTION, Opcodes.INTEGER}, 0, new Object[]{}));
        //     ModelManager mgr = MoreCulling.bakedModelManager;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MORECULLING, "bakedModelManager", "L" + MODEL_MGR + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        //     if (mgr == null) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMgr));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lHaveMgr);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{MORE_MIXIN, DIRECTION, Opcodes.INTEGER, MODEL_MGR}, 0, new Object[]{}));
        //     BlockState state = this.asState();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MORE_MIXIN, "asState", "()L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        //     BlockStateModel model = mgr.getBlockStateModelSet().get(state);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_MGR, "getBlockStateModelSet", "()L" + MODEL_SET + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_SET, "get", "(L" + BLOCK_STATE + ";)L" + BS_MODEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        //     if (model instanceof BakedOpacity) {
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, BAKED_OPACITY));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterReset));
        //       ((BakedOpacity) model).moreculling$resetTranslucencyCache(state);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BAKED_OPACITY));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, BAKED_OPACITY, RESET_CACHE, "(L" + BLOCK_STATE + ";)V", true));

        il.add(lAfterReset);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{MORE_MIXIN, DIRECTION, Opcodes.INTEGER, MODEL_MGR, BLOCK_STATE, BS_MODEL}, 0, new Object[]{}));
        //     bits = this.moreculling$emptyFaces;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MORE_MIXIN, "moreculling$emptyFaces", "B"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        //     if (bits == -1) { bits = 0; this.moreculling$emptyFaces = 0; }
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCheckDir));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, MORE_MIXIN, "moreculling$emptyFaces", "B"));

        // }
        il.add(lCheckDir);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MORE_MIXIN, DIRECTION, Opcodes.INTEGER}, 0, new Object[]{}));
        // if (dir == null) return bits != 63;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lDirNonNull));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 63));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRetFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // return !BitUtils.get(bits, dir.ordinal());
        il.add(lDirNonNull);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MORE_MIXIN, DIRECTION, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIRECTION, "ordinal", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BIT_UTILS, "get", "(BI)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
        il.add(lRetTrue);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MORE_MIXIN, DIRECTION, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.maxStack = 3;
        mn.maxLocals = 6;

        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    private static boolean patchCacheMixin(Path inFile, Path outFile, boolean apply) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = findMethod(cn, RESET_CACHE, "(L" + BLOCK_STATE + ";)V");
        if (mn == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing " + RESET_CACHE + " in " + cn.name);
        }

        MethodInsnNode callQuads = null;
        MethodInsnNode callTrans = null;
        int idxQuads = -1, idxTrans = -1, idx = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext(), idx++) {
            if (isCall(n, Opcodes.INVOKEINTERFACE, MORE_STATE, SET_QUADS, "(B)V")) {
                if (callQuads != null) throw new RuntimeException("PRECONDITION_MISMATCH: multiple setHasQuadsOnSide in " + cn.name);
                callQuads = (MethodInsnNode) n;
                idxQuads = idx;
            } else if (isCall(n, Opcodes.INVOKEINTERFACE, MORE_STATE, SET_TRANS, "(Z)V")) {
                if (callTrans != null) throw new RuntimeException("PRECONDITION_MISMATCH: multiple setHasTextureTranslucency in " + cn.name);
                callTrans = (MethodInsnNode) n;
                idxTrans = idx;
            }
        }
        if (callQuads == null || callTrans == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing setter calls in " + cn.name);
        }
        if (idxTrans < idxQuads) {
            // Already ordered: setHasTextureTranslucency before setHasQuadsOnSide
            return false;
        }
        if (!apply) {
            return true;
        }

        // Locate start of callQuads statement: ALOAD 1 -> CHECKCAST MoreStateCulling -> ... -> callQuads
        AbstractInsnNode qStart = callQuads;
        while (qStart != null) {
            if (qStart instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) break;
            qStart = qStart.getPrevious();
        }
        AbstractInsnNode tStart = callTrans;
        while (tStart != null) {
            if (tStart instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) break;
            tStart = tStart.getPrevious();
        }
        if (qStart == null || tStart == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: could not locate statement starts in " + cn.name);
        }

        // Verify no control-flow labels/frames exist between qStart and callTrans inclusive
        // (only line numbers may sit between statements). Move the real instructions of [tStart..callTrans]
        // immediately before qStart.
        InsnList movedTrans = new InsnList();
        AbstractInsnNode cur = tStart;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            if (cur instanceof LabelNode || cur instanceof FrameNode) {
                throw new RuntimeException("PRECONDITION_MISMATCH: unexpected label/frame in setter block of " + cn.name);
            }
            if (!(cur instanceof LineNumberNode)) {
                mn.instructions.remove(cur);
                movedTrans.add(cur);
            }
            if (cur == callTrans) break;
            cur = nxt;
        }
        // Double-check qStart is still in list and insert movedTrans before qStart
        mn.instructions.insertBefore(qStart, movedTrans);

        Files.write(outFile, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String target = args[1];
        Path inFile = Path.of(args[2]);
        Path outFile = Path.of(args[3]);
        boolean apply = "apply".equals(mode);

        boolean needsChange;
        if (target.endsWith("BlockStateBase_moreMixin.class")) {
            needsChange = patchMoreMixin(inFile, outFile, apply);
        } else {
            needsChange = patchCacheMixin(inFile, outFile, apply);
        }
        System.out.println((needsChange ? (apply ? "PATCHED" : "UNPATCHED") : "OK") + " " + target);
        if (!apply && needsChange) {
            System.exit(1);
        }
    }
}
"""


def compile_patcher(work: Path) -> tuple[str, str]:
    java_file = work / "PatchW6MoreCullingRace.java"
    java_file.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars())
    proc = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(work), str(java_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{work}{os.pathsep}{asm_cp}"


def run_patch(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")
    verify_zip_integrity(jar_path)
    with tempfile.TemporaryDirectory(prefix="w6_mc_") as tmp:
        work = Path(tmp)
        java, cp = compile_patcher(work)
        replacements: dict[str, bytes] = {}
        unpatched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for entry in TARGET_CLASSES:
                if entry not in zf.namelist():
                    raise RuntimeError(f"Missing {entry} in {jar_path.name}")
                in_path = work / ("in_" + Path(entry).name)
                out_path = work / ("out_" + Path(entry).name)
                in_path.write_bytes(zf.read(entry))
                proc = subprocess.run(
                    [java, "-cp", cp, "PatchW6MoreCullingRace", "apply" if apply else "check", entry, str(in_path), str(out_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if proc.stdout.strip():
                    print(proc.stdout.strip())
                if proc.stderr.strip():
                    print(proc.stderr.strip(), file=sys.stderr)
                if not apply:
                    if proc.returncode == 1:
                        unpatched += 1
                    elif proc.returncode != 0:
                        raise RuntimeError(f"check failed on {entry}: rc={proc.returncode}")
                else:
                    if proc.returncode != 0:
                        raise RuntimeError(f"apply failed on {entry}: rc={proc.returncode}")
                    if out_path.is_file():
                        replacements[entry] = out_path.read_bytes()
        if apply and replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"Updated {jar_path.name} ({len(replacements)} classes), SHA-256={sha256_file(jar_path)}")
            return 0
        if not apply:
            return 1 if unpatched else 0
        print(f"Already patched: {jar_path.name}, SHA-256={sha256_file(jar_path)}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave-6 MoreCulling lazy cache publish-order race patcher (MC 26.4).")
    ap.add_argument("--jar", type=Path, required=True, help="Path to moreculling-neoforge-26.4-1.10.0-beta.1.jar")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 1 if unpatched, 0 if already patched")
    mode.add_argument("--apply", action="store_true", help="Apply idempotent patch and verify with BasicVerifier")
    args = ap.parse_args()
    return run_patch(args.jar, apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
