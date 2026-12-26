#!/usr/bin/env python3
"""Wave-6 deterministic, idempotent OW2 ASM 9.x startup-performance optimizer for
JEI-Suite-26.4.jar (MC 26.4).

Root causes targeted (profiled from JEI startup logs, 31.10s cold / 20.49s warm):

1. JEED Render-thread stall across non-recipe JEI phases (~3.7s cold / ~0.77s warm):
   - `OalgoJeiAsyncStart.invokePlugin` unconditionally marshaled `jeed:jei_plugin` onto the
     Render thread via `Minecraft.getInstance().submit(...).join()` for EVERY JEI phase,
     including ~12 default no-op phases (`Configuring JEI`, `Registering item subtypes`,
     `Registering fluid subtypes`, etc.).
   - Bytecode audit confirms only `registerRecipes` (`EffectInfoRecipe.wrapDescriptionLines`)
     touches `Minecraft.font.getSplitter()`.
   - Adds a re-entrant `ThreadLocal<ArrayDeque<String>>` phase stack (`oalgo$pushPhase` /
     `oalgo$popPhase`) in `PluginCaller.callOnPlugins` (zero new locals, zero frame edits,
     balanced on both normal exit and `Throwable` unwind) and only force-marshals `jeed` to
     the Render thread when the active phase is `"Registering recipes"` (or stack is empty,
     fail-safe for direct callers outside `PluginCaller`). Keeps the `IllegalStateException`
     main-thread retry fallback intact.

2. JER `EnchantmentRegistry` O(items * enchants) scan + `EnchantmentWrapper` monitor lock
   (`jeresources:minecraft` recipes: 1.123s cold / 0.824s warm -> O(1) per item):
   - MC 26.4 `Enchantment` is a `final record` whose `isSupportedItem(ItemStack)` checks
     `stack.is(this.definition.supportedItems)`.
   - Previously `EnchantmentRegistry.oalgo$computeEnchantments` scanned all ~200 enchantments
     for every unique `Item` (~50k items -> ~10M `HolderSet.contains` checks), `removeAll`
     re-scanned `Registries.ENCHANTMENT` once per excluded substring, and
     `EnchantmentWrapper.create` acquired `synchronized (oalgo$LIST_CACHE)` per stack.
   - Adds atomically-published immutable inverted `IdentityHashMap<Item, Set/List>` indexes
     built once in O(sum of supportedItems sizes) (~<1 ms), single-pass `removeAll`, and a
     lock-free `oalgo$getEnchantmentList(ItemStack)` fast path used by `EnchantmentWrapper`.
   - Preserves `oalgo$itemCache`, `oalgo$computeEnchantments`, and `oalgo$LIST_CACHE` so prior
     patchers remain `--check` exit 0.

3. `ItemStackListFactory` duplicate allocations & tab-equality hashing
   (`jei:minecraft` ingredients: 3.133s cold / 1.316s warm):
   - `addItemsFromRegistries` allocated `new ItemStack(block)` for every block even when
     `block.asItem()` had already been added from `Registries.ITEM`, plus stream overhead.
   - `lambda$create$2` called `displayItems.equals(searchItems)` (custom component hashing
     on every tab, and always appending all search items again whenever even one entry
     differs). `CreativeModeTab.ItemDisplayBuilder.accept` inserts the exact same
     `ItemStack` instance into both collections.
   - Uses an `IdentityHashMap<Item, Boolean>` in `addItemsFromRegistries` (zero stream
     overhead, skips blocks whose item was already added) and an identity-based
     `oalgo$addTabStacksDedup` helper in `lambda$create$2` (exact same `ItemStack` objects
     in first-seen order).

4. `ItemStackSubtypeInterpreter.getSubtypeData` unnecessary lambda & `forget()` calls:
   - Short-circuits when `stack.getComponentsPatch().isEmpty()` (returns `null`) or when
     `this.ignoredComponents.isEmpty()` (returns `patch`), avoiding capturing lambda
     allocations and `DataComponentPatch.forget(...)` work on unpatched stacks.

All bytecode edits use OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS,
explicit Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.
Reuses jar_tools.rewrite_jar_atomic (preserving entry order, dates, attributes, and
ZIP_STORED nested Jar-in-Jar entries).

Usage:
  py -B port/tools/patch_w6_jei_core_26_4.py --check <jar>
  py -B port/tools/patch_w6_jei_core_26_4.py --apply <jar>
Exit codes:
  0: already up to date (--check) or applied cleanly (--apply)
  1: pending changes (--check)
  2: error / precondition failure / missing target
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

from jar_tools import find_asm_jars, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "JEI-Suite-26.4.jar"

TARGET_CLASSES = [
    "mezz/jei/library/startup/OalgoJeiAsyncStart.class",
    "mezz/jei/library/load/PluginCaller.class",
    "jeresources/registry/EnchantmentRegistry.class",
    "jeresources/jei/enchantment/EnchantmentWrapper.class",
    "mezz/jei/library/plugins/vanilla/ingredients/ItemStackListFactory.class",
    "mezz/jei/library/plugins/vanilla/ingredients/subtypes/ItemStackSubtypeInterpreter.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class W6JeiCorePatcher {
    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";
    static final String BOOL = "java/lang/Boolean";
    static final String TL = "java/lang/ThreadLocal";
    static final String DEQUE = "java/util/ArrayDeque";
    static final String IHM = "java/util/IdentityHashMap";
    static final String LHS = "java/util/LinkedHashSet";
    static final String LIST = "java/util/List";
    static final String SET = "java/util/Set";
    static final String MAP = "java/util/Map";
    static final String MAP_ENTRY = "java/util/Map$Entry";
    static final String COLL = "java/util/Collection";
    static final String COLLS = "java/util/Collections";
    static final String ITER = "java/util/Iterator";
    static final String THROWABLE = "java/lang/Throwable";
    static final String MATH = "java/lang/Math";

    static final String OAS = "mezz/jei/library/startup/OalgoJeiAsyncStart";
    static final String PC = "mezz/jei/library/load/PluginCaller";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String I_MOD_PLUGIN = "mezz/jei/api/IModPlugin";
    static final String CONSUMER = "java/util/function/Consumer";

    static final String JER_REG = "jeresources/registry/EnchantmentRegistry";
    static final String JER_ENTRY = "jeresources/entry/EnchantmentEntry";
    static final String JER_WRAP = "jeresources/jei/enchantment/EnchantmentWrapper";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    static final String ENCH = "net/minecraft/world/item/enchantment/Enchantment";
    static final String COMP = "net/minecraft/network/chat/Component";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    static final String REG_LOOKUP = "net/minecraft/core/HolderLookup$RegistryLookup";
    static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    static final String FFS = "net/minecraft/world/flag/FeatureFlagSet";
    static final String STREAM = "java/util/stream/Stream";
    static final String REG_UTIL = "mezz/jei/common/util/RegistryUtil";

    static final String ISLF = "mezz/jei/library/plugins/vanilla/ingredients/ItemStackListFactory";
    static final String ISSI = "mezz/jei/library/plugins/vanilla/ingredients/subtypes/ItemStackSubtypeInterpreter";
    static final String DCP = "net/minecraft/core/component/DataComponentPatch";
    static final String DCM = "net/minecraft/core/component/DataComponentMap";
    static final String UID_CTX = "mezz/jei/api/ingredients/subtypes/UidContext";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("usage: W6JeiCorePatcher <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        if (!checkOnly && !"apply".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] classes = new String[]{
            OAS + ".class",
            PC + ".class",
            JER_REG + ".class",
            JER_WRAP + ".class",
            ISLF + ".class",
            ISSI + ".class"
        };

        int already = 0;
        int changed = 0;
        for (String rel : classes) {
            Path src = inDir.resolve(rel);
            if (!Files.isRegularFile(src)) {
                System.err.println("MISSING_CLASS: " + rel);
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(src)).accept(cn, ClassReader.EXPAND_FRAMES);

            boolean did = switch (cn.name) {
                case OAS -> patchOalgoJeiAsyncStart(cn);
                case PC -> patchPluginCaller(cn);
                case JER_REG -> patchJerEnchantmentRegistry(cn);
                case JER_WRAP -> patchJerEnchantmentWrapper(cn);
                case ISLF -> patchItemStackListFactory(cn);
                case ISSI -> patchItemStackSubtypeInterpreter(cn);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            };
            if (!did) {
                already++;
                continue;
            }
            changed++;
            if (!checkOnly) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                byte[] out = cw.toByteArray();
                verifyBytes(out);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
            }
        }
        System.out.println("MODE=" + args[0] + " ALREADY=" + already + " CHANGED=" + changed);
        if (checkOnly && changed > 0) {
            System.exit(1);
        }
    }

    static void verifyBytes(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e
                );
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return mn;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return fn;
        }
        return null;
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static void resetMethod(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode afterMeta(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static void insertBeforeAllReturns(MethodNode mn, InsnList code) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) rets.add(n);
        }
        if (rets.isEmpty()) throw new IllegalStateException("No RETURN in " + mn.name);
        for (AbstractInsnNode r : rets) {
            InsnList copy = cloneBasic(code);
            mn.instructions.insertBefore(r, copy);
        }
    }

    static InsnList cloneBasic(InsnList src) {
        InsnList dst = new InsnList();
        Map<LabelNode, LabelNode> labels = new IdentityHashMap<>();
        for (AbstractInsnNode n = src.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) labels.put(ln, new LabelNode());
        }
        for (AbstractInsnNode n = src.getFirst(); n != null; n = n.getNext()) {
            dst.add(n.clone(labels));
        }
        return dst;
    }

    // -------------------------------------------------------------------------
    // 1. OalgoJeiAsyncStart: phase-aware JEED main-thread marshaling
    // -------------------------------------------------------------------------
    static boolean patchOalgoJeiAsyncStart(ClassNode cn) {
        boolean hasField = findField(cn, "oalgo$PHASE_STACK") != null;
        boolean hasPush = findMethod(cn, "oalgo$pushPhase", "(L" + STR + ";)V") != null;
        boolean hasPop = findMethod(cn, "oalgo$popPhase", "()V") != null;
        boolean hasNeed = findMethod(cn, "oalgo$needsJeedMainThread", "()Z") != null;
        MethodNode inv = requireMethod(cn, "invokePlugin", "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V");

        boolean guarded = false;
        for (AbstractInsnNode n = inv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && OAS.equals(mi.owner) && "oalgo$needsJeedMainThread".equals(mi.name)) {
                guarded = true;
                break;
            }
        }
        if (hasField && hasPush && hasPop && hasNeed && guarded) {
            return false;
        }
        if (hasField || hasPush || hasPop || hasNeed || guarded) {
            throw new IllegalStateException("Partially patched OalgoJeiAsyncStart");
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$PHASE_STACK", "L" + TL + ";", null, null
        ));

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        InsnList initTl = new InsnList();
        initTl.add(new TypeInsnNode(Opcodes.NEW, TL));
        initTl.add(new InsnNode(Opcodes.DUP));
        initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TL, "<init>", "()V", false));
        initTl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OAS, "oalgo$PHASE_STACK", "L" + TL + ";"));
        insertBeforeAllReturns(clinit, initTl);

        // public static void oalgo$pushPhase(String title)
        MethodNode push = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$pushPhase", "(L" + STR + ";)V", null, null);
        {
            InsnList il = push.instructions;
            LabelNode lHaveDeque = new LabelNode();
            LabelNode lHaveTitle = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "oalgo$PHASE_STACK", "L" + TL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, DEQUE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveDeque));
            il.add(new TypeInsnNode(Opcodes.NEW, DEQUE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DEQUE, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "oalgo$PHASE_STACK", "L" + TL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "set", "(L" + OBJ + ";)V", false));
            il.add(lHaveDeque);
            il.add(fnew(new Object[]{STR, DEQUE}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveTitle));
            il.add(new LdcInsnNode(""));
            LabelNode lAdd = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.GOTO, lAdd));
            il.add(lHaveTitle);
            il.add(fnew(new Object[]{STR, DEQUE}, new Object[]{DEQUE}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(lAdd);
            il.add(fnew(new Object[]{STR, DEQUE}, new Object[]{DEQUE, STR}));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEQUE, "addLast", "(L" + OBJ + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(push);

        // public static void oalgo$popPhase()
        MethodNode pop = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$popPhase", "()V", null, null);
        {
            InsnList il = pop.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "oalgo$PHASE_STACK", "L" + TL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, DEQUE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEQUE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEQUE, "pollLast", "()L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lRet);
            il.add(fnew(new Object[]{DEQUE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(pop);

        // private static boolean oalgo$needsJeedMainThread()
        // Only "Registering recipes" touches Font.getSplitter() in JEED (EffectInfoRecipe.wrapDescriptionLines).
        // Unknown / empty phase stack fails safe to true (Render thread).
        MethodNode need = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$needsJeedMainThread", "()Z", null, null);
        {
            InsnList il = need.instructions;
            LabelNode lTrue = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OAS, "oalgo$PHASE_STACK", "L" + TL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "get", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, DEQUE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEQUE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            il.add(new LdcInsnNode("Registering recipes"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEQUE, "peekLast", "()L" + OBJ + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lTrue);
            il.add(fnew(new Object[]{DEQUE}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(need);

        // Guard the unconditional `if ("jeed".equals(uid.getNamespace()))` branch in invokePlugin
        JumpInsnNode jeedIfeq = null;
        for (AbstractInsnNode n = inv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "jeed".equals(ldc.cst)) {
                AbstractInsnNode a1 = nextReal(ldc.getNext());
                AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext());
                AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext());
                AbstractInsnNode a4 = a3 == null ? null : nextReal(a3.getNext());
                if (a1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2
                        && a2 instanceof MethodInsnNode m2 && IDENT.equals(m2.owner) && "getNamespace".equals(m2.name)
                        && a3 instanceof MethodInsnNode m3 && STR.equals(m3.owner) && "equals".equals(m3.name)
                        && a4 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    jeedIfeq = ji;
                    break;
                }
            }
        }
        if (jeedIfeq == null) {
            throw new IllegalStateException("Could not locate jeed namespace check in OalgoJeiAsyncStart.invokePlugin");
        }
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$needsJeedMainThread", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, jeedIfeq.label));
        inv.instructions.insert(jeedIfeq, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. PluginCaller: push/pop phase title around the try/finally plugin loop
    //    (zero new locals, zero frame edits, keeps invokePlugin/isAborted intact)
    // -------------------------------------------------------------------------
    static boolean patchPluginCaller(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "callOnPlugins", "(L" + STR + ";L" + LIST + ";L" + CONSUMER + ";)V");
        int pushes = 0, pops = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && OAS.equals(mi.owner)) {
                if ("oalgo$pushPhase".equals(mi.name)) pushes++;
                if ("oalgo$popPhase".equals(mi.name)) pops++;
            }
        }
        if (pushes == 1 && pops == 2) return false;
        if (pushes != 0 || pops != 0) {
            throw new IllegalStateException("Partially patched PluginCaller: pushes=" + pushes + " pops=" + pops);
        }

        TryCatchBlockNode finallyTcb = null;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (tcb.type != null && !"java/lang/Throwable".equals(tcb.type)) continue;
            // Distinguish the outer try-with-resources catch (calls PluginCallerTimer.close)
            // from the inner addSuppressed catch block.
            AbstractInsnNode h0 = afterMeta(tcb.handler);
            boolean isAddSuppressed = false;
            boolean callsTimerClose = false;
            int scan = 0;
            for (AbstractInsnNode cur = h0; cur != null && scan < 10; cur = cur.getNext(), scan++) {
                if (cur instanceof MethodInsnNode mi) {
                    if ("addSuppressed".equals(mi.name)) isAddSuppressed = true;
                    if ("mezz/jei/library/load/PluginCallerTimer".equals(mi.owner) && "close".equals(mi.name)) {
                        callsTimerClose = true;
                        break;
                    }
                }
            }
            if (callsTimerClose && !isAddSuppressed) {
                if (finallyTcb != null) {
                    throw new IllegalStateException("Multiple try-with-resources TryCatchBlocks in PluginCaller.callOnPlugins");
                }
                finallyTcb = tcb;
            }
        }
        if (finallyTcb == null) {
            throw new IllegalStateException("Missing try/finally TryCatchBlock in PluginCaller.callOnPlugins");
        }

        // Push phase strictly BEFORE tcb.start so any throw inside try hits tcb.handler (which pops)
        InsnList pushCode = new InsnList();
        pushCode.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pushCode.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$pushPhase", "(L" + STR + ";)V", false));
        mn.instructions.insertBefore(finallyTcb.start, pushCode);

        // Pop phase right after metadata (LABEL/LINE/FRAME) at tcb.end (normal exit)
        AbstractInsnNode endAnchor = afterMeta(finallyTcb.end);
        if (endAnchor == null) throw new IllegalStateException("Unexpected end of PluginCaller.callOnPlugins");
        mn.instructions.insertBefore(endAnchor, new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$popPhase", "()V", false));

        // Pop phase right after metadata (LABEL/LINE/FRAME) at tcb.handler (Throwable on stack untouched)
        AbstractInsnNode handlerAnchor = afterMeta(finallyTcb.handler);
        if (handlerAnchor == null) throw new IllegalStateException("Unexpected handler in PluginCaller.callOnPlugins");
        mn.instructions.insertBefore(handlerAnchor, new MethodInsnNode(Opcodes.INVOKESTATIC, OAS, "oalgo$popPhase", "()V", false));
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. JER EnchantmentRegistry: O(1) inverted Item->EnchantmentEntry index
    //    + single-pass removeAll (keeps oalgo$itemCache & oalgo$computeEnchantments)
    // -------------------------------------------------------------------------
    static boolean patchJerEnchantmentRegistry(ClassNode cn) {
        boolean hasSetIdx = findField(cn, "oalgo$itemIndex") != null;
        boolean hasListIdx = findField(cn, "oalgo$itemListIndex") != null;
        boolean hasBuild = findMethod(cn, "oalgo$buildIndex", "()V") != null;
        boolean hasListGet = findMethod(cn, "oalgo$getEnchantmentList", "(L" + ITEM_STACK + ";)L" + LIST + ";") != null;
        MethodNode removeAllCheck = requireMethod(cn, "removeAll", "([L" + STR + ";)V");
        int removeAllToLower = 0;
        for (AbstractInsnNode n = removeAllCheck.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && STR.equals(mi.owner) && "toLowerCase".equals(mi.name)) {
                removeAllToLower++;
            }
        }
        boolean removeAllUpToDate = removeAllToLower >= 2 && (removeAllCheck.access & Opcodes.ACC_SYNCHRONIZED) != 0;
        if (hasSetIdx && hasListIdx && hasBuild && hasListGet && removeAllUpToDate) return false;
        boolean upgradeRemoveAllOnly = hasSetIdx && hasListIdx && hasBuild && hasListGet && !removeAllUpToDate;
        if (!upgradeRemoveAllOnly && (hasSetIdx || hasListIdx || hasBuild || hasListGet)) {
            throw new IllegalStateException("Partially patched JER EnchantmentRegistry");
        }
        // Preconditions: preserve v21_dh_jei_server_perf contract
        if (findField(cn, "oalgo$itemCache") == null) {
            throw new IllegalStateException("Missing oalgo$itemCache in JER EnchantmentRegistry");
        }
        if (findField(cn, "enchantments") == null) {
            throw new IllegalStateException("Missing enchantments field in JER EnchantmentRegistry");
        }
        requireMethod(cn, "getEnchants", "()L" + SET + ";");
        requireMethod(cn, "excludeFormRegistry", "(L" + HOLDER + ";)V");
        MethodNode getEnch = requireMethod(cn, "getEnchantments", "(L" + ITEM_STACK + ";)L" + SET + ";");
        MethodNode removeAll = requireMethod(cn, "removeAll", "([L" + STR + ";)V");

        if (!upgradeRemoveAllOnly) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE, "oalgo$itemIndex", "L" + IHM + ";", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE, "oalgo$itemListIndex", "L" + IHM + ";", null, null));

            // private synchronized void oalgo$buildIndex()
        // locals: 0=this, 1=temp(IHM<Item,LHS>), 2=it, 3=entry, 4=hs, 5=hit, 6=h, 7=item, 8=set, 9=setMap, 10=listMap, 11=entryIt, 12=me
        MethodNode build = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNCHRONIZED, "oalgo$buildIndex", "()V", null, null);
        {
            InsnList il = build.instructions;
            LabelNode lNeed = new LabelNode();
            LabelNode lOuter = new LabelNode();
            LabelNode lOuterDone = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lHaveSet = new LabelNode();
            LabelNode lPublish = new LabelNode();
            LabelNode lPublishDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "oalgo$itemIndex", "L" + IHM + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNeed));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lNeed);
            il.add(fnew(new Object[]{JER_REG}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "enchantments", "L" + SET + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(lOuter);
            il.add(fnew(new Object[]{JER_REG, IHM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOuterDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, JER_ENTRY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JER_ENTRY, "getSupportedItems", "()L" + HOLDER_SET + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lInner);
            il.add(fnew(new Object[]{JER_REG, IHM, ITER, JER_ENTRY, HOLDER_SET, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lInner));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "isBound", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lInner));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lInner));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LHS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveSet));
            il.add(new TypeInsnNode(Opcodes.NEW, LHS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, LHS, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lHaveSet);
            il.add(fnew(new Object[]{JER_REG, IHM, ITER, JER_ENTRY, HOLDER_SET, ITER, HOLDER, OBJ, LHS}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LHS, "add", "(L" + OBJ + ";)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

            il.add(lOuterDone);
            il.add(fnew(new Object[]{JER_REG, IHM, ITER}, new Object[]{}));
            // Build immutable-value IdentityHashMaps sized cleanly
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "size", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MATH, "max", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "entrySet", "()L" + SET + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            il.add(lPublish);
            il.add(fnew(new Object[]{
                JER_REG, IHM, ITER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, IHM, IHM, ITER
            }, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lPublishDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP_ENTRY));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getKey", "()L" + OBJ + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getValue", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LHS));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SET, "copyOf", "(L" + COLL + ";)L" + SET + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "copyOf", "(L" + COLL + ";)L" + LIST + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lPublish));

            il.add(lPublishDone);
            il.add(fnew(new Object[]{
                JER_REG, IHM, ITER, Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, IHM, IHM, ITER
            }, new Object[]{}));
            // Publish listIndex before itemIndex (both volatile)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, JER_REG, "oalgo$itemListIndex", "L" + IHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, JER_REG, "oalgo$itemIndex", "L" + IHM + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(build);

        // Rewrite getEnchantments(ItemStack) -> O(1) volatile IdentityHashMap lookup
        resetMethod(getEnch);
        {
            InsnList il = getEnch.instructions;
            LabelNode lNonNull = new LabelNode();
            LabelNode lBuilt = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "emptySet", "()L" + SET + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNonNull);
            il.add(fnew(new Object[]{JER_REG, ITEM_STACK}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "oalgo$itemIndex", "L" + IHM + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lBuilt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JER_REG, "oalgo$buildIndex", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "oalgo$itemIndex", "L" + IHM + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lBuilt);
            il.add(fnew(new Object[]{JER_REG, ITEM_STACK, IHM}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SET));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(fnew(new Object[]{JER_REG, ITEM_STACK, IHM, SET}, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "emptySet", "()L" + SET + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // public List oalgo$getEnchantmentList(ItemStack stack)
        MethodNode getList = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$getEnchantmentList", "(L" + ITEM_STACK + ";)L" + LIST + ";", null, null);
        {
            InsnList il = getList.instructions;
            LabelNode lNonNull = new LabelNode();
            LabelNode lBuilt = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "emptyList", "()L" + LIST + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNonNull);
            il.add(fnew(new Object[]{JER_REG, ITEM_STACK}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "oalgo$itemListIndex", "L" + IHM + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lBuilt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JER_REG, "oalgo$buildIndex", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "oalgo$itemListIndex", "L" + IHM + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(lBuilt);
            il.add(fnew(new Object[]{JER_REG, ITEM_STACK, IHM}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "get", "(L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lEmpty);
            il.add(fnew(new Object[]{JER_REG, ITEM_STACK, IHM, LIST}, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COLLS, "emptyList", "()L" + LIST + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(getList);

        }

        // Rewrite removeAll(String[]) — single getEnchants() scan, clears & invalidates index cleanly,
        // lowercases BOTH desc and excluded[i] to match baseline excludeFormRegistry(String) bci 49-56.
        removeAll.access |= Opcodes.ACC_SYNCHRONIZED;
        resetMethod(removeAll);
        {
            // locals: 0=this, 1=excluded, 2=filtered, 3=n, 4=i, 5=it, 6=holder, 7=desc, 8=j
            InsnList il = removeAll.instructions;
            LabelNode lHaveArr = new LabelNode();
            LabelNode lCopyLoop = new LabelNode();
            LabelNode lCopyNext = new LabelNode();
            LabelNode lCopyDone = new LabelNode();
            LabelNode lOuter = new LabelNode();
            LabelNode lInner = new LabelNode();
            LabelNode lInnerNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, JER_REG, "oalgo$itemCache", "L" + MAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "clear", "()V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, JER_REG, "oalgo$itemIndex", "L" + IHM + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, JER_REG, "oalgo$itemListIndex", "L" + IHM + ";"));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHaveArr));
            il.add(lDone);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lHaveArr);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";"}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, STR));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            il.add(lCopyLoop);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCopyDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCopyNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "toLowerCase", "()L" + STR + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new IincInsnNode(3, 1));
            il.add(lCopyNext);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCopyLoop));

            il.add(lCopyDone);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            LabelNode lHaveAny = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHaveAny));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lHaveAny);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JER_REG, "getEnchants", "()L" + SET + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lOuter);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            LabelNode lEnd = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENCH));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH, "description", "()L" + COMP + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COMP, "getString", "()L" + STR + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "toLowerCase", "()L" + STR + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));

            il.add(lInner);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER, ITER, HOLDER, STR, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuter));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "contains", "(Ljava/lang/CharSequence;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lInnerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JER_REG, "excludeFormRegistry", "(L" + HOLDER + ";)V", false));
            il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
            il.add(lInnerNext);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER, ITER, HOLDER, STR, Opcodes.INTEGER}, new Object[]{}));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

            il.add(lEnd);
            il.add(fnew(new Object[]{JER_REG, "[L" + STR + ";", "[L" + STR + ";", Opcodes.INTEGER, Opcodes.INTEGER, ITER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. JER EnchantmentWrapper.create: lock-free direct list lookup
    //    (keeps oalgo$LIST_CACHE field intact for v21_jei_speed_memory --check)
    // -------------------------------------------------------------------------
    static boolean patchJerEnchantmentWrapper(ClassNode cn) {
        MethodNode m = requireMethod(cn, "create", "(L" + ITEM_STACK + ";)L" + JER_WRAP + ";");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && JER_REG.equals(mi.owner) && "oalgo$getEnchantmentList".equals(mi.name)) {
                return false;
            }
        }
        if (findField(cn, "oalgo$LIST_CACHE") == null) {
            throw new IllegalStateException("Expected oalgo$LIST_CACHE field on EnchantmentWrapper");
        }
        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lRetNull = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JER_REG, "getInstance", "()L" + JER_REG + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JER_REG, "oalgo$getEnchantmentList", "(L" + ITEM_STACK + ";)L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetNull));
        il.add(new TypeInsnNode(Opcodes.NEW, JER_WRAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, JER_WRAP, "<init>", "(L" + ITEM_STACK + ";L" + LIST + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetNull);
        il.add(fnew(new Object[]{ITEM_STACK, LIST}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. ItemStackListFactory: deduplicate registry block items + tab search items
    // -------------------------------------------------------------------------
    static boolean patchItemStackListFactory(ClassNode cn) {
        MethodNode addReg = requireMethod(cn, "addItemsFromRegistries", "(L" + LIST + ";L" + FFS + ";)V");
        MethodNode tabLambda = null;
        for (MethodNode mn : cn.methods) {
            if ("lambda$create$2".equals(mn.name) && mn.desc.endsWith(")V")) {
                tabLambda = mn;
                break;
            }
        }
        if (tabLambda == null) throw new IllegalStateException("Missing ItemStackListFactory.lambda$create$2");

        boolean hasDedupHelper = findMethod(cn, "oalgo$addTabStacksDedup", "(L" + COLL + ";L" + COLL + ";L" + LIST + ";)V") != null;
        boolean regPatched = false;
        for (AbstractInsnNode n = addReg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && IHM.equals(ti.desc)) {
                regPatched = true;
                break;
            }
        }
        boolean tabPatched = false;
        for (AbstractInsnNode n = tabLambda.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ISLF.equals(mi.owner) && "oalgo$addTabStacksDedup".equals(mi.name)) {
                tabPatched = true;
                break;
            }
        }
        if (hasDedupHelper && regPatched && tabPatched) return false;
        if (hasDedupHelper || regPatched || tabPatched) {
            throw new IllegalStateException("Partially patched ItemStackListFactory");
        }

        // Rewrite addItemsFromRegistries(List<ItemStack> out, FeatureFlagSet flags)
        // locals: 0=out, 1=flags, 2=seen(IHM<Item,Boolean>), 3=it, 4=ref/block, 5=item/stack, 6=stack
        resetMethod(addReg);
        {
            InsnList il = addReg.instructions;
            LabelNode lItemLoop = new LabelNode();
            LabelNode lItemDone = new LabelNode();
            LabelNode lBlockLoop = new LabelNode();
            LabelNode lBlockDone = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new LdcInsnNode(65536));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // Registries.ITEM pass
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", "L" + RES_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_UTIL, "getRegistry", "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "filterFeatures", "(L" + FFS + ";)L" + REG_LOOKUP + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG_LOOKUP, "listElements", "()L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lItemLoop);
            il.add(fnew(new Object[]{LIST, FFS, IHM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lItemDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_REF));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + HOLDER + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lItemLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lItemLoop));

            // Registries.BLOCK pass (skip blocks whose asItem() is null, AIR, or already added)
            il.add(lItemDone);
            il.add(fnew(new Object[]{LIST, FFS, IHM, ITER}, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "BLOCK", "L" + RES_KEY + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_UTIL, "getRegistry", "(L" + RES_KEY + ";)L" + REGISTRY + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "filterFeatures", "(L" + FFS + ";)L" + REG_LOOKUP + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REG_LOOKUP, "listElements", "()L" + STREAM + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lBlockLoop);
            il.add(fnew(new Object[]{LIST, FFS, IHM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lBlockDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_REF));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_REF, "value", "()L" + OBJ + ";", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "asItem", "()L" + ITEM + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lBlockLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lBlockLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "containsKey", "(L" + OBJ + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lBlockLoop));
            il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lBlockLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lBlockLoop));

            il.add(lBlockDone);
            il.add(fnew(new Object[]{LIST, FFS, IHM, ITER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // Add private static void oalgo$addTabStacksDedup(Collection display, Collection search, List out)
        MethodNode dedup = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$addTabStacksDedup",
            "(L" + COLL + ";L" + COLL + ";L" + LIST + ";)V",
            null, null
        );
        {
            // locals: 0=display, 1=search, 2=out, 3=seen, 4=it, 5=stack
            InsnList il = dedup.instructions;
            LabelNode lSimple = new LabelNode();
            LabelNode lDedup = new LabelNode();
            LabelNode lDispLoop = new LabelNode();
            LabelNode lDispDone = new LabelNode();
            LabelNode lSearchLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSimple));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDedup));

            il.add(lSimple);
            il.add(fnew(new Object[]{COLL, COLL, LIST}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ISLF, "addNonEmptyStacks", "(L" + COLL + ";L" + LIST + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lDedup);
            il.add(fnew(new Object[]{COLL, COLL, LIST}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, IHM));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "size", "()I", true));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MATH, "max", "(II)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IHM, "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lDispLoop);
            il.add(fnew(new Object[]{COLL, COLL, LIST, IHM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDispDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDispLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDispLoop));

            il.add(lDispDone);
            il.add(fnew(new Object[]{COLL, COLL, LIST, IHM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(lSearchLoop);
            il.add(fnew(new Object[]{COLL, COLL, LIST, IHM, ITER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSearchLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "TRUE", "L" + BOOL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IHM, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSearchLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJ + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lSearchLoop));

            il.add(lDone);
            il.add(fnew(new Object[]{COLL, COLL, LIST, IHM, ITER}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(dedup);

        // Replace `addNonEmptyStacks(display, list); if (!display.equals(search)) addNonEmptyStacks(search, list);`
        AbstractInsnNode seqStart = null;
        AbstractInsnNode seqEnd = null;
        for (AbstractInsnNode n = tabLambda.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 4) {
                AbstractInsnNode v1 = nextReal(v0.getNext());
                AbstractInsnNode m2 = v1 == null ? null : nextReal(v1.getNext());
                AbstractInsnNode v3 = m2 == null ? null : nextReal(m2.getNext());
                AbstractInsnNode v4 = v3 == null ? null : nextReal(v3.getNext());
                AbstractInsnNode m5 = v4 == null ? null : nextReal(v4.getNext());
                AbstractInsnNode j6 = m5 == null ? null : nextReal(m5.getNext());
                AbstractInsnNode v7 = j6 == null ? null : nextReal(j6.getNext());
                AbstractInsnNode v8 = v7 == null ? null : nextReal(v7.getNext());
                AbstractInsnNode m9 = v8 == null ? null : nextReal(v8.getNext());
                if (v1 instanceof VarInsnNode v1n && v1n.getOpcode() == Opcodes.ALOAD && v1n.var == 1
                        && m2 instanceof MethodInsnNode m2n && ISLF.equals(m2n.owner) && "addNonEmptyStacks".equals(m2n.name)
                        && v3 instanceof VarInsnNode v3n && v3n.getOpcode() == Opcodes.ALOAD && v3n.var == 4
                        && v4 instanceof VarInsnNode v4n && v4n.getOpcode() == Opcodes.ALOAD && v4n.var == 5
                        && m5 instanceof MethodInsnNode m5n && COLL.equals(m5n.owner) && "equals".equals(m5n.name)
                        && j6 instanceof JumpInsnNode j6n && j6n.getOpcode() == Opcodes.IFNE
                        && v7 instanceof VarInsnNode v7n && v7n.getOpcode() == Opcodes.ALOAD && v7n.var == 5
                        && v8 instanceof VarInsnNode v8n && v8n.getOpcode() == Opcodes.ALOAD && v8n.var == 1
                        && m9 instanceof MethodInsnNode m9n && ISLF.equals(m9n.owner) && "addNonEmptyStacks".equals(m9n.name)) {
                    seqStart = v0;
                    seqEnd = m9;
                    break;
                }
            }
        }
        if (seqStart == null) {
            throw new IllegalStateException("Could not locate display/search addNonEmptyStacks block in ItemStackListFactory.lambda$create$2");
        }
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
        call.add(new VarInsnNode(Opcodes.ALOAD, 5));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, ISLF, "oalgo$addTabStacksDedup",
            "(L" + COLL + ";L" + COLL + ";L" + LIST + ";)V", false
        ));
        tabLambda.instructions.insertBefore(seqStart, call);
        AbstractInsnNode cur = seqStart;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            tabLambda.instructions.remove(cur);
            if (cur == seqEnd) break;
            cur = next;
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. ItemStackSubtypeInterpreter.getSubtypeData: skip lambda + forget()
    //    when patch is empty or ignoredComponents is empty
    // -------------------------------------------------------------------------
    static boolean patchItemStackSubtypeInterpreter(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getSubtypeData", "(L" + ITEM_STACK + ";L" + UID_CTX + ";)L" + OBJ + ";");
        int patchEmptyChecks = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && DCP.equals(mi.owner) && "isEmpty".equals(mi.name)) {
                patchEmptyChecks++;
            }
        }
        if (patchEmptyChecks >= 2) return false;
        if (patchEmptyChecks != 1) {
            throw new IllegalStateException("Unexpected ItemStackSubtypeInterpreter.getSubtypeData shape: isEmpty=" + patchEmptyChecks);
        }

        // Find `aload 1; invokevirtual ItemStack.getComponentsPatch()DCP`
        MethodInsnNode getPatch = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && ITEM_STACK.equals(mi.owner) && "getComponentsPatch".equals(mi.name)) {
                getPatch = mi;
                break;
            }
        }
        if (getPatch == null) {
            throw new IllegalStateException("Missing getComponentsPatch() in ItemStackSubtypeInterpreter.getSubtypeData");
        }
        // Insert fast-path right after getComponentsPatch():
        //   astore 4
        //   aload 4; invokevirtual isEmpty()Z; ifeq lNonEmpty; aconst_null; areturn
        //   lNonEmpty: [locals: ISSI, ITEM_STACK, UID_CTX, DCM, DCP]
        //   aload 0; getfield ignoredComponents; invokeinterface isEmpty()Z; ifeq lFilter; aload 4; areturn
        //   lFilter: [locals: ISSI, ITEM_STACK, UID_CTX, DCM, DCP]
        //   aload 4
        // (then existing `aload 0; getfield ignoredComponents; ...; invokevirtual forget(...)` consumes DCP on stack!)
        InsnList fast = new InsnList();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lFilter = new LabelNode();
        fast.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DCP, "isEmpty", "()Z", false));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        fast.add(new InsnNode(Opcodes.ACONST_NULL));
        fast.add(new InsnNode(Opcodes.ARETURN));
        fast.add(lNonEmpty);
        fast.add(fnew(new Object[]{ISSI, ITEM_STACK, UID_CTX, DCM, DCP}, new Object[]{}));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, ISSI, "ignoredComponents", "L" + SET + ";"));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, lFilter));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fast.add(new InsnNode(Opcodes.ARETURN));
        fast.add(lFilter);
        fast.add(fnew(new Object[]{ISSI, ITEM_STACK, UID_CTX, DCM, DCP}, new Object[]{}));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.insert(getPatch, fast);
        return true;
    }
}
"""


