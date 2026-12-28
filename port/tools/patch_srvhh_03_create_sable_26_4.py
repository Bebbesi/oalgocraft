#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite + Sable
server tick, physics, allocation, memory-leak, and unloaded-chunk bugs (MC 26.4).

Confirmed bytecode fixes (2 JARs, 14 classes incl. 1 nested JiJ JAR):

1. `sable-neoforge-26.4-2.0.7.jar`:
   - `dev/ryanhcode/sable/api/sublevel/SubLevelContainer`:
     * `tick()`: skips `new ArrayList<>(this.allSubLevels)` allocation and
       `processSubLevelRemovals()` when `allSubLevels.isEmpty()` (eliminates
       82+ `ArrayList(0)` allocs/tick across 41 empty dims; observers still run).
     * `processSubLevelRemovals()`: returns immediately when
       `allSubLevels.isEmpty()` (eliminates `new ArrayList<>(0)` allocs on
       every physics substep as well as every container tick).
   - `dev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets`:
     * Adds `oalgo$isEmpty()Z` helper (`return this.owners.isEmpty()`).
     * `expire(TicketStorage, long)`: returns immediately when `owners.isEmpty()`,
       avoiding fastutil entry-set iterator allocation every tick per empty dim.
   - `dev/ryanhcode/sable/sublevel/system/ticket/PhysicsChunkTicketManager`:
     * `update(...)`: returns immediately when `physicsChunks.isEmpty()`,
       `forcedInhabitedChunks.oalgo$isEmpty()`, `container.getAllSubLevels().isEmpty()`,
       and `physicsSystem.getArbitraryObjects()` is empty. Eliminates 4 allocs/tick/dim
       (`LongOpenHashSet`, 2x `BoundingBox3d`, `Vector3d`), `DimensionPhysicsData.of`,
       and `collectForceLoadedSubLevels()` across every idle dimension.
   - `dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem`:
     * `tickPipelinePhysics(ServerSubLevelContainer)`: returns immediately when
       `container.getAllSubLevels().isEmpty()`, `arbitraryObjects.isEmpty()`, and
       `queuedWakeUps.isEmpty()`. Eliminates 41 empty-dim `Rapier3D.tick`/`step` JNI
       calls, `prePhysicsTick`/`postPhysicsTick` event dispatches, and substep
       `processSubLevelRemovals()` loops every server tick.
     * `tickPunchCooldowns()`: returns immediately when `punchCooldowns.isEmpty()`.
     * `handleBlockChange(...)`: returns immediately after plot lookup when
       `plot == null && arbitraryObjects.isEmpty() && allSubLevels.isEmpty()`,
       skipping `new BlockPos`, `Direction.values()`, 6x `relative`, 6x `getBlockState`,
       and 7x `Rapier3D.changeBlock` JNI calls on every block change in empty dims.
   - `dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem`:
     * `tick(SubLevelContainer)`: returns immediately when `additionQueue.isEmpty()`
       and `container.getAllSubLevels().isEmpty()`.
   - `dev/ryanhcode/sable/mixin/entity/server_entities_tick/ServerChunkCacheMixin`:
     * `sable$tickPlotChunks(...)`: guards `container.inBounds(x, z)` before
       calling `ChunkPos.unpack(long)`, eliminating `new ChunkPos` allocation on
       every normal chunk entity-ticking check.
   - `dev/ryanhcode/sable/mixin/entity/server_entities_tick/ServerLevelMixin`:
     * `sable$wrapEntityTickingRange(...)`: guards `container.inBounds(x, z)` before
       calling `ChunkPos.unpack(long)`, skipping `new ChunkPos` allocation and
       `getChunkHolder` map lookup on normal chunks.
   - `dev/ryanhcode/sable/mixin/plot/ServerLevelMixin`:
     * `sable$shouldTickBlocksAt(ZJ)Z`: replaces `ChunkPos.unpack(pos)` +
       `getPlot(ChunkPos)` with zero-allocation `getPlot(ChunkPos.getX(pos), ChunkPos.getZ(pos))`.
   - Nested JiJ `META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar`:
     * `dev/ryanhcode/sable/physics/impl/rapier/RapierPhysicsPipeline`:
       `processCollisionEffects()`: returns immediately when
       `activeSubLevels.isEmpty() && recentCollisions.isEmpty()`, eliminating
       6x `new Vector3d`, 2x `new MutableBlockPos`, lambda alloc, and JNI
       `Rapier3D.clearCollisions` every tick per idle dimension.
     * Rewritten preserving `ZIP_STORED` and exact inner CRC/size integrity.

2. `Create-Suite-26.4.jar`:
   - `dev/simulated_team/simulated/content/entities/launched_plunger/LaunchedPlungerServerHandler`:
     * `physicsTickAllPlungers(...)`: returns immediately when `plungers.isEmpty()`
       before allocating `new ArrayList<>(plungers)`.
   - `dev/simulated_team/simulated/content/navigation_targets/lodestone_compass_compatability/LodestoneTrackingMap`:
     * `tick()`: returns immediately when `lodestoneInformationSet.isEmpty()`,
       skipping `SubLevelTrackingPointSavedData.getOrLoad(level)` and iterator
       allocations every tick on all 42 dims.
   - `dev/eriksonn/aeronautics/content/blocks/hot_air/balloon/map/BalloonMap`:
     * `tick()`: returns immediately after `initialized` check when
       `balloons.isEmpty()`, skipping `forEach` lambda and two iterator loops
       every tick on all 42 dims.
   - `com/george_vi/electroenergetics/content/fuse/BlownFuseTracker`:
     * `<clinit>`: replaces strong `HashMap<Player, ...>` with
       `Collections.synchronizedMap(new WeakHashMap<>())` so disconnected/respawned
       `ServerPlayer` objects (and their `ServerLevel`s) are not retained for 30s.
     * `tick()`: synchronizes iteration on `FUSES` monitor via `try/finally`.
   - `com/jesz/createdieselgenerators/events/GameEvents`:
     * `onExplosion(ExplosionEvent$Detonate)`: guards `level.isLoaded(pos)` before
       `level.getFluidState(pos)` so explosions near unloaded chunk borders cannot
       synchronously force-load chunks.

