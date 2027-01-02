#!/usr/bin/env python3
"""Deterministic, idempotent ASM bytecode patcher for Iceberg-Suite-26.4.jar.

Fixes P1 ClassCastException in Iceberg's EntityCollector when probing items
(e.g. alexsmobs:shattered_dimensional_carver and any item calling
Player.startUsingItem / casting Level to ServerLevel):
  Unable to collect entities from "...": class com.anthonyhilyard.iceberg.util.EntityCollector
  cannot be cast to class net.minecraft.server.level.ServerLevel

Root cause:
  1. `EntityCollector` extends `net.minecraft.world.level.Level` with
     `isClientSide = false` (required so entity-spawning items like BoatItem
     and HangingEntityItem enter their `!level.isClientSide()` branch and call
     `addFreshEntity`), and instantiates an anonymous dummy player
     `EntityCollector$2 extends Player` bound to that fake level.
  2. In MC 26.4, `LivingEntity.startUsingItem(InteractionHand)` and
     `LivingEntity.take(Entity, int)` assume `!this.level().isClientSide()`
     implies `this.level()` is a `ServerLevel` and perform an unguarded cast
     `(ServerLevel) this.level()`, throwing `ClassCastException` on every
     probed item that calls `player.startUsingItem(...)` (including
     `alexsmobs:shattered_dimensional_carver`, bows, shields, tridents, etc.).
  3. Similarly, modded items whose `Item.use(...)` or `Item.useOn(...)` cast
     `Level` directly to `ServerLevel`/`ClientLevel` (or `Player` to
     `ServerPlayer`/`LocalPlayer`) abort remaining probes in
     `EntityCollector.collectEntitiesFromItem(...)`, leave `blockState` dirty
     as RAIL/STONE when `useOn(...)` throws, and log noisy `INFO` lines.
  4. `EntityCollector` overrides `getBlockState(BlockPos)` to return its fake
     `blockState` but did not override `getFluidState(BlockPos)`, causing
     `Level.clip(...)` (used by `ItemDimensionalCarver.rayTracePortal`) to
     query chunks from the wrapped real level.

Fix (surgical, zero-frame-mutation on existing methods):
  1. `com/anthonyhilyard/iceberg/util/EntityCollector$2.class`:
     - Override `startUsingItem(InteractionHand)` to delegate to `super` only
       when `this.level() instanceof ServerLevel`, otherwise updating
       `useItem`, `useItemRemaining`, and `setLivingEntityFlag` safely without
       casting to `ServerLevel`.
     - Override `take(Entity, int)` to delegate to `super` only when
       `this.level() instanceof ServerLevel`.
  2. `com/anthonyhilyard/iceberg/util/EntityCollector.class`:
     - Override `getFluidState(BlockPos)` to return `this.blockState.getFluidState()`.
     - Add `oalgo$safeUse(...)` and `oalgo$safeUseOn(...)` helpers catching
       `ClassCastException` and returning `InteractionResult.PASS`, and retarget
       the 1 `ItemStack.use` and 2 `ItemStack.useOn` call sites in
       `collectEntitiesFromItem(...)` so probes never abort or leak `blockState`.
     - Add `oalgo$logCollectFailure(ItemStack, Exception)` routing any residual
       `ClassCastException` to `LOGGER.debug(...)` (preserving `LOGGER.info(...)`
       for non-CCE exceptions) and retarget the catch handler in
       `collectEntitiesFromItem(...)`.

ASM / JAR invariants:
  - Uses `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)`
    ONLY (NEVER `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Added methods are compiled by Temurin `javac` so StackMapTable frames are exact.
  - Verified with `CheckClassAdapter`, `BasicVerifier`, `major <= 69`, and binary
    duplicate `(name, desc)` member checks.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` on nested JARs.

Usage:
  python port/tools/patch_iceberg_entitycollector_26_4.py --check <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_iceberg_entitycollector_26_4.py --apply <jar_or_mods_dir> [--asm-dir DIR]
  python port/tools/patch_iceberg_entitycollector_26_4.py --self-test <jar_or_mods_dir> [--asm-dir DIR]

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / precondition mismatch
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "Iceberg-Suite-26.4.jar"
COLLECTOR_CLASS = "com/anthonyhilyard/iceberg/util/EntityCollector.class"
DUMMY_PLAYER_CLASS = "com/anthonyhilyard/iceberg/util/EntityCollector$2.class"

STUB_SOURCES: dict[str, str] = {
    "org/apache/logging/log4j/Logger.java": r"""
package org.apache.logging.log4j;
public interface Logger {
    void debug(String message, Object p0, Object p1);
    void info(String message, Object p0, Object p1);
}
""",
    "com/anthonyhilyard/iceberg/Iceberg.java": r"""
package com.anthonyhilyard.iceberg;
import org.apache.logging.log4j.Logger;
public final class Iceberg {
    public static final Logger LOGGER = null;
}
""",
    "net/minecraft/core/BlockPos.java": r"""
package net.minecraft.core;
public class BlockPos {}
""",
    "net/minecraft/network/chat/Component.java": r"""
package net.minecraft.network.chat;
public interface Component {
    String getString();
}
""",
    "net/minecraft/world/InteractionHand.java": r"""
package net.minecraft.world;
public enum InteractionHand {
    MAIN_HAND,
    OFF_HAND
}
""",
    "net/minecraft/world/InteractionResult.java": r"""
package net.minecraft.world;
public interface InteractionResult {
    final class Pass implements InteractionResult {}
    Pass PASS = new Pass();
}
""",
    "net/minecraft/world/level/material/FluidState.java": r"""
package net.minecraft.world.level.material;
public class FluidState {}
""",
    "net/minecraft/world/level/block/state/BlockBehaviour.java": r"""
package net.minecraft.world.level.block.state;
import net.minecraft.world.level.material.FluidState;
public abstract class BlockBehaviour {
    public static abstract class BlockStateBase {
        public FluidState getFluidState() { return null; }
    }
}
""",
    "net/minecraft/world/level/block/state/BlockState.java": r"""
package net.minecraft.world.level.block.state;
public class BlockState extends BlockBehaviour.BlockStateBase {}
""",
    "net/minecraft/world/level/Level.java": r"""
package net.minecraft.world.level;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.material.FluidState;
public abstract class Level {
    public FluidState getFluidState(BlockPos pos) { return null; }
}
""",
    "net/minecraft/server/level/ServerLevel.java": r"""
package net.minecraft.server.level;
import net.minecraft.world.level.Level;
public class ServerLevel extends Level {}
""",
    "net/minecraft/world/item/Item.java": r"""
package net.minecraft.world.item;
import net.minecraft.network.chat.Component;
public class Item {
    public Component getName(ItemStack stack) { return null; }
}
""",
    "net/minecraft/world/item/context/UseOnContext.java": r"""
package net.minecraft.world.item.context;
public class UseOnContext {}
""",
    "net/minecraft/world/item/ItemStack.java": r"""
package net.minecraft.world.item;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.Level;
public class ItemStack {
    public Item getItem() { return null; }
    public boolean isEmpty() { return false; }
    public int getUseDuration(LivingEntity entity) { return 0; }
    public InteractionResult use(Level level, Player player, InteractionHand hand) { return null; }
    public InteractionResult useOn(UseOnContext context) { return null; }
}
""",
    "net/minecraft/world/entity/Entity.java": r"""
package net.minecraft.world.entity;
import net.minecraft.world.level.Level;
public abstract class Entity {
    public Level level() { return null; }
}
""",
    "net/minecraft/world/entity/LivingEntity.java": r"""
package net.minecraft.world.entity;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.ItemStack;
public abstract class LivingEntity extends Entity {
    protected ItemStack useItem;
    protected int useItemRemaining;
    public ItemStack getItemInHand(InteractionHand hand) { return null; }
    public boolean isUsingItem() { return false; }
    protected void setLivingEntityFlag(int flag, boolean value) {}
    public void startUsingItem(InteractionHand hand) {}
    public void take(Entity entity, int count) {}
}
""",
    "net/minecraft/world/entity/player/Player.java": r"""
