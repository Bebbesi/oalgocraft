#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Wave 3 Slice 20 (MC 26.4):
  - Occultism-Suite-26.4.jar
  - Malum-Suite-26.4.jar
  - Mystical-Suite-26.4.jar

Fixes (7 classes + 1 lang file):
  Occultism-Suite-26.4.jar:
    1. StorageControllerGuiBase.mouseClicked: map SDL3 mouse buttons (1=Left, 2=Middle, 3=Right)
       to the legacy 0/1/2 scheme expected by search-bar clear, MessageTakeItem,
       MessageInsertMouseHeldItem, and autocrafting machine click handlers.
    2. SphericalCaveSubFeature.<clinit> & .place: replace non-thread-safe HashSet with
       ConcurrentHashMap.newKeySet() and remove the write-only, unbounded sphericalCaves.add()
       call (zero readers across the entire pack).
    3. GoldenSacrificialBowlBlockEntity.activate: replace `activationItem == ItemStack.EMPTY`
       with `activationItem.isEmpty()`.
    4. DrikwingEntity.mobInteract: replace `getItemInHand(MAIN_HAND) == ItemStack.EMPTY`
       with `.isEmpty()`.
  Malum-Suite-26.4.jar:
    5. WindTunnelHandler.findWindTunnels: cap BFS traversal at 256 wind tunnels and check
       `level.isLoaded(mutable)` before `level.getBlockEntity(mutable)` to prevent uncapped
       flood-fills and chunk force-loading.
    6. LodestoneWorldgenBuilderEntry.place: guard `level.setBlock(...)` with
       `!level.isOutsideBuildHeight(pos) && level.ensureCanWrite(pos)`.
    7. LodestoneBlockFiller$BlockStateEntry.canPlace: return false when
       `level instanceof WorldGenLevel wgl && !wgl.ensureCanWrite(pos)`.
  Mystical-Suite-26.4.jar:
    8. assets/mysticalagradditions/lang/en_us.json: remove 6 exact duplicate
       `block.mysticalagradditions.molten_*` keys while preserving formatting and order.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_NEW frames, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_OCC = Path(r"C:\oalgocraft\_build\merged-suites-v5\Occultism-Suite-26.4.jar")
DEFAULT_MAL = Path(r"C:\oalgocraft\_build\merged-suites-v5\Malum-Suite-26.4.jar")
DEFAULT_MYS = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Mystical-Suite-26.4.jar")

OCC_CLASSES = (
    "com/klikli_dev/occultism/client/gui/storage/StorageControllerGuiBase.class",
    "com/klikli_dev/occultism/common/level/cave/SphericalCaveSubFeature.class",
    "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity.class",
    "com/klikli_dev/occultism/common/entity/familiar/DrikwingEntity.class",
)

MAL_CLASSES = (
    "com/sammy/malum/core/handlers/WindTunnelHandler.class",
    "team/lodestar/lodestone/systems/worldgen/LodestoneWorldgenBuilderEntry.class",
    "team/lodestar/lodestone/systems/worldgen/LodestoneBlockFiller$BlockStateEntry.class",
)

