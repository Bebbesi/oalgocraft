#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for JEI-Suite-26.4.jar:
1. Dimension-change safe async JEI startup (`OalgoJeiAsyncStart.oalgo$isStale`):
   Remove `mc.level != level` from both `oalgo$isStale` overloads so changing dimensions
   mid-JEI-load does not silently discard the built runtime while StartEventObserver
   remains in JEI_STARTED.
2. SlotDisplay resolution fast-path & memoization (`OalgoJeiSlotDisplayCache`,
   `SlotDisplayInterpreterRegistry`, `SlotDisplayIngredientResolver`, `IngredientManager`,
   `DisplayIngredientAcceptor`, `VanillaPlugin`):
   - Short-circuit `SlotDisplay.Empty.INSTANCE`.
   - Filter `IIngredientType` fanout to only types with a `DisplayContentsFactory` or
     registered `ISlotDisplayInterpreter` (typically 2-3 instead of 15-20), and for
     `ItemSlotDisplay` / `TagSlotDisplay` / `ItemStackSlotDisplay` only types with
     `DisplayContentsFactory.ForStacks` or a matching interpreter (typically 1).
   - Memoize `ItemSlotDisplay` (by `Holder<Item>`, cap 131,072/role) and
     `TagSlotDisplay` (by `TagKey<Item>`, cap 32,768/role) per `RecipeIngredientRole`.
   - Fast-path `DisplayIngredientAcceptor.add(SlotDisplay)` to batch-add via `resolveList`
     with a single `onChange.run()` instead of streaming + per-element callback.
   - Clear `OalgoJeiSlotDisplayCache` in `VanillaPlugin.clearPlayerDependentCaches()`.
   - Leaves `SlotDisplayIngredientResolver$ResolutionSession` completely untouched.

Bytecode invariants: ClassWriter(COMPUTE_MAXS) ONLY, explicit FrameNodes, CheckClassAdapter
+ BasicVerifier + binary duplicate member check, deterministic ZIP, ZIP_STORED on JiJ.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import atomic_replace, find_asm_classpath, find_java_tool, is_signature_entry, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

ASYNC_START_CLS = "mezz/jei/library/startup/OalgoJeiAsyncStart.class"
REG_CLS = "mezz/jei/library/ingredients/SlotDisplayInterpreterRegistry.class"
RESOLVER_CLS = "mezz/jei/library/ingredients/SlotDisplayIngredientResolver.class"
MGR_CLS = "mezz/jei/library/ingredients/IngredientManager.class"
DIA_CLS = "mezz/jei/library/ingredients/DisplayIngredientAcceptor.class"
VANILLA_CLS = "mezz/jei/library/plugins/vanilla/VanillaPlugin.class"
CACHE_CLS = "mezz/jei/library/ingredients/OalgoJeiSlotDisplayCache.class"

