#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Wave 1 PR #311 (MC 26.4):
Shaders-OFF Default, VRAM Atlas Reduction, and Boot Stall Fixes.

Sub-targets (auto-detected by JAR contents or explicit --target):
1. iris-neoforge-1.12.5+mc26.4.1.jar (--target iris):
   - net/irisshaders/iris/config/IrisConfig.class:
     * Constructor `<init>`: defaults `enableShaders = false` (iconst_1 -> iconst_0)
       so a fresh install or missing `config/iris.properties` ALWAYS starts with
       shaders OFF while preserving `shaderPack=OalgoCraft-Bliss-Vulkan` for F10.
     * `load()`: changes missing-key fallback from `!"false".equals(prop)` to
       `"true".equals(prop)` so an `iris.properties` omitting `enableShaders`
       also defaults cleanly to OFF (still honoring explicit `enableShaders=true`).
2. fallingleaves-1.0.0-Snapshot.jar (--target fallingleaves):
   - assets/fallingleaves/atlases/leaves.json:
     * Removes the redundant `{"type":"directory","source":"particle","prefix":""}`
       entry (which duplicated all 3,117 modded particle PNGs into a 4096x4096 =
       64 MB VRAM `fallingleaves:leaves-atlas`), keeping `falling_leaf` (the 18
       actual leaf/snow sprites -> ~128x128 = 0.06 MB VRAM, -64 MB VRAM).
3. oritech-2.0.0-exp18.jar (--target oritech):
   - rearth/oritech/client/init/ModRenderers.class:
     * `registerRenderers(RegisterEvent)`: guards the unconditional
       `Oritech.LOGGER.info("Registered Entities Renderers for oritech")` behind
       `event.getRegistryKey().equals(ClientRegistries.ENTITY_RENDERER)` so it logs
       once instead of 245x (once per NeoForge RegisterEvent registry) during boot.
4. ArsNouveau-Suite-26.4.jar (--target arsnouveau):
   - com/hollingsworth/arsnouveau/common/network/PacketInitDocs.class:
     * `onClientReceived(Minecraft, Player)`: adds a 5-second monotonic-time
       debounce (`oalgo$lastInitNanos` / `oalgo$lastLevelRef`) so the back-to-back
       `PlayerLoggedInEvent` + `EventHandler$1$1` server-reload `PacketInitDocs`
       burst on SP world join only runs `Documentation.initOnWorldReload()` once
       instead of twice, while still reloading cleanly on later `/reload` or world
       switches. Preserves all existing ArsNouveau-Suite patches (`#302` etc.).

All bytecode edits use OW2 ASM 9.x with ClassWriter.COMPUTE_MAXS + explicit
FrameNode stack frames only, strict precondition guards (exit code 2 on mismatch),
and deterministic ZIP timestamps (1980-01-01 00:00:00) with sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

FALLINGLEAVES_ATLAS = "assets/fallingleaves/atlases/leaves.json"
FALLINGLEAVES_PATCHED_JSON = json.dumps(
    {
        "sources": [
            {
                "type": "directory",
                "source": "falling_leaf",
                "prefix": "",
            }
        ]
    },
    indent=2,
) + "\n"

