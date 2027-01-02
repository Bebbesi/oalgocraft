#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimizer & bugfix patcher for
sable-neoforge-26.4-2.0.7.jar (Wave 6 — Sable perf, empty-sublevel bypass &
mystery test pipelines fix).

Strictly disjoint from Wave 6 peer patchers (`patch_sable_core_fixes_26_4.py`,
`patch_sable_render_opt_26_4.py`, `patch_sable_net_mem_26_4.py`) and preserves
100% of all pre-existing Sable/Veil `--check` anchors.

Targets (27 outer classes in sable-neoforge-26.4-2.0.7.jar):

Tier 1 — Mystery Test Pipelines, Server Tick, Disk I/O & Dead-Wrapper Fixes:
  1. dev/ryanhcode/sable/neoforge/platform/SablePlatformImpl:
     - isWrappedLevel(Level): exact class check (`level.getClass() != ServerLevel.class`
       on server; `"net.minecraft.client.multiplayer.ClientLevel".equals(...)` on client,
       dedicated-server safe with zero ClientLevel classref). Eliminates the 2 mystery
       Supplementaries Moonlight FakeServerLevel pipelines (`server_faucet_test_level`,
       `server_projectile_test_level`; 49 -> 47 pipelines, zero spurious sublevels/ dirs)
       and guards client fake/wrapped levels.
  2. dev/ryanhcode/sable/api/sublevel/SubLevelContainer:
     - Adds `oalgo$tickingObservers` (filters observers overriding `SubLevelObserver.tick`
       via reflection with fail-safe fallback -> drops 8-way megamorphic dispatch to 3-way
       in `oalgo$opt6TickObservers`).
     - Adds `public volatile boolean oalgo$empty` (initialized true, cleared on allocate,
       recomputed on remove) and fast-paths `oalgo$isEmptySelf`, `oalgo$isEmpty`, `oalgo$getChunk`.
  3. dev/ryanhcode/sable/sublevel/system/ticket/PhysicsChunkTicketManager:
     - Adds `public boolean oalgo$isIdle()`.
  4. dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem:
     - Adds `private volatile boolean oalgo$idle` + `public boolean oalgo$hasNoArbitraryObjects()`.
     - Entry early-out in `tick` when `oalgo$idle && container.oalgo$isEmptySelf()`, re-armed
       at tail when container/punchCooldowns/arbitraryObjects/queuedWakeUps/ticketManager idle,
       cleared on `onSubLevelAdded`, `tryPunch`, `addObject`, `handleBlockChange`,
       `wakeUpObjectsAt`, `recoverSubLevel`.
  5. dev/ryanhcode/sable/util/LevelAccelerator:
     - `clearCache()`: avoids redundant map clear and ZGC store barriers when already clean.
  6. dev/ryanhcode/sable/sublevel/storage/serialization/SubLevelStorage:
     - Adds `private volatile boolean oalgo$hasDiskRegions` + `oalgo$hasDiskRegions()` probed
       once in `<init>` for `*.slvlr`, set true on any save.
     - `attemptLoadHoldingChunk` / `attemptRemoveHoldingChunk`: skip `getRegionFile` when
       `!oalgo$hasDiskRegions` or region not cached and `!Files.exists(getPath(cp))` (stops
       DSYNC-creating empty 4 KiB `.slvlr` files + 4 KiB direct ByteBuffers on 0-ship loads).
     - Includes NM-04 §4.1 storage integrity fixes (sole owner):
       * `getRegionStorageFile`: call 2-arg `getExternalPath(pos, idx)` instead of colliding
         1-arg `getExternalPath(pos)`, and drop eager `FileUtil.createDirectoriesSafe(ext)`.
       * `getRegionFile`: call `FileUtil.createDirectoriesSafe(this.folder)` before open.
       * `close()`: clear `storageCache` and `regionCache` before throwing collected exceptions.
  7. dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap:
     - `updateChunkStatus`: skip queueing chunk loads/unloads on empty dimensions with no disk
       regions and no loaded holding chunks.
     - `processUnloads`: fast-clear `chunksToUnload` when `loadedHoldingChunks.isEmpty()` (skips
       `collectForceLoadedSubLevels` + `ChunkPos.unpack` loop) and fast-clear `chunksToLoad`
       when `!storage.oalgo$hasDiskRegions() && loadedHoldingChunks.isEmpty() && container.oalgo$isEmptySelf()`.
  8. dev/ryanhcode/sable/SableCommonEvents:
     - `handleBlockChange`: null-guard `container`, fast-return when `container.oalgo$isEmptySelf()`
       and `physicsSystem == null || physicsSystem.oalgo$hasNoArbitraryObjects()` (eliminates
       per-block-change `SectionPos` alloc), skip `getChunkHolder` when out-of-bounds/empty.
  9. dev/ryanhcode/sable/ActiveSableCompanion:
     - `getAllIntersecting`: null + `oalgo$isEmptySelf()` guard returning `List.of()`.
     - `getLastTrackingSubLevel`: null-guard `container` returning `null`.
     - `getContaining(Level, int, int)`: `oalgo$isEmptySelf()` early-out returning `null`.
     - `oalgo$needsProjection`: uses `oalgo$isEmptySelf()` instead of `getAllSubLevels().isEmpty()`.
  10. dev/ryanhcode/sable/mixin/entity/entity_aabb_lookup/ServerLevelMixin &
  11. dev/ryanhcode/sable/mixin/entity/entity_aabb_lookup/ClientLevelMixin:
      - Cache `SubLevelInclusiveLevelEntityGetter` per `(level, delegate)` in `@Unique` fields
        (eliminates per-`getEntities()` wrapper alloc, raises container cache hit rate 0% -> 99.999%).
  12. dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/ServerEntityMixin &
  13. dev/ryanhcode/sable/mixin/entity/entity_rotations_and_riding/ServerEntityMixin:
      - Move Mixin `@Inject`/`@Share` method & parameter annotations from `oalgo$*Impl` onto
        `sable$pre` / `sable$beforeSendChanges` (activates previously dead `oalgo$isEmpty` guards).
  14. dev/ryanhcode/sable/mixin/entity/server_entities_tick/ServerLevelMixin:
      - Fixes broken `ifnull 33` -> `ifnull callOriginal` NPE bug on fake levels and adds
        `oalgo$isEmptySelf()` fast-path before `inBounds`/`ChunkPos.unpack`.
  15. dev/ryanhcode/sable/mixin/entity/entity_unloading/PersistentEntitySectionManagerMixin:
      - `processChunkUnload`: early-return for normal-world chunks outside plot origin (`< 10000`
        shifted by `DEFAULT_LOG_PLOT_SIZE`), plus null/`oalgo$isEmptySelf()` guard in entity loop.
  16. dev/ryanhcode/sable/neoforge/mixin/compatibility/create/fluid_tank_heating/BoilerDataMixin:
      - `sable$forceUpdateHeatIfDisconnected` & `sable$subLevelHeating`: `oalgo$isEmpty` early-outs.

Tier 2 — Zero-Alloc Entity, Water Occlusion, Broadcast & Particle Tick Fast-Paths:
  17. dev/ryanhcode/sable/mixinhelpers/CanFallAtleastHelper:
      - `canFallAtleastWithSubLevels`: `oalgo$isEmpty` entry early-out (saves 14 allocs/player tick).
  18. dev/ryanhcode/sable/sublevel/water_occlusion/WaterOcclusionContainer:
      - Adds `oalgo$isEmpty()` and entry `regions.isEmpty()` early-outs in `isOccluded`,
        `getOccludingRegion`, `markDirty`.
  19. dev/ryanhcode/sable/mixin/water_occlusion/EntityFluidInteractionMixin &
  20. dev/ryanhcode/sable/mixin/water_occlusion/EntityMixin &
  21. dev/ryanhcode/sable/mixin/water_occlusion/WaterFluidMixin:
      - Check `c.oalgo$isEmpty()` before `new Vec3` / `getBoundingBox().getCenter()` allocations.
  22. dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/LivingEntityMixin:
      - Zero-alloc fast-path in `sable$walkAnimation`, `sable$modifyXDifference`,
        `sable$modifyZDifference` when no tracking sub-level & no custom orientation.
  23. dev/ryanhcode/sable/mixin/entity/entity_sublevel_collision/EntityMixin:
      - Skip `JOMLConversion.toMojang` when `inheritedVelocity` is `(0,0,0)` (keeps `Vec3.ZERO`).
      - Reuse `@Unique CollisionInfo oalgo$reusedCollisionInfo` when idle/empty in
        `sable$collideRedirect`; entry empty fast-path in `sable$tickInject`.
  24. dev/ryanhcode/sable/mixin/death_message/EntityMixin:
      - `sable$updateLastSubLevelId`: early-return when `sable$getLastTrackingSubLevelID() == null`.
  25. dev/ryanhcode/sable/mixin/plot/PlayerListMixin:
      - `sable$broadcast`: indexed loop + hoisted `radius*radius` + primitive 7-arg
        `distanceSquaredWithSubLevels` (0 `Iterator`, 0 `new Vec3`).
  26. dev/ryanhcode/sable/mixin/particle/ClientLevelMixin:
      - `sable$subLevelAnimateTick`: `oalgo$isEmpty` entry early-out.
  27. dev/ryanhcode/sable/mixin/particle/ParticleMixin:
      - `sable$initialKickOut`: check `sable$checkedInitialKick` & `oalgo$isEmpty` BEFORE `new Vec3`.
      - `sable$removeUpwardsVelocity` & `sable$addUpwardsVelocity`: `oalgo$isEmpty` entry early-outs.

