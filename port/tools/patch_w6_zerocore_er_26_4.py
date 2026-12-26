#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ExtremeReactors-Suite-26.4.jar.

Wave 6 fixes (ZeroCore 2 recipe sync & thread-safety):
  1. CodeHelper.getRegistryAccess():
     Preserve the existing server lookup (renamed to synthetic
     oalgo$getServerRegistryAccess) and fall back to
     WorldHelper.getClientWorld().map(Level::registryAccess) when no local
     MinecraftServer exists (e.g. multiplayer clients connected to a dedicated
     server). Uses IProxy without hard-referencing net.minecraft.client.*.
  2. ModRecipeTypeRegistry.onClientRecipesSync / onClientRecipesClear:
     Resolve client RegistryAccess directly via WorldHelper.getClientWorld()
     with fallback to CodeHelper.getRegistryAccess(), instead of failing in
     lambda$splitter$1 with IllegalStateException("RegistryAccess not available").
     Guards empty payloads, drops stale packets when the connection is closed,
     and safely defers up to 128 packets in a lock-free queue if RegistryAccess
     is momentarily unavailable while still connected. Clears pending syncs on
     onClientRecipesClear.
  3. ModRecipeType.{getRecipes,addRecipe,invalidateCache}:
     Flushes any deferred client recipe syncs outside the cache lock before
     reading (lock-free fast path when empty), synchronizes cache mutations and
     lazy server population, and publishes copy-on-write immutable snapshots
     from addRecipe so concurrent readers cannot observe CME or torn state
     (e.g. integrated server thread vs render thread in singleplayer).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES),
explicit F_NEW frames, CheckClassAdapter (non-reflective), BasicVerifier, and
deterministic atomic ZIP rewriting.

Usage:
  py -B port/tools/patch_w6_zerocore_er_26_4.py --check [jar]
  py -B port/tools/patch_w6_zerocore_er_26_4.py --apply [jar]
  py -B port/tools/patch_w6_zerocore_er_26_4.py --self-test [jar]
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

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path("ExtremeReactors-Suite-26.4.jar")