TARGET_MAP = {
    "iris": "net/irisshaders/iris/config/IrisConfig.class",
    "fallingleaves": FALLINGLEAVES_ATLAS,
    "oritech": "rearth/oritech/client/init/ModRenderers.class",
    "arsnouveau": "com/hollingsworth/arsnouveau/common/network/PacketInitDocs.class",
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ShadersVramBootPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("usage: V21ShadersVramBootPatcher <iris|oritech|arsnouveau> <check|patch> <inClass> <outClass>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        if (!Files.isRegularFile(inPath)) {
            System.err.println("PRECOND_FAIL: missing class " + inPath);
            System.exit(RC_PRECOND_FAIL);
        }
        byte[] raw = Files.readAllBytes(inPath);
        int rc;
        switch (target) {
            case "iris":
                rc = handleIris(raw, checkOnly, outPath);
                break;
            case "oritech":
                rc = handleOritech(raw, checkOnly, outPath);
                break;
            case "arsnouveau":
                rc = handleArsNouveau(raw, checkOnly, outPath);
                break;
            default:
                System.err.println("PRECOND_FAIL: unknown target " + target);
                rc = RC_PRECOND_FAIL;
                break;
        }
        System.exit(rc);
    }

    // -------------------------------------------------------------------------
    // 1. IrisConfig: default enableShaders=false in <init> and load()
    // -------------------------------------------------------------------------
    static int handleIris(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!"net/irisshaders/iris/config/IrisConfig".equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode ctor = findMethod(cn, "<init>", "(Ljava/nio/file/Path;Ljava/nio/file/Path;)V");
        MethodNode load = findMethod(cn, "load", "()V");
        if (ctor == null || load == null) {
            System.err.println("PRECOND_FAIL: missing IrisConfig <init> or load");
            return RC_PRECOND_FAIL;
        }

        // Locate `iconst_{0,1}; putfield enableShaders` in <init>
        AbstractInsnNode ctorConst = null;
        for (AbstractInsnNode insn : ctor.instructions) {
            if (insn.getOpcode() == Opcodes.PUTFIELD) {
                FieldInsnNode fi = (FieldInsnNode) insn;
                if ("net/irisshaders/iris/config/IrisConfig".equals(fi.owner)
                        && "enableShaders".equals(fi.name)
                        && "Z".equals(fi.desc)) {
                    AbstractInsnNode prev = prevReal(fi);
                    if (prev != null && (prev.getOpcode() == Opcodes.ICONST_0 || prev.getOpcode() == Opcodes.ICONST_1)) {
                        ctorConst = prev;
                        break;
                    }
                }
            }
        }
        if (ctorConst == null) {
            System.err.println("PRECOND_FAIL: IrisConfig.<init> enableShaders init pattern not found");
            return RC_PRECOND_FAIL;
        }

        // Locate `"false"|"true"; aload_1; ldc "enableShaders"; invokevirtual Properties.getProperty; invokevirtual String.equals; ifne/ifeq ... putfield enableShaders`
        LdcInsnNode loadLdc = null;
        JumpInsnNode loadJump = null;
        AbstractInsnNode loadTrueBranch = null;
        AbstractInsnNode loadFalseBranch = null;
        for (AbstractInsnNode insn : load.instructions) {
            if (insn.getOpcode() == Opcodes.LDC && "enableShaders".equals(((LdcInsnNode) insn).cst)) {
                // Walk back 2 real insns for ldc "false" / "true"
                AbstractInsnNode p1 = prevReal(insn);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                AbstractInsnNode n1 = nextReal(insn);      // getProperty
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // equals
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // ifne/ifeq
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // iconst_1
                if (p2 instanceof LdcInsnNode
                        && ("false".equals(((LdcInsnNode) p2).cst) || "true".equals(((LdcInsnNode) p2).cst))
                        && n1 instanceof MethodInsnNode && "getProperty".equals(((MethodInsnNode) n1).name)
                        && n2 instanceof MethodInsnNode && "equals".equals(((MethodInsnNode) n2).name)
                        && n3 instanceof JumpInsnNode
                        && (n3.getOpcode() == Opcodes.IFNE || n3.getOpcode() == Opcodes.IFEQ)
                        && n4 != null && n4.getOpcode() == Opcodes.ICONST_1) {
                    loadLdc = (LdcInsnNode) p2;
                    loadJump = (JumpInsnNode) n3;
                    loadTrueBranch = n4;
                    loadFalseBranch = nextReal(nextReal(n4)); // goto -> label -> iconst_0
                    break;
                }
            }
        }
        if (loadLdc == null || loadJump == null || loadTrueBranch == null) {
            System.err.println("PRECOND_FAIL: IrisConfig.load() enableShaders pattern not found");
            return RC_PRECOND_FAIL;
        }

        boolean ctorPatched = ctorConst.getOpcode() == Opcodes.ICONST_0;
        boolean loadPatched = "true".equals(loadLdc.cst) && loadJump.getOpcode() == Opcodes.IFEQ;
        boolean ctorUnpatched = ctorConst.getOpcode() == Opcodes.ICONST_1;
        boolean loadUnpatched = "false".equals(loadLdc.cst) && loadJump.getOpcode() == Opcodes.IFNE;

        if (ctorPatched && loadPatched) {
            System.out.println("CHECK_OK: IrisConfig already defaults enableShaders=false");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }
        if (!(ctorUnpatched && loadUnpatched)) {
            System.err.println("PRECOND_FAIL: unexpected IrisConfig state ctor=" + ctorConst.getOpcode()
                    + " loadLdc=" + loadLdc.cst + " loadJump=" + loadJump.getOpcode());
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: IrisConfig defaults enableShaders=true");
            return RC_NEEDS_PATCH;
        }

        ctor.instructions.set(ctorConst, new InsnNode(Opcodes.ICONST_0));
        loadLdc.cst = "true";
        loadJump.setOpcode(Opcodes.IFEQ);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: IrisConfig (<init> + load enableShaders default=false)");
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 2. Oritech ModRenderers: log once on ENTITY_RENDERER instead of 245x
    // -------------------------------------------------------------------------
    static int handleOritech(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!"rearth/oritech/client/init/ModRenderers".equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode reg = findMethod(cn, "registerRenderers", "(Lnet/neoforged/neoforge/registries/RegisterEvent;)V");
        if (reg == null) {
            System.err.println("PRECOND_FAIL: missing ModRenderers.registerRenderers");
            return RC_PRECOND_FAIL;
        }

        // Check if already guarded (references getRegistryKey inside registerRenderers)
        boolean hasGetRegistryKey = false;
        FieldInsnNode loggerGet = null;
        MethodInsnNode loggerInfo = null;
        for (AbstractInsnNode insn : reg.instructions) {
            if (insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if ("getRegistryKey".equals(mi.name)) {
                    hasGetRegistryKey = true;
                }
                if ("org/slf4j/Logger".equals(mi.owner) && "info".equals(mi.name) && "(Ljava/lang/String;)V".equals(mi.desc)) {
                    AbstractInsnNode p1 = prevReal(mi);
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                    if (p1 instanceof LdcInsnNode
                            && "Registered Entities Renderers for oritech".equals(((LdcInsnNode) p1).cst)
                            && p2 instanceof FieldInsnNode
                            && "LOGGER".equals(((FieldInsnNode) p2).name)) {
                        loggerGet = (FieldInsnNode) p2;
                        loggerInfo = mi;
                    }
                }
            }
        }
        if (loggerGet == null || loggerInfo == null) {
            System.err.println("PRECOND_FAIL: ModRenderers.registerRenderers LOGGER.info pattern not found");
            return RC_PRECOND_FAIL;
        }
        if (hasGetRegistryKey) {
            System.out.println("CHECK_OK: ModRenderers.registerRenderers log already guarded");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: ModRenderers.registerRenderers logs unconditionally");
            return RC_NEEDS_PATCH;
        }

        // Insert guard right before loggerGet:
        //   aload_0
        //   invokevirtual RegisterEvent.getRegistryKey()Lnet/minecraft/resources/ResourceKey;
        //   getstatic ClientRegistries.ENTITY_RENDERER:Lnet/minecraft/resources/ResourceKey;
        //   invokevirtual Object.equals(Object)Z
        //   ifeq skipLog
        //   <loggerGet ... loggerInfo>
        // skipLog:
        //   FrameNode(F_SAME)
        LabelNode skipLog = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/RegisterEvent",
                "getRegistryKey",
                "()Lnet/minecraft/resources/ResourceKey;",
                false));
        guard.add(new FieldInsnNode(
                Opcodes.GETSTATIC,
                "net/minecraft/client/core/registries/ClientRegistries",
                "ENTITY_RENDERER",
                "Lnet/minecraft/resources/ResourceKey;"));
        guard.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "java/lang/Object",
                "equals",
                "(Ljava/lang/Object;)Z",
                false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, skipLog));
        reg.instructions.insertBefore(loggerGet, guard);

        InsnList after = new InsnList();
        after.add(skipLog);
        after.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        reg.instructions.insert(loggerInfo, after);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: ModRenderers.registerRenderers (guard LOGGER.info to ENTITY_RENDERER)");
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 3. ArsNouveau PacketInitDocs: debounce duplicate world-join init burst
    // -------------------------------------------------------------------------
    static int handleArsNouveau(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!"com/hollingsworth/arsnouveau/common/network/PacketInitDocs".equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode onRecv = findMethod(
                cn,
                "onClientReceived",
                "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/world/entity/player/Player;)V");
        if (onRecv == null) {
            System.err.println("PRECOND_FAIL: missing PacketInitDocs.onClientReceived");
            return RC_PRECOND_FAIL;
        }

        boolean hasField = false;
        for (FieldNode f : cn.fields) {
            if ("oalgo$lastInitNanos".equals(f.name)) {
                hasField = true;
                break;
            }
        }
        boolean hasHelper = findMethod(
                cn,
                "oalgo$shouldSkipDuplicateInit",
                "(Lnet/minecraft/client/Minecraft;)Z") != null;

        // Verify initOnWorldReload is still invoked in onClientReceived
        boolean callsInit = false;
        for (AbstractInsnNode insn : onRecv.instructions) {
            if (insn instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if ("com/hollingsworth/arsnouveau/setup/registry/Documentation".equals(mi.owner)
                        && "initOnWorldReload".equals(mi.name)
                        && "()V".equals(mi.desc)) {
                    callsInit = true;
                    break;
                }
            }
        }
        if (!callsInit) {
            System.err.println("PRECOND_FAIL: PacketInitDocs.onClientReceived does not call Documentation.initOnWorldReload()");
            return RC_PRECOND_FAIL;
        }

        if (hasField && hasHelper) {
            System.out.println("CHECK_OK: PacketInitDocs debounce already present");
            if (!checkOnly) {
                Files.write(outPath, raw);
            }
            return RC_OK;
        }
        if (hasField || hasHelper) {
            System.err.println("PRECOND_FAIL: partial PacketInitDocs patch state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: PacketInitDocs missing duplicate-init debounce");
            return RC_NEEDS_PATCH;
        }

        // Static fields:
        //   private static long oalgo$lastInitNanos;
        //   private static java.lang.ref.WeakReference oalgo$lastLevelRef;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastInitNanos", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastLevelRef", "Ljava/lang/ref/WeakReference;", null, null));

        // Helper:
        //   private static boolean oalgo$shouldSkipDuplicateInit(Minecraft mc) {
        //       Object lvl = (mc != null) ? mc.level : null;
        //       long now = System.nanoTime();
        //       WeakReference ref = oalgo$lastLevelRef;
        //       Object prev = (ref != null) ? ref.get() : null;
        //       if (lvl != null && prev == lvl && (now - oalgo$lastInitNanos) < 5_000_000_000L) {
        //           return true;
        //       }
        //       oalgo$lastInitNanos = now;
        //       oalgo$lastLevelRef = (lvl != null) ? new WeakReference(lvl) : null;
        //       return false;
        //   }
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$shouldSkipDuplicateInit",
                "(Lnet/minecraft/client/Minecraft;)Z",
                null,
                null);
        // Locals: 0=mc (Minecraft), 1=lvl (Object), 2-3=now (long), 4=ref (WeakReference), 5=prev (Object)
        LabelNode lMcNull = new LabelNode();
        LabelNode lHaveLvl = new LabelNode();
        LabelNode lRefNull = new LabelNode();
        LabelNode lHavePrev = new LabelNode();
        LabelNode lRecord = new LabelNode();
        LabelNode lLvlNullForStore = new LabelNode();
        LabelNode lStoreRef = new LabelNode();

        InsnList h = helper.instructions;
        // lvl = (mc != null) ? mc.level : null;
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lMcNull));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new FieldInsnNode(
                Opcodes.GETFIELD,
                "net/minecraft/client/Minecraft",
                "level",
                "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        h.add(new JumpInsnNode(Opcodes.GOTO, lHaveLvl));
        h.add(lMcNull);
        h.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(lHaveLvl);
        h.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        h.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // long now = System.nanoTime();
        h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "nanoTime", "()J", false));
        h.add(new VarInsnNode(Opcodes.LSTORE, 2));

        // WeakReference ref = oalgo$lastLevelRef;
        h.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastLevelRef", "Ljava/lang/ref/WeakReference;"));
        h.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Object prev = (ref != null) ? ref.get() : null;
        h.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lRefNull));
        h.add(new VarInsnNode(Opcodes.ALOAD, 4));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        h.add(new JumpInsnNode(Opcodes.GOTO, lHavePrev));
        h.add(lRefNull);
        h.add(new FrameNode(
                Opcodes.F_APPEND,
                3,
                new Object[]{"java/lang/Object", Opcodes.LONG, "java/lang/ref/WeakReference"},
                0,
                null));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(lHavePrev);
        h.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Object"}));
        h.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (lvl != null && prev == lvl && (now - oalgo$lastInitNanos) < 5_000_000_000L) return true;
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lRecord));
        h.add(new VarInsnNode(Opcodes.ALOAD, 5));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRecord));
        h.add(new VarInsnNode(Opcodes.LLOAD, 2));
        h.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$lastInitNanos", "J"));
        h.add(new InsnNode(Opcodes.LSUB));
        h.add(new LdcInsnNode(Long.valueOf(5_000_000_000L)));
        h.add(new InsnNode(Opcodes.LCMP));
        h.add(new JumpInsnNode(Opcodes.IFGE, lRecord));
        h.add(new InsnNode(Opcodes.ICONST_1));
        h.add(new InsnNode(Opcodes.IRETURN));

        // lRecord: oalgo$lastInitNanos = now; oalgo$lastLevelRef = (lvl != null) ? new WeakReference(lvl) : null; return false;
        h.add(lRecord);
        h.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
        h.add(new VarInsnNode(Opcodes.LLOAD, 2));
        h.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastInitNanos", "J"));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lLvlNullForStore));
        h.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        h.add(new InsnNode(Opcodes.DUP));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        h.add(new JumpInsnNode(Opcodes.GOTO, lStoreRef));
        h.add(lLvlNullForStore);
        h.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(lStoreRef);
        h.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/ref/WeakReference"}));
        h.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$lastLevelRef", "Ljava/lang/ref/WeakReference;"));
        h.add(new InsnNode(Opcodes.ICONST_0));
        h.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Insert early-return check at HEAD of onClientReceived(Minecraft, Player):
        //   aload_1
        //   invokestatic PacketInitDocs.oalgo$shouldSkipDuplicateInit(Minecraft)Z
        //   ifeq proceed
        //   return
        // proceed:
        //   FrameNode(F_SAME)
        LabelNode proceed = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                cn.name,
                "oalgo$shouldSkipDuplicateInit",
                "(Lnet/minecraft/client/Minecraft;)Z",
                false));
        head.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(proceed);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        onRecv.instructions.insert(head);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED: PacketInitDocs.onClientReceived (5s per-ClientLevel debounce)");
        return RC_OK;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode p = insn.getPrevious();
        while (p != null && (p.getType() == AbstractInsnNode.LABEL
                || p.getType() == AbstractInsnNode.LINE
                || p.getType() == AbstractInsnNode.FRAME)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode insn) {
        AbstractInsnNode n = insn.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }
}
'''


def find_java_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / (name + (".exe" if os.name == "nt" else ""))
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate {name}; set JAVA_HOME to JDK 25.")


def find_asm_jars(explicit_dir: str | None) -> list[pathlib.Path]:
    needed = ("asm-", "asm-tree-", "asm-commons-", "asm-util-")
    search_roots: list[pathlib.Path] = []
    if explicit_dir:
        search_roots.append(pathlib.Path(explicit_dir))
    env_asm = os.environ.get("OALGO_ASM_DIR")
    if env_asm:
        search_roots.append(pathlib.Path(env_asm))
    gradle_cache = pathlib.Path.home() / ".gradle" / "caches"
    if gradle_cache.is_dir():
        search_roots.append(gradle_cache)
    m2 = pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm"
    if m2.is_dir():
        search_roots.append(m2)

    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "-sources" in name or "-javadoc" in name:
                continue
            for pref in needed:
                if pref == "asm-":
                    if not (name.startswith("asm-") and len(name) > 4 and name[4].isdigit()):
                        continue
                elif not name.startswith(pref):
                    continue
                if "9." in name:
                    cur = found.get(pref)
                    if cur is None or name > cur.name:
                        found[pref] = p
        if "asm-" in found and "asm-tree-" in found:
            break

    if "asm-" not in found or "asm-tree-" not in found:
        raise RuntimeError("Could not find OW2 ASM 9.x jars (pass --asm-dir or set OALGO_ASM_DIR).")
    return [found[k] for k in needed if k in found]


def detect_target(jar_path: pathlib.Path, explicit: str | None) -> str | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if explicit:
        return explicit if TARGET_MAP[explicit] in names else None
    matches = [k for k, entry in TARGET_MAP.items() if entry in names]
    if len(matches) == 1:
        return matches[0]
    return None


def write_deterministic_jar(src_jar: pathlib.Path, dst_jar: pathlib.Path, replacements: dict[str, bytes]) -> str:
    tmp_dst = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda i: i.filename)
        with zipfile.ZipFile(tmp_dst, "w") as zout:
            seen: set[str] = set()
            for info in entries:
                name = info.filename
                if name in seen:
                    continue
                seen.add(name)
                if name.startswith("META-INF/") and name.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = replacements.get(name) if name in replacements else zin.read(name)
                ni = zipfile.ZipInfo(name, date_time=ZIP_DT)
                ni.create_system = 3
                ni.external_attr = info.external_attr
                if name.endswith("/") or (name.startswith("META-INF/jarjar/") and name.endswith(".jar")):
                    ni.compress_type = zipfile.ZIP_STORED
                else:
                    ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, data)
    os.replace(tmp_dst, dst_jar)
    return hashlib.sha256(dst_jar.read_bytes()).hexdigest()


def handle_fallingleaves(jar_path: pathlib.Path, out_path: pathlib.Path, check_only: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if FALLINGLEAVES_ATLAS not in zf.namelist():
            print(f"PRECOND_FAIL: missing {FALLINGLEAVES_ATLAS}", file=sys.stderr)
            return 2
        raw = zf.read(FALLINGLEAVES_ATLAS).decode("utf-8")
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"PRECOND_FAIL: invalid JSON in {FALLINGLEAVES_ATLAS}: {exc}", file=sys.stderr)
        return 2

    sources = doc.get("sources")
    if not isinstance(sources, list):
        print(f"PRECOND_FAIL: missing sources list in {FALLINGLEAVES_ATLAS}", file=sys.stderr)
        return 2

    has_falling_leaf = any(
        isinstance(s, dict) and s.get("type") in ("directory", "minecraft:directory") and s.get("source") == "falling_leaf"
        for s in sources
    )
    has_particle = any(
        isinstance(s, dict) and s.get("type") in ("directory", "minecraft:directory") and s.get("source") == "particle"
        for s in sources
    )
    if not has_falling_leaf:
        print(f"PRECOND_FAIL: falling_leaf source missing from {FALLINGLEAVES_ATLAS}", file=sys.stderr)
        return 2

    if not has_particle:
        print("CHECK_OK: fallingleaves leaves.json already excludes global particle directory")
        if not check_only and out_path != jar_path:
            shutil.copyfile(jar_path, out_path)
        return 0

    if check_only:
        print("CHECK_NEEDS_PATCH: fallingleaves leaves.json still includes global particle directory")
        return 1

    sha = write_deterministic_jar(
        jar_path,
        out_path,
        {FALLINGLEAVES_ATLAS: FALLINGLEAVES_PATCHED_JSON.encode("utf-8")},
    )
    print(f"PATCHED fallingleaves -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
    return 0


def handle_asm_target(
    target: str,
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: str | None,
) -> int:
    rel = TARGET_MAP[target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        if rel not in zf.namelist():
            print(f"PRECOND_FAIL: missing class {rel}", file=sys.stderr)
            return 2
        orig_bytes = zf.read(rel)

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="v21_svb_") as td:
        td_path = pathlib.Path(td)
        src_file = td_path / "V21ShadersVramBootPatcher.java"
        src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        in_cls = td_path / "in.class"
        out_cls = td_path / "out.class"
        in_cls.write_bytes(orig_bytes)

        c = subprocess.run([javac, "-cp", cp, str(src_file)], capture_output=True, text=True)
        if c.returncode != 0:
            print(f"PRECOND_FAIL: javac failed:\n{c.stderr}", file=sys.stderr)
            return 2

        mode = "check" if check_only else "patch"
        r = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "V21ShadersVramBootPatcher", target, mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout)
        if r.stderr:
            sys.stderr.write(r.stderr)
        if check_only or r.returncode != 0:
            return r.returncode

        new_bytes = out_cls.read_bytes()
        if new_bytes == orig_bytes:
            if out_path != jar_path:
                shutil.copyfile(jar_path, out_path)
            sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
            print(f"ALREADY_PATCHED {target} -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
            return 0

        sha = write_deterministic_jar(jar_path, out_path, {rel: new_bytes})
        print(f"PATCHED {target} -> {out_path} ({out_path.stat().st_size} B, sha256={sha})")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=pathlib.Path, help="Input JAR to check or patch")
    ap.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=needs patch, 2=precondition mismatch")
    ap.add_argument("--target", choices=sorted(TARGET_MAP.keys()), help="Explicit target selector (auto-detected if omitted)")
    ap.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place update)")
    ap.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"PRECOND_FAIL: missing JAR {args.jar}", file=sys.stderr)
        return 2

    target = detect_target(args.jar, args.target)
    if target is None:
        print(f"PRECOND_FAIL: JAR {args.jar.name} does not match expected target {args.target or '(auto)'}", file=sys.stderr)
        return 2

    out_path = args.output if args.output else args.jar
    if target == "fallingleaves":
        return handle_fallingleaves(args.jar, out_path, args.check)
    return handle_asm_target(target, args.jar, out_path, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