package net.minecraft.world.entity.player;
import net.minecraft.world.entity.LivingEntity;
public abstract class Player extends LivingEntity {}
""",
    "com/anthonyhilyard/iceberg/util/EntityCollector.java": r"""
package com.anthonyhilyard.iceberg.util;
import com.anthonyhilyard.iceberg.Iceberg;
import net.minecraft.core.BlockPos;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;

public class EntityCollector extends Level {
    private BlockState blockState;

    @Override
    public FluidState getFluidState(BlockPos pos) {
        return this.blockState.getFluidState();
    }

    private static InteractionResult oalgo$safeUse(
            ItemStack stack, Level level, Player player, InteractionHand hand) {
        try {
            return stack.use(level, player, hand);
        } catch (ClassCastException ignored) {
            return InteractionResult.PASS;
        }
    }

    private static InteractionResult oalgo$safeUseOn(ItemStack stack, UseOnContext context) {
        try {
            return stack.useOn(context);
        } catch (ClassCastException ignored) {
            return InteractionResult.PASS;
        }
    }

    private static void oalgo$logCollectFailure(ItemStack stack, Exception e) {
        String name = stack.getItem().getName(stack).getString();
        String message = e.getMessage();
        if (e instanceof ClassCastException) {
            Iceberg.LOGGER.debug("Unable to collect entities from \"{}\": {}", name, message);
            return;
        }
        Iceberg.LOGGER.info("Unable to collect entities from \"{}\": {}", name, message);
    }
}
""",
    "com/anthonyhilyard/iceberg/util/OalgoDummyPlayerStub.java": r"""
package com.anthonyhilyard.iceberg.util;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;

public class OalgoDummyPlayerStub extends Player {
    @Override
    public void startUsingItem(InteractionHand hand) {
        if (this.level() instanceof ServerLevel) {
            super.startUsingItem(hand);
            return;
        }
        ItemStack stack = this.getItemInHand(hand);
        if (!stack.isEmpty() && !this.isUsingItem()) {
            this.useItem = stack;
            this.useItemRemaining = stack.getUseDuration(this);
            this.setLivingEntityFlag(1, true);
            this.setLivingEntityFlag(2, hand == InteractionHand.OFF_HAND);
        }
    }

