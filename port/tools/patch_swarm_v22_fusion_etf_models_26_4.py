#!/usr/bin/env python3
"""Deterministic ASM RAM-reduction & load-time patcher for Fusion (SuperMartijn642-Suite)
and ETF/EMF (ETF-EMF-Suite) on MC 26.4 / NeoForge 26.4.

Targets (--target):
  supermartijn642  SuperMartijn642-Suite-26.4.jar (preserves PR #344 TrashCanResourceHandlers):
                   1. SingleVariantMixin.bake: caches baked Fusion BlockStateModels per reload via
                      a lock-free per-ModelBaker ConcurrentHashMap (get -> bake -> putIfAbsent,
                      ZERO re-entrant ModelBaker.compute / computeIfAbsent calls), deduplicating
                      ~36.3% duplicate (modelLocation, modelState) variants across 62.7K
                      Rechiseled/Fusion states without deadlocking or Recursive update exceptions.
                   2. ConnectingTextureType + OalgoConnectingQuadProcessor: replaces the 10-object
                      per-quad closure graph (~450 B/quad: ConnectingTextureType$1, eager quadCopy
                      MutableQuadImpl, BlockStateQuadProcessor[], AtomicReferenceArray+Object[],
                      BitSet+long[], byte[], 2 lambdas, QuadPredicatesKey) with a single 32-byte
                      OalgoConnectingQuadProcessor referencing interned SharedTileMeta &
                      QuadPredicatesKey, lazily allocating subQuads only if actually rendered in-world
                      and reconstructing unpermuted tile quads via TextureOrientation.applyInverseVertexPermutation.
                   3. MutableQuadImpl: lazily allocates int[4] bakedNormals and int[4] bakedColors
                      only when mutated away from BakedNormals.UNSPECIFIED / BakedColors.DEFAULT
                      (saves 64 B per retained MutableQuadImpl).
                   4. SimpleModelType.bakeBlockStateModel: compacts the 7 per-face List buckets via
                      Collections.emptyList() / List.copyOf(), removing oversized ArrayList[10] arrays.
                   5. ModelManagerMixin / ModelBakeryMixin / FusionBlockModelData: clears temporary
                      blockItemAtlasSprites and intern maps after model baking completes (with null
                      guard in isFusionTexture()).

  etf              ETF-EMF-Suite-26.4.jar:
                   1. EMFResourceCaching: makes isPopulated volatile with synchronized population and
                      adds O(1) negative-cache short-circuit for emf/cem/ and optifine/cem/ misses.
                   2. ETFManager: synchronizes lazy getInstance() and resets OalgoEtfResourceIndex
                      on resetInstance().
                   3. ETFDirectory: thread-safe ConcurrentHashMap cache + O(1) pre-indexed lookup
                      for etf/random, optifine/random, and optifine/mob directories.
                   4. ETFTexture: O(1) pre-indexed fast-reject guards for _blink/_blink2,
                      emissive suffixes, and _enchant before scanning all 207 resource packs.
                   5. ETFUtils2: O(1) pack-order index map for returnNameOfHighestPackFromThese*.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

SM642_MODIFIED_CLASSES = (
    "com/supermartijn642/fusion/mixin/SingleVariantMixin.class",
    "com/supermartijn642/fusion/model/custom/quad/MutableQuadImpl.class",
    "com/supermartijn642/fusion/texture/types/connecting/ConnectingTextureType.class",
    "com/supermartijn642/fusion/texture/types/connecting/ConnectingTextureType$QuadPredicatesKey.class",
    "com/supermartijn642/fusion/texture/types/connecting/ConnectingTextureType$TileQuad.class",
    "com/supermartijn642/fusion/model/SimpleModelType.class",
    "com/supermartijn642/fusion/model/FusionBlockModelData.class",
    "com/supermartijn642/fusion/mixin/ModelManagerMixin.class",
    "com/supermartijn642/fusion/mixin/ModelBakeryMixin.class",
)

SM642_ADDED_CLASSES = (
    "com/supermartijn642/fusion/model/OalgoFusionBakeCache.class",
    "com/supermartijn642/fusion/model/OalgoFusionBakeCache$Key.class",
    "com/supermartijn642/fusion/model/OalgoFusionBakeCache$FalsePredicate.class",
    "com/supermartijn642/fusion/texture/types/connecting/OalgoConnectingQuadProcessor.class",
    "com/supermartijn642/fusion/texture/types/connecting/OalgoConnectingQuadProcessor$SharedTileMeta.class",
    "com/supermartijn642/fusion/texture/types/connecting/OalgoConnectingQuadProcessor$MetaKey.class",
    "com/supermartijn642/fusion/texture/types/connecting/OalgoConnectingQuadProcessor$SurroundingSupplier.class",
    "com/supermartijn642/fusion/texture/types/connecting/OalgoConnectingQuadProcessor$PiecedCopyTransform.class",
)

ETF_MODIFIED_CLASSES = (
    "traben/entity_model_features/utils/EMFResourceCaching.class",
    "traben/entity_texture_features/features/ETFManager.class",
    "traben/entity_texture_features/features/texture_handlers/ETFDirectory.class",
    "traben/entity_texture_features/features/texture_handlers/ETFTexture.class",
    "traben/entity_texture_features/utils/ETFUtils2.class",
)

ETF_ADDED_CLASSES = (
    "traben/entity_texture_features/features/texture_handlers/OalgoEtfResourceIndex.class",
    "traben/entity_texture_features/features/texture_handlers/OalgoEtfResourceIndex$AllSelector.class",
    "traben/entity_texture_features/features/texture_handlers/OalgoEtfResourceIndex$SpecialTextureSelector.class",
)

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class FusionEtfOptPatcher implements Opcodes {
    // Minecraft / NeoForge types
    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String MODEL_BAKER = "net/minecraft/client/resources/model/ModelBaker";
    private static final String SHARED_OP_KEY = "net/minecraft/client/resources/model/ModelBaker$SharedOperationKey";
    private static final String RESOLVED_MODEL = "net/minecraft/client/resources/model/ResolvedModel";
    private static final String UNBAKED_MODEL = "net/minecraft/client/resources/model/UnbakedModel";
    private static final String BLOCK_STATE_MODEL = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    private static final String SINGLE_VARIANT_UNBAKED = "net/minecraft/client/renderer/block/dispatch/SingleVariant$Unbaked";
    private static final String VARIANT = "net/minecraft/client/renderer/block/dispatch/Variant";
    private static final String SIMPLE_MODEL_STATE = "net/minecraft/client/renderer/block/dispatch/Variant$SimpleModelState";
    private static final String MODEL_STATE = "net/minecraft/client/renderer/block/dispatch/ModelState";
    private static final String BLOCK_AND_TINT_GETTER = "net/minecraft/client/renderer/block/BlockAndTintGetter";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    private static final String BAKED_QUAD = "net/minecraft/client/resources/model/geometry/BakedQuad";
    private static final String BAKED_NORMALS = "net/neoforged/neoforge/client/model/quad/BakedNormals";
    private static final String BAKED_COLORS = "net/neoforged/neoforge/client/model/quad/BakedColors";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    private static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";
    private static final String RES_SELECTOR = "net/minecraft/server/packs/resources/ResourceManager$Selector";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";

    // Fusion types
    private static final String FUSION_SINGLE_MIXIN = "com/supermartijn642/fusion/mixin/SingleVariantMixin";
    private static final String FUSION_MODEL_MGR_MIXIN = "com/supermartijn642/fusion/mixin/ModelManagerMixin";
    private static final String FUSION_MODEL_BAKERY_MIXIN = "com/supermartijn642/fusion/mixin/ModelBakeryMixin";
    private static final String FUSION_BLOCK_DATA = "com/supermartijn642/fusion/model/FusionBlockModelData";
    private static final String FUSION_UNTYPED = "com/supermartijn642/fusion/api/model/custom/UntypedModelInstance";
    private static final String FUSION_SIMPLE_TYPE = "com/supermartijn642/fusion/model/SimpleModelType";
    private static final String FUSION_BASE_QUADS = "com/supermartijn642/fusion/model/types/base/BaseBlockStateModel$Quads";
    private static final String FUSION_MQUAD = "com/supermartijn642/fusion/model/custom/quad/MutableQuadImpl";
    private static final String FUSION_MQUAD_API = "com/supermartijn642/fusion/api/model/custom/quad/MutableQuad";
    private static final String FUSION_QUAD_ACCESS = "com/supermartijn642/fusion/api/model/custom/quad/QuadAccess";
    private static final String FUSION_EMITTABLE = "com/supermartijn642/fusion/api/model/custom/quad/EmittableQuad";
    private static final String FUSION_POPPER = "com/supermartijn642/fusion/api/model/custom/quad/EmittableQuad$Popper";
    private static final String FUSION_TRANSFORM = "com/supermartijn642/fusion/api/model/custom/quad/EmittableQuad$Transform";
    private static final String FUSION_CONN_TYPE = "com/supermartijn642/fusion/texture/types/connecting/ConnectingTextureType";
    private static final String FUSION_QPK = FUSION_CONN_TYPE + "$QuadPredicatesKey";
    private static final String FUSION_TILE_QUAD = FUSION_CONN_TYPE + "$TileQuad";
    private static final String FUSION_ORIENT = "com/supermartijn642/fusion/texture/types/connecting/TextureOrientation";
    private static final String FUSION_CONNS = "com/supermartijn642/fusion/texture/types/connecting/TextureConnections";
    private static final String FUSION_SURR = "com/supermartijn642/fusion/texture/types/connecting/SurroundingBlockCache";
    private static final String FUSION_LAYOUT = "com/supermartijn642/fusion/texture/types/connecting/layouts/ConnectingTextureLayoutHandler";
    private static final String FUSION_TILE_EMITTER = FUSION_LAYOUT + "$TileEmitter";
    private static final String FUSION_CONN_PRED = "com/supermartijn642/fusion/api/texture/types/connecting/predicates/ConnectionPredicate";
    private static final String FUSION_QUAD_PROC = "com/supermartijn642/fusion/api/texture/custom/BlockStateQuadProcessor";
    private static final String FUSION_SPRITE_INST = "com/supermartijn642/fusion/api/texture/custom/SpriteInstance";
    private static final String FUSION_TEX_INST = "com/supermartijn642/fusion/api/texture/custom/TextureInstance";
    private static final String FUSION_TEX_TYPE = "com/supermartijn642/fusion/api/texture/TextureType";
    private static final String FUSION_DEF_TEX = "com/supermartijn642/fusion/api/texture/DefaultTextureTypes";
    private static final String FUSION_SPRITE_HELPER = "com/supermartijn642/fusion/api/texture/SpriteHelper";
    private static final String FUSION_PROP = "com/supermartijn642/fusion/api/util/Property";
    private static final String FUSION_PROP_STORE = "com/supermartijn642/fusion/api/util/PropertyStore";
    private static final String FUSION_PAIR = "com/supermartijn642/fusion/api/util/Pair";
    private static final String FUSION_TRIPLE = "com/supermartijn642/fusion/util/Triple";

    // New Fusion helper classes
    private static final String OALGO_BAKE_CACHE = "com/supermartijn642/fusion/model/OalgoFusionBakeCache";
    private static final String OALGO_BAKE_KEY = OALGO_BAKE_CACHE + "$Key";
    private static final String OALGO_FALSE_PRED = OALGO_BAKE_CACHE + "$FalsePredicate";
    private static final String OALGO_CONN_PROC = "com/supermartijn642/fusion/texture/types/connecting/OalgoConnectingQuadProcessor";
    private static final String OALGO_TILE_META = OALGO_CONN_PROC + "$SharedTileMeta";
    private static final String OALGO_META_KEY = OALGO_CONN_PROC + "$MetaKey";
    private static final String OALGO_SURR_SUP = OALGO_CONN_PROC + "$SurroundingSupplier";
    private static final String OALGO_PIECED_XFORM = OALGO_CONN_PROC + "$PiecedCopyTransform";

    // ETF / EMF types
    private static final String EMF_CACHE = "traben/entity_model_features/utils/EMFResourceCaching";
    private static final String ETF_MGR = "traben/entity_texture_features/features/ETFManager";
    private static final String ETF_DIR = "traben/entity_texture_features/features/texture_handlers/ETFDirectory";
    private static final String ETF_TEX = "traben/entity_texture_features/features/texture_handlers/ETFTexture";
    private static final String ETF_UTILS2 = "traben/entity_texture_features/utils/ETFUtils2";
    private static final String OALGO_ETF_IDX = "traben/entity_texture_features/features/texture_handlers/OalgoEtfResourceIndex";
    private static final String OALGO_ETF_ALL_SEL = OALGO_ETF_IDX + "$AllSelector";
    private static final String OALGO_ETF_SPEC_SEL = OALGO_ETF_IDX + "$SpecialTextureSelector";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: FusionEtfOptPatcher <supermartijn642|etf> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        boolean pending;
        if ("supermartijn642".equals(target)) {
            pending = patchSuperMartijn642(dir, apply);
        } else if ("etf".equals(target)) {
            pending = patchEtf(dir, apply);
        } else {
            System.err.println("Unknown target: " + target);
            System.exit(2);
            return;
        }
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(path.getParent());
        Files.write(path, cw.toByteArray());
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static FieldNode requireField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name);
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFieldRef(MethodNode mn, int opcode, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == opcode
                    && owner.equals(fi.owner)
                    && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // TARGET 1: SuperMartijn642-Suite (Fusion)
    // =========================================================================

    private static boolean patchSuperMartijn642(Path dir, boolean apply) throws IOException {
        ClassNode cnSingle = readClass(dir.resolve(FUSION_SINGLE_MIXIN + ".class"));
        ClassNode cnMQuad = readClass(dir.resolve(FUSION_MQUAD + ".class"));
        ClassNode cnConn = readClass(dir.resolve(FUSION_CONN_TYPE + ".class"));
        ClassNode cnQpk = readClass(dir.resolve(FUSION_QPK + ".class"));
        ClassNode cnTq = readClass(dir.resolve(FUSION_TILE_QUAD + ".class"));
        ClassNode cnSimple = readClass(dir.resolve(FUSION_SIMPLE_TYPE + ".class"));
        ClassNode cnBlockData = readClass(dir.resolve(FUSION_BLOCK_DATA + ".class"));
        ClassNode cnMgrMixin = readClass(dir.resolve(FUSION_MODEL_MGR_MIXIN + ".class"));
        ClassNode cnBakeryMixin = readClass(dir.resolve(FUSION_MODEL_BAKERY_MIXIN + ".class"));

        MethodNode mSingleBake = requireMethod(cnSingle, "bake", "(L" + MODEL_BAKER + ";L" + CIR + ";)V");
        MethodNode mMQuadInit = requireMethod(cnMQuad, "<init>", "()V");
        MethodNode mConnInit = requireMethod(cnConn, "initializeBlockStateModelQuad",
                "(L" + FUSION_MQUAD_API + ";L" + FUSION_SPRITE_INST
                + ";Lcom/supermartijn642/fusion/texture/types/connecting/StitchedConnectingTextureData;L"
                + FUSION_PROP_STORE + ";)L" + FUSION_QUAD_PROC + ";");
        MethodNode mSimpleBake = requireMethod(cnSimple, "bakeBlockStateModel",
                "(Lcom/supermartijn642/fusion/api/model/custom/BlockStateModelBakingContext;"
                + "Lcom/supermartijn642/fusion/api/model/custom/ModelStack;Ljava/lang/Object;)L"
                + BLOCK_STATE_MODEL + ";");
        MethodNode mIsFusionTex = requireMethod(cnBlockData, "isFusionTexture", "()Ljava/util/function/Predicate;");
        MethodNode mCaptureSprites = requireMethod(cnMgrMixin, "captureBlockItemSprites",
                "(Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;"
                + "Lnet/minecraft/client/renderer/texture/SpriteLoader$Preparations;"
                + "Lnet/minecraft/client/resources/model/ModelBakery;"
                + "Lnet/minecraft/client/renderer/block/LoadedBlockModels;"
                + "Lit/unimi/dsi/fastutil/objects/Object2IntMap;"
                + "Lnet/minecraft/client/model/geom/EntityModelSet;"
                + "Ljava/util/concurrent/Executor;"
                + "Lnet/neoforged/neoforge/client/entity/animation/json/AnimationLoader$PendingAnimations;"
                + "L" + CIR + ";)V");
        MethodNode mOverlayLambda = requireMethod(cnBakeryMixin, "lambda$applyBlockModelOverlays$0",
                "(Lnet/minecraft/client/resources/model/sprite/MaterialBaker;"
                + "Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;)"
                + "Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;");

        boolean singleDone = hasMethodCall(mSingleBake, OALGO_BAKE_CACHE, "bakeCached",
                "(L" + MODEL_BAKER + ";L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)L" + BLOCK_STATE_MODEL + ";");
        boolean mquadDone = hasMethodCall(requireMethod(cnMQuad, "neoNormal", "(IFFF)L" + FUSION_MQUAD_API + ";"),
                FUSION_MQUAD, "oalgoEnsureNormals", "()[I");
        boolean connDone = hasMethodCall(mConnInit, OALGO_CONN_PROC, "tryCreateFast",
                "(L" + FUSION_MQUAD_API + ";L" + FUSION_SPRITE_INST + ";L" + FUSION_CONN_PRED
                + ";L" + FUSION_ORIENT + ";L" + FUSION_QPK + ";L" + FUSION_LAYOUT
                + ";ZLjava/util/List;)L" + FUSION_QUAD_PROC + ";");
        boolean simpleDone = hasMethodCall(mSimpleBake, OALGO_BAKE_CACHE, "compactQuadLists",
                "([Ljava/util/List;)[Ljava/util/List;");
        boolean isFusionDone = hasFieldRef(mIsFusionTex, GETSTATIC, OALGO_BAKE_CACHE, "FALSE_PREDICATE");
        boolean mgrDone = hasMethodCall(mCaptureSprites, OALGO_CONN_PROC, "clearTransientCaches", "()V");
        boolean bakeryDone = hasMethodCall(mOverlayLambda, OALGO_CONN_PROC, "clearTransientCaches", "()V");

        boolean helpersPresent = Files.isRegularFile(dir.resolve(OALGO_BAKE_CACHE + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_BAKE_KEY + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_FALSE_PRED + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_CONN_PROC + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_TILE_META + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_META_KEY + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_SURR_SUP + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_PIECED_XFORM + ".class"));

        boolean bakeCacheV2 = false;
        if (helpersPresent) {
            ClassNode cnCache = readClass(dir.resolve(OALGO_BAKE_CACHE + ".class"));
            ClassNode cnConnProc = readClass(dir.resolve(OALGO_CONN_PROC + ".class"));
            MethodNode mBakeCached = null;
            MethodNode mClearCache = null;
            for (MethodNode mn : cnCache.methods) {
                if ("bakeCached".equals(mn.name)) {
                    mBakeCached = mn;
                } else if ("clear".equals(mn.name) && "()V".equals(mn.desc)) {
                    mClearCache = mn;
                }
            }
            MethodNode mClearTrans = null;
            for (MethodNode mn : cnConnProc.methods) {
                if ("clearTransientCaches".equals(mn.name) && "()V".equals(mn.desc)) {
                    mClearTrans = mn;
                }
            }
            bakeCacheV2 = mBakeCached != null
                    && mClearCache != null
                    && !hasMethodCall(mBakeCached, MODEL_BAKER, "compute", "(L" + SHARED_OP_KEY + ";)Ljava/lang/Object;")
                    && hasMethodCall(mBakeCached, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")
                    && mClearTrans != null
                    && hasMethodCall(mClearTrans, OALGO_BAKE_CACHE, "clear", "()V");
        }

        boolean pending = !(singleDone && mquadDone && connDone && simpleDone
                && isFusionDone && mgrDone && bakeryDone && helpersPresent && bakeCacheV2);
        if (!apply || !pending) {
            return pending;
        }

        if (!singleDone) {
            patchSingleVariantMixin(mSingleBake);
        }
        if (!mquadDone) {
            patchMutableQuadImpl(cnMQuad, mMQuadInit);
        }
        if (!connDone) {
            widenConnectingMembers(cnConn, cnQpk, cnTq);
            patchConnectingInitialize(mConnInit);
        }
        if (!simpleDone) {
            patchSimpleModelType(mSimpleBake);
        }
        if (!isFusionDone) {
            patchFusionBlockModelData(mIsFusionTex);
        }
        if (!mgrDone) {
            patchModelManagerMixin(mCaptureSprites);
        }
        if (!bakeryDone) {
            patchModelBakeryMixin(mOverlayLambda);
        }

        writeClass(dir.resolve(FUSION_SINGLE_MIXIN + ".class"), cnSingle);
        writeClass(dir.resolve(FUSION_MQUAD + ".class"), cnMQuad);
        writeClass(dir.resolve(FUSION_CONN_TYPE + ".class"), cnConn);
        writeClass(dir.resolve(FUSION_QPK + ".class"), cnQpk);
        writeClass(dir.resolve(FUSION_TILE_QUAD + ".class"), cnTq);
        writeClass(dir.resolve(FUSION_SIMPLE_TYPE + ".class"), cnSimple);
        writeClass(dir.resolve(FUSION_BLOCK_DATA + ".class"), cnBlockData);
        writeClass(dir.resolve(FUSION_MODEL_MGR_MIXIN + ".class"), cnMgrMixin);
        writeClass(dir.resolve(FUSION_MODEL_BAKERY_MIXIN + ".class"), cnBakeryMixin);

        writeClass(dir.resolve(OALGO_BAKE_CACHE + ".class"), buildFusionBakeCache());
        writeClass(dir.resolve(OALGO_BAKE_KEY + ".class"), buildFusionBakeKey());
        writeClass(dir.resolve(OALGO_FALSE_PRED + ".class"), buildFalsePredicate());
        writeClass(dir.resolve(OALGO_CONN_PROC + ".class"), buildConnectingQuadProcessor());
        writeClass(dir.resolve(OALGO_TILE_META + ".class"), buildSharedTileMeta());
        writeClass(dir.resolve(OALGO_META_KEY + ".class"), buildMetaKey());
        writeClass(dir.resolve(OALGO_SURR_SUP + ".class"), buildSurroundingSupplier());
        writeClass(dir.resolve(OALGO_PIECED_XFORM + ".class"), buildPiecedCopyTransform());
        return true;
    }

    private static void patchSingleVariantMixin(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, SINGLE_VARIANT_UNBAKED));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, SINGLE_VARIANT_UNBAKED, "variant", "()L" + VARIANT + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VARIANT, "modelLocation", "()L" + ID + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MODEL_BAKER, "getModel", "(L" + ID + ";)L" + RESOLVED_MODEL + ";", true));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lRet));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, FUSION_BLOCK_DATA, "containsFusionModelsOrTextures", "(L" + RESOLVED_MODEL + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VARIANT, "modelState", "()L" + SIMPLE_MODEL_STATE + ";", false));
        il.add(new MethodInsnNode(INVOKESTATIC, OALGO_BAKE_CACHE, "bakeCached",
                "(L" + MODEL_BAKER + ";L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)L" + BLOCK_STATE_MODEL + ";", false));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new JumpInsnNode(IFNULL, lRet));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_SINGLE_MIXIN, MODEL_BAKER, CIR}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
    }

    private static void patchMutableQuadImpl(ClassNode cn, MethodNode mInit) {
        FieldNode fNormals = requireField(cn, "bakedNormals");
        FieldNode fColors = requireField(cn, "bakedColors");
        fNormals.access &= ~ACC_FINAL;
        fColors.access &= ~ACC_FINAL;

        // 1. <init>(): leave bakedNormals = null and bakedColors = null (lazy!)
        mInit.instructions.clear();
        mInit.tryCatchBlocks.clear();
        mInit.localVariables = null;
        {
            InsnList il = mInit.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new IntInsnNode(BIPUSH, 20));
            il.add(new IntInsnNode(NEWARRAY, T_FLOAT));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "vertices", "[F"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_M1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "tintIndex", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, BAKED_NORMALS, "UNSPECIFIED", "L" + BAKED_NORMALS + ";"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, BAKED_COLORS, "DEFAULT", "L" + BAKED_COLORS + ";"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new InsnNode(RETURN));
        }

        // 2. Add private int[] oalgoEnsureNormals()
        MethodNode mEnsureNorm = new MethodNode(ACC_PRIVATE, "oalgoEnsureNormals", "()[I", null, null);
        {
            InsnList il = mEnsureNorm.instructions;
            LabelNode lInit = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lInit));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lInit);
            il.add(new FrameNode(F_FULL, 1, new Object[]{FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_4));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, BAKED_NORMALS, "UNSPECIFIED", "L" + BAKED_NORMALS + ";"));
            il.add(new JumpInsnNode(IF_ACMPEQ, lDone));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{FUSION_MQUAD, "[I", BAKED_NORMALS, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BAKED_NORMALS, "normal", "(I)I", true));
            il.add(new InsnNode(IASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, "[I"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mEnsureNorm);

        // 3. Add private int[] oalgoEnsureColors()
        MethodNode mEnsureCol = new MethodNode(ACC_PRIVATE, "oalgoEnsureColors", "()[I", null, null);
        {
            InsnList il = mEnsureCol.instructions;
            LabelNode lInit = new LabelNode();
            LabelNode lFillDef = new LabelNode();
            LabelNode lLoopDef = new LabelNode();
            LabelNode lLoopCache = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColors", "[I"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lInit));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lInit);
            il.add(new FrameNode(F_FULL, 1, new Object[]{FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_4));
            il.add(new IntInsnNode(NEWARRAY, T_INT));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFillDef));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(lLoopCache);
            il.add(new FrameNode(F_FULL, 4, new Object[]{FUSION_MQUAD, "[I", BAKED_COLORS, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BAKED_COLORS, "color", "(I)I", true));
            il.add(new InsnNode(IASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoopCache));

            il.add(lFillDef);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, "[I"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(lLoopDef);
            il.add(new FrameNode(F_FULL, 4, new Object[]{FUSION_MQUAD, "[I", TOP, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoopDef));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, "[I"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormals".equals("x") ? "" : "bakedColors", "[I"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mEnsureCol);

        // 4. Rewrite copyFrom(QuadAccess)
        MethodNode mCopyFrom = requireMethod(cn, "copyFrom", "(L" + FUSION_QUAD_ACCESS + ";)L" + FUSION_MQUAD_API + ";");
        mCopyFrom.instructions.clear();
        mCopyFrom.tryCatchBlocks.clear();
        mCopyFrom.localVariables = null;
        {
            InsnList il = mCopyFrom.instructions;
            LabelNode lNormNull = new LabelNode();
            LabelNode lAfterNorm = new LabelNode();
            LabelNode lColNull = new LabelNode();
            LabelNode lAfterCol = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_MQUAD));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "vertices", "[F"));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "vertices", "[F"));
            il.add(new InsnNode(ICONST_0));
            il.add(new IntInsnNode(BIPUSH, 20));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "flags", "I"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "flags", "I"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "sprite", "L" + SPRITE + ";"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "sprite", "L" + SPRITE + ";"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "tintIndex", "I"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "tintIndex", "I"));

            String rtDesc = "Lnet/minecraft/client/renderer/rendertype/RenderType;";
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "itemRenderType", rtDesc));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "itemRenderType", rtDesc));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "glintItemRenderType", rtDesc));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "glintItemRenderType", rtDesc));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "specialGlintItemRenderType", rtDesc));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "specialGlintItemRenderType", rtDesc));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedQuadCache", "L" + BAKED_QUAD + ";"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedQuadCache", "L" + BAKED_QUAD + ";"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "materialInfoCache", "L" + BAKED_QUAD + "$MaterialInfo;"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "materialInfoCache", "L" + BAKED_QUAD + "$MaterialInfo;"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));

            // bakedNormals lazy copy
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lNormNull));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "oalgoEnsureNormals", "()[I", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));
            il.add(new JumpInsnNode(GOTO, lAfterNorm));

            il.add(lNormNull);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, FUSION_QUAD_ACCESS, FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormals", "[I"));

            il.add(lAfterNorm);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, FUSION_QUAD_ACCESS, FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));

            // bakedColors lazy copy
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColors", "[I"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lColNull));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "oalgoEnsureColors", "()[I", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));
            il.add(new JumpInsnNode(GOTO, lAfterCol));

            il.add(lColNull);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, FUSION_QUAD_ACCESS, FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColors", "[I"));

            il.add(lAfterCol);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, FUSION_QUAD_ACCESS, FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 5. Patch copyBakedQuad(BakedQuad): replace tail normal/color array copy loop with null-reset (lazy!)
        MethodNode mCopyBaked = requireMethod(cn, "copyBakedQuad", "(L" + BAKED_QUAD + ";)L" + FUSION_MQUAD_API + ";");
        {
            // Find putfield bakedColorsCache and replace everything after it with null-reset + return this
            AbstractInsnNode anchor = null;
            for (AbstractInsnNode n = mCopyBaked.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "bakedColorsCache".equals(fi.name)) {
                    anchor = n;
                    break;
                }
            }
            if (anchor == null) {
                throw new IllegalStateException("Missing bakedColorsCache store in copyBakedQuad");
            }
            AbstractInsnNode cur = anchor.getNext();
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                mCopyBaked.instructions.remove(cur);
                cur = next;
            }
            InsnList tail = new InsnList();
            tail.add(new VarInsnNode(ALOAD, 0));
            tail.add(new InsnNode(ACONST_NULL));
            tail.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            tail.add(new VarInsnNode(ALOAD, 0));
            tail.add(new InsnNode(ACONST_NULL));
            tail.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColors", "[I"));
            tail.add(new VarInsnNode(ALOAD, 0));
            tail.add(new InsnNode(ARETURN));
            mCopyBaked.instructions.add(tail);
            mCopyBaked.localVariables = null;
        }

        // 6. Rewrite neoBakedNormals(BakedNormals)
        MethodNode mSetNorms = requireMethod(cn, "neoBakedNormals", "(L" + BAKED_NORMALS + ";)L" + FUSION_MQUAD_API + ";");
        mSetNorms.instructions.clear();
        mSetNorms.tryCatchBlocks.clear();
        mSetNorms.localVariables = null;
        {
            InsnList il = mSetNorms.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "invalidateBakedQuadCache", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 7. Rewrite neoNormals(FFF)
        MethodNode mNeoNormals = requireMethod(cn, "neoNormals", "(FFF)L" + FUSION_MQUAD_API + ";");
        mNeoNormals.instructions.clear();
        mNeoNormals.tryCatchBlocks.clear();
        mNeoNormals.localVariables = null;
        {
            InsnList il = mNeoNormals.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "oalgoEnsureNormals", "()[I", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(FLOAD, 1));
            il.add(new VarInsnNode(FLOAD, 2));
            il.add(new VarInsnNode(FLOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, BAKED_NORMALS, "pack", "(FFF)I", true));
            il.add(new VarInsnNode(ISTORE, 5));
            for (int i = 0; i < 4; i++) {
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new InsnNode(ICONST_0 + i));
                il.add(new VarInsnNode(ILOAD, 5));
                il.add(new InsnNode(IASTORE));
            }
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "invalidateNeoNormalsCache", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 8. Rewrite neoNormal(IFFF)
        MethodNode mNeoNormal = requireMethod(cn, "neoNormal", "(IFFF)L" + FUSION_MQUAD_API + ";");
        mNeoNormal.instructions.clear();
        mNeoNormal.tryCatchBlocks.clear();
        mNeoNormal.localVariables = null;
        {
            InsnList il = mNeoNormal.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "oalgoEnsureNormals", "()[I", false));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(FLOAD, 2));
            il.add(new VarInsnNode(FLOAD, 3));
            il.add(new VarInsnNode(FLOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, BAKED_NORMALS, "pack", "(FFF)I", true));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "invalidateNeoNormalsCache", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 9. Rewrite neoBakedNormals()
        MethodNode mGetNorms = requireMethod(cn, "neoBakedNormals", "()L" + BAKED_NORMALS + ";");
        mGetNorms.instructions.clear();
        mGetNorms.tryCatchBlocks.clear();
        mGetNorms.localVariables = null;
        {
            InsnList il = mGetNorms.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lUnspec = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lUnspec));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_3));
            il.add(new InsnNode(IALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, BAKED_NORMALS, "of", "(IIII)L" + BAKED_NORMALS + ";", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new JumpInsnNode(GOTO, lRet));

            il.add(lUnspec);
            il.add(new FrameNode(F_FULL, 1, new Object[]{FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, BAKED_NORMALS, "UNSPECIFIED", "L" + BAKED_NORMALS + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, BAKED_NORMALS}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        // 10. Rewrite copyNeoNormal(ILorg/joml/Vector3f;)Lorg/joml/Vector3fc;
        MethodNode mCopyNorm = requireMethod(cn, "copyNeoNormal", "(ILorg/joml/Vector3f;)Lorg/joml/Vector3fc;");
        mCopyNorm.instructions.clear();
        mCopyNorm.tryCatchBlocks.clear();
        mCopyNorm.localVariables = null;
        {
            InsnList il = mCopyNorm.instructions;
            LabelNode lHasVec = new LabelNode();
            LabelNode lFromCache = new LabelNode();
            LabelNode lZero = new LabelNode();
            LabelNode lUnpack = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lHasVec));
            il.add(new TypeInsnNode(NEW, "org/joml/Vector3f"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lHasVec);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, INTEGER, "org/joml/Vector3f"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormals", "[I"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lFromCache));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(IALOAD));
            il.add(new JumpInsnNode(GOTO, lUnpack));

            il.add(lFromCache);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, INTEGER, "org/joml/Vector3f"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedNormalsCache", "L" + BAKED_NORMALS + ";"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lZero));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BAKED_NORMALS, "normal", "(I)I", true));
            il.add(new JumpInsnNode(GOTO, lUnpack));

            il.add(lZero);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, INTEGER, "org/joml/Vector3f"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));

            il.add(lUnpack);
            il.add(new FrameNode(F_FULL, 3, new Object[]{FUSION_MQUAD, INTEGER, "org/joml/Vector3f"}, 1, new Object[]{INTEGER}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, BAKED_NORMALS, "unpack", "(ILorg/joml/Vector3f;)Lorg/joml/Vector3f;", true));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }

        // 11. Rewrite neoBakedColors(BakedColors)
        MethodNode mSetCols = requireMethod(cn, "neoBakedColors", "(L" + BAKED_COLORS + ";)L" + FUSION_MQUAD_API + ";");
        mSetCols.instructions.clear();
        mSetCols.tryCatchBlocks.clear();
        mSetCols.localVariables = null;
        {
            InsnList il = mSetCols.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColors", "[I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "invalidateBakedQuadCache", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 12. Rewrite neoColors(I)
        MethodNode mNeoColors = requireMethod(cn, "neoColors", "(I)L" + FUSION_MQUAD_API + ";");
        mNeoColors.instructions.clear();
        mNeoColors.tryCatchBlocks.clear();
        mNeoColors.localVariables = null;
        {
            InsnList il = mNeoColors.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "oalgoEnsureColors", "()[I", false));
            il.add(new VarInsnNode(ASTORE, 2));
            for (int i = 0; i < 4; i++) {
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new InsnNode(ICONST_0 + i));
                il.add(new VarInsnNode(ILOAD, 1));
                il.add(new InsnNode(IASTORE));
            }
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "invalidateNeoColorsCache", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 13. Rewrite neoColor(II)
        MethodNode mNeoColor = requireMethod(cn, "neoColor", "(II)L" + FUSION_MQUAD_API + ";");
        mNeoColor.instructions.clear();
        mNeoColor.tryCatchBlocks.clear();
        mNeoColor.localVariables = null;
        {
            InsnList il = mNeoColor.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "oalgoEnsureColors", "()[I", false));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(IASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_MQUAD, "invalidateNeoColorsCache", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }

        // 14. Rewrite neoBakedColors()
        MethodNode mGetCols = requireMethod(cn, "neoBakedColors", "()L" + BAKED_COLORS + ";");
        mGetCols.instructions.clear();
        mGetCols.tryCatchBlocks.clear();
        mGetCols.localVariables = null;
        {
            InsnList il = mGetCols.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lDef = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColors", "[I"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lDef));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_2));
            il.add(new InsnNode(IALOAD));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_3));
            il.add(new InsnNode(IALOAD));
            il.add(new MethodInsnNode(INVOKESTATIC, BAKED_COLORS, "of", "(IIII)L" + BAKED_COLORS + ";", true));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new JumpInsnNode(GOTO, lRet));

            il.add(lDef);
            il.add(new FrameNode(F_FULL, 1, new Object[]{FUSION_MQUAD}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, BAKED_COLORS, "DEFAULT", "L" + BAKED_COLORS + ";"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, BAKED_COLORS}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        // 15. Rewrite neoColor(I)I
        MethodNode mGetCol = requireMethod(cn, "neoColor", "(I)I");
        mGetCol.instructions.clear();
        mGetCol.tryCatchBlocks.clear();
        mGetCol.localVariables = null;
        {
            InsnList il = mGetCol.instructions;
            LabelNode lFromCache = new LabelNode();
            LabelNode lDef = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColors", "[I"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lFromCache));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(IALOAD));
            il.add(new InsnNode(IRETURN));

            il.add(lFromCache);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, FUSION_MQUAD, "bakedColorsCache", "L" + BAKED_COLORS + ";"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lDef));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, BAKED_COLORS, "color", "(I)I", true));
            il.add(new InsnNode(IRETURN));

            il.add(lDef);
            il.add(new FrameNode(F_FULL, 2, new Object[]{FUSION_MQUAD, INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IRETURN));
        }
    }

    private static void widenConnectingMembers(ClassNode cnConn, ClassNode cnQpk, ClassNode cnTq) {
        // Make ConnectingTextureType fields/methods package-private for OalgoConnectingQuadProcessor
        for (FieldNode fn : cnConn.fields) {
            if ("EMPTY_TILE_STATES".equals(fn.name)
                    || "SURROUNDING_BLOCKS".equals(fn.name)
                    || "PREDICATES_CACHE".equals(fn.name)) {
                fn.access &= ~ACC_PRIVATE;
            }
        }
        MethodNode mCompute = requireMethod(cnConn, "computeConnections",
                "(L" + FUSION_QPK + ";L" + FUSION_SURR + ";)L" + FUSION_CONNS + ";");
        mCompute.access &= ~ACC_PRIVATE;

        for (FieldNode fn : cnQpk.fields) {
            fn.access &= ~ACC_PRIVATE;
        }
        for (MethodNode mn : cnQpk.methods) {
            if ("<init>".equals(mn.name)) {
                mn.access &= ~ACC_PRIVATE;
            }
        }
        for (MethodNode mn : cnTq.methods) {
            if ("<init>".equals(mn.name)) {
                mn.access &= ~ACC_PRIVATE;
            }
        }
    }

    private static void patchConnectingInitialize(MethodNode mn) {
        // Anchor: ASTORE 11 right after StitchedConnectingTextureData.getTiles()
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "getTiles".equals(mi.name)
                    && "()Ljava/util/List;".equals(mi.desc)) {
                AbstractInsnNode next = mi.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 11) {
                    anchor = vi;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing getTiles() -> ASTORE 11 anchor in ConnectingTextureType.initializeBlockStateModelQuad");
        }

        // Inject fast-path right after ASTORE 11:
        // BlockStateQuadProcessor<?> fast = OalgoConnectingQuadProcessor.tryCreateFast(
        //     quad(1), sprite(2), predicate(6), orientation(7), predicatesKey(8), layoutHandler(9), pieced(10), tiles(11));
        // if (fast != null) return fast;
        InsnList inj = new InsnList();
        LabelNode lSlow = new LabelNode();
        inj.add(new VarInsnNode(ALOAD, 1));
        inj.add(new VarInsnNode(ALOAD, 2));
        inj.add(new VarInsnNode(ALOAD, 6));
        inj.add(new VarInsnNode(ALOAD, 7));
        inj.add(new VarInsnNode(ALOAD, 8));
        inj.add(new VarInsnNode(ALOAD, 9));
        inj.add(new VarInsnNode(ILOAD, 10));
        inj.add(new VarInsnNode(ALOAD, 11));
        inj.add(new MethodInsnNode(INVOKESTATIC, OALGO_CONN_PROC, "tryCreateFast",
                "(L" + FUSION_MQUAD_API + ";L" + FUSION_SPRITE_INST + ";L" + FUSION_CONN_PRED
                + ";L" + FUSION_ORIENT + ";L" + FUSION_QPK + ";L" + FUSION_LAYOUT
                + ";ZLjava/util/List;)L" + FUSION_QUAD_PROC + ";", false));
        inj.add(new InsnNode(DUP));
        inj.add(new JumpInsnNode(IFNULL, lSlow));
        inj.add(new InsnNode(ARETURN));
        inj.add(lSlow);
        // Stack has null (FUSION_QUAD_PROC) on top; locals 0..11 match exact types at bci 159
        inj.add(new FrameNode(F_FULL, 12, new Object[]{
            FUSION_CONN_TYPE,
            FUSION_MQUAD_API,
            FUSION_SPRITE_INST,
            "com/supermartijn642/fusion/texture/types/connecting/StitchedConnectingTextureData",
            FUSION_PROP_STORE,
            "java/lang/String",
            FUSION_CONN_PRED,
            FUSION_ORIENT,
            FUSION_QPK,
            FUSION_LAYOUT,
            INTEGER,
            "java/util/List"
        }, 1, new Object[]{FUSION_QUAD_PROC}));
        inj.add(new InsnNode(POP));

        // The next original FrameNode after anchor is F_APPEND(INTEGER, List, BitSet)
        // relative to the 10-local frame before local 10/11. Since lSlow emits F_FULL(12 locals),
        // convert that single F_APPEND(3) into F_APPEND(1: java/util/BitSet) so locals 0..12
        // match identically for every subsequent relative frame in the method.
        FrameNode nextFrame = null;
        for (AbstractInsnNode n = anchor.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                nextFrame = fn;
                break;
            }
        }
        if (nextFrame == null || nextFrame.type != F_APPEND
                || nextFrame.local == null || nextFrame.local.size() != 3) {
            throw new IllegalStateException("Unexpected frame after getTiles() in ConnectingTextureType.initializeBlockStateModelQuad");
        }
        nextFrame.local = List.of("java/util/BitSet");

        mn.instructions.insert(anchor, inj);
    }

    private static void patchSimpleModelType(MethodNode mn) {
        // Insert OalgoFusionBakeCache.compactQuadLists(quadsArray) right before BaseBlockStateModel$Quads.<init>([List)V
        MethodInsnNode target = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && FUSION_BASE_QUADS.equals(mi.owner)
                    && "<init>".equals(mi.name)
                    && "([Ljava/util/List;)V".equals(mi.desc)) {
                target = mi;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing BaseBlockStateModel$Quads.<init> in SimpleModelType.bakeBlockStateModel");
        }
        mn.instructions.insertBefore(target, new MethodInsnNode(
                INVOKESTATIC, OALGO_BAKE_CACHE, "compactQuadLists", "([Ljava/util/List;)[Ljava/util/List;", false));
    }

    private static void patchFusionBlockModelData(MethodNode mn) {
        // Guard isFusionTexture() when blockItemAtlasSprites == null -> return OalgoFusionBakeCache.FALSE_PREDICATE
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && "blockItemAtlasSprites".equals(fi.name)) {
                AbstractInsnNode next = fi.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 0) {
                    anchor = vi;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing blockItemAtlasSprites -> ASTORE 0 in isFusionTexture()");
        }
        InsnList inj = new InsnList();
        LabelNode lOk = new LabelNode();
        inj.add(new VarInsnNode(ALOAD, 0));
        inj.add(new JumpInsnNode(IFNONNULL, lOk));
        inj.add(new FieldInsnNode(GETSTATIC, OALGO_BAKE_CACHE, "FALSE_PREDICATE", "Ljava/util/function/Predicate;"));
        inj.add(new InsnNode(ARETURN));
        inj.add(lOk);
        inj.add(new FrameNode(F_FULL, 1, new Object[]{FUSION_PAIR}, 0, new Object[]{}));
        mn.instructions.insert(anchor, inj);
    }

    private static void patchModelManagerMixin(MethodNode mn) {
        // Clear transient Fusion intern caches at start of reload in captureBlockItemSprites
        InsnList inj = new InsnList();
        inj.add(new MethodInsnNode(INVOKESTATIC, OALGO_CONN_PROC, "clearTransientCaches", "()V", false));
        mn.instructions.insert(inj);
    }

    private static void patchModelBakeryMixin(MethodNode mn) {
        // Right before ARETURN in lambda$applyBlockModelOverlays$0:
        // FusionBlockModelData.blockItemAtlasSprites = null;
        // OalgoConnectingQuadProcessor.clearTransientCaches();
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ARETURN) {
                ret = n;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing ARETURN in ModelBakeryMixin.lambda$applyBlockModelOverlays$0");
        }
        InsnList inj = new InsnList();
        inj.add(new InsnNode(ACONST_NULL));
        inj.add(new FieldInsnNode(PUTSTATIC, FUSION_BLOCK_DATA, "blockItemAtlasSprites", "L" + FUSION_PAIR + ";"));
        inj.add(new MethodInsnNode(INVOKESTATIC, OALGO_CONN_PROC, "clearTransientCaches", "()V", false));
        mn.instructions.insertBefore(ret, inj);
    }

    // --- Helper class builders for Fusion ---

    private static ClassNode buildFusionBakeCache() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, OALGO_BAKE_CACHE, null, "java/lang/Object", null);
        cn.visitInnerClass(OALGO_BAKE_KEY, OALGO_BAKE_CACHE, "Key", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);
        cn.visitInnerClass(OALGO_FALSE_PRED, OALGO_BAKE_CACHE, "FalsePredicate", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "FALSE_PREDICATE", "Ljava/util/function/Predicate;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "activeBaker", "L" + MODEL_BAKER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "activeMap", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // <clinit>
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, OALGO_FALSE_PRED));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, OALGO_FALSE_PRED, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_BAKE_CACHE, "FALSE_PREDICATE", "Ljava/util/function/Predicate;"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // <init>
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // public static synchronized void clear()
        // Unpublishes activeBaker first, then clears activeMap so no reader can observe stale map.
        MethodNode mClear = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNCHRONIZED, "clear", "()V", null, null);
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_BAKE_CACHE, "activeBaker", "L" + MODEL_BAKER + ";"));
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_BAKE_CACHE, "activeMap", "Ljava/util/concurrent/ConcurrentHashMap;"));
        mClear.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mClear);

        // private static ConcurrentHashMap mapFor(ModelBaker baker)
        MethodNode mMapFor = new MethodNode(ACC_PRIVATE | ACC_STATIC, "mapFor",
                "(L" + MODEL_BAKER + ";)Ljava/util/concurrent/ConcurrentHashMap;", null, null);
        {
            InsnList il = mMapFor.instructions;
            LabelNode lSlow = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_BAKE_CACHE, "activeBaker", "L" + MODEL_BAKER + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lSlow));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_BAKE_CACHE, "activeMap", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lSlow));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lSlow);
            il.add(new FrameNode(F_FULL, 1, new Object[]{MODEL_BAKER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_BAKE_CACHE, "mapForSlow",
                    "(L" + MODEL_BAKER + ";)Ljava/util/concurrent/ConcurrentHashMap;", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mMapFor);

        // private static synchronized ConcurrentHashMap mapForSlow(ModelBaker baker)
        // Publishes activeMap BEFORE activeBaker for JMM happens-before visibility.
        MethodNode mMapForSlow = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED, "mapForSlow",
                "(L" + MODEL_BAKER + ";)Ljava/util/concurrent/ConcurrentHashMap;", null, null);
        {
            InsnList il = mMapForSlow.instructions;
            LabelNode lNew = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_BAKE_CACHE, "activeBaker", "L" + MODEL_BAKER + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lNew));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_BAKE_CACHE, "activeMap", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lNew));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lNew);
            il.add(new FrameNode(F_FULL, 1, new Object[]{MODEL_BAKER}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 4096));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTSTATIC, OALGO_BAKE_CACHE, "activeMap", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, OALGO_BAKE_CACHE, "activeBaker", "L" + MODEL_BAKER + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mMapForSlow);

        // private static BlockStateModel bakeDirect(ModelBaker baker, Identifier loc, Variant$SimpleModelState state)
        MethodNode mDirect = new MethodNode(ACC_PRIVATE | ACC_STATIC, "bakeDirect",
                "(L" + MODEL_BAKER + ";L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)L" + BLOCK_STATE_MODEL + ";", null, null);
        {
            InsnList il = mDirect.instructions;
            LabelNode lHaveModel = new LabelNode();
            LabelNode lHaveData = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MODEL_BAKER, "getModel", "(L" + ID + ";)L" + RESOLVED_MODEL + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHaveModel));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lHaveModel);
            il.add(new FrameNode(F_FULL, 4, new Object[]{MODEL_BAKER, ID, SIMPLE_MODEL_STATE, RESOLVED_MODEL}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RESOLVED_MODEL, "wrapped", "()L" + UNBAKED_MODEL + ";", true));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_BLOCK_DATA, "get", "(L" + UNBAKED_MODEL + ";)L" + FUSION_BLOCK_DATA + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNONNULL, lHaveData));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RESOLVED_MODEL, "wrapped", "()L" + UNBAKED_MODEL + ";", true));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_BLOCK_DATA, "getModelInstance", "(L" + UNBAKED_MODEL + ";)L" + FUSION_UNTYPED + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new TypeInsnNode(NEW, FUSION_BLOCK_DATA));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_BLOCK_DATA, "<init>", "(L" + ID + ";L" + FUSION_UNTYPED + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lHaveData);
            il.add(new FrameNode(F_FULL, 5, new Object[]{MODEL_BAKER, ID, SIMPLE_MODEL_STATE, RESOLVED_MODEL, FUSION_BLOCK_DATA}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SIMPLE_MODEL_STATE, "asModelState", "()L" + MODEL_STATE + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_BLOCK_DATA, "bakeBlockModel",
                    "(L" + RESOLVED_MODEL + ";L" + MODEL_BAKER + ";L" + MODEL_STATE + ";)L" + BLOCK_STATE_MODEL + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mDirect);

        // public static BlockStateModel bakeCached(ModelBaker baker, Identifier loc, Variant$SimpleModelState state)
        // Lock-free get() -> bakeDirect() -> putIfAbsent() on per-ModelBaker ConcurrentHashMap.
        // Never calls ModelBaker.compute() or ConcurrentHashMap.computeIfAbsent().
        MethodNode mBake = new MethodNode(ACC_PUBLIC | ACC_STATIC, "bakeCached",
                "(L" + MODEL_BAKER + ";L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)L" + BLOCK_STATE_MODEL + ";", null, null);
        {
            InsnList il = mBake.instructions;
            LabelNode lNotNullBaker = new LabelNode();
            LabelNode lMiss = new LabelNode();
            LabelNode lHaveBaked = new LabelNode();
            LabelNode lRetBaked = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lNotNullBaker));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lNotNullBaker);
            il.add(new FrameNode(F_FULL, 3, new Object[]{MODEL_BAKER, ID, SIMPLE_MODEL_STATE}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_BAKE_CACHE, "mapFor",
                    "(L" + MODEL_BAKER + ";)Ljava/util/concurrent/ConcurrentHashMap;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new TypeInsnNode(NEW, OALGO_BAKE_KEY));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_BAKE_KEY, "<init>", "(L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get",
                    "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_STATE_MODEL));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 5, new Object[]{
                MODEL_BAKER, ID, SIMPLE_MODEL_STATE, "java/util/concurrent/ConcurrentHashMap", OALGO_BAKE_KEY
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_BAKE_CACHE, "bakeDirect",
                    "(L" + MODEL_BAKER + ";L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)L" + BLOCK_STATE_MODEL + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNONNULL, lHaveBaked));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lHaveBaked);
            il.add(new FrameNode(F_FULL, 6, new Object[]{
                MODEL_BAKER, ID, SIMPLE_MODEL_STATE, "java/util/concurrent/ConcurrentHashMap", OALGO_BAKE_KEY, BLOCK_STATE_MODEL
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_STATE_MODEL));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lRetBaked));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ARETURN));

            il.add(lRetBaked);
            il.add(new FrameNode(F_FULL, 6, new Object[]{
                MODEL_BAKER, ID, SIMPLE_MODEL_STATE, "java/util/concurrent/ConcurrentHashMap", OALGO_BAKE_KEY, BLOCK_STATE_MODEL
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mBake);

        // public static List[] compactQuadLists(List[] lists)
        MethodNode mCompact = new MethodNode(ACC_PUBLIC | ACC_STATIC, "compactQuadLists", "([Ljava/util/List;)[Ljava/util/List;", null, null);
        {
            InsnList il = mCompact.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 1));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"[Ljava/util/List;", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lNonEmpty));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(AASTORE));
            il.add(new JumpInsnNode(GOTO, lNext));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"[Ljava/util/List;", INTEGER, "java/util/List"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
            il.add(new InsnNode(AASTORE));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"[Ljava/util/List;", INTEGER}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(1, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"[Ljava/util/List;", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mCompact);
        return cn;
    }

    private static ClassNode buildFusionBakeKey() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_BAKE_KEY, null, "java/lang/Object", null);
        cn.visitInnerClass(OALGO_BAKE_KEY, OALGO_BAKE_CACHE, "Key", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "modelLocation", "L" + ID + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "modelState", "L" + SIMPLE_MODEL_STATE + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "hash", "I", null, null));

        MethodNode init = new MethodNode(0, "<init>", "(L" + ID + ";L" + SIMPLE_MODEL_STATE + ";)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_BAKE_KEY, "modelLocation", "L" + ID + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 2));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_BAKE_KEY, "modelState", "L" + SIMPLE_MODEL_STATE + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new IntInsnNode(BIPUSH, 31));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
        init.instructions.add(new InsnNode(IMUL));
        init.instructions.add(new VarInsnNode(ALOAD, 2));
        init.instructions.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
        init.instructions.add(new InsnNode(IADD));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_BAKE_KEY, "hash", "I"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // equals(Object)
        MethodNode mEq = new MethodNode(ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
        {
            InsnList il = mEq.instructions;
            LabelNode lNotSame = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lNotSame));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lNotSame);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_BAKE_KEY, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, OALGO_BAKE_KEY));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, OALGO_BAKE_KEY));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "hash", "I"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "hash", "I"));
            il.add(new JumpInsnNode(IF_ICMPNE, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "modelLocation", "L" + ID + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "modelLocation", "L" + ID + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "modelState", "L" + SIMPLE_MODEL_STATE + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "modelState", "L" + SIMPLE_MODEL_STATE + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(IRETURN));

            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_BAKE_KEY, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mEq);

        // hashCode()
        MethodNode mHash = new MethodNode(ACC_PUBLIC, "hashCode", "()I", null, null);
        mHash.instructions.add(new VarInsnNode(ALOAD, 0));
        mHash.instructions.add(new FieldInsnNode(GETFIELD, OALGO_BAKE_KEY, "hash", "I"));
        mHash.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mHash);
        return cn;
    }

    private static ClassNode buildFalsePredicate() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_FALSE_PRED, null, "java/lang/Object", new String[]{"java/util/function/Predicate"});
        cn.visitInnerClass(OALGO_FALSE_PRED, OALGO_BAKE_CACHE, "FalsePredicate", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        MethodNode init = new MethodNode(0, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        MethodNode test = new MethodNode(ACC_PUBLIC, "test", "(Ljava/lang/Object;)Z", null, null);
        test.instructions.add(new InsnNode(ICONST_0));
        test.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(test);
        return cn;
    }

    private static ClassNode buildMetaKey() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_META_KEY, null, "java/lang/Object", null);
        cn.visitInnerClass(OALGO_META_KEY, OALGO_CONN_PROC, "MetaKey", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_FINAL, "tiles", "Ljava/util/List;", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "layoutHandler", "L" + FUSION_LAYOUT + ";", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "pieced", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "hash", "I", null, null));

        MethodNode init = new MethodNode(0, "<init>", "(Ljava/util/List;L" + FUSION_LAYOUT + ";Z)V", null, null);
        {
            InsnList il = init.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_META_KEY, "tiles", "Ljava/util/List;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_META_KEY, "layoutHandler", "L" + FUSION_LAYOUT + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_META_KEY, "pieced", "Z"));

            // hash = (System.identityHashCode(tiles) * 31 + System.identityHashCode(layoutHandler)) * 31 + (pieced ? 1 : 0)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I", false));
            il.add(new IntInsnNode(BIPUSH, 31));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I", false));
            il.add(new InsnNode(IADD));
            il.add(new IntInsnNode(BIPUSH, 31));
            il.add(new InsnNode(IMUL));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(IADD));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_META_KEY, "hash", "I"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(init);

        MethodNode mEq = new MethodNode(ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
        {
            InsnList il = mEq.instructions;
            LabelNode lNotSame = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lNotSame));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lNotSame);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_META_KEY, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, OALGO_META_KEY));
            il.add(new JumpInsnNode(IFEQ, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, OALGO_META_KEY));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "tiles", "Ljava/util/List;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "tiles", "Ljava/util/List;"));
            il.add(new JumpInsnNode(IF_ACMPNE, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "layoutHandler", "L" + FUSION_LAYOUT + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "layoutHandler", "L" + FUSION_LAYOUT + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lFalse));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "pieced", "Z"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "pieced", "Z"));
            il.add(new JumpInsnNode(IF_ICMPNE, lFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_META_KEY, "java/lang/Object"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mEq);

        MethodNode mHash = new MethodNode(ACC_PUBLIC, "hashCode", "()I", null, null);
        mHash.instructions.add(new VarInsnNode(ALOAD, 0));
        mHash.instructions.add(new FieldInsnNode(GETFIELD, OALGO_META_KEY, "hash", "I"));
        mHash.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mHash);
        return cn;
    }

    private static ClassNode buildSharedTileMeta() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_TILE_META, null, "java/lang/Object", null);
        cn.visitInnerClass(OALGO_TILE_META, OALGO_CONN_PROC, "SharedTileMeta", ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_STATIC | ACC_FINAL, "NOT_FAST", "L" + OALGO_TILE_META + ";", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "tiles", "Ljava/util/List;", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "layoutHandler", "L" + FUSION_LAYOUT + ";", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "usedTiles", "Ljava/util/BitSet;", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "tileToStorageIndex", "[B", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "usedTileCount", "I", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "pieced", "Z", null, null));

        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, OALGO_TILE_META));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new InsnNode(ACONST_NULL));
        clinit.instructions.add(new InsnNode(ACONST_NULL));
        clinit.instructions.add(new InsnNode(ACONST_NULL));
        clinit.instructions.add(new InsnNode(ACONST_NULL));
        clinit.instructions.add(new InsnNode(ICONST_0));
        clinit.instructions.add(new InsnNode(ICONST_0));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, OALGO_TILE_META, "<init>",
                "(Ljava/util/List;L" + FUSION_LAYOUT + ";Ljava/util/BitSet;[BIZ)V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_TILE_META, "NOT_FAST", "L" + OALGO_TILE_META + ";"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        MethodNode init = new MethodNode(0, "<init>",
                "(Ljava/util/List;L" + FUSION_LAYOUT + ";Ljava/util/BitSet;[BIZ)V", null, null);
        {
            InsnList il = init.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_TILE_META, "tiles", "Ljava/util/List;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_TILE_META, "layoutHandler", "L" + FUSION_LAYOUT + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_TILE_META, "usedTiles", "Ljava/util/BitSet;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_TILE_META, "tileToStorageIndex", "[B"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_TILE_META, "usedTileCount", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_TILE_META, "pieced", "Z"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(init);
        return cn;
    }

    private static ClassNode buildSurroundingSupplier() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_SURR_SUP, null, "java/lang/Object", new String[]{"java/util/function/Supplier"});
        cn.visitInnerClass(OALGO_SURR_SUP, OALGO_CONN_PROC, "SurroundingSupplier", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "level", "L" + BLOCK_AND_TINT_GETTER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "pos", "L" + BLOCK_POS + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "state", "L" + BLOCK_STATE + ";", null, null));

        MethodNode init = new MethodNode(0, "<init>",
                "(L" + BLOCK_AND_TINT_GETTER + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_SURR_SUP, "level", "L" + BLOCK_AND_TINT_GETTER + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 2));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_SURR_SUP, "pos", "L" + BLOCK_POS + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 3));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_SURR_SUP, "state", "L" + BLOCK_STATE + ";"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        MethodNode get = new MethodNode(ACC_PUBLIC, "get", "()Ljava/lang/Object;", null, null);
        {
            InsnList il = get.instructions;
            LabelNode lEmpty = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_SURR_SUP, "level", "L" + BLOCK_AND_TINT_GETTER + ";"));
            il.add(new JumpInsnNode(IFNULL, lEmpty));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_SURR_SUP, "pos", "L" + BLOCK_POS + ";"));
            il.add(new JumpInsnNode(IFNULL, lEmpty));
            il.add(new TypeInsnNode(NEW, FUSION_SURR));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_SURR_SUP, "level", "L" + BLOCK_AND_TINT_GETTER + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_SURR_SUP, "pos", "L" + BLOCK_POS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_SURR_SUP, "state", "L" + BLOCK_STATE + ";"));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_SURR, "<init>",
                    "(L" + BLOCK_AND_TINT_GETTER + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
            il.add(new InsnNode(ARETURN));

            il.add(lEmpty);
            il.add(new FrameNode(F_FULL, 1, new Object[]{OALGO_SURR_SUP}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_SURR, "EMPTY", "L" + FUSION_SURR + ";"));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(get);
        return cn;
    }

    private static ClassNode buildPiecedCopyTransform() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_PIECED_XFORM, null, "java/lang/Object", new String[]{FUSION_TRANSFORM});
        cn.visitInnerClass(OALGO_PIECED_XFORM, OALGO_CONN_PROC, "PiecedCopyTransform", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "quad", "L" + FUSION_QUAD_ACCESS + ";", null, null));

        MethodNode init = new MethodNode(0, "<init>", "(L" + FUSION_QUAD_ACCESS + ";)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_PIECED_XFORM, "quad", "L" + FUSION_QUAD_ACCESS + ";"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        MethodNode mXform = new MethodNode(ACC_PUBLIC, "transform", "(L" + FUSION_EMITTABLE + ";)V", null, null);
        mXform.instructions.add(new VarInsnNode(ALOAD, 1));
        mXform.instructions.add(new VarInsnNode(ALOAD, 0));
        mXform.instructions.add(new FieldInsnNode(GETFIELD, OALGO_PIECED_XFORM, "quad", "L" + FUSION_QUAD_ACCESS + ";"));
        mXform.instructions.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "copyFrom",
                "(L" + FUSION_QUAD_ACCESS + ";)L" + FUSION_MQUAD_API + ";", true));
        mXform.instructions.add(new InsnNode(POP));
        mXform.instructions.add(new VarInsnNode(ALOAD, 1));
        mXform.instructions.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "emit", "()V", true));
        mXform.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mXform);
        return cn;
    }

    private static ClassNode buildConnectingQuadProcessor() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, OALGO_CONN_PROC, null,
                "java/lang/Object", new String[]{FUSION_QUAD_PROC, FUSION_TILE_EMITTER});
        cn.visitInnerClass(OALGO_TILE_META, OALGO_CONN_PROC, "SharedTileMeta", ACC_STATIC | ACC_FINAL);
        cn.visitInnerClass(OALGO_META_KEY, OALGO_CONN_PROC, "MetaKey", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);
        cn.visitInnerClass(OALGO_SURR_SUP, OALGO_CONN_PROC, "SurroundingSupplier", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);
        cn.visitInnerClass(OALGO_PIECED_XFORM, OALGO_CONN_PROC, "PiecedCopyTransform", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        // Static transient interning caches (cleared after ModelBakery finishes!)
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "META_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // Compact 5-field instance layout = 32 bytes total!
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "meta", "L" + OALGO_TILE_META + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "predicatesKey", "L" + FUSION_QPK + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "sprite", "L" + FUSION_SPRITE_INST + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "baseQuad", "L" + FUSION_QUAD_ACCESS + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "subQuads", "Ljava/util/concurrent/atomic/AtomicReferenceArray;", null, null));

        // <clinit>
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_CONN_PROC, "KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clinit.instructions.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_CONN_PROC, "META_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // public static void clearTransientCaches()
        MethodNode mClear = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clearTransientCaches", "()V", null, null);
        mClear.instructions.add(new FieldInsnNode(GETSTATIC, OALGO_CONN_PROC, "KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        mClear.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
        mClear.instructions.add(new FieldInsnNode(GETSTATIC, OALGO_CONN_PROC, "META_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        mClear.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
        mClear.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_BAKE_CACHE, "clear", "()V", false));
        mClear.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mClear);

        // private <init>(SharedTileMeta, QuadPredicatesKey, SpriteInstance, QuadAccess)
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>",
                "(L" + OALGO_TILE_META + ";L" + FUSION_QPK + ";L" + FUSION_SPRITE_INST + ";L" + FUSION_QUAD_ACCESS + ";)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 2));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 3));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_CONN_PROC, "sprite", "L" + FUSION_SPRITE_INST + ";"));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 4));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_CONN_PROC, "baseQuad", "L" + FUSION_QUAD_ACCESS + ";"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // private static SharedTileMeta getOrBuildMeta(List tiles, ConnectingTextureLayoutHandler layoutHandler, boolean pieced)
        MethodNode mMeta = new MethodNode(ACC_PRIVATE | ACC_STATIC, "getOrBuildMeta",
                "(Ljava/util/List;L" + FUSION_LAYOUT + ";Z)L" + OALGO_TILE_META + ";", null, null);
        {
            InsnList il = mMeta.instructions;
            LabelNode lMiss = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lSkipNull = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lNotFast = new LabelNode();
            LabelNode lLoopDone = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new TypeInsnNode(NEW, OALGO_META_KEY));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_META_KEY, "<init>", "(Ljava/util/List;L" + FUSION_LAYOUT + ";Z)V", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new FieldInsnNode(GETSTATIC, OALGO_CONN_PROC, "META_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, OALGO_TILE_META));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 5)); // size
            il.add(new TypeInsnNode(NEW, "java/util/BitSet"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/BitSet", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 6)); // usedTiles
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(NEWARRAY, T_BYTE));
            il.add(new VarInsnNode(ASTORE, 7)); // tileToStorage
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ICONST_M1));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "fill", "([BB)V", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8)); // usedCount
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 9)); // i

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 10, new Object[]{
                "java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY, TOP, INTEGER, "java/util/BitSet", "[B", INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IF_ICMPGE, lLoopDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_TEX_INST));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lSkipNull));

            // Check if VANILLA or BASE; otherwise NOT_FAST
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_TEX_INST, "getTextureType", "()L" + FUSION_TEX_TYPE + ";", true));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_DEF_TEX, "VANILLA", "L" + FUSION_TEX_TYPE + ";"));
            il.add(new JumpInsnNode(IF_ACMPEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_DEF_TEX, "BASE", "L" + FUSION_TEX_TYPE + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lNotFast));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 10, new Object[]{
                "java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY, TOP, INTEGER, "java/util/BitSet", "[B", INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/BitSet", "set", "(I)V", false));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new InsnNode(I2B));
            il.add(new InsnNode(BASTORE));
            il.add(new org.objectweb.asm.tree.IincInsnNode(8, 1));

            il.add(lSkipNull);
            il.add(new FrameNode(F_FULL, 10, new Object[]{
                "java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY, TOP, INTEGER, "java/util/BitSet", "[B", INTEGER, INTEGER
            }, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(9, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lNotFast);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_CONN_PROC, "META_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_TILE_META, "NOT_FAST", "L" + OALGO_TILE_META + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_TILE_META, "NOT_FAST", "L" + OALGO_TILE_META + ";"));
            il.add(new InsnNode(ARETURN));

            il.add(lLoopDone);
            il.add(new FrameNode(F_FULL, 9, new Object[]{
                "java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY, TOP, INTEGER, "java/util/BitSet", "[B", INTEGER
            }, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, OALGO_TILE_META));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_TILE_META, "<init>",
                    "(Ljava/util/List;L" + FUSION_LAYOUT + ";Ljava/util/BitSet;[BIZ)V", false));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(new FieldInsnNode(GETSTATIC, OALGO_CONN_PROC, "META_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, OALGO_TILE_META));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new InsnNode(ARETURN));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", FUSION_LAYOUT, INTEGER, OALGO_META_KEY, OALGO_TILE_META}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mMeta);

        // public static BlockStateQuadProcessor tryCreateFast(
        //     MutableQuad quad(0), SpriteInstance sprite(1), ConnectionPredicate pred(2),
        //     TextureOrientation orient(3), QuadPredicatesKey qpk(4), ConnectingTextureLayoutHandler layout(5),
        //     boolean pieced(6), List tiles(7))
        MethodNode mTry = new MethodNode(ACC_PUBLIC | ACC_STATIC, "tryCreateFast",
                "(L" + FUSION_MQUAD_API + ";L" + FUSION_SPRITE_INST + ";L" + FUSION_CONN_PRED
                + ";L" + FUSION_ORIENT + ";L" + FUSION_QPK + ";L" + FUSION_LAYOUT
                + ";ZLjava/util/List;)L" + FUSION_QUAD_PROC + ";", null, null);
        {
            InsnList il = mTry.instructions;
            LabelNode lSlow = new LabelNode();
            LabelNode lKeyDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_CONN_PRED, "alwaysFalse", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lSlow));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_CONN_PRED, "alwaysTrue", "()Z", true));
            il.add(new JumpInsnNode(IFNE, lSlow));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_CONN_PROC, "getOrBuildMeta",
                    "(Ljava/util/List;L" + FUSION_LAYOUT + ";Z)L" + OALGO_TILE_META + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_TILE_META, "NOT_FAST", "L" + OALGO_TILE_META + ";"));
            il.add(new JumpInsnNode(IF_ACMPEQ, lSlow));

            // Intern QuadPredicatesKey
            il.add(new FieldInsnNode(GETSTATIC, OALGO_CONN_PROC, "KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_QPK));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lKeyDone));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lKeyDone);
            il.add(new FrameNode(F_FULL, 9, new Object[]{
                FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_CONN_PRED, FUSION_ORIENT,
                FUSION_QPK, FUSION_LAYOUT, INTEGER, "java/util/List", OALGO_TILE_META
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_ORIENT, "applyVertexPermutation", "(L" + FUSION_MQUAD_API + ";)V", false));

            il.add(new TypeInsnNode(NEW, OALGO_CONN_PROC));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_CONN_PROC, "<init>",
                    "(L" + OALGO_TILE_META + ";L" + FUSION_QPK + ";L" + FUSION_SPRITE_INST + ";L" + FUSION_QUAD_ACCESS + ";)V", false));
            il.add(new InsnNode(ARETURN));

            il.add(lSlow);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_CONN_PRED, FUSION_ORIENT,
                FUSION_QPK, FUSION_LAYOUT, INTEGER, "java/util/List"
            }, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mTry);

        // public Object extractState(BlockAndTintGetter(1), BlockPos(2), BlockState(3), Supplier(4), PropertyStore(5))
        MethodNode mExtract = new MethodNode(ACC_PUBLIC, "extractState",
                "(L" + BLOCK_AND_TINT_GETTER + ";L" + BLOCK_POS + ";L" + BLOCK_STATE
                + ";Ljava/util/function/Supplier;L" + FUSION_PROP_STORE + ";)Ljava/lang/Object;", null, null);
        {
            InsnList il = mExtract.instructions;
            LabelNode lMiss = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_CONN_TYPE, "PREDICATES_CACHE", "L" + FUSION_PROP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_PROP_STORE, "getProperty",
                    "(L" + FUSION_PROP + ";Ljava/lang/Object;)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lMiss));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_CONN_TYPE, "EMPTY_TILE_STATES", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_PAIR, "of", "(Ljava/lang/Object;Ljava/lang/Object;)L" + FUSION_PAIR + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 6, new Object[]{
                OALGO_CONN_PROC, BLOCK_AND_TINT_GETTER, BLOCK_POS, BLOCK_STATE, "java/util/function/Supplier", FUSION_PROP_STORE
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_CONN_TYPE, "SURROUNDING_BLOCKS", "L" + FUSION_PROP + ";"));
            il.add(new TypeInsnNode(NEW, OALGO_SURR_SUP));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_SURR_SUP, "<init>",
                    "(L" + BLOCK_AND_TINT_GETTER + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_PROP_STORE, "getOrCompute",
                    "(L" + FUSION_PROP + ";Ljava/util/function/Supplier;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_SURR));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_CONN_TYPE, "computeConnections",
                    "(L" + FUSION_QPK + ";L" + FUSION_SURR + ";)L" + FUSION_CONNS + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_CONN_TYPE, "PREDICATES_CACHE", "L" + FUSION_PROP + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_PROP_STORE, "setProperty",
                    "(L" + FUSION_PROP + ";Ljava/lang/Object;Ljava/lang/Object;)V", true));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(GETSTATIC, FUSION_CONN_TYPE, "EMPTY_TILE_STATES", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_PAIR, "of", "(Ljava/lang/Object;Ljava/lang/Object;)L" + FUSION_PAIR + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mExtract);

        // public Object createGeometryKey(Object state(1), PropertyStore props(2))
        MethodNode mGeomKey = new MethodNode(ACC_PUBLIC, "createGeometryKey",
                "(Ljava/lang/Object;L" + FUSION_PROP_STORE + ";)Ljava/lang/Object;", null, null);
        {
            InsnList il = mGeomKey.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "sprite", "L" + FUSION_SPRITE_INST + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_PAIR, "of", "(Ljava/lang/Object;Ljava/lang/Object;)L" + FUSION_PAIR + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_PAIR));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_PAIR, "left", "()Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_TRIPLE, "of",
                    "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)L" + FUSION_TRIPLE + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mGeomKey);

        // public void processQuad(EmittableQuad quad(1), SpriteInstance sprite(2), Object state(3), PropertyStore props(4))
        MethodNode mProcess = new MethodNode(ACC_PUBLIC, "processQuad",
                "(L" + FUSION_EMITTABLE + ";L" + FUSION_SPRITE_INST + ";Ljava/lang/Object;L" + FUSION_PROP_STORE + ";)V", null, null);
        {
            InsnList il = mProcess.instructions;
            LabelNode lPieced = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_PAIR));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_PAIR, "left", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_CONNS));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "pieced", "Z"));
            il.add(new JumpInsnNode(IFNE, lPieced));

            // Non-pieced fast path: meta.layoutHandler.processQuad(quad, this, conns)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "layoutHandler", "L" + FUSION_LAYOUT + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_LAYOUT, "processQuad",
                    "(L" + FUSION_EMITTABLE + ";L" + FUSION_TILE_EMITTER + ";L" + FUSION_CONNS + ";)V", false));
            il.add(new InsnNode(RETURN));

            // Pieced path: push reverseTransform, processQuad, close popper in try/finally
            il.add(lPieced);
            il.add(new FrameNode(F_FULL, 6, new Object[]{
                OALGO_CONN_PROC, FUSION_EMITTABLE, FUSION_SPRITE_INST, "java/lang/Object", FUSION_PROP_STORE, FUSION_CONNS
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new FieldInsnNode(GETFIELD, FUSION_QPK, "orientation", "L" + FUSION_ORIENT + ";"));
            il.add(new FieldInsnNode(GETFIELD, FUSION_ORIENT, "reverseTransform", "L" + FUSION_TRANSFORM + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "pushTransform",
                    "(L" + FUSION_TRANSFORM + ";)L" + FUSION_POPPER + ";", true));
            il.add(new VarInsnNode(ASTORE, 6));

            mProcess.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "layoutHandler", "L" + FUSION_LAYOUT + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_LAYOUT, "processQuad",
                    "(L" + FUSION_EMITTABLE + ";L" + FUSION_TILE_EMITTER + ";L" + FUSION_CONNS + ";)V", false));
            il.add(lTryEnd);
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_POPPER, "close", "()V", true));
            il.add(new JumpInsnNode(GOTO, lDone));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                OALGO_CONN_PROC, FUSION_EMITTABLE, FUSION_SPRITE_INST, "java/lang/Object", FUSION_PROP_STORE, FUSION_CONNS, FUSION_POPPER
            }, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 7));
            LabelNode lThrow = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lThrow));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_POPPER, "close", "()V", true));
            il.add(lThrow);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                OALGO_CONN_PROC, FUSION_EMITTABLE, FUSION_SPRITE_INST, "java/lang/Object", FUSION_PROP_STORE, FUSION_CONNS, FUSION_POPPER, "java/lang/Throwable"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                OALGO_CONN_PROC, FUSION_EMITTABLE, FUSION_SPRITE_INST, "java/lang/Object", FUSION_PROP_STORE, FUSION_CONNS, FUSION_POPPER
            }, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mProcess);

        // public void emit(int tile(1), EmittableQuad quad(2)) — implements TileEmitter
        MethodNode mEmit = new MethodNode(ACC_PUBLIC, "emit", "(IL" + FUSION_EMITTABLE + ";)V", null, null);
        {
            InsnList il = mEmit.instructions;
            LabelNode lPieced = new LabelNode();
            LabelNode lT1Start = new LabelNode();
            LabelNode lT1End = new LabelNode();
            LabelNode lT1Catch = new LabelNode();
            LabelNode lT2Start = new LabelNode();
            LabelNode lT2End = new LabelNode();
            LabelNode lT2Catch = new LabelNode();
            LabelNode lAfterP2 = new LabelNode();
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_CONN_PROC, "getOrCreateTile", "(I)L" + FUSION_TILE_QUAD + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "pieced", "Z"));
            il.add(new JumpInsnNode(IFNE, lPieced));

            // Non-pieced: quad.copyFrom(tq.quad()); quad.emit();
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_TILE_QUAD, "quad", "()L" + FUSION_QUAD_ACCESS + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "copyFrom",
                    "(L" + FUSION_QUAD_ACCESS + ";)L" + FUSION_MQUAD_API + ";", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "emit", "()V", true));
            il.add(new InsnNode(RETURN));

            // Pieced: push orientation.transform, push PiecedCopyTransform(tq.quad()), emit, close both
            il.add(lPieced);
            il.add(new FrameNode(F_FULL, 4, new Object[]{OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE, FUSION_TILE_QUAD}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new FieldInsnNode(GETFIELD, FUSION_QPK, "orientation", "L" + FUSION_ORIENT + ";"));
            il.add(new FieldInsnNode(GETFIELD, FUSION_ORIENT, "transform", "L" + FUSION_TRANSFORM + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "pushTransform",
                    "(L" + FUSION_TRANSFORM + ";)L" + FUSION_POPPER + ";", true));
            il.add(new VarInsnNode(ASTORE, 4)); // p1

            mEmit.tryCatchBlocks.add(new TryCatchBlockNode(lT2Start, lT2End, lT2Catch, null));
            mEmit.tryCatchBlocks.add(new TryCatchBlockNode(lT1Start, lT1End, lT1Catch, null));

            il.add(lT1Start);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(NEW, OALGO_PIECED_XFORM));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_TILE_QUAD, "quad", "()L" + FUSION_QUAD_ACCESS + ";", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_PIECED_XFORM, "<init>", "(L" + FUSION_QUAD_ACCESS + ";)V", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "pushTransform",
                    "(L" + FUSION_TRANSFORM + ";)L" + FUSION_POPPER + ";", true));
            il.add(new VarInsnNode(ASTORE, 5)); // p2

            il.add(lT2Start);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_EMITTABLE, "emit", "()V", true));
            il.add(lT2End);
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lAfterP2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_POPPER, "close", "()V", true));
            il.add(new JumpInsnNode(GOTO, lAfterP2));

            il.add(lT2Catch);
            il.add(new FrameNode(F_FULL, 6, new Object[]{
                OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE, FUSION_TILE_QUAD, FUSION_POPPER, FUSION_POPPER
            }, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 6));
            LabelNode lT2Throw = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lT2Throw));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_POPPER, "close", "()V", true));
            il.add(lT2Throw);
            il.add(new FrameNode(F_FULL, 7, new Object[]{
                OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE, FUSION_TILE_QUAD, FUSION_POPPER, FUSION_POPPER, "java/lang/Throwable"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ATHROW));

            il.add(lAfterP2);
            il.add(new FrameNode(F_FULL, 5, new Object[]{
                OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE, FUSION_TILE_QUAD, FUSION_POPPER
            }, 0, new Object[]{}));
            il.add(lT1End);
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_POPPER, "close", "()V", true));
            il.add(new JumpInsnNode(GOTO, lRet));

            il.add(lT1Catch);
            il.add(new FrameNode(F_FULL, 5, new Object[]{
                OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE, FUSION_TILE_QUAD, FUSION_POPPER
            }, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ASTORE, 7));
            LabelNode lT1Throw = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lT1Throw));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_POPPER, "close", "()V", true));
            il.add(lT1Throw);
            il.add(new FrameNode(F_FULL, 8, new Object[]{
                OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE, FUSION_TILE_QUAD, FUSION_POPPER, TOP, TOP, "java/lang/Throwable"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new InsnNode(ATHROW));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 3, new Object[]{OALGO_CONN_PROC, INTEGER, FUSION_EMITTABLE}, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mEmit);

        // private AtomicReferenceArray getOrInitSubQuads()
        MethodNode mArr = new MethodNode(ACC_PRIVATE, "getOrInitSubQuads", "()Ljava/util/concurrent/atomic/AtomicReferenceArray;", null, null);
        {
            InsnList il = mArr.instructions;
            LabelNode lSync = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lAlready = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "subQuads", "Ljava/util/concurrent/atomic/AtomicReferenceArray;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lSync));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lSync);
            il.add(new FrameNode(F_FULL, 1, new Object[]{OALGO_CONN_PROC}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITORENTER));
            mArr.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "subQuads", "Ljava/util/concurrent/atomic/AtomicReferenceArray;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNONNULL, lAlready));
            il.add(new TypeInsnNode(NEW, "java/util/concurrent/atomic/AtomicReferenceArray"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "usedTileCount", "I"));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/atomic/AtomicReferenceArray", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, OALGO_CONN_PROC, "subQuads", "Ljava/util/concurrent/atomic/AtomicReferenceArray;"));

            il.add(lAlready);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_CONN_PROC, "java/util/concurrent/atomic/AtomicReferenceArray"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(lTryEnd);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 1, new Object[]{OALGO_CONN_PROC}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ATHROW));
        }
        cn.methods.add(mArr);

        // private TileQuad getOrCreateTile(int tile(1))
        MethodNode mTile = new MethodNode(ACC_PRIVATE, "getOrCreateTile", "(I)L" + FUSION_TILE_QUAD + ";", null, null);
        {
            InsnList il = mTile.instructions;
            LabelNode lRetNull = new LabelNode();
            LabelNode lCreate = new LabelNode();
            LabelNode lUvLoop = new LabelNode();
            LabelNode lUvDone = new LabelNode();
            LabelNode lProcNull = new LabelNode();
            LabelNode lUseTileSpr = new LabelNode();
            LabelNode lHaveSpr = new LabelNode();
            LabelNode lCasFail = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "meta", "L" + OALGO_TILE_META + ";"));
            il.add(new VarInsnNode(ASTORE, 2)); // meta

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "usedTiles", "Ljava/util/BitSet;"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/BitSet", "get", "(I)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetNull));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "tileToStorageIndex", "[B"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new InsnNode(BALOAD));
            il.add(new VarInsnNode(ISTORE, 3)); // storageIdx

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_CONN_PROC, "getOrInitSubQuads", "()Ljava/util/concurrent/atomic/AtomicReferenceArray;", false));
            il.add(new VarInsnNode(ASTORE, 4)); // arr

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReferenceArray", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_TILE_QUAD));
            il.add(new VarInsnNode(ASTORE, 5)); // existing
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lCreate));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ARETURN));

            il.add(lCreate);
            il.add(new FrameNode(F_FULL, 5, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray"
            }, 0, new Object[]{}));
            // TextureInstance tileTex = (TextureInstance) meta.tiles.get(tile);
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, OALGO_TILE_META, "tiles", "Ljava/util/List;"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_TEX_INST));
            il.add(new VarInsnNode(ASTORE, 6)); // tileTex

            // MutableQuad copy = MutableQuad.create().copyFrom(this.baseQuad);
            // this.predicatesKey.orientation.applyInverseVertexPermutation(copy);
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_MQUAD_API, "create", "()L" + FUSION_MQUAD_API + ";", true));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "baseQuad", "L" + FUSION_QUAD_ACCESS + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_MQUAD_API, "copyFrom",
                    "(L" + FUSION_QUAD_ACCESS + ";)L" + FUSION_MQUAD_API + ";", true));
            il.add(new VarInsnNode(ASTORE, 7)); // copy

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "predicatesKey", "L" + FUSION_QPK + ";"));
            il.add(new FieldInsnNode(GETFIELD, FUSION_QPK, "orientation", "L" + FUSION_ORIENT + ";"));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FUSION_ORIENT, "applyInverseVertexPermutation", "(L" + FUSION_MQUAD_API + ";)V", false));

            // SpriteInstance tileSprite = tileTex.getDefaultSprite();
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_TEX_INST, "getDefaultSprite", "()L" + FUSION_SPRITE_INST + ";", true));
            il.add(new VarInsnNode(ASTORE, 8)); // tileSprite

            // SpriteInstance baseSprite = this.sprite;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_CONN_PROC, "sprite", "L" + FUSION_SPRITE_INST + ";"));
            il.add(new VarInsnNode(ASTORE, 9)); // baseSprite

            // for (int v = 0; v < 4; v++) { remap U/V }
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 10)); // v
            il.add(lUvLoop);
            il.add(new FrameNode(F_FULL, 11, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray",
                TOP, FUSION_TEX_INST, FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_SPRITE_INST, INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new InsnNode(ICONST_4));
            il.add(new JumpInsnNode(IF_ICMPGE, lUvDone));

            // copy.uv(v, newU, newV)
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 10));

            // newU = tileSprite.getU0() + ((copy.u(v) - baseSprite.getU0()) / (baseSprite.getU1() - baseSprite.getSprite().getU0())) * (tileSprite.getU1() - tileSprite.getU0())
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getU0", "()F", true));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_MQUAD_API, "u", "(I)F", true));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getU0", "()F", true));
            il.add(new InsnNode(FSUB));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getU1", "()F", true));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getSprite", "()L" + SPRITE + ";", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SPRITE, "getU0", "()F", false));
            il.add(new InsnNode(FSUB));
            il.add(new InsnNode(FDIV));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getU1", "()F", true));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getU0", "()F", true));
            il.add(new InsnNode(FSUB));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FADD));

            // newV = tileSprite.getV0() + ((copy.v(v) - baseSprite.getV0()) / (baseSprite.getV1() - baseSprite.getSprite().getV0())) * (tileSprite.getV1() - tileSprite.getV0())
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getV0", "()F", true));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_MQUAD_API, "v", "(I)F", true));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getV0", "()F", true));
            il.add(new InsnNode(FSUB));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getV1", "()F", true));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getSprite", "()L" + SPRITE + ";", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SPRITE, "getV0", "()F", false));
            il.add(new InsnNode(FSUB));
            il.add(new InsnNode(FDIV));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getV1", "()F", true));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getV0", "()F", true));
            il.add(new InsnNode(FSUB));
            il.add(new InsnNode(FMUL));
            il.add(new InsnNode(FADD));

            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_MQUAD_API, "uv", "(IFF)L" + FUSION_MQUAD_API + ";", true));
            il.add(new InsnNode(POP));
            il.add(new org.objectweb.asm.tree.IincInsnNode(10, 1));
            il.add(new JumpInsnNode(GOTO, lUvLoop));

            il.add(lUvDone);
            il.add(new FrameNode(F_FULL, 10, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray",
                TOP, FUSION_TEX_INST, FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_SPRITE_INST
            }, 0, new Object[]{}));
            // copy.sprite(tileSprite.getSprite());
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_SPRITE_INST, "getSprite", "()L" + SPRITE + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_MQUAD_API, "sprite", "(L" + SPRITE + ";)L" + FUSION_MQUAD_API + ";", true));
            il.add(new InsnNode(POP));

            // BlockStateQuadProcessor p = tileTex.initializeBlockStateModelQuad(copy, tileSprite, PropertyStore.empty());
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_PROP_STORE, "empty", "()L" + FUSION_PROP_STORE + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_TEX_INST, "initializeBlockStateModelQuad",
                    "(L" + FUSION_MQUAD_API + ";L" + FUSION_SPRITE_INST + ";L" + FUSION_PROP_STORE + ";)L" + FUSION_QUAD_PROC + ";", true));
            il.add(new JumpInsnNode(IFNULL, lProcNull));
            il.add(new TypeInsnNode(NEW, "java/lang/AssertionError"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/AssertionError", "<init>", "()V", false));
            il.add(new InsnNode(ATHROW));

            il.add(lProcNull);
            il.add(new FrameNode(F_FULL, 10, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray",
                TOP, FUSION_TEX_INST, FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_SPRITE_INST
            }, 0, new Object[]{}));
            // SpriteInstance resolved = SpriteHelper.getSpriteInstance(copy.sprite());
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, FUSION_MQUAD_API, "sprite", "()L" + SPRITE + ";", true));
            il.add(new MethodInsnNode(INVOKESTATIC, FUSION_SPRITE_HELPER, "getSpriteInstance",
                    "(L" + SPRITE + ";)L" + FUSION_SPRITE_INST + ";", false));
            il.add(new VarInsnNode(ASTORE, 10)); // resolved

            il.add(new TypeInsnNode(NEW, FUSION_TILE_QUAD));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lUseTileSpr));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(GOTO, lHaveSpr));

            il.add(lUseTileSpr);
            il.add(new FrameNode(F_FULL, 11, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray",
                TOP, FUSION_TEX_INST, FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_SPRITE_INST, FUSION_SPRITE_INST
            }, 3, new Object[]{UNINITIALIZED_THIS, UNINITIALIZED_THIS, FUSION_MQUAD_API}));
            // Wait — UNINITIALIZED_THIS is wrong for NEW! Avoid pushing NEW before branch!
        }
        // Rebuild tail cleanly without branch inside NEW stack:
        {
            InsnList il = mTile.instructions;
            // Remove everything from lProcNull onward and emit clean linear NEW
            AbstractInsnNode cut = null;
            for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && FUSION_SPRITE_HELPER.equals(mi.owner)) {
                    cut = mi.getNext(); // ASTORE 10
                    break;
                }
            }
            AbstractInsnNode cur = cut.getNext();
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                il.remove(cur);
                cur = next;
            }
            LabelNode lHaveRes = new LabelNode();
            LabelNode lCasLose = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNONNULL, lHaveRes));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new VarInsnNode(ASTORE, 10));

            il.add(lHaveRes);
            il.add(new FrameNode(F_FULL, 11, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray",
                TOP, FUSION_TEX_INST, FUSION_MQUAD_API, FUSION_SPRITE_INST, FUSION_SPRITE_INST, FUSION_SPRITE_INST
            }, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, FUSION_TILE_QUAD));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKESPECIAL, FUSION_TILE_QUAD, "<init>",
                    "(L" + FUSION_QUAD_ACCESS + ";L" + FUSION_SPRITE_INST + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 11)); // created

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReferenceArray",
                    "compareAndSet", "(ILjava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lCasLose));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new InsnNode(ARETURN));

            il.add(lCasLose);
            il.add(new FrameNode(F_FULL, 5, new Object[]{
                OALGO_CONN_PROC, INTEGER, OALGO_TILE_META, INTEGER, "java/util/concurrent/atomic/AtomicReferenceArray"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicReferenceArray",
                    "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, FUSION_TILE_QUAD));
            il.add(new InsnNode(ARETURN));

            // lRetNull target
            LabelNode lRetNullTarget = null;
            for (AbstractInsnNode n = il.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    lRetNullTarget = ji.label;
                    break;
                }
            }
            il.add(lRetNullTarget);
            il.add(new FrameNode(F_FULL, 3, new Object[]{OALGO_CONN_PROC, INTEGER, OALGO_TILE_META}, 0, new Object[]{}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mTile);
        return cn;
    }

    // =========================================================================
    // TARGET 2: ETF-EMF-Suite
    // =========================================================================

    private static boolean patchEtf(Path dir, boolean apply) throws IOException {
        ClassNode cnEmfCache = readClass(dir.resolve(EMF_CACHE + ".class"));
        ClassNode cnEtfMgr = readClass(dir.resolve(ETF_MGR + ".class"));
        ClassNode cnEtfDir = readClass(dir.resolve(ETF_DIR + ".class"));
        ClassNode cnEtfTex = readClass(dir.resolve(ETF_TEX + ".class"));
        ClassNode cnEtfUtils2 = readClass(dir.resolve(ETF_UTILS2 + ".class"));

        MethodNode mEmfExists = requireMethod(cnEmfCache, "resourceExists", "(L" + RES_MGR + ";L" + ID + ";)Z");
        MethodNode mEmfPop = requireMethod(cnEmfCache, "populateCacheIfNeeded", "(L" + RES_MGR + ";)V");
        MethodNode mEtfGetInst = requireMethod(cnEtfMgr, "getInstance", "()L" + ETF_MGR + ";");
        MethodNode mEtfReset = requireMethod(cnEtfMgr, "resetInstance", "()V");
        MethodNode mDirGet = requireMethod(cnEtfDir, "getDirectoryOf", "(L" + ID + ";)L" + ETF_DIR + ";");
        MethodNode mDirFind = requireMethod(cnEtfDir, "findDirectoryOf", "(L" + ID + ";)L" + ETF_DIR + ";");
        MethodNode mSetupBlink = requireMethod(cnEtfTex, "setupBlinking", "()V");
        MethodNode mSetupEmissive = requireMethod(cnEtfTex, "setupEmissives", "()V");
        MethodNode mSetupEnchant = requireMethod(cnEtfTex, "setupEnchants", "()V");
        MethodNode mPackTwo = requireMethod(cnEtfUtils2, "returnNameOfHighestPackFromTheseTwo", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;");
        MethodNode mPackMulti = requireMethod(cnEtfUtils2, "returnNameOfHighestPackFromTheseMultiple", "([Ljava/lang/String;)Ljava/lang/String;");

        boolean emfDone = (mEmfPop.access & ACC_SYNCHRONIZED) != 0
                && hasMethodCall(mEmfExists, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z");
        boolean mgrDone = hasMethodCall(mEtfReset, OALGO_ETF_IDX, "clear", "()V")
                && (mEtfGetInst.access & ACC_SYNCHRONIZED) != 0;
        boolean dirDone = hasMethodCall(mDirGet, OALGO_ETF_IDX, "getDirectoryOf", "(L" + ID + ";)L" + ETF_DIR + ";")
                && hasMethodCall(mDirFind, OALGO_ETF_IDX, "hasResourceInIndexedDirs", "(L" + RES_MGR + ";L" + ID + ";)Z");
        boolean texDone = hasMethodCall(mSetupBlink, OALGO_ETF_IDX, "hasBlinkCandidate", "(L" + ID + ";)Z")
                && hasMethodCall(mSetupEmissive, OALGO_ETF_IDX, "hasEmissiveCandidate", "(L" + ID + ";)Z")
                && hasMethodCall(mSetupEnchant, OALGO_ETF_IDX, "hasEnchantCandidate", "(L" + ID + ";)Z");
        boolean utilsDone = hasMethodCall(mPackTwo, OALGO_ETF_IDX, "getPackIndex", "(Ljava/lang/String;)I")
                && hasMethodCall(mPackMulti, OALGO_ETF_IDX, "getPackIndex", "(Ljava/lang/String;)I");

        boolean helpersPresent = Files.isRegularFile(dir.resolve(OALGO_ETF_IDX + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_ETF_ALL_SEL + ".class"))
                && Files.isRegularFile(dir.resolve(OALGO_ETF_SPEC_SEL + ".class"));

        boolean pending = !(emfDone && mgrDone && dirDone && texDone && utilsDone && helpersPresent);
        if (!apply || !pending) {
            return pending;
        }

        if (!emfDone) {
            patchEmfResourceCaching(cnEmfCache, mEmfPop, mEmfExists);
        }
        if (!mgrDone) {
            patchEtfManager(mEtfGetInst, mEtfReset);
        }
        if (!dirDone) {
            patchEtfDirectory(mDirGet, mDirFind);
        }
        if (!texDone) {
            patchEtfTexture(mSetupBlink, mSetupEmissive, mSetupEnchant);
        }
        if (!utilsDone) {
            patchEtfUtils2(mPackTwo, mPackMulti);
        }

        writeClass(dir.resolve(EMF_CACHE + ".class"), cnEmfCache);
        writeClass(dir.resolve(ETF_MGR + ".class"), cnEtfMgr);
        writeClass(dir.resolve(ETF_DIR + ".class"), cnEtfDir);
        writeClass(dir.resolve(ETF_TEX + ".class"), cnEtfTex);
        writeClass(dir.resolve(ETF_UTILS2 + ".class"), cnEtfUtils2);

        writeClass(dir.resolve(OALGO_ETF_IDX + ".class"), buildEtfResourceIndex());
        writeClass(dir.resolve(OALGO_ETF_ALL_SEL + ".class"), buildEtfAllSelector());
        writeClass(dir.resolve(OALGO_ETF_SPEC_SEL + ".class"), buildEtfSpecialSelector());
        return true;
    }

    private static void patchEmfResourceCaching(ClassNode cn, MethodNode mPop, MethodNode mExists) {
        FieldNode fPop = requireField(cn, "isPopulated");
        fPop.access |= ACC_VOLATILE;
        mPop.access |= ACC_SYNCHRONIZED;

        mExists.instructions.clear();
        mExists.tryCatchBlocks.clear();
        mExists.localVariables = null;
        {
            InsnList il = mExists.instructions;
            LabelNode lPopDone = new LabelNode();
            LabelNode lCacheMiss = new LabelNode();
            LabelNode lFallback = new LabelNode();

            // if (!isPopulated) populateCacheIfNeeded(rm);
            il.add(new FieldInsnNode(GETSTATIC, EMF_CACHE, "isPopulated", "Z"));
            il.add(new JumpInsnNode(IFNE, lPopDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, EMF_CACHE, "populateCacheIfNeeded", "(L" + RES_MGR + ";)V", false));

            il.add(lPopDone);
            il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, ID}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "toString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 2)); // key

            il.add(new FieldInsnNode(GETSTATIC, EMF_CACHE, "RESOURCE_EXISTENCE_CACHE", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lCacheMiss));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new InsnNode(IRETURN));

            il.add(lCacheMiss);
            il.add(new FrameNode(F_FULL, 3, new Object[]{RES_MGR, ID, "java/lang/String"}, 0, new Object[]{}));
            // O(1) negative fast-path: if isPopulated && (path.startsWith("emf/cem/") || path.startsWith("optifine/cem/")) return false;
            il.add(new FieldInsnNode(GETSTATIC, EMF_CACHE, "isPopulated", "Z"));
            il.add(new JumpInsnNode(IFEQ, lFallback));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new LdcInsnNode("emf/cem/"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            LabelNode lRetFalse = new LabelNode();
            il.add(new JumpInsnNode(IFNE, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new LdcInsnNode("optifine/cem/"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lFallback));

            il.add(lRetFalse);
            il.add(new FrameNode(F_FULL, 3, new Object[]{RES_MGR, ID, "java/lang/String"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lFallback);
            il.add(new FrameNode(F_FULL, 3, new Object[]{RES_MGR, ID, "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RES_MGR, "getResource", "(L" + ID + ";)Ljava/util/Optional;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new FieldInsnNode(GETSTATIC, EMF_CACHE, "RESOURCE_EXISTENCE_CACHE", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IRETURN));
        }
    }

    private static void patchEtfManager(MethodNode mGetInst, MethodNode mReset) {
        mGetInst.access |= ACC_SYNCHRONIZED;
        mReset.access |= ACC_SYNCHRONIZED;
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mReset.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in ETFManager.resetInstance");
        }
        mReset.instructions.insertBefore(ret, new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "clear", "()V", false));
    }

    private static void patchEtfDirectory(MethodNode mGet, MethodNode mFind) {
        // Widen findDirectoryOf to package-private so OalgoEtfResourceIndex can call it
        mFind.access &= ~ACC_PRIVATE;

        // getDirectoryOf(Identifier) -> OalgoEtfResourceIndex.getDirectoryOf(Identifier)
        mGet.instructions.clear();
        mGet.tryCatchBlocks.clear();
        mGet.localVariables = null;
        mGet.instructions.add(new VarInsnNode(ALOAD, 0));
        mGet.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getDirectoryOf",
                "(L" + ID + ";)L" + ETF_DIR + ";", false));
        mGet.instructions.add(new InsnNode(ARETURN));

        // In findDirectoryOf(Identifier): replace every (rm.getResource(id).isPresent()) pair with
        // OalgoEtfResourceIndex.hasResourceInIndexedDirs(rm, id)
        int replaced = 0;
        for (AbstractInsnNode n = mFind.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEINTERFACE
                    && RES_MGR.equals(mi.owner)
                    && "getResource".equals(mi.name)
                    && ("(L" + ID + ";)Ljava/util/Optional;").equals(mi.desc)
                    && next instanceof MethodInsnNode mi2
                    && mi2.getOpcode() == INVOKEVIRTUAL
                    && "java/util/Optional".equals(mi2.owner)
                    && "isPresent".equals(mi2.name)
                    && "()Z".equals(mi2.desc)) {
                AbstractInsnNode after = mi2.getNext();
                mFind.instructions.insertBefore(mi, new MethodInsnNode(
                        INVOKESTATIC, OALGO_ETF_IDX, "hasResourceInIndexedDirs", "(L" + RES_MGR + ";L" + ID + ";)Z", false));
                mFind.instructions.remove(mi);
                mFind.instructions.remove(mi2);
                replaced++;
                n = after;
                continue;
            }
            n = next;
        }
        if (replaced < 4) {
            throw new IllegalStateException("Expected >=4 getResource().isPresent() sites in ETFDirectory.findDirectoryOf, got " + replaced);
        }
    }

    private static void patchEtfTexture(MethodNode mBlink, MethodNode mEmissive, MethodNode mEnchant) {
        // Guard right before Minecraft.getInstance() (where frame is still {ETFTexture} = 1 local)
        // using F_SAME so all subsequent F_APPEND frames remain 100% aligned!
        injectResourceGuardBeforeMc(mBlink, "hasBlinkCandidate");
        injectResourceGuardBeforeMc(mEmissive, "hasEmissiveCandidate");
        injectResourceGuardBeforeMc(mEnchant, "hasEnchantCandidate");
    }

    private static void injectResourceGuardBeforeMc(MethodNode mn, String helperMethod) {
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && MINECRAFT.equals(mi.owner)
                    && "getInstance".equals(mi.name)) {
                anchor = mi;
                break;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing Minecraft.getInstance() in ETFTexture." + mn.name);
        }
        InsnList inj = new InsnList();
        LabelNode lContinue = new LabelNode();
        inj.add(new VarInsnNode(ALOAD, 0));
        inj.add(new FieldInsnNode(GETFIELD, ETF_TEX, "thisIdentifier", "L" + ID + ";"));
        inj.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, helperMethod, "(L" + ID + ";)Z", false));
        inj.add(new JumpInsnNode(IFNE, lContinue));
        inj.add(new InsnNode(RETURN));
        inj.add(lContinue);
        inj.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(anchor, inj);
    }

    private static void patchEtfUtils2(MethodNode mTwo, MethodNode mMulti) {
        // Rewrite returnNameOfHighestPackFromTheseTwo(String p1, String p2)
        mTwo.instructions.clear();
        mTwo.tryCatchBlocks.clear();
        mTwo.localVariables = null;
        {
            InsnList il = mTwo.instructions;
            LabelNode lNonNull0 = new LabelNode();
            LabelNode lCompare = new LabelNode();
            LabelNode lRet0 = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));

            il.add(lNonNull0);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/lang/String", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRet0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lCompare));

            il.add(lRet0);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/lang/String", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARETURN));

            il.add(lCompare);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/lang/String", "java/lang/String"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getPackIndex", "(Ljava/lang/String;)I", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getPackIndex", "(Ljava/lang/String;)I", false));
            il.add(new JumpInsnNode(IF_ICMPGE, lRet0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }

        // Rewrite returnNameOfHighestPackFromTheseMultiple(String[] packs)
        mMulti.instructions.clear();
        mMulti.tryCatchBlocks.clear();
        mMulti.localVariables = null;
        {
            InsnList il = mMulti.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 1)); // best
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getPackIndex", "(Ljava/lang/String;)I", false));
            il.add(new VarInsnNode(ISTORE, 2)); // bestIdx
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 3)); // i

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"[Ljava/lang/String;", "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getPackIndex", "(Ljava/lang/String;)I", false));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLE, lNext));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"[Ljava/lang/String;", "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 4, new Object[]{"[Ljava/lang/String;", "java/lang/String", INTEGER, INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
    }

    // --- Helper class builders for ETF ---

    private static ClassNode buildEtfAllSelector() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_ETF_ALL_SEL, null, "java/lang/Object", new String[]{RES_SELECTOR});
        cn.visitInnerClass(OALGO_ETF_ALL_SEL, OALGO_ETF_IDX, "AllSelector", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);
        cn.fields.add(new FieldNode(ACC_STATIC | ACC_FINAL, "INSTANCE", "L" + OALGO_ETF_ALL_SEL + ";", null, null));

        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, OALGO_ETF_ALL_SEL));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, OALGO_ETF_ALL_SEL, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_ALL_SEL, "INSTANCE", "L" + OALGO_ETF_ALL_SEL + ";"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        MethodNode init = new MethodNode(0, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        MethodNode inc = new MethodNode(ACC_PUBLIC, "isIncluded", "(L" + ID + ";)Z", null, null);
        inc.instructions.add(new InsnNode(ICONST_1));
        inc.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(inc);
        return cn;
    }

    private static ClassNode buildEtfSpecialSelector() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_FINAL | ACC_SUPER, OALGO_ETF_SPEC_SEL, null, "java/lang/Object", new String[]{RES_SELECTOR});
        cn.visitInnerClass(OALGO_ETF_SPEC_SEL, OALGO_ETF_IDX, "SpecialTextureSelector", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "suffixes", "[Ljava/lang/String;", null, null));

        MethodNode init = new MethodNode(0, "<init>", "([Ljava/lang/String;)V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new VarInsnNode(ALOAD, 1));
        init.instructions.add(new FieldInsnNode(PUTFIELD, OALGO_ETF_SPEC_SEL, "suffixes", "[Ljava/lang/String;"));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // public boolean isIncluded(Identifier id): true if path ends with ".png" and matches any suffix+".png"
        MethodNode inc = new MethodNode(ACC_PUBLIC, "isIncluded", "(L" + ID + ";)Z", null, null);
        {
            InsnList il = inc.instructions;
            LabelNode lFalse = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lTrue = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 2)); // path
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new LdcInsnNode(".png"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lFalse));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OALGO_ETF_SPEC_SEL, "suffixes", "[Ljava/lang/String;"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{OALGO_ETF_SPEC_SEL, ID, "java/lang/String", "[Ljava/lang/String;", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lFalse));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFNE, lTrue));
            il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lTrue);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_ETF_SPEC_SEL, ID}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[]{OALGO_ETF_SPEC_SEL, ID}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(inc);
        return cn;
    }

    private static ClassNode buildEtfResourceIndex() {
        ClassNode cn = new ClassNode();
        cn.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, OALGO_ETF_IDX, null, "java/lang/Object", null);
        cn.visitInnerClass(OALGO_ETF_ALL_SEL, OALGO_ETF_IDX, "AllSelector", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);
        cn.visitInnerClass(OALGO_ETF_SPEC_SEL, OALGO_ETF_IDX, "SpecialTextureSelector", ACC_PRIVATE | ACC_STATIC | ACC_FINAL);

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "DIR_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "indexedDirResources", "Ljava/util/Set;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "specialTextures", "Ljava/util/Set;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "packOrderMap", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "packOrderMgr", "L" + ETF_MGR + ";", null, null));

        // <clinit>
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, "java/util/concurrent/ConcurrentHashMap"));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "DIR_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // <init>
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // public static synchronized void clear()
        MethodNode mClear = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNCHRONIZED, "clear", "()V", null, null);
        mClear.instructions.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "DIR_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        mClear.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "indexedDirResources", "Ljava/util/Set;"));
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "specialTextures", "Ljava/util/Set;"));
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "packOrderMap", "Ljava/util/Map;"));
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "packOrderMgr", "L" + ETF_MGR + ";"));
        mClear.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mClear);

        // public static ETFDirectory getDirectoryOf(Identifier id)
        MethodNode mGetDir = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getDirectoryOf",
                "(L" + ID + ";)L" + ETF_DIR + ";", null, null);
        {
            InsnList il = mGetDir.instructions;
            LabelNode lMiss = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "DIR_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, ETF_DIR));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lMiss));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(F_FULL, 1, new Object[]{ID}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, ETF_DIR, "findDirectoryOf", "(L" + ID + ";)L" + ETF_DIR + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "DIR_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mGetDir);

        // private static synchronized Set getOrBuildDirIndex(ResourceManager rm)
        MethodNode mDirIdx = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED, "getOrBuildDirIndex",
                "(L" + RES_MGR + ";)Ljava/util/Set;", null, null);
        {
            InsnList il = mDirIdx.instructions;
            LabelNode lBuild = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "indexedDirResources", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lBuild));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lBuild);
            il.add(new FrameNode(F_FULL, 1, new Object[]{RES_MGR}, 0, new Object[]{}));
            il.add(new TypeInsnNode(NEW, "java/util/HashSet"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 1));

            for (String prefix : new String[]{"etf/random", "optifine/random", "optifine/mob"}) {
                LabelNode lTry = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lNext = new LabelNode();
                mDirIdx.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
                il.add(lTry);
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new LdcInsnNode(prefix));
                il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_ALL_SEL, "INSTANCE", "L" + OALGO_ETF_ALL_SEL + ";"));
                il.add(new MethodInsnNode(INVOKEINTERFACE, RES_MGR, "listResources",
                        "(Ljava/lang/String;L" + RES_SELECTOR + ";)Ljava/util/Map;", true));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
                il.add(new InsnNode(POP));
                il.add(lEnd);
                il.add(new JumpInsnNode(GOTO, lNext));
                il.add(lCatch);
                il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, "java/util/Set"}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new InsnNode(POP));
                il.add(lNext);
                il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, "java/util/Set"}, 0, new Object[]{}));
            }

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "indexedDirResources", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mDirIdx);

        // public static boolean hasResourceInIndexedDirs(ResourceManager rm, Identifier id)
        MethodNode mHasDir = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasResourceInIndexedDirs",
                "(L" + RES_MGR + ";L" + ID + ";)Z", null, null);
        {
            InsnList il = mHasDir.instructions;
            LabelNode lIndexed = new LabelNode();
            LabelNode lFallback = new LabelNode();
            LabelNode lHaveSet = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new LdcInsnNode("etf/random/"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFNE, lIndexed));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new LdcInsnNode("optifine/random/"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFNE, lIndexed));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new LdcInsnNode("optifine/mob/"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lFallback));

            il.add(lIndexed);
            il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, ID}, 0, new Object[]{}));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "indexedDirResources", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHaveSet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getOrBuildDirIndex", "(L" + RES_MGR + ";)Ljava/util/Set;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lHaveSet);
            il.add(new FrameNode(F_FULL, 4, new Object[]{RES_MGR, ID, TOP, "java/util/Set"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(IRETURN));

            il.add(lFallback);
            il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, ID}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, RES_MGR, "getResource", "(L" + ID + ";)Ljava/util/Optional;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mHasDir);

        // private static synchronized Set getOrBuildSpecialTextures(ResourceManager rm)
        MethodNode mSpecIdx = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED, "getOrBuildSpecialTextures",
                "(L" + RES_MGR + ";)Ljava/util/Set;", null, null);
        {
            InsnList il = mSpecIdx.instructions;
            LabelNode lBuild = new LabelNode();
            LabelNode lSufLoop = new LabelNode();
            LabelNode lSufDone = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "specialTextures", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lBuild));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));

            il.add(lBuild);
            il.add(new FrameNode(F_FULL, 1, new Object[]{RES_MGR}, 0, new Object[]{}));
            // Build suffix array: _blink.png, _blink2.png, _enchant.png + each emissive suffix + ".png"
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2)); // sufList
            for (String s : new String[]{"_blink.png", "_blink2.png", "_enchant.png"}) {
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new LdcInsnNode(s));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(POP));
            }
            il.add(new MethodInsnNode(INVOKESTATIC, ETF_MGR, "getInstance", "()L" + ETF_MGR + ";", false));
            il.add(new FieldInsnNode(GETFIELD, ETF_MGR, "EMISSIVE_SUFFIX_LIST", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lSufLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{RES_MGR, TOP, "java/util/List", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lSufDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/String"));
            il.add(new LdcInsnNode(".png"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lSufLoop));

            il.add(lSufDone);
            il.add(new FrameNode(F_FULL, 3, new Object[]{RES_MGR, TOP, "java/util/List"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/String"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/String;"));
            il.add(new VarInsnNode(ASTORE, 3)); // suffixes

            il.add(new TypeInsnNode(NEW, OALGO_ETF_SPEC_SEL));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, OALGO_ETF_SPEC_SEL, "<init>", "([Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(ASTORE, 4)); // selector

            il.add(new TypeInsnNode(NEW, "java/util/HashSet"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 1)); // result set

            for (String prefix : new String[]{"textures", "etf/random", "optifine/random", "optifine/mob"}) {
                LabelNode lTry = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                LabelNode lNext = new LabelNode();
                mSpecIdx.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
                il.add(lTry);
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new LdcInsnNode(prefix));
                il.add(new VarInsnNode(ALOAD, 4));
                il.add(new MethodInsnNode(INVOKEINTERFACE, RES_MGR, "listResources",
                        "(Ljava/lang/String;L" + RES_SELECTOR + ";)Ljava/util/Map;", true));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
                il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
                il.add(new InsnNode(POP));
                il.add(lEnd);
                il.add(new JumpInsnNode(GOTO, lNext));
                il.add(lCatch);
                il.add(new FrameNode(F_FULL, 5, new Object[]{RES_MGR, "java/util/Set", TOP, TOP, OALGO_ETF_SPEC_SEL}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new InsnNode(POP));
                il.add(lNext);
                il.add(new FrameNode(F_FULL, 5, new Object[]{RES_MGR, "java/util/Set", TOP, TOP, OALGO_ETF_SPEC_SEL}, 0, new Object[]{}));
            }

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "specialTextures", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mSpecIdx);

        // private static boolean isIndexedTextureRoot(String path)
        MethodNode mIsRoot = new MethodNode(ACC_PRIVATE | ACC_STATIC, "isIndexedTextureRoot", "(Ljava/lang/String;)Z", null, null);
        {
            InsnList il = mIsRoot.instructions;
            LabelNode lTrue = new LabelNode();
            for (String p : new String[]{"textures/", "etf/random/", "optifine/random/", "optifine/mob/"}) {
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new LdcInsnNode(p));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                il.add(new JumpInsnNode(IFNE, lTrue));
            }
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            il.add(lTrue);
            il.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mIsRoot);

        // private static boolean hasSpecialSuffix(ResourceManager rm, Identifier baseId, String suffixPng)
        MethodNode mHasSuf = new MethodNode(ACC_PRIVATE | ACC_STATIC, "hasSpecialSuffix",
                "(L" + RES_MGR + ";L" + ID + ";Ljava/lang/String;)Z", null, null);
        {
            InsnList il = mHasSuf.instructions;
            LabelNode lHaveSet = new LabelNode();
            LabelNode lRetTrue = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "isIndexedTextureRoot", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetTrue));

            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "specialTextures", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHaveSet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getOrBuildSpecialTextures", "(L" + RES_MGR + ";)Ljava/util/Set;", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lHaveSet);
            il.add(new FrameNode(F_FULL, 4, new Object[]{RES_MGR, ID, "java/lang/String", "java/util/Set"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode(".png"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, ETF_UTILS2, "replaceIdentifier",
                    "(L" + ID + ";Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lRetTrue));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(IRETURN));

            il.add(lRetTrue);
            il.add(new FrameNode(F_FULL, 3, new Object[]{RES_MGR, ID, "java/lang/String"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mHasSuf);

        // public static boolean hasBlinkCandidate(Identifier id) -> delegates to (rm, id)
        MethodNode mBlink1 = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasBlinkCandidate", "(L" + ID + ";)Z", null, null);
        mBlink1.instructions.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        mBlink1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MINECRAFT, "getResourceManager", "()L" + RES_MGR + ";", false));
        mBlink1.instructions.add(new VarInsnNode(ALOAD, 0));
        mBlink1.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "hasBlinkCandidate", "(L" + RES_MGR + ";L" + ID + ";)Z", false));
        mBlink1.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mBlink1);

        // public static boolean hasEnchantCandidate(Identifier id) -> delegates to (rm, id)
        MethodNode mEnchant1 = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasEnchantCandidate", "(L" + ID + ";)Z", null, null);
        mEnchant1.instructions.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        mEnchant1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MINECRAFT, "getResourceManager", "()L" + RES_MGR + ";", false));
        mEnchant1.instructions.add(new VarInsnNode(ALOAD, 0));
        mEnchant1.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "hasEnchantCandidate", "(L" + RES_MGR + ";L" + ID + ";)Z", false));
        mEnchant1.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEnchant1);

        // public static boolean hasEmissiveCandidate(Identifier id) -> delegates to (rm, id)
        MethodNode mEmissive1 = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasEmissiveCandidate", "(L" + ID + ";)Z", null, null);
        mEmissive1.instructions.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        mEmissive1.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, MINECRAFT, "getResourceManager", "()L" + RES_MGR + ";", false));
        mEmissive1.instructions.add(new VarInsnNode(ALOAD, 0));
        mEmissive1.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "hasEmissiveCandidate", "(L" + RES_MGR + ";L" + ID + ";)Z", false));
        mEmissive1.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEmissive1);

        // public static boolean hasBlinkCandidate(ResourceManager rm, Identifier id)
        MethodNode mBlink = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasBlinkCandidate", "(L" + RES_MGR + ";L" + ID + ";)Z", null, null);
        mBlink.instructions.add(new VarInsnNode(ALOAD, 0));
        mBlink.instructions.add(new VarInsnNode(ALOAD, 1));
        mBlink.instructions.add(new LdcInsnNode("_blink.png"));
        mBlink.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "hasSpecialSuffix",
                "(L" + RES_MGR + ";L" + ID + ";Ljava/lang/String;)Z", false));
        mBlink.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mBlink);

        // public static boolean hasEnchantCandidate(ResourceManager rm, Identifier id)
        MethodNode mEnchant = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasEnchantCandidate", "(L" + RES_MGR + ";L" + ID + ";)Z", null, null);
        mEnchant.instructions.add(new VarInsnNode(ALOAD, 0));
        mEnchant.instructions.add(new VarInsnNode(ALOAD, 1));
        mEnchant.instructions.add(new LdcInsnNode("_enchant.png"));
        mEnchant.instructions.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "hasSpecialSuffix",
                "(L" + RES_MGR + ";L" + ID + ";Ljava/lang/String;)Z", false));
        mEnchant.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mEnchant);

        // public static boolean hasEmissiveCandidate(ResourceManager rm, Identifier id)
        MethodNode mEmissive = new MethodNode(ACC_PUBLIC | ACC_STATIC, "hasEmissiveCandidate", "(L" + RES_MGR + ";L" + ID + ";)Z", null, null);
        {
            InsnList il = mEmissive.instructions;
            LabelNode lRetTrue = new LabelNode();
            LabelNode lHaveSet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lRetFalse = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "isIndexedTextureRoot", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetTrue));

            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "specialTextures", "Ljava/util/Set;"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lHaveSet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "getOrBuildSpecialTextures", "(L" + RES_MGR + ";)Ljava/util/Set;", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lHaveSet);
            il.add(new FrameNode(F_FULL, 3, new Object[]{RES_MGR, ID, "java/util/Set"}, 0, new Object[]{}));
            il.add(new MethodInsnNode(INVOKESTATIC, ETF_MGR, "getInstance", "()L" + ETF_MGR + ";", false));
            il.add(new FieldInsnNode(GETFIELD, ETF_MGR, "EMISSIVE_SUFFIX_LIST", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[]{RES_MGR, ID, "java/util/Set", "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lRetFalse));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/String"));
            il.add(new LdcInsnNode(".png"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new LdcInsnNode(".png"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, ETF_UTILS2, "replaceIdentifier",
                    "(L" + ID + ";Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lRetTrue));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(IFNE, lRetTrue));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lRetFalse);
            il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, ID}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lRetTrue);
            il.add(new FrameNode(F_FULL, 2, new Object[]{RES_MGR, ID}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mEmissive);

        // public static int getPackIndex(String packId)
        MethodNode mPackIdx = new MethodNode(ACC_PUBLIC | ACC_STATIC, "getPackIndex", "(Ljava/lang/String;)I", null, null);
        {
            InsnList il = mPackIdx.instructions;
            LabelNode lHaveMap = new LabelNode();
            LabelNode lNotFound = new LabelNode();

            il.add(new MethodInsnNode(INVOKESTATIC, ETF_MGR, "getInstance", "()L" + ETF_MGR + ";", false));
            il.add(new VarInsnNode(ASTORE, 1)); // mgr
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "packOrderMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ASTORE, 2)); // map
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lHaveMap)); // wait: inverted! Jump to build if null or mgr != packOrderMgr
        }
        // Build mPackIdx cleanly:
        mPackIdx.instructions.clear();
        {
            InsnList il = mPackIdx.instructions;
            LabelNode lBuild = new LabelNode();
            LabelNode lLookup = new LabelNode();
            LabelNode lNotFound = new LabelNode();

            il.add(new MethodInsnNode(INVOKESTATIC, ETF_MGR, "getInstance", "()L" + ETF_MGR + ";", false));
            il.add(new VarInsnNode(ASTORE, 1)); // mgr
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "packOrderMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ASTORE, 2)); // map
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lBuild));
            il.add(new FieldInsnNode(GETSTATIC, OALGO_ETF_IDX, "packOrderMgr", "L" + ETF_MGR + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lLookup));

            il.add(lBuild);
            il.add(new FrameNode(F_FULL, 2, new Object[]{"java/lang/String", ETF_MGR}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, OALGO_ETF_IDX, "buildPackOrderMap", "(L" + ETF_MGR + ";)Ljava/util/Map;", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLookup);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"java/lang/String", ETF_MGR, "java/util/Map"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lNotFound));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new InsnNode(IRETURN));

            il.add(lNotFound);
            il.add(new FrameNode(F_FULL, 3, new Object[]{"java/lang/String", ETF_MGR, "java/util/Map"}, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_M1));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mPackIdx);

        // private static synchronized Map buildPackOrderMap(ETFManager mgr)
        MethodNode mBuildPack = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED, "buildPackOrderMap",
                "(L" + ETF_MGR + ";)Ljava/util/Map;", null, null);
        {
            InsnList il = mBuildPack.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ETF_MGR, "KNOWN_RESOURCEPACK_ORDER", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ASTORE, 1)); // list
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2)); // size
            il.add(new TypeInsnNode(NEW, "java/util/HashMap"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISHL));
            il.add(new IntInsnNode(BIPUSH, 16));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 3)); // map
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4)); // i

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[]{ETF_MGR, "java/util/ArrayList", INTEGER, "java/util/HashMap", INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            // Use putIfAbsent so indexOf semantics (first occurrence) match ArrayList.indexOf!
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));
            il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 4, new Object[]{ETF_MGR, "java/util/ArrayList", INTEGER, "java/util/HashMap"}, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "packOrderMgr", "L" + ETF_MGR + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(PUTSTATIC, OALGO_ETF_IDX, "packOrderMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mBuildPack);
        return cn;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif (
                name.startswith("asm-")
                and not any(
                    name.startswith(p)
                    for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
                )
                and asm_core is None
            ):
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    local_jdk = repo_root.parent / "_build" / "jdk25" / "bin"
    if local_jdk.is_dir():
        javac = local_jdk / ("javac.exe" if os.name == "nt" else "javac")
        java = local_jdk / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(target: str, mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "FusionEtfOptPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "FusionEtfOptPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".fusion_etf_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def handle_target(
    target: str,
    modified: tuple[str, ...],
    added: tuple[str, ...],
    jar_path: pathlib.Path,
    apply: bool,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in modified:
            if entry not in names:
                print(f"ERROR: {jar_path.name} missing {entry}", file=sys.stderr)
                return 2
        extracted = {entry: zf.read(entry) for entry in modified}
        for entry in added:
            if entry in names:
                extracted[entry] = zf.read(entry)

    with tempfile.TemporaryDirectory(prefix=f"fusion_etf_{target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(target, "check", work_dir)
        if not apply:
            if rc_check == 0:
                print(f"{jar_path.name} [{target}]: up-to-date")
            elif rc_check == 1:
                print(f"{jar_path.name} [{target}]: pending")
            return rc_check

        if rc_check == 0:
            print(f"{jar_path.name} [{target}]: already up-to-date")
            return 0
        if rc_check != 1:
            return 2

        rc_apply = run_asm(target, "apply", work_dir)
        if rc_apply != 0:
            return 2

        replacements = {entry: (work_dir / entry).read_bytes() for entry in modified}
        additions = {entry: (work_dir / entry).read_bytes() for entry in added}
        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(f"{jar_path.name} [{target}]: patched")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Optimize Fusion (SuperMartijn642-Suite) RAM/bake and ETF/EMF resource scans"
    )
    parser.add_argument("--target", required=True, choices=("supermartijn642", "etf"))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.target == "supermartijn642":
        return handle_target("supermartijn642", SM642_MODIFIED_CLASSES, SM642_ADDED_CLASSES, args.jar, args.apply)
    if args.target == "etf":
        return handle_target("etf", ETF_MODIFIED_CLASSES, ETF_ADDED_CLASSES, args.jar, args.apply)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
