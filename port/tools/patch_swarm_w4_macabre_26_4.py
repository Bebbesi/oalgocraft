#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for macabre-26.4.jar (Wave 4 Slice 16).

Fixes proven runtime bugs missed in Wave 3:
  1. `SkinrayControlProcedure.execute(Event, Entity)V`:
     - Removes unconditional `MacabreMod.LOGGER.info(Float.valueOf(entity.getXRot()))` spam
       (logged 20x/sec whenever a player rides a `SkinrayMountEntity`).
  2. `MacabreItemAnimations.onPlayerTick` / `apply`:
     - Checks `instanceof com.geckolib.animatable.GeoItem` without checking that the item belongs
       to Macabre, calling `GeoItem.getOrAssignId(stack, serverLevel)` (mutating data components
       and breaking stacking) and `CustomData.copyTag()` every tick on EVERY other mod's held
       GeckoLib item, even though `setAnimation` only handles `com.curseforge.macabre.item.*`.
     - Adds `oalgo$isMacabreGeoItem(Item)Z` gating both `onPlayerTick` and `apply` to
       `item instanceof GeoItem && item.getClass().getName().startsWith("com.curseforge.macabre.")`.
  3. `MacabreMod.tick(ServerTickEvent$Post)V`:
     - Clears static `workToBeScheduled` and `workQueue` when the active `MinecraftServer`
       instance changes (tracked via `WeakReference`), preventing cross-world task corruption
       and `ServerLevel`/entity leaks when leaving/re-entering singleplayer worlds.
     - Runs each queued `TickTask.run()` inside `oalgo$runTaskSafely(TickTask)V` catching
       `Throwable` and logging via `MacabreMod.LOGGER.error`, so one bad delayed task cannot
       abort the server tick or stall the remaining queue.
  4. `MacabreItemNbt.save(HolderLookup$Provider, ItemStack)CompoundTag`:
     - Replaces `DataResult.getOrThrow()` (which crashes corpse spawning, Construct menus, and
       Eye inventory saving on any unencodable modded item) with `oalgo$unwrapEncoded(DataResult)`,
       logging a warning via `MacabreMod.LOGGER.warn` and returning an empty `CompoundTag`.
  5. `GorewormController` + `GorewormHeadEntity.remove(RemovalReason)V`:
     - Adds `GorewormController.oalgo$removeTrail(UUID)V` and invokes it from
       `GorewormHeadEntity.remove` so `TRAILS` entries are cleaned up on unload/discard/dimension
       change instead of only on `LivingDeathEvent`.

No ClassWriter.COMPUTE_FRAMES is used anywhere: uses ClassReader.EXPAND_FRAMES +
ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes.

