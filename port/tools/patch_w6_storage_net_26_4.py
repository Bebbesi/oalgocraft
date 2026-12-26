#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave-6 patcher for Storage, Logistics & Compute suites (MC 26.4).

Target JARs (6 of 7 audited suites; RefinedStorage-Suite-26.4.jar verified clean):
  1. AE2-Suite-26.4.jar (10 classes):
     - com/tom/stockbridge/ae/AbstractAEStockBridgeBlockEntity.tick():
       Replace Math.abs(worldPosition.hashCode()) % 20 with
       (worldPosition.hashCode() & 0x7FFFFFFF) % 20 so Integer.MIN_VALUE hash
       does not permanently disable periodic server ticks.
     - appeng/crafting/pattern/EncodedPatternItem.<clinit>():
       Wrap static WeakHashMap SIMPLE_CACHE in Collections.synchronizedMap(...)
       to prevent cross-thread CME/infinite-loop corruption between client GUI /
       tooltip reads and the integrated server thread.
     - gripe/_90/megacells/misc/CompressionService.<clinit>():
       Wrap static WeakHashMap cachedChains in Collections.synchronizedMap(...)
       to prevent cross-thread CME/corruption between client syncToClient and
       server lookups in integrated singleplayer.
     - 7 C2S packets (SetGlobalScalingLimitC2SPacket, GlobalToggleProviderModesC2SPacket,
       PickFromWirelessC2SPacket, OpenCannonInterfacePacket, OpenMaterialsScreenPacket,
       ReturnToCannonInterfacePacket, ReturnToTerminalPacket):
       Guard ServerLevel.getBlockEntity(pos) / getBlockState(pos) with
       ServerLevel.isLoaded(pos) via a private static helper to prevent remote
       chunk-load DoS from client-supplied BlockPos values (all callers already
       handle null via instanceof or explicit null check).
  2. CC-Suite-26.4.jar (1 class, 3 bugs in Advanced Peripherals):
     - de/srendi/advancedperipherals/common/util/fakeplayer/FakePlayerProviderTurtle:
       - lambda$unload$0: call AttributeInstance.removeModifier(AttributeModifier)
         instead of addOrUpdateTransientModifier so previous tool modifiers do not
         stay permanently stuck on turtle fake players.
       - withPlayer: wrap action.apply(player) in try/finally calling unload(...)
         so items loaded into the fake player are restored even if an action throws.
       - registeredPlayers: change private static WeakHashMap field to Map wrapped
         in Collections.synchronizedMap(new WeakHashMap<>()).
  3. Super Factory Manager (SFM)-MC26.4-4.34.0.jar (1 class):
     - ca/teamdman/sfm/common/label/LabelPositionHolder:
       Change private static WeakHashMap CACHE field to Map wrapped in
       Collections.synchronizedMap(new WeakHashMap<>()) to prevent cross-thread
       CME/corruption between client screens/tooltips/JEI and server logic.
  4. StorageNetwork-Suite-26.4.jar (1 class):
     - com/lothrazar/library/packet/PacketRotateBlock:
       Guard BlockUtil.rotateBlockValidState(level, pos, side) with
       level.isLoaded(pos) via a private static helper to prevent remote chunk-load
       DoS and avoid damaging items or reading unloaded blocks.
  5. Storage-Addons-Suite-26.4.jar (1 class):
     - com/jaquadro/minecraft/storagedrawers/block/FaceSlotBlock.<clinit>():
       Wrap static WeakHashMap lastLeftActionTick in Collections.synchronizedMap(...)
       to prevent cross-thread CME between client prediction and server clicks.
  6. Sophisticated-Suite-26.4.jar (1 class):
     - net/p3pp3rf1y/sophisticatedbackpacks/network/BlockToolSwapPayload:
       Rename lambda$handlePayload$1 untouched to oalgo$lambdaHandlePayload1Impl
       and wrap with a level.isLoaded(payload.pos) guard before getBlockState /
       onBlockInteract to prevent remote chunk-load DoS.

OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (zero
COMPUTE_FRAMES), explicit F_NEW frames, CheckClassAdapter, and BasicVerifier.
Preserves ZIP_STORED on nested *.jar entries and strips signatures only when
rewriting a modified JAR.

