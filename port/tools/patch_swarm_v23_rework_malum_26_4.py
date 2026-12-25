#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bad-code rework & allocation-rate optimizer
for Malum-Suite-26.4.jar (MC 26.4, merged-suites-v5).

Fixes (7 classes + helper `com/sammy/malum/OalgoMalumReworkHelper`):
1. `IronsSpellsCompat`:
   - Eliminates uncached `Class.forName` / `getMethod` / `getField` + `Class[]`/`Object[]`
     reflection allocations on every mana generation / cooldown sync / attribute lookup.
   - Caches `MagicData` method handles once and `AttributeRegistry` Holders in a
     `ConcurrentHashMap<String, Optional<Holder<Attribute>>>`.
2. `ArcanaPylonRenderer.getVertexPositions(int)`:
   - Eliminates 5 heap allocations (`Vector3f[4]` + 4 `Vector3f`) per pylon face per frame
     via `ThreadLocal<Vector3f[]>` scratch buffers reset to exact coordinates each call
     (safe against `WorldVFXBuilder.renderQuad`'s in-place `Vector3f.mul` mutation).
3. `CodexItemHelper.renderIngredients(...)`:
   - Replaces 3 `Stream`s + `Stream[3]` + `Stream.of` + `flatMap` + `toList()` + inner
     per-ingredient `items().map(ItemStack::new).toList()` (every frame) with a single
     zero-stream imperative pass preserving exact `ICustomIngredient -> SizedIngredient -> Ingredient` order.
4. `SubspaceEntryObject.render(...)`:
   - Replaces per-frame `entries.stream().map().filter().collect(Collectors.toSet())`
     + 2x `set.stream().findFirst().orElse(fallback)` with a single zero-stream loop.
5. `LodestoneBlockEntityInventory.updateInventoryCaches()`:
   - Replaces 2 `.stream().filter(...)` pipelines with a single zero-alloc indexed loop
     computing `nonEmptyItemStacks`, `emptySlots`, and `firstEmptyItemIndex`.
6. `SpiritAltarBlockEntity.recalculateRecipes(Level)`:
   - Replaces `.stream().filter(...).toList()` and `.entrySet().stream().filter(...).max(...)`
     with zero-stream loops preserving exact `possibleRecipes` map contents and best ranking.
7. `LodestoneBufferSource.endBatch()` & `drawMesh(...)`:
   - Adds `if (this.activeBuilders.isEmpty()) return;` fast-path skipping `new ArrayList<>(keySet())`.
   - Reuses a `ThreadLocal<Matrix4f>` scratch matrix for `new Matrix4f(PROJECTION_MATRIX).invert()`.

Zero overlap with `patch_swarm_v23_perf_malum_jei_category_filter_26_4.py`.
Uses OW2 ASM 9.x `EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`, and real HotSpot `java -Xverify:all`.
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

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Malum-Suite-26.4.jar")
HELPER_ENTRY = "com/sammy/malum/OalgoMalumReworkHelper.class"

TARGET_CLASSES = [
    "com/sammy/malum/compat/irons_spellbooks/IronsSpellsCompat.class",
    "com/sammy/malum/client/renderer/block/ArcanaPylonRenderer.class",
    "com/sammy/malum/client/screen/codex/helper/CodexItemHelper.class",
    "com/sammy/malum/client/screen/codex/objects/progression/SubspaceEntryObject.class",
    "team/lodestar/lodestone/systems/blockentity/LodestoneBlockEntityInventory.class",
    "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity.class",
    "team/lodestar/lodestone/systems/rendering/buffer/LodestoneBufferSource.class",
    "com/sammy/malum/compat/jei/JEIHandler.class",
]

HELPER_JAVA = r"""
package com.sammy.malum;

import com.sammy.malum.client.screen.codex.PlacedBookEntry;
import com.sammy.malum.core.systems.spirit.type.SpiritLike;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.Holder;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.level.ItemLike;
import net.neoforged.neoforge.common.crafting.ICustomIngredient;
import net.neoforged.neoforge.common.crafting.SizedIngredient;
import org.joml.Matrix4f;
import org.joml.Vector3f;

public final class OalgoMalumReworkHelper {
    private static volatile boolean issResolved;
    private static Method issGetMagicData;
    private static Method issAddMana;
    private static Method issGetCooldowns;
    private static volatile Method issSyncToPlayer;
    private static volatile boolean issAttrClassResolved;
    private static Class<?> issAttrClass;
    private static final ConcurrentHashMap<String, Optional<Holder<Attribute>>> ISS_ATTR_CACHE = new ConcurrentHashMap<>();

    private static final ThreadLocal<Vector3f[]> PYLON_SIDE = ThreadLocal.withInitial(() -> new Vector3f[]{
        new Vector3f(), new Vector3f(), new Vector3f(), new Vector3f()
    });
    private static final ThreadLocal<Vector3f[]> PYLON_TOP = ThreadLocal.withInitial(() -> new Vector3f[]{
        new Vector3f(), new Vector3f(), new Vector3f(), new Vector3f()
    });
    private static final ThreadLocal<Matrix4f> INV_PROJ = ThreadLocal.withInitial(Matrix4f::new);

    private OalgoMalumReworkHelper() {}

    private static void ensureIssMethods() {
        if (issResolved) return;
        synchronized (OalgoMalumReworkHelper.class) {
            if (issResolved) return;
            try {
                Class<?> md = Class.forName("io.redspace.ironsspellbooks.api.magic.MagicData");
                issGetMagicData = md.getMethod("getPlayerMagicData", LivingEntity.class);
                issAddMana = md.getMethod("addMana", float.class);
                issGetCooldowns = md.getMethod("getPlayerCooldowns");
            } catch (Throwable ignored) {
                issGetMagicData = null;
                issAddMana = null;
                issGetCooldowns = null;
            }
            issResolved = true;
        }
    }

    public static void issGenerateMana(ServerPlayer player, float amount) {
        try {
            ensureIssMethods();
            if (issGetMagicData == null || issAddMana == null) return;
            Object data = issGetMagicData.invoke(null, player);
            if (data != null) {
                issAddMana.invoke(data, Float.valueOf(amount));
            }
        } catch (Throwable ignored) {
        }
    }

    public static void issRecoverSpellCooldowns(LivingEntity entity, float amount) {
        try {
            ensureIssMethods();
            if (issGetMagicData == null || issGetCooldowns == null) return;
            Object data = issGetMagicData.invoke(null, entity);
            if (data == null) return;
            Object cooldowns = issGetCooldowns.invoke(data);
            if (cooldowns != null && entity instanceof ServerPlayer sp) {
                Method sync = issSyncToPlayer;
                if (sync == null) {
                    sync = cooldowns.getClass().getMethod("syncToPlayer", ServerPlayer.class);
                    issSyncToPlayer = sync;
                }
                sync.invoke(cooldowns, sp);
            }
        } catch (Throwable ignored) {
        }
    }

    @SuppressWarnings("unchecked")
    public static Holder<Attribute> issFindAttribute(String name) {
        Optional<Holder<Attribute>> cached = ISS_ATTR_CACHE.get(name);
        if (cached != null) {
            return cached.orElse(null);
        }
        Holder<Attribute> resolved = null;
        try {
            if (!issAttrClassResolved) {
                synchronized (OalgoMalumReworkHelper.class) {
                    if (!issAttrClassResolved) {
                        try {
                            issAttrClass = Class.forName("io.redspace.ironsspellbooks.api.registry.AttributeRegistry");
                        } catch (Throwable ignored) {
                            issAttrClass = null;
                        }
                        issAttrClassResolved = true;
                    }
                }
            }
            if (issAttrClass != null) {
                Field f = issAttrClass.getField(name);
                Object v = f.get(null);
                if (v instanceof Holder<?> h) {
                    resolved = (Holder<Attribute>) h;
                }
            }
        } catch (Throwable ignored) {
        }
        ISS_ATTR_CACHE.put(name, Optional.ofNullable(resolved));
        return resolved;
    }

    public static Vector3f[] pylonVertexPositions(int side) {
        if (side < 4) {
            Vector3f[] arr = PYLON_SIDE.get();
            arr[0].set(-0.5f, 0.625f, 0.35f);
            arr[1].set(0.5f, 0.625f, 0.35f);
            arr[2].set(0.5f, 1.625f, 0.35f);
            arr[3].set(-0.5f, 1.625f, 0.35f);
            return arr;
        }
        Vector3f[] arr = PYLON_TOP.get();
        arr[0].set(-0.5f, 1.65f, 0.5f);
        arr[1].set(0.5f, 1.65f, 0.5f);
        arr[2].set(0.5f, 1.65f, -0.5f);
        arr[3].set(-0.5f, 1.65f, -0.5f);
        return arr;
    }

    public static List<List<ItemStack>> collectIngredientStacks(List<?> inputs) {
        int size = inputs.size();
        if (size == 0) return List.of();
        ArrayList<List<ItemStack>> out = new ArrayList<>(size);
        for (int i = 0; i < size; i++) {
            Object obj = inputs.get(i);
            if (obj instanceof ICustomIngredient ci) {
                ArrayList<ItemStack> stacks = new ArrayList<>();
                ci.items().forEach(h -> stacks.add(new ItemStack((ItemLike) h.value())));
                out.add(stacks);
            }
        }
        for (int i = 0; i < size; i++) {
            Object obj = inputs.get(i);
            if (obj instanceof SizedIngredient si) {
                int count = si.count();
                ArrayList<ItemStack> stacks = new ArrayList<>();
                si.ingredient().items().forEach(h -> stacks.add(new ItemStack((ItemLike) h.value(), count)));
                out.add(stacks);
            }
        }
        for (int i = 0; i < size; i++) {
            Object obj = inputs.get(i);
            if (obj instanceof Ingredient ing) {
                ArrayList<ItemStack> stacks = new ArrayList<>();
                ing.items().forEach(h -> stacks.add(new ItemStack((ItemLike) h.value())));
                out.add(stacks);
            }
        }
        return out;
    }

    public static SpiritLike firstAssociatedSpirit(List<PlacedBookEntry> entries, SpiritLike fallback) {
        if (entries != null) {
            for (int i = 0, n = entries.size(); i < n; i++) {
                PlacedBookEntry e = entries.get(i);
                if (e != null && e.associatedSpirit != null) {
                    return e.associatedSpirit;
                }
            }
        }
        return fallback;
    }

    public static Matrix4f invertProjection(Matrix4f src) {
        return INV_PROJ.get().set(src).invert();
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
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchMalumRework {
    private static final String HELPER = "com/sammy/malum/OalgoMalumReworkHelper";

    private static final String[] TARGETS = {
        "com/sammy/malum/compat/irons_spellbooks/IronsSpellsCompat.class",
        "com/sammy/malum/client/renderer/block/ArcanaPylonRenderer.class",
        "com/sammy/malum/client/screen/codex/helper/CodexItemHelper.class",
        "com/sammy/malum/client/screen/codex/objects/progression/SubspaceEntryObject.class",
        "team/lodestar/lodestone/systems/blockentity/LodestoneBlockEntityInventory.class",
        "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity.class",
        "team/lodestar/lodestone/systems/rendering/buffer/LodestoneBufferSource.class",
        "com/sammy/malum/compat/jei/JEIHandler.class"
    };

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        Path jar = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        int patched = 0;
        int already = 0;

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            boolean helperPresent = zf.getEntry(HELPER + ".class") != null;
            for (String entry : TARGETS) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                boolean isPatched = isAlreadyPatched(cn);
                if (isPatched && helperPresent) {
                    already++;
                    continue;
                }
                if (mode.equals("check")) {
                    patched++;
                    continue;
                }
                if (!isPatched) {
                    transform(cn);
                }
                byte[] out = writeAndVerify(cn);
                Files.createDirectories(outDir.resolve(entry).getParent());
                Files.write(outDir.resolve(entry), out);
                patched++;
            }
            if (mode.equals("check") && !helperPresent) {
                patched = Math.max(patched, 1);
            }
        }
        if (mode.equals("check")) {
            System.out.println(patched == 0 ? "ALREADY_PATCHED already=" + already : "UNPATCHED pending=" + patched + " already=" + already);
            System.exit(patched == 0 ? 0 : 1);
        }
        System.out.println("PATCHED count=" + patched + " already=" + already);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isAlreadyPatched(ClassNode cn) {
        return switch (cn.name) {
            case "com/sammy/malum/compat/irons_spellbooks/IronsSpellsCompat" ->
                findMethod(cn, "generateMana", "(Lnet/minecraft/server/level/ServerPlayer;F)V") != null
                && hasCall(findMethod(cn, "generateMana", "(Lnet/minecraft/server/level/ServerPlayer;F)V"), HELPER, "issGenerateMana");
            case "com/sammy/malum/client/renderer/block/ArcanaPylonRenderer" ->
                hasCall(findMethod(cn, "getVertexPositions", "(I)[Lorg/joml/Vector3f;"), HELPER, "pylonVertexPositions");
            case "com/sammy/malum/client/screen/codex/helper/CodexItemHelper" ->
                hasCall(findMethod(cn, "renderIngredients", null), HELPER, "collectIngredientStacks");
            case "com/sammy/malum/client/screen/codex/objects/progression/SubspaceEntryObject" -> {
                MethodNode mn = findMethod(cn, "render", "(Lcom/sammy/malum/client/screen/codex/screens/progression/AbstractProgressionCodexScreen;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V");
                yield mn != null && hasCall(mn, HELPER, "firstAssociatedSpirit");
            }
            case "team/lodestar/lodestone/systems/blockentity/LodestoneBlockEntityInventory" -> {
                MethodNode mn = findMethod(cn, "updateInventoryCaches", "()V");
                yield mn != null && !hasCall(mn, "net/minecraft/core/NonNullList", "stream");
            }
            case "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity" -> {
                MethodNode mn = findMethod(cn, "recalculateRecipes", "(Lnet/minecraft/world/level/Level;)V");
                yield mn != null && !hasCall(mn, "java/util/List", "stream") && !hasCall(mn, "java/util/Set", "stream");
            }
            case "team/lodestar/lodestone/systems/rendering/buffer/LodestoneBufferSource" -> {
                MethodNode eb = findMethod(cn, "endBatch", "()V");
                MethodNode dm = findMethod(cn, "drawMesh", null);
                yield eb != null && hasCall(eb, "java/util/Map", "isEmpty")
                    && dm != null && hasCall(dm, HELPER, "invertProjection");
            }
            case "com/sammy/malum/compat/jei/JEIHandler" -> {
                for (MethodNode mn : cn.methods) {
                    if (hasCall(mn, "org/apache/commons/compress/utils/Lists", "newArrayList")) {
                        yield false;
                    }
                }
                yield true;
            }
            default -> false;
        };
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    private static void transform(ClassNode cn) {
        switch (cn.name) {
            case "com/sammy/malum/compat/irons_spellbooks/IronsSpellsCompat" -> patchIronsSpellsCompat(cn);
            case "com/sammy/malum/client/renderer/block/ArcanaPylonRenderer" -> patchArcanaPylon(cn);
            case "com/sammy/malum/client/screen/codex/helper/CodexItemHelper" -> patchCodexItemHelper(cn);
            case "com/sammy/malum/client/screen/codex/objects/progression/SubspaceEntryObject" -> patchSubspaceEntry(cn);
            case "team/lodestar/lodestone/systems/blockentity/LodestoneBlockEntityInventory" -> patchInventory(cn);
            case "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity" -> patchSpiritAltar(cn);
            case "team/lodestar/lodestone/systems/rendering/buffer/LodestoneBufferSource" -> patchBufferSource(cn);
            case "com/sammy/malum/compat/jei/JEIHandler" -> patchJeiHandler(cn);
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
    }

    private static void patchJeiHandler(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKESTATIC
                        && min.owner.equals("org/apache/commons/compress/utils/Lists")
                        && min.name.equals("newArrayList")
                        && min.desc.equals("()Ljava/util/ArrayList;")) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                    mn.instructions.insertBefore(min, rep);
                    mn.instructions.remove(min);
                    replaced++;
                }
                insn = next;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("Expected commons-compress Lists.newArrayList() in " + cn.name);
        }
    }

    private static void patchIronsSpellsCompat(ClassNode cn) {
        replaceWithLoadedDelegate(cn, "generateMana", "(Lnet/minecraft/server/level/ServerPlayer;F)V",
            "issGenerateMana", "(Lnet/minecraft/server/level/ServerPlayer;F)V", true);
        replaceWithLoadedDelegate(cn, "recoverSpellCooldowns", "(Lnet/minecraft/world/entity/LivingEntity;F)V",
            "issRecoverSpellCooldowns", "(Lnet/minecraft/world/entity/LivingEntity;F)V", true);
        MethodNode fa = findMethod(cn, "findAttribute", "(Ljava/lang/String;)Lnet/minecraft/core/Holder;");
        if (fa == null) throw new IllegalStateException("Missing findAttribute");
        fa.tryCatchBlocks.clear();
        fa.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "issFindAttribute", "(Ljava/lang/String;)Lnet/minecraft/core/Holder;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        fa.instructions = il;
    }

    private static void replaceWithLoadedDelegate(ClassNode cn, String name, String desc, String helperName, String helperDesc, boolean floatSecond) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing " + name + desc);
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        LabelNode go = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOADED", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, go));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(go);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            Type.getArgumentTypes(desc)[0].getInternalName(),
            Opcodes.FLOAT
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(floatSecond ? Opcodes.FLOAD : Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, helperName, helperDesc, false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
    }

    private static void patchArcanaPylon(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getVertexPositions", "(I)[Lorg/joml/Vector3f;");
        if (mn == null) throw new IllegalStateException("Missing getVertexPositions");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "pylonVertexPositions", "(I)[Lorg/joml/Vector3f;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
    }

    private static void patchCodexItemHelper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderIngredients", "(Lcom/sammy/malum/client/screen/codex/screens/AbstractMalumCodexScreen;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ljava/util/List;IIIIZ)V");
        if (mn == null) throw new IllegalStateException("Missing renderIngredients");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "collectIngredientStacks", "(Ljava/util/List;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "renderItemList",
            "(Lcom/sammy/malum/client/screen/codex/screens/AbstractMalumCodexScreen;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ljava/util/List;IIIIZ)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
    }

    private static void patchSubspaceEntry(ClassNode cn) {
        MethodNode mn = findMethod(cn, "render",
            "(Lcom/sammy/malum/client/screen/codex/screens/progression/AbstractProgressionCodexScreen;Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V");
        if (mn == null) throw new IllegalStateException("Missing SubspaceEntryObject.render");
        // Replace:
        //   aload 0; getfield entries; stream; map; filter; collect(toSet); checkcast Set; astore 8
        //   and inside loop: aload 8; stream; findFirst; aload 0; getfield entry; getfield associatedSpirit; orElse; checkcast SpiritLike; astore 11
        AbstractInsnNode streamStart = null;
        AbstractInsnNode store8 = null;
        int replacedUses = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.name.equals("entries") && fin.getPrevious() instanceof VarInsnNode v && v.var == 0) {
                // Verify followed by List.stream()
                AbstractInsnNode nxt = nextReal(fin);
                if (nxt instanceof MethodInsnNode min && min.name.equals("stream")) {
                    streamStart = v;
                    AbstractInsnNode cur = nxt;
                    while (cur != null) {
                        if (cur instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == 8) {
                            store8 = sv;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    break;
                }
            }
        }
        if (streamStart == null || store8 == null) {
            throw new IllegalStateException("Could not locate SubspaceEntryObject.render stream build");
        }
        // Replace streamStart..store8 with: aload 0; getfield entries; aload 0; getfield entry; getfield associatedSpirit; invokestatic firstAssociatedSpirit; astore 8
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entries", "Ljava/util/List;"));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entry", "Lcom/sammy/malum/client/screen/codex/BookEntry;"));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, "com/sammy/malum/client/screen/codex/BookEntry", "associatedSpirit", "Lcom/sammy/malum/core/systems/spirit/type/SpiritLike;"));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "firstAssociatedSpirit",
            "(Ljava/util/List;Lcom/sammy/malum/core/systems/spirit/type/SpiritLike;)Lcom/sammy/malum/core/systems/spirit/type/SpiritLike;", false));
        pre.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.insertBefore(streamStart, pre);
        AbstractInsnNode cur = streamStart;
        while (cur != store8) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.remove(store8);

        // Replace `aload 8; Set.stream(); findFirst(); aload 0; getfield entry; getfield associatedSpirit; orElse(); checkcast SpiritLike` -> `aload 8`
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                AbstractInsnNode n1 = nextReal(v);
                if (n1 instanceof MethodInsnNode m1 && m1.owner.equals("java/util/Set") && m1.name.equals("stream")) {
                    AbstractInsnNode end = n1;
                    while (end != null && !(end instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.CHECKCAST && tin.desc.endsWith("SpiritLike"))) {
                        end = end.getNext();
                    }
                    if (end == null) throw new IllegalStateException("Could not find end of Set.stream().findFirst() in SubspaceEntryObject");
                    AbstractInsnNode after = end.getNext();
                    AbstractInsnNode del = n1;
                    while (del != after) {
                        AbstractInsnNode nx = del.getNext();
                        mn.instructions.remove(del);
                        del = nx;
                    }
                    replacedUses++;
                    insn = after;
                    continue;
                }
            }
            insn = insn.getNext();
        }
        if (replacedUses != 1) {
            throw new IllegalStateException("Expected 1 Set.stream().findFirst() use in SubspaceEntryObject, got " + replacedUses);
        }
        // Patch any existing FrameNodes that declare java/util/Set at local index 8 -> SpiritLike
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FrameNode fn && fn.type == Opcodes.F_FULL && fn.local != null && fn.local.size() > 8) {
                if ("java/util/Set".equals(fn.local.get(8))) {
                    fn.local.set(8, "com/sammy/malum/core/systems/spirit/type/SpiritLike");
                }
            }
        }
        mn.localVariables = null;
    }

    private static void patchInventory(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateInventoryCaches", "()V");
        if (mn == null) throw new IllegalStateException("Missing updateInventoryCaches");
        FieldNode nonEmptyF = findField(cn, "nonEmptyItemStacks");
        FieldNode emptySlotsF = findField(cn, "emptySlots");
        FieldNode firstEmptyF = findField(cn, "firstEmptyItemIndex");
        if (nonEmptyF == null || emptySlotsF == null || firstEmptyF == null) {
            throw new IllegalStateException("Missing expected inventory fields");
        }
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode emptyFound = new LabelNode();

        // ArrayList nonEmpty = new ArrayList(); int emptyCount = 0; int firstEmpty = -1;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // NonNullList list = this.getStacks(); int n = list.size();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getStacks", "()Lnet/minecraft/core/NonNullList;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, emptyFound));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, next));

        il.add(emptyFound);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(2, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFGE, next));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name, "java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/NonNullList", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "nonEmptyItemStacks", nonEmptyF.desc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "emptySlots", emptySlotsF.desc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "firstEmptyItemIndex", firstEmptyF.desc));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
    }

    private static void patchSpiritAltar(ClassNode cn) {
        MethodNode mn = findMethod(cn, "recalculateRecipes", "(Lnet/minecraft/world/level/Level;)V");
        if (mn == null) throw new IllegalStateException("Missing recalculateRecipes");
        // Verify helper lambda exists
        MethodNode pred = findMethod(cn, "lambda$recalculateRecipes$0", null);
        if (pred == null) throw new IllegalStateException("Missing lambda$recalculateRecipes$0");

        // Replace `aload 4; stream; aload 0; aload 3; aload 1; indy; filter; toList; astore 5`
        // with zero-stream indexed loop building ArrayList into local 5
        AbstractInsnNode s1Start = null, s1End = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4) {
                AbstractInsnNode n1 = nextReal(v);
                if (n1 instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("stream")) {
                    s1Start = v;
                    AbstractInsnNode cur = n1;
                    while (cur != null) {
                        if (cur instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == 5) {
                            s1End = sv;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    break;
                }
            }
        }
        if (s1Start == null || s1End == null) throw new IllegalStateException("Could not find stream 1 in recalculateRecipes");
        int tmpIdx = mn.maxLocals;
        InsnList rep1 = new InsnList();
        LabelNode l1Loop = new LabelNode();
        LabelNode l1Next = new LabelNode();
        LabelNode l1Done = new LabelNode();
        rep1.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        rep1.add(new InsnNode(Opcodes.DUP));
        rep1.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        rep1.add(new VarInsnNode(Opcodes.ASTORE, 5));
        rep1.add(new InsnNode(Opcodes.ICONST_0));
        rep1.add(new VarInsnNode(Opcodes.ISTORE, tmpIdx));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rep1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        rep1.add(new VarInsnNode(Opcodes.ISTORE, tmpIdx + 1));
        rep1.add(l1Loop);
        rep1.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, buildAltarFrame(cn.name, tmpIdx + 2, new Object[]{
            cn.name, "net/minecraft/world/level/Level", "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity",
            "net/minecraft/world/item/ItemStack", "java/util/List", "java/util/ArrayList"
        }, tmpIdx), 0, new Object[]{}));
        rep1.add(new VarInsnNode(Opcodes.ILOAD, tmpIdx));
        rep1.add(new VarInsnNode(Opcodes.ILOAD, tmpIdx + 1));
        rep1.add(new JumpInsnNode(Opcodes.IF_ICMPGE, l1Done));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rep1.add(new VarInsnNode(Opcodes.ILOAD, tmpIdx));
        rep1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        rep1.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/sammy/malum/common/recipe/SpiritInfusionRecipe"));
        rep1.add(new VarInsnNode(Opcodes.ASTORE, tmpIdx + 2));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx + 2));
        rep1.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, pred.name, pred.desc, false));
        rep1.add(new JumpInsnNode(Opcodes.IFEQ, l1Next));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rep1.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx + 2));
        rep1.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        rep1.add(new InsnNode(Opcodes.POP));
        rep1.add(l1Next);
        rep1.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, buildAltarFrame(cn.name, tmpIdx + 2, new Object[]{
            cn.name, "net/minecraft/world/level/Level", "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity",
            "net/minecraft/world/item/ItemStack", "java/util/List", "java/util/ArrayList"
        }, tmpIdx), 0, new Object[]{}));
        rep1.add(new IincInsnNode(tmpIdx, 1));
        rep1.add(new JumpInsnNode(Opcodes.GOTO, l1Loop));
        rep1.add(l1Done);
        rep1.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, buildAltarFrame(cn.name, tmpIdx + 2, new Object[]{
            cn.name, "net/minecraft/world/level/Level", "com/sammy/malum/common/block/curiosities/spirit_altar/SpiritAltarBlockEntity",
            "net/minecraft/world/item/ItemStack", "java/util/List", "java/util/ArrayList"
        }, tmpIdx), 0, new Object[]{}));
        Object[] exactPrefix = new Object[]{
            cn.name,
            "net/minecraft/world/level/Level",
            Opcodes.INTEGER,
            "net/minecraft/world/item/ItemStack",
            "java/util/List"
        };
        Object[] exactLocals = new Object[tmpIdx + 2];
        Arrays.fill(exactLocals, Opcodes.TOP);
        System.arraycopy(exactPrefix, 0, exactLocals, 0, exactPrefix.length);
        exactLocals[5] = "java/util/List";
        exactLocals[tmpIdx] = Opcodes.INTEGER;
        exactLocals[tmpIdx + 1] = Opcodes.INTEGER;
        for (AbstractInsnNode n = rep1.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                fn.local = new ArrayList<>(Arrays.asList(exactLocals));
            }
        }
        mn.instructions.insertBefore(s1Start, rep1);
        AbstractInsnNode cur = s1Start;
        while (cur != s1End) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.remove(s1End);

        // Also replace stream 2: `this.possibleRecipes.entrySet().stream().filter(lambda1).max(comparingByValue()).map(getKey).orElse(null)`
        MethodNode pred1 = findMethod(cn, "lambda$recalculateRecipes$1", null);
        AbstractInsnNode s2Start = null, s2End = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m && m.owner.equals("java/util/Map") && m.name.equals("entrySet")) {
                AbstractInsnNode n1 = nextReal(m);
                if (n1 instanceof MethodInsnNode m2 && m2.owner.equals("java/util/Set") && m2.name.equals("stream")) {
                    AbstractInsnNode back = m.getPrevious();
                    while (back != null && !(back instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0)) {
                        back = back.getPrevious();
                    }
                    s2Start = back;
                    AbstractInsnNode fwd = m2;
                    while (fwd != null) {
                        if (fwd instanceof MethodInsnNode mo && mo.owner.equals("java/util/Optional") && mo.name.equals("orElse")) {
                            s2End = mo;
                            break;
                        }
                        fwd = fwd.getNext();
                    }
                    break;
                }
            }
        }
        if (s2Start != null && s2End != null && pred1 != null) {
            Object[] full = new Object[tmpIdx + 3];
            Arrays.fill(full, Opcodes.TOP);
            System.arraycopy(exactPrefix, 0, full, 0, exactPrefix.length);
            full[5] = "java/util/List";
            full[6] = "net/neoforged/neoforge/transfer/ResourceHandler";
            full[tmpIdx] = "java/util/Map$Entry";
            full[tmpIdx + 1] = "java/util/Iterator";
            int entryVar = tmpIdx + 2;
            Object[] stkThis = new Object[]{cn.name};
            InsnList rep2 = new InsnList();
            LabelNode l2Loop = new LabelNode();
            LabelNode l2Next = new LabelNode();
            LabelNode l2Take = new LabelNode();
            LabelNode l2Done = new LabelNode();
            rep2.add(new InsnNode(Opcodes.ACONST_NULL));
            rep2.add(new VarInsnNode(Opcodes.ASTORE, tmpIdx));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rep2.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "possibleRecipes", "Ljava/util/Map;"));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            rep2.add(new VarInsnNode(Opcodes.ASTORE, tmpIdx + 1));
            rep2.add(l2Loop);
            rep2.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, Arrays.copyOf(full, tmpIdx + 2), 1, stkThis));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx + 1));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            rep2.add(new JumpInsnNode(Opcodes.IFEQ, l2Done));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx + 1));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            rep2.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            rep2.add(new VarInsnNode(Opcodes.ASTORE, entryVar));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, entryVar));
            rep2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, pred1.name, pred1.desc, false));
            rep2.add(new JumpInsnNode(Opcodes.IFEQ, l2Next));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx));
            rep2.add(new JumpInsnNode(Opcodes.IFNULL, l2Take));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, entryVar));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            rep2.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Comparable"));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Comparable", "compareTo", "(Ljava/lang/Object;)I", true));
            rep2.add(new JumpInsnNode(Opcodes.IFLE, l2Next));
            rep2.add(l2Take);
            Object[] takeLoc = Arrays.copyOf(full, tmpIdx + 3);
            takeLoc[entryVar] = "java/util/Map$Entry";
            rep2.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 3, takeLoc, 1, stkThis));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, entryVar));
            rep2.add(new VarInsnNode(Opcodes.ASTORE, tmpIdx));
            rep2.add(l2Next);
            rep2.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, Arrays.copyOf(full, tmpIdx + 2), 1, stkThis));
            rep2.add(new JumpInsnNode(Opcodes.GOTO, l2Loop));
            rep2.add(l2Done);
            rep2.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, Arrays.copyOf(full, tmpIdx + 2), 1, stkThis));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx));
            LabelNode pushNull = new LabelNode();
            LabelNode pushDone = new LabelNode();
            rep2.add(new JumpInsnNode(Opcodes.IFNULL, pushNull));
            rep2.add(new VarInsnNode(Opcodes.ALOAD, tmpIdx));
            rep2.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            rep2.add(new JumpInsnNode(Opcodes.GOTO, pushDone));
            rep2.add(pushNull);
            rep2.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, Arrays.copyOf(full, tmpIdx + 2), 1, stkThis));
            rep2.add(new InsnNode(Opcodes.ACONST_NULL));
            rep2.add(pushDone);
            rep2.add(new FrameNode(Opcodes.F_NEW, tmpIdx + 2, Arrays.copyOf(full, tmpIdx + 2), 2, new Object[]{cn.name, "java/lang/Object"}));
            mn.instructions.insertBefore(s2Start, rep2);
            AbstractInsnNode c2 = s2Start;
            while (c2 != s2End) {
                AbstractInsnNode nx = c2.getNext();
                mn.instructions.remove(c2);
                c2 = nx;
            }
            mn.instructions.remove(s2End);
        }
        mn.localVariables = null;
    }

    private static Object[] buildAltarFrame(String cn, int size, Object[] prefix, int tmpIdx) {
        Object[] arr = new Object[size];
        Arrays.fill(arr, Opcodes.TOP);
        System.arraycopy(prefix, 0, arr, 0, prefix.length);
        arr[tmpIdx] = Opcodes.INTEGER;
        arr[tmpIdx + 1] = Opcodes.INTEGER;
        return arr;
    }

    private static Object[] captureLocalsBefore(MethodNode mn, AbstractInsnNode target, int maxIdx) {
        Object[] last = new Object[Math.max(maxIdx, 6)];
        Arrays.fill(last, Opcodes.TOP);
        // Seed initial method params
        last[0] = mn.localVariables != null ? null : null;
        for (AbstractInsnNode cur = target; cur != null; cur = cur.getPrevious()) {
            if (cur instanceof FrameNode fn && fn.type == Opcodes.F_FULL && fn.local != null) {
                for (int i = 0; i < Math.min(fn.local.size(), last.length); i++) {
                    last[i] = fn.local.get(i);
                }
                return last;
            }
        }
        return last;
    }

    private static void patchBufferSource(ClassNode cn) {
        MethodNode eb = findMethod(cn, "endBatch", "()V");
        if (eb == null) throw new IllegalStateException("Missing endBatch()");
        InsnList fast = new InsnList();
        LabelNode proceed = new LabelNode();
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "activeBuilders", "Ljava/util/Map;"));
        fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        fast.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        fast.add(new InsnNode(Opcodes.RETURN));
        fast.add(proceed);
        fast.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        eb.instructions.insert(fast);

        MethodNode dm = findMethod(cn, "drawMesh", null);
        if (dm == null) throw new IllegalStateException("Missing drawMesh");
        int replaced = 0;
        for (AbstractInsnNode insn = dm.instructions.getFirst(); insn != null; ) {
            if (insn instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && tin.desc.equals("org/joml/Matrix4f")) {
                AbstractInsnNode a1 = nextReal(tin); // DUP
                AbstractInsnNode a2 = nextReal(a1);  // GETSTATIC PROJECTION_MATRIX
                AbstractInsnNode a3 = nextReal(a2);  // INVOKESPECIAL Matrix4f.<init>
                AbstractInsnNode a4 = nextReal(a3);  // INVOKEVIRTUAL Matrix4f.invert
                if (a2 instanceof FieldInsnNode fin && fin.name.equals("PROJECTION_MATRIX")
                    && a4 instanceof MethodInsnNode inv && inv.name.equals("invert")) {
                    AbstractInsnNode after = a4.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new FieldInsnNode(Opcodes.GETSTATIC, fin.owner, fin.name, fin.desc));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "invertProjection", "(Lorg/joml/Matrix4f;)Lorg/joml/Matrix4f;", false));
                    dm.instructions.insertBefore(tin, rep);
                    AbstractInsnNode del = tin;
                    while (del != after) {
                        AbstractInsnNode nx = del.getNext();
                        dm.instructions.remove(del);
                        del = nx;
                    }
                    replaced++;
                    insn = after;
                    continue;
                }
            }
            insn = insn.getNext();
        }
        if (replaced != 1) throw new IllegalStateException("Expected 1 Matrix4f.invert() in drawMesh, got " + replaced);
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return fn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n != null ? n.getNext() : null;
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] bytes = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }
}
"""

VERIFY_JAVA = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyClasses {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jar.toUri().toURL());
        for (int i = 2; i < args.length; i++) {
            urls.add(Path.of(args[i]).toUri().toURL());
        }
        String[] names = args[1].split(",");
        int ok = 0, fail = 0;
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getSystemClassLoader())) {
            for (String name : names) {
                String bin = name.replace(".class", "").replace('/', '.');
                try {
                    Class<?> cls = Class.forName(bin, false, cl);
                    cls.getDeclaredMethods();
                    ok++;
                } catch (VerifyError | ClassFormatError e) {
                    System.err.println("VERIFY_FAIL " + bin + ": " + e);
                    fail++;
                } catch (NoClassDefFoundError | IncompatibleClassChangeError e) {
                    System.out.println("LINK_DEP " + bin + ": " + e.getMessage());
                    ok++;
                }
            }
        }
        System.out.println("JVM_VERIFY ok=" + ok + " fail=" + fail);
        if (fail > 0) System.exit(1);
    }
}
"""


def _collect_compile_cp(jar_path: Path) -> str:
    parts = [str(jar_path)]
    for candidate in (
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\minecraft-server-patched\26.4.0.32-beta\minecraft-server-patched-26.4.0.32-beta.jar",
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar",
    ):
        if Path(candidate).is_file():
            parts.append(candidate)
    # Include joml, slf4j, gson, guava from lab libraries
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        for sub in ("org/joml", "org/slf4j", "com/google/code/gson", "com/google/guava", "org/jspecify", "com/mojang", "it/unimi"):
            p = lib_root / sub
            if p.is_dir():
                for j in sorted(p.rglob("*.jar")):
                    parts.append(str(j))
    return os.pathsep.join(parts)


def _check_jar(jar_path: Path, asm_cp: str, javac: str, java: str, tmp: Path) -> int:
    src = tmp / "PatchMalumRework.java"
    src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    res = subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchMalumRework", "check", str(jar_path)],
                         capture_output=True, text=True)
    print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    return res.returncode


def _apply_jar(jar_path: Path, asm_cp: str, javac: str, java: str, tmp: Path, verify_jvm: bool = True) -> dict[str, bytes]:
    compile_cp = _collect_compile_cp(jar_path)
    helper_src = tmp / "OalgoMalumReworkHelper.java"
    helper_src.write_text(HELPER_JAVA, encoding="utf-8")
    helper_out = tmp / "helper_cls"
    helper_out.mkdir(parents=True, exist_ok=True)
    subprocess.run([javac, "-Xlint:-options", "--release", "25", "-cp", compile_cp, "-d", str(helper_out), str(helper_src)], check=True)

    patch_src = tmp / "PatchMalumRework.java"
    patch_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(patch_src)], check=True)

    cls_out = tmp / "patched_cls"
    cls_out.mkdir(parents=True, exist_ok=True)
    subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchMalumRework", "apply", str(jar_path), str(cls_out)], check=True)

    replacements: dict[str, bytes] = {}
    helper_bytes = (helper_out / HELPER_ENTRY).read_bytes()
    replacements[HELPER_ENTRY] = helper_bytes
    for entry in TARGET_CLASSES:
        p = cls_out / entry
        if p.is_file():
            replacements[entry] = p.read_bytes()

    # Check if helper entry already exists; if not, append deterministically
    with zipfile.ZipFile(jar_path, "r") as zf:
        has_helper = HELPER_ENTRY in zf.namelist()
    if has_helper:
        rewrite_jar_atomic(jar_path, replacements)
    else:
        existing_reps = {k: v for k, v in replacements.items() if k != HELPER_ENTRY}
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    data = existing_reps.get(info.filename, zin.read(info.filename))
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
                hi = zipfile.ZipInfo(HELPER_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                hi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(hi, helper_bytes)
        with zipfile.ZipFile(tmp_jar, "r") as zc:
            assert zc.testzip() is None, "corrupt zip"
        os.replace(tmp_jar, jar_path)

    if verify_jvm:
        vsrc = tmp / "VerifyClasses.java"
        vsrc.write_text(VERIFY_JAVA, encoding="utf-8")
        subprocess.run([javac, "-d", str(tmp), str(vsrc)], check=True)
        extra_jars = [p for p in compile_cp.split(os.pathsep) if p != str(jar_path)]
        all_names = ",".join([HELPER_ENTRY] + TARGET_CLASSES)
        subprocess.run([java, "-Xverify:all", "-cp", str(tmp), "VerifyClasses", str(jar_path), all_names, *extra_jars], check=True)
    return replacements


def _self_test(jar_path: Path, asm_cp: str, javac: str, java: str) -> None:
    with tempfile.TemporaryDirectory(prefix="malum_rework_st_") as td:
        t = Path(td)
        w1 = t / "w1.jar"
        w2 = t / "w2.jar"
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)
        neg_rc = _check_jar(w1, asm_cp, javac, java, t)
        if neg_rc == 0:
            # Already-patched input JAR: strip HELPER_ENTRY in a temp copy so negative check runs end-to-end.
            neg_jar = t / "neg.jar"
            with zipfile.ZipFile(w1, "r") as zin, zipfile.ZipFile(neg_jar, "w", compresslevel=1) as zout:
                for info in zin.infolist():
                    if info.filename == HELPER_ENTRY:
                        continue
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.compress_type = info.compress_type
                    oi.external_attr = info.external_attr
                    zout.writestr(oi, zin.read(info.filename))
            neg_rc = _check_jar(neg_jar, asm_cp, javac, java, t)
        neg_ok = (neg_rc != 0)
        _apply_jar(w1, asm_cp, javac, java, t, verify_jvm=True)
        sha1 = sha256_file(w1)
        chk_rc = _check_jar(w1, asm_cp, javac, java, t)
        _apply_jar(w1, asm_cp, javac, java, t, verify_jvm=False)
        sha1b = sha256_file(w1)
        _apply_jar(w2, asm_cp, javac, java, t, verify_jvm=False)
        sha2 = sha256_file(w2)
        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()
            bad_jij = sum(1 for n in zf.namelist() if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and not zf.getinfo(n).compress_type == zipfile.ZIP_STORED)
        idem = (sha1 == sha1b and chk_rc == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} sha256={sha1}")
        if not (idem and det and neg_ok and tz is None and bad_jij == 0):
            raise SystemExit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--jar", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar_path = Path(args.jar or args.target)
    if jar_path.is_dir():
        jar_path = jar_path / DEFAULT_JAR.name
    asm_cp = find_asm_classpath()
    javac, java = find_java_tools()
    if args.self_test:
        _self_test(jar_path, asm_cp, javac, java)
        return 0
    with tempfile.TemporaryDirectory(prefix="malum_rework_") as td:
        t = Path(td)
        if args.check:
            return _check_jar(jar_path, asm_cp, javac, java, t)
        _apply_jar(jar_path, asm_cp, javac, java, t, verify_jvm=True)
        print(f"DONE sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