TARGET_CLASSES = [
    "it/zerono/mods/zerocore/lib/CodeHelper.class",
    "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry.class",
    "it/zerono/mods/zerocore/internal/recipe/ModRecipeType.class",
]

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchW6ZeroCoreER implements Opcodes {
    static final String CODE_HELPER = "it/zerono/mods/zerocore/lib/CodeHelper";
    static final String WORLD_HELPER = "it/zerono/mods/zerocore/lib/world/WorldHelper";
    static final String REGISTRY_CLASS = "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry";
    static final String RECIPE_TYPE_CLASS = "it/zerono/mods/zerocore/internal/recipe/ModRecipeType";
    static final String SYNC_PAYLOAD = "it/zerono/mods/zerocore/internal/recipe/ClientRecipesSyncPayload";
    static final String ABS_BYTES_PAYLOAD = "it/zerono/mods/zerocore/lib/network/payload/AbstractBytesPayload";
    static final String MOD_RECIPES_CACHE = "it/zerono/mods/zerocore/internal/recipe/IModRecipesCache";
    static final String MOD_RECIPE = "it/zerono/mods/zerocore/lib/recipe/IModRecipe";
    static final String MOD_RECIPE_TYPE = "it/zerono/mods/zerocore/lib/recipe/IModRecipeType";
    static final String PAYLOAD_SPLITTER = "it/zerono/mods/zerocore/lib/network/payload/splitter/PayloadSplitter";
    static final String HEADLESS_SPLITTER = "it/zerono/mods/zerocore/lib/network/payload/splitter/PayloadSplitter$HeadlessSplitter";
    static final String LOG_CLASS = "it/zerono/mods/zerocore/internal/Log";
    static final String LOGGER = "org/apache/logging/log4j/Logger";
    static final String MARKER = "org/apache/logging/log4j/Marker";

    static final String OPTIONAL = "java/util/Optional";
    static final String LIST = "java/util/List";
    static final String CONCURRENT_QUEUE = "java/util/concurrent/ConcurrentLinkedQueue";
    static final String ATOMIC_BOOL = "java/util/concurrent/atomic/AtomicBoolean";
    static final String THROWABLE = "java/lang/Throwable";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String REGISTRY_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String STREAM_CODEC = "net/minecraft/network/codec/StreamCodec";
    static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    static final String PACKET_FLOW = "net/minecraft/network/protocol/PacketFlow";
    static final String CONNECTION = "net/minecraft/network/Connection";
    static final String OBJECT_LIST = "it/unimi/dsi/fastutil/objects/ObjectList";
    static final String OBJECT_ARRAY_LIST = "it/unimi/dsi/fastutil/objects/ObjectArrayList";
    static final String OBJECT_LISTS = "it/unimi/dsi/fastutil/objects/ObjectLists";
    static final String EMPTY_LIST_CLASS = "it/unimi/dsi/fastutil/objects/ObjectLists$EmptyList";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
        }
        return null;
    }

    static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean patchCodeHelper(ClassNode cn, boolean checkOnly) {
        String origName = "getRegistryAccess";
        String implName = "oalgo$getServerRegistryAccess";
        String desc = "()Ljava/util/Optional;";
        if (findMethod(cn, implName, desc) != null) {
            MethodNode wrapper = findMethod(cn, origName, desc);
            if (!hasCall(wrapper, CODE_HELPER, implName, desc)) {
                throw new IllegalStateException("Corrupt CodeHelper patch state");
            }
            return false;
        }
        MethodNode orig = findMethod(cn, origName, desc);
        if (orig == null) throw new IllegalStateException("Missing CodeHelper.getRegistryAccess");
        if (checkOnly) return true;

        orig.name = implName;
        orig.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;

        MethodNode wrapper = new MethodNode(
            ACC_PUBLIC | ACC_STATIC,
            origName,
            desc,
            "()Ljava/util/Optional<Lnet/minecraft/core/RegistryAccess;>;",
            null
        );
        LabelNode checkClient = new LabelNode();
        LabelNode retEmpty = new LabelNode();
        InsnList ins = wrapper.instructions;
        ins.add(new MethodInsnNode(INVOKESTATIC, CODE_HELPER, implName, desc, false));
        ins.add(new VarInsnNode(ASTORE, 0));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(IFEQ, checkClient));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new InsnNode(ARETURN));
        ins.add(checkClient);
        ins.add(new FrameNode(F_NEW, 1, new Object[]{OPTIONAL}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(INVOKESTATIC, WORLD_HELPER, "getClientWorld", desc, false));
        ins.add(new VarInsnNode(ASTORE, 1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(IFEQ, retEmpty));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(CHECKCAST, LEVEL));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "registryAccess", "()L" + REGISTRY_ACCESS + ";", false));
        ins.add(new MethodInsnNode(INVOKESTATIC, OPTIONAL, "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        ins.add(new InsnNode(ARETURN));
        ins.add(retEmpty);
        ins.add(new FrameNode(F_NEW, 2, new Object[]{OPTIONAL, OPTIONAL}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(INVOKESTATIC, OPTIONAL, "empty", desc, false));
        ins.add(new InsnNode(ARETURN));
        wrapper.maxStack = 1;
        wrapper.maxLocals = 2;
        cn.methods.add(wrapper);
        return true;
    }

    static boolean patchModRecipeTypeRegistry(ClassNode cn, boolean checkOnly) {
        String pendingField = "oalgo$pendingSyncs";
        String flushingField = "oalgo$flushing";
        String resolveDesc = "()L" + REGISTRY_ACCESS + ";";
        String applyDesc = "(L" + SYNC_PAYLOAD + ";L" + REGISTRY_ACCESS + ";)V";
        String flushDesc = "()V";
        String syncDesc = "(L" + SYNC_PAYLOAD + ";L" + PAYLOAD_CTX + ";)V";
        String clearDesc = "(L" + PAYLOAD_CTX + ";)V";

        boolean hasFields = findField(cn, pendingField) != null && findField(cn, flushingField) != null;
        boolean hasHelpers = findMethod(cn, "oalgo$resolveSyncRegistryAccess", resolveDesc) != null
            && findMethod(cn, "oalgo$applySyncWithRegistry", applyDesc) != null
            && findMethod(cn, "oalgo$flushPendingSyncs", flushDesc) != null;
        MethodNode onSync = findMethod(cn, "onClientRecipesSync", syncDesc);
        MethodNode onClear = findMethod(cn, "onClientRecipesClear", clearDesc);
        if (onSync == null || onClear == null) {
            throw new IllegalStateException("Missing ModRecipeTypeRegistry handlers");
        }
        boolean wired = hasCall(onSync, REGISTRY_CLASS, "oalgo$resolveSyncRegistryAccess", resolveDesc)
            && hasCall(onClear, CONCURRENT_QUEUE, "clear", "()V");
        if (hasFields && hasHelpers && wired) return false;
        if (hasFields || hasHelpers || wired) {
            throw new IllegalStateException("Partial ModRecipeTypeRegistry patch state");
        }
        if (checkOnly) return true;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, pendingField, "L" + CONCURRENT_QUEUE + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, flushingField, "L" + ATOMIC_BOOL + ";", null, null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing ModRecipeTypeRegistry.<clinit>");
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) { retInsn = n; break; }
        }
        if (retInsn == null) throw new IllegalStateException("Missing RETURN in ModRecipeTypeRegistry.<clinit>");
        InsnList ci = new InsnList();
        ci.add(new TypeInsnNode(NEW, CONCURRENT_QUEUE));
        ci.add(new InsnNode(DUP));
        ci.add(new MethodInsnNode(INVOKESPECIAL, CONCURRENT_QUEUE, "<init>", "()V", false));
        ci.add(new FieldInsnNode(PUTSTATIC, REGISTRY_CLASS, pendingField, "L" + CONCURRENT_QUEUE + ";"));
        ci.add(new TypeInsnNode(NEW, ATOMIC_BOOL));
        ci.add(new InsnNode(DUP));
        ci.add(new InsnNode(ICONST_0));
        ci.add(new MethodInsnNode(INVOKESPECIAL, ATOMIC_BOOL, "<init>", "(Z)V", false));
        ci.add(new FieldInsnNode(PUTSTATIC, REGISTRY_CLASS, flushingField, "L" + ATOMIC_BOOL + ";"));
        clinit.instructions.insertBefore(retInsn, ci);

        // private static RegistryAccess oalgo$resolveSyncRegistryAccess()
        MethodNode mResolve = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$resolveSyncRegistryAccess", resolveDesc, null, null);
        LabelNode fallback = new LabelNode();
        InsnList ri = mResolve.instructions;
        ri.add(new MethodInsnNode(INVOKESTATIC, WORLD_HELPER, "getClientWorld", "()Ljava/util/Optional;", false));
        ri.add(new VarInsnNode(ASTORE, 0));
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "isPresent", "()Z", false));
        ri.add(new JumpInsnNode(IFEQ, fallback));
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(CHECKCAST, LEVEL));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "registryAccess", "()L" + REGISTRY_ACCESS + ";", false));
        ri.add(new VarInsnNode(ASTORE, 1));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new JumpInsnNode(IFNULL, fallback));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new InsnNode(ARETURN));
        ri.add(fallback);
        ri.add(new FrameNode(F_NEW, 1, new Object[]{OPTIONAL}, 0, new Object[]{}));
        ri.add(new MethodInsnNode(INVOKESTATIC, CODE_HELPER, "getRegistryAccess", "()Ljava/util/Optional;", false));
        ri.add(new InsnNode(ACONST_NULL));
        ri.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(CHECKCAST, REGISTRY_ACCESS));
        ri.add(new InsnNode(ARETURN));
        mResolve.maxStack = 2;
        mResolve.maxLocals = 2;
        cn.methods.add(mResolve);

        // private static void oalgo$applySyncWithRegistry(ClientRecipesSyncPayload, RegistryAccess)
        MethodNode mApply = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$applySyncWithRegistry", applyDesc, null, null);
        LabelNode applyLoop = new LabelNode();
        LabelNode applyNext = new LabelNode();
        LabelNode applyRet = new LabelNode();
        InsnList ai = mApply.instructions;
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new JumpInsnNode(IFNULL, applyRet));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new MethodInsnNode(INVOKEVIRTUAL, ABS_BYTES_PAYLOAD, "getBytes", "()L" + LIST + ";", false));
        ai.add(new VarInsnNode(ASTORE, 2));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new JumpInsnNode(IFNULL, applyRet));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        ai.add(new JumpInsnNode(IFNE, applyRet));
        ai.add(new VarInsnNode(ALOAD, 1));
        ai.add(new FieldInsnNode(GETSTATIC, RECIPE, "STREAM_CODEC", "L" + STREAM_CODEC + ";"));
        ai.add(new MethodInsnNode(INVOKESTATIC, PAYLOAD_SPLITTER, "headless",
            "(L" + REGISTRY_ACCESS + ";L" + STREAM_CODEC + ";)L" + HEADLESS_SPLITTER + ";", false));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, HEADLESS_SPLITTER, "revertFromPayload",
            "(L" + ABS_BYTES_PAYLOAD + ";)L" + LIST + ";", true));
        ai.add(new VarInsnNode(ASTORE, 2));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new JumpInsnNode(IFNULL, applyRet));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        ai.add(new VarInsnNode(ISTORE, 3));
        ai.add(new InsnNode(ICONST_0));
        ai.add(new VarInsnNode(ISTORE, 4));
        ai.add(applyLoop);
        ai.add(new FrameNode(F_NEW, 5, new Object[]{SYNC_PAYLOAD, REGISTRY_ACCESS, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ai.add(new VarInsnNode(ILOAD, 4));
        ai.add(new VarInsnNode(ILOAD, 3));
        ai.add(new JumpInsnNode(IF_ICMPGE, applyRet));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new VarInsnNode(ILOAD, 4));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
        ai.add(new TypeInsnNode(CHECKCAST, RECIPE));
        ai.add(new VarInsnNode(ASTORE, 5));
        ai.add(new VarInsnNode(ALOAD, 5));
        ai.add(new JumpInsnNode(IFNULL, applyNext));
        ai.add(new VarInsnNode(ALOAD, 5));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, RECIPE, "getType", "()L" + RECIPE_TYPE + ";", true));
        ai.add(new VarInsnNode(ASTORE, 6));
        ai.add(new VarInsnNode(ALOAD, 6));
        ai.add(new TypeInsnNode(INSTANCEOF, MOD_RECIPES_CACHE));
        ai.add(new JumpInsnNode(IFEQ, applyNext));
        ai.add(new VarInsnNode(ALOAD, 6));
        ai.add(new TypeInsnNode(CHECKCAST, MOD_RECIPES_CACHE));
        ai.add(new VarInsnNode(ALOAD, 5));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, MOD_RECIPES_CACHE, "addRecipe", "(L" + RECIPE + ";)V", true));
        ai.add(applyNext);
        ai.add(new FrameNode(F_NEW, 5, new Object[]{SYNC_PAYLOAD, REGISTRY_ACCESS, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ai.add(new IincInsnNode(4, 1));
        ai.add(new JumpInsnNode(GOTO, applyLoop));
        ai.add(applyRet);
        ai.add(new FrameNode(F_NEW, 2, new Object[]{SYNC_PAYLOAD, REGISTRY_ACCESS}, 0, new Object[]{}));
        ai.add(new InsnNode(RETURN));
        mApply.maxStack = 2;
        mApply.maxLocals = 7;
        cn.methods.add(mApply);

        // public static void oalgo$flushPendingSyncs()
        MethodNode mFlush = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$flushPendingSyncs", flushDesc, null, null);
        LabelNode hasItems = new LabelNode();
        LabelNode gotRa = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode pollLoop = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        InsnList fi = mFlush.instructions;
        fi.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, pendingField, "L" + CONCURRENT_QUEUE + ";"));
        fi.add(new MethodInsnNode(INVOKEVIRTUAL, CONCURRENT_QUEUE, "isEmpty", "()Z", false));
        fi.add(new JumpInsnNode(IFEQ, hasItems));
        fi.add(new InsnNode(RETURN));
        fi.add(hasItems);
        fi.add(new FrameNode(F_NEW, 0, new Object[]{}, 0, new Object[]{}));
        fi.add(new MethodInsnNode(INVOKESTATIC, REGISTRY_CLASS, "oalgo$resolveSyncRegistryAccess", resolveDesc, false));
        fi.add(new VarInsnNode(ASTORE, 0));
        fi.add(new VarInsnNode(ALOAD, 0));
        fi.add(new JumpInsnNode(IFNONNULL, gotRa));
        fi.add(new InsnNode(RETURN));
        fi.add(gotRa);
        fi.add(new FrameNode(F_NEW, 1, new Object[]{REGISTRY_ACCESS}, 0, new Object[]{}));
        fi.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, flushingField, "L" + ATOMIC_BOOL + ";"));
        fi.add(new InsnNode(ICONST_0));
        fi.add(new InsnNode(ICONST_1));
        fi.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "compareAndSet", "(ZZ)Z", false));
        fi.add(new JumpInsnNode(IFNE, tryStart));
        fi.add(new InsnNode(RETURN));
        fi.add(tryStart);
        fi.add(pollLoop);
        fi.add(new FrameNode(F_NEW, 1, new Object[]{REGISTRY_ACCESS}, 0, new Object[]{}));
        fi.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, pendingField, "L" + CONCURRENT_QUEUE + ";"));
        fi.add(new MethodInsnNode(INVOKEVIRTUAL, CONCURRENT_QUEUE, "poll", "()Ljava/lang/Object;", false));
        fi.add(new TypeInsnNode(CHECKCAST, SYNC_PAYLOAD));
        fi.add(new VarInsnNode(ASTORE, 1));
        fi.add(new VarInsnNode(ALOAD, 1));
        fi.add(new JumpInsnNode(IFNULL, tryEnd));
        fi.add(new VarInsnNode(ALOAD, 1));
        fi.add(new VarInsnNode(ALOAD, 0));
        fi.add(new MethodInsnNode(INVOKESTATIC, REGISTRY_CLASS, "oalgo$applySyncWithRegistry", applyDesc, false));
        fi.add(new JumpInsnNode(GOTO, pollLoop));
        fi.add(tryEnd);
        fi.add(new FrameNode(F_NEW, 2, new Object[]{REGISTRY_ACCESS, SYNC_PAYLOAD}, 0, new Object[]{}));
        fi.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, flushingField, "L" + ATOMIC_BOOL + ";"));
        fi.add(new InsnNode(ICONST_0));
        fi.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false));
        fi.add(new InsnNode(RETURN));
        fi.add(catchAll);
        fi.add(new FrameNode(F_NEW, 1, new Object[]{REGISTRY_ACCESS}, 1, new Object[]{THROWABLE}));
        fi.add(new VarInsnNode(ASTORE, 2));
        fi.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, flushingField, "L" + ATOMIC_BOOL + ";"));
        fi.add(new InsnNode(ICONST_0));
        fi.add(new MethodInsnNode(INVOKEVIRTUAL, ATOMIC_BOOL, "set", "(Z)V", false));
        fi.add(new VarInsnNode(ALOAD, 2));
        fi.add(new InsnNode(ATHROW));
        mFlush.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));
        mFlush.maxStack = 3;
        mFlush.maxLocals = 3;
        cn.methods.add(mFlush);

        // Clear deferred payloads in onClientRecipesClear right before reading s_types
        FieldInsnNode sTypesGet = null;
        for (AbstractInsnNode n = onClear.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fn && fn.getOpcode() == GETSTATIC
                && REGISTRY_CLASS.equals(fn.owner) && "s_types".equals(fn.name)) {
                sTypesGet = fn;
                break;
            }
        }
        if (sTypesGet == null) throw new IllegalStateException("Missing s_types anchor in onClientRecipesClear");
        InsnList clrIns = new InsnList();
        clrIns.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, pendingField, "L" + CONCURRENT_QUEUE + ";"));
        clrIns.add(new MethodInsnNode(INVOKEVIRTUAL, CONCURRENT_QUEUE, "clear", "()V", false));
        onClear.instructions.insertBefore(sTypesGet, clrIns);

        // Replace onClientRecipesSync body
        LabelNode clientbound = new LabelNode();
        LabelNode applyNow = new LabelNode();
        LabelNode drop = new LabelNode();
        InsnList si = new InsnList();
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new MethodInsnNode(INVOKEINTERFACE, PAYLOAD_CTX, "flow", "()L" + PACKET_FLOW + ";", true));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, PACKET_FLOW, "isClientbound", "()Z", false));
        si.add(new JumpInsnNode(IFNE, clientbound));
        si.add(new FieldInsnNode(GETSTATIC, LOG_CLASS, "LOGGER", "L" + LOGGER + ";"));
        si.add(new FieldInsnNode(GETSTATIC, LOG_CLASS, "CORE", "L" + MARKER + ";"));
        si.add(new LdcInsnNode("Ignoring recipes SYNC request from the client"));
        si.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "warn", "(L" + MARKER + ";Ljava/lang/String;)V", true));
        si.add(new InsnNode(RETURN));
        si.add(clientbound);
        si.add(new FrameNode(F_NEW, 2, new Object[]{SYNC_PAYLOAD, PAYLOAD_CTX}, 0, new Object[]{}));
        si.add(new MethodInsnNode(INVOKESTATIC, REGISTRY_CLASS, "oalgo$resolveSyncRegistryAccess", resolveDesc, false));
        si.add(new VarInsnNode(ASTORE, 2));
        si.add(new VarInsnNode(ALOAD, 2));
        si.add(new JumpInsnNode(IFNONNULL, applyNow));
        si.add(new VarInsnNode(ALOAD, 1));
        si.add(new MethodInsnNode(INVOKEINTERFACE, PAYLOAD_CTX, "connection", "()L" + CONNECTION + ";", true));
        si.add(new VarInsnNode(ASTORE, 3));
        si.add(new VarInsnNode(ALOAD, 3));
        si.add(new JumpInsnNode(IFNULL, drop));
        si.add(new VarInsnNode(ALOAD, 3));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CONNECTION, "isConnected", "()Z", false));
        si.add(new JumpInsnNode(IFEQ, drop));
        si.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, pendingField, "L" + CONCURRENT_QUEUE + ";"));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CONCURRENT_QUEUE, "size", "()I", false));
        si.add(new IntInsnNode(SIPUSH, 128));
        si.add(new JumpInsnNode(IF_ICMPGE, drop));
        si.add(new FieldInsnNode(GETSTATIC, REGISTRY_CLASS, pendingField, "L" + CONCURRENT_QUEUE + ";"));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new MethodInsnNode(INVOKEVIRTUAL, CONCURRENT_QUEUE, "offer", "(Ljava/lang/Object;)Z", false));
        si.add(new InsnNode(POP));
        si.add(new FieldInsnNode(GETSTATIC, LOG_CLASS, "LOGGER", "L" + LOGGER + ";"));
        si.add(new FieldInsnNode(GETSTATIC, LOG_CLASS, "CORE", "L" + MARKER + ";"));
        si.add(new LdcInsnNode("Deferring zerocore:recipes_sync until RegistryAccess is available"));
        si.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "debug", "(L" + MARKER + ";Ljava/lang/String;)V", true));
        si.add(new InsnNode(RETURN));
        si.add(drop);
        si.add(new FrameNode(F_NEW, 4, new Object[]{SYNC_PAYLOAD, PAYLOAD_CTX, REGISTRY_ACCESS, CONNECTION}, 0, new Object[]{}));
        si.add(new FieldInsnNode(GETSTATIC, LOG_CLASS, "LOGGER", "L" + LOGGER + ";"));
        si.add(new FieldInsnNode(GETSTATIC, LOG_CLASS, "CORE", "L" + MARKER + ";"));
        si.add(new LdcInsnNode("Dropping zerocore:recipes_sync because RegistryAccess is unavailable"));
        si.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "debug", "(L" + MARKER + ";Ljava/lang/String;)V", true));
        si.add(new InsnNode(RETURN));
        si.add(applyNow);
        si.add(new FrameNode(F_NEW, 3, new Object[]{SYNC_PAYLOAD, PAYLOAD_CTX, REGISTRY_ACCESS}, 0, new Object[]{}));
        si.add(new MethodInsnNode(INVOKESTATIC, REGISTRY_CLASS, "oalgo$flushPendingSyncs", flushDesc, false));
        si.add(new VarInsnNode(ALOAD, 0));
        si.add(new VarInsnNode(ALOAD, 2));
        si.add(new MethodInsnNode(INVOKESTATIC, REGISTRY_CLASS, "oalgo$applySyncWithRegistry", applyDesc, false));
        si.add(new InsnNode(RETURN));
        onSync.instructions.clear();
        onSync.instructions.add(si);
        onSync.tryCatchBlocks.clear();
        onSync.localVariables = null;
        onSync.maxStack = 3;
        onSync.maxLocals = 4;
        return true;
    }

    static boolean patchModRecipeType(ClassNode cn, boolean checkOnly) {
        String getDesc = "()Ljava/util/List;";
        String implName = "oalgo$getRecipesImpl";
        String addDesc = "(L" + RECIPE + ";)V";
        String invDesc = "()V";

        MethodNode impl = findMethod(cn, implName, getDesc);
        MethodNode get = findMethod(cn, "getRecipes", getDesc);
        MethodNode add = findMethod(cn, "addRecipe", addDesc);
        MethodNode inv = findMethod(cn, "invalidateCache", invDesc);
        if (get == null || add == null || inv == null) {
            throw new IllegalStateException("Missing ModRecipeType methods");
        }
        boolean done = impl != null
            && (impl.access & ACC_SYNCHRONIZED) != 0
            && (add.access & ACC_SYNCHRONIZED) != 0
            && (inv.access & ACC_SYNCHRONIZED) != 0
            && hasCall(get, REGISTRY_CLASS, "oalgo$flushPendingSyncs", "()V");
        if (done) return false;
        if (impl != null) throw new IllegalStateException("Partial ModRecipeType patch state");
        if (checkOnly) return true;

        // Move original getRecipes body untouched into synchronized oalgo$getRecipesImpl
        get.name = implName;
        get.access = ACC_PRIVATE | ACC_SYNCHRONIZED | ACC_SYNTHETIC;

        // Thin wrapper: flush deferred syncs outside cache monitor, then call synchronized impl
        MethodNode wrapper = new MethodNode(
            ACC_PUBLIC,
            "getRecipes",
            getDesc,
            "()Ljava/util/List<Lnet/minecraft/world/item/crafting/RecipeHolder<TModRecipe;>;>;",
            null
        );
        InsnList wi = wrapper.instructions;
        wi.add(new MethodInsnNode(INVOKESTATIC, REGISTRY_CLASS, "oalgo$flushPendingSyncs", "()V", false));
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new MethodInsnNode(INVOKESPECIAL, RECIPE_TYPE_CLASS, implName, getDesc, false));
        wi.add(new InsnNode(ARETURN));
        wrapper.maxStack = 1;
        wrapper.maxLocals = 1;
        cn.methods.add(wrapper);

        // Synchronize invalidateCache
        inv.access |= ACC_SYNCHRONIZED;

        // Synchronize addRecipe with copy-on-write immutable snapshot publication
        add.access |= ACC_SYNCHRONIZED;
        LabelNode allocEmpty = new LabelNode();
        LabelNode copyDone = new LabelNode();
        LabelNode addRet = new LabelNode();
        InsnList ai = new InsnList();
        ai.add(new VarInsnNode(ALOAD, 1));
        ai.add(new TypeInsnNode(INSTANCEOF, MOD_RECIPE));
        ai.add(new JumpInsnNode(IFEQ, addRet));
        ai.add(new VarInsnNode(ALOAD, 1));
        ai.add(new TypeInsnNode(CHECKCAST, MOD_RECIPE));
        ai.add(new VarInsnNode(ASTORE, 2));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, MOD_RECIPE, "getType", "()L" + MOD_RECIPE_TYPE + ";", true));
        ai.add(new JumpInsnNode(IF_ACMPNE, addRet));
        ai.add(new FieldInsnNode(GETSTATIC, OBJECT_LISTS, "EMPTY_LIST", "L" + EMPTY_LIST_CLASS + ";"));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new FieldInsnNode(GETFIELD, RECIPE_TYPE_CLASS, "_cache", "L" + OBJECT_LIST + ";"));
        ai.add(new JumpInsnNode(IF_ACMPEQ, allocEmpty));
        ai.add(new TypeInsnNode(NEW, OBJECT_ARRAY_LIST));
        ai.add(new InsnNode(DUP));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new FieldInsnNode(GETFIELD, RECIPE_TYPE_CLASS, "_cache", "L" + OBJECT_LIST + ";"));
        ai.add(new MethodInsnNode(INVOKESPECIAL, OBJECT_ARRAY_LIST, "<init>", "(Ljava/util/Collection;)V", false));
        ai.add(new VarInsnNode(ASTORE, 3));
        ai.add(new JumpInsnNode(GOTO, copyDone));
        ai.add(allocEmpty);
        ai.add(new FrameNode(F_NEW, 3, new Object[]{RECIPE_TYPE_CLASS, RECIPE, MOD_RECIPE}, 0, new Object[]{}));
        ai.add(new TypeInsnNode(NEW, OBJECT_ARRAY_LIST));
        ai.add(new InsnNode(DUP));
        ai.add(new IntInsnNode(BIPUSH, 32));
        ai.add(new MethodInsnNode(INVOKESPECIAL, OBJECT_ARRAY_LIST, "<init>", "(I)V", false));
        ai.add(new VarInsnNode(ASTORE, 3));
        ai.add(copyDone);
        ai.add(new FrameNode(F_NEW, 4, new Object[]{RECIPE_TYPE_CLASS, RECIPE, MOD_RECIPE, OBJECT_LIST}, 0, new Object[]{}));
        ai.add(new VarInsnNode(ALOAD, 3));
        ai.add(new TypeInsnNode(NEW, RECIPE_HOLDER));
        ai.add(new InsnNode(DUP));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, MOD_RECIPE, "getRegistrationKey", "()Lnet/minecraft/resources/ResourceKey;", true));
        ai.add(new VarInsnNode(ALOAD, 2));
        ai.add(new MethodInsnNode(INVOKESPECIAL, RECIPE_HOLDER, "<init>", "(Lnet/minecraft/resources/ResourceKey;L" + RECIPE + ";)V", false));
        ai.add(new MethodInsnNode(INVOKEINTERFACE, OBJECT_LIST, "add", "(Ljava/lang/Object;)Z", true));
        ai.add(new InsnNode(POP));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new VarInsnNode(ALOAD, 3));
        ai.add(new FieldInsnNode(PUTFIELD, RECIPE_TYPE_CLASS, "_cache", "L" + OBJECT_LIST + ";"));
        ai.add(new VarInsnNode(ALOAD, 0));
        ai.add(new VarInsnNode(ALOAD, 3));
        ai.add(new MethodInsnNode(INVOKESTATIC, OBJECT_LISTS, "unmodifiable", "(L" + OBJECT_LIST + ";)L" + OBJECT_LIST + ";", false));
        ai.add(new FieldInsnNode(PUTFIELD, RECIPE_TYPE_CLASS, "_immutableCache", "L" + OBJECT_LIST + ";"));
        ai.add(addRet);
        ai.add(new FrameNode(F_NEW, 2, new Object[]{RECIPE_TYPE_CLASS, RECIPE}, 0, new Object[]{}));
        ai.add(new InsnNode(RETURN));
        add.instructions.clear();
        add.instructions.add(ai);
        add.tryCatchBlocks.clear();
        add.localVariables = null;
        add.maxStack = 5;
        add.maxLocals = 4;
        return true;
    }

    static byte[] verifyAndWrite(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (m.instructions.size() == 0) continue;
            try {
                Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
                a.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + cn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        ClassVisitor check = new CheckClassAdapter(cw, false);
        cn.accept(check);
        byte[] out = cw.toByteArray();
        // Re-read and verify serialized bytes with CheckClassAdapter + BasicVerifier
        ClassReader cr = new ClassReader(out);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode re = new ClassNode();
        cr.accept(re, 0);
        for (MethodNode m : re.methods) {
            if (m.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(re.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("Post-write BasicVerifier failed in " + re.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean process(String entry, byte[] data, boolean checkOnly, Path outFile) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = switch (entry) {
            case "it/zerono/mods/zerocore/lib/CodeHelper.class" -> patchCodeHelper(cn, checkOnly);
            case "it/zerono/mods/zerocore/internal/recipe/ModRecipeTypeRegistry.class" -> patchModRecipeTypeRegistry(cn, checkOnly);
            case "it/zerono/mods/zerocore/internal/recipe/ModRecipeType.class" -> patchModRecipeType(cn, checkOnly);
            default -> throw new IllegalArgumentException("Unknown entry: " + entry);
        };
        if (changed && !checkOnly) {
            Files.write(outFile, verifyAndWrite(cn));
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path work = Path.of(args[1]);
        boolean checkOnly = mode.equals("check");
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String entry = args[i];
            Path inFile = work.resolve("in_" + i + ".class");
            Path outFile = work.resolve("out_" + i + ".class");
            boolean ch = process(entry, Files.readAllBytes(inFile), checkOnly, outFile);
            if (ch) {
                pending++;
                System.out.println((checkOnly ? "PENDING " : "PATCHED ") + entry);
            } else {
                System.out.println("OK " + entry);
            }
        }
        System.exit(checkOnly && pending > 0 ? 1 : 0);
    }
}
"""


def _check_jij_and_dups(jar_path: Path) -> tuple[int, list[str], str | None]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
        return dups, bad_jij, zf.testzip()


def _run_java(mode: str, jar_path: Path) -> tuple[int, dict[str, bytes], str]:
    asm_jars = find_asm_jars()
    javac_bin, java_bin = find_java_tools()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="w6zerocore_") as tmp:
        td = Path(tmp)
        src = td / "PatchW6ZeroCoreER.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([str(javac_bin), "-cp", cp, "-d", str(td), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            for idx, entry in enumerate(TARGET_CLASSES, start=2):
                (td / f"in_{idx}.class").write_bytes(zf.read(entry))
        r = subprocess.run(
            [str(java_bin), "-cp", f"{td}{os.pathsep}{cp}", "PatchW6ZeroCoreER", mode, str(td), *TARGET_CLASSES],
            capture_output=True,
            text=True,
        )
        if mode == "apply" and r.returncode != 0:
            raise RuntimeError(f"PatchW6ZeroCoreER failed (rc={r.returncode}):\n{r.stdout}\n{r.stderr}")
        repls: dict[str, bytes] = {}
        if mode == "apply":
            for idx, entry in enumerate(TARGET_CLASSES, start=2):
                out_f = td / f"out_{idx}.class"
                if out_f.exists():
                    repls[entry] = out_f.read_bytes()
        return r.returncode, repls, r.stdout + r.stderr


def _apply_jar(jar_path: Path) -> tuple[bool, dict[str, bytes]]:
    _, repls, out = _run_java("apply", jar_path)
    print(out, end="")
    if repls:
        rewrite_jar_atomic(jar_path, repls)
        verify_zip_integrity(jar_path)
        return True, repls
    return False, {}


def _check_jar(jar_path: Path) -> int:
    rc, _, out = _run_java("check", jar_path)
    print(out, end="")
    return rc


def _self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w6zerocore_st_") as tmp:
        td = Path(tmp)
        j1 = td / "copy1.jar"
        j2 = td / "copy2.jar"
        shutil.copy2(jar_path, j1)
        shutil.copy2(jar_path, j2)

        neg_ok = (_check_jar(j1) == 1)
        _apply_jar(j1)
        h1 = sha256_file(j1)
        chk1 = (_check_jar(j1) == 0)

        changed2, _ = _apply_jar(j1)
        h1b = sha256_file(j1)
        idem_ok = (not changed2) and (h1 == h1b) and chk1

        _apply_jar(j2)
        h2 = sha256_file(j2)
        det_ok = (h1 == h2)

        dups, bad_jij, tzip = _check_jij_and_dups(j1)
        print(f"SELF-TEST: IDEM={idem_ok} DET={det_ok} NEG={neg_ok} testzip={tzip} dups={dups} bad_jij={bad_jij} sha256={h1}")
        if not (idem_ok and det_ok and neg_ok and tzip is None and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = (args.jar or args.pos_jar or DEFAULT_JAR).resolve()
    if args.check:
        sys.exit(_check_jar(jar_path))
    if args.self_test:
        _self_test(jar_path)
        return
    before_sha = sha256_file(jar_path)
    changed, repls = _apply_jar(jar_path)
    after_sha = sha256_file(jar_path)
    dups, bad_jij, tzip = _check_jij_and_dups(jar_path)
    print(f"DONE changed={changed} modified_classes={len(repls)} before={before_sha} after={after_sha} size={jar_path.stat().st_size} testzip={tzip} dups={dups} bad_jij={bad_jij}")


if __name__ == "__main__":
    main()
