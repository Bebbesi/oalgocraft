#!/usr/bin/env python3
"""Wave 4 Slice 01 surgical bugfix patcher for Create-Suite-26.4.jar (MC 26.4 / NeoForge).

Fixes 6 proven runtime bugs (missed in Wave 3) across Create, Create: Connected,
Create Diesel Generators, and bundled DragonLib (CRN networking):

1. de/mrjulsen/mcdragonlib/network/packet/NetworkPacker.class
   - pack(): replace retainedSlice(II) + trailing retain() with slice(II) + release()
     (Netty writeBytes(ByteBuf) does NOT release the source slice; every split CRN packet
     previously leaked both every slice and the full serialized NBT buffer forever).
   - unpack() case START: close any evicted incomplete NetworkReceiverData returned by
     chunks.put(key, data) before logging the warning (prevents chunk ByteBuf leaks).
   - unpack() case END: when data == null or !data.getKey().equals(key), jump straight to
     method return instead of falling through to data.chunksCount() / data.close()
     (fixes guaranteed NullPointerException on orphan/duplicate END packets).

2. de/mrjulsen/mcdragonlib/network/packet/NetworkReceiverData.class
   - mergeData(): sort chunks via toArray(new Chunk[0]) + Arrays.sort instead of
     PriorityBlockingQueue.iterator() (heap order != priority order, which silently
     corrupts reassembled split CRN packets with >= 3 chunks).

3. com/simibubi/create/content/logistics/packagePort/frogport/FrogportBlockEntity.class
   - tick(): guard this.target != null and exact target Vec3 != null before calling
     level.playLocalSound(...) on client deposit crossing progress 0.2 (prevents client
     NPE when a chain conveyor target is removed mid-animation).

4. com/jesz/createdieselgenerators/events/GameEvents.class
   - onExplosion(): replace non-atomic containsKey/put(new HashSet)/get().add() with
     atomic computeIfAbsent(..., ConcurrentHashMap.newKeySet()).add(pos) (eliminates
     thread-unsafe HashSet inside ConcurrentHashMap).
   - onServerTick(): null-safe remove + conditional 2-arg map.remove(level, set) when
     empty (prevents permanent strong Level references after fuel explosions).
   - Preserves existing oalgo$snapshotToExplode intact for v23 patcher compatibility.

5. com/hlysine/create_connected/mixin/sequencedgearshift/SequencedGearshiftScreenMixin.class
   - Retarget @Inject(method="updateParamsOfRow(I)V") from standardStep() with
     shift=BY, by=2 to withStepFunction(...) with shift=AFTER, ordinal=1 (eliminates
     Mixin WARN: Shift.BY=2 exceeds maximum allowed value: 0 while keeping exact position).

6. data/createdieselgenerators/recipe/crafting/chemical_turret_lighter.json
   - Migrate removed MC 1.20.1 "result.nbt.BlockEntityTag" to MC 26.4
     "result.components.minecraft:block_entity_data" with id
     "createdieselgenerators:chemical_turret" (verified via TypedEntityData$1 and
     ItemStackTemplate.CODEC; previously crafting silently dropped LighterUpgrade).

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (NO
COMPUTE_FRAMES), explicit F_NEW frames on inserted branch targets, CheckClassAdapter,
and BasicVerifier. Deterministic atomic ZIP rewrite via jar_tools.

Usage:
  python port/tools/patch_swarm_w4_slice01_create_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_swarm_w4_slice01_create_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_swarm_w4_slice01_create_26_4.py --self-test <jar_or_mods_dir>
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from jar_tools import (  # noqa: E402
    find_asm_jars,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
RECIPE_ENTRY = "data/createdieselgenerators/recipe/crafting/chemical_turret_lighter.json"

TARGET_CLASSES = (
    "de/mrjulsen/mcdragonlib/network/packet/NetworkPacker.class",
    "de/mrjulsen/mcdragonlib/network/packet/NetworkReceiverData.class",
    "com/simibubi/create/content/logistics/packagePort/frogport/FrogportBlockEntity.class",
    "com/jesz/createdieselgenerators/events/GameEvents.class",
    "com/hlysine/create_connected/mixin/sequencedgearshift/SequencedGearshiftScreenMixin.class",
)

EXPECTED_RECIPE_RESULT_NEW = {
    "id": "createdieselgenerators:chemical_turret",
    "components": {
        "minecraft:block_entity_data": {
            "id": "createdieselgenerators:chemical_turret",
            "LighterUpgrade": True,
        }
    },
}

JAVA_PATCHER = r'''
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class W4CreateSlice01Patcher {
    static final String C_NET_PACKER = "de/mrjulsen/mcdragonlib/network/packet/NetworkPacker";
    static final String C_NET_RECV = "de/mrjulsen/mcdragonlib/network/packet/NetworkReceiverData";
    static final String C_NET_CHUNK = "de/mrjulsen/mcdragonlib/network/packet/NetworkReceiverData$Chunk";
    static final String C_FROGPORT = "com/simibubi/create/content/logistics/packagePort/frogport/FrogportBlockEntity";
    static final String C_CDG_EVENTS = "com/jesz/createdieselgenerators/events/GameEvents";
    static final String C_SEQ_MIXIN = "com/hlysine/create_connected/mixin/sequencedgearshift/SequencedGearshiftScreenMixin";

    static final String M_PUT_CLOSE = "oalgo$putAndClosePrev";
    static final String M_SAFE_SOUND = "oalgo$tryPlayDepositSound";
    static final String M_ADD_EXPLODE = "oalgo$addToExplode";
    static final String M_REM_EXPLODE = "oalgo$removeFromExplode";
    static final String M_NEW_KEYSET = "oalgo$newKeySet";

    static final String FBB = "net/minecraft/network/FriendlyByteBuf";
    static final String BYTEBUF = "io/netty/buffer/ByteBuf";
    static final String CHUNK_ARR_DESC = "[L" + C_NET_CHUNK + ";";
    static final String TARGET_FIELD_DESC = "Lcom/simibubi/create/content/logistics/packagePort/PackagePortTarget;";
    static final String SOUND_COLL_DESC = "Lnet/minecraft/world/level/block/sounds/BlockSoundCollection;";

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

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] emitVerified(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Structural + BasicVerifier verification
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions.size() > 0) {
                analyzer.analyze(check.name, mn);
            }
        }
        return out;
    }

    static Object annVal(AnnotationNode an, String key) {
        if (an == null || an.values == null) return null;
        for (int i = 0; i < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) return an.values.get(i + 1);
        }
        return null;
    }

    static void setAnnVal(AnnotationNode an, String key, Object val) {
        if (an.values == null) an.values = new ArrayList<>();
        for (int i = 0; i < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                an.values.set(i + 1, val);
                return;
            }
        }
        an.values.add(key);
        an.values.add(val);
    }

    static void removeAnnVal(AnnotationNode an, String key) {
        if (an.values == null) return;
        for (int i = 0; i < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                an.values.remove(i + 1);
                an.values.remove(i);
                return;
            }
        }
    }

    static String patchNetworkPacker(byte[] orig, boolean apply, Path outFile) throws Exception {
        ClassNode cn = readClass(orig);
        boolean already = hasMethod(cn, M_PUT_CLOSE, "(Ljava/util/Map;Ljava/lang/Object;L" + C_NET_RECV + ";)Ljava/lang/Object;");
        if (already) {
            return "PATCHED";
        }
        if (!apply) return "UNPATCHED";

        // 1a. pack(): retainedSlice -> slice, trailing retain -> release
        MethodNode pack = findMethod(cn, "pack",
            "(Lnet/minecraft/resources/Identifier;Ljava/lang/String;Lde/mrjulsen/mcdragonlib/network/packet/PacketHeaderInfo;Lde/mrjulsen/mcdragonlib/network/NetworkSide;Lnet/minecraft/nbt/CompoundTag;)Ljava/util/List;");
        if (pack == null) throw new RuntimeException("Missing NetworkPacker.pack");
        int sliceSwaps = 0, releaseSwaps = 0;
        for (AbstractInsnNode n = pack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(FBB)) {
                if (mi.name.equals("retainedSlice") && mi.desc.equals("(II)L" + BYTEBUF + ";")) {
                    mi.name = "slice";
                    sliceSwaps++;
                } else if (mi.name.equals("retain") && mi.desc.equals("()L" + FBB + ";")) {
                    AbstractInsnNode next = nextReal(mi);
                    if (next == null || next.getOpcode() != Opcodes.POP) {
                        throw new RuntimeException("Unexpected insn after NetworkPacker.pack retain()");
                    }
                    mi.name = "release";
                    mi.desc = "()Z";
                    releaseSwaps++;
                }
            }
        }
        if (sliceSwaps != 1 || releaseSwaps != 1) {
            throw new RuntimeException("Unexpected NetworkPacker.pack counts: slice=" + sliceSwaps + " release=" + releaseSwaps);
        }

        // 1b. Add private static synthetic oalgo$putAndClosePrev(Map, Object, NetworkReceiverData) -> Object
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_PUT_CLOSE,
            "(Ljava/util/Map;Ljava/lang/Object;L" + C_NET_RECV + ";)Ljava/lang/Object;",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lRet = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, C_NET_RECV));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, C_NET_RECV));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, C_NET_RECV, "close", "()V", false));
        hi.add(lRet);
        hi.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"java/util/Map", "java/lang/Object", C_NET_RECV, "java/lang/Object"},
            0, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // 1c. unpack(): replace Map.put in case START with oalgo$putAndClosePrev,
        //     and redirect orphan/mismatched END jumps straight to return label.
        MethodNode unpack = findMethod(cn, "unpack",
            "(Lde/mrjulsen/mcdragonlib/network/packet/SegmentedPacketHeaderInfo;Lde/mrjulsen/mcdragonlib/network/NetworkSide;L" + FBB + ";Lde/mrjulsen/mcdragonlib/network/NetworkPacketContext;Ljava/util/function/Consumer;)V");
        if (unpack == null) throw new RuntimeException("Missing NetworkPacker.unpack");

        // Locate trailing RETURN label
        LabelNode returnLabel = null;
        for (AbstractInsnNode n = unpack.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                returnLabel = (LabelNode) p;
                break;
            }
        }
        if (returnLabel == null) throw new RuntimeException("Missing return label in NetworkPacker.unpack");

        // Find tableswitch case 3 (END) target label
        LabelNode endCaseLabel = null;
        for (AbstractInsnNode n = unpack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TableSwitchInsnNode ts && ts.min == 1 && ts.labels.size() >= 3) {
                endCaseLabel = ts.labels.get(2);
                break;
            }
        }
        if (endCaseLabel == null) throw new RuntimeException("Missing tableswitch in NetworkPacker.unpack");

        // Replace Map.put(Object,Object)Object with oalgo$putAndClosePrev (must be exactly 1)
        int putReplaced = 0;
        for (AbstractInsnNode n = unpack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && mi.owner.equals("java/util/Map") && mi.name.equals("put")
                && mi.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
                MethodInsnNode call = new MethodInsnNode(
                    Opcodes.INVOKESTATIC, C_NET_PACKER, M_PUT_CLOSE,
                    "(Ljava/util/Map;Ljava/lang/Object;L" + C_NET_RECV + ";)Ljava/lang/Object;", false);
                unpack.instructions.set(n, call);
                putReplaced++;
            }
        }
        if (putReplaced != 1) throw new RuntimeException("Expected 1 Map.put in unpack, got " + putReplaced);

        // Inside case END (starting at endCaseLabel), find the two WARN->GOTO before chunksCount()
        // and redirect them to returnLabel so data==null / wrong-key never NPEs on chunksCount()/close().
        int endGotosFixed = 0;
        boolean inEndCase = false;
        for (AbstractInsnNode n = unpack.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n == endCaseLabel) inEndCase = true;
            if (!inEndCase) continue;
            if (n instanceof MethodInsnNode mi && mi.owner.equals(C_NET_RECV) && mi.name.equals("chunksCount")) {
                break;
            }
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                AbstractInsnNode prev = prevReal(ji);
                if (prev instanceof MethodInsnNode pm && pm.owner.equals("org/slf4j/Logger") && pm.name.equals("warn")) {
                    ji.label = returnLabel;
                    endGotosFixed++;
                }
            }
        }
        if (endGotosFixed != 2) {
            throw new RuntimeException("Expected 2 END-case WARN gotos in unpack, got " + endGotosFixed);
        }

        Files.write(outFile, emitVerified(cn));
        return "PATCHED";
    }

    static String patchNetworkReceiverData(byte[] orig, boolean apply, Path outFile) throws Exception {
        ClassNode cn = readClass(orig);
        MethodNode merge = findMethod(cn, "mergeData", "()L" + FBB + ";");
        if (merge == null) throw new RuntimeException("Missing NetworkReceiverData.mergeData");
        for (AbstractInsnNode n : merge.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Arrays") && mi.name.equals("sort")) {
                return "PATCHED";
            }
        }
        if (!apply) return "UNPATCHED";

        merge.instructions.clear();
        merge.tryCatchBlocks.clear();
        merge.localVariables = null;

        InsnList il = merge.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        // Chunk[] arr = (Chunk[]) this.chunks.toArray(new Chunk[0]);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, C_NET_RECV, "chunks", "Ljava/util/concurrent/PriorityBlockingQueue;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, C_NET_CHUNK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/PriorityBlockingQueue", "toArray",
            "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHUNK_ARR_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Arrays.sort(arr);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "sort", "([Ljava/lang/Object;)V", false));

        // ByteBuf[] bufs = new ByteBuf[arr.length];
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, BYTEBUF));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // for (int i = 0; i < arr.length; i++) bufs[i] = arr[i].buffer;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{C_NET_RECV, CHUNK_ARR_DESC, "[L" + BYTEBUF + ";", Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, C_NET_CHUNK, "buffer", "L" + FBB + ";"));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{C_NET_RECV, CHUNK_ARR_DESC, "[L" + BYTEBUF + ";", Opcodes.INTEGER},
            0, new Object[]{}));
        // return new FriendlyByteBuf(Unpooled.wrappedBuffer(bufs));
        il.add(new TypeInsnNode(Opcodes.NEW, FBB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "io/netty/buffer/Unpooled", "wrappedBuffer",
            "([L" + BYTEBUF + ";)L" + BYTEBUF + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FBB, "<init>", "(L" + BYTEBUF + ";)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        Files.write(outFile, emitVerified(cn));
        return "PATCHED";
    }

    static String patchFrogport(byte[] orig, boolean apply, Path outFile) throws Exception {
        ClassNode cn = readClass(orig);
        if (hasMethod(cn, M_SAFE_SOUND, "(L" + C_FROGPORT + ";)V")) {
            return "PATCHED";
        }
        if (!apply) return "UNPATCHED";

        MethodNode tick = findMethod(cn, "tick", "()V");
        if (tick == null) throw new RuntimeException("Missing FrogportBlockEntity.tick");

        // Locate exact sequence: ALOAD 0; GETFIELD target; ...; invokevirtual playLocalSound
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("playLocalSound")) {
                end = mi;
                // Walk backwards to the ALOAD 0 right before GETFIELD target
                AbstractInsnNode back = mi.getPrevious();
                while (back != null) {
                    if (back instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.name.equals("target") && fi.desc.equals(TARGET_FIELD_DESC)) {
                        AbstractInsnNode prev = prevReal(fi);
                        if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                            start = prev;
                            break;
                        }
                    }
                    back = back.getPrevious();
                }
                break;
            }
        }
        if (start == null || end == null) {
            throw new RuntimeException("Could not locate deposit playLocalSound block in FrogportBlockEntity.tick");
        }

        // Replace sequence with ALOAD 0; INVOKESTATIC oalgo$tryPlayDepositSound(FrogportBlockEntity)V
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_FROGPORT, M_SAFE_SOUND, "(L" + C_FROGPORT + ";)V", false));
        tick.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            tick.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }

        // Emit private static synthetic oalgo$tryPlayDepositSound(FrogportBlockEntity be)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_SAFE_SOUND,
            "(L" + C_FROGPORT + ";)V",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lExit = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, C_FROGPORT, "target", TARGET_FIELD_DESC));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lExit));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, C_FROGPORT, "level", "Lnet/minecraft/world/level/Level;"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lExit));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, C_FROGPORT, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/simibubi/create/content/logistics/packagePort/PackagePortTarget",
            "getExactTargetLocation",
            "(Lcom/simibubi/create/content/logistics/packagePort/PackagePortBlockEntity;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/Vec3;",
            false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lExit));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/sounds/SoundEvents", "CHAIN", SOUND_COLL_DESC));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/sounds/BlockSoundCollection",
            "stepSound", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElseThrow", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/sounds/SoundEvent"));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/sounds/SoundSource", "BLOCKS", "Lnet/minecraft/sounds/SoundSource;"));
        hi.add(new LdcInsnNode(Float.valueOf(0.25F)));
        hi.add(new LdcInsnNode(Float.valueOf(1.2F)));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/Level",
            "playLocalSound",
            "(DDDLnet/minecraft/sounds/SoundEvent;Lnet/minecraft/sounds/SoundSource;FFZ)V",
            false));

        hi.add(lExit);
        hi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{C_FROGPORT}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        Files.write(outFile, emitVerified(cn));
        return "PATCHED";
    }

    static String patchCdgGameEvents(byte[] orig, boolean apply, Path outFile) throws Exception {
        ClassNode cn = readClass(orig);
        if (hasMethod(cn, M_ADD_EXPLODE, "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V")
            && hasMethod(cn, M_REM_EXPLODE, "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V")) {
            return "PATCHED";
        }
        if (!apply) return "UNPATCHED";

        // Keep oalgo$snapshotToExplode intact for v23 patcher --check!
        if (!hasMethod(cn, "oalgo$snapshotToExplode", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/util/List;")) {
            throw new RuntimeException("Expected prior v23 patch oalgo$snapshotToExplode in CDG GameEvents");
        }

        // Helper: oalgo$newKeySet(Object) -> Set (ConcurrentHashMap.newKeySet())
        MethodNode mNewSet = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_NEW_KEYSET,
            "(Ljava/lang/Object;)Ljava/util/Set;",
            null, null
        );
        mNewSet.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "java/util/concurrent/ConcurrentHashMap", "newKeySet",
            "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
        mNewSet.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mNewSet);

        // Helper: oalgo$addToExplode(Map map, Object level, Object pos)
        MethodNode mAdd = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_ADD_EXPLODE,
            "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V",
            null, null
        );
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(Opcodes.H_INVOKESTATIC, C_CDG_EVENTS, M_NEW_KEYSET, "(Ljava/lang/Object;)Ljava/util/Set;", false);
        InsnList ai = mAdd.instructions;
        ai.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ai.add(new InvokeDynamicInsnNode("apply", "()Ljava/util/function/Function;", bsm,
            Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
            impl,
            Type.getType("(Ljava/lang/Object;)Ljava/util/Set;")));
        ai.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "computeIfAbsent",
            "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", true));
        ai.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        ai.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ai.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        ai.add(new InsnNode(Opcodes.POP));
        ai.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mAdd);

        // Helper: oalgo$removeFromExplode(Map map, Object level, Object pos)
        MethodNode mRem = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            M_REM_EXPLODE,
            "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V",
            null, null
        );
        InsnList ri = mRem.instructions;
        LabelNode lEnd = new LabelNode();
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get",
            "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "remove", "(Ljava/lang/Object;)Z", true));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove",
            "(Ljava/lang/Object;Ljava/lang/Object;)Z", true));
        ri.add(new InsnNode(Opcodes.POP));
        ri.add(lEnd);
        ri.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object", "java/util/Set"},
            0, new Object[]{}));
        ri.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mRem);

        // Replace onExplosion block: GETSTATIC toExplode ... Set.add(pos); POP
        MethodNode onExp = findMethod(cn, "onExplosion", "(Lnet/neoforged/neoforge/event/level/ExplosionEvent$Detonate;)V");
        if (onExp == null) throw new RuntimeException("Missing GameEvents.onExplosion");
        AbstractInsnNode expStart = null, expEnd = null;
        for (AbstractInsnNode n = onExp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("toExplode")) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n2 instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("containsKey")) {
                    expStart = fi;
                    // Walk forward to Set.add; POP
                    for (AbstractInsnNode c = n2; c != null; c = c.getNext()) {
                        if (c instanceof MethodInsnNode m2 && m2.owner.equals("java/util/Set") && m2.name.equals("add")) {
                            AbstractInsnNode p = nextReal(m2);
                            if (p != null && p.getOpcode() == Opcodes.POP) {
                                expEnd = p;
                                break;
                            }
                        }
                    }
                    break;
                }
            }
        }
        if (expStart == null || expEnd == null) {
            throw new RuntimeException("Could not locate toExplode add block in GameEvents.onExplosion");
        }
        InsnList expRep = new InsnList();
        expRep.add(new FieldInsnNode(Opcodes.GETSTATIC, C_CDG_EVENTS, "toExplode", "Ljava/util/Map;"));
        expRep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        expRep.add(new VarInsnNode(Opcodes.ALOAD, 5));
        expRep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CDG_EVENTS, M_ADD_EXPLODE,
            "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V", false));
        onExp.instructions.insertBefore(expStart, expRep);
        AbstractInsnNode cur = expStart;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            onExp.instructions.remove(cur);
            if (cur == expEnd) break;
            cur = nxt;
        }

        // Replace onServerTick block: GETSTATIC toExplode; ALOAD 1; Map.get; CHECKCAST Set; ALOAD 4; Set.remove; POP
        MethodNode onTick = findMethod(cn, "onServerTick", "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V");
        if (onTick == null) throw new RuntimeException("Missing GameEvents.onServerTick");
        AbstractInsnNode tickStart = null, tickEnd = null;
        for (AbstractInsnNode n = onTick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.name.equals("toExplode")) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2);
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3);
                AbstractInsnNode n5 = n4 == null ? null : nextReal(n4);
                AbstractInsnNode n6 = n5 == null ? null : nextReal(n5);
                if (n2 instanceof MethodInsnNode m2 && m2.owner.equals("java/util/Map") && m2.name.equals("get")
                    && n5 instanceof MethodInsnNode m5 && m5.owner.equals("java/util/Set") && m5.name.equals("remove")
                    && n6 != null && n6.getOpcode() == Opcodes.POP) {
                    tickStart = fi;
                    tickEnd = n6;
                    break;
                }
            }
        }
        if (tickStart == null || tickEnd == null) {
            throw new RuntimeException("Could not locate toExplode.get().remove() in GameEvents.onServerTick");
        }
        InsnList tickRep = new InsnList();
        tickRep.add(new FieldInsnNode(Opcodes.GETSTATIC, C_CDG_EVENTS, "toExplode", "Ljava/util/Map;"));
        tickRep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tickRep.add(new VarInsnNode(Opcodes.ALOAD, 4));
        tickRep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, C_CDG_EVENTS, M_REM_EXPLODE,
            "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)V", false));
        onTick.instructions.insertBefore(tickStart, tickRep);
        cur = tickStart;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            onTick.instructions.remove(cur);
            if (cur == tickEnd) break;
            cur = nxt;
        }

        Files.write(outFile, emitVerified(cn));
        return "PATCHED";
    }

    static String patchSequencedGearshiftMixin(byte[] orig, boolean apply, Path outFile) throws Exception {
        ClassNode cn = readClass(orig);
        MethodNode mn = findMethod(cn, "updateParamsOfRow", "(ILorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (mn == null || mn.visibleAnnotations == null) {
            throw new RuntimeException("Missing SequencedGearshiftScreenMixin.updateParamsOfRow");
        }
        AnnotationNode inject = null;
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (an.desc.equals("Lorg/spongepowered/asm/mixin/injection/Inject;")) {
                inject = an;
                break;
            }
        }
        if (inject == null) throw new RuntimeException("Missing @Inject on updateParamsOfRow");
        Object atObj = annVal(inject, "at");
        if (!(atObj instanceof List<?> atList) || atList.size() != 1 || !(atList.get(0) instanceof AnnotationNode at)) {
            throw new RuntimeException("Unexpected @At structure on updateParamsOfRow");
        }
        String newTarget = "Lcom/simibubi/create/foundation/gui/widget/ScrollInput;withStepFunction(Ljava/util/function/Function;)Lcom/simibubi/create/foundation/gui/widget/ScrollInput;";
        String oldTarget = "Lcom/simibubi/create/foundation/gui/widget/ScrollInput;standardStep()Ljava/util/function/Function;";
        String curTarget = String.valueOf(annVal(at, "target"));
        if (newTarget.equals(curTarget) && annVal(at, "by") == null) {
            return "PATCHED";
        }
        if (!oldTarget.equals(curTarget)) {
            throw new RuntimeException("Unexpected @At target on updateParamsOfRow: " + curTarget);
        }
        if (!apply) return "UNPATCHED";

        setAnnVal(at, "target", newTarget);
        setAnnVal(at, "shift", new String[]{"Lorg/spongepowered/asm/mixin/injection/At$Shift;", "AFTER"});
        setAnnVal(at, "ordinal", Integer.valueOf(1));
        removeAnnVal(at, "by");

        Files.write(outFile, emitVerified(cn));
        return "PATCHED";
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = mode.equals("apply");
        Path dir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        Map<String, String> files = Map.of(
            "NetworkPacker.class", C_NET_PACKER,
            "NetworkReceiverData.class", C_NET_RECV,
            "FrogportBlockEntity.class", C_FROGPORT,
            "GameEvents.class", C_CDG_EVENTS,
            "SequencedGearshiftScreenMixin.class", C_SEQ_MIXIN
        );

        int patched = 0, unpatched = 0;
        for (String name : new TreeSet<>(files.keySet())) {
            byte[] orig = Files.readAllBytes(dir.resolve(name));
            Path outFile = outDir.resolve(name);
            String st = switch (name) {
                case "NetworkPacker.class" -> patchNetworkPacker(orig, apply, outFile);
                case "NetworkReceiverData.class" -> patchNetworkReceiverData(orig, apply, outFile);
                case "FrogportBlockEntity.class" -> patchFrogport(orig, apply, outFile);
                case "GameEvents.class" -> patchCdgGameEvents(orig, apply, outFile);
                case "SequencedGearshiftScreenMixin.class" -> patchSequencedGearshiftMixin(orig, apply, outFile);
                default -> throw new IllegalStateException(name);
            };
            if (st.equals("PATCHED")) patched++;
            else unpatched++;
            System.out.println("  " + name + ": " + st);
        }
        System.out.println("SUMMARY patched=" + patched + " unpatched=" + unpatched);
        if (!apply && unpatched > 0) System.exit(1);
    }
}
'''


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def verify_jar_structure(jar_path: Path) -> tuple[str | None, list[str], int]:
    verify_zip_integrity(jar_path)
    seen: set[str] = set()
    dups = 0
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename in seen:
                dups += 1
            seen.add(info.filename)
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(info.filename)
    if dups != 0 or bad_jij:
        raise RuntimeError(f"Bad JAR structure: dups={dups} bad_jij={bad_jij}")
    return None, bad_jij, dups


def build_asm_cp() -> str:
    asm_dir = Path(os.environ.get("OALGO_ASM_DIR", r"C:\oalgocraft\_build\gradle-9.4.1\lib"))
    jars = find_asm_jars()
    extra_names = ("asm-analysis-9.9.jar", "asm-util-9.9.jar")
    cp_list = [str(p) for p in jars]
    for name in extra_names:
        cand = asm_dir / name
        if cand.exists() and str(cand) not in cp_list:
            cp_list.append(str(cand))
    # Fallback search for asm-analysis/asm-util if gradle lib lacks them
    if not any("asm-analysis" in p for p in cp_list) or not any("asm-util" in p for p in cp_list):
        search_root = Path(r"C:\oalgocraft\_build")
        for pat in ("asm-analysis-*.jar", "asm-util-*.jar"):
            for found in sorted(search_root.rglob(pat)):
                if str(found) not in cp_list:
                    cp_list.append(str(found))
                    break
    return os.pathsep.join(cp_list)


def check_or_apply_recipe(raw: bytes, apply: bool) -> tuple[str, bytes]:
    data = json.loads(raw.decode("utf-8"))
    result = data.get("result")
    if not isinstance(result, dict):
        raise RuntimeError(f"Unexpected chemical_turret_lighter recipe result: {result}")
    if result == EXPECTED_RECIPE_RESULT_NEW:
        return "PATCHED", raw
    if "nbt" not in result or result.get("id") != "createdieselgenerators:chemical_turret":
        raise RuntimeError(f"Unexpected chemical_turret_lighter recipe state: {result}")
    if not apply:
        return "UNPATCHED", raw
    data["result"] = EXPECTED_RECIPE_RESULT_NEW
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return "PATCHED", out


def compile_java_helper(wd: Path, asm_cp: str) -> Path:
    src = wd / "W4CreateSlice01Patcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return wd


def run_mode(jar_path: Path, mode: str) -> int:
    if not jar_path.exists():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    asm_cp = build_asm_cp()
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_create_s01_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in TARGET_CLASSES:
                if entry not in names:
                    print(f"ERROR: Missing target entry {entry} in {jar_path}", file=sys.stderr)
                    return 2
                (in_dir / Path(entry).name).write_bytes(zf.read(entry))
            if RECIPE_ENTRY not in names:
                print(f"ERROR: Missing target recipe {RECIPE_ENTRY} in {jar_path}", file=sys.stderr)
                return 2
            recipe_raw = zf.read(RECIPE_ENTRY)

        recipe_status, recipe_new = check_or_apply_recipe(recipe_raw, apply=(mode == "apply"))
        print(f"  {Path(RECIPE_ENTRY).name}: {recipe_status}")

        compile_java_helper(wd, asm_cp)
        proc = subprocess.run(
            [java, "-cp", asm_cp + os.pathsep + str(wd), "W4CreateSlice01Patcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        print(proc.stdout, end="")
        if proc.stderr:
            print(proc.stderr, end="", file=sys.stderr)

        if mode == "check":
            if proc.returncode != 0 or recipe_status != "PATCHED":
                print(f"STATUS: UNPATCHED ({jar_path.name})")
                return 1
            print(f"STATUS: PATCHED ({jar_path.name})")
            return 0

        if proc.returncode != 0:
            return proc.returncode

        replacements: dict[str, bytes] = {}
        for entry in TARGET_CLASSES:
            out_file = out_dir / Path(entry).name
            if out_file.exists():
                replacements[entry] = out_file.read_bytes()
        if recipe_new != recipe_raw:
            replacements[RECIPE_ENTRY] = recipe_new

        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
            verify_jar_structure(jar_path)
            print(f"APPLIED {len(replacements)} entries -> {jar_path.name} (sha256={sha256_file(jar_path)})")
        else:
            print(f"NO_CHANGES (already patched): {jar_path.name}")
        return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="w4_create_s01_st_") as td:
        wd = Path(td)
        c1 = wd / "c1.jar"
        c2 = wd / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        pre_rc = run_mode(c1, "check")
        print(f"PRE_CHECK_RC={pre_rc}")
        a1 = run_mode(c1, "apply")
        if a1 != 0:
            raise RuntimeError(f"apply1 failed: rc={a1}")
        sha1 = sha256_file(c1)

        post_rc = run_mode(c1, "check")
        if post_rc != 0:
            raise RuntimeError(f"post check failed: rc={post_rc}")

        a2 = run_mode(c1, "apply")
        if a2 != 0:
            raise RuntimeError(f"apply2 failed: rc={a2}")
        sha2 = sha256_file(c1)
        idem = sha1 == sha2

        b1 = run_mode(c2, "apply")
        if b1 != 0:
            raise RuntimeError(f"det apply failed: rc={b1}")
        sha_det = sha256_file(c2)
        det = sha1 == sha_det

        # Negative test: corrupt jar missing target class
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("dummy.txt", b"x")
        neg_rc = run_mode(neg, "check")
        neg_ok = neg_rc == 2

        testzip, bad_jij, dups = verify_jar_structure(c1)
        print(
            f"SELF_TEST pre_rc={pre_rc} post_rc={post_rc} IDEM={idem} DET={det} "
            f"NEG={neg_ok} (neg_rc={neg_rc}) testzip={testzip} dups={dups} bad_jij={bad_jij} sha={sha1}"
        )
        return 0 if (idem and det and neg_ok and post_rc == 0) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", type=Path)
    group.add_argument("--apply", type=Path)
    group.add_argument("--self-test", type=Path)
    args = parser.parse_args()

    if args.check:
        return run_mode(resolve_jar(args.check), "check")
    if args.apply:
        return run_mode(resolve_jar(args.apply), "apply")
    return self_test(resolve_jar(args.self_test))


if __name__ == "__main__":
    raise SystemExit(main())
