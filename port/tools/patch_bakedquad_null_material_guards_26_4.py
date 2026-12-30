#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher adding BakedQuad.materialInfo()
null-guards across Sable, MoreCulling, and Create Copycats (MC 26.4).

Vanilla MC 26.4 `FluidRenderer.addFace` constructs `new BakedQuad(..., null)` with
`materialInfo == null`. This patcher null-guards all 5 remaining dereference sites:

1. `sable-neoforge-26.4-2.0.7.jar`:
   - `dev/ryanhcode/sable/render/dynamic_shade/SubLevelVertexConsumer.withShadeNormal`:
     returns `quad` immediately when `quad == null || quad.materialInfo() == null`.
2. `moreculling-neoforge-26.4-1.10.0-beta.1.jar`:
   - `ca/fxco/moreculling/mixin/BakedQuad_cacheMixin.moreculling$getTextureTranslucency`:
     when `this.materialInfo == null || this.materialInfo.sprite() == null`, caches
     `Boolean.TRUE` (conservative non-culling fallback) and returns `true`.
   - `ca/fxco/moreculling/api/renderers/MorecullingBlockModelFeatureRenderer.putQuad`:
     when `quad.materialInfo() == null`, falls back to `tintIndex = -1`.
   - `ca/fxco/moreculling/utils/VertexUtils.getQuadUvBounds`:
     when `quad == null || quad.materialInfo() == null || quad.materialInfo().sprite() == null`,
     returns `new QuadBounds(0, 0, imageWidth, imageHeight)`.
3. `Create-Suite-26.4.jar`:
   - `com/copycatsplus/copycats/mixin/foundation/copycat/multistate/ModelBlockRendererMixin.beforeColor`:
     returns immediately when `quad == null || quad.materialInfo() == null`, reusing
     the existing `F_SAME` return label/frame.