    @Override
    public void take(Entity entity, int count) {
        if (this.level() instanceof ServerLevel) {
            super.take(entity, count);
        }
    }
}
""",
}

PATCHER_JAVA = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchIcebergEntityCollector {
    static final String COLLECTOR = "com/anthonyhilyard/iceberg/util/EntityCollector";
    static final String DUMMY_PLAYER = "com/anthonyhilyard/iceberg/util/EntityCollector$2";
    static final String STUB_PLAYER = "com/anthonyhilyard/iceberg/util/OalgoDummyPlayerStub";
    static final String ICEBERG = "com/anthonyhilyard/iceberg/Iceberg";
    static final String LOGGER = "org/apache/logging/log4j/Logger";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    static final String COLLECT_NAME = "collectEntitiesFromItem";
    static final String COLLECT_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/HolderLookup$Provider;)Ljava/util/List;";

    static final String USE_DESC =
        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;"
        + "Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;";
    static final String USE_ON_DESC =
        "(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;";

    static final String SAFE_USE_NAME = "oalgo$safeUse";
    static final String SAFE_USE_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;"
        + "Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)"
        + "Lnet/minecraft/world/InteractionResult;";

    static final String SAFE_USE_ON_NAME = "oalgo$safeUseOn";
    static final String SAFE_USE_ON_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/context/UseOnContext;)"
        + "Lnet/minecraft/world/InteractionResult;";

    static final String LOG_FAIL_NAME = "oalgo$logCollectFailure";
    static final String LOG_FAIL_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/Exception;)V";

    static final String GET_FLUID_NAME = "getFluidState";
    static final String GET_FLUID_DESC =
        "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;";

    static final String START_USING_NAME = "startUsingItem";
    static final String START_USING_DESC = "(Lnet/minecraft/world/InteractionHand;)V";

    static final String TAKE_NAME = "take";
    static final String TAKE_DESC = "(Lnet/minecraft/world/entity/Entity;I)V";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode m = findMethod(cn, name, desc);
        if (m == null) {
            throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
        }
        return m;
    }

    static int countCalls(MethodNode mn, int opcode, String owner, String name, String desc) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && mi.desc.equals(desc)) {
                count++;
            }
        }
        return count;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n != null ? n.getNext() : null; cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) {
                return cur;
            }
        }
        return null;
    }

    static void remapMethodOwner(MethodNode mn, String fromOwner, String toOwner) {
        String fromDesc = "L" + fromOwner + ";";
        String toDesc = "L" + toOwner + ";";
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi) {
                if (fi.owner.equals(fromOwner)) fi.owner = toOwner;
            } else if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(fromOwner)) mi.owner = toOwner;
            } else if (n instanceof TypeInsnNode ti) {
                if (ti.desc.equals(fromOwner)) ti.desc = toOwner;
            } else if (n instanceof FrameNode fn) {
                remapFrameList(fn.local, fromOwner, toOwner);
                remapFrameList(fn.stack, fromOwner, toOwner);
            }
        }
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (fromDesc.equals(lv.desc)) lv.desc = toDesc;
            }
        }
    }

    static void remapFrameList(List<Object> items, String fromOwner, String toOwner) {
        if (items == null) return;
        for (int i = 0; i < items.size(); i++) {
            if (fromOwner.equals(items.get(i))) {
                items.set(i, toOwner);
            }
        }
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException(label + ": class major version > 69 (" + major + ")");
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException(label + ": duplicate field " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException(label + ": duplicate method " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, m);
        }
    }

    static boolean isCollectorPatched(ClassNode cn) {
        MethodNode collect = requireMethod(cn, COLLECT_NAME, COLLECT_DESC);
        boolean hasHelpers = findMethod(cn, GET_FLUID_NAME, GET_FLUID_DESC) != null
            && findMethod(cn, SAFE_USE_NAME, SAFE_USE_DESC) != null
            && findMethod(cn, SAFE_USE_ON_NAME, SAFE_USE_ON_DESC) != null
            && findMethod(cn, LOG_FAIL_NAME, LOG_FAIL_DESC) != null;
        int safeUse = countCalls(collect, Opcodes.INVOKESTATIC, COLLECTOR, SAFE_USE_NAME, SAFE_USE_DESC);
        int safeUseOn = countCalls(collect, Opcodes.INVOKESTATIC, COLLECTOR, SAFE_USE_ON_NAME, SAFE_USE_ON_DESC);
        int logFail = countCalls(collect, Opcodes.INVOKESTATIC, COLLECTOR, LOG_FAIL_NAME, LOG_FAIL_DESC);
        int rawUse = countCalls(collect, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "use", USE_DESC);
        int rawUseOn = countCalls(collect, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "useOn", USE_ON_DESC);
        return hasHelpers && safeUse == 1 && safeUseOn == 2 && logFail == 1 && rawUse == 0 && rawUseOn == 0;
    }

    static boolean isCollectorCleanUnpatched(ClassNode cn) {
        MethodNode collect = requireMethod(cn, COLLECT_NAME, COLLECT_DESC);
        boolean noHelpers = findMethod(cn, GET_FLUID_NAME, GET_FLUID_DESC) == null
            && findMethod(cn, SAFE_USE_NAME, SAFE_USE_DESC) == null
            && findMethod(cn, SAFE_USE_ON_NAME, SAFE_USE_ON_DESC) == null
            && findMethod(cn, LOG_FAIL_NAME, LOG_FAIL_DESC) == null;
        int rawUse = countCalls(collect, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "use", USE_DESC);
        int rawUseOn = countCalls(collect, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "useOn", USE_ON_DESC);
        return noHelpers && rawUse == 1 && rawUseOn == 2;
    }

    static boolean isDummyPlayerPatched(ClassNode cn) {
        return findMethod(cn, START_USING_NAME, START_USING_DESC) != null
            && findMethod(cn, TAKE_NAME, TAKE_DESC) != null;
    }

    static boolean isDummyPlayerCleanUnpatched(ClassNode cn) {
        return findMethod(cn, START_USING_NAME, START_USING_DESC) == null
            && findMethod(cn, TAKE_NAME, TAKE_DESC) == null;
    }

    static byte[] patchCollector(byte[] orig, Path collectorStubPath) throws Exception {
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!COLLECTOR.equals(cn.name)) {
            throw new IllegalStateException("Unexpected collector class: " + cn.name);
        }
        if (isCollectorPatched(cn)) {
            verifyClass(orig, COLLECTOR);
            return null;
        }
        if (!isCollectorCleanUnpatched(cn)) {
            throw new IllegalStateException("Unexpected or partial EntityCollector bytecode state");
        }

        MethodNode collect = requireMethod(cn, COLLECT_NAME, COLLECT_DESC);

        // 1. Retarget ItemStack.use (1) and ItemStack.useOn (2) to safe static helpers.
        int replacedUse = 0;
        int replacedUseOn = 0;
        List<MethodInsnNode> useNodes = new ArrayList<>();
        List<MethodInsnNode> useOnNodes = new ArrayList<>();
        for (AbstractInsnNode n = collect.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL && ITEM_STACK.equals(mi.owner)) {
                if ("use".equals(mi.name) && USE_DESC.equals(mi.desc)) {
                    useNodes.add(mi);
                } else if ("useOn".equals(mi.name) && USE_ON_DESC.equals(mi.desc)) {
                    useOnNodes.add(mi);
                }
            }
        }
        if (useNodes.size() != 1 || useOnNodes.size() != 2) {
            throw new IllegalStateException(
                "Expected 1 ItemStack.use and 2 ItemStack.useOn in collectEntitiesFromItem, found "
                    + useNodes.size() + " and " + useOnNodes.size());
        }
        for (MethodInsnNode mi : useNodes) {
            collect.instructions.set(
                mi,
                new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTOR, SAFE_USE_NAME, SAFE_USE_DESC, false)
            );
            replacedUse++;
        }
        for (MethodInsnNode mi : useOnNodes) {
            collect.instructions.set(
                mi,
                new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTOR, SAFE_USE_ON_NAME, SAFE_USE_ON_DESC, false)
            );
            replacedUseOn++;
        }

        // 2. Retarget catch (Exception e) { Iceberg.LOGGER.info(...); } to oalgo$logCollectFailure(itemStack, e).
        TryCatchBlockNode excTcb = null;
        int excCount = 0;
        for (TryCatchBlockNode tcb : collect.tryCatchBlocks) {
            if ("java/lang/Exception".equals(tcb.type)) {
                excTcb = tcb;
                excCount++;
            }
        }
        if (excCount != 1 || excTcb == null) {
            throw new IllegalStateException("Expected 1 java/lang/Exception try-catch in collectEntitiesFromItem, found " + excCount);
        }
        AbstractInsnNode storeNode = nextReal(excTcb.handler);
        if (!(storeNode instanceof VarInsnNode excStore) || excStore.getOpcode() != Opcodes.ASTORE) {
            throw new IllegalStateException("Expected ASTORE at exception handler start");
        }
        int excSlot = excStore.var;
        AbstractInsnNode getLogger = nextReal(excStore);
        if (!(getLogger instanceof FieldInsnNode fi)
                || fi.getOpcode() != Opcodes.GETSTATIC
                || !ICEBERG.equals(fi.owner)
                || !"LOGGER".equals(fi.name)
                || !("L" + LOGGER + ";").equals(fi.desc)) {
            throw new IllegalStateException("Expected GETSTATIC Iceberg.LOGGER after catch ASTORE");
        }
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        MethodInsnNode infoCall = null;
        for (AbstractInsnNode cur = getLogger; cur != null; cur = cur.getNext()) {
            int t = cur.getType();
            if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.FRAME || t == AbstractInsnNode.JUMP_INSN) {
                throw new IllegalStateException("Unexpected control-flow node inside catch log block");
            }
            if (cur.getOpcode() >= 0) {
                toRemove.add(cur);
            }
            if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && LOGGER.equals(mi.owner)
                    && "info".equals(mi.name)
                    && "(Ljava/lang/String;)V".equals(mi.desc)) {
                infoCall = mi;
                break;
            }
        }
        if (infoCall == null) {
            throw new IllegalStateException("Missing Logger.info(String) call in catch handler");
        }
        InsnList logCall = new InsnList();
        logCall.add(new VarInsnNode(Opcodes.ALOAD, 0));
        logCall.add(new VarInsnNode(Opcodes.ALOAD, excSlot));
        logCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLECTOR, LOG_FAIL_NAME, LOG_FAIL_DESC, false));
        collect.instructions.insertBefore(getLogger, logCall);
        for (AbstractInsnNode rm : toRemove) {
            collect.instructions.remove(rm);
        }

        // 3. Splice javac-compiled helper methods from stub class.
        ClassNode stub = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(collectorStubPath)).accept(stub, 0);
        cn.methods.add(requireMethod(stub, GET_FLUID_NAME, GET_FLUID_DESC));
        cn.methods.add(requireMethod(stub, SAFE_USE_NAME, SAFE_USE_DESC));
        cn.methods.add(requireMethod(stub, SAFE_USE_ON_NAME, SAFE_USE_ON_DESC));
        cn.methods.add(requireMethod(stub, LOG_FAIL_NAME, LOG_FAIL_DESC));

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, COLLECTOR);

        ClassNode checkCn = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(checkCn, 0);
        if (!isCollectorPatched(checkCn)) {
            throw new IllegalStateException("Post-patch EntityCollector check failed");
        }
        System.out.println("PATCHED EntityCollector (use=" + replacedUse + ", useOn=" + replacedUseOn + ", catchLog=1, getFluidState=1)");
        return out;
    }

    static byte[] patchDummyPlayer(byte[] orig, Path playerStubPath) throws Exception {
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        if (!DUMMY_PLAYER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected dummy player class: " + cn.name);
        }
        if (isDummyPlayerPatched(cn)) {
            verifyClass(orig, DUMMY_PLAYER);
            return null;
        }
        if (!isDummyPlayerCleanUnpatched(cn)) {
            throw new IllegalStateException("Unexpected or partial EntityCollector$2 bytecode state");
        }

        ClassNode stub = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(playerStubPath)).accept(stub, 0);
        MethodNode startUsing = requireMethod(stub, START_USING_NAME, START_USING_DESC);
        MethodNode take = requireMethod(stub, TAKE_NAME, TAKE_DESC);
        remapMethodOwner(startUsing, STUB_PLAYER, DUMMY_PLAYER);
        remapMethodOwner(take, STUB_PLAYER, DUMMY_PLAYER);
        cn.methods.add(startUsing);
        cn.methods.add(take);

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, DUMMY_PLAYER);

        ClassNode checkCn = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(checkCn, 0);
        if (!isDummyPlayerPatched(checkCn)) {
            throw new IllegalStateException("Post-patch EntityCollector$2 check failed");
        }
        System.out.println("PATCHED EntityCollector$2 (startUsingItem=1, take=1)");
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inCollector = Path.of(args[1]);
        Path inDummy = Path.of(args[2]);
        Path stubCollector = Path.of(args[3]);
        Path stubDummy = Path.of(args[4]);
        Path outCollector = Path.of(args[5]);
        Path outDummy = Path.of(args[6]);

        byte[] origCollector = Files.readAllBytes(inCollector);
        byte[] origDummy = Files.readAllBytes(inDummy);

        if ("check".equals(mode)) {
            ClassNode cn1 = new ClassNode(Opcodes.ASM9);
            new ClassReader(origCollector).accept(cn1, 0);
            ClassNode cn2 = new ClassNode(Opcodes.ASM9);
            new ClassReader(origDummy).accept(cn2, 0);
            boolean p1 = isCollectorPatched(cn1);
            boolean p2 = isDummyPlayerPatched(cn2);
            if (p1 && p2) {
                verifyClass(origCollector, COLLECTOR);
                verifyClass(origDummy, DUMMY_PLAYER);
                System.out.println("ALREADY_PATCHED");
                return;
            }
            if (!p1 && !isCollectorCleanUnpatched(cn1)) {
                System.err.println("PRECOND_FAIL unexpected EntityCollector state");
                System.exit(2);
            }
            if (!p2 && !isDummyPlayerCleanUnpatched(cn2)) {
                System.err.println("PRECOND_FAIL unexpected EntityCollector$2 state");
                System.exit(2);
            }
            System.out.println("UNPATCHED (collector=" + p1 + ", dummyPlayer=" + p2 + ")");
            System.exit(1);
        }

        byte[] newCollector = patchCollector(origCollector, stubCollector);
        byte[] newDummy = patchDummyPlayer(origDummy, stubDummy);
        if (newCollector != null) {
            Files.write(outCollector, newCollector);
        }
        if (newDummy != null) {
            Files.write(outDummy, newDummy);
        }
        if (newCollector == null && newDummy == null) {
            System.out.println("ALREADY_PATCHED");
        }
    }
}
"""

