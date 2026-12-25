#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for VoiceChat-Suite-26.4.jar (Slice 8 rework).

Preserves prior p3g patch (SoundPhysics.evaluateEnvironment getLevelProxy()==null guard
+ oalgo$safeGetFluidState).

Fixes and optimizations:
1. de/maxhenkel/voicechat/gui/widgets/KeybindButton:
   - MC 26.4 SDL3 mouse bug fix: mouseClicked checked event.button() == 0 to cancel
     listening on left-click. On MC 26.4 SDL3 (MouseButtonInfo.isLeftMouse() == 1),
     left-click is 1, so left-clicking bound MOUSE_1 instead of cancelling. Fixed to == 1.
2. de/maxhenkel/voicechat/voice/common/NetworkMessage:
   - Eliminates per-UDP-packet reflection (Class.getDeclaredConstructor().newInstance())
     and linear entrySet() scan in getPacketType() by caching Constructor<?>[]/Map and
     reverse Class->Byte Map using a shared static empty Object[0] args array.
3. de/maxhenkel/voicechat/voice/client/AudioChannel:
   - writeToSpeaker: replaces level.getEntities(...).stream().findAny().orElse(null)
     with zero-alloc list.isEmpty() ? null : list.get(0).
4. de/maxhenkel/voicechat/voice/client/ClientVoicechat:
   - processSoundPacket: replaces 2-pass stream().filter().forEach() + entrySet().removeIf()
     under synchronized(audioChannels) with a single zero-alloc Iterator loop.
5. de/maxhenkel/voicechat/voice/server/Server:
   - getSender & getUnconnectedSender: replaces values().stream().filter().findAny().orElse(null)
     with zero-alloc Iterator loop.
6. de/maxhenkel/voicechat/voice/client/ClientPlayerStateManager:
   - getPlayerStates(boolean): replaces values().stream().filter().collect(toList())
     with zero-alloc ArrayList loop.
7. de/maxhenkel/voicechat/voice/client/speaker/ALSpeakerBase:
   - setPositionSync: reuses per-instance float[6] field instead of allocating new float[6]
     on every 20ms audio packet.
8. com/sonicether/soundphysics/world/ClonedClientLevel:
   - Adds flat O(1) ClonedLevelChunk[] grid (oalgo$grid, minCX, minCZ, side) indexed by
     (cx - minCX) * side + (cz - minCZ), eliminating per-lookup new ChunkPos(cx, cz) +
     HashMap.get in getChunk, getBlockState, getFluidState, and getBlockEntity (~2,700
     lookups per sound raycast). Keeps clonedLevelChunks populated for compatibility.
9. com/sonicether/soundphysics/world/ClonedLevelChunk:
   - Inlines getBlockState(BlockPos) and getFluidState(BlockPos) directly against
     sections[idx], eliminating per-lookup capturing Function lambda allocations.
10. com/sonicether/soundphysics/utils/RaycastUtils:
    - Skips fluidState.getShape(...).clip(...) when fluidState.isEmpty().
11. com/sonicether/soundphysics/SoundPhysics:
    - Guards Loggers.logDebug/logOcclusion/logEnvironment/logProfiling argument/varargs
      construction behind SoundPhysicsMod.CONFIG.{debug,occlusion,environment,performance}Logging.get()
      so Object[]/boxed primitives/getDescriptionId() are never allocated when logging is off.
12. com/sonicether/soundphysics/NeoForgeSoundPhysicsMod:
    - Removes redundant e.printStackTrace() in isClothConfigLoaded() (already logs via Loggers.log).
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\VoiceChat-Suite-26.4.jar")
MARKER_ENTRY = "META-INF/oalgo-v23-voicechat-rework-26.4.marker"
MARKER_VALUE = b"v23-voicechat-rework-1\n"

