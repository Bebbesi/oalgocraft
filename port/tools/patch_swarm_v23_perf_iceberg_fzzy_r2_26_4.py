#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher for #2854 Round 2 Render-thread hotspots (#2850 JFR):

1. Iceberg-Suite-26.4.jar
   - com/anthonyhilyard/itemborders/config/ItemBordersConfig:
     * Wraps `getBorderColorForItem(ItemStack, HolderLookup$Provider)` with a fast-path
       `IdentityHashMap<Item, Object>` cache (`oalgo$plainCache`) for items with unpatched
       default components (`stack.isComponentsPatchEmpty()`), avoiding per-slot per-frame
       `new PatchedDataComponentMap(...)`, `new ItemKey(...)`, and double `DataComponentMap.hashCode()`
       (`ItemBordersConfig$ItemKey.hashCode`: 10 Render-thread JFR samples).
     * Invalidates `oalgo$plainCache` in `onReload()` and whenever `emptyCache` is set.

2. Fzzy-Effects-Suite-26.4.jar
   - me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedCondition:
     * Adds a lazily-populated `volatile Condition[] oalgo$condArr` snapshot (invalidated in
       `setConditions$fzzy_config` and `withCondition*`) so `get()` and `checkConditions()`
       iterate a plain array with zero `Vector$Itr` allocations and zero `Vector` monitor locks.
   - einstein/subtle_effects/ticking/BiomeEffectsManager:
     * Replaces redundant `level.getFluidState(pos)` with `state.getFluidState()` in `tick(...)`.

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ICEBERG_DEFAULT = r"C:\oalgocraft\_release_staging\v1.0.15\mods\Iceberg-Suite-26.4.jar"
FZZY_DEFAULT = r"C:\oalgocraft\_build\merged-suites-v2\Fzzy-Effects-Suite-26.4.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchIcebergFzzyR2 {
    private static final String IB_OWNER = "com/anthonyhilyard/itemborders/config/ItemBordersConfig";
    private static final String IB_ENTRY = IB_OWNER + ".class";
    private static final String IB_ORIG_NAME = "oalgo$origGetBorderColorForItem";
    private static final String IB_DESC = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/HolderLookup$Provider;)Lcom/mojang/datafixers/util/Pair;";
    private static final String IB_CACHE_FIELD = "oalgo$plainCache";
    private static final String IB_NULL_FIELD = "OALGO$NULL";

    private static final String VC_OWNER = "me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedCondition";
    private static final String VC_ENTRY = VC_OWNER + ".class";
    private static final String VC_COND_INTERNAL = "me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedCondition$Condition";
    private static final String VC_COND_ARR_DESC = "[L" + VC_COND_INTERNAL + ";";
    private static final String VC_ARR_FIELD = "oalgo$condArr";

    private static final String BEM_OWNER = "einstein/subtle_effects/ticking/BiomeEffectsManager";
    private static final String BEM_ENTRY = BEM_OWNER + ".class";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchIcebergFzzyR2 <check|apply> <iceberg|fzzy> <jarPath>");
            System.exit(2);
        }
        String mode = args[0];
        String target = args[1];
        Path jarPath = Path.of(args[2]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }

        if ("iceberg".equals(target)) {
            handleIceberg(mode, jarPath);
        } else if ("fzzy".equals(target)) {
            handleFzzy(mode, jarPath);
        } else {
            System.err.println("Unknown target: " + target);
            System.exit(2);
        }
    }

    private static void handleIceberg(String mode, Path jarPath) throws Exception {
        byte[] orig = readEntry(jarPath, IB_ENTRY);
        if (orig == null) {
            System.err.println("Missing " + IB_ENTRY);
            System.exit(2);
        }
        boolean patched = hasField(orig, IB_CACHE_FIELD);
        if ("check".equals(mode)) {
            System.out.println("ICEBERG_ITEMBORDERS_CHECK=" + (patched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            System.out.println("ICEBERG_ITEMBORDERS_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }
        byte[] out = patchItemBorders(orig);
        rewriteJar(jarPath, Map.of(IB_ENTRY, out));
        System.out.println("ICEBERG_ITEMBORDERS_APPLY=PATCHED");
    }

    private static void handleFzzy(String mode, Path jarPath) throws Exception {
        byte[] vcOrig = readEntry(jarPath, VC_ENTRY);
        byte[] bemOrig = readEntry(jarPath, BEM_ENTRY);
        if (vcOrig == null || bemOrig == null) {
            System.err.println("Missing Fzzy target entry");
            System.exit(2);
        }
        boolean vcPatched = hasField(vcOrig, VC_ARR_FIELD);
        boolean bemPatched = isBemPatched(bemOrig);
        boolean patched = vcPatched && bemPatched;
        if ("check".equals(mode)) {
            System.out.println("FZZY_R2_CHECK=" + (patched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            System.out.println("FZZY_R2_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }
        Map<String, byte[]> updates = new LinkedHashMap<>();
        if (!vcPatched) updates.put(VC_ENTRY, patchValidatedCondition(vcOrig));
        if (!bemPatched) updates.put(BEM_ENTRY, patchBiomeEffects(bemOrig));
        rewriteJar(jarPath, updates);
        System.out.println("FZZY_R2_APPLY=PATCHED");
    }

    private static byte[] readEntry(Path jarPath, String entryName) throws IOException {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) return null;
            try (InputStream in = zf.getInputStream(ze)) {
                return in.readAllBytes();
            }
        }
    }

    private static boolean hasField(byte[] bytes, String name) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                ZipEntry outE = new ZipEntry(e.getName());
                outE.setTime(e.getTime());
                byte[] rep = replacements.get(e.getName());
                if (rep != null) {
                    zos.putNextEntry(outE);
                    zos.write(rep);
                    zos.closeEntry();
                } else {
                    if (e.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(e.getSize());
                        outE.setCompressedSize(e.getCompressedSize());
                        outE.setCrc(e.getCrc());
                    }
                    zos.putNextEntry(outE);
                    try (InputStream in = zf.getInputStream(e)) {
                        in.transferTo(zos);
                    }
                    zos.closeEntry();
                }
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
    }

    private static byte[] patchItemBorders(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        // 1. Add static OALGO$NULL sentinel + instance IdentityHashMap oalgo$plainCache
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                IB_NULL_FIELD, "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT,
                IB_CACHE_FIELD, "Ljava/util/IdentityHashMap;", null, null));

        // 2. Initialize OALGO$NULL in <clinit>
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        InsnList initNull = new InsnList();
        initNull.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        initNull.add(new InsnNode(Opcodes.DUP));
        initNull.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        initNull.add(new FieldInsnNode(Opcodes.PUTSTATIC, IB_OWNER, IB_NULL_FIELD, "Ljava/lang/Object;"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initNull);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initNull);
        }

        // 3. Clear oalgo$plainCache in onReload() and rename getBorderColorForItem -> oalgo$origGetBorderColorForItem
        boolean foundGet = false;
        boolean foundReload = false;
        String origSignature = null;
        for (MethodNode m : cn.methods) {
            if ("getBorderColorForItem".equals(m.name) && IB_DESC.equals(m.desc)) {
                m.name = IB_ORIG_NAME;
                m.access = (m.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;
                origSignature = m.signature;
                foundGet = true;
            } else if ("onReload".equals(m.name) && "()V".equals(m.desc)) {
                InsnList clr = new InsnList();
                clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                clr.add(new InsnNode(Opcodes.ACONST_NULL));
                clr.add(new FieldInsnNode(Opcodes.PUTFIELD, IB_OWNER, IB_CACHE_FIELD, "Ljava/util/IdentityHashMap;"));
                m.instructions.insert(clr);
                foundReload = true;
            }
        }
        if (!foundGet || !foundReload) {
            throw new IllegalStateException("Unexpected ItemBordersConfig shape: get=" + foundGet + " reload=" + foundReload);
        }

        // 4. Add fast-path wrapper getBorderColorForItem(ItemStack, HolderLookup$Provider)
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC, "getBorderColorForItem", IB_DESC, origSignature, null);
        // locals: 0=this, 1=ItemStack, 2=HolderLookup$Provider, 3=IdentityHashMap, 4=Object/Pair
        LabelNode checkPlain = new LabelNode();
        LabelNode miss = new LabelNode();
        LabelNode retNull = new LabelNode();
        LabelNode hasMap = new LabelNode();
        LabelNode putVal = new LabelNode();
        LabelNode done = new LabelNode();

        // if (this.emptyCache) { this.oalgo$plainCache = null; goto miss; }
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, IB_OWNER, "emptyCache", "Z"));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, checkPlain));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, IB_OWNER, IB_CACHE_FIELD, "Ljava/util/IdentityHashMap;"));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.GOTO, miss));

        // checkPlain: if (stack != null && stack.isComponentsPatchEmpty())
        wrapper.instructions.add(checkPlain);
        wrapper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isComponentsPatchEmpty", "()Z", false));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, miss));

        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, IB_OWNER, IB_CACHE_FIELD, "Ljava/util/IdentityHashMap;"));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));

        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, miss));

        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, IB_OWNER, IB_NULL_FIELD, "Ljava/lang/Object;"));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retNull));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wrapper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        wrapper.instructions.add(new InsnNode(Opcodes.ARETURN));

        wrapper.instructions.add(retNull);
        wrapper.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 2, new Object[] { "java/util/IdentityHashMap", "java/lang/Object" }, 0, null));
        wrapper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        wrapper.instructions.add(new InsnNode(Opcodes.ARETURN));

        // miss: Pair res = this.oalgo$origGetBorderColorForItem(stack, reg);
        wrapper.instructions.add(miss);
        wrapper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3,
                new Object[] { IB_OWNER, "net/minecraft/world/item/ItemStack", "net/minecraft/core/HolderLookup$Provider" },
                0, new Object[0]));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IB_OWNER, IB_ORIG_NAME, IB_DESC, false));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (!this.emptyCache && stack != null && stack.isComponentsPatchEmpty())
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, IB_OWNER, "emptyCache", "Z"));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNE, done));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isComponentsPatchEmpty", "()Z", false));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));

        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, IB_OWNER, IB_CACHE_FIELD, "Ljava/util/IdentityHashMap;"));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasMap));
        wrapper.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        wrapper.instructions.add(new InsnNode(Opcodes.DUP));
        wrapper.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, IB_OWNER, IB_CACHE_FIELD, "Ljava/util/IdentityHashMap;"));

        wrapper.instructions.add(hasMap);
        wrapper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[] { IB_OWNER, "net/minecraft/world/item/ItemStack", "net/minecraft/core/HolderLookup$Provider", "java/util/IdentityHashMap", "com/mojang/datafixers/util/Pair" },
                0, new Object[0]));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wrapper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, putVal));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, IB_OWNER, IB_NULL_FIELD, "Ljava/lang/Object;"));
        LabelNode doPut = new LabelNode();
        wrapper.instructions.add(new JumpInsnNode(Opcodes.GOTO, doPut));

        wrapper.instructions.add(putVal);
        wrapper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[] { IB_OWNER, "net/minecraft/world/item/ItemStack", "net/minecraft/core/HolderLookup$Provider", "java/util/IdentityHashMap", "com/mojang/datafixers/util/Pair" },
                2, new Object[] { "java/util/IdentityHashMap", "net/minecraft/world/item/Item" }));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));

        wrapper.instructions.add(doPut);
        wrapper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[] { IB_OWNER, "net/minecraft/world/item/ItemStack", "net/minecraft/core/HolderLookup$Provider", "java/util/IdentityHashMap", "com/mojang/datafixers/util/Pair" },
                3, new Object[] { "java/util/IdentityHashMap", "net/minecraft/world/item/Item", "java/lang/Object" }));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        wrapper.instructions.add(new InsnNode(Opcodes.POP));

        wrapper.instructions.add(done);
        wrapper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[] { IB_OWNER, "net/minecraft/world/item/ItemStack", "net/minecraft/core/HolderLookup$Provider", Opcodes.TOP, "com/mojang/datafixers/util/Pair" },
                0, new Object[0]));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wrapper.instructions.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(wrapper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchValidatedCondition(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE,
                VC_ARR_FIELD, VC_COND_ARR_DESC, null, null));

        // Add helper: private Condition[] oalgo$getCondArr()
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getCondArr", "()" + VC_COND_ARR_DESC, null, null);
        LabelNode hit = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VC_OWNER, VC_ARR_FIELD, VC_COND_ARR_DESC));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VC_OWNER, "conditions", "Ljava/util/Vector;"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new TypeInsnNode(Opcodes.ANEWARRAY, VC_COND_INTERNAL));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Vector", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, VC_COND_ARR_DESC));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, VC_OWNER, VC_ARR_FIELD, VC_COND_ARR_DESC));
        helper.instructions.add(hit);
        helper.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { VC_COND_ARR_DESC }, 0, null));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        boolean patchedGet = false;
        boolean patchedCheck = false;
        for (MethodNode m : cn.methods) {
            if ("get".equals(m.name) && "()Ljava/lang/Object;".equals(m.desc)) {
                rewriteVcGet(m);
                patchedGet = true;
            } else if ("checkConditions".equals(m.name) && "()Z".equals(m.desc)) {
                rewriteVcCheckConditions(m);
                patchedCheck = true;
            } else if ("setConditions$fzzy_config".equals(m.name) || "withCondition".equals(m.name)) {
                // Invalidate snapshot before every RETURN/ARETURN
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.RETURN || insn.getOpcode() == Opcodes.ARETURN) {
                        InsnList clr = new InsnList();
                        clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        clr.add(new InsnNode(Opcodes.ACONST_NULL));
                        clr.add(new FieldInsnNode(Opcodes.PUTFIELD, VC_OWNER, VC_ARR_FIELD, VC_COND_ARR_DESC));
                        m.instructions.insertBefore(insn, clr);
                    }
                }
            }
        }
        if (!patchedGet || !patchedCheck) {
            throw new IllegalStateException("Unexpected ValidatedCondition shape: get=" + patchedGet + " check=" + patchedCheck);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void rewriteVcGet(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        // locals: 0=this, 1=Condition[], 2=int i, 3=int len
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VC_OWNER, "oalgo$getCondArr", "()" + VC_COND_ARR_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));

        m.instructions.add(loop);
        m.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 3, new Object[] { VC_COND_ARR_DESC, Opcodes.INTEGER, Opcodes.INTEGER }, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC_COND_INTERNAL, "get", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, next));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VC_OWNER, "fallback", "Ljava/util/function/Supplier;"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));

        m.instructions.add(next);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new IincInsnNode(2, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

        m.instructions.add(done);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, "me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedMapped", "get", "()Ljava/lang/Object;", false));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void rewriteVcCheckConditions(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VC_OWNER, "oalgo$getCondArr", "()" + VC_COND_ARR_DESC, false));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));

        m.instructions.add(loop);
        m.instructions.add(new FrameNode(
                Opcodes.F_APPEND, 3, new Object[] { VC_COND_ARR_DESC, Opcodes.INTEGER, Opcodes.INTEGER }, 0, null));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.instructions.add(new InsnNode(Opcodes.AALOAD));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC_COND_INTERNAL, "get", "()Ljava/lang/Object;", true));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, next));
        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));

        m.instructions.add(next);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new IincInsnNode(2, 1));
        m.instructions.add(new JumpInsnNode(Opcodes.GOTO, loop));

        m.instructions.add(done);
        m.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static boolean isBemPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        for (MethodNode m : cn.methods) {
            if ("tick".equals(m.name)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/world/level/Level".equals(mi.owner)
                            && "getFluidState".equals(mi.name)) {
                        return false;
                    }
                }
                return true;
            }
        }
        return false;
    }

    private static byte[] patchBiomeEffects(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean replaced = false;
        for (MethodNode m : cn.methods) {
            if ("tick".equals(m.name)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode mi
                            && "net/minecraft/world/level/Level".equals(mi.owner)
                            && "getFluidState".equals(mi.name)
                            && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;".equals(mi.desc)) {
                        AbstractInsnNode p1 = mi.getPrevious();
                        AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                        if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                                && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0) {
                            m.instructions.remove(p2);
                            m.instructions.set(p1, new VarInsnNode(Opcodes.ALOAD, 2));
                            m.instructions.set(mi, new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL,
                                    "net/minecraft/world/level/block/state/BlockState",
                                    "getFluidState",
                                    "()Lnet/minecraft/world/level/material/FluidState;",
                                    false));
                            replaced = true;
                            break;
                        }
                    }
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("level.getFluidState(pos) pattern not found in BiomeEffectsManager.tick");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk_bin() -> Path:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) / "bin",
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ]
    for c in candidates:
        if (c / "javac.exe").is_file() and (c / "java.exe").is_file():
            return c
    raise FileNotFoundError("JDK 25 javac/java not found")