TARGET_CLASSES = [
    ASYNC_START_CLS,
    REG_CLS,
    RESOLVER_CLS,
    MGR_CLS,
    DIA_CLS,
    VANILLA_CLS,
]

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class JeiStartupPerfAndDimPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String ASYNC_OWNER = "mezz/jei/library/startup/OalgoJeiAsyncStart";
    static final String JEI_STARTER = "mezz/jei/library/startup/JeiStarter";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";

    static final String REG_OWNER = "mezz/jei/library/ingredients/SlotDisplayInterpreterRegistry";
    static final String REG_KEY = "mezz/jei/library/ingredients/SlotDisplayInterpreterRegistry$Key";
    static final String RESOLVER_OWNER = "mezz/jei/library/ingredients/SlotDisplayIngredientResolver";
    static final String MGR_OWNER = "mezz/jei/library/ingredients/IngredientManager";
    static final String MGR_INTERNAL = "mezz/jei/library/ingredients/IIngredientManagerInternal";
    static final String DIA_OWNER = "mezz/jei/library/ingredients/DisplayIngredientAcceptor";
    static final String VANILLA_OWNER = "mezz/jei/library/plugins/vanilla/VanillaPlugin";
    static final String CACHE_OWNER = "mezz/jei/library/ingredients/OalgoJeiSlotDisplayCache";

    static final String II_MGR = "mezz/jei/api/runtime/IIngredientManager";
    static final String II_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    static final String II_TYPE_ARR = "[L" + II_TYPE + ";";
    static final String II_HELPER = "mezz/jei/api/ingredients/IIngredientHelper";
    static final String ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
    static final String ROLE_ARR = "[L" + ROLE + ";";
    static final String CTX_MAP = "net/minecraft/util/context/ContextMap";
    static final String SLOT_DISP = "net/minecraft/world/item/crafting/display/SlotDisplay";
    static final String SLOT_TYPE = SLOT_DISP + "$Type";
    static final String SLOT_EMPTY = SLOT_DISP + "$Empty";
    static final String SLOT_ITEM = SLOT_DISP + "$ItemSlotDisplay";
    static final String SLOT_TAG = SLOT_DISP + "$TagSlotDisplay";
    static final String SLOT_STACK = SLOT_DISP + "$ItemStackSlotDisplay";
    static final String DCF = "net/minecraft/world/item/crafting/display/DisplayContentsFactory";
    static final String DCF_STACKS = DCF + "$ForStacks";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_SET = "net/minecraft/core/HolderSet";

    static final String STREAM = "java/util/stream/Stream";
    static final String LIST = "java/util/List";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String COLLECTION = "java/util/Collection";
    static final String COLLECTIONS = "java/util/Collections";
    static final String SET = "java/util/Set";
    static final String HASH_SET = "java/util/HashSet";
    static final String MAP = "java/util/Map";
    static final String ITERATOR = "java/util/Iterator";
    static final String OPTIONAL = "java/util/Optional";
    static final String OBJECTS = "java/util/Objects";
    static final String RUNNABLE = "java/lang/Runnable";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String CHM_ARR = "[L" + CHM + ";";

    static final String MARKER_ASYNC = "oalgo$dimSafeStale26";
    static final String MARKER_REG = "oalgo$jeiSlotDispReg26";
    static final String MARKER_RESOLVER = "oalgo$jeiSlotDispCache26";
    static final String MARKER_DIA = "oalgo$jeiDiaFast26";

    static final String STALE4_DESC = "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + JEI_STARTER + ";J)Z";
    static final String STALE5_DESC = "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + JEI_STARTER + ";JJ)Z";
    static final String RESOLVE5_DESC =
            "(L" + II_MGR + ";L" + REG_OWNER + ";L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + STREAM + ";";
    static final String RESOLVE6_DESC =
            "(L" + II_MGR + ";L" + REG_OWNER + ";L" + II_TYPE + ";L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + STREAM + ";";
    static final String RESOLVE_LIST_DESC =
            "(L" + II_MGR + ";L" + REG_OWNER + ";L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 8) {
            System.err.println("Usage: JeiStartupPerfAndDimPatcher <check|apply> <async> <reg> <resolver> <mgr> <dia> <vanilla> <cache>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path pAsync = Path.of(args[1]);
        Path pReg = Path.of(args[2]);
        Path pResolver = Path.of(args[3]);
        Path pMgr = Path.of(args[4]);
        Path pDia = Path.of(args[5]);
        Path pVanilla = Path.of(args[6]);
        Path pCache = Path.of(args[7]);

        byte[] bAsync = Files.readAllBytes(pAsync);
        byte[] bReg = Files.readAllBytes(pReg);
        byte[] bResolver = Files.readAllBytes(pResolver);
        byte[] bMgr = Files.readAllBytes(pMgr);
        byte[] bDia = Files.readAllBytes(pDia);
        byte[] bVanilla = Files.readAllBytes(pVanilla);

        ClassNode cAsync = readClass(bAsync);
        ClassNode cReg = readClass(bReg);
        ClassNode cResolver = readClass(bResolver);
        ClassNode cMgr = readClass(bMgr);
        ClassNode cDia = readClass(bDia);
        ClassNode cVanilla = readClass(bVanilla);

        if (!validatePreconditions(cAsync, cReg, cResolver, cMgr, cDia, cVanilla)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean alreadyPatched =
                findField(cAsync, MARKER_ASYNC, "Z") != null
                && findField(cReg, MARKER_REG, "Z") != null
                && findField(cResolver, MARKER_RESOLVER, "Z") != null
                && findMethod(cMgr, "oalgo$getSlotDisplayInterpreterRegistry", "()L" + REG_OWNER + ";") != null
                && findField(cDia, MARKER_DIA, "Z") != null
                && vanillaCallsCacheClear(cVanilla)
                && Files.exists(pCache);

        if ("check".equals(mode)) {
            System.exit(alreadyPatched ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                System.exit(RC_OK);
            }
            patchAsyncStart(cAsync);
            patchRegistry(cReg);
            patchResolver(cResolver);
            patchManager(cMgr);
            patchDia(cDia);
            patchVanilla(cVanilla);

            byte[] outCache = buildCacheClass();
            verifyClassBytes(outCache);

            Files.write(pAsync, writeAndVerify(bAsync, cAsync));
            Files.write(pReg, writeAndVerify(bReg, cReg));
            Files.write(pResolver, writeAndVerify(bResolver, cResolver));
            Files.write(pMgr, writeAndVerify(bMgr, cMgr));
            Files.write(pDia, writeAndVerify(bDia, cDia));
            Files.write(pVanilla, writeAndVerify(bVanilla, cVanilla));
            Files.write(pCache, outCache);
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean vanillaCallsCacheClear(ClassNode cVanilla) {
        MethodNode mn = findMethod(cVanilla, "clearPlayerDependentCaches", "()V");
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == INVOKESTATIC
                    && CACHE_OWNER.equals(m.owner)
                    && "clear".equals(m.name)
                    && "()V".equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean validatePreconditions(
            ClassNode cAsync, ClassNode cReg, ClassNode cResolver,
            ClassNode cMgr, ClassNode cDia, ClassNode cVanilla) {
        if (!ASYNC_OWNER.equals(cAsync.name)
                || findMethod(cAsync, "oalgo$isStale", STALE4_DESC) == null
                || findMethod(cAsync, "oalgo$isStale", STALE5_DESC) == null) {
            System.err.println("Precondition failed on OalgoJeiAsyncStart");
            return false;
        }
        if (!REG_OWNER.equals(cReg.name)
                || findField(cReg, "universalInterpreters", "L" + MAP + ";") == null
                || findField(cReg, "interpreters", "L" + MAP + ";") == null) {
            System.err.println("Precondition failed on SlotDisplayInterpreterRegistry");
            return false;
        }
        if (!RESOLVER_OWNER.equals(cResolver.name)
                || findMethod(cResolver, "resolve", RESOLVE5_DESC) == null
                || findMethod(cResolver, "resolve", RESOLVE6_DESC) == null) {
            System.err.println("Precondition failed on SlotDisplayIngredientResolver");
            return false;
        }
        if (!MGR_OWNER.equals(cMgr.name)
                || findField(cMgr, "slotDisplayInterpreterRegistry", "L" + REG_OWNER + ";") == null) {
            System.err.println("Precondition failed on IngredientManager");
            return false;
        }
        if (!DIA_OWNER.equals(cDia.name)
                || findMethod(cDia, "add", "(L" + SLOT_DISP + ";)L" + DIA_OWNER + ";") == null
                || findField(cDia, "ingredientManager", "L" + MGR_INTERNAL + ";") == null
                || findField(cDia, "ingredients", "L" + LIST + ";") == null
                || findField(cDia, "onChange", "L" + RUNNABLE + ";") == null) {
            System.err.println("Precondition failed on DisplayIngredientAcceptor");
            return false;
        }
        if (!VANILLA_OWNER.equals(cVanilla.name)
                || findMethod(cVanilla, "clearPlayerDependentCaches", "()V") == null) {
            System.err.println("Precondition failed on VanillaPlugin");
            return false;
        }
        return true;
    }

    // 1. OalgoJeiAsyncStart: remove mc.level != level from both oalgo$isStale overloads
    static void patchAsyncStart(ClassNode cn) {
        if (findField(cn, MARKER_ASYNC, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER_ASYNC, "Z", null, Integer.valueOf(1)));
        }

        MethodNode m4 = findMethod(cn, "oalgo$isStale", STALE4_DESC);
        m4.instructions.clear();
        m4.tryCatchBlocks.clear();
        m4.localVariables = null;
        LabelNode l4True = new LabelNode();
        m4.instructions.add(new VarInsnNode(ALOAD, 0));
        m4.instructions.add(new MethodInsnNode(INVOKESTATIC, ASYNC_OWNER, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        m4.instructions.add(new JumpInsnNode(IFNE, l4True));
        m4.instructions.add(new VarInsnNode(ALOAD, 2));
        m4.instructions.add(new VarInsnNode(LLOAD, 3));
        m4.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, JEI_STARTER, "oalgo$isStaleGen", "(J)Z", false));
        m4.instructions.add(new JumpInsnNode(IFNE, l4True));
        m4.instructions.add(new InsnNode(ICONST_0));
        m4.instructions.add(new InsnNode(IRETURN));
        m4.instructions.add(l4True);
        m4.instructions.add(new FrameNode(F_NEW, 4, new Object[] { MC, CLIENT_LEVEL, JEI_STARTER, LONG }, 0, new Object[] {}));
        m4.instructions.add(new InsnNode(ICONST_1));
        m4.instructions.add(new InsnNode(IRETURN));

        MethodNode m5 = findMethod(cn, "oalgo$isStale", STALE5_DESC);
        m5.instructions.clear();
        m5.tryCatchBlocks.clear();
        m5.localVariables = null;
        LabelNode l5True = new LabelNode();
        m5.instructions.add(new VarInsnNode(LLOAD, 5));
        m5.instructions.add(new MethodInsnNode(INVOKESTATIC, ASYNC_OWNER, "oalgo$isWorkerSuperseded", "(J)Z", false));
        m5.instructions.add(new JumpInsnNode(IFNE, l5True));
        m5.instructions.add(new VarInsnNode(ALOAD, 0));
        m5.instructions.add(new MethodInsnNode(INVOKESTATIC, ASYNC_OWNER, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        m5.instructions.add(new JumpInsnNode(IFNE, l5True));
        m5.instructions.add(new VarInsnNode(ALOAD, 2));
        m5.instructions.add(new VarInsnNode(LLOAD, 3));
        m5.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, JEI_STARTER, "oalgo$isStaleGen", "(J)Z", false));
        m5.instructions.add(new JumpInsnNode(IFNE, l5True));
        m5.instructions.add(new InsnNode(ICONST_0));
        m5.instructions.add(new InsnNode(IRETURN));
        m5.instructions.add(l5True);
        m5.instructions.add(new FrameNode(F_NEW, 5, new Object[] { MC, CLIENT_LEVEL, JEI_STARTER, LONG, LONG }, 0, new Object[] {}));
        m5.instructions.add(new InsnNode(ICONST_1));
        m5.instructions.add(new InsnNode(IRETURN));
    }

    // 2. SlotDisplayInterpreterRegistry helpers
    static void patchRegistry(ClassNode cn) {
        if (findField(cn, MARKER_REG, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER_REG, "Z", null, Integer.valueOf(1)));
        }
        if (findField(cn, "oalgo$typesWithInterpreters", "L" + SET + ";") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_VOLATILE | ACC_SYNTHETIC,
                    "oalgo$typesWithInterpreters", "L" + SET + ";", null, null));
        }

        // public boolean oalgo$hasUniversalInterpreter(SlotDisplay$Type type)
        if (findMethod(cn, "oalgo$hasUniversalInterpreter", "(L" + SLOT_TYPE + ";)Z") == null) {
            MethodNode mn = new MethodNode(ACC_PUBLIC, "oalgo$hasUniversalInterpreter", "(L" + SLOT_TYPE + ";)Z", null, null);
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(GETFIELD, REG_OWNER, "universalInterpreters", "L" + MAP + ";"));
            mn.instructions.add(new VarInsnNode(ALOAD, 1));
            mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "containsKey", "(Ljava/lang/Object;)Z", true));
            mn.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(mn);
        }

        // public boolean oalgo$hasInterpreterForType(IIngredientType type)
        // locals: 0=this, 1=type, 2=set, 3=it, 4=key
        if (findMethod(cn, "oalgo$hasInterpreterForType", "(L" + II_TYPE + ";)Z") == null) {
            MethodNode mn = new MethodNode(ACC_PUBLIC, "oalgo$hasInterpreterForType", "(L" + II_TYPE + ";)Z", null, null);
            InsnList il = mn.instructions;
            LabelNode lHaveSet = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lLoopDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REG_OWNER, "oalgo$typesWithInterpreters", "L" + SET + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lHaveSet));

            il.add(new TypeInsnNode(NEW, HASH_SET));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, HASH_SET, "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REG_OWNER, "interpreters", "L" + MAP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "keySet", "()L" + SET + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 4, new Object[] { REG_OWNER, II_TYPE, SET, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, REG_KEY));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_KEY, "ingredientType", "()L" + II_TYPE + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopDone);
            il.add(new FrameNode(F_NEW, 3, new Object[] { REG_OWNER, II_TYPE, SET }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, REG_OWNER, "oalgo$typesWithInterpreters", "L" + SET + ";"));

            il.add(lHaveSet);
            il.add(new FrameNode(F_NEW, 3, new Object[] { REG_OWNER, II_TYPE, SET }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(mn);
        }

        // public boolean oalgo$hasInterpreterForDisplay(SlotDisplay$Type displayType, IIngredientType ingredientType)
        // locals: 0=this, 1=displayType, 2=ingredientType, 3=it, 4=key
        if (findMethod(cn, "oalgo$hasInterpreterForDisplay", "(L" + SLOT_TYPE + ";L" + II_TYPE + ";)Z") == null) {
            MethodNode mn = new MethodNode(
                    ACC_PUBLIC, "oalgo$hasInterpreterForDisplay", "(L" + SLOT_TYPE + ";L" + II_TYPE + ";)Z", null, null);
            InsnList il = mn.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, REG_OWNER, "interpreters", "L" + MAP + ";"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "keySet", "()L" + SET + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SET, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 4, new Object[] { REG_OWNER, SLOT_TYPE, II_TYPE, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lEnd));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, REG_KEY));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_KEY, "slotDisplayType", "()L" + SLOT_TYPE + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, OBJECTS, "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_KEY, "ingredientType", "()L" + II_TYPE + ";", false));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, OBJECTS, "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lEnd);
            il.add(new FrameNode(F_NEW, 4, new Object[] { REG_OWNER, SLOT_TYPE, II_TYPE, ITERATOR }, 0, new Object[] {}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
            cn.methods.add(mn);
        }
    }

    // 3. SlotDisplayIngredientResolver: delegate 5-arg resolve to OalgoJeiSlotDisplayCache.resolveStream
    static void patchResolver(ClassNode cn) {
        if (findField(cn, MARKER_RESOLVER, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER_RESOLVER, "Z", null, Integer.valueOf(1)));
        }
        MethodNode mn = findMethod(cn, "resolve", RESOLVE5_DESC);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new VarInsnNode(ALOAD, 3));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveStream", RESOLVE5_DESC, false));
        mn.instructions.add(new InsnNode(ARETURN));
    }

    // 4. IngredientManager: expose slotDisplayInterpreterRegistry
    static void patchManager(ClassNode cn) {
        if (findMethod(cn, "oalgo$getSlotDisplayInterpreterRegistry", "()L" + REG_OWNER + ";") == null) {
            MethodNode mn = new MethodNode(
                    ACC_PUBLIC, "oalgo$getSlotDisplayInterpreterRegistry", "()L" + REG_OWNER + ";", null, null);
            mn.instructions.add(new VarInsnNode(ALOAD, 0));
            mn.instructions.add(new FieldInsnNode(GETFIELD, MGR_OWNER, "slotDisplayInterpreterRegistry", "L" + REG_OWNER + ";"));
            mn.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(mn);
        }
    }

    // 5. DisplayIngredientAcceptor.add(SlotDisplay): fast-path with resolveList + batch addAll + single onChange
    static void patchDia(ClassNode cn) {
        if (findField(cn, MARKER_DIA, "Z") == null) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER_DIA, "Z", null, Integer.valueOf(1)));
        }
        MethodNode mn = findMethod(cn, "add", "(L" + SLOT_DISP + ";)L" + DIA_OWNER + ";");
        // Locate first instruction right after Preconditions.checkNotNull + POP
        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && "checkNotNull".equals(m.name)
                    && n.getNext() != null
                    && n.getNext().getOpcode() == POP) {
                insertAfter = n.getNext();
                break;
            }
        }
        if (insertAfter == null) {
            throw new IllegalStateException("Could not find Preconditions.checkNotNull in DisplayIngredientAcceptor.add(SlotDisplay)");
        }

        // locals: 0=this, 1=slotDisplay, 2=im, 3=list
        LabelNode lFallback = new LabelNode();
        LabelNode lDoneFast = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new FieldInsnNode(GETFIELD, DIA_OWNER, "ingredientManager", "L" + MGR_INTERNAL + ";"));
        fast.add(new TypeInsnNode(INSTANCEOF, MGR_OWNER));
        fast.add(new JumpInsnNode(IFEQ, lFallback));

        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new FieldInsnNode(GETFIELD, DIA_OWNER, "ingredientManager", "L" + MGR_INTERNAL + ";"));
        fast.add(new TypeInsnNode(CHECKCAST, MGR_OWNER));
        fast.add(new VarInsnNode(ASTORE, 2));

        fast.add(new VarInsnNode(ALOAD, 2));
        fast.add(new VarInsnNode(ALOAD, 2));
        fast.add(new MethodInsnNode(INVOKEVIRTUAL, MGR_OWNER, "oalgo$getSlotDisplayInterpreterRegistry", "()L" + REG_OWNER + ";", false));
        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new FieldInsnNode(GETFIELD, DIA_OWNER, "contextMap", "L" + CTX_MAP + ";"));
        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new FieldInsnNode(GETFIELD, DIA_OWNER, "role", "L" + ROLE + ";"));
        fast.add(new VarInsnNode(ALOAD, 1));
        fast.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveList", RESOLVE_LIST_DESC, false));
        fast.add(new VarInsnNode(ASTORE, 3));

        fast.add(new VarInsnNode(ALOAD, 3));
        fast.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(IFNE, lDoneFast));

        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new FieldInsnNode(GETFIELD, DIA_OWNER, "ingredients", "L" + LIST + ";"));
        fast.add(new VarInsnNode(ALOAD, 3));
        fast.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "addAll", "(L" + COLLECTION + ";)Z", true));
        fast.add(new InsnNode(POP));
        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new FieldInsnNode(GETFIELD, DIA_OWNER, "onChange", "L" + RUNNABLE + ";"));
        fast.add(new MethodInsnNode(INVOKEINTERFACE, RUNNABLE, "run", "()V", true));

        fast.add(lDoneFast);
        fast.add(new FrameNode(F_NEW, 4, new Object[] { DIA_OWNER, SLOT_DISP, MGR_OWNER, LIST }, 0, new Object[] {}));
        fast.add(new VarInsnNode(ALOAD, 0));
        fast.add(new InsnNode(ARETURN));

        fast.add(lFallback);
        fast.add(new FrameNode(F_NEW, 2, new Object[] { DIA_OWNER, SLOT_DISP }, 0, new Object[] {}));

        mn.instructions.insert(insertAfter, fast);
        mn.localVariables = null;
    }

    // 6. VanillaPlugin.clearPlayerDependentCaches: append OalgoJeiSlotDisplayCache.clear()
    static void patchVanilla(ClassNode cn) {
        MethodNode mn = findMethod(cn, "clearPlayerDependentCaches", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in VanillaPlugin.clearPlayerDependentCaches");
        }
        mn.instructions.insertBefore(ret, new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "clear", "()V", false));
    }

    // 7. Synthesize OalgoJeiSlotDisplayCache
    static byte[] buildCacheClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = CACHE_OWNER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "CURRENT", "L" + CACHE_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "mgr", "L" + II_MGR + ";", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "reg", "L" + REG_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "activeTypes", II_TYPE_ARR, null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "itemSlotTypes", II_TYPE_ARR, null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "tagSlotTypes", II_TYPE_ARR, null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "itemStackSlotTypes", II_TYPE_ARR, null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "simpleItemSlotFast", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "simpleTagSlotFast", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "itemSlotCaches", CHM_ARR, null, null));
        cn.fields.add(new FieldNode(ACC_FINAL, "tagSlotCaches", CHM_ARR, null, null));

        // public static void clear()
        MethodNode mClear = new MethodNode(ACC_PUBLIC | ACC_STATIC, "clear", "()V", null, null);
        mClear.instructions.add(new InsnNode(ACONST_NULL));
        mClear.instructions.add(new FieldInsnNode(PUTSTATIC, CACHE_OWNER, "CURRENT", "L" + CACHE_OWNER + ";"));
        mClear.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mClear);

        // private static IIngredientType[] filterForStacksDisplay(IIngredientManager mgr, SlotDisplayInterpreterRegistry reg, IIngredientType[] active, SlotDisplay$Type dispType)
        // locals: 0=mgr, 1=reg, 2=active, 3=dispType, 4=out, 5=i, 6=t, 7=opt
        MethodNode mFilter = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                "filterForStacksDisplay",
                "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + SLOT_TYPE + ";)" + II_TYPE_ARR,
                null, null);
        {
            InsnList il = mFilter.instructions;
            LabelNode lNotUniv = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lAdd = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_OWNER, "oalgo$hasUniversalInterpreter", "(L" + SLOT_TYPE + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNotUniv));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            il.add(lNotUniv);
            il.add(new FrameNode(F_NEW, 4, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, SLOT_TYPE }, 0, new Object[] {}));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_2));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, SLOT_TYPE, ARRAY_LIST, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 6));

            // if (reg.oalgo$hasInterpreterForDisplay(dispType, t)) goto lAdd
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_OWNER, "oalgo$hasInterpreterForDisplay", "(L" + SLOT_TYPE + ";L" + II_TYPE + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lAdd));

            // Optional opt = mgr.getIngredientHelper(t).getDisplayContentsFactory();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, II_MGR, "getIngredientHelper", "(L" + II_TYPE + ";)L" + II_HELPER + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, II_HELPER, "getDisplayContentsFactory", "()L" + OPTIONAL + ";", true));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(INSTANCEOF, DCF_STACKS));
            il.add(new JumpInsnNode(IFEQ, lNext));

            il.add(lAdd);
            il.add(new FrameNode(F_NEW, 7, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, SLOT_TYPE, ARRAY_LIST, INTEGER, II_TYPE }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lNext);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, SLOT_TYPE, ARRAY_LIST, INTEGER }, 0, new Object[] {}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_NEW, 5, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, SLOT_TYPE, ARRAY_LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new TypeInsnNode(ANEWARRAY, II_TYPE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, II_TYPE_ARR));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mFilter);

        // private <init>(IIngredientManager mgr, SlotDisplayInterpreterRegistry reg)
        // locals: 0=this, 1=mgr, 2=reg, 3=actList/nRoles, 4=it/i, 5=t
        MethodNode mInit = new MethodNode(ACC_PRIVATE, "<init>", "(L" + II_MGR + ";L" + REG_OWNER + ";)V", null, null);
        {
            InsnList il = mInit.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lAddAct = new LabelNode();
            LabelNode lLoopDone = new LabelNode();
            LabelNode lItemFalse = new LabelNode();
            LabelNode lItemSet = new LabelNode();
            LabelNode lTagFalse = new LabelNode();
            LabelNode lTagSet = new LabelNode();
            LabelNode lRoleLoop = new LabelNode();
            LabelNode lRoleDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "mgr", "L" + II_MGR + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "reg", "L" + REG_OWNER + ";"));

            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, II_MGR, "getRegisteredIngredientTypes", "()L" + COLLECTION + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, COLLECTION, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 4));

            il.add(lLoop);
            il.add(new FrameNode(F_NEW, 5, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lLoopDone));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, II_TYPE));
            il.add(new VarInsnNode(ASTORE, 5));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_OWNER, "oalgo$hasInterpreterForType", "(L" + II_TYPE + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lAddAct));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, II_MGR, "getIngredientHelper", "(L" + II_TYPE + ";)L" + II_HELPER + ";", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, II_HELPER, "getDisplayContentsFactory", "()L" + OPTIONAL + ";", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lLoop));

            il.add(lAddAct);
            il.add(new FrameNode(F_NEW, 6, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST, ITERATOR, II_TYPE }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lLoopDone);
            il.add(new FrameNode(F_NEW, 4, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
            il.add(new TypeInsnNode(ANEWARRAY, II_TYPE));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, II_TYPE_ARR));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "activeTypes", II_TYPE_ARR));

            // itemSlotTypes
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "activeTypes", II_TYPE_ARR));
            il.add(new FieldInsnNode(GETSTATIC, SLOT_ITEM, "TYPE", "L" + SLOT_TYPE + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "filterForStacksDisplay",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + SLOT_TYPE + ";)" + II_TYPE_ARR, false));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "itemSlotTypes", II_TYPE_ARR));

            // tagSlotTypes
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "activeTypes", II_TYPE_ARR));
            il.add(new FieldInsnNode(GETSTATIC, SLOT_TAG, "TYPE", "L" + SLOT_TYPE + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "filterForStacksDisplay",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + SLOT_TYPE + ";)" + II_TYPE_ARR, false));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "tagSlotTypes", II_TYPE_ARR));

            // itemStackSlotTypes
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "activeTypes", II_TYPE_ARR));
            il.add(new FieldInsnNode(GETSTATIC, SLOT_STACK, "TYPE", "L" + SLOT_TYPE + ";"));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "filterForStacksDisplay",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + SLOT_TYPE + ";)" + II_TYPE_ARR, false));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "itemStackSlotTypes", II_TYPE_ARR));

            // simpleItemSlotFast = itemSlotTypes.length <= 1 && !reg.oalgo$hasUniversalInterpreter(ItemSlotDisplay.TYPE)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "itemSlotTypes", II_TYPE_ARR));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lItemFalse));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, SLOT_ITEM, "TYPE", "L" + SLOT_TYPE + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_OWNER, "oalgo$hasUniversalInterpreter", "(L" + SLOT_TYPE + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lItemFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lItemSet));
            il.add(lItemFalse);
            il.add(new FrameNode(F_NEW, 4, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST }, 1, new Object[] { CACHE_OWNER }));
            il.add(new InsnNode(ICONST_0));
            il.add(lItemSet);
            il.add(new FrameNode(F_NEW, 4, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST }, 2, new Object[] { CACHE_OWNER, INTEGER }));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "simpleItemSlotFast", "Z"));

            // simpleTagSlotFast = tagSlotTypes.length <= 1 && !reg.oalgo$hasUniversalInterpreter(TagSlotDisplay.TYPE)
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "tagSlotTypes", II_TYPE_ARR));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPGT, lTagFalse));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, SLOT_TAG, "TYPE", "L" + SLOT_TYPE + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, REG_OWNER, "oalgo$hasUniversalInterpreter", "(L" + SLOT_TYPE + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lTagFalse));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lTagSet));
            il.add(lTagFalse);
            il.add(new FrameNode(F_NEW, 4, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST }, 1, new Object[] { CACHE_OWNER }));
            il.add(new InsnNode(ICONST_0));
            il.add(lTagSet);
            il.add(new FrameNode(F_NEW, 4, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, ARRAY_LIST }, 2, new Object[] { CACHE_OWNER, INTEGER }));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "simpleTagSlotFast", "Z"));

            // Allocate itemSlotCaches and tagSlotCaches per RecipeIngredientRole
            il.add(new MethodInsnNode(INVOKESTATIC, ROLE, "values", "()" + ROLE_ARR, false));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new TypeInsnNode(ANEWARRAY, CHM));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "itemSlotCaches", CHM_ARR));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new TypeInsnNode(ANEWARRAY, CHM));
            il.add(new FieldInsnNode(PUTFIELD, CACHE_OWNER, "tagSlotCaches", CHM_ARR));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4));

            il.add(lRoleLoop);
            il.add(new FrameNode(F_NEW, 5, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lRoleDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "itemSlotCaches", CHM_ARR));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new TypeInsnNode(NEW, CHM));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 4096));
            il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            il.add(new InsnNode(AASTORE));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "tagSlotCaches", CHM_ARR));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new TypeInsnNode(NEW, CHM));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(SIPUSH, 1024));
            il.add(new MethodInsnNode(INVOKESPECIAL, CHM, "<init>", "(I)V", false));
            il.add(new InsnNode(AASTORE));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(GOTO, lRoleLoop));

            il.add(lRoleDone);
            il.add(new FrameNode(F_NEW, 5, new Object[] { CACHE_OWNER, II_MGR, REG_OWNER, INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mInit);

        // private static OalgoJeiSlotDisplayCache getOrCreate(IIngredientManager mgr, SlotDisplayInterpreterRegistry reg)
        MethodNode mGetOrCreate = new MethodNode(
                ACC_PRIVATE | ACC_STATIC, "getOrCreate",
                "(L" + II_MGR + ";L" + REG_OWNER + ";)L" + CACHE_OWNER + ";", null, null);
        {
            InsnList il = mGetOrCreate.instructions;
            LabelNode lCreate = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, CACHE_OWNER, "CURRENT", "L" + CACHE_OWNER + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lCreate));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "mgr", "L" + II_MGR + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lCreate));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "reg", "L" + REG_OWNER + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lCreate));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            il.add(lCreate);
            il.add(new FrameNode(F_NEW, 2, new Object[] { II_MGR, REG_OWNER }, 0, new Object[] {}));
            il.add(new TypeInsnNode(NEW, CACHE_OWNER));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, CACHE_OWNER, "<init>", "(L" + II_MGR + ";L" + REG_OWNER + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTSTATIC, CACHE_OWNER, "CURRENT", "L" + CACHE_OWNER + ";"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mGetOrCreate);

        // private static List resolveTypes(IIngredientManager mgr, SlotDisplayInterpreterRegistry reg, IIngredientType[] types, ContextMap ctx, RecipeIngredientRole role, SlotDisplay display)
        // locals: 0=mgr, 1=reg, 2=types, 3=ctx, 4=role, 5=display, 6=out, 7=i, 8=it
        MethodNode mResTypes = new MethodNode(
                ACC_PRIVATE | ACC_STATIC, "resolveTypes",
                "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";",
                null, null);
        {
            InsnList il = mResTypes.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lOuter = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lHaveOut = new LabelNode();
            LabelNode lOuterNext = new LabelNode();
            LabelNode lOuterDone = new LabelNode();
            LabelNode lHasOut = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IFNE, lNonEmpty));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP }, 0, new Object[] {}));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(lOuter);
            il.add(new FrameNode(F_NEW, 8, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP, ARRAY_LIST, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new JumpInsnNode(IF_ICMPGE, lOuterDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESTATIC, RESOLVER_OWNER, "resolve", RESOLVE6_DESC, false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, STREAM, "iterator", "()L" + ITERATOR + ";", true));
            il.add(new VarInsnNode(ASTORE, 8));

            il.add(lInner);
            il.add(new FrameNode(F_NEW, 9, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP, ARRAY_LIST, INTEGER, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lOuterNext));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNONNULL, lHaveOut));
            il.add(new TypeInsnNode(NEW, ARRAY_LIST));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_4));
            il.add(new MethodInsnNode(INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 6));

            il.add(lHaveOut);
            il.add(new FrameNode(F_NEW, 9, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP, ARRAY_LIST, INTEGER, ITERATOR }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lInner));

            il.add(lOuterNext);
            il.add(new FrameNode(F_NEW, 8, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP, ARRAY_LIST, INTEGER }, 0, new Object[] {}));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lOuter));

            il.add(lOuterDone);
            il.add(new FrameNode(F_NEW, 7, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP, ARRAY_LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNONNULL, lHasOut));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lHasOut);
            il.add(new FrameNode(F_NEW, 7, new Object[] { II_MGR, REG_OWNER, II_TYPE_ARR, CTX_MAP, ROLE, SLOT_DISP, ARRAY_LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "unmodifiableList", "(L" + LIST + ";)L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mResTypes);

        // public static List resolveList(IIngredientManager mgr, SlotDisplayInterpreterRegistry reg, ContextMap ctx, RecipeIngredientRole role, SlotDisplay display)
        // locals: 0=mgr, 1=reg, 2=ctx, 3=role, 4=display, 5=state, 6=key, 7=map, 8=res
        MethodNode mResList = new MethodNode(ACC_PUBLIC | ACC_STATIC, "resolveList", RESOLVE_LIST_DESC, null, null);
        {
            InsnList il = mResList.instructions;
            LabelNode lEmpty = new LabelNode();
            LabelNode lCheckItem = new LabelNode();
            LabelNode lItemUncached = new LabelNode();
            LabelNode lItemMiss = new LabelNode();
            LabelNode lItemRet = new LabelNode();
            LabelNode lCheckTag = new LabelNode();
            LabelNode lTagUncached = new LabelNode();
            LabelNode lTagMiss = new LabelNode();
            LabelNode lTagRet = new LabelNode();
            LabelNode lCheckStack = new LabelNode();
            LabelNode lDefault = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lEmpty));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETSTATIC, SLOT_EMPTY, "INSTANCE", "L" + SLOT_EMPTY + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lCheckItem));

            il.add(lEmpty);
            il.add(new FrameNode(F_NEW, 5, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP }, 0, new Object[] {}));
            il.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptyList", "()L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lCheckItem);
            il.add(new FrameNode(F_NEW, 5, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "getOrCreate",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";)L" + CACHE_OWNER + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));

            // ItemSlotDisplay
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(INSTANCEOF, SLOT_ITEM));
            il.add(new JumpInsnNode(IFEQ, lCheckTag));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "simpleItemSlotFast", "Z"));
            il.add(new JumpInsnNode(IFEQ, lItemUncached));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lItemUncached));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(CHECKCAST, SLOT_ITEM));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SLOT_ITEM, "item", "()L" + HOLDER + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lItemUncached));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "itemSlotCaches", CHM_ARR));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ROLE, "ordinal", "()I", false));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, LIST));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lItemMiss));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ARETURN));

            il.add(lItemMiss);
            il.add(new FrameNode(F_NEW, 8, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER, HOLDER, CHM }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "itemSlotTypes", II_TYPE_ARR));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveTypes",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
            il.add(new LdcInsnNode(Integer.valueOf(131072)));
            il.add(new JumpInsnNode(IF_ICMPGE, lItemRet));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            il.add(lItemRet);
            il.add(new FrameNode(F_NEW, 9, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER, HOLDER, CHM, LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ARETURN));

            il.add(lItemUncached);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "itemSlotTypes", II_TYPE_ARR));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveTypes",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));

            // TagSlotDisplay
            il.add(lCheckTag);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(INSTANCEOF, SLOT_TAG));
            il.add(new JumpInsnNode(IFEQ, lCheckStack));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "simpleTagSlotFast", "Z"));
            il.add(new JumpInsnNode(IFEQ, lTagUncached));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lTagUncached));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(CHECKCAST, SLOT_TAG));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SLOT_TAG, "tag", "()L" + HOLDER_SET + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lTagUncached));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, HOLDER_SET, "unwrapKey", "()L" + OPTIONAL + ";", true));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lTagUncached));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "tagSlotCaches", CHM_ARR));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ROLE, "ordinal", "()I", false));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ASTORE, 7));

            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, LIST));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new JumpInsnNode(IFNULL, lTagMiss));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ARETURN));

            il.add(lTagMiss);
            il.add(new FrameNode(F_NEW, 8, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER, "java/lang/Object", CHM }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "tagSlotTypes", II_TYPE_ARR));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveTypes",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "size", "()I", false));
            il.add(new LdcInsnNode(Integer.valueOf(32768)));
            il.add(new JumpInsnNode(IF_ICMPGE, lTagRet));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(POP));

            il.add(lTagRet);
            il.add(new FrameNode(F_NEW, 9, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER, "java/lang/Object", CHM, LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new InsnNode(ARETURN));

            il.add(lTagUncached);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "tagSlotTypes", II_TYPE_ARR));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveTypes",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));

            // ItemStackSlotDisplay
            il.add(lCheckStack);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(INSTANCEOF, SLOT_STACK));
            il.add(new JumpInsnNode(IFEQ, lDefault));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "itemStackSlotTypes", II_TYPE_ARR));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveTypes",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));

            // Default: activeTypes
            il.add(lDefault);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, CACHE_OWNER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETFIELD, CACHE_OWNER, "activeTypes", II_TYPE_ARR));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveTypes",
                    "(L" + II_MGR + ";L" + REG_OWNER + ";" + II_TYPE_ARR + "L" + CTX_MAP + ";L" + ROLE + ";L" + SLOT_DISP + ";)L" + LIST + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mResList);

        // public static Stream resolveStream(...)
        MethodNode mResStream = new MethodNode(ACC_PUBLIC | ACC_STATIC, "resolveStream", RESOLVE5_DESC, null, null);
        {
            InsnList il = mResStream.instructions;
            LabelNode lNonEmpty = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESTATIC, CACHE_OWNER, "resolveList", RESOLVE_LIST_DESC, false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lNonEmpty));
            il.add(new MethodInsnNode(INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
            il.add(new InsnNode(ARETURN));
            il.add(lNonEmpty);
            il.add(new FrameNode(F_NEW, 6, new Object[] { II_MGR, REG_OWNER, CTX_MAP, ROLE, SLOT_DISP, LIST }, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "stream", "()L" + STREAM + ";", true));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mResStream);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(out);
        return out;
    }

    static void verifyClassBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + vcn.name);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            String key = mn.name + mn.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + vcn.name);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    javac = find_java_tool("javac")
    src = work_dir / "JeiStartupPerfAndDimPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    cmd = [javac, "--release", "21", "-cp", asm_cp, str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(f"[ERROR] javac failed:\n{res.stdout}\n{res.stderr}\n")
        sys.exit(2)
    return work_dir


