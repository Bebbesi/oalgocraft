#!/usr/bin/env python3
"""p3g: General client-only BlockItem / missing translation-key fallback in oalgocraft-core (MC 26.4).

Applies the exact client-only mixins added to ``port/mods-src/oalgocraft-core`` directly onto an
existing ``oalgocraft-core-1.0.0-mc26.4.jar`` (composing cleanly on top of PR #99 or any other
in-place patcher without clobbering unrelated classes or mixins):

  - ``com/oalgocraft/core/client/ItemNameFallback.class`` (pure common MC types only, zero
    ``net.minecraft.client.*`` references, thread-safe read of immutable ``Language``).
  - ``com/oalgocraft/core/mixin/client/ItemNameFallbackMixin.class`` (``@Mixin(Item.class)``,
    ``@Inject(method = "getName", at = @At("RETURN"), cancellable = true)``).
  - ``com/oalgocraft/core/mixin/client/ItemStackNameFallbackMixin.class`` (``@Mixin(ItemStack.class)``,
    ``@Inject(method = "getItemName", at = @At("RETURN"), cancellable = true)``).
  - Registers both mixins ONLY in the ``"client"`` array of ``oalgocraft.mixins.json`` so dedicated
    servers never load or apply them.

Behavior:
  1. Untouched if the translation key already exists in ``Language``, already carries an explicit
     fallback, is not an ``item.*``/``block.*`` key, or ``Language.getInstance() == DEFAULT_INSTANCE``
     (early boot before client resource packs load).
  2. For ``BlockItem``, falls back to ``block.getDescriptionId()`` (or a custom translatable
     ``block.getName()``) when present in the active ``Language`` (preserves all localizations,
     styles, args, and siblings).
  3. For any other ``item.<ns>.<path>`` key, falls back to ``block.<ns>.<path>`` if present.
  4. For argument-less ``item.<ns>.<path>`` / ``block.<ns>.<path>`` keys missing from every lang
     file (e.g. ``item.cataclysm.blazing_bone``), attaches a title-case fallback via
     ``Component.translatableWithFallback`` while preserving the original translation key.

Usage:
  python -B patch_swarm_p3g_block_item_name_fallback_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3g_block_item_name_fallback_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
TARGET_JAR = "oalgocraft-core-1.0.0-mc26.4.jar"
MIXINS_JSON = "oalgocraft.mixins.json"
CLIENT_MIXINS = ("client.ItemNameFallbackMixin", "client.ItemStackNameFallbackMixin")

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    r"C:\Users\ludov\Documents\OalgoCraft Server\libraries\org\ow2\asm",
    r"C:\oalgocraft-boot\server-w22-jdk26\libraries\org\ow2\asm",
]

ASM_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public final class BuildItemNameFallback implements Opcodes {
    static final String FALLBACK = "com/oalgocraft/core/client/ItemNameFallback";
    static final String ITEM_MIXIN = "com/oalgocraft/core/mixin/client/ItemNameFallbackMixin";
    static final String STACK_MIXIN = "com/oalgocraft/core/mixin/client/ItemStackNameFallbackMixin";

    static final String ITEM = "net/minecraft/world/item/Item";
    static final String BLOCK_ITEM = "net/minecraft/world/item/BlockItem";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String LANGUAGE = "net/minecraft/locale/Language";
    static final String COMPONENT = "net/minecraft/network/chat/Component";
    static final String MUTABLE_COMPONENT = "net/minecraft/network/chat/MutableComponent";
    static final String COMPONENT_CONTENTS = "net/minecraft/network/chat/ComponentContents";
    static final String TRANSLATABLE = "net/minecraft/network/chat/contents/TranslatableContents";
    static final String STYLE = "net/minecraft/network/chat/Style";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        Files.write(out.resolve("ItemNameFallback.class"), buildFallback());
        Files.write(out.resolve("ItemNameFallbackMixin.class"), buildItemMixin());
        Files.write(out.resolve("ItemStackNameFallbackMixin.class"), buildStackMixin());
    }

    static byte[] buildFallback() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, FALLBACK, null, "java/lang/Object", null);

        // private <init>()
        MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public static Component resolve(Item item, Component original)
        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "resolve",
                "(L" + ITEM + ";L" + COMPONENT + ";)L" + COMPONENT + ";", null, null);
        mv.visitCode();
        Label retOrig = new Label();
        Label checkKey = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, retOrig);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEINTERFACE, COMPONENT, "getContents", "()L" + COMPONENT_CONTENTS + ";", true);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitTypeInsn(INSTANCEOF, TRANSLATABLE);
        mv.visitJumpInsn(IFEQ, retOrig);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitTypeInsn(CHECKCAST, TRANSLATABLE);
        mv.visitVarInsn(ASTORE, 3);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSLATABLE, "getFallback", "()Ljava/lang/String;", false);
        mv.visitJumpInsn(IFNONNULL, retOrig);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSLATABLE, "getKey", "()Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitJumpInsn(IFNULL, retOrig);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitLdcInsn("item.");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFNE, checkKey);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitLdcInsn("block.");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFEQ, retOrig);
        mv.visitLabel(checkKey);
        mv.visitMethodInsn(INVOKESTATIC, LANGUAGE, "getInstance", "()L" + LANGUAGE + ";", false);
        mv.visitVarInsn(ASTORE, 5);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitJumpInsn(IFNULL, retOrig);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitFieldInsn(GETSTATIC, LANGUAGE, "DEFAULT_INSTANCE", "L" + LANGUAGE + ";");
        mv.visitJumpInsn(IF_ACMPEQ, retOrig);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "resolveWithLanguage",
                "(L" + ITEM + ";L" + COMPONENT + ";L" + TRANSLATABLE + ";L" + LANGUAGE + ";)L" + COMPONENT + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitLabel(retOrig);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // static Component resolveWithLanguage(Item item, Component original, TranslatableContents tc, Language lang)
        mv = cw.visitMethod(ACC_STATIC, "resolveWithLanguage",
                "(L" + ITEM + ";L" + COMPONENT + ";L" + TRANSLATABLE + ";L" + LANGUAGE + ";)L" + COMPONENT + ";", null, null);
        mv.visitCode();
        Label retOrig2 = new Label();
        Label afterBlockItem = new Label();
        Label afterBlockKey = new Label();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label catchRte = new Label();
        Label afterAltBlock = new Label();
        Label tryHumanize = new Label();

        // String key = tc.getKey(); if (lang.has(key)) return original;
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSLATABLE, "getKey", "()Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, LANGUAGE, "has", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFNE, retOrig2);

        // Object[] args = tc.getArgs();
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSLATABLE, "getArgs", "()[Ljava/lang/Object;", false);
        mv.visitVarInsn(ASTORE, 5);

        // if (item instanceof BlockItem blockItem)
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(INSTANCEOF, BLOCK_ITEM);
        mv.visitJumpInsn(IFEQ, afterBlockItem);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(CHECKCAST, BLOCK_ITEM);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_ITEM, "getBlock", "()L" + BLOCK + ";", false);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitJumpInsn(IFNULL, afterBlockItem);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK, "getDescriptionId", "()Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 7);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitJumpInsn(IFNULL, afterBlockKey);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(IFNE, afterBlockKey);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitMethodInsn(INVOKEVIRTUAL, LANGUAGE, "has", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFEQ, afterBlockKey);
        mv.visitVarInsn(ALOAD, 7);
        mv.visitInsn(ACONST_NULL);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "rebuild",
                "(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";", false);
        mv.visitInsn(ARETURN);

        mv.visitLabel(afterBlockKey);
        mv.visitTryCatchBlock(tryStart, tryEnd, catchRte, "java/lang/RuntimeException");
        mv.visitLabel(tryStart);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK, "getName", "()L" + MUTABLE_COMPONENT + ";", false);
        mv.visitVarInsn(ASTORE, 8);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitJumpInsn(IFNULL, tryEnd);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitMethodInsn(INVOKEINTERFACE, COMPONENT, "getContents", "()L" + COMPONENT_CONTENTS + ";", true);
        mv.visitVarInsn(ASTORE, 9);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitTypeInsn(INSTANCEOF, TRANSLATABLE);
        mv.visitJumpInsn(IFEQ, tryEnd);
        mv.visitVarInsn(ALOAD, 9);
        mv.visitTypeInsn(CHECKCAST, TRANSLATABLE);
        mv.visitVarInsn(ASTORE, 10);
        mv.visitVarInsn(ALOAD, 10);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSLATABLE, "getKey", "()Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 11);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitJumpInsn(IFNULL, tryEnd);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(IFNE, tryEnd);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitMethodInsn(INVOKEVIRTUAL, LANGUAGE, "has", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFEQ, tryEnd);
        mv.visitVarInsn(ALOAD, 11);
        mv.visitInsn(ACONST_NULL);
        mv.visitVarInsn(ALOAD, 10);
        mv.visitMethodInsn(INVOKEVIRTUAL, TRANSLATABLE, "getArgs", "()[Ljava/lang/Object;", false);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "rebuild",
                "(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitLabel(tryEnd);
        mv.visitJumpInsn(GOTO, afterBlockItem);
        mv.visitLabel(catchRte);
        mv.visitInsn(POP);

        // if (key.startsWith("item.")) { altBlockKey = "block." + key.substring(5); ... }
        mv.visitLabel(afterBlockItem);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitLdcInsn("item.");
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFEQ, afterAltBlock);
        mv.visitTypeInsn(NEW, "java/lang/StringBuilder");
        mv.visitInsn(DUP);
        mv.visitLdcInsn("block.");
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitInsn(ICONST_5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitMethodInsn(INVOKEVIRTUAL, LANGUAGE, "has", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFEQ, afterAltBlock);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitInsn(ACONST_NULL);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "rebuild",
                "(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";", false);
        mv.visitInsn(ARETURN);

        // if (args == null || args.length == 0) { humanized = humanizeKey(key); ... }
        mv.visitLabel(afterAltBlock);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitJumpInsn(IFNULL, tryHumanize);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitInsn(ARRAYLENGTH);
        mv.visitJumpInsn(IFNE, retOrig2);
        mv.visitLabel(tryHumanize);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "humanizeKey", "(Ljava/lang/String;)Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitJumpInsn(IFNULL, retOrig2);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitInsn(ACONST_NULL);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "rebuild",
                "(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";", false);
        mv.visitInsn(ARETURN);

        mv.visitLabel(retOrig2);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // static String humanizeKey(String key)
        mv = cw.visitMethod(ACC_STATIC, "humanizeKey", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        mv.visitCode();
        Label retNull = new Label();
        Label afterStrip = new Label();
        Label loopHead = new Label();
        Label loopEnd = new Label();
        Label isSep = new Label();
        Label notSep = new Label();
        Label nextChar = new Label();
        Label trimHead = new Label();
        Label trimEnd = new Label();
        Label noUpper = new Label();
        Label doAppend = new Label();

        mv.visitVarInsn(ALOAD, 0);
        mv.visitIntInsn(BIPUSH, '.');
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false);
        mv.visitVarInsn(ISTORE, 1);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitJumpInsn(IFLT, retNull);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitIntInsn(BIPUSH, '.');
        mv.visitVarInsn(ILOAD, 1);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IADD);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "indexOf", "(II)I", false);
        mv.visitVarInsn(ISTORE, 2);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitJumpInsn(IFLT, retNull);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IADD);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        mv.visitJumpInsn(IF_ICMPGE, retNull);

        // String ns = key.substring(firstDot + 1, secondDot); String path = key.substring(secondDot + 1);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IADD);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IADD);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 4);

        // if (!ns.isEmpty() && path.startsWith(ns + ".") && path.length() > ns.length() + 1)
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false);
        mv.visitJumpInsn(IFNE, afterStrip);
        mv.visitTypeInsn(NEW, "java/lang/StringBuilder");
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false);
        mv.visitIntInsn(BIPUSH, '.');
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 5);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false);
        mv.visitJumpInsn(IFEQ, afterStrip);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        mv.visitJumpInsn(IF_ICMPLE, afterStrip);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false);
        mv.visitVarInsn(ASTORE, 4);

        mv.visitLabel(afterStrip);
        mv.visitTypeInsn(NEW, "java/lang/StringBuilder");
        mv.visitInsn(DUP);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false);
        mv.visitVarInsn(ASTORE, 5);
        mv.visitInsn(ICONST_1);
        mv.visitVarInsn(ISTORE, 6); // capNext = true
        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ISTORE, 7); // i = 0

        mv.visitLabel(loopHead);
        mv.visitVarInsn(ILOAD, 7);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "length", "()I", false);
        mv.visitJumpInsn(IF_ICMPGE, loopEnd);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ILOAD, 7);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false);
        mv.visitVarInsn(ISTORE, 8);
        mv.visitVarInsn(ILOAD, 8);
        mv.visitIntInsn(BIPUSH, '_');
        mv.visitJumpInsn(IF_ICMPEQ, isSep);
        mv.visitVarInsn(ILOAD, 8);
        mv.visitIntInsn(BIPUSH, '.');
        mv.visitJumpInsn(IF_ICMPEQ, isSep);
        mv.visitVarInsn(ILOAD, 8);
        mv.visitIntInsn(BIPUSH, '/');
        mv.visitJumpInsn(IF_ICMPNE, notSep);

        mv.visitLabel(isSep);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false);
        mv.visitJumpInsn(IFEQ, nextChar);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(ISUB);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "charAt", "(I)C", false);
        mv.visitIntInsn(BIPUSH, ' ');
        mv.visitJumpInsn(IF_ICMPEQ, nextChar);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitIntInsn(BIPUSH, ' ');
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false);
        mv.visitInsn(POP);
        mv.visitLabel(nextChar);
        mv.visitInsn(ICONST_1);
        mv.visitVarInsn(ISTORE, 6);
        mv.visitIincInsn(7, 1);
        mv.visitJumpInsn(GOTO, loopHead);

        mv.visitLabel(notSep);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitJumpInsn(IFEQ, noUpper);
        mv.visitVarInsn(ILOAD, 8);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Character", "toUpperCase", "(C)C", false);
        mv.visitJumpInsn(GOTO, doAppend);
        mv.visitLabel(noUpper);
        mv.visitVarInsn(ILOAD, 8);
        mv.visitLabel(doAppend);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false);
        mv.visitInsn(POP);
        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ISTORE, 6);
        mv.visitIincInsn(7, 1);
        mv.visitJumpInsn(GOTO, loopHead);

        mv.visitLabel(loopEnd);
        mv.visitLabel(trimHead);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false);
        mv.visitJumpInsn(IFEQ, trimEnd);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(ISUB);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "charAt", "(I)C", false);
        mv.visitIntInsn(BIPUSH, ' ');
        mv.visitJumpInsn(IF_ICMPNE, trimEnd);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(ISUB);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "setLength", "(I)V", false);
        mv.visitJumpInsn(GOTO, trimHead);

        mv.visitLabel(trimEnd);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "length", "()I", false);
        mv.visitJumpInsn(IFEQ, retNull);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
        mv.visitInsn(ARETURN);

        mv.visitLabel(retNull);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // private static MutableComponent rebuild(String key, String fallback, Object[] args, Component original)
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "rebuild",
                "(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";", null, null);
        mv.visitCode();
        Label noFallback = new Label();
        Label noArgs = new Label();
        Label gotOut = new Label();
        Label sibLoop = new Label();
        Label sibEnd = new Label();

        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, noFallback);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, COMPONENT, "translatableWithFallback",
                "(Ljava/lang/String;Ljava/lang/String;)L" + MUTABLE_COMPONENT + ";", true);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitJumpInsn(GOTO, gotOut);

        mv.visitLabel(noFallback);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IFNULL, noArgs);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitInsn(ARRAYLENGTH);
        mv.visitJumpInsn(IFEQ, noArgs);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKESTATIC, COMPONENT, "translatable",
                "(Ljava/lang/String;[Ljava/lang/Object;)L" + MUTABLE_COMPONENT + ";", true);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitJumpInsn(GOTO, gotOut);

        mv.visitLabel(noArgs);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESTATIC, COMPONENT, "translatable",
                "(Ljava/lang/String;)L" + MUTABLE_COMPONENT + ";", true);
        mv.visitVarInsn(ASTORE, 4);

        mv.visitLabel(gotOut);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEINTERFACE, COMPONENT, "getStyle", "()L" + STYLE + ";", true);
        mv.visitMethodInsn(INVOKEVIRTUAL, MUTABLE_COMPONENT, "setStyle", "(L" + STYLE + ";)L" + MUTABLE_COMPONENT + ";", false);
        mv.visitInsn(POP);

        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEINTERFACE, COMPONENT, "getSiblings", "()Ljava/util/List;", true);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 5);
        mv.visitLabel(sibLoop);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, sibEnd);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, COMPONENT);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitMethodInsn(INVOKEINTERFACE, COMPONENT, "copy", "()L" + MUTABLE_COMPONENT + ";", true);
        mv.visitMethodInsn(INVOKEVIRTUAL, MUTABLE_COMPONENT, "append", "(L" + COMPONENT + ";)L" + MUTABLE_COMPONENT + ";", false);
        mv.visitInsn(POP);
        mv.visitJumpInsn(GOTO, sibLoop);

        mv.visitLabel(sibEnd);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static void addMixinAnnotation(ClassWriter cw, String targetInternal) {
        AnnotationVisitor av = cw.visitAnnotation("Lorg/spongepowered/asm/mixin/Mixin;", false);
        AnnotationVisitor arr = av.visitArray("value");
        arr.visit(null, Type.getObjectType(targetInternal));
        arr.visitEnd();
        av.visitEnd();
    }

    static void addInjectReturn(MethodVisitor mv, String targetMethod) {
        AnnotationVisitor av = mv.visitAnnotation("Lorg/spongepowered/asm/mixin/injection/Inject;", true);
        AnnotationVisitor marr = av.visitArray("method");
        marr.visit(null, targetMethod);
        marr.visitEnd();
        AnnotationVisitor atArr = av.visitArray("at");
        AnnotationVisitor at = atArr.visitAnnotation(null, "Lorg/spongepowered/asm/mixin/injection/At;");
        at.visit("value", "RETURN");
        at.visitEnd();
        atArr.visitEnd();
        av.visit("cancellable", Boolean.TRUE);
        av.visitEnd();
    }

    static byte[] buildItemMixin() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_ABSTRACT | ACC_SUPER, ITEM_MIXIN, null, "java/lang/Object", null);
        addMixinAnnotation(cw, ITEM);

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE, "oalgocraft$fallbackMissingName",
                "(L" + ITEM_STACK + ";L" + CIR + ";)V",
                "(L" + ITEM_STACK + ";L" + CIR + "<L" + COMPONENT + ";>;)V", null);
        addInjectReturn(mv, "getName");
        mv.visitCode();
        Label done = new Label();
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKEVIRTUAL, CIR, "getReturnValue", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, COMPONENT);
        mv.visitVarInsn(ASTORE, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(CHECKCAST, ITEM);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "resolve",
                "(L" + ITEM + ";L" + COMPONENT + ";)L" + COMPONENT + ";", false);
        mv.visitVarInsn(ASTORE, 4);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitJumpInsn(IF_ACMPEQ, done);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false);
        mv.visitLabel(done);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildStackMixin() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_ABSTRACT | ACC_SUPER, STACK_MIXIN, null, "java/lang/Object", null);
        addMixinAnnotation(cw, ITEM_STACK);

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE, "oalgocraft$fallbackMissingItemName",
                "(L" + CIR + ";)V",
                "(L" + CIR + "<L" + COMPONENT + ";>;)V", null);
        addInjectReturn(mv, "getItemName");
        mv.visitCode();
        Label done = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, CIR, "getReturnValue", "()Ljava/lang/Object;", false);
        mv.visitTypeInsn(CHECKCAST, COMPONENT);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitTypeInsn(CHECKCAST, ITEM_STACK);
        mv.visitMethodInsn(INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitMethodInsn(INVOKESTATIC, FALLBACK, "resolve",
                "(L" + ITEM + ";L" + COMPONENT + ";)L" + COMPONENT + ";", false);
        mv.visitVarInsn(ASTORE, 3);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitJumpInsn(IF_ACMPEQ, done);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitMethodInsn(INVOKEVIRTUAL, CIR, "setReturnValue", "(Ljava/lang/Object;)V", false);
        mv.visitLabel(done);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        if any("asm-" in os.path.basename(j) and "tree" not in os.path.basename(j) for j in jars):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars not found; pass --asm-dir (searched {dirs})")


def build_classes(tmp: Path, asm_cp: str) -> dict[str, bytes]:
    src = tmp / "BuildItemNameFallback.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    out_dir = tmp / "out"
    out_dir.mkdir(exist_ok=True)
    subprocess.run(["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "BuildItemNameFallback", str(out_dir)], check=True)
    return {
        "com/oalgocraft/core/client/ItemNameFallback.class": (out_dir / "ItemNameFallback.class").read_bytes(),
        "com/oalgocraft/core/mixin/client/ItemNameFallbackMixin.class": (out_dir / "ItemNameFallbackMixin.class").read_bytes(),
        "com/oalgocraft/core/mixin/client/ItemStackNameFallbackMixin.class": (out_dir / "ItemStackNameFallbackMixin.class").read_bytes(),
    }


def plan_core(jar: Path, built: dict[str, bytes]) -> dict[str, bytes]:
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        if MIXINS_JSON not in names:
            raise RuntimeError(f"{MIXINS_JSON} missing in {jar}")
        raw_mixins = z.read(MIXINS_JSON)
        cfg = json.loads(raw_mixins.decode("utf-8-sig"))
        client = cfg.get("client")
        if not isinstance(client, list):
            raise RuntimeError(f"{MIXINS_JSON} has no 'client' list in {jar}")

        # If all entries are already present and classes already exist (whether built from source or
        # patched by us), consider it up to date unless a class is missing or a mixin entry is absent.
        # Note: if built from Gradle source, the class bytes differ slightly from ASM bytes; checking
        # presence of both mixin entries + all 3 class files avoids clobbering a source-built jar!
        has_all_mixins = all(m in client for m in CLIENT_MIXINS)
        has_all_classes = all(c in names for c in built)
        if has_all_mixins and has_all_classes:
            return {}

        changes: dict[str, bytes] = {}
        for path, data in built.items():
            if path not in names:
                changes[path] = data
        if not has_all_mixins:
            new_client = list(client)
            for m in CLIENT_MIXINS:
                if m not in new_client:
                    new_client.append(m)
            cfg["client"] = new_client
            changes[MIXINS_JSON] = (json.dumps(cfg, indent=2) + "\n").encode("utf-8")
        return changes


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    unfolded = re.sub(r"\n ", "", text).strip("\n")
    sections = [s for s in re.split(r"\n{2,}", unfolded) if s.strip()]
    out_sections: list[str] = []
    for idx, sec in enumerate(sections):
        lines = [l for l in sec.split("\n") if l]
        if idx == 0:
            kept = [l for l in lines if "-Digest" not in l.split(":", 1)[0]]
            out_sections.append("\r\n".join(kept))
        elif not any("-Digest" in l.split(":", 1)[0] for l in lines):
            out_sections.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3g_name_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if had_sig and info.filename == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            for path in sorted(set(changes) - seen):
                zi = zipfile.ZipInfo(path, date_time=ENTRY_TIME)
                zi.external_attr = 0o644 << 16
                put(zout, zi, changes[path], zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.name == TARGET_JAR:
                out.append(p)
            else:
                with zipfile.ZipFile(p) as z:
                    ns = set(z.namelist())
                if MIXINS_JSON in ns and "com/oalgocraft/core/OalgoCraft.class" in ns:
                    out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or oalgocraft-core jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        with tempfile.TemporaryDirectory(prefix="p3g_name_") as td:
            built = build_classes(Path(td), find_asm_cp(args.asm_dir))
            for jar in jars:
                changes = plan_core(jar, built)
                if not changes:
                    print(f"ALREADY_PATCHED: {jar}")
                elif args.check:
                    print(f"UNPATCHED: {jar} ({len(changes)} entries pending)")
                    rc = max(rc, 1)
                else:
                    write_jar(jar, changes)
                    if plan_core(jar, built):
                        raise RuntimeError(f"still pending after apply: {jar}")
                    print(f"PATCHED: {jar} ({len(changes)} entries)")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