MYS_LANG = "assets/mysticalagradditions/lang/en_us.json"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice20 {
    static final String OCC_GUI = "com/klikli_dev/occultism/client/gui/storage/StorageControllerGuiBase";
    static final String OCC_CAVE = "com/klikli_dev/occultism/common/level/cave/SphericalCaveSubFeature";
    static final String OCC_BOWL = "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity";
    static final String OCC_DRIK = "com/klikli_dev/occultism/common/entity/familiar/DrikwingEntity";
    static final String MAL_WIND = "com/sammy/malum/core/handlers/WindTunnelHandler";
    static final String MAL_ENTRY = "team/lodestar/lodestone/systems/worldgen/LodestoneWorldgenBuilderEntry";
    static final String MAL_FILLER = "team/lodestar/lodestone/systems/worldgen/LodestoneBlockFiller$BlockStateEntry";

    static final String M_SDL3_BTN = "oalgo$sdl3ToLegacyButton";
    static final String M_KEEP_SEARCH = "oalgo$keepSearching";
    static final String M_CAN_WRITE_WGL = "oalgo$canWrite";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static byte[] patchStorageGui(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean patched = hasMethod(cn, M_SDL3_BTN, "(I)I");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent")
                    && mi.name.equals("button")
                    && mi.desc.equals("()I")) {
                mn.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, OCC_GUI, M_SDL3_BTN, "(I)I", false));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 MouseButtonEvent.button() in " + OCC_GUI + ".mouseClicked, found " + hits);

        // private static int oalgo$sdl3ToLegacyButton(int b) {
        //   if (b == 1) return 0;
        //   if (b == 3) return 1;
        //   if (b == 0) return -1;
        //   return b;
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, M_SDL3_BTN, "(I)I", null, null);
        LabelNode notOne = new LabelNode();
        LabelNode notThree = new LabelNode();
        LabelNode notZero = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notOne));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(notOne);
        il.add(fNew(new Object[]{Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, notThree));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(notThree);
        il.add(fNew(new Object[]{Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNE, notZero));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(notZero);
        il.add(fNew(new Object[]{Opcodes.INTEGER}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        return emitVerified(cn);
    }

    static byte[] patchSphericalCave(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode place = findMethod(
            cn,
            "place",
            "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/AABB;Lcom/klikli_dev/occultism/common/level/multichunk/MultiChunkFeatureConfig;)Z"
        );

        boolean clinitNeeds = false;
        TypeInsnNode newHashSet = null;
        InsnNode dupHashSet = null;
        MethodInsnNode initHashSet = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")) {
                AbstractInsnNode a1 = nextReal(ti);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                if (a1 != null && a1.getOpcode() == Opcodes.DUP
                        && a2 instanceof MethodInsnNode mi
                        && mi.owner.equals("java/util/HashSet")
                        && mi.name.equals("<init>")
                        && mi.desc.equals("()V")) {
                    newHashSet = ti;
                    dupHashSet = (InsnNode) a1;
                    initHashSet = mi;
                    clinitNeeds = true;
                    break;
                }
            }
        }

        boolean placeNeeds = false;
        AbstractInsnNode[] addSeq = null;
        for (AbstractInsnNode n = place.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals(OCC_CAVE)
                    && fi.name.equals("sphericalCaves")
                    && fi.desc.equals("Ljava/util/Set;")) {
                AbstractInsnNode a1 = nextReal(fi);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                if (a1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                        && a2 instanceof MethodInsnNode mi && mi.owner.equals("java/util/Set") && mi.name.equals("add")
                        && a3 != null && a3.getOpcode() == Opcodes.POP) {
                    addSeq = new AbstractInsnNode[]{fi, a1, a2, a3};
                    placeNeeds = true;
                    break;
                }
            }
        }

        if (checkOnly) return (clinitNeeds || placeNeeds) ? new byte[0] : null;
        if (!clinitNeeds && !placeNeeds) return null;

        if (clinitNeeds) {
            clinit.instructions.insertBefore(
                newHashSet,
                new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    "java/util/concurrent/ConcurrentHashMap",
                    "newKeySet",
                    "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;",
                    false
                )
            );
            clinit.instructions.remove(newHashSet);
            clinit.instructions.remove(dupHashSet);
            clinit.instructions.remove(initHashSet);
        }
        if (placeNeeds) {
            for (AbstractInsnNode r : addSeq) place.instructions.remove(r);
        }
        return emitVerified(cn);
    }

    static int replaceEmptyRefEq(MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("net/minecraft/world/item/ItemStack")
                    && fi.name.equals("EMPTY")
                    && fi.desc.equals("Lnet/minecraft/world/item/ItemStack;")) {
                AbstractInsnNode jmp = nextReal(fi);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    mn.instructions.insertBefore(
                        fi,
                        new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false)
                    );
                    mn.instructions.remove(fi);
                    ji.setOpcode(Opcodes.IFEQ);
                    hits++;
                }
            }
        }
        return hits;
    }

    static byte[] patchEmptyCheck(byte[] data, boolean checkOnly, String cls, String methodName, String methodDesc) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        int found = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("net/minecraft/world/item/ItemStack")
                    && fi.name.equals("EMPTY")
                    && fi.desc.equals("Lnet/minecraft/world/item/ItemStack;")) {
                AbstractInsnNode jmp = nextReal(fi);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    found++;
                }
            }
        }
        if (checkOnly) return found > 0 ? new byte[0] : null;
        if (found == 0) return null;
        int fixed = replaceEmptyRefEq(mn);
        if (fixed != 1) throw new IllegalStateException("Expected 1 ItemStack.EMPTY ref-eq in " + cls + "." + methodName + ", found " + fixed);
        return emitVerified(cn);
    }

    static byte[] patchWindTunnel(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean patched = hasMethod(cn, M_KEEP_SEARCH, "(Ljava/util/ArrayDeque;Ljava/util/HashMap;)Z");
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        String desc = "(Lnet/minecraft/world/level/Level;Lcom/sammy/malum/common/block/curiosities/gust_igniter/wind_tunnel/WindTunnelBlockEntity;Ljava/util/function/Predicate;)Ljava/util/HashMap;";
        MethodNode mn = findMethod(cn, "findWindTunnels", desc);

        int loopHits = 0;
        int loadHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(), next; n != null; n = next) {
            next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/ArrayDeque")
                    && mi.name.equals("isEmpty")
                    && mi.desc.equals("()Z")) {
                AbstractInsnNode jmp = nextReal(mi);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, 6));
                    mn.instructions.insertBefore(
                        mi,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_WIND, M_KEEP_SEARCH, "(Ljava/util/ArrayDeque;Ljava/util/HashMap;)Z", false)
                    );
                    mn.instructions.remove(mi);
                    ji.setOpcode(Opcodes.IFEQ);
                    loopHits++;
                }
            }
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")) {
                // Immediately prior real insns: ALOAD 0, ALOAD 9
                AbstractInsnNode a2 = prevReal(mi);
                AbstractInsnNode a1 = a2 != null ? prevReal(a2) : null;
                AbstractInsnNode beforeA1 = a1 != null ? prevReal(a1) : null;
                if (beforeA1 instanceof JumpInsnNode prevJump && prevJump.getOpcode() == Opcodes.IFNE
                        && a1 instanceof VarInsnNode v1 && v1.var == 0
                        && a2 instanceof VarInsnNode v2 && v2.var == 9) {
                    LabelNode skipTarget = prevJump.label;
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, skipTarget));
                    mn.instructions.insertBefore(a1, guard);
                    loadHits++;
                }
            }
        }
        if (loopHits != 1 || loadHits != 1) {
            throw new IllegalStateException("Expected loopHits=1 loadHits=1 in WindTunnelHandler.findWindTunnels, got " + loopHits + "/" + loadHits);
        }

        // private static boolean oalgo$keepSearching(ArrayDeque queue, HashMap result) {
        //     return !queue.isEmpty() && result.size() < 256;
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, M_KEEP_SEARCH, "(Ljava/util/ArrayDeque;Ljava/util/HashMap;)Z", null, null);
        LabelNode retFalse = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retFalse);
        il.add(fNew(new Object[]{"java/util/ArrayDeque", "java/util/HashMap"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        return emitVerified(cn);
    }

    static MethodNode buildCanWriteHelper(String owner, String levelDesc, boolean checkInstanceof) {
        // private static boolean oalgo$canWrite(Level/WorldGenLevel level, BlockPos pos)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, M_CAN_WRITE_WGL, "(" + levelDesc + "Lnet/minecraft/core/BlockPos;)Z", null, null);
        InsnList il = helper.instructions;
        String levelInternal = levelDesc.substring(1, levelDesc.length() - 1);
        LabelNode retTrue = new LabelNode();
        if (checkInstanceof) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/level/WorldGenLevel"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/WorldGenLevel"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "ensureCanWrite", "(Lnet/minecraft/core/BlockPos;)Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retTrue);
            il.add(fNew(new Object[]{levelInternal, "net/minecraft/core/BlockPos"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        } else {
            LabelNode retFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "isOutsideBuildHeight", "(Lnet/minecraft/core/BlockPos;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/WorldGenLevel", "ensureCanWrite", "(Lnet/minecraft/core/BlockPos;)Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(fNew(new Object[]{levelInternal, "net/minecraft/core/BlockPos"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        return helper;
    }

    static byte[] patchWorldgenBuilderEntry(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String hDesc = "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;)Z";
        boolean patched = hasMethod(cn, M_CAN_WRITE_WGL, hDesc);
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode mn = findMethod(cn, "place", "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_ENTRY, M_CAN_WRITE_WGL, hDesc, false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(fNew(
            new Object[]{MAL_ENTRY, "net/minecraft/world/level/WorldGenLevel", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState"},
            new Object[]{}
        ));
        mn.instructions.insert(guard);
        cn.methods.add(buildCanWriteHelper(MAL_ENTRY, "Lnet/minecraft/world/level/WorldGenLevel;", false));
        return emitVerified(cn);
    }

    static byte[] patchBlockFillerEntry(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        String hDesc = "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Z";
        boolean patched = hasMethod(cn, M_CAN_WRITE_WGL, hDesc);
        if (checkOnly) return patched ? null : new byte[0];
        if (patched) return null;

        MethodNode mn = findMethod(cn, "canPlace", "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Z");
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAL_FILLER, M_CAN_WRITE_WGL, hDesc, false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, cont));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(cont);
        guard.add(fNew(
            new Object[]{MAL_FILLER, "net/minecraft/world/level/LevelAccessor", "net/minecraft/core/BlockPos"},
            new Object[]{}
        ));
        mn.instructions.insert(guard);
        cn.methods.add(buildCanWriteHelper(MAL_FILLER, "Lnet/minecraft/world/level/LevelAccessor;", true));
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String target = args[1]; // occ | mal
        Path workDir = Paths.get(args[2]);
        boolean checkOnly = mode.equals("check");
        boolean needsChange = false;

        if (target.equals("occ")) {
            byte[] b1 = patchStorageGui(Files.readAllBytes(workDir.resolve("StorageControllerGuiBase.class")), checkOnly);
            if (b1 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("StorageControllerGuiBase.class.out"), b1); }
            byte[] b2 = patchSphericalCave(Files.readAllBytes(workDir.resolve("SphericalCaveSubFeature.class")), checkOnly);
            if (b2 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("SphericalCaveSubFeature.class.out"), b2); }
            byte[] b3 = patchEmptyCheck(
                Files.readAllBytes(workDir.resolve("GoldenSacrificialBowlBlockEntity.class")),
                checkOnly,
                OCC_BOWL,
                "activate",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/core/Direction;)Z"
            );
            if (b3 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("GoldenSacrificialBowlBlockEntity.class.out"), b3); }
            byte[] b4 = patchEmptyCheck(
                Files.readAllBytes(workDir.resolve("DrikwingEntity.class")),
                checkOnly,
                OCC_DRIK,
                "mobInteract",
                "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;"
            );
            if (b4 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("DrikwingEntity.class.out"), b4); }
        } else if (target.equals("mal")) {
            byte[] b1 = patchWindTunnel(Files.readAllBytes(workDir.resolve("WindTunnelHandler.class")), checkOnly);
            if (b1 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("WindTunnelHandler.class.out"), b1); }
            byte[] b2 = patchWorldgenBuilderEntry(Files.readAllBytes(workDir.resolve("LodestoneWorldgenBuilderEntry.class")), checkOnly);
            if (b2 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("LodestoneWorldgenBuilderEntry.class.out"), b2); }
            byte[] b3 = patchBlockFillerEntry(Files.readAllBytes(workDir.resolve("LodestoneBlockFiller$BlockStateEntry.class")), checkOnly);
            if (b3 != null) { needsChange = true; if (!checkOnly) Files.write(workDir.resolve("LodestoneBlockFiller$BlockStateEntry.class.out"), b3); }
        } else {
            throw new IllegalArgumentException("Unknown target: " + target);
        }

        if (checkOnly) {
            System.exit(needsChange ? 1 : 0);
        }
        System.out.println("NEEDS_CHANGE=" + needsChange);
    }
}
"""


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in zf.namelist():
            if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(zf.read(name)), "r") as jz:
                        tz = jz.testzip()
                        if tz is not None:
                            bad.append(f"{name}:{tz}")
                except Exception as exc:
                    bad.append(f"{name}:{exc}")
    return bad


def dedup_lang_json(raw: bytes) -> tuple[bytes, int]:
    """Remove duplicate top-level JSON string keys, keeping the first occurrence."""
    text = raw.decode("utf-8")
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    seen: set[str] = set()
    kept: list[str] = []
    removed = 0
    key_re = re.compile(r'^\s*"((?:\\.|[^"\\])*)"\s*:')
    for line in lines:
        m = key_re.match(line)
        if m:
            key = m.group(1)
            if key in seen:
                removed += 1
                continue
            seen.add(key)
        kept.append(line)
    if removed == 0:
        return raw, 0
    # Fix trailing comma before closing brace if the removed entry was last
    for i in range(len(kept) - 1, -1, -1):
        s = kept[i].strip()
        if s == "}":
            if i > 0 and kept[i - 1].rstrip().endswith(","):
                kept[i - 1] = kept[i - 1].rstrip()[:-1]
            break
    out_text = eol.join(kept) + (eol if text.endswith(("\n", "\r\n")) else "")
    json.loads(out_text)  # validate JSON
    return out_text.encode("utf-8"), removed


def compile_patcher(tmp_dir: Path) -> str:
    asm_cp = ";".join(str(p) for p in find_asm_jars()) if sys.platform == "win32" else ":".join(str(p) for p in find_asm_jars())
    src = tmp_dir / "PatchSlice20.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{tmp_dir};{asm_cp}" if sys.platform == "win32" else f"{tmp_dir}:{asm_cp}"


def run_class_target(jar_path: Path, target: str, classes: tuple[str, ...], check_only: bool, cp: str, tmp_dir: Path) -> bool:
    work = tmp_dir / f"work_{target}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in classes:
            (work / Path(entry).name).write_bytes(zf.read(entry))
    java = find_java_tool("java")
    mode = "check" if check_only else "apply"
    proc = subprocess.run([java, "-cp", cp, "PatchSlice20", mode, target, str(work)], capture_output=True, text=True)
    if check_only:
        if proc.returncode not in (0, 1):
            raise RuntimeError(f"check failed for {jar_path.name}:\n{proc.stdout}\n{proc.stderr}")
        return proc.returncode == 1
    if proc.returncode != 0:
        raise RuntimeError(f"apply failed for {jar_path.name}:\n{proc.stdout}\n{proc.stderr}")
    replacements: dict[str, bytes] = {}
    for entry in classes:
        out_file = work / (Path(entry).name + ".out")
        if out_file.exists():
            replacements[entry] = out_file.read_bytes()
    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    return bool(replacements)


def run_mystical_lang(jar_path: Path, check_only: bool) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(MYS_LANG)
    new_raw, removed = dedup_lang_json(raw)
    if check_only:
        return removed > 0
    if removed > 0:
        rewrite_jar_atomic(jar_path, {MYS_LANG: new_raw})
        verify_zip_integrity(jar_path)
    return removed > 0


def check_all(occ: Path, mal: Path, mys: Path, cp: str, tmp_dir: Path) -> int:
    bad = 0
    for jar, target, classes in ((occ, "occ", OCC_CLASSES), (mal, "mal", MAL_CLASSES)):
        if jar.exists():
            needs = run_class_target(jar, target, classes, True, cp, tmp_dir)
            print(f"[check] {jar.name}: {'UNPATCHED' if needs else 'OK'}")
            if needs:
                bad += 1
    if mys.exists():
        needs = run_mystical_lang(mys, True)
        print(f"[check] {mys.name}: {'UNPATCHED' if needs else 'OK'}")
        if needs:
            bad += 1
    return bad


def apply_all(occ: Path, mal: Path, mys: Path, cp: str, tmp_dir: Path) -> dict[str, bool]:
    changed: dict[str, bool] = {}
    for jar, target, classes in ((occ, "occ", OCC_CLASSES), (mal, "mal", MAL_CLASSES)):
        if jar.exists():
            c = run_class_target(jar, target, classes, False, cp, tmp_dir)
            changed[jar.name] = c
            print(f"[apply] {jar.name}: changed={c} sha256={sha256_file(jar)}")
    if mys.exists():
        c = run_mystical_lang(mys, False)
        changed[mys.name] = c
        print(f"[apply] {mys.name}: changed={c} sha256={sha256_file(mys)}")
    return changed


def self_test(occ: Path, mal: Path, mys: Path, cp: str, tmp_dir: Path) -> None:
    d1 = tmp_dir / "st1"
    d2 = tmp_dir / "st2"
    d1.mkdir()
    d2.mkdir()
    ok = True
    for src, target, classes in ((occ, "occ", OCC_CLASSES), (mal, "mal", MAL_CLASSES)):
        a, b = d1 / src.name, d2 / src.name
        shutil.copy2(src, a)
        shutil.copy2(src, b)
        neg_before = run_class_target(a, target, classes, True, cp, tmp_dir)
        run_class_target(a, target, classes, False, cp, tmp_dir)
        sha_a1 = sha256_file(a)
        check_after = not run_class_target(a, target, classes, True, cp, tmp_dir)
        run_class_target(a, target, classes, False, cp, tmp_dir)
        sha_a2 = sha256_file(a)
        run_class_target(b, target, classes, False, cp, tmp_dir)
        sha_b = sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            dups = len(z.namelist()) - len(set(z.namelist()))
            tz = z.testzip()
        bad_jij = check_bad_jij(a)
        idem = (sha_a1 == sha_a2) and check_after
        det = (sha_a1 == sha_b)
        print(f"[self-test] {src.name}: IDEM={idem} DET={det} NEG={neg_before} testzip={tz} dups={dups} bad_jij={bad_jij}")
        ok = ok and idem and det and neg_before and (tz is None) and (dups == 0) and (not bad_jij)

    a, b = d1 / mys.name, d2 / mys.name
    shutil.copy2(mys, a)
    shutil.copy2(mys, b)
    neg_before = run_mystical_lang(a, True)
    run_mystical_lang(a, False)
    sha_a1 = sha256_file(a)
    check_after = not run_mystical_lang(a, True)
    run_mystical_lang(a, False)
    sha_a2 = sha256_file(a)
    run_mystical_lang(b, False)
    sha_b = sha256_file(b)
    with zipfile.ZipFile(a, "r") as z:
        dups = len(z.namelist()) - len(set(z.namelist()))
        tz = z.testzip()
    bad_jij = check_bad_jij(a)
    idem = (sha_a1 == sha_a2) and check_after
    det = (sha_a1 == sha_b)
    print(f"[self-test] {mys.name}: IDEM={idem} DET={det} NEG={neg_before} testzip={tz} dups={dups} bad_jij={bad_jij}")
    ok = ok and idem and det and neg_before and (tz is None) and (dups == 0) and (not bad_jij)

    if not ok:
        sys.exit(1)
    print("SELF_TEST=PASS")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--occ-jar", type=Path, default=DEFAULT_OCC)
    ap.add_argument("--mal-jar", type=Path, default=DEFAULT_MAL)
    ap.add_argument("--mys-jar", type=Path, default=DEFAULT_MYS)
    args = ap.parse_args()

    with tempfile.TemporaryDirectory(prefix="patch_s20_") as td:
        tmp = Path(td)
        cp = compile_patcher(tmp)
        if args.self_test:
            self_test(args.occ_jar, args.mal_jar, args.mys_jar, cp, tmp)
        elif args.check:
            bad = check_all(args.occ_jar, args.mal_jar, args.mys_jar, cp, tmp)
            sys.exit(1 if bad else 0)
        else:
            apply_all(args.occ_jar, args.mal_jar, args.mys_jar, cp, tmp)


if __name__ == "__main__":
    main()