def resolve_jar(path_arg: str) -> pathlib.Path:
    p = pathlib.Path(path_arg)
    if p.is_dir():
        cand = p / "JEI-Suite-26.4.jar"
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"JEI-Suite-26.4.jar not found in {p}")
    if not p.is_file():
        raise FileNotFoundError(f"JAR not found: {p}")
    return p


def rewrite_jar(jar_path: pathlib.Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: dict[str, tuple[bytes, int]] = {}
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in updates:
                entries[name] = (updates[name], zipfile.ZIP_DEFLATED)
                continue
            data = zin.read(name)
            compress = (
                zipfile.ZIP_STORED
                if (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                or info.compress_type == zipfile.ZIP_STORED
                else zipfile.ZIP_DEFLATED
            )
            entries[name] = (data, compress)
        for name, data in updates.items():
            if name not in entries:
                entries[name] = (data, zipfile.ZIP_DEFLATED)

    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                data, compress = entries[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = compress
                zi.external_attr = 0o100644 << 16
                if compress == zipfile.ZIP_DEFLATED:
                    zout.writestr(zi, data, compress_type=compress, compresslevel=DEFLATE_LEVEL)
                else:
                    zout.writestr(zi, data, compress_type=compress)
        with zipfile.ZipFile(tmp_path, "r") as zcheck:
            bad = zcheck.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied")
    group.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    args = ap.parse_args()

    mode = "check" if args.check else "apply"
    jar_path = resolve_jar(args.check or args.apply)
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="jei_startup_perf_dim_") as td:
        work = pathlib.Path(td)
        compile_java_patcher(work, asm_cp)

        extracted: dict[str, pathlib.Path] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for cls in TARGET_CLASSES:
                if cls not in names:
                    sys.stderr.write(f"[ERROR] Missing {cls} in {jar_path}\n")
                    return 2
                out_p = work / cls.replace("/", "_")
                out_p.write_bytes(zf.read(cls))
                extracted[cls] = out_p
            cache_p = work / CACHE_CLS.replace("/", "_")
            if CACHE_CLS in names:
                cache_p.write_bytes(zf.read(CACHE_CLS))
            extracted[CACHE_CLS] = cache_p

        java = find_java_tool("java")
        cp = f"{work}{os.pathsep}{asm_cp}"
        cmd = [
            java, "-cp", cp, "JeiStartupPerfAndDimPatcher", mode,
            str(extracted[ASYNC_START_CLS]),
            str(extracted[REG_CLS]),
            str(extracted[RESOLVER_CLS]),
            str(extracted[MGR_CLS]),
            str(extracted[DIA_CLS]),
            str(extracted[VANILLA_CLS]),
            str(extracted[CACHE_CLS]),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stderr:
            sys.stderr.write(res.stderr)
        if mode == "check":
            return res.returncode
        if res.returncode != 0:
            return res.returncode

        before_sha = sha256_file(jar_path)
        updates: dict[str, bytes] = {}
        changed = False
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for cls, p in extracted.items():
                new_bytes = p.read_bytes()
                old_bytes = zf.read(cls) if cls in names else None
                if old_bytes != new_bytes:
                    changed = True
                updates[cls] = new_bytes

        if not changed:
            print(f"[OK] {jar_path.name} already patched (sha256={before_sha[:12]})")
            return 0

        rewrite_jar(jar_path, updates)
        after_sha = sha256_file(jar_path)
        print(f"[PATCHED] {jar_path.name} (sha256={before_sha[:12]} -> {after_sha[:12]})")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