UNIT_TEST_STUBS: dict[str, str] = {
    "org/jspecify/annotations/Nullable.java": r"""
package org.jspecify.annotations;
import java.lang.annotation.*;
@Retention(RetentionPolicy.RUNTIME)
@Target({ElementType.TYPE_USE, ElementType.METHOD, ElementType.PARAMETER, ElementType.FIELD})
public @interface Nullable {}
""",
    "org/apache/logging/log4j/Logger.java": r"""
package org.apache.logging.log4j;
public interface Logger {
    void debug(String message, Object p0, Object p1);
    void info(String message, Object p0, Object p1);
    void info(String message);
}
""",
    "com/anthonyhilyard/iceberg/Iceberg.java": r"""
package com.anthonyhilyard.iceberg;
import org.apache.logging.log4j.Logger;
public final class Iceberg {
    public static int debugCalls;
    public static int infoCalls;
    public static String lastDebugMsg;
    public static String lastInfoMsg;
    public static final Logger LOGGER = new Logger() {
        @Override public void debug(String msg, Object p0, Object p1) { debugCalls++; lastDebugMsg = msg + "|" + p0 + "|" + p1; }
        @Override public void info(String msg, Object p0, Object p1) { infoCalls++; lastInfoMsg = msg + "|" + p0 + "|" + p1; }
        @Override public void info(String msg) { infoCalls++; lastInfoMsg = msg; }
    };
}
""",
    "com/anthonyhilyard/iceberg/util/ItemUtil.java": r"""
package com.anthonyhilyard.iceberg.util;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.world.item.ItemStack;
public final class ItemUtil {
    public static DataComponentMap getItemComponents(ItemStack stack) { return DataComponentMap.EMPTY; }
}
""",
    "com/anthonyhilyard/iceberg/renderer/CustomItemRenderer.java": r"""
package com.anthonyhilyard.iceberg.renderer;
public final class CustomItemRenderer {
    public static void oalgo$clearCachedEntities() {}
}
""",
    "com/mojang/authlib/GameProfile.java": r"""
package com.mojang.authlib;
import java.util.UUID;
public class GameProfile {
    public GameProfile(UUID id, String name) {}
}
""",
    "com/mojang/datafixers/util/Pair.java": r"""
package com.mojang.datafixers.util;
import java.util.Objects;
public final class Pair<F, S> {
    private final F first;
    private final S second;
    public Pair(F first, S second) { this.first = first; this.second = second; }
    public static <F, S> Pair<F, S> of(F first, S second) { return new Pair<>(first, second); }
    @Override public boolean equals(Object o) {
        return o instanceof Pair<?, ?> p && Objects.equals(first, p.first) && Objects.equals(second, p.second);
    }
    @Override public int hashCode() { return Objects.hash(first, second); }
}
""",
    "net/minecraft/core/BlockPos.java": r"""
package net.minecraft.core;
public class BlockPos {
    public static final BlockPos ZERO = new BlockPos();
}
""",
    "net/minecraft/core/Direction.java": r"""
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST }
""",
    "net/minecraft/core/Holder.java": r"""
package net.minecraft.core;
public interface Holder<T> {}
""",
    "net/minecraft/core/HolderGetter.java": r"""
package net.minecraft.core;
public interface HolderGetter<T> {
    interface Provider {}
}
""",
    "net/minecraft/core/HolderLookup.java": r"""
package net.minecraft.core;
public interface HolderLookup<T> extends HolderGetter<T> {
    interface Provider extends HolderGetter.Provider {}
}
""",
    "net/minecraft/core/RegistryAccess.java": r"""
package net.minecraft.core;
public interface RegistryAccess extends HolderLookup.Provider {}
""",
    "net/minecraft/core/component/DataComponentType.java": r"""
package net.minecraft.core.component;
public interface DataComponentType<T> {}
""",
    "net/minecraft/core/component/DataComponentMap.java": r"""
package net.minecraft.core.component;
public interface DataComponentMap {
    DataComponentMap EMPTY = new DataComponentMap() {};
    default <T> T getOrDefault(DataComponentType<? extends T> type, T fallback) { return fallback; }
}
""",
    "net/minecraft/core/component/DataComponents.java": r"""
package net.minecraft.core.component;
public final class DataComponents {
    public static final DataComponentType<Object> ENTITY_DATA = new DataComponentType<>() {};
}
""",
    "net/minecraft/core/particles/ExplosionParticleInfo.java": r"""
package net.minecraft.core.particles;
public class ExplosionParticleInfo {}
""",
    "net/minecraft/core/particles/ParticleOptions.java": r"""
package net.minecraft.core.particles;
public interface ParticleOptions {}
""",
    "net/minecraft/nbt/CompoundTag.java": r"""
package net.minecraft.nbt;
public class CompoundTag {}
""",
    "net/minecraft/network/chat/Component.java": r"""
package net.minecraft.network.chat;
public interface Component {
    String getString();
}
""",
    "net/minecraft/resources/ResourceKey.java": r"""
package net.minecraft.resources;
public class ResourceKey<T> {}
""",
    "net/minecraft/sounds/SoundEvent.java": r"""
package net.minecraft.sounds;
public class SoundEvent {}
""",
    "net/minecraft/sounds/SoundSource.java": r"""
package net.minecraft.sounds;
public enum SoundSource { NEUTRAL }
""",
    "net/minecraft/util/ProblemReporter.java": r"""
package net.minecraft.util;
public interface ProblemReporter {
    ProblemReporter DISCARDING = new ProblemReporter() {};
}
""",
    "net/minecraft/util/random/WeightedList.java": r"""
package net.minecraft.util.random;
public class WeightedList<E> {}
""",
    "net/minecraft/world/InteractionHand.java": r"""
package net.minecraft.world;
public enum InteractionHand { MAIN_HAND, OFF_HAND }
""",
    "net/minecraft/world/InteractionResult.java": r"""
package net.minecraft.world;
public interface InteractionResult {
    final class Pass implements InteractionResult {}
    final class Success implements InteractionResult {}
    Pass PASS = new Pass();
    Success CONSUME = new Success();
}
""",
    "net/minecraft/world/TickRateManager.java": r"""
package net.minecraft.world;
public class TickRateManager {}
""",
    "net/minecraft/world/attribute/EnvironmentAttributeReader.java": r"""
package net.minecraft.world.attribute;
public interface EnvironmentAttributeReader {}
""",
    "net/minecraft/world/attribute/EnvironmentAttributeSystem.java": r"""
package net.minecraft.world.attribute;
public class EnvironmentAttributeSystem implements EnvironmentAttributeReader {}
""",
    "net/minecraft/world/clock/ClockManager.java": r"""
package net.minecraft.world.clock;
public class ClockManager {}
""",
    "net/minecraft/world/damagesource/DamageSource.java": r"""
package net.minecraft.world.damagesource;
public class DamageSource {}
""",
    "net/minecraft/world/flag/FeatureFlagSet.java": r"""
package net.minecraft.world.flag;
public class FeatureFlagSet {}
""",
    "net/minecraft/world/level/ItemLike.java": r"""
package net.minecraft.world.level;
public interface ItemLike {}
""",
    "net/minecraft/world/level/GameType.java": r"""
package net.minecraft.world.level;
public enum GameType { DEFAULT_MODE }
""",
    "net/minecraft/world/level/ExplosionDamageCalculator.java": r"""
package net.minecraft.world.level;
public class ExplosionDamageCalculator {}
""",
    "net/minecraft/world/level/LevelAccessor.java": r"""
package net.minecraft.world.level;
public interface LevelAccessor {}
""",
    "net/minecraft/world/level/LightLayer.java": r"""
package net.minecraft.world.level;
public enum LightLayer { BLOCK, SKY }
""",
    "net/minecraft/world/level/biome/Biome.java": r"""
package net.minecraft.world.level.biome;
public class Biome {}
""",
    "net/minecraft/world/level/border/WorldBorder.java": r"""
package net.minecraft.world.level.border;
public class WorldBorder {}
""",
    "net/minecraft/world/level/chunk/ChunkSource.java": r"""
package net.minecraft.world.level.chunk;
public abstract class ChunkSource {}
""",
    "net/minecraft/world/level/entity/LevelEntityGetter.java": r"""
package net.minecraft.world.level.entity;
public interface LevelEntityGetter<T> {}
""",
    "net/minecraft/world/level/gameevent/GameEvent.java": r"""
package net.minecraft.world.level.gameevent;
public class GameEvent {
    public static final class Context {}
}
""",
    "net/minecraft/world/level/material/Fluid.java": r"""
package net.minecraft.world.level.material;
public class Fluid {}
""",
    "net/minecraft/world/level/material/FluidState.java": r"""
package net.minecraft.world.level.material;
public class FluidState {
    public final String tag;
    public FluidState(String tag) { this.tag = tag; }
}
""",
    "net/minecraft/world/level/saveddata/maps/MapId.java": r"""
package net.minecraft.world.level.saveddata.maps;
public class MapId {}
""",
    "net/minecraft/world/level/saveddata/maps/MapItemSavedData.java": r"""
package net.minecraft.world.level.saveddata.maps;
public class MapItemSavedData {}
""",
    "net/minecraft/world/level/storage/LevelData.java": r"""
package net.minecraft.world.level.storage;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.Level;
public interface LevelData {
    final class RespawnData {
        public static RespawnData of(ResourceKey<Level> dim, BlockPos pos, float f1, float f2) { return new RespawnData(); }
    }
}
""",
    "net/minecraft/world/level/storage/WritableLevelData.java": r"""
package net.minecraft.world.level.storage;
public interface WritableLevelData extends LevelData {}
""",
    "net/minecraft/world/level/storage/ValueInput.java": r"""
package net.minecraft.world.level.storage;
public interface ValueInput {}
""",
    "net/minecraft/world/level/storage/TagValueInput.java": r"""
package net.minecraft.world.level.storage;
import net.minecraft.core.HolderGetter;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.util.ProblemReporter;
public final class TagValueInput {
    public static ValueInput create(ProblemReporter pr, HolderGetter.Provider provider, CompoundTag tag) { return new ValueInput() {}; }
}
""",
    "net/minecraft/world/phys/AABB.java": r"""
package net.minecraft.world.phys;
public class AABB {}
""",
    "net/minecraft/world/phys/Vec3.java": r"""
package net.minecraft.world.phys;
public class Vec3 {
    public static final Vec3 ZERO = new Vec3();
}
""",
    "net/minecraft/world/phys/BlockHitResult.java": r"""
package net.minecraft.world.phys;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
public class BlockHitResult {
    public BlockHitResult(Vec3 v, Direction d, BlockPos p, boolean b) {}
}
""",
    "net/minecraft/world/scores/Scoreboard.java": r"""
package net.minecraft.world.scores;
public class Scoreboard {}
""",
    "net/minecraft/world/ticks/LevelTickAccess.java": r"""
package net.minecraft.world.ticks;
public interface LevelTickAccess<T> {}
""",
    "net/minecraft/world/item/crafting/RecipeAccess.java": r"""
package net.minecraft.world.item.crafting;
public interface RecipeAccess {}
""",
    "net/minecraft/world/level/block/state/BlockBehaviour.java": r"""
package net.minecraft.world.level.block.state;
import net.minecraft.world.level.material.FluidState;
public abstract class BlockBehaviour {
    public static abstract class BlockStateBase {
        public FluidState fluid = new FluidState("empty");
        public FluidState getFluidState() { return fluid; }
    }
}
""",
    "net/minecraft/world/level/block/state/BlockState.java": r"""
package net.minecraft.world.level.block.state;
import net.minecraft.world.level.material.FluidState;
public class BlockState extends BlockBehaviour.BlockStateBase {
    public final String name;
    public BlockState(String name) { this.name = name; }
    public BlockState(FluidState fs) { this.name = "custom"; this.fluid = fs; }
}
""",
    "net/minecraft/world/level/block/Block.java": r"""
package net.minecraft.world.level.block;
import net.minecraft.world.level.block.state.BlockState;
public class Block {
    private final BlockState state;
    public Block(String name) { this.state = new BlockState(name); }
    public BlockState defaultBlockState() { return state; }
}
""",
    "net/minecraft/world/level/block/Blocks.java": r"""
package net.minecraft.world.level.block;
public class Blocks {
    public static final Block AIR = new Block("air");
    public static final Block RAIL = new Block("rail");
    public static final Block STONE = new Block("stone");
}
""",
    "net/minecraft/world/level/Level.java": r"""
package net.minecraft.world.level;
import java.util.Collection;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.particles.ExplosionParticleInfo;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.random.WeightedList;
import net.minecraft.world.TickRateManager;
import net.minecraft.world.attribute.EnvironmentAttributeReader;
import net.minecraft.world.attribute.EnvironmentAttributeSystem;
import net.minecraft.world.clock.ClockManager;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.boss.enderdragon.EnderDragonPart;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.flag.FeatureFlagSet;
import net.minecraft.world.item.crafting.RecipeAccess;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.level.chunk.ChunkSource;
import net.minecraft.world.level.entity.LevelEntityGetter;
import net.minecraft.world.level.gameevent.GameEvent;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.saveddata.maps.MapId;
import net.minecraft.world.level.saveddata.maps.MapItemSavedData;
import net.minecraft.world.level.storage.LevelData;
import net.minecraft.world.level.storage.WritableLevelData;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.scores.Scoreboard;
import net.minecraft.world.ticks.LevelTickAccess;
public abstract class Level implements LevelAccessor {
    public enum ExplosionInteraction { NONE }
    private final boolean isClientSide;
    protected Level() { this.isClientSide = false; }
    protected Level(WritableLevelData data, ResourceKey<Level> dim, RegistryAccess ra, Holder<?> holder, boolean isClientSide, int maxUpdates) {
        this.isClientSide = isClientSide;
    }
    public boolean isClientSide() { return isClientSide; }
    public boolean addFreshEntity(Entity e) { return false; }
    public BlockState getBlockState(BlockPos pos) { return null; }
    public FluidState getFluidState(BlockPos pos) {
        throw new AssertionError("Real Level.getFluidState should not be called on EntityCollector");
    }
    public ResourceKey<Level> dimension() { return null; }
    public RegistryAccess registryAccess() { return null; }
    public Holder<?> dimensionTypeRegistration() { return null; }
    public LevelTickAccess<Block> getBlockTicks() { return null; }
    public LevelTickAccess<Fluid> getFluidTicks() { return null; }
    public ChunkSource getChunkSource() { return null; }
    public List<? extends Player> players() { return List.of(); }
    public Holder<Biome> getUncachedBiome(int x, int y, int z) { return null; }
    public FeatureFlagSet enabledFeatures() { return null; }
    public MapItemSavedData getMapData(MapId id) { return null; }
    public Scoreboard getScoreboard() { return null; }
    public TickRateManager tickRateManager() { return null; }
    public LevelEntityGetter<Entity> getEntities() { return null; }
    public ClockManager clockManager() { return null; }
    public int getSeaLevel() { return 63; }
    public RecipeAccess recipeAccess() { return null; }
    public Collection<EnderDragonPart> dragonParts() { return List.of(); }
    public EnvironmentAttributeSystem environmentAttributes() { return null; }
    public WorldBorder getWorldBorder() { return null; }
    public void setRespawnData(LevelData.RespawnData data) {}
    public LevelData.RespawnData getRespawnData() { return null; }
    public void levelEvent(Entity e, int i, BlockPos p, int j) {}
    public void gameEvent(Holder<GameEvent> h, Vec3 v, GameEvent.Context c) {}
    public void sendBlockUpdated(BlockPos p, BlockState a, BlockState b, int f) {}
    public void playSeededSound(Entity e, double x, double y, double z, Holder<SoundEvent> s, SoundSource src, float v, float p, long seed) {}
    public void playSeededSound(Entity e, Entity t, Holder<SoundEvent> s, SoundSource src, float v, float p, long seed) {}
    public Entity getEntity(int id) { return null; }
    public void destroyBlockProgress(int id, BlockPos pos, int prog) {}
    public void explode(Entity e, DamageSource ds, ExplosionDamageCalculator calc, double x, double y, double z, float r, boolean f, ExplosionInteraction i, ParticleOptions p1, ParticleOptions p2, WeightedList<ExplosionParticleInfo> w, Holder<SoundEvent> s) {}
    public int getBrightness(LightLayer l, BlockPos p) { return 0; }
    public boolean noCollision(Entity e, AABB box) { return false; }
}
""",
    "net/minecraft/server/level/ServerLevel.java": r"""
package net.minecraft.server.level;
import net.minecraft.world.level.Level;
public class ServerLevel extends Level {
    public ServerLevel() { super(); }
}
""",
    "net/minecraft/world/item/Item.java": r"""
package net.minecraft.world.item;
import net.minecraft.network.chat.Component;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.ItemLike;
import net.minecraft.world.level.Level;
public class Item implements ItemLike {
    private final String name;
    public Item(String name) { this.name = name; }
    public Component getName(ItemStack stack) { return () -> name; }
    public InteractionResult use(Level level, Player player, InteractionHand hand) { return InteractionResult.PASS; }
    public InteractionResult useOn(UseOnContext ctx) { return InteractionResult.PASS; }
}
""",
    "net/minecraft/world/item/SpawnEggItem.java": r"""
package net.minecraft.world.item;
public class SpawnEggItem extends Item {
    public SpawnEggItem(String name) { super(name); }
}
""",
    "net/minecraft/world/item/component/CustomData.java": r"""
package net.minecraft.world.item.component;
import net.minecraft.nbt.CompoundTag;
public class CustomData {
    public static final CustomData EMPTY = new CustomData();
    public boolean isEmpty() { return true; }
    public CompoundTag copyTag() { return new CompoundTag(); }
}
""",
    "net/minecraft/world/item/component/TypedEntityData.java": r"""
package net.minecraft.world.item.component;
public class TypedEntityData<T> {
    public T type() { return null; }
}
""",
    "net/minecraft/world/item/context/UseOnContext.java": r"""
package net.minecraft.world.item.context;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.BlockHitResult;
public class UseOnContext {
    private final Level level;
    private final Player player;
    public UseOnContext() { this.level = null; this.player = null; }
    public UseOnContext(Level level, Player player, InteractionHand hand, ItemStack stack, BlockHitResult hit) {
        this.level = level;
        this.player = player;
    }
    public Level getLevel() { return level; }
    public Player getPlayer() { return player; }
}
""",
    "net/minecraft/world/item/ItemStack.java": r"""
package net.minecraft.world.item;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.ItemLike;
import net.minecraft.world.level.Level;
public class ItemStack {
    public final Item item;
    public int count = 1;
    public int duration = 200;
    public boolean throwCceOnUse;
    public boolean throwCceOnUseOn;
    public ItemStack(ItemLike item, int count) { this.item = (Item) item; this.count = count; }
    public ItemStack(Item item) { this.item = item; }
    public Item getItem() { return item; }
    public int getCount() { return count; }
    public boolean isEmpty() { return false; }
    public void applyComponents(DataComponentMap map) {}
    public <T> T get(DataComponentType<? extends T> type) { return null; }
    public int getUseDuration(LivingEntity entity) { return duration; }
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        if (throwCceOnUse) throw new ClassCastException("EntityCollector cannot be cast to ServerLevel");
        return item.use(level, player, hand);
    }
    public InteractionResult useOn(UseOnContext ctx) {
        if (throwCceOnUseOn) throw new ClassCastException("EntityCollector cannot be cast to ServerLevel");
        return item.useOn(ctx);
    }
}
""",
    "net/minecraft/world/entity/EntitySpawnReason.java": r"""
package net.minecraft.world.entity;
public enum EntitySpawnReason { COMMAND }
""",
    "net/minecraft/world/entity/EntityType.java": r"""
package net.minecraft.world.entity;
import net.minecraft.world.level.Level;
public class EntityType<T extends Entity> {
    public T create(Level level, EntitySpawnReason reason) { return null; }
}
""",
    "net/minecraft/world/entity/Entity.java": r"""
package net.minecraft.world.entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
public class Entity {
    private final Level level;
    public Entity(Level level) { this.level = level; }
    public Level level() { return level; }
    public void setYRot(float yRot) {}
    public void load(ValueInput input) {}
}
""",
    "net/minecraft/world/entity/projectile/Projectile.java": r"""
package net.minecraft.world.entity.projectile;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
public class Projectile extends Entity {
    public Projectile(Level level) { super(level); }
}
""",
    "net/minecraft/world/entity/boss/enderdragon/EnderDragonPart.java": r"""
package net.minecraft.world.entity.boss.enderdragon;
public class EnderDragonPart {}
""",
    "net/minecraft/world/entity/LivingEntity.java": r"""
package net.minecraft.world.entity;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
public abstract class LivingEntity extends Entity {
    protected ItemStack useItem;
    protected int useItemRemaining;
    public ItemStack heldItem;
    public int flags;
    public int superStartUsingCalls;
    public int superTakeCalls;
    protected LivingEntity(Level level) { super(level); }
    public void setItemInHand(InteractionHand hand, ItemStack stack) { this.heldItem = stack; }
    public ItemStack getItemInHand(InteractionHand hand) { return heldItem; }
    public boolean isUsingItem() { return (flags & 1) != 0; }
    protected void setLivingEntityFlag(int bit, boolean value) {
        if (value) flags |= bit; else flags &= ~bit;
    }
    public void startUsingItem(InteractionHand hand) {
        if (!this.level().isClientSide()) {
            ServerLevel sl = (ServerLevel) this.level();
            if (sl != null) superStartUsingCalls++;
        }
    }
    public void take(Entity entity, int count) {
        if (!this.level().isClientSide()) {
            ServerLevel sl = (ServerLevel) this.level();
            if (sl != null) superTakeCalls++;
        }
    }
}
""",
    "net/minecraft/world/entity/player/Player.java": r"""
package net.minecraft.world.entity.player;
import com.mojang.authlib.GameProfile;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
public abstract class Player extends LivingEntity {
    protected Player(Level level, GameProfile profile) { super(level); }
}
""",
    "net/minecraft/client/player/LocalPlayer.java": r"""
package net.minecraft.client.player;
import com.mojang.authlib.GameProfile;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
public class LocalPlayer extends Player {
    public LocalPlayer(Level level, GameProfile profile) { super(level, profile); }
}
""",
    "net/minecraft/client/Minecraft.java": r"""
package net.minecraft.client;
import net.minecraft.client.player.LocalPlayer;
public class Minecraft {
    public static Minecraft INSTANCE;
    public LocalPlayer player;
    public static Minecraft getInstance() { return INSTANCE; }
}
""",
    "com/anthonyhilyard/iceberg/events/Event.java": r"""
package com.anthonyhilyard.iceberg.events;
public class Event<T> {
    public void register(T listener) {}
}
""",
    "com/anthonyhilyard/iceberg/events/common/LevelEvents.java": r"""
package com.anthonyhilyard.iceberg.events.common;
import com.anthonyhilyard.iceberg.events.Event;
import net.minecraft.world.level.LevelAccessor;
public class LevelEvents {
    public interface Unload { void onUnload(LevelAccessor level); }
    public static final Event<Unload> UNLOAD = new Event<>();
}
""",
    "com/google/common/collect/Lists.java": r"""
package com.google.common.collect;
import java.util.ArrayList;
public class Lists {
    public static <E> ArrayList<E> newArrayList() { return new ArrayList<>(); }
}
""",
    "com/google/common/collect/Maps.java": r"""
package com.google.common.collect;
import java.util.HashMap;
public class Maps {
    public static <K, V> HashMap<K, V> newHashMap() { return new HashMap<>(); }
}
""",
}

