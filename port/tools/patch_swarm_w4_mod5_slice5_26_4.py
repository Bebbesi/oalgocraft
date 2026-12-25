#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 05 (MC 26.4 / NeoForge 26.4):
  1. ImmersiveEngineering-Suite-26.4.jar
     - ChunkLoaderLogic.{getChunks, lambda$getChunks$0}:
       IntStream.range -> IntStream.rangeClosed (fixes Resonanz Observer dropping
       all +X/+Z border chunks and loading 0 chunks when radius < 16).
     - blusunrize/.../MultiblockBEHelperDummy.load &
       com/immersiveconvergence/.../MultiblockBEHelperDummy.load:
       Optional.orElseThrow() -> Optional.orElse(BlockPos.ZERO) (prevents
       NoSuchElementException on missing/corrupt dummy NBT during chunk load).
     - com/immersiveconvergence/api/network/MessageTileSync.lambda$handle$0:
       Guard getBlockEntity(msg.pos()) with Level.isLoaded(msg.pos()) (prevents
       arbitrary chunk force-loading via C2S sync packets).
  2. Powah-26.4.0-alpha.jar
     - ReactorBlockEntity.processRedstone:
       Skip redstoneTemp=120 / stack.shrink(1) / changed=true when redstone
       ticker is still empty (prevents destroying non-redstone items in slot 3
       and spamming sync(3) every tick while the GUI is open).
  3. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar
     - TileFluxStorage.writeToDisplayStack:
       Copy the incoming ItemStack before mutating components (display getters
       pass shared global FluxGuiStack singletons).
     - ServerFluxNetwork.onDelete:
       Drain mToAdd and disconnect each pending device before nulling mDevices
       (prevents devices staying attached to a deleted network with null mDevices).
     - TileFluxDevice.setRemoved:
       Guard level != null and check instanceof ServerLevel, and release
       forced-loading chunk tickets even when FLAG_FIRST_TICKED (128) is unset
       (prevents permanent chunk ticket leaks).
     - TileFluxDevice.applyImplicitComponents:
       Null-check this.level before calling isClientSide().
     - Messages.lambda$onDeviceBuffer$0:
       Guard getBlockEntity(pos) with Level.isLoaded(pos) (prevents C2S chunk
       force-loading).
     - ClientMessages.{msg, lambda$onDeviceBuffer$0}:
       Wrap ByteBuf release in try/finally catch-all to prevent direct Netty
       ByteBuf leaks on exception.

