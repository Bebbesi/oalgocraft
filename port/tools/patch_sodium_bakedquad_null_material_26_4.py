#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Sodium-Suite-26.4.jar.

Fixes Create Ponder (and any vanilla MC 26.4 FluidRenderer) NullPointerException
when rendering a `BakedQuad` constructed with `materialInfo == null`
(`net.minecraft.client.renderer.block.FluidRenderer.addFace` passes `null` as
the `MaterialInfo` argument):

1. `net/caffeinemc/mods/sodium/mixin/core/model/quad/BakedQuadMixin`:
   Null-guards all 5 `this.materialInfo` dereferences with exact `F_SAME`
   `StackMapTable` frames while preserving all `@Shadow`/`@Final`/`@Unique`/
   `@Inject`/`@Mixin` annotations, fields, and signatures:
   - `sodium$getSprite()` -> `null` when `materialInfo == null`
   - `sodium$getTintIndex()` -> `-1` when `materialInfo == null`
   - `sodium$getMaxLightQuad(int)` -> `this.sodium$getLight(idx)` when `materialInfo == null`
   - `sodium$getLightEmission()` -> `0` when `materialInfo == null`
   - `sodium$hasAO()` -> `false` when `materialInfo == null`
2. `net/caffeinemc/mods/sodium/mixin/features/render/immediate/buffer_builder/intrinsics/BufferBuilderMixin`:
   Null-guards both `quad.materialInfo().sprite()` sprite-tracking checks in
   `putBakedQuad` (immediately after `VertexConsumer.super.putBakedQuad` and
   immediately after `BakedModelEncoder.writeQuadVertices`) using existing
   return labels/frames (0 new frames, 0 synthetic fields).
3. `net/caffeinemc/mods/sodium/mixin/features/textures/animations/tracking/ModelBlockRendererMixin`:
   Null-guards `quad.materialInfo().sprite()` in `preRenderQuad` using the
   existing return label/frame (0 new frames, 0 synthetic fields).

Target nested JAR inside `Sodium-Suite-26.4.jar`:
  `META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar`

ASM & JAR invariants enforced:
  - `ClassReader.accept(cn, 0)` (never `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`).
  - `CheckClassAdapter`, `BasicVerifier`, `max_major <= 69`, unique member checks.
  - Zero synthetic marker fields added to `@Mixin` classes.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips
    `.SF/.RSA/.DSA/.EC` signature entries; atomic replacement + ZIP integrity check.

Usage:
  python port/tools/patch_sodium_bakedquad_null_material_26_4.py --check <jar_or_mods_dir> [--asm-dir <path>]
  python port/tools/patch_sodium_bakedquad_null_material_26_4.py --apply <jar_or_mods_dir> [--asm-dir <path>]
Exit code: 0 patched / already applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Sodium-Suite-26.4.jar"
INNER_JAR = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"

BAKED_QUAD_MIXIN = "net/caffeinemc/mods/sodium/mixin/core/model/quad/BakedQuadMixin.class"
BUFFER_BUILDER_MIXIN = (
    "net/caffeinemc/mods/sodium/mixin/features/render/immediate/buffer_builder/intrinsics/BufferBuilderMixin.class"
)
MODEL_BLOCK_RENDERER_MIXIN = (
    "net/caffeinemc/mods/sodium/mixin/features/textures/animations/tracking/ModelBlockRendererMixin.class"
)

