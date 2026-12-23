#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x startup/world-load performance patcher (MC 26.4).

Targets five high-ROI client/server startup bottlenecks across zero-overlap JARs:

1. `dh` (`DistantHorizons-3.4.1-26.4-fabric-neoforge.jar`):
   Lazy server-dimension initialization (defers 35 non-Overworld dimensions on world
   creation/boot from 504 SQLite DDL transactions & 36 ticker threads down to 14 DDL
   transactions & 1 thread for `minecraft:overworld`, while loading any other dimension
   seamlessly on first player visit in both Singleplayer and Dedicated Server):
   - `ServerApi.serverLevelLoadEvent`: skips eager `getOrLoadLevel` for non-Overworld
     dimensions via `oalgo$shouldEagerLoadLevel(IServerLevelWrapper)`.
   - `AbstractDhServerLevel`: adds idempotent `oalgo$registeredPlayers` guard in
     `registerNetworkHandlers` and registers already-connected players at the end of
     `<init>` via `oalgo$registerConnectedPlayers`.
   - `ServerPlayerState.lambda$new$1(RequestLevelInitMessage)`: ensures the requested
     server dimension is lazily loaded via `oalgo$ensureServerLevelLoaded` before
     sending `LevelInitMessage` to multiplayer clients.
   - `NeoforgeServerProxy`: adds `@SubscribeEvent` handlers for
     `PlayerEvent$PlayerChangedDimensionEvent` and `PlayerEvent$PlayerRespawnEvent` so
     server-side dimension changes always initialize the target dimension on demand.

2. `hexerei` (`hexerei-26.4.jar`, preserves prior willow_swamp biome patch):
   Eliminates the ~4.3s server / ~7.1s SP ServerStarted stall in
   `WoodcutterRecipes.createRecipes`:
   - Adds `oalgo$filterWoodcutterCraftingRecipes(Collection)` to pre-filter the ~34,370
     crafting recipes down to the ~600 shaped wooden-tag outputs ONCE before the outer
     plank loop instead of scanning all 34,370 recipes per plank (~7M -> ~120k checks,
     bit-identical output).

3. `jei` (`JEI-Suite-26.4.jar`):
   - `mezz/jei/neoforge/platform/ItemStackHelper.getFuelProperties`: fast-returns
     `FuelProperties.EMPTY` when `!stack.has(DataComponents.COOKING_FUEL)` before
     allocating `LootContext`, eliminating ~180,000 wasted allocations across
     SMELTING/SMOKING/BLASTING fuel scans.
   - `jeresources/registry/EnchantmentRegistry`: caches `getEnchantments(ItemStack)` by
     `Item` in an `IdentityHashMap` (cleared in `removeAll`), cutting ~9M
     `Enchantment.isSupportedItem` checks across 60,180 JEI stacks by ~6-10x and
     returning `Collections.emptySet()` with zero allocations for non-enchantable items.

4. `malum` (`malum-26.4-1.8.2.jar`):
   Eliminates the ~2.2s `onRuntimeAvailable` JEI stall:
   - `HiddenRecipeSet`: early-returns in `unhidePreviouslyHiddenRecipes` when empty,
     caches the resolved `List<IFocus<?>>` across all ~250 recipe types for a given
     `(IFocusFactory, Collection)` pair (`oalgo$clearFocusCache` clears references after
     each pass), and skips `recipeManager.hideRecipes` when nothing matched.
   - `JEIHandler`: pre-collects hidden tag items into an `IdentityHashMap`-backed set
     once in `hideItems` (only invoking `HiddenTagHandler.isHiddenItem` for `GeasItem`),
     and clears `HiddenRecipeSet`'s focus cache at the end of `hideRecipes`.

5. `ae2` (`AE2-Suite-26.4.jar`, preserves prior CompressionService patch):
   - `me/myogoo/appliedtacz/event/WorkbenchUpgradeRecipeEvents`: tracks
     `oalgo$lastPatchedManager` so `onServerStarted` skips the redundant second full
     34,370-recipe `RecipeMap.createClient` + `RecipeManager.finalizeRecipeLoading`
     rebuild when `onTagsUpdated` already patched the same `RecipeManager` instance.

Uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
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

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES: dict[str, tuple[str, ...]] = {
    "dh": (
        "com/seibel/distanthorizons/core/api/internal/ServerApi.class",
        "com/seibel/distanthorizons/core/level/AbstractDhServerLevel.class",
        "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState.class",
        "com/seibel/distanthorizons/neoforge/NeoforgeServerProxy.class",
    ),
    "hexerei": (
        "net/joefoxe/hexerei/data/recipes/WoodcutterRecipes.class",
    ),
    "jei": (
        "mezz/jei/neoforge/platform/ItemStackHelper.class",
        "jeresources/registry/EnchantmentRegistry.class",
    ),
    "malum": (
        "com/sammy/malum/compat/jei/HiddenRecipeSet.class",
        "com/sammy/malum/compat/jei/JEIHandler.class",
    ),
    "ae2": (
        "me/myogoo/appliedtacz/event/WorkbenchUpgradeRecipeEvents.class",
    ),
}

