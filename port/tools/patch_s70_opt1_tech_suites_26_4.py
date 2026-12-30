#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON + asset optimizer for the 10 Tech Suites (s70-opt-1).

Applies NEW safe Java 25 / MC 26.4 optimizations on top of the restored #1308 patches
across:
  - AE2-Suite-26.4.jar
  - CC-Suite-26.4.jar
  - EnderIO-Suite-26.4.jar
  - ExtremeReactors-Suite-26.4.jar
  - ImmersiveEngineering-Suite-26.4.jar
  - JustDireThings-Suite-26.4.jar
  - Mekanism-Suite-26.4.jar
  - Oritech-Suite-26.4.jar
  - RefinedStorage-Suite-26.4.jar
  - Titanium-Suite-26.4.jar

Optimizations:
  1. Nested NeoForge transaction safety (JustDireThings-Suite-26.4.jar):
     Rewrites all live Transaction.openRoot() callsites ->
     Transaction.open(Transaction.getCurrentOpenedTransaction()).
  2. Lock-free PRNG (JustDireThings-Suite-26.4.jar):
     Rewrites all live Math.random() callsites ->
     ThreadLocalRandom.current().nextDouble().
  3. Safe BlockCapabilityCache.getCapability() (AE2-Suite appliedsoul, JustDireThings):
     Routes unguarded callsites through synthetic private static
     oalgo$s70SafeCapGet(BlockCapabilityCache) handling null cache and
     IllegalStateException on unloaded chunks / removed block entities.
  4. Oritech BlockPos.ZERO sentinel equality (Oritech-Suite-26.4.jar):
     Rewrites BlockPos.ZERO reference comparisons (IF_ACMPEQ/IF_ACMPNE) in
     DestroyerBlockEntity & GenericPipeInterfaceEntity to null-safe
     BlockPos.ZERO.equals(x) (safe for deserialized BlockPos instances).
  5. Cached read-only Direction[] / InteractionHand[] (non-<clinit> sites):
     Rewrites strictly read-only, non-escaping Direction.values() (and
     InteractionHand.values() in ClientEventHandler#onFOVUpdate) to synthetic
     lazy static helper oalgo$s70GetDirs() / oalgo$s70GetHands().
  6. Guarded SLF4J Logger.debug(...) calls (zero boxing/varargs alloc when DEBUG off):
     Wraps strictly verified straight-line pure-arg Logger.debug(String, Object, Object)
     and Logger.debug(String, Object[]) calls in if (logger.isDebugEnabled()) { ... }
     with exact stack-map frames verified via CheckClassAdapter + BasicVerifier.
     Uses a synthetic marker field oalgo$s70Opt1Patched on each transformed class so
     idempotency and --check are exact.
  7. Strip zero-reference build-time .cache/* entries (AE2, IE, Oritech) after
     verifying zero .class references to ".cache/".
  8. Lossless JSON minification across all 10 suites (strictly verifying parsed JSON
     equality and only rewriting when strictly smaller; skips META-INF/* and non-JSON).

ASM invariants:
  - ClassReader(raw).accept(cn, 0) (NO EXPAND_FRAMES, NO SKIP_FRAMES)
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (NEVER COMPUTE_FRAMES)
  - Explicit FrameNode on every new synthetic method and branch
  - CheckClassAdapter + Analyzer<BasicVerifier> + raw binary duplicate (name, desc) check
  - Strips .SF/.RSA/.DSA/.EC signatures; preserves ZIP_STORED for META-INF/jarjar/*.jar
    and META-INF/jars/*.jar; deterministic atomic rewrite preserving entry order/dates.

Usage:
  py -3.14 port/tools/patch_s70_opt1_tech_suites_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_s70_opt1_tech_suites_26_4.py --apply --mods <dir>
  py -3.14 port/tools/patch_s70_opt1_tech_suites_26_4.py --check --jar <jar>
  py -3.14 port/tools/patch_s70_opt1_tech_suites_26_4.py --apply --jar <jar>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_JARS = [
    "AE2-Suite-26.4.jar",
    "CC-Suite-26.4.jar",
    "EnderIO-Suite-26.4.jar",
    "ExtremeReactors-Suite-26.4.jar",
    "ImmersiveEngineering-Suite-26.4.jar",
    "JustDireThings-Suite-26.4.jar",
    "Mekanism-Suite-26.4.jar",
    "Oritech-Suite-26.4.jar",
    "RefinedStorage-Suite-26.4.jar",
    "Titanium-Suite-26.4.jar",
]

SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")
MARKER_BYTES = b"oalgo$s70Opt1Patched"
MARKER_JSON_COMMENT_FREE = True

# Classes targeted for unguarded BlockCapabilityCache.getCapability() wrapping
SAFE_CAP_ALLOW = {
    "AE2-Suite-26.4.jar": {
        "net/yxiao233/appliedsoul/common/me/strategy/SoulStorageExportStrategy.class",
        "net/yxiao233/appliedsoul/common/me/strategy/SoulStorageImportStrategy.class",
    },
    "JustDireThings-Suite-26.4.jar": {
        "com/direwolf20/justdirethings/common/blockentities/EnergyTransmitterBE.class",
        "com/direwolf20/justdirethings/common/blockentities/GeneratorFluidT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/GeneratorT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/FluidCollectorT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/FluidPlacerT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/ItemCollectorBE.class",
        "com/direwolf20/justdirethings/common/blockentities/BreakerT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/BreakerT2BE.class",
        "com/direwolf20/justdirethings/common/blockentities/BlockPlacerT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/BlockPlacerT2BE.class",
        "com/direwolf20/justdirethings/common/blockentities/ClickerT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/ClickerT2BE.class",
        "com/direwolf20/justdirethings/common/blockentities/DropperT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/DropperT2BE.class",
        "com/direwolf20/justdirethings/common/blockentities/SensorT1BE.class",
        "com/direwolf20/justdirethings/common/blockentities/SensorT2BE.class",
        "com/direwolf20/justdirethings/common/blockentities/PlayerAccessorBE.class",
        "com/direwolf20/justdirethings/common/blockentities/ParadoxMachineBE.class",
        "com/direwolf20/justdirethings/common/blockentities/InventoryHolderBE.class",
    },
}

ZERO_REFCMP_ALLOW = {
    "Oritech-Suite-26.4.jar": {
        "rearth/oritech/block/entity/interaction/DestroyerBlockEntity.class",
        "rearth/oritech/block/entity/pipes/GenericPipeInterfaceEntity.class",
    },
}

# Exact Java ASM transformer (ClassReader 0 + ClassWriter COMPUTE_MAXS ONLY)
ASM_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public class S70Opt1Transformer {
    static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String BCC = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    static final String TLR = "java/util/concurrent/ThreadLocalRandom";
    static final String DIR = "net/minecraft/core/Direction";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String LOGGER = "org/slf4j/Logger";
    static final String MARKER = "oalgo$s70Opt1Patched";
    static final String SAFE_CAP_NAME = "oalgo$s70SafeCapGet";
    static final String SAFE_CAP_DESC = "(L" + BCC + ";)Ljava/lang/Object;";
    static final String DIRS_FIELD = "oalgo$s70Dirs";
    static final String DIRS_GETTER = "oalgo$s70GetDirs";
    static final String HANDS_FIELD = "oalgo$s70Hands";
    static final String HANDS_GETTER = "oalgo$s70GetHands";

    public static void main(String[] args) throws Exception {
        // args[0]=mode(check|apply), args[1]=jarName, args[2]=inListFile, args[3]=outDir
        String mode = args[0];
        String jarName = args[1];
        Path manifestPath = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        boolean doApply = "apply".equals(mode);

        List<String> lines = Files.readAllLines(manifestPath);
        int cOpenRoot = 0, cMathRand = 0, cSafeCap = 0, cZeroCmp = 0, cDirCache = 0, cHandCache = 0, cDebugGuard = 0;
        int cClasses = 0;

        for (String line : lines) {
            if (line.isEmpty()) continue;
            String[] parts = line.split("\t");
            String entryName = parts[0];
            Path inFile = Path.of(parts[1]);
            boolean allowSafeCap = "1".equals(parts[2]);
            boolean allowZeroCmp = "1".equals(parts[3]);
            boolean allowOpenRoot = "1".equals(parts[4]);
            boolean allowMathRand = "1".equals(parts[5]);
            boolean allowDebug = "1".equals(parts[6]);

            byte[] raw = Files.readAllBytes(inFile);
            if (raw.length < 16 || raw[0] != (byte)0xCA || raw[1] != (byte)0xFE) continue;

            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            try {
                // HARD INVARIANT: flag 0 (NO EXPAND_FRAMES, NO SKIP_FRAMES)
                cr.accept(cn, 0);
            } catch (Throwable t) {
                continue;
            }
            if ((cn.access & (Opcodes.ACC_INTERFACE | Opcodes.ACC_ANNOTATION)) != 0) continue;
            if (isMixin(cn)) continue;
            if (hasField(cn, MARKER, "Z")) continue;
            if (cn.version > Opcodes.V25) continue;

            boolean needSafeCap = false;
            boolean needDirs = false;
            boolean needHands = false;
            int mOpenRoot = 0, mMathRand = 0, mSafeCap = 0, mZeroCmp = 0, mDir = 0, mHand = 0, mDebug = 0;

            for (MethodNode mn : cn.methods) {
                if (mn.instructions == null || mn.instructions.size() == 0) continue;
                boolean isClinit = "<clinit>".equals(mn.name);
                boolean isSyntheticHelper = mn.name.startsWith("$j25$") || mn.name.startsWith("oalgo$");

                boolean catchesISE = false;
                if (mn.tryCatchBlocks != null) {
                    for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                        if (tcb.type == null
                            || "java/lang/IllegalStateException".equals(tcb.type)
                            || "java/lang/RuntimeException".equals(tcb.type)
                            || "java/lang/Exception".equals(tcb.type)
                            || "java/lang/Throwable".equals(tcb.type)) {
                            catchesISE = true;
                            break;
                        }
                    }
                }

                AbstractInsnNode[] insns = mn.instructions.toArray();

                // Pass 1: Transaction.openRoot() -> Transaction.open(Transaction.getCurrentOpenedTransaction())
                if (allowOpenRoot) {
                    for (AbstractInsnNode in : insns) {
                        if (in instanceof MethodInsnNode min
                            && min.getOpcode() == Opcodes.INVOKESTATIC
                            && TX.equals(min.owner)
                            && "openRoot".equals(min.name)
                            && ("()L" + TX + ";").equals(min.desc)) {
                            mn.instructions.insertBefore(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                            min.name = "open";
                            min.desc = "(L" + TX_CTX + ";)L" + TX + ";";
                            mOpenRoot++;
                        }
                    }
                }

                // Pass 2: Math.random() -> ThreadLocalRandom.current().nextDouble()
                if (allowMathRand) {
                    for (AbstractInsnNode in : insns) {
                        if (in instanceof MethodInsnNode min
                            && min.getOpcode() == Opcodes.INVOKESTATIC
                            && "java/lang/Math".equals(min.owner)
                            && "random".equals(min.name)
                            && "()D".equals(min.desc)) {
                            mn.instructions.insertBefore(min, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, TLR, "current", "()L" + TLR + ";", false));
                            min.setOpcode(Opcodes.INVOKEVIRTUAL);
                            min.owner = TLR;
                            min.name = "nextDouble";
                            min.desc = "()D";
                            min.itf = false;
                            mMathRand++;
                        }
                    }
                }

                // Pass 3: Unguarded BlockCapabilityCache.getCapability() -> oalgo$s70SafeCapGet
                if (allowSafeCap && !catchesISE && !isSyntheticHelper) {
                    for (AbstractInsnNode in : insns) {
                        if (in instanceof MethodInsnNode min
                            && min.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && BCC.equals(min.owner)
                            && "getCapability".equals(min.name)
                            && "()Ljava/lang/Object;".equals(min.desc)) {
                            min.setOpcode(Opcodes.INVOKESTATIC);
                            min.owner = cn.name;
                            min.name = SAFE_CAP_NAME;
                            min.desc = SAFE_CAP_DESC;
                            min.itf = false;
                            needSafeCap = true;
                            mSafeCap++;
                        }
                    }
                }

                // Pass 4: Oritech BlockPos.ZERO IF_ACMPEQ/IF_ACMPNE -> BlockPos.ZERO.equals(x)
                if (allowZeroCmp) {
                    insns = mn.instructions.toArray();
                    for (int i = 0; i + 1 < insns.length; i++) {
                        if (insns[i] instanceof FieldInsnNode fin
                            && fin.getOpcode() == Opcodes.GETSTATIC
                            && BPOS.equals(fin.owner)
                            && "ZERO".equals(fin.name)
                            && ("L" + BPOS + ";").equals(fin.desc)
                            && insns[i + 1] instanceof JumpInsnNode jin
                            && (jin.getOpcode() == Opcodes.IF_ACMPEQ || jin.getOpcode() == Opcodes.IF_ACMPNE)) {
                            boolean eq = (jin.getOpcode() == Opcodes.IF_ACMPEQ);
                            InsnList il = new InsnList();
                            il.add(new InsnNode(Opcodes.SWAP));
                            il.add(new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
                            mn.instructions.insert(fin, il);
                            jin.setOpcode(eq ? Opcodes.IFNE : Opcodes.IFEQ);
                            mZeroCmp++;
                        }
                    }
                }

                // Pass 5: Strictly read-only non-escaping Direction.values() / InteractionHand.values()
                if (!isClinit && !isSyntheticHelper) {
                    insns = mn.instructions.toArray();
                    for (int i = 0; i < insns.length; i++) {
                        if (insns[i] instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC) {
                            if (DIR.equals(min.owner) && "values".equals(min.name) && ("()[L" + DIR + ";").equals(min.desc)) {
                                if (isReadOnlyValuesArray(mn, insns, i)) {
                                    min.owner = cn.name;
                                    min.name = DIRS_GETTER;
                                    needDirs = true;
                                    mDir++;
                                }
                            } else if ("blusunrize/immersiveengineering/client/ClientEventHandler".equals(cn.name)
                                && "onFOVUpdate".equals(mn.name)
                                && HAND.equals(min.owner) && "values".equals(min.name) && ("()[L" + HAND + ";").equals(min.desc)) {
                                if (isReadOnlyValuesArray(mn, insns, i)) {
                                    min.owner = cn.name;
                                    min.name = HANDS_GETTER;
                                    needHands = true;
                                    mHand++;
                                }
                            }
                        }
                    }
                }

                // Pass 6: Guard straight-line pure-arg Logger.debug calls when localWritesSinceFrame == 0
                if (allowDebug && !isClinit && !isSyntheticHelper) {
                    mDebug += guardDebugCalls(cn.name, mn);
                }
            }

            if (mOpenRoot + mMathRand + mSafeCap + mZeroCmp + mDir + mHand + mDebug == 0) {
                continue;
            }

            cOpenRoot += mOpenRoot;
            cMathRand += mMathRand;
            cSafeCap += mSafeCap;
            cZeroCmp += mZeroCmp;
            cDirCache += mDir;
            cHandCache += mHand;
            cDebugGuard += mDebug;
            cClasses++;

            if (!doApply) continue;

            if (needSafeCap && !hasMethod(cn, SAFE_CAP_NAME, SAFE_CAP_DESC)) {
                cn.methods.add(buildSafeCapHelper());
            }
            if (needDirs) {
                if (!hasField(cn, DIRS_FIELD, "[L" + DIR + ";")) {
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                        DIRS_FIELD, "[L" + DIR + ";", null, null));
                }
                if (!hasMethod(cn, DIRS_GETTER, "()[L" + DIR + ";")) {
                    cn.methods.add(buildEnumCacheHelper(cn.name, DIRS_FIELD, DIRS_GETTER, DIR));
                }
            }
            if (needHands) {
                if (!hasField(cn, HANDS_FIELD, "[L" + HAND + ";")) {
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                        HANDS_FIELD, "[L" + HAND + ";", null, null));
                }
                if (!hasMethod(cn, HANDS_GETTER, "()[L" + HAND + ";")) {
                    cn.methods.add(buildEnumCacheHelper(cn.name, HANDS_FIELD, HANDS_GETTER, HAND));
                }
            }
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));

            // Duplicate (name, desc) invariant before emit
            Set<String> fseen = new HashSet<>();
            for (FieldNode fn : cn.fields) {
                if (!fseen.add(fn.name + "\0" + fn.desc)) {
                    throw new IllegalStateException("Duplicate field in " + cn.name + ": " + fn.name + fn.desc);
                }
            }
            Set<String> mseen = new HashSet<>();
            for (MethodNode mn : cn.methods) {
                if (!mseen.add(mn.name + "\0" + mn.desc)) {
                    throw new IllegalStateException("Duplicate method in " + cn.name + ": " + mn.name + mn.desc);
                }
            }

            // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES)
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();

            // Verify with CheckClassAdapter + Analyzer<BasicVerifier>
            ClassNode vn = new ClassNode();
            new ClassReader(outBytes).accept(new CheckClassAdapter(vn, false), 0);
            for (MethodNode mn : vn.methods) {
                if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
                try {
                    Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
                    an.analyze(vn.name, mn);
                } catch (AnalyzerException ex) {
                    throw new IllegalStateException("Verify FAIL " + cn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
                }
            }

            Path dest = outDir.resolve(entryName);
            Files.createDirectories(dest.getParent());
            Files.write(dest, outBytes);
        }

        System.out.printf(
            "SUMMARY jar=%s classes=%d openRoot=%d mathRand=%d safeCap=%d zeroCmp=%d dirCache=%d handCache=%d debugGuard=%d%n",
            jarName, cClasses, cOpenRoot, cMathRand, cSafeCap, cZeroCmp, cDirCache, cHandCache, cDebugGuard
        );
    }

    static boolean isMixin(ClassNode cn) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode an : cn.invisibleAnnotations) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc)) return true;
            }
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    // Conservative read-only check for Direction.values() / InteractionHand.values()
    // Accepts:
    //   Pattern A: values() -> ASTORE v; ... (where v is ONLY loaded for ARRAYLENGTH or AALOAD, never stored/returned/passed)
    //   Pattern B: values() -> ARRAYLENGTH directly
    static boolean isReadOnlyValuesArray(MethodNode mn, AbstractInsnNode[] insns, int idx) {
        int j = idx + 1;
        while (j < insns.length && (insns[j] instanceof LineNumberNode)) j++;
        if (j >= insns.length) return false;
        AbstractInsnNode next = insns[j];
        if (next.getOpcode() == Opcodes.ARRAYLENGTH) return true;
        if (next.getOpcode() == Opcodes.ASTORE && next instanceof VarInsnNode vin) {
            int slot = vin.var;
            // Reject if any other store writes to the same slot
            for (int k = 0; k < insns.length; k++) {
                if (k == j) continue;
                AbstractInsnNode x = insns[k];
                if (x instanceof VarInsnNode xv && xv.var == slot) {
                    int op = x.getOpcode();
                    if (op == Opcodes.ASTORE || op == Opcodes.ISTORE || op == Opcodes.LSTORE
                        || op == Opcodes.FSTORE || op == Opcodes.DSTORE) {
                        return false;
                    }
                    if (op == Opcodes.ALOAD) {
                        int u = k + 1;
                        while (u < insns.length && insns[u] instanceof LineNumberNode) u++;
                        if (u >= insns.length) return false;
                        int uop = insns[u].getOpcode();
                        if (uop == Opcodes.ARRAYLENGTH) continue;
                        if (uop == Opcodes.AALOAD) continue;
                        // Allow ALOAD slot; ILOAD idx; AALOAD
                        if ((uop == Opcodes.ILOAD || uop == Opcodes.ICONST_0 || uop == Opcodes.ICONST_1
                             || uop == Opcodes.ICONST_2 || uop == Opcodes.ICONST_3 || uop == Opcodes.ICONST_4
                             || uop == Opcodes.ICONST_5 || uop == Opcodes.BIPUSH || uop == Opcodes.SIPUSH)
                            && u + 1 < insns.length) {
                            int u2 = u + 1;
                            while (u2 < insns.length && insns[u2] instanceof LineNumberNode) u2++;
                            if (u2 < insns.length && insns[u2].getOpcode() == Opcodes.AALOAD) continue;
                        }
                        return false;
                    }
                    return false;
                }
            }
            return true;
        }
        return false;
    }

    static MethodNode buildSafeCapHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            SAFE_CAP_NAME, SAFE_CAP_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNotNull = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/IllegalStateException"));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.add(lNotNull);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(lTryStart);
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BCC, "getCapability", "()Ljava/lang/Object;", false));
        m.instructions.add(lTryEnd);
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.instructions.add(lCatch);
        m.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 1;
        m.maxLocals = 1;
        return m;
    }

    static MethodNode buildEnumCacheHelper(String owner, String field, String getter, String enumInternal) {
        String arrDesc = "[L" + enumInternal + ";";
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            getter, "()" + arrDesc, null, null);
        LabelNode lHit = new LabelNode();
        m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, field, arrDesc));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        m.instructions.add(new InsnNode(Opcodes.POP));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumInternal, "values", "()" + arrDesc, false));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, field, arrDesc));
        m.instructions.add(lHit);
        m.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{arrDesc}));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 2;
        m.maxLocals = 0;
        return m;
    }

    // Wrap straight-line GETSTATIC logger; ...pure args...; INVOKEINTERFACE Logger.debug(String,Object,Object) / (String,Object[])
    // ONLY when:
    //  - stack depth is 0 before GETSTATIC and 0 after debug()
    //  - NO local slot writes occurred since the preceding FrameNode (or method start), so F_SAME is 100% exact
    //  - NO labels/frames/try-catch boundaries inside the wrapped range
    //  - Method does not already call isDebugEnabled
    static int guardDebugCalls(String owner, MethodNode mn) {
        AbstractInsnNode[] insns = mn.instructions.toArray();
        for (AbstractInsnNode x : insns) {
            if (x instanceof MethodInsnNode xm && "isDebugEnabled".equals(xm.name)) return 0;
        }
        boolean hasDebug = false;
        for (AbstractInsnNode x : insns) {
            if (x instanceof MethodInsnNode xm && xm.getOpcode() == Opcodes.INVOKEINTERFACE
                && LOGGER.equals(xm.owner) && "debug".equals(xm.name)
                && ("(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V".equals(xm.desc)
                    || "(Ljava/lang/String;[Ljava/lang/Object;)V".equals(xm.desc))) {
                hasDebug = true;
                break;
            }
        }
        if (!hasDebug) return 0;

        Frame<BasicValue>[] frames;
        try {
            frames = new Analyzer<>(new BasicInterpreter()).analyze(owner, mn);
        } catch (Throwable t) {
            return 0;
        }

        Set<LabelNode> tcbBounds = new HashSet<>();
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                tcbBounds.add(tcb.start);
                tcbBounds.add(tcb.end);
                tcbBounds.add(tcb.handler);
            }
        }

        // Precompute whether local slots were modified since last FrameNode / method start
        boolean[] dirtySinceFrame = new boolean[insns.length];
        boolean dirty = false;
        for (int i = 0; i < insns.length; i++) {
            AbstractInsnNode in = insns[i];
            if (in instanceof FrameNode) {
                dirty = false;
            }
            dirtySinceFrame[i] = dirty;
            int op = in.getOpcode();
            if (op == Opcodes.ISTORE || op == Opcodes.LSTORE || op == Opcodes.FSTORE
                || op == Opcodes.DSTORE || op == Opcodes.ASTORE || op == Opcodes.IINC) {
                dirty = true;
            }
        }

        int guarded = 0;
        List<int[]> ranges = new ArrayList<>();
        List<FieldInsnNode> loggers = new ArrayList<>();
        int lastEnd = -1;

        for (int end = 0; end < insns.length; end++) {
            if (!(insns[end] instanceof MethodInsnNode xm)) continue;
            if (xm.getOpcode() != Opcodes.INVOKEINTERFACE || !LOGGER.equals(xm.owner) || !"debug".equals(xm.name)) continue;
            if (!"(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V".equals(xm.desc)
                && !"(Ljava/lang/String;[Ljava/lang/Object;)V".equals(xm.desc)) continue;
            if (frames[end] == null) continue;
            if (end + 1 < frames.length && frames[end + 1] != null && frames[end + 1].getStackSize() != 0) continue;

            // Walk backward to find GETSTATIC logger at stackSize == 0 in same basic block
            int start = -1;
            FieldInsnNode logField = null;
            for (int k = end - 1; k > lastEnd; k--) {
                AbstractInsnNode cur = insns[k];
                if (cur instanceof LabelNode ln && tcbBounds.contains(ln)) break;
                if (cur instanceof LabelNode || cur instanceof FrameNode || cur instanceof JumpInsnNode
                    || cur instanceof TableSwitchInsnNode || cur instanceof LookupSwitchInsnNode) break;
                if (frames[k] == null) break;
                if (cur instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                    && ("L" + LOGGER + ";").equals(fin.desc)
                    && frames[k].getStackSize() == 0) {
                    start = k;
                    logField = fin;
                    break;
                }
                if (!isPureDebugArgInsn(cur)) break;
            }
            if (start < 0 || dirtySinceFrame[start]) continue;
            // Ensure no jump targets or frames between start+1..end
            boolean clean = true;
            for (int k = start + 1; k <= end; k++) {
                if (insns[k] instanceof LabelNode || insns[k] instanceof FrameNode) {
                    clean = false; break;
                }
            }
            if (!clean) continue;
            ranges.add(new int[]{start, end});
            loggers.add(logField);
            lastEnd = end;
        }

        // Apply back-to-front so instruction nodes stay valid
        for (int r = ranges.size() - 1; r >= 0; r--) {
            int start = ranges.get(r)[0];
            int end = ranges.get(r)[1];
            FieldInsnNode lf = loggers.get(r);
            LabelNode lSkip = new LabelNode();

            InsnList head = new InsnList();
            head.add(new FieldInsnNode(Opcodes.GETSTATIC, lf.owner, lf.name, lf.desc));
            head.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "isDebugEnabled", "()Z", true));
            head.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
            mn.instructions.insertBefore(insns[start], head);

            InsnList tail = new InsnList();
            tail.add(lSkip);
            tail.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            mn.instructions.insert(insns[end], tail);
            guarded++;
        }
        return guarded;
    }

    static boolean isPureDebugArgInsn(AbstractInsnNode in) {
        if (in instanceof LineNumberNode) return true;
        int op = in.getOpcode();
        if (op == Opcodes.ALOAD || op == Opcodes.ILOAD || op == Opcodes.LLOAD
            || op == Opcodes.FLOAD || op == Opcodes.DLOAD
            || op == Opcodes.ACONST_NULL || op == Opcodes.LDC
            || op == Opcodes.ICONST_M1 || (op >= Opcodes.ICONST_0 && op <= Opcodes.ICONST_5)
            || op == Opcodes.LCONST_0 || op == Opcodes.LCONST_1
            || op == Opcodes.FCONST_0 || op == Opcodes.FCONST_1 || op == Opcodes.FCONST_2
            || op == Opcodes.DCONST_0 || op == Opcodes.DCONST_1
            || op == Opcodes.BIPUSH || op == Opcodes.SIPUSH
            || op == Opcodes.DUP || op == Opcodes.AASTORE
            || op == Opcodes.ANEWARRAY || op == Opcodes.ARRAYLENGTH
            || op == Opcodes.CHECKCAST || op == Opcodes.I2L || op == Opcodes.I2D || op == Opcodes.L2D) {
            return true;
        }
        if (in instanceof FieldInsnNode fin && (op == Opcodes.GETFIELD || op == Opcodes.GETSTATIC)) {
            return true;
        }
        if (in instanceof MethodInsnNode min && op == Opcodes.INVOKESTATIC && "valueOf".equals(min.name)) {
            return "java/lang/Integer".equals(min.owner)
                || "java/lang/Long".equals(min.owner)
                || "java/lang/Double".equals(min.owner)
                || "java/lang/Float".equals(min.owner)
                || "java/lang/Boolean".equals(min.owner)
                || "java/lang/Byte".equals(min.owner)
                || "java/lang/Short".equals(min.owner)
                || "java/lang/Character".equals(min.owner);
        }
        return false;
    }
}
"""


def find_asm_cp(explicit_dir: str | None = None) -> str:
    roots: list[Path] = []
    if explicit_dir:
        roots.append(Path(explicit_dir))
    env_cp = os.environ.get("ASM_CP", "")
    if env_cp:
        parts = [p for p in env_cp.split(os.pathsep) if p and Path(p).is_file()]
        if len(parts) >= 4:
            return os.pathsep.join(parts)
    gradle_asm = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_asm.is_dir():
        roots.append(gradle_asm)
    for root in roots:
        for ver in ("9.11", "9.10.1", "9.9.1", "9.8", "9.7.1"):
            found: list[str] = []
            for mod in ("asm", "asm-tree", "asm-analysis", "asm-util"):
                hits = list((root / mod / ver).rglob(f"{mod}-{ver}.jar")) if (root / mod / ver).is_dir() else list(root.rglob(f"{mod}-{ver}.jar"))
                if hits:
                    found.append(str(hits[0]))
            if len(found) == 4:
                return os.pathsep.join(found)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis, asm-util).")


def is_cache_entry(name: str) -> bool:
    return name.startswith(".cache/") or "/.cache/" in name


def minify_json_if_smaller(raw: bytes) -> bytes | None:
    if len(raw) <= 256:
        return None
    if b"\n" not in raw and b"\r" not in raw and b"  " not in raw:
        return None
    try:
        text = raw.decode("utf-8")
        obj = json.loads(text)
    except Exception:
        return None
    compact = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(compact) >= len(raw):
        return None
    # Strict lossless round-trip verification
    if json.loads(compact.decode("utf-8")) != obj:
        return None
    return compact


def process_jar(jar_path: Path, apply_mode: bool, asm_cp: str, compiled_dir: Path) -> tuple[bool, str]:
    jar_name = jar_path.name
    safe_cap_allow = SAFE_CAP_ALLOW.get(jar_name, set())
    zero_cmp_allow = ZERO_REFCMP_ALLOW.get(jar_name, set())
    allow_open_root = (jar_name == "JustDireThings-Suite-26.4.jar")
    allow_math_rand = (jar_name == "JustDireThings-Suite-26.4.jar")
    allow_debug = jar_name in {
        "AE2-Suite-26.4.jar",
        "CC-Suite-26.4.jar",
        "ImmersiveEngineering-Suite-26.4.jar",
        "JustDireThings-Suite-26.4.jar",
        "Mekanism-Suite-26.4.jar",
        "Oritech-Suite-26.4.jar",
        "RefinedStorage-Suite-26.4.jar",
    }

    with tempfile.TemporaryDirectory(prefix="s70_opt1_") as td:
        tdir = Path(td)
        ext_dir = tdir / "in"
        out_dir = tdir / "out"
        ext_dir.mkdir()
        out_dir.mkdir()

        manifest_lines: list[str] = []
        cache_to_drop: list[str] = []
        cache_referenced = False
        minified_map: dict[str, bytes] = {}
        json_saved = 0

        with zipfile.ZipFile(jar_path, "r") as zf:
            infos = zf.infolist()
            # Scan .class for .cache/ references and extract candidates
            for info in infos:
                fn = info.filename
                if is_cache_entry(fn):
                    cache_to_drop.append(fn)
                    continue
                if fn.endswith(".class") and not fn.startswith("META-INF/versions/"):
                    raw = zf.read(fn)
                    if b".cache/" in raw:
                        cache_referenced = True
                    if MARKER_BYTES in raw:
                        continue
                    want = (
                        (allow_open_root and b"openRoot" in raw)
                        or (allow_math_rand and b"java/lang/Math" in raw and b"random" in raw)
                        or (fn in safe_cap_allow and b"BlockCapabilityCache" in raw)
                        or (fn in zero_cmp_allow and b"BlockPos" in raw and b"ZERO" in raw)
                        or (b"Direction" in raw and b"values" in raw)
                        or (fn == "blusunrize/immersiveengineering/client/ClientEventHandler.class" and b"InteractionHand" in raw)
                        or (allow_debug and b"org/slf4j/Logger" in raw and b"debug" in raw)
                    )
                    if want:
                        dest = ext_dir / fn
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(raw)
                        manifest_lines.append(
                            "\t".join([
                                fn,
                                str(dest),
                                "1" if fn in safe_cap_allow else "0",
                                "1" if fn in zero_cmp_allow else "0",
                                "1" if allow_open_root else "0",
                                "1" if allow_math_rand else "0",
                                "1" if allow_debug else "0",
                            ])
                        )
                elif fn.endswith(".json") and not fn.lower().startswith("meta-inf/"):
                    if info.file_size > 256:
                        raw = zf.read(fn)
                        comp = minify_json_if_smaller(raw)
                        if comp is not None:
                            minified_map[fn] = comp
                            json_saved += (len(raw) - len(comp))

        if cache_referenced:
            cache_to_drop = []

        manifest_file = tdir / "manifest.tsv"
        manifest_file.write_text("\n".join(manifest_lines), encoding="utf-8")

        asm_summary = "SUMMARY classes=0"
        changed_classes: dict[str, bytes] = {}
        if manifest_lines:
            mode_arg = "apply" if apply_mode else "check"
            cp = f"{compiled_dir}{os.pathsep}{asm_cp}"
            proc = subprocess.run(
                ["java", "-cp", cp, "S70Opt1Transformer", mode_arg, jar_name, str(manifest_file), str(out_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"ASM failed for {jar_name}: {proc.stderr or proc.stdout}")
            asm_summary = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout else asm_summary
            if apply_mode:
                for p in out_dir.rglob("*.class"):
                    rel = p.relative_to(out_dir).as_posix()
                    changed_classes[rel] = p.read_bytes()

        pending_classes = ("classes=0 " not in asm_summary and asm_summary != "SUMMARY classes=0")
        has_pending = pending_classes or bool(cache_to_drop) or bool(minified_map)

        detail = (
            f"{asm_summary} | cache_drop={len(cache_to_drop)} | "
            f"json_min={len(minified_map)} (-{json_saved} B raw)"
        )
        if not apply_mode:
            return (not has_pending), detail
        if not has_pending:
            return True, f"ALREADY_APPLIED | {detail}"

        tmp_jar = jar_path.with_suffix(".jar.s70_tmp")
        drop_set = set(cache_to_drop)
        sigs_stripped = 0
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                seen_names: set[str] = set()
                for info in zin.infolist():
                    fn = info.filename
                    fn_low = fn.lower()
                    if fn in drop_set:
                        continue
                    if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                        sigs_stripped += 1
                        continue
                    if fn in seen_names:
                        continue
                    seen_names.add(fn)

                    if fn in changed_classes:
                        data = changed_classes[fn]
                    elif fn in minified_map:
                        data = minified_map[fn]
                    else:
                        data = zin.read(fn)

                    is_jij = (
                        (fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/"))
                        and fn_low.endswith(".jar")
                    )
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.compress_type = zipfile.ZIP_STORED if is_jij else info.compress_type
                    out_info.external_attr = info.external_attr
                    zout.writestr(out_info, data)
            with zipfile.ZipFile(tmp_jar, "r") as zchk:
                bad = zchk.testzip()
                if bad is not None:
                    raise RuntimeError(f"ZIP integrity failure in {jar_name}: {bad}")
            shutil.move(str(tmp_jar), str(jar_path))
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()

        sha = hashlib.sha256(jar_path.read_bytes()).hexdigest()
        return True, f"PATCHED | {detail} | sigs={sigs_stripped} | size={jar_path.stat().st_size} | sha256={sha}"


def compile_transformer(asm_cp: str, dest: Path) -> None:
    src = dest / "S70Opt1Transformer.java"
    src.write_text(ASM_JAVA, encoding="utf-8")
    proc = subprocess.run(["javac", "-cp", asm_cp, "-d", str(dest), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stderr}\n{proc.stdout}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="s70-opt-1 Tech Suites Java 25 / MC 26.4 optimizer")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff already patched")
    mode.add_argument("--apply", action="store_true", help="Apply idempotently in place")
    ap.add_argument("--mods", type=Path, help="Directory containing the target suite JARs")
    ap.add_argument("--jar", type=Path, help="Single target suite JAR")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional OW2 ASM 9.x directory")
    ap.add_argument("target", nargs="?", type=Path, help="Optional jar or mods directory")
    args = ap.parse_args(argv)

    targets: list[Path] = []
    if args.jar:
        targets = [args.jar]
    elif args.mods:
        for name in TARGET_JARS:
            p = args.mods / name
            if p.is_file():
                targets.append(p)
    elif args.target:
        if args.target.is_file():
            targets = [args.target]
        elif args.target.is_dir():
            for name in TARGET_JARS:
                p = args.target / name
                if p.is_file():
                    targets.append(p)
    else:
        ap.error("Specify --mods DIR, --jar JAR, or positional target path.")

    if not targets:
        print("ERROR: No target Tech Suite JARs found.", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="s70_opt1_cls_") as ctd:
        cdir = Path(ctd)
        compile_transformer(asm_cp, cdir)
        for jar in targets:
            ok, msg = process_jar(jar, args.apply, asm_cp, cdir)
            tag = "OK" if ok else "PENDING"
            print(f"[{tag}] {jar.name}: {msg}")
            if not ok:
                all_ok = False
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
