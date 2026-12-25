#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ImmersiveEngineering-Suite-26.4.jar.

Fixes all 156 `immersiveengineering:basic_split` multiblock & multi-part models
(Metal Press, Crusher, Arc Furnace, Diesel Generator, Refinery, Mixer, Assembler,
Excavator, Coke Oven, Blast Furnace, Alloy Kiln, Cloche, Bottling Machine, Posts,
Transformers, etc.) rendering garbled/duplicated overlapping full multiblocks on
every block cell.

Root cause:
  In the MC 26.4 port of Immersive Engineering, `UnbakedSplitModel` implements
  `UnbakedModel` and its `geometry()` lambda simply bakes the entire unsplit
  `baseModel` (e.g. `metal_press.obj` or `crusher.obj`) into a single flat
  `QuadCollection`. `BakedBasicSplitModel` and `BakedDynamicSplitModel` are never
  instantiated anywhere in the JAR (0 call sites). Consequently, every single
  block of every multiblock renders the entire full multiblock shifted by 1 block
  (e.g. 7 overlapping Metal Presses and 38 overlapping Crushers).

Fix:
  1. `UnbakedSplitModel`:
     - Adds `public static final Map OALGO_SPLIT_META` (synchronized IdentityHashMap).
     - Routes `geometry` baking through `oalgo$bakeSplit(...)`, which bakes
       `baseModel` with `BlockModelRotation.IDENTITY` (unrotated canonical space
       aligned with `split_parts` coordinates), optionally bakes `GeneralIEOBJModel`
       for `dynamic=true` `IEOBJModel` inner models, and records
       `{parts, origModelState, size, dynModel}` keyed by the returned `QuadCollection`.
  2. `BakedBasicSplitModel`:
     - Directly guards `getQuads(...)` to return `ImmutableList.of()` when
       `side != null && offset != null` (preventing 7x quad duplication inside
       `CompositeBakedModel.collectParts`).
  3. `ClientProxy`:
     - Adds `@SubscribeEvent public static void oalgo$wrapSplitModels(ModelEvent.ModifyBakingResult)`
       which finds every baked `BlockStateModel` whose single `SimpleModelWrapper`
       matches `UnbakedSplitModel.OALGO_SPLIT_META`, wraps it in `BakedDynamicSplitModel`
       (when `dynModel instanceof GeneralIEOBJModel`) or `BakedBasicSplitModel`,
       updates `blockStateModels`, and clears `OALGO_SPLIT_META`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, explicit `F_NEW` frames,
`ClassWriter.COMPUTE_MAXS` — never `COMPUTE_FRAMES` — plus `CheckClassAdapter`
and `BasicVerifier`).