JAVA_PATCHER_SOURCE = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ListIterator;
import org.objectweb.asm.AnnotationVisitor;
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
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class PerfAsmPatcher implements Opcodes {
    private static final int EXIT_UP_TO_DATE = 0;
    private static final int EXIT_PENDING = 1;
    private static final int EXIT_ERROR = 2;

    public static void main(String[] args) {
        if (args.length != 3) {
            System.err.println("Usage: PerfAsmPatcher <check|apply> <target> <workDir>");
            System.exit(EXIT_ERROR);
        }
        String mode = args[0];
        String target = args[1];
        Path dir = Path.of(args[2]);
        boolean apply;
        if ("check".equals(mode)) {
            apply = false;
        } else if ("apply".equals(mode)) {
            apply = true;
        } else {
            System.err.println("Invalid mode: " + mode);
            System.exit(EXIT_ERROR);
            return;
        }
        try {
            boolean pending;
            switch (target) {
                case "dh":
                    pending = patchDh(dir, apply);
                    break;
                case "hexerei":
                    pending = patchHexerei(dir, apply);
                    break;
                case "jei":
                    pending = patchJei(dir, apply);
                    break;
                case "malum":
                    pending = patchMalum(dir, apply);
                    break;
                case "ae2":
                    pending = patchAe2(dir, apply);
                    break;
                default:
                    throw new IllegalArgumentException("Unknown target: " + target);
            }
            if (!apply && pending) {
                System.exit(EXIT_PENDING);
            }
            System.exit(EXIT_UP_TO_DATE);
        } catch (Throwable t) {
            System.err.println("PATCH_ERROR[" + target + "]: " + t.getMessage());
            t.printStackTrace(System.err);
            System.exit(EXIT_ERROR);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(path, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException(
                    "Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    // =========================================================================
    // 1. DistantHorizons: Lazy Server-Dimension Init
    // =========================================================================
    private static boolean patchDh(Path dir, boolean apply) throws IOException {
        boolean pending = false;
        pending |= patchDhServerApi(
                dir.resolve("com/seibel/distanthorizons/core/api/internal/ServerApi.class"),
                apply);
        pending |= patchDhAbstractServerLevel(
                dir.resolve("com/seibel/distanthorizons/core/level/AbstractDhServerLevel.class"),
                apply);
        pending |= patchDhServerPlayerState(
                dir.resolve("com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState.class"),
                apply);
        pending |= patchDhNeoforgeServerProxy(
                dir.resolve("com/seibel/distanthorizons/neoforge/NeoforgeServerProxy.class"),
                apply);
        return pending;
    }

    private static boolean patchDhServerApi(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "com/seibel/distanthorizons/core/api/internal/ServerApi";
        String iServerLevel = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IServerLevelWrapper";
        String helperName = "oalgo$shouldEagerLoadLevel";
        String helperDesc = "(L" + iServerLevel + ";)Z";
        MethodNode loadEv = requireMethod(cn, "serverLevelLoadEvent", "(L" + iServerLevel + ";)V");

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean hasCall = false;
        for (AbstractInsnNode n = loadEv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && helperName.equals(mi.name)
                    && helperDesc.equals(mi.desc)) {
                hasCall = true;
                break;
            }
        }
        if (hasHelper && hasCall) {
            return false;
        }
        if (hasHelper != hasCall) {
            throw new IllegalStateException("Partially patched ServerApi");
        }
        // Precondition: confirm getOrLoadLevel is called inside serverLevelLoadEvent
        boolean sawGetOrLoad = false;
        for (AbstractInsnNode n = loadEv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "getOrLoadLevel".equals(mi.name)
                    && "com/seibel/distanthorizons/core/world/AbstractDhWorld".equals(mi.owner)) {
                sawGetOrLoad = true;
                break;
            }
        }
        if (!sawGetOrLoad) {
            throw new IllegalStateException("Precondition failed: ServerApi.serverLevelLoadEvent missing getOrLoadLevel");
        }
        if (!apply) {
            return true;
        }

        // Helper: return level != null && "minecraft:overworld".equals(level.getDimensionName());
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lFalse = new LabelNode();
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFNULL, lFalse));
        helper.instructions.add(new LdcInsnNode("minecraft:overworld"));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, iServerLevel, "getDimensionName", "()Ljava/lang/String;", true));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        helper.instructions.add(new InsnNode(IRETURN));
        helper.instructions.add(lFalse);
        helper.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(ICONST_0));
        helper.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(helper);

        // Guard at entry of serverLevelLoadEvent: if (!oalgo$shouldEagerLoadLevel(level)) return;
        InsnList guard = new InsnList();
        LabelNode lContinue = new LabelNode();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new MethodInsnNode(INVOKESTATIC, owner, helperName, helperDesc, false));
        guard.add(new JumpInsnNode(IFNE, lContinue));
        guard.add(new InsnNode(RETURN));
        guard.add(lContinue);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        loadEv.instructions.insert(guard);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhAbstractServerLevel(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "com/seibel/distanthorizons/core/level/AbstractDhServerLevel";
        String psMgr = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerStateManager";
        String psCls = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState";
        String ctorDesc =
                "(Lcom/seibel/distanthorizons/core/file/structure/ISaveStructure;"
                + "Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/IServerLevelWrapper;"
                + "L" + psMgr + ";Z)V";
        String regDesc = "(L" + psCls + ";)V";
        String fieldName = "oalgo$registeredPlayers";
        String helperName = "oalgo$registerConnectedPlayers";
        String helperDesc = "(L" + owner + ";L" + psMgr + ";)V";

        MethodNode ctor = requireMethod(cn, "<init>", ctorDesc);
        MethodNode reg = requireMethod(cn, "registerNetworkHandlers", regDesc);

        boolean hasField = findField(cn, fieldName) != null;
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        if (hasField && hasHelper) {
            return false;
        }
        if (hasField != hasHelper) {
            throw new IllegalStateException("Partially patched AbstractDhServerLevel");
        }
        // Precondition: verify ctor ends with RETURN after putfield requestHandler
        AbstractInsnNode lastRet = null;
        boolean sawReqHandler = false;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && "requestHandler".equals(fi.name)) {
                sawReqHandler = true;
            }
            if (n.getOpcode() == RETURN) {
                lastRet = n;
            }
        }
        if (!sawReqHandler || lastRet == null) {
            throw new IllegalStateException("Precondition failed: AbstractDhServerLevel.<init> missing requestHandler/RETURN");
        }
        if (!apply) {
            return true;
        }

        // Field: private final Set oalgo$registeredPlayers;
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, fieldName, "Ljava/util/Set;", null, null));

        // Initialize field in ctor right after super.<init> (before first putfield or right before lastRet?
        // Must initialize BEFORE registerConnectedPlayers runs; putting it right before lastRet is safe
        // because registerNetworkHandlers is never called from inside super.<init>.)
        InsnList ctorPatch = new InsnList();
        ctorPatch.add(new VarInsnNode(ALOAD, 0));
        ctorPatch.add(new MethodInsnNode(
                INVOKESTATIC,
                "java/util/concurrent/ConcurrentHashMap",
                "newKeySet",
                "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;",
                false));
        ctorPatch.add(new FieldInsnNode(PUTFIELD, owner, fieldName, "Ljava/util/Set;"));
        ctorPatch.add(new VarInsnNode(ALOAD, 0));
        ctorPatch.add(new VarInsnNode(ALOAD, 3));
        ctorPatch.add(new MethodInsnNode(INVOKESTATIC, owner, helperName, helperDesc, false));
        ctor.instructions.insertBefore(lastRet, ctorPatch);

        // Idempotency guard at start of registerNetworkHandlers(ServerPlayerState)
        InsnList regGuard = new InsnList();
        LabelNode lProceed = new LabelNode();
        LabelNode lRet = new LabelNode();
        regGuard.add(new VarInsnNode(ALOAD, 1));
        regGuard.add(new JumpInsnNode(IFNULL, lRet));
        regGuard.add(new VarInsnNode(ALOAD, 0));
        regGuard.add(new FieldInsnNode(GETFIELD, owner, fieldName, "Ljava/util/Set;"));
        regGuard.add(new VarInsnNode(ALOAD, 1));
        regGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        regGuard.add(new JumpInsnNode(IFNE, lProceed));
        regGuard.add(lRet);
        regGuard.add(new FrameNode(F_SAME, 0, null, 0, null));
        regGuard.add(new InsnNode(RETURN));
        regGuard.add(lProceed);
        regGuard.add(new FrameNode(F_SAME, 0, null, 0, null));
        reg.instructions.insert(regGuard);

        // Static helper: oalgo$registerConnectedPlayers(AbstractDhServerLevel level, ServerPlayerStateManager mgr)
        // locals: 0=level, 1=mgr, 2=iter, 3=ps
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lDone = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(IFNULL, lDone));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, psMgr, "getConnectedPlayers", "()Ljava/util/Collection;", false));
        helper.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        helper.instructions.add(new VarInsnNode(ASTORE, 2));
        helper.instructions.add(lLoop);
        helper.instructions.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        helper.instructions.add(new JumpInsnNode(IFEQ, lDone));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        helper.instructions.add(new TypeInsnNode(CHECKCAST, psCls));
        helper.instructions.add(new VarInsnNode(ASTORE, 3));
        helper.instructions.add(new VarInsnNode(ALOAD, 3));
        helper.instructions.add(new JumpInsnNode(IFNULL, lNext));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new VarInsnNode(ALOAD, 3));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, owner, "registerNetworkHandlers", regDesc, false));
        helper.instructions.add(lNext);
        helper.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        helper.instructions.add(new JumpInsnNode(GOTO, lLoop));
        helper.instructions.add(lDone);
        helper.instructions.add(new FrameNode(F_CHOP, 1, null, 0, null));
        helper.instructions.add(new InsnNode(RETURN));
        cn.methods.add(helper);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhServerPlayerState(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "com/seibel/distanthorizons/core/multiplayer/server/ServerPlayerState";
        String iServerLevel = "com/seibel/distanthorizons/core/wrapperInterfaces/world/IServerLevelWrapper";
        String reqMsg = "com/seibel/distanthorizons/core/network/messages/base/RequestLevelInitMessage";
        String helperName = "oalgo$ensureServerLevelLoaded";
        String helperDesc = "(L" + iServerLevel + ";)V";

        // Locate the RequestLevelInitMessage handler lambda
        MethodNode handler = null;
        for (MethodNode mn : cn.methods) {
            if (("(L" + reqMsg + ";)V").equals(mn.desc)) {
                handler = mn;
                break;
            }
        }
        if (handler == null) {
            throw new IllegalStateException("Missing RequestLevelInitMessage handler in ServerPlayerState");
        }

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean hasCall = false;
        for (AbstractInsnNode n = handler.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && helperName.equals(mi.name)) {
                hasCall = true;
                break;
            }
        }
        if (hasHelper && hasCall) {
            return false;
        }
        if (hasHelper != hasCall) {
            throw new IllegalStateException("Partially patched ServerPlayerState");
        }

        // Anchor: invokeinterface IServerLevelWrapper.getKeyedLevelDimensionName()Ljava/lang/String;
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = handler.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && iServerLevel.equals(mi.owner)
                    && "getKeyedLevelDimensionName".equals(mi.name)
                    && "()Ljava/lang/String;".equals(mi.desc)) {
                anchor = n;
                break;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Precondition failed: getKeyedLevelDimensionName anchor not found");
        }
        if (!apply) {
            return true;
        }

        // Right before invokeinterface getKeyedLevelDimensionName, top-of-stack is the non-null IServerLevelWrapper.
        // DUP -> invokestatic oalgo$ensureServerLevelLoaded(IServerLevelWrapper)V -> leaves wrapper on stack!
        InsnList call = new InsnList();
        call.add(new InsnNode(DUP));
        call.add(new MethodInsnNode(INVOKESTATIC, owner, helperName, helperDesc, false));
        handler.instructions.insertBefore(anchor, call);

        // Helper: if (wrapper != null) { AbstractDhWorld w = SharedApi.getAbstractDhWorld(); if (w != null) w.getOrLoadLevel(wrapper); }
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lRet = new LabelNode();
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFNULL, lRet));
        helper.instructions.add(new MethodInsnNode(
                INVOKESTATIC,
                "com/seibel/distanthorizons/core/api/internal/SharedApi",
                "getAbstractDhWorld",
                "()Lcom/seibel/distanthorizons/core/world/AbstractDhWorld;",
                false));
        helper.instructions.add(new VarInsnNode(ASTORE, 1));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(IFNULL, lRet));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "com/seibel/distanthorizons/core/world/AbstractDhWorld",
                "getOrLoadLevel",
                "(Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper;)"
                        + "Lcom/seibel/distanthorizons/core/level/IDhLevel;",
                false));
        helper.instructions.add(new InsnNode(POP));
        helper.instructions.add(lRet);
        helper.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(RETURN));
        cn.methods.add(helper);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchDhNeoforgeServerProxy(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "com/seibel/distanthorizons/neoforge/NeoforgeServerProxy";
        String dimEv = "net/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerChangedDimensionEvent";
        String respawnEv = "net/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerRespawnEvent";
        String helperName = "oalgo$ensurePlayerLevelLoaded";
        String helperDesc = "(Lnet/minecraft/server/level/ServerPlayer;)V";
        String mDimName = "oalgo$playerChangedDimensionEvent";
        String mRespawnName = "oalgo$playerRespawnEvent";

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean hasDim = findMethod(cn, mDimName, "(L" + dimEv + ";)V") != null;
        boolean hasRespawn = findMethod(cn, mRespawnName, "(L" + respawnEv + ";)V") != null;
        if (hasHelper && hasDim && hasRespawn) {
            return false;
        }
        if (hasHelper || hasDim || hasRespawn) {
            throw new IllegalStateException("Partially patched NeoforgeServerProxy");
        }
        // Precondition: verify getServerLevelWrapper exists
        requireMethod(
                cn,
                "getServerLevelWrapper",
                "(Lnet/minecraft/server/level/ServerLevel;)"
                        + "Lcom/seibel/distanthorizons/common/wrappers/world/ServerLevelWrapper;");
        if (!apply) {
            return true;
        }

        // Helper: if (player == null) return; ServerLevel sl = player.level(); if (sl == null) return;
        // AbstractDhWorld w = SharedApi.getAbstractDhWorld(); if (w != null) w.getOrLoadLevel(getServerLevelWrapper(sl));
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lRet = new LabelNode();
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFNULL, lRet));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/server/level/ServerPlayer",
                "level",
                "()Lnet/minecraft/server/level/ServerLevel;",
                false));
        helper.instructions.add(new VarInsnNode(ASTORE, 1));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(IFNULL, lRet));
        helper.instructions.add(new MethodInsnNode(
                INVOKESTATIC,
                "com/seibel/distanthorizons/core/api/internal/SharedApi",
                "getAbstractDhWorld",
                "()Lcom/seibel/distanthorizons/core/world/AbstractDhWorld;",
                false));
        helper.instructions.add(new VarInsnNode(ASTORE, 2));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new JumpInsnNode(IFNULL, lRet));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                INVOKESTATIC,
                owner,
                "getServerLevelWrapper",
                "(Lnet/minecraft/server/level/ServerLevel;)"
                        + "Lcom/seibel/distanthorizons/common/wrappers/world/ServerLevelWrapper;",
                false));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "com/seibel/distanthorizons/core/world/AbstractDhWorld",
                "getOrLoadLevel",
                "(Lcom/seibel/distanthorizons/core/wrapperInterfaces/world/ILevelWrapper;)"
                        + "Lcom/seibel/distanthorizons/core/level/IDhLevel;",
                false));
        helper.instructions.add(new InsnNode(POP));
        helper.instructions.add(lRet);
        helper.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(RETURN));
        cn.methods.add(helper);

        // @SubscribeEvent public void oalgo$playerChangedDimensionEvent(PlayerChangedDimensionEvent event)
        MethodNode mDim = new MethodNode(ACC_PUBLIC, mDimName, "(L" + dimEv + ";)V", null, null);
        AnnotationVisitor av1 = mDim.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true);
        if (av1 != null) av1.visitEnd();
        mDim.instructions.add(new VarInsnNode(ALOAD, 1));
        mDim.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, dimEv, "getEntity", "()Lnet/minecraft/server/level/ServerPlayer;", false));
        mDim.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, helperName, helperDesc, false));
        mDim.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mDim);

        // @SubscribeEvent public void oalgo$playerRespawnEvent(PlayerRespawnEvent event)
        MethodNode mRespawn = new MethodNode(ACC_PUBLIC, mRespawnName, "(L" + respawnEv + ";)V", null, null);
        AnnotationVisitor av2 = mRespawn.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true);
        if (av2 != null) av2.visitEnd();
        mRespawn.instructions.add(new VarInsnNode(ALOAD, 1));
        mRespawn.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, respawnEv, "getEntity", "()Lnet/minecraft/server/level/ServerPlayer;", false));
        mRespawn.instructions.add(new MethodInsnNode(INVOKESTATIC, owner, helperName, helperDesc, false));
        mRespawn.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mRespawn);

        writeClass(path, cn);
        return true;
    }

    // =========================================================================
    // 2. Hexerei: WoodcutterRecipes pre-filter (eliminates 4.3s/7.1s stall)
    // =========================================================================
    private static boolean patchHexerei(Path dir, boolean apply) throws IOException {
        Path path = dir.resolve("net/joefoxe/hexerei/data/recipes/WoodcutterRecipes.class");
        ClassNode cn = readClass(path);
        String owner = "net/joefoxe/hexerei/data/recipes/WoodcutterRecipes";
        String helperName = "oalgo$filterWoodcutterCraftingRecipes";
        String helperDesc = "(Ljava/util/Collection;)Ljava/util/Collection;";
        MethodNode createRecipes = requireMethod(cn, "createRecipes", "(Lnet/minecraft/server/MinecraftServer;)V");

        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        boolean hasCall = false;
        for (AbstractInsnNode n = createRecipes.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && helperName.equals(mi.name)) {
                hasCall = true;
                break;
            }
        }
        if (hasHelper && hasCall) {
            return false;
        }
        if (hasHelper != hasCall) {
            throw new IllegalStateException("Partially patched WoodcutterRecipes");
        }

        // Anchor: RecipeMap.byType(RecipeType)Ljava/util/Collection;
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = createRecipes.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/item/crafting/RecipeMap".equals(mi.owner)
                    && "byType".equals(mi.name)
                    && "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;".equals(mi.desc)) {
                anchor = n;
                break;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Precondition failed: RecipeMap.byType anchor not found in WoodcutterRecipes");
        }
        if (!apply) {
            return true;
        }

        createRecipes.instructions.insert(
                anchor, new MethodInsnNode(INVOKESTATIC, owner, helperName, helperDesc, false));

        // Helper: filter to ShapedRecipes whose result matches one of the 10 wooden ItemTags
        // locals: 0=all, 1=out(ArrayList), 2=iter, 3=holder, 4=recipe, 5=stack
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lMatch = new LabelNode();
        helper.instructions.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        helper.instructions.add(new InsnNode(DUP));
        helper.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        helper.instructions.add(new VarInsnNode(ASTORE, 1));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFNULL, lEnd));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        helper.instructions.add(new VarInsnNode(ASTORE, 2));
        helper.instructions.add(lLoop);
        helper.instructions.add(new FrameNode(
                F_APPEND, 2, new Object[]{"java/util/ArrayList", "java/util/Iterator"}, 0, null));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        helper.instructions.add(new JumpInsnNode(IFEQ, lEnd));
        helper.instructions.add(new VarInsnNode(ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        helper.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        helper.instructions.add(new VarInsnNode(ASTORE, 3));
        helper.instructions.add(new VarInsnNode(ALOAD, 3));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/world/item/crafting/RecipeHolder",
                "value",
                "()Lnet/minecraft/world/item/crafting/Recipe;",
                false));
        helper.instructions.add(new VarInsnNode(ASTORE, 4));
        helper.instructions.add(new VarInsnNode(ALOAD, 4));
        helper.instructions.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/item/crafting/ShapedRecipe"));
        helper.instructions.add(new JumpInsnNode(IFEQ, lLoop));
        helper.instructions.add(new VarInsnNode(ALOAD, 4));
        helper.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/crafting/ShapedRecipe"));
        helper.instructions.add(new FieldInsnNode(
                GETFIELD,
                "net/minecraft/world/item/crafting/ShapedRecipe",
                "result",
                "Lnet/minecraft/world/item/ItemStackTemplate;"));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStackTemplate",
                "create",
                "()Lnet/minecraft/world/item/ItemStack;",
                false));
        helper.instructions.add(new VarInsnNode(ASTORE, 5));
        helper.instructions.add(new VarInsnNode(ALOAD, 5));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        helper.instructions.add(new JumpInsnNode(IFNE, lLoop));

        String[] woodTags = {
            "BOATS",
            "SIGNS",
            "WOODEN_DOORS",
            "WOODEN_TRAPDOORS",
            "WOODEN_FENCES",
            "FENCE_GATES",
            "WOODEN_PRESSURE_PLATES",
            "WOODEN_SLABS",
            "WOODEN_STAIRS",
            "WOODEN_BUTTONS"
        };
        for (String tag : woodTags) {
            helper.instructions.add(new VarInsnNode(ALOAD, 5));
            helper.instructions.add(new FieldInsnNode(
                    GETSTATIC, "net/minecraft/tags/ItemTags", tag, "Lnet/minecraft/tags/TagKey;"));
            helper.instructions.add(new MethodInsnNode(
                    INVOKEVIRTUAL,
                    "net/minecraft/world/item/ItemStack",
                    "is",
                    "(Lnet/minecraft/tags/TagKey;)Z",
                    false));
            helper.instructions.add(new JumpInsnNode(IFNE, lMatch));
        }
        helper.instructions.add(new JumpInsnNode(GOTO, lLoop));

        helper.instructions.add(lMatch);
        helper.instructions.add(new FrameNode(
                F_FULL,
                6,
                new Object[]{
                    "java/util/Collection",
                    "java/util/ArrayList",
                    "java/util/Iterator",
                    "net/minecraft/world/item/crafting/RecipeHolder",
                    "net/minecraft/world/item/crafting/Recipe",
                    "net/minecraft/world/item/ItemStack"
                },
                0,
                new Object[]{}));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new VarInsnNode(ALOAD, 3));
        helper.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        helper.instructions.add(new InsnNode(POP));
        helper.instructions.add(new JumpInsnNode(GOTO, lLoop));

        helper.instructions.add(lEnd);
        helper.instructions.add(new FrameNode(
                F_FULL,
                2,
                new Object[]{"java/util/Collection", "java/util/ArrayList"},
                0,
                new Object[]{}));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(helper);

        writeClass(path, cn);
        return true;
    }

    // =========================================================================
    // 3. JEI-Suite: Fuel fast-path + JER EnchantmentRegistry item cache
    // =========================================================================
    private static boolean patchJei(Path dir, boolean apply) throws IOException {
        boolean pending = false;
        pending |= patchJeiFuelFastPath(
                dir.resolve("mezz/jei/neoforge/platform/ItemStackHelper.class"), apply);
        pending |= patchJerEnchantmentCache(
                dir.resolve("jeresources/registry/EnchantmentRegistry.class"), apply);
        return pending;
    }

    private static boolean patchJeiFuelFastPath(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String desc =
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/crafting/RecipeType;)"
                + "Lmezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties;";
        MethodNode mn = requireMethod(cn, "getFuelProperties", desc);

        // Check if already patched: starts with ALOAD 1; GETSTATIC DataComponents.COOKING_FUEL; INVOKEVIRTUAL ItemStack.has
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "has".equals(mi.name)
                    && "(Lnet/minecraft/core/component/DataComponentType;)Z".equals(mi.desc)) {
                return false;
            }
            if (n instanceof MethodInsnNode mi && "createFuelContext".equals(mi.name)) {
                break;
            }
        }
        // Precondition: verify createFuelContext is called
        boolean sawCreateFuelContext = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "createFuelContext".equals(mi.name)) {
                sawCreateFuelContext = true;
                break;
            }
        }
        if (!sawCreateFuelContext) {
            throw new IllegalStateException("Precondition failed: ItemStackHelper.getFuelProperties missing createFuelContext");
        }
        if (!apply) {
            return true;
        }

        InsnList guard = new InsnList();
        LabelNode lHasFuel = new LabelNode();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new FieldInsnNode(
                GETSTATIC,
                "net/minecraft/core/component/DataComponents",
                "COOKING_FUEL",
                "Lnet/minecraft/core/component/DataComponentType;"));
        guard.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/world/item/ItemStack",
                "has",
                "(Lnet/minecraft/core/component/DataComponentType;)Z",
                false));
        guard.add(new JumpInsnNode(IFNE, lHasFuel));
        guard.add(new FieldInsnNode(
                GETSTATIC,
                "mezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties",
                "EMPTY",
                "Lmezz/jei/common/platform/IPlatformItemStackHelper$FuelProperties;"));
        guard.add(new InsnNode(ARETURN));
        guard.add(lHasFuel);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(guard);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchJerEnchantmentCache(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "jeresources/registry/EnchantmentRegistry";
        String fieldName = "oalgo$itemCache";
        String helperName = "oalgo$computeEnchantments";
        String helperDesc = "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Set;";
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        MethodNode getEnch = requireMethod(cn, "getEnchantments", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Set;");
        MethodNode removeAll = requireMethod(cn, "removeAll", "([Ljava/lang/String;)V");

        boolean hasField = findField(cn, fieldName) != null;
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;
        if (hasField && hasHelper) {
            return false;
        }
        if (hasField != hasHelper) {
            throw new IllegalStateException("Partially patched JER EnchantmentRegistry");
        }
        if (!apply) {
            return true;
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, fieldName, "Ljava/util/Map;", null, null));

        // Initialize oalgo$itemCache = new IdentityHashMap() right after super.<init>() in ctor
        AbstractInsnNode superInit = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && "java/lang/Object".equals(mi.owner)
                    && "<init>".equals(mi.name)) {
                superInit = n;
                break;
            }
        }
        if (superInit == null) {
            throw new IllegalStateException("Precondition failed: EnchantmentRegistry.<init> missing Object.<init>");
        }
        InsnList initCache = new InsnList();
        initCache.add(new VarInsnNode(ALOAD, 0));
        initCache.add(new TypeInsnNode(NEW, "java/util/IdentityHashMap"));
        initCache.add(new InsnNode(DUP));
        initCache.add(new MethodInsnNode(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        initCache.add(new FieldInsnNode(PUTFIELD, owner, fieldName, "Ljava/util/Map;"));
        ctor.instructions.insert(superInit, initCache);

        // Clear cache at start of removeAll(String[])
        InsnList clearInsns = new InsnList();
        clearInsns.add(new VarInsnNode(ALOAD, 0));
        clearInsns.add(new FieldInsnNode(GETFIELD, owner, fieldName, "Ljava/util/Map;"));
        clearInsns.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        removeAll.instructions.insert(clearInsns);

        // Move original getEnchantments body into private oalgo$computeEnchantments(ItemStack)Set
        MethodNode compute = new MethodNode(ACC_PRIVATE, helperName, helperDesc, null, null);
        compute.instructions = getEnch.instructions;
        compute.tryCatchBlocks = getEnch.tryCatchBlocks;
        compute.maxLocals = getEnch.maxLocals;
        compute.maxStack = getEnch.maxStack;
        cn.methods.add(compute);

        // Replace getEnchantments(ItemStack) with IdentityHashMap<Item, Set> cache wrapper
        // locals: 0=this, 1=stack, 2=item, 3=cached/res
        getEnch.instructions = new InsnList();
        getEnch.tryCatchBlocks = new java.util.ArrayList<>();
        getEnch.localVariables = null;
        LabelNode lMiss = new LabelNode();
        LabelNode lStore = new LabelNode();
        getEnch.instructions.add(new VarInsnNode(ALOAD, 1));
        getEnch.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        getEnch.instructions.add(new VarInsnNode(ASTORE, 2));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 0));
        getEnch.instructions.add(new FieldInsnNode(GETFIELD, owner, fieldName, "Ljava/util/Map;"));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 2));
        getEnch.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        getEnch.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/Set"));
        getEnch.instructions.add(new VarInsnNode(ASTORE, 3));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 3));
        getEnch.instructions.add(new JumpInsnNode(IFNULL, lMiss));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 3));
        getEnch.instructions.add(new InsnNode(ARETURN));
        getEnch.instructions.add(lMiss);
        getEnch.instructions.add(new FrameNode(
                F_APPEND, 2, new Object[]{"net/minecraft/world/item/Item", "java/util/Set"}, 0, null));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 0));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 1));
        getEnch.instructions.add(new MethodInsnNode(INVOKESPECIAL, owner, helperName, helperDesc, false));
        getEnch.instructions.add(new VarInsnNode(ASTORE, 3));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 3));
        getEnch.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        getEnch.instructions.add(new JumpInsnNode(IFEQ, lStore));
        getEnch.instructions.add(new MethodInsnNode(
                INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        getEnch.instructions.add(new VarInsnNode(ASTORE, 3));
        getEnch.instructions.add(lStore);
        getEnch.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 0));
        getEnch.instructions.add(new FieldInsnNode(GETFIELD, owner, fieldName, "Ljava/util/Map;"));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 2));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 3));
        getEnch.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        getEnch.instructions.add(new InsnNode(POP));
        getEnch.instructions.add(new VarInsnNode(ALOAD, 3));
        getEnch.instructions.add(new InsnNode(ARETURN));

        writeClass(path, cn);
        return true;
    }

    // =========================================================================
    // 4. Malum: JEIHandler + HiddenRecipeSet (2.21s -> <80ms)
    // =========================================================================
    private static boolean patchMalum(Path dir, boolean apply) throws IOException {
        boolean pending = false;
        pending |= patchMalumHiddenRecipeSet(
                dir.resolve("com/sammy/malum/compat/jei/HiddenRecipeSet.class"), apply);
        pending |= patchMalumJeiHandler(
                dir.resolve("com/sammy/malum/compat/jei/JEIHandler.class"), apply);
        return pending;
    }

    private static boolean patchMalumHiddenRecipeSet(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "com/sammy/malum/compat/jei/HiddenRecipeSet";
        String clearName = "oalgo$clearFocusCache";

        MethodNode unhide = requireMethod(
                cn, "unhidePreviouslyHiddenRecipes", "(Lmezz/jei/api/recipe/IRecipeManager;)V");
        MethodNode scan = requireMethod(
                cn,
                "scanAndHideRecipes",
                "(Lmezz/jei/api/recipe/IRecipeManager;Lmezz/jei/api/recipe/IFocusFactory;Ljava/util/Collection;)V");

        boolean hasClear = findMethod(cn, clearName, "()V") != null;
        boolean hasCacheField = findField(cn, "oalgo$lastFocuses") != null;
        if (hasClear && hasCacheField) {
            return false;
        }
        if (hasClear != hasCacheField) {
            throw new IllegalStateException("Partially patched Malum HiddenRecipeSet");
        }

        // Precondition anchors in scanAndHideRecipes:
        // 1) astore 4 (List<IFocus<?>> focuses) right before aload 1; aload 0; getfield recipeType
        // 2) invokeinterface IRecipeManager.hideRecipes
        AbstractInsnNode astore4 = null;
        AbstractInsnNode hideCall = null;
        for (AbstractInsnNode n = scan.instructions.getFirst(); n != null; n = n.getNext()) {
            if (astore4 == null && n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 4) {
                astore4 = n;
            }
            if (n instanceof MethodInsnNode mi
                    && "mezz/jei/api/recipe/IRecipeManager".equals(mi.owner)
                    && "hideRecipes".equals(mi.name)) {
                hideCall = n;
            }
        }
        if (astore4 == null || hideCall == null) {
            throw new IllegalStateException("Precondition failed: HiddenRecipeSet.scanAndHideRecipes anchors missing");
        }
        if (!apply) {
            return true;
        }

        // Static focus cache fields (shared within a single hideRecipes pass, cleared right after)
        cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC, "oalgo$lastFactory", "Lmezz/jei/api/recipe/IFocusFactory;", null, null));
        cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC, "oalgo$lastTags", "Ljava/util/Collection;", null, null));
        cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC, "oalgo$lastFocuses", "Ljava/util/List;", null, null));

        // 1. unhidePreviouslyHiddenRecipes: early return if hiddenRecipes.isEmpty()
        InsnList unhideGuard = new InsnList();
        LabelNode lDoUnhide = new LabelNode();
        unhideGuard.add(new VarInsnNode(ALOAD, 0));
        unhideGuard.add(new FieldInsnNode(GETFIELD, owner, "hiddenRecipes", "Ljava/util/Set;"));
        unhideGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        unhideGuard.add(new JumpInsnNode(IFEQ, lDoUnhide));
        unhideGuard.add(new InsnNode(RETURN));
        unhideGuard.add(lDoUnhide);
        unhideGuard.add(new FrameNode(F_SAME, 0, null, 0, null));
        unhide.instructions.insert(unhideGuard);

        // 2. scanAndHideRecipes:
        //    At entry: if (focusFactory == oalgo$lastFactory && tags == oalgo$lastTags && oalgo$lastFocuses != null) {
        //        focuses = oalgo$lastFocuses; goto lHaveFocuses;
        //    }
        //    After astore 4: store cache fields, label lHaveFocuses (with F_APPEND [List]), if (focuses.isEmpty()) return;
        LabelNode lBuild = new LabelNode();
        LabelNode lHaveFocuses = new LabelNode();
        InsnList cacheCheck = new InsnList();
        cacheCheck.add(new VarInsnNode(ALOAD, 2));
        cacheCheck.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$lastFactory", "Lmezz/jei/api/recipe/IFocusFactory;"));
        cacheCheck.add(new JumpInsnNode(IF_ACMPNE, lBuild));
        cacheCheck.add(new VarInsnNode(ALOAD, 3));
        cacheCheck.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$lastTags", "Ljava/util/Collection;"));
        cacheCheck.add(new JumpInsnNode(IF_ACMPNE, lBuild));
        cacheCheck.add(new FieldInsnNode(GETSTATIC, owner, "oalgo$lastFocuses", "Ljava/util/List;"));
        cacheCheck.add(new InsnNode(DUP));
        cacheCheck.add(new VarInsnNode(ASTORE, 4));
        cacheCheck.add(new JumpInsnNode(IFNONNULL, lHaveFocuses));
        cacheCheck.add(lBuild);
        cacheCheck.add(new FrameNode(F_SAME, 0, null, 0, null));
        scan.instructions.insert(cacheCheck);

        InsnList afterBuild = new InsnList();
        LabelNode lLookup = new LabelNode();
        afterBuild.add(new VarInsnNode(ALOAD, 2));
        afterBuild.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$lastFactory", "Lmezz/jei/api/recipe/IFocusFactory;"));
        afterBuild.add(new VarInsnNode(ALOAD, 3));
        afterBuild.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$lastTags", "Ljava/util/Collection;"));
        afterBuild.add(new VarInsnNode(ALOAD, 4));
        afterBuild.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$lastFocuses", "Ljava/util/List;"));
        afterBuild.add(lHaveFocuses);
        afterBuild.add(new FrameNode(F_APPEND, 1, new Object[]{"java/util/List"}, 0, null));
        afterBuild.add(new VarInsnNode(ALOAD, 4));
        afterBuild.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        afterBuild.add(new JumpInsnNode(IFEQ, lLookup));
        afterBuild.add(new InsnNode(RETURN));
        afterBuild.add(lLookup);
        afterBuild.add(new FrameNode(F_SAME, 0, null, 0, null));
        scan.instructions.insert(astore4, afterBuild);

        // 3. Before recipeManager.hideRecipes(...) in scanAndHideRecipes:
        //    Walk back 5 insns (aload 1, aload 0, getfield recipeType, aload 0, getfield hiddenRecipes)
        AbstractInsnNode hideStart = hideCall;
        int steps = 0;
        while (hideStart != null && steps < 5) {
            hideStart = hideStart.getPrevious();
            if (hideStart != null && hideStart.getOpcode() >= 0) {
                steps++;
            }
        }
        if (!(hideStart instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 1)) {
            throw new IllegalStateException("Unexpected insn sequence before hideRecipes in HiddenRecipeSet");
        }
        InsnList emptyGuard = new InsnList();
        LabelNode lDoHide = new LabelNode();
        emptyGuard.add(new VarInsnNode(ALOAD, 0));
        emptyGuard.add(new FieldInsnNode(GETFIELD, owner, "hiddenRecipes", "Ljava/util/Set;"));
        emptyGuard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        emptyGuard.add(new JumpInsnNode(IFEQ, lDoHide));
        emptyGuard.add(new InsnNode(RETURN));
        emptyGuard.add(lDoHide);
        emptyGuard.add(new FrameNode(F_SAME, 0, null, 0, null));
        scan.instructions.insertBefore(hideStart, emptyGuard);

        // 4. public static void oalgo$clearFocusCache()
        MethodNode clear = new MethodNode(ACC_PUBLIC | ACC_STATIC, clearName, "()V", null, null);
        clear.instructions.add(new InsnNode(ACONST_NULL));
        clear.instructions.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$lastFactory", "Lmezz/jei/api/recipe/IFocusFactory;"));
        clear.instructions.add(new InsnNode(ACONST_NULL));
        clear.instructions.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$lastTags", "Ljava/util/Collection;"));
        clear.instructions.add(new InsnNode(ACONST_NULL));
        clear.instructions.add(new FieldInsnNode(PUTSTATIC, owner, "oalgo$lastFocuses", "Ljava/util/List;"));
        clear.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clear);

        writeClass(path, cn);
        return true;
    }

    private static boolean patchMalumJeiHandler(Path path, boolean apply) throws IOException {
        ClassNode cn = readClass(path);
        String owner = "com/sammy/malum/compat/jei/JEIHandler";
        String hiddenSetOwner = "com/sammy/malum/compat/jei/HiddenRecipeSet";
        String collectName = "oalgo$collectHiddenItems";
        String collectDesc = "(Ljava/util/List;)Ljava/util/Set;";
        String checkName = "oalgo$isHiddenStackFast";
        String checkDesc = "(Lnet/minecraft/world/item/ItemStack;Ljava/util/Set;)Z";

        MethodNode hideItems = requireMethod(
                cn, "hideItems", "(Lmezz/jei/api/runtime/IJeiRuntime;Ljava/util/List;)V");
        MethodNode hideRecipes = requireMethod(
                cn, "hideRecipes", "(Lmezz/jei/api/runtime/IJeiRuntime;Ljava/util/List;)V");

        boolean hasCollect = findMethod(cn, collectName, collectDesc) != null;
        boolean hasCheck = findMethod(cn, checkName, checkDesc) != null;
        if (hasCollect && hasCheck) {
            return false;
        }
        if (hasCollect != hasCheck) {
            throw new IllegalStateException("Partially patched Malum JEIHandler");
        }

        // Precondition anchors:
        // 1) In hideItems: invokestatic HiddenTagHandler.isHiddenItem(ItemStack)Z
        //    and getAllIngredients call (local 4 = Collection, local 5 = Iterator, local 6 = ItemStack)
        AbstractInsnNode getAllCall = null;
        AbstractInsnNode isHiddenCall = null;
        for (AbstractInsnNode n = hideItems.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getAllIngredients".equals(mi.name)) {
                getAllCall = n;
            }
            if (n instanceof MethodInsnNode mi
                    && "com/sammy/malum/core/handlers/hiding/HiddenTagHandler".equals(mi.owner)
                    && "isHiddenItem".equals(mi.name)
                    && "(Lnet/minecraft/world/item/ItemStack;)Z".equals(mi.desc)) {
                isHiddenCall = n;
            }
        }
        AbstractInsnNode hideRecipesRet = null;
        for (AbstractInsnNode n = hideRecipes.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                hideRecipesRet = n;
            }
        }
        if (getAllCall == null || isHiddenCall == null || hideRecipesRet == null) {
            throw new IllegalStateException("Precondition failed: Malum JEIHandler anchors missing");
        }
        if (!apply) {
            return true;
        }

        // Store precomputed hidden item set in a fresh local slot (maxLocals) right before getAllIngredients
        // Actually even simpler without touching existing frame locals inside hideItems:
        // store in a private static volatile Set oalgo$activeTagItems cleared in a finally-like block?
        // No! We don't even need a try/finally if we pass a field cleared right after the loop — AND
        // zero existing FrameNodes inside hideItems need to be modified!
        String fieldName = "oalgo$activeTagItems";
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, fieldName, "Ljava/util/Set;", null, null));

        // Before getAllIngredients: oalgo$activeTagItems = oalgo$collectHiddenItems(tags);
        // Find the aload_3 right before getAllIngredients
        AbstractInsnNode beforeGetAll = getAllCall;
        while (beforeGetAll != null) {
            beforeGetAll = beforeGetAll.getPrevious();
            if (beforeGetAll instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 3) {
                break;
            }
        }
        if (beforeGetAll == null) {
            throw new IllegalStateException("Could not find aload_3 before getAllIngredients");
        }
        InsnList prepSet = new InsnList();
        prepSet.add(new VarInsnNode(ALOAD, 2));
        prepSet.add(new MethodInsnNode(INVOKESTATIC, owner, collectName, collectDesc, false));
        prepSet.add(new FieldInsnNode(PUTSTATIC, owner, fieldName, "Ljava/util/Set;"));
        hideItems.instructions.insertBefore(beforeGetAll, prepSet);

        // Replace HiddenTagHandler.isHiddenItem(stack) with oalgo$isHiddenStackFast(stack, oalgo$activeTagItems)
        InsnList fastCall = new InsnList();
        fastCall.add(new FieldInsnNode(GETSTATIC, owner, fieldName, "Ljava/util/Set;"));
        fastCall.add(new MethodInsnNode(INVOKESTATIC, owner, checkName, checkDesc, false));
        hideItems.instructions.insertBefore(isHiddenCall, fastCall);
        hideItems.instructions.remove(isHiddenCall);

        // Clear oalgo$activeTagItems before every RETURN in hideItems
        for (ListIterator<AbstractInsnNode> it = hideItems.instructions.iterator(); it.hasNext(); ) {
            AbstractInsnNode n = it.next();
            if (n.getOpcode() == RETURN) {
                InsnList clr = new InsnList();
                clr.add(new InsnNode(ACONST_NULL));
                clr.add(new FieldInsnNode(PUTSTATIC, owner, fieldName, "Ljava/util/Set;"));
                hideItems.instructions.insertBefore(n, clr);
            }
        }

        // Clear HiddenRecipeSet focus cache at the end of hideRecipes
        hideRecipes.instructions.insertBefore(
                hideRecipesRet,
                new MethodInsnNode(INVOKESTATIC, hiddenSetOwner, "oalgo$clearFocusCache", "()V", false));

        // Helper 1: oalgo$collectHiddenItems(List<TagKey<Item>> tags) -> IdentityHashMap-backed Set<Item>
        // locals: 0=tags, 1=set, 2=tagIter, 3=opt, 4=holderIter
        MethodNode collect = new MethodNode(ACC_PRIVATE | ACC_STATIC, collectName, collectDesc, null, null);
        LabelNode lOuter = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lDone = new LabelNode();
        collect.instructions.add(new TypeInsnNode(NEW, "java/util/IdentityHashMap"));
        collect.instructions.add(new InsnNode(DUP));
        collect.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        collect.instructions.add(new MethodInsnNode(
                INVOKESTATIC, "java/util/Collections", "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
        collect.instructions.add(new VarInsnNode(ASTORE, 1));
        collect.instructions.add(new VarInsnNode(ALOAD, 0));
        collect.instructions.add(new JumpInsnNode(IFNULL, lDone));
        collect.instructions.add(new VarInsnNode(ALOAD, 0));
        collect.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        collect.instructions.add(new VarInsnNode(ASTORE, 2));
        collect.instructions.add(lOuter);
        collect.instructions.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/util/List", "java/util/Set", "java/util/Iterator"},
                0,
                new Object[]{}));
        collect.instructions.add(new VarInsnNode(ALOAD, 2));
        collect.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        collect.instructions.add(new JumpInsnNode(IFEQ, lDone));
        collect.instructions.add(new FieldInsnNode(
                GETSTATIC,
                "net/minecraft/core/registries/BuiltInRegistries",
                "ITEM",
                "Lnet/minecraft/core/DefaultedRegistry;"));
        collect.instructions.add(new VarInsnNode(ALOAD, 2));
        collect.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        collect.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/tags/TagKey"));
        collect.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE,
                "net/minecraft/core/DefaultedRegistry",
                "get",
                "(Lnet/minecraft/tags/TagKey;)Ljava/util/Optional;",
                true));
        collect.instructions.add(new VarInsnNode(ASTORE, 3));
        collect.instructions.add(new VarInsnNode(ALOAD, 3));
        collect.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        collect.instructions.add(new JumpInsnNode(IFEQ, lOuter));
        collect.instructions.add(new VarInsnNode(ALOAD, 3));
        collect.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        collect.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/HolderSet"));
        collect.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "net/minecraft/core/HolderSet", "iterator", "()Ljava/util/Iterator;", true));
        collect.instructions.add(new VarInsnNode(ASTORE, 4));
        collect.instructions.add(lInner);
        collect.instructions.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{
                    "java/util/List", "java/util/Set", "java/util/Iterator", "java/util/Optional", "java/util/Iterator"
                },
                0,
                new Object[]{}));
        collect.instructions.add(new VarInsnNode(ALOAD, 4));
        collect.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        collect.instructions.add(new JumpInsnNode(IFEQ, lOuter));
        collect.instructions.add(new VarInsnNode(ALOAD, 1));
        collect.instructions.add(new VarInsnNode(ALOAD, 4));
        collect.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        collect.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/Holder"));
        collect.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        collect.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        collect.instructions.add(new InsnNode(POP));
        collect.instructions.add(new JumpInsnNode(GOTO, lInner));
        collect.instructions.add(lDone);
        collect.instructions.add(new FrameNode(
                F_FULL, 2, new Object[]{"java/util/List", "java/util/Set"}, 0, new Object[]{}));
        collect.instructions.add(new VarInsnNode(ALOAD, 1));
        collect.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(collect);

        // Helper 2: oalgo$isHiddenStackFast(ItemStack stack, Set<Item> hiddenItems)
        // If stack.getItem() instanceof GeasItem -> delegate to HiddenTagHandler.isHiddenItem(stack)
        // Else return hiddenItems != null && hiddenItems.contains(stack.getItem())
        MethodNode check = new MethodNode(ACC_PRIVATE | ACC_STATIC, checkName, checkDesc, null, null);
        LabelNode lNotGeas = new LabelNode();
        LabelNode lFalse = new LabelNode();
        check.instructions.add(new VarInsnNode(ALOAD, 0));
        check.instructions.add(new MethodInsnNode(
                INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        check.instructions.add(new VarInsnNode(ASTORE, 2));
        check.instructions.add(new VarInsnNode(ALOAD, 2));
        check.instructions.add(new TypeInsnNode(INSTANCEOF, "com/sammy/malum/common/item/GeasItem"));
        check.instructions.add(new JumpInsnNode(IFEQ, lNotGeas));
        check.instructions.add(new VarInsnNode(ALOAD, 0));
        check.instructions.add(new MethodInsnNode(
                INVOKESTATIC,
                "com/sammy/malum/core/handlers/hiding/HiddenTagHandler",
                "isHiddenItem",
                "(Lnet/minecraft/world/item/ItemStack;)Z",
                false));
        check.instructions.add(new InsnNode(IRETURN));
        check.instructions.add(lNotGeas);
        check.instructions.add(new FrameNode(F_APPEND, 1, new Object[]{"net/minecraft/world/item/Item"}, 0, null));
        check.instructions.add(new VarInsnNode(ALOAD, 1));
        check.instructions.add(new JumpInsnNode(IFNULL, lFalse));
        check.instructions.add(new VarInsnNode(ALOAD, 1));
        check.instructions.add(new VarInsnNode(ALOAD, 2));
        check.instructions.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        check.instructions.add(new InsnNode(IRETURN));
        check.instructions.add(lFalse);
        check.instructions.add(new FrameNode(F_SAME, 0, null, 0, null));
        check.instructions.add(new InsnNode(ICONST_0));
        check.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(check);

        writeClass(path, cn);
        return true;
    }

    // =========================================================================
    // 5. AE2-Suite: AppliedTaCZ WorkbenchUpgradeRecipeEvents dedup
    // =========================================================================
    private static boolean patchAe2(Path dir, boolean apply) throws IOException {
        Path path = dir.resolve("me/myogoo/appliedtacz/event/WorkbenchUpgradeRecipeEvents.class");
        ClassNode cn = readClass(path);
        String owner = "me/myogoo/appliedtacz/event/WorkbenchUpgradeRecipeEvents";
        String fieldName = "oalgo$lastPatchedManager";
        String rmDesc = "Lnet/minecraft/world/item/crafting/RecipeManager;";

        MethodNode onStarted = requireMethod(
                cn, "onServerStarted", "(Lnet/neoforged/neoforge/event/server/ServerStartedEvent;)V");
        MethodNode replace = requireMethod(
                cn, "replaceWorkbenchUpgradeRecipes", "(Lnet/minecraft/server/MinecraftServer;)V");

        if (findField(cn, fieldName) != null) {
            return false;
        }
        // Precondition: verify finalizeRecipeLoading is called inside replaceWorkbenchUpgradeRecipes
        AbstractInsnNode finalizeCall = null;
        for (AbstractInsnNode n = replace.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/item/crafting/RecipeManager".equals(mi.owner)
                    && "finalizeRecipeLoading".equals(mi.name)) {
                finalizeCall = n;
                break;
            }
        }
        if (finalizeCall == null) {
            throw new IllegalStateException(
                    "Precondition failed: WorkbenchUpgradeRecipeEvents missing finalizeRecipeLoading");
        }
        if (!apply) {
            return true;
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, fieldName, rmDesc, null, null));

        // Guard onServerStarted: if (event.getServer().getRecipeManager() == oalgo$lastPatchedManager) return;
        InsnList guard = new InsnList();
        LabelNode lRun = new LabelNode();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/neoforged/neoforge/event/server/ServerStartedEvent",
                "getServer",
                "()Lnet/minecraft/server/MinecraftServer;",
                false));
        guard.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/minecraft/server/MinecraftServer",
                "getRecipeManager",
                "()" + rmDesc,
                false));
        guard.add(new FieldInsnNode(GETSTATIC, owner, fieldName, rmDesc));
        guard.add(new JumpInsnNode(IF_ACMPNE, lRun));
        guard.add(new InsnNode(RETURN));
        guard.add(lRun);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        onStarted.instructions.insert(guard);

        // After finalizeRecipeLoading in replaceWorkbenchUpgradeRecipes: oalgo$lastPatchedManager = recipeManager (local 1)
        InsnList record = new InsnList();
        record.add(new VarInsnNode(ALOAD, 1));
        record.add(new FieldInsnNode(PUTSTATIC, owner, fieldName, rmDesc));
        replace.instructions.insert(finalizeCall, record);

        writeClass(path, cn);
        return true;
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
        repo_root.parent / "_build" / "gradle-9.4.1" / "lib",
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    needed = ("asm-9.", "asm-tree-9.")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar"), reverse=True):
            name = p.name
            if "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    found[prefix] = p
        if len(found) == len(needed):
            break
    if len(found) != len(needed):
        raise RuntimeError("OW2 ASM 9.x jars (asm, asm-tree) not found. Set OALGO_ASM_CP.")
    return [found[k] for k in needed]


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for env_key in ("OALGO_JDK25", "JAVA_HOME"):
        val = os.environ.get(env_key, "").strip()
        if val:
            cand = pathlib.Path(val) / "bin" / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"JDK tool '{name}' not found on PATH / JAVA_HOME / OALGO_JDK25.")