def find_asm_cp() -> str:
    asm_dirs = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    jars: list[str] = []
    for root in asm_dirs:
        if root.is_dir():
            for name in ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9."):
                for p in sorted(root.rglob(f"{name}*.jar")):
                    if not p.name.endswith(("-sources.jar", "-javadoc.jar")):
                        jars.append(str(p))
                        break
        if len(jars) >= 2:
            break
    if len(jars) < 2:
        raise FileNotFoundError(f"OW2 ASM 9.x jars not found (found: {jars})")
    return os.pathsep.join(jars)


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch ItemBorders ItemKey cache and Fzzy-Effects ValidatedCondition + BiomeEffectsManager")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("--target", choices=("all", "iceberg", "fzzy"), default="all")
    parser.add_argument("--iceberg-jar", default=ICEBERG_DEFAULT)
    parser.add_argument("--fzzy-jar", default=FZZY_DEFAULT)
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    jdk_bin = find_jdk_bin()
    asm_cp = find_asm_cp()

    targets: list[tuple[str, str]] = []
    if args.target in ("all", "iceberg"):
        targets.append(("iceberg", args.iceberg_jar))
    if args.target in ("all", "fzzy"):
        targets.append(("fzzy", args.fzzy_jar))

    with tempfile.TemporaryDirectory(prefix="oalgo_iceberg_fzzy_") as td:
        work_dir = Path(td)
        src = work_dir / "PatchIcebergFzzyR2.java"
        src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
        c = subprocess.run([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stdout + c.stderr, file=sys.stderr)
            return 2
        worst_rc = 0
        for tname, jpath in targets:
            r = subprocess.run(
                [str(jdk_bin / "java.exe"), "-cp", str(work_dir) + os.pathsep + asm_cp, "PatchIcebergFzzyR2", mode, tname, jpath],
                capture_output=True,
                text=True,
            )
            if r.stdout.strip():
                print(r.stdout.strip())
            if r.stderr.strip():
                print(r.stderr.strip(), file=sys.stderr)
            if r.returncode != 0:
                worst_rc = max(worst_rc, r.returncode)
        return worst_rc


if __name__ == "__main__":
    raise SystemExit(main())
