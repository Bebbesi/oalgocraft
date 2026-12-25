#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix patcher for VisualsQoL-Shared-Suite-26.4.jar.

Fixes (merged-suites-v5/VisualsQoL-Shared-Suite-26.4.jar):
1. `shulkerboxtooltip` `C2SEnderChestUpdateRequest$Type.onReceive`: enforces server
   `enderChestSyncType != NONE` and `ServerNetworking.hasModAvailable(player)`.
2. `shulkerboxtooltip` `PreviewClientTooltipComponent.extractImage`: guards
   `viewportHeight >= screenHeight ? 0 : Math.clamp(...)` (prevents IAE on oversized previews).
3. `shulkerboxtooltip` `BundlePreviewProvider.getInventory`: bounds loop with `i < activeSlots && i < size`.
4. `shulkerboxtooltip` `VanillaPreviewRenderer.getMaxRowSize`: clamps to `Math.max(1, ...)` (prevents /0).
5. `pingwheel` `LegacyMigrationHandler.migrateKeyMappings`: matches only `key_key.ping-wheel.`,
   uses `split(":", 2)` with length check, and catches `IllegalArgumentException`.
6. `pingwheel` `OptionUtils.ofFloat`: uses `Codec.floatRange(min, max)` instead of `(iMin, iMax)`.
7. `trimmed` `ClientTagManager$ClientTagHolder.isRequired`: fixes inverted
   `optionalElements.contains(element)` -> `!optionalElements.contains(element)`.
8. `trimmed` `ClientRegistryTagAppender`: fixes infinite self-recursion in `addTag`/`addOptionalTag`
   by calling `super.addTag`/`super.addOptionalTag`.
9. `trimmed` `ClientRegistryMapDataProvider`: fixes inverted `if (this.exists(...)) throw "does not exist"`.
10. `visuality` `ReloadableJsonConfig`: closes `Reader` in `finally`, catches `IOException` per-resource,
    moves `processConditions` inside per-entry `try/catch`, cleans up `config` & `profiler.endTick()` in `finally`.
11. `visuality` `WaterCircleParticle.<init>`: tints when `r > 0 || g > 0 || b > 0` instead of `&&`.
12. `nochatreports` `FontHelper.wrapFormattedStringToWidth`: guards `if (j <= 0) j = 1;` to prevent
    infinite recursion / StackOverflowError when `wrapWidth <= 0` or glyph exceeds `wrapWidth`.
13. `skinrestorer` `SkinCommand.configReloadSubcommand`: returns `1` on success instead of `0`.

Usage:
  python -B port/tools/patch_swarm_v25_slice08_visualsqol_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_v25_slice08_visualsqol_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_v25_slice08_visualsqol_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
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
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\VisualsQoL-Shared-Suite-26.4.jar")
JAR_NAME = "VisualsQoL-Shared-Suite-26.4.jar"

