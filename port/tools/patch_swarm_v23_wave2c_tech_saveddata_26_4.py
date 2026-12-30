#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + JSON patcher for Wave 2C tech SavedDataType caching & log cleanup (#3459).

Targets (all tech suites owned by tech-fixer-1, zero overlap with other workers):
1. `Titanium-Suite-26.4.jar`:
   - `com/hrznstudio/titanium/block_network/NetworkManager.get(ServerLevel)`:
     Caches `NetworkManager` per `ServerLevel` in `Collections.synchronizedMap(new WeakHashMap<>())`,
     eliminating per-call `new SavedDataType<>(..., CompoundTag.CODEC.xmap(...))` + `SavedDataType.equals()`
     churn on every block/network tick.
2. `Oritech-Suite-26.4.jar`:
   - `rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity$PipeNetworkData.createType(String)`:
     Caches `SavedDataType` per pipe network name in `ConcurrentHashMap<String, SavedDataType>`,
     giving O(1) reference-equality hits in `SavedDataStorage` and zero per-call allocation.
3. `AE2-Suite-26.4.jar` (merged-suites-v5):
   - `com/moakiee/ae2lt/logic/energy/WirelessEnergyLedger.get(MinecraftServer)`:
     Caches per `MinecraftServer` in `Collections.synchronizedMap(new WeakHashMap<>())` (matching
     `WirelessEnergyAdmissions` / `WirelessEnergyEndpoints`).
   - `com/moakiee/ae2lt/machine/largeoverload/LargeFactoryLedger.get(ServerLevel)`:
     Caches per `MinecraftServer` (`level.getServer()`) in `Collections.synchronizedMap(new WeakHashMap<>())`.
4. `McJty-Suite-26.4.jar`:
   - `mcjty/lib/worlddata/AbstractWorldData.getData(Level, Function, Supplier, String)`:
     Caches per `(Level, String)` in a synchronized `WeakHashMap<Level, ConcurrentHashMap<String, Object>>`,
     eliminating per-call `new SavedDataType<>(..., CompoundTag.CODEC.xmap(...))`.
5. `AdAstra-Suite-26.4.jar` (merged-suites-v5):
   - `earth/terrarium/adastra/common/blockentities/machines/CoalGeneratorBlockEntity.createMenu(...)`:
     Removes `AdAstra.LOGGER.info("{}", this.dataAccess)` menu-open log spam.