TARGET_CLASSES = (
    BAKED_QUAD_MIXIN,
    BUFFER_BUILDER_MIXIN,
    MODEL_BLOCK_RENDERER_MIXIN,
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSodiumBakedQuadNullMaterial {
    static final String BAKED_QUAD_MIXIN = "net/caffeinemc/mods/sodium/mixin/core/model/quad/BakedQuadMixin";
    static final String BUFFER_BUILDER_MIXIN =
        "net/caffeinemc/mods/sodium/mixin/features/render/immediate/buffer_builder/intrinsics/BufferBuilderMixin";
    static final String MODEL_BLOCK_RENDERER_MIXIN =
        "net/caffeinemc/mods/sodium/mixin/features/textures/animations/tracking/ModelBlockRendererMixin";

    static final String BAKED_QUAD = "net/minecraft/client/resources/model/geometry/BakedQuad";
    static final String MATERIAL_INFO = "net/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo";
    static final String MATERIAL_INFO_DESC = "L" + MATERIAL_INFO + ";";
    static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    static final String SPRITE_DESC = "L" + SPRITE + ";";
    static final String LIGHT_COORDS_UTIL = "net/minecraft/util/LightCoordsUtil";

    static final String PUT_BAKED_QUAD_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;L" + BAKED_QUAD + ";Lcom/mojang/blaze3d/vertex/QuadInstance;)V";
    static final String PRE_RENDER_QUAD_DESC =
        "(Lnet/minecraft/client/renderer/block/BlockQuadOutput;FFFLnet/minecraft/client/renderer/block/BlockAndTintGetter;"
        + "Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;L" + BAKED_QUAD
        + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    static final List<String> TARGETS = List.of(
        BAKED_QUAD_MIXIN,
        BUFFER_BUILDER_MIXIN,
        MODEL_BLOCK_RENDERER_MIXIN
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchSodiumBakedQuadNullMaterial <check|apply> <in_dir> <out_dir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int patched = 0;
        int already = 0;
        int rejected = 0;

        for (String cls : TARGETS) {
            Path p = inDir.resolve(cls + ".class");
            if (!Files.exists(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] raw = Files.readAllBytes(p);
            byte[] out = transformClass(cls, raw);
            if (out == null) {
                already++;
            } else {
                try {
                    verifyClassBytes(cls, out);
                } catch (Throwable t) {
                    rejected++;
                    System.err.println("VERIFIER_REJECTED " + cls + ": " + t);
                    t.printStackTrace(System.err);
                    continue;
                }
                patched++;
                if (apply) {
                    Path dest = outDir.resolve(cls + ".class");
                    Files.createDirectories(dest.getParent());
                    Files.write(dest, out);
                }
            }
        }

        System.out.printf(
            "ASM_SODIUM_NULL_MATERIAL mode=%s patched=%d already=%d rejected=%d%n",
            mode, patched, already, rejected
        );
        if (rejected > 0) System.exit(2);
        if (!apply && patched > 0) System.exit(1);
    }

    static byte[] transformClass(String clsName, byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        // HARD INVARIANT: read with 0 (never EXPAND_FRAMES)
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + clsName + " (" + (cn.version & 0xFFFF) + ")");
        }

        boolean changed = switch (clsName) {
            case BAKED_QUAD_MIXIN -> patchBakedQuadMixin(cn);
            case BUFFER_BUILDER_MIXIN -> patchSpriteTrackingMethod(cn, "putBakedQuad", PUT_BAKED_QUAD_DESC, 2, 2);
            case MODEL_BLOCK_RENDERER_MIXIN -> patchSpriteTrackingMethod(cn, "preRenderQuad", PRE_RENDER_QUAD_DESC, 8, 1);
            default -> throw new IllegalStateException("Unexpected class: " + clsName);
        };

        if (!changed) return null;

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode firstReal(InsnList list) {
        return nextRealOrSelf(list.getFirst());
    }

    static AbstractInsnNode nextRealOrSelf(AbstractInsnNode n) {
        AbstractInsnNode p = n;
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        return n == null ? null : nextRealOrSelf(n.getNext());
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n == null ? null : n.getPrevious();
        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
        return p;
    }

    static boolean isNullGuardedMaterialInfoMethod(MethodNode mn) {
        AbstractInsnNode a0 = firstReal(mn.instructions);
        if (!(a0 instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 0) return false;
        AbstractInsnNode a1 = nextReal(a0);
        if (!(a1 instanceof FieldInsnNode f)
            || f.getOpcode() != Opcodes.GETFIELD
            || !BAKED_QUAD_MIXIN.equals(f.owner)
            || !"materialInfo".equals(f.name)
            || !MATERIAL_INFO_DESC.equals(f.desc)) {
            return false;
        }
        AbstractInsnNode a2 = nextReal(a1);
        return a2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL;
    }

    static void replaceBodyWithLabels(MethodNode mn, InsnList newBody) {
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        InsnList wrapped = new InsnList();
        wrapped.add(lStart);
        wrapped.add(newBody);
        wrapped.add(lEnd);

        mn.instructions.clear();
        mn.instructions.add(wrapped);
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                lv.start = lStart;
                lv.end = lEnd;
            }
        }
    }

    static boolean patchBakedQuadMixin(ClassNode cn) {
        boolean changed = false;

        // 1. sodium$getSprite() -> if (this.materialInfo == null) return null; return this.materialInfo.sprite();
        {
            MethodNode m = reqMethod(cn, "sodium$getSprite", "()" + SPRITE_DESC);
            if (!isNullGuardedMaterialInfoMethod(m)) {
                InsnList il = new InsnList();
                LabelNode lNonNull = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNonNull);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "sprite", "()" + SPRITE_DESC, false));
                il.add(new InsnNode(Opcodes.ARETURN));
                replaceBodyWithLabels(m, il);
                changed = true;
            }
        }

        // 2. sodium$getTintIndex() -> if (this.materialInfo == null) return -1; return this.materialInfo.tintIndex();
        {
            MethodNode m = reqMethod(cn, "sodium$getTintIndex", "()I");
            if (!isNullGuardedMaterialInfoMethod(m)) {
                InsnList il = new InsnList();
                LabelNode lNonNull = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                il.add(new InsnNode(Opcodes.ICONST_M1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNonNull);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "tintIndex", "()I", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                replaceBodyWithLabels(m, il);
                changed = true;
            }
        }

        // 3. sodium$getMaxLightQuad(I) ->
        //    if (this.materialInfo == null) return this.sodium$getLight(idx);
        //    return LightCoordsUtil.lightCoordsWithEmission(this.sodium$getLight(idx), this.materialInfo.lightEmission());
        {
            MethodNode m = reqMethod(cn, "sodium$getMaxLightQuad", "(I)I");
            if (!isNullGuardedMaterialInfoMethod(m)) {
                InsnList il = new InsnList();
                LabelNode lNonNull = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD_MIXIN, "sodium$getLight", "(I)I", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNonNull);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD_MIXIN, "sodium$getLight", "(I)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "lightEmission", "()I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIGHT_COORDS_UTIL, "lightCoordsWithEmission", "(II)I", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                replaceBodyWithLabels(m, il);
                changed = true;
            }
        }

        // 4. sodium$getLightEmission() -> if (this.materialInfo == null) return 0; return this.materialInfo.lightEmission();
        {
            MethodNode m = reqMethod(cn, "sodium$getLightEmission", "()I");
            if (!isNullGuardedMaterialInfoMethod(m)) {
                InsnList il = new InsnList();
                LabelNode lNonNull = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNonNull);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "lightEmission", "()I", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                replaceBodyWithLabels(m, il);
                changed = true;
            }
        }

        // 5. sodium$hasAO() -> if (this.materialInfo == null) return false; return this.materialInfo.ambientOcclusion();
        {
            MethodNode m = reqMethod(cn, "sodium$hasAO", "()Z");
            if (!isNullGuardedMaterialInfoMethod(m)) {
                InsnList il = new InsnList();
                LabelNode lNonNull = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNonNull);
                il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "ambientOcclusion", "()Z", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                replaceBodyWithLabels(m, il);
                changed = true;
            }
        }

        return changed;
    }

    static boolean isPrecededByMaterialInfoNullGuard(AbstractInsnNode aloadQuad, int quadVar, LabelNode targetLabel) {
        AbstractInsnNode p3 = prevReal(aloadQuad);
        if (!(p3 instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFNULL || j.label != targetLabel) {
            return false;
        }
        AbstractInsnNode p2 = prevReal(p3);
        if (!(p2 instanceof MethodInsnNode mi)
            || mi.getOpcode() != Opcodes.INVOKEVIRTUAL
            || !BAKED_QUAD.equals(mi.owner)
            || !"materialInfo".equals(mi.name)
            || !("()" + MATERIAL_INFO_DESC).equals(mi.desc)) {
            return false;
        }
        AbstractInsnNode p1 = prevReal(p2);
        return p1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == quadVar;
    }

    /**
     * Guards every `if (quad.materialInfo().sprite() != null)` branch in a method
     * by inserting `if (quad.materialInfo() == null) goto <retLabel>` directly
     * before `aload <quadVar>; invokevirtual BakedQuad.materialInfo(); invokevirtual MaterialInfo.sprite(); ifnull <retLabel>`.
     * Reuses the existing `<retLabel>` (and its existing StackMapTable frame), so 0 new frames are needed.
     */
    static boolean patchSpriteTrackingMethod(
            ClassNode cn, String methodName, String methodDesc, int quadVar, int expectedSites) {
        MethodNode mn = reqMethod(cn, methodName, methodDesc);
        List<VarInsnNode> sitesToPatch = new ArrayList<>();
        List<LabelNode> siteLabels = new ArrayList<>();
        int matchedSites = 0;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != quadVar) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(v);
            if (!(n1 instanceof MethodInsnNode mi1)
                || mi1.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !BAKED_QUAD.equals(mi1.owner)
                || !"materialInfo".equals(mi1.name)
                || !("()" + MATERIAL_INFO_DESC).equals(mi1.desc)) {
                continue;
            }
            AbstractInsnNode n2 = nextReal(mi1);
            if (!(n2 instanceof MethodInsnNode mi2)
                || mi2.getOpcode() != Opcodes.INVOKEVIRTUAL
                || !MATERIAL_INFO.equals(mi2.owner)
                || !"sprite".equals(mi2.name)
                || !("()" + SPRITE_DESC).equals(mi2.desc)) {
                continue;
            }
            AbstractInsnNode n3 = nextReal(mi2);
            if (!(n3 instanceof JumpInsnNode j) || j.getOpcode() != Opcodes.IFNULL) {
                continue;
            }
            matchedSites++;
            if (!isPrecededByMaterialInfoNullGuard(v, quadVar, j.label)) {
                sitesToPatch.add(v);
                siteLabels.add(j.label);
            }
        }

        if (matchedSites != expectedSites) {
            throw new IllegalStateException(
                "Expected " + expectedSites + " quad.materialInfo().sprite() check site(s) in "
                + cn.name + "." + methodName + ", found " + matchedSites
            );
        }
        if (sitesToPatch.isEmpty()) {
            return false;
        }
        for (int i = 0; i < sitesToPatch.size(); i++) {
            VarInsnNode anchor = sitesToPatch.get(i);
            LabelNode retLabel = siteLabels.get(i);
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, quadVar));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD, "materialInfo", "()" + MATERIAL_INFO_DESC, false));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
            mn.instructions.insertBefore(anchor, guard);
        }
        return true;
    }

    static void verifyClassBytes(String clsName, byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), 0);
        if ((chk.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + clsName + " (" + (chk.version & 0xFFFF) + ")");
        }
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + clsName + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : chk.methods) {
            if (!seenMethods.add(mn.name + ":" + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + clsName + ": " + mn.name + ":" + mn.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if (mn.instructions != null && mn.instructions.size() > 0) {
                analyzer.analyze(chk.name, mn);
            }
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def read_nested_classes(outer_jar: Path) -> tuple[bytes, dict[str, bytes]]:
    with zipfile.ZipFile(outer_jar, "r") as zf:
        if INNER_JAR not in zf.namelist():
            raise ValueError(f"Missing nested JAR {INNER_JAR} inside {outer_jar}")
        inner_raw = zf.read(INNER_JAR)
    classes: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(inner_raw), "r") as nzf:
        names = set(nzf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise ValueError(f"Missing target class {rel} inside {INNER_JAR}")
            classes[rel] = nzf.read(rel)
    return inner_raw, classes


def rewrite_nested_jar_bytes(inner_raw: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(inner_raw), "r") as izin, zipfile.ZipFile(buf, "w") as izout:
        seen: set[str] = set()
        for info in izin.infolist():
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in seen:
                raise ValueError(f"Duplicate entry in nested JAR {INNER_JAR}: {name}")
            seen.add(name)
            data = replacements.get(name)
            if data is None:
                data = izin.read(name)
            compress = (
                zipfile.ZIP_STORED
                if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                else zipfile.ZIP_DEFLATED
            )
            out_info = zipfile.ZipInfo(name, date_time=info.date_time)
            out_info.compress_type = compress
            out_info.external_attr = info.external_attr
            out_info.internal_attr = info.internal_attr
            out_info.create_system = info.create_system
            out_info.comment = info.comment
            out_info.extra = b"" if compress == zipfile.ZIP_STORED else info.extra
            if compress == zipfile.ZIP_STORED:
                out_info.file_size = len(data)
                out_info.compress_size = len(data)
                out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
            izout.writestr(out_info, data, compress_type=compress)
    new_inner = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(new_inner), "r") as chk:
        names = chk.namelist()
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate entries in output nested JAR {INNER_JAR}")
        bad = chk.testzip()
        if bad is not None:
            raise ValueError(f"Corrupt entry in output nested JAR {INNER_JAR}: {bad}")
    return new_inner


def rewrite_outer_jar(outer_jar: Path, new_inner_bytes: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(
        dir=str(outer_jar.parent), prefix=outer_jar.stem + ".", suffix=".oalgo_tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(outer_jar, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in outer JAR {outer_jar.name}: {name}")
                seen.add(name)
                data = new_inner_bytes if name == INNER_JAR else zin.read(name)

                fn_low = name.lower()
                is_nested_jar = (
                    fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")
                ) and fn_low.endswith(".jar")
                compress = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if compress == zipfile.ZIP_STORED else info.extra
                if compress == zipfile.ZIP_STORED:
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                zout.writestr(out_info, data, compress_type=compress)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, outer_jar)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_patch(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"[ERR] JAR not found: {jar_path}", file=sys.stderr)
        return 2

    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    inner_raw, classes = read_nested_classes(jar_path)

    with tempfile.TemporaryDirectory(prefix="oalgo_sodium_null_mat_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        for rel, raw in classes.items():
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)

        src = wd / "PatchSodiumBakedQuadNullMaterial.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, "-d", str(wd), str(src)], check=True)

        run_cp = f"{wd}{os.pathsep}{asm_cp}"
        mode = "apply" if apply else "check"
        proc = subprocess.run(
            [java_exe, "-cp", run_cp, "PatchSodiumBakedQuadNullMaterial", mode, str(in_dir), str(out_dir)],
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
            return proc.returncode
        if proc.returncode != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            out_cls = out_dir / rel
            if out_cls.is_file():
                replacements[rel] = out_cls.read_bytes()

        if not replacements:
            print(f"[ALREADY_PATCHED] {jar_path} (sha256={sha256_file(jar_path)})")
            return 0

        new_inner = rewrite_nested_jar_bytes(inner_raw, replacements)
        rewrite_outer_jar(jar_path, new_inner)

        # Post-apply verification pass (read-only check on written JAR)
        _, verify_classes = read_nested_classes(jar_path)
        for rel, raw in verify_classes.items():
            (in_dir / rel).write_bytes(raw)
        chk = subprocess.run(
            [java_exe, "-cp", run_cp, "PatchSodiumBakedQuadNullMaterial", "check", str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if chk.returncode != 0:
            print(f"[ERR] Post-apply check failed: {chk.stdout} {chk.stderr}", file=sys.stderr)
            return 2

        print(f"[PATCHED] {jar_path} ({len(replacements)} class(es), sha256={sha256_file(jar_path)})")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent ASM patcher for Sodium BakedQuad null materialInfo NPE (MC 26.4)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        metavar="JAR_OR_DIR",
        help="Check patch status without modifying files (0=patched, 1=unpatched, 2=error)",
    )
    mode.add_argument(
        "--apply",
        metavar="JAR_OR_DIR",
        help="Apply patch in place atomically (idempotent)",
    )
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    args = parser.parse_args(argv)

    jar_path = resolve_jar(Path(args.check or args.apply))
    try:
        return run_patch(jar_path, apply=bool(args.apply), asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
