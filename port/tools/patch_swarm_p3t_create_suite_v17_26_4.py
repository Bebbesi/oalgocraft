#!/usr/bin/env python3
"""p3t fix: Create-Suite v1.0.17 MP config-sync, runtime pack, recipe & CCK JEI fixes for MC 26.4.

Fixes 4 verified bugs inside `Create-Suite-26.4.jar`:
  1. [MP-2 Config Sync NPE] `dev/averageanime/config/ForeignFoodPatcher.apply()`:
     guard `item.components()` with `item.builtInRegistryHolder().areComponentsBound()` so real MP
     clients receiving synced `createfood` config during `ConfigSync.receiveSyncedConfig` (before
     item components are bound) do not throw `NullPointerException: Components not bound yet`.
  2. [BUG H3] `plus/dragons/createdragonsplus/data/runtime/RuntimePackResources`:
     filter `lambda$getNamespaces$0` to entries `startsWith(base)` (returning `""` otherwise) and
     silently return `false` for `""` in `lambda$getNamespaces$1`, eliminating all 11
     `Non [a-z0-9_.-] character in namespace .. in pack create_central_kitchen:runtime` WARNs.
  3. [BUG H4] `data/createfood/recipe/minecraft/crafting/compat/farmersdelight/{apple_cider,hot_cocoa,melon_juice}_bottle_from_crafting.json`:
     add negated `neoforge:tag_empty` condition on the required `#c:*_bucket` tag so recipes whose
     optional compat bucket tag is empty are cleanly skipped without 3 `RecipeManager` WARNs.
  4. [Client C5] `plus/dragons/createcentralkitchen/integration/farmersdelight/recipe/CuttingBoardRecipeConverters`
     + `CCKJeiPluginMixin`: guard `CuttingBoardRecipeConverters.canSaw` and `CCKJeiPluginMixin`
     `registerRecipes` against `CuttingBoardRecipe`s with empty `placementInfo().ingredients()`
     (eliminating `UncheckedExecutionException: NoSuchElementException` that broke CCK JEI plugin).

All bytecode edits are strictly Dedicated-Server safe (zero `net/minecraft/client/` refs introduced),
idempotent, deterministic, and validated with `CheckClassAdapter` + `BasicVerifier`.

Usage:
  python -B patch_swarm_p3t_create_suite_v17_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_create_suite_v17_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HELPER = "PatchCreateSuiteV17"
MARKER = "dev/averageanime/config/ForeignFoodPatcher.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")
]

CREATEFOOD_BUCKET_RECIPES = {
    "data/createfood/recipe/minecraft/crafting/compat/farmersdelight/apple_cider_bottle_from_crafting.json": "c:apple_cider_bucket",
    "data/createfood/recipe/minecraft/crafting/compat/farmersdelight/hot_cocoa_bottle_from_crafting.json": "c:hot_cocoa_bucket",
    "data/createfood/recipe/minecraft/crafting/compat/farmersdelight/melon_juice_bottle_from_crafting.json": "c:melon_juice_bucket",
}

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchCreateSuiteV17 {
    static final String FOREIGN_FOOD = "dev/averageanime/config/ForeignFoodPatcher";
    static final String RUNTIME_PACK = "plus/dragons/createdragonsplus/data/runtime/RuntimePackResources";
    static final String CCK_CONV = "plus/dragons/createcentralkitchen/integration/farmersdelight/recipe/CuttingBoardRecipeConverters";
    static final String CCK_JEI = "plus/dragons/createcentralkitchen/mixin/farmersdelight/CCKJeiPluginMixin";

    static final String ITEM = "net/minecraft/world/item/Item";
    static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String PLACEMENT_INFO = "net/minecraft/world/item/crafting/PlacementInfo";

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == var;
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] writeAndVerify(ClassNode cn, boolean checkNoClientRefs) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        if (checkNoClientRefs) {
            String latin1 = new String(out, java.nio.charset.StandardCharsets.ISO_8859_1);
            if (latin1.contains("net/minecraft/client/")) {
                throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
            }
        }

        ClassNode v = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(v, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(v.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "." + mn.name + mn.desc + ": " + e, e);
            }
        }
        return out;
    }

    // 1. ForeignFoodPatcher.apply(): guard item.components() with item.builtInRegistryHolder().areComponentsBound()
    static int patchForeignFood(ClassNode cn) {
        MethodNode m = findMethod(cn, "apply", "()V");
        List<AbstractInsnNode> r = realInsns(m.instructions);
        for (AbstractInsnNode n : r) {
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, HOLDER_REF, "areComponentsBound", "()Z")) {
                return 0; // already patched
            }
        }
        AbstractInsnNode anchor = null;
        LabelNode loopHead = null;
        for (int i = 0; i + 1 < r.size(); i++) {
            if (r.get(i) instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.GOTO && loopHead == null) {
                loopHead = jmp.label;
            }
            if (isVar(r.get(i), Opcodes.ALOAD, 2)
                    && isMethod(r.get(i + 1), Opcodes.INVOKEVIRTUAL, ITEM, "components",
                    "()Lnet/minecraft/core/component/DataComponentMap;")) {
                anchor = r.get(i);
                break;
            }
        }
        if (anchor == null || loopHead == null) {
            throw new IllegalStateException("Unexpected ForeignFoodPatcher.apply bytecode");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "builtInRegistryHolder",
                "()L" + HOLDER_REF + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "areComponentsBound", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
        m.instructions.insertBefore(anchor, guard);
        return 1;
    }

    // 2. RuntimePackResources: ignore entries outside base path (eliminates ".." namespace warnings)
    static int patchRuntimePack(ClassNode cn) {
        MethodNode m0 = findMethod(cn, "lambda$getNamespaces$0",
                "(Ljava/nio/file/Path;Ljava/nio/file/Path;)Ljava/lang/String;");
        MethodNode m1 = findMethod(cn, "lambda$getNamespaces$1", "(Ljava/lang/String;)Z");

        int changed = 0;

        List<AbstractInsnNode> r0 = realInsns(m0.instructions);
        boolean m0Patched = false;
        for (AbstractInsnNode n : r0) {
            if (isMethod(n, Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "startsWith",
                    "(Ljava/nio/file/Path;)Z")) {
                m0Patched = true;
                break;
            }
        }
        if (!m0Patched) {
            if (r0.size() < 5
                    || !isVar(r0.get(0), Opcodes.ALOAD, 0)
                    || !isVar(r0.get(1), Opcodes.ALOAD, 1)
                    || !isMethod(r0.get(2), Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "relativize",
                    "(Ljava/nio/file/Path;)Ljava/nio/file/Path;")) {
                throw new IllegalStateException("Unexpected RuntimePackResources.lambda$getNamespaces$0 bytecode");
            }
            LabelNode ok = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/nio/file/Path", "startsWith",
                    "(Ljava/nio/file/Path;)Z", true));
            guard.add(new JumpInsnNode(Opcodes.IFNE, ok));
            guard.add(new LdcInsnNode(""));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(ok);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m0.instructions.insertBefore(r0.get(0), guard);
            changed++;
        }

        List<AbstractInsnNode> r1 = realInsns(m1.instructions);
        boolean m1Patched = false;
        for (AbstractInsnNode n : r1) {
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z")) {
                m1Patched = true;
                break;
            }
        }
        if (!m1Patched) {
            if (r1.size() < 4
                    || !isVar(r1.get(0), Opcodes.ALOAD, 1)
                    || !isMethod(r1.get(1), Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier",
                    "isValidNamespace", "(Ljava/lang/String;)Z")) {
                throw new IllegalStateException("Unexpected RuntimePackResources.lambda$getNamespaces$1 bytecode");
            }
            LabelNode nonEmpty = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            guard.add(new InsnNode(Opcodes.ICONST_0));
            guard.add(new InsnNode(Opcodes.IRETURN));
            guard.add(nonEmpty);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m1.instructions.insertBefore(r1.get(0), guard);
            changed++;
        }
        return changed;
    }

    // 3. CuttingBoardRecipeConverters: guard canSaw + add safe JEI conversion helpers
    static int patchCckConverters(ClassNode cn) {
        int changed = 0;

        // 3a. Guard canSaw against empty placementInfo().ingredients()
        MethodNode canSaw = findMethod(cn, "canSaw", "(L" + RECIPE_HOLDER + ";)Z");
        List<AbstractInsnNode> rs = realInsns(canSaw.instructions);
        boolean sawPatched = false;
        for (AbstractInsnNode n : rs) {
            if (isMethod(n, Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z")) {
                sawPatched = true;
                break;
            }
        }
        if (!sawPatched) {
            LabelNode hasIng = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE, "placementInfo", "()L" + PLACEMENT_INFO + ";", true));
            g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACEMENT_INFO, "ingredients", "()Ljava/util/List;", false));
            g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            g.add(new JumpInsnNode(Opcodes.IFEQ, hasIng));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(hasIng);
            g.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            canSaw.instructions.insertBefore(rs.get(0), g);
            changed++;
        }

        // 3b. Add static safe list converter: oalgo$safeConvert(Collection, Predicate, Function) -> List
        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if ("oalgo$safeConvert".equals(m.name)) {
                hasHelper = true;
                break;
            }
        }
        if (!hasHelper) {
            MethodNode h = new MethodNode(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "oalgo$safeConvert",
                    "(Ljava/util/Collection;ZLjava/util/function/Function;)Ljava/util/List;",
                    null,
                    null
            );
            // args: 0=Collection recipes, 1=boolean requireSaw, 2=Function converter
            // locals: 3=ArrayList out, 4=Iterator it, 5=RecipeHolder holder, 6=RecipeHolder converted
            InsnList ins = h.instructions;
            LabelNode loopStart = new LabelNode();
            LabelNode loopEnd = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchBlk = new LabelNode();
            LabelNode afterSaw = new LabelNode();

            Object[] loopLocals = new Object[]{
                "java/util/Collection", Opcodes.INTEGER, "java/util/function/Function",
                "java/util/ArrayList", "java/util/Iterator"
            };
            Object[] holderLocals = new Object[]{
                "java/util/Collection", Opcodes.INTEGER, "java/util/function/Function",
                "java/util/ArrayList", "java/util/Iterator", RECIPE_HOLDER
            };

            ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

            ins.add(loopStart);
            ins.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));

            ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            ins.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

            // AllRecipeTypes.CAN_BE_AUTOMATED.test(holder)
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/simibubi/create/AllRecipeTypes", "CAN_BE_AUTOMATED", "Ljava/util/function/Predicate;"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

            // !holder.value().placementInfo().ingredients().isEmpty()
            ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()L" + RECIPE + ";", false));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE, "placementInfo", "()L" + PLACEMENT_INFO + ";", true));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACEMENT_INFO, "ingredients", "()Ljava/util/List;", false));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            ins.add(new JumpInsnNode(Opcodes.IFNE, loopStart));

            // if (requireSaw && !canSaw(holder)) continue;
            ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, afterSaw));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CCK_CONV, "canSaw", "(L" + RECIPE_HOLDER + ";)Z", false));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

            ins.add(afterSaw);
            ins.add(new FrameNode(Opcodes.F_FULL, holderLocals.length, holderLocals, 0, new Object[0]));
            ins.add(tryStart);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, tryEnd));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            ins.add(new InsnNode(Opcodes.POP));
            ins.add(tryEnd);
            ins.add(new FrameNode(Opcodes.F_FULL, holderLocals.length, holderLocals, 0, new Object[0]));
            ins.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

            ins.add(catchBlk);
            ins.add(new FrameNode(Opcodes.F_FULL, holderLocals.length, holderLocals, 1, new Object[]{"java/lang/RuntimeException"}));
            ins.add(new InsnNode(Opcodes.POP));
            ins.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

            ins.add(loopEnd);
            ins.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new InsnNode(Opcodes.ARETURN));

            h.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchBlk, "java/lang/RuntimeException"));
            cn.methods.add(h);
            changed++;
        }
        return changed;
    }

    // 4. CCKJeiPluginMixin.registerRecipes$farmersdelight: route both SAWING & DEPLOYING through oalgo$safeConvert
    static int patchCckJeiMixin(ClassNode cn) {
        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if (cand.name.contains("registerRecipes") && cand.desc.contains("IRecipeRegistration")) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("Missing CCKJeiPluginMixin registerRecipes method");
        }
        List<AbstractInsnNode> r = realInsns(m.instructions);
        for (AbstractInsnNode n : r) {
            if (isMethod(n, Opcodes.INVOKESTATIC, CCK_CONV, "oalgo$safeConvert",
                    "(Ljava/util/Collection;ZLjava/util/function/Function;)Ljava/util/List;")) {
                return 0; // already patched
            }
        }
        // Replace both:
        //   SAWING: aload 5; stream(); filter(CAN_BE_AUTOMATED); filter(canSaw); map(SAWING); toList()
        //   DEPLOYING: aload 5; stream(); filter(CAN_BE_AUTOMATED); map(DEPLOYING); toList()
        int replaced = 0;
        for (int i = 0; i < r.size(); i++) {
            if (isVar(r.get(i), Opcodes.ALOAD, 5)
                    && i + 1 < r.size()
                    && isMethod(r.get(i + 1), Opcodes.INVOKEINTERFACE, "java/util/Collection", "stream", "()Ljava/util/stream/Stream;")) {
                // Find matching Stream.toList() within 12 real insns
                int endIdx = -1;
                FieldInsnNode convField = null;
                boolean isSaw = false;
                for (int k = i + 2; k < Math.min(i + 12, r.size()); k++) {
                    AbstractInsnNode cur = r.get(k);
                    if (cur instanceof FieldInsnNode f && f.owner.equals(CCK_CONV)) {
                        convField = f;
                        if ("SAWING".equals(f.name)) isSaw = true;
                    }
                    if (isMethod(cur, Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;")) {
                        endIdx = k;
                        break;
                    }
                }
                if (endIdx < 0 || convField == null) {
                    throw new IllegalStateException("Unexpected CCKJeiPluginMixin stream layout");
                }
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                rep.add(new InsnNode(isSaw ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
                rep.add(new FieldInsnNode(Opcodes.GETSTATIC, convField.owner, convField.name, convField.desc));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CCK_CONV, "oalgo$safeConvert",
                        "(Ljava/util/Collection;ZLjava/util/function/Function;)Ljava/util/List;", false));
                m.instructions.insertBefore(r.get(i), rep);
                for (int k = i; k <= endIdx; k++) {
                    m.instructions.remove(r.get(k));
                }
                replaced++;
            }
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 stream conversions in CCKJeiPluginMixin, found " + replaced);
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchCreateSuiteV17 <check|apply> <jar> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jar = Path.of(args[1]);
        Path outDir = Path.of(args[2]);

        String[] classes = {FOREIGN_FOOD, RUNTIME_PACK, CCK_CONV, CCK_JEI};
        boolean[] shared = {true, true, true, false};

        int pending = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            for (int i = 0; i < classes.length; i++) {
                String entryName = classes[i] + ".class";
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) {
                    throw new IllegalStateException("Missing class entry: " + entryName);
                }
                byte[] raw = zf.getInputStream(ze).readAllBytes();
                ClassNode cn = new ClassNode();
                new ClassReader(raw).accept(cn, 0);
                int changed = switch (i) {
                    case 0 -> patchForeignFood(cn);
                    case 1 -> patchRuntimePack(cn);
                    case 2 -> patchCckConverters(cn);
                    case 3 -> patchCckJeiMixin(cn);
                    default -> 0;
                };
                if (changed > 0) {
                    pending++;
                    byte[] patched = writeAndVerify(cn, shared[i]);
                    if (!checkOnly) {
                        Path dst = outDir.resolve(entryName);
                        Files.createDirectories(dst.getParent());
                        Files.write(dst, patched);
                    }
                    System.out.println("PATCHED_CLASS " + entryName);
                } else {
                    if (shared[i]) {
                        String latin1 = new String(raw, java.nio.charset.StandardCharsets.ISO_8859_1);
                        if (latin1.contains("net/minecraft/client/")) {
                            throw new IllegalStateException("Forbidden client reference in shared class " + cn.name);
                        }
                    }
                    System.out.println("OK_CLASS " + entryName);
                }
            }
        }
        System.out.println("CLASS_PENDING=" + pending);
    }
}
"""