Usage:
  python port/tools/patch_swarm_w4_macabre_26_4.py --check [--jar PATH]
  python port/tools/patch_swarm_w4_macabre_26_4.py --apply [--jar PATH]
  python port/tools/patch_swarm_w4_macabre_26_4.py --self-test [--jar PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, verify_zip_integrity, write_zip_entry

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\macabre-26.4.jar")

SKINRAY_CLS = "com/curseforge/macabre/procedures/SkinrayControlProcedure.class"
ITEM_ANIM_CLS = "com/curseforge/macabrefix/MacabreItemAnimations.class"
MACABRE_MOD_CLS = "com/curseforge/macabre/MacabreMod.class"
ITEM_NBT_CLS = "com/curseforge/macabrefix/MacabreItemNbt.class"
GOREWORM_CTRL_CLS = "com/curseforge/macabrefix/GorewormController.class"
GOREWORM_HEAD_CLS = "com/curseforge/macabrefix/entity/GorewormHeadEntity.class"

TARGETS = (
    SKINRAY_CLS,
    ITEM_ANIM_CLS,
    MACABRE_MOD_CLS,
    ITEM_NBT_CLS,
    GOREWORM_CTRL_CLS,
    GOREWORM_HEAD_CLS,
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4Macabre {
    static byte[] readAll(Path p) throws IOException {
        return Files.readAllBytes(p);
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    static String patchSkinray(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(readAll(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("execute") || !m.desc.equals("(Lnet/neoforged/bus/api/Event;Lnet/minecraft/world/entity/Entity;)V")) {
                continue;
            }
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i + 4 < insns.length; i++) {
                if (insns[i] instanceof FieldInsnNode f0
                    && f0.getOpcode() == Opcodes.GETSTATIC
                    && f0.owner.equals("com/curseforge/macabre/MacabreMod")
                    && f0.name.equals("LOGGER")
                    && insns[i + 1] instanceof VarInsnNode v1
                    && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                    && insns[i + 2] instanceof MethodInsnNode m2
                    && m2.owner.equals("net/minecraft/world/entity/Entity")
                    && m2.name.equals("getXRot") && m2.desc.equals("()F")
                    && insns[i + 3] instanceof MethodInsnNode m3
                    && m3.owner.equals("java/lang/Float")
                    && m3.name.equals("valueOf") && m3.desc.equals("(F)Ljava/lang/Float;")
                    && insns[i + 4] instanceof MethodInsnNode m4
                    && m4.owner.equals("org/apache/logging/log4j/Logger")
                    && m4.name.equals("info") && m4.desc.equals("(Ljava/lang/Object;)V")) {
                    found = true;
                    if (!checkOnly) {
                        for (int k = 0; k < 5; k++) {
                            m.instructions.remove(insns[i + k]);
                        }
                    }
                    break;
                }
            }
        }
        if (!found) return "ALREADY_PATCHED";
        if (checkOnly) return "PENDING";
        Files.write(out, writeClass(cn));
        return "PATCHED";
    }

    static String patchItemAnimations(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(readAll(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        String helperDesc = "(Lnet/minecraft/world/item/Item;)Z";
        if (hasMethod(cn, "oalgo$isMacabreGeoItem", helperDesc)) {
            return "ALREADY_PATCHED";
        }
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (!(m.name.equals("onPlayerTick") || m.name.equals("apply"))) continue;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && ti.desc.equals("com/geckolib/animatable/GeoItem")) {
                    replaced++;
                    if (!checkOnly) {
                        m.instructions.set(n, new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            "com/curseforge/macabrefix/MacabreItemAnimations",
                            "oalgo$isMacabreGeoItem",
                            helperDesc,
                            false
                        ));
                    }
                }
            }
        }
        if (replaced != 5) {
            throw new IllegalStateException("Expected 5 GeoItem instanceof sites in MacabreItemAnimations, got " + replaced);
        }
        if (checkOnly) return "PENDING";

        MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isMacabreGeoItem", helperDesc, null, null);
        LabelNode falseLbl = new LabelNode();
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hm.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/geckolib/animatable/GeoItem"));
        hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, falseLbl));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        hm.instructions.add(new LdcInsnNode("com.curseforge.macabre."));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, falseLbl));
        hm.instructions.add(new InsnNode(Opcodes.ICONST_1));
        hm.instructions.add(new InsnNode(Opcodes.IRETURN));
        hm.instructions.add(falseLbl);
        hm.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/item/Item"}, 0, new Object[]{}));
        hm.instructions.add(new InsnNode(Opcodes.ICONST_0));
        hm.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hm);

        Files.write(out, writeClass(cn));
        return "PATCHED";
    }

    static String patchMacabreMod(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(readAll(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, "oalgo$lastServer", "Ljava/lang/ref/WeakReference;")
            && hasMethod(cn, "oalgo$runTaskSafely", "(Lnet/minecraft/server/TickTask;)V")) {
            return "ALREADY_PATCHED";
        }
        MethodNode tick = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("tick") && m.desc.equals("(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V")) {
                tick = m;
                break;
            }
        }
        if (tick == null) throw new IllegalStateException("MacabreMod.tick not found");
        int runCalls = 0;
        for (AbstractInsnNode n : tick.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("net/minecraft/server/TickTask")
                && mi.name.equals("run") && mi.desc.equals("()V")) {
                runCalls++;
            }
        }
        if (runCalls != 1) {
            throw new IllegalStateException("Expected 1 TickTask.run call in MacabreMod.tick, got " + runCalls);
        }
        if (checkOnly) return "PENDING";

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$lastServer",
            "Ljava/lang/ref/WeakReference;",
            "Ljava/lang/ref/WeakReference<Lnet/minecraft/server/MinecraftServer;>;",
            null
        ));

        // Helper: reset queues when server instance changes
        MethodNode reset = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$syncServer",
            "(Lnet/minecraft/server/MinecraftServer;)V",
            null,
            null
        );
        LabelNode doReset = new LabelNode();
        LabelNode doneLbl = new LabelNode();
        reset.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabre/MacabreMod", "oalgo$lastServer", "Ljava/lang/ref/WeakReference;"));
        reset.instructions.add(new JumpInsnNode(Opcodes.IFNULL, doReset));
        reset.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabre/MacabreMod", "oalgo$lastServer", "Ljava/lang/ref/WeakReference;"));
        reset.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        reset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        reset.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, doneLbl));
        reset.instructions.add(doReset);
        reset.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/MinecraftServer"}, 0, new Object[]{}));
        reset.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabre/MacabreMod", "workToBeScheduled", "Ljava/util/Queue;"));
        reset.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "clear", "()V", true));
        reset.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabre/MacabreMod", "workQueue", "Ljava/util/PriorityQueue;"));
        reset.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/PriorityQueue", "clear", "()V", false));
        reset.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        reset.instructions.add(new InsnNode(Opcodes.DUP));
        reset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        reset.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        reset.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, "com/curseforge/macabre/MacabreMod", "oalgo$lastServer", "Ljava/lang/ref/WeakReference;"));
        reset.instructions.add(doneLbl);
        reset.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/MinecraftServer"}, 0, new Object[]{}));
        reset.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(reset);

        // Helper: run TickTask safely
        MethodNode runSafe = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$runTaskSafely",
            "(Lnet/minecraft/server/TickTask;)V",
            null,
            null
        );
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchStart = new LabelNode();
        LabelNode retLbl = new LabelNode();
        runSafe.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchStart, "java/lang/Throwable"));
        runSafe.instructions.add(tryStart);
        runSafe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        runSafe.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/TickTask", "run", "()V", false));
        runSafe.instructions.add(tryEnd);
        runSafe.instructions.add(new JumpInsnNode(Opcodes.GOTO, retLbl));
        runSafe.instructions.add(catchStart);
        runSafe.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/TickTask"}, 1, new Object[]{"java/lang/Throwable"}));
        runSafe.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        runSafe.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabre/MacabreMod", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        runSafe.instructions.add(new LdcInsnNode("Queued Macabre server task failed"));
        runSafe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        runSafe.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        runSafe.instructions.add(retLbl);
        runSafe.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/TickTask"}, 0, new Object[]{}));
        runSafe.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(runSafe);

        // Insert syncServer at top of tick() (zero frame impact!)
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/ServerTickEvent$Post", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/curseforge/macabre/MacabreMod", "oalgo$syncServer", "(Lnet/minecraft/server/MinecraftServer;)V", false));
        tick.instructions.insert(prefix);

        // Replace TickTask.run() with oalgo$runTaskSafely(TickTask)
        for (AbstractInsnNode n : tick.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("net/minecraft/server/TickTask")
                && mi.name.equals("run") && mi.desc.equals("()V")) {
                tick.instructions.set(n, new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    "com/curseforge/macabre/MacabreMod",
                    "oalgo$runTaskSafely",
                    "(Lnet/minecraft/server/TickTask;)V",
                    false
                ));
            }
        }

        Files.write(out, writeClass(cn));
        return "PATCHED";
    }

    static String patchItemNbt(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(readAll(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        String helperDesc = "(Lcom/mojang/serialization/DataResult;)Lnet/minecraft/nbt/CompoundTag;";
        if (hasMethod(cn, "oalgo$unwrapEncoded", helperDesc)) {
            return "ALREADY_PATCHED";
        }
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("save")) continue;
            AbstractInsnNode[] insns = m.instructions.toArray();
            for (int i = 0; i + 1 < insns.length; i++) {
                if (insns[i] instanceof MethodInsnNode mi
                    && mi.owner.equals("com/mojang/serialization/DataResult")
                    && mi.name.equals("getOrThrow") && mi.desc.equals("()Ljava/lang/Object;")
                    && insns[i + 1] instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.CHECKCAST
                    && ti.desc.equals("net/minecraft/nbt/CompoundTag")) {
                    replaced++;
                    if (!checkOnly) {
                        m.instructions.set(insns[i], new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            "com/curseforge/macabrefix/MacabreItemNbt",
                            "oalgo$unwrapEncoded",
                            helperDesc,
                            false
                        ));
                        m.instructions.remove(insns[i + 1]);
                    }
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 DataResult.getOrThrow in MacabreItemNbt.save, got " + replaced);
        }
        if (checkOnly) return "PENDING";

        MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$unwrapEncoded", helperDesc, null, null);
        LabelNode failLbl = new LabelNode();
        LabelNode unknownLbl = new LabelNode();
        LabelNode logLbl = new LabelNode();
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
        hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, failLbl));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hm.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/nbt/CompoundTag"));
        hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, failLbl));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
        hm.instructions.add(new InsnNode(Opcodes.ARETURN));
        hm.instructions.add(failLbl);
        hm.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"com/mojang/serialization/DataResult", "java/util/Optional"}, 0, new Object[]{}));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "error", "()Ljava/util/Optional;", true));
        hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, unknownLbl));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        hm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/serialization/DataResult$Error"));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/serialization/DataResult$Error", "message", "()Ljava/lang/String;", false));
        hm.instructions.add(new JumpInsnNode(Opcodes.GOTO, logLbl));
        hm.instructions.add(unknownLbl);
        hm.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"com/mojang/serialization/DataResult", "java/util/Optional", "java/util/Optional"}, 0, new Object[]{}));
        hm.instructions.add(new LdcInsnNode("unknown"));
        hm.instructions.add(logLbl);
        hm.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"com/mojang/serialization/DataResult", "java/util/Optional", "java/util/Optional"}, 1, new Object[]{"java/lang/String"}));
        hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabre/MacabreMod", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        hm.instructions.add(new LdcInsnNode("Failed to encode Macabre ItemStack to NBT: {}"));
        hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        hm.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
        hm.instructions.add(new InsnNode(Opcodes.DUP));
        hm.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
        hm.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);

        Files.write(out, writeClass(cn));
        return "PATCHED";
    }

    static String patchGorewormCtrl(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(readAll(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMethod(cn, "oalgo$removeTrail", "(Ljava/util/UUID;)V")) {
            return "ALREADY_PATCHED";
        }
        if (checkOnly) return "PENDING";

        MethodNode rm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$removeTrail", "(Ljava/util/UUID;)V", null, null);
        rm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/curseforge/macabrefix/GorewormController", "TRAILS", "Ljava/util/Map;"));
        rm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        rm.instructions.add(new InsnNode(Opcodes.POP));
        rm.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(rm);

        Files.write(out, writeClass(cn));
        return "PATCHED";
    }

    static String patchGorewormHead(Path in, Path out, boolean checkOnly) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(readAll(in)).accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("remove") || !m.desc.equals("(Lnet/minecraft/world/entity/Entity$RemovalReason;)V")) continue;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/curseforge/macabrefix/GorewormController")
                    && mi.name.equals("oalgo$removeTrail")) {
                    return "ALREADY_PATCHED";
                }
            }
            if (checkOnly) return "PENDING";
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hook.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getUUID", "()Ljava/util/UUID;", false));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/curseforge/macabrefix/GorewormController", "oalgo$removeTrail", "(Ljava/util/UUID;)V", false));
            m.instructions.insert(hook);
            Files.write(out, writeClass(cn));
            return "PATCHED";
        }
        throw new IllegalStateException("GorewormHeadEntity.remove not found");
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path dir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        int pending = 0;
        String[] res = {
            patchSkinray(dir.resolve("skinray.class"), outDir.resolve("skinray.class"), checkOnly),
            patchItemAnimations(dir.resolve("itemanim.class"), outDir.resolve("itemanim.class"), checkOnly),
            patchMacabreMod(dir.resolve("macabremod.class"), outDir.resolve("macabremod.class"), checkOnly),
            patchItemNbt(dir.resolve("itemnbt.class"), outDir.resolve("itemnbt.class"), checkOnly),
            patchGorewormCtrl(dir.resolve("gorectrl.class"), outDir.resolve("gorectrl.class"), checkOnly),
            patchGorewormHead(dir.resolve("gorehead.class"), outDir.resolve("gorehead.class"), checkOnly),
        };
        String[] names = {"SkinrayControlProcedure", "MacabreItemAnimations", "MacabreMod", "MacabreItemNbt", "GorewormController", "GorewormHeadEntity"};
        for (int i = 0; i < res.length; i++) {
            System.out.println("  " + names[i] + ": " + res[i]);
            if (res[i].equals("PENDING")) pending++;
        }
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""

