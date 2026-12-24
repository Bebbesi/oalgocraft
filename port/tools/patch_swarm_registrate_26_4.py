#!/usr/bin/env python3
"""Swarm Registrate (MC 26.4) OneTimeEventReceiver patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar entries and cleans up temp files.

Target jar:
  Registrate-MC26.4-1.6.0+nknown.jar (com.tterrag.registrate.util.OneTimeEventReceiver)

Fixes:
1. RegisterEvent dropped after first registry:
   NeoForge fires RegisterEvent once per registry (100+ times). Previously accept(Event)
   set consumed=true on the very first RegisterEvent, dropping ClientRegistries.ENTITY_RENDERER,
   BLOCK_ENTITY_RENDERER, etc.
   - Adds per-instance `private final Set oalgo$seenRegistries` (ConcurrentHashMap.newKeySet()).
   - For RegisterEvent: dispatches `listener.accept(event)` at most once per
     `RegisterEvent.getRegistryKey()` (allowing null keys safely) and queues the deferred
     FMLLoadCompleteEvent `unregister(bus, this, event)` once via `consumed.compareAndSet`.
   - For all other events: preserves exact one-shot behavior.
2. Global `static boolean seenModBus` + non-thread-safe `waitingModListeners` flush:
   Previously the first mod to call `registerEventListeners` set the global static
   `seenModBus = true`, preventing any subsequent mod that registered entries before
   `registerEventListeners` (e.g. Garnished) from ever flushing its queued listeners;
   rows were also never cleared and `HashBasedTable` was accessed without synchronization
   across parallel modloading workers.
   - Makes `addModListener(AbstractRegistrate, EventPriority, Class, Consumer)`
     `synchronized`, snapshots `waitingModListeners.row(owner)` into a fresh `HashMap`,
     clears the row, and flushes every queued listener to `owner.getModEventBus()` once
     whenever the row is non-empty (independent of other mods).
   - Uses `seenModBus` solely to register the single `FMLLoadCompleteEvent` cleanup
     listener (`OneTimeEventReceiver::onLoadComplete`) via direct `addListener(...)`.
   - Marks `lambda$onLoadComplete$0()` `ACC_SYNCHRONIZED` so iterating/clearing
     `toUnregister` synchronizes cleanly with `unregister(...)`.

Usage:
    python port/tools/patch_swarm_registrate_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
    python port/tools/patch_swarm_registrate_26_4.py --check <mods_dir> [--asm-dir <path>]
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

from jar_tools import find_asm_paths as find_asm_jars

REGISTRATE_JAR = "Registrate-MC26.4-1.6.0+nknown.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRegistrateAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final String OTR = "com/tterrag/registrate/util/OneTimeEventReceiver";
    private static final String OTR_ENTRY = OTR + ".class";
    private static final String SEEN_FIELD = "oalgo$seenRegistries";
    private static final String ADD_MOD_DESC =
        "(Lcom/tterrag/registrate/AbstractRegistrate;Lnet/neoforged/bus/api/EventPriority;Ljava/lang/Class;Ljava/util/function/Consumer;)V";
    private static final String ACCEPT_DESC = "(Lnet/neoforged/bus/api/Event;)V";
    private static final String CTOR_DESC = "(Lnet/neoforged/bus/api/IEventBus;Ljava/util/function/Consumer;)V";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRegistrateAsmPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            issues += processJar(Path.of(args[i]), apply);
        }
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        byte[] origBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(OTR_ENTRY);
            if (e == null) {
                throw new FileNotFoundException("Missing " + OTR_ENTRY + " in " + jarPath);
            }
            origBytes = readAll(zf.getInputStream(e));
        }

        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(origBytes).accept(cn, 0);

        List<String> notes = new ArrayList<>();
        boolean changed = false;

        if (!hasField(cn, SEEN_FIELD)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                SEEN_FIELD,
                "Ljava/util/Set;",
                "Ljava/util/Set<Lnet/minecraft/resources/ResourceKey<*>;>;",
                null
            ));
            changed = true;
            notes.add("OTR_ADD_SEEN_REGISTRIES_FIELD");
        }

        MethodNode ctor = findMethod(cn, "<init>", CTOR_DESC);
        if (!putsField(ctor, SEEN_FIELD)) {
            InsnList initField = new InsnList();
            initField.add(new VarInsnNode(Opcodes.ALOAD, 0));
            initField.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/util/concurrent/ConcurrentHashMap",
                "newKeySet",
                "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;",
                false
            ));
            initField.add(new FieldInsnNode(Opcodes.PUTFIELD, OTR, SEEN_FIELD, "Ljava/util/Set;"));
            boolean inserted = false;
            for (AbstractInsnNode insn : ctor.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.RETURN) {
                    ctor.instructions.insertBefore(insn, initField);
                    inserted = true;
                    break;
                }
            }
            if (!inserted) {
                throw new IllegalStateException("No RETURN in " + OTR + ".<init>");
            }
            changed = true;
            notes.add("OTR_INIT_SEEN_REGISTRIES");
        }

        MethodNode accept = findMethod(cn, "accept", ACCEPT_DESC);
        if (!referencesField(accept, SEEN_FIELD)) {
            rebuildAccept(accept);
            changed = true;
            notes.add("OTR_ACCEPT_REGISTER_EVENT_PER_KEY");
        }

        MethodNode addMod = findMethod(cn, "addModListener", ADD_MOD_DESC);
        if ((addMod.access & Opcodes.ACC_SYNCHRONIZED) == 0 || !callsRowClear(addMod)) {
            InvokeDynamicInsnNode onLoadIndy = findOnLoadCompleteIndy(addMod);
            addMod.access |= Opcodes.ACC_SYNCHRONIZED;
            rebuildAddModListener(addMod, onLoadIndy);
            changed = true;
            notes.add("OTR_ADD_MOD_LISTENER_PER_MOD_FLUSH_SYNC");
        }

        MethodNode onLoadCleanup = findMethod(cn, "lambda$onLoadComplete$0", "()V");
        if ((onLoadCleanup.access & Opcodes.ACC_SYNCHRONIZED) == 0) {
            onLoadCleanup.access |= Opcodes.ACC_SYNCHRONIZED;
            changed = true;
            notes.add("OTR_ON_LOAD_COMPLETE_SYNC");
        }

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }
        if (!changed) {
            return 0;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patchedBytes = cw.toByteArray();

        Path tmp = jarPath.resolveSibling(fname + ".swarmreg.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data = OTR_ENTRY.equals(name) ? patchedBytes : readAll(zf.getInputStream(in));
                    if ("META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            System.out.println("ASM patched " + fname + " (" + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    private static void rebuildAccept(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        LabelNode notReg = new LabelNode();
        LabelNode dispatchReg = new LabelNode();
        LabelNode regDone = new LabelNode();
        LabelNode end = new LabelNode();

        Object[] baseLocals = new Object[] {OTR, "net/neoforged/bus/api/Event"};
        Object[] regLocals = new Object[] {
            OTR,
            "net/neoforged/bus/api/Event",
            "net/minecraft/resources/ResourceKey"
        };

        // if (event instanceof RegisterEvent) {
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/neoforged/neoforge/registries/RegisterEvent"));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, notReg));

        // ResourceKey<?> key = ((RegisterEvent) event).getRegistryKey();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/registries/RegisterEvent"));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/registries/RegisterEvent",
            "getRegistryKey",
            "()Lnet/minecraft/resources/ResourceKey;",
            false
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (key == null || this.oalgo$seenRegistries.add(key))
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, dispatchReg));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, SEEN_FIELD, "Ljava/util/Set;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, regDone));

        m.instructions.add(dispatchReg);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 3, regLocals, 0, new Object[0]));
        // this.listener.accept(event);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, "listener", "Ljava/util/function/Consumer;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        // if (this.consumed.compareAndSet(false, true)) unregister(this.bus, this, event);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, "consumed", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "compareAndSet", "(ZZ)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, regDone));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, "bus", "Lnet/neoforged/bus/api/IEventBus;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OTR, "unregister",
            "(Lnet/neoforged/bus/api/IEventBus;Ljava/lang/Object;Lnet/neoforged/bus/api/Event;)V", false));

        m.instructions.add(regDone);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 3, regLocals, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.RETURN));

        // Original one-shot behavior for non-RegisterEvent:
        m.instructions.add(notReg);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, baseLocals, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, "consumed", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "compareAndSet", "(ZZ)Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, end));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, "listener", "Ljava/util/function/Consumer;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OTR, "bus", "Lnet/neoforged/bus/api/IEventBus;"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OTR, "unregister",
            "(Lnet/neoforged/bus/api/IEventBus;Ljava/lang/Object;Lnet/neoforged/bus/api/Event;)V", false));

        m.instructions.add(end);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 2, baseLocals, 0, new Object[0]));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    private static InvokeDynamicInsnNode findOnLoadCompleteIndy(MethodNode m) {
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof InvokeDynamicInsnNode indy) {
                return (InvokeDynamicInsnNode) indy.clone(Collections.emptyMap());
            }
        }
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            OTR,
            "onLoadComplete",
            "(Lnet/neoforged/fml/event/lifecycle/FMLLoadCompleteEvent;)V",
            false
        );
        return new InvokeDynamicInsnNode(
            "accept",
            "()Ljava/util/function/Consumer;",
            bsm,
            Type.getMethodType("(Ljava/lang/Object;)V"),
            impl,
            Type.getMethodType("(Lnet/neoforged/fml/event/lifecycle/FMLLoadCompleteEvent;)V")
        );
    }

    private static void rebuildAddModListener(MethodNode m, InvokeDynamicInsnNode onLoadIndy) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        // Locals:
        // 0: AbstractRegistrate owner
        // 1: EventPriority priority
        // 2: Class eventClass
        // 3: Consumer listener
        // 4: IEventBus bus
        // 5: List list (when bus == null) OR Map row (when bus != null)
        // 6: Iterator outerIt
        // 7: Map.Entry entry
        // 8: Class queuedEventClass
        // 9: Iterator innerIt
        // 10: Pair pair

        Object[] busLocals = new Object[] {
            "com/tterrag/registrate/AbstractRegistrate",
            "net/neoforged/bus/api/EventPriority",
            "java/lang/Class",
            "java/util/function/Consumer",
            "net/neoforged/bus/api/IEventBus"
        };
        Object[] listLocals = new Object[] {
            busLocals[0], busLocals[1], busLocals[2], busLocals[3], busLocals[4],
            "java/util/List"
        };
        Object[] rowLocals = new Object[] {
            busLocals[0], busLocals[1], busLocals[2], busLocals[3], busLocals[4],
            "java/util/Map"
        };
        Object[] outerLocals = new Object[] {
            busLocals[0], busLocals[1], busLocals[2], busLocals[3], busLocals[4],
            "java/util/Map", "java/util/Iterator"
        };
        Object[] innerLocals = new Object[] {
            busLocals[0], busLocals[1], busLocals[2], busLocals[3], busLocals[4],
            "java/util/Map", "java/util/Iterator", "java/util/Map$Entry",
            "java/lang/Class", "java/util/Iterator"
        };

        LabelNode hasList = new LabelNode();
        LabelNode hasBus = new LabelNode();
        LabelNode outerLoop = new LabelNode();
        LabelNode innerLoop = new LabelNode();
        LabelNode afterFlush = new LabelNode();
        LabelNode registerCurrent = new LabelNode();

        String tableDesc = "Lcom/google/common/collect/Table;";
        String addListenerDesc = "(Lnet/neoforged/bus/api/IEventBus;Lnet/neoforged/bus/api/EventPriority;Ljava/lang/Class;Ljava/util/function/Consumer;)V";

        // IEventBus bus = owner.getModEventBus();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tterrag/registrate/AbstractRegistrate",
            "getModEventBus", "()Lnet/neoforged/bus/api/IEventBus;", false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasBus));

        // bus == null: queue into waitingModListeners
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OTR, "waitingModListeners", tableDesc));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table",
            "get", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasList));
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OTR, "waitingModListeners", tableDesc));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table",
            "put", "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        m.instructions.add(new InsnNode(Opcodes.POP));

        m.instructions.add(hasList);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 6, listLocals, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/tuple/Pair",
            "of", "(Ljava/lang/Object;Ljava/lang/Object;)Lorg/apache/commons/lang3/tuple/Pair;", false));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new InsnNode(Opcodes.RETURN));

        // bus != null: flush waitingModListeners.row(owner) if non-empty (snapshot + clear)
        m.instructions.add(hasBus);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 5, busLocals, 0, new Object[0]));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OTR, "waitingModListeners", tableDesc));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/google/common/collect/Table",
            "row", "(Ljava/lang/Object;)Ljava/util/Map;", true));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, afterFlush));

        // Map copy = new LinkedHashMap(row); row.clear();
        m.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "(Ljava/util/Map;)V", false));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        m.instructions.add(outerLoop);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 7, outerLocals, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, afterFlush));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Class"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));

        m.instructions.add(innerLoop);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 10, innerLocals, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, outerLoop));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "org/apache/commons/lang3/tuple/Pair"));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/apache/commons/lang3/tuple/Pair", "getKey", "()Ljava/lang/Object;", false));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/bus/api/EventPriority"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/apache/commons/lang3/tuple/Pair", "getValue", "()Ljava/lang/Object;", false));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Consumer"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OTR, "addListener", addListenerDesc, false));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, innerLoop));

        // Register single global FMLLoadCompleteEvent cleanup handler once
        m.instructions.add(afterFlush);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 6, rowLocals, 0, new Object[0]));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OTR, "seenModBus", "Z"));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, registerCurrent));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OTR, "seenModBus", "Z"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/bus/api/EventPriority", "NORMAL", "Lnet/neoforged/bus/api/EventPriority;"));
        m.instructions.add(new LdcInsnNode(Type.getObjectType("net/neoforged/fml/event/lifecycle/FMLLoadCompleteEvent")));
        m.instructions.add(onLoadIndy);
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OTR, "addListener", addListenerDesc, false));

        // Register current listener
        m.instructions.add(registerCurrent);
        m.instructions.add(new FrameNode(Opcodes.F_FULL, 6, rowLocals, 0, new Object[0]));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OTR, "addListener", addListenerDesc, false));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean putsField(MethodNode mn, String name) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean referencesField(MethodNode mn, String name) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean callsRowClear(MethodNode mn) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner) && "clear".equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) out.setTime(time);
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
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
        if (data.length > 0) zos.write(data);
        zos.closeEntry();
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) return false;
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) continue;
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) baos.write(buf, 0, n);
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable.")


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_registrate_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRegistrateAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmRegistrateAsmPatcher", mode, *[str(j) for j in jars]],
            check=False,
        )
        return proc.returncode


def collect_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / REGISTRATE_JAR
            if cand.is_file() and cand.resolve() not in seen:
                jars.append(cand)
                seen.add(cand.resolve())
        elif p.is_file() and p.name == REGISTRATE_JAR and p.resolve() not in seen:
            jars.append(p)
            seen.add(p.resolve())
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Registrate (MC 26.4) OneTimeEventReceiver patcher and verifier."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods directory or Registrate jar to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Verify Registrate jar in mods directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_jars(args.apply)
        if not jars:
            print(f"{REGISTRATE_JAR} not found.", file=sys.stderr)
            return 1
        return run_asm_tool("apply", jars, args.asm_dir)

    mods_dir = Path(args.check)
    jp = mods_dir / REGISTRATE_JAR
    if not jp.is_file():
        print(f"MISSING_JAR: {REGISTRATE_JAR}")
        return 1
    with zipfile.ZipFile(jp, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            print(f"CORRUPT_ZIP: {REGISTRATE_JAR} -> {bad}")
            return 1
    rc = run_asm_tool("check", [jp], args.asm_dir)
    if rc == 0:
        print(f"Checked {REGISTRATE_JAR} in {mods_dir}: 0 problem(s).")
    return rc


if __name__ == "__main__":
    sys.exit(main())