UNIT_TEST_HARNESS = r"""
import com.anthonyhilyard.iceberg.Iceberg;
import com.mojang.authlib.GameProfile;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderLookup;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;

public final class EntityCollectorUnitTest {
    static final String COLLECTOR_DOT = "com.anthonyhilyard.iceberg.util.EntityCollector";
    static final String DUMMY_DOT = "com.anthonyhilyard.iceberg.util.EntityCollector$2";

    static final class IsolatedLoader extends ClassLoader {
        private final Map<String, byte[]> classes;
        IsolatedLoader(ClassLoader parent, Map<String, byte[]> classes) {
            super(parent);
            this.classes = classes;
        }
        @Override
        protected Class<?> findClass(String name) throws ClassNotFoundException {
            byte[] data = classes.get(name);
            if (data != null) return defineClass(name, data, 0, data.length);
            return super.findClass(name);
        }
        @Override
        protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            if (classes.containsKey(name)) {
                Class<?> c = findLoadedClass(name);
                if (c == null) c = findClass(name);
                if (resolve) resolveClass(c);
                return c;
            }
            return super.loadClass(name, resolve);
        }
    }

    static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError("ASSERTION_FAILED: " + msg);
    }

    public static void main(String[] args) throws Exception {
        byte[] collectorBytes = Files.readAllBytes(Path.of(args[0]));
        byte[] dummyBytes = Files.readAllBytes(Path.of(args[1]));
        byte[] ec1Bytes = Files.readAllBytes(Path.of(args[2]));

        IsolatedLoader loader = new IsolatedLoader(
            EntityCollectorUnitTest.class.getClassLoader(),
            Map.of(
                COLLECTOR_DOT, collectorBytes,
                DUMMY_DOT, dummyBytes,
                "com.anthonyhilyard.iceberg.util.EntityCollector$1", ec1Bytes
            )
        );
        Class<?> collectorCls = Class.forName(COLLECTOR_DOT, true, loader);
        Class<?> dummyCls = Class.forName(DUMMY_DOT, true, loader);

        // 1. Dummy player on non-ServerLevel (simulating EntityCollector with isClientSide=false):
        //    startUsingItem and take MUST NOT throw ClassCastException.
        Level fakeClientLevel = new Level() {};
        Constructor<?> dummyCtor = dummyCls.getDeclaredConstructor(Level.class, GameProfile.class);
        dummyCtor.setAccessible(true);
        Player dummy = (Player) dummyCtor.newInstance(fakeClientLevel, new GameProfile(UUID.randomUUID(), "_dummy"));
        ItemStack carverStack = new ItemStack(new Item("shattered_dimensional_carver"));
        dummy.heldItem = carverStack;
        dummy.startUsingItem(InteractionHand.MAIN_HAND);
        check(dummy.isUsingItem(), "dummy.isUsingItem() should be true after startUsingItem");
        check(dummy.superStartUsingCalls == 0, "super.startUsingItem must not run on non-ServerLevel");
        dummy.take(dummy, 1);
        check(dummy.superTakeCalls == 0, "super.take must not run on non-ServerLevel");

        // 2. Dummy player on real ServerLevel delegates to super.
        ServerLevel realServer = new ServerLevel();
        Player serverDummy = (Player) dummyCtor.newInstance(realServer, new GameProfile(UUID.randomUUID(), "_srv"));
        serverDummy.heldItem = carverStack;
        serverDummy.startUsingItem(InteractionHand.MAIN_HAND);
        check(serverDummy.superStartUsingCalls == 1, "super.startUsingItem must run on ServerLevel");
        serverDummy.take(serverDummy, 1);
        check(serverDummy.superTakeCalls == 1, "super.take must run on ServerLevel");

        // 3. End-to-end EntityCollector.collectEntitiesFromItem tests!
        Minecraft mc = new Minecraft();
        mc.player = new LocalPlayer(fakeClientLevel, new GameProfile(UUID.randomUUID(), "tester"));
        Minecraft.INSTANCE = mc;
        Method collectMethod = collectorCls.getDeclaredMethod("collectEntitiesFromItem", ItemStack.class, HolderLookup.Provider.class);
        Method ofMethod = collectorCls.getDeclaredMethod("of", Level.class);
        Field bsField = collectorCls.getDeclaredField("blockState");
        bsField.setAccessible(true);

        // 3a. Simulate alexsmobs:shattered_dimensional_carver calling startUsingItem + getFluidState.
        Iceberg.debugCalls = 0;
        Iceberg.infoCalls = 0;
        final boolean[] carverUseFinished = { false };
        Item carverItem = new Item("shattered_dimensional_carver") {
            @Override
            public InteractionResult use(Level level, Player player, InteractionHand hand) {
                player.startUsingItem(hand);
                FluidState fs = level.getFluidState(BlockPos.ZERO);
                check(fs != null, "getFluidState returned null");
                carverUseFinished[0] = true;
                return InteractionResult.CONSUME;
            }
        };
        List<?> carverRes = (List<?>) collectMethod.invoke(null, new ItemStack(carverItem), null);
        check(carverUseFinished[0], "carverItem.use must finish without throwing CCE");
        check(carverRes.isEmpty(), "carver should yield 0 entities");
        check(Iceberg.infoCalls == 0 && Iceberg.debugCalls == 0, "carver must produce 0 log lines");

        // 3b. Simulate a modded item whose use() directly casts Level -> ServerLevel, but useOn(RAIL) spawns an entity.
        Item railSpawnerItem = new Item("modded_cast_use_rail_spawner") {
            @Override
            public InteractionResult use(Level level, Player player, InteractionHand hand) {
                ServerLevel sl = (ServerLevel) level; // throws ClassCastException
                return sl != null ? InteractionResult.CONSUME : InteractionResult.PASS;
            }
            @Override
            public InteractionResult useOn(UseOnContext ctx) {
                if (ctx.getLevel().getBlockState(BlockPos.ZERO) == Blocks.RAIL.defaultBlockState()) {
                    ctx.getLevel().addFreshEntity(new Entity(ctx.getLevel()));
                    return InteractionResult.CONSUME;
                }
                return InteractionResult.PASS;
            }
        };
        List<?> railRes = (List<?>) collectMethod.invoke(null, new ItemStack(railSpawnerItem), null);
        check(railRes.size() == 1, "use() CCE must NOT abort subsequent useOn(RAIL) probe");
        check(Iceberg.infoCalls == 0 && Iceberg.debugCalls == 0, "safeUse CCE must produce 0 log lines");

        // 3c. Simulate a modded item (like ItemFlutterPot) whose useOn() casts Level -> ServerLevel.
        Item badUseOnItem = new Item("modded_cast_useon") {
            @Override
            public InteractionResult useOn(UseOnContext ctx) {
                ServerLevel sl = (ServerLevel) ctx.getLevel();
                return sl != null ? InteractionResult.CONSUME : InteractionResult.PASS;
            }
        };
        List<?> badUseOnRes = (List<?>) collectMethod.invoke(null, new ItemStack(badUseOnItem), null);
        check(badUseOnRes.isEmpty(), "badUseOn should yield 0 entities");
        Object collectorInst = ofMethod.invoke(null, fakeClientLevel);
        check(bsField.get(collectorInst) == Blocks.AIR.defaultBlockState(),
            "blockState must be reset to AIR even when useOn throws ClassCastException");
        check(Iceberg.infoCalls == 0 && Iceberg.debugCalls == 0, "safeUseOn CCE must produce 0 log lines");

        // 4. oalgo$logCollectFailure routes ClassCastException to DEBUG and other Exceptions to INFO.
        Method logFail = collectorCls.getDeclaredMethod("oalgo$logCollectFailure", ItemStack.class, Exception.class);
        logFail.setAccessible(true);
        Iceberg.debugCalls = 0;
        Iceberg.infoCalls = 0;
        logFail.invoke(null, carverStack, new ClassCastException("cannot cast to ServerLevel"));
        check(Iceberg.debugCalls == 1 && Iceberg.infoCalls == 0,
            "CCE must log at DEBUG, not INFO");
        logFail.invoke(null, carverStack, new IllegalStateException("other error"));
        check(Iceberg.debugCalls == 1 && Iceberg.infoCalls == 1,
            "Non-CCE exception must continue logging at INFO");

        System.out.println("UNIT_TESTS=PASS");
    }
}
"""


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    low = name.lower()
    if (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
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
                        raise RuntimeError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(info.filename, info.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in output JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_tools(tmp: Path, asm_dir: str | None) -> tuple[str, str, str, Path, Path]:
    asm_cp = find_asm_classpath(asm_dir)
    javac, java_exe = find_java_tools()

    stub_src = tmp / "stub_src"
    stub_out = tmp / "stub_out"
    stub_out.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-d", str(stub_out), *stub_files], check=True)

    patch_src = tmp / "PatchIcebergEntityCollector.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_collector = stub_out / "com/anthonyhilyard/iceberg/util/EntityCollector.class"
    stub_player = stub_out / "com/anthonyhilyard/iceberg/util/OalgoDummyPlayerStub.class"
    return cp, javac, java_exe, stub_collector, stub_player


def resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def run_mode(
    jar_path: Path,
    apply: bool,
    cp: str,
    java_exe: str,
    stub_collector: Path,
    stub_player: Path,
    tmp: Path,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if COLLECTOR_CLASS not in names or DUMMY_PLAYER_CLASS not in names:
            print(f"ERROR: Missing expected EntityCollector entries in {jar_path}", file=sys.stderr)
            return 2
        collector_raw = zf.read(COLLECTOR_CLASS)
        dummy_raw = zf.read(DUMMY_PLAYER_CLASS)

    in_collector = tmp / "EntityCollector.in.class"
    in_dummy = tmp / "EntityCollector2.in.class"
    out_collector = tmp / "EntityCollector.out.class"
    out_dummy = tmp / "EntityCollector2.out.class"
    for p in (out_collector, out_dummy):
        if p.exists():
            p.unlink()
    in_collector.write_bytes(collector_raw)
    in_dummy.write_bytes(dummy_raw)

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [
            java_exe,
            "-cp",
            cp,
            "PatchIcebergEntityCollector",
            mode,
            str(in_collector),
            str(in_dummy),
            str(stub_collector),
            str(stub_player),
            str(out_collector),
            str(out_dummy),
        ],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()

    if not apply:
        if proc.returncode == 0:
            print(f"OK {jar_path.name}: {msg}")
            return 0
        if proc.returncode == 1:
            print(f"UNPATCHED {jar_path.name}: {msg}")
            return 1
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2

    if proc.returncode != 0:
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    if out_collector.exists():
        new_c = out_collector.read_bytes()
        if new_c != collector_raw:
            replacements[COLLECTOR_CLASS] = new_c
    if out_dummy.exists():
        new_d = out_dummy.read_bytes()
        if new_d != dummy_raw:
            replacements[DUMMY_PLAYER_CLASS] = new_d

    if not replacements:
        print(f"OK {jar_path.name}: ALREADY_PATCHED")
        return 0
    rewrite_jar_clean(jar_path, replacements)
    print(f"PATCHED {jar_path.name}: {len(replacements)} classes ({msg}) sha256={sha256_file(jar_path)}")
    return 0


def run_behavioral_unit_tests(jar_path: Path, javac: str, java_exe: str, tmp: Path) -> str:
    ut_src = tmp / "ut_src"
    ut_out = tmp / "ut_out"
    ut_out.mkdir(parents=True, exist_ok=True)
    java_files: list[str] = []
    for rel, content in UNIT_TEST_STUBS.items():
        path = ut_src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        java_files.append(str(path))
    harness = ut_src / "EntityCollectorUnitTest.java"
    harness.write_text(UNIT_TEST_HARNESS.lstrip(), encoding="utf-8")
    java_files.append(str(harness))
    subprocess.run([javac, "-d", str(ut_out), *java_files], check=True)

    c_path = tmp / "ut_collector.class"
    d_path = tmp / "ut_dummy.class"
    ec1_path = tmp / "ut_ec1.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        c_path.write_bytes(zf.read(COLLECTOR_CLASS))
        d_path.write_bytes(zf.read(DUMMY_PLAYER_CLASS))
        ec1_path.write_bytes(zf.read("com/anthonyhilyard/iceberg/util/EntityCollector$1.class"))

    proc = subprocess.run(
        [
            java_exe,
            "-Xverify:all",
            "-cp",
            str(ut_out),
            "EntityCollectorUnitTest",
            str(c_path),
            str(d_path),
            str(ec1_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Unit tests failed:\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def run_self_test(
    jar_path: Path,
    cp: str,
    javac: str,
    java_exe: str,
    stub_collector: Path,
    stub_player: Path,
    tmp: Path,
) -> int:
    work1 = tmp / "st1.jar"
    work2 = tmp / "st2.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)

    c0 = run_mode(work1, False, cp, java_exe, stub_collector, stub_player, tmp)
    if c0 != 1:
        print(f"SELF_TEST FAIL: expected unpatched exit 1, got {c0}", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_collector, stub_player, tmp) != 0:
        return 2
    if run_mode(work2, True, cp, java_exe, stub_collector, stub_player, tmp) != 0:
        return 2
    sha1 = sha256_file(work1)
    sha2 = sha256_file(work2)
    if sha1 != sha2:
        print(f"SELF_TEST FAIL: non-deterministic output {sha1} != {sha2}", file=sys.stderr)
        return 2
    if run_mode(work1, False, cp, java_exe, stub_collector, stub_player, tmp) != 0:
        print("SELF_TEST FAIL: check after apply != 0", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_collector, stub_player, tmp) != 0:
        return 2
    if sha256_file(work1) != sha1:
        print("SELF_TEST FAIL: non-idempotent second apply", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as old, zipfile.ZipFile(work1, "r") as new:
        old_names = [n for n in old.namelist() if not is_signature_entry(n)]
        if old_names != new.namelist():
            print("SELF_TEST FAIL: unexpected entry list diff", file=sys.stderr)
            return 2
        for n in old_names:
            if n not in (COLLECTOR_CLASS, DUMMY_PLAYER_CLASS) and old.read(n) != new.read(n):
                print(f"SELF_TEST FAIL: unrelated entry modified: {n}", file=sys.stderr)
                return 2
    ut_out = run_behavioral_unit_tests(work1, javac, java_exe, tmp)
    if "UNIT_TESTS=PASS" not in ut_out:
        print(f"SELF_TEST FAIL: unit tests did not pass: {ut_out}", file=sys.stderr)
        return 2
    print(f"SELF_TEST PASS: NEG=True DET=True IDEM=True {ut_out} sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run NEG/apply/DET/IDEM/check/JVM unit tests")
    parser.add_argument("target", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_iceberg_ec_") as td:
            tmp = Path(td)
            cp, javac, java_exe, stub_collector, stub_player = compile_tools(tmp, args.asm_dir)
            if args.self_test:
                return run_self_test(jar_path, cp, javac, java_exe, stub_collector, stub_player, tmp)
            return run_mode(jar_path, args.apply, cp, java_exe, stub_collector, stub_player, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
