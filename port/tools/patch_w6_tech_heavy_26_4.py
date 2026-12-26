#!/usr/bin/env python3
"""Wave 6 (MC 26.4 / NeoForge 26.4.0.32-beta) heavy-tech & crafting suite patcher.

Deterministic, idempotent --apply / --check OW2 ASM 9.x patcher covering 5 JARs
(FramedBlocks-12.0.0.jar passed static + runtime audit cleanly and is untouched):
  1. EnderIO-Suite-26.4.jar (3 classes)
     - com/enderio/enderio/compat/jei/EnderIOJEIRecipes:
       Initialize RECIPE_MAP = RecipeMap.EMPTY in <clinit>, mark RECIPE_MAP volatile,
       back KNOWN_TYPES with ConcurrentHashMap.newKeySet(), and null-guard RECIPE_MAP
       reads/writes against RecipesReceivedEvent races with JEI-AsyncStart.
     - com/enderio/enderio/compat/jei_machines_to_merge/MachineJEIRecipes:
       Mark RECIPE_MAP volatile, back KNOWN_TYPES with ConcurrentHashMap.newKeySet(),
       and null-guard RecipesReceivedEvent.getRecipeMap().
     - com/enderio/enderio/foundation/network/MachinePayloadHandler$Server:
       Guard ServerboundCycleIOConfigPacket (playToServer) with level.isLoaded(pos)
       so arbitrary BlockPos values cannot force-load unloaded chunks on the server
       thread (without adding a reach cap that would break remote Enderface access).
  2. oritech-2.0.0-exp18.jar (9 classes, all verified playToServer handlers)
     - RedstoneAddonBlockEntity.receiveOnServer:
       Guard level.isLoaded(pos) AND bounds-check targetMode against
       RedstoneMode.values().length (prevents ArrayIndexOutOfBoundsException).
     - ExpandableEnergyStorageBlockEntity.handleLimitPacket,
       MachineBlockEntity.receiveCycleModePacket,
       InventoryProxyAddonBlockEntity.receiveSlotSelection,
       ItemFilterBlockEntity.handleClientUpdate,
       TaintedRefineryBlockEntity.handleTankPacket,
       StabilizedEnchanterBlockEntity.receiveEnchantmentSelection,
       AddonSplicerBlockEntity.onPlayerUse,
       NuclearReactorControllerBlockEntity.handleGuiUpdate,
       NuclearReactorControllerBlockEntity.handleWarningThresholdPacket:
       Guard each handler with player != null && level != null && pos != null &&
       level.isLoaded(pos) via untouched private static synthetic oalgo$<name>Impl
       rename + thin wrapper (avoids StackMapFrame issues on existing methods).
  3. FastWorkbench-NeoForge-26.4.jar (1 class)
     - dev/shadowsoffire/fastbench/util/SlotUpdateManager:
       In serverTick, snapshot UPDATES values and clear() BEFORE running callbacks
       (prevents re-entrant ConcurrentModificationException on IdentityHashMap and
       prevents a throwing callback from permanently sticking in UPDATES and crashing
       every server tick). In lambda$queueSlotUpdate$0, skip removed players and
       prefer player.level() when it is a ServerLevel (handles dimension switches).
  4. ImmersiveEngineering-Suite-26.4.jar (2 classes)
     - blusunrize/immersiveengineering/api/crafting/cache/CachedRecipeList:
       Mark clientRecipeMap and reloadCount volatile for JEI-AsyncStart visibility.
     - com/immersiveconvergence/api/crafting/ICCachedRecipeList:
       Mark clientRecipeMap and reloadCount volatile for JEI-AsyncStart visibility.
  5. pneumaticcraft-repressurized-8.2.25+mc26.4.jar (1 class)
     - me/desht/pneumaticcraft/common/recipes/PneumaticCraftRecipeType:
       Mark clientRecipeMap volatile for JEI-AsyncStart visibility.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_FULL FrameNodes, CheckClassAdapter + BasicVerifier verification,
STORED nested-jar preservation (size, compressedSize, CRC32), atomic replace,
and testzip().

Usage:
  py port/tools/patch_w6_tech_heavy_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_w6_tech_heavy_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]

Exit codes:
  0  patched / already patched
  1  unpatched (--check)
  2  error
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    verify_zip_integrity,
)

EIO_JAR = "EnderIO-Suite-26.4.jar"
ORI_JAR = "oritech-2.0.0-exp18.jar"
FW_JAR = "FastWorkbench-NeoForge-26.4.jar"
IE_JAR = "ImmersiveEngineering-Suite-26.4.jar"
PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"

TARGET_JARS = (EIO_JAR, ORI_JAR, FW_JAR, IE_JAR, PNC_JAR)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W6TechHeavyPatcher {
    private static final String EIO_JAR = "EnderIO-Suite-26.4.jar";
    private static final String ORI_JAR = "oritech-2.0.0-exp18.jar";
    private static final String FW_JAR = "FastWorkbench-NeoForge-26.4.jar";
    private static final String IE_JAR = "ImmersiveEngineering-Suite-26.4.jar";
    private static final String PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar";

    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String RECIPE_MAP_DESC = "L" + RECIPE_MAP + ";";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String IPAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String KEYSET_DESC = "Ljava/util/concurrent/ConcurrentHashMap$KeySetView;";

    private static final String HELPER_IS_LOADED = "oalgo$isPosLoaded";
    private static final String HELPER_IS_LOADED_DESC = "(L" + IPAYLOAD_CTX + ";L" + BLOCK_POS + ";)Z";

    private static final String HELPER_SAFE_MAP = "oalgo$nonNullRecipeMap";
    private static final String HELPER_SAFE_MAP_DESC = "(" + RECIPE_MAP_DESC + ")" + RECIPE_MAP_DESC;

    private record OriHandlerSpec(
            String className,
            String methodName,
            String methodDesc,
            String packetClass,
            String posGetter,
            boolean boundsCheckRedstoneMode
    ) {}

    private static final List<OriHandlerSpec> ORI_SPECS = List.of(
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/addons/RedstoneAddonBlockEntity",
                    "receiveOnServer",
                    "(Lrearth/oritech/block/entity/addons/RedstoneAddonBlockEntity$RedstoneAddonServerUpdate;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/addons/RedstoneAddonBlockEntity$RedstoneAddonServerUpdate",
                    "position",
                    true
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/base/entity/ExpandableEnergyStorageBlockEntity",
                    "handleLimitPacket",
                    "(Lrearth/oritech/block/base/entity/ExpandableEnergyStorageBlockEntity$StorageLimitPacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/base/entity/ExpandableEnergyStorageBlockEntity$StorageLimitPacket",
                    "position",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/base/entity/MachineBlockEntity",
                    "receiveCycleModePacket",
                    "(Lrearth/oritech/block/base/entity/MachineBlockEntity$InventoryInputModeSelectorPacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/base/entity/MachineBlockEntity$InventoryInputModeSelectorPacket",
                    "position",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/addons/InventoryProxyAddonBlockEntity",
                    "receiveSlotSelection",
                    "(Lrearth/oritech/block/entity/addons/InventoryProxyAddonBlockEntity$InventoryProxySlotSelectorPacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/addons/InventoryProxyAddonBlockEntity$InventoryProxySlotSelectorPacket",
                    "position",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity",
                    "handleClientUpdate",
                    "(Lrearth/oritech/block/entity/pipes/ItemFilterBlockEntity$ItemFilterPayload;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity$ItemFilterPayload",
                    "pos",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/processing/TaintedRefineryBlockEntity",
                    "handleTankPacket",
                    "(Lrearth/oritech/block/entity/processing/TaintedRefineryBlockEntity$RefineryTankSelectorPacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/processing/TaintedRefineryBlockEntity$RefineryTankSelectorPacket",
                    "position",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/arcane/StabilizedEnchanterBlockEntity",
                    "receiveEnchantmentSelection",
                    "(Lrearth/oritech/block/entity/arcane/StabilizedEnchanterBlockEntity$SelectEnchantingPacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/arcane/StabilizedEnchanterBlockEntity$SelectEnchantingPacket",
                    "self",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/interaction/AddonSplicerBlockEntity",
                    "onPlayerUse",
                    "(Lrearth/oritech/block/entity/interaction/AddonSplicerBlockEntity$AddonSplicerPlayerUsePacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/interaction/AddonSplicerBlockEntity$AddonSplicerPlayerUsePacket",
                    "pos",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity",
                    "handleGuiUpdate",
                    "(Lrearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity$GuiUpdatePacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity$GuiUpdatePacket",
                    "position",
                    false
            ),
            new OriHandlerSpec(
                    "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity",
                    "handleWarningThresholdPacket",
                    "(Lrearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity$WarningThresholdPacket;L" + IPAYLOAD_CTX + ";)V",
                    "rearth/oritech/block/entity/reactor/NuclearReactorControllerBlockEntity$WarningThresholdPacket",
                    "position",
                    false
            )
    );

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), 0);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(check.name, mn);
            } catch (Throwable t) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + t.getMessage(), t);
            }
        }
        String checkText = sw.toString();
        if (!checkText.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter output for " + check.name + ":\n" + checkText);
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return fn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase();
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static MethodNode makeNonNullRecipeMapHelper() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_SAFE_MAP, HELPER_SAFE_MAP_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode lEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RECIPE_MAP}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_MAP, "EMPTY", RECIPE_MAP_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxLocals = 1;
        m.maxStack = 1;
        return m;
    }

    private static MethodNode buildIsPosLoadedHelper() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                HELPER_IS_LOADED, HELPER_IS_LOADED_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode lRetFalse0 = new LabelNode();
        LabelNode lRetFalseP = new LabelNode();
        LabelNode lRetFalseL = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse0));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IPAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalseP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalseL));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse0);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{IPAYLOAD_CTX, BLOCK_POS}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalseP);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{IPAYLOAD_CTX, BLOCK_POS, PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalseL);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{IPAYLOAD_CTX, BLOCK_POS, PLAYER, LEVEL}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        m.maxLocals = 4;
        m.maxStack = 2;
        return m;
    }

    private static boolean patchEnderIORecipesClass(ClassNode cn, boolean initInClinit) {
        FieldNode recipeMapField = findField(cn, "RECIPE_MAP", RECIPE_MAP_DESC);
        FieldNode knownTypesField = findField(cn, "KNOWN_TYPES", "Ljava/util/Set;");
        if (recipeMapField == null || knownTypesField == null) {
            throw new IllegalStateException("Missing RECIPE_MAP/KNOWN_TYPES in " + cn.name);
        }
        boolean changed = false;

        if ((recipeMapField.access & Opcodes.ACC_VOLATILE) == 0) {
            recipeMapField.access |= Opcodes.ACC_VOLATILE;
            changed = true;
        }
        if (!hasMethod(cn, HELPER_SAFE_MAP, HELPER_SAFE_MAP_DESC)) {
            cn.methods.add(makeNonNullRecipeMapHelper());
            changed = true;
        }

        // Replace new HashSet() with ConcurrentHashMap.newKeySet() in <clinit> and ensure RECIPE_MAP = EMPTY
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing <clinit> in " + cn.name);

        boolean clinitHasEmptyPut = false;
        boolean clinitHasHashSet = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("RECIPE_MAP")) {
                clinitHasEmptyPut = true;
            }
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")) {
                clinitHasHashSet = true;
            }
        }
        if (clinitHasHashSet) {
            AbstractInsnNode n = clinit.instructions.getFirst();
            while (n != null) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")) {
                    AbstractInsnNode n1 = ti.getNext();
                    AbstractInsnNode n2 = n1 == null ? null : n1.getNext();
                    if (n1 instanceof InsnNode dup && dup.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode init && init.getOpcode() == Opcodes.INVOKESPECIAL
                            && init.owner.equals("java/util/HashSet") && init.name.equals("<init>") && init.desc.equals("()V")) {
                        next = n2.getNext();
                        clinit.instructions.set(ti, new MethodInsnNode(Opcodes.INVOKESTATIC, CHM, "newKeySet", "()" + KEYSET_DESC, false));
                        clinit.instructions.remove(n1);
                        clinit.instructions.remove(n2);
                        changed = true;
                    } else {
                        throw new IllegalStateException("Unexpected HashSet init pattern in " + cn.name + ".<clinit>");
                    }
                }
                n = next;
            }
        }
        if (initInClinit && !clinitHasEmptyPut) {
            InsnList prepend = new InsnList();
            prepend.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_MAP, "EMPTY", RECIPE_MAP_DESC));
            prepend.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "RECIPE_MAP", RECIPE_MAP_DESC));
            clinit.instructions.insert(prepend);
            changed = true;
        }

        // Guard getRecipes(RecipesReceivedEvent) PUTSTATIC RECIPE_MAP via oalgo$nonNullRecipeMap
        MethodNode getRecipes = findMethod(cn, "getRecipes", "(Lnet/neoforged/neoforge/client/event/RecipesReceivedEvent;)V");
        if (getRecipes == null) throw new IllegalStateException("Missing getRecipes in " + cn.name);
        for (AbstractInsnNode n : getRecipes.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals("RECIPE_MAP")) {
                AbstractInsnNode prev = fi.getPrevious();
                if (!(prev instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals(HELPER_SAFE_MAP))) {
                    getRecipes.instructions.insertBefore(fi,
                            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_SAFE_MAP, HELPER_SAFE_MAP_DESC, false));
                    changed = true;
                }
            }
        }

        // Guard all GETSTATIC RECIPE_MAP reads in non-helper methods via oalgo$nonNullRecipeMap
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(HELPER_SAFE_MAP) || mn.name.equals("<clinit>") || mn.instructions == null) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals(cn.name) && fi.name.equals("RECIPE_MAP")) {
                    AbstractInsnNode next = fi.getNext();
                    if (!(next instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals(HELPER_SAFE_MAP))) {
                        mn.instructions.insert(fi,
                                new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_SAFE_MAP, HELPER_SAFE_MAP_DESC, false));
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    private static boolean patchEnderIOCycleIO(ClassNode cn) {
        String targetName = "lambda$handleCycleIOConfigPacket$0";
        String targetDesc = "(L" + IPAYLOAD_CTX + ";Lcom/enderio/enderio/foundation/network/packets/ServerboundCycleIOConfigPacket;)V";
        String implName = "oalgo$handleCycleIOConfigPacketImpl";
        if (hasMethod(cn, implName, targetDesc) && hasMethod(cn, HELPER_IS_LOADED, HELPER_IS_LOADED_DESC)) {
            return false;
        }
        MethodNode orig = findMethod(cn, targetName, targetDesc);
        if (orig == null) throw new IllegalStateException("Missing " + targetName + " in " + cn.name);

        if (!hasMethod(cn, HELPER_IS_LOADED, HELPER_IS_LOADED_DESC)) {
            cn.methods.add(buildIsPosLoadedHelper());
        }
        int origAccess = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, targetName, targetDesc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        String pkt = "com/enderio/enderio/foundation/network/packets/ServerboundCycleIOConfigPacket";
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, pkt, "pos", "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_IS_LOADED, HELPER_IS_LOADED_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, targetDesc, false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{IPAYLOAD_CTX, pkt}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 2;
        wrap.maxStack = 2;
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchOritechHandler(ClassNode cn, OriHandlerSpec spec) {
        String implName = "oalgo$" + spec.methodName + "Impl";
        if (hasMethod(cn, implName, spec.methodDesc) && hasMethod(cn, HELPER_IS_LOADED, HELPER_IS_LOADED_DESC)) {
            return false;
        }
        MethodNode orig = findMethod(cn, spec.methodName, spec.methodDesc);
        if (orig == null) {
            throw new IllegalStateException("Missing " + cn.name + "." + spec.methodName + spec.methodDesc);
        }
        if (!hasMethod(cn, HELPER_IS_LOADED, HELPER_IS_LOADED_DESC)) {
            cn.methods.add(buildIsPosLoadedHelper());
        }
        int origAccess = orig.access;
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, spec.methodName, spec.methodDesc, orig.signature,
                orig.exceptions == null ? null : orig.exceptions.toArray(new String[0]));
        wrap.visibleAnnotations = orig.visibleAnnotations;
        wrap.invisibleAnnotations = orig.invisibleAnnotations;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;

        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spec.packetClass, spec.posGetter, "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_IS_LOADED, HELPER_IS_LOADED_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        if (spec.boundsCheckRedstoneMode) {
            String modeEnum = "rearth/oritech/block/entity/addons/RedstoneAddonBlockEntity$RedstoneMode";
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, spec.packetClass, "targetMode", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, modeEnum, "values", "()[L" + modeEnum + ";", false));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        }

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, spec.methodDesc, false));
        il.add(lRet);
        if (spec.boundsCheckRedstoneMode) {
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{spec.packetClass, IPAYLOAD_CTX}, 0, new Object[]{}));
            wrap.maxLocals = 3;
        } else {
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{spec.packetClass, IPAYLOAD_CTX}, 0, new Object[]{}));
            wrap.maxLocals = 2;
        }
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxStack = 2;
        cn.methods.add(wrap);
        return true;
    }

    private static boolean patchFastWorkbenchSlotUpdateManager(ClassNode cn) {
        String tickDesc = "(Lnet/neoforged/neoforge/event/tick/ServerTickEvent$Post;)V";
        String lambdaName = "lambda$queueSlotUpdate$0";
        String lambdaDesc = "(L" + SERVER_LEVEL + ";L" + PLAYER + ";Ldev/shadowsoffire/fastbench/util/CraftingInventoryExt;Lnet/minecraft/world/inventory/ResultContainer;)V";
        String lambdaImpl = "oalgo$queueSlotUpdateImpl";
        String helperDrain = "oalgo$drainUpdates";

        if (hasMethod(cn, helperDrain, "()V") && hasMethod(cn, lambdaImpl, lambdaDesc)) {
            return false;
        }
        boolean changed = false;

        if (!hasMethod(cn, helperDrain, "()V")) {
            MethodNode tick = findMethod(cn, "serverTick", tickDesc);
            if (tick == null) throw new IllegalStateException("Missing SlotUpdateManager.serverTick");

            // Add private static synthetic void oalgo$drainUpdates()
            MethodNode drain = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    helperDrain, "()V", null, null);
            InsnList dil = drain.instructions;
            LabelNode lDone = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lSkip = new LabelNode();

            // if (UPDATES.isEmpty()) return;
            dil.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "UPDATES", "Ljava/util/Map;"));
            dil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            dil.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            // List batch = new ArrayList(UPDATES.values());
            dil.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            dil.add(new InsnNode(Opcodes.DUP));
            dil.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "UPDATES", "Ljava/util/Map;"));
            dil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            dil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            dil.add(new VarInsnNode(Opcodes.ASTORE, 0));
            // UPDATES.clear();
            dil.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "UPDATES", "Ljava/util/Map;"));
            dil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            // for (int i = 0, n = batch.size(); i < n; i++) { Runnable r = (Runnable) batch.get(i); if (r != null) r.run(); }
            dil.add(new InsnNode(Opcodes.ICONST_0));
            dil.add(new VarInsnNode(Opcodes.ISTORE, 1));
            dil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            dil.add(new VarInsnNode(Opcodes.ISTORE, 2));
            dil.add(lLoop);
            dil.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            dil.add(new VarInsnNode(Opcodes.ILOAD, 1));
            dil.add(new VarInsnNode(Opcodes.ILOAD, 2));
            dil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            dil.add(new VarInsnNode(Opcodes.ALOAD, 0));
            dil.add(new VarInsnNode(Opcodes.ILOAD, 1));
            dil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            dil.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Runnable"));
            dil.add(new VarInsnNode(Opcodes.ASTORE, 3));
            dil.add(new VarInsnNode(Opcodes.ALOAD, 3));
            dil.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            dil.add(new VarInsnNode(Opcodes.ALOAD, 3));
            dil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
            dil.add(lSkip);
            dil.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/ArrayList", Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Runnable"}, 0, new Object[]{}));
            dil.add(new org.objectweb.asm.tree.IincInsnNode(1, 1));
            dil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            dil.add(lDone);
            dil.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
            dil.add(new InsnNode(Opcodes.RETURN));
            drain.maxLocals = 4;
            drain.maxStack = 3;
            cn.methods.add(drain);

            // Rewrite serverTick cleanly with snapshot drain (preserve annotations on wrapper!)
            int tickAccess = tick.access;
            var visAnns = tick.visibleAnnotations;
            var invisAnns = tick.invisibleAnnotations;
            cn.methods.remove(tick);

            MethodNode newTick = new MethodNode(tickAccess, "serverTick", tickDesc, null, null);
            newTick.visibleAnnotations = visAnns;
            newTick.invisibleAnnotations = invisAnns;
            InsnList til = newTick.instructions;
            LabelNode lRet = new LabelNode();
            til.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "serverTicks", "J"));
            til.add(new InsnNode(Opcodes.LCONST_1));
            til.add(new InsnNode(Opcodes.LADD));
            til.add(new InsnNode(Opcodes.DUP2));
            til.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "serverTicks", "J"));
            til.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/shadowsoffire/fastbench/FastBench", "gridUpdateInterval", "I"));
            til.add(new InsnNode(Opcodes.I2L));
            til.add(new InsnNode(Opcodes.LREM));
            til.add(new InsnNode(Opcodes.LCONST_0));
            til.add(new InsnNode(Opcodes.LCMP));
            til.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            til.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperDrain, "()V", false));
            til.add(lRet);
            til.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/neoforged/neoforge/event/tick/ServerTickEvent$Post"}, 0, new Object[]{}));
            til.add(new InsnNode(Opcodes.RETURN));
            newTick.maxLocals = 1;
            newTick.maxStack = 4;
            cn.methods.add(newTick);
            changed = true;
        }

        if (!hasMethod(cn, lambdaImpl, lambdaDesc)) {
            MethodNode lam = findMethod(cn, lambdaName, lambdaDesc);
            if (lam == null) throw new IllegalStateException("Missing SlotUpdateManager." + lambdaName);
            int lamAccess = lam.access;
            lam.name = lambdaImpl;
            lam.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(lamAccess, lambdaName, lambdaDesc, null, null);
            InsnList il = wrap.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lUseCaptured = new LabelNode();
            LabelNode lCall = new LabelNode();
            // if (player == null || player.isRemoved()) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isRemoved", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
            // Level cur = player.level(); ServerLevel sl = (cur instanceof ServerLevel) ? (ServerLevel) cur : captured;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lUseCaptured));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
            il.add(new JumpInsnNode(Opcodes.GOTO, lCall));
            il.add(lUseCaptured);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
                    SERVER_LEVEL, PLAYER, "dev/shadowsoffire/fastbench/util/CraftingInventoryExt",
                    "net/minecraft/world/inventory/ResultContainer", LEVEL}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(lCall);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
                    SERVER_LEVEL, PLAYER, "dev/shadowsoffire/fastbench/util/CraftingInventoryExt",
                    "net/minecraft/world/inventory/ResultContainer", LEVEL}, 1, new Object[]{SERVER_LEVEL}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, lambdaImpl, lambdaDesc, false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                    SERVER_LEVEL, PLAYER, "dev/shadowsoffire/fastbench/util/CraftingInventoryExt",
                    "net/minecraft/world/inventory/ResultContainer"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            wrap.maxLocals = 5;
            wrap.maxStack = 4;
            cn.methods.add(wrap);
            changed = true;
        }
        return changed;
    }

    private static boolean makeFieldVolatile(ClassNode cn, String name, String desc) {
        FieldNode fn = findField(cn, name, desc);
        if (fn == null) throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
        if ((fn.access & Opcodes.ACC_VOLATILE) != 0) return false;
        fn.access |= Opcodes.ACC_VOLATILE;
        return true;
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int r;
        while ((r = in.read(buf)) >= 0) out.write(buf, 0, r);
        return out.toByteArray();
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w6tmp");
        Files.deleteIfExists(tmp);
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                zos.setLevel(6);
                Set<String> seen = new LinkedHashSet<>();
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry src = en.nextElement();
                    String name = src.getName();
                    if (isSignatureEntry(name)) continue;
                    if (!seen.add(name)) throw new IllegalStateException("Duplicate entry: " + name);
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zf.getInputStream(src));
                    ZipEntry dst = new ZipEntry(name);
                    dst.setTime(src.getTime());
                    if (src.getExtra() != null) dst.setExtra(src.getExtra());
                    if (src.getComment() != null) dst.setComment(src.getComment());
                    if (src.isDirectory() || src.getMethod() == ZipEntry.STORED) {
                        dst.setMethod(ZipEntry.STORED);
                        dst.setSize(data.length);
                        dst.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        dst.setCrc(crc.getValue());
                    } else {
                        dst.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(dst);
                    if (!src.isDirectory()) zos.write(data);
                    zos.closeEntry();
                }
            }
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException ignored) {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String name = jarPath.getFileName().toString();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int pending = 0;
        int checkedClasses = 0;
        int checkedMethods = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            List<String> targets = new ArrayList<>();
            if (name.equals(EIO_JAR)) {
                targets.add("com/enderio/enderio/compat/jei/EnderIOJEIRecipes.class");
                targets.add("com/enderio/enderio/compat/jei_machines_to_merge/MachineJEIRecipes.class");
                targets.add("com/enderio/enderio/foundation/network/MachinePayloadHandler$Server.class");
            } else if (name.equals(ORI_JAR)) {
                for (OriHandlerSpec s : ORI_SPECS) {
                    String p = s.className + ".class";
                    if (!targets.contains(p)) targets.add(p);
                }
            } else if (name.equals(FW_JAR)) {
                targets.add("dev/shadowsoffire/fastbench/util/SlotUpdateManager.class");
            } else if (name.equals(IE_JAR)) {
                targets.add("blusunrize/immersiveengineering/api/crafting/cache/CachedRecipeList.class");
                targets.add("com/immersiveconvergence/api/crafting/ICCachedRecipeList.class");
            } else if (name.equals(PNC_JAR)) {
                targets.add("me/desht/pneumaticcraft/common/recipes/PneumaticCraftRecipeType.class");
            }

            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing " + entry + " in " + name);
                ClassNode cn = readClass(readAll(zf.getInputStream(ze)));
                boolean changed = false;

                if (name.equals(EIO_JAR)) {
                    if (entry.endsWith("/EnderIOJEIRecipes.class")) changed = patchEnderIORecipesClass(cn, true);
                    else if (entry.endsWith("/MachineJEIRecipes.class")) changed = patchEnderIORecipesClass(cn, false);
                    else if (entry.endsWith("/MachinePayloadHandler$Server.class")) changed = patchEnderIOCycleIO(cn);
                } else if (name.equals(ORI_JAR)) {
                    for (OriHandlerSpec s : ORI_SPECS) {
                        if ((s.className + ".class").equals(entry)) {
                            if (patchOritechHandler(cn, s)) changed = true;
                        }
                    }
                } else if (name.equals(FW_JAR)) {
                    changed = patchFastWorkbenchSlotUpdateManager(cn);
                } else if (name.equals(IE_JAR)) {
                    if (makeFieldVolatile(cn, "clientRecipeMap", RECIPE_MAP_DESC)) changed = true;
                    if (makeFieldVolatile(cn, "reloadCount", "I")) changed = true;
                } else if (name.equals(PNC_JAR)) {
                    if (makeFieldVolatile(cn, "clientRecipeMap", RECIPE_MAP_DESC)) changed = true;
                }

                checkedClasses++;
                checkedMethods += cn.methods.size();

                if (changed) {
                    pending++;
                    if (apply) {
                        byte[] out = writeAndVerify(cn);
                        replacements.put(entry, out);
                        System.out.println("PATCHED_CLASS " + name + " :: " + entry);
                    } else {
                        System.out.println("UNPATCHED_CLASS " + name + " :: " + entry);
                    }
                } else {
                    System.out.println("OK_CLASS " + name + " :: " + entry);
                }
            }
        }

        if (apply && !replacements.isEmpty()) {
            rewriteJar(jarPath, replacements);
            System.out.println("VERIFY_OK " + name + " classes=" + checkedClasses + " methods=" + checkedMethods + " changed=" + replacements.size() + " fail=0");
        } else if (apply) {
            System.out.println("ALREADY_PATCHED " + name + " classes=" + checkedClasses);
        }
        return pending;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: W6TechHeavyPatcher <--check|--apply> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply;
        if ("--apply".equals(mode)) apply = true;
        else if ("--check".equals(mode)) apply = false;
        else throw new IllegalArgumentException("Unknown mode: " + mode);

        int totalPending = 0;
        for (int i = 1; i < args.length; i++) {
            totalPending += processJar(Path.of(args[i]), apply);
        }
        if (!apply && totalPending > 0) {
            System.out.println("CHECK_PENDING=" + totalPending);
            System.exit(1);
        }
        System.out.println(apply ? "APPLY_OK pending=" + totalPending : "CHECK_OK pending=0");
    }
}
"""


