#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.11 patcher for Wave 4 Slice 31:
  - AdAstra-Suite-26.4.jar
  - FTB-Suite-26.4.jar
  - SkyAesthetics-Suite-26.4.jar
  - journeymap-neoforge-26.4-6.0.12.jar
  - open-parties-and-claims-neoforge-26.4-0.34.1.jar

Fixes (all proven via javap + MC 26.4 / NeoForge 26.4 bytecode):
  journeymap-neoforge-26.4-6.0.12.jar:
    1. PlayerLoc.encode(FriendlyByteBuf): fix 2x FriendlyByteBuf.writeByte(B) -> writeByte(I)
       (P0 NoSuchMethodError crash on multiplayer player radar updates in MC 26.4).
    2. ClientWaypointImpl.hasCustomTexture(): compare icon Identifier against
       DEFAULT_ICON_DEATH / DEFAULT_ICON_NORMAL with Objects.equals instead of ==/!=.
    3. FileHandler.cleanupLegacyChunkCaches(File): close Stream<Path> from Files.walk()
       in try-with-resources style (normal exit + Throwable catch/addSuppressed/rethrow).

  FTB-Suite-26.4.jar:
    1. MenuScreenWrapper.extractRenderState(GuiGraphicsExtractor): remove redundant
       this.extractBackground(g) call (MC 26.4 Screen.extractRenderStateWithTooltipAndSubtitles
       already calls extractBackground; fixes IllegalStateException: Can only blur once per frame
       and eliminates double draw of wrappedGui + container slots).
    2. TaskScreenBlockEntity.saveAdditional(ValueOutput): compare teamId against Util.NIL_UUID
       with Objects.equals instead of reference inequality.
    3. FTBTUtils.getPlayerByUUID(MinecraftServer, UUID): compare uuid against Util.NIL_UUID
       with Objects.equals instead of reference equality.

  open-parties-and-claims-neoforge-26.4-0.34.1.jar:
    1. IncludePlayerScreen$Builder.buildInternally(Screen): compare configData.getOwner()
       against mc.player.getUUID() with Objects.equals instead of reference equality.

  SkyAesthetics-Suite-26.4.jar:
    1. RangedOption.keyPressed(KeyEvent): replace legacy GLFW key comparisons (263/262)
       with MC 26.4 KeyEvent.isLeft() / KeyEvent.isRight() (matching AbstractSliderButton).

  AdAstra-Suite-26.4.jar:
    1. ModSkyRenderer, OverlayRenderer, Ti69App, PlanetsScreen: remove invokedynamic Supplier
       lambdas targeting removed MC 26.4 GameRenderer.get{PositionColor,PositionTex,
       PositionTexColor,RendertypeLines}Shader() immediately passed to no-op
       Pass37ClientCompat.setShader(Supplier) (fixes BootstrapMethodError/NoSuchMethodError
       when LambdaMetafactory resolves deleted MethodHandles on first execution).
    2. 5 Lunarian village structure NBTs (DataVersion=5136, skipped by DFU):
       data/ad_astra/structure/village/moon/lunarian_village/{cross,end,fork,hallway,turn}.nbt
       strip empty legacy HandItems/ArmorItems and default 0.085f HandDropChances/ArmorDropChances.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (NO COMPUTE_FRAMES), explicit
Opcodes.F_NEW frames, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ASM_DIR = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm")
JAVA_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin\java.exe")
JAVAC_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin\javac.exe")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

LUNARIAN_NBTS = [
    "data/ad_astra/structure/village/moon/lunarian_village/cross.nbt",
    "data/ad_astra/structure/village/moon/lunarian_village/end.nbt",
    "data/ad_astra/structure/village/moon/lunarian_village/fork.nbt",
    "data/ad_astra/structure/village/moon/lunarian_village/hallway.nbt",
    "data/ad_astra/structure/village/moon/lunarian_village/turn.nbt",
]