Usage:
  python port/tools/patch_w3_ie_split_models_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_ie_split_models_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_ie_split_models_26_4.py --self-test <jar>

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
    "blusunrize/immersiveengineering/client/models/split/UnbakedSplitModel.class",
    "blusunrize/immersiveengineering/client/models/split/BakedBasicSplitModel.class",
    "blusunrize/immersiveengineering/client/ClientProxy.class",
)

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchIeSplitModels {
    static final String UNBAKED = "blusunrize/immersiveengineering/client/models/split/UnbakedSplitModel";
    static final String BAKED_BASIC = "blusunrize/immersiveengineering/client/models/split/BakedBasicSplitModel";
    static final String BAKED_DYNAMIC = "blusunrize/immersiveengineering/client/models/split/BakedDynamicSplitModel";
    static final String ABSTRACT_SPLIT = "blusunrize/immersiveengineering/client/models/split/AbstractSplitModel";
    static final String CLIENT_PROXY = "blusunrize/immersiveengineering/client/ClientProxy";
    static final String IE_OBJ = "blusunrize/immersiveengineering/client/models/obj/IEOBJModel";
    static final String GEN_IE_OBJ = "blusunrize/immersiveengineering/client/models/obj/GeneralIEOBJModel";
    static final String CACHE_KEY_PROV = "blusunrize/immersiveengineering/api/client/ICacheKeyProvider";

    static final String META_FIELD = "OALGO_SPLIT_META";
    static final String BAKE_HELPER = "oalgo$bakeSplit";
    static final String BAKE_DESC =
        "(L" + UNBAKED + ";"
        + "Lnet/minecraft/client/resources/model/sprite/TextureSlots;"
        + "Lnet/minecraft/client/resources/model/ModelBaker;"
        + "Lnet/minecraft/client/renderer/block/dispatch/ModelState;"
        + "Lnet/minecraft/client/resources/model/ModelDebugName;"
        + "Lnet/minecraft/util/context/ContextMap;)"
        + "Lnet/minecraft/client/resources/model/geometry/QuadCollection;";
    static final String WRAP_METHOD = "oalgo$wrapSplitModels";
    static final String WRAP_DESC = "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V";
    static final String GUARD_MARKER = "oalgo$sideGuarded";

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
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

    static byte[] patchUnbaked(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readCn(raw);
        boolean patched = hasField(cn, META_FIELD) && findMethod(cn, BAKE_HELPER, BAKE_DESC) != null;
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        // 1. Add static field OALGO_SPLIT_META
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            META_FIELD, "Ljava/util/Map;", null, null));

        // 2. Initialize OALGO_SPLIT_META in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList initMap = new InsnList();
        initMap.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        initMap.add(new InsnNode(Opcodes.DUP));
        initMap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        initMap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
            "(Ljava/util/Map;)Ljava/util/Map;", false));
        initMap.add(new FieldInsnNode(Opcodes.PUTSTATIC, UNBAKED, META_FIELD, "Ljava/util/Map;"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initMap);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insertBefore(clinit.instructions.getFirst(), initMap);
        }

        // Grab the existing debugName InvokeDynamic from lambda$new$0 so we reuse lambda$new$1 cleanly
        MethodNode oldLam = findMethod(cn, "lambda$new$0", null);
        if (oldLam == null) throw new IllegalStateException("Missing lambda$new$0 in UnbakedSplitModel");
        InvokeDynamicInsnNode debugNameIndy = null;
        for (AbstractInsnNode n : oldLam.instructions) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("debugName")) {
                debugNameIndy = indy;
                break;
            }
        }
        if (debugNameIndy == null) throw new IllegalStateException("Missing debugName indy in UnbakedSplitModel.lambda$new$0");

        // 3. Add public static QuadCollection oalgo$bakeSplit(self, slots, baker, state, debugName, ctx)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            BAKE_HELPER, BAKE_DESC, null, null);
        InsnList il = helper.instructions;
        // ResolvedModel resolved = baker.resolveInlineModel(self.baseModel, lambda$new$1(debugName))
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); // baker
        il.add(new VarInsnNode(Opcodes.ALOAD, 0)); // self
        il.add(new FieldInsnNode(Opcodes.GETFIELD, UNBAKED, "baseModel", "Lnet/minecraft/client/resources/model/UnbakedModel;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); // debugName
        il.add(new InvokeDynamicInsnNode(debugNameIndy.name, debugNameIndy.desc, debugNameIndy.bsm, debugNameIndy.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/minecraft/client/resources/model/ModelBaker", "resolveInlineModel",
            "(Lnet/minecraft/client/resources/model/UnbakedModel;Lnet/minecraft/client/resources/model/ModelDebugName;)"
            + "Lnet/minecraft/client/resources/model/ResolvedModel;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // resolved

        // TextureSlots topSlots = resolved.getTopTextureSlots()
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/minecraft/client/resources/model/ResolvedModel", "getTopTextureSlots",
            "()Lnet/minecraft/client/resources/model/sprite/TextureSlots;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // topSlots

        // QuadCollection qc = resolved.bakeTopGeometry(topSlots, baker, BlockModelRotation.IDENTITY)
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/minecraft/client/renderer/block/dispatch/BlockModelRotation", "IDENTITY",
            "Lnet/minecraft/client/renderer/block/dispatch/BlockModelRotation;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/minecraft/client/resources/model/ResolvedModel", "bakeTopGeometry",
            "(Lnet/minecraft/client/resources/model/sprite/TextureSlots;"
            + "Lnet/minecraft/client/resources/model/ModelBaker;"
            + "Lnet/minecraft/client/renderer/block/dispatch/ModelState;)"
            + "Lnet/minecraft/client/resources/model/geometry/QuadCollection;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // qc

        // Object dynModel = null;
        // if (self.dynamic && self.baseModel instanceof IEOBJModel) {
        //     dynModel = ((IEOBJModel) self.baseModel).bakeGeneralModel(topSlots, baker, BlockModelRotation.IDENTITY, debugName);
        // }
        LabelNode lNoDyn = new LabelNode();
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9)); // dynModel
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, UNBAKED, "dynamic", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNoDyn));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, UNBAKED, "baseModel", "Lnet/minecraft/client/resources/model/UnbakedModel;"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, IE_OBJ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNoDyn));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, UNBAKED, "baseModel", "Lnet/minecraft/client/resources/model/UnbakedModel;"));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IE_OBJ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7)); // topSlots
        il.add(new VarInsnNode(Opcodes.ALOAD, 2)); // baker
        il.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/minecraft/client/renderer/block/dispatch/BlockModelRotation", "IDENTITY",
            "Lnet/minecraft/client/renderer/block/dispatch/BlockModelRotation;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4)); // debugName
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IE_OBJ, "bakeGeneralModel",
            "(Lnet/minecraft/client/resources/model/sprite/TextureSlots;"
            + "Lnet/minecraft/client/resources/model/ModelBaker;"
            + "Lnet/minecraft/client/renderer/block/dispatch/ModelState;"
            + "Lnet/minecraft/client/resources/model/ModelDebugName;)L" + GEN_IE_OBJ + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(lNoDyn);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{
            UNBAKED,
            "net/minecraft/client/resources/model/sprite/TextureSlots",
            "net/minecraft/client/resources/model/ModelBaker",
            "net/minecraft/client/renderer/block/dispatch/ModelState",
            "net/minecraft/client/resources/model/ModelDebugName",
            "net/minecraft/util/context/ContextMap",
            "net/minecraft/client/resources/model/ResolvedModel",
            "net/minecraft/client/resources/model/sprite/TextureSlots",
            "net/minecraft/client/resources/model/geometry/QuadCollection",
            "java/lang/Object"
        }, 0, new Object[0]));

        // OALGO_SPLIT_META.put(qc, new Object[]{self.parts, state, self.size, dynModel})
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UNBAKED, META_FIELD, "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8)); // qc
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, UNBAKED, "parts", "Ljava/util/Set;"));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3)); // original ModelState!
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, UNBAKED, "size", "Lnet/minecraft/core/Vec3i;"));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9)); // dynModel
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // 4. Rewire <init> invokedynamic bake(baseModel) -> bake(this) calling oalgo$bakeSplit
        MethodNode ctor = findMethod(cn, "<init>", null);
        if (ctor == null) throw new IllegalStateException("Missing <init> in UnbakedSplitModel");
        boolean rewired = false;
        for (AbstractInsnNode n : ctor.instructions) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("bake")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (!(prev instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ALOAD)) {
                    throw new IllegalStateException("Expected ALOAD before bake indy in UnbakedSplitModel.<init>");
                }
                ctor.instructions.set(prev, new VarInsnNode(Opcodes.ALOAD, 0));
                Object[] newArgs = Arrays.copyOf(indy.bsmArgs, indy.bsmArgs.length);
                newArgs[1] = new Handle(Opcodes.H_INVOKESTATIC, UNBAKED, BAKE_HELPER, BAKE_DESC, false);
                InvokeDynamicInsnNode newIndy = new InvokeDynamicInsnNode(
                    indy.name,
                    "(L" + UNBAKED + ";)Lnet/neoforged/neoforge/client/model/ExtendedUnbakedGeometry;",
                    indy.bsm,
                    newArgs);
                ctor.instructions.set(n, newIndy);
                rewired = true;
                break;
            }
        }
        if (!rewired) throw new IllegalStateException("Could not find bake invokedynamic in UnbakedSplitModel.<init>");

        return writeAndVerify(cn);
    }

    static byte[] patchBakedBasic(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readCn(raw);
        boolean patched = findMethod(cn, GUARD_MARKER, "()Z") != null;
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode gq = findMethod(cn, "getQuads",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;"
            + "Lnet/minecraft/util/RandomSource;Lnet/neoforged/neoforge/model/data/ModelData;"
            + "Lnet/minecraft/client/renderer/rendertype/RenderType;)Ljava/util/List;");
        if (gq == null) throw new IllegalStateException("Missing getQuads in BakedBasicSplitModel");

        // Find `aload 6; ifnull L_SUPER` and insert `if (side != null) return ImmutableList.of();` right after ifnull
        boolean inserted = false;
        for (AbstractInsnNode n : gq.instructions) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                LabelNode lKeep = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 2)); // Direction side
                g.add(new JumpInsnNode(Opcodes.IFNULL, lKeep));
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "com/google/common/collect/ImmutableList", "of",
                    "()Lcom/google/common/collect/ImmutableList;", false));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(lKeep);
                g.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                    BAKED_BASIC,
                    "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/core/Direction",
                    "net/minecraft/util/RandomSource",
                    "net/neoforged/neoforge/model/data/ModelData",
                    "net/minecraft/client/renderer/rendertype/RenderType",
                    "net/minecraft/core/BlockPos"
                }, 0, new Object[0]));
                gq.instructions.insert(j, g);
                inserted = true;
                break;
            }
        }
        if (!inserted) throw new IllegalStateException("IFNULL offset check not found in BakedBasicSplitModel.getQuads");

        MethodNode mk = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, GUARD_MARKER, "()Z", null, null);
        mk.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mk.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mk);

        return writeAndVerify(cn);
    }

    static boolean hasSingleVariantGuard(MethodNode mn) {
        if (mn == null || mn.instructions == null) return false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof TypeInsnNode tn
                    && tn.getOpcode() == Opcodes.INSTANCEOF
                    && tn.desc.equals("net/minecraft/client/renderer/block/dispatch/SingleVariant")) {
                return true;
            }
        }
        return false;
    }

    static byte[] patchClientProxy(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = readCn(raw);
        MethodNode existing = findMethod(cn, WRAP_METHOD, WRAP_DESC);
        boolean patched = existing != null && hasSingleVariantGuard(existing);
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;
        if (existing != null) cn.methods.remove(existing);

        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            WRAP_METHOD, WRAP_DESC, null, null);
        mn.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true).visitEnd();

        // Locals:
        // 0: event (ModifyBakingResult)
        // 1: models (Map<BlockState, BlockStateModel>)
        // 2: updates (HashMap)
        // 3: rand (RandomSource)
        // 4: partBuf (ArrayList)
        // 5: it (Iterator)
        // 6: entry (Map$Entry)
        // 7: model (BlockStateModel)
        // 8: p0 (Object)
        // 9: meta (Object[])
        // 10: wrapped (BlockStateModel)
        InsnList il = mn.instructions;
        LabelNode lNotEmpty = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UNBAKED, META_FIELD, "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lNotEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult"
        }, 0, new Object[0]));

        // Map models = event.getBakingResult().blockStateModels();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult", "getBakingResult",
            "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/ModelBakery$BakingResult", "blockStateModels",
            "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Map updates = new HashMap();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // RandomSource rand = RandomSource.create(42L);
        il.add(new LdcInsnNode(42L));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/minecraft/util/RandomSource", "create", "(J)Lnet/minecraft/util/RandomSource;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // List partBuf = new ArrayList();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Iterator it = models.entrySet().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        Object[] loopLocals = new Object[]{
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map",
            "java/util/Map",
            "net/minecraft/util/RandomSource",
            "java/util/List",
            "java/util/Iterator"
        };
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // Only inspect vanilla SingleVariant (never third-party BlockStateModels like FramedBlockStateModel,
        // whose collectParts(RandomSource, List) crashes if invoked before BlockModelShaper initialization).
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/renderer/block/dispatch/SingleVariant"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        // partBuf.clear(); model.collectParts(rand, partBuf);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/minecraft/client/renderer/block/dispatch/BlockStateModel", "collectParts",
            "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V", true));

        // if (partBuf.size() != 1) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lLoop));

        // Object p0 = partBuf.get(0); if (!(p0 instanceof SimpleModelWrapper)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        // Object[] meta = (Object[]) UnbakedSplitModel.OALGO_SPLIT_META.get(((SimpleModelWrapper) p0).quads());
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UNBAKED, META_FIELD, "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/SimpleModelWrapper", "quads",
            "()Lnet/minecraft/client/resources/model/geometry/QuadCollection;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        // if (meta[3] instanceof GeneralIEOBJModel) {
        //     wrapped = new BakedDynamicSplitModel((ICacheKeyProvider) meta[3], (Set) meta[0], (ModelState) meta[1], (Vec3i) meta[2]);
        // } else {
        //     wrapped = new BakedBasicSplitModel(model, (Set) meta[0], (ModelState) meta[1], (Vec3i) meta[2], ItemTransforms.NO_TRANSFORMS);
        // }
        LabelNode lBasic = new LabelNode();
        LabelNode lPut = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, GEN_IE_OBJ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBasic));

        il.add(new TypeInsnNode(Opcodes.NEW, BAKED_DYNAMIC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CACHE_KEY_PROV));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/ModelState"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Vec3i"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BAKED_DYNAMIC, "<init>",
            "(L" + CACHE_KEY_PROV + ";Ljava/util/Set;Lnet/minecraft/client/renderer/block/dispatch/ModelState;Lnet/minecraft/core/Vec3i;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPut));

        il.add(lBasic);
        il.add(new FrameNode(Opcodes.F_NEW, 10, new Object[]{
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map", "java/util/Map",
            "net/minecraft/util/RandomSource", "java/util/List", "java/util/Iterator",
            "java/util/Map$Entry",
            "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            "java/lang/Object", "[Ljava/lang/Object;"
        }, 0, new Object[0]));

        il.add(new TypeInsnNode(Opcodes.NEW, BAKED_BASIC));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/ModelState"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Vec3i"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/minecraft/client/resources/model/cuboid/ItemTransforms", "NO_TRANSFORMS",
            "Lnet/minecraft/client/resources/model/cuboid/ItemTransforms;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BAKED_BASIC, "<init>",
            "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;Ljava/util/Set;"
            + "Lnet/minecraft/client/renderer/block/dispatch/ModelState;Lnet/minecraft/core/Vec3i;"
            + "Lnet/minecraft/client/resources/model/cuboid/ItemTransforms;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(lPut);
        il.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map", "java/util/Map",
            "net/minecraft/util/RandomSource", "java/util/List", "java/util/Iterator",
            "java/util/Map$Entry",
            "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            "java/lang/Object", "[Ljava/lang/Object;",
            "net/minecraft/client/renderer/block/dispatch/BlockStateModel"
        }, 0, new Object[0]));

        // updates.put(entry.getKey(), wrapped);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));
        // if (!updates.isEmpty()) models.putAll(updates);
        LabelNode lClear = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClear));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putAll", "(Ljava/util/Map;)V", true));
        il.add(lClear);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));

        // UnbakedSplitModel.OALGO_SPLIT_META.clear();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UNBAKED, META_FIELD, "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(mn);
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        boolean checkOnly = mode.equals("check");
        int pending = 0;

        byte[] rUnbaked = Files.readAllBytes(inDir.resolve("UnbakedSplitModel.class"));
        byte[] uUnbaked = patchUnbaked(rUnbaked, checkOnly);
        if (uUnbaked != null) {
            pending++;
            if (!checkOnly) Files.write(outDir.resolve("UnbakedSplitModel.class"), uUnbaked);
        }

        byte[] rBasic = Files.readAllBytes(inDir.resolve("BakedBasicSplitModel.class"));
        byte[] uBasic = patchBakedBasic(rBasic, checkOnly);
        if (uBasic != null) {
            pending++;
            if (!checkOnly) Files.write(outDir.resolve("BakedBasicSplitModel.class"), uBasic);
        }

        byte[] rProxy = Files.readAllBytes(inDir.resolve("ClientProxy.class"));
        byte[] uProxy = patchClientProxy(rProxy, checkOnly);
        if (uProxy != null) {
            pending++;
            if (!checkOnly) Files.write(outDir.resolve("ClientProxy.class"), uProxy);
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
    with tempfile.TemporaryDirectory(prefix="patch_ie_split_") as td:
        tmp = Path(td)
        src = tmp / "PatchIeSplitModels.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            for entry in TARGETS:
                if entry not in zf.namelist():
                    raise FileNotFoundError(f"Missing {entry} in {jar_path.name}")
                (in_dir / Path(entry).name).write_bytes(zf.read(entry))

        cp_sep = ";" if sys.platform.startswith("win") else ":"
        compile_proc = subprocess.run(
            [javac_exe, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True, text=True,
        )
        if compile_proc.returncode != 0:
            print(compile_proc.stdout, file=sys.stderr)
            print(compile_proc.stderr, file=sys.stderr)
            return 2

        run_proc = subprocess.run(
            [java_exe, "-cp", f"{tmp}{cp_sep}{asm_cp}", "PatchIeSplitModels", mode, str(in_dir), str(out_dir)],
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
    with tempfile.TemporaryDirectory(prefix="selftest_ie_split_") as td:
        tmp = Path(td) / jar_path.name
        shutil.copy2(jar_path, tmp)
        if run_asm(tmp, "apply") != 0:
            return 2
        if run_asm(tmp, "check") != 0:
            return 2
        print("[SELF-TEST PASS] ImmersiveEngineering split-model patcher verified cleanly")
        return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Wire IE BakedBasicSplitModel / BakedDynamicSplitModel for all basic_split models")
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
