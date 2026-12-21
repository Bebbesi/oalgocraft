r"""Swarm Phase 3r Draconic Evolution core destroy & phantom-render ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check patcher fixing BOTH failure modes when a
Draconic Evolution core is destroyed in Creative mode:

1. `BrandonsCore-26.4-3.2.1.9999.jar` -> `com/brandon3055/brandonscore/client/BCClientEventHandler.class`
   - Root cause (phantom `Draconic Reactor Core` sphere staying rendered forever after Creative break):
     `RenderTileReactorCore` implements `BlockEntityRendererTransparent<TileReactorCore>` with
     `shouldRenderOffScreen() == true`, so `ClientLevel.onBlockEntityAdded` registers every placed
     `TileReactorCore` in `ClientLevel.globallyRenderedBlockEntities`. When destroyed,
     `LevelChunk.removeBlockEntity` calls `tile.setRemoved()` (`isRemoved() == true`) without
     removing it from `globallyRenderedBlockEntities` (relying on vanilla `LevelExtractor` to
     lazily prune `isRemoved()` entries). Under Sodium 0.9.4+mc26.4, `LevelExtractorMixin` cancels
     vanilla extraction and uses Sodium's own global BE lists, so `ClientLevel.globallyRenderedBlockEntities`
     is never pruned. `BCClientEventHandler.submitCustomGeometry` iterates
     `ClientLevel.getGloballyRenderedBlockEntities()` (and `SectionMesh.getRenderableBlockEntities()`)
     and calls `renderTransparent(...)`, which only checks `tile.hasLevel()` and
     `tile.getType().isValid(tile.getBlockState())` — NEVER `tile.isRemoved()`! Because `level`
     remains non-null and `blockState` remains `reactor_core`, the destroyed reactor core sphere
     renders permanently at that position even after the block is `minecraft:air`.
   - Fix:
     a) In `BCClientEventHandler.renderTransparent(...)`: return immediately if
        `tile == null || tile.isRemoved()` OR `(tile.getLevel() != null && tile.getLevel().getBlockEntity(tile.getBlockPos()) != tile)`.
     b) In `BCClientEventHandler.submitCustomGeometry(...)`: inside the
        `ClientLevel.getGloballyRenderedBlockEntities()` loop, call `iterator.remove(); continue;`
        whenever `tile.isRemoved()`, also fixing the global BE set leak under Sodium.

2. `Draconic-Evolution-26.4-3.1.4.9999.jar` -> `com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCore.class`
   - Root cause (active `Energy Core` leaving invisible `StructureBlock` shell orphaned on Creative break):
     a) `TileEnergyCore.onRemoved()` only called `releaseStabilizers()`, never `deactivateCore()`,
        leaving all non-adjacent Tier 1–8 `StructureBlock`s stuck as invisible solid blocks forever.
     b) `TileEnergyCore.deactivateCore()` unconditionally called
        `level.getBlockState(worldPosition).setValue(EnergyCore.ACTIVE, false)`, which throws
        `IllegalArgumentException` on `minecraft:air` when invoked during `preRemoveSideEffects`.
     c) `TileEnergyCore.preRemoveSideEffects(BlockPos, BlockState)` gated `onRemoved()` on a
        stale `!state.is(level.getBlockState(pos).getBlock())` check; in MC 26.4
        `LevelChunk.setBlockState` only invokes `preRemoveSideEffects` when the block is actually
        replaced by a different block (never on same-block `ACTIVE` toggles).
   - Fix:
     a) In `TileEnergyCore.deactivateCore()`: guard `setBlockAndUpdate(..., setValue(EnergyCore.ACTIVE, false))`
        with `if (curState.is(DEContent.ENERGY_CORE.get()))` so it never throws on `minecraft:air`.
     b) In `TileEnergyCore.onRemoved()`: if `this.level != null && !this.level.isClientSide() && this.active.get()`,
        call `this.deactivateCore()` before `this.releaseStabilizers()` so every `StructureBlock`
        reverts cleanly and all stabilizers unlink.
     c) In `TileEnergyCore.preRemoveSideEffects(BlockPos, BlockState)`: invoke `this.onRemoved()`
        whenever `this.level != null`, then delegate to `super.preRemoveSideEffects(pos, state)`.
   - Disjoint from `patch_swarm_run3_assets_26_4.py`, `patch_swarm_p3p_gui_text_alpha_26_4.py` (#167),
     `patch_swarm_p3q_de_custom_items_26_4.py` (#172), and `patch_swarm_p3r_de_chest_mobsoul_26_4.py` (#178).

Usage:
    python port/tools/patch_swarm_p3r_draconic_core_destroy_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3r_draconic_core_destroy_26_4.py --check <mods_dir> [--asm-dir <path>]
Exit codes: 0 ok / patched, 1 pending (--check) or failure, 2 usage / tooling error.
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

BC_JAR = "BrandonsCore-26.4-3.2.1.9999.jar"
DE_JAR = "Draconic-Evolution-26.4-3.1.4.9999.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-draconic-core-destroy-26.4.marker"

_LOCAL = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
_JAVA_HOME = Path(os.environ["JAVA_HOME"]) if os.environ.get("JAVA_HOME") else None
DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = tuple(
    p
    for p in (
        str(_JAVA_HOME / "bin" / "java.exe") if _JAVA_HOME else None,
        str(_LOCAL / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
    )
    if p
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = tuple(
    p
    for p in (
        str(_JAVA_HOME / "bin" / "javac.exe") if _JAVA_HOME else None,
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
    if p
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"),
    str(_LOCAL / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3rDraconicCoreDestroyPatcher {
    private static final String BC_JAR = "BrandonsCore-26.4-3.2.1.9999.jar";
    private static final String BC_CLASS = "com/brandon3055/brandonscore/client/BCClientEventHandler.class";
    private static final String BC_OWNER = "com/brandon3055/brandonscore/client/BCClientEventHandler";

    private static final String DE_JAR = "Draconic-Evolution-26.4-3.1.4.9999.jar";
    private static final String DE_CLASS = "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCore.class";
    private static final String DE_OWNER = "com/brandon3055/draconicevolution/blocks/tileentity/TileEnergyCore";

    private static final String MARKER_ENTRY = "META-INF/oalgo-p3r-draconic-core-destroy-26.4.marker";
    private static final byte[] MARKER_BYTES = "p3r-draconic-core-destroy-26.4\n".getBytes(StandardCharsets.UTF_8);
    private static final int IO_BUF = 65536;

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !(args[0].equals("apply") || args[0].equals("check"))) {
            System.err.println("Usage: SwarmP3rDraconicCoreDestroyPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = args[0].equals("apply");
        Path modsDir = Paths.get(args[1]);
        boolean ok = true;
        ok &= processBrandonsCore(modsDir.resolve(BC_JAR), apply);
        ok &= processDraconicEvolution(modsDir.resolve(DE_JAR), apply);
        System.exit(ok ? 0 : 1);
    }

    private static boolean processBrandonsCore(Path jar, boolean apply) throws Exception {
        if (!Files.isRegularFile(jar)) {
            System.out.println("FAIL: missing jar " + jar);
            return false;
        }
        byte[] orig;
        boolean hasMarker;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            ZipEntry e = zf.getEntry(BC_CLASS);
            if (e == null) {
                System.out.println("FAIL: missing " + BC_CLASS);
                return false;
            }
            orig = readAll(zf.getInputStream(e));
            hasMarker = zf.getEntry(MARKER_ENTRY) != null;
        }

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode renderTransparent = null;
        MethodNode submitCustomGeometry = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("renderTransparent")
                    && mn.desc.equals("(Lnet/minecraft/client/Camera;Lcom/brandon3055/brandonscore/client/render/BlockEntityRendererTransparent;Lnet/minecraft/world/level/block/entity/BlockEntity;FLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;)V")) {
                renderTransparent = mn;
            } else if (mn.name.equals("submitCustomGeometry")
                    && mn.desc.equals("(Lnet/neoforged/neoforge/client/event/SubmitCustomGeometryEvent;)V")) {
                submitCustomGeometry = mn;
            }
        }
        if (renderTransparent == null || submitCustomGeometry == null) {
            System.out.println("FAIL: expected methods not found in " + BC_CLASS);
            return false;
        }

        boolean rtGuarded = callsBlockEntityIsRemoved(renderTransparent);
        boolean scgPrunes = callsBlockEntityIsRemoved(submitCustomGeometry) && callsIteratorRemove(submitCustomGeometry);

        if (rtGuarded && scgPrunes && hasMarker) {
            System.out.println((apply ? "ALREADY_PATCHED: " : "OK: ") + BC_JAR);
            return true;
        }
        if (!apply) {
            System.out.println("PENDING: " + BC_JAR + " (BCClientEventHandler removed BE guard & global pruning)");
            return false;
        }

        // Patch 1a: BCClientEventHandler.renderTransparent(...)
        // Prepend:
        //   if (tile == null || tile.isRemoved()) return;
        //   Level lvl = tile.getLevel();
        //   if (lvl != null && lvl.getBlockEntity(tile.getBlockPos()) != tile) return;
        if (!rtGuarded) {
            InsnList guard = new InsnList();
            LabelNode okLive = new LabelNode();
            LabelNode retNow = new LabelNode();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, retNow));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
            guard.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "isRemoved", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFNE, retNow));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
            guard.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/block/entity/BlockEntity",
                    "getLevel",
                    "()Lnet/minecraft/world/level/Level;",
                    false));
            guard.add(new InsnNode(Opcodes.DUP));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, okLive));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
            guard.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/block/entity/BlockEntity",
                    "getBlockPos",
                    "()Lnet/minecraft/core/BlockPos;",
                    false));
            guard.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/Level",
                    "getBlockEntity",
                    "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;",
                    false));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 3));
            guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, retNow));
            // Stack is clean here (Level was consumed by getBlockEntity)
            LabelNode proceed = new LabelNode();
            guard.add(new JumpInsnNode(Opcodes.GOTO, proceed));
            guard.add(okLive);
            // Came from DUP -> IFNULL, pop the null Level
            guard.add(new InsnNode(Opcodes.POP));
            guard.add(new JumpInsnNode(Opcodes.GOTO, proceed));
            guard.add(retNow);
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(proceed);
            renderTransparent.instructions.insert(guard);
        }

        // Patch 1b: BCClientEventHandler.submitCustomGeometry(...)
        // Locate `getGloballyRenderedBlockEntities()Ljava/util/Set;` -> `iterator()` -> `astore iterVar`
        // -> loop header `aload iterVar; hasNext(); ifeq exit` -> `next(); checkcast BlockEntity; astore beVar`
        // and insert: `if (be.isRemoved()) { iter.remove(); goto loopHeader; }`
        if (!scgPrunes) {
            MethodInsnNode getGlobal = null;
            for (AbstractInsnNode in : submitCustomGeometry.instructions) {
                if (in instanceof MethodInsnNode mi
                        && mi.name.equals("getGloballyRenderedBlockEntities")
                        && mi.desc.equals("()Ljava/util/Set;")) {
                    getGlobal = mi;
                    break;
                }
            }
            if (getGlobal == null) {
                System.out.println("FAIL: getGloballyRenderedBlockEntities() not found in submitCustomGeometry");
                return false;
            }
            // Find `astore iterVar` right after iterator()
            int iterVar = -1;
            AbstractInsnNode cur = getGlobal.getNext();
            while (cur != null) {
                if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    iterVar = vi.var;
                    cur = cur.getNext();
                    break;
                }
                cur = cur.getNext();
            }
            if (iterVar < 0) {
                System.out.println("FAIL: iterator local var not found after getGloballyRenderedBlockEntities");
                return false;
            }
            // Insert a dedicated loop-head label right before the `aload iterVar` that calls hasNext()
            LabelNode loopHead = new LabelNode();
            AbstractInsnNode hasNextLoad = null;
            while (cur != null) {
                if (cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == iterVar) {
                    AbstractInsnNode nxt = nextReal(vi.getNext());
                    if (nxt instanceof MethodInsnNode mi && mi.name.equals("hasNext")) {
                        hasNextLoad = vi;
                        break;
                    }
                }
                cur = cur.getNext();
            }
            if (hasNextLoad == null) {
                System.out.println("FAIL: hasNext() loop head not found in submitCustomGeometry");
                return false;
            }
            submitCustomGeometry.instructions.insertBefore(hasNextLoad, loopHead);

            // Find `checkcast BlockEntity; astore beVar` after hasNextLoad
            VarInsnNode beStore = null;
            cur = hasNextLoad.getNext();
            while (cur != null) {
                if (cur instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.CHECKCAST
                        && ti.desc.equals("net/minecraft/world/level/block/entity/BlockEntity")) {
                    AbstractInsnNode nxt = nextReal(ti.getNext());
                    if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                        beStore = vi;
                        break;
                    }
                }
                cur = cur.getNext();
            }
            if (beStore == null) {
                System.out.println("FAIL: BlockEntity astore not found in global loop of submitCustomGeometry");
                return false;
            }

            InsnList prune = new InsnList();
            LabelNode keepBe = new LabelNode();
            prune.add(new VarInsnNode(Opcodes.ALOAD, beStore.var));
            prune.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "isRemoved", "()Z", false));
            prune.add(new JumpInsnNode(Opcodes.IFEQ, keepBe));
            prune.add(new VarInsnNode(Opcodes.ALOAD, iterVar));
            prune.add(new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            prune.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
            prune.add(keepBe);
            submitCustomGeometry.instructions.insert(beStore, prune);
        }

        byte[] patched = emitAndVerify(cn);
        Map<String, byte[]> updates = new LinkedHashMap<>();
        updates.put(BC_CLASS, patched);
        updates.put(MARKER_ENTRY, MARKER_BYTES);
        rewriteJar(jar, updates);
        System.out.println("PATCHED: " + BC_JAR);
        return true;
    }

    private static boolean processDraconicEvolution(Path jar, boolean apply) throws Exception {
        if (!Files.isRegularFile(jar)) {
            System.out.println("FAIL: missing jar " + jar);
            return false;
        }
        byte[] orig;
        boolean hasMarker;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            ZipEntry e = zf.getEntry(DE_CLASS);
            if (e == null) {
                System.out.println("FAIL: missing " + DE_CLASS);
                return false;
            }
            orig = readAll(zf.getInputStream(e));
            hasMarker = zf.getEntry(MARKER_ENTRY) != null;
        }

        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode onRemoved = null;
        MethodNode preRemove = null;
        MethodNode deactivateCore = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("onRemoved") && mn.desc.equals("()V")) {
                onRemoved = mn;
            } else if (mn.name.equals("preRemoveSideEffects")
                    && mn.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V")) {
                preRemove = mn;
            } else if (mn.name.equals("deactivateCore") && mn.desc.equals("()V")) {
                deactivateCore = mn;
            }
        }
        if (onRemoved == null || preRemove == null || deactivateCore == null) {
            System.out.println("FAIL: expected methods not found in " + DE_CLASS);
            return false;
        }

        boolean onRemovedDeactivates = callsMethod(onRemoved, DE_OWNER, "deactivateCore", "()V");
        boolean preRemoveClean = !callsMethod(preRemove, "net/minecraft/world/level/block/state/BlockState", "hasBlockEntity", "()Z");
        boolean deactivateGuarded = referencesField(deactivateCore, "com/brandon3055/draconicevolution/init/DEContent", "ENERGY_CORE");

        if (onRemovedDeactivates && preRemoveClean && deactivateGuarded && hasMarker) {
            System.out.println((apply ? "ALREADY_PATCHED: " : "OK: ") + DE_JAR);
            return true;
        }
        if (!apply) {
            System.out.println("PENDING: " + DE_JAR + " (TileEnergyCore deactivateCore/onRemoved/preRemoveSideEffects)");
            return false;
        }

        // Patch 2a: TileEnergyCore.onRemoved()
        // If level != null && !level.isClientSide() && active.get(), call deactivateCore();
        // then call releaseStabilizers().
        if (!onRemovedDeactivates) {
            InsnList ins = new InsnList();
            LabelNode doRelease = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, DE_OWNER, "level", "Lnet/minecraft/world/level/Level;"));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, doRelease));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, DE_OWNER, "level", "Lnet/minecraft/world/level/Level;"));
            ins.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
            ins.add(new JumpInsnNode(Opcodes.IFNE, doRelease));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(
                    Opcodes.GETFIELD, DE_OWNER, "active", "Lcom/brandon3055/brandonscore/lib/datamanager/ManagedBool;"));
            ins.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, "com/brandon3055/brandonscore/lib/datamanager/ManagedBool", "get", "()Z", false));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, doRelease));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DE_OWNER, "deactivateCore", "()V", false));
            ins.add(doRelease);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DE_OWNER, "releaseStabilizers", "()V", false));
            ins.add(new InsnNode(Opcodes.RETURN));
            onRemoved.instructions.clear();
            onRemoved.tryCatchBlocks.clear();
            onRemoved.localVariables = null;
            onRemoved.instructions.add(ins);
        }

        // Patch 2b: TileEnergyCore.preRemoveSideEffects(BlockPos, BlockState)
        // Always invoke onRemoved() when level != null (MC 26.4 only invokes preRemoveSideEffects
        // when the block is actually replaced by a different block, never on ACTIVE state changes).
        if (!preRemoveClean) {
            InsnList ins = new InsnList();
            LabelNode callSuper = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, DE_OWNER, "level", "Lnet/minecraft/world/level/Level;"));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, callSuper));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DE_OWNER, "onRemoved", "()V", false));
            ins.add(callSuper);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(
                    Opcodes.INVOKESPECIAL,
                    "com/brandon3055/brandonscore/blocks/TileBCore",
                    "preRemoveSideEffects",
                    "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V",
                    false));
            ins.add(new InsnNode(Opcodes.RETURN));
            preRemove.instructions.clear();
            preRemove.tryCatchBlocks.clear();
            preRemove.localVariables = null;
            preRemove.instructions.add(ins);
        }

        // Patch 2c: TileEnergyCore.deactivateCore()
        // Guard the `this.level.setBlockAndUpdate(worldPosition, getBlockState(worldPosition).setValue(EnergyCore.ACTIVE, false))`
        // sequence so it only runs when current blockState at worldPosition is still DEContent.ENERGY_CORE.get()
        // (avoids IllegalArgumentException when already replaced with minecraft:air during break).
        if (!deactivateGuarded) {
            // Find `getstatic EnergyCore.ACTIVE` -> enclosing `setBlockAndUpdate` + `pop`
            AbstractInsnNode activeField = null;
            for (AbstractInsnNode in : deactivateCore.instructions) {
                if (in instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("com/brandon3055/draconicevolution/blocks/machines/EnergyCore")
                        && fi.name.equals("ACTIVE")) {
                    activeField = fi;
                    break;
                }
            }
            if (activeField == null) {
                System.out.println("FAIL: EnergyCore.ACTIVE not found in deactivateCore()");
                return false;
            }
            // Walk backward to the `aload_0; getfield level` that starts the setBlockAndUpdate statement
            AbstractInsnNode stmtStart = null;
            int getfieldLevelCount = 0;
            for (AbstractInsnNode p = activeField.getPrevious(); p != null; p = p.getPrevious()) {
                if (p instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("level")) {
                    getfieldLevelCount++;
                    if (getfieldLevelCount == 2) {
                        AbstractInsnNode prev = prevReal(p.getPrevious());
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                            stmtStart = prev;
                            break;
                        }
                    }
                }
            }
            // Walk forward to `setBlockAndUpdate` + `pop`
            AbstractInsnNode stmtEnd = null;
            for (AbstractInsnNode n = activeField.getNext(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("setBlockAndUpdate")) {
                    AbstractInsnNode pop = nextReal(mi.getNext());
                    if (pop != null && pop.getOpcode() == Opcodes.POP) {
                        stmtEnd = pop;
                        break;
                    }
                }
            }
            if (stmtStart == null || stmtEnd == null) {
                System.out.println("FAIL: could not bracket setBlockAndUpdate(ACTIVE=false) in deactivateCore()");
                return false;
            }

            // Insert `if (this.level.getBlockState(this.worldPosition).is(DEContent.ENERGY_CORE.get())) { ... }`
            LabelNode skipSetBlock = new LabelNode();
            InsnList check = new InsnList();
            check.add(new VarInsnNode(Opcodes.ALOAD, 0));
            check.add(new FieldInsnNode(Opcodes.GETFIELD, DE_OWNER, "level", "Lnet/minecraft/world/level/Level;"));
            check.add(new VarInsnNode(Opcodes.ALOAD, 0));
            check.add(new FieldInsnNode(Opcodes.GETFIELD, DE_OWNER, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
            check.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/Level",
                    "getBlockState",
                    "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;",
                    false));
            check.add(new FieldInsnNode(
                    Opcodes.GETSTATIC,
                    "com/brandon3055/draconicevolution/init/DEContent",
                    "ENERGY_CORE",
                    "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            check.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "net/neoforged/neoforge/registries/DeferredHolder",
                    "get",
                    "()Ljava/lang/Object;",
                    false));
            check.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            check.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/block/state/BlockState",
                    "is",
                    "(Ljava/lang/Object;)Z",
                    false));
            check.add(new JumpInsnNode(Opcodes.IFEQ, skipSetBlock));

            deactivateCore.instructions.insertBefore(stmtStart, check);
            deactivateCore.instructions.insert(stmtEnd, skipSetBlock);
        }

        byte[] patched = emitAndVerify(cn);
        Map<String, byte[]> updates = new LinkedHashMap<>();
        updates.put(DE_CLASS, patched);
        updates.put(MARKER_ENTRY, MARKER_BYTES);
        rewriteJar(jar, updates);
        System.out.println("PATCHED: " + DE_JAR);
        return true;
    }

    private static boolean callsBlockEntityIsRemoved(MethodNode mn) {
        return callsMethod(mn, "net/minecraft/world/level/block/entity/BlockEntity", "isRemoved", "()Z");
    }

    private static boolean callsIteratorRemove(MethodNode mn) {
        return callsMethod(mn, "java/util/Iterator", "remove", "()V");
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean referencesField(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode in : mn.instructions) {
            if (in instanceof FieldInsnNode fi && fi.owner.equals(owner) && fi.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static byte[] emitAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS) {
            @Override
            protected String getCommonSuperClass(String type1, String type2) {
                try {
                    return super.getCommonSuperClass(type1, type2);
                } catch (Throwable ignored) {
                    return "java/lang/Object";
                }
            }
        };
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        return bytes;
    }

    private static void rewriteJar(Path jar, Map<String, byte[]> updates) throws IOException {
        Path tmp = jar.resolveSibling(jar.getFileName().toString() + ".tmp." + ProcessHandle.current().pid());
        Set<String> written = new HashSet<>();
        try {
            try (ZipFile zf = new ZipFile(jar.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    String upper = name.toUpperCase(Locale.ROOT);
                    if (upper.startsWith("META-INF/")
                            && (upper.endsWith(".SF")
                                    || upper.endsWith(".RSA")
                                    || upper.endsWith(".DSA")
                                    || upper.endsWith(".EC"))) {
                        continue;
                    }
                    if (!written.add(name)) {
                        continue;
                    }
                    byte[] replacement = updates.get(name);
                    if (replacement != null) {
                        writeEntry(zos, name, replacement, in.getMethod(), in.getTime());
                    } else if (in.isDirectory()) {
                        ZipEntry dir = new ZipEntry(name);
                        dir.setMethod(ZipEntry.STORED);
                        dir.setSize(0);
                        dir.setCompressedSize(0);
                        dir.setCrc(0);
                        if (in.getTime() > 0) dir.setTime(in.getTime());
                        zos.putNextEntry(dir);
                        zos.closeEntry();
                    } else {
                        byte[] raw = readAll(zf.getInputStream(in));
                        int method = name.toLowerCase(Locale.ROOT).endsWith(".jar") ? ZipEntry.STORED : in.getMethod();
                        writeEntry(zos, name, raw, method, in.getTime());
                    }
                }
                for (Map.Entry<String, byte[]> kv : updates.entrySet()) {
                    if (written.add(kv.getKey())) {
                        writeEntry(zos, kv.getKey(), kv.getValue(), ZipEntry.DEFLATED, -1L);
                    }
                }
            }
            try (ZipFile check = new ZipFile(tmp.toFile())) {
                Enumeration<? extends ZipEntry> en = check.entries();
                byte[] buf = new byte[IO_BUF];
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    try (InputStream is = check.getInputStream(ze)) {
                        while (is.read(buf) != -1) {
                            // CRC verification
                        }
                    }
                }
            }
            IOException last = null;
            for (int i = 0; i < 10; i++) {
                try {
                    Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                    last = null;
                    break;
                } catch (AtomicMoveNotSupportedException ex) {
                    Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
                    last = null;
                    break;
                } catch (IOException ex) {
                    last = ex;
                    try { Thread.sleep(150); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); }
                }
            }
            if (last != null) throw last;
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int method, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time > 0) {
            out.setTime(time);
        } else {
            out.setTimeLocal(LocalDateTime.of(2026, 1, 1, 0, 0, 0));
        }
        if (method == ZipEntry.STORED || name.toLowerCase(Locale.ROOT).endsWith(".jar")) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    private static byte[] readAll(InputStream is) throws IOException {
        try (InputStream in = is; ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[IO_BUF];
            int n;
            while ((n = in.read(buf)) != -1) {
                baos.write(buf, 0, n);
            }
            return baos.toByteArray();
        }
    }
}
"""