Usage:
  py -B port/tools/patch_srvhh_03_create_sable_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_srvhh_03_create_sable_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

SABLE_RAPIER_JIJ = "META-INF/jarjar/dev.ryanhcode.sable.sable-sable_rapier-26.4-2.0.7.jar"

# jar_name -> list of (mode, jij_entry_or_empty, class_entry)
JAR_SPEC: dict[str, list[tuple[str, str, str]]] = {
    "sable-neoforge-26.4-2.0.7.jar": [
        ("sable_container", "", "dev/ryanhcode/sable/api/sublevel/SubLevelContainer.class"),
        ("sable_forced_tickets", "", "dev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets.class"),
        ("sable_ticket_mgr", "", "dev/ryanhcode/sable/sublevel/system/ticket/PhysicsChunkTicketManager.class"),
        ("sable_phys_sys", "", "dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem.class"),
        ("sable_trk_sys", "", "dev/ryanhcode/sable/sublevel/system/SubLevelTrackingSystem.class"),
        ("sable_ent_scc", "", "dev/ryanhcode/sable/mixin/entity/server_entities_tick/ServerChunkCacheMixin.class"),
        ("sable_ent_sl", "", "dev/ryanhcode/sable/mixin/entity/server_entities_tick/ServerLevelMixin.class"),
        ("sable_plot_sl", "", "dev/ryanhcode/sable/mixin/plot/ServerLevelMixin.class"),
        ("sable_rapier_pipe", SABLE_RAPIER_JIJ, "dev/ryanhcode/sable/physics/impl/rapier/RapierPhysicsPipeline.class"),
    ],
    "Create-Suite-26.4.jar": [
        ("sim_plunger", "", "dev/simulated_team/simulated/content/entities/launched_plunger/LaunchedPlungerServerHandler.class"),
        ("sim_lodestone", "", "dev/simulated_team/simulated/content/navigation_targets/lodestone_compass_compatability/LodestoneTrackingMap.class"),
        ("aero_balloon", "", "dev/eriksonn/aeronautics/content/blocks/hot_air/balloon/map/BalloonMap.class"),
        ("cee_fuse", "", "com/george_vi/electroenergetics/content/fuse/BlownFuseTracker.class"),
        ("cdg_events", "", "com/jesz/createdieselgenerators/events/GameEvents.class"),
    ],
}

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSrvhh03CreateSable {

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldAccess(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi
                    && fi.owner.equals(owner)
                    && fi.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    static AbstractInsnNode firstReal(AbstractInsnNode start) {
        AbstractInsnNode n = start;
        while (n != null && (n instanceof LabelNode || n.getOpcode() < 0)) {
            n = n.getNext();
        }
        return n;
    }

    // ------------------------------------------------------------------
    // 1. SubLevelContainer: skip new ArrayList<>(allSubLevels) when empty
    // ------------------------------------------------------------------
    static boolean patchSableContainer(ClassNode cn) {
        boolean changed = false;

        // tick()V: if (allSubLevels.isEmpty()) { observers.forEach(...); return; }
        // Even simpler and exact: jump straight to the `this.observers` load when allSubLevels.isEmpty()!
        MethodNode tick = requireMethod(cn, "tick", "()V");
        if (!hasMethodCall(tick, "java/util/List", "isEmpty", "()Z")) {
            AbstractInsnNode target = null;
            for (AbstractInsnNode insn : tick.instructions) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals(cn.name)
                        && fi.name.equals("observers")) {
                    // The `aload 0` right before `getfield observers`
                    AbstractInsnNode prev = insn.getPrevious();
                    while (prev != null && prev.getOpcode() < 0) {
                        prev = prev.getPrevious();
                    }
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        target = prev;
                        break;
                    }
                }
            }
            if (target == null) {
                throw new IllegalStateException("Could not find observers.forEach in SubLevelContainer.tick()");
            }
            LabelNode skipLabel = new LabelNode();
            tick.instructions.insertBefore(target, skipLabel);
            tick.instructions.insert(skipLabel, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "allSubLevels", "Ljava/util/List;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));
            tick.instructions.insertBefore(tick.instructions.getFirst(), guard);
            changed = true;
        }

        // processSubLevelRemovals()V: if (allSubLevels.isEmpty()) return;
        MethodNode rem = requireMethod(cn, "processSubLevelRemovals", "()V");
        if (!hasMethodCall(rem, "java/util/List", "isEmpty", "()Z")) {
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "allSubLevels", "Ljava/util/List;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            rem.instructions.insertBefore(rem.instructions.getFirst(), guard);
            changed = true;
        }

        return changed;
    }

    // ------------------------------------------------------------------
    // 2. ForcedSubLevelChunkTickets: add oalgo$isEmpty() + guard expire()
    // ------------------------------------------------------------------
    static boolean patchForcedTickets(ClassNode cn) {
        boolean changed = false;
        String ownersOwner = "it/unimi/dsi/fastutil/longs/Long2ObjectMap";

        if (findMethod(cn, "oalgo$isEmpty", "()Z") == null) {
            MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isEmpty", "()Z", null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "owners",
                    "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ownersOwner, "isEmpty", "()Z", true));
            mn.instructions.add(new InsnNode(Opcodes.IRETURN));
            mn.maxStack = 1;
            mn.maxLocals = 1;
            cn.methods.add(mn);
            changed = true;
        }

        MethodNode expire = requireMethod(cn, "expire", "(Lnet/minecraft/world/level/TicketStorage;J)V");
        if (!hasMethodCall(expire, ownersOwner, "isEmpty", "()Z")) {
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "owners",
                    "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ownersOwner, "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            expire.instructions.insertBefore(expire.instructions.getFirst(), guard);
            changed = true;
        }
        return changed;
    }

    // ------------------------------------------------------------------
    // 3. PhysicsChunkTicketManager.update: skip idle dim allocations
    // ------------------------------------------------------------------
    static boolean patchTicketMgr(ClassNode cn) {
        MethodNode update = requireMethod(cn, "update",
                "(Lnet/minecraft/server/level/ServerLevel;"
                        + "Ldev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer;"
                        + "Ldev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem;"
                        + "Ldev/ryanhcode/sable/api/physics/PhysicsPipeline;D)V");
        if (hasMethodCall(update,
                "dev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets",
                "oalgo$isEmpty", "()Z")) {
            return false;
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        // if (this.physicsChunks.isEmpty()
        //     && this.forcedInhabitedChunks.oalgo$isEmpty()
        //     && container.getAllSubLevels().isEmpty()
        //     && ((Collection<?>) physicsSystem.getArbitraryObjects()).isEmpty()) return;
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "physicsChunks", "Ljava/util/Map;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "forcedInhabitedChunks",
                "Ldev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/sublevel/system/ticket/ForcedSubLevelChunkTickets",
                "oalgo$isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer",
                "getAllSubLevels", "()Ljava/util/List;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem",
                "getArbitraryObjects", "()Ljava/lang/Iterable;", false));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        update.instructions.insertBefore(update.instructions.getFirst(), guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 4. SubLevelPhysicsSystem: empty-dim fast paths
    // ------------------------------------------------------------------
    static boolean patchPhysSys(ClassNode cn) {
        boolean changed = false;

        // tickPipelinePhysics(ServerSubLevelContainer)V
        MethodNode tpp = requireMethod(cn, "tickPipelinePhysics",
                "(Ldev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer;)V");
        if (!hasMethodCall(tpp, "java/util/List", "isEmpty", "()Z")) {
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer",
                    "getAllSubLevels", "()Ljava/util/List;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "arbitraryObjects", "Ljava/util/Collection;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "queuedWakeUps", "Ljava/util/Collection;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            tpp.instructions.insertBefore(tpp.instructions.getFirst(), guard);
            changed = true;
        }

        // tickPunchCooldowns()V
        MethodNode tpc = requireMethod(cn, "tickPunchCooldowns", "()V");
        if (!hasMethodCall(tpc, "it/unimi/dsi/fastutil/objects/Object2IntMap", "isEmpty", "()Z")) {
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "punchCooldowns",
                    "Lit/unimi/dsi/fastutil/objects/Object2IntMap;"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "it/unimi/dsi/fastutil/objects/Object2IntMap", "isEmpty", "()Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            tpc.instructions.insertBefore(tpc.instructions.getFirst(), guard);
            changed = true;
        }

        // handleBlockChange(...): skip pipeline.handleBlockChange + wakeUpObjectsAt when
        // plot == null && arbitraryObjects.isEmpty() && allSubLevels.isEmpty().
        // Notice: original bytecode stores `LevelPlot` in local 9 (after `getPlot`),
        // and calls `addSectionIfNotTracked` if plot != null. Right after that `ifnull` target
        // (i.e. right before `iload_1` / `SectionPos.x()`), insert the empty-dim return!
        MethodNode hbc = requireMethod(cn, "handleBlockChange",
                "(Lnet/minecraft/core/SectionPos;"
                        + "Lnet/minecraft/world/level/chunk/LevelChunkSection;"
                        + "IIILnet/minecraft/world/level/block/state/BlockState;"
                        + "Lnet/minecraft/world/level/block/state/BlockState;)V");
        if (findMethod(cn, "oalgo$canSkipBlockChange",
                "(Ldev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem;"
                        + "Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;)Z") == null) {
            AbstractInsnNode insertAfter = null;
            for (AbstractInsnNode insn : hbc.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && mi.name.equals("addSectionIfNotTracked")) {
                    insertAfter = insn;
                    break;
                }
            }
            if (insertAfter == null) {
                throw new IllegalStateException("Could not find addSectionIfNotTracked in handleBlockChange");
            }
            // Jump target of the existing `ifnull` right after `addSectionIfNotTracked`
            AbstractInsnNode afterCall = insertAfter.getNext();
            while (afterCall != null && !(afterCall instanceof LabelNode)) {
                afterCall = afterCall.getNext();
            }
            if (afterCall == null) {
                throw new IllegalStateException("Could not find label after addSectionIfNotTracked");
            }
            // Advance past any FrameNode attached to that label
            AbstractInsnNode anchor = afterCall.getNext();
            while (anchor != null && anchor.getOpcode() < 0) {
                anchor = anchor.getNext();
            }
            if (anchor == null) {
                throw new IllegalStateException("Could not find instruction after label in handleBlockChange");
            }
            // We need to verify `plot == null` (local 9) && `arbitraryObjects.isEmpty()`
            // && `SubLevelContainer.getContainer(this.level).getAllSubLevels().isEmpty()`.
            // Use COMPUTE_FRAMES for this class only via a dedicated flag, OR insert a clean frame!
            // Actually, we can rely on COMPUTE_FRAMES? Let's check — `patchClass` uses COMPUTE_FRAMES
            // with safe commonSuperClass fallback ONLY when needed, OR let's emit exact frame!
            // Here we know exact locals: let's insert a call to a tiny private static helper method
            // `oalgo$canSkipBlockChange(SubLevelPhysicsSystem, LevelPlot)Z` so we only emit F_SAME?
            // No, the frame at `anchor` already has locals 0..9. Inserting `aload 0; aload 9; invokestatic; ifeq cont; return; cont:`
            // needs the SAME frame at `cont` as at `anchor`! Copying the FrameNode right before `anchor` gives exact verification!
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$canSkipBlockChange",
                    "(Ldev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem;"
                            + "Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;)Z",
                    null, null);
            LabelNode retFalse = new LabelNode();
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, retFalse));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name,
                    "arbitraryObjects", "Ljava/util/Collection;"));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "java/util/Collection", "isEmpty", "()Z", true));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name,
                    "level", "Lnet/minecraft/server/level/ServerLevel;"));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "dev/ryanhcode/sable/api/sublevel/SubLevelContainer",
                    "getContainer",
                    "(Lnet/minecraft/server/level/ServerLevel;)Ldev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer;",
                    false));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer",
                    "getAllSubLevels", "()Ljava/util/List;", false));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "java/util/List", "isEmpty", "()Z", true));
            helper.instructions.add(new InsnNode(Opcodes.IRETURN));
            helper.instructions.add(retFalse);
            helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
            helper.instructions.add(new InsnNode(Opcodes.IRETURN));
            helper.maxStack = 2;
            helper.maxLocals = 2;
            cn.methods.add(helper);

            // Grab the FrameNode right after `afterCall` if present
            FrameNode existingFrame = null;
            for (AbstractInsnNode p = afterCall.getNext(); p != null && p != anchor; p = p.getNext()) {
                if (p instanceof FrameNode fn) {
                    existingFrame = fn;
                }
            }
            LabelNode cont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$canSkipBlockChange", helper.desc, false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(cont);
            if (existingFrame != null) {
                guard.add(new FrameNode(existingFrame.type,
                        existingFrame.local == null ? 0 : existingFrame.local.size(),
                        existingFrame.local == null ? null : existingFrame.local.toArray(),
                        existingFrame.stack == null ? 0 : existingFrame.stack.size(),
                        existingFrame.stack == null ? null : existingFrame.stack.toArray()));
            }
            hbc.instructions.insertBefore(anchor, guard);
            changed = true;
        }
        return changed;
    }

    // ------------------------------------------------------------------
    // 5. SubLevelTrackingSystem.tick: skip empty additionQueue + empty sublevels
    // ------------------------------------------------------------------
    static boolean patchTrkSys(ClassNode cn) {
        MethodNode tick = requireMethod(cn, "tick",
                "(Ldev/ryanhcode/sable/api/sublevel/SubLevelContainer;)V");
        if (hasMethodCall(tick, "java/util/List", "isEmpty", "()Z")) {
            return false;
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "additionQueue", "Ljava/util/List;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/api/sublevel/SubLevelContainer",
                "getAllSubLevels", "()Ljava/util/List;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        tick.instructions.insertBefore(tick.instructions.getFirst(), guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 6. entity.server_entities_tick.ServerChunkCacheMixin: inBounds before ChunkPos.unpack
    // ------------------------------------------------------------------
    static boolean patchEntScc(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$tickPlotChunks",
                "(JLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (hasMethodCall(mn, "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer", "inBounds", "(II)Z")) {
            return false;
        }
        // Find `aload 4; lload_1; invokestatic ChunkPos.unpack`
        AbstractInsnNode unpackTarget = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/ChunkPos")
                    && mi.name.equals("unpack")
                    && mi.desc.equals("(J)Lnet/minecraft/world/level/ChunkPos;")) {
                AbstractInsnNode p1 = mi.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                if (p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4) {
                    unpackTarget = p2;
                    break;
                }
            }
        }
        if (unpackTarget == null) {
            throw new IllegalStateException("Could not find ChunkPos.unpack in sable$tickPlotChunks");
        }
        // Find the trailing RETURN label
        LabelNode retLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new VarInsnNode(Opcodes.LLOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getX", "(J)I", false));
        guard.add(new VarInsnNode(Opcodes.LLOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getZ", "(J)I", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer", "inBounds", "(II)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, retLabel));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(retLabel);
        guard.add(new FrameNode(Opcodes.F_APPEND, 1,
                new Object[]{"dev/ryanhcode/sable/api/sublevel/ServerSubLevelContainer"}, 0, null));
        mn.instructions.insertBefore(unpackTarget, guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 7. entity.server_entities_tick.ServerLevelMixin: inBounds before ChunkPos.unpack
    // ------------------------------------------------------------------
    static boolean patchEntSl(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$wrapEntityTickingRange",
                "(Lnet/minecraft/server/level/DistanceManager;J"
                        + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z");
        if (hasMethodCall(mn, "dev/ryanhcode/sable/api/sublevel/SubLevelContainer", "inBounds", "(II)Z")) {
            return false;
        }
        // Find `aload 6` right before `aload 5; invokevirtual getChunkHolder`
        // and the `aload 4` target for `original.call(...)`
        AbstractInsnNode getHolderStart = null;
        AbstractInsnNode callOriginalStart = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("dev/ryanhcode/sable/api/sublevel/SubLevelContainer")
                    && mi.name.equals("getChunkHolder")) {
                AbstractInsnNode p1 = insn.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                if (p2 instanceof VarInsnNode v && v.var == 6) {
                    getHolderStart = p2;
                }
            }
            if (callOriginalStart == null && insn instanceof MethodInsnNode mi
                    && mi.owner.equals("com/llamalad7/mixinextras/injector/wrapoperation/Operation")
                    && mi.name.equals("call")) {
                // Walk back to `aload 4` right after the `ifnull` label
                for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                    if (p instanceof LabelNode ln) {
                        callOriginalStart = ln;
                        break;
                    }
                }
            }
        }
        if (getHolderStart == null || callOriginalStart == null) {
            throw new IllegalStateException("Could not locate anchors in sable$wrapEntityTickingRange");
        }
        // Replace `ChunkPos.unpack(pos)` block at start with inBounds check BEFORE unpack!
        // Look for `lload_2; invokestatic ChunkPos.unpack`
        AbstractInsnNode unpackStart = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/ChunkPos")
                    && mi.name.equals("unpack")) {
                unpackStart = insn.getPrevious();
                break;
            }
        }
        if (unpackStart == null) {
            throw new IllegalStateException("Could not locate ChunkPos.unpack in sable$wrapEntityTickingRange");
        }
        // Move `ChunkPos.unpack` right before `getHolderStart`, and guard `if (!inBounds(x, z)) return original.call(...)`!
        AbstractInsnNode unpackCall = unpackStart.getNext();
        AbstractInsnNode astore5 = unpackCall.getNext();
        // Better: compute frames cleanly via a tiny static guard helper AND move unpack after inBounds!
        // Actually: remove [unpackStart, unpackCall, astore5], insert inBounds check right before `getHolderStart`
        // (calling a static helper avoids worrying about local 5 uninitialized at callOriginalStart!), then recreate unpack right before getHolderStart.
        mn.instructions.remove(unpackStart);
        mn.instructions.remove(unpackCall);
        mn.instructions.remove(astore5);

        // Insert right before `getHolderStart`:
        // if (container != null && !container.inBounds(ChunkPos.getX(pos), ChunkPos.getZ(pos)))
        //     goto callOriginalStart;
        // ChunkPos cp = ChunkPos.unpack(pos);
        // (wait: at callOriginalStart, local 5 may be in existing FrameNode, so we can just put `aconst_null; astore 5` at entry or use COMPUTE_FRAMES!)
        // Easiest: emit `aconst_null; astore 5` where unpack was! That's 2 bytes, zero allocation!
        InsnList initNull = new InsnList();
        initNull.add(new InsnNode(Opcodes.ACONST_NULL));
        initNull.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.insertBefore(mn.instructions.getFirst(), initNull);

        LabelNode inBoundsLbl = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, inBoundsLbl));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 6));
        guard.add(new VarInsnNode(Opcodes.LLOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getX", "(J)I", false));
        guard.add(new VarInsnNode(Opcodes.LLOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getZ", "(J)I", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "dev/ryanhcode/sable/api/sublevel/SubLevelContainer", "inBounds", "(II)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, (LabelNode) callOriginalStart));
        guard.add(inBoundsLbl);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new VarInsnNode(Opcodes.LLOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos",
                "unpack", "(J)Lnet/minecraft/world/level/ChunkPos;", false));
        guard.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.insertBefore(getHolderStart, guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 8. plot.ServerLevelMixin: zero-alloc getPlot(x, z)
    // ------------------------------------------------------------------
    static boolean patchPlotSl(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "sable$shouldTickBlocksAt", "(ZJ)Z");
        if (hasMethodCall(mn, "dev/ryanhcode/sable/api/sublevel/SubLevelContainer", "getPlot",
                "(II)Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;")) {
            return false;
        }
        AbstractInsnNode unpack = null;
        AbstractInsnNode getPlot = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/ChunkPos")
                    && mi.name.equals("unpack")
                    && mi.desc.equals("(J)Lnet/minecraft/world/level/ChunkPos;")) {
                unpack = mi;
            } else if (unpack != null && insn instanceof MethodInsnNode mi
                    && mi.owner.equals("dev/ryanhcode/sable/api/sublevel/SubLevelContainer")
                    && mi.name.equals("getPlot")
                    && mi.desc.equals("(Lnet/minecraft/world/level/ChunkPos;)Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;")) {
                getPlot = mi;
                break;
            }
        }
        if (unpack == null || getPlot == null) {
            throw new IllegalStateException("Could not find ChunkPos.unpack + getPlot in sable$shouldTickBlocksAt");
        }
        InsnList repl = new InsnList();
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getX", "(J)I", false));
        repl.add(new VarInsnNode(Opcodes.LLOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos", "getZ", "(J)I", false));
        mn.instructions.insertBefore(unpack, repl);
        mn.instructions.remove(unpack);
        MethodInsnNode gp = (MethodInsnNode) getPlot;
        gp.desc = "(II)Ldev/ryanhcode/sable/sublevel/plot/LevelPlot;";
        return true;
    }

    // ------------------------------------------------------------------
    // 9. RapierPhysicsPipeline (JiJ): skip processCollisionEffects when idle
    // ------------------------------------------------------------------
    static boolean patchRapierPipe(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "processCollisionEffects", "()V");
        if (hasMethodCall(mn, "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "isEmpty", "()Z")) {
            return false;
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "activeSubLevels",
                "Lit/unimi/dsi/fastutil/ints/Int2ObjectMap;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/ints/Int2ObjectMap", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "recentCollisions",
                "Lit/unimi/dsi/fastutil/longs/Long2LongOpenHashMap;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "it/unimi/dsi/fastutil/longs/Long2LongOpenHashMap", "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));

        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(mn.instructions.getFirst(), guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 10. LaunchedPlungerServerHandler: skip new ArrayList<>(0) when empty
    // ------------------------------------------------------------------
    static boolean patchSimPlunger(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "physicsTickAllPlungers",
                "(Ldev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem;D)V");
        if (hasMethodCall(mn, "java/util/Collection", "isEmpty", "()Z")) {
            return false;
        }
        // After `astore 4` (local 4 = plungers Collection), insert `aload 4; isEmpty; ifeq cont; return; cont:`
        AbstractInsnNode newList = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && ti.desc.equals("java/util/ArrayList")) {
                newList = ti;
                break;
            }
        }
        if (newList == null) {
            throw new IllegalStateException("Could not find new ArrayList in physicsTickAllPlungers");
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{
                    "dev/ryanhcode/sable/sublevel/system/SubLevelPhysicsSystem",
                    Opcodes.DOUBLE,
                    "net/minecraft/server/level/ServerLevel",
                    "java/util/Collection"
                }, 0, new Object[0]));
        mn.instructions.insertBefore(newList, guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 11. LodestoneTrackingMap.tick: return early when empty
    // ------------------------------------------------------------------
    static boolean patchSimLodestone(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "tick", "()V");
        if (hasMethodCall(mn, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "isEmpty", "()Z")) {
            return false;
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name,
                "lodestoneInformationSet", "Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(mn.instructions.getFirst(), guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 12. BalloonMap.tick: return early after init when balloons.isEmpty()
    // ------------------------------------------------------------------
    static boolean patchAeroBalloon(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "tick", "()V");
        // Check if guard already precedes the `forEach` call
        int isEmptyCount = 0;
        AbstractInsnNode firstGetBalloonsBeforeForEach = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("it/unimi/dsi/fastutil/objects/ObjectSet")
                    && mi.name.equals("isEmpty")) {
                isEmptyCount++;
            }
            if (firstGetBalloonsBeforeForEach == null
                    && insn instanceof MethodInsnNode mi
                    && mi.owner.equals("it/unimi/dsi/fastutil/objects/ObjectSet")
                    && mi.name.equals("forEach")) {
                // Walk back to `aload 0; getfield balloons`
                AbstractInsnNode p = insn.getPrevious();
                while (p != null) {
                    if (p instanceof FieldInsnNode fi
                            && fi.name.equals("balloons")
                            && fi.getPrevious() instanceof VarInsnNode vi
                            && vi.var == 0) {
                        firstGetBalloonsBeforeForEach = vi;
                        break;
                    }
                    p = p.getPrevious();
                }
            }
        }
        if (isEmptyCount >= 2) {
            return false;
        }
        if (firstGetBalloonsBeforeForEach == null) {
            throw new IllegalStateException("Could not locate balloons.forEach in BalloonMap.tick()");
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name,
                "balloons", "Lit/unimi/dsi/fastutil/objects/ObjectSet;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "it/unimi/dsi/fastutil/objects/ObjectSet", "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(firstGetBalloonsBeforeForEach, guard);
        return true;
    }

    // ------------------------------------------------------------------
    // 13. BlownFuseTracker: synchronized WeakHashMap<Player, ...> + sync tick()
    // ------------------------------------------------------------------
    static boolean patchCeeFuse(ClassNode cn) {
        boolean changed = false;

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        if (!hasMethodCall(clinit, "java/util/Collections", "synchronizedMap",
                "(Ljava/util/Map;)Ljava/util/Map;")) {
            for (AbstractInsnNode insn : clinit.instructions) {
                if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                        && ti.desc.equals("java/util/HashMap")) {
                    ti.desc = "java/util/WeakHashMap";
                } else if (insn instanceof MethodInsnNode mi
                        && mi.owner.equals("java/util/HashMap")
                        && mi.name.equals("<init>")) {
                    mi.owner = "java/util/WeakHashMap";
                } else if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.PUTSTATIC
                        && fi.name.equals("FUSES")) {
                    clinit.instructions.insertBefore(fi,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections",
                                    "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                    changed = true;
                    break;
                }
            }
            if (!changed) {
                throw new IllegalStateException("Could not patch BlownFuseTracker.<clinit>");
            }
        }

        // Synchronize tick() on FUSES monitor (required for iterating Collections.synchronizedMap values())
        MethodNode tick = requireMethod(cn, "tick", "()V");
        boolean hasMonitor = false;
        for (AbstractInsnNode insn : tick.instructions) {
            if (insn.getOpcode() == Opcodes.MONITORENTER) {
                hasMonitor = true;
                break;
            }
        }
        if (!hasMonitor) {
            // Find the single RETURN at the end of tick()
            InsnNode retInsn = null;
            for (AbstractInsnNode insn : tick.instructions) {
                if (insn.getOpcode() == Opcodes.RETURN) {
                    retInsn = (InsnNode) insn;
                }
            }
            if (retInsn == null) {
                throw new IllegalStateException("No RETURN in BlownFuseTracker.tick()");
            }
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchStart = new LabelNode();
            LabelNode normalEnd = new LabelNode();

            InsnList enter = new InsnList();
            enter.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FUSES", "Ljava/util/Map;"));
            enter.add(new InsnNode(Opcodes.DUP));
            enter.add(new VarInsnNode(Opcodes.ASTORE, 4));
            enter.add(new InsnNode(Opcodes.MONITORENTER));
            enter.add(tryStart);
            tick.instructions.insertBefore(tick.instructions.getFirst(), enter);

            InsnList exit = new InsnList();
            exit.add(new VarInsnNode(Opcodes.ALOAD, 4));
            exit.add(new InsnNode(Opcodes.MONITOREXIT));
            exit.add(tryEnd);
            exit.add(new JumpInsnNode(Opcodes.GOTO, normalEnd));
            exit.add(catchStart);
            exit.add(new VarInsnNode(Opcodes.ALOAD, 4));
            exit.add(new InsnNode(Opcodes.MONITOREXIT));
            exit.add(new InsnNode(Opcodes.ATHROW));
            exit.add(normalEnd);
            tick.instructions.insertBefore(retInsn, exit);

            tick.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, null));
            changed = true;
        }
        return changed;
    }

    // ------------------------------------------------------------------
    // 14. CDG GameEvents.onExplosion: guard level.isLoaded(pos) before getFluidState
    // ------------------------------------------------------------------
    static boolean patchCdgEvents(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "onExplosion",
                "(Lnet/neoforged/neoforge/event/level/ExplosionEvent$Detonate;)V");
        if (hasMethodCall(mn, "net/minecraft/world/level/Level", "isLoaded",
                "(Lnet/minecraft/core/BlockPos;)Z")) {
            return false;
        }
        // Find `aload_1; aload 5; invokevirtual Level.getFluidState(BlockPos)FluidState`
        AbstractInsnNode target = null;
        JumpInsnNode skipJump = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                if (ji.getPrevious() instanceof MethodInsnNode mi
                        && mi.name.equals("isInWorldBounds")) {
                    // Find matching else label (the `iinc 4, 1` jump)
                    AbstractInsnNode n = ji.getNext();
                    if (n instanceof JumpInsnNode gotoSkip && gotoSkip.getOpcode() == Opcodes.GOTO) {
                        skipJump = gotoSkip;
                    }
                }
            }
            if (insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getFluidState")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;")) {
                AbstractInsnNode p1 = mi.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                if (p2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    target = p2;
                    break;
                }
            }
        }
        if (target == null || skipJump == null) {
            throw new IllegalStateException("Could not locate getFluidState/skipLabel in CDG onExplosion");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, skipJump.label));
        mn.instructions.insertBefore(target, guard);
        return true;
    }

    static boolean usesComputeFrames(String mode) {
        return mode.equals("sable_ent_sl")
                || mode.equals("cee_fuse")
                || mode.equals("cdg_events")
                || mode.equals("sable_phys_sys")
                || mode.equals("sable_ent_scc")
                || mode.equals("sim_plunger");
    }

    static void verifyClass(byte[] bytecode, String mode) {
        ClassNode vn = new ClassNode();
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(vn, false), 0);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(vn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + mode + " " + vn.name + "." + mn.name + mn.desc, e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn, String mode) {
        int flags = usesComputeFrames(mode) ? ClassWriter.COMPUTE_FRAMES : ClassWriter.COMPUTE_MAXS;
        ClassWriter cw = new ClassWriter(flags) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                if (type1.equals(type2)) return type1;
                if (type1.equals("java/lang/Object") || type2.equals("java/lang/Object")) return "java/lang/Object";
                try {
                    return super.getCommonSuperClass(type1, type2);
                } catch (Throwable t) {
                    return "java/lang/Object";
                }
            }
        };
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, mode);
        return out;
    }

    static boolean transform(String mode, ClassNode cn) {
        return switch (mode) {
            case "sable_container" -> patchSableContainer(cn);
            case "sable_forced_tickets" -> patchForcedTickets(cn);
            case "sable_ticket_mgr" -> patchTicketMgr(cn);
            case "sable_phys_sys" -> patchPhysSys(cn);
            case "sable_trk_sys" -> patchTrkSys(cn);
            case "sable_ent_scc" -> patchEntScc(cn);
            case "sable_ent_sl" -> patchEntSl(cn);
            case "sable_plot_sl" -> patchPlotSl(cn);
            case "sable_rapier_pipe" -> patchRapierPipe(cn);
            case "sim_plunger" -> patchSimPlunger(cn);
            case "sim_lodestone" -> patchSimLodestone(cn);
            case "aero_balloon" -> patchAeroBalloon(cn);
            case "cee_fuse" -> patchCeeFuse(cn);
            case "cdg_events" -> patchCdgEvents(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
    }

    public static void main(String[] args) throws Exception {
        for (int i = 0; i < args.length; i += 3) {
            String mode = args[i];
            Path inPath = Path.of(args[i + 1]);
            Path outPath = Path.of(args[i + 2]);
            byte[] inBytes = Files.readAllBytes(inPath);
            ClassReader cr = new ClassReader(inBytes);
            ClassNode cn = new ClassNode();
            cr.accept(cn, usesComputeFrames(mode) ? ClassReader.SKIP_FRAMES : 0);
            boolean changed = transform(mode, cn);
            if (changed) {
                byte[] outBytes = writeClass(cn, mode);
                Files.write(outPath, outBytes);
            }
            System.out.println(mode + "=" + (changed ? "1" : "0"));
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str, str]]]]:
    found: list[tuple[Path, list[tuple[str, str, str]]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_dir():
            for jar_name, specs in JAR_SPEC.items():
                jar = (p / jar_name).resolve()
                if jar.is_file() and jar not in seen:
                    seen.add(jar)
                    found.append((jar, specs))
        elif p.is_file() and p.name in JAR_SPEC:
            jar = p.resolve()
            if jar not in seen:
                seen.add(jar)
                found.append((jar, JAR_SPEC[p.name]))
    return found


def patch_inner_jar_bytes(raw_jar: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_jar), "r") as zin:
        seen: set[str] = set()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in nested jar: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
    out_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_INNER_ZIP: {bad}")
    return out_bytes


def rewrite_jar_drop_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Server Deep Hunt Slice 3: Create-Suite + Sable OW2 ASM 9.x patcher (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if patches are pending, 0 if up to date.")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically and verify.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9 jars.")
    parser.add_argument("targets", nargs="+", help="Mods directory or target JAR path(s).")
    args = parser.parse_args()

    targets = resolve_targets(args.targets)
    if not targets:
        print("No target jars found (" + ", ".join(JAR_SPEC.keys()) + ").", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    pending_total = 0
    with tempfile.TemporaryDirectory(prefix="patch_srvhh_03_create_sable_") as td:
        tmp = Path(td)
        java_file = tmp / "PatchSrvhh03CreateSable.java"
        java_file.write_text(JAVA_SRC, encoding="utf-8")
        compile_res = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tmp), str(java_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if compile_res.returncode != 0:
            print(compile_res.stdout + compile_res.stderr, file=sys.stderr)
            return 2

        full_cp = str(tmp) + os.pathsep + asm_cp

        for jar, class_specs in targets:
            cli_args: list[str] = []
            io_map: dict[str, tuple[str, str, Path, int]] = {}
            inner_cache: dict[str, bytes] = {}
            with zipfile.ZipFile(jar, "r") as zf:
                names = set(zf.namelist())
                for mode, jij_entry, cls_entry in class_specs:
                    if jij_entry:
                        if jij_entry not in names:
                            print(f"[{jar.name}] Missing nested jar {jij_entry}", file=sys.stderr)
                            return 2
                        if jij_entry not in inner_cache:
                            inner_cache[jij_entry] = zf.read(jij_entry)
                        with zipfile.ZipFile(io.BytesIO(inner_cache[jij_entry]), "r") as izf:
                            if cls_entry not in izf.namelist():
                                print(f"[{jar.name}!{jij_entry}] Missing {cls_entry}", file=sys.stderr)
                                return 2
                            raw = izf.read(cls_entry)
                    else:
                        if cls_entry not in names:
                            print(f"[{jar.name}] Missing {cls_entry}", file=sys.stderr)
                            return 2
                        raw = zf.read(cls_entry)
                    in_cls = tmp / f"{mode}.in.class"
                    out_cls = tmp / f"{mode}.out.class"
                    in_cls.write_bytes(raw)
                    if out_cls.exists():
                        out_cls.unlink()
                    cli_args.extend([mode, str(in_cls), str(out_cls)])
                    io_map[mode] = (jij_entry, cls_entry, out_cls, len(raw))

            res = subprocess.run(
                [java, "-cp", full_cp, "PatchSrvhh03CreateSable", *cli_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if res.returncode != 0:
                print(f"[{jar.name}] FAILED:\n{res.stdout}{res.stderr}", file=sys.stderr)
                return 2

            results: dict[str, bool] = {}
            for line in res.stdout.splitlines():
                line = line.strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    results[k] = v == "1"
            if len(results) != len(class_specs):
                print(f"[{jar.name}] Unexpected transformer output:\n{res.stdout}", file=sys.stderr)
                return 2

            changed_modes = [mode for mode, _, _ in class_specs if results.get(mode)]
            if args.check:
                if changed_modes:
                    pending_total += len(changed_modes)
                    print(f"[{jar.name}] PENDING ({len(changed_modes)}/{len(class_specs)}: {', '.join(changed_modes)})")
                else:
                    print(f"[{jar.name}] OK ({len(class_specs)}/{len(class_specs)})")
            else:
                if changed_modes:
                    outer_repl: dict[str, bytes] = {}
                    inner_repls: dict[str, dict[str, bytes]] = {}
                    details: list[str] = []
                    for mode in changed_modes:
                        jij_entry, cls_entry, out_cls, orig_len = io_map[mode]
                        patched = out_cls.read_bytes()
                        if jij_entry:
                            inner_repls.setdefault(jij_entry, {})[cls_entry] = patched
                        else:
                            outer_repl[cls_entry] = patched
                        details.append(f"{mode}:{orig_len}->{len(patched)}")
                    for jij_entry, repls in inner_repls.items():
                        outer_repl[jij_entry] = patch_inner_jar_bytes(inner_cache[jij_entry], repls)
                    rewrite_jar_drop_sigs(jar, outer_repl)
                    print(f"[{jar.name}] PATCHED ({len(changed_modes)}/{len(class_specs)}: {', '.join(details)})")
                else:
                    print(f"[{jar.name}] ALREADY_PATCHED ({len(class_specs)}/{len(class_specs)})")

    if args.check:
        return 1 if pending_total > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