6. `CC-Suite-26.4.jar`:
   - `assets/advancedperipherals/patchouli_books/manual/*/entries/peripherals/colony_integrator.json`:
     Adds `"flag": "mod:minecolonies"` so Patchouli cleanly skips the entry when MineColonies is
     absent instead of logging a missing-recipe warning.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` + explicit `F_FULL`
`FrameNode`s + `BasicVerifier`). Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JARS = {
    "titanium": Path(r"C:\oalgocraft\_build\merged-suites-v4\Titanium-Suite-26.4.jar"),
    "oritech": Path(r"C:\oalgocraft\_build\missing-mods-staged\Oritech-Suite-26.4.jar"),
    "ae2": Path(r"C:\oalgocraft\_build\merged-suites-v5\AE2-Suite-26.4.jar"),
    "mcjty": Path(r"C:\oalgocraft\_build\merged-suites-v4\McJty-Suite-26.4.jar"),
    "adastra": Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar"),
    "cc": Path(r"C:\oalgocraft\_build\merged-suites-v4\CC-Suite-26.4.jar"),
}

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchWave2CTech {
    private static final String CACHE_FIELD = "OALGO$CACHE";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static void ensureStaticFieldInit(ClassNode cn, String fieldName, String fieldDesc, InsnList initValueInsns) {
        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                fieldName,
                fieldDesc,
                null,
                null
            ));
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        }
        InsnList ins = new InsnList();
        ins.add(initValueInsns);
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, fieldDesc));
        clinit.instructions.insert(ins);
    }

    private static InsnList newSyncWeakHashMap() {
        InsnList il = new InsnList();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/WeakHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "synchronizedMap",
            "(Ljava/util/Map;)Ljava/util/Map;", false));
        return il;
    }

    private static InsnList newConcurrentHashMap() {
        InsnList il = new InsnList();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        return il;
    }

    /**
     * Wraps a 1-arg static method `static R m(K key)` with a synchronized WeakHashMap<K, R> cache.
     * If `keyTransformOwner != null`, transforms arg 0 via `INVOKEVIRTUAL keyTransformOwner.keyTransformName()keyTransformDesc`.
     */
    private static void wrapOneArgWeakMap(
            ClassNode cn,
            MethodNode mn,
            String argInternalName,
            String retInternalName,
            String keyTransformOwner,
            String keyTransformName,
            String keyTransformDesc,
            boolean afterSameThreadCheck) {
        ensureStaticFieldInit(cn, CACHE_FIELD, "Ljava/util/Map;", newSyncWeakHashMap());

        AbstractInsnNode insertAfter = null;
        if (afterSameThreadCheck) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.ATHROW) {
                    // Insert right after the ATHROW's following label/frame (the main path after isSameThread check)
                    AbstractInsnNode cur = n.getNext();
                    while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
                        cur = cur.getNext();
                    }
                    if (cur != null) {
                        insertAfter = cur.getPrevious();
                    }
                    break;
                }
            }
        }

        // Fast-path: Object cached = OALGO$CACHE.get(key); if (cached != null) return (R) cached;
        LabelNode miss = new LabelNode();
        InsnList head = new InsnList();
        head.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/Map;"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        if (keyTransformOwner != null) {
            head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, keyTransformOwner, keyTransformName, keyTransformDesc, false));
        }
        head.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        head.add(new InsnNode(Opcodes.DUP));
        head.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        head.add(new TypeInsnNode(Opcodes.CHECKCAST, retInternalName));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(miss);
        head.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{argInternalName}, 1, new Object[]{"java/lang/Object"}));
        head.add(new InsnNode(Opcodes.POP));

        if (insertAfter != null) {
            mn.instructions.insert(insertAfter, head);
        } else {
            mn.instructions.insert(head);
        }

        // Before every original ARETURN (skip the one we just inserted):
        // Stack has [val]. Store OALGO$CACHE.put(key, val) keeping [val] on stack!
        AbstractInsnNode skipRet = head.getLast(); // note: head was emptied into mn.instructions
        int retCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                retCount++;
                if (retCount == 1) continue; // skip our fast-path ARETURN
                InsnList put = new InsnList();
                put.add(new InsnNode(Opcodes.DUP)); // [val, val]
                put.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/Map;")); // [val, val, map]
                put.add(new InsnNode(Opcodes.SWAP)); // [val, map, val]
                put.add(new VarInsnNode(Opcodes.ALOAD, 0)); // [val, map, val, arg0]
                if (keyTransformOwner != null) {
                    put.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, keyTransformOwner, keyTransformName, keyTransformDesc, false));
                }
                put.add(new InsnNode(Opcodes.SWAP)); // [val, map, key, val]
                put.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                put.add(new InsnNode(Opcodes.POP)); // [val]
                mn.instructions.insertBefore(n, put);
            }
        }
        if (retCount < 2) {
            throw new IllegalStateException("Expected original ARETURN in " + cn.name + "." + mn.name);
        }
    }

    private static void wrapStringConcurrentMap(ClassNode cn, MethodNode mn, String retInternalName) {
        ensureStaticFieldInit(cn, CACHE_FIELD, "Ljava/util/concurrent/ConcurrentHashMap;", newConcurrentHashMap());

        LabelNode miss = new LabelNode();
        InsnList head = new InsnList();
        head.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/concurrent/ConcurrentHashMap;"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        head.add(new InsnNode(Opcodes.DUP));
        head.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        head.add(new TypeInsnNode(Opcodes.CHECKCAST, retInternalName));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(miss);
        head.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 1, new Object[]{"java/lang/Object"}));
        head.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(head);

        int retCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                retCount++;
                if (retCount == 1) continue;
                InsnList put = new InsnList();
                put.add(new InsnNode(Opcodes.DUP));
                put.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/concurrent/ConcurrentHashMap;"));
                put.add(new InsnNode(Opcodes.SWAP));
                put.add(new VarInsnNode(Opcodes.ALOAD, 0));
                put.add(new InsnNode(Opcodes.SWAP));
                put.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent",
                    "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                put.add(new InsnNode(Opcodes.POP));
                mn.instructions.insertBefore(n, put);
            }
        }
        if (retCount < 2) {
            throw new IllegalStateException("Expected original ARETURN in " + cn.name + "." + mn.name);
        }
    }

    private static void patchMcJtyAbstractWorldData(ClassNode cn, MethodNode mn) {
        ensureStaticFieldInit(cn, CACHE_FIELD, "Ljava/util/Map;", newSyncWeakHashMap());

        // Helper 1: private static Object oalgo$cacheGet(Level, String)
        MethodNode getM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$cacheGet", "(Lnet/minecraft/world/level/Level;Ljava/lang/String;)Ljava/lang/Object;", null, null);
        LabelNode retNull = new LabelNode();
        InsnList gl = getM.instructions;
        gl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/Map;"));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        gl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        gl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gl.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        gl.add(new InsnNode(Opcodes.ARETURN));
        gl.add(retNull);
        gl.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/minecraft/world/level/Level", "java/lang/String"}, 0, new Object[]{}));
        gl.add(new InsnNode(Opcodes.ACONST_NULL));
        gl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getM);

        // Helper 2: private static void oalgo$cachePut(Level, String, Object)
        MethodNode putM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$cachePut", "(Lnet/minecraft/world/level/Level;Ljava/lang/String;Ljava/lang/Object;)V", null, null);
        LabelNode hasInner = new LabelNode();
        InsnList pl = putM.instructions;
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/Map;"));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        pl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap"));
        pl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pl.add(new JumpInsnNode(Opcodes.IFNONNULL, hasInner));
        pl.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        pl.add(new InsnNode(Opcodes.DUP));
        pl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        pl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        pl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, CACHE_FIELD, "Ljava/util/Map;"));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        pl.add(new InsnNode(Opcodes.POP));
        pl.add(hasInner);
        pl.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"net/minecraft/world/level/Level", "java/lang/String", "java/lang/Object",
                "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[]{}));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        pl.add(new InsnNode(Opcodes.POP));
        pl.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(putM);

        // Insert fast-path AFTER client-side check ATHROW in getData
        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ATHROW) {
                AbstractInsnNode cur = n.getNext();
                while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
                    cur = cur.getNext();
                }
                if (cur != null) insertAfter = cur.getPrevious();
                break;
            }
        }
        if (insertAfter == null) {
            throw new IllegalStateException("Missing client-side ATHROW in AbstractWorldData.getData");
        }

        LabelNode miss = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new VarInsnNode(Opcodes.ALOAD, 3));
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$cacheGet",
            "(Lnet/minecraft/world/level/Level;Ljava/lang/String;)Ljava/lang/Object;", false));
        head.add(new InsnNode(Opcodes.DUP));
        head.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        head.add(new TypeInsnNode(Opcodes.CHECKCAST, "mcjty/lib/worlddata/AbstractWorldData"));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(miss);
        head.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"net/minecraft/world/level/Level", "java/util/function/Function",
                "java/util/function/Supplier", "java/lang/String"},
            1, new Object[]{"java/lang/Object"}));
        head.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(insertAfter, head);

        int retCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                retCount++;
                if (retCount == 1) continue;
                InsnList put = new InsnList();
                put.add(new InsnNode(Opcodes.DUP)); // [val, val]
                put.add(new VarInsnNode(Opcodes.ALOAD, 0)); // [val, val, level]
                put.add(new InsnNode(Opcodes.SWAP)); // [val, level, val]
                put.add(new VarInsnNode(Opcodes.ALOAD, 3)); // [val, level, val, name]
                put.add(new InsnNode(Opcodes.SWAP)); // [val, level, name, val]
                put.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$cachePut",
                    "(Lnet/minecraft/world/level/Level;Ljava/lang/String;Ljava/lang/Object;)V", false));
                mn.instructions.insertBefore(n, put);
            }
        }
        if (retCount < 2) {
            throw new IllegalStateException("Expected original ARETURN in AbstractWorldData.getData");
        }
    }

    private static boolean isCoalGenClean(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && "org/slf4j/Logger".equals(m.owner)
                    && "info".equals(m.name)) {
                return false;
            }
        }
        return true;
    }

    private static void patchCoalGenCreateMenu(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && "org/slf4j/Logger".equals(m.owner)
                    && "info".equals(m.name)
                    && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(m.desc)) {
                AbstractInsnNode p1 = m.getPrevious(); // GETFIELD dataAccess
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // ALOAD 0
                AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null; // LDC "{}"
                AbstractInsnNode p4 = p3 != null ? p3.getPrevious() : null; // GETSTATIC LOGGER
                if (p4 instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                        && p3 instanceof LdcInsnNode l && "{}".equals(l.cst)
                        && p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                        && p1 instanceof FieldInsnNode f2 && f2.getOpcode() == Opcodes.GETFIELD) {
                    mn.instructions.remove(p4);
                    mn.instructions.remove(p3);
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(m);
                    return;
                }
            }
        }
        throw new IllegalStateException("Could not find LOGGER.info(\"{}\", this.dataAccess) in createMenu");
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchWave2CTech <kind> <check|apply> <in.class> [out.class]");
            System.exit(2);
        }
        String kind = args[0];
        String mode = args[1];
        byte[] inBytes = Files.readAllBytes(Path.of(args[2]));
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);

        boolean done;
        switch (kind) {
            case "titanium_nm":
            case "oritech_pipe":
            case "ae2lt_wel":
            case "ae2lt_lfl":
            case "mcjty_wd":
                done = hasField(cn, CACHE_FIELD);
                break;
            case "adastra_coal": {
                MethodNode mn = findMethod(cn, "createMenu",
                    "(ILnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/inventory/AbstractContainerMenu;");
                if (mn == null) throw new IllegalStateException("Missing createMenu");
                done = isCoalGenClean(mn);
                break;
            }
            default:
                throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if ("check".equals(mode)) {
            System.exit(done ? 0 : 1);
        }
        if (!done) {
            switch (kind) {
                case "titanium_nm": {
                    MethodNode mn = findMethod(cn, "get",
                        "(Lnet/minecraft/server/level/ServerLevel;)Lcom/hrznstudio/titanium/block_network/NetworkManager;");
                    if (mn == null) throw new IllegalStateException("Missing NetworkManager.get");
                    wrapOneArgWeakMap(cn, mn,
                        "net/minecraft/server/level/ServerLevel",
                        "com/hrznstudio/titanium/block_network/NetworkManager",
                        null, null, null, false);
                    break;
                }
                case "oritech_pipe": {
                    MethodNode mn = findMethod(cn, "createType",
                        "(Ljava/lang/String;)Lnet/minecraft/world/level/saveddata/SavedDataType;");
                    if (mn == null) throw new IllegalStateException("Missing PipeNetworkData.createType");
                    wrapStringConcurrentMap(cn, mn, "net/minecraft/world/level/saveddata/SavedDataType");
                    break;
                }
                case "ae2lt_wel": {
                    MethodNode mn = findMethod(cn, "get",
                        "(Lnet/minecraft/server/MinecraftServer;)Lcom/moakiee/ae2lt/logic/energy/WirelessEnergyLedger;");
                    if (mn == null) throw new IllegalStateException("Missing WirelessEnergyLedger.get");
                    wrapOneArgWeakMap(cn, mn,
                        "net/minecraft/server/MinecraftServer",
                        "com/moakiee/ae2lt/logic/energy/WirelessEnergyLedger",
                        null, null, null, true);
                    break;
                }
                case "ae2lt_lfl": {
                    MethodNode mn = findMethod(cn, "get",
                        "(Lnet/minecraft/server/level/ServerLevel;)Lcom/moakiee/ae2lt/machine/largeoverload/LargeFactoryLedger;");
                    if (mn == null) throw new IllegalStateException("Missing LargeFactoryLedger.get");
                    wrapOneArgWeakMap(cn, mn,
                        "net/minecraft/server/level/ServerLevel",
                        "com/moakiee/ae2lt/machine/largeoverload/LargeFactoryLedger",
                        "net/minecraft/server/level/ServerLevel", "getServer", "()Lnet/minecraft/server/MinecraftServer;",
                        false);
                    break;
                }
                case "mcjty_wd": {
                    MethodNode mn = findMethod(cn, "getData",
                        "(Lnet/minecraft/world/level/Level;Ljava/util/function/Function;Ljava/util/function/Supplier;Ljava/lang/String;)Lmcjty/lib/worlddata/AbstractWorldData;");
                    if (mn == null) throw new IllegalStateException("Missing AbstractWorldData.getData");
                    patchMcJtyAbstractWorldData(cn, mn);
                    break;
                }
                case "adastra_coal": {
                    MethodNode mn = findMethod(cn, "createMenu",
                        "(ILnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/world/inventory/AbstractContainerMenu;");
                    patchCoalGenCreateMenu(mn);
                    break;
                }
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(Path.of(args[3]), outBytes);
    }
}
"""

CLASS_TARGETS: dict[str, list[tuple[str, str]]] = {
    "titanium": [("titanium_nm", "com/hrznstudio/titanium/block_network/NetworkManager.class")],
    "oritech": [("oritech_pipe", "rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity$PipeNetworkData.class")],
    "ae2": [
        ("ae2lt_wel", "com/moakiee/ae2lt/logic/energy/WirelessEnergyLedger.class"),
        ("ae2lt_lfl", "com/moakiee/ae2lt/machine/largeoverload/LargeFactoryLedger.class"),
    ],
    "mcjty": [("mcjty_wd", "mcjty/lib/worlddata/AbstractWorldData.class")],
    "adastra": [("adastra_coal", "earth/terrarium/adastra/common/blockentities/machines/CoalGeneratorBlockEntity.class")],
}


def find_asm_jars() -> list[Path]:
    candidates: list[Path] = []
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle"))
    for root in [Path(r"C:\oalgocraft\_build"), gradle_home / "caches"]:
        if not root.exists():
            continue
        for pat in ("asm-9.*.jar", "asm-tree-9.*.jar", "asm-analysis-9.*.jar"):
            for p in root.rglob(pat):
                if "sources" not in p.name and "javadoc" not in p.name:
                    candidates.append(p)
    by_prefix: dict[str, Path] = {}
    for p in sorted(candidates):
        by_prefix[p.name.rsplit("-", 1)[0]] = p
    required = ["asm", "asm-tree", "asm-analysis"]
    missing = [r for r in required if r not in by_prefix]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x jars: {missing}")
    return [by_prefix[r] for r in required]


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> str:
    src = tmp_dir / "PatchWave2CTech.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "replace"))
    return cp + os.pathsep + str(tmp_dir)


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            new_info.external_attr = info.external_attr
            if info.filename in replacements:
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, replacements[info.filename])
            else:
                new_info.compress_type = info.compress_type
                zout.writestr(new_info, zin.read(info.filename))
    os.replace(tmp_jar, jar_path)


def check_cc_json(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        entries = [n for n in zf.namelist() if n.endswith("/entries/peripherals/colony_integrator.json")]
        if not entries:
            return False
        for e in entries:
            obj = json.loads(zf.read(e).decode("utf-8"))
            if obj.get("flag") != "mod:minecolonies":
                return False
    return True


def apply_cc_json(jar_path: Path) -> bool:
    if check_cc_json(jar_path):
        return False
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for e in zf.namelist():
            if e.endswith("/entries/peripherals/colony_integrator.json"):
                obj = json.loads(zf.read(e).decode("utf-8"))
                obj["flag"] = "mod:minecolonies"
                repls[e] = (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    rewrite_jar(jar_path, repls)
    return True


def check_suite(suite: str, jar_path: Path, cp: str, tmp_dir: Path) -> bool:
    if suite == "cc":
        return check_cc_json(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in CLASS_TARGETS[suite]:
            p = tmp_dir / f"{kind}_chk.class"
            p.write_bytes(zf.read(entry))
            res = subprocess.run(["java", "-cp", cp, "PatchWave2CTech", kind, "check", str(p)], capture_output=True)
            if res.returncode != 0:
                return False
    return True


def apply_suite(suite: str, jar_path: Path, cp: str, tmp_dir: Path) -> bool:
    if suite == "cc":
        return apply_cc_json(jar_path)
    if check_suite(suite, jar_path, cp, tmp_dir):
        return False
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in CLASS_TARGETS[suite]:
            pin = tmp_dir / f"{kind}_in.class"
            pout = tmp_dir / f"{kind}_out.class"
            pin.write_bytes(zf.read(entry))
            res = subprocess.run(["java", "-cp", cp, "PatchWave2CTech", kind, "apply", str(pin), str(pout)], capture_output=True)
            if res.returncode != 0:
                raise RuntimeError(f"{kind} failed: " + res.stderr.decode("utf-8", "replace"))
            repls[entry] = pout.read_bytes()
    rewrite_jar(jar_path, repls)
    return True


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def self_test(suites: list[str], jars: dict[str, Path], cp: str) -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        bad_cls = tmp / "bad.class"
        bad_cls.write_bytes(b"not a class")
        neg = subprocess.run(["java", "-cp", cp, "PatchWave2CTech", "titanium_nm", "check", str(bad_cls)], capture_output=True).returncode != 0
        for s in suites:
            src = jars[s]
            a = tmp / f"{s}_a.jar"
            b = tmp / f"{s}_b.jar"
            shutil.copy2(src, a)
            shutil.copy2(src, b)
            apply_suite(s, a, cp, tmp)
            sha1 = sha256_file(a)
            changed2 = apply_suite(s, a, cp, tmp)
            sha2 = sha256_file(a)
            idem = (not changed2) and (sha1 == sha2) and check_suite(s, a, cp, tmp)
            apply_suite(s, b, cp, tmp)
            det = (sha1 == sha256_file(b))
            with zipfile.ZipFile(a, "r") as zf:
                tz = zf.testzip()
                bad_jij = [i.filename for i in zf.infolist() if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED]
            print(f"SELF_TEST[{s}] IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={len(bad_jij)} sha256={sha1}")
            if not (idem and det and neg and tz is None and not bad_jij):
                sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["all", *DEFAULT_JARS.keys()], default="all")
    ap.add_argument("--mods-dir", type=Path, default=None,
                    help="Override target mods directory containing the suite JARs")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    jars = (
        {k: args.mods_dir / p.name for k, p in DEFAULT_JARS.items()}
        if args.mods_dir is not None
        else DEFAULT_JARS
    )
    suites = list(jars.keys()) if args.suite == "all" else [args.suite]
    asm_jars = find_asm_jars()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cp = compile_helper(tmp, asm_jars)
        if args.self_test:
            self_test(suites, jars, cp)
            return 0
        if args.check:
            all_ok = True
            for s in suites:
                ok = check_suite(s, jars[s], cp, tmp)
                print(f"CHECK[{s}]={'PATCHED' if ok else 'UNPATCHED'} jar={jars[s]}")
                all_ok = all_ok and ok
            return 0 if all_ok else 1
        for s in suites:
            changed = apply_suite(s, jars[s], cp, tmp)
            print(f"APPLY[{s}] changed={changed} sha256={sha256_file(jars[s])}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
