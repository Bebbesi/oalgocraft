#!/usr/bin/env python3
"""p3h MC 26.4 patcher: fix AlmostUnified almostunified:hide item tag loss on MC 26.4.

Root cause:
  In MC 26.4, `TagLoader.loadTagsForExistingRegistries(ResourceManager, RegistryAccess)`
  loads each registry's tags via `loadPendingTags`:
    1. `built = loader.build(loader.load(rm))` -> triggers `AlmostUnified`'s
       `TagLoaderMixin.almostunified$onTagUpdate` (`@Inject(method="build", at=@At("RETURN"))`).
    2. Immediately after `build()` returns, `TagLoader.wrapTags(key, built)` copies
       `built` into an unmodifiable map and calls `registry.prepareTagReload(LoadResult)`.
  Because `tags/item` finishes before `tags/block`, `TagReloadHandler.run()` returns
  early during `tags/item` (`VANILLA_BLOCK_TAGS == null`), and `PendingTags<Item>` is
  immediately frozen WITHOUT AlmostUnified's tags. When `tags/block` finishes later,
  `TagReloadHandler.run()` mutates `VANILLA_ITEM_TAGS` (adding `almostunified:hide`
  for all unified duplicate items) on the already-copied dead map, so
  `BuiltInRegistries.ITEM` has 0 `almostunified:hide` entries and `AlmostJEI` hides 0 items.

Fix (`almostunified-neoforge-26.4-0.0.0.jar`, 2 classes):
  1. `com/almostreliable/unified/core/TagReloadHandler.class`:
     - Retain the raw `Map` passed to `initItemTags` and snapshot it into
       `oalgo$lastSealedItemTags` right after `VANILLA_ITEM_TAGS.seal()` in `run()`.
     - Add `oalgo$patchPendingTags(List<Registry.PendingTags<?>>)` to rebuild the
       `Registries.ITEM` `PendingTags` from `oalgo$lastSealedItemTags` via
       `BuiltInRegistries.ITEM.prepareTagReload(new TagLoader.LoadResult<>(...))`
       and swap it into the returned list.
  2. `com/almostreliable/unified/mixin/runtime/TagLoaderMixin.class`:
     - Add `@Inject(method = "loadTagsForExistingRegistries(...)", at = @At("RETURN"), cancellable = true)`
       calling `TagReloadHandler.oalgo$patchPendingTags(cir.getReturnValue())`.

Usage:
  python port/tools/patch_swarm_p3h_almostunified_hide_tags_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python port/tools/patch_swarm_p3h_almostunified_hide_tags_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "almostunified-neoforge-26.4-0.0.0.jar"
HANDLER_CLASS = "com/almostreliable/unified/core/TagReloadHandler.class"
MIXIN_CLASS = "com/almostreliable/unified/mixin/runtime/TagLoaderMixin.class"
ENTRY_TIME = (2026, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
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
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAlmostUnifiedHideTags {
    private static final String HANDLER = "com/almostreliable/unified/core/TagReloadHandler";
    private static final String WRAPPER = "com/almostreliable/unified/utils/VanillaTagWrapper";
    private static final String MIXIN = "com/almostreliable/unified/mixin/runtime/TagLoaderMixin";
    private static final String RAW_FIELD = "oalgo$rawItemTags";
    private static final String SEALED_FIELD = "oalgo$lastSealedItemTags";
    private static final String PATCH_HELPER = "oalgo$patchPendingTags";
    private static final String PATCH_HELPER_DESC = "(Ljava/util/List;)Ljava/util/List;";
    private static final String INJECT_METHOD = "almostunified$oalgoPatchPendingItemTags";
    private static final String INJECT_DESC =
            "(Lnet/minecraft/server/packs/resources/ResourceManager;"
                    + "Lnet/minecraft/core/RegistryAccess;"
                    + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
    private static final String TARGET_METHOD =
            "loadTagsForExistingRegistries("
                    + "Lnet/minecraft/server/packs/resources/ResourceManager;"
                    + "Lnet/minecraft/core/RegistryAccess;)Ljava/util/List;";

    private static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String DEFAULTED_REG = "net/minecraft/core/DefaultedRegistry";
    private static final String PENDING_TAGS = "net/minecraft/core/Registry$PendingTags";
    private static final String LOAD_RESULT = "net/minecraft/tags/TagLoader$LoadResult";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildPatchPendingTags() {
        // locals:
        // 0=pending(List), 1=itemTags(Map), 2=wrapped(HashMap), 3=iter(Iterator)
        // Loop 1: 4=entry(Map$Entry), 5=keyObj(Object), 6=valObj(Object), 7=list(List)
        // Loop 2: 4=replacement(PendingTags), 5=out(ArrayList), 6=replaced(int), 7=pIter(Iterator), 8=pObj(Object)
        MethodNode m = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                PATCH_HELPER,
                PATCH_HELPER_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lRetOrig = new LabelNode();
        LabelNode lMapLoop = new LabelNode();
        LabelNode lNotList = new LabelNode();
        LabelNode lPutWrapped = new LabelNode();
        LabelNode lMapDone = new LabelNode();
        LabelNode lPendLoop = new LabelNode();
        LabelNode lKeepOrig = new LabelNode();
        LabelNode lPendDone = new LabelNode();

        // Map itemTags = oalgo$lastSealedItemTags; oalgo$lastSealedItemTags = null;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HANDLER, SEALED_FIELD, "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HANDLER, SEALED_FIELD, "Ljava/util/Map;"));

        // if (itemTags == null || pending == null || pending.isEmpty()) return pending;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetOrig));

        // HashMap wrapped = new HashMap(itemTags.size());
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // Iterator iter = itemTags.entrySet().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lMapLoop);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                4,
                new Object[] { "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator" },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMapDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, IDENTIFIER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMapLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/Collection"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMapLoop));

        // List list = (valObj instanceof List) ? (List) valObj : List.copyOf((Collection) valObj);
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/List"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotList));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPutWrapped));

        il.add(lNotList);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                7,
                new Object[] {
                    "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator",
                    "java/util/Map$Entry", "java/lang/Object", "java/lang/Object"
                },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lPutWrapped);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                8,
                new Object[] {
                    "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator",
                    "java/util/Map$Entry", "java/lang/Object", "java/lang/Object", "java/util/List"
                },
                0,
                new Object[] {}));
        // wrapped.put(TagKey.create(Registries.ITEM, (Identifier) keyObj), list);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", "L" + RESOURCE_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                TAG_KEY,
                "create",
                "(L" + RESOURCE_KEY + ";L" + IDENTIFIER + ";)L" + TAG_KEY + ";",
                false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "java/util/HashMap",
                "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lMapLoop));

        il.add(lMapDone);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                4,
                new Object[] { "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator" },
                0,
                new Object[] {}));
        // Registry$PendingTags replacement = BuiltInRegistries.ITEM.prepareTagReload(
        //     new TagLoader$LoadResult(Registries.ITEM, Collections.unmodifiableMap(wrapped)));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
        il.add(new TypeInsnNode(Opcodes.NEW, LOAD_RESULT));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", "L" + RESOURCE_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/util/Collections",
                "unmodifiableMap",
                "(Ljava/util/Map;)Ljava/util/Map;",
                false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL,
                LOAD_RESULT,
                "<init>",
                "(L" + RESOURCE_KEY + ";Ljava/util/Map;)V",
                false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                REGISTRY,
                "prepareTagReload",
                "(L" + LOAD_RESULT + ";)L" + PENDING_TAGS + ";",
                true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // ArrayList out = new ArrayList(pending.size());
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // boolean replaced = false;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // Iterator pIter = pending.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lPendLoop);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                8,
                new Object[] {
                    "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator",
                    PENDING_TAGS, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"
                },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPendDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNE, lKeepOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PENDING_TAGS));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lKeepOrig));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "ITEM", "L" + RESOURCE_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PENDING_TAGS));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PENDING_TAGS, "key", "()L" + RESOURCE_KEY + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lKeepOrig));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPendLoop));

        il.add(lKeepOrig);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                9,
                new Object[] {
                    "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator",
                    PENDING_TAGS, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator", "java/lang/Object"
                },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPendLoop));

        il.add(lPendDone);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                8,
                new Object[] {
                    "java/util/List", "java/util/Map", "java/util/HashMap", "java/util/Iterator",
                    PENDING_TAGS, "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"
                },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                "java/util/Collections",
                "unmodifiableList",
                "(Ljava/util/List;)Ljava/util/List;",
                false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetOrig);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                2,
                new Object[] { "java/util/List", "java/util/Map" },
                0,
                new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 5;
        m.maxLocals = 9;
        return m;
    }

    private static MethodNode buildMixinInject() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                INJECT_METHOD,
                INJECT_DESC,
                null,
                null);
        AnnotationVisitor inj = m.visitAnnotation("Lorg/spongepowered/asm/mixin/injection/Inject;", true);
        AnnotationVisitor methodsArr = inj.visitArray("method");
        methodsArr.visit(null, TARGET_METHOD);
        methodsArr.visitEnd();
        AnnotationVisitor atArr = inj.visitArray("at");
        AnnotationVisitor atAnn = atArr.visitAnnotation(null, "Lorg/spongepowered/asm/mixin/injection/At;");
        atAnn.visit("value", "RETURN");
        atAnn.visitEnd();
        atArr.visitEnd();
        inj.visit("cancellable", Boolean.TRUE);
        inj.visitEnd();

        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        // List orig = (List) cir.getReturnValue();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "getReturnValue", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // List patched = TagReloadHandler.oalgo$patchPendingTags(orig);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLER, PATCH_HELPER, PATCH_HELPER_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // if (patched != orig) cir.setReturnValue(patched);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false));
        il.add(lRet);
        il.add(new FrameNode(
                Opcodes.F_APPEND,
                2,
                new Object[] { "java/util/List", "java/util/List" },
                0,
                null));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 2;
        m.maxLocals = 5;
        return m;
    }

    private static boolean patchHandler(Path p) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean changed = false;
        if (!hasField(cn, RAW_FIELD, "Ljava/util/Map;")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    RAW_FIELD,
                    "Ljava/util/Map;",
                    null,
                    null));
            changed = true;
        }
        if (!hasField(cn, SEALED_FIELD, "Ljava/util/Map;")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    SEALED_FIELD,
                    "Ljava/util/Map;",
                    null,
                    null));
            changed = true;
        }

        if (!hasMethod(cn, PATCH_HELPER, PATCH_HELPER_DESC)) {
            int initHooked = 0;
            int runHooked = 0;
            for (MethodNode m : cn.methods) {
                if ("initItemTags".equals(m.name) && "(Ljava/util/Map;)V".equals(m.desc)) {
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi
                                && fi.getOpcode() == Opcodes.PUTSTATIC
                                && HANDLER.equals(fi.owner)
                                && "VANILLA_ITEM_TAGS".equals(fi.name)) {
                            InsnList ins = new InsnList();
                            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, HANDLER, RAW_FIELD, "Ljava/util/Map;"));
                            ins.add(new InsnNode(Opcodes.ACONST_NULL));
                            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, HANDLER, SEALED_FIELD, "Ljava/util/Map;"));
                            m.instructions.insert(fi, ins);
                            initHooked++;
                            break;
                        }
                    }
                } else if ("run".equals(m.name) && "()V".equals(m.desc)) {
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof FieldInsnNode fi
                                && fi.getOpcode() == Opcodes.PUTSTATIC
                                && HANDLER.equals(fi.owner)
                                && "VANILLA_ITEM_TAGS".equals(fi.name)) {
                            InsnList ins = new InsnList();
                            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, HANDLER, RAW_FIELD, "Ljava/util/Map;"));
                            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, HANDLER, SEALED_FIELD, "Ljava/util/Map;"));
                            ins.add(new InsnNode(Opcodes.ACONST_NULL));
                            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, HANDLER, RAW_FIELD, "Ljava/util/Map;"));
                            m.instructions.insert(fi, ins);
                            runHooked++;
                            break;
                        }
                    }
                }
            }
            if (initHooked != 1 || runHooked != 1) {
                throw new IllegalStateException(
                        "Unexpected TagReloadHandler hooks: init=" + initHooked + " run=" + runHooked);
            }
            cn.methods.add(buildPatchPendingTags());
            changed = true;
        }

        if (changed) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(new CheckClassAdapter(cw, true));
            byte[] out = cw.toByteArray();
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Files.write(p, out);
        }
        return changed;
    }

    private static boolean patchMixin(Path p) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean changed = false;
        if (!hasMethod(cn, INJECT_METHOD, INJECT_DESC)) {
            cn.methods.add(buildMixinInject());
            changed = true;
        }

        if (changed) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(new CheckClassAdapter(cw, true));
            byte[] out = cw.toByteArray();
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Files.write(p, out);
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean c1 = patchHandler(Path.of(args[0]));
        boolean c2 = patchMixin(Path.of(args[1]));
        System.out.println((c1 || c2) ? "1" : "0");
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\oalgocraft\_build")):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchAlmostUnifiedHideTags.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(cand, "r") as z:
                        names = set(z.namelist())
                        if HANDLER_CLASS not in names or MIXIN_CLASS not in names:
                            continue
                except zipfile.BadZipFile:
                    continue
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    out.append(rp)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if HANDLER_CLASS not in names or MIXIN_CLASS not in names:
            raise RuntimeError(f"Expected AlmostUnified classes not found in {jar_path}")
        raw_handler = z.read(HANDLER_CLASS)
        raw_mixin = z.read(MIXIN_CLASS)

    f_handler = tmp / "TagReloadHandler.class"
    f_mixin = tmp / "TagLoaderMixin.class"
    f_handler.write_bytes(raw_handler)
    f_mixin.write_bytes(raw_mixin)

    res = subprocess.run(
        [java, "-cp", cp, "PatchAlmostUnifiedHideTags", str(f_handler), str(f_mixin)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = res.stdout.strip() == "1"
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (AlmostUnified hide tags)")
        return 1

    repl = {
        HANDLER_CLASS: f_handler.read_bytes(),
        MIXIN_CLASS: f_mixin.read_bytes(),
    }
    out_fd, out_name = tempfile.mkstemp(prefix=".p3h_au_hide_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = repl.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(
            f"PATCHED: {jar_path} ("
            f"TagReloadHandler {len(raw_handler)}->{len(repl[HANDLER_CLASS])}B, "
            f"TagLoaderMixin {len(raw_mixin)}->{len(repl[MIXIN_CLASS])}B)"
        )
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or almostunified jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3h_au_hide_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