def rewrite_jar_deterministic(
    jar_path: pathlib.Path, replacements: dict[str, bytes]
) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for zi in entries:
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=ZIP_DT)
                    if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                        out_zi.compress_type = zipfile.ZIP_STORED
                    else:
                        out_zi.compress_type = zipfile.ZIP_DEFLATED
                    out_zi.external_attr = zi.external_attr
                    zout.writestr(out_zi, data)
        os.replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)


def run_target(mode: str, target: str, jar_path: pathlib.Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    classes = TARGET_CLASSES[target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [c for c in classes if c not in names]
        if missing:
            print(
                f"ERROR [{target}]: {jar_path.name} missing required classes: {missing}",
                file=sys.stderr,
            )
            return 2
        extracted: dict[str, bytes] = {c: zf.read(c) for c in classes}

    asm_jars = find_asm_jars()
    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp_asm = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_perf_asm_") as td:
        work = pathlib.Path(td)
        src_dir = work / "src"
        bin_dir = work / "bin"
        cls_dir = work / "classes"
        src_dir.mkdir()
        bin_dir.mkdir()
        cls_dir.mkdir()

        java_file = src_dir / "PerfAsmPatcher.java"
        java_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")

        for rel, raw in extracted.items():
            out_p = cls_dir / rel
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(raw)

        c_res = subprocess.run(
            [javac, "-cp", cp_asm, "-d", str(bin_dir), str(java_file)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(c_res.stdout, file=sys.stderr)
            print(c_res.stderr, file=sys.stderr)
            return 2

        run_cp = cp_asm + os.pathsep + str(bin_dir)
        r_res = subprocess.run(
            [java, "-cp", run_cp, "PerfAsmPatcher", mode, target, str(cls_dir)],
            capture_output=True,
            text=True,
        )
        if r_res.stdout:
            print(r_res.stdout, end="")
        if r_res.stderr:
            print(r_res.stderr, end="", file=sys.stderr)

        if r_res.returncode not in (0, 1):
            return 2
        if mode == "check":
            status = "pending" if r_res.returncode == 1 else "up-to-date"
            print(f"[{target}] {jar_path.name}: {status}")
            return r_res.returncode

        replacements: dict[str, bytes] = {}
        changed = 0
        for rel in classes:
            new_bytes = (cls_dir / rel).read_bytes()
            if new_bytes != extracted[rel]:
                replacements[rel] = new_bytes
                changed += 1
        if replacements:
            rewrite_jar_deterministic(jar_path, replacements)
            print(f"[{target}] {jar_path.name}: patched {changed}/{len(classes)} class(es)")
        else:
            print(f"[{target}] {jar_path.name}: already up-to-date")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic ASM 9.x patcher for DH lazy-dim init, Hexerei, JEI, Malum, and AE2 startup perf."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error.")
    mode.add_argument("--apply", action="store_true", help="Apply patches deterministically in-place.")
    parser.add_argument(
        "--target",
        required=True,
        choices=sorted(TARGET_CLASSES.keys()),
        help="Which JAR patch set to run.",
    )
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR.")
    args = parser.parse_args()
    try:
        return run_target("apply" if args.apply else "check", args.target, args.jar)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