TARGETS = (
    "de/maxhenkel/voicechat/gui/widgets/KeybindButton.class",
    "de/maxhenkel/voicechat/voice/common/NetworkMessage.class",
    "de/maxhenkel/voicechat/voice/client/AudioChannel.class",
    "de/maxhenkel/voicechat/voice/client/ClientVoicechat.class",
    "de/maxhenkel/voicechat/voice/server/Server.class",
    "de/maxhenkel/voicechat/voice/client/ClientPlayerStateManager.class",
    "de/maxhenkel/voicechat/voice/client/speaker/ALSpeakerBase.class",
    "com/sonicether/soundphysics/world/ClonedClientLevel.class",
    "com/sonicether/soundphysics/world/ClonedLevelChunk.class",
    "com/sonicether/soundphysics/utils/RaycastUtils.class",
    "com/sonicether/soundphysics/SoundPhysics.class",
    "com/sonicether/soundphysics/NeoForgeSoundPhysicsMod.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchVoiceChatRework {
    static final String NM = "de/maxhenkel/voicechat/voice/common/NetworkMessage";
    static final String PKT = "de/maxhenkel/voicechat/voice/common/Packet";
    static final String AC = "de/maxhenkel/voicechat/voice/client/AudioChannel";
    static final String CVC = "de/maxhenkel/voicechat/voice/client/ClientVoicechat";
    static final String SRV = "de/maxhenkel/voicechat/voice/server/Server";
    static final String CC = "de/maxhenkel/voicechat/voice/server/ClientConnection";
    static final String CPSM = "de/maxhenkel/voicechat/voice/client/ClientPlayerStateManager";
    static final String PS = "de/maxhenkel/voicechat/voice/common/PlayerState";
    static final String SPK = "de/maxhenkel/voicechat/voice/client/speaker/ALSpeakerBase";
    static final String CCL = "com/sonicether/soundphysics/world/ClonedClientLevel";
    static final String CLC = "com/sonicether/soundphysics/world/ClonedLevelChunk";
    static final String RCU = "com/sonicether/soundphysics/utils/RaycastUtils";
    static final String SP = "com/sonicether/soundphysics/SoundPhysics";
    static final String SPM = "com/sonicether/soundphysics/SoundPhysicsMod";
    static final String SPC = "com/sonicether/soundphysics/config/SoundPhysicsConfig";
    static final String CE = "de/maxhenkel/sound_physics_remastered/configbuilder/entry/ConfigEntry";
    static final String LOGGERS = "com/sonicether/soundphysics/Loggers";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String CP = "net/minecraft/world/level/ChunkPos";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String FS = "net/minecraft/world/level/material/FluidState";
    static final String LCS = "net/minecraft/world/level/chunk/LevelChunkSection";
    static final String BLOCKS = "net/minecraft/world/level/block/Blocks";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String FLUIDS = "net/minecraft/world/level/material/Fluids";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String BE = "net/minecraft/world/level/block/entity/BlockEntity";

    static void verifyClass(byte[] bytes, String name) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + mn.name + mn.desc, e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    // 1. KeybindButton SDL3 left-click fix (0 -> 1)
    static boolean patchKeybindButton(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("net/minecraft/client/input/MouseButtonEvent")
                && ((MethodInsnNode) n).name.equals("button")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof JumpInsnNode && nxt.getOpcode() == Opcodes.IFNE) {
                    LabelNode target = ((JumpInsnNode) nxt).label;
                    mn.instructions.insertBefore(nxt, new InsnNode(Opcodes.ICONST_1));
                    ((JumpInsnNode) nxt).setOpcode(Opcodes.IF_ICMPNE);
                    ((JumpInsnNode) nxt).label = target;
                    return true;
                }
                if (nxt != null && nxt.getOpcode() == Opcodes.ICONST_1) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("Could not find MouseButtonEvent.button() IFNE in KeybindButton.mouseClicked");
    }

    // 2. NetworkMessage cached Constructor & reverse Class->Byte map
    static boolean patchNetworkMessage(ClassNode cn) {
        boolean changed = false;
        if (!hasField(cn, "oalgo$ctorCache")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$ctorCache", "Ljava/util/Map;", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$typeCache", "Ljava/util/Map;", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$cacheSize", "I", null, Integer.valueOf(-1)));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;", null, null));
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            AbstractInsnNode ret = clinit.instructions.getLast();
            while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
            InsnList init = new InsnList();
            init.add(new InsnNode(Opcodes.ICONST_0));
            init.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, NM, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            init.add(new InsnNode(Opcodes.ICONST_M1));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, NM, "oalgo$cacheSize", "I"));
            clinit.instructions.insertBefore(ret, init);
            changed = true;
        }

        // oalgo$ensureCaches()V - rebuilds maps only if packetRegistry.size() changed
        if (!hasMethod(cn, "oalgo$ensureCaches", "()V")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED, "oalgo$ensureCaches", "()V", null, null);
            InsnList il = new InsnList();
            LabelNode rebuild = new LabelNode();
            LabelNode loop = new LabelNode();
            LabelNode done = new LabelNode();
            LabelNode catchEx = new LabelNode();
            LabelNode afterCtor = new LabelNode();
            // locals: 0=size, 1=ctorMap, 2=typeMap, 3=it, 4=entry, 5=id, 6=cls
            Object[] fLoop = new Object[]{Opcodes.INTEGER, "java/util/HashMap", "java/util/HashMap", "java/util/Iterator"};
            Object[] fEntry = new Object[]{Opcodes.INTEGER, "java/util/HashMap", "java/util/HashMap", "java/util/Iterator", "java/util/Map$Entry", "java/lang/Byte", "java/lang/Class"};
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "packetRegistry", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$ctorCache", "Ljava/util/Map;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, rebuild));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$typeCache", "Ljava/util/Map;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, rebuild));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$cacheSize", "I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, rebuild));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(rebuild);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.IMUL));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "packetRegistry", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Byte"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Class"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            il.add(tryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredConstructor", "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(tryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, afterCtor));
            il.add(catchEx);
            il.add(new FrameNode(Opcodes.F_NEW, fEntry.length, fEntry, 1, new Object[]{"java/lang/NoSuchMethodException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(afterCtor);
            il.add(new FrameNode(Opcodes.F_NEW, fEntry.length, fEntry, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));

            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, NM, "oalgo$ctorCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, NM, "oalgo$typeCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, NM, "oalgo$cacheSize", "I"));
            il.add(new InsnNode(Opcodes.RETURN));
            m.instructions = il;
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchEx, "java/lang/NoSuchMethodException"));
            cn.methods.add(m);
            changed = true;
        }

        // Helper oalgo$newPacket(byte, Class)Packet
        String npDesc = "(BLjava/lang/Class;)L" + PKT + ";";
        if (!hasMethod(cn, "oalgo$newPacket", npDesc)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$newPacket", npDesc, null,
                new String[]{"java/lang/InstantiationException", "java/lang/IllegalAccessException", "java/lang/NoSuchMethodException", "java/lang/reflect/InvocationTargetException"});
            InsnList il = new InsnList();
            LabelNode miss = new LabelNode();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NM, "oalgo$ensureCaches", "()V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$ctorCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Byte", "valueOf", "(B)Ljava/lang/Byte;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Constructor"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance", "([Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PKT));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.INTEGER, "java/lang/Class", "java/lang/reflect/Constructor"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredConstructor", "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$EMPTY_ARGS", "[Ljava/lang/Object;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance", "([Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PKT));
            il.add(new InsnNode(Opcodes.ARETURN));
            m.instructions = il;
            cn.methods.add(m);
            changed = true;
        }

        // Replace readFromBytes reflection block
        MethodNode rfb = findMethod(cn, "readFromBytes", "(Ljava/net/SocketAddress;Lde/maxhenkel/voicechat/voice/common/Secret;[BJ)L" + NM + ";");
        for (AbstractInsnNode n = rfb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 8) {
                AbstractInsnNode p = n;
                boolean matched = false;
                AbstractInsnNode end = null;
                for (AbstractInsnNode s = n.getNext(); s != null; s = s.getNext()) {
                    if (s instanceof MethodInsnNode && ((MethodInsnNode) s).owner.equals("java/lang/reflect/Constructor") && ((MethodInsnNode) s).name.equals("newInstance")) {
                        AbstractInsnNode cc = nextReal(s);
                        if (cc instanceof TypeInsnNode && cc.getOpcode() == Opcodes.CHECKCAST && ((TypeInsnNode) cc).desc.equals(PKT)) {
                            matched = true;
                            end = cc;
                            break;
                        }
                    }
                    if (s.getOpcode() == Opcodes.ASTORE || s.getOpcode() == Opcodes.RETURN) break;
                }
                if (matched) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ILOAD, 7));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NM, "oalgo$newPacket", npDesc, false));
                    AbstractInsnNode cur = p;
                    while (cur != end) {
                        AbstractInsnNode nxt = cur.getNext();
                        rfb.instructions.remove(cur);
                        cur = nxt;
                    }
                    rfb.instructions.insertBefore(end, repl);
                    rfb.instructions.remove(end);
                    changed = true;
                    break;
                }
            }
        }

        // Replace getPacketType(Packet) linear scan with O(1) map lookup
        MethodNode gpt = findMethod(cn, "getPacketType", "(L" + PKT + ";)B");
        boolean gptScans = false;
        for (AbstractInsnNode n = gpt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("entrySet")) {
                gptScans = true;
                break;
            }
        }
        if (gptScans) {
            InsnList il = new InsnList();
            LabelNode miss = new LabelNode();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NM, "oalgo$ensureCaches", "()V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, NM, "oalgo$typeCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Byte"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Byte", "byteValue", "()B", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(miss);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{PKT, "java/lang/Byte"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new InsnNode(Opcodes.IRETURN));
            gpt.instructions = il;
            gpt.tryCatchBlocks.clear();
            gpt.localVariables = null;
            changed = true;
        }
        return changed;
    }

    // 3. AudioChannel.writeToSpeaker: replace .stream().findAny().orElse(null) with first element check
    static boolean patchAudioChannel(ClassNode cn) {
        MethodNode mn = findMethod(cn, "writeToSpeaker", "(Lde/maxhenkel/voicechat/voice/common/SoundPacket;[S)V");
        if (!hasMethod(cn, "oalgo$firstOrNull", "(Ljava/util/List;)Ljava/lang/Object;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$firstOrNull", "(Ljava/util/List;)Ljava/lang/Object;", null, null);
            InsnList il = new InsnList();
            LabelNode empty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, empty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(empty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.instructions = il;
            cn.methods.add(h);
        }
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/util/List") && ((MethodInsnNode) n).name.equals("stream")) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = (n1 != null) ? nextReal(n1) : null;
                AbstractInsnNode n3 = (n2 != null) ? nextReal(n2) : null;
                if (n1 instanceof MethodInsnNode && ((MethodInsnNode) n1).name.equals("findAny")
                    && n2 != null && n2.getOpcode() == Opcodes.ACONST_NULL
                    && n3 instanceof MethodInsnNode && ((MethodInsnNode) n3).name.equals("orElse")) {
                    mn.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, AC, "oalgo$firstOrNull", "(Ljava/util/List;)Ljava/lang/Object;", false));
                    mn.instructions.remove(n);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    changed = true;
                }
            }
        }
        return changed;
    }

    // 4. ClientVoicechat.processSoundPacket: single zero-alloc Iterator cleanup loop
    static boolean patchClientVoicechat(ClassNode cn) {
        MethodNode mn = findMethod(cn, "processSoundPacket", "(Lde/maxhenkel/voicechat/voice/common/SoundPacket;)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode && ((FieldInsnNode) n).name.equals("audioChannels")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode && ((MethodInsnNode) nxt).name.equals("values")) {
                    AbstractInsnNode nxt2 = nextReal(nxt);
                    if (nxt2 instanceof MethodInsnNode && ((MethodInsnNode) nxt2).name.equals("stream")) {
                        // Preceding ALOAD 0 is start
                        AbstractInsnNode prev = n.getPrevious();
                        while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                        start = prev;
                    }
                }
            } else if (start != null && n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("removeIf")) {
                AbstractInsnNode pop = nextReal(n);
                if (pop != null && pop.getOpcode() == Opcodes.POP) {
                    end = pop;
                    break;
                }
            }
        }
        if (start == null || end == null) return false;

        if (!hasMethod(cn, "oalgo$pruneChannels", "(Ljava/util/Map;)V")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$pruneChannels", "(Ljava/util/Map;)V", null, null);
            InsnList il = new InsnList();
            LabelNode loop = new LabelNode();
            LabelNode done = new LabelNode();
            LabelNode next = new LabelNode();
            // locals: 0=map, 1=it, 2=ch
            Object[] f = new Object[]{"java/util/Map", "java/util/Iterator"};
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, AC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AC, "canKill", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AC, "closeAndKill", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            h.instructions = il;
            cn.methods.add(h);
        }

        AbstractInsnNode cur = start;
        while (cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new FieldInsnNode(Opcodes.GETFIELD, CVC, "audioChannels", "Ljava/util/Map;"));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CVC, "oalgo$pruneChannels", "(Ljava/util/Map;)V", false));
        mn.instructions.insertBefore(end, repl);
        mn.instructions.remove(end);
        return true;
    }

    // 5. Server.getSender & getUnconnectedSender zero-alloc loops
    static boolean patchServer(ClassNode cn) {
        boolean changed = false;
        String[][] targets = {
            {"getSender", "connections"},
            {"getUnconnectedSender", "unCheckedConnections"}
        };
        for (String[] t : targets) {
            MethodNode mn = findMethod(cn, t[0], "(L" + NM + ";)L" + CC + ";");
            boolean usesStream = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("stream")) {
                    usesStream = true;
                    break;
                }
            }
            if (!usesStream) continue;
            InsnList il = new InsnList();
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode notFound = new LabelNode();
            // locals: 0=this, 1=msg, 2=addr, 3=it, 4=c
            Object[] f = new Object[]{SRV, NM, "java/net/SocketAddress", "java/util/Iterator"};
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NM, "getAddress", "()Ljava/net/SocketAddress;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SRV, t[1], "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notFound));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, CC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CC, "getAddress", "()Ljava/net/SocketAddress;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(notFound);
            il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            mn.instructions = il;
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            changed = true;
        }
        return changed;
    }

    // 6. ClientPlayerStateManager.getPlayerStates(boolean) zero-alloc loop
    static boolean patchPlayerStateManager(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getPlayerStates", "(Z)Ljava/util/List;");
        boolean usesStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("stream")) {
                usesStream = true;
                break;
            }
        }
        if (!usesStream) return false;
        InsnList il = new InsnList();
        LabelNode filtered = new LabelNode();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode done = new LabelNode();
        // locals: 0=this, 1=includeSelf, 2=out, 3=ownId, 4=it, 5=st
        Object[] f = new Object[]{CPSM, Opcodes.INTEGER, "java/util/ArrayList", "java/util/UUID", "java/util/Iterator"};
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, filtered));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CPSM, "states", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(filtered);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CPSM, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CPSM, "states", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CPSM, "getOwnID", "()Ljava/util/UUID;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CPSM, "states", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PS));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PS, "getUuid", "()Ljava/util/UUID;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/UUID", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, f.length, f, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return true;
    }

    // 7. ALSpeakerBase.setPositionSync: reuse float[6] instance field
    static boolean patchALSpeakerBase(ClassNode cn) {
        boolean changed = false;
        if (!hasField(cn, "oalgo$orientation")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$orientation", "[F", null, null));
            for (MethodNode mn : cn.methods) {
                if (mn.name.equals("<init>")) {
                    // Only inject into constructors that call super (not this(...))
                    boolean callsThis = false;
                    AbstractInsnNode afterSuper = null;
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode && n.getOpcode() == Opcodes.INVOKESPECIAL && ((MethodInsnNode) n).name.equals("<init>")) {
                            if (((MethodInsnNode) n).owner.equals(SPK)) callsThis = true;
                            afterSuper = n;
                            break;
                        }
                    }
                    if (!callsThis && afterSuper != null) {
                        InsnList init = new InsnList();
                        init.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        init.add(new IntInsnNode(Opcodes.BIPUSH, 6));
                        init.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_FLOAT));
                        init.add(new FieldInsnNode(Opcodes.PUTFIELD, SPK, "oalgo$orientation", "[F"));
                        mn.instructions.insert(afterSuper, init);
                    }
                }
            }
            changed = true;
        }
        MethodNode sps = findMethod(cn, "setPositionSync", "(Lnet/minecraft/world/phys/Vec3;F)V");
        for (AbstractInsnNode n = sps.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.NEWARRAY && ((IntInsnNode) n).operand == Opcodes.T_FLOAT) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev instanceof IntInsnNode && prev.getOpcode() == Opcodes.BIPUSH && ((IntInsnNode) prev).operand == 6) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new FieldInsnNode(Opcodes.GETFIELD, SPK, "oalgo$orientation", "[F"));
                    sps.instructions.insertBefore(prev, repl);
                    sps.instructions.remove(prev);
                    sps.instructions.remove(n);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    // 8. ClonedClientLevel: O(1) flat ClonedLevelChunk[] grid (no new ChunkPos / HashMap.get on lookup)
    static boolean patchClonedClientLevel(ClassNode cn) {
        if (hasField(cn, "oalgo$grid")) return false;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$grid", "[L" + CLC + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$minCX", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$minCZ", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$side", "I", null, null));

        // Add helper oalgo$getChunkFast(int cx, int cz)ClonedLevelChunk
        MethodNode gcf = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$getChunkFast", "(II)L" + CLC + ";", null, null);
        InsnList gil = new InsnList();
        LabelNode oob = new LabelNode();
        // locals: 0=this, 1=cx, 2=cz, 3=dx, 4=dz, 5=side
        gil.add(new VarInsnNode(Opcodes.ILOAD, 1));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new FieldInsnNode(Opcodes.GETFIELD, CCL, "oalgo$minCX", "I"));
        gil.add(new InsnNode(Opcodes.ISUB));
        gil.add(new VarInsnNode(Opcodes.ISTORE, 3));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 2));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new FieldInsnNode(Opcodes.GETFIELD, CCL, "oalgo$minCZ", "I"));
        gil.add(new InsnNode(Opcodes.ISUB));
        gil.add(new VarInsnNode(Opcodes.ISTORE, 4));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new FieldInsnNode(Opcodes.GETFIELD, CCL, "oalgo$side", "I"));
        gil.add(new VarInsnNode(Opcodes.ISTORE, 5));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new JumpInsnNode(Opcodes.IFLT, oob));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        gil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, oob));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 4));
        gil.add(new JumpInsnNode(Opcodes.IFLT, oob));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 4));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        gil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, oob));
        gil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gil.add(new FieldInsnNode(Opcodes.GETFIELD, CCL, "oalgo$grid", "[L" + CLC + ";"));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 3));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 5));
        gil.add(new InsnNode(Opcodes.IMUL));
        gil.add(new VarInsnNode(Opcodes.ILOAD, 4));
        gil.add(new InsnNode(Opcodes.IADD));
        gil.add(new InsnNode(Opcodes.AALOAD));
        gil.add(new InsnNode(Opcodes.ARETURN));
        gil.add(oob);
        gil.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{CCL, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        gil.add(new InsnNode(Opcodes.ACONST_NULL));
        gil.add(new InsnNode(Opcodes.ARETURN));
        gcf.instructions = gil;
        cn.methods.add(gcf);

        // Populate grid inside <init>(ClientLevel, BlockPos, long, int) right before RETURN
        // Original locals in <init>: 0=this, 1=level, 2=origin, 3-4=tick, 5=range, 8=map, 9=centerChunkPos
        MethodNode ctor = findMethod(cn, "<init>", "(Lnet/minecraft/client/multiplayer/ClientLevel;L" + BP + ";JI)V");
        AbstractInsnNode ret = ctor.instructions.getLast();
        while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
        InsnList popGrid = new InsnList();
        LabelNode gLoop = new LabelNode();
        LabelNode gDone = new LabelNode();
        LabelNode gNext = new LabelNode();
        // locals used after RETURN position: 10=side, 11=minCX, 12=minCZ, 13=grid, 14=it, 15=e, 16=cp, 17=dx, 18=dz
        Object[] fGL = new Object[]{CCL, "net/minecraft/client/multiplayer/ClientLevel", BP, Opcodes.LONG, Opcodes.INTEGER, "net/minecraft/client/multiplayer/ClientChunkCache", "com/sonicether/soundphysics/world/ClonedLevelHeightAccessor", "java/util/HashMap", CP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + CLC + ";", "java/util/Iterator"};
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 5));
        popGrid.add(new InsnNode(Opcodes.ICONST_0));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        popGrid.add(new InsnNode(Opcodes.ICONST_2));
        popGrid.add(new InsnNode(Opcodes.IMUL));
        popGrid.add(new VarInsnNode(Opcodes.ISTORE, 10)); // side = max(0, range) * 2
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 9));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "x", "()I", false));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 5));
        popGrid.add(new InsnNode(Opcodes.ISUB));
        popGrid.add(new VarInsnNode(Opcodes.ISTORE, 11)); // minCX
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 9));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "z", "()I", false));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 5));
        popGrid.add(new InsnNode(Opcodes.ISUB));
        popGrid.add(new VarInsnNode(Opcodes.ISTORE, 12)); // minCZ
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 10));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 10));
        popGrid.add(new InsnNode(Opcodes.IMUL));
        popGrid.add(new TypeInsnNode(Opcodes.ANEWARRAY, CLC));
        popGrid.add(new VarInsnNode(Opcodes.ASTORE, 13)); // grid
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 8));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "entrySet", "()Ljava/util/Set;", false));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        popGrid.add(new VarInsnNode(Opcodes.ASTORE, 14));
        popGrid.add(gLoop);
        popGrid.add(new FrameNode(Opcodes.F_NEW, fGL.length, fGL, 0, new Object[]{}));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 14));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        popGrid.add(new JumpInsnNode(Opcodes.IFEQ, gDone));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 14));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        popGrid.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        popGrid.add(new VarInsnNode(Opcodes.ASTORE, 15));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 15));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        popGrid.add(new TypeInsnNode(Opcodes.CHECKCAST, CP));
        popGrid.add(new VarInsnNode(Opcodes.ASTORE, 16));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 16));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "x", "()I", false));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 11));
        popGrid.add(new InsnNode(Opcodes.ISUB));
        popGrid.add(new VarInsnNode(Opcodes.ISTORE, 17));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 16));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "z", "()I", false));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 12));
        popGrid.add(new InsnNode(Opcodes.ISUB));
        popGrid.add(new VarInsnNode(Opcodes.ISTORE, 18));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 17));
        popGrid.add(new JumpInsnNode(Opcodes.IFLT, gNext));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 17));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 10));
        popGrid.add(new JumpInsnNode(Opcodes.IF_ICMPGE, gNext));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 18));
        popGrid.add(new JumpInsnNode(Opcodes.IFLT, gNext));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 18));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 10));
        popGrid.add(new JumpInsnNode(Opcodes.IF_ICMPGE, gNext));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 13));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 17));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 10));
        popGrid.add(new InsnNode(Opcodes.IMUL));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 18));
        popGrid.add(new InsnNode(Opcodes.IADD));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 15));
        popGrid.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        popGrid.add(new TypeInsnNode(Opcodes.CHECKCAST, CLC));
        popGrid.add(new InsnNode(Opcodes.AASTORE));
        popGrid.add(gNext);
        popGrid.add(new FrameNode(Opcodes.F_NEW, fGL.length, fGL, 0, new Object[]{}));
        popGrid.add(new JumpInsnNode(Opcodes.GOTO, gLoop));
        popGrid.add(gDone);
        popGrid.add(new FrameNode(Opcodes.F_NEW, fGL.length, fGL, 0, new Object[]{}));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 0));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 13));
        popGrid.add(new FieldInsnNode(Opcodes.PUTFIELD, CCL, "oalgo$grid", "[L" + CLC + ";"));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 0));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 11));
        popGrid.add(new FieldInsnNode(Opcodes.PUTFIELD, CCL, "oalgo$minCX", "I"));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 0));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 12));
        popGrid.add(new FieldInsnNode(Opcodes.PUTFIELD, CCL, "oalgo$minCZ", "I"));
        popGrid.add(new VarInsnNode(Opcodes.ALOAD, 0));
        popGrid.add(new VarInsnNode(Opcodes.ILOAD, 10));
        popGrid.add(new FieldInsnNode(Opcodes.PUTFIELD, CCL, "oalgo$side", "I"));
        ctor.instructions.insertBefore(ret, popGrid);

        // Rewrite getChunk(II)
        MethodNode gc = findMethod(cn, "getChunk", "(II)L" + CLC + ";");
        InsnList gcIl = new InsnList();
        gcIl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gcIl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        gcIl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        gcIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCL, "oalgo$getChunkFast", "(II)L" + CLC + ";", false));
        gcIl.add(new InsnNode(Opcodes.ARETURN));
        gc.instructions = gcIl;
        gc.tryCatchBlocks.clear();
        gc.localVariables = null;

        // Rewrite getBlockState(BlockPos)
        MethodNode gbs = findMethod(cn, "getBlockState", "(L" + BP + ";)L" + BS + ";");
        InsnList gbsIl = new InsnList();
        LabelNode gbsOk = new LabelNode();
        LabelNode gbsMiss = new LabelNode();
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCL, "isOutsideBuildHeight", "(L" + BP + ";)Z", false));
        gbsIl.add(new JumpInsnNode(Opcodes.IFNE, gbsMiss));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        gbsIl.add(new InsnNode(Opcodes.ICONST_4));
        gbsIl.add(new InsnNode(Opcodes.ISHR));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        gbsIl.add(new InsnNode(Opcodes.ICONST_4));
        gbsIl.add(new InsnNode(Opcodes.ISHR));
        gbsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCL, "oalgo$getChunkFast", "(II)L" + CLC + ";", false));
        gbsIl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbsIl.add(new JumpInsnNode(Opcodes.IFNULL, gbsMiss));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLC, "getBlockState", "(L" + BP + ";)L" + BS + ";", false));
        gbsIl.add(new InsnNode(Opcodes.ARETURN));
        gbsIl.add(gbsMiss);
        gbsIl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CCL, BP}, 0, new Object[]{}));
        gbsIl.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "VOID_AIR", "L" + BLOCK + ";"));
        gbsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BS + ";", false));
        gbsIl.add(new InsnNode(Opcodes.ARETURN));
        gbs.instructions = gbsIl;
        gbs.tryCatchBlocks.clear();
        gbs.localVariables = null;

        // Rewrite getFluidState(BlockPos)
        MethodNode gfs = findMethod(cn, "getFluidState", "(L" + BP + ";)L" + FS + ";");
        InsnList gfsIl = new InsnList();
        LabelNode gfsMiss = new LabelNode();
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gfsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCL, "isOutsideBuildHeight", "(L" + BP + ";)Z", false));
        gfsIl.add(new JumpInsnNode(Opcodes.IFNE, gfsMiss));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gfsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        gfsIl.add(new InsnNode(Opcodes.ICONST_4));
        gfsIl.add(new InsnNode(Opcodes.ISHR));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gfsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        gfsIl.add(new InsnNode(Opcodes.ICONST_4));
        gfsIl.add(new InsnNode(Opcodes.ISHR));
        gfsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCL, "oalgo$getChunkFast", "(II)L" + CLC + ";", false));
        gfsIl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gfsIl.add(new JumpInsnNode(Opcodes.IFNULL, gfsMiss));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gfsIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gfsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLC, "getFluidState", "(L" + BP + ";)L" + FS + ";", false));
        gfsIl.add(new InsnNode(Opcodes.ARETURN));
        gfsIl.add(gfsMiss);
        gfsIl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CCL, BP}, 0, new Object[]{}));
        gfsIl.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";"));
        gfsIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FS + ";", false));
        gfsIl.add(new InsnNode(Opcodes.ARETURN));
        gfs.instructions = gfsIl;
        gfs.tryCatchBlocks.clear();
        gfs.localVariables = null;

        // Rewrite getBlockEntity(BlockPos)
        MethodNode gbe = findMethod(cn, "getBlockEntity", "(L" + BP + ";)L" + BE + ";");
        InsnList gbeIl = new InsnList();
        LabelNode gbeMiss = new LabelNode();
        gbeIl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbeIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbeIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
        gbeIl.add(new InsnNode(Opcodes.ICONST_4));
        gbeIl.add(new InsnNode(Opcodes.ISHR));
        gbeIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbeIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
        gbeIl.add(new InsnNode(Opcodes.ICONST_4));
        gbeIl.add(new InsnNode(Opcodes.ISHR));
        gbeIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CCL, "oalgo$getChunkFast", "(II)L" + CLC + ";", false));
        gbeIl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gbeIl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbeIl.add(new JumpInsnNode(Opcodes.IFNULL, gbeMiss));
        gbeIl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gbeIl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbeIl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLC, "getBlockEntity", "(L" + BP + ";)L" + BE + ";", false));
        gbeIl.add(new InsnNode(Opcodes.ARETURN));
        gbeIl.add(gbeMiss);
        gbeIl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CCL, BP}, 0, new Object[]{}));
        gbeIl.add(new InsnNode(Opcodes.ACONST_NULL));
        gbeIl.add(new InsnNode(Opcodes.ARETURN));
        gbe.instructions = gbeIl;
        gbe.tryCatchBlocks.clear();
        gbe.localVariables = null;
        return true;
    }

    // 9. ClonedLevelChunk: inline getBlockState & getFluidState (zero capturing Function lambdas)
    static boolean patchClonedLevelChunk(ClassNode cn) {
        boolean changed = false;
        MethodNode gbs = findMethod(cn, "getBlockState", "(L" + BP + ";)L" + BS + ";");
        boolean hasIndy = false;
        for (AbstractInsnNode n = gbs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEDYNAMIC) { hasIndy = true; break; }
        }
        if (hasIndy) {
            InsnList il = new InsnList();
            LabelNode air = new LabelNode();
            // locals: 0=this, 1=pos, 2=idx, 3=sec
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLC, "getSectionIndex", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFLT, air));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLC, "sections", "[L" + LCS + ";"));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, air));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLC, "sections", "[L" + LCS + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, air));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LCS, "hasOnlyAir", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, air));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LCS, "getBlockState", "(III)L" + BS + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(air);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CLC, BP}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLOCKS, "AIR", "L" + BLOCK + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK, "defaultBlockState", "()L" + BS + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            gbs.instructions = il;
            gbs.tryCatchBlocks.clear();
            gbs.localVariables = null;
            changed = true;
        }

        MethodNode gfs = findMethod(cn, "getFluidState", "(L" + BP + ";)L" + FS + ";");
        hasIndy = false;
        for (AbstractInsnNode n = gfs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEDYNAMIC) { hasIndy = true; break; }
        }
        if (hasIndy) {
            InsnList il = new InsnList();
            LabelNode empty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLC, "getSectionIndex", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFLT, empty));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLC, "sections", "[L" + LCS + ";"));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, empty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, CLC, "sections", "[L" + LCS + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, empty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LCS, "hasOnlyAir", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, empty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getX", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getY", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "getZ", "()I", false));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LCS, "getFluidState", "(III)L" + FS + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(empty);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{CLC, BP}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FS + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            gfs.instructions = il;
            gfs.tryCatchBlocks.clear();
            gfs.localVariables = null;
            changed = true;
        }
        return changed;
    }

    // 10. RaycastUtils: skip fluidState.getShape().clip when fluidState.isEmpty()
    static boolean patchRaycastUtils(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$rayCast$")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals(FS) && ((MethodInsnNode) n).name.equals("getShape")) {
                    // Check if already guarded
                    AbstractInsnNode prevAload = n.getPrevious();
                    int fluidVar = -1;
                    int steps = 0;
                    while (prevAload != null && steps < 6) {
                        if (prevAload instanceof VarInsnNode && prevAload.getOpcode() == Opcodes.ALOAD) {
                            fluidVar = ((VarInsnNode) prevAload).var;
                        }
                        if (prevAload instanceof MethodInsnNode && ((MethodInsnNode) prevAload).name.equals("isEmpty")) {
                            return false;
                        }
                        prevAload = prevAload.getPrevious();
                        steps++;
                    }
                    // Find ASTORE 9 (BlockHitResult) right before ALOAD 7 (fluidState)
                    AbstractInsnNode astore9 = n;
                    while (astore9 != null && !(astore9 instanceof VarInsnNode && astore9.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) astore9).var == 9)) {
                        astore9 = astore9.getPrevious();
                    }
                    if (astore9 == null) throw new IllegalStateException("Could not find ASTORE 9 in " + mn.name);
                    // Only inject when we have the exact FrameNode locals or build them from method desc
                    // lambda$rayCast$0(BlockPos, BlockGetter, Vec3, Vec3, BlockPos) -> BlockHitResult
                    // 0=ignore, 1=level, 2=from, 3=to, 4=?, 5=pos, 6=blockState, 7=fluidState, 8=blockShape, 9=blockHit
                    Type[] args = Type.getArgumentTypes(mn.desc);
                    List<Object> locals = new ArrayList<>();
                    for (Type t : args) locals.add(t.getInternalName());
                    // Wait: verify locals count matches up to slot 9 (BlockPos=5, BS=6, FS=7, VoxelShape=8, BlockHitResult=9)
                    if (args.length == 5) {
                        locals.add(BS);
                        locals.add(FS);
                        locals.add("net/minecraft/world/phys/shapes/VoxelShape");
                        locals.add("net/minecraft/world/phys/BlockHitResult");
                    } else {
                        continue;
                    }
                    LabelNode notEmpty = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
                    guard.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
                    guard.add(new VarInsnNode(Opcodes.ALOAD, 9));
                    guard.add(new InsnNode(Opcodes.ARETURN));
                    guard.add(notEmpty);
                    guard.add(new FrameNode(Opcodes.F_NEW, locals.size(), locals.toArray(new Object[0]), 0, new Object[]{}));
                    mn.instructions.insert(astore9, guard);
                    return true;
                }
            }
        }
        return false;
    }

    // 11. SoundPhysics: guard Loggers.logDebug/logOcclusion/logEnvironment/logProfiling allocations
    static String flagForLogger(String methodName) {
        switch (methodName) {
            case "logDebug": return "debugLogging";
            case "logOcclusion": return "occlusionLogging";
            case "logEnvironment": return "environmentLogging";
            case "logProfiling": return "performanceLogging";
            default: return null;
        }
    }

    static boolean patchSoundPhysics(ClassNode cn) {
        boolean changed = false;
        // Add tiny static boolean helpers so guards are 1 INVOKESTATIC instruction and null-safe!
        String[] flags = {"debugLogging", "occlusionLogging", "environmentLogging", "performanceLogging"};
        for (String fl : flags) {
            String hn = "oalgo$" + fl;
            if (!hasMethod(cn, hn, "()Z")) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hn, "()Z", null, null);
                InsnList il = new InsnList();
                LabelNode retFalse = new LabelNode();
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, SPM, "CONFIG", "L" + SPC + ";"));
                il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, SPM, "CONFIG", "L" + SPC + ";"));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, SPC, fl, "L" + CE + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CE, "get", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(retFalse);
                il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[]{}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                h.instructions = il;
                cn.methods.add(h);
                changed = true;
            }
        }

        // Guard every simple LDC -> ... -> Loggers.log*(String, Object[]) block with no intervening labels/stores/jumps
        // Use Analyzer<BasicValue> to verify start stack == 0 and exact locals snapshot from prior FrameNode + verified safe ops
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("oalgo$")) continue;
            // Collect exact frames using a clean pass with Analyzer<BasicValue> for stack depth only
            Frame<BasicValue>[] frames;
            try {
                frames = new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                continue;
            }
            AbstractInsnNode[] arr = mn.instructions.toArray();
            // Track exact locals only across verified F_NEW frames (or method start)
            Object[] curLocals = null;
            boolean localsValid = false;
            List<int[]> wraps = new ArrayList<>();
            List<String> wrapHelpers = new ArrayList<>();
            List<Object[]> wrapLocals = new ArrayList<>();

            // Seed initial locals if static and we want entry block
            curLocals = initialLocals(cn.name, mn);
            localsValid = (curLocals != null);

            for (int i = 0; i < arr.length; i++) {
                AbstractInsnNode insn = arr[i];
                if (insn instanceof FrameNode) {
                    FrameNode fn = (FrameNode) insn;
                    if (fn.type == Opcodes.F_NEW || fn.type == Opcodes.F_FULL) {
                        curLocals = expandFrameLocals(fn.local);
                        localsValid = (curLocals != null);
                    } else {
                        localsValid = false;
                    }
                    continue;
                }
                if (insn instanceof VarInsnNode && isStore(insn.getOpcode())) {
                    localsValid = false;
                }
                if (insn instanceof MethodInsnNode) {
                    MethodInsnNode mi = (MethodInsnNode) insn;
                    if (mi.owner.equals(LOGGERS) && mi.desc.equals("(Ljava/lang/String;[Ljava/lang/Object;)V")) {
                        String fl = flagForLogger(mi.name);
                        if (fl == null || !localsValid) continue;
                        // Walk backwards to find the matching LDC whose stack depth == 0 and no label/jump/store inside
                        if (frames[i] == null) continue;
                        int start = -1;
                        boolean alreadyGuarded = false;
                        for (int j = i - 1; j >= 0; j--) {
                            AbstractInsnNode p = arr[j];
                            if (p instanceof LabelNode || p instanceof FrameNode || p instanceof JumpInsnNode) {
                                // Check if previous real instruction was our guard
                                break;
                            }
                            if (p instanceof VarInsnNode && isStore(p.getOpcode())) break;
                            if (p instanceof MethodInsnNode && ((MethodInsnNode) p).owner.equals(cn.name) && ((MethodInsnNode) p).name.equals("oalgo$" + fl)) {
                                alreadyGuarded = true;
                                break;
                            }
                            if (p instanceof LdcInsnNode && ((LdcInsnNode) p).cst instanceof String && frames[j] != null && frames[j].getStackSize() == 0) {
                                // Confirm stack returns to 0 after mi
                                if (i + 1 < arr.length && frames[i + 1] != null && frames[i + 1].getStackSize() == 0) {
                                    start = j;
                                }
                                break;
                            }
                        }
                        if (alreadyGuarded || start < 0) continue;
                        // Check idempotency: look just before start for INVOKESTATIC oalgo$<fl>; IFEQ <skip>
                        int prev = start - 1;
                        while (prev >= 0 && arr[prev].getOpcode() < 0) prev--;
                        if (prev >= 1 && arr[prev] instanceof JumpInsnNode && arr[prev].getOpcode() == Opcodes.IFEQ) {
                            int prev2 = prev - 1;
                            while (prev2 >= 0 && arr[prev2].getOpcode() < 0) prev2--;
                            if (prev2 >= 0 && arr[prev2] instanceof MethodInsnNode && ((MethodInsnNode) arr[prev2]).name.equals("oalgo$" + fl)) {
                                continue;
                            }
                        }
                        wraps.add(new int[]{start, i});
                        wrapHelpers.add("oalgo$" + fl);
                        wrapLocals.add(curLocals.clone());
                    }
                }
            }
            for (int k = wraps.size() - 1; k >= 0; k--) {
                int[] span = wraps.get(k);
                String hn = wrapHelpers.get(k);
                Object[] loc = wrapLocals.get(k);
                LabelNode skip = new LabelNode();
                InsnList pre = new InsnList();
                pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hn, "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                InsnList post = new InsnList();
                post.add(skip);
                post.add(new FrameNode(Opcodes.F_NEW, loc.length, loc, 0, new Object[]{}));
                mn.instructions.insertBefore(arr[span[0]], pre);
                mn.instructions.insert(arr[span[1]], post);
                changed = true;
            }
        }
        return changed;
    }

    static boolean isStore(int op) {
        return op == Opcodes.ISTORE || op == Opcodes.LSTORE || op == Opcodes.FSTORE || op == Opcodes.DSTORE || op == Opcodes.ASTORE;
    }

    static Object[] initialLocals(String owner, MethodNode mn) {
        List<Object> l = new ArrayList<>();
        if ((mn.access & Opcodes.ACC_STATIC) == 0) l.add(owner);
        for (Type t : Type.getArgumentTypes(mn.desc)) {
            Object o = typeToFrame(t);
            if (o == null) return null;
            l.add(o);
        }
        return l.toArray(new Object[0]);
    }

    static Object typeToFrame(Type t) {
        switch (t.getSort()) {
            case Type.BOOLEAN: case Type.BYTE: case Type.CHAR: case Type.SHORT: case Type.INT: return Opcodes.INTEGER;
            case Type.FLOAT: return Opcodes.FLOAT;
            case Type.LONG: return Opcodes.LONG;
            case Type.DOUBLE: return Opcodes.DOUBLE;
            case Type.OBJECT: return t.getInternalName();
            case Type.ARRAY: return t.getDescriptor();
            default: return null;
        }
    }

    static Object[] expandFrameLocals(List<Object> locals) {
        if (locals == null) return new Object[0];
        return locals.toArray(new Object[0]);
    }

    // 12. NeoForgeSoundPhysicsMod: remove redundant printStackTrace in isClothConfigLoaded
    static boolean patchNeoForgeSoundPhysicsMod(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isClothConfigLoaded", "()Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).name.equals("printStackTrace")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode && prev.getOpcode() == Opcodes.ALOAD) {
                    mn.instructions.remove(prev);
                    mn.instructions.remove(n);
                    return true;
                }
            }
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = args[0].equals("--apply");
        Path dir = Paths.get(args[1]);
        boolean anyChanged = false;
        String[] files = {
            "de/maxhenkel/voicechat/gui/widgets/KeybindButton.class",
            "de/maxhenkel/voicechat/voice/common/NetworkMessage.class",
            "de/maxhenkel/voicechat/voice/client/AudioChannel.class",
            "de/maxhenkel/voicechat/voice/client/ClientVoicechat.class",
            "de/maxhenkel/voicechat/voice/server/Server.class",
            "de/maxhenkel/voicechat/voice/client/ClientPlayerStateManager.class",
            "de/maxhenkel/voicechat/voice/client/speaker/ALSpeakerBase.class",
            "com/sonicether/soundphysics/world/ClonedClientLevel.class",
            "com/sonicether/soundphysics/world/ClonedLevelChunk.class",
            "com/sonicether/soundphysics/utils/RaycastUtils.class",
            "com/sonicether/soundphysics/SoundPhysics.class",
            "com/sonicether/soundphysics/NeoForgeSoundPhysicsMod.class"
        };
        for (String rel : files) {
            Path p = dir.resolve(rel);
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean ch;
            switch (rel) {
                case "de/maxhenkel/voicechat/gui/widgets/KeybindButton.class": ch = patchKeybindButton(cn); break;
                case "de/maxhenkel/voicechat/voice/common/NetworkMessage.class": ch = patchNetworkMessage(cn); break;
                case "de/maxhenkel/voicechat/voice/client/AudioChannel.class": ch = patchAudioChannel(cn); break;
                case "de/maxhenkel/voicechat/voice/client/ClientVoicechat.class": ch = patchClientVoicechat(cn); break;
                case "de/maxhenkel/voicechat/voice/server/Server.class": ch = patchServer(cn); break;
                case "de/maxhenkel/voicechat/voice/client/ClientPlayerStateManager.class": ch = patchPlayerStateManager(cn); break;
                case "de/maxhenkel/voicechat/voice/client/speaker/ALSpeakerBase.class": ch = patchALSpeakerBase(cn); break;
                case "com/sonicether/soundphysics/world/ClonedClientLevel.class": ch = patchClonedClientLevel(cn); break;
                case "com/sonicether/soundphysics/world/ClonedLevelChunk.class": ch = patchClonedLevelChunk(cn); break;
                case "com/sonicether/soundphysics/utils/RaycastUtils.class": ch = patchRaycastUtils(cn); break;
                case "com/sonicether/soundphysics/SoundPhysics.class": ch = patchSoundPhysics(cn); break;
                case "com/sonicether/soundphysics/NeoForgeSoundPhysicsMod.class": ch = patchNeoForgeSoundPhysicsMod(cn); break;
                default: throw new IllegalStateException("Unknown: " + rel);
            }
            if (ch) {
                anyChanged = true;
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyClass(out, cn.name);
                if (apply) Files.write(p, out);
            }
        }
        System.out.println(anyChanged ? "CHANGED" : "CLEAN");
        if (!apply && anyChanged) System.exit(1);
    }
}
"""


def _run_asm(jar_path: Path, apply: bool) -> bool:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="oalgo_vc_rework_") as td:
        tdir = Path(td)
        src = tdir / "PatchVoiceChatRework.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        classes_dir = tdir / "cls"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGETS:
                if rel not in names:
                    raise RuntimeError(f"Missing {rel} in {jar_path}")
                out = classes_dir / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(zf.read(rel))
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        mode = "--apply" if apply else "--check"
        proc = subprocess.run([java, "-cp", cp, "PatchVoiceChatRework", mode, str(classes_dir)], capture_output=True, text=True)
        if apply:
            if proc.returncode != 0:
                raise RuntimeError(f"ASM helper apply failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        elif proc.returncode not in (0, 1) or proc.stdout.strip() not in ("CLEAN", "CHANGED"):
            raise RuntimeError(f"ASM helper check failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        changed = proc.stdout.strip() == "CHANGED"
        if apply and changed:
            repl = {rel: (classes_dir / rel).read_bytes() for rel in TARGETS}
            rewrite_jar_atomic(jar_path, repl)
            verify_zip_integrity(jar_path)
        return changed


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="oalgo_vc_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        _run_asm(a, True)
        h1 = sha256_file(a)
        _run_asm(a, True)
        h2 = sha256_file(a)
        _run_asm(b, True)
        h3 = sha256_file(b)
        idem = h1 == h2
        det = h1 == h3
        neg = not _run_asm(a, False)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = 0
            for n in zf.namelist():
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                        bad_jij += 1
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij}")
        if not (idem and det and neg and tz is None and bad_jij == 0):
            raise SystemExit(2)


def main() -> int:
    ap = argparse.ArgumentParser()
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.target)
    if args.self_test:
        self_test(jar)
        return 0
    changed = _run_asm(jar, apply=args.apply)
    if args.check:
        print("PENDING" if changed else "PATCHED")
        return 1 if changed else 0
    print(f"{'APPLIED' if changed else 'UP_TO_DATE'} {jar.name} SHA256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
