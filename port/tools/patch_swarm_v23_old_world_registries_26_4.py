#!/usr/bin/env python3
"""
v23 Old-World RegistryAccess$Frozen / RecipeMap Memory Leak patcher (MC 26.4).

Extends Katseisu's Draft PR #376 (`fix(port): stop Rhino and ZeroCore from keeping the data of old worlds`)
to eliminate ALL FIVE holders that pin ~440-517 MB of previous-world / pre-`/reload` server registries
and ~75,000 recipes in heap across world re-entry and `/reload`:

1. `--target rhino` (`KubeJS-Suite-26.4.jar`, credited to PR #376):
   - `dev/latvian/mods/rhino/ContextFactory`: replaces per-factory `ThreadLocal<Context>`
     (whose value references the factory -> strong cycle keeping weak ThreadLocal key alive until
     Render thread exits) with `new MapMaker().weakKeys().makeMap()` keyed by `Thread`.

2. `--target extremereactors` (`ExtremeReactors-Suite-26.4.jar`, credited to PR #376):
   - `it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry.splitter()`: removes
     `Suppliers.memoize(...)` so the stateless packet splitter does not permanently memoize
     the first world's registries.

3. `--target immersivetech` (`ImmersiveEngineering-Suite-26.4.jar`):
   - `com/immersiveconvergence/api/multiblock/TemplateMultiblock`: all 21 static multiblock
     singletons stored a strong `ResourceManager templateManager` reference solely for `==`
     reload detection. Replaces all reads/writes with `WeakReference<ResourceManager>`
     (`oalgo$templateManagerRef`), leaving `templateManager` null so `/reload` and world leave
     immediately release the old `ResourceManager`.

4. `--target nourished` (`Nourished-Suite-26.4.jar`):
   - `dev/maire/nourished/core/nutrition/FoodNutritionRegistry`: stores `serverRecipeManager`
     in a `WeakReference<RecipeManager>` (`oalgo$recipeManagerRef`) and forwards `null` on
     `bindServerRecipeManager(null)` to `RuntimeResolver.getInstance().buildRecipeIndex(null)`.
   - `dev/marie/framework/scanner/RecipeInheritanceResolver`: stores `recipeManager` in a
     `WeakReference<RecipeManager>` (`oalgo$recipeManagerRef`) and clears it in `clearCache()`
     so `/reload` and `ServerStoppedEvent` never pin old `RecipeManager` / `RegistryAccess$Frozen`.

5. `--target blueprint` (`Abnormals-Suite-26.4.jar` — fixes the `Crafting a New Look` cross-world link):
   - Root cause: `ServerAdvancementManager.<init>` runs BEFORE `AddServerReloadListenersEvent`
     replaces `AdvancementModificationManager.INSTANCE`. On world re-entry or `/reload`,
     `ServerAdvancementManagerMixin.modifyAdvancement` applied the PREVIOUS world's
     `AdvancementModificationManager.INSTANCE` (`CriteriaModifier`s for
     `minecraft:adventure/trim_with_any_armor_pattern` = "Crafting a New Look") to the NEW world's
     advancement, permanently linking the new world to the old world's `RegistryAccess$Frozen`.
   - Fix:
     * `AdvancementModificationManager`: stores `oalgo$ops` and adds `oalgo$matchesHolder(Holder.Reference)`
       checking `ref.canSerializeIn((HolderOwner) ops.getter(Registries.ADVANCEMENT).get())`.
     * `ServerAdvancementManagerMixin.modifyAdvancement`: checks `INSTANCE.oalgo$matchesHolder(ref)`
       before applying modifiers; on mismatch (stale previous world/reload), clears
       `AdvancementModificationManager.INSTANCE = null` and returns the unmodified holder.
     * `BlueprintEvents`: adds `@SubscribeEvent public static void onServerStopped(ServerStoppedEvent)`
       clearing `AdvancementModificationManager.INSTANCE = null` on world exit.

All transforms use ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGETS = {
    "rhino": "KubeJS-Suite-26.4.jar",
    "extremereactors": "ExtremeReactors-Suite-26.4.jar",
    "immersivetech": "ImmersiveEngineering-Suite-26.4.jar",
    "nourished": "Nourished-Suite-26.4.jar",
    "blueprint": "Abnormals-Suite-26.4.jar",
}

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchOldWorldRegistriesV23 implements Opcodes {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String RHINO_CLS = "dev/latvian/mods/rhino/ContextFactory.class";
    private static final String ZEROCORE_CLS = "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry.class";
    private static final String IMTECH_CLS = "com/immersiveconvergence/api/multiblock/TemplateMultiblock.class";
    private static final String FOOD_REG_CLS = "dev/maire/nourished/core/nutrition/FoodNutritionRegistry.class";
    private static final String RECIPE_INH_CLS = "dev/marie/framework/scanner/RecipeInheritanceResolver.class";
    private static final String ADV_MGR_CLS = "com/teamabnormals/blueprint/common/advancement/modification/AdvancementModificationManager.class";
    private static final String ADV_MIXIN_CLS = "com/teamabnormals/blueprint/core/mixin/ServerAdvancementManagerMixin.class";
    private static final String BP_EVENTS_CLS = "com/teamabnormals/blueprint/core/other/BlueprintEvents.class";

    private static final String WREF = "java/lang/ref/WeakReference";
    private static final String RM = "net/minecraft/world/item/crafting/RecipeManager";
    private static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) return true;
        }
        return false;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        do n = n.getPrevious(); while (n != null && n.getOpcode() < 0);
        return n;
    }

    // -------------------------------------------------------------------------
    // 1. Rhino ContextFactory (PR #376)
    // -------------------------------------------------------------------------
    private static byte[] patchRhino(byte[] raw, boolean checkOnly) throws Exception {
        final String CONTEXT = "dev/latvian/mods/rhino/Context";
        final String THREAD_LOCAL = "java/lang/ThreadLocal";
        final String MAP = "java/util/concurrent/ConcurrentMap";
        final String MAP_MAKER = "com/google/common/collect/MapMaker";
        final String OLD_FIELD = "currentContext";
        final String NEW_FIELD = "oalgo$contexts";

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (hasField(cn, NEW_FIELD)) return null;

        MethodNode init = findMethod(cn, "<init>", "()V");
        MethodNode enter = findMethod(cn, "enter", "()L" + CONTEXT + ";");
        if (init == null || enter == null) throw new IllegalStateException("Missing ContextFactory.<init>/enter");

        for (MethodNode m : cn.methods) {
            long uses = 0;
            for (AbstractInsnNode n : m.instructions) {
                if (n instanceof FieldInsnNode f && f.name.equals(OLD_FIELD)) uses++;
            }
            if (uses != (m == init || m == enter ? 1 : 0)) {
                throw new IllegalStateException("Unexpected uses of currentContext in " + m.name + ": " + uses);
            }
        }
        if (checkOnly) throw new IllegalStateException("UNPATCHED: ContextFactory");

        FieldInsnNode put = null;
        for (AbstractInsnNode n : init.instructions) {
            if (n instanceof FieldInsnNode f && f.name.equals(OLD_FIELD)) put = f;
        }
        AbstractInsnNode withInitial = prevReal(put);
        AbstractInsnNode supplier = prevReal(withInitial);
        AbstractInsnNode capturedThis = prevReal(supplier);
        if (!(withInitial instanceof MethodInsnNode m && m.owner.equals(THREAD_LOCAL) && m.name.equals("withInitial")
                && supplier instanceof InvokeDynamicInsnNode
                && capturedThis instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0)) {
            throw new IllegalStateException("Unexpected initialisation of currentContext");
        }
        InsnList create = new InsnList();
        create.add(new TypeInsnNode(NEW, MAP_MAKER));
        create.add(new InsnNode(DUP));
        create.add(new MethodInsnNode(INVOKESPECIAL, MAP_MAKER, "<init>", "()V", false));
        create.add(new MethodInsnNode(INVOKEVIRTUAL, MAP_MAKER, "weakKeys", "()L" + MAP_MAKER + ";", false));
        create.add(new MethodInsnNode(INVOKEVIRTUAL, MAP_MAKER, "makeMap", "()L" + MAP + ";", false));
        create.add(new FieldInsnNode(PUTFIELD, cn.name, NEW_FIELD, "L" + MAP + ";"));
        init.instructions.insert(put, create);
        for (AbstractInsnNode n : List.of(capturedThis, supplier, withInitial, put)) init.instructions.remove(n);

        LabelNode done = new LabelNode();
        InsnList code = new InsnList();
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new FieldInsnNode(GETFIELD, cn.name, NEW_FIELD, "L" + MAP + ";"));
        code.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        code.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        code.add(new TypeInsnNode(CHECKCAST, CONTEXT));
        code.add(new VarInsnNode(ASTORE, 1));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(new JumpInsnNode(IFNONNULL, done));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "createContext", "()L" + CONTEXT + ";", false));
        code.add(new VarInsnNode(ASTORE, 1));
        code.add(new VarInsnNode(ALOAD, 0));
        code.add(new FieldInsnNode(GETFIELD, cn.name, NEW_FIELD, "L" + MAP + ";"));
        code.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(new MethodInsnNode(INVOKEINTERFACE, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        code.add(new InsnNode(POP));
        code.add(done);
        code.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, CONTEXT}, 0, new Object[0]));
        code.add(new VarInsnNode(ALOAD, 1));
        code.add(new InsnNode(ARETURN));
        enter.instructions = code;
        enter.localVariables = null;

        cn.fields.removeIf(f -> f.name.equals(OLD_FIELD));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, NEW_FIELD, "L" + MAP + ";",
                "L" + MAP + "<Ljava/lang/Thread;L" + CONTEXT + ";>;", null));
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2. ZeroCore ModRecipeTypeRegistry (PR #376)
    // -------------------------------------------------------------------------
    private static byte[] patchZeroCore(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode splitter = findMethod(cn, "splitter", "()Ljava/util/function/Supplier;");
        if (splitter == null) throw new IllegalStateException("Missing ModRecipeTypeRegistry.splitter");

        AbstractInsnNode result = splitter.instructions.getLast();
        if (result.getOpcode() != ARETURN) result = prevReal(result);
        AbstractInsnNode memoize = prevReal(result);
        if (memoize instanceof InvokeDynamicInsnNode) return null;
        if (!(memoize instanceof MethodInsnNode m && m.owner.equals("com/google/common/base/Suppliers")
                && m.name.equals("memoize") && prevReal(memoize) instanceof InvokeDynamicInsnNode)) {
            throw new IllegalStateException("Unexpected bytecode in ModRecipeTypeRegistry.splitter");
        }
        if (checkOnly) throw new IllegalStateException("UNPATCHED: ModRecipeTypeRegistry.splitter");

        splitter.instructions.remove(memoize);
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 3. Immersive Technology TemplateMultiblock.templateManager -> WeakReference
    // -------------------------------------------------------------------------
    private static byte[] patchImmersiveTech(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (hasField(cn, "oalgo$templateManagerRef")) return null;

        int getCount = 0, putCount = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof FieldInsnNode f && f.owner.equals(cn.name) && f.name.equals("templateManager")) {
                    if (f.getOpcode() == GETFIELD) getCount++;
                    else if (f.getOpcode() == PUTFIELD) putCount++;
                }
            }
        }
        if (getCount == 0 || putCount == 0) {
            throw new IllegalStateException("Unexpected templateManager field uses: get=" + getCount + " put=" + putCount);
        }
        if (checkOnly) throw new IllegalStateException("UNPATCHED: TemplateMultiblock.templateManager");

        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$templateManagerRef", "L" + WREF + ";", null, null));

        // private ResourceManager oalgo$getTemplateManager()
        MethodNode getter = new MethodNode(ACC_PRIVATE, "oalgo$getTemplateManager", "()L" + RES_MGR + ";", null, null);
        {
            LabelNode lNull = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$templateManagerRef", "L" + WREF + ";"));
            insns.add(new VarInsnNode(ASTORE, 1));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new JumpInsnNode(IFNULL, lNull));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
            insns.add(new TypeInsnNode(CHECKCAST, RES_MGR));
            insns.add(new InsnNode(ARETURN));
            insns.add(lNull);
            insns.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, WREF}, 0, new Object[0]));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new InsnNode(ARETURN));
            getter.instructions = insns;
        }
        cn.methods.add(getter);

        // private void oalgo$setTemplateManager(ResourceManager rm)
        MethodNode setter = new MethodNode(ACC_PRIVATE, "oalgo$setTemplateManager", "(L" + RES_MGR + ";)V", null, null);
        {
            LabelNode lNull = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new JumpInsnNode(IFNULL, lNull));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new TypeInsnNode(NEW, WREF));
            insns.add(new InsnNode(DUP));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new MethodInsnNode(INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
            insns.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$templateManagerRef", "L" + WREF + ";"));
            insns.add(new InsnNode(RETURN));
            insns.add(lNull);
            insns.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, RES_MGR}, 0, new Object[0]));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$templateManagerRef", "L" + WREF + ";"));
            insns.add(new InsnNode(RETURN));
            setter.instructions = insns;
        }
        cn.methods.add(setter);

        for (MethodNode mn : cn.methods) {
            if (mn == getter || mn == setter) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof FieldInsnNode f && f.owner.equals(cn.name) && f.name.equals("templateManager")) {
                    if (f.getOpcode() == GETFIELD) {
                        mn.instructions.set(f, new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$getTemplateManager", "()L" + RES_MGR + ";", false));
                    } else if (f.getOpcode() == PUTFIELD) {
                        mn.instructions.set(f, new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$setTemplateManager", "(L" + RES_MGR + ";)V", false));
                    }
                }
                n = next;
            }
        }
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 4a. Nourished FoodNutritionRegistry -> WeakReference<RecipeManager> + forward null to RuntimeResolver
    // -------------------------------------------------------------------------
    private static byte[] patchFoodNutritionRegistry(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (hasField(cn, "oalgo$recipeManagerRef")) return null;

        MethodNode bind = findMethod(cn, "bindServerRecipeManager", "(L" + RM + ";)V");
        MethodNode get = findMethod(cn, "getServerRecipeManager", "()L" + RM + ";");
        if (bind == null || get == null) throw new IllegalStateException("Missing FoodNutritionRegistry bind/get methods");
        if (checkOnly) throw new IllegalStateException("UNPATCHED: FoodNutritionRegistry");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "oalgo$recipeManagerRef", "L" + WREF + ";", null, null));

        // getServerRecipeManager(): WeakReference ref = oalgo$recipeManagerRef; return ref != null ? (RecipeManager) ref.get() : null;
        {
            LabelNode lNull = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
            insns.add(new VarInsnNode(ASTORE, 0));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new JumpInsnNode(IFNULL, lNull));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
            insns.add(new TypeInsnNode(CHECKCAST, RM));
            insns.add(new InsnNode(ARETURN));
            insns.add(lNull);
            insns.add(new FrameNode(F_FULL, 1, new Object[]{WREF}, 0, new Object[0]));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new InsnNode(ARETURN));
            get.instructions = insns;
            get.localVariables = null;
        }

        // bindServerRecipeManager(RecipeManager rm):
        //   oalgo$recipeManagerRef = (rm != null) ? new WeakReference(rm) : null;
        //   serverRecipeManager = null;
        //   serverRecipeInheritanceResolver = (rm != null) ? new RecipeInheritanceResolver(rm) : null;
        //   RuntimeResolver.getInstance().buildRecipeIndex(rm);
        {
            final String RIR = "dev/marie/framework/scanner/RecipeInheritanceResolver";
            final String RR = "dev/marie/framework/runtime/RuntimeResolver";
            LabelNode lNull = new LabelNode();
            LabelNode lAfter = new LabelNode();
            InsnList insns = new InsnList();

            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new FieldInsnNode(PUTSTATIC, cn.name, "serverRecipeManager", "L" + RM + ";"));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new JumpInsnNode(IFNULL, lNull));

            insns.add(new TypeInsnNode(NEW, WREF));
            insns.add(new InsnNode(DUP));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new MethodInsnNode(INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
            insns.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
            insns.add(new TypeInsnNode(NEW, RIR));
            insns.add(new InsnNode(DUP));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new MethodInsnNode(INVOKESPECIAL, RIR, "<init>", "(L" + RM + ";)V", false));
            insns.add(new FieldInsnNode(PUTSTATIC, cn.name, "serverRecipeInheritanceResolver", "L" + RIR + ";"));
            insns.add(new JumpInsnNode(GOTO, lAfter));

            insns.add(lNull);
            insns.add(new FrameNode(F_FULL, 1, new Object[]{RM}, 0, new Object[0]));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new FieldInsnNode(PUTSTATIC, cn.name, "serverRecipeInheritanceResolver", "L" + RIR + ";"));

            insns.add(lAfter);
            insns.add(new FrameNode(F_FULL, 1, new Object[]{RM}, 0, new Object[0]));
            insns.add(new MethodInsnNode(INVOKESTATIC, RR, "getInstance", "()L" + RR + ";", false));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, RR, "buildRecipeIndex", "(L" + RM + ";)V", false));
            insns.add(new InsnNode(RETURN));

            bind.instructions = insns;
            bind.localVariables = null;
        }

        // Redirect any remaining direct GETSTATIC serverRecipeManager in other methods of FoodNutritionRegistry
        for (MethodNode mn : cn.methods) {
            if (mn == bind || mn == get) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof FieldInsnNode f && f.owner.equals(cn.name) && f.name.equals("serverRecipeManager") && f.getOpcode() == GETSTATIC) {
                    mn.instructions.set(f, new MethodInsnNode(INVOKESTATIC, cn.name, "getServerRecipeManager", "()L" + RM + ";", false));
                }
                n = next;
            }
        }
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 4b. Nourished RecipeInheritanceResolver -> WeakReference<RecipeManager> + clearCache()
    // -------------------------------------------------------------------------
    private static byte[] patchRecipeInheritanceResolver(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (hasField(cn, "oalgo$recipeManagerRef")) return null;

        int getCount = 0, putCount = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof FieldInsnNode f && f.owner.equals(cn.name) && f.name.equals("recipeManager")) {
                    if (f.getOpcode() == GETFIELD) getCount++;
                    else if (f.getOpcode() == PUTFIELD) putCount++;
                }
            }
        }
        MethodNode clearCache = findMethod(cn, "clearCache", "()V");
        if (getCount == 0 || putCount == 0 || clearCache == null) {
            throw new IllegalStateException("Unexpected RecipeInheritanceResolver layout: get=" + getCount + " put=" + putCount);
        }
        if (checkOnly) throw new IllegalStateException("UNPATCHED: RecipeInheritanceResolver");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "oalgo$recipeManagerRef", "L" + WREF + ";", null, null));

        MethodNode getter = new MethodNode(ACC_PRIVATE, "oalgo$getRecipeManager", "()L" + RM + ";", null, null);
        {
            LabelNode lNull = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
            insns.add(new VarInsnNode(ASTORE, 1));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new JumpInsnNode(IFNULL, lNull));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, WREF, "get", "()Ljava/lang/Object;", false));
            insns.add(new TypeInsnNode(CHECKCAST, RM));
            insns.add(new InsnNode(ARETURN));
            insns.add(lNull);
            insns.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, WREF}, 0, new Object[0]));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new InsnNode(ARETURN));
            getter.instructions = insns;
        }
        cn.methods.add(getter);

        MethodNode setter = new MethodNode(ACC_PRIVATE, "oalgo$setRecipeManager", "(L" + RM + ";)V", null, null);
        {
            LabelNode lNull = new LabelNode();
            InsnList insns = new InsnList();
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new JumpInsnNode(IFNULL, lNull));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new TypeInsnNode(NEW, WREF));
            insns.add(new InsnNode(DUP));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new MethodInsnNode(INVOKESPECIAL, WREF, "<init>", "(Ljava/lang/Object;)V", false));
            insns.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
            insns.add(new InsnNode(RETURN));
            insns.add(lNull);
            insns.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, RM}, 0, new Object[0]));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new InsnNode(ACONST_NULL));
            insns.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
            insns.add(new InsnNode(RETURN));
            setter.instructions = insns;
        }
        cn.methods.add(setter);

        for (MethodNode mn : cn.methods) {
            if (mn == getter || mn == setter) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof FieldInsnNode f && f.owner.equals(cn.name) && f.name.equals("recipeManager")) {
                    if (f.getOpcode() == GETFIELD) {
                        mn.instructions.set(f, new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$getRecipeManager", "()L" + RM + ";", false));
                    } else if (f.getOpcode() == PUTFIELD) {
                        mn.instructions.set(f, new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$setRecipeManager", "(L" + RM + ";)V", false));
                    }
                }
                n = next;
            }
        }

        // clearCache(): this.oalgo$recipeManagerRef = null;
        InsnList clr = new InsnList();
        clr.add(new VarInsnNode(ALOAD, 0));
        clr.add(new InsnNode(ACONST_NULL));
        clr.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$recipeManagerRef", "L" + WREF + ";"));
        clr.add(new InsnNode(RETURN));
        clearCache.instructions = clr;
        clearCache.localVariables = null;

        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5a. Blueprint AdvancementModificationManager: store oalgo$ops + oalgo$matchesHolder
    // -------------------------------------------------------------------------
    private static byte[] patchAdvancementModMgr(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (hasField(cn, "oalgo$ops")) return null;

        MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/resources/RegistryOps;)V");
        if (init == null) throw new IllegalStateException("Missing AdvancementModificationManager.<init>");
        if (checkOnly) throw new IllegalStateException("UNPATCHED: AdvancementModificationManager");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$ops", "Lnet/minecraft/resources/RegistryOps;", null, null));

        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = init.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) { ret = n; break; }
        }
        if (ret == null) throw new IllegalStateException("Missing RETURN in AdvancementModificationManager.<init>");
        InsnList storeOps = new InsnList();
        storeOps.add(new VarInsnNode(ALOAD, 0));
        storeOps.add(new VarInsnNode(ALOAD, 1));
        storeOps.add(new FieldInsnNode(PUTFIELD, cn.name, "oalgo$ops", "Lnet/minecraft/resources/RegistryOps;"));
        init.instructions.insertBefore(ret, storeOps);

        // public boolean oalgo$matchesHolder(Holder.Reference ref)
        MethodNode match = new MethodNode(ACC_PUBLIC, "oalgo$matchesHolder", "(Lnet/minecraft/core/Holder$Reference;)Z", null, null);
        {
            final String HREF = "net/minecraft/core/Holder$Reference";
            final String OPT = "java/util/Optional";
            final String OWNER = "net/minecraft/core/HolderOwner";
            LabelNode lFalse = new LabelNode();
            InsnList insns = new InsnList();

            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$ops", "Lnet/minecraft/resources/RegistryOps;"));
            insns.add(new JumpInsnNode(IFNULL, lFalse));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new JumpInsnNode(IFNULL, lFalse));
            insns.add(new VarInsnNode(ALOAD, 0));
            insns.add(new FieldInsnNode(GETFIELD, cn.name, "oalgo$ops", "Lnet/minecraft/resources/RegistryOps;"));
            insns.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/registries/Registries", "ADVANCEMENT", "Lnet/minecraft/resources/ResourceKey;"));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/RegistryOps", "getter",
                    "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", false));
            insns.add(new VarInsnNode(ASTORE, 2));
            insns.add(new VarInsnNode(ALOAD, 2));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, OPT, "isEmpty", "()Z", false));
            insns.add(new JumpInsnNode(IFNE, lFalse));
            insns.add(new VarInsnNode(ALOAD, 2));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, OPT, "get", "()Ljava/lang/Object;", false));
            insns.add(new VarInsnNode(ASTORE, 3));
            insns.add(new VarInsnNode(ALOAD, 3));
            insns.add(new TypeInsnNode(INSTANCEOF, OWNER));
            insns.add(new JumpInsnNode(IFEQ, lFalse));
            insns.add(new VarInsnNode(ALOAD, 1));
            insns.add(new VarInsnNode(ALOAD, 3));
            insns.add(new TypeInsnNode(CHECKCAST, OWNER));
            insns.add(new MethodInsnNode(INVOKEVIRTUAL, HREF, "canSerializeIn", "(L" + OWNER + ";)Z", false));
            insns.add(new InsnNode(IRETURN));

            insns.add(lFalse);
            insns.add(new FrameNode(F_FULL, 2, new Object[]{cn.name, HREF}, 0, new Object[0]));
            insns.add(new InsnNode(ICONST_0));
            insns.add(new InsnNode(IRETURN));
            match.instructions = insns;
        }
        cn.methods.add(match);
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5b. Blueprint ServerAdvancementManagerMixin: reject stale AdvancementModificationManager.INSTANCE
    // -------------------------------------------------------------------------
    private static byte[] patchServerAdvMixin(byte[] raw, boolean checkOnly) throws Exception {
        final String MGR = "com/teamabnormals/blueprint/common/advancement/modification/AdvancementModificationManager";
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = findMethod(cn, "modifyAdvancement",
                "(Lnet/minecraft/core/Holder$Reference;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Lnet/minecraft/advancements/AdvancementHolder;");
        if (mn == null) throw new IllegalStateException("Missing ServerAdvancementManagerMixin.modifyAdvancement");
        if (hasMethodCall(mn, MGR, "oalgo$matchesHolder")) return null;

        JumpInsnNode ifNullJump = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.owner.equals(MGR) && f.name.equals("INSTANCE") && f.getOpcode() == GETSTATIC) {
                if (f.getNext() instanceof JumpInsnNode j && j.getOpcode() == IFNULL) {
                    ifNullJump = j;
                    break;
                }
            }
        }
        if (ifNullJump == null) throw new IllegalStateException("Unexpected bytecode in ServerAdvancementManagerMixin.modifyAdvancement");
        if (checkOnly) throw new IllegalStateException("UNPATCHED: ServerAdvancementManagerMixin");

        // After IFNULL (to return unmodified holder):
        // if (!INSTANCE.oalgo$matchesHolder(ref)) { INSTANCE = null; goto ifNullJump.label; }
        LabelNode lMatch = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(GETSTATIC, MGR, "INSTANCE", "L" + MGR + ";"));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, MGR, "oalgo$matchesHolder", "(Lnet/minecraft/core/Holder$Reference;)Z", false));
        guard.add(new JumpInsnNode(IFNE, lMatch));
        guard.add(new InsnNode(ACONST_NULL));
        guard.add(new FieldInsnNode(PUTSTATIC, MGR, "INSTANCE", "L" + MGR + ";"));
        guard.add(new JumpInsnNode(GOTO, ifNullJump.label));
        guard.add(lMatch);
        guard.add(new FrameNode(F_FULL, 3, new Object[]{
                "net/minecraft/core/Holder$Reference",
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                "net/minecraft/advancements/AdvancementHolder"
        }, 0, new Object[0]));

        mn.instructions.insert(ifNullJump, guard);
        mn.localVariables = null;
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 5c. Blueprint BlueprintEvents: clear AdvancementModificationManager.INSTANCE on ServerStoppedEvent
    // -------------------------------------------------------------------------
    private static byte[] patchBlueprintEvents(byte[] raw, boolean checkOnly) throws Exception {
        final String MGR = "com/teamabnormals/blueprint/common/advancement/modification/AdvancementModificationManager";
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (findMethod(cn, "oalgo$onServerStopped", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V") != null) {
            return null;
        }
        if (findMethod(cn, "onAddServerReloadListeners", "(Lnet/neoforged/neoforge/event/AddServerReloadListenersEvent;)V") == null) {
            throw new IllegalStateException("Unexpected BlueprintEvents layout");
        }
        if (checkOnly) throw new IllegalStateException("UNPATCHED: BlueprintEvents");

        MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC,
                "oalgo$onServerStopped", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V", null, null);
        m.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true).visitEnd();
        InsnList insns = new InsnList();
        insns.add(new InsnNode(ACONST_NULL));
        insns.add(new FieldInsnNode(PUTSTATIC, MGR, "INSTANCE", "L" + MGR + ";"));
        insns.add(new InsnNode(RETURN));
        m.instructions = insns;
        cn.methods.add(m);
        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_old_reg_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static byte[] readEntry(ZipFile zf, String name, Path jarPath) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) throw new IllegalStateException("MISSING_ENTRY: " + name + " in " + jarPath);
        try (InputStream is = zf.getInputStream(ze)) {
            return readAll(is);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchOldWorldRegistriesV23 <check|apply> <target> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path jarPath = Path.of(args[2]);

        Map<String, byte[]> replacements = new HashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            switch (target) {
                case "rhino": {
                    byte[] p = patchRhino(readEntry(zf, RHINO_CLS, jarPath), checkOnly);
                    if (p != null) replacements.put(RHINO_CLS, p);
                    break;
                }
                case "extremereactors": {
                    byte[] p = patchZeroCore(readEntry(zf, ZEROCORE_CLS, jarPath), checkOnly);
                    if (p != null) replacements.put(ZEROCORE_CLS, p);
                    break;
                }
                case "immersivetech": {
                    byte[] p = patchImmersiveTech(readEntry(zf, IMTECH_CLS, jarPath), checkOnly);
                    if (p != null) replacements.put(IMTECH_CLS, p);
                    break;
                }
                case "nourished": {
                    byte[] p1 = patchFoodNutritionRegistry(readEntry(zf, FOOD_REG_CLS, jarPath), checkOnly);
                    if (p1 != null) replacements.put(FOOD_REG_CLS, p1);
                    byte[] p2 = patchRecipeInheritanceResolver(readEntry(zf, RECIPE_INH_CLS, jarPath), checkOnly);
                    if (p2 != null) replacements.put(RECIPE_INH_CLS, p2);
                    break;
                }
                case "blueprint": {
                    byte[] p1 = patchAdvancementModMgr(readEntry(zf, ADV_MGR_CLS, jarPath), checkOnly);
                    if (p1 != null) replacements.put(ADV_MGR_CLS, p1);
                    byte[] p2 = patchServerAdvMixin(readEntry(zf, ADV_MIXIN_CLS, jarPath), checkOnly);
                    if (p2 != null) replacements.put(ADV_MIXIN_CLS, p2);
                    byte[] p3 = patchBlueprintEvents(readEntry(zf, BP_EVENTS_CLS, jarPath), checkOnly);
                    if (p3 != null) replacements.put(BP_EVENTS_CLS, p3);
                    break;
                }
                default:
                    System.err.println("Unknown target: " + target);
                    System.exit(2);
                    return;
            }
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [" + target + "]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (replacements.isEmpty()) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + target + " -> " + jarPath.getFileName());
            return;
        }

        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + target + " -> " + jarPath.getFileName() + " (" + replacements.size() + " classes updated)");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_targets(path_arg: str, target_arg: str) -> list[tuple[str, Path]]:
    p = Path(path_arg)
    if p.is_file():
        if target_arg != "all":
            return [(target_arg, p)]
        lname = p.name.lower()
        if "kubejs" in lname or "rhino" in lname:
            return [("rhino", p)]
        if "extremereactors" in lname:
            return [("extremereactors", p)]
        if "immersiveengineering" in lname:
            return [("immersivetech", p)]
        if "nourished" in lname:
            return [("nourished", p)]
        if "abnormals" in lname or "blueprint" in lname:
            return [("blueprint", p)]
        raise ValueError(f"Cannot infer --target from filename {p.name}; specify --target")
    if not p.is_dir():
        raise FileNotFoundError(f"Path not found: {p}")
    keys = list(TARGETS.keys()) if target_arg == "all" else [target_arg]
    out: list[tuple[str, Path]] = []
    for k in keys:
        cand = p / TARGETS[k]
        if not cand.is_file():
            raise FileNotFoundError(f"Could not find {TARGETS[k]} in {p}")
        out.append((k, cand))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 old-world RegistryAccess/RecipeMap leak patcher (Rhino, ZeroCore, ImmersiveTech, Nourished, Blueprint)."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or single target JAR to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or single target JAR to verify.")
    ap.add_argument(
        "--target",
        choices=("all", "rhino", "extremereactors", "immersivetech", "nourished", "blueprint"),
        default="all",
    )
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        items = resolve_targets(args.apply or args.check, args.target)
    except (FileNotFoundError, ValueError) as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_old_reg_") as td:
        src = Path(td) / "PatchOldWorldRegistriesV23.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        rc = 0
        for target_name, jar_path in items:
            r = subprocess.run(
                [java, "-cp", td + os.pathsep + cp, "PatchOldWorldRegistriesV23", mode, target_name, str(jar_path)],
                capture_output=True,
            )
            if r.stdout:
                sys.stdout.write(r.stdout.decode("utf-8", "replace"))
            if r.stderr:
                sys.stderr.write(r.stderr.decode("utf-8", "replace"))
            if r.returncode != 0:
                rc = r.returncode
        return rc


if __name__ == "__main__":
    sys.exit(main())