Usage:
  py port/tools/patch_w6_storage_net_26_4.py --check <jar_or_mods_dir>...
  py port/tools/patch_w6_storage_net_26_4.py --apply <jar_or_mods_dir>...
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGETS: dict[str, tuple[str, ...]] = {
    "AE2-Suite-26.4.jar": (
        "com/tom/stockbridge/ae/AbstractAEStockBridgeBlockEntity.class",
        "appeng/crafting/pattern/EncodedPatternItem.class",
        "gripe/_90/megacells/misc/CompressionService.class",
        "com/extendedae_plus/network/SetGlobalScalingLimitC2SPacket.class",
        "com/extendedae_plus/network/GlobalToggleProviderModesC2SPacket.class",
        "com/extendedae_plus/network/PickFromWirelessC2SPacket.class",
        "com/schematicenergistics/network/payloads/OpenCannonInterfacePacket.class",
        "com/schematicenergistics/network/payloads/OpenMaterialsScreenPacket.class",
        "com/schematicenergistics/network/payloads/ReturnToCannonInterfacePacket.class",
        "com/schematicenergistics/network/payloads/ReturnToTerminalPacket.class",
    ),
    "CC-Suite-26.4.jar": (
        "de/srendi/advancedperipherals/common/util/fakeplayer/FakePlayerProviderTurtle.class",
    ),
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar": (
        "ca/teamdman/sfm/common/label/LabelPositionHolder.class",
    ),
    "StorageNetwork-Suite-26.4.jar": (
        "com/lothrazar/library/packet/PacketRotateBlock.class",
    ),
    "Storage-Addons-Suite-26.4.jar": (
        "com/jaquadro/minecraft/storagedrawers/block/FaceSlotBlock.class",
    ),
    "Sophisticated-Suite-26.4.jar": (
        "net/p3pp3rf1y/sophisticatedbackpacks/network/BlockToolSwapPayload.class",
    ),
}

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchW6StorageNet {
    static final String MARKER = "oalgo$w6StorageNet264";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String COLLECTIONS = "java/util/Collections";
    static final String MAP = "java/util/Map";
    static final String WEAK_MAP = "java/util/WeakHashMap";

    static void fail(String msg) {
        throw new IllegalStateException("PRECOND_FAIL: " + msg);
    }

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (MARKER.equals(mn.name) && "()V".equals(mn.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 0;
        m.maxLocals = 0;
        cn.methods.add(m);
    }

    static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        fail("Missing method " + cn.name + "#" + name + desc);
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getPrevious();
        while (c != null && (c instanceof LabelNode || c instanceof LineNumberNode || c instanceof FrameNode)) {
            c = c.getPrevious();
        }
        return c;
    }

    static byte[] verifyAndWrite(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), ClassReader.EXPAND_FRAMES);

        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : v.methods) {
            try {
                analyzer.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    // 1) Replace Math.abs(worldPosition.hashCode()) with (worldPosition.hashCode() & 0x7FFFFFFF)
    static byte[] patchStockBridgeAbsHash(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("java/lang/Math")
                    && mi.name.equals("abs")
                    && mi.desc.equals("(I)I")) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode pm
                        && pm.owner.equals(BLOCK_POS)
                        && pm.name.equals("hashCode")
                        && pm.desc.equals("()I")) {
                    InsnList rep = new InsnList();
                    rep.add(new LdcInsnNode(Integer.valueOf(0x7FFFFFFF)));
                    rep.add(new InsnNode(Opcodes.IAND));
                    mn.instructions.insertBefore(n, rep);
                    mn.instructions.remove(n);
                    count++;
                    break;
                }
            }
        }
        if (count != 1) fail(cn.name + ": expected 1 Math.abs(BlockPos.hashCode()) in tick(), got " + count);
        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 2) Wrap `new WeakHashMap<>()` assigned to a static `Map` field with Collections.synchronizedMap(...)
    static byte[] patchSyncStaticMapField(ClassNode cn, String fieldName) {
        FieldNode target = null;
        for (FieldNode f : cn.fields) {
            if (f.name.equals(fieldName) && f.desc.equals("L" + MAP + ";") && (f.access & Opcodes.ACC_STATIC) != 0) {
                target = f;
                break;
            }
        }
        if (target == null) fail(cn.name + ": missing static Map field " + fieldName);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        int wrapped = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(cn.name)
                    && fi.name.equals(fieldName)
                    && fi.desc.equals("L" + MAP + ";")) {
                clinit.instructions.insertBefore(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, COLLECTIONS, "synchronizedMap",
                        "(L" + MAP + ";)L" + MAP + ";", false));
                wrapped++;
            }
        }
        if (wrapped != 1) fail(cn.name + ": expected 1 PUTSTATIC " + fieldName + ", got " + wrapped);
        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 3) Convert a private static WeakHashMap field to Map wrapped in Collections.synchronizedMap(...)
    static void convertWeakHashMapFieldToSyncMap(ClassNode cn, String fieldName, Set<String> allowedMethods) {
        FieldNode target = null;
        for (FieldNode f : cn.fields) {
            if (f.name.equals(fieldName) && f.desc.equals("L" + WEAK_MAP + ";")
                    && (f.access & Opcodes.ACC_STATIC) != 0 && (f.access & Opcodes.ACC_PRIVATE) != 0) {
                target = f;
                break;
            }
        }
        if (target == null) fail(cn.name + ": missing private static WeakHashMap field " + fieldName);
        target.desc = "L" + MAP + ";";
        if (target.signature != null && target.signature.startsWith("L" + WEAK_MAP + "<")) {
            target.signature = "L" + MAP + target.signature.substring(("L" + WEAK_MAP).length());
        }

        int putCount = 0;
        int callCount = 0;
        for (MethodNode mn : cn.methods) {
            boolean lastWasField = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
                    n = next;
                    continue;
                }
                if (n instanceof FieldInsnNode fi && fi.owner.equals(cn.name) && fi.name.equals(fieldName)
                        && fi.desc.equals("L" + WEAK_MAP + ";")) {
                    fi.desc = "L" + MAP + ";";
                    if (fi.getOpcode() == Opcodes.PUTSTATIC && mn.name.equals("<clinit>")) {
                        mn.instructions.insertBefore(fi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, COLLECTIONS, "synchronizedMap",
                                "(L" + MAP + ";)L" + MAP + ";", false));
                        putCount++;
                    }
                    lastWasField = (fi.getOpcode() == Opcodes.GETSTATIC);
                } else if (n instanceof MethodInsnNode mi && mi.owner.equals(WEAK_MAP)
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                    if (!allowedMethods.contains(mi.name)) {
                        fail(cn.name + "#" + mn.name + ": unexpected WeakHashMap method " + mi.name + mi.desc);
                    }
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.owner = MAP;
                    mi.itf = true;
                    callCount++;
                    lastWasField = false;
                } else {
                    lastWasField = false;
                }
                n = next;
            }
        }
        if (putCount != 1) fail(cn.name + ": expected 1 PUTSTATIC " + fieldName + ", got " + putCount);
        if (callCount < 1) fail(cn.name + ": expected >=1 Map calls on " + fieldName + ", got " + callCount);
    }

    // 4) Add private static BlockEntity oalgo$getBlockEntityIfLoaded(ServerLevel, BlockPos) and redirect calls in lambda$handle$0
    static byte[] patchC2sGetBlockEntityIfLoaded(ClassNode cn) {
        String helperName = "oalgo$getBlockEntityIfLoaded";
        String helperDesc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";";
        MethodNode target = findMethod(cn, "lambda$handle$0", null);
        int replaced = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(SERVER_LEVEL)
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                replaced++;
            }
        }
        if (replaced != 1) fail(cn.name + ": expected 1 ServerLevel.getBlockEntity in lambda$handle$0, got " + replaced);

        MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null);
        LabelNode loaded = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(loaded);
        h.instructions.add(fNew(new Object[]{SERVER_LEVEL, BLOCK_POS}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBlockEntity",
                "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 5) Same for PickFromWirelessC2SPacket.getBlockState (caller checks `state == null || state.isAir()`)
    static byte[] patchC2sGetBlockStateIfLoaded(ClassNode cn) {
        String helperName = "oalgo$getBlockStateIfLoaded";
        String helperDesc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";";
        MethodNode target = findMethod(cn, "lambda$handle$0", null);
        int replaced = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(SERVER_LEVEL)
                    && mi.name.equals("getBlockState")
                    && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";")) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                replaced++;
            }
        }
        if (replaced != 1) fail(cn.name + ": expected 1 ServerLevel.getBlockState in lambda$handle$0, got " + replaced);

        MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null);
        LabelNode loaded = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(loaded);
        h.instructions.add(fNew(new Object[]{SERVER_LEVEL, BLOCK_POS}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBlockState",
                "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 6) CC-Suite AdvancedPeripherals FakePlayerProviderTurtle:
    //    a) lambda$unload$0: addOrUpdateTransientModifier -> removeModifier
    //    b) withPlayer: wrap action.apply(player) in try/finally unload(player, turtle)
    //    c) registeredPlayers: WeakHashMap -> Collections.synchronizedMap(new WeakHashMap<>())
    static byte[] patchFakePlayerProviderTurtle(ClassNode cn) {
        // a) Fix unload attribute modifier leak
        MethodNode unloadLambda = findMethod(cn, "lambda$unload$0",
                "(Lde/srendi/advancedperipherals/common/util/fakeplayer/APFakePlayer;"
                        + "Lnet/minecraft/core/Holder;"
                        + "Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V");
        int fixedMod = 0;
        for (AbstractInsnNode n = unloadLambda.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/entity/ai/attributes/AttributeInstance")
                    && mi.name.equals("addOrUpdateTransientModifier")
                    && mi.desc.equals("(Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V")) {
                mi.name = "removeModifier";
                fixedMod++;
            }
        }
        if (fixedMod != 1) fail(cn.name + ": expected 1 addOrUpdateTransientModifier in lambda$unload$0, got " + fixedMod);

        // b) Wrap withPlayer in try/finally
        String wpDesc = "(Ldan200/computercraft/api/turtle/ITurtleAccess;Ljava/util/function/Function;)Ljava/lang/Object;";
        MethodNode wp = findMethod(cn, "withPlayer", wpDesc);
        String turtle = "dan200/computercraft/api/turtle/ITurtleAccess";
        String fn = "java/util/function/Function";
        String apPlayer = "de/srendi/advancedperipherals/common/util/fakeplayer/APFakePlayer";
        String profile = "com/mojang/authlib/GameProfile";

        InsnList insns = new InsnList();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, turtle, "getOwningPlayer", "()L" + profile + ";", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getPlayer",
                "(L" + turtle + ";L" + profile + ";)L" + apPlayer + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "load",
                "(L" + apPlayer + ";L" + turtle + ";)V", false));

        insns.add(tryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, fn, "apply",
                "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(tryEnd);

        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "unload",
                "(L" + apPlayer + ";L" + turtle + ";)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new InsnNode(Opcodes.ARETURN));

        insns.add(catchHandler);
        insns.add(fNew(new Object[]{turtle, fn, apPlayer}, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "unload",
                "(L" + apPlayer + ";L" + turtle + ";)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new InsnNode(Opcodes.ATHROW));

        wp.instructions = insns;
        wp.tryCatchBlocks = new ArrayList<>();
        wp.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, null));
        wp.localVariables = null;

        // c) Synchronize registeredPlayers WeakHashMap
        convertWeakHashMapFieldToSyncMap(cn, "registeredPlayers", Set.of("computeIfAbsent"));

        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 7) SFM LabelPositionHolder: synchronize CACHE WeakHashMap
    static byte[] patchSfmLabelPositionHolder(ClassNode cn) {
        convertWeakHashMapFieldToSyncMap(cn, "CACHE", Set.of("computeIfAbsent", "get", "put", "remove"));
        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 8) StorageNetwork PacketRotateBlock: guard BlockUtil.rotateBlockValidState with level.isLoaded(pos)
    static byte[] patchPacketRotateBlock(ClassNode cn) {
        String helperName = "oalgo$rotateIfLoaded";
        String helperDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)Z";
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("com/lothrazar/library/util/BlockUtil")
                    && mi.name.equals("rotateBlockValidState")
                    && mi.desc.equals(helperDesc)) {
                mi.owner = cn.name;
                mi.name = helperName;
                replaced++;
            }
        }
        if (replaced != 1) fail(cn.name + ": expected 1 BlockUtil.rotateBlockValidState, got " + replaced);

        MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                helperName, helperDesc, null, null);
        LabelNode loaded = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(loaded);
        h.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, DIRECTION}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "com/lothrazar/library/util/BlockUtil", "rotateBlockValidState", helperDesc, false));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        addMarker(cn);
        return verifyAndWrite(cn);
    }

    // 9) Sophisticated BlockToolSwapPayload: rename lambda$handlePayload$1 untouched + thin isLoaded guard wrapper
    static byte[] patchBlockToolSwapPayload(ClassNode cn) {
        String atomic = "java/util/concurrent/atomic/AtomicBoolean";
        String player = "net/minecraft/world/entity/player/Player";
        String upgrade = "net/p3pp3rf1y/sophisticatedbackpacks/api/IBlockToolSwapUpgrade";
        String origDesc = "(L" + atomic + ";L" + atomic + ";L" + player + ";L" + cn.name + ";L" + upgrade + ";)V";
        MethodNode orig = findMethod(cn, "lambda$handlePayload$1", origDesc);
        String implName = "oalgo$lambdaHandlePayload1Impl";
        orig.name = implName;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "lambda$handlePayload$1", origDesc, null, null);
        LabelNode loaded = new LabelNode();
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, player, "level", "()L" + LEVEL + ";", false));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        wrap.instructions.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        wrap.instructions.add(new InsnNode(Opcodes.RETURN));
        wrap.instructions.add(loaded);
        wrap.instructions.add(fNew(new Object[]{atomic, atomic, player, cn.name, upgrade}, new Object[]{}));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, origDesc, false));
        wrap.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(wrap);

        addMarker(cn);
        return verifyAndWrite(cn);
    }

    static byte[] patchOne(String entry, byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        return switch (entry) {
            case "com/tom/stockbridge/ae/AbstractAEStockBridgeBlockEntity.class" -> patchStockBridgeAbsHash(cn);
            case "appeng/crafting/pattern/EncodedPatternItem.class" -> patchSyncStaticMapField(cn, "SIMPLE_CACHE");
            case "gripe/_90/megacells/misc/CompressionService.class" -> patchSyncStaticMapField(cn, "cachedChains");
            case "com/extendedae_plus/network/SetGlobalScalingLimitC2SPacket.class",
                 "com/extendedae_plus/network/GlobalToggleProviderModesC2SPacket.class",
                 "com/schematicenergistics/network/payloads/OpenCannonInterfacePacket.class",
                 "com/schematicenergistics/network/payloads/OpenMaterialsScreenPacket.class",
                 "com/schematicenergistics/network/payloads/ReturnToCannonInterfacePacket.class",
                 "com/schematicenergistics/network/payloads/ReturnToTerminalPacket.class" -> patchC2sGetBlockEntityIfLoaded(cn);
            case "com/extendedae_plus/network/PickFromWirelessC2SPacket.class" -> patchC2sGetBlockStateIfLoaded(cn);
            case "de/srendi/advancedperipherals/common/util/fakeplayer/FakePlayerProviderTurtle.class" -> patchFakePlayerProviderTurtle(cn);
            case "ca/teamdman/sfm/common/label/LabelPositionHolder.class" -> patchSfmLabelPositionHolder(cn);
            case "com/lothrazar/library/packet/PacketRotateBlock.class" -> patchPacketRotateBlock(cn);
            case "com/jaquadro/minecraft/storagedrawers/block/FaceSlotBlock.class" -> patchSyncStaticMapField(cn, "lastLeftActionTick");
            case "net/p3pp3rf1y/sophisticatedbackpacks/network/BlockToolSwapPayload.class" -> patchBlockToolSwapPayload(cn);
            default -> throw new IllegalArgumentException("Unknown entry: " + entry);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        int pending = 0;
        for (int i = 3; i < args.length; i++) {
            String entry = args[i];
            Path inFile = inDir.resolve(entry.replace('/', '_'));
            byte[] src = Files.readAllBytes(inFile);
            byte[] patched = patchOne(entry, src);
            if (patched != null) {
                pending++;
                if (mode.equals("apply")) {
                    Files.write(outDir.resolve(entry.replace('/', '_')), patched);
                }
                System.out.println((mode.equals("apply") ? "PATCHED " : "PENDING ") + entry + " (" + src.length + " -> " + patched.length + " B)");
            } else {
                System.out.println("OK " + entry);
            }
        }
        if (mode.equals("check") && pending > 0) {
            System.exit(1);
        }
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> tuple[Path, str]:
    src = work / "PatchW6StorageNet.java"
    cls = work / "classes"
    cls.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    r = subprocess.run([javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(cls), str(src)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return cls, java


def _resolve_targets(paths: list[Path]) -> list[tuple[Path, tuple[str, ...]]]:
    found: list[tuple[Path, tuple[str, ...]]] = []
    seen: set[Path] = set()
    for p in paths:
        rp = p.resolve()
        if rp.is_dir():
            for jar_name, entries in TARGETS.items():
                cand = rp / jar_name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append((cand, entries))
        elif rp.is_file():
            if rp.name in TARGETS and rp not in seen:
                seen.add(rp)
                found.append((rp, TARGETS[rp.name]))
            elif rp not in seen:
                # Ignore non-matching jar names when scanning a directory, error if explicitly named
                raise ValueError(f"Unsupported jar name: {rp.name}")
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return found


def _process_jar(jar_path: Path, entries: tuple[str, ...], mode: str, cls: Path, asm_cp: str, java: str, work: Path) -> bool:
    jar_work = work / jar_path.name.replace(" ", "_").replace("(", "_").replace(")", "_")
    in_dir = jar_work / "in"
    out_dir = jar_work / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        for e in entries:
            if e not in zf.namelist():
                raise FileNotFoundError(f"Missing {e} in {jar_path.name}")
            (in_dir / e.replace("/", "_")).write_bytes(zf.read(e))

    cp = f"{cls}{os.pathsep}{asm_cp}"
    cmd = [java, "-cp", cp, "PatchW6StorageNet", mode, str(in_dir), str(out_dir), *entries]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.stdout.strip():
        for line in r.stdout.strip().splitlines():
            print(f"[{jar_path.name}] {line}")
    if mode == "check":
        if r.returncode == 0:
            return False
        if r.returncode == 1:
            return True
        raise RuntimeError(f"Check failed on {jar_path.name} (rc={r.returncode}):\n{r.stderr}")

    if r.returncode != 0:
        raise RuntimeError(f"Apply failed on {jar_path.name} (rc={r.returncode}):\n{r.stderr}")

    replacements: dict[str, bytes] = {}
    for e in entries:
        out_file = out_dir / e.replace("/", "_")
        if out_file.is_file():
            replacements[e] = out_file.read_bytes()

    if not replacements:
        return False

    # Strip signatures if present before atomic rewrite
    with zipfile.ZipFile(jar_path, "r") as zf:
        has_sigs = any(is_signature_entry(n) for n in zf.namelist())
    if has_sigs:
        tmp_path = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        os.replace(tmp_path, jar_path)
    else:
        rewrite_jar_atomic(jar_path, replacements)

    verify_zip_integrity(jar_path)
    print(f"[{jar_path.name}] SHA256={sha256_file(jar_path)} ({len(replacements)} class(es) rewritten)")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if any pending")
    group.add_argument("--apply", action="store_true", help="Apply patches atomically")
    parser.add_argument("--jar", action="append", default=[], help="Target jar or mods directory (repeatable)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9.x jars")
    parser.add_argument("paths", nargs="*", help="Target jars or mods directories")
    args = parser.parse_args()

    raw_paths = [Path(x) for x in (*args.jar, *args.paths)]
    if not raw_paths:
        parser.error("Provide at least one jar or directory path (positional or --jar).")

    targets = _resolve_targets(raw_paths)
    if not targets:
        print("No matching target JARs found.")
        return 0

    mode = "check" if args.check else "apply"
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="patch_w6_storage_net_") as td:
        work = Path(td)
        cls, java = _compile_helper(work, asm_cp)
        any_pending = False
        for jar_path, entries in targets:
            changed = _process_jar(jar_path, entries, mode, cls, asm_cp, java, work)
            if changed:
                any_pending = True

    if mode == "check":
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