TARGETS = {
    "jm": [
        "journeymap/common/network/model/PlayerLoc.class",
        "journeymap/client/waypoint/ClientWaypointImpl.class",
        "journeymap/client/io/FileHandler.class",
    ],
    "ftb": [
        "dev/ftb/mods/ftblibrary/client/gui/MenuScreenWrapper.class",
        "dev/ftb/mods/ftbquests/block/entity/TaskScreenBlockEntity.class",
        "dev/ftb/mods/ftbteams/data/FTBTUtils.class",
    ],
    "opac": [
        "xaero/pac/client/gui/group/IncludePlayerScreen$Builder.class",
    ],
    "sky": [
        "fr/tathan/exoconfig/client/components/RangedOption.class",
    ],
    "adastra": [
        "earth/terrarium/adastra/client/dimension/ModSkyRenderer.class",
        "earth/terrarium/adastra/client/renderers/world/OverlayRenderer.class",
        "earth/terrarium/adastra/client/renderers/ti69/apps/Ti69App.class",
        "earth/terrarium/adastra/client/screens/PlanetsScreen.class",
    ],
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class Slice31Patcher {
    static boolean patchMode;
    static int changedClasses = 0;
    static int pendingIssues = 0;

    static void verifyClass(String name, byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(cn.name, out);
        return out;
    }

    static boolean patchPlayerLoc(ClassNode cn) {
        MethodNode mn = findMethod(cn, "encode", "(Lnet/minecraft/network/FriendlyByteBuf;)V");
        int fixed = 0, already = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("net/minecraft/network/FriendlyByteBuf")
                && mi.name.equals("writeByte")) {
                if (mi.desc.equals("(B)Lnet/minecraft/network/FriendlyByteBuf;")) {
                    fixed++;
                    if (patchMode) mi.desc = "(I)Lnet/minecraft/network/FriendlyByteBuf;";
                } else if (mi.desc.equals("(I)Lnet/minecraft/network/FriendlyByteBuf;")) {
                    already++;
                }
            }
        }
        if (fixed == 0 && already == 2) return false;
        if (fixed != 2) throw new IllegalStateException("Unexpected PlayerLoc.encode writeByte count: fixed=" + fixed + " already=" + already);
        return true;
    }

    static boolean patchClientWaypointImpl(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hasCustomTexture", "()Z");
        int fixed = 0, already = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("journeymap/common/waypoint/WaypointIcon")
                && (fi.name.equals("DEFAULT_ICON_DEATH") || fi.name.equals("DEFAULT_ICON_NORMAL"))) {
                AbstractInsnNode nxt = nextReal(fi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                    fixed++;
                    if (patchMode) {
                        mn.instructions.insertBefore(ji, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        ji.setOpcode(Opcodes.IFNE);
                    }
                } else if (nxt instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/util/Objects")
                    && mi.name.equals("equals")
                    && nextReal(mi) instanceof JumpInsnNode ji2
                    && ji2.getOpcode() == Opcodes.IFNE) {
                    already++;
                }
            }
        }
        if (fixed == 0 && already == 2) return false;
        if (fixed != 2) throw new IllegalStateException("Unexpected ClientWaypointImpl.hasCustomTexture state: fixed=" + fixed + " already=" + already);
        return true;
    }

    static boolean patchFileHandler(ClassNode cn) {
        MethodNode mn = findMethod(cn, "cleanupLegacyChunkCaches", "(Ljava/io/File;)V");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && mi.owner.equals("java/util/stream/BaseStream")
                && mi.name.equals("close")
                && mi.desc.equals("()V")) {
                return false;
            }
        }
        // Locate Files.walk -> Stream.filter -> Stream.forEach
        MethodInsnNode walkCall = null, forEachCall = null;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("java/nio/file/Files")
                && mi.name.equals("walk")) {
                walkCall = mi;
            } else if (walkCall != null && n instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/stream/Stream")
                && mi.name.equals("forEach")) {
                forEachCall = mi;
                break;
            }
        }
        if (walkCall == null || forEachCall == null) {
            throw new IllegalStateException("Could not locate Files.walk..forEach in FileHandler.cleanupLegacyChunkCaches");
        }
        if (!patchMode) return true;

        // Find outer catch handler target (java/lang/Exception)
        if (mn.tryCatchBlocks.size() != 1) {
            throw new IllegalStateException("Unexpected tryCatchBlocks count in cleanupLegacyChunkCaches: " + mn.tryCatchBlocks.size());
        }
        TryCatchBlockNode outer = mn.tryCatchBlocks.get(0);
        int streamVar = 3; // slots: 0=File dir, 1=File marker, 2=outer Exception, 3=Stream, 4=Throwable, 5=Throwable(close)
        int errVar = 4;
        int closeErrVar = 5;
        if (mn.maxLocals < 6) mn.maxLocals = 6;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseStart = new LabelNode();
        LabelNode lCloseEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lAfterClose = new LabelNode();

        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ASTORE, streamVar));
        pre.add(lTryStart);
        pre.add(new VarInsnNode(Opcodes.ALOAD, streamVar));
        mn.instructions.insert(walkCall, pre);

        InsnList post = new InsnList();
        post.add(lTryEnd);
        post.add(new VarInsnNode(Opcodes.ALOAD, streamVar));
        post.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/BaseStream", "close", "()V", true));
        post.add(new JumpInsnNode(Opcodes.GOTO, lAfterClose));

        Object[] fCatch = new Object[]{"java/io/File", "java/io/File", Opcodes.TOP, "java/util/stream/Stream"};
        Object[] fCloseCatch = new Object[]{"java/io/File", "java/io/File", Opcodes.TOP, "java/util/stream/Stream", "java/lang/Throwable"};
        post.add(lCatch);
        post.add(new FrameNode(Opcodes.F_NEW, fCatch.length, fCatch, 1, new Object[]{"java/lang/Throwable"}));
        post.add(new VarInsnNode(Opcodes.ASTORE, errVar));
        post.add(lCloseStart);
        post.add(new VarInsnNode(Opcodes.ALOAD, streamVar));
        post.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/BaseStream", "close", "()V", true));
        post.add(lCloseEnd);
        post.add(new JumpInsnNode(Opcodes.GOTO, lRethrow));

        post.add(lCloseCatch);
        post.add(new FrameNode(Opcodes.F_NEW, fCloseCatch.length, fCloseCatch, 1, new Object[]{"java/lang/Throwable"}));
        post.add(new VarInsnNode(Opcodes.ASTORE, closeErrVar));
        post.add(new VarInsnNode(Opcodes.ALOAD, errVar));
        post.add(new VarInsnNode(Opcodes.ALOAD, closeErrVar));
        post.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));

        post.add(lRethrow);
        post.add(new FrameNode(Opcodes.F_NEW, fCloseCatch.length, fCloseCatch, 0, new Object[]{}));
        post.add(new VarInsnNode(Opcodes.ALOAD, errVar));
        post.add(new InsnNode(Opcodes.ATHROW));

        post.add(lAfterClose);
        post.add(new FrameNode(Opcodes.F_NEW, fCatch.length, fCatch, 0, new Object[]{}));
        mn.instructions.insert(forEachCall, post);

        // Inner try-catch blocks must appear before outer catch block
        List<TryCatchBlockNode> newTcb = new ArrayList<>();
        newTcb.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        newTcb.add(new TryCatchBlockNode(lCloseStart, lCloseEnd, lCloseCatch, "java/lang/Throwable"));
        newTcb.add(outer);
        mn.tryCatchBlocks = newTcb;
        return true;
    }

    static boolean patchMenuScreenWrapper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        AbstractInsnNode[] insns = mn.instructions.toArray();
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        for (int i = 0; i < insns.length; i++) {
            if (insns[i] instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("dev/ftb/mods/ftblibrary/client/gui/MenuScreenWrapper")
                && mi.name.equals("extractBackground")
                && mi.desc.equals("(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V")) {
                AbstractInsnNode p1 = prevReal(insns[i]);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                    && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0) {
                    toRemove.add(p2);
                    toRemove.add(p1);
                    toRemove.add(insns[i]);
                } else {
                    throw new IllegalStateException("Unexpected instructions before MenuScreenWrapper.extractBackground");
                }
            }
        }
        if (toRemove.isEmpty()) return false;
        if (toRemove.size() != 3) throw new IllegalStateException("Unexpected extractBackground remove count: " + toRemove.size());
        if (patchMode) {
            for (AbstractInsnNode r : toRemove) mn.instructions.remove(r);
        }
        return true;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static boolean patchNilUuidCheck(ClassNode cn, String methodName, String methodDesc, int expectedJumpOp, int newJumpOp) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        int fixed = 0, already = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && fi.owner.equals("net/minecraft/util/Util")
                && fi.name.equals("NIL_UUID")
                && fi.desc.equals("Ljava/util/UUID;")) {
                AbstractInsnNode nxt = nextReal(fi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == expectedJumpOp) {
                    fixed++;
                    if (patchMode) {
                        mn.instructions.insertBefore(ji, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        ji.setOpcode(newJumpOp);
                    }
                } else if (nxt instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/util/Objects")
                    && mi.name.equals("equals")
                    && nextReal(mi) instanceof JumpInsnNode ji2
                    && ji2.getOpcode() == newJumpOp) {
                    already++;
                }
            }
        }
        if (fixed == 0 && already == 1) return false;
        if (fixed != 1) throw new IllegalStateException("Unexpected NIL_UUID state in " + cn.name + "." + methodName + ": fixed=" + fixed + " already=" + already);
        return true;
    }

    static boolean patchOpacIncludePlayer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "buildInternally", "(Lnet/minecraft/client/gui/screens/Screen;)Lxaero/pac/client/gui/group/IncludeGroupElementScreen;");
        int fixed = 0, already = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals("net/minecraft/client/player/LocalPlayer")
                && mi.name.equals("getUUID")
                && mi.desc.equals("()Ljava/util/UUID;")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPNE) {
                    fixed++;
                    if (patchMode) {
                        mn.instructions.insertBefore(ji, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        ji.setOpcode(Opcodes.IFEQ);
                    }
                } else if (nxt instanceof MethodInsnNode mi2
                    && mi2.getOpcode() == Opcodes.INVOKESTATIC
                    && mi2.owner.equals("java/util/Objects")
                    && mi2.name.equals("equals")
                    && nextReal(mi2) instanceof JumpInsnNode ji2
                    && ji2.getOpcode() == Opcodes.IFEQ) {
                    already++;
                }
            }
        }
        if (fixed == 0 && already == 1) return false;
        if (fixed != 1) throw new IllegalStateException("Unexpected IncludePlayerScreen$Builder state: fixed=" + fixed + " already=" + already);
        return true;
    }

    static boolean patchRangedOption(ClassNode cn) {
        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        int already = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/input/KeyEvent")
                && (mi.name.equals("isLeft") || mi.name.equals("isRight"))) {
                already++;
            }
        }
        if (already == 2) return false;

        int fixed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof IntInsnNode ii
                && ii.getOpcode() == Opcodes.SIPUSH
                && (ii.operand == 263 || ii.operand == 262)) {
                AbstractInsnNode pKey = prevReal(ii);
                AbstractInsnNode pEvent = pKey != null ? prevReal(pKey) : null;
                AbstractInsnNode nIf = nextReal(ii);
                AbstractInsnNode nOne = nIf != null ? nextReal(nIf) : null;
                AbstractInsnNode nGoto = nOne != null ? nextReal(nOne) : null;
                AbstractInsnNode nZero = nGoto != null ? nextReal(nGoto) : null;
                AbstractInsnNode nStore = nZero != null ? nextReal(nZero) : null;
                if (pKey instanceof MethodInsnNode mk && mk.owner.equals("net/minecraft/client/input/KeyEvent") && mk.name.equals("key")
                    && pEvent instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 1
                    && nIf instanceof JumpInsnNode jIf && jIf.getOpcode() == Opcodes.IF_ICMPNE
                    && nOne != null && nOne.getOpcode() == Opcodes.ICONST_1
                    && nGoto instanceof JumpInsnNode jGoto && jGoto.getOpcode() == Opcodes.GOTO
                    && nZero != null && nZero.getOpcode() == Opcodes.ICONST_0
                    && nStore instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ISTORE) {
                    String replacement = (ii.operand == 263) ? "isLeft" : "isRight";
                    fixed++;
                    if (patchMode) {
                        LabelNode lFalse = jIf.label;
                        LabelNode lEnd = jGoto.label;
                        mn.instructions.insertBefore(pKey, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent",
                            replacement, "()Z", false));
                        mn.instructions.remove(pKey);
                        mn.instructions.remove(ii);
                        mn.instructions.remove(nIf);
                        mn.instructions.remove(nOne);
                        mn.instructions.remove(nGoto);
                        mn.instructions.remove(nZero);
                        removeFrameAt(mn.instructions, lFalse);
                        removeFrameAt(mn.instructions, lEnd);
                    }
                } else {
                    throw new IllegalStateException("Unexpected RangedOption.keyPressed pattern around const=" + ii.operand);
                }
            }
        }
        if (fixed != 2) throw new IllegalStateException("Unexpected RangedOption.keyPressed fix count: " + fixed);
        return true;
    }

    static void removeFrameAt(InsnList list, LabelNode label) {
        AbstractInsnNode cur = label.getNext();
        while (cur != null && cur instanceof LineNumberNode) cur = cur.getNext();
        if (cur instanceof FrameNode) {
            list.remove(cur);
        }
    }

    static boolean isRemovedShaderIndy(AbstractInsnNode n) {
        if (!(n instanceof InvokeDynamicInsnNode indy)) return false;
        if (!indy.desc.equals("()Ljava/util/function/Supplier;")) return false;
        if (indy.bsmArgs == null) return false;
        for (Object arg : indy.bsmArgs) {
            if (arg instanceof Handle h
                && h.getOwner().equals("net/minecraft/client/renderer/GameRenderer")
                && (h.getName().startsWith("getPosition") || h.getName().startsWith("getRendertype"))
                && h.getName().endsWith("Shader")) {
                return true;
            }
        }
        return false;
    }

    static boolean patchAdAstraShaderClass(ClassNode cn, int expectedCount) {
        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (isRemovedShaderIndy(n)) {
                    AbstractInsnNode nxt = nextReal(n);
                    if (nxt instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("earth/terrarium/adastra/client/compat264/Pass37ClientCompat")
                        && mi.name.equals("setShader")
                        && mi.desc.equals("(Ljava/util/function/Supplier;)V")) {
                        fixed++;
                        if (patchMode) {
                            mn.instructions.remove(n);
                            mn.instructions.remove(mi);
                        }
                    } else {
                        throw new IllegalStateException("Shader indy not followed by setShader in " + cn.name + "." + mn.name);
                    }
                }
            }
        }
        if (fixed == 0) return false;
        if (fixed != expectedCount) {
            throw new IllegalStateException("Unexpected shader indy count in " + cn.name + ": " + fixed + " != " + expectedCount);
        }
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path workDir = Path.of(args[2]);
        patchMode = mode.equals("apply");

        Map<String, Integer> shaderCounts = Map.of(
            "earth/terrarium/adastra/client/dimension/ModSkyRenderer.class", 3,
            "earth/terrarium/adastra/client/renderers/world/OverlayRenderer.class", 1,
            "earth/terrarium/adastra/client/renderers/ti69/apps/Ti69App.class", 1,
            "earth/terrarium/adastra/client/screens/PlanetsScreen.class", 4
        );

        String[] files = switch (kind) {
            case "jm" -> new String[]{
                "journeymap/common/network/model/PlayerLoc.class",
                "journeymap/client/waypoint/ClientWaypointImpl.class",
                "journeymap/client/io/FileHandler.class",
            };
            case "ftb" -> new String[]{
                "dev/ftb/mods/ftblibrary/client/gui/MenuScreenWrapper.class",
                "dev/ftb/mods/ftbquests/block/entity/TaskScreenBlockEntity.class",
                "dev/ftb/mods/ftbteams/data/FTBTUtils.class",
            };
            case "opac" -> new String[]{
                "xaero/pac/client/gui/group/IncludePlayerScreen$Builder.class",
            };
            case "sky" -> new String[]{
                "fr/tathan/exoconfig/client/components/RangedOption.class",
            };
            case "adastra" -> new String[]{
                "earth/terrarium/adastra/client/dimension/ModSkyRenderer.class",
                "earth/terrarium/adastra/client/renderers/world/OverlayRenderer.class",
                "earth/terrarium/adastra/client/renderers/ti69/apps/Ti69App.class",
                "earth/terrarium/adastra/client/screens/PlanetsScreen.class",
            };
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };

        for (String rel : files) {
            Path p = workDir.resolve(rel);
            byte[] in = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean dirty = switch (rel) {
                case "journeymap/common/network/model/PlayerLoc.class" -> patchPlayerLoc(cn);
                case "journeymap/client/waypoint/ClientWaypointImpl.class" -> patchClientWaypointImpl(cn);
                case "journeymap/client/io/FileHandler.class" -> patchFileHandler(cn);
                case "dev/ftb/mods/ftblibrary/client/gui/MenuScreenWrapper.class" -> patchMenuScreenWrapper(cn);
                case "dev/ftb/mods/ftbquests/block/entity/TaskScreenBlockEntity.class" ->
                    patchNilUuidCheck(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V", Opcodes.IF_ACMPEQ, Opcodes.IFNE);
                case "dev/ftb/mods/ftbteams/data/FTBTUtils.class" ->
                    patchNilUuidCheck(cn, "getPlayerByUUID", "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)Lnet/minecraft/server/level/ServerPlayer;", Opcodes.IF_ACMPNE, Opcodes.IFEQ);
                case "xaero/pac/client/gui/group/IncludePlayerScreen$Builder.class" -> patchOpacIncludePlayer(cn);
                case "fr/tathan/exoconfig/client/components/RangedOption.class" -> patchRangedOption(cn);
                default -> patchAdAstraShaderClass(cn, shaderCounts.get(rel));
            };
            if (dirty) {
                if (patchMode) {
                    byte[] out = writeClass(cn);
                    Files.write(p, out);
                    changedClasses++;
                } else {
                    pendingIssues++;
                }
            }
        }
        System.out.println("RESULT kind=" + kind + " mode=" + mode + " changed=" + changedClasses + " pending=" + pendingIssues);
        if (!patchMode && pendingIssues > 0) System.exit(1);
    }
}
"""

# Minimal lossless NBT codec (preserves exact tag types, order, and float values)
_NBT_END, _NBT_BYTE, _NBT_SHORT, _NBT_INT, _NBT_LONG, _NBT_FLOAT, _NBT_DOUBLE = range(7)
_NBT_BYTES, _NBT_STRING, _NBT_LIST, _NBT_COMPOUND, _NBT_INTS, _NBT_LONGS = range(7, 13)


def _nbt_read(data: bytes):
    pos = 0

    def u8() -> int:
        nonlocal pos
        v = data[pos]
        pos += 1
        return v

    def read_str() -> str:
        nonlocal pos
        n = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        s = data[pos : pos + n].decode("utf-8")
        pos += n
        return s

    def read_payload(tid: int):
        nonlocal pos
        if tid == _NBT_BYTE:
            v = struct.unpack_from(">b", data, pos)[0]
            pos += 1
            return v
        if tid == _NBT_SHORT:
            v = struct.unpack_from(">h", data, pos)[0]
            pos += 2
            return v
        if tid == _NBT_INT:
            v = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            return v
        if tid == _NBT_LONG:
            v = struct.unpack_from(">q", data, pos)[0]
            pos += 8
            return v
        if tid == _NBT_FLOAT:
            v = struct.unpack_from(">f", data, pos)[0]
            pos += 4
            return v
        if tid == _NBT_DOUBLE:
            v = struct.unpack_from(">d", data, pos)[0]
            pos += 8
            return v
        if tid == _NBT_BYTES:
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            v = data[pos : pos + n]
            pos += n
            return v
        if tid == _NBT_STRING:
            return read_str()
        if tid == _NBT_LIST:
            et = u8()
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            return (et, [read_payload(et) for _ in range(n)])
        if tid == _NBT_COMPOUND:
            items = []
            while True:
                t = u8()
                if t == _NBT_END:
                    break
                k = read_str()
                items.append((k, t, read_payload(t)))
            return items
        if tid == _NBT_INTS:
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            v = list(struct.unpack_from(f">{n}i", data, pos))
            pos += 4 * n
            return v
        if tid == _NBT_LONGS:
            n = struct.unpack_from(">i", data, pos)[0]
            pos += 4
            v = list(struct.unpack_from(f">{n}q", data, pos))
            pos += 8 * n
            return v
        raise ValueError(f"Unknown NBT tag {tid}")

    rt = u8()
    rname = read_str()
    return (rname, rt, read_payload(rt))


def _nbt_write(root) -> bytes:
    out = bytearray()

    def w_str(s: str):
        b = s.encode("utf-8")
        out.extend(struct.pack(">H", len(b)))
        out.extend(b)

    def w_payload(tid: int, val):
        if tid == _NBT_BYTE:
            out.extend(struct.pack(">b", val))
        elif tid == _NBT_SHORT:
            out.extend(struct.pack(">h", val))
        elif tid == _NBT_INT:
            out.extend(struct.pack(">i", val))
        elif tid == _NBT_LONG:
            out.extend(struct.pack(">q", val))
        elif tid == _NBT_FLOAT:
            out.extend(struct.pack(">f", val))
        elif tid == _NBT_DOUBLE:
            out.extend(struct.pack(">d", val))
        elif tid == _NBT_BYTES:
            out.extend(struct.pack(">i", len(val)))
            out.extend(val)
        elif tid == _NBT_STRING:
            w_str(val)
        elif tid == _NBT_LIST:
            et, lst = val
            out.append(et)
            out.extend(struct.pack(">i", len(lst)))
            for el in lst:
                w_payload(et, el)
        elif tid == _NBT_COMPOUND:
            for k, t, v in val:
                out.append(t)
                w_str(k)
                w_payload(t, v)
            out.append(_NBT_END)
        elif tid == _NBT_INTS:
            out.extend(struct.pack(">i", len(val)))
            out.extend(struct.pack(f">{len(val)}i", *val))
        elif tid == _NBT_LONGS:
            out.extend(struct.pack(">i", len(val)))
            out.extend(struct.pack(f">{len(val)}q", *val))
        else:
            raise ValueError(f"Unknown NBT tag {tid}")

    rname, rt, rval = root
    out.append(rt)
    w_str(rname)
    w_payload(rt, rval)
    return bytes(out)


def _strip_legacy_entity_nbt(raw_bytes: bytes) -> tuple[bytes, int]:
    is_gz = raw_bytes[:2] == b"\x1f\x8b"
    data = gzip.decompress(raw_bytes) if is_gz else raw_bytes
    root = _nbt_read(data)
    rname, rt, rval = root
    if rt != _NBT_COMPOUND:
        return raw_bytes, 0
    removed = 0
    new_root = []
    for k, t, v in rval:
        if k == "entities" and t == _NBT_LIST and v[0] == _NBT_COMPOUND:
            new_ents = []
            for ent in v[1]:
                new_ent = []
                for ek, et, ev in ent:
                    if ek == "nbt" and et == _NBT_COMPOUND:
                        new_nbt = []
                        for nk, nt, nv in ev:
                            if nk in ("HandItems", "ArmorItems") and nt == _NBT_LIST and nv[0] == _NBT_COMPOUND and all(len(c) == 0 for c in nv[1]):
                                removed += 1
                                continue
                            if nk in ("HandDropChances", "ArmorDropChances") and nt == _NBT_LIST and nv[0] == _NBT_FLOAT and all(abs(x - 0.085) < 1e-5 for x in nv[1]):
                                removed += 1
                                continue
                            new_nbt.append((nk, nt, nv))
                        new_ent.append((ek, et, new_nbt))
                    else:
                        new_ent.append((ek, et, ev))
                new_ents.append(new_ent)
            new_root.append((k, t, (_NBT_COMPOUND, new_ents)))
        else:
            new_root.append((k, t, v))
    if removed == 0:
        return raw_bytes, 0
    encoded = _nbt_write((rname, rt, new_root))
    if is_gz:
        buf = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
            gz.write(encoded)
        return buf.getvalue(), removed
    return encoded, removed


def asm_classpath() -> str:
    parts = [
        ASM_DIR / "asm" / "9.11" / "asm-9.11.jar",
        ASM_DIR / "asm-tree" / "9.11" / "asm-tree-9.11.jar",
        ASM_DIR / "asm-commons" / "9.11" / "asm-commons-9.11.jar",
        ASM_DIR / "asm-analysis" / "9.11" / "asm-analysis-9.11.jar",
        ASM_DIR / "asm-util" / "9.11" / "asm-util-9.11.jar",
    ]
    missing = [str(p) for p in parts if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.11 jars: {missing}")
    return os.pathsep.join(str(p) for p in parts)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_kind(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
    for kind, reqs in TARGETS.items():
        if reqs[0] in names:
            return kind
    raise ValueError(f"Unrecognized Slice 31 JAR: {jar_path}")


def audit_jar(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith(("META-INF/jars/", "META-INF/jarjar/")) and n.endswith(".jar"):
                info = z.getinfo(n)
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(f"{n}:compress={info.compress_type}")
                    continue
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as jz:
                        if jz.testzip() is not None:
                            bad_jij.append(f"{n}:corrupt")
                except Exception as e:
                    bad_jij.append(f"{n}:{e}")
    return tz is None, dups, bad_jij


def repack_jar(src: Path, replacements: dict[str, bytes]) -> None:
    tmp = src.with_suffix(".tmp_w4_s31")
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = replacements.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME)
            ni.external_attr = info.external_attr
            if info.filename.startswith(("META-INF/jars/", "META-INF/jarjar/")) and info.filename.endswith(".jar"):
                ni.compress_type = zipfile.ZIP_STORED
            else:
                ni.compress_type = info.compress_type
            zout.writestr(ni, data)
    os.replace(tmp, src)


def run_on_jar(mode: str, jar_path: Path, helper_dir: Path, asm_cp: str, tmp_root: Path) -> int:
    kind = detect_kind(jar_path)
    work_dir = tmp_root / f"work_{kind}_{os.urandom(4).hex()}"
    work_dir.mkdir(parents=True, exist_ok=True)
    nbt_updates: dict[str, bytes] = {}
    nbt_pending = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        for rel in TARGETS[kind]:
            dst = work_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(rel))
        if kind == "adastra":
            for nbt in LUNARIAN_NBTS:
                raw = z.read(nbt)
                upd, rem = _strip_legacy_entity_nbt(raw)
                if rem > 0:
                    nbt_pending += rem
                    nbt_updates[nbt] = upd

    proc = subprocess.run(
        [str(JAVA_BIN), "-cp", f"{helper_dir}{os.pathsep}{asm_cp}", "Slice31Patcher", mode, kind, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if proc.stdout.strip():
        print(f"  [{jar_path.name}] {proc.stdout.strip()}")
    if proc.stderr.strip():
        print(f"  [{jar_path.name} stderr] {proc.stderr.strip()}", file=sys.stderr)

    if mode == "check":
        if nbt_pending > 0:
            print(f"  [{jar_path.name}] PENDING_NBT={nbt_pending}")
        if proc.returncode not in (0, 1):
            raise RuntimeError(f"Patcher failed rc={proc.returncode} on {jar_path}")
        return 1 if (proc.returncode != 0 or nbt_pending > 0) else 0

    if proc.returncode != 0:
        raise RuntimeError(f"Patcher apply failed rc={proc.returncode} on {jar_path}")

    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        for rel in TARGETS[kind]:
            new_b = (work_dir / rel).read_bytes()
            if new_b != z.read(rel):
                replacements[rel] = new_b
    replacements.update(nbt_updates)
    if replacements:
        repack_jar(jar_path, replacements)
        print(f"  [{jar_path.name}] REPACKED {len(replacements)} entries (nbt_removed={nbt_pending})")
    else:
        print(f"  [{jar_path.name}] ALREADY PATCHED (0 changes)")
    return 0


def compile_helper(tmp_root: Path, asm_cp: str) -> Path:
    helper_dir = tmp_root / "helper"
    helper_dir.mkdir(parents=True, exist_ok=True)
    src = helper_dir / "Slice31Patcher.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [str(JAVAC_BIN), "-cp", asm_cp, str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return helper_dir


def self_test(jars: list[Path], helper_dir: Path, asm_cp: str, tmp_root: Path) -> int:
    ok = True
    for src in jars:
        kind = detect_kind(src)
        c1 = tmp_root / f"st_{kind}_1.jar"
        c2 = tmp_root / f"st_{kind}_2.jar"
        cneg = tmp_root / f"st_{kind}_neg.jar"
        shutil.copy2(src, c1)
        shutil.copy2(src, c2)
        shutil.copy2(src, cneg)

        r0 = run_on_jar("check", cneg, helper_dir, asm_cp, tmp_root)
        run_on_jar("apply", c1, helper_dir, asm_cp, tmp_root)
        sha1 = sha256_file(c1)
        chk1 = run_on_jar("check", c1, helper_dir, asm_cp, tmp_root)

        run_on_jar("apply", c1, helper_dir, asm_cp, tmp_root)
        sha1_idem = sha256_file(c1)
        chk2 = run_on_jar("check", c1, helper_dir, asm_cp, tmp_root)

        run_on_jar("apply", c2, helper_dir, asm_cp, tmp_root)
        sha2 = sha256_file(c2)

        tz_ok, dups, bad_jij = audit_jar(c1)
        idem = (sha1 == sha1_idem) and (chk2 == 0)
        det = (sha1 == sha2)
        neg = (r0 == 1)
        print(
            f"SELF_TEST[{src.name}] r0={r0} chk1={chk1} chk2={chk2} "
            f"IDEM={idem} DET={det} NEG={neg} testzip={'None' if tz_ok else 'BAD'} "
            f"dups={dups} bad_jij={bad_jij} sha={sha1}"
        )
        if not (chk1 == 0 and idem and det and neg and tz_ok and dups == 0 and not bad_jij):
            ok = False
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 4 Slice 31 patcher")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", nargs="+", type=Path)
    g.add_argument("--apply", nargs="+", type=Path)
    g.add_argument("--self-test", nargs="+", type=Path)
    args = ap.parse_args()

    asm_cp = asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w4_s31_") as td:
        tmp_root = Path(td)
        helper_dir = compile_helper(tmp_root, asm_cp)
        if args.self_test:
            return self_test(args.self_test, helper_dir, asm_cp, tmp_root)
        mode = "check" if args.check else "apply"
        jars = args.check if args.check else args.apply
        rc = 0
        for jar in jars:
            r = run_on_jar(mode, jar, helper_dir, asm_cp, tmp_root)
            if r != 0:
                rc = r
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