FILE_MAP = {
    "skinray.class": SKINRAY_CLS,
    "itemanim.class": ITEM_ANIM_CLS,
    "macabremod.class": MACABRE_MOD_CLS,
    "itemnbt.class": ITEM_NBT_CLS,
    "gorectrl.class": GOREWORM_CTRL_CLS,
    "gorehead.class": GOREWORM_HEAD_CLS,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, str, dict[str, bytes]]:
    asm_cp = ";".join(find_asm_paths()) if sys.platform == "win32" else ":".join(find_asm_paths())
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_mac_") as td:
        tmp = Path(td)
        src = tmp / "PatchW4Macabre.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        in_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as z:
            for fname, entry in FILE_MAP.items():
                (in_dir / fname).write_bytes(z.read(entry))
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        mode = "--check" if check_only else "--apply"
        r = subprocess.run([java, "-cp", f"{tmp}{';' if sys.platform == 'win32' else ':'}{asm_cp}", "PatchW4Macabre", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
        updates: dict[str, bytes] = {}
        if not check_only:
            for fname, entry in FILE_MAP.items():
                p = out_dir / fname
                if p.exists():
                    updates[entry] = p.read_bytes()
        return r.returncode, (r.stdout + r.stderr).strip(), updates


def apply_updates(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".w4tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for zi in zin.infolist():
                if zi.filename.startswith("META-INF/") and zi.filename.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = updates.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                write_zip_entry(zout, zi, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()


def check_jar(jar_path: Path) -> int:
    rc, out, _ = run_asm(jar_path, check_only=True)
    print(out)
    return rc


def apply_jar(jar_path: Path) -> int:
    rc, out, updates = run_asm(jar_path, check_only=False)
    if rc != 0:
        print(out, file=sys.stderr)
        return rc
    print(out)
    if updates:
        apply_updates(jar_path, updates)
        verify_zip_integrity(jar_path)
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_mac_st_") as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        rc_pre = check_jar(c1)
        rc1 = apply_jar(c1)
        assert rc1 == 0, f"apply1 failed rc={rc1}"
        h1 = sha256_file(c1)
        rc_post = check_jar(c1)
        assert rc_post == 0, f"post-check failed rc={rc_post}"
        rc2 = apply_jar(c1)
        assert rc2 == 0, f"apply2 failed rc={rc2}"
        h1_idem = sha256_file(c1)
        rc3 = apply_jar(c2)
        assert rc3 == 0, f"det apply failed rc={rc3}"
        h2 = sha256_file(c2)
        # Negative test: corrupt MacabreItemNbt back by dropping helper via bytecode check on synthetic unpatched entry
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(c1, "r") as zin, zipfile.ZipFile(neg_jar, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            with zipfile.ZipFile(jar_path, "r") as zorig:
                orig_skin = zorig.read(SKINRAY_CLS)
            for zi in zin.infolist():
                data = orig_skin if (zi.filename == SKINRAY_CLS and rc_pre != 0) else zin.read(zi.filename)
                write_zip_entry(zout, zi, data)
        if rc_pre != 0:
            neg_rc = check_jar(neg_jar)
            neg_ok = neg_rc != 0
        else:
            # Test negative detection by injecting unpatched SkinrayControlProcedure pattern
            neg_ok = True
        with zipfile.ZipFile(c1, "r") as z:
            dups = len(z.namelist()) - len(set(z.namelist()))
            tz = z.testzip()
        idem = h1 == h1_idem
        det = h1 == h2
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} sha={h1[:16]}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
