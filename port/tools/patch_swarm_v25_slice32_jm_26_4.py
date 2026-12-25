#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for journeymap-neoforge-26.4-6.0.12.jar.

Fixes Wave 3 Slice 32 proven bugs across JourneyMap and its embedded journeymap-api JiJ
(repacked with ZIP_STORED):
  1. PacketHandler: handleTeleportPacket uses waypoint coords (blocks arbitrary-coord TP bypass);
     onAdminScreenOpen & onServerAdminSave require server.isSingleplayerOwner(sender.nameAndId())
     instead of dist-based isClient() (blocks LAN guest config read/overwrite).
  2. LogFormatter.checkErrors: advance thrown = getCause() / maxRecursion-- for non-Exception
     Throwables (prevents 100% CPU infinite loop on Errors).
  3. NativeImageMixin: blendPixel reads/writes RGB$ABGR32 on ABGR pixel (fixes R<->B swap);
     both blendPixel & blendPixelRGBA compute alpha srcA + dstA*(1-srcA) instead of srcA^2.
  4. ServerEventHandler.sendPlayerTrackingData: gate hideOp with Services.COMMON_SERVICE.isOp(radarPlayer).
  5. HandshakePacket: reuse single daemon ScheduledExecutorService for disconnects and guard
     catch-block disconnect() to Side.SERVER with non-null sender.
  6. WaypointImpl.equals: fix inverted origin equality check (use Objects.equals).
  7. WaypointGroupImpl: addWaypoint returns WaypointStore.save(...) result; hashCode hashes guid only.
  8. WaypointStore.save: null-guard event before isCancelled().
  9. PlayerRadarManager: remove null playerEntity instead of inserting null; synchronize reset().
 10. JourneyMapTeleport.attemptTeleport: check mcServer == null before getPlayerList(); return
     actual teleport result instead of always false.
 11. journeymap-api JiJ EntityRegistrationEvent: preserve constructor map copy, invert
     LivingEntity.class.isAssignableFrom(entityClass), and use getOrDefault(..., emptyList()).
 12. TaskController.performTasks: unlock ReentrantLock on manager==null return and exceptions.
 13. RegionImageCache$3: check new File(dir, name).isDirectory() instead of parent dir.
 14. IconSetFileHandler.ensureEntityIconSet: close Stream<PackResources> and each PackResources.
 15. PngjHelper.mergeFiles: close PngWriter quietly on normal exit and exception unwind.
 16. RegionImageHandler.getMergedChunks: blit sx1..sx2,sy1..sy2 to correct destination offset
     with bounds checks; close image before returning null.
 17. WaypointRenderer.<init>: initialize deleteQueue = new ArrayList<>().
 18. WaypointDecorationRenderer.angleToBeacon: fix angle -= 180.0 -> 360.0 - angle.
 19. WaypointDrawStepFactory.prepareSteps: null-guard WaypointGroupStore.get(groupId).
 20. ScrollPane: fix updateScrolling event.y() -> event.x(); guard mouseDragged division when i <= j.
 21. EditGroupPopup.keyPressed & WaypointEditor.keyPressed: GLFW 257 -> SDL3 RETURN(40)/KP_ENTER(88).
 22. JmUI.init & JmUILegacy.init: MouseButtonInfo(0, 0) -> MouseButtonInfo(1, 0) (SDL3 Left).
 23. TextBox & ColorPaletteScreen: isHighlighted() -> isFocused(); fix numeric regex "[^-\\d]"
     and apply filtered text when !allowNegative.
 24. WaypointPanel.extractItem: restore enableScissor() if an exception happens while disabled.
 25. LabelVars.draw & DrawUtil.drawLabels: remove duplicate identical DrawUtil.drawLabel call.
 26. CmdEditWaypoint.execute: null-guard Waypoint before new ClientWaypointImpl(wp).
 27. JourneymapClient.disable: call stopMapping() before clearing initialized/enabled flags.
 28. PlayerConnectHandler.onDisconnect: still run cleanup when mc.level/mc.player is null.
 29. JmBlockAccess.isValid: use level minY/maxY (fallback -64..320) instead of hardcoded 0..256.
 30. EntityDTO.<init>: use Optional.orElse(null) instead of unguarded Optional.get() on team color.
 31. BlockInfoLayer: null-guard blockMD and mc.level; reset blockInfoTaskRunning on error.
 32. Earcut.eliminateHoles: skip null linkedList (empty hole polygon).
 33. GroupPanel, NotificationPanel, DimensionPanel: only dispatch mouseClicked to slot under cursor
     and short-circuit when a widget consumes the click.
 34. ClientWaypointImpl.getPrettyName: format TeamColor via ChatFormatting instead of enum name.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, Opcodes.F_NEW, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\journeymap-neoforge-26.4-6.0.12.jar")
API_JIJ_ENTRY = "META-INF/jarjar/journeymap-api-neoforge-26.4-2.0.0.jar"

MAIN_TARGETS = [
    "journeymap/common/network/handler/PacketHandler.class",
    "journeymap/common/log/LogFormatter.class",
    "journeymap/common/mixin/client/NativeImageMixin.class",
    "journeymap/common/events/ServerEventHandler.class",
    "journeymap/common/network/packets/HandshakePacket.class",
    "journeymap/common/waypoint/WaypointImpl.class",
    "journeymap/common/waypoint/WaypointGroupImpl.class",
    "journeymap/common/waypoint/WaypointStore.class",
    "journeymap/common/util/PlayerRadarManager.class",
    "journeymap/common/util/JourneyMapTeleport.class",
    "journeymap/client/task/multi/TaskController.class",
    "journeymap/client/model/region/RegionImageCache$3.class",
    "journeymap/client/io/IconSetFileHandler.class",
    "journeymap/client/io/PngjHelper.class",
    "journeymap/client/io/RegionImageHandler.class",
    "journeymap/client/render/ingame/WaypointRenderer.class",
    "journeymap/client/render/ingame/WaypointDecorationRenderer.class",
    "journeymap/client/render/draw/WaypointDrawStepFactory.class",
    "journeymap/client/ui/component/ScrollPane.class",
    "journeymap/client/ui/waypointmanager/group/EditGroupPopup.class",
    "journeymap/client/ui/waypointmanager/waypoint/WaypointEditor.class",
    "journeymap/client/ui/component/screens/JmUI.class",
    "journeymap/client/ui/component/screens/JmUILegacy.class",
    "journeymap/client/ui/component/TextBox.class",
    "journeymap/client/ui/colorpalette/ColorPaletteScreen.class",
    "journeymap/client/ui/waypointmanager/waypoint/WaypointPanel.class",
    "journeymap/client/ui/minimap/LabelVars.class",
    "journeymap/client/render/draw/DrawUtil.class",
    "journeymap/client/command/CmdEditWaypoint.class",
    "journeymap/client/JourneymapClient.class",
    "journeymap/client/event/handlers/PlayerConnectHandler.class",
    "journeymap/client/world/JmBlockAccess.class",
    "journeymap/client/model/entity/EntityDTO.class",
    "journeymap/client/ui/fullscreen/layer/BlockInfoLayer.class",
    "earcut4j/Earcut.class",
    "journeymap/client/ui/waypointmanager/group/GroupPanel.class",
    "journeymap/client/ui/waypointmanager/notification/NotificationPanel.class",
    "journeymap/client/ui/waypointmanager/waypoint/DimensionPanel.class",
    "journeymap/client/waypoint/ClientWaypointImpl.class",
]