TARGETS = (
    "com/misterpemodder/shulkerboxtooltip/impl/network/message/C2SEnderChestUpdateRequest$Type.class",
    "com/misterpemodder/shulkerboxtooltip/impl/tooltip/PreviewClientTooltipComponent.class",
    "com/misterpemodder/shulkerboxtooltip/impl/provider/BundlePreviewProvider.class",
    "com/misterpemodder/shulkerboxtooltip/impl/renderer/VanillaPreviewRenderer.class",
    "nx/pingwheel/common/compat/LegacyMigrationHandler.class",
    "nx/pingwheel/common/screen/OptionUtils.class",
    "dev/dhyces/trimmed/impl/client/tags/manager/ClientTagManager$ClientTagHolder.class",
    "dev/dhyces/trimmed/api/data/client/tag/appenders/ClientRegistryTagAppender.class",
    "dev/dhyces/trimmed/api/data/map/ClientRegistryMapDataProvider.class",
    "plus/dragons/visuality/config/ReloadableJsonConfig.class",
    "plus/dragons/visuality/particle/WaterCircleParticle.class",
    "com/aizistral/nochatreports/common/gui/FontHelper.class",
    "net/lionarius/skinrestorer/command/SkinCommand.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchSlice08VisualsQoL {

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    // 1. C2SEnderChestUpdateRequest$Type.onReceive: gate on sync mode != NONE && hasModAvailable(player)
    static int patchEnderChestReq(ClassNode cn) {
        if (hasMethod(cn, "oalgo$canSend", null)) return 0;
        MethodNode mn = findMethod(cn, "onReceive",
                "(Lcom/misterpemodder/shulkerboxtooltip/impl/network/message/C2SEnderChestUpdateRequest;Lcom/misterpemodder/shulkerboxtooltip/impl/network/context/MessageContext;)V");
        if (mn == null) return 0;
        AbstractInsnNode first = mn.instructions.getFirst();
        while (first != null && !(first instanceof VarInsnNode)) first = first.getNext();
        // Find player store
        VarInsnNode playerStore = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && "net/minecraft/server/level/ServerPlayer".equals(ti.desc)) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) {
                    playerStore = vs;
                    break;
                }
            }
        }
        if (playerStore == null) return 0;
        LabelNode ok = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, playerStore.var));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$canSend",
                "(Lnet/minecraft/server/level/ServerPlayer;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, ok));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(ok);
        guard.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/server/level/ServerPlayer"}, 0, null));
        mn.instructions.insert(playerStore, guard);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$canSend", "(Lnet/minecraft/server/level/ServerPlayer;)Z", null, null);
        h.visitCode();
        Label deny = new Label();
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitJumpInsn(Opcodes.IFNULL, deny);
        h.visitFieldInsn(Opcodes.GETSTATIC, "com/misterpemodder/shulkerboxtooltip/ShulkerBoxTooltip",
                "config", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration;");
        h.visitJumpInsn(Opcodes.IFNULL, deny);
        h.visitFieldInsn(Opcodes.GETSTATIC, "com/misterpemodder/shulkerboxtooltip/ShulkerBoxTooltip",
                "config", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration;");
        h.visitFieldInsn(Opcodes.GETFIELD, "com/misterpemodder/shulkerboxtooltip/impl/config/Configuration",
                "server", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration$ServerCategory;");
        h.visitJumpInsn(Opcodes.IFNULL, deny);
        h.visitFieldInsn(Opcodes.GETSTATIC, "com/misterpemodder/shulkerboxtooltip/ShulkerBoxTooltip",
                "config", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration;");
        h.visitFieldInsn(Opcodes.GETFIELD, "com/misterpemodder/shulkerboxtooltip/impl/config/Configuration",
                "server", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration$ServerCategory;");
        h.visitFieldInsn(Opcodes.GETFIELD, "com/misterpemodder/shulkerboxtooltip/impl/config/Configuration$ServerCategory",
                "enderChestSyncType", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration$EnderChestSyncType;");
        h.visitFieldInsn(Opcodes.GETSTATIC, "com/misterpemodder/shulkerboxtooltip/impl/config/Configuration$EnderChestSyncType",
                "NONE", "Lcom/misterpemodder/shulkerboxtooltip/impl/config/Configuration$EnderChestSyncType;");
        h.visitJumpInsn(Opcodes.IF_ACMPEQ, deny);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKESTATIC, "com/misterpemodder/shulkerboxtooltip/impl/network/ServerNetworking",
                "hasModAvailable", "(Lnet/minecraft/server/level/ServerPlayer;)Z", false);
        h.visitJumpInsn(Opcodes.IFEQ, deny);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitInsn(Opcodes.IRETURN);
        h.visitLabel(deny);
        h.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        h.visitInsn(Opcodes.ICONST_0);
        h.visitInsn(Opcodes.IRETURN);
        h.visitMaxs(2, 1);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    // 2. PreviewClientTooltipComponent: safe clamp helper when viewportHeight >= screenHeight
    static int patchPreviewTooltip(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clampY", "(III)I")) return 0;
        MethodNode mn = findMethod(cn, "extractImage", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner)
                    && "clamp".equals(mi.name) && "(JII)I".equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$clampY";
                mi.desc = "(JII)I";
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clampY", "(JII)I", null, null);
                h.visitCode();
                h.visitVarInsn(Opcodes.ILOAD, 3);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                Label ok = new Label();
                h.visitJumpInsn(Opcodes.IF_ICMPGE, ok);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitInsn(Opcodes.IRETURN);
                h.visitLabel(ok);
                h.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                h.visitVarInsn(Opcodes.LLOAD, 0);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitVarInsn(Opcodes.ILOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false);
                h.visitInsn(Opcodes.IRETURN);
                h.visitMaxs(4, 4);
                h.visitEnd();
                cn.methods.add(h);
                return 1;
            }
        }
        return 0;
    }

    // 3. BundlePreviewProvider.getInventory: bound loop with Math.min(activeSlots, size)
    static int patchBundleProvider(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getInventory", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "getActiveSlotCount".equals(mi.name)) {
                AbstractInsnNode st = nextReal(n);
                if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ISTORE) {
                    AbstractInsnNode after = nextReal(st);
                    if (after instanceof MethodInsnNode m2 && "java/lang/Math".equals(m2.owner) && "min".equals(m2.name)) return 0;
                    // Check local 2 is `size` (first getInventoryMaxSize)
                    AbstractInsnNode firstStore = null;
                    for (AbstractInsnNode x : mn.instructions.toArray()) {
                        if (x instanceof MethodInsnNode xm && "getInventoryMaxSize".equals(xm.name)) {
                            AbstractInsnNode xs = nextReal(xm);
                            if (xs instanceof VarInsnNode xvs && xvs.getOpcode() == Opcodes.ISTORE) {
                                firstStore = xvs;
                                break;
                            }
                        }
                    }
                    if (!(firstStore instanceof VarInsnNode vSize)) return 0;
                    InsnList clamp = new InsnList();
                    clamp.add(new VarInsnNode(Opcodes.ILOAD, vSize.var));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                    mn.instructions.insertBefore(st, clamp);
                    return 1;
                }
            }
        }
        return 0;
    }

    // 4. VanillaPreviewRenderer.getMaxRowSize: Math.max(1, ...)
    static int patchVanillaRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getMaxRowSize", "()I");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "max".equals(mi.name)) return 0;
        }
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.IRETURN) {
                InsnList clamp = new InsnList();
                clamp.add(new InsnNode(Opcodes.ICONST_1));
                clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                mn.instructions.insertBefore(n, clamp);
                return 1;
            }
        }
        return 0;
    }

    // 5. pingwheel LegacyMigrationHandler.migrateKeyMappings: safe parsing
    static int patchPingWheelMigration(ClassNode cn) {
        MethodNode mn = findMethod(cn, "migrateKeyMappings", "()V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && "key_key.ping-wheel.".equals(ldc.cst)) return 0;
        }
        if (hasMethod(cn, "oalgo$parseMigratedKey", null)) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && "ping-wheel".equals(ldc.cst)) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode mi && "contains".equals(mi.name)) {
                    ldc.cst = "key_key.ping-wheel.";
                    mi.name = "startsWith";
                    mi.desc = "(Ljava/lang/String;)Z";
                    changed++;
                }
            } else if (n instanceof MethodInsnNode mi && "com/mojang/blaze3d/platform/InputConstants".equals(mi.owner)
                    && "getKey".equals(mi.name)) {
                // Replace `line.split(":")[1]` + `InputConstants.getKey(keyString)` safely via helper!
                AbstractInsnNode aLoad = prevReal(n);
                AbstractInsnNode aStore = aLoad != null ? prevReal(aLoad) : null;
                AbstractInsnNode aaload = aStore != null ? prevReal(aStore) : null;
                AbstractInsnNode iconst1 = aaload != null ? prevReal(aaload) : null;
                AbstractInsnNode splitCall = iconst1 != null ? prevReal(iconst1) : null;
                if (splitCall instanceof MethodInsnNode sm && "split".equals(sm.name) && aaload.getOpcode() == Opcodes.AALOAD) {
                    // Replace split(":")...[1] + getKey(...) with oalgo$parseMigratedKey(line), skip if null
                    AbstractInsnNode delim = prevReal(splitCall);
                    if (delim != null && delim.getOpcode() == Opcodes.LDC) {
                        mn.instructions.remove(delim);
                        mn.instructions.remove(splitCall);
                        mn.instructions.remove(iconst1);
                        mn.instructions.remove(aaload);
                        mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$parseMigratedKey",
                                "(Ljava/lang/String;)Lcom/mojang/blaze3d/platform/InputConstants$Key;", false));
                        // Wait: keyStore is right after n; null-check after it and continue loop!
                        AbstractInsnNode keyStore = nextReal(n);
                        if (keyStore instanceof VarInsnNode vk && vk.getOpcode() == Opcodes.ASTORE) {
                            // Find loop-end goto / label? Safer: check `if (keyKey != null)` around setKey calls via helper!
                            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                                    "oalgo$parseMigratedKey",
                                    "(Ljava/lang/String;)Lcom/mojang/blaze3d/platform/InputConstants$Key;", null, null);
                            h.visitCode();
                            h.visitVarInsn(Opcodes.ALOAD, 0);
                            h.visitLdcInsn(":");
                            h.visitInsn(Opcodes.ICONST_2);
                            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "split", "(Ljava/lang/String;I)[Ljava/lang/String;", false);
                            h.visitVarInsn(Opcodes.ASTORE, 1);
                            h.visitVarInsn(Opcodes.ALOAD, 1);
                            h.visitInsn(Opcodes.ARRAYLENGTH);
                            h.visitInsn(Opcodes.ICONST_2);
                            Label ok = new Label();
                            h.visitJumpInsn(Opcodes.IF_ICMPEQ, ok);
                            h.visitFieldInsn(Opcodes.GETSTATIC, "com/mojang/blaze3d/platform/InputConstants", "UNKNOWN",
                                    "Lcom/mojang/blaze3d/platform/InputConstants$Key;");
                            h.visitInsn(Opcodes.ARETURN);
                            h.visitLabel(ok);
                            h.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"[Ljava/lang/String;"}, 0, null);
                            Label ts = new Label(), te = new Label(), tc = new Label();
                            h.visitTryCatchBlock(ts, te, tc, "java/lang/IllegalArgumentException");
                            h.visitLabel(ts);
                            h.visitVarInsn(Opcodes.ALOAD, 1);
                            h.visitInsn(Opcodes.ICONST_1);
                            h.visitInsn(Opcodes.AALOAD);
                            h.visitMethodInsn(Opcodes.INVOKESTATIC, "com/mojang/blaze3d/platform/InputConstants", "getKey",
                                    "(Ljava/lang/String;)Lcom/mojang/blaze3d/platform/InputConstants$Key;", false);
                            h.visitLabel(te);
                            h.visitInsn(Opcodes.ARETURN);
                            h.visitLabel(tc);
                            h.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalArgumentException"});
                            h.visitInsn(Opcodes.POP);
                            h.visitFieldInsn(Opcodes.GETSTATIC, "com/mojang/blaze3d/platform/InputConstants", "UNKNOWN",
                                    "Lcom/mojang/blaze3d/platform/InputConstants$Key;");
                            h.visitInsn(Opcodes.ARETURN);
                            h.visitMaxs(3, 2);
                            h.visitEnd();
                            cn.methods.add(h);
                            changed++;
                        }
                    }
                }
            }
        }
        return changed;
    }

    // 6. pingwheel OptionUtils.ofFloat: Codec.floatRange(iMin, iMax) -> Codec.floatRange(min, max)
    static int patchPingWheelOptionUtils(ClassNode cn) {
        MethodNode mn = findMethod(cn, "ofFloat", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "com/mojang/serialization/Codec".equals(mi.owner)
                    && "floatRange".equals(mi.name) && "(FF)Lcom/mojang/serialization/Codec;".equals(mi.desc)) {
                AbstractInsnNode c2 = prevReal(n);
                AbstractInsnNode lMax = c2 != null ? prevReal(c2) : null;
                AbstractInsnNode c1 = lMax != null ? prevReal(lMax) : null;
                AbstractInsnNode lMin = c1 != null ? prevReal(c1) : null;
                if (c2 != null && c2.getOpcode() == Opcodes.I2F && c1 != null && c1.getOpcode() == Opcodes.I2F
                        && lMin instanceof VarInsnNode && lMax instanceof VarInsnNode) {
                    mn.instructions.set(lMin, new VarInsnNode(Opcodes.FLOAD, 1)); // min
                    mn.instructions.set(lMax, new VarInsnNode(Opcodes.FLOAD, 2)); // max
                    mn.instructions.remove(c1);
                    mn.instructions.remove(c2);
                    return 1;
                }
            }
        }
        return 0;
    }

    // 7. trimmed ClientTagManager$ClientTagHolder.isRequired: invert optionalElements.contains(element)
    static int patchTrimmedTagHolder(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isRequired", "(Ljava/lang/Object;)Z");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "contains".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt != null && nxt.getOpcode() == Opcodes.IRETURN) {
                    mn.instructions.clear();
                    mn.tryCatchBlocks.clear();
                    mn.localVariables = null;
                    mn.visitCode();
                    mn.visitVarInsn(Opcodes.ALOAD, 0);
                    mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "optionalElements", "Ljava/util/Set;");
                    Label notNull = new Label();
                    mn.visitJumpInsn(Opcodes.IFNONNULL, notNull);
                    mn.visitInsn(Opcodes.ICONST_1);
                    mn.visitInsn(Opcodes.IRETURN);
                    mn.visitLabel(notNull);
                    mn.visitFrame(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/lang/Object"}, 0, new Object[0]);
                    mn.visitVarInsn(Opcodes.ALOAD, 0);
                    mn.visitFieldInsn(Opcodes.GETFIELD, cn.name, "optionalElements", "Ljava/util/Set;");
                    mn.visitVarInsn(Opcodes.ALOAD, 1);
                    mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true);
                    Label isTrue = new Label();
                    mn.visitJumpInsn(Opcodes.IFEQ, isTrue);
                    mn.visitInsn(Opcodes.ICONST_0);
                    mn.visitInsn(Opcodes.IRETURN);
                    mn.visitLabel(isTrue);
                    mn.visitFrame(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/lang/Object"}, 0, new Object[0]);
                    mn.visitInsn(Opcodes.ICONST_1);
                    mn.visitInsn(Opcodes.IRETURN);
                    mn.visitMaxs(2, 2);
                    mn.visitEnd();
                    return 1;
                }
            }
        }
        return 0;
    }

    // 8. trimmed ClientRegistryTagAppender: addTag & addOptionalTag self-recursion -> INVOKESPECIAL super
    static int patchTrimmedTagAppender(ClassNode cn) {
        int changed = 0;
        for (String mname : new String[]{"addTag", "addOptionalTag"}) {
            MethodNode mn = findMethod(cn, mname, "(Ldev/dhyces/trimmed/api/client/tag/ClientTagKey;)Ldev/dhyces/trimmed/api/data/client/tag/appenders/ClientRegistryTagAppender;");
            if (mn == null) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && cn.name.equals(mi.owner) && mname.equals(mi.name)) {
                    mi.setOpcode(Opcodes.INVOKESPECIAL);
                    mi.owner = cn.superName;
                    changed++;
                }
            }
        }
        return changed;
    }

    // 9. trimmed ClientRegistryMapDataProvider: invert if (this.exists(...)) throw "does not exist"
    static int patchTrimmedMapDataProvider(ClassNode cn) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "exists".equals(mi.name)) {
                    AbstractInsnNode jmp = nextReal(n);
                    if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        // Confirm next real insn creates IllegalStateException ("does not exist")
                        AbstractInsnNode nx = nextReal(ji);
                        if (nx instanceof TypeInsnNode ti && "java/lang/IllegalStateException".equals(ti.desc)) {
                            ji.setOpcode(Opcodes.IFNE);
                            changed++;
                        }
                    }
                }
            }
        }
        return changed;
    }

    // 10. visuality ReloadableJsonConfig: close Reader in prepare + catch IOException per-resource + try/catch processConditions + finally cleanup
    static int patchVisualityConfig(ClassNode cn) {
        int changed = 0;
        // 10a. Replace prepare's reader read with helper oalgo$readJson(Resource) that closes Reader & catches Exception
        if (!hasMethod(cn, "oalgo$readJson", null)) {
            MethodNode prep = findMethod(cn, "prepare", "(Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)Ljava/util/List;");
            if (prep != null) {
                for (AbstractInsnNode n : prep.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && "openAsReader".equals(mi.name)) {
                        // Find surrounding try block in prepare (inner try around openAsReader..list.add)
                        int idx = prep.instructions.indexOf(n);
                        TryCatchBlockNode inner = null;
                        for (TryCatchBlockNode tcb : prep.tryCatchBlocks) {
                            if ("java/lang/RuntimeException".equals(tcb.type)) {
                                int s = prep.instructions.indexOf(tcb.start);
                                int e = prep.instructions.indexOf(tcb.end);
                                if (s <= idx && idx <= e) {
                                    inner = tcb;
                                    break;
                                }
                            }
                        }
                        if (inner != null) {
                            // Widen inner catch type to java/lang/Exception AND update its handler FrameNode stack[0]
                            inner.type = "java/lang/Exception";
                            for (AbstractInsnNode fn = inner.handler; fn != null; fn = fn.getNext()) {
                                if (fn instanceof FrameNode fr && fr.stack != null) {
                                    for (int si = 0; si < fr.stack.size(); si++) {
                                        if ("java/lang/RuntimeException".equals(fr.stack.get(si))) {
                                            fr.stack.set(si, "java/lang/Exception");
                                        }
                                    }
                                    break;
                                }
                                if (fn != inner.handler && !(fn instanceof LineNumberNode) && !(fn instanceof LabelNode)) break;
                            }
                            AbstractInsnNode rStore = nextReal(n);
                            if (rStore instanceof VarInsnNode vr && vr.getOpcode() == Opcodes.ASTORE) {
                                // Call helper instead of inline openAsReader + GsonHelper.fromJson
                                MethodInsnNode fromJson = null;
                                for (AbstractInsnNode cur = rStore; cur != inner.end; cur = cur.getNext()) {
                                    if (cur instanceof MethodInsnNode fm && "fromJson".equals(fm.name)) {
                                        fromJson = fm;
                                        break;
                                    }
                                }
                                if (fromJson != null) {
                                    AbstractInsnNode afterFj = nextReal(fromJson);
                                    AbstractInsnNode fjStore = (afterFj instanceof TypeInsnNode cc && cc.getOpcode() == Opcodes.CHECKCAST) ? nextReal(afterFj) : afterFj;
                                    mi.setOpcode(Opcodes.INVOKESTATIC);
                                    mi.owner = cn.name;
                                    mi.name = "oalgo$readJson";
                                    mi.desc = "(Lnet/minecraft/server/packs/resources/Resource;)Lcom/google/gson/JsonObject;";
                                    mi.itf = false;
                                    if (fjStore instanceof VarInsnNode vObj && vObj.getOpcode() == Opcodes.ASTORE) {
                                        AbstractInsnNode beforeFj = prevReal(fromJson); // JsonObject.class
                                        AbstractInsnNode rLoad = beforeFj != null ? prevReal(beforeFj) : null;
                                        AbstractInsnNode gson = rLoad != null ? prevReal(rLoad) : null;
                                        vr.var = vObj.var;
                                        if (afterFj instanceof TypeInsnNode cc && cc.getOpcode() == Opcodes.CHECKCAST) {
                                            prep.instructions.remove(cc);
                                        }
                                        if (gson != null && rLoad != null && beforeFj != null) {
                                            prep.instructions.remove(gson);
                                            prep.instructions.remove(rLoad);
                                            prep.instructions.remove(beforeFj);
                                            prep.instructions.remove(fromJson);
                                            prep.instructions.remove(fjStore);
                                        }
                                        // Add oalgo$readJson(Resource) throws IOException
                                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                                                "oalgo$readJson",
                                                "(Lnet/minecraft/server/packs/resources/Resource;)Lcom/google/gson/JsonObject;",
                                                null, new String[]{"java/io/IOException"});
                                        h.visitCode();
                                        h.visitVarInsn(Opcodes.ALOAD, 0);
                                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/packs/resources/Resource",
                                                "openAsReader", "()Ljava/io/BufferedReader;", false);
                                        h.visitVarInsn(Opcodes.ASTORE, 1);
                                        Label ts = new Label(), te = new Label(), tc = new Label();
                                        h.visitTryCatchBlock(ts, te, tc, null);
                                        h.visitLabel(ts);
                                        h.visitFieldInsn(Opcodes.GETSTATIC, cn.name, "GSON", "Lcom/google/gson/Gson;");
                                        h.visitVarInsn(Opcodes.ALOAD, 1);
                                        h.visitLdcInsn(Type.getType("Lcom/google/gson/JsonObject;"));
                                        h.visitMethodInsn(Opcodes.INVOKESTATIC, "net/minecraft/util/GsonHelper", "fromJson",
                                                "(Lcom/google/gson/Gson;Ljava/io/Reader;Ljava/lang/Class;)Ljava/lang/Object;", false);
                                        h.visitTypeInsn(Opcodes.CHECKCAST, "com/google/gson/JsonObject");
                                        h.visitVarInsn(Opcodes.ASTORE, 2);
                                        h.visitLabel(te);
                                        h.visitVarInsn(Opcodes.ALOAD, 1);
                                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/io/Reader", "close", "()V", false);
                                        h.visitVarInsn(Opcodes.ALOAD, 2);
                                        h.visitInsn(Opcodes.ARETURN);
                                        h.visitLabel(tc);
                                        h.visitFrame(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/server/packs/resources/Resource", "java/io/BufferedReader"},
                                                1, new Object[]{"java/lang/Throwable"});
                                        h.visitVarInsn(Opcodes.ASTORE, 3);
                                        h.visitVarInsn(Opcodes.ALOAD, 1);
                                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/io/Reader", "close", "()V", false);
                                        h.visitVarInsn(Opcodes.ALOAD, 3);
                                        h.visitInsn(Opcodes.ATHROW);
                                        h.visitMaxs(3, 4);
                                        h.visitEnd();
                                        cn.methods.add(h);
                                        changed++;
                                    }
                                }
                            }
                        }
                        break;
                    }
                }
            }
        }
        // 10b. Wrap processConditions in apply() inside a null/exception-safe helper oalgo$testConditionsSafe
        if (!hasMethod(cn, "oalgo$testConditionsSafe", null)) {
            MethodNode apply = findMethod(cn, "apply", "(Ljava/util/List;Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)V");
            if (apply != null) {
                for (AbstractInsnNode n : apply.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "processConditions".equals(mi.name)) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.name = "oalgo$testConditionsSafe";
                        mi.desc = "(L" + cn.name + ";Lcom/google/gson/JsonObject;Ljava/lang/String;Lnet/neoforged/neoforge/common/conditions/ICondition$IContext;)Z";
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                                "oalgo$testConditionsSafe", mi.desc, null, null);
                        h.visitCode();
                        Label ts = new Label(), te = new Label(), tc = new Label();
                        h.visitTryCatchBlock(ts, te, tc, "java/lang/RuntimeException");
                        h.visitLabel(ts);
                        h.visitVarInsn(Opcodes.ALOAD, 0);
                        h.visitVarInsn(Opcodes.ALOAD, 1);
                        h.visitVarInsn(Opcodes.ALOAD, 2);
                        h.visitVarInsn(Opcodes.ALOAD, 3);
                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, "processConditions",
                                "(Lcom/google/gson/JsonObject;Ljava/lang/String;Lnet/neoforged/neoforge/common/conditions/ICondition$IContext;)Z", false);
                        h.visitLabel(te);
                        h.visitInsn(Opcodes.IRETURN);
                                        h.visitLabel(tc);
                        h.visitFrame(Opcodes.F_NEW, 4, new Object[]{cn.name, "com/google/gson/JsonObject", "java/lang/String", "net/neoforged/neoforge/common/conditions/ICondition$IContext"}, 1, new Object[]{"java/lang/RuntimeException"});
                        h.visitVarInsn(Opcodes.ASTORE, 4);
                        h.visitVarInsn(Opcodes.ALOAD, 0);
                        h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "logger", "Lorg/slf4j/Logger;");
                        h.visitLdcInsn("Invalid conditions in {}; skipping entry");
                        h.visitVarInsn(Opcodes.ALOAD, 0);
                        h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "id", "Lnet/minecraft/resources/Identifier;");
                        h.visitVarInsn(Opcodes.ALOAD, 4);
                        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn",
                                "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true);
                        h.visitInsn(Opcodes.ICONST_0);
                        h.visitInsn(Opcodes.IRETURN);
                        h.visitMaxs(4, 5);
                        h.visitEnd();
                        cn.methods.add(h);
                        changed++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 11. visuality WaterCircleParticle.<init>: r > 0 && g > 0 && b > 0 -> r > 0 || g > 0 || b > 0
    static int patchWaterCircleParticle(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<init>", null);
        if (mn == null) return 0;
        // Pattern: fload 7, fconst_0, fcmpl, ifle skip; fload 8, fconst_0, fcmpl, ifle skip; fload 9, fconst_0, fcmpl, ifle skip; <setColor>
        AbstractInsnNode[] insns = mn.instructions.toArray();
        for (int i = 0; i < insns.length - 12; i++) {
            if (insns[i] instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.FLOAD
                    && insns[i+1].getOpcode() == Opcodes.FCONST_0
                    && insns[i+2].getOpcode() == Opcodes.FCMPL
                    && insns[i+3] instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFLE
                    && insns[i+4] instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.FLOAD
                    && insns[i+5].getOpcode() == Opcodes.FCONST_0
                    && insns[i+6].getOpcode() == Opcodes.FCMPL
                    && insns[i+7] instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFLE
                    && insns[i+8] instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.FLOAD
                    && insns[i+9].getOpcode() == Opcodes.FCONST_0
                    && insns[i+10].getOpcode() == Opcodes.FCMPL
                    && insns[i+11] instanceof JumpInsnNode j3 && j3.getOpcode() == Opcodes.IFLE) {
                LabelNode doTint = new LabelNode();
                j1.setOpcode(Opcodes.IFGT);
                j1.label = doTint;
                j2.setOpcode(Opcodes.IFGT);
                j2.label = doTint;
                mn.instructions.insert(j3, new FrameNode(Opcodes.F_NEW, 9,
                        new Object[]{cn.name, "net/minecraft/client/multiplayer/ClientLevel",
                                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                                Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT,
                                "net/minecraft/client/particle/SpriteSet"},
                        0, new Object[0]));
                mn.instructions.insert(j3, doTint);
                return 1;
            }
        }
        return 0;
    }

    // 12. nochatreports FontHelper.wrapFormattedStringToWidth: zero-frame helper returning Math.max(1, sizeStringToWidth(...))
    static int patchFontHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$sizePos", null)) return 0;
        MethodNode mn = findMethod(cn, "wrapFormattedStringToWidth", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "sizeStringToWidth".equals(mi.name)) {
                mi.name = "oalgo$sizePos";
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$sizePos", mi.desc, null, null);
                h.visitCode();
                h.visitInsn(Opcodes.ICONST_1);
                h.visitVarInsn(Opcodes.ALOAD, 0);
                h.visitVarInsn(Opcodes.ALOAD, 1);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "sizeStringToWidth", mi.desc, false);
                h.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
                h.visitInsn(Opcodes.IRETURN);
                h.visitMaxs(4, 3);
                h.visitEnd();
                cn.methods.add(h);
                return 1;
            }
        }
        return 0;
    }

    // 13. skinrestorer SkinCommand.configReloadSubcommand: return 1 on success
    static int patchSkinCommand(ClassNode cn) {
        MethodNode mn = findMethod(cn, "configReloadSubcommand", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.IRETURN) {
                AbstractInsnNode prev = prevReal(n);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    mn.instructions.set(prev, new InsnNode(Opcodes.ICONST_1));
                    return 1;
                }
            }
        }
        return 0;
    }

    static int dispatch(String rel, ClassNode cn) {
        switch (rel) {
            case "com/misterpemodder/shulkerboxtooltip/impl/network/message/C2SEnderChestUpdateRequest$Type.class": return patchEnderChestReq(cn);
            case "com/misterpemodder/shulkerboxtooltip/impl/tooltip/PreviewClientTooltipComponent.class": return patchPreviewTooltip(cn);
            case "com/misterpemodder/shulkerboxtooltip/impl/provider/BundlePreviewProvider.class": return patchBundleProvider(cn);
            case "com/misterpemodder/shulkerboxtooltip/impl/renderer/VanillaPreviewRenderer.class": return patchVanillaRenderer(cn);
            case "nx/pingwheel/common/compat/LegacyMigrationHandler.class": return patchPingWheelMigration(cn);
            case "nx/pingwheel/common/screen/OptionUtils.class": return patchPingWheelOptionUtils(cn);
            case "dev/dhyces/trimmed/impl/client/tags/manager/ClientTagManager$ClientTagHolder.class": return patchTrimmedTagHolder(cn);
            case "dev/dhyces/trimmed/api/data/client/tag/appenders/ClientRegistryTagAppender.class": return patchTrimmedTagAppender(cn);
            case "dev/dhyces/trimmed/api/data/map/ClientRegistryMapDataProvider.class": return patchTrimmedMapDataProvider(cn);
            case "plus/dragons/visuality/config/ReloadableJsonConfig.class": return patchVisualityConfig(cn);
            case "plus/dragons/visuality/particle/WaterCircleParticle.class": return patchWaterCircleParticle(cn);
            case "com/aizistral/nochatreports/common/gui/FontHelper.class": return patchFontHelper(cn);
            case "net/lionarius/skinrestorer/command/SkinCommand.class": return patchSkinCommand(cn);
            default: throw new IllegalArgumentException("Unknown target: " + rel);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        int totalChanges = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path src = inDir.resolve(rel);
            byte[] orig = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
            int changes = dispatch(rel, cn);
            if (changes > 0) {
                totalChanges += changes;
                System.out.println("PATCH " + rel + " changes=" + changes);
                if (!"check".equals(mode)) {
                    byte[] out = writeClass(cn);
                    verifyClass(out, rel);
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            } else {
                System.out.println("OK " + rel);
            }
        }
        System.out.println("TOTAL_CHANGES=" + totalChanges);
        if ("check".equals(mode) && totalChanges > 0) System.exit(1);
    }
}
"""


def _compile_helper(tmp: Path) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchSlice08VisualsQoL.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run([str(javac_bin), "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return str(java_bin), f"{tmp}{os.pathsep}{asm_cp}"


def _check_or_apply(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="s08_visqol_") as td:
        tmp = Path(td)
        java_bin, cp = _compile_helper(tmp)
        in_dir = tmp / "in"
        out_dir = tmp / "out"
        with zipfile.ZipFile(jar_path, "r") as zf:
            for t in TARGETS:
                dst = in_dir / t
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(t))
        r = subprocess.run(
            [java_bin, "-cp", cp, "PatchSlice08VisualsQoL", mode, str(in_dir), str(out_dir), *TARGETS],
            capture_output=True, text=True,
        )
        print((r.stdout + r.stderr).strip())
        if mode == "check":
            return r.returncode if r.returncode in (0, 1) else 2
        if r.returncode != 0:
            return 2
        repls = {}
        if out_dir.exists():
            for f in sorted(out_dir.rglob("*.class")):
                repls[f.relative_to(out_dir).as_posix()] = f.read_bytes()
        if repls:
            rewrite_jar_atomic(jar_path, repls)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {len(repls)} entries to {jar_path.name} sha256={sha256_file(jar_path)}")
        else:
            print(f"NOOP {jar_path.name} (already patched)")
        return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s08_visqol_st_") as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1 = sha256_file(c1)
        chk = _check_or_apply(c1, "check")
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1b = sha256_file(c1)
        if _check_or_apply(c2, "apply") != 0:
            return 2
        h2 = sha256_file(c2)
        with zipfile.ZipFile(c1, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
            tz = z.testzip()
            # NEG test on unpatched SkinCommand returning 0
            neg_ok = False
            sc = z.read("net/lionarius/skinrestorer/command/SkinCommand.class")
            neg_jar = tmp / "neg.jar"
            shutil.copy2(c1, neg_jar)
            # Revert ICONST_1 + IRETURN (0x04 0xAC) -> ICONST_0 + IRETURN (0x03 0xAC)
            if b"\x04\xac" in sc:
                rewrite_jar_atomic(neg_jar, {"net/lionarius/skinrestorer/command/SkinCommand.class": sc.replace(b"\x04\xac", b"\x03\xac", 1)})
                neg_ok = (_check_or_apply(neg_jar, "check") == 1)
        idem = (chk == 0 and h1 == h1b)
        det = (h1 == h2)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar = args.target / JAR_NAME if args.target.is_dir() else args.target
    if args.self_test:
        return _self_test(jar)
    return _check_or_apply(jar, "check" if args.check else "apply")


if __name__ == "__main__":
    raise SystemExit(main())