def compile_patcher(work_dir: Path, asm_dir: str | None) -> str:
    asm_jars = find_asm_jars(asm_dir)
    javac, _ = find_java_tools()
    src = work_dir / "W6JeiCorePatcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    proc = subprocess.run([javac, "-cp", cp, "-d", str(work_dir), str(src)], capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + proc.stdout.decode("utf-8", errors="replace")
            + proc.stderr.decode("utf-8", errors="replace")
        )
    return os.pathsep.join([str(work_dir), cp])


def process_jar(jar_path: Path, apply: bool, cp: str, work_dir: Path) -> int:
    _, java = find_java_tools()
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"{jar_path.name} missing required entry {rel}")
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java, "-cp", cp, "W6JeiCorePatcher", mode, str(in_dir), str(out_dir)],
        capture_output=True,
    )
    out_text = proc.stdout.decode("utf-8", errors="replace").strip()
    err_text = proc.stderr.decode("utf-8", errors="replace").strip()
    if out_text:
        print(f"[{jar_path.name}] {out_text}")
    if err_text:
        print(f"[{jar_path.name}] {err_text}", file=sys.stderr)

    if mode == "check":
        if proc.returncode in (0, 1) and "MODE=check" in out_text:
            return proc.returncode
        raise RuntimeError(f"Check failed (rc={proc.returncode}): {err_text}")

    if proc.returncode != 0:
        raise RuntimeError(f"Apply failed (rc={proc.returncode}): {err_text}")

    replacements: dict[str, bytes] = {}
    for rel in TARGET_CLASSES:
        p = out_dir / rel
        if p.is_file():
            replacements[rel] = p.read_bytes()

    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"[{jar_path.name}] APPLIED {len(replacements)} class(es), sha256={sha256_file(jar_path)}")
    else:
        print(f"[{jar_path.name}] UP_TO_DATE, sha256={sha256_file(jar_path)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wave-6 JEI/JEED/JER startup performance optimizer.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 1 if changes pending, 0 if up to date.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically in place.")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs.")
    parser.add_argument("target", help="Path to JEI-Suite-26.4.jar or directory containing it.")
    args = parser.parse_args(argv)

    try:
        t = Path(args.target)
        if t.is_dir():
            jar = t / TARGET_JAR
        else:
            jar = t
        if not jar.is_file():
            print(f"ERROR: Target jar not found: {jar}", file=sys.stderr)
            return 2

        work_dir = Path(tempfile.mkdtemp(prefix="w6_jei_core_"))
        try:
            cp = compile_patcher(work_dir, args.asm_dir)
            return process_jar(jar, args.apply, cp, work_dir)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
