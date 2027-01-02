#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x core clip/raycast/lighting/chunk-access
bugfix & zero-alloc patcher for Wave 6 (`iris-neoforge-1.12.5+mc26.4.1.jar` and
`sable-neoforge-26.4-2.0.7.jar`).

Fixes 10 strictly disjoint classes across 2 JARs (zero overlap with Wave 6
perf/render/net-mem patchers; zero fields or methods added to any @Mixin class):

1. `iris-neoforge-1.12.5+mc26.4.1.jar`:
   - `net/irisshaders/iris/compat/dh/DHMixinConfigPlugin`:
     * P0 root fix for `[oalgocraft-sable] BlockGetter hasSableClip=false` on
       client (and broken singleplayer integrated-server clip + plot lighting).
     * Replaces `IrisPlatformHelpers.getInstance().isModLoaded("distanthorizons")`
       (which triggers `ServiceLoader` -> `IrisForgeHelpers` verification ->
       premature `BlockAndLightGetter` & `BlockGetter` class loading 3.25s before
       `sable.mixins.json` prepares) with direct null-safe `FMLLoader.getCurrent()
       .getLoadingModList().getModFileById("distanthorizons") != null`.

2. `sable-neoforge-26.4-2.0.7.jar`:
   - `dev/ryanhcode/sable/mixin/clip_overwrite/BlockGetterMixin` (@Mixin interface):
     * Fixes `sable$ignoreMainLevel` being silently clobbered when `fromSub` or
       `toSub` replaces local `context` with `new ClipContext(...)`: captures
       `ignoreMainLevel` from the original `context` before replacement.
     * Replaces both `Vec3.distanceTo(Vec3)` (`Math.sqrt`) calls in `clip` with
       `Vec3.distanceToSqr(Vec3)`.
     * Preserves `patch_s50_jar_2_26_4.py`'s `SubLevelContainer.oalgo$isEmpty(Level)`
       head fast-path untouched.
   - `dev/ryanhcode/sable/mixin/plot/lighting/BlockAndTintGetterMixin` (@Mixin interface):
     * `getBrightness` & `getRawBrightness`: short-circuits when
       `container.oalgo$isEmptySelf()` and replaces `ChunkPos.containing(pos)` +
       `getPlot(ChunkPos)` with zero-alloc `inBounds(x >> 4, z >> 4)` +
       `getPlot(x >> 4, z >> 4)`.
   - `dev/ryanhcode/sable/mixin/plot/LevelChunkMixin` (@Mixin class):
     * `sable$postSetBlockState`: uses `pos` parameter (`aload_1`) directly
       (fixing re-entrant `setBlockState` dropped plot updates) and skips
       `Sable.HELPER.getContaining(...)` when `SubLevelContainer.oalgo$isEmpty(this.level)`.
     * `sable$setBlockState`: loads `this.sable$blockSet` once into a local and
       null-guards it before `getX()`/`getY()`/`getZ()` (fixing re-entrant NPE).
   - `dev/ryanhcode/sable/mixin/block_placement/EntityGetterMixin` (@Mixin interface):
     * `isUnobstructed`: hoists `!isRemoved() && blocksBuilding &&
       (ignore == null || !isPassengerOfSameVehicle(ignore))` before main-world
       `Shapes.joinIsNotEmpty` & sublevel checks, returns `false` immediately on
       main-world or sublevel hit, and skips `BoundingBox3d` + `getAllIntersecting`
       when `SubLevelContainer.oalgo$isEmpty(entity.level())`.
   - `dev/ryanhcode/sable/mixin/clip_overwrite/GameRendererMixin` (@Mixin class):
     * `sable$closerThan`: passes `Position` (`aload_1`) directly to
       `distanceSquaredWithSubLevels` (eliminates per-call `new Vec3(...)`).
     * `sable$raycast`: fast-paths directly to `original.call(...)` when
       `mc.level == null || SubLevelContainer.oalgo$isEmpty(mc.level)`.
   - `dev/ryanhcode/sable/mixin/plot/ClientChunkCacheMixin` (@Mixin class):
     * `getChunk`: null-guards `SubLevelContainer.getContainer(this.level)` so
       wrapped/fake client levels return early instead of throwing
       `IllegalStateException("Plot container not found in level")`, and
       replaces `new ChunkPos(x, z)` + `container.getChunk(ChunkPos)` with
       zero-alloc `container.oalgo$getChunk(x, z)`.
     * `drop`, `replaceBiomes`, `replaceWithPacketData`: null-guard
       `SubLevelContainer.getContainer(this.level)` cleanly.
   - `dev/ryanhcode/sable/mixin/plot/ServerChunkCacheMixin` (@Mixin class):
     * `getChunkNow`, `getChunkFutureMainThread`, `hasChunk`,
       `getChunkForLighting`, `isPositionTicking`, `getFullChunk`,
       `getVisibleChunkIfPresent`, `addRegionTicket`: null-guard
       `SubLevelContainer.getContainer(this.level)` so wrapped/fake server
       levels return early cleanly instead of throwing
       `IllegalStateException("Plot container not found in level")`.
   - `dev/ryanhcode/sable/mixin/plot/lighting/LevelChunkMixin` (@Mixin class):
     * `sable$getLightEngine`: guards `!container.oalgo$isEmptySelf()` and uses
       `inBounds(pos.x(), pos.z())` + `getPlot(pos.x(), pos.z())`.
   - `dev/ryanhcode/sable/neoforge/mixinhelper/compatibility/create/raycasts/SableRaycastHelper`:
     * 5-arg `rayCastUntilWithSublevels`: early-returns `mainResult` when
       `SubLevelContainer.oalgo$isEmpty(level)` and caches `Pose3dc` once per
       sublevel loop iteration.
     * 4-arg `(Level, Vec3, Vec3, Predicate)` overload: early-returns
       `RaycastHelper.rayTraceUntil(from, to, predicate)` when
       `SubLevelContainer.oalgo$isEmpty(level)` (avoids `BiPredicate` lambda alloc).

Uses OW2 ASM 9.x `ClassReader.accept(cn, 0)` + `ClassWriter(cr, COMPUTE_MAXS)`
(no `COMPUTE_FRAMES` or `EXPAND_FRAMES`), explicit `F_FULL` stack-map frames,
`CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` + `major <= 69`
verification, strips stale JAR signatures, preserves `ZIP_STORED` on nested JiJ
JARs, and writes atomically.