Strict ASM invariants:
  - ClassReader.accept(cn, 0) ONLY (no EXPAND_FRAMES)
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (no COMPUTE_FRAMES)
  - Explicit FrameNode on every new branch target
  - CheckClassAdapter + BasicVerifier + duplicate (name, desc) check
  - Strips .SF/.RSA/.DSA/.EC, preserves ZIP_STORED on META-INF/jarjar/*.jar and META-INF/jars/*.jar
  - Deterministic, idempotent, atomic replace

Usage:
  py -3 -B port/tools/patch_sable_perf_opt_26_4.py --check <jar_or_dir> [--asm-dir <path>]
  py -3 -B port/tools/patch_sable_perf_opt_26_4.py --apply <jar_or_dir> [--asm-dir <path>]
Exit codes: 0 patched/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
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

TARGET_JAR_NAME = "sable-neoforge-26.4-2.0.7.jar"
MARKER = b"oalgo$sablePerfOpt264"

TARGETS: list[tuple[str, str]] = [
    ("platform", "dev/ryanhcode/sable/neoforge/platform/SablePlatformImpl.class"),
    ("container", "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class"),
    ("ticket_mgr", "dev/ryanhcode/sable/sublevel/system/ticket/PhysicsChunkTicketManager.class"),
    ("physics", "dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem.class"),
    ("level_accel", "dev/ryanhcode/sable/util/LevelAccelerator.class"),
    ("storage", "dev/ryanhcode/sable/sublevel/storage/serialization/SubLevelStorage.class"),
    ("holding_map", "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunkMap.class"),
    ("common_events", "dev/ryanhcode/sable/SableCommonEvents.class"),
    ("companion", "dev/ryanhcode/sable/ActiveSableCompanion.class"),
    ("aabb_sl", "dev/ryanhcode/sable/mixin/entity/entity_aabb_lookup/ServerLevelMixin.class"),
    ("aabb_cl", "dev/ryanhcode/sable/mixin/entity/entity_aabb_lookup/ClientLevelMixin.class"),
    ("se_stick", "dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/ServerEntityMixin.class"),
    ("se_ride", "dev/ryanhcode/sable/mixin/entity/entity_rotations_and_riding/ServerEntityMixin.class"),
    ("se_tick_sl", "dev/ryanhcode/sable/mixin/entity/server_entities_tick/ServerLevelMixin.class"),
    ("pesm", "dev/ryanhcode/sable/mixin/entity/entity_unloading/PersistentEntitySectionManagerMixin.class"),
    ("boiler", "dev/ryanhcode/sable/neoforge/mixin/compatibility/create/fluid_tank_heating/BoilerDataMixin.class"),
    ("can_fall", "dev/ryanhcode/sable/mixinhelpers/CanFallAtleastHelper.class"),
    ("water_occ_c", "dev/ryanhcode/sable/sublevel/water_occlusion/WaterOcclusionContainer.class"),
    ("water_occ_efi", "dev/ryanhcode/sable/mixin/water_occlusion/EntityFluidInteractionMixin.class"),
    ("water_occ_ent", "dev/ryanhcode/sable/mixin/water_occlusion/EntityMixin.class"),
    ("water_occ_fluid", "dev/ryanhcode/sable/mixin/water_occlusion/WaterFluidMixin.class"),
    ("living_stick", "dev/ryanhcode/sable/mixin/entity/entities_stick_sublevels/LivingEntityMixin.class"),
    ("ent_coll", "dev/ryanhcode/sable/mixin/entity/entity_sublevel_collision/EntityMixin.class"),
    ("death_ent", "dev/ryanhcode/sable/mixin/death_message/EntityMixin.class"),
    ("player_list", "dev/ryanhcode/sable/mixin/plot/PlayerListMixin.class"),
    ("part_cl", "dev/ryanhcode/sable/mixin/particle/ClientLevelMixin.class"),
    ("part_p", "dev/ryanhcode/sable/mixin/particle/ParticleMixin.class"),
]

JAVA_SRC = r"""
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
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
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
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSablePerfOpt264 {
    static final String MARKER = "oalgo$sablePerfOpt264";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String CONTAINER = "dev/ryanhcode/sable/api/sublevel/SubLevelContainer";
    static final String SERVER_CONTAINER = "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer";
    static final String CONTAINER_HOLDER = "dev/ryanhcode/sable/mixinterface/plot/SubLevelContainerHolder";
    static final String OBSERVER = "dev/ryanhcode/sable/api/sublevel/SubLevelObserver";
    static final String SUBLEVEL = "dev/ryanhcode/sable/sublevel/SubLevel";
    static final String LEVEL_PLOT = "dev/ryanhcode/sable/sublevel/plot/LevelPlot";
    static final String PLOT_CHUNK_HOLDER = "dev/ryanhcode/sable/sublevel/plot/PlotChunkHolder";
    static final String PHYS_SYS = "dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem";
    static final String TICKET_MGR = "dev/ryanhcode/sable/sublevel/system/ticket/PhysicsChunkTicketManager";
    static final String STORAGE = "dev/ryanhcode/sable/sublevel/storage/serialization/SubLevelStorage";
    static final String HOLDING_CHUNK = "dev/ryanhcode/sable/sublevel/storage/holding/SubLevelHoldingChunk";
    static final String SABLE = "dev/ryanhcode/sable/Sable";
    static final String COMPANION = "dev/ryanhcode/sable/ActiveSableCompanion";
    static final String BB3DC = "dev/ryanhcode/sable/companion/math/BoundingBox3dc";
    static final String ENTITY_GETTER = "net/minecraft/world/level/entity/LevelEntityGetter";
    static final String SABLE_ENTITY_GETTER = "dev/ryanhcode/sable/util/SubLevelInclusiveLevelEntityGetter";
    static final String WATER_OCC = "dev/ryanhcode/sable/sublevel/water_occlusion/WaterOcclusionContainer";
    static final String COLL_INFO = "dev/ryanhcode/sable/sublevel/entity_collision/SubLevelEntityCollision$CollisionInfo";
    static final String ENT_MOV_EXT = "dev/ryanhcode/sable/mixinterface/entity/entity_sublevel_collision/EntityMovementExtension";
    static final String LIV_MOV_EXT = "dev/ryanhcode/sable/mixinterface/entity/entity_sublevel_collision/LivingEntityMovementExtension";
    static final String ENT_UTIL = "dev/ryanhcode/sable/api/entity/EntitySubLevelUtil";
    static final String VECTOR3D = "org/joml/Vector3d";
    static final String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    static final String OPERATION = "com/llamalad7/mixinextras/injector/wrapoperation/Operation";
    static final String UNIQUE_DESC = "Lorg/spongepowered/asm/mixin/Unique;";

    static final int PRIV_STAT_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    static final int PRIV_STAT_FIN_SYN = PRIV_STAT_SYN | Opcodes.ACC_FINAL;
    static final int PUB_SYN = Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC;

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(PRIV_STAT_FIN_SYN, MARKER, "Z", null, Boolean.TRUE));
        }
    }

    static FieldNode addUniqueMixinField(ClassNode cn, String name, String desc) {
        if (hasField(cn, name)) {
            for (FieldNode f : cn.fields) {
                if (name.equals(f.name)) return f;
            }
        }
        FieldNode fn = new FieldNode(Opcodes.ACC_PRIVATE, name, desc, null, null);
        fn.visibleAnnotations = new ArrayList<>();
        fn.visibleAnnotations.add(new AnnotationNode(UNIQUE_DESC));
        cn.fields.add(fn);
        return fn;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static FrameNode nextFrameAfter(AbstractInsnNode n) {
        while (n != null) {
            if (n instanceof FrameNode fn) return fn;
            if (n.getOpcode() >= 0) return null;
            n = n.getNext();
        }
        return null;
    }

    static Object[] entryLocals(ClassNode cn, MethodNode m) {
        List<Object> locals = new ArrayList<>();
        if ((m.access & Opcodes.ACC_STATIC) == 0) {
            locals.add(cn.name);
        }
        for (Type t : Type.getArgumentTypes(m.desc)) {
            switch (t.getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> locals.add(Opcodes.INTEGER);
                case Type.FLOAT -> locals.add(Opcodes.FLOAT);
                case Type.LONG -> locals.add(Opcodes.LONG);
                case Type.DOUBLE -> locals.add(Opcodes.DOUBLE);
                case Type.ARRAY -> locals.add(t.getDescriptor());
                case Type.OBJECT -> locals.add(t.getInternalName());
                default -> throw new IllegalStateException("Unexpected arg type: " + t);
            }
        }
        return locals.toArray(new Object[0]);
    }

    static FrameNode fullFrame(Object[] locals, Object... stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    static void insertHeadGuard(ClassNode cn, MethodNode m, InsnList guard, LabelNode cont) {
        Object[] locals = entryLocals(cn, m);
        guard.add(cont);
        guard.add(fullFrame(locals));
        m.instructions.insertBefore(m.instructions.getFirst(), guard);
    }

    static void clearMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
    }

    // -------------------------------------------------------------------------
    // 1. SablePlatformImpl.isWrappedLevel(Level)Z
    // -------------------------------------------------------------------------
    static void patchPlatform(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "isWrappedLevel", "(L" + LEVEL + ";)Z");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode notNull = new LabelNode();
        LabelNode isClient = new LabelNode();
        LabelNode retTrue = new LabelNode();
        LabelNode retFalse = new LabelNode();
        Object[] locals = new Object[] { cn.name, LEVEL };

        // if (level == null) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // if (!level.isClientSide()) return level.getClass() != ServerLevel.class;
        il.add(notNull);
        il.add(fullFrame(locals));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, isClient));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new LdcInsnNode(Type.getObjectType(SERVER_LEVEL)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, retTrue));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // return !"net.minecraft.client.multiplayer.ClientLevel".equals(level.getClass().getName());
        il.add(isClient);
        il.add(fullFrame(locals));
        il.add(new LdcInsnNode("net.minecraft.client.multiplayer.ClientLevel"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));

        il.add(retTrue);
        il.add(fullFrame(locals));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retFalse);
        il.add(fullFrame(locals));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 2. SubLevelContainer: oalgo$tickingObservers + volatile oalgo$empty
    // -------------------------------------------------------------------------
    static void patchContainer(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        if (!hasField(cn, "oalgo$tickingObservers")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                "oalgo$tickingObservers", "Ljava/util/List;", null, null));
        }
        if (!hasField(cn, "oalgo$empty")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$empty", "Z", null, null));
        }

        // Helper: private static boolean oalgo$overridesTick(SubLevelObserver obs)
        if (!hasMethod(cn, "oalgo$overridesTick", "(L" + OBSERVER + ";)Z")) {
            MethodNode h = new MethodNode(PRIV_STAT_SYN, "oalgo$overridesTick", "(L" + OBSERVER + ";)Z", null, null);
            InsnList il = h.instructions;
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchLbl = new LabelNode();
            LabelNode retTrue = new LabelNode();
            Object[] locals = new Object[] { OBSERVER };

            h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/Throwable"));
            il.add(tryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode("tick"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new LdcInsnNode(Type.getObjectType(CONTAINER)));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "getDeclaringClass",
                "()Ljava/lang/Class;", false));
            il.add(new LdcInsnNode(Type.getObjectType(OBSERVER)));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, retTrue));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(tryEnd);
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(catchLbl);
            il.add(fullFrame(locals, "java/lang/Throwable"));
            il.add(new InsnNode(Opcodes.POP));

            il.add(retTrue);
            il.add(fullFrame(locals));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // <init>(Level, int, int, int, int)V: initialize oalgo$tickingObservers and oalgo$empty = true
        {
            MethodNode init = requireMethod(cn, "<init>", "(L" + LEVEL + ";IIII)V");
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n : init.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    ret = n;
                    break;
                }
            }
            if (ret == null) throw new IllegalStateException("No RETURN in SubLevelContainer.<init>");
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/ReferenceArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/ReferenceArrayList", "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$tickingObservers", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$empty", "Z"));
            init.instructions.insertBefore(ret, il);
        }

        // addObserver(SubLevelObserver)V
        {
            MethodNode ao = requireMethod(cn, "addObserver", "(L" + OBSERVER + ";)V");
            clearMethod(ao);
            InsnList il = ao.instructions;
            LabelNode done = new LabelNode();
            Object[] locals = new Object[] { cn.name, OBSERVER };
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "observers", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$overridesTick", "(L" + OBSERVER + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$tickingObservers", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            il.add(fullFrame(locals));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // oalgo$opt6TickObservers()V: iterate oalgo$tickingObservers instead of observers
        {
            MethodNode tickObs = requireMethod(cn, "oalgo$opt6TickObservers", "()V");
            int patched = 0;
            for (AbstractInsnNode n : tickObs.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "observers".equals(fi.name)) {
                    fi.name = "oalgo$tickingObservers";
                    patched++;
                }
            }
            if (patched != 1) {
                throw new IllegalStateException("Expected 1 GETFIELD observers in oalgo$opt6TickObservers, got " + patched);
            }
        }

        // allocateSubLevel: right after allSubLevels.add(subLevel); pop -> this.oalgo$empty = false;
        {
            MethodNode alloc = requireMethod(cn, "allocateSubLevel",
                "(Ljava/util/UUID;IILdev/ryanhcode/sable/companion/math/Pose3d;)L" + SUBLEVEL + ";");
            int patched = 0;
            for (AbstractInsnNode n : alloc.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "allSubLevels".equals(fi.name)) {
                    AbstractInsnNode a1 = nextReal(fi.getNext()); // aload 5
                    AbstractInsnNode addCall = a1 != null ? nextReal(a1.getNext()) : null;
                    AbstractInsnNode pop = addCall != null ? nextReal(addCall.getNext()) : null;
                    if (addCall instanceof MethodInsnNode mi && "add".equals(mi.name)
                            && pop != null && pop.getOpcode() == Opcodes.POP) {
                        InsnList set = new InsnList();
                        set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        set.add(new InsnNode(Opcodes.ICONST_0));
                        set.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$empty", "Z"));
                        alloc.instructions.insert(pop, set);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) {
                throw new IllegalStateException("Could not find allSubLevels.add in allocateSubLevel");
            }
        }

        // removeSubLevel(II SubLevelRemovalReason)V: after allSubLevels.remove(subLevel); pop -> this.oalgo$empty = this.allSubLevels.isEmpty();
        {
            MethodNode rem = requireMethod(cn, "removeSubLevel",
                "(IILdev/ryanhcode/sable/sublevel/storage/SubLevelRemovalReason;)V");
            int patched = 0;
            for (AbstractInsnNode n : rem.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "allSubLevels".equals(fi.name)) {
                    AbstractInsnNode a1 = nextReal(fi.getNext());
                    AbstractInsnNode remCall = a1 != null ? nextReal(a1.getNext()) : null;
                    AbstractInsnNode pop = remCall != null ? nextReal(remCall.getNext()) : null;
                    if (remCall instanceof MethodInsnNode mi && "remove".equals(mi.name)
                            && pop != null && pop.getOpcode() == Opcodes.POP) {
                        InsnList set = new InsnList();
                        set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        set.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "allSubLevels", "Ljava/util/List;"));
                        set.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                        set.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$empty", "Z"));
                        rem.instructions.insert(pop, set);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) {
                throw new IllegalStateException("Could not find allSubLevels.remove in removeSubLevel");
            }
        }

        // oalgo$isEmptySelf()Z -> return this.oalgo$empty;
        {
            MethodNode m = requireMethod(cn, "oalgo$isEmptySelf", "()Z");
            clearMethod(m);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$empty", "Z"));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
        }

        // oalgo$isEmpty(Level)Z -> SubLevelContainer c = getContainer(level); return c == null || c.oalgo$empty;
        {
            MethodNode m = requireMethod(cn, "oalgo$isEmpty", "(L" + LEVEL + ";)Z");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode retTrue = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getContainer", "(L" + LEVEL + ";)L" + CONTAINER + ";", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$empty", "Z"));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retTrue);
            il.add(fullFrame(new Object[] { LEVEL }, CONTAINER));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // oalgo$getChunk(II)LevelChunk: replace allSubLevels.isEmpty() with oalgo$empty
        {
            MethodNode m = requireMethod(cn, "oalgo$getChunk", "(II)Lnet/minecraft/world/level/chunk/LevelChunk;");
            int patched = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "allSubLevels".equals(fi.name)) {
                    AbstractInsnNode nxt = nextReal(fi.getNext());
                    if (nxt instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)) {
                        fi.name = "oalgo$empty";
                        fi.desc = "Z";
                        m.instructions.remove(nxt);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) {
                throw new IllegalStateException("Expected allSubLevels.isEmpty in oalgo$getChunk");
            }
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 3. PhysicsChunkTicketManager: add public boolean oalgo$isIdle()
    // -------------------------------------------------------------------------
    static void patchTicketMgr(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        if (!hasMethod(cn, "oalgo$isIdle", "()Z")) {
            MethodNode m = new MethodNode(PUB_SYN, "oalgo$isIdle", "()Z", null, null);
            InsnList il = m.instructions;
            LabelNode retFalse = new LabelNode();
            Object[] locals = new Object[] { cn.name };
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "physicsChunks", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "forcedInhabitedChunks",
                "Ldev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets", "oalgo$isEmpty", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(fullFrame(locals));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 4. SubLevelPhysicsSystem: volatile oalgo$idle + oalgo$hasNoArbitraryObjects
    // -------------------------------------------------------------------------
    static void emitSetIdleFalse(MethodNode m, String owner, AbstractInsnNode before) {
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$idle", "Z"));
        m.instructions.insertBefore(before, il);
    }

    static void patchPhysics(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        if (!hasField(cn, "oalgo$idle")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$idle", "Z", null, null));
        }

        // public boolean oalgo$hasNoArbitraryObjects()
        if (!hasMethod(cn, "oalgo$hasNoArbitraryObjects", "()Z")) {
            MethodNode m = new MethodNode(PUB_SYN, "oalgo$hasNoArbitraryObjects", "()Z", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "arbitraryObjects", "Ljava/util/Collection;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // <init>(ServerLevel)V: initialize oalgo$idle = true
        {
            MethodNode init = requireMethod(cn, "<init>", "(L" + SERVER_LEVEL + ";)V");
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n : init.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    ret = n;
                    break;
                }
            }
            if (ret == null) throw new IllegalStateException("No RETURN in SubLevelPhysicsSystem.<init>");
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$idle", "Z"));
            init.instructions.insertBefore(ret, il);
        }

        // Clear oalgo$idle at entry of mutators
        emitSetIdleFalse(requireMethod(cn, "onSubLevelAdded", "(L" + SUBLEVEL + ";)V"), cn.name,
            requireMethod(cn, "onSubLevelAdded", "(L" + SUBLEVEL + ";)V").instructions.getFirst());
        emitSetIdleFalse(requireMethod(cn, "addObject", "(Ldev/ryanhcode/sable/api/physics/object/ArbitraryPhysicsObject;)V"),
            cn.name, requireMethod(cn, "addObject", "(Ldev/ryanhcode/sable/api/physics/object/ArbitraryPhysicsObject;)V").instructions.getFirst());
        emitSetIdleFalse(requireMethod(cn, "wakeUpObjectsAt", "(III)V"), cn.name,
            requireMethod(cn, "wakeUpObjectsAt", "(III)V").instructions.getFirst());
        emitSetIdleFalse(requireMethod(cn, "recoverSubLevel", "(Ldev/ryanhcode/sable/sublevel/ServerSubLevel;)Z"),
            cn.name, requireMethod(cn, "recoverSubLevel", "(Ldev/ryanhcode/sable/sublevel/ServerSubLevel;)Z").instructions.getFirst());

        // tryPunch(UUID, int)Z: set oalgo$idle = false right before `iconst_1; ireturn`
        {
            MethodNode tp = requireMethod(cn, "tryPunch", "(Ljava/util/UUID;I)Z");
            int patched = 0;
            for (AbstractInsnNode n : tp.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode nxt = nextReal(n.getNext());
                    if (nxt != null && nxt.getOpcode() == Opcodes.IRETURN) {
                        emitSetIdleFalse(tp, cn.name, n);
                        patched++;
                    }
                }
            }
            if (patched != 1) throw new IllegalStateException("Expected 1 return true in tryPunch, got " + patched);
        }

        // handleBlockChange: clear oalgo$idle after addSectionIfNotTracked AND after oalgo$canSkipBlockChange returns false
        {
            MethodNode hbc = requireMethod(cn, "handleBlockChange",
                "(Lnet/minecraft/core/SectionPos;Lnet/minecraft/world/level/chunk/LevelChunkSection;IIILnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;)V");
            int p1 = 0, p2 = 0;
            for (AbstractInsnNode n : hbc.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "addSectionIfNotTracked".equals(mi.name)) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$idle", "Z"));
                    hbc.instructions.insert(mi, il);
                    p1++;
                } else if (n instanceof MethodInsnNode mi && "oalgo$canSkipBlockChange".equals(mi.name)) {
                    AbstractInsnNode jmp = nextReal(mi.getNext());
                    AbstractInsnNode ret = jmp != null ? nextReal(jmp.getNext()) : null;
                    if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ
                            && ret != null && ret.getOpcode() == Opcodes.RETURN) {
                        // Insert right after the jump target's label+frame (or before first real insn after ji.label)
                        AbstractInsnNode target = ji.label.getNext();
                        while (target != null && target.getOpcode() < 0) target = target.getNext();
                        if (target == null) throw new IllegalStateException("No insn after oalgo$canSkipBlockChange jump");
                        emitSetIdleFalse(hbc, cn.name, target);
                        p2++;
                    }
                }
            }
            if (p1 != 1 || p2 != 1) {
                throw new IllegalStateException("handleBlockChange anchors failed: p1=" + p1 + " p2=" + p2);
            }
        }

        // tick(SubLevelContainer)V: entry fast-return + tail re-arm
        {
            MethodNode tick = requireMethod(cn, "tick", "(L" + CONTAINER + ";)V");

            // Find final RETURN instruction
            AbstractInsnNode lastRet = null;
            for (AbstractInsnNode n : tick.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.RETURN) lastRet = n;
            }
            if (lastRet == null) throw new IllegalStateException("No RETURN in SubLevelPhysicsSystem.tick");

            // Tail re-arm right before final RETURN
            // At offset 201 (lastRet), existing F_FULL frame has locals [cn, CONTAINER, SERVER_CONTAINER, Iterator]
            LabelNode retLbl = new LabelNode();
            Object[] tailLocals = new Object[] { cn.name, CONTAINER, SERVER_CONTAINER, "java/util/Iterator" };
            InsnList rearm = new InsnList();
            rearm.add(new VarInsnNode(Opcodes.ALOAD, 1));
            rearm.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            rearm.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
            rearm.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rearm.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "punchCooldowns",
                "Lit/unimi/dsi/fastutil/objects/Object2IntMap;"));
            rearm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/objects/Object2IntMap", "isEmpty", "()Z", true));
            rearm.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
            rearm.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rearm.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "arbitraryObjects", "Ljava/util/Collection;"));
            rearm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            rearm.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
            rearm.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rearm.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "queuedWakeUps", "Ljava/util/Collection;"));
            rearm.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            rearm.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
            rearm.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rearm.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "ticketManager", "L" + TICKET_MGR + ";"));
            rearm.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TICKET_MGR, "oalgo$isIdle", "()Z", false));
            rearm.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
            rearm.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rearm.add(new InsnNode(Opcodes.ICONST_1));
            rearm.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$idle", "Z"));
            rearm.add(retLbl);
            rearm.add(fullFrame(tailLocals));
            tick.instructions.insertBefore(lastRet, rearm);

            // Entry guard: if (this.oalgo$idle && container.oalgo$isEmptySelf()) return;
            LabelNode run = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$idle", "Z"));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, run));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, run));
            guard.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, tick, guard, run);
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 5. LevelAccelerator.clearCache()V
    // -------------------------------------------------------------------------
    static void patchLevelAccel(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "clearCache", "()V");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode chkObj = new LabelNode();
        LabelNode chkPos = new LabelNode();
        LabelNode done = new LabelNode();
        Object[] locals = new Object[] { cn.name };

        // if (!this.cachedLevelChunks.isEmpty()) this.cachedLevelChunks.clear();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedLevelChunks",
            "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, chkObj));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedLevelChunks",
            "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "clear", "()V", true));

        // if (this.cachedChunkObj != null) this.cachedChunkObj = null;
        il.add(chkObj);
        il.add(fullFrame(locals));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedChunkObj",
            "Lnet/minecraft/world/level/chunk/LevelChunk;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, chkPos));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cachedChunkObj",
            "Lnet/minecraft/world/level/chunk/LevelChunk;"));

        // if (this.cachedChunkPos != 0L) this.cachedChunkPos = 0L;
        il.add(chkPos);
        il.add(fullFrame(locals));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedChunkPos", "J"));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "cachedChunkPos", "J"));

        il.add(done);
        il.add(fullFrame(locals));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 6. SubLevelStorage: oalgo$hasDiskRegions + no-create load/remove + NM-04 §4.1 fixes
    // -------------------------------------------------------------------------
    static void patchStorage(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        if (!hasField(cn, "oalgo$hasDiskRegions")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$hasDiskRegions", "Z", null, null));
        }
        if (!hasMethod(cn, "oalgo$hasDiskRegions", "()Z")) {
            MethodNode g = new MethodNode(PUB_SYN, "oalgo$hasDiskRegions", "()Z", null, null);
            g.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$hasDiskRegions", "Z"));
            g.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(g);
        }

        // Helper: private static boolean oalgo$probeDiskRegions(Path folder)
        if (!hasMethod(cn, "oalgo$probeDiskRegions", "(Ljava/nio/file/Path;)Z")) {
            MethodNode h = new MethodNode(PRIV_STAT_SYN, "oalgo$probeDiskRegions", "(Ljava/nio/file/Path;)Z", null, null);
            InsnList il = h.instructions;
            LabelNode tryOuter = new LabelNode();
            LabelNode tryInner = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode afterLoop = new LabelNode();
            LabelNode found = new LabelNode();
            LabelNode innerCatch = new LabelNode();
            LabelNode outerCatch = new LabelNode();
            LabelNode retFalse = new LabelNode();
            Object[] l1 = new Object[] { "java/nio/file/Path" };
            Object[] l2 = new Object[] { "java/nio/file/Path", "java/util/stream/Stream" };
            Object[] l3 = new Object[] { "java/nio/file/Path", "java/util/stream/Stream", "java/util/Iterator" };

            h.tryCatchBlocks.add(new TryCatchBlockNode(tryInner, found, innerCatch, null));
            h.tryCatchBlocks.add(new TryCatchBlockNode(tryOuter, retFalse, outerCatch, "java/lang/Throwable"));

            // if (folder == null || !Files.isDirectory(folder)) return false;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "isDirectory",
                "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

            // try { Stream s = Files.list(folder); try { ... } finally { s.close(); } } catch (Throwable) { return true; }
            il.add(tryOuter);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "list",
                "(Ljava/nio/file/Path;)Ljava/util/stream/Stream;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            il.add(tryInner);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator",
                "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(loop);
            il.add(fullFrame(l3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, afterLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "getFileName",
                "()Ljava/nio/file/Path;", true));
            il.add(new InsnNode(Opcodes.DUP));
            LabelNode nextIt = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, nextIt));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "toString",
                "()Ljava/lang/String;", true));
            il.add(new LdcInsnNode(".slvlr"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith",
                "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, found));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(nextIt);
            il.add(fullFrame(l3, "java/nio/file/Path"));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(afterLoop);
            il.add(fullFrame(l2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(found);
            il.add(fullFrame(l2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(innerCatch);
            il.add(fullFrame(l2, "java/lang/Throwable"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ATHROW));

            il.add(retFalse);
            il.add(fullFrame(l1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(outerCatch);
            il.add(fullFrame(l1, "java/lang/Throwable"));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            cn.methods.add(h);
        }

        // <init>(Path)V: set oalgo$hasDiskRegions = oalgo$probeDiskRegions(folder);
        {
            MethodNode init = requireMethod(cn, "<init>", "(Ljava/nio/file/Path;)V");
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n : init.instructions.toArray()) {
                if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
            }
            if (ret == null) throw new IllegalStateException("No RETURN in SubLevelStorage.<init>");
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$probeDiskRegions",
                "(Ljava/nio/file/Path;)Z", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$hasDiskRegions", "Z"));
            init.instructions.insertBefore(ret, il);
        }

        // Set oalgo$hasDiskRegions = true at entry of all 3 save methods
        String[] saveDescs = new String[] {
            "attemptSaveHoldingChunk:(L" + CHUNK_POS + ";L" + HOLDING_CHUNK + ";)V",
            "attemptSaveSubLevel:(L" + CHUNK_POS + ";Ldev/ryanhcode/sable/sublevel/storage/serialization/SubLevelData;)Ldev/ryanhcode/sable/sublevel/storage/holding/GlobalSavedSubLevelPointer;",
            "attemptSaveSubLevel:(Ldev/ryanhcode/sable/sublevel/storage/holding/GlobalSavedSubLevelPointer;Ldev/ryanhcode/sable/sublevel/storage/serialization/SubLevelData;)V",
        };
        for (String spec : saveDescs) {
            int sep = spec.indexOf(':');
            MethodNode sm = requireMethod(cn, spec.substring(0, sep), spec.substring(sep + 1));
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$hasDiskRegions", "Z"));
            sm.instructions.insertBefore(sm.instructions.getFirst(), il);
        }

        // Helper: private boolean oalgo$hasRegionOrCached(ChunkPos cp)
        if (!hasMethod(cn, "oalgo$hasRegionOrCached", "(L" + CHUNK_POS + ";)Z")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$hasRegionOrCached", "(L" + CHUNK_POS + ";)Z", null, null);
            InsnList il = h.instructions;
            LabelNode retFalse = new LabelNode();
            LabelNode retTrue = new LabelNode();
            Object[] locals = new Object[] { cn.name, CHUNK_POS };

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$hasDiskRegions", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regionCache",
                "Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "getRegionX", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "getRegionZ", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "pack", "(II)J", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "containsKey", "(J)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getPath",
                "(L" + CHUNK_POS + ";)Ljava/nio/file/Path;", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/LinkOption"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "exists",
                "(Ljava/nio/file/Path;[Ljava/nio/file/LinkOption;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(retTrue);
            il.add(fullFrame(locals));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(retFalse);
            il.add(fullFrame(locals));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // attemptLoadHoldingChunk(ChunkPos)SubLevelHoldingChunk: early-return null if !oalgo$hasRegionOrCached(cp)
        {
            MethodNode m = requireMethod(cn, "attemptLoadHoldingChunk", "(L" + CHUNK_POS + ";)L" + HOLDING_CHUNK + ";");
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$hasRegionOrCached",
                "(L" + CHUNK_POS + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new InsnNode(Opcodes.ARETURN));
            insertHeadGuard(cn, m, guard, cont);
        }

        // attemptRemoveHoldingChunk(ChunkPos)V: early-return if !oalgo$hasRegionOrCached(cp)
        {
            MethodNode m = requireMethod(cn, "attemptRemoveHoldingChunk", "(L" + CHUNK_POS + ";)V");
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$hasRegionOrCached",
                "(L" + CHUNK_POS + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, guard, cont);
        }

        // NM-04 §4.1 fix (1): getRegionStorageFile(ChunkPos, int) -> 2-arg getExternalPath(pos, idx) + drop eager createDirectoriesSafe(ext)
        {
            MethodNode m = requireMethod(cn, "getRegionStorageFile",
                "(L" + CHUNK_POS + ";I)Ldev/ryanhcode/sable/sublevel/storage/region/SubLevelStorageFile;");
            int extPatched = 0, mkdirDropped = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)
                        && "getExternalPath".equals(mi.name)
                        && ("(L" + CHUNK_POS + ";)Ljava/nio/file/Path;").equals(mi.desc)) {
                    m.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ILOAD, 2));
                    mi.desc = "(L" + CHUNK_POS + ";I)Ljava/nio/file/Path;";
                    extPatched++;
                    // Remove immediately following `astore 7; aload 7; invokestatic FileUtil.createDirectoriesSafe`
                    AbstractInsnNode astore7 = nextReal(mi.getNext());
                    AbstractInsnNode aload7 = astore7 != null ? nextReal(astore7.getNext()) : null;
                    AbstractInsnNode mkdirCall = aload7 != null ? nextReal(aload7.getNext()) : null;
                    if (astore7 instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE && vs.var == 7
                            && aload7 instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD && vl.var == 7
                            && mkdirCall instanceof MethodInsnNode mk && "createDirectoriesSafe".equals(mk.name)) {
                        m.instructions.remove(aload7);
                        m.instructions.remove(mkdirCall);
                        mkdirDropped++;
                    }
                }
            }
            if (extPatched != 1 || mkdirDropped != 1) {
                throw new IllegalStateException("NM-04 getRegionStorageFile patch failed: ext=" + extPatched + " mkdir=" + mkdirDropped);
            }
        }

        // NM-04 §4.1 fix (2): getRegionFile(ChunkPos) -> FileUtil.createDirectoriesSafe(this.folder) before getPath(cp)
        {
            MethodNode m = requireMethod(cn, "getRegionFile",
                "(L" + CHUNK_POS + ";)Ldev/ryanhcode/sable/sublevel/storage/region/SubLevelRegionFile;");
            int patched = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)
                        && "getPath".equals(mi.name)
                        && ("(L" + CHUNK_POS + ";)Ljava/nio/file/Path;").equals(mi.desc)) {
                    AbstractInsnNode aload1 = prevReal(mi.getPrevious());
                    AbstractInsnNode aload0 = aload1 != null ? prevReal(aload1.getPrevious()) : null;
                    if (aload0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "folder", "Ljava/nio/file/Path;"));
                        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/FileUtil",
                            "createDirectoriesSafe", "(Ljava/nio/file/Path;)V", false));
                        m.instructions.insertBefore(aload0, il);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) throw new IllegalStateException("NM-04 getRegionFile anchor not found");
        }

        // NM-04 §4.1 fix (3): close() -> clear storageCache and regionCache before exceptions.throwIfPresent()
        {
            MethodNode m = requireMethod(cn, "close", "()V");
            int patched = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/util/ExceptionCollector".equals(mi.owner)
                        && "throwIfPresent".equals(mi.name)) {
                    AbstractInsnNode aload1 = prevReal(mi.getPrevious());
                    if (aload1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1) {
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "storageCache",
                            "Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;"));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "clear", "()V", false));
                        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regionCache",
                            "Lit/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap;"));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "it/unimi/dsi/fastutil/longs/Long2ObjectLinkedOpenHashMap", "clear", "()V", false));
                        m.instructions.insertBefore(aload1, il);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) throw new IllegalStateException("NM-04 close() anchor not found");
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 7. SubLevelHoldingChunkMap: empty-dim skip in updateChunkStatus & processUnloads
    // -------------------------------------------------------------------------
    static void patchHoldingMap(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // updateChunkStatus(ChunkPos, boolean loaded)V
        {
            MethodNode m = requireMethod(cn, "updateChunkStatus", "(L" + CHUNK_POS + ";Z)V");
            LabelNode cont = new LabelNode();
            LabelNode loadedBranch = new LabelNode();
            LabelNode unloadedRet = new LabelNode();
            LabelNode loadedRet = new LabelNode();
            Object[] locals = new Object[] { cn.name, CHUNK_POS, Opcodes.INTEGER };
            InsnList guard = new InsnList();

            // if (!loaded) {
            //   if (loadedHoldingChunks.isEmpty() && container.oalgo$isEmptySelf()) {
            //     if (!chunksToLoad.isEmpty()) chunksToLoad.remove(pos.pack());
            //     return;
            //   }
            // } else {
            //   if (!storage.oalgo$hasDiskRegions() && loadedHoldingChunks.isEmpty() && container.oalgo$isEmptySelf()) {
            //     if (!chunksToUnload.isEmpty()) chunksToUnload.remove(pos.pack());
            //     return;
            //   }
            // }
            guard.add(new VarInsnNode(Opcodes.ILOAD, 2));
            guard.add(new JumpInsnNode(Opcodes.IFNE, loadedBranch));

            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "loadedHoldingChunks",
                "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "container", "L" + SERVER_CONTAINER + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunksToLoad",
                "Lit/unimi/dsi/fastutil/longs/LongSet;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/LongSet", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFNE, unloadedRet));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunksToLoad",
                "Lit/unimi/dsi/fastutil/longs/LongSet;"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "pack", "()J", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/LongSet", "remove", "(J)Z", true));
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(unloadedRet);
            guard.add(fullFrame(locals));
            guard.add(new InsnNode(Opcodes.RETURN));

            guard.add(loadedBranch);
            guard.add(fullFrame(locals));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "storage", "L" + STORAGE + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STORAGE, "oalgo$hasDiskRegions", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "loadedHoldingChunks",
                "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "container", "L" + SERVER_CONTAINER + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunksToUnload",
                "Lit/unimi/dsi/fastutil/longs/LongSet;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/LongSet", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFNE, loadedRet));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunksToUnload",
                "Lit/unimi/dsi/fastutil/longs/LongSet;"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHUNK_POS, "pack", "()J", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/longs/LongSet", "remove", "(J)Z", true));
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(loadedRet);
            guard.add(fullFrame(locals));
            guard.add(new InsnNode(Opcodes.RETURN));

            insertHeadGuard(cn, m, guard, cont);
        }

        // processUnloads()V: fast-clear chunksToUnload when loadedHoldingChunks.isEmpty(),
        // and fast-clear chunksToLoad when !storage.oalgo$hasDiskRegions() && loadedHoldingChunks.isEmpty() && container.oalgo$isEmptySelf()
        {
            MethodNode m = requireMethod(cn, "processUnloads", "()V");
            Object[] locals = new Object[] { cn.name };
            int pUnload = 0, pLoad = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "chunksToUnload".equals(fi.name)) {
                    AbstractInsnNode call = nextReal(fi.getNext());
                    AbstractInsnNode jmp = call != null ? nextReal(call.getNext()) : null;
                    if (call instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)
                            && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        LabelNode doUnload = new LabelNode();
                        InsnList fast = new InsnList();
                        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "loadedHoldingChunks",
                            "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
                        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
                        fast.add(new JumpInsnNode(Opcodes.IFEQ, doUnload));
                        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunksToUnload",
                            "Lit/unimi/dsi/fastutil/longs/LongSet;"));
                        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            "it/unimi/dsi/fastutil/longs/LongSet", "clear", "()V", true));
                        fast.add(new JumpInsnNode(Opcodes.GOTO, ji.label));
                        fast.add(doUnload);
                        fast.add(fullFrame(locals));
                        m.instructions.insert(ji, fast);
                        pUnload++;
                    }
                } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && cn.name.equals(fi.owner) && "chunksToLoad".equals(fi.name)) {
                    AbstractInsnNode call = nextReal(fi.getNext());
                    AbstractInsnNode jmp = call != null ? nextReal(call.getNext()) : null;
                    if (call instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)
                            && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        LabelNode doLoad = new LabelNode();
                        InsnList fast = new InsnList();
                        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "storage", "L" + STORAGE + ";"));
                        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STORAGE, "oalgo$hasDiskRegions", "()Z", false));
                        fast.add(new JumpInsnNode(Opcodes.IFNE, doLoad));
                        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "loadedHoldingChunks",
                            "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
                        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "isEmpty", "()Z", true));
                        fast.add(new JumpInsnNode(Opcodes.IFEQ, doLoad));
                        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "container", "L" + SERVER_CONTAINER + ";"));
                        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
                        fast.add(new JumpInsnNode(Opcodes.IFEQ, doLoad));
                        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "chunksToLoad",
                            "Lit/unimi/dsi/fastutil/longs/LongSet;"));
                        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                            "it/unimi/dsi/fastutil/longs/LongSet", "clear", "()V", true));
                        fast.add(new InsnNode(Opcodes.RETURN));
                        fast.add(doLoad);
                        fast.add(fullFrame(locals));
                        m.instructions.insert(ji, fast);
                        pLoad++;
                    }
                }
            }
            if (pUnload != 1 || pLoad != 1) {
                throw new IllegalStateException("processUnloads anchors failed: pUnload=" + pUnload + " pLoad=" + pLoad);
            }
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 8. SableCommonEvents.handleBlockChange (both clip §4.4 & perf #8)
    // -------------------------------------------------------------------------
    static void patchCommonEvents(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "handleBlockChange",
            "(L" + SERVER_LEVEL + ";Lnet/minecraft/world/level/chunk/LevelChunk;IIILnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;)V");

        // Find `astore 8` (container) and the following `aload 8; aload 7; invokevirtual getChunkHolder; astore 9`
        AbstractInsnNode astore8 = null;
        AbstractInsnNode getHolderAl8 = null;
        AbstractInsnNode getHolderCall = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && CONTAINER.equals(mi.owner) && "getContainer".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 8) {
                    astore8 = nxt;
                }
            } else if (n instanceof MethodInsnNode mi && SERVER_CONTAINER.equals(mi.owner) && "getChunkHolder".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(mi.getPrevious());
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null;
                if (p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                    getHolderAl8 = p2;
                    getHolderCall = mi;
                }
            }
        }
        if (astore8 == null || getHolderAl8 == null || getHolderCall == null) {
            throw new IllegalStateException("Could not find anchors in SableCommonEvents.handleBlockChange");
        }

        Object[] locals9 = new Object[] {
            SERVER_LEVEL, "net/minecraft/world/level/chunk/LevelChunk",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/block/state/BlockState",
            CHUNK_POS, SERVER_CONTAINER
        };
        Object[] locals10 = new Object[] {
            SERVER_LEVEL, "net/minecraft/world/level/chunk/LevelChunk",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/world/level/block/state/BlockState",
            CHUNK_POS, SERVER_CONTAINER, PLOT_CHUNK_HOLDER
        };

        // Insert null + empty/no-arbitrary-objects early-out right after astore 8
        LabelNode proceed = new LabelNode();
        LabelNode doRet = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, doRet));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_CONTAINER, "physicsSystem", "()L" + PHYS_SYS + ";", false));
        guard.add(new InsnNode(Opcodes.DUP));
        LabelNode nonNullPhys = new LabelNode();
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullPhys));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(nonNullPhys);
        guard.add(fullFrame(locals9, PHYS_SYS));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PHYS_SYS, "oalgo$hasNoArbitraryObjects", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        guard.add(doRet);
        guard.add(fullFrame(locals9));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(proceed);
        guard.add(fullFrame(locals9));
        m.instructions.insert(astore8, guard);

        // Wrap `container.getChunkHolder(pos)` so empty or !inBounds skips getChunkHolder cleanly
        AbstractInsnNode astore9 = nextReal(getHolderCall.getNext());
        if (!(astore9 instanceof VarInsnNode v9 && v9.getOpcode() == Opcodes.ASTORE && v9.var == 9)) {
            throw new IllegalStateException("Expected astore 9 after getChunkHolder in SableCommonEvents");
        }
        LabelNode nullHolder = new LabelNode();
        LabelNode afterHolder = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 8));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, nullHolder));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 8));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 7));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_CONTAINER, "inBounds", "(L" + CHUNK_POS + ";)Z", false));
        pre.add(new JumpInsnNode(Opcodes.IFEQ, nullHolder));
        m.instructions.insertBefore(getHolderAl8, pre);

        InsnList post = new InsnList();
        post.add(new JumpInsnNode(Opcodes.GOTO, afterHolder));
        post.add(nullHolder);
        post.add(fullFrame(locals9));
        post.add(new InsnNode(Opcodes.ACONST_NULL));
        post.add(new VarInsnNode(Opcodes.ASTORE, 9));
        post.add(afterHolder);
        post.add(fullFrame(locals10));
        m.instructions.insert(astore9, post);

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 9. ActiveSableCompanion: null & oalgo$isEmptySelf guards (clip §4.2 + perf #9)
    // -------------------------------------------------------------------------
    static void patchCompanion(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 9a. getAllIntersecting(Level, BoundingBox3dc)Iterable
        {
            MethodNode m = requireMethod(cn, "getAllIntersecting", "(L" + LEVEL + ";L" + BB3DC + ";)Ljava/lang/Iterable;");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode retEmpty = new LabelNode();
            LabelNode notServer = new LabelNode();
            Object[] l3 = new Object[] { cn.name, LEVEL, BB3DC };
            Object[] l5 = new Object[] { cn.name, LEVEL, BB3DC, CONTAINER };

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "getContainer",
                "(L" + LEVEL + ";)L" + CONTAINER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retEmpty));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_CONTAINER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notServer));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_CONTAINER));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_CONTAINER, "physicsSystem", "()L" + PHYS_SYS + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PHYS_SYS, "queryIntersecting",
                "(L" + BB3DC + ";)Ljava/lang/Iterable;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(notServer);
            il.add(fullFrame(l5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "queryIntersecting",
                "(L" + BB3DC + ";)Ljava/lang/Iterable;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(retEmpty);
            il.add(fullFrame(l3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 9b. getLastTrackingSubLevel(Entity)SubLevel: null-guard container
        {
            MethodNode m = requireMethod(cn, "getLastTrackingSubLevel", "(L" + ENTITY + ";)L" + SUBLEVEL + ";");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode retNull = new LabelNode();
            Object[] l2 = new Object[] { cn.name, ENTITY };

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT_MOV_EXT));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENT_MOV_EXT, "sable$getLastTrackingSubLevelID",
                "()Ljava/util/UUID;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "level", "()L" + LEVEL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "getContainer",
                "(L" + LEVEL + ";)L" + CONTAINER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getSubLevel",
                "(Ljava/util/UUID;)L" + SUBLEVEL + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(retNull);
            il.add(fullFrame(l2));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 9c. getContaining(Level, int, int)SubLevel: null + oalgo$isEmptySelf() fast-path
        {
            MethodNode m = requireMethod(cn, "getContaining", "(L" + LEVEL + ";II)L" + SUBLEVEL + ";");
            clearMethod(m);
            InsnList il = m.instructions;
            LabelNode retNull = new LabelNode();
            Object[] l4 = new Object[] { cn.name, LEVEL, Opcodes.INTEGER, Opcodes.INTEGER };

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "getContainer",
                "(L" + LEVEL + ";)L" + CONTAINER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "getPlot", "(II)L" + LEVEL_PLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_PLOT, "getSubLevel", "()L" + SUBLEVEL + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(retNull);
            il.add(fullFrame(l4));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 9d. oalgo$needsProjection(Level, double, double)Z: use oalgo$isEmptySelf()
        {
            MethodNode m = requireMethod(cn, "oalgo$needsProjection", "(L" + LEVEL + ";DD)Z");
            int patched = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && CONTAINER.equals(mi.owner) && "getAllSubLevels".equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(mi.getNext());
                    if (nxt instanceof MethodInsnNode mi2 && "isEmpty".equals(mi2.name)) {
                        mi.name = "oalgo$isEmptySelf";
                        mi.desc = "()Z";
                        m.instructions.remove(nxt);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) throw new IllegalStateException("Expected getAllSubLevels().isEmpty() in oalgo$needsProjection");
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 10 & 11. entity_aabb_lookup/{ServerLevelMixin, ClientLevelMixin}
    // -------------------------------------------------------------------------
    static void patchAabbLevelMixin(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addUniqueMixinField(cn, "oalgo$cachedEntityDelegate", "L" + ENTITY_GETTER + ";");
        addUniqueMixinField(cn, "oalgo$cachedEntityGetter", "L" + SABLE_ENTITY_GETTER + ";");

        MethodNode m = requireMethod(cn, "sable$postGetEntities", "(L" + ENTITY_GETTER + ";)L" + ENTITY_GETTER + ";");
        clearMethod(m);
        InsnList il = m.instructions;
        LabelNode miss = new LabelNode();
        Object[] locals = new Object[] { cn.name, ENTITY_GETTER };

        // if (this.oalgo$cachedEntityDelegate == original) {
        //   var g = this.oalgo$cachedEntityGetter;
        //   if (g != null) return g;
        // }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$cachedEntityDelegate", "L" + ENTITY_GETTER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$cachedEntityGetter", "L" + SABLE_ENTITY_GETTER + ";"));
        il.add(new InsnNode(Opcodes.DUP));
        LabelNode nullHit = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, nullHit));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(nullHit);
        il.add(fullFrame(locals, SABLE_ENTITY_GETTER));
        il.add(new InsnNode(Opcodes.POP));

        // SubLevelInclusiveLevelEntityGetter g = new SubLevelInclusiveLevelEntityGetter((Level)(Object)this, original);
        il.add(miss);
        il.add(fullFrame(locals));
        il.add(new TypeInsnNode(Opcodes.NEW, SABLE_ENTITY_GETTER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SABLE_ENTITY_GETTER, "<init>",
            "(L" + LEVEL + ";L" + ENTITY_GETTER + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$cachedEntityDelegate", "L" + ENTITY_GETTER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$cachedEntityGetter", "L" + SABLE_ENTITY_GETTER + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 12 & 13. ServerEntityMixin dead-wrapper annotation fix
    // -------------------------------------------------------------------------
    static void moveAnnotations(MethodNode from, MethodNode to) {
        if (from.visibleAnnotations != null && !from.visibleAnnotations.isEmpty()) {
            if (to.visibleAnnotations == null) to.visibleAnnotations = new ArrayList<>();
            to.visibleAnnotations.addAll(from.visibleAnnotations);
            from.visibleAnnotations = null;
        }
        if (from.invisibleAnnotations != null && !from.invisibleAnnotations.isEmpty()) {
            if (to.invisibleAnnotations == null) to.invisibleAnnotations = new ArrayList<>();
            to.invisibleAnnotations.addAll(from.invisibleAnnotations);
            from.invisibleAnnotations = null;
        }
        if (from.visibleParameterAnnotations != null) {
            to.visibleParameterAnnotations = from.visibleParameterAnnotations;
            to.visibleAnnotableParameterCount = from.visibleAnnotableParameterCount;
            from.visibleParameterAnnotations = null;
            from.visibleAnnotableParameterCount = 0;
        }
        if (from.invisibleParameterAnnotations != null) {
            to.invisibleParameterAnnotations = from.invisibleParameterAnnotations;
            to.invisibleAnnotableParameterCount = from.invisibleAnnotableParameterCount;
            from.invisibleParameterAnnotations = null;
            from.invisibleAnnotableParameterCount = 0;
        }
    }

    static void patchServerEntityStick(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String desc = "(L" + CI + ";Lcom/llamalad7/mixinextras/sugar/ref/LocalBooleanRef;)V";
        MethodNode wrapper = requireMethod(cn, "sable$pre", desc);
        MethodNode impl = requireMethod(cn, "oalgo$preImpl", desc);
        if ((impl.visibleAnnotations == null || impl.visibleAnnotations.isEmpty())
                && (wrapper.visibleAnnotations == null || wrapper.visibleAnnotations.isEmpty())) {
            throw new IllegalStateException("Neither sable$pre nor oalgo$preImpl has @Inject annotation");
        }
        moveAnnotations(impl, wrapper);
        addMarker(cn);
    }

    static void patchServerEntityRide(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String desc = "(L" + CI + ";)V";
        MethodNode wrapper = requireMethod(cn, "sable$beforeSendChanges", desc);
        MethodNode impl = requireMethod(cn, "oalgo$beforeSendChangesImpl", desc);
        if ((impl.visibleAnnotations == null || impl.visibleAnnotations.isEmpty())
                && (wrapper.visibleAnnotations == null || wrapper.visibleAnnotations.isEmpty())) {
            throw new IllegalStateException("Neither sable$beforeSendChanges nor oalgo$beforeSendChangesImpl has @Inject");
        }
        moveAnnotations(impl, wrapper);
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 14. server_entities_tick/ServerLevelMixin: fix broken ifnull 33 -> 55 + oalgo$isEmptySelf()
    // -------------------------------------------------------------------------
    static void patchServerEntitiesTickSl(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "sable$wrapEntityTickingRange",
            "(Lnet/minecraft/server/level/DistanceManager;JL" + OPERATION + ";)Z");

        // Locate callOriginal label (right before `aload 4; iconst_2; anewarray ... Operation.call`)
        LabelNode callOriginal = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && OPERATION.equals(mi.owner) && "call".equals(mi.name)) {
                for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof LabelNode ln) { callOriginal = ln; break; }
                }
                break;
            }
        }
        if (callOriginal == null) throw new IllegalStateException("Could not find callOriginal label in sable$wrapEntityTickingRange");

        // Find `aload 6; ifnull <broken>; aload 6; lload_2; ... inBounds`
        int fixed = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                AbstractInsnNode p = prevReal(ji.getPrevious());
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 6) {
                    ji.label = callOriginal;
                    InsnList emptyChk = new InsnList();
                    emptyChk.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    emptyChk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
                    emptyChk.add(new JumpInsnNode(Opcodes.IFNE, callOriginal));
                    m.instructions.insert(ji, emptyChk);
                    fixed++;
                    break;
                }
            }
        }
        if (fixed != 1) throw new IllegalStateException("Could not find broken ifnull in sable$wrapEntityTickingRange");
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 15. PersistentEntitySectionManagerMixin.processChunkUnload
    // -------------------------------------------------------------------------
    static void patchPesm(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "processChunkUnload", "(JL" + CIR + ";)V");

        // 15a. Inside entity loop: null + oalgo$isEmptySelf() guard on getContainer(entity.level())
        // Find `invokestatic SubLevelContainer.getContainer`, `aload 10`, `chunkPosition`, `inBounds`, `istore 11`, `iload 11`, `ifeq <nextEnt>`
        int loopFixed = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && CONTAINER.equals(mi.owner) && "getContainer".equals(mi.name)) {
                AbstractInsnNode a1 = nextReal(mi.getNext()); // aload 10
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null; // chunkPosition
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null; // inBounds
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null; // istore 11
                AbstractInsnNode a5 = a4 != null ? nextReal(a4.getNext()) : null; // iload 11
                AbstractInsnNode a6 = a5 != null ? nextReal(a5.getNext()) : null; // ifeq <nextEnt>
                if (a3 instanceof MethodInsnNode miInb && "inBounds".equals(miInb.name)
                        && a6 instanceof JumpInsnNode jiNext && jiNext.getOpcode() == Opcodes.IFEQ) {
                    // Convert the existing F_APPEND FrameNode at offset 138 (after removalReason check) to F_FULL so adding a frame before it is 100% valid
                    Object[] loopBodyLocals = new Object[] {
                        cn.name, Opcodes.LONG, CIR,
                        "java/util/List", "java/util/Iterator",
                        "net/minecraft/world/level/entity/EntitySection",
                        "java/util/List", "java/util/Iterator",
                        "net/minecraft/world/level/entity/EntityAccess",
                        ENTITY
                    };
                    Object[] loopBodyWithInt = new Object[] {
                        cn.name, Opcodes.LONG, CIR,
                        "java/util/List", "java/util/Iterator",
                        "net/minecraft/world/level/entity/EntitySection",
                        "java/util/List", "java/util/Iterator",
                        "net/minecraft/world/level/entity/EntityAccess",
                        ENTITY, Opcodes.INTEGER
                    };
                    for (AbstractInsnNode scan = a6.getNext(); scan != null; scan = scan.getNext()) {
                        if (scan instanceof FrameNode fn && fn.type == Opcodes.F_APPEND) {
                            fn.type = Opcodes.F_FULL;
                            fn.local = new ArrayList<>(List.of(loopBodyWithInt));
                            fn.stack = new ArrayList<>();
                            break;
                        }
                    }

                    // Right after getContainer: dup; ifnull popAndSkip; dup; oalgo$isEmptySelf; ifne popAndSkip; -> fall through to original aload 10; chunkPosition; inBounds!
                    LabelNode popAndSkip = new LabelNode();
                    LabelNode doInBounds = new LabelNode();
                    InsnList chk = new InsnList();
                    chk.add(new InsnNode(Opcodes.DUP));
                    chk.add(new JumpInsnNode(Opcodes.IFNULL, popAndSkip));
                    chk.add(new InsnNode(Opcodes.DUP));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONTAINER, "oalgo$isEmptySelf", "()Z", false));
                    chk.add(new JumpInsnNode(Opcodes.IFEQ, doInBounds));
                    chk.add(popAndSkip);
                    chk.add(fullFrame(loopBodyLocals, CONTAINER));
                    chk.add(new InsnNode(Opcodes.POP));
                    chk.add(new JumpInsnNode(Opcodes.GOTO, jiNext.label));
                    chk.add(doInBounds);
                    chk.add(fullFrame(loopBodyLocals, CONTAINER));
                    m.instructions.insert(mi, chk);
                    loopFixed++;
                    break;
                }
            }
        }
        if (loopFixed != 1) throw new IllegalStateException("Could not find getContainer+inBounds in processChunkUnload");

        // 15b. Entry plot-bounds early-out (before sectionStorage.getExistingSectionsInChunk)
        LabelNode inPlot = new LabelNode();
        LabelNode doRet = new LabelNode();
        Object[] entryLoc = entryLocals(cn, m);
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.LLOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getX", "(J)I", false));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER, "DEFAULT_LOG_PLOT_SIZE", "I"));
        guard.add(new InsnNode(Opcodes.ISHR));
        guard.add(new IntInsnNode(Opcodes.SIPUSH, 10000));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, doRet));
        guard.add(new VarInsnNode(Opcodes.LLOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getZ", "(J)I", false));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, CONTAINER, "DEFAULT_LOG_PLOT_SIZE", "I"));
        guard.add(new InsnNode(Opcodes.ISHR));
        guard.add(new IntInsnNode(Opcodes.SIPUSH, 10000));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, inPlot));
        guard.add(doRet);
        guard.add(fullFrame(entryLoc));
        guard.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(cn, m, guard, inPlot);

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 16. BoilerDataMixin: oalgo$isEmpty guards
    // -------------------------------------------------------------------------
    static void patchBoiler(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 16a. sable$forceUpdateHeatIfDisconnected(FluidTankBlockEntity, CallbackInfo)V
        {
            MethodNode m = requireMethod(cn, "sable$forceUpdateHeatIfDisconnected",
                "(Lcom/simibubi/create/content/fluids/tank/FluidTankBlockEntity;L" + CI + ";)V");
            LabelNode cont = new LabelNode();
            LabelNode doRet = new LabelNode();
            Object[] locals = entryLocals(cn, m);
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, doRet));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "com/simibubi/create/content/fluids/tank/FluidTankBlockEntity", "getLevel", "()L" + LEVEL + ";", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(doRet);
            guard.add(fullFrame(locals));
            guard.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, guard, cont);
        }

        // 16b. sable$subLevelHeating: after original == -1.0f check (right before getstatic Sable.HELPER)
        {
            MethodNode m = requireMethod(cn, "sable$subLevelHeating",
                "(L" + LEVEL + ";L" + BLOCK_POS + ";Lnet/minecraft/world/level/block/state/BlockState;L" + OPERATION + ";)F");
            int patched = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && SABLE.equals(fi.owner) && "HELPER".equals(fi.name)) {
                    LabelNode cont = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                    guard.add(new LdcInsnNode(-1.0f));
                    guard.add(new InsnNode(Opcodes.FRETURN));
                    guard.add(cont);
                    guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    m.instructions.insertBefore(fi, guard);
                    patched++;
                    break;
                }
            }
            if (patched != 1) throw new IllegalStateException("Could not find Sable.HELPER in sable$subLevelHeating");
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 17. CanFallAtleastHelper.canFallAtleastWithSubLevels
    // -------------------------------------------------------------------------
    static void patchCanFall(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "canFallAtleastWithSubLevels",
            "(L" + LEVEL + ";L" + AABB + ";)L" + VECTOR3D + ";");
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.ACONST_NULL));
        guard.add(new InsnNode(Opcodes.ARETURN));
        insertHeadGuard(cn, m, guard, cont);
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 18. WaterOcclusionContainer: oalgo$isEmpty + empty fast-paths
    // -------------------------------------------------------------------------
    static void patchWaterOccContainer(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        if (!hasMethod(cn, "oalgo$isEmpty", "()Z")) {
            MethodNode h = new MethodNode(PUB_SYN, "oalgo$isEmpty", "()Z", null, null);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regions", "Ljava/util/Set;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        {
            MethodNode m = requireMethod(cn, "isOccluded", "(L" + VEC3 + ";)Z");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regions", "Ljava/util/Set;"));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            insertHeadGuard(cn, m, g, cont);
        }
        {
            MethodNode m = requireMethod(cn, "getOccludingRegion",
                "(L" + VEC3 + ";)Ldev/ryanhcode/sable/sublevel/water_occlusion/WaterOcclusionRegion;");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regions", "Ljava/util/Set;"));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new InsnNode(Opcodes.ACONST_NULL));
            g.add(new InsnNode(Opcodes.ARETURN));
            insertHeadGuard(cn, m, g, cont);
        }
        {
            MethodNode m = requireMethod(cn, "markDirty", "(L" + BLOCK_POS + ";)V");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "regions", "Ljava/util/Set;"));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, g, cont);
        }
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 19. EntityFluidInteractionMixin: skip new Vec3 / getCenter when WaterOcclusionContainer empty
    // -------------------------------------------------------------------------
    static void patchWaterOccEfi(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String[][] specs = new String[][] {
            { "sable$occludeBody", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";L" + OPERATION + ";L" + ENTITY + ";)Lnet/minecraft/world/level/material/FluidState;", "5" },
            { "sable$occludeEyes", "(Lnet/minecraft/world/level/material/FluidState;Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";L" + OPERATION + ";L" + ENTITY + ";)F", "6" },
        };
        for (String[] sp : specs) {
            MethodNode m = requireMethod(cn, sp[0], sp[1]);
            int varIdx = Integer.parseInt(sp[2]);
            int patched = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode p = prevReal(ji.getPrevious());
                    if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == varIdx) {
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ALOAD, varIdx));
                        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WATER_OCC, "oalgo$isEmpty", "()Z", false));
                        il.add(new JumpInsnNode(Opcodes.IFNE, ji.label));
                        m.instructions.insert(ji, il);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) throw new IllegalStateException("Could not find ifnull in " + sp[0]);
        }
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 20. water_occlusion/EntityMixin.sable$isOccluded
    // -------------------------------------------------------------------------
    static void patchWaterOccEnt(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "sable$isOccluded", "()Z");
        int patched = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                AbstractInsnNode p = prevReal(ji.getPrevious());
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                    // Insert right after the frame at ji.label
                    AbstractInsnNode target = ji.label.getNext();
                    while (target != null && target.getOpcode() < 0) target = target.getNext();
                    if (target == null) throw new IllegalStateException("No insn after ifnonnull in sable$isOccluded");
                    LabelNode cont = new LabelNode();
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WATER_OCC, "oalgo$isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                    il.add(new InsnNode(Opcodes.ICONST_0));
                    il.add(new InsnNode(Opcodes.IRETURN));
                    il.add(cont);
                    il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                    m.instructions.insertBefore(target, il);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) throw new IllegalStateException("Could not find ifnonnull in sable$isOccluded");
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 21. water_occlusion/WaterFluidMixin.sable$addUnderwaterParticle
    // -------------------------------------------------------------------------
    static void patchWaterOccFluid(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "sable$addUnderwaterParticle",
            "(L" + LEVEL + ";Lnet/minecraft/core/particles/ParticleOptions;DDDDDDL" + OPERATION + ";)V");

        LabelNode callOriginal = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && OPERATION.equals(mi.owner) && "call".equals(mi.name)) {
                for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof LabelNode ln) { callOriginal = ln; break; }
                }
                break;
            }
        }
        if (callOriginal == null) throw new IllegalStateException("Could not find callOriginal in sable$addUnderwaterParticle");

        // Replace frame at callOriginal (originally F_APPEND [Vec3] for unused local 17) with F_FULL locals 0..16
        Object[] locals16 = new Object[] {
            cn.name, LEVEL, "net/minecraft/core/particles/ParticleOptions",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            OPERATION, WATER_OCC
        };
        FrameNode callOrigFrame = nextFrameAfter(callOriginal);
        if (callOrigFrame == null) throw new IllegalStateException("No FrameNode at callOriginal in WaterFluidMixin");
        callOrigFrame.type = Opcodes.F_FULL;
        callOrigFrame.local = new ArrayList<>(List.of(locals16));
        callOrigFrame.stack = new ArrayList<>();

        // After `ifnonnull <nonNull>; return; <nonNull>:`, insert `if (c.oalgo$isEmpty()) goto callOriginal;`
        int patched = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                AbstractInsnNode target = ji.label.getNext();
                while (target != null && target.getOpcode() < 0) target = target.getNext();
                if (target == null) throw new IllegalStateException("No insn after ifnonnull in WaterFluidMixin");
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 16));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WATER_OCC, "oalgo$isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, callOriginal));
                m.instructions.insertBefore(target, il);
                patched++;
                break;
            }
        }
        if (patched != 1) throw new IllegalStateException("Could not find ifnonnull in WaterFluidMixin");
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 22. entities_stick_sublevels/LivingEntityMixin: zero-alloc fast-paths
    // -------------------------------------------------------------------------
    static void patchLivingStick(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // sable$modifyXDifference(D)D
        {
            MethodNode m = requireMethod(cn, "sable$modifyXDifference", "(D)D");
            LabelNode slow = new LabelNode();
            InsnList g = new InsnList();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "HELPER", "L" + COMPANION + ";"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPANION, "getTrackingSubLevel",
                "(L" + ENTITY + ";)L" + SUBLEVEL + ";", false));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new InsnNode(Opcodes.FCONST_1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ENT_UTIL, "getCustomEntityOrientation",
                "(L" + ENTITY + ";F)Lorg/joml/Quaterniondc;", false));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "position", "()L" + VEC3 + ";", false));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "xo", "D"));
            g.add(new InsnNode(Opcodes.DSUB));
            g.add(new InsnNode(Opcodes.DRETURN));
            insertHeadGuard(cn, m, g, slow);
        }

        // sable$modifyZDifference(D)D
        {
            MethodNode m = requireMethod(cn, "sable$modifyZDifference", "(D)D");
            LabelNode slow = new LabelNode();
            InsnList g = new InsnList();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "HELPER", "L" + COMPANION + ";"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPANION, "getTrackingSubLevel",
                "(L" + ENTITY + ";)L" + SUBLEVEL + ";", false));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new InsnNode(Opcodes.FCONST_1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ENT_UTIL, "getCustomEntityOrientation",
                "(L" + ENTITY + ";F)Lorg/joml/Quaterniondc;", false));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "position", "()L" + VEC3 + ";", false));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "zo", "D"));
            g.add(new InsnNode(Opcodes.DSUB));
            g.add(new InsnNode(Opcodes.DRETURN));
            insertHeadGuard(cn, m, g, slow);
        }

        // sable$walkAnimation(LivingEntity, float, boolean)V
        {
            MethodNode m = requireMethod(cn, "sable$walkAnimation", "(L" + LIVING_ENTITY + ";FZ)V");
            LabelNode slow = new LabelNode();
            LabelNode zeroY = new LabelNode();
            LabelNode afterY = new LabelNode();
            Object[] baseLoc = new Object[] { cn.name, LIVING_ENTITY, Opcodes.FLOAT, Opcodes.INTEGER, VEC3 };
            InsnList g = new InsnList();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "HELPER", "L" + COMPANION + ";"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPANION, "getTrackingSubLevel",
                "(L" + ENTITY + ";)L" + SUBLEVEL + ";", false));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new InsnNode(Opcodes.FCONST_1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ENT_UTIL, "getCustomEntityOrientation",
                "(L" + ENTITY + ";F)Lorg/joml/Quaterniondc;", false));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, slow));

            // Vec3 p = this.position(); (local 4)
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "position", "()L" + VEC3 + ";", false));
            g.add(new VarInsnNode(Opcodes.ASTORE, 4));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            // dx
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "x", "D"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "xo", "D"));
            g.add(new InsnNode(Opcodes.DSUB));
            // dy = includeY ? p.y - this.yo : 0.0
            g.add(new VarInsnNode(Opcodes.ILOAD, 3));
            g.add(new JumpInsnNode(Opcodes.IFEQ, zeroY));
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "y", "D"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "yo", "D"));
            g.add(new InsnNode(Opcodes.DSUB));
            g.add(new JumpInsnNode(Opcodes.GOTO, afterY));
            g.add(zeroY);
            g.add(fullFrame(baseLoc, cn.name, Opcodes.DOUBLE));
            g.add(new InsnNode(Opcodes.DCONST_0));
            g.add(afterY);
            g.add(fullFrame(baseLoc, cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE));
            // dz
            g.add(new VarInsnNode(Opcodes.ALOAD, 4));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, VEC3, "z", "D"));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "zo", "D"));
            g.add(new InsnNode(Opcodes.DSUB));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "length", "(DDD)D", false));
            g.add(new InsnNode(Opcodes.D2F));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "updateWalkAnimation", "(F)V", false));
            g.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, g, slow);
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 23. entity_sublevel_collision/EntityMixin: zero-alloc inheritedVec + reused CollisionInfo + tickInject guard
    // -------------------------------------------------------------------------
    static void patchEntColl(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        addUniqueMixinField(cn, "oalgo$reusedCollisionInfo", "L" + COLL_INFO + ";");

        // 23a. sable$collideRedirect(Entity, Vec3)Vec3
        {
            MethodNode m = requireMethod(cn, "sable$collideRedirect", "(L" + ENTITY + ";L" + VEC3 + ";)L" + VEC3 + ";");

            // Find:
            //   (1) `instanceof LivingEntity; ifeq <afterLiving>` and `invokestatic JOMLConversion.toMojang`
            //   (2) `astore 7` (preDeltaMovement), right before `aload_0; aload_1; ... SubLevelEntityCollision.collide`
            //   (3) `aload_0; getfield sable$collisionInfo; getfield motion; astore 8` (offset 141 label)
            //   (4) The F_APPEND [SubLevel, Vec3] frame at offset 129 (`aload_1; instanceof ServerPlayer`)
            LabelNode afterLiving = null;
            MethodInsnNode toMojangCall = null;
            AbstractInsnNode astore7 = null;
            LabelNode offset141Label = null;
            FrameNode offset129Frame = null;

            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (afterLiving == null && n instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.INSTANCEOF && LIVING_ENTITY.equals(ti.desc)) {
                    AbstractInsnNode nxt = nextReal(ti.getNext());
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        afterLiving = ji.label;
                    }
                }
                if (toMojangCall == null && n instanceof MethodInsnNode mi
                        && "dev/ryanhcode/sable/companion/math/JOMLConversion".equals(mi.owner)
                        && "toMojang".equals(mi.name)) {
                    toMojangCall = mi;
                }
                if (astore7 == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 7) {
                    astore7 = v;
                }
                if (offset129Frame == null && n instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.INSTANCEOF && SERVER_PLAYER.equals(ti.desc)) {
                    for (AbstractInsnNode p = ti.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof FrameNode fn) { offset129Frame = fn; break; }
                    }
                }
                if (offset141Label == null && n instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD && COLL_INFO.equals(fi.owner) && "motion".equals(fi.name)) {
                    for (AbstractInsnNode p = fi.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof LabelNode ln) { offset141Label = ln; break; }
                    }
                }
            }
            if (afterLiving == null || toMojangCall == null || astore7 == null
                    || offset129Frame == null || offset141Label == null) {
                throw new IllegalStateException("Could not locate anchors in sable$collideRedirect");
            }

            Object[] locals6 = new Object[] { cn.name, ENTITY, VEC3, ENTITY, VEC3, VEC3 };
            Object[] locals8 = new Object[] { cn.name, ENTITY, VEC3, ENTITY, VEC3, VEC3, SUBLEVEL, VEC3 };

            // (1) Guard toMojang: on stack right before toMojangCall is `Vector3d iv`
            // If iv.x == 0 && iv.y == 0 && iv.z == 0 -> pop iv; goto afterLiving;
            {
                LabelNode nonZero = new LabelNode();
                LabelNode popZero = new LabelNode();
                InsnList zchk = new InsnList();
                zchk.add(new InsnNode(Opcodes.DUP));
                zchk.add(new FieldInsnNode(Opcodes.GETFIELD, VECTOR3D, "x", "D"));
                zchk.add(new InsnNode(Opcodes.DCONST_0));
                zchk.add(new InsnNode(Opcodes.DCMPL));
                zchk.add(new JumpInsnNode(Opcodes.IFNE, nonZero));
                zchk.add(new InsnNode(Opcodes.DUP));
                zchk.add(new FieldInsnNode(Opcodes.GETFIELD, VECTOR3D, "y", "D"));
                zchk.add(new InsnNode(Opcodes.DCONST_0));
                zchk.add(new InsnNode(Opcodes.DCMPL));
                zchk.add(new JumpInsnNode(Opcodes.IFNE, nonZero));
                zchk.add(new InsnNode(Opcodes.DUP));
                zchk.add(new FieldInsnNode(Opcodes.GETFIELD, VECTOR3D, "z", "D"));
                zchk.add(new InsnNode(Opcodes.DCONST_0));
                zchk.add(new InsnNode(Opcodes.DCMPL));
                zchk.add(new JumpInsnNode(Opcodes.IFNE, nonZero));
                zchk.add(popZero);
                zchk.add(new InsnNode(Opcodes.POP));
                zchk.add(new JumpInsnNode(Opcodes.GOTO, afterLiving));
                zchk.add(nonZero);
                zchk.add(fullFrame(new Object[] { cn.name, ENTITY, VEC3, ENTITY, VEC3, VEC3, LIVING_ENTITY }, VECTOR3D));
                m.instructions.insertBefore(toMojangCall, zchk);

                // Note: afterLiving originally had `F_APPEND [Entity, Vec3, Vec3]` relative to method entry (3 locals).
                // Since we inserted a frame with 7 locals inside the if-branch right before afterLiving,
                // convert afterLiving's FrameNode to F_FULL [cn, Entity, Vec3, Entity, Vec3, Vec3]!
                FrameNode afterLivingFrame = nextFrameAfter(afterLiving);
                if (afterLivingFrame == null) throw new IllegalStateException("No FrameNode at afterLiving");
                afterLivingFrame.type = Opcodes.F_FULL;
                afterLivingFrame.local = new ArrayList<>(List.of(locals6));
                afterLivingFrame.stack = new ArrayList<>();
            }

            // (2) Convert offset 129 FrameNode (originally F_APPEND [SubLevel, Vec3]) to F_FULL locals8
            offset129Frame.type = Opcodes.F_FULL;
            offset129Frame.local = new ArrayList<>(List.of(locals8));
            offset129Frame.stack = new ArrayList<>();

            // (3) Insert reused CollisionInfo fast-path right after `astore 7`
            LabelNode slowCollide = new LabelNode();
            LabelNode haveCi = new LabelNode();
            InsnList fast = new InsnList();
            // if (preTrackingSubLevel != null) goto slowCollide
            fast.add(new VarInsnNode(Opcodes.ALOAD, 6));
            fast.add(new JumpInsnNode(Opcodes.IFNONNULL, slowCollide));
            // if (entity instanceof ServerPlayer) goto slowCollide
            fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
            fast.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
            fast.add(new JumpInsnNode(Opcodes.IFNE, slowCollide));
            // if (inheritedVec != Vec3.ZERO) goto slowCollide
            fast.add(new VarInsnNode(Opcodes.ALOAD, 5));
            fast.add(new FieldInsnNode(Opcodes.GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
            fast.add(new JumpInsnNode(Opcodes.IF_ACMPNE, slowCollide));
            // if (!SubLevelContainer.oalgo$isEmpty(this.level)) goto slowCollide
            fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
            fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            fast.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            fast.add(new JumpInsnNode(Opcodes.IFEQ, slowCollide));

            // CollisionInfo ci = this.oalgo$reusedCollisionInfo;
            // if (ci == null) { ci = new CollisionInfo(); this.oalgo$reusedCollisionInfo = ci; }
            fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
            fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$reusedCollisionInfo", "L" + COLL_INFO + ";"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new JumpInsnNode(Opcodes.IFNONNULL, haveCi));
            fast.add(new InsnNode(Opcodes.POP));
            fast.add(new TypeInsnNode(Opcodes.NEW, COLL_INFO));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COLL_INFO, "<init>", "()V", false));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
            fast.add(new InsnNode(Opcodes.SWAP));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$reusedCollisionInfo", "L" + COLL_INFO + ";"));

            fast.add(haveCi);
            fast.add(fullFrame(locals8, COLL_INFO));
            // Stack has [ci]. Reset all fields and assign to this.sable$collisionInfo
            String[] boolFields = new String[] {
                "subLevelHorizontalCollision", "horizontalCollision", "verticalCollision",
                "verticalCollisionBelow", "minorHorizontalCollision"
            };
            for (String bf : boolFields) {
                fast.add(new InsnNode(Opcodes.DUP));
                fast.add(new InsnNode(Opcodes.ICONST_0));
                fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, bf, "Z"));
            }
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new InsnNode(Opcodes.ACONST_NULL));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, "trackingSubLevel", "L" + SUBLEVEL + ";"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new InsnNode(Opcodes.ACONST_NULL));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, "inheritedMotion", "L" + VEC3 + ";"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new InsnNode(Opcodes.ACONST_NULL));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, "preTrackingSubLevel", "L" + SUBLEVEL + ";"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new InsnNode(Opcodes.ACONST_NULL));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, "firstCollisions", "Ljava/util/Map;"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new VarInsnNode(Opcodes.ALOAD, 4));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, "motion", "L" + VEC3 + ";"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new VarInsnNode(Opcodes.ALOAD, 7));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, COLL_INFO, "preDeltaMovement", "L" + VEC3 + ";"));
            // this.sable$collisionInfo = ci;
            fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
            fast.add(new InsnNode(Opcodes.SWAP));
            fast.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$collisionInfo", "L" + COLL_INFO + ";"));
            fast.add(new JumpInsnNode(Opcodes.GOTO, offset141Label));

            fast.add(slowCollide);
            fast.add(fullFrame(locals8));
            m.instructions.insert(astore7, fast);
        }

        // 23b. sable$tickInject(CallbackInfo)V: early-return when trackingSubLevel == null && oalgo$isEmpty(level)
        {
            MethodNode m = requireMethod(cn, "sable$tickInject", "(L" + CI + ";)V");
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$trackingSubLevel", "L" + SUBLEVEL + ";"));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + LEVEL + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, guard, cont);
        }

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 24. death_message/EntityMixin.sable$updateLastSubLevelId
    // -------------------------------------------------------------------------
    static void patchDeathEnt(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "sable$updateLastSubLevelId", "(L" + CI + ";)V");
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, ENT_MOV_EXT));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENT_MOV_EXT, "sable$getLastTrackingSubLevelID",
            "()Ljava/util/UUID;", true));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(cn, m, guard, cont);
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 25. plot/PlayerListMixin.sable$broadcast: indexed loop + primitive 7-arg distanceSquaredWithSubLevels
    // -------------------------------------------------------------------------
    static void patchPlayerList(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        String desc = "(L" + PLAYER + ";DDDDLnet/minecraft/resources/ResourceKey;Lnet/minecraft/network/protocol/Packet;L" + CI + ";)V";
        MethodNode m = requireMethod(cn, "sable$broadcast", desc);
        clearMethod(m);
        InsnList il = m.instructions;

        // Params: 0=this, 1=except, 2-3=x, 4-5=y, 6-7=z, 8-9=radius, 10=dim, 11=packet, 12=ci
        // Locals: 13=helper, 14=players(List), 15-16=radiusSq(double), 17=i(int), 18=p(ServerPlayer), 19=lvl(ServerLevel)
        Object[] loopLocals = new Object[] {
            cn.name, PLAYER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/resources/ResourceKey", "net/minecraft/network/protocol/Packet", CI,
            COMPANION, "java/util/List", Opcodes.DOUBLE, Opcodes.INTEGER
        };
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, SABLE, "HELPER", "L" + COMPANION + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "players", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 15));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17));

        il.add(loop);
        il.add(fullFrame(loopLocals));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));

        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, next));

        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));

        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, next));

        // helper.distanceSquaredWithSubLevels(lvl, p.getX(), p.getY(), p.getZ(), x, y, z) < radiusSq
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getX", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getY", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getZ", "()D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new VarInsnNode(Opcodes.DLOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPANION, "distanceSquaredWithSubLevels",
            "(L" + LEVEL + ";DDDDDD)D", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 15));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, next));

        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "connection",
            "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/server/network/ServerGamePacketListenerImpl", "send",
            "(Lnet/minecraft/network/protocol/Packet;)V", false));

        il.add(next);
        il.add(fullFrame(loopLocals));
        il.add(new IincInsnNode(17, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(fullFrame(loopLocals));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CI, "cancel", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 26. particle/ClientLevelMixin.sable$subLevelAnimateTick
    // -------------------------------------------------------------------------
    static void patchPartCl(ClassNode cn) {
        if (hasField(cn, MARKER)) return;
        MethodNode m = requireMethod(cn, "sable$subLevelAnimateTick",
            "(IIIL" + CI + ";Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/block/Block;Lnet/minecraft/core/BlockPos$MutableBlockPos;)V");
        LabelNode cont = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        insertHeadGuard(cn, m, g, cont);
        addMarker(cn);
    }

    // -------------------------------------------------------------------------
    // 27. particle/ParticleMixin: initialKickOut + removeUpwardsVelocity + addUpwardsVelocity
    // -------------------------------------------------------------------------
    static void patchPartP(ClassNode cn) {
        if (hasField(cn, MARKER)) return;

        // 27a. sable$initialKickOut()V: check checkedInitialKick & oalgo$isEmpty BEFORE new Vec3
        {
            MethodNode m = requireMethod(cn, "sable$initialKickOut", "()V");
            LabelNode cont = new LabelNode();
            LabelNode checkEmpty = new LabelNode();
            Object[] locals = new Object[] { cn.name };
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sable$checkedInitialKick", "Z"));
            g.add(new JumpInsnNode(Opcodes.IFEQ, checkEmpty));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(checkEmpty);
            g.add(fullFrame(locals));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLIENT_LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new InsnNode(Opcodes.ICONST_1));
            g.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "sable$checkedInitialKick", "Z"));
            g.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, g, cont);
        }

        // 27b. sable$removeUpwardsVelocity(D)D
        {
            MethodNode m = requireMethod(cn, "sable$removeUpwardsVelocity", "(D)D");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "L" + CLIENT_LEVEL + ";"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new VarInsnNode(Opcodes.DLOAD, 1));
            g.add(new InsnNode(Opcodes.DRETURN));
            insertHeadGuard(cn, m, g, cont);
        }

        // 27c. sable$addUpwardsVelocity(ClientLevel, DDDDDD, CallbackInfo)V
        {
            MethodNode m = requireMethod(cn, "sable$addUpwardsVelocity", "(L" + CLIENT_LEVEL + ";DDDDDDL" + CI + ";)V");
            LabelNode cont = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 1));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONTAINER, "oalgo$isEmpty", "(L" + LEVEL + ";)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            g.add(new InsnNode(Opcodes.RETURN));
            insertHeadGuard(cn, m, g, cont);
        }

        addMarker(cn);
    }

    static byte[] verifyAndWrite(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader vr = new ClassReader(out);
        vr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, 0);
        Set<String> seenF = new HashSet<>();
        for (FieldNode f : vcn.fields) {
            if (!seenF.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + vcn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> seenM = new HashSet<>();
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if (!seenM.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + vcn.name + "." + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        return out;
    }

    static void dispatch(String mode, ClassNode cn) {
        switch (mode) {
            case "platform" -> patchPlatform(cn);
            case "container" -> patchContainer(cn);
            case "ticket_mgr" -> patchTicketMgr(cn);
            case "physics" -> patchPhysics(cn);
            case "level_accel" -> patchLevelAccel(cn);
            case "storage" -> patchStorage(cn);
            case "holding_map" -> patchHoldingMap(cn);
            case "common_events" -> patchCommonEvents(cn);
            case "companion" -> patchCompanion(cn);
            case "aabb_sl" -> patchAabbLevelMixin(cn);
            case "aabb_cl" -> patchAabbLevelMixin(cn);
            case "se_stick" -> patchServerEntityStick(cn);
            case "se_ride" -> patchServerEntityRide(cn);
            case "se_tick_sl" -> patchServerEntitiesTickSl(cn);
            case "pesm" -> patchPesm(cn);
            case "boiler" -> patchBoiler(cn);
            case "can_fall" -> patchCanFall(cn);
            case "water_occ_c" -> patchWaterOccContainer(cn);
            case "water_occ_efi" -> patchWaterOccEfi(cn);
            case "water_occ_ent" -> patchWaterOccEnt(cn);
            case "water_occ_fluid" -> patchWaterOccFluid(cn);
            case "living_stick" -> patchLivingStick(cn);
            case "ent_coll" -> patchEntColl(cn);
            case "death_ent" -> patchDeathEnt(cn);
            case "player_list" -> patchPlayerList(cn);
            case "part_cl" -> patchPartCl(cn);
            case "part_p" -> patchPartP(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 0 || (args.length % 3) != 0) {
            throw new IllegalArgumentException("Expected triples: <mode> <in> <out> ...");
        }
        for (int i = 0; i < args.length; i += 3) {
            String mode = args[i];
            Path inPath = Path.of(args[i + 1]);
            Path outPath = Path.of(args[i + 2]);
            ClassReader cr = new ClassReader(Files.readAllBytes(inPath));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            dispatch(mode, cn);
            byte[] out = verifyAndWrite(cr, cn);
            Files.write(outPath, out);
            System.out.println("PATCHED " + mode + " " + cn.name + " (" + out.length + "B)");
        }
    }
}
"""


def resolve_jar(target: str) -> Path | None:
    p = Path(target)
    if p.is_file():
        return p
    if p.is_dir():
        cand = p / TARGET_JAR_NAME
        if cand.is_file():
            return cand
    return None


def check_jar(jar_path: Path) -> tuple[int, list[str]]:
    pending: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for _, cls in TARGETS:
            if cls not in names:
                pending.append(f"MISSING_CLASS: {cls}")
            elif MARKER not in zf.read(cls):
                pending.append(f"UNPATCHED: {cls}")
    return (0 if not pending else 1), pending


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    rc, pending = check_jar(jar_path)
    if rc == 0:
        print(f"ALREADY_APPLIED: {jar_path.name}")
        return 0
    if any(p.startswith("MISSING_CLASS:") for p in pending):
        print("\n".join(pending), file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="sable_perf_opt_") as td:
        tdir = Path(td)
        src = tdir / "PatchSablePerfOpt264.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], check=True)
        run_cp = f"{tdir}{os.pathsep}{asm_cp}"

        batch_args: list[str] = []
        pending_entries: list[tuple[str, str, Path]] = []
        with zipfile.ZipFile(jar_path, "r") as zin:
            for idx, (mode, cls) in enumerate(TARGETS):
                raw = zin.read(cls)
                if MARKER in raw:
                    continue
                in_c = tdir / f"in_{idx}_{mode}.class"
                out_c = tdir / f"out_{idx}_{mode}.class"
                in_c.write_bytes(raw)
                batch_args.extend([mode, str(in_c), str(out_c)])
                pending_entries.append((mode, cls, out_c))

        if batch_args:
            res = subprocess.run(
                [java, "-cp", run_cp, "PatchSablePerfOpt264", *batch_args],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if res.returncode != 0:
                print(res.stdout, file=sys.stderr)
                print(res.stderr, file=sys.stderr)
                return 2
            for line in res.stdout.splitlines():
                if line.strip():
                    print("  " + line.strip())
            for _, cls, out_c in pending_entries:
                replacements[cls] = out_c.read_bytes()

    if not replacements:
        print(f"ALREADY_APPLIED: {jar_path.name}")
        return 0

    fd, tmp_name = tempfile.mkstemp(dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".oalgo_tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        before = sha256_file(jar_path)
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", allowZip64=True) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if fn in seen or is_signature_entry(fn):
                    continue
                seen.add(fn)
                data = replacements.get(fn)
                if data is None:
                    data = zin.read(fn)
                fn_low = fn.lower()
                is_jij = (fn_low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and fn_low.endswith(".jar"))
                ctype = zipfile.ZIP_STORED if (info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                zi.compress_type = ctype
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b"" if ctype == zipfile.ZIP_STORED else info.extra
                zout.writestr(zi, data, compress_type=ctype)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    post_rc, post_pending = check_jar(jar_path)
    if post_rc != 0:
        print(f"POST-CHECK FAILED: {post_pending}", file=sys.stderr)
        return 2
    after = sha256_file(jar_path)
    print(f"PATCHED {jar_path.name} ({len(replacements)} classes) sha256 {before[:16]} -> {after[:16]}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", metavar="JAR_OR_DIR")
    grp.add_argument("--apply", metavar="JAR_OR_DIR")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args(argv)

    jar = resolve_jar(args.check or args.apply)
    if jar is None:
        print(f"ERROR: {TARGET_JAR_NAME} not found at {args.check or args.apply}", file=sys.stderr)
        return 2
    if args.check:
        rc, pending = check_jar(jar)
        if rc == 0:
            print(f"CHECK OK: {jar.name} ({len(TARGETS)}/{len(TARGETS)} classes)")
            return 0
        print(f"CHECK PENDING: {jar.name} ({len(pending)}/{len(TARGETS)})")
        for p in pending:
            print("  " + p)
        return 1
    return apply_jar(jar, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