Pure OW2 ASM 9.x: ClassReader.EXPAND_FRAMES, explicit F_NEW StackMapTable frames,
ClassWriter.COMPUTE_MAXS, CheckClassAdapter + BasicVerifier.
Preserves ZIP entry order/compression (keeps nested JiJ jars ZIP_STORED), strips JAR
signatures only when modified, and writes deterministically via atomic replacement.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
HELPER_CLASS_NAME = "PatchSwarmW4Mod5Slice5"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSwarmW4Mod5Slice5 {
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String FRIENDLY_BYTE_BUF = "net/minecraft/network/FriendlyByteBuf";
    static final String DATA_COMPONENT_GETTER = "net/minecraft/core/component/DataComponentGetter";
    static final String TICKET_CONTROLLER = "net/neoforged/neoforge/common/world/chunk/TicketController";
    static final String SUPPLIER = "java/util/function/Supplier";
    static final String BLOCKABLE_EVENT_LOOP = "net/minecraft/util/thread/BlockableEventLoop";
    static final String LINKED_LIST = "java/util/LinkedList";
    static final String OPTIONAL = "java/util/Optional";
    static final String INT_STREAM = "java/util/stream/IntStream";
    static final String OBJECT = "java/lang/Object";
    static final String THROWABLE = "java/lang/Throwable";
    static final String LONG = "java/lang/Long";

    // IE targets
    static final String IE_CHUNK_LOADER = "blusunrize/immersiveengineering/common/blocks/multiblocks/logic/ChunkLoaderLogic";
    static final String IE_DUMMY = "blusunrize/immersiveengineering/common/blocks/multiblocks/blockimpl/MultiblockBEHelperDummy";
    static final String IC_DUMMY = "com/immersiveconvergence/api/multiblock/blockimpl/MultiblockBEHelperDummy";
    static final String IC_MSG_TILE_SYNC = "com/immersiveconvergence/api/network/MessageTileSync";

    // Powah targets
    static final String POWAH_REACTOR = "owmii/powah/block/reactor/ReactorBlockEntity";
    static final String POWAH_TICKER = "owmii/powah/util/Ticker";

    // FluxNetworks targets
    static final String FLUX_STORAGE = "sonar/fluxnetworks/common/device/TileFluxStorage";
    static final String FLUX_SERVER_NET = "sonar/fluxnetworks/common/connection/ServerFluxNetwork";
    static final String FLUX_DEVICE = "sonar/fluxnetworks/common/device/TileFluxDevice";
    static final String FLUX_NETWORK = "sonar/fluxnetworks/common/connection/FluxNetwork";
    static final String FLUX_TRANSFER_HANDLER = "sonar/fluxnetworks/common/connection/TransferHandler";
    static final String FLUX_CHUNK_LOADING = "sonar/fluxnetworks/common/level/FluxChunkLoading";
    static final String FLUX_CONFIG_COMP = "sonar/fluxnetworks/common/data/FluxDeviceConfigComponent";
    static final String FLUX_MESSAGES = "sonar/fluxnetworks/register/Messages";
    static final String FLUX_CLIENT_MESSAGES = "sonar/fluxnetworks/register/ClientMessages";

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static void verify(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, cn.name);
        return out;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) {
            n = n.getPrevious();
        }
        return n;
    }

    static FrameNode frame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static boolean isIntInsn(AbstractInsnNode n, int val) {
        if (n == null) return false;
        if (n.getOpcode() >= Opcodes.ICONST_M1 && n.getOpcode() <= Opcodes.ICONST_5) {
            return (n.getOpcode() - Opcodes.ICONST_0) == val;
        }
        if (n instanceof IntInsnNode iin) {
            return iin.operand == val;
        }
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer i) {
            return i == val;
        }
        return false;
    }

    // 1a. IE ChunkLoaderLogic: IntStream.range -> IntStream.rangeClosed
    static byte[] patchIeChunkLoader(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        String[] targets = {"getChunks", "lambda$getChunks$0"};
        String[] descs = {
            "(L" + BLOCK_POS + ";)Ljava/util/stream/Stream;",
            "(IILjava/lang/Integer;)Ljava/util/stream/Stream;"
        };
        int patched = 0;
        int already = 0;
        for (int t = 0; t < targets.length; t++) {
            MethodNode mn = requireMethod(cn, targets[t], descs[t]);
            int hitRange = 0;
            int hitClosed = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(INT_STREAM)
                        && mi.desc.equals("(II)L" + INT_STREAM + ";")
                        && mi.itf) {
                    if (mi.name.equals("range")) {
                        mi.name = "rangeClosed";
                        hitRange++;
                    } else if (mi.name.equals("rangeClosed")) {
                        hitClosed++;
                    }
                }
            }
            if (hitRange == 1 && hitClosed == 0) {
                patched++;
            } else if (hitRange == 0 && hitClosed == 1) {
                already++;
            } else {
                throw new IllegalStateException("Unexpected IntStream.range pattern in "
                        + cn.name + "." + targets[t] + " range=" + hitRange + " closed=" + hitClosed);
            }
        }
        if (patched > 0) {
            changed[0] = true;
            return writeClass(cn);
        }
        if (already != 2) {
            throw new IllegalStateException("Partial patch state in " + cn.name);
        }
        return in;
    }

    // 1b & 1c. MultiblockBEHelperDummy.load: Optional.orElseThrow() -> Optional.orElse(BlockPos.ZERO)
    static byte[] patchDummyLoad(byte[] in, String expectedName, boolean[] changed) {
        ClassNode cn = readClass(in);
        if (!cn.name.equals(expectedName)) {
            throw new IllegalStateException("Expected " + expectedName + ", got " + cn.name);
        }
        MethodNode mn = requireMethod(cn, "load",
                "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/HolderLookup$Provider;)V");
        MethodInsnNode throwCall = null;
        int alreadyCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(OPTIONAL)) {
                if (mi.name.equals("orElseThrow") && mi.desc.equals("()L" + OBJECT + ";")) {
                    if (throwCall != null) {
                        throw new IllegalStateException("Multiple orElseThrow() in " + cn.name + ".load");
                    }
                    throwCall = mi;
                } else if (mi.name.equals("orElse") && mi.desc.equals("(L" + OBJECT + ";)L" + OBJECT + ";")) {
                    AbstractInsnNode prev = prevReal(n.getPrevious());
                    if (prev instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && fi.owner.equals(BLOCK_POS)
                            && fi.name.equals("ZERO")
                            && fi.desc.equals("L" + BLOCK_POS + ";")) {
                        alreadyCount++;
                    }
                }
            }
        }
        if (throwCall == null) {
            if (alreadyCount == 1) {
                return in;
            }
            throw new IllegalStateException("Missing expected orElseThrow()/orElse(ZERO) in " + cn.name + ".load");
        }
        InsnList ins = new InsnList();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCK_POS, "ZERO", "L" + BLOCK_POS + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "orElse", "(L" + OBJECT + ";)L" + OBJECT + ";", false));
        mn.instructions.insertBefore(throwCall, ins);
        mn.instructions.remove(throwCall);
        changed[0] = true;
        return writeClass(cn);
    }

    // 1d. MessageTileSync.lambda$handle$0: guard getBlockEntity with isLoaded(msg.pos())
    static byte[] patchMessageTileSync(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        MethodNode mn = requireMethod(cn, "lambda$handle$0",
                "(L" + SERVER_PLAYER + ";L" + IC_MSG_TILE_SYNC + ";)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.name.equals("isLoaded")
                    && mi.desc.equals("(L" + BLOCK_POS + ";)Z")) {
                return in;
            }
        }
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                AbstractInsnNode prev = prevReal(n.getPrevious());
                if (prev instanceof MethodInsnNode mi
                        && mi.owner.equals(SERVER_PLAYER)
                        && mi.name.equals("level")
                        && mi.desc.equals("()L" + SERVER_LEVEL + ";")) {
                    anchor = n;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing ServerPlayer.level()/astore 2 anchor in MessageTileSync.lambda$handle$0");
        }
        LabelNode loaded = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IC_MSG_TILE_SYNC, "pos", "()L" + BLOCK_POS + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(loaded);
        guard.add(frame(new Object[]{SERVER_PLAYER, IC_MSG_TILE_SYNC, SERVER_LEVEL}, new Object[]{}));
        mn.instructions.insert(anchor, guard);
        changed[0] = true;
        return writeClass(cn);
    }

    // 2. Powah ReactorBlockEntity.processRedstone: skip consume/sync when redstone ticker is still empty
    static byte[] patchPowahReactor(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        MethodNode mn = requireMethod(cn, "processRedstone", "(L" + LEVEL + ";Z)Z");
        // Pattern: ALOAD 0; BIPUSH 120; PUTFIELD redstoneTemp:I; ALOAD 4; ICONST_1; INVOKEVIRTUAL ItemStack.shrink(I)V; ICONST_1; ISTORE 3;
        AbstractInsnNode seqStart = null;
        AbstractInsnNode afterSeq = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                AbstractInsnNode n1 = nextReal(v0.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                AbstractInsnNode n4 = nextReal(n3 != null ? n3.getNext() : null);
                AbstractInsnNode n5 = nextReal(n4 != null ? n4.getNext() : null);
                AbstractInsnNode n6 = nextReal(n5 != null ? n5.getNext() : null);
                AbstractInsnNode n7 = nextReal(n6 != null ? n6.getNext() : null);
                if (isIntInsn(n1, 120)
                        && n2 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && fi.owner.equals(POWAH_REACTOR) && fi.name.equals("redstoneTemp") && fi.desc.equals("I")
                        && n3 instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ALOAD && v4.var == 4
                        && isIntInsn(n4, 1)
                        && n5 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(ITEM_STACK) && mi.name.equals("shrink") && mi.desc.equals("(I)V")
                        && isIntInsn(n6, 1)
                        && v0 != null
                        && n7 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ISTORE && v3.var == 3) {
                    seqStart = v0;
                    afterSeq = n7.getNext();
                    break;
                }
            }
        }
        if (seqStart == null) {
            throw new IllegalStateException("Missing redstoneTemp=120 / shrink(1) sequence in ReactorBlockEntity.processRedstone");
        }
        // Idempotency: check if preceded immediately by redstone.isEmpty() / IFNE
        AbstractInsnNode p1 = prevReal(seqStart.getPrevious());
        AbstractInsnNode p2 = prevReal(p1 != null ? p1.getPrevious() : null);
        if (p1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE
                && p2 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals(POWAH_TICKER) && mi.name.equals("isEmpty") && mi.desc.equals("()Z")) {
            return in;
        }
        // Find existing LabelNode right after ISTORE 3 (offset 84, whose frame has 4 locals)
        LabelNode skipLabel = null;
        for (AbstractInsnNode n = afterSeq; n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) {
                skipLabel = ln;
                break;
            }
            if (n.getOpcode() >= 0) {
                break;
            }
        }
        if (skipLabel == null) {
            throw new IllegalStateException("Missing skip LabelNode after ISTORE 3 in ReactorBlockEntity.processRedstone");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, POWAH_REACTOR, "redstone", "L" + POWAH_TICKER + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POWAH_TICKER, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));
        mn.instructions.insertBefore(seqStart, guard);
        changed[0] = true;
        return writeClass(cn);
    }

    // 3a. FluxNetworks TileFluxStorage.writeToDisplayStack: copy ItemStack before mutating
    static byte[] patchFluxTileStorage(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        MethodNode mn = requireMethod(cn, "writeToDisplayStack", "(L" + ITEM_STACK + ";)L" + ITEM_STACK + ";");
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        AbstractInsnNode second = nextReal(first != null ? first.getNext() : null);
        AbstractInsnNode third = nextReal(second != null ? second.getNext() : null);
        if (first instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                && second instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals(ITEM_STACK) && mi.name.equals("copy") && mi.desc.equals("()L" + ITEM_STACK + ";")
                && third instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ASTORE && v2.var == 1) {
            return in;
        }
        if (first == null) {
            throw new IllegalStateException("Empty method TileFluxStorage.writeToDisplayStack");
        }
        InsnList copy = new InsnList();
        copy.add(new VarInsnNode(Opcodes.ALOAD, 1));
        copy.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        copy.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.insertBefore(first, copy);
        changed[0] = true;
        return writeClass(cn);
    }

    // 3b. FluxNetworks ServerFluxNetwork.onDelete: drain mToAdd & disconnect before nulling mDevices
    static byte[] patchFluxServerNetwork(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        MethodNode mn = requireMethod(cn, "onDelete", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(LINKED_LIST)
                    && mi.name.equals("poll")
                    && mi.desc.equals("()L" + OBJECT + ";")) {
                return in;
            }
        }
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                AbstractInsnNode n1 = nextReal(v0.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (n1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals(FLUX_SERVER_NET) && fi.name.equals("mDevices")
                        && n2 != null && n2.getOpcode() == Opcodes.ACONST_NULL
                        && n3 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals("java/util/Arrays") && mi.name.equals("fill")) {
                    anchor = v0;
                    break;
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing Arrays.fill(mDevices, null) anchor in ServerFluxNetwork.onDelete");
        }
        LabelNode loop = new LabelNode();
        LabelNode done = new LabelNode();
        InsnList drain = new InsnList();
        drain.add(loop);
        drain.add(frame(new Object[]{FLUX_SERVER_NET}, new Object[]{}));
        drain.add(new VarInsnNode(Opcodes.ALOAD, 0));
        drain.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_SERVER_NET, "mToAdd", "L" + LINKED_LIST + ";"));
        drain.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LINKED_LIST, "poll", "()L" + OBJECT + ";", false));
        drain.add(new InsnNode(Opcodes.DUP));
        drain.add(new JumpInsnNode(Opcodes.IFNULL, done));
        drain.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUX_DEVICE));
        drain.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_DEVICE, "disconnect", "()V", false));
        drain.add(new JumpInsnNode(Opcodes.GOTO, loop));
        drain.add(done);
        drain.add(frame(new Object[]{FLUX_SERVER_NET}, new Object[]{OBJECT}));
        drain.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(anchor, drain);
        changed[0] = true;
        return writeClass(cn);
    }

    // 3c & 3d. FluxNetworks TileFluxDevice.{setRemoved, applyImplicitComponents}
    static byte[] patchFluxTileDevice(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        boolean didChange = false;

        // setRemoved()
        {
            MethodNode mn = requireMethod(cn, "setRemoved", "()V");
            boolean hasIfNull = false;
            boolean hasInstanceOf = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IFNULL) hasIfNull = true;
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                        && ti.desc.equals(SERVER_LEVEL)) {
                    hasInstanceOf = true;
                }
            }
            if (!(hasIfNull && hasInstanceOf)) {
                InsnList il = new InsnList();
                LabelNode exit = new LabelNode();
                LabelNode checkChunkLoad = new LabelNode();

                // super.setRemoved();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_ENTITY, "setRemoved", "()V", false));

                // if (this.level == null || this.level.isClientSide()) return;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "level", "L" + LEVEL + ";"));
                il.add(new JumpInsnNode(Opcodes.IFNULL, exit));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "level", "L" + LEVEL + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, exit));

                // if ((this.mFlags & 128) != 0) { disconnect from network & clear flag }
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "mFlags", "I"));
                il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
                il.add(new InsnNode(Opcodes.IAND));
                il.add(new JumpInsnNode(Opcodes.IFEQ, checkChunkLoad));

                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "mNetwork", "L" + FLUX_NETWORK + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_NETWORK, "enqueueConnectionRemoval",
                        "(L" + FLUX_DEVICE + ";Z)V", false));

                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_DEVICE, "getTransferHandler",
                        "()L" + FLUX_TRANSFER_HANDLER + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_TRANSFER_HANDLER, "onNetworkChanged", "()V", false));

                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "mFlags", "I"));
                il.add(new IntInsnNode(Opcodes.SIPUSH, -129));
                il.add(new InsnNode(Opcodes.IAND));
                il.add(new FieldInsnNode(Opcodes.PUTFIELD, FLUX_DEVICE, "mFlags", "I"));

                // if (this.isForcedLoading() && this.level instanceof ServerLevel sl) { unforce chunk }
                il.add(checkChunkLoad);
                il.add(frame(new Object[]{FLUX_DEVICE}, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_DEVICE, "isForcedLoading", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, exit));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "level", "L" + LEVEL + ";"));
                il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
                il.add(new JumpInsnNode(Opcodes.IFEQ, exit));

                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "worldPosition", "L" + BLOCK_POS + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "pack", "(L" + BLOCK_POS + ";)J", false));
                il.add(new VarInsnNode(Opcodes.LSTORE, 1));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_CHUNK_LOADING, "CONTROLLER", "L" + TICKET_CONTROLLER + ";"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "level", "L" + LEVEL + ";"));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_DEVICE, "worldPosition", "L" + BLOCK_POS + ";"));
                il.add(new VarInsnNode(Opcodes.LLOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getX", "(J)I", false));
                il.add(new VarInsnNode(Opcodes.LLOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHUNK_POS, "getZ", "(J)I", false));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TICKET_CONTROLLER, "forceChunk",
                        "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";IIZZ)Z", false));
                il.add(new InsnNode(Opcodes.POP));

                il.add(exit);
                il.add(frame(new Object[]{FLUX_DEVICE}, new Object[]{}));
                il.add(new InsnNode(Opcodes.RETURN));

                mn.instructions.clear();
                mn.instructions.add(il);
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.visibleLocalVariableAnnotations = null;
                mn.invisibleLocalVariableAnnotations = null;
                didChange = true;
            }
        }

        // applyImplicitComponents(DataComponentGetter)
        {
            MethodNode mn = requireMethod(cn, "applyImplicitComponents", "(L" + DATA_COMPONENT_GETTER + ";)V");
            MethodInsnNode isClientCall = null;
            FieldInsnNode levelField = null;
            boolean already = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(LEVEL) && mi.name.equals("isClientSide") && mi.desc.equals("()Z")) {
                    isClientCall = mi;
                    AbstractInsnNode p1 = prevReal(mi.getPrevious());
                    if (p1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("level")) {
                        levelField = fi;
                    } else if (p1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                        already = true;
                    }
                    break;
                }
            }
            if (isClientCall == null) {
                throw new IllegalStateException("Missing Level.isClientSide() in TileFluxDevice.applyImplicitComponents");
            }
            if (!already) {
                if (levelField == null) {
                    throw new IllegalStateException("Unexpected instruction before Level.isClientSide() in TileFluxDevice.applyImplicitComponents");
                }
                JumpInsnNode ifeq = null;
                AbstractInsnNode after = nextReal(isClientCall.getNext());
                if (after instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ifeq = ji;
                } else {
                    throw new IllegalStateException("Missing IFEQ after Level.isClientSide() in TileFluxDevice.applyImplicitComponents");
                }
                LabelNode notNull = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new JumpInsnNode(Opcodes.GOTO, ifeq.label));
                guard.add(notNull);
                guard.add(frame(
                        new Object[]{FLUX_DEVICE, DATA_COMPONENT_GETTER, FLUX_CONFIG_COMP, LONG},
                        new Object[]{LEVEL}));
                mn.instructions.insert(levelField, guard);
                didChange = true;
            }
        }

        if (didChange) {
            changed[0] = true;
            return writeClass(cn);
        }
        return in;
    }

    // 3e. FluxNetworks Messages.lambda$onDeviceBuffer$0: guard getBlockEntity with isLoaded(pos)
    static byte[] patchFluxMessages(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        MethodNode mn = requireMethod(cn, "lambda$onDeviceBuffer$0",
                "(L" + SUPPLIER + ";L" + FRIENDLY_BYTE_BUF + ";)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isLoaded") && mi.desc.equals("(L" + BLOCK_POS + ";)Z")) {
                return in;
            }
        }
        JumpInsnNode playerNullJump = null;
        MethodInsnNode getBeCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (playerNullJump == null && n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                AbstractInsnNode p = prevReal(n.getPrevious());
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2) {
                    playerNullJump = ji;
                }
            }
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(SERVER_LEVEL)
                    && mi.name.equals("getBlockEntity")
                    && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";")) {
                getBeCall = mi;
                break;
            }
        }
        if (playerNullJump == null || getBeCall == null) {
            throw new IllegalStateException("Missing anchors in Messages.lambda$onDeviceBuffer$0");
        }
        LabelNode loaded = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ASTORE, 5));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new JumpInsnNode(Opcodes.GOTO, playerNullJump.label));
        guard.add(loaded);
        guard.add(frame(
                new Object[]{SUPPLIER, FRIENDLY_BYTE_BUF, SERVER_PLAYER, Opcodes.TOP, Opcodes.TOP, BLOCK_POS},
                new Object[]{SERVER_LEVEL}));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.insertBefore(getBeCall, guard);
        changed[0] = true;
        return writeClass(cn);
    }

    static boolean wrapReleaseFinally(MethodNode mn, int bufSlot, int excSlot, Object[] catchLocals) {
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if (tcb.type == null) {
                return false;
            }
        }
        AbstractInsnNode relStart = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == bufSlot) {
                AbstractInsnNode n1 = nextReal(vi.getNext());
                AbstractInsnNode n2 = nextReal(n1 != null ? n1.getNext() : null);
                AbstractInsnNode n3 = nextReal(n2 != null ? n2.getNext() : null);
                if (n1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(FRIENDLY_BYTE_BUF) && mi.name.equals("release") && mi.desc.equals("()Z")
                        && n2 != null && n2.getOpcode() == Opcodes.POP
                        && n3 != null && n3.getOpcode() == Opcodes.RETURN) {
                    relStart = vi;
                    break;
                }
            }
        }
        if (relStart == null) {
            throw new IllegalStateException("Missing trailing release()/pop/return in " + mn.name + mn.desc);
        }
        // Place tryEnd right before the LabelNode preceding relStart so jumps to release land outside try
        AbstractInsnNode tryEndAnchor = relStart;
        for (AbstractInsnNode p = relStart.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof LabelNode) {
                tryEndAnchor = p;
                break;
            }
            if (p.getOpcode() >= 0) {
                break;
            }
        }
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode handler = new LabelNode();

        mn.instructions.insert(tryStart);
        mn.instructions.insertBefore(tryEndAnchor, tryEnd);

        InsnList catchBlock = new InsnList();
        catchBlock.add(handler);
        catchBlock.add(frame(catchLocals, new Object[]{THROWABLE}));
        catchBlock.add(new VarInsnNode(Opcodes.ASTORE, excSlot));
        catchBlock.add(new VarInsnNode(Opcodes.ALOAD, bufSlot));
        catchBlock.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRIENDLY_BYTE_BUF, "release", "()Z", false));
        catchBlock.add(new InsnNode(Opcodes.POP));
        catchBlock.add(new VarInsnNode(Opcodes.ALOAD, excSlot));
        catchBlock.add(new InsnNode(Opcodes.ATHROW));
        mn.instructions.add(catchBlock);

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, handler, null));
        return true;
    }

    // 3f. FluxNetworks ClientMessages.{msg, lambda$onDeviceBuffer$0}: try/finally release()
    static byte[] patchFluxClientMessages(byte[] in, boolean[] changed) {
        ClassNode cn = readClass(in);
        MethodNode msgMn = requireMethod(cn, "msg",
                "(IL" + FRIENDLY_BYTE_BUF + ";L" + SUPPLIER + ";L" + BLOCKABLE_EVENT_LOOP + ";)V");
        MethodNode lamMn = requireMethod(cn, "lambda$onDeviceBuffer$0",
                "(L" + SUPPLIER + ";L" + FRIENDLY_BYTE_BUF + ";)V");
        boolean c1 = wrapReleaseFinally(msgMn, 1, 4,
                new Object[]{Opcodes.INTEGER, FRIENDLY_BYTE_BUF, SUPPLIER, BLOCKABLE_EVENT_LOOP});
        boolean c2 = wrapReleaseFinally(lamMn, 1, 5,
                new Object[]{SUPPLIER, FRIENDLY_BYTE_BUF});
        if (c1 || c2) {
            changed[0] = true;
            return writeClass(cn);
        }
        return in;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        if (mode.equals("ie")) {
            boolean[] c1 = new boolean[1];
            boolean[] c2 = new boolean[1];
            boolean[] c3 = new boolean[1];
            boolean[] c4 = new boolean[1];
            byte[] o1 = patchIeChunkLoader(Files.readAllBytes(inDir.resolve("ChunkLoaderLogic.class")), c1);
            byte[] o2 = patchDummyLoad(Files.readAllBytes(inDir.resolve("IeDummy.class")), IE_DUMMY, c2);
            byte[] o3 = patchDummyLoad(Files.readAllBytes(inDir.resolve("IcDummy.class")), IC_DUMMY, c3);
            byte[] o4 = patchMessageTileSync(Files.readAllBytes(inDir.resolve("MessageTileSync.class")), c4);
            if (c1[0] || c2[0] || c3[0] || c4[0]) {
                if (c1[0]) Files.write(outDir.resolve("ChunkLoaderLogic.class"), o1);
                if (c2[0]) Files.write(outDir.resolve("IeDummy.class"), o2);
                if (c3[0]) Files.write(outDir.resolve("IcDummy.class"), o3);
                if (c4[0]) Files.write(outDir.resolve("MessageTileSync.class"), o4);
                System.out.println("PENDING");
            } else {
                System.out.println("UP_TO_DATE");
            }
        } else if (mode.equals("powah")) {
            boolean[] c1 = new boolean[1];
            byte[] o1 = patchPowahReactor(Files.readAllBytes(inDir.resolve("ReactorBlockEntity.class")), c1);
            if (c1[0]) {
                Files.write(outDir.resolve("ReactorBlockEntity.class"), o1);
                System.out.println("PENDING");
            } else {
                System.out.println("UP_TO_DATE");
            }
        } else if (mode.equals("flux")) {
            boolean[] c1 = new boolean[1];
            boolean[] c2 = new boolean[1];
            boolean[] c3 = new boolean[1];
            boolean[] c4 = new boolean[1];
            boolean[] c5 = new boolean[1];
            byte[] o1 = patchFluxTileStorage(Files.readAllBytes(inDir.resolve("TileFluxStorage.class")), c1);
            byte[] o2 = patchFluxServerNetwork(Files.readAllBytes(inDir.resolve("ServerFluxNetwork.class")), c2);
            byte[] o3 = patchFluxTileDevice(Files.readAllBytes(inDir.resolve("TileFluxDevice.class")), c3);
            byte[] o4 = patchFluxMessages(Files.readAllBytes(inDir.resolve("Messages.class")), c4);
            byte[] o5 = patchFluxClientMessages(Files.readAllBytes(inDir.resolve("ClientMessages.class")), c5);
            if (c1[0] || c2[0] || c3[0] || c4[0] || c5[0]) {
                if (c1[0]) Files.write(outDir.resolve("TileFluxStorage.class"), o1);
                if (c2[0]) Files.write(outDir.resolve("ServerFluxNetwork.class"), o2);
                if (c3[0]) Files.write(outDir.resolve("TileFluxDevice.class"), o3);
                if (c4[0]) Files.write(outDir.resolve("Messages.class"), o4);
                if (c5[0]) Files.write(outDir.resolve("ClientMessages.class"), o5);
                System.out.println("PENDING");
            } else {
                System.out.println("UP_TO_DATE");
            }
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }
}
"""

MODE_ENTRIES: dict[str, tuple[tuple[str, str], ...]] = {
    "ie": (
        ("blusunrize/immersiveengineering/common/blocks/multiblocks/logic/ChunkLoaderLogic.class", "ChunkLoaderLogic.class"),
        ("blusunrize/immersiveengineering/common/blocks/multiblocks/blockimpl/MultiblockBEHelperDummy.class", "IeDummy.class"),
        ("com/immersiveconvergence/api/multiblock/blockimpl/MultiblockBEHelperDummy.class", "IcDummy.class"),
        ("com/immersiveconvergence/api/network/MessageTileSync.class", "MessageTileSync.class"),
    ),
    "powah": (
        ("owmii/powah/block/reactor/ReactorBlockEntity.class", "ReactorBlockEntity.class"),
    ),
    "flux": (
        ("sonar/fluxnetworks/common/device/TileFluxStorage.class", "TileFluxStorage.class"),
        ("sonar/fluxnetworks/common/connection/ServerFluxNetwork.class", "ServerFluxNetwork.class"),
        ("sonar/fluxnetworks/common/device/TileFluxDevice.class", "TileFluxDevice.class"),
        ("sonar/fluxnetworks/register/Messages.class", "Messages.class"),
        ("sonar/fluxnetworks/register/ClientMessages.class", "ClientMessages.class"),
    ),
}


def _compile_helper(work: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    src = work / f"{HELPER_CLASS_NAME}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(work), str(src)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{work}{os.pathsep}{asm_cp}"


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".w4m5tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=out_info.compress_type)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _check_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        for info in z.infolist():
            n = info.filename
            if (n.startswith("META-INF/jarjar/") or n.startswith("META-INF/jars/")) and n.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"NOT_STORED:{n}")
                with zipfile.ZipFile(io.BytesIO(z.read(n))) as nz:
                    tz = nz.testzip()
                    if tz is not None:
                        bad.append(f"CORRUPT:{n}:{tz}")
    return bad


def _process_one(mode: str, jar_path: Path, apply: bool, java: str, cp: str, work: Path) -> int:
    in_dir = work / f"{mode}_in"
    out_dir = work / f"{mode}_out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    entries = MODE_ENTRIES[mode]
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for entry, fname in entries:
            if entry not in names:
                raise RuntimeError(f"Missing {entry} in {jar_path}")
            (in_dir / fname).write_bytes(z.read(entry))

    proc = subprocess.run(
        [java, "-cp", cp, HELPER_CLASS_NAME, mode, str(in_dir), str(out_dir)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(f"ERROR [{mode}] {jar_path.name}:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
        return 2
    status = proc.stdout.strip().splitlines()[-1]
    if status == "UP_TO_DATE":
        print(f"UP_TO_DATE [{mode}] {jar_path.name}")
        return 0
    if not apply:
        print(f"PENDING [{mode}] {jar_path.name}")
        return 1

    repl: dict[str, bytes] = {}
    for entry, fname in entries:
        out_file = out_dir / fname
        if out_file.is_file():
            repl[entry] = out_file.read_bytes()
    if not repl:
        raise RuntimeError(f"Helper reported PENDING with no output classes for [{mode}] {jar_path.name}")

    _rewrite_jar(jar_path, repl)
    bad_jij = _check_jij(jar_path)
    if bad_jij:
        raise RuntimeError(f"Bad JiJ in {jar_path.name}: {bad_jij}")
    print(f"APPLIED [{mode}] {jar_path.name} classes={len(repl)} sha256={sha256_file(jar_path)}")
    return 0


def _resolve_targets(args: argparse.Namespace) -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    if args.mods:
        mods_dir = Path(args.mods)
        for mode, fname in (
            ("ie", "ImmersiveEngineering-Suite-26.4.jar"),
            ("powah", "Powah-26.4.0-alpha.jar"),
            ("flux", "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"),
        ):
            p = mods_dir / fname
            if p.is_file():
                targets.append((mode, p))
    if args.ie:
        targets.append(("ie", Path(args.ie)))
    if args.powah:
        targets.append(("powah", Path(args.powah)))
    if args.flux:
        targets.append(("flux", Path(args.flux)))
    if not targets:
        raise SystemExit("No target JARs specified (pass --ie/--powah/--flux or --mods).")
    return targets


def _run_self_test(targets: list[tuple[str, Path]], java: str, cp: str, work: Path) -> int:
    ok = True
    for mode, src in targets:
        a = work / f"st_{mode}_a.jar"
        b = work / f"st_{mode}_b.jar"
        shutil.copy2(src, a)
        shutil.copy2(src, b)
        rc1 = _process_one(mode, a, True, java, cp, work)
        sha_a1 = sha256_file(a)
        rc_chk = _process_one(mode, a, False, java, cp, work)
        rc2 = _process_one(mode, a, True, java, cp, work)
        sha_a2 = sha256_file(a)
        rc_b = _process_one(mode, b, True, java, cp, work)
        sha_b = sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
        bad_jij = _check_jij(a)
        neg_jar = work / f"st_{mode}_neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n")
        neg_failed = False
        try:
            rc_neg = _process_one(mode, neg_jar, True, java, cp, work)
            neg_failed = rc_neg == 2
        except RuntimeError:
            neg_failed = True
        idem = (rc1 == 0 and rc_chk == 0 and rc2 == 0 and sha_a1 == sha_a2)
        det = (rc_b == 0 and sha_a1 == sha_b)
        print(f"SELF_TEST [{mode}] IDEM={idem} DET={det} NEG={neg_failed} testzip={tz} dups={dups} bad_jij={bad_jij}")
        if not (idem and det and neg_failed and tz is None and dups == 0 and not bad_jij):
            ok = False
    return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mods", help="Directory containing the target JARs")
    ap.add_argument("--ie", help="Path to ImmersiveEngineering-Suite-26.4.jar")
    ap.add_argument("--powah", help="Path to Powah-26.4.0-alpha.jar")
    ap.add_argument("--flux", help="Path to FluxNetworks-26.4-8.1.0-SNAPSHOT.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 1 if pending)")
    ap.add_argument("--apply", action="store_true", help="Apply patches in place")
    ap.add_argument("--self-test", action="store_true", help="Run IDEM/DET/NEG self-tests in temp dir")
    args = ap.parse_args()

    targets = _resolve_targets(args)
    with tempfile.TemporaryDirectory(prefix="w4_mod5_slice5_") as td:
        work = Path(td)
        java, cp = _compile_helper(work)
        if args.self_test:
            return _run_self_test(targets, java, cp, work)
        apply = not args.check
        rc_max = 0
        for mode, jar_path in targets:
            rc = _process_one(mode, jar_path, apply, java, cp, work)
            rc_max = max(rc_max, rc)
        return rc_max


if __name__ == "__main__":
    raise SystemExit(main())