def collect_target_jars(inputs: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in inputs:
        p = Path(raw)
        if not p.exists():
            continue
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file() and p.name in TARGET_SET:
            found[p.name] = p
    return [found[n] for n in TARGET_JARS if n in found]


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave-6 OW2 ASM 9.x patcher for heavy-tech & crafting suites.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if any target class is unpatched, 0 if clean.")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently and verify bytecode.")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    parser.add_argument("paths", nargs="+", help="Mods directory or explicit JAR path(s).")
    args = parser.parse_args()

    jars = collect_target_jars(args.paths)
    if not jars:
        print("ERROR: no matching target JARs found in arguments.", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    mode = "--apply" if args.apply else "--check"

    with tempfile.TemporaryDirectory(prefix="w6_tech_heavy_") as td:
        tdir = Path(td)
        src = tdir / "W6TechHeavyPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            sys.stderr.write(c.stdout)
            sys.stderr.write(c.stderr)
            return 2
        r = subprocess.run(
            [java, "-cp", f"{asm_cp}{os.pathsep}{tdir}", "W6TechHeavyPatcher", mode, *(str(j) for j in jars)],
            capture_output=True,
            text=True,
        )
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        if r.returncode != 0:
            return r.returncode

    if args.apply:
        for j in jars:
            verify_zip_integrity(j)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