def find_exe(candidates: tuple[str, ...], fallback_name: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    found = shutil.which(fallback_name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {fallback_name}")


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    roots = [Path(explicit_dir)] if explicit_dir else [Path(r) for r in DEFAULT_ASM_ROOTS]
    needed = ("asm", "asm-tree", "asm-util", "asm-analysis")
    best: dict[str, Path] = {}
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*.jar"):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for art in needed:
                if name.startswith(f"{art}-9.") and name.endswith(".jar"):
                    prev = best.get(art)
                    if prev is None or name > prev.name:
                        best[art] = p
    missing = [a for a in needed if a not in best]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x jars {missing} under {[str(r) for r in roots]}")
    return [str(best[a]) for a in needed]


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry in {jar_path}: {bad}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Swarm p3r Draconic Evolution core destroy & phantom-render ASM patcher (MC 26.4)")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--apply", action="store_true", help="Apply Draconic core destroy patches idempotently")
    grp.add_argument("--check", action="store_true", help="Check whether Draconic core destroy patches are applied")
    ap.add_argument("mods_dir", type=Path, help="Directory containing BrandonsCore and Draconic-Evolution JARs")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    if not args.mods_dir.is_dir():
        print(f"ERROR: mods_dir not found: {args.mods_dir}", file=sys.stderr)
        return 2

    try:
        java_exe = find_exe(DEFAULT_JAVA_CANDIDATES, "java")
        javac_exe = find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
        asm_jars = find_asm_jars(args.asm_dir)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="p3r_de_core_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP3rDraconicCoreDestroyPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        cproc = subprocess.run([javac_exe, "-cp", cp, str(src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            print("ERROR: javac failed:\n" + cproc.stderr, file=sys.stderr)
            return 2
        mode = "apply" if args.apply else "check"
        rproc = subprocess.run(
            [java_exe, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmP3rDraconicCoreDestroyPatcher", mode, str(args.mods_dir)],
            capture_output=True,
            text=True,
        )
        if rproc.stdout:
            print(rproc.stdout.rstrip())
        if rproc.stderr:
            print(rproc.stderr.rstrip(), file=sys.stderr)
        if rproc.returncode == 0 and args.apply:
            for jname in (BC_JAR, DE_JAR):
                verify_zip_integrity(args.mods_dir / jname)
        return rproc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
