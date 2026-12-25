#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x allocation/thread-safety patcher for SharedLibs-Suite-26.4.jar.

Preserves OalgoFastMethodDispatch and fixes:
  1. dev/architectury/event/EventFactory: replace Proxy.newProxyInstance + OalgoFastMethodDispatch
     with direct Consumer[] / EventActor[] loops in createConsumerLoop and createEventActorLoop
     (zero Proxy, zero Object[1], zero reflection/MethodHandle on Architectury tick/level events).
  2. dev/architectury/event/EventFactory$EventImpl: make invoker volatile and synchronize mutators
     (register, unregister, clearListeners, update) for thread safety with lock-free invoker() reads.
  3. com/blackgear/platform/core/util/event/Event: unwrap single callback in create(Class)/cancellable(Class)
     factory lambdas (zero Proxy/Object[] when 1 listener is registered).
  4. com/endertech/minecraft/forge/world/GameWorld$WorldData.onLevelTick: guard pendingChunks and
     scheduledExplosions iterator loops with !isEmpty() (eliminates 72+ iterator/view allocs/tick across 36 dims).
  5. com/endertech/minecraft/forge/world/GameWorld$WorldData.initBiomesWinds: replace
     sorted(Comparator.comparing(BiomeId::toString)).findFirst() with O(N) single-pass minimum scan.
  6. com/endertech/minecraft/forge/world/BiomeId: eliminate Optional/Object[] allocations in
     isEmpty(), hashCode(), and toString().

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames (never COMPUTE_FRAMES),
CheckClassAdapter, deterministic timestamps, preserves ZIP_STORED on META-INF/jarjar/*.jar, and checks testzip().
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

from jar_tools import find_asm_classpath, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\SharedLibs-Suite-26.4.jar")

HELPER_JAVA = r"""
package com.oalgocraft.sharedlibs;

import com.endertech.minecraft.forge.world.BiomeId;
import dev.architectury.event.EventActor;
import dev.architectury.event.EventResult;
import java.util.Iterator;
import java.util.List;
import java.util.Optional;
import java.util.function.Consumer;
import java.util.stream.Stream;

public final class OalgoDirectEventInvokers {
    private static final Consumer<?>[] EMPTY_CONSUMERS = new Consumer<?>[0];
    private static final EventActor<?>[] EMPTY_ACTORS = new EventActor<?>[0];
    private static final Consumer<Object> NOOP_CONSUMER = event -> {};
    private static final EventActor<Object> NOOP_ACTOR = event -> EventResult.pass();

    private OalgoDirectEventInvokers() {}

    @SuppressWarnings("unchecked")
    public static <T> Consumer<T> consumerLoop(List<Consumer<T>> listeners) {
        int size = listeners.size();
        if (size == 0) {
            return (Consumer<T>) NOOP_CONSUMER;
        }
        if (size == 1) {
            return listeners.get(0);
        }
        final Consumer<T>[] arr = listeners.toArray((Consumer<T>[]) EMPTY_CONSUMERS);
        return event -> {
            for (int i = 0; i < arr.length; i++) {
                arr[i].accept(event);
            }
        };
    }

    @SuppressWarnings("unchecked")
    public static <T> EventActor<T> eventActorLoop(List<EventActor<T>> listeners) {
        int size = listeners.size();
        if (size == 0) {
            return (EventActor<T>) NOOP_ACTOR;
        }
        if (size == 1) {
            return listeners.get(0);
        }
        final EventActor<T>[] arr = listeners.toArray((EventActor<T>[]) EMPTY_ACTORS);
        return event -> {
            for (int i = 0; i < arr.length; i++) {
                EventResult result = arr[i].act(event);
                if (result.interruptsFurtherEvaluation()) {
                    return result;
                }
            }
            return EventResult.pass();
        };
    }

    public static Optional<BiomeId> findFirstSortedBiome(Stream<BiomeId> stream) {
        try (Stream<BiomeId> s = stream) {
            Iterator<BiomeId> it = s.iterator();
            BiomeId best = null;
            String bestStr = null;
            while (it.hasNext()) {
                BiomeId candidate = it.next();
                String candidateStr = candidate.toString();
                if (best == null || candidateStr.compareTo(bestStr) < 0) {
                    best = candidate;
                    bestStr = candidateStr;
                }
            }
            return Optional.ofNullable(best);
        }
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class SharedLibsReworkPatch {
    private static final String HELPER_OWNER = "com/oalgocraft/sharedlibs/OalgoDirectEventInvokers";
    private static final String HELPER_ENTRY = HELPER_OWNER + ".class";
    private static final String EF = "dev/architectury/event/EventFactory.class";
    private static final String EF_IMPL = "dev/architectury/event/EventFactory$EventImpl.class";
    private static final String BG_EVENT = "com/blackgear/platform/core/util/event/Event.class";
    private static final String WORLD_DATA = "com/endertech/minecraft/forge/world/GameWorld$WorldData.class";
    private static final String BIOME_ID = "com/endertech/minecraft/forge/world/BiomeId.class";

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) return true;
        }
        return false;
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    private static byte[] patchEventFactory(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mCons = findMethod(cn, "lambda$createConsumerLoop$0", "(Ljava/util/List;)Ljava/util/function/Consumer;");
        MethodNode mAct = findMethod(cn, "lambda$createEventActorLoop$0", "(Ljava/util/List;)Ldev/architectury/event/EventActor;");
        boolean done = hasCall(mCons, HELPER_OWNER, "consumerLoop") && hasCall(mAct, HELPER_OWNER, "eventActorLoop");
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        clearBody(mCons);
        mCons.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCons.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "consumerLoop", "(Ljava/util/List;)Ljava/util/function/Consumer;", false));
        mCons.instructions.add(new InsnNode(Opcodes.ARETURN));

        clearBody(mAct);
        mAct.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mAct.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "eventActorLoop", "(Ljava/util/List;)Ldev/architectury/event/EventActor;", false));
        mAct.instructions.add(new InsnNode(Opcodes.ARETURN));

        return writeAndVerify(cn);
    }

    private static byte[] patchEventImpl(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        FieldNode inv = null;
        for (FieldNode fn : cn.fields) {
            if ("invoker".equals(fn.name) && "Ljava/lang/Object;".equals(fn.desc)) inv = fn;
        }
        if (inv == null) throw new IllegalStateException("EventImpl.invoker not found");
        MethodNode mReg = findMethod(cn, "register", "(Ldev/architectury/event/EventPriority;Ljava/lang/Object;)V");
        MethodNode mUnreg = findMethod(cn, "unregister", "(Ljava/lang/Object;)V");
        MethodNode mClear = findMethod(cn, "clearListeners", "()V");
        MethodNode mUpd = findMethod(cn, "update", "()V");
        boolean done = (inv.access & Opcodes.ACC_VOLATILE) != 0
            && (mReg.access & Opcodes.ACC_SYNCHRONIZED) != 0
            && (mUnreg.access & Opcodes.ACC_SYNCHRONIZED) != 0
            && (mClear.access & Opcodes.ACC_SYNCHRONIZED) != 0
            && (mUpd.access & Opcodes.ACC_SYNCHRONIZED) != 0;
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        inv.access |= Opcodes.ACC_VOLATILE;
        mReg.access |= Opcodes.ACC_SYNCHRONIZED;
        mUnreg.access |= Opcodes.ACC_SYNCHRONIZED;
        mClear.access |= Opcodes.ACC_SYNCHRONIZED;
        mUpd.access |= Opcodes.ACC_SYNCHRONIZED;
        return writeAndVerify(cn);
    }

    private static byte[] patchBlackgearEvent(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        int patchedCount = 0;
        int alreadyCount = 0;
        for (MethodNode mn : cn.methods) {
            if ((mn.name.startsWith("lambda$create$") || mn.name.startsWith("lambda$cancellable$"))
                    && "(Ljava/lang/Class;[Ljava/lang/Object;)Ljava/lang/Object;".equals(mn.desc)) {
                AbstractInsnNode first = mn.instructions.getFirst();
                while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode || first instanceof FrameNode)) {
                    first = first.getNext();
                }
                if (first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                        && vi.getNext() != null && vi.getNext().getOpcode() == Opcodes.ARRAYLENGTH) {
                    alreadyCount++;
                    continue;
                }
                if (!checkOnly) {
                    LabelNode lProxy = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    guard.add(new InsnNode(Opcodes.ICONST_1));
                    guard.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lProxy));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    guard.add(new InsnNode(Opcodes.ICONST_0));
                    guard.add(new InsnNode(Opcodes.AALOAD));
                    guard.add(new InsnNode(Opcodes.ARETURN));
                    guard.add(lProxy);
                    guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/lang/Class", "[Ljava/lang/Object;"}, 0, new Object[0]));
                    mn.instructions.insert(guard);
                }
                patchedCount++;
            }
        }
        if (patchedCount + alreadyCount < 2) {
            throw new IllegalStateException("Expected 2 Event factory lambdas in Blackgear Event, found " + (patchedCount + alreadyCount));
        }
        if (patchedCount == 0) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        return writeAndVerify(cn);
    }

    private static byte[] patchWorldData(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mTick = findMethod(cn, "onLevelTick", "(Lnet/minecraft/world/level/Level;)V");
        MethodNode mInit = findMethod(cn, "initBiomesWinds", "()V");
        boolean tickDone = hasCall(mTick, "java/util/Map", "isEmpty");
        boolean initDone = hasCall(mInit, HELPER_OWNER, "findFirstSortedBiome");
        if (tickDone && initDone) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        if (!tickDone) {
            // Find exact sequences in onLevelTick:
            //   ALOAD data; GETFIELD pendingChunks; INVOKEINTERFACE Map.entrySet() -> guard with isEmpty() jumping to end-of-loop before scheduledExplosions
            //   ALOAD data; GETFIELD scheduledExplosions; INVOKEINTERFACE Map.values() -> guard with isEmpty() jumping to RETURN
            FieldInsnNode pendingField = null;
            FieldInsnNode explField = null;
            for (AbstractInsnNode n : mTick.instructions) {
                if (n instanceof FieldInsnNode fi && "com/endertech/minecraft/forge/world/GameWorld$WorldData".equals(fi.owner)) {
                    if ("pendingChunks".equals(fi.name)) pendingField = fi;
                    else if ("scheduledExplosions".equals(fi.name)) explField = fi;
                }
            }
            if (pendingField == null || explField == null) {
                throw new IllegalStateException("pendingChunks/scheduledExplosions fields not found in WorldData.onLevelTick");
            }
            // Locate exact start of pendingChunks statement (previous ALOAD) and scheduledExplosions statement (previous ALOAD)
            AbstractInsnNode pendingStart = pendingField.getPrevious();
            AbstractInsnNode explStart = explField.getPrevious();
            if (!(pendingStart instanceof VarInsnNode pv) || pv.getOpcode() != Opcodes.ALOAD) {
                throw new IllegalStateException("Unexpected pendingChunks load in onLevelTick");
            }
            if (!(explStart instanceof VarInsnNode ev) || ev.getOpcode() != Opcodes.ALOAD) {
                throw new IllegalStateException("Unexpected scheduledExplosions load in onLevelTick");
            }
            // Find the final RETURN instruction
            AbstractInsnNode retInsn = mTick.instructions.getLast();
            while (retInsn != null && retInsn.getOpcode() != Opcodes.RETURN) {
                retInsn = retInsn.getPrevious();
            }
            if (retInsn == null) throw new IllegalStateException("RETURN not found in onLevelTick");

            // Exact F_NEW locals at offset 71 (pendingStart) and 252 (explStart) in WorldData.onLevelTick:
            //   [net/minecraft/world/level/Level, GameWorld$WorldData, net/minecraft/server/level/ServerLevel, LONG]
            Object[] explLocals = new Object[]{
                "net/minecraft/world/level/Level",
                "com/endertech/minecraft/forge/world/GameWorld$WorldData",
                "net/minecraft/server/level/ServerLevel",
                Opcodes.LONG
            };
            LabelNode lExpl = new LabelNode();
            InsnList pGuard = new InsnList();
            pGuard.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
            pGuard.add(new FieldInsnNode(Opcodes.GETFIELD, pendingField.owner, pendingField.name, pendingField.desc));
            pGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            pGuard.add(new JumpInsnNode(Opcodes.IFNE, lExpl));
            mTick.instructions.insertBefore(pendingStart, pGuard);

            // Remove any existing FrameNode immediately before explStart to avoid duplicate FrameNodes at the same offset!
            for (AbstractInsnNode prev = explStart.getPrevious(); prev != null; ) {
                AbstractInsnNode p2 = prev.getPrevious();
                if (prev instanceof FrameNode) {
                    mTick.instructions.remove(prev);
                    prev = p2;
                } else if (prev instanceof LabelNode || prev instanceof LineNumberNode) {
                    prev = p2;
                } else {
                    break;
                }
            }
            InsnList eLabel = new InsnList();
            eLabel.add(lExpl);
            eLabel.add(new FrameNode(Opcodes.F_NEW, explLocals.length, explLocals, 0, new Object[0]));
            mTick.instructions.insertBefore(explStart, eLabel);

            LabelNode lEarlyRet = new LabelNode();
            InsnList eGuard = new InsnList();
            eGuard.add(new VarInsnNode(Opcodes.ALOAD, ev.var));
            eGuard.add(new FieldInsnNode(Opcodes.GETFIELD, explField.owner, explField.name, explField.desc));
            eGuard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            eGuard.add(new JumpInsnNode(Opcodes.IFNE, lEarlyRet));
            mTick.instructions.insertBefore(explStart, eGuard);

            mTick.instructions.add(lEarlyRet);
            mTick.instructions.add(new FrameNode(Opcodes.F_NEW, explLocals.length, explLocals, 0, new Object[0]));
            mTick.instructions.add(new InsnNode(Opcodes.RETURN));

            // Fix any subsequent FrameNode in the scheduledExplosions loop that still expects local[5] (pendingChunks iterator)
            // to be non-TOP when pendingChunks.isEmpty() skipped local[5] assignment!
            for (AbstractInsnNode n = explStart.getNext(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.local != null && fn.local.size() >= 6
                        && "java/util/Iterator".equals(fn.local.get(4))) {
                    // Index 4 in ASM expanded FrameNode.local is JVM local slot 5 (because Opcodes.LONG at index 3 occupies slots 3..4)!
                    fn.local.set(4, Opcodes.TOP);
                }
            }
        }

        if (!initDone) {
            boolean replaced = false;
            for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode sorted && "java/util/stream/Stream".equals(sorted.owner) && "sorted".equals(sorted.name)) {
                    AbstractInsnNode prev1 = prevReal(sorted);
                    AbstractInsnNode prev2 = prevReal(prev1);
                    AbstractInsnNode next = nextReal(sorted);
                    if (prev1 instanceof MethodInsnNode cmp && "java/util/Comparator".equals(cmp.owner) && "comparing".equals(cmp.name)
                            && prev2 instanceof InvokeDynamicInsnNode indy
                            && next instanceof MethodInsnNode ff && "java/util/stream/Stream".equals(ff.owner) && "findFirst".equals(ff.name)) {
                        mInit.instructions.insertBefore(prev2,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "findFirstSortedBiome", "(Ljava/util/stream/Stream;)Ljava/util/Optional;", false));
                        mInit.instructions.remove(prev2);
                        mInit.instructions.remove(prev1);
                        mInit.instructions.remove(sorted);
                        mInit.instructions.remove(next);
                        replaced = true;
                        break;
                    }
                }
            }
            if (!replaced) throw new IllegalStateException("Biomes.of(level).sorted(...).findFirst() not found in initBiomesWinds");
        }

        return writeAndVerify(cn);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n != null ? n.getPrevious() : null; cur != null; cur = cur.getPrevious()) {
            if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) return cur;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n != null ? n.getNext() : null; cur != null; cur = cur.getNext()) {
            if (!(cur instanceof LabelNode) && !(cur instanceof LineNumberNode) && !(cur instanceof FrameNode)) return cur;
        }
        return null;
    }

    private static FrameNode prevFrame(AbstractInsnNode start) {
        for (AbstractInsnNode n = start.getPrevious(); n != null; n = n.getPrevious()) {
            if (n instanceof FrameNode fn) return fn;
        }
        return null;
    }

    private static byte[] patchBiomeId(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mEmpty = findMethod(cn, "isEmpty", "()Z");
        MethodNode mHash = findMethod(cn, "hashCode", "()I");
        MethodNode mStr = findMethod(cn, "toString", "()Ljava/lang/String;");
        boolean done = !hasCall(mEmpty, "com/endertech/minecraft/forge/world/BiomeId", "getKey")
            && !hasCall(mHash, "java/util/Objects", "hash")
            && !hasCall(mStr, "com/endertech/minecraft/forge/world/BiomeId", "getIdentifier");
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        // isEmpty(): return this.key == null;
        clearBody(mEmpty);
        LabelNode lTrue = new LabelNode();
        mEmpty.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mEmpty.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/endertech/minecraft/forge/world/BiomeId", "key", "Lnet/minecraft/resources/ResourceKey;"));
        mEmpty.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
        mEmpty.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mEmpty.instructions.add(new InsnNode(Opcodes.IRETURN));
        mEmpty.instructions.add(lTrue);
        mEmpty.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/endertech/minecraft/forge/world/BiomeId"}, 0, new Object[0]));
        mEmpty.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mEmpty.instructions.add(new InsnNode(Opcodes.IRETURN));

        // hashCode(): return this.key == null ? 0 : this.key.hashCode();
        clearBody(mHash);
        LabelNode lZero = new LabelNode();
        mHash.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mHash.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/endertech/minecraft/forge/world/BiomeId", "key", "Lnet/minecraft/resources/ResourceKey;"));
        mHash.instructions.add(new InsnNode(Opcodes.DUP));
        mHash.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        mHash.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "hashCode", "()I", false));
        mHash.instructions.add(new InsnNode(Opcodes.IRETURN));
        mHash.instructions.add(lZero);
        mHash.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/endertech/minecraft/forge/world/BiomeId"}, 1, new Object[]{"net/minecraft/resources/ResourceKey"}));
        mHash.instructions.add(new InsnNode(Opcodes.POP));
        mHash.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mHash.instructions.add(new InsnNode(Opcodes.IRETURN));

        // toString(): return this.key != null ? this.key.identifier().toString() : super.toString();
        clearBody(mStr);
        LabelNode lSuper = new LabelNode();
        mStr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mStr.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/endertech/minecraft/forge/world/BiomeId", "key", "Lnet/minecraft/resources/ResourceKey;"));
        mStr.instructions.add(new InsnNode(Opcodes.DUP));
        mStr.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSuper));
        mStr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        mStr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        mStr.instructions.add(new InsnNode(Opcodes.ARETURN));
        mStr.instructions.add(lSuper);
        mStr.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/endertech/minecraft/forge/world/BiomeId"}, 1, new Object[]{"net/minecraft/resources/ResourceKey"}));
        mStr.instructions.add(new InsnNode(Opcodes.POP));
        mStr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mStr.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "toString", "()Ljava/lang/String;", false));
        mStr.instructions.add(new InsnNode(Opcodes.ARETURN));

        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "--check".equals(mode);
        Path jar = Path.of(args[1]);
        Path outJar = args.length >= 3 ? Path.of(args[2]) : null;
        Path helperDir = args.length >= 4 ? Path.of(args[3]) : null;
        int[] status = new int[2];
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> required = Set.of(EF, EF_IMPL, BG_EVENT, WORLD_DATA, BIOME_ID);
        Set<String> found = new HashSet<>();

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!required.contains(name)) continue;
                found.add(name);
                byte[] data;
                try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                byte[] out = switch (name) {
                    case EF -> patchEventFactory(data, checkOnly, status);
                    case EF_IMPL -> patchEventImpl(data, checkOnly, status);
                    case BG_EVENT -> patchBlackgearEvent(data, checkOnly, status);
                    case WORLD_DATA -> patchWorldData(data, checkOnly, status);
                    case BIOME_ID -> patchBiomeId(data, checkOnly, status);
                    default -> data;
                };
                if (out != data) replacements.put(name, out);
            }
            if (zf.getEntry(HELPER_ENTRY) == null) status[0]++;
            else status[1]++;
        }
        if (found.size() != required.size()) {
            throw new IllegalStateException("Missing target classes in " + jar + ": found=" + found.size() + "/" + required.size());
        }
        if (checkOnly) {
            System.out.println((status[0] == 0 ? "PATCHED" : "UNPATCHED") + " (pending=" + status[0] + ", already=" + status[1] + ")");
            System.exit(status[0] == 0 ? 0 : 1);
        }
        if (status[0] == 0) {
            System.out.println("ALREADY_PATCHED (pending=0, already=" + status[1] + ")");
            return;
        }
        Map<String, byte[]> added = new LinkedHashMap<>();
        try (var stream = Files.walk(helperDir)) {
            stream.filter(p -> p.toString().endsWith(".class")).sorted().forEach(p -> {
                try {
                    String rel = helperDir.relativize(p).toString().replace(File.separatorChar, '/');
                    added.put(rel, Files.readAllBytes(p));
                } catch (IOException e) {
                    throw new UncheckedIOException(e);
                }
            });
        }
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(outJar)))) {
            Set<String> written = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (name.startsWith("META-INF/") && (name.endsWith(".SF") || name.endsWith(".RSA") || name.endsWith(".DSA") || name.endsWith(".EC"))) continue;
                byte[] data;
                if (replacements.containsKey(name)) data = replacements.get(name);
                else if (added.containsKey(name)) data = added.get(name);
                else {
                    try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                }
                ZipEntry oe = new ZipEntry(name);
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                if (ze.getMethod() == ZipEntry.STORED) {
                    oe.setMethod(ZipEntry.STORED);
                    oe.setSize(data.length);
                    oe.setCompressedSize(data.length);
                    java.util.zip.CRC32 crc = new java.util.zip.CRC32();
                    crc.update(data);
                    oe.setCrc(crc.getValue());
                } else {
                    oe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
                written.add(name);
            }
            for (var e : added.entrySet()) {
                if (written.contains(e.getKey())) continue;
                byte[] data = e.getValue();
                ZipEntry oe = new ZipEntry(e.getKey());
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                oe.setMethod(ZipEntry.DEFLATED);
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
            }
        }
        System.out.println("PATCHED (updated=" + replacements.size() + ", added=" + added.size() + ")");
    }
}
"""


def _compile_tools(work: Path, target_jar: Path, compile_cp: str | None) -> tuple[Path, Path]:
    javac = find_java_tool("javac")
    asm_cp = find_asm_classpath()
    tool_src = work / "SharedLibsReworkPatch.java"
    tool_cls = work / "tool_classes"
    tool_cls.mkdir()
    tool_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "--release", "21", "-cp", asm_cp, "-d", str(tool_cls), str(tool_src)], check=True)

    helper_cls = work / "helper_classes"
    helper_cls.mkdir()
    if compile_cp:
        hsrc = work / "com" / "oalgocraft" / "sharedlibs" / "OalgoDirectEventInvokers.java"
        hsrc.parent.mkdir(parents=True, exist_ok=True)
        hsrc.write_text(HELPER_JAVA, encoding="utf-8")
        full_cp = os.pathsep.join([str(target_jar), compile_cp])
        subprocess.run([javac, "--release", "21", "-cp", full_cp, "-d", str(helper_cls), str(hsrc)], check=True)
    return tool_cls, helper_cls


def _run_tool(mode: str, jar: Path, out_jar: Path | None, tool_cls: Path, helper_cls: Path) -> subprocess.CompletedProcess[str]:
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    cmd = [java, "-cp", os.pathsep.join([str(tool_cls), asm_cp]), "SharedLibsReworkPatch", mode, str(jar)]
    if out_jar is not None:
        cmd += [str(out_jar), str(helper_cls)]
    return subprocess.run(cmd, capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cp", default=None)
    args = ap.parse_args()
    jar: Path = args.jar
    if not (args.check or args.apply or args.self_test):
        args.check = True

    with tempfile.TemporaryDirectory(prefix="sharedlibs_rework_") as td:
        work = Path(td)
        if args.check:
            tool_cls, helper_cls = _compile_tools(work, jar, None)
            r = _run_tool("--check", jar, None, tool_cls, helper_cls)
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            return r.returncode
        if not args.cp:
            raise SystemExit("--cp is required for --apply / --self-test")
        tool_cls, helper_cls = _compile_tools(work, jar, args.cp)
        if args.self_test:
            c0, c1, c2, c1b = work / "c0.jar", work / "c1.jar", work / "c2.jar", work / "c1b.jar"
            shutil.copy2(jar, c0)
            r0 = _run_tool("--check", c0, None, tool_cls, helper_cls)
            r1 = _run_tool("--apply", c0, c1, tool_cls, helper_cls)
            if r1.returncode != 0:
                print(r1.stdout, r1.stderr)
                return 1
            chk = _run_tool("--check", c1, None, tool_cls, helper_cls)
            r2 = _run_tool("--apply", c1, c2, tool_cls, helper_cls)
            _run_tool("--apply", c0, c1b, tool_cls, helper_cls)
            verify_zip_integrity(c1)
            verify_zip_integrity(c1b)
            idem = chk.returncode == 0 and "ALREADY_PATCHED" in r2.stdout and not c2.exists()
            det = sha256_file(c1) == sha256_file(c1b)
            neg_jar = work / "neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as z:
                z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            neg = _run_tool("--check", neg_jar, None, tool_cls, helper_cls).returncode != 0
            print(f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) r1=({r1.returncode},{r1.stdout.strip()}) "
                  f"chk=({chk.returncode},{chk.stdout.strip()}) r2=({r2.returncode},{r2.stdout.strip()}) "
                  f"IDEM={idem} DET={det} NEG={neg} testzip=None sha={sha256_file(c1)}")
            return 0 if (idem and det and neg) else 1
        out = work / "out.jar"
        r = _run_tool("--apply", jar, out, tool_cls, helper_cls)
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        if r.returncode != 0:
            return r.returncode
        if out.exists():
            verify_zip_integrity(out)
            os.replace(out, jar)
            print(f"SHA256={sha256_file(jar)} SIZE={jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