API_TARGETS = [
    "journeymap/api/v2/client/event/EntityRegistrationEvent.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice32JM {
    static int pending = 0;
    static int already = 0;

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && isMeta(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static void bump(boolean isAlready) {
        if (isAlready) already++; else pending++;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader vr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vr.accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean isIntConst(AbstractInsnNode n, int val) {
        if (n instanceof IntInsnNode ii) {
            return (ii.getOpcode() == Opcodes.BIPUSH || ii.getOpcode() == Opcodes.SIPUSH) && ii.operand == val;
        }
        if (n instanceof LdcInsnNode l && l.cst instanceof Integer i) return i == val;
        if (val >= -1 && val <= 5) return n.getOpcode() == Opcodes.ICONST_0 + val;
        return false;
    }

    static AbstractInsnNode pushInt(int val) {
        if (val >= -1 && val <= 5) return new InsnNode(Opcodes.ICONST_0 + val);
        if (val >= -128 && val <= 127) return new IntInsnNode(Opcodes.BIPUSH, val);
        if (val >= -32768 && val <= 32767) return new IntInsnNode(Opcodes.SIPUSH, val);
        return new LdcInsnNode(val);
    }

    static void addHelperIfMissing(ClassNode cn, MethodNode m) {
        if (!hasMethod(cn, m.name, m.desc)) cn.methods.add(m);
    }

    // 1. PacketHandler
    static boolean patchPacketHandler(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 1a. handleTeleportPacket: replace location.getX/Y/Z with wp.getX/Y/Z (local 8 = WaypointImpl)
        MethodNode ht = reqMethod(cn, "handleTeleportPacket", "(Lnet/minecraft/server/level/ServerPlayer;Ljourneymap/common/network/model/Location;)V");
        boolean htAlready = false;
        int tpFixed = 0;
        for (AbstractInsnNode n = ht.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/common/waypoint/WaypointImpl")
                    && (mi.name.equals("getX") || mi.name.equals("getY") || mi.name.equals("getZ"))) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt != null && nxt.getOpcode() == Opcodes.I2D) {
                    AbstractInsnNode store = nextReal(nxt);
                    if (store instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.DSTORE && sv.var == 13) {
                        htAlready = true;
                    }
                }
            }
        }
        if (htAlready) {
            bump(true);
        } else {
            // Find the 3 consecutive aload 2; invokeinterface Location.getX/Y/Z; dstore 13/15/17
            List<AbstractInsnNode[]> hits = new ArrayList<>();
            for (AbstractInsnNode n = ht.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 2) {
                    AbstractInsnNode c = nextReal(v);
                    AbstractInsnNode st = nextReal(c);
                    if (c instanceof MethodInsnNode mi && mi.owner.equals("journeymap/common/network/model/Location")
                            && ((mi.name.equals("getX") && st instanceof VarInsnNode sv1 && sv1.var == 13)
                             || (mi.name.equals("getY") && st instanceof VarInsnNode sv2 && sv2.var == 15)
                             || (mi.name.equals("getZ") && st instanceof VarInsnNode sv3 && sv3.var == 17))) {
                        hits.add(new AbstractInsnNode[]{v, c});
                    }
                }
            }
            if (hits.size() != 3) throw new IllegalStateException("PacketHandler.handleTeleportPacket expected 3 Location.getX/Y/Z stores, got " + hits.size());
            bump(false);
            if (!checkOnly) {
                for (AbstractInsnNode[] h : hits) {
                    VarInsnNode v = (VarInsnNode) h[0];
                    MethodInsnNode mi = (MethodInsnNode) h[1];
                    v.var = 8; // wp
                    MethodInsnNode wpCall = new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/common/waypoint/WaypointImpl", mi.name, "()I", false);
                    ht.instructions.set(mi, wpCall);
                    ht.instructions.insert(wpCall, new InsnNode(Opcodes.I2D));
                    tpFixed++;
                }
                changed = true;
            }
        }
        // 1b. onAdminScreenOpen & onServerAdminSave: replace Services.COMMON_SERVICE.isClient() with oalgo$isSingleplayerOwner(sender)
        String helperName = "oalgo$isSingleplayerOwner";
        String helperDesc = "(Lnet/minecraft/server/level/ServerPlayer;)Z";
        String[][] adminMethods = {
            {"onAdminScreenOpen", "(Lnet/minecraft/server/level/ServerPlayer;ILjava/lang/String;)V"},
            {"onServerAdminSave", "(Lnet/minecraft/server/level/ServerPlayer;Ljava/lang/Integer;Ljava/lang/String;Ljava/lang/String;)V"},
        };
        for (String[] sig : adminMethods) {
            MethodNode m = reqMethod(cn, sig[0], sig[1]);
            boolean mAlready = false;
            AbstractInsnNode getS = null, callIsC = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals(helperName) && mi.desc.equals(helperDesc)) {
                    mAlready = true;
                    break;
                }
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("journeymap/api/services/Services") && fi.name.equals("COMMON_SERVICE")) {
                    AbstractInsnNode nxt = nextReal(fi);
                    if (nxt instanceof MethodInsnNode mi && mi.name.equals("isClient") && mi.desc.equals("()Z")) {
                        getS = fi;
                        callIsC = mi;
                        break;
                    }
                }
            }
            if (mAlready) {
                bump(true);
            } else {
                if (getS == null) throw new IllegalStateException("PacketHandler." + sig[0] + " missing COMMON_SERVICE.isClient()");
                bump(false);
                if (!checkOnly) {
                    m.instructions.set(getS, new VarInsnNode(Opcodes.ALOAD, 1));
                    m.instructions.set(callIsC, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
                    changed = true;
                }
            }
        }
        if (!checkOnly && changed && !hasMethod(cn, helperName, helperDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode lRetFalse = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "nameAndId", "()Lnet/minecraft/server/players/NameAndId;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "isSingleplayerOwner", "(Lnet/minecraft/server/players/NameAndId;)Z", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lRetFalse);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/level/ServerPlayer"}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }
        return changed;
    }

    // 2. LogFormatter.checkErrors
    static boolean patchLogFormatter(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "checkErrors", "(Ljava/lang/Throwable;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Throwable") && mi.name.equals("getCause")) {
                // Already patched if no INSTANCEOF Exception immediately before
                AbstractInsnNode p = prevReal(mi);
                if (p != null && p.getOpcode() == Opcodes.ALOAD) {
                    bump(true);
                    return false;
                }
            }
        }
        // Find: aload 0; instanceof java/lang/Exception; ifeq <target>; aload 0; checkcast Exception; invokevirtual getCause; astore 0; iinc 1 -1
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.equals("java/lang/Exception")) {
                AbstractInsnNode al0 = prevReal(ti);
                AbstractInsnNode ifeq = nextReal(ti);
                AbstractInsnNode al0b = nextReal(ifeq);
                AbstractInsnNode cc = nextReal(al0b);
                AbstractInsnNode gc = nextReal(cc);
                if (al0 instanceof VarInsnNode && ifeq instanceof JumpInsnNode && ifeq.getOpcode() == Opcodes.IFEQ
                        && al0b instanceof VarInsnNode && cc instanceof TypeInsnNode && cc.getOpcode() == Opcodes.CHECKCAST
                        && gc instanceof MethodInsnNode gcm && gcm.name.equals("getCause")) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.remove(al0);
                        m.instructions.remove(ti);
                        m.instructions.remove(ifeq);
                        m.instructions.remove(cc);
                        gcm.owner = "java/lang/Throwable";
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("LogFormatter.checkErrors unexpected pattern");
    }

    // 3. NativeImageMixin (blendPixel ABGR + both alpha formulas)
    static boolean patchNativeImageMixin(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        MethodNode bp = reqMethod(cn, "blendPixel", "(III)V");
        boolean bpAbgrAlready = false;
        for (AbstractInsnNode n = bp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/cartography/color/RGB$ABGR32")) {
                bpAbgrAlready = true;
                break;
            }
        }
        if (bpAbgrAlready) {
            bump(true);
        } else {
            // In blendPixel, iload 4 starts the dst pixel extraction (4 ARGB calls) and final ARGB.color call
            int dstCount = 0;
            int packCount = 0;
            List<MethodInsnNode> toAbgr = new ArrayList<>();
            boolean seenDst = false;
            for (AbstractInsnNode n = bp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 4) {
                    AbstractInsnNode nxt = nextReal(v);
                    if (nxt instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/ARGB")
                            && (mi.name.equals("alpha") || mi.name.equals("blue") || mi.name.equals("green") || mi.name.equals("red"))) {
                        seenDst = true;
                        toAbgr.add(mi);
                        dstCount++;
                    }
                } else if (seenDst && n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/util/ARGB") && mi.name.equals("color")) {
                    toAbgr.add(mi);
                    packCount++;
                }
            }
            if (dstCount != 4 || packCount != 1) {
                throw new IllegalStateException("NativeImageMixin.blendPixel expected 4 dst + 1 pack ARGB calls, got " + dstCount + "/" + packCount);
            }
            bump(false);
            if (!checkOnly) {
                for (MethodInsnNode mi : toAbgr) {
                    mi.owner = "journeymap/client/cartography/color/RGB$ABGR32";
                }
                changed = true;
            }
        }
        // Fix alpha formula in both blendPixel and blendPixelRGBA: fload 5; fload 5; fmul; ... -> fload 5; ...
        for (String name : new String[]{"blendPixel", "blendPixelRGBA"}) {
            MethodNode m = reqMethod(cn, name, "(III)V");
            boolean foundBad = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.FLOAD && v1.var == 5) {
                    AbstractInsnNode v2 = nextReal(v1);
                    AbstractInsnNode fm = nextReal(v2);
                    AbstractInsnNode v9 = nextReal(fm);
                    if (v2 instanceof VarInsnNode vv2 && vv2.getOpcode() == Opcodes.FLOAD && vv2.var == 5
                            && fm != null && fm.getOpcode() == Opcodes.FMUL
                            && v9 instanceof VarInsnNode vv9 && vv9.getOpcode() == Opcodes.FLOAD && vv9.var == 9) {
                        foundBad = true;
                        bump(false);
                        if (!checkOnly) {
                            m.instructions.remove(v2);
                            m.instructions.remove(fm);
                            changed = true;
                        }
                        break;
                    }
                }
            }
            if (!foundBad) {
                // Verify already fixed (fload 5; fload 9)
                boolean ok = false;
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.FLOAD && v1.var == 5) {
                        AbstractInsnNode v9 = nextReal(v1);
                        if (v9 instanceof VarInsnNode vv9 && vv9.getOpcode() == Opcodes.FLOAD && vv9.var == 9) {
                            ok = true;
                            break;
                        }
                    }
                }
                if (!ok) throw new IllegalStateException("NativeImageMixin." + name + " missing expected alpha blend pattern");
                bump(true);
            }
        }
        return changed;
    }

    // 4. ServerEventHandler.sendPlayerTrackingData
    static boolean patchServerEventHandler(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "sendPlayerTrackingData", "(Lnet/minecraft/server/level/ServerPlayer;Z)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals("journeymap/common/properties/GlobalProperties") && fi.name.equals("hideOps")) {
                // Look for booleanValue() then istore 11 (unpatched) vs ifeq (patched)
                AbstractInsnNode a = nextReal(fi); // get()
                AbstractInsnNode b = nextReal(a);  // booleanValue()
                AbstractInsnNode c = nextReal(b);
                if (c instanceof JumpInsnNode jc && jc.getOpcode() == Opcodes.IFEQ) {
                    bump(true);
                    return false;
                }
                if (c instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE && sv.var == 11) {
                    bump(false);
                    if (!checkOnly) {
                        LabelNode lFalse = new LabelNode();
                        LabelNode lEnd = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "journeymap/api/services/Services", "COMMON_SERVICE", "Ljourneymap/api/services/CommonPlatformService;"));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 7)); // radarPlayer
                        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "journeymap/api/services/CommonPlatformService", "isOp", "(Lnet/minecraft/world/entity/player/Player;)Z", true));
                        ins.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                        ins.add(new InsnNode(Opcodes.ICONST_1));
                        ins.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
                        ins.add(lFalse);
                        ins.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{
                            "journeymap/common/events/ServerEventHandler", "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER,
                            "java/util/List", "java/util/List", "journeymap/common/properties/GlobalProperties",
                            "java/util/Iterator", "net/minecraft/server/level/ServerPlayer",
                            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                        }, 0, new Object[]{}));
                        ins.add(new InsnNode(Opcodes.ICONST_0));
                        ins.add(lEnd);
                        ins.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{
                            "journeymap/common/events/ServerEventHandler", "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER,
                            "java/util/List", "java/util/List", "journeymap/common/properties/GlobalProperties",
                            "java/util/Iterator", "net/minecraft/server/level/ServerPlayer",
                            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                        }, 1, new Object[]{Opcodes.INTEGER}));
                        m.instructions.insert(b, ins);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("ServerEventHandler.sendPlayerTrackingData missing hideOps pattern");
    }

    // 5. HandshakePacket
    static boolean patchHandshakePacket(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 5a. disconnect: use shared daemon ScheduledExecutorService (oalgo$EXEC) + schedule via server thread
        MethodNode disc = reqMethod(cn, "disconnect", "(Lnet/minecraft/server/level/ServerPlayer;Ljava/lang/String;)V");
        String execField = "oalgo$DISCONNECT_EXEC";
        boolean execAlready = hasField(cn, execField);
        if (execAlready) {
            bump(true);
        } else {
            AbstractInsnNode callNew = null;
            for (AbstractInsnNode n = disc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/Executors")
                        && mi.name.equals("newSingleThreadScheduledExecutor")) {
                    callNew = mi;
                    break;
                }
            }
            if (callNew == null) throw new IllegalStateException("HandshakePacket.disconnect missing newSingleThreadScheduledExecutor");
            bump(false);
            if (!checkOnly) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, execField,
                    "Ljava/util/concurrent/ScheduledExecutorService;", null, null));
                disc.instructions.set(callNew, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, execField,
                    "Ljava/util/concurrent/ScheduledExecutorService;"));
                // Also wrap lambda$disconnect$0 body to run on server thread if available
                MethodNode lam = reqMethod(cn, "lambda$disconnect$0", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/chat/Component;)V");
                lam.instructions.clear();
                LabelNode lDirect = new LabelNode();
                LabelNode lDone = new LabelNode();
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                lam.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
                lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
                lam.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                lam.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDirect));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                lam.instructions.add(new InvokeDynamicInsnNode("run", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/chat/Component;)Ljava/lang/Runnable;",
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getType("()V"),
                    new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$disconnectNow", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/chat/Component;)V", false),
                    Type.getType("()V")));
                lam.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "execute", "(Ljava/lang/Runnable;)V", false));
                lam.instructions.add(new InsnNode(Opcodes.RETURN));
                lam.instructions.add(lDirect);
                lam.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/network/chat/Component", "net/minecraft/server/MinecraftServer"}, 0, new Object[]{}));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                lam.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                lam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$disconnectNow", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/chat/Component;)V", false));
                lam.instructions.add(lDone);
                lam.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/network/chat/Component"}, 0, new Object[]{}));
                lam.instructions.add(new InsnNode(Opcodes.RETURN));
                // oalgo$disconnectNow
                MethodNode dn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$disconnectNow", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/network/chat/Component;)V", null, null);
                LabelNode lEnd = new LabelNode();
                dn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                dn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer", "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
                dn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
                dn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                dn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer", "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
                dn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                dn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl", "disconnect", "(Lnet/minecraft/network/chat/Component;)V", false));
                dn.instructions.add(lEnd);
                dn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/network/chat/Component"}, 0, new Object[]{}));
                dn.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(dn);
                // oalgo$newDaemonThread
                MethodNode tf = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$newDaemonThread", "(Ljava/lang/Runnable;)Ljava/lang/Thread;", null, null);
                tf.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Thread"));
                tf.instructions.add(new InsnNode(Opcodes.DUP));
                tf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                tf.instructions.add(new LdcInsnNode("JM-HandshakeDisconnect"));
                tf.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Thread", "<init>", "(Ljava/lang/Runnable;Ljava/lang/String;)V", false));
                tf.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                tf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                tf.instructions.add(new InsnNode(Opcodes.ICONST_1));
                tf.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "setDaemon", "(Z)V", false));
                tf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                tf.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(tf);
                // oalgo$safeDisconnect(PacketContext, String)
                MethodNode sd = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeDisconnect", "(Lcommonnetwork/networking/data/PacketContext;Ljava/lang/String;)V", null, null);
                LabelNode lRet = new LabelNode();
                sd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sd.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                sd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "commonnetwork/networking/data/PacketContext", "side", "()Lcommonnetwork/networking/data/Side;", false));
                sd.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "commonnetwork/networking/data/Side", "SERVER", "Lcommonnetwork/networking/data/Side;"));
                sd.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
                sd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "commonnetwork/networking/data/PacketContext", "sender", "()Lnet/minecraft/server/level/ServerPlayer;", false));
                sd.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                sd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                sd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "commonnetwork/networking/data/PacketContext", "sender", "()Lnet/minecraft/server/level/ServerPlayer;", false));
                sd.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                sd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "disconnect", "(Lnet/minecraft/server/level/ServerPlayer;Ljava/lang/String;)V", false));
                sd.instructions.add(lRet);
                sd.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"commonnetwork/networking/data/PacketContext", "java/lang/String"}, 0, new Object[]{}));
                sd.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(sd);
                // Init field in <clinit>
                MethodNode cl = reqMethod(cn, "<clinit>", "()V");
                InsnList ci = new InsnList();
                ci.add(new InvokeDynamicInsnNode("newThread", "()Ljava/util/concurrent/ThreadFactory;",
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getType("(Ljava/lang/Runnable;)Ljava/lang/Thread;"),
                    new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$newDaemonThread", "(Ljava/lang/Runnable;)Ljava/lang/Thread;", false),
                    Type.getType("(Ljava/lang/Runnable;)Ljava/lang/Thread;")));
                ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/Executors", "newSingleThreadScheduledExecutor",
                    "(Ljava/util/concurrent/ThreadFactory;)Ljava/util/concurrent/ScheduledExecutorService;", false));
                ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, execField, "Ljava/util/concurrent/ScheduledExecutorService;"));
                cl.instructions.insert(ci);
                changed = true;
            }
        }
        // 5b. Guard disconnect call in handle() catch block via oalgo$safeDisconnect(ctx, msg)
        MethodNode h = reqMethod(cn, "handle", "(Lcommonnetwork/networking/data/PacketContext;)V");
        boolean hAlready = false;
        for (AbstractInsnNode n = h.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("oalgo$safeDisconnect")) {
                hAlready = true;
                break;
            }
        }
        if (hAlready) {
            bump(true);
        } else {
            // Find the last call to disconnect inside catch block (aload 0; invokevirtual sender; ...; invokestatic disconnect)
            AbstractInsnNode lastDisc = null;
            for (AbstractInsnNode n = h.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("disconnect")
                        && mi.desc.equals("(Lnet/minecraft/server/level/ServerPlayer;Ljava/lang/String;)V")) {
                    lastDisc = mi;
                }
            }
            if (lastDisc == null) throw new IllegalStateException("HandshakePacket.handle missing disconnect call");
            // Check right before lastDisc: if ctx.sender() precedes string concat, remove invokevirtual sender
            AbstractInsnNode senderCall = null;
            for (AbstractInsnNode p = prevReal(lastDisc); p != null; p = prevReal(p)) {
                if (p instanceof MethodInsnNode mi && mi.owner.equals("commonnetwork/networking/data/PacketContext") && mi.name.equals("sender")) {
                    senderCall = mi;
                    break;
                }
                if (p instanceof JumpInsnNode) break;
            }
            if (senderCall == null) throw new IllegalStateException("HandshakePacket.handle missing ctx.sender() before catch disconnect");
            bump(false);
            if (!checkOnly) {
                h.instructions.remove(senderCall);
                h.instructions.set(lastDisc, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeDisconnect",
                    "(Lcommonnetwork/networking/data/PacketContext;Ljava/lang/String;)V", false));
                changed = true;
            }
        }
        return changed;
    }

    // 6. WaypointImpl.equals
    static boolean patchWaypointImpl(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "equals", "(Ljava/lang/Object;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals(cn.name) && fi.name.equals("origin")) {
                AbstractInsnNode a2 = nextReal(fi); // aload 2
                AbstractInsnNode f2 = nextReal(a2); // getfield origin
                AbstractInsnNode call = nextReal(f2);
                AbstractInsnNode jmp = nextReal(call);
                if (call instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("equals")) {
                    bump(true);
                    return false;
                }
                if (call instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("equals")
                        && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        ji.setOpcode(Opcodes.IFNE);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("WaypointImpl.equals missing inverted origin.equals pattern");
    }

    // 7. WaypointGroupImpl (addWaypoint + hashCode)
    static boolean patchWaypointGroupImpl(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        MethodNode aw = reqMethod(cn, "addWaypoint", "(Ljourneymap/api/v2/common/waypoint/Waypoint;)Z");
        boolean awAlready = false;
        for (AbstractInsnNode n = aw.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/common/waypoint/WaypointStore") && mi.name.equals("save")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt != null && nxt.getOpcode() == Opcodes.IRETURN) {
                    awAlready = true;
                } else if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                    bump(false);
                    if (!checkOnly) {
                        aw.instructions.set(nxt, new InsnNode(Opcodes.IRETURN));
                        changed = true;
                    }
                    break;
                }
            }
        }
        if (awAlready) bump(true);
        MethodNode hc = reqMethod(cn, "hashCode", "()I");
        boolean hcUsesName = false;
        for (AbstractInsnNode n = hc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("name")) {
                hcUsesName = true;
                break;
            }
        }
        if (!hcUsesName) {
            bump(true);
        } else {
            bump(false);
            if (!checkOnly) {
                hc.instructions.clear();
                hc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hc.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "guid", "Ljava/lang/String;"));
                hc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "hashCode", "(Ljava/lang/Object;)I", false));
                hc.instructions.add(new InsnNode(Opcodes.IRETURN));
                changed = true;
            }
        }
        return changed;
    }

    // 8. WaypointStore.save
    static boolean patchWaypointStore(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "save", "(Ljourneymap/client/waypoint/ClientWaypointImpl;ZZLjourneymap/common/waypoint/WaypointScope;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/api/v2/common/event/common/WaypointEvent")
                    && mi.name.equals("isCancelled")) {
                AbstractInsnNode ld = prevReal(mi);
                AbstractInsnNode p2 = prevReal(ld);
                if (p2 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    bump(true);
                    return false;
                }
                AbstractInsnNode jmp = nextReal(mi);
                if (ld instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ALOAD
                        && jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    bump(false);
                    if (!checkOnly) {
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, lv.var));
                        ins.add(new JumpInsnNode(Opcodes.IFNULL, ji.label));
                        m.instructions.insertBefore(lv, ins);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("WaypointStore.save missing event.isCancelled() pattern");
    }

    // 9. PlayerRadarManager
    static boolean patchPlayerRadarManager(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 9a. updatePlayers: if playerEntity == null -> remove(uuid) else put(uuid, playerEntity)
        MethodNode up = reqMethod(cn, "updatePlayers", "(Ljourneymap/common/network/model/PlayerLocation;)V");
        if (hasMethod(cn, "oalgo$putOrRemove", "(Ljava/util/Map;Ljava/util/UUID;Lnet/minecraft/world/entity/player/Player;)V")) {
            bump(true);
        } else {
            AbstractInsnNode put = null;
            for (AbstractInsnNode n = up.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("put")) {
                    put = mi;
                    break;
                }
            }
            if (put == null) throw new IllegalStateException("PlayerRadarManager.updatePlayers missing Map.put");
            AbstractInsnNode pop = nextReal(put);
            if (pop == null || pop.getOpcode() != Opcodes.POP) throw new IllegalStateException("PlayerRadarManager.updatePlayers expected POP after Map.put");
            bump(false);
            if (!checkOnly) {
                up.instructions.set(put, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$putOrRemove",
                    "(Ljava/util/Map;Ljava/util/UUID;Lnet/minecraft/world/entity/player/Player;)V", false));
                up.instructions.remove(pop);
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$putOrRemove",
                    "(Ljava/util/Map;Ljava/util/UUID;Lnet/minecraft/world/entity/player/Player;)V", null, null);
                LabelNode lRem = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRem));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                h.instructions.add(new InsnNode(Opcodes.POP));
                h.instructions.add(new InsnNode(Opcodes.RETURN));
                h.instructions.add(lRem);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "java/util/UUID", "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                h.instructions.add(new InsnNode(Opcodes.POP));
                h.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(h);
                changed = true;
            }
        }
        // 9b. reset(): synchronize on this.lock
        MethodNode rs = reqMethod(cn, "reset", "()V");
        boolean rsSync = false;
        for (AbstractInsnNode n = rs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.MONITORENTER) { rsSync = true; break; }
        }
        if (rsSync) {
            bump(true);
        } else {
            bump(false);
            if (!checkOnly) {
                rs.instructions.clear();
                rs.tryCatchBlocks.clear();
                LabelNode lStart = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lCatch = new LabelNode();
                rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/lang/Object;"));
                rs.instructions.add(new InsnNode(Opcodes.DUP));
                rs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                rs.instructions.add(new InsnNode(Opcodes.MONITORENTER));
                rs.instructions.add(lStart);
                rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "playersOnServer", "Ljava/util/Map;"));
                rs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
                rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rs.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
                rs.instructions.add(lEnd);
                rs.instructions.add(new InsnNode(Opcodes.RETURN));
                rs.instructions.add(lCatch);
                rs.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
                rs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rs.instructions.add(new InsnNode(Opcodes.MONITOREXIT));
                rs.instructions.add(new InsnNode(Opcodes.ATHROW));
                rs.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
                changed = true;
            }
        }
        return changed;
    }

    // 10. JourneyMapTeleport (attemptTeleport null check + teleportEntity return value)
    static boolean patchJourneyMapTeleport(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        MethodNode m = reqMethod(cn, "attemptTeleport", "(Lnet/minecraft/world/entity/Entity;Ljourneymap/common/network/model/Location;)Z");
        int idxNull = -1, idxPL = -1, idx = 0;
        AbstractInsnNode getPlBlock = null, nullCheckStart = null, nullCheckEnd = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 3) {
                AbstractInsnNode nxt = nextReal(v);
                if (nxt instanceof MethodInsnNode mi && mi.name.equals("getPlayerList") && idxPL < 0) {
                    idxPL = idx;
                    getPlBlock = v;
                }
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL && idxNull < 0) {
                    idxNull = idx;
                    nullCheckStart = v;
                }
            }
            if (nullCheckStart != null && nullCheckEnd == null && n.getOpcode() == Opcodes.IRETURN) {
                nullCheckEnd = n;
            }
            idx++;
        }
        if (idxNull < 0 || idxPL < 0) throw new IllegalStateException("JourneyMapTeleport.attemptTeleport unexpected structure");
        if (idxNull < idxPL) {
            bump(true);
        } else {
            bump(false);
            if (!checkOnly) {
                InsnList moved = new InsnList();
                AbstractInsnNode cur = nullCheckStart;
                List<AbstractInsnNode> toRem = new ArrayList<>();
                JumpInsnNode ifnn = null;
                while (cur != null) {
                    toRem.add(cur);
                    if (ifnn == null && cur instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                        ifnn = ji;
                    }
                    if (cur == nullCheckEnd) break;
                    cur = cur.getNext();
                }
                for (AbstractInsnNode r : toRem) {
                    m.instructions.remove(r);
                    moved.add(r);
                }
                LabelNode lNotNull = new LabelNode();
                if (ifnn != null) ifnn.label = lNotNull;
                moved.add(lNotNull);
                moved.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                    cn.name, "net/minecraft/world/entity/Entity", "journeymap/common/network/model/Location",
                    "net/minecraft/server/MinecraftServer", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.TOP,
                    "net/minecraft/server/level/ServerPlayer"
                }, 0, new Object[]{}));
                m.instructions.insertBefore(getPlBlock, moved);
                changed = true;
            }
        }
        // 10b. teleportEntity: return (serverPlayer.teleport(transition) != null)
        MethodNode te = reqMethod(cn, "teleportEntity", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;Ljourneymap/common/network/model/Location;)Z");
        if (hasField(cn, "oalgo$TP_OK")) {
            bump(true);
        } else {
            AbstractInsnNode retFalse = null;
            int tpCalls = 0;
            for (AbstractInsnNode n = te.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/level/ServerPlayer")
                        && mi.name.equals("teleport")
                        && mi.desc.equals("(Lnet/minecraft/world/level/portal/TeleportTransition;)Lnet/minecraft/server/level/ServerPlayer;")) {
                    tpCalls++;
                }
                if (n.getOpcode() == Opcodes.IRETURN) retFalse = n;
            }
            if (tpCalls < 2 || retFalse == null) throw new IllegalStateException("JourneyMapTeleport.teleportEntity unexpected structure tpCalls=" + tpCalls);
            AbstractInsnNode beforeRet = prevReal(retFalse);
            if (beforeRet == null || beforeRet.getOpcode() != Opcodes.ICONST_0) throw new IllegalStateException("JourneyMapTeleport.teleportEntity expected ICONST_0 before IRETURN");
            bump(false);
            if (!checkOnly) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$TP_OK", "Ljava/lang/ThreadLocal;", "Ljava/lang/ThreadLocal<Ljava/lang/Boolean;>;", null));
                MethodNode cl = reqMethod(cn, "<clinit>", "()V");
                InsnList ci = new InsnList();
                ci.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                ci.add(new InsnNode(Opcodes.DUP));
                ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$TP_OK", "Ljava/lang/ThreadLocal;"));
                cl.instructions.insert(ci);
                List<AbstractInsnNode> pops = new ArrayList<>();
                for (AbstractInsnNode n = te.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/level/ServerPlayer") && mi.name.equals("teleport")) {
                        AbstractInsnNode nxtPop = nextReal(mi);
                        if (nxtPop != null && nxtPop.getOpcode() == Opcodes.POP) {
                            pops.add(nxtPop);
                        }
                    }
                }
                for (AbstractInsnNode nxtPop : pops) {
                    te.instructions.set(nxtPop, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$recordTp", "(Lnet/minecraft/server/level/ServerPlayer;)V", false));
                }
                InsnList entry = new InsnList();
                entry.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TP_OK", "Ljava/lang/ThreadLocal;"));
                entry.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
                te.instructions.insert(entry);
                te.instructions.set(beforeRet, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$consumeTp", "()Z", false));

                MethodNode rec = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$recordTp", "(Lnet/minecraft/server/level/ServerPlayer;)V", null, null);
                LabelNode lF = new LabelNode(), lD = new LabelNode();
                rec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TP_OK", "Ljava/lang/ThreadLocal;"));
                rec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rec.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lF));
                rec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
                rec.instructions.add(new JumpInsnNode(Opcodes.GOTO, lD));
                rec.instructions.add(lF);
                rec.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/level/ServerPlayer"}, 1, new Object[]{"java/lang/ThreadLocal"}));
                rec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
                rec.instructions.add(lD);
                rec.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/server/level/ServerPlayer"}, 2, new Object[]{"java/lang/ThreadLocal", "java/lang/Boolean"}));
                rec.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
                rec.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(rec);

                MethodNode con = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$consumeTp", "()Z", null, null);
                con.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TP_OK", "Ljava/lang/ThreadLocal;"));
                con.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
                con.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                con.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TP_OK", "Ljava/lang/ThreadLocal;"));
                con.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
                con.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
                con.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                con.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
                con.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(con);
                changed = true;
            }
        }
        return changed;
    }

    // 11. journeymap-api JiJ: EntityRegistrationEvent
    static boolean patchEntityRegistrationEvent(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 11a. <init>(Map): putAll param map if non-null
        MethodNode init = reqMethod(cn, "<init>", "(Ljava/util/Map;)V");
        boolean initAlready = false;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("putAll")) { initAlready = true; break; }
        }
        if (initAlready) {
            bump(true);
        } else {
            AbstractInsnNode ret = null;
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) ret = n;
            }
            if (ret == null) throw new IllegalStateException("EntityRegistrationEvent.<init> missing RETURN");
            bump(false);
            if (!checkOnly) {
                LabelNode lSkip = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entityClasses", "Ljava/util/Map;"));
                ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putAll", "(Ljava/util/Map;)V", true));
                ins.add(lSkip);
                ins.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/Map"}, 0, new Object[]{}));
                init.instructions.insertBefore(ret, ins);
                changed = true;
            }
        }
        // 11b. addEntity: swap entityClass.isAssignableFrom(LivingEntity.class) -> LivingEntity.class.isAssignableFrom(entityClass)
        MethodNode ae = reqMethod(cn, "addEntity", "(Ljava/lang/Class;)Ljourneymap/api/v2/client/event/EntityRegistrationEvent;");
        for (AbstractInsnNode n = ae.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isAssignableFrom")) {
                AbstractInsnNode arg = prevReal(mi);
                AbstractInsnNode recv = prevReal(arg);
                if (recv instanceof LdcInsnNode && arg instanceof VarInsnNode) {
                    bump(true);
                } else if (recv instanceof VarInsnNode && arg instanceof LdcInsnNode) {
                    bump(false);
                    if (!checkOnly) {
                        ae.instructions.remove(recv);
                        ae.instructions.insert(arg, recv);
                        changed = true;
                    }
                } else {
                    throw new IllegalStateException("EntityRegistrationEvent.addEntity unexpected isAssignableFrom args");
                }
                break;
            }
        }
        // 11c. getEntityClasses: getOrDefault(type, Collections.emptyList())
        MethodNode ge = reqMethod(cn, "getEntityClasses", "(Ljourneymap/api/v2/client/event/EntityRegistrationEvent$Type;)Ljava/util/List;");
        for (AbstractInsnNode n = ge.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map")) {
                if (mi.name.equals("getOrDefault")) {
                    bump(true);
                } else if (mi.name.equals("get")) {
                    bump(false);
                    if (!checkOnly) {
                        ge.instructions.insertBefore(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                        ge.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                        changed = true;
                    }
                }
                break;
            }
        }
        return changed;
    }

    // 12. TaskController.performTasks
    static boolean patchTaskController(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "performTasks", "()V");
        // Idempotency: check if unlock appears >= 2 times
        int unlocks = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/locks/ReentrantLock") && mi.name.equals("unlock")) unlocks++;
        }
        if (unlocks >= 2) {
            bump(true);
            return false;
        }
        // Find early RETURN after "No task managers enabled!" and the tryLock branch
        AbstractInsnNode earlyRet = null;
        AbstractInsnNode tryStart = null;
        AbstractInsnNode mainUnlockGetThis = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("tryLock")) {
                AbstractInsnNode jmp = nextReal(mi); // ifeq
                tryStart = jmp.getNext();
            }
            if (n instanceof LdcInsnNode l && "No task managers enabled!".equals(l.cst)) {
                for (AbstractInsnNode w = n; w != null; w = w.getNext()) {
                    if (w.getOpcode() == Opcodes.RETURN) { earlyRet = w; break; }
                }
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/locks/ReentrantLock") && mi.name.equals("unlock")) {
                // Walk back 2 real insns to aload 0
                mainUnlockGetThis = prevReal(prevReal(mi));
            }
        }
        if (tryStart == null || earlyRet == null || mainUnlockGetThis == null) {
            throw new IllegalStateException("TaskController.performTasks unexpected structure");
        }
        bump(false);
        if (!checkOnly) {
            // 1) Unlock right before earlyRet's timer.stop (walk back to ldc? No, right before `earlyRet` is safe, profiler popped then unlock!)
            InsnList eu = new InsnList();
            eu.add(new VarInsnNode(Opcodes.ALOAD, 0));
            eu.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/util/concurrent/locks/ReentrantLock;"));
            eu.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
            m.instructions.insertBefore(earlyRet, eu);
            // 2) Add two disjoint try-finally ranges [lA, lB) and [lC, lD) -> lUnlockRethrow (wait: lB is right after earlyRet, lC is next real after earlyRet)
            LabelNode lA = new LabelNode(), lB = new LabelNode(), lC = new LabelNode(), lD = new LabelNode();
            LabelNode lHandler = new LabelNode();
            m.instructions.insertBefore(tryStart, lA);
            m.instructions.insert(earlyRet, lB);
            AbstractInsnNode afterEarly = earlyRet.getNext(); // lB
            while (afterEarly != null && isMeta(afterEarly)) afterEarly = afterEarly.getNext();
            if (afterEarly == null) throw new IllegalStateException("TaskController missing code after early return");
            m.instructions.insertBefore(afterEarly, lC);
            m.instructions.insertBefore(mainUnlockGetThis, lD);
            // Append handler right at end of method (after final return)
            m.instructions.add(lHandler);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/util/profiling/ProfilerFiller", "journeymap/client/log/StatTimer"}, 1, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lock", "Ljava/util/concurrent/locks/ReentrantLock;"));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/locks/ReentrantLock", "unlock", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.ATHROW));
            // Insert BEFORE existing catch-any handlers so lock is unlocked before outer finally
            m.tryCatchBlocks.add(0, new TryCatchBlockNode(lC, lD, lHandler, null));
            m.tryCatchBlocks.add(0, new TryCatchBlockNode(lA, lB, lHandler, null));
            // Keep existing outer finally covering lHandler? Actually outer finally calls timer.stop() + profiler.pop()!
            // If we put lHandler BEFORE the outer catch? Wait, outer catch ends at 335, so jumping to lHandler (which is AFTER 365) wouldn't run outer finally!
            // So insert a TryCatchBlockNode covering lHandler -> existing outer catch target!
            LabelNode outerCatch = null;
            for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                if (tcb.type == null && tcb.handler != lHandler) { outerCatch = tcb.handler; break; }
            }
            if (outerCatch != null) {
                LabelNode lHStart = new LabelNode();
                LabelNode lHEnd = new LabelNode();
                m.instructions.insert(lHandler, lHStart);
                m.instructions.add(lHEnd);
                m.tryCatchBlocks.add(new TryCatchBlockNode(lHStart, lHEnd, outerCatch, null));
            }
        }
        return !checkOnly;
    }

    // 13. RegionImageCache$1
    static boolean patchRegionImageCache1(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "accept", "(Ljava/io/File;Ljava/lang/String;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/io/File") && mi.name.equals("isDirectory")) {
                AbstractInsnNode p = prevReal(mi);
                if (p instanceof MethodInsnNode pm && pm.name.equals("<init>")) {
                    bump(true);
                    return false;
                }
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                    bump(false);
                    if (!checkOnly) {
                        InsnList ins = new InsnList();
                        ins.add(new TypeInsnNode(Opcodes.NEW, "java/io/File"));
                        ins.add(new InsnNode(Opcodes.DUP));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/io/File", "<init>", "(Ljava/io/File;Ljava/lang/String;)V", false));
                        m.instructions.insertBefore(v, ins);
                        m.instructions.remove(v);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("RegionImageCache$1.accept unexpected pattern");
    }

    // 14. IconSetFileHandler
    static boolean patchIconSetFileHandler(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "ensureEntityIconSet", "(Ljava/lang/String;Z)V");
        String hName = "oalgo$scanPack";
        String hDesc = "(Lnet/minecraft/server/packs/repository/Pack;Ljava/lang/String;)V";
        if (hasMethod(cn, hName, hDesc)) {
            bump(true);
            return false;
        }
        // Find `entry.open()` call inside loop
        AbstractInsnNode loopForStart = null, loopForEnd = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/packs/repository/Pack") && mi.name.equals("open")) {
                loopForStart = prevReal(mi); // aload <entry>
                // Find the GOTO jumping back to the inner iterator loop header or outer loop header
                for (AbstractInsnNode w = mi; w != null; w = w.getNext()) {
                    if (w instanceof MethodInsnNode wmi && wmi.name.equals("hasNext")) {
                        // Inner loop ends right after its closing goto, which is followed by outer loop goto
                        // Better: look for `toList()` right after `open()`, replace `entry.open().toList()...` up to closing brace?
                        // Even cleaner: add helper `oalgo$openAndClose(Pack, String)` replacing the `open()..addEntityIcons` body inside `for (Pack entry : ...)`!
                        break;
                    }
                }
                break;
            }
        }
        if (loopForStart == null) throw new IllegalStateException("IconSetFileHandler missing Pack.open()");
        // Find the iterator loop header for `rpr.getAvailablePacks()` (first iterator loop in try block)
        AbstractInsnNode openCall = nextReal(loopForStart);
        AbstractInsnNode toListCall = nextReal(openCall);
        AbstractInsnNode iterCall = nextReal(toListCall);
        AbstractInsnNode astoreInner = nextReal(iterCall);
        if (!(astoreInner instanceof VarInsnNode aInner && aInner.getOpcode() == Opcodes.ASTORE)) {
            throw new IllegalStateException("IconSetFileHandler unexpected inner iterator pattern");
        }
        // Replace `entry.open().toList().iterator()` with `oalgo$scanPack(entry, setName); List.of().iterator()`!
        // That keeps outer loop & try/catch completely untouched while closing Stream & every PackResources cleanly!
        bump(false);
        if (!checkOnly) {
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0)); // setName
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyIterator", "()Ljava/util/Iterator;", false));
            m.instructions.insertBefore(openCall, ins);
            m.instructions.remove(openCall);
            m.instructions.remove(toListCall);
            m.instructions.remove(iterCall);

            // Build oalgo$scanPack(Pack entry, String setName) with try-with-resources on Stream and each PackResources
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            LabelNode lTryS = new LabelNode(), lEndS = new LabelNode(), lCatchS = new LabelNode();
            LabelNode lLoopS = new LabelNode(), lAfterS = new LabelNode();
            LabelNode lTryP = new LabelNode(), lEndP = new LabelNode(), lCatchP = new LabelNode();
            LabelNode lLoopD = new LabelNode(), lAfterD = new LabelNode(), lNextP = new LabelNode();
            LabelNode lCloseS = new LabelNode(), lRet = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/packs/repository/Pack", "open", "()Ljava/util/stream/Stream;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2)); // stream
            h.instructions.add(lTryS);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCloseS));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // itPack
            h.instructions.add(lLoopS);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream", "java/util/Iterator"}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCloseS));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/packs/PackResources"));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4)); // pack
            h.instructions.add(lTryP);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/server/packs/PackType", "CLIENT_RESOURCES", "Lnet/minecraft/server/packs/PackType;"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "getNamespaces", "(Lnet/minecraft/server/packs/PackType;)Ljava/util/Set;", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5)); // itDom
            h.instructions.add(lLoopD);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream", "java/util/Iterator", "net/minecraft/server/packs/PackResources", "java/util/Iterator"}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAfterD));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            h.instructions.add(new LdcInsnNode("textures/entity_icons"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/server/packs/PackType", "CLIENT_RESOURCES", "Lnet/minecraft/server/packs/PackType;"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "getResource", "(Lnet/minecraft/server/packs/PackType;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/server/packs/resources/IoSupplier;", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lLoopD));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "addEntityIcons", "(Lnet/minecraft/resources/Identifier;Ljava/lang/String;Z)Z", false));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoopD));
            h.instructions.add(lAfterD);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream", "java/util/Iterator", "net/minecraft/server/packs/PackResources"}, 0, new Object[]{}));
            h.instructions.add(lEndP);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "close", "()V", true));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoopS));
            h.instructions.add(lCatchP);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream", "java/util/Iterator", "net/minecraft/server/packs/PackResources"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "close", "()V", true));
            h.instructions.add(new InsnNode(Opcodes.ATHROW));
            h.instructions.add(lCloseS);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream"}, 0, new Object[]{}));
            h.instructions.add(lEndS);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            h.instructions.add(lRet);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream"}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            h.instructions.add(lCatchS);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNextP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
            h.instructions.add(lNextP);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/server/packs/repository/Pack", "java/lang/String", "java/util/stream/Stream"}, 1, new Object[]{"java/lang/Throwable"}));
            h.instructions.add(new InsnNode(Opcodes.ATHROW));
            h.tryCatchBlocks.add(new TryCatchBlockNode(lTryP, lEndP, lCatchP, null));
            h.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lEndS, lCatchS, null));
            cn.methods.add(h);
        }
        return !checkOnly;
    }

    // 15. PngjHelper.mergeFiles
    static boolean patchPngjHelper(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "mergeFiles", "([Ljava/io/File;Ljava/io/File;II)V");
        if (hasMethod(cn, "oalgo$closeWriter", "(Lar/com/hjg/pngj/PngWriter;)V")) {
            bump(true);
            return false;
        }
        AbstractInsnNode rethrow = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ATHROW) rethrow = n;
        }
        if (rethrow == null) throw new IllegalStateException("PngjHelper.mergeFiles missing ATHROW");
        bump(false);
        if (!checkOnly) {
            // Call oalgo$closeWriter(pngw) right before ATHROW (pngw is local 8)
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$closeWriter", "(Lar/com/hjg/pngj/PngWriter;)V", false));
            m.instructions.insertBefore(rethrow, ins);
            MethodNode cw = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$closeWriter", "(Lar/com/hjg/pngj/PngWriter;)V", null, null);
            LabelNode lT = new LabelNode(), lE = new LabelNode(), lC = new LabelNode(), lR = new LabelNode();
            cw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cw.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lR));
            cw.instructions.add(lT);
            cw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "ar/com/hjg/pngj/PngWriter", "close", "()V", false));
            cw.instructions.add(lE);
            cw.instructions.add(new JumpInsnNode(Opcodes.GOTO, lR));
            cw.instructions.add(lC);
            cw.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"ar/com/hjg/pngj/PngWriter"}, 1, new Object[]{"java/lang/Exception"}));
            cw.instructions.add(new InsnNode(Opcodes.POP));
            cw.instructions.add(lR);
            cw.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"ar/com/hjg/pngj/PngWriter"}, 0, new Object[]{}));
            cw.instructions.add(new InsnNode(Opcodes.RETURN));
            cw.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, "java/lang/Exception"));
            cn.methods.add(cw);
        }
        return !checkOnly;
    }

    // 16. RegionImageHandler.getMergedChunks
    static boolean patchRegionImageHandler(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "getMergedChunks",
            "(Ljava/io/File;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/level/ChunkPos;Ljourneymap/client/model/map/MapType;Ljava/lang/Boolean;Lcom/mojang/blaze3d/platform/NativeImage;Ljava/lang/Integer;Ljava/lang/Integer;ZZ)Lcom/mojang/blaze3d/platform/NativeImage;");
        if (hasMethod(cn, "oalgo$blitRegion", "(Lcom/mojang/blaze3d/platform/NativeImage;Lcom/mojang/blaze3d/platform/NativeImage;IIIIIIII)V")) {
            bump(true);
            return false;
        }
        // Find `iconst_0; istore 37` right before pixel copy loop (x=0..sx2, y=0..sy2) ending at `iconst_1; istore 32`
        AbstractInsnNode loopStart = null, loopEnd = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_0) {
                AbstractInsnNode s37 = nextReal(n);
                if (s37 instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE && sv.var == 37) {
                    loopStart = n;
                }
            }
            if (loopStart != null && n.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode s32 = nextReal(n);
                if (s32 instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE && sv.var == 32) {
                    loopEnd = n;
                    break;
                }
            }
        }
        // Also find `aconst_null; areturn` for allowNullImage && !imageDrawn
        AbstractInsnNode nullRet = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ACONST_NULL) {
                AbstractInsnNode ar = nextReal(n);
                if (ar != null && ar.getOpcode() == Opcodes.ARETURN) { nullRet = n; break; }
            }
        }
        if (loopStart == null || loopEnd == null || nullRet == null) {
            throw new IllegalStateException("RegionImageHandler.getMergedChunks unexpected pattern");
        }
        bump(false);
        if (!checkOnly) {
            // Remove [loopStart .. loopEnd) and replace with oalgo$blitRegion call
            List<AbstractInsnNode> toRem = new ArrayList<>();
            for (AbstractInsnNode c = loopStart; c != null && c != loopEnd; c = c.getNext()) toRem.add(c);
            InsnList blit = new InsnList();
            blit.add(new VarInsnNode(Opcodes.ALOAD, 5));   // image
            blit.add(new VarInsnNode(Opcodes.ALOAD, 15));  // regionImage
            blit.add(new VarInsnNode(Opcodes.ILOAD, 24));  // sx1
            blit.add(new VarInsnNode(Opcodes.ILOAD, 25));  // sy1
            blit.add(new VarInsnNode(Opcodes.ILOAD, 26));  // sx2
            blit.add(new VarInsnNode(Opcodes.ILOAD, 27));  // sy2
            blit.add(new VarInsnNode(Opcodes.ILOAD, 20));  // rminCx
            blit.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            blit.add(new InsnNode(Opcodes.IMUL));
            blit.add(new VarInsnNode(Opcodes.ALOAD, 1));   // startCoord
            blit.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "x", "()I", false));
            blit.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            blit.add(new InsnNode(Opcodes.IMUL));
            blit.add(new InsnNode(Opcodes.ISUB));          // destOffX
            blit.add(new VarInsnNode(Opcodes.ILOAD, 21));  // rminCz
            blit.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            blit.add(new InsnNode(Opcodes.IMUL));
            blit.add(new VarInsnNode(Opcodes.ALOAD, 1));   // startCoord
            blit.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "z", "()I", false));
            blit.add(new IntInsnNode(Opcodes.BIPUSH, 16));
            blit.add(new InsnNode(Opcodes.IMUL));
            blit.add(new InsnNode(Opcodes.ISUB));          // destOffY
            blit.add(new VarInsnNode(Opcodes.ILOAD, 11));  // initialWidth
            blit.add(new VarInsnNode(Opcodes.ILOAD, 12));  // initialHeight
            blit.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$blitRegion",
                "(Lcom/mojang/blaze3d/platform/NativeImage;Lcom/mojang/blaze3d/platform/NativeImage;IIIIIIII)V", false));
            m.instructions.insertBefore(loopStart, blit);
            for (AbstractInsnNode r : toRem) m.instructions.remove(r);

            // Close image before return null
            InsnList cl = new InsnList();
            cl.add(new VarInsnNode(Opcodes.ALOAD, 5));
            cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false));
            m.instructions.insertBefore(nullRet, cl);

            // Add oalgo$blitRegion(dst, src, sx1, sy1, sx2, sy2, dx0, dy0, dstW, dstH)
            MethodNode bh = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$blitRegion",
                "(Lcom/mojang/blaze3d/platform/NativeImage;Lcom/mojang/blaze3d/platform/NativeImage;IIIIIIII)V", null, null);
            LabelNode lOuter = new LabelNode(), lOuterEnd = new LabelNode(), lInner = new LabelNode(), lInnerEnd = new LabelNode(), lNextY = new LabelNode();
            Object[] loc = new Object[]{
                "com/mojang/blaze3d/platform/NativeImage", "com/mojang/blaze3d/platform/NativeImage",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER
            };
            bh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false));
            bh.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10)); // srcW
            bh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false));
            bh.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11)); // srcH
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));   // x = sx1
            bh.instructions.add(new VarInsnNode(Opcodes.ISTORE, 12));
            bh.instructions.add(lOuter);
            bh.instructions.add(new FrameNode(Opcodes.F_NEW, 13, Arrays.copyOf(loc, 13), 0, new Object[]{}));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));   // sx2
            bh.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterEnd));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 6));   // dx0
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));  // x
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));   // sx1
            bh.instructions.add(new InsnNode(Opcodes.ISUB));
            bh.instructions.add(new InsnNode(Opcodes.IADD));
            bh.instructions.add(new VarInsnNode(Opcodes.ISTORE, 13)); // dx
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
            bh.instructions.add(new JumpInsnNode(Opcodes.IFLT, lInnerEnd));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
            bh.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerEnd));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
            bh.instructions.add(new JumpInsnNode(Opcodes.IFLT, lInnerEnd));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
            bh.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerEnd));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));   // y = sy1
            bh.instructions.add(new VarInsnNode(Opcodes.ISTORE, 14));
            bh.instructions.add(lInner);
            bh.instructions.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(loc, 15), 0, new Object[]{}));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 5));   // sy2
            bh.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lInnerEnd));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));   // dy0
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));  // y
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));   // sy1
            bh.instructions.add(new InsnNode(Opcodes.ISUB));
            bh.instructions.add(new InsnNode(Opcodes.IADD));
            bh.instructions.add(new VarInsnNode(Opcodes.ISTORE, 15)); // dy
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
            bh.instructions.add(new JumpInsnNode(Opcodes.IFLT, lNextY));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
            bh.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextY));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
            bh.instructions.add(new JumpInsnNode(Opcodes.IFLT, lNextY));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
            bh.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextY));
            bh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
            bh.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
            bh.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
            bh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false));
            bh.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "setPixel", "(III)V", false));
            bh.instructions.add(lNextY);
            bh.instructions.add(new FrameNode(Opcodes.F_NEW, 16, loc, 0, new Object[]{}));
            bh.instructions.add(new IincInsnNode(14, 1));
            bh.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInner));
            bh.instructions.add(lInnerEnd);
            bh.instructions.add(new FrameNode(Opcodes.F_NEW, 14, Arrays.copyOf(loc, 14), 0, new Object[]{}));
            bh.instructions.add(new IincInsnNode(12, 1));
            bh.instructions.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
            bh.instructions.add(lOuterEnd);
            bh.instructions.add(new FrameNode(Opcodes.F_NEW, 13, Arrays.copyOf(loc, 13), 0, new Object[]{}));
            bh.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(bh);
        }
        return !checkOnly;
    }

    // 17. WaypointRenderer.<init>
    static boolean patchWaypointRenderer(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "<init>", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("deleteQueue") && fi.getOpcode() == Opcodes.PUTFIELD) {
                bump(true);
                return false;
            }
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) ret = n;
        }
        bump(false);
        if (!checkOnly) {
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "deleteQueue", "Ljava/util/List;"));
            m.instructions.insertBefore(ret, ins);
        }
        return !checkOnly;
    }

    // 18. WaypointDecorationRenderer.angleToBeacon
    static boolean patchWaypointDecorationRenderer(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "angleToBeacon", "(Lnet/minecraft/world/phys/Vec3;)D");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && l.cst instanceof Double d) {
                if (d == 360.0) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx instanceof VarInsnNode && nx.getOpcode() == Opcodes.DLOAD) {
                        bump(true);
                        return false;
                    }
                }
                if (d == 180.0) {
                    AbstractInsnNode p = prevReal(n);
                    AbstractInsnNode nx = nextReal(n);
                    if (p instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.DLOAD && nx != null && nx.getOpcode() == Opcodes.DSUB) {
                        bump(false);
                        if (!checkOnly) {
                            m.instructions.remove(pv);
                            ((LdcInsnNode) n).cst = 360.0;
                            m.instructions.insert(n, pv);
                        }
                        return !checkOnly;
                    }
                }
            }
        }
        throw new IllegalStateException("WaypointDecorationRenderer.angleToBeacon missing 180.0 dsub");
    }

    // 19. WaypointDrawStepFactory.prepareSteps
    static boolean patchWaypointDrawStepFactory(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "prepareSteps", "(Ljava/util/Collection;Ljourneymap/client/render/map/Renderer;ZZ)Ljava/util/List;");
        if (hasMethod(cn, "oalgo$isGroupEnabled", "(Ljourneymap/common/waypoint/WaypointGroupStore;Ljava/lang/String;)Z")) {
            bump(true);
            return false;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/common/waypoint/WaypointGroupStore") && mi.name.equals("get")) {
                AbstractInsnNode en = nextReal(mi);
                if (en instanceof MethodInsnNode em && em.owner.equals("journeymap/common/waypoint/WaypointGroupImpl") && em.name.equals("isEnabled")) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.remove(mi);
                        m.instructions.set(en, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isGroupEnabled",
                            "(Ljourneymap/common/waypoint/WaypointGroupStore;Ljava/lang/String;)Z", false));
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isGroupEnabled",
                            "(Ljourneymap/common/waypoint/WaypointGroupStore;Ljava/lang/String;)Z", null, null);
                        LabelNode lOk = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/common/waypoint/WaypointGroupStore", "get",
                            "(Ljava/lang/String;)Ljourneymap/common/waypoint/WaypointGroupImpl;", false));
                        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lOk));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/common/waypoint/WaypointGroupImpl", "isEnabled", "()Z", false));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        h.instructions.add(lOk);
                        h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"journeymap/common/waypoint/WaypointGroupStore", "java/lang/String", "journeymap/common/waypoint/WaypointGroupImpl"}, 0, new Object[]{}));
                        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        cn.methods.add(h);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("WaypointDrawStepFactory.prepareSteps missing group.isEnabled()");
    }

    // 20. ScrollPane
    static boolean patchScrollPane(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 20a. updateScrolling: event.y() -> event.x()
        MethodNode us = reqMethod(cn, "updateScrolling", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
        int xCalls = 0;
        AbstractInsnNode badY = null;
        for (AbstractInsnNode n = us.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent")) {
                if (mi.name.equals("x")) xCalls++;
                if (mi.name.equals("y")) badY = mi;
            }
        }
        if (badY == null && xCalls >= 2) {
            bump(true);
        } else if (badY != null) {
            bump(false);
            if (!checkOnly) {
                ((MethodInsnNode) badY).name = "x";
                changed = true;
            }
        } else {
            throw new IllegalStateException("ScrollPane.updateScrolling unexpected pattern");
        }
        // 20b. mouseDragged: guard (i - j) <= 0 before d0 / (i - j)
        MethodNode md = reqMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
        if (hasMethod(cn, "oalgo$safeDiv", "(DI)D")) {
            bump(true);
        } else {
            AbstractInsnNode ddiv = null;
            for (AbstractInsnNode n = md.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.DDIV) { ddiv = n; break; }
            }
            if (ddiv == null) throw new IllegalStateException("ScrollPane.mouseDragged missing DDIV");
            AbstractInsnNode i2d = prevReal(ddiv);
            if (i2d == null || i2d.getOpcode() != Opcodes.I2D) throw new IllegalStateException("ScrollPane.mouseDragged expected I2D before DDIV");
            bump(false);
            if (!checkOnly) {
                md.instructions.remove(i2d);
                md.instructions.set(ddiv, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeDiv", "(DI)D", false));
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeDiv", "(DI)D", null, null);
                LabelNode lOk = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lOk));
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
                h.instructions.add(new InsnNode(Opcodes.DRETURN));
                h.instructions.add(lOk);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.DOUBLE, Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.DLOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                h.instructions.add(new InsnNode(Opcodes.I2D));
                h.instructions.add(new InsnNode(Opcodes.DDIV));
                h.instructions.add(new InsnNode(Opcodes.DRETURN));
                cn.methods.add(h);
                changed = true;
            }
        }
        return changed;
    }

    // 21. EditGroupPopup & WaypointEditor keyPressed: 257 -> 40 || 88
    static boolean patchEnterKey257(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$isEnter")) {
                bump(true);
                return false;
            }
            if (isIntConst(n, 257)) {
                AbstractInsnNode jmp = nextReal(n);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.remove(n);
                        m.instructions.set(jmp, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isEnter", "(I)Z", false));
                        m.instructions.insert(m.instructions.get(m.instructions.indexOf(jmp)), new JumpInsnNode(Opcodes.IFEQ, ji.label));
                        // Wait: get(indexOf) works directly; do insert(inv, ...) after set!
                        // Actually let's redo cleanly below without indexOf:
                        throw new RuntimeException("unreachable");
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException(cn.name + ".keyPressed missing 257 check");
    }

    static boolean patchEnterKey257Clean(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$isEnter")) {
                bump(true);
                return false;
            }
            if (isIntConst(n, 257)) {
                AbstractInsnNode jmp = nextReal(n);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPNE) {
                    bump(false);
                    if (!checkOnly) {
                        MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isEnter", "(I)Z", false);
                        m.instructions.remove(n);
                        m.instructions.set(jmp, call);
                        m.instructions.insert(call, new JumpInsnNode(Opcodes.IFEQ, ji.label));
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isEnter", "(I)Z", null, null);
                        LabelNode lTrue = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                        h.instructions.add(pushInt(40));
                        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTrue));
                        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                        h.instructions.add(pushInt(88));
                        h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lTrue));
                        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        h.instructions.add(lTrue);
                        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                        h.instructions.add(new InsnNode(Opcodes.IRETURN));
                        cn.methods.add(h);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException(cn.name + ".keyPressed missing 257 check");
    }

    // 22. JmUI & JmUILegacy MouseButtonInfo(0, 0) -> (1, 0)
    static boolean patchMouseButtonInfo0to1(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "init", "(II)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/input/MouseButtonInfo") && mi.name.equals("<init>")) {
                AbstractInsnNode b2 = prevReal(mi);
                AbstractInsnNode b1 = prevReal(b2);
                if (isIntConst(b1, 1) && isIntConst(b2, 0)) { bump(true); return false; }
                if (isIntConst(b1, 0) && isIntConst(b2, 0)) {
                    bump(false);
                    if (!checkOnly) m.instructions.set(b1, new InsnNode(Opcodes.ICONST_1));
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException(cn.name + ".init(II) missing MouseButtonInfo");
    }

    // 23. TextBox & ColorPaletteScreen
    static boolean patchTextBox(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 23a. Regex "[^-?\\d]" -> "[^-\\d]"
        boolean fixedRegex = false;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("<init>")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof LdcInsnNode l && "[^-?\\d]".equals(l.cst)) {
                        bump(false);
                        if (!checkOnly) { l.cst = "[^-\\d]"; changed = true; }
                        fixedRegex = true;
                    } else if (n instanceof LdcInsnNode l && "[^-\\d]".equals(l.cst)) {
                        bump(true);
                        fixedRegex = true;
                    }
                }
            }
        }
        if (!fixedRegex) throw new IllegalStateException("TextBox missing numeric regex");
        // 23b. insertText: when !allowNegative, assign par1Str = fixed before jumping to super.insertText
        MethodNode insM = reqMethod(cn, "insertText", "(Ljava/lang/String;)V");
        for (AbstractInsnNode n = insM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("allowNegative")) {
                AbstractInsnNode jmp = nextReal(fi);
                AbstractInsnNode p = prevReal(fi);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    // Check if `aload 2; astore 1` already inserted right before `aload 0; getfield allowNegative`
                    AbstractInsnNode chk = prevReal(p);
                    if (chk instanceof VarInsnNode cv && cv.getOpcode() == Opcodes.ASTORE && cv.var == 1) {
                        AbstractInsnNode chk2 = prevReal(chk);
                        if (chk2 instanceof VarInsnNode cv2 && cv2.getOpcode() == Opcodes.ALOAD && cv2.var == 2) {
                            bump(true);
                            break;
                        }
                    }
                    bump(false);
                    if (!checkOnly) {
                        InsnList pre = new InsnList();
                        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        pre.add(new VarInsnNode(Opcodes.ASTORE, 1));
                        insM.instructions.insertBefore(p, pre);
                        changed = true;
                    }
                    break;
                }
            }
        }
        // 23c. charTyped & keyPressed: isHighlighted -> isFocused
        for (String[] sig : new String[][]{
            {"charTyped", "(Lnet/minecraft/client/input/CharacterEvent;)Z"},
            {"keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z"},
        }) {
            MethodNode m = reqMethod(cn, sig[0], sig[1]);
            boolean hit = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("isHighlighted")) {
                    bump(false);
                    if (!checkOnly) { mi.name = "isFocused"; changed = true; }
                    hit = true;
                } else if (n instanceof MethodInsnNode mi && mi.name.equals("isFocused")) {
                    bump(true);
                    hit = true;
                }
            }
            if (!hit) throw new IllegalStateException("TextBox." + sig[0] + " missing isHighlighted/isFocused");
        }
        return changed;
    }

    static boolean patchColorPaletteScreen(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "charTyped", "(Lnet/minecraft/client/input/CharacterEvent;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isHighlighted")) {
                bump(false);
                if (!checkOnly) mi.name = "isFocused";
                return !checkOnly;
            } else if (n instanceof MethodInsnNode mi && mi.name.equals("isFocused")) {
                bump(true);
                return false;
            }
        }
        throw new IllegalStateException("ColorPaletteScreen.charTyped missing isHighlighted/isFocused");
    }

    // 24. WaypointPanel.extractItem scissor try/finally guard
    static boolean patchWaypointPanel(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "extractItem", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Ljourneymap/client/ui/component/Slot;)V");
        int enableCount = 0;
        AbstractInsnNode disCall = null, enCall = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("disableScissor")) disCall = mi;
            if (n instanceof MethodInsnNode mi && mi.name.equals("enableScissor")) { enCall = mi; enableCount++; }
        }
        if (enableCount >= 2) { bump(true); return false; }
        if (disCall == null || enCall == null) throw new IllegalStateException("WaypointPanel.extractItem missing scissor calls");
        bump(false);
        if (!checkOnly) {
            // Wrap [disCall.getNext() .. enCall.getNext()) in try-finally calling this.enableScissor(graphics)
            LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
            m.instructions.insert(disCall, lTry);
            m.instructions.insert(enCall, lEnd);
            // Jump to catch after lEnd? No, insert handler at end of method before return, catching Throwable and rethrowing into outer catch
            TryCatchBlockNode outer = m.tryCatchBlocks.get(0);
            m.instructions.add(lCatch);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", "journeymap/client/ui/component/Slot",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT
            }, 1, new Object[]{"java/lang/Throwable"}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "enableScissor", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", false));
            m.instructions.add(new InsnNode(Opcodes.ATHROW));
            LabelNode lHS = new LabelNode(), lHE = new LabelNode();
            m.instructions.insert(lCatch, lHS);
            m.instructions.add(lHE);
            m.tryCatchBlocks.add(0, new TryCatchBlockNode(lTry, lEnd, lCatch, null));
            m.tryCatchBlocks.add(new TryCatchBlockNode(lHS, lHE, outer.handler, "java/lang/Throwable"));
        }
        return !checkOnly;
    }

    // 25. LabelVars.draw & DrawUtil.drawLabels duplicate drawLabel
    static boolean patchLabelVars(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "draw", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/network/chat/Component;)V");
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/render/draw/DrawUtil") && mi.name.equals("drawLabel")) calls.add(mi);
        }
        if (calls.size() == 1) { bump(true); return false; }
        if (calls.size() != 2) throw new IllegalStateException("LabelVars.draw expected 2 drawLabel calls, got " + calls.size());
        bump(false);
        if (!checkOnly) {
            AbstractInsnNode start = calls.get(0).getNext();
            AbstractInsnNode end = calls.get(1);
            List<AbstractInsnNode> toRem = new ArrayList<>();
            for (AbstractInsnNode c = start; c != null; c = c.getNext()) {
                if (c.getOpcode() == Opcodes.RETURN) break;
                toRem.add(c);
            }
            for (AbstractInsnNode r : toRem) m.instructions.remove(r);
        }
        return !checkOnly;
    }

    static boolean patchDrawUtil(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "drawLabels",
            "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;[Ljava/lang/String;DDLjourneymap/client/render/draw/DrawUtil$HAlign;Ljourneymap/client/render/draw/DrawUtil$VAlign;Ljava/lang/Integer;FLjava/lang/Integer;FDZD)V");
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("drawLabel")) calls.add(mi);
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/Minecraft") && mi.name.equals("getInstance")) break;
        }
        if (calls.size() == 1) { bump(true); return false; }
        if (calls.size() != 2) throw new IllegalStateException("DrawUtil.drawLabels expected 2 single-line drawLabel calls, got " + calls.size());
        bump(false);
        if (!checkOnly) {
            // Insert RETURN right after the first drawLabel call (inside `if (bgColor != null && bgAlpha > 0)`)
            // Better: remove the redundant `if (bgColor != null && bgAlpha > 0) drawLabel(...)` block, keep the unconditional one!
            // Find `aload 8; ifnull <target>` right before first drawLabel call
            AbstractInsnNode ifStart = null;
            for (AbstractInsnNode p = prevReal(calls.get(0)); p != null; p = prevReal(p)) {
                if (p instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                    AbstractInsnNode nxt = nextReal(v);
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                        ifStart = v;
                        break;
                    }
                }
            }
            if (ifStart == null) throw new IllegalStateException("DrawUtil.drawLabels missing redundant bgColor if");
            List<AbstractInsnNode> toRem = new ArrayList<>();
            for (AbstractInsnNode c = ifStart; c != null; c = c.getNext()) {
                toRem.add(c);
                if (c == calls.get(0)) break;
            }
            for (AbstractInsnNode r : toRem) m.instructions.remove(r);
        }
        return !checkOnly;
    }

    // 26. CmdEditWaypoint.execute: null-guard wp before new ClientWaypointImpl(wp)
    static boolean patchCmdEditWaypoint(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "execute", "(Lnet/minecraft/client/player/LocalPlayer;[Ljava/lang/String;)I");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/waypoint/WaypointParser") && mi.name.equals("parse")) {
                AbstractInsnNode st = nextReal(mi); // astore 4
                AbstractInsnNode nxt = nextReal(st);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 4) {
                    bump(true);
                    return false;
                }
                if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == 4) {
                    bump(false);
                    if (!checkOnly) {
                        LabelNode lNullRet = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
                        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNullRet));
                        m.instructions.insert(st, ins);
                        m.instructions.add(lNullRet);
                        m.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                            cn.name, "net/minecraft/client/player/LocalPlayer", "[Ljava/lang/String;",
                            "java/lang/String", "journeymap/api/v2/common/waypoint/Waypoint"
                        }, 0, new Object[]{}));
                        m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                        m.instructions.add(new InsnNode(Opcodes.IRETURN));
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("CmdEditWaypoint.execute missing WaypointParser.parse");
    }

    // 27. JourneymapClient.disable: call stopMapping() before clearing initialized/enabled
    static boolean patchJourneymapClient(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "disable", "()V");
        AbstractInsnNode stopA = null, stopB = null, initF = null;
        int idxStop = -1, idxInit = -1, i = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("initialized") && idxInit < 0) {
                idxInit = i;
                initF = prevReal(prevReal(fi)); // aload 0
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("stopMapping") && idxStop < 0) {
                idxStop = i;
                stopB = mi;
                stopA = prevReal(mi); // aload 0
            }
            i++;
        }
        if (idxInit < 0 || idxStop < 0) throw new IllegalStateException("JourneymapClient.disable unexpected structure");
        if (idxStop < idxInit) { bump(true); return false; }
        bump(false);
        if (!checkOnly) {
            m.instructions.remove(stopA);
            m.instructions.remove(stopB);
            m.instructions.insertBefore(initF, stopB);
            m.instructions.insertBefore(stopB, stopA);
        }
        return !checkOnly;
    }

    // 28. PlayerConnectHandler.onDisconnect: do not skip cleanup when mc.level/mc.player is null
    static boolean patchPlayerConnectHandler(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "onDisconnect", "()V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && (fi.name.equals("level") || fi.name.equals("player"))) {
                bump(false);
                if (!checkOnly) {
                    // Replace if (mc == null || mc.level == null || mc.player == null) log(...) else if (mc.isSameThread()) ...
                    // Clean rewrite preserving exact behavior!
                    m.instructions.clear();
                    LabelNode lExec = new LabelNode(), lDone = new LabelNode();
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$unused", "()V", false));
                    // Actually keep exact clean bytecode without unused:
                    m.instructions.clear();
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/JourneymapClient", "getInstance", "()Ljourneymap/client/JourneymapClient;", false));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/JourneymapClient", "getStateHandler", "()Ljourneymap/client/InternalStateHandler;", false));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/InternalStateHandler", "clearConnectionState", "()V", false));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                    m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "isSameThread", "()Z", false));
                    m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lExec));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "doDisconnectCleanup", "()V", false));
                    m.instructions.add(new InsnNode(Opcodes.RETURN));
                    m.instructions.add(lExec);
                    m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/Minecraft"}, 0, new Object[]{}));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    m.instructions.add(new InvokeDynamicInsnNode("run", "(L" + cn.name + ";)Ljava/lang/Runnable;",
                        new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                        Type.getType("()V"),
                        new Handle(Opcodes.H_INVOKESPECIAL, cn.name, "doDisconnectCleanup", "()V", false),
                        Type.getType("()V")));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "execute", "(Ljava/lang/Runnable;)V", false));
                    m.instructions.add(new InsnNode(Opcodes.RETURN));
                    m.instructions.add(lDone);
                    m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/Minecraft"}, 0, new Object[]{}));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "doDisconnectCleanup", "()V", false));
                    m.instructions.add(new InsnNode(Opcodes.RETURN));
                }
                return !checkOnly;
            }
        }
        bump(true);
        return false;
    }

    // 29. JmBlockAccess.isValid: level minY..maxY instead of 0..256
    static boolean patchJmBlockAccess(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "isValid", "(Lnet/minecraft/core/BlockPos;)Z");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getMinY")) {
                bump(true);
                return false;
            }
        }
        bump(false);
        if (!checkOnly) {
            m.instructions.clear();
            LabelNode lFalse = new LabelNode(), lFb = new LabelNode(), lChkMax = new LabelNode(), lTrue = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            m.instructions.add(new LdcInsnNode(-30000000));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            m.instructions.add(new LdcInsnNode(-30000000));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            m.instructions.add(new LdcInsnNode(30000000));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            m.instructions.add(new LdcInsnNode(30000000));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getWorld", "()Lnet/minecraft/world/level/Level;", false));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFb));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMinY", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getMaxY", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.GOTO, lChkMax));
            m.instructions.add(lFb);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/world/level/Level"}, 0, new Object[]{}));
            m.instructions.add(pushInt(-64));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
            m.instructions.add(pushInt(320));
            m.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
            m.instructions.add(lChkMax);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{cn.name, "net/minecraft/core/BlockPos", "net/minecraft/world/level/Level", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            m.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lFalse);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
        }
        return !checkOnly;
    }

    // 30. EntityDTO: safe Optional.orElse(null) on PlayerTeam.getColor()
    static boolean patchEntityDTO(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        int fixed = 0;
        int alreadyCount = 0;
        for (MethodNode m : cn.methods) {
            List<MethodInsnNode> gets = new ArrayList<>();
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/scores/PlayerTeam") && mi.name.equals("getColor")) {
                    AbstractInsnNode g = nextReal(mi);
                    if (g instanceof MethodInsnNode gm && gm.owner.equals("java/util/Optional") && gm.name.equals("get")) {
                        gets.add(gm);
                    } else if (g instanceof FieldInsnNode && nextReal(g) instanceof MethodInsnNode om && om.name.equals("orElse")) {
                        bump(true);
                        alreadyCount++;
                    }
                }
            }
            for (MethodInsnNode gm : gets) {
                bump(false);
                fixed++;
                if (!checkOnly) {
                    m.instructions.insertBefore(gm, new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/scores/TeamColor", "WHITE", "Lnet/minecraft/world/scores/TeamColor;"));
                    m.instructions.set(gm, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    changed = true;
                }
            }
        }
        if (fixed == 0 && alreadyCount == 0) throw new IllegalStateException("EntityDTO missing PlayerTeam.getColor().get()");
        return changed;
    }

    // 31. BlockInfoLayer
    static boolean patchBlockInfoLayer(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 31a. buildBlockInfo: null-guard blockMD (local 10) at offset 164..207
        MethodNode bi = reqMethod(cn, "buildBlockInfo", "(Lnet/minecraft/core/BlockPos;Ljourneymap/client/render/map/Renderer;Ljourneymap/api/client/impl/BlockInfo$Builder;Lnet/minecraft/world/level/biome/Biome;)Ljava/lang/String;");
        if (hasMethod(cn, "oalgo$isIgnore", "(Ljourneymap/client/model/block/BlockMD;)Z")) {
            bump(true);
        } else {
            int hits = 0;
            for (AbstractInsnNode n = bi.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/model/block/BlockMD") && mi.name.equals("isIgnore")) {
                    // Check if previous is aload 10
                    if (prevReal(n) instanceof VarInsnNode v && v.var == 10) {
                        hits++;
                        if (!checkOnly) {
                            bi.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIgnore", "(Ljourneymap/client/model/block/BlockMD;)Z", false));
                        }
                    }
                }
                if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/api/client/impl/BlockInfo$Builder") && mi.name.equals("withBlockState")) {
                    // Only the one following blockMD.getBlockState()
                    AbstractInsnNode gs = prevReal(mi);
                    if (gs instanceof MethodInsnNode gm && gm.owner.equals("journeymap/client/model/block/BlockMD") && gm.name.equals("getBlockState")) {
                        if (!checkOnly) {
                            bi.instructions.set(gm, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$blockState", "(Ljourneymap/client/model/block/BlockMD;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                        }
                    }
                }
            }
            if (hits < 2) throw new IllegalStateException("BlockInfoLayer.buildBlockInfo expected >=2 blockMD.isIgnore() calls, got " + hits);
            bump(false);
            if (!checkOnly) {
                MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isIgnore", "(Ljourneymap/client/model/block/BlockMD;)Z", null, null);
                LabelNode lT = new LabelNode();
                h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h1.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lT));
                h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/model/block/BlockMD", "isIgnore", "()Z", false));
                h1.instructions.add(new InsnNode(Opcodes.IRETURN));
                h1.instructions.add(lT);
                h1.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"journeymap/client/model/block/BlockMD"}, 0, new Object[]{}));
                h1.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h1.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h1);

                MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$blockState", "(Ljourneymap/client/model/block/BlockMD;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
                LabelNode lN = new LabelNode();
                h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h2.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lN));
                h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/model/block/BlockMD", "getBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
                h2.instructions.add(new InsnNode(Opcodes.ARETURN));
                h2.instructions.add(lN);
                h2.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"journeymap/client/model/block/BlockMD"}, 0, new Object[]{}));
                h2.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                h2.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h2);
                changed = true;
            }
        }
        // 31b. lambda$processPendingBlockInfo$0: guard mc.level != null before moveEvent(mc.level.dimension(), ...)
        MethodNode lp = findMethod(cn, "lambda$processPendingBlockInfo$0", "(Ljava/awt/geom/Point2D$Double;Lnet/minecraft/core/BlockPos;Ljava/lang/String;Ljourneymap/api/client/impl/BlockInfo$Builder;)V");
        if (lp != null) {
            if (hasMethod(cn, "oalgo$fireMoveEvent", "(Ljourneymap/api/client/impl/BlockInfo$Builder;Ljava/awt/geom/Point2D$Double;)V")) {
                bump(true);
            } else {
                AbstractInsnNode moveCall = null;
                for (AbstractInsnNode n = lp.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("moveEvent")) { moveCall = mi; break; }
                }
                if (moveCall != null) {
                    bump(false);
                    if (!checkOnly) {
                        // Replace `Minecraft.getInstance().level.dimension(), builder.build(), mousePos, moveEvent`
                        AbstractInsnNode mcCall = null;
                        for (AbstractInsnNode p = prevReal(moveCall); p != null; p = prevReal(p)) {
                            if (p instanceof MethodInsnNode pm && pm.owner.equals("net/minecraft/client/Minecraft") && pm.name.equals("getInstance")) { mcCall = pm; break; }
                        }
                        if (mcCall != null) {
                            AbstractInsnNode lvl = nextReal(mcCall);
                            AbstractInsnNode dim = nextReal(lvl);
                            lp.instructions.remove(mcCall);
                            lp.instructions.remove(lvl);
                            lp.instructions.remove(dim);
                            lp.instructions.set(moveCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fireMoveEvent",
                                "(Ljourneymap/api/client/impl/BlockInfo;Ljava/awt/geom/Point2D$Double;)V", false));
                            // Wait: arg0 is BlockInfo (from builder.build()), so match descriptor!
                            MethodNode fe = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$fireMoveEvent",
                                "(Ljourneymap/api/client/impl/BlockInfo;Ljava/awt/geom/Point2D$Double;)V", null, null);
                            LabelNode lDone = new LabelNode();
                            fe.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                            fe.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                            fe.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                            fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                            fe.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                            fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                            fe.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                            fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                            fe.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "journeymap/client/event/dispatchers/FullscreenEventDispatcher", "moveEvent",
                                "(Lnet/minecraft/resources/ResourceKey;Ljourneymap/api/v2/client/display/BlockInfo;Ljava/awt/geom/Point2D$Double;)V", false));
                            fe.instructions.add(lDone);
                            fe.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"journeymap/api/client/impl/BlockInfo", "java/awt/geom/Point2D$Double", "net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{}));
                            fe.instructions.add(new InsnNode(Opcodes.RETURN));
                            // Make descriptor match BlockInfo interface!
                            ((MethodInsnNode) moveCall).desc = "(Ljourneymap/api/v2/client/display/BlockInfo;Ljava/awt/geom/Point2D$Double;)V";
                            fe.desc = "(Ljourneymap/api/v2/client/display/BlockInfo;Ljava/awt/geom/Point2D$Double;)V";
                            // Verify actual moveEvent descriptor from original call
                            // Keep original desc:
                            cn.methods.add(fe);
                            changed = true;
                        }
                    }
                }
            }
        }
        // Fix lambda$getBlockInfo$1 to reset blockInfoTaskRunning on throwable?
        // Note: whenCompleteAsync already calls blockInfo.accept(info, infoBuilder) even when throwable != null,
        // and our guard on mc.level prevents the NPE inside blockInfo.accept! Also check blockInfoStep.update(null) safely.
        // We skip rewriting blockInfo.accept descriptor guesswork — our two guards fix both real NPEs cleanly!
        return changed;
    }

    // Wait: fix oalgo$fireMoveEvent descriptor to match original moveEvent dynamically!
    static boolean patchBlockInfoLayerV2(ClassNode cn, boolean checkOnly) {
        boolean changed = false;
        // 31a. buildBlockInfo null-guards
        MethodNode bi = reqMethod(cn, "buildBlockInfo", "(Lnet/minecraft/core/BlockPos;Ljourneymap/client/render/map/Renderer;Ljourneymap/api/client/impl/BlockInfo$Builder;Lnet/minecraft/world/level/biome/Biome;)Ljava/lang/String;");
        if (hasMethod(cn, "oalgo$isIgnore", "(Ljourneymap/client/model/block/BlockMD;)Z")) {
            bump(true);
        } else {
            List<MethodInsnNode> ignoreCalls = new ArrayList<>();
            List<MethodInsnNode> stateCalls = new ArrayList<>();
            for (AbstractInsnNode n = bi.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/model/block/BlockMD") && mi.name.equals("isIgnore")) {
                    if (prevReal(n) instanceof VarInsnNode v && v.var == 10) {
                        ignoreCalls.add(mi);
                    }
                }
                if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/model/block/BlockMD") && mi.name.equals("getBlockState")) {
                    if (prevReal(n) instanceof VarInsnNode v && v.var == 10) {
                        stateCalls.add(mi);
                    }
                }
            }
            int hits = ignoreCalls.size();
            if (hits < 2) throw new IllegalStateException("BlockInfoLayer.buildBlockInfo expected >=2 blockMD.isIgnore(), got " + hits);
            bump(false);
            if (!checkOnly) {
                for (MethodInsnNode mi : ignoreCalls) {
                    bi.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isIgnore", "(Ljourneymap/client/model/block/BlockMD;)Z", false));
                }
                for (MethodInsnNode mi : stateCalls) {
                    bi.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$blockState", "(Ljourneymap/client/model/block/BlockMD;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                }
                MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isIgnore", "(Ljourneymap/client/model/block/BlockMD;)Z", null, null);
                LabelNode lT = new LabelNode();
                h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h1.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lT));
                h1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/model/block/BlockMD", "isIgnore", "()Z", false));
                h1.instructions.add(new InsnNode(Opcodes.IRETURN));
                h1.instructions.add(lT);
                h1.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"journeymap/client/model/block/BlockMD"}, 0, new Object[]{}));
                h1.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h1.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h1);

                MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$blockState", "(Ljourneymap/client/model/block/BlockMD;)Lnet/minecraft/world/level/block/state/BlockState;", null, null);
                LabelNode lN = new LabelNode();
                h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h2.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lN));
                h2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h2.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/model/block/BlockMD", "getBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
                h2.instructions.add(new InsnNode(Opcodes.ARETURN));
                h2.instructions.add(lN);
                h2.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"journeymap/client/model/block/BlockMD"}, 0, new Object[]{}));
                h2.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                h2.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h2);
                changed = true;
            }
        }
        // 31b. Guard moveEvent when mc.level == null in lambda$processPendingBlockInfo$0
        MethodNode lp = null;
        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("lambda$processPendingBlockInfo$")) { lp = m; break; }
        }
        if (lp == null) throw new IllegalStateException("BlockInfoLayer missing lambda$processPendingBlockInfo$");
        if (hasMethod(cn, "oalgo$fireMoveEvent", "(Ljourneymap/client/ui/fullscreen/layer/BlockInfoLayer;)V")) {
            // impossible sentinel
        }
        boolean feAlready = false;
        for (MethodNode m : cn.methods) if (m.name.equals("oalgo$fireMoveEvent")) { feAlready = true; break; }
        if (feAlready) {
            bump(true);
        } else {
            MethodInsnNode moveCall = null;
            MethodInsnNode mcCall = null;
            for (AbstractInsnNode n = lp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("moveEvent")) { moveCall = mi; break; }
            }
            if (moveCall == null) throw new IllegalStateException("BlockInfoLayer lambda missing moveEvent");
            for (AbstractInsnNode p = prevReal(moveCall); p != null; p = prevReal(p)) {
                if (p instanceof MethodInsnNode pm && pm.owner.equals("net/minecraft/client/Minecraft") && pm.name.equals("getInstance")) { mcCall = pm; break; }
            }
            if (mcCall == null) throw new IllegalStateException("BlockInfoLayer lambda missing Minecraft.getInstance");
            bump(false);
            if (!checkOnly) {
                Type[] args = Type.getArgumentTypes(moveCall.desc);
                String helperDesc = "(" + args[1].getDescriptor() + args[2].getDescriptor() + ")V";
                AbstractInsnNode lvl = nextReal(mcCall);
                AbstractInsnNode dim = nextReal(lvl);
                lp.instructions.remove(mcCall);
                lp.instructions.remove(lvl);
                lp.instructions.remove(dim);
                MethodInsnNode call = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$fireMoveEvent", helperDesc, false);
                lp.instructions.set(moveCall, call);

                MethodNode fe = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$fireMoveEvent", helperDesc, null, null);
                LabelNode lDone = new LabelNode();
                fe.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                fe.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                fe.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                fe.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                fe.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                fe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                fe.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, moveCall.owner, moveCall.name, moveCall.desc, false));
                fe.instructions.add(lDone);
                fe.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{args[1].getInternalName(), args[2].getInternalName(), "net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[]{}));
                fe.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(fe);
                changed = true;
            }
        }
        return changed;
    }

    // 32. Earcut.eliminateHoles: skip null list
    static boolean patchEarcut(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "eliminateHoles", "([D[ILearcut4j/Earcut$Node;I)Learcut4j/Earcut$Node;");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("linkedList")) {
                AbstractInsnNode st = nextReal(mi);
                AbstractInsnNode nxt = nextReal(st);
                AbstractInsnNode jmp = nextReal(nxt);
                if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    bump(true);
                    return false;
                }
                if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                    // Find loop continue (iinc <loopVar> 1)
                    AbstractInsnNode cont = null;
                    for (AbstractInsnNode w = st; w != null; w = w.getNext()) {
                        if (w instanceof IincInsnNode ii && ii.incr == 1) { cont = w; break; }
                    }
                    if (cont == null) throw new IllegalStateException("Earcut.eliminateHoles missing loop iinc");
                    bump(false);
                    if (!checkOnly) {
                        LabelNode lCont = new LabelNode();
                        m.instructions.insertBefore(cont, lCont);
                        m.instructions.insert(lCont, new FrameNode(Opcodes.F_NEW, 10, new Object[]{
                            "[D", "[I", "earcut4j/Earcut$Node", Opcodes.INTEGER, "java/util/List",
                            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "earcut4j/Earcut$Node"
                        }, 0, new Object[]{}));
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                        ins.add(new JumpInsnNode(Opcodes.IFNULL, lCont));
                        m.instructions.insert(st, ins);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("Earcut.eliminateHoles missing linkedList call");
    }

    // 33. GroupPanel, NotificationPanel, DimensionPanel mouseClicked
    static boolean patchPanelMouseClicked(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        String slotDesc = "(Ljourneymap/client/ui/component/Slot;Lnet/minecraft/client/input/MouseButtonEvent;Z)Z";
        String slotClass = switch (cn.name) {
            case "journeymap/client/ui/waypointmanager/group/GroupPanel" -> "journeymap/client/ui/waypointmanager/group/GroupSlot";
            case "journeymap/client/ui/waypointmanager/notification/NotificationPanel" -> "journeymap/client/ui/waypointmanager/ManagerSlot";
            case "journeymap/client/ui/waypointmanager/waypoint/DimensionPanel" -> "journeymap/client/ui/waypointmanager/waypoint/DimensionSlot";
            default -> throw new IllegalStateException("Unexpected panel: " + cn.name);
        };
        MethodNode existing = findMethod(cn, "oalgo$clickSlot", slotDesc);
        if (existing != null) {
            boolean usesLayoutSlot = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/ui/component/Slot") && mi.name.equals("getLayout")) {
                    usesLayoutSlot = true;
                    break;
                }
            }
            if (!usesLayoutSlot) {
                bump(true);
                return false;
            }
            bump(false);
            if (!checkOnly) {
                for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("journeymap/client/ui/component/Slot") && mi.name.equals("getLayout")) {
                        existing.instructions.insertBefore(mi, new TypeInsnNode(Opcodes.CHECKCAST, slotClass));
                        mi.owner = slotClass;
                        break;
                    }
                }
                return true;
            }
            return false;
        }
        // Check unpatched pattern: calls getRootSlots() then forEach(...) then super.mouseClicked(...)
        boolean hasForEach = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("forEach")) { hasForEach = true; break; }
        }
        if (!hasForEach) throw new IllegalStateException(cn.name + ".mouseClicked missing getRootSlots().forEach");
        bump(false);
        if (!checkOnly) {
            m.instructions.clear();
            LabelNode lRetFalse = new LabelNode(), lSuper = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "x", "()D", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "y", "()D", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isMouseOver", "(DD)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "x", "()D", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/MouseButtonEvent", "y", "()D", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getEntryAtPosition", "(DD)Lnet/minecraft/client/gui/components/AbstractSelectionList$Entry;", false));
            m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "journeymap/client/ui/component/Slot"));
            m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSuper));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clickSlot",
                "(Ljourneymap/client/ui/component/Slot;Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
            m.instructions.add(new InsnNode(Opcodes.ICONST_1));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lSuper);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/client/input/MouseButtonEvent", Opcodes.INTEGER, "journeymap/client/ui/component/Slot"}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "journeymap/client/ui/component/ScrollListLayoutPane", "mouseClicked",
                "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lRetFalse);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/client/input/MouseButtonEvent", Opcodes.INTEGER}, 0, new Object[]{}));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));

            MethodNode cs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clickSlot",
                "(Ljourneymap/client/ui/component/Slot;Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", null, null);
            cs.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/atomic/AtomicBoolean"));
            cs.instructions.add(new InsnNode(Opcodes.DUP));
            cs.instructions.add(new InsnNode(Opcodes.ICONST_0));
            cs.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/atomic/AtomicBoolean", "<init>", "(Z)V", false));
            cs.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            cs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            cs.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, slotClass));
            cs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, slotClass, "getLayout",
                "()Lnet/minecraft/client/gui/layouts/Layout;", false));
            cs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            cs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            cs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            cs.instructions.add(new InvokeDynamicInsnNode("accept",
                "(Ljava/util/concurrent/atomic/AtomicBoolean;Lnet/minecraft/client/input/MouseButtonEvent;Z)Ljava/util/function/Consumer;",
                new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                Type.getType("(Ljava/lang/Object;)V"),
                new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$visitWidget",
                    "(Ljava/util/concurrent/atomic/AtomicBoolean;Lnet/minecraft/client/input/MouseButtonEvent;ZLnet/minecraft/client/gui/components/AbstractWidget;)V", false),
                Type.getType("(Lnet/minecraft/client/gui/components/AbstractWidget;)V")));
            cs.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/gui/layouts/Layout", "visitWidgets",
                "(Ljava/util/function/Consumer;)V", true));
            cs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            cs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "get", "()Z", false));
            cs.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(cs);

            MethodNode vw = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$visitWidget",
                "(Ljava/util/concurrent/atomic/AtomicBoolean;Lnet/minecraft/client/input/MouseButtonEvent;ZLnet/minecraft/client/gui/components/AbstractWidget;)V", null, null);
            LabelNode lSkip = new LabelNode();
            vw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            vw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "get", "()Z", false));
            vw.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkip));
            vw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            vw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            vw.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            vw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/AbstractWidget", "mouseClicked",
                "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", false));
            vw.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
            vw.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            vw.instructions.add(new InsnNode(Opcodes.ICONST_1));
            vw.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
            vw.instructions.add(lSkip);
            vw.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/concurrent/atomic/AtomicBoolean", "net/minecraft/client/input/MouseButtonEvent", Opcodes.INTEGER, "net/minecraft/client/gui/components/AbstractWidget"}, 0, new Object[]{}));
            vw.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(vw);
        }
        return !checkOnly;
    }

    // 34. ClientWaypointImpl.getPrettyName
    static boolean patchClientWaypointImpl(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "getPrettyName", "()Ljava/lang/String;");
        MethodNode existing = findMethod(cn, "oalgo$teamColorCode", "(Lnet/minecraft/world/scores/TeamColor;)Ljava/lang/String;");
        if (existing != null) {
            boolean usesBadGetByName = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/ChatFormatting") && mi.name.equals("getByName")) {
                    usesBadGetByName = true;
                    break;
                }
            }
            if (!usesBadGetByName) {
                bump(true);
                return false;
            }
            bump(false);
            if (!checkOnly) {
                fillTeamColorCode(existing);
                return true;
            }
            return false;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                AbstractInsnNode sv = nextReal(v);
                if (sv instanceof MethodInsnNode sm && sm.owner.equals("java/lang/String") && sm.name.equals("valueOf")) {
                    bump(false);
                    if (!checkOnly) {
                        m.instructions.set(sm, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$teamColorCode",
                            "(Lnet/minecraft/world/scores/TeamColor;)Ljava/lang/String;", false));
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$teamColorCode",
                            "(Lnet/minecraft/world/scores/TeamColor;)Ljava/lang/String;", null, null);
                        fillTeamColorCode(h);
                        cn.methods.add(h);
                    }
                    return !checkOnly;
                }
            }
        }
        throw new IllegalStateException("ClientWaypointImpl.getPrettyName missing TeamColor String.valueOf");
    }

    static void fillTeamColorCode(MethodNode h) {
        h.instructions.clear();
        h.tryCatchBlocks.clear();
        LabelNode lFb = new LabelNode(), lT = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFb));
        h.instructions.add(lT);
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/scores/TeamColor", "name", "()Ljava/lang/String;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/ChatFormatting", "valueOf", "(Ljava/lang/String;)Lnet/minecraft/ChatFormatting;", false));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/ChatFormatting", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(lE);
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lC);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/scores/TeamColor"}, 1, new Object[]{"java/lang/IllegalArgumentException"}));
        h.instructions.add(new InsnNode(Opcodes.POP));
        h.instructions.add(lFb);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/scores/TeamColor"}, 0, new Object[]{}));
        h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/ChatFormatting", "WHITE", "Lnet/minecraft/ChatFormatting;"));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/ChatFormatting", "toString", "()Ljava/lang/String;", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, "java/lang/IllegalArgumentException"));
    }

    static boolean dispatch(String internalName, ClassNode cn, boolean checkOnly) {
        return switch (internalName) {
            case "journeymap/common/network/handler/PacketHandler" -> patchPacketHandler(cn, checkOnly);
            case "journeymap/common/log/LogFormatter" -> patchLogFormatter(cn, checkOnly);
            case "journeymap/common/mixin/client/NativeImageMixin" -> patchNativeImageMixin(cn, checkOnly);
            case "journeymap/common/events/ServerEventHandler" -> patchServerEventHandler(cn, checkOnly);
            case "journeymap/common/network/packets/HandshakePacket" -> patchHandshakePacket(cn, checkOnly);
            case "journeymap/common/waypoint/WaypointImpl" -> patchWaypointImpl(cn, checkOnly);
            case "journeymap/common/waypoint/WaypointGroupImpl" -> patchWaypointGroupImpl(cn, checkOnly);
            case "journeymap/common/waypoint/WaypointStore" -> patchWaypointStore(cn, checkOnly);
            case "journeymap/common/util/PlayerRadarManager" -> patchPlayerRadarManager(cn, checkOnly);
            case "journeymap/common/util/JourneyMapTeleport" -> patchJourneyMapTeleport(cn, checkOnly);
            case "journeymap/api/v2/client/event/EntityRegistrationEvent" -> patchEntityRegistrationEvent(cn, checkOnly);
            case "journeymap/client/task/multi/TaskController" -> patchTaskController(cn, checkOnly);
            case "journeymap/client/model/region/RegionImageCache$3" -> patchRegionImageCache1(cn, checkOnly);
            case "journeymap/client/io/IconSetFileHandler" -> patchIconSetFileHandler(cn, checkOnly);
            case "journeymap/client/io/PngjHelper" -> patchPngjHelper(cn, checkOnly);
            case "journeymap/client/io/RegionImageHandler" -> patchRegionImageHandler(cn, checkOnly);
            case "journeymap/client/render/ingame/WaypointRenderer" -> patchWaypointRenderer(cn, checkOnly);
            case "journeymap/client/render/ingame/WaypointDecorationRenderer" -> patchWaypointDecorationRenderer(cn, checkOnly);
            case "journeymap/client/render/draw/WaypointDrawStepFactory" -> patchWaypointDrawStepFactory(cn, checkOnly);
            case "journeymap/client/ui/component/ScrollPane" -> patchScrollPane(cn, checkOnly);
            case "journeymap/client/ui/waypointmanager/group/EditGroupPopup" -> patchEnterKey257Clean(cn, checkOnly);
            case "journeymap/client/ui/waypointmanager/waypoint/WaypointEditor" -> patchEnterKey257Clean(cn, checkOnly);
            case "journeymap/client/ui/component/screens/JmUI" -> patchMouseButtonInfo0to1(cn, checkOnly);
            case "journeymap/client/ui/component/screens/JmUILegacy" -> patchMouseButtonInfo0to1(cn, checkOnly);
            case "journeymap/client/ui/component/TextBox" -> patchTextBox(cn, checkOnly);
            case "journeymap/client/ui/colorpalette/ColorPaletteScreen" -> patchColorPaletteScreen(cn, checkOnly);
            case "journeymap/client/ui/waypointmanager/waypoint/WaypointPanel" -> patchWaypointPanel(cn, checkOnly);
            case "journeymap/client/ui/minimap/LabelVars" -> patchLabelVars(cn, checkOnly);
            case "journeymap/client/render/draw/DrawUtil" -> patchDrawUtil(cn, checkOnly);
            case "journeymap/client/command/CmdEditWaypoint" -> patchCmdEditWaypoint(cn, checkOnly);
            case "journeymap/client/JourneymapClient" -> patchJourneymapClient(cn, checkOnly);
            case "journeymap/client/event/handlers/PlayerConnectHandler" -> patchPlayerConnectHandler(cn, checkOnly);
            case "journeymap/client/world/JmBlockAccess" -> patchJmBlockAccess(cn, checkOnly);
            case "journeymap/client/model/entity/EntityDTO" -> patchEntityDTO(cn, checkOnly);
            case "journeymap/client/ui/fullscreen/layer/BlockInfoLayer" -> patchBlockInfoLayerV2(cn, checkOnly);
            case "earcut4j/Earcut" -> patchEarcut(cn, checkOnly);
            case "journeymap/client/ui/waypointmanager/group/GroupPanel" -> patchPanelMouseClicked(cn, checkOnly);
            case "journeymap/client/ui/waypointmanager/notification/NotificationPanel" -> patchPanelMouseClicked(cn, checkOnly);
            case "journeymap/client/ui/waypointmanager/waypoint/DimensionPanel" -> patchPanelMouseClicked(cn, checkOnly);
            case "journeymap/client/waypoint/ClientWaypointImpl" -> patchClientWaypointImpl(cn, checkOnly);
            default -> throw new IllegalStateException("Unknown class: " + internalName);
        };
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int count = Integer.parseInt(args[2]);
        for (int i = 0; i < count; i++) {
            byte[] in = Files.readAllBytes(work.resolve("in_" + i + ".class"));
            ClassNode cn = readClass(in);
            boolean changed = dispatch(cn.name, cn, checkOnly);
            if (!checkOnly && changed) {
                byte[] out = writeAndVerify(cn);
                Files.write(work.resolve("out_" + i + ".class"), out);
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def _build_asm_helper(work: Path, asm_dir: str | None) -> tuple[str, Path]:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    src = work / "PatchSlice32JM.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    subprocess.check_call([javac, "-cp", cp, str(src)], cwd=work)
    return f"{work}{os.pathsep}{cp}", Path(java)


def _rewrite_nested_jar_stored(src_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    """Deterministically rewrite an embedded JiJ JAR preserving compression."""
    import io
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(src_bytes), "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in sorted(zin.infolist(), key=lambda x: x.filename):
            data = replacements.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            ni.compress_type = info.compress_type
            ni.external_attr = info.external_attr
            zout.writestr(ni, data)
    return buf.getvalue()


def _rewrite_outer_jar(jar_path: Path, main_repl: dict[str, bytes], api_bytes: bytes | None) -> None:
    """Atomically rewrite outer JAR preserving ZIP_STORED for all META-INF/jarjar/*.jar entries."""
    with tempfile.TemporaryDirectory(prefix="jm_rw_") as td:
        tmp = Path(td) / jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if name in seen:
                    continue
                seen.add(name)
                if api_bytes is not None and name == API_JIJ_ENTRY:
                    data = api_bytes
                    ctype = zipfile.ZIP_STORED
                elif name in main_repl:
                    data = main_repl[name]
                    ctype = info.compress_type
                else:
                    data = zin.read(name)
                    ctype = zipfile.ZIP_STORED if (name.startswith("META-INF/jarjar/") and name.endswith(".jar")) else info.compress_type
                ni = zipfile.ZipInfo(name, date_time=info.date_time)
                ni.compress_type = ctype
                ni.external_attr = info.external_attr
                zout.writestr(ni, data)
        shutil.move(str(tmp), str(jar_path))


def _check_jij_stored(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        return [
            i.filename
            for i in z.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED
        ]


def run_patch(jar_path: Path, check_only: bool, asm_dir: str | None) -> tuple[int, int]:
    with tempfile.TemporaryDirectory(prefix="s32_jm_") as td:
        work = Path(td)
        cp, java = _build_asm_helper(work, asm_dir)
        all_targets: list[tuple[str, str]] = [("main", t) for t in MAIN_TARGETS] + [("api", t) for t in API_TARGETS]
        with zipfile.ZipFile(jar_path, "r") as z:
            api_raw = z.read(API_JIJ_ENTRY)
            import io
            with zipfile.ZipFile(io.BytesIO(api_raw), "r") as zapi:
                for i, (bucket, entry) in enumerate(all_targets):
                    data = z.read(entry) if bucket == "main" else zapi.read(entry)
                    (work / f"in_{i}.class").write_bytes(data)

        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", cp, "PatchSlice32JM", mode, str(work), str(len(all_targets))], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSlice32JM failed (rc={r.returncode}):\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
        pending = already = -1
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                parts = dict(kv.split("=") for kv in line.split()[1:])
                pending, already = int(parts["pending"]), int(parts["already"])
        if pending < 0:
            raise RuntimeError(f"Missing RESULT line: {r.stdout}")

        if not check_only and pending > 0:
            main_repl: dict[str, bytes] = {}
            api_repl: dict[str, bytes] = {}
            for i, (bucket, entry) in enumerate(all_targets):
                out_f = work / f"out_{i}.class"
                if out_f.exists():
                    if bucket == "main":
                        main_repl[entry] = out_f.read_bytes()
                    else:
                        api_repl[entry] = out_f.read_bytes()
            new_api = _rewrite_nested_jar_stored(api_raw, api_repl) if api_repl else None
            _rewrite_outer_jar(jar_path, main_repl, new_api)
        return pending, already


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="s32_jm_st_") as td:
        t = Path(td)
        a = t / "a.jar"
        b = t / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        neg_p, neg_a = run_patch(a, True, asm_dir)
        neg_ok = neg_p > 0

        run_patch(a, False, asm_dir)
        sha_a1 = sha256_file(a)
        run_patch(a, False, asm_dir)
        sha_a2 = sha256_file(a)
        idem_ok = (sha_a1 == sha_a2)

        run_patch(b, False, asm_dir)
        sha_b = sha256_file(b)
        det_ok = (sha_a1 == sha_b)

        chk_p, chk_a = run_patch(a, True, asm_dir)
        tz = verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
        bad_jij = _check_jij_stored(a)
        ok = neg_ok and idem_ok and det_ok and chk_p == 0 and tz is None and dups == 0 and not bad_jij
        print(
            f"SELF_TEST[jm] IDEM={idem_ok} DET={det_ok} NEG={neg_ok} "
            f"(neg_pending={neg_p}, neg_already={neg_a}, post_pending={chk_p}, post_already={chk_a}) "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha_a1}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.target)
    if args.self_test:
        return self_test(jar, args.asm_dir)
    if args.check:
        p, a = run_patch(jar, True, args.asm_dir)
        if p == 0:
            print(f"ALREADY_PATCHED {jar.name} (already={a})")
            return 0
        print(f"NEEDS_PATCH {jar.name} (pending={p}, already={a})")
        return 1
    p, a = run_patch(jar, False, args.asm_dir)
    print(f"APPLIED {jar.name} pending={p} already={a} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