Usage:
  py -3 -B port/tools/patch_sable_core_fixes_26_4.py --check [--mods <dir> | <jar_or_dir>...] [--asm-dir <path>]
  py -3 -B port/tools/patch_sable_core_fixes_26_4.py --apply [--mods <dir> | <jar_or_dir>...] [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

IRIS_JAR_NAME = "iris-neoforge-1.12.5+mc26.4.1.jar"
SABLE_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
TARGET_JAR_NAMES = (IRIS_JAR_NAME, SABLE_JAR_NAME)

# jar_name -> list of (mode, class_entry)
TARGETS_BY_JAR: dict[str, list[tuple[str, str]]] = {
    IRIS_JAR_NAME: [
        ("iris_dh_plugin", "net/irisshaders/iris/compat/dh/DHMixinConfigPlugin.class"),
    ],
    SABLE_JAR_NAME: [
        ("block_getter_mixin", "dev/ryanhcode/sable/mixin/clip_overwrite/BlockGetterMixin.class"),
        ("block_and_tint_getter_mixin", "dev/ryanhcode/sable/mixin/plot/lighting/BlockAndTintGetterMixin.class"),
        ("plot_level_chunk_mixin", "dev/ryanhcode/sable/mixin/plot/LevelChunkMixin.class"),
        ("entity_getter_mixin", "dev/ryanhcode/sable/mixin/block_placement/EntityGetterMixin.class"),
        ("game_renderer_mixin", "dev/ryanhcode/sable/mixin/clip_overwrite/GameRendererMixin.class"),
        ("client_chunk_cache_mixin", "dev/ryanhcode/sable/mixin/plot/ClientChunkCacheMixin.class"),
        ("server_chunk_cache_mixin", "dev/ryanhcode/sable/mixin/plot/ServerChunkCacheMixin.class"),
        ("lighting_level_chunk_mixin", "dev/ryanhcode/sable/mixin/plot/lighting/LevelChunkMixin.class"),
        ("sable_raycast_helper", "dev/ryanhcode/sable/neoforge/mixinhelper/compatibility/create/raycasts/SableRaycastHelper.class"),
    ],
}

JAVA_PATCHER = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSableCoreFixes264 {
    static final String FML_LOADER = "net/neoforged/fml/loading/FMLLoader";
    static final String LOADING_MOD_LIST = "net/neoforged/fml/loading/LoadingModList";
    static final String MOD_FILE_INFO = "net/neoforged/fml/loading/moddiscovery/ModFileInfo";
    static final String IRIS_PLATFORM_HELPERS = "net/irisshaders/iris/platform/IrisPlatformHelpers";

    static final String SLC = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    static final String CLIENT_SLC = "dev/ryanhcode/sable/api/sublevel/ClientSubLevelContainer";
    static final String SERVER_SLC = "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer";
    static final String SABLE = "dev/ryanhcode/sable/Sable";
    static final String COMPANION = "dev/ryanhcode/sable/ActiveSableCompanion";
    static final String SUBLEVEL = "dev/ryanhcode/sable/sublevel/SubLevel";
    static final String LEVEL_PLOT = "dev/ryanhcode/sable/sublevel/plot/LevelPlot";
    static final String CLIP_CTX_EXT = "dev/ryanhcode/sable/mixinterface/clip_overwrite/ClipContextExtension";
    static final String LEVEL_POSE_EXT = "dev/ryanhcode/sable/mixinterface/clip_overwrite/LevelPoseProviderExtension";
    static final String POSE3D = "dev/ryanhcode/sable/companion/math/Pose3d";
    static final String POSE3DC = "dev/ryanhcode/sable/companion/math/Pose3dc";
    static final String BBOX3D = "dev/ryanhcode/sable/companion/math/BoundingBox3d";
    static final String BBOX3DC = "dev/ryanhcode/sable/companion/math/BoundingBox3dc";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String BLOCK_GETTER = "net/minecraft/world/level/BlockGetter";
    static final String CLIP_CTX = "net/minecraft/world/level/ClipContext";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String VEC3I = "net/minecraft/core/Vec3i";
    static final String POSITION = "net/minecraft/core/Position";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    static final String CHUNK_SOURCE = "net/minecraft/world/level/chunk/ChunkSource";
    static final String CHUNK_STATUS = "net/minecraft/world/level/chunk/status/ChunkStatus";
    static final String LIGHT_ENGINE = "net/minecraft/world/level/lighting/LevelLightEngine";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String HIT_RESULT = "net/minecraft/world/phys/HitResult";
    static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    static final String SHAPES = "net/minecraft/world/phys/shapes/Shapes";
    static final String BOOLEAN_OP = "net/minecraft/world/phys/shapes/BooleanOp";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    static final String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    static final String FRIENDLY_BUF = "net/minecraft/network/FriendlyByteBuf";
    static final String CHUNK_PKT_DATA = "net/minecraft/network/protocol/game/ClientboundLevelChunkPacketData";
    static final String TICKET_TYPE = "net/minecraft/server/level/TicketType";
    static final String OPERATION = "com/llamalad7/mixinextras/injector/wrapoperation/Operation";
    static final String RAYCAST_HELPER = "com/simibubi/create/foundation/utility/RaycastHelper";
    static final String PRED_TRACE_RESULT = "com/simibubi/create/foundation/utility/RaycastHelper$PredicateTraceResult";

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ((owner == null || owner.equals(mi.owner))
                        && (name == null || name.equals(mi.name))
                        && (desc == null || desc.equals(mi.desc))) {
                    return true;
                }
            }
        }
        return false;
    }

    static int countMethodCall(MethodNode mn, String owner, String name, String desc) {
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ((owner == null || owner.equals(mi.owner))
                        && (name == null || name.equals(mi.name))
                        && (desc == null || desc.equals(mi.desc))) {
                    c++;
                }
            }
        }
        return c;
    }

    static int countFieldGet(MethodNode mn, String owner, String name) {
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && owner.equals(fi.owner) && name.equals(fi.name)) {
                c++;
            }
        }
        return c;
    }

    static boolean hasNewInsn(MethodNode mn, String type) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && type.equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static int computeMaxLocals(MethodNode mn) {
        int max = (mn.access & Opcodes.ACC_STATIC) == 0 ? 1 : 0;
        for (Type t : Type.getArgumentTypes(mn.desc)) {
            max += t.getSize();
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi) {
                int op = vi.getOpcode();
                int size = (op == Opcodes.LLOAD || op == Opcodes.DLOAD
                        || op == Opcodes.LSTORE || op == Opcodes.DSTORE) ? 2 : 1;
                max = Math.max(max, vi.var + size);
            } else if (n instanceof IincInsnNode ii) {
                max = Math.max(max, ii.var + 1);
            }
        }
        return max;
    }

    static int frameLocalSlotCount(List<Object> locals) {
        if (locals == null) return 0;
        int slots = 0;
        for (Object item : locals) {
            if (Opcodes.LONG.equals(item) || Opcodes.DOUBLE.equals(item)) {
                slots += 2;
            } else {
                slots += 1;
            }
        }
        return slots;
    }

    static FrameNode frameFull(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    static FrameNode frameFull(List<Object> locals, Object[] stack) {
        Object[] arr = locals.toArray(new Object[0]);
        return new FrameNode(Opcodes.F_FULL, arr.length, arr, stack.length, stack);
    }

    static void convertFramesToFull(ClassNode cn, MethodNode m) {
        List<Object> cur = new ArrayList<>();
        if ((m.access & Opcodes.ACC_STATIC) == 0) {
            cur.add("<init>".equals(m.name) ? Opcodes.UNINITIALIZED_THIS : cn.name);
        }
        for (Type t : Type.getArgumentTypes(m.desc)) {
            cur.add(switch (t.getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
                case Type.FLOAT -> Opcodes.FLOAT;
                case Type.LONG -> Opcodes.LONG;
                case Type.DOUBLE -> Opcodes.DOUBLE;
                default -> t.getInternalName();
            });
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                List<Object> stack;
                switch (fn.type) {
                    case Opcodes.F_NEW, Opcodes.F_FULL -> {
                        cur = new ArrayList<>(fn.local != null ? fn.local : List.of());
                        stack = new ArrayList<>(fn.stack != null ? fn.stack : List.of());
                    }
                    case Opcodes.F_APPEND -> {
                        if (fn.local != null) cur.addAll(fn.local);
                        stack = new ArrayList<>();
                    }
                    case Opcodes.F_CHOP -> {
                        int chop = fn.local != null ? fn.local.size() : 0;
                        for (int i = 0; i < chop && !cur.isEmpty(); i++) cur.remove(cur.size() - 1);
                        stack = new ArrayList<>();
                    }
                    case Opcodes.F_SAME -> stack = new ArrayList<>();
                    case Opcodes.F_SAME1 -> stack = new ArrayList<>(fn.stack != null ? fn.stack : List.of());
                    default -> throw new IllegalStateException("Unexpected frame type: " + fn.type);
                }
                fn.type = Opcodes.F_FULL;
                fn.local = new ArrayList<>(cur);
                fn.stack = stack;
            }
        }
    }

    // -------------------------------------------------------------------------
    // Target 1: net/irisshaders/iris/compat/dh/DHMixinConfigPlugin
    // -------------------------------------------------------------------------
    static boolean patchIrisDhPlugin(ClassNode cn, boolean apply) {
        MethodNode mn = requireMethod(cn, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z");
        boolean already = hasMethodCall(mn, FML_LOADER, "getCurrent", "()L" + FML_LOADER + ";")
                && hasMethodCall(mn, LOADING_MOD_LIST, "getModFileById", "(Ljava/lang/String;)L" + MOD_FILE_INFO + ";")
                && !hasMethodCall(mn, IRIS_PLATFORM_HELPERS, null, null);
        if (already) return false;
        if (!hasMethodCall(mn, IRIS_PLATFORM_HELPERS, "isModLoaded", "(Ljava/lang/String;)Z")) {
            throw new IllegalStateException("Unexpected DHMixinConfigPlugin.shouldApplyMixin bytecode");
        }
        if (!apply) return true;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        InsnList il = mn.instructions;
        LabelNode lFalse = new LabelNode();

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_LOADER, "getCurrent", "()L" + FML_LOADER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FML_LOADER, "getLoadingModList", "()L" + LOADING_MOD_LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode("distanthorizons"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOADING_MOD_LIST, "getModFileById", "(Ljava/lang/String;)L" + MOD_FILE_INFO + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(frameFull(new Object[]{cn.name, "java/lang/String", "java/lang/String"}, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // Target 2: dev/ryanhcode/sable/mixin/clip_overwrite/BlockGetterMixin
    // -------------------------------------------------------------------------
    static boolean patchBlockGetterMixin(ClassNode cn, boolean apply) {
        MethodNode mn = requireMethod(cn, "clip", "(L" + CLIP_CTX + ";)Lnet/minecraft/world/phys/BlockHitResult;");
        AbstractInsnNode firstNewClip = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && CLIP_CTX.equals(ti.desc)) {
                firstNewClip = n;
                break;
            }
        }
        if (firstNewClip == null) {
            throw new IllegalStateException("BlockGetterMixin.clip missing NEW ClipContext");
        }

        int ignoreBefore = 0;
        int ignoreAfter = 0;
        MethodInsnNode lateIgnoreCall = null;
        boolean pastFirstNew = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n == firstNewClip) pastFirstNew = true;
            if (n instanceof MethodInsnNode mi && CLIP_CTX_EXT.equals(mi.owner)
                    && "sable$isIgnoreMainLevel".equals(mi.name) && "()Z".equals(mi.desc)) {
                if (pastFirstNew) {
                    ignoreAfter++;
                    lateIgnoreCall = mi;
                } else {
                    ignoreBefore++;
                }
            }
        }

        int distToCount = countMethodCall(mn, VEC3, "distanceTo", "(L" + VEC3 + ";)D");
        int distToSqrCount = countMethodCall(mn, VEC3, "distanceToSqr", "(L" + VEC3 + ";)D");

        boolean already = (ignoreAfter == 0 && ignoreBefore >= 1 && distToCount == 0 && distToSqrCount >= 2);
        if (already) return false;
        if (ignoreAfter != 1 || lateIgnoreCall == null || distToCount != 2) {
            throw new IllegalStateException("Unexpected BlockGetterMixin.clip shape: ignoreBefore=" + ignoreBefore
                    + " ignoreAfter=" + ignoreAfter + " distTo=" + distToCount + " distToSqr=" + distToSqrCount);
        }
        if (!apply) return true;

        // 1) Locate ASTORE 5 right after sable$getSubLevelIgnoring()
        MethodInsnNode getSubIgnoring = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && CLIP_CTX_EXT.equals(mi.owner)
                    && "sable$getSubLevelIgnoring".equals(mi.name)) {
                getSubIgnoring = mi;
                break;
            }
        }
        if (getSubIgnoring == null) {
            throw new IllegalStateException("BlockGetterMixin.clip missing sable$getSubLevelIgnoring");
        }
        VarInsnNode storePred = null;
        for (AbstractInsnNode n = getSubIgnoring.getNext(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                storePred = vi;
                break;
            }
        }
        if (storePred == null) {
            throw new IllegalStateException("BlockGetterMixin.clip missing ASTORE 5 after sable$getSubLevelIgnoring");
        }
        AbstractInsnNode afterStorePred = nextReal(storePred.getNext());
        if (!(afterStorePred instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && SABLE.equals(fi.owner) && "HELPER".equals(fi.name))) {
            throw new IllegalStateException("Expected GETSTATIC Sable.HELPER after ASTORE 5");
        }

        // 2) Match the 9-insn late sable$isIgnoreMainLevel check:
        //    ALOAD 1; INSTANCEOF ClipContextExtension; IFEQ L_else;
        //    ALOAD 1; CHECKCAST ClipContextExtension; ASTORE tmp; ALOAD tmp;
        //    INVOKEINTERFACE sable$isIgnoreMainLevel; IFEQ L_else
        AbstractInsnNode nAloadTmp = prevReal(lateIgnoreCall.getPrevious());
        AbstractInsnNode nAstoreTmp = prevReal(nAloadTmp != null ? nAloadTmp.getPrevious() : null);
        AbstractInsnNode nCheckcast = prevReal(nAstoreTmp != null ? nAstoreTmp.getPrevious() : null);
        AbstractInsnNode nAload1b = prevReal(nCheckcast != null ? nCheckcast.getPrevious() : null);
        AbstractInsnNode nIfeq1 = prevReal(nAload1b != null ? nAload1b.getPrevious() : null);
        AbstractInsnNode nInstanceof = prevReal(nIfeq1 != null ? nIfeq1.getPrevious() : null);
        AbstractInsnNode nAload1a = prevReal(nInstanceof != null ? nInstanceof.getPrevious() : null);
        AbstractInsnNode nIfeq2 = nextReal(lateIgnoreCall.getNext());

        if (!(nAload1a instanceof VarInsnNode v1a && v1a.getOpcode() == Opcodes.ALOAD && v1a.var == 1
                && nInstanceof instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && CLIP_CTX_EXT.equals(ti.desc)
                && nIfeq1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFEQ
                && nAload1b instanceof VarInsnNode v1b && v1b.getOpcode() == Opcodes.ALOAD && v1b.var == 1
                && nCheckcast instanceof TypeInsnNode tc && tc.getOpcode() == Opcodes.CHECKCAST && CLIP_CTX_EXT.equals(tc.desc)
                && nAstoreTmp instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ASTORE
                && nAloadTmp instanceof VarInsnNode vld && vld.getOpcode() == Opcodes.ALOAD && vld.var == vst.var
                && nIfeq2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFEQ
                && j1.label == j2.label)) {
            throw new IllegalStateException("Unexpected late sable$isIgnoreMainLevel pattern in BlockGetterMixin.clip");
        }
        LabelNode elseLabel = j2.label;

        // 3) Convert existing compressed frames in this method to explicit F_FULL before adding ignoreSlot
        convertFramesToFull(cn, mn);

        // 4) Allocate a fresh local slot for ignoreMainLevel
        int ignoreSlot = computeMaxLocals(mn);

        // 5) Insert capture sequence immediately after ASTORE 5
        InsnList capture = new InsnList();
        LabelNode afterCapture = new LabelNode();
        capture.add(new InsnNode(Opcodes.ICONST_0));
        capture.add(new VarInsnNode(Opcodes.ISTORE, ignoreSlot));
        capture.add(new VarInsnNode(Opcodes.ALOAD, 1));
        capture.add(new TypeInsnNode(Opcodes.INSTANCEOF, CLIP_CTX_EXT));
        capture.add(new JumpInsnNode(Opcodes.IFEQ, afterCapture));
        capture.add(new VarInsnNode(Opcodes.ALOAD, 1));
        capture.add(new TypeInsnNode(Opcodes.CHECKCAST, CLIP_CTX_EXT));
        capture.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CLIP_CTX_EXT, "sable$isIgnoreMainLevel", "()Z", true));
        capture.add(new VarInsnNode(Opcodes.ISTORE, ignoreSlot));
        capture.add(afterCapture);
        List<Object> capLocals = new ArrayList<>();
        capLocals.add(cn.name);
        capLocals.add(CLIP_CTX);
        capLocals.add(BLOCK_GETTER);
        capLocals.add(LEVEL);
        capLocals.add(SUBLEVEL);
        capLocals.add("java/util/function/Predicate");
        while (frameLocalSlotCount(capLocals) < ignoreSlot) {
            capLocals.add(Opcodes.TOP);
        }
        capLocals.add(Opcodes.INTEGER);
        FrameNode capFrame = frameFull(capLocals, new Object[0]);
        capture.add(capFrame);
        mn.instructions.insert(storePred, capture);

        // 6) Replace the 9-insn late check with ILOAD ignoreSlot; IFEQ elseLabel
        //    (preserve any LabelNode/LineNumberNode inside the range just in case)
        VarInsnNode loadIgnore = new VarInsnNode(Opcodes.ILOAD, ignoreSlot);
        JumpInsnNode branchElse = new JumpInsnNode(Opcodes.IFEQ, elseLabel);
        mn.instructions.insertBefore(nAload1a, loadIgnore);
        mn.instructions.insert(loadIgnore, branchElse);
        AbstractInsnNode[] toRemove = new AbstractInsnNode[]{
            nAload1a, nInstanceof, nIfeq1, nAload1b, nCheckcast, nAstoreTmp, nAloadTmp, lateIgnoreCall, nIfeq2
        };
        for (AbstractInsnNode r : toRemove) {
            mn.instructions.remove(r);
        }

        // 7) Pad every FrameNode strictly between capFrame and loadIgnore with ignoreSlot = INTEGER
        for (AbstractInsnNode n = capFrame.getNext(); n != null && n != loadIgnore; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type != Opcodes.F_FULL) {
                    throw new IllegalStateException("Expected F_FULL frame in BlockGetterMixin.clip, got " + fn.type);
                }
                List<Object> locs = new ArrayList<>(fn.local != null ? fn.local : List.of());
                int curSlots = frameLocalSlotCount(locs);
                if (curSlots > ignoreSlot) {
                    throw new IllegalStateException("Frame slot count " + curSlots + " > ignoreSlot " + ignoreSlot);
                }
                while (curSlots < ignoreSlot) {
                    locs.add(Opcodes.TOP);
                    curSlots++;
                }
                locs.add(Opcodes.INTEGER);
                fn.local = locs;
            }
        }

        // 7) Replace both Vec3.distanceTo with Vec3.distanceToSqr
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && VEC3.equals(mi.owner) && "distanceTo".equals(mi.name) && ("(L" + VEC3 + ";)D").equals(mi.desc)) {
                mi.name = "distanceToSqr";
                replaced++;
            }
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 Vec3.distanceTo replacements, got " + replaced);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Target 3: dev/ryanhcode/sable/mixin/plot/lighting/BlockAndTintGetterMixin
    // -------------------------------------------------------------------------
    static boolean patchBlockAndTintMethod(MethodNode mn, int expectedPosSlot, boolean apply) {
        boolean already = hasMethodCall(mn, SLC, "oalgo$isEmptySelf", "()Z")
                && hasMethodCall(mn, SLC, "inBounds", "(II)Z")
                && hasMethodCall(mn, SLC, "getPlot", "(II)L" + LEVEL_PLOT + ";")
                && !hasMethodCall(mn, CHUNK_POS, "containing", null);
        if (already) return false;

        // Locate IFNULL L_done after sable$getPlotContainer -> ASTORE containerSlot; ALOAD containerSlot; IFNULL L_done
        MethodInsnNode containingCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && CHUNK_POS.equals(mi.owner) && "containing".equals(mi.name)
                    && ("(L" + BLOCK_POS + ";)L" + CHUNK_POS + ";").equals(mi.desc)) {
                containingCall = mi;
                break;
            }
        }
        if (containingCall == null) {
            throw new IllegalStateException("Missing ChunkPos.containing in " + mn.name + mn.desc);
        }
        AbstractInsnNode nLoadPos = prevReal(containingCall.getPrevious());
        AbstractInsnNode nLoadCont = prevReal(nLoadPos != null ? nLoadPos.getPrevious() : null);
        AbstractInsnNode nIfeqSrv = prevReal(nLoadCont != null ? nLoadCont.getPrevious() : null);
        AbstractInsnNode nGetPlot = nextReal(containingCall.getNext());
        if (!(nLoadPos instanceof VarInsnNode vp && vp.getOpcode() == Opcodes.ALOAD && vp.var == expectedPosSlot
                && nLoadCont instanceof VarInsnNode vc && vc.getOpcode() == Opcodes.ALOAD
                && nIfeqSrv instanceof JumpInsnNode jDone && jDone.getOpcode() == Opcodes.IFEQ
                && nGetPlot instanceof MethodInsnNode mPlot && mPlot.getOpcode() == Opcodes.INVOKEVIRTUAL
                && SLC.equals(mPlot.owner) && "getPlot".equals(mPlot.name)
                && ("(L" + CHUNK_POS + ";)L" + LEVEL_PLOT + ";").equals(mPlot.desc))) {
            throw new IllegalStateException("Unexpected ChunkPos.containing pattern in " + mn.name + mn.desc);
        }
        // Also find IFNULL L_done right after ASTORE containerSlot to hoist oalgo$isEmptySelf before instanceof ServerLevel
        JumpInsnNode jNullCont = null;
        for (AbstractInsnNode n = nIfeqSrv.getPrevious(); n != null; n = n.getPrevious()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL && j.label == jDone.label) {
                jNullCont = j;
                break;
            }
        }
        if (jNullCont == null) {
            throw new IllegalStateException("Missing container IFNULL in " + mn.name + mn.desc);
        }
        if (!apply) return true;

        int containerSlot = vc.var;
        LabelNode doneLabel = jDone.label;
        int cxSlot = computeMaxLocals(mn);
        int czSlot = cxSlot + 1;

        // Insert fast empty check right after container != null
        InsnList emptyGuard = new InsnList();
        emptyGuard.add(new VarInsnNode(Opcodes.ALOAD, containerSlot));
        emptyGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "oalgo$isEmptySelf", "()Z", false));
        emptyGuard.add(new JumpInsnNode(Opcodes.IFNE, doneLabel));
        mn.instructions.insert(jNullCont, emptyGuard);

        // Replace ALOAD cont; ALOAD pos; INVOKESTATIC ChunkPos.containing; INVOKEVIRTUAL getPlot(ChunkPos)
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, expectedPosSlot));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
        repl.add(new InsnNode(Opcodes.ICONST_4));
        repl.add(new InsnNode(Opcodes.ISHR));
        repl.add(new VarInsnNode(Opcodes.ISTORE, cxSlot));
        repl.add(new VarInsnNode(Opcodes.ALOAD, expectedPosSlot));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
        repl.add(new InsnNode(Opcodes.ICONST_4));
        repl.add(new InsnNode(Opcodes.ISHR));
        repl.add(new VarInsnNode(Opcodes.ISTORE, czSlot));
        repl.add(new VarInsnNode(Opcodes.ALOAD, containerSlot));
        repl.add(new VarInsnNode(Opcodes.ILOAD, cxSlot));
        repl.add(new VarInsnNode(Opcodes.ILOAD, czSlot));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "inBounds", "(II)Z", false));
        repl.add(new JumpInsnNode(Opcodes.IFEQ, doneLabel));
        repl.add(new VarInsnNode(Opcodes.ALOAD, containerSlot));
        repl.add(new VarInsnNode(Opcodes.ILOAD, cxSlot));
        repl.add(new VarInsnNode(Opcodes.ILOAD, czSlot));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "getPlot", "(II)L" + LEVEL_PLOT + ";", false));

        mn.instructions.insertBefore(nLoadCont, repl);
        mn.instructions.remove(nLoadCont);
        mn.instructions.remove(nLoadPos);
        mn.instructions.remove(containingCall);
        mn.instructions.remove(nGetPlot);
        return true;
    }

    static boolean patchBlockAndTintGetterMixin(ClassNode cn, boolean apply) {
        MethodNode m1 = requireMethod(cn, "getBrightness", "(Lnet/minecraft/world/level/LightLayer;L" + BLOCK_POS + ";)I");
        MethodNode m2 = requireMethod(cn, "getRawBrightness", "(L" + BLOCK_POS + ";I)I");
        boolean c1 = patchBlockAndTintMethod(m1, 2, apply);
        boolean c2 = patchBlockAndTintMethod(m2, 1, apply);
        return c1 || c2;
    }

    // -------------------------------------------------------------------------
    // Target 4: dev/ryanhcode/sable/mixin/plot/LevelChunkMixin
    // -------------------------------------------------------------------------
    static boolean patchPlotLevelChunkMixin(ClassNode cn, boolean apply) {
        boolean changed = false;

        // 4A) sable$postSetBlockState: use param pos (aload_1) directly + guard !oalgo$isEmpty(this.level)
        MethodNode mPost = requireMethod(cn, "sable$postSetBlockState",
                "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";IL" + CIR + ";)V");
        boolean postAlready = hasMethodCall(mPost, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")
                && countFieldGet(mPost, cn.name, "sable$blockSet") == 0;
        if (!postAlready) {
            if (apply) {
                mPost.instructions.clear();
                if (mPost.tryCatchBlocks != null) mPost.tryCatchBlocks.clear();
                if (mPost.localVariables != null) mPost.localVariables.clear();

                InsnList il = mPost.instructions;
                LabelNode lClear = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lClear));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lClear));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "HELPER", "L" + COMPANION + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPANION, "getContaining",
                        "(L" + LEVEL + ";L" + VEC3I + ";)L" + SUBLEVEL + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lClear));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUBLEVEL, "getPlot", "()L" + LEVEL_PLOT + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_PLOT, "onBlockChange",
                        "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
                il.add(lClear);
                il.add(frameFull(new Object[]{cn.name, BLOCK_POS, BLOCK_STATE, Opcodes.INTEGER, CIR}, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$blockSet", "L" + BLOCK_POS + ";"));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            changed = true;
        }

        // 4B) sable$setBlockState: load this.sable$blockSet once & null-guard before getX/getY/getZ
        MethodNode mSet = requireMethod(cn, "sable$setBlockState",
                "(Lnet/minecraft/world/level/chunk/LevelChunkSection;IIIL" + BLOCK_STATE + ";L" + OPERATION + ";)L" + BLOCK_STATE + ";");
        int gets = countFieldGet(mSet, cn.name, "sable$blockSet");
        if (gets != 1) {
            if (gets != 3) {
                throw new IllegalStateException("Unexpected sable$blockSet GETFIELD count in sable$setBlockState: " + gets);
            }
            // Find the 3 GETFIELD sable$blockSet sequences
            List<FieldInsnNode> fGets = new ArrayList<>();
            for (AbstractInsnNode n = mSet.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "sable$blockSet".equals(fi.name)) {
                    fGets.add(fi);
                }
            }
            AbstractInsnNode a0 = prevReal(fGets.get(0).getPrevious());
            AbstractInsnNode jEq = prevReal(a0 != null ? a0.getPrevious() : null);
            AbstractInsnNode mX = nextReal(fGets.get(0).getNext());
            AbstractInsnNode sX = nextReal(mX != null ? mX.getNext() : null);
            AbstractInsnNode a1 = prevReal(fGets.get(1).getPrevious());
            AbstractInsnNode mY = nextReal(fGets.get(1).getNext());
            AbstractInsnNode sY = nextReal(mY != null ? mY.getNext() : null);
            AbstractInsnNode a2 = prevReal(fGets.get(2).getPrevious());
            AbstractInsnNode mZ = nextReal(fGets.get(2).getNext());
            AbstractInsnNode sZ = nextReal(mZ != null ? mZ.getNext() : null);

            if (!(jEq instanceof JumpInsnNode jSkip && jSkip.getOpcode() == Opcodes.IF_ACMPEQ
                    && a0 instanceof VarInsnNode va0 && va0.getOpcode() == Opcodes.ALOAD && va0.var == 0
                    && a1 instanceof VarInsnNode va1 && va1.getOpcode() == Opcodes.ALOAD && va1.var == 0
                    && a2 instanceof VarInsnNode va2 && va2.getOpcode() == Opcodes.ALOAD && va2.var == 0
                    && mX instanceof MethodInsnNode mmX && "getX".equals(mmX.name)
                    && mY instanceof MethodInsnNode mmY && "getY".equals(mmY.name)
                    && mZ instanceof MethodInsnNode mmZ && "getZ".equals(mmZ.name)
                    && sX instanceof VarInsnNode vsX && vsX.getOpcode() == Opcodes.ISTORE
                    && sY instanceof VarInsnNode vsY && vsY.getOpcode() == Opcodes.ISTORE
                    && sZ instanceof VarInsnNode vsZ && vsZ.getOpcode() == Opcodes.ISTORE)) {
                throw new IllegalStateException("Unexpected sable$setBlockState getX/Y/Z pattern");
            }
            if (apply) {
                int posSlot = computeMaxLocals(mSet);
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                repl.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$blockSet", "L" + BLOCK_POS + ";"));
                repl.add(new VarInsnNode(Opcodes.ASTORE, posSlot));
                repl.add(new VarInsnNode(Opcodes.ALOAD, posSlot));
                repl.add(new JumpInsnNode(Opcodes.IFNULL, jSkip.label));
                repl.add(new VarInsnNode(Opcodes.ALOAD, posSlot));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false));
                repl.add(new VarInsnNode(Opcodes.ISTORE, vsX.var));
                repl.add(new VarInsnNode(Opcodes.ALOAD, posSlot));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false));
                repl.add(new VarInsnNode(Opcodes.ISTORE, vsY.var));
                repl.add(new VarInsnNode(Opcodes.ALOAD, posSlot));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false));
                repl.add(new VarInsnNode(Opcodes.ISTORE, vsZ.var));

                mSet.instructions.insertBefore(a0, repl);
                AbstractInsnNode[] old = new AbstractInsnNode[]{
                    a0, fGets.get(0), mX, sX,
                    a1, fGets.get(1), mY, sY,
                    a2, fGets.get(2), mZ, sZ
                };
                for (AbstractInsnNode r : old) {
                    mSet.instructions.remove(r);
                }
            }
            changed = true;
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // Target 5: dev/ryanhcode/sable/mixin/block_placement/EntityGetterMixin
    // -------------------------------------------------------------------------
    static boolean patchEntityGetterMixin(ClassNode cn, boolean apply) {
        MethodNode mn = requireMethod(cn, "isUnobstructed", "(L" + ENTITY + ";L" + VOXEL_SHAPE + ";)Z");
        if (hasMethodCall(mn, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            return false;
        }
        if (!hasMethodCall(mn, COMPANION, "getAllIntersecting", "(L" + LEVEL + ";L" + BBOX3DC + ";)Ljava/lang/Iterable;")) {
            throw new IllegalStateException("Unexpected EntityGetterMixin.isUnobstructed bytecode");
        }
        if (!apply) return true;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        InsnList il = mn.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lOuterLoop = new LabelNode();
        LabelNode lCheckMain = new LabelNode();
        LabelNode lSubLoop = new LabelNode();
        LabelNode lRetTrue = new LabelNode();

        // if (shape.isEmpty()) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Iterator<Entity> it = this.getEntities(ignoreEntity, shape.bounds()).iterator();
        il.add(lNotEmpty);
        il.add(frameFull(new Object[]{cn.name, ENTITY, VOXEL_SHAPE}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VOXEL_SHAPE, "bounds", "()L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, cn.name, "getEntities",
                "(L" + ENTITY + ";L" + AABB + ";)Ljava/util/List;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // while (it.hasNext())
        il.add(lOuterLoop);
        il.add(frameFull(new Object[]{cn.name, ENTITY, VOXEL_SHAPE, "java/util/Iterator"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENTITY));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Hoisted cheap entity filters BEFORE any VoxelShape / BoundingBox3d / getAllIntersecting work:
        // if (entity.isRemoved() || !entity.blocksBuilding || (ignore != null && entity.isPassengerOfSameVehicle(ignore))) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isRemoved", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOuterLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY, "blocksBuilding", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOuterLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckMain));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isPassengerOfSameVehicle", "(L" + ENTITY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOuterLoop));

        // Main-world check with immediate early-return false on hit
        il.add(lCheckMain);
        il.add(frameFull(new Object[]{cn.name, ENTITY, VOXEL_SHAPE, "java/util/Iterator", ENTITY}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SHAPES, "create", "(L" + AABB + ";)L" + VOXEL_SHAPE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOLEAN_OP, "AND", "L" + BOOLEAN_OP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SHAPES, "joinIsNotEmpty",
                "(L" + VOXEL_SHAPE + ";L" + VOXEL_SHAPE + ";L" + BOOLEAN_OP + ";)Z", false));
        LabelNode lNotMainHit = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotMainHit));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Empty-dimension fast path: skip BoundingBox3d + getAllIntersecting when 0 sublevels
        il.add(lNotMainHit);
        il.add(frameFull(new Object[]{cn.name, ENTITY, VOXEL_SHAPE, "java/util/Iterator", ENTITY, AABB}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lOuterLoop));

        // Query intersecting sublevels
        il.add(new TypeInsnNode(Opcodes.NEW, BBOX3D));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BBOX3D, "<init>", "(L" + AABB + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new LdcInsnNode(Double.valueOf(1.5d)));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX3D, "expand", "(DL" + BBOX3D + ";)L" + BBOX3D + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "HELPER", "L" + COMPANION + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPANION, "getAllIntersecting",
                "(L" + LEVEL + ";L" + BBOX3DC + ";)Ljava/lang/Iterable;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // while (subIt.hasNext())
        il.add(lSubLoop);
        il.add(frameFull(new Object[]{cn.name, ENTITY, VOXEL_SHAPE, "java/util/Iterator", ENTITY, AABB, LEVEL, BBOX3D, "java/util/Iterator"}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOuterLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SUBLEVEL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new TypeInsnNode(Opcodes.NEW, BBOX3D));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BBOX3D, "<init>", "(L" + AABB + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUBLEVEL, "logicalPose", "()L" + POSE3D + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX3D, "transformInverse",
                "(L" + POSE3DC + ";L" + BBOX3D + ";)L" + BBOX3D + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new LdcInsnNode(Double.valueOf(-0.046875d)));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX3D, "expand", "(DL" + BBOX3D + ";)L" + BBOX3D + ";", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX3D, "toMojang", "()L" + AABB + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SHAPES, "create", "(L" + AABB + ";)L" + VOXEL_SHAPE + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOLEAN_OP, "AND", "L" + BOOLEAN_OP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SHAPES, "joinIsNotEmpty",
                "(L" + VOXEL_SHAPE + ";L" + VOXEL_SHAPE + ";L" + BOOLEAN_OP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lSubLoop));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // return true;
        il.add(lRetTrue);
        il.add(frameFull(new Object[]{cn.name, ENTITY, VOXEL_SHAPE, "java/util/Iterator"}, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // Target 6: dev/ryanhcode/sable/mixin/clip_overwrite/GameRendererMixin
    // -------------------------------------------------------------------------
    static boolean patchGameRendererMixin(ClassNode cn, boolean apply) {
        boolean changed = false;

        // 6A) sable$closerThan: drop redundant new Vec3(pos.x(), pos.y(), pos.z())
        MethodNode mCloser = requireMethod(cn, "sable$closerThan", "(L" + VEC3 + ";L" + POSITION + ";D)Z");
        if (hasNewInsn(mCloser, VEC3)) {
            TypeInsnNode newVec = null;
            for (AbstractInsnNode n = mCloser.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && VEC3.equals(ti.desc)) {
                    newVec = ti;
                    break;
                }
            }
            AbstractInsnNode initVec = newVec;
            while (initVec != null) {
                if (initVec instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && VEC3.equals(mi.owner) && "<init>".equals(mi.name) && "(DDD)V".equals(mi.desc)) {
                    break;
                }
                initVec = initVec.getNext();
            }
            if (newVec == null || initVec == null) {
                throw new IllegalStateException("Unexpected NEW Vec3 pattern in GameRendererMixin.sable$closerThan");
            }
            if (apply) {
                mCloser.instructions.insertBefore(newVec, new VarInsnNode(Opcodes.ALOAD, 1));
                AbstractInsnNode cur = newVec;
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    if (!(cur instanceof LabelNode || cur instanceof LineNumberNode)) {
                        mCloser.instructions.remove(cur);
                    }
                    if (cur == initVec) break;
                    cur = next;
                }
            }
            changed = true;
        }

        // 6B) sable$raycast: fast-path original.call when mc.level == null || oalgo$isEmpty(mc.level)
        MethodNode mRay = requireMethod(cn, "sable$raycast", "(FL" + ENTITY + ";L" + OPERATION + ";)L" + HIT_RESULT + ";");
        if (!hasMethodCall(mRay, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            if (apply) {
                int lvlSlot = computeMaxLocals(mRay);
                InsnList guard = new InsnList();
                LabelNode lFast = new LabelNode();
                LabelNode lSlow = new LabelNode();
                Object[] entryLocals = new Object[]{cn.name, Opcodes.FLOAT, ENTITY, OPERATION};

                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
                guard.add(new VarInsnNode(Opcodes.ASTORE, lvlSlot));
                guard.add(new VarInsnNode(Opcodes.ALOAD, lvlSlot));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, lFast));
                guard.add(new VarInsnNode(Opcodes.ALOAD, lvlSlot));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, lSlow));

                guard.add(lFast);
                guard.add(frameFull(entryLocals, new Object[0]));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
                guard.add(new InsnNode(Opcodes.ICONST_2));
                guard.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new VarInsnNode(Opcodes.FLOAD, 1));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
                guard.add(new InsnNode(Opcodes.AASTORE));
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new InsnNode(Opcodes.ICONST_1));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new InsnNode(Opcodes.AASTORE));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OPERATION, "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
                guard.add(new TypeInsnNode(Opcodes.CHECKCAST, HIT_RESULT));
                guard.add(new InsnNode(Opcodes.ARETURN));

                guard.add(lSlow);
                guard.add(frameFull(entryLocals, new Object[0]));
                mRay.instructions.insert(guard);
            }
            changed = true;
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // Shared helper: null-guard SubLevelContainer.getContainer(this.level) in
    // ClientChunkCacheMixin / ServerChunkCacheMixin instead of sable$getPlotContainer
    // -------------------------------------------------------------------------
    static boolean nullGuardPlotContainerMethod(
            ClassNode cn, MethodNode mn, String levelInternal, String containerInternal, boolean apply) {
        String getContDesc = "(L" + levelInternal + ";)L" + containerInternal + ";";
        boolean hasOld = hasMethodCall(mn, cn.name, "sable$getPlotContainer", "()L" + SLC + ";");
        boolean hasNew = hasMethodCall(mn, SLC, "getContainer", getContDesc);
        if (!hasOld && hasNew) {
            return false;
        }
        MethodInsnNode getPlotCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && cn.name.equals(mi.owner)
                    && "sable$getPlotContainer".equals(mi.name)
                    && ("()L" + SLC + ";").equals(mi.desc)) {
                getPlotCall = mi;
                break;
            }
        }
        if (getPlotCall == null) {
            throw new IllegalStateException("Missing sable$getPlotContainer call in " + cn.name + "." + mn.name + mn.desc);
        }
        AbstractInsnNode loadThis = prevReal(getPlotCall.getPrevious());
        AbstractInsnNode storeCont = nextReal(getPlotCall.getNext());
        if (!(loadThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD && vt.var == 0)
                || !(storeCont instanceof VarInsnNode vst && vst.getOpcode() == Opcodes.ASTORE)) {
            throw new IllegalStateException("Unexpected sable$getPlotContainer store shape in " + cn.name + "." + mn.name + mn.desc);
        }
        int contSlot = vst.var;

        JumpInsnNode exitJump = null;
        for (AbstractInsnNode n = storeCont.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && SLC.equals(mi.owner) && "inBounds".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    exitJump = ji;
                    break;
                }
            }
        }
        if (exitJump == null) {
            throw new IllegalStateException("Missing inBounds + IFEQ exit jump in " + cn.name + "." + mn.name + mn.desc);
        }
        if (!apply) return true;

        InsnList replCall = new InsnList();
        replCall.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + levelInternal + ";"));
        replCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "getContainer", getContDesc, false));
        mn.instructions.insertBefore(getPlotCall, replCall);
        mn.instructions.remove(getPlotCall);

        InsnList nullGuard = new InsnList();
        nullGuard.add(new VarInsnNode(Opcodes.ALOAD, contSlot));
        nullGuard.add(new JumpInsnNode(Opcodes.IFNULL, exitJump.label));
        mn.instructions.insert(storeCont, nullGuard);
        return true;
    }

    // -------------------------------------------------------------------------
    // Target 7: dev/ryanhcode/sable/mixin/plot/ClientChunkCacheMixin
    // -------------------------------------------------------------------------
    static boolean patchClientChunkCacheMixin(ClassNode cn, boolean apply) {
        boolean changed = false;

        // 7A) getChunk: null-guard SubLevelContainer.getContainer(this.level) + zero-alloc oalgo$getChunk(x, z)
        MethodNode mn = requireMethod(cn, "getChunk", "(IIL" + CHUNK_STATUS + ";ZL" + CIR + ";)V");
        String clientGetContDesc = "(L" + CLIENT_LEVEL + ";)L" + CLIENT_SLC + ";";
        boolean getChunkAlready = hasMethodCall(mn, SLC, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";")
                && !hasMethodCall(mn, SLC, "getChunk", "(L" + CHUNK_POS + ";)L" + LEVEL_CHUNK + ";")
                && !hasMethodCall(mn, cn.name, "sable$getPlotContainer", "()L" + SLC + ";")
                && hasMethodCall(mn, SLC, "getContainer", clientGetContDesc);
        if (!getChunkAlready) {
            if (!hasMethodCall(mn, SLC, "getChunk", "(L" + CHUNK_POS + ";)L" + LEVEL_CHUNK + ";")
                    && !hasMethodCall(mn, cn.name, "sable$getPlotContainer", "()L" + SLC + ";")) {
                throw new IllegalStateException("Unexpected ClientChunkCacheMixin.getChunk bytecode");
            }
            if (apply) {
                mn.instructions.clear();
                if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();

                InsnList il = mn.instructions;
                LabelNode lNull = new LabelNode();
                LabelNode lRet = new LabelNode();

                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLIENT_LEVEL + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "getContainer", clientGetContDesc, false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "inBounds", "(II)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "oalgo$getChunk", "(II)L" + LEVEL_CHUNK + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 7));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));
                il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

                il.add(lNull);
                il.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_STATUS, Opcodes.INTEGER, CIR, CLIENT_SLC, LEVEL_CHUNK}, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "emptyChunk", "L" + LEVEL_CHUNK + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));

                il.add(lRet);
                il.add(frameFull(new Object[]{cn.name, Opcodes.INTEGER, Opcodes.INTEGER, CHUNK_STATUS, Opcodes.INTEGER, CIR, CLIENT_SLC}, new Object[0]));
                il.add(new InsnNode(Opcodes.RETURN));
            }
            changed = true;
        }

        // 7B) drop, replaceBiomes, replaceWithPacketData: null-guard SubLevelContainer.getContainer(this.level)
        if (nullGuardPlotContainerMethod(cn,
                requireMethod(cn, "drop", "(L" + CHUNK_POS + ";L" + CI + ";)V"),
                CLIENT_LEVEL, CLIENT_SLC, apply)) {
            changed = true;
        }
        if (nullGuardPlotContainerMethod(cn,
                requireMethod(cn, "replaceBiomes", "(IIL" + FRIENDLY_BUF + ";L" + CI + ";)V"),
                CLIENT_LEVEL, CLIENT_SLC, apply)) {
            changed = true;
        }
        if (nullGuardPlotContainerMethod(cn,
                requireMethod(cn, "replaceWithPacketData", "(IIL" + CHUNK_PKT_DATA + ";L" + CIR + ";)V"),
                CLIENT_LEVEL, CLIENT_SLC, apply)) {
            changed = true;
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // Target 7b: dev/ryanhcode/sable/mixin/plot/ServerChunkCacheMixin
    // -------------------------------------------------------------------------
    static boolean patchServerChunkCacheMixin(ClassNode cn, boolean apply) {
        String[][] methods = new String[][]{
            {"getChunkNow", "(IIL" + CIR + ";)V"},
            {"getChunkFutureMainThread", "(IIL" + CHUNK_STATUS + ";ZL" + CIR + ";)V"},
            {"hasChunk", "(ZII)Z"},
            {"getChunkForLighting", "(IIL" + CIR + ";)V"},
            {"isPositionTicking", "(ZJ)Z"},
            {"getFullChunk", "(JLjava/util/function/Consumer;L" + CI + ";)V"},
            {"getVisibleChunkIfPresent", "(JL" + CIR + ";)V"},
            {"addRegionTicket", "(L" + TICKET_TYPE + ";L" + CHUNK_POS + ";IL" + CI + ";)V"},
        };
        boolean changed = false;
        for (String[] spec : methods) {
            if (nullGuardPlotContainerMethod(cn, requireMethod(cn, spec[0], spec[1]), SERVER_LEVEL, SERVER_SLC, apply)) {
                changed = true;
            }
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // Target 8: dev/ryanhcode/sable/mixin/plot/lighting/LevelChunkMixin
    // -------------------------------------------------------------------------
    static boolean patchLightingLevelChunkMixin(ClassNode cn, boolean apply) {
        MethodNode mn = requireMethod(cn, "sable$getLightEngine", "(L" + CHUNK_SOURCE + ";)L" + LIGHT_ENGINE + ";");
        boolean already = hasMethodCall(mn, SLC, "oalgo$isEmptySelf", "()Z")
                && hasMethodCall(mn, SLC, "inBounds", "(II)Z")
                && hasMethodCall(mn, SLC, "getPlot", "(II)L" + LEVEL_PLOT + ";")
                && !hasMethodCall(mn, SLC, "getPlot", "(L" + CHUNK_POS + ";)L" + LEVEL_PLOT + ";");
        if (already) return false;
        if (!hasMethodCall(mn, SLC, "getPlot", "(L" + CHUNK_POS + ";)L" + LEVEL_PLOT + ";")) {
            throw new IllegalStateException("Unexpected lighting/LevelChunkMixin.sable$getLightEngine bytecode");
        }
        if (!apply) return true;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "getContainer", "(L" + LEVEL + ";)L" + SLC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "oalgo$isEmptySelf", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_CHUNK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_CHUNK, "getPos", "()L" + CHUNK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "inBounds", "(II)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLC, "getPlot", "(II)L" + LEVEL_PLOT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_PLOT, "getLightEngine", "()L" + LIGHT_ENGINE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFallback);
        il.add(frameFull(new Object[]{cn.name, CHUNK_SOURCE, SLC}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_SOURCE, "getLightEngine", "()L" + LIGHT_ENGINE + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // Target 9: dev/ryanhcode/sable/neoforge/mixinhelper/compatibility/create/raycasts/SableRaycastHelper
    // -------------------------------------------------------------------------
    static boolean patchSableRaycastHelper(ClassNode cn, boolean apply) {
        boolean changed = false;

        // 9A) 4-arg Predicate overload: bypass BiPredicate lambda alloc when SubLevelContainer.oalgo$isEmpty(level)
        MethodNode m4 = requireMethod(cn, "rayCastUntilWithSublevels",
                "(L" + LEVEL + ";L" + VEC3 + ";L" + VEC3 + ";Ljava/util/function/Predicate;)L" + PRED_TRACE_RESULT + ";");
        if (!hasMethodCall(m4, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")) {
            if (apply) {
                InsnList guard = new InsnList();
                LabelNode lCont = new LabelNode();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RAYCAST_HELPER, "rayTraceUntil",
                        "(L" + VEC3 + ";L" + VEC3 + ";Ljava/util/function/Predicate;)L" + PRED_TRACE_RESULT + ";", false));
                guard.add(new InsnNode(Opcodes.ARETURN));
                guard.add(lCont);
                guard.add(frameFull(new Object[]{LEVEL, VEC3, VEC3, "java/util/function/Predicate"}, new Object[0]));
                m4.instructions.insert(guard);
            }
            changed = true;
        }

        // 9B) 5-arg rayCastUntilWithSublevels:
        //     (1) early return mainResult when SubLevelContainer.oalgo$isEmpty(level)
        //     (2) cache Pose3dc once per sublevel loop iteration
        MethodNode m5 = requireMethod(cn, "rayCastUntilWithSublevels",
                "(L" + LEVEL + ";L" + VEC3 + ";L" + VEC3 + ";Ljava/util/function/Predicate;Ljava/util/function/BiPredicate;)L" + PRED_TRACE_RESULT + ";");
        boolean m5Already = hasMethodCall(m5, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z")
                && countMethodCall(m5, LEVEL_POSE_EXT, "sable$getPose", null) == 1
                && countMethodCall(m5, SUBLEVEL, "logicalPose", null) == 1;
        if (!m5Already) {
            // Find ASTORE 5 right after first RaycastHelper.rayTraceUntil
            VarInsnNode storeMain = null;
            for (AbstractInsnNode n = m5.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && RAYCAST_HELPER.equals(mi.owner) && "rayTraceUntil".equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(mi.getNext());
                    if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                        storeMain = vi;
                        break;
                    }
                }
            }
            if (storeMain == null) {
                throw new IllegalStateException("SableRaycastHelper 5-arg missing ASTORE 5 after rayTraceUntil");
            }

            // Find ALOAD 0; INSTANCEOF LevelPoseProviderExtension ... through ASTORE 12 (second transformPositionInverse)
            AbstractInsnNode poseStart = null;
            VarInsnNode poseEnd = null;
            for (AbstractInsnNode n = storeMain.getNext(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && LEVEL_POSE_EXT.equals(ti.desc)) {
                    AbstractInsnNode prev = prevReal(ti.getPrevious());
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        poseStart = prev;
                        break;
                    }
                }
            }
            if (poseStart == null) {
                throw new IllegalStateException("SableRaycastHelper 5-arg missing INSTANCEOF LevelPoseProviderExtension");
            }
            // Walk forward from poseStart to the 2nd ASTORE 12 (the logicalPose else branch's ASTORE 12)
            int store12Count = 0;
            for (AbstractInsnNode n = poseStart; n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 12) {
                    store12Count++;
                    poseEnd = vi;
                    if (store12Count == 2) break;
                }
            }
            if (store12Count != 2 || poseEnd == null) {
                throw new IllegalStateException("SableRaycastHelper 5-arg expected 2 ASTORE 12 in pose block, got " + store12Count);
            }
            // Verify next real instruction after poseEnd is ALOAD 11 (localFrom for rayTraceUntil)
            AbstractInsnNode afterPose = nextReal(poseEnd.getNext());
            if (!(afterPose instanceof VarInsnNode v11 && v11.getOpcode() == Opcodes.ALOAD && v11.var == 11)) {
                throw new IllegalStateException("SableRaycastHelper 5-arg expected ALOAD 11 after pose block");
            }

            if (apply) {
                convertFramesToFull(cn, m5);

                // Part 1: empty-dimension early return right after ASTORE 5
                InsnList emptyGuard = new InsnList();
                LabelNode lHasSub = new LabelNode();
                emptyGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                emptyGuard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLC, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                emptyGuard.add(new JumpInsnNode(Opcodes.IFEQ, lHasSub));
                emptyGuard.add(new VarInsnNode(Opcodes.ALOAD, 5));
                emptyGuard.add(new InsnNode(Opcodes.ARETURN));
                emptyGuard.add(lHasSub);
                emptyGuard.add(frameFull(new Object[]{LEVEL, VEC3, VEC3, "java/util/function/Predicate", "java/util/function/BiPredicate", PRED_TRACE_RESULT}, new Object[0]));
                m5.instructions.insert(storeMain, emptyGuard);

                // Part 2: cache Pose3dc once per sublevel iteration
                int poseSlot = computeMaxLocals(m5);
                Object[] loopLocals = new Object[]{
                    LEVEL, VEC3, VEC3, "java/util/function/Predicate", "java/util/function/BiPredicate",
                    PRED_TRACE_RESULT, Opcodes.DOUBLE, "java/lang/Iterable", "java/util/Iterator", SUBLEVEL
                };
                InsnList cachedPose = new InsnList();
                LabelNode lLogical = new LabelNode();
                LabelNode lHavePose = new LabelNode();

                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, 0));
                cachedPose.add(new TypeInsnNode(Opcodes.INSTANCEOF, LEVEL_POSE_EXT));
                cachedPose.add(new JumpInsnNode(Opcodes.IFEQ, lLogical));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, 0));
                cachedPose.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_POSE_EXT));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, 10));
                cachedPose.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LEVEL_POSE_EXT, "sable$getPose",
                        "(L" + SUBLEVEL + ";)L" + POSE3DC + ";", true));
                cachedPose.add(new JumpInsnNode(Opcodes.GOTO, lHavePose));

                cachedPose.add(lLogical);
                cachedPose.add(frameFull(loopLocals, new Object[0]));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, 10));
                cachedPose.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SUBLEVEL, "logicalPose", "()L" + POSE3D + ";", false));

                cachedPose.add(lHavePose);
                cachedPose.add(frameFull(loopLocals, new Object[]{POSE3DC}));
                cachedPose.add(new VarInsnNode(Opcodes.ASTORE, poseSlot));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, poseSlot));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, 1));
                cachedPose.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, POSE3DC, "transformPositionInverse",
                        "(L" + VEC3 + ";)L" + VEC3 + ";", true));
                cachedPose.add(new VarInsnNode(Opcodes.ASTORE, 11));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, poseSlot));
                cachedPose.add(new VarInsnNode(Opcodes.ALOAD, 2));
                cachedPose.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, POSE3DC, "transformPositionInverse",
                        "(L" + VEC3 + ";)L" + VEC3 + ";", true));
                cachedPose.add(new VarInsnNode(Opcodes.ASTORE, 12));

                m5.instructions.insertBefore(poseStart, cachedPose);
                AbstractInsnNode cur = poseStart;
                while (cur != null) {
                    AbstractInsnNode next = cur.getNext();
                    m5.instructions.remove(cur);
                    if (cur == poseEnd) break;
                    cur = next;
                }
                if (m5.localVariables != null) m5.localVariables.clear();
            }
            changed = true;
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // Write + Verify + Driver
    // -------------------------------------------------------------------------
    static byte[] writeAndVerify(ClassReader origCr, ClassNode cn) throws Exception {
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + cn.name + " major=" + major);
        }
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();

        // 1) CheckClassAdapter full structural verification
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        // 2) Duplicate (name, desc) method/field check + BasicVerifier on every non-abstract method
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : check.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + check.name + ": " + m.name + m.desc);
            }
        }
        Set<String> seenFields = new HashSet<>();
        for (var f : check.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + check.name + ": " + f.name + ":" + f.desc);
            }
        }
        for (MethodNode m : check.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        return bytes;
    }

    static boolean dispatch(String mode, ClassNode cn, boolean apply) {
        return switch (mode) {
            case "iris_dh_plugin" -> patchIrisDhPlugin(cn, apply);
            case "block_getter_mixin" -> patchBlockGetterMixin(cn, apply);
            case "block_and_tint_getter_mixin" -> patchBlockAndTintGetterMixin(cn, apply);
            case "plot_level_chunk_mixin" -> patchPlotLevelChunkMixin(cn, apply);
            case "entity_getter_mixin" -> patchEntityGetterMixin(cn, apply);
            case "game_renderer_mixin" -> patchGameRendererMixin(cn, apply);
            case "client_chunk_cache_mixin" -> patchClientChunkCacheMixin(cn, apply);
            case "server_chunk_cache_mixin" -> patchServerChunkCacheMixin(cn, apply);
            case "lighting_level_chunk_mixin" -> patchLightingLevelChunkMixin(cn, apply);
            case "sable_raycast_helper" -> patchSableRaycastHelper(cn, apply);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchSableCoreFixes264 <check|apply> <spec.tsv>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid action: " + args[0]);
            System.exit(2);
        }
        List<String> lines = Files.readAllLines(Path.of(args[1]));
        int pending = 0;
        int patched = 0;
        for (String raw : lines) {
            if (raw.isBlank()) continue;
            String[] parts = raw.split("\t", 3);
            String mode = parts[0];
            Path inPath = Path.of(parts[1]);
            Path outPath = Path.of(parts[2]);

            byte[] rawBytes = Files.readAllBytes(inPath);
            ClassReader origCr = new ClassReader(rawBytes);
            ClassNode cn = new ClassNode();
            origCr.accept(cn, 0);
            boolean needs = dispatch(mode, cn, apply);
            if (!apply) {
                System.out.println((needs ? "PENDING " : "OK      ") + mode + " " + cn.name);
                if (needs) pending++;
            } else if (needs) {
                byte[] outBytes = writeAndVerify(origCr, cn);
                Files.write(outPath, outBytes);
                System.out.println("PATCHED " + mode + " " + cn.name + " (" + outBytes.length + " bytes)");
                patched++;
            } else {
                System.out.println("OK      " + mode + " " + cn.name);
            }
        }
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("TOTAL_PATCHED=" + patched);
    }
}
"""


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Atomically rewrite jar_path replacing entries in `replacements`.
    Strips META-INF signature entries and preserves ZIP_STORED on nested JiJ JARs."""
    tmp_path = jar_path.with_name(jar_path.name + ".w06core.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    low = name.lower()
                    force_store = (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (low.startswith("meta-inf/jarjar/") and low.endswith(".jar"))
                    )
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b"" if force_store else info.extra
                    if force_store:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            for zi in zchk.infolist():
                low = zi.filename.lower()
                if low.startswith("meta-inf/jarjar/") and low.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                    raise ValueError(f"Nested JiJ not ZIP_STORED in {jar_path.name}: {zi.filename}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def resolve_jars(raw_targets: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for p in raw_targets:
        if p.is_dir():
            for name in TARGET_JAR_NAMES:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
        elif p.is_file():
            if p.name not in TARGETS_BY_JAR:
                raise ValueError(f"Unsupported jar {p.name}; expected one of {', '.join(TARGET_JAR_NAMES)}")
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(p)
        else:
            raise FileNotFoundError(f"Target path not found: {p}")
    if not found:
        raise FileNotFoundError(f"No target jars ({', '.join(TARGET_JAR_NAMES)}) found in {raw_targets}")
    return found


def compile_java_patcher(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "PatchSableCoreFixes264.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    classes = work_dir / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{classes}{os.pathsep}{asm_cp}"


def process_jar(jar_path: Path, apply_mode: bool, java: str, cp: str, work_dir: Path) -> int:
    targets = TARGETS_BY_JAR[jar_path.name]
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    spec_lines: list[str] = []
    extracted: list[tuple[str, str, Path]] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        for mode, cls_entry in targets:
            data = zf.read(cls_entry)
            safe = cls_entry.replace("/", "_").replace("$", "_D_")
            in_p = in_dir / safe
            out_p = out_dir / safe
            in_p.write_bytes(data)
            spec_lines.append(f"{mode}\t{in_p}\t{out_p}")
            extracted.append((mode, cls_entry, out_p))

    spec_file = work_dir / "spec.tsv"
    spec_file.write_text("\n".join(spec_lines) + "\n", encoding="utf-8")

    action = "apply" if apply_mode else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchSableCoreFixes264", action, str(spec_file)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        print(res.stdout, end="")
    if res.stderr:
        print(res.stderr, end="", file=sys.stderr)

    if not apply_mode:
        return res.returncode

    if res.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={res.returncode})")

    replacements: dict[str, bytes] = {}
    for _mode, cls_entry, out_p in extracted:
        if out_p.exists():
            replacements[cls_entry] = out_p.read_bytes()

    if not replacements:
        print(f"ALREADY_UP_TO_DATE {jar_path.name}")
        return 0

    before = sha256_file(jar_path)
    rewrite_jar_clean(jar_path, replacements)
    after = sha256_file(jar_path)
    print(f"REWRITTEN {jar_path.name} sha256 {before[:16]} -> {after[:16]} (entries={len(replacements)})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Wave 6 Sable core clip/raycast/lighting/chunk-access ASM patcher (Iris + Sable)."
    )
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Exit 0 if all target classes patched, 1 if pending")
    grp.add_argument("--apply", action="store_true", help="Apply patches atomically (idempotent)")
    ap.add_argument("--mods", type=Path, help="Mods directory containing Iris and/or Sable JAR(s)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("targets", nargs="*", type=Path, help="Optional jar file(s) or mods dir(s)")
    args = ap.parse_args()

    target_list = list(args.targets)
    if args.mods is not None:
        target_list.insert(0, args.mods)
    if not target_list:
        ap.error("Specify --mods <dir> or at least one target jar/directory.")

    try:
        jars = resolve_jars(target_list)
        with tempfile.TemporaryDirectory(prefix="patch_sable_core_fixes_") as td:
            work_dir = Path(td)
            java, cp = compile_java_patcher(work_dir, args.asm_dir)
            worst_rc = 0
            for idx, j in enumerate(jars):
                sub = work_dir / f"job_{idx}"
                sub.mkdir(parents=True, exist_ok=True)
                rc = process_jar(j, args.apply, java, cp, sub)
                if rc == 1 and worst_rc == 0:
                    worst_rc = 1
                elif rc not in (0, 1):
                    return 2
            return worst_rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