ASM & JAR invariants enforced:
  - `ClassReader.accept(cn, 0)` (never `EXPAND_FRAMES`).
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`).
  - Zero synthetic marker fields added to `@Mixin` classes.
  - `CheckClassAdapter`, `BasicVerifier`, `max_major <= 69`, unique member checks.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and `META-INF/jars/*.jar`;
    strips `.SF/.RSA/.DSA/.EC`; atomic replacement + ZIP integrity verification.

Usage:
  python port/tools/patch_bakedquad_null_material_guards_26_4.py --check <jar_or_dir> [--asm-dir <path>]
  python port/tools/patch_bakedquad_null_material_guards_26_4.py --apply <jar_or_dir> [--asm-dir <path>]
Exit code: 0 patched / already applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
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

SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar"
MORECULLING_JAR = "moreculling-neoforge-26.4-1.10.0-beta.1.jar"
CREATE_JAR = "Create-Suite-26.4.jar"

JAR_TARGETS: dict[str, tuple[str, ...]] = {
    SABLE_JAR: (
        "dev/ryanhcode/sable/render/dynamic_shade/SubLevelVertexConsumer.class",
    ),
    MORECULLING_JAR: (
        "ca/fxco/moreculling/mixin/BakedQuad_cacheMixin.class",
        "ca/fxco/moreculling/api/renderers/MorecullingBlockModelFeatureRenderer.class",
        "ca/fxco/moreculling/utils/VertexUtils.class",
    ),
    CREATE_JAR: (
        "com/copycatsplus/copycats/mixin/foundation/copycat/multistate/ModelBlockRendererMixin.class",
    ),
}

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchBakedQuadNullMaterialGuards {
    static final String SABLE_CONSUMER = "dev/ryanhcode/sable/render/dynamic_shade/SubLevelVertexConsumer";
    static final String MC_BAKED_QUAD_MIXIN = "ca/fxco/moreculling/mixin/BakedQuad_cacheMixin";
    static final String MC_FEATURE_RENDERER = "ca/fxco/moreculling/api/renderers/MorecullingBlockModelFeatureRenderer";
    static final String MC_VERTEX_UTILS = "ca/fxco/moreculling/utils/VertexUtils";
    static final String COPYCAT_MODEL_MIXIN =
        "com/copycatsplus/copycats/mixin/foundation/copycat/multistate/ModelBlockRendererMixin";

    static final String BAKED_QUAD = "net/minecraft/client/resources/model/geometry/BakedQuad";
    static final String MATERIAL_INFO = "net/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo";
    static final String MATERIAL_INFO_DESC = "L" + MATERIAL_INFO + ";";
    static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    static final String SPRITE_DESC = "L" + SPRITE + ";";
    static final String QUAD_BOUNDS = "ca/fxco/moreculling/api/data/QuadBounds";

    static final String MC_PUT_QUAD_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;L" + BAKED_QUAD
        + ";Lcom/mojang/blaze3d/vertex/QuadInstance;I[ILcom/mojang/blaze3d/vertex/VertexConsumer;)V";
    static final String COPYCAT_BEFORE_COLOR_DESC =
        "(Lnet/minecraft/client/renderer/block/BlockQuadOutput;FFFLnet/minecraft/client/renderer/block/BlockAndTintGetter;"
        + "Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;L" + BAKED_QUAD
        + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println(
                "Usage: PatchBakedQuadNullMaterialGuards <check|apply> <in_dir> <out_dir> <cls1> [cls2 ...]"
            );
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

        for (int i = 3; i < args.length; i++) {
            String cls = args[i];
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
            "ASM_BAKEDQUAD_NULL_GUARDS mode=%s patched=%d already=%d rejected=%d%n",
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
            case SABLE_CONSUMER -> patchSableWithShadeNormal(cn);
            case MC_BAKED_QUAD_MIXIN -> patchMoreCullingBakedQuadMixin(cn);
            case MC_FEATURE_RENDERER -> patchMoreCullingPutQuad(cn);
            case MC_VERTEX_UTILS -> patchMoreCullingVertexUtils(cn);
            case COPYCAT_MODEL_MIXIN -> patchCopycatsBeforeColor(cn);
            default -> throw new IllegalStateException("Unexpected target class: " + clsName);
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

    static AbstractInsnNode nextRealOrSelf(AbstractInsnNode n) {
        AbstractInsnNode p = n;
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static AbstractInsnNode firstReal(InsnList il) {
        return nextRealOrSelf(il.getFirst());
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        return n == null ? null : nextRealOrSelf(n.getNext());
    }

    // 1. Sable SubLevelVertexConsumer.withShadeNormal(BakedQuad) -> guard quad == null || quad.materialInfo() == null
    static boolean patchSableWithShadeNormal(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "withShadeNormal", "(L" + BAKED_QUAD + ";)L" + BAKED_QUAD + ";");
        AbstractInsnNode a0 = firstReal(mn.instructions);
        if (a0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
            AbstractInsnNode a1 = nextReal(a0);
            if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                return false; // Already patched
            }
        }
        if (a0 == null) {
            throw new IllegalStateException("Empty SubLevelVertexConsumer.withShadeNormal");
        }

        LabelNode lRetQuad = new LabelNode();
        LabelNode lHasMat = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lRetQuad));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD, "materialInfo", "()" + MATERIAL_INFO_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasMat));
        guard.add(lRetQuad);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lHasMat);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(a0, guard);
        return true;
    }

    // 2. MoreCulling BakedQuad_cacheMixin.moreculling$getTextureTranslucency() ->
    //    if (this.materialInfo == null || this.materialInfo.sprite() == null) { this.moreculling$hasTranslucency = Boolean.TRUE; return true; }
    static boolean patchMoreCullingBakedQuadMixin(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "moreculling$getTextureTranslucency", "()Z");

        // Locate the first GETFIELD this.materialInfo
        FieldInsnNode matGet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f
                && f.getOpcode() == Opcodes.GETFIELD
                && MC_BAKED_QUAD_MIXIN.equals(f.owner)
                && "materialInfo".equals(f.name)
                && MATERIAL_INFO_DESC.equals(f.desc)) {
                matGet = f;
                break;
            }
        }
        if (matGet == null) {
            throw new IllegalStateException("Missing GETFIELD materialInfo in BakedQuad_cacheMixin");
        }
        AbstractInsnNode afterMat = nextReal(matGet);
        if (afterMat instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
            return false; // Already patched
        }

        // Find the ALOAD 0 directly preceding matGet
        AbstractInsnNode prev = matGet.getPrevious();
        while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
        if (!(prev instanceof VarInsnNode aload0) || aload0.getOpcode() != Opcodes.ALOAD || aload0.var != 0) {
            throw new IllegalStateException("Expected ALOAD 0 before GETFIELD materialInfo in BakedQuad_cacheMixin");
        }

        LabelNode lNullMat = new LabelNode();
        LabelNode lHasSprite = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC_BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lNullMat));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, MC_BAKED_QUAD_MIXIN, "materialInfo", MATERIAL_INFO_DESC));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "sprite", "()" + SPRITE_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasSprite));
        guard.add(lNullMat);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        guard.add(new FieldInsnNode(Opcodes.PUTFIELD, MC_BAKED_QUAD_MIXIN, "moreculling$hasTranslucency", "Ljava/lang/Boolean;"));
        guard.add(new InsnNode(Opcodes.ICONST_1));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lHasSprite);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        mn.instructions.insertBefore(aload0, guard);
        return true;
    }

    // 3. MoreCulling MorecullingBlockModelFeatureRenderer.putQuad ->
    //    int tintIndex = (quad.materialInfo() != null) ? quad.materialInfo().tintIndex() : -1;
    static boolean patchMoreCullingPutQuad(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "putQuad", MC_PUT_QUAD_DESC);
        AbstractInsnNode a0 = firstReal(mn.instructions);
        if (!(a0 instanceof VarInsnNode v) || v.getOpcode() != Opcodes.ALOAD || v.var != 1) {
            throw new IllegalStateException("Unexpected first insn in MorecullingBlockModelFeatureRenderer.putQuad");
        }
        AbstractInsnNode a1 = nextReal(a0);
        if (!(a1 instanceof MethodInsnNode mi1)
            || mi1.getOpcode() != Opcodes.INVOKEVIRTUAL
            || !BAKED_QUAD.equals(mi1.owner)
            || !"materialInfo".equals(mi1.name)
            || !("()" + MATERIAL_INFO_DESC).equals(mi1.desc)) {
            throw new IllegalStateException("Expected quad.materialInfo() at head of putQuad");
        }
        AbstractInsnNode a2 = nextReal(a1);
        if (a2 != null && a2.getOpcode() == Opcodes.DUP) {
            AbstractInsnNode a3 = nextReal(a2);
            if (a3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                return false; // Already patched
            }
        }
        if (!(a2 instanceof MethodInsnNode mi2)
            || mi2.getOpcode() != Opcodes.INVOKEVIRTUAL
            || !MATERIAL_INFO.equals(mi2.owner)
            || !"tintIndex".equals(mi2.name)
            || !"()I".equals(mi2.desc)) {
            throw new IllegalStateException("Expected MaterialInfo.tintIndex() after materialInfo() in putQuad");
        }

        // Replace `invokevirtual tintIndex()` with:
        //   dup; ifnonnull lHasMi; pop; iconst_m1; goto lHaveTint;
        //   lHasMi: [F_SAME1 MaterialInfo] invokevirtual tintIndex();
        //   lHaveTint: [F_SAME1 INTEGER]
        LabelNode lHasMi = new LabelNode();
        LabelNode lHaveTint = new LabelNode();
        InsnList repl = new InsnList();
        repl.add(new InsnNode(Opcodes.DUP));
        repl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasMi));
        repl.add(new InsnNode(Opcodes.POP));
        repl.add(new InsnNode(Opcodes.ICONST_M1));
        repl.add(new JumpInsnNode(Opcodes.GOTO, lHaveTint));
        repl.add(lHasMi);
        repl.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{MATERIAL_INFO}));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "tintIndex", "()I", false));
        repl.add(lHaveTint);
        repl.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{Opcodes.INTEGER}));

        mn.instructions.insertBefore(mi2, repl);
        mn.instructions.remove(mi2);
        return true;
    }

    // 4. MoreCulling VertexUtils.getQuadUvBounds(BakedQuad, int, int) ->
    //    if (quad == null || quad.materialInfo() == null || quad.materialInfo().sprite() == null)
    //        return new QuadBounds(0, 0, imageWidth, imageHeight);
    static boolean patchMoreCullingVertexUtils(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getQuadUvBounds", "(L" + BAKED_QUAD + ";II)L" + QUAD_BOUNDS + ";");
        AbstractInsnNode a0 = firstReal(mn.instructions);
        if (a0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
            AbstractInsnNode a1 = nextReal(a0);
            if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                return false; // Already patched
            }
        }
        if (a0 == null) {
            throw new IllegalStateException("Empty VertexUtils.getQuadUvBounds");
        }

        LabelNode lFallback = new LabelNode();
        LabelNode lHasSprite = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD, "materialInfo", "()" + MATERIAL_INFO_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD, "materialInfo", "()" + MATERIAL_INFO_DESC, false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATERIAL_INFO, "sprite", "()" + SPRITE_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasSprite));
        guard.add(lFallback);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new TypeInsnNode(Opcodes.NEW, QUAD_BOUNDS));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, QUAD_BOUNDS, "<init>", "(IIII)V", false));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lHasSprite);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        mn.instructions.insertBefore(a0, guard);
        return true;
    }

    // 5. Copycats ModelBlockRendererMixin.beforeColor ->
    //    if (quad == null || quad.materialInfo() == null) return; (reusing existing F_SAME return label!)
    static boolean patchCopycatsBeforeColor(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "beforeColor", COPYCAT_BEFORE_COLOR_DESC);
        AbstractInsnNode a0 = firstReal(mn.instructions);
        if (a0 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
            AbstractInsnNode a1 = nextReal(a0);
            if (a1 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                return false; // Already patched
            }
        }
        if (a0 == null) {
            throw new IllegalStateException("Empty Copycats ModelBlockRendererMixin.beforeColor");
        }

        // Find the existing IFEQ target label right before RETURN (which already has F_SAME)
        LabelNode retLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                AbstractInsnNode targetReal = nextReal(j.label);
                if (targetReal != null && targetReal.getOpcode() == Opcodes.RETURN) {
                    retLabel = j.label;
                    break;
                }
            }
        }
        if (retLabel == null) {
            throw new IllegalStateException("Could not find existing RETURN label in Copycats beforeColor");
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BAKED_QUAD, "materialInfo", "()" + MATERIAL_INFO_DESC, false));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
        mn.instructions.insertBefore(a0, guard);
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


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(
        dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".oalgo_tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)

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
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def resolve_targets(target: Path) -> list[tuple[Path, tuple[str, ...]]]:
    if target.is_dir():
        found: list[tuple[Path, tuple[str, ...]]] = []
        for jar_name, classes in JAR_TARGETS.items():
            cand = target / jar_name
            if cand.is_file():
                found.append((cand, classes))
        if not found:
            raise FileNotFoundError(f"No matching target JARs found in {target}")
        return found

    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")

    if target.name in JAR_TARGETS:
        return [(target, JAR_TARGETS[target.name])]

    # Fallback: detect by class presence inside JAR
    with zipfile.ZipFile(target, "r") as zf:
        names = set(zf.namelist())
    matched: list[str] = []
    for classes in JAR_TARGETS.values():
        for cls in classes:
            if cls in names:
                matched.append(cls)
    if not matched:
        raise ValueError(f"JAR {target} contains none of the expected target classes")
    return [(target, tuple(matched))]


def run_patch(target: Path, apply: bool, asm_dir: str | None) -> int:
    work = resolve_targets(target)
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    any_pending = False
    with tempfile.TemporaryDirectory(prefix="oalgo_bq_guards_") as td:
        wd = Path(td)
        src = wd / "PatchBakedQuadNullMaterialGuards.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
        run_cp = f"{wd}{os.pathsep}{asm_cp}"

        for idx, (jar_path, classes) in enumerate(work):
            in_dir = wd / f"in_{idx}"
            out_dir = wd / f"out_{idx}"
            in_dir.mkdir()
            out_dir.mkdir()

            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for rel in classes:
                    if rel not in names:
                        print(f"[ERR] Missing {rel} in {jar_path}", file=sys.stderr)
                        return 2
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))

            cls_args = [rel[:-6] for rel in classes]
            mode = "apply" if apply else "check"
            proc = subprocess.run(
                [java_exe, "-cp", run_cp, "PatchBakedQuadNullMaterialGuards", mode, str(in_dir), str(out_dir), *cls_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.stdout.strip():
                print(f"[{jar_path.name}] {proc.stdout.strip()}")
            if proc.stderr.strip():
                print(proc.stderr.strip(), file=sys.stderr)

            if not apply:
                if proc.returncode == 1:
                    any_pending = True
                elif proc.returncode != 0:
                    return 2
                continue

            if proc.returncode != 0:
                return 2

            replacements: dict[str, bytes] = {}
            for rel in classes:
                out_cls = out_dir / rel
                if out_cls.is_file():
                    replacements[rel] = out_cls.read_bytes()

            if not replacements:
                print(f"[ALREADY_PATCHED] {jar_path} (sha256={sha256_file(jar_path)})")
                continue

            rewrite_jar(jar_path, replacements)

            # Post-apply verification pass on written JAR
            with zipfile.ZipFile(jar_path, "r") as zf:
                for rel in classes:
                    (in_dir / rel).write_bytes(zf.read(rel))
            chk = subprocess.run(
                [java_exe, "-cp", run_cp, "PatchBakedQuadNullMaterialGuards", "check", str(in_dir), str(out_dir), *cls_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if chk.returncode != 0:
                print(f"[ERR] Post-apply check failed for {jar_path}: {chk.stdout} {chk.stderr}", file=sys.stderr)
                return 2

            print(f"[PATCHED] {jar_path} ({len(replacements)} class(es), sha256={sha256_file(jar_path)})")

    return 1 if any_pending else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent ASM patcher adding BakedQuad.materialInfo() null-guards to Sable, MoreCulling & Copycats."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check (0=patched, 1=unpatched, 2=error)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch in place atomically (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    args = parser.parse_args(argv)

    try:
        return run_patch(Path(args.check or args.apply), apply=bool(args.apply), asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
