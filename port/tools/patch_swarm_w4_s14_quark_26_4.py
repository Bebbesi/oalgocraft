#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Quark-Suite-26.4.jar (Wave 4 Slice 14).

Fixes 5 verified runtime bugs across Quark and Zeta:
  1. SortingHandler.potionTypeCompare(ItemStack, ItemStack)I:
     Null-checks DataComponents.POTION_CONTENTS and checks Optional.isPresent() on
     PotionContents.potion() before calling get(), avoiding NPE/NoSuchElementException
     when sorting chests or inventories containing custom potions without a base Potion holder.
  2. ZetaJeiPlugin.lambda$removeDisabledIngredients$0(Set, ItemStack)Z:
     Null-checks DataComponents.POTION_CONTENTS and checks Optional.isPresent() on
     PotionContents.potion() before checking set.contains(...), avoiding NoSuchElementException
     on custom potion stacks in JEI when hideDisabledContent is enabled.
  3. EnchantmentMatrix$Piece.readFromNBT + EnchantmentMatrix.readFromNBT:
     Uses Identifier.tryParse(...) + Optional.orElse(null) instead of Identifier.parse(...) +
     Optional.get(), and skips pieces whose enchantment holder is null on load (eliminates
     ResourceLocationException/NoSuchElementException/NPE when loading Matrix Enchanting Table
     NBT referencing a removed, renamed, or missing enchantment).
  4. PathfindersQuillItem.lambda$searchConcurrent$0:
     Wraps the body in try/finally so COMPUTING.remove(key) always runs even if searchIterative
     throws (prevents permanent lockout of that (GlobalPos, biome) key for the server session).
  5. ChuteBlockEntity.setItem(int, ItemStack)V:
     Replaces unchecked checkcast PipeBlockEntity on level.getBlockEntity(below) with an
     instanceof PipeBlockEntity check, falling through to the ItemEntity drop path when null
     or another block entity (prevents NPE/CCE and avoids voiding items).

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no automatic frame
recomputation), explicit Opcodes.F_NEW frames, CheckClassAdapter, BasicVerifier, and fixed
ZIP timestamps with atomic replace.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Quark-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "org/violetmoon/quark/base/handler/SortingHandler.class",
    "org/violetmoon/zeta/integration/ZetaJeiPlugin.class",
    "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix$Piece.class",
    "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix.class",
    "org/violetmoon/quark/content/tools/item/PathfindersQuillItem.class",
    "org/violetmoon/quark/content/automation/block/be/ChuteBlockEntity.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4S14Quark {
    static final String MARKER = "oalgo$W4S14";

    static final String[] TARGETS = {
        "org/violetmoon/quark/base/handler/SortingHandler.class",
        "org/violetmoon/zeta/integration/ZetaJeiPlugin.class",
        "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix$Piece.class",
        "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix.class",
        "org/violetmoon/quark/content/tools/item/PathfindersQuillItem.class",
        "org/violetmoon/quark/content/automation/block/be/ChuteBlockEntity.class"
    };

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void verifyClass(byte[] bytes, String name) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(vn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new RuntimeException("Missing method " + cn.name + "." + name + desc);
    }

    // 1. SortingHandler.potionTypeCompare(ItemStack, ItemStack)I
    static boolean patchSortingHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "potionTypeCompare",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)I"
        );
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode lP1Null = new LabelNode();
        LabelNode lP1Done = new LabelNode();
        LabelNode lP2Null = new LabelNode();
        LabelNode lP2Done = new LabelNode();
        LabelNode lBothCheck = new LabelNode();
        LabelNode lP1NotNull = new LabelNode();
        LabelNode lCompareIds = new LabelNode();

        // PotionContents pc1 = stack1.get(DataComponents.POTION_CONTENTS);
        // Holder p1 = (pc1 != null && pc1.potion().isPresent()) ? pc1.potion().get() : null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "POTION_CONTENTS", "Lnet/minecraft/core/component/DataComponentType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/alchemy/PotionContents"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lP1Null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/alchemy/PotionContents", "potion", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lP1Done));
        il.add(lP1Null);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "java/lang/Object"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lP1Done);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/Holder"
        }, 0, new Object[]{}));

        // Holder p2
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "POTION_CONTENTS", "Lnet/minecraft/core/component/DataComponentType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/alchemy/PotionContents"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lP2Null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/alchemy/PotionContents", "potion", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new JumpInsnNode(Opcodes.GOTO, lP2Done));
        il.add(lP2Null);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/Holder",
            "java/lang/Object"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(lP2Done);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/Holder",
            "net/minecraft/core/Holder"
        }, 0, new Object[]{}));

        // if (p1 == null && p2 == null) return 0;
        // if (p1 == null) return 1;
        // if (p2 == null) return -1;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lP1NotNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lBothCheck));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lBothCheck);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/Holder",
            "net/minecraft/core/Holder"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lP1NotNull);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/Holder",
            "net/minecraft/core/Holder"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCompareIds));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCompareIds);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/Holder",
            "net/minecraft/core/Holder"
        }, 0, new Object[]{}));
        // return BuiltInRegistries.POTION.getId(p2.value()) - BuiltInRegistries.POTION.getId(p1.value());
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "POTION", "Lnet/minecraft/core/Registry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/alchemy/Potion"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getId", "(Ljava/lang/Object;)I", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "POTION", "Lnet/minecraft/core/Registry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/alchemy/Potion"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "getId", "(Ljava/lang/Object;)I", true));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(il);
        addMarker(cn);
        return true;
    }

    // 2. ZetaJeiPlugin.lambda$removeDisabledIngredients$0(Set, ItemStack)Z
    static boolean patchZetaJeiPlugin(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "lambda$removeDisabledIngredients$0",
            "(Ljava/util/Set;Lnet/minecraft/world/item/ItemStack;)Z"
        );
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = new InsnList();
        LabelNode lFalse = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "POTION_CONTENTS", "Lnet/minecraft/core/component/DataComponentType;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/alchemy/PotionContents"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/alchemy/PotionContents", "potion", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "java/util/Set",
            "net/minecraft/world/item/ItemStack"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(il);
        addMarker(cn);
        return true;
    }

    // 3a. EnchantmentMatrix$Piece.readFromNBT(CompoundTag, HolderLookup$Provider)V
    static boolean patchMatrixPiece(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "readFromNBT",
            "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)V"
        );
        // Add static helper oalgo$resolveEnchant(HolderLookup$Provider, String)Holder
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$resolveEnchant",
            "(Lnet/minecraft/core/HolderLookup$Provider;Ljava/lang/String;)Lnet/minecraft/core/Holder;",
            null, null
        );
        LabelNode lNull = new LabelNode();
        InsnList h = new InsnList();
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        h.add(new JumpInsnNode(Opcodes.IFNE, lNull));
        h.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "tryParse", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        h.add(new VarInsnNode(Opcodes.ASTORE, 2));
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        h.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ENCHANTMENT", "Lnet/minecraft/resources/ResourceKey;"));
        h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderLookup$Provider", "lookupOrThrow", "(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/HolderLookup$RegistryLookup;", true));
        h.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ENCHANTMENT", "Lnet/minecraft/resources/ResourceKey;"));
        h.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create", "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
        h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderLookup$RegistryLookup", "get", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        h.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        h.add(new InsnNode(Opcodes.ARETURN));
        h.add(lNull);
        h.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/minecraft/core/HolderLookup$Provider",
            "java/lang/String"
        }, 0, new Object[]{}));
        h.add(new InsnNode(Opcodes.ACONST_NULL));
        h.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(h);
        cn.methods.add(helper);

        // Replace sequence: lookupOrThrow ... Identifier.parse ... ResourceKey.create ... RegistryLookup.get ... Optional.get ... checkcast Holder
        AbstractInsnNode[] insns = mn.instructions.toArray();
        int startIdx = -1, endIdx = -1;
        for (int i = 0; i < insns.length; i++) {
            if (insns[i] instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/core/registries/Registries")
                && fi.name.equals("ENCHANTMENT")
                && startIdx == -1) {
                startIdx = i;
            }
            if (startIdx != -1 && insns[i] instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/Optional") && mi.name.equals("get")) {
                endIdx = i + 1; // include checkcast Holder right after
                break;
            }
        }
        if (startIdx == -1 || endIdx == -1 || endIdx >= insns.length
            || insns[endIdx].getOpcode() != Opcodes.CHECKCAST) {
            throw new RuntimeException("EnchantmentMatrix$Piece.readFromNBT pattern mismatch: " + startIdx + ".." + endIdx);
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new LdcInsnNode("enchant"));
        repl.add(new LdcInsnNode(""));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$resolveEnchant", "(Lnet/minecraft/core/HolderLookup$Provider;Ljava/lang/String;)Lnet/minecraft/core/Holder;", false));
        mn.instructions.insertBefore(insns[startIdx], repl);
        for (int i = startIdx; i <= endIdx; i++) {
            mn.instructions.remove(insns[i]);
        }
        addMarker(cn);
        return true;
    }

    // 3b. EnchantmentMatrix.readFromNBT(CompoundTag, HolderLookup$Provider)V
    static boolean patchEnchantmentMatrix(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "readFromNBT",
            "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)V"
        );
        // Find piece.readFromNBT(...) followed by this.pieces.put(...) and the trailing iinc 4, 1
        MethodInsnNode callRead = null;
        IincInsnNode loopInc = null;
        for (AbstractInsnNode n : mn.instructions) {
            if (callRead == null && n instanceof MethodInsnNode mi
                && mi.owner.equals("org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix$Piece")
                && mi.name.equals("readFromNBT")) {
                callRead = mi;
            }
            if (callRead != null && n instanceof IincInsnNode inc && inc.var == 4 && inc.incr == 1) {
                loopInc = inc;
                break;
            }
        }
        if (callRead == null || loopInc == null) {
            throw new RuntimeException("EnchantmentMatrix.readFromNBT pattern mismatch");
        }
        LabelNode skipLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix$Piece", "enchant", "Lnet/minecraft/core/Holder;"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, skipLabel));
        mn.instructions.insert(callRead, guard);

        InsnList skipTarget = new InsnList();
        skipTarget.add(skipLabel);
        skipTarget.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix",
            "net/minecraft/nbt/CompoundTag",
            "net/minecraft/core/HolderLookup$Provider",
            "net/minecraft/nbt/ListTag",
            Opcodes.INTEGER,
            "net/minecraft/nbt/CompoundTag",
            Opcodes.INTEGER,
            "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix$Piece"
        }, 0, new Object[]{}));
        mn.instructions.insertBefore(loopInc, skipTarget);
        addMarker(cn);
        return true;
    }

    // 4. PathfindersQuillItem.lambda$searchConcurrent$0: try/finally COMPUTING.remove(key)
    static boolean patchPathfindersQuill(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(
            cn,
            "lambda$searchConcurrent$0",
            "(Lorg/violetmoon/quark/content/tools/item/PathfindersQuillItem$Key;Lnet/minecraft/resources/Identifier;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;)V"
        );
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        InsnList il = new InsnList();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "COMPUTING", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lTryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "RESULTS", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode(Integer.MAX_VALUE));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, cn.name, "searchIterative",
            "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;I)Lorg/violetmoon/quark/content/tools/item/PathfindersQuillItem$SearchResult;",
            false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lTryEnd);

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "COMPUTING", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            cn.name,
            "org/violetmoon/quark/content/tools/item/PathfindersQuillItem$Key",
            "net/minecraft/resources/Identifier",
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/world/entity/player/Player"
        }, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "COMPUTING", "Ljava/util/Set;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ATHROW));

        mn.instructions.add(il);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        addMarker(cn);
        return true;
    }

    // 5. ChuteBlockEntity.setItem(int, ItemStack)V: guard getBlockEntity instanceof PipeBlockEntity
    static boolean patchChuteBlockEntity(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "setItem", "(ILnet/minecraft/world/item/ItemStack;)V");
        AbstractInsnNode[] insns = mn.instructions.toArray();
        TypeInsnNode checkCast = null;
        LabelNode dropLabel = null;
        for (int i = 0; i < insns.length; i++) {
            if (insns[i] instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/level/block/state/BlockState")
                && mi.name.equals("hasProperty")
                && i + 1 < insns.length && insns[i + 1] instanceof JumpInsnNode ji
                && ji.getOpcode() == Opcodes.IFEQ) {
                dropLabel = ji.label;
            }
            if (insns[i] instanceof TypeInsnNode ti
                && ti.getOpcode() == Opcodes.CHECKCAST
                && ti.desc.equals("org/violetmoon/quark/addons/oddities/block/be/PipeBlockEntity")) {
                checkCast = ti;
                break;
            }
        }
        if (checkCast == null || dropLabel == null) {
            throw new RuntimeException("ChuteBlockEntity.setItem pattern mismatch");
        }
        InsnList guard = new InsnList();
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "org/violetmoon/quark/addons/oddities/block/be/PipeBlockEntity"));
        LabelNode okLabel = new LabelNode();
        guard.add(new JumpInsnNode(Opcodes.IFNE, okLabel));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new JumpInsnNode(Opcodes.GOTO, dropLabel));
        guard.add(okLabel);
        guard.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            cn.name,
            Opcodes.INTEGER,
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState"
        }, 1, new Object[]{"net/minecraft/world/level/block/entity/BlockEntity"}));
        mn.instructions.insertBefore(checkCast, guard);
        addMarker(cn);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        Path outDir = args.length > 2 ? Paths.get(args[2]) : null;
        int needs = 0;
        List<String> pending = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : TARGETS) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new RuntimeException("Missing entry: " + entry);
                byte[] bytes;
                try (InputStream is = zf.getInputStream(ze)) { bytes = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
                if (mode.equals("check")) {
                    if (!hasMarker(cn)) {
                        needs++;
                        pending.add(entry);
                    }
                    continue;
                }
                boolean changed = switch (entry) {
                    case "org/violetmoon/quark/base/handler/SortingHandler.class" -> patchSortingHandler(cn);
                    case "org/violetmoon/zeta/integration/ZetaJeiPlugin.class" -> patchZetaJeiPlugin(cn);
                    case "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix$Piece.class" -> patchMatrixPiece(cn);
                    case "org/violetmoon/quark/addons/oddities/inventory/EnchantmentMatrix.class" -> patchEnchantmentMatrix(cn);
                    case "org/violetmoon/quark/content/tools/item/PathfindersQuillItem.class" -> patchPathfindersQuill(cn);
                    case "org/violetmoon/quark/content/automation/block/be/ChuteBlockEntity.class" -> patchChuteBlockEntity(cn);
                    default -> throw new RuntimeException("Unexpected target: " + entry);
                };
                if (changed) {
                    byte[] out = writeAndVerify(cn);
                    Path target = outDir.resolve(entry);
                    Files.createDirectories(target.getParent());
                    Files.write(target, out);
                    needs++;
                    pending.add(entry);
                }
            }
        }
        if (mode.equals("check")) {
            if (needs > 0) {
                System.out.println("PENDING=" + needs + " " + String.join(",", pending));
                System.exit(1);
            }
            System.out.println("ALL_PATCHED=" + TARGETS.length);
        } else {
            System.out.println("PATCHED=" + needs + " " + String.join(",", pending));
        }
    }
}
"""


def _run_java_patcher(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w4_s14_quark_") as td:
        wd = Path(td)
        src = wd / "PatchW4S14Quark.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        out_dir = wd / "out"
        out_dir.mkdir()
        comp = subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(wd), str(src)],
            capture_output=True, text=True, encoding="utf-8",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stderr}\n{comp.stdout}")
        cmd = [java, "-cp", f"{wd};{asm_cp}", "PatchW4S14Quark", mode, str(jar_path)]
        if mode == "apply":
            cmd.append(str(out_dir))
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        reps: dict[str, bytes] = {}
        if mode == "apply":
            if res.returncode != 0:
                raise RuntimeError(f"java patcher failed:\n{res.stderr}\n{res.stdout}")
            for p in out_dir.rglob("*.class"):
                reps[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        elif res.returncode not in (0, 1):
            raise RuntimeError(f"java check failed:\n{res.stderr}\n{res.stdout}")
        elif "Missing entry:" in (res.stderr + res.stdout):
            raise RuntimeError((res.stderr + res.stdout).strip())
        return res.returncode, (res.stdout + res.stderr).strip(), reps


def check_jar(jar_path: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in TARGET_CLASSES if t not in names]
        if missing:
            raise RuntimeError(f"Missing target classes in {jar_path}: {missing}")
    rc, msg, _ = _run_java_patcher(jar_path, "check")
    if rc == 0:
        return True, f"PATCHED {jar_path.name} ({msg})"
    return False, f"NEEDS_PATCH {jar_path.name} ({msg})"


def apply_jar(jar_path: Path) -> tuple[str, str]:
    ok, msg = check_jar(jar_path)
    if ok:
        return "ALREADY_PATCHED", msg
    _, asm_msg, reps = _run_java_patcher(jar_path, "apply")
    tmp = jar_path.with_name(jar_path.name + ".w4s14.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise RuntimeError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = reps.get(info.filename)
                replaced = data is not None
                if not replaced:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if replaced else info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.endswith(".jar") or info.is_dir())
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        with zipfile.ZipFile(tmp, "r") as zchk:
            bad_jij = [
                zi.filename for zi in zchk.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"Bad JiJ compression: {bad_jij}")
            if len(zchk.namelist()) != len(set(zchk.namelist())):
                raise RuntimeError("Duplicate zip entries produced")
        atomic_replace(tmp, jar_path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return "PATCHED", asm_msg


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_s14_quark_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