def find_java_tools() -> tuple[str, str]:
    candidates: list[Path] = []
    jh = os.environ.get("JAVA_HOME")
    if jh:
        candidates.append(Path(jh) / "bin")
    for base in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")):
        if base.is_dir():
            for child in sorted(base.iterdir(), reverse=True):
                candidates.append(child / "bin")
    exe = ".exe" if os.name == "nt" else ""
    for b in candidates:
        j = b / f"java{exe}"
        jc = b / f"javac{exe}"
        if j.is_file() and jc.is_file():
            return str(j), str(jc)
    return "java", "javac"


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    jars: list[str] = []
    for d in dirs:
        if not d:
            continue
        p = Path(d)
        if p.is_dir():
            jars.extend(str(j) for j in sorted(p.rglob("*.jar")))
    if not jars:
        raise RuntimeError(f"No OW2 ASM jars found in {dirs}; pass --asm-dir")
    return os.pathsep.join(jars)


def compute_resource_changes(jar_path: Path) -> dict[str, bytes]:
    updates: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for path, tag in CREATEFOOD_BUCKET_RECIPES.items():
            if path not in names:
                raise RuntimeError(f"Missing expected createfood recipe: {path}")
            obj = json.loads(zf.read(path).decode("utf-8"))
            conds = obj.setdefault("neoforge:conditions", [])
            want_cond = {
                "type": "neoforge:not",
                "value": {"type": "neoforge:tag_empty", "tag": tag},
            }
            if want_cond not in conds:
                conds.append(want_cond)
                updates[path] = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
    return updates


def rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[int, bytes]] = {}
        for info in zin.infolist():
            name = info.filename
            if SIG_RE.match(name):
                continue
            if name in replacements:
                entries[name] = (zipfile.ZIP_DEFLATED, replacements[name])
            else:
                entries[name] = (info.compress_type, zin.read(name))
        for name, data in replacements.items():
            if name not in entries:
                entries[name] = (zipfile.ZIP_DEFLATED, data)

    with zipfile.ZipFile(tmp_path, "w") as zout:
        for name in sorted(entries.keys()):
            ctype, data = entries[name]
            zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
            if name.endswith("/") or ctype == zipfile.ZIP_STORED:
                zi.compress_type = zipfile.ZIP_STORED
                zout.writestr(zi, data)
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compresslevel=DEFLATE_LEVEL)

    with zipfile.ZipFile(tmp_path, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_path.unlink(missing_ok=True)
            raise RuntimeError(f"Corrupt zip entry after write: {bad}")

    os.replace(tmp_path, jar_path)


def discover_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            with zipfile.ZipFile(p, "r") as zf:
                if MARKER in zf.namelist():
                    found.append(p)
        elif p.is_dir():
            for j in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(j, "r") as zf:
                        if MARKER in zf.namelist():
                            found.append(j)
                except zipfile.BadZipFile:
                    continue
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    targets = discover_targets(args.paths)
    if not targets:
        print("ERROR: No target Create-Suite JAR found", file=sys.stderr)
        return 2

    java_exe, javac_exe = find_java_tools()
    asm_cp = find_asm_cp(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="create_v17_") as td:
        td_path = Path(td)
        src = td_path / f"{HELPER}.java"
        src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
        rc = subprocess.run([javac_exe, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if rc.returncode != 0:
            print(rc.stdout + rc.stderr, file=sys.stderr)
            return 2

        any_pending = False
        for jar in targets:
            res_updates = compute_resource_changes(jar)
            out_cls_dir = td_path / "out_cls"
            out_cls_dir.mkdir(exist_ok=True)
            cmd = [
                java_exe,
                "-cp",
                f"{td_path}{os.pathsep}{asm_cp}",
                HELPER,
                "check" if args.check else "apply",
                str(jar),
                str(out_cls_dir),
            ]
            run = subprocess.run(cmd, capture_output=True, text=True)
            if run.returncode != 0:
                print(run.stdout + run.stderr, file=sys.stderr)
                return 2
            print(run.stdout.strip())
            m = re.search(r"CLASS_PENDING=(\d+)", run.stdout)
            cls_pending = int(m.group(1)) if m else 0
            res_pending = len(res_updates)
            print(f"{jar.name}: class_pending={cls_pending} res_updates={res_pending}")

            if cls_pending == 0 and res_pending == 0:
                continue

            any_pending = True
            if args.check:
                continue

            replacements = dict(res_updates)
            for p in out_cls_dir.rglob("*.class"):
                rel = p.relative_to(out_cls_dir).as_posix()
                replacements[rel] = p.read_bytes()
            rewrite_jar_deterministic(jar, replacements)
            print(f"APPLIED {jar.name}: {len(replacements)} updated/added")

        if args.check:
            return 1 if any_pending else 0
        return 0


if __name__ == "__main__":
    sys.exit(main())
